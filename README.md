# TuneIn Radio for Kodi (unofficial)

An unofficial Kodi audio addon (`plugin.audio.tuneinradio`) for TuneIn stations and
podcasts. It is not made or endorsed by TuneIn. It has two interfaces over the same
client: a plain folder listing that works in any skin, and a full-screen
TuneIn-style interface for a remote. It targets Kodi 19 or newer, has no
third-party Python dependencies, and has been run on Kodi 21.3 (Flatpak, Linux) only.

![Root folder in the Music window](docs/screenshots/root-music-window.png)

## Install into Kodi

**`--real` has not yet been run against a real profile.**

    tools/dev_install.sh --real

This copies the addon into `~/.var/app/tv.kodi.Kodi/data/addons/`, replacing an
installed copy with the same id, and changes no settings. Then enable it in Kodi's
add-on browser: Add-ons > My add-ons > Music add-ons (restart Kodi if it is not
listed). It then appears in two places:

- **Music add-ons**: the folder listing
- **Program add-ons**: the full-screen interface

`--link` (also never run) symlinks instead of copying. The Flatpak sandbox cannot see a
checkout under `~/src` unless you grant it access, so copying is the default.

## Features

- Browse home shelves (full-screen interface and folder "Home"), local radio, music,
  sports, news and talk, podcasts, by location and by language
- Search stations, shows and podcasts, with recent searches
- Station and show pages: description, what is on, schedule, shows, episodes
- Play live stations and podcast episodes; a background service follows the current
  show or song
- Favourites (stations and shows), kept by TuneIn; recently played, kept on this device
- Sign in with a code or a username and password, and sign out (see "Not verified")
- If a stream is dead, the station's next one is tried
- Settings: stream quality, location and language overrides, clear history

## The TuneIn interface

A full-screen interface of its own, for a remote control. Open it from Program
add-ons, from "Open TuneIn interface" in the addon's folder, or with
`RunScript(plugin.audio.tuneinradio)`.

![Home while a station plays](docs/screenshots/ui-home-playing.png)
![A station's page](docs/screenshots/ui-station.png)
![A podcast's page](docs/screenshots/ui-podcast.png)
![Search results](docs/screenshots/ui-search.png)
![The Music category](docs/screenshots/ui-category.png)
![Account](docs/screenshots/ui-account.png)
![Signing in with a code (the code shown is made up)](docs/screenshots/ui-signin.png)

- Left and right move between the sidebar and the cards; back returns to the page
  before, and closes the interface from the first one. Opening Home clears the pages
  that back would return to.
- Select plays a station or an episode, and opens a show or category. Info (`I`) opens
  the page of a station or show, and the menu button (`C`) offers that and adding or
  removing the favourite.
- A station's page has its shows and schedule, a show's page its episodes.
- Search lists recent searches under "New search".
- A heart marks favourites on every page. In the bar at the bottom, which appears while
  audio plays, it adds or removes what plays. TuneIn cannot keep single episodes as
  favourites, so they have none.
- Account signs in with a code entered on TuneIn's website, or with a username and
  password (older accounts). The password is not stored.
- A page shows at most 12 rows. When TuneIn sends more, the last row has a card for each
  of the rest.

`tools/make_skin.py` writes the skin XML and `tools/make_art.py` the textures. Edit
those, not what they write.

## Verified

Fix run after the final review, 2026-12-25, same Kodi, in a test profile used before:

- unit tests: 542 passed; live tests against TuneIn: 6 passed
- a station offers "Remove from TuneIn favourites" in a Music folder and in Recents once
  it is a favourite, and "Add" again after removal; with the favourites unknown (reply
  delayed on purpose), both, and the folder opens after 3 seconds
- a station played from the folder listing and one from the interface; Home; no
  tracebacks or skin errors in `kodi.log` (nobody was signed in, so that run could not
  show that account names stay out of the log; only unit tests cover that)
- the interface's playback, given made-up lists of streams on a local server: a missing
  stream, one that never answers and one that Kodi fails to open are each replaced by the
  next; one message if all fail; a stream that the user stops is not replaced
- the "Unavailable" badge, on cards marked so for the test

Final run before that review, 2026-12-25, Kodi 21.3 (Flatpak), Estuary, a new empty profile under Xvfb,
driven over JSON-RPC, with audio written to a pipe that nothing listens to:

- unit tests: 475 passed; live tests against TuneIn: 6 passed
- folder listing: root, the Music and Podcasts categories, search (on-screen keyboard),
  a station and a podcast episode playing (started with `Player.Open`), a favourite added
  and removed (`RunPlugin`, not the context menu), favourites and recents listed
- full-screen interface: Home, a category, a station page with Play and the favourite
  button both ways, a podcast page with an episode playing, search, the account page,
  the sign-in dialog opened with a code and cancelled
- running the interface again, on top and from Settings, returned to the one window
- `kodi.log`: no addon errors, no Python tracebacks, no skin errors; the device id is
  not in the log, and the addon's data folder holds no password

Seen in earlier runs during the build, not repeated in the final one:

- location, language, station info, schedule and show folders list
- clearing history; the settings dialog
- card menu, recent searches, the pause, stop and heart buttons in the bar, back
- the password keyboard appears and can be cancelled
- the remote keeps working while a slow station opens, and a dead stream gave Kodi's
  "Playback failed" message (it now gives the addon's own, once all streams have failed)
- a few HLS stations start playing from the interface
- the service sets the player's title and the `tunein.np.*` window properties,
  and clears them on stop

Follow-up after the re-review of those fixes, same day and setup (548 unit tests pass):

- a stream Kodi cannot open is told apart by the heading of Kodi's "Playback failed"
  message, which is closed; another message with an OK button, opened while a stream that
  never answers was opening, was left alone
- the same station stopped and started again at once, six times in a row, kept its
  playing state each time (before the fix, two runs in six lost it)
- unit tests only: streams left unasked when the time for asking runs out, Kodi being slow
  to answer while a stream opens, and a "started" signal that belongs to the stream before

On a Mac, 2026-12-25, Kodi 22.0 RC2 with a real audio output (nobody listened; a playing
clock on a real device is the evidence):

- the folder listing: a station, a local station and a podcast episode played, the clock
  ran and the track details showed; the interface played a station from a card
- stations whose server calls the stream "audio/aacp" play again and again when started
  over JSON-RPC, in Kodi's music player (see "Findings from real Kodi" for what happened
  before); MP3 and HLS stations still play
- KEXP's AAC stream started in about 10 seconds instead of 14; an AAC+ station in under 4

## Not verified

- a dead stream skipped when played from the folder listing in Kodi (unit tests only; the
  check it uses is the interface's, which was tried)
- the message for a station that TuneIn really refuses (unit tests only)

These need a TuneIn account, and none has been linked to a test device:

- completing a sign-in, by code or by password
- the signed-in account page, and sign-out (unit tests only)
- whether favourites made before signing in carry over to the account
- playing Premium stations or shows

Also not verified:

- `dev_install.sh --real` against a real Kodi profile, and `--link`: never run
- audible output: the build machine has no audio device, so nothing was heard
- any skin but Estuary, mouse or touch
- behaviour with no network (unit tests only)
- Kodi versions other than 21.3, including the Kodi 19 fallbacks
- `tunein.np.image` falling back to the station's picture (unit tests only)

## Known limitations

- The full-screen interface plays through Kodi's video player, so that the remote keeps
  working while a stream opens. Kodi's own player title stays on the station's name, and
  Kodi writes a `files` row per stream address and a resume point for part-played episodes
  in its video database. Those rows also hold a play count and the time last played, so
  they are a listening history that "clear history" does not remove (details under
  "Findings from real Kodi").
- Playing from the folder listing hands Kodi a single stream address: the first of the
  station's that answers. Each gets up to 4 seconds; once about 10 seconds have gone the
  rest are not asked, and the next of them is handed over untested. If none answers it is
  the very first. That search can take about 14 seconds, and reading a playlist that does
  not answer adds up to 5 seconds each, outside that limit. If Kodi then cannot play the
  address, the others are not tried. The interface does go on to the next, for up to about
  a minute in all.
- The check of a stream only asks whether its server has it. A station with one stream is
  not checked.
- If a stream that sends nothing is stopped while it opens, Kodi freezes for up to about 20
  seconds.
- "Unavailable" and "TuneIn says this is not available here" are all that is known: TuneIn
  does not say whether the region, Premium or something else is the reason.
- If TuneIn does not list the favourites within 3 seconds, a folder's context menus offer
  both adding and removing.
- Who is signed in is remembered for up to 5 minutes for the folder listing. Until then it
  can miss a change made elsewhere, such as unlinking the device on TuneIn's website.
- Playing from the folder listing can freeze Kodi briefly while the stream opens.
- Password sign-in sends the password as an https query parameter, because the old TuneIn
  service requires it here (a POST is answered with a browser challenge). It is encrypted
  in transit and never stored or logged by the addon, but TuneIn's servers could log it.
  Signing in with a code avoids this.
- Favourites saved before signing in may not carry over to the account.
- The Favourites row on the interface's Home changes only when Home is opened again.
- The episode length in a list is TuneIn's and can differ from the stream's (seen: 12 min
  listed, 17:13 played).
- Only tested under the Estuary skin on Kodi 21.3.

## Tests

    python3 -m pytest -q            # no network, Kodi replaced by stubs
    python3 -m pytest -q -m live    # talks to the real TuneIn service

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

- Kodi asks a stream's server what it is unless the addon says. Many servers answer
  "audio/aacp" (10 of 120 stations sampled), and Kodi gives that to its video player.
  Played from a `plugin://` address, that files the address in Kodi's video library.
  Chosen in Kodi's own Music window the station still plays every time. Started from
  outside through JSON-RPC `Player.Open` (remote-control apps, automations, this
  project's test tool) it plays once and is refused from then on: "ListItem type must be
  audio or video type". Seen on Kodi 21.3 and 22.0 RC2. Kodi gives the item a video tag
  because of the filed row, the addon's answer gives it a music tag, and an item with
  both is turned away. The folder listing now names the format itself (from TuneIn's
  `media_type`) and turns the question off, so Kodi keeps to its music player and files
  nothing. A station that Kodi filed before this fix stays refused over JSON-RPC until
  its row is removed from the `files` table of Kodi's video database.
- Kodi's music player connects to a radio stream about seven times before it plays. A
  server that takes 1.7 seconds to accept a connection, as KEXP's does, therefore takes
  12 to 14 seconds to start, with or without the addon. Naming the format saves two of
  those connections. The rest is Kodi's.

Observed on Kodi 21.3, Flatpak, under Xvfb. Without an audio device, playback was
checked as far as the player starting and the decoder opening. The service was
checked with a silent one (`KODI_AE_SINK=ALSA` and `ALSA_CONFIG_PATH` naming a
file that contains `pcm.default { type null }`). Nothing was heard. A null device takes
sound faster than real time, which makes podcast episodes end within seconds; episodes
were checked with one that writes to a FIFO read at the normal speed.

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
is given `windowed=True`.

**Opening a stream can freeze Kodi.** Its music player opens the stream on the
application thread: until the station answers, nothing is drawn and the remote is dead.
Kodi's video player opens it in the background, and shows only a busy dialog, which can
be closed without stopping the playback. Kodi picks the video player for an item with a
video info tag, and needs a MIME type and `setContentLookup(False)` not to ask the server
first, also on the application thread. The interface plays this way. Stations played from
the plain folder still use the music player.

Consequences for what the interface plays:

- Kodi's own `Player.Title` and `VideoPlayer.Title` stay on the station's name. For
  stations, `tunein.np.title`, the artwork and `MusicPlayer.Title` were seen to follow the
  show or song. `MusicPlayer.Artist` is set too, but was not checked. For an episode they
  are set once and do not change.
- Kodi's video database gets a row in `files` for each stream address (without its query),
  with its play count and the time it was last played, and a resume point in `bookmark`
  when an episode is stopped partway. The interface ignores the resume point. No way to prevent this was found: a music tag with the
  properties `inputstream=inputstream.ffmpeg` and `inputstream-player=videodefaultplayer`
  also reaches the video player, and leaves the same rows.
- Kodi stays in the interface when playback starts and when an episode ends.

**Schedule times.** `start` in TuneIn's schedule is in a time zone that differs between
device ids, `start_utc` is always GMT. The addon uses the latter.

**Titles follow the stream.** Kodi replaces the title the addon sets with the
title the stream sends (ICY), including an empty one; this was seen on BBC
Radio 1. A KEXP run that showed an empty `title` beside the label "KEXP" was
probably the same thing (inferred).

**Knowing whether a stream opened.** While a stream opens, `isPlayingAudio()` can still
speak of the one before it, though `getPlayingFile()` already gives the new address; only
`onAVStarted` is reliable. A stream that fails and one that the user stops both end with
`onPlayBackStopped`; `onPlayBackError` was not seen. The difference is Kodi's "Playback
failed" dialog, which comes within a second of a failure. Kodi gives up a server that
accepts and never answers after about 21 seconds.

**Updating what is playing.** A background service sets the player's title and
artist and the `tunein.np.title`, `tunein.np.subtitle` and `tunein.np.image`
properties on the Home window. `xbmc.Player().updateInfoTag` does nothing, with
no error, unless the item's path is the playing item's path. For a plugin that is
the `plugin://` URL, not the stream URL. After a successful update
`getPlayingFile()` returns that `plugin://` URL too. Titles sent by the stream can
still override the player's title, so the skinned interface should read the
`tunein.np.*` properties.

## Licence

MIT, see `LICENSE`.
