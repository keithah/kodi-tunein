"""The per-install device id ("serial") that TuneIn ties an account to."""
import os
import re
import tempfile
import uuid

# Where the user types the claim code. The page exists, but linking through it
# has not been confirmed end to end; "tunein.com/pair" is the other candidate.
LINK_URL = "tunein.com/devices"

_SERIAL = re.compile(rb"[0-9a-f]{32}")


def load_or_create_serial(data_dir: str) -> str:
    """The stored serial; a new one if there is none or the file is damaged."""
    try:
        with open(os.path.join(data_dir, "serial"), "rb") as handle:
            stored = handle.read(64).strip()
    except FileNotFoundError:
        stored = b""
    if _SERIAL.fullmatch(stored):
        return stored.decode("ascii")
    return rotate_serial(data_dir)


def rotate_serial(data_dir: str) -> str:
    """Become a new device, which also drops any account link."""
    serial = uuid.uuid4().hex
    os.makedirs(data_dir, exist_ok=True)
    # Written aside and renamed, so a crash cannot leave half a serial. mkstemp
    # makes the file readable by its owner only.
    handle, temporary = tempfile.mkstemp(dir=data_dir)
    with os.fdopen(handle, "w") as out:
        out.write(serial)
    os.replace(temporary, os.path.join(data_dir, "serial"))
    return serial
