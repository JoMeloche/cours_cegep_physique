"""Moodle XML export of quizzes: questions from the bank as Moodle questions, ready for
Banque de questions > Importer > « Format XML Moodle ».

    conceptuel question     -> multichoice (choices, answer letter, explanation as general feedback)
    développement question  -> one Moodle « calculated » question per part: Moodle draws one of the value sets
                               we computed (constraints respected) and checks the answer within a tolerance.
                               When a part cannot be calculated (a figure drawn from the values, text values…)
                               it becomes a « numerical » question with one fixed value set.
    comments                -> the essay « Questions ou commentaires? » Jo ends his quizzes with

Math stays LaTeX between \\( \\) and \\[ \\] for Moodle's MathJax filter; figures travel inside the file.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import html
import math
import random
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

from . import expr as E
from . import texhtml as T
from . import values as V
from .latex import find_engine, substitute
from .model import Part, Question

COMMENTS_TEXT = ("<p>Avez-vous des questions ou des commentaires à propos de la matière couverte par ce test "
                 "ou du cours en général? N'hésitez pas à me les transmettre en écrivant dans la fenêtre "
                 "ci-dessous!</p>")
JUSTIFICATION_RE = re.compile(r"(\\noindent\s*)?\\textbf\{\s*Justification.*\Z", re.S)
VALUE_SETS = 30


class ExportError(ValueError):
    pass


@dataclass
class Rendered:
    """One Moodle question, ready to write."""
    kind: str                     # multichoice | calculated | numerical | essay
    name: str
    text: str                     # HTML
    files: dict[str, bytes] = field(default_factory=dict)
    feedback: str = ""
    answers: list[tuple[float, str]] = field(default_factory=list)   # multichoice (fraction, html)
    shuffle: bool = True
    formula: str = ""             # calculated
    datasets: dict[str, list[float]] = field(default_factory=dict)   # wildcard -> values per item
    dataset_range: dict[str, tuple[float, float, int]] = field(default_factory=dict)
    answer: float = 0.0           # numerical
    tolerance: float = 0.02       # relative
    sigfigs: int = 3
    source: str = ""              # question id (and part)
    note: str = ""                # why a part fell back to fixed values, etc.
    warnings: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ figures
class Figures:
    """Bank figures and TikZ pictures as image files: name -> bytes, plus the src the HTML uses."""

    def __init__(self, figures_dir: Path, preamble: str, *, inline: bool = False, latex_cfg: dict | None = None,
                 cache_dir: Path | None = None):
        self.dir = Path(figures_dir)
        self.preamble = preamble
        self.inline = inline          # data: URIs (on-screen preview) instead of @@PLUGINFILE@@
        self.cfg = latex_cfg or {}
        self.cache = cache_dir or Path(tempfile.gettempdir()) / "examgen-tikz"
        self.cache.mkdir(parents=True, exist_ok=True)

    def src(self, name: str, data: bytes, files: dict[str, bytes]) -> str:
        if self.inline:
            mime = "image/svg+xml" if name.endswith(".svg") else "image/png" if name.endswith(".png") else "image/jpeg"
            return f"data:{mime};base64," + base64.b64encode(data).decode()
        files[name] = data
        return "@@PLUGINFILE@@/" + name

    def bank(self, name: str, files: dict[str, bytes]) -> str | None:
        p = self.dir / Path(name).name
        if not p.exists():
            for ext in (".png", ".jpg", ".jpeg", ".svg"):
                if (self.dir / (Path(name).stem + ext)).exists():
                    p = self.dir / (Path(name).stem + ext)
                    break
            else:
                return None
        if p.suffix.lower() == ".pdf":
            return None
        return self.src(p.name, p.read_bytes(), files)

    def tikz(self, source: str, files: dict[str, bytes]) -> str | None:
        key = hashlib.sha1((self.preamble + source).encode()).hexdigest()[:16]
        for ext in (".svg", ".png"):
            hit = self.cache / f"{key}{ext}"
            if hit.exists():
                return self.src(f"figure-{key}{ext}", hit.read_bytes(), files)
        out = _render_tikz(self.preamble, source, self.cache / key, self.cfg)
        if not out:
            return None
        shutil.copy(out, self.cache / f"{key}{out.suffix}")
        return self.src(f"figure-{key}{out.suffix}", out.read_bytes(), files)


_PKG_RE = re.compile(r"^\\(usepackage|usetikzlibrary|sisetup|newcommand|renewcommand|providecommand|def)\b.*$", re.M)


def _figure_doc(preamble: str, source: str, driver: str) -> str:
    keep = [ln for ln in preamble.splitlines() if _PKG_RE.match(ln.strip()) and "geometry" not in ln
            and "<<" not in ln]
    drv = r"\def\pgfsysdriver{pgfsys-dvisvgm.def}" + "\n" if driver == "dvisvgm" else ""
    return ("\\documentclass[border=2pt" + (",dvisvgm" if driver == "dvisvgm" else "") + "]{standalone}\n" + drv
            + "\n".join(keep) + "\n\\begin{document}\n" + source + "\n\\end{document}\n")


def _render_tikz(preamble: str, source: str, workdir: Path, cfg: dict) -> Path | None:
    """TikZ -> SVG (latex + dvisvgm) or PNG (pdflatex + pdftoppm). None when no tool is available."""
    from . import latex as LX
    workdir.mkdir(parents=True, exist_ok=True)
    env = None
    if LX.RESTRICTED:
        import os
        env = {**os.environ, "openin_any": "p", "openout_any": "p", "shell_escape": "p"}
    tex_bin = cfg.get("path", "") if not LX.RESTRICTED else ""
    latex = find_engine("latex", tex_bin)
    dvisvgm = find_engine("dvisvgm", tex_bin)
    if latex and dvisvgm:
        (workdir / "fig.tex").write_text(_figure_doc(preamble, source, "dvisvgm"), encoding="utf-8")
        try:
            r = subprocess.run([latex, "-interaction=nonstopmode", "-halt-on-error", "fig.tex"], cwd=workdir,
                               capture_output=True, timeout=60, env=env)
            if r.returncode == 0:
                r = subprocess.run([dvisvgm, "--no-fonts", "--exact-bbox", "-o", "fig.svg", "fig.dvi"], cwd=workdir,
                                   capture_output=True, timeout=60)
                if r.returncode == 0 and (workdir / "fig.svg").exists():
                    return workdir / "fig.svg"
        except (OSError, subprocess.TimeoutExpired):
            pass
    pdflatex = find_engine("pdflatex", tex_bin)
    pdftoppm = shutil.which("pdftoppm")
    if pdflatex and pdftoppm:
        (workdir / "fig.tex").write_text(_figure_doc(preamble, source, "pdf"), encoding="utf-8")
        try:
            r = subprocess.run([pdflatex, "-interaction=nonstopmode", "-halt-on-error", "fig.tex"], cwd=workdir,
                               capture_output=True, timeout=60, env=env)
            if r.returncode == 0:
                subprocess.run([pdftoppm, "-png", "-r", "160", "-singlefile", "fig.pdf", "fig"], cwd=workdir,
                               capture_output=True, timeout=60)
                if (workdir / "fig.png").exists():
                    return workdir / "fig.png"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


# ------------------------------------------------------------------ formulas
_FUNCS = {"sqrt": "sqrt", "sin": "sin", "cos": "cos", "tan": "tan", "asin": "asin", "acos": "acos", "atan": "atan",
          "atan2": "atan2", "exp": "exp", "log": "log", "ln": "log", "log10": "log10", "abs": "abs",
          "floor": "floor", "ceil": "ceil", "round": "round", "min": "min", "max": "max",
          "deg": "rad2deg", "rad": "deg2rad"}


class NoFormula(ValueError):
    pass


def moodle_formula(source: str, var: Callable[[str], str]) -> str:
    """One of our expressions as a Moodle calculated formula; `var(name)` gives the text for a name."""
    tree = E.parse(source, _KNOWN_NAMES)  # names were checked when the question loaded; this only builds text

    def num(x: float) -> str:
        r = repr(float(x))
        return r[:-2] if r.endswith(".0") else r

    def go(n: ast.AST) -> str:
        if isinstance(n, ast.Expression):
            return go(n.body)
        if isinstance(n, ast.Constant):
            return num(n.value)
        if isinstance(n, ast.Name):
            if n.id == "pi":
                return "pi()"
            if n.id in E.CONSTANTS:
                return num(E.CONSTANTS[n.id])
            return var(n.id)
        if isinstance(n, ast.UnaryOp):
            if isinstance(n.op, ast.USub):
                return f"(-{go(n.operand)})"
            if isinstance(n.op, ast.UAdd):
                return go(n.operand)
        if isinstance(n, ast.BinOp):
            a, b = go(n.left), go(n.right)
            if isinstance(n.op, ast.Pow):
                return f"pow({a},{b})"
            if isinstance(n.op, ast.FloorDiv):
                return f"floor({a}/{b})"
            op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Mod: "%"}.get(type(n.op))
            if op:
                return f"({a}{op}{b})"
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS:
            args = [go(a) for a in n.args]
            f = _FUNCS[n.func.id]
            if f in {"min", "max"} and len(args) < 2:
                raise NoFormula(f)
            return f"{f}({','.join(args)})"
        raise NoFormula(type(n).__name__)

    return go(tree)


class _Any(set):
    def __contains__(self, item: object) -> bool:  # every name is accepted while building text
        return True


_KNOWN_NAMES = _Any()


def eval_moodle_formula(formula: str, values: dict[str, float]) -> float:
    """Evaluate our own Moodle formula in Python (used to check it against our answer)."""
    py = re.sub(r"\{([A-Za-z][\w]*)\}", lambda m: repr(float(values[m.group(1)])), formula)
    env = {"pow": math.pow, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
           "asin": math.asin, "acos": math.acos, "atan": math.atan, "atan2": math.atan2, "exp": math.exp,
           "log": math.log, "log10": math.log10, "abs": abs, "floor": math.floor, "ceil": math.ceil, "round": round,
           "min": min, "max": max, "rad2deg": math.degrees, "deg2rad": math.radians, "pi": lambda: math.pi}
    return float(eval(py, {"__builtins__": {}}, env))  # noqa: S307 - text we generated from a whitelisted AST


# ------------------------------------------------------------------ building questions
@dataclass
class Builder:
    figures: Figures
    tolerance: float = 0.02
    value_sets: int = VALUE_SETS
    seed: int = 1

    # ---- shared helpers
    def _converter(self, files: dict[str, bytes], value: Callable[[str], str],
                   fpeval: Callable[[str, str], str]) -> T.Converter:
        return T.Converter(value=value, fpeval=fpeval, figure=lambda n: self.figures.bank(n, files),
                           tikz=lambda src: self.figures.tikz(src, files))

    def _fixed(self, q: Question, rng: random.Random) -> tuple[dict[str, Any], Callable[[str], str],
                                                             Callable[[str, str], str]]:
        vals = V.draw(q, rng) if q.variables else {}
        disp = V.formatted(q, vals)

        def value(n: str) -> str:
            return disp.get(n, n)

        def fpeval(src: str, opts: str) -> str:
            x = V._fp_value(_degrees(src.replace("{,}", ".")))
            if x is None:
                raise T.TexError(f"\\fpeval non évaluable : {src}")
            return T.round_number(x, opts)
        return vals, value, fpeval

    def _fixed_text(self, q: Question, tex: str, vals: dict[str, Any], conv: T.Converter) -> str:
        filled = substitute(tex, V.formatted(q, vals), V.formatted_si(q, vals))
        filled = T.expand_simple_defs(filled)
        return conv.convert(filled)

    # ---- conceptual -> multichoice
    def concept(self, q: Question) -> Rendered:
        if not q.choices:
            raise ExportError(f"{q.id} : question conceptuelle sans choix de réponse")
        letter = (q.answer or "").strip().upper()
        idx = ord(letter) - 65 if letter else -1
        if not 0 <= idx < len(q.choices):
            raise ExportError(f"{q.id} : bonne réponse {q.answer!r} absente des choix")
        files: dict[str, bytes] = {}
        rng = random.Random(f"{self.seed}:{q.id}")
        vals, value, fpeval = self._fixed(q, rng)
        conv = self._converter(files, lambda n: T.number_text(value(n), math_mode=False), fpeval)
        body = JUSTIFICATION_RE.sub("", q.clean_body).replace("\\choices", "")
        text = self._fixed_text(q, body, vals, conv)
        answers = [(100.0 if i == idx else 0.0, self._fixed_text(q, c, vals, conv)) for i, c in enumerate(q.choices)]
        fb = self._fixed_text(q, q.explanation, vals, conv) if q.explanation else ""
        return Rendered("multichoice", q.title, text, files, fb, answers, shuffle=not q.pin_last, source=q.id,
                        warnings=_dedupe(conv.warnings))

    # ---- développement -> calculated (or numerical)
    def parts_of(self, q: Question) -> list[Part]:
        return [p for p in q.parts if p.expr or (p.equation and p.find)]

    def development(self, q: Question, keys: list[str] | None = None) -> list[Rendered]:
        parts = self.parts_of(q)
        if not parts:
            raise ExportError(f"{q.id} : aucune réponse numérique (parties sans formule)")
        if keys:
            unknown = [k for k in keys if k not in {p.key for p in parts}]
            if unknown:
                raise ExportError(f"{q.id} : partie(s) inconnue(s) {', '.join(unknown)}")
        chosen = [p for p in parts if not keys or p.key in keys]
        split = T.split_parts(q.clean_body)
        per_item = bool(split and len(split[1]) == len(q.parts))
        out = []
        for p in chosen:
            i = [x.key for x in q.parts].index(p.key)
            item_tex = split[1][i] if per_item else None
            out.append(self._dev_part(q, p, split if per_item else None, item_tex, chr(97 + i)))
        return out

    def _part_text(self, q: Question, p: Part, split, item_tex: str | None, letter: str) -> tuple[str, str]:
        unit = T.unit_html(p.unit)
        ask = (f"Donnez votre réponse en {unit}" if unit else "Donnez votre réponse") + \
              f", avec {p.sigfigs} chiffres significatifs."
        if split is not None and item_tex is not None:
            stem, _, after = split
            return stem + f"\n\n\\textbf{{{letter})}} " + item_tex + "\n\n" + after, ask
        label = p.label or p.find or p.key
        return q.clean_body, f"<strong>Répondez à : {html.escape(label)}.</strong> " + ask

    def _dev_part(self, q: Question, p: Part, split, item_tex: str | None, letter: str) -> Rendered:
        tex, ask = self._part_text(q, p, split, item_tex, letter)
        name = f"{q.title} ({letter if split is not None else p.key})"
        why = _why_fixed(q, tex)
        if not why:
            try:
                return self._calculated(q, p, tex, ask, name)
            except (NoFormula, ExportError, T.TexError, E.ExprError, ValueError) as exc:
                why = str(exc) or type(exc).__name__
        r = self._numerical(q, p, tex, ask, name)
        r.note = f"valeurs fixes : {why}"
        return r

    def _answer(self, q: Question, p: Part, vals: dict[str, Any]) -> float:
        from .solve import solve_parts
        res = {r.key: r.value for r in solve_parts(q, vals, with_latex=False)}
        if p.key not in res or not math.isfinite(res[p.key]):
            raise ExportError(f"{q.id} : partie {p.key} sans valeur")
        return float(res[p.key])

    def _numerical(self, q: Question, p: Part, tex: str, ask: str, name: str) -> Rendered:
        files: dict[str, bytes] = {}
        rng = random.Random(f"{self.seed}:{q.id}:{p.key}")
        vals, value, fpeval = self._fixed(q, rng)
        conv = self._converter(files, lambda n: T.number_text(value(n), math_mode=False), fpeval)
        text = self._fixed_text(q, tex, vals, conv) + f"<p>{ask}</p>"
        ans = self._answer(q, p, vals)
        return Rendered("numerical", name, text, files, answer=_round_sig(ans, p.sigfigs + 2),
                        tolerance=self.tolerance, sigfigs=p.sigfigs, source=f"{q.id}#{p.key}",
                        warnings=_dedupe(conv.warnings))

    def _calculated(self, q: Question, p: Part, tex: str, ask: str, name: str) -> Rendered:
        numeric = [n for n, v in q.variables.items() if v.numeric]
        rng = random.Random(f"{self.seed}:{q.id}")
        sets: list[dict[str, Any]] = []
        for _ in range(self.value_sets):
            s = V.draw(q, rng, avoid=sets)
            if s in sets:
                break
            sets.append(s)
        if not sets:
            raise ExportError("aucune valeur")
        # wildcard names: the variable names, unless the text already holds {name} by itself
        used_text = re.sub(r"\\(v|vsi)\{[^{}]*\}", "", tex)  # {x} already in the LaTeX itself (\frac{x}{2}…)
        wild = {n: (n if "{" + n + "}" not in used_text else n + "_v") for n in numeric}
        # \fpeval in the text: a hidden value per set (r1, r2, …), rounded as siunitx would
        fp_sets: dict[str, list[str]] = {}
        fp_names: dict[tuple[str, str], str] = {}

        def fpeval(src: str, opts: str) -> str:
            key = (src, opts)
            if key not in fp_names:
                fp_names[key] = f"r{len(fp_names) + 1}"
            return "{" + fp_names[key] + "}"

        files: dict[str, bytes] = {}
        conv = self._converter(files, lambda n: "{" + wild.get(n, n) + "}", fpeval)
        text = conv.convert(tex) + f"<p>{ask}</p>"
        # compute the hidden values for every set
        for (src, opts), w in fp_names.items():
            col = []
            for s in sets:
                filled = substitute(src, V.formatted(q, s), V.formatted_si(q, s))
                x = V._fp_value(_degrees(filled))
                if x is None:
                    raise ExportError("\\fpeval non évaluable")
                col.append(T.round_number(x, opts))
            fp_sets[w] = col
        answers = [self._answer(q, p, s) for s in sets]
        # the formula: our expression in Moodle syntax, or a hidden column of answers
        si = {n: q.variables[n].si for n in numeric}

        def var_text(n: str) -> str:
            if n in wild:
                return "{" + wild[n] + "}" if si[n] == 1 else f"({{{wild[n]}}}*{si[n]!r})"
            raise NoFormula(n)

        def resolver(upto: int) -> Callable[[str], str]:
            """Names in a part's formula: a variable first, else the result of an earlier part (inlined)."""
            earlier = {(x.find or x.key): i for i, x in enumerate(q.parts[:upto])}

            def name(n: str) -> str:
                if n in wild:
                    return var_text(n)
                if n in earlier and q.parts[earlier[n]].expr:
                    return "(" + moodle_formula(q.parts[earlier[n]].expr, resolver(earlier[n])) + ")"
                raise NoFormula(n)
            return name
        formula = ""
        try:
            var_or_part = resolver(q.parts.index(p))
            if not p.expr:
                raise NoFormula("équation")
            formula = moodle_formula(p.expr, var_or_part)
            for s, a in zip(sets, answers):
                got = eval_moodle_formula(formula, {wild[n]: float(s[n]) for n in numeric})
                if not math.isclose(got, a, rel_tol=1e-6, abs_tol=1e-12):
                    raise NoFormula("vérification")
        except (NoFormula, KeyError, ValueError, ZeroDivisionError, OverflowError, TypeError, RecursionError):
            formula = "{ans}"
        datasets: dict[str, list[float]] = {}
        ranges: dict[str, tuple[float, float, int]] = {}
        names_in_use = set(re.findall(r"\{([A-Za-z][\w]*)\}", text + formula))
        for n in numeric:
            w = wild[n]
            if w not in names_in_use:
                continue
            v = q.variables[n]
            col = [float(s[n]) for s in sets]
            dec = V.display_decimals(v)
            if dec is None:
                dec = max((V._decimals_of(x) for x in col), default=0)
            datasets[w] = col
            ranges[w] = (float(v.min if v.min is not None else min(col)), float(v.max if v.max is not None else max(col)),
                         int(dec))
        for w, col in fp_sets.items():
            datasets[w] = [float(x) for x in col]
            ranges[w] = (min(datasets[w]), max(datasets[w]), max(V._decimals_of(float(x)) for x in col))
        if formula == "{ans}":
            datasets["ans"] = [_round_sig(a, p.sigfigs + 3) for a in answers]
            ranges["ans"] = (min(datasets["ans"]), max(datasets["ans"]), 6)
        if not datasets:
            raise ExportError("aucune valeur aléatoire dans l'énoncé")
        return Rendered("calculated", name, text, files, formula=formula, datasets=datasets, dataset_range=ranges,
                        tolerance=self.tolerance, sigfigs=p.sigfigs, source=f"{q.id}#{p.key}",
                        warnings=_dedupe(conv.warnings))


def _degrees(src: str) -> str:
    """l3fp's degree functions (cosd, sind, …) in terms of the ones our evaluator knows."""
    return re.sub(r"\b(sin|cos|tan)d\(", r"\1(pi/180*", re.sub(r"\ba(sin|cos|tan)d\(", r"180/pi*a\1(", src))


def _why_fixed(q: Question, tex: str) -> str:
    if any(v.type == "text" for v in q.variables.values()):
        return "valeurs de type texte"
    if not any(v.numeric for v in q.variables.values()):
        return "aucune variable"
    for m in re.finditer(r"\\begin\{tikzpicture\}(.*?)\\end\{tikzpicture\}", tex, re.S):
        if "\\v{" in m.group(1) or "\\fpeval" in m.group(1):
            return "la figure dépend des valeurs"
    if "\\def" in tex or "\\ifcase" in tex:
        return "macros LaTeX qui dépendent des valeurs"
    return ""


def _round_sig(x: float, sig: int) -> float:
    return float(V.round_sig(x, max(1, sig)))


def _dedupe(xs: list[str]) -> list[str]:
    return list(dict.fromkeys(xs))


def essay_comments() -> Rendered:
    return Rendered("essay", "Questions ou commentaires?", COMMENTS_TEXT)


# ------------------------------------------------------------------ XML
def _t(s: str) -> str:
    return "<text>" + xml_escape(s) + "</text>"


def _cdata(s: str) -> str:
    return "<text><![CDATA[" + s.replace("]]>", "]]]]><![CDATA[>") + "]]></text>"


def _files(files: dict[str, bytes]) -> str:
    return "".join(f'<file name="{xml_escape(n)}" path="/" encoding="base64">{base64.b64encode(b).decode()}</file>'
                   for n, b in files.items())


def _num(x: float) -> str:
    if x == 0:
        return "0"
    r = repr(float(x))
    return r[:-2] if r.endswith(".0") else r


def _common(r: Rendered, grade: float) -> str:
    return (f"<name>{_t(r.name)}</name>"
            f'<questiontext format="html">{_cdata(r.text)}{_files(r.files)}</questiontext>'
            f'<generalfeedback format="html">{_cdata(r.feedback)}</generalfeedback>'
            f"<defaultgrade>{_num(grade)}</defaultgrade><penalty>0.3333333</penalty><hidden>0</hidden>"
            f"<idnumber></idnumber>")


def question_xml(r: Rendered, grade: float = 1.0) -> str:
    head = f'<question type="{r.kind}">' + _common(r, grade)
    fb = ('<correctfeedback format="html"><text>Votre réponse est correcte.</text></correctfeedback>'
          '<partiallycorrectfeedback format="html"><text>Votre réponse est partiellement correcte.</text>'
          '</partiallycorrectfeedback><incorrectfeedback format="html"><text>Votre réponse est incorrecte.</text>'
          '</incorrectfeedback>')
    if r.kind == "multichoice":
        ans = "".join(f'<answer fraction="{_num(f)}" format="html">{_cdata(a)}'
                      f'<feedback format="html"><text></text></feedback></answer>' for f, a in r.answers)
        return (head + "<single>true</single>"
                f"<shuffleanswers>{'true' if r.shuffle else 'false'}</shuffleanswers>"
                "<answernumbering>ABCD</answernumbering><showstandardinstruction>0</showstandardinstruction>"
                + fb + "<shownumcorrect/>" + ans + "</question>")
    units = ("<unitgradingtype>0</unitgradingtype><unitpenalty>0.1000000</unitpenalty>"
             "<showunits>3</showunits><unitsleft>0</unitsleft>")
    if r.kind == "numerical":
        tol = abs(r.answer) * r.tolerance
        return (head + f'<answer fraction="100" format="moodle_auto_format">{_t(_num(r.answer))}'
                f'<feedback format="html"><text></text></feedback><tolerance>{_num(tol)}</tolerance></answer>'
                + units + "</question>")
    if r.kind == "calculated":
        defs = []
        for w, col in r.datasets.items():
            lo, hi, dec = r.dataset_range[w]
            items = "".join(f"<dataset_item><number>{i}</number><value>{_num(v)}</value></dataset_item>"
                            for i, v in enumerate(col, start=1))
            defs.append(f"<dataset_definition><status>{_t('private')}</status><name>{_t(w)}</name>"
                        f"<type>calculated</type><distribution>{_t('uniform')}</distribution>"
                        f"<minimum>{_t(_num(lo))}</minimum><maximum>{_t(_num(hi))}</maximum>"
                        f"<decimals>{_t(str(dec))}</decimals><itemcount>{len(col)}</itemcount>"
                        f"<dataset_items>{items}</dataset_items><number_of_items>{len(col)}</number_of_items>"
                        "</dataset_definition>")
        return (head + "<synchronize>0</synchronize><single>0</single><answernumbering>abc</answernumbering>"
                "<shuffleanswers>0</shuffleanswers>" + fb
                + f'<answer fraction="100">{_t(r.formula)}<tolerance>{_num(r.tolerance)}</tolerance>'
                  "<tolerancetype>1</tolerancetype><correctanswerformat>2</correctanswerformat>"
                  f"<correctanswerlength>{r.sigfigs}</correctanswerlength>"
                  '<feedback format="html"><text></text></feedback></answer>'
                + units + "<dataset_definitions>" + "".join(defs) + "</dataset_definitions></question>")
    if r.kind == "essay":
        return (head + "<responseformat>editor</responseformat><responserequired>1</responserequired>"
                "<responsefieldlines>15</responsefieldlines><minwordlimit></minwordlimit><maxwordlimit></maxwordlimit>"
                "<attachments>0</attachments><attachmentsrequired>0</attachmentsrequired><maxbytes>0</maxbytes>"
                "<filetypeslist></filetypeslist>"
                '<graderinfo format="html"><text></text></graderinfo>'
                '<responsetemplate format="html"><text></text></responsetemplate></question>')
    raise ExportError(f"type inconnu {r.kind}")


def category_xml(path: str, info: str = "") -> str:
    return (f'<question type="category"><category>{_t(path)}</category>'
            f'<info format="html">{_cdata(info)}</info><idnumber></idnumber></question>')


def document(chunks: list[str]) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n<quiz>\n' + "\n".join(chunks) + "\n</quiz>\n"
