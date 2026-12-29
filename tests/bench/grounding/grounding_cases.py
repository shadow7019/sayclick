"""Labelled grounding cases: synthetic scenes with known targets, plus a
loader for real screenshots labelled by hand (see ../README.md).

Tiers name the route that would ground the click in the product, so the
report can show where accuracy is lost:

- ``ax``: an accessibility element; its centre is exact by construction.
- ``ocr``: a visible text label centre from on-device OCR (brain/labels.py).
- ``som``: a numbered visual mark (brain/som.py) on a screen with sparse AX.
- ``pixel``: the model estimating raw coordinates from the screenshot.

``prediction`` is a *recorded fake*: a fixed offset from the target centre,
chosen per tier to look like that route's typical error, with a few deliberate
misses and one no-answer so miss counting is exercised. These numbers measure
the harness, not any model. A real grounder plugs into run_grounding.py and
replaces the predictions; the targets stay the same.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

TIERS = ("ax", "ocr", "som", "pixel")


@dataclass(frozen=True)
class Case:
    id: str
    tier: str
    instruction: str
    image: Image.Image
    target: tuple[int, int, int, int]  # (x, y, w, h) in image pixels
    prediction: tuple[int, int] | None = None  # recorded fake; None = no answer
    source: str = "synthetic"

    @property
    def centre(self) -> tuple[int, int]:
        x, y, w, h = self.target
        return (x + w // 2, y + h // 2)


def _scene(size, bg):
    im = Image.new("RGB", size, bg)
    return im, ImageDraw.Draw(im)


def _button(d, box, text, fill, ink="white"):
    d.rounded_rectangle([box[0], box[1], box[0] + box[2], box[1] + box[3]], radius=8, fill=fill)
    d.text((box[0] + 14, box[1] + box[3] // 2 - 6), text, fill=ink)
    return box


# Recorded-fake offsets per tier, cycled in order. Pixel guesses wander
# furthest and sometimes land on the neighbouring control; one is None.
_OFFSETS = {
    "ax": [(0, 0)],
    "ocr": [(3, -2), (-6, 4), (8, 3), (-4, -5)],
    "som": [(0, 1), (-7, 0), (5, 6), (11, -4), (-12, 7)],
    "pixel": [(14, -9), (-26, 15), (70, 8), None, (42, 20), (-58, -24), (9, 30), (-18, -34)],
}


def synthetic_cases() -> list[Case]:
    """Thirty cases over five drawn scenes. Deterministic: same pixels,
    same targets, same recorded predictions on every run."""
    scenes: list[tuple[str, Image.Image, list[tuple[str, str, tuple]]]] = []

    # Toolbar: labelled buttons, grounded by OCR text centres.
    im, d = _scene((960, 240), (242, 242, 245))
    targets = []
    for i, name in enumerate(["New", "Open", "Save", "Share", "Print", "Help"]):
        box = _button(d, (30 + i * 155, 90, 130, 46), name, (255, 255, 255), ink=(30, 30, 30))
        d.rounded_rectangle(
            [box[0], box[1], box[0] + box[2], box[1] + box[3]], radius=8, outline=(160, 160, 165), width=2
        )
        targets.append((name.lower(), "ocr", box))
    scenes.append(("toolbar", im, targets))

    # Form: fields and buttons a real AX tree would expose exactly.
    im, d = _scene((760, 560), (248, 248, 250))
    targets = []
    for i, name in enumerate(["Name", "Email", "City"]):
        d.text((60, 66 + i * 110), name, fill=(30, 30, 30))
        box = (60, 92 + i * 110, 520, 44)
        d.rounded_rectangle(
            [box[0], box[1], box[0] + box[2], box[1] + box[3]],
            radius=6,
            fill=(255, 255, 255),
            outline=(160, 160, 165),
            width=2,
        )
        targets.append((f"{name.lower()}-field", "ax", box))
    targets.append(("submit", "ax", _button(d, (60, 440, 180, 48), "Submit", (37, 99, 235))))
    targets.append(("cancel", "ax", _button(d, (270, 440, 180, 48), "Cancel", (220, 220, 225), ink=(30, 30, 30))))
    targets.append(("remember", "ax", (60, 390, 26, 26)))
    d.rounded_rectangle([60, 390, 86, 416], radius=5, fill=(255, 255, 255), outline=(140, 140, 145), width=2)
    d.text((96, 396), "Remember me", fill=(30, 30, 30))
    scenes.append(("form", im, targets))

    # Dialog: a small centred sheet; AX again, plus one OCR-only link.
    im, d = _scene((900, 600), (210, 212, 218))
    d.rounded_rectangle([250, 150, 650, 450], radius=14, fill=(255, 255, 255))
    d.text((290, 190), "Delete this file?", fill=(20, 20, 20))
    targets = [
        ("delete", "ax", _button(d, (290, 360, 150, 46), "Delete", (220, 38, 38))),
        ("keep", "ax", _button(d, (470, 360, 150, 46), "Keep", (230, 230, 235), ink=(30, 30, 30))),
        ("details-link", "ocr", (290, 300, 150, 24)),
    ]
    d.text((290, 304), "Show details", fill=(37, 99, 235))
    scenes.append(("dialog", im, targets))

    # Icon grid: no text, sparse AX; visual marks carry these.
    im, d = _scene((880, 420), (36, 36, 42))
    targets = []
    for i in range(8):
        x, y = 50 + (i % 4) * 210, 50 + (i // 4) * 180
        box = (x, y, 120, 110)
        d.rounded_rectangle(
            [x, y, x + 120, y + 110],
            radius=18,
            fill=[(37, 99, 235), (5, 150, 105), (217, 119, 6), (147, 51, 234)][i % 4],
        )
        targets.append((f"icon-{i + 1}", "som", box))
    scenes.append(("icons", im, targets))

    # Canvas toolbar: custom-drawn, nothing for AX or OCR; raw pixels or marks.
    im, d = _scene((1000, 300), (24, 24, 28))
    targets = []
    for i in range(7):
        box = (40 + i * 135, 110, 96, 72)
        d.rounded_rectangle(
            [box[0], box[1], box[0] + box[2], box[1] + box[3]],
            radius=10,
            fill=(58, 58, 66),
            outline=(110, 110, 120),
            width=2,
        )
        d.ellipse([box[0] + 33, box[1] + 21, box[0] + 63, box[1] + 51], fill=(200, 200, 210))
        targets.append((f"tool-{i + 1}", "pixel" if i % 2 == 0 else "som", box))
    scenes.append(("canvas", im, targets))

    cases: list[Case] = []
    counters = dict.fromkeys(TIERS, 0)
    for scene_name, image, scene_targets in scenes:
        for name, tier, box in scene_targets:
            offset = _OFFSETS[tier][counters[tier] % len(_OFFSETS[tier])]
            counters[tier] += 1
            cx, cy = box[0] + box[2] // 2, box[1] + box[3] // 2
            prediction = None if offset is None else (cx + offset[0], cy + offset[1])
            cases.append(
                Case(
                    id=f"{scene_name}-{name}",
                    tier=tier,
                    instruction=f"click the {name.replace('-', ' ')}",
                    image=image,
                    target=box,
                    prediction=prediction,
                )
            )
    return cases


def load_cases(directory: str | Path) -> list[Case]:
    """Real screenshots + hand labels from ``directory/labels.json``.

    Each entry: {"id", "tier", "instruction", "image" (file name in the same
    folder), "target": [x, y, w, h], "prediction": [x, y] or null}.
    Raises ValueError on anything malformed or out of bounds, so a bad label
    fails loudly instead of quietly scoring as a miss.
    """
    root = Path(directory)
    entries = json.loads((root / "labels.json").read_text())
    if not isinstance(entries, list) or not entries:
        raise ValueError("labels.json must be a non-empty list")
    cases = []
    for entry in entries:
        image = Image.open(root / entry["image"]).convert("RGB")
        image.load()
        target = tuple(int(v) for v in entry["target"])
        if len(target) != 4 or target[2] <= 0 or target[3] <= 0:
            raise ValueError(f"{entry.get('id')}: target must be [x, y, w, h] with w, h > 0")
        if not (
            0 <= target[0]
            and 0 <= target[1]
            and target[0] + target[2] <= image.width
            and target[1] + target[3] <= image.height
        ):
            raise ValueError(f"{entry.get('id')}: target {target} outside {image.size} image")
        if entry["tier"] not in TIERS:
            raise ValueError(f"{entry.get('id')}: tier must be one of {TIERS}")
        prediction = entry.get("prediction")
        cases.append(
            Case(
                id=str(entry["id"]),
                tier=entry["tier"],
                instruction=str(entry["instruction"]),
                image=image,
                target=target,
                prediction=tuple(int(v) for v in prediction) if prediction else None,
                source="recorded-file",
            )
        )
    if len({c.id for c in cases}) != len(cases):
        raise ValueError("duplicate case ids in labels.json")
    return cases
