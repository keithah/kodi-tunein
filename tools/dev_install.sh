#!/bin/sh
# Copy the addon into a Kodi (Flatpak) data directory.
#
#   dev_install.sh [--test]   an isolated profile for testing (default)
#   dev_install.sh --real     your own Kodi: replaces any installed copy of the
#                             addon, changes no settings
#   --link                    symlink instead of copying (the sandbox must be
#                             able to see this checkout)
set -eu

ADDON_ID=plugin.audio.tuneinradio
SOURCE="$(cd "$(dirname "$0")/.." && pwd)/$ADDON_ID"
APP_DIR="$HOME/.var/app/tv.kodi.Kodi"
TEST_DATA="${KODI_TEST_DATA:-$APP_DIR/tunein-test}"
RPC_PORT="${KODI_RPC_PORT:-9099}"
EVENT_PORT="${KODI_EVENT_PORT:-9787}"

mode=test
link=no
for arg in "$@"; do
    case "$arg" in
        --test) mode=test ;;
        --real) mode=real ;;
        --link) link=yes ;;
        *) echo "usage: $0 [--test|--real] [--link]" >&2; exit 2 ;;
    esac
done

if [ "$mode" = real ]; then
    data="$APP_DIR/data"
    [ -d "$data/addons" ] || { echo "No Kodi addons folder at $data/addons" >&2; exit 1; }
else
    # The test profile gets settings written into it, so it must not be the real one.
    data="$(readlink -m "$TEST_DATA")"
    real="$(readlink -m "$APP_DIR/data")"
    case "$data/" in
        "$real"/*)
            echo "KODI_TEST_DATA is your real Kodi data folder ($data); nothing changed." >&2
            exit 1 ;;
    esac
    mkdir -p "$data/addons" "$data/userdata" "$data/screenshots"
fi

# Build the new copy beside the addons folder, then swap it in, so that a failed
# copy leaves the installed one alone.
target="$data/addons/$ADDON_ID"
staging="$(mktemp -d "$data/.$ADDON_ID.XXXXXX")"
# Keep the staging folder if it holds the only copy of the old addon.
trap '[ -e "$staging/old" ] && [ ! -e "$target" ] || rm -rf "$staging"' EXIT
if [ "$link" = yes ]; then
    ln -s "$SOURCE" "$staging/new"
else
    cp -r "$SOURCE" "$staging/new"
    find "$staging/new" -name __pycache__ -type d -prune -exec rm -rf {} +
fi
if [ -e "$target" ] || [ -L "$target" ]; then
    mv "$target" "$staging/old"
    replaced=" (replaced the copy that was there)"
else
    replaced=""
fi
mv "$staging/new" "$target" || { [ -z "$replaced" ] || mv "$staging/old" "$target"; exit 1; }
echo "Installed $ADDON_ID into $target$replaced"

if [ "$mode" = real ]; then
    echo "Enable it in Kodi: Add-ons > My add-ons > Music add-ons (restart Kodi if it is not listed)."
    exit 0
fi

# Test profile only. JSON-RPC over TCP and the EventServer listen on localhost unless
# told otherwise, so the web server (which cannot be limited to localhost) stays off.
kept=""
if [ -f "$data/userdata/advancedsettings.xml" ]; then
    kept=" advancedsettings.xml"
else
    cat > "$data/userdata/advancedsettings.xml" <<XML
<advancedsettings version="1.0">
  <jsonrpc>
    <tcpport>$RPC_PORT</tcpport>
  </jsonrpc>
</advancedsettings>
XML
fi
if [ -f "$data/userdata/guisettings.xml" ]; then
    kept="$kept guisettings.xml"
else
    cat > "$data/userdata/guisettings.xml" <<XML
<settings version="2">
    <setting id="services.esenabled">true</setting>
    <setting id="services.esallinterfaces">false</setting>
    <setting id="services.esport">$EVENT_PORT</setting>
    <setting id="debug.screenshotpath">$data/screenshots/</setting>
</settings>
XML
fi
if [ -z "$kept" ]; then
    echo "Test profile: $data (JSON-RPC on 127.0.0.1:$RPC_PORT)"
else
    echo "Test profile: $data"
    echo "Kept the existing settings, so ports and paths are as they say:$kept"
fi
