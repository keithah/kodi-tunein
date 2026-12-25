"""Stand-in for Kodi's xbmc module that records what the addon does."""
LOGDEBUG, LOGINFO, LOGWARNING, LOGERROR, LOGFATAL = range(5)
ISO_639_1, ISO_639_2, ENGLISH_NAME = range(3)

logs = []  # (message, level)
builtins = []
waits = []  # seconds passed to Monitor.waitForAbort
abort = False


def reset():
    global abort
    abort = False
    del logs[:], builtins[:], waits[:]


def log(msg, level=LOGDEBUG):
    logs.append((msg, level))


def executebuiltin(function, wait=False):
    builtins.append(function)


def getLanguage(format=ENGLISH_NAME, region=False):
    return "en" if format == ISO_639_1 else "English"


class Monitor:
    def waitForAbort(self, timeout=-1):
        waits.append(timeout)
        return abort
