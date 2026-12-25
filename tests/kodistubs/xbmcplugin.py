"""Stand-in for Kodi's xbmcplugin module."""
items = []  # (url, listitem, isFolder)
ended = []  # (handle, succeeded)
resolved = []  # (handle, succeeded, listitem)
content = []


def reset():
    del items[:], ended[:], resolved[:], content[:]


def addDirectoryItem(handle, url, listitem, isFolder=False, totalItems=0):
    items.append((url, listitem, isFolder))
    return True


def addDirectoryItems(handle, items_, totalItems=0):
    items.extend(items_)
    return True


def endOfDirectory(handle, succeeded=True, updateListing=False, cacheToDisc=True):
    ended.append((handle, succeeded))


def setResolvedUrl(handle, succeeded, listitem):
    resolved.append((handle, succeeded, listitem))


def setContent(handle, content_):
    content.append(content_)
