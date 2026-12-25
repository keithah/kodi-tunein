# TuneIn for Kodi Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One Kodi addon that offers TuneIn through a normal folder listing and a full-screen TuneIn-style interface, with sign-in, favourites, search, podcasts and playback.

**Architecture:** A Kodi-free package `tunein` (HTTP client, models, account, streams, local store) is built test-first on the host. Two thin front ends in `kodiui` call it: a plugin router for folder listings and a `WindowXML` window for the skinned interface. A small service keeps now-playing info fresh.

**Tech Stack:** Python 3 standard library only (`urllib`, `json`, `dataclasses`), Kodi 19+ Python API (`xbmc`, `xbmcgui`, `xbmcplugin`, `xbmcaddon`, `xbmcvfs`), pytest on the host.

**Spec:** `docs/superpowers/specs/2026-12-24-tunein-kodi-addon-design.md`

All paths below are relative to the repository root (`~/src/kodi-tunein`; the build itself ran under `kodi.tunein/` on a branch of the infra repo and was moved here afterwards). `ADDON` means `plugin.audio.tuneinradio/`. Run pytest and git from the repository root. Nothing is pushed.

## Global Constraints

- Addon id `plugin.audio.tuneinradio`; name `TuneIn Radio (unofficial)`; requires `xbmc.python` `3.0.0`.
- No third-party Python dependencies.
- `ADDON/resources/lib/tunein/` imports nothing from Kodi.
- Every TuneIn request carries `partnerId=RadioTime`, `serial=<device id>`, `formats=mp3,aac,ogg,hls`, `render=json`.
- Hosts: `https://opml.radiotime.com` and `https://api.tunein.com`. Always https; rewrite `http://` URLs TuneIn hands back.
- Never write a password to disk, settings or the log. Never log the serial in full.
- No shipped TuneIn logo; original artwork only.
- Default test run uses no network. Live tests are marked `@pytest.mark.live` and skipped unless `-m live`.
- Nothing unverified (code-link address, `c=drop`, favourite merge, Premium) is reported as working until exercised.
- User-facing errors are short notifications in plain words; never an unhandled traceback dialog.

## Review Focus

1. TuneIn returns a `text` outline ("No stations available", "No Favorites available") or an empty body → listing shows an empty-state line, not a crash or a playable dud.
2. Timeout, DNS failure, HTTP 403/5xx or a non-JSON body → `NetworkError`/`TuneInError`, surfaced as a notification.
3. `Tune.ashx` returns only `notcompatible`/`unavailable` streams, or a `.pls`/`.m3u` that is HTML or empty → "No playable stream", and the next stream is tried first.
4. Non-ASCII and punctuation in search text and titles (`"Ö3"`, `"rock & roll"`, emoji) → correctly encoded requests and intact labels.
5. Corrupt or half-written `recents.json` / `serial` file → treated as empty/regenerated, never fatal.

Each has a pinned test in the task that owns the code (Tasks 1, 1, 4, 1, 5).

---

### Task 1: Scaffold, models, and the OPML client

**Files:**
- Create: `pytest.ini`, `tests/conftest.py`, `tests/fixtures/opml_*.json`, `tests/test_models.py`, `tests/test_api_opml.py`
- Create: `ADDON/resources/lib/tunein/__init__.py`, `errors.py`, `models.py`, `http.py`, `api.py`

**Interfaces — Produces:**

```python
# errors.py
class TuneInError(Exception):      # .message: str, .code: str = ""
class NetworkError(TuneInError)

# models.py  (all @dataclass, all JSON round-trippable via to_dict()/from_dict())
Item(guide_id: str, title: str, kind: str, subtitle: str = "", image: str = "",
     playable: bool = False, browse_url: str = "", premium: bool = False,
     is_favorite: bool = False, bitrate: int = 0, start: str = "", duration: int = 0)
     # kind ∈ {"station","show","episode","category","text"}
Shelf(title: str, items: list[Item], more_url: str = "")
Profile(item: Item, description: str = "", location: str = "", genre: str = "",
        slogan: str = "", has_schedule: bool = False, shelves: list[Shelf] = [])
Stream(url: str, bitrate: int = 0, media_type: str = "", reliability: int = 0,
       is_direct: bool = True, is_hls: bool = False, playable: bool = True)
NowPlaying(title: str, subtitle: str = "", image: str = "")
Account(username: str, display_name: str = "")

# http.py
Fetch = Callable[[str, dict], Any]      # (url, params) -> parsed JSON
def fetch_json(url: str, params: dict, timeout: float = 10.0) -> Any
def fetch_text(url: str, timeout: float = 10.0) -> str

# api.py
class TuneInClient:
    def __init__(self, serial: str, locale: str = "en", latlon: str = "",
                 fetch: Fetch = fetch_json)
    def browse(self, category: str = "", guide_id: str = "", url: str = "") -> list[Shelf]
    def search_opml(self, query: str) -> list[Shelf]
    def describe(self, guide_id: str) -> Profile
    def schedule(self, guide_id: str) -> list[Item]
    def tune(self, guide_id: str) -> list[Stream]
```

`browse()` with no arguments returns the root. A flat body becomes one `Shelf(title="")`; outlines with `children` become one shelf each. `url` accepts only the two TuneIn hosts (else `TuneInError`), and has the global params re-applied. `premium` is true when the outline's `subtext`/`key` marks it unavailable for free users (`key == "unavailable"`), otherwise false.

- [ ] **Step 1: Record fixtures.** Save live JSON (throwaway serial) for: root browse, `c=music`, `c=podcast` (has `children`), `c=local`, `Search.ashx?query=kexp`, `Describe.ashx?id=s32537`, `Browse.ashx?c=schedule&id=s32537`, `Tune.ashx?id=s32537`, and a hand-made `opml_empty.json` whose body is one `{"element":"outline","type":"text","text":"No stations available"}`.
- [ ] **Step 2: Write failing tests** in `tests/test_api_opml.py` using a fake `fetch` that maps URL+params to fixtures and records calls:

```python
def test_every_request_carries_global_params(client, calls):
    client.browse()
    p = calls[-1].params
    assert (p["partnerId"], p["render"], p["formats"], p["serial"]) == ("RadioTime", "json", "mp3,aac,ogg,hls", "test-serial")

def test_root_browse_is_one_untitled_shelf_of_categories(client):
    [shelf] = client.browse()
    assert shelf.title == "" and shelf.items[0].title == "Local Radio"
    assert shelf.items[0].kind == "category" and not shelf.items[0].playable
    assert shelf.items[0].browse_url.startswith("https://opml.radiotime.com/Browse.ashx")

def test_children_become_titled_shelves(client):
    shelves = client.browse(category="podcast")
    assert shelves[0].title == "Music" and shelves[0].items

def test_text_outline_is_empty_state_not_playable(client):          # Review Focus 1
    [shelf] = client.browse(category="empty")
    assert [i.kind for i in shelf.items] == ["text"] and not shelf.items[0].playable

def test_station_outline(client):
    item = client.search_opml("kexp")[0].items[0]
    assert item.kind == "station" and item.playable and item.guide_id.startswith("s") and item.image.startswith("https://")

def test_search_encodes_non_ascii(client, calls):                    # Review Focus 4
    client.search_opml("Ö3 rock & roll")
    assert calls[-1].params["query"] == "Ö3 rock & roll"

def test_describe(client):
    p = client.describe("s32537")
    assert p.item.title == "KEXP" and p.location == "Seattle-Tacoma, WA" and p.has_schedule

def test_schedule_items_have_start_and_duration(client):
    s = client.schedule("s32537")
    assert s[0].kind == "show" and s[0].start and s[0].duration == 10800

def test_tune_returns_streams(client):
    s = client.tune("s32537")
    assert s[0].url.startswith("https://") and s[0].bitrate == 160 and s[0].media_type == "aac"

def test_fault_raises_tunein_error(client_with({"head": {"status": "403", "fault": "Authentication failure"}, "body": []})):
    with pytest.raises(TuneInError) as e: client.browse()
    assert e.value.message == "Authentication failure"

def test_browse_url_rejects_foreign_host(client):
    with pytest.raises(TuneInError): client.browse(url="https://evil.example/Browse.ashx")
```

And in `tests/test_http.py` (monkeypatch `urllib.request.urlopen`):

```python
def test_timeout_becomes_network_error(): ...            # Review Focus 2: socket.timeout -> NetworkError
def test_http_500_becomes_network_error(): ...
def test_non_json_body_becomes_tunein_error(): ...       # body "<html>…"
def test_query_is_utf8_percent_encoded(): ...            # "Ö3" -> "%C3%963" in the requested URL
```

`tests/test_models.py`: `Item.from_dict(item.to_dict()) == item` for each model.

- [ ] **Step 3: Run** `pytest -q` → all new tests fail on import.
- [ ] **Step 4: Implement** `errors.py`, `models.py`, `http.py`, `api.py` to the interfaces above. `conftest.py` puts `ADDON/resources/lib` on `sys.path` and registers the `live` marker; `pytest.ini` sets `addopts = -m "not live"`.
- [ ] **Step 5: Run** `pytest -q` → all pass.
- [ ] **Step 6: Commit** `feat(tunein): models and OPML client`.

### Task 2: Rich API — home, search, profile, now playing

**Files:**
- Modify: `ADDON/resources/lib/tunein/api.py`
- Create: `tests/fixtures/api_*.json`, `tests/test_api_rich.py`

**Interfaces — Produces (methods on `TuneInClient`):**

```python
def home(self) -> list[Shelf]
def category(self, guide_id: str) -> list[Shelf]          # api.tunein.com/categories/{id}
def search(self, query: str) -> list[Shelf]               # falls back to search_opml() on any TuneInError
def profile(self, guide_id: str) -> Profile               # falls back to describe()
def now_playing(self, guide_id: str) -> NowPlaying | None # None on any error
```

Mapping from `api.tunein.com` items: containers (`Type == "Container"`) → `Shelf(title=Title, items=Children)`; leaf `GuideId` prefix decides `kind` (`s`→station, `p`→show, `t`→episode, `c`/`g`/`r`/`a`→category); `playable` is true when `Actions.Play` exists; `browse_url` from `Actions.Browse.Url`; `premium` from `Actions.Play.IsPremium`-style flags if present, else false; `image` from `Image`.

- [ ] **Step 1: Record fixtures** for `/categories/home`, `/categories/music`, `/profiles?fullTextSearch=true&query=kexp`, `/profiles/s32537`, `/profiles/s32537/contents`, `/profiles/s32537/nowPlaying`.
- [ ] **Step 2: Write failing tests:**

```python
def test_home_shelves(client):
    shelves = client.home()
    assert shelves[0].title == "Trending" and len(shelves[0].items) == 10
    assert all(i.image.startswith("https://") for i in shelves[0].items)

def test_search_groups_by_container(client):
    shelves = client.search("kexp")
    assert any(i.guide_id == "s32537" and i.playable for s in shelves for i in s.items)

def test_search_falls_back_to_opml_on_error(client_failing_api): 
    assert client_failing_api.search("kexp")[0].items            # served from opml fixture

def test_profile_has_description_and_shelves(client):
    p = client.profile("s32537")
    assert p.item.title == "KEXP" and p.description

def test_now_playing(client):
    np = client.now_playing("s32537")
    assert np.title == "KEXP" and np.subtitle == "Eastern Echoes"

def test_now_playing_none_on_error(client_failing_api):
    assert client_failing_api.now_playing("s32537") is None
```

- [ ] **Step 3: Run** → fail. **Step 4: Implement.** **Step 5: Run** `pytest -q` → pass.
- [ ] **Step 6: Commit** `feat(tunein): home, search, profile, now playing`.

### Task 3: Account and favourites (spike, then code) — HUMAN CHECKPOINT

**Files:**
- Create: `ADDON/resources/lib/tunein/account.py`, `tests/test_account.py`, `tests/test_live.py`, `tools/account_spike.py`
- Modify: `ADDON/resources/lib/tunein/api.py`
- Modify: the spec's "Unverified" paragraph with what the spike found

**Interfaces — Produces:**

```python
# account.py
def load_or_create_serial(data_dir: str) -> str          # 32 hex chars in <data_dir>/serial
def rotate_serial(data_dir: str) -> str
LINK_URL: str                                            # verified address shown beside the code

# TuneInClient
def claim_code(self) -> str
def join(self, username: str, password: str) -> Account  # raises TuneInError("Authentication failure")
def account(self) -> Account | None                      # c=query; None when validation.deviceNotAssociated
def sign_out(self) -> bool                               # c=drop; True when account() is None afterwards
def favorites(self) -> list[Shelf]
def add_favorite(self, guide_id: str) -> None
def remove_favorite(self, guide_id: str) -> None
```

- [ ] **Step 1: Spike.** Write `tools/account_spike.py` (plain `urllib`, prints raw JSON) with sub-commands `claim`, `query`, `drop`, `presets`, `add ID`, `remove ID`, taking `--serial`. Run `claim`, `query`, `presets`, `add s32537`, `remove s32537` on a throwaway serial and save the bodies as fixtures. Find the device-linking address (search TuneIn's help pages; candidates `https://tunein.com/device`, `https://tunein.com/activate`).
- [ ] **Step 2: HUMAN CHECKPOINT.** Give Keith the code and address. After he links: run `query` (save body, redact identifiers, as `opml_account_query_linked.json`), `presets` (do account favourites appear? did the pre-link favourite survive?), then `drop` followed by `query`. Record all four answers in the spec. If linking by code does not work, remove code sign-in from Tasks 6 and 10 and say so. If `drop` does not unlink, `sign_out()` returns False and callers use `rotate_serial`.
- [ ] **Step 3: Write failing tests** from the recorded fixtures:

```python
def test_serial_is_created_once(tmp_path):
    a = load_or_create_serial(str(tmp_path)); assert len(a) == 32 and load_or_create_serial(str(tmp_path)) == a
def test_corrupt_serial_file_is_regenerated(tmp_path): ...   # file contains "\x00\x00" -> new 32-hex value
def test_claim_code(client): assert re.fullmatch(r"[A-Z0-9]{4,8}", client.claim_code())
def test_account_none_when_not_associated(client): assert client.account() is None
def test_account_linked(client_linked): assert client_linked.account().username
def test_join_bad_credentials(client):
    with pytest.raises(TuneInError) as e: client.join("x", "y")
    assert e.value.message == "Authentication failure"
def test_join_sends_password_only_in_that_call(client, calls): ...  # no later call's params contain "password"
def test_favorites_empty_state(client): assert client.favorites()[0].items[0].kind == "text"
def test_favorites_marks_items(client_with_presets): assert client_with_presets.favorites()[0].items[0].is_favorite
def test_add_and_remove_favorite_params(client, calls): ...  # Preset.ashx c=add / c=remove with id
```

`tests/test_live.py` (`@pytest.mark.live`, fresh random serial): browse root non-empty; `search("bbc")` non-empty; `tune` of first station result yields an https URL; `claim_code()` matches the pattern; add → favorites contains → remove.

- [ ] **Step 4: Run** → fail. **Step 5: Implement.** **Step 6: Run** `pytest -q` and `pytest -q -m live` → pass.
- [ ] **Step 7: Commit** `feat(tunein): account linking and favourites`.

### Task 4: Stream selection

**Files:** Create `ADDON/resources/lib/tunein/streams.py`, `tests/test_streams.py`

**Interfaces — Produces:**

```python
QUALITIES = ("best", "balanced", "saver")     # balanced: highest bitrate <= 128; saver: <= 64
def order_streams(streams: list[Stream], quality: str) -> list[Stream]
def unwrap(url: str, fetch_text=fetch_text) -> list[str]     # .pls/.m3u -> entries; other URLs -> [url]; .m3u8 untouched
def resolve(streams: list[Stream], quality: str, fetch_text=fetch_text) -> str   # raises TuneInError("No playable stream")
```

`order_streams` drops `playable == False` (URL contains `notcompatible` or TuneIn key `unavailable`), prefers direct, then reliability, then closeness to the quality target. When nothing fits the cap, the lowest bitrate wins.

- [ ] **Step 1: Failing tests:**

```python
def test_best_picks_highest_bitrate(): ...            # [64,160,128] -> 160
def test_balanced_caps_at_128(): ...                  # -> 128
def test_saver_falls_back_to_lowest_when_all_above_cap(): ...  # [128,160] -> 128
def test_unplayable_streams_are_dropped(): ...
def test_unwrap_pls(): ...      # "[playlist]\nFile1=https://a/x\nFile2=https://b/y" -> both
def test_unwrap_m3u_skips_comments_and_blank_lines(): ...
def test_unwrap_leaves_hls_alone(): ...               # ".m3u8" -> [url], fetch not called
def test_playlist_that_is_html_is_skipped_and_next_stream_used(): ...   # Review Focus 3
def test_no_playable_stream_raises(): ...             # Review Focus 3, message == "No playable stream"
```

- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass. **Step 5: Commit** `feat(tunein): stream selection`.

### Task 5: Local store

**Files:** Create `ADDON/resources/lib/tunein/store.py`, `tests/test_store.py`

**Interfaces — Produces:**

```python
class Store:
    def __init__(self, data_dir: str)
    def recents(self) -> list[Item]                 # newest first, max 50, unique by guide_id
    def add_recent(self, item: Item) -> None
    def searches(self) -> list[str]                 # newest first, max 20, unique case-insensitively
    def add_search(self, query: str) -> None
    def clear(self) -> None
```

Writes go to a temp file then `os.replace`.

- [ ] **Step 1: Failing tests:** ordering, cap at 50/20, de-duplication moves to front, persistence across instances, `clear()`, blank query ignored, and

```python
def test_corrupt_file_reads_as_empty_and_is_overwritten(tmp_path):     # Review Focus 5
    (tmp_path / "recents.json").write_text("{not json")
    s = Store(str(tmp_path)); assert s.recents() == []
    s.add_recent(item); assert Store(str(tmp_path)).recents() == [item]
```

- [ ] **Step 2–4:** fail → implement → pass. **Step 5: Commit** `feat(tunein): recents and search history`.

### Task 6: Folder-listing interface

**Files:**
- Create: `ADDON/addon.xml`, `ADDON/default.py`, `ADDON/resources/settings.xml`, `ADDON/resources/language/resource.language.en_gb/strings.po`, `ADDON/resources/icon.png`, `ADDON/resources/fanart.jpg`
- Create: `ADDON/resources/lib/kodiui/__init__.py`, `context.py`, `router.py`, `listing.py`, `player.py`
- Create: `tests/kodistubs/{xbmc,xbmcgui,xbmcplugin,xbmcaddon,xbmcvfs}.py`, `tests/test_router.py`, `tests/test_addon_files.py`

**Interfaces:**
- Consumes: everything in Tasks 1–5.
- Produces:

```python
# context.py
def get_client() -> TuneInClient      # serial from profile dir, locale and latlon from settings
def get_store() -> Store
def notify(message: str) -> None      # xbmcgui notification + xbmc.log
def setting(key: str) -> str

# router.py
def build_url(action: str, **params) -> str      # plugin://plugin.audio.tuneinradio/?action=…
def run(argv: list[str]) -> None
# actions: root, home, browse(category|id|url), search(q?), favorites, recents, profile(id),
#          schedule(id), play(id), fav_add(id), fav_remove(id), signin, signout, open_ui

# listing.py
def to_listitem(item: Item) -> tuple[str, xbmcgui.ListItem, bool]     # (url, listitem, is_folder)
def show(handle: int, shelves: list[Shelf], content: str = "songs") -> None

# player.py
def play(handle: int, guide_id: str) -> None     # resolve + setResolvedUrl; add_recent; notify on failure
```

Root order (spec): Open TuneIn interface · Home · Favourites · Recents · Local Radio · Music · Sports · News & Talk · Podcasts · By Location · By Language · Search · Sign in / Signed in as NAME (Sign out).

Rules: shelf titles in a listing become non-selectable-looking separator items only when there is more than one shelf; `text` items are non-playable, non-folder; playable items set `IsPlayable=true` and route through `play`; `premium` items get the label suffix ` [Premium]`; context menu on playable/profile items: Add to/Remove from TuneIn favourites, Station info, Schedule. `signin` offers "Link with a code" and "Username and password"; the code path shows a progress dialog with the code and `LINK_URL` and polls `client.account()` every 3 s for up to 5 minutes or until cancelled. `signout` confirms, calls `sign_out()`, and when it returns False rotates the serial after warning that device-only favourites are lost. Every action body is wrapped so `TuneInError`/`NetworkError` call `notify()` and end the directory with `succeeded=False`.

Settings ids: `quality` (best|balanced|saver, default best), `open_ui_on_launch` (bool, default true), `latlon` (text), `locale` (text, default empty = Kodi's), actions `clear_history`, `signin`, `signout`.

- [ ] **Step 1: Write Kodi stubs** recording calls (`addDirectoryItem(s)`, `endOfDirectory`, `setResolvedUrl`, `ListItem` properties/art/context menu, `Addon.getSetting`, `Dialog` answers scripted per test).
- [ ] **Step 2: Failing tests:**

```python
def test_root_lists_entries_in_spec_order(run_plugin): ...
def test_browse_lists_stations_as_playable_non_folders(run_plugin): ...
def test_category_item_url_round_trips_browse_url(run_plugin): ...
def test_text_item_is_not_playable_and_not_folder(run_plugin): ...
def test_premium_item_label_has_badge(run_plugin): ...
def test_play_resolves_and_records_recent(run_plugin): ...          # setResolvedUrl(True, path == stream url)
def test_play_failure_notifies_and_resolves_false(run_plugin): ...  # "No playable stream"
def test_network_error_notifies_and_fails_directory(run_plugin): ...
def test_search_prompts_then_lists_and_saves_history(run_plugin): ...
def test_fav_add_calls_client_and_refreshes(run_plugin): ...
def test_signin_by_code_polls_until_linked(run_plugin): ...
def test_signin_cancel_stops_polling(run_plugin): ...
def test_signin_password_is_never_stored_or_logged(run_plugin): ...  # no setSetting/log call contains it
def test_signout_rotates_serial_when_drop_fails(run_plugin): ...
```

`tests/test_addon_files.py`: `addon.xml`, `settings.xml` parse as XML; addon id/name/`xbmc.python` version match Global Constraints; every `#3xxxx` string id used in code or XML exists in `strings.po`; icon is 512×512 PNG.

- [ ] **Step 3: Run** → fail. **Step 4: Implement.** Icon and fanart are original (generated with a small script in `tools/make_art.py`, teal mark on navy; no TuneIn logo). **Step 5: Run** `pytest -q` → pass.
- [ ] **Step 6: Commit** `feat(plugin): folder-listing interface`.

### Task 7: Install into local Kodi and verify the plugin

**Files:** Create `tools/dev_install.sh`, `tools/kodi_rpc.py`, `README.md`

- [ ] **Step 1:** Find the Flatpak Kodi data dir (`~/.var/app/tv.kodi.Kodi/data/`), install by copying `ADDON/` into `addons/` (Flatpak sandboxes may not follow symlinks out of the sandbox; copy is the default, `--link` optional). Enable the addon and Kodi's web server/JSON-RPC through `userdata/guisettings.xml` / `advancedsettings.xml` if not already on; note in README exactly what was changed.
- [ ] **Step 2:** `tools/kodi_rpc.py` wraps JSON-RPC: `Addons.SetAddonEnabled`, `Files.GetDirectory plugin://…`, `Player.Open`, `Player.GetItem`, `GUI.ActivateWindow`, and a screenshot helper (`Input.ExecuteAction screenshot` or `xbmc.executebuiltin TakeScreenshot`).
- [ ] **Step 3: Verify, recording output in the task notes:** root directory lists 13 entries; `browse music` returns stations; `Player.Open` on a station plays (`Player.GetActivePlayers` non-empty, no error in `kodi.log`); search works; favourite add/remove round-trips. If Kodi cannot be started on this machine (no display), say so and mark these as not verified.
- [ ] **Step 4:** Settle the two spec questions on real Kodi: can one addon declare both `xbmc.python.pluginsource` and `xbmc.python.script`; can "launched from the Addons menu" be told apart from widget/favourite calls. Write the answers into the spec and into Task 9's notes. If auto-open cannot be detected safely, delete the `open_ui_on_launch` setting.
- [ ] **Step 5: Commit** `chore: dev install tooling and README`.

### Task 8: Now-playing service

**Files:** Create `ADDON/service.py`, `ADDON/resources/lib/kodiui/nowplaying.py`, `tests/test_nowplaying.py`; modify `ADDON/addon.xml` (`xbmc.service`), `player.py` (set window property `tunein.guide_id` on Home window when playback starts)

**Interfaces — Produces:**

```python
class NowPlayingUpdater:
    INTERVAL = 30
    def __init__(self, client, player, monitor)
    def tick(self) -> bool      # True when it pushed an update
```

`tick()` acts only while audio is playing and `tunein.guide_id` is set and matches a station (`s…`); it calls `client.now_playing`, and when the result differs from the last one pushed, calls `player.updateInfoTag` with title = show/track, artist = station, and artwork. It clears the property when playback stops. It sets window properties `tunein.np.title|subtitle|image` for the skinned interface.

- [ ] **Step 1: Failing tests:** no call when nothing plays; no call for a non-TuneIn item; update pushed once for identical consecutive results; property cleared on stop; a `now_playing` returning `None` changes nothing.
- [ ] **Step 2–4:** fail → implement → pass; then confirm in Kodi that the title changes on a station with show data. **Step 5: Commit** `feat(service): now-playing updates`.

### Task 9: Full-screen interface — shell, home and categories

**Files:**
- Create: `ADDON/script.py`, `ADDON/resources/lib/kodiui/window.py`, `viewmodel.py`
- Create: `ADDON/resources/skins/Default/1080i/script-tunein-main.xml`, `ADDON/resources/skins/Default/media/*.png`
- Create: `tests/test_viewmodel.py`, `tests/test_skin_xml.py`; extend `tools/make_art.py`

**Interfaces — Produces:**

```python
# viewmodel.py  (no Kodi imports; all navigation state lives here)
NAV = ["home","search","favorites","recents","local","music","sports","talk","podcasts","location","language","account"]
class Page: title: str; shelves: list[Shelf]; layout: str     # layout ∈ {"shelves","grid","profile","account"}; profile: Profile | None
class ViewModel:
    def __init__(self, client, store)
    def open_nav(self, key: str) -> Page
    def open_item(self, item: Item) -> Page | None     # None means "play it"
    def back(self) -> Page | None                      # None means "close the window"
    def toggle_favorite(self, item: Item) -> bool
    @property
    def current(self) -> Page

# window.py
class TuneInWindow(xbmcgui.WindowXML)     # binds ViewModel to controls; loads pages on a worker thread
def open_window() -> None
```

Control ids: sidebar list `100`; page title label `200`; shelf rows `301–306` (each a horizontal `fixedlist`/`list` with heading labels `311–316`); grid panel `400`; busy indicator `500`; now-playing bar group `600` (art `601`, title `602`, subtitle `603`, favourite `604`, stop `605`, play/pause `606`); empty-state label `700`.

Look (spec): 1080p, dark navy background `FF0B1B2B`, panels `FF12283D`, teal accent `FF14D8CC`, white text, rounded square cards 220×220 with title beneath, focused card scaled with a teal outline. Fonts: only `font10`, `font12`, `font13`, `font14`, `font_MainMenu`-free (Estuary names that Confluence-derived skins also define).

Behaviour: opening shows Home; left on the first card of a row moves to the sidebar; select on a category opens it (grid when one shelf, shelves when several); select on a playable item plays without leaving the window; back walks the history, then closes; context/`C` on a card toggles favourite; network work never blocks the UI thread, the busy indicator shows meanwhile; errors appear in the empty-state label and as a notification.

- [ ] **Step 1: Failing tests** (`test_viewmodel.py`): `open_nav("home")` merges Favourites and Recents shelves before TuneIn's when non-empty; a single-shelf category gives `layout == "grid"`, multi gives `"shelves"`; `open_item` on a station returns `None`; on a show/category returns a page; `back()` pops then returns `None` at the root; `toggle_favorite` flips and calls the client; an error from the client yields a page with one `text` item carrying the message. `test_skin_xml.py`: every skin XML is well-formed, every control id listed above exists exactly once in `script-tunein-main.xml`, every `<texture>` file name exists in `media/`, and only allowed font names are used.
- [ ] **Step 2: Run** → fail. **Step 3: Implement** view model, artwork, XML, window. Start mechanism per Task 7 Step 4.
- [ ] **Step 4: Run** `pytest -q` → pass. **Step 5:** install, open, and capture screenshots of Home and one category under Estuary; check focus travel sidebar↔rows↔grid, back, and play. Fix what the screenshots show.
- [ ] **Step 6: Commit** `feat(ui): full-screen interface with home and categories`.

### Task 10: Full-screen interface — profile, search, account, now-playing bar

**Files:**
- Modify: `viewmodel.py`, `window.py`, `script-tunein-main.xml`
- Create: `ADDON/resources/skins/Default/1080i/script-tunein-signin.xml`, `ADDON/resources/lib/kodiui/dialogs.py`; extend `tests/test_viewmodel.py`, `tests/test_skin_xml.py`

**Interfaces — Produces:**

```python
# viewmodel.py additions
def search(self, query: str) -> Page                # saves history; empty query -> page of recent searches
def account_state(self) -> Account | None
def begin_code_signin(self) -> str                  # returns the code
def poll_signin(self) -> Account | None
def password_signin(self, username: str, password: str) -> Account
def sign_out(self) -> bool
# dialogs.py
class SignInDialog(xbmcgui.WindowXMLDialog)         # shows code (label 801), address (802), status (803); buttons: use password (810), cancel (811)
```

Profile layout controls: art `900`, title `901`, meta line `902`, description textbox `903`, Play `910`, Favourite `911`, Schedule `912`; schedule/episodes list `920`; related shelves reuse `301–306`.

Behaviour: profile page for stations shows now playing in the meta line and the schedule list when `has_schedule`; for shows, the episode list, each playable. Search opens Kodi's keyboard, results as shelves. Account page shows either sign-in choices or "Signed in as NAME" with Sign out; sign-in dialog polls every 3 s, closes itself on success, and states that favourites saved before signing in may not carry over (or the verified behaviour from Task 3). The now-playing bar is visible only while audio plays, reads `tunein.np.*` properties, and its buttons act on the player; favourite toggles the playing station.

- [ ] **Step 1: Failing tests:** search saves history and returns shelves; empty query lists recent searches; profile page for a station has `layout == "profile"` and schedule items; for a show, episodes are playable; code sign-in returns the code then `poll_signin` returns `None` until linked; `password_signin` failure surfaces "Authentication failure" and stores nothing; `sign_out` False triggers serial rotation via the injected callback. Skin test extended with the new ids and the sign-in XML.
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5:** in Kodi: screenshots of a station page, a podcast page, search results, the sign-in dialog, and the bar while playing. Sign-in and sign-out through this interface with Keith's account if he is available; otherwise report them as not verified here.
- [ ] **Step 6: Commit** `feat(ui): profile, search, account and now-playing bar`.

### Task 11: Final verification

- [ ] `pytest -q` and `pytest -q -m live` → both pass; paste counts.
- [ ] Reinstall into Kodi from a clean copy; walk both interfaces once: browse, search, play a station, play a podcast episode, add/remove a favourite, recents.
- [ ] Grep `kodi.log` for `plugin.audio.tuneinradio` errors → none; grep the addon data dir and log for any password or full serial → none.
- [ ] Update `README.md` (install, features, what is verified and what is not) and the spec's status line.
- [ ] Commit `docs: README and verification notes`.
