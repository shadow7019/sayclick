#!/bin/sh
# Install Sayclick, the open-source voice and screen agent, in one line:
#
#   curl -fsSL https://shadow7019.github.io/sayclick/install.sh | sh
#
# macOS 14+: downloads Sayclick-macOS.dmg from the latest release of
# https://github.com/shadow7019/sayclick, checks it against SHA256SUMS from the same release, copies
# Sayclick.app to /Applications (or ~/Applications when /Applications is not
# writable), clears the download quarantine flag on that app only, and opens it.
# Until the first release exists (or if the DMG download fails), macOS falls
# back to building from source: clone the repo, run make app (which installs
# uv itself when no Python 3.11+ is present), then install and open the app.
# A checksum mismatch never falls back; it stops the script.
# Linux: puts the AppImage in ~/.local/bin/sayclick after the same check.
# Windows: prints the MSI link.
#
# A checksum that is missing or does not match stops the script before
# anything is mounted or installed. It never uses sudo.
#
# Optional settings (environment):
#   SAYCLICK_INSTALL_DIR   where Sayclick.app (macOS) or sayclick (Linux) goes
#   SAYCLICK_NO_OPEN=1     do not open the app when done
#   SAYCLICK_RELEASE_URL   fetch release files from here instead (mirrors, tests)
#   SAYCLICK_REPO_URL      clone this repo for the source fallback (tests)
#   SAYCLICK_SOURCE_DIR    where the source fallback clones/builds
#   SAYCLICK_NO_SOURCE_FALLBACK=1   fail instead of building from source
#   SAYCLICK_OS, SAYCLICK_ARCH   override uname (tests)
set -eu

REPO='shadow7019/sayclick'
DMG_NAME=Sayclick-macOS.dmg
APPIMAGE_NAME=Sayclick-linux-x86_64.AppImage
MSI_NAME=Sayclick-windows-x64.msi
SUMS_NAME=SHA256SUMS

TMP=""
MNT=""
STAGE=""

say() { printf '%s\n' "$*"; }
fail() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

cleanup() {
  if [ -n "$MNT" ]; then
    hdiutil detach -quiet "$MNT" >/dev/null 2>&1 || hdiutil detach -force -quiet "$MNT" >/dev/null 2>&1 || true
  fi
  if [ -n "$STAGE" ]; then rm -rf "$STAGE"; fi
  if [ -n "$TMP" ]; then rm -rf "$TMP"; fi
}

release_base() {
  if [ -n "${SAYCLICK_RELEASE_URL:-}" ]; then
    BASE=${SAYCLICK_RELEASE_URL%/}
    return
  fi
  case "$REPO" in
    *'{{'*) fail "this is the unrendered template of the installer; use the one-liner from the README" ;;
  esac
  BASE="https://github.com/$REPO/releases/latest/download"
}

# fetch <url> <file>: HTTPS only (file:// for a local mirror), redirects HTTPS only.
# Returns non-zero instead of exiting, so the macOS path can fall back to a
# source build when there is no release to download yet.
fetch() {
  curl -fsSL --proto '=https,file' --proto-redir '=https' --retry 2 -o "$2" "$1"
}

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    echo "none"
  fi
}

# verify <file> <name>: the file's SHA-256 must equal the line for <name> in SHA256SUMS.
verify() {
  expected=$(awk -v n="$2" '{ f = $2; sub(/^\*/, "", f); if (f == n) { print tolower($1); exit } }' "$TMP/$SUMS_NAME")
  [ -n "$expected" ] || fail "$2 is not listed in $SUMS_NAME; nothing was installed"
  case "$expected" in
    *[!0-9a-f]*) fail "$SUMS_NAME has a malformed line for $2; nothing was installed" ;;
  esac
  [ "${#expected}" -eq 64 ] || fail "$SUMS_NAME has a malformed line for $2; nothing was installed"
  actual=$(sha256_of "$1")
  [ "$actual" != "none" ] || fail "need sha256sum or shasum to check the download; nothing was installed"
  [ "$actual" = "$expected" ] || fail "checksum mismatch for $2 (expected $expected, got $actual); nothing was installed"
  say "Checksum OK ($2)"
}

# Returns non-zero when a download fails (e.g. no release yet). A checksum
# problem still exits via verify: that is never a reason to fall back.
# The control flow is written with explicit "if !" blocks, never bare
# "cmd || return 1": /bin/sh on macOS is bash 3.2, and under it a failing
# command before "|| return 1" inside a function invoked in a condition can
# keep the function running (observed: two 404s, then verify failed on a
# missing SHA256SUMS instead of falling back to a source build). A command
# tested inside "if !" never trips set -e in any shell, old or new.
download_checked() {
  TMP=$(mktemp -d "${TMPDIR:-/tmp}/sayclick-install.XXXXXX")
  say "Downloading $1"
  if ! fetch "$BASE/$SUMS_NAME" "$TMP/$SUMS_NAME"; then
    say "Could not download $SUMS_NAME from $BASE (no release with it yet?)"
    return 1
  fi
  if ! fetch "$BASE/$1" "$TMP/$1"; then
    say "Could not download $1 from $BASE (no release with it yet?)"
    return 1
  fi
  verify "$TMP/$1" "$1"
}

# No release DMG to download: build from source instead. Needs git and the
# Command Line Tools; make app bootstraps uv when Python 3.11+ is missing.
install_from_source() {
  say "No release download available yet; building Sayclick from source instead."
  command -v git >/dev/null 2>&1 || fail "git not found. Install the Command Line Tools (xcode-select --install), then run this again."
  xcode-select -p >/dev/null 2>&1 || fail "the Command Line Tools are missing. Install them (xcode-select --install), then run this again."
  command -v make >/dev/null 2>&1 || fail "make not found. Install the Command Line Tools (xcode-select --install), then run this again."
  SRC=${SAYCLICK_SOURCE_DIR:-"$HOME/.local/share/sayclick/src"}
  REPO_URL=${SAYCLICK_REPO_URL:-"https://github.com/$REPO"}
  if [ -d "$SRC/.git" ]; then
    say "Updating the existing source checkout in $SRC"
    git -C "$SRC" pull --ff-only || say "Could not update $SRC; building what is there."
  elif [ -e "$SRC" ]; then
    fail "$SRC exists but is not a Sayclick checkout; move it aside or set SAYCLICK_SOURCE_DIR"
  else
    say "Cloning $REPO_URL to $SRC"
    mkdir -p "$(dirname "$SRC")" || fail "cannot create $(dirname "$SRC")"
    git clone --depth 1 "$REPO_URL" "$SRC" || fail "could not clone $REPO_URL"
  fi
  say "Building with make app (this installs uv itself if Python 3.11+ is missing)"
  (cd "$SRC" && make app) || fail "the source build failed; see the output above, then run make app in $SRC to retry"
  [ -d "$SRC/app/build/Sayclick.app" ] || fail "the build finished but $SRC/app/build/Sayclick.app is missing"
  mkdir -p "$DEST" || fail "cannot create $DEST"
  [ -w "$DEST" ] || fail "cannot write to $DEST"
  STAGE="$DEST/.Sayclick.app.installing"
  rm -rf "$STAGE"
  if command -v ditto >/dev/null 2>&1; then
    ditto "$SRC/app/build/Sayclick.app" "$STAGE" || fail "could not copy Sayclick.app to $DEST"
  else
    cp -R "$SRC/app/build/Sayclick.app" "$STAGE" || fail "could not copy Sayclick.app to $DEST"
  fi
  if [ -e "$DEST/Sayclick.app" ]; then
    rm -rf "$DEST/Sayclick.app" || fail "could not replace $DEST/Sayclick.app"
  fi
  mv "$STAGE" "$DEST/Sayclick.app" || fail "could not move Sayclick.app into $DEST"
  STAGE=""
  say "Installed $DEST/Sayclick.app (built from source in $SRC)"
  if pgrep -x Sayclick >/dev/null 2>&1; then
    say "Sayclick is running: quit it from the menu bar and open it again to use this version."
  fi
  if [ "${SAYCLICK_NO_OPEN:-0}" != 1 ]; then
    open "$DEST/Sayclick.app" || say "Open it from $DEST."
  fi
}

install_macos() {
  ver=$(sw_vers -productVersion 2>/dev/null || echo 0)
  major=${ver%%.*}
  [ "$major" -ge 14 ] 2>/dev/null || fail "Sayclick needs macOS 14 or newer (this Mac has $ver)."
  command -v hdiutil >/dev/null 2>&1 || fail "hdiutil not found"

  if [ -n "${SAYCLICK_INSTALL_DIR:-}" ]; then
    DEST=$SAYCLICK_INSTALL_DIR
  elif [ -w /Applications ]; then
    DEST=/Applications
  else
    DEST="$HOME/Applications"
    say "/Applications is not writable for this user, installing to $DEST"
  fi

  # Capture the exit code with "|| rc=$?" instead of "if !": the call runs as
  # a plain statement, so this is safe under bash 3.2's set -e quirks, and a
  # failure always lands in the fallback below (never silently, never past it).
  rc=0
  download_checked "$DMG_NAME" || rc=$?
  if [ "$rc" -ne 0 ]; then
    if [ "${SAYCLICK_NO_SOURCE_FALLBACK:-0}" = 1 ]; then
      fail "could not download $DMG_NAME from $BASE (is there a release with this file yet?)"
    fi
    install_from_source
    return
  fi

  MNT="$TMP/mnt"
  mkdir "$MNT"
  hdiutil attach -nobrowse -readonly -noautoopen -quiet -mountpoint "$MNT" "$TMP/$DMG_NAME" \
    || fail "could not open $DMG_NAME"
  [ -d "$MNT/Sayclick.app" ] || fail "Sayclick.app is not in $DMG_NAME"

  mkdir -p "$DEST" || fail "cannot create $DEST"
  [ -w "$DEST" ] || fail "cannot write to $DEST"
  STAGE="$DEST/.Sayclick.app.installing"
  rm -rf "$STAGE"
  ditto "$MNT/Sayclick.app" "$STAGE" || fail "could not copy Sayclick.app to $DEST"
  hdiutil detach -quiet "$MNT" >/dev/null 2>&1 || hdiutil detach -force -quiet "$MNT" >/dev/null 2>&1 || true
  MNT=""

  if [ -e "$DEST/Sayclick.app" ]; then
    rm -rf "$DEST/Sayclick.app" || fail "could not replace $DEST/Sayclick.app"
  fi
  mv "$STAGE" "$DEST/Sayclick.app" || fail "could not move Sayclick.app into $DEST"
  STAGE=""
  # Only this app, and only after its checksum matched.
  xattr -dr com.apple.quarantine "$DEST/Sayclick.app" 2>/dev/null || true
  say "Installed $DEST/Sayclick.app"

  if pgrep -x Sayclick >/dev/null 2>&1; then
    say "Sayclick is running: quit it from the menu bar and open it again to use this version."
  fi
  if [ "${SAYCLICK_NO_OPEN:-0}" != 1 ]; then
    open "$DEST/Sayclick.app" || say "Open it from $DEST."
  fi
}

install_linux() {
  arch=${SAYCLICK_ARCH:-$(uname -m)}
  case "$arch" in
    x86_64 | amd64) ;;
    *) fail "the Linux build is for x86_64; this machine is $arch" ;;
  esac
  DEST=${SAYCLICK_INSTALL_DIR:-"$HOME/.local/bin"}

  rc=0
  download_checked "$APPIMAGE_NAME" || rc=$?
  if [ "$rc" -ne 0 ]; then
    fail "could not download $APPIMAGE_NAME from $BASE (is there a release with this file yet?)"
  fi

  mkdir -p "$DEST" || fail "cannot create $DEST"
  chmod 755 "$TMP/$APPIMAGE_NAME"
  mv "$TMP/$APPIMAGE_NAME" "$DEST/sayclick" || fail "could not write $DEST/sayclick"
  say "Installed $DEST/sayclick"
  case ":$PATH:" in
    *":$DEST:"*) say "Run: sayclick" ;;
    *) say "Run: $DEST/sayclick (or add $DEST to your PATH)" ;;
  esac
}

main() {
  trap cleanup EXIT
  trap 'exit 130' INT TERM
  command -v curl >/dev/null 2>&1 || fail "curl not found"
  release_base
  os=${SAYCLICK_OS:-$(uname -s)}
  case "$os" in
    Darwin | darwin) install_macos ;;
    Linux | linux) install_linux ;;
    MINGW* | MSYS* | CYGWIN* | Windows* | windows)
      say "On Windows, download and run the installer:"
      say "  $BASE/$MSI_NAME"
      say "Check it against $BASE/$SUMS_NAME"
      ;;
    *) fail "no Sayclick build for $os" ;;
  esac
}

# Everything runs from here, so a download cut short by the network runs nothing.
main "$@"
