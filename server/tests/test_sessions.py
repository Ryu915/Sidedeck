"""Tests the Claude Code sessions panel, with made-up status files."""

import json
import os
import time

from plugins.sessions import Sessions, read_session


def write(folder, file, **info):
    info.setdefault("pid", os.getpid())  # a process that's certainly running: this test
    (folder / f"{file}.json").write_text(json.dumps(info))


def now_ms(ago=0):
    return int((time.time() - ago) * 1000)


def test_states(tmp_path):
    write(tmp_path, "1", sessionId="a", cwd="/x/website", name="Fix it", status="busy", statusUpdatedAt=now_ms(5))
    write(tmp_path, "2", sessionId="b", cwd="/x/api", status="idle", statusUpdatedAt=now_ms(60), promptedAt=now_ms(90))
    write(tmp_path, "3", sessionId="c", cwd="/x/old", status="idle", statusUpdatedAt=now_ms(3 * 3600), promptedAt=1)
    write(tmp_path, "4", sessionId="d", cwd="/x/new", status="idle", statusUpdatedAt=now_ms(5))  # never asked anything
    found = Sessions(tmp_path).read()
    assert [(s["project"], s["state"]) for s in found] == [
        ("api", "waiting"), ("website", "working"), ("new", "idle"), ("old", "idle")]
    assert found[1]["title"] == "Fix it" and "folder" not in found[1]


def test_closed_and_broken_sessions_are_left_out(tmp_path):
    write(tmp_path, "1", sessionId="a", cwd="/x/a", status="busy", pid=2**22 + 12345)  # no such process
    (tmp_path / "2.json").write_text("{not json")
    write(tmp_path, "3", sessionId="c", cwd="/x/c", status="busy", pid="1")
    assert Sessions(tmp_path).read() == []


def test_finishing_tells_the_phone(tmp_path):
    messages = []
    sessions = Sessions(tmp_path)
    write(tmp_path, "1", sessionId="a", cwd="/x/website", status="busy", statusUpdatedAt=now_ms())
    sessions.push = messages.append
    sessions.sessions = sessions.read()
    write(tmp_path, "1", sessionId="a", cwd="/x/website", status="idle", statusUpdatedAt=now_ms(), promptedAt=now_ms(9))
    sessions.check()
    assert {"type": "notice", "message": "website is waiting for you"} in messages


def test_without_claude_code(tmp_path):
    assert Sessions(tmp_path / "missing").state() == {"installed": False, "sessions": []}


def test_reads_only_the_status_file(tmp_path):
    write(tmp_path, "1", sessionId="a", cwd=str(tmp_path), status="busy", statusUpdatedAt=now_ms(), name="x" * 500)
    session = read_session(tmp_path / "1.json", time.time())
    assert len(session["title"]) == 80
    assert set(session) == {"id", "project", "folder", "title", "state", "since"}
