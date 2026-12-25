import json

import pytest

from tunein.models import Account, Item, NowPlaying, Profile, Shelf, Stream

ITEM = Item("s1", "Ö3", "station", subtitle="sub", image="https://x/y.png", playable=True,
            browse_url="u", premium=True, is_favorite=True, bitrate=128, start="now", duration=5,
            unavailable=True)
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


def test_a_shows_times_are_local(pacific_time):
    show = Item("p1", "Show", "show", start="2026-12-25T03:00:00", duration=5400)
    start, end = show.times()
    assert (start.strftime("%d %H:%M"), end.strftime("%d %H:%M")) == ("24 19:00", "24 20:30")


@pytest.mark.parametrize("start", ["", "soon", "0001-01-01T00:00:00"])
def test_a_start_that_makes_no_sense_gives_no_times(start, pacific_time):
    assert Item("p1", "Show", "show", start=start).times() is None
