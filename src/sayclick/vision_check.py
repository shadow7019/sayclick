"""Explicit vision model probe using generated pixels only. Never acts."""

from __future__ import annotations

import asyncio
import random
import time
from io import BytesIO

from PIL import Image, ImageDraw

from .types import Frame


def sample(target_index: int) -> tuple[Frame, tuple[int, int, int, int]]:
    """Four widely separated buttons; position of the blue target is not in the prompt."""
    if not 0 <= target_index < 4:
        raise ValueError("target index out of range")
    image = Image.new("RGB", (640, 440), (245, 247, 250))
    draw = ImageDraw.Draw(image)
    boxes = [(45, 50, 265, 170), (375, 50, 595, 170), (45, 270, 265, 390), (375, 270, 595, 390)]
    for index, box in enumerate(boxes):
        draw.rounded_rectangle(box, radius=22, fill=(32, 89, 222) if index == target_index else (177, 55, 44))
    out = BytesIO()
    image.save(out, "JPEG", quality=92)
    return Frame(out.getvalue(), image.width, image.height, 0.0), boxes[target_index]


def hits(point: tuple[int, int] | None, box: tuple[int, int, int, int]) -> bool:
    return point is not None and box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


async def probe(grounder, positions: list[int] | None = None) -> tuple[int, int, float]:
    """Two distinct layouts; no screenshot, microphone, AX or executor is used."""
    positions = random.SystemRandom().sample(range(4), 2) if positions is None else positions
    start = time.perf_counter()
    correct = 0
    for index in positions:
        frame, box = sample(index)
        async with asyncio.timeout(20):
            p = await grounder.locate("the blue rounded rectangle (only blue button)", frame)
        correct += int(hits(p, box))
    return correct, len(positions), time.perf_counter() - start
