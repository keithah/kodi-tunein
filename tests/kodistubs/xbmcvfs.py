"""Stand-in for Kodi's xbmcvfs module."""
profile = ""  # the directory a test maps special://profile/ to


def translatePath(path):
    if not path.startswith("special://profile/"):
        return path
    assert profile, "test did not set a profile directory"
    return profile + "/" + path[len("special://profile/"):]
