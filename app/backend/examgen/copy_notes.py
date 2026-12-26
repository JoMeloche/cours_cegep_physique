"""What the teacher and the AI write on a student's copy, besides the points:

- the ink: strokes drawn with a pen, a finger or the mouse on the page images. Kept in their own file,
  <job>/ink/<copy>.json = {"3": [stroke, …]} (page number, 1-based), because they are many and change often.
  A stroke is {"id", "t": "pen" | "marker", "c": "#rrggbb", "w": width, "p": [x, y, x, y, …]}: x and y are
  fractions of the page (0 = left / top), w a fraction of the page's width.
  They are saved as operations (add a stroke, remove one), so a tablet and a computer open on the same copy
  add to each other instead of one erasing what the other drew;
- the notes: comments typed anywhere on the copy, {"id", "text", "anchor"} (see copy_view for the anchors);
- the comments of an exam's parts, drafted by the AI once the copy is graded, edited by the teacher.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from . import copy_view as CV

MAX_STROKES = 3000          # per page
MAX_POINTS = 4000           # per stroke
MAX_OPS = 500               # per save
MAX_NOTES = 200             # per copy
MAX_TEXT = 4000
_ID_RE = re.compile(r"^[a-z0-9]{4,24}$")
_COPY_RE = re.compile(r"^c\d{1,6}$")
_COLOR_RE = re.compile(r"^#[0-9a-f]{6}$")
_lock = threading.RLock()


# ------------------------------------------------------------------ ink
def ink_path(job_dir: Path, copy_id: str) -> Path:
    if not _COPY_RE.match(copy_id or ""):
        raise ValueError("Copie introuvable")
    return job_dir / "ink" / f"{copy_id}.json"


def load_ink(job_dir: Path, copy_id: str) -> dict[str, list[dict]]:
    p = ink_path(job_dir, copy_id)
    if not p.is_file():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def clean_stroke(s: Any) -> dict[str, Any] | None:
    """The stroke as stored, or None when it cannot be drawn."""
    if not isinstance(s, dict) or not _ID_RE.match(str(s.get("id") or "")):
        return None
    color = str(s.get("c") or "").lower()
    pts = s.get("p")
    if not _COLOR_RE.match(color) or not isinstance(pts, list) or len(pts) < 2 or len(pts) % 2 or len(pts) > 2 * MAX_POINTS:
        return None
    try:
        w = float(s.get("w"))
        p = [float(v) for v in pts]
    except (TypeError, ValueError):
        return None
    if w != w or any(v != v for v in p):       # NaN
        return None
    return {"id": s["id"], "t": "marker" if s.get("t") == "marker" else "pen", "c": color,
            "w": round(min(0.06, max(0.0005, w)), 5), "p": [round(min(1.0, max(0.0, v)), 4) for v in p]}


def apply_ink(job_dir: Path, copy_id: str, n_pages: int, ops: Any) -> int:
    """[{"page": 1, "add": stroke} | {"page": 1, "remove": id}] applied in order; the number of strokes left.
    The same operation sent twice (a network retry) changes nothing the second time."""
    if not isinstance(ops, list) or len(ops) > MAX_OPS:
        raise ValueError("Traits illisibles")
    path = ink_path(job_dir, copy_id)
    with _lock:
        ink = load_ink(job_dir, copy_id)
        for op in ops:
            page = op.get("page") if isinstance(op, dict) else None
            if not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= n_pages:
                raise ValueError("Page inconnue pour cette copie")
            strokes = ink.get(str(page)) or []
            gone = op.get("remove")
            if gone is None:
                s = clean_stroke(op.get("add"))
                if s is None:
                    raise ValueError("Trait illisible")
                gone = s["id"]
            else:
                s = None
            strokes = [x for x in strokes if x["id"] != gone]
            if s is not None:
                if len(strokes) >= MAX_STROKES:
                    raise ValueError("Trop de traits sur cette page")
                strokes.append(s)
            if strokes:
                ink[str(page)] = strokes
            else:
                ink.pop(str(page), None)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(ink, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
    return sum(len(v) for v in ink.values())


# ------------------------------------------------------------------ typed notes
def set_note(copy: dict[str, Any], note: Any, n_pages: int, sheets: dict[str, list[str]]) -> None:
    """Add a note, or change the one with the same id. "remove" removes it, and so does an empty text unless the
    note has a recording (see copy_audio)."""
    if not isinstance(note, dict) or not _ID_RE.match(str(note.get("id") or "")):
        raise ValueError("Commentaire illisible")
    notes = list(copy.get("notes") or [])
    old = next((n for n in notes if n["id"] == note["id"]), None)
    text = str(note["text"] if "text" in note else (old or {}).get("text") or "").strip()[:MAX_TEXT]
    voice = copy.get("audio") or {}
    key = f"n:{note['id']}"
    if note.get("remove") or (not text and not (old and key in voice)):
        copy["notes"] = [n for n in notes if n is not old]
        if key in voice:
            copy["audio"] = {k: v for k, v in voice.items() if k != key}
        return
    anchor = CV.clean_anchor(note["anchor"], n_pages, sheets) if "anchor" in note else (old or {}).get("anchor")
    new = {"id": note["id"], "text": text, "anchor": anchor}
    if old is None and len(notes) >= MAX_NOTES:
        raise ValueError(f"Au plus {MAX_NOTES} commentaires par copie")
    copy["notes"] = [new if n is old else n for n in notes] if old else [*notes, new]


def add_empty_note(copy: dict[str, Any], note_id: str, anchor: Any, n_pages: int, sheets: dict[str, list[str]]) -> None:
    """The place of a comment that is only spoken (copy_audio.attach)."""
    notes = list(copy.get("notes") or [])
    if not _ID_RE.match(note_id):
        raise ValueError("Commentaire illisible")
    if len(notes) >= MAX_NOTES:
        raise ValueError(f"Au plus {MAX_NOTES} commentaires par copie")
    copy["notes"] = [*notes, {"id": note_id, "text": "", "anchor": CV.clean_anchor(anchor, n_pages, sheets)}]


# ------------------------------------------------------------------ comments of an exam's parts
COMMENT_SYSTEM = ("Tu aides un professeur de physique au cégep à commenter des copies d'examen déjà corrigées. Tu es juste, "
                  "précis et bienveillant. Tu t'appuies seulement sur ce qui est écrit sur la copie. "
                  "Réponds uniquement en JSON.")

COMMENT_SCHEMA = {
    "type": "object",
    "properties": {"comments": {"type": "array", "items": {"type": "object", "properties": {
        "question": {"type": "integer"}, "part": {"type": "string"}, "comment": {"type": "string"}},
        "required": ["question", "part", "comment"]}}},
    "required": ["comments"],
}


def _read_of(part: dict) -> str:
    return " ".join(x for x in (str(part.get("student_raw") or ""), str(part.get("student_unit") or "")) if x)


def _to_comment(result: dict[str, Any], demarche: list[dict]) -> dict[int, list[tuple[dict, dict]]]:
    """{page: [(question, part)]}: the parts that lose points, on the page where the student worked on them.
    A right answer needs no explanation, nor does a multiple-choice one (no work to look at)."""
    out: dict[int, list[tuple[dict, dict]]] = {}
    for q in result.get("questions") or []:
        if q["type"] == "conceptuel":
            continue
        for p in q["parts"]:
            if p.get("points_proposed", 0) >= p["points_max"]:
                continue
            page = p.get("page") or next((d.get("page") for d in demarche if d.get("page") and d.get("question") == q["number"]
                                          and str(d.get("part") or "") == p["key"].lower()), None)
            if isinstance(page, int):
                out.setdefault(page, []).append((q, p))
    return out


def comment_prompt(page: int, items: list[tuple[dict, dict]]) -> str:
    lines = []
    for q, p in items:
        name = f"Question {q['number']}, partie « {p['key']} »" + (f" ({p['label']})" if p.get("label") else "")
        bits = [f"réponse lue : {_read_of(p) or 'aucune'}"]
        if isinstance(p.get("expected"), (int, float)):
            bits.append(f"réponse attendue : {p['expected']:.4g} {p.get('unit') or ''}".rstrip())
        elif p.get("expected"):
            bits.append(f"critère de correction : {p['expected']}")
        bits += [n for n in p.get("notes") or [] if n.startswith(("unité", "facteur", "signe"))]
        done = [s["text"] for s in p.get("steps") or [] if s["found"]]
        todo = [s["text"] for s in p.get("steps") or [] if not s["found"]]
        if done:
            bits.append("étapes réussies : " + " / ".join(done))
        if todo:
            bits.append("étapes absentes ou fausses : " + " / ".join(todo))
        lines.append(f"- {name} — " + " ; ".join(bits))
    return (f"L'image jointe est la page {page} d'une copie d'examen. Ces parties n'ont pas tous leurs points :\n"
            + "\n".join(lines) + "\n\n"
            "Pour chacune, écris à l'étudiant un commentaire d'une ou deux phrases : ce qui est réussi s'il y a lieu, puis où "
            "se trouve l'erreur dans sa démarche et quoi revoir. Si la page ne montre pas d'où vient l'erreur, dis-le "
            "simplement et n'invente rien. Ne donne pas la valeur attendue et ne parle pas des points. Écris en français, sans "
            "LaTeX (« v = d/t », « m/s² »). Reprends question et part tels quels.")


def draft_comments(ai: Any, model: str, result: dict[str, Any], demarche: list[dict], images: list[Path]) -> dict[str, dict]:
    """{"2/a": {"text", "read"}}: one call per page that has something to explain. `read` is the answer the comment
    is about: when the teacher corrects the reading, the comment no longer applies (see part_comments)."""
    out: dict[str, dict] = {}
    for page, items in sorted(_to_comment(result, demarche).items()):
        if not 1 <= page <= len(images):
            continue
        reply = ai.chat(model, comment_prompt(page, items), system=COMMENT_SYSTEM, images=[images[page - 1].read_bytes()],
                        schema=COMMENT_SCHEMA)
        asked = {(q["number"], p["key"].lower()): (q, p) for q, p in items}
        for c in (reply.get("comments") if isinstance(reply, dict) else None) or []:
            try:
                k = (int(c.get("question")), str(c.get("part") or "").strip().lower().rstrip(")"))
            except (AttributeError, TypeError, ValueError):
                continue
            text = str(c.get("comment") or "").strip()[:MAX_TEXT]
            if k in asked and text:
                q, p = asked[k]
                out[f"{q['number']}/{p['key']}"] = {"text": text, "read": _read_of(p)}
    return out


def part_comments(copy: dict[str, Any]) -> None:
    """Puts on each part of the exam's result its comment: the teacher's, else the AI's while it still applies."""
    mine, drafted = copy.get("comments") or {}, copy.get("ai_comments") or {}
    for q in (copy.get("result") or {}).get("questions") or []:
        for p in q["parts"]:
            k = f"{q['number']}/{p['key']}"
            d = drafted.get(k) or {}
            full = p["points"] >= p["points_max"]
            auto = d.get("text", "") if d.get("read") == _read_of(p) and not full else ""
            p["comment_auto"] = auto
            p["comment"] = mine.get(k, auto)


def set_part_comments(copy: dict[str, Any], given: dict[str, Any]) -> None:
    """{"2/a": text}; None goes back to the AI's comment, an empty text shows none."""
    mine = dict(copy.get("comments") or {})
    for k, v in given.items():
        k = str(k)[:20]
        if v is None:
            mine.pop(k, None)
        else:
            mine[k] = str(v).strip()[:MAX_TEXT]
    copy["comments"] = mine
