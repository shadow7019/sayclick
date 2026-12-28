#!/usr/bin/env python3
"""Check the exact selected Gemini/NIM model against synthetic images only."""

from __future__ import annotations

import argparse
import asyncio
from io import BytesIO
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from PIL import Image
from sayclick.config import Config, split_spec
from sayclick.decide import Question, get_decider
from sayclick.types import Frame


def sample(color):
    out = BytesIO()
    Image.new("RGB", (256, 256), color).save(out, format="JPEG")
    return Frame(out.getvalue(), 256, 256, 0.0)


async def check(spec):
    vendor, model = split_spec(spec)
    if vendor not in ("gemini", "nim", "nvidia") or not model:
        print("Specify exactly gemini:<model> or nim:<model>.")
        return 2
    cfg = Config()
    if not cfg.api_key("gemini" if vendor == "gemini" else "nim"):
        print("API key missing from environment.")
        return 2
    try:
        verifier = get_decider(f"structured:{spec}", cfg)
        q = Question(name="red", kind="predicate", instructions="Is the image a solid red square?")
        results = []
        for color in ("red", "blue"):
            async with asyncio.timeout(40):
                answers = await verifier.decide([q], images=[sample(color)])
            results.append(answers[0].probability)
        passed = results[0] >= 0.75 and results[1] <= 0.25
    except Exception as exc:
        print(f"Vision check failed ({type(exc).__name__}); verify model ID, key, quota, and image support.")
        return 1
    print(f"Red image probability: {results[0]:.2f}; blue image probability: {results[1]:.2f}")
    print("PASS: synthetic visual predicate" if passed else "FAIL: model did not distinguish opposite visual evidence")
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", help="Exact configured provider:model spec")
    args = parser.parse_args()
    sys.exit(asyncio.run(check(args.model)))
