"""Mistral OCR for sources whose text layer mangles math.

Cached per page under ``index/ocr/<source_id>/pNNNN.md``: a page is billed once,
and adding sources never re-OCR pages already processed.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import config

API = "https://api.mistral.ai/v1/ocr"


def api_key() -> str | None:
    key = os.environ.get("MISTRAL_API_KEY")
    if key:
        return key
    auth = Path.home() / ".local/share/opencode/auth.json"
    if auth.exists():
        try:
            data = json.loads(auth.read_text())
            return (data.get("mistral") or {}).get("key")
        except Exception:
            return None
    return None


def render_png(pdf: str | Path, page: int, dpi: int = 200) -> bytes:
    import tempfile

    with tempfile.TemporaryDirectory(dir=config.INDEX) as tmp:
        root = Path(tmp) / "page"
        proc = subprocess.run(
            ["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(dpi), "-png",
             "-singlefile", str(pdf), str(root)],
            capture_output=True,
        )
        out = root.with_suffix(".png")
        if proc.returncode != 0 or not out.exists():
            raise RuntimeError(
                f"pdftoppm failed for page {page}: {proc.stderr.decode()[:200]}"
            )
        return out.read_bytes()


def ocr_png(png: bytes, key: str, model: str = "mistral-ocr-latest", attempts: int = 3) -> str:
    payload = {
        "model": model,
        "document": {"type": "image_url", "image_url": "data:image/png;base64," + base64.b64encode(png).decode()},
    }
    last: Exception | None = None
    for attempt in range(attempts):
        req = urllib.request.Request(
            API,
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.load(resp)
            return "\n\n".join(p.get("markdown", "") for p in data.get("pages", []))
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"OCR HTTP {exc.code}: {exc.read()[:300]!r}") from exc
        except Exception as exc:  # network hiccup
            last = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"OCR failed after {attempts} attempts: {last}")


def cache_path(key: str, page: int) -> Path:
    """Content-addressed: the key is the source sha256 prefix, so renames and
    alias changes never re-bill pages."""
    return config.OCR_DIR / key / f"p{page:04d}.md"


def cached_pages(key: str) -> dict[int, str]:
    out: dict[int, str] = {}
    d = config.OCR_DIR / key
    if not d.exists():
        return out
    for f in sorted(d.glob("p*.md")):
        try:
            out[int(f.stem[1:])] = f.read_text(encoding="utf-8")
        except Exception:
            continue
    return out


def ensure(cache_key: str, pdf: str | Path, pages: int, workers: int = 4,
           limit: int | None = None, progress=None, only: list[int] | None = None) -> dict[int, str]:
    """OCR pages of ``pdf`` not already cached. Returns {page: markdown}.

    ``only`` restricts work to a page subset (documents that are partly scans),
    which keeps cost proportional to the pages that actually need OCR.
    """
    if not re.fullmatch(r"[0-9a-f]{16}", cache_key):
        raise RuntimeError(f"OCR cache key must be a sha256 prefix, got {cache_key!r}")
    config.OCR_DIR.mkdir(parents=True, exist_ok=True)
    done = cached_pages(cache_key)
    wanted = set(only) if only else None
    todo = [p for p in range(1, pages + 1)
            if p not in done and (wanted is None or p in wanted)]
    if limit is not None:
        todo = todo[:limit]
    if not todo:
        return done
    api = api_key()
    if not api:
        raise RuntimeError("no Mistral API key (set MISTRAL_API_KEY or run `opencode auth login mistral`)")

    total, finished = len(todo), 0

    def work(page: int) -> tuple[int, str]:
        png = render_png(pdf, page)
        return page, ocr_png(png, api)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(work, p): p for p in todo}
        for fut in as_completed(futures):
            page, markdown = fut.result()
            path = cache_path(cache_key, page)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(markdown, encoding="utf-8")
            done[page] = markdown
            finished += 1
            if progress and (finished % 25 == 0 or finished == total):
                progress(finished, total)
    return done
