"""The files Kodi reads: manifest, settings, strings and artwork."""
import re
import struct
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ADDON = Path(__file__).resolve().parent.parent / "plugin.audio.tuneinradio"
STRINGS = ADDON / "resources" / "language" / "resource.language.en_gb" / "strings.po"


def manifest():
    return ElementTree.parse(ADDON / "addon.xml").getroot()


def settings():
    return ElementTree.parse(ADDON / "resources" / "settings.xml").getroot()


def test_manifest():
    root = manifest()
    assert root.get("id") == "plugin.audio.tuneinradio"
    assert root.get("name") == "TuneIn Radio (unofficial)"
    assert [(i.get("addon"), i.get("version")) for i in root.findall("requires/import")] == [
        ("xbmc.python", "3.0.1")]
    [plugin] = root.findall("extension[@point='xbmc.python.pluginsource']")
    assert plugin.get("library") == "default.py" and plugin.findtext("provides") == "audio"
    assert (ADDON / "default.py").is_file()
    [script] = root.findall("extension[@point='xbmc.python.script']")
    assert script.get("library") == "script.py" and script.findtext("provides") == "executable"
    assert (ADDON / "script.py").is_file()
    [service] = root.findall("extension[@point='xbmc.service']")
    assert service.get("library") == "service.py" and (ADDON / "service.py").is_file()
    assets = root.findall("extension[@point='xbmc.addon.metadata']/assets/*")
    assert {a.tag for a in assets} == {"icon", "fanart"}
    for asset in assets:
        assert (ADDON / asset.text).is_file()


def test_settings():
    root = settings()
    assert root.get("version") == "1"
    found = {s.get("id"): s for s in root.iter("setting")}
    assert set(found) == {"quality", "latlon", "locale",
                          "clear_history", "signin", "signout"}
    assert found["quality"].findtext("default") == "best"
    assert [o.text for o in found["quality"].iter("option")] == ["best", "balanced", "saver"]
    assert not found["locale"].findtext("default")
    for action in ("clear_history", "signin", "signout"):
        assert found[action].get("type") == "action"
        assert found[action].findtext("data") == (
            "RunPlugin(plugin://plugin.audio.tuneinradio/?action=%s)" % action)


def test_every_string_id_used_exists():
    po = STRINGS.read_text(encoding="utf-8")
    defined = re.findall(r'^msgctxt "#(3\d{4})"$', po, re.MULTILINE)
    assert len(defined) == len(set(defined))
    used = set()
    for path in ADDON.rglob("*"):
        if path.suffix in (".py", ".xml"):
            used.update(re.findall(r"\b3\d{4}\b", path.read_text(encoding="utf-8")))
    assert used and used <= set(defined), sorted(used - set(defined))


def test_icon_is_a_512_pixel_png():
    data = (ADDON / "resources" / "icon.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"
    assert struct.unpack(">II", data[16:24]) == (512, 512)


def test_fanart_is_a_1080p_jpeg():
    data = (ADDON / "resources" / "fanart.jpg").read_bytes()
    assert data[:3] == b"\xff\xd8\xff"
    frame = re.search(rb"\xff[\xc0\xc2]..\x08(....)", data, re.DOTALL)
    assert struct.unpack(">HH", frame.group(1)) == (1080, 1920)
