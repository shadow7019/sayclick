"""The vision check must use synthetic pixels and reject incorrect coordinates."""

import asyncio
from io import BytesIO

from PIL import Image

from sayclick.vision_check import hits, probe, sample


class PixelGrounder:
    async def locate(self, target, frame):
        assert "blue" in target
        image = Image.open(BytesIO(frame.jpeg))
        assert image.size == (640, 440)
        # Read only generated pixels, as a deterministic synthetic model stand-in.
        for x, y in [(155, 110), (485, 110), (155, 330), (485, 330)]:
            r, g, b = image.getpixel((x, y))
            if b > r + 100:
                return x, y
        return None


class FixedGrounder:
    async def locate(self, target, frame):
        return 155, 110


def test_correct_target_in_each_layout():
    correct, total, elapsed = asyncio.run(probe(PixelGrounder(), [0, 3]))
    assert (correct, total) == (2, 2)
    assert elapsed >= 0


def test_fixed_coordinates_do_not_pass_both_layouts():
    correct, total, _ = asyncio.run(probe(FixedGrounder(), [0, 3]))
    assert (correct, total) == (1, 2)


def test_invalid_or_missing_coordinate():
    _, box = sample(2)
    assert hits((155, 330), box)
    assert not hits(None, box)
    assert not hits((485, 110), box)
