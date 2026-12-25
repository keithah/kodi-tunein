"""Playing from the interface, where Kodi must stay responsive while a stream opens."""
import pytest
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from kodiui import context, player

from test_router import STREAM, Server, ok

BUSY = "Window.IsActive(busydialog)"
CLOSE_BUSY = "Dialog.Close(busydialog,true)"


@pytest.fixture
def server(tmp_path, monkeypatch):
    for module in (xbmc, xbmcgui, xbmcaddon):
        module.reset()
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    server = Server()
    monkeypatch.setattr(context, "fetch_json", server)
    return server


@pytest.mark.parametrize("url, mime_type", [
    (STREAM, "application/octet-stream"),
    ("https://live.example/a.m3u8?x=1", "application/vnd.apple.mpegurl")])
def test_kodi_gets_an_item_it_opens_without_blocking(server, url, mime_type):
    server.replies["Tune"] = ok({"url": url})
    player.resolve_and_play("s1")
    [(started, listitem)] = xbmc.started
    # A video item goes to the player that opens in the background, and with a type and
    # no lookup Kodi does not ask the server first.
    assert started == url and listitem.is_video and listitem.info["title"] == "KEXP"
    assert listitem.mime_type == mime_type and not listitem.content_lookup


def test_kodis_busy_dialog_is_closed_until_the_stream_plays(server, monkeypatch):
    waits = []

    def wait(self, timeout):
        waits.append(timeout)
        if len(waits) == 3:
            xbmc.playing_file = STREAM
        return False

    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", wait)
    player.resolve_and_play("s1")
    assert len(waits) == 3 and set(xbmc.builtins) == {CLOSE_BUSY}


def test_waiting_ends_when_playback_failed_or_something_newer_plays(server):
    xbmc.hidden.add(BUSY)
    player.resolve_and_play("s1")  # nothing ever plays
    assert xbmc.builtins == [] and 0 < sum(xbmc.waits) < 10
    del xbmc.waits[:]
    answers = [True, False]
    player.resolve_and_play("s1", lambda: answers.pop(0))
    assert len(xbmc.waits) == 1


def test_the_same_stream_again_must_first_stop(server, monkeypatch):
    """Otherwise the old playback would pass for the new one."""
    xbmc.playing_file = STREAM
    waits = []

    def wait(self, timeout):
        waits.append(timeout)
        xbmc.playing_file = {2: "", 5: STREAM}.get(len(waits), xbmc.playing_file)
        return False

    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", wait)
    player.resolve_and_play("s1")
    assert len(waits) == 5


def test_a_restart_too_quick_to_see_does_not_wait_forever(server):
    xbmc.playing_file = STREAM
    player.resolve_and_play("s1")
    assert 0 < sum(xbmc.waits) < 10
