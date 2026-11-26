"""Gap register: capture, review, and closing only by explanation."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from learn import config, gaps, srs


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "NOTES", tmp_path)
    monkeypatch.setattr(gaps, "PATH", tmp_path / "gaps.json")
    return tmp_path / "gaps.json"


def test_new_gap_is_open_and_not_due_today(store):
    gap = gaps.add("Theorem 6.5 diagram", question="why is the map zero?",
                   source_id="ct-lect06", page="4", topic="topology")
    assert gap["status"] == "open"
    assert gap["due"] == (date.today() + timedelta(days=1)).isoformat()
    assert [g["id"] for g in gaps.open_gaps()] == [gap["id"]]
    assert gaps.due() == []


def test_review_reschedules_but_keeps_it_open(store):
    gap = gaps.add("Mayer-Vietoris naturality")
    reviewed = gaps.review(gap["id"], 2)
    assert reviewed["interval"] >= 1
    assert reviewed["due"] > date.today().isoformat()
    assert reviewed["status"] == "open"          # reviewing is not understanding
    assert gaps.get(gap["id"])["reviews"][0]["grade"] == 2


def test_failed_review_makes_it_due_again(store):
    gap = gaps.add("snake lemma connecting map")
    gaps.review(gap["id"], 2)
    gaps.review(gap["id"], 0)
    assert gaps.get(gap["id"])["due"] == date.today().isoformat()
    assert [g["id"] for g in gaps.due()] == [gap["id"]]


def test_resolve_requires_text_and_leaves_open_list(store):
    gap = gaps.add("compactness vs sequential compactness")
    gaps.resolve(gap["id"], "explained: in metric spaces they agree, not in general")
    assert gaps.get(gap["id"])["status"] == "resolved"
    assert gaps.open_gaps() == []
    assert gaps.summary()["resolved"] == 1


def test_topic_filter(store):
    gaps.add("a", topic="topology")
    gaps.add("b", topic="machine learning")
    assert len(gaps.open_gaps(topic="topology")) == 1
    assert len(gaps.open_gaps()) == 2


def test_shared_scheduler_matches_cards():
    interval, ease = srs.next_state(0, 2.5, 2)
    assert interval == 1 and ease == 2.5
    good, _ = srs.next_state(10, 2.5, 2)
    hard, hard_ease = srs.next_state(10, 2.5, 1)
    easy, _ = srs.next_state(10, 2.5, 3)
    assert hard < good < easy          # ordering of grades
    assert hard_ease < 2.5             # hard lowers ease
    lapse, lapse_ease = srs.next_state(10, 2.5, 0)
    assert lapse == 0 and lapse_ease < 2.5
