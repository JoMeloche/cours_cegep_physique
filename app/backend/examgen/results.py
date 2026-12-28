"""Résultats et statistiques: the marks of every corrected exam and lab, and what they say.

A *result set* (« évaluation corrigée ») holds the marks of one generated exam (an export folder, regular or
reprise) or of one lab in one semester. Its rows are the students: their group, their teacher, the version they
wrote and their points per question part (or per criterion of a lab grid). Rows come from two places:

- the Correction assistée: every copy the teacher confirms is copied here (and stays when the correction is
  deleted);
- the teacher: typed in the grid, or pasted from Excel / a CSV file.

The structure of the exam (questions, parts, points per version) is copied into the set when it is made, so the
statistics still work after the export folder is cleaned up.

Everything lives in <library>/.resultats/, outside git: these are students' marks.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import re
import statistics as st
import threading
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable

from . import csvsafe

PASS_PCT = 60.0                 # la note de passage au collégial
_ID_RE = re.compile(r"^[a-f0-9]{12}$")
NO_TEACHER = "Non précisé"
NO_GROUP = ""


class ResultsError(ValueError):
    pass


# ------------------------------------------------------------------ helpers
def session_key(code: str) -> tuple[int, int]:
    """A25 < H26 < E26 < A26: chronological order of semester codes."""
    m = re.match(r"^([A-Za-z])(\d{2})$", str(code or ""))
    if not m:
        return (9999, 9)
    return (int(m.group(2)), {"H": 0, "E": 1, "A": 2}.get(m.group(1).upper(), 3))


def _num(x: Any) -> float | None:
    if x is None or x == "" or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x) if math.isfinite(x) else None
    s = str(x).strip().replace("\xa0", "").replace(" ", "").replace(",", ".")
    if not s:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def norm_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(sorted(re.findall(r"[a-z0-9]+", s)))


def clean_da(x: Any) -> str:
    """The student's numéro de DA (matricule) as typed: digits kept, « 2 345 678 » -> « 2345678 »."""
    s = str(x or "").strip()
    if re.fullmatch(r"\d+([.,]0+)?", s):   # 2345678.0 from a spreadsheet
        s = re.split(r"[.,]", s)[0]
    return re.sub(r"[\s\-]", "", s)[:20]


def exam_label(number: Any, makeup: bool = False) -> str:
    base = "Examen final" if str(number) == "final" else f"Examen {number}" if number not in (None, "") else "Examen"
    return base + (" (reprise)" if makeup else "")


# ------------------------------------------------------------------ structure of an evaluation
def exam_structure(lib, record: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """{"1": [{number, question_id, title, topic, type, points, parts: [{key, label, points}]}]} per version."""
    from .correction import exam_key
    keys = exam_key(lib, record)
    topics: dict[tuple[int, int], str] = {}
    for v in record.get("versions") or []:
        for i, item in enumerate(v.get("placed") or [], start=1):
            t = item.get("topic")
            if not t:
                try:
                    t = lib.get(item["question_id"]).topic
                except (KeyError, AttributeError):
                    t = ""
            topics[(int(v.get("number") or 0), i)] = str(t or "")
    return key_structure(keys, topics)


def key_structure(keys: dict[int, list[Any]], topics: dict[tuple[int, int], str] | None = None
                  ) -> dict[str, list[dict[str, Any]]]:
    """The structure of a result set from an answer key ({version: [QuestionKey]})."""
    topics = topics or {}
    out: dict[str, list[dict[str, Any]]] = {}
    for vnum, qs in keys.items():
        out[str(vnum)] = [{
            "number": q.number, "question_id": q.question_id, "title": q.title, "type": q.type,
            "topic": topics.get((vnum, q.number), ""), "points": q.points, "section": q.section,
            "parts": [{"key": p.key, "label": p.label, "points": p.points} for p in q.parts],
        } for q in qs]
    return out


def lab_structure(lab) -> list[dict[str, Any]]:
    return [{"index": i, "criterion": g.criterion, "points": float(g.points)} for i, g in enumerate(lab.grid, start=1)]


def columns(rs: dict[str, Any]) -> list[dict[str, Any]]:
    """The score columns of the grid: « 1/a », « 2/ » … (union over versions), or « 1 », « 2 » … for a lab."""
    if rs["kind"] == "lab":
        return [{"key": str(c["index"]), "label": c["criterion"], "points": c["points"], "short": f"C{c['index']}"}
                for c in rs.get("criteria") or []]
    seen: dict[str, dict[str, Any]] = {}
    for qs in (rs.get("versions") or {}).values():
        for q in qs:
            for p in q["parts"]:
                k = f"{q['number']}/{p['key']}"
                if k not in seen:
                    seen[k] = {"key": k, "number": q["number"], "part": p["key"], "points": p["points"],
                               "short": f"Q{q['number']}{p['key']}", "label": p["label"]}
    return sorted(seen.values(), key=lambda c: (c["number"], c["part"]))


def version_max(rs: dict[str, Any], version: Any) -> float:
    if rs["kind"] == "lab":
        return sum(c["points"] for c in rs.get("criteria") or [])
    qs = _version(rs, version)
    return sum(p["points"] for q in qs for p in q["parts"])


def _version(rs: dict[str, Any], version: Any) -> list[dict[str, Any]]:
    vs = rs.get("versions") or {}
    if not vs:
        return []
    return vs.get(str(version)) or vs[sorted(vs, key=lambda x: int(x) if x.isdigit() else 0)[0]]


# ------------------------------------------------------------------ rows
def clean_row(rs: dict[str, Any], r: dict[str, Any]) -> dict[str, Any]:
    """A student row as the teacher sent it, checked against the structure."""
    name = str(r.get("name") or "").strip()[:120]
    if not name:
        raise ResultsError("Chaque ligne doit avoir le nom de l'étudiant")
    row: dict[str, Any] = {
        "id": str(r.get("id") or "") or uuid.uuid4().hex[:10], "name": name,
        "group": str(r.get("group") or "").strip()[:20], "teacher": str(r.get("teacher") or "").strip()[:80],
        "da": clean_da(r.get("da")),
        "absent": bool(r.get("absent")), "source": str(r.get("source") or "manuel"),
    }
    for k in ("synced", "job", "copy_name"):
        if r.get(k):
            row[k] = r[k]
    if rs["kind"] == "exam":
        vs = rs.get("versions") or {}
        v = r.get("version")
        v = str(int(v)) if _num(v) is not None else ""
        if v and vs and v not in vs:
            raise ResultsError(f"{name} : la version {v} n'existe pas pour cet examen")
        row["version"] = int(v) if v else (int(next(iter(vs))) if len(vs) == 1 else None)
    allowed = {c["key"]: c["points"] for c in columns(rs)}
    if rs["kind"] == "exam":
        allowed |= {f"{q['number']}/*": sum(p["points"] for p in q["parts"]) for qs in (rs.get("versions") or {}).values() for q in qs}
        if row["version"]:   # question 2 a) is not worth the same in versions made of different questions
            for q in _version(rs, row["version"]):
                allowed |= {f"{q['number']}/{p['key']}": p["points"] for p in q["parts"]}
                allowed[f"{q['number']}/*"] = sum(p["points"] for p in q["parts"])
    scores: dict[str, float] = {}
    for k, v in (r.get("scores") or {}).items():
        x = _num(v)
        if x is None:
            continue
        if k == "total":
            hi = version_max(rs, row.get("version"))
        elif k in allowed:
            hi = allowed[k]
        else:
            continue
        if x < 0 or x > hi + 1e-9:
            raise ResultsError(f"{name} : {x:g} points pour « {k} », le maximum est {hi:g}")
        scores[k] = x
    row["scores"] = scores
    return row


def row_result(rs: dict[str, Any], row: dict[str, Any]) -> dict[str, Any] | None:
    """{total, max, pct, items: [...]} of one student; None when absent or nothing was entered."""
    if row.get("absent"):
        return None
    sc = row.get("scores") or {}
    if not sc:
        return None
    items: list[dict[str, Any]] = []
    if rs["kind"] == "lab":
        maxi = version_max(rs, None)
        for c in rs.get("criteria") or []:
            k = str(c["index"])
            if "total" not in sc:
                items.append({"key": k, "item": c["criterion"], "label": c["criterion"], "pts": sc.get(k, 0.0),
                              "max": c["points"]})
        total = sc["total"] if "total" in sc else sum(i["pts"] for i in items)
    else:
        qs = _version(rs, row.get("version"))
        maxi = sum(p["points"] for q in qs for p in q["parts"])
        total = 0.0
        if "total" not in sc:
            for q in qs:
                whole = sc.get(f"{q['number']}/*")   # only the score of the whole question was entered
                q_max = sum(p["points"] for p in q["parts"])
                total += whole if whole is not None else sum(sc.get(f"{q['number']}/{p['key']}", 0.0) for p in q["parts"])
                for p in q["parts"]:
                    k = f"{q['number']}/{p['key']}"
                    items.append({"key": k, "number": q["number"], "question_id": q["question_id"], "title": q["title"],
                                  "topic": q.get("topic") or "", "type": q["type"], "part": p["key"], "label": p["label"],
                                  "pts": None if whole is not None else sc.get(k, 0.0), "max": p["points"],
                                  "q_pts": whole, "q_max": q_max})
        else:
            total = sc["total"]
    if maxi <= 0:
        return None
    return {"total": round(total, 2), "max": round(maxi, 2), "pct": round(100 * total / maxi, 2), "items": items}


def q_first(item: dict[str, Any], items: list[dict[str, Any]]) -> str:
    """The first part of a question in the list: the whole-question score is counted once."""
    return next(i["part"] for i in items if i["number"] == item["number"])


# ------------------------------------------------------------------ store
class Store:
    """<library>/.resultats/<id>.json"""

    def __init__(self, root: Path):
        self.dir = Path(root) / ".resultats"
        self._lock = threading.RLock()

    def path(self, set_id: str) -> Path:
        if not _ID_RE.match(set_id or ""):
            raise ResultsError("Évaluation introuvable")
        return self.dir / f"{set_id}.json"

    def load(self, set_id: str) -> dict[str, Any]:
        p = self.path(set_id)
        if not p.is_file():
            raise ResultsError("Évaluation introuvable")
        with self._lock:
            return json.loads(p.read_text(encoding="utf-8"))

    def save(self, rs: dict[str, Any]) -> dict[str, Any]:
        self.dir.mkdir(parents=True, exist_ok=True)
        rs["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            tmp = self.dir / f"{rs['id']}.json.tmp"
            tmp.write_text(json.dumps(rs, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path(rs["id"]))
        return rs

    def update(self, set_id: str, fn: Callable[[dict], None]) -> dict[str, Any]:
        with self._lock:
            rs = self.load(set_id)
            fn(rs)
            return self.save(rs)

    def all(self) -> list[dict[str, Any]]:
        out = []
        if self.dir.is_dir():
            for p in sorted(self.dir.glob("*.json")):
                try:
                    out.append(json.loads(p.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue
        return out

    def find(self, **match: Any) -> dict[str, Any] | None:
        for rs in self.all():
            if all((rs.get(k) or "") == (v or "") for k, v in match.items()):
                return rs
        return None

    def delete(self, set_id: str) -> bool:
        p = self.path(set_id)
        if p.is_file():
            p.unlink()
            return True
        return False


def new_exam_set(store: Store, lib, *, course: str, folder: str, record: dict[str, Any], makeup: bool,
                 session: str, groups: list[dict[str, str]] | None = None) -> dict[str, Any]:
    found = store.find(kind="exam", course=course, folder=folder, makeup=makeup)
    if found:
        return found
    rq = record.get("request") or {}
    profs = rq.get("professors") or ([rq["professor"]] if rq.get("professor") else [])
    rs = {"id": uuid.uuid4().hex[:12], "kind": "exam", "course": course, "folder": folder, "makeup": bool(makeup),
          "lab": "", "session": session, "exam_number": rq.get("exam_number"), "date": str(rq.get("date") or "")[:10],
          "title": f"{'Devoir ' + str(rq.get('exam_number')) if rq.get('material') == 'devoir' else exam_label(rq.get('exam_number'), makeup)} · {session}", "professors": [str(p) for p in profs],
          "groups": groups or [], "versions": exam_structure(lib, record), "students": [],
          "created_at": dt.datetime.now().isoformat(timespec="seconds")}
    return store.save(rs)


def typed_exam_set(store: Store, job: dict[str, Any], *, session: str,
                   groups: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """The result set of a correction graded with a barème typed by the teacher (no generated exam):
    found by the correction's id, its structure follows the barème."""
    from .correction import typed_key
    versions = key_structure(typed_key(job["key"]))
    found = store.find(kind="exam", job=job["id"])
    if found:
        if found.get("versions") != versions:
            found["versions"] = versions
            found["title"] = f"{job.get('title') or 'Examen'} · {session}"
            store.save(found)
        return found
    rs = {"id": uuid.uuid4().hex[:12], "kind": "exam", "course": job.get("course") or "", "folder": "",
          "makeup": False, "lab": "", "job": job["id"], "session": session, "exam_number": None,
          "date": str(job.get("created_at") or "")[:10], "title": f"{job.get('title') or 'Examen'} · {session}",
          "professors": [], "groups": groups or [], "versions": versions, "students": [],
          "created_at": dt.datetime.now().isoformat(timespec="seconds")}
    return store.save(rs)


def new_lab_set(store: Store, lab, *, session: str, professors: list[str] | None = None,
                groups: list[dict[str, str]] | None = None, variant: str = "") -> dict[str, Any]:
    """One set per lab, « travail à remettre » and semester: each way of handing in has its own grid.
    `lab` is the lab as marked for that variant (Lab.for_variant)."""
    found = store.find(kind="lab", lab=lab.id, variant=variant, session=session)
    if found:
        return found
    title = (f"Laboratoire {lab.number} : " if lab.number else "Laboratoire : ") + lab.title
    if variant:
        title += f" ({variant})"
    rs = {"id": uuid.uuid4().hex[:12], "kind": "lab", "course": lab.course, "folder": "", "makeup": False,
          "lab": lab.id, "variant": variant, "session": session, "exam_number": None, "date": "", "title": f"{title} · {session}",
          "professors": professors or [], "groups": groups or [], "criteria": lab_structure(lab), "students": [],
          "created_at": dt.datetime.now().isoformat(timespec="seconds")}
    return store.save(rs)


def summary(rs: dict[str, Any]) -> dict[str, Any]:
    res = [r for r in (row_result(rs, s) for s in rs.get("students") or []) if r]
    pcts = [r["pct"] for r in res]
    return {k: rs.get(k) for k in ("id", "kind", "course", "folder", "makeup", "lab", "variant", "session", "exam_number", "date",
                                     "title", "professors", "created_at", "updated_at")} | {
        "published": bool(rs.get("published")), "published_copies": bool((rs.get("published") or {}).get("copies")),
        "n_students": len(rs.get("students") or []), "n_graded": len(res),
        "n_from_correction": sum(1 for s in rs.get("students") or [] if str(s.get("source", "")).startswith("correction")),
        "mean": round(st.fmean(pcts), 1) if pcts else None,
    }


def publish(rs: dict[str, Any], on: bool, copies: bool = True) -> None:
    """Show this evaluation to the students who have an account (each their own row), with their corrected copy or
    not. Hidden until the teacher asks: marks being entered are not final."""
    if not on:
        rs.pop("published", None)
        return
    if not rs.get("course"):
        raise ResultsError("Choisissez d'abord le cours de cette évaluation (Correction assistée) : c'est lui qui la relie aux étudiants")
    rs["published"] = {"at": (rs.get("published") or {}).get("at") or dt.datetime.now().isoformat(timespec="seconds"), "copies": bool(copies)}


def set_students(rs: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    out, seen = [], set()
    for r in rows:
        row = clean_row(rs, r)
        if row["id"] in seen:
            row["id"] = uuid.uuid4().hex[:10]
        seen.add(row["id"])
        out.append(row)
    rs["students"] = out


# ------------------------------------------------------------------ from the Correction assistée
def copy_rows(job: dict[str, Any], copy: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per student of the copy: a team's copy gives each member the same points. The first member keeps
    the source of a copy handed in alone (« correction:<job>/<copy> »), the others get « #2 », « #3 »…"""
    res = copy.get("result") or {}
    if job["kind"] == "exam":
        scores = {f"{q['number']}/{p['key']}": p["points"] for q in res.get("questions") or [] for p in q["parts"]}
    else:
        scores = {str(c["index"]): c["points"] for c in res.get("criteria") or []}
    names = copy.get("members") or [copy.get("student") or " + ".join(copy.get("files") or []) or copy["id"]]
    src = f"correction:{job['id']}/{copy['id']}"
    dep = copy.get("deposit")
    return [{"name": n, "version": copy.get("version"), "scores": dict(scores), "source": src if k == 1 else f"{src}#{k}",
             "copy_name": n, "synced": copy.get("confirmed_at") or "", "job": job.get("title") or "",
             # handed in from a student account: the number is sure, for that student only
             "da": dep.get("da") or "" if dep and norm_name(n) == norm_name(dep.get("name") or "") else ""}
            for k, n in enumerate(names, start=1)]


def copy_row(job: dict[str, Any], copy: dict[str, Any]) -> dict[str, Any]:
    return copy_rows(job, copy)[0]


def part_of(job: dict[str, Any], makeup: bool) -> dict[str, Any]:
    """The correction of a produced exam as its regular result set (or its reprise's) sees it: the copies of the other
    one count as not confirmed, so that a copy whose version is changed leaves its old set."""
    from .correction import MAKEUP_BASE, is_makeup
    copies = []
    for c in job.get("copies") or []:
        if is_makeup(c.get("version")) != makeup:
            c = {**c, "confirmed": False}
        elif makeup:
            c = {**c, "version": c["version"] - MAKEUP_BASE}
        copies.append(c)
    return {**job, "copies": copies}


def _of_copy(source: str, prefix: str) -> str:
    """« correction:<job>/c3#2 » → « c3 »."""
    return source[len(prefix):].split("#", 1)[0]


def _up_to_date(row: dict[str, Any] | None, new: dict[str, Any]) -> bool:
    """The row holds this confirmation of the copy, and the copy is still the same student's."""
    return row is not None and row.get("synced") == new["synced"] and row.get("copy_name", new["copy_name"]) == new["copy_name"]


def sync_job(rs: dict[str, Any], job: dict[str, Any]) -> bool:
    """Bring the confirmed copies of a correction into its result set. Group, teacher and the name typed here are
    kept; the points follow the correction each time the teacher confirms the copy again."""
    changed = False
    prefix = f"correction:{job['id']}/"
    by_src = {s.get("source"): s for s in rs.get("students") or [] if str(s.get("source", "")).startswith(prefix)}
    for c in job.get("copies") or []:
        mine = {src: row for src, row in by_src.items() if _of_copy(src, prefix) == c["id"]}
        if not c.get("confirmed") or not c.get("result"):
            for row in mine.values():
                rs["students"].remove(row)
                changed = True
            continue
        news = copy_rows(job, c)
        if len(mine) == len(news) and all(_up_to_date(mine.get(n["source"]), n) for n in news):
            continue
        for row in [r for src, r in mine.items() if src not in {n["source"] for n in news}]:   # a member removed
            rs["students"].remove(row)
            changed = True
        for new in news:
            row = mine.get(new["source"])
            if row is not None and _up_to_date(row, new):
                continue
            sure = new["da"]
            if row is not None:
                # alone: the name typed in the results stays; a team: the members listed in the correction decide
                new.update(id=row["id"], group=row.get("group", ""), teacher=row.get("teacher", ""), da=row.get("da") or new["da"],
                           name=new["name"] if c.get("members") else (row.get("name") or new["name"]))
                if row.get("copy_name") and norm_name(row["copy_name"]) != norm_name(new["copy_name"]):
                    # the teacher gave this copy to another student: nothing of the first one stays on the row
                    new.update(name=new["copy_name"], da=sure, group="", teacher="")
                try:
                    rs["students"][rs["students"].index(row)] = clean_row(rs, new)
                except ResultsError:
                    continue
            else:
                same = next((s for s in rs.get("students") or [] if s.get("source") == "manuel"
                             and norm_name(s["name"]) == norm_name(new["name"])), None)
                if same is not None:   # the teacher had typed this student: the AI correction replaces the points
                    new.update(id=same["id"], group=same.get("group", ""), teacher=same.get("teacher", ""),
                               da=same.get("da") or sure, name=same["name"])
                try:
                    clean = clean_row(rs, new)
                except ResultsError:
                    continue
                if same is not None:
                    rs["students"].remove(same)
                rs.setdefault("students", []).append(clean)
            changed = True
    return changed


# ------------------------------------------------------------------ paste from Excel / CSV
_HEAD = {
    "name": {"etudiant", "etudiante", "nom", "name", "eleve", "student", "nomcomplet", "nometprenom", "prenometnom"},
    "group": {"groupe", "gr", "group", "grp"},
    "teacher": {"professeur", "prof", "enseignant", "enseignante", "teacher", "professeure"},
    "version": {"version", "v", "ver"},
    "absent": {"absent", "abs", "absence"},
    "total": {"total", "note", "resultat", "score", "points"},
    "da": {"da", "noda", "numeroda", "numerodeda", "nodeda", "matricule", "nodossier", "numerodossier",
           "numerodedossier", "studentid"},
    "skip": {"sur", "max", "fichier", "equipe", "confirmee", "pourcentage", "pct", "commentaire"},
}


def _head(h: str) -> str:
    return re.sub(r"[^a-z0-9/]", "", unicodedata.normalize("NFKD", h).encode("ascii", "ignore").decode().lower())


def parse_table(rs: dict[str, Any], text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Rows from a table pasted from Excel (tabs) or a CSV (; or ,). Headers: Étudiant, Groupe, Professeur,
    Version, Absent, then Q1a, Q1b, Q2 … (or C1, C2 … / the criterion names for a lab), or a single Total."""
    text = text.lstrip("﻿").strip()
    if not text:
        raise ResultsError("Le tableau est vide")
    first = text.splitlines()[0]
    delim = "\t" if "\t" in first else ";" if first.count(";") >= first.count(",") else ","
    rows = [[csvsafe.unquote(v) for v in r] for r in csv.reader(io.StringIO(text), delimiter=delim)]
    header = [_head(h) for h in rows[0]]
    cols = columns(rs)
    by_short = {_head(c["short"]): c["key"] for c in cols}
    if rs["kind"] == "exam":
        by_short |= {_head(f"Q{c['number']}{c['part']}"): c["key"] for c in cols}
        nums = {c["number"] for c in cols}
        for n in nums:   # « Q2 » for a question with parts: the score of the whole question
            parts = [c for c in cols if c["number"] == n]
            if len(parts) > 1 or parts[0]["part"]:
                by_short.setdefault(_head(f"Q{n}"), f"{n}/*")
            by_short.setdefault(_head(str(n)), parts[0]["key"] if len(parts) == 1 else f"{n}/*")
        for c in cols:
            by_short.setdefault(_head(f"{c['number']}{c['part']}"), c["key"])
    else:
        by_short |= {_head(c["label"]): c["key"] for c in cols} | {_head(c["key"]): c["key"] for c in cols}
    mapping: list[str | None] = []
    ignored: list[str] = []
    for raw, h in zip(rows[0], header):
        role = next((r for r, names in _HEAD.items() if h in names), None)
        if role and role != "skip":
            mapping.append(role)
        elif h in by_short:
            mapping.append("score:" + by_short[h])
        else:
            mapping.append(None)
            if raw.strip() and role != "skip":
                ignored.append(raw.strip())
    if "name" not in mapping:
        raise ResultsError("Colonne « Étudiant » introuvable dans la première ligne du tableau")
    if not any(m and (m.startswith("score:") or m == "total") for m in mapping):
        raise ResultsError("Aucune colonne de points reconnue (Q1a, Q1b, Q2… ou Total)")
    out = []
    for cells in rows[1:]:
        if not any(c.strip() for c in cells):
            continue
        r: dict[str, Any] = {"scores": {}}
        for m, cell in zip(mapping, cells):
            cell = cell.strip()
            if not m or not cell:
                continue
            if m.startswith("score:"):
                r["scores"][m[6:]] = cell
            elif m == "total":
                if not any(x and x.startswith("score:") for x in mapping):
                    r["scores"]["total"] = cell
            elif m == "absent":
                r["absent"] = _head(cell) in {"oui", "x", "1", "abs", "absent", "yes", "true"}
            else:
                r[m] = cell
        if r.get("name"):
            out.append(r)
    return out, ignored


def merge_rows(rs: dict[str, Any], rows: list[dict[str, Any]], replace: bool = False) -> int:
    """Add pasted rows; a student already there (same name) gets the new values."""
    kept = [s for s in rs.get("students") or [] if not replace or str(s.get("source", "")).startswith("correction")]
    by_name = {norm_name(s["name"]): s for s in kept}
    by_da = {s["da"]: s for s in kept if s.get("da")}
    n = 0
    for r in rows:
        old = by_da.get(clean_da(r.get("da"))) if clean_da(r.get("da")) else None
        old = old if old is not None else by_name.get(norm_name(r["name"]))
        if old is not None:
            r = {**old, **{k: v for k, v in r.items() if k != "scores" and v not in ("", None)},
                 "scores": {**(old.get("scores") or {}), **r.get("scores", {})}, "source": "manuel"}
            row = clean_row(rs, r)
            kept[kept.index(old)] = row
        else:
            row = clean_row(rs, r)
            kept.append(row)
        by_name[norm_name(row["name"])] = row
        if row.get("da"):
            by_da[row["da"]] = row
        n += 1
    rs["students"] = kept
    return n


def template_csv(rs: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";")
    cols = columns(rs)
    head = ["Étudiant", "No de DA", "Groupe", "Professeur"] + (["Version"] if rs["kind"] == "exam" else []) + ["Absent"]
    w.writerow(head + [c["short"] for c in cols])
    w.writerow(["", "", "", "", *([""] if rs["kind"] == "exam" else []), "", *[f"/{c['points']:g}".replace(".", ",") for c in cols]])
    for s in rs.get("students") or []:
        sc = s.get("scores") or {}
        w.writerow([s["name"], s.get("da", ""), s.get("group", ""), s.get("teacher", ""), *([s.get("version") or ""] if rs["kind"] == "exam" else []),
                    "oui" if s.get("absent") else "", *[f"{sc[c['key']]:g}".replace(".", ",") if c["key"] in sc else "" for c in cols]])
    return "\ufeff" + buf.getvalue()


# ------------------------------------------------------------------ export for Omnivox / Léa
OMNIVOX_SCALES = ("pct", "points", "sur20", "sur10")


def split_name(name: str) -> tuple[str, str]:
    """(Nom, Prénom): « Tremblay, Julie » or « Julie Tremblay » (last word taken as the family name)."""
    name = " ".join(str(name or "").split())
    if "," in name:
        last, first = name.split(",", 1)
        return last.strip(), first.strip()
    parts = name.rsplit(" ", 1)
    return (parts[1], parts[0]) if len(parts) == 2 else (name, "")


def omnivox_rows(rs: dict[str, Any], *, scale: str = "pct", group: str = "", decimals: int = 1,
                 absent: str = "") -> list[dict[str, Any]]:
    """One row per student, ready for Léa: DA, family name, given name, group and the mark on the chosen scale.
    pct: mark in percent; points: raw points (the evaluation's « sur » in Léa must be the exam's total);
    sur20 / sur10: rescaled. Absent students get `absent` (empty by default: Léa leaves the mark blank)."""
    scale = scale if scale in OMNIVOX_SCALES else "pct"
    out = []
    for s in rs.get("students") or []:
        if group and str(s.get("group") or "") != group:
            continue
        res = row_result(rs, s)
        if s.get("absent") or res is None:
            note = absent if s.get("absent") else ""
        else:
            v = {"pct": res["pct"], "points": res["total"], "sur20": res["pct"] / 5, "sur10": res["pct"] / 10}[scale]
            note = f"{round(v, decimals):.{decimals}f}".replace(".", ",")
        last, first = split_name(s["name"])
        out.append({"da": s.get("da") or "", "last": last, "first": first, "name": s["name"],
                    "group": s.get("group") or "", "note": note, "max": res["max"] if res else version_max(rs, s.get("version"))})
    return sorted(out, key=lambda r: (r["group"], norm_name(r["last"]), norm_name(r["first"])))


def omnivox_csv(rs: dict[str, Any], **kw: Any) -> str:
    """A CSV (« ; », decimal comma, UTF-8 with BOM so Excel opens it with the accents) for the « Importer » step of
    an evaluation in Léa: No de DA, Nom, Prénom, Groupe, Note."""
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["No de DA", "Nom", "Prénom", "Groupe", "Note"])
    for r in omnivox_rows(rs, **kw):
        w.writerow([r["da"], r["last"], r["first"], r["group"], r["note"]])
    return "\ufeff" + buf.getvalue()


# ------------------------------------------------------------------ what a student has already seen
def same_student(row: dict[str, Any], who: dict[str, Any]) -> bool:
    """Same DA when both have one, otherwise the same name (accents, order and case ignored)."""
    if row.get("da") and who.get("da"):
        return clean_da(row["da"]) == clean_da(who["da"])
    return bool(who.get("name")) and norm_name(row.get("name", "")) == norm_name(who["name"])


def seen_questions(sets: Iterable[dict[str, Any]], course: str, who: dict[str, Any]) -> tuple[set[str], list[str]]:
    """The questions this student was given in every exam of the course already graded here (any semester: a student
    who takes the course again counts too), and where (« Examen 1 · A26 (version 2) »). A row with no version in an
    exam with several versions counts every version: the student may have seen any of them. An absent row counts
    nothing: the student did not see that exam."""
    qids: set[str] = set()
    where: list[str] = []
    for rs in sets:
        if rs.get("kind") != "exam" or rs.get("course") != course:
            continue
        for row in rs.get("students") or []:
            if row.get("absent") or not same_student(row, who):
                continue
            vs = rs.get("versions") or {}
            v = row.get("version")
            picked = [vs[str(v)]] if v is not None and str(v) in vs else list(vs.values())
            qids |= {q["question_id"] for qs in picked for q in qs if q.get("question_id")}
            where.append((rs.get("title") or exam_label(rs.get("exam_number"), bool(rs.get("makeup"))))
                         + (f" (version {v})" if v is not None and len(vs) > 1 else ""))
            break
    return qids, where


def known_students(sets: Iterable[dict[str, Any]], course: str, session: str, exam_number: Any) -> list[dict[str, Any]]:
    """The students of a course in one semester, for the reprise: everyone in its graded exams and labs, with how
    they did on this exam (absent, version, mark)."""
    out: dict[str, dict[str, Any]] = {}
    for rs in sets:
        if rs.get("course") != course or (rs.get("session") or "") != session:
            continue
        this = rs.get("kind") == "exam" and not rs.get("makeup") and str(rs.get("exam_number")) == str(exam_number)
        for row in rs.get("students") or []:
            key = clean_da(row.get("da")) or norm_name(row.get("name", ""))
            if not key:
                continue
            st_ = out.setdefault(key, {"name": row["name"], "da": row.get("da") or "", "group": row.get("group") or "",
                                       "in_exam": False, "absent": False, "version": None, "pct": None})
            st_["da"] = st_["da"] or row.get("da") or ""
            st_["group"] = st_["group"] or row.get("group") or ""
            if this:
                res = row_result(rs, row)
                st_.update(in_exam=True, absent=bool(row.get("absent")), version=row.get("version"),
                           pct=res["pct"] if res else None)
    return sorted(out.values(), key=lambda s: (not s["absent"], s["group"], norm_name(s["name"])))


# ------------------------------------------------------------------ statistics
def describe(values: Iterable[float], pass_pct: float = PASS_PCT) -> dict[str, Any]:
    v = sorted(values)
    if not v:
        return {"n": 0}
    q = st.quantiles(v, n=4, method="inclusive") if len(v) > 1 else [v[0]] * 3
    return {"n": len(v), "mean": round(st.fmean(v), 1), "median": round(st.median(v), 1),
            "sd": round(st.stdev(v), 1) if len(v) > 1 else 0.0, "min": round(v[0], 1), "max": round(v[-1], 1),
            "q1": round(q[0], 1), "q3": round(q[2], 1),
            "pass_rate": round(100 * sum(1 for x in v if x >= pass_pct - 1e-9) / len(v), 1)}


def _pearson(x: list[float], y: list[float]) -> float | None:
    if len(x) < 5:
        return None
    mx, my = st.fmean(x), st.fmean(y)
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    if sx == 0 or sy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy)


def cronbach_alpha(matrix: list[list[float]]) -> float | None:
    """Reliability of an exam: rows = students, columns = questions (same columns for everyone)."""
    if len(matrix) < 5 or len(matrix[0]) < 2:
        return None
    k = len(matrix[0])
    item_var = sum(st.pvariance([r[j] for r in matrix]) for j in range(k))
    tot_var = st.pvariance([sum(r) for r in matrix])
    if tot_var == 0:
        return None
    return round(k / (k - 1) * (1 - item_var / tot_var), 2)


def effective_teacher(rs: dict[str, Any], row: dict[str, Any]) -> str:
    if row.get("teacher"):
        return row["teacher"]
    g = str(row.get("group") or "")
    if g:
        for m in rs.get("groups") or []:
            if str(m.get("code")) == g and m.get("teacher"):
                return m["teacher"]
    profs = rs.get("professors") or []
    return profs[0] if len(profs) == 1 else NO_TEACHER


def compute(sets: list[dict[str, Any]], filters: dict[str, str] | None = None, pass_pct: float = PASS_PCT,
            topic_labels: dict[str, str] | None = None) -> dict[str, Any]:
    """Every statistic of the dashboard, for the result sets that match the filters."""
    labels = topic_labels or {}

    def tl_get(t: str) -> str:
        return labels.get(t) or str(t or "").replace("_", " ")
    f = {k: v for k, v in (filters or {}).items() if v}
    copies: list[dict[str, Any]] = []
    for rs in sets:
        for row in rs.get("students") or []:
            res = row_result(rs, row)
            if not res:
                continue
            copies.append({"set": rs, "row": row, "res": res, "course": rs.get("course") or "",
                           "session": rs.get("session") or "", "kind": rs["kind"],
                           "teacher": effective_teacher(rs, row), "group": str(row.get("group") or NO_GROUP),
                           "name": row["name"], "version": row.get("version"), "pct": res["pct"]})
    options = {
        "courses": sorted({c["course"] for c in copies} | {rs.get("course") or "" for rs in sets} - {""}),
        "sessions": sorted({rs.get("session") or "" for rs in sets} - {""}, key=session_key),
        "teachers": sorted({c["teacher"] for c in copies}),
        "groups": sorted({c["group"] for c in copies if c["group"]}, key=lambda g: (len(g), g)),
        "sets": [{"id": rs["id"], "title": rs.get("title"), "course": rs.get("course"), "session": rs.get("session"),
                  "kind": rs["kind"]} for rs in sorted(sets, key=lambda s: (session_key(s.get("session") or ""), s.get("date") or ""))],
    }
    keymap = {"course": "course", "session": "session", "teacher": "teacher", "group": "group", "kind": "kind"}
    for k, ck in keymap.items():
        if k in f:
            copies = [c for c in copies if c[ck] == f[k]]
    if "set" in f:
        copies = [c for c in copies if c["set"]["id"] == f["set"]]
    pcts = [c["pct"] for c in copies]

    def by(key: Callable[[dict], Any], label: Callable[[Any, list[dict]], dict] | None = None,
           order: Callable[[Any], Any] | None = None) -> list[dict[str, Any]]:
        groups: dict[Any, list[dict]] = {}
        for c in copies:
            groups.setdefault(key(c), []).append(c)
        out = []
        for k in sorted(groups, key=order or (lambda x: str(x))):
            cs = groups[k]
            out.append({"key": k if isinstance(k, str) else " · ".join(str(x) for x in k),
                        **(label(k, cs) if label else {"label": str(k)}), **describe([c["pct"] for c in cs], pass_pct)})
        return out

    hist = [0] * 10
    for p in pcts:
        hist[min(9, max(0, int(p // 10)))] += 1

    # per evaluation: versions, reliability
    evals = []
    sets_here: dict[str, list[dict]] = {}
    for c in copies:
        sets_here.setdefault(c["set"]["id"], []).append(c)
    for sid, cs in sets_here.items():
        rs = cs[0]["set"]
        versions = []
        if rs["kind"] == "exam":
            vgroups: dict[Any, list[float]] = {}
            for c in cs:
                vgroups.setdefault(c["version"], []).append(c["pct"])
            versions = [{"version": v, **describe(x, pass_pct)} for v, x in sorted(vgroups.items(), key=lambda kv: kv[0] or 0)]
        means = [v["mean"] for v in versions if v["n"] >= 3]
        spread = round(max(means) - min(means), 1) if len(means) > 1 else None
        alpha = None
        item_rows = [c for c in cs if c["res"]["items"]]
        if item_rows:
            if rs["kind"] == "exam":
                nums = sorted({i["number"] for c in item_rows for i in c["res"]["items"]})
                mat = []
                for c in item_rows:
                    per: dict[int, float] = {}
                    for i in c["res"]["items"]:
                        per[i["number"]] = per.get(i["number"], 0) + (i["pts"] if i["pts"] is not None else
                                                                      (i["q_pts"] if i["part"] == q_first(i, c["res"]["items"]) else 0))
                    if set(per) == set(nums):
                        mat.append([per[n] for n in nums])
            else:
                mat = [[i["pts"] for i in c["res"]["items"]] for c in item_rows]
            alpha = cronbach_alpha(mat) if mat and all(len(r) == len(mat[0]) for r in mat) else None
        evals.append({"id": sid, "title": rs.get("title"), "course": rs.get("course"), "session": rs.get("session"),
                      "kind": rs["kind"], "date": rs.get("date"), "makeup": rs.get("makeup"),
                      "max": cs[0]["res"]["max"], "versions": versions, "version_spread": spread, "alpha": alpha,
                      **describe([c["pct"] for c in cs], pass_pct)})
    evals.sort(key=lambda e: (session_key(e["session"] or ""), e.get("date") or "", e["title"] or ""))

    # per question (bank question across every exam that used it) and per part, with discrimination
    qstats: dict[str, dict[str, Any]] = {}
    crit: dict[tuple[str, str], dict[str, Any]] = {}
    for sid, cs in sets_here.items():
        rs = cs[0]["set"]
        if rs["kind"] == "lab":
            for c in cs:
                for i in c["res"]["items"]:
                    e = crit.setdefault((rs.get("lab") or "", i["label"]), {"lab": rs.get("lab"), "set_title": rs.get("title"),
                                                                            "criterion": i["label"], "max": i["max"], "v": []})
                    e["v"].append(100 * i["pts"] / i["max"] if i["max"] else 0)
            continue
        per_q: dict[str, list[tuple[float, float, float]]] = {}   # qid -> [(q pct, rest pct, total)]
        for c in cs:
            items = c["res"]["items"]
            if not items:
                continue
            seen: dict[str, dict[str, Any]] = {}
            for i in items:
                q = qstats.setdefault(i["question_id"], {"question_id": i["question_id"], "title": i["title"],
                                                          "topic": i["topic"], "type": i["type"], "points": i["q_max"],
                                                          "parts": {}, "sets": {}, "v": [], "r": []})
                q["sets"][sid] = rs.get("title")
                s = seen.setdefault(i["question_id"], {"pts": 0.0, "max": i["q_max"]})
                if i["pts"] is not None:
                    s["pts"] += i["pts"]
                    p = q["parts"].setdefault(i["part"], {"key": i["part"], "label": i["label"], "max": i["max"], "v": []})
                    p["v"].append(100 * i["pts"] / i["max"] if i["max"] else 0)
                elif i["part"] == q_first(i, items):
                    s["pts"] += i["q_pts"] or 0
            for qid, s in seen.items():
                qp = 100 * s["pts"] / s["max"] if s["max"] else 0
                qstats[qid]["v"].append(qp)
                rest_max = c["res"]["max"] - s["max"]
                rest = 100 * (c["res"]["total"] - s["pts"]) / rest_max if rest_max > 0 else None
                if rest is not None:
                    per_q.setdefault(qid, []).append((qp, rest, c["res"]["total"]))
        for qid, xs in per_q.items():
            r = _pearson([x[0] for x in xs], [x[1] for x in xs])
            if r is not None:
                qstats[qid]["r"].append((r, len(xs)))
    questions = []
    for q in qstats.values():
        rw = sum(n for _, n in q["r"])
        questions.append({k: q[k] for k in ("question_id", "title", "type", "points")} | {"topic": tl_get(q["topic"]),
            **describe(q["v"], pass_pct), "discrimination": round(sum(r * n for r, n in q["r"]) / rw, 2) if rw else None,
            "used_in": list(q["sets"].values()),
            "parts": [{"key": p["key"], "label": p["label"], "max": p["max"], **describe(p["v"], pass_pct)}
                      for p in sorted(q["parts"].values(), key=lambda p: p["key"]) if p["key"] or len(q["parts"]) > 1],
        })
    questions.sort(key=lambda q: q.get("mean", 0))

    topics: dict[str, list[float]] = {}
    types: dict[str, list[float]] = {}
    for q in qstats.values():
        topics.setdefault(tl_get(q["topic"]) or "Sans thème", []).extend(q["v"])
        types.setdefault(q["type"], []).extend(q["v"])
    topic_rows = sorted(({"key": t, "label": t, "n_questions": sum(1 for q in qstats.values() if (tl_get(q["topic"]) or "Sans thème") == t),
                          **describe(v, pass_pct)} for t, v in topics.items()), key=lambda t: t["mean"])
    type_label = {"developpement": "Développement", "conceptuel": "Questions conceptuelles"}
    type_rows = [{"key": t, "label": type_label.get(t, t), **describe(v, pass_pct)} for t, v in sorted(types.items())]

    # trend: one line per course across semesters
    trend: dict[str, dict[str, list[float]]] = {}
    for c in copies:
        trend.setdefault(c["course"], {}).setdefault(c["session"], []).append(c["pct"])
    trends = [{"course": course, "points": [{"session": s, **describe(v, pass_pct)} for s, v in sorted(ss.items(), key=lambda kv: session_key(kv[0]))]}
              for course, ss in sorted(trend.items())]

    # students to follow: their average over the evaluations of a course and semester is under the pass mark
    stu: dict[tuple[str, str, str], dict[str, Any]] = {}
    for c in copies:
        k = (c["course"], c["session"], norm_name(c["name"]))
        e = stu.setdefault(k, {"name": c["name"], "course": c["course"], "session": c["session"], "group": c["group"],
                               "teacher": c["teacher"], "v": [], "evals": []})
        e["v"].append(c["pct"])
        e["evals"].append({"title": c["set"].get("title"), "pct": c["pct"]})
    at_risk = sorted(({k: e[k] for k in ("name", "course", "session", "group", "teacher", "evals")} | {
        "mean": round(st.fmean(e["v"]), 1), "n": len(e["v"])} for e in stu.values() if st.fmean(e["v"]) < pass_pct),
        key=lambda e: e["mean"])

    return {
        "pass_pct": pass_pct, "options": options, "filters": f,
        "summary": {**describe(pcts, pass_pct), "n_sets": len(sets_here), "n_students": len(stu),
                    "n_questions": len(qstats)},
        "histogram": [{"from": i * 10, "to": i * 10 + 10, "n": n} for i, n in enumerate(hist)],
        "by_teacher": by(lambda c: c["teacher"]),
        "by_session": by(lambda c: c["session"], order=session_key),
        "by_course": by(lambda c: c["course"]),
        "by_group": by(lambda c: (c["course"], c["session"], c["group"] or "—"),
                       lambda k, cs: {"label": f"Gr. {k[2]}" if k[2] != "—" else "Sans groupe", "course": k[0], "session": k[1],
                                      "teacher": ", ".join(sorted({c["teacher"] for c in cs}))},
                       order=lambda k: (k[0], session_key(k[1]), k[2])),
        "by_kind": by(lambda c: c["kind"], lambda k, cs: {"label": "Examens" if k == "exam" else "Laboratoires"}),
        "evaluations": evals,
        "questions": questions,
        "topics": topic_rows,
        "types": type_rows,
        "criteria": sorted(({k: e[k] for k in ("lab", "set_title", "criterion", "max")} | describe(e["v"], pass_pct)
                            for e in crit.values()), key=lambda e: e["mean"]),
        "trends": trends,
        "at_risk": at_risk[:200],
    }
