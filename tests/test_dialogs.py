"""The dialog that signs in with a code. Its thread runs when told to."""
import pytest
import xbmc
import xbmcaddon
import xbmcgui

from kodiui import dialogs
from kodiui.viewmodel import ViewModel
from tunein.errors import NetworkError, TuneInError
from tunein.models import Account

from test_viewmodel import Client, Store
from test_window import BACK, Threads

CODE, ADDRESS, STATUS, PASSWORD, CANCEL = 801, 802, 803, 810, 811


@pytest.fixture
def threads(monkeypatch):
    threads = Threads()
    monkeypatch.setattr(dialogs.threading, "Thread", threads)
    return threads


@pytest.fixture
def client():
    return Client()


@pytest.fixture
def dialog(client, threads):
    for module in (xbmc, xbmcgui, xbmcaddon):
        module.reset()
    dialog = dialogs.SignInDialog(dialogs.XML, "/addon", "Default", "1080i")
    dialog.start(ViewModel(client, Store()))
    dialog.onInit()
    return dialog


def test_shows_the_code_and_where_to_enter_it(dialog, client, threads):
    assert dialog.getControl(ADDRESS).label == "[B]tunein.com/devices[/B]"
    assert dialog.getControl(STATUS).label == "Getting a code\u2026"
    client.replies["account"] = Account("someone")
    threads.run()
    assert dialog.getControl(CODE).label == "[B]DL76PL[/B]"
    assert dialog.closed and dialog.account == Account("someone")


def test_polls_every_three_seconds_until_linked(dialog, client, threads, monkeypatch):
    answers = [None, NetworkError("blip"), Account("", "")]
    monkeypatch.setattr(client, "account", lambda: _next(answers), raising=False)
    threads.run()
    assert xbmc.waits == [3, 3, 3] and dialog.account == Account("", "")


def _next(answers):
    answer = answers.pop(0)
    if isinstance(answer, Exception):
        raise answer
    return answer


def test_says_when_time_is_up(dialog, client, threads):
    threads.run()
    assert sum(xbmc.waits) == 300 and not dialog.closed and dialog.account is None
    assert dialog.getControl(STATUS).label == "Not signed in: the code was not used in time."
    assert dialog.getControl(CODE).label == ""  # it is no use any more
    assert dialog.getProperty("cancel_label") == "Close"


@pytest.mark.parametrize("leave", [
    lambda dialog: dialog.onClick(CANCEL), lambda dialog: dialog.onAction(xbmcgui.Action(BACK))])
def test_closing_stops_the_polling(dialog, client, threads, monkeypatch, leave):
    def wait(self, timeout):
        leave(dialog)
        return False

    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", wait)
    threads.run()
    assert dialog.closed and dialog.account is None and not dialog.use_password
    assert client.calls == [("claim_code",)]


def test_password_instead(dialog, threads, client):
    dialog.onClick(PASSWORD)
    assert dialog.closed and dialog.use_password
    threads.run()
    assert dialog.getControl(CODE).label == ""


def test_kodi_quitting_ends_it(dialog, client, threads):
    xbmc.abort = True
    threads.run()
    assert client.calls == [("claim_code",)]


@pytest.mark.parametrize("error, message", [
    (NetworkError("Could not connect. Check your network."),
     "Could not connect. Check your network."),
    (TuneInError("TuneIn did not send a sign-in code"), "TuneIn did not send a sign-in code"),
    (RuntimeError("serial=abcdef"), "Something went wrong. See the Kodi log.")])
def test_no_code(dialog, client, threads, error, message):
    client.replies["claim_code"] = error
    threads.run()
    assert dialog.getControl(STATUS).label == message
    assert dialog.getProperty("cancel_label") == "Close"
    assert "abcdef" not in repr(xbmc.logs)
