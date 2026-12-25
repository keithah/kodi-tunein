"""The dialog that signs in with a code, which the user enters on TuneIn's website."""
import threading

import xbmc
import xbmcgui

from tunein.account import LINK_URL

from . import context
from .account_ui import LINK_SECONDS, POLL_SECONDS

XML = "script-tunein-signin.xml"
CODE, ADDRESS, STATUS, USE_PASSWORD, CANCEL = 801, 802, 803, 810, 811
BACK_ACTIONS = (10, 92)  # ACTION_PREVIOUS_MENU, ACTION_NAV_BACK


class SignInDialog(xbmcgui.WindowXMLDialog):
    """Call start(viewmodel) before doModal(); then see account and use_password."""

    def start(self, viewmodel) -> None:
        self._vm = viewmodel
        self._begun = self._closed = False
        self.account = None  # who signed in
        self.use_password = False  # the user would rather type that

    def onInit(self) -> None:
        if self._begun:
            return
        self._begun = True
        self.getControl(ADDRESS).setLabel("[B]%s[/B]" % LINK_URL)
        self.setProperty("cancel_label", context.string(30129))
        self._say(context.string(30126))
        threading.Thread(target=self._run, name="tunein-signin", daemon=True).start()

    def onClick(self, control_id: int) -> None:
        if control_id in (USE_PASSWORD, CANCEL):
            self.use_password = control_id == USE_PASSWORD
            self._leave()

    def onAction(self, action) -> None:
        if action.getId() in BACK_ACTIONS:
            self._leave()

    def _leave(self) -> None:
        self._closed = True  # the thread stops at its next step
        self.close()

    def _say(self, message: str) -> None:
        self.getControl(STATUS).setLabel(message)

    def _run(self) -> None:
        try:
            message = self._wait_for_account()
        except Exception as error:  # a thread's traceback would go unseen
            message = context.explain(error)
        if message and not self._closed:
            self.getControl(CODE).setLabel("")  # it is no use any more
            self._say(message)
            self.setProperty("cancel_label", context.string(30130))

    def _wait_for_account(self) -> str:
        """Closes the dialog once signed in; otherwise returns why that did not happen."""
        code = self._vm.begin_code_signin()
        if self._closed:
            return ""
        self.getControl(CODE).setLabel("[B]%s[/B]" % code)
        self._say(context.string(30127))
        monitor = xbmc.Monitor()
        for _ in range(LINK_SECONDS // POLL_SECONDS):
            if monitor.waitForAbort(POLL_SECONDS) or self._closed:
                return ""
            account = self._vm.poll_signin()
            if self._closed:
                return ""
            if account:
                self.account = account
                self._leave()
                return ""
        return context.string(30058)
