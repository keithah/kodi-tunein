"""The interface's window, with stand-ins for its controls. Threads run when told to."""
from datetime import datetime, timedelta, timezone

import pytest
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from kodiui import account_ui, context, dialogs, player, window
from kodiui.viewmodel import NAV, ViewModel
from tunein.errors import NetworkError, TuneInError
from tunein.models import Account, Item, NowPlaying, Profile, Shelf
from tunein.store import Store

from test_router import STREAM, Server, ok
from test_viewmodel import Client, category, station

BACK, MENU, INFO = 92, 117, 11
SIDEBAR, TITLE, GRID, TILES, MESSAGE = 100, 200, 400, 410, 700
SEARCHES, LINES = 420, 920
PLAY, FAVORITE, SCHEDULE = 910, 911, 912
CODE, PASSWORD, SIGN_OUT = 863, 864, 865


class Threads:
    """Stands in for threading.Thread: jobs wait here until run() is called."""

    def __init__(self):
        self.jobs = []

    def __call__(self, target, name, daemon):
        jobs = self.jobs

        class Thread:
            def start(self):
                jobs.append(target)
        return Thread()

    def run(self, index=0):
        self.jobs.pop(index)()


@pytest.fixture
def threads(monkeypatch):
    threads = Threads()
    monkeypatch.setattr(window.threading, "Thread", threads)
    return threads


@pytest.fixture
def client():
    return Client()


@pytest.fixture
def ui(client, threads, tmp_path, monkeypatch):
    for module in (xbmc, xbmcgui, xbmcaddon):
        module.reset()
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    xbmc.opens.add(STREAM)
    ui = window.TuneInWindow(window.XML, "/addon", "Default", "1080i")
    ui.start(ViewModel(client, Store(str(tmp_path))))
    ui.onInit()
    return ui


@pytest.fixture
def home(ui, client, threads):
    client.replies["home"] = [Shelf("Trending", [station("s1"), station("s2")]),
                              Shelf("Explore", [category(), category("Jazz")])]
    threads.run()
    return ui


def titles(ui, control_id):
    return [item.getLabel() for item in ui.getControl(control_id).items]


def choose(ui, control_id, position=0):
    ui.getControl(control_id).selectItem(position)
    ui.onClick(control_id)


def section(ui, key):
    choose(ui, SIDEBAR, NAV.index(key))


def test_opening_loads_home_in_the_background(ui, threads):
    assert titles(ui, SIDEBAR)[:3] == ["Home", "Search", "Favourites"]
    assert ui.getFocusId() == SIDEBAR
    assert ui.getProperty("busy") == "1" and ui.getProperty("section") == "home"
    assert titles(ui, 301) == [] and len(threads.jobs) == 1


@pytest.mark.parametrize("control_id", [window.STOP, window.PLAY, window.FAVORITE,
                                        window.SCHEDULE])
def test_buttons_before_there_is_a_page(ui, control_id):
    ui.onClick(control_id)
    assert ui.getFocusId() == SIDEBAR


def test_cards_say_what_cannot_be_played(home, client, threads):
    client.replies["browse"] = [Shelf("", [
        station("s1", unavailable=True), station("s2", premium=True, unavailable=True),
        station("s3")])]
    section(home, "music")
    threads.run()
    assert [(i.getProperty("premium"), i.getProperty("unavailable"))
            for i in home.getControl(TILES).items] == [("", "1"), ("1", ""), ("", "")]


def test_home_fills_the_rows(home):
    assert titles(home, 301) == ["Station s1", "Station s2"]
    assert titles(home, 302) == ["Country", "Jazz"] and titles(home, 303) == []
    assert home.getControl(311).label == "[B]Trending[/B]"
    assert home.getControl(TITLE).label == "[B]Home[/B]"
    assert home.getProperty("layout") == "shelves" and home.getProperty("busy") == ""
    assert home.getFocusId() == 301


@pytest.mark.parametrize("image, layout, control_id", [
    ("https://img.example/1.png", "grid", GRID), ("", "tiles", TILES)])
def test_one_shelf_is_a_grid_and_without_pictures_tiles(home, client, threads, image, layout,
                                                        control_id):
    client.replies["browse"] = [Shelf("", [station(image=image)])]
    section(home, "music")
    threads.run()
    assert home.getProperty("layout") == layout and home.getFocusId() == control_id
    assert titles(home, control_id) == ["Station s1"] and titles(home, 301) == []
    assert home.getControl(control_id).items[0].getArt("thumb") == image
    assert home.getProperty("section") == "music"


def test_only_the_newest_page_is_shown(home, threads):
    section(home, "music")
    section(home, "sports")
    threads.run(1)
    threads.run(0)  # music arrives last
    assert home.getControl(TITLE).label == "[B]Sports[/B]"
    home.onAction(xbmcgui.Action(BACK))
    assert home.getControl(TITLE).label == "[B]Home[/B]"  # music never got into the history


def test_back_during_a_load_stays_here(home, threads):
    section(home, "music")
    home.onAction(xbmcgui.Action(BACK))
    assert home.getProperty("busy") == "" and home.getProperty("section") == "home"
    threads.run()
    assert home.getControl(TITLE).label == "[B]Home[/B]" and not home.closed


def test_back_returns_to_the_card_you_left_from_then_closes(home, threads):
    choose(home, 302, 1)
    threads.run()
    assert home.getControl(TITLE).label == "[B]Jazz[/B]"
    home.onAction(xbmcgui.Action(BACK))
    assert home.getFocusId() == 302 and home.getControl(302).getSelectedPosition() == 1
    home.onAction(xbmcgui.Action(BACK))
    assert home.closed


def test_a_page_that_arrives_after_closing_is_dropped(ui, threads):
    ui.onAction(xbmcgui.Action(BACK))
    assert ui.closed
    threads.run()
    assert titles(ui, 301) == [] and xbmcgui.notifications == []


def test_coming_back_from_another_window_keeps_your_place(home):
    home.onFocus(301)
    home.getControl(301).selectItem(1)
    home.setFocusId(1)
    home.onInit()
    assert home.getFocusId() == 301 and home.getControl(301).getSelectedPosition() == 1


def test_an_error_is_shown_and_notified(home, client, threads):
    client.replies["browse"] = NetworkError("Could not connect. Check your network.")
    section(home, "music")
    threads.run()
    assert home.getProperty("layout") == "message" and home.getFocusId() == SIDEBAR
    assert home.getControl(MESSAGE).label == "Could not connect. Check your network."
    assert xbmcgui.notifications[-1][1] == "Could not connect. Check your network."


def test_an_unexpected_error_is_logged_without_its_message(home, client, threads):
    client.replies["browse"] = RuntimeError("serial=abcdef")
    section(home, "music")
    threads.run()
    assert xbmcgui.notifications[-1][1] == "Something went wrong. See the Kodi log."
    log = "".join(message for message, _ in xbmc.logs)
    assert "RuntimeError" in log and "abcdef" not in log
    assert home.getProperty("busy") == "" and home.getProperty("section") == "home"


def test_a_station_plays_and_the_page_stays(home, threads, monkeypatch):
    monkeypatch.setattr(context, "fetch_json", Server())
    choose(home, 301)
    threads.run()
    [(url, listitem)] = xbmc.started
    assert url == listitem.getPath() == STREAM and listitem.info["title"] == "KEXP"
    properties = xbmcgui.windows[10000]
    assert (properties["tunein.guide_id"], properties["tunein.url"]) == ("s1", STREAM)
    assert [item.title for item in context.get_store().recents()] == ["KEXP"]
    assert home.getControl(TITLE).label == "[B]Home[/B]" and home.getFocusId() == 301


def test_only_the_newest_station_plays(home, threads, monkeypatch):
    monkeypatch.setattr(context, "fetch_json", Server())
    choose(home, 301, 0)
    choose(home, 301, 1)
    threads.run()
    threads.run()
    assert len(xbmc.started) == 1
    assert xbmcgui.windows[10000]["tunein.guide_id"] == "s2"


def test_a_station_that_cannot_play_says_so(home, monkeypatch):
    server = Server()
    server.replies["Tune"] = ok()
    monkeypatch.setattr(context, "fetch_json", server)
    player.resolve_and_play("s1")
    assert xbmc.started == [] and "tunein.guide_id" not in xbmcgui.windows.get(10000, {})
    assert xbmcgui.notifications[-1][1] == "Nothing to play here"


def test_menu_button_toggles_a_favourite(home, client, threads):
    home.setFocusId(301)
    xbmcgui.answers["contextmenu"].extend([1, 1])
    for favorite, call, message in (("1", "add_favorite", "Added to favourites"),
                                    ("", "remove_favorite", "Removed from favourites")):
        home.onAction(xbmcgui.Action(MENU))
        threads.run()
        assert client.calls[-1] == (call, "s1")
        assert home.getControl(301).items[0].getProperty("favorite") == favorite
        assert xbmcgui.notifications[-1][1] == message
    assert [d[1][0] for d in xbmcgui.dialogs] == [
        ["Go to this station", "Add to TuneIn favourites"],
        ["Go to this station", "Remove from TuneIn favourites"]]


def test_menu_button_elsewhere_does_nothing(home, threads):
    home.setFocusId(SIDEBAR)
    home.onAction(xbmcgui.Action(MENU))
    assert threads.jobs == []


def test_bar_buttons(home):
    home.onClick(606)
    home.onClick(605)
    assert xbmc.builtins == ["PlayerControl(Play)", "PlayerControl(Stop)"]
    assert home.getFocusId() == 301  # not left in the bar, which is going away


# Search

def test_search_lists_recent_ones_and_asks_for_a_new_one(home, client, threads):
    xbmcgui.answers["input"].append("kexp")
    section(home, "search")
    threads.run()
    assert titles(home, SEARCHES) == ["New search"] and home.getFocusId() == SEARCHES
    choose(home, SEARCHES)
    threads.run()
    assert ("search", "kexp") in client.calls
    assert home.getControl(TITLE).label == "[B]Search: kexp[/B]"
    home.onAction(xbmcgui.Action(BACK))
    assert titles(home, SEARCHES) == ["New search", "kexp"]
    client.calls.clear()
    choose(home, SEARCHES, 1)
    threads.run()
    assert client.calls == [("search", "kexp")]


def test_cancelled_search_stays_here(home, threads):
    xbmcgui.answers["input"].append("")
    section(home, "search")
    threads.run()
    choose(home, SEARCHES)
    assert threads.jobs == [] and home.getProperty("section") == "search"


# Station and show pages

@pytest.fixture
def profile(client):
    now = datetime.now(timezone.utc)
    client.replies["profile"] = Profile(
        Item("s1", "KEXP", "station", image="https://img.example/k.png", playable=True),
        description="Music.", location="Seattle", has_schedule=True,
        shelves=[Shelf("Shows", [Item("p8", "Drive Time", "show")])])
    client.replies["now_playing"] = NowPlaying("KEXP", "Eastern Echoes")
    client.replies["schedule"] = [
        Item("p%d" % n, "Show %d" % n, "show", duration=3600,
             start=(now + timedelta(minutes=60 * n - 90)).strftime("%Y-%m-%dT%H:%M:%S"))
        for n in range(3)]


@pytest.fixture
def station_page(home, threads, profile):
    home.setFocusId(301)
    home.onAction(xbmcgui.Action(INFO))
    threads.run()
    return home


def test_info_opens_the_stations_page(station_page):
    ui = station_page
    assert ui.getProperty("layout") == "profile" and ui.getFocusId() == PLAY
    assert ui.getControl(TITLE).label == "[B]Station[/B]"
    assert ui.getControl(900).image == "https://img.example/k.png"
    assert ui.getControl(901).label == "[B]KEXP[/B]"
    assert ui.getControl(902).label == "Seattle \u00b7 Eastern Echoes"
    assert ui.getControl(903).label == "Music."
    assert [ui.getProperty(name) for name in ("can_play", "can_favorite", "has_schedule")] == [
        "1", "1", "1"]
    assert titles(ui, LINES) == [] and titles(ui, 301) == ["Drive Time"]


def test_the_menu_opens_the_page_too(home, threads, profile):
    xbmcgui.answers["contextmenu"].append(0)
    home.setFocusId(301)
    home.onAction(xbmcgui.Action(MENU))
    threads.run()
    assert home.getProperty("layout") == "profile"
    home.onAction(xbmcgui.Action(BACK))
    assert home.getFocusId() == 301


def test_a_menu_that_is_closed_does_nothing(home, threads):
    xbmcgui.answers["contextmenu"].append(-1)
    home.setFocusId(301)
    home.onAction(xbmcgui.Action(MENU))
    assert threads.jobs == []


def test_play_button(station_page, threads, monkeypatch):
    monkeypatch.setattr(context, "fetch_json", Server())
    station_page.onClick(PLAY)
    threads.run()
    assert len(xbmc.started) == 1
    assert xbmcgui.windows[10000]["tunein.guide_id"] == "s1"


def test_favourite_button_shows_the_state(station_page, client, threads):
    ui = station_page
    assert (ui.getProperty("favorite"), ui.getProperty("favorite_label")) == (
        "", "Add to favourites")
    ui.onClick(FAVORITE)
    threads.run()
    assert client.calls[-1] == ("add_favorite", "s1")
    assert (ui.getProperty("favorite"), ui.getProperty("favorite_label")) == (
        "1", "In favourites")
    ui.onAction(xbmcgui.Action(BACK))
    assert ui.getControl(301).items[0].getProperty("favorite") == "1"


def test_schedule_button_opens_and_closes_the_schedule(station_page):
    ui = station_page
    ui.onClick(SCHEDULE)
    assert titles(ui, LINES) == ["Show 0", "Show 1", "Show 2"]
    assert ui.getControl(921).label == "[B]Schedule[/B]" and ui.getProperty("schedule_open")
    assert [i.getLabel2() for i in ui.getControl(LINES).items] == ["", "On now", ""]
    assert ui.getControl(LINES).items[1].getProperty("time")
    assert ui.getFocusId() == LINES and ui.getControl(LINES).getSelectedPosition() == 1
    ui.onClick(SCHEDULE)
    assert titles(ui, LINES) == [] and ui.getProperty("schedule_open") == ""


def test_episodes_play_from_the_list(home, client, threads, monkeypatch):
    monkeypatch.setattr(context, "fetch_json", Server())
    client.replies["profile"].shelves[0].items = [
        Item("t1", "One", "episode", playable=True, duration=711)]
    client.replies["home"][0].items.append(Item("p1", "A Show", "show"))
    section(home, "home")
    threads.run()
    choose(home, 301, 2)
    threads.run()
    assert titles(home, LINES) == ["One"] and home.getControl(921).label == "[B]Episodes[/B]"
    assert home.getControl(LINES).items[0].getLabel2() == "12 min"
    choose(home, LINES)
    threads.run()
    assert xbmcgui.windows[10000]["tunein.guide_id"] == "t1"
    home._player.onAVStarted()
    assert home.getProperty("playing_can_favorite") == ""  # TuneIn refuses episodes


def test_an_episodes_page_has_no_favourite_button(home, client, threads):
    client.replies["profile"] = Profile(Item("t1", "One", "episode", playable=True))
    home.setFocusId(301)
    home.onAction(xbmcgui.Action(INFO))
    threads.run()
    assert home.getProperty("can_favorite") == home.getProperty("has_schedule") == ""


# The heart in the bar

def test_the_bars_heart_follows_what_plays(home, client, threads):
    playing = xbmcgui.windows.setdefault(10000, {})
    playing["tunein.guide_id"] = "s2"
    home._player.onAVStarted()
    assert (home.getProperty("playing_can_favorite"), home.getProperty("playing_favorite")) == (
        "1", "")
    home.onClick(604)
    threads.run()
    assert client.calls[-1] == ("add_favorite", "s2")
    assert home.getProperty("playing_favorite") == "1"
    assert home.getControl(301).items[1].getProperty("favorite") == "1"
    playing["tunein.guide_id"] = "s1"
    home._player.onAVStarted()
    assert home.getProperty("playing_favorite") == ""


def test_the_bars_heart_when_the_stream_started_before_its_id_was_known(
        home, threads, monkeypatch):
    """Kodi can say that it plays before the player has set tunein.guide_id."""
    monkeypatch.setattr(context, "fetch_json", Server())
    choose(home, 301)
    threads.run()
    assert home.getProperty("playing_can_favorite") == "1"


def test_nothing_of_tuneins_in_the_bar(home, threads):
    home._player.onAVStarted()
    assert home.getProperty("playing_can_favorite") == ""
    home.onClick(604)
    assert threads.jobs == []


# Favourites that overlap

def press_menu_on(ui, position):
    xbmcgui.answers["contextmenu"].append(1)
    ui.setFocusId(301)
    ui.getControl(301).selectItem(position)
    ui.onAction(xbmcgui.Action(MENU))


@pytest.mark.parametrize("order", [(0, 0), (1, 0)])
def test_two_favourites_at_once_both_count(home, threads, order):
    press_menu_on(home, 0)
    press_menu_on(home, 1)
    for index in order:
        threads.run(index)
    assert [i.getProperty("favorite") for i in home.getControl(301).items] == ["1", "1"]
    assert [m for _, m in xbmcgui.notifications] == ["Added to favourites"] * 2
    assert home.getProperty("busy") == ""


def test_a_favourite_that_failed_says_so_after_a_newer_one(home, client, threads):
    press_menu_on(home, 0)
    press_menu_on(home, 1)
    threads.run(1)
    client.replies["add_favorite"] = TuneInError("TuneIn returned an error")
    threads.run(0)
    assert xbmcgui.notifications[-1][1] == "TuneIn returned an error"
    assert [i.getProperty("favorite") for i in home.getControl(301).items] == ["", "1"]


# Where the focus goes

def test_kodi_giving_the_sidebar_its_focus_is_not_the_user_moving(ui, client, threads):
    ui.setFocusId(1)
    ui.onInit()  # loads again, since nothing was shown yet
    ui.setFocusId(SIDEBAR)
    threads.run(1)
    assert ui.getFocusId() == TILES


@pytest.mark.parametrize("control_id", [SIDEBAR, 606])
def test_a_late_page_leaves_the_focus_where_the_user_went(home, threads, control_id):
    choose(home, 302, 1)
    home.getControl(SIDEBAR).selectItem(5)
    home.setFocusId(control_id)
    threads.run()
    assert home.getControl(TITLE).label == "[B]Jazz[/B]" and home.getFocusId() == control_id
    assert home.getControl(SIDEBAR).getSelectedPosition() == 5


def test_a_section_takes_the_focus_if_the_user_waited(home, threads):
    home.setFocusId(SIDEBAR)
    section(home, "music")
    threads.run()
    assert home.getFocusId() == TILES


def test_back_finds_the_card_you_left_through_the_sidebar(home, threads):
    home.setFocusId(302)
    home.onFocus(302)
    home.getControl(302).selectItem(1)
    home.setFocusId(SIDEBAR)
    home.onFocus(SIDEBAR)
    section(home, "music")
    threads.run()
    home.onAction(xbmcgui.Action(BACK))
    assert home.getFocusId() == 302 and home.getControl(302).getSelectedPosition() == 1


def test_an_error_while_drawing_is_reported(home, threads, monkeypatch):
    secret = "abcdef"

    def fail(page):
        raise RuntimeError(secret)

    monkeypatch.setattr(home, "_render", fail)
    section(home, "music")
    threads.run()
    assert xbmcgui.notifications[-1][1] == "Something went wrong. See the Kodi log."
    assert home.getProperty("busy") == ""
    assert "abcdef" not in "".join(message for message, _ in xbmc.logs)


# The account

def test_account_page_signed_out(home, threads):
    section(home, "account")
    threads.run()
    assert home.getProperty("layout") == "account" and home.getProperty("signed_in") == ""
    assert home.getControl(861).label == "[B]Not signed in[/B]"
    assert home.getFocusId() == CODE and xbmcgui.dialogs == []
    home.onAction(xbmcgui.Action(BACK))
    assert home.getControl(TITLE).label == "[B]Home[/B]"


@pytest.fixture
def sign_in_dialog(monkeypatch):
    """Runs instead of the dialog: set its answer with sign_in_dialog.update(...)."""
    answer = {}
    monkeypatch.setattr(dialogs.SignInDialog, "doModal",
                        lambda self: vars(self).update(answer))
    return answer


def test_signing_in_with_a_code(home, client, threads, sign_in_dialog):
    section(home, "account")
    threads.run()
    client.replies["account"] = Account("", "")
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s1")])]
    sign_in_dialog["account"] = Account("", "")
    home.onClick(CODE)
    threads.run()
    assert home.getControl(861).label == "[B]Signed in[/B]"
    assert home.getProperty("signed_in") == "1" and home.getFocusId() == SIGN_OUT
    assert xbmcgui.notifications[-1][1] == "Signed in"
    home.onAction(xbmcgui.Action(BACK))
    assert titles(home, 301) == ["Station s1"]  # the account's favourites


def test_cancelling_the_code_changes_nothing(home, client, threads, sign_in_dialog):
    section(home, "account")
    threads.run()
    page = home._vm.current
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s2")])]
    home.onClick(CODE)
    threads.run()
    assert home._vm.current is page and xbmcgui.notifications == []
    assert home._vm.is_favorite("s2")  # read again all the same


@pytest.mark.parametrize("use_password", [False, True])
def test_leaving_the_dialog_just_as_tunein_links_the_device(
        home, client, threads, sign_in_dialog, use_password):
    section(home, "account")
    threads.run()
    client.replies["account"] = Account("someone")
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s2")])]
    sign_in_dialog["use_password"] = use_password
    home.onClick(CODE)
    threads.run()
    assert home.getControl(861).label == "[B]Signed in as someone[/B]"
    assert home._vm.is_favorite("s2") and xbmcgui.dialogs == []


@pytest.mark.parametrize("by_code", [True, False])
def test_the_account_is_never_logged(home, client, threads, sign_in_dialog, by_code):
    who = Account("me@example.com", "Example Listener")
    client.replies.update(account=who, join=who)
    sign_in_dialog["account"] = who
    xbmcgui.answers["input"].extend(["me@example.com", "hunter2"])
    home.onClick(CODE if by_code else PASSWORD)
    threads.run()
    assert xbmcgui.notifications[-1][1] == "Signed in as Example Listener"
    log = repr(xbmc.logs)
    assert "Signed in" in log
    assert "me@example.com" not in log and "Example Listener" not in log


@pytest.mark.parametrize("through_dialog", [True, False])
def test_a_wrong_password(home, client, threads, sign_in_dialog, through_dialog):
    client.replies["join"] = TuneInError("Authentication failure", "403")
    sign_in_dialog["use_password"] = True
    xbmcgui.answers["input"].extend(["someone", "hunter2"])
    section(home, "account")
    threads.run()
    home.onClick(CODE if through_dialog else PASSWORD)
    threads.run()
    assert ("join", "someone", "hunter2") in client.calls
    assert xbmcgui.notifications[-1][1] == "Authentication failure"
    assert xbmcgui.dialogs[-1][2]["option"] == xbmcgui.ALPHANUM_HIDE_INPUT
    assert home.getProperty("signed_in") == ""
    assert "hunter2" not in repr((xbmc.logs, xbmcgui.notifications, home._properties))


@pytest.mark.parametrize("unlinked", [True, False])
def test_signing_out(home, client, threads, monkeypatch, unlinked):
    """If TuneIn keeps the link, the interface goes on as a new device."""
    fresh = Client()
    home._vm._new_device = lambda: fresh
    client.replies.update(account=Account("someone"), sign_out=unlinked)
    section(home, "account")
    threads.run()
    assert home.getControl(861).label == "[B]Signed in as someone[/B]"
    assert home.getFocusId() == SIGN_OUT
    xbmcgui.answers["yesno"].extend([True, True])
    client.replies["account"] = None if unlinked else Account("someone")
    home.onClick(SIGN_OUT)
    threads.run()
    assert home._vm.client is (client if unlinked else fresh)
    assert home.getControl(861).label == "[B]Not signed in[/B]"
    assert xbmcgui.notifications[-1][1] == "Signed out"
    assert ("lost" in xbmcgui.dialogs[-1][1][1]) is not unlinked


@pytest.mark.parametrize("change", ["code", "password", "sign out"])
def test_the_folder_listing_forgets_who_was_signed_in(
        home, client, threads, sign_in_dialog, change):
    xbmcgui.windows[10000][context.ACCOUNT] = "whoever it was"
    who = Account("someone")
    client.replies.update(account=who, join=who)
    sign_in_dialog["account"] = who
    xbmcgui.answers["input"].extend(["someone", "hunter2"])
    xbmcgui.answers["yesno"].append(True)
    home.onClick({"code": CODE, "password": PASSWORD, "sign out": SIGN_OUT}[change])
    threads.run()
    assert context.ACCOUNT not in xbmcgui.windows[10000]


def test_not_signing_out_after_all(home, client, threads):
    client.replies["account"] = Account("someone")
    section(home, "account")
    threads.run()
    xbmcgui.answers["yesno"].append(False)
    home.onClick(SIGN_OUT)
    threads.run()
    assert ("sign_out",) not in client.calls and home.getProperty("signed_in") == "1"


def test_a_new_device_id_replaces_the_old_one(tmp_path, monkeypatch):
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    old = context.get_client()
    assert account_ui.new_device()._params["serial"] != old._params["serial"]


# Only one window


def test_open_window(threads, tmp_path, monkeypatch):
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    opened = []
    monkeypatch.setattr(window.TuneInWindow, "doModal", lambda self: opened.append(self.files))
    xbmcgui.reset()
    window.open_window()
    assert opened == [("script-tunein-main.xml", "/addons/plugin.audio.tuneinradio",
                       "Default", "1080i")]
    assert "tunein.window" not in xbmcgui.windows[10000]  # it has closed


def test_opening_twice_does_not_stack(ui, monkeypatch):
    assert xbmcgui.windows[10000]["tunein.window"] == "13000"
    opened = []
    monkeypatch.setattr(window.TuneInWindow, "doModal", lambda self: opened.append(self))
    window.open_window()  # it is on screen
    assert opened == [] and xbmc.builtins == []
    active = "Window.IsActive(13000)"
    xbmc.hidden.add(active)  # another window is in front of it
    monkeypatch.setattr(xbmc, "executebuiltin",
                        lambda name: (xbmc.builtins.append(name), xbmc.hidden.clear()))
    window.open_window()
    assert opened == [] and xbmc.builtins == ["ActivateWindow(13000)"]


def test_a_window_that_is_gone_does_not_keep_a_new_one_away(ui, monkeypatch):
    xbmc.hidden.add("Window.IsActive(13000)")
    opened = []
    monkeypatch.setattr(window.TuneInWindow, "doModal", lambda self: opened.append(self))
    window.open_window()
    assert len(opened) == 1


def test_open_window_without_storage(monkeypatch):
    xbmcgui.reset()

    def fail():
        raise OSError("Read-only file system")

    monkeypatch.setattr(context, "get_store", fail)
    monkeypatch.setattr(context, "get_client", lambda: None)
    window.open_window()
    assert xbmcgui.notifications[-1][1] == "Could not read or save addon data."


def test_any_other_failure_to_open_is_a_notification(monkeypatch):
    secret = "abcdef"

    def fail(self):
        raise RuntimeError(secret)

    xbmc.reset()
    xbmcgui.reset()
    monkeypatch.setattr(context, "get_store", lambda: None)
    monkeypatch.setattr(context, "get_client", lambda: None)
    monkeypatch.setattr(window.TuneInWindow, "doModal", fail)
    window.open_window()
    assert xbmcgui.notifications[-1][1] == "Something went wrong. See the Kodi log."
    assert "abcdef" not in repr(xbmc.logs) and "tunein.window" not in xbmcgui.windows[10000]


def test_release_lets_go_of_the_player(ui):
    # Kodi warns in its log about a script that ends with its player still referenced
    watcher = ui._player
    assert watcher.changed is not None
    ui.release()
    assert ui._player is None and watcher.changed is None
    watcher.onAVStarted()  # something starts after the window has closed
    ui.release()  # and a second call is harmless


def test_open_window_releases_the_player(threads, tmp_path, monkeypatch):
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    released = []
    monkeypatch.setattr(window.TuneInWindow, "release", lambda self: released.append(1))
    monkeypatch.setattr(window.TuneInWindow, "doModal", lambda self: 1 / 0)
    xbmcgui.reset()
    window.open_window()
    assert released == [1]  # also when the window ends with an error
