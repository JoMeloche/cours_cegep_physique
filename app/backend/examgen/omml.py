"""Word equations (OMML, the m: elements of a .docx) as LaTeX math.

Word stores an equation as a tree: fractions, exponents, roots, sums, matrices… Reading only its text loses that
(x² becomes « x2 », a/b becomes « ab »). This module walks the tree and writes the LaTeX that amsmath understands,
so the AI (or the teacher) receives $\\frac{a}{b}$ and $x^{2}$.
"""
from __future__ import annotations

from xml.etree import ElementTree as ET

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# characters Word puts in equations, and their LaTeX
SYMBOLS = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\varepsilon", "ϵ": r"\epsilon",
    "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta", "ϑ": r"\vartheta", "ι": r"\iota", "κ": r"\kappa",
    "λ": r"\lambda", "μ": r"\mu", "µ": r"\mu", "ν": r"\nu", "ξ": r"\xi", "π": r"\pi", "ρ": r"\rho",
    "σ": r"\sigma", "ς": r"\varsigma", "τ": r"\tau", "υ": r"\upsilon", "φ": r"\varphi", "ϕ": r"\phi",
    "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda", "Ξ": r"\Xi", "Π": r"\Pi",
    "Σ": r"\Sigma", "Υ": r"\Upsilon", "Φ": r"\Phi", "Ψ": r"\Psi", "Ω": r"\Omega",
    "×": r"\times", "·": r"\cdot", "⋅": r"\cdot", "∙": r"\cdot", "÷": r"\div", "±": r"\pm", "∓": r"\mp",
    "≤": r"\leq", "≥": r"\geq", "≠": r"\neq", "≈": r"\approx", "≅": r"\cong", "≡": r"\equiv", "∝": r"\propto",
    "∼": r"\sim", "≪": r"\ll", "≫": r"\gg",
    "∞": r"\infty", "∂": r"\partial", "∇": r"\nabla", "∆": r"\Delta", "°": r"^{\circ}", "′": r"'", "″": r"''",
    "→": r"\rightarrow", "←": r"\leftarrow", "↔": r"\leftrightarrow", "⇒": r"\Rightarrow", "⇔": r"\Leftrightarrow",
    "∈": r"\in", "∉": r"\notin", "⊂": r"\subset", "∪": r"\cup", "∩": r"\cap", "∀": r"\forall", "∃": r"\exists",
    "…": r"\ldots", "⋯": r"\cdots", "−": "-", "–": "-", "∗": "*", "ℏ": r"\hbar", "ℓ": r"\ell", "⊥": r"\perp",
    "∥": r"\parallel", "∠": r"\angle", "√": r"\surd", "∑": r"\sum", "∏": r"\prod", "∫": r"\int",
    "∮": r"\oint", "∬": r"\iint", "∭": r"\iiint",
    "%": r"\%", "#": r"\#", "&": r"\&", "$": r"\$", "{": r"\{", "}": r"\}", "_": r"\_", "~": r"\sim",
    "\\": r"\backslash", "\u2061": "", "\u200b": "", "\u2062": "", "\u2063": "", "\u00a0": " ",
}
NARY = {"∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∬": r"\iint", "∭": r"\iiint", "∮": r"\oint",
        "⋃": r"\bigcup", "⋂": r"\bigcap"}
ACCENTS = {"̂": r"\hat", "⃗": r"\vec", "⃑": r"\vec", "̇": r"\dot", "̈": r"\ddot",
           "̃": r"\tilde", "̄": r"\bar", "̅": r"\overline", "¯": r"\bar", "̌": r"\check",
           "́": r"\acute", "̀": r"\grave", "̆": r"\breve", "→": r"\vec"}
FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh",
             "ln", "log", "exp", "lim", "max", "min", "det", "sup", "inf"}
AUTO_FUNCTIONS = {"sin", "cos", "tan", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "ln", "log", "exp"}
DELIMS = {"(": "(", ")": ")", "[": "[", "]": "]", "{": r"\{", "}": r"\}", "|": "|", "‖": r"\|", "⟨": r"\langle",
          "⟩": r"\rangle", "⌊": r"\lfloor", "⌋": r"\rfloor", "⌈": r"\lceil", "⌉": r"\rceil", "": "."}


def _val(el: ET.Element | None, tag: str, default: str | None = None) -> str | None:
    """The m:val of a property child (m:chr, m:begChr…)."""
    if el is None:
        return default
    p = el.find(M + tag)
    if p is None:
        return default
    return p.get(M + "val", default)


def _text(s: str, plain: bool = False) -> str:
    if plain and len(s.strip()) > 1:
        word = s.strip()
        if word in FUNCTIONS:
            return "\\" + word + " "
        if word.isalpha():
            return r"\mathrm{" + word + "}"
        return r"\text{" + s + "}"
    out = []
    for ch in s:
        rep = SYMBOLS.get(ch, ch)
        if rep.startswith("\\") and rep[-1].isalpha():
            rep += " "
        out.append(rep)
    return "".join(out)


def _run(r: ET.Element) -> str:
    rpr = r.find(M + "rPr")
    normal = rpr is not None and rpr.find(M + "nor") is not None
    plain = normal or _val(rpr, "sty") == "p"
    s = "".join(t.text or "" for t in r.iter() if t.tag in (M + "t", W + "t"))
    if not s:
        return ""
    if normal and s.strip():
        return r"\text{" + s + "}"
    if not plain and s.strip() in AUTO_FUNCTIONS:   # a function name Word did not mark as such: sin, cos…
        return "\\" + s.strip() + " "
    return _text(s, plain)


def _group(s: str) -> str:
    s = s.strip()
    return "{" + s + "}"


def _arg(el: ET.Element | None) -> str:
    return _seq(el) if el is not None else ""


def _seq(el: ET.Element) -> str:
    return "".join(_node(c) for c in el)


def _node(el: ET.Element) -> str:  # one branch per OMML element
    tag = el.tag
    if tag.endswith("Pr") and tag.startswith(M):   # properties
        return ""
    if tag == M + "r" or tag == W + "r":
        return _run(el)
    if tag in (M + "e", M + "num", M + "den", M + "sub", M + "sup", M + "deg", M + "fName", M + "lim", M + "oMath"):
        return _seq(el)
    if tag == M + "f":
        num, den = _arg(el.find(M + "num")), _arg(el.find(M + "den"))
        kind = _val(el.find(M + "fPr"), "type", "bar")
        if kind == "lin":
            return f"{_group(num)}/{_group(den)}"
        if kind == "noBar":
            return rf"\genfrac{{}}{{}}{{0pt}}{{}}{_group(num)}{_group(den)}"
        return rf"\frac{_group(num)}{_group(den)}"
    if tag == M + "sSup":
        return f"{_group(_arg(el.find(M + 'e')))}^{_group(_arg(el.find(M + 'sup')))}"
    if tag == M + "sSub":
        return f"{_group(_arg(el.find(M + 'e')))}_{_group(_arg(el.find(M + 'sub')))}"
    if tag == M + "sSubSup":
        return (f"{_group(_arg(el.find(M + 'e')))}_{_group(_arg(el.find(M + 'sub')))}"
                f"^{_group(_arg(el.find(M + 'sup')))}")
    if tag == M + "sPre":
        return (f"{{}}_{_group(_arg(el.find(M + 'sub')))}^{_group(_arg(el.find(M + 'sup')))}"
                f"{_group(_arg(el.find(M + 'e')))}")
    if tag == M + "rad":
        deg = _arg(el.find(M + "deg")).strip()
        hide = _val(el.find(M + "radPr"), "degHide") in ("1", "on", "true")
        body = _group(_arg(el.find(M + "e")))
        return rf"\sqrt[{deg}]{body}" if deg and not hide else rf"\sqrt{body}"
    if tag == M + "d":
        pr = el.find(M + "dPr")
        beg, end, sep = _val(pr, "begChr", "("), _val(pr, "endChr", ")"), _val(pr, "sepChr", "|")
        parts = [_seq(e) for e in el.findall(M + "e")]
        inner = (" " + DELIMS.get(sep or "|", sep or "|") + " ").join(parts) if sep != "," else ", ".join(parts)
        return rf"\left{DELIMS.get(beg or '', beg)} {inner} \right{DELIMS.get(end or '', end)}"
    if tag == M + "nary":
        pr = el.find(M + "naryPr")
        op = NARY.get(_val(pr, "chr", "∫") or "∫", r"\int")
        sub, sup = _arg(el.find(M + "sub")).strip(), _arg(el.find(M + "sup")).strip()
        s = op
        if sub and _val(pr, "subHide") not in ("1", "on"):
            s += "_" + _group(sub)
        if sup and _val(pr, "supHide") not in ("1", "on"):
            s += "^" + _group(sup)
        return s + " " + _arg(el.find(M + "e"))
    if tag == M + "func":
        name = _arg(el.find(M + "fName")).strip()
        if name.replace("\\mathrm{", "").rstrip("}") in FUNCTIONS and name.startswith(r"\mathrm{"):
            name = "\\" + name[8:-1]
        return name + " " + _group(_arg(el.find(M + "e")))
    if tag == M + "acc":
        ch = _val(el.find(M + "accPr"), "chr", "̂") or "̂"
        return ACCENTS.get(ch, r"\hat") + _group(_arg(el.find(M + "e")))
    if tag == M + "bar":
        pos = _val(el.find(M + "barPr"), "pos", "bot")
        return (r"\overline" if pos == "top" else r"\underline") + _group(_arg(el.find(M + "e")))
    if tag == M + "groupChr":
        pr = el.find(M + "groupChrPr")
        top = _val(pr, "pos", "bot") == "top"
        return (r"\overbrace" if top else r"\underbrace") + _group(_arg(el.find(M + "e")))
    if tag in (M + "limLow", M + "limUpp"):
        base, lim = _arg(el.find(M + "e")).strip(), _arg(el.find(M + "lim"))
        if tag == M + "limLow":
            if base.rstrip() in {"\\" + f for f in FUNCTIONS} or base.startswith(r"\lim"):
                return f"{base}_{_group(lim)}"
            return rf"\underset{_group(lim)}{_group(base)}"
        return rf"\overset{_group(lim)}{_group(base)}"
    if tag == M + "m":
        rows = [" & ".join(_seq(e) for e in mr.findall(M + "e")) for mr in el.findall(M + "mr")]
        return r"\begin{matrix} " + r" \\ ".join(rows) + r" \end{matrix}"
    if tag == M + "eqArr":
        rows = [_seq(e) for e in el.findall(M + "e")]
        return r"\begin{gathered} " + r" \\ ".join(rows) + r" \end{gathered}"
    if tag in (M + "box", M + "borderBox", M + "phant"):
        return _arg(el.find(M + "e"))
    return _seq(el)


def _tidy(s: str) -> str:
    s = " ".join(s.split())
    return s.replace("{ ", "{").replace(" }", "}")


def to_latex(el: ET.Element) -> str:
    """One m:oMath as inline math ($…$), or an m:oMathPara as displayed math (\\[ … \\])."""
    if el.tag == M + "oMathPara":
        eqs = [_tidy(_seq(m)) for m in el.findall(M + "oMath")]
        eqs = [e for e in eqs if e]
        if not eqs:
            return ""
        return r"\[ " + r" \\ ".join(eqs) + r" \]" if len(eqs) == 1 else \
            r"\begin{gather*} " + r" \\ ".join(eqs) + r" \end{gather*}"
    s = _tidy(_seq(el))
    return f"${s}$" if s else ""
