"""Text normalization for the search index.

Two goals: (1) make ``pi_1``, ``π₁``, ``\\pi_1`` and ``pi1`` find each other;
(2) keep the verbatim display text untouched so quotes stay faithful.
"""

from __future__ import annotations

import re
import unicodedata

SYMBOLS = {
    "π": " pi ", "Π": " pi product ", "∑": " sum ", "Σ": " sigma ", "σ": " sigma ",
    "∂": " partial ", "∇": " nabla ", "∫": " integral ", "√": " sqrt ", "∞": " infinity ",
    "≅": " isomorphic cong ", "≃": " homotopy_equivalent simeq ", "≈": " approx ",
    "≡": " congruent equiv ", "≤": " le ", "≥": " ge ", "≠": " ne ", "±": " pm ",
    "⊂": " subset ", "⊆": " subseteq ", "∈": " in member ", "∉": " notin ",
    "∪": " union ", "∩": " intersection ", "∅": " empty ", "→": " to arrow ",
    "↦": " maps_to mapsto ", "⇒": " implies ", "⇔": " iff ", "↔": " iff ",
    "⊗": " tensor otimes ", "⊕": " direct_sum oplus ", "∘": " compose circ ",
    "×": " times product ", "·": " cdot ", "⟨": " angle ", "⟩": " angle ",
    "⊔": " disjoint_union sqcup ", "⊓": " sqcap ", "⊙": " odot ",
    "α": " alpha ", "β": " beta ", "γ": " gamma ", "δ": " delta ", "ε": " epsilon ",
    "ζ": " zeta ", "η": " eta ", "θ": " theta ", "ι": " iota ", "κ": " kappa ",
    "λ": " lambda ", "μ": " mu ", "ν": " nu ", "ξ": " xi ", "ρ": " rho ",
    "τ": " tau ", "φ": " phi ", "χ": " chi ", "ψ": " psi ", "ω": " omega ",
    "Δ": " delta ", "Γ": " gamma ", "Λ": " lambda ", "Φ": " phi ", "Ψ": " psi ",
    "Ω": " omega ", "ℤ": " z integers ", "ℝ": " r reals ", "ℂ": " c complex ",
    "ℕ": " n naturals ", "ℚ": " q rationals ", "ℙ": " p projective ",
    "₀": "_0 ", "₁": "_1 ", "₂": "_2 ", "₃": "_3 ", "₄": "_4 ", "₅": "_5 ",
    "₆": "_6 ", "₇": "_7 ", "₈": "_8 ", "₉": "_9 ", "⁰": "^0 ", "¹": "^1 ",
    "²": "^2 ", "³": "^3 ", "⁴": "^4 ", "⁵": "^5 ", "⁻": "^- ",
}

LATEX_WORDS = {
    "pi": "pi", "sigma": "sigma", "sum": "sum", "partial": "partial", "nabla": "nabla",
    "infty": "infinity", "cong": "isomorphic cong", "simeq": "homotopy_equivalent simeq",
    "approx": "approx", "equiv": "congruent equiv", "subset": "subset", "subseteq": "subseteq",
    "in": "in member", "notin": "notin", "cup": "union", "cap": "intersection",
    "emptyset": "empty", "to": "to arrow", "rightarrow": "to arrow", "longrightarrow": "to arrow",
    "mapsto": "maps_to mapsto", "Rightarrow": "implies", "Leftrightarrow": "iff",
    "iff": "iff", "otimes": "tensor otimes", "oplus": "direct_sum oplus",
    "circ": "compose circ", "times": "times product", "cdot": "cdot",
    "langle": "angle", "rangle": "angle", "sqcup": "disjoint_union sqcup",
    "mathbb": "", "mathcal": "", "mathbf": "", "mathrm": "", "operatorname": "",
    "text": "", "textbf": "", "mathit": "", "mathsf": "", "frac": "frac",
    "alpha": "alpha", "beta": "beta", "gamma": "gamma", "delta": "delta",
    "epsilon": "epsilon", "varepsilon": "epsilon", "zeta": "zeta", "eta": "eta",
    "theta": "theta", "iota": "iota", "kappa": "kappa", "lambda": "lambda",
    "mu": "mu", "nu": "nu", "xi": "xi", "rho": "rho", "tau": "tau", "phi": "phi",
    "chi": "chi", "psi": "psi", "omega": "omega", "Gamma": "gamma", "Delta": "delta",
    "Lambda": "lambda", "Phi": "phi", "Psi": "psi", "Omega": "omega", "Pi": "pi",
    "ker": "kernel ker", "operatorname_ker": "kernel ker", "im": "image im",
    "hom": "hom", "mathbb_Z": "z integers", "mathbb_R": "r reals",
}

LATEX_CMD = re.compile(r"\\([A-Za-z]+)")
SCRIPT = re.compile(r"([_^])\s*\{([^{}]{1,20})\}")
SCRIPT_BARE = re.compile(r"([A-Za-z0-9])\s*([_^])\s*([A-Za-z0-9]{1,4})")


def _subscripts(text: str) -> str:
    return "".join(SYMBOLS.get(ch, ch) for ch in text)


def _glue_scripts(text: str) -> str:
    prev = None
    while prev != text:
        prev = text
        text = SCRIPT_BARE.sub(lambda m: m.group(1) + m.group(2) + m.group(3), text)
    return text


def search_text(text: str) -> str:
    """Normalize for FTS: symbol names folded in, LaTeX commands expanded."""
    text = _subscripts(text)
    for cmd, words in LATEX_WORDS.items():
        text = re.sub(r"\\" + cmd + r"(?![A-Za-z])", " " + words + " ", text)
    text = LATEX_CMD.sub(" ", text)
    text = SCRIPT.sub(lambda m: m.group(1) + m.group(2), text)
    text = _glue_scripts(text)
    text = text.replace("$", " ").replace("{", " ").replace("}", " ")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9_^]+", " ", text)
    out: list[str] = []
    for tok in text.split():
        out.append(tok)
        if "_" in tok or "^" in tok:
            base = re.sub(r"[_^]", "", tok)
            out.append(base)
            head, _, tail = re.split(r"([_^])", tok, maxsplit=1)
            out.extend([head, tail])
    return " ".join(dict.fromkeys(out))


def tokens(text: str) -> list[str]:
    return search_text(text).split()


KEY_TOKENS = {"the", "a", "an", "of", "in", "is", "to", "and", "for", "on", "as", "by",
              "with", "that", "this", "it", "be", "are", "we", "let", "at", "or", "its"}


def fts_and(text: str) -> str | None:
    toks = tokens(text)
    if not toks:
        return None
    return " ".join(f'"{t}"' for t in toks)


def fts_or(text: str) -> str | None:
    toks = [t for t in tokens(text) if t not in KEY_TOKENS]
    if not toks:
        toks = tokens(text)
    if not toks:
        return None
    return " OR ".join(f'"{t}"' for t in toks[:24])


def flat(text: str) -> str:
    """Punctuation-insensitive canonical form for exact quoting checks."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def window(display: str, query: str, width: int = 700) -> str:
    """A readable snippet of display text around the first query hit."""
    low = display.lower()
    for tok in sorted(set(tokens(query)), key=len, reverse=True)[:8]:
        if len(tok) < 3:
            continue
        i = low.find(tok)
        if i < 0:
            continue
        start = max(0, i - width // 3)
        # prefer a sentence/paragraph boundary near the window start
        for sep in ("\n", ". ", "; "):
            j = display.rfind(sep, max(0, start - 200), i)
            if j >= 0:
                start = j + len(sep)
                break
        end = min(len(display), start + width)
        snippet = display[start:end].strip()
        return ("…" if start else "") + snippet + ("…" if end < len(display) else "")
    return display[:width].strip() + ("…" if len(display) > width else "")
