"""The Shelf panel: keep files, pictures and text on the phone, and take them back.

Things get onto the shelf by:
  - dragging them across the edge onto the Shelf (Mac app only, see drop_zone.py)
  - "Paste from Mac", which takes whatever you last copied
And come back off it with Copy, then Command-V anywhere, or by dragging them
back across the edge.
"""

import threading

import pasteboard as default_board
from config import DATA
from plugins.base import Plugin
from shelf import Shelf as Store


class Shelf(Plugin):
    name = "shelf"
    interval = 10.0  # changes are pushed straight away, so this is only a safety net

    def __init__(self, store: Store | None = None, board=default_board) -> None:
        super().__init__()
        self.store = store or Store(DATA / "shelf")
        self.board = board
        self.push = lambda message: None
        self.holding: str | None = None  # an item the cursor picked up on the phone
        self.actions = {
            "paste": self.paste, "copy": self.copy, "remove": self.remove, "clear": self.clear,
            "hold": self.hold,
        }

    def start(self, push) -> None:
        self.push = push

    def state(self) -> dict:
        return {"items": self.store.listing()}

    def changed(self) -> None:
        """Send the new list now. Drops arrive outside the phone's requests, so they need this."""
        self.push({"type": "state", "app": self.name, "state": self.state()})

    def paste(self, _value=None) -> str:
        clip = self.board.read()
        if not clip:
            raise ValueError("Your Mac's clipboard is empty, or holds a password")
        added = self.store.add(clip)
        return f"Added {len(added)} things" if len(added) > 1 else "Added"

    def take(self, clip: dict) -> None:
        """Something was dropped on the shelf. Copying can take a while, so it runs aside."""
        def work():
            try:
                self.store.add(clip)
                self.push({"type": "notice", "message": "Added to the shelf"})
            except ValueError as error:
                self.push({"type": "error", "message": str(error)})
            self.changed()
        threading.Thread(target=work, daemon=True).start()

    def copy(self, item_id) -> str:
        self.board.write(self.store.as_clip(item_id))
        return "Copied. Press Command-V on your Mac to paste it."

    def remove(self, item_id) -> None:
        self.store.remove(item_id)

    def clear(self, _value=None) -> None:
        self.store.clear()

    def hold(self, item_id) -> None:
        """The phone says the cursor is pressing on an item, or let go (None)."""
        self.holding = item_id if self.store.find(item_id) else None

    def phone_left(self) -> None:
        self.holding = None
