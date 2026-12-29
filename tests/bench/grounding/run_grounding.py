"""Grounding hit-rate runner: how often a predicted point lands on target.

Offline by default. Built-in grounders are fakes (recorded predictions, an
oracle, image centre) and the Set-of-Mark detection check; a real model plugs
in through ``locate_grounder`` or any ``Case -> (x, y) | None`` callable, and
only then does anything leave the machine. See ../README.md.

    python tests/bench/grounding/run_grounding.py                  # recorded fakes
    python tests/bench/grounding/run_grounding.py --grounder som   # mark coverage
    python tests/bench/grounding/run_grounding.py --cases DIR --json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))  # grounding_cases, script or pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))  # sayclick, uninstalled

from grounding_cases import TIERS, Case, load_cases, synthetic_cases  # noqa: E402

Grounder = Callable[[Case], "tuple[int, int] | None"]
DEFAULT_RADIUS = 32  # px from target centre; roughly a fingertip on a 1280px frame


@dataclass(frozen=True)
class Row:
    case_id: str
    tier: str
    prediction: tuple[int, int] | None
    hit_box: bool  # inside the target box (what a click needs)
    hit_radius: bool  # within radius of the centre (near-miss credit)
    distance: float | None  # px from centre; None when no prediction


@dataclass(frozen=True)
class Report:
    rows: tuple[Row, ...]
    radius: int

    def _rate(self, rows, attr):
        return (sum(getattr(r, attr) for r in rows), len(rows))

    def as_dict(self) -> dict:
        def block(rows):
            box_hits, n = self._rate(rows, "hit_box")
            radius_hits, _ = self._rate(rows, "hit_radius")
            distances = [r.distance for r in rows if r.distance is not None]
            return {
                "cases": n,
                "hit_box": box_hits,
                "hit_box_rate": round(box_hits / n, 4) if n else None,
                "hit_radius": radius_hits,
                "hit_radius_rate": round(radius_hits / n, 4) if n else None,
                "mean_centre_distance_px": round(sum(distances) / len(distances), 1) if distances else None,
                "no_prediction": sum(r.prediction is None for r in rows),
            }

        return {
            "radius_px": self.radius,
            "overall": block(self.rows),
            "per_tier": {
                tier: block([r for r in self.rows if r.tier == tier])
                for tier in TIERS
                if any(r.tier == tier for r in self.rows)
            },
            "misses": [r.case_id for r in self.rows if not r.hit_box],
            "rows": [
                {
                    "case": r.case_id,
                    "tier": r.tier,
                    "prediction": r.prediction,
                    "hit_box": r.hit_box,
                    "hit_radius": r.hit_radius,
                    "distance_px": round(r.distance, 1) if r.distance is not None else None,
                }
                for r in self.rows
            ],
        }

    def format_text(self) -> str:
        data = self.as_dict()

        def line(name, b):
            mean = "-" if b["mean_centre_distance_px"] is None else f"{b['mean_centre_distance_px']:.1f}"
            return (
                f"{name:<10} box {b['hit_box']}/{b['cases']} ({b['hit_box_rate']:.0%})   "
                f"within {self.radius}px {b['hit_radius']}/{b['cases']} ({b['hit_radius_rate']:.0%})   "
                f"mean distance {mean}px   no answer {b['no_prediction']}"
            )

        lines = [line("overall", data["overall"])]
        lines += [line(tier, block) for tier, block in data["per_tier"].items()]
        if data["misses"]:
            lines.append("misses: " + ", ".join(data["misses"]))
        return "\n".join(lines)


def score(cases: list[Case], grounder: Grounder, *, radius: int = DEFAULT_RADIUS) -> Report:
    rows = []
    for case in cases:
        prediction = grounder(case)
        x, y, w, h = case.target
        cx, cy = case.centre
        if prediction is None:
            rows.append(Row(case.id, case.tier, None, False, False, None))
            continue
        px, py = int(prediction[0]), int(prediction[1])
        distance = math.hypot(px - cx, py - cy)
        rows.append(
            Row(case.id, case.tier, (px, py), x <= px < x + w and y <= py < y + h, distance <= radius, distance)
        )
    return Report(tuple(rows), radius)


# --- Built-in grounders (all offline) ---------------------------------------


def recorded(case: Case) -> tuple[int, int] | None:
    """The case's recorded fake prediction."""
    return case.prediction


def oracle(case: Case) -> tuple[int, int]:
    """Target centre: the harness sanity check, always 100%."""
    return case.centre


def centre(case: Case) -> tuple[int, int]:
    """Image centre: the no-skill baseline a real grounder must beat."""
    return (case.image.width // 2, case.image.height // 2)


def som_grounder() -> Grounder:
    """Set-of-Mark *detection* coverage: an oracle chooses among the detected
    marks, so a hit means a mark existed over the target. This measures
    brain/som.py recall, not a model's ability to pick the right number;
    pair it with a real grounder over the annotated image for that."""
    from sayclick.brain import som

    cache: dict[int, tuple] = {}

    def ground(case: Case) -> tuple[int, int] | None:
        marks = cache.get(id(case.image))
        if marks is None:
            marks = cache[id(case.image)] = som.detect_marks(case.image)
        cx, cy = case.centre
        covering = [m for m in marks if m.box[0] <= cx < m.box[0] + m.box[2] and m.box[1] <= cy < m.box[1] + m.box[3]]
        if not covering:
            return None
        return min(covering, key=lambda m: m.box[2] * m.box[3]).centre

    return ground


def locate_grounder(locate) -> Grounder:
    """Adapt a real grounder with the product's shape,
    ``async locate(target: str, frame: Frame) -> (x, y) | None``
    (live/resolve.py, vision_check.py), to this bench. The caller supplies
    ``locate``; this module makes no model calls of its own."""
    from sayclick.types import Frame

    def ground(case: Case) -> tuple[int, int] | None:
        buf = BytesIO()
        case.image.save(buf, "JPEG", quality=88)
        frame = Frame(buf.getvalue(), case.image.width, case.image.height, 0.0)
        return asyncio.run(locate(case.instruction, frame))

    return ground


GROUNDERS: dict[str, Callable[[], Grounder]] = {
    "recorded": lambda: recorded,
    "oracle": lambda: oracle,
    "centre": lambda: centre,
    "som": som_grounder,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--grounder", choices=sorted(GROUNDERS), default="recorded")
    parser.add_argument("--cases", metavar="DIR", help="real labelled screenshots (labels.json); default synthetic")
    parser.add_argument("--radius", type=int, default=DEFAULT_RADIUS)
    parser.add_argument("--json", action="store_true", help="machine-readable report")
    parser.add_argument(
        "--min-hit-rate",
        type=float,
        default=None,
        help="exit 1 when the box hit rate is below this (0..1), for CI gating",
    )
    args = parser.parse_args(argv)

    cases = load_cases(args.cases) if args.cases else synthetic_cases()
    report = score(cases, GROUNDERS[args.grounder](), radius=args.radius)
    print(json.dumps(report.as_dict(), indent=2) if args.json else report.format_text())
    if args.min_hit_rate is not None:
        rate = report.as_dict()["overall"]["hit_box_rate"] or 0.0
        if rate < args.min_hit_rate:
            print(f"box hit rate {rate:.0%} below required {args.min_hit_rate:.0%}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
