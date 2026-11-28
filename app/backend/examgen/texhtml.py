"""LaTeX question text -> HTML for Moodle, with math left to Moodle's MathJax filter.

Only the LaTeX the question bank uses is understood: paragraphs, bold/italic, lists, center, tabular, siunitx
(\\qty, \\num, \\unit, \\ang), the bank's \\v{name} values and \\fpeval{…}, \\includegraphics and tikzpicture
figures. Math is written as \\( … \\) and \\[ … \\], which Moodle's MathJax filter renders.

Values are produced by a callback, so the same converter serves both question kinds:
    - fixed values (multiple choice, numerical): `value(name)` returns the formatted number;
    - Moodle calculated questions: `value(name)` returns "{name}", the wildcard Moodle replaces per student.
"""
from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass, field
from typing import Callable

# ------------------------------------------------------------------ units and numbers
_UNIT_MACROS = {
    "micro": "µ", "nano": "n", "pico": "p", "milli": "m", "centi": "c", "kilo": "k", "mega": "M", "giga": "G",
    "tera": "T", "femto": "f",
    "metre": "m", "meter": "m", "second": "s", "gram": "g", "kilogram": "kg", "ampere": "A", "kelvin": "K",
    "mole": "mol", "candela": "cd", "hertz": "Hz", "newton": "N", "joule": "J", "watt": "W", "pascal": "Pa",
    "coulomb": "C", "volt": "V", "ohm": "Ω", "farad": "F", "henry": "H", "tesla": "T", "weber": "Wb",
    "siemens": "S", "becquerel": "Bq", "electronvolt": "eV", "eV": "eV", "litre": "L", "liter": "L",
    "degreeCelsius": "°C", "celsius": "°C", "degree": "°", "percent": "%", "decibel": "dB", "bel": "B",
    "minute": "min", "hour": "h", "day": "d", "radian": "rad", "steradian": "sr", "dioptre": "D",
    "angstrom": "Å", "atomicmassunit": "u", "dalton": "Da", "lux": "lx", "lumen": "lm", "bar": "bar",
    "arcminute": "′", "arcsecond": "″",
}
_MATH_UNIT = {"µ": r"\mu ", "Ω": r"\Omega ", "°C": r"{}^{\circ}\mathrm{C}", "°": r"^{\circ}", "%": r"\%",
              "Å": r"\mathring{A}", "′": "'", "″": "''"}


def _units_plain(u: str) -> list[tuple[str, int]]:
    """siunitx unit text -> [(symbol, power)], e.g. '\\metre\\per\\second\\squared' -> [('m',1),('s',-2)]."""
    u = u.strip()
    if not u:
        return []
    if "\\" in u:
        out: list[tuple[str, int]] = []
        per = False
        prefix = ""
        for tok in re.findall(r"\\([A-Za-z]+)|\^\{?(-?\d+)\}?|([A-Za-z]+)|(\S)", u):
            name, power, word, other = tok
            if name in {"per"}:
                per = True
                continue
            if name in {"square", "squared"} or name in {"cubic", "cubed"}:
                p = 2 if name.startswith("squ") else 3
                if name in {"squared", "cubed"} and out:
                    s, q = out[-1]
                    out[-1] = (s, q * p)
                else:
                    prefix = f"^{p}|" + prefix
                continue
            if name in {"micro", "nano", "pico", "milli", "centi", "kilo", "mega", "giga", "tera", "femto"}:
                prefix += _UNIT_MACROS[name]
                continue
            if power and out:
                s, q = out[-1]
                out[-1] = (s, int(power) * (1 if q > 0 else -1))
                continue
            sym = _UNIT_MACROS.get(name, name) if name else (word or other)
            if sym in {"/", "."}:
                per = per or sym == "/"
                continue
            p = 1
            if prefix.startswith("^"):
                p = int(prefix[1]); prefix = prefix[3:]
            out.append((prefix + sym, -p if per else p))
            prefix = ""
            per = False
        return out
    # literal units: "m/s^2", "kg.m^2", "W/(m^2.K^4)", "J.s"
    out = []
    num, _, den = u.replace("(", "").replace(")", "").partition("/")
    for part, sign in ((num, 1), (den, -1)):
        for piece in re.split(r"[.·*~ ]+", part):
            if not piece:
                continue
            m = re.fullmatch(r"(.+?)\^\{?(-?\d+)\}?", piece)
            sym, p = (m.group(1), int(m.group(2))) if m else (piece, 1)
            out.append((sym, p * sign))
    return out


def unit_html(u: str) -> str:
    parts = _units_plain(u)
    if not parts:
        return ""
    pos = [(s, p) for s, p in parts if p > 0]
    neg = [(s, -p) for s, p in parts if p < 0]

    def join(items: list[tuple[str, int]]) -> str:
        return "·".join(html.escape(s) + (f"<sup>{p}</sup>" if p != 1 else "") for s, p in items)

    if not pos:
        return "·".join(html.escape(s) + f"<sup>−{-p}</sup>" for s, p in parts)
    if len(neg) == 1:
        return join(pos) + "/" + join(neg)
    if neg:
        return join(pos) + "/(" + join(neg) + ")"
    return join(pos)


def unit_math(u: str) -> str:
    parts = _units_plain(u)
    if not parts:
        return ""

    def sym(s: str) -> str:
        for k, v in _MATH_UNIT.items():
            if s == k:
                return v
            if s.startswith(k) and k == "µ":
                return r"\mu\mathrm{" + s[1:] + "}"
        return r"\mathrm{" + s + "}"

    pos = [(s, p) for s, p in parts if p > 0]
    neg = [(s, -p) for s, p in parts if p < 0]

    def join(items: list[tuple[str, int]]) -> str:
        return r"\cdot ".join(sym(s) + (f"^{{{p}}}" if p != 1 else "") for s, p in items)

    if not pos:
        return r"\cdot ".join(sym(s) + f"^{{{p}}}" for s, p in parts)
    if neg:
        den = join(neg)
        return join(pos) + "/" + (den if len(neg) == 1 else f"({den})")
    return join(pos)


_NUM_RE = re.compile(r"^\s*([-+−]?)(\d*)[.,]?(\d*)\s*(?:[eE]\s*([-+]?\d+))?\s*$")


def number_text(s: str, *, math_mode: bool) -> str:
    """A siunitx number ('2.5e-3') in French: 2,5 × 10⁻³ (text) or 2{,}5\\times 10^{-3} (math)."""
    s = s.strip()
    m = _NUM_RE.match(s)
    if not m or not (m.group(2) or m.group(3)):
        return s if math_mode else html.escape(s)
    sign, whole, frac, exp = m.groups()
    sign = "−" if sign in {"-", "−"} else ""
    mant = (whole or "0") + ((("{,}" if math_mode else ",") + frac) if frac else "")
    if math_mode:
        sign = "-" if sign else ""
        out = sign + mant
        if exp is not None:
            out = (out + r"\times " if out not in {"1", "-1"} else out[:-1]) + f"10^{{{int(exp)}}}"
        return out
    out = sign + mant
    if exp is not None:
        e = int(exp)
        out += f" × 10<sup>{'−' if e < 0 else ''}{abs(e)}</sup>"
    return out


def round_number(x: float, opts: str) -> str:
    """Apply \\qty[round-mode=…,round-precision=…] options to a computed value."""
    o = dict(kv.split("=", 1) for kv in re.findall(r"[\w-]+=[^,\]]+", opts or ""))
    mode = o.get("round-mode", "figures" if not opts else "none").strip()
    prec = int(o.get("round-precision", 3))
    if not math.isfinite(x):
        return "?"
    sci = "scientific" in o.get("exponent-mode", "")
    if mode == "places":
        return f"{x:.{prec}f}"
    if mode == "figures" or sci:
        if x == 0:
            return "0"
        mag = math.floor(math.log10(abs(x)))
        if sci or mag < -3 or mag >= 6:
            mant = x / 10 ** mag
            ms = f"{mant:.{prec - 1}f}"
            if abs(float(ms)) >= 10:
                mag += 1
                ms = f"{x / 10 ** mag:.{prec - 1}f}"
            return f"{ms}e{mag}"
        return f"{x:.{max(0, prec - 1 - mag)}f}"
    r = repr(round(x, 10))
    return r[:-2] if r.endswith(".0") else r


# ------------------------------------------------------------------ the converter
class TexError(ValueError):
    pass


@dataclass
class Converter:
    value: Callable[[str], str]                       # \v{name} -> text placed in the output
    fpeval: Callable[[str, str], str]                 # (expression with values, siunitx options) -> number text
    figure: Callable[[str], str | None] = lambda name: None        # \includegraphics file -> img src
    tikz: Callable[[str], str | None] = lambda src: None           # tikzpicture source -> img src
    warnings: list[str] = field(default_factory=list)

    # ---- entry point
    def convert(self, tex: str) -> str:
        tex = _strip_comments(tex)
        self._s = tex
        self._i = 0
        body = self._text(stop=None)
        return _paragraphs(body)

    # ---- low-level reading
    def _peek(self, n: int = 1) -> str:
        return self._s[self._i:self._i + n]

    def _group(self) -> str:
        """Raw content of the next {…} group (skipping spaces); '' when there is none."""
        s, i = self._s, self._i
        while i < len(s) and s[i] in " \t\n":
            i += 1
        if i >= len(s) or s[i] != "{":
            return ""
        depth, j = 0, i
        while j < len(s):
            c = s[j]
            if c == "\\":
                j += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    self._i = j + 1
                    return s[i + 1:j]
            j += 1
        raise TexError("accolade non fermée")

    def _optional(self) -> str:
        s, i = self._s, self._i
        while i < len(s) and s[i] in " \t":
            i += 1
        if i >= len(s) or s[i] != "[":
            return ""
        depth, j = 0, i
        while j < len(s):
            if s[j] == "[":
                depth += 1
            elif s[j] == "]":
                depth -= 1
                if depth == 0:
                    self._i = j + 1
                    return s[i + 1:j]
            elif s[j] == "{":
                self._i = j
                self._group()
                j = self._i
                continue
            j += 1
        return ""

    def _star(self) -> None:
        if self._peek() == "*":
            self._i += 1

    def _sub(self, tex: str) -> str:
        """Convert a fragment in text mode."""
        saved = self._s, self._i
        self._s, self._i = tex, 0
        try:
            return self._text(stop=None)
        finally:
            self._s, self._i = saved

    def _sub_math(self, tex: str) -> str:
        saved = self._s, self._i
        self._s, self._i = tex, 0
        try:
            return self._math(stop=None)
        finally:
            self._s, self._i = saved

    def _env_body(self, name: str) -> str:
        """Raw text up to the matching \\end{name}."""
        s = self._s
        depth, j = 1, self._i
        pat = re.compile(r"\\(begin|end)\{" + re.escape(name) + r"\}")
        while True:
            m = pat.search(s, j)
            if not m:
                raise TexError(f"\\begin{{{name}}} sans \\end")
            depth += 1 if m.group(1) == "begin" else -1
            if depth == 0:
                body = s[self._i:m.start()]
                self._i = m.end()
                return body
            j = m.end()

    # ---- text mode
    def _text(self, stop: str | None) -> str:
        out: list[str] = []
        s = self._s
        while self._i < len(s):
            c = s[self._i]
            if stop and s.startswith(stop, self._i):
                self._i += len(stop)
                return "".join(out)
            if c == "\\":
                out.append(self._text_macro())
            elif c == "$":
                if s.startswith("$$", self._i):
                    self._i += 2
                    out.append(r"\[" + self._math(stop="$$") + r"\]")
                else:
                    self._i += 1
                    out.append(r"\(" + self._math(stop="$") + r"\)")
            elif c == "{":
                out.append(self._sub(self._group()))
            elif c == "}":
                self._i += 1
            elif c == "~":
                out.append("&nbsp;")
                self._i += 1
            elif c == "&":
                out.append("&amp;")
                self._i += 1
            elif c == "<":
                out.append("&lt;")
                self._i += 1
            elif c == ">":
                out.append("&gt;")
                self._i += 1
            elif s.startswith("``", self._i) or s.startswith("''", self._i):
                out.append("“" if s[self._i] == "`" else "”")
                self._i += 2
            elif s.startswith("---", self._i):
                out.append("—")
                self._i += 3
            elif s.startswith("--", self._i):
                out.append("–")
                self._i += 2
            else:
                out.append(c)
                self._i += 1
        return "".join(out)

    def _name(self) -> str:
        s, i = self._s, self._i + 1
        if i < len(s) and not s[i].isalpha():
            self._i = i + 1
            return s[i]
        j = i
        while j < len(s) and s[j].isalpha():
            j += 1
        self._i = j
        return s[i:j]

    def _text_macro(self) -> str:
        name = self._name()
        simple = {"%": "%", "&": "&amp;", "#": "#", "_": "_", "$": "$", "{": "{", "}": "}", " ": " ", ",": "&thinsp;",
                  ";": " ", ":": " ", "!": "", "-": "", "/": "", "'": "’", "ldots": "…", "dots": "…",
                  "og": "«&nbsp;", "fg": "&nbsp;»", "degree": "°", "textdegree": "°", "times": "×",
                  "quad": "&emsp;", "qquad": "&emsp;&emsp;", "newline": "<br>", "linebreak": "<br>",
                  "textendash": "–", "textemdash": "—", "S": "§", "copyright": "©", "pm": "±", "euro": "€",
                  "oe": "œ", "OE": "Œ", "ae": "æ", "ss": "ß", "textasciitilde": "~", "textbackslash": "\\",
                  "par": "\n\n", "item": "", "micro": "µ", "ohm": "Ω", "textmu": "µ", "AA": "Å",
                  "rightarrow": "→", "to": "→", "leftarrow": "←", "approx": "≈", "infty": "∞"}
        if name == "\\":
            self._star()
            self._optional()
            return "<br>"
        if name in simple:
            return simple[name]
        if name in {"textbf", "textit", "emph", "underline", "texttt", "textsuperscript", "textsubscript", "textsc",
                    "textup", "textrm", "textsf", "mbox", "text", "textnormal", "hbox"}:
            inner = self._sub(self._group())
            tag = {"textbf": "strong", "textit": "em", "emph": "em", "underline": "u", "texttt": "code",
                   "textsuperscript": "sup", "textsubscript": "sub"}.get(name)
            return f"<{tag}>{inner}</{tag}>" if tag else inner
        if name in {"bf", "bfseries"}:
            return ""
        if name in {"noindent", "small", "footnotesize", "scriptsize", "tiny", "large", "Large", "LARGE", "huge",
                    "normalsize", "medskip", "bigskip", "smallskip", "vfill", "hfill", "centering", "raggedright",
                    "raggedleft", "clearpage", "newpage", "pagebreak", "nopagebreak", "hrulefill", "dotfill",
                    "relax", "displaystyle", "protect", "null", "leavevmode", "itshape", "normalfont", "upshape",
                    "selectfont", "allowbreak", "nobreak", "indent", "choices", "sloppy", "break", "unskip"}:
            return ""
        if name in {"vspace", "hspace", "label", "phantom", "hphantom", "vphantom", "ref", "pagestyle",
                    "thispagestyle", "addpoints", "setlength", "addtolength", "vskip", "hskip"}:
            self._star()
            self._group()
            if name in {"setlength", "addtolength"}:
                self._group()
            return ""
        if name == "rule":
            self._optional()
            self._group()
            self._group()
            return ""
        if name in {"section", "subsection", "subsubsection", "paragraph"}:
            self._star()
            inner = self._sub(self._group())
            return f"\n\n<strong>{inner}</strong>\n\n" if inner.strip() else ""
        if name in {"v", "vsi"}:
            return self.value(self._group().strip())
        if name == "fpeval":
            return number_text(self.fpeval(self._group(), ""), math_mode=False)
        if name in {"qty", "SI"}:
            opts = self._optional()
            val, unit = self._group(), self._group()
            u = unit_html(unit)
            return self._number(val, opts, False) + ("" if u in {"°", "′", "″"} else "&nbsp;") + u
        if name in {"num"}:
            opts = self._optional()
            return self._number(self._group(), opts, False)
        if name in {"unit", "si"}:
            self._optional()
            return unit_html(self._group())
        if name == "ang":
            self._optional()
            return self._number(self._group(), "", False) + "°"
        if name in {"qtyrange", "SIrange", "numrange"}:
            opts = self._optional()
            a, b = self._group(), self._group()
            unit = self._group() if name != "numrange" else ""
            u = ("&nbsp;" + unit_html(unit)) if unit else ""
            return f"{self._number(a, opts, False)}{u} à {self._number(b, opts, False)}{u}"
        if name == "includegraphics":
            self._optional()
            path = self._group().strip()
            src = self.figure(path.rsplit("/", 1)[-1])
            if not src:
                self.warnings.append(f"figure introuvable : {path}")
                return ""
            return f'<img src="{html.escape(src)}" alt="Figure" style="max-width:100%;height:auto">'
        if name in {"(", "["}:
            close = r"\)" if name == "(" else r"\]"
            return ("\\" + name) + self._math(stop=close) + close
        if name == "begin":
            return self._environment(self._group().strip())
        if name == "end":
            self._group()
            return ""
        if name in {"pgfmathsetmacro", "pgfmathtruncatemacro", "def", "newcommand", "renewcommand", "providecommand"}:
            self.warnings.append(f"\\{name} hors d'une figure : ignoré")
            if name == "def":
                while self._i < len(self._s) and self._s[self._i] != "{":
                    self._i += 1
            else:
                self._group()
                self._optional()
            self._group()
            return ""
        if not name:
            return ""
        # unknown macro: keep its arguments' text
        self.warnings.append(f"commande LaTeX non convertie : \\{name}")
        self._optional()
        args = []
        while self._peek() == "{":
            args.append(self._sub(self._group()))
        return " ".join(args)

    def _number(self, val: str, opts: str, math_mode: bool) -> str:
        v = val.strip()
        m = re.fullmatch(r"\\(v|vsi)\{([^{}]*)\}", v)
        if m:
            return self.value(m.group(2).strip())
        if "\\fpeval" in v:
            inner = v.strip()
            inner = inner[len("\\fpeval"):].strip()
            if inner.startswith("{") and inner.endswith("}"):
                inner = inner[1:-1]
            return number_text(self.fpeval(inner, opts), math_mode=math_mode)
        if "\\v" in v:
            # e.g. \num{-\v{x}}: substitute and keep the text
            return self._sub_math(v) if math_mode else self._sub(v)
        return number_text(v, math_mode=math_mode)

    def _environment(self, name: str) -> str:
        if name in {"enumerate", "itemize"}:
            opts = self._optional()
            body = self._env_body(name)
            items = _split_items(body)
            lst = "ul" if name == "itemize" else "ol"
            style = ""
            if name == "enumerate":
                style = ""
                if "\\Alph" in opts:
                    style = ' style="list-style-type:upper-alpha"'
                elif "\\alph" in opts:
                    style = ' style="list-style-type:lower-alpha"'
                elif "\\roman" in opts:
                    style = ' style="list-style-type:lower-roman"'
            lis = "".join(f"<li>{_paragraphs(self._sub(it), inline=True)}</li>" for it in items)
            return f"\n\n<{lst}{style}>{lis}</{lst}>\n\n"
        if name in {"center", "figure", "figure*", "flushleft", "flushright", "minipage", "small", "footnotesize"}:
            if name in {"figure", "figure*"}:
                self._optional()
            if name == "minipage":
                self._optional()
                self._group()
            body = self._env_body(name)
            inner = self._sub(body)
            align = {"center": "center", "figure": "center", "figure*": "center", "flushright": "right"}.get(name)
            if align:
                return f'\n\n<div style="text-align:{align}">{_paragraphs(inner, inline=True)}</div>\n\n'
            return inner
        if name == "tikzpicture":
            opts = self._optional()
            body = self._env_body(name)
            src = "\\begin{tikzpicture}" + (f"[{opts}]" if opts else "") + body + "\\end{tikzpicture}"
            img = self.tikz(src)
            if not img:
                self.warnings.append("figure TikZ non produite (LaTeX introuvable ?)")
                return ""
            return f'<img src="{html.escape(img)}" alt="Figure" style="max-width:100%;height:auto">'
        if name == "tabular":
            self._optional()
            self._group()
            body = self._env_body(name)
            rows = []
            for row in re.split(r"\\\\(?:\[[^\]]*\])?", body):
                row = re.sub(r"\\(hline|toprule|midrule|bottomrule)\b|\\cline\{[^}]*\}", "", row).strip()
                if not row:
                    continue
                cells = _split_cells(row)
                rows.append("<tr>" + "".join(
                    f'<td style="padding:2px 10px;border:1px solid #ccc">{self._sub(c).strip()}</td>' for c in cells)
                    + "</tr>")
            return ('\n\n<table style="border-collapse:collapse;margin:auto">' + "".join(rows) + "</table>\n\n")
        if name in {"equation", "equation*", "align", "align*", "gather", "gather*", "displaymath", "multline*"}:
            body = self._env_body(name)
            inner = self._sub_math(body)
            if name.startswith("align"):
                return r"\[\begin{aligned}" + inner + r"\end{aligned}\]"
            return r"\[" + inner + r"\]"
        body = self._env_body(name)
        self.warnings.append(f"environnement non converti : {name}")
        return self._sub(body)

    # ---- math mode: copied for MathJax, with siunitx and values converted
    def _math(self, stop: str | None) -> str:
        out: list[str] = []
        s = self._s
        while self._i < len(s):
            if stop and s.startswith(stop, self._i):
                self._i += len(stop)
                return "".join(out)
            c = s[self._i]
            if c == "\\":
                j = self._i
                name = self._name()
                if name in {"qty", "SI"}:
                    opts = self._optional()
                    val, unit = self._group(), self._group()
                    u = unit_math(unit)
                    out.append(self._number(val, opts, True) + (r"\," + u if u else ""))
                elif name == "num":
                    opts = self._optional()
                    out.append(self._number(self._group(), opts, True))
                elif name in {"unit", "si"}:
                    self._optional()
                    out.append(unit_math(self._group()))
                elif name == "ang":
                    self._optional()
                    out.append(self._number(self._group(), "", True) + r"^{\circ}")
                elif name in {"v", "vsi"}:
                    out.append(self.value(self._group().strip()))
                elif name == "fpeval":
                    out.append(number_text(self.fpeval(self._group(), ""), math_mode=True))
                elif name in {"text", "textrm", "mbox", "textit", "textbf"}:
                    inner = self._group()
                    out.append("\\" + name + "{" + self._sub(inner).replace("&nbsp;", "~") + "}")
                elif name == "degree":
                    out.append(r"^{\circ}")
                elif name == "micro":
                    out.append(r"\mu")
                elif name == "ohm":
                    out.append(r"\Omega")
                elif name == "celsius" or name == "degreeCelsius":
                    out.append(r"{}^{\circ}\mathrm{C}")
                elif name == "percent":
                    out.append(r"\%")
                else:
                    out.append(s[j:self._i])
            elif c == "<":
                out.append("&lt;")
                self._i += 1
            elif c == ">":
                out.append("&gt;")
                self._i += 1
            elif c == "&":
                out.append("&amp;")
                self._i += 1
            else:
                out.append(c)
                self._i += 1
        if stop:
            raise TexError(f"mode mathématique non fermé ({stop})")
        return "".join(out)


def _strip_comments(tex: str) -> str:
    return re.sub(r"(?<!\\)%[^\n]*", "", tex)


def _split_items(body: str) -> list[str]:
    """Top-level \\item pieces of a list body (nested lists stay inside their item)."""
    items, depth, last, i = [], 0, None, 0
    pat = re.compile(r"\\begin\{(?:enumerate|itemize)\}|\\end\{(?:enumerate|itemize)\}|\\item\b(\s*\[[^\]]*\])?")
    for m in pat.finditer(body):
        t = m.group(0)
        if t.startswith("\\begin"):
            depth += 1
        elif t.startswith("\\end"):
            depth -= 1
        elif depth == 0:
            if last is not None:
                items.append(body[last:m.start()])
            last = m.end()
    if last is not None:
        items.append(body[last:])
    return [x.strip() for x in items]


def _split_cells(row: str) -> list[str]:
    cells, depth, cur, i = [], 0, [], 0
    while i < len(row):
        c = row[i]
        if c == "\\" and i + 1 < len(row):
            cur.append(row[i:i + 2])
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        if c == "&" and depth == 0:
            cells.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    cells.append("".join(cur))
    return cells


def _paragraphs(text: str, inline: bool = False) -> str:
    """Blank lines -> <p>; block elements stay as they are."""
    chunks = [c.strip() for c in re.split(r"\n\s*\n", text)]
    chunks = [re.sub(r"\s*\n\s*", " ", c) for c in chunks if c]
    if inline and len(chunks) <= 1:
        return chunks[0] if chunks else ""
    out = []
    for c in chunks:
        if re.match(r"^<(ol|ul|div|table)\b", c):
            out.append(c)
        else:
            out.append(f"<p>{c}</p>")
    return "".join(out)


def split_parts(body: str) -> tuple[str, list[str], str] | None:
    """A développement question as (statement before the list, the items' LaTeX, text after), or None."""
    tex = _strip_comments(body)
    m = re.search(r"\\begin\{enumerate\}", tex)
    if not m:
        return None
    depth, j = 0, m.start()
    pat = re.compile(r"\\(begin|end)\{enumerate\}")
    for mm in pat.finditer(tex, m.start()):
        depth += 1 if mm.group(1) == "begin" else -1
        if depth == 0:
            inner_start = tex.index("}", m.start()) + 1
            # skip an optional [label=…]
            rest = tex[inner_start:mm.start()]
            ro = re.match(r"\s*\[[^\]]*\]", rest)
            if ro:
                rest = rest[ro.end():]
            return tex[:m.start()], _split_items(rest), tex[mm.end():]
    return None


def expand_simple_defs(tex: str) -> str:
    """Expand argument-less \\def\\name{…} macros and \\ifcase N\\or…\\fi once values are in place."""
    defs: dict[str, str] = {}
    out, i = [], 0
    pat = re.compile(r"\\def\\([A-Za-z]+)\{")
    while True:
        m = pat.search(tex, i)
        if not m:
            out.append(tex[i:])
            break
        out.append(tex[i:m.start()])
        depth, j = 1, m.end()
        while j < len(tex) and depth:
            if tex[j] == "\\":
                j += 2
                continue
            depth += {"{": 1, "}": -1}.get(tex[j], 0)
            j += 1
        defs[m.group(1)] = tex[m.end():j - 1]
        i = j
        if i < len(tex) and tex[i] == "%":
            i += 1
    text = "".join(out)
    for _ in range(3):
        for name, body in defs.items():
            text = re.sub(r"\\" + name + r"(?![A-Za-z])(\{\})?", lambda _m, b=body: b, text)

    def ifcase(m: re.Match) -> str:
        n = int(m.group(1))
        branches = m.group(2).split("\\or")
        return branches[n].strip() if 0 <= n < len(branches) else ""
    return re.sub(r"\\ifcase\s*(\d+)\s*(.*?)\\fi", ifcase, text, flags=re.S)
