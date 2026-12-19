"""A default barème for an exam the app did not produce, drafted from the exam's own file.

The teacher drops the questionnaire (PDF, Word, photos, LaTeX) and, when they have it, the corrigé. Every page is
LOOKED at by the local vision model, with the page's text alongside: questions, parts, printed points, choices,
and the figures, graphs and tables each question relies on. Nothing on a page is skipped because it is a picture.
The answer becomes a barème with the app's default points (printed points first), ready to edit in the same editor
as a barème typed by hand. Without a local AI, or when it reads nothing, the text of the file is parsed instead.

Default points, as in the app's own exams: 20 points per question à développement, 20 points for the whole
section of choix multiples; scaled to the exam's total when one is printed. A part with an expected value (from a
corrigé) is graded automatically, with the generic démarche for partial points; a part without one is a criterion
graded by hand.
"""
from __future__ import annotations

import math
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import correction as CR, doc_import as DI, visuals as VS

EXT = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".docx", ".doc", ".odt", ".tex", ".txt", ".md"}
MAX_FILES = 4
MAX_PAGES = 30          # per file
DEV_POINTS = 20.0       # one question à développement
MCQ_SECTION = 20.0      # all the choix multiples together, when the exam has questions à développement too
MCQ_ALONE = 1.0         # one choix multiple, in an exam made only of them
_KEYS = "abcdefghijklmno"


# ------------------------------------------------------------------ what the AI reads on each page
SYSTEM = ("Tu aides un professeur de physique au cégep à préparer le barème d'un examen. Tu lis la page en entier, "
          "texte, images, schémas, graphiques et tableaux, sans rien omettre. Tu ne résous pas les problèmes : tu "
          "relèves seulement ce qui est écrit. Réponds uniquement en JSON.")

SCHEMA = {
    "type": "object",
    "properties": {
        "total_points": {"type": ["number", "null"]},
        "questions": {"type": "array", "items": {"type": "object", "properties": {
            "number": {"type": "integer"},
            "title": {"type": "string"},
            "type": {"type": "string", "enum": ["developpement", "conceptuel"]},
            "points": {"type": ["number", "null"]},
            "n_choices": {"type": "integer"},
            "answer": {"type": "string"},
            "visuals": {"type": "string"},
            "parts": {"type": "array", "items": {"type": "object", "properties": {
                "key": {"type": "string"}, "label": {"type": "string"}, "unit": {"type": "string"},
                "value": {"type": "string"}, "points": {"type": ["number", "null"]}},
                "required": ["key", "label", "unit", "value", "points"]}},
        }, "required": ["number", "title", "type", "points", "n_choices", "answer", "visuals", "parts"]}},
    },
    "required": ["total_points", "questions"],
}


def page_prompt(page: int, n_pages: int, name: str, text: str = "", image: bool = True) -> str:
    src = ""
    if image:
        src = ("L'image jointe est la page : regarde-la en entier (énoncés, figures, graphiques, tableaux de données, "
               "schémas, marges, encadrés). ")
    if text:
        src += "Voici aussi son texte extrait, pour lire les parties tapées sans erreur :\n<<<\n" + text[:12000] + "\n>>>\n"
    return (f"Page {page} de {n_pages} du fichier « {name} » d'un examen (questionnaire ou corrigé).\n{src}\n"
            "Relève chaque question qui commence ou continue sur cette page, avec son numéro tel qu'imprimé :\n"
            "- type : « conceptuel » pour un choix de réponse (lettres A, B, C…), sinon « developpement » ;\n"
            "- title : le sujet en quelques mots (ex. « Pendule sur la Lune ») ;\n"
            "- points : les points imprimés pour la question, sinon null ;\n"
            "- n_choices : le nombre de choix d'un choix de réponse, sinon 0 ; answer : la lettre de la bonne réponse "
            "seulement si la page l'indique (corrigé), sinon \"\" ;\n"
            "- parts : chaque sous-question (a, b, c…) avec key (sa lettre), label (ce qui est demandé, ex. « Période "
            "d'oscillation »), unit (l'unité attendue si elle est évidente), value (la réponse finale seulement si la "
            "page la donne, comme dans un corrigé, sinon \"\") et points (imprimés, sinon null). Une question sans "
            "sous-question a une seule partie de key « a » ;\n"
            "- visuals : chaque figure, graphique, schéma ou tableau dont la question a besoin, et les données qu'il "
            "fournit (valeurs lues sur les axes, cotes d'un schéma, valeurs d'un tableau) ; \"\" s'il n'y en a pas.\n"
            "Donne aussi total_points : le total de l'examen s'il est imprimé (ex. « /100 »), sinon null. "
            "N'invente aucune question. Une page de consignes ou un formulaire sans question donne questions : [].")


# ------------------------------------------------------------------ the pages of the files
@dataclass
class Page:
    name: str
    number: int
    text: str = ""
    image: bytes | None = None
    extra: list[bytes] = field(default_factory=list)   # pictures of a Word file that could not be rendered as pages


def _pdf_pages(name: str, data: bytes, dpi: float) -> list[Page]:
    with tempfile.TemporaryDirectory(prefix="examgen-bareme-") as tmp:
        src = Path(tmp) / "exam.pdf"
        src.write_bytes(data)
        try:
            texts = CR.pdf_text_pages(src)[:MAX_PAGES]
        except CR.CorrectionError:
            texts = []
        try:
            images = [p.read_bytes() for p in CR.render_pdf(src, Path(tmp) / "pages", "p", dpi)[:MAX_PAGES]]
        except Exception:  # noqa: BLE001 - no renderer: the text alone
            images = []
    texts = texts if not CR.is_scanned(texts) else []
    n = max(len(texts), len(images))
    return [Page(name, i + 1, texts[i] if i < len(texts) else "", images[i] if i < len(images) else None)
            for i in range(n)]


def pages_of(files: list[tuple[str, bytes]], dpi: float = 150) -> list[Page]:
    """Every page of the exam files, each with its image when it can be rendered, and its text."""
    if not files:
        raise CR.CorrectionError("Déposez le fichier de l'examen (PDF, Word, photos ou LaTeX)")
    if len(files) > MAX_FILES:
        raise CR.CorrectionError(f"Au plus {MAX_FILES} fichiers (le questionnaire et son corrigé, par exemple)")
    out: list[Page] = []
    for name, data in files:
        ext = Path(name).suffix.lower()
        if ext not in EXT:
            raise CR.CorrectionError(f"Format non pris en charge : {name}")
        if ext == ".pdf":
            out += _pdf_pages(name, data, dpi)
        elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
            out.append(Page(name, 1, "", data))
        elif ext in {".docx", ".doc", ".odt"}:
            pdf = DI._office_convert(name, data, "pdf")   # pages as the students see them, figures in place
            if pdf:
                out += _pdf_pages(name, pdf, dpi)
                continue
            try:
                ex = DI.extract(name, data)
            except DI.ImportError_ as exc:
                raise CR.CorrectionError(f"{name} : {exc}") from exc
            pics = [im.data for im in ex.images if not im.name.endswith(".pdf")]
            out.append(Page(name, 1, ex.text, None, pics))
        else:
            out.append(Page(name, 1, data.decode("utf-8", "replace")))
    if not any(p.text.strip() or p.image or p.extra for p in out):
        raise CR.CorrectionError("Le fichier de l'examen est vide")
    return out


# ------------------------------------------------------------------ reading with the AI
def read_pages(ai: Any, settings: dict[str, Any], pages: list[Page], progress: Any = None) -> tuple[list[dict], list[str]]:
    """The answer of the AI for each page ([] for a page it could not read), and notes for the teacher."""
    reads: list[dict] = []
    notes: list[str] = []
    by_file: dict[str, int] = {}
    for p in pages:
        by_file[p.name] = by_file.get(p.name, 0) + 1
    for i, p in enumerate(pages, start=1):
        if progress:
            progress(i, len(pages))
        try:
            if p.image is not None:
                out = ai.chat(settings["vision_model"], page_prompt(p.number, by_file[p.name], p.name, p.text),
                              system=SYSTEM, images=[p.image], schema=SCHEMA)
            elif p.extra:   # a Word file read as text: its pictures go along (as many as the model can take)
                out = ai.chat(settings["vision_model"],
                              page_prompt(p.number, 1, p.name, p.text, image=False)
                              + f"\nLes {min(len(p.extra), 8)} images jointes sont les figures du document, dans l'ordre.",
                              system=SYSTEM, images=p.extra[:8], schema=SCHEMA, num_ctx=32768)
            else:
                out = ai.chat(settings["text_model"], page_prompt(p.number, 1, p.name, p.text, image=False),
                              system=SYSTEM, schema=SCHEMA, num_ctx=32768)
        except CR.OllamaError as exc:
            if not reads:
                raise
            notes.append(f"{p.name}, page {p.number} : non lue ({exc})")
            out = {}
        reads.append(out if isinstance(out, dict) else {})
    return reads, notes


# ------------------------------------------------------------------ without AI: the text of the file
_Q_RE = re.compile(r"^\s*(?:Question|Problème|Probleme|Exercice|Q)\s*(\d{1,2})\b[\s.):–-]*(.*)$", re.I)
_NUM_RE = re.compile(r"^\s*(\d{1,2})\s*[.)]\s+(\S.*)$")
_PART_RE = re.compile(r"^\s*\(?([a-h])\)\s*(.*)$|^\s*([a-h])\.\s+(.*)$")
_CHOICE_RE = re.compile(r"^\s*\(?([A-H])[).]\s+\S")
_PTS_RE = re.compile(r"[(\[]\s*(\d+(?:[.,]\d+)?)\s*(?:pts?|points?)\s*[)\]]|\b(\d+(?:[.,]\d+)?)\s*(?:pts?|points)\b", re.I)
_TOTAL_RE = re.compile(r"(?:total|/)\s*(\d{2,3})\s*(?:points?|pts?)?\b", re.I)
_TEX_ITEM = re.compile(r"\\(?:question|item|section\*?|subsection\*?)\b")


def _points_in(line: str) -> float | None:
    m = _PTS_RE.search(line)
    return CR.parse_number(m.group(1) or m.group(2)) if m else None


def outline_from_text(text: str) -> dict[str, Any]:
    """Questions (« Question 3 », « 3. ») with their parts (« a) ») and printed points, and the choices A), B)…"""
    qs: list[dict[str, Any]] = []
    total = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _Q_RE.match(line) or _NUM_RE.match(line)
        if m and (not qs or int(m.group(1)) != qs[-1]["number"]):
            title = re.sub(r"\s+", " ", m.group(2) or "")
            qs.append({"number": int(m.group(1)), "title": title[:80], "type": "developpement",
                       "points": _points_in(line), "n_choices": 0, "answer": "", "visuals": "", "parts": []})
            continue
        if not qs:
            t = _TOTAL_RE.search(line)
            if t and total is None and re.search(r"total|/\s*\d", line, re.I):
                total = CR.parse_number(t.group(1))
            continue
        q = qs[-1]
        pm = _PART_RE.match(line)
        if pm:
            key = pm.group(1) or pm.group(3)
            if key not in {p["key"] for p in q["parts"]}:
                q["parts"].append({"key": key, "label": re.sub(r"\s+", " ", pm.group(2) or pm.group(4) or "")[:120],
                                   "unit": "", "value": "", "points": _points_in(line)})
            continue
        if _CHOICE_RE.match(raw):
            q["n_choices"] += 1
        if "[Image" in line or "[Dessin" in line or "[Graphique" in line:
            q["visuals"] = (q["visuals"] + " ; " if q["visuals"] else "") + "figure dans l'énoncé"
    for q in qs:
        if q["n_choices"] >= 2 and not q["parts"]:
            q["type"] = "conceptuel"
    return {"total_points": total, "questions": qs}


# ------------------------------------------------------------------ merging and default points
def _num(x: Any) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    v = float(x) if isinstance(x, (int, float)) else CR.parse_number(x)
    return v if v is not None and 0 < v <= 1000 and math.isfinite(v) else None


def merge(reads: list[dict]) -> dict[str, Any]:
    """One outline from the pages: a question continued on the next page, or found again in the corrigé, is one
    question; what one page gives (points, a value, a letter) completes what another left empty."""
    qs: dict[int, dict[str, Any]] = {}
    total = None
    for r in reads:
        total = total or _num(r.get("total_points"))
        for q in r.get("questions") or []:
            if not isinstance(q, dict):
                continue
            try:
                n = int(q.get("number"))
            except (TypeError, ValueError):
                continue
            if n < 1 or n > CR.MAX_KEY_QUESTIONS:
                continue
            cur = qs.setdefault(n, {"number": n, "title": "", "type": "developpement", "points": None, "n_choices": 0,
                                    "answer": "", "visuals": [], "parts": {}})
            cur["title"] = cur["title"] or CR._txt(q.get("title"), 200)
            if q.get("type") == "conceptuel":
                cur["type"] = "conceptuel"
            cur["points"] = cur["points"] or _num(q.get("points"))
            try:
                cur["n_choices"] = max(cur["n_choices"], int(q.get("n_choices") or 0))
            except (TypeError, ValueError):
                pass
            a = CR._txt(q.get("answer"), 3).strip("() .").upper()
            if len(a) == 1 and a in CR._LETTERS and not cur["answer"]:
                cur["answer"] = a
            v = CR._txt(q.get("visuals"), 400)
            if v and v.lower() not in {"aucun", "aucune", "non", "none"} and v not in cur["visuals"]:
                cur["visuals"].append(v)
            for j, p in enumerate(q.get("parts") or []):
                if not isinstance(p, dict):
                    continue
                key = CR._txt(p.get("key"), 3).strip("() .").lower() or _KEYS[min(j, len(_KEYS) - 1)]
                if key not in _KEYS:
                    key = _KEYS[min(j, len(_KEYS) - 1)]
                part = cur["parts"].setdefault(key, {"key": key, "label": "", "unit": "", "value": "", "points": None})
                part["label"] = part["label"] or CR._txt(p.get("label"), 120)
                part["unit"] = part["unit"] or CR._txt(p.get("unit"), 30)
                val = CR._txt(p.get("value"), 60)
                if val and CR.parse_number(val) is not None and not part["value"]:
                    part["value"] = val
                part["points"] = part["points"] or _num(p.get("points"))
    out = []
    for n in sorted(qs):
        q = qs[n]
        q["parts"] = [q["parts"][k] for k in sorted(q["parts"], key=_KEYS.index)][:CR.MAX_KEY_PARTS]
        q["visuals"] = " ; ".join(q["visuals"])[:600]
        out.append(q)
    return {"total_points": total, "questions": out}


def _half(x: float) -> float:
    return round(x * 2) / 2


def _split(total: float, n: int) -> list[float]:
    """total in n shares of half points; the last share takes what rounding left."""
    if n <= 0:
        return []
    share = math.floor(total / n * 2) / 2 or total / n
    out = [share] * (n - 1)
    return out + [round(total - sum(out), 2)]


def default_points(outline: dict[str, Any]) -> list[dict[str, Any]]:
    """Points of every question and part: printed ones first, then the app's defaults, scaled to a printed total."""
    qs = [dict(q, parts=[dict(p) for p in q.get("parts") or []]) for q in outline.get("questions") or []]
    if not qs:
        return []
    dev = [q for q in qs if q["type"] != "conceptuel"]
    mcq = [q for q in qs if q["type"] == "conceptuel"]
    for q in dev:   # printed points of the parts make the question's points
        pp = [p.get("points") for p in q["parts"]]
        if pp and all(pp):
            q["points"] = q.get("points") or sum(pp)
    printed = [q for q in qs if q.get("points")]
    blank_mcq = [q for q in mcq if not q.get("points")]
    left = MCQ_SECTION - sum(q["points"] for q in mcq if q.get("points"))
    mcq_shares = (_split(left, len(blank_mcq)) if dev and left > 0 else [MCQ_ALONE] * len(blank_mcq))
    for q, v in zip(blank_mcq, mcq_shares):
        q["points"], q["defaulted"] = v, True
    for q in dev:
        if not q.get("points"):
            q["points"], q["defaulted"] = DEV_POINTS, True
    total = outline.get("total_points")
    if total and not printed:   # « /100 » printed but no points per question: the defaults are scaled to it
        f = total / sum(q["points"] for q in qs)
        for q in qs:
            q["points"] = _half(q["points"] * f) or q["points"] * f
    for q in dev:
        if not q["parts"]:
            q["parts"] = [{"key": "a", "label": "", "unit": "", "value": "", "points": None}]
        given = [p for p in q["parts"] if p.get("points")]
        if len(given) == len(q["parts"]) and abs(sum(p["points"] for p in given) - q["points"]) < 1e-6:
            continue
        if given and sum(p["points"] for p in given) < q["points"] and len(given) < len(q["parts"]):
            rest = [p for p in q["parts"] if not p.get("points")]
            for p, v in zip(rest, _split(q["points"] - sum(p["points"] for p in given), len(rest))):
                p["points"] = v
            continue
        for p, v in zip(q["parts"], _split(q["points"], len(q["parts"]))):
            p["points"] = v
    return qs


def to_key(questions: list[dict[str, Any]]) -> dict[str, Any]:
    """The barème in the editor's format (see correction.clean_key), checked."""
    out = []
    for q in questions:
        title = q.get("title") or ""
        if q["type"] == "conceptuel":
            n = max(2, min(len(CR._LETTERS), int(q.get("n_choices") or 4)))
            answer = q.get("answer") if q.get("answer") in CR._LETTERS[:n] else ""
            out.append({"title": title, "type": "conceptuel", "points": q["points"], "answer": answer or "A",
                        "answer_missing": not answer, "n_choices": n, "parts": [], "context": q.get("visuals") or ""})
            continue
        parts = []
        for p in q["parts"]:
            value = p.get("value") or ""
            label = p.get("label") or ""
            parts.append({"label": label, "value": value, "unit": p.get("unit") or "", "points": p["points"],
                          "criteria": "" if value else "À corriger selon votre corrigé",
                          "steps": []})
        out.append({"title": title, "type": "developpement", "points": sum(p["points"] for p in parts),
                    "answer": "", "n_choices": 0, "parts": parts, "context": q.get("visuals") or ""})
    key = CR.clean_key({"questions": out})
    for q, src in zip(key["questions"], out):   # what the teacher must still give: shown in the editor
        if src.get("answer_missing"):
            q["answer"] = ""
    return key


def draft(files: list[tuple[str, bytes]], settings: dict[str, Any] | None, progress: Any = None) -> dict[str, Any]:
    """{"key": the default barème, "notes": [...], "pages": n, "figures": n, "source": "ia" | "texte"}."""
    pages = pages_of(files, (settings or {}).get("dpi", 150))
    notes: list[str] = []
    outline: dict[str, Any] = {"total_points": None, "questions": []}
    source = "texte"
    if settings and settings.get("enabled"):
        ai = CR.Ollama(settings["url"], settings.get("timeout_s", 600))
        try:
            reads, notes = read_pages(ai, settings, pages, progress)
            outline = merge(reads)
            source = "ia"
        except CR.OllamaError as exc:   # the server is off: the text of the file still gives a barème
            notes.append(f"IA locale injoignable, barème tiré du texte du fichier (figures non examinées) : {exc}")
    if not outline["questions"]:   # no AI, or it saw no question: the printed numbering of the text
        outline = merge([outline_from_text("\n".join(p.text for p in pages))])
        if source == "ia":
            notes.append("L'IA n'a relevé aucune question : barème tiré du texte du fichier, à vérifier")
            source = "texte"
    if not outline["questions"]:
        raise CR.CorrectionError("Aucune question trouvée dans le fichier : entrez le barème à la main")
    qs = default_points(outline)
    key = to_key(qs)
    n_def = sum(1 for q in qs if q.get("defaulted"))
    if n_def:
        notes.append(f"Points par défaut pour {n_def} question{'s' if n_def > 1 else ''} sans points imprimés "
                     f"({_fmt(DEV_POINTS)} par question à développement, {_fmt(MCQ_SECTION)} pour les choix multiples"
                     + (f", ramenés au total de {_fmt(outline['total_points'])}" if outline.get("total_points") else "") + ")")
    missing = [i for i, q in enumerate(key["questions"], 1) if q["type"] == "conceptuel" and not q["answer"]]
    if missing:
        notes.append("Bonne réponse à choisir : question" + ("s " if len(missing) > 1 else " ")
                     + ", ".join(map(str, missing)))
    manual = sum(1 for q in key["questions"] for p in q["parts"] if p["value"] is None)
    if manual:
        notes.append(f"{manual} partie{'s' if manual > 1 else ''} sans réponse attendue : entrez la valeur de votre "
                     "corrigé pour une correction automatique, ou gardez le critère pour corriger à la main "
                     "(déposez aussi le corrigé pour qu'elles soient remplies)")
    with_visuals = sum(1 for q in key["questions"] if q.get("context"))
    return {"key": key, "notes": notes, "pages": len(pages), "figures": with_visuals, "source": source}


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:g}".replace(".", ",")
