"""Two-pass crop-zoom grounding (live/resolve.ProviderGrounder.locate).

First pass locates on the full frame; the crop around that point is
upscaled and located again, and the refined point is mapped back. Any
second-pass failure keeps the first-pass point.
"""

import asyncio
from io import BytesIO

import pytest
from PIL import Image

from sayclick.config import Config
from sayclick.live import resolve
from sayclick.live.resolve import ProviderGrounder, crop_box, map_crop_point
from sayclick.types import Frame


def jpeg(width=1000, height=800):
    buf = BytesIO()
    Image.new("RGB", (width, height), (30, 60, 90)).save(buf, "JPEG")
    return buf.getvalue()


class StubProvider:
    """Replies from a queue; records (prompt, image sizes) per call."""

    supports_images = True

    def __init__(self, replies, space="pixels"):
        self.replies = list(replies)
        self.coordinate_space = space
        self.seen = []

    async def stream(self, msgs, images=None, max_tokens=0):
        self.seen.append((msgs[-1].content, [(im.width, im.height) for im in images or []]))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        if callable(reply):  # e.g. a sleep, for the timeout case
            await reply()
            reply = "click 1 1"
        yield reply


def grounder(provider, crop_zoom=True):
    g = ProviderGrounder.__new__(ProviderGrounder)
    g.provider, g.calls, g.input_tokens, g.output_tokens = provider, 0, 0, 0
    g.crop_zoom, g.zoomed, g.zoom_fallbacks = crop_zoom, 0, 0
    return g


FRAME = Frame(jpeg(), 1000, 800, 0.0)


def test_crop_box_centres_clamps_and_refuses_tiny_frames():
    assert crop_box((500, 400), 1000, 800) == (300, 240, 700, 560)
    assert crop_box((50, 40), 1000, 800) == (0, 0, 400, 320)  # clamped to the corner
    assert crop_box((990, 790), 1000, 800) == (600, 480, 1000, 800)
    assert crop_box((10, 10), 60, 60) is None  # crop under the minimum size
    assert map_crop_point((600, 500), (300, 240, 700, 560), 1000, 800) == (540, 440)
    assert map_crop_point((0, 0), (300, 240, 700, 560), 1000, 800) == (300, 240)


def test_second_pass_refines_the_point_in_pixel_space():
    provider = StubProvider(["click 500 400", "click 600 500"])
    g = grounder(provider)
    assert asyncio.run(g.locate("Search", FRAME)) == (540, 440)
    assert g.calls == 2 and g.zoomed == 1 and g.zoom_fallbacks == 0
    # The crop is upscaled back to the frame's size for the second call.
    assert [sizes for _, sizes in provider.seen] == [[(1000, 800)], [(1000, 800)]]
    assert "zoomed-in crop" in provider.seen[1][0]
    assert "zoomed-in crop" not in provider.seen[0][0]


def test_second_pass_refines_the_point_on_the_norm1000_grid():
    # Grid replies: first (500, 500) -> frame (500, 400); second (600, 625)
    # -> crop pixels (600, 500) -> frame (540, 440), as in the pixel case.
    provider = StubProvider(["click 500 500", "click 600 625"], space="norm1000")
    g = grounder(provider)
    assert asyncio.run(g.locate("Search", FRAME)) == (540, 440)
    assert g.zoomed == 1


def test_refined_point_maps_back_from_a_clamped_corner_crop():
    provider = StubProvider(["click 50 40", "click 500 400"])  # crop centre
    g = grounder(provider)
    assert asyncio.run(g.locate("Search", FRAME)) == (200, 160)


@pytest.mark.parametrize(
    "second",
    [
        'say "not found"',  # not visible in the crop: keep the rough point
        "no usable line here",  # unusable reply (GroundingUnavailable)
        RuntimeError("provider blew up"),
    ],
)
def test_a_failed_second_pass_keeps_the_first_point(second):
    provider = StubProvider(["click 500 400", second])
    g = grounder(provider)
    assert asyncio.run(g.locate("Search", FRAME)) == (500, 400)
    assert g.calls == 2 and g.zoomed == 0 and g.zoom_fallbacks == 1


def test_a_slow_second_pass_times_out_to_the_first_point(monkeypatch):
    monkeypatch.setattr(resolve, "CROP_ZOOM_TIMEOUT_S", 0.05)
    provider = StubProvider(["click 500 400", lambda: asyncio.sleep(5)])
    g = grounder(provider)
    assert asyncio.run(g.locate("Search", FRAME)) == (500, 400)
    assert g.zoom_fallbacks == 1


def test_cancellation_of_the_second_pass_still_propagates():
    provider = StubProvider(["click 500 400", asyncio.CancelledError()])
    g = grounder(provider)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(g.locate("Search", FRAME))


def test_an_undecodable_frame_skips_the_zoom_instead_of_failing():
    provider = StubProvider(["click 500 400"])
    g = grounder(provider)
    frame = Frame(b"\xff\xd8not a jpeg", 1000, 800, 0.0)
    assert asyncio.run(g.locate("Search", frame)) == (500, 400)
    assert g.calls == 1 and g.zoom_fallbacks == 1


def test_no_zoom_when_disabled_or_when_the_first_pass_misses():
    provider = StubProvider(["click 500 400"])
    g = grounder(provider, crop_zoom=False)
    assert asyncio.run(g.locate("Search", FRAME)) == (500, 400)
    assert g.calls == 1

    provider = StubProvider(['say "not found"'])
    g = grounder(provider)
    assert asyncio.run(g.locate("Search", FRAME)) is None
    assert g.calls == 1  # nothing to zoom around


def test_config_flag_defaults_on_and_reads_the_environment(monkeypatch):
    import sayclick.config as config

    assert Config().grounder_crop_zoom is True
    monkeypatch.setattr(config, "CONFIG_PATHS", [])
    monkeypatch.setenv("SAYCLICK_GROUNDER_CROP_ZOOM", "0")
    assert config.load_config().grounder_crop_zoom is False
    monkeypatch.setenv("SAYCLICK_GROUNDER_CROP_ZOOM", "1")
    assert config.load_config().grounder_crop_zoom is True
    # A cloned repo's ./sayclick.toml may not flip it (it bills a second call).
    assert "grounder_crop_zoom" in config.CWD_CONFIG_UNTRUSTED


def test_grounder_reads_the_flag_from_config(monkeypatch):
    import sayclick.providers as providers

    monkeypatch.setattr(providers, "get_provider", lambda spec, cfg: StubProvider([]))
    assert ProviderGrounder("fake", Config()).crop_zoom is True
    assert ProviderGrounder("fake", Config(grounder_crop_zoom=False)).crop_zoom is False
