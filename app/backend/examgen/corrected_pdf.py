"""The corrected copy as a PDF to hand back: a summary (grade, points and comment per question), then the student's
pages with the ink drawn on them and the comments in a margin beside, as in the grading screen.
Voice comments are named where they belong, attached to the PDF, and given beside it as MP3 files in a ZIP.

The pages are the images the teacher drew on, so every stroke and pin falls exactly where it was put.
"""
from __future__ import annotations

import datetime as dt
import io
import zipfile
from pathlib import Path
from typing import Any, Iterator
from xml.sax.saxutils import escape

from . import copy_audio as CA, copy_notes as CN, correction as CR

PAGE_W = 612.0              # points: a page of the copy is as wide as a letter page
MARGIN_W = 205.0            # added at the right of a page that has comments
MAX_PIXELS = 2000           # long side of a page image in the PDF
FONT, BOLD = "CopieSans", "CopieSans-Bold"
COLORS = {"ok": "#059669", "partial": "#d97706", "wrong": "#dc2626", "todo": "#6b7280", "note": "#4f46e5"}


def _fonts() -> None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    d = Path(__file__).parent / "data"      # DejaVu: accents, Greek letters, exponents and math signs
    pdfmetrics.registerFont(TTFont(BOLD, str(d / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFont(TTFont(FONT, str(d / "DejaVuSans.ttf")))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def _n(x: Any) -> str:
    return f"{float(x):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _tone(points: float, maxi: float, graded: bool) -> str:
    return "todo" if not graded else "ok" if points >= maxi else "partial" if points > 0 else "wrong"


def comments_of(copy: dict[str, Any]) -> list[dict[str, Any]]:
    """Everything said on the copy, in the order of the grading: {"key", "label", "title", "score", "tone", "text",
    "anchor"}; the notes typed on the copy come last (no score)."""
    out = []
    moved = copy.get("anchors") or {}
    res = copy.get("result") or {}
    for q in res.get("questions") or []:
        for p in q["parts"]:
            key = f"{q['number']}/{p['key']}"
            auto = {"page": p["page"], **({"y": p["y"]} if p.get("y") is not None else {})} if p.get("page") else None
            graded = p.get("graded", True)
            out.append({"key": key, "label": f"{q['number']}{p['key']}",
                        "title": f"Question {q['number']}" + (f" {p['key']})" if p["key"] else ""),
                        "score": f"{_n(p['points']) if graded else '—'}/{_n(p['points_max'])}",
                        "tone": _tone(p["points"], p["points_max"], graded), "text": p.get("comment") or "",
                        "anchor": moved.get(key) or auto})
    for c in res.get("criteria") or []:
        key = str(c["index"])
        graded = c.get("graded", True)
        out.append({"key": key, "label": key, "title": c["criterion"],
                    "score": f"{_n(c['points']) if graded else '—'}/{_n(c['points_max'])}",
                    "tone": _tone(c["points"], c["points_max"], graded), "text": c.get("comment") or "",
                    "anchor": moved.get(key) or c.get("anchor")})
    for i, n in enumerate(copy.get("notes") or [], start=1):
        out.append({"key": f"n:{n['id']}", "label": f"C{i}", "title": f"Commentaire C{i}", "score": "", "tone": "note",
                    "text": n["text"], "anchor": n.get("anchor")})
    return out


def _where(a: dict | None) -> str:
    if not a:
        return ""
    if a.get("cell"):
        return f"{a.get('sheet') or a.get('file')}, cellule {a['cell']}"
    return f"page {a['page']}" if a.get("page") else ""


# ------------------------------------------------------------------ text
def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    """Lines that fit `width`; a word longer than the line is cut."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    lines: list[str] = []
    for para in str(text).split("\n"):
        cur = ""
        for word in para.split():
            while stringWidth(word, font, size) > width and len(word) > 1:
                k = len(word) - 1
                while k > 1 and stringWidth(word[:k], font, size) > width:
                    k -= 1
                if cur:
                    lines.append(cur)
                    cur = ""
                lines.append(word[:k])
                word = word[k:]
            trial = f"{cur} {word}".strip()
            if cur and stringWidth(trial, font, size) > width:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
    while lines and not lines[-1]:
        lines.pop()
    return lines


# ------------------------------------------------------------------ one page of the copy
def _page_image(path: Path) -> tuple[io.BytesIO, float]:
    """(JPEG, height / width) of a page image, turned the way the browser shows it."""
    from PIL import Image, ImageOps
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src)
        im.thumbnail((MAX_PIXELS, MAX_PIXELS))
        if im.mode in {"RGBA", "LA", "P"}:
            im = im.convert("RGBA")
            white = Image.new("RGB", im.size, "white")
            white.paste(im, mask=im.getchannel("A"))
            im = white
        elif im.mode != "RGB":
            im = im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        ratio = im.height / im.width
    buf.seek(0)
    return buf, ratio


def _draw_ink(cv: Any, strokes: list[dict], h: float) -> None:
    from reportlab.lib.colors import HexColor
    cv.saveState()
    cv.setLineCap(1)
    cv.setLineJoin(1)
    for s in strokes:
        p = [(s["p"][i] * PAGE_W, h - s["p"][i + 1] * h) for i in range(0, len(s["p"]), 2)]
        w = s["w"] * PAGE_W
        alpha = 0.35 if s["t"] == "marker" else 1
        cv.setStrokeColor(HexColor(s["c"]))
        cv.setFillColor(HexColor(s["c"]))
        cv.setStrokeAlpha(alpha)
        cv.setFillAlpha(alpha)
        if len(p) == 1:
            cv.circle(p[0][0], p[0][1], w / 2, stroke=0, fill=1)
            continue
        cv.setLineWidth(w)
        path = cv.beginPath()
        path.moveTo(*p[0])
        # the same curve as on screen (InkLayer.tsx): each point pulls the line towards it, through the midpoints
        cur = p[0]
        for i in range(1, len(p) - 1):
            c = p[i]
            end = ((c[0] + p[i + 1][0]) / 2, (c[1] + p[i + 1][1]) / 2)
            path.curveTo(cur[0] + 2 / 3 * (c[0] - cur[0]), cur[1] + 2 / 3 * (c[1] - cur[1]),
                         end[0] + 2 / 3 * (c[0] - end[0]), end[1] + 2 / 3 * (c[1] - end[1]), *end)
            cur = end
        path.lineTo(*p[-1])
        cv.drawPath(path, stroke=1, fill=0)
    cv.restoreState()


def _bubbles(items: list[dict], h: float) -> tuple[list[dict], float]:
    """Each comment with its lines, its height and its top (from the top of the page), none over another; the text
    gets smaller, then shorter, until all of them fit the height of the page."""
    width = MARGIN_W - 30
    for size, most in ((8, None), (7, None), (6.2, None), (6.2, 8), (6.2, 4), (6.2, 2), (6.2, 0)):
        lead = size * 1.3
        out = []
        for it in items:
            title = _wrap(it["title"], BOLD, size, width - (42 if it["score"] else 0))[:2]
            lines = _wrap(it["text"], FONT, size, width)
            if most is not None and len(lines) > most:
                lines = lines[:most]
                if lines:
                    lines[-1] = lines[-1].rstrip(" .") + "… (suite au sommaire)"
                    lines[-1:] = _wrap(lines[-1], FONT, size, width)
            out.append({**it, "head": title, "lines": lines, "h": (len(title) + len(lines)) * lead + 9})
        if sum(b["h"] + 5 for b in out) <= h - 8:
            break
    top = 4.0
    for b in out:                                   # down from the pins…
        b["top"] = max(top, b["y"] * h - 10)
        top = b["top"] + b["h"] + 5
    low = h - 4
    for b in reversed(out):                         # …and back up when the last ones go past the bottom
        b["top"] = min(b["top"], low - b["h"])
        low = b["top"] - 5
    return out, size


def _draw_page(cv: Any, image: Path, strokes: list[dict], items: list[dict]) -> None:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader
    jpg, ratio = _page_image(image)
    h = PAGE_W * ratio
    cv.setPageSize((PAGE_W + (MARGIN_W if items else 0), h))
    cv.drawImage(ImageReader(jpg), 0, 0, PAGE_W, h)
    _draw_ink(cv, strokes, h)
    if items:
        waiting = 0
        side: list[float] = []
        placed = []
        for it in items:
            a = it["anchor"]
            y = a.get("y")
            if y is None:                           # only the page is known: at its top, one under the other
                y = min(0.97, 0.03 + 0.06 * waiting)
                waiting += 1
            placed.append({**it, "y": y, "x": a.get("x")})
        placed.sort(key=lambda b: b["y"])
        for b in placed:
            if b["x"] is None:                      # pins at the same height sit side by side
                b["px"] = PAGE_W - 14 - 26 * sum(1 for o in side if abs(o - b["y"]) < 0.02)
                side.append(b["y"])
            else:
                b["px"] = b["x"] * PAGE_W
        bubbles, size = _bubbles(placed, h)
        lead = size * 1.3
        left = PAGE_W + 12
        for b in bubbles:
            col = HexColor(COLORS[b["tone"]])
            py, top = h - b["y"] * h, h - b["top"]
            cv.saveState()
            cv.setStrokeColor(col)
            cv.setStrokeAlpha(0.45)
            cv.setLineWidth(0.6)
            cv.line(b["px"], py, left, top - 8)
            cv.restoreState()
            cv.setFillColor(HexColor("#ffffff"))
            cv.setStrokeColor(HexColor("#d1d5db"))
            cv.setLineWidth(0.5)
            cv.roundRect(left, top - b["h"], MARGIN_W - 16, b["h"], 3, stroke=1, fill=1)
            cv.setFillColor(col)
            cv.rect(left, top - b["h"], 2.5, b["h"], stroke=0, fill=1)
            y = top - 3 - size
            cv.setFillColor(HexColor("#111827"))
            cv.setFont(BOLD, size)
            if b["score"]:
                cv.drawRightString(left + MARGIN_W - 21, y, b["score"])
            for line in b["head"]:
                cv.drawString(left + 8, y, line)
                y -= lead
            cv.setFont(FONT, size)
            cv.setFillColor(HexColor("#374151"))
            for line in b["lines"]:
                cv.drawString(left + 8, y, line)
                y -= lead
            r = max(8.0, 3.4 * len(b["label"]))
            cv.setFillColor(col)
            cv.setStrokeColor(HexColor("#ffffff"))
            cv.setLineWidth(1)
            cv.roundRect(b["px"] - r, py - 7.5, 2 * r, 15, 7.5, stroke=1, fill=1)
            cv.setFillColor(HexColor("#ffffff"))
            cv.setFont(BOLD, 7.5)
            cv.drawCentredString(b["px"], py - 2.7, b["label"])
    cv.showPage()


# ------------------------------------------------------------------ the summary
def _summary(job: dict, copy: dict, comments: list[dict], voice: dict[str, str]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    base = ParagraphStyle("b", fontName=FONT, fontSize=9, leading=12.5, textColor=colors.HexColor("#111827"))
    small = ParagraphStyle("s", parent=base, fontSize=8, leading=11, textColor=colors.HexColor("#6b7280"))
    h1 = ParagraphStyle("h1", parent=base, fontName=BOLD, fontSize=14, leading=19)
    h2 = ParagraphStyle("h2", parent=base, fontName=BOLD, fontSize=10.5, leading=15, spaceBefore=12, spaceAfter=4)
    big = ParagraphStyle("big", parent=base, fontName=BOLD, fontSize=20, leading=25, alignment=2)
    right = ParagraphStyle("r", parent=base, alignment=2)

    def para(text: str, style: Any = base) -> Any:
        return Paragraph(escape(str(text)[:CN.MAX_TEXT]).replace("\n", "<br/>"), style)

    res = copy["result"]
    who = [m for m in CR.members_of(copy) if m] or ["Sans nom"]
    pc = 100 * res["total"] / res["max"] if res["max"] else 0
    sub = [CR.version_name(copy["version"])] if job["kind"] == "exam" and copy.get("version") and not job.get("key") else []
    if not copy.get("confirmed"):
        sub.append("Correction provisoire (non confirmée par l'enseignant)")
    if res.get("to_grade"):
        sub.append(f"{res['to_grade']} élément(s) à noter")
    left = [para(" · ".join(who), h1), para(job.get("title") or "", base)] + ([para(" · ".join(sub), small)] if sub else [])
    story: list[Any] = [Table([[left, [para(f"{_n(res['total'])} / {_n(res['max'])}", big),
                                       para(f"{pc:.1f} %".replace(".", ","), right)]]], colWidths=[360, 160],
                              style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, 0), 0),
                                                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#111827")),
                                                ("BOTTOMPADDING", (0, 0), (-1, -1), 8)])), Spacer(1, 10)]

    def table(rows: list[list[Any]], widths: list[float]) -> Any:
        return Table(rows, colWidths=widths, repeatRows=1, splitInRow=1, style=TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#e5e7eb")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f4f6"))]))

    graded = [c for c in comments if c["tone"] != "note"]
    if graded:
        head = "Question" if job["kind"] == "exam" else "Critère"
        story.append(table([[para(head, small), para("Points", small), para("Commentaire", small)]]
                           + [[para(c["title"]), para(c["score"]), para(c["text"])] for c in graded], [130, 60, 330]))
    notes = [c for c in comments if c["tone"] == "note"]
    # a comment on a workbook has no page to show it: its cell is given here
    cells = [c for c in graded if (c["anchor"] or {}).get("cell") and c["text"]]
    if notes or cells:
        story.append(para("Commentaires sur la copie", h2))
        story.append(table([[para("", small), para("Où", small), para("Commentaire", small)]]
                           + [[para(c["label"]), para(_where(c["anchor"]) or "—"), para(c["text"])] for c in [*cells, *notes]],
                           [35, 155, 330]))
    general = "\n".join(x for x in (voice.get(CA.GENERAL), str(copy.get("summary") or "").strip()) if x)
    if general:
        story += [para("Commentaire général", h2), para(general)]
    if voice:
        story += [Spacer(1, 10), para("Les commentaires audio sont des fichiers MP3 remis avec ce PDF, et joints au PDF "
                                      "(volet « Pièces jointes » de votre lecteur).", small)]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=letter, leftMargin=46, rightMargin=46, topMargin=46, bottomMargin=46,
                      title=f"{job.get('title') or 'Copie'} - {' · '.join(who)}").build(story)
    return buf.getvalue()


def corrected_pdf(job_dir: Path, job: dict[str, Any], copy: dict[str, Any]) -> bytes:
    """The PDF of one graded copy."""
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    if not copy.get("result"):
        raise CR.CorrectionError("Cette copie n'a pas encore été lue")
    _fonts()
    comments = comments_of(copy)
    audio = CA.handed_back(job_dir, comments, copy)
    voice = {k: f"▶ Commentaire audio ({CA.duration(copy['audio'][k]['seconds'])}) : {name}" for k, (name, _) in audio.items()}
    for c in comments:      # first, so that a margin too short for the whole text still shows it
        c["text"] = "\n".join(x for x in (voice.get(c["key"]), c["text"]) if x)
    ink = CN.load_ink(job_dir, copy["id"])
    parts = [_summary(job, copy, comments, voice)]
    pages = [job_dir / "pages" / p for p in copy.get("pages") or []]
    if pages:
        buf = io.BytesIO()
        cv = canvas.Canvas(buf, pageCompression=1)
        for i, p in enumerate(pages, start=1):
            here = [c for c in comments if c["anchor"] and not c["anchor"].get("cell") and c["anchor"].get("page") == i]
            _draw_page(cv, p, ink.get(str(i)) or [], here)
        cv.save()
        parts.append(buf.getvalue())
    out = PdfWriter()
    for data in parts:
        out.append(PdfReader(io.BytesIO(data)))
    for name, path in audio.values():
        out.add_attachment(name, path.read_bytes())
    out.add_metadata({"/Title": f"{job.get('title') or 'Copie'} - {copy.get('student') or ''}"})
    final = io.BytesIO()
    out.write(final)
    return final.getvalue()


def file_name(copy: dict[str, Any]) -> str:
    return CR.safe_name("_".join(m for m in CR.members_of(copy) if m)[:70] or copy["id"]).replace(".", "_") + "_corrige.pdf"


# ------------------------------------------------------------------ the whole group
class _Pipe(io.RawIOBase):
    """What the ZIP writer produced since the last take()."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def writable(self) -> bool:
        return True

    def write(self, b: Any) -> int:
        self.buf += b
        return len(b)

    def take(self) -> bytes:
        data = bytes(self.buf)
        self.buf.clear()
        return data


def corrected_zip(job_dir: Path, job: dict[str, Any], copies: list[dict[str, Any]], grades: bool = True) -> Iterator[bytes]:
    """One PDF per copy, its voice comments beside it, and the grades, sent as they are made: the download starts at
    once, even for a large group. grades=False: what goes to one student."""
    pipe = _Pipe()
    names: set[str] = set()
    errors = []
    now = dt.datetime.now().timetuple()[:6]
    with zipfile.ZipFile(pipe, "w") as z:
        def add(name: str, data: bytes, how: int = zipfile.ZIP_DEFLATED) -> None:
            z.writestr(zipfile.ZipInfo(name, date_time=now), data, compress_type=how)
        for c in copies:
            base = name = file_name(c)
            k = 2
            while name in names:
                name = f"{base[:-4]}_{k}.pdf"
                k += 1
            names.add(name)
            try:
                add(name, corrected_pdf(job_dir, job, c))
                for audio, path in CA.handed_back(job_dir, comments_of(c), c).values():
                    add(f"{name[:-4]}_{audio}", path.read_bytes(), zipfile.ZIP_STORED)
            except Exception as exc:  # noqa: BLE001 - one unreadable copy does not lose the others
                errors.append(f"{c.get('student') or c['id']} : {exc}")
            yield pipe.take()
        if grades:
            add("notes.csv", CR.grades_csv({**job, "copies": copies}).encode("utf-8"))
        if errors:
            add("COPIES_MANQUANTES.txt", ("Ces copies n'ont pas pu être produites :\n" + "\n".join(errors)).encode("utf-8"))
    yield pipe.take()
