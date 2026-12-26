"""A whole course in one file (« .cours »): its échéancier, its semester calendar, its exam structures, the
questions and figures they draw on, and the other per-course folders (labs, quizzes).

The file is a ZIP that mirrors the library layout, so it stays readable by hand:

    cours.yaml                      manifest: format, version, course code, échéancier name, course info, counts
    echeancier.yaml                 the échéancier (planner.CoursePlan.to_dict(), session extras such as lab: kept)
    calendrier.yaml                 its semester calendar, with its code
    exams/examen_<n>.yaml           every saved exam structure of the course
    questions/<course>/<topic>/…    the course's questions (.yaml, .tex, .sol.tex), usage history removed
    figures/<file>                  figures those questions, labs and quizzes use
    labs/<course>/…, quizzes/<course>/…, slides/<course>/…   every file of the other per-course folders
                                    (COURSE_FOLDERS): labs, quizzes, the slides of the classes (.pptx and .pdf)

Importing never overwrites anything of the receiver's without being asked: identical files are skipped, a
different question with the same name comes in under a new name (`name_2`), a different calendar under a new code
(`A26-2`), a different échéancier name gets a suffix, and the receiver's own exam structures, figures and lab or
quiz files are kept unless `replace_exams` is set (exam structures only). `dry_run=True` reports what an import would
do without writing.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from . import __version__
from . import planner as PL
from .library import ExamDef, Library

FORMAT = "examgen-cours"
VERSION = 1
EXTENSION = ".cours"
# Per-course folders of the library packed as they are: <folder>/<course>/**. The lab bank, the quizzes and the
# slides of the classes (PowerPoint and PDF, see slides.py) and the course notes (course_notes.py) live there.
COURSE_FOLDERS = ("labs", "quizzes", "slides", "simulations", "notes_cours")
FILE_EXTS = {".yaml", ".yml", ".tex", ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg", ".csv", ".txt", ".md", ".xml",
             ".pptx", ".ppt", ".ppsx", ".pps", ".odp", ".key", ".html", ".py"}   # .html, .py: simulations
MAX_FILES = 5000
MAX_FILE_BYTES = 100 * 1024 * 1024       # a presentation with videos can be large
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
_SEGMENT_RE = re.compile(r"^[^/\\:*?\"<>|\x00-\x1f]{1,120}$")


class PackError(ValueError):
    pass


def _dump(d: Any) -> bytes:
    return yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=1000).encode("utf-8")


def _load(b: bytes, what: str) -> Any:
    try:
        return yaml.safe_load(b.decode("utf-8")) or {}
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise PackError(f"{what} illisible : {exc}") from exc


def _strip_history(yaml_bytes: bytes) -> bytes:
    """A question's usage history is the teacher's own; it does not travel with the course."""
    meta = _load(yaml_bytes, "question")
    if isinstance(meta, dict) and meta.get("history"):
        meta = {k: v for k, v in meta.items() if k != "history"}
        return _dump(meta)
    return yaml_bytes


def _norm_yaml(b: bytes) -> Any:
    try:
        d = yaml.safe_load(b.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError):
        return b
    if isinstance(d, dict):
        d.pop("history", None)
    return d


def _same(path: Path, data: bytes) -> bool:
    """Same content (YAML compared as data, ignoring usage history)."""
    old = path.read_bytes()
    if old == data:
        return True
    if path.suffix in {".yaml", ".yml"}:
        return _norm_yaml(old) == _norm_yaml(data)
    return old.replace(b"\r\n", b"\n").strip() == data.replace(b"\r\n", b"\n").strip()


def _figure_names(meta: Any) -> list[str]:
    if not isinstance(meta, dict):
        return []
    return [Path(str(f)).name for f in (meta.get("figures") or []) if str(f).strip()]


def _question_refs(meta: Any) -> list[str]:
    """Question ids a quiz (or lab) lists: `questions: ["c/t/n", {question: "c/t/n", …}]`."""
    if not isinstance(meta, dict) or not isinstance(meta.get("questions"), list):
        return []
    out = []
    for item in meta["questions"]:
        qid = item.get("question") if isinstance(item, dict) else item
        if isinstance(qid, str) and qid.count("/") == 2:
            out.append(qid)
    return out


def pack_filename(course: str, name: str) -> str:
    return f"{course}_{name}{EXTENSION}"


# ------------------------------------------------------------------ build
def build_pack(L: Library, course: str, name: str, *, author: str = "", include_questions: bool = True) -> bytes:
    """The échéancier `course/name` of library `L` and everything it uses, as the bytes of a .cours file."""
    st = PL.PlanStore(L.root)
    plan = st.plan(course, name)
    try:
        cal = st.calendar(plan.calendar)
    except FileNotFoundError:
        raise PackError(f"Calendrier introuvable : {plan.calendar}") from None
    files: dict[str, bytes] = {
        "echeancier.yaml": _dump({"course": plan.course, "name": plan.name, **plan.to_dict()}),
        "calendrier.yaml": _dump({"code": cal.code, **cal.to_dict()}),
    }
    for n in L.exam_numbers(course):
        p = L.exam_path(course, n)
        if p.exists():
            files[f"exams/examen_{n}.yaml"] = p.read_bytes()
    figures: set[str] = set()
    topics: set[str] = set()
    packed: set[str] = set()

    def add_question(q) -> None:
        if not q.path or q.id in packed:
            return
        folder = q.path.parent
        base = f"questions/{q.course}/{q.topic}"
        files[f"{base}/{q.name}.yaml"] = _strip_history(q.path.read_bytes())
        files[f"{base}/{q.name}.tex"] = (folder / f"{q.name}.tex").read_bytes()
        if q.solution_mode == "manual" and q.solution_file and (folder / q.solution_file).exists():
            files[f"{base}/{q.solution_file}"] = (folder / q.solution_file).read_bytes()
        figures.update(Path(f).name for f in q.figures)
        topics.add(q.topic)
        packed.add(q.id)

    if include_questions:
        for q in L.questions(course=course):
            add_question(q)
    counts: dict[str, int] = {}
    referenced: set[str] = set()
    for folder in COURSE_FOLDERS:
        d = L.root / folder / course
        n = 0
        if d.is_dir():
            for p in sorted(d.rglob("*")):
                if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in FILE_EXTS:
                    data = p.read_bytes()
                    files[f"{folder}/{course}/{p.relative_to(d).as_posix()}"] = data
                    if folder in {"slides", "notes_cours"} or p.suffix in {".yaml", ".yml"}:
                        n += 1
                    if p.suffix in {".yaml", ".yml"}:
                        try:
                            meta = yaml.safe_load(data.decode("utf-8"))
                        except (yaml.YAMLError, UnicodeDecodeError):
                            continue
                        figures.update(_figure_names(meta))
                        referenced.update(_question_refs(meta))
        counts[folder] = n
    for qid in sorted(referenced):  # a quiz may draw on another course's questions
        try:
            add_question(L.get(qid))
        except KeyError:
            pass
    n_questions = len(packed)
    n_fig = 0
    for f in sorted(figures):
        p = L.figures_dir / f
        if p.is_file():
            files[f"figures/{f}"] = p.read_bytes()
            n_fig += 1
    cfg = L.config
    info = dict((cfg.get("courses") or {}).get(course) or {})
    info.pop("group", None)
    labels = {t: v for t, v in (cfg.get("topics") or {}).items() if t in topics}
    manifest = {
        "format": FORMAT, "version": VERSION, "app_version": __version__,
        "created": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "course": course, "name": name, "title": plan.title, "calendar": cal.code,
        "session": cal.session, "author": author, "course_info": info, "topics": labels,
        "contents": {"sessions": len(plan.sessions), "exams": sum(k.startswith("exams/") for k in files),
                     "questions": n_questions, "figures": n_fig, **counts},
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("cours.yaml", _dump(manifest))
        for k in sorted(files):
            z.writestr(k, files[k])
    return buf.getvalue()


# ------------------------------------------------------------------ read
@dataclass
class Pack:
    manifest: dict[str, Any]
    plan: dict[str, Any]
    calendar: dict[str, Any]
    files: dict[str, bytes] = field(default_factory=dict)   # every other file, by its path in the ZIP

    @property
    def course(self) -> str:
        return str(self.manifest["course"])


def _safe_path(name: str) -> str:
    p = PurePosixPath(name)
    if name.startswith("/") or "\\" in name or not p.parts:
        raise PackError(f"Chemin refusé dans le fichier : {name!r}")
    for seg in p.parts:
        if seg in {".", ".."} or seg.startswith(".") or not _SEGMENT_RE.match(seg):
            raise PackError(f"Chemin refusé dans le fichier : {name!r}")
    return p.as_posix()


def read_pack(data: bytes) -> Pack:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise PackError("Ce fichier n'est pas un cours exporté (.cours)") from exc
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES:
        raise PackError(f"Trop de fichiers dans le cours ({len(infos)})")
    if sum(i.file_size for i in infos) > MAX_TOTAL_BYTES:
        raise PackError("Cours trop volumineux une fois décompressé")
    names = {i.filename for i in infos}
    if "cours.yaml" not in names or "echeancier.yaml" not in names or "calendrier.yaml" not in names:
        raise PackError("Ce fichier n'est pas un cours exporté (cours.yaml, echeancier.yaml ou calendrier.yaml manquant)")
    files: dict[str, bytes] = {}
    for i in infos:
        if i.file_size > MAX_FILE_BYTES:
            raise PackError(f"Fichier trop volumineux dans le cours : {i.filename}")
        path = _safe_path(i.filename)
        if path in {"cours.yaml", "echeancier.yaml", "calendrier.yaml"}:
            continue
        top = path.split("/", 1)[0]
        if top not in {"exams", "questions", "figures", *COURSE_FOLDERS}:
            continue  # unknown parts of a newer format are skipped, not refused
        if PurePosixPath(path).suffix.lower() not in FILE_EXTS:
            raise PackError(f"Type de fichier refusé dans le cours : {path}")
        files[path] = z.read(i)
    manifest = _load(z.read("cours.yaml"), "cours.yaml")
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise PackError("Ce fichier n'est pas un cours exporté par le générateur d'examens")
    if int(manifest.get("version") or 0) > VERSION:
        raise PackError("Ce cours vient d'une version plus récente du logiciel : mettez l'application à jour")
    course = PL.check_code(manifest.get("course"), "Cours")
    plan = _load(z.read("echeancier.yaml"), "echeancier.yaml")
    cal = _load(z.read("calendrier.yaml"), "calendrier.yaml")
    if not isinstance(plan, dict) or not isinstance(cal, dict):
        raise PackError("Échéancier ou calendrier illisible")
    # validate now, so a bad file is refused before anything is written
    PL.CoursePlan.from_dict(course, PL.check_code(plan.get("name") or manifest.get("name")), plan)
    PL.Calendar.from_dict(PL.check_code(cal.get("code") or plan.get("calendar"), "Calendrier"), cal)
    for path in files:
        parts = path.split("/")
        if parts[0] in COURSE_FOLDERS and (len(parts) < 3 or parts[1] != course):
            raise PackError(f"Fichier hors du cours {course} : {path}")
        if parts[0] == "questions" and (len(parts) != 4 or not PL.CODE_RE.match(parts[1])):
            raise PackError(f"Question mal placée dans le cours : {path}")
        if parts[0] in {"exams", "figures"} and len(parts) != 2:
            raise PackError(f"Fichier mal placé dans le cours : {path}")
    return Pack(manifest, plan, cal, files)


def summary(pack: Pack) -> dict[str, Any]:
    m = pack.manifest
    return {"course": pack.course, "name": str(pack.plan.get("name") or m.get("name") or ""),
            "title": str(pack.plan.get("title") or ""), "calendar": str(pack.calendar.get("code") or ""),
            "calendar_title": str(pack.calendar.get("title") or ""), "author": str(m.get("author") or ""),
            "created": str(m.get("created") or ""), "app_version": str(m.get("app_version") or ""),
            "contents": m.get("contents") or {}, "course_info": m.get("course_info") or {}}


# ------------------------------------------------------------------ import
def _free_name(base: str, taken) -> str:
    if not taken(base):
        return base
    stem = base[:36]
    for n in range(2, 1000):
        cand = f"{stem}-{n}"
        if not taken(cand):
            return cand
    raise PackError("Impossible de trouver un nom libre")


def import_pack(L: Library, pack: Pack, *, name: str | None = None, replace_exams: bool = False,
                dry_run: bool = False) -> dict[str, Any]:
    """Add the course to library `L`. Returns what was (or, with dry_run, would be) done."""
    course = pack.course
    st = PL.PlanStore(L.root)
    writes: list[tuple[Path, bytes]] = []
    rep: dict[str, Any] = {"course": course, "warnings": [],
                           "exams": {"added": [], "same": [], "kept": [], "replaced": []},
                           "questions": {"added": 0, "same": 0, "renamed": []},
                           "figures": {"added": 0, "same": 0, "kept": []},
                           "files": {"added": 0, "same": 0, "kept": []}}

    # calendar: reuse mine when identical, otherwise bring it in under a free code
    cal = PL.Calendar.from_dict(PL.check_code(pack.calendar.get("code") or pack.plan.get("calendar"), "Calendrier"),
                                pack.calendar)
    code, status = cal.code, "added"
    for n in range(1, 100):
        code = cal.code if n == 1 else f"{cal.code}-{n}"
        path = st.calendars_dir / f"{code}.yaml"
        if not path.exists():
            status = "added" if n == 1 else "renamed"
            writes.append((path, _dump(cal.to_dict())))
            break
        try:
            same = st.calendar(code).to_dict() == cal.to_dict()
        except (PL.PlanError, ValueError):
            same = False
        if same:
            status = "same" if n == 1 else "renamed"
            break
    else:
        raise PackError(f"Trop de calendriers {cal.code}-…")
    rep["calendar"] = {"code": code, "original": cal.code, "status": status}

    # échéancier: a free name in my course folder
    plan_d = dict(pack.plan)
    plan_d["calendar"] = code
    wanted = PL.check_code(name or plan_d.get("name") or pack.manifest.get("name"))
    final = wanted if name else _free_name(wanted, lambda n: st.plan_path(course, n).exists())
    if name and st.plan_path(course, final).exists():
        raise PackError(f"Un échéancier {course} · {final} existe déjà : choisissez un autre nom")
    plan_d.pop("course", None)
    plan_d.pop("name", None)
    plan = PL.CoursePlan.from_dict(course, final, plan_d)
    rep["name"] = final
    rep["renamed_plan"] = final != wanted
    writes.append((st.plan_path(course, final), _dump(plan.to_dict())))

    # exam structures
    for path, data in sorted(pack.files.items()):
        if not path.startswith("exams/"):
            continue
        try:
            d = _load(data, path)
            ed = ExamDef.from_dict({**d, "course": course})
        except (KeyError, ValueError, TypeError) as exc:
            rep["warnings"].append(f"Structure d'examen ignorée ({path}) : {exc}")
            continue
        label = str(ed.number)
        dest = L.exam_path(course, ed.number)
        new = _dump(ed.to_dict())
        if not dest.exists():
            rep["exams"]["added"].append(label)
        elif _same(dest, new):
            rep["exams"]["same"].append(label)
            continue
        elif replace_exams:
            rep["exams"]["replaced"].append(label)
        else:
            rep["exams"]["kept"].append(label)
            continue
        writes.append((dest, new))

    # questions: grouped by <course>/<topic>/<name>
    qfiles: dict[tuple[str, str, str], dict[str, bytes]] = {}
    for path, data in pack.files.items():
        parts = path.split("/")
        if parts[0] != "questions":
            continue
        _, qc, topic, fname = parts
        if fname.endswith(".sol.tex"):
            stem = fname[: -len(".sol.tex")]
        else:
            stem = fname.rsplit(".", 1)[0]
        qfiles.setdefault((qc, topic, stem), {})[fname] = data
    for (qc, topic, stem), group in sorted(qfiles.items()):
        if f"{stem}.yaml" not in group or f"{stem}.tex" not in group:
            # a solution file named differently from its question: attach it to the question that names it
            continue
        meta = _load(group[f"{stem}.yaml"], f"{qc}/{topic}/{stem}.yaml")
        if not isinstance(meta, dict):
            rep["warnings"].append(f"Question ignorée : {qc}/{topic}/{stem}")
            continue
        sol_name = str((meta.get("solution") or {}).get("file") or f"{stem}.sol.tex")
        sol = group.get(sol_name) or pack.files.get(f"questions/{qc}/{topic}/{sol_name}")
        folder = L.questions_dir / qc / topic
        cand, n = stem, 1
        while True:
            y, t = folder / f"{cand}.yaml", folder / f"{cand}.tex"
            if not y.exists():
                break
            same = _same(y, group[f"{stem}.yaml"] if cand == stem else _renamed_meta(meta, stem, cand)) \
                and t.exists() and _same(t, group[f"{stem}.tex"])
            if same and sol is not None:
                sp = folder / (sol_name if cand == stem else _renamed_sol(sol_name, stem, cand))
                same = sp.exists() and _same(sp, sol)
            if same:
                break
            n += 1
            cand = f"{stem}_{n}"
        if (folder / f"{cand}.yaml").exists():
            rep["questions"]["same"] += 1
            continue
        if cand == stem:
            rep["questions"]["added"] += 1
            writes.append((folder / f"{cand}.yaml", group[f"{stem}.yaml"]))
        else:
            rep["questions"]["renamed"].append(f"{qc}/{topic}/{cand}")
            writes.append((folder / f"{cand}.yaml", _renamed_meta(meta, stem, cand)))
        writes.append((folder / f"{cand}.tex", group[f"{stem}.tex"]))
        if sol is not None:
            writes.append((folder / (sol_name if cand == stem else _renamed_sol(sol_name, stem, cand)), sol))

    # figures and the other per-course folders: add what is missing, keep mine when they differ
    for path, data in sorted(pack.files.items()):
        top = path.split("/", 1)[0]
        if top not in {"figures", *COURSE_FOLDERS}:
            continue
        key = "figures" if top == "figures" else "files"
        dest = L.root / path
        if not dest.exists():
            rep[key]["added"] += 1
            writes.append((dest, data))
        elif _same(dest, data):
            rep[key]["same"] += 1
        else:
            rep[key]["kept"].append(path.split("/", 1)[1])

    # course and topic labels the receiver does not have yet
    cfg = L.config
    courses = dict(cfg.get("courses") or {})
    labels = dict(cfg.get("topics") or {})
    new_cfg = False
    if course not in courses:
        courses[course] = {k: v for k, v in (pack.manifest.get("course_info") or {}).items()
                           if k in {"title", "full_title", "print_code", "questions_from"}}
        new_cfg = True
        rep["course_added"] = True
    for t, v in (pack.manifest.get("topics") or {}).items():
        if t not in labels:
            labels[t] = v
            new_cfg = True

    if rep["questions"]["renamed"]:
        rep["warnings"].append(f"{len(rep['questions']['renamed'])} question(s) différente(s) de la vôtre sous le même "
                               "nom : ajoutée(s) avec un suffixe _2.")
    if rep["exams"]["kept"]:
        rep["warnings"].append("Vos structures d'examen sont conservées : " +
                               ", ".join(f"examen {x}" for x in rep["exams"]["kept"]))
    if rep["figures"]["kept"]:
        rep["warnings"].append("Figures déjà présentes et différentes, les vôtres sont conservées : " +
                               ", ".join(rep["figures"]["kept"]))
    if status == "renamed":
        rep["warnings"].append(f"Votre calendrier {cal.code} diffère de celui du cours : celui du cours est "
                               f"enregistré sous le code {code}.")
    if dry_run:
        return rep

    root = L.root.resolve()
    for dest, data in writes:
        dest = dest.resolve()
        if root not in dest.parents:
            raise PackError(f"Chemin refusé : {dest}")
    for dest, data in writes:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    if new_cfg:
        L.save_config({**cfg, "courses": courses, "topics": labels})
    L.reload()
    return rep


def _renamed_sol(sol_name: str, old: str, new: str) -> str:
    return sol_name.replace(old, new, 1) if sol_name.startswith(old) else f"{new}.sol.tex"


def _renamed_meta(meta: dict[str, Any], old: str, new: str) -> bytes:
    m = dict(meta)
    m.pop("history", None)
    sol = dict(m.get("solution") or {})
    if sol.get("file") or sol.get("mode") == "manual":
        sol["file"] = _renamed_sol(str(sol.get("file") or f"{old}.sol.tex"), old, new)
        m["solution"] = sol
    return _dump(m)


def duplicate_plan(L: Library, course: str, name: str, new_name: str, calendar: str | None = None) -> PL.CoursePlan:
    """The same échéancier under another name, e.g. for next semester (optionally on another calendar)."""
    st = PL.PlanStore(L.root)
    plan = st.plan(course, name)
    new_name = PL.check_code(new_name)
    if st.plan_path(course, new_name).exists():
        raise PackError(f"Un échéancier {course} · {new_name} existe déjà")
    d = plan.to_dict()
    if calendar:
        st.calendar(calendar)  # must exist
        d["calendar"] = calendar
    copy = PL.CoursePlan.from_dict(course, new_name, d)
    st.save_plan(copy)
    return copy

