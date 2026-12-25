"""Stand-in for Kodi's xbmcgui module. Dialog answers are scripted per test."""
INPUT_ALPHANUM = 0
ALPHANUM_HIDE_INPUT = 2
NOTIFICATION_INFO = "info"

answers = {"input": [], "select": [], "yesno": []}
dialogs = []  # (method, args, kwargs)
notifications = []  # (heading, message)
progress = []  # (method, args)
cancel_after = None  # DialogProgress.iscanceled turns True after this many calls
windows = {}  # window id -> {property: value}


def reset():
    global cancel_after
    cancel_after = None
    for queue in answers.values():
        del queue[:]
    del dialogs[:], notifications[:], progress[:]
    windows.clear()


def _answer(method, args, kwargs):
    dialogs.append((method, args, kwargs))
    if not answers[method]:
        raise AssertionError("unscripted %s dialog: %r" % (method, args))
    return answers[method].pop(0)


class Dialog:
    def input(self, heading, defaultt="", type=INPUT_ALPHANUM, option=0, autoclose=0):
        return _answer("input", (heading,), {"type": type, "option": option})

    def select(self, heading, list, autoclose=0, preselect=-1, useDetails=False):
        return _answer("select", (heading, list), {})

    def yesno(self, heading, message, nolabel="", yeslabel="", autoclose=0, defaultbutton=0):
        return _answer("yesno", (heading, message), {})

    def ok(self, heading, message):
        dialogs.append(("ok", (heading, message), {}))
        return True

    def notification(self, heading, message, icon=NOTIFICATION_INFO, time=5000, sound=True):
        notifications.append((heading, message))


class DialogProgress:
    def __init__(self):
        self._checks = 0

    def create(self, heading, message=""):
        progress.append(("create", (heading, message)))

    def update(self, percent, message=""):
        progress.append(("update", (percent,)))

    def iscanceled(self):
        self._checks += 1
        return cancel_after is not None and self._checks > cancel_after

    def close(self):
        progress.append(("close", ()))


class Window:
    def __init__(self, existingWindowId=-1):
        self._properties = windows.setdefault(existingWindowId, {})

    def setProperty(self, key, value):
        self._properties[key] = value

    def getProperty(self, key):
        return self._properties.get(key, "")

    def clearProperty(self, key):
        self._properties.pop(key, None)


class InfoTagMusic:
    def __init__(self, info):
        self._info = info

    def setTitle(self, title):
        self._info["title"] = title

    def getTitle(self):
        return self._info.get("title", "")

    def setArtist(self, artist):
        self._info["artist"] = artist

    def getArtist(self):
        return self._info.get("artist", "")

    def getComment(self):
        return self._info.get("comment", "")

    def setComment(self, comment):
        self._info["comment"] = comment

    def setDuration(self, duration):
        self._info["duration"] = duration

    def setMediaType(self, media_type):
        self._info["mediatype"] = media_type


class ListItem:
    def __init__(self, label="", label2="", path="", offscreen=False):
        self.label, self.label2, self.path = label, label2, path
        self.art, self.properties, self.info, self.context = {}, {}, {}, []
        self.content_lookup = True

    def getLabel(self):
        return self.label

    def setLabel(self, label):
        self.label = label

    def getPath(self):
        return self.path

    def setPath(self, path):
        self.path = path

    def setArt(self, values):
        self.art.update(values)

    def getArt(self, key):
        return self.art.get(key, "")

    def setProperty(self, key, value):
        self.properties[key.lower()] = value

    def getProperty(self, key):
        return self.properties.get(key.lower(), "")

    def setInfo(self, type, infoLabels):
        self.info.update(infoLabels)

    def getMusicInfoTag(self):
        return InfoTagMusic(self.info)

    def addContextMenuItems(self, items, replaceItems=False):
        self.context.extend(items)

    def setContentLookup(self, enable):
        self.content_lookup = enable
