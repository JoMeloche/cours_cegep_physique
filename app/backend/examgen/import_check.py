"""What makes an AI's conversion usable on the first try: its YAML read even when slightly malformed, each question
checked like a teacher would (variables, equations, solutionnaire, values drawn in the ranges), and the list of what
to correct, in words the AI understands, so that the app can send a question back to the AI on its own.

Nothing here talks to an AI: doc_import builds the prompts, import_routes sends them.
"""
from __future__ import annotations

import math
import random
import re
from typing import Any

import yaml

from . import expr
from .model import VREF_RE

TEXT_KEYS = {"body", "enonce", "solution", "explanation"}
_ROOTS = ("questions", "lab", "labo", "echeancier", "plan_de_cours", "plan", "tikz")
_KEY_LINE = re.compile(r"^(\s*)(-\s+)?([A-Za-z_][\w]*)\s*:(\s|$)")
_BLOCK_START = re.compile(r"^(\s*)(-\s+)?([A-Za-z_][\w]*)\s*:\s*[|>][-+0-9]*\s*(#.*)?$")


# ------------------------------------------------------------------ reading a malformed answer
def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _quote_single(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


_DQ = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def _fix_double_quotes(line: str) -> str:
    """"…\\qty{…}…" is an invalid escape in YAML: the same text in single quotes, where a backslash is a backslash."""
    def repl(m: re.Match) -> str:
        inner = m.group(1)
        if "\\" not in inner:
            return m.group(0)
        if re.fullmatch(r'(?:[^\\]|\\[0abtnvfre "/\\N_LPxuU])*', inner) and not re.search(r"\\[a-zA-Z]{2,}", inner):
            return m.group(0)   # real YAML escapes (\n, \t…), not LaTeX
        return _quote_single(inner)
    return _DQ.sub(repl, line)


def repair_yaml(text: str) -> tuple[str, list[str]]:
    """The usual faults of an AI's YAML, corrected line by line: tabs as indentation, LaTeX in "double quotes",
    a text written on one line without `|`, the lines of a `|` block not indented under their key, and a
    ```fence``` left inside. Returns the text and what was corrected."""
    notes: list[str] = []
    lines = text.replace("\r\n", "\n").replace("﻿", "").split("\n")
    lines = [ln for ln in lines if not re.match(r"^\s*```", ln)]
    tabs = sum(1 for ln in lines if re.match(r"^ *\t", ln))
    lines = [re.sub(r"^[ \t]+", lambda m: m.group(0).replace("\t", "  "), ln) for ln in lines]
    out: list[str] = []
    i = 0
    quotes = blocks = dedented = 0
    while i < len(lines):
        ln = lines[i]
        m = _BLOCK_START.match(ln)
        if m:   # a `key: |` block: its lines must be indented further than the key
            out.append(ln)
            base = _indent(ln) + (len(m.group(2)) if m.group(2) else 0)
            i += 1
            content: list[str] = []
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() and _indent(nxt) <= base:
                    km = _KEY_LINE.match(nxt)   # « Trouvez : » is text; « variables: » or « - title: » is YAML
                    if km and (km.group(3) in _KNOWN_KEYS or km.group(2)):
                        break
                content.append(nxt)
                i += 1
            if content:
                pad = min((_indent(c) for c in content if c.strip()), default=base + 2)
                if pad <= base:
                    shift = base + 2 - pad
                    content = [(" " * shift + c) if c.strip() else c for c in content]
                    dedented += 1
            out.extend(content)
            continue
        km = _KEY_LINE.match(ln)
        if km:
            key = km.group(3)
            rest = ln[km.end():].strip() if km.group(4) else ""
            if key in TEXT_KEYS and rest and rest[0] not in "|>\"'" and ("\\" in rest or ": " in rest or rest.startswith("[")):
                lead = " " * (_indent(ln) + (len(km.group(2)) if km.group(2) else 0))
                out.append(ln[: km.end()].rstrip() + " |")
                out.append(lead + "  " + rest)
                blocks += 1
                i += 1
                continue
            if '"' in rest:
                fixed = _fix_double_quotes(ln)
                if fixed != ln:
                    quotes += 1
                    ln = fixed
        out.append(ln)
        i += 1
    if tabs:
        notes.append("tabulations remplacées par des espaces")
    if quotes:
        notes.append("LaTeX entre guillemets doubles mis entre apostrophes")
    if blocks:
        notes.append("texte sur une ligne mis en bloc « | »")
    if dedented:
        notes.append("lignes d'un bloc « | » réindentées")
    return "\n".join(out), notes


_KNOWN_KEYS = {
    "questions", "title", "topic", "subtopic", "type", "points", "time_min", "difficulty", "body", "enonce",
    "variables", "answers", "reponses", "constants", "constraints", "solution", "invente", "invented", "choices",
    "answer", "explanation", "figures", "name", "tikz", "lab", "echeancier", "plan_de_cours",
}


def _split_questions(text: str) -> tuple[str, list[str]] | None:
    """The `questions:` list cut into its items (the text of each), to read them one by one."""
    m = re.search(r"^questions\s*:\s*$", text, re.M)
    if not m:
        return None
    head, rest = text[: m.start()], text[m.end():]
    lines = rest.split("\n")
    first = next((ln for ln in lines if re.match(r"^\s*-\s", ln)), None)
    if first is None:
        return None
    ind = _indent(first)
    items: list[list[str]] = []
    tail: list[str] = []
    for ln in lines:
        if re.match(r"^ {%d}-\s" % ind, ln):
            items.append([ln])
        elif items and (not ln.strip() or _indent(ln) > ind):
            items[-1].append(ln)
        elif items and re.match(r"^\S", ln):   # another top-level key (tikz:): the end of the list
            tail.append(ln)
            tail.extend(lines[lines.index(ln) + 1:])
            break
        elif items:
            items[-1].append(ln)
    if not items:
        return None
    return head + "\n" + "\n".join(tail), ["\n".join(it) for it in items]


def _load(text: str) -> Any:
    return yaml.safe_load(text)


def load_yaml(text: str) -> tuple[Any, list[str]]:
    """The YAML of an answer, repaired if need be; when the whole cannot be read, each question is read on its own
    and one that still cannot is kept as {"_unreadable": its text, "_error": why}, so that one bad question does
    not lose the others. Raises yaml.YAMLError when nothing can be read."""
    tabs = re.search(r"^ *\t", text, re.M)   # a tab as indentation may even read, but not as meant
    try:
        if not tabs:
            return _load(text), []
        _load(text)
        error = None
    except yaml.YAMLError as first:
        error = first
    fixed, notes = repair_yaml(text)
    try:
        return _load(fixed), notes
    except yaml.YAMLError:
        pass
    if error is None:   # read once the tabs are spaces: it did read as it was, though
        try:
            return _load(text), []
        except yaml.YAMLError as exc:
            error = exc
    split = _split_questions(fixed)
    if not split:
        raise error
    rest, chunks = split
    questions: list[Any] = []
    bad = 0
    for chunk in chunks:
        try:
            item = _load(chunk)
            questions.append(item[0] if isinstance(item, list) and item else item)
        except yaml.YAMLError as exc:
            bad += 1
            questions.append({"_unreadable": chunk, "_error": str(exc).splitlines()[0]})
    data: dict[str, Any] = {}
    try:
        top = _load(rest) if rest.strip() else None
        if isinstance(top, dict):
            data.update(top)
    except yaml.YAMLError:
        pass
    data["questions"] = questions
    if bad == len(chunks):
        raise error
    notes.append(f"{len(chunks) - bad} question(s) lue(s) une à une" + (f", {bad} illisible(s)" if bad else ""))
    return data, notes


# ------------------------------------------------------------------ checking one question
def _names(equation: str) -> set[str]:
    out: set[str] = set()
    for side in str(equation).split("="):
        if not side.strip():
            continue
        try:
            out |= expr.names_in(side)
        except SyntaxError:
            raise ValueError(f"syntaxe Python invalide : {side.strip()}") from None
    return out


def item_issues(item: dict[str, Any], *, want_solution: bool = True) -> list[str]:
    """What is missing or wrong in a question as the AI wrote it, each in one line addressed to the AI."""
    issues: list[str] = []
    qtype = "conceptuel" if str(item.get("type") or "").lower().startswith("concept") or item.get("choices") else "developpement"
    body = str(item.get("body") or item.get("enonce") or "")
    sol = str(item.get("solution") or "")
    if not body.strip():
        issues.append("`body` (l'énoncé) est vide.")
    if "\\includegraphics" in body + sol:
        issues.append("Retire les \\includegraphics : écris seulement la marque [Image N] (et le tikzpicture qui la redessine).")
    if qtype == "conceptuel":
        choices = item.get("choices") or []
        if not isinstance(choices, list) or len(choices) < 2:
            issues.append("Choix multiple sans `choices` (au moins deux choix, dans une liste).")
        ans = str(item.get("answer") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]", ans):
            issues.append("`answer` doit être la lettre de la bonne réponse (A, B, C…).")
        elif isinstance(choices, list) and choices and ord(ans) - 64 > len(choices):
            issues.append(f"`answer: {ans}` ne correspond à aucun des {len(choices)} choix.")
        if not str(item.get("explanation") or "").strip():
            issues.append("`explanation` manquante : explique pourquoi c'est la bonne réponse.")
        return issues

    raw_vars = item.get("variables") if isinstance(item.get("variables"), dict) else {}
    consts = item.get("constants") if isinstance(item.get("constants"), dict) else {}
    used = {m[1] for m in VREF_RE.findall(body + "\n" + sol)}
    if not raw_vars:
        issues.append("Aucune variable : chaque donnée numérique de l'énoncé devient \\qty{\\v{nom}}{unité}, décrite "
                      "sous `variables` (value, min, max, step, unit).")
    for name in sorted(used - set(map(str, raw_vars))):
        issues.append(f"\\v{{{name}}} est utilisée mais n'est pas déclarée sous `variables`.")
    for name, spec in raw_vars.items():
        name = str(name)
        if name in expr.CONSTANTS or name in expr.FUNCTIONS:
            issues.append(f"La variable `{name}` porte le nom d'une constante ou d'une fonction : renomme-la.")
        if f"\\v{{{name}}}" not in body and f"\\vsi{{{name}}}" not in body:
            issues.append(f"La variable `{name}` n'apparaît pas dans l'énoncé : écris \\qty{{\\v{{{name}}}}}{{unité}} "
                          "à l'endroit de la valeur.")
        if isinstance(spec, dict):
            lo, hi, val = (_float(spec.get(k)) for k in ("min", "max", "value"))
            step = _float(spec.get("step"))
            if lo is not None and hi is not None and lo > hi:
                issues.append(f"Variable `{name}` : min ({lo:g}) est plus grand que max ({hi:g}).")
            elif lo is not None and hi is not None and val is not None and not lo <= val <= hi:
                issues.append(f"Variable `{name}` : la valeur du document ({val:g}) est hors de l'intervalle "
                              f"[{lo:g}, {hi:g}].")
            if step is not None and step <= 0:
                issues.append(f"Variable `{name}` : `step` doit être positif.")
            if "values" not in spec and (lo is None or hi is None):
                issues.append(f"Variable `{name}` : donne `min` et `max`.")

    answers = item.get("answers") or item.get("reponses")
    if isinstance(answers, list):
        answers = {chr(97 + i): a for i, a in enumerate(answers)}
    if not isinstance(answers, dict) or not answers:
        issues.append("Aucune réponse sous `answers` : une entrée par sous-question numérique (find, equation, unit, "
                      "label).")
    else:
        known = set(map(str, raw_vars)) | set(map(str, consts)) | set(expr.CONSTANTS)
        for key, a in answers.items():
            if isinstance(a, str):
                a = {"equation": a}
            if not isinstance(a, dict):
                issues.append(f"Réponse {key} illisible : écris {{find, equation, unit, label}}.")
                continue
            eq = str(a.get("equation") or a.get("expr") or "")
            find = str(a.get("find") or "").strip()
            if not eq.strip():
                issues.append(f"Réponse {key} : `equation` manquante.")
                continue
            try:
                names = _names(eq)
            except ValueError as exc:
                issues.append(f"Réponse {key} : {exc}.")
                continue
            if find and find in raw_vars:
                issues.append(f"Réponse {key} : `find: {find}` est le nom d'une variable ; choisis un autre symbole.")
            unknown = sorted(names - known - {find, str(key)})
            if unknown:
                issues.append(f"Réponse {key} : {', '.join(unknown)} inconnu(s) dans « {eq} » (ni variable, ni "
                              "constante, ni réponse précédente).")
            if find:
                known.add(find)
            known.add(str(key))
    if want_solution and not sol.strip():
        issues.append("`solution` est vide : rédige le solutionnaire complet (pour chaque sous-question : variables "
                      "connues et recherchées, équations pertinentes, isolation, résolution numérique avec "
                      "\\Res{formule}{unité}, réponse).")
    elif want_solution and isinstance(answers, dict) and answers and "\\Res" not in sol and "\\fpeval" not in sol:
        issues.append("La solution n'a aucun \\Res{formule}{unité} : les résultats écrits en nombres ne suivront "
                      "pas les valeurs tirées de chaque version.")
    return issues


def _float(v: Any) -> float | None:
    try:
        return float(str(v).replace(",", ".")) if v not in (None, "") else None
    except ValueError:
        return None


# ------------------------------------------------------------------ checking it with numbers
_FP_FUNCS = {
    "sind": lambda x: math.sin(math.radians(x)), "cosd": lambda x: math.cos(math.radians(x)),
    "tand": lambda x: math.tan(math.radians(x)), "asind": lambda x: math.degrees(math.asin(x)),
    "acosd": lambda x: math.degrees(math.acos(x)), "atand": lambda x: math.degrees(math.atan(x)),
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "sqrt": math.sqrt, "ln": math.log, "exp": math.exp, "abs": abs, "log": math.log10, "round": round,
    "min": min, "max": max, "pi": math.pi, "deg": math.degrees, "rad": math.radians,
}


def fp_value(src: str) -> float | None:
    """An \\fpeval (or \\Res) formula computed like LaTeX would, or None when it uses something not understood
    here. Raises ValueError when it has no real value (division by zero, root of a negative…)."""
    import ast
    s = src.replace("{", "(").replace("}", ")").replace("^", "**").strip()
    if not s or "\\" in s:
        return None
    try:
        tree = ast.parse(s, mode="eval")
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in _FP_FUNCS:
            return None
        if not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load, ast.Constant,
                                 ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd)):
            return None
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            return None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and isinstance(node.right, ast.Constant) \
                and abs(float(node.right.value)) > 100:
            return None
    try:
        v = eval(compile(tree, "<fp>", "eval"), {"__builtins__": {}}, dict(_FP_FUNCS))  # noqa: S307 - whitelisted
    except (ZeroDivisionError, ValueError, OverflowError) as exc:
        raise ValueError(str(exc)) from exc
    except TypeError:
        return None
    if isinstance(v, complex) or not math.isfinite(float(v)):
        raise ValueError("pas de valeur réelle")
    return float(v)


def _groups(text: str, macro: str) -> list[str]:
    """The first {argument} of each \\macro in text (nested braces counted)."""
    out = []
    for m in re.finditer(re.escape(macro) + r"\s*(?:\[[^\]]*\])?\s*\{", text):
        depth, k = 1, m.end()
        while k < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[k], 0)
            k += 1
        if depth == 0:
            out.append(text[m.end():k - 1])
    return out


def _same(a: float, b: float) -> bool:
    if a == b:
        return True
    for scale in (1, 1e-2, 1e2, 1e-3, 1e3, 1e-6, 1e6, 1e-9, 1e9):
        x = b * scale
        if abs(a - x) <= 0.02 * max(abs(a), abs(x)) or abs(a - x) < 1e-9:
            return True
    return False


def numeric_issues(q: Any, doc_values: dict[str, Any], *, draws: int = 24) -> tuple[list[str], list[str]]:
    """The question computed: its answers with values drawn in the ranges (a version where an answer has no real
    value, or no value set at all, would break an exam), and the \\Res of its solution with the document's values.
    Returns (issues for the AI, warnings for the teacher)."""
    from . import values as V
    from .latex import substitute
    from .solve import solve_parts
    issues: list[str] = []
    warnings: list[str] = []
    rng = random.Random(1)
    if q.parts and q.variables:
        bad: dict[str, tuple[dict[str, Any], str]] = {}
        for _ in range(draws):
            try:
                vals = V.draw(q, rng, max_tries=200)
            except V.DrawError:
                issues.append("Aucune combinaison de valeurs ne respecte les intervalles et les contraintes.")
                break
            try:
                res = solve_parts(q, vals, with_latex=False)
            except Exception as exc:  # noqa: BLE001 - any failure is a fault of the question
                key = str(exc).split(":")[0][:60]
                bad.setdefault(key, (vals, str(exc)))
                continue
            for r in res:
                if not math.isfinite(r.value):
                    bad.setdefault(r.key, (vals, "pas de valeur finie"))
        for vals, why in list(bad.values())[:2]:
            shown = ", ".join(f"{n} = {V.fmt_plain(v)}" for n, v in vals.items() if q.variables[n].numeric)
            issues.append(f"Avec {shown}, une réponse est impossible ({why[:160]}) : resserre les intervalles (ou "
                          "corrige l'équation) pour que chaque version tirée reste physiquement possible.")
    sol = q.solution_tex if q.solution_mode == "manual" else ""
    if sol and ("\\Res" in sol or "\\fpeval" in sol) and q.variables:
        vals = {}
        for n, v in q.variables.items():
            vals[n] = doc_values.get(n) if n in doc_values else (v.values[0] if v.values else
                                                                  ((v.min or 0) + (v.max or 0)) / 2)
        try:
            vals = {n: float(str(x).replace(",", ".")) if q.variables[n].numeric else x for n, x in vals.items()}
            text = substitute(sol, V.formatted(q, vals), V.formatted_si(q, vals))
        except (TypeError, ValueError, KeyError):
            text = ""
        found: list[float] = []
        for f in _groups(text, "\\Res") + _groups(text, "\\Val") + _groups(text, "\\fpeval"):
            try:
                v = fp_value(f)
            except ValueError as exc:
                issues.append(f"Dans la solution, \\Res{{{f.strip()[:80]}}} n'a pas de valeur avec les valeurs du "
                              f"document ({exc}) : vérifie la formule.")
                continue
            if v is not None:
                found.append(v)
        if found and q.parts:
            try:
                res = solve_parts(q, {n: x for n, x in vals.items()}, with_latex=False)
            except Exception:  # noqa: BLE001 - already reported above
                res = []
            written = [float(x.replace(",", ".")) for x in re.findall(r"(?<![\w.,])-?\d+(?:[.,]\d+)?(?![\w.,]\d)", text)]
            for r in res:   # a result written as a number (read on a graph, a constant) counts too
                if math.isfinite(r.value) and r.value != 0 and not any(_same(v, r.value) for v in found + written):
                    warnings.append(f"Réponse {r.key} : {r.value:.4g} {r.unit} (équation) ne se retrouve dans aucun "
                                    "\\Res de la solution : vérifiez la solution rédigée.")
    return issues, warnings
