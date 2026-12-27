"""Tests synced lyrics, without going online."""

import json
import urllib.error

import pytest

import lyrics
from lyrics import Lyrics, parse_lrc

SONG = {"id": "spotify:track:1", "title": "Song", "artist": "Band", "album": "Album", "duration": 200_000}


def test_parse_lrc():
    text = "[ar: Band]\n[00:01.50] Hello\n[00:10.00][01:00.25] Again\n[00:05.00]\nno stamp here"
    assert parse_lrc(text) == [[1500, "Hello"], [5000, ""], [10000, "Again"], [60250, "Again"]]


class FakeAnswer:
    def __init__(self, body): self.body = json.dumps(body).encode()
    def read(self, *a): return self.body
    def __enter__(self): return self
    def __exit__(self, *a): pass


def test_synced_lyrics_are_asked_for_once(monkeypatch):
    asked = []
    def answer(request, timeout, context):
        asked.append(request)
        return FakeAnswer({"syncedLyrics": "[00:01.00] Hi", "plainLyrics": "Hi"})
    monkeypatch.setattr(lyrics.urllib.request, "urlopen", answer)
    found = Lyrics()
    assert found.get(SONG) == {"lines": [[1000, "Hi"]]}
    assert found.get(SONG) == {"lines": [[1000, "Hi"]]}
    assert len(asked) == 1
    url = asked[0].full_url
    assert "track_name=Song" in url and "artist_name=Band" in url and "duration=200" in url
    assert asked[0].get_header("User-agent") == lyrics.USER_AGENT


@pytest.mark.parametrize("body, expected", [
    ({"instrumental": True}, {"instrumental": True}),
    ({"syncedLyrics": None, "plainLyrics": "Just words"}, {"plain": "Just words"}),
    ({"syncedLyrics": "", "plainLyrics": ""}, {"lines": None}),
])
def test_other_answers(monkeypatch, body, expected):
    monkeypatch.setattr(lyrics.urllib.request, "urlopen", lambda *a, **k: FakeAnswer(body))
    assert Lyrics().get(SONG) == expected


def test_not_found_is_remembered_but_no_internet_is_not(monkeypatch):
    calls = []
    def missing(request, **k):
        calls.append(1)
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)
    monkeypatch.setattr(lyrics.urllib.request, "urlopen", missing)
    found = Lyrics()
    assert found.get(SONG) == {"lines": None} and found.get(SONG) == {"lines": None}
    assert len(calls) == 1

    def offline(*a, **k):
        calls.append(1)
        raise OSError("no internet")
    monkeypatch.setattr(lyrics.urllib.request, "urlopen", offline)
    other = {**SONG, "id": "spotify:track:2"}
    found.get(other); found.get(other)
    assert len(calls) == 3  # asked again, since it may work next time


def test_only_some_songs_are_remembered(monkeypatch):
    monkeypatch.setattr(lyrics.urllib.request, "urlopen", lambda *a, **k: FakeAnswer({"syncedLyrics": "[00:01.00] x"}))
    found = Lyrics()
    for n in range(lyrics.KEEP + 5):
        found.get({**SONG, "id": str(n)})
    assert len(found.found) == lyrics.KEEP and "0" not in found.found
