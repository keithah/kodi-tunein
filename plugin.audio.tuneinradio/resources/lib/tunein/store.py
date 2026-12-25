"""Recently played stations and search history, kept as JSON files."""
import dataclasses
import json
import os
import tempfile
from typing import List

from .models import Item

MAX_RECENTS = 50
MAX_SEARCHES = 20


def _item(data):
    """The Item stored in data, or None if it is not a usable one."""
    try:
        item = Item.from_dict(data)
    except TypeError:  # not an object, or missing or unknown keys
        return None
    # f.type must be a class: "from __future__ import annotations" in models.py
    # would turn it into a string and break this check.
    typed = all(isinstance(getattr(item, f.name), f.type) for f in dataclasses.fields(item))
    return item if typed and item.guide_id else None


def _unique(values, key, limit):
    seen = {}
    for value in values:
        seen.setdefault(key(value), value)  # the first one is the newest
    return list(seen.values())[:limit]


class Store:
    def __init__(self, data_dir: str):
        self._dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self._recents = os.path.join(data_dir, "recents.json")
        self._searches = os.path.join(data_dir, "searches.json")

    def recents(self) -> List[Item]:
        items = (_item(data) for data in self._read(self._recents))
        return _unique((i for i in items if i), lambda i: i.guide_id, MAX_RECENTS)

    def add_recent(self, item: Item) -> None:
        if not item.guide_id:
            return
        items = _unique([item] + self.recents(), lambda i: i.guide_id, MAX_RECENTS)
        self._write(self._recents, [i.to_dict() for i in items])

    def searches(self) -> List[str]:
        queries = (q.strip() for q in self._read(self._searches) if isinstance(q, str))
        return _unique((q for q in queries if q), str.casefold, MAX_SEARCHES)

    def add_search(self, query: str) -> None:
        query = query.strip()
        if not query:
            return
        queries = _unique([query] + self.searches(), str.casefold, MAX_SEARCHES)
        self._write(self._searches, queries)

    def clear(self) -> None:
        for path in (self._recents, self._searches):
            try:
                os.remove(path)
            except FileNotFoundError:
                pass

    @staticmethod
    def _read(path: str) -> list:
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        # Any other OSError propagates: treating an unreadable file as empty would
        # let the next write wipe it.
        except (FileNotFoundError, ValueError, RecursionError):  # missing or damaged
            return []
        return data if isinstance(data, list) else []

    def _write(self, path: str, data: list) -> None:
        handle, temp = tempfile.mkstemp(dir=self._dir, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(data, out)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)
