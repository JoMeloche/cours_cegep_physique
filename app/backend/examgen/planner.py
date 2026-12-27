"""Semester planning: a calendar (holidays, day swaps), a course's weekly meetings, and its ordered list of
class sessions, turned into a dated day-to-day plan.

Files in the library:
    calendars/<code>.yaml          e.g. calendars/A26.yaml, shared by every course of that semester
    echeanciers/<course>/<name>.yaml  e.g. echeanciers/203-SN3-RE/A26-g2.yaml, one per course, semester and group

The planner walks the semester one day at a time. A day off cancels the meetings that fall on it; a swapped
day ("mercredi 25 novembre : horaire du lundi") runs another weekday's meetings instead of its own. Each
meeting is a slot of one kind (théorie or labo); sessions of that kind take the slots of that kind in order.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

import yaml

WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
WEEKDAYS_SHORT = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
MONTHS_SHORT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juill.", "août", "sept.", "oct.", "nov.", "déc."]
KINDS = {"theorie": "Théorie", "labo": "Laboratoire"}
KIND_SHORT = {"theorie": "Théo", "labo": "Labo"}
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
LAB_ID_RE = re.compile(r"^[A-Za-z0-9_-]+/[A-Za-z0-9_-]+$")
GROUP_SUFFIX_RE = re.compile(r"\s*[·•,–—-]?\s*\bgr(?:ou)?pe?\s+\S+\s*$", re.I)
LAB_NUM_RE = re.compile(r"\blabo(?:ratoire)?\s*(?:n[°o]\s*)?(\d{1,2})\b", re.I)

# Color code of the échéancier: each séance falls in one category (found from its text, or chosen by hand),
# and each category has a color, the same on screen and in the PDF. A plan can change the colors (`colors:`).
CATEGORIES: dict[str, tuple[str, str]] = {   # key -> (label, default color)
    "theorie": ("Théorie", "#3B82F6"),
    "labo": ("Laboratoire", "#10B981"),
    "examen": ("Examen", "#EF4444"),
    "quiz": ("Quiz", "#F59E0B"),
    "evaluation": ("Autre évaluation", "#EC4899"),
    "revision": ("Révision", "#8B5CF6"),
    "conge": ("Congé", "#94A3B8"),
}
COLOR_RE = re.compile(r"^#?([0-9A-Fa-f]{6})$")
_EXAM_RE = re.compile(r"\b(examens?|exam|intra|test)\b", re.I)
_QUIZ_RE = re.compile(r"\b(quiz|mini[- ]?tests?)\b", re.I)
_EVAL_RE = re.compile(r"\b(présentations?\s+orales?|exposés?|évaluations?|oral)\b", re.I)
_REVIEW_RE = re.compile(r"^\s*(révision|revision|retour sur|période de questions)", re.I)


# How séances find their period.
#   type  (files before 2.3): théorie séances take the théorie periods in order, labo séances the labo periods.
#   ordre: one list, in order. A period's kind is its room: a labo séance only goes to a period in a lab room,
#          a théorie séance goes anywhere. Labs are not every week: lab rooms also host theory.
PLACEMENTS = {"type": "Chaque type dans ses périodes", "ordre": "Dans l'ordre, labos en local de labo"}


def check_placement(v: Any) -> str:
    p = str(v or "type").strip().lower()
    if p not in PLACEMENTS:
        raise PlanError(f"Placement des séances inconnu : {v!r} ({', '.join(PLACEMENTS)})")
    return p


def check_color(v: Any) -> str:
    m = COLOR_RE.match(str(v or "").strip())
    if not m:
        raise PlanError(f"Couleur invalide : {v!r} (format #RRGGBB)")
    return "#" + m.group(1).upper()


def check_category(v: Any) -> str:
    c = str(v or "").strip().lower()
    c = {"théorie": "theorie", "théo": "theorie", "theo": "theorie", "lab": "labo", "laboratoire": "labo",
         "exam": "examen", "révision": "revision", "évaluation": "evaluation", "congé": "conge", "auto": ""}.get(c, c)
    if c and c not in CATEGORIES:
        raise PlanError(f"Catégorie de séance inconnue : {v!r} ({', '.join(CATEGORIES)})")
    return c


class PlanError(ValueError):
    pass


def check_code(code: str, what: str = "Nom") -> str:
    code = str(code or "").strip()
    if not CODE_RE.match(code):
        raise PlanError(f"{what} invalide : {code!r} (lettres, chiffres, - et _ seulement)")
    return code


def weekday_index(day: Any) -> int:
    """'lundi', 'Lun', 'monday', 0 … 6 -> 0 … 6 (Monday = 0)."""
    if isinstance(day, int) and not isinstance(day, bool) and 0 <= day <= 6:
        return day
    t = str(day or "").strip().lower().rstrip(".")
    english = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for i, (fr, en) in enumerate(zip(WEEKDAYS, english)):
        if t and (fr.startswith(t) and len(t) >= 3 or en.startswith(t) and len(t) >= 3):
            return i
    raise PlanError(f"Jour de la semaine inconnu : {day!r}")


def to_date(v: Any, what: str = "date") -> dt.date:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v).strip()[:10])
    except ValueError as exc:
        raise PlanError(f"{what} invalide : {v!r} (format AAAA-MM-JJ)") from exc


def date_short_fr(d: dt.date) -> str:
    """'ven. 21 août'"""
    day = "1er" if d.day == 1 else str(d.day)
    return f"{WEEKDAYS_SHORT[d.weekday()]} {day} {MONTHS_SHORT[d.month - 1]}"


_CLOCK_RE = re.compile(r"\s*(\d{1,2})\s*(?:[:h]\s*(\d{2})?)?\s*", re.I)


def parse_clock(v: Any, what: str = "Heure") -> dt.time:
    """'13:00', '8h15', '8 h', 13, a datetime.time -> datetime.time."""
    if isinstance(v, dt.time):
        return v.replace(second=0, microsecond=0)
    if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 23:
        return dt.time(v, 0)
    if isinstance(v, int) and not isinstance(v, bool) and 60 <= v < 1440:  # YAML reads a bare 13:00 as 780 (base 60)
        return dt.time(v // 60, v % 60)
    m = _CLOCK_RE.fullmatch(str(v or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2) or 0) > 59:
        raise PlanError(f"{what} invalide : {v!r} (HH:MM)")
    return dt.time(int(m.group(1)), int(m.group(2) or 0))


def hours_text(h: float | None) -> str:
    if not h:
        return ""
    whole, frac = divmod(round(float(h) * 60), 60)
    if frac == 0:
        return f"{whole} h"
    if frac == 30 and whole:
        return f"{whole},5 h"
    return f"{whole} h {frac:02d}" if whole else f"{frac} min"


def _text_list(v: Any) -> list[str]:
    if v is None or v == "":
        return []
    if isinstance(v, str):
        return [line.strip() for line in v.splitlines() if line.strip()]
    return [str(x).strip() for x in v if str(x).strip()]


# ------------------------------------------------------------------ calendar
@dataclass
class DayOff:
    date: dt.date
    end: dt.date | None = None    # inclusive; a range such as a reading week
    label: str = ""

    def covers(self, d: dt.date) -> bool:
        return self.date <= d <= (self.end or self.date)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"date": self.date.isoformat()}
        if self.end and self.end != self.date:
            out["end"] = self.end.isoformat()
        if self.label:
            out["label"] = self.label
        return out


@dataclass
class Swap:
    date: dt.date
    follows: int                  # weekday whose schedule this day runs (0 = lundi)
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"date": self.date.isoformat(), "follows": WEEKDAYS[self.follows]}
        if self.label:
            out["label"] = self.label
        return out


@dataclass
class Calendar:
    code: str
    title: str
    start: dt.date
    end: dt.date
    days_off: list[DayOff] = field(default_factory=list)
    swaps: list[Swap] = field(default_factory=list)
    finals_start: dt.date | None = None
    finals_end: dt.date | None = None
    session: str = ""             # printed session code, e.g. A26 (derived from the start date when empty)

    @classmethod
    def from_dict(cls, code: str, d: dict[str, Any]) -> "Calendar":
        d = d or {}
        start = to_date(d.get("start"), "Début de session")
        end = to_date(d.get("end"), "Fin de session")
        if end < start:
            raise PlanError("La fin de session précède le début")
        if (end - start).days > 400:
            raise PlanError("Une session ne peut pas durer plus d'un an")
        offs = []
        for o in d.get("days_off") or []:
            o = o if isinstance(o, dict) else {"date": o}
            day = to_date(o.get("date"), "Congé")
            stop = to_date(o["end"], "Fin du congé") if o.get("end") else None
            if stop and stop < day:
                raise PlanError(f"Congé du {day} : la fin précède le début")
            offs.append(DayOff(day, stop, str(o.get("label") or "").strip()))
        swaps = []
        for s in d.get("swaps") or []:
            swaps.append(Swap(to_date(s.get("date"), "Changement d'horaire"), weekday_index(s.get("follows")),
                              str(s.get("label") or "").strip()))
        finals = d.get("final_exams") or {}
        fs = to_date(finals["start"], "Début des examens finaux") if finals.get("start") else None
        fe = to_date(finals["end"], "Fin des examens finaux") if finals.get("end") else fs
        if fs and (fs < start or (fe and fe < fs) or (fs - end).days > 60):
            raise PlanError("La période des examens finaux doit suivre le début de la session")
        return cls(code=code, title=str(d.get("title") or "").strip(), start=start, end=end,
                   days_off=sorted(offs, key=lambda o: o.date), swaps=sorted(swaps, key=lambda s: s.date),
                   finals_start=fs, finals_end=fe, session=str(d.get("session") or "").strip())

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.title:
            out["title"] = self.title
        if self.session:
            out["session"] = self.session
        out["start"] = self.start.isoformat()
        out["end"] = self.end.isoformat()
        out["days_off"] = [o.to_dict() for o in self.days_off]
        out["swaps"] = [s.to_dict() for s in self.swaps]
        if self.finals_start:
            out["final_exams"] = {"start": self.finals_start.isoformat(),
                                  "end": (self.finals_end or self.finals_start).isoformat()}
        return out

    def day_off(self, d: dt.date) -> DayOff | None:
        return next((o for o in self.days_off if o.covers(d)), None)

    def swap(self, d: dt.date) -> Swap | None:
        return next((s for s in self.swaps if s.date == d), None)


# ------------------------------------------------------------------ course plan
@dataclass
class Meeting:
    day: int                      # 0 = lundi
    kind: str = "theorie"         # theorie | labo
    hours: float = 0.0
    room: str = ""
    start: dt.time | None = None  # class start time, e.g. 13:00 (timed events in the .ics)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Meeting":
        kind = str(d.get("kind") or "theorie").strip().lower()
        kind = {"théorie": "theorie", "theo": "theorie", "théo": "theorie", "lab": "labo",
                "laboratoire": "labo"}.get(kind, kind)
        if kind not in KINDS:
            raise PlanError(f"Type de période inconnu : {kind!r} (theorie ou labo)")
        try:
            hours = float(str(d.get("hours") or 0).replace(",", "."))
        except ValueError as exc:
            raise PlanError(f"Durée invalide : {d.get('hours')!r}") from exc
        if not 0 <= hours <= 12:
            raise PlanError(f"Durée invalide : {hours} h")
        start = parse_clock(d["start"], "Heure de début") if d.get("start") not in (None, "") else None
        return cls(weekday_index(d.get("day")), kind, hours, str(d.get("room") or "").strip(), start)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"day": WEEKDAYS[self.day], "kind": self.kind}
        if self.start:
            out["start"] = f"{self.start:%H:%M}"
        if self.hours:
            out["hours"] = int(self.hours) if float(self.hours).is_integer() else self.hours
        if self.room:
            out["room"] = self.room
        return out


@dataclass
class Session:
    kind: str = "theorie"         # theorie | labo | final (placed in the final-exam period)
    topics: list[str] = field(default_factory=list)
    activity: str = ""            # "Laboratoire 1 : oscillations libres", "Examen 1", …
    due: list[str] = field(default_factory=list)   # what students hand in at this session
    exam: int | str | None = None  # links the session to the exam generator (1, 2, …, "final")
    note: str = ""
    lab: str = ""                 # a lab of the bank, "<course>/<name>"
    lab_number: int | None = None  # printed number; default from the activity text or the order of the labs
    remettre: str = ""            # « travail à remettre » variant of the lab, "aucun", or "" = the lab's default
    remettre_text: str = ""       # custom box text for this semester (replaces the variant's)
    remettre_date: dt.date | None = None  # due date; default = the next lab period after the lab
    slides: str = ""              # the class's presentation, in slides/<course>/ (.pptx, .ppt, .odp)
    slides_pdf: str = ""          # the same slides as a PDF (converted, or uploaded by hand): what students get
    extra: dict[str, Any] = field(default_factory=dict)  # other keys (quiz, …), kept as they are
    category: str = ""            # color code (CATEGORIES); "" = found from the séance's text (auto_category)
    simulations: list[str] = field(default_factory=list)  # simulations of the course shown at this séance (slugs)
    course_notes: list[dict[str, Any]] = field(default_factory=list)  # PDFs students get at its date (course_notes.py)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Session":
        d = d or {}
        kind = str(d.get("kind") or "theorie").strip().lower()
        kind = {"théorie": "theorie", "theo": "theorie", "théo": "theorie", "lab": "labo",
                "laboratoire": "labo", "examen final": "final"}.get(kind, kind)
        if kind not in {*KINDS, "final"}:
            raise PlanError(f"Type de séance inconnu : {kind!r}")
        exam = d.get("exam")
        if exam not in (None, ""):
            from .library import exam_id
            try:
                exam = exam_id(exam)
            except ValueError as exc:
                raise PlanError(str(exc)) from exc
        else:
            exam = None
        lab = str(d.get("lab") or "").strip()
        if lab and not LAB_ID_RE.match(lab):
            raise PlanError(f"Laboratoire invalide : {lab!r}")
        num = d.get("lab_number")
        try:
            lab_number = int(num) if num not in (None, "") else None
        except (TypeError, ValueError) as exc:
            raise PlanError(f"Numéro de laboratoire invalide : {num!r}") from exc
        due = to_date(d["remettre_date"], "Date de remise") if d.get("remettre_date") else None
        extra = {k: v for k, v in d.items() if k not in _SESSION_KEYS and isinstance(k, str)}
        return cls(kind, _text_list(d.get("topics")), str(d.get("activity") or "").strip(),
                   _text_list(d.get("due")), exam, str(d.get("note") or "").strip(), lab, lab_number,
                   str(d.get("remettre") or "").strip(), str(d.get("remettre_text") or "").rstrip(), due,
                   _file_name(d.get("slides")), _file_name(d.get("slides_pdf")), extra, check_category(d.get("category")),
                   simulations=_sim_slugs(d.get("simulations")), course_notes=_course_notes(d.get("notes_cours")))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind}
        if self.topics:
            out["topics"] = self.topics
        if self.activity:
            out["activity"] = self.activity
        if self.due:
            out["due"] = self.due
        if self.exam is not None:
            out["exam"] = self.exam
        if self.note:
            out["note"] = self.note
        if self.lab:
            out["lab"] = self.lab
            if self.lab_number is not None:
                out["lab_number"] = self.lab_number
            if self.remettre:
                out["remettre"] = self.remettre
            if self.remettre_text.strip():
                out["remettre_text"] = self.remettre_text
            if self.remettre_date:
                out["remettre_date"] = self.remettre_date.isoformat()
        if self.slides:
            out["slides"] = self.slides
        if self.slides_pdf:
            out["slides_pdf"] = self.slides_pdf
        if self.category:
            out["category"] = self.category
        if self.simulations:
            out["simulations"] = self.simulations
        if self.course_notes:
            out["notes_cours"] = self.course_notes
        out.update(self.extra)
        return out

    @property
    def auto_category(self) -> str:
        """The color category the séance's own text suggests: an exam, a quiz, a lab, a review…"""
        if self.kind == "final" or self.exam is not None or _EXAM_RE.search(self.activity):
            return "examen"
        if _QUIZ_RE.search(self.activity):
            return "quiz"
        if _EVAL_RE.search(self.activity):
            return "evaluation"
        if self.lab or LAB_NUM_RE.search(self.activity) or re.search(r"(?i)\blabo", self.activity):
            return "labo"
        if self.topics and all(_REVIEW_RE.match(t) for t in self.topics) and not self.activity:
            return "revision"
        return "labo" if self.kind == "labo" else "theorie"

    @property
    def color_category(self) -> str:
        return self.category or self.auto_category


_SESSION_KEYS = {"kind", "topics", "activity", "due", "exam", "note", "lab", "lab_number", "remettre", "remettre_text",
                 "remettre_date", "slides", "slides_pdf", "category", "simulations", "notes_cours"}


def _course_notes(v: Any) -> list[dict[str, Any]]:
    from .course_notes import clean_list
    try:
        return clean_list(v)
    except ValueError as exc:   # SlidesError included: a refused file name
        raise PlanError(str(exc)) from exc


def _sim_slugs(v: Any) -> list[str]:
    """The simulations of a séance: slugs of simulations/<course>/<slug>/ (checked)."""
    from .simulations import SimError, check_slug
    out = []
    for x in v if isinstance(v, list) else ([v] if v else []):
        try:
            slug = check_slug(str(x).strip())
        except SimError as exc:
            raise PlanError(str(exc)) from exc
        if slug not in out:
            out.append(slug)
    return out


def _file_name(v: Any) -> str:
    """A slides file name of the séance (checked: a bare name in slides/<course>/)."""
    name = str(v or "").strip()
    if not name:
        return ""
    from .slides import SlidesError, check_name
    try:
        return check_name(name)
    except SlidesError as exc:
        raise PlanError(str(exc)) from exc


@dataclass
class Group:
    """One group of a course: its weekly schedule, and the days that differ from the semester calendar for it.

    Every group of an échéancier follows the same list of sessions (topics, labs, exams, quizzes); only the dates
    change, because each group meets on other days."""
    code: str = ""                # "2", "00001", "A" … (printed: « Groupe 2 »)
    title: str = ""               # title of this group's échéancier (default: the plan's title, with the group)
    meetings: list[Meeting] = field(default_factory=list)
    days_off: list[DayOff] = field(default_factory=list)   # extra days without class for this group only
    swaps: list[Swap] = field(default_factory=list)        # extra day swaps for this group only
    teacher: str = ""             # who teaches this group (default: the plan's teacher)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Group":
        d = d or {}
        code = str(d.get("code") if d.get("code") is not None else d.get("group") or "").strip()
        if len(code) > 40 or "/" in code:
            raise PlanError(f"Groupe invalide : {code!r}")
        meetings = [Meeting.from_dict(m) for m in d.get("meetings") or []]
        if len({(m.day, m.kind) for m in meetings}) != len(meetings):
            raise PlanError("Deux périodes du même type le même jour : fusionnez-les en une seule"
                            + (f" (groupe {code})" if code else ""))
        cal = Calendar.from_dict("x", {"start": "2000-01-01", "end": "2000-01-01", "days_off": d.get("days_off") or [],
                                       "swaps": d.get("swaps") or []})
        return cls(code=code, title=str(d.get("title") or "").strip(),
                   meetings=sorted(meetings, key=lambda m: (m.day, m.kind)), days_off=cal.days_off, swaps=cal.swaps,
                   teacher=" ".join(str(d.get("teacher") or "").split())[:120])

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code}
        if self.title:
            out["title"] = self.title
        if self.teacher:
            out["teacher"] = self.teacher
        out["meetings"] = [m.to_dict() for m in self.meetings]
        if self.days_off:
            out["days_off"] = [o.to_dict() for o in self.days_off]
        if self.swaps:
            out["swaps"] = [s.to_dict() for s in self.swaps]
        return out

    @property
    def simple(self) -> bool:
        """Nothing but a code and a schedule: can be written in the one-group form of the file."""
        return not (self.title or self.teacher or self.days_off or self.swaps)


@dataclass
class CoursePlan:
    """An échéancier: the ordered sessions of a course for one semester, and the groups that follow them.

    The file holds either one group (top-level `group:` and `meetings:`, as before 2.0) or a list:

        groups:
        - code: '1'
          meetings: [{day: mardi, kind: theorie, hours: 2}, {day: jeudi, kind: labo, hours: 3}]
        - code: '2'
          meetings: [{day: lundi, kind: labo, hours: 3}, {day: vendredi, kind: theorie, hours: 2}]
          days_off: [{date: '2026-11-02', label: Sortie au musée}]
        sessions: [...]

    Code that dates sessions works on one group at a time: `plan.for_group("2")` is the plan as group 2 sees it
    (its `meetings`, `group` and title), sharing the same session objects."""
    course: str
    name: str
    calendar: str
    title: str = ""
    intro: str = ""               # a line under the title, e.g. which textbook the sections refer to
    teacher: str = ""             # names the course folder: <course>/<session>/<first name>/ (planner.course_folder)
    groups: list[Group] = field(default_factory=lambda: [Group()])
    sessions: list[Session] = field(default_factory=list)
    n_groups: int = 0             # in a view from for_group(): how many groups the whole plan has
    colors: dict[str, str] = field(default_factory=dict)   # category -> "#RRGGBB", only the changed ones
    placement: str = "type"       # "type": each kind fills the periods of its kind; "ordre": see PLACEMENTS

    @classmethod
    def from_dict(cls, course: str, name: str, d: dict[str, Any]) -> "CoursePlan":
        d = d or {}
        raw = d.get("groups")
        if raw:
            if not isinstance(raw, list):
                raise PlanError("« groups » doit être une liste de groupes")
            groups = [Group.from_dict(g if isinstance(g, dict) else {"code": g}) for g in raw]
        else:
            groups = [Group.from_dict({"code": d.get("group") or "", "meetings": d.get("meetings") or []})]
        if len(groups) > 1:
            codes = [g.code for g in groups]
            if any(not c for c in codes):
                raise PlanError("Chaque groupe doit avoir un numéro quand l'échéancier en compte plusieurs")
            dup = sorted({c for c in codes if codes.count(c) > 1})
            if dup:
                raise PlanError("Deux groupes portent le même numéro : " + ", ".join(dup))
        if len(groups) > 30:
            raise PlanError("Un échéancier ne peut pas compter plus de 30 groupes")
        raw_colors = d.get("colors") or {}
        if not isinstance(raw_colors, dict):
            raise PlanError("« colors » doit associer une catégorie à une couleur")
        colors: dict[str, str] = {}
        for k, v in raw_colors.items():
            key = check_category(k)
            if key and v not in (None, ""):
                c = check_color(v)
                if c != CATEGORIES[key][1]:
                    colors[key] = c
        return cls(course=check_code(course, "Cours"), name=check_code(name), calendar=check_code(d.get("calendar"), "Calendrier"),
                   title=str(d.get("title") or "").strip(), intro=str(d.get("intro") or "").strip(),
                   teacher=str(d.get("teacher") or "").strip(), groups=groups,
                   sessions=[Session.from_dict(s) for s in d.get("sessions") or []], colors=colors,
                   placement=check_placement(d.get("placement")))

    def to_dict(self, *, as_groups: bool = False) -> dict[str, Any]:
        """The file's content. One plain group keeps the one-group form (files stay readable by 1.x) unless
        `as_groups`, which the API uses so the screen always gets a `groups` list."""
        out: dict[str, Any] = {"calendar": self.calendar}
        for k in ("title", "intro", "teacher"):
            if getattr(self, k):
                out[k] = getattr(self, k)
        if not as_groups and len(self.groups) == 1 and self.groups[0].simple:
            g = self.groups[0]
            if g.code:
                out["group"] = g.code
            out["meetings"] = [m.to_dict() for m in g.meetings]
        else:
            out["groups"] = [g.to_dict() for g in self.groups]
        if self.colors:
            out["colors"] = dict(self.colors)
        if self.placement != "type":
            out["placement"] = self.placement
        out["sessions"] = [s.to_dict() for s in self.sessions]
        return out

    def color(self, category: str) -> str:
        return self.colors.get(category) or CATEGORIES[category][1]

    def categories(self) -> list[dict[str, str]]:
        """The color code: every category, its label and its color in this plan."""
        return [{"key": k, "label": label, "color": self.color(k), "default": c} for k, (label, c) in CATEGORIES.items()]

    # the group this plan (or view) is about: the first one
    @property
    def active(self) -> Group:
        return self.groups[0] if self.groups else Group()

    @property
    def group(self) -> str:
        return self.active.code

    @property
    def meetings(self) -> list[Meeting]:
        return self.active.meetings

    @property
    def group_teachers(self) -> list[str]:
        """The teachers of the groups, once each, in the order of the groups."""
        return list(dict.fromkeys(t for t in (g.teacher or self.teacher for g in self.groups) if t))

    @property
    def group_codes(self) -> list[str]:
        return [g.code for g in self.groups]

    def find_group(self, code: str | None) -> Group:
        code = str(code or "").strip()
        if not code:
            return self.active
        for g in self.groups:
            if g.code == code:
                return g
        raise PlanError(f"Groupe introuvable dans l'échéancier : {code}")

    def for_group(self, code: str | None = None) -> "CoursePlan":
        """The plan as one group sees it (default: the first group). Sessions are the same objects, so a change
        to a session through the view is a change to the plan; save the plan itself, never the view."""
        g = self.find_group(code)
        title = g.title or self.title
        if not g.title and self.title and len(self.groups) > 1 and g.code:
            # a shared title names the group it was first written for: name this one instead
            title = f"{GROUP_SUFFIX_RE.sub('', self.title)} · Groupe {g.code}"
        return replace(self, title=title, groups=[g], n_groups=len(self.groups))

    def views(self) -> list["CoursePlan"]:
        """One view per group."""
        return [self.for_group(g.code) for g in self.groups]


def group_calendar(cal: Calendar, plan: CoursePlan) -> Calendar:
    """The semester calendar with the active group's own days off and day swaps."""
    g = plan.active
    if not (g.days_off or g.swaps):
        return cal
    own = {s.date for s in g.swaps}
    return replace(cal, days_off=sorted(cal.days_off + g.days_off, key=lambda o: o.date),
                   swaps=sorted([s for s in cal.swaps if s.date not in own] + g.swaps, key=lambda s: s.date))


# ------------------------------------------------------------------ the dated plan
@dataclass
class Row:
    date: dt.date
    week: int
    status: str                   # class | off | cancelled | free | final
    kind: str = ""                # theorie | labo | final
    number: int = 0               # Théo 3, Labo 5
    hours: float = 0.0
    room: str = ""
    session: int | None = None    # index in plan.sessions
    swap_label: str = ""          # "Horaire du lundi"
    label: str = ""               # day-off label, or why the class is cancelled
    end: dt.date | None = None    # final-exam period
    start: dt.time | None = None  # the meeting's start time, when known
    room_kind: str = ""           # the period's own kind (its room): theorie | labo; `kind` is the séance's

    def category(self, plan: CoursePlan) -> str:
        """The row's color category: the séance's, « conge » for a day without class, "" for a free period."""
        if self.status in {"off", "cancelled"}:
            return "conge"
        if self.session is not None:
            return plan.sessions[self.session].color_category
        return ""

    def to_dict(self, plan: CoursePlan) -> dict[str, Any]:
        s = plan.sessions[self.session] if self.session is not None else None
        cat = self.category(plan)
        return {
            "category": cat, "color": plan.color(cat) if cat else None,
            "date": self.date.isoformat(), "end": self.end.isoformat() if self.end else None,
            "date_label": date_short_fr(self.date), "weekday": WEEKDAYS[self.date.weekday()], "week": self.week,
            "status": self.status, "kind": self.kind, "number": self.number,
            "slot_label": (f"{KIND_SHORT[self.kind]} {self.number}" if self.kind in KIND_SHORT and self.number else
                           "Examen final" if self.kind == "final" else ""),
            "hours": self.hours, "hours_label": hours_text(self.hours), "room": self.room, "session": self.session,
            "room_kind": self.room_kind or self.kind,
            "start": f"{self.start:%H:%M}" if self.start else None,
            "swap_label": self.swap_label, "label": self.label,
            "topics": s.topics if s else [], "activity": s.activity if s else "", "due": s.due if s else [],
            "exam": s.exam if s else None, "note": s.note if s else "",
            "slides": s.slides if s else "", "slides_pdf": s.slides_pdf if s else "",
            "simulations": s.simulations if s else [],
        }


@dataclass
class Schedule:
    rows: list[Row]
    warnings: list[str]
    counts: dict[str, dict[str, int]]   # kind -> {"slots": n, "sessions": m}


def week_number(cal: Calendar, d: dt.date) -> int:
    """Week 1 = the week (Monday to Sunday) holding the first day of the semester."""
    monday = cal.start - dt.timedelta(days=cal.start.weekday())
    return (d - monday).days // 7 + 1


def build_schedule(cal: Calendar, plan: CoursePlan) -> Schedule:
    """The dated plan of the plan's active group (the first one; use plan.for_group(code) for another)."""
    cal = group_calendar(cal, plan)
    by_day: dict[int, list[Meeting]] = {}
    for m in plan.meetings:
        by_day.setdefault(m.day, []).append(m)

    rows: list[Row] = []
    slots: dict[str, list[Row]] = {k: [] for k in KINDS}
    d = cal.start
    while d <= cal.end:
        own = by_day.get(d.weekday(), [])
        off = cal.day_off(d)
        sw = cal.swap(d)
        if off:
            if own or (sw and by_day.get(sw.follows)):
                rows.append(Row(d, week_number(cal, d), "off", label=off.label or "Congé"))
        elif sw and sw.follows != d.weekday():
            runs = by_day.get(sw.follows, [])
            follow_label = sw.label or f"Horaire du {WEEKDAYS[sw.follows]}"
            for m in runs:
                r = Row(d, week_number(cal, d), "class", m.kind, hours=m.hours, room=m.room, swap_label=follow_label,
                        start=m.start, room_kind=m.kind)
                rows.append(r)
                slots[m.kind].append(r)
            if own and not runs:
                rows.append(Row(d, week_number(cal, d), "cancelled", label=f"{follow_label} : pas de cours"))
        else:
            for m in own:
                r = Row(d, week_number(cal, d), "class", m.kind, hours=m.hours, room=m.room, start=m.start, room_kind=m.kind)
                rows.append(r)
                slots[m.kind].append(r)
        d += dt.timedelta(days=1)

    warnings: list[str] = []
    finals = [i for i, s in enumerate(plan.sessions) if s.kind == "final"]
    if plan.placement == "ordre":
        counts = _place_in_order(plan, sorted(slots["theorie"] + slots["labo"], key=lambda r: (r.date, r.start or dt.time(0),
                                                                                                r.kind != "theorie")), warnings)
    else:
        counts = _place_by_type(plan, slots, warnings)

    if finals:
        if not cal.finals_start:
            warnings.append("Le plan prévoit un examen final, mais le calendrier n'a pas de période d'examens finaux.")
        else:
            for i in finals:
                rows.append(Row(cal.finals_start, week_number(cal, cal.finals_start), "final", "final",
                                session=i, end=cal.finals_end))

    rank = {"off": 0, "cancelled": 0, "class": 1, "free": 1, "final": 2}
    rows.sort(key=lambda r: (r.date, rank[r.status], r.kind != "theorie"))
    if not plan.meetings:
        warnings.append("Ajoutez au moins une période à l'horaire de la semaine.")
    return Schedule(rows, warnings, counts)


def _place_by_type(plan: CoursePlan, slots: dict[str, list[Row]], warnings: list[str]) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    queues: dict[str, list[int]] = {k: [] for k in KINDS}
    for i, s in enumerate(plan.sessions):
        if s.kind != "final":
            queues[s.kind].append(i)
    for kind, label in KINDS.items():
        mine, q = slots[kind], queues[kind]
        counts[kind] = {"slots": len(mine), "sessions": len(q)}
        for n, r in enumerate(mine, start=1):
            r.number = n
            if n <= len(q):
                r.session = q[n - 1]
            else:
                r.status = "free"
        if q and not any(m.kind == kind for m in plan.meetings):
            warnings.append(f"{len(q)} séance(s) de type {label.lower()}, mais l'horaire n'a aucune période de ce type.")
        elif len(q) > len(mine):
            extra = len(q) - len(mine)
            warnings.append(f"{label} : {extra} séance(s) de trop. La session compte {len(mine)} période(s) "
                            f"de {label.lower()} et le plan en prévoit {len(q)}.")
        elif len(mine) > len(q) and q:
            warnings.append(f"{label} : {len(mine) - len(q)} période(s) libre(s) en fin de session.")
    return counts


def _place_in_order(plan: CoursePlan, periods: list[Row], warnings: list[str]) -> dict[str, dict[str, int]]:
    """Séances in their order, one per period. A labo séance waits for the next period in a lab room; the théorie
    séances that follow it take the periods in between, so no period is left empty."""
    pending = [i for i, s in enumerate(plan.sessions) if s.kind != "final"]
    n_labs = sum(plan.sessions[i].kind == "labo" for i in pending)
    numbers = {"theorie": 0, "labo": 0}
    late: list[tuple[int, Row]] = []
    for r in periods:
        if not pending:
            r.status = "free"
            r.number = 0
            continue
        pick = next((p for p in pending if plan.sessions[p].kind == "theorie" or r.room_kind == "labo"), None)
        if pick is None:   # only labs left and no lab room here
            r.status = "free"
            continue
        if pick != pending[0]:
            late.append((pending[0], r))
        pending.remove(pick)
        kind = plan.sessions[pick].kind
        numbers[kind] += 1
        r.kind, r.number, r.session = kind, numbers[kind], pick
    lab_rooms = sum(r.room_kind == "labo" for r in periods)
    counts = {"theorie": {"slots": len(periods), "sessions": sum(plan.sessions[i].kind != "final" for i in range(len(plan.sessions)))},
              "labo": {"slots": lab_rooms, "sessions": n_labs}}
    moved = sorted({i for i, _ in late})
    for i in moved:
        if i not in pending:
            first = next(r for j, r in late if j == i)
            warnings.append(f"Séance {i + 1} (labo) : le {date_short_fr(first.date)} n'est pas dans un local de labo, "
                            "le labo est donc placé à la période suivante en local de labo.")
    if pending:
        labs_left = sum(plan.sessions[i].kind == "labo" for i in pending)
        if n_labs and lab_rooms == 0:
            warnings.append(f"{n_labs} labo(s) prévu(s), mais aucune période de l'horaire n'est dans un local de labo.")
        warnings.append(f"{len(pending)} séance(s) de trop, dont {labs_left} labo(s). La session compte {len(periods)} période(s).")
    elif periods and (free := sum(r.status == "free" for r in periods)):
        warnings.append(f"{free} période(s) libre(s) en fin de session.")
    return counts


def lab_fit_warnings(plan: CoursePlan, sch: "Schedule", labs: dict[str, Any] | None) -> list[str]:
    """A lab longer than the period it lands in (« labo de 2 h dans une période de 1,5 h »). Only a check: the
    lab's duration never moves it."""
    out: list[str] = []
    for r in sch.rows:
        if r.session is None or r.status != "class" or not r.hours:
            continue
        s = plan.sessions[r.session]
        lab = (labs or {}).get(s.lab) if s.lab else None
        need = getattr(lab, "duration_h", None)
        if need and need > r.hours + 1e-9:
            title = getattr(lab, "title", "") or s.lab
            out.append(f"Le labo « {title} » dure {hours_text(need)} : il ne tient pas dans la période de "
                       f"{hours_text(r.hours)} du {date_short_fr(r.date)}.")
    return out


# ------------------------------------------------------------------ labs of the bank in the plan
@dataclass
class LabUse:
    """One lab of the bank as the plan uses it: its number, when it is done, and when its work is due."""
    lab: str
    number: int | None
    sessions: list[int]
    lab_date: dt.date | None
    due_date: dt.date | None
    remettre: str                 # variant choice ("" = the lab's default, "aucun" = no box)
    remettre_text: str
    due_row: int | None = None    # index in schedule.rows where the work shows as « à remettre »


def lab_uses(plan: CoursePlan, sch: Schedule) -> dict[str, LabUse]:
    """Labs linked from the plan's sessions, in order of first use. A lab spread over two sessions
    (« partie 1 », « partie 2 ») is one lab: it is due at the first lab period after its last session."""
    row_of: dict[int, int] = {i_s: i for i, r in enumerate(sch.rows) if (i_s := r.session) is not None}
    uses: dict[str, LabUse] = {}
    ordinal = 0
    for i, s in enumerate(plan.sessions):
        if not s.lab:
            continue
        u = uses.get(s.lab)
        if u is None:
            ordinal += 1
            m = LAB_NUM_RE.search(s.activity)
            number = s.lab_number if s.lab_number is not None else int(m.group(1)) if m else ordinal
            r = sch.rows[row_of[i]] if i in row_of else None
            u = uses[s.lab] = LabUse(s.lab, number, [], r.date if r else None, None, s.remettre, s.remettre_text)
        u.sessions.append(i)
        if s.lab_number is not None:
            u.number = s.lab_number
        if s.remettre:
            u.remettre = s.remettre
        if s.remettre_text.strip():
            u.remettre_text = s.remettre_text
        if s.remettre_date:
            u.due_date = s.remettre_date
    for u in uses.values():
        last = max((row_of[i] for i in u.sessions if i in row_of), default=None)
        if u.due_date is not None:
            u.due_row = next((j for j, r in enumerate(sch.rows) if r.date == u.due_date and r.status == "class"), None)
            continue
        if last is None:
            continue
        after = [j for j in range(last + 1, len(sch.rows))
                 if sch.rows[j].status in {"class", "free"} and sch.rows[j].date > sch.rows[last].date]
        if plan.placement == "ordre":   # labs are not weekly: due a week later, at the first class from then
            week = sch.rows[last].date + dt.timedelta(days=7)
            nxt = next((j for j in after if sch.rows[j].date >= week), after[-1] if after else None)
        else:
            nxt = next((j for j in after if sch.rows[j].kind == "labo"), after[0] if after else None)
        if nxt is not None:
            u.due_row, u.due_date = nxt, sch.rows[nxt].date
    return uses


def _lab_variant_name(lab: Any, choice: str) -> str | None:
    """What students hand in for this lab ("Fichier Excel"), or None for no box."""
    if lab is None:
        return None if choice in {"", "aucun"} else choice
    v = lab.variant(choice) if choice != "aucun" else None
    return v.name if v else None


def lab_due_items(plan: CoursePlan, sch: Schedule, labs: dict[str, Any] | None) -> tuple[dict[str, LabUse], dict[int, list[str]]]:
    """The lab uses, and the « à remettre » lines they add to rows (row index -> lines)."""
    uses = lab_uses(plan, sch)
    extra: dict[int, list[str]] = {}
    for u in uses.values():
        if u.due_row is None:
            continue
        lab = (labs or {}).get(u.lab)
        what = "travail" if u.remettre_text.strip() and u.remettre != "aucun" else _lab_variant_name(lab, u.remettre)
        if what:
            extra.setdefault(u.due_row, []).append(f"Labo {u.number} : {what[:1].lower() + what[1:]}" if u.number else what)
    return uses, extra


def lab_activity(s: Session, use: LabUse | None, labs: dict[str, Any] | None) -> str:
    """The activity text of a session, « Laboratoire 8 : Transferts de chaleur » by default for a linked lab."""
    if s.activity or not s.lab:
        return s.activity
    lab = (labs or {}).get(s.lab)
    title = lab.title if lab is not None else s.lab.split("/", 1)[-1].replace("_", " ")
    n = use.number if use else None
    return f"Laboratoire {n} : {title}" if n is not None else f"Laboratoire : {title}"


def schedule_payload(cal: Calendar, plan: CoursePlan, session_code: str,
                     labs: dict[str, Any] | None = None) -> dict[str, Any]:
    sch = build_schedule(cal, plan)
    uses, extra_due = lab_due_items(plan, sch, labs)
    rows = []
    for j, r in enumerate(sch.rows):
        d = r.to_dict(plan)
        s = plan.sessions[r.session] if r.session is not None else None
        u = uses.get(s.lab) if s and s.lab else None
        d["lab"] = s.lab if s and s.lab else None
        d["lab_number"] = u.number if u else None
        d["lab_missing"] = bool(s and s.lab and labs is not None and s.lab not in labs)
        if s:
            d["activity"] = lab_activity(s, u, labs)
        d["due_labs"] = extra_due.get(j, [])
        rows.append(d)
    warnings = list(sch.warnings) + lab_fit_warnings(plan, sch, labs)
    for u in uses.values():
        if labs is not None and u.lab not in labs:
            warnings.append(f"Laboratoire introuvable dans la banque : {u.lab}")
        elif u.due_date is None and _lab_variant_name((labs or {}).get(u.lab), u.remettre):
            warnings.append(f"Laboratoire {u.number} : aucune période après le labo pour la remise ; indiquez une date de remise.")
    return {"rows": rows, "warnings": warnings, "counts": sch.counts, "placement": plan.placement,
            "categories": plan.categories(),
            "session_categories": [{"category": s.color_category, "auto": s.auto_category} for s in plan.sessions],
            "session": cal.session or session_code, "calendar": cal.to_dict(),
            "labs": {k: {"number": u.number, "sessions": u.sessions,
                         "lab_date": u.lab_date.isoformat() if u.lab_date else None,
                         "due_date": u.due_date.isoformat() if u.due_date else None,
                         "remettre": u.remettre} for k, u in uses.items()}}


# ------------------------------------------------------------------ storage
class PlanStore:
    """Calendars and course plans inside a library folder."""

    def __init__(self, root: Path):
        self.calendars_dir = Path(root) / "calendars"
        self.plans_dir = Path(root) / "echeanciers"

    # calendars
    def calendar_codes(self) -> list[str]:
        if not self.calendars_dir.exists():
            return []
        return sorted(p.stem for p in self.calendars_dir.glob("*.yaml") if CODE_RE.match(p.stem))

    def calendar(self, code: str) -> Calendar:
        p = self.calendars_dir / f"{check_code(code, 'Calendrier')}.yaml"
        if not p.exists():
            raise FileNotFoundError(code)
        return Calendar.from_dict(code, yaml.safe_load(p.read_text(encoding="utf-8")) or {})

    def save_calendar(self, cal: Calendar) -> Path:
        p = self.calendars_dir / f"{check_code(cal.code, 'Calendrier')}.yaml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(cal.to_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
        return p

    def delete_calendar(self, code: str) -> bool:
        p = self.calendars_dir / f"{check_code(code, 'Calendrier')}.yaml"
        if p.exists():
            p.unlink()
            return True
        return False

    # plans
    def plan_ids(self) -> list[tuple[str, str]]:
        if not self.plans_dir.exists():
            return []
        out = []
        for p in sorted(self.plans_dir.glob("*/*.yaml")):
            if CODE_RE.match(p.parent.name) and CODE_RE.match(p.stem):
                out.append((p.parent.name, p.stem))
        return out

    def plan_path(self, course: str, name: str) -> Path:
        return self.plans_dir / check_code(course, "Cours") / f"{check_code(name)}.yaml"

    def plan(self, course: str, name: str) -> CoursePlan:
        p = self.plan_path(course, name)
        if not p.exists():
            raise FileNotFoundError(f"{course}/{name}")
        return CoursePlan.from_dict(course, name, yaml.safe_load(p.read_text(encoding="utf-8")) or {})

    def save_plan(self, plan: CoursePlan) -> Path:
        p = self.plan_path(plan.course, plan.name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(plan.to_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
        return p

    def delete_plan(self, course: str, name: str) -> bool:
        p = self.plan_path(course, name)
        if p.exists():
            p.unlink()
            return True
        return False


# ------------------------------------------------------------------ course folder
COURSE_SUBFOLDERS = ("Examens", "Echeancier", "Laboratoires", "Quiz", "Moodle")


def folder_name(s: str) -> str:
    """A name usable as a folder on Windows, macOS and Linux."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(s or "")).strip(" ._")
    return s[:80]


FOLDER_LAYOUTS = ("course/session/firstname", "teacher/session/course")
DEFAULT_FOLDER_LAYOUT = FOLDER_LAYOUTS[0]


def first_name(teacher: str) -> str:
    """« Jo Meloche » -> « Jo », « Marie-Ève Tremblay » -> « Marie-Ève »."""
    parts = str(teacher or "").split()
    return parts[0] if parts else ""


def course_folder(exports_dir: Path, teacher: str, session: str, course_code: str, *, create: bool = False,
                  layout: str = DEFAULT_FOLDER_LAYOUT) -> Path:
    """Where everything made for one course in one semester goes, with Examens/, Echeancier/, Laboratoires/,
    Quiz/ and Moodle/. Every group of the course shares it.
    - "course/session/firstname" (default): <course>/<session>/<first name>/, e.g. exports/203-NYC-05/A26/Jo/
    - "teacher/session/course" (before 2.2): <teacher>/<session>/<course>/, e.g. exports/Jo Meloche/A26/203-NYC-05/
    Without a teacher name, that level is left out."""
    if layout == "teacher/session/course":
        names = (teacher, session, course_code)
    else:
        names = (course_code, session, first_name(teacher))
    parts = [p for p in (folder_name(n) for n in names) if p]
    d = Path(exports_dir).joinpath(*parts)
    if create:
        for sub in COURSE_SUBFOLDERS:
            (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def merge_folder(src: Path, dest: Path) -> list[str]:
    """Move everything in src into dest (made if needed), folder by folder; a file already in dest is left
    where it is (returned, relative to src). Empty folders left in src are removed."""
    skipped: list[str] = []
    dest.mkdir(parents=True, exist_ok=True)
    for item in sorted(src.iterdir()):
        target = dest / item.name
        if not target.exists():
            shutil.move(str(item), str(target))
        elif item.is_dir() and target.is_dir():
            skipped += [f"{item.name}/{s}" for s in merge_folder(item, target)]
        else:
            skipped.append(item.name)
    if not any(src.iterdir()):
        src.rmdir()
    return skipped


# ------------------------------------------------------------------ PDF
_TEX_ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
            "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def tex_escape(s: str) -> str:
    return "".join(_TEX_ESC.get(c, c) for c in str(s))


def _cell_lines(lines: list[str]) -> str:
    return r"\newline ".join(tex_escape(x) for x in lines if x)


SlideLink = Callable[[Session], "tuple[str, str] | None"]
SimLinks = Callable[[Session], "list[tuple[str, str]]"]   # (url, label) of each simulation of a séance


def _tex_url(url: str) -> str:
    """A URL (percent-encoded) inside \\href{…}: % and # are escaped for TeX."""
    return "".join("\\" + c if c in "%#" else c for c in url)


def _slides_cell(s: Session | None, slide_link: SlideLink | None) -> str:
    link = slide_link(s) if (s and slide_link) else None
    if not link:
        return ""
    url, label = link
    return (r"\newline " if s.topics else "") + r"\href{" + _tex_url(url) + "}{" + r"\textcolor{blue!60!black}{" + tex_escape(label) + "}}"


_ROW_TINT = 12    # % of the category's color behind a row of the PDF
_CELL_TINT = 35   # … behind its « Séance » cell, and in the legend


def plan_tex(cal: Calendar, plan: CoursePlan, session_code: str, *, course_title: str = "", school: str = "",
             labs: dict[str, Any] | None = None, slide_link: SlideLink | None = None) -> str:
    """The day-to-day plan as a landscape LaTeX table, in the layout of a cégep « échéancier ». `slide_link(s)`
    gives (url, label) of the slides of a séance, linked under its notions (None: no link).
    The warnings of the schedule stay in the app: this document is handed to students."""
    sch = build_schedule(cal, plan)
    uses, extra_due = lab_due_items(plan, sch, labs)
    session = cal.session or session_code
    left = tex_escape(" · ".join(x for x in (plan.course, course_title) if x))
    title = tex_escape(plan.title or f"Échéancier — {cal.title or session}" + (f" · Groupe {plan.group}" if plan.group else ""))
    meet = " • ".join(f"{WEEKDAYS[m.day].capitalize()} : {KINDS[m.kind].lower()}"
                      + (f" ({hours_text(m.hours)})" if m.hours else "") + (f", {m.room}" if m.room else "")
                      for m in plan.meetings)
    if plan.active.teacher:
        meet = f"Enseignant : {plan.active.teacher}" + (f" • {meet}" if meet else "")
    body = []
    last_week = None
    used: list[str] = []
    for j, r in enumerate(sch.rows):
        s = plan.sessions[r.session] if r.session is not None else None
        due = (s.due if s else []) + extra_due.get(j, [])
        act_text = lab_activity(s, uses.get(s.lab), labs) if s else ""
        if last_week is not None and r.week != last_week:
            body.append(r"\hline")
        last_week = r.week
        cat = r.category(plan)
        if cat and cat not in used:
            used.append(cat)
        tint = rf"\rowcolor{{cat{cat}!{_ROW_TINT}}}" if cat else ""
        mark = rf"\cellcolor{{cat{cat}!{_CELL_TINT}}}" if cat else ""
        if r.status == "final":
            when = f"Semaine {r.week}" + (f"\\newline {tex_escape(date_short_fr(r.date))} au {tex_escape(date_short_fr(r.end))}"
                                          if r.end and r.end != r.date else "")
            body.append(f"{tint}{when} & {mark}\\textbf{{Examen final}} & {_cell_lines(s.topics if s else [])} & "
                        f"{tex_escape(s.activity if s and s.activity else 'Examen final')} & {tex_escape(s.note if s else '')} \\\\")
            continue
        date = tex_escape(date_short_fr(r.date))
        if r.status in {"off", "cancelled"}:
            body.append(f"{tint}{date} & {mark}\\textit{{Congé}} & \\multicolumn{{3}}{{>{{\\raggedright\\arraybackslash}}p{{\\dimexpr 18.8cm+3\\tabcolsep\\relax}}}}{{\\textit{{{tex_escape(r.label)}}}}} \\\\")
            continue
        slot = f"{KIND_SHORT[r.kind]} {r.number}"
        if r.status == "free":
            free_due = _cell_lines(["À remettre : " + ", ".join(due)]) if due else ""
            body.append(f"{tint}{date} & {mark}{slot} & \\textit{{Période libre}} & {free_due} & {tex_escape(r.room)} \\\\")
            continue
        activity = [act_text] if act_text else []
        if due:
            activity.append("À remettre : " + ", ".join(due))
        remark = [r.room] if r.room else []
        if r.swap_label:
            remark.append(r.swap_label)
        if s and s.note:
            remark.append(s.note)
        act = _cell_lines(activity)
        if s and s.exam is not None and act_text:
            act = r"\textbf{" + tex_escape(act_text) + "}" + (r"\newline " + _cell_lines(activity[1:]) if activity[1:] else "")
        body.append(f"{tint}{date} & {mark}{slot} & {_cell_lines(s.topics if s else [])}{_slides_cell(s, slide_link)} & {act} & "
                    f"{_cell_lines(remark)} \\\\")
    order = list(CATEGORIES)
    used.sort(key=order.index)
    colors = "\n".join(rf"\definecolor{{cat{k}}}{{HTML}}{{{plan.color(k)[1:]}}}" for k in CATEGORIES)
    legend = r"\quad ".join(rf"\fcolorbox{{cat{k}}}{{cat{k}!{_CELL_TINT}}}{{\rule{{0pt}}{{5pt}}\rule{{5pt}}{{0pt}}}}\,{tex_escape(CATEGORIES[k][0])}"
                            for k in used)
    legend = ("{\\centering\\small " + legend + "\\par}\\smallskip") if legend else ""
    return rf"""\documentclass[10pt]{{article}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{lmodern}}
\usepackage[french]{{babel}}
\usepackage[landscape,margin=1.6cm,top=1.8cm]{{geometry}}
\usepackage{{longtable,array}}
\usepackage[table]{{xcolor}}
\usepackage[hidelinks]{{hyperref}}
{colors}
\makeatletter
\def\ps@plan{{\def\@oddhead{{\small {left}\hfill {tex_escape(session)}}}\let\@evenhead\@oddhead
  \def\@oddfoot{{\hfil\small\thepage\hfil}}\let\@evenfoot\@oddfoot}}
\makeatother
\pagestyle{{plan}}
\setlength{{\parindent}}{{0pt}}
\renewcommand{{\arraystretch}}{{1.35}}
\begin{{document}}
\begin{{center}}
{{\Large\bfseries {title}}}\\[2pt]
{"{" + r"\small " + tex_escape(plan.intro) + "}" + r"\\[2pt]" if plan.intro else ""}
{{\small {tex_escape(meet)}}}
\end{{center}}
{legend}

\begin{{longtable}}{{@{{}}>{{\raggedright}}p{{2.6cm}}>{{\raggedright}}p{{1.8cm}}>{{\raggedright}}p{{9.6cm}}>{{\raggedright}}p{{5.6cm}}>{{\raggedright\arraybackslash}}p{{\dimexpr 3.6cm-\tabcolsep\relax}}}}
\hline
\textbf{{Date}} & \textbf{{Séance}} & \textbf{{Notions abordées}} & \textbf{{Laboratoire / évaluation}} & \textbf{{Local / remarque}} \\
\hline
\endhead
{chr(10).join(body)}
\hline
\end{{longtable}}
\end{{document}}
"""
