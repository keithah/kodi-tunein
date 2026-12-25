"""The background service that keeps the player's details fresh."""
import runpy
from pathlib import Path

import pytest
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from kodiui import context, nowplaying, player
from kodiui.nowplaying import NowPlayingUpdater
from tunein.models import NowPlaying

from test_router import Server, ok

SERVICE = Path(__file__).resolve().parents[1] / "plugin.audio.tuneinradio" / "service.py"
URL = "http://stream.example/kexp.mp3"
SHOW = NowPlaying("KEXP", "The Morning Show", "https://img.example/show.png")


class Client:
    def __init__(self):
        self.result = SHOW
        self.calls = []

    def now_playing(self, guide_id):
        self.calls.append(guide_id)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class Monitor:
    """A second passes on each wait; `script` changes the world at given seconds."""

    def __init__(self):
        self.now, self.end, self.script = 0, 0, {}

    def waitForAbort(self, timeout):
        self.now += timeout
        self.script.pop(self.now, lambda: None)()
        return self.now > self.end


@pytest.fixture(autouse=True)
def kodi():
    for module in (xbmc, xbmcgui, xbmcaddon):
        module.reset()


@pytest.fixture
def client():
    return Client()


@pytest.fixture
def monitor():
    return Monitor()


@pytest.fixture
def updater(client, monitor):
    return NowPlayingUpdater(client, xbmc.Player(), monitor, clock=lambda: monitor.now)


def window():
    return xbmcgui.windows.get(10000, {})


def resolve(guide_id="s32537", url=URL):
    """What player.py publishes; Kodi has not started playing yet."""
    home = xbmcgui.Window(10000)
    home.setProperty("tunein.url", url)
    home.setProperty("tunein.guide_id", guide_id)


def plugin_url(guide_id):
    return "plugin://plugin.audio.tuneinradio/?action=play&id=" + guide_id


def start(url=URL, title="KEXP", comment="Where the music matters", artist=""):
    """Playback of a plugin item: its path stays the plugin URL, the file is the stream."""
    guide_id = window().get("tunein.guide_id", "s32537")
    item = xbmcgui.ListItem(title, path=plugin_url(guide_id))
    tag = item.getMusicInfoTag()
    tag.setTitle(title)
    tag.setComment(comment)
    tag.setArtist(artist)
    item.setArt({"thumb": "https://img.example/logo.png"})
    xbmc.playing_file, xbmc.playing_item = url, item


def stop():
    xbmc.playing_file, xbmc.playing_item = "", None


def test_nothing_playing_means_no_call(updater, client):
    assert updater.tick() is False
    resolve()
    assert updater.tick() is False
    assert client.calls == [] and xbmc.updates == []


def test_something_else_playing_means_no_call(updater, client):
    start("/music/song.mp3")
    assert updater.tick() is False
    resolve()
    assert updater.tick() is False
    assert client.calls == [] and xbmc.updates == []


def test_video_is_left_alone(updater, client):
    resolve()
    start()
    xbmc.playing_video = True
    assert updater.tick() is False and client.calls == []


def test_station_update_reaches_player_and_window(updater):
    resolve()
    start()
    assert updater.tick() is True
    [item] = xbmc.updates
    assert item.getLabel() == "KEXP"
    assert (item.info["title"], item.info["artist"]) == ("The Morning Show", "KEXP")
    assert item.art["thumb"] == "https://img.example/show.png"
    assert window()["tunein.np.title"] == "The Morning Show"
    assert window()["tunein.np.subtitle"] == "KEXP"
    assert window()["tunein.np.image"] == "https://img.example/show.png"


def test_station_update_on_kodi_19(updater, monkeypatch):
    monkeypatch.delattr(xbmc.Player, "getPlayingItem")
    resolve()
    start()
    updater.tick()
    assert [i.getPath() for i in xbmc.updates] == [plugin_url("s32537")]


def test_station_without_a_show_or_picture(updater, client):
    client.result = NowPlaying("Jazz24")
    resolve()
    start()
    updater.tick()
    [item] = xbmc.updates
    assert (item.info["title"], item.info["artist"]) == ("Jazz24", "Jazz24")
    assert item.art["thumb"] == "https://img.example/logo.png"  # the station's own
    assert window()["tunein.np.image"] == "https://img.example/logo.png"


def test_identical_results_are_pushed_once(updater, client):
    resolve()
    start()
    assert [updater.tick(), updater.tick()] == [True, False]
    client.result = NowPlaying("KEXP", "Drive Time")
    assert updater.tick() is True
    assert [i.info["title"] for i in xbmc.updates] == ["The Morning Show", "Drive Time"]


def test_our_own_update_does_not_look_like_other_media(updater, client, monitor):
    resolve()
    start()
    run(updater, monitor, 100)
    assert window()["tunein.np.title"] == "The Morning Show"
    assert client.calls == ["s32537"] * 4


def test_a_show_without_a_picture_gets_the_station_one_back(updater, client):
    resolve()
    start()
    updater.tick()
    client.result = NowPlaying("KEXP", "Drive Time")
    updater.tick()
    assert xbmc.updates[-1].art["thumb"] == "https://img.example/logo.png"


def test_a_show_picture_is_never_taken_for_the_station_logo(updater, client):
    resolve()
    start()
    xbmc.playing_item.setArt({"thumb": ""})  # a station with no logo of its own
    updater.tick()  # puts the show's picture on the playing item
    client.result = NowPlaying("KEXP", "Drive Time")
    updater.tick()
    assert window()["tunein.np.image"] == ""


def test_a_station_change_while_reading_is_not_paired_with_the_old_id(updater, monkeypatch):
    resolve()
    start()
    updater.tick()
    read = xbmcgui.Window.getProperty
    changes = [lambda: player.publish("s999", "http://stream.example/other.mp3")]

    def interrupted(self, key):
        value = read(self, key)
        if key == "tunein.guide_id" and changes:
            changes.pop()()  # player.py runs between the service's two reads
        return value

    monkeypatch.setattr(xbmcgui.Window, "getProperty", interrupted)
    updater.tick()
    assert updater._key[:2] == ("s999", "http://stream.example/other.mp3")


def test_the_id_is_absent_while_the_url_changes(monkeypatch):
    resolve()
    seen = []
    write = xbmcgui.Window.setProperty

    def spy(self, key, value):
        write(self, key, value)
        seen.append((window().get("tunein.guide_id"), window().get("tunein.url")))

    monkeypatch.setattr(xbmcgui.Window, "setProperty", spy)
    player.publish("s999", "http://new")
    assert seen == [(None, "http://new"), (None, "http://new"), ("s999", "http://new")]


def test_no_now_playing_changes_nothing(updater, client):
    resolve()
    start()
    updater.tick()
    before = dict(window())
    client.result = None
    assert updater.tick() is False
    assert window() == before and len(xbmc.updates) == 1


def test_episode_publishes_its_own_labels_once(updater, client):
    resolve("t123")
    start(title="Episode 7", artist="A Show")
    assert [updater.tick(), updater.tick()] == [True, False]
    assert client.calls == [] and xbmc.updates == []
    assert window()["tunein.np.title"] == "Episode 7"
    assert window()["tunein.np.subtitle"] == "A Show"
    assert window()["tunein.np.image"] == "https://img.example/logo.png"


def test_episode_without_artist_uses_comment(updater):
    resolve("t123")
    start(title="Episode 7", comment="About things")
    updater.tick()
    assert window()["tunein.np.subtitle"] == "About things"


def test_episode_from_the_interface_keeps_its_subtitle(updater, monkeypatch, tmp_path):
    """The interface plays items without a music tag, which is where it is otherwise."""
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    server = Server()
    server.replies["Describe"] = ok(
        {"element": "topic", "guide_id": "t123", "title": "Episode 7",
         "show_title": "A Show"})
    monkeypatch.setattr(context, "fetch_json", server)
    xbmc.opens.add(server.replies["Tune"]["body"][0]["url"])
    player.resolve_and_play("t123")
    [(url, item)] = xbmc.started
    expected = player._details(context.get_client(), "t123")
    assert expected.title and expected.subtitle
    # Kodi gives such an item an empty music tag.
    monkeypatch.setattr(xbmc.Player, "getMusicInfoTag", lambda self: xbmcgui.InfoTagMusic({}))
    xbmc.playing_file, xbmc.playing_item = url, item
    assert updater.tick() is True
    assert window()["tunein.np.title"] == expected.title
    assert window()["tunein.np.subtitle"] == expected.subtitle


def test_station_changed_during_the_request_is_not_mislabelled(updater, client):
    resolve()
    start()

    def slow(guide_id):
        resolve("s999", "http://stream.example/other.mp3")
        start("http://stream.example/other.mp3")
        return SHOW

    client.now_playing = slow
    assert updater.tick() is False and xbmc.updates == []


def run(updater, monitor, seconds, script=None):
    monitor.script.update(script or {})
    monitor.end = seconds
    updater.run()


def test_run_waits_for_playback_then_polls_every_interval(updater, client, monitor):
    resolve()  # playback only starts at second 5
    times = []
    client.now_playing = lambda guide_id: times.append(monitor.now)
    run(updater, monitor, 70, {5: start})
    assert times == [5, 35, 65]


def test_run_polls_at_once_when_the_station_changes(updater, client, monitor):
    other = "http://stream.example/other.mp3"
    resolve()
    start()

    def change():
        resolve("s999", other)
        start(other)

    run(updater, monitor, 12, {10: change})
    assert client.calls == ["s32537", "s999"]


def test_stop_clears_every_property(updater, monitor):
    resolve()
    start()
    run(updater, monitor, 10, {5: stop})
    assert window() == {}


def test_other_media_clears_every_property(updater, monitor):
    resolve()
    start()
    run(updater, monitor, 10, {5: lambda: start("/music/song.mp3")})
    assert window() == {}


def test_a_brief_gap_keeps_the_station(updater, client, monitor):
    resolve()
    start()
    run(updater, monitor, 10, {5: stop, 6: start})
    assert window()["tunein.guide_id"] == "s32537"
    assert client.calls == ["s32537", "s32537"]  # the new playback needs its details again


def test_the_same_station_played_again_gets_its_time_to_start(updater, monitor):
    """Stopped, and asked for again at once: it is opening, not gone."""
    def again():
        player.publish("s32537", URL)

    resolve()
    start()
    run(updater, monitor, 30, {5: stop, 6: again, 20: start})
    assert window()["tunein.guide_id"] == "s32537"
    assert window()["tunein.np.title"] == "The Morning Show"


def test_restart_of_the_same_station_is_pushed_again(updater, monitor):
    resolve()
    start()
    run(updater, monitor, 10, {5: updater.restarted})
    assert len(xbmc.updates) == 2


def test_a_station_slow_to_start_is_not_forgotten(updater, monitor):
    resolve()
    run(updater, monitor, 45, {40: start})
    assert window()["tunein.np.title"] == "The Morning Show"


def test_a_station_that_never_starts_is_forgotten(updater, monitor):
    resolve()
    run(updater, monitor, 90)
    assert window() == {}


def test_new_station_drops_the_old_details_before_it_starts(updater, monitor):
    resolve()
    start()
    run(updater, monitor, 5, {3: lambda: resolve("s999", "http://stream.example/other.mp3")})
    assert window()["tunein.guide_id"] == "s999"
    assert "tunein.np.title" not in window()


def test_errors_are_logged_and_the_loop_survives(updater, client, monitor):
    client.result = OSError("secret http://url")
    resolve()
    start()
    run(updater, monitor, 40)
    assert client.calls == ["s32537", "s32537"]  # still every interval, no hot loop
    assert any("OSError" in message for message, _ in xbmc.logs)
    assert not any("secret" in message for message, _ in xbmc.logs)
    assert xbmcgui.notifications == []


def test_service_entry_point(monkeypatch, tmp_path, client):
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    timeouts = []

    def get_client(timeout):
        timeouts.append(timeout)
        return client

    monkeypatch.setattr(context, "get_client", get_client)
    waits = []

    def wait(self, timeout):
        waits.append(timeout)
        return len(waits) > 1

    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", wait)
    resolve()
    start()
    players = []
    created = nowplaying._Player.__init__
    monkeypatch.setattr(nowplaying._Player, "__init__",
                        lambda self: created(self) or players.append(self))
    runpy.run_path(str(SERVICE), run_name="__main__")
    assert client.calls == ["s32537"]
    assert timeouts == [4]  # a hung request must not hold up Kodi's shutdown
    assert window()["tunein.np.title"] == "The Morning Show"
    # Kodi warns in its log about a script that ends with its player still referenced
    [service_player] = players
    assert service_player.updater is None


def test_service_player_tells_the_updater_that_playback_restarted():
    restarts = []

    class Updater:
        restarted = staticmethod(lambda: restarts.append(1))

    service_player = nowplaying._Player()
    service_player.onAVStarted()  # nothing to tell yet
    service_player.updater = Updater()
    service_player.onAVStarted()
    assert restarts == [1]


def test_client_timeout_reaches_the_request(monkeypatch, tmp_path):
    monkeypatch.setattr(xbmcvfs, "profile", str(tmp_path))
    timeouts = []
    monkeypatch.setattr(context, "fetch_json",
                        lambda url, params, timeout: timeouts.append(timeout) or {})
    context.get_client(timeout=4).now_playing("s1")
    context.get_client().now_playing("s1")
    assert timeouts == [4, 10]
