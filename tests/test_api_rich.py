import copy

import pytest

from tunein.api import TuneInClient
from tunein.errors import NetworkError, TuneInError
from test_api_opml import Call, fixture_name, load

API = "https://api.tunein.com/"


def rich_fixture(url):
    path = url[len(API):]
    if path == "profiles":
        return "api_search_kexp.json"
    if path == "profiles/s32537/contents":
        return "api_profile_contents_s32537.json"
    if path == "profiles/s32537/nowPlaying":
        return "api_now_playing_s32537.json"
    if path == "profiles/s32537":
        return "api_profile_s32537.json"
    if path == "categories/home":
        return "api_home.json"
    return "api_category_music.json"


def make_client(calls=None, failing=lambda url: False):
    """A client served from fixtures; URLs for which `failing` is true raise."""
    def fetch(url, params):
        if calls is not None:
            calls.append(Call(url, params))
        if failing(url):
            raise NetworkError("Server error (HTTP 500)", "500")
        if url.startswith(API):
            return load(rich_fixture(url))
        return load(fixture_name(url, params))

    return TuneInClient("test-serial", fetch=fetch)


@pytest.fixture
def calls():
    return []


@pytest.fixture
def client(calls):
    return make_client(calls)


@pytest.fixture
def client_failing_api(calls):
    return make_client(calls, failing=lambda url: url.startswith(API))


def replying(response):
    return TuneInClient("test-serial", fetch=lambda url, params: copy.deepcopy(response))


def everything(shelves):
    return [item for shelf in shelves for item in shelf.items]


def test_home_shelves(client, calls):
    shelves = client.home()
    assert calls[-1].url == API + "categories/home"
    assert calls[-1].params["serial"] == "test-serial" and calls[-1].params["partnerId"] == "RadioTime"
    assert shelves[0].title == "Hear The Holidays" and len(shelves[0].items) == 14
    assert all(i.image.startswith("https://") for i in shelves[0].items)
    first = shelves[0].items[0]
    assert (first.guide_id, first.kind, first.title, first.playable) == (
        "s249952", "station", "Holiday Hits", True)
    assert first.subtitle and not first.premium and not first.is_favorite


def test_kinds_and_browse_urls(client):
    items = everything(client.home())
    assert {i.kind for i in items if i.guide_id.startswith("p")} == {"show"}
    category = next(i for i in items if i.guide_id.startswith("c"))
    assert category.kind == "category" and not category.playable
    assert category.browse_url.startswith(API + "categories/" + category.guide_id)
    assert not any(k in category.browse_url for k in ("serial", "partnerId", "formats", "locale"))


def test_browse_url_from_rich_item_is_browsed_as_rich(client, calls):
    item = next(i for i in everything(client.home()) if i.browse_url)
    shelves = client.browse(url=item.browse_url)
    assert calls[-1].url == API + "categories/" + item.guide_id
    assert calls[-1].params["serial"] == "test-serial" and "itemToken" in calls[-1].params
    assert everything(shelves)


def test_radiotime_api_host_is_rewritten(client, calls):
    client.browse(url="http://api.radiotime.com/categories/music?serial=other")
    assert calls[-1].url == API + "categories/music"
    assert calls[-1].params["serial"] == "test-serial"


def test_a_category_page(client, calls):
    shelves = client.browse(url=API + "categories/music")
    assert calls[-1].url == API + "categories/music"
    assert shelves[0].title == "" and shelves[0].items  # a container with no title
    assert shelves[1].title == "TuneIn Exclusive Music Stations"
    assert shelves[1].more_url.startswith(API + "categories/c100001626?")
    assert "serial" not in shelves[1].more_url


def test_guide_id_cannot_change_the_path(client, calls):
    client.now_playing("../x?y")
    assert calls[-1].url == API + "profiles/..%2Fx%3Fy/nowPlaying"


def test_search_groups_by_container(client, calls):
    shelves = client.search("kexp")
    assert calls[-1].url == API + "profiles"
    assert (calls[-1].params["query"], calls[-1].params["fullTextSearch"]) == ("kexp", "true")
    assert [s.title for s in shelves] == ["Browse", "Stations", "Shows", "Podcasts", "Episodes"]
    assert any(i.guide_id == "s32537" and i.playable for i in everything(shelves))
    episode = next(i for i in everything(shelves) if i.kind == "episode")
    assert episode.playable and episode.duration > 0


def test_search_falls_back_to_opml_on_error(client_failing_api, calls):
    assert client_failing_api.search("kexp")[0].items
    assert calls[-1].url.endswith("Search.ashx")


def test_premium_and_favorite_flags():
    def leaf(guide_id, **extra):
        return dict({"GuideId": guide_id, "Title": "X"}, **extra)

    shelves = replying({"Items": [
        leaf("s1", Actions={"Play": {"SubscriptionRequired": True}}),
        leaf("s2", Properties={"ContentInfo": {"IsPremium": True}}),
        leaf("s3", Actions={"Follow": {"IsFollowing": True}}),
    ]}).home()
    assert [(i.premium, i.is_favorite) for i in shelves[0].items] == [
        (True, False), (True, False), (False, True)]


def test_profile_has_description_and_shelves(client):
    p = client.profile("s32537")
    assert p.item.title == "KEXP" and p.description.startswith("KEXP is a nonprofit")
    assert p.item.playable and p.location == "Seattle-Tacoma, WA"
    assert p.slogan == "Where the music matters" and p.has_schedule
    assert [s.title for s in p.shelves] == ["Stations", "", "Shows"]
    assert p.shelves[1].items[0].kind == "text"  # the "TOMORROW:" divider


def test_profile_survives_a_failing_contents_page():
    p = make_client(failing=lambda url: url.endswith("/contents")).profile("s32537")
    assert p.item.title == "KEXP" and p.shelves == [] and not p.has_schedule


def test_profile_falls_back_to_describe(client_failing_api):
    p = client_failing_api.profile("s32537")
    assert p.item.title == "KEXP" and p.location == "Seattle-Tacoma, WA"


def test_now_playing(client):
    np = client.now_playing("s32537")
    assert np.title == "KEXP" and np.subtitle == "Variety Mix w/ Rotating Hosts"
    assert np.image == "https://cdn-profiles.tunein.com/s32537/images/logod.png?t=3"


def test_now_playing_image_falls_back_to_primary():
    np = replying({"Header": {"Title": "T"}, "Primary": {"Image": "http://x/p.png"},
                   "Secondary": None}).now_playing("s1")
    assert (np.title, np.subtitle, np.image) == ("T", "", "https://x/p.png")


def test_now_playing_none_on_error(client_failing_api):
    assert client_failing_api.now_playing("s32537") is None


@pytest.mark.parametrize("response", [[], {}, {"Header": None}, {"Header": {"Title": None}}, "x"])
def test_now_playing_none_on_unreadable_reply(response):
    assert replying(response).now_playing("s1") is None


@pytest.mark.parametrize("response", [
    [], "x", {}, {"Items": "x"}, {"Items": ["x"]}, {"Items": [{"Children": "x"}]},
    {"Items": [{"Type": "Container", "Children": [None]}]},
])
def test_malformed_rich_reply_raises_tunein_error(response):
    with pytest.raises(TuneInError):
        replying(response).home()


def test_null_fields_in_rich_reply_are_tolerated():
    nulls = dict.fromkeys(["GuideId", "Title", "Subtitle", "Image", "Actions", "Properties"])
    [shelf] = replying({"Items": [nulls]}).home()
    assert (shelf.items[0].title, shelf.items[0].image, shelf.items[0].kind) == ("", "", "text")


def test_null_fields_in_opml_reply_are_tolerated():
    nulls = dict.fromkeys(["element", "type", "text", "guide_id", "subtext", "image", "URL", "item"])
    [shelf] = replying({"head": {"status": "200"}, "body": [nulls]}).browse()
    assert (shelf.items[0].guide_id, shelf.items[0].image) == ("", "")


@pytest.mark.parametrize("body", ["x", {"a": 1}, ["x"], [None], [{"children": "x"}],
                                  [{"children": [1]}]])
def test_malformed_opml_body_raises_tunein_error(body):
    client = replying({"head": {"status": "200"}, "body": body})
    for method in (client.browse, lambda: client.describe("s1"), lambda: client.tune("s1")):
        try:
            method()
        except TuneInError:
            pass  # anything else, such as AttributeError, fails the test
    with pytest.raises(TuneInError):
        client.browse()


def test_bad_url_in_browse_raises_tunein_error(client):
    with pytest.raises(TuneInError):
        client.browse(url="http://[")


def test_bad_url_in_reply_drops_only_that_link():
    bad = {"Url": "http://["}
    [shelf] = replying({"Items": [
        {"Type": "Container", "Title": "T", "ContainerNavigation": bad, "Children": [
            {"GuideId": "c1", "Title": "A", "Actions": {"Browse": bad}}]},
    ]}).home()
    assert (shelf.title, shelf.more_url) == ("T", "")
    assert (shelf.items[0].title, shelf.items[0].browse_url) == ("A", "")


def test_bad_url_in_opml_reply_drops_only_that_link():
    link = {"type": "link", "text": "A", "guide_id": "c1", "URL": "http://["}
    [shelf] = replying({"head": {"status": "200"}, "body": [link]}).browse()
    assert (shelf.items[0].title, shelf.items[0].browse_url) == ("A", "")


@pytest.mark.parametrize("play", [None, "absent"])
def test_rich_item_without_a_play_action_is_not_playable(play):
    actions = {"Browse": {}} if play == "absent" else {"Play": play}
    [shelf] = replying({"Items": [{"GuideId": "s1", "Actions": actions}]}).home()
    assert not shelf.items[0].playable


def test_describe_coerces_non_text_fields():
    data = {"element": "station", "guide_id": "s1", "name": 5, "title": ["x"], "slogan": {"a": 1},
            "description": 7, "location": [], "genre_name": True}
    p = replying({"head": {"status": "200"}, "body": [data]}).describe("s1")
    assert (p.item.title, p.item.subtitle, p.slogan, p.description, p.location, p.genre) == (
        "", "", "", "", "", "")


def test_opml_local_groups_playable_stations(client):
    shelves = client.browse(category="local")
    assert [s.title for s in shelves] == ["FM", "AM", "Internet Only"]
    assert all(i.kind == "station" and i.playable for i in everything(shelves))
    assert [len(s.items) for s in shelves] == [3, 3, 3]
