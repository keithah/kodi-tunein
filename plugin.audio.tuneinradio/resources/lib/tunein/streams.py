"""Pick a stream and unwrap .pls/.m3u playlists. Stream URLs are used as TuneIn gives them."""
import re
import urllib.parse
from typing import Callable, List

from .errors import TuneInError
from .http import fetch_text
from .models import Stream

QUALITIES = ("best", "balanced", "saver")
_CAPS = {"balanced": 128, "saver": 64}  # kbps; "best" has no cap
_PLS_ENTRY = re.compile(r"\s*File\d+\s*=(.*)", re.IGNORECASE)

FetchText = Callable[[str], str]


def order_streams(streams: List[Stream], quality: str) -> List[Stream]:
    cap = _CAPS.get(quality)

    def rank(stream):
        # The cap is firm: whatever fits it comes first. If nothing does, the
        # lowest bitrate wins, however good the bigger streams look.
        if cap is not None and stream.bitrate > cap:
            return (True, stream.bitrate, not stream.is_direct, -stream.reliability)
        return (False, not stream.is_direct, -stream.reliability, -stream.bitrate)

    return sorted((s for s in streams if s.playable), key=rank)


def unwrap(url: str, fetch_text: FetchText = fetch_text) -> List[str]:
    try:
        path = urllib.parse.urlsplit(url).path.lower()
    except ValueError:
        return []
    if not path.endswith((".pls", ".m3u")):
        return [url]
    text = fetch_text(url).lstrip("\ufeff")
    if text.lstrip().startswith("<"):  # an error page, not a playlist
        return []
    lines = text.splitlines()
    if path.endswith(".pls"):
        lines = [match.group(1) for match in map(_PLS_ENTRY.match, lines) if match]
    entries = (line.strip() for line in lines)
    # Comments, blank lines and anything that is not a web address drop out here.
    return [e for e in entries if e.lower().startswith(("http://", "https://"))]


def resolve(streams: List[Stream], quality: str, fetch_text: FetchText = fetch_text) -> str:
    for stream in order_streams(streams, quality):
        try:
            entries = unwrap(stream.url, fetch_text)
        except TuneInError:
            continue
        if entries:
            return entries[0]
    raise TuneInError("No playable stream")
