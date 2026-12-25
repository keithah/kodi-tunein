# TuneIn Radio for Kodi (unofficial)

A Kodi audio addon (`plugin.audio.tuneinradio`) for browsing, searching and
playing TuneIn stations and podcasts, and managing favourites. It is not made or
endorsed by TuneIn. It needs Kodi 19 or newer and has no third-party Python
dependencies. It has been run on Kodi 21.3 (Flatpak, Linux) only.

![Root folder in the Music window](docs/screenshots/root-music-window.png)

The "Open TuneIn interface" row does nothing yet: the skinned interface it opens
has not been written.

## Tests

    python3 -m pytest -q            # no network, Kodi replaced by stubs
    python3 -m pytest -q -m live    # talks to the real TuneIn service

## Install into Kodi

    tools/dev_install.sh --real

This copies the addon into `~/.var/app/tv.kodi.Kodi/data/addons/` and changes no
settings. Enable it in Kodi under Add-ons > My add-ons > Music add-ons (restart
Kodi if it is not listed).

`--link` symlinks instead of copying. The Flatpak sandbox cannot see a checkout
under `~/src` unless you grant it access, so copying is the default.

## Try it in a throwaway profile

This runs Kodi with no display and leaves your own Kodi profile alone. It needs
`xvfb-run`.

    tools/dev_install.sh            # same as --test
    xvfb-run -a -s "-screen 0 1920x1080x24" flatpak run --die-with-parent \
        --command=sh tv.kodi.Kodi -c \
        'export XDG_DATA_HOME="$HOME/.var/app/tv.kodi.Kodi/tunein-test"; exec kodi --standalone' &
    tools/kodi_rpc.py enable        # once Kodi is up; needed on first run only
    tools/kodi_rpc.py ls
    tools/kodi_rpc.py play 'plugin://plugin.audio.tuneinradio/?action=play&id=s32537'
    tools/kodi_rpc.py item
    tools/kodi_rpc.py call Application.Quit

The Flatpak `kodi` script takes its data folder from `XDG_DATA_HOME`, which is
why that variable is set inside the sandbox. `tools/kodi_rpc.py` with no
arguments lists its commands.

### What the test profile changes

Everything is under `~/.var/app/tv.kodi.Kodi/tunein-test/`. Files that already
exist are not overwritten.

`userdata/advancedsettings.xml`: JSON-RPC TCP port 9099 (`KODI_RPC_PORT`).

`userdata/guisettings.xml`:

- `services.esenabled` true and `services.esallinterfaces` false, so JSON-RPC and
  the EventServer accept connections from this machine only
- `services.esport` 9787 (`KODI_EVENT_PORT`), used by `kodi_rpc.py builtin`
- `debug.screenshotpath`, so `kodi_rpc.py screenshot` saves to `screenshots/`

The web server stays off, because Kodi cannot limit it to localhost.

## Findings from real Kodi

Observed on Kodi 21.3, Flatpak, under Xvfb, with no audio device. Playback was
checked as far as the player starting and the decoder opening; nothing was heard.

**One addon can be both a plugin and a script.** Adding
`<extension point="xbmc.python.script" library="script.py">` with
`<provides>executable</provides>` to `addon.xml`:

- the addon still works as a plugin, listed under Music add-ons
- it is also listed under Program add-ons, and clicking it there runs `script.py`
  with `argv=['']`
- `RunScript(plugin.audio.tuneinradio)` runs `script.py`

Without that extension point, `RunScript(special://home/addons/<id>/script.py)`
still runs the file, but Kodi logs that running a script without an addon is
deprecated and will be removed.

**"Launched from the Add-ons menu" cannot be detected reliably** from inside the
plugin. What the root listing sees:

| How the root was opened | `Container.FolderPath` | `Container.PluginName` | Window |
| --- | --- | --- | --- |
| `ActivateWindow(Music,plugin://…,return)` (favourites, menu items) | the plugin root | the addon id | Music |
| Run addon (`Addons.ExecuteAddon`) | the plugin root | the addon id | Music |
| Click in the Music add-ons list | `addons://sources/audio` | empty | Music |
| `Files.GetDirectory` from Home (widgets, JSON-RPC) | empty | empty | Home |
| Back from a subfolder | the subfolder | the addon id | Music |
| Refresh | the plugin root | the addon id | Music or empty |

`sys.argv` has the same shape in every case. Only the click in the add-ons list
is distinct, and running the addon looks the same as opening a favourite.
Recommendation: do not auto-open from the plugin. Declare both extension points,
so the Program add-ons entry opens the TuneIn interface and the Music add-ons
entry stays a plain folder. The `open_ui_on_launch` setting then has no job.

**Titles follow the stream.** The station name is set on the item, and Kodi
replaces it with the song title the stream sends. If the stream sends an empty
title, `Player.GetItem` shows an empty `title` while `label` keeps the station
name.

**Updating what is playing.** `xbmc.Player().updateInfoTag` does nothing, with
no error, unless the item's path is the playing item's path. For a plugin that is
the `plugin://` URL, not the stream URL. After a successful update
`getPlayingFile()` returns that `plugin://` URL too. Titles sent by the stream
(including empty ones) still replace the addon's title, so the skinned interface
should read the `tunein.np.*` window properties.

**Order.** TuneIn returns some lists in a different order on each request. Kodi
shows the order the addon gives it.
