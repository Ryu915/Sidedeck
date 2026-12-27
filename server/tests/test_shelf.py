"""Tests the Shelf and the clipboard history with a made-up clipboard, so they run on any computer."""

import time

import pytest
from fastapi.testclient import TestClient

import clip_history
import shelf
from clip_history import ClipHistory
from config import Settings
from main import create_app
from plugins.clipboard import Clipboard
from plugins.shelf import Shelf
from shelf import Shelf as Store

PNG = b"\x89PNG\r\n\x1a\n fake picture"


class FakeBoard:
    """Stands in for pasteboard.py."""

    def __init__(self, clip=None):
        self.clip = clip
        self.count = 0
        self.written = None

    def read(self):
        return self.clip

    def change_count(self):
        return self.count

    def write(self, clip):
        self.written = clip

    def copy(self, clip):  # what Command-C does
        self.clip = clip
        self.count += 1


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "shelf")


@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "desk"
    (folder / "Photos").mkdir(parents=True)
    (folder / "Photos" / "a.jpg").write_bytes(b"x" * 10)
    (folder / "Report.pdf").write_bytes(b"y" * 100)
    (folder / "cat.PNG").write_bytes(PNG)
    return folder


def test_files_are_copied_so_the_shelf_keeps_them(store, files):
    report = files / "Report.pdf"
    [item] = store.add_files([str(report)])
    report.unlink()
    assert item["kind"] == "file" and item["size"] == 100
    assert store.path(item["id"]).read_bytes() == b"y" * 100


def test_folders_and_pictures_are_recognised(store, files):
    added = store.add_files([str(files / "Photos"), str(files / "cat.PNG")])
    assert [i["kind"] for i in added] == ["folder", "picture"]
    assert added[0]["size"] == 10
    assert (store.path(added[0]["id"]) / "a.jpg").exists()


def test_newest_first_and_kept_between_restarts(store, files, tmp_path):
    store.add_files([str(files / "Report.pdf")])
    store.add_text("Second\nline two")
    again = Store(tmp_path / "shelf")
    assert [(i["kind"], i["name"]) for i in again.listing()] == [("text", "Second"), ("file", "Report.pdf")]
    assert again.listing()[0]["text"] == "Second\nline two"


def test_items_deleted_by_hand_are_forgotten(store, files, tmp_path):
    [item] = store.add_files([str(files / "Report.pdf")])
    store.path(item["id"]).unlink()
    assert Store(tmp_path / "shelf").listing() == []


def test_remove_and_clear_delete_the_copies(store, files):
    [a, b] = store.add_files([str(files / "Report.pdf"), str(files / "Photos")])
    store.remove(a["id"])
    assert not (store.folder / a["id"]).exists() and len(store.listing()) == 1
    store.clear()
    assert not (store.folder / b["id"]).exists() and store.listing() == []


def test_limits(store, files, monkeypatch):
    with pytest.raises(ValueError, match="Can't find"):
        store.add_files([str(files / "nope.txt")])
    with pytest.raises(ValueError, match="no text"):
        store.add_text("   ")
    monkeypatch.setattr(shelf, "MAX_BYTES", 50)
    with pytest.raises(ValueError, match="too big"):
        store.add_files([str(files / "Report.pdf")])
    monkeypatch.setattr(shelf, "MAX_ITEMS", 1)
    store.add_text("one")
    with pytest.raises(ValueError, match="holds up to 1"):
        store.add_text("two")


def test_as_clip_gives_what_the_clipboard_takes(store, files):
    [item] = store.add_files([str(files / "Report.pdf")])
    text = store.add_text("hello")
    assert store.as_clip(item["id"]) == {"files": [str(store.path(item["id"]))]}
    assert store.as_clip(text["id"]) == {"text": "hello"}
    with pytest.raises(ValueError):
        store.as_clip("../../etc")


def test_shelf_plugin_pastes_and_copies(store):
    board = FakeBoard({"png": PNG})
    plugin = Shelf(store, board)
    assert plugin.paste() == "Added"
    [item] = plugin.state()["items"]
    assert item["kind"] == "picture" and store.path(item["id"]).read_bytes() == PNG
    plugin.copy(item["id"])
    assert board.written == {"files": [str(store.path(item["id"]))]}
    board.clip = None
    with pytest.raises(ValueError, match="empty"):
        plugin.paste()


def test_only_real_items_can_be_held(store):
    plugin = Shelf(store, FakeBoard())
    item = store.add_text("hi")
    plugin.hold(item["id"])
    assert plugin.holding == item["id"]
    plugin.hold("made-up")
    assert plugin.holding is None


def test_shelf_files_need_the_pairing_token(store, files):
    [item] = store.add_files([str(files / "cat.PNG")])
    with TestClient(create_app([Shelf(store, FakeBoard())], "secret")) as client:
        assert client.get(f"/shelf/{item['id']}").status_code == 401
        ok = client.get(f"/shelf/{item['id']}", headers={"Authorization": "Bearer secret"})
        assert ok.status_code == 200 and ok.content == PNG
        assert client.get("/shelf/nope", headers={"Authorization": "Bearer secret"}).status_code == 404


# The clipboard history

@pytest.fixture
def history(tmp_path):
    return ClipHistory(tmp_path / "clipboard")


def test_copies_are_kept_newest_first_without_repeats(history):
    assert history.add({"text": "a"})
    assert history.add({"text": "b"})
    assert not history.add({"text": "b"})  # still the newest
    assert history.add({"text": "a"})  # copied again, so it moves up
    assert [e["text"] for e in history.listing()] == ["a", "b"]


def test_history_has_a_limit_and_tidies_pictures(history, monkeypatch):
    monkeypatch.setattr(clip_history, "MAX_ENTRIES", 2)
    history.add({"png": PNG})
    picture = history.picture(history.entries[0]["id"])
    assert picture.read_bytes() == PNG
    history.add({"text": "b"})
    history.add({"files": ["/tmp/x.pdf"]})
    assert [e["kind"] for e in history.listing()] == ["files", "text"]
    assert not picture.exists()


def test_long_text_is_shortened_in_the_list_but_kept_whole(history):
    text = "x" * 1000
    history.add({"text": text})
    [entry] = history.listing()
    assert len(entry["text"]) == clip_history.PREVIEW and entry["long"]
    assert history.full_text(entry["id"]) == text
    assert history.as_clip(entry["id"]) == {"text": text}


def clipboard_plugin(tmp_path, history, board, shown=True):
    settings = Settings(tmp_path / "config.json")
    if shown:
        settings.values["screens"][0]["panels"]["clipboard"] = True
    return Clipboard(settings, history, board)


def test_new_copies_are_noticed_and_pushed(tmp_path, history):
    board = FakeBoard()
    plugin = clipboard_plugin(tmp_path, history, board)
    pushed = []
    plugin.push = pushed.append
    last = board.change_count()
    board.copy({"text": "hello"})
    last = plugin.check(last)
    assert last == 1 and [e["text"] for e in plugin.state()["entries"]] == ["hello"]
    assert pushed[0]["app"] == "clipboard"
    assert plugin.check(last) == 1 and len(pushed) == 1  # nothing new


def test_nothing_is_kept_while_no_screen_shows_the_panel(tmp_path, history):
    board = FakeBoard()
    plugin = clipboard_plugin(tmp_path, history, board, shown=False)
    board.copy({"text": "secret plans"})
    plugin.check(0)
    assert history.entries == [] and plugin.state() == {"off": True}


def test_secret_copies_are_skipped(tmp_path, history):
    board = FakeBoard()  # pasteboard.read() gives None for passwords
    plugin = clipboard_plugin(tmp_path, history, board)
    board.copy(None)
    plugin.check(0)
    assert history.entries == []


def test_copying_from_the_history(tmp_path, history):
    board = FakeBoard()
    plugin = clipboard_plugin(tmp_path, history, board)
    history.add({"text": "again"})
    plugin.copy(history.entries[0]["id"])
    assert board.written == {"text": "again"}
    with pytest.raises(ValueError):
        plugin.copy("nope")


def test_hello_says_it_is_sidedeck():
    with TestClient(create_app([], "secret")) as client:
        assert client.get("/hello").json() == {"app": "sidedeck"}


def test_copies_are_forgotten_after_30_minutes(history, tmp_path):
    history.add({"text": "old"})
    history.add({"png": PNG})
    picture = history.picture(history.entries[0]["id"])
    later = time.time() + clip_history.MAX_AGE + 1
    assert history.expire(later)
    assert history.entries == [] and not picture.exists()
    assert not history.expire(later)  # nothing left to forget
    assert ClipHistory(tmp_path / "clipboard").entries == []


def test_copying_again_starts_the_30_minutes_again(history):
    history.add({"text": "a"})
    history.entries[0]["added"] -= clip_history.MAX_AGE - 5  # nearly run out
    history.add({"text": "a"})
    assert not history.expire(time.time() + 10)
    assert [e["text"] for e in history.entries] == ["a"]
