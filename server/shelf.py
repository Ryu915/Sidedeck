"""The Shelf: files, pictures and text you put aside on the phone, to take back later.

Files are copied in, so they stay on the shelf even if the original is moved
or deleted. Everything lives in ~/Library/Application Support/Sidedeck/shelf,
with one folder per item and a list of them in shelf.json.

Plain Python with no macOS code, so it can be tested anywhere.
"""

import json
import shutil
import threading
import time
import uuid
from pathlib import Path

MAX_ITEMS = 200
MAX_BYTES = 20 * 1024**3  # 20 GB in all
MAX_TEXT = 100_000
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".heic", ".webp", ".bmp", ".tiff", ".tif"}
PREVIEW = 300  # characters of text the phone shows


def size_of(path: Path) -> int:
    if path.is_symlink() or path.is_file():
        return path.lstat().st_size
    return sum(p.lstat().st_size for p in path.rglob("*") if p.is_file() or p.is_symlink())


class Shelf:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.index = folder / "shelf.json"
        self.lock = threading.Lock()  # the phone and a drop can add at the same moment
        try:
            self.items: list[dict] = json.loads(self.index.read_text())
        except (OSError, ValueError):
            self.items = []
        # Forget items whose files were removed by hand.
        self.items = [i for i in self.items if i["kind"] == "text" or self.path(i["id"])]

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.index.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.items, indent=1))
        temporary.replace(self.index)  # all or nothing, so a crash never leaves half a list

    def listing(self) -> list[dict]:
        """What the phone shows, newest first."""
        shown = []
        for item in self.items:
            entry = {k: item[k] for k in ("id", "kind", "name", "size", "added")}
            if item["kind"] == "text":
                entry["text"] = item["text"][:PREVIEW]
            shown.append(entry)
        return shown

    def path(self, item_id: str) -> Path | None:
        """Where a file item is stored. None for text, or if it's gone."""
        item = self.find(item_id)
        if not item or item["kind"] == "text":
            return None
        path = self.folder / item["id"] / item["name"]
        return path if path.exists() or path.is_symlink() else None

    def find(self, item_id: object) -> dict | None:
        return next((i for i in self.items if i["id"] == item_id), None)

    def _make_room(self, count: int, size: int) -> None:
        if len(self.items) + count > MAX_ITEMS:
            raise ValueError(f"The shelf holds up to {MAX_ITEMS} things. Remove some first.")
        used = sum(i["size"] for i in self.items)
        if used + size > MAX_BYTES:
            raise ValueError(f"That's too big: the shelf holds up to {MAX_BYTES // 1024**3} GB.")

    def _add(self, item: dict) -> dict:
        self.items.insert(0, item)
        self.save()
        return item

    @staticmethod
    def _new(kind: str, name: str, size: int) -> dict:
        return {"id": uuid.uuid4().hex[:12], "kind": kind, "name": name, "size": size,
                "added": int(time.time())}

    def add_files(self, paths: list[str]) -> list[dict]:
        sources = [Path(p) for p in paths]
        missing = [p for p in sources if not (p.exists() or p.is_symlink())]
        if missing:
            raise ValueError(f"Can't find {missing[0].name}")
        sizes = [size_of(p) for p in sources]
        with self.lock:
            self._make_room(len(sources), sum(sizes))
            added = []
            for source, size in zip(sources, sizes):
                kind = "folder" if source.is_dir() and not source.is_symlink() else (
                    "picture" if source.suffix.lower() in PICTURES else "file")
                item = self._new(kind, source.name or "Item", size)
                target = self.folder / item["id"] / item["name"]
                target.parent.mkdir(parents=True)
                try:
                    if kind == "folder":
                        shutil.copytree(source, target, symlinks=True)
                    else:
                        shutil.copy2(source, target, follow_symlinks=False)
                except OSError as error:
                    shutil.rmtree(target.parent, ignore_errors=True)
                    raise ValueError(f"Couldn't copy {source.name}: {error.strerror or error}")
                added.append(self._add(item))
            return added

    def add_picture(self, png: bytes, name: str = "") -> dict:
        with self.lock:
            self._make_room(1, len(png))
            item = self._new("picture", name or time.strftime("Picture %Y-%m-%d at %H.%M.%S.png"), len(png))
            target = self.folder / item["id"] / item["name"]
            target.parent.mkdir(parents=True)
            target.write_bytes(png)
            return self._add(item)

    def add_text(self, text: str) -> dict:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("There's no text to keep")
        text = text[:MAX_TEXT]
        with self.lock:
            self._make_room(1, len(text.encode()))
            first_line = text.strip().splitlines()[0][:60]
            item = {**self._new("text", first_line, len(text.encode())), "text": text}
            return self._add(item)

    def add(self, clip: dict) -> list[dict]:
        """Add what pasteboard.read() found."""
        if "files" in clip:
            return self.add_files(clip["files"])
        if "png" in clip:
            return [self.add_picture(clip["png"])]
        return [self.add_text(clip["text"])]

    def as_clip(self, item_id: object) -> dict:
        """The item in the form pasteboard.write() takes."""
        item = self.find(item_id)
        if not item:
            raise ValueError("That's no longer on the shelf")
        if item["kind"] == "text":
            return {"text": item["text"]}
        path = self.path(item["id"])
        if not path:
            raise ValueError(f"{item['name']} is missing from the shelf's folder")
        return {"files": [str(path)]}

    def remove(self, item_id: object) -> None:
        with self.lock:
            item = self.find(item_id)
            if not item:
                return
            self.items.remove(item)
            shutil.rmtree(self.folder / item["id"], ignore_errors=True)
            self.save()

    def clear(self) -> None:
        with self.lock:
            for item in self.items:
                shutil.rmtree(self.folder / item["id"], ignore_errors=True)
            self.items = []
            self.save()
