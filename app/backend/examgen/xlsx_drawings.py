"""What sits on top of the cells of an Excel sheet: charts, text boxes (and shapes with text), pictures.

openpyxl reads the cells but drops the drawings of a workbook it loads. The grading viewer needs them where the
student put them, so they are read here straight from the .xlsx (a zip of XML parts):
sheet → its drawing part → each anchor (the cell where it starts and the one where it ends) → a chart part, a shape's
text, or a picture.
"""
from __future__ import annotations

import base64
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from .visuals import CHART_TYPES, TRENDS, _A, _C, _cache, _rich

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
MAX_PART = 20 * 1024 * 1024
MAX_IMAGE = 3 * 1024 * 1024
MAX_POINTS = 2000
IMG_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".bmp": "image/bmp",
             ".webp": "image/webp", ".svg": "image/svg+xml"}
_REF_RE = re.compile(r"^(?:'?(?P<sheet>.+?)'?!)?\$?(?P<c1>[A-Z]{1,3})\$?(?P<r1>\d+)(?::\$?(?P<c2>[A-Z]{1,3})\$?(?P<r2>\d+))?$")


def _read(z: zipfile.ZipFile, name: str) -> bytes | None:
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    return z.read(name) if info.file_size <= MAX_PART else None


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element | None:
    b = _read(z, name)
    if b is None:
        return None
    try:
        return ET.fromstring(b)
    except ET.ParseError:
        return None


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, str]:
    """rId → the target part's full name, for a part such as xl/worksheets/sheet1.xml."""
    d, f = posixpath.split(part)
    root = _xml(z, posixpath.join(d, "_rels", f + ".rels"))
    out: dict[str, str] = {}
    for r in root.iter(_REL + "Relationship") if root is not None else []:
        t = r.get("Target") or ""
        if r.get("TargetMode") == "External" or not t:
            continue
        out[r.get("Id") or ""] = posixpath.normpath(t.lstrip("/") if t.startswith("/") else posixpath.join(d, t))
    return out


def _col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _ref_values(ref: str, grids: dict[str, list[list[str]]], here: str) -> list[str]:
    """The values of a range like « Mesures!$B$2:$B$6 », read from the sheets' cells (charts saved without cache)."""
    m = _REF_RE.match((ref or "").strip())
    if not m:
        return []
    rows = grids.get(m.group("sheet") or here) or []
    c1, r1 = _col_index(m.group("c1")), int(m.group("r1"))
    c2, r2 = (_col_index(m.group("c2")), int(m.group("r2"))) if m.group("c2") else (c1, r1)
    out = []
    for r in range(r1, min(r2, r1 + MAX_POINTS) + 1):
        for c in range(c1, min(c2, c1 + MAX_POINTS) + 1):
            row = rows[r - 1] if r - 1 < len(rows) else []
            out.append(row[c - 1] if c - 1 < len(row) else "")
    return out


def _series_values(el: ET.Element | None, grids: dict[str, list[list[str]]], here: str) -> list[str]:
    if el is None:
        return []
    vals = _cache(el)
    if vals:
        return vals[:MAX_POINTS]
    f = el.find(f".//{_C}f")
    return _ref_values(f.text or "", grids, here) if f is not None else []


def _float(v: str) -> float | None:
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        return None
    return x if x == x and abs(x) != float("inf") else None


def chart_data(root: ET.Element, grids: dict[str, list[list[str]]], here: str) -> dict[str, Any] | None:
    """A chart as data the viewer can draw: its type, title, axis titles and every series (x, y, trend line)."""
    plot = root.find(f"{_C}chart/{_C}plotArea")
    if plot is None:
        return None
    kinds = [c.tag.replace(_C, "") for c in plot if c.tag.endswith("Chart")]
    kind = kinds[0] if kinds else ""
    bar_dir = plot.find(f"{_C}barChart/{_C}barDir")
    # the chart lists its axes in order, horizontal (categories or x) first: more reliable than axPos
    ids = [x.get("val") for x in plot.find(_C + kind).findall(_C + "axId")] if kind else []
    by_id = {}
    for ax in plot:
        if ax.tag in (_C + "valAx", _C + "catAx", _C + "dateAx", _C + "serAx"):
            i = ax.find(_C + "axId")
            by_id[i.get("val") if i is not None else ""] = _rich(ax.find(_C + "title"))
    axes = {"x": by_id.get(ids[0], "") if ids else "", "y": by_id.get(ids[1], "") if len(ids) > 1 else ""}
    series = []
    for ser in plot.iter(_C + "ser"):
        xs = _series_values(ser.find(_C + "xVal"), grids, here) or _series_values(ser.find(_C + "cat"), grids, here)
        ys = _series_values(ser.find(_C + "yVal"), grids, here) or _series_values(ser.find(_C + "val"), grids, here)
        name = _rich(ser.find(_C + "tx"))
        if not name:
            f = ser.find(f"{_C}tx//{_C}f")
            name = next((v for v in _ref_values(f.text or "", grids, here) if v), "") if f is not None else ""
        trend = None
        tl = ser.find(_C + "trendline")
        if tl is not None:
            tt = tl.find(_C + "trendlineType")
            order = tl.find(_C + "order")
            flags = {t: (e := tl.find(_C + t)) is not None and e.get("val") in ("1", "true") for t in ("dispEq", "dispRSqr")}
            trend = {"type": (tt.get("val") if tt is not None else "") or "linear",
                     "label": TRENDS.get((tt.get("val") if tt is not None else "") or "linear", ""),
                     "order": int(order.get("val")) if order is not None and (order.get("val") or "").isdigit() else 2,
                     "show_eq": flags["dispEq"], "show_r2": flags["dispRSqr"]}
        color = ser.find(f"{_C}spPr//{_A}srgbClr")
        series.append({"name": name or f"Série {len(series) + 1}",
                       "x": [x if _float(x) is None else _float(x) for x in xs],
                       "y": [_float(y) for y in ys],
                       "trend": trend, "error_bars": ser.find(_C + "errBars") is not None,
                       "color": f"#{color.get('val')}" if color is not None and color.get("val") else ""})
    return {"type": kind, "type_label": CHART_TYPES.get(kind, kind), "horizontal": bar_dir is not None and bar_dir.get("val") == "bar",
            "title": _rich(root.find(f"{_C}chart/{_C}title")), "x_title": axes["x"], "y_title": axes["y"], "series": series}


def _anchor(a: ET.Element) -> dict[str, Any]:
    def cell(tag: str) -> dict[str, int] | None:
        el = a.find(_XDR + tag)
        if el is None:
            return None
        g = {k: el.find(_XDR + k) for k in ("col", "row", "colOff", "rowOff")}
        try:
            return {"col": int(g["col"].text or 0), "row": int(g["row"].text or 0),   # 0-based, like Excel's XML
                    "col_off": int(g["colOff"].text or 0) if g["colOff"] is not None else 0,
                    "row_off": int(g["rowOff"].text or 0) if g["rowOff"] is not None else 0}
        except (AttributeError, TypeError, ValueError):
            return None
    out: dict[str, Any] = {"from": cell("from") or {"col": 0, "row": 0, "col_off": 0, "row_off": 0}}
    to = cell("to")
    if to:
        out["to"] = to
    ext = a.find(_XDR + "ext")
    if ext is not None:   # oneCellAnchor: a size in EMU (914400 per inch, 9525 per pixel)
        try:
            out["size"] = {"w": round(int(ext.get("cx") or 0) / 9525), "h": round(int(ext.get("cy") or 0) / 9525)}
        except ValueError:
            pass
    return out


def sheet_drawings(path: Path, grids: dict[str, list[list[str]]]) -> dict[str, list[dict[str, Any]]]:
    """Sheet name → its drawings: {"kind": "chart"|"text"|"image", "from", "to"/"size", and chart/text/src}."""
    out: dict[str, list[dict[str, Any]]] = {}
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        return out
    with z:
        wb = _xml(z, "xl/workbook.xml")
        if wb is None:
            return out
        wrels = _rels(z, "xl/workbook.xml")
        for sh in wb.iter(_MAIN + "sheet"):
            name, part = sh.get("name") or "", wrels.get(sh.get(_R + "id") or "")
            ws = _xml(z, part) if part else None
            if ws is None:
                continue
            srels = _rels(z, part)
            items: list[dict[str, Any]] = []
            for d in ws.iter(_MAIN + "drawing"):
                dpart = srels.get(d.get(_R + "id") or "")
                droot = _xml(z, dpart) if dpart else None
                if droot is None:
                    continue
                drels = _rels(z, dpart)
                for a in list(droot):
                    if not a.tag.startswith(_XDR) or not a.tag.endswith("Anchor"):
                        continue
                    pos = _anchor(a)
                    for el in a.iter():
                        if el.tag == _C + "chart":
                            cpart = drels.get(el.get(_R + "id") or "")
                            croot = _xml(z, cpart) if cpart else None
                            data = chart_data(croot, grids, name) if croot is not None else None
                            if data:
                                items.append({"kind": "chart", **pos, "chart": data})
                            break
                        if el.tag == _XDR + "sp":
                            body = el.find(_XDR + "txBody")
                            paras = ["".join(t.text or "" for t in p.iter(_A + "t")) for p in body.iter(_A + "p")] if body is not None else []
                            text = "\n".join(paras).strip()
                            if text:
                                fill = el.find(f"{_XDR}spPr/{_A}solidFill/{_A}srgbClr")
                                items.append({"kind": "text", **pos, "text": text[:4000],
                                              "fill": f"#{fill.get('val')}" if fill is not None and fill.get("val") else ""})
                            break
                        if el.tag == _XDR + "pic":
                            blip = el.find(f".//{_A}blip")
                            ipart = drels.get(blip.get(_R + "embed") or "") if blip is not None else ""
                            mime = IMG_TYPES.get(Path(ipart).suffix.lower(), "")
                            b = _read(z, ipart) if ipart and mime else None
                            if b is not None and len(b) <= MAX_IMAGE:
                                items.append({"kind": "image", **pos, "src": f"data:{mime};base64,{base64.b64encode(b).decode()}"})
                            break
            if items:
                out[name] = items[:40]
    return out
