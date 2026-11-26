"""Gap register: things not yet understood, with provenance and a review loop.

Distinct from notes (understanding already achieved) and cards (facts chosen for
memorisation). A gap closes only when the student explains it back, which is why
resolution is a separate step from review.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import date, timedelta
from pathlib import Path

from . import config, srs

PATH = config.NOTES / "gaps.json"


def _load() -> dict:
    if not PATH.exists():
        return {"gaps": []}
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"gaps": []}


def _save(data: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def add(title: str, question: str = "", source_id: str = "", page: str = "",
        section: str = "", quote: str = "", topic: str = "", course: str = "") -> dict:
    data = _load()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    gid = "g" + hashlib.sha1(f"{title}{stamp}".encode()).hexdigest()[:7]
    gap = {
        "id": gid,
        "title": title.strip(),
        "question": question.strip(),
        "source_id": source_id,
        "page": str(page),
        "section": section,
        "quote": quote.strip(),
        "topic": topic,
        "course": course,
        "status": "open",
        "resolution": "",
        "added": stamp,
        # a fresh gap is not due immediately: it comes back next session
        "due": (date.today() + timedelta(days=1)).isoformat(),
        "interval": 0,
        "ease": 2.5,
        "reviews": [],
        "last_reviewed": "",
    }
    data["gaps"].append(gap)
    _save(data)
    return gap


def get(gap_id: str) -> dict | None:
    for gap in _load()["gaps"]:
        if gap["id"] == gap_id:
            return gap
    return None


def open_gaps(topic: str | None = None, course: str | None = None,
              limit: int = 40) -> list[dict]:
    gaps = [g for g in _load()["gaps"] if g.get("status") == "open"]
    if topic:
        gaps = [g for g in gaps if g.get("topic") == topic]
    if course:
        gaps = [g for g in gaps if g.get("course") == course]
    gaps.sort(key=lambda g: g.get("added", ""))
    return gaps[:limit]


def due(limit: int = 10, topic: str | None = None) -> list[dict]:
    today = date.today().isoformat()
    gaps = [g for g in open_gaps(topic=topic, limit=10_000) if g.get("due", today) <= today]
    gaps.sort(key=lambda g: (g.get("due", ""), g.get("added", "")))
    return gaps[:limit]


def review(gap_id: str, grade: int, note: str = "") -> dict | None:
    data = _load()
    for gap in data["gaps"]:
        if gap["id"] != gap_id:
            continue
        interval, ease = srs.next_state(int(gap.get("interval", 0)), gap.get("ease", 2.5), int(grade))
        gap["interval"] = interval
        gap["ease"] = ease
        gap["due"] = (date.today() + timedelta(days=interval)).isoformat()
        gap["last_reviewed"] = date.today().isoformat()
        gap.setdefault("reviews", []).append(
            {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "grade": int(grade), "note": note}
        )
        _save(data)
        return gap
    return None


def resolve(gap_id: str, resolution: str) -> dict | None:
    data = _load()
    for gap in data["gaps"]:
        if gap["id"] != gap_id:
            continue
        gap["status"] = "resolved"
        gap["resolution"] = resolution.strip()
        gap["closed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        _save(data)
        return gap
    return None


def summary() -> dict:
    gaps = _load()["gaps"]
    today = date.today().isoformat()
    open_ = [g for g in gaps if g.get("status") == "open"]
    return {
        "total": len(gaps),
        "open": len(open_),
        "due": len([g for g in open_ if g.get("due", today) <= today]),
        "resolved": len([g for g in gaps if g.get("status") == "resolved"]),
    }
