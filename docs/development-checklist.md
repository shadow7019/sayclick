# SayClick development checklist

Branch: `improve/live-responsiveness` — do not merge into main until native testing and review.
Goal: a fast, natural, single-click voice and desktop assistant with its own interface. Use actual model calls and desktop tasks for acceptance, not simulated scores.

Status: [x] completed/verified at the stated level, [ ] pending. Code implemented is not the same as native validation.

## P0 — Basic functionality (release blockers, supersedes polish)
Reported on Mac with Gemini and NVIDIA keys: Gmail/Safari targets not recognized, tasks not completed, repeated acknowledgments, cramped answers, missing Accessibility onboarding. Native root causes remain unverified. Initial code fixes below address specific failure paths.
- [ ] Verify permission preflight and onboarding for Accessibility, Screen Recording and Microphone; provide settings links and recheck after grant. Existing prompt/link and recheck were confirmed in source; updated the permission explanation and made continuing without grants explicit. Live now shares the spoken-input permission preflight instead of starting with a blocked screen; added a native test (Mac UI/build pending).
- [ ] Trace screenshot capture through provider request; reject blank/stale frames and incompatible text-only models with actionable errors.
- [ ] Combine AX tree, active app/window identity and screenshot grounding; support deterministic app launch and browser navigation when appropriate. Live now documents the existing open command and verifies navigation; named tab AX matching requires matching tab roles/names, avoids ambiguous/disabled matches, and falls back to visual grounding. Focused isolated Python checks passed; native tab discovery pending. AX lookups now retain their starting screenshot and app/display context; macOS reports the mapping display, rejects a changed app/mapping during an AX query, prioritizes the focused window, and reports disabled elements. Native compilation and desktop validation pending.
- [ ] Implement bounded plan-act-observe-verify loop; do not report success without evidence. Live action failure replies now expose completed/failed/remaining line counts; partial-batch replays are refused, lookup retries limited to two, uncertain/denied actions are not repeated within the user turn, and six failures block further acts until a new request. New voice turns stop remaining old-batch steps. Checks reject uncertain probabilities (0.25–0.75), app/context transitions and significant visual changes; exact thresholds need native calibration. Direct Live actions no longer instantiate the planner model, while the configured safety decider remains mandatory. Delegates are tracked by job and outcome; duplicate requests do not restart the same task, and needs_input is not completion. Ten focused isolated checks passed (actual methods with fixture sessions, including non-duplex spoken Stop and direct-action planner independence); native task completion remains pending.
- [ ] Deduplicate final utterances and acknowledgments by turn; prevent playback feedback from creating new user turns. Duplicate final transcript and say payloads within the same turn now suppressed; focused isolated checks passed. Gemini now selects one transcript source per reply and falls back to model text only if there is no audio transcript. Added bounded, optional NumPy playback-reference subtraction before provider mic input for highly correlated PCM loopback; uncertain inputs pass through and residual overlap is preserved. Five focused synthetic echo checks and two isolated Gemini event checks passed (direct calls, no pytest installed). Real acoustic echo, voice interruptions and provider-native repetition still require native testing.
- [ ] Provide expandable, scrollable conversation history with full responses. Live written/final text now retains up to 12,000 characters and appears in the existing selectable, scrollable answer card without the six-line truncation; full multi-turn history and native layout verification pending.
- [ ] Native acceptance: open Gmail, switch to existing Safari tab, launch Finder, identify visible controls, answer a screen question, complete a multi-step task; test both Gemini and NVIDIA vision-capable configurations. Record failures and evidence; no simulated pass claims.

## 0. Comparison and development setup
- [x] Audit initial SayClick source, published benchmarks and available Skydive documentation.
- [x] Inventory repository and review core architecture; document remaining gaps in [architecture audit](architecture-audit.md).
- [x] Distinguish real planner fixture data, simulated data and published external benchmarks.
- [x] Create development branch and verify GitHub write access.
- [x] Push first development commit (cc7b1f1); main unchanged.
- [x] Document same-Mac, same-task real-world test protocol in [roadmap](live-experience-roadmap.md).
- [ ] Measure unmodified SayClick on a real Mac with real providers and compare against Skydive on matched tasks, if accessible.

## 1. Natural Live experience
- [x] Implement single-click mic start/stop for Live, retaining local-only voice behavior.
- [x] Wire OpenAI Realtime spoken-response preference through backend startup.
- [x] Increase active OpenAI screen cadence from 0.5 to 1 fps; retain existing post-action burst behavior.
- [x] Implement cancellation of local tool tasks on provider interruption.
- [x] Add offline regression test cases for changes; Python syntax checks performed for the prepared source files.
- [x] Configure existing CI to run on development-branch pushes; verify actual workflow availability/results.
- [ ] Run regression suite on combined commit and build Swift application natively.
- [ ] Verify mic activation, continuous listening, speech overlap, mid-task correction, recovery and stop/takeover on Mac.
- [x] Implement fresh-frame-only Live completion checks and add focused regression cases (execution pending).
- [ ] Verify tasks continue until observed completion, with no false success or repeated commands. Added recovery bookkeeping and stronger verification as above; ambiguous action outcomes require inspection, not automatic replay.
- [x] Implement capped, expiring target refs with display/context and local pixel validation. Reject stale or changed visual-grounder source frames.
- [ ] Verify AX identity and target accuracy on a real desktop, including moving controls and look-alike targets.
- [x] Bound queued mic audio to 1.5 seconds; surface overload, stop partial instructions and supervise transport workers. Four focused sandbox checks passed using the actual LiveAgent methods with local fixture inputs.
- [ ] Verify graceful stop/restart and microphone behavior on a real provider under network load.
- [ ] Instrument capture, planner, grounding, injection, verification and interruption latency; measure p50/p95.
- [ ] Tune screen freshness/backpressure using real latency, cost and visual quality.
- [ ] Validate target grounding and stale-frame safeguards. Four additional focused isolated checks with actual resolver/reference methods and a fixture session passed: app switch during AX lookup, changed pixels after AX lookup, held-frame/visual app-switch rejection, and region/stale-frame reference invalidation. Live target frames must be unheld and at most 3 seconds old; native latency and frame-heartbeat behavior still require measurement.
- [x] Implement a distinct, precise blue agent arrow with hotspot-aligned motion and retained state indicators.
- [ ] Build and inspect the new cursor on macOS (light/dark, scaled display, listening, working, paused and error states).

## 2. Provider integration and simple setup
- [x] Reuse existing NVIDIA NIM adapter and Keychain support.
- [x] Add candidate NVIDIA, Qwen and Mistral planner presets and clarify planner versus Live voice capability.
- [ ] Verify supported model IDs, licenses, vision/function calling and availability against current provider documentation/catalogs.
- [ ] Build capability-aware provider discovery/model selection and a connection test; keep custom model endpoints.
- [ ] Validate each advertised preset using actual provider API calls with user-provided keys stored securely on-device.
- [ ] Add or validate practical local/hosted open-model backends; distinguish native duplex voice from STT → planner → TTS.
- [ ] Test rate limits, authentication failures, fallback, key isolation, and provider switching without losing task context.
- [ ] Record quality/latency/cost per tested provider; do not claim universal model compatibility.

## 3. Safety and reliability (release blockers)
- [x] Implement hands-free confirmation preservation; update README, settings, CLI and safety regression cases. Explicit legacy reduced-confirmation settings remain separate.
- [x] Run six focused hands-free gate regression functions against repository source on Linux; all pass. Python syntax checks pass.
- [ ] Execute full safety regression suite and audit all confirmation paths and legacy settings before release.
- [ ] Verify user override/cancellation stops further injected input immediately (target p95 ≤250 ms locally).
- [ ] Test permissions, safe default behavior, irreversible actions, credentials, purchases and message sending with disposable fixtures.
- [ ] Test untrusted screen content, error recovery and verification failures; no silent false success.
- [ ] Confirm no keys, raw screen/audio or private logs enter repository or telemetry.

## 4. Real native benchmark and release
- [ ] Native macOS build and live provider smoke tests (real microphone and display).
- [ ] Repeat matched browser, text editor, Finder, spreadsheet and settings-navigation scenarios; report completion and error rates.
- [ ] Compare with published Skydive results separately from any direct measurements; do not infer head-to-head parity.
- [ ] Fix regressions and document known limitations.
- [ ] Review development changes and obtain approval before merging main or releasing.

## Current evidence
The first development commit is present on GitHub; main was unchanged at verification. Native Swift compilation, full regression execution, model API tests, real Mac interaction and direct Skydive parity remain unverified. Update this checklist only when the stated evidence exists.


## Final code-side follow-up (native acceptance still open)

- [x] Separate safety and visual outcome checking. Offline/text-only checkers cannot verify screenshots; same-recipient Gemini/NIM fallback and synthetic visual predicate diagnostic added. Nine isolated checks passed in the prior batch.
- [x] Harden deterministic AX matching: Unicode terms, complete named matches, role constraints and ambiguity fallback rather than arbitrary clicks. Distinguish a provider timeout, unavailable configured grounder or invalid vision reply from a legitimate target miss.
- [x] Add a Live-model field and configured grounder/safety model visibility to Settings, Keychain routing for the configured jobs, NVIDIA key-check route, an explicit saved-key connection check (no desktop data), and Live grounder recipient disclosure. Surface backend startup failures in the answer card. Settings also provides an explicit permission recheck and prompts for Accessibility after the user clicks Open. Native Swift validation remains pending.
- [x] Add expandable, bounded in-memory conversation history with full agent responses, final Live user transcripts and a clear control. No new persistent conversation store.
- [x] Allow Live to steer its active delegated task with a new final user utterance only; preserve safety checks and reject duplicate steering. Add per-tool p50/p95 latency summaries (no real latency measurements yet). Ten focused isolated checks passed in this batch (four new tests and six baseline AX examples; fixture dependencies, not a full regression suite).
- [ ] Verify model listings and exact chosen model access using the user's on-device credentials, then run the synthetic vision checks and the same-Mac native acceptance tasks. Native macOS build, permissions, real screen/mic, acoustic echo, provider quotas and cross-app task success remain unverified.
- [ ] Review full safety and release gates before merging. The user requested focused sandbox checks only, not a full regression run.


## General desktop navigation (not browser-specific)

- Shared navigation path now covers named apps, folders, known URLs, app controls, tabs, menu items, dialogs and file selection through the visible file browser or Open dialog. Live's new read-only `inspect` tool reports the current app, mode, capture scope and bounded named AX controls without field values; it is evidence, not a click instruction.
- Deterministic AX matching distinguishes radio buttons from tabs, sliders, dropdowns, menu items, rows and cells, ranks exact labels above partial names, and does not match an editable field by its contents. Whole-display AX queries prefer the focused window and reject window changes during the query. Private capture retains its existing scope.
- Background workspace navigation follows the app, link handler or Finder even if it is still launching; unknown handlers cannot silently route keys into the old/frontmost app. Exact installed/running app identity must be unique.
- Native acceptance matrix: open/switch apps (Finder, Notes, Calculator, a third-party app); navigate multiple windows in one app; move across folders and choose a document through Open; open and navigate app menus, dialogs, controls, lists and tabs; verify the correct context after every transition and test hidden/ambiguous targets and private capture refusal. No arbitrary file launching or automatic expansion of capture scope. Test on both Gemini and NVIDIA configurations. Native macOS/provider testing is still required.

Focused sandbox evidence: four new general-navigation tests and two pre-existing AX matching tests passed, using the actual resolver and instant grammar and an isolated Live inspection method with a fixture session. Python syntax checks passed. Native Swift tests have been added but not run here.
