#!/bin/sh
# Stage and verify the new bundle before exchanging the installed copy.
set -eu
dest="$1/Sayclick.app"
stage="$(mktemp -d "$1/.sayclick-install.XXXXXX")"
cleanup() {
  if [ -d "$stage/previous.app" ] && [ ! -e "$dest" ]; then
    mv "$stage/previous.app" "$dest" || { echo "Previous app retained at $stage/previous.app" >&2; return; }
  fi
  rm -rf "$stage"
}
trap cleanup EXIT
ditto "$2" "$stage/Sayclick.app"
codesign --verify --strict "$stage/Sayclick.app"
if [ -e "$dest" ]; then
  mv "$dest" "$stage/previous.app"
fi
mv "$stage/Sayclick.app" "$dest"
echo "Installed $dest. Open that copy and grant Accessibility in System Settings if needed."
