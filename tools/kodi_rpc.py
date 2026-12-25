#!/usr/bin/env python3
"""Talk to a running Kodi over its JSON-RPC TCP port (localhost).

  kodi_rpc.py enable                  enable the addon
  kodi_rpc.py ls [PLUGIN_URL]         list a folder (default: the addon's root)
  kodi_rpc.py play PLUGIN_URL         start playing an item
  kodi_rpc.py item                    what is playing
  kodi_rpc.py window music [PATH]     open a window
  kodi_rpc.py screenshot              save a screenshot (Kodi's screenshot folder)
  kodi_rpc.py call METHOD [JSON]      any other method
  kodi_rpc.py builtin 'Name(args)'    run a Kodi builtin (through the EventServer)
"""
import codecs
import inspect
import json
import os
import socket
import struct
import sys

# Kodi may listen on ::1 only, when something else has the port on 127.0.0.1.
HOST = os.environ.get("KODI_RPC_HOST", "127.0.0.1")
PORT = int(os.environ.get("KODI_RPC_PORT", "9099"))
EVENT_PORT = int(os.environ.get("KODI_EVENT_PORT", "9787"))
ADDON_ID = "plugin.audio.tuneinradio"
ROOT_URL = "plugin://%s/" % ADDON_ID


def call(method, params=None, timeout=60):
    """The result of one method. Raises RuntimeError if Kodi reports an error."""
    request = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        request["params"] = params
    decoder, text = json.JSONDecoder(), ""
    utf8 = codecs.getincrementaldecoder("utf-8")()  # a character can span chunks
    with socket.create_connection((HOST, PORT), timeout=timeout) as connection:
        connection.sendall(json.dumps(request).encode())
        while True:
            chunk = connection.recv(65536)
            if not chunk:
                raise RuntimeError("Kodi closed the connection")
            text += utf8.decode(chunk)
            # Replies and notifications arrive back to back with no separator.
            while text.strip():
                try:
                    message, end = decoder.raw_decode(text.lstrip())
                except ValueError:
                    break  # not all here yet
                text = text.lstrip()[end:]
                if message.get("id") == 1:
                    if "error" in message:
                        raise RuntimeError(json.dumps(message["error"]))
                    return message["result"]


def builtin(function):
    """JSON-RPC cannot run builtins; an EventServer "action" packet (UDP) can.
    Nothing is sent back, so check the log or the screen for the effect."""
    payload = b"\x01" + function.encode() + b"\0"  # 1 = run as a builtin
    header = struct.pack(">4sBBHIIHI10x", b"XBMC", 2, 0, 0x0A, 1, 1, len(payload), 0)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as events:
        events.connect(("127.0.0.1", EVENT_PORT))
        events.send(header + payload)
        events.settimeout(0.2)
        try:
            events.recv(1)  # raises if nothing is listening on the port
        except socket.timeout:
            pass


def enable():
    return call("Addons.SetAddonEnabled", {"addonid": ADDON_ID, "enabled": True})


def list_directory(url=ROOT_URL):
    return call("Files.GetDirectory", {"directory": url, "media": "music"})


def play(url):
    return call("Player.Open", {"item": {"file": url}})


def playing_item():
    players = call("Player.GetActivePlayers")
    if not players:
        return None
    return call("Player.GetItem", {"playerid": players[0]["playerid"],
                                   "properties": ["title", "file", "thumbnail"]})


def activate_window(window, path=""):
    params = {"window": window}
    if path:
        params["parameters"] = [path, "return"]
    return call("GUI.ActivateWindow", params)


def screenshot():
    return call("Input.ExecuteAction", {"action": "screenshot"})


def main(argv):
    command, args = (argv[0] if argv else ""), argv[1:]
    commands = {"enable": enable, "ls": list_directory, "play": play,
                "item": playing_item, "window": activate_window, "screenshot": screenshot,
                "builtin": builtin, "call": call}
    if command not in commands:
        sys.exit(__doc__)
    function = commands[command]
    try:
        inspect.signature(function).bind(*args)
    except TypeError:
        sys.exit("%s: wrong number of arguments (run without arguments for help)" % command)
    try:
        if command == "call" and len(args) > 1:
            args = [args[0], json.loads(args[1])]
        result = function(*args)
    except OSError as error:
        sys.exit("Cannot talk to Kodi on 127.0.0.1 (is it running?): %s" % error)
    except (RuntimeError, ValueError) as error:
        sys.exit("%s: %s" % (command, error))
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
