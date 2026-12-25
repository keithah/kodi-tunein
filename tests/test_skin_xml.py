"""The interface's skin files: what window.py relies on, and what Kodi would trip over."""
import runpy
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from kodiui import window

ROOT = Path(__file__).resolve().parent.parent
SKIN = ROOT / "plugin.audio.tuneinradio" / "resources" / "skins" / "Default"
MAIN = SKIN / "1080i" / "script-tunein-main.xml"
FILES = sorted((SKIN / "1080i").glob("*.xml"))
IDS = ["100", "200", "400", "500", "600", "601", "602", "603", "604", "605", "606", "700"]
IDS += [str(n) for n in list(range(301, 307)) + list(range(311, 317))]
TEXTURES = ("texture", "texturefocus", "texturenofocus", "bordertexture")


def controls(path=MAIN):
    return list(ElementTree.parse(path).getroot().iter("control"))


def test_there_is_a_main_window():
    assert MAIN in FILES


@pytest.mark.parametrize("control_id", IDS)
def test_each_control_exists_once(control_id):
    assert [c.get("id") for c in controls()].count(control_id) == 1


def test_no_control_id_is_used_twice():
    ids = [c.get("id") for c in controls() if c.get("id")]
    assert len(ids) == len(set(ids))


def test_every_row_the_window_fills_exists():
    ids = {c.get("id"): c.get("type") for c in controls()}
    for row in window.ROWS:
        assert ids[str(row)] == "list" and ids[str(row + 10)] == "label"
    assert ids["400"] == ids["410"] == "panel" and ids["100"] == "list"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_texture_exists(path):
    names = set()
    for element in ElementTree.parse(path).getroot().iter():
        if element.tag in TEXTURES:
            names.update((element.text or "", element.get("diffuse", ""),
                          element.get("fallback", "")))
    names = {name for name in names if name and not name.startswith("$INFO[")}
    assert names and all((SKIN / "media" / name).is_file() for name in names), names


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_only_common_fonts(path):
    fonts = {e.text for e in ElementTree.parse(path).getroot().iter("font")}
    assert fonts and fonts <= {"font10", "font12", "font13", "font14"}


def test_every_place_focus_is_sent_exists():
    ids = {c.get("id") for c in controls()}
    for direction in ("onleft", "onright", "onup", "ondown"):
        for element in ElementTree.parse(MAIN).getroot().iter(direction):
            assert element.text in ids or element.text == "noop", element.text


def test_the_xml_is_what_the_generator_writes():
    """Edit tools/make_skin.py, not the XML."""
    assert runpy.run_path(str(ROOT / "tools" / "make_skin.py"))["render"]() == MAIN.read_text(
        encoding="utf-8")
