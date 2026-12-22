"""siunitx numbers and units as text, printed as the PDF prints them (locale = FR, no digit grouping)."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .texhtml import _units_plain

TIGHT = {"°", "′", "″"}         # no space between the number and these
_LITERAL = {"\\micro": "µ", "\\ohm": "Ω", "\\degreeCelsius": "°C", "\\celsius": "°C", "\\degree": "°",
            "\\percent": "%", "\\angstrom": "Å", "\\%": "%", "\\mu": "µ", "\\Omega": "Ω", "\\cdot": "·", "~": " "}


def options(opts: str) -> dict[str, str]:
    """'round-mode=figures,print-implicit-plus' -> {'round-mode': 'figures', 'print-implicit-plus': 'true'}"""
    out = {k: v.strip().strip("{}") or "true"
           for k, v in re.findall(r"([\w-]+)\s*(?:=\s*(\{[^{}]*\}|[^,\]]+))?(?:,|$)", (opts or "").strip())}
    if out.get("scientific-notation") == "true":       # siunitx 2
        out["exponent-mode"] = "scientific"
    return out


def _round(d: Decimal, mode: str, prec: int) -> Decimal:
    if mode == "places":
        return d.quantize(Decimal(1).scaleb(-prec), ROUND_HALF_UP)
    if mode == "figures" and d:
        q = d.quantize(Decimal(1).scaleb(d.adjusted() - prec + 1), ROUND_HALF_UP)
        # 9.996 -> 10.0, not 10.00
        return q if q.adjusted() == d.adjusted() else q.quantize(Decimal(1).scaleb(q.adjusted() - prec + 1), ROUND_HALF_UP)
    return d


def number(src: str, opts: str = "") -> tuple[str, str | None]:
    """'2.5e-3' -> ('2,5', '−3'): the mantissa and the exponent of 10 (None without one)."""
    raw = src.strip().replace(" ", "").replace("−", "-").replace("{,}", ",")
    m = re.fullmatch(r"([-+]?)(\d*)(?:[.,](\d*))?(?:[eEdD]([-+]?\d+))?", raw)
    if m and m.group(4) and not (m.group(2) or m.group(3)):          # e29 : a power of ten alone
        return "−" if m.group(1) == "-" else "", str(int(m.group(4))).replace("-", "−")
    if not m or not (m.group(2) or m.group(3)):
        # what siunitx also takes: uncertainties, comparators, words
        s = raw.replace("+-", "\u00a0±\u00a0").replace("\\pm", "\u00a0±\u00a0")
        return re.sub(r"(?<=\d)\.(?=\d)", ",", s).replace("-", "−"), None
    sign, whole, frac, exp = m.groups()
    o = options(opts)
    try:
        d = Decimal(f"{sign}{whole or '0'}{'.' + frac if frac else ''}")
    except InvalidOperation:
        return raw, None
    e = int(exp) if exp else 0
    mode, emode = o.get("round-mode", "none"), o.get("exponent-mode", "input")
    prec = int(o.get("round-precision", 2)) if o.get("round-precision", "2").isdigit() else 2
    if d and emode in {"scientific", "threshold", "engineering"}:
        total = d.adjusted() + e
        low, high = -3, 3
        if t := re.fullmatch(r"(-?\d+):(-?\d+)", o.get("exponent-thresholds", "")):
            low, high = int(t.group(1)), int(t.group(2))
        if emode != "threshold" or not low < total < high:
            shift = total % 3 if emode == "engineering" else 0
            d, e = d.scaleb(-d.adjusted() + shift), total - shift
        else:
            d, e = d.scaleb(e), 0
    before = d.adjusted()
    d = _round(d, mode, prec)
    if emode == "scientific" and d and d.adjusted() > before:      # 9.996 rounded to 10.0
        d, e = _round(d.scaleb(-1), mode, prec), e + 1
    text = f"{d:f}"
    least = o.get("minimum-decimal-digits", "0")
    if least.isdigit() and len(text.partition(".")[2]) < int(least):
        text = f"{d:.{int(least)}f}"
    if o.get("drop-zero-decimal") == "true":
        text = re.sub(r"\.0+$", "", text)
    if o.get("print-implicit-plus") == "true" and d >= 0:
        text = "+" + text
    text = text.replace(".", ",").replace("-", "−")
    if e == 0:
        return text, None
    return text, str(e).replace("-", "−")


def unit(src: str) -> list[tuple[str, str]]:
    """[(symbol, exponent)]: 'm/s^2' -> [('m/s', '2')], '\\metre\\per\\second' -> [('m', ''), (' s', '−1')]."""
    s = src.strip()
    if not s:
        return []
    names = re.findall(r"\\([A-Za-z]+)", s)
    if names and not re.sub(r"\\[A-Za-z]+|[\s{}]|\^\{?-?\d+\}?", "", s) and "/" not in s:
        out = []
        for k, (sym, p) in enumerate(_units_plain(s)):
            out.append((("\u00a0" if k else "") + sym, "" if p == 1 else str(p).replace("-", "−")))
        return out
    for a, b in _LITERAL.items():
        s = re.sub(re.escape(a) + (r"(?![A-Za-z])\s*" if a[1:].isalpha() else ""), b, s)
    for name in re.findall(r"\\([A-Za-z]+)", s):                  # a macro in a literal unit: \kilo\gram/m
        s = re.sub(r"\\" + name + r"(?![A-Za-z])", "".join(x for x, _ in _units_plain("\\" + name)), s)
    s = re.sub(r"(?<=[^\s/(])\.(?=[^\s])", "\u00a0", s).replace("$", "")
    out: list[tuple[str, str]] = []
    pos = 0
    for m in re.finditer(r"\^(\{[^{}]*\}|-?\d+|.)|_(\{[^{}]*\}|.)", s):
        if m.group(1) is None:
            continue
        out.append((s[pos:m.start()].strip(" {}"), m.group(1).strip("{}").replace("-", "−")))
        pos = m.end()
    if rest := s[pos:].strip(" {}"):
        out.append((rest, ""))
    return out
