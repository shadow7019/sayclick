# Sayclick — test & build report
23 Dec 2026, Linux x86_64, Python 3.12.3. Sayclick is a Mac-only fork of Freefall by Walid Boulanouar (MIT).

## Tests (pytest, full suite, same environment both runs)
- Baseline (upstream Freefall, before rename): **7,099 passed, 51 skipped, 5 failed** (7,155 total).
- After rename + Mac-only removal + verify-after-act: **7,011 passed, 41 skipped, 10 failed** in the full run; the 5 extra failures (gate/lines parity fixtures, self-launch obfuscation case, release-workflow test) were then fixed and those files re-run green. A final full-suite re-run after those fixes was not done; targeted re-runs: gate parity, lines parity, gate self-launch, version — all pass.
- The 5 baseline failures are environment-related, present before any change: proxy env vars (`NO_PROXY` with bracketed IPv6) break httpx URL parsing in 3 doctor/local tests, 1 root-user writable-folder test, 1 speech-model cleanup test. With proxy vars unset, `sayclick doctor` exits 0.
- Removed with Windows/Linux clients: 10 platform test files (MSI/AppImage/Windows-pacing/site-facts) and 3 platform tests in shared files. That accounts for the lower total vs baseline. New: `tests/test_verify_after_act.py` (4 tests).
- macOS-only modules (Quartz etc.) are absent on Linux; related tests skip or mock. The Swift macOS app was textually renamed (SayclickApp/Client/Core, plists, entitlements) but **cannot compile on Linux — not built, not faked**. It needs a Mac (Xcode/Swift toolchain) to build and sign.

## Build artifacts (built here, in `dist/`, gitignored)
- `sayclick-0.3.0-py3-none-any.whl` — 490,827 bytes — sha256 `238863a0819b1d5e1e61726c50f21f7b8967e2583bb6c0cb3bab03d48d81e5c9`
- `sayclick-0.3.0.tar.gz` (sdist) — 960,853 bytes — sha256 `0ee27749fd0d823c60fc040c1540fa624e4c66c22056a75100b3924c918017f6`
- No Linux AppImage / Windows MSI: product is Mac-only by decision; `clients/windows` and `clients/linux` deleted, release workflow keeps only the macOS DMG job.

## Installed-CLI smoke test
Wheel installed into a clean venv: `sayclick --version` → `sayclick 0.3.0`; `sayclick --help` lists run/doctor/models/replay/bench/serve/speech-model/mcp/update/notes. `freefall` kept as a CLI alias.
Offline demo (`sayclick run --provider fake:demo --decider local --text hi`) starts in dry-run and exits 2 on Linux with `capture unavailable: No module named 'Quartz'` — screen capture is macOS-only, so the demo cannot complete here; demo logic is covered by `tests/test_demo_coordinates.py`. No API keys used anywhere.

## What was renamed / changed
- 623 files: package `src/freefall` → `src/sayclick`, CLI `sayclick` (+ `freefall` alias), Swift targets, Rust shared protocol/core, docs, packaging, MCP/config/readiness paths, env vars `SAYCLICK_*`.
- README: Sayclick logo (`assets/sayclick-logo.webp`), tagline "Say it. It clicks.", Mac-only positioning (macOS 14+, Apple silicon; Intel on roadmap), sponsor banner removed, upstream URLs → shadow7019/sayclick, attribution kept. LICENSE unchanged (MIT, Freefall contributors).
- Verify-after-act: client acks reporting `verified:false`, short `typed_chars`, or `clicked:false` now error as `unverified_action` instead of reporting ok (see `docs/VERIFY-AFTER-ACT.md`); clients still need to populate observations.
- Self-launch safety gate blocks both `sayclick` and legacy `freefall` agent commands, including obfuscated spellings.

## Known limitations
- Swift app unbuilt (Linux); DMG/signing/notarisation need a Mac + Apple Developer ID.
- Brain still contains some Windows-era code paths (shared, harmless on Mac); product surface is Mac-only.
- Logo is the chosen concept raster; final vector/icon set still to do.
- Docs comparison pages still carry upstream marketing claims in places; rewrite pending.

## Push (not done — gh not authenticated here)
```bash
cd ~/workspace/freefall-redesign/sayclick
gh auth login
gh repo create shadow7019/sayclick --public --source=. --remote=origin --push
# or, if the repo already exists:
git remote add origin https://github.com/shadow7019/sayclick.git
git push -u origin main
```
Commits: import → rebrand → verify-after-act → Mac-only → CLI text → gate/parity fixes.

## Hardening pass (23 Dec 2026, later)
- **Hands-free opt-in** (off by default): config `hands_free`, `SAYCLICK_HANDS_FREE=1`, CLI `--hands-free`, session.create `hands_free` (owner-only to enable, anyone may disable = kill switch), Swift menu-bar + Settings toggles (textual, unbuilt on Linux), mode echoed in `session.created`. Routine actions auto-run even when the risk score alone crosses the threshold; send/delete/submit/pay/credentials/quit-close/unknown-focus still confirm. Bug found & fixed en route: a high risk score masked the risky-target floor reason, which would have let hands-free wave a Send press through — floor now takes precedence.
- **Verify-after-act completed (brain/protocol):** `observed` schema in protocol JSON; malformed observations fail closed; `opened/scrolled/landed:false` also error. Swift client still must populate observations (textual only here).
- **Bugs fixed:** bracketed-IPv6 `NO_PROXY` crashed httpx (`InvalidURL`) — sanitized in config load + pooled client; this was 4 of the 5 pre-existing failures. Root-user writable-folder test now skips under uid 0 (code was correct). Speech-cleanup failure did not reproduce.
- **Limitations removed/raised:** turns default 6/10 → 20/30 and `max_turns=-1` unlimited; `max_seconds` 120 → 600 and negative = no limit; `max_tokens` 600 → 2000; wait cap 10s → 120s; point/open text 200 → 1000 chars; label/draw text 120 → 500; strokes/turn 6 → 24, points 40 → 200; per-app notes 10 apps/5 lines/200 chars → 100/50/2000; pointer presses 2 → 5. Python + Rust caps and lines parity fixture updated together.
- **Limitations kept, with reason:** type cap 2000 chars (safety-gate scan perf budgets; 8000 broke them); risky-action confirmations, verify-after-act, self-launch gate, egress allowlists, credential protections (safety); Swift app build/signing/DMG and Intel Mac (need a Mac / Apple Developer ID).
- **Tests:** before (post-rename report): 7,011 passed, 41 skipped, 10 failed (5 then fixed targeted). Final full suite (parallel, 4 workers): **7,032 passed, 42 skipped, 2 failed** — one draw-cap test since fixed and re-run green, one Windows-deny perf test that passes serially (parallel-load flake). New tests: `tests/test_hands_free.py`, `tests/test_hardening_edges.py`.
- **Artifacts rebuilt:** `sayclick-0.3.0-py3-none-any.whl` 492,863 B sha256 `e5c5c506…086a7`; `sayclick-0.3.0.tar.gz` 965,301 B sha256 `3b7b67eb…def2f2a`. Clean-venv install smoke: `sayclick 0.3.0`, `--hands-free` in help, gate routine=allow / Send=confirm.
- Not pushed (parent handles push via API helper).
