#!/bin/sh
# What's wrong? Run this on the Mac where Sayclick "does nothing" when you
# ask it something (e.g. "close tabs"), and it names the cause and the fix.
#
#   sh whats_wrong.sh
#
# It reads only settings, presence of keys (never their values), permission
# state and the brain's log. It changes nothing and prints no secrets.
#
# The checks, in the order they usually explain "nothing happened":
#   1. Which model is selected (the Demo model never acts).
#   2. Whether that model's key is saved (the app refuses a turn without one).
#   3. Whether the screen disclosure was accepted (no consent, no frames).
#   4. Mode: Background acts through Accessibility and never moves the
#      pointer; Drive moves the pointer and needs Drive consent on.
#   5. Permissions: Accessibility (acting) and Screen Recording (seeing).
#   6. The brain process and its log (the last errors it printed).
#   7. Closing a tab or window ALWAYS asks first: a pill that waits for an
#      answer. Cancel (or Esc) = nothing runs.

APP_ID="ai.sayclick.app"
LOG_DIR="$HOME/Library/Logs/Sayclick"
BUNDLE="/Applications/Sayclick.app"

FINDINGS=""
NOTES=""

add() {  # add "FINDING TEXT"  (a plain sentence; the fix follows after " FIX:")
  FINDINGS="$FINDINGS
* $1"
}

note() {
  NOTES="$NOTES
- $1"
}

have() { command -v "$1" >/dev/null 2>&1; }

read_default() {  # read_default KEY FALLBACK
  if have defaults; then
    v=$(defaults read "$APP_ID" "$2" 2>/dev/null) && { printf '%s' "$v"; return; }
  fi
  printf '%s' "$1"
}

banner() { printf '\n== %s\n' "$1"; }

banner "Sayclick app"
if [ -d "$BUNDLE" ]; then
  printf 'installed: %s\n' "$BUNDLE"
else
  add "Sayclick.app is not in /Applications (looking there). FIX: install the DMG from https://github.com/shadow7019/sayclick/releases/latest, or run the installer."
fi
if pgrep -f "Sayclick.app/Contents/MacOS" >/dev/null 2>&1; then
  printf 'app: running\n'
else
  add "Sayclick.app is not running. FIX: open it from Applications (first open may need System Settings > Privacy & Security > Open Anyway)."
fi

banner "Model and mode (Settings)"
PROVIDER=$(read_default "" provider)
MODEL=$(read_default "" model)
MODE=$(read_default "" mode)
CONSENT=$(read_default "0" driveConsent)
ONBOARDED=$(read_default "0" onboarded)
DISCLOSED=$(read_default "0" disclosureAccepted)
HANDS_FREE=$(read_default "on" handsFree)  # stored 1/0; nothing stored = the app's default, on
CAPTURE_MODE=$(read_default "default" captureMode)

printf 'provider: %s\nmodel: %s\nmode: %s\ndrive consent: %s\ndisclosure accepted: %s\nhands-free: %s\ncapture: %s\n' \
  "${PROVIDER:-<not set>}" "${MODEL:-<not set>}" "${MODE:-<not set>}" "$CONSENT" "$DISCLOSED" \
  "$([ "$HANDS_FREE" = "0" ] && echo off || echo on)" "$CAPTURE_MODE"

case "$PROVIDER" in
  Demo|demo|DemoModel)
    add "The Demo model is selected. It shows a plan and never clicks or types. FIX: Settings > Models > pick a real model (or paste its key there first)."
    ;;
esac

# The env var each provider's key lives under (names only, values are never read).
case "$PROVIDER" in
  OpenRouter) KEY_NAME="OPENROUTER_API_KEY" ;;
  OpenAI) KEY_NAME="OPENAI_API_KEY" ;;
  Anthropic) KEY_NAME="ANTHROPIC_API_KEY" ;;
  Gemini) KEY_NAME="GEMINI_API_KEY" ;;
  DeepSeek) KEY_NAME="DEEPSEEK_API_KEY" ;;
  "NVIDIA NIM"|NVIDIA|nim) KEY_NAME="NVIDIA_API_KEY" ;;
  Vercel) KEY_NAME="AI_GATEWAY_API_KEY" ;;
  *) KEY_NAME="" ;;
esac

banner "API key for the selected model (names only, values are never read)"
if have security && [ -n "$KEY_NAME" ]; then
  if security find-generic-password -s "$APP_ID" -a "$KEY_NAME" >/dev/null 2>&1; then
    printf 'key saved: %s\n' "$KEY_NAME"
  else
    add "$PROVIDER has no key saved in the Keychain ($KEY_NAME). The app refuses the turn and asks for one; the pill is easy to miss. FIX: menu bar > Settings > Models > $PROVIDER > paste the key."
  fi
elif [ -z "$KEY_NAME" ]; then
  printf 'no key needed for %s\n' "${PROVIDER:-<not set>}"
else
  note "the security CLI is unavailable; check the key in Settings > Models."
fi

if [ "$DISCLOSED" != "1" ]; then
  add "The screen-sharing disclosure was never accepted, so the app sends no screen at all and the agent works blind. FIX: menu bar > Sayclick > accept the disclosure (or run onboarding again)."
fi

case "$MODE" in
  drive)
    if [ "$CONSENT" = "1" ]; then
      printf 'Drive is on: Sayclick moves the pointer for real.\n'
    else
      add "Drive is picked but Drive consent is off: requests run in Background, which acts through Accessibility and never moves the pointer. FIX: Settings > turn on \"Allow Drive\" (consent), or accept the one-time Drive prompt."
    fi
    ;;
  background)
    note "Background mode acts through the Accessibility API (presses buttons, inserts text) and never moves the pointer. For \"close tabs\" it presses the shortcut without visible cursor movement; switch the mode to Drive if you want the pointer."
    ;;
  dry-run)
    add "Dry-run mode is selected: every request only SHOWS what it would do (the pill you keep seeing) and never clicks or types. FIX: switch the mode to Background or Drive (mode row in the popover or Settings)."
    ;;
  guide)
    add "Guide mode is selected: Sayclick only points and draws, never acts. FIX: switch the mode to Background or Drive."
    ;;
esac

if [ "$PROVIDER" = "Demo" ] || [ "$PROVIDER" = "demo" ]; then
  if have security; then
    SAVED=""
    for k in OPENROUTER_API_KEY OPENAI_API_KEY ANTHROPIC_API_KEY GEMINI_API_KEY DEEPSEEK_API_KEY NVIDIA_API_KEY; do
      if security find-generic-password -s "$APP_ID" -a "$k" >/dev/null 2>&1; then SAVED="$SAVED $k"; fi
    done
    if [ -n "$SAVED" ]; then
      add "The Demo model is selected although a key IS saved (${SAVED# }): every request shows a plan pill and nothing runs. FIX: menu bar > Settings > Models > pick the provider whose key is saved."
    fi
  fi
fi

if [ "$ONBOARDED" != "1" ]; then
  add "Onboarding has not finished, so the app may still be in its first-look demo. FIX: finish onboarding (menu bar > Sayclick)."
fi

banner "Permissions"
TCC_DB="$HOME/Library/Application Support/com.apple.TCC/TCC.db"
if have sqlite3 && [ -r "$TCC_DB" ]; then
  if sqlite3 "$TCC_DB" "SELECT 1 FROM access WHERE service='kTCCServiceAccessibility' AND client LIKE '%sayclick%' AND auth_value NOT IN (0,2);" 2>/dev/null | grep -q 1; then
    printf 'accessibility: granted to Sayclick\n'
  else
    add "Accessibility is not granted to Sayclick, so presses and clicks it sends do nothing on screen. FIX: System Settings > Privacy & Security > Accessibility > turn on Sayclick."
  fi
  if sqlite3 "$TCC_DB" "SELECT 1 FROM access WHERE service='kTCCServiceScreenCapture' AND client LIKE '%sayclick%' AND auth_value NOT IN (0,2);" 2>/dev/null | grep -q 1; then
    printf 'screen recording: granted to Sayclick\n'
  else
    add "Screen Recording is not granted to Sayclick, so it cannot see the screen and the agent has nothing to look at. FIX: System Settings > Privacy & Security > Screen Recording > turn on Sayclick, then restart Sayclick."
  fi
else
  note "the permission database is not readable from this terminal (no Full Disk Access). Check by hand: System Settings > Privacy & Security > Accessibility and > Screen Recording must both include Sayclick."
fi

banner "The brain (the model runner the app starts)"
if pgrep -fl "sayclick serve" >/dev/null 2>&1 || pgrep -fl "Sayclick.app/Contents.*python" >/dev/null 2>&1; then
  printf 'brain: running\n'
else
  note "no brain process is running right now; the app starts one when it needs it. If every turn fails at once, the log below says why."
fi

LOG=""
for f in "$LOG_DIR/brain.log" "$LOG_DIR/brain.1.log" "$LOG_DIR/brain.2.log"; do
  if [ -s "$f" ]; then LOG="$f"; break; fi
done
if [ -n "$LOG" ]; then
  printf 'log: %s (last errors below)\n' "$LOG"
  ERRS=$(grep -Ein "missing_key|no key|unauthor|HTTP 4[0-9][0-9]|invalid api|401|403|timed? out|timeout|not capturable|accessibility|permission|refus" "$LOG" 2>/dev/null | tail -5)
  if [ -n "$ERRS" ]; then
    printf '%s\n' "$ERRS" | sed 's/^/  /'
    add "The brain log shows errors (above). A 401 is a wrong key; a permission line is System Settings > Privacy & Security; a timeout usually means the local model is slow."
  else
    printf '  (no error lines in the log)\n'
  fi
else
  note "no brain log found in $LOG_DIR: the brain has not started yet. It starts on the first request; if nothing appears there when you ask, reinstall (the DMG carries the brain)."
fi

banner "Closing tabs, windows and apps always asks"
printf 'Sayclick ALWAYS confirms before quitting an app or closing a window or tab - even\nwith confirmations off. It shows a pill ("Sayclick wants to close ...") and speaks\nit; the pill waits for your answer with no time limit. Cancel (or Esc) declines and\nnothing runs.\n'
note "when you ask for something that closes things, watch for the pill and answer it: Now approves, Cancel declines. Esc always stops everything."
note "a pill reading \"press ... (the focused element is unknown)\" means Sayclick cannot read focus at all - usually the Accessibility grant: System Settings > Privacy & Security > Accessibility > turn on Sayclick, then restart Sayclick. Without it, every approved press also lands nowhere."

banner "Findings"
if [ -n "$FINDINGS" ]; then
  printf '%s\n' "$FINDINGS"
else
  printf 'Nothing broken found in settings, keys, permissions or the log.\n'
  printf 'If turns still do nothing, run the brain in a terminal to see it live:\n'
  printf '  /Applications/Sayclick.app/Contents/... or: sayclick run --dry-run --text "close tabs"\n'
fi
printf '\nNotes:\n%s\n' "$NOTES"
