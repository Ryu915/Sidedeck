"""Synced lyrics, from LRCLIB (lrclib.net), a free and open lyrics library.

To find a song, LRCLIB is sent its title, artist, album and length. Nothing
else: no account, no key, nothing about you. Lyrics are kept in memory, so each
song is asked for once while Sidedeck runs.
"""

import json
import re
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict

from notion import MAC_CERTIFICATES

API = "https://lrclib.net/api/get"
# LRCLIB asks apps to name themselves. A plain, generic name: nothing about you or this Mac.
USER_AGENT = "lyrics-panel/1.0"
KEEP = 100  # songs remembered
STAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text: str) -> list[list]:
    """LRC lines look like "[01:23.45] words". Returns [[milliseconds, words], ...] in order."""
    lines = []
    for raw in text.splitlines():
        stamps = STAMP.findall(raw)
        words = STAMP.sub("", raw).strip()
        for minutes, seconds in stamps:  # one line can be sung more than once
            lines.append([round((int(minutes) * 60 + float(seconds)) * 1000), words])
    lines.sort(key=lambda line: line[0])
    return lines


class Lyrics:
    def __init__(self) -> None:
        self.found: OrderedDict[str, dict] = OrderedDict()
        self.lock = threading.Lock()
        self.tls = ssl.create_default_context(cafile=str(MAC_CERTIFICATES) if MAC_CERTIFICATES.exists() else None)

    def get(self, song: dict) -> dict:
        """{"lines": [[ms, words], ...]} when synced, {"plain": "..."} when only the words are known,
        {"instrumental": True}, or {"lines": None} when LRCLIB doesn't have it."""
        key = song["id"]
        with self.lock:
            if key in self.found:
                self.found.move_to_end(key)
                return self.found[key]
        answer = self.ask(song)
        if answer is not None:  # don't remember failures, such as having no internet
            with self.lock:
                self.found[key] = answer
                while len(self.found) > KEEP:
                    self.found.popitem(last=False)
        return answer or {"lines": None}

    def ask(self, song: dict) -> dict | None:
        query = urllib.parse.urlencode({
            "track_name": song["title"],
            "artist_name": song["artist"],
            "album_name": song.get("album", ""),
            "duration": round(song["duration"] / 1000),  # seconds; LRCLIB allows a couple either way
        })
        request = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=8, context=self.tls) as response:
                found = json.load(response)
        except urllib.error.HTTPError as error:
            return {"lines": None} if error.code == 404 else None
        except (OSError, ValueError):
            return None
        if not isinstance(found, dict):
            return {"lines": None}
        if found.get("instrumental"):
            return {"instrumental": True}
        if isinstance(found.get("syncedLyrics"), str) and found["syncedLyrics"].strip():
            lines = parse_lrc(found["syncedLyrics"])
            if lines:
                return {"lines": lines}
        if isinstance(found.get("plainLyrics"), str) and found["plainLyrics"].strip():
            return {"plain": found["plainLyrics"][:20_000]}
        return {"lines": None}
