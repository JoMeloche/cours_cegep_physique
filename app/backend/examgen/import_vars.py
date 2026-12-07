"""Variables of an imported question: the document's numeric data become the bank's randomized variables.

Two sources, one result (the `variables:` of the question YAML, with min/max/step):
  * the AI (local or any other) is asked to write them, with the document's value of each (`value:`) and the
    answers as formulas (`answers:`);
  * without them, `detect` finds the data itself, no AI needed: each value written with a unit
    (\\qty{2,5}{m}, \\SI{440}{Hz}, « 2,5 m » in the text) becomes \\v{name} with a range around the document's value.
The teacher reviews them in the import preview: a range can be changed, and a value kept as written (`apply_edits`).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from . import expr
from .model import VAR_NAME_RE, VREF_RE, Question

# unit as written -> (base name, SI factor, label). The names avoid the constants of the formulas (g, c, h, e…).
UNITS: dict[str, tuple[str, float, str]] = {
    "m": ("d", 1, "Distance"), "cm": ("d", 0.01, "Distance"), "mm": ("d", 0.001, "Distance"),
    "km": ("d", 1000, "Distance"), "nm": ("lam", 1e-9, "Longueur d'onde"),
    "s": ("t", 1, "Durée"), "ms": ("t", 0.001, "Durée"), "min": ("t", 60, "Durée"), "h": ("t", 3600, "Durée"),
    "m/s": ("v", 1, "Vitesse"), "km/h": ("v", 1 / 3.6, "Vitesse"), "cm/s": ("v", 0.01, "Vitesse"),
    "m/s^2": ("a", 1, "Accélération"), "m/s²": ("a", 1, "Accélération"), "m/s2": ("a", 1, "Accélération"),
    "kg": ("m", 1, "Masse"), "g": ("m", 0.001, "Masse"),
    "N": ("F", 1, "Force"), "kN": ("F", 1000, "Force"), "N/m": ("k", 1, "Constante de rappel"),
    "J": ("E", 1, "Énergie"), "kJ": ("E", 1000, "Énergie"), "eV": ("E", 1, "Énergie"),
    "W": ("P", 1, "Puissance"), "mW": ("P", 0.001, "Puissance"), "kW": ("P", 1000, "Puissance"),
    "Hz": ("f", 1, "Fréquence"), "kHz": ("f", 1000, "Fréquence"),
    "K": ("T", 1, "Température"), "°C": ("T", 1, "Température"), "\\degreeCelsius": ("T", 1, "Température"),
    "dB": ("beta", 1, "Niveau sonore"), "W/m^2": ("I", 1, "Intensité"), "W/m²": ("I", 1, "Intensité"),
    "W/m2": ("I", 1, "Intensité"),
    "kg/m": ("mu", 1, "Masse linéique"), "g/m": ("mu", 0.001, "Masse linéique"), "g/cm": ("mu", 0.1, "Masse linéique"),
    "rad/s": ("omega", 1, "Fréquence angulaire"), "rad": ("theta", 1, "Angle"), "°": ("theta", 1, "Angle"),
    "\\degree": ("theta", 1, "Angle"),
    "Pa": ("p", 1, "Pression"), "kPa": ("p", 1000, "Pression"),
    "V": ("U", 1, "Tension"), "A": ("courant", 1, "Courant"), "\\ohm": ("R", 1, "Résistance"), "Ω": ("R", 1, "Résistance"),
    "L": ("vol", 0.001, "Volume"), "m^3": ("vol", 1, "Volume"), "m³": ("vol", 1, "Volume"),
    "kg/m^3": ("rho", 1, "Masse volumique"), "kg/m³": ("rho", 1, "Masse volumique"),
}
# siunitx spellings of the same units
_MACROS = {r"\meter": "m", r"\centi\meter": "cm", r"\milli\meter": "mm", r"\kilo\meter": "km", r"\second": "s",
           r"\hertz": "Hz", r"\kilo\hertz": "kHz", r"\kilogram": "kg", r"\gram": "g", r"\newton": "N",
           r"\joule": "J", r"\watt": "W", r"\kelvin": "K", r"\decibel": "dB", r"\meter\per\second": "m/s",
           r"\pascal": "Pa", r"\volt": "V"}
# values that are constants, not data: kept as written
CONSTANTS = {("9.8", "m/s^2"), ("9.81", "m/s^2"), ("9.8", "m/s²"), ("9.81", "m/s²"), ("343", "m/s"), ("340", "m/s"),
             ("344", "m/s"), ("1e-12", "W/m^2"), ("1e-12", "W/m²")}
RESERVED = set(expr.CONSTANTS) | set(expr.FUNCTIONS)

_NUM = r"[-−]?\d+(?:[.,]\d+)?"
_QTY = re.compile(r"\\(?:qty|SI)\s*(\[[^\]]*\])?\s*\{\s*(" + _NUM.replace("[.,]", "(?:[.,]|\\{,\\})") + r")\s*\}\s*\{([^{}]*)\}")
_MATH = re.compile(r"\$\$.*?\$\$|\$[^$]*\$|\\\[.*?\\\]|\\\(.*?\\\)|\\begin\{(equation|align)\*?\}.*?\\end\{\1\*?\}", re.S)
_PLAIN_UNITS = sorted((u for u in UNITS if not u.startswith("\\")), key=len, reverse=True)
_PLAIN = re.compile(r"(?<![\w.,{\\])(" + _NUM + r")(?:\s|~|\\,|\\ )+(" + "|".join(re.escape(u) for u in _PLAIN_UNITS)
                    + r")(?![\w/^²³])")


@dataclass
class Found:
    """A value of the document that became a variable."""
    name: str
    text: str       # the number as written (« 2,5 »), put back when the teacher keeps it
    value: float
    unit: str
    spec: dict[str, Any]


def _unit_key(unit: str) -> str:
    u = unit.strip()
    u = _MACROS.get(u.replace(" ", ""), u)
    u = u.replace(r"\per", "/").replace(r"\squared", "^2").replace(" ", "").replace("{", "").replace("}", "")
    u = u.replace("\\cdot", "·")
    return u


def _norm(text: str) -> str:
    return text.replace("{,}", ".").replace(",", ".").replace("−", "-")


def _decimals(text: str) -> int:
    t = _norm(text)
    return len(t.split(".")[1]) if "." in t else 0


def _q(x: float, step: float) -> float:
    return float(Decimal(str(round(x / step) * step)).quantize(Decimal(str(step)))) if step < 1 else round(x / step) * step


def range_for(value: float, text: str, unit: str = "") -> dict[str, Any]:
    """A sensible range around a value of the document: about half to one and a half times it, on a step that keeps
    the number of decimals written, with at least a handful of values to draw from."""
    dec = _decimals(text)
    if dec:
        step = 10.0 ** -dec
    else:
        digits = text.lstrip("-−").rstrip("0")
        tz = len(text.lstrip("-−")) - len(digits)
        step = 10.0 ** max(0, min(tz, len(text.lstrip("-−")) - 2))
    lo, hi = value * 0.5, value * 1.5
    while (hi - lo) / step < 8 and step > 1e-6:
        step /= 10
        dec += 1 if step < 1 else 0
    if dec == 0 and step >= 1:
        step = float(int(step))
    lo, hi = max(step, _q(lo, step)), _q(hi, step)
    if unit in {"°", r"\degree"} and value < 90:
        hi = min(hi, 89 if dec == 0 else 89.9)
    if dec == 0 and step >= 1:
        return {"type": "integer", "min": int(lo), "max": int(hi), "step": int(step)}
    return {"type": "decimal", "min": lo, "max": hi, "step": step, "decimals": dec}


def _number(text: str) -> float:
    return float(_norm(text))


def _name(base: str, taken: set[str]) -> str:
    base = base if base not in RESERVED else base + "0"
    if base not in taken:
        return base
    n = 2
    while f"{base}{n}" in taken:
        n += 1
    return f"{base}{n}"


def detect(body: str, solution: str = "", taken: set[str] | None = None) -> tuple[str, str, list[Found]]:
    """Turn each value written with a known unit into a variable. The same value and unit, written twice, is one
    variable; it is replaced in the solution too where it is written the same way."""
    taken = set(taken or ()) | {m[1] for m in VREF_RE.findall(body + solution)}
    found: dict[tuple[str, str], Found] = {}

    def var(text: str, unit: str) -> Found | None:
        key = _unit_key(unit)
        if key not in UNITS or (_norm(text), key) in CONSTANTS:
            return None
        value = _number(text)
        if value <= 0:
            return None
        k = (_norm(text), key)
        if k not in found:
            base, si, label = UNITS[key]
            name = _name(base, taken)
            taken.add(name)
            spec = {**range_for(value, _norm(text), key), "unit": unit.strip(), "label": label}
            if si != 1:
                spec["si"] = si
            found[k] = Found(name, text, value, unit.strip(), spec)
        return found[k]

    def qty(m: re.Match) -> str:
        f = var(m.group(2), m.group(3))
        if f is None:
            return m.group(0)
        return rf"\qty{m.group(1) or ''}{{\v{{{f.name}}}}}{{{m.group(3)}}}"

    def plain(seg: str) -> str:
        def one(m: re.Match) -> str:
            f = var(m.group(1), m.group(2))
            return m.group(0) if f is None else rf"\qty{{\v{{{f.name}}}}}{{{m.group(2)}}}"
        return _PLAIN.sub(one, seg)

    def outside_math(text: str, fn) -> str:
        out, last = [], 0
        for m in _MATH.finditer(text):
            out.append(fn(text[last:m.start()]))
            out.append(m.group(0))
            last = m.end()
        out.append(fn(text[last:]))
        return "".join(out)

    body = _QTY.sub(qty, body)
    body = outside_math(body, plain)
    if found and solution:
        def same(m: re.Match) -> str:
            f = found.get((_norm(m.group(2)), _unit_key(m.group(3))))
            return rf"\qty{m.group(1) or ''}{{\v{{{f.name}}}}}{{{m.group(3)}}}" if f else m.group(0)
        solution = _QTY.sub(same, solution)
    return body, solution, list(found.values())


def _fmt(x: float) -> str:
    return format(Decimal(repr(float(x))).normalize(), "f") if math.isfinite(x) else str(x)


def apply_edits(meta: dict[str, Any], body: str, solution: str, values: dict[str, str],
                edits: dict[str, Any] | None) -> tuple[str, str]:
    """The teacher's changes in the preview: a new range for a variable, or None to keep the document's value as
    written (put back in the text, in the formulas of the answers, and the constraints on it dropped)."""
    if not edits:
        return body, solution
    variables = meta.get("variables") or {}
    for name, change in edits.items():
        if name not in variables:
            continue
        if change is None:
            if name not in values:
                continue
            spec = variables.pop(name)
            text = values.pop(name)
            si = float(spec.get("si", 1) or 1) if isinstance(spec, dict) else 1.0
            ref = re.compile(r"\\v(si)?\{" + re.escape(name) + r"\}")
            def put(m: re.Match, text: str = text, si: float = si) -> str:
                return _fmt(_number(text) * si) if m.group(1) else _norm(text)
            body, solution = ref.sub(put, body), ref.sub(put, solution)
            word = re.compile(r"(?<![\w.])" + re.escape(name) + r"(?![\w(])")
            sol = meta.get("solution") or {}
            for p in (sol.get("parts") or {}).values() if isinstance(sol.get("parts"), dict) else []:
                for k in ("expr", "equation"):
                    if isinstance(p, dict) and p.get(k):
                        p[k] = word.sub("(" + _fmt(_number(text) * si) + ")", str(p[k]))
            if meta.get("constraints"):
                meta["constraints"] = [c for c in meta["constraints"] if not word.search(str(c))]
        elif isinstance(change, dict):
            spec = dict(variables[name]) if isinstance(variables[name], dict) else {}
            for k in ("type", "min", "max", "step", "decimals", "unit", "label", "si"):
                if k in change and change[k] not in (None, ""):
                    spec[k] = change[k]
            if spec.get("type") == "integer":
                for k in ("min", "max", "step"):
                    if k in spec:
                        spec[k] = int(round(float(spec[k])))
                spec.pop("decimals", None)
            variables[name] = spec
    if variables:
        meta["variables"] = variables
    else:
        meta.pop("variables", None)
    return body, solution


def answers(q: Question, values: dict[str, str]) -> tuple[list[dict[str, Any]], str]:
    """The answers computed from the formulas with the document's values (to compare with the document), or why not."""
    if not q.parts:
        return [], ""
    from .solve import solve_parts
    vals: dict[str, Any] = {}
    for n, v in q.variables.items():
        if not v.numeric:
            continue
        if n in values:
            vals[n] = _number(values[n])
        elif v.min is not None and v.max is not None:
            vals[n] = (v.min + v.max) / 2
        elif v.values:
            vals[n] = v.values[0]
    try:
        res = solve_parts(q, vals, with_latex=q.solution_mode == "auto")   # the solutionnaire is written too
    except Exception as exc:  # noqa: BLE001 - a wrong formula is shown, not raised
        return [], f"Solutionnaire impossible à rédiger : {exc}"
    labels = {p.key: p.label for p in q.parts}
    return [{"key": r.key, "label": labels.get(r.key, ""), "value": float(f"{r.value:.4g}"), "unit": r.unit}
            for r in res if math.isfinite(r.value)], ""


def valid_name(name: str) -> bool:
    return bool(VAR_NAME_RE.match(name))
