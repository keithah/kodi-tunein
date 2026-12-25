"""Talks to the real TuneIn service: pytest -m live."""
import re
import uuid

import pytest

from tunein.api import TuneInClient
from tunein.errors import TuneInError

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def client():
    return TuneInClient(uuid.uuid4().hex)  # a throwaway device nobody has linked


def items(shelves):
    return [item for shelf in shelves for item in shelf.items]


def test_browse_root(client):
    assert items(client.browse())


def test_search_and_tune(client):
    found = items(client.search("bbc"))
    assert found
    station = next(i for i in found if i.kind == "station" and i.playable)
    assert client.tune(station.guide_id)[0].url.startswith("https://")


def test_claim_code(client):
    assert re.fullmatch(r"[A-Z0-9]{4,8}", client.claim_code())


def test_unlinked_account_and_sign_out(client):
    assert client.account() is None
    assert client.sign_out() is True


def test_join_bad_credentials(client):
    with pytest.raises(TuneInError) as e:
        client.join("nobody-" + uuid.uuid4().hex, "not-a-password")
    assert e.value.message == "Authentication failure"


def test_add_and_remove_favorite(client):
    def favorite_ids():
        return [i.guide_id for i in items(client.favorites()) if i.is_favorite]

    client.add_favorite("s32537")
    try:
        assert "s32537" in favorite_ids()
    finally:
        client.remove_favorite("s32537")
    assert "s32537" not in favorite_ids()
