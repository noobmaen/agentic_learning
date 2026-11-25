"""Practice state and card scheduling, isolated from the real notes folder."""

from __future__ import annotations

from datetime import date

import pytest

from learn import cards, config, progress


@pytest.fixture()
def notes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "NOTES", tmp_path)
    monkeypatch.setattr(cards, "PATH", tmp_path / "cards.json")
    return tmp_path


def test_attempt_marks_attempted_and_keeps_history(notes):
    progress.record_attempt("topology", "ct", "ct-w1-e1", "gap", "missed injectivity")
    progress.record_attempt("topology", "ct", "ct-w1-e1", "pass", "fixed")
    entry = progress.get("topology", "ct", "ct-w1-e1")
    assert entry["state"] == "attempted"
    assert [a["verdict"] for a in entry["attempts"]] == ["gap", "pass"]


def test_unlock_is_spoiled_and_session_scoped(notes):
    progress.record_unlock("topology", "ct", "ct-w1-e2", "full", "ses_a")
    entry = progress.get("topology", "ct", "ct-w1-e2")
    assert entry["state"] == "spoiled"
    assert entry["unlocks"][0]["level"] == "full"
    ok, _ = progress.unlocked_this_session("topology", "ct", "ct-w1-e2", "ses_a", "sketch")
    assert ok
    other, _ = progress.unlocked_this_session("topology", "ct", "ct-w1-e2", "ses_b", "sketch")
    assert not other


def test_solved_is_sticky_until_changed(notes):
    progress.record("topology", "ct", "ct-w1-e3", state="solved")
    assert progress.get("topology", "ct", "ct-w1-e3")["state"] == "solved"
    progress.record("topology", "ct", "ct-w1-e3", state="attempted")
    assert progress.get("topology", "ct", "ct-w1-e3")["state"] == "attempted"


def test_cards_due_and_interval_growth(notes):
    card = cards.add("What is $\\pi_1(S^1)$?", "$\\mathbb{Z}$", "hatcher p.29", "topology")
    assert [c["id"] for c in cards.due()] == [card["id"]]
    first = cards.review(card["id"], 2)
    assert first["interval"] >= 1
    assert cards.due() == []
    second = cards.review(card["id"], 2)
    assert second["interval"] >= first["interval"]
    failed = cards.review(card["id"], 0)
    assert failed["interval"] == 0
    assert failed["due"] == date.today().isoformat()
    assert cards.due()  # immediately due again


def test_grade_easy_extends_beyond_good(notes):
    card = cards.add("q", "a")
    good = cards.review(card["id"], 2)["interval"]
    easy = cards.review(card["id"], 3)["interval"]
    assert easy >= good
