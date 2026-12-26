# How ChatGPT Skydive works — and how Sayclick rebuilds it open-source

A study of OpenAI's Skydive (ChatGPT desktop, announced 14 Dec 2026): what it
does, how its reasoning loop is built, and function-by-function where Sayclick
implements the same behavior with your own key. Facts about Skydive come from
OpenAI's own help pages and press coverage listed at the end; Sayclick claims
point at the code in this repository.

## 1. What Skydive is

Skydive is a feature of the ChatGPT desktop app that turns speech or typed
text into actions on your computer. You ask, and with your permission it sees
the screen and operates it with its own cursor: clicks, types, scrolls,
switches apps. It can either *guide* you — pointing, drawing and writing on an
overlay while you do the clicking — or *do it for you*. It starts acting
before you finish speaking, and you steer it mid-task by talking over it.

Availability: ChatGPT Pro 100/200/500 and Business Premium seats (EEA/UK/
Switzerland: Business Premium only). At launch (14 Dec 2026) it was Mac-only
(macOS 26+, Apple silicon); by 24 Dec 2026 OpenAI's help page also documents a
Windows version. There is no Linux version. Pro 500 gets a "Fastest" model
speed; usage shares an allowance with ChatGPT Work and Codex, and beyond it
burns credits (50/min at Default speed, 500/min at Fastest).

## 2. The architecture OpenAI describes

The part OpenAI talks about publicly, and what it means:

- **A live screen stream, not a screenshot loop.** The previous computer-use
  agents ran a four-step cycle: capture a static screenshot → upload it for
  inference → post one action → capture another screenshot to verify. Skydive
  streams the desktop as video (change-gated frames) plus raw voice audio, so
  the model watches effects land as it acts and tracks the passage of time.
  Step one of a task can begin before the speaker finishes the sentence.
- **Its own pointer.** Skydive moves a cursor of its own ("using its own
  cursor", per OpenAI's help center). You can grab the mouse to pause it; it
  may retake the pointer when you stop moving. Esc twice within a second, or
  the Stop button, ends the task.
- **An overlay for guidance.** A transparent layer draws circles, arrows,
  numbered pointers and text notes over the app being discussed. Guidance and
  acting are the same interface at different autonomy levels.
- **Zero per-app integration.** It works by pixels and OS-level input in any
  app — no plugins, no APIs, no accessibility contract required.
- **Two speed dials.** Model speed (Default/Fastest) and Action speed
  (Deliberate/Balanced/Fast) are independent; Action speed tunes the pointer
  and typing cadence so a person can watch each step.
- **Real-time safety classifiers.** OpenAI states screen video and mic audio
  are never retained or trained on; real-time classifiers can block an action
  instantly and keep text transcripts, screen summaries and action records
  for review. Irreversible actions (sending a message, permanent deletion)
  pause for several seconds of human confirmation.
- **Metering.** Allowance notices from 10% up, an automatic pause at 50% to
  confirm continuing, no hard stop at 100% (it warns and bills credits), and
  background listening drains the allowance even in silence.

What OpenAI does *not* publish: the planner's prompt text, the exact model,
the verification policy, and the safety classifier rules. Those are inferred
here from behavior, and Sayclick writes its own equivalents in code you can
read.

## 3. How the reasoning and answering loop works

Skydive's observable loop, reconstructed from its behavior:

1. **Intent.** Voice (partial transcripts while you speak) or typed text
   frames the task. The request can be an action ("turn dark mode on"), a
   question ("where do I change the chart type?"), or a redirect mid-task
   ("keep the bar chart, put the legend on the right").
2. **Question vs. task.** A question is answered in writing/overlay and the
   loop ends; a task produces actions. The same intake serves both.
3. **Plan-as-you-go.** Rather than a fixed plan up front, the agent emits the
   next short horizon of primitive actions (move, click, type, key press,
   scroll), executes them as they are produced against the live screen, and
   re-plans from what changed. Evidence: tasks start mid-sentence and users
   redirect mid-flight with words, which only works if planning is continuous.
4. **Verification.** OpenAI's own numbers show accuracy did not improve over
   the older loop — Skydive is a *speed* rebuild. Its documented failure
   modes are missed subtle constraints and guessing when an app renders
   slowly, which is exactly what a verify-after-act check catches: an action
   is not "done" until the screen shows it landed.
5. **Answering.** Results are reported on screen (overlay, or a written
   reply), with spoken replies only when asked; edits happen directly in your
   apps.

Sayclick implements the same loop shape, explicitly:

- `src/sayclick/brain/loop.py` — the planner writes short command lines that
  execute the moment each line is finished, while it keeps writing; a fresh
  frame closes the loop (the `frames_per_turn`, stale-frame and
  app-response-timeout machinery).
- `src/sayclick/audio/` — partial transcripts are checked while you speak and
  the agent starts before the utterance ends (`audio/early.py`,
  `audio/utterance.py`).
- `src/sayclick/decide/` — a second, fast model lane answers quick judgments
  (is this risky? did it land? is it for me?) so the big planner model only
  plans — Sayclick's version of keeping the frontier model for planning.
- `src/sayclick/server/dispatch.py` (`verification_error`) — verify-after-act:
  a client ack of `ok` is cross-checked against what the client observed
  (`observed`: typed char counts, click landed, app opened); a short or
  failed observation turns the ack into an error so the planner replans
  instead of trusting a blind success. This closes the failure class OpenAI's
  own release notes describe ("guessing when an app renders slowly").
- `src/sayclick/brain/prompt.py` — question vs. task is one prompt family:
  Guide mode answers and draws; Drive/Background act.

## 4. Function-by-function parity map

| Skydive function | Sayclick | Where |
|---|---|---|
| Voice or typed requests, acts while you speak | Yes; partial transcripts, early start | `src/sayclick/audio/`, `brain/loop.py` |
| Own cursor (Drive mode) | Yes; plus Background mode that acts inside one app without taking your pointer at all (Skydive has no equivalent) | `act/`, clients |
| Guide mode: point, circle, arrow, steps, notes, written answers | Yes | `brain/prompt.py` (GUIDE_PROMPT), `draw.py`, companion overlay |
| Redirect mid-task by voice (talk over it) | Yes, in the default pipeline: spoken or typed words while a task runs reach the planner as feedback at the next turn (`steer()`), a stop word stops, Stop clears the queue, and words the planner never saw start as the next task. Live mode adds full-duplex barge-in on top (opt-in). | `server/session.py` (`steer`, `_drain_steering`), `live/` |
| Esc ×2 emergency stop; mouse-grab pauses | Yes, kill switch + input monitor | `safety/killswitch.py`, `act/interrupt*` |
| Confirmation before irreversible actions (send/delete/pay/credentials) | Yes, enforced in code on your computer, with an offline checker that works with no extra model | `safety/gate.py`, `server/dispatch.py` |
| Action speed: Deliberate / Balanced / Fast | **Added in this study**: `pace` in session.create; the brain pauses 0.4 s / 0.12 s / 0 s before each pointer/typing command; `--pace` in the CLI | `server/dispatch.py` (PACE_SPEEDS), `server/session.py`, protocol schema |
| Model speed dial | BYOK: pick any model; the benchmark's best passing model is the default pick | `BENCHMARKS.md`, `first_model.py` |
| Usage allowance: notices 10–40%, pause at 50% to ask, stop past 100% | **Added in this study**: `daily_minutes` config; `UsageMeter` persists seconds/day, emits `usage.notice`, asks at 50% via the normal confirmation dialog, refuses at 100% or after a declined ask | `usage.py`, `server/dispatch.py` (`_usage_gate`) |
| Custom instructions ("Use Apple Mail for email") | **Added in this study**: `instructions` config line, sent as the user's standing preferences in every task, sanitized and never above the safety rules | `config.py`, `brain/prompt.py` (`build_context`), `brain/loop.py` |
| Works in any app with no integrations | Yes, pixels + accessibility when available (element ids are faster and exact) | `elements.py`, clients |
| Answering: written card / speech | Yes: `answer` card, `say`, spoken replies off by default | `brain/prompt.py`, `audio/voice.py` |
| Metered background listening | N/A — Sayclick transcribes push-to-talk or Live opt-in only | `audio/` |
| Bring your own model/key | The point: OpenAI, Anthropic, Gemini, OpenRouter, DeepSeek, local (Ollama, LM Studio, vLLM), or your ChatGPT plan via Codex sign-in | `providers/`, README |
| Platforms | Mac at launch (Windows documented by 24 Dec 2026; no Linux). Sayclick: Mac, plus Windows and Linux previews (Rust clients) | `clients/` |

Added in this study, on top of parity:

- **Protocol fix (correctness).** The schema types the verification fields as
  booleans and `typed_chars` as an integer, but the Mac client sent them as
  strings; the brain fails closed on wrong types, so such an ack would be
  flagged `unverified_action` forever. Fixed on both sides: Swift now coerces
  the schema's fields to native JSON types and no longer echoes typed text in
  `observed` (the protocol forbids it), and the brain tolerates the exact
  string encodings ("true"/"false", digit strings) from any client that still
  stringifies, failing closed on everything else.
  See `docs/VERIFY-AFTER-ACT.md` and `tests/test_verify_after_act.py`.

## 5. What an open-source rebuild cannot copy — and what it does instead

- **The prompt text and model.** OpenAI's planner prompt and its model are
  private. Sayclick's planner prompt is in the repo; its quality shows in
  `BENCHMARKS.md` instead of in marketing.
- **Apple-private accelerators.** Whatever Skydive uses for low-latency
  capture and input, Sayclick uses ScreenCaptureKit, the accessibility APIs
  and CGEvent/HID posting — the documented, notarizable paths.
- **The allowance pool.** Skydive meters against a ChatGPT plan. Sayclick's
  meter (`usage.py`) is yours: a cap you set, in minutes, persisted on your
  disk, default off because with your own key the billing is already visible
  to you.
- **A single-vendor model.** Skydive is OpenAI-only. Sayclick routes to any
  provider with one `vendor:model` string and keeps the decision lane vendor-
  independent — the practical consequence is you can run the planner on the
  best model for your money and the safety decisions on a local model that
  never leaves the machine.

## 6. Where Sayclick is deliberately different

- **Background mode** acts inside a target app while you keep your pointer
  and keyboard — Skydive always owns the pointer or guides.
- **Safety in code, not in a classifier.** The deny rules (never quit without
  asking, never touch credentials, never send/dellete/pay unconfirmed) are
  readable in `safety/gate.py` and run even with no model key configured.
- **Consent before the first frame** on Windows and Linux, per-host egress
  checks (`safety/egress.py`), and no telemetry.
- **A public protocol** (`protocol/sayclick-protocol.v1.json`) checked against
  every client by tests, so the Mac app, the Windows/Linux clients and the
  brain cannot drift apart silently — the drift this study found and fixed
  (string booleans) is exactly what those tests exist to catch.

## 7. Sources

Opened and read in full (the substance of sections 1–3):

- OpenAI Help Center, "Using Skydive on Mac and Windows":
  https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows
  (modes, permissions, stop/pause, speed dials, usage caps, credits, data
  handling)
- Gadgets Now / Times of India, "What Is OpenAI Skydive and How It Controls a
  Mac Through Voice Commands":
  https://gadgetsnow.indiatimes.com/artificial-intelligence-news/what-is-openai-skydive-and-how-it-controls-a-mac-through-voice-commands/articleshow/136788060.cms
  (live video stream vs screenshot loop, 17x/26x vs the previous loop,
  OSWorld 2.1 task times, accuracy unchanged, failure modes, overlay,
  metering, weekly caps)

Consulted as search results only (launch date 14 Dec 2026, Pro-only
availability, the release-notes mention; each page itself was not opened):
https://learn.chatgpt.com/docs/features/skydive ,
https://www.cnet.com/tech/services-and-software/openai-chatgpt-skydive-mac-tool-voice-control ,
https://www.inc.com/aaron-mok/openai-skydive-chatgpt-voice-command-how-it-works/91451051 ,
https://help.openai.com/en/articles/6825453-chatgpt-release-notes .
Where coverage disagreed (Windows support timing, macOS version floor), this
document says which claim is from which source.

Sayclick behavior: this repository — `README.md`, `docs/VERIFY-AFTER-ACT.md`,
`BENCHMARKS.md`, `protocol/sayclick-protocol.v1.json`, and the files named in
the table above.
