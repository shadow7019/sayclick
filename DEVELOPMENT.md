# Development checklist

Priority order, maintained by the product lead. Work top-down: nothing below
"Basic functionality" starts while a box above it is open. The first
acceptance test gates them all: **"Open Gmail in Safari."**

## 1 · Basic functionality (top priority)

### 1.1 Combine macOS Accessibility data with screenshots

Today the deciders see the JPEG frame (`media.frame`) and the gate reads the
Accessibility table (`ax.elements`), but nothing joins them: the model clicks
coordinates in the dark while the gate alone knows names. Build one
observation the planner and deciders share — each AX element drawn on the
frame it was read with (its index, role, title, box), so a click targets a
name the model can see, not a guess. The pill in the field photo —
`press enter (the focused element is unknown)` — is exactly the failure this
removes: with the join, the focused element is never unknown.

- Where: the frame/elements path in `src/sayclick/server/session.py`, the
  planner prompt builder, element boxes from the Swift executor
  (`app/Sources/SayclickApp`).
- Done means: an offline test renders the joined observation (element boxes
  on the frame) for a fixture table; the planner names the element it acts
  on; `the focused element is unknown` no longer fires while a frame and
  table are fresh.

### 1.2 Plan–execute–observe–verify behavior

The ack-observation half exists (`docs/VERIFY-AFTER-ACT.md`: typed_chars,
clicked, focused, unverified_action). Close the loop: after every act the
planner gets the fresh frame + element diff and checks the step landed the
state it intended before the next line; a mismatch replans — it never says
"done" on a step that did not land.

- Shipped: the planner prompt treats a multi-part task (an assessment with
  several questions, a long form) as one task — part to part without
  waiting, done only when every part is finished — and a run that stops
  only on its turn budget continues on a fresh brain
  (`session._run_and_continue`, `Config.max_continuations`), so long tasks
  no longer park on "Listening" mid-way.

- Where: `src/sayclick/server/dispatch.py` (`verification_error`), the
  planner turn loop in `session.py`, `docs/VERIFY-AFTER-ACT.md` as the spec.
- Done means: a scripted replay where a step silently fails (typed into the
  wrong field) ends in a replan, not "done"; every "done" in the recorded
  corpora follows a verified final state.

### 1.3 Check that Gemini and NVIDIA receive usable visual input

The routes accept `Sequence[Frame]` (Gemini `inline_data`, NIM payload
images), but nobody has verified what actually arrives: resolution and
scale, whether the element names/boxes travel with the frame, and whether a
screenshot at 2× Retina is still legible after base64 + provider resizing.

- Where: `src/sayclick/providers/gemini.py`, `nim.py`, `openrouter.py`; the
  frame capture side in the Swift client.
- Done means: an offline payload test asserts a real frame with usable
  dimensions reaches each route (not an empty or shrunken image), and a
  recorded session shows Gemini and NVIDIA answering a screen-reading
  question correctly ("what does the focused button say?").

### 1.4 Stop duplicate acknowledgments and possible microphone feedback

The live voice loop can speak an acknowledgment while the microphone is
open: the same event gets acknowledged twice, and the speaker output can be
picked up by the mic again (echo). One acknowledgment per event, and
half-duplex discipline: the mic is ducked or gated while Sayclick speaks.

- Shipped: the brain drops the mic of half-duplex Live backends while its
  own voice is playing (`LiveAgent._audio`, full-duplex keeps barge-in), and
  the app gates `sendAudio` while a spoken reply plays
  (`ClientSession.replySpeaking` + `SpeechEngine.speaking`).
- Where: `src/sayclick/live/agent.py`, `app/Sources/SayclickClient/`.
- Done means: a recorded session shows exactly one acknowledgment per
  event; the echo guard test feeds TTS output back through the STT stub and
  the transcript does not loop.

### 1.5 Make responses fully readable

Spoken and overlay responses can cut off mid-sentence (max-tokens headroom,
say-chunking). A long answer arrives whole — written and spoken — and the
overlay shows all of it, not the last chunk.

- Shipped: the speech bubble no longer caps a reply at four lines /
  216 pt (`SpeechBubble`); replies wrap to full length.
- Where: the `say` path in `src/sayclick/server/session.py`,
  `src/sayclick/audio/voice.py`, the overlay render in the app.
- Done means: an end-to-end fixture where the model answers ~300 words
  arrives complete on the wire, in the overlay, and in the TTS queue — no
  truncation at chunk boundaries.

### 1.6 Permission onboarding for Accessibility, Screen Recording, and the microphone

The onboarding lists all three permissions
(`OnboardingView.PermissionInfo`, `MicrophonePermission`); make it carry a
fresh Mac through them: detect each state (not determined / denied /
granted), deep-link to the right System Settings pane, re-check when the
user comes back, and go-live stays blocked until Accessibility and Screen
Recording are granted (microphone optional for keyboard-only use).

- Shipped: onboarding asks for what is missing the moment the permissions
  step appears (`PermissionsModel.requestMissing`), so Sayclick is listed
  under Privacy & Security → Accessibility even without a row tap; the rows
  keep their System Settings deep links and no prompt repeats this launch.
- Where: `app/Sources/SayclickApp/OnboardingView.swift`,
  `AppState` permission capture, the brain's capability checks.
- Done means: a fresh-install run on a clean Mac reaches a working task
  with every permission requested from the app itself, each grant
  detected, and the failure message names the missing pane.

## First acceptance test: "Open Gmail in Safari"

Every item in Basic functionality is gated by this one scenario, run live on
a Mac with the default posture (hands-free, no confirmations):

1. From a cold start, say (or type) **"Open Gmail in Safari."**
2. Pass = Sayclick opens Safari, lands on the signed-in inbox at
   `mail.google.com`, and says so — with the inbox verified by observation
   (frame + element table show the compose/search UI), not by a blind ok.
3. Nothing along the way asks: no `the focused element is unknown` pill
   (the join in 1.1 names the element), no duplicate or unreadable speech
   on the way (1.4, 1.5), and a fresh install passes 1.6's onboarding first.
4. A step that does not land (Safari opens to the wrong page) produces a
   replan (1.2), and the final answer describes what is actually on screen.

The photo from the 26 December field run — the
`press enter (the focused element is unknown)` pill over Safari's Gmail
suggestions — is the regression this test retires.

## 2 · After basic functionality

- **The cursor.** Free pointer movement and targeting beyond the current
  act surface.
- **Hands-free polish.** Posture refinements beyond the run-to-completion
  default shipped in 0.4.3.
- **Benchmarking.** More models in [BENCHMARKS.md](BENCHMARKS.md) (the
  Anthropic, Gemini, ChatGPT and Ollama routes are not measured yet).

## 3 · Further out

- Signed and notarized app downloads, so you do not need to build the app
  yourself.
- MCP server: more tools and remote brains.
- More providers and decision backends.
