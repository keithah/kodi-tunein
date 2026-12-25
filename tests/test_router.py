"""The folder-listing interface, driven the way Kodi drives it, against stubs."""
import threading
import urllib.parse

import pytest
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from kodiui import context, router
from tunein import http
from tunein.errors import NetworkError
from tunein.models import Item
from tunein.store import Store

from test_api_opml import load

BASE = "plugin://plugin.audio.tuneinradio/"
HANDLE = 7
STREAM = "http://stream.example/kexp.mp3"

ROOT_LABELS = ["Open TuneIn interface", "Home", "Favourites", "Recents", "Local Radio",
               "Music", "Sports", "News & Talk", "Podcasts", "By Location", "By Language",
               "Search", "Sign in"]


def ok(*body, **head):
    return {"head": dict(head, status="200"), "body": list(body)}


def station(guide_id="s32537", text="KEXP", **extra):
    return dict({"type": "audio", "item": "station", "guide_id": guide_id, "text": text,
                 "URL": "http://opml.radiotime.com/Tune.ashx?id=" + guide_id}, **extra)


NOT_LINKED = {"head": {"status": "400", "fault": "Device is not associated",
                       "fault_code": "validation.deviceNotAssociated"}}
LINKED = ok({"type": "text", "text": "example-listener"})


class Server:
    """TuneIn, answering from a table. Keys are "Browse:music", "Account:query", etc."""

    def __init__(self):
        self.calls = []
        self.replies = {
            "Account:query": NOT_LINKED,
            "Account:claim": load("opml_account_claim.json"),
            "Account:join": ok(),
            "Account:drop": ok(),
            "Preset:add": ok(),
            "Preset:remove": ok(),
            "Browse:local": load("opml_local.json"),
            "Browse:music": load("opml_music.json"),
            "Browse:presets": load("opml_presets.json"),
            "Browse:schedule": load("opml_schedule_s32537.json"),
            "Tune": ok({"url": STREAM, "bitrate": "128", "media_type": "mp3"}),
            "Describe": load("opml_describe_s32537.json"),
            "home": load("api_home.json"),
            "profiles": load("api_search_kexp.json"),
            "profiles/s32537": load("api_profile_s32537.json"),
            "profiles/s32537/contents": load("api_profile_contents_s32537.json"),
            "profiles/s32537/nowPlaying": load("api_now_playing_s32537.json"),
        }

    def __call__(self, url, params, timeout=10.0):
        self.calls.append((url, dict(params)))
        parts = urllib.parse.urlsplit(url)
        key = parts.path.strip("/")
        if key.endswith(".ashx"):
            key = key[:-len(".ashx")]
            if "c" in params:
                key += ":" + params["c"]
        elif key == "categories/home":
            key = "home"
        reply = self.replies[key]
        if isinstance(reply, list):  # successive answers, the last one repeating
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def pages(self):
        """The calls, without the ones that only ask for the favourites."""
        return [c for c in self.calls if c[1].get("c") != "presets"]

    def commands(self, endpoint):
        return [p.get("c") for u, p in self.calls if u.endswith(endpoint + ".ashx")]


class Plugin:
    def __init__(self, server, data_dir):
        self.server = server
        self.data_dir = data_dir

    def __call__(self, action="", handle=HANDLE, **params):
        xbmcplugin.reset()
        query = "?" + urllib.parse.urlencode(dict(params, action=action)) if action else ""
        router.run([BASE, str(handle), query])

    def follow(self, url, handle=HANDLE):
        """Run a plugin URL that a listing handed out."""
        assert url.startswith(BASE)
        xbmcplugin.reset()
        router.run([BASE, str(handle), url[len(BASE):]])

    @property
    def labels(self):
        return [li.label for _, li, _ in xbmcplugin.items]

    def entry(self, label):
        return next(e for e in xbmcplugin.items if e[1].label == label)


@pytest.fixture
def server():
    return Server()


@pytest.fixture
def run_plugin(server, tmp_path, monkeypatch):
    for module in (xbmc, xbmcgui, xbmcplugin, xbmcaddon):
        module.reset()
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    monkeypatch.setattr(context, "fetch_json", server)
    return Plugin(server, tmp_path / "addon_data" / "plugin.audio.tuneinradio")


def params_of(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


def test_build_url():
    url = router.build_url("browse", url="https://opml.radiotime.com/Browse.ashx?c=a&x=1")
    assert url.startswith(BASE + "?action=browse&url=")
    assert params_of(url)["url"] == "https://opml.radiotime.com/Browse.ashx?c=a&x=1"


def test_root_lists_entries_in_spec_order(run_plugin):
    run_plugin()
    assert run_plugin.labels == ROOT_LABELS
    actions = [(params_of(url)["action"], params_of(url).get("category"), folder)
               for url, _, folder in xbmcplugin.items]
    assert actions == [
        ("open_ui", None, False), ("home", None, True), ("favorites", None, True),
        ("recents", None, True), ("browse", "local", True), ("browse", "music", True),
        ("browse", "sports", True), ("browse", "talk", True), ("browse", "podcast", True),
        ("browse", None, True), ("browse", "lang", True), ("search", None, False),
        ("signin", None, False)]
    assert xbmcplugin.ended == [(HANDLE, True)]


def test_root_links_places_and_languages_as_tunein_does(run_plugin):
    """c=location and c=language are refused by TuneIn: "Invalid root category"."""
    run_plugin()
    assert params_of(run_plugin.entry("By Location")[0]) == {"action": "browse", "id": "r0"}
    assert params_of(run_plugin.entry("By Language")[0]) == {"action": "browse",
                                                             "category": "lang"}


def test_root_shows_who_is_signed_in(run_plugin, server):
    server.replies["Account:query"] = LINKED
    run_plugin()
    assert run_plugin.labels[-1] == "Signed in as example-listener (Sign out)"
    assert params_of(xbmcplugin.items[-1][0])["action"] == "signout"


def test_root_says_signed_in_without_a_name(run_plugin, server):
    server.replies["Account:query"] = ok()
    run_plugin()
    assert run_plugin.labels[-1] == "Signed in (Sign out)"


def test_root_still_lists_when_offline(run_plugin, server):
    server.replies["Account:query"] = NetworkError("Could not connect. Check your network.")
    run_plugin()
    assert run_plugin.labels == ROOT_LABELS and xbmcplugin.ended == [(HANDLE, True)]


def test_root_asks_who_is_signed_in_only_now_and_then(run_plugin, server, monkeypatch):
    server.replies["Account:query"] = LINKED
    now = [1000.0]
    monkeypatch.setattr(context.time, "time", lambda: now[0])
    for _ in range(3):
        run_plugin()
        assert run_plugin.labels[-1] == "Signed in as example-listener (Sign out)"
    assert server.commands("Account") == ["query"]
    now[0] += 5 * 60 + 1
    run_plugin()
    assert server.commands("Account") == ["query"] * 2


def test_root_remembers_that_nobody_is_signed_in(run_plugin, server):
    run_plugin()
    run_plugin()
    assert server.commands("Account") == ["query"] and run_plugin.labels == ROOT_LABELS


def test_root_asks_again_after_a_failure(run_plugin, server):
    server.replies["Account:query"] = [NetworkError("blip"), LINKED]
    run_plugin()
    assert run_plugin.labels == ROOT_LABELS
    run_plugin()
    assert run_plugin.labels[-1].startswith("Signed in as")


def test_root_knows_about_signing_in_and_out_at_once(run_plugin, server):
    run_plugin()
    server.replies["Account:query"] = LINKED
    xbmcgui.answers["select"].append(1)
    xbmcgui.answers["input"].extend(["someone", "s3cret-pw"])
    run_plugin("signin", handle=-1)
    run_plugin()
    assert run_plugin.labels[-1].startswith("Signed in as")
    server.replies["Account:query"] = NOT_LINKED
    xbmcgui.answers["yesno"].append(True)
    run_plugin("signout", handle=-1)
    run_plugin()
    assert run_plugin.labels == ROOT_LABELS


def test_a_slow_account_reply_does_not_hold_up_the_root(run_plugin, server, monkeypatch):
    answer = threading.Event()

    def slow(url, params, timeout=10.0):
        assert timeout <= 3
        answer.wait(5)
        return server(url, params, timeout)

    monkeypatch.setattr(context, "fetch_json", slow)
    monkeypatch.setattr(context, "LOOKUP_SECONDS", 0.05)
    run_plugin()
    assert not answer.is_set() and run_plugin.labels == ROOT_LABELS
    answer.set()


@pytest.mark.parametrize("saved", ["nonsense", "[]", '{"at": "x"}', '{"at": 1e99}'])
def test_a_damaged_account_cache_is_ignored(run_plugin, server, saved):
    xbmcgui.Window(10000).setProperty(context.ACCOUNT, saved)
    run_plugin()
    assert run_plugin.labels == ROOT_LABELS and server.commands("Account") == ["query"]


def test_requests_use_settings_and_kodi_language(run_plugin, server):
    run_plugin("browse", category="music")
    assert server.pages()[-1][1]["locale"] == "en" and "latlon" not in server.pages()[-1][1]
    xbmcaddon.settings.update(locale="fr", latlon="47.6,-122.3")
    run_plugin("browse", category="music")
    assert server.pages()[-1][1]["locale"] == "fr"
    assert server.pages()[-1][1]["latlon"] == "47.6,-122.3"
    assert (run_plugin.data_dir / "serial").read_text() == server.pages()[-1][1]["serial"]


def test_browse_lists_stations_as_playable_non_folders(run_plugin):
    run_plugin("browse", category="local")
    url, li, folder = next(e for e in xbmcplugin.items if "KNKX" in e[1].label
                           and e[1].label.startswith("88.5"))
    assert not folder and li.properties["isplayable"] == "true"
    assert params_of(url) == {"action": "play", "id": "s44526"}
    assert li.art["thumb"].startswith("https://") and li.art["icon"] == li.art["thumb"]
    assert li.info["title"] == li.label and li.info["comment"] == "The Lounge · 128 kbps"
    assert li.label2 == "The Lounge · 128 kbps" and not li.content_lookup
    assert xbmcplugin.content == ["songs"] and xbmcplugin.ended == [(HANDLE, True)]


def test_shelf_titles_separate_only_when_there_are_several(run_plugin, server):
    run_plugin("favorites")
    assert run_plugin.labels == ["[B]Shows (1)[/B]", "Variety Mix w/ Rotating Hosts",
                                 "[B]Stations (1)[/B]", "90.3 | KEXP (College Radio)"]
    url, li, folder = run_plugin.entry("[B]Shows (1)[/B]")
    assert not folder and "isplayable" not in li.properties
    server.replies["Browse:presets"] = ok({"text": "Stations (1)", "children": [station()]})
    run_plugin("favorites")
    assert run_plugin.labels == ["KEXP"]


def test_show_is_a_folder_that_opens_its_profile(run_plugin):
    run_plugin("favorites")
    url, li, folder = run_plugin.entry("Variety Mix w/ Rotating Hosts")
    assert folder and params_of(url) == {"action": "profile", "id": "p1360631"}
    assert "isplayable" not in li.properties


def test_category_item_url_round_trips_browse_url(run_plugin, server):
    run_plugin("browse", category="music")
    url, li, folder = run_plugin.entry("Country")
    assert folder and params_of(url)["action"] == "browse"
    assert params_of(url)["url"] == "https://opml.radiotime.com/Browse.ashx?id=c57940"
    server.replies["Browse"] = ok(station())
    run_plugin.follow(url)
    assert server.pages()[-1][0] == "https://opml.radiotime.com/Browse.ashx"
    assert server.pages()[-1][1]["id"] == "c57940" and run_plugin.labels == ["KEXP"]


def test_browse_by_id(run_plugin, server):
    server.replies["Browse"] = ok(station())
    run_plugin("browse", id="c57940")
    assert server.pages()[-1][1]["id"] == "c57940" and run_plugin.labels == ["KEXP"]


def test_browse_refuses_a_foreign_url(run_plugin, server):
    run_plugin("browse", url="https://evil.example/x")
    assert server.calls == [] and xbmcplugin.ended == [(HANDLE, False)]
    assert xbmcgui.notifications[-1][1] == "That link is not a TuneIn address"


def test_text_item_is_not_playable_and_not_folder(run_plugin, server):
    server.replies["Browse:presets"] = load("opml_presets_empty.json")
    run_plugin("favorites")
    url, li, folder = run_plugin.entry("No Favorites available")
    assert not folder and "isplayable" not in li.properties and li.context == []
    run_plugin.follow(url, handle=-1)  # clicking it does nothing
    assert xbmcplugin.items == [] and xbmcplugin.ended == [] and xbmcgui.notifications == []


def test_empty_listing_says_so(run_plugin, server):
    server.replies["Browse:music"] = ok()
    run_plugin("browse", category="music")
    assert run_plugin.labels == ["Nothing here"] and xbmcplugin.ended == [(HANDLE, True)]


def test_labels_say_what_cannot_be_played(run_plugin, server):
    server.replies["Browse:music"] = ok(station(key="unavailable"))
    run_plugin("browse", category="music")
    assert run_plugin.labels == ["KEXP [Unavailable]"]
    server.replies["home"] = {"Items": [
        {"GuideId": "s1", "Title": "One", "Actions": {"Play": {"IsPremium": True}}}]}
    run_plugin("home")
    assert run_plugin.labels == ["One [Premium]"]


def test_context_menu_on_stations(run_plugin, server):
    server.replies["Browse:presets"] = load("opml_presets_empty.json")
    server.replies["Browse:music"] = ok(station(), station("t1", "An episode", item="topic"))
    run_plugin("browse", category="music")
    menu = run_plugin.entry("KEXP")[1].context
    assert [label for label, _ in menu] == ["Add to TuneIn favourites", "Station info",
                                            "Schedule"]
    assert menu[0][1] == "RunPlugin(%s?action=fav_add&id=s32537)" % BASE
    assert menu[1][1] == "Container.Update(%s?action=profile&id=s32537)" % BASE
    assert menu[2][1] == "Container.Update(%s?action=schedule&id=s32537)" % BASE
    episode = run_plugin.entry("An episode")[1].context
    assert [label for label, _ in episode] == ["Station info"]
    server.replies["Browse:presets"] = load("opml_presets.json")
    run_plugin("favorites")
    menu = run_plugin.entry("90.3 | KEXP (College Radio)")[1].context
    assert menu[0] == ("Remove from TuneIn favourites",
                       "RunPlugin(%s?action=fav_remove&id=s32537)" % BASE)


ADD, REMOVE = "Add to TuneIn favourites", "Remove from TuneIn favourites"


def favorite_actions(run_plugin, label="KEXP"):
    return [name for name, _ in run_plugin.entry(label)[1].context if name in (ADD, REMOVE)]


def test_listings_mark_favourites_from_tuneins_list(run_plugin, server):
    """The replies to browsing do not say what is a favourite."""
    server.replies["Browse:music"] = ok(station(), station("s2", "Other"))
    server.replies["Browse:presets"] = ok(station(is_preset="true"))
    run_plugin("browse", category="music")
    assert favorite_actions(run_plugin) == [REMOVE]
    assert favorite_actions(run_plugin, "Other") == [ADD]
    assert server.commands("Browse") == ["music", "presets"]  # once, not once an item


@pytest.mark.parametrize("saved", [True, False])
@pytest.mark.parametrize("favorite", [True, False])
def test_recents_do_not_trust_the_flag_saved_with_them(run_plugin, server, saved, favorite):
    Store(str(run_plugin.data_dir)).add_recent(
        Item("s32537", "KEXP", "station", playable=True, is_favorite=saved))
    server.replies["Browse:presets"] = (ok(station(is_preset="true")) if favorite
                                        else load("opml_presets_empty.json"))
    run_plugin("recents")
    assert favorite_actions(run_plugin) == [REMOVE if favorite else ADD]


@pytest.mark.parametrize("error", [NetworkError("Could not connect. Check your network."),
                                   RuntimeError("serial=abcdef")])
def test_both_actions_when_the_favourites_are_unknown(run_plugin, server, error):
    server.replies["Browse:music"] = ok(station(is_preset="true"))
    server.replies["Browse:presets"] = error
    run_plugin("browse", category="music")
    assert favorite_actions(run_plugin) == [ADD, REMOVE]
    assert xbmcplugin.ended == [(HANDLE, True)] and xbmcgui.notifications == []
    assert "abcdef" not in repr(xbmc.logs)


def test_slow_favourites_do_not_hold_up_a_listing(run_plugin, server, monkeypatch):
    answer = threading.Event()

    def slow(url, params, timeout=10.0):
        if params.get("c") == "presets":
            answer.wait(5)
        return server(url, params, timeout)

    monkeypatch.setattr(context, "fetch_json", slow)
    monkeypatch.setattr(context, "LOOKUP_SECONDS", 0.05)
    server.replies["Browse:music"] = ok(station())
    run_plugin("browse", category="music")
    assert not answer.is_set() and favorite_actions(run_plugin) == [ADD, REMOVE]
    answer.set()


def test_favourites_are_not_asked_for_without_stations_or_shows(run_plugin, server):
    run_plugin("browse", category="music")  # genres only
    assert server.commands("Browse") == ["music"]


def test_station_profile_offers_to_remove_a_favourite(run_plugin):
    run_plugin("profile", id="s32537")
    label = xbmcplugin.items[0][1].label
    assert favorite_actions(run_plugin, label) == [REMOVE]


def test_home_lists_shelves_with_separators_and_more_links(run_plugin, server):
    shelf = {"Type": "Container", "Title": "Trending",
             "ContainerNavigation": {"Url": "https://api.radiotime.com/categories/c1?serial=x"},
             "Children": [{"GuideId": "s1", "Title": "One", "Actions": {"Play": {}}}]}
    other = {"Type": "Container", "Title": "Other",
             "Children": [{"GuideId": "c2", "Title": "Two", "Actions": {}}]}
    server.replies["home"] = {"Items": [shelf, other]}
    run_plugin("home")
    assert run_plugin.labels == ["[B]Trending[/B]", "One", "More: Trending",
                                 "[B]Other[/B]", "Two"]
    url, _, folder = run_plugin.entry("More: Trending")
    assert folder and params_of(url)["url"] == "https://api.tunein.com/categories/c1"
    url, _, folder = run_plugin.entry("Two")  # no browse link: go by its id
    assert folder and params_of(url) == {"action": "browse", "id": "c2"}


def test_home_reads_a_real_reply(run_plugin):
    run_plugin("home")
    assert "Holiday Hits" in run_plugin.labels and xbmcplugin.ended == [(HANDLE, True)]


def test_station_profile(run_plugin):
    run_plugin("profile", id="s32537")
    url, li, folder = xbmcplugin.items[0]
    assert li.label.startswith("Play ") and not folder
    assert li.properties["isplayable"] == "true"
    assert params_of(url) == {"action": "play", "id": "s32537"}
    assert any(label.startswith("Now playing: ") for label in run_plugin.labels)
    schedule = run_plugin.entry("Schedule")
    assert schedule[2] and params_of(schedule[0]) == {"action": "schedule", "id": "s32537"}
    assert xbmcplugin.ended == [(HANDLE, True)]


def test_schedule_lists_start_times(run_plugin, pacific_time):
    run_plugin("schedule", id="s32537")
    url, li, folder = xbmcplugin.items[0]
    assert li.label == "16:00  Drive Time w/ Evie Stokes"  # TuneIn says 00:00, in GMT
    assert folder and params_of(url) == {"action": "profile", "id": "p1360619"}


def test_play_resolves_and_records_recent(run_plugin):
    run_plugin("play", id="s32537")
    [(handle, succeeded, li)] = xbmcplugin.resolved
    assert (handle, succeeded, li.path) == (HANDLE, True, STREAM)
    assert li.info["title"] == "KEXP" and li.art["thumb"].startswith("https://")
    assert xbmcgui.windows[10000]["tunein.guide_id"] == "s32537"
    assert xbmcgui.windows[10000]["tunein.url"] == STREAM
    [recent] = Store(str(run_plugin.data_dir)).recents()
    assert (recent.guide_id, recent.title, recent.playable) == ("s32537", "KEXP", True)
    run_plugin("recents")
    assert run_plugin.labels == ["KEXP"]


def test_play_uses_the_quality_setting(run_plugin, server):
    server.replies["Tune"] = ok({"url": "http://s/hi", "bitrate": "320"},
                                {"url": "http://s/lo", "bitrate": "48"})
    xbmcaddon.settings["quality"] = "saver"
    run_plugin("play", id="s32537")
    assert xbmcplugin.resolved[0][2].path == "http://s/lo"


def test_play_works_without_station_details(run_plugin, server):
    server.replies["Describe"] = NetworkError("Could not connect. Check your network.")
    run_plugin("play", id="s32537")
    assert xbmcplugin.resolved[0][1] is True and xbmcgui.notifications == []


def test_play_survives_a_full_disk(run_plugin, monkeypatch):
    def fail(self, item):
        raise OSError("No space left on device")

    monkeypatch.setattr(Store, "add_recent", fail)
    run_plugin("play", id="s32537")
    assert [r[1] for r in xbmcplugin.resolved] == [True]
    assert any("No space left" in message for message, _ in xbmc.logs)


def test_play_failure_notifies_and_resolves_false(run_plugin, server, monkeypatch):
    server.replies["Tune"] = ok({"url": "http://s/dead.pls"})
    monkeypatch.setattr(http, "_read", lambda url, timeout, limit=None: b"")
    run_plugin("play", id="s32537")
    assert [r[1] for r in xbmcplugin.resolved] == [False]
    assert xbmcgui.notifications == [("TuneIn Radio (unofficial)", "No playable stream")]
    assert "tunein.guide_id" not in xbmcgui.windows.get(10000, {})


def test_play_with_no_streams(run_plugin, server):
    server.replies["Tune"] = ok()
    run_plugin("play", id="p1360631")
    assert [r[1] for r in xbmcplugin.resolved] == [False]
    assert xbmcgui.notifications[-1][1] == "Nothing to play here"


def test_network_error_notifies_and_fails_directory(run_plugin, server):
    server.replies["Browse:music"] = NetworkError("Could not connect. Check your network.")
    run_plugin("browse", category="music")
    assert xbmcplugin.ended == [(HANDLE, False)] and xbmcplugin.items == []
    assert xbmcgui.notifications[-1][1] == "Could not connect. Check your network."
    assert any("Could not connect" in message for message, _ in xbmc.logs)


def test_unexpected_error_is_a_notification_not_a_traceback(run_plugin, server):
    server.replies["Browse:music"] = RuntimeError("serial=abcdef")
    run_plugin("browse", category="music")
    assert xbmcplugin.ended == [(HANDLE, False)]
    assert xbmcgui.notifications[-1][1] == "Something went wrong. See the Kodi log."
    log = "".join(message for message, _ in xbmc.logs)
    assert "RuntimeError" in log and "abcdef" not in log


def test_storage_error_is_reported(run_plugin, monkeypatch):
    def fail(data_dir):
        raise OSError("Read-only file system")

    monkeypatch.setattr(context, "load_or_create_serial", fail)
    run_plugin("browse", category="music")
    assert xbmcplugin.ended == [(HANDLE, False)]
    assert xbmcgui.notifications[-1][1] == "Could not read or save addon data."


def test_search_prompts_then_lists_and_saves_history(run_plugin, server):
    xbmcgui.answers["input"].append(" kexp ")
    run_plugin("search", handle=-1)
    assert Store(str(run_plugin.data_dir)).searches() == ["kexp"]
    [builtin] = xbmc.builtins
    assert builtin == "Container.Update(%s?action=search&q=kexp)" % BASE
    run_plugin.follow(builtin[len("Container.Update("):-1])
    assert server.pages()[-1][1]["query"] == "kexp"
    assert xbmcplugin.items and xbmcplugin.ended == [(HANDLE, True)]


def test_search_offers_history(run_plugin):
    Store(str(run_plugin.data_dir)).add_search("jazz")
    xbmcgui.answers["select"].append(1)
    run_plugin("search", handle=-1)
    assert xbmcgui.dialogs[0][1][1] == ["New search", "jazz"]
    assert xbmc.builtins == ["Container.Update(%s?action=search&q=jazz)" % BASE]


@pytest.mark.parametrize("history, kind, answer", [
    ([], "input", ""), (["jazz"], "select", -1)])
def test_search_cancelled(run_plugin, history, kind, answer):
    for query in history:
        Store(str(run_plugin.data_dir)).add_search(query)
    xbmcgui.answers[kind].append(answer)
    run_plugin("search")
    assert xbmc.builtins == [] and xbmcplugin.ended == [(HANDLE, False)]


def test_fav_add_calls_client_and_refreshes(run_plugin, server):
    run_plugin("fav_add", handle=-1, id="s32537")
    assert server.commands("Preset") == ["add"] and server.calls[-1][1]["id"] == "s32537"
    assert xbmc.builtins == ["Container.Refresh"] and xbmcplugin.ended == []
    assert xbmcgui.notifications[-1][1] == "Added to favourites"


def test_fav_remove(run_plugin, server):
    run_plugin("fav_remove", handle=-1, id="p17")
    assert server.commands("Preset") == ["remove"]
    assert xbmcgui.notifications[-1][1] == "Removed from favourites"


def test_episodes_cannot_be_favourited(run_plugin, server):
    run_plugin("fav_add", handle=-1, id="t1")
    assert server.calls == [] and xbmc.builtins == []


def test_signin_by_code_polls_until_linked(run_plugin, server):
    server.replies["Account:query"] = [NOT_LINKED, NetworkError("blip"), LINKED]
    xbmcgui.answers["select"].append(0)
    run_plugin("signin", handle=-1)
    assert server.commands("Account") == ["claim", "query", "query", "query"]
    assert xbmc.waits == [3, 3, 3]
    method, (heading, message) = xbmcgui.progress[0]
    code = server.replies["Account:claim"]["body"][0]["key"]
    assert method == "create" and code in message and "tunein.com/devices" in message
    assert xbmcgui.progress[-1][0] == "close"
    assert xbmcgui.notifications[-1][1] == "Signed in as example-listener"
    assert xbmc.builtins == ["Container.Refresh"]


def test_signin_cancel_stops_polling(run_plugin, server):
    xbmcgui.answers["select"].append(0)
    xbmcgui.cancel_after = 3
    run_plugin("signin", handle=-1)
    assert server.commands("Account").count("query") <= 2
    assert xbmcgui.progress[-1][0] == "close" and xbmc.builtins == []


def test_signin_by_code_gives_up_after_five_minutes(run_plugin, server):
    xbmcgui.answers["select"].append(0)
    run_plugin("signin", handle=-1)
    assert sum(xbmc.waits) == 300 and xbmcgui.progress[-1][0] == "close"
    assert xbmcgui.notifications[-1][1] == "Not signed in: the code was not used in time."


def test_signin_stops_when_kodi_quits(run_plugin, server):
    xbmcgui.answers["select"].append(0)
    xbmc.abort = True
    run_plugin("signin", handle=-1)
    assert server.commands("Account") == ["claim"] and xbmcgui.notifications == []


def test_signin_menu_cancelled(run_plugin, server):
    xbmcgui.answers["select"].append(-1)
    run_plugin("signin", handle=-1)
    assert server.calls == []


def test_signin_password_is_never_stored_or_logged(run_plugin, server):
    server.replies["Account:query"] = LINKED
    xbmcgui.answers["select"].append(1)
    xbmcgui.answers["input"].extend(["someone", "s3cret-pw"])
    run_plugin("signin", handle=-1)
    assert server.calls[0][1]["password"] == "s3cret-pw"
    assert xbmcgui.dialogs[0][1][1][1] == "Username and password (older accounts)"
    hidden = [d for d in xbmcgui.dialogs if d[0] == "input"][1]
    assert hidden[2]["option"] == xbmcgui.ALPHANUM_HIDE_INPUT
    assert xbmcgui.notifications[-1][1] == "Signed in as example-listener"
    assert xbmcaddon.writes == []
    assert "s3cret" not in repr((xbmc.logs, xbmc.builtins, xbmcgui.notifications,
                                 xbmcgui.windows))
    for path in run_plugin.data_dir.iterdir():
        assert b"s3cret" not in path.read_bytes()


@pytest.mark.parametrize("linked", [LINKED, ok()])  # with a name, and without
@pytest.mark.parametrize("by_code", [True, False])
def test_the_account_is_never_logged(run_plugin, server, linked, by_code):
    server.replies["Account:query"] = linked
    xbmcgui.answers["select"].append(0 if by_code else 1)
    xbmcgui.answers["input"].extend(["me@example.com", "s3cret-pw"])
    run_plugin("signin", handle=-1)
    if not by_code and linked is not LINKED:
        assert xbmcgui.notifications[-1][1] == "Signed in as me@example.com"
    run_plugin()  # its last entry says who is signed in
    log = repr(xbmc.logs)
    assert "Signed in" in log
    assert "me@example.com" not in log and "example-listener" not in log


def test_signin_wrong_password_is_not_logged(run_plugin, server):
    server.replies["Account:join"] = load("opml_account_join_bad.json")
    xbmcgui.answers["select"].append(1)
    xbmcgui.answers["input"].extend(["someone", "s3cret-pw"])
    run_plugin("signin", handle=-1)
    assert xbmcgui.notifications[-1][1] == "Authentication failure"
    assert "s3cret" not in repr((xbmc.logs, xbmcgui.notifications))


@pytest.mark.parametrize("inputs", [[""], ["someone", ""]])
def test_signin_password_cancelled(run_plugin, server, inputs):
    xbmcgui.answers["select"].append(1)
    xbmcgui.answers["input"].extend(inputs)
    run_plugin("signin", handle=-1)
    assert server.calls == []


def test_signout(run_plugin, server):
    xbmcgui.answers["yesno"].append(True)
    run_plugin("signout", handle=-1)
    assert server.commands("Account") == ["drop", "query"]
    assert xbmcgui.notifications[-1][1] == "Signed out"
    assert xbmc.builtins == ["Container.Refresh"]


def test_signout_declined(run_plugin, server):
    xbmcgui.answers["yesno"].append(False)
    run_plugin("signout", handle=-1)
    assert server.calls == []


@pytest.mark.parametrize("reset", [True, False])
def test_signout_rotates_serial_when_drop_fails(run_plugin, server, reset):
    server.replies["Account:query"] = LINKED
    xbmcgui.answers["yesno"].extend([True, reset])
    run_plugin("signout", handle=-1)
    serial = server.calls[0][1]["serial"]
    assert ((run_plugin.data_dir / "serial").read_text() != serial) is reset
    warning = xbmcgui.dialogs[-1][1][1].lower()
    assert "favourites" in warning and "lost" in warning
    assert xbmcgui.notifications[-1][1] == ("Signed out" if reset else "Still signed in")


def test_clear_history(run_plugin):
    store = Store(str(run_plugin.data_dir))
    store.add_search("jazz")
    run_plugin("clear_history", handle=-1)
    assert store.searches() == []
    assert xbmcgui.notifications[-1][1] == "Recents and search history cleared"


def test_open_ui_runs_the_script(run_plugin):
    run_plugin("open_ui", handle=-1)
    assert xbmc.builtins == ["RunScript(plugin.audio.tuneinradio)"]
    assert xbmcplugin.ended == []


@pytest.mark.parametrize("argv", [["default.py"], ["default.py", "something"]])
def test_run_script_without_a_handle_opens_the_folder(argv):
    xbmc.reset()
    xbmcplugin.reset()
    router.run(argv)
    assert xbmc.builtins == ["ActivateWindow(Music,%s,return)" % BASE]
    assert xbmcplugin.ended == []


def test_unknown_action_ends_the_directory(run_plugin):
    run_plugin("nonsense")
    assert xbmcplugin.ended == [(HANDLE, False)]


@pytest.mark.parametrize("tag", ["absent", "without setters"])
def test_kodi_19_gets_metadata_through_set_info(run_plugin, monkeypatch, tag):
    if tag == "absent":
        monkeypatch.delattr(xbmcgui.ListItem, "getMusicInfoTag")
    else:
        monkeypatch.setattr(xbmcgui.ListItem, "getMusicInfoTag", lambda self: object())
    run_plugin("browse", category="local")
    assert any(li.info.get("title", "").startswith("88.5") for _, li, _ in xbmcplugin.items)


def test_play_of_an_unavailable_station_fails_and_is_not_remembered(run_plugin, server):
    server.replies["Tune"] = ok({
        "element": "audio", "key": "unavailable",
        "url": "https://cdn-cms.tunein.com/service/Audio/notcompatible.enUS.mp3"})
    run_plugin("play", id="s32537")
    assert [r[1] for r in xbmcplugin.resolved] == [False]
    assert xbmcgui.notifications == [("TuneIn Radio (unofficial)", "TuneIn says this is not available here")]
    assert "tunein.guide_id" not in xbmcgui.windows.get(10000, {})
    assert Store(str(run_plugin.data_dir)).recents() == []


def test_play_survives_any_failure_fetching_details(run_plugin, server):
    server.replies["Describe"] = RuntimeError("serial=abcdef")
    run_plugin("play", id="s32537")
    assert [(r[1], r[2].path) for r in xbmcplugin.resolved] == [(True, STREAM)]
    assert xbmcgui.notifications == []
    log = "".join(message for message, _ in xbmc.logs)
    assert "RuntimeError" in log and "abcdef" not in log
