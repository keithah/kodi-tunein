"""Navigation of the TuneIn interface: no Kodi, no network."""
import subprocess
import sys
from pathlib import Path

import pytest

from kodiui.viewmodel import MAX_SHELVES, NAV, ViewModel
from tunein.errors import NetworkError, TuneInError
from tunein.models import Account, Item, NowPlaying, Profile, Shelf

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
                        "account": None, "add_favorite": None, "remove_favorite": None,
                        "schedule": [], "now_playing": None, "sign_out": True,
                        "claim_code": "DL76PL",
                        "describe": TuneInError("TuneIn has no details for this"),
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

    def searches(self):
        return list(self.queries)

    def add_search(self, query):
        self.queries.insert(0, query)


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
    assert client.calls[0] == ("browse", call) and page.nav == key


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
    assert ("profile", item.guide_id) in client.calls
    assert page.layout == "profile" and page.profile.item.title == "A Show"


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
    assert not vm.is_favorite("s1")
    item = page.shelves[0].items[0]
    assert vm.toggle_favorite(item) is True and item.is_favorite
    assert client.calls[-1] == ("add_favorite", "s1") and vm.is_favorite("s1")
    # The same station elsewhere changes with it.
    assert [i.is_favorite for i in page.shelves[1].items] == [True, False]
    assert vm.toggle_favorite(item) is False and not item.is_favorite
    assert client.calls[-1] == ("remove_favorite", "s1")


def test_favourites_forgotten_while_one_is_added(vm, client):
    vm.toggle_favorite(station("s2"))
    client.add_favorite = lambda guide_id: setattr(vm, "_favorites", None)
    assert vm.toggle_favorite(station("s1")) is True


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
    assert client.calls[0] == ("search", "kexp") and store.queries == ["kexp"]
    assert (page.nav, page.title, page.layout) == ("search", "Search: kexp", "grid")


def test_account_page_says_who_is_signed_in(vm, client):
    page = vm.open_nav("account")
    assert (page.layout, page.account, page.message) == ("account", None, "")
    assert vm.account_state() is None
    client.replies["account"] = Account("someone")
    assert vm.open_nav("account").account == vm.account_state() == Account("someone")


def test_titles_can_be_translated(client, store):
    vm = ViewModel(client, store, text={"music": "Musique"})
    assert vm.open_nav("music").title == "Musique" and vm.open_nav("home").title == "Home"


# Favourites

def test_favourites_come_from_tunein_not_from_saved_recents(vm, client, store):
    store.items = [station("s1", is_favorite=True)]  # saved while it still was one
    page = vm.open_nav("home")
    assert [[i.is_favorite for i in s.items] for s in page.shelves] == [[False], [False]]
    vm.open_nav("recents")
    assert not vm.current.shelves[0].items[0].is_favorite
    assert vm.toggle_favorite(vm.current.shelves[0].items[0]) is True


def test_saved_recents_do_not_count_even_when_favourites_cannot_be_read(vm, client, store):
    store.items = [station("s1", is_favorite=True)]
    client.replies["favorites"] = NetworkError("Could not connect. Check your network.")
    page = vm.open_nav("home")
    assert [[i.is_favorite for i in s.items] for s in page.shelves] == [[False], [False]]


def test_every_page_marks_favourites(vm, client):
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s1")])]
    for open_page in (lambda: vm.open_nav("music"), lambda: vm.search("kexp"),
                      lambda: vm.open_nav("favorites"), lambda: vm.open_nav("home")):
        assert open_page().shelves[0].items[0].is_favorite
    assert client.calls.count(("favorites",)) == 3  # once for the first page, then the last two


def test_favourites_that_could_not_be_read_are_asked_for_again(vm, client):
    client.replies["favorites"] = NetworkError("Could not connect. Check your network.")
    assert not vm.open_nav("music").shelves[0].items[0].is_favorite
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s1")])]
    assert vm.open_nav("music").shelves[0].items[0].is_favorite


def test_toggle_goes_by_the_known_favourites_not_by_the_item(vm, client):
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s1")])]
    vm.open_nav("home")
    bare = station("s1")  # what the now-playing bar has: an id and no more
    assert vm.toggle_favorite(bare) is False
    assert client.calls[-1] == ("remove_favorite", "s1")


def during_the_next_favourites_request(client, action, shelves):
    """action() happens after TuneIn has read the favourites, before the reply is here."""
    def favorites():
        del client.favorites
        action()
        return shelves

    client.favorites = favorites


def test_an_older_reply_does_not_undo_a_toggle(vm, client):
    vm.open_nav("home")
    during_the_next_favourites_request(
        client, lambda: vm.toggle_favorite(station("s1")), [Shelf("", [NOTHING])])
    page = vm.open_nav("favorites")
    assert vm.is_favorite("s1") and page.message
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s2")])]
    vm.open_nav("favorites")  # but a newer one counts
    assert vm.is_favorite("s2") and not vm.is_favorite("s1")


def test_an_older_reply_does_not_replace_a_newer_one(vm, client):
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s2")])]
    during_the_next_favourites_request(
        client, lambda: vm.load_nav("favorites"), [Shelf("Stations (1)", [station("s1")])])
    vm.load_nav("favorites")
    assert vm.is_favorite("s2") and not vm.is_favorite("s1")


def test_a_reply_for_the_account_before_is_ignored(vm, client):
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s2")])]
    during_the_next_favourites_request(
        client, vm.load_after_account_change, [Shelf("Stations (1)", [station("s1")])])
    vm.load_nav("favorites")
    assert vm.is_favorite("s2") and not vm.is_favorite("s1")


def test_a_toggle_for_the_account_before_does_not_count_for_the_new_one(vm, client):
    vm.open_nav("home")
    client.add_favorite = lambda guide_id: vm.load_after_account_change()
    vm.toggle_favorite(station("s1"))
    assert not vm.is_favorite("s1")


def test_can_favourite_only_stations_and_shows(vm):
    assert [vm.can_favorite(i) for i in ("s1", "p1", "t1", "c1", "")] == [
        True, True, False, False, False]


# Profile pages

@pytest.fixture
def kexp(client):
    client.replies["profile"] = Profile(
        Item("s1", "KEXP", "station", subtitle="Where the music matters", playable=True),
        description="Short...", location="Seattle", slogan="Where the music matters",
        has_schedule=True, shelves=[
            Shelf("Stations", [station("s1")]),
            Shelf("", [Item("", "TOMORROW:", "text"), Item("p7", "Astral Plane", "show")]),
            Shelf("Shows", [Item("p8", "Drive Time", "show")])])
    client.replies["describe"] = Profile(Item("s1", "KEXP", "station"), genre="College Radio",
                                         description="Short but whole.")
    client.replies["now_playing"] = NowPlaying("KEXP", "Eastern Echoes")
    client.replies["schedule"] = [Item("", "TODAY:", "text"),
                                  Item("p7", "Astral Plane", "show",
                                       start="2026-12-25T03:00:00", duration=3600)]


def test_station_profile(vm, client, kexp):
    vm.open_nav("music")
    page = vm.open_profile(station("s1"))  # playable, so open_item would play it
    assert (page.layout, page.title, page.nav) == ("profile", "KEXP", "music")
    assert page.meta == "Seattle \u00b7 College Radio \u00b7 Eastern Echoes"
    assert page.profile.description == "Short but whole."
    assert page.play.guide_id == "s1"
    assert [i.title for i in page.schedule] == ["Astral Plane"]
    assert page.entries == []  # until Schedule is chosen
    # The station itself and the schedule are not repeated as shelves.
    assert titles(page) == ["Shows"]


def test_station_profile_without_the_extras(vm, client, kexp):
    client.replies["schedule"] = client.replies["describe"] = NetworkError("No")
    page = vm.open_profile(station("s1"))
    assert page.schedule == [] and page.profile.description == "Short..."
    assert not page.error
    assert titles(page) == ["KEXP", "Shows"]  # the short schedule is better than none


def test_a_station_that_only_repeats_its_slogan_says_it_once(vm, client, kexp):
    client.replies["now_playing"] = NowPlaying("KEXP", "Where the music matters")
    client.replies["profile"].description = "Where the music matters"
    client.replies["describe"].description = ""
    assert vm.open_profile(station("s1")).meta == "Seattle \u00b7 College Radio"


def test_show_profile_lists_its_episodes(vm, client):
    episodes = [station("t1"), Item("t2", "Two", "episode", playable=True)]
    episodes[0].kind = "episode"
    client.replies["profile"].shelves = [
        Shelf("", [Item("", "This show will be available later", "category")]),  # leads nowhere
        Shelf("Episodes", episodes, more_url="https://api.tunein.com/more"),
        Shelf("Related", [station("s2")])]
    page = vm.open_item(Item("p1", "A Show", "show", playable=True))
    assert page.layout == "profile" and page.entries_title == "Episodes"
    assert [i.title for i in page.entries] == ["Station t1", "Two", "More: Episodes"]
    assert all(vm.plays(i) for i in page.entries[:2])
    assert page.play is page.entries[0]  # the newest
    assert titles(page) == ["Related"]
    assert ("schedule", "p1") not in client.calls


def test_a_profile_with_nothing_to_play(vm, client):
    client.replies["profile"] = Profile(Item("s5", "Off air", "station"))
    page = vm.open_item(Item("s5", "Off air", "station"))
    assert (page.layout, page.play, page.message) == ("profile", None, "")


def test_profile_marks_favourites(vm, client, kexp):
    client.replies["favorites"] = [Shelf("Shows (1)", [Item("p8", "Drive Time", "show")])]
    page = vm.open_profile(station("s1"))
    assert page.shelves[0].items[0].is_favorite and not page.profile.item.is_favorite
    vm.toggle_favorite(page.profile.item)
    assert page.profile.item.is_favorite and vm.is_favorite("s1")


# Search

def test_an_empty_search_lists_recent_ones(vm, client, store):
    store.queries = ["jazz", "kexp"]
    page = vm.search(" ")
    assert (page.layout, page.nav) == ("list", "search")
    assert [(i.kind, i.title) for i in page.entries] == [
        ("new_search", "New search"), ("search", "jazz"), ("search", "kexp")]
    assert vm.open_nav("search").entries == page.entries
    assert client.calls == [] and store.queries == ["jazz", "kexp"]


def test_a_recent_search_runs_again(vm, client, store):
    store.queries = ["jazz", "kexp"]
    page = vm.open_item(vm.open_nav("search").entries[2])
    assert page.title == "Search: kexp" and client.calls[0] == ("search", "kexp")


def test_going_back_to_the_searches_shows_the_new_one(vm, store):
    vm.open_nav("home")
    vm.open_nav("search")
    vm.search("kexp")
    assert [i.title for i in vm.back().entries] == ["New search", "kexp"]


def test_searches_that_cannot_be_read_still_allow_a_new_one(vm, store):
    def fail():
        raise OSError("unreadable")
    store.searches = fail
    assert [i.kind for i in vm.open_nav("search").entries] == ["new_search"]


# More shelves than the window has rows

def test_shelves_that_do_not_fit_are_one_step_away(vm, client):
    client.replies["browse"] = [Shelf("Shelf %d" % n, [station("s%d" % n)])
                                for n in range(MAX_SHELVES + 3)]
    page = vm.open_nav("music")
    assert len(page.shelves) == MAX_SHELVES and titles(page)[-1] == "More"
    more = page.shelves[-1].items
    assert [i.title for i in more] == ["Shelf 11", "Shelf 12", "Shelf 13", "Shelf 14"]
    calls = len(client.calls)
    page = vm.open_item(more[1])
    assert (page.title, page.layout, page.nav) == ("Shelf 12", "grid", "music")
    assert [i.guide_id for i in page.shelves[0].items] == ["s12"]
    assert len(client.calls) == calls


def test_exactly_as_many_shelves_as_rows_need_no_more(vm, client):
    client.replies["browse"] = [Shelf("Shelf %d" % n, [station()]) for n in range(MAX_SHELVES)]
    assert titles(vm.open_nav("music"))[-1] == "Shelf 11"


# Account

def test_code_sign_in(vm, client):
    assert vm.begin_code_signin() == "DL76PL"
    assert vm.poll_signin() is None
    client.replies["account"] = NetworkError("Could not connect. Check your network.")
    assert vm.poll_signin() is None  # a blip; the code is still good
    client.replies["account"] = Account("", "")
    assert vm.poll_signin() == Account("", "")


def test_password_sign_in_failure_is_reported_and_keeps_nothing(client, store):
    logged = []
    vm = ViewModel(client, store, log=logged.append)
    client.replies["join"] = TuneInError("Authentication failure", "403")
    with pytest.raises(TuneInError, match="Authentication failure"):
        vm.password_signin("someone", "hunter2")
    assert client.calls == [("join", "someone", "hunter2")]
    kept = repr(vars(vm)) + repr(vars(store)) + repr(logged)
    assert "hunter2" not in kept.replace(repr(client.calls), "")


def test_password_sign_in(vm, client):
    client.replies["join"] = Account("someone")
    assert vm.password_signin("someone", "hunter2") == Account("someone")


def test_sign_out(vm, client):
    assert vm.sign_out() is True
    assert client.calls == [("sign_out",)]


@pytest.mark.parametrize("agreed", [True, False])
def test_sign_out_that_tunein_ignores_needs_a_new_device(client, store, agreed):
    client.replies["sign_out"] = False
    fresh, asked = Client(), []
    vm = ViewModel(client, store, new_device=lambda: fresh)
    assert vm.sign_out(lambda: asked.append(1) or agreed) is agreed
    assert asked == [1] and vm.client is (fresh if agreed else client)


def test_a_new_account_starts_over_from_home(vm, client):
    vm.open_nav("home")
    vm.open_nav("account")
    client.replies["account"] = Account("someone")
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s1")])]
    page = vm.show_only(vm.load_after_account_change())
    assert page is vm.current and page.account == Account("someone")
    assert titles(vm.back()) == ["Favourites", "Trending"] and vm.is_favorite("s1")
    assert vm.back() is None


def test_a_favourite_needs_the_list_of_them_first(vm, client):
    """Otherwise the button could not tell adding from removing."""
    client.replies["favorites"] = NetworkError("Could not connect. Check your network.")
    with pytest.raises(NetworkError):
        vm.toggle_favorite(station("s1", is_favorite=True))
    client.replies["favorites"] = [Shelf("Stations (1)", [station("s1")])]
    assert vm.toggle_favorite(station("s1")) is False


def test_the_schedule_takes_the_place_of_the_list(vm, client, kexp):
    page = vm.open_profile(station("s1"))
    assert page.listed == ("", [])
    page.schedule_open = True
    assert page.listed == ("Schedule", page.schedule)
