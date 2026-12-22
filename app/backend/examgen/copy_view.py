"""What the teacher sees of a student's copy while grading: an Excel or CSV file as a grid of cells, and where on
the copy each comment belongs (a page and a height on it, or a cell of a sheet).

An anchor is a small dict kept with a comment:
- {"page": 3, "y": 0.42, "x": 0.9}: the 3rd page image of the copy (1-based), y and x as fractions of the page
  (0 = top / left); y and x may be missing when only the page is known;
- {"file": "tremblay.xlsx", "sheet": "Données", "cell": "C12"}: a cell of a sheet of one of the copy's files.
The AI drafts one when it can (the page it cites, a quote found in the PDF's text, a cell); the teacher moves it.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from pathlib import Path
from typing import Any

SHEET_EXT = {".xlsx", ".xlsm", ".csv"}
MAX_ROWS = 500
MAX_COLS = 40
_CELL_RE = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d{1,7})$")


def col_letter(n: int) -> str:
    """1 → A, 27 → AA."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def clean_cell(ref: Any) -> str:
    """« c12 », « $C$12 », « Feuille1!C12 » → « C12 »; « » when it is not a cell."""
    s = str(ref or "").strip().split("!")[-1].split(":")[0]
    m = _CELL_RE.match(s)
    return f"{m.group(1).upper()}{int(m.group(2))}" if m and int(m.group(2)) > 0 else ""


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "VRAI" if v else "FAUX"
    if isinstance(v, float):
        return f"{v:.10g}"
    if hasattr(v, "isoformat"):
        return v.isoformat(sep=" ") if hasattr(v, "hour") else v.isoformat()
    return str(v)


def sheet_grid(path: Path, max_rows: int = MAX_ROWS, max_cols: int = MAX_COLS) -> dict[str, Any]:
    """{"sheets": [{"name", "rows": [[value]], "formulas": {"C3": "=A3*B3"}, "n_rows", "n_cols", "truncated"}]}.
    Values as Excel last computed them; formulas too, so the teacher sees how a column was obtained."""
    ext = path.suffix.lower()
    if ext == ".csv":
        text = path.read_text(encoding="utf-8-sig", errors="replace")[:2_000_000]
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        all_rows = list(csv.reader(io.StringIO(text), dialect))
        rows = [r[:max_cols] for r in all_rows[:max_rows]]
        n_cols = max((len(r) for r in all_rows), default=0)
        return {"sheets": [{"name": path.stem, "rows": rows, "formulas": {}, "n_rows": len(all_rows), "n_cols": n_cols,
                            "truncated": len(all_rows) > max_rows or n_cols > max_cols, "drawings": []}], "charts": []}
    import openpyxl  # type: ignore
    from . import visuals as VS
    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    try:
        wf = openpyxl.load_workbook(str(path), data_only=False, read_only=True) if path.stat().st_size < 8_000_000 else None
    except Exception:  # noqa: BLE001
        wf = None
    sheets = []
    try:
        for ws in wb.worksheets:
            rows: list[list[str]] = []
            for r in ws.iter_rows(max_row=max_rows, max_col=max_cols, values_only=True):
                rows.append([_fmt(c) for c in r])
            formulas: dict[str, str] = {}
            if wf is not None and ws.title in wf.sheetnames:
                for i, r in enumerate(wf[ws.title].iter_rows(max_row=max_rows, max_col=max_cols, values_only=True), start=1):
                    for j, c in enumerate(r, start=1):
                        if isinstance(c, str) and c.startswith("="):
                            formulas[f"{col_letter(j)}{i}"] = c
                            # never computed (a file saved by a script): the formula stands for the value
                            if i <= len(rows) and j <= len(rows[i - 1]) and not rows[i - 1][j - 1]:
                                rows[i - 1][j - 1] = c
            while rows and not any(rows[-1]):
                rows.pop()
            width = max((max((j + 1 for j, c in enumerate(r) if c), default=0) for r in rows), default=0)
            rows = [(r + [""] * width)[:width] for r in rows]
            n_rows = ws.max_row or len(rows)
            n_cols = ws.max_column or width
            sheets.append({"name": ws.title, "rows": rows, "formulas": formulas, "n_rows": n_rows, "n_cols": n_cols,
                           "truncated": (n_rows or 0) > max_rows or (n_cols or 0) > max_cols})
    finally:
        wb.close()
        if wf is not None:
            wf.close()
    # charts, text boxes and pictures over the cells: openpyxl drops them, so they are read from the file itself
    from .xlsx_drawings import sheet_drawings
    drawings = sheet_drawings(path, {sh["name"]: sh["rows"] for sh in sheets})
    for sh in sheets:
        sh["drawings"] = drawings.get(sh["name"], [])
    return {"sheets": sheets, "charts": VS.xlsx_charts(path)}


# ------------------------------------------------------------------ where a quote sits on a PDF page
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", s)


def pdf_lines(path: Path, max_pages: int = 30) -> list[list[tuple[float, float, str]]]:
    """For each page, its text runs as (y, x, text), y and x as fractions of the page (0 = top, left)."""
    from pypdf import PdfReader
    out: list[list[tuple[float, float, str]]] = []
    try:
        reader = PdfReader(str(path))
        for page in reader.pages[:max_pages]:
            box = page.mediabox
            w, h = float(box.width) or 1.0, float(box.height) or 1.0
            left, bottom = float(box.left), float(box.bottom)
            runs: list[tuple[float, float, str]] = []

            def visit(text, cm, tm, _font, _size, runs=runs):
                if not text or not text.strip():
                    return
                x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
                y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
                runs.append((min(1.0, max(0.0, 1 - (y - bottom) / h)), min(1.0, max(0.0, (x - left) / w)), text))
            try:
                page.extract_text(visitor_text=visit)
            except Exception:  # noqa: BLE001
                pass
            out.append(runs)
    except Exception:  # noqa: BLE001
        return []
    return out


def locate_quote(pages: list[list[tuple[float, float, str]]], quote: str, page_hint: int | None = None) -> tuple[int, float] | None:
    """(page index 0-based, y) of the first run where the quote starts, the hinted page first; None if not found."""
    q = _norm(quote)
    if len(q) < 6:
        return None
    probes = [q[:40], q[:20], q[-20:]] if len(q) > 20 else [q]
    order = list(range(len(pages)))
    if page_hint is not None and 0 <= page_hint < len(pages):
        order.remove(page_hint)
        order.insert(0, page_hint)
    for probe in probes:
        for i in order:
            text, starts = "", []
            for run in pages[i]:
                starts.append(len(text))
                text += _norm(run[2])
            k = text.find(probe)
            if k < 0:
                continue
            j = max(n for n, s in enumerate(starts) if s <= k)
            return i, round(pages[i][j][0], 3)
    return None


def clean_anchor(a: Any, n_pages: int, sheets: dict[str, list[str]]) -> dict[str, Any] | None:
    """The anchor as stored, or None when it points nowhere on this copy. sheets: file → its sheet names."""
    if not isinstance(a, dict):
        return None
    out: dict[str, Any] = {}
    if a.get("file") or a.get("sheet") or a.get("cell"):
        cell = clean_cell(a.get("cell"))
        f = str(a.get("file") or "")
        if f not in sheets:
            f = next(iter(sheets), "")
        if not f or not cell:
            return None
        names = sheets[f]
        want = str(a.get("sheet") or "")
        sheet = next((s for s in names if s == want), None) or next((s for s in names if s.lower() == want.lower()), None)
        return {"file": f, "sheet": sheet or (names[0] if names else ""), "cell": cell}
    try:
        page = int(a.get("page"))
    except (TypeError, ValueError):
        return None
    if not 1 <= page <= n_pages:
        return None
    out["page"] = page
    for k in ("x", "y"):
        try:
            v = float(a[k])
        except (KeyError, TypeError, ValueError):
            continue
        if v == v:   # not NaN
            out[k] = round(min(1.0, max(0.0, v)), 4)
    return out


def sheet_names(path: Path) -> list[str]:
    if path.suffix.lower() == ".csv":
        return [path.stem]
    try:
        import openpyxl  # type: ignore
        wb = openpyxl.load_workbook(str(path), read_only=True)
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()
    except Exception:  # noqa: BLE001
        return []
