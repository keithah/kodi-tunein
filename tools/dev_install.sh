#!/bin/sh
# Copy the addon into a Kodi (Flatpak) data directory.
#
#   dev_install.sh [--test]   an isolated profile for testing (default)
#   dev_install.sh --real     your own Kodi: copies the addon, changes no settings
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
    data="$TEST_DATA"
    mkdir -p "$data/addons" "$data/userdata" "$data/screenshots"
fi

target="$data/addons/$ADDON_ID"
rm -rf "$target"
if [ "$link" = yes ]; then
    ln -s "$SOURCE" "$target"
else
    cp -r "$SOURCE" "$target"
    find "$target" -name __pycache__ -type d -prune -exec rm -rf {} +
fi
echo "Installed $ADDON_ID into $target"

if [ "$mode" = real ]; then
    echo "Enable it in Kodi: Add-ons > My add-ons > Music add-ons (restart Kodi if it is not listed)."
    exit 0
fi

# Test profile only. JSON-RPC over TCP and the EventServer listen on localhost unless
# told otherwise, so the web server (which cannot be limited to localhost) stays off.
if [ ! -f "$data/userdata/advancedsettings.xml" ]; then
    cat > "$data/userdata/advancedsettings.xml" <<XML
<advancedsettings version="1.0">
  <jsonrpc>
    <tcpport>$RPC_PORT</tcpport>
  </jsonrpc>
</advancedsettings>
XML
fi
if [ ! -f "$data/userdata/guisettings.xml" ]; then
    cat > "$data/userdata/guisettings.xml" <<XML
<settings version="2">
    <setting id="services.esenabled">true</setting>
    <setting id="services.esallinterfaces">false</setting>
    <setting id="services.esport">$EVENT_PORT</setting>
    <setting id="debug.screenshotpath">$data/screenshots/</setting>
</settings>
XML
fi
echo "Test profile: $data (JSON-RPC on 127.0.0.1:$RPC_PORT)"
