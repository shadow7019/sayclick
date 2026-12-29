"""Visual Set-of-Mark fallback (brain/som.py) on synthetic screenshots."""

import asyncio
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from sayclick.brain import labels, som
from sayclick.elements import parse_table
from sayclick.types import Frame

BUTTONS = [(60, 80, 240, 124), (280, 80, 460, 124)]  # Save, Cancel (x0,y0,x1,y1)
FIELD = (60, 180, 560, 222)
ICONS = [(60 + i * 70, 280, 108 + i * 70, 328) for i in range(4)]


def screen(dark=False):
    bg, panel, ink = (
        ((30, 30, 34), (45, 45, 50), (235, 235, 235)) if dark else ((242, 242, 245), (255, 255, 255), (30, 30, 30))
    )
    im = Image.new("RGB", (900, 600), bg)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 900, 28], fill=panel)  # title bar: never a mark
    d.rounded_rectangle(BUTTONS[0], radius=8, fill=(37, 99, 235))
    d.text((128, 94), "Save", fill="white")
    d.rounded_rectangle(BUTTONS[1], radius=8, fill=panel, outline=(150, 150, 155), width=2)
    d.text((338, 94), "Cancel", fill=ink)
    d.rounded_rectangle(FIELD, radius=6, fill=panel, outline=(150, 150, 155), width=2)
    d.text((74, 193), "Search...", fill=ink)
    for box in ICONS:
        d.rounded_rectangle(box, radius=10, fill=(200, 210, 230), outline=(120, 130, 150))
    return im


def centre(box):
    return ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)


def mark_at(result, point):
    return next(
        (
            m
            for m in result.marks
            if m.box[0] <= point[0] < m.box[0] + m.box[2] and m.box[1] <= point[1] < m.box[1] + m.box[3]
        ),
        None,
    )


@pytest.mark.parametrize("dark", [False, True])
def test_detection_finds_drawn_controls(dark):
    result = som.set_of_marks(screen(dark))
    for box in BUTTONS + [FIELD] + ICONS:
        mark = mark_at(result, centre(box))
        assert mark is not None, f"no mark over {box}: {[m.box for m in result.marks]}"
        # The click point lands inside the real control, near its centre.
        assert box[0] <= mark.centre[0] <= box[2] and box[1] <= mark.centre[1] <= box[3]
    assert mark_at(result, (450, 14)) is None  # title bar excluded


def test_detection_survives_jpeg_round_trip():
    buf = BytesIO()
    screen().save(buf, "JPEG", quality=80)
    result = som.set_of_marks(Image.open(BytesIO(buf.getvalue())))
    assert all(mark_at(result, centre(box)) for box in BUTTONS + ICONS)


def test_blank_screen_has_no_marks():
    result = som.set_of_marks(Image.new("RGB", (800, 500), (240, 240, 240)))
    assert result.marks == ()
    assert result.resolve_reply("mark 1") is None


def test_numbering_is_stable_reading_order():
    first = som.set_of_marks(screen())
    second = som.set_of_marks(screen())
    assert [m.as_dict() for m in first.marks] == [m.as_dict() for m in second.marks]
    assert [m.id for m in first.marks] == list(range(1, len(first.marks) + 1))
    centres = [m.centre for m in first.marks]
    assert centres[0][1] < centres[-1][1]  # top row numbered before the icons
    assert mark_at(first, centre(BUTTONS[0])).id < mark_at(first, centre(BUTTONS[1])).id


def test_annotate_draws_on_a_copy_only():
    im = screen()
    before = im.tobytes()
    result = som.set_of_marks(im)
    assert im.tobytes() == before
    assert result.image.size == im.size and result.image.tobytes() != before
    assert result.jpeg()[:2] == b"\xff\xd8"  # JPEG magic


def test_ocr_centres_label_boxes_and_stand_alone():
    ocr = [("Save", *centre(BUTTONS[0])), ("Settings", 760, 500), ("Outside", -5, 10), ("", 10, 10)]
    result = som.set_of_marks(screen(), ocr=ocr)
    save = mark_at(result, centre(BUTTONS[0]))
    assert save.label == "Save" and save.source == "contour+ocr"
    settings = next(m for m in result.marks if m.label == "Settings")
    assert settings.source == "ocr" and settings.centre == (760, 500)
    assert all(m.label for m in result.marks if m.source == "ocr")
    assert 'mark %d @%d,%d "Save"' % (save.id, *save.centre) in result.prompt_lines()


def test_coordinate_mapping_pixels_and_norm1000():
    result = som.set_of_marks(screen())
    mark = mark_at(result, centre(BUTTONS[0]))
    assert result.point_for(mark.id) == mark.centre
    nx, ny = result.point_for(mark.id, "norm1000")
    assert nx == round(mark.centre[0] * 1000 / 900) and ny == round(mark.centre[1] * 1000 / 600)
    assert result.point_for(999) is None


@pytest.mark.parametrize("reply", ["mark 2", "click mark 2", "Mark #2", "#2", "2", '{"mark": 2}', " mark 2 \n"])
def test_parse_mark_reply_accepts(reply):
    result = som.set_of_marks(screen())
    assert som.parse_mark_reply(reply, result.marks).id == 2
    assert result.resolve_reply(reply) == result.point_for(2)


@pytest.mark.parametrize(
    "reply",
    ["", "mark 0", "mark 999", "mark 1 then mark 2", "click 500 300", "no mark here", '{"mark": "2"}', "mark -1"],
)
def test_parse_mark_reply_refuses(reply):
    result = som.set_of_marks(screen())
    assert som.parse_mark_reply(reply, result.marks) is None
    assert result.resolve_reply(reply) is None


def table(elements):
    return parse_table({"table": "t1", "frame_seq": 1, "frame": [900, 600], "elements": elements})


def element(n, role, x=10, enabled=None):
    el = {"n": n, "role": role, "x": x, "y": 10, "w": 80, "h": 30, "title": f"e{n}"}
    if enabled is not None:
        el["enabled"] = enabled
    return el


def test_sparse_ax_threshold():
    assert som.ax_is_sparse(None)
    assert som.ax_is_sparse(table([]))
    buttons = [element(i + 1, "AXButton", x=10 + i * 90) for i in range(som.SPARSE_ACTIONABLE)]
    assert som.ax_is_sparse(table(buttons[:-1]))
    assert not som.ax_is_sparse(table(buttons))
    assert not som.ax_is_sparse(table(buttons), min_actionable=len(buttons))
    assert som.ax_is_sparse(table(buttons), min_actionable=len(buttons) + 1)


def test_sparse_counts_only_enabled_actionable():
    static = [element(i + 1, "AXStaticText", x=10 + i * 30) for i in range(40)]
    disabled = [element(100 + i, "AXButton", x=10 + i * 30, enabled=False) for i in range(20)]
    assert som.actionable_count(table(static + disabled)) == 0
    assert som.ax_is_sparse(table(static + disabled))
    assert som.ax_is_sparse(3) and not som.ax_is_sparse(30)


def frame_of(im):
    buf = BytesIO()
    im.save(buf, "JPEG", quality=88)
    return Frame(buf.getvalue(), im.width, im.height, 0.0)


def test_from_frame_skips_rich_ax_and_forces(monkeypatch):
    monkeypatch.setattr(labels, "_read", lambda _: [("Save", 150 / 900, 102 / 600)])
    monkeypatch.setattr(labels.sys, "platform", "darwin")
    frame = frame_of(screen())
    rich = table([element(i + 1, "AXButton", x=10 + i * 90) for i in range(12)])
    assert asyncio.run(som.from_frame(frame, rich)) is None
    result = asyncio.run(som.from_frame(frame, rich, force=True))
    assert result is not None and any(m.label == "Save" for m in result.marks)
    sparse = asyncio.run(som.from_frame(frame, None))
    assert sparse is not None and len(sparse) >= len(BUTTONS) + len(ICONS)


def test_from_frame_bad_jpeg_is_none():
    assert asyncio.run(som.from_frame(Frame(b"not a jpeg", 10, 10, 0.0), None)) is None


def test_labels_rows_reuses_ocr(monkeypatch):
    monkeypatch.setattr(labels, "_read", lambda _: [("Save", 0.5, 0.25), ("off", 2.0, 0.5)])
    monkeypatch.setattr(labels.sys, "platform", "darwin")
    assert asyncio.run(labels.rows(Frame(b"", 800, 400, 0.0))) == [("Save", 400, 100)]


def test_mark_reply_through_line_parser():
    from PIL import Image, ImageDraw
    from sayclick.brain.som import set_of_marks
    from sayclick.commands import Command, LineParser, Rejected

    img = Image.new("RGB", (400, 300), (255, 255, 255))
    ImageDraw.Draw(img).rectangle([50, 50, 150, 90], fill=(30, 100, 220))
    result = set_of_marks(img)
    assert len(result) >= 1
    p = LineParser(width=400, height=300, marks=result)
    out = p.feed("mark 1\n")
    assert isinstance(out[0], Command) and out[0].verb == "click"
    assert (out[0].args["x"], out[0].args["y"]) == result.point_for(1)
    out = p.feed("mark 99\n")
    assert isinstance(out[0], Rejected)
