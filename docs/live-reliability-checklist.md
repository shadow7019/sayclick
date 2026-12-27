# SayClick reliability checklist

December 27, 2026 · improve/live-responsiveness · baseline 9fe205e · installed macOS 0.4.4 build 6

Functional input and screen reads used SayClick MCP only. No user screenshots, typed text, credentials or private logs are included. This is a focused engineering pass. Generic desktop autonomy remains unverified.

## Live macOS evidence

| Priority and issue | Cause or evidence | Change | Result and limits |
|---|---|---|---|
| P0 false completion | Offline unknown returned 0.5, which met the default completion threshold | Abstain on unknowns and ambiguous matches. Require a separate vision planner review, changed screen and explicit visible evidence after operations using the offline checker | Local MCP returned unsupported and null predictions after installation. Simulated wrong selection and correction passed. A planner can still misread a changed screen. |
| P0 continuous workflow | The old batch matcher missed numbered requests. A default Drive run allows only 30 turns | Recognize numbered batches, respect explicit limits and stop after three unusable replies. Add turn and response counters | [Local fixture](../benchmarks/workflow/README.md) on build 3 recorded 38/38, 38 selections, zero wrong, zero duplicate, 414 seconds including pauses. **Mixed run**. Autonomous item 1 only. The resumed runner stalled on item 2 and was stopped. Direct MCP batches selected and advanced items 2–38 with 74 acknowledged clicks. No independent autonomous completion. |
| P0 wrong pointer | During the build 4 ad test the pointer reached another window. Planner context included global coordinates frozen at task start | Convert fresh client pointer reports to frame pixels before planner normalization. Exclude raw global pointer from hints | Cropped and negative-origin regression passed. Build 5 modal retest interrupted by user input. Causal link to the miss remains unproven. No verified autonomous modal dismissal. |
| P0 stops without context | Stop previously discarded interruption source | Preserve previous notes and append a fixed reason after cancellation | Build 4 MCP stop and build 5 user input both returned stopped with the correct reason. No auto-resume. Physical stop latency unmeasured. |
| P1 disappearing active app | macOS sends state only on change. A two-second expiry made stable app names disappear | Report last known app and state age separately. Clear app on an omitted field | Build 4 first pass verified Calculator, Notes and Safari. Finder and System Settings returned unknown. Build 5 retry verified Finder, System Settings and Safari, 3/3. Chrome absent from standard application locations. |
| P1 capture latency | Prior MCP observations lacked timing information | Include frame age, dimensions and change flag | Build 5 observations after three switches reported 22, 6 and 37 ms at 1600×1041. These are brain-side ages at observation, not round-trip latency or a stale-frame guarantee. Initial relaunch briefly returned no frame. |
| P1 navigation and consent | Browser switched during an open call that reported interruption | Check actual state before replay. Use existing navigation ledger | One local fixture load in server log. Dropdown opened and highlighted List. Return waited for confirmation, cancelled via Stop. Both scroll axes requested but displacement not verified. |
| P1 permissions and installation | Stale running code preceded fetched fixes | Installed signed app at the same path with matching designated requirement and bundle identifier ai.sayclick.app | Strict signature check passed. Readiness reported Accessibility, Screen Recording and microphone allowed. No permission changes. Cold-start and clean-install onboarding untested. |
| P2 performance | Single active sample on build 3 | Retain change-based state reporting | App 16.8% CPU, 48,816 KiB RSS. Python brain 2.1% CPU, 43,264 KiB RSS. No sustained load or battery measurement. |

## Provider, native and offline checks

| Priority and issue | Cause | Change and evidence | Status |
|---|---|---|---|
| P0 quota, transient errors, duplication | Gemini previously returned 429. Retrying after dispatch can repeat input | Fetched 9fe205e handles hard quota and opt-in same-provider fallback. Added simulated before/after-dispatch checks. Clarified 503 guidance | Mocked tests passed. No live quota exhaustion, provider fallback or NIM endpoint test. No provider switch configured. |
| P1 model capabilities | NIM inherited blanket image support | Reject image requests for two known text-only Nemotron IDs before encoding. Show offline checker limitations in Settings | Mocked vision and text cases passed. Unknown IDs still need a vision probe. |
| P1 provider onboarding | Hand-maintained list omitted NVIDIA NIM | Populate picker from provider registry. Exercise both confirmation policies and OS-specific labels in VoiceOver tests | Targeted tests passed. Saved consent unchanged. |
| P2 reply sizing | Long previews displaced controls | Six-line preview with full selectable expanded response and history, remember window frame | Compiled and signed. Visual review of long answers outstanding. Existing branding retained. |
| P1 voice | Native synthesis test waited indefinitely for final buffer | Bound render wait, retain synthesizer, synchronize late callbacks | See results below. Actual spoken interruption, dictation and live voice unverified. |
| P2 remaining coverage | Focused pass | Harness2 and separate Appium desktop control were not used | Multi-display physical tests, custom logo, sustained energy profiling, full pause/resume UI and general cross-app workflows remain open. |

## Reproduction

Use the repository development environment and the fixture instructions. The Python tests use a recording executor and synthetic frames. The 38-step regression checks changed frames and loop continuity, not model accuracy. The Swift tests exercise native units and view accessibility. Neither counts as live desktop task completion.

- Python focused regression run passed 518 tests in 15.68 seconds. Ruff and git diff whitespace checks passed.
- Swift combined run reported 63 core and 22 app tests passing. The client group reported 73 tests with one speech timeout and an opt-in live AX test skipped. The isolated masking and web-focus run passed 60 tests. Counts overlap across runs. Speech no longer hangs the runner, but a final audio buffer did not arrive within 12 seconds. Installed voice enumeration succeeded.
- The MCP status can include progress.turn, coordinate_space, lines_processed and screen_responses. A processed line does not imply that its action succeeded.

```sh
python -m pytest tests/test_{screen_review,local_decider,model_blip_retry,continuation_intent,quota_navigation_recovery,mcp_decide_label,mcp_task_outcome,brain,coordinates,frame_hold_recovery,frames_held,stop_before_send,navigation_dedup,general_navigation,gemini_providers,nim_provider,vision_check,session_audio_stop,voice_session_errors,frame_receive,frame_notifications,frame_wait_budget,repeat_guard_retype,live_grounding_diagnostics,live_visual_verifier,local_decider_word_forms,safety_decider_fallback,gate_focus_holds}.py
app/scripts/test.sh --filter 'MappingAndPlan|ControlPermission|PointerTolerance|HistoryView|Answer|Capture|EmergencyStop|ElementTable|Onboarding|CompanionNotice|Interruption|SecureFieldMaskTests|SecureFieldWebFocus|SpokenReplyTests'
```

## Build 6 follow-up

| Priority and issue | Cause | Fix | Evidence and status |
|---|---|---|---|
| P0 inaccurate targeting | Without accessible elements the vision planner estimated label positions | Supply bounded on-device Vision text centers from the same masked frame in planner coordinates, outside the run log | Native synthetic image and coordinate tests passed. Live Safari selected three correct labels. The contribution of OCR alone was not isolated. |
| P0 stale geometry | The 1.5 second shortcut preceded display checks | Check geometry before age | Automated display switch and resize passed. Physical monitor changes untested. |
| P0 stalled batch | Wait commands counted as usable even without an action. First-N wording missed the batch matcher | Prompt for a different approach after two idle turns and stop at five. Exempt explicit monitoring | Simulated wait loop and explicit wait passed. See the follow-up below for inputs that leave the screen unchanged. |
| P1 quota diagnostics | Provider body appended to actionable guidance | Omit raw quota payload | Regression passed. A live 429 stopped the original task after selecting item 3. After reinstall a separate planner request advanced once to item 4 without replaying the selection. MCP observation confirmed 3 completed, 3 selections, 0 wrong, 0 duplicate, 169 s including interruption. Uninterrupted 38-item autonomy remains open. |
| P2 speech test timeout | Synthesizer finished with one frame instead of zero | Accept either sentinel and retain audio peak and length assertions | Focused Swift groups reported 63 core, 73 client and 22 app tests, no failures, one opt-in skip. This tests synthesis, not live microphone interruption. |

Final focused Python run with SAYCLICK_TEST_VISION=1 added test_label_centers, test_server and test_inspect_never_aborts to the preceding command. 556 passed in 18.65 seconds. Signed build 6 was installed and verified. Desktop tests used SayClick MCP only.

## Batch follow-up after build 6

For batch tasks without explicit monitoring, warn the planner after two action turns without a screen change and stop before a sixth. A changed frame resets the count. Recording-backend tests stopped five distinct clicks on a static screen and allowed seven with changing frames. Unrelated animation can reset the count. Live Safari validation remains open.
