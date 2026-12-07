"""Figures of an imported question redrawn in TikZ, like the bank's own figures: crisp at any size, easy to change.

The AI writes each drawing in the question itself, right after the mark of the image it redraws:
    [Image 2]
    \\begin{tikzpicture} … \\end{tikzpicture}
(a top-level `tikz:` block by image number, the earlier format, is still read). Another AI (ChatGPT, Claude…) sees
the document; the local AI gets the images with the prompt when its model reads images, and the vision model of
Paramètres redraws any image still missing (`draw`). Where a drawing is missing, or does not compile, the
document's image is used.
"""
from __future__ import annotations

import re
import textwrap
from typing import Any

TIKZ_RE = re.compile(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}", re.S)
MAX_DRAWN = 12      # images redrawn by the local vision model for one import

PROMPT = r"""Redessine ce schéma de physique (cégep) en TikZ pour pdflatex.
Réponds UNIQUEMENT avec un environnement \begin{tikzpicture} … \end{tikzpicture}, sans autre texte.
Bibliothèques permises : patterns, decorations.pathmorphing, arrows.meta (rien d'autre, pas de \usetikzlibrary).
Garde la disposition, les objets (blocs, ressorts : decorate,decoration={coil,segment length=4pt} ; sols :
pattern=north east lines ; flèches : -{Stealth}), les axes et les étiquettes ($m$, $k$, \qty{12}{cm}…) du schéma.
Largeur d'environ 8 cm au plus. Pas de couleurs vives, pas de \includegraphics."""


def clean(code: Any) -> str | None:
    """The tikzpicture of an answer, or None: no \\includegraphics, no file access, balanced braces."""
    m = TIKZ_RE.search(str(code or ""))
    if not m:
        return None
    t = m.group(0).strip()
    if re.search(r"\\(includegraphics|input|include|write|openout|read|immediate|usetikzlibrary|usepackage)\b", t):
        return None
    if t.count("{") != t.count("}"):
        return None
    return t


# a drawing written in the question itself, right after the mark of the image it redraws:
#   [Image 2]
#   \begin{tikzpicture} … \end{tikzpicture}
_INLINE = re.compile(r"(\[\s*Image\s+(\d+)[^\]]*\])[ \t]*\n?\s*(?:\\begin\{center\}\s*)?"
                     r"(\\begin\{tikzpicture\}.*?\\end\{tikzpicture\})(?:\s*\\end\{center\})?", re.S | re.I)


def inline(text: str) -> dict[int, str]:
    """The drawings written in a question right after their [Image N] mark, by image number."""
    out: dict[int, str] = {}
    for m in _INLINE.finditer(str(text or "")):
        code = clean(m.group(3))
        if code and int(m.group(2)) not in out:
            out[int(m.group(2))] = code
    return out


def strip_inline(text: str) -> str:
    """The text with each drawing written after its mark taken out: the mark stays, the app places the drawing."""
    return _INLINE.sub(lambda m: m.group(1), str(text or ""))


def drawings(data: dict[str, Any]) -> dict[int, str]:
    """The drawings of an answer, by image number: those written in the questions after their [Image N] mark, and
    those of a top-level `tikz:` block (the earlier format)."""
    out: dict[int, str] = {}
    for q in data.get("questions") or []:
        if isinstance(q, dict):
            for k in ("body", "enonce", "solution"):
                for n, code in inline(q.get(k) or "").items():
                    out.setdefault(n, code)
    raw = data.get("tikz") or data.get("figures_tikz")
    if isinstance(raw, dict):
        for k, v in raw.items():
            m = re.search(r"\d+", str(k))
            code = clean(v)
            if m and code:
                out.setdefault(int(m.group()), code)
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                m = re.search(r"\d+", str(item.get("image") or item.get("n") or ""))
                code = clean(item.get("code") or item.get("tikz"))
                if m and code:
                    out.setdefault(int(m.group()), code)
    return out


def block(code: str, n: int) -> str:
    """The drawing of image n, marked so that the image can take its place again (`as_images`)."""
    return f"\n\\begin{{center}} % tikz:image {n}\n" + code + f"\n\\end{{center}} % /tikz:image {n}\n"


_BLOCK = re.compile(r"\n?\\begin\{center\} % tikz:image (\d+)\n.*?\n\\end\{center\} % /tikz:image \1\n?", re.S)


def as_images(text: str) -> str:
    """The text with each drawing back to its [Image N] mark."""
    return _BLOCK.sub(lambda m: f"\n[Image {m.group(1)}]\n", text)


def wanted(data: dict[str, Any]) -> list[int]:
    """The image numbers the questions use, in order."""
    out: list[int] = []
    for q in data.get("questions") or []:
        if not isinstance(q, dict):
            continue
        text = f"{q.get('body') or ''}\n{q.get('solution') or ''}"
        nums = [int(n) for n in re.findall(r"\[\s*Image\s+(\d+)", text, re.I)]
        figs = q.get("figures") if isinstance(q.get("figures"), list) else [q.get("figures")]
        nums += [int(m.group()) for f in figs or [] if f is not None and (m := re.search(r"\d+", str(f)))]
        out += [n for n in nums if n not in out]
    return out


def add_to_reply(reply: str, drawn: dict[int, str]) -> str:
    """The answer with the drawings appended as its `tikz:` block (kept in the text the teacher can edit)."""
    if not drawn:
        return reply
    extra = "tikz:\n" + "".join(f"  {n}: |\n" + textwrap.indent(drawn[n].strip(), "    ") + "\n" for n in sorted(drawn))
    m = re.search(r"```(?:ya?ml|json)?\s*\n(.*?)```", reply, re.S)
    if m:
        return reply[:m.end(1)].rstrip() + "\n" + extra + reply[m.end(1):]
    return reply.rstrip() + "\n" + extra
