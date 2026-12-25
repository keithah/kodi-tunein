"""The full-screen TuneIn interface: puts the view model's pages into Kodi's controls.

Nothing here waits for the network on Kodi's own thread. Work runs in threads, and what
it brings back is used only if nothing newer of its kind was started meanwhile.
"""
import threading
import traceback
import zlib

import xbmc
import xbmcgui

from tunein.errors import TuneInError
from tunein.models import Item

from . import account_ui, context, player, router
from .viewmodel import NAV, Page, ViewModel

XML = "script-tunein-main.xml"
SIDEBAR, TITLE, GRID, TILES, MESSAGE = 100, 200, 400, 410, 700
ROWS = [301, 302, 303, 304, 305, 306, 321, 322, 323, 324, 325, 326]
HEADING = 10  # a row's heading is this many ids further on
FAVORITE, STOP, PLAY_PAUSE = 604, 605, 606
BACK_ACTIONS = (10, 92)  # ACTION_PREVIOUS_MENU, ACTION_NAV_BACK
CONTEXT_ACTION = 117
NAV_STRINGS = {"home": 30001, "search": 30011, "favorites": 30002, "recents": 30003,
               "local": 30004, "music": 30005, "sports": 30006, "talk": 30007,
               "podcasts": 30008, "location": 30009, "language": 30010, "account": 30109}
OTHER_STRINGS = {"more": 30034, "empty": 30035, "storage_error": 30041,
                 "favorites_only": 30038}
# For cards without a picture; the title is written on them in white.
TINTS = ["FF1B6A86", "FF6A3FA0", "FFA83B45", "FF2A7355", "FF9A5B1E", "FF3D5AA8",
         "FF8E3B73", "FF4F6A2C"]


def _card(item: Item) -> xbmcgui.ListItem:
    listitem = xbmcgui.ListItem(item.title, item.subtitle, offscreen=True)
    if item.image:
        listitem.setArt({"thumb": item.image})
    tint = TINTS[zlib.crc32(item.title.encode("utf-8")) % len(TINTS)]
    for name, value in (("tint", tint), ("guide_id", item.guide_id),
                        ("favorite", "1" if item.is_favorite else ""),
                        ("premium", "1" if item.premium else "")):
        listitem.setProperty(name, value)
    return listitem


class TuneInWindow(xbmcgui.WindowXML):
    """Call start(viewmodel) before doModal()."""

    def start(self, viewmodel: ViewModel) -> None:
        self._vm = viewmodel
        self._lock = threading.RLock()  # over everything below, and the view model's history
        self._latest = {}  # kind of work -> number of the newest job
        self._busy = set()  # kinds of work under way
        self._cards = {}  # list control id -> the Items in it
        self._focused = 0  # the list last focused
        self._closed = False

    # Called by Kodi

    def onInit(self) -> None:
        self._fill_sidebar()
        page = self._vm.current
        if page:  # back from another window, such as the visualisation
            self._remember_focus(page)
            self._render(page)
            self._focus(page)
        else:
            self._open(lambda: self._vm.load_nav("home"), "home")
            self._set_focus(SIDEBAR, 0)

    def onFocus(self, control_id: int) -> None:
        if control_id in self._cards:
            self._focused = control_id

    def onClick(self, control_id: int) -> None:
        if control_id == SIDEBAR:
            self._open_section(NAV[self.getControl(SIDEBAR).getSelectedPosition()])
        elif control_id == STOP:
            xbmc.executebuiltin("PlayerControl(Stop)")
            self._focus(self._vm.current)  # the bar is about to go, with the focus in it
        elif control_id == PLAY_PAUSE:
            xbmc.executebuiltin("PlayerControl(Play)")
        elif control_id == FAVORITE:
            self._toggle_favorite(self._playing_item)
        else:
            item = self._selected(control_id)
            if item is None:
                return
            if self._vm.plays(item):
                self._start("play", lambda wanted: player.resolve_and_play(item.guide_id, wanted))
                return
            page = self._vm.current
            self._focused = control_id
            self._remember_focus(page)
            self._open(lambda: self._vm.load_item(item), page.nav)

    def onAction(self, action) -> None:
        if action.getId() in BACK_ACTIONS:
            self._back()
        elif action.getId() == CONTEXT_ACTION:
            item = self._selected(self.getFocusId())
            if item:
                self._toggle_favorite(lambda: item)

    def _remember_focus(self, page: Page) -> None:
        if self._focused in self._cards:
            page.focus = (self._focused, self.getControl(self._focused).getSelectedPosition())

    # What they lead to

    def _open_section(self, key: str) -> None:
        if key == "search":
            query = router.ask_query()
            if query:
                self._open(lambda: self._vm.search_page(query), key)
        else:
            self._open(lambda: self._vm.load_nav(key), key)

    def _open(self, load, section: str) -> None:
        """Show the page load() gives, once it is here."""
        self.setProperty("section", section)

        def loaded(page) -> None:
            if page is None:  # it led nowhere
                self._show_section()
                return
            self._show(page)
            if page.nav == "account" and not page.error:
                self._start("account", lambda wanted: self._change_account(page),
                            lambda fresh: self._vm.current is page and self._show(fresh))

        self._start("page", lambda wanted: load(), loaded)

    def _change_account(self, page: Page) -> Page:
        """The sign-in or sign-out dialogs. Returns the account page as it is afterwards."""
        (account_ui.signout if page.account else account_ui.signin)()
        self._vm.client = context.get_client()  # signing out can change the device id
        return self._vm.load_nav("account")

    def _back(self) -> None:
        with self._lock:
            if "page" in self._busy and self._vm.current:
                self._finish("page")  # stay here instead of going on
                self._latest["page"] += 1
                self._show_section()
                return
            page = self._vm.back()
            if page is None:
                self._closed = True
                self.close()
                return
            self._render(page)
        self._focus(page)

    def _toggle_favorite(self, get_item) -> None:
        def work(wanted):
            item = get_item()
            return item, self._vm.toggle_favorite(item)

        def done(result) -> None:
            item, favorite = result
            for control_id, items in self._cards.items():
                for position, other in enumerate(items):
                    if other.guide_id == item.guide_id:
                        self.getControl(control_id).getListItem(position).setProperty(
                            "favorite", "1" if favorite else "")
            context.notify(context.string(30036 if favorite else 30037))

        self._start("favorite", work, done)

    def _playing_item(self) -> Item:
        guide_id = xbmcgui.Window(player.HOME_WINDOW).getProperty("tunein.guide_id")
        if not guide_id:  # something else is playing
            raise TuneInError(context.string(30038))
        return self._vm.client.describe(guide_id).item

    # Background work

    def _start(self, kind: str, work, done=None) -> None:
        """Run work(wanted) in a thread, then done(its result), if it is still wanted."""
        with self._lock:
            number = self._latest[kind] = self._latest.get(kind, 0) + 1
            self._busy.add(kind)
            self.setProperty("busy", "1")

        def wanted() -> bool:
            return not self._closed and self._latest[kind] == number

        def run() -> None:
            result, message = None, ""
            try:
                result = work(wanted)
            except TuneInError as error:
                message = error.message
            except OSError as error:
                context.log("Storage error: %s" % error, xbmc.LOGERROR)
                message = context.string(30041)
            except Exception as error:  # a thread's traceback would go unseen
                # Where it happened, not what it said: a message can quote a URL or input.
                context.log("%s\n%s" % (type(error).__name__, "".join(
                    traceback.format_tb(error.__traceback__))), xbmc.LOGERROR)
                message = context.string(30042)
            with self._lock:
                if not wanted():
                    return
                page = self._vm.current
                self._finish(kind)
                if message:
                    context.notify(message)
                    self._show_section()
                elif done:
                    done(result)
                shown = self._vm.current
            if shown is not page:
                self._focus(shown)

        threading.Thread(target=run, name="tunein-" + kind, daemon=True).start()

    def _finish(self, kind: str) -> None:
        self._busy.discard(kind)
        if not self._busy:
            self.clearProperty("busy")

    # Drawing

    def _show(self, page: Page) -> None:
        self._vm.show(page)
        self._render(page)
        if page.error:
            context.notify(page.error)

    def _show_section(self) -> None:
        self.setProperty("section", self._vm.current.nav if self._vm.current else "")

    def _fill_sidebar(self) -> None:
        entries = []
        for key in NAV:
            entry = xbmcgui.ListItem(context.string(NAV_STRINGS[key]), offscreen=True)
            entry.setProperty("key", key)
            entry.setProperty("icon", "icon-%s.png" % key)
            entry.setProperty("divider", "1" if key == "account" else "")
            entries.append(entry)
        sidebar = self.getControl(SIDEBAR)
        sidebar.reset()
        sidebar.addItems(entries)

    def _render(self, page: Page) -> None:
        message = page.message
        if page.layout == "account" and not page.error:
            message = (account_ui.signed_in_text(page.account) if page.account
                       else context.string(30014))
        shelves = [] if message else page.shelves
        if message:
            layout = "message"
        elif page.layout == "grid":
            layout = "grid" if any(i.image for i in page.shelves[0].items) else "tiles"
        else:
            layout = "shelves"
        if len(page.shelves) > len(ROWS):
            context.log("%s: showing %d of %d shelves" % (page.title, len(ROWS),
                                                          len(page.shelves)))
        self._cards = {}
        for control_id, name in ((GRID, "grid"), (TILES, "tiles")):
            self._fill(control_id, shelves[0].items if layout == name else [])
        for number, row in enumerate(ROWS):
            shelf = (shelves[number] if layout == "shelves" and number < len(shelves)
                     else None)
            self.getControl(row + HEADING).setLabel("[B]%s[/B]" % shelf.title if shelf else "")
            self._fill(row, shelf.items if shelf else [])
        self.getControl(TITLE).setLabel("[B]%s[/B]" % page.title)
        self.getControl(MESSAGE).setLabel(message)
        self.setProperty("layout", layout)
        self._show_section()
        # So that going left finds the open section.
        self.getControl(SIDEBAR).selectItem(NAV.index(page.nav))

    def _fill(self, control_id: int, items: list) -> None:
        control = self.getControl(control_id)
        control.reset()
        if items:
            control.addItems([_card(item) for item in items])
            self._cards[control_id] = items

    def _focus(self, page: Page) -> None:
        """Focus the card the user left from, or the first. Call without the lock."""
        first = {"grid": GRID, "tiles": TILES, "shelves": ROWS[0]}.get(self.getProperty("layout"), SIDEBAR)
        control_id, position = page.focus or (first, 0)
        self._set_focus(control_id, position, lambda: self._vm.current is page)

    def _set_focus(self, control_id: int, position: int, wanted=lambda: True) -> None:
        # Kodi refuses to focus a list until it has drawn it.
        for _ in range(20):
            if self._closed or not wanted():
                return
            if xbmc.getCondVisibility("Control.IsVisible(%d)" % control_id):
                if control_id != SIDEBAR:
                    self.getControl(control_id).selectItem(position)
                self.setFocusId(control_id)
                return
            xbmc.sleep(50)

    def _selected(self, control_id: int):
        with self._lock:
            items = self._cards.get(control_id, [])
            position = self.getControl(control_id).getSelectedPosition() if items else -1
            return items[position] if 0 <= position < len(items) else None


def open_window() -> None:
    try:
        text = {key: context.string(number)
                for key, number in dict(NAV_STRINGS, **OTHER_STRINGS).items()}
        viewmodel = ViewModel(context.get_client(), context.get_store(), text,
                              lambda message: context.log(message, xbmc.LOGWARNING))
    except OSError as error:
        context.log("Storage error: %s" % error, xbmc.LOGERROR)
        context.notify(context.string(30041))
        return
    window = TuneInWindow(XML, context.addon().getAddonInfo("path"), "Default", "1080i")
    window.start(viewmodel)
    window.doModal()
