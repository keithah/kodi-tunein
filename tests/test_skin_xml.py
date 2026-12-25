"""The interface's skin files: what window.py relies on, and what Kodi would trip over."""
import re
import runpy
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from kodiui import viewmodel, window

ROOT = Path(__file__).resolve().parent.parent
SKIN = ROOT / "plugin.audio.tuneinradio" / "resources" / "skins" / "Default"
MAIN = SKIN / "1080i" / "script-tunein-main.xml"
SIGN_IN = SKIN / "1080i" / "script-tunein-signin.xml"
FILES = sorted((SKIN / "1080i").glob("*.xml"))
IDS = ["100", "200", "400", "500", "600", "601", "602", "603", "604", "605", "606", "700"]
IDS += [str(n) for n in list(range(301, 307)) + list(range(311, 317))]
IDS += ["420", "900", "901", "902", "903", "910", "911", "912", "920", "921"]  # lists, profiles
IDS += ["860", "861", "862", "863", "864", "865"]  # the account page
TEXTURES = ("texture", "texturefocus", "texturenofocus", "bordertexture", "textureradioonfocus",
            "textureradioonnofocus", "textureradioofffocus", "textureradiooffnofocus")


def controls(path=MAIN):
    return list(ElementTree.parse(path).getroot().iter("control"))


def test_there_is_a_main_window():
    assert MAIN in FILES


@pytest.mark.parametrize("control_id", IDS)
def test_each_control_exists_once(control_id):
    assert [c.get("id") for c in controls()].count(control_id) == 1


@pytest.mark.parametrize("control_id", ["801", "802", "803", "810", "811"])
def test_each_control_of_the_sign_in_dialog_exists_once(control_id):
    assert [c.get("id") for c in controls(SIGN_IN)].count(control_id) == 1


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_control_id_is_used_twice(path):
    ids = [c.get("id") for c in controls(path) if c.get("id")]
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


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_place_focus_is_sent_exists(path):
    ids = {c.get("id") for c in controls(path)}
    for direction in ("onleft", "onright", "onup", "ondown"):
        for element in ElementTree.parse(path).getroot().iter(direction):
            assert element.text in ids or element.text == "noop", element.text


def test_the_xml_is_what_the_generator_writes():
    """Edit tools/make_skin.py, not the XML."""
    written = runpy.run_path(str(ROOT / "tools" / "make_skin.py"))["render_all"]()
    assert written == {path.name: path.read_text(encoding="utf-8") for path in FILES}


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_all_words_can_be_translated(path):
    for element in ElementTree.parse(path).getroot().iter("label"):
        text = re.sub(r"\$(INFO|ADDON)\[[^]]*(\[[^]]*\])*[^]]*\]|\[/?B\]", "", element.text or "")
        assert text in ("", "TuneIn Radio"), text  # the name, and nothing else


def test_there_is_a_row_for_every_shelf_a_page_can_have():
    assert len(window.ROWS) == viewmodel.MAX_SHELVES


@pytest.mark.parametrize("list_id", ["400", "410"])
def test_cards_and_tiles_have_badges(list_id):
    [panel] = [c for c in controls() if c.get("id") == list_id]
    for layout in panel.findall("itemlayout") + panel.findall("focusedlayout"):
        conditions = " ".join(e.text for e in layout.iter("visible"))
        for name in ("favorite", "premium", "unavailable", "guide_id"):
            assert "Property(%s)" % name in conditions


def test_the_bars_heart_goes_when_something_else_than_tunein_plays():
    skin = MAIN.read_text(encoding="utf-8")
    heart = skin.index('id="604"')
    condition = skin[:heart].rsplit("<visible>", 1)[1].split("</visible>")[0]
    assert "!String.IsEmpty(Window(Home).Property(tunein.guide_id))" in condition


def test_nothing_is_marked_as_playing_while_nothing_plays():
    """The id is known before the stream opens, and it may never open."""
    marks = [e.text for e in ElementTree.parse(MAIN).getroot().iter("visible")
             if "ListItem.Property(guide_id)" in (e.text or "")]
    assert marks and all("Player.HasAudio" in mark for mark in marks)
