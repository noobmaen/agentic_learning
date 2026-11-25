"""Plain-text sources: Typst, LaTeX and Markdown.

These carry exact mathematics, so they beat the PDF text layer where both exist
(the PDF stays available for page rendering). Typst math is converted to LaTeX
because the tutor must speak LaTeX.
"""

from __future__ import annotations

import re
from pathlib import Path

MATH_WORDS = {
    "dots": r"\dots", "dot": r"\cdot", "times": r"\times", "div": r"\div",
    "plus.minus": r"\pm", "minus.plus": r"\mp",
    "->": r"\to", "arrow": r"\to", "=>": r"\Rightarrow", "<=>": r"\Leftrightarrow",
    "<-": r"\leftarrow", "|->": r"\mapsto",
    "!=": r"\neq", "<=": r"\leq", ">=": r"\geq", "approx": r"\approx",
    "equiv": r"\equiv", "prop": r"\propto", "in": r"\in", "in.not": r"\notin",
    "subset": r"\subset", "subset.eq": r"\subseteq", "supset": r"\supset",
    "union": r"\cup", "sect": r"\cap", "emptyset": r"\emptyset",
    "oo": r"\infty", "infinity": r"\infty",
    "RR": r"\mathbb{R}", "NN": r"\mathbb{N}", "ZZ": r"\mathbb{Z}",
    "QQ": r"\mathbb{Q}", "CC": r"\mathbb{C}", "BB": r"\mathbb{B}", "PP": r"\mathbb{P}",
    "alpha": r"\alpha", "beta": r"\beta", "gamma": r"\gamma", "delta": r"\delta",
    "epsilon": r"\epsilon", "eta": r"\eta", "theta": r"\theta", "lambda": r"\lambda",
    "mu": r"\mu", "nu": r"\nu", "xi": r"\xi", "pi": r"\pi", "rho": r"\rho",
    "sigma": r"\sigma", "tau": r"\tau", "phi": r"\phi", "psi": r"\psi", "omega": r"\omega",
    "Gamma": r"\Gamma", "Delta": r"\Delta", "Theta": r"\Theta", "Lambda": r"\Lambda",
    "Pi": r"\Pi", "Sigma": r"\Sigma", "Phi": r"\Phi", "Psi": r"\Psi", "Omega": r"\Omega",
    "sum": r"\sum", "prod": r"\prod", "integral": r"\int", "lim": r"\lim",
    "partial": r"\partial", "nabla": r"\nabla", "forall": r"\forall", "exists": r"\exists",
    "angle": r"\angle", "perp": r"\perp", "parallel": r"\parallel",
    "floor.l": r"\lfloor", "floor.r": r"\rfloor", "ceil.l": r"\lceil", "ceil.r": r"\rceil",
    "approx.eq": r"\simeq", "tilde.op": r"\sim", "compose": r"\circ",
    "tilde": r"\tilde", "hat": r"\hat", "bar": r"\bar", "vec": r"\vec",
    "le": r"\leq", "ge": r"\geq", "lt": "<", "gt": ">", "eq": "=",
    "plus": "+", "minus": "-", "and": r"\land", "or": r"\lor", "qed": r"\square",
}

FUNCS = {
    "bold": r"\mathbf", "upright": r"\mathrm", "cal": r"\mathcal", "bb": r"\mathbb",
    "op": r"\operatorname", "text": r"\text", "sqrt": r"\sqrt",
    "abs": r"\lvert", "norm": r"\lVert", "floor": r"\lfloor", "ceil": r"\lceil",
    "exp": r"\exp", "log": r"\log", "ln": r"\ln", "sin": r"\sin", "cos": r"\cos",
    "tan": r"\tan", "argmin": r"\operatorname{argmin}", "argmax": r"\operatorname{argmax}",
    "max": r"\max", "min": r"\min",
}


def _typst_math(body: str, macros: dict[str, tuple[list[str], str]]) -> str:
    # user macros: #let vct(x) = $bold(#x)$
    for name, (params, expansion) in macros.items():
        pattern = re.compile(r"\b" + re.escape(name) + r"\(([^()]*)\)")
        for _ in range(3):
            m = pattern.search(body)
            if not m:
                break
            args = [a.strip() for a in m.group(1).split(",")]
            repl = expansion
            for i, p in enumerate(params):
                repl = repl.replace("#" + p, args[i] if i < len(args) else "")
            body = body[: m.start()] + repl + body[m.end():]

    for name, cmd in FUNCS.items():
        body = re.sub(r"\b" + re.escape(name) + r"\(", lambda m, c=cmd: c + "(", body)
    for _ in range(3):
        body = re.sub(r"(\\[A-Za-z]+)\(([^()]*)\)", r"\1{\2}", body)
    body = body.replace("thick", r"\quad").replace("thin", r"\,").replace("wide", r"\quad")
    for word in sorted(MATH_WORDS, key=len, reverse=True):
        body = re.sub(r"(?<![\\A-Za-z])" + re.escape(word) + r"(?![A-Za-z])",
                      lambda m, w=word: MATH_WORDS[w], body)
    body = body.replace("#", "").replace(r"\quad.", ".")
    return re.sub(r"\s+", " ", body).strip()


def _strip_calls(src: str) -> str:
    """Remove #let/#show/#import/#set statements, including multi-line calls."""
    out, depth, skipping, pending = [], 0, False, False
    for line in src.splitlines():
        stripped = line.lstrip()
        if not skipping and (stripped.startswith("#let ") or stripped.startswith("#show")
                             or stripped.startswith("#import") or stripped.startswith("#set")
                             or stripped.startswith("//")):
            skipping = True
            depth = line.count("(") - line.count(")")
            if depth <= 0 and not line.rstrip().endswith(","):
                skipping = False
            continue
        if skipping:
            depth += line.count("(") - line.count(")")
            if depth <= 0:
                skipping = False
            continue
        out.append(line)
    _ = pending
    return "\n".join(out)


def typst_to_text(src: str) -> str:
    macros: dict[str, tuple[list[str], str]] = {}
    for m in re.finditer(r"#let\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*=\s*\$([^$]*)\$", src):
        params = [p.strip() for p in m.group(2).split(",")]
        macros[m.group(1)] = (params, m.group(3))

    text = _strip_calls(src)
    text = re.sub(r"#pagebreak\(\)", "\n\n", text)
    text = re.sub(r"#(?:v|h|align|box|pad|block)\([^)]*\)", " ", text)
    text = re.sub(r"#figure\([^)]*\)", " ", text)
    text = re.sub(r"#image\([^)]*\)", " [figure] ", text)
    text = re.sub(r"#link\([^)]*\)\[([^\]]*)\]", r"\1", text)
    text = re.sub(r"#link\([^)]*\)", "", text)
    text = re.sub(r"#smallcaps\[([^\]]*)\]", r"\1", text)
    text = re.sub(r"#(?:ref|cite)\([^)]*\)", "", text)
    text = re.sub(r"#([A-Za-z_][A-Za-z0-9_]*)\[([^\]]*)\]", r"\2", text)  # #emph[x] -> x
    text = re.sub(r"@[A-Za-z0-9_:.-]+", "", text)                          # citations
    text = re.sub(r"<[A-Za-z0-9_:.-]+>", "", text)                         # labels
    text = re.sub(r"`([^`]*)`", r"\1", text)

    # headings: = X -> '## X' (level preserved as hash count)
    def heading(m):
        return "\n## " + m.group(2).strip() + "\n"

    text = re.sub(r"(?m)^(\s*)(=+)\s+(.*)$", lambda m: heading(m) if False else "\n## " + m.group(3).strip() + "\n", text)

    # math: $...$ (display when padded with spaces)
    def math(m):
        inner = m.group(1)
        latex = _typst_math(inner, macros)
        display = inner.startswith(" ") or inner.endswith(" ")
        return ("\n$$\n" if display else "$") + latex + ("\n$$\n" if display else "$")

    parts = re.split(r"(\$[^$]*\$)", text)
    for i, part in enumerate(parts):
        if part.startswith("$"):
            continue
        part = re.sub(r"(?<![A-Za-z0-9])_([^_\n]{1,80})_(?![A-Za-z0-9])", r"\1", part)
        part = re.sub(r"\*([^*\n]{1,80})\*", r"\1", part)
        part = part.replace("\\\n", "\n").replace(" \\ ", " ")
        parts[i] = part
    text = "".join(parts)

    text = re.sub(r"\$([^$]*)\$", math, text, flags=re.S)
    text = text.replace("\\[", "").replace("\\]", "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def markdown_to_text(src: str) -> str:
    src = re.sub(r"(?s)^---\n.*?\n---\n", "", src)
    return re.sub(r"\n{3,}", "\n\n", src).strip()


def latex_to_text(src: str) -> str:
    src = re.sub(r"(?s)\\begin\{document\}(.*)\\end\{document\}", r"\1", src)
    src = re.sub(r"(?m)^\s*%.*$", "", src)
    src = re.sub(r"\\(?:section|chapter)\*?\{([^}]*)\}", r"\n## \1\n", src)
    src = re.sub(r"\\(?:subsection)\*?\{([^}]*)\}", r"\n### \1\n", src)
    src = re.sub(r"(?m)^\s*\\(?:usepackage|documentclass|newcommand|renewcommand)(\[[^\]]*\])?\{[^}]*\}(\[[^\]]*\])?\{[^}]*\}\s*$", "", src)
    src = re.sub(r"(?m)^\s*\\(?:usepackage|documentclass).*$", "", src)
    src = re.sub(r"\\(?:begin|end)\{(?:itemize|enumerate|quote|center|abstract)\}", "", src)
    src = re.sub(r"\n{3,}", "\n\n", src)
    return src.strip()


def load(path: Path) -> str:
    src = path.read_text(encoding="utf-8", errors="replace")
    suffix = path.suffix.lower()
    if suffix == ".typ":
        return typst_to_text(src)
    if suffix in (".md", ".markdown"):
        return markdown_to_text(src)
    if suffix == ".tex":
        return latex_to_text(src)
    return src


def sections_from_headings(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for m in re.finditer(r"(?m)^##\s+(.+)$", text):
        out.append((1, m.group(1).strip()[:160]))
    return out


PROBLEM_HEADING = re.compile(r"(?m)^##\s+(?:Problem|Exercise|Aufgabe)\s+(\d+(?:\.\d+)*)\s*:?\s*(.*)$", re.I)


def split_problems(text: str) -> list[tuple[str, str]]:
    """[(number, statement)] from '## Problem 2.1: title' style headings."""
    marks = list(PROBLEM_HEADING.finditer(text))
    out: list[tuple[str, str]] = []
    for i, m in enumerate(marks):
        start = m.end()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[start:end].strip()
        title = m.group(2).strip()
        statement = (title + ("\n\n" if title and body else "") + body).strip()
        if len(statement) > 30:
            out.append((m.group(1), statement))
    return out
