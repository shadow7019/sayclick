# Development architecture audit: path to a faster live desktop assistant

Audit baseline: development commit 0394852, 26 December 2026.
Scope: repository tree inventory (745 files, 604 Python/Swift/Rust files including tests), selective deep review of the live brain, planner, camera/screen capture, native client, action verification, provider catalog and CI. This is **not** an exhaustive line-by-line audit of all 745 files. Direct local clone was blocked by the environment's TLS trust configuration; reviewed source through GitHub. No API keys or real Mac runner are available locally; no new native/live benchmark results.

## Strengths to preserve
- Existing persistent Live mic and screen connection, separate planner/grounder/decider roles, streamed line dispatch, input generation checks, held-key release, local AX target resolution, multi-display capture and privacy masking.
- Existing frame ring, frame-change and heartbeat handling, action feedback and after-action checking; do not replace all of these with blind click loops.
- Existing provider adapters, key storage and explicit privacy/disclosure mechanisms. Model selection must not silently transmit desktop/mic data to an unapproved provider.

## Prioritized findings and work

| Priority | Gap (source) | Improvement and acceptance |
|---|---|---|
| P0 | Live `tool_check` ignored the post-action wait result and could check the old frame; `live/agent.py` | Require an observed fresh post-action frame, reject capture holds, serialize check with action batch and reject malformed probabilities. Implementation in this development update; regression tests added, execution pending. |
| P0 | CI runs on main/pull requests only; `.github/workflows/ci.yml` | Run existing read-only CI on this development branch too, cancel superseded dev runs. Validate Swift/Python builds before advancing. This is not real mic/API experience. |
| P0 | Default confirmation auto-approval (fixed in 0394852); explicit legacy reduced confirmations remain | Audit every execution path, including close, cancel, reconnect, queued batches, confirmation handling and the separate opt-out. No unconfirmed consequential actions in acceptance suite. |
| P0 | Live target refs are kept in `LiveAgent.refs`; raw-coordinate proximity is checked against all refs, not a frame-generation-scoped index; `live/agent.py`, `live/resolve.py` | Attach display/target/frame generation and stable AX identity to refs; re-resolve or reject after visual context changes. Limit ref cache. Ensure action uses observed target rather than a stale position. |
| P0 | Mic queue permits 500 chunks and silently drops newer input on overflow; `live/agent.py` | Measure queue audio duration/age and connection latency. If overloaded, stop pending action batches and request a clear repeat instead of running an incomplete utterance. Test device disconnect, slow socket and barge-in. |
| P1 | Live frame pump and audio pump have separate awaited sends; provider reconnect and closed-event handling differ; `live/agent.py`, `live/openai.py`, `live/gemini.py` | Supervise worker tasks, surface transport stalls, safely cancel in-flight work, reclaim queued input and resume only with user-visible state and a fresh frame. No automatic replay of consequential actions. |
| P1 | Screen cadence depends on provider image limits, change gate and capture rate; `Capture.swift`, `FrameGate.swift`, `live/agent.py` | Measure capture-to-model age, p95 first action latency and image spend. Improve freshness and newest-frame coalescing within provider limits; do not promise native video when the API supports only stills. |
| P1 | Persistent natural speech exists but provider capabilities differ; `live/__init__.py`, `Protocol.swift`, `BrainLaunch.swift` | Capability-aware Live selection, clear mic/working/reconnecting state, barge-in and continuation across a task. Qwen realtime backend is development-only; do not expose as working until real protocol, privacy disclosure and keys are verified. |
| P1 | NVIDIA/OpenRouter presets are candidates; catalog only filters OpenRouter/Vercel; `catalog.py`, `providers/nim.py` | Add provider/model connection and vision smoke checks, verify official model catalog and actual compatible API calls; expose supported models with accurate capability labels. Keep custom ID and local endpoints. |
| P1 | Planner path has observed completion checks, but Live can say done without a successful check; `brain/loop.py`, `live/agent.py` | Introduce shared task lifecycle with explicit requested outcomes, per-step observed evidence, completion verdict and actionable status. No success claims without observed completion; avoid repeat loops. |
| P2 | Cursor design changed but rendering and overlay timing unvalidated; `BuddyViews.swift`, `Overlay.swift` | Validate hotspot under display scaling/rotation, voice/activity indicators, reduce motion, pointer takeover, and responsive stop. Retain distinct SayClick artwork. |

## Test strategy
1. Get branch CI green, including native Swift and Python regression checks. CI may be unavailable or disabled for this fork; verify actual run status.
2. Run real provider connection/vision smoke checks with a synthetic non-private fixture and user-configured keys. These test API behavior only.
3. Use the same Mac, real microphone, display and providers for the scenario suite in [roadmap](live-experience-roadmap.md). No simulated model numbers in real latency or success reports.
4. Test the old and new branch on matched tasks; compare with Skydive only when the same tasks and conditions can be run. Document missing access, unsupported capabilities and failures.
5. Continue work from [checklist](development-checklist.md); no merge into main or release without review.

## Order of implementation
First correct verification and enable CI; next protect stale target refs, bound and report audio backpressure, then repair transport supervision and add provider capability tests; only after real baseline measurements tune speed. Publicly described functionality is a reference, not proof of the proprietary model's internal implementation.
