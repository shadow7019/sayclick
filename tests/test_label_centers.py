import asyncio
import os
from io import BytesIO

import pytest
from PIL import Image, ImageDraw, ImageFont

from sayclick.brain import labels
from sayclick.commands import parse_line
from sayclick.server.dispatch import stale
from sayclick.types import Frame


def test_coordinates(monkeypatch):
    monkeypatch.setattr(labels, "_read", lambda _: [('a"b', 0.75, 0.25), ("outside", -1, 0)])
    frame = Frame(b"", 1600, 800, 0)
    assert labels._centers(frame, True).endswith(r'[[750, 250, "a\"b"]]')
    assert labels._centers(frame, False).endswith(r'[[1200, 200, "a\"b"]]')


def test_fresh_geometry_change():
    old = Frame(b"", 800, 500, 0)
    for new in [Frame(b"", 400, 250, 0.1), Frame(b"", 800, 500, 0.1, meta={"display": 2})]:
        assert stale(parse_line("click 200 100"), old, new, 0.2)


@pytest.mark.skipif(not os.getenv("SAYCLICK_TEST_VISION"), reason="requires macOS Vision")
def test_native_center():
    im = Image.new("RGB", (800, 500), "white")
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 34)
    ImageDraw.Draw(im).text((40, 55), "Select Indigo", font=font, fill="black")
    buf = BytesIO()
    im.save(buf, format="JPEG")
    frame = Frame(buf.getvalue(), 800, 500, 0)
    assert "Select Indigo" in asyncio.run(labels.centers(frame, False))
    label, x, y = labels._read(frame.jpeg)[0]
    assert 115 < x * 800 < 165 and 60 < y * 500 < 95
