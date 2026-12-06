"""Import a teacher's own documents (.pdf, .docx, .doc, .txt, .tex) as questions, a lab, an échéancier or a plan de
cours, with the help of an AI.

Three routes, one format:
  1. local AI: the app sends the document's text and the instructions to the Ollama server set in Paramètres;
  2. any AI: the app gives the instructions as a prompt to copy into ChatGPT, Claude, Copilot… with the document
     attached; the teacher pastes the answer back (always offered, even when a local AI is set);
  3. by hand: the same YAML format, written or adjusted in the text box.
Either way the answer is YAML, read here into drafts the teacher reviews before anything is saved. The AI can be
wrong: every imported question is marked « à vérifier ».
"""
from __future__ import annotations

import io
import os
import re
import subprocess
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import yaml

from . import labs as LB, plan_cours as PC, planner as PL
from .library import Library
from .model import NAME_RE, Question, QuestionError

KINDS = {
    "questions": "Questions",
    "labo": "Laboratoire",
    "echeancier": "Échéancier",
    "plan_de_cours": "Plan de cours",
}
EXTENSIONS = {".pdf", ".docx", ".doc", ".odt", ".txt", ".tex", ".md"}
MAX_TEXT = 60_000   # characters of the document sent to the local AI


class ImportError_(ValueError):
    pass


# ------------------------------------------------------------------ text of a document
def extract_text(name: str, data: bytes) -> str:
    ext = Path(name).suffix.lower()
    if ext not in EXTENSIONS:
        raise ImportError_(f"Format non pris en charge : {ext or name} ({', '.join(sorted(EXTENSIONS))})")
    if ext in {".txt", ".tex", ".md"}:
        return data.decode("utf-8", "replace")
    if ext == ".pdf":
        from pypdf import PdfReader
        try:
            pages = [(p.extract_text() or "").strip() for p in PdfReader(io.BytesIO(data)).pages[:80]]
        except Exception as exc:  # noqa: BLE001
            raise ImportError_(f"PDF illisible : {exc}") from exc
        text = "\n\n".join(pages).strip()
        if len(text) < 40 * max(1, len(pages)):
            raise ImportError_("Ce PDF semble numérisé (des images, pas de texte) : utilisez « Avec une autre IA » "
                               "et joignez-y le fichier.")
        return text
    if ext == ".docx":
        return _docx_text(data)
    return _office_text(name, data)   # .doc, .odt


MAX_DOCX_XML = 200 * 1024 * 1024
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def _docx_text(data: bytes) -> str:
    """Paragraphs of a Word document, numbered lists and equations (as their plain text) included."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if z.getinfo("word/document.xml").file_size > MAX_DOCX_XML:   # zip bomb
                raise ImportError_("Document Word trop gros une fois décompressé.")
            root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise ImportError_(f"Document Word illisible : {exc}") from exc
    out: list[str] = []
    for p in root.iter(f"{_W}p"):
        parts: list[str] = []
        for el in p.iter():
            if el.tag in (f"{_W}t", f"{_M}t") and el.text:
                parts.append(el.text)
            elif el.tag == f"{_W}tab":
                parts.append("\t")
            elif el.tag == f"{_W}br":
                parts.append("\n")
        line = "".join(parts).strip()
        if p.find(f"{_W}pPr/{_W}numPr") is not None and line:
            line = "- " + line
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _office_text(name: str, data: bytes) -> str:
    """Old Word (.doc) and OpenDocument: LibreOffice turns them into text (in the isolated service on a server with
    accounts, see sandbox.py)."""
    from . import sandbox
    from .slides import SlidesError, convert_locally, find_converter
    ext = Path(name).suffix.lower()
    if sandbox.url():
        try:
            return sandbox.post("/convert", data, ctype="application/octet-stream", timeout=180,
                                params={"ext": ext, "to": "txt"}).decode("utf-8", "replace")
        except sandbox.SandboxError as exc:
            raise ImportError_(f"Conversion impossible : {exc}") from None
    if not sandbox.local_allowed() or not find_converter():
        raise ImportError_(f"Pour lire un fichier {ext}, enregistrez-le en .docx ou en .pdf"
                           + ("." if not sandbox.local_allowed() else " (ou installez LibreOffice)."))
    with tempfile.TemporaryDirectory(prefix="examgen-import-") as tmp:
        src = Path(tmp) / ("in" + ext)
        src.write_bytes(data)
        try:
            return convert_locally(src, Path(tmp) / "out.txt", to="txt").read_text(encoding="utf-8", errors="replace")
        except SlidesError:
            raise ImportError_("Conversion impossible : enregistrez le fichier en .docx ou en .pdf.") from None


# ------------------------------------------------------------------ the prompt
_COMMON = """Tu convertis un document d'enseignant (cégep, Québec) pour l'application CourseGen.
Réponds UNIQUEMENT avec un bloc ```yaml … ```, sans autre texte.
Règles YAML : chaque texte en LaTeX s'écrit en bloc littéral (`|`) pour garder les barres obliques inverses ;
garde le français du document ; n'invente rien qui n'est pas dans le document : laisse un champ vide plutôt
que de deviner."""

_FORMATS = {
    "questions": """Format attendu (une entrée par question du document) :
```yaml
questions:
  - title: Pendule sur la Lune          # titre court
    topic: {topic_hint}
    subtopic: Pendule simple            # facultatif
    type: developpement                 # developpement (problème) ou conceptuel (choix multiple)
    points: 20
    time_min: 15                        # temps estimé pour un élève
    difficulty: 3                       # 1 à 5
    body: |
      Un pendule de \\qty{{\\v{{L}}}}{{m}} oscille sur la Lune. Trouvez :
      \\begin{{enumerate}}[label=\\alph*)]
          \\item sa période ;
          \\item sa fréquence.
      \\end{{enumerate}}
    variables:                          # facultatif : les valeurs qui peuvent changer d'une version à l'autre
      L: {{min: 0.5, max: 2.0, step: 0.1, unit: m, label: Longueur}}
    solution: |                         # solution rédigée en LaTeX, si le document en a une
      ...
  - title: Ce que transporte une onde
    topic: Ondes
    type: conceptuel
    points: 4
    time_min: 4
    difficulty: 1
    body: |
      Que transporte une onde à la surface de l'eau ?
    choices: [De l'eau, De l'eau et de l'énergie, De l'énergie sans déplacement net de l'eau]
    answer: C                           # lettre de la bonne réponse
    explanation: |
      ...
```
LaTeX : \\qty{{valeur}}{{unité}} pour une valeur et son unité (siunitx), $...$ pour les maths.
Une valeur numérique de l'énoncé peut devenir une variable \\v{{nom}} (lettres et chiffres, sans accent) décrite
sous `variables` avec min, max, step et unit ; si tu n'es pas certain, laisse la valeur écrite telle quelle.
N'écris pas d'espace pour répondre (pas de \\vfill ni de lignes) : l'application l'ajoute.""",
    "labo": """Format attendu (un seul laboratoire) :
```yaml
lab:
  title: Oscillations d'un pendule
  duration_h: 2                         # durée de la séance de labo, en heures
  body: |
    \\section*{{But}}
    ...
    \\section*{{Manipulations}}
    \\begin{{enumerate}}
      \\item ...
    \\end{{enumerate}}
  grid:                                 # grille d'évaluation, si le document en a une
    - {{criterion: Tableau des mesures avec incertitudes, points: 4}}
    - {{criterion: Analyse graphique, points: 6}}
```""",
    "echeancier": """Format attendu (l'échéancier d'une session : l'horaire de la semaine et les séances dans l'ordre) :
```yaml
echeancier:
  title: Échéancier — Automne 2026
  meetings:                             # périodes de la semaine ; kind = labo pour un local de labo
    - {{day: lundi, kind: theorie, hours: 2, room: B-202}}
    - {{day: jeudi, kind: labo, hours: 3, room: D-324}}
  sessions:                             # une entrée par séance, dans l'ordre du document
    - kind: theorie                     # theorie, labo (séance en local de labo) ou final
      topics: [Présentation du cours, "Section 1.1 : les MHS"]
    - kind: labo
      activity: "Laboratoire 1 : pendule simple"
    - kind: theorie
      activity: Examen 1
      exam: 1                           # numéro de l'examen, s'il y en a un à cette séance
```
Ne mets pas de dates : l'application date les séances d'après le calendrier de la session.""",
    "plan_de_cours": """Format attendu (les renseignements du plan de cours) :
```yaml
plan_de_cours:
  program: Sciences de la nature (200.B0)
  ponderation: 3-2-3
  credits: 2,66 unités
  prerequisites: ...
  description: |
    ...
  competency:
    code: 00UT
    statement: Analyser différentes situations ...
    elements:
      - {{id: "1", text: ...}}
  evaluations:
    - {{label: Examen 1, weight: 20, when: semaine 6}}
    - {{label: Rapports de laboratoire, weight: 25}}
  materials: |
    Manuel : ...
  contacts:
    - {{name: ..., office: ..., email: ..., availability: ...}}
  policies:
    - {{title: Remise des travaux en retard, text: ...}}
```""",
}


def build_prompt(kind: str, *, course: str = "", topics: list[str] | None = None, text: str | None = None) -> str:
    """The instructions for the AI. With `text`, the document is inside the prompt (local AI, or a copy with the
    text pasted); without it, the teacher attaches the file to their own AI."""
    if kind not in KINDS:
        raise ImportError_(f"Type d'import inconnu : {kind}")
    hint = ("MHS                           # un de ces thèmes du cours : " + ", ".join(topics[:40])) if topics else \
        "MHS                           # le thème (chapitre) de la question"
    parts = [_COMMON, _FORMATS[kind].format(topic_hint=hint)]
    if course:
        parts.append(f"Cours : {course}.")
    if text is not None:
        parts.append("Document à convertir :\n<<<\n" + text[:MAX_TEXT] + "\n>>>")
    else:
        parts.append("Le document à convertir est joint à ce message.")
    return "\n\n".join(parts)


# ------------------------------------------------------------------ reading the answer
def parse_reply(text: str) -> dict[str, Any]:
    """The AI's YAML (or JSON), even wrapped in ``` fences or preceded by a sentence."""
    t = (text or "").strip()
    m = re.search(r"```(?:ya?ml|json)?\s*\n(.*?)```", t, re.S)
    if m:
        t = m.group(1)
    else:
        start = re.search(r"^(questions|lab|echeancier|plan_de_cours)\s*:", t, re.M)
        if start:
            t = t[start.start():]
    try:
        data = yaml.safe_load(t)
    except yaml.YAMLError as exc:
        raise ImportError_(f"Réponse illisible (YAML attendu) : {str(exc).splitlines()[0]}") from exc
    if isinstance(data, list):
        data = {"questions": data}
    if not isinstance(data, dict):
        raise ImportError_("Réponse illisible : le format attendu commence par « questions: », « lab: », "
                           "« echeancier: » ou « plan_de_cours: ».")
    return data


def slug(text: str, fallback: str = "question") -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:48]
    return t or fallback


def _num(v: Any, default: float) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default


def question_drafts(L: Library, course: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """One draft per question: the payload the question editor saves, its problems, or why it was skipped."""
    raw = data.get("questions")
    if not isinstance(raw, list) or not raw:
        raise ImportError_("Aucune question dans la réponse (une liste « questions: » est attendue).")
    taken = {q.id for q in L.questions(course)}
    out = []
    for i, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            out.append({"index": i, "error": "Entrée illisible"})
            continue
        qtype = "conceptuel" if str(item.get("type") or "").lower().startswith("concept") or item.get("choices") else "developpement"
        topic = slug(item.get("topic") or "", "Importees")
        name = slug(item.get("name") or item.get("title") or f"question_{i}")
        base, n = name, 1
        while f"{course}/{topic}/{name}" in taken:
            n += 1
            name = f"{base}_{n}"
        taken.add(f"{course}/{topic}/{name}")
        body = str(item.get("body") or item.get("enonce") or "").strip()
        meta: dict[str, Any] = {
            "title": str(item.get("title") or name.replace("_", " ")).strip(),
            "subtopic": str(item.get("subtopic") or "").strip(),
            "type": qtype,
            "points": _num(item.get("points"), 4 if qtype == "conceptuel" else 20),
            "time_min": _num(item.get("time_min"), 4 if qtype == "conceptuel" else 15),
            "difficulty": int(min(5, max(1, _num(item.get("difficulty"), 3)))),
            "tags": ["importée"],
            "needs_review": True,
        }
        variables = item.get("variables")
        if isinstance(variables, dict) and variables:
            meta["variables"] = {str(k): (v if isinstance(v, dict) else {"values": [v]}) for k, v in variables.items()}
        if qtype == "conceptuel":
            choices = [str(c).strip() for c in item.get("choices") or [] if str(c).strip()]
            meta["choices"] = choices
            meta["answer"] = str(item.get("answer") or "").strip().upper()[:1]
            if item.get("explanation"):
                meta["explanation"] = str(item["explanation"]).strip()
            if choices and r"\choices" not in body:
                body += "\n\n\\choices"
        sol = str(item.get("solution") or "").strip()
        meta["solution"] = {"mode": "manual", "file": f"{name}.sol.tex"} if sol else {"mode": "none"}
        payload = {"course": course, "topic": topic, "name": name, "meta": meta, "body": body + "\n", "solution_tex": sol}
        draft: dict[str, Any] = {"index": i, "id": f"{course}/{topic}/{name}", "title": meta["title"], "type": qtype,
                                 "topic": topic, "payload": payload}
        try:
            if not NAME_RE.match(topic) or not NAME_RE.match(name):
                raise QuestionError("nom invalide")
            q = Question.from_dict(draft["id"], meta, payload["body"], solution_tex=sol)
            draft["problems"] = q.problems()
        except (QuestionError, ValueError, TypeError) as exc:
            draft["error"] = str(exc)
        out.append(draft)
    return out


def save_questions(L: Library, drafts: list[dict[str, Any]], author: str = "") -> list[str]:
    saved = []
    for d in drafts:
        p = d.get("payload") or d
        qid = f"{p['course']}/{p['topic']}/{p['name']}"
        if not all(NAME_RE.match(x or "") for x in (p.get("course"), p.get("topic"), p.get("name"))):
            raise ImportError_(f"Nom invalide : {qid}")
        q = Question.from_dict(qid, p.get("meta") or {}, p.get("body") or "", solution_tex=p.get("solution_tex") or "")
        q.extra["needs_review"] = True
        L.save_question(q, author=author)
        saved.append(qid)
    return saved


def lab_draft(course: str, data: dict[str, Any]) -> dict[str, Any]:
    raw = data.get("lab") or data.get("labo")
    if not isinstance(raw, dict):
        raise ImportError_("Aucun laboratoire dans la réponse (« lab: » est attendu).")
    title = str(raw.get("title") or "Laboratoire importé").strip()
    meta: dict[str, Any] = {"title": title, "tags": ["importé"]}
    if raw.get("duration_h") not in (None, ""):
        meta["duration_h"] = _num(raw.get("duration_h"), 0) or None
    grid = [g for g in raw.get("grid") or [] if isinstance(g, dict) and g.get("criterion")]
    if grid:
        meta["grille"] = {"criteria": grid}
    lab = LB.Lab.from_dict(course, slug(title, "labo").lower(), meta, str(raw.get("body") or "").strip() + "\n")
    return {"name": lab.name, "title": lab.title, "duration_h": lab.duration_h, "meta": lab.meta_dict(), "body": lab.body,
            "grid_total": lab.grid_total or None}


def plan_draft(course: str, name: str, calendar: str, data: dict[str, Any]) -> PL.CoursePlan:
    raw = data.get("echeancier")
    if not isinstance(raw, dict):
        raise ImportError_("Aucun échéancier dans la réponse (« echeancier: » est attendu).")
    sessions = []
    for s in raw.get("sessions") or []:
        if not isinstance(s, dict):
            continue
        s = {k: v for k, v in s.items() if k in {"kind", "topics", "activity", "exam", "note", "due"}}
        sessions.append(s)
    d = {"calendar": calendar, "title": str(raw.get("title") or "").strip(), "placement": "ordre",
         "meetings": [m for m in raw.get("meetings") or [] if isinstance(m, dict)], "sessions": sessions}
    return PL.CoursePlan.from_dict(course, name, d)


def course_info_draft(course: str, data: dict[str, Any], current: PC.CourseInfo | None = None) -> PC.CourseInfo:
    """The imported fields over the current plan de cours: what the document does not give stays as it was."""
    raw = data.get("plan_de_cours") or data.get("plan")
    if not isinstance(raw, dict):
        raise ImportError_("Aucun plan de cours dans la réponse (« plan_de_cours: » est attendu).")
    base = current.to_dict() if current is not None else {}
    merged = {**base, **{k: v for k, v in raw.items() if v not in (None, "", [], {})}}
    return PC.CourseInfo.from_dict(course, merged)
