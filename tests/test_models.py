import json

import pytest

from tunein.models import Account, Item, NowPlaying, Profile, Shelf, Stream

ITEM = Item("s1", "Ö3", "station", subtitle="sub", image="https://x/y.png", playable=True,
            browse_url="u", premium=True, is_favorite=True, bitrate=128, start="now", duration=5)
SHELF = Shelf("Top", [ITEM], more_url="more")


@pytest.mark.parametrize("model", [
    ITEM,
    SHELF,
    Profile(ITEM, "d", "l", "g", "s", True, [SHELF]),
    Stream("https://x", 128, "aac", 99, False, True, False),
    NowPlaying("t", "s", "i"),
    Account("u", "U"),
], ids=lambda m: type(m).__name__)
def test_round_trips_through_json(model):
    data = json.loads(json.dumps(model.to_dict()))
    assert type(model).from_dict(data) == model


def test_list_defaults_are_not_shared():
    first, second = Profile(ITEM), Profile(ITEM)
    first.shelves.append(SHELF)
    assert second.shelves == []
