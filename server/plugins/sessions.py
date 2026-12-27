"""Shows whether your Claude Code sessions are working, waiting for you, or idle.

Claude Code keeps a small status file for each open session in
~/.claude/sessions. This reads only those: which folder the session is in, its
short title, and whether it's busy. It never reads your conversations, and it
never changes anything.
"""

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from plugins.base import Plugin

FOLDER = Path.home() / ".claude" / "sessions"
CHECK_GAP = 1.0  # seconds
YOUR_TURN_FOR = 30 * 60  # after this long without an answer, a finished session counts as idle
MAX_SESSIONS = 12


def alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)  # signal 0 checks the process exists, without touching it
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # it exists, but belongs to someone else
    return True


def branch_of(folder: str) -> str | None:
    """The git branch a folder is on, or None outside a repository."""
    try:
        found = subprocess.run(["git", "-C", folder, "branch", "--show-current"],
                               capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return found.stdout.strip() or None if found.returncode == 0 else None


def read_session(path: Path, now: float) -> dict | None:
    try:
        info = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or not alive(info.get("pid")):
        return None  # closed: Claude Code removes these itself, but a crash can leave one
    status = info.get("status")
    changed = info.get("statusUpdatedAt") or info.get("updatedAt") or 0
    since = max(0.0, now - changed / 1000) if isinstance(changed, (int, float)) else None
    if status == "busy":
        state = "working"
    elif status == "idle":
        # It finished, and nobody has answered yet.
        state = "waiting" if since is not None and since < YOUR_TURN_FOR and info.get("promptedAt") else "idle"
    elif status == "shell":
        state = "shell"
    else:
        state = "idle"
    folder = info.get("cwd") if isinstance(info.get("cwd"), str) else ""
    name = info.get("name") if isinstance(info.get("name"), str) else ""
    return {
        "id": str(info.get("sessionId", path.stem))[:36],
        "project": Path(folder).name or "Home",
        "folder": folder,
        "title": name[:80],
        "state": state,
        "since": round(since) if since is not None else None,  # seconds in this state
    }


class Sessions(Plugin):
    name = "sessions"
    interval = 2.0

    def __init__(self, folder: Path | None = None) -> None:
        super().__init__()
        self.folder = folder or FOLDER
        self.sessions: list[dict] = []
        self.branches: dict[str, tuple[float, str | None]] = {}  # folder: (checked at, branch)
        self.push = lambda message: None
        self.closing = threading.Event()

    def start(self, push) -> None:
        self.push = push
        threading.Thread(target=self.watch, daemon=True).start()

    def stop(self) -> None:
        self.closing.set()

    def watch(self) -> None:
        self.sessions = self.read()
        while not self.closing.wait(CHECK_GAP):
            self.check()

    def check(self) -> None:
        """Look again, and tell the phone what changed."""
        before = {s["id"]: s["state"] for s in self.sessions}
        self.sessions = self.read()
        if before != {s["id"]: s["state"] for s in self.sessions}:
            self.push({"type": "state", "app": self.name, "state": self.state()})
        for session in self.sessions:
            if before.get(session["id"]) == "working" and session["state"] == "waiting":
                self.push({"type": "notice", "message": f"{session['project']} is waiting for you"})

    def read(self) -> list[dict]:
        now = time.time()
        try:
            paths = list(self.folder.glob("*.json"))
        except OSError:
            return []
        found = [s for s in (read_session(p, now) for p in paths) if s]
        order = {"waiting": 0, "working": 1, "shell": 2, "idle": 3}
        found.sort(key=lambda s: (order[s["state"]], s["since"] if s["since"] is not None else 1e12))
        for session in found:
            session["branch"] = self.branch(session.pop("folder"))
        return found[:MAX_SESSIONS]

    def branch(self, folder: str) -> str | None:
        if not folder:
            return None
        checked, branch = self.branches.get(folder, (0.0, None))
        if time.monotonic() - checked > 30:  # branches rarely change, so ask git twice a minute
            branch = branch_of(folder)
            self.branches[folder] = (time.monotonic(), branch)
        return branch

    def state(self) -> dict:
        if not self.folder.exists():
            return {"installed": False, "sessions": []}
        return {"installed": True, "sessions": self.sessions}
