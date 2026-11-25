"""Extraction quality diagnostics and per-source routing decisions.

Measured on this corpus: books whose TeX symbol fonts lack a /ToUnicode map
emit plausible-looking ASCII substitutes (``W`` for ``:``, ``7!`` for ``↦``,
``Š`` for ``≅``). Prose stays readable, math becomes silently wrong. That is
detected here, per source, before anything is indexed.
"""

from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass

# Tokens that only appear when TeX operator/symbol fonts were decoded as ASCII.
STRONG_TOKENS = ("7!", "Š", "†", "‡")
# Weak signals: real text can contain them (e.g. a weight matrix W), so they
# only count when they are dense.
WEAK_TOKENS = (" W ", " D ", " ! ", " ⊂ ", " × ")
MATH_CHARS = "∂∑∫≅≈⊗⊕⟨⟩∈⊆→↦≤≥±∅∪∩≃≡⊂×"

THRESHOLD_OCR = 4.0     # mangled-operator density per 1000 chars
THRESHOLD_WARN = 1.0


@dataclass
class Quality:
    verdict: str            # text | warn | ocr
    reasons: list[str]
    pages: int
    chars_per_page: int
    thin_pages: int
    unicode_per_1k: float
    weak_per_1k: float
    strong_per_1k: float
    fonts: int
    fonts_without_tounicode: int
    math_fonts_unmapped: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _pdffonts(path: str) -> tuple[int, list[str], list[str]]:
    try:
        out = subprocess.run(["pdffonts", path], capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return 0, [], []
    rows = [line.split() for line in out.splitlines()[2:] if line.strip()]
    total = len(rows)
    nouni: list[str] = []
    for r in rows:
        # name type encoding emb sub uni objid id  -> parse from the right,
        # because the type field may be "Type 1" (two tokens).
        if len(r) >= 8 and r[-3] == "no":
            nouni.append(r[0].split("+")[-1])
    mathish = [
        n
        for n in nouni
        if any(k in n.lower() for k in ("cm", "math", "symbol", "lucida", "nuri", "mtmi", "msam", "msbm", "eurm", "eufm"))
    ]
    return total, nouni, mathish


def assess(pdf_path: str, text: str, pages: int | None = None) -> Quality:
    if pages is None:
        pages = text.count("\f") + 1
    pages = max(1, pages)
    nk = max(1.0, len(text) / 1000.0)
    chunks = text.split("\f")
    if chunks and not chunks[-1].strip():
        chunks.pop()          # pdftotext ends with a form feed: not an empty page
    thin = sum(1 for p in chunks if len(p.strip()) < 40)
    strong = sum(text.count(t) for t in STRONG_TOKENS) / nk
    weak = sum(text.count(t) for t in WEAK_TOKENS) / nk
    unic = sum(text.count(c) for c in MATH_CHARS) / nk
    fonts, _nouni, math_unmapped = _pdffonts(pdf_path)

    reasons: list[str] = []
    verdict = "text"
    if strong > 0.8 or weak > THRESHOLD_OCR:
        verdict = "ocr"
        reasons.append(f"mangled math operators ({strong:.2f} strong, {weak:.2f} weak per 1k chars)")
    elif weak > THRESHOLD_WARN:
        verdict = "warn"
        reasons.append(f"possible operator mangling ({weak:.2f} per 1k chars)")
    if thin / pages > 0.3:
        verdict = "ocr"
        reasons.append(f"{thin}/{pages} pages have almost no text layer (likely scanned)")
    if math_unmapped and unic < 0.2 and verdict == "text":
        verdict = "warn"
        reasons.append("math fonts lack ToUnicode (" + ", ".join(math_unmapped[:3]) + ")")

    return Quality(
        verdict=verdict,
        reasons=reasons,
        pages=pages,
        chars_per_page=int(len(text) / pages),
        thin_pages=thin,
        unicode_per_1k=round(unic, 2),
        weak_per_1k=round(weak, 2),
        strong_per_1k=round(strong, 2),
        fonts=fonts,
        fonts_without_tounicode=len(_nouni),
        math_fonts_unmapped=math_unmapped[:6],
    )
