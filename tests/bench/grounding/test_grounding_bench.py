"""Grounding hit-rate bench (run_grounding.py) over synthetic labelled cases.

RECORDED counts are the measured result for the recorded fakes and for
Set-of-Mark detection coverage. A change that moves them fails here until
the counts and ../README.md are updated together, like the everyday bench.
"""

import json

import pytest
from PIL import Image

from grounding_cases import TIERS, load_cases, synthetic_cases
from run_grounding import centre, locate_grounder, main, oracle, recorded, score, som_grounder

CASES = synthetic_cases()


def test_fixture_shape():
    assert len(CASES) == 30
    assert len({c.id for c in CASES}) == 30
    assert {c.tier for c in CASES} == set(TIERS)
    for case in CASES:
        x, y, w, h = case.target
        assert 0 <= x and 0 <= y and x + w <= case.image.width and y + h <= case.image.height


def test_recorded_hit_rate_per_tier():
    report = score(CASES, recorded)
    data = report.as_dict()
    assert data["overall"]["hit_box"] == 28 and data["overall"]["cases"] == 30
    assert data["overall"]["no_prediction"] == 1
    per_tier = {tier: (b["hit_box"], b["cases"]) for tier, b in data["per_tier"].items()}
    assert per_tier == {"ax": (8, 8), "ocr": (7, 7), "som": (11, 11), "pixel": (2, 4)}
    assert data["misses"] == ["canvas-tool-5", "canvas-tool-7"]


def test_oracle_is_perfect_and_centre_baseline_is_not():
    assert score(CASES, oracle).as_dict()["overall"]["hit_box_rate"] == 1.0
    assert score(CASES, centre).as_dict()["overall"]["hit_box"] == 1


def test_radius_credit_is_separate_from_box_hit():
    # canvas-tool-5's recorded guess is outside its box but within 80px.
    near = score(CASES, recorded, radius=80).as_dict()
    far = score(CASES, recorded, radius=8).as_dict()
    assert near["overall"]["hit_radius"] > far["overall"]["hit_radius"]
    assert near["overall"]["hit_box"] == far["overall"]["hit_box"] == 28


def test_som_detection_coverage():
    """A mark over every som/pixel target; the misses are two low-contrast
    light-grey buttons and a text-only link (OCR's job, not contour's)."""
    data = score(CASES, som_grounder()).as_dict()
    assert data["per_tier"]["som"]["hit_box"] == data["per_tier"]["som"]["cases"] == 11
    assert data["per_tier"]["pixel"]["hit_box"] == 4
    assert data["overall"]["hit_box"] == 27
    assert data["misses"] == ["form-cancel", "dialog-keep", "dialog-details-link"]


def test_locate_grounder_adapts_async_locate():
    seen = []

    async def fake_locate(target, frame):
        seen.append((target, frame.width, frame.height))
        return (10, 10)

    report = score(CASES[:2], locate_grounder(fake_locate))
    assert len(seen) == 2 and seen[0][0] == CASES[0].instruction
    assert report.rows[0].prediction == (10, 10)


def write_real_cases(tmp_path, entries):
    Image.new("RGB", (400, 300), (240, 240, 240)).save(tmp_path / "shot.png")
    (tmp_path / "labels.json").write_text(json.dumps(entries))
    return tmp_path


def test_load_real_cases(tmp_path):
    root = write_real_cases(
        tmp_path,
        [
            {
                "id": "save",
                "tier": "som",
                "instruction": "click Save",
                "image": "shot.png",
                "target": [100, 80, 120, 44],
                "prediction": [165, 100],
            },
            {
                "id": "quit",
                "tier": "pixel",
                "instruction": "click Quit",
                "image": "shot.png",
                "target": [20, 240, 90, 40],
                "prediction": None,
            },
        ],
    )
    cases = load_cases(root)
    assert [c.id for c in cases] == ["save", "quit"]
    assert cases[0].centre == (160, 102) and cases[1].prediction is None
    assert score(cases, recorded).as_dict()["overall"]["hit_box"] == 1


@pytest.mark.parametrize(
    "entry",
    [
        {"id": "x", "tier": "som", "instruction": "i", "image": "shot.png", "target": [390, 0, 40, 40]},
        {"id": "x", "tier": "guess", "instruction": "i", "image": "shot.png", "target": [0, 0, 40, 40]},
        {"id": "x", "tier": "som", "instruction": "i", "image": "shot.png", "target": [0, 0, 0, 40]},
    ],
)
def test_load_real_cases_rejects_bad_labels(tmp_path, entry):
    with pytest.raises(ValueError):
        load_cases(write_real_cases(tmp_path, [entry]))


def test_cli_recorded_and_min_hit_rate(capsys):
    assert main(["--grounder", "recorded"]) == 0
    out = capsys.readouterr().out
    assert "box 28/30" in out and "pixel" in out
    assert main(["--grounder", "oracle", "--min-hit-rate", "0.99"]) == 0
    capsys.readouterr()
    assert main(["--grounder", "centre", "--min-hit-rate", "0.5"]) == 1


def test_cli_json(capsys):
    assert main(["--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["overall"]["cases"] == 30 and set(data["per_tier"]) == set(TIERS)
