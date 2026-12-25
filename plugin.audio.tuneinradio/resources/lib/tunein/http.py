import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

from .errors import NetworkError, TuneInError

Fetch = Callable[[str, dict], Any]  # (url, params) -> parsed JSON

# A playlist is tiny; the cap stops us reading a live audio stream forever.
MAX_BYTES = 1024 * 1024


def _read(url: str, timeout: float, limit: Optional[int] = None) -> bytes:
    # Error messages never include the URL: it carries the device serial.
    try:
        scheme = urllib.parse.urlsplit(url).scheme.lower()
    except ValueError:
        scheme = ""
    if scheme not in ("http", "https"):
        raise TuneInError("Unsupported web address")
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=timeout) as response:
            # Not read(-1): on a chunked reply that leaves the chunk framing in the body.
            return response.read(limit)
    except urllib.error.HTTPError as error:
        raise NetworkError("Server error (HTTP %d)" % error.code, str(error.code)) from None
    except (OSError, http.client.HTTPException, ValueError):
        # OSError covers URLError, socket timeouts and dropped connections.
        raise NetworkError("Could not connect. Check your network.") from None


def fetch_json(url: str, params: dict, timeout: float = 10.0) -> Any:
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    body = _read(url, timeout)
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        raise TuneInError("TuneIn sent an unreadable reply") from None


def fetch_text(url: str, timeout: float = 10.0) -> str:
    return _read(url, timeout, MAX_BYTES).decode("utf-8", "replace")
