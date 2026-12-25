"""Stand-in for Kodi's xbmc module that records what the addon does."""
LOGDEBUG, LOGINFO, LOGWARNING, LOGERROR, LOGFATAL = range(5)
ISO_639_1, ISO_639_2, ENGLISH_NAME = range(3)

logs = []  # (message, level)
builtins = []
waits = []  # seconds passed to Monitor.waitForAbort
abort = False
region_time = "%H:%M:%S"
playing_file = ""  # "" when nothing is playing
playing_item = None  # the ListItem of what is playing
playing_video = False
started = []  # (url, listitem) passed to Player.play
opens = set()  # urls that play when Player.play gets them
dead = set()  # urls that make Kodi say "Playback failed"
failed = False  # that message, an OK dialog, is open
ok_heading = "Playback failed"  # the heading of the OK dialog that is open
hidden = set()  # conditions getCondVisibility answers False to
updates = []  # ListItems passed to Player.updateInfoTag


def reset():
    global abort, playing_file, playing_item, playing_video, failed, ok_heading
    failed, ok_heading = False, "Playback failed"
    abort, playing_file, playing_item, playing_video = False, "", None, False
    del logs[:], builtins[:], waits[:], updates[:], started[:]
    hidden.clear()
    opens.clear()
    dead.clear()


def log(msg, level=LOGDEBUG):
    logs.append((msg, level))


def executebuiltin(function, wait=False):
    global failed
    builtins.append(function)
    if function.startswith("Dialog.Close(okdialog"):
        failed = False


def getLanguage(format=ENGLISH_NAME, region=False):
    return "en" if format == ISO_639_1 else "English"


def getRegion(id):
    return {"time": region_time}[id]


def getCondVisibility(condition):
    if condition == "Window.IsActive(okdialog)":
        return failed
    return condition not in hidden


def getInfoLabel(label):
    return ok_heading if failed and label == "Control.GetLabel(1)" else ""


def getLocalizedString(id):
    return {16026: "Playback failed"}.get(id, "")


def sleep(milliseconds):
    pass


class Monitor:
    def waitForAbort(self, timeout=-1):
        waits.append(timeout)
        return abort


class Player:
    """Like Kodi's, most methods raise RuntimeError when nothing is playing."""

    def _require_playing(self):
        if not playing_file:
            raise RuntimeError("Kodi is not playing any media file")

    def play(self, item="", listitem=None, windowed=False, startpos=-1):
        global playing_file, failed
        started.append((item, listitem))
        failed = item in dead
        self.onPlayBackStarted()
        if item in opens or failed:
            playing_file = "" if failed else item
        if item in opens:
            self.onAVStarted()

    def stop(self):
        global playing_file
        playing_file = ""

    def onPlayBackStarted(self):
        pass

    def onAVStarted(self):
        pass

    def isPlaying(self):
        return bool(playing_file)

    def isPlayingAudio(self):
        return bool(playing_file) and not playing_video

    def getPlayingFile(self):
        self._require_playing()
        return playing_file

    def getPlayingItem(self):
        self._require_playing()
        return playing_item

    def getMusicInfoTag(self):
        self._require_playing()
        return playing_item.getMusicInfoTag()

    def updateInfoTag(self, item):
        global playing_file, playing_item
        self._require_playing()
        # Kodi 21 silently ignores anything whose path is not the playing item's. For
        # a plugin that is the plugin:// URL, not the stream getPlayingFile() gives.
        if item.getPath() == playing_item.getPath():
            updates.append(item)
            # The item is replaced, and getPlayingFile() then gives its path.
            playing_item, playing_file = item, item.getPath()
