"""Client for TuneIn's two services.

The OPML one (https://opml.radiotime.com) is the dependable base. The "rich" one
(https://api.tunein.com) feeds home, search and profile pages.
"""
import urllib.parse
from typing import List, Optional, Tuple

from .errors import NetworkError, TuneInError
from .http import Fetch, fetch_json
from .models import Account, Item, NowPlaying, Profile, Shelf, Stream

OPML = "https://opml.radiotime.com/"
API = "https://api.tunein.com/"
API_HOST = "api.tunein.com"
# TuneIn hands back rich-service links under its older name.
API_ALIAS = "api.radiotime.com"
HOSTS = ("opml.radiotime.com", API_HOST, API_ALIAS)
# Sent with every request, so they are not kept in the URLs we store.
GLOBAL_PARAMS = ("partnerId", "serial", "formats", "render", "locale", "latlon")

_KIND_BY_ITEM = {"station": "station", "show": "show", "topic": "episode"}
_KIND_BY_PREFIX = {"s": "station", "p": "show", "t": "episode"}


def _str(value) -> str:
    # Replies can hold null (or worse) where text belongs.
    return value if isinstance(value, str) else ""


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _dicts(value) -> list:
    if not isinstance(value, list) or not all(isinstance(entry, dict) for entry in value):
        raise TuneInError("TuneIn sent an unreadable reply")
    return value


def _split(url: str) -> urllib.parse.SplitResult:
    """urlsplit, with the API's old host name replaced."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        raise TuneInError("That link is not a TuneIn address") from None
    if parts.netloc.lower() == API_ALIAS:
        parts = parts._replace(netloc=API_HOST)
    return parts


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
    """A link from a reply, fit to store; "" if it cannot be read."""
    try:
        parts = _split(_https(url))
    except TuneInError:
        return ""  # lose this one link, not the whole page
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if k not in GLOBAL_PARAMS]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query, safe=":,")))


def _first(sources: list, *keys: str) -> str:
    """The first text found under any of keys, trying each key in every source."""
    return next((source[key] for key in keys for source in sources
                 if _str(source.get(key))), "")


def _item(outline: dict) -> Item:
    guide_id = _str(outline.get("guide_id"))
    link_type = _str(outline.get("type"))
    if link_type == "text":
        kind = "text"
    else:
        kind = (_KIND_BY_ITEM.get(_str(outline.get("item")))
                or _KIND_BY_PREFIX.get(guide_id[:1], "category"))
    playable = link_type == "audio"
    url = _str(outline.get("URL"))
    return Item(
        guide_id=guide_id,
        title=_str(outline.get("text")),
        kind=kind,
        subtitle=_str(outline.get("subtext")),
        image=_https(_str(outline.get("image"))),
        playable=playable,
        browse_url=_without_global_params(url) if url and not playable else "",
        premium=outline.get("key") == "unavailable",
        bitrate=_int(outline.get("bitrate")),
        start=_str(outline.get("start_utc") or outline.get("start")),  # in GMT
        duration=_int(outline.get("duration") or outline.get("topic_duration")),
        is_favorite=_bool(outline.get("is_preset")),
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
            shelves.extend(_shelves(_dicts(outline["children"]), _str(outline.get("text"))))
        elif outline.get("key") != "settings":  # a web page, not something we can browse
            loose.append(_item(outline))
    flush()
    return shelves


def _rich_item(data: dict) -> Item:
    guide_id = _str(data.get("GuideId"))
    actions = _dict(data.get("Actions"))
    play = _dict(actions.get("Play"))
    content = _dict(_dict(data.get("Properties")).get("ContentInfo"))
    url = _str(_dict(actions.get("Browse")).get("Url"))
    if guide_id or actions:
        kind = _KIND_BY_PREFIX.get(guide_id[:1], "category")
    else:
        kind = "text"  # e.g. the "TOMORROW:" divider in a schedule
    return Item(
        guide_id=guide_id,
        title=_str(data.get("Title")) or _str(data.get("AccessibilityTitle")),
        kind=kind,
        subtitle=_str(data.get("Subtitle")),
        image=_https(_str(data.get("Image"))),
        playable=actions.get("Play") is not None,
        browse_url=_without_global_params(url) if url else "",
        premium=any(_bool(flag) for flag in (play.get("IsPremium"),
                                             play.get("SubscriptionRequired"),
                                             content.get("IsPremium"))),
        is_favorite=_bool(_dict(actions.get("Follow")).get("IsFollowing")),
        duration=_int(play.get("Duration")),
    )


def _rich_shelves(entries: list, title: str = "", more_url: str = "") -> List[Shelf]:
    """Containers become titled shelves; runs of loose items share a shelf."""
    shelves: List[Shelf] = []
    loose: List[Item] = []

    def flush():
        if loose:
            shelves.append(Shelf(title, list(loose), more_url))
            loose.clear()

    for entry in entries:
        if entry.get("Type") == "Container" or "Children" in entry:
            flush()
            more = _str(_dict(entry.get("ContainerNavigation")).get("Url"))
            shelves.extend(_rich_shelves(
                _dicts(entry.get("Children") or []), _str(entry.get("Title")),
                _without_global_params(more) if more else ""))
        else:
            loose.append(_rich_item(entry))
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
        return self._reply(url, params)[1]

    def _reply(self, url: str, params: dict) -> Tuple[dict, list]:
        """(head, body) of an OPML reply."""
        response = self._fetch(url, dict(params, **self._params))
        head = response.get("head") if isinstance(response, dict) else None
        if not isinstance(head, dict):
            raise TuneInError("TuneIn sent an unreadable reply")
        status = str(head.get("status", ""))
        if status != "200":
            raise TuneInError(head.get("fault") or "TuneIn returned an error",
                              str(head.get("fault_code") or status))
        return head, _dicts(response.get("body") or [])

    def _rich(self, url: str, params: Optional[dict] = None) -> dict:
        response = self._fetch(url, dict(params or {}, **self._params))
        if not isinstance(response, dict):
            raise TuneInError("TuneIn sent an unreadable reply")
        return response

    def _rich_page(self, url: str, params: Optional[dict] = None) -> List[Shelf]:
        return _rich_shelves(_dicts(self._rich(url, params).get("Items")))

    def _profile_url(self, guide_id: str) -> str:
        return API + "profiles/" + urllib.parse.quote(guide_id, safe="")

    def browse(self, category: str = "", guide_id: str = "", url: str = "") -> List[Shelf]:
        params = {}
        if url:
            parts = _split(url)
            if parts.scheme not in ("http", "https") or parts.netloc.lower() not in HOSTS:
                raise TuneInError("That link is not a TuneIn address")
            params = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
            url = urllib.parse.urlunsplit(("https", parts.netloc, parts.path, "", ""))
            if parts.netloc.lower() == API_HOST:
                return self._rich_page(url, params)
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
        kind = (_KIND_BY_ITEM.get(_str(data.get("element")))
                or _KIND_BY_PREFIX.get(guide_id[:1], "category"))
        slogan = _str(data.get("slogan"))
        item = Item(
            guide_id=_str(data.get("guide_id")) or guide_id,
            title=_str(data.get("name")) or _str(data.get("title")),
            kind=kind,
            subtitle=slogan or _str(data.get("show_title")),  # an episode has its show
            image=_https(_str(data.get("logo"))),
            playable=kind in ("station", "episode"),
            is_favorite=_bool(data.get("is_favorited")),
        )
        return Profile(
            item=item,
            description=_str(data.get("description")),
            location=_str(data.get("location")),
            genre=_str(data.get("genre_name")),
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
                url=_str(entry.get("url")),
                bitrate=_int(entry.get("bitrate")),
                media_type=_str(entry.get("media_type")),
                reliability=_int(entry.get("reliability")),
                is_direct=_bool(entry.get("is_direct", True)),
                is_hls=_bool(entry.get("is_hls_advanced")) or entry.get("media_type") == "hls",
                # What TuneIn refuses still has a URL: audio that says so.
                playable=(entry.get("key") != "unavailable"
                          and "notcompatible" not in _str(entry.get("url"))),
            )
            for entry in self._body(OPML + "Tune.ashx", {"id": guide_id})
            if _str(entry.get("url"))
        ]

    def home(self) -> List[Shelf]:
        return self._rich_page(API + "categories/home")

    def category(self, guide_id: str) -> List[Shelf]:
        return self._rich_page(API + "categories/" + urllib.parse.quote(guide_id, safe=""))

    def search(self, query: str) -> List[Shelf]:
        try:
            return self._rich_page(API + "profiles",
                                   {"fullTextSearch": "true", "query": query})
        except TuneInError:
            return self.search_opml(query)

    def profile(self, guide_id: str) -> Profile:
        try:
            data = _dict(self._rich(self._profile_url(guide_id)).get("Item"))
            item = _rich_item(data)
            if not item.title:
                raise TuneInError("TuneIn has no details for this")
        except TuneInError:
            return self.describe(guide_id)
        item.guide_id = item.guide_id or guide_id
        location = _dict(_dict(data.get("Properties")).get("Location"))
        profile = Profile(
            item=item,
            description=_str(data.get("Description")),
            location=_str(location.get("DisplayName")),
            # For shows and episodes the subtitle is just a cut-off description.
            slogan=item.subtitle if item.kind == "station" else "",
        )
        try:
            entries = _dicts(self._rich(self._profile_url(guide_id) + "/contents").get("Items"))
            profile.shelves = _rich_shelves(entries)
            profile.has_schedule = any(e.get("ContainerType") == "ScheduleCard" for e in entries)
        except TuneInError:
            pass  # the page is still worth showing without its shelves
        return profile

    def now_playing(self, guide_id: str) -> Optional[NowPlaying]:
        try:
            data = self._rich(self._profile_url(guide_id) + "/nowPlaying")
        except TuneInError:
            return None
        header = _dict(data.get("Header"))
        if not _str(header.get("Title")):
            return None
        image = (_str(_dict(data.get("Secondary")).get("Image"))
                 or _str(_dict(data.get("Primary")).get("Image")))
        return NowPlaying(_str(header.get("Title")), _str(header.get("Subtitle")),
                          _https(image))

    def claim_code(self) -> str:
        """A short code the user types at account.LINK_URL to link this device."""
        body = self._body(OPML + "Account.ashx", {"c": "claim"})
        code = _str(body[0].get("key")) if body else ""
        if not code:
            raise TuneInError("TuneIn did not send a sign-in code")
        return code

    def join(self, username: str, password: str) -> Account:
        """Link this device by password. The password is sent once and not kept.

        It goes in the (https) query string: Cloudflare, in front of TuneIn,
        answers a POST from urllib with a browser challenge instead.
        """
        self._body(OPML + "Account.ashx",
                   {"c": "join", "username": username, "password": password})
        account = self.account()
        if account is None:
            raise TuneInError("TuneIn did not sign this device in")
        account.username = account.username or username
        account.display_name = account.display_name or account.username
        return account

    def account(self) -> Optional[Account]:
        """Who this device is linked to, or None. The names may be empty."""
        try:
            head, body = self._reply(OPML + "Account.ashx", {"c": "query"})
        except TuneInError as error:
            if error.code == "validation.deviceNotAssociated":
                return None
            raise
        # No linked reply has been seen yet, so look in the likely places.
        sources = [head] + body[:1]
        # "text" is often a sentence for people to read, not anyone's name.
        sources = [{k: v for k, v in source.items()
                    if not (k == "text" and len(_str(v).split()) > 1)}
                   for source in sources]
        username = _first(sources, "username", "text", "name", "email")
        return Account(username, _first(sources, "display_name", "name", "text") or username)

    def sign_out(self) -> bool:
        """Unlink this device. False if TuneIn still has it linked."""
        try:
            self._body(OPML + "Account.ashx", {"c": "drop"})
        except NetworkError:
            raise
        except TuneInError:
            pass  # account() below says whether we are still linked
        return self.account() is None

    def favorites(self) -> List[Shelf]:
        return _shelves(self._body(OPML + "Browse.ashx", {"c": "presets"}))

    def add_favorite(self, guide_id: str) -> None:
        """Stations and shows only; TuneIn refuses episode ids."""
        self._body(OPML + "Preset.ashx", {"c": "add", "id": guide_id})

    def remove_favorite(self, guide_id: str) -> None:
        self._body(OPML + "Preset.ashx", {"c": "remove", "id": guide_id})
