import dataclasses
import json
import os

import pytest

from tunein.models import Item
from tunein.store import Store


def make(n, title=None):
    return Item(guide_id="s%d" % n, title=title or "Station %d" % n, kind="station", playable=True)


@pytest.fixture
def store(tmp_path):
    return Store(str(tmp_path))


def test_new_store_is_empty(store):
    assert store.recents() == []
    assert store.searches() == []


def test_missing_data_dir_is_created(tmp_path):
    path = tmp_path / "a" / "b"
    Store(str(path)).add_search("jazz")
    assert Store(str(path)).searches() == ["jazz"]


def test_newest_first_and_persisted(store, tmp_path):
    store.add_recent(make(1))
    store.add_recent(make(2))
    store.add_search("jazz")
    store.add_search("news")
    again = Store(str(tmp_path))
    assert again.recents() == [make(2), make(1)]
    assert again.searches() == ["news", "jazz"]


def test_recents_capped_at_50(store):
    for n in range(55):
        store.add_recent(make(n))
    assert [i.guide_id for i in store.recents()] == ["s%d" % n for n in range(54, 4, -1)]


def test_searches_capped_at_20(store):
    for n in range(25):
        store.add_search("q%d" % n)
    assert store.searches() == ["q%d" % n for n in range(24, 4, -1)]


def test_repeat_recent_moves_to_front_with_new_details(store):
    store.add_recent(make(1))
    store.add_recent(make(2))
    store.add_recent(make(1, "Renamed"))
    assert store.recents() == [make(1, "Renamed"), make(2)]


def test_repeat_search_moves_to_front_ignoring_case(store):
    store.add_search("Jazz")
    store.add_search("news")
    store.add_search("  JAZZ ")
    assert store.searches() == ["JAZZ", "news"]


def test_blank_query_ignored(store):
    store.add_search("")
    store.add_search("   ")
    assert store.searches() == []


def test_item_without_id_ignored(store):
    store.add_recent(Item(guide_id="", title="Header", kind="text"))
    assert store.recents() == []


def test_clear(store, tmp_path):
    store.add_recent(make(1))
    store.add_search("jazz")
    store.clear()
    store.clear()  # nothing left to remove
    assert Store(str(tmp_path)).recents() == []
    assert Store(str(tmp_path)).searches() == []


@pytest.mark.parametrize("content", [b"{not json", b"\xff\xfe", b'{"a": 1}', b"null", b"[" * 100000])
def test_corrupt_file_reads_as_empty_and_is_overwritten(tmp_path, content):
    (tmp_path / "recents.json").write_bytes(content)
    (tmp_path / "searches.json").write_bytes(content)
    s = Store(str(tmp_path))
    assert s.recents() == []
    assert s.searches() == []
    s.add_recent(make(1))
    s.add_search("jazz")
    assert Store(str(tmp_path)).recents() == [make(1)]
    assert Store(str(tmp_path)).searches() == ["jazz"]


def test_invalid_entries_are_skipped(tmp_path):
    good = make(1).to_dict()
    bad = [None, 5, "x", {}, {"guide_id": "s2"}, dict(good, extra=1),
           dict(good, guide_id=""), dict(good, title=None), dict(good, bitrate="128")]
    (tmp_path / "recents.json").write_text(json.dumps(bad + [good, good]))
    (tmp_path / "searches.json").write_text(json.dumps([None, 3, "  ", "jazz", "Jazz", {}]))
    s = Store(str(tmp_path))
    assert s.recents() == [make(1)]
    assert s.searches() == ["jazz"]


def test_failed_write_keeps_old_file_and_leaves_no_temp(store, tmp_path, monkeypatch):
    store.add_search("jazz")

    def fail(source, target):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        store.add_search("news")
    assert store.searches() == ["jazz"]
    assert os.listdir(str(tmp_path)) == ["searches.json"]


@pytest.mark.parametrize("name, add", [("recents.json", lambda s: s.add_recent(make(2))),
                                       ("searches.json", lambda s: s.add_search("news"))])
def test_unreadable_file_raises_and_is_not_overwritten(store, tmp_path, monkeypatch, name, add):
    store.add_recent(make(1))
    store.add_search("jazz")
    before = (tmp_path / name).read_bytes()

    def refuse(*args, **kwargs):
        raise PermissionError("not allowed")

    with monkeypatch.context() as patch:
        patch.setattr("builtins.open", refuse)
        with pytest.raises(PermissionError):
            add(store)
    assert (tmp_path / name).read_bytes() == before


def test_every_item_field_type_can_be_checked():
    # isinstance() needs real classes: postponed annotations would make these strings.
    assert all(isinstance(f.type, type) for f in dataclasses.fields(Item))
