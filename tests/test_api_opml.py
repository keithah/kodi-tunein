import json
from collections import namedtuple
from pathlib import Path

import pytest

from tunein.api import TuneInClient
from tunein.errors import TuneInError
from tunein.streams import resolve

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BASE = "https://opml.radiotime.com/"
Call = namedtuple("Call", "url params")


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def fixture_name(url, params):
    endpoint = url.rsplit("/", 1)[-1]
    if endpoint == "Search.ashx":
        return "opml_search_kexp.json"
    if endpoint == "Describe.ashx":
        return "opml_describe_s32537.json"
    if endpoint == "Tune.ashx":
        return "opml_tune_s32537.json"
    if params.get("c") == "schedule":
        return "opml_schedule_s32537.json"
    return "opml_%s.json" % params.get("c", "root")


@pytest.fixture
def calls():
    return []


@pytest.fixture
def client(calls):
    def fetch(url, params):
        calls.append(Call(url, params))
        return load(fixture_name(url, params))

    return TuneInClient("test-serial", fetch=fetch)


def client_with(response):
    return TuneInClient("test-serial", fetch=lambda url, params: response)


def body(*outlines):
    return client_with({"head": {"status": "200"}, "body": list(outlines)})


def test_every_request_carries_global_params(client, calls):
    client.browse()
    client.search_opml("kexp")
    client.describe("s32537")
    client.schedule("s32537")
    client.tune("s32537")
    assert len(calls) == 5
    for call in calls:
        p = call.params
        assert (p["partnerId"], p["render"], p["formats"], p["serial"]) == (
            "RadioTime", "json", "mp3,aac,ogg,hls", "test-serial")
        assert p["locale"] == "en" and "latlon" not in p


def test_latlon_and_locale_are_sent_when_set(calls):
    def fetch(url, params):
        calls.append(Call(url, params))
        return load("opml_root.json")

    TuneInClient("test-serial", locale="de", latlon="47.6,-122.3", fetch=fetch).browse()
    assert (calls[-1].params["locale"], calls[-1].params["latlon"]) == ("de", "47.6,-122.3")


def test_endpoints(client, calls):
    client.browse(guide_id="c57940")
    assert calls[-1].url == BASE + "Browse.ashx" and calls[-1].params["id"] == "c57940"
    client.schedule("s32537")
    assert calls[-1].url == BASE + "Browse.ashx"
    assert (calls[-1].params["c"], calls[-1].params["id"]) == ("schedule", "s32537")
    client.describe("s32537")
    assert calls[-1].url == BASE + "Describe.ashx" and calls[-1].params["id"] == "s32537"
    client.tune("s32537")
    assert calls[-1].url == BASE + "Tune.ashx" and calls[-1].params["id"] == "s32537"


def test_root_browse_is_one_untitled_shelf_of_categories(client):
    [shelf] = client.browse()
    assert shelf.title == "" and shelf.items[0].title == "Local Radio"
    assert shelf.items[0].kind == "category" and not shelf.items[0].playable
    assert shelf.items[0].browse_url.startswith("https://opml.radiotime.com/Browse.ashx")


def test_root_omits_the_web_settings_link(client):
    [shelf] = client.browse()
    assert "Settings" not in [i.title for i in shelf.items]


def test_browse_url_does_not_keep_the_serial_or_other_global_params(client):
    [shelf] = client.browse()
    assert shelf.items[1].browse_url == "https://opml.radiotime.com/Browse.ashx?c=music"


def test_children_become_titled_shelves(client):
    shelves = client.browse(category="podcast")
    assert shelves[0].title == "Music" and shelves[0].items


def test_loose_outlines_and_groups_keep_their_order():
    link = {"element": "outline", "type": "link", "text": "A", "guide_id": "c1"}
    group = {"element": "outline", "text": "G", "children": [dict(link, text="B")]}
    shelves = body(link, group, dict(link, text="C")).browse()
    assert [(s.title, [i.title for i in s.items]) for s in shelves] == [
        ("", ["A"]), ("G", ["B"]), ("", ["C"])]


def test_text_outline_is_empty_state_not_playable(client):
    [shelf] = client.browse(category="empty")
    assert [i.kind for i in shelf.items] == ["text"] and not shelf.items[0].playable


def test_station_outline(client):
    item = client.search_opml("kexp")[0].items[0]
    assert item.kind == "station" and item.playable and item.guide_id.startswith("s")
    assert item.image.startswith("https://")
    assert item.bitrate == 160 and item.subtitle == "Variety Mix w/ Rotating Hosts"
    assert item.browse_url == "" and not item.premium


def test_show_and_episode_outlines(client):
    items = client.search_opml("kexp")[0].items
    show = next(i for i in items if i.kind == "show")
    assert not show.playable
    assert show.browse_url.startswith("https://opml.radiotime.com/Tune.ashx?")
    assert "c=pbrowse" in show.browse_url and "serial" not in show.browse_url
    episode = next(i for i in items if i.kind == "episode")
    assert episode.playable and episode.guide_id.startswith("t") and episode.duration > 0


def test_unavailable_is_not_the_same_as_premium():
    station = {"element": "outline", "type": "audio", "item": "station", "text": "X",
               "guide_id": "s1", "key": "unavailable"}
    item = body(station).browse()[0].items[0]
    assert item.unavailable and not item.premium  # it may as well be the region


def test_search_encodes_non_ascii(client, calls):
    client.search_opml("Ö3 rock & roll")
    assert calls[-1].params["query"] == "Ö3 rock & roll"


def test_describe(client):
    p = client.describe("s32537")
    assert p.item.title == "KEXP" and p.location == "Seattle-Tacoma, WA" and p.has_schedule
    assert p.item.kind == "station" and p.item.playable and p.item.guide_id == "s32537"
    assert p.genre == "College Radio" and p.slogan == "Where the music matters"
    assert p.description.startswith("KEXP is a nonprofit")
    assert p.item.image.startswith("https://") and not p.item.is_favorite


def test_describe_with_nothing_raises_tunein_error():
    with pytest.raises(TuneInError):
        body().describe("s0")


def test_schedule_items_have_start_and_duration(client):
    s = client.schedule("s32537")
    assert s[0].kind == "show" and s[0].start and s[0].duration == 10800


def test_tune_returns_streams(client):
    s = client.tune("s32537")
    assert s[0].url.startswith("https://") and s[0].bitrate == 160 and s[0].media_type == "aac"
    assert s[0].reliability == 100 and s[0].is_direct and not s[0].is_hls and s[0].playable


def test_tune_keeps_third_party_http_streams_and_flags_hls():
    [s] = body({"element": "audio", "url": "http://radio.example/live.m3u8",
                "media_type": "hls", "is_direct": False}).tune("s1")
    assert s.url == "http://radio.example/live.m3u8" and s.is_hls and not s.is_direct


def test_fault_raises_tunein_error():
    client = client_with({"head": {"status": "403", "fault": "Authentication failure"}, "body": []})
    with pytest.raises(TuneInError) as e:
        client.browse()
    assert e.value.message == "Authentication failure" and e.value.code == "403"


@pytest.mark.parametrize("response", [[], {}, {"head": None}, "nope"])
def test_unexpected_shape_raises_tunein_error(response):
    with pytest.raises(TuneInError):
        client_with(response).browse()


def test_browse_url_reapplies_global_params(client, calls):
    client.browse(url="http://opml.radiotime.com/Browse.ashx?c=music&serial=other&filter=p:topic")
    assert calls[-1].url == BASE + "Browse.ashx"
    p = calls[-1].params
    assert (p["c"], p["filter"], p["serial"], p["render"]) == (
        "music", "p:topic", "test-serial", "json")


@pytest.mark.parametrize("url", [
    "https://evil.example/Browse.ashx",
    "https://opml.radiotime.com.evil.example/Browse.ashx",
    "https://opml.radiotime.com@evil.example/Browse.ashx",
    "file://opml.radiotime.com/etc/passwd",
])
def test_browse_url_rejects_foreign_host(client, calls, url):
    with pytest.raises(TuneInError):
        client.browse(url=url)
    assert not calls


@pytest.mark.parametrize("bad", [None, 7, ["s1"], ""])
def test_describe_ignores_a_guide_id_that_is_not_text(bad):
    client = body({"element": "station", "name": "N", "guide_id": bad})
    assert client.describe("s32537").item.guide_id == "s32537"


@pytest.mark.parametrize("element", [
    {"url": "https://cdn-cms.tunein.com/service/Audio/notcompatible.enUS.mp3",
     "key": "unavailable"},
    {"url": "https://cdn-cms.tunein.com/service/Audio/notcompatible.enUS.mp3"},
    {"url": "http://s/sorry.mp3", "key": "unavailable"},
])
def test_unavailable_streams_are_not_playable(element):
    streams = body(dict(element, element="audio", bitrate="128")).tune("s1")
    assert [s.playable for s in streams] == [False]
    with pytest.raises(TuneInError) as error:
        resolve(streams, "best")
    assert error.value.code == "unavailable"


def test_schedule_times_are_gmt_whatever_zone_tunein_answers_in():
    """It answers some devices in their own zone, and says so only in "tz"."""
    body = [{"text": "Show", "guide_id": "p1", "start": "2026-12-25T01:00:00",
             "start_utc": "2026-12-25T09:00:00", "tz": "Pacific"}]
    client = TuneInClient("serial", fetch=lambda url, params: {"head": {"status": "200"},
                                                               "body": body})
    assert client.schedule("s1")[0].start == "2026-12-25T09:00:00"
