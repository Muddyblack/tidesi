#!/usr/bin/env bash
# Package an already built app. Run from any directory on macOS.
set -euo pipefail

MACOS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$MACOS_DIR/../.." && pwd)"
APP="$ROOT/dist/tideSI.app"
VERSION="$(sed -nE 's/.*"Version":[[:space:]]*"([^"]+)".*/\1/p' "$ROOT/hosts/kde/metadata.json")"
# The build runs on and for one CPU (psutil has no universal wheel), so the
# name says which: Apple Silicon (arm64) or Intel (x86_64).
case "$(uname -m)" in
    arm64) ARCH=apple-silicon ;;
    *) ARCH=intel ;;
esac
OUT="$ROOT/tidesi-macos-$VERSION-$ARCH.dmg"

if [ ! -d "$APP" ]; then
    echo "Build tideSI.app with hosts/macos/build-app.sh first." >&2
    exit 1
fi

STAGING="$(mktemp -d "${TMPDIR:-/tmp}/tidesi-dmg.XXXXXX")"
trap 'rm -rf "$STAGING"' EXIT
ditto "$APP" "$STAGING/tideSI.app"
ln -s /Applications "$STAGING/Applications"
cat > "$STAGING/Install.txt" <<'TXT'
tideSI — Installation

1. Drag tideSI.app to Applications.
2. Eject this disk image and open tideSI from Applications.
3. If macOS blocks this unnotarized app, open System Settings > Privacy &
   Security, scroll to Security, and choose Open Anyway for tideSI.
   Confirm the prompt only if you trust this download.

You do not need an Apple developer account to use this app.
https://support.apple.com/guide/mac-help/mh40616/mac
TXT
# On CI runners hdiutil can fail with "Resource busy" (create) or "Resource
# temporarily unavailable" (verify) while Spotlight or diskimages-helper still
# holds the files; retry both after a short pause.
for attempt in 1 2 3 4 5; do
    if hdiutil create -volname "tideSI" -srcfolder "$STAGING" \
        -format UDZO -ov "$OUT" && hdiutil verify "$OUT"; then
        break
    fi
    if [ "$attempt" -eq 5 ]; then
        echo "hdiutil kept failing." >&2
        exit 1
    fi
    echo "hdiutil failed (attempt $attempt); retrying..." >&2
    sleep $((attempt * 5))
done
echo "Built $OUT"
