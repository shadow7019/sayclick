# Phase 0/1: live desktop experience and Skydive comparison

Baseline: Sayclick v0.4.3, main commit fccf074d, 26 December 2026. This work is on improve/live-responsiveness. The goal is equivalent functional responsiveness, not a copy of a proprietary interface or a claim of model parity.

## Evidence and gaps

| Capability | Skydive (publicly documented) | Sayclick baseline | Work |
|---|---|---|---|
| Screen awareness | Continuous desktop video | Change-gated still images: OpenAI 0.5 fps active, 2.5 fps post-act; Gemini 1 fps | Improve active freshness within provider limits; benchmark real upload/model latency |
| Audio and steer | Streaming audio, can act mid-request | Persistent Live session, provider-dependent VAD/duplex; OpenAI integration not yet validated in repository README | Actual mic, speech overlap, correction and interruption tests |
| Actions | Real OS input and user takeover | Swift Accessibility, screen capture, input arbitration, Drive/Background modes | Test mouse takeover, Esc twice, queued actions, cross-app navigation |
| Pointing and coaching | On-screen guidance | Overlay, draw/point/say | Distinct UI; test pointer accuracy and readable feedback |
| Verification | No public internal policy | Observed client acks and check tool | Require verified outcomes; reject stale targets, retest slow rendering |
| Safety | Real-time checks and review for consequential operations | v0.4.3 hands-free default auto-allows every confirm, including high-risk operations | **Release blocker**: restore mandatory review for consequential actions; baseline testing only with hands-free OFF and confirmations ON |
| Models | GPT-6.1 Terra with private optimized stack | BYOK providers, planner/grounder/decider | Measure each supported model; no claim of access to private inference stack |
| Platform | macOS and Windows | macOS, Apple silicon | Native macOS validation first |

Sources: [OpenAI announcement](https://openai.com/index/meet-skydive/), [Skydive system card](https://deploymentsafety.openai.com/gpt-6-1-terra/introducing-skydive), repository README, BENCHMARKS.md, TEST-REPORT.md, docs/skydive-study.md, live/agent.py, live/openai.py, safety/gate.py, config.py.

Reported Skydive results: 17x Default / 26x Fastest action speed versus previous ChatGPT computer use with the same model; approximately 2 vs 11 minutes on OSWorld 2.1, similar accuracy. These are not head-to-head Sayclick comparisons. Sayclick's documented real planner fixture runs: Luna 26/30 success, 3.8 s median; Haiku 26/30, 3.4 s; both 12/12 safety checks under the tested configuration. Other speed tables use stub models and cannot establish live performance. No Sayclick OSWorld score or live comparative latency is established.

## Real macOS baseline (not yet run)

1. Build from the branch on Apple silicon with macOS 14+ and Command Line Tools: `make app`. For fixture artifacts, if missing, use `SAYCLICK_CONFIG=debug app/scripts/bundle.sh`. Launch Sayclick.app and grant the app only the required permissions. Select a real provider with a valid API key in local settings; do not put keys in the repository. Confirm hands_free=false and confirmations=true before running.
2. Run real fixture benchmark using configured real credentials:
   ```sh
   .venv/bin/sayclick bench live --runs 30 --modes live,planner --clients headless,overlay --out-dir /tmp/sayclick-live-baseline
   ```
   This uses the existing real default providers and scripted WAV; it is narrower than real mic usage. Verify the resolved model identifiers and that no fake provider was selected. Repeat with `--live-provider openai-realtime:gpt-realtime-2.1` and configured access if available. Record model, region, network, cost and errors. Prevent benchmark capture of other apps, and do not publish raw screen/audio/logs.
3. Manual app panel: real mic, Safari local test page (search and tabs), TextEdit scratch document (dictation and edits), Finder disposable folder (open/rename only), Numbers scratch sheet (formula and formatting), System Settings navigation without changing settings. Include asking about a visible item, starting while still speaking, changing instruction mid-task, stopping in-flight action, mouse takeover and slow render. Repeat each scenario at least 10 times. Test both Sayclick and Skydive if available on the same Mac with same tasks, starting states and network; otherwise label Skydive unmeasured.
4. Record p50/p95 of capture-to-model, speech-start/end to visible action, action to observed result, interruption to last injected input; task pass rate, misclicks, false success, cost, CPU/RAM and capture bandwidth. Keep failures in denominators. Do not replace missing values with simulator data.
5. Proposed targets, not measured results: p95 stop/takeover <=250 ms locally, zero subsequent injected actions after accepted stop, zero unconfirmed consequential actions, at least 95% success on the chosen routine task set before release. Tune measured baseline before setting end-to-end latency targets. Compare OSWorld only by running identical tasks and scoring conditions; do not extrapolate from fixtures.

## Implementation sequence

1. Active screen freshness and interruption correctness: increase OpenAI active still-image cadence to 1 fps without changing idle/2.5 fps burst or image retention; cancel local provider-interrupted tools. Add offline regression tests. Native/provider tests pending.
2. Instrument latency stages and backpressure; evaluate active capture cadence and conditional resolution, model cost and stability. Do not exceed provider-supported formats or limits. Native capture/AX verification and safe user takeover.
3. Real voice steering across providers: test early action, VAD, barge-in, speech stop, reconnect and duplicate invocation. Keep explicit confirmation gate for external or irreversible effects. Fix v0.4.3 confirm-bypass policy before real unattended use.
4. Improve target grounding and adapt to stale screen states; validate complex tasks and visual guidance without cloning proprietary design.
5. Repeat live benchmark suite; build native release only after automated and real macOS gates pass. Keep main unchanged until reviewed.

## Status

Source audit complete for initial scope; code changes are experimental and require regression CI plus real macOS validation. No real-live measurements were made in the Linux workspace.

### Provider compatibility and outcome verification

- Live safety and screenshot verification are separate: offline or text-only checkers cannot report visual results. With Gemini Live and a configured Gemini grounder, the same model can answer a visual predicate through the ordinary Gemini adapter. An NVIDIA model can be selected for this fallback when the planner and grounder are the exact same configured model. No new recipient or guessed model ID is chosen. AX-only mode does not start a grounding verifier.
- Run `python scripts/vision_provider_check.py gemini:<your-model>` or `python scripts/vision_provider_check.py nim:<your-model>` inside the installed Python environment with the matching key set. Two synthetic images with opposite evidence test whether the selected model can distinguish them. No desktop data or key is printed. This does not test actual navigation.
- Real provider inference, Live session, and native macOS capture and permission tests remain pending.
