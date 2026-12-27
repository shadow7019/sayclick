# Mac update and multi-item workflows

Quit all running copies of Sayclick before updating. In the repository checkout:

```sh
git switch improve/live-responsiveness
git pull --ff-only
make install
make open-installed
```

This builds with the existing stable signing identity and installs to
`~/Applications/Sayclick.app`. Avoid alternating between this app and the build
copy. In onboarding or Settings > Privacy, open Accessibility, then use the
Finder reveal button if the app is missing from the list. In System Settings >
Privacy & Security > Accessibility, click +, choose that exact installed bundle,
enable it, and quit/reopen if requested. macOS must grant the permission itself;
a successful preflight means the running process already has a grant, not that
every app copy is registered.

## Multi-item work

In Drive or Background, specify the full scope: "Complete every item in this
list, moving to the next item until the list ends. Stop if I ask you to stop or
you cannot proceed." A completion claim gets a fresh-screen review; normal
navigation can continue across items. Explicit batch requests bypass only the
ordinary default turn cap. A user-configured turn limit, the wall-clock limit
(default 600 seconds), repeat protection, mode restrictions and Stop remain.
A real question or inaccessible target still requires input. This does not
guarantee that a remote model identifies every UI element correctly.

Settings > Safety includes existing confirmation and Hands-free controls. For
fewer ordinary prompts, switch both off deliberately. Protected actions and
unreadable targets can still ask; deny rules and the stop shortcut remain.
Do not disable controls you want to retain.

## Voice and model failures

A saved planner key is not automatically a speech-recognition key. Choose a
local speech model in Settings > Voice if you want push-to-talk without sending
voice to a hosted speech service. A local model must be installed and ready.
A hosted speech model requires explicit configuration and that provider's key.

A provider HTTP 503 saying its content safety screening is unavailable means
the provider did not return a usable plan. Retry later or explicitly select
another available model. Sayclick does not bypass vendor screening or silently
send your screen to an alternate provider. Test a typed request first, then
speech, then a non-destructive multi-item workflow.
