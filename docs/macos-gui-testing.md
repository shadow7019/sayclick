# macOS GUI smoke tests

The `macOS GUI smoke` GitHub Actions workflow runs on an ephemeral Apple Silicon
macOS runner. It is separate from the merge gate, uses a read-only token,
requires no model keys, and does not access any signed-in browser or personal
Mac. Pushes to the improvement branch that affect the app or brain run it.

## What is tested

1. Build and sign the actual Sayclick and FixtureApp bundles and install the
   local Python brain.
2. Run Sayclick's existing native `--self-test` with isolated settings and the
   scripted Demo provider. Assert that the disclosure gate holds, the Demo
   task completes, and the three onboarding PNGs are generated.
3. Run pinned Appium 4.1.0 with Mac2 5.7.0 (Apple XCTest), bound to loopback.
   Search in the synthetic FixtureApp, select the second result, and cancel a
   synthetic confirmation. This verifies the test driver itself, **not** the
   Sayclick agent's navigation.
4. Launch Sayclick's actual expanded answer view in explicit, isolated sample
   mode. Verify both lines are visible to the UI automation tree, the Copy
   button preserves the exact text on the ephemeral runner's clipboard, and
   the Latest answer/Conversation switch behaves as expected.

The test script is restricted to hosted macOS CI. No TCC database changes,
screen recording permission bypasses, provider calls, or remote listeners
are used. The sample answer window has a bounded four-minute lifetime and
does not start a brain or capture the desktop.

## Reading results

Open the **macOS GUI smoke** workflow run and download the
`sayclick-macos-gui` artifact. It contains the native self-test JSON and
onboarding renders, Appium result JSON, synthetic UI trees and screenshots
when available, plus build and driver logs. A failed case is a failed job;
a screenshot failure is reported separately from UI assertions. The workflow
does not mark a permission or environment failure as a pass.

Real model accuracy, screen stream performance, OS permission prompts and
agent-driven navigation across arbitrary apps require additional tests on an
interactive Mac with user-granted permissions. GitHub's hosted runners may
also refuse XCTest/WindowServer interaction; if so inspect the logs and use
a dedicated, authorized Mac runner instead. The tests do not grant privacy
permissions automatically.
