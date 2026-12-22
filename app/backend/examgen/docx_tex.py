"""Expand a LaTeX document the way TeX would before it is converted to Word: user macros (\\newcommand, \\def),
\\fpeval calculations and conditions disappear; what is left is plain LaTeX with its final values."""
from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, field
from decimal import Context, Decimal, localcontext

from .docx_math import read_group, read_optional

MAX_OUTPUT = 4_000_000
MAX_DEPTH = 80


class DocxError(ValueError):
    pass


def _deg(f):
    return lambda x: f(math.radians(x))


_FP = {"sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan,
       "sind": _deg(math.sin), "cosd": _deg(math.cos), "tand": _deg(math.tan),
       "asind": lambda x: math.degrees(math.asin(x)), "acosd": lambda x: math.degrees(math.acos(x)),
       "atand": lambda x: math.degrees(math.atan(x)),
       "sqrt": math.sqrt, "ln": math.log, "exp": math.exp, "abs": abs, "min": min, "max": max, "logb": math.log10,
       "floor": math.floor, "ceil": math.ceil, "trunc": math.trunc, "fact": lambda n: math.factorial(int(min(n, 170))),
       "atan2": math.atan2, "atan2d": lambda y, x: math.degrees(math.atan2(y, x)),
       "sign": lambda x: (x > 0) - (x < 0)}
_PGF = {**_FP, "sin": _FP["sind"], "cos": _FP["cosd"], "tan": _FP["tand"], "asin": _FP["asind"], "acos": _FP["acosd"],
        "atan": _FP["atand"], "log10": math.log10, "pow": lambda a, b: math.pow(a, b), "int": math.trunc,
        "mod": math.fmod, "atan2": lambda y, x: math.degrees(math.atan2(y, x)), "deg": math.degrees,
        "rad": math.radians, "veclen": math.hypot, "div": lambda a, b: math.trunc(a / b)}
_NAMES = {"pi": math.pi, "deg": math.pi / 180, "e": math.e, "inf": math.inf, "nan": math.nan, "true": 1.0, "false": 0.0}


def _round(x: Decimal, n: Decimal = Decimal(0)) -> Decimal:
    """l3fp's round: ties to even on the decimal digits."""
    return Decimal(round(x, int(n)))


_DEC = Context(prec=16, Emax=9999, Emin=-9999)     # l3fp computes on 16 decimal digits: 93.75 stays 93.75


def _dec(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(repr(float(x)))


def _power(a: Decimal, b: Decimal) -> Decimal:
    if abs(b) > 4096 and abs(a) != 1:
        raise DocxError("nombre trop grand")
    if a < 0 and b != b.to_integral_value():
        raise DocxError("racine d'un nombre négatif")
    with localcontext(_DEC) as c:
        c.prec = 22
        v = a ** b
    return _DEC.plus(v)


def fp_value(src: str, *, pgf: bool = False) -> Decimal:
    """The value of an \\fpeval (or pgfmath) expression. DocxError when it is not understood or has no value."""
    funcs = _PGF if pgf else _FP
    s = re.sub(r"\s+", " ", src.replace("{", "(").replace("}", ")").replace("\\,", "")).strip()
    s = s.replace("^", "**").replace("&&", " and ").replace("||", " or ").replace("−", "-")
    s = re.sub(r"!(?!=)", " not ", s)
    s = re.sub(r"(?<![<>=!])=(?!=)", "==", s)
    cond = None
    if "?" in s:                                     # a ? b : c
        test, _, rest = s.partition("?")
        yes, _, no = rest.partition(":")
        cond = (test, yes, no)
        if "?" in yes:
            raise DocxError(f"calcul non compris : {src}")
    if cond:
        return fp_value(cond[1], pgf=pgf) if fp_value(cond[0], pgf=pgf) else fp_value(cond[2], pgf=pgf)
    s = re.sub(r"(?<![\w.])0+(?=\d)", "", s)           # 05 is not a Python number
    s = re.sub(r"(?<![\w.])(\d+\.?\d*)\s*\(", r"\1*(", s).replace(")(", ")*(")     # l3fp multiplies 2(3)
    s = re.sub(r"(?<![\w.])(\d+\.?\d*|\.\d+)(?=pi\b)", r"\1*", s)

    def go(n: ast.AST):
        if isinstance(n, ast.Expression):
            return go(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return _dec(n.value)
        if isinstance(n, ast.Name) and n.id in _NAMES:
            return _dec(_NAMES[n.id])
        if isinstance(n, ast.UnaryOp):
            v = go(n.operand)
            return -v if isinstance(n.op, ast.USub) else Decimal(int(not v)) if isinstance(n.op, ast.Not) else v
        if isinstance(n, ast.BoolOp):
            vals = [go(v) for v in n.values]
            return Decimal(int(all(vals) if isinstance(n.op, ast.And) else any(vals)))
        if isinstance(n, ast.Compare):
            left, ok = go(n.left), True
            for op, right in zip(n.ops, n.comparators):
                r = go(right)
                ok = ok and {ast.Lt: left < r, ast.LtE: left <= r, ast.Gt: left > r, ast.GtE: left >= r,
                             ast.Eq: left == r, ast.NotEq: left != r}[type(op)]
                left = r
            return Decimal(int(ok))
        if isinstance(n, ast.BinOp):
            a, b = go(n.left), go(n.right)
            if isinstance(n.op, ast.Pow):
                return _power(a, b)
            f = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b}
            if type(n.op) in f:
                return f[type(n.op)]()
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and (n.func.id in funcs or n.func.id == "round") and not n.keywords:
            args = [go(a) for a in n.args]
            if n.func.id == "round":
                return _round(*args)
            if n.func.id == "sqrt":
                return args[0].sqrt()
            if n.func.id in {"min", "max", "abs"}:
                return Decimal(funcs[n.func.id](*args))
            if len(args) == 2 and n.func.id in {"atan", "atand"}:
                n.func.id = "atan2" if n.func.id == "atan" else "atan2d"
            # 15 digits: sind(30) is 0.5, not a float's 0.49999999999999994
            return Decimal(f"{float(funcs[n.func.id](*[float(a) for a in args])):.14e}")
        raise DocxError(f"calcul non compris : {src}")
    try:
        with localcontext(_DEC):
            return go(ast.parse(s.strip(), mode="eval"))
    except DocxError:
        raise
    except (SyntaxError, ArithmeticError, ValueError, TypeError, KeyError, RecursionError):
        raise DocxError(f"calcul non compris : {src}") from None


def fp_text(d: Decimal) -> str:
    """A value as \\fpeval writes it: 16 digits, never an exponent."""
    if not d.is_finite():
        return "nan" if d.is_nan() else "inf" if d > 0 else "-inf"
    d = d.normalize(_DEC)
    if d and abs(d.adjusted()) > 400:
        raise DocxError("nombre trop grand")
    return f"{d:f}" if d else "0"


@dataclass
class Macro:
    nargs: int = 0
    default: str | None = None
    body: str = ""


def strip_comments(tex: str) -> str:
    """Remove % comments with their line end, as TeX does; a blank line after one still ends the paragraph."""
    out, i = [], 0
    for m in re.finditer(r"\\.|%[^\n]*(\n[ \t]*|$)", tex, re.S):
        if m.group(0)[0] == "\\":
            continue
        out.append(tex[i:m.start()])
        i = m.end()
        if i < len(tex) and tex[i] == "\n" and m.start() and tex[m.start() - 1] != "\n":
            out.append("\n")
    out.append(tex[i:])
    return "".join(out)


_LEN = {"pt": 1.0, "cm": 28.4527559, "mm": 2.84527559, "in": 72.27, "bp": 1.00375, "pc": 12.0, "em": 10.95, "ex": 4.7,
        "sp": 1 / 65536}


def _length_pt(s: str) -> float:
    m = re.match(r"\s*([-+]?[\d.,]+)\s*([a-z]{2})?", s)
    if not m:
        raise DocxError(f"longueur non comprise : {s}")
    return float(m.group(1).replace(",", ".")) * _LEN.get(m.group(2) or "pt", 1.0)


_DEFINERS = {"newcommand", "renewcommand", "providecommand", "DeclareRobustCommand", "DeclareMathOperator"}


@dataclass
class Expander:
    warnings: list[str] = field(default_factory=list)
    macros: dict[str, Macro] = field(default_factory=dict)
    preamble: set[str] = field(default_factory=set)            # macros the figures' own preamble already defines
    protected: frozenset[str] = frozenset()                    # commands the converter knows: never redefined
    _size: int = 0

    def expand(self, s: str, depth: int = 0) -> str:
        if depth > MAX_DEPTH:
            raise DocxError("Commande LaTeX qui s'appelle elle-même : conversion en Word impossible")
        out: list[str] = []
        i, n = 0, len(s)
        while i < n:
            j = s.find("\\", i)
            if j < 0:
                out.append(s[i:])
                break
            out.append(s[i:j])
            m = re.compile(r"\\([A-Za-z@]+|.)", re.S).match(s, j)
            if not m:
                break
            name, i = m.group(1), m.end()
            if not name.isalpha():
                out.append(m.group(0))
                continue
            text, i = self._macro(name, s, i, depth)
            self._size += len(text)
            if self._size > MAX_OUTPUT:
                raise DocxError("Document trop long pour la conversion en Word")
            out.append(text)
        return "".join(out)

    def _macro(self, name: str, s: str, i: int, depth: int) -> tuple[str, int]:
        if name in _DEFINERS:
            return "", self._newcommand(name, s, i)
        if name in {"def", "gdef", "edef", "xdef"}:
            return "", self._def(s, i, depth if name[0] in "ex" else None)
        if name == "fpeval":
            g, i = read_group(s, i)
            return self._fp(self.expand(g, depth + 1)), i
        if name in {"pgfmathsetmacro", "pgfmathtruncatemacro"}:
            target, i = read_group(s, i)
            g, i = read_group(s, i)
            try:
                v = fp_value(self.expand(g, depth + 1), pgf=True)
                self.macros[target.strip().lstrip("\\")] = Macro(
                    body=str(math.trunc(v)) if "truncate" in name else fp_text(round(v, 5)))
            except DocxError as exc:
                self.warnings.append(str(exc))
            return "", i
        if name == "ifcase":
            return self._ifcase(s, i, depth)
        if name in {"ifnum", "ifdim", "ifodd", "iftrue", "iffalse", "ifdefined"}:
            return self._if(name, s, i, depth)
        if name == "ifthenelse":
            test, i = read_group(s, i)
            yes, i = read_group(s, i)
            no, i = read_group(s, i)
            return self.expand(yes if self._test(self.expand(test, depth + 1)) else no, depth + 1), i
        if name == "expanded":
            g, i = read_group(s, i)
            return self.expand(g, depth + 1), i
        if name == "noexpand":
            return "", i
        if name == "string":
            m = re.compile(r"\s*(\\?.)", re.S).match(s, i)
            return (m.group(1), m.end()) if m else ("", i)
        if name == "begin":
            env, k = read_group(s, i)
            if env.strip() == "tikzpicture":
                from .docx_math import read_env
                body, k = read_env(s, k, env)
                return "\\begin{tikzpicture}" + self._figure_macros(body) + body + "\\end{tikzpicture}", k
            return "\\begin", i
        mac = self.macros.get(name)
        if mac is None:
            return "\\" + name, i
        args: list[str] = []
        if mac.default is not None:
            opt, k = read_optional(s, i)
            args.append(opt if k != i else mac.default)
            i = k
        while len(args) < mac.nargs:
            g, i = read_group(s, i)
            args.append(g)
        if not mac.nargs:
            while i < len(s) and s[i] in " \t":
                i += 1
        body = re.sub(r"#(\d)", lambda m: args[int(m.group(1)) - 1] if int(m.group(1)) <= len(args) else "", mac.body)
        text = self.expand(body, depth + 1)
        # \name followed by a letter: keep them apart
        if re.search(r"\\[A-Za-z]+$", text) and i < len(s) and s[i].isalpha():
            text += " "
        return text, i

    # ------------------------------------------------------------ definitions
    def _define(self, name: str, mac: Macro, *, provide: bool = False) -> None:
        if name and name not in self.protected and not (provide and name in self.macros):
            self.macros[name] = mac

    def _newcommand(self, how: str, s: str, i: int) -> int:
        if i < len(s) and s[i] == "*":
            i += 1
        name, i = read_group(s, i)
        name = name.strip().lstrip("\\")
        if how == "DeclareMathOperator":
            body, i = read_group(s, i)
            self._define(name, Macro(body=rf"\operatorname{{{body}}}"))
            return i
        count, i = read_optional(s, i)
        default, k = read_optional(s, i)
        has = k != i
        body, i = read_group(s, k)
        self._define(name, Macro(int(count) if count.strip().isdigit() else 0, default if has else None, body),
                     provide=how == "providecommand")
        return i

    def _def(self, s: str, i: int, depth: int | None) -> int:
        m = re.compile(r"\s*\\([A-Za-z@]+|.)([^{]*)", re.S).match(s, i)
        if not m:
            return i
        body, i = read_group(s, m.end())
        params = m.group(2).strip()
        if re.fullmatch(r"(#\d)*", params):
            self._define(m.group(1), Macro(params.count("#"), None, body if depth is None else self.expand(body, depth + 1)))
        return i

    def _figure_macros(self, body: str) -> str:
        """The definitions of the document a TikZ figure uses (its own preamble does not have them)."""
        need: dict[str, Macro] = {}
        todo = [body]
        while todo:
            for name in set(re.findall(r"\\([A-Za-z]+)", todo.pop())):
                mac = self.macros.get(name)
                if mac and name not in need and name not in self.preamble and mac.default is None:
                    need[name] = mac
                    todo.append(mac.body)
        # read back by docx_export.figure_source, which puts them before the figure
        return "".join(f"%%DEF\\def\\{n}{''.join(f'#{k + 1}' for k in range(m.nargs))}{{{m.body}}}%%END"
                       for n, m in need.items())

    # ------------------------------------------------------------ calculations and conditions
    def _fp(self, src: str) -> str:
        try:
            return fp_text(fp_value(src))
        except DocxError as exc:
            self.warnings.append(str(exc))
            return "?"

    def _test(self, t: str) -> bool:
        t = t.strip()
        for word, join in ((r"\\or(?![A-Za-z])|\\OR(?![A-Za-z])", any), (r"\\and(?![A-Za-z])|\\AND(?![A-Za-z])", all)):
            parts = re.split(word, t)
            if len(parts) > 1:
                return join(self._test(p) for p in parts)
        if m := re.match(r"\\(not|NOT)(?![A-Za-z])\s*", t):
            return not self._test(t[m.end():])
        if m := re.fullmatch(r"\\\((.*)\\\)", t, re.S):
            return self._test(m.group(1))
        if m := re.fullmatch(r"\\equal\s*\{(.*?)\}\s*\{(.*?)\}", t, re.S):
            return m.group(1).strip() == m.group(2).strip()
        if m := re.fullmatch(r"\\(lengthtest|isodd)\s*\{(.*)\}", t, re.S):
            if m.group(1) == "isodd":
                return int(_length_pt(m.group(2))) % 2 == 1
            t = m.group(2)
        m = re.fullmatch(r"(.+?)([<>=])(.+)", t, re.S)
        if not m:
            self.warnings.append(f"condition non comprise : {t[:60]}")
            return False
        try:
            a, b = _length_pt(m.group(1)), _length_pt(m.group(3))
        except (DocxError, ValueError):
            return m.group(2) == "=" and m.group(1).strip() == m.group(3).strip()
        return a < b if m.group(2) == "<" else a > b if m.group(2) == ">" else a == b

    def _branches(self, s: str, i: int) -> tuple[str, list[str], str | None, int]:
        """From just after \\if…: (text up to the first \\or/\\else/\\fi, the \\or branches, the \\else one, end)."""
        parts, other, start, depth = [], None, i, 0
        in_else = False
        for m in re.compile(r"\\(if[a-z]*|or|else|fi)(?![A-Za-z])").finditer(s, i):
            w = m.group(1)
            if w.startswith("if"):
                if w not in {"iff", "ifthenelse"}:
                    depth += 1
                continue
            if w == "fi" and depth:
                depth -= 1
                continue
            if depth:
                continue
            piece = s[start:m.start()]
            if in_else:
                other = piece
            else:
                parts.append(piece)
            start = m.end()
            if w == "else":
                in_else = True
            if w == "fi":
                return parts[0], parts[1:], other, start
        self.warnings.append("condition sans \\fi")
        return s[i:], [], None, len(s)

    def _ifcase(self, s: str, i: int, depth: int) -> tuple[str, int]:
        head, ors, other, end = self._branches(s, i)
        num, rest = self._number(head, depth)
        cases = [rest, *ors]
        pick = cases[int(num)] if 0 <= num < len(cases) else (other or "")
        return self.expand(pick, depth + 1).lstrip(" "), end

    def _number(self, s: str, depth: int) -> tuple[float, str]:
        """A TeX number at the start of s, macros expanded: (value, what follows)."""
        s = s.lstrip()
        if s.startswith("\\"):
            m = re.match(r"\\([A-Za-z]+)", s)
            text, k = self._macro(m.group(1), s, m.end(), depth) if m else ("0", len(s))
            s = text + s[k:]
        m = re.match(r"\s*([-+]?\d*\.?\d+)\s?(pt|cm|mm|in|em)?\s?", s)
        if not m:
            return 0, s
        return float(m.group(1)) * (_LEN[m.group(2)] if m.group(2) else 1), s[m.end():]

    def _if(self, kind: str, s: str, i: int, depth: int) -> tuple[str, int]:
        head, _, other, end = self._branches(s, i)
        if kind in {"iftrue", "iffalse"}:
            ok, rest = kind == "iftrue", head
        elif kind == "ifdefined":
            m = re.match(r"\s*\\([A-Za-z@]+)", head)
            ok, rest = bool(m), head[m.end():] if m else head
        else:
            a, rest = self._number(head, depth)
            if kind == "ifodd":
                ok = int(a) % 2 == 1
            else:
                m = re.match(r"\s*([<>=])", rest)
                b, rest = self._number(rest[m.end():], depth) if m else (0.0, rest)
                op = m.group(1) if m else "="
                ok = a < b if op == "<" else a > b if op == ">" else a == b
        return self.expand(rest if ok else other or "", depth + 1).lstrip(" "), end
