"""Pick a stream and unwrap .pls/.m3u playlists. Stream URLs are used as TuneIn gives them."""
import dataclasses
import http.client
import itertools
import re
import time
import urllib.parse
import urllib.request
from typing import Callable, Iterator, List, Optional

from .errors import NetworkError, TuneInError
from .http import fetch_text, within
from .models import Stream

QUALITIES = ("best", "balanced", "saver")
_CAPS = {"balanced": 128, "saver": 64}  # kbps; "best" has no cap
_PLS_ENTRY = re.compile(r"\s*File\d+\s*=(.*)", re.IGNORECASE)

PROBE_SECONDS = 4  # the longest to wait for a stream server to answer
PROBING_SECONDS = 10  # for all of them together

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


def _is_web(url: str) -> bool:
    return url.lower().startswith(("http://", "https://"))


def unwrap(url: str, fetch_text: FetchText = fetch_text) -> List[str]:
    """The addresses behind url. Only web addresses: TuneIn has no other kind, and Kodi
    would open a local file just as well."""
    try:
        path = urllib.parse.urlsplit(url).path.lower()
    except ValueError:
        return []
    if not _is_web(url):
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
    return [e for e in entries if _is_web(e)]


def candidates(streams: List[Stream], quality: str,
               fetch_text: FetchText = fetch_text) -> Iterator[Stream]:
    """Every address to try, the best first; playlists are read as they are reached.

    Raises TuneInError if there is none.
    """
    seen = set()
    for stream in order_streams(streams, quality):
        try:
            entries = unwrap(stream.url, fetch_text)
        except TuneInError:
            continue
        for url in entries:
            if url not in seen:
                seen.add(url)
                yield dataclasses.replace(stream, url=url)
    if streams and not any(stream.playable for stream in streams):
        raise TuneInError("TuneIn says this is not available here", "unavailable")
    if not seen:
        raise TuneInError("No playable stream")


def resolve(streams: List[Stream], quality: str, fetch_text: FetchText = fetch_text) -> str:
    """The first address, whether it works or not."""
    return next(candidates(streams, quality, fetch_text)).url


def answers(url: str) -> bool:
    """Whether a stream server is there and has this. Reads nothing of the stream."""
    def ask() -> bool:
        # Some servers turn Python's own name away.
        request = urllib.request.Request(url, headers={"User-Agent": "Kodi"})
        try:
            with urllib.request.urlopen(request, timeout=PROBE_SECONDS):
                return True
        except (OSError, ValueError):  # refused, timed out, an HTTP error, a bad address
            return False
        except http.client.HTTPException:  # "ICY 200 OK", which Kodi understands
            return True

    try:
        return within(PROBE_SECONDS, ask)
    except NetworkError:
        return False


def working(streams: List[Stream], quality: str, fetch_text: FetchText = fetch_text,
            probe: Optional[Callable[[str], bool]] = None,
            seconds: float = PROBING_SECONDS) -> Iterator[Stream]:
    """The candidates that answer, then those there was no time left to ask. If none of
    these, the first: Kodi may still reach it.

    Raises TuneInError if there are no candidates.
    """
    probe = probe or answers
    found = candidates(streams, quality, fetch_text)
    first = next(found)
    if len(order_streams(streams, quality)) == 1:
        rest = list(found)
        if not rest:  # nothing to choose from
            yield first
            return
        found = iter(rest)
    answered = asked = False
    for stream in itertools.chain([first], found):
        if seconds <= 0:  # not asked, so not known to be dead
            yield stream
            continue
        began = time.monotonic()
        alive = probe(stream.url)
        seconds -= time.monotonic() - began
        asked = True
        if alive:
            answered = True
            yield stream
    if asked and not answered:  # the first was asked, then, and did not answer
        yield first
