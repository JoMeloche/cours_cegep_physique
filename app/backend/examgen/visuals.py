"""What text extraction misses in a document: graphs and diagrams drawn as vectors in a PDF, and Office charts.

- A PDF made by LaTeX/TikZ, Word or Excel draws its graphs with lines and curves, not as an embedded picture:
  `pdf_vector_figures` finds them (curves or slanted lines grouped together, with their labels) and renders each
  one as a PNG, so the import keeps them as figures and the AI can look at them.
- A chart in Word or Excel is XML with its data cached inside: `chart_text` writes it out (type, title, axes,
  series and their values, trend line) so the AI reads the numbers the student or the teacher plotted.
"""
from __future__ import annotations

import ctypes
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MIN_FIGURE_PT = 40          # a figure is at least this wide and tall (points): smaller groups are bullets and symbols
GAP_PT = 14                 # paths closer than this belong to the same figure
LABEL_PT = 22               # text this close to a figure is one of its labels (axes, legend)
MAX_PATHS = 6000            # per page: a huge drawing (a map, a scan traced in vectors) is rendered whole
RENDER_SCALE = 2.0          # 144 dpi
MARGIN_PT = 6


@dataclass
class _Box:
    x0: float
    y0: float
    x1: float
    y1: float
    curvy: bool = False
    n: int = 1

    def near(self, o: "_Box", gap: float) -> bool:
        return not (o.x0 > self.x1 + gap or o.x1 < self.x0 - gap or o.y0 > self.y1 + gap or o.y1 < self.y0 - gap)

    def merge(self, o: "_Box") -> None:
        self.x0, self.y0 = min(self.x0, o.x0), min(self.y0, o.y0)
        self.x1, self.y1 = max(self.x1, o.x1), max(self.y1, o.y1)
        self.curvy = self.curvy or o.curvy
        self.n += o.n

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0


def _is_curvy(raw: Any, R: Any) -> bool:
    """True when a path has a curve or a slanted line: what a graph, a diagram or a drawing is made of. Table
    borders, frames, rules and fraction bars are only horizontal and vertical lines."""
    n = R.FPDFPath_CountSegments(raw)
    px = py = None
    x, y = ctypes.c_float(), ctypes.c_float()
    for i in range(min(n, 400)):
        seg = R.FPDFPath_GetPathSegment(raw, i)
        kind = R.FPDFPathSegment_GetType(seg)
        R.FPDFPathSegment_GetPoint(seg, x, y)
        if kind == R.FPDF_SEGMENT_BEZIERTO:
            return True
        if kind == R.FPDF_SEGMENT_LINETO and px is not None and abs(x.value - px) > 0.5 and abs(y.value - py) > 0.5:
            return True
        px, py = x.value, y.value
    return False


def _cluster(boxes: list[_Box], gap: float) -> list[_Box]:
    out: list[_Box] = []
    for b in sorted(boxes, key=lambda b: (-b.y1, b.x0)):
        b = _Box(b.x0, b.y0, b.x1, b.y1, b.curvy, b.n)
        merged = True
        while merged:
            merged = False
            for o in out:
                if o.near(b, gap):
                    out.remove(o)
                    b.merge(o)
                    merged = True
                    break
        out.append(b)
    return out


def page_figure_boxes(page: Any) -> list[tuple[float, float, float, float]]:
    """(left, bottom, right, top) in PDF points of each figure drawn in vectors on a pypdfium2 page."""
    import pypdfium2.raw as R
    pw, ph = page.get_size()
    paths: list[_Box] = []
    for i, obj in enumerate(page.get_objects(filter=[R.FPDF_PAGEOBJ_PATH], max_depth=6)):
        if i >= MAX_PATHS:
            break
        try:
            x0, y0, x1, y1 = obj.get_bounds()
        except Exception:  # noqa: BLE001 - an odd object: ignored
            continue
        if (x1 - x0) > 0.9 * pw and (y1 - y0) > 0.9 * ph:   # a frame around the page
            continue
        paths.append(_Box(x0, y0, x1, y1, _is_curvy(obj.raw, R)))
    figs = [b for b in _cluster(paths, GAP_PT) if b.curvy and b.w >= MIN_FIGURE_PT and b.h >= MIN_FIGURE_PT]
    if not figs:
        return []
    texts = []
    for obj in page.get_objects(filter=[R.FPDF_PAGEOBJ_TEXT], max_depth=6):
        try:
            texts.append(obj.get_bounds())
        except Exception:  # noqa: BLE001
            continue
    out = []
    for f in figs:
        g = _Box(f.x0, f.y0, f.x1, f.y1)
        for (x0, y0, x1, y1) in texts:   # the labels of the axes, the legend, the names on a diagram
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if (f.x0 - LABEL_PT <= cx <= f.x1 + LABEL_PT and f.y0 - LABEL_PT <= cy <= f.y1 + LABEL_PT
                    and (x1 - x0) < max(f.w, 120) * 1.2):
                g.merge(_Box(x0, y0, x1, y1))
        out.append((max(0, g.x0 - MARGIN_PT), max(0, g.y0 - MARGIN_PT), min(pw, g.x1 + MARGIN_PT), min(ph, g.y1 + MARGIN_PT)))
    return out


def render_box(page: Any, box: tuple[float, float, float, float], scale: float = RENDER_SCALE) -> bytes:
    """A region of a pypdfium2 page as PNG bytes."""
    pw, ph = page.get_size()
    x0, y0, x1, y1 = box
    img = page.render(scale=scale, crop=(x0, y0, pw - x1, ph - y1)).to_pil()
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _line_above(page: Any, box: tuple[float, float, float, float]) -> str:
    """The last line of text above a figure on the page: where the figure goes in the page's text."""
    pw, ph = page.get_size()
    try:
        tp = page.get_textpage()
        above = tp.get_text_bounded(left=0, bottom=box[3], right=pw, top=ph)
        tp.close()
    except Exception:  # noqa: BLE001
        return ""
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", above or "") if ln.strip()]
    return lines[-1] if lines else ""


def pdf_vector_figures(data: bytes, max_pages: int = 80, max_figures: int = 40) -> dict[int, list[bytes]]:
    """{page index: [PNG of each figure drawn in vectors]} of a PDF; {} when pypdfium2 is missing or the PDF odd."""
    return {i: [png for png, _ in figs] for i, figs in pdf_vector_figures_placed(data, max_pages, max_figures).items()}


def pdf_vector_figures_placed(data: bytes, max_pages: int = 80, max_figures: int = 40) -> dict[int, list[tuple[bytes, str]]]:
    """{page index: [(PNG, the line of text just above the figure)]}: the figure is marked after that line."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return {}
    out: dict[int, list[tuple[bytes, str]]] = {}
    count = 0
    try:
        doc = pdfium.PdfDocument(data)
    except Exception:  # noqa: BLE001
        return {}
    try:
        for i in range(min(len(doc), max_pages)):
            page = doc[i]
            for box in page_figure_boxes(page):
                if count >= max_figures:
                    return out
                try:
                    out.setdefault(i, []).append((render_box(page, box), _line_above(page, box)))
                    count += 1
                except Exception:  # noqa: BLE001 - one figure that does not render: the others stay
                    continue
    except Exception:  # noqa: BLE001 - the text of the document is still imported
        return out
    finally:
        doc.close()
    return out


def pdf_visual_pages(path: Path | bytes, max_pages: int = 30, min_image_px: int = 48) -> set[int]:
    """Indexes of the pages that show something besides text: a picture, or a graph or diagram drawn in vectors."""
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as R
    except ImportError:
        return set()
    out: set[int] = set()
    try:
        doc = pdfium.PdfDocument(str(path) if isinstance(path, Path) else path)
    except Exception:  # noqa: BLE001
        return out
    try:
        for i in range(min(len(doc), max_pages)):
            page = doc[i]
            for obj in page.get_objects(filter=[R.FPDF_PAGEOBJ_IMAGE], max_depth=6):
                try:
                    x0, y0, x1, y1 = obj.get_bounds()
                except Exception:  # noqa: BLE001
                    continue
                if min(x1 - x0, y1 - y0) >= min_image_px * 0.5:   # points, not pixels: a logo stays out
                    out.add(i)
                    break
            if i not in out and page_figure_boxes(page):
                out.add(i)
    except Exception:  # noqa: BLE001
        pass
    finally:
        doc.close()
    return out


# ------------------------------------------------------------------ Office charts (Word, Excel)
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
CHART_TYPES = {"scatterChart": "nuage de points", "lineChart": "courbe", "line3DChart": "courbe", "barChart": "barres",
               "bar3DChart": "barres", "pieChart": "secteurs", "pie3DChart": "secteurs", "doughnutChart": "anneau",
               "areaChart": "aires", "area3DChart": "aires", "radarChart": "radar", "bubbleChart": "bulles",
               "stockChart": "boursier", "surfaceChart": "surface", "surface3DChart": "surface"}
TRENDS = {"linear": "linéaire", "exp": "exponentielle", "log": "logarithmique", "poly": "polynomiale",
          "power": "puissance", "movingAvg": "moyenne mobile"}
MAX_POINTS = 40


def _rich(el: ET.Element | None) -> str:
    if el is None:
        return ""
    t = "".join(x.text or "" for x in el.iter(_A + "t"))
    if not t:
        t = " ".join(x.text or "" for x in el.iter(_C + "v"))
    return re.sub(r"\s+", " ", t).strip()


def _cache(el: ET.Element | None) -> list[str]:
    """The values cached in a series reference (numCache or strCache), in order."""
    if el is None:
        return []
    pts: dict[int, str] = {}
    for pt in el.iter(_C + "pt"):
        v = pt.find(_C + "v")
        if v is not None and v.text is not None:
            try:
                pts[int(pt.get("idx") or len(pts))] = v.text.strip()
            except ValueError:
                continue
    return [pts[k] for k in sorted(pts)]


def _num(v: str) -> str:
    try:
        f = float(v)
    except ValueError:
        return v
    return f"{f:.4g}"


def chart_text(xml: bytes) -> str:
    """A DrawingML chart (word/charts/chartN.xml or xl/charts/chartN.xml) as a few lines of text."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return ""
    plot = root.find(f"{_C}chart/{_C}plotArea")
    if plot is None:
        return ""
    title = _rich(root.find(f"{_C}chart/{_C}title"))
    lines: list[str] = []
    kinds = [CHART_TYPES.get(c.tag.replace(_C, ""), c.tag.replace(_C, "")) for c in plot if c.tag.endswith("Chart")]
    lines.append(f"Graphique ({', '.join(dict.fromkeys(kinds)) or 'type inconnu'})" + (f" « {title} »" if title else ""))
    axes = []
    for ax in plot:
        if ax.tag in (_C + "valAx", _C + "catAx", _C + "dateAx", _C + "serAx"):
            t = _rich(ax.find(_C + "title"))
            pos = ax.find(_C + "axPos")
            where = {"b": "horizontal", "t": "horizontal", "l": "vertical", "r": "vertical"}.get(
                (pos.get("val") if pos is not None else "") or "", "")
            if t:
                axes.append(f"axe {where} : {t}" if where else f"axe : {t}")
    if axes:
        lines.append(" ; ".join(axes))
    for ser in plot.iter(_C + "ser"):
        name = _rich(ser.find(_C + "tx")) or "série"
        xs = _cache(ser.find(_C + "xVal")) or _cache(ser.find(_C + "cat"))
        ys = _cache(ser.find(_C + "yVal")) or _cache(ser.find(_C + "val"))
        if xs and len(xs) == len(ys):
            pts = ", ".join(f"({_num(x)} ; {_num(y)})" for x, y in list(zip(xs, ys))[:MAX_POINTS])
        else:
            pts = ", ".join(_num(y) for y in ys[:MAX_POINTS])
        more = f" … ({len(ys)} points)" if len(ys) > MAX_POINTS else ""
        lines.append(f"Série « {name} » : {pts}{more}" if pts else f"Série « {name} » (sans valeurs enregistrées)")
        for tl in ser.findall(_C + "trendline"):
            tt = tl.find(_C + "trendlineType")
            kind = TRENDS.get((tt.get("val") if tt is not None else "") or "", "")
            extra = []
            for tag, label in (("dispEq", "équation affichée"), ("dispRSqr", "R² affiché")):
                e = tl.find(_C + tag)
                if e is not None and e.get("val") in ("1", "true"):
                    extra.append(label)
            lines.append(f"  Courbe de tendance {kind or ''}".rstrip() + (f" ({', '.join(extra)})" if extra else ""))
        if ser.find(_C + "errBars") is not None:
            lines.append("  Barres d'erreur")
    return "\n".join(lines)


def xlsx_charts(path: Path) -> list[str]:
    """The charts of an Excel workbook, as text (openpyxl does not read them)."""
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            names = sorted((n for n in z.namelist() if re.match(r"xl/charts/chart\d+\.xml$", n)),
                           key=lambda n: int(re.findall(r"\d+", n)[-1]))
            for n in names[:20]:
                if z.getinfo(n).file_size > 20 * 1024 * 1024:
                    continue
                t = chart_text(z.read(n))
                if t:
                    out.append(t)
            pics = [n for n in z.namelist() if n.startswith("xl/media/")]
            if pics:
                out.append(f"{len(pics)} image{'s' if len(pics) > 1 else ''} insérée{'s' if len(pics) > 1 else ''} "
                           "dans le classeur")
    except (zipfile.BadZipFile, OSError, KeyError):
        return []
    return out
