"""The full-screen TuneIn interface: puts the view model's pages into Kodi's controls.

Nothing here waits for the network on Kodi's own thread. Work runs in threads, and what
it brings back is used only if nothing newer of its kind was started meanwhile.
"""
import datetime
import itertools
import threading
import zlib

import xbmc
import xbmcgui

from tunein.models import Item

from . import account_ui, context, dialogs, player
from .viewmodel import NAV, Page, ViewModel

XML = "script-tunein-main.xml"
SIDEBAR, TITLE, GRID, TILES, SEARCHES, MESSAGE = 100, 200, 400, 410, 420, 700
WAITING = 1  # holds the focus until the window has something in it
ROWS = [301, 302, 303, 304, 305, 306, 321, 322, 323, 324, 325, 326]
HEADING = 10  # a row's heading is this many ids further on
BAR = PLAYING_FAVORITE, STOP, PLAY_PAUSE = 604, 605, 606
ACCOUNT_TITLE, ACCOUNT_TEXT = 861, 862
SIGN_IN_CODE, SIGN_IN_PASSWORD, SIGN_OUT = 863, 864, 865
ART, NAME, META, DESCRIPTION = 900, 901, 902, 903
PLAY, FAVORITE, SCHEDULE = 910, 911, 912
LINES, LINES_TITLE = 920, 921
PAGE_BUTTONS = (PLAY, FAVORITE, SCHEDULE, SIGN_IN_CODE, SIGN_IN_PASSWORD, SIGN_OUT)
BACK_ACTIONS = (10, 92)  # ACTION_PREVIOUS_MENU, ACTION_NAV_BACK
INFO_ACTION, CONTEXT_ACTION = 11, 117
NAV_STRINGS = {"home": 30001, "search": 30011, "favorites": 30002, "recents": 30003,
               "local": 30004, "music": 30005, "sports": 30006, "talk": 30007,
               "podcasts": 30008, "location": 30009, "language": 30010, "account": 30109}
OTHER_STRINGS = {"more": 30034, "empty": 30035, "storage_error": 30041,
                 "favorites_only": 30038, "new_search": 30022, "schedule": 30033}
KIND_STRINGS = {"station": 30110, "show": 30111, "episode": 30112}
GO_STRINGS = {"station": 30113, "show": 30114, "episode": 30115}
LINE_ICONS = {"new_search": "icon-search.png", "search": "icon-recents.png"}
# For cards without a picture; the title is written on them in white.
TINTS = ["FF1B6A86", "FF6A3FA0", "FFA83B45", "FF2A7355", "FF9A5B1E", "FF3D5AA8",
         "FF8E3B73", "FF4F6A2C"]
OPEN = "tunein.window"  # on Kodi's Home window: the id of ours, "opening" before it has one


def _listitem(item: Item, label2: str, **properties: str) -> xbmcgui.ListItem:
    listitem = xbmcgui.ListItem(item.title, label2, offscreen=True)
    if item.image:
        listitem.setArt({"thumb": item.image})
    properties.update(guide_id=item.guide_id, favorite="1" if item.is_favorite else "",
                      premium="1" if item.premium else "",
                      unavailable="1" if item.unavailable and not item.premium else "")
    for name, value in properties.items():
        listitem.setProperty(name, value)
    return listitem


def _card(item: Item) -> xbmcgui.ListItem:
    return _listitem(item, item.subtitle,
                     tint=TINTS[zlib.crc32(item.title.encode("utf-8")) % len(TINTS)])


def _is_on(item: Item) -> bool:
    times = item.times()
    now = datetime.datetime.now(datetime.timezone.utc)
    return bool(times) and times[0] <= now < times[1]


def _line(item: Item) -> xbmcgui.ListItem:
    """A line of a list: a search, an episode, or a show in a schedule."""
    times = item.times()
    if times:
        label2 = context.string(30118) if _is_on(item) else ""
    else:
        label2 = (context.string(30119) % max(1, round(item.duration / 60))
                  if item.duration else "")
    return _listitem(item, label2, time=context.clock(times[0]) if times else "",
                     icon=LINE_ICONS.get(item.kind, ""))


class _Player(xbmc.Player):
    """Tells the window when something else starts to play."""
    changed = None

    def onAVStarted(self) -> None:
        if self.changed:
            self.changed()


class TuneInWindow(xbmcgui.WindowXML):
    """Call start(viewmodel) before doModal()."""

    def start(self, viewmodel: ViewModel) -> None:
        self._vm = viewmodel
        self._lock = viewmodel.lock  # over everything below too
        self._latest = {}  # kind of work -> number of the newest job
        self._busy = set()  # kinds of work under way
        self._numbers = itertools.count()
        self._cards = {}  # list control id -> the Items in it
        self._focused = 0  # the list or button of the page last focused
        self._stay = False  # drawing a page, but the user is in the sidebar or the bar
        self._closed = False
        self._player = _Player()
        self._player.changed = self._show_playing

    def release(self) -> None:
        """Let go of the player once the window has closed.

        The two refer to each other, and Kodi logs a warning for a script that ends
        with a player still referenced.
        """
        if self._player is not None:
            self._player.changed = None
            self._player = None

    # Called by Kodi

    def onInit(self) -> None:
        xbmcgui.Window(player.HOME_WINDOW).setProperty(
            OPEN, str(xbmcgui.getCurrentWindowId()))
        self._fill_sidebar()
        self._show_playing()
        page = self._vm.current
        if page:  # back from another window, such as the visualisation
            self._remember_focus(page)
            self._render(page)
            self._focus(page)
        else:
            self._set_focus(SIDEBAR, 0)
            self._open(lambda: self._vm.load_nav("home"), "home")

    def onFocus(self, control_id: int) -> None:
        if control_id in self._cards or control_id in PAGE_BUTTONS:
            self._focused = control_id

    def onClick(self, control_id: int) -> None:
        page = self._vm.current
        if control_id == SIDEBAR:
            key = NAV[self.getControl(SIDEBAR).getSelectedPosition()]
            self._open(lambda: self._vm.load_nav(key), key)
        elif control_id == STOP:
            xbmc.executebuiltin("PlayerControl(Stop)")
            if page:
                self._focus(page)  # the bar is about to go, with the focus in it
        elif control_id == PLAY_PAUSE:
            xbmc.executebuiltin("PlayerControl(Play)")
        elif control_id == PLAYING_FAVORITE:
            guide_id = self._playing_id()
            if self._vm.can_favorite(guide_id):
                self._toggle_favorite(Item(guide_id, "", ""))
        elif control_id in (PLAY, FAVORITE, SCHEDULE):
            if page and page.profile:  # it may have gone in the meantime
                if control_id == PLAY:
                    self._play(page.play)
                elif control_id == FAVORITE:
                    self._toggle_favorite(page.profile.item)
                else:
                    self._toggle_schedule(page)
        elif control_id == SIGN_IN_CODE:
            self._sign_in_with_code()
        elif control_id == SIGN_IN_PASSWORD:
            self._sign_in(self._ask_password)
        elif control_id == SIGN_OUT:
            self._change_account(
                lambda: account_ui.confirm_signout(self._vm.sign_out))
        else:
            item = self._selected(control_id)
            if item:
                self._focused = control_id
                self._choose(item)

    def onAction(self, action) -> None:
        if action.getId() in BACK_ACTIONS:
            self._back()
        elif action.getId() in (CONTEXT_ACTION, INFO_ACTION):
            item = self._selected(self.getFocusId())
            if item and item.guide_id and item.kind in GO_STRINGS:
                if action.getId() == INFO_ACTION:
                    self._open_profile(item)
                else:
                    self._offer(item)

    # What they lead to

    def _choose(self, item: Item) -> None:
        if self._vm.plays(item):
            self._play(item)
        elif item.kind == "new_search":
            query = xbmcgui.Dialog().input(context.string(30011)).strip()
            if query:
                self._open(lambda: self._vm.search_page(query), "search")
        else:
            self._open(lambda: self._vm.load_item(item), self._vm.current.nav)

    def _offer(self, item: Item) -> None:
        """The menu of a card."""
        choices = [(context.string(GO_STRINGS[item.kind]), self._open_profile)]
        if self._vm.can_favorite(item.guide_id):
            choices.append((context.string(
                30031 if self._vm.is_favorite(item.guide_id) else 30030),
                self._toggle_favorite))
        choice = xbmcgui.Dialog().contextmenu([label for label, _ in choices])
        if choice >= 0:
            choices[choice][1](item)

    def _open_profile(self, item: Item) -> None:
        self._open(lambda: self._vm.load_profile(item), self._vm.current.nav)

    def _open(self, load, section: str) -> None:
        """Show the page load() gives, once it is here."""
        self.setProperty("section", section)

        def loaded(page) -> None:
            if page is None:  # it led nowhere
                self._show_section()
            else:
                self._show(page)

        self._start("page", lambda wanted: load(), loaded)

    def _play(self, item: Item) -> None:
        self._start("play", lambda wanted: player.resolve_and_play(item.guide_id, wanted),
                    lambda _: self._show_playing())

    def _back(self) -> None:
        with self._lock:
            if "page" in self._busy and self._vm.current:
                self._drop("page")  # stay here instead of going on
                self._show_section()
                return
            page = self._vm.back()
            if page is None:
                self._closed = True
                self.close()
                return
            self._render(page)
        self._focus(page)

    def _toggle_schedule(self, page: Page) -> None:
        with self._lock:
            page.schedule_open = not page.schedule_open
            self._fill_lines(page)
        if page.schedule_open:
            on = next((n for n, item in enumerate(page.schedule) if _is_on(item)), 0)
            self._set_focus(LINES, on)

    # Favourites

    def _toggle_favorite(self, item: Item) -> None:
        def done(favorite: bool) -> None:
            for control_id, items in self._cards.items():
                for position, other in enumerate(items):
                    if other.guide_id == item.guide_id:
                        self.getControl(control_id).getListItem(position).setProperty(
                            "favorite", "1" if favorite else "")
            self._show_favorite(self._vm.current)
            self._show_playing()
            context.notify(context.string(30036 if favorite else 30037))

        # Each is a kind of its own: a newer one does not make it any less real.
        self._start("favorite %d" % next(self._numbers),
                    lambda wanted: self._vm.toggle_favorite(item), done)

    @staticmethod
    def _playing_id() -> str:
        """The TuneIn id of what plays; "" if it is something else."""
        return xbmcgui.Window(player.HOME_WINDOW).getProperty("tunein.guide_id")

    def _show_playing(self) -> None:
        """The heart in the bar."""
        guide_id = self._playing_id()
        self._flag("playing_can_favorite", self._vm.can_favorite(guide_id))
        self._flag("playing_favorite", self._vm.is_favorite(guide_id))

    def _show_favorite(self, page: Page) -> None:
        """The Favourite button of a profile page."""
        favorite = bool(page.profile) and self._vm.is_favorite(page.profile.item.guide_id)
        self._flag("favorite", favorite)
        self.setProperty("favorite_label", context.string(30117 if favorite else 30116))

    # The account

    def _sign_in_with_code(self) -> None:
        dialog = dialogs.SignInDialog(dialogs.XML, context.addon().getAddonInfo("path"),
                                      "Default", "1080i")
        dialog.start(self._vm)
        dialog.doModal()
        context.forget_account()  # the code may be used even after this
        if dialog.account:
            account_ui.welcome(dialog.account)
            self._change_account(lambda: True)
        else:  # the code may have been used in the moment the dialog closed
            self._sign_in(lambda: self._vm.refresh_account() or (
                dialog.use_password and self._ask_password()))

    def _ask_password(self):
        return account_ui.by_password(self._vm.password_signin)

    def _sign_in(self, ask) -> None:
        """ask() gives the account, or nothing if the user is still not signed in."""
        def sign_in() -> bool:
            account = ask()
            if account:
                account_ui.welcome(account)
            return bool(account)

        self._change_account(sign_in)

    def _change_account(self, change) -> None:
        """Run change(). If it returns true, start over as whoever is signed in now."""
        def done(pages) -> None:
            if pages:
                if "page" in self._busy:
                    self._drop("page")
                self._render(self._vm.show_only(pages))

        self._start("account",
                    lambda wanted: change() and self._vm.load_after_account_change(), done)

    # Background work

    def _start(self, kind: str, work, done=None) -> None:
        """Run work(wanted) in a thread, then done(its result), if it is still wanted.

        Newer work of the same kind makes it unwanted, and so does closing the window.
        """
        with self._lock:
            number = self._latest[kind] = self._latest.get(kind, 0) + 1
            self._busy.add(kind)
            self.setProperty("busy", "1")
        place = self._place()

        def wanted() -> bool:
            return not self._closed and self._latest[kind] == number

        def run() -> None:
            result, message = None, ""
            try:
                result = work(wanted)
            except Exception as error:  # a thread's traceback would go unseen
                message = context.explain(error)
            with self._lock:
                if not wanted():
                    return
                page = self._vm.current
                self._finish(kind)
                now = self._place()
                self._stay = now != place and now[0] in (SIDEBAR,) + BAR
                if done and not message:
                    try:
                        done(result)
                    except Exception as error:
                        message = context.explain(error)
                if message:
                    context.notify(message)
                    self._show_section()
                shown = self._vm.current
                stay, self._stay = self._stay, False
            if shown is not page and not stay:
                self._focus(shown)

        threading.Thread(target=run, name="tunein-" + kind, daemon=True).start()

    def _finish(self, kind: str) -> None:
        self._busy.discard(kind)
        if not self._busy:
            self.clearProperty("busy")

    def _drop(self, kind: str) -> None:
        """Forget the work of this kind that is under way."""
        self._finish(kind)
        self._latest[kind] += 1

    def _place(self) -> tuple:
        """Where the user is, to tell whether they have moved since."""
        try:
            control_id = self.getFocusId()
        except RuntimeError:  # nothing has the focus yet
            control_id = WAITING
        if control_id == WAITING:
            return SIDEBAR, 0  # where it is about to go
        if control_id != SIDEBAR:
            return control_id, 0
        return control_id, self.getControl(SIDEBAR).getSelectedPosition()

    # Drawing

    def _show(self, page: Page) -> None:
        if self._vm.current:
            self._remember_focus(self._vm.current)
        self._vm.show(page)
        self._render(page)
        if page.error:
            context.notify(page.error)

    def _flag(self, name: str, value) -> None:
        self.setProperty(name, "1" if value else "")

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
        layout = page.layout
        if page.message:
            layout = "message"
        elif layout == "grid" and not any(i.image for i in page.shelves[0].items):
            layout = "tiles"
        shelves = [] if page.message else page.shelves
        self._cards = {}
        self._fill(GRID, shelves[0].items if layout == "grid" else [])
        self._fill(TILES, shelves[0].items if layout == "tiles" else [])
        self._fill(SEARCHES, page.entries if layout == "list" else [], _line)
        in_rows = shelves if layout in ("shelves", "profile") else []
        for number, row in enumerate(ROWS):
            shelf = in_rows[number] if number < len(in_rows) else None
            self.getControl(row + HEADING).setLabel("[B]%s[/B]" % shelf.title if shelf else "")
            self._fill(row, shelf.items if shelf else [])
        title = page.title
        if page.profile:
            title = context.string(KIND_STRINGS.get(page.profile.item.kind, 30111))
        self._render_profile(page)
        self._render_account(page)
        self.getControl(TITLE).setLabel("[B]%s[/B]" % title)
        self.getControl(MESSAGE).setLabel(page.message)
        self.setProperty("layout", layout)
        self._show_section()
        self._show_playing()  # the favourites may have been read just now
        if not self._stay:  # so that going left finds the open section
            self.getControl(SIDEBAR).selectItem(NAV.index(page.nav))

    def _render_profile(self, page: Page) -> None:
        profile = page.profile
        if profile:
            self.getControl(ART).setImage(profile.item.image)
            self.getControl(NAME).setLabel("[B]%s[/B]" % profile.item.title)
            self.getControl(META).setLabel(page.meta)
            self.getControl(DESCRIPTION).setText(profile.description)
            self._flag("can_play", page.play)
            self._flag("can_favorite", self._vm.can_favorite(profile.item.guide_id))
            self._flag("has_schedule", page.schedule)
            self._show_favorite(page)
        self._fill_lines(page)

    def _fill_lines(self, page: Page) -> None:
        title, items = page.listed if page.profile else ("", [])
        self.getControl(LINES_TITLE).setLabel("[B]%s[/B]" % title)
        self._cards.pop(LINES, None)
        self._fill(LINES, items, _line)
        self._flag("schedule_open", page.schedule_open)

    def _render_account(self, page: Page) -> None:
        if page.layout == "account":
            title = (account_ui.signed_in_text(page.account) if page.account
                     else context.string(30014))
            self.getControl(ACCOUNT_TITLE).setLabel("[B]%s[/B]" % title)
            self.getControl(ACCOUNT_TEXT).setText(
                context.string(30123 if page.account else 30122))
            self._flag("signed_in", page.account)

    def _fill(self, control_id: int, items: list, make=_card) -> None:
        control = self.getControl(control_id)
        control.reset()
        if items:
            control.addItems([make(item) for item in items])
            self._cards[control_id] = items

    # Focus

    def _remember_focus(self, page: Page) -> None:
        if self._focused in self._cards:
            page.focus = (self._focused, self.getControl(self._focused).getSelectedPosition())
        elif self._focused in PAGE_BUTTONS and page.layout in ("profile", "account"):
            page.focus = (self._focused, 0)

    def _focus(self, page: Page) -> None:
        """Focus the card the user left from, or the first. Call without the lock."""
        control_id, position = page.focus or (self._first(page), 0)
        self._set_focus(control_id, position, lambda: self._vm.current is page)

    def _first(self, page: Page) -> int:
        if page.message:
            return SIDEBAR
        if page.layout == "account":
            return SIGN_OUT if page.account else SIGN_IN_CODE
        if page.layout == "profile":
            for control_id, there in (
                    (PLAY, page.play),
                    (FAVORITE, self._vm.can_favorite(page.profile.item.guide_id))):
                if there:
                    return control_id
        return next(iter(self._cards), SIDEBAR)  # in the order they were filled

    def _set_focus(self, control_id: int, position: int, wanted=lambda: True) -> None:
        # Kodi refuses to focus a list until it has drawn it.
        for _ in range(20):
            if self._closed or not wanted():
                return
            if xbmc.getCondVisibility("Control.IsVisible(%d)" % control_id):
                if control_id in self._cards:
                    self.getControl(control_id).selectItem(position)
                self.setFocusId(control_id)
                self._focused = control_id
                return
            xbmc.sleep(50)

    def _selected(self, control_id: int):
        with self._lock:
            items = self._cards.get(control_id, [])
            position = self.getControl(control_id).getSelectedPosition() if items else -1
            return items[position] if 0 <= position < len(items) else None


def _bring_back(window_id: str) -> bool:
    """Put the interface that is already open in front. False if there is none after all."""
    if window_id == "opening":
        return True
    active = "Window.IsActive(%s)" % window_id
    if xbmc.getCondVisibility(active):
        return True
    xbmc.executebuiltin("ActivateWindow(%s)" % window_id)
    for _ in range(20):
        if xbmc.getCondVisibility(active):
            return True
        xbmc.sleep(100)
    return False


def open_window() -> None:
    home = xbmcgui.Window(player.HOME_WINDOW)
    already = home.getProperty(OPEN)
    if already and _bring_back(already):
        return
    home.setProperty(OPEN, "opening")
    try:
        text = {key: context.string(number)
                for key, number in dict(NAV_STRINGS, **OTHER_STRINGS).items()}
        viewmodel = ViewModel(context.get_client(), context.get_store(), text,
                              lambda message: context.log(message, xbmc.LOGWARNING),
                              account_ui.new_device)
        window = TuneInWindow(XML, context.addon().getAddonInfo("path"), "Default", "1080i")
        window.start(viewmodel)
        try:
            window.doModal()
        finally:
            window.release()
    except Exception as error:  # never show Kodi's error dialog
        context.notify(context.explain(error))
    finally:
        home.clearProperty(OPEN)
