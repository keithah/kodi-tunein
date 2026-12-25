"""Navigation of the TuneIn interface: no Kodi, no network."""
import subprocess
import sys
from pathlib import Path

import pytest

from kodiui.viewmodel import NAV, ViewModel
from tunein.errors import NetworkError, TuneInError
from tunein.models import Account, Item, Profile, Shelf

LIB = Path(__file__).resolve().parents[1] / "plugin.audio.tuneinradio" / "resources" / "lib"


def station(guide_id="s1", **extra):
    return Item(guide_id, "Station " + guide_id, "station", playable=True, **extra)


def category(title="Country", url="https://opml.radiotime.com/Browse.ashx?id=c1", guide_id="c1"):
    return Item(guide_id, title, "category", browse_url=url)


NOTHING = Item("", "No Favorites available", "text")


class Client:
    def __init__(self):
        self.calls = []
        self.replies = {"home": [Shelf("Trending", [station()])],
                        "favorites": [Shelf("", [NOTHING])],
                        "browse": [Shelf("", [station()])],
                        "search": [Shelf("Stations", [station()])],
                        "account": None,
                        "profile": Profile(Item("p1", "A Show", "show"),
                                           shelves=[Shelf("Episodes", [station("t1")]),
                                                    Shelf("Related", [station("s2")])])}

    def _reply(self, name, *args, **kwargs):
        self.calls.append((name,) + args + tuple(sorted(kwargs.items())))
        reply = self.replies.get(name)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def __getattr__(self, name):
        return lambda *args, **kwargs: self._reply(name, *args, **kwargs)


class Store:
    def __init__(self):
        self.items, self.queries = [], []

    def recents(self):
        if isinstance(self.items, Exception):
            raise self.items
        return self.items

    def add_search(self, query):
        self.queries.append(query)


@pytest.fixture
def client():
    return Client()


@pytest.fixture
def store():
    return Store()


@pytest.fixture
def vm(client, store):
    return ViewModel(client, store)


def titles(page):
    return [shelf.title for shelf in page.shelves]


def test_imports_nothing_from_kodi():
    code = ("import sys; sys.path.insert(0, %r); import kodiui.viewmodel; "
            "sys.exit(any(m.startswith('xbmc') for m in sys.modules))" % str(LIB))
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_home_puts_favourites_and_recents_first(vm, client, store):
    client.replies["favorites"] = [Shelf("Shows (1)", [Item("p9", "Show", "show")]),
                                   Shelf("Stations (1)", [station("s9")])]
    store.items = [station("s8")]
    page = vm.open_nav("home")
    assert titles(page) == ["Favourites", "Recents", "Trending"]
    assert [i.guide_id for i in page.shelves[0].items] == ["p9", "s9"]
    assert (page.title, page.nav, page.layout) == ("Home", "home", "shelves")


def test_home_marks_favourites_wherever_they_appear(vm, client, store):
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s1", is_favorite=True)])]
    store.items = [station("s1"), station("s2")]
    page = vm.open_nav("home")
    assert [[i.is_favorite for i in s.items] for s in page.shelves] == [
        [True], [True, False], [True]]


def test_home_leaves_out_empty_favourites_and_recents(vm, client):
    client.replies["home"].append(Shelf("More", [station()]))
    assert titles(vm.open_nav("home")) == ["Trending", "More"]


def test_home_works_without_favourites_or_recents(client, store):
    logged = []
    client.replies["favorites"] = NetworkError("Could not connect. Check your network.")
    store.items = OSError("unreadable")
    page = ViewModel(client, store, log=logged.append).open_nav("home")
    assert titles(page) == ["Trending"] and not page.error
    assert len(logged) == 2


@pytest.mark.parametrize("key, call", [
    ("local", ("category", "local")), ("music", ("category", "music")),
    ("sports", ("category", "sports")), ("talk", ("category", "talk")),
    ("podcasts", ("category", "podcast")), ("location", ("guide_id", "r0")),
    ("language", ("category", "lang"))])
def test_sections_browse_what_tunein_calls_them(vm, client, key, call):
    page = vm.open_nav(key)
    assert client.calls == [("browse", call)] and page.nav == key


def test_every_section_opens(vm):
    for key in NAV:
        assert vm.open_nav(key).title


def test_layout_follows_the_number_of_shelves(vm, client):
    assert vm.open_nav("music").layout == "grid"
    client.replies["browse"] = [Shelf("FM", [station()]), Shelf("AM", [station()]),
                                Shelf("Empty", [])]
    page = vm.open_nav("local")
    assert page.layout == "shelves" and titles(page) == ["FM", "AM"]


def test_an_untitled_shelf_among_others_gets_the_page_title(vm, client):
    client.replies["browse"] = [Shelf("", [category()]), Shelf("Events", [station()])]
    assert titles(vm.open_nav("sports")) == ["Sports", "Events"]


def test_text_items_are_left_out_unless_they_are_all_there_is(vm, client):
    client.replies["browse"] = [Shelf("", [Item("", "TOMORROW:", "text"), station()])]
    assert [i.kind for i in vm.open_nav("music").shelves[0].items] == ["station"]
    page = vm.open_nav("favorites")
    assert [i.title for i in page.shelves[0].items] == ["No Favorites available"]
    assert page.message == "No Favorites available"


def test_an_empty_page_has_a_message(vm, client):
    client.replies["browse"] = []
    page = vm.open_nav("music")
    assert page.shelves == [] and page.message == "Nothing here"


def test_recents(vm, store):
    store.items = [station("s8")]
    page = vm.open_nav("recents")
    assert page.layout == "grid" and page.shelves[0].items == store.items
    store.items = OSError("unreadable")
    assert vm.open_nav("recents").message == "Could not read or save addon data."


def test_a_shelf_with_more_ends_in_a_link_to_it(vm, client):
    client.replies["browse"] = [Shelf("Episodes", [station()], more_url="https://api.tunein.com/x")]
    last = vm.open_nav("music").shelves[0].items[-1]
    assert (last.title, last.kind) == ("More: Episodes", "category")
    assert vm.open_item(last).title == "More: Episodes"
    assert client.calls[-1] == ("browse", ("url", "https://api.tunein.com/x"))


def test_playable_items_are_played_not_opened(vm):
    home = vm.open_nav("home")
    assert vm.open_item(station()) is None
    assert vm.open_item(Item("t1", "Episode", "episode", playable=True)) is None
    assert vm.current is home


def test_category_opens_by_url_or_id(vm, client):
    vm.open_nav("music")
    page = vm.open_item(category())
    assert (page.title, page.nav) == ("Country", "music")
    assert client.calls[-1] == ("browse", ("url", category().browse_url))
    vm.open_item(category(url=""))
    assert client.calls[-1] == ("browse", ("guide_id", "c1"))


@pytest.mark.parametrize("item", [
    Item("p1", "A Show", "show", playable=True),
    Item("p1", "A Show", "show", browse_url="https://opml.radiotime.com/Browse.ashx?id=p1"),
    Item("s5", "Off air", "station")])
def test_shows_and_unplayable_stations_open_their_profile(vm, client, item):
    vm.open_nav("home")
    page = vm.open_item(item)
    assert client.calls[-1] == ("profile", item.guide_id)
    assert titles(page) == ["Episodes", "Related"] and page.profile.item.title == "A Show"


def test_text_and_dead_ends_go_nowhere(vm):
    home = vm.open_nav("home")
    assert vm.open_item(NOTHING) is home
    assert vm.open_item(category(url="", guide_id="")) is home
    assert vm.back() is None


def test_back_walks_the_history_then_closes(vm):
    home = vm.open_nav("home")
    music = vm.open_nav("music")
    vm.open_item(category())
    assert vm.back() is music and vm.current is music
    assert vm.back() is home
    assert vm.back() is None and vm.current is home


def test_home_is_always_the_last_step(vm):
    vm.open_nav("home")
    vm.open_nav("music")
    vm.open_nav("home")
    assert vm.back() is None


def test_reopening_a_section_replaces_it(vm):
    home = vm.open_nav("home")
    vm.open_nav("music")
    vm.open_nav("music")
    assert vm.back() is home


def test_a_page_named_like_the_last_one_is_still_a_step(vm):
    vm.open_nav("music")
    more = vm.open_item(category("More: Episodes"))
    vm.open_item(category("More: Episodes"))
    assert vm.back() is more


def test_loading_a_page_does_not_show_it(vm):
    home = vm.open_nav("home")
    page = vm.load_nav("music")
    assert vm.current is home
    vm.show(page)
    assert vm.current is page


def test_an_error_is_a_page_with_its_message(vm, client):
    vm.open_nav("home")
    client.replies["browse"] = TuneInError("TuneIn returned an error")
    page = vm.open_nav("music")
    [shelf] = page.shelves
    assert [(i.kind, i.title) for i in shelf.items] == [("text", "TuneIn returned an error")]
    assert page.error == page.message == "TuneIn returned an error"
    client.replies["profile"] = NetworkError("Could not connect. Check your network.")
    assert vm.open_item(Item("p1", "A Show", "show")).title == "A Show"
    assert vm.current.error == "Could not connect. Check your network."


def test_toggle_favourite(vm, client):
    client.replies["home"] = [Shelf("A", [station()]), Shelf("B", [station(), station("s2")])]
    page = vm.open_nav("home")
    item = page.shelves[0].items[0]
    assert vm.toggle_favorite(item) is True and item.is_favorite
    assert client.calls[-1] == ("add_favorite", "s1")
    # The same station elsewhere changes with it.
    assert [i.is_favorite for i in page.shelves[1].items] == [True, False]
    assert vm.toggle_favorite(item) is False and not item.is_favorite
    assert client.calls[-1] == ("remove_favorite", "s1")


def test_a_failed_favourite_changes_nothing(vm, client):
    item = station()
    client.replies["add_favorite"] = NetworkError("Could not connect. Check your network.")
    with pytest.raises(NetworkError):
        vm.toggle_favorite(item)
    assert not item.is_favorite


def test_only_stations_and_shows_can_be_favourites(vm, client):
    with pytest.raises(TuneInError, match="Only stations and shows"):
        vm.toggle_favorite(Item("t1", "Episode", "episode", playable=True))
    assert client.calls == []


def test_search_saves_the_query(vm, client, store):
    page = vm.search("kexp")
    assert client.calls == [("search", "kexp")] and store.queries == ["kexp"]
    assert (page.nav, page.title, page.layout) == ("search", "Search: kexp", "grid")


def test_account_page_says_who_is_signed_in(vm, client):
    page = vm.open_nav("account")
    assert (page.layout, page.account) == ("account", None)
    client.replies["account"] = Account("someone")
    assert vm.open_nav("account").account == Account("someone")


def test_titles_can_be_translated(client, store):
    vm = ViewModel(client, store, text={"music": "Musique"})
    assert vm.open_nav("music").title == "Musique" and vm.open_nav("home").title == "Home"
