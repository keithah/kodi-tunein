# TuneIn Radio for Kodi (unofficial)

A Kodi audio addon (`plugin.audio.tuneinradio`) for browsing, searching and
playing TuneIn stations and podcasts, and managing favourites. It is not made or
endorsed by TuneIn. It needs Kodi 19 or newer and has no third-party Python
dependencies. It has been run on Kodi 21.3 (Flatpak, Linux) only.

![Root folder in the Music window](docs/screenshots/root-music-window.png)

## The TuneIn interface

A full-screen interface of its own, for a remote control. Open it from Program
add-ons, from "Open TuneIn interface" in the addon's folder, or with
`RunScript(plugin.audio.tuneinradio)`.

![Home while a station plays](docs/screenshots/ui-home-playing.png)
![The Music category](docs/screenshots/ui-category.png)

- Left and right move between the sidebar and the cards; back returns to the page
  before, and closes the interface from the first one.
- Select plays a station, or opens a category or show. The menu button (`C`) adds or
  removes a favourite.
- The bar at the bottom appears while audio plays.

Station and show pages have no page of their own yet: a show opens as its shelves.
Signing in uses Kodi's plain dialogs.

`tools/make_skin.py` writes the skin XML and `tools/make_art.py` the textures. Edit
those, not what they write.

## Verified

In Kodi 21.3, in a throwaway profile under Xvfb:

- the addon enables, and the root, category, location, language, station info,
  schedule and show folders list
- search, including through the on-screen keyboard
- adding and removing a TuneIn favourite without signing in, and listing
- recents, and clearing history
- the settings dialog
- a station and a podcast episode start playing
- the TuneIn interface, under Estuary: moving between sidebar, rows, grid and bar;
  the sections; search; opening a genre and a show; back; playing from a card;
  favourites; pause and stop; its skin file loads without errors in Kodi's log
- the sign-in choices, link code and password keyboard appear and can be
  cancelled
- with a silent audio device, the background service sets the player's title and
  artist and the `tunein.np.*` window properties, and clears them on stop

## Not verified

- signing in and signing out: neither was ever completed
- `dev_install.sh --real` against a real Kodi profile, and `--link`: never run
- HLS streams: not deliberately tried
- the TuneIn interface under any skin but Estuary, with a mouse or touch, and with no
  network (unit tests only)
- audible output
- Kodi versions other than 21.3, including the Kodi 19 fallbacks
- `tunein.np.image` falling back to the station's picture (unit tests only)

## Tests

    python3 -m pytest -q            # no network, Kodi replaced by stubs
    python3 -m pytest -q -m live    # talks to the real TuneIn service

## Install into Kodi

**Not yet run:** `--real` has never been tried against a real profile.

    tools/dev_install.sh --real

This copies the addon into `~/.var/app/tv.kodi.Kodi/data/addons/`, replacing an
installed copy with the same id, and changes no settings. Enable it in Kodi under Add-ons > My add-ons > Music add-ons (restart
Kodi if it is not listed).

`--link` (also never run) symlinks instead of copying. The Flatpak sandbox cannot see a checkout
under `~/src` unless you grant it access, so copying is the default.

## Try it in a throwaway profile

This runs Kodi with no display and leaves your own Kodi profile alone. It needs
`xvfb-run`.

    TEST_DATA="${KODI_TEST_DATA:-$HOME/.var/app/tv.kodi.Kodi/tunein-test}"
    tools/dev_install.sh            # same as --test
    xvfb-run -a -s "-screen 0 1920x1080x24" flatpak run --die-with-parent \
        --command=sh tv.kodi.Kodi -c \
        'export XDG_DATA_HOME="$0"; exec kodi --standalone' "$TEST_DATA" &
    tools/kodi_rpc.py enable        # once Kodi is up; needed on first run only
    tools/kodi_rpc.py ls
    tools/kodi_rpc.py play 'plugin://plugin.audio.tuneinradio/?action=play&id=s32537'
    tools/kodi_rpc.py item
    tools/kodi_rpc.py call Application.Quit

The Flatpak `kodi` script takes its data folder from `XDG_DATA_HOME`, which is
why that variable is set inside the sandbox. `tools/kodi_rpc.py` with no
arguments lists its commands.

### What the test profile changes

Everything is under `~/.var/app/tv.kodi.Kodi/tunein-test/`, or `KODI_TEST_DATA`
if set (an absolute path that the Flatpak sandbox can see; the real Kodi data
folder is refused). The installed addon is replaced on each run. Settings files
that already exist are kept as they are.

`userdata/advancedsettings.xml`: JSON-RPC TCP port 9099 (`KODI_RPC_PORT`).

`userdata/guisettings.xml`:

- `services.esenabled` true and `services.esallinterfaces` false, so JSON-RPC and
  the EventServer accept connections from this machine only
- `services.esport` 9787 (`KODI_EVENT_PORT`), used by `kodi_rpc.py builtin`
- `debug.screenshotpath`, so `kodi_rpc.py screenshot` saves to `screenshots/`

The web server stays off, because Kodi cannot limit it to localhost.

## Findings from real Kodi

Observed on Kodi 21.3, Flatpak, under Xvfb. Without an audio device, playback was
checked as far as the player starting and the decoder opening. The service was
checked with a silent one (`KODI_AE_SINK=ALSA` and `ALSA_CONFIG_PATH` naming a
file that contains `pcm.default { type null }`). Nothing was heard.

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
| `ActivateWindow(Music,plugin://…,return)` | the plugin root | the addon id | Music |
| Run addon (`Addons.ExecuteAddon`) | the plugin root | the addon id | Music |
| Click in the Music add-ons list | `addons://sources/audio` | empty | Music |
| `Files.GetDirectory` from Home (JSON-RPC) | empty | empty | Home |
| Back from a subfolder | the subfolder | the addon id | Music |
| Refresh | the plugin root | the addon id | empty |

`sys.argv` had the same shape in every case tried. Only the click in the add-ons
list was distinct, and running the addon looked the same as `ActivateWindow`.
Favourites, menu items and widgets were not tried; they are expected to look like
one of the rows above.
So the addon never opens the interface by itself. It declares both extension points:
the Program add-ons entry opens the interface, and the Music add-ons entry and
`Addons.ExecuteAddon` open the plain folder.

**`xbmc.Player().play()` leaves the current window** for the visualisation unless it
is given `windowed=True`. While a stream opens, Kodi shows its own busy dialog and
ignores the remote; with a slow station that took about ten seconds.

**Titles follow the stream.** Kodi replaces the title the addon sets with the
title the stream sends (ICY), including an empty one; this was seen on BBC
Radio 1. A KEXP run that showed an empty `title` beside the label "KEXP" was
probably the same thing (inferred).

**Updating what is playing.** A background service sets the player's title and
artist and the `tunein.np.title`, `tunein.np.subtitle` and `tunein.np.image`
properties on the Home window. `xbmc.Player().updateInfoTag` does nothing, with
no error, unless the item's path is the playing item's path. For a plugin that is
the `plugin://` URL, not the stream URL. After a successful update
`getPlayingFile()` returns that `plugin://` URL too. Titles sent by the stream can
still override the player's title, so the skinned interface should read the
`tunein.np.*` properties.
