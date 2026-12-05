"""The on-disk library: config, questions, exam definitions, exports."""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .model import Question, QuestionError, label_key, split_topic

FINAL = "final"


def exam_id(v: Any) -> int | str:
    """Normalise an exam identifier: 1, "2" -> int; "final" / "Final" -> FINAL."""
    if isinstance(v, bool):
        raise ValueError(f"Examen invalide : {v!r}")
    if isinstance(v, int):
        if v < 1:
            raise ValueError(f"Examen invalide : {v!r}")
        return v
    t = str(v).strip().lower()
    if t == FINAL:
        return FINAL
    if t.isdigit() and int(t) >= 1:
        return int(t)
    raise ValueError(f"Examen invalide : {v!r}")


def exam_sort_key(v: int | str) -> tuple[int, int]:
    return (1, 0) if v == FINAL else (0, int(v))


# What a structure of the bank makes. Homework and extra exercises use the exam engine with a simpler document:
# one version, a short heading, no page break, no answer space, no points.
MATERIALS: dict[str, tuple[str, str]] = {   # key -> (label, file prefix)
    "examen": ("Examen", "examen"),
    "simulation": ("Simulation d'examen", "simulation"),   # a practice exam: the exam's layout, one version
    "devoir": ("Devoir", "devoir"),
    "exercices": ("Exercices supplémentaires", "exercices"),
}


def check_material(v: Any) -> str:
    m = str(v or "examen").strip().lower()
    m = {"exam": "examen", "homework": "devoir", "extra": "exercices", "exercices_supplementaires": "exercices"}.get(m, m)
    if m not in MATERIALS:
        raise ValueError(f"Type de document inconnu : {v!r} ({', '.join(MATERIALS)})")
    return m


def homework_structure(ed: "ExamDef", material: str) -> "ExamDef":
    """A starting structure for homework (devoir) or extra exercises from an exam's: the same topics, one problem
    per topic for a devoir, two for extra exercises, and a few conceptual questions."""
    per_topic = 2 if material == "exercices" else 1
    topics = list(dict.fromkeys(t for sec in ed.sections if sec.type == "developpement" for sl in sec.slots for t in sl.topics))
    concept = [t for sec in ed.sections if sec.type == "conceptuel" for sl in sec.slots for t in sl.topics]
    secs = []
    if topics:
        secs.append(ExamSection("Problèmes", "developpement", [ExamSlot([t], per_topic, 10) for t in topics]))
    if concept:
        secs.append(ExamSection("Questions conceptuelles", "conceptuel", [ExamSlot(list(dict.fromkeys(concept)), 4)]))
    return ExamDef(ed.course, ed.number, 600, secs, material=material, formula_sheet=False)


def exam_heading(number: int | str, title: str = "", label: str = "Examen") -> str:
    """Text of the exam heading on the cover: a custom title, "Examen final" or "Examen #2"."""
    if title:
        return title
    if number == FINAL:
        return f"{label} final"
    return rf"{label} \#{number}"

DEFAULT_COVER_INSTRUCTIONS = r"""\textbf{CONSIGNES POUR L'EXAMEN :} les éléments suivants sont exigés dans les solutions de problèmes :
\begin{itemize}[leftmargin=*, noitemsep]
    \item schéma de la situation avec identification des variables ;
    \item données initiales ;
    \item exposé clair de chaque étape de la solution avec titre ou courte phrase explicative, équations utilisées, résolution algébrique et calculs numériques (avec unités).
    \begin{itemize}
        \item Isolez algébriquement la variable recherchée avant de remplacer par les valeurs numériques.
        \item Faites le moins d'approximations possible lors de vos calculs.
        \item Donnez les réponses finales avec au moins trois chiffres significatifs.
    \end{itemize}
\end{itemize}
Les calculatrices programmables, téléphones cellulaires et autres appareils multimédias sont interdits.\\
Lorsque vous aurez terminé, brochez le questionnaire sur le dessus de votre examen."""

DEFAULT_COVER_NOTE = (r"Note importante : Si vous ne réussissez pas à trouver la réponse à une partie d'une question et "
                      r"vous avez besoin de cette réponse pour les parties suivantes, vous pouvez inventer une valeur "
                      r"pour poursuivre le problème et vous ne serez pas pénalisé.e tant que votre démarche reste "
                      r"cohérente à la valeur inventée!")

DEFAULT_CONFIG: dict[str, Any] = {
    "setup_done": False,
    "school": "",
    "logo": "",                 # image file in figures/, printed on the cover page
    "plan_de_cours_template": "",  # modèle de plan de cours used by courses that pick none (plans_de_cours/modeles)
    "professors": [],
    "default_professor": "",
    # where generated files go (desktop app only): an absolute folder; empty = <library>/exports
    "exports_folder": "",
    # course folders inside it: "course/session/firstname" (203-NYC-05/A26/Jo/) or "teacher/session/course"
    # (Jo Meloche/A26/203-NYC-05/, before 2.2)
    "folder_layout": "course/session/firstname",
    # code -> {title, full_title, group, questions_from: [other course folders whose questions it may use]}
    "courses": {},
    "topics": {},               # optional pretty labels: {Onde_stationnaire: "Onde stationnaire / résonnante"}
    "latex": {"engine": "pdflatex", "path": ""},
    "time_margin": 0.2,
    "default_versions": 3,
    "naming": {
        # placeholders: {course} {exam} {session} {version} {date} {year}
        "file_pattern": "{course}_Examen_{exam}_{session}_v{version}",
        "solution_suffix": "_solution",
        "exam_label": "Examen",
        "version_label": "Version",
    },
    # session letter -> months (1-12). Québec default: Automne, Hiver, Été.
    "sessions": {"A": [8, 9, 10, 11, 12], "H": [1, 2, 3, 4, 5], "E": [6, 7]},
    "cover": {"instructions": DEFAULT_COVER_INSTRUCTIONS, "note": DEFAULT_COVER_NOTE,
              "professor_label": "Professeur", "professors_label": "", "name_label": "NOM"},
    # what goes with every exported exam
    "print": {
        "footer": True,            # « 203-NYC-05 · Examen #1 · Version 2 · Page 3 de 7 » on every page
        "bareme_on_copy": True,    # « Barème : a) 5 pts · b) 10 pts » under each question on the student's copy
        "answer_key": True,        # one-page answer key with all versions side by side
        "seed_on_solution": True,  # the draw number on the solutionnaire, to make the same exam again
    },
    # default options for adapted copies (services adaptés)
    "adapted": {"extra_time": 33, "font_size": 14, "sans": True, "spacing": 1.5, "one_per_page": True},
    # correction assistée with a local AI (Ollama): off while url is empty
    "correction": {"url": "", "vision_model": "qwen2.5vl:7b", "text_model": "qwen2.5:14b",
                   "tolerance_pct": 2, "min_confidence": 0.7},
    # automatic backups of the marks and corrections (desktop app): off while folder is empty
    "backup": {"folder": "", "every_hours": 1, "keep": 48, "copies": False},
}

NESTED_CONFIG = {"naming", "cover", "latex", "print", "adapted", "correction", "backup"}


def merged_config(user: dict[str, Any]) -> dict[str, Any]:
    """Defaults + user values; nested dicts (naming, cover, latex) are merged key by key."""
    import copy
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    for k, v in (user or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict) and k in NESTED_CONFIG:
            cfg[k] = {**cfg[k], **v}
        else:
            cfg[k] = v
    return cfg


def default_root() -> Path:
    env = os.environ.get("EXAM_APP_HOME")
    return Path(env).expanduser() if env else Path.home() / "exam_app"


@dataclass
class ExamSlot:
    topics: list[str]
    count: int = 1
    points: float | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"topics": self.topics} if len(self.topics) != 1 else {"topic": self.topics[0]}
        d["count"] = self.count
        if self.points is not None:
            d["points"] = self.points
        return d


@dataclass
class ExamSection:
    title: str
    type: str
    slots: list[ExamSlot] = field(default_factory=list)
    points: float | None = None  # section total (conceptual)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"title": self.title, "type": self.type}
        if self.points is not None:
            d["points"] = self.points
        d["slots"] = [s.to_dict() for s in self.slots]
        return d


@dataclass
class ExamDef:
    course: str
    number: int | str                # 1, 2, … or FINAL
    duration_min: int = 120
    sections: list[ExamSection] = field(default_factory=list)
    title: str = ""                  # optional custom name, e.g. "Examen de mi-session"
    formula_sheet: bool = True       # print the course's aide-mémoire at the end of the copy, when there is one
    material: str = "examen"         # examen | devoir | exercices (MATERIALS)

    @property
    def is_final(self) -> bool:
        return self.number == FINAL

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ExamDef":
        secs = []
        for s in d.get("sections") or []:
            slots = []
            for sl in s.get("slots") or []:
                topics = sl.get("topics") or ([sl["topic"]] if sl.get("topic") else [])
                slots.append(ExamSlot(topics=[str(t) for t in topics], count=int(sl.get("count", 1)),
                                      points=sl.get("points")))
            secs.append(ExamSection(title=str(s.get("title", "")), type=str(s.get("type", "developpement")),
                                    slots=slots, points=s.get("points")))
        return cls(course=str(d["course"]), number=exam_id(d["number"]),
                   duration_min=int(d.get("duration_min", 120)), sections=secs,
                   title=str(d.get("title") or "").strip(), formula_sheet=d.get("formula_sheet", True) is not False,
                   material=check_material(d.get("material")))

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"course": self.course, "number": self.number}
        if self.title:
            d["title"] = self.title
        d.update({"duration_min": self.duration_min, "sections": [s.to_dict() for s in self.sections]})
        if not self.formula_sheet:
            d["formula_sheet"] = False
        if self.material != "examen":
            d["material"] = self.material
        return d


class Library:
    def __init__(self, root: Path | str | None = None):
        self.root = Path(root).expanduser() if root else default_root()
        self.questions_dir = self.root / "questions"
        self.figures_dir = self.root / "figures"
        self.templates_dir = self.root / "templates"
        self.exams_dir = self.root / "exams"
        self.formulas_dir = self.root / "formulas"
        self.history_dir = self.root / ".history"    # earlier versions of questions, outside questions/
        self.trash_dir = self.root / ".trash"        # deleted questions, restorable
        self._cache: dict[str, Question] | None = None
        self._errors: dict[str, str] = {}
        self._stamp: tuple | None = None

    @property
    def default_exports_dir(self) -> Path:
        return self.root / "exports"

    @property
    def exports_dir(self) -> Path:
        """Where generated files go: the folder chosen in Settings (desktop app only), else <library>/exports."""
        if os.environ.get("EXAMGEN_DESKTOP") == "1":
            chosen = str(self.config.get("exports_folder") or "").strip()
            if chosen and Path(chosen).expanduser().is_absolute():
                return Path(chosen).expanduser()
        return self.default_exports_dir

    # ------------------------------------------------------------------ setup
    def ensure(self) -> "Library":
        for d in (self.questions_dir, self.figures_dir, self.templates_dir, self.exams_dir, self.exports_dir):
            d.mkdir(parents=True, exist_ok=True)
        if not (self.root / "config.yaml").exists():
            self.save_config(DEFAULT_CONFIG)
        return self

    @property
    def config(self) -> dict[str, Any]:
        p = self.root / "config.yaml"
        user = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
        cfg = merged_config(user or {})
        if user and "setup_done" not in user and user.get("school") and user.get("professors"):
            cfg["setup_done"] = True  # libraries created before the setup screen existed
        return cfg

    def save_config(self, cfg: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False),
                                               encoding="utf-8")

    # -------------------------------------------------------------- questions
    def reload(self) -> None:
        self._cache = None

    def _fingerprint(self) -> tuple:
        """Cheap change detector for the question files (names, sizes, modification times)."""
        h, n = 0, 0
        if self.questions_dir.exists():
            for course in os.scandir(self.questions_dir):
                if not course.is_dir():
                    continue
                for topic in os.scandir(course.path):
                    if not topic.is_dir():
                        continue
                    for f in os.scandir(topic.path):
                        st = f.stat()
                        h ^= hash((f.name, st.st_mtime_ns, st.st_size, topic.name, course.name))
                        n += 1
        return (n, h)

    def refresh(self) -> None:
        """Re-read the questions only if a file changed on disk since the last load."""
        stamp = self._fingerprint()
        if stamp != self._stamp:
            self._cache = None
            self._stamp = stamp

    def _load_all(self) -> dict[str, Question]:
        if self._cache is not None:
            return self._cache
        qs: dict[str, Question] = {}
        errs: dict[str, str] = {}
        if self.questions_dir.exists():
            for y in sorted(self.questions_dir.glob("*/*/*.yaml")):
                try:
                    q = Question.load(y, self.questions_dir)
                    qs[q.id] = q
                except (QuestionError, yaml.YAMLError, OSError, ValueError) as exc:
                    errs[str(y.relative_to(self.questions_dir))] = str(exc)
        self._cache, self._errors = qs, errs
        return qs

    @property
    def load_errors(self) -> dict[str, str]:
        self._load_all()
        return self._errors

    def course_sources(self, course: str) -> list[str]:
        """Question folders a course draws from: its own, plus `questions_from` in config."""
        info = (self.config.get("courses") or {}).get(course) or {}
        extra = info.get("questions_from") or []
        if isinstance(extra, str):
            extra = [extra]
        return [course] + [c for c in extra if c != course]

    def questions(self, course: str | None = None, topic: str | None = None, qtype: str | None = None,
                  subtopic: str | None = None) -> list[Question]:
        """`topic` may name a subtopic too, as exam slots do: « Optique_geometrique/Miroirs courbes »."""
        out = []
        sources = set(self.course_sources(course)) if course else None
        if topic and "/" in topic:
            topic, sub = split_topic(topic)
            subtopic = subtopic or sub
        want_sub = subtopic.casefold() if subtopic else ""
        for q in self._load_all().values():
            if sources is not None and q.course not in sources:
                continue
            if topic and q.topic != topic:
                continue
            if want_sub and q.subtopic.casefold() != want_sub:
                continue
            if qtype and q.type != qtype:
                continue
            out.append(q)
        return out

    def get(self, qid: str) -> Question:
        try:
            return self._load_all()[qid]
        except KeyError as exc:
            raise KeyError(f"question introuvable : {qid}") from exc

    def save_question(self, q: Question, *, author: str = "") -> Path:
        self._snapshot(q.id, author=author, reason="modifiée")
        p = q.save(self.questions_dir)
        self.reload()
        return p

    def _question_files(self, qid: str) -> list[Path]:
        course, topic, name = qid.split("/")
        folder = self.questions_dir / course / topic
        files = [folder / f"{name}.yaml", folder / f"{name}.tex"]
        try:
            q = self._load_all().get(qid)
        except Exception:  # noqa: BLE001
            q = None
        sol = (q.solution_file if q and q.solution_file else f"{name}.sol.tex")
        files.append(folder / sol)
        return [f for f in files if f.is_file()]

    def _snapshot(self, qid: str, *, author: str = "", reason: str = "", dest_root: Path | None = None) -> Path | None:
        """Copy the question's current files aside before they change (bank history)."""
        files = self._question_files(qid)
        if not files:
            return None
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        dest = (dest_root or self.history_dir) / qid / stamp
        dest.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.copy2(f, dest / f.name)
        (dest / "_info.yaml").write_text(yaml.safe_dump({"id": qid, "date": dt.datetime.now().isoformat(timespec="seconds"),
                                                          "author": author, "reason": reason}, allow_unicode=True),
                                         encoding="utf-8")
        self._prune_history(qid)
        return dest

    def _prune_history(self, qid: str, keep: int = 30) -> None:
        d = self.history_dir / qid
        if d.is_dir():
            snaps = sorted(p for p in d.iterdir() if p.is_dir())
            for old in snaps[:-keep]:
                shutil.rmtree(old, ignore_errors=True)

    def delete_question(self, qid: str, *, author: str = "", reason: str = "supprimée") -> None:
        q = self.get(qid)
        self._snapshot(qid, author=author, reason=reason, dest_root=self.trash_dir)
        folder = self.questions_dir / q.course / q.topic
        for f in (f"{q.name}.yaml", f"{q.name}.tex", q.solution_file or f"{q.name}.sol.tex"):
            p = folder / f
            if p.exists():
                p.unlink()
        self.reload()

    # ------------------------------------------------------------- history / trash
    @staticmethod
    def _snap_info(d: Path) -> dict[str, Any]:
        info: dict[str, Any] = {}
        p = d / "_info.yaml"
        if p.is_file():
            try:
                info = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                info = {}
        title = ""
        y = next((f for f in d.glob("*.yaml") if f.name != "_info.yaml"), None)
        if y:
            try:
                title = str((yaml.safe_load(y.read_text(encoding="utf-8")) or {}).get("title") or "")
            except yaml.YAMLError:
                pass
        return {"version": d.name, "date": info.get("date", ""), "author": info.get("author", ""),
                "reason": info.get("reason", ""), "title": title}

    def question_history(self, qid: str) -> list[dict[str, Any]]:
        d = self.history_dir / qid
        if not d.is_dir():
            return []
        return [self._snap_info(s) for s in sorted((p for p in d.iterdir() if p.is_dir()), reverse=True)]

    def history_snapshot(self, qid: str, version: str, *, trash: bool = False) -> dict[str, str]:
        d = self._snap_dir(qid, version, trash=trash)
        course, topic, name = qid.split("/")
        out = {}
        for f in d.iterdir():
            if f.name != "_info.yaml":
                out[f.name] = f.read_text(encoding="utf-8")
        return out

    def _snap_dir(self, qid: str, version: str, *, trash: bool = False) -> Path:
        if not re.fullmatch(r"[0-9-]{8,40}", version or "") or len(qid.split("/")) != 3 or ".." in qid:
            raise KeyError("version introuvable")
        d = (self.trash_dir if trash else self.history_dir) / qid / version
        if not d.is_dir():
            raise KeyError("version introuvable")
        return d

    def restore_question(self, qid: str, version: str, *, trash: bool = False, author: str = "") -> str:
        """Put an earlier version (or a deleted question) back; the current files go to the history first."""
        d = self._snap_dir(qid, version, trash=trash)
        course, topic, name = qid.split("/")
        self._snapshot(qid, author=author, reason="remplacée par une version antérieure")
        folder = self.questions_dir / course / topic
        folder.mkdir(parents=True, exist_ok=True)
        for f in self._question_files(qid):
            f.unlink()
        for f in d.iterdir():
            if f.name != "_info.yaml":
                shutil.copy2(f, folder / f.name)
        if trash:
            shutil.rmtree(d, ignore_errors=True)
            parent = d.parent
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
        self.reload()
        return qid

    def trash(self) -> list[dict[str, Any]]:
        out = []
        if self.trash_dir.is_dir():
            for d in self.trash_dir.glob("*/*/*/*"):
                if d.is_dir():
                    qid = "/".join(d.relative_to(self.trash_dir).parts[:3])
                    out.append({"id": qid, **self._snap_info(d)})
        return sorted(out, key=lambda x: x["date"], reverse=True)

    def purge_trash(self, qid: str | None = None, version: str | None = None) -> int:
        if qid and version:
            d = self._snap_dir(qid, version, trash=True)
            shutil.rmtree(d)
            return 1
        n = len(self.trash())
        shutil.rmtree(self.trash_dir, ignore_errors=True)
        return n

    # ------------------------------------------------------------- formula sheets
    def formula_sheet_path(self, course: str, number: int | str | None = None) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", course or ""):
            raise ValueError(f"Cours invalide : {course!r}")
        if number is None:
            return self.formulas_dir / f"{course}.tex"
        return self.formulas_dir / course / f"examen_{exam_id(number)}.tex"

    def formula_sheet(self, course: str, number: int | str | None = None) -> str:
        """This exam's own aide-mémoire, else the course's, else the one of the bank it draws from."""
        cands = []
        if number is not None:
            cands.append(self.formula_sheet_path(course, number))
        cands += [self.formula_sheet_path(c) for c in self.course_sources(course)]
        for p in cands:
            if p.is_file():
                return p.read_text(encoding="utf-8")
        return ""

    def save_formula_sheet(self, course: str, text: str, number: int | str | None = None) -> Path | None:
        p = self.formula_sheet_path(course, number)
        if not text.strip():
            p.unlink(missing_ok=True)
            return None
        if re.search(r"\\documentclass|\\begin\{document\}", text):
            raise ValueError("L'aide-mémoire ne doit pas contenir \\documentclass ni \\begin{document}")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text.rstrip() + "\n", encoding="utf-8")
        return p

    def courses(self) -> list[str]:
        found = {p.name for p in self.questions_dir.iterdir() if p.is_dir()} if self.questions_dir.exists() else set()
        return sorted(found | set(self.config.get("courses", {})))

    def subtopics(self, course: str, topic: str) -> list[str]:
        """Subtopics given to the questions of a topic, alphabetically."""
        return sorted({q.subtopic for q in self.questions(course, topic) if q.subtopic}, key=label_key)

    def topics(self, course: str) -> list[str]:
        out: set[str] = set()
        for c in self.course_sources(course):
            d = self.questions_dir / c
            if d.exists():
                out |= {p.name for p in d.iterdir() if p.is_dir()}
        return sorted(out)

    # ------------------------------------------------------------------ exams
    def exam_path(self, course: str, number: int | str, material: str = "examen") -> Path:
        return self.exams_dir / course / f"{MATERIALS[check_material(material)][1]}_{exam_id(number)}.yaml"

    def exam_def(self, course: str, number: int | str, date: "dt.date | None" = None, material: str = "examen") -> ExamDef:
        """The saved structure of an exam, else the one of the bank it draws from, else a proposed one: the topics
        the échéancier teaches before the exam (on `date`'s semester), without the topics tagged « non enseigné »."""
        number = exam_id(number)
        material = check_material(material)
        p = self.exam_path(course, number, material)
        if p.exists():
            d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            return ExamDef.from_dict({**d, "course": course, "number": number, "material": material})
        for src in self.course_sources(course)[1:]:  # borrow the structure of the bank it draws from
            sp = self.exam_path(src, number, material)
            if sp.exists():
                d = yaml.safe_load(sp.read_text(encoding="utf-8"))
                return ExamDef.from_dict({**d, "course": course, "number": number, "material": material})
        if material == "simulation":   # a practice exam follows the real exam's structure
            ed = self.exam_def(course, number, date)
            ed.material = material
            return ed
        from .topic_status import suggested_topics
        topics, _ = suggested_topics(self, course, number, date)
        ed = self.default_structure(course, number, topics)
        if material != "examen":
            ed = homework_structure(ed, material)
        return ed

    def default_structure(self, course: str, number: int | str, topics: list[str] | None = None) -> ExamDef:
        """A starting structure drawing from `topics` (default: every topic of the course)."""
        number = exam_id(number)
        topics = self.topics(course) if topics is None else topics
        dev = [t for t in topics if self.questions(course, t, "developpement")]
        con = [t for t in topics if self.questions(course, t, "conceptuel")]
        if number == FINAL:
            # the final exam covers the whole course: every topic is eligible, spread over up to five
            # development questions (80 points) plus conceptual questions (20 points), longer sitting
            n = min(len(dev), 5)
            secs = [ExamSection("Questions à développement", "developpement",
                                [ExamSlot(dev[i::n], 1, 80 // n) for i in range(n)])]
            if con:
                secs.append(ExamSection("Questions conceptuelles", "conceptuel", [ExamSlot(con, 8)], points=20))
            return ExamDef(course, number, 180, secs)
        # one development question per topic, 20 points each; more than four topics share the four questions
        n = min(len(dev), 4)
        secs = [ExamSection("Questions à développement", "developpement",
                            [ExamSlot(dev[i::n], 1, 20) for i in range(n)])]
        if con:
            secs.append(ExamSection("Questions conceptuelles", "conceptuel", [ExamSlot(con, 5)], points=20))
        return ExamDef(course, number, 120, secs)

    def exam_numbers(self, course: str, material: str = "examen") -> list[int | str]:
        """Exams (or homework…) with a saved structure for this course: 1, 2, … then "final"."""
        d = self.exams_dir / course
        nums: list[int | str] = []
        if d.exists():
            for p in d.glob(f"{MATERIALS[check_material(material)][1]}_*.yaml"):
                try:
                    nums.append(exam_id(p.stem.split("_", 1)[1]))
                except (IndexError, ValueError):
                    pass
        return sorted(set(nums), key=exam_sort_key)

    def delete_exam_def(self, course: str, number: int | str, material: str = "examen") -> bool:
        p = self.exam_path(course, number, material)
        if p.exists():
            p.unlink()
            return True
        return False

    def save_exam_def(self, e: ExamDef) -> Path:
        p = self.exam_path(e.course, e.number, e.material)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(e.to_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
        return p

    # ----------------------------------------------------------------- assets
    def template(self, name: str, course: str | None = None) -> str:
        """User template (per course, then global) falling back to the built-in one."""
        candidates = []
        if course:
            candidates.append(self.templates_dir / course / name)
        candidates.append(self.templates_dir / name)
        for c in candidates:
            if c.exists():
                return c.read_text(encoding="utf-8")
        return (Path(__file__).parent / "templates" / name).read_text(encoding="utf-8")

    def copy_figures(self, names: list[str], dest: Path) -> list[str]:
        missing = []
        fig_dest = dest / "Figures"
        fig_dest.mkdir(parents=True, exist_ok=True)
        for n in names:
            src = self.figures_dir / Path(n).name
            if src.exists():
                shutil.copy2(src, fig_dest / src.name)
            else:
                missing.append(n)
        return missing
