"""Exam generation: pick questions, draw values per version, build and compile PDFs."""
from __future__ import annotations

import datetime as dt
import re
import json
import random
import shutil
import statistics
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import latex, values as V
from .library import MATERIALS, ExamDef, ExamSection, Library, check_material, exam_heading, exam_id
from .model import GradeItem, Question
from .solve import SolveError, solve_parts, auto_solution_tex
from .values import fmt_sig

MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
             "octobre", "novembre", "décembre"]


# ------------------------------------------------------------------ naming helpers
DEFAULT_SESSIONS = {"A": [8, 9, 10, 11, 12], "H": [1, 2, 3, 4, 5], "E": [6, 7]}
DEFAULT_PATTERN = "{course}_Examen_{exam}_{session}_v{version}"


def session_code(d: dt.date, sessions: dict[str, list[int]] | None = None) -> str:
    """Session letter from the month (Québec default: Aug-Dec A, Jan-May H, Jun-Jul E) + 2-digit year."""
    letter = next((k for k, months in (sessions or DEFAULT_SESSIONS).items() if d.month in months), "")
    return f"{letter}{d.year % 100:02d}"


def date_long_fr(d: dt.date) -> str:
    day = "1er" if d.day == 1 else str(d.day)
    return f"{day} {MONTHS_FR[d.month - 1]} {d.year}"


def duration_text(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    if h and m:
        return f"{h} h {m:02d}"
    if h:
        return f"{h} h"
    return f"{m} min"


def printed_code(course: str, cfg: dict | None = None) -> str:
    """Course code as this cégep writes it (`print_code` in the course config), else the folder name."""
    info = ((cfg or {}).get("courses") or {}).get(course) or {}
    return str(info.get("print_code") or "").strip() or course


def exam_basename(course: str, number: int | str, d: dt.date, version: int, cfg: dict | None = None) -> str:
    cfg = cfg or {}
    pattern = (cfg.get("naming") or {}).get("file_pattern") or DEFAULT_PATTERN
    name = pattern.format_map(_SafeDict(course=printed_code(course, cfg), exam=number, session=session_code(d, cfg.get("sessions")),
                                        version=version, date=d.isoformat(), year=d.year))
    return re.sub(r'[<>:"/\\|?*]+', "-", name).strip()


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def professor_list(v: Any) -> list[str]:
    """A teacher name, a list of them, or nothing -> clean list without blanks or duplicates."""
    items = [v] if isinstance(v, str) else list(v or [])
    out: list[str] = []
    for x in items:
        x = str(x).strip()
        if x and x not in out:
            out.append(x)
    return out


def join_names(names: list[str]) -> str:
    names = [n for n in names if n]
    return names[0] if len(names) == 1 else (", ".join(names[:-1]) + " et " + names[-1] if names else "")


def solution_suffix(cfg: dict | None) -> str:
    return ((cfg or {}).get("naming") or {}).get("solution_suffix", "_solution")


# ------------------------------------------------------------------ data classes
@dataclass
class ExamRequest:
    course: str
    exam_number: int | str        # 1, 2, … or "final"
    date: dt.date
    professors: list[str] = field(default_factory=list)   # one or several teachers, printed on the cover
    duration_min: int = 120
    n_versions: int = 3
    mode: str = "same"            # same | different
    seed: int | None = None
    shuffle_conceptual: bool = True
    shuffle_choices: bool = True
    group: str | None = None
    exam_def: ExamDef | None = None
    locks: dict[str, str] = field(default_factory=dict)       # slot key -> question id
    swaps: dict[str, str] = field(default_factory=dict)       # same as locks, applied once
    time_margin: float | None = None
    makeup: bool = False          # examen de reprise: avoid every question of the regular exam of this session
    makeup_students: list[dict[str, str]] = field(default_factory=list)  # [{name, da}]: who writes the reprise
    print_copies: int = 0         # > 0: one print-ready PDF with the versions alternated, this many copies
    duplex: bool = True           # in that PDF, each copy starts on a new sheet (blank page after odd page counts)
    adapted: "AdaptOptions | None" = None   # copies for students with accommodations (SAIDE)
    formula_sheet: bool | None = None       # None: as the exam structure says (include it when one exists)
    material: str = "examen"      # examen | devoir | exercices: homework and extra exercises are one plain version

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ExamRequest":
        d = dict(d)
        date = d.get("date")
        if isinstance(date, str):
            date = dt.date.fromisoformat(date[:10])
        ed = d.get("exam_def")
        return cls(
            course=d["course"], exam_number=exam_id(d["exam_number"]), date=date or dt.date.today(),
            professors=professor_list(d.get("professors", d.get("professor"))), duration_min=int(d.get("duration_min", 120)),
            n_versions=int(d.get("n_versions", 3)), mode=d.get("mode", "same"), seed=d.get("seed"),
            shuffle_conceptual=bool(d.get("shuffle_conceptual", True)),
            shuffle_choices=bool(d.get("shuffle_choices", True)), group=d.get("group"),
            exam_def=ExamDef.from_dict(ed) if isinstance(ed, dict) else ed,
            locks=dict(d.get("locks") or {}), swaps=dict(d.get("swaps") or {}),
            time_margin=d.get("time_margin"),
            makeup=bool(d.get("makeup", False)),
            makeup_students=student_list(d.get("makeup_students")),
            print_copies=max(0, min(int(d.get("print_copies") or 0), 500)),
            duplex=bool(d.get("duplex", True)),
            adapted=AdaptOptions.from_dict(d["adapted"]) if isinstance(d.get("adapted"), dict) and
            d["adapted"].get("enabled", True) else None,
            formula_sheet=d.get("formula_sheet") if isinstance(d.get("formula_sheet"), bool) else None,
            material=check_material(d.get("material")),
        ).homework_rules()

    def homework_rules(self) -> "ExamRequest":
        """Homework and extra exercises: a single version, never a make-up, adapted copies or a print bundle."""
        if self.material != "examen":
            self.n_versions, self.mode, self.makeup, self.makeup_students = 1, "same", False, []
            self.adapted, self.print_copies = None, 0
            if self.exam_def is not None:
                self.exam_def.material = self.material
        return self

    @property
    def is_exam(self) -> bool:
        """Printed as an exam (cover page, answer space)."""
        return self.material == "examen"

    @property
    def material_label(self) -> str:
        return MATERIALS[self.material][0]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["date"] = self.date.isoformat()
        d["exam_def"] = self.exam_def.to_dict() if self.exam_def else None
        d["adapted"] = self.adapted.to_dict() if self.adapted else None
        d["professor"] = self.professor  # older readers of record.json
        return d

    @property
    def professor(self) -> str:
        """The teachers as one line: "A", "A et B", "A, B et C"."""
        return join_names(self.professors)


def student_list(x: Any) -> list[dict[str, str]]:
    """[{name, da}] from a list of names or of {name, da}; duplicates and empty rows dropped."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for it in x or []:
        it = it if isinstance(it, dict) else {"name": it}
        name, da = " ".join(str(it.get("name") or "").split())[:120], re.sub(r"\s", "", str(it.get("da") or ""))[:20]
        key = da or name.lower()
        if key and key not in seen:
            seen.add(key)
            out.append({"name": name, "da": da})
    return out


@dataclass
class AdaptOptions:
    """Adapted copies (services adaptés / SAIDE): more time, larger print, a plainer font, more space."""
    extra_time: int = 33          # percent of the exam's duration added for these students
    font_size: int = 14           # points (the regular copy is 11 pt)
    sans: bool = True             # sans-serif text, often easier to read for dyslexic students
    spacing: float = 1.5          # line spacing
    one_per_page: bool = True     # every question on its own page, conceptual ones too
    versions: list[int] = field(default_factory=list)   # versions to adapt; empty: all of them

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AdaptOptions":
        def num(k: str, default: float, lo: float, hi: float) -> float:
            try:
                v = float(str(d.get(k, default)).replace(",", "."))
            except ValueError:
                v = default
            return min(max(v, lo), hi)
        return cls(extra_time=int(num("extra_time", 33, 0, 200)), font_size=int(num("font_size", 14, 10, 24)),
                   sans=bool(d.get("sans", True)), spacing=num("spacing", 1.5, 1, 2.5),
                   one_per_page=bool(d.get("one_per_page", True)),
                   versions=sorted({int(v) for v in d.get("versions") or [] if str(v).isdigit()}))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def duration(self, minutes: int) -> int:
        """Adapted duration, rounded up to 5 minutes."""
        m = minutes * (1 + self.extra_time / 100)
        return int(-(-m // 5) * 5)


@dataclass
class Slot:
    key: str
    section: int
    topics: list[str]
    type: str
    points: float | None


@dataclass
class Placed:
    slot: str
    section: int
    question_id: str
    points: float
    values: dict[str, Any] = field(default_factory=dict)
    choice_order: list[int] = field(default_factory=list)   # permutation of original choices
    answer: str = ""                                        # letter after shuffling


@dataclass
class VersionPlan:
    number: int
    placed: list[Placed]


@dataclass
class ExamPlan:
    request: ExamRequest
    exam_def: ExamDef
    seed: int
    versions: list[VersionPlan]
    warnings: list[str] = field(default_factory=list)
    excluded: int = 0             # make-up exam: questions of the regular exam that were set aside

    def to_dict(self, lib: Library | None = None) -> dict[str, Any]:
        out = {"request": self.request.to_dict(), "exam_def": self.exam_def.to_dict(), "seed": self.seed,
               "warnings": self.warnings, "excluded": self.excluded, "versions": []}
        for v in self.versions:
            items = []
            for p in v.placed:
                item = asdict(p)
                if lib is not None:
                    try:
                        q = lib.get(p.question_id)
                        item.update(title=q.title, time_min=q.time_min, difficulty=q.difficulty, type=q.type,
                                    topic=q.topic, subtopic=q.subtopic)
                    except KeyError:
                        pass
                items.append(item)
            out["versions"].append({"number": v.number, "placed": items,
                                    "basename": version_basename(self.request, v.number,
                                                                 lib.config if lib is not None else None)})
        return out


# ------------------------------------------------------------------ selection
def expand_slots(ed: ExamDef) -> list[Slot]:
    slots = []
    for si, sec in enumerate(ed.sections):
        total_count = sum(s.count for s in sec.slots) or 1
        for li, sl in enumerate(sec.slots):
            pts = sl.points
            if pts is None and sec.points is not None:
                pts = float(sec.points) / total_count
            for k in range(sl.count):
                slots.append(Slot(f"{si}.{li}.{k}", si, sl.topics, sec.type, pts))
    return slots


def slot_pool(lib: Library, course: str, slot: Slot) -> list[Question]:
    """Questions a slot can draw: those of its topics, or only of the chosen subtopics (« Topic/Subtopic »)."""
    out: dict[str, Question] = {}
    for t in slot.topics:
        for q in lib.questions(course, t, slot.type):
            out.setdefault(q.id, q)
    return list(out.values())


def _usage_count(usage: dict[str, list[dict]], qid: str) -> int:
    return len(usage.get(qid, []))


def _score(chosen: list[Question], target_time: float, usage: dict[str, list[dict]]) -> float:
    if not chosen:
        return 1e9
    total = sum(q.time_min for q in chosen)
    over = max(0.0, total - target_time) / max(target_time, 1)
    under = max(0.0, 0.7 * target_time - total) / max(target_time, 1)
    diffs = [q.difficulty for q in chosen]
    balance = abs(statistics.mean(diffs) - 3) * 0.1
    recency = sum(_usage_count(usage, q.id) for q in chosen) * 0.05
    return 3 * over + under + balance + recency


def pick_questions(lib: Library, slots: list[Slot], course: str, rng: random.Random, target_time: float,
                   locks: dict[str, str], exclude: set[str], usage: dict[str, list[dict]],
                   trials: int = 300, avoid_first: set[str] | None = None) -> tuple[dict[str, Question], list[str]]:
    """`exclude` is avoided when the bank allows it; `avoid_first` (questions the students of a reprise have already
    seen) even more: when a slot runs out, a question of `exclude` comes back before one of `avoid_first`."""
    hard = avoid_first or set()
    pools: dict[str, list[Question]] = {}
    warnings: list[str] = []
    for s in slots:
        pool = slot_pool(lib, course, s)
        pools[s.key] = pool
        if not pool and s.key not in locks:
            warnings.append(f"Aucune question {s.type} pour {', '.join(t.replace('_', ' ').replace('/', ' › ') for t in s.topics)}")
    best: dict[str, Question] = {}
    best_score = float("inf")
    for _ in range(trials):
        chosen: dict[str, Question] = {}
        used: set[str] = set()
        for s in slots:
            if s.key in locks:
                try:
                    q = lib.get(locks[s.key])
                    chosen[s.key] = q
                    used.add(q.id)
                except KeyError:
                    warnings.append(f"Question verrouillée introuvable : {locks[s.key]}")
                continue
            pool = pools[s.key]
            cand = [q for q in pool if q.id not in used and q.id not in exclude and q.id not in hard]
            if not cand:
                cand = [q for q in pool if q.id not in used and q.id not in hard]
            if not cand:
                cand = [q for q in pool if q.id not in used]
            if not cand:
                continue
            weights = [1.0 / (1 + _usage_count(usage, q.id)) for q in cand]
            q = rng.choices(cand, weights=weights, k=1)[0]
            chosen[s.key] = q
            used.add(q.id)
        sc = _score(list(chosen.values()), target_time, usage)
        if sc < best_score:
            best, best_score = chosen, sc
        if not any(s.key not in locks for s in slots):
            break
    filled = {s.key for s in slots} - set(best)
    for k in sorted(filled):
        warnings.append(f"Case {k} vide (pas assez de questions)")
    return best, sorted(set(warnings))


def _choice_shuffle(q: Question, rng: random.Random, shuffle: bool) -> tuple[list[int], str]:
    if not q.choices:
        return [], q.answer
    order = list(range(len(q.choices)))
    if shuffle:
        n_fixed = max(0, min(q.pin_last, len(order)))
        head = order[:len(order) - n_fixed]
        rng.shuffle(head)
        order = head + order[len(order) - n_fixed:]
    answer = q.answer
    if q.answer:
        orig = ord(q.answer.upper()) - 65
        if 0 <= orig < len(order):
            answer = chr(65 + order.index(orig))
    return order, answer


def plan_exam(lib: Library, req: ExamRequest) -> ExamPlan:
    ed = req.exam_def or lib.exam_def(req.course, req.exam_number, req.date, req.material)
    ed.duration_min = req.duration_min
    seed = int(req.seed) if req.seed not in (None, "") else new_seed()
    rng = random.Random(seed)
    margin = req.time_margin if req.time_margin is not None else float(lib.config.get("time_margin", 0.2))
    target = req.duration_min * (1 - margin)
    slots = expand_slots(ed)
    usage = load_usage(lib)
    all_locks = {**req.locks, **req.swaps}
    locks = {k: v for k, v in all_locks.items() if ":" not in k}
    warnings: list[str] = []

    def version_locks(n: int) -> dict[str, str]:
        out = dict(locks)
        for k, v in all_locks.items():
            if ":" in k:
                vn, slot = k.split(":", 1)
                if vn == str(n):
                    out[slot] = v
        return out

    regular: set[str] = makeup_exclusions(lib, req) if req.makeup else set()
    seen_by: dict[str, list[str]] = {}       # question id -> students of the reprise who already had it
    if req.makeup and req.makeup_students:
        seen_by, w = student_exclusions(lib, req)
        warnings += w
    if req.makeup and not regular:
        warnings.append("Reprise : aucun examen régulier exporté pour cette session n'a été trouvé ; "
                        "les questions récentes sont évitées, sans exclusion.")
    picks_per_version: list[dict[str, Question]] = []
    if req.mode == "different":
        seen: set[str] = set(regular)
        for n in range(1, req.n_versions + 1):
            chosen, w = pick_questions(lib, slots, req.course, rng, target, version_locks(n), seen, usage,
                                       avoid_first=set(seen_by))
            warnings += w
            seen |= {q.id for q in chosen.values()}
            picks_per_version.append(chosen)
    else:
        chosen, w = pick_questions(lib, slots, req.course, rng, target, version_locks(1), set(regular), usage,
                                   avoid_first=set(seen_by))
        warnings += w
        picks_per_version = [chosen] * req.n_versions
    pinned = {k for n in range(1, req.n_versions + 1) for k in version_locks(n)}
    for chosen in picks_per_version:
        for key, q in chosen.items():
            if q.id in seen_by and key not in pinned:
                who = seen_by[q.id]
                warnings.append(f"Reprise : pas assez de questions inédites pour « {q.topic.replace('_', ' ')} » ; "
                                f"{join_names(who)} {'a' if len(who) == 1 else 'ont'} déjà eu « {q.title} » "
                                "(autres valeurs cette fois).")
    if regular:
        for chosen in picks_per_version:
            for key, q in chosen.items():
                if q.id in regular and q.id not in seen_by and key not in pinned:
                    warnings.append(f"Reprise : pas assez de questions inédites pour « {q.topic.replace('_', ' ')} » ; "
                                    f"« {q.title} » de l'examen régulier est reprise avec d'autres valeurs.")

    history: dict[str, list[dict[str, Any]]] = {}
    versions: list[VersionPlan] = []
    for vi, chosen in enumerate(picks_per_version, start=1):
        placed: list[Placed] = []
        for s in slots:
            q = chosen.get(s.key)
            if q is None:
                continue
            try:
                vals = V.draw(q, rng, avoid=history.get(q.id, []))
            except V.DrawError as exc:
                warnings.append(str(exc))
                vals = {n: V.draw_variable(v, rng) for n, v in q.variables.items()}
            history.setdefault(q.id, []).append(vals)
            order, answer = _choice_shuffle(q, rng, req.shuffle_choices)
            pts = s.points if s.points is not None else q.points
            placed.append(Placed(s.key, s.section, q.id, float(pts), vals, order, answer))
        if req.shuffle_conceptual:
            for si, sec in enumerate(ed.sections):
                if sec.type != "conceptuel":
                    continue
                idx = [i for i, p in enumerate(placed) if p.section == si]
                items = [placed[i] for i in idx]
                rng.shuffle(items)
                for i, p in zip(idx, items):
                    placed[i] = p
        versions.append(VersionPlan(vi, placed))
    return ExamPlan(req, ed, seed, versions, sorted(set(warnings)), excluded=len(regular | set(seen_by)))


def new_seed() -> int:
    """A six-digit draw number: short enough to write down and type back."""
    return random.randrange(100000, 1000000)


def material_word(req: ExamRequest) -> str:
    """Examen, Devoir, Exercices: the word in folder and file names."""
    return {"examen": "Examen", "devoir": "Devoir", "exercices": "Exercices"}[req.material]


def usage_tag(lib: Library, req: ExamRequest, *, makeup: bool | None = None) -> str:
    tag = f"{material_word(req)}_{req.exam_number}_{session_code(req.date, lib.config.get('sessions'))}"
    return tag + "_reprise" if (req.makeup if makeup is None else makeup) else tag


def makeup_exclusions(lib: Library, req: ExamRequest) -> set[str]:
    """Questions of the regular exam (and earlier make-ups) of the same course, exam and session."""
    tags = {usage_tag(lib, req, makeup=False), usage_tag(lib, req, makeup=True)}
    out = {qid for qid, entries in load_usage(lib).items()
           for e in entries if e.get("exam") in tags and e.get("course") == req.course}
    folder = export_dir(lib, req)
    folders = [folder]
    if lib.exports_dir.is_dir():  # also the course folders (Teacher/Session/Course/Examens/Examen_n_session)
        folders += [d for d in lib.exports_dir.rglob(folder.name) if d != folder and req.course in d.parts]
    for rec in (r for d in folders for r in (d / "record.json", d / "record_reprise.json")):
        if rec.is_file():
            try:
                data = json.loads(rec.read_text(encoding="utf-8"))
                out |= {it["question_id"] for v in data.get("versions") or [] for it in v.get("placed") or []}
            except (OSError, ValueError, KeyError, TypeError):
                pass
    return out


def student_exclusions(lib: Library, req: ExamRequest) -> tuple[dict[str, list[str]], list[str]]:
    """Every question the students of this reprise were already given in this course (graded exams of any
    semester, the version each one wrote), from Résultats. {question id: [names]} and warnings."""
    from . import results as RS
    sets = RS.Store(lib.root).all()
    out: dict[str, list[str]] = {}
    warnings: list[str] = []
    for who in req.makeup_students:
        qids, where = RS.seen_questions(sets, req.course, who)
        label = who.get("name") or who.get("da") or "?"
        if not where:
            warnings.append(f"Reprise : aucune note de {label} dans Résultats pour ce cours ; "
                            "seules les questions de l'examen régulier sont évitées pour cet élève.")
        for q in qids:
            out.setdefault(q, []).append(label)
    return out, warnings


def alternatives(lib: Library, ed: ExamDef, course: str, slot_key: str, exclude: set[str]) -> list[Question]:
    slot = next((s for s in expand_slots(ed) if s.key == slot_key), None)
    if slot is None:
        return []
    return [q for q in slot_pool(lib, course, slot) if q.id not in exclude]


# ------------------------------------------------------------------ rendering
def question_tex(q: Question, p: Placed) -> str:
    disp = V.formatted(q, p.values)
    si = V.formatted_si(q, p.values)
    body = q.clean_body
    if q.choices:
        body = body.replace("\\choices", latex.render_choices([q.choices[i] for i in (p.choice_order or range(len(q.choices)))]))
    return latex.substitute(body, disp, si)


def solution_tex(q: Question, p: Placed) -> str:
    disp = V.formatted(q, p.values)
    si = V.formatted_si(q, p.values)
    parts: list[str] = []
    if q.type == "conceptuel":
        if p.answer:
            parts.append(rf"\textbf{{Réponse : {p.answer}}}")
        if q.explanation:
            parts.append(latex.substitute(q.explanation, disp, si))
    if q.solution_mode == "manual":
        parts.append(latex.substitute(q.solution_tex, disp, si))
    elif q.solution_mode == "auto":
        try:
            parts.append(auto_solution_tex(q, p.values))
        except (SolveError, Exception) as exc:  # noqa: BLE001 - shown in the PDF, never fatal
            parts.append(rf"\textit{{Solution automatique impossible : {latex_escape(str(exc))}}}")
    elif q.solution_mode == "answers_only":
        try:
            parts.extend(r.latex for r in solve_parts(q, p.values))
        except (SolveError, Exception) as exc:  # noqa: BLE001
            parts.append(rf"\textit{{Calcul impossible : {latex_escape(str(exc))}}}")
    elif q.type != "conceptuel":
        parts.append(r"\textit{Aucune solution fournie pour cette question.}")
    return "\n\n".join(x for x in parts if x)


def latex_escape(s: str) -> str:
    for a, b in (("\\", r"\textbackslash{}"), ("_", r"\_"), ("&", r"\&"), ("%", r"\%"), ("#", r"\#"),
                 ("$", r"\$"), ("{", r"\{"), ("}", r"\}"), ("^", r"\^{}"), ("~", r"\~{}")):
        s = s.replace(a, b)
    return s


def _fmt_points(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else V.fmt_plain(round(x, 2))


def _summary_text(ed: ExamDef, placed: list[Placed], lib: Library) -> str:
    n_dev = sum(1 for p in placed if ed.sections[p.section].type == "developpement")
    n_con = sum(1 for p in placed if ed.sections[p.section].type == "conceptuel")
    bits = []
    if n_dev:
        bits.append(f"{n_dev} question{'s' if n_dev > 1 else ''} à développement")
    if n_con:
        bits.append(f"{n_con} question{'s' if n_con > 1 else ''} conceptuelle{'s' if n_con > 1 else ''}")
    return " et ".join(bits) or "0 question"


def _professor_label(cover: dict, n: int) -> str:
    """"Professeur" for one teacher; "Professeurs" (or the configured plural) for several."""
    one = cover.get("professor_label") or "Professeur"
    if n <= 1:
        return one
    return cover.get("professors_label") or (one if one.endswith(("s", "x")) else one + "s")


def logo_tex(lib: Library) -> str:
    logo = (lib.config.get("logo") or "").strip()
    if logo and (lib.figures_dir / Path(logo).name).exists():
        return rf"\includegraphics[height=1.3cm]{{Figures/{Path(logo).name}}}\par\smallskip{{}}"
    return ""


def scaled_bareme(q: Question, points: float) -> list[GradeItem]:
    """The question's barème, scaled when the exam gives the question other points than the bank."""
    if not q.bareme:
        return []
    total = sum(b.points for b in q.bareme)
    if total <= 0 or abs(total - points) < 1e-9:
        return list(q.bareme)
    out = [GradeItem(b.part, round(b.points * points / total * 2) / 2, b.note) for b in q.bareme]
    out[-1].points = round(points - sum(b.points for b in out[:-1]), 2)   # keep the exact total
    for b, src in zip(out, q.bareme):   # the démarche follows its part, never above it
        f = b.points / src.points if src.points else 0
        left = b.points
        for st in src.steps:
            sp = min(left, round(st["points"] * f * 2) / 2)
            left -= sp
            b.steps.append({"text": st["text"], "points": sp})
    return out


def _part_label(part: str) -> str:
    p = latex_escape(part)
    return f"{p})" if len(part) <= 2 and part.isalnum() else p


def bareme_line(items: list[GradeItem]) -> str:
    """One line under a question on the student's copy: « Barème : a) 5 pts · b) 10 pts »."""
    if not items:
        return ""
    bits = r" \quad ".join(rf"{_part_label(b.part)}~{_fmt_points(b.points)}~pt{'s' if b.points >= 2 else ''}"
                           for b in items)
    return rf"\par\medskip{{\small\textit{{Barème :}} {bits}}}\par"


def bareme_table(items: list[GradeItem], disp: dict[str, str], si: dict[str, str]) -> str:
    """The grading scale in the solutionnaire, with what earns the points."""
    if not items:
        return ""
    def crit(b: GradeItem) -> str:
        bits = [latex.substitute(b.note, disp, si)] if b.note else []
        if b.steps:
            bits.append(r"\textit{Démarche :} " + " ; ".join(
                rf"{latex.substitute(st['text'], disp, si)} ({_fmt_points(st['points'])})" for st in b.steps))
        return r" \newline ".join(bits)
    rows = [rf"{_part_label(b.part)} & {_fmt_points(b.points)} & {crit(b)} \\ \hline" for b in items]
    return (r"\par\medskip\noindent{\small\begin{tabular}{|l|r|p{0.7\linewidth}|}\hline" "\n"
            r"\textbf{Partie} & \textbf{Points} & \textbf{Critères} \\ \hline" "\n" + "\n".join(rows) + "\n"
            r"\end{tabular}}\par")


def footer_tex(lib: Library, plan: ExamPlan, vp: VersionPlan, *, adapted: bool = False, solution: bool = False) -> str:
    """Course, exam, version and « Page 3 de 7 » at the bottom of every page (exam document class)."""
    if not (lib.config.get("print") or {}).get("footer", True):
        return ""
    req = plan.request
    naming = lib.config.get("naming") or {}
    heading = exam_heading(req.exam_number, latex_escape(plan.exam_def.title), naming.get("exam_label", "Examen"))
    if req.makeup:
        ver = "Reprise" + (f" {vp.number}" if len(plan.versions) > 1 else "")
    else:
        ver = f"{naming.get('version_label', 'Version')} {vp.number}"
    if adapted:
        ver += " (copie adaptée)"
    if solution:
        ver += " · Solutionnaire"
    left = f"{latex_escape(printed_code(req.course, lib.config))} · {heading}"
    return ("\\ifdefined\\footer\n\\pagestyle{headandfoot}\n"
            rf"\footer{{\small {left}}}{{}}{{\small {ver} · Page \thepage\ de \numpages}}" "\n\\fi\n")


def adapted_preamble(a: AdaptOptions) -> str:
    lines = [r"\usepackage{scrextend}", rf"\changefontsizes{{{a.font_size}pt}}"]
    if a.sans:
        lines.append(r"\renewcommand{\familydefault}{\sfdefault}")
    if a.spacing and a.spacing != 1:
        lines.append(rf"\linespread{{{a.spacing:g}}}")
    return "\n".join(lines) + "\n"


def formula_sheet_tex(lib: Library, plan: ExamPlan) -> str:
    """The course's (or this exam's) aide-mémoire, on its own page at the end of the copy."""
    req = plan.request
    want = req.formula_sheet if req.formula_sheet is not None else plan.exam_def.formula_sheet
    if not want:
        return ""
    text = lib.formula_sheet(req.course, req.exam_number)
    if not text or not text.strip():
        return ""
    return "\n".join([r"\newpage", r"\section*{Aide-mémoire}", text.strip()])


def version_basename(req: ExamRequest, number: int, cfg: dict | None = None) -> str:
    """File name of one version: the configured pattern, « …_reprise » for a make-up exam, or the homework's name."""
    if req.material != "examen":
        return homework_basename(req, cfg)
    if req.makeup:
        prefix = f"{printed_code(req.course, cfg)}_Examen_{req.exam_number}_{session_code(req.date, (cfg or {}).get('sessions'))}"
        return re.sub(r'[<>:"/\\|?*]+', "-", f"{prefix}_reprise" + (str(number) if number > 1 else ""))
    return exam_basename(req.course, req.exam_number, req.date, number, cfg)


def homework_basename(req: ExamRequest, cfg: dict | None = None) -> str:
    """203-NYC-05_Devoir_2_A26, 203-NYC-05_Exercices_3_A26."""
    base = f"{printed_code(req.course, cfg)}_{material_word(req)}_{req.exam_number}_{session_code(req.date, (cfg or {}).get('sessions'))}"
    return re.sub(r'[<>:"/\\|?*]+', "-", base)


def exam_prefix(lib: Library, req: ExamRequest) -> str:
    """Name shared by the exam's extra files: 203-NYC-05_Examen_1_A26 (+ _reprise)."""
    base = f"{printed_code(req.course, lib.config)}_{material_word(req)}_{req.exam_number}_{session_code(req.date, lib.config.get('sessions'))}"
    return re.sub(r'[<>:"/\\|?*]+', "-", base + ("_reprise" if req.makeup else ""))


def build_document(lib: Library, plan: ExamPlan, vp: VersionPlan, *, with_solutions: bool,
                   adapted: AdaptOptions | None = None) -> tuple[str, list[str]]:
    if not plan.request.is_exam:
        return build_homework(lib, plan, vp, with_solutions=with_solutions)
    req, ed = plan.request, plan.exam_def
    cfg = lib.config
    course_cfg = (cfg.get("courses") or {}).get(req.course, {})
    group = req.group if req.group is not None else course_cfg.get("group", "")
    total = sum(p.points for p in vp.placed)
    naming = cfg.get("naming") or {}
    cover = cfg.get("cover") or {}
    printing = cfg.get("print") or {}
    duration = duration_text(req.duration_min)
    if adapted:
        duration = f"{duration_text(adapted.duration(req.duration_min))} (temps adapté)"
    banner = ""
    if with_solutions:
        banner = r"\\[0.3cm]\Large\textbf{SOLUTIONNAIRE}"
        if printing.get("seed_on_solution", True):
            banner += rf"\\[0.15cm]\normalsize\textmd{{N\textsuperscript{{o}} de tirage : {plan.seed}}}"
    version_label = naming.get("version_label", "Version")
    version = str(vp.number)
    if req.makeup:
        version_label, version = "Reprise", (str(vp.number) if len(plan.versions) > 1 else "")
    fields = {
        "version": version,
        "school": cfg.get("school", ""),
        "course": latex_escape(printed_code(req.course, cfg)),
        "course_title": course_cfg.get("title", ""),
        "group_paren": f" ({group})" if group else "",
        "date_long": date_long_fr(req.date),
        # each name stays on one line when several teachers wrap onto a second line
        "professor": join_names([rf"\mbox{{{latex_escape(n)}}}" for n in req.professors]),
        "duration": duration,
        "exam_number": str(req.exam_number),
        "exam_heading": exam_heading(req.exam_number, latex_escape(ed.title), naming.get("exam_label", "Examen")),
        "total": _fmt_points(total),
        "summary": _summary_text(ed, vp.placed, lib),
        "solution_banner": banner,
        "exam_label": naming.get("exam_label", "Examen"),
        "version_label": version_label,
        "professor_label": _professor_label(cover, len(req.professors)),
        "name_label": cover.get("name_label", "NOM"),
        "instructions": cover.get("instructions", ""),
        "note": cover.get("note", ""),
        "logo": logo_tex(lib),
    }
    cover_tex = lib.template("cover.tex", req.course)
    # covers written before named/final exams print "<<exam_label>> \#<<exam_number>>"
    cover_tex = cover_tex.replace(r"<<exam_label>> \#<<exam_number>>", "<<exam_heading>>")
    if req.makeup and len(plan.versions) == 1:
        cover_tex = cover_tex.replace("<<version_label>> <<version>>", "<<version_label>>")
    preamble = latex.fill(lib.template("preamble.tex", req.course), fields)
    preamble += "\n" + footer_tex(lib, plan, vp, adapted=bool(adapted), solution=with_solutions)
    if adapted:
        preamble += adapted_preamble(adapted)
    out = [preamble, r"\begin{document}", latex.fill(cover_tex, fields)]
    figures: list[str] = []
    show_bareme = printing.get("bareme_on_copy", True)
    for si, sec in enumerate(ed.sections):
        items = [p for p in vp.placed if p.section == si]
        if not items:
            continue
        sec_pts = sum(p.points for p in items)
        if sec.type == "conceptuel":
            out.append(rf"\section{{{sec.title} (\rule{{1cm}}{{0.4pt}}/{_fmt_points(sec_pts)} points)}}")
        else:
            out.append(rf"\section{{{sec.title}}}")
        for p in items:
            q = lib.get(p.question_id)
            figures += q.figures
            out.append(f"{latex.MARKER}{q.id}")
            if sec.type == "conceptuel":
                out.append(r"\subsection{}")
            else:
                out.append(rf"\subsection{{(\rule{{1cm}}{{0.4pt}}/{_fmt_points(p.points)} points)}}")
            out.append(question_tex(q, p))
            scale = scaled_bareme(q, p.points)
            if scale and (show_bareme or with_solutions):
                out.append(bareme_line(scale))
            if with_solutions:
                out.append(r"\par\medskip\noindent\rule{\linewidth}{0.8pt}\par\textbf{\large Solution}\par")
                out.append(solution_tex(q, p))
                if scale:
                    out.append(bareme_table(scale, V.formatted(q, p.values), V.formatted_si(q, p.values)))
            if sec.type != "conceptuel" or (adapted and adapted.one_per_page):
                out.append(r"\newpage")
        out.append(f"{latex.MARKER}")
    out.append(rf"\hfill \textbf{{Total : {_fmt_points(total)} points}}")
    if not with_solutions:
        sheet = formula_sheet_tex(lib, plan)
        if sheet:
            out.append(sheet)
    out.append(r"\end{document}")
    return "\n\n".join(out) + "\n", sorted(set(figures))


# ------------------------------------------------------------------ homework and extra exercises
_JUSTIF_RE = re.compile(r"\\noindent\s*\\textbf\{Justification\s*:\}.*?(?=\n\s*\n|\Z)", re.S)
_RULE_LINE_RE = re.compile(r"^[ \t]*\\rule\{\\linewidth\}\{[^}]*\}[ \t]*(\\\\(\[[^\]]*\])?)?[ \t]*$", re.M)
_SPACE_RE = re.compile(r"\\(vfill|newpage|clearpage)\b|\\vspace\*?\{[^}]*\}")


def strip_answer_space(tex: str) -> str:
    """A question as homework prints it: the « Justification : ____ » lines become one line asking for a
    justification, and blank answer space (\\vfill, \\vspace, ruled lines, page breaks) goes away."""
    tex = _JUSTIF_RE.sub(r"\\textit{Justifiez votre réponse.}", tex)
    tex = _RULE_LINE_RE.sub("", tex)
    tex = _SPACE_RE.sub("", tex)
    return re.sub(r"\n{3,}", "\n\n", tex).strip()


def build_homework(lib: Library, plan: ExamPlan, vp: VersionPlan, *, with_solutions: bool) -> tuple[str, list[str]]:
    """Homework (devoir) or extra exercises: a short heading, the questions right below it, one after the other,
    with no answer space and no points."""
    req, ed = plan.request, plan.exam_def
    cfg = lib.config
    course_cfg = (cfg.get("courses") or {}).get(req.course, {})
    label = req.material_label
    heading = latex_escape(ed.title) if ed.title else f"{label} {req.exam_number}" if req.exam_number != "final" else label
    when = (r"À remettre le " if req.material == "devoir" else "") + date_long_fr(req.date)
    code = latex_escape(printed_code(req.course, cfg))
    title = course_cfg.get("title", "")
    prof_label = _professor_label(cfg.get("cover") or {}, len(req.professors))
    profs = join_names([latex_escape(n) for n in req.professors])
    fields = {
        "version": "1", "school": latex_escape(str(cfg.get("school", ""))), "course": code, "course_title": title,
        "course_line": " · ".join(x for x in (code, title) if x), "heading": heading,
        "solution_mark": r"\hfill\textbf{Solutionnaire}" if with_solutions else "",
        "when": when, "date_long": date_long_fr(req.date),
        "professor": profs, "professor_label": prof_label,
        "professor_line": (r"{\small " + prof_label + " : " + profs + r"}\par") if req.professors else "",
    }
    kind = req.material if req.material in {"devoir", "exercices"} else "devoir"
    out = [latex.fill(lib.template(f"{kind}_preamble.tex", req.course), fields), r"\begin{document}",
           latex.fill(lib.template(f"{kind}_heading.tex", req.course), fields)]
    figures: list[str] = []
    n = 0
    several = len({p.section for p in vp.placed}) > 1
    for si, sec in enumerate(ed.sections):
        items = [p for p in vp.placed if p.section == si]
        if not items:
            continue
        if several:
            out.append(rf"\subsection*{{{latex_escape(sec.title)}}}")
        for p in items:
            q = lib.get(p.question_id)
            figures += q.figures
            n += 1
            out.append(rf"\par\medskip\noindent\textbf{{{n}.}} " + strip_answer_space(question_tex(q, p)))
            if with_solutions:
                out.append(r"\par\smallskip\noindent\textit{Solution.}\par")
                out.append(solution_tex(q, p))
    out.append(r"\end{document}")
    return "\n\n".join(out) + "\n", sorted(set(figures))


# ------------------------------------------------------------------ answer key (clé de correction)
def key_answers(q: Question, p: Placed) -> list[tuple[str, str]]:
    """[(part, LaTeX answer)] for one placed question: the final values, or the letter for a conceptual one."""
    if q.type == "conceptuel":
        return [("", rf"\textbf{{\large {p.answer}}}" if p.answer else r"\textit{?}")]
    if not q.parts:
        return [("", r"\textit{voir le solutionnaire}")]
    try:
        results = solve_parts(q, p.values, with_latex=False)
    except Exception as exc:  # noqa: BLE001 - shown in the key, never fatal
        return [("", rf"\textit{{calcul impossible : {latex_escape(str(exc))[:80]}}}")]
    sig = {pt.key: pt.sigfigs for pt in q.parts}
    out = []
    for r in results:
        val = fmt_sig(r.value, sig.get(r.key, 3))
        out.append((r.key, rf"\qty{{{val}}}{{{r.unit}}}" if r.unit else rf"\num{{{val}}}"))
    return out


def key_tex(lib: Library, plan: ExamPlan) -> str:
    """One page (or a few) with every version side by side: the grader's answer key."""
    req, ed = plan.request, plan.exam_def
    cfg = lib.config
    naming = cfg.get("naming") or {}
    nv = len(plan.versions)
    landscape = nv > 3
    width = 25.0 if landscape else 18.0
    first_cols = 0.7 + 4.2 + 1.0
    col = max(2.4, (width - first_cols) / max(nv, 1) - 0.25)
    heading = exam_heading(req.exam_number, latex_escape(ed.title), naming.get("exam_label", "Examen"))
    if req.makeup:
        heading += " --- Reprise"
    vlabel = "Reprise" if req.makeup else naming.get("version_label", "Version")
    head = " & ".join([r"\textbf{\#}", r"\textbf{Question}", r"\textbf{Pts}"] +
                      [rf"\textbf{{{vlabel} {v.number}}}" for v in plan.versions])
    rows: list[str] = []
    n_rows = max((len(v.placed) for v in plan.versions), default=0)
    last_section = None
    for i in range(n_rows):
        cells = [v.placed[i] if i < len(v.placed) else None for v in plan.versions]
        first = next((c for c in cells if c), None)
        if first is None:
            continue
        if first.section != last_section:
            last_section = first.section
            rows.append(rf"\multicolumn{{{3 + nv}}}{{l}}{{\rule{{0pt}}{{3ex}}\textbf{{{latex_escape(ed.sections[first.section].title)}}}}} \\ \hline")
        ids = {c.question_id for c in cells if c}
        same = len(ids) == 1
        try:
            title = latex_escape(lib.get(first.question_id).title) if same else r"\textit{selon la version}"
        except KeyError:
            title = latex_escape(first.question_id)
        pts = {_fmt_points(c.points) for c in cells if c}
        out_cells = []
        for c in cells:
            if c is None:
                out_cells.append("")
                continue
            try:
                q = lib.get(c.question_id)
            except KeyError:
                out_cells.append(r"\textit{question introuvable}")
                continue
            lines = [(rf"{_part_label(k)}~" if k else "") + a for k, a in key_answers(q, c)]
            scale = scaled_bareme(q, c.points)
            if scale and q.type != "conceptuel":
                lines.append(r"{\scriptsize\textit{Barème : " + ", ".join(f"{_part_label(b.part)}~{_fmt_points(b.points)}" for b in scale) + "}}")
            if not same:
                lines.insert(0, rf"{{\scriptsize\textit{{{latex_escape(q.title)}}}}}")
            out_cells.append(r"\newline ".join(lines))
        rows.append(" & ".join([str(i + 1), title, "/".join(sorted(pts))] + out_cells) + r" \\ \hline")
    cols = r"|p{0.5cm}|>{\raggedright\arraybackslash}p{4.0cm}|p{0.8cm}|" + "|".join([rf">{{\raggedright\arraybackslash}}p{{{col:.2f}cm}}"] * nv) + "|"
    school = latex_escape(str(cfg.get("school") or ""))
    return rf"""\documentclass[10pt]{{article}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{lmodern}}
\usepackage[french]{{babel}}
\usepackage[letterpaper,{'landscape,' if landscape else ''}margin=1.5cm]{{geometry}}
\usepackage{{amsmath,amssymb,longtable,array}}
\usepackage{{siunitx}}
\sisetup{{locale = FR, group-digits = none}}
\setlength{{\parindent}}{{0pt}}
\renewcommand{{\arraystretch}}{{1.3}}
\pagestyle{{plain}}
\begin{{document}}
{{\small {school}\hfill {latex_escape(printed_code(req.course, cfg))} · {session_code(req.date, cfg.get('sessions'))}}}
\begin{{center}}
{{\Large\bfseries Clé de correction --- {heading}}}\\[3pt]
{{\small {date_long_fr(req.date)} · {nv} version{'s' if nv > 1 else ''} · N\textsuperscript{{o}} de tirage : {plan.seed}}}
\end{{center}}
\begin{{longtable}}{{{cols}}}
\hline
{head} \\ \hline
\endhead
{chr(10).join(rows)}
\end{{longtable}}
{{\footnotesize Réponses finales calculées pour les valeurs de chaque version ; la démarche complète est dans les solutionnaires.}}
\end{{document}}
"""


# ------------------------------------------------------------------ print-ready bundle
def print_bundle(version_pdfs: list[Path], copies: int, dest: Path, *, duplex: bool = True) -> Path:
    """All copies in one PDF, versions alternated (v1, v2, v3, v1…) so they come out ready to hand out by seat.
    With duplex, a version with an odd number of pages gets a blank page so the next copy starts on a new sheet."""
    from pypdf import PdfReader, PdfWriter
    readers = [PdfReader(str(p)) for p in version_pdfs]
    w = PdfWriter()
    for i in range(copies):
        r = readers[i % len(readers)]
        for page in r.pages:
            w.add_page(page)
        if duplex and len(r.pages) % 2:
            box = r.pages[-1].mediabox
            w.add_blank_page(width=float(box.width), height=float(box.height))
    with open(dest, "wb") as f:
        w.write(f)
    return dest


# ------------------------------------------------------------------ export
@dataclass
class ExportResult:
    folder: Path
    files: list[Path]
    record: Path
    warnings: list[str]


def export_dir(lib: Library, req: ExamRequest) -> Path:
    return lib.exports_dir / req.course / f"{material_word(req)}_{req.exam_number}_{session_code(req.date, lib.config.get('sessions'))}"


def export_exam(lib: Library, plan: ExamPlan, *, record_usage: bool = True, keep_tex: bool = True,
                root: Path | None = None) -> ExportResult:
    """Compile every version. `root`: the folder that receives Examen_<n>_<session> (default exports/<course>/),
    e.g. the course folder's Examens/ (planner.course_folder)."""
    req = plan.request
    folder = root / export_dir(lib, req).name if root else export_dir(lib, req)
    folder.mkdir(parents=True, exist_ok=True)
    cfg = lib.config.get("latex") or {}
    files: list[Path] = []
    warnings = list(plan.warnings)
    exam_pdfs: list[Path] = []

    def compile_into(tex: str, figs: list[str], tmpd: Path, name: str) -> Path:
        if lib.config.get("logo"):
            figs = figs + [Path(lib.config["logo"]).name]
        missing = lib.copy_figures(figs, tmpd)
        warnings.extend(f"Figure introuvable : {m}" for m in missing)
        res = latex.compile_tex(tex, tmpd, name, engine=cfg.get("engine", "pdflatex"), engine_path=cfg.get("path", ""))
        dest = folder / f"{name}.pdf"
        shutil.copy2(res.pdf, dest)
        files.append(dest)
        if keep_tex:
            (folder / "tex").mkdir(exist_ok=True)
            (folder / "tex" / f"{name}.tex").write_text(tex, encoding="utf-8")
        return dest

    with tempfile.TemporaryDirectory(prefix="examgen-") as tmp:
        tmpd = Path(tmp)
        for vp in plan.versions:
            base = version_basename(req, vp.number, lib.config)
            for with_sol, suffix in ((False, ""), (True, solution_suffix(lib.config))):
                tex, figs = build_document(lib, plan, vp, with_solutions=with_sol)
                pdf = compile_into(tex, figs, tmpd, base + suffix)
                if not with_sol:
                    exam_pdfs.append(pdf)
            a = req.adapted
            if a and (not a.versions or vp.number in a.versions):
                tex, figs = build_document(lib, plan, vp, with_solutions=False, adapted=a)
                compile_into(tex, figs, tmpd, base + "_adapte")
        if req.material == "examen" and (lib.config.get("print") or {}).get("answer_key", True):
            try:
                compile_into(key_tex(lib, plan), [], tmpd, exam_prefix(lib, req) + "_cle")
            except latex.LatexError as exc:
                warnings.append(f"Clé de correction non produite : {exc}")
    if req.print_copies and exam_pdfs:
        dest = folder / f"{exam_prefix(lib, req)}_impression.pdf"
        print_bundle(exam_pdfs, req.print_copies, dest, duplex=req.duplex)
        files.append(dest)
    record = folder / ("record_reprise.json" if req.makeup else "record.json")
    data = plan.to_dict(lib)
    data["generated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    data["files"] = [f.name for f in files]
    # answers for the record (best effort)
    for v in data["versions"]:
        for item in v["placed"]:
            q = lib.get(item["question_id"])
            if q.parts:
                try:
                    item["answers"] = {r.key: {"name": r.name, "value": r.value, "unit": r.unit}
                                       for r in solve_parts(q, item["values"], with_latex=False)}
                except Exception as exc:  # noqa: BLE001
                    item["answers_error"] = str(exc)
    record.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    if record_usage:
        add_usage(lib, plan)
    return ExportResult(folder, files, record, sorted(set(warnings)))


# ------------------------------------------------------------------ usage history
def _usage_path(lib: Library) -> Path:
    return lib.root / "usage.json"


def load_usage(lib: Library) -> dict[str, list[dict]]:
    p = _usage_path(lib)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def add_usage(lib: Library, plan: ExamPlan) -> None:
    usage = load_usage(lib)
    req = plan.request
    tag = usage_tag(lib, req)
    for vp in plan.versions:
        for p in vp.placed:
            entries = usage.setdefault(p.question_id, [])
            entry = {"date": req.date.isoformat(), "exam": tag, "course": req.course}
            if entry not in entries:
                entries.append(entry)
    _usage_path(lib).write_text(json.dumps(usage, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ single question preview / test
def preview_question(lib: Library, q: Question, *, seed: int = 1, n: int = 1, with_solution: bool = True,
                     workdir: Path | None = None) -> tuple[Path, list[dict[str, Any]]]:
    """Compile one question with `n` random value sets. Returns the PDF and the drawn values."""
    rng = random.Random(seed)
    draws: list[dict[str, Any]] = []
    sec_type = q.type
    ed = ExamDef(q.course, 0, 0, [ExamSection("Aperçu", sec_type, [])])
    req = ExamRequest(q.course, 0, dt.date.today(), "", n_versions=n)
    cfg = lib.config.get("latex") or {}
    chunks = [latex.fill(lib.template("preamble.tex", q.course), {"version": "1"}), r"\begin{document}"]
    for i in range(n):
        vals = V.draw(q, rng, avoid=draws)
        draws.append(vals)
        order, answer = _choice_shuffle(q, rng, False)
        p = Placed("0.0.0", 0, q.id, q.points, vals, order, answer)
        chunks.append(f"{latex.MARKER}{q.id}")
        label = ", ".join(f"{k} = {V.fmt_plain(v) if not isinstance(v, str) else '(texte)'}" for k, v in vals.items())
        chunks.append(rf"\section*{{Tirage {i + 1}}}\textit{{\small {latex_escape(label)}}}")
        chunks.append(r"\subsection*{}" if q.type == "conceptuel" else rf"\subsection*{{({_fmt_points(q.points)} points)}}")
        chunks.append(question_tex(q, p))
        if with_solution:
            chunks.append(r"\par\medskip\noindent\rule{\linewidth}{0.8pt}\par\textbf{\large Solution}\par")
            chunks.append(solution_tex(q, p))
        chunks.append(r"\newpage")
    chunks.append(r"\end{document}")
    tex = "\n\n".join(chunks)
    own_tmp = workdir is None
    wd = Path(tempfile.mkdtemp(prefix="examgen-q-")) if own_tmp else workdir
    lib.copy_figures(q.figures, wd)
    res = latex.compile_tex(tex, wd, "apercu", engine=cfg.get("engine", "pdflatex"),
                            engine_path=cfg.get("path", ""), runs=1)
    _ = (ed, req)
    return res.pdf, draws
