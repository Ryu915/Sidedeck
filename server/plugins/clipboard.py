"""The Clipboard panel: what you copied on the Mac in the last 30 minutes, to copy again from the phone.

macOS doesn't announce copies, so the clipboard's change count is checked
twice a second, which costs almost nothing. It's kept only while a screen
shows this panel, and copies that password managers mark as secret are skipped.
"""

import threading
import time

import pasteboard as default_board
from clip_history import ClipHistory
from config import DATA, Settings
from plugins.base import Plugin

CHECK_GAP = 0.5  # seconds


class Clipboard(Plugin):
    name = "clipboard"
    interval = 10.0

    def __init__(self, settings: Settings, history: ClipHistory | None = None, board=default_board) -> None:
        super().__init__()
        self.settings = settings
        self.history = history or ClipHistory(DATA / "clipboard")
        self.board = board
        self.push = lambda message: None
        self.running = False
        self.actions = {"copy": self.copy, "remove": self.remove, "clear": self.clear, "read": self.read}

    def shown(self) -> bool:
        return any(screen["panels"].get("clipboard") for screen in self.settings.values["screens"])

    def state(self) -> dict:
        if not self.shown():
            return {"off": True}
        return {"entries": self.history.listing()}

    def start(self, push) -> None:
        self.push = push
        self.running = True
        threading.Thread(target=self.watch, daemon=True).start()

    def stop(self) -> None:
        self.running = False

    def watch(self) -> None:
        try:
            last = self.board.change_count()
        except ImportError:  # not a Mac, such as when the tests run on GitHub
            return
        while self.running:
            time.sleep(CHECK_GAP)
            last = self.check(last)
            if self.history.expire():  # copies older than 30 minutes go, even with no new ones
                self.push({"type": "state", "app": self.name, "state": self.state()})

    def check(self, last: int) -> int:
        """Remember a new copy, if there is one. Returns the change count it saw."""
        try:
            count = self.board.change_count()
            if count == last or not self.shown():
                return count
            clip = self.board.read()
            if clip and self.history.add(clip):
                self.push({"type": "state", "app": self.name, "state": self.state()})
            return count
        except Exception:  # an odd copy must never stop the watching
            return last

    def copy(self, entry_id) -> str:
        self.board.write(self.history.as_clip(entry_id))
        return "Copied. Press Command-V on your Mac to paste it."

    def read(self, entry_id) -> None:
        """Send the whole of a long text, for reading on the phone."""
        text = self.history.full_text(entry_id)
        if not text:
            raise ValueError("That's no longer in the history")
        self.push({"type": "clip", "id": entry_id, "text": text})

    def remove(self, entry_id) -> None:
        self.history.remove(entry_id)

    def clear(self, _value=None) -> None:
        self.history.clear()
