#!/bin/sh
# From a fresh clone to a working Sayclick.app in one command.
#
#   scripts/install.sh            Python brain in .venv + Sayclick.app (release build)
#   scripts/install.sh --debug    faster debug build of the app
#   scripts/install.sh --brain    only the Python brain (no Swift build)
#   scripts/install.sh --open     open Sayclick.app when done
#   SAYCLICK_SIGNING=adhoc scripts/install.sh
#                                 ad-hoc signature (make app-adhoc)
#
# The app is signed with a stable identity by default, so macOS keeps its
# permissions when you rebuild (public #831; see app/scripts/bundle.sh for
# which identity, and the build output for how to undo it).
#
# Needs macOS 14+ and the Command Line Tools (Swift 6). Python 3.11+ is used
# when present; with neither Python 3.11+ nor uv, uv is installed first via
# its official installer (into ~/.local/bin, no sudo) and fetches Python.
# Installs pinned dependencies only, into .venv inside this folder. Writes
# one small file that tells the app where
# its brain lives: ~/Library/Application Support/Sayclick/brain.json.
# Nothing is installed system-wide and no key is asked for here.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

APP_BUILD=1
OPEN=0
for arg in "$@"; do
  case "$arg" in
    --debug) SAYCLICK_CONFIG=debug; export SAYCLICK_CONFIG ;;
    --brain) APP_BUILD=0 ;;
    --open) OPEN=1 ;;
    -h|--help) sed -n '2,21p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg (see --help)"; exit 2 ;;
  esac
done

step() { printf '\n==> %s\n' "$1"; }
fail() { printf '\nerror: %s\n' "$1" >&2; exit 1; }
START=$(date +%s)

[ "$(uname -s)" = Darwin ] || fail "Sayclick runs on macOS only."
MACOS_MAJOR=$(sw_vers -productVersion | cut -d. -f1)
[ "$MACOS_MAJOR" -ge 14 ] || fail "Sayclick needs macOS 14 or newer (this Mac has $(sw_vers -productVersion))."

# ---------------------------------------------------------------- Python brain
step "Python brain (.venv)"
VENV="$ROOT/.venv"
UV="$(command -v uv || true)"
pick_python() {
  for name in python3.13 python3.12 python3.11 python3; do
    p="$(command -v "$name" || true)"
    [ -n "$p" ] || continue
    if "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      echo "$p"; return 0
    fi
  done
  return 1
}
# No Python 3.11+ and no uv: install uv with its official installer, into
# this user's account only. Idempotent: an existing uv (even off PATH) is
# reused, and re-running the installer over one is harmless.
ensure_uv() {
  for candidate in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
    if [ -x "$candidate" ]; then
      UV="$candidate"
      PATH="$(dirname "$candidate"):$PATH"; export PATH
      return 0
    fi
  done
  echo "    no Python 3.11+ or uv found; installing uv (official installer, no sudo)"
  uv_installer="$(mktemp "${TMPDIR:-/tmp}/sayclick-uv-install.XXXXXX")"
  if curl -LsSf https://astral.sh/uv/install.sh -o "$uv_installer" && sh "$uv_installer"; then
    rm -f "$uv_installer"
  else
    rm -f "$uv_installer"
    return 1
  fi
  for candidate in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
    if [ -x "$candidate" ]; then
      UV="$candidate"
      PATH="$(dirname "$candidate"):$PATH"; export PATH
      echo "    uv installed at $UV"
      return 0
    fi
  done
  UV="$(command -v uv || true)"
  [ -n "$UV" ]
}
if [ ! -x "$VENV/bin/python" ] || ! "$VENV/bin/python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  if [ -z "$UV" ] && ! pick_python >/dev/null; then
    ensure_uv || fail "Python 3.11 or newer is missing and uv could not be installed automatically. Install uv yourself (curl -LsSf https://astral.sh/uv/install.sh | sh), or Python from python.org or Homebrew (brew install python), then run this again."
  fi
  rm -rf "$VENV"
  if [ -n "$UV" ]; then
    # On-device speech has no wheels for 3.14 yet: prefer 3.12 or 3.13 if one is here.
    "$UV" venv --quiet --no-python-downloads --python ">=3.12,<3.14" "$VENV" 2>/dev/null \
      || "$UV" venv --quiet --python ">=3.11" "$VENV"
  else
    PY="$(pick_python)" || fail "Python 3.11 or newer is missing and uv could not be installed automatically. Install uv yourself (curl -LsSf https://astral.sh/uv/install.sh | sh), or Python from python.org or Homebrew (brew install python), then run this again."
    "$PY" -m venv "$VENV"
  fi
fi
echo "    $("$VENV/bin/python" --version) at $VENV"
# On-device speech (the local-stt extra, pinned in pyproject.toml) is installed
# here when this Python has its wheels (3.12 or 3.13). Nothing installs Python
# packages later: Settings > Voice only downloads the model files.
TARGET="$ROOT"
if "$VENV/bin/python" -c 'import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] < (3, 14) else 1)' 2>/dev/null; then
  TARGET="$ROOT[local-stt]"
fi
if [ -n "$UV" ]; then
  "$UV" pip install --quiet --python "$VENV/bin/python" -e "$TARGET"
else
  "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -e "$TARGET"
fi
"$VENV/bin/python" -m sayclick.cli --version >/dev/null || fail "the brain did not import; see the pip output above"
echo "    brain installed (pinned dependencies)"

# Tell the app where its brain is. Paths only, never keys.
SUPPORT="$HOME/Library/Application Support/Sayclick"
mkdir -p "$SUPPORT"
"$VENV/bin/python" -c 'import json, sys; json.dump({"python": sys.argv[1], "root": sys.argv[2]}, open(sys.argv[3], "w"), indent=2)' \
  "$VENV/bin/python" "$ROOT" "$SUPPORT/brain.json"
echo "    recorded in $SUPPORT/brain.json"

# ---------------------------------------------------------------- Swift app
if [ "$APP_BUILD" = 1 ]; then
  step "Sayclick.app (Swift)"
  command -v swift >/dev/null 2>&1 || fail "Swift is missing. Install the Command Line Tools: xcode-select --install"
  SWIFT_VERSION=$(swift --version 2>/dev/null | sed -n 's/.*Swift version \([0-9]*\)\..*/\1/p' | head -1)
  [ "${SWIFT_VERSION:-0}" -ge 6 ] || fail "Swift 6 or newer is needed (found: $(swift --version 2>&1 | head -1)). Update the Command Line Tools."
  # A source build keeps its permissions across rebuilds unless told otherwise.
  SAYCLICK_SIGNING="${SAYCLICK_SIGNING:-stable}" "$ROOT/app/scripts/bundle.sh"
fi

# ---------------------------------------------------------------- done
END=$(date +%s)
step "Ready in $((END - START)) s"
if [ "$APP_BUILD" = 1 ]; then
  echo "    open app/build/Sayclick.app     the app starts its brain by itself"
fi
echo "    make doctor                     check permissions and keys, with fixes in plain words"
echo "    make brain                      run the brain by hand (for the CLI or another client)"
if [ "$OPEN" = 1 ] && [ "$APP_BUILD" = 1 ]; then
  open "$ROOT/app/build/Sayclick.app"
fi
