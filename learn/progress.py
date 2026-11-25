"""Durable practice state (notes/, not the disposable index)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import config

STATES = ("unseen", "attempted", "solved", "spoiled")


def _path(topic: str | None, course: str | None) -> Path:
    folder = config.NOTES / (topic or "unsorted")
    if course:
        folder = folder / course
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "exercises.json"


def load(topic: str | None, course: str | None) -> dict:
    path = _path(topic, course)
    if not path.exists():
        return {"exercises": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"exercises": {}}


def save(topic: str | None, course: str | None, data: dict) -> Path:
    path = _path(topic, course)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def get(topic: str | None, course: str | None, exercise_id: str) -> dict:
    data = load(topic, course)
    return data["exercises"].get(exercise_id, {})


def record(topic: str | None, course: str | None, exercise_id: str, **fields) -> Path:
    data = load(topic, course)
    entry = data["exercises"].setdefault(exercise_id, {"state": "unseen", "attempts": [], "unlocks": []})
    for key, value in fields.items():
        if key in ("attempts", "unlocks"):
            entry.setdefault(key, []).append(value)
        else:
            entry[key] = value
    entry["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return save(topic, course, data)


def record_attempt(topic, course, exercise_id, verdict: str, notes: str = "") -> Path:
    stamp = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "verdict": verdict, "notes": notes}
    data = load(topic, course)
    entry = data["exercises"].setdefault(exercise_id, {"state": "unseen", "attempts": [], "unlocks": []})
    entry.setdefault("attempts", []).append(stamp)
    if entry.get("state", "unseen") == "unseen":
        entry["state"] = "attempted"
    entry["updated_at"] = stamp["ts"]
    return save(topic, course, data)


def record_unlock(topic, course, exercise_id, level: str, session: str | None) -> Path:
    stamp = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "level": level, "session": session}
    data = load(topic, course)
    entry = data["exercises"].setdefault(exercise_id, {"state": "unseen", "attempts": [], "unlocks": []})
    entry.setdefault("unlocks", []).append(stamp)
    entry["state"] = "spoiled"
    entry["updated_at"] = stamp["ts"]
    return save(topic, course, data)


def unlocked_this_session(topic, course, exercise_id, session: str | None, level: str) -> tuple[bool, str]:
    """Was this exercise unlocked in this session at this level or above?"""
    data = load(topic, course)
    entry = data["exercises"].get(exercise_id) or {}
    order = {"sketch": 1, "full": 2}
    for unlock in entry.get("unlocks", []):
        if session and unlock.get("session") != session:
            continue
        if not session:
            continue
        if order.get(unlock.get("level", ""), 0) >= order.get(level, 99):
            return True, unlock.get("ts", "")
    return False, ""
