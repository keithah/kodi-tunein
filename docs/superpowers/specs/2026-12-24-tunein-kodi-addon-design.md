# TuneIn for Kodi — design

Date: 2026-12-24. Status: implemented 2026-12-25; see README for what is verified.

## Intent

A Python addon that brings TuneIn radio to Kodi in two ways from one install:

1. **A full-screen, TuneIn-style interface** — its own layout, colours and
   artwork, driven by the remote, that feels like the TuneIn app on a TV.
2. **The normal Kodi addon listing** — folders and playable items that work in
   any skin, with widgets, Kodi favourites and JSON-RPC.

Both sit on one shared TuneIn client and one sign-in. Keith asked for
sign-in/sign-out and "all TuneIn functionality we can".

## Goals

- Browse everything TuneIn exposes: home shelves, local radio, music, sports,
  news & talk, podcasts, by location, by language, and any sub-category.
- Search stations, shows, podcasts and topics.
- Station and show pages: description, now playing, schedule, related
  content, podcast episodes.
- Play live stations and podcast episodes, with title/artist/artwork shown in
  Kodi's player and refreshed while a station plays.
- Sign in, sign out, and show who is signed in.
- Favourites: list, add, remove — synced to the TuneIn account when signed
  in, kept on the device when not.
- Recently played (kept locally).
- Both interfaces offer the same features.

## Non-goals

- Creating TuneIn accounts, changing account details, or buying Premium.
- Kodi 18 / Python 2.
- Submission to the official Kodi repository (personal use; keep it tidy
  enough that it could be submitted later).
- Audiobooks, car mode, alarms, sleep timer (Kodi has its own).

## Anti-goals

- **No stored password.** A password, if typed, is used for one sign-in call
  and discarded. Only the device id is kept.
- **No bypassing ads, region blocks or Premium.** If TuneIn says a stream is
  unavailable, say so plainly.
- **No pretending to be official.** Name and description say "unofficial";
  artwork is original, in TuneIn's spirit, and does not ship TuneIn's logo.
- The skinned interface must never be the only way to do something.

## Constraints and verified facts

TuneIn has no public API for third parties. Two unauthenticated services
respond today (verified 2026-12-24 with curl):

| Service | Used for | Verified |
|---|---|---|
| `opml.radiotime.com` (`Browse.ashx`, `Search.ashx`, `Tune.ashx`, `Describe.ashx`, `Account.ashx`, `Preset.ashx`), `render=json` | category tree, stream lookup, station details, schedule, account, favourites | browse, tune, describe, schedule, podcast tree, account, preset add + list |
| `api.tunein.com` (`/categories/home`, `/categories/{id}`, `/profiles?fullTextSearch=true&query=`, `/profiles/{id}`, `/profiles/{id}/nowPlaying`) | home shelves with artwork, rich search, profile pages, now playing | home, search, nowPlaying |

Requests carry `partnerId=RadioTime`, a per-install random `serial` (the
device id), and `formats=mp3,aac,ogg,hls`. Without `formats`, stations come
back as "Not Supported".

Account calls, all on `Account.ashx` with `partnerId` + `serial`:

- `c=claim` → returns a short registration code (e.g. `DL76PL`) that the
  user enters on TuneIn's device-linking page. Verified.
- `c=join&username=&password=` → links the device to an account. Verified
  that bad credentials return 403 "Authentication failure".
- `c=query` → returns the linked account, or fault
  `validation.deviceNotAssociated`. Verified.
- `c=drop` → unlinks the device (sign out). **Not yet verified.**

Favourites: `Browse.ashx?c=presets` lists; `Preset.ashx?c=add|remove&id=`
changes. Works for an unlinked device (verified), so favourites exist before
sign-in.

**What the build found (2026-12-25):**

- The dialog sends the user to `tunein.com/devices` (fallback `tunein.com/pair`). The
  page exists, but linking a device with a code there is unconfirmed.
- `c=join` works only with its parameters in the query string: a POST from `urllib` is
  answered with a Cloudflare challenge. Only the refusal of bad credentials has been seen.
- `c=drop` on an unlinked device answers 200 with an empty body, so its reply proves
  nothing; sign-out asks `c=query` again afterwards.
- One addon declares both the plugin and the script extension points: Music add-ons opens
  the folder listing, Program add-ons opens the full-screen interface. "Launched from the
  Add-ons menu" could not be detected reliably, so the auto-open setting was removed.

**Still unverified** (needs a linked TuneIn account): a successful sign-in by either
method, `c=drop` on a linked device, whether favourites made before sign-in carry over to
the account, and Premium playback. None of these may be claimed as working until tested.

Environment: Kodi 21.3 (Omega) via Flatpak (`tv.kodi.Kodi`) on this machine;
Python 3.12 on the host for tests. Target Kodi 19+ (`xbmc.python` 3.0.0).

## Approaches

1. **One addon, two front doors — chosen.** A single addon holding the
   folder listing, the full-screen interface, and the shared client. One
   install, one settings page, one sign-in. Cost: the addon carries its own
   skin files and artwork. (Claude's pick; Keith left the how to Claude.)
2. **Separate addons** (listing + interface + shared module). Cleaner on
   paper, three installs to keep in step, no gain for personal use.
3. **Listing only, styled through skin views.** Not possible: an addon
   cannot add a view to someone else's skin.

For the look, Keith chose **TuneIn-style** over matching the active Kodi
skin.

## Design

### Shape

Everything lives under `kodi.tunein/` in the session's worktree (branch
`claude/happy-noyce-e7f804` of the repository rooted at `~/src`, which is
otherwise the infra repo). Whether it later moves to a repository of its own
is Keith's call; nothing in the design depends on it. The addon sits in a
subfolder named for its id so it can be zipped or symlinked straight into
Kodi:

```
kodi.tunein/
  plugin.audio.tuneinradio/
    addon.xml            plugin entry (provides audio) + script entry
    default.py           plugin entry: routes URLs to listing/playback
    script.py            opens the full-screen interface
    service.py           refreshes now-playing info while a station plays
    resources/
      settings.xml, language/…/strings.po
      lib/tunein/
        api.py           HTTP client for both services; no Kodi imports
        models.py        Item / Shelf / Profile / Stream, normalised from both services
        account.py       device id, claim / join / query / drop
        streams.py       pick a stream, unwrap .pls/.m3u playlists
        store.py         recents and small caches under the addon's data folder
      lib/kodiui/
        router.py, listing.py, player.py    folder-listing interface
        window.py, dialogs.py               full-screen interface
      skins/Default/1080i/*.xml, media/*    layout and artwork
  tests/                 pytest, with stubs standing in for Kodi's modules
  docs/
```

Addon id `plugin.audio.tuneinradio`, display name "TuneIn Radio
(unofficial)". (Claude's call; the bare `plugin.audio.tunein` id belongs to
an older addon.)

HTTP uses only Python's standard library, so the addon has no dependencies
beyond Kodi itself. (Claude's call.)

The rule that keeps this honest: `lib/tunein` knows nothing about Kodi and is
fully testable on the host; both interfaces call it and never talk to TuneIn
directly.

### Folder-listing interface

Root menu: Open TuneIn interface · Home · Favourites · Recents · Local Radio ·
Music · Sports · News & Talk · Podcasts · By Location · By Language · Search ·
Sign in / Signed in as … (Sign out).

- Folders map to TuneIn categories; stations and episodes are playable items
  with artwork, subtitle and bitrate.
- Playback resolves through `Tune.ashx` at play time
  (`setResolvedUrl`), so Kodi favourites and widgets keep working when stream
  addresses change.
- Context menu on items: Add to / Remove from TuneIn favourites, Station
  info, Schedule.
- Search keeps a short local history.

### Full-screen interface

A custom window at 1080p. Dark navy background, teal accent, rounded square
artwork cards, generous spacing. Entirely usable with arrows, select, back
and context.

```
┌──────────┬─────────────────────────────────────────────────────┐
│ TuneIn   │  Good evening                          🔍 Search    │
│          │                                                     │
│ ▸ Home   │  Trending                                           │
│   Search │  [▢][▢][▢][▢][▢][▢] →                               │
│   Favour.│  Local Radio                                        │
│   Recents│  [▢][▢][▢][▢][▢][▢] →                               │
│   Local  │  Music                                              │
│   Music  │  [▢][▢][▢][▢][▢][▢] →                               │
│   Sports │                                                     │
│   Talk   │                                                     │
│   Podcast│                                                     │
│   Places │                                                     │
│   Langs  │                                                     │
│ ──────── │                                                     │
│   Account│                                                     │
├──────────┴─────────────────────────────────────────────────────┤
│ [art] KEXP — Eastern Echoes            ♥   ⏹   ▶/⏸            │
└────────────────────────────────────────────────────────────────┘
```

- **Home:** horizontal shelves from `api.tunein.com/categories/home`, plus
  Favourites and Recents shelves when they have content.
- **Category pages:** a card grid, or shelves when TuneIn returns groups.
- **Station / show page:** large artwork, description, now playing, Play,
  Favourite, schedule list, related shelves; for podcasts, the episode list.
- **Search:** Kodi's keyboard, results grouped by type.
- **Now-playing bar:** always visible while something plays; artwork, station,
  current show/track, favourite toggle, stop, play/pause.
- **Account:** sign-in dialog shows the registration code in large type with
  the linking address, and checks every few seconds until linked; a second
  option signs in with username and password. Signed in, it shows the
  account name and a Sign out button.

### Sign-in and sign-out

- A random device id is generated on first run and stored in the addon's
  data folder.
- **By code (default):** request a code, show it, poll `c=query` until the
  device is linked or the user cancels. Works for accounts made with
  Google/Apple/Facebook because no password passes through Kodi.
- **By username/password:** one `c=join` call; the password is not saved.
- **Sign out:** `c=drop`, then clear cached account details. Device-local
  favourites remain reachable as TuneIn serves them.
- Signed-in state is always read back from TuneIn (`c=query`), cached
  briefly, never assumed.

### Playback

`Tune.ashx` returns several streams. Choose by a quality setting (best /
balanced / data saver), prefer direct streams, unwrap `.pls`/`.m3u`, fall
through to the next stream on failure. HLS is handed to Kodi as is. While a
station plays, the service asks `nowPlaying` about every 30 seconds and
updates the player's title, artist and artwork; it also records the item in
Recents.

### Settings

Stream quality · open the full-screen interface when the addon is launched
from the Addons menu (default on; never when called from a widget or a
favourite) · location override (lat/long) for Local Radio · language of
results (default: Kodi's) · clear recents and search history · account
(sign in / sign out).

### Errors

Network failure, a fault from TuneIn, or no playable stream each give a short
notification in plain words and a line in Kodi's log; they never raise an
unhandled error dialog. A category that comes back empty says so.

### Testing

- `lib/tunein` developed test-first with pytest against recorded responses
  from both services; no network in the default run.
- A separately marked live smoke run that hits the real services (browse,
  search, tune, claim, preset add/list/remove on a throwaway device id).
- Router and listing tested through stubs of Kodi's modules.
- The full-screen interface and playback checked by hand in the local
  Flatpak Kodi; skin XML checked for well-formedness in tests.
- Sign-in by code, sign-out, favourite sync and Premium checked with Keith's
  account before any of them is reported as working.

## Calls made after review (Claude's, for Keith to check)

- **Favourites live only at TuneIn**, keyed to the device id before sign-in
  and to the account after. There is no local favourites file and no merge
  logic. If TuneIn does not carry pre-sign-in favourites into the account,
  that is accepted and stated in the sign-in dialog.
- **Account work is built first**, as a short spike against the real service,
  because its results shape the Account screen.
  - If code linking turns out not to work, the addon ships with
    username/password sign-in only and says so.
  - If `c=drop` does not unlink, sign-out replaces the device id with a new
    one. Account favourites are unaffected; device-only favourites are lost,
    and the sign-out prompt says so.
- **Premium-only items are shown, with a "Premium" badge.** Playing one that
  TuneIn refuses gives a plain message. Whether Premium streams play when
  signed in to a Premium account is reported as untested unless Keith has
  Premium and tries it.
- **Fonts:** the full-screen interface is designed and checked under Estuary
  (Kodi's default skin) and uses only font names that common skins also
  define, so it stays readable elsewhere. It ships no fonts of its own.
- **Who checks what:** the builder runs tests and the live smoke run, and
  drives the local Kodi itself (install, JSON-RPC, screenshots) as far as the
  machine allows. Keith is needed for one thing: signing in with his own
  account, once, when the account spike is ready. Anything not exercised is
  reported as not verified.

## Left to the builder

- Exact normalisation between the two services' item shapes, and which
  service backs each screen where both could.
- Whether one addon may declare both a plugin and a script entry in Kodi 21,
  or whether the interface must be started with `RunScript` on a file path;
  verify on the local Kodi and pick what works.
- How to detect "launched from the Addons menu" reliably; if it cannot be
  done safely, drop the auto-open setting and keep the root menu item.
- Cache lifetimes, shelf sizes, focus and animation details, the precise
  palette and artwork.
- How to install into the Flatpak Kodi for development (symlink or zip).
