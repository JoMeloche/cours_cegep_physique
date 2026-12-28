"""Correction assistée: read student copies with a local AI (Ollama), grade final answers against the
answer key of their version, draft lab-report comments against the lab's grid, and let the teacher confirm.

The feature stays off until an Ollama address is set (Paramètres, or EXAMGEN_OLLAMA_URL on a server).

Who decides what:
- the AI only *reads*: it transcribes the student's final answers (value, unit, letter) from a scan or a PDF,
  and it drafts comments for lab reports. While reading it never sees the expected answers, so it cannot
  "agree" with them.
- once a copy is graded, it also drafts a short comment for each exam part that lost points (copy_notes.py).
- the grade of an exam question is computed here, deterministically: the value read is compared to the
  answer computed for that student's version, with a tolerance.
- the teacher confirms every copy. Their corrections are kept (outside the bank, never in git) as examples for
  a later fine-tuning of the models (docs/correction_ia.md).

Everything lives in <library>/.correction/: the uploaded copies, the page images, the results and the
training examples. Deleting a correction deletes its copies.
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
import re
import shutil
import threading
import unicodedata
import urllib.error
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import copy_notes as CN, copy_view as CV, csvsafe, visuals as VS

DEFAULTS: dict[str, Any] = {
    "url": "",                         # http://localhost:11434 ; empty = feature off
    # Qwen 3.5 reads images and text in one model: the same name in both fields means no model swap in the
    # GPU between a scan and a comment. Existing libraries keep the Qwen 2.5 pair saved in their config.yaml.
    "vision_model": "qwen3.5:9b",      # reads scans: handwriting, equations, tables
    "text_model": "qwen3.5:9b",        # lab-report comments, typed PDFs, imports, simulations
    "tolerance_pct": 2.0,              # a final answer within 2 % of the key is right
    "min_confidence": 0.7,             # below this, the read is flagged for the teacher
    "timeout_s": 600,
    "dpi": 150,                        # page rendering for the vision model
}
ENV_URL = "EXAMGEN_OLLAMA_URL"
MAX_PAGES = 30                         # per copy
EXAM_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
LAB_EXT = EXAM_EXT | {".xlsx", ".xlsm", ".csv", ".txt"}
_ID_RE = re.compile(r"^[a-f0-9]{12}$")


class CorrectionError(ValueError):
    pass


class OllamaError(RuntimeError):
    pass


class OllamaLoop(OllamaError):
    """The model repeated the same token without end and Ollama stopped it (HTTP 500, « token repeat limit reached »)."""


# The first try is at temperature 0 (the most faithful reading). A model caught in a loop would fall into the same one
# if asked the same way: each new try leaves it more freedom. The penalties stay light, a number has repeated digits.
LOOP_RETRIES = ({"temperature": 0.3, "repeat_penalty": 1.05},
                {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "repeat_penalty": 1.1})


_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)


def strip_thinking(text: str) -> str:
    """The answer without a reasoning block (Qwen3+, DeepSeek-R1...) that an older Ollama leaves in the content."""
    t = _THINK_RE.sub("", text)
    if "</think>" in t:            # an opening tag eaten by the chat template
        t = t.split("</think>", 1)[1]
    if t.lstrip().startswith("<think>"):   # cut off while still thinking: nothing usable
        return ""
    return t.strip()


# ------------------------------------------------------------------ settings
def settings(cfg: dict[str, Any] | None, *, restricted: bool = False) -> dict[str, Any]:
    """The correction settings. On a shared server (restricted) the address comes from the server only:
    a teacher must not make the server call any address they like."""
    s = {**DEFAULTS, **((cfg or {}).get("correction") or {})}
    env = os.environ.get(ENV_URL, "").strip()
    if restricted or env:
        s["url"] = env
    s["url"] = normalize_url(s.get("url") or "")
    s["locked"] = bool(restricted or env)
    for k in ("tolerance_pct", "min_confidence", "timeout_s", "dpi"):
        try:
            s[k] = float(s[k])
        except (TypeError, ValueError):
            s[k] = DEFAULTS[k]
    s["enabled"] = bool(s["url"])
    return s


def normalize_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if not url:
        return ""
    if not re.match(r"^https?://", url):
        url = "http://" + url
    if not re.match(r"^https?://[A-Za-z0-9.\-\[\]:]+(/[\w.\-/]*)?$", url):
        raise CorrectionError(f"Adresse du serveur Ollama invalide : {url}")
    return url


# ------------------------------------------------------------------ Ollama client
class Ollama:
    """The two calls the app needs from an Ollama server, with the standard library only."""

    def __init__(self, url: str, timeout: float = 600):
        self.url = normalize_url(url)
        self.timeout = timeout

    def _call(self, method: str, path: str, body: dict | None = None, timeout: float | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        rq = urllib.request.Request(self.url + path, data=data, method=method,
                                    headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(rq, timeout=timeout or self.timeout) as r:  # noqa: S310 - teacher's own server
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            if exc.code == 404 and "model" in detail:
                raise OllamaError(f"Modèle absent du serveur Ollama ({detail}). Faites « ollama pull <modèle> ».") from exc
            if "repeat limit" in detail.lower():
                raise OllamaLoop(f"Ollama a arrêté le modèle, qui se répétait sans fin ({detail})") from exc
            raise OllamaError(f"Ollama a répondu {exc.code} : {detail}") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            raise OllamaError(f"Serveur Ollama injoignable à {self.url} : {getattr(exc, 'reason', exc)}") from exc

    def models(self) -> list[str]:
        return sorted(m.get("name", "") for m in self._call("GET", "/api/tags", timeout=5).get("models") or [])

    def _reply(self, body: dict[str, Any]) -> dict:
        try:
            return self._call("POST", "/api/chat", body)
        except OllamaError as exc:
            if "think" not in body or "think" not in str(exc).lower():
                raise
            body.pop("think")          # a model (or an Ollama) that knows nothing of thinking
            return self._call("POST", "/api/chat", body)

    def chat(self, model: str, prompt: str, *, system: str = "", images: list[bytes] | None = None,
             schema: dict | None = None, num_ctx: int = 16384) -> Any:
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        user: dict[str, Any] = {"role": "user", "content": prompt}
        if images:
            user["images"] = [base64.b64encode(b).decode() for b in images]
        msgs.append(user)
        # think=False: a reasoning model (Qwen3, Qwen3.5...) answers directly. Reading a copy or writing YAML gains
        # little from it, and the reasoning would take minutes and most of the context before the JSON.
        body: dict[str, Any] = {"model": model, "messages": msgs, "stream": False, "think": False,
                                "options": {"temperature": 0, "num_ctx": num_ctx}}
        if schema:
            body["format"] = schema
        try:
            reply = self._reply(body)
        except OllamaLoop:
            for extra in LOOP_RETRIES:
                body["options"] = {**body["options"], **extra}
                try:
                    reply = self._reply(body)
                    break
                except OllamaLoop:
                    continue
            else:
                raise OllamaLoop(f"Le modèle {model} se répète sans fin, même après {len(LOOP_RETRIES) + 1} essais. "
                                 "Mettez Ollama à jour ou choisissez un autre modèle dans Paramètres.") from None
        content = strip_thinking((reply.get("message") or {}).get("content") or "")
        if not schema:
            return content
        return parse_json(content)


UNREAD_TEXT = ("[Page non lue par l'IA : son contenu est inconnu, ne pénalise pas l'étudiant "
               "pour ce qui pourrait s'y trouver]")
UNREAD_FIGURES = ("[Figures et graphiques de cette page non lus par l'IA : ne pénalise pas l'étudiant pour ce qui "
                  "pourrait s'y trouver]")


def parse_json(text: str) -> Any:
    """The model's JSON, even wrapped in ```json fences or followed by a remark."""
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except ValueError:
        start = min([i for i in (t.find("{"), t.find("[")) if i >= 0] or [-1])
        if start >= 0:
            end = max(t.rfind("}"), t.rfind("]"))
            try:
                return json.loads(t[start:end + 1])
            except ValueError:
                pass
    raise OllamaError("Réponse du modèle illisible (JSON attendu)")


# ------------------------------------------------------------------ numbers and units
_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


def parse_number(raw: Any) -> float | None:
    """« 3,2 × 10^4 », « 3.2e4 », « -1 250,5 », « 3,2·10⁻³ » -> float. None when no number is there."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw) if math.isfinite(raw) else None
    s = str(raw).strip().translate(_SUP)
    if not s:
        return None
    s = s.replace("−", "-").replace("–", "-").replace("\u202f", " ").replace("\xa0", " ")
    s = re.sub(r"\\(?:times|cdot)", "×", s)
    s = s.replace("{", "").replace("}", "").replace("$", "")
    m = re.match(r"^\s*([-+]?\s*[\d\s]*[.,]?\d+(?:[.,]\d+)?)\s*(?:(?:[×xX*·]\s*10\s*\^?\s*\(?([-+]?\d+)\)?)|(?:[eE]\s*([-+]?\d+)))?", s)
    if not m:
        return None
    mant = m.group(1).replace(" ", "")
    if mant.count(",") == 1 and mant.count(".") == 0:
        mant = mant.replace(",", ".")
    elif mant.count(",") and mant.count("."):
        mant = mant.replace(",", "")   # 1,250.5
    try:
        v = float(mant)
    except ValueError:
        return None
    exp = m.group(2) or m.group(3)
    if exp:
        v *= 10 ** int(exp)
    return v if math.isfinite(v) else None


def norm_unit(u: str) -> str:
    u = unicodedata.normalize("NFKC", str(u or "")).translate(_SUP)
    u = re.sub(r"\\(?:mathrm|text|si|unit)\s*", "", u)
    u = re.sub(r"[\s{}$\\]", "", u)
    u = u.replace("·", ".").replace("*", ".").replace("^", "").replace("°", "deg").replace("µ", "u").replace("μ", "u")
    u = u.replace("ohm", "Ω").replace("Ohm", "Ω")
    return u


def compare(student: float | None, expected: float, tol_pct: float) -> bool:
    if student is None or expected is None or not math.isfinite(expected):
        return False
    tol = abs(expected) * tol_pct / 100
    return abs(student - expected) <= max(tol, 1e-12)


def _power_of_ten_off(student: float | None, expected: float) -> int | None:
    """3 when the student's value is 1000 × the key (a unit prefix forgotten), else None."""
    if not student or not expected:
        return None
    r = abs(student / expected)
    for k in (-9, -6, -3, -2, 2, 3, 6, 9):
        if abs(r / 10 ** k - 1) < 0.03:
            return k
    return None


# ------------------------------------------------------------------ démarche (partial points)
# A right final answer earns all the points of its part. A wrong or missing one earns the points of the steps of
# the démarche the AI saw done correctly on the copy (the teacher checks them). Without a démarche in the barème,
# a numeric part gets a generic one so partial points work on every exam.
MAX_STEPS = 8
DEFAULT_STEPS = (("Données initiales, bonnes équations ou schéma cohérent (compréhension adéquate du problème)", 0.4),
                 ("Démarche et utilisation correcte des équations", 0.4))


def _half_down(x: float) -> float:
    return math.floor(x * 2 + 1e-9) / 2


def default_steps(points: float) -> list[dict]:
    """The generic démarche of a part worth `points`: 40 % for the understanding (data, equations, diagram), 40 % for
    the development (half points, rounded down); the rest (20 %) only for the right final answer and its interpretation. None for a part under one point."""
    if points < 1:
        return []
    return [{"text": t, "points": _half_down(points * f)} for t, f in DEFAULT_STEPS if _half_down(points * f) > 0]


_NOTE_STEP_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*pts?\b\.?\s*(?:pour\s+)?([^,;+\n]+)", re.I)


def steps_from_note(note: str, points: float) -> list[dict]:
    """« 2 pts schéma, 3 pts équation, 1 pt unité » (criteria of a bank barème) -> steps, when they add up."""
    out = []
    for m in _NOTE_STEP_RE.finditer(note or ""):
        text = re.sub(r"\s+", " ", m.group(2)).strip(" .:-")
        v = parse_number(m.group(1))
        if text and v is not None and v > 0:
            out.append({"text": text[:200], "points": v})
    if not out or len(out) > MAX_STEPS or sum(x["points"] for x in out) > points + 1e-9:
        return []
    return out


def _steps_of(item, points: float, numeric: bool) -> tuple[list[dict], bool]:
    """(steps, generic?) of a part from its barème line (GradeItem or None)."""
    if item is not None and item.steps:
        return [dict(x) for x in item.steps], False
    if item is not None and item.note:
        st = steps_from_note(item.note, points)
        if st:
            return st, False
    return (default_steps(points), True) if numeric else ([], False)


# ------------------------------------------------------------------ answer key from an exported exam
@dataclass
class PartKey:
    key: str                 # "a", "b", … ; "" for a conceptual question
    label: str
    value: float | None      # None for a conceptual question
    unit: str
    points: float
    sigfigs: int = 3
    criteria: str = ""       # what the teacher looks for, when there is no number to compare (barème saisi)
    steps: list[dict] = field(default_factory=list)   # the démarche: [{"text", "points"}] for partial points
    default_steps: bool = False                          # True: the app's generic démarche (none in the barème)


@dataclass
class QuestionKey:
    number: int              # 1, 2, … in the order of the copy
    question_id: str
    title: str
    type: str                # developpement | conceptuel
    points: float
    section: int
    parts: list[PartKey] = field(default_factory=list)
    answer: str = ""         # letter of a conceptual question for this version
    n_choices: int = 0


def exam_key(lib, record: dict[str, Any]) -> dict[int, list[QuestionKey]]:
    """{version number: [QuestionKey]} from an export's record.json (answers saved at export time first;
    computed again when the record has none)."""
    from .generate import scaled_bareme
    from .solve import solve_parts
    out: dict[int, list[QuestionKey]] = {}
    for v in record.get("versions") or []:
        qs: list[QuestionKey] = []
        for i, item in enumerate(v.get("placed") or [], start=1):
            try:
                q = lib.get(item["question_id"])
            except KeyError:
                q = None
            points = float(item.get("points") or 0)
            qtype = item.get("type") or (q.type if q else "developpement")
            qk = QuestionKey(i, item["question_id"], item.get("title") or (q.title if q else item["question_id"]),
                             qtype, points, int(item.get("section") or 0))
            if qtype == "conceptuel":
                qk.answer = str(item.get("answer") or (q.answer if q else "") or "").strip().upper()
                qk.n_choices = len(q.choices) if q and q.choices else 0
                qk.parts = [PartKey("", "Choix de réponse", None, "", points)]
                qs.append(qk)
                continue
            answers = item.get("answers") or {}
            if not answers and q is not None and q.parts:
                try:
                    answers = {r.key: {"name": r.name, "value": r.value, "unit": r.unit}
                               for r in solve_parts(q, item.get("values") or {}, with_latex=False)}
                except Exception:  # noqa: BLE001 - a question without a computable key is graded by hand
                    answers = {}
            meta = {p.key: p for p in (q.parts if q else [])}
            keys = list(answers) or list(meta)
            bareme = {b.part.strip().lower().rstrip(")"): b for b in (scaled_bareme(q, points) if q else [])}
            share = points / len(keys) if keys else points
            for k in keys:
                a = answers.get(k) or {}
                pm = meta.get(k)
                item = bareme.get(k.lower())
                pts = float(item.points if item is not None else share)
                value = float(a["value"]) if a.get("value") is not None else None
                steps, generic = _steps_of(item, pts, value is not None)
                qk.parts.append(PartKey(
                    k, (pm.label or pm.find) if pm else str(a.get("name") or k), value,
                    str(a.get("unit") or (pm.unit if pm else "")), pts, pm.sigfigs if pm else 3,
                    steps=steps, default_steps=generic))
            if not qk.parts:   # no computed answer: one line for the teacher to grade
                qk.parts = [PartKey("", "Correction manuelle", None, "", points)]
            qs.append(qk)
        out[int(v.get("number") or len(out) + 1)] = qs
    return out


# ------------------------------------------------------------------ the reprise, next to the regular versions
# A reprise has its own record, its own questions and its own key, and its versions are numbered from 1 too. In a
# correction its versions are 101, 102…, so that one correction can hold both.
MAKEUP_BASE = 100


def makeup_key(lib, record: dict[str, Any]) -> dict[int, list[QuestionKey]]:
    """exam_key of a reprise, with its versions numbered 101, 102…"""
    return {MAKEUP_BASE + n: qs for n, qs in exam_key(lib, record).items()}


def is_makeup(version: Any) -> bool:
    return isinstance(version, int) and version > MAKEUP_BASE


def version_name(version: int, label: str = "Version") -> str:
    """« Version 2 », « Reprise », « Reprise 2 »: as printed on the copy."""
    if not is_makeup(version):
        return f"{label} {version}"
    n = version - MAKEUP_BASE
    return "Reprise" + (f" {n}" if n > 1 else "")


# ------------------------------------------------------------------ answer key typed by the teacher
# For an exam made outside the app: the teacher types the barème (questions, parts, expected answers, points)
# and imports only the students' copies. Same reading, same grading, same review as a generated exam.
MAX_KEY_QUESTIONS = 80
MAX_KEY_PARTS = 15
_LETTERS = "ABCDEFGH"


def _txt(x: Any, n: int) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip()[:n]


def _pts(x: Any, where: str) -> float:
    v = parse_number(x) if not isinstance(x, (int, float)) or isinstance(x, bool) else float(x)
    if v is None or v < 0 or v > 1000:
        raise CorrectionError(f"{where} : points invalides")
    return round(v, 2)


def clean_key(spec: Any) -> dict[str, Any]:
    """The barème as the teacher typed it, checked and normalized (stored in the job, edited again later).

    {"questions": [{"title", "type": "developpement"|"conceptuel", "points", "answer", "n_choices",
                    "context" (figures and data the question relies on, for the teacher),
                    "parts": [{"label", "value", "unit", "points", "criteria"}]}]}
    A part with a value is graded automatically (tolerance); a part with only a criterion is graded by hand."""
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except ValueError as exc:
            raise CorrectionError("Barème illisible") from exc
    raw = (spec or {}).get("questions") if isinstance(spec, dict) else None
    if not isinstance(raw, list) or not raw:
        raise CorrectionError("Le barème doit contenir au moins une question")
    if len(raw) > MAX_KEY_QUESTIONS:
        raise CorrectionError(f"Au plus {MAX_KEY_QUESTIONS} questions")
    out = []
    for i, q in enumerate(raw, start=1):
        if not isinstance(q, dict):
            raise CorrectionError(f"Question {i} illisible")
        qtype = "conceptuel" if q.get("type") == "conceptuel" else "developpement"
        title = _txt(q.get("title"), 200)
        if qtype == "conceptuel":
            n = int(parse_number(q.get("n_choices")) or 4)
            n = max(2, min(len(_LETTERS), n))
            answer = _txt(q.get("answer"), 1).upper()
            if answer not in _LETTERS[:n]:
                raise CorrectionError(f"Question {i} : choisissez la bonne réponse (A à {_LETTERS[n - 1]})")
            out.append({"title": title, "type": qtype, "points": _pts(q.get("points"), f"Question {i}"),
                        "answer": answer, "n_choices": n, "parts": [], "context": _txt(q.get("context"), 600)})
            continue
        parts_in = q.get("parts") or []
        if not isinstance(parts_in, list) or not parts_in:
            raise CorrectionError(f"Question {i} : ajoutez au moins une partie")
        if len(parts_in) > MAX_KEY_PARTS:
            raise CorrectionError(f"Question {i} : au plus {MAX_KEY_PARTS} parties")
        parts = []
        for j, p in enumerate(parts_in):
            key = "abcdefghijklmno"[j]
            where = f"Question {i} {key})"
            p = p if isinstance(p, dict) else {}
            value_txt = _txt(p.get("value"), 60)
            value = parse_number(value_txt) if value_txt else None
            if value_txt and value is None:
                raise CorrectionError(f"{where} : la réponse attendue n'est pas un nombre (utilisez le critère)")
            criteria = _txt(p.get("criteria"), 500)
            if value is None and not criteria:
                raise CorrectionError(f"{where} : entrez la réponse attendue ou un critère de correction")
            points = _pts(p.get("points"), where)
            steps_in = p.get("steps") or []
            if not isinstance(steps_in, list):
                raise CorrectionError(f"{where} : démarche illisible")
            steps = []
            for n, st in enumerate(steps_in, start=1):
                st = st if isinstance(st, dict) else {}
                text = _txt(st.get("text"), 200)
                if not text:
                    continue
                steps.append({"text": text, "points": _pts(st.get("points"), f"{where} étape {n}")})
            if len(steps) > MAX_STEPS:
                raise CorrectionError(f"{where} : au plus {MAX_STEPS} étapes de démarche")
            if sum(st["points"] for st in steps) > points + 1e-9:
                raise CorrectionError(f"{where} : les étapes de la démarche valent plus que la partie")
            parts.append({"key": key, "label": _txt(p.get("label"), 120), "value": value,
                          "unit": _txt(p.get("unit"), 30), "points": points, "criteria": criteria, "steps": steps})
        out.append({"title": title, "type": qtype, "points": round(sum(p["points"] for p in parts), 2),
                    "answer": "", "n_choices": 0, "parts": parts, "context": _txt(q.get("context"), 600)})
    if not any(q["points"] for q in out):
        raise CorrectionError("Le barème vaut 0 point")
    return {"questions": out}


def typed_key(spec: dict[str, Any]) -> dict[int, list[QuestionKey]]:
    """{1: [QuestionKey]} from a barème saved by clean_key: one version."""
    qs = []
    for i, q in enumerate(spec.get("questions") or [], start=1):
        qk = QuestionKey(i, f"bareme-{i}", q.get("title") or "", q["type"], float(q["points"]), 0,
                         answer=q.get("answer") or "", n_choices=int(q.get("n_choices") or 0))
        if q["type"] == "conceptuel":
            qk.parts = [PartKey("", "Choix de réponse", None, "", float(q["points"]))]
        else:
            for p in q.get("parts") or []:
                steps = [dict(x) for x in p.get("steps") or []]
                generic = not steps and p.get("value") is not None
                if generic:
                    steps = default_steps(float(p["points"]))
                qk.parts.append(PartKey(p["key"], p.get("label") or "", p.get("value"), p.get("unit") or "",
                                        float(p["points"]), _sigfigs(p.get("value")), p.get("criteria") or "",
                                        steps=steps, default_steps=generic))
        qs.append(qk)
    return {1: qs}


def _sigfigs(v: float | None) -> int:
    if v is None or v == 0:
        return 3
    digits = f"{abs(v):.6g}".split("e")[0].replace(".", "").lstrip("0").rstrip("0")
    return max(2, min(6, len(digits) or 1))


def structure_prompt(questions: list[QuestionKey]) -> str:
    """What the model must look for, WITHOUT the expected answers."""
    lines = []
    for q in questions:
        if q.type == "conceptuel":
            letters = "ABCDEFGH"[: q.n_choices] if q.n_choices else "A, B, C, D…"
            lines.append(f"- Question {q.number} (choix de réponse, une lettre parmi {', '.join(letters)})")
        else:
            parts = ", ".join(f"{p.key}) {p.label}" + (f" [{p.unit}]" if p.unit else "") for p in q.parts if p.key)
            lines.append(f"- Question {q.number}" + (f" : {q.title}" if q.title else "")
                         + (f" — parties : {parts}" if parts else " — réponse finale"))
            for p in q.parts:   # what earns partial points: methods, never the expected values
                if p.steps:
                    lines.append(f"    Démarche de la question {q.number}" + (f" {p.key})" if p.key else "") + " : "
                                 + " ; ".join(f"étape {i}. {st['text']}" for i, st in enumerate(p.steps, start=1)))
    return "\n".join(lines)


# ------------------------------------------------------------------ reading files
def pdf_text_pages(path: Path) -> list[str]:
    from pypdf import PdfReader
    try:
        return [(p.extract_text() or "").strip() for p in PdfReader(str(path)).pages[:MAX_PAGES]]
    except Exception as exc:  # noqa: BLE001
        raise CorrectionError(f"PDF illisible : {path.name} ({exc})") from exc


def is_scanned(texts: list[str]) -> bool:
    return not texts or sum(len(t) for t in texts) < 40 * len(texts)


def render_pdf(path: Path, dest: Path, stem: str, dpi: float = 150) -> list[Path]:
    """Every page as a PNG: pypdfium2 when installed, else pdftoppm, else the scan image embedded in each page."""
    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    try:
        import pypdfium2 as pdfium  # type: ignore
        doc = pdfium.PdfDocument(str(path))
        for i in range(min(len(doc), MAX_PAGES)):
            img = doc[i].render(scale=dpi / 72).to_pil()
            p = dest / f"{stem}-p{i + 1}.png"
            img.save(p, optimize=True)
            out.append(p)
        return out
    except ImportError:
        pass
    if shutil.which("pdftoppm"):
        import subprocess
        subprocess.run(["pdftoppm", "-png", "-r", str(int(dpi)), "-l", str(MAX_PAGES), str(path), str(dest / stem)],
                       check=True, capture_output=True, timeout=300)
        pages = sorted(dest.glob(f"{stem}-*.png"), key=lambda p: int(re.findall(r"(\d+)\.png$", p.name)[0]))
        for i, p in enumerate(pages, start=1):
            target = dest / f"{stem}-p{i}.png"
            p.rename(target)
            out.append(target)
        return out
    from pypdf import PdfReader
    for i, page in enumerate(PdfReader(str(path)).pages[:MAX_PAGES], start=1):
        imgs = sorted(page.images, key=lambda im: len(im.data), reverse=True)
        if imgs:
            ext = Path(imgs[0].name).suffix or ".png"
            p = dest / f"{stem}-p{i}{ext}"
            p.write_bytes(imgs[0].data)
            out.append(p)
    return out


def sheet_text(path: Path, max_rows: int = 300, max_cols: int = 30) -> str:
    """An Excel workbook (or CSV) as plain tables: what the text model reads."""
    if path.suffix.lower() in {".csv", ".txt"}:
        return path.read_text(encoding="utf-8", errors="replace")[:60000]
    try:
        import openpyxl  # type: ignore
    except ImportError as exc:
        raise CorrectionError("Lecture des fichiers Excel : installez openpyxl (pip install openpyxl)") from exc
    try:
        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001
        raise CorrectionError(f"Classeur illisible : {path.name} ({exc})") from exc
    chunks = []
    for ws in wb.worksheets:
        rows = []
        # each row starts with its number and the columns stay in place (A, B, C…): the AI can cite a cell
        for n, r in enumerate(ws.iter_rows(max_row=max_rows, max_col=max_cols, values_only=True), start=1):
            cells = ["" if c is None else (f"{c:.6g}" if isinstance(c, float) else str(c)) for c in r]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                rows.append(f"{n}\t" + "\t".join(cells))
        if rows:
            chunks.append(f"### Feuille « {ws.title} » (numéro de ligne, puis les colonnes A, B, C…)\n" + "\n".join(rows))
    wb.close()
    return "\n\n".join(chunks)[:60000]


def find_version(texts: list[str], label: str = "Version") -> int | None:
    pat = re.compile(rf"\b(?:{re.escape(label)}|Version|Reprise)\s*[:#]?\s*(\d{{1,2}})\b", re.I)
    for t in texts:
        m = pat.search(t or "")
        if m:
            return int(m.group(1))
    return None


def _makeup_version(exam: dict[int, Any], n: Any) -> int | None:
    """The version of the reprise printed as « Reprise » (n None) or « Reprise 2 »."""
    mine = [v for v in exam if is_makeup(v)]
    if len(mine) == 1:
        return mine[0]
    return MAKEUP_BASE + n if isinstance(n, int) and MAKEUP_BASE + n in exam else None


def printed_version(texts: list[str], exam: dict[int, Any], label: str = "Version") -> int | None:
    """The version printed on a typed copy, regular or reprise: the first mention wins (cover, then footers).
    « Reprise » only with its capital, as the app prints it: a question may speak of « la reprise »."""
    if not any(is_makeup(v) for v in exam):
        return find_version(texts, label)
    pat = re.compile(rf"\b(?:(?i:{re.escape(label)}|Version)\s*[:#]?\s*(?P<v>\d{{1,2}})|(?P<r>Reprise)(?:[ \t]+(?P<n>\d{{1,2}}))?)\b")
    for t in texts:
        for m in pat.finditer(t or ""):
            v = _makeup_version(exam, int(m["n"]) if m["n"] else None) if m["r"] else int(m["v"])
            if v in exam:
                return v
    return None


# ------------------------------------------------------------------ prompts
READ_SYSTEM = ("Tu es un assistant de correction pour un professeur de physique au cégep. Tu transcris fidèlement "
               "ce que l'étudiant a écrit, sans corriger, sans calculer et sans deviner. Si une réponse est absente "
               "ou illisible, laisse la valeur vide et mets une confiance basse. Réponds uniquement en JSON.")

READ_SCHEMA = {
    "type": "object",
    "properties": {
        "student_name": {"type": "string"},
        "team_members": {"type": "array", "items": {"type": "string"}},
        "version": {"type": ["integer", "null"]},
        "answers": {"type": "array", "items": {"type": "object", "properties": {
            "question": {"type": "integer"}, "part": {"type": "string"},
            "value": {"type": "string"}, "unit": {"type": "string"}, "choice": {"type": "string"},
            "confidence": {"type": "number"}, "y": {"type": "number"}},
            "required": ["question", "part", "value", "unit", "choice", "confidence"]}},
        "steps": {"type": "array", "items": {"type": "object", "properties": {
            "question": {"type": "integer"}, "part": {"type": "string"}, "step": {"type": "integer"},
            "found": {"type": "boolean"}, "confidence": {"type": "number"}},
            "required": ["question", "part", "step", "found", "confidence"]}},
    },
    "required": ["student_name", "version", "answers", "steps"],
}
# when the exam has a reprise: the page also says which of the two it belongs to
READ_SCHEMA_MAKEUP = {**READ_SCHEMA, "properties": {**READ_SCHEMA["properties"], "makeup": {"type": "boolean"}},
                      "required": [*READ_SCHEMA["required"], "makeup"]}


def read_prompt(structure: str, page: int, n_pages: int, text: str = "", *, image: bool = False, makeup: bool = False) -> str:
    if image and text:
        src = ("L'image jointe est la page : regarde-la en entier, y compris ce qui est écrit à la main ou au stylet, "
               "les lettres encerclées, les schémas et les graphiques. Le texte imprimé extrait de la page t'aide à lire "
               "les parties tapées, mais les réponses de l'étudiant peuvent n'apparaître que dans l'image :\n<<<\n"
               + text[:12000] + "\n>>>\n")
    elif text:
        src = "Voici le texte de la page :\n<<<\n" + text[:12000] + "\n>>>\n"
    else:
        src = ("L'image jointe est la page : regarde-la en entier, y compris les marges, les schémas, les graphiques "
               "et ce qui est écrit à la main.\n")
    return (f"Page {page} de {n_pages} d'une copie d'examen.\n{src}\n"
            f"L'examen contient ces questions :\n{structure}\n\n"
            "Pour chaque réponse FINALE visible sur cette page (souvent encadrée ou soulignée), donne : "
            "question (numéro), part (lettre a, b, c… ou \"\" pour une question à choix), value (le nombre tel qu'écrit, "
            "ex. « 3,2 × 10^4 »), unit (telle qu'écrite), choice (la lettre encerclée pour une question à choix, sinon \"\"), "
            "confidence (0 à 1 : ta certitude d'avoir bien lu), y (la hauteur de la réponse sur la page, de 0 en haut "
            "à 1 en bas). N'invente aucune réponse absente de la page. "
            "Pour chaque étape de démarche listée dont le travail se trouve sur cette page, donne dans steps : question, "
            "part, step (numéro de l'étape), found (true seulement si l'étudiant a fait cette étape correctement, "
            "false si elle manque ou est fausse) et confidence (ta certitude). Ne juge pas la réponse finale. "
            "Donne aussi student_name (le nom écrit sur la copie, sinon \"\"), team_members (tous les noms d'étudiants "
            "écrits sur la copie si elle est remise en équipe, sinon []) et version (le numéro de version imprimé, "
            "sinon null)."
            + (" Donne enfin makeup : true si le mot « Reprise » est imprimé sur la page (sur la couverture ou en bas "
               "de la page, à la place de « Version »), sinon false ; version est alors le numéro imprimé après "
               "« Reprise », sinon null." if makeup else ""))


TRANSCRIBE_PROMPT = ("Transcris fidèlement tout le contenu de cette page d'un rapport de laboratoire : texte, tableaux "
                     "(une ligne par rangée, colonnes séparées par des tabulations), équations en LaTeX. Pour chaque "
                     "graphique ou figure, décris le titre, les axes (grandeur et unité), les points ou la courbe tracés, "
                     "la droite de tendance et son équation, les barres d'erreur et la légende. Rien n'est à omettre, "
                     "même dans les marges. N'ajoute aucun commentaire.")

FIGURES_PROMPT = ("Cette page d'un rapport de laboratoire contient des graphiques, des figures, des schémas ou des tableaux "
                  "en image. Décris chacun en détail, sans rien omettre : pour un graphique, le titre, les axes (grandeur "
                  "et unité), l'échelle, les points ou la courbe tracés, la droite ou courbe de tendance et son équation, "
                  "les barres d'erreur, la légende ; pour un tableau, toutes ses valeurs (une ligne par rangée, colonnes "
                  "séparées par des tabulations) ; pour un schéma, ce qu'il montre et ses étiquettes. Ne juge pas, "
                  "n'ajoute aucun commentaire. S'il n'y a aucune figure, réponds « Aucune figure ».")

LAB_SYSTEM = ("Tu aides un professeur de physique au cégep à corriger des rapports de laboratoire. Tu es juste, précis "
              "et bienveillant. Tu proposes des points selon la grille et un commentaire court et concret par critère "
              "(ce qui est réussi, ce qui manque). Le professeur décide de la note finale. Réponds uniquement en JSON.")

LAB_SCHEMA = {
    "type": "object",
    "properties": {
        "student_name": {"type": "string"},
        "team_members": {"type": "array", "items": {"type": "string"}},
        "criteria": {"type": "array", "items": {"type": "object", "properties": {
            "index": {"type": "integer"}, "points": {"type": "number"}, "comment": {"type": "string"},
            "confidence": {"type": "number"},
            # where the comment belongs on the copy (optional): a page of the report, a quote of it, a cell
            "page": {"type": "integer"}, "quote": {"type": "string"}, "sheet": {"type": "string"},
            "cell": {"type": "string"}},
            "required": ["index", "points", "comment", "confidence"]}},
        "summary": {"type": "string"},
    },
    "required": ["student_name", "criteria", "summary"],
}


def _hand_in(lab, variant: str = "") -> str:
    """« Travail remis : Fichier Excel (fichiers attendus : Excel) », for the prompt."""
    from .labs import FILE_KIND_LABELS
    v = lab.variant(variant) if variant or lab.variants else None
    if v is None:
        return ""
    files = ", ".join(FILE_KIND_LABELS.get(f, f) for f in v.files)
    return f"Travail remis : {v.name}" + (f" (fichiers attendus : {files})" if files else "") + "\n"


def lab_prompt(lab, report: str, examples: list[dict] | None = None, variant: str = "") -> str:
    grid = "\n".join(f"{i}. {g.criterion} — {g.points:g} pt" + (f" : {g.description}" if g.description else "")
                     for i, g in enumerate(lab.grid, start=1))
    ex = ""
    for e in (examples or [])[:3]:
        ex += ("\nExemple de correction du professeur (même laboratoire) :\n"
               + "\n".join(f"{c['index']}. {c['points']:g} pt — {c['comment']}" for c in e.get("criteria", [])) + "\n")
    return (f"Laboratoire : {lab.title}\n{_hand_in(lab, variant)}\nGrille d'évaluation :\n{grid}\n{ex}\n"
            f"Rapport de l'étudiant :\n<<<\n{report[:40000]}\n>>>\n\n"
            "Pour chaque critère (index de 1 à n), propose des points (entre 0 et le maximum du critère, par demi-point) "
            "et un commentaire de une ou deux phrases adressé à l'étudiant. confidence : ta certitude (0 à 1). "
            "Indique où chaque commentaire s'applique, si possible : page (le numéro de page du rapport, tel que dans "
            "« Page n »), quote (quelques mots copiés exactement du passage visé) ; pour des données d'un classeur, "
            "sheet (le nom de la feuille) et cell (la cellule, ex. C12). "
            "summary : un commentaire général de deux ou trois phrases. student_name : le nom sur le rapport, sinon \"\". "
            "team_members : si le rapport est remis en équipe, le nom de chaque membre tel qu'écrit, sinon [].")


# ------------------------------------------------------------------ grading (deterministic)
def _demarche_key(d: dict) -> tuple[int, str, int] | None:
    try:
        return int(d.get("question")), str(d.get("part") or "").strip().lower().rstrip(")"), int(d.get("step"))
    except (TypeError, ValueError):
        return None


def merge_demarche(pages: list[dict]) -> list[dict]:
    """The steps judged on every page, one per step: seen done on any page wins (with its best confidence)."""
    out: dict[tuple[int, str, int], dict] = {}
    for rp in pages:
        for d in rp.get("steps") or []:
            if not isinstance(d, dict):
                continue
            k = _demarche_key(d)
            if k is None:
                continue
            e = {"question": k[0], "part": k[1], "step": k[2], "found": bool(d.get("found")),
                 "confidence": max(0.0, min(1.0, float(d.get("confidence") or 0))), "page": rp.get("page")}
            old = out.get(k)
            if old is None or (e["found"], e["confidence"]) > (old["found"], old["confidence"]):
                out[k] = e
    return list(out.values())


def _frac(v: Any) -> float | None:
    """A height on the page (0 top, 1 bottom) as the AI gave it, or None."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(min(1.0, max(0.0, f)), 3) if f == f else None


def grade_exam(questions: list[QuestionKey], reads: list[dict], overrides: dict[str, float],
               tol_pct: float, min_conf: float, demarche: list[dict] | None = None, ai_points: bool = True) -> dict[str, Any]:
    """The grade of a copy from what was read: no AI here. A right final answer earns the part; otherwise the
    steps of the démarche judged done earn partial points (within the part).
    ai_points False: nothing is given automatically; what was read, the key and the steps stay as the teacher's
    guide, and every part waits for the teacher's points (0 until given)."""
    judged: dict[tuple[int, str, int], dict] = {}
    for d in demarche or []:
        k = _demarche_key(d)
        if k is not None:
            judged[k] = d
    by_key: dict[tuple[int, str], dict] = {}
    for r in reads:
        try:
            k = (int(r.get("question")), str(r.get("part") or "").strip().lower().rstrip(")"))
        except (TypeError, ValueError):
            continue
        by_key[k] = r
    out_q = []
    total = maxi = 0.0
    flags = 0
    for q in questions:
        parts = []
        for p in q.parts:
            r = by_key.get((q.number, p.key.lower())) or (by_key.get((q.number, "")) if len(q.parts) == 1 else None) or {}
            conf = float(r.get("confidence", 0) or 0) if r else 0.0
            notes: list[str] = []
            if q.type == "conceptuel":
                got = str(r.get("choice") or r.get("value") or "").strip().upper()[:1]
                ok = bool(got) and got == q.answer
                expected, student_value, unit_ok = q.answer, None, True
                raw = got
            elif p.value is None:
                ok, expected, student_value, unit_ok = False, p.criteria, parse_number(r.get("value")), True
                raw = str(r.get("value") or "")
                notes.append("à corriger à la main")
            else:
                raw = str(r.get("value") or "")
                student_value = parse_number(raw)
                ok = compare(student_value, p.value, tol_pct)
                expected = p.value
                su, eu = norm_unit(r.get("unit") or ""), norm_unit(p.unit)
                unit_ok = not su or not eu or su == eu
                if not unit_ok:
                    notes.append(f"unité : {r.get('unit')} (attendu {p.unit})")
                if not ok and student_value is not None:
                    k = _power_of_ten_off(student_value, p.value)
                    if k:
                        notes.append(f"facteur 10^{k} : préfixe d'unité ?")
                if student_value is not None and p.value and student_value * p.value < 0 and abs(abs(student_value) - abs(p.value)) <= abs(p.value) * tol_pct / 100:
                    notes.append("signe")
            if not r:
                notes.append("réponse non trouvée")
            steps = []
            for i, st in enumerate(p.steps if q.type != "conceptuel" else [], start=1):
                d = judged.get((q.number, p.key.lower(), i))
                steps.append({"index": i, "text": st["text"], "points": float(st["points"]),
                              "found": bool(d and d.get("found")), "judged": d is not None,
                              "confidence": round(float(d.get("confidence", 0) or 0), 2) if d else 0.0})
            partial = min(p.points, sum(st["points"] for st in steps if st["found"]))
            if not ok and partial:
                notes.append(f"démarche : {partial:g} pt".replace(".", ","))
            proposed = p.points if ok else partial
            auto = proposed if ai_points else 0.0
            okey = f"{q.number}/{p.key}"
            graded = okey in overrides
            pts = float(overrides[okey]) if graded else auto
            pts = max(0.0, min(p.points, pts))
            flagged = ((not r) or conf < min_conf or (not unit_ok) or (p.value is None and q.type != "conceptuel")
                       or (not ok and any(st["judged"] and st["confidence"] < min_conf for st in steps)))
            if not ai_points:
                flagged = not graded
            flags += flagged and not graded
            total += pts
            maxi += p.points
            parts.append({"key": p.key, "label": p.label, "expected": expected, "unit": p.unit, "sigfigs": p.sigfigs,
                          "student_raw": raw, "student_unit": str(r.get("unit") or "") if r else "",
                          "student_value": student_value, "confidence": round(conf, 2), "correct": ok,
                          "points_max": p.points, "points_auto": auto, "points": pts, "overridden": okey in overrides,
                          "flagged": bool(flagged), "notes": notes, "page": r.get("page") if r else None,
                          "y": _frac(r.get("y")) if r else None,
                          "steps": steps, "points_partial": partial, "default_steps": p.default_steps,
                          "points_proposed": proposed, "graded": graded or ai_points})
        out_q.append({"number": q.number, "question_id": q.question_id, "title": q.title, "type": q.type,
                      "points": q.points, "parts": parts, "score": round(sum(x["points"] for x in parts), 2)})
    out = {"questions": out_q, "total": round(total, 2), "max": round(maxi, 2), "flags": int(flags)}
    if not ai_points:
        out.update(ai_points=False, to_grade=sum(1 for q in out_q for x in q["parts"] if not x["graded"]))
    return out


def missing_files(lab, variant: str, files: list[str]) -> list[str]:
    """The kinds of file the variant expects that the copy lacks (« Excel » for a report sent without its sheet)."""
    from .labs import FILE_KIND_LABELS, FILE_KINDS
    v = lab.variant(variant) if lab is not None and (variant or lab.variants) else None
    if v is None:
        return []
    have = {Path(f).suffix.lower() for f in files}
    return [FILE_KIND_LABELS.get(k, k) for k in v.files if not have & set(FILE_KINDS.get(k, ()))]


def grade_lab(lab, drafted: list[dict], overrides: dict[str, Any], min_conf: float, ai_points: bool = True) -> dict[str, Any]:
    """ai_points False: the AI only comments; every criterion waits for the teacher's points (0 until given)."""
    by_i = {}
    for c in drafted:
        try:
            by_i[int(c.get("index"))] = c
        except (TypeError, ValueError):
            continue
    crit = []
    total = flags = 0.0
    for i, g in enumerate(lab.grid, start=1):
        d = by_i.get(i) or {}
        o = overrides.get(str(i)) or {}
        proposed = max(0.0, min(g.points, round(float(d.get("points", 0) or 0) * 2) / 2))
        auto = proposed if ai_points else 0.0
        graded = "points" in o
        pts = max(0.0, min(g.points, float(o["points"]))) if graded else auto
        comment = str(o["comment"]) if "comment" in o else str(d.get("comment") or "")
        conf = float(d.get("confidence", 0) or 0)
        flagged = (not d or conf < min_conf) if ai_points else not graded
        flags += flagged and (not o if ai_points else True)
        total += pts
        crit.append({"index": i, "criterion": g.criterion, "description": g.description, "points_max": g.points,
                     "points_auto": auto, "points": pts, "comment": comment, "comment_auto": str(d.get("comment") or ""),
                     "confidence": round(conf, 2), "flagged": bool(flagged), "overridden": bool(o),
                     "anchor": d.get("anchor"), "graded": graded or ai_points})
    if not ai_points:
        return {"criteria": crit, "total": round(total, 2), "max": round(lab.grid_total, 2), "flags": int(flags),
                "ai_points": False, "to_grade": sum(1 for c in crit if not c["graded"])}
    return {"criteria": crit, "total": round(total, 2), "max": round(lab.grid_total, 2), "flags": int(flags)}


# ------------------------------------------------------------------ storage
def base_dir(root: Path) -> Path:
    return Path(root) / ".correction"


def check_id(job_id: str) -> str:
    if not _ID_RE.match(job_id or ""):
        raise CorrectionError("Correction introuvable")
    return job_id


def safe_name(name: str) -> str:
    stem, ext = os.path.splitext(Path(name or "copie").name)
    stem = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "copie"
    return stem[:80] + ext.lower()


def name_from_file(name: str) -> str:
    stem = Path(name).stem
    stem = re.sub(r"(?i)[_\- ]*(examen|exam|labo?|rapport|copie|v\d+|version\d*|\d{6,})[_\- ]*", " ", stem)
    return re.sub(r"[_\-]+", " ", stem).strip().title()


def clean_members(raw: Any) -> list[str]:
    """The names of a team: a list, or a text with one name per line or separated by « ; » (a comma stays inside
    a name: « Tremblay, Marie »). Duplicates and empty names dropped, at most 12."""
    items = raw if isinstance(raw, list) else re.split(r"[;\n]+", str(raw or ""))
    out: list[str] = []
    for x in items:
        n = re.sub(r"\s+", " ", str(x or "")).strip()[:120]
        if n and n.lower() not in {o.lower() for o in out}:
            out.append(n)
    return out[:12]


def members_of(copy: dict[str, Any]) -> list[str]:
    """Who gets the grade of this copy: the team's members, or the one student."""
    return copy.get("members") or [copy.get("student") or ""]


def _team(copy: dict, read: Any) -> dict[str, Any]:
    """members from what the AI read, unless the teacher already gave them; only when 2 names or more."""
    if copy.get("members_from"):   # the teacher's list, or the one given with the student's deposit
        return {}
    names = clean_members(read if isinstance(read, list) else [])
    return {"members": names} if len(names) > 1 else {}


class Store:
    """<library>/.correction/jobs/<id>/{job.json, files/, pages/}"""

    _lock = threading.RLock()   # shared by every Store: a request and the background reading write the same job.json

    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = base_dir(root) / "jobs"
        self.training = base_dir(root) / "training"

    def job_dir(self, job_id: str) -> Path:
        return self.dir / check_id(job_id)

    def load(self, job_id: str) -> dict[str, Any]:
        p = self.job_dir(job_id) / "job.json"
        if not p.is_file():
            raise CorrectionError("Correction introuvable")
        with self._lock:
            return json.loads(p.read_text(encoding="utf-8"))

    def save(self, job: dict[str, Any]) -> None:
        d = self.job_dir(job["id"])
        d.mkdir(parents=True, exist_ok=True)
        job["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            tmp = d / "job.json.tmp"
            tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            tmp.replace(d / "job.json")

    def update(self, job_id: str, fn: Callable[[dict], None]) -> dict[str, Any]:
        with self._lock:
            job = self.load(job_id)
            fn(job)
            self.save(job)
            return job

    def list(self) -> list[dict[str, Any]]:
        out = []
        if self.dir.is_dir():
            for d in self.dir.iterdir():
                if (d / "job.json").is_file():
                    try:
                        out.append(summary(json.loads((d / "job.json").read_text(encoding="utf-8"))))
                    except (OSError, ValueError):
                        continue
        return sorted(out, key=lambda j: j.get("created_at") or "", reverse=True)

    def delete(self, job_id: str) -> bool:
        d = self.job_dir(job_id)
        if d.is_dir():
            shutil.rmtree(d)
            return True
        return False

    # -------------------------------------------------------------- training examples
    def add_training(self, kind: str, example: dict[str, Any]) -> None:
        """One JSON line per confirmed copy; a copy confirmed again replaces its line."""
        self.training.mkdir(parents=True, exist_ok=True)
        path = self.training / f"{kind}.jsonl"
        with self._lock:
            lines = []
            if path.is_file():
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        if json.loads(line).get("id") != example["id"]:
                            lines.append(line)
                    except ValueError:
                        continue
            lines.append(json.dumps(example, ensure_ascii=False))
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def training_stats(self) -> dict[str, Any]:
        out: dict[str, Any] = {"folder": str(self.training)}
        for kind in ("exam_reads", "lab_feedback"):
            p = self.training / f"{kind}.jsonl"
            out[kind] = sum(1 for _ in p.open(encoding="utf-8")) if p.is_file() else 0
        return out

    def lab_examples(self, lab_id: str, n: int = 2, grid: list | None = None) -> list[dict]:
        """The teacher's last corrections of this lab, marked with the same grid (criteria by index: an example
        from another variant's grid would teach the wrong criteria)."""
        names = [g.criterion for g in grid] if grid is not None else None
        p = self.training / "lab_feedback.jsonl"
        if not p.is_file():
            return []
        out = []
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("lab") == lab_id and (names is None or [c.get("criterion") for c in e.get("grid") or []] == names):
                out.append({"criteria": e.get("teacher", {}).get("criteria", [])})
        return out[-n:]


def summary(job: dict[str, Any]) -> dict[str, Any]:
    copies = job.get("copies") or []
    return {k: job.get(k) for k in ("id", "kind", "title", "course", "session", "folder", "lab", "variant", "remise", "created_at", "updated_at",
                                     "status", "error")} | {
        "typed_key": bool(job.get("key")), "makeup": bool(job.get("makeup")),
        "n_copies": len(copies),
        "n_done": sum(1 for c in copies if c.get("status") == "done"),
        "n_confirmed": sum(1 for c in copies if c.get("confirmed")),
        "n_flags": sum(int((c.get("result") or {}).get("flags") or 0) + len(c.get("unread_pages") or []) for c in copies if not c.get("confirmed")),
        "n_errors": sum(1 for c in copies if c.get("status") == "error"),
        "n_pending": sum(1 for c in copies if c.get("status") == "pending"),
    }


def group_files(names: list[str]) -> list[list[str]]:
    """Files with the same stem make one copy (Tremblay_labo3.pdf + Tremblay_labo3.xlsx)."""
    groups: dict[str, list[str]] = {}
    for n in names:
        groups.setdefault(Path(n).stem.lower(), []).append(n)
    return list(groups.values())


def _write_copies(d: Path, allowed: set[str], files: list[tuple[str, bytes]],
                  groups: list[tuple[str, list[tuple[str, bytes]]]], source: str,
                  existing: list[str] | None = None) -> list[dict[str, Any]]:
    """Save the uploaded files in d/files and gather them into copies [{files, student, student_from?}].

    existing: files of the copies already in the correction. A new file never takes the stem of one of them (not
    only its name): the page images are named after the stem, so « roy.png » would replace the pages of « roy.pdf »."""
    batch = [n for n, _ in files] + [n for _, g in groups for n, _ in g]
    bad = next((n for n in batch if Path(safe_name(n)).suffix not in allowed), None)
    if bad is not None:
        raise CorrectionError(f"Type de fichier non pris en charge : {bad}")
    (d / "files").mkdir(parents=True, exist_ok=True)
    before = {Path(n).stem.lower() for n in existing or []}
    in_batch = {Path(safe_name(n)).stem.lower() for n in batch}
    renamed: dict[str, str] = {}    # stem already used in the correction -> the free one its new files share
    names: list[str] = []
    student_file: dict[str, str] = {}   # file as written -> the name the student's name is read from

    def free(n: str) -> str:
        stem, ext = Path(n).stem, Path(n).suffix
        if stem.lower() not in before:
            return n
        if stem.lower() not in renamed:
            k = 2
            while f"{stem}_{k}".lower() in before | in_batch:
                k += 1
            renamed[stem.lower()] = f"{stem}_{k}"
        return renamed[stem.lower()] + ext

    def write(name: str, data: bytes, prefix: str = "") -> str:
        n = safe_name(name)
        if prefix:   # everyone hands in « rapport.pdf »: the student's name keeps the files apart
            n = safe_name(f"{prefix}__{Path(n).stem}{Path(n).suffix}")
        wanted = n
        n = free(n)
        base, k = n, 2
        while n in names:
            n = f"{Path(base).stem}_{k}{Path(base).suffix}"
            k += 1
        (d / "files" / n).write_bytes(data)
        names.append(n)
        student_file[n] = wanted if n == base and n != wanted else n
        return n

    try:
        loose = [write(name, data) for name, data in files]
        copies = [{"files": g, "student": name_from_file(student_file[g[0]])} for g in group_files(loose)]
        for i, (student, gfiles) in enumerate(groups, start=1):
            if not gfiles:
                continue
            written = [write(name, data, prefix=student or f"etudiant{i}") for name, data in gfiles]
            c: dict[str, Any] = {"files": written, "student": student or name_from_file(gfiles[0][0])}
            if student:
                c["student_from"] = source or "zip"
            copies.append(c)
    except Exception:
        for n in names:
            (d / "files" / n).unlink(missing_ok=True)
        raise
    return copies


def add_copies(store: Store, job_id: str, *, files: list[tuple[str, bytes]],
               groups: list[tuple[str, list[tuple[str, bytes]]]] | None = None,
               source: str = "") -> tuple[dict[str, Any], list[str], list[str]]:
    """Late copies in an existing correction (forgotten copy, exam written at a later date): (job, ids of the new
    copies, names left out because they are already there). The other copies, their points and comments do not change.

    Left out: a copy whose files are all identical to files already there, and, from a zip, a student who already has
    a copy (the platform's zip downloaded again holds the whole group)."""
    from .results import norm_name
    ids: list[str] = []
    known: list[str] = []

    def digest(b: bytes) -> str:
        return hashlib.sha256(b).hexdigest()

    def apply(job: dict[str, Any]) -> None:
        d = store.job_dir(job_id)
        old = job.setdefault("copies", [])
        have = {f for c in old for f in c.get("files") or []}
        folder = d / "files"
        if folder.is_dir():
            have |= {p.name for p in folder.iterdir()}
        hashes = {digest((folder / f).read_bytes()) for f in have if (folder / f).is_file()}
        students = {norm_name(n) for c in old for n in [c.get("student"), *(c.get("members") or [])] if n} - {""}
        by_stem: dict[str, list[tuple[str, bytes]]] = {}
        for name, data in files:
            by_stem.setdefault(Path(safe_name(name)).stem.lower(), []).append((name, data))
        new_files: list[tuple[str, bytes]] = []
        for g in by_stem.values():
            if all(digest(b) in hashes for _, b in g):
                known.append(g[0][0])
            else:
                new_files += g
        new_groups = []
        for student, g in groups or []:
            if not g:
                continue
            if (student and norm_name(student) in students) or all(digest(b) in hashes for _, b in g):
                known.append(student or g[0][0])
            else:
                new_groups.append((student, g))
        if not new_files and not new_groups:
            raise CorrectionError("Déjà dans cette correction : " + ", ".join(known[:10]) + ("…" if len(known) > 10 else "")
                                  if known else "Ajoutez au moins une copie")
        copies = _write_copies(d, EXAM_EXT if job["kind"] == "exam" else LAB_EXT, new_files, new_groups, source, sorted(have))
        last = max((int(m.group(1)) for c in old if (m := re.fullmatch(r"c(\d+)", str(c.get("id"))))), default=0)
        now = dt.datetime.now().isoformat(timespec="seconds")
        for i, c in enumerate(copies, start=last + 1):
            old.append({"id": f"c{i}", **c, "status": "pending", "confirmed": False, "added_at": now})
            ids.append(f"c{i}")
    return store.update(job_id, apply), ids, known


def new_job(store: Store, *, kind: str, title: str, files: list[tuple[str, bytes]], course: str = "",
            folder: str = "", lab: str = "", variant: str = "", key: dict[str, Any] | None = None,
            groups: list[tuple[str, list[tuple[str, bytes]]]] | None = None, source: str = "",
            ai_points: bool = True, session: str = "", makeup: bool = False, empty: bool = False, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """files: one by one, same stem = one copy. groups: (student, files) already gathered per student, e.g. from a
    Moodle or Omnivox zip (see lms_zip); the student's name then comes from the platform, not from the AI.
    empty: no copy yet, they come one by one from the students (put_deposit). extra: other fields of the job."""
    if kind not in {"exam", "lab"}:
        raise CorrectionError("Type de correction inconnu")
    allowed = EXAM_EXT if kind == "exam" else LAB_EXT
    groups = groups or []
    if not empty and not files and not any(g for _, g in groups):
        raise CorrectionError("Ajoutez au moins une copie")
    job_id = uuid.uuid4().hex[:12]
    d = store.job_dir(job_id)
    try:
        copies = _write_copies(d, allowed, files, groups, source)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    copies = [{"id": f"c{i}", **c, "status": "pending", "confirmed": False} for i, c in enumerate(copies, start=1)]
    job = {"id": job_id, "kind": kind, "title": title, "course": course, "folder": folder, "lab": lab, "variant": variant,
           "created_at": dt.datetime.now().isoformat(timespec="seconds"), "status": "pending", "copies": copies, **(extra or {})}
    if makeup:
        job["makeup"] = True
    if session:
        job["session"] = session
    if source:
        job["source"] = source
    if not ai_points:
        job["ai_points"] = False
    if key is not None:
        job["key"] = key
    store.save(job)
    return job


def put_deposit(store: Store, job_id: str, files: list[tuple[str, bytes]], deposit: dict[str, Any]) -> dict[str, Any]:
    """The copy a student handed in from their account (remises.py): a new copy, or the new version of theirs. It
    waits (« pending ») for the teacher to launch the reading; what was read or noted on the old version goes away."""
    def apply(job: dict[str, Any]) -> None:
        d = store.job_dir(job_id)
        copies = job.setdefault("copies", [])
        old = next((c for c in copies if (c.get("deposit") or {}).get("student_id") == deposit["student_id"]), None)
        if old is not None and old.get("status") in {"queued", "running"}:
            raise CorrectionError("Votre copie est en cours de lecture. Réessayez dans quelques minutes.")
        have = {f for c in copies for f in c.get("files") or []}
        have |= {p.name for p in (d / "files").iterdir()} if (d / "files").is_dir() else set()
        new = _write_copies(d, EXAM_EXT if job["kind"] == "exam" else LAB_EXT, [], [(deposit["name"], files)], "dépôt", sorted(have))[0]
        last = max((int(m.group(1)) for c in copies if (m := re.fullmatch(r"c(\d+)", str(c.get("id"))))), default=0)
        new = {"id": old["id"] if old else f"c{last + 1}", **new, "status": "pending", "confirmed": False,
               "deposit": {k: deposit.get(k) for k in ("student_id", "name", "da", "at", "late", "missing")}}
        if deposit.get("team"):
            new |= {"members": clean_members([deposit["name"], *deposit["team"]]), "members_from": "dépôt"}
        if old is None:
            copies.append(new)
            return
        for f in old.get("files") or []:
            (d / "files" / f).unlink(missing_ok=True)
        for f in old.get("pages") or []:
            (d / "pages" / f).unlink(missing_ok=True)
        for p in (d / "ink" / f"{old['id']}.json", d / "text" / f"{old['id']}.txt", *(d / "audio").glob(f"{old['id']}_*")):
            p.unlink(missing_ok=True)
        copies[copies.index(old)] = new
    return store.update(job_id, apply)


# ------------------------------------------------------------------ the worker
class NoAI:
    """Stands for the AI when the teacher marks without it: the pages are prepared for the viewer, nothing is read."""

    def chat(self, model: str, prompt: str, *, schema: dict | None = None, **_: Any) -> Any:
        return {} if schema else ""


@dataclass
class Context:
    """What a background run needs: no request, no signed-in user."""
    store: Store
    settings: dict[str, Any]
    exam: dict[int, list[QuestionKey]] | None = None
    lab: Any = None                     # the lab as marked for the job's variant (lab.grid = that variant's grid)
    variant: str = ""
    version_label: str = "Version"
    ai_points: bool = True              # points given automatically (off: comments and reads only, the teacher grades)
    manual: bool = False                # no AI at all: the teacher reads the copies


_queue_lock = threading.Lock()          # one copy at a time on the GPU
_running: set[str] = set()
_running_lock = threading.Lock()


def start(ctx: Context, job_id: str, copy_ids: list[str] | None = None, *, join: bool = False) -> bool:
    """Read the pending (or given) copies in a background thread. False when this job already runs, unless join:
    the copies then wait their turn in the reading under way."""
    def mark(job):
        job["status"] = "running"
        job.pop("error", None)
        for c in job["copies"]:
            if (copy_ids and c["id"] in copy_ids) or (not copy_ids and c.get("status") in {"pending", "error"}):
                c["status"] = "queued"
    with _running_lock:   # held while marking: the reading under way cannot end between the check and the mark
        running = job_id in _running
        if running and not join:
            return False
        ctx.store.update(job_id, mark)
        _running.add(job_id)
    if not running:
        threading.Thread(target=_run, args=(ctx, job_id), daemon=True, name=f"correction-{job_id}").start()
    return True


def is_running(job_id: str) -> bool:
    with _running_lock:
        return job_id in _running


def any_running() -> bool:
    with _running_lock:
        return bool(_running)


def _run(ctx: Context, job_id: str) -> None:
    def end(fn: Callable[[dict], None]) -> None:   # call with _running_lock held
        ctx.store.update(job_id, fn)
        _running.discard(job_id)
    try:
        while True:
            job = ctx.store.load(job_id)
            todo = next((c for c in job["copies"] if c.get("status") == "queued"), None)
            if todo is None:
                with _running_lock:
                    if any(c.get("status") == "queued" for c in ctx.store.load(job_id)["copies"]):
                        continue   # copies added just now
                    end(lambda j: j.update(status="done" if not j.get("error") else "error"))
                return
            ctx.store.update(job_id, lambda j: _set(j, todo["id"], status="running"))
            try:
                if ctx.manual:
                    result = {**process_copy(ctx, job, todo), "model": ""}
                else:
                    with _queue_lock:
                        result = process_copy(ctx, job, todo)
                ctx.store.update(job_id, lambda j: _set(j, todo["id"], status="done", error=None, **result))
            except Exception as exc:  # noqa: BLE001 - shown on the copy, the next one goes on
                ctx.store.update(job_id, lambda j, e=exc: _set(j, todo["id"], status="error", error=str(e)))
                if isinstance(exc, OllamaError) and "injoignable" in str(exc):
                    def stop(j, e=exc):
                        for c in j["copies"]:
                            if c.get("status") == "queued":
                                c["status"] = "pending"
                        j.update(status="error", error=str(e))
                    with _running_lock:
                        end(stop)
                    return
    except Exception as exc:  # noqa: BLE001
        with _running_lock:
            try:
                end(lambda j: j.update(status="error", error=str(exc)))
            except Exception:  # noqa: BLE001
                _running.discard(job_id)


def _set(job: dict, copy_id: str, **kw) -> None:
    for c in job["copies"]:
        if c["id"] == copy_id:
            for k, v in kw.items():
                if v is None:
                    c.pop(k, None)
                else:
                    c[k] = v


def _ollama(ctx: Context) -> Any:
    if ctx.manual:
        return NoAI()
    return Ollama(ctx.settings["url"], ctx.settings.get("timeout_s", 600))


def _pages(ctx: Context, job_dir: Path, name: str) -> tuple[list[str], list[Path]]:
    """(text per page, page images) of one file; images only for scans and photos."""
    src = job_dir / "files" / name
    ext = src.suffix.lower()
    pages_dir = job_dir / "pages"
    pages_dir.mkdir(exist_ok=True)
    if ext == ".pdf":
        texts = pdf_text_pages(src)
        images = render_pdf(src, pages_dir, Path(name).stem, ctx.settings.get("dpi", 150))
        return (texts if not is_scanned(texts) else []), images
    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        dest = pages_dir / f"{Path(name).stem}-p1{ext}"
        shutil.copy2(src, dest)
        return [], [dest]
    return [], []


def process_copy(ctx: Context, job: dict, copy: dict) -> dict[str, Any]:
    jd = ctx.store.job_dir(job["id"])
    if job["kind"] == "exam":
        return _process_exam(ctx, jd, copy)
    return _process_lab(ctx, jd, copy)


def _page_list(texts: list[str], images: list[Path]) -> list[tuple[str, Path | None]]:
    """(text, image) of each page of one file: a typed PDF has both, a scan or a photo only the image."""
    n = max(len(texts), len(images))
    return [(texts[i] if i < len(texts) else "", images[i] if i < len(images) else None) for i in range(n)]


def _read_pages(ctx: Context, ai: Ollama, pages: list[tuple[str, Path | None]], version: int | None,
                makeup: bool) -> tuple[list[dict], list[int], int | None]:
    """(what was read on each page, pages the model looped on, the version seen when it was not known).

    Every page is LOOKED at, not only read as text: a typed PDF often carries what its text misses (answers written by
    hand or with a stylus over the printed questions, a graph, a diagram, a circled letter). The vision model gets the
    page image, and the page's text when there is one to help it read the typed parts.
    A scan says that it is a reprise only once a page is read (the cover, usually): the pages are then read again with
    the questions of the reprise, which are not those of the regular exam."""
    assert ctx.exam
    schema = READ_SCHEMA_MAKEUP if makeup else READ_SCHEMA
    asked = version or next(iter(ctx.exam))
    seen = None
    raw_pages: list[dict] = []
    unread: list[int] = []      # the model looped on these: the others are kept, the teacher reads these
    i = 0
    while i < len(pages):
        t, p = pages[i]
        i += 1
        structure = structure_prompt(ctx.exam[asked])
        source = "texte" if p is None else "texte + image" if t else "image"
        try:
            if p is not None:
                out = ai.chat(ctx.settings["vision_model"], read_prompt(structure, i, len(pages), t, image=True, makeup=makeup),
                              system=READ_SYSTEM, images=[p.read_bytes()], schema=schema)
            else:   # no image of the page (no PDF renderer): the text alone
                out = ai.chat(ctx.settings["text_model"], read_prompt(structure, i, len(pages), t, makeup=makeup),
                              system=READ_SYSTEM, schema=schema)
        except OllamaLoop:
            unread.append(i)
            if len(unread) == len(pages):   # nothing was read at all
                raise
            continue
        out = out if isinstance(out, dict) else {}
        if version is None and seen is None:
            n = out.get("version")
            if makeup and out.get("makeup") is True:
                seen = _makeup_version(ctx.exam, n)
            elif isinstance(n, int) and n in ctx.exam and not is_makeup(n):
                seen = n
            if is_makeup(seen) and seen != asked:
                asked, i, raw_pages, unread = seen, 0, [], []
                continue
        raw_pages.append({"page": i, "source": source, **out})
    return raw_pages, unread, seen


def _process_exam(ctx: Context, jd: Path, copy: dict) -> dict[str, Any]:
    assert ctx.exam
    ai = _ollama(ctx)
    texts: list[str] = []
    images: list[Path] = []
    pages: list[tuple[str, Path | None]] = []
    for f in copy["files"]:
        t, im = _pages(ctx, jd, f)
        texts += t
        images += im
        pages += _page_list(t, im)
    with_makeup = any(is_makeup(v) for v in ctx.exam)
    # the version the teacher chose is kept when the copy is read again
    chosen = copy.get("version") if copy.get("version_source") == "professeur" and copy.get("version") in ctx.exam else None
    version = chosen or (printed_version(texts, ctx.exam, ctx.version_label) if texts else None)
    if len(ctx.exam) == 1:
        version = next(iter(ctx.exam))
    if version not in ctx.exam:   # nothing printed, or a number this exam does not have
        version = None
    raw_pages, unread, seen = _read_pages(ctx, ai, pages, version, with_makeup)
    version = version or seen
    reads: dict[tuple[int, str], dict] = {}
    student = ""
    team: list[str] = []
    for rp in raw_pages:
        student = student or str(rp.get("student_name") or "").strip()
        team += [str(x) for x in rp.get("team_members") or [] if isinstance(x, str)]
        for a in rp.get("answers") or []:
            try:
                k = (int(a.get("question")), str(a.get("part") or "").strip().lower().rstrip(")"))
            except (TypeError, ValueError):
                continue
            a = {**a, "part": k[1], "page": rp["page"], "confidence": max(0.0, min(1.0, float(a.get("confidence") or 0)))}
            if k not in reads or a["confidence"] > reads[k]["confidence"]:
                reads[k] = a
    version_source = "professeur" if chosen else "texte" if version and texts else ("ia" if version else "")
    if version is None:
        version = next(iter(ctx.exam))
        version_source = "défaut"
    demarche = merge_demarche(raw_pages)
    result = grade_exam(ctx.exam[version], list(reads.values()), {}, ctx.settings["tolerance_pct"],
                        ctx.settings["min_confidence"], demarche, ctx.ai_points)
    if version_source == "défaut" and len(ctx.exam) > 1:
        result["flags"] += 1
    try:
        comments = CN.draft_comments(ai, ctx.settings["vision_model"], result, demarche, images)
    except OllamaError:      # the copy is read and graded: the comments can be asked for again
        comments = {}
    read = {"result": result, "ai_comments": comments, "comments": copy.get("comments")}
    CN.part_comments(read)
    return {"ai_comments": comments, "version": version, "version_source": version_source,
            "read_version": version, "reads": list(reads.values()), "demarche": demarche,
            "raw": raw_pages, "unread_pages": unread, "pages": [p.name for p in images], "overrides": {},
            "student": (copy.get("student") if copy.get("student_from") else "") or student or copy.get("student") or "",
            "result": result, **_team(copy, team),
            "model": ctx.settings["vision_model"] if images else ctx.settings["text_model"]}


def _process_lab(ctx: Context, jd: Path, copy: dict) -> dict[str, Any]:
    lab = ctx.lab
    assert lab is not None
    if not lab.grid:
        raise CorrectionError("Ce travail à remettre n'a pas de grille d'évaluation")
    ai = _ollama(ctx)
    chunks: list[str] = []
    images: list[Path] = []
    sheets: dict[str, list[str]] = {}
    lines: list[list[tuple[float, float, str]]] = []   # text runs of each page image, to place a quoted comment
    unread: list[int] = []      # the model looped on these pages: the teacher reads them
    loop: OllamaLoop | None = None

    def look(prompt: str, image: Path, page: int, unknown: str) -> str:
        nonlocal loop
        try:
            return ai.chat(ctx.settings["vision_model"], prompt, images=[image.read_bytes()])
        except OllamaLoop as exc:
            loop = exc
            unread.append(page)
            return unknown

    for f in copy["files"]:
        ext = Path(f).suffix.lower()
        if ext in {".xlsx", ".xlsm", ".csv", ".txt"}:
            chunks.append(f"## Données ({f})\n" + sheet_text(jd / "files" / f))
            if ext in CV.SHEET_EXT:
                sheets[f] = CV.sheet_names(jd / "files" / f)
            if ext in {".xlsx", ".xlsm"}:   # what is drawn over the cells: openpyxl does not read it
                drawn = workbook_drawings_text(jd / "files" / f, ai, ctx.settings["vision_model"])
                if drawn:
                    chunks.append(f"## Graphiques, zones de texte et images du classeur ({f})\n" + drawn)
                else:   # charts on a sheet of their own (chart sheet) are not anchored to cells
                    charts = VS.xlsx_charts(jd / "files" / f)
                    if charts:
                        chunks.append(f"## Graphiques du classeur ({f})\n" + "\n\n".join(charts))
            continue
        texts, im = _pages(ctx, jd, f)
        first = len(images) + 1      # pages are numbered across the copy, as the viewer shows them
        images += im
        runs = CV.pdf_lines(jd / "files" / f) if texts and ext == ".pdf" else []
        lines += [runs[i] if i < len(runs) else [] for i in range(len(im))]
        if texts:
            chunks.append(f"## Rapport ({f})\n" + "\n\n".join(f"### Page {first + i}\n{t}" for i, t in enumerate(texts)))
            # the text of a typed report says nothing of its graphs, figures and tables drawn as pictures: the vision
            # model looks at each page that has one, and describes it
            visual = VS.pdf_visual_pages(jd / "files" / f) if ext == ".pdf" else set()
            for i in sorted(visual):
                if i < len(im):
                    t = look(FIGURES_PROMPT, im[i], first + i, UNREAD_FIGURES)
                    if t.strip():
                        chunks.append(f"## Figures et graphiques ({f}), Page {first + i}\n{t}")
        else:   # scanned report: the vision model transcribes it first
            for i, p in enumerate(im):
                t = look(TRANSCRIBE_PROMPT, p, first + i, UNREAD_TEXT)
                chunks.append(f"## Rapport ({f}), Page {first + i}\n{t}")
    if loop is not None and len(unread) == len(images) and not sheets and not any(lines):   # nothing was read at all
        raise loop
    report = "\n\n".join(chunks)
    out = ai.chat(ctx.settings["text_model"],
                  lab_prompt(lab, report, ctx.store.lab_examples(lab.id, grid=lab.grid), ctx.variant),
                  system=LAB_SYSTEM, schema=LAB_SCHEMA, num_ctx=32768)
    out = out if isinstance(out, dict) else {}
    drafted = [c for c in out.get("criteria") or [] if isinstance(c, dict)]
    for c in drafted:
        a = draft_anchor(c, len(images), sheets, lines)
        if a:
            c["anchor"] = a
    result = grade_lab(lab, drafted, {}, ctx.settings["min_confidence"], ctx.ai_points)
    missing = missing_files(lab, ctx.variant, copy["files"])
    if missing:
        result["missing_files"] = missing
    (jd / "text").mkdir(exist_ok=True)
    (jd / "text" / f"{copy['id']}.txt").write_text(report, encoding="utf-8")
    return {"drafted": drafted, "summary": str(out.get("summary") or ""), "summary_auto": str(out.get("summary") or ""),
            "pages": [p.name for p in images], "unread_pages": unread, "sheets": sheets, "overrides": {}, "anchors": {},
            "student": (copy.get("student") if copy.get("student_from") else "") or str(out.get("student_name") or "").strip()
            or copy.get("student") or "",
            "result": result, **_team(copy, out.get("team_members")), "model": ctx.settings["text_model"]}


MAX_WORKBOOK_IMAGES = 6   # pictures pasted in a workbook described by the vision model, per file


def _linear_fit(xs: list, ys: list) -> tuple[float, float, float] | None:
    pts = [(x, y) for x, y in zip(xs, ys) if isinstance(x, (int, float)) and isinstance(y, (int, float))]
    if len(pts) < 2:
        return None
    n = len(pts)
    mx, my = sum(x for x, _ in pts) / n, sum(y for _, y in pts) / n
    sxx = sum((x - mx) ** 2 for x, _ in pts)
    if not sxx:
        return None
    a = sum((x - mx) * (y - my) for x, y in pts) / sxx
    b = my - a * mx
    syy = sum((y - my) ** 2 for _, y in pts)
    r2 = 1 - sum((y - (a * x + b)) ** 2 for x, y in pts) / syy if syy else 1.0
    return a, b, r2


def _chart_lines(ch: dict) -> list[str]:
    out = [f"Graphique ({ch.get('type_label') or 'type inconnu'})" + (f" « {ch['title']} »" if ch.get("title") else "")]
    axes = [f"axe horizontal : {ch['x_title']}" if ch.get("x_title") else "", f"axe vertical : {ch['y_title']}" if ch.get("y_title") else ""]
    if any(axes):
        out.append(" ; ".join(a for a in axes if a))
    for sr in ch.get("series") or []:
        xs, ys = sr.get("x") or [], sr.get("y") or []
        pts = [f"({VS._num(str(x))} ; {VS._num(str(y))})" if xs else VS._num(str(y)) for x, y in zip(xs or ys, ys) if y is not None]
        more = f" … ({len(pts)} points)" if len(pts) > VS.MAX_POINTS else ""
        out.append(f"Série « {sr.get('name')} » : {', '.join(pts[:VS.MAX_POINTS])}{more}" if pts else f"Série « {sr.get('name')} » (sans valeurs)")
        t = sr.get("trend")
        if t:
            shown = [w for w, k in (("équation affichée", "show_eq"), ("R² affiché", "show_r2")) if t.get(k)]
            line = f"  Courbe de tendance {t.get('label') or ''}".rstrip() + (f" ({', '.join(shown)})" if shown else "")
            fit = _linear_fit(xs, ys) if t.get("type") == "linear" else None
            if fit:   # what Excel shows on the chart: the AI can compare it with the slope the student reports
                line += f" : y = {fit[0]:.4g}x {'-' if fit[1] < 0 else '+'} {abs(fit[1]):.4g}, R² = {fit[2]:.4f}"
            out.append(line)
        if sr.get("error_bars"):
            out.append("  Barres d'erreur")
    return out


def workbook_drawings_text(path: Path, ai: Any, vision_model: str) -> str:
    """The charts (from their data), text boxes and pictures (described by the vision model) of a workbook, each
    with the sheet and the cell where it sits: a text box is often where the student writes the analysis."""
    try:
        sheets = CV.sheet_grid(path)["sheets"]
    except Exception:  # noqa: BLE001
        return ""
    out: list[str] = []
    n_img = 0
    for sh in sheets:
        for d in sh.get("drawings") or []:
            where = f"feuille « {sh['name']} », près de la cellule {CV.col_letter(d['from']['col'] + 1)}{d['from']['row'] + 1}"
            if d["kind"] == "text":
                out.append(f"### Zone de texte ({where})\n{d.get('text', '')}")
            elif d["kind"] == "chart" and d.get("chart"):
                out.append(f"### Graphique ({where})\n" + "\n".join(_chart_lines(d["chart"])))
            elif d["kind"] == "image" and d.get("src"):
                n_img += 1
                if n_img > MAX_WORKBOOK_IMAGES:
                    continue
                try:
                    raw = base64.b64decode(d["src"].split(",", 1)[1])
                    t = ai.chat(vision_model, FIGURES_PROMPT, images=[raw])
                except Exception:  # noqa: BLE001
                    t = ""
                out.append(f"### Image ({where})\n{t.strip() or 'image insérée (non décrite)'}")
    if n_img > MAX_WORKBOOK_IMAGES:
        out.append(f"{n_img - MAX_WORKBOOK_IMAGES} autre(s) image(s) non décrite(s)")
    return "\n\n".join(out)


def draft_anchor(c: dict, n_pages: int, sheets: dict[str, list[str]],
                 lines: list[list[tuple[float, float, str]]]) -> dict[str, Any] | None:
    """Where the AI says a comment belongs: a cell it names, else the page it names (at the height of its quote
    when the quote is found in the PDF's text), else wherever its quote is found."""
    if sheets and CV.clean_cell(c.get("cell")):
        a = CV.clean_anchor({"file": next((f for f in sheets if str(c.get("sheet") or "") in sheets[f]), ""),
                             "sheet": c.get("sheet"), "cell": c.get("cell")}, n_pages, sheets)
        if a:
            return a
    try:
        page = int(c.get("page"))
    except (TypeError, ValueError):
        page = 0
    hit = CV.locate_quote(lines, str(c.get("quote") or ""), page - 1 if page else None) if lines else None
    if hit and (not page or hit[0] == page - 1):
        return {"page": hit[0] + 1, "y": hit[1]}
    if 1 <= page <= n_pages:
        return {"page": page}
    return {"page": hit[0] + 1, "y": hit[1]} if hit else None


def _sheets_of(ctx: Context, job: dict, copy: dict) -> dict[str, list[str]]:
    if "sheets" not in copy:   # a copy read before the viewer existed
        jd = ctx.store.job_dir(job["id"])
        copy["sheets"] = {f: CV.sheet_names(jd / "files" / f) for f in copy.get("files") or []
                          if Path(f).suffix.lower() in CV.SHEET_EXT}
    return copy["sheets"]


# ------------------------------------------------------------------ teacher's review
def review(ctx: Context, job: dict, copy: dict, payload: dict[str, Any]) -> dict[str, Any]:
    """Apply the teacher's edits (student, version, corrected reads, points, comments) and grade again."""
    if "student" in payload:
        copy["student"] = str(payload["student"] or "").strip()[:120]
    if "members" in payload:   # the teacher's list wins over the AI's from now on (an empty list: no team)
        m = clean_members(payload["members"])
        copy["members"] = m if len(m) > 1 else []
        copy["members_from"] = "professeur"
        if copy.get("confirmed") and "confirmed" not in payload:   # the results follow at the next sync
            copy["confirmed_at"] = dt.datetime.now().isoformat(timespec="seconds")
    if "summary" in payload:
        copy["summary"] = str(payload["summary"] or "")
    if payload.get("note") is not None:
        CN.set_note(copy, payload["note"], len(copy.get("pages") or []), _sheets_of(ctx, job, copy))
    if job["kind"] == "exam":
        assert ctx.exam
        if payload.get("version") is not None:
            v = int(payload["version"])
            if v not in ctx.exam:
                raise CorrectionError(f"{version_name(v)} inconnue pour cet examen")
            if v != copy.get("version"):
                copy["version_source"] = "professeur"
            copy["version"] = v
        if isinstance(payload.get("reads"), list):
            copy["reads"] = [{"question": int(r["question"]), "part": str(r.get("part") or ""),
                              "value": str(r.get("value") or ""), "unit": str(r.get("unit") or ""),
                              "choice": str(r.get("choice") or ""), "page": r.get("page"), "y": _frac(r.get("y")),
                              "confidence": float(r.get("confidence", 1) or 0)}
                             for r in payload["reads"] if r.get("question") is not None]
        if isinstance(payload.get("demarche"), list):   # the teacher ticks the steps really done
            copy["demarche"] = [{"question": k[0], "part": k[1], "step": k[2], "found": bool(d.get("found")),
                                 "confidence": max(0.0, min(1.0, float(d.get("confidence", 1) or 0))), "page": d.get("page")}
                                for d in payload["demarche"] if isinstance(d, dict) and (k := _demarche_key(d))]
        if isinstance(payload.get("overrides"), dict):
            copy["overrides"] = {str(k): float(v) for k, v in payload["overrides"].items() if v is not None}
        version = copy.get("version") or next(iter(ctx.exam))
        if version not in ctx.exam:   # its record was deleted: never graded with another key
            raise CorrectionError(f"Le corrigé de « {version_name(version)} » n'existe plus : générez de nouveau l'examen ou choisissez une autre version")
        copy["result"] = grade_exam(ctx.exam[version], copy.get("reads") or [], copy.get("overrides") or {},
                                    ctx.settings["tolerance_pct"], ctx.settings["min_confidence"], copy.get("demarche"),
                                    ctx.ai_points)
        if isinstance(payload.get("comments"), dict):
            CN.set_part_comments(copy, payload["comments"])
        CN.part_comments(copy)
    else:
        if isinstance(payload.get("overrides"), dict):
            copy["overrides"] = {str(k): {kk: vv for kk, vv in (v or {}).items() if kk in {"points", "comment"}}
                                 for k, v in payload["overrides"].items()}
        copy["result"] = grade_lab(ctx.lab, copy.get("drafted") or [], copy.get("overrides") or {},
                                   ctx.settings["min_confidence"], ctx.ai_points)
        missing = missing_files(ctx.lab, ctx.variant, copy.get("files") or [])
        if missing:
            copy["result"]["missing_files"] = missing
    if isinstance(payload.get("anchors"), dict):   # the teacher moved comments on the copy: key → anchor (None: AI's)
        n_pages, sheets = len(copy.get("pages") or []), _sheets_of(ctx, job, copy)
        anchors = dict(copy.get("anchors") or {})
        for k, a in payload["anchors"].items():
            k = str(k)[:20]
            a = CV.clean_anchor(a, n_pages, sheets) if a is not None else None
            if a is None:
                anchors.pop(k, None)
            else:
                anchors[k] = a
        copy["anchors"] = anchors
    if "confirmed" in payload:
        copy["confirmed"] = bool(payload["confirmed"])
        copy["confirmed_at"] = dt.datetime.now().isoformat(timespec="seconds") if copy["confirmed"] else None
        if copy["confirmed"]:
            _record_training(ctx, job, copy)
    return copy


def regrade(ctx: Context, job: dict) -> None:
    """Grade every read copy again against the key in ctx (the barème was edited). No new AI call."""
    assert ctx.exam
    for c in job.get("copies") or []:
        if c.get("status") != "done" or c.get("version") is None:
            continue
        if is_makeup(c["version"]) and c["version"] not in ctx.exam:   # the reprise's record was deleted
            continue
        v = c["version"] if c["version"] in ctx.exam else next(iter(ctx.exam))
        c["version"] = v
        c["result"] = grade_exam(ctx.exam[v], c.get("reads") or [], c.get("overrides") or {},
                                 ctx.settings["tolerance_pct"], ctx.settings["min_confidence"], c.get("demarche"),
                                 ctx.ai_points)
        CN.part_comments(c)
        if c.get("confirmed"):   # the points changed: the results follow at the next sync
            c["confirmed_at"] = dt.datetime.now().isoformat(timespec="seconds")


def regrade_lab(ctx: Context, job: dict) -> None:
    """Grade every read lab copy again (the « note de l'IA » switch changed). No new AI call: the AI's proposed
    points were kept with its comments."""
    for c in job.get("copies") or []:
        if c.get("status") != "done":
            continue
        c["result"] = grade_lab(ctx.lab, c.get("drafted") or [], c.get("overrides") or {},
                                ctx.settings["min_confidence"], ctx.ai_points)
        missing = missing_files(ctx.lab, ctx.variant, c.get("files") or [])
        if missing:
            c["result"]["missing_files"] = missing
        if c.get("confirmed"):
            c["confirmed_at"] = dt.datetime.now().isoformat(timespec="seconds")


def comment_again(ctx: Context, job: dict, copy: dict) -> dict[str, dict]:
    """New AI comments for the parts of a copy already read, as it is graded now."""
    jd = ctx.store.job_dir(job["id"])
    with _queue_lock:
        return CN.draft_comments(_ollama(ctx), ctx.settings["vision_model"], copy.get("result") or {},
                                 copy.get("demarche") or [], [jd / "pages" / p for p in copy.get("pages") or []])


def _changed(model_reads: dict[tuple[int, str], dict], teacher: list[dict]) -> list[str]:
    """The answers the teacher had to fix: the most useful examples for fine-tuning."""
    def sig(r: dict | None) -> tuple:
        r = r or {}
        return (str(r.get("value") or "").strip(), str(r.get("unit") or "").strip(), str(r.get("choice") or "").strip().upper())
    t = {(int(r["question"]), str(r.get("part") or "")): r for r in teacher}
    keys = set(t) | set(model_reads)
    return sorted(f"{q}/{p}" for q, p in keys if sig(t.get((q, p))) != sig(model_reads.get((q, p))))


def _record_training(ctx: Context, job: dict, copy: dict) -> None:
    """The teacher's confirmed copy, as an example for a later fine-tuning (docs/correction_ia.md)."""
    jd = ctx.store.job_dir(job["id"])
    ex_id = f"{job['id']}/{copy['id']}"
    keep = ctx.store.training / "files"     # kept when the correction is deleted: the examples stay usable
    keep.mkdir(parents=True, exist_ok=True)

    def kept(src: Path) -> str:
        dest = keep / f"{job['id']}_{copy['id']}_{src.name}"
        if src.is_file() and not dest.exists():
            shutil.copy2(src, dest)
        return str(dest) if dest.exists() else ""
    if job["kind"] == "exam":
        model_reads = {(int(r["question"]), str(r.get("part") or "")): r
                       for p in copy.get("raw") or [] for r in (p.get("answers") or []) if r.get("question") is not None}
        teacher = [{k: r.get(k) for k in ("question", "part", "value", "unit", "choice", "page")}
                   for r in copy.get("reads") or []]
        structure = structure_prompt(ctx.exam[copy.get("version") or next(iter(ctx.exam))]) if ctx.exam else ""
        ctx.store.add_training("exam_reads", {
            "id": ex_id, "date": dt.date.today().isoformat(), "model": copy.get("model"),
            "pages": [x for x in (kept(jd / "pages" / p) for p in copy.get("pages") or []) if x],
            "structure": structure, "version": copy.get("version"),
            "model_reads": list(model_reads.values()), "teacher": {"student_name": copy.get("student"), "version": copy.get("version"), "answers": teacher},
            "changed": _changed(model_reads, teacher),
            "model_demarche": merge_demarche(copy.get("raw") or []),
            "teacher_demarche": [{k: d.get(k) for k in ("question", "part", "step", "found")} for d in copy.get("demarche") or []],
        })
    else:
        res = copy.get("result") or {}
        report = jd / "text" / f"{copy['id']}.txt"
        ctx.store.add_training("lab_feedback", {
            "id": ex_id, "date": dt.date.today().isoformat(), "model": copy.get("model"), "lab": job.get("lab"),
            "variant": job.get("variant") or "",
            "lab_title": ctx.lab.title if ctx.lab is not None else "",
            "grid": [g.to_dict() for g in ctx.lab.grid] if ctx.lab is not None else [],
            "report_file": kept(report),
            "model_output": {"criteria": copy.get("drafted") or [], "summary": copy.get("summary_auto") or ""},
            "teacher": {"criteria": [{"index": c["index"], "points": c["points"], "comment": c["comment"]}
                                     for c in res.get("criteria") or []], "summary": copy.get("summary") or ""},
        })


# ------------------------------------------------------------------ grades export
def grades_csv(job: dict) -> str:
    """One row per student: a copy handed in by a team gives the same points to each member."""
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";")
    copies = [c for c in job.get("copies") or [] if c.get("result")]
    teams = any(c.get("members") for c in copies)
    team_head = ["Équipe"] if teams else []

    def team(c: dict) -> list[str]:
        return [" ; ".join(c["members"]) if c.get("members") else ""] if teams else []

    if job["kind"] == "exam":
        nums = []
        for c in copies:
            for q in c["result"]["questions"]:
                if q["number"] not in nums:
                    nums.append(q["number"])
        w.writerow(["Étudiant", *team_head, "Fichier", "Version", *[f"Q{n}" for n in nums], "Total", "Sur", "Confirmée"])
        for c in copies:
            per = {q["number"]: q["score"] for q in c["result"]["questions"]}
            for m in members_of(c):
                w.writerow([m, *team(c), " + ".join(c["files"]),
                            version_name(c["version"]) if is_makeup(c.get("version")) else c.get("version", ""),
                            *[_fr(per.get(n, "")) for n in nums], _fr(c["result"]["total"]), _fr(c["result"]["max"]),
                            "oui" if c.get("confirmed") else "non"])
    else:
        crit = copies[0]["result"]["criteria"] if copies else []
        w.writerow(["Étudiant", *team_head, "Fichier", *[c["criterion"] for c in crit], "Total", "Sur", "Commentaire",
                    "Confirmée"])
        for c in copies:
            for m in members_of(c):
                w.writerow([m, *team(c), " + ".join(c["files"]), *[_fr(x["points"]) for x in c["result"]["criteria"]],
                            _fr(c["result"]["total"]), _fr(c["result"]["max"]), c.get("summary", ""),
                            "oui" if c.get("confirmed") else "non"])
    return "\ufeff" + buf.getvalue()   # BOM: Excel opens the accents right


def _fr(x: Any) -> str:
    if isinstance(x, float):
        return (f"{x:g}").replace(".", ",")
    return str(x)


def as_dict(q: QuestionKey) -> dict[str, Any]:
    return asdict(q)
