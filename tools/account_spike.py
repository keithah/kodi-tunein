#!/usr/bin/env python3
"""Poke TuneIn's account and favourites calls and print the raw replies.

Use a throwaway serial (32 hex characters) unless you mean to change a real
device: python3 tools/account_spike.py --serial "$(python3 -c 'import uuid; print(uuid.uuid4().hex)')" claim
"""
import argparse
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://opml.radiotime.com/"

COMMANDS = {
    "claim": ("Account.ashx", {"c": "claim"}),
    "query": ("Account.ashx", {"c": "query"}),
    "drop": ("Account.ashx", {"c": "drop"}),
    "presets": ("Browse.ashx", {"c": "presets"}),
    "add": ("Preset.ashx", {"c": "add"}),
    "remove": ("Preset.ashx", {"c": "remove"}),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--serial", required=True)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("guide_id", nargs="?", help="station or show id, for add and remove")
    args = parser.parse_args()
    if (args.command in ("add", "remove")) != bool(args.guide_id):
        parser.error("add and remove take an id; the other commands do not")
    endpoint, params = COMMANDS[args.command]
    params = dict(params, partnerId="RadioTime", serial=args.serial,
                  formats="mp3,aac,ogg,hls", render="json")
    if args.guide_id:
        params["id"] = args.guide_id
    url = BASE + endpoint + "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            print(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as error:
        print("HTTP %d" % error.code)
        print(error.read().decode("utf-8", "replace"))


if __name__ == "__main__":
    main()
