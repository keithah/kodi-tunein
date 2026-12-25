"""Stand-in for Kodi's xbmcaddon module. Strings come from the real strings.po."""
import re
from pathlib import Path

_PO = (Path(__file__).resolve().parents[2] / "plugin.audio.tuneinradio" / "resources"
       / "language" / "resource.language.en_gb" / "strings.po")
_STRING = re.compile(r'msgctxt "#(\d+)"\nmsgid "((?:[^"\\]|\\.)*)"')

settings = {}
writes = []  # (id, value) passed to setSetting


def reset():
    settings.clear()
    del writes[:]


class Addon:
    def __init__(self, id=None):
        pass

    def getSetting(self, id):
        return settings.get(id, "")

    def setSetting(self, id, value):
        writes.append((id, value))
        settings[id] = value

    def getAddonInfo(self, id):
        return {"id": "plugin.audio.tuneinradio",
                "path": "/addons/plugin.audio.tuneinradio",
                "name": "TuneIn Radio (unofficial)",
                "profile": "special://profile/addon_data/plugin.audio.tuneinradio/"}.get(id, "")

    def getLocalizedString(self, id):
        strings = dict(_STRING.findall(_PO.read_text(encoding="utf-8")))
        return strings.get(str(id), "").replace("\\n", "\n").replace('\\"', '"')
