"""Everything you copy on the Mac in the last 30 minutes, newest first, so you can copy it again.

Text and pictures are kept, in ~/Library/Application Support/Sidedeck/clipboard.
Files aren't copied: only where they are, like Finder's own copy and paste.

Plain Python with no macOS code, so it can be tested anywhere.
"""

import hashlib
import json
import threading
import time
import uuid
from pathlib import Path

MAX_ENTRIES = 50
MAX_AGE = 30 * 60  # seconds a copy is kept; copying it again starts the time again
PREVIEW = 300  # characters of text the phone shows


def fingerprint(clip: dict) -> str:
    """The same copy twice gives the same fingerprint, so it moves to the top instead of repeating."""
    if "files" in clip:
        body = "\n".join(clip["files"]).encode()
    elif "png" in clip:
        body = clip["png"]
    else:
        body = clip["text"].encode()
    return hashlib.sha256(body).hexdigest()


class ClipHistory:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.index = folder / "clipboard.json"
        self.lock = threading.Lock()
        try:
            self.entries: list[dict] = json.loads(self.index.read_text())
        except (OSError, ValueError):
            self.entries = []
        self.expire()  # copies that ran out while Sidedeck was closed

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.index.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.entries, indent=1))
        temporary.replace(self.index)

    def picture(self, entry_id: object) -> Path | None:
        entry = self.find(entry_id)
        if not entry or entry["kind"] != "picture":
            return None
        path = self.folder / f"{entry['id']}.png"
        return path if path.exists() else None

    def find(self, entry_id: object) -> dict | None:
        return next((e for e in self.entries if e["id"] == entry_id), None)

    def expire(self, now: float | None = None) -> bool:
        """Forget copies older than MAX_AGE, pictures and all. True if any went."""
        oldest = (now or time.time()) - MAX_AGE
        with self.lock:
            old = [e for e in self.entries if e["added"] < oldest]
            if not old:
                return False
            for entry in old:
                self._forget(entry)
            self.entries = [e for e in self.entries if e["added"] >= oldest]
            self.save()
            return True

    def add(self, clip: dict) -> bool:
        """Remember a copy. False if it was already the newest."""
        self.expire()
        mark = fingerprint(clip)
        with self.lock:
            if self.entries and self.entries[0]["mark"] == mark:
                self.entries[0]["added"] = int(time.time())  # copied again, so its 30 minutes start again
                self.save()
                return False
            old = next((e for e in self.entries if e["mark"] == mark), None)
            if old:  # copied again, so bring it back to the top
                self.entries.remove(old)
                old["added"] = int(time.time())
                self.entries.insert(0, old)
                self.save()
                return True
            entry = {"id": uuid.uuid4().hex[:12], "mark": mark, "added": int(time.time())}
            if "files" in clip:
                entry.update(kind="files", files=clip["files"])
            elif "png" in clip:
                entry.update(kind="picture")
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / f"{entry['id']}.png").write_bytes(clip["png"])
            else:
                entry.update(kind="text", text=clip["text"])
            self.entries.insert(0, entry)
            for gone in self.entries[MAX_ENTRIES:]:
                self._forget(gone)
            del self.entries[MAX_ENTRIES:]
            self.save()
            return True

    def listing(self) -> list[dict]:
        self.expire()
        shown = []
        for entry in self.entries:
            item = {"id": entry["id"], "kind": entry["kind"], "added": entry["added"]}
            if entry["kind"] == "text":
                item["text"] = entry["text"][:PREVIEW]
                item["long"] = len(entry["text"]) > PREVIEW
            elif entry["kind"] == "files":
                item["names"] = [Path(f).name for f in entry["files"]]
            shown.append(item)
        return shown

    def as_clip(self, entry_id: object) -> dict:
        entry = self.find(entry_id)
        if not entry:
            raise ValueError("That's no longer in the history")
        if entry["kind"] == "text":
            return {"text": entry["text"]}
        if entry["kind"] == "files":
            return {"files": entry["files"]}
        path = self.picture(entry["id"])
        if not path:
            raise ValueError("That picture is missing")
        return {"picture": str(path)}

    def full_text(self, entry_id: object) -> str:
        entry = self.find(entry_id)
        return entry["text"] if entry and entry["kind"] == "text" else ""

    def _forget(self, entry: dict) -> None:
        (self.folder / f"{entry['id']}.png").unlink(missing_ok=True)

    def remove(self, entry_id: object) -> None:
        with self.lock:
            entry = self.find(entry_id)
            if entry:
                self.entries.remove(entry)
                self._forget(entry)
                self.save()

    def clear(self) -> None:
        with self.lock:
            for entry in self.entries:
                self._forget(entry)
            self.entries = []
            self.save()
