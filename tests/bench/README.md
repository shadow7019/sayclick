# Benchmarks under tests/bench

Two offline benches live here. Neither calls a model, the network, or real
input; the numbers they print measure Sayclick's own harness and fallbacks,
not any model. (`BENCHMARKS.md` at the repo root is a different, generated
page about speed and planner models — do not hand-edit it for these.)

- `everyday_requests/` — ten everyday spoken requests against a stub model
  and a simulated Mac (docs/bench-everyday.md).
- `grounding/` — grounding hit rate: how often a predicted point lands
  inside the target's box, and within a radius of its centre, broken down by
  the tier that would ground the click (`ax` element centre, `ocr` label
  centre, `som` numbered visual mark, `pixel` raw model coordinates).

## Grounding bench

```sh
python tests/bench/grounding/run_grounding.py                  # recorded fake predictions
python tests/bench/grounding/run_grounding.py --grounder som   # Set-of-Mark detection coverage
python tests/bench/grounding/run_grounding.py --grounder oracle
python tests/bench/grounding/run_grounding.py --json --radius 24
python -m pytest tests/bench/grounding/test_grounding_bench.py
```

The default cases are thirty synthetic scenes drawn in code
(`grounding/grounding_cases.py`) with known target boxes. Their recorded
predictions are fixed per-tier offsets — deliberately including misses and a
no-answer — so the printed hit rate (28/30 overall; ax 8/8, ocr 7/7, som
11/11, pixel 2/4) is a harness fixture, **not a model result**. The `som`
grounder is an oracle choosing among the marks `brain/som.py` detects, so
its 27/30 measures detection coverage (the misses are two low-contrast
light-grey buttons and a text-only link), not a model's mark choice. The
`centre` grounder is the no-skill baseline (1/30).

### Adding real screenshots and labels

1. Capture the screen the way the planner sees it: the masked frame
   (secure fields already masked), at the size sent to the model. Never
   label or commit a screenshot showing passwords, personal messages, or
   anything you would not paste into an issue. Prefer a fixture app or a
   throwaway account.
2. Put the images (PNG or JPEG) in a folder with a `labels.json`:

   ```json
   [
     {"id": "settings-save", "tier": "som", "instruction": "click Save",
      "image": "settings.png", "target": [812, 640, 120, 44],
      "prediction": [870, 662]},
     {"id": "canvas-brush", "tier": "pixel", "instruction": "click the brush tool",
      "image": "canvas.png", "target": [40, 110, 96, 72], "prediction": null}
   ]
   ```

   `target` is `[x, y, w, h]` in image pixels, origin top-left — the same
   convention as the AX element table. `tier` is the route that would ground
   this click in the product. `prediction` is optional: a recorded point
   from an earlier run, or `null` when the grounder did not answer. The
   loader rejects out-of-bounds boxes and unknown tiers rather than scoring
   a bad label as a miss.
3. Run it: `python tests/bench/grounding/run_grounding.py --cases path/to/folder`
   (add `--min-hit-rate 0.9` to gate CI on it).

### Plugging in a real grounder

Any callable `Case -> (x, y) | None` works with `score(cases, grounder)`.
For a grounder with the product's shape —
`async locate(target: str, frame: Frame) -> (x, y) | None`, as in
`live/resolve.py` — use the adapter, in your own script (this bench makes no
model calls of its own):

```python
import sys

sys.path.insert(0, "tests/bench/grounding")
from grounding_cases import synthetic_cases, load_cases
from run_grounding import locate_grounder, score

report = score(load_cases("my-labelled-screens"), locate_grounder(my_locate))
print(report.format_text())
```

To measure Set-of-Mark end to end (detection *and* model choice), have the
grounder annotate the case image with `sayclick.brain.som.set_of_marks`,
ask the model for `mark N`, and return `result.resolve_reply(reply)`.
