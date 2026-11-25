"""Repo paths and user configuration (sources.toml)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(os.environ.get("LEARN_ROOT", Path(__file__).resolve().parents[1]))
SOURCES = ROOT / "sources"
INDEX = ROOT / "index"
NOTES = ROOT / "notes"
DB_PATH = INDEX / "learn.db"
OCR_DIR = INDEX / "ocr"
PAGES_DIR = INDEX / "pages"
CONFIG_PATH = ROOT / "sources.toml"

SCHEMA_VERSION = 1


@dataclass
class SourceOverride:
    alias: str | None = None
    topic: str | None = None
    course: str | None = None
    kind: str | None = None
    ocr: str | None = None  # auto | always | never
    page_offset: int = 0
    page_label_start: int | None = None
    solution_pages: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class Config:
    defaults: dict = field(default_factory=dict)
    overrides: dict[str, SourceOverride] = field(default_factory=dict)

    def override(self, rel_posix: str) -> SourceOverride:
        if rel_posix in self.overrides:
            return self.overrides[rel_posix]
        stem = Path(rel_posix).stem
        for key, value in self.overrides.items():
            if Path(key).stem == stem:
                return value
        return SourceOverride()


def load_config(path: Path | None = None) -> Config:
    path = path or CONFIG_PATH
    if not path.exists():
        return Config()
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    overrides: dict[str, SourceOverride] = {}
    for rel, values in (raw.get("sources") or {}).items():
        pages = values.get("solution_pages") or []
        overrides[rel] = SourceOverride(
            alias=values.get("alias"),
            topic=values.get("topic"),
            course=values.get("course"),
            kind=values.get("kind"),
            ocr=values.get("ocr"),
            page_offset=int(values.get("page_offset", 0)),
            page_label_start=values.get("page_label_start"),
            solution_pages=[tuple(p) for p in pages],
        )
    defaults = raw.get("defaults") or {}
    defaults.setdefault("ocr", "auto")
    return Config(defaults=defaults, overrides=overrides)


def ensure_dirs() -> None:
    for d in (INDEX, OCR_DIR, PAGES_DIR, NOTES):
        d.mkdir(parents=True, exist_ok=True)


def rel(path: Path) -> str:
    return path.resolve().relative_to(SOURCES.resolve()).as_posix()
