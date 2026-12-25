import http.client
import io
import time
import threading
import urllib.error

import pytest

from tunein.errors import NetworkError, TuneInError
from tunein.models import Stream
from tunein import streams as streams_module
from tunein.streams import QUALITIES, candidates, order_streams, resolve, unwrap, working


def stream(bitrate=128, url=None, **kwargs):
    return Stream(url=url or "http://s/%d" % bitrate, bitrate=bitrate, **kwargs)


def never_fetch(url):
    raise AssertionError("must not fetch %s" % url)


def bitrates(streams, quality):
    return [s.bitrate for s in order_streams(streams, quality)]


def test_qualities():
    assert QUALITIES == ("best", "balanced", "saver")


def test_best_picks_highest_bitrate():
    assert bitrates([stream(64), stream(160), stream(128)], "best") == [160, 128, 64]


def test_balanced_caps_at_128():
    assert bitrates([stream(64), stream(160), stream(128)], "balanced") == [128, 64, 160]


def test_saver_caps_at_64():
    assert bitrates([stream(32), stream(96), stream(64)], "saver") == [64, 32, 96]


def test_saver_falls_back_to_lowest_when_all_above_cap():
    assert bitrates([stream(160), stream(128)], "saver") == [128, 160]


def test_direct_then_reliability_come_before_bitrate():
    indirect = stream(128, url="http://s/i", is_direct=False, reliability=100)
    flaky = stream(128, url="http://s/f", reliability=50)
    solid = stream(64, url="http://s/s", reliability=99)
    assert order_streams([indirect, flaky, solid], "best") == [solid, flaky, indirect]


def test_unplayable_streams_are_dropped():
    good = stream(64)
    assert order_streams([stream(320, playable=False), good], "best") == [good]


def test_unwrap_pls():
    def fetch(url):
        return "[playlist]\r\nNumberOfEntries=2\r\nFile1=https://a/x\r\nTitle1=A\r\nfile2=http://b/y\r\n"

    assert unwrap("http://s/list.PLS?id=1", fetch) == ["https://a/x", "http://b/y"]


def test_unwrap_m3u_skips_comments_and_blank_lines():
    def fetch(url):
        return "\ufeff#EXTM3U\n\n#EXTINF:-1,A\nhttps://a/x\n   \nHTTP://b/y  \n"

    assert unwrap("https://s/list.m3u", fetch) == ["https://a/x", "HTTP://b/y"]


def test_unwrap_rejects_non_http_entries():
    def fetch(url):
        return "file:///etc/passwd\nrelative.mp3\nftp://a/x\nhttps://ok/y\n"

    assert unwrap("http://s/list.m3u", fetch) == ["https://ok/y"]


def test_unwrap_leaves_hls_alone():
    url = "http://s/live.m3u8?x=.pls"
    assert unwrap(url, never_fetch) == [url]


def test_unwrap_leaves_direct_stream_alone():
    url = "http://s/stream?file=a.m3u"
    assert unwrap(url, never_fetch) == [url]


def test_unwrap_html_page_yields_nothing():
    def fetch(url):
        return "<!DOCTYPE html>\n<html>\nhttp://ads.example/\n</html>"

    assert unwrap("http://s/list.m3u", fetch) == []


def test_playlist_that_is_html_is_skipped_and_next_stream_used():
    def fetch(url):
        return "<html><body>Not found</body></html>"

    streams = [stream(160, url="http://s/a.pls"), stream(64, url="http://s/direct")]
    assert resolve(streams, "best", fetch) == "http://s/direct"


def test_playlist_fetch_error_moves_to_next_stream():
    def fetch(url):
        if url.endswith("a.pls"):
            raise NetworkError("Could not connect. Check your network.")
        return "File1=https://b/y\nFile2=https://c/z"

    streams = [stream(160, url="http://s/a.pls"), stream(64, url="http://s/b.pls")]
    assert resolve(streams, "best", fetch) == "https://b/y"


@pytest.mark.parametrize("streams", [
    [],
    [Stream(url="http://s/a.pls")],
])
def test_no_playable_stream_raises(streams):
    with pytest.raises(TuneInError) as error:
        resolve(streams, "best", lambda url: "")
    assert error.value.message == "No playable stream"


def test_only_refused_streams_have_an_error_of_their_own():
    with pytest.raises(TuneInError) as error:
        resolve([Stream(url="http://s/notcompatible", playable=False)], "best", never_fetch)
    assert error.value.code == "unavailable"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://a/x", "special://home/x", "/x"])
def test_only_web_addresses_are_streams(url):  # M3
    with pytest.raises(TuneInError):
        resolve([stream(url=url)], "best", never_fetch)
    assert resolve([stream(160, url=url), stream(64)], "best", never_fetch) == "http://s/64"


def test_candidates_know_what_is_hls():
    streams = [stream(160, is_hls=True), stream(64)]
    assert [s.is_hls for s in candidates(streams, "best", never_fetch)] == [True, False]


def test_quality_cap_beats_direct_and_reliability():
    loud = stream(320, url="http://s/loud", reliability=100)
    modest = stream(96, url="http://s/modest", is_direct=False, reliability=10)
    assert order_streams([loud, modest], "balanced") == [modest, loud]
    assert order_streams([loud, modest], "best") == [loud, modest]


def test_lowest_bitrate_wins_when_nothing_fits_the_cap():
    reliable = stream(320, url="http://s/r", reliability=100)
    small = stream(96, url="http://s/s", is_direct=False, reliability=10)
    assert order_streams([reliable, small], "saver") == [small, reliable]


# More than one address to try

def urls(streams, quality="best", fetch=never_fetch):
    return [s.url for s in candidates(streams, quality, fetch)]


def test_candidates_are_every_address_in_order():
    def fetch(url):
        return "File1=http://a/1\nFile2=http://a/2\nFile3=http://s/direct"

    streams = [stream(64, url="http://s/direct"), stream(160, url="http://s/a.pls")]
    assert urls(streams, fetch=fetch) == ["http://a/1", "http://a/2", "http://s/direct"]


def test_candidates_are_read_only_when_needed():
    streams = [stream(160, url="http://s/direct"), stream(64, url="http://s/a.pls")]
    assert next(candidates(streams, "best", never_fetch)).url == "http://s/direct"


def picked(streams, answers, asked=None, fetch=never_fetch, **kwargs):
    def probe(url):
        if asked is not None:
            asked.append(url)
        return answers.get(url, False)

    return [s.url for s in working(streams, "best", fetch, probe, **kwargs)]


def test_a_dead_stream_is_skipped():
    streams = [stream(160, url="http://s/dead"), stream(128, url="http://s/ok"),
               stream(64, url="http://s/spare")]
    asked = []
    answers = {"http://s/ok": True, "http://s/spare": True}
    assert picked(streams, answers, asked) == ["http://s/ok", "http://s/spare"]
    assert asked == ["http://s/dead", "http://s/ok", "http://s/spare"]
    del asked[:]
    first = next(working(streams, "best", never_fetch, lambda url: asked.append(url) or True))
    assert first.url == "http://s/dead" and len(asked) == 1  # no more than needed


def test_working_tries_every_entry_of_a_playlist():
    streams = [stream(160, url="http://s/a.pls")]
    assert picked(streams, {"http://a/2": True},
                  fetch=lambda url: "File1=http://a/1\nFile2=http://a/2") == ["http://a/2"]


def test_only_the_first_is_left_when_nothing_answers():
    """Kodi gets to try: it may reach what the probe did not."""
    assert picked([stream(160), stream(64)], {}) == ["http://s/160"]


def test_nothing_is_probed_when_there_is_no_choice():
    asked = []
    assert picked([stream(160)], {}, asked) == ["http://s/160"] and asked == []


def test_probing_stops_when_time_is_up():
    """What was not asked is handed over as it is, in order."""
    asked = []
    assert picked([stream(160), stream(64)], {}, asked, seconds=0) == [
        "http://s/160", "http://s/64"]
    assert asked == []


def test_out_of_time_the_streams_not_asked_come_before_one_known_to_be_dead():
    asked = []

    def slow(url):
        asked.append(url)
        time.sleep(0.02)
        return False

    streams = [stream(160), stream(128), stream(64)]
    urls = [s.url for s in working(streams, "best", never_fetch, slow, seconds=0.01)]
    assert asked == ["http://s/160"]
    assert urls == ["http://s/128", "http://s/64", "http://s/160"]


def test_working_without_streams_raises():
    with pytest.raises(TuneInError):
        picked([], {})


class Endless(io.BytesIO):
    def read(self, *args):
        raise AssertionError("a live stream must not be read")


@pytest.mark.parametrize("reply, alive", [
    (Endless(), True),
    (urllib.error.HTTPError("http://s/", 404, "Not Found", {}, None), False),
    (urllib.error.URLError("refused"), False),
    (TimeoutError(), False),
    (http.client.BadStatusLine("ICY 200 OK"), True),  # old SHOUTcast servers; Kodi copes
])
def test_answers(monkeypatch, reply, alive):
    def urlopen(request, timeout):
        assert 0 < timeout <= 4
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    assert streams_module.answers("http://s/x") is alive
    if isinstance(reply, Endless):
        assert reply.closed


def test_a_server_that_says_nothing_does_not_answer(monkeypatch):
    done = threading.Event()
    monkeypatch.setattr(streams_module, "PROBE_SECONDS", 0.05)
    monkeypatch.setattr("urllib.request.urlopen",
                        lambda request, timeout: done.wait(5) and io.BytesIO())
    assert streams_module.answers("http://s/x") is False
    done.set()
