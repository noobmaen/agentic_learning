"""OCR cache safety: the cache key must never become a credential."""

from __future__ import annotations

import re

import pytest

from learn import config, ocr


@pytest.fixture()
def ocr_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OCR_DIR", tmp_path / "ocr")
    monkeypatch.setattr(ocr, "render_png", lambda pdf, page, dpi=200: b"png")
    monkeypatch.setattr(ocr, "ocr_png", lambda png, api, **kw: "page text")
    monkeypatch.setattr(ocr, "api_key", lambda: "mstrl_supersecretkeyvalue")
    return tmp_path / "ocr"


def test_cache_paths_use_the_hash_not_the_api_key(ocr_dir):
    key = "0123456789abcdef"
    ocr.ensure(key, "book.pdf", 2, workers=1)
    files = sorted(p.name for p in (ocr_dir / key).glob("p*.md"))
    assert files == ["p0001.md", "p0002.md"]
    assert not any("mstrl" in p.name for p in ocr_dir.iterdir())


def test_rejects_non_hash_keys(ocr_dir):
    with pytest.raises(RuntimeError):
        ocr.ensure("mstrl_secret", "book.pdf", 1)


def test_only_subset_is_ocrd(ocr_dir):
    key = "fedcba9876543210"
    ocr.ensure(key, "book.pdf", 4, workers=1, only=[2, 4])
    assert sorted(p.name for p in (ocr_dir / key).glob("p*.md")) == ["p0002.md", "p0004.md"]


def test_cached_pages_are_not_billed_twice(ocr_dir, monkeypatch):
    key = "aaaabbbbccccdddd"
    calls = []
    monkeypatch.setattr(ocr, "ocr_png", lambda png, api, **kw: calls.append(1) or "text")
    ocr.ensure(key, "book.pdf", 3, workers=1)
    ocr.ensure(key, "book.pdf", 3, workers=1)
    assert len(calls) == 3
