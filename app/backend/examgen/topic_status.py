"""Status of each topic of the question bank in the course (devis ministériel), and the topics an exam should cover.

Each topic of a course is tagged in the course's plan de cours file (plans_de_cours/<course>.yaml, key
`topic_status`):

    dm   devis ministériel: obligatory, every one should be evaluated during the session
    c    au choix: taught when the teacher chooses to
    ne   non enseigné: not taught this time; a question drawn from it is a warning

A course that draws from another course's bank (`questions_from`) inherits that course's tags, its own win.

The échéancier of the course says which topics are taught before each exam. Its séances are free text
(« Section 1.13 : effet Doppler sonore »), so the topics are recognised by their folder name and label
(« Doppler », « Effet Doppler »). This gives the exam generator a starting structure and the warnings.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import planner as PL

if TYPE_CHECKING:
    from .library import ExamDef, Library

STATUSES = {"dm": "Devis ministériel (obligatoire)", "c": "Au choix", "ne": "Non enseigné"}
SHORT = {"dm": "DM", "c": "C", "ne": "NE"}
_ALIASES = {"devis": "dm", "obligatoire": "dm", "devis ministeriel": "dm", "choix": "c", "au choix": "c",
            "non enseigne": "ne", "non-enseigne": "ne"}


class TopicStatusError(ValueError):
    pass


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(ch for ch in s if not unicodedata.combining(ch)).lower()


def normalize_status(v: Any) -> str:
    """'DM', 'dm', 'Obligatoire' -> 'dm'; '', None, 'aucun' -> '' (no tag)."""
    t = _plain(v).strip()
    if t in ("", "aucun", "none", "-"):
        return ""
    t = _ALIASES.get(t, t)
    if t not in STATUSES:
        raise TopicStatusError(f"Statut de sujet inconnu : {v!r} (DM, C ou NE)")
    return t


# Built-in tags for the starter courses, from the devis of Sciences de la nature (200.B1, version 2021):
# 0P01 Mécanique, 0P02 Électricité et magnétisme, 0P03 Ondes et physique moderne. A topic the devis names is DM; the
# others of the bank are C. For 0P03 the devis names « physique quantique » and « physique nucléaire » without a list:
# the photoelectric effect and radioactive decay stand for them, the other modern-physics topics are C.
# A course uses these until its own tags are saved (the first change copies them into its plan de cours file).
_DEVIS_200B1 = {
    "203-SN1-RE": ["Cinematique_1D", "Projectile", "Mouvement_circulaire", "Lois_Newton", "Frottement_plan_incline",
                   "Travail_energie", "Quantite_mouvement", "Rotation", "Equilibre_statique", "Moment_cinetique",
                   "Centre_masse"],
    "203-SN2-RE": ["Coulomb", "Champ_electrique", "Potentiel_electrique", "Particules_champ_electrique",
                   "Courant_resistance", "Circuits", "Condensateurs", "Force_magnetique", "Induction"],
    "203-SN3-RE": ["MHS", "Onde_progressive", "Onde_sinusoidale", "Onde_stationnaire", "Intensite", "Polarisation",
                   "Interference", "Diffraction", "Interference_diffraction", "Conduction_thermique",
                   "Radiation_thermique", "Corps_noir", "Corps_gris", "Effet_de_serre", "Forcage_radiatif",
                   "Photoelectrique", "Desintegration"],
}


def default_statuses(lib: "Library", course: str) -> dict[str, str]:
    """Built-in tags of a starter course: DM for the topics its devis names, C for the other topics of its bank."""
    dm = _DEVIS_200B1.get(course)
    if not dm:
        return {}
    d = lib.questions_dir / course
    names = sorted(p.name for p in d.iterdir() if p.is_dir()) if d.is_dir() else []
    return {t: "dm" if t in dm else "c" for t in names}


# ------------------------------------------------------------------ storage
def _store(lib: "Library"):
    from .plan_cours import CourseInfoStore
    return CourseInfoStore(lib.root)


def own_statuses(lib: "Library", course: str) -> dict[str, str]:
    """The course's saved tags, else the built-in ones of a starter course."""
    try:
        saved = dict(_store(lib).get(course).topic_status)
    except (ValueError, OSError):
        saved = {}
    return saved or default_statuses(lib, course)


def statuses(lib: "Library", course: str) -> dict[str, str]:
    """Tags of the course's topics: its own, then those of the banks it draws from."""
    out: dict[str, str] = {}
    for src in reversed(lib.course_sources(course)):
        out.update(own_statuses(lib, src))
    return out


def set_statuses(lib: "Library", course: str, changes: dict[str, Any]) -> dict[str, str]:
    """Change some tags of a course ('' removes one). Returns the course's own tags."""
    st = _store(lib)
    info = st.get(course)
    if not info.topic_status:  # start from the built-in tags, so changing one keeps the others
        info.topic_status = default_statuses(lib, course)
    for topic, v in (changes or {}).items():
        topic = str(topic).strip()
        if not topic or "/" in topic or topic.startswith("."):
            raise TopicStatusError(f"Sujet invalide : {topic!r}")
        s = normalize_status(v)
        if s:
            info.topic_status[topic] = s
        else:
            info.topic_status.pop(topic, None)
    st.save(info)
    return dict(info.topic_status)


# ------------------------------------------------------------------ recognising topics in an échéancier
_STOP = {"de", "du", "des", "la", "le", "les", "et", "a", "au", "aux", "en", "d", "l", "un", "une", "sur", "par",
         "pour", "dans", "avec", "son", "sa", "ses", "partie", "section", "sections"}


def _words(text: str) -> set[str]:
    out = set()
    for w in re.split(r"[^a-z0-9]+", _plain(text)):
        if not w or w in _STOP or w.isdigit():
            continue
        if len(w) > 3 and w[-1] in "sx":   # plural
            w = w[:-1]
        if len(w) > 4 and w[-1] == "e":    # feminine: résonnante / résonnants
            w = w[:-1]
        out.add(w)
    return out


def topic_keys(name: str, label: str = "") -> list[set[str]]:
    """Word sets that name a topic: its folder name, and each part of its label (« A / B »)."""
    keys = [_words(name.replace("_", " "))]
    for part in re.split(r"[/;]", label or ""):
        keys.append(_words(part))
    return [k for k in keys if k]


def match_topics(text: str, labels: dict[str, str]) -> list[str]:
    """Bank topics named in a line of the échéancier."""
    words = _words(text)
    if not words:
        return []
    return sorted(t for t, lab in labels.items() if any(k <= words for k in topic_keys(t, lab)))


@dataclass
class Taught:
    """What an échéancier says about the topics of an exam."""
    plan: PL.CoursePlan | None = None
    since_last: list[str] = field(default_factory=list)   # topics taught since the previous exam, up to this one
    so_far: list[str] = field(default_factory=list)       # topics taught from the start up to this exam
    in_plan: list[str] = field(default_factory=list)      # topics anywhere in the échéancier
    sources: dict[str, list[str]] = field(default_factory=dict)  # topic -> lines of the échéancier naming it
    exam_found: bool = False                              # the échéancier has a séance for this exam

    def to_dict(self) -> dict[str, Any]:
        p = self.plan
        return {"plan": {"course": p.course, "name": p.name, "title": p.title} if p else None,
                "since_last": self.since_last, "so_far": self.so_far, "in_plan": self.in_plan,
                "sources": self.sources, "exam_found": self.exam_found}


def course_plan(lib: "Library", course: str, date: dt.date | None) -> tuple[PL.CoursePlan, PL.Calendar] | None:
    """The échéancier of the course for the semester of `date` (else the most recent one)."""
    st = PL.PlanStore(lib.root)
    found = []
    for c, name in st.plan_ids():
        if c != course:
            continue
        try:
            plan = st.plan(c, name)
            cal = st.calendar(plan.calendar)
        except (PL.PlanError, ValueError, OSError):
            continue
        found.append((plan, cal))
    if not found:
        return None
    if date:
        for plan, cal in found:
            if cal.start - dt.timedelta(days=14) <= date <= (cal.finals_end or cal.end) + dt.timedelta(days=14):
                return plan, cal
        before = [x for x in found if x[1].start <= date]
        if before:
            return max(before, key=lambda x: x[1].start)
    return max(found, key=lambda x: x[1].start)


def _session_dates(plan: PL.CoursePlan, cal: PL.Calendar) -> dict[int, dt.date]:
    out: dict[int, dt.date] = {}
    try:
        rows = PL.build_schedule(cal, plan.for_group()).rows
    except (PL.PlanError, ValueError):
        return out
    for r in rows:
        if r.session is not None and r.session not in out:
            out[r.session] = r.date
    return out


def taught_topics(lib: "Library", course: str, number: int | str, date: dt.date | None = None) -> Taught:
    from .library import FINAL
    found = course_plan(lib, course, date)
    if not found:
        return Taught()
    plan, cal = found
    cfg_labels = lib.config.get("topics") or {}
    labels = {t: str(cfg_labels.get(t) or t.replace("_", " ")) for t in lib.topics(course)}
    per_session: list[list[tuple[str, str]]] = []
    for s in plan.sessions:
        hits = []
        for line in s.topics:
            for t in match_topics(line, labels):
                hits.append((t, line))
        per_session.append(hits)

    end = next((i for i, s in enumerate(plan.sessions) if s.exam == number), None)
    exam_found = end is not None
    if end is None:
        dates = _session_dates(plan, cal)
        if date and dates:
            before = [i for i, d in dates.items() if d <= date]
            end = max(before) if before else -1
        else:
            end = len(plan.sessions) - 1
    start = 0
    if number != FINAL:
        prev = [i for i, s in enumerate(plan.sessions[:max(end, 0)]) if s.exam is not None and s.exam != number]
        start = prev[-1] + 1 if prev else 0

    def collect(lo: int, hi: int) -> list[str]:
        seen: list[str] = []
        for hits in per_session[lo:hi + 1]:
            for t, _ in hits:
                if t not in seen:
                    seen.append(t)
        return seen

    sources: dict[str, list[str]] = {}
    for hits in per_session:
        for t, line in hits:
            if line not in sources.setdefault(t, []):
                sources[t].append(line)
    return Taught(plan, collect(start, end), collect(0, end), collect(0, len(per_session) - 1), sources, exam_found)


# ------------------------------------------------------------------ what has been evaluated
_TAG_RE = re.compile(r"^Examen_(.+)_([A-Za-z]+\d{2})(_reprise)?$")


def evaluated_topics(lib: "Library", course: str, session: str, *, skip_exam: int | str | None = None) -> dict[str, list[str]]:
    """Topics of the questions exported for the course's exams of this session: topic -> exam labels."""
    from .generate import load_usage
    from .library import FINAL, exam_id
    out: dict[str, list[str]] = {}
    for qid, entries in load_usage(lib).items():
        parts = qid.split("/")
        if len(parts) != 3:
            continue
        for e in entries:
            m = _TAG_RE.match(str(e.get("exam") or ""))
            if not m or e.get("course") != course or m.group(2) != session:
                continue
            try:
                n = exam_id(m.group(1))
            except ValueError:
                continue
            if skip_exam is not None and n == skip_exam:
                continue
            label = "Examen final" if n == FINAL else f"Examen {n}"
            lst = out.setdefault(parts[1], [])
            if label not in lst:
                lst.append(label)
    return out


def structure_topics(ed: "ExamDef", *, sure_only: bool = False) -> list[str]:
    """Topics of an exam structure. `sure_only`: those certain to be drawn (a slot naming fewer topics than
    it draws questions draws from each of them only by chance)."""
    out: list[str] = []
    for sec in ed.sections:
        for sl in sec.slots:
            base = list(dict.fromkeys(t.partition("/")[0] for t in sl.topics))   # « Topic/Subtopic » → Topic
            if sure_only and len(base) > 1 and sl.count < len(base):
                continue
            for t in base:
                if t not in out:
                    out.append(t)
    return out


def check(lib: "Library", course: str, number: int | str, date: dt.date, ed: "ExamDef",
          placed: list[str] | None = None) -> dict[str, Any]:
    """Statuses, taught topics, and the two warnings: obligatory topics still not evaluated this session,
    and topics not taught that the exam draws from."""
    from .generate import session_code
    from .library import FINAL
    st = statuses(lib, course)
    topics = lib.topics(course)
    session = session_code(date, lib.config.get("sessions"))
    taught = taught_topics(lib, course, number, date)
    evaluated = evaluated_topics(lib, course, session, skip_exam=number)
    here = list(placed) if placed else structure_topics(ed, sure_only=True)
    in_structure = structure_topics(ed)
    ne_selected = [t for t in dict.fromkeys([*in_structure, *(placed or [])]) if st.get(t) == "ne"]
    dm = [t for t in topics if st.get(t) == "dm"]
    remaining = []
    for t in dm:
        if t in evaluated or t in here:
            continue
        remaining.append({"topic": t, "maybe": t in in_structure,
                          "taught": t in taught.so_far, "in_plan": t in taught.in_plan})
    return {
        "statuses": st, "session": session, "taught": taught.to_dict(), "evaluated": evaluated,
        "dm_total": len(dm), "dm_remaining": remaining, "ne_selected": ne_selected,
        "is_final": number == FINAL,
    }


def suggested_topics(lib: "Library", course: str, number: int | str, date: dt.date | None) -> tuple[list[str], Taught]:
    """Topics for a new exam: those the échéancier teaches since the previous exam (the whole course for the
    final), without the topics tagged NE. Without an échéancier: every topic not tagged NE."""
    from .library import FINAL
    st = statuses(lib, course)
    taught = taught_topics(lib, course, number, date)
    if taught.plan is not None:
        pool = taught.so_far if number == FINAL else taught.since_last
        if number == FINAL and not pool:
            pool = taught.in_plan
    else:
        pool = []
    if not pool:
        pool = lib.topics(course)
    return [t for t in pool if st.get(t) != "ne"], taught
