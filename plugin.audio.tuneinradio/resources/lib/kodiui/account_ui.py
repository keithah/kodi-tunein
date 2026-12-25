"""Sign in and sign out dialogs."""
import time

import xbmc
import xbmcgui

from tunein.account import LINK_URL, rotate_serial
from tunein.errors import NetworkError
from tunein.models import Account

from . import context
from .context import notify, string

POLL_SECONDS = 3
LINK_SECONDS = 5 * 60


def signed_in_text(account: Account) -> str:
    name = account.display_name or account.username
    return "%s %s" % (string(30051), name) if name else string(30050)


def welcome(account: Account) -> None:
    context.forget_account()
    notify(signed_in_text(account), logged=string(30050))


def signin() -> None:
    choice = xbmcgui.Dialog().select(string(30052), [string(30053), string(30054)])
    if choice == 0:
        account = _by_code()
    elif choice == 1:
        account = by_password(context.get_client().join)
    else:
        return
    if account:
        welcome(account)
        xbmc.executebuiltin("Container.Refresh")


def _by_code():
    client = context.get_client()
    code = client.claim_code()
    context.forget_account()  # the code may be used even after this dialog is closed
    monitor = xbmc.Monitor()
    progress = xbmcgui.DialogProgress()
    progress.create(string(30052), "%s [B]%s[/B]\n%s [B]%s[/B]\n%s" % (
        string(30055), LINK_URL, string(30056), code, string(30057)))
    try:
        deadline = time.monotonic() + LINK_SECONDS
        polls = LINK_SECONDS // POLL_SECONDS
        for poll in range(polls):
            if progress.iscanceled() or monitor.waitForAbort(POLL_SECONDS):
                return None
            if progress.iscanceled():
                return None
            try:
                account = client.account()
            except NetworkError as error:  # a blip; the code is still good
                context.log(error.message, xbmc.LOGWARNING)
                account = None
            if account:
                return account
            if time.monotonic() >= deadline:
                break
            progress.update((poll + 1) * 100 // polls)
        notify(string(30058))
        return None
    finally:
        progress.close()


def by_password(join):
    """Ask, then the Account that join(username, password) gives. None if cancelled."""
    dialog = xbmcgui.Dialog()
    dialog.ok(string(30052), string(30057))
    username = dialog.input(string(30059)).strip()
    if not username:
        return None
    # The password lives only in this short function and is never logged or saved.
    password = dialog.input(string(30060), option=xbmcgui.ALPHANUM_HIDE_INPUT)
    return join(username, password) if password else None


def new_device():
    """Forget this device's id, and the account with it. Returns a client with a new one."""
    rotate_serial(context.data_dir())
    return context.get_client()


def signout() -> None:
    client = context.get_client()

    def leave(may_reset) -> bool:
        if client.sign_out():
            return True
        if not may_reset():
            return False
        new_device()
        return True

    if confirm_signout(leave):
        xbmc.executebuiltin("Container.Refresh")


def confirm_signout(leave) -> bool:
    """Ask, then sign out with leave(may_reset). True if signed out.

    leave() calls may_reset() if TuneIn keeps the link: a new device id is then the only
    way out, and the user is told what that loses.
    """
    dialog = xbmcgui.Dialog()
    if not dialog.yesno(string(30061), string(30062)):
        return False
    done = leave(lambda: dialog.yesno(string(30061), string(30063)))
    context.forget_account()
    notify(string(30065 if done else 30064))
    return done
