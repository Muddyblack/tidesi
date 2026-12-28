#!/usr/bin/env bash
# Preview the working copy in plasmoidviewer: scripts/view.sh [planar|horizontal|…]
#
# The viewer has to match the running Plasma: it loads the system's desktop
# containment, QML modules and GL drivers. The flake's pinned viewer is often
# older than those and then draws a black window and aborts, so it is only the
# last resort.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
form="${1:-planar}"

"$root/scripts/build-kde-package.sh" "$root/build/kde"

# The dev shell points Qt at its pinned KDE, which the viewer must not see: put
# back what the session had (flake.nix remembers it).
if [ -n "${TIDESI_HOST_QT_PLUGIN_PATH+set}" ]; then
    export QT_PLUGIN_PATH="$TIDESI_HOST_QT_PLUGIN_PATH"
    unset QML_IMPORT_PATH
fi

args=(-a "$root/build/kde" -f "$form")

# Give the planar widget room for its full representation on first launch.
if [ "$form" = planar ]; then
    args+=(-s 700x800)
fi

# The system's own viewer: NixOS system packages first, then a distro package.
for viewer in /run/current-system/sw/bin/plasmoidviewer /usr/bin/plasmoidviewer; do
    [ -x "$viewer" ] && exec "$viewer" "${args[@]}"
done

# NixOS without plasma-sdk installed: `nixpkgs` in the registry is the system's.
if [ -e /etc/NIXOS ] && command -v nix >/dev/null 2>&1; then
    exec nix shell nixpkgs#kdePackages.plasma-sdk nixpkgs#kdePackages.plasma-desktop -c plasmoidviewer "${args[@]}"
fi

if command -v plasmoidviewer >/dev/null 2>&1; then
    exec plasmoidviewer "${args[@]}"
fi

if command -v nix >/dev/null 2>&1; then
    exec nix shell "$root#view-tools" -c plasmoidviewer "${args[@]}"
fi

echo "error: plasmoidviewer not found; install plasma-sdk" >&2
exit 1
