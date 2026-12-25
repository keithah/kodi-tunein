"""What the TuneIn interface shows, and how you move around it. Knows nothing of Kodi.

load_nav, load_item, load_profile and search_page fetch a page without showing it, so
that a slow one can be dropped; show() adds it to the history. open_nav, open_item,
open_profile and search do both.

Requests run in the window's threads. `lock` guards what they share: the history, the
pages in it and the favourites.
"""
import threading
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from tunein.errors import NetworkError, TuneInError
from tunein.models import Account, Item, Profile, Shelf, guide_ids

NAV = ["home", "search", "favorites", "recents", "local", "music", "sports", "talk",
       "podcasts", "location", "language", "account"]
MAX_SHELVES = 12  # as many as the window has rows for
# The same links as TuneIn's own root menu.
BROWSE = {"local": {"category": "local"}, "music": {"category": "music"},
          "sports": {"category": "sports"}, "talk": {"category": "talk"},
          "podcasts": {"category": "podcast"}, "location": {"guide_id": "r0"},
          "language": {"category": "lang"}}
TEXT = {
    "home": "Home", "search": "Search", "favorites": "Favourites", "recents": "Recents",
    "local": "Local Radio", "music": "Music", "sports": "Sports", "talk": "News & Talk",
    "podcasts": "Podcasts", "location": "By Location", "language": "By Language",
    "account": "Account", "more": "More", "empty": "Nothing here",
    "storage_error": "Could not read or save addon data.",
    "favorites_only": "Only stations and shows can be favourites",
    "new_search": "New search", "schedule": "Schedule",
}


@dataclass
class ShelfItem(Item):
    """A card that opens a shelf we already have."""
    shelf: Optional[Shelf] = None


@dataclass(eq=False)
class Page:
    title: str
    shelves: List[Shelf]
    layout: str  # "shelves", "grid", "list", "profile" or "account"
    nav: str = ""  # the sidebar entry it belongs to
    message: str = ""  # what to say when there is nothing to pick
    error: str = ""  # set when the page could not be loaded
    entries: List[Item] = field(default_factory=list)  # a list: searches, or a show's episodes
    entries_title: str = ""
    account: Optional[Account] = None
    # Of a profile page:
    profile: Optional[Profile] = None
    meta: str = ""  # place, genre and what is on
    play: Optional[Item] = None  # what its Play button plays
    schedule: List[Item] = field(default_factory=list)
    schedule_title: str = ""
    schedule_open: bool = False
    # For the window:
    section: bool = False  # opened from the sidebar
    focus: tuple = ()  # where the user was

    @property
    def listed(self) -> tuple:
        """(title, items) of the list to show: the schedule while that is open."""
        return ((self.schedule_title, self.schedule) if self.schedule_open
                else (self.entries_title, self.entries))

    def items(self) -> List[Item]:
        """Everything on the page that can be a favourite."""
        items = [item for shelf in self.shelves for item in shelf.items]
        items += self.entries + self.schedule
        return items + [self.profile.item] if self.profile else items


class ViewModel:
    def __init__(self, client, store, text: Optional[dict] = None,
                 log: Callable[[str], None] = lambda message: None,
                 new_device: Optional[Callable] = None):
        """new_device() forgets this device's id and returns a client with a new one."""
        self.client = client
        self.lock = threading.RLock()
        self._store = store
        self._text = dict(TEXT, **(text or {}))
        self._log = log
        self._new_device = new_device
        self._history: List[Page] = []
        self._favorites = None  # the ids of all favourites, once TuneIn has told us
        self._asked = 0  # requests for the favourites so far
        self._oldest_valid = 0  # the first of them whose reply is not out of date
        self._accounts = 0  # changes of account so far
        self._changing = threading.Lock()  # held while a favourite is changed

    @property
    def current(self) -> Optional[Page]:
        with self.lock:
            return self._history[-1] if self._history else None

    # Moving around

    def show(self, page: Page) -> Page:
        with self.lock:
            at = self.current
            if page.section and page.nav == "home":
                self._history.clear()  # home is the root, so there is always a short way out
            elif at and at.section and page.section and at.nav == page.nav:
                self._history.pop()  # opened again: a fresh copy, not another step back
            self._history.append(page)
        return page

    def show_only(self, pages: List[Page]) -> Page:
        """Forget the history; pages are the new one."""
        with self.lock:
            self._history[:] = pages
        return pages[-1]

    def open_nav(self, key: str) -> Page:
        return self.show(self.load_nav(key))

    def open_item(self, item: Item) -> Optional[Page]:
        """The page for item, or None if it should be played instead."""
        if self.plays(item):
            return None
        page = self.load_item(item)
        return self.show(page) if page else self.current

    def open_profile(self, item: Item) -> Page:
        return self.show(self.load_profile(item))

    def search(self, query: str) -> Page:
        return self.show(self.search_page(query))

    def back(self) -> Optional[Page]:
        """The page before this one, or None if there is none: close the window."""
        with self.lock:
            if len(self._history) < 2:
                return None
            self._history.pop()
            if self.current.layout == "list":
                self.current.entries = self._searches()  # there may be a new one
            return self.current

    # Loading pages

    @staticmethod
    def plays(item: Item) -> bool:
        return item.playable and bool(item.guide_id) and item.kind in ("station", "episode")

    def load_nav(self, key: str) -> Page:
        page = self._load_section(key)
        page.section = True
        return page

    def _load_section(self, key: str) -> Page:
        title = self._text[key]
        if key == "home":
            return self._page(title, key, self._home, ask=False)
        if key == "favorites":
            return self._page(title, key, self._load_favorites, ask=False)
        if key == "recents":
            return self._page(title, key, lambda: [Shelf("", self._recents())])
        if key == "account":
            return self._guarded(title, key, lambda: Page(
                title, [], "account", key, account=self.account_state()))
        if key == "search":
            return Page(title, [], "list", key, entries=self._searches())
        return self._page(title, key, lambda: self.client.browse(**BROWSE[key]))

    def load_item(self, item: Item) -> Optional[Page]:
        """The page behind item, or None if it leads nowhere."""
        nav = self._nav()
        if isinstance(item, ShelfItem):
            return self._page(item.title, nav, lambda: [item.shelf])
        if item.kind == "search":
            return self.search_page(item.title)
        if item.kind in ("show", "station", "episode") and item.guide_id:
            return self.load_profile(item)
        if item.kind == "category" and item.browse_url:
            return self._page(item.title, nav, lambda: self.client.browse(url=item.browse_url))
        if item.kind == "category" and item.guide_id:
            return self._page(item.title, nav,
                              lambda: self.client.browse(guide_id=item.guide_id))
        return None

    def load_profile(self, item: Item) -> Page:
        """The page about a station, show or episode, even one that could be played."""
        nav = self._nav()
        return self._guarded(item.title, nav,
                             lambda: self._profile_page(item.guide_id, nav))

    def search_page(self, query: str) -> Page:
        """What TuneIn finds, or the recent searches if there is nothing to look for."""
        query = query.strip()
        if not query:
            return self.load_nav("search")
        try:
            self._store.add_search(query)
        except OSError as error:
            self._log("Could not save search history: %s" % error)
        return self._page("%s: %s" % (self._text["search"], query), "search",
                          lambda: self.client.search(query))

    def _nav(self) -> str:
        page = self.current
        return page.nav if page else ""

    def _guarded(self, title: str, nav: str, load: Callable) -> Page:
        """load() gives the page; if it fails, that is a page too."""
        try:
            return load()
        except TuneInError as error:
            message = error.message
        except OSError as error:
            self._log("Storage error: %s" % error)
            message = self._text["storage_error"]
        return Page(title, [_text_shelf(message)], "grid", nav, message=message, error=message)

    def _page(self, title: str, nav: str, load: Callable, ask: bool = True) -> Page:
        """The page for the shelves load() gives. ask: see _marked()."""
        return self._guarded(title, nav, lambda: self._shelves_page(title, nav, load(), ask))

    def _shelves_page(self, title: str, nav: str, shelves: List[Shelf], ask: bool) -> Page:
        texts = [i.title for shelf in shelves for i in shelf.items if i.kind == "text"]
        real = self._real_shelves(shelves, title)
        message = "" if real else texts[0] if texts else self._text["empty"]
        if texts and not real:
            real = [_text_shelf(message)]
        real = self._fit(real)
        return self._marked(Page(title, real, "grid" if len(real) == 1 else "shelves", nav,
                                 message=message), ask)

    def _profile_page(self, guide_id: str, nav: str) -> Page:
        profile = self.client.profile(guide_id)
        item = profile.item
        details = self._extra(lambda: self.client.describe(guide_id))
        if details:  # the other service knows the genre, and does not cut the description
            profile.genre = profile.genre or details.genre
            profile.has_schedule = profile.has_schedule or details.has_schedule
            if len(details.description) > len(profile.description):
                profile.description = details.description
        now = self._extra(lambda: self.client.now_playing(guide_id)) if (
            item.kind == "station") else None
        page = Page(item.title, [], "profile", nav, profile=profile,
                    schedule_title=self._text["schedule"])
        if profile.has_schedule:
            page.schedule = [i for i in self._extra(lambda: self.client.schedule(guide_id)) or []
                             if i.kind != "text"]
        on = now.subtitle if now else ""  # the show or track; often just the slogan
        page.meta = " \u00b7 ".join(part for part in (
            profile.location, profile.genre,
            on if on not in (profile.slogan, profile.description) else "") if part)
        shelves = [shelf for shelf in profile.shelves
                   # Not the station itself again, nor the short form of its schedule.
                   if [i.guide_id for i in shelf.items] != [item.guide_id]
                   and (shelf.title or not page.schedule)]
        shelves = self._real_shelves(shelves, item.title)
        episodes = next((s for s in shelves if any(i.kind == "episode" for i in s.items)), None)
        if episodes:
            page.entries, page.entries_title = episodes.items, episodes.title
            shelves.remove(episodes)
        page.shelves = self._fit(shelves)
        page.play = next((i for i in [item] + page.entries if self.plays(i)), None)
        return self._marked(page)

    def _extra(self, load: Callable):
        """What load() gives, or None: the page is worth showing without it."""
        try:
            return load()
        except TuneInError as error:
            self._log("Profile without some details: %s" % error)
            return None

    def _real_shelves(self, shelves: List[Shelf], title: str) -> List[Shelf]:
        """The shelves with something to pick in them, each with a title if there are more."""
        real = [shelf for shelf in map(self._shelf, shelves) if shelf.items]
        if len(real) > 1:
            for shelf in real:
                shelf.title = shelf.title or title
        return real

    def _fit(self, shelves: List[Shelf]) -> List[Shelf]:
        """If the window has too few rows, the last one holds a card for each other shelf."""
        if len(shelves) <= MAX_SHELVES:
            return shelves
        rest = [ShelfItem("", shelf.title, "category", shelf=shelf)
                for shelf in shelves[MAX_SHELVES - 1:]]
        return shelves[:MAX_SHELVES - 1] + [Shelf(self._text["more"], rest)]

    def _shelf(self, shelf: Shelf) -> Shelf:
        """Without texts and cards that lead nowhere, and with a card for the rest of it."""
        items = [item for item in shelf.items if item.kind != "text" and (
            item.guide_id or item.browse_url or isinstance(item, ShelfItem))]
        if items and shelf.more_url:
            label = ("%s: %s" % (self._text["more"], shelf.title)).rstrip(": ")
            items.append(Item("", label, "category", browse_url=shelf.more_url))
        return Shelf(shelf.title, items)

    def _home(self) -> List[Shelf]:
        shelves = self.client.home()  # first: if this fails there is no page
        mine = []
        for key, load in (
                ("favorites", lambda: [i for s in self._load_favorites() for i in s.items]),
                ("recents", self._recents)):
            try:
                items = [item for item in load() if item.kind != "text"]
            except (TuneInError, OSError) as error:
                self._log("Home without %s: %s" % (key, error))
                continue
            if items:
                mine.append(Shelf(self._text[key], items))
        return mine + shelves

    def _recents(self) -> List[Item]:
        items = self._store.recents()
        for item in items:
            item.is_favorite = False  # what was saved with it may be out of date
        return items

    def _searches(self) -> List[Item]:
        try:
            queries = self._store.searches()
        except OSError as error:
            self._log("Could not read search history: %s" % error)
            queries = []
        return [Item("", self._text["new_search"], "new_search")] + [
            Item("", query, "search") for query in queries]

    # Favourites

    @staticmethod
    def can_favorite(guide_id: str) -> bool:
        return guide_id[:1] in ("s", "p")

    def is_favorite(self, guide_id: str) -> bool:
        with self.lock:
            return guide_id in (self._favorites or ())

    def _load_favorites(self) -> List[Shelf]:
        with self.lock:
            self._asked += 1
            number = self._asked
        shelves = self.client.favorites()
        with self.lock:
            if number >= self._oldest_valid:  # nothing newer is known by now
                self._oldest_valid = number
                self._favorites = guide_ids(shelves)
        return shelves

    def _marked(self, page: Page, ask: bool = True) -> Page:
        """page with its favourites marked. If they are not known yet: ask TuneIn?"""
        if self._favorites is None and ask:
            try:
                self._load_favorites()
            except TuneInError as error:
                self._log("Favourites are not known: %s" % error)
        with self.lock:
            if self._favorites is not None:
                for item in page.items():
                    item.is_favorite = item.guide_id in self._favorites
        return page

    def toggle_favorite(self, item: Item) -> bool:
        """Add or remove a favourite. True if it is one now. Raises TuneInError."""
        if not self.can_favorite(item.guide_id):
            raise TuneInError(self._text["favorites_only"])
        with self._changing:  # so that a second press undoes the first
            while True:
                with self.lock:
                    account, known = self._accounts, self._favorites is not None
                    favorite = not self.is_favorite(item.guide_id)
                if known:
                    break
                self._load_favorites()  # what to do depends on them
            (self.client.add_favorite if favorite
             else self.client.remove_favorite)(item.guide_id)
            with self.lock:
                if account != self._accounts or self._favorites is None:
                    return favorite  # somebody else's by now
                (self._favorites.add if favorite
                 else self._favorites.discard)(item.guide_id)
                self._outdate_favorites()
                for other in [item] + [i for page in self._history for i in page.items()]:
                    if other.guide_id == item.guide_id:
                        other.is_favorite = favorite
        return favorite

    def _outdate_favorites(self) -> None:
        """Replies to requests under way do not count any more. Call with the lock."""
        self._oldest_valid = self._asked + 1

    # The account

    def account_state(self) -> Optional[Account]:
        """Who is signed in, or None. The names may be empty."""
        return self.client.account()

    def begin_code_signin(self) -> str:
        """The code to enter on TuneIn's website."""
        return self.client.claim_code()

    def poll_signin(self) -> Optional[Account]:
        """The account, once the code has been used."""
        try:
            return self.account_state()
        except NetworkError as error:  # a blip; the code is still good
            self._log(error.message)
            return None

    def refresh_account(self) -> Optional[Account]:
        """The account, if signed in after all. Otherwise only reads the favourites again."""
        account = self.poll_signin()
        if account is None:
            try:
                self._load_favorites()
            except TuneInError as error:
                self._log("Favourites were not read again: %s" % error)
        return account

    def password_signin(self, username: str, password: str) -> Account:
        """The password is passed on and not kept."""
        return self.client.join(username, password)

    def sign_out(self, may_reset: Callable[[], bool] = lambda: True) -> bool:
        """False if still signed in.

        TuneIn may keep the link. Then only a new device id helps, which loses the
        favourites kept for this device alone, so may_reset() is asked first.
        """
        if self.client.sign_out():
            return True
        if self._new_device is None or not may_reset():
            return False
        self.client = self._new_device()
        return True

    def load_after_account_change(self) -> List[Page]:
        """Home and the account page, for show_only(). What was there is another user's."""
        with self.lock:
            self._favorites = None
            self._accounts += 1
            self._outdate_favorites()
        return [self.load_nav("home"), self.load_nav("account")]


def _text_shelf(message: str) -> Shelf:
    return Shelf("", [Item("", message, "text")])
