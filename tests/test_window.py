"""The interface's window, with stand-ins for its controls. Threads run when told to."""
import pytest
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from kodiui import context, player, window
from kodiui.viewmodel import NAV, ViewModel
from tunein.errors import NetworkError
from tunein.models import Item, Shelf
from tunein.store import Store

from test_router import STREAM, Server, ok
from test_viewmodel import Client, category, station

BACK, MENU = 92, 117
SIDEBAR, TITLE, GRID, TILES, MESSAGE = 100, 200, 400, 410, 700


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
    for favorite, call, message in (("1", "add_favorite", "Added to favourites"),
                                    ("", "remove_favorite", "Removed from favourites")):
        home.onAction(xbmcgui.Action(MENU))
        threads.run()
        assert client.calls[-1] == (call, "s1")
        assert home.getControl(301).items[0].getProperty("favorite") == favorite
        assert xbmcgui.notifications[-1][1] == message


def test_menu_button_elsewhere_does_nothing(home, threads):
    home.setFocusId(SIDEBAR)
    home.onAction(xbmcgui.Action(MENU))
    assert threads.jobs == []


def test_bar_buttons(home):
    home.onClick(606)
    home.onClick(605)
    assert xbmc.builtins == ["PlayerControl(Play)", "PlayerControl(Stop)"]
    assert home.getFocusId() == 301  # not left in the bar, which is going away


def test_search_asks_then_shows_results(home, client, threads):
    xbmcgui.answers["input"].append("kexp")
    section(home, "search")
    threads.run()
    assert client.calls[-1] == ("search", "kexp")
    assert home.getControl(TITLE).label == "[B]Search: kexp[/B]"


def test_cancelled_search_stays_here(home, threads):
    xbmcgui.answers["input"].append("")
    section(home, "search")
    assert threads.jobs == [] and home.getProperty("section") == "home"


def test_account_shows_the_state_and_offers_sign_in(home, threads, monkeypatch):
    monkeypatch.setattr(context, "fetch_json", Server())
    xbmcgui.answers["select"].append(-1)  # backs out of the sign-in choices
    section(home, "account")
    threads.run()
    assert home.getControl(MESSAGE).label == "Not signed in"
    threads.run()
    assert xbmcgui.dialogs[-1][0] == "select" and home.getProperty("busy") == ""
    home.onAction(xbmcgui.Action(BACK))
    assert home.getControl(TITLE).label == "[B]Home[/B]"


def test_open_window(threads, tmp_path, monkeypatch):
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    opened = []
    monkeypatch.setattr(window.TuneInWindow, "doModal", lambda self: opened.append(self.files))
    window.open_window()
    assert opened == [("script-tunein-main.xml", "/addons/plugin.audio.tuneinradio",
                       "Default", "1080i")]


def test_open_window_without_storage(monkeypatch):
    xbmcgui.reset()

    def fail():
        raise OSError("Read-only file system")

    monkeypatch.setattr(context, "get_store", fail)
    monkeypatch.setattr(context, "get_client", lambda: None)
    window.open_window()
    assert xbmcgui.notifications[-1][1] == "Could not read or save addon data."
