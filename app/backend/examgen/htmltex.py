r"""Moodle question text (HTML, with its math) -> the LaTeX of the question bank: the way back from texhtml.py.

Math is kept as the teacher wrote it: \( … \), \[ … \], $$ … $$ and [tex] … [/tex] (MathJax and TeX filters), and
MathML or the images of the MathType/WIRIS editor, which carry their MathML. Images become the marks [Image n] that
doc_import places as figures. In a « calculée » question, {x} becomes \num{\v{x}} and {={a}*2} a computed number.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Callable
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from .omml import FUNCTIONS, SYMBOLS

_OPEN, _CLOSE = "\ue000", "\ue001"      # around the number of a piece already in LaTeX
_STASH = re.compile(_OPEN + r"(\d+)" + _CLOSE)
_MATHML = re.compile(r"<(?:\w+:)?math\b.*?</(?:\w+:)?math>", re.S | re.I)
_WIRIS = re.compile(r"<img\b[^>]*?\bdata-mathml\s*=\s*(?:\"([^\"]*)\"|'([^']*)')[^>]*>", re.S | re.I)
_MATH = re.compile(r"\\\((?P<i>.*?)\\\)|\\\[(?P<d>.*?)\\\]|\$\$(?P<dd>.*?)\$\$|\[tex\](?P<t>.*?)\[/tex\]"
                   r"|(?P<env>\\begin\{(?P<n>equation|align|gather|eqnarray)\*?\}.*?\\end\{(?P=n)\*?\})", re.S | re.I)
_TAGS = re.compile(r"</?(?:p|br|span|div|em|strong|b|i|u|font|sup|sub|a|nolink)\b[^>]*>", re.I)
_COMPUTED = re.compile(r"\{=((?:[^{}]|\{[^{}]*\})*)\}")
_WILD = re.compile(r"\{([A-Za-z][^{}<>\\]*)\}")
_SPECIAL = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "#": r"\#", "%": r"\%",
            "_": r"\_", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}", "\u00a0": "~", "\u202f": r"\,",
            "\u2009": r"\,", "°": r"\ensuremath{^{\circ}}", "<": r"\ensuremath{<}", ">": r"\ensuremath{>}",
            "|": r"\ensuremath{|}", "\u00ad": "", "\ufeff": "", "\u2011": "-", "\u2010": "-", "\u2212": r"\ensuremath{-}",
            "½": r"\ensuremath{\frac{1}{2}}", "¼": r"\ensuremath{\frac{1}{4}}", "¾": r"\ensuremath{\frac{3}{4}}"}
_RAISED = {**{c: ("^", str(i)) for i, c in enumerate("⁰¹²³⁴⁵⁶⁷⁸⁹")}, "⁻": ("^", "-"), "⁺": ("^", "+"),
           **{c: ("_", str(i)) for i, c in enumerate("₀₁₂₃₄₅₆₇₈₉")}}
_PLAIN = set("–—‘’“”„…•€œŒŸ‹›™")
_BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "center", "section", "article", "pre", "figure"}
_VOID = {"br", "img", "hr", "input", "col", "wbr", "source", "track", "meta", "link"}


def _raised(text: str, in_math: bool) -> str:
    """« 10⁻³ » : the run of raised (or lowered) characters as one exponent."""
    def repl(m: re.Match) -> str:
        s = m.group(0)
        tex = f"{_RAISED[s[0]][0]}{{{''.join(_RAISED[c][1] for c in s)}}}"
        return tex if in_math else r"\ensuremath{" + tex + "}"
    return re.sub("[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+|[₀₁₂₃₄₅₆₇₈₉]+", repl, text)


def escape(text: str) -> str:
    """Plain text as LaTeX text that pdflatex prints (what it has no glyph for is left out)."""
    out = []
    for ch in text:
        if ch in _SPECIAL:
            out.append(_SPECIAL[ch])
        elif ord(ch) < 128 or ch in _RAISED or ch in _PLAIN or ch in (_OPEN, _CLOSE):
            out.append(ch)
        elif ch in SYMBOLS:
            out.append(rf"\ensuremath{{{SYMBOLS[ch]}}}" if SYMBOLS[ch].strip() else SYMBOLS[ch])
        elif 0xA0 < ord(ch) < 0x180:
            out.append(ch)
    return _raised("".join(out), False)


def _math_symbols(s: str) -> str:
    out = []
    for ch in s:
        if ord(ch) < 128 or ch not in SYMBOLS:
            out.append(ch)
        else:
            rep = SYMBOLS[ch]
            out.append(rep + " " if rep.startswith("\\") and rep[-1].isalpha() else rep)
    return _raised("".join(out), True)


# ------------------------------------------------------------------ MathML
def _tag(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


_ACC = {"→": r"\vec", "⇀": r"\vec", "^": r"\hat", "¯": r"\overline", "‾": r"\overline", "_": r"\overline",
        "˙": r"\dot", ".": r"\dot", "¨": r"\ddot", "~": r"\tilde"}


def _mml(el: ET.Element) -> str:
    tag, kids = _tag(el), list(el)
    text = (el.text or "").strip()

    def arg(i: int) -> str:
        return "{" + (_mml(kids[i]).strip() if i < len(kids) else "") + "}"
    if tag == "mtext":
        return r"\text{" + escape(el.text or "") + "}" if text else r"\ "
    if tag in ("mi", "mn", "mo", "ms"):
        if tag == "mi" and text in FUNCTIONS:
            return "\\" + text + " "
        if tag == "mi" and len(text) > 1 and text.isalpha() and text.isascii():
            return r"\mathrm{" + text + "}"
        if tag == "mn":
            return text.replace(",", "{,}").replace("%", r"\%")
        return "".join(SYMBOLS[c] + (" " if SYMBOLS[c][-1:].isalpha() else "") if c in SYMBOLS else c for c in text)
    if tag == "mfrac":
        return rf"\frac{arg(0)}{arg(1)}"
    if tag in ("msup", "msub"):
        return arg(0) + ("^" if tag == "msup" else "_") + arg(1)
    if tag in ("msubsup", "munderover"):
        base = _mml(kids[0]).strip() if kids else ""
        return (base if base.startswith("\\") else "{" + base + "}") + "_" + arg(1) + "^" + arg(2)
    if tag == "mover":
        over = (kids[1].text or "").strip() if len(kids) > 1 else ""
        return (_ACC[over] + arg(0)) if over in _ACC else rf"\overset{arg(1)}{arg(0)}"
    if tag == "munder":
        base = _mml(kids[0]).strip() if kids else ""
        return f"{base}_{arg(1)}" if base in (r"\lim", r"\sum", r"\max", r"\min") else rf"\underset{arg(1)}{arg(0)}"
    if tag == "msqrt":
        return r"\sqrt{" + "".join(map(_mml, kids)) + "}"
    if tag == "mroot":
        return rf"\sqrt[{_mml(kids[1]).strip() if len(kids) > 1 else ''}]{arg(0)}"
    if tag == "mfenced":
        sep = (el.get("separators", ",") or " ")[0]
        def fence(c: str) -> str:
            return {"{": r"\{", "}": r"\}", "": "."}.get(c, c)
        return (rf"\left{fence(el.get('open', '('))} " + sep.join(map(_mml, kids)) + rf" \right{fence(el.get('close', ')'))}")
    if tag == "mtable":
        return r"\begin{matrix} " + r" \\ ".join(" & ".join(_mml(c) for c in row) for row in kids) + r" \end{matrix}"
    if tag == "mspace":
        return r"\\ " if el.get("linebreak") == "newline" else r"\ "
    if tag in ("annotation", "annotation-xml", "mprescripts", "none"):
        return ""
    return "".join(map(_mml, kids)) or text


def mathml(source: str) -> str:
    """A <math> element as LaTeX math (without its $), or « » when it cannot be read."""
    s = html.unescape(re.sub(r"&(lt|gt|amp|quot|apos);", r"&amp;\1;", source))
    s = re.sub(r"(</?)\w+:(?=\w)", r"\1", s)
    try:
        root = ET.fromstring(s)
    except ET.ParseError:
        return ""
    tex = " ".join(_mml(root).split())
    return rf"\begin{{gathered}} {tex} \end{{gathered}}" if r"\\ " in tex and r"\begin{matrix}" not in tex else tex


# ------------------------------------------------------------------ HTML
class _Node:
    def __init__(self, tag: str, attrs: dict[str, str]):
        self.tag, self.attrs, self.out = tag, attrs, []


class _Reader(HTMLParser):
    def __init__(self, conv: "Converter"):
        super().__init__(convert_charrefs=True)
        self.conv = conv
        self.stack = [_Node("", {})]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "br":
            self.stack[-1].out.append("\n\n")
        elif tag == "img":
            self.stack[-1].out.append(self.conv.image(a.get("src", ""), a.get("alt", "")))
        elif tag not in _VOID:
            if tag in ("li", "tr", "td", "th") and self.stack[-1].tag == tag:   # an unclosed one
                self.handle_endtag(tag)
            if tag in ("audio", "video", "iframe", "object"):
                self.conv.note("Un son, une vidéo ou un contenu intégré n'a pas été importé.")
            self.stack.append(_Node(tag, a))

    def handle_endtag(self, tag: str) -> None:
        if not any(n.tag == tag for n in self.stack[1:]):
            return
        while True:
            n = self.stack.pop()
            self.stack[-1].out.append(self.conv.element(n))
            if n.tag == tag:
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].out.append(escape(re.sub(r"[ \t\r\n]+", " ", data)))

    def result(self) -> str:
        self.close()
        while len(self.stack) > 1:
            n = self.stack.pop()
            self.stack[-1].out.append(self.conv.element(n))
        return "".join(self.stack[0].out)


_BLOCK_TEX = re.compile(r"\\begin\{|\[Image \d+\]")


def _style(cmd: str, content: str) -> str:
    """\\textbf{…} paragraph by paragraph (it cannot hold a blank line), leaving lists and figures alone."""
    out = []
    for p in re.split(r"(\n\s*\n)", content):
        core = p.strip()
        if not core or _BLOCK_TEX.search(core):
            out.append(p)
        else:
            lead, tail = p[:len(p) - len(p.lstrip())], p[len(p.rstrip()):]
            out.append(f"{lead}\\{cmd}{{{core}}}{tail}")
    return "".join(out)


def one_line(tex: str) -> str:
    return re.sub(r"\s+", " ", tex).strip()


class Converter:
    """Converts the texts of one question. `image(src)`: the number of an image of the file, or None.
    `value(name)`: the LaTeX of the wildcard {name}, None when it is not one. `computed(formula)`: that of {=formula}."""

    def __init__(self, image: Callable[[str], int | None], value: Callable[[str], str | None] | None = None,
                 computed: Callable[[str], str] | None = None):
        self._image, self._value, self._computed = image, value, computed
        self.notes: list[str] = []
        self._pieces: list[str] = []

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def stash(self, tex: str) -> str:
        """A piece already in LaTeX, to put inside the HTML given to `convert`."""
        self._pieces.append(tex)
        return f"{_OPEN}{len(self._pieces) - 1}{_CLOSE}"

    def _restore(self, s: str) -> str:
        while _STASH.search(s):
            s = _STASH.sub(lambda m: self._pieces[int(m.group(1))], s)
        return s

    def _wildcards(self, s: str) -> str:
        if self._computed:
            s = _COMPUTED.sub(lambda m: self.stash(self._computed(html.unescape(_TAGS.sub("", m.group(1))))), s)
        if self._value:
            def repl(m: re.Match) -> str:
                tex = self._value(m.group(1))
                return m.group(0) if tex is None else self.stash(tex)
            s = _WILD.sub(repl, s)
        return s

    def _math(self, m: re.Match) -> str:
        inline = m.group("i") if m.group("i") is not None else m.group("t")
        body = inline if inline is not None else m.group("d") or m.group("dd") or m.group("env") or ""
        body = " ".join(_math_symbols(html.unescape(_TAGS.sub(" ", body)).replace("\u00a0", " ")).split())
        body = _STASH.sub(r"{\g<0>}", re.sub(r"(?<!\\)%", r"\\%", body))   # \frac{a} with {a}: one group
        if not body:
            return ""
        if inline is not None:
            return self.stash(f"${body}$")
        body = re.sub(r"\\(begin|end)\{equation\*?\}", "", body)
        body = re.sub(r"\\(begin|end)\{(?:align|eqnarray)\*?\}", r"\\\1{aligned}", body)
        body = re.sub(r"\\(begin|end)\{gather\*?\}", r"\\\1{gathered}", body)
        return self.stash(rf"\[ {body.strip()} \]")

    def _mathml(self, source: str) -> str:
        tex = mathml(source)
        if not tex:
            self.note("Une équation MathML n'a pas pu être lue.")
            return ""
        return self.stash(f"${tex}$")

    def _wiris(self, m: re.Match) -> str:
        s = html.unescape(m.group(1) or m.group(2) or "")
        for a, b in (("«", "<"), ("»", ">"), ("¨", '"'), ("§", "&"), ("`", "'")):
            s = s.replace(a, b)
        return self._mathml(s)

    def image(self, src: str, alt: str) -> str:
        n = self._image(unquote(html.unescape(src)))
        if n is not None:
            return self.stash(f" [Image {n}] ")
        self.note("Une image manque dans le fichier de Moodle"
                  + (f" : {alt[:80]}." if alt.strip() else "."))
        return ""

    def element(self, n: _Node) -> str:
        t, inner = n.tag, "".join(n.out)
        if t in ("script", "style", "head", "title", "audio", "video", "iframe", "object"):
            return ""
        if t in ("b", "strong"):
            return _style("textbf", inner)
        if t in ("i", "em"):
            return _style("textit", inner)
        if t in ("code", "tt", "kbd", "samp"):
            return _style("texttt", inner)
        if t == "u" and len(inner) < 80 and "\n" not in inner and inner.strip():
            return _style("underline", inner)
        if t in ("sup", "sub") and inner.strip():
            return rf"\text{'super' if t == 'sup' else 'sub'}script{{{one_line(inner)}}}"
        if re.fullmatch(r"h[1-6]", t):
            return "\n\n" + _style("textbf", inner) + "\n\n"
        if t == "li":
            s = inner.strip()
            return "\n\\item " + ("{}" if s.startswith("[") else "") + s if s else ""
        if t in ("ul", "ol"):
            if r"\item" not in inner:
                return inner
            env = "enumerate" if t == "ol" else "itemize"
            label = {"a": r"[label=\alph*)]", "A": r"[label=\Alph*)]", "i": r"[label=\roman*)]"}.get(n.attrs.get("type", ""), "")
            return f"\n\\begin{{{env}}}{label if t == 'ol' else ''}{inner.rstrip()}\n\\end{{{env}}}\n"
        if t in ("td", "th"):
            return self.stash_cell(inner)
        if t == "tr":
            return inner + "\ue003"
        if t == "table":
            return self._table(inner)
        return f"\n\n{inner}\n\n" if t in _BLOCKS else inner

    @staticmethod
    def stash_cell(inner: str) -> str:
        return inner.strip() + "\ue002"

    def _table(self, inner: str) -> str:
        rows = [[c for c in r.split("\ue002")[:-1]] for r in inner.split("\ue003")]
        rows = [r for r in rows if r]
        full = self._restore(inner)
        if not rows:
            return ""
        if _BLOCK_TEX.search(full) or r"\[" in full or max(map(len, rows)) == 1:   # a layout table: its cells as paragraphs
            return "\n\n" + "\n\n".join(c for r in rows for c in r if c.strip()) + "\n\n"
        cols = max(map(len, rows))
        lines = [" & ".join([one_line(c) for c in r] + [""] * (cols - len(r))) + r" \\ \hline" for r in rows]
        return ("\n\n\\begin{center}\n\\begin{tabular}{|" + "l|" * cols + "}\n\\hline\n{}" + "\n{}".join(lines)
                + "\n\\end{tabular}\n\\end{center}\n\n")

    def convert(self, source: str, fmt: str = "html") -> str:
        s = source or ""
        if fmt == "plain_text":
            s = html.escape(s, quote=False)
        if fmt != "html" and not re.search(r"<(p|br|div)\b", s, re.I):
            s = s.replace("\r\n", "\n").replace("\n", "<br>")
        s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
        s = re.sub(r"<(script|style)\b.*?</\1\s*>", "", s, flags=re.S | re.I)
        s = s.replace("\ue002", "").replace("\ue003", "")
        s = _WIRIS.sub(self._wiris, s)
        s = _MATHML.sub(lambda m: self._mathml(m.group(0)), s)
        s = _MATH.sub(self._math, self._wildcards(s))
        r = _Reader(self)
        r.feed(s)
        out = self._restore(r.result()).replace("\ue002", " ").replace("\ue003", "\n\n")
        out = re.sub(r"[ \t]+", " ", out)
        out = re.sub(r" ?\n ?", "\n", out)
        return re.sub(r"\n{3,}", "\n\n", out).strip()
