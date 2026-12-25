import http.client
import io
import socket
import threading
import urllib.error

import pytest

from tunein.errors import NetworkError, TuneInError
from tunein.http import fetch_json, fetch_text, within

URL = "https://opml.radiotime.com/Search.ashx"


def fake_urlopen(monkeypatch, body=b"{}", error=None):
    seen = []

    def urlopen(request, timeout=None):
        seen.append((request.full_url, timeout))
        if error:
            raise error
        return io.BytesIO(body)

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return seen


@pytest.mark.parametrize("error", [
    socket.timeout("timed out"),
    urllib.error.URLError("no route"),
    ConnectionResetError(),
])
def test_timeout_becomes_network_error(monkeypatch, error):
    fake_urlopen(monkeypatch, error=error)
    with pytest.raises(NetworkError):
        fetch_json(URL, {})


def test_http_500_becomes_network_error(monkeypatch):
    fake_urlopen(monkeypatch, error=urllib.error.HTTPError(URL, 500, "Server Error", {}, None))
    with pytest.raises(NetworkError) as e:
        fetch_json(URL, {"serial": "secret-serial"})
    assert e.value.code == "500" and "secret-serial" not in e.value.message


def test_non_json_body_becomes_tunein_error(monkeypatch):
    fake_urlopen(monkeypatch, body=b"<html>oops</html>")
    with pytest.raises(TuneInError) as e:
        fetch_json(URL, {})
    assert not isinstance(e.value, NetworkError)


def test_query_is_utf8_percent_encoded(monkeypatch):
    seen = fake_urlopen(monkeypatch)
    assert fetch_json(URL, {"query": "Ö3"}, timeout=3.0) == {}
    assert seen == [(URL + "?query=%C3%963", 3.0)]


def test_fetch_text_decodes_body(monkeypatch):
    fake_urlopen(monkeypatch, body="#EXTM3U\nÖ3".encode("utf-8"))
    assert fetch_text("http://radio.example/a.m3u") == "#EXTM3U\nÖ3"


def test_fetch_text_stops_reading_an_endless_body(monkeypatch):
    fake_urlopen(monkeypatch, body=b"a" * (3 * 1024 * 1024))
    assert len(fetch_text("http://radio.example/live")) == 64 * 1024


def test_fetch_text_refuses_non_web_urls(monkeypatch):
    seen = fake_urlopen(monkeypatch)
    with pytest.raises(TuneInError):
        fetch_text("file:///etc/passwd")
    assert not seen


def test_chunked_reply_is_read_cleanly(monkeypatch):
    # TuneIn replies are chunked; a real HTTPResponse is needed to decode them.
    wire = (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
            b'9\r\n{"a": 1} \r\n0\r\n\r\n')

    class Socket:
        def makefile(self, mode):
            return io.BytesIO(wire)

    def urlopen(request, timeout=None):
        response = http.client.HTTPResponse(Socket())
        response.begin()
        return response

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    assert fetch_json(URL, {}) == {"a": 1}


@pytest.mark.parametrize("fetch", [lambda url: fetch_text(url), lambda url: fetch_json(url, {})])
def test_malformed_url_raises_tunein_error(fetch):
    with pytest.raises(TuneInError):
        fetch("http://[")


def test_within_passes_on_what_the_work_gives_or_raises():
    assert within(5, lambda: 7) == 7
    with pytest.raises(TuneInError) as e:
        within(5, lambda: fetch_text("file:///etc/passwd"))
    assert not isinstance(e.value, NetworkError)


def test_within_does_not_wait_for_slow_work():
    done = threading.Event()
    with pytest.raises(NetworkError):
        within(0.05, lambda: done.wait(5))
    assert not done.is_set()
    done.set()


def test_fetch_text_gives_up_on_a_live_stream(monkeypatch):
    """Such a server keeps sending, so no single read ever times out."""
    now = [0.0]

    class Radio(io.BytesIO):
        def read1(self, size=-1):
            now[0] += 1
            return b"a"

        def read(self, size=-1):
            raise AssertionError("waits for all of it")

    monkeypatch.setattr("tunein.http.time.monotonic", lambda: now[0])
    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: Radio())
    with pytest.raises(NetworkError):
        fetch_text("http://radio.example/a.m3u")
    assert now[0] < 10
