"""Playing from the interface, where Kodi must stay responsive while a stream opens."""
import pytest
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from kodiui import context, player
from tunein import streams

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


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Time passes only while the player waits."""
    monkeypatch.setattr(player.time, "monotonic", lambda: sum(xbmc.waits))


def test_kodi_is_told_of_hls_that_does_not_look_like_it(server):
    server.replies["Tune"] = ok({"url": "http://s/live", "media_type": "hls"})
    player.resolve_and_play("s1")
    assert xbmc.started[0][1].mime_type == "application/vnd.apple.mpegurl"


def test_a_refused_station_says_why(server):
    server.replies["Tune"] = ok({"url": "http://s/notcompatible.mp3", "key": "unavailable"})
    player.resolve_and_play("s1")
    assert xbmc.started == []
    assert xbmcgui.notifications[-1][1] == "TuneIn says this is not available here"


class Playback:
    """Changes what Kodi does while the player waits: {number of the wait: change}."""

    def __init__(self, monkeypatch, **changes):
        self.waits, self.players = 0, []
        original = player._Watcher.__init__

        def remember(watcher, *args):
            original(watcher, *args)
            self.players.append(watcher)

        def wait(monitor, timeout):
            self.waits += 1
            xbmc.waits.append(timeout)
            changes.get("at_%d" % self.waits, lambda: None)()
            return False

        monkeypatch.setattr(player._Watcher, "__init__", remember)
        monkeypatch.setattr(xbmc.Monitor, "waitForAbort", wait)

    def open(self, url):
        xbmc.playing_file = url
        self.players[-1].onAVStarted()


def playing():
    window = xbmcgui.windows.get(10000, {})
    return window.get("tunein.guide_id"), window.get("tunein.url")


def test_kodis_busy_dialog_is_closed_until_the_stream_plays(server, monkeypatch):
    kodi = Playback(monkeypatch, at_3=lambda: kodi.open(STREAM))
    player.resolve_and_play("s1")
    assert kodi.waits == 3 and set(xbmc.builtins) == {CLOSE_BUSY}
    assert xbmcgui.notifications == [] and playing() == ("s1", STREAM)


def test_waiting_ends_when_something_newer_plays(server):
    answers = [True, False]
    player.resolve_and_play("s1", lambda: answers.pop(0) if answers else False)
    assert len(xbmc.waits) <= 1 and xbmcgui.notifications == []


def test_the_old_playback_does_not_pass_for_the_new_one(server, monkeypatch):
    """Kodi gives the new url, with the audio of the old one, before it has opened."""
    xbmc.playing_file = STREAM
    kodi = Playback(monkeypatch, at_5=lambda: kodi.open(STREAM))
    player.resolve_and_play("s1")
    assert kodi.waits == 5


def test_a_stream_the_user_stops_is_not_replaced(server, monkeypatch):
    """Then playback ends as well, but without a message from Kodi."""
    server.replies["Tune"] = ok({"url": "http://s/slow"}, {"url": "http://s/other"})
    monkeypatch.setattr(xbmc, "opens", set())
    xbmc.hidden.add(BUSY)
    player.resolve_and_play("s1")
    assert [url for url, _ in xbmc.started] == ["http://s/slow"]
    assert 0 < sum(xbmc.waits) < 10 and xbmcgui.notifications == [] and xbmc.builtins == []
    assert playing() == (None, None)


def test_kodis_late_message_about_a_stopped_stream_is_not_a_failure(server, monkeypatch):
    """Kodi freezes when a silent stream is stopped, and says "Playback failed" afterwards."""
    two_streams(server, first="http://s/silent")
    xbmc.hidden.add(BUSY)
    visible = xbmc.getCondVisibility

    def frozen(condition):
        if "busydialog" in condition and not xbmc.failed:
            xbmc.waits.append(17)  # stopped, just now
            xbmc.playing_file, xbmc.failed = "", True
        return visible(condition)

    monkeypatch.setattr(xbmc, "getCondVisibility", frozen)
    player.resolve_and_play("s1")
    assert len(xbmc.started) == 1 and xbmcgui.notifications == [] and not xbmc.failed


def test_kodi_being_slow_to_answer_is_not_the_user_stopping(server, monkeypatch):
    """Asking Kodi about its dialogs can take seconds while it opens a stream."""
    monkeypatch.setattr(player, "QUIET_SECONDS", -1)  # as if every question took long
    kodi = Playback(monkeypatch, at_1=lambda: setattr(xbmc, "playing_file", STREAM),
                    at_3=lambda: kodi.open(STREAM))
    player.resolve_and_play("s1")
    assert kodi.waits == 3 and playing() == ("s1", STREAM)


def test_another_message_with_an_ok_is_not_a_failure(server, monkeypatch):
    def message():
        xbmc.failed, xbmc.ok_heading = True, "Sign in"

    two_streams(server)
    monkeypatch.setattr(streams, "answers", lambda url: True)
    kodi = Playback(monkeypatch, at_1=lambda: setattr(xbmc, "playing_file", "http://s/dead"),
                    at_2=message, at_4=lambda: kodi.open("http://s/dead"))
    player.resolve_and_play("s1")
    assert [url for url, _ in xbmc.started] == ["http://s/dead"]
    assert playing() == ("s1", "http://s/dead")
    assert xbmc.failed and not any("okdialog" in b for b in xbmc.builtins)  # left open


def test_a_heading_kodi_does_not_give_counts_as_the_failure(server, monkeypatch):
    two_streams(server)
    xbmc.dead.add("http://s/dead")
    xbmc.opens.add("http://s/ok")
    monkeypatch.setattr(xbmc, "getInfoLabel", lambda label: "")
    player.resolve_and_play("s1")
    assert playing() == ("s1", "http://s/ok")


def test_a_start_reported_late_for_the_stream_before_does_not_count():
    watcher = player._Watcher()
    watcher.onAVStarted()  # the old stream's, arriving after the new one was asked for
    assert not watcher.started
    watcher.onPlayBackStarted()
    assert not watcher.started
    watcher.onAVStarted()
    assert watcher.started
    watcher.onPlayBackStarted()  # and the next one has not started yet
    assert not watcher.started


# Streams that do not work

FAILED = "Could not play this: none of its streams opened"


def two_streams(server, first="http://s/dead", second="http://s/ok"):
    server.replies["Tune"] = ok({"url": first, "bitrate": "128"},
                                {"url": second, "bitrate": "64"})


def test_the_next_stream_is_played_when_one_fails(server):
    two_streams(server)
    xbmc.dead.add("http://s/dead")
    xbmc.opens.add("http://s/ok")
    player.resolve_and_play("s1")
    assert [url for url, _ in xbmc.started] == ["http://s/dead", "http://s/ok"]
    assert playing() == ("s1", "http://s/ok") and xbmcgui.notifications == []
    assert not xbmc.failed  # Kodi's message about the first one is gone


def test_streams_that_do_not_answer_never_reach_kodi(server, monkeypatch):
    """Kodi takes 20 seconds to give one up, and freezes if it is stopped before."""
    two_streams(server)
    monkeypatch.setattr(streams, "answers", lambda url: url != "http://s/dead")
    xbmc.opens.add("http://s/ok")
    player.resolve_and_play("s1")
    assert [url for url, _ in xbmc.started] == ["http://s/ok"]


def test_one_message_when_every_stream_fails(server):
    two_streams(server, second="http://s/dead2")
    xbmc.dead.update(["http://s/dead", "http://s/dead2"])
    player.resolve_and_play("s1")
    assert len(xbmc.started) == 2 and not xbmc.failed
    assert [message for _, message in xbmcgui.notifications] == [FAILED]
    assert playing() == (None, None)  # or it would keep its badge


def test_the_wait_for_all_streams_together_is_bounded(server, monkeypatch):
    server.replies["Tune"] = ok(*[{"url": "http://s/%d" % n} for n in range(9)])

    def wait(self, timeout):
        xbmc.waits.append(1)
        xbmc.playing_file = xbmc.started[-1][0]  # opening, for ever
        return False

    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", wait)
    player.resolve_and_play("s1")
    assert 1 < len(xbmc.started) < 9 and sum(xbmc.waits) <= 61
    assert xbmcgui.notifications[-1][1] == FAILED and xbmc.playing_file == ""


def test_something_else_the_user_started_is_left_alone(server, monkeypatch):
    Playback(monkeypatch, at_2=lambda: setattr(xbmc, "playing_file", "other.mp3"))
    two_streams(server)
    monkeypatch.setattr(player, "TRY_SECONDS", 0.2)
    player.resolve_and_play("s1")
    assert xbmc.playing_file == "other.mp3" and len(xbmc.started) == 1
    assert xbmcgui.notifications == []


def test_the_folder_listing_gets_a_stream_that_answers(server, monkeypatch):
    two_streams(server)
    xbmcplugin.reset()
    monkeypatch.setattr(streams, "answers", lambda url: url != "http://s/dead")
    player.play(7, "s1")
    [(_, succeeded, listitem)] = xbmcplugin.resolved
    assert succeeded and listitem.getPath() == "http://s/ok"
    assert playing() == ("s1", "http://s/ok")


def resolved(server, monkeypatch, **stream):
    server.replies["Tune"] = ok(dict({"url": "http://s/a", "bitrate": "128"}, **stream))
    xbmcplugin.reset()
    player.play(7, "s1")
    [(_, succeeded, listitem)] = xbmcplugin.resolved
    assert succeeded
    return listitem


@pytest.mark.parametrize("media_type, mime_type", [
    ("mp3", "audio/mpeg"), ("aac", "audio/aac"), ("AAC", "audio/aac"), ("ogg", "audio/ogg")])
def test_the_folder_listing_tells_kodi_the_format(server, monkeypatch, media_type, mime_type):
    """Asked, a server may say "audio/aacp": Kodi then uses its video player, files the
    address in the video library, and Kodi 22 never plays it again."""
    listitem = resolved(server, monkeypatch, media_type=media_type)
    assert listitem.mime_type == mime_type and listitem.content_lookup is False


@pytest.mark.parametrize("stream", [
    {"media_type": "hls"}, {"media_type": "wma"}, {},
    {"media_type": "aac", "url": "https://s/live.m3u8?x=1"},
    {"media_type": "aac", "is_hls_advanced": "true"}])
def test_kodi_finds_out_itself_what_the_addon_cannot_name(server, monkeypatch, stream):
    listitem = resolved(server, monkeypatch, **stream)
    assert not hasattr(listitem, "mime_type") and listitem.content_lookup is True


def test_the_resolved_item_is_audio_even_without_details(server, monkeypatch):
    server.replies["Describe"] = RuntimeError("no details")
    listitem = resolved(server, monkeypatch, media_type="mp3")
    assert listitem.is_audio and not hasattr(listitem, "is_video")
