"""Client for TuneIn's OPML service (https://opml.radiotime.com)."""
import urllib.parse
from typing import List

from .errors import TuneInError
from .http import Fetch, fetch_json
from .models import Item, Profile, Shelf, Stream

OPML = "https://opml.radiotime.com/"
HOSTS = ("opml.radiotime.com", "api.tunein.com")
# Sent with every request, so they are not kept in the URLs we store.
GLOBAL_PARAMS = ("partnerId", "serial", "formats", "render", "locale", "latlon")

_KIND_BY_ITEM = {"station": "station", "show": "show", "topic": "episode"}
_KIND_BY_PREFIX = {"s": "station", "p": "show", "t": "episode"}


def _https(url: str) -> str:
    return "https://" + url[len("http://"):] if url.startswith("http://") else url


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _bool(value) -> bool:
    # TuneIn mixes real booleans with "true"/"false" strings.
    return str(value).lower() == "true"


def _without_global_params(url: str) -> str:
    parts = urllib.parse.urlsplit(_https(url))
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if k not in GLOBAL_PARAMS]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query, safe=":,")))


def _item(outline: dict) -> Item:
    guide_id = outline.get("guide_id", "")
    link_type = outline.get("type", "")
    if link_type == "text":
        kind = "text"
    else:
        kind = (_KIND_BY_ITEM.get(outline.get("item"))
                or _KIND_BY_PREFIX.get(guide_id[:1], "category"))
    playable = link_type == "audio"
    url = outline.get("URL", "")
    return Item(
        guide_id=guide_id,
        title=outline.get("text", ""),
        kind=kind,
        subtitle=outline.get("subtext", ""),
        image=_https(outline.get("image", "")),
        playable=playable,
        browse_url=_without_global_params(url) if url and not playable else "",
        premium=outline.get("key") == "unavailable",
        bitrate=_int(outline.get("bitrate")),
        start=outline.get("start", ""),
        duration=_int(outline.get("duration") or outline.get("topic_duration")),
    )


def _shelves(outlines: list, title: str = "") -> List[Shelf]:
    """Outlines with children become titled shelves; runs of loose ones share a shelf."""
    shelves: List[Shelf] = []
    loose: List[Item] = []

    def flush():
        if loose:
            shelves.append(Shelf(title, list(loose)))
            loose.clear()

    for outline in outlines:
        if "children" in outline:
            flush()
            shelves.extend(_shelves(outline["children"], outline.get("text", "")))
        elif outline.get("key") != "settings":  # a web page, not something we can browse
            loose.append(_item(outline))
    flush()
    return shelves


class TuneInClient:
    def __init__(self, serial: str, locale: str = "en", latlon: str = "",
                 fetch: Fetch = fetch_json):
        self._fetch = fetch
        self._params = {"partnerId": "RadioTime", "serial": serial,
                        "formats": "mp3,aac,ogg,hls", "render": "json"}
        if locale:
            self._params["locale"] = locale
        if latlon:
            self._params["latlon"] = latlon

    def _body(self, url: str, params: dict) -> list:
        response = self._fetch(url, dict(params, **self._params))
        head = response.get("head") if isinstance(response, dict) else None
        if not isinstance(head, dict):
            raise TuneInError("TuneIn sent an unreadable reply")
        status = str(head.get("status", ""))
        if status != "200":
            raise TuneInError(head.get("fault") or "TuneIn returned an error",
                              str(head.get("fault_code") or status))
        return response.get("body") or []

    def browse(self, category: str = "", guide_id: str = "", url: str = "") -> List[Shelf]:
        params = {}
        if url:
            parts = urllib.parse.urlsplit(url)
            if parts.scheme not in ("http", "https") or parts.netloc.lower() not in HOSTS:
                raise TuneInError("That link is not a TuneIn address")
            params = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
            url = urllib.parse.urlunsplit(("https", parts.netloc, parts.path, "", ""))
        else:
            url = OPML + "Browse.ashx"
            if category:
                params["c"] = category
            if guide_id:
                params["id"] = guide_id
        return _shelves(self._body(url, params))

    def search_opml(self, query: str) -> List[Shelf]:
        return _shelves(self._body(OPML + "Search.ashx", {"query": query}))

    def describe(self, guide_id: str) -> Profile:
        body = self._body(OPML + "Describe.ashx", {"id": guide_id})
        if not body:
            raise TuneInError("TuneIn has no details for this")
        data = body[0]
        kind = (_KIND_BY_ITEM.get(data.get("element"))
                or _KIND_BY_PREFIX.get(guide_id[:1], "category"))
        slogan = data.get("slogan") or ""
        item = Item(
            guide_id=data.get("guide_id") or guide_id,
            title=data.get("name") or data.get("title") or "",
            kind=kind,
            subtitle=slogan,
            image=_https(data.get("logo") or ""),
            playable=kind in ("station", "episode"),
            is_favorite=_bool(data.get("is_favorited")),
        )
        return Profile(
            item=item,
            description=data.get("description") or "",
            location=data.get("location") or "",
            genre=data.get("genre_name") or "",
            slogan=slogan,
            has_schedule=_bool(data.get("has_schedule")),
        )

    def schedule(self, guide_id: str) -> List[Item]:
        shelves = _shelves(self._body(OPML + "Browse.ashx", {"c": "schedule", "id": guide_id}))
        return [item for shelf in shelves for item in shelf.items]

    def tune(self, guide_id: str) -> List[Stream]:
        # Stream URLs are left as given: many stream servers only speak plain http.
        return [
            Stream(
                url=entry["url"],
                bitrate=_int(entry.get("bitrate")),
                media_type=entry.get("media_type", ""),
                reliability=_int(entry.get("reliability")),
                is_direct=_bool(entry.get("is_direct", True)),
                is_hls=_bool(entry.get("is_hls_advanced")) or entry.get("media_type") == "hls",
            )
            for entry in self._body(OPML + "Tune.ashx", {"id": guide_id})
            if entry.get("url")
        ]
