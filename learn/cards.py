"""Recall cards with light spaced repetition (notes/cards.json)."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import date, timedelta
from pathlib import Path

from . import config

PATH = config.NOTES / "cards.json"


def _load() -> dict:
    if not PATH.exists():
        return {"cards": []}
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"cards": []}


def _save(data: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def add(question: str, answer: str, ref: str = "", topic: str = "") -> dict:
    data = _load()
    cid = "c" + hashlib.sha1((topic + question).encode()).hexdigest()[:8]
    for card in data["cards"]:
        if card["id"] == cid:
            card.update({"answer": answer, "ref": ref})
            _save(data)
            return card
    card = {
        "id": cid, "question": question, "answer": answer, "ref": ref, "topic": topic,
        "due": date.today().isoformat(), "interval": 0, "ease": 2.5, "reps": 0,
    }
    data["cards"].append(card)
    _save(data)
    return card


def due(limit: int = 10, topic: str | None = None) -> list[dict]:
    today = date.today().isoformat()
    cards = [c for c in _load()["cards"] if c.get("due", today) <= today]
    if topic:
        cards = [c for c in cards if c.get("topic") == topic]
    cards.sort(key=lambda c: (c.get("due", ""), c.get("reps", 0)))
    return cards[:limit]


def review(card_id: str, grade: int) -> dict | None:
    """grade: 0 again, 1 hard, 2 good, 3 easy."""
    data = _load()
    for card in data["cards"]:
        if card["id"] != card_id:
            continue
        ease = float(card.get("ease", 2.5))
        interval = int(card.get("interval", 0))
        if grade <= 0:
            interval = 0
            ease = max(1.3, ease - 0.2)
        else:
            ease = max(1.3, min(3.2, ease + (0.15 if grade == 3 else -0.15 if grade == 1 else 0)))
            interval = 1 if interval == 0 else max(1, round(interval * ease * (0.6 if grade == 1 else 1.0)))
        card["interval"] = interval
        card["ease"] = round(ease, 2)
        card["reps"] = int(card.get("reps", 0)) + 1
        card["due"] = (date.today() + timedelta(days=interval)).isoformat()
        card["last_reviewed"] = date.today().isoformat()
        _save(data)
        return card
    return None


def summary() -> dict:
    cards = _load()["cards"]
    today = date.today().isoformat()
    due_today = [c for c in cards if c.get("due", today) <= today]
    return {"total": len(cards), "due": len(due_today)}
