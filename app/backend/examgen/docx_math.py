"""LaTeX math -> OMML, Word's own equations: the teacher can click on one and edit it in Word.

The input is already expanded (docx_export.Expander): no user macro, no \\fpeval. What amsmath and siunitx offer and
the documents use is understood; an unknown command is written by its name and reported in `warnings`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from xml.sax.saxutils import escape

from . import docx_si as SI

GREEK = dict(
    alpha="α", beta="β", gamma="γ", delta="δ", epsilon="ϵ", varepsilon="ε", zeta="ζ", eta="η", theta="θ",
    vartheta="ϑ", iota="ι", kappa="κ", lambda_="λ", mu="μ", nu="ν", xi="ξ", pi="π", varpi="ϖ", rho="ρ", varrho="ϱ",
    sigma="σ", varsigma="ς", tau="τ", upsilon="υ", phi="ϕ", varphi="φ", chi="χ", psi="ψ", omega="ω")
GREEK["lambda"] = GREEK.pop("lambda_")
CAPITALS = dict(Gamma="Γ", Delta="Δ", Theta="Θ", Lambda="Λ", Xi="Ξ", Pi="Π", Sigma="Σ", Upsilon="Υ", Phi="Φ",
                Psi="Ψ", Omega="Ω", ohm="Ω")
ORDINARY = dict(
    infty="∞", partial="∂", nabla="∇", hbar="ℏ", ell="ℓ", Re="ℜ", Im="ℑ", emptyset="∅", varnothing="∅", forall="∀",
    exists="∃", angle="∠", triangle="△", prime="′", ldots="…", dots="…", dotsc="…", dotsb="⋯", cdots="⋯", vdots="⋮",
    ddots="⋱", degree="°", circ="∘", bullet="•", star="⋆", imath="ı", jmath="ȷ", aleph="ℵ", surd="√", square="□",
    blacksquare="■", checkmark="✓", percent="%", micro="µ", celsius="°C", degreeCelsius="°C", copyright="©",
    textdegree="°", euro="€", top="⊤", bot="⊥", flat="♭", sharp="♯", odot="⊙", dagger="†")
BINARY = dict(times="×", cdot="⋅", div="÷", pm="±", mp="∓", ast="∗", cup="∪", cap="∩", setminus="∖", oplus="⊕",
              ominus="⊖", otimes="⊗", wedge="∧", vee="∨", land="∧", lor="∨")
RELATION = dict(
    leq="≤", le="≤", geq="≥", ge="≥", neq="≠", ne="≠", approx="≈", equiv="≡", sim="∼", simeq="≃", cong="≅",
    propto="∝", ll="≪", gg="≫", to="→", rightarrow="→", leftarrow="←", leftrightarrow="↔", longrightarrow="⟶",
    longleftarrow="⟵", Rightarrow="⇒", Leftarrow="⇐", Leftrightarrow="⇔", implies="⟹", impliedby="⟸", iff="⟺",
    Longrightarrow="⟹", mapsto="↦", uparrow="↑", downarrow="↓", nearrow="↗", searrow="↘", parallel="∥", perp="⊥",
    mid="|", subset="⊂", supset="⊃", subseteq="⊆", supseteq="⊇", notin="∉", ni="∋", leqslant="≤", geqslant="≥",
    lesssim="≲", gtrsim="≳", rightleftharpoons="⇌", therefore="∴", because="∵", doteq="≐", models="⊨",
    hookrightarrow="↪", Uparrow="⇑", Downarrow="⇓", updownarrow="↕")
RELATION["in"] = "∈"
FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "ln", "log",
             "exp", "lg", "det", "dim", "ker", "deg", "arg", "gcd"}
LIMITS = {"lim", "max", "min", "sup", "inf", "limsup", "liminf"}
NARY = dict(sum="∑", prod="∏", int="∫", iint="∬", iiint="∭", oint="∮", bigcup="⋃", bigcap="⋂")
ACCENTS = dict(vec="\u20d7", hat="\u0302", widehat="\u0302", bar="\u0305", dot="\u0307", ddot="\u0308", tilde="\u0303",
               widetilde="\u0303", check="\u030c", acute="\u0301", grave="\u0300", breve="\u0306", mathring="\u030a",
               overrightarrow="\u20d7")
DELIMS = {"(": "(", ")": ")", "[": "[", "]": "]", "|": "|", ".": "", "/": "/", "<": "⟨", ">": "⟩", "\\{": "{",
          "\\}": "}", "\\|": "‖", "\\langle": "⟨", "\\rangle": "⟩", "\\lbrace": "{", "\\rbrace": "}", "\\vert": "|",
          "\\lvert": "|", "\\rvert": "|", "\\Vert": "‖", "\\lVert": "‖", "\\rVert": "‖", "\\lfloor": "⌊",
          "\\rfloor": "⌋", "\\lceil": "⌈", "\\rceil": "⌉", "\\lbrack": "[", "\\rbrack": "]", "\\uparrow": "↑",
          "\\downarrow": "↓"}
SPACES = {",": "\u2009", ":": "\u205f", ">": "\u205f", ";": "\u2004", " ": "\u00a0", "enspace": "\u2002",
          "enskip": "\u2002", "quad": "\u2003", "qquad": "\u2003\u2003", "thinspace": "\u2009", "!": "",
          "medspace": "\u205f", "thickspace": "\u2004", "negthinspace": "", "space": "\u00a0"}
IGNORED = {"displaystyle", "textstyle", "scriptstyle", "scriptscriptstyle", "limits", "nolimits", "nonumber", "notag",
           "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr", "Biggl", "Biggr", "bigm",
           "Bigm", "relax", "allowbreak", "nobreak", "noindent", "protect", "/", "-", "small", "normalsize", "hfill",
           "centering", "strut", "mathstrut", "left", "right", "footnotesize", "displaylimits", "null", "large"}
MATRICES = {"matrix": ("", ""), "pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "Bmatrix": ("{", "}"),
            "vmatrix": ("|", "|"), "Vmatrix": ("‖", "‖"), "smallmatrix": ("", ""), "cases": ("{", ""),
            "dcases": ("{", ""), "array": ("", ""), "aligned": ("", ""), "alignedat": ("", ""), "split": ("", ""),
            "gathered": ("", ""), "align": ("", ""), "align*": ("", ""), "gather": ("", ""), "gather*": ("", ""),
            "subarray": ("", ""), "multline": ("", ""), "multline*": ("", ""), "eqnarray": ("", ""),
            "eqnarray*": ("", ""), "tabular": ("", ""), "equation": ("", ""), "equation*": ("", ""),
            "alignat": ("", ""), "alignat*": ("", "")}
ALIGNED = {"aligned", "align", "align*", "split", "alignedat", "eqnarray", "eqnarray*", "alignat", "alignat*"}
TEXTS = {"text", "textrm", "mbox", "textnormal", "hbox", "textbf", "textit", "textsf", "texttt", "emph", "intertext",
         "textup"}


@dataclass(frozen=True)
class Style:
    """How letters look: `sty` is Word's m:sty ('' = math italic), `scr` its alphabet."""
    sty: str = ""
    scr: str = ""
    bold: bool = False
    size: int = 0          # half-points, 0 = the paragraph's size
    color: str = ""


@dataclass
class Atom:
    xml: str
    kind: str = "ord"      # ord, bin, rel, open, close, punct, space, func, nary
    char: str = ""         # nary: its symbol
    sub: str = ""
    sup: str = ""


_FANCY = {"C": "ℂ", "H": "ℍ", "N": "ℕ", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "Z": "ℤ"}
_SCRIPT = {"B": "ℬ", "E": "ℰ", "F": "ℱ", "H": "ℋ", "I": "ℐ", "L": "ℒ", "M": "ℳ", "R": "ℛ", "e": "ℯ", "g": "ℊ", "o": "ℴ"}


def fancy(c: str, double: bool) -> str:
    """The Unicode letter of \\mathbb or \\mathcal: it shows in every editor, unlike the m:scr property."""
    known = _FANCY if double else _SCRIPT
    base = 0x1D538 if double else 0x1D49C
    return known.get(c) or chr(base + (ord(c) - 65 if c.isupper() else ord(c) - 97 + 26))


def split_top(s: str, seps: tuple[str, ...]) -> list[str]:
    """Split on `seps` ('&', '\\\\') outside braces and \\begin…\\end; an optional [length] after \\\\ is dropped."""
    out, cur, i, depth, env = [], [], 0, 0, 0
    while i < len(s):
        if depth == 0 and env == 0:
            hit = next((x for x in seps if s.startswith(x, i)), None)
            if hit:
                out.append("".join(cur))
                cur = []
                i += len(hit)
                if hit == "\\\\":
                    m = re.match(r"\*?(\s*\[[^\]]*\])?", s[i:])
                    i += m.end() if m else 0
                continue
        c = s[i]
        if c == "\\":
            m = re.match(r"\\(begin|end)\b", s[i:])
            if m:
                env += 1 if m.group(1) == "begin" else -1
            m = re.match(r"\\([A-Za-z]+|.)", s[i:], re.S)
            tok = m.group(0) if m else c
            cur.append(tok)
            i += len(tok)
            continue
        depth += {"{": 1, "}": -1}.get(c, 0)
        cur.append(c)
        i += 1
    out.append("".join(cur))
    return out


def read_group(s: str, i: int) -> tuple[str, int]:
    """The {…} at s[i] (spaces skipped): (content, end). A single token when there are no braces, as TeX reads it."""
    n = len(s)
    while i < n and s[i] in " \t\n":
        i += 1
    if i >= n:
        return "", n
    if s[i] != "{":
        m = re.match(r"\\([A-Za-z]+|.)", s[i:], re.S)
        return (m.group(0), i + m.end()) if m else (s[i], i + 1)
    depth, j = 0, i
    while j < n:
        if s[j] == "\\":
            j += 2
            continue
        depth += {"{": 1, "}": -1}.get(s[j], 0)
        if depth == 0:
            return s[i + 1:j], j + 1
        j += 1
    return s[i + 1:], n


def read_optional(s: str, i: int) -> tuple[str, int]:
    """The […] at s[i], or ('', i)."""
    j = i
    while j < len(s) and s[j] in " \t":
        j += 1
    if j >= len(s) or s[j] != "[":
        return "", i
    depth = square = 0
    for k in range(j, len(s)):
        c = s[k]
        if k > j and s[k - 1] == "\\":
            continue
        depth += {"{": 1, "}": -1}.get(c, 0)
        if depth == 0:
            square += {"[": 1, "]": -1}.get(c, 0)
            if square == 0:
                return s[j + 1:k], k + 1
        elif depth < 0:
            break
    return "", i


def read_env(s: str, i: int, name: str) -> tuple[str, int]:
    """Body of the environment opened just before s[i], up to its own \\end{name}."""
    depth, j = 1, i
    pat = re.compile(r"\\(begin|end)\s*\{" + re.escape(name) + r"\}")
    while True:
        m = pat.search(s, j)
        if not m:
            return s[i:], len(s)
        depth += 1 if m.group(1) == "begin" else -1
        if depth == 0:
            return s[i:m.start()], m.end()
        j = m.end()


@dataclass
class MathWriter:
    warnings: list[str] = field(default_factory=list)
    font: str = "Cambria"              # font of \text{…}
    color: object = None               # callable: LaTeX color -> RRGGBB
    _depth: int = 0

    # ------------------------------------------------------------ public
    def omath(self, tex: str, style: Style = Style()) -> str:
        x = self.row(tex, style)
        if re.search(r"[=+\-<>]\s*$|\\(approx|times|cdot)\s*$", tex):   # « $v =$ » : LibreOffice shows ¿ for what is missing
            x += self.plain_run("\u200b", style)
        return f"<m:oMath>{x}</m:oMath>"

    def row(self, tex: str, st: Style = Style()) -> str:
        self._depth += 1
        try:
            if self._depth > 60:
                self.warnings.append("formule trop imbriquée")
                return self.run(tex, st)
            return self.join(self.atoms(tex, st), st)
        finally:
            self._depth -= 1

    # ------------------------------------------------------------ runs
    def _wrpr(self, st: Style, font: str = "Cambria Math", italic: bool = False) -> str:
        return ('<w:rPr>' + f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}"/>' + ("<w:b/>" if st.bold else "")
                + ("<w:i/>" if italic else "") + (f'<w:color w:val="{st.color}"/>' if st.color else "")
                + (f'<w:sz w:val="{st.size}"/><w:szCs w:val="{st.size}"/>' if st.size else "") + "</w:rPr>")

    def run(self, text: str, st: Style, *, upright: bool = False) -> str:
        if not text:
            return ""
        sty = st.sty or ("p" if upright else "i")
        if st.bold:
            sty = "bi" if sty == "i" else "b"
        scr = f'<m:scr m:val="{st.scr}"/>' if st.scr else ""
        rpr = "" if sty == "i" and not scr else f'<m:rPr>{scr}<m:sty m:val="{sty}"/></m:rPr>'
        return f'<m:r>{rpr}{self._wrpr(st)}<m:t xml:space="preserve">{escape(text)}</m:t></m:r>'

    def text(self, text: str, st: Style, *, italic: bool = False) -> str:
        return (f'<m:r><m:rPr><m:nor/></m:rPr>{self._wrpr(st, self.font, italic)}'
                f'<m:t xml:space="preserve">{escape(text)}</m:t></m:r>') if text else ""

    def figures(self, text: str, st: Style) -> str:
        """A number. With a decimal comma it is written as text: LibreOffice would read « 9,81 » as a list."""
        return self.plain_run(text, st) if "," in text else self.run(text, st, upright=True)

    def plain_run(self, text: str, st: Style) -> str:
        """Upright characters in the math font (numbers, units): upright in Word, LibreOffice and Google Docs."""
        return (f'<m:r><m:rPr><m:nor/></m:rPr>{self._wrpr(st)}<m:t xml:space="preserve">{escape(text)}</m:t></m:r>'
                if text else "")

    def ctrl(self, st: Style) -> str:
        return f"<m:ctrlPr>{self._wrpr(st)}</m:ctrlPr>"

    # ------------------------------------------------------------ building blocks
    def frac(self, a: str, b: str, st: Style, kind: str = "") -> str:
        t = f'<m:type m:val="{kind}"/>' if kind else ""
        return f"<m:f><m:fPr>{t}{self.ctrl(st)}</m:fPr><m:num>{a}</m:num><m:den>{b}</m:den></m:f>"

    def delim(self, beg: str, end: str, inner: list[str], st: Style, sep: str = "") -> str:
        s = f'<m:sepChr m:val="{escape(sep, {chr(34): "&quot;"})}"/>' if sep else ""
        return (f'<m:d><m:dPr><m:begChr m:val="{escape(beg)}"/>{s}<m:endChr m:val="{escape(end)}"/>{self.ctrl(st)}</m:dPr>'
                + "".join(f"<m:e>{x}</m:e>" for x in inner) + "</m:d>")

    def scripts(self, base: str, sub: str, sup: str, st: Style) -> str:
        c = self.ctrl(st)
        if sub and sup:
            return (f"<m:sSubSup><m:sSubSupPr>{c}</m:sSubSupPr><m:e>{base}</m:e><m:sub>{sub}</m:sub>"
                    f"<m:sup>{sup}</m:sup></m:sSubSup>")
        if sub:
            return f"<m:sSub><m:sSubPr>{c}</m:sSubPr><m:e>{base}</m:e><m:sub>{sub}</m:sub></m:sSub>"
        if sup:
            return f"<m:sSup><m:sSupPr>{c}</m:sSupPr><m:e>{base}</m:e><m:sup>{sup}</m:sup></m:sSup>"
        return base

    def limit(self, base: str, lim: str, st: Style, low: bool = True) -> str:
        t = "limLow" if low else "limUpp"
        return f"<m:{t}><m:{t}Pr>{self.ctrl(st)}</m:{t}Pr><m:e>{base}</m:e><m:lim>{lim}</m:lim></m:{t}>"

    def matrix(self, rows: list[list[str]], aligns: list[str], st: Style, tight: bool = False) -> str:
        """`tight`: the columns of an align, whose right and left sides meet at the = sign."""
        gap = '<m:cGpRule m:val="3"/><m:cGp m:val="0"/>' if tight else ""
        cols = "".join(f'<m:mc><m:mcPr><m:count m:val="1"/><m:mcJc m:val="{a}"/></m:mcPr></m:mc>' for a in aligns)
        body = "".join("<m:mr>" + "".join(f"<m:e>{c}</m:e>" for c in r + [""] * (len(aligns) - len(r))) + "</m:mr>"
                       for r in rows)
        return f'<m:m><m:mPr><m:plcHide m:val="1"/>{gap}<m:mcs>{cols}</m:mcs>{self.ctrl(st)}</m:mPr>{body}</m:m>'

    def quantity(self, value: str, unit: str, opts: str, st: Style) -> str:
        mant, exp = SI.number(value, opts) if value.strip() else ("", None)
        out = self.figures(mant, st)
        if exp is not None:
            if mant:
                out += self.run("×", st, upright=True)
            out += self.scripts(self.run("10", st, upright=True), "", self.run(exp, st, upright=True), st)
        parts = SI.unit(unit)
        if parts and value.strip() and parts[0][0] not in SI.TIGHT:
            out += self.plain_run("\u00a0", st)
        for sym, power in parts:
            base = self.plain_run(sym, st)
            out += self.scripts(base, "", self.plain_run(power, st), st) if power else base
        return out

    # ------------------------------------------------------------ parsing
    def atoms(self, s: str, st: Style) -> list[Atom]:
        out: list[Atom] = []
        i, n = 0, len(s)
        while i < n:
            c = s[i]
            if c in " \t\n&":
                i += 1
                continue
            if c in "^_'":
                sub, sup, i = self._read_scripts(s, i, st)
                self._attach(out, sub, sup, st)
                continue
            new, i, st = self._atom(s, i, st)
            out += new
        return out

    def _read_scripts(self, s: str, i: int, st: Style) -> tuple[str, str, int]:
        sub, sup, primes = "", "", ""
        while i < len(s):
            if s[i] in " \t\n":
                m = re.match(r"\s+(?=[\^_'])", s[i:])
                if not m:
                    break
                i += m.end()
            elif s[i] == "'":
                primes += "′"
                i += 1
            elif s[i] in "^_":
                g, j = read_group(s, i + 1)
                if re.fullmatch(r"\\[A-Za-z]{3,}", g) and s[j:j + 1] == "{":    # _\text{eau}, without braces around it
                    arg, j = read_group(s, j)
                    g += "{" + arg + "}"
                g = "\u2218" if g.strip() in {"\\circ", "\\degree"} and s[i] == "^" else g
                x = self.run("°", st, upright=True) if g == "\u2218" else self.row(g, st)
                if s[i] == "^":
                    sup += x
                else:
                    sub += x
                i = j
            else:
                break
        if primes:
            sup = self.run(primes, st, upright=True) + sup
        return sub, sup, i

    def _attach(self, out: list[Atom], sub: str, sup: str, st: Style) -> None:
        while out and out[-1].kind == "space" and not out[-1].xml:
            out.pop()
        if out and out[-1].kind in {"func", "limit", "nary"}:
            a = out[-1]
            a.sub, a.sup = a.sub + sub, a.sup + sup
            return
        if sup and "°" in sup and not sub and re.fullmatch(r"<m:r>.*?</m:r>", sup) and ">°<" in sup:
            out.append(Atom(self.run("°", st, upright=True)))     # 30° : a plain character, not an exponent
            return
        if not out or out[-1].kind in {"space", "rel", "bin", "open", "punct", "pre"}:
            out.append(Atom("", "pre", sub=sub, sup=sup))         # {}^{238}_{92}U : scripts before the letter
            return
        out[-1] = Atom(self.scripts(out[-1].xml, sub, sup, st), out[-1].kind)

    def _group_atom(self, s: str, i: int, st: Style) -> tuple[Atom, int]:
        g, i = read_group(s, i)
        return Atom(self.row(g, st)), i

    def _atom(self, s: str, i: int, st: Style) -> tuple[list[Atom], int, Style]:
        c = s[i]
        if c == "\\":
            return self._macro(s, i, st)
        if c == "{":
            if m := re.match(r"\{([,.])\}", s[i:]):               # {,} alone
                return [Atom(self.run(m.group(1), st, upright=True))], i + m.end(), st
            g, i = read_group(s, i)
            return ([Atom(x)] if (x := self.row(g, st)) else []), i, st
        if c == "}":
            return [], i + 1, st
        if m := re.match(r"\d+(?:(?:\{,\}|\.(?=\d))\d+)*", s[i:]):
            return [Atom(self.figures(m.group(0).replace("{,}", ","), st))], i + m.end(), st
        if c == "~":
            return [Atom(self.run("\u00a0", st), "space")], i + 1, st
        if c in "+-*−":
            return [Atom(self.run({"-": "−", "*": "∗"}.get(c, c), st, upright=True), "bin")], i + 1, st
        if c in "=<>:":
            return [Atom(self.run(c, st, upright=True), "rel")], i + 1, st
        if c in "([":
            return [Atom(self.run(c, st, upright=True), "open")], i + 1, st
        if c in ")]":
            return [Atom(self.run(c, st, upright=True), "close")], i + 1, st
        if c in ",;":
            # (0, 16 cm) is not 0,16 cm: TeX leaves a space after a comma (a decimal one is written {,})
            gap = "\u2009" if s[i + 1:].strip() else ""
            return [Atom(self.run(c + gap, st, upright=True), "punct")], i + 1, st
        return [Atom(self.run(c, st, upright=not c.isalpha()))], i + 1, st

    def _macro(self, s: str, i: int, st: Style) -> tuple[list[Atom], int, Style]:
        m = re.match(r"\\([A-Za-z]+|.)\*?", s[i:], re.S)
        if not m:
            return [], i + 1, st
        name = m.group(1)
        i += m.end() if name.isalpha() else 2
        if name in GREEK:
            return [Atom(self.run(GREEK[name], st))], i, st
        if name in CAPITALS:
            return [Atom(self.run(CAPITALS[name], st, upright=True))], i, st
        if name in ORDINARY:
            return [Atom(self.run(ORDINARY[name], st, upright=True), "bin" if name == "circ" else "ord")], i, st
        if name in BINARY:
            return [Atom(self.run(BINARY[name], st, upright=True), "bin")], i, st
        if name in RELATION:
            return [Atom(self.run(RELATION[name], st, upright=True), "rel")], i, st
        if name in SPACES:
            wide = name in {"quad", "qquad"}
            return [Atom(self.plain_run(SPACES[name], st) if wide else self.run(SPACES[name], st, upright=True),
                         "space", char=name)], i, st
        if name in FUNCTIONS:
            return [Atom(self.run(name, replace(st, sty="p")), "func")], i, st
        if name in LIMITS:
            return [Atom(self.run(name, replace(st, sty="p")), "limit")], i, st
        if name in NARY:
            return [Atom(self.run(NARY[name], st, upright=True), "nary", NARY[name])], i, st
        if name in "%#$_&{}":
            kind = {"{": "open", "}": "close"}.get(name, "ord")
            return [Atom(self.run(name, st, upright=True), kind)], i, st
        if name == "|":
            return [Atom(self.run("‖", st, upright=True))], i, st
        if name == "\\":
            _, i = read_optional(s, i)
            return [Atom(self.run("\u2003", st), "space")], i, st
        if name == "left":
            return self._left(s, i, st)
        if name in {"frac", "dfrac", "tfrac", "cfrac", "sfrac", "nicefrac"}:
            a, i = read_group(s, i)
            b, i = read_group(s, i)
            kind = "lin" if name in {"sfrac", "nicefrac"} else ""
            return [Atom(self.frac(self.row(a, st), self.row(b, st), st, kind))], i, st
        if name in {"binom", "dbinom", "tbinom"}:
            a, i = read_group(s, i)
            b, i = read_group(s, i)
            return [Atom(self.delim("(", ")", [self.frac(self.row(a, st), self.row(b, st), st, "noBar")], st))], i, st
        if name == "sqrt":
            deg, i = read_optional(s, i)
            g, i = read_group(s, i)
            pr = f'<m:radPr>{"" if deg else "<m:degHide m:val=" + chr(34) + "1" + chr(34) + "/>"}{self.ctrl(st)}</m:radPr>'
            return [Atom(f"<m:rad>{pr}<m:deg>{self.row(deg, st) if deg else ''}</m:deg><m:e>{self.row(g, st)}</m:e></m:rad>")], i, st
        if name in ACCENTS:
            a, i = self._group_atom(s, i, st)
            return [Atom(f'<m:acc><m:accPr><m:chr m:val="{ACCENTS[name]}"/>{self.ctrl(st)}</m:accPr><m:e>{a.xml}</m:e></m:acc>')], i, st
        if name in {"overline", "underline"}:
            a, i = self._group_atom(s, i, st)
            pos = "top" if name == "overline" else "bot"
            return [Atom(f'<m:bar><m:barPr><m:pos m:val="{pos}"/>{self.ctrl(st)}</m:barPr><m:e>{a.xml}</m:e></m:bar>')], i, st
        if name in {"underbrace", "overbrace"}:
            a, i = self._group_atom(s, i, st)
            low = name == "underbrace"
            ch, pos, jc = ("⏟", "bot", "top") if low else ("⏞", "top", "bot")
            x = (f'<m:groupChr><m:groupChrPr><m:chr m:val="{ch}"/><m:pos m:val="{pos}"/><m:vertJc m:val="{jc}"/>'
                 f'{self.ctrl(st)}</m:groupChrPr><m:e>{a.xml}</m:e></m:groupChr>')
            sub, sup, i = self._read_scripts(s, i, st)
            if sub or sup:
                x = self.limit(x, sub or sup, st, low=bool(sub))
            return [Atom(x)], i, st
        if name in {"overset", "stackrel", "underset"}:
            a, i = read_group(s, i)
            b, i = read_group(s, i)
            return [Atom(self.limit(self.row(b, st), self.row(a, st), st, low=name == "underset"), "rel")], i, st
        if name in {"xrightarrow", "xleftarrow"}:
            below, i = read_optional(s, i)
            a, i = read_group(s, i)
            x = self.limit(self.run("⟶" if name == "xrightarrow" else "⟵", st, upright=True), self.row(a, st), st, low=False)
            return [Atom(self.limit(x, self.row(below, st), st) if below else x, "rel")], i, st
        if name in {"mathrm", "operatorname", "mathup", "mathnormal", "mathit", "mathbf", "boldsymbol", "bm", "mathsf",
                    "mathtt", "mathcal", "mathscr", "mathbb", "mathfrak", "symbf"}:
            g, i = read_group(s, i)
            new = {"mathrm": replace(st, sty="p"), "operatorname": replace(st, sty="p"), "mathup": replace(st, sty="p"),
                   "mathbf": replace(st, sty="p", bold=True), "symbf": replace(st, sty="p", bold=True),
                   "boldsymbol": replace(st, bold=True), "bm": replace(st, bold=True),
                   "mathit": replace(st, sty="i"), "mathnormal": st,
                   "mathsf": replace(st, sty="p", scr="sans-serif"), "mathtt": replace(st, sty="p", scr="monospace"),
                   "mathcal": replace(st, sty="p", scr="script"), "mathscr": replace(st, sty="p", scr="script"),
                   "mathbb": replace(st, sty="p", scr="double-struck"),
                   "mathfrak": replace(st, sty="p", scr="fraktur")}[name]
            if name in {"mathcal", "mathscr", "mathbb"} and re.fullmatch(r"\s*[A-Za-z]\s*", g):
                return [Atom(self.run(fancy(g.strip(), name == "mathbb"), replace(st, sty="p")))], i, st
            if name in {"mathrm", "operatorname", "mathup"} and re.fullmatch(r"[A-Za-zÀ-ÿ ]+", g):
                return [Atom(self.plain_run(g.replace(" ", ""), new), "func" if name == "operatorname" else "ord")], i, st
            return [Atom(self.row(g, new))], i, st
        if name in TEXTS:
            g, i = read_group(s, i)
            tst = replace(st, bold=st.bold or name == "textbf")
            return [Atom(self._text(g, tst, italic=name in {"textit", "emph"}))], i, st
        if name in {"textsuperscript", "textsubscript"}:
            g, i = read_group(s, i)
            x = self._text(g, st)
            return [Atom("", "pre", sup=x) if name == "textsuperscript" else Atom("", "pre", sub=x)], i, st
        if name in {"qty", "SI", "num", "unit", "si", "ang", "qtyrange", "SIrange", "numrange"}:
            x, i = self._siunitx(name, s, i, st)
            return [Atom(x)], i, st
        if name == "begin":
            env, i = read_group(s, i)
            return self._env(env.strip(), s, i, st)
        if name == "end":
            _, i = read_group(s, i)
            return [], i, st
        if name in {"phantom", "hphantom", "vphantom"}:
            a, i = self._group_atom(s, i, st)
            zero = {"hphantom": '<m:zeroAsc m:val="1"/><m:zeroDesc m:val="1"/>', "vphantom": '<m:zeroWid m:val="1"/>'}.get(name, "")
            return [Atom(f'<m:phant><m:phantPr><m:show m:val="0"/>{zero}{self.ctrl(st)}</m:phantPr><m:e>{a.xml}</m:e></m:phant>')], i, st
        if name == "substack":
            g, i = read_group(s, i)
            return [Atom(self.matrix([[self.row(r, st)] for r in split_top(g, ("\\\\",))], ["center"], st))], i, st
        if name in {"boxed", "fbox", "framebox"}:
            a, i = self._group_atom(s, i, st)
            return [Atom(f"<m:borderBox><m:borderBoxPr>{self.ctrl(st)}</m:borderBoxPr><m:e>{a.xml}</m:e></m:borderBox>")], i, st
        if name in {"cancel", "bcancel", "xcancel"}:
            a, i = self._group_atom(s, i, st)
            hide = "".join(f'<m:hide{x} m:val="1"/>' for x in ("Top", "Bot", "Left", "Right"))
            strike = {"cancel": '<m:strikeBLTR m:val="1"/>', "bcancel": '<m:strikeTLBR m:val="1"/>'}.get(
                name, '<m:strikeBLTR m:val="1"/><m:strikeTLBR m:val="1"/>')
            return [Atom(f"<m:borderBox><m:borderBoxPr>{hide}{strike}{self.ctrl(st)}</m:borderBoxPr><m:e>{a.xml}</m:e></m:borderBox>")], i, st
        if name in {"color", "textcolor"}:
            model, i = read_optional(s, i)
            col, i = read_group(s, i)
            hexa = self.color(col, model) if callable(self.color) else ""
            new = replace(st, color=hexa or st.color)
            if name == "color":
                return [], i, new
            g, i = read_group(s, i)
            return [Atom(self.row(g, new))], i, st
        if name in {"label", "tag", "vspace", "hspace", "mspace", "raisebox"}:
            _, i = read_group(s, i)
            return ([Atom(self.run("\u2003", st), "space")] if name == "hspace" else []), i, st
        if name in {"bf", "bfseries"}:
            return [], i, replace(st, sty="p", bold=True)
        if name in {"rm", "mathop", "mathrel", "mathbin", "mathord", "ensuremath", "smash", "mathclose", "mathopen"}:
            return [], i, replace(st, sty="p") if name == "rm" else st
        if name == "not":
            nxt, i, st = self._atom(s, i, st) if i < len(s) else ([], i, st)
            if nxt:
                nxt[0].xml = nxt[0].xml.replace("</m:t>", "\u0338</m:t>", 1)
            return nxt, i, st
        if "\\" + name in DELIMS:
            ch = DELIMS["\\" + name]
            kind = "open" if ch in "{⟨⌊⌈[" else "close" if ch in "}⟩⌋⌉]" else "ord"
            return [Atom(self.run(ch, st, upright=True), kind)], i, st
        if name in IGNORED:
            return [], i, st
        self.warnings.append(f"commande mathématique non convertie : \\{name}")
        return [Atom(self.run(name, st, upright=True))], i, st

    def _left(self, s: str, i: int, st: Style) -> tuple[list[Atom], int, Style]:
        def read_delim(k: int) -> tuple[str, int]:
            while k < len(s) and s[k] in " \t\n":
                k += 1
            m = re.match(r"\\([A-Za-z]+|.)|.", s[k:], re.S)
            tok = m.group(0) if m else "."
            return DELIMS.get(tok, tok if len(tok) == 1 else ""), k + len(tok)
        beg, i = read_delim(i)
        parts, start, depth, k, sep = [], i, 1, i, ""
        for m in re.finditer(r"\\(left|right|middle)(?![A-Za-z])", s[i:]):
            k = i + m.start()
            what = m.group(1)
            if what == "left":
                depth += 1
            elif what == "middle" and depth == 1:
                parts.append(s[start:k])
                sep, start = read_delim(i + m.end())
            elif what == "right":
                depth -= 1
                if depth == 0:
                    parts.append(s[start:k])
                    end, j = read_delim(i + m.end())
                    return [Atom(self.delim(beg, end, [self.row(p, st) for p in parts], st, sep))], j, st
        return [Atom(self.run(beg, st, upright=True), "open")], i, st

    def _env(self, env: str, s: str, i: int, st: Style) -> tuple[list[Atom], int, Style]:
        body, i = read_env(s, i, env)
        if env not in MATRICES:
            self.warnings.append(f"environnement mathématique non converti : {env}")
            return [Atom(self.row(body, st))], i, st
        aligns: list[str] = []
        if env in {"array", "tabular"}:
            _, k = read_optional(body, 0)
            spec, k = read_group(body, k)
            body = body[k:]
            spec = re.sub(r"[@!><]\{[^{}]*\}", "", spec)
            aligns = [{"l": "left", "r": "right"}.get(c, "center") for c in spec if c in "lcr"]
        elif env in {"aligned", "gathered", "split"}:
            _, k = read_optional(body, 0)
            body = body[k:]
        elif env in {"alignedat", "alignat", "alignat*", "subarray"}:
            _, k = read_group(body, 0)
            body = body[k:]
        body = re.sub(r"\\(hline|nonumber|notag)\b|\\label\{[^{}]*\}", "", body)
        rows = [split_top(r, ("&",)) for r in split_top(body, ("\\\\",))]
        rows = [r for r in rows if any(c.strip() for c in r)]
        if not rows:
            return [], i, st
        width = max(len(r) for r in rows)
        if env in ALIGNED:
            aligns = ["right" if k % 2 == 0 else "left" for k in range(width)]
        elif env in {"cases", "dcases"}:
            aligns = ["left"] * width
        aligns = (aligns + ["center"] * width)[:width]
        if len(rows) == 1 and width == 1 and MATRICES[env] == ("", ""):
            return [Atom(self.row(rows[0][0], st))], i, st
        x = self.matrix([[self.row(c, st) for c in r] for r in rows], aligns, st, tight=env in ALIGNED)
        beg, end = MATRICES[env]
        return [Atom(self.delim(beg, end, [x], st) if beg or end else x)], i, st

    def _siunitx(self, name: str, s: str, i: int, st: Style) -> tuple[str, int]:
        opts, i = read_optional(s, i)
        a, i = read_group(s, i)
        if name in {"unit", "si"}:
            return self.quantity("", a, opts, st), i
        if name == "num":
            return self.quantity(a, "", opts, st), i
        if name == "ang":
            return self.quantity(a, r"\degree", opts, st), i
        b, i = read_group(s, i)
        if name in {"qty", "SI"}:
            return self.quantity(a, b, opts, st), i
        u = ""
        if name != "numrange":
            u, i = read_group(s, i)
        return self.quantity(a, u, opts, st) + self.text(" à ", st) + self.quantity(b, u, opts, st), i

    def _text(self, tex: str, st: Style, italic: bool = False) -> str:
        """\\text{…}: words, with the $…$ and the siunitx quantities it may hold."""
        out = []
        for k, part in enumerate(re.split(r"(?<!\\)\$", tex)):
            if k % 2:
                out.append(self.row(part, st))
                continue
            pos = 0
            for m in re.finditer(r"\\(qty|SI|num|unit|si|ang)(?![A-Za-z])", part):
                if m.start() < pos:
                    continue
                out.append(self.text(plain(part[pos:m.start()]), st, italic=italic))
                x, pos = self._siunitx(m.group(1), part, m.end(), st)
                out.append(x)
            out.append(self.text(plain(part[pos:]), st, italic=italic))
        return "".join(out)

    # ------------------------------------------------------------ functions, sums and the scripts before a letter
    def join(self, atoms: list[Atom], st: Style = Style()) -> str:
        out: list[str] = []
        k = 0
        while k < len(atoms):
            x, k = self._one(atoms, k, st)
            out.append(x)
        return "".join(out)

    def _one(self, atoms: list[Atom], k: int, st: Style) -> tuple[str, int]:
        a = atoms[k]
        if a.kind == "pre":
            if k + 1 < len(atoms) and atoms[k + 1].kind == "ord":
                nxt, j = self._one(atoms, k + 1, st)
                return (f"<m:sPre><m:sPrePr>{self.ctrl(st)}</m:sPrePr><m:sub>{a.sub}</m:sub><m:sup>{a.sup}</m:sup>"
                        f"<m:e>{nxt}</m:e></m:sPre>"), j
            return self.scripts(self.run("\u200b", st, upright=True), a.sub, a.sup, st), k + 1
        if a.kind in {"func", "limit"}:
            base = a.xml
            if a.kind == "limit" and a.sub:
                base = self.limit(base, a.sub, st)
                base = self.scripts(base, "", a.sup, st)
            else:
                base = self.scripts(base, a.sub, a.sup, st)
            j, arg = self._argument(atoms, k + 1, st, sums=False)
            if not arg:
                return base, k + 1
            return f"<m:func><m:funcPr>{self.ctrl(st)}</m:funcPr><m:fName>{base}</m:fName><m:e>{arg}</m:e></m:func>", j
        if a.kind == "nary":
            j, arg = self._argument(atoms, k + 1, st, sums=True)
            if not arg:   # an empty place in a sum would show as a dotted box in Word
                return self.scripts(a.xml, a.sub, a.sup, st), k + 1
            loc = "subSup" if a.char in "∫∬∭∮" else "undOvr"
            hide = ("" if a.sub else '<m:subHide m:val="1"/>') + ("" if a.sup else '<m:supHide m:val="1"/>')
            return (f'<m:nary><m:naryPr><m:chr m:val="{a.char}"/><m:limLoc m:val="{loc}"/>{hide}{self.ctrl(st)}</m:naryPr>'
                    f"<m:sub>{a.sub}</m:sub><m:sup>{a.sup}</m:sup><m:e>{arg}</m:e></m:nary>"), j
        return a.xml, k + 1

    def _argument(self, atoms: list[Atom], k: int, st: Style, *, sums: bool) -> tuple[int, str]:
        """What a function or a sum applies to: (index after it, its OMML), ('', when nothing follows)."""
        out: list[str] = []
        while k < len(atoms) and atoms[k].kind == "space" and atoms[k].char not in {"quad", "qquad"}:
            k += 1
        depth = 0
        while k < len(atoms):
            a = atoms[k]
            wide = a.kind == "space" and a.char in {"quad", "qquad", ""}
            if depth == 0 and (a.kind in {"rel", "close", "punct"} or wide):
                break
            if depth == 0 and a.kind == "bin" and (not sums or a.xml.endswith((">+</m:t></m:r>", ">−</m:t></m:r>"))):
                break
            if depth == 0 and not sums and out and a.kind in {"func", "limit", "nary", "open", "space"}:
                break
            depth += {"open": 1, "close": -1}.get(a.kind, 0)
            x, k = self._one(atoms, k, st)
            out.append(x)
            if not sums and depth == 0 and a.kind in {"close", "func", "limit"}:
                break
        return k, "".join(out)


_PLAIN = {"ldots": "…", "dots": "…", "og": "«\u00a0", "fg": "\u00a0»", "degree": "°", "textdegree": "°", "times": "×",
          "quad": "\u2003", "qquad": "\u2003\u2003", "S": "§", "pm": "±", "euro": "€", "oe": "œ", "OE": "Œ", "ae": "æ",
          "AE": "Æ", "ss": "ß", "textasciitilde": "~", "textbackslash": "\\", "micro": "µ", "ohm": "Ω", "textmu": "µ",
          "AA": "Å", "rightarrow": "→", "to": "→", "leftarrow": "←", "approx": "≈", "infty": "∞", "textendash": "–",
          "textemdash": "—", "copyright": "©", "textbullet": "•", "bullet": "•", "cdot": "·", "textperiodcentered": "·",
          "textquoteright": "’", "textquoteleft": "‘", "textquotedblleft": "“", "textquotedblright": "”",
          "guillemotleft": "«", "guillemotright": "»", "textasciicircum": "^", "textless": "<", "textgreater": ">",
          "textbar": "|", "textunderscore": "_", "percent": "%", "celsius": "°C", "degreeCelsius": "°C", "i": "ı",
          "LaTeX": "LaTeX", "TeX": "TeX", "checkmark": "✓", "star": "⋆", "dag": "†", "pounds": "£", "enspace": "\u2002",
          "thinspace": "\u2009", "nobreakspace": "\u00a0", "space": " "}
_ACCENT = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "c": "\u0327", "=": "\u0304",
           "v": "\u030c", "r": "\u030a", "u": "\u0306", ".": "\u0307"}


def typography(s: str) -> str:
    """The characters TeX makes from ASCII, and the French no-break space before « : ; ? ! »."""
    s = s.replace("---", "—").replace("--", "–").replace("``", "“").replace("''", "”").replace("<<", "«").replace(">>", "»")
    s = s.replace("'", "’").replace("`", "‘").replace("~", "\u00a0")
    s = re.sub(r"[ \u00a0]+([:;?!»])", "\u00a0\\1", s)
    return re.sub(r"«[ \u00a0]*", "«\u00a0", s)


def plain(tex: str) -> str:
    """Text without its formatting commands."""
    import unicodedata
    tex = re.sub(r"\\([,;:]|thinspace)", "\u2009", tex)

    def accent(m: re.Match) -> str:
        return unicodedata.normalize("NFC", (m.group(2) or m.group(3)).replace("\\i", "i") + _ACCENT[m.group(1)])
    tex = re.sub(r"\\(['`^\"~=.])\s*(?:\{(\\?\w)\}|(\\i\b|\w))", accent, tex)
    tex = re.sub(r"\\([cvru])(?:\s*\{(\w)\}|\s+(\w))", accent, tex)
    tex = re.sub(r"\\([%#$_&{} ])", lambda m: {"{": "\ue000", "}": "\ue001", " ": " "}.get(m.group(1), m.group(1)), tex)
    tex = re.sub(r"\\([A-Za-z]+)\*?\s*(\{\})?", lambda m: _PLAIN.get(m.group(1), ""), tex)
    tex = re.sub(r"\\.", "", tex.replace("\\\\", " "))
    tex = re.sub(r"[{}]", "", tex).replace("\ue000", "{").replace("\ue001", "}")
    return typography(re.sub(r"\s*\n\s*", " ", tex))
