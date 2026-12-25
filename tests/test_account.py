import os
import re
import stat

import pytest

from tunein.account import LINK_URL, load_or_create_serial, rotate_serial
from tunein.api import TuneInClient
from tunein.errors import NetworkError, TuneInError
from tunein.models import Account
from test_api_opml import load

BASE = "https://opml.radiotime.com/"
ZERO_SERIAL = "0" * 32

UNLINKED = "opml_account_query_unlinked.json"
# SYNTHETIC: hand-made. Nobody has linked a real account yet, so the shape of
# TuneIn's reply for a linked device is unknown.
LINKED = "opml_account_query_linked.json"


@pytest.fixture
def calls():
    return []


def make_client(calls, query=UNLINKED, presets="opml_presets_empty.json", join="opml_account_join_bad.json"):
    """A client served from fixtures that records (url, params) per call."""
    def fetch(url, params):
        calls.append((url, params))
        if url.endswith("Preset.ashx"):
            return load("opml_preset_change.json")
        if url.endswith("Browse.ashx"):
            return load(presets)
        command = params["c"]
        return load({"claim": "opml_account_claim.json", "query": query,
                     "join": join, "drop": "opml_account_drop.json"}[command])

    return TuneInClient("test-serial", fetch=fetch)


@pytest.fixture
def client(calls):
    return make_client(calls)


@pytest.fixture
def client_linked(calls):
    return make_client(calls, query=LINKED, join="opml_preset_change.json")


@pytest.fixture
def client_with_presets(calls):
    return make_client(calls, presets="opml_presets.json")


def replying(response):
    return TuneInClient("test-serial", fetch=lambda url, params: response)


def test_serial_is_created_once(tmp_path):
    a = load_or_create_serial(str(tmp_path))
    assert re.fullmatch(r"[0-9a-f]{32}", a)
    assert load_or_create_serial(str(tmp_path)) == a
    assert (tmp_path / "serial").read_text() == a


def test_serial_directory_is_created_and_file_is_private(tmp_path):
    data_dir = tmp_path / "profile" / "addon_data"
    load_or_create_serial(str(data_dir))
    assert stat.S_IMODE(os.stat(data_dir / "serial").st_mode) == 0o600
    assert os.listdir(data_dir) == ["serial"]


@pytest.mark.parametrize("content", [b"\x00\x00", b"", b"\xff\xfe junk", b"abc123", b"g" * 32])
def test_corrupt_serial_file_is_regenerated(tmp_path, content):
    (tmp_path / "serial").write_bytes(content)
    serial = load_or_create_serial(str(tmp_path))
    assert re.fullmatch(r"[0-9a-f]{32}", serial)
    assert load_or_create_serial(str(tmp_path)) == serial


def test_rotate_serial_replaces_the_stored_one(tmp_path):
    old = load_or_create_serial(str(tmp_path))
    new = rotate_serial(str(tmp_path))
    assert re.fullmatch(r"[0-9a-f]{32}", new) and new != old
    assert load_or_create_serial(str(tmp_path)) == new


def test_link_url():
    assert LINK_URL == "tunein.com/devices"


def test_claim_code(client, calls):
    assert re.fullmatch(r"[A-Z0-9]{4,8}", client.claim_code())
    url, params = calls[-1]
    assert url == BASE + "Account.ashx" and params["c"] == "claim"


@pytest.mark.parametrize("body", [[], [{"type": "text", "text": "x"}], [{"key": None}]])
def test_claim_without_a_code_raises(body):
    with pytest.raises(TuneInError):
        replying({"head": {"status": "200"}, "body": body}).claim_code()


def test_account_none_when_not_associated(client, calls):
    assert client.account() is None
    assert calls[-1][1]["c"] == "query"


def test_account_linked(client_linked):
    assert client_linked.account() == Account("example-listener", "example-listener")


@pytest.mark.parametrize("head, body, expected", [
    ({"username": "u", "name": "N"}, [], Account("u", "N")),
    ({"email": "e@example.com"}, [{"text": "t"}], Account("t", "t")),
    ({}, [{"email": "e@example.com", "display_name": "D"}], Account("e@example.com", "D")),
    ({"username": None}, [{"username": "u"}], Account("u", "u")),
    ({}, [], Account("", "")),  # linked, but nothing we recognise: still signed in
])
def test_account_reads_likely_name_fields(head, body, expected):
    reply = {"head": dict(head, status="200"), "body": body}
    assert replying(reply).account() == expected


def test_account_other_faults_are_not_signed_out():
    with pytest.raises(TuneInError):
        replying({"head": {"status": "500", "fault": "Oops"}}).account()


def test_join_bad_credentials(client):
    with pytest.raises(TuneInError) as e:
        client.join("x", "y")
    assert e.value.message == "Authentication failure" and e.value.code == "403"


def test_join_returns_the_linked_account(client_linked):
    assert client_linked.join("someone", "pw").username == "example-listener"


def test_join_falls_back_to_the_typed_username():
    reply = {"head": {"status": "200"}, "body": []}
    assert replying(reply).join("someone", "pw") == Account("someone", "someone")


def test_join_fails_if_the_device_is_still_not_linked(calls):
    client = make_client(calls, join="opml_preset_change.json")
    with pytest.raises(TuneInError):
        client.join("x", "y")


def test_join_sends_password_only_in_that_call(client_linked, calls):
    client_linked.join("someone", "s3cret")
    client_linked.account()
    client_linked.favorites()
    url, params = calls[0]
    assert url == BASE + "Account.ashx" and params["c"] == "join"
    assert (params["username"], params["password"]) == ("someone", "s3cret")
    assert len(calls) == 4
    assert not any("password" in p or "s3cret" in repr(p) for _, p in calls[1:])
    assert "s3cret" not in repr(vars(client_linked))


def test_sign_out(client, calls):
    assert client.sign_out() is True
    assert [p["c"] for _, p in calls] == ["drop", "query"]


def test_sign_out_false_when_still_linked(client_linked):
    assert client_linked.sign_out() is False


def test_sign_out_false_when_drop_is_refused():
    def fetch(url, params):
        if params["c"] == "drop":
            return {"head": {"status": "400", "fault": "Invalid action"}}
        return load(LINKED)

    assert TuneInClient("test-serial", fetch=fetch).sign_out() is False


def test_sign_out_reports_network_trouble():
    def fetch(url, params):
        raise NetworkError("Could not connect. Check your network.")

    with pytest.raises(NetworkError):
        TuneInClient("test-serial", fetch=fetch).sign_out()


def test_favorites_empty_state(client, calls):
    item = client.favorites()[0].items[0]
    assert item.kind == "text" and item.title == "No Favorites available"
    assert not item.playable and not item.is_favorite
    url, params = calls[-1]
    assert url == BASE + "Browse.ashx" and params["c"] == "presets"


def test_favorites_marks_items(client_with_presets):
    shelves = client_with_presets.favorites()
    assert [s.title for s in shelves] == ["Shows (1)", "Stations (1)"]
    assert shelves[0].items[0].is_favorite
    items = [i for s in shelves for i in s.items]
    assert [(i.guide_id, i.kind, i.playable, i.is_favorite) for i in items] == [
        ("p1360631", "show", False, True), ("s32537", "station", True, True)]
    # TuneIn echoes the serial in these links; we must not keep it.
    assert ZERO_SERIAL in str(load("opml_presets.json"))
    assert ZERO_SERIAL not in str([i.to_dict() for i in items])


def test_add_and_remove_favorite_params(client, calls):
    client.add_favorite("s32537")
    client.remove_favorite("p17")
    assert [(u, p["c"], p["id"], p["serial"]) for u, p in calls] == [
        (BASE + "Preset.ashx", "add", "s32537", "test-serial"),
        (BASE + "Preset.ashx", "remove", "p17", "test-serial")]


def test_refused_favorite_raises():
    reply = {"head": {"status": "400", "fault": "Required parameter 'id' not provided"}}
    with pytest.raises(TuneInError):
        replying(reply).add_favorite("t1")


@pytest.mark.parametrize("body", [
    [{"type": "text", "text": "This device is now associated with your account."}],
    [],
])
def test_join_keeps_the_typed_username_over_a_sentence(body):
    reply = {"head": {"status": "200"}, "body": body}
    assert replying(reply).join("someone", "pw") == Account("someone", "someone")


def test_linked_fixture_says_it_is_synthetic():
    assert "SYNTHETIC" in load(LINKED)["head"]["note"]
