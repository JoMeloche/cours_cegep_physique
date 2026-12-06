"""A whole course for Moodle: the Échéancier becomes a Moodle course backup (.mbz) to restore.

    section 0               course title, teacher, the Échéancier PDF
    one section per week    « Semaine 3 (31 août – 4 sept.) »: the classes of the week (date, notions, activity),
                            an « À faire » box (quizzes to complete, work to hand in, exams) and the slides of
                            each class, as PDFs
    Préparations aux cours  the quizzes, with their opening and closing dates from the Échéancier
    Laboratoires            each lab's PDF (numbered, with its due date) and its « travail à remettre » assignment
    Remises                 assignments for the other hand-ins of the Échéancier (« À remettre » of a session)
    Examens                 the exams with their date and the notions they cover (also in the course calendar)

`layout="weeks"` puts the quizzes, labs and assignments in the week they happen instead of the thematic sections.
This module only arranges what the caller gives it (labs as PDFs, quizzes as rendered questions); api.py gathers them.
"""
from __future__ import annotations

import datetime as dt
import html as H
import re
from dataclasses import dataclass, field
from typing import Any

from . import planner as PL
from .mbz import CourseBackup
from .moodle import Rendered

MONTHS_LONG = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
               "novembre", "décembre"]


@dataclass
class LabItem:
    """One lab of the Échéancier, ready for Moodle."""
    number: int | None
    title: str
    lab_date: dt.date | None
    due_date: dt.date | None
    pdf: bytes | None = None
    filename: str = ""
    hand_in: str = ""             # what students hand in (« Fichier Excel »); empty: no assignment
    hand_in_html: str = ""        # the box text, as HTML, for the assignment description
    due_time: dt.time | None = None   # read from the box text (« avant le … à 8 h 10 »)
    grid_html: str = ""           # the grading grid, added to the assignment description
    grid_total: float | None = None   # the assignment is marked out of the grid's total

    @property
    def heading(self) -> str:
        return f"Laboratoire {self.number} : {self.title}" if self.number is not None else f"Laboratoire : {self.title}"


@dataclass
class SlideItem:
    """The slides of one class, as a PDF (students never get the presentation itself)."""
    date: dt.date
    title: str                    # « Théo 3 : Les ondes stationnaires »
    filename: str
    pdf: bytes


@dataclass
class SimItem:
    """A simulation of one class: its self-contained HTML page, or its video (MP4), embedded in the week."""
    date: dt.date
    title: str
    filename: str
    data: bytes
    intro: str = ""


@dataclass
class QuizItem:
    name: str
    title: str
    intro_html: str
    questions: list[tuple[Rendered, float]]
    opens: dt.datetime | None
    closes: dt.datetime | None
    date: dt.date | None          # the class it prepares
    skipped: list[str] = field(default_factory=list)


@dataclass
class Options:
    layout: str = "themes"        # themes (Jo's course) | weeks
    newest_first: bool = True     # the current week near the top, as in Jo's course
    reveal_weeks: bool = False    # each week opens on its Monday (date restriction)
    due_time: dt.time = dt.time(23, 59)
    hand_in_assignments: bool = True   # an assignment for each « À remettre » of a session
    lab_grade: float = 100
    quiz_grade: float | None = None    # None: the quiz's total points
    timezone: str = "America/Toronto"
    calendar_file: bool = True    # the échéancier as an .ics (student version) in section 0

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> "Options":
        d = d or {}
        o = cls()
        if d.get("layout") in {"themes", "weeks"}:
            o.layout = d["layout"]
        for k in ("newest_first", "reveal_weeks", "hand_in_assignments", "calendar_file"):
            if k in d:
                setattr(o, k, bool(d[k]))
        if d.get("due_time"):
            o.due_time = parse_time(str(d["due_time"]))
        for k in ("lab_grade", "quiz_grade"):
            if d.get(k) not in (None, ""):
                try:
                    v = float(str(d[k]).replace(",", "."))
                except ValueError as exc:
                    raise PL.PlanError(f"Note invalide : {d[k]!r}") from exc
                if not 0 < v <= 1000:
                    raise PL.PlanError(f"Note invalide : {v}")
                setattr(o, k, v)
        if d.get("timezone"):
            o.timezone = str(d["timezone"])
        return o


def parse_time(s: str) -> dt.time:
    m = re.fullmatch(r"\s*(\d{1,2})\s*(?:[:h]\s*(\d{2})?)?\s*", s)
    if not m or int(m.group(1)) > 23 or int(m.group(2) or 0) > 59:
        raise PL.PlanError(f"Heure invalide : {s!r} (HH:MM)")
    return dt.time(int(m.group(1)), int(m.group(2) or 0))


_TIME_IN_TEXT = re.compile(r"\bà\s*(\d{1,2})\s*(?:\\[,;:!]|~|\s)*h\s*(?:\\[,;:!]|~|\s)*(\d{2})?")


def time_in_text(tex: str) -> dt.time | None:
    """« avant le <<date_remise>> à 8\\,h\\,10 » -> 8:10."""
    m = _TIME_IN_TEXT.search(tex)
    if not m or int(m.group(1)) > 23:
        return None
    return dt.time(int(m.group(1)), int(m.group(2) or 0))


# ------------------------------------------------------------------ French dates
def day_long(d: dt.date) -> str:
    """'lundi 17 août'"""
    return f"{PL.WEEKDAYS[d.weekday()]} {'1er' if d.day == 1 else d.day} {MONTHS_LONG[d.month - 1]}"


def week_label(monday: dt.date) -> str:
    """'17 août – 21 août'"""
    friday = monday + dt.timedelta(days=4)
    return f"{monday.day} {MONTHS_LONG[monday.month - 1]} – {friday.day} {MONTHS_LONG[friday.month - 1]}"


def time_fr(t: dt.time) -> str:
    return f"{t.hour} h {t.minute:02d}" if t.minute else f"{t.hour} h"


def _e(s: str) -> str:
    return H.escape(str(s), quote=False)


# ------------------------------------------------------------------ the course
@dataclass
class Report:
    sections: int = 0
    quizzes: int = 0
    questions: int = 0
    labs: int = 0
    lab_pdfs: int = 0
    slides: int = 0
    simulations: int = 0
    assignments: int = 0
    exams: int = 0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class _Week:
    number: int
    monday: dt.date
    rows: list[PL.Row] = field(default_factory=list)
    todo: list[tuple[dt.datetime, str]] = field(default_factory=list)   # (sort key, html)


def build_course(cal: PL.Calendar, plan: PL.CoursePlan, *, session: str, course_title: str = "", code: str = "",
                 teacher: str = "", school: str = "", labs: list[LabItem] | None = None,
                 quizzes: list[QuizItem] | None = None, plan_pdf: bytes | None = None,
                 options: Options | None = None, ics: tuple[str, bytes] | None = None,
                 slides: list[SlideItem] | None = None, sims: list[SimItem] | None = None) -> tuple[CourseBackup, Report]:
    o = options or Options()
    rep = Report()
    labs, quizzes = labs or [], quizzes or []
    sch = PL.build_schedule(cal, plan)
    code = code or plan.course
    title = course_title or code
    group = f" Groupe {plan.group}" if plan.group else ""
    fullname = f"{title} ({code} - {cal.title or session}){group}"
    shortname = f"{code} {session}" + (f" gr. {plan.group}" if plan.group else "")
    head = f'<h3 style="text-align: center;">{_e(f"{title} ({code} - {cal.title or session})")}</h3>'
    sub = " · ".join(x for x in (f"Groupe {plan.group}" if plan.group else "", f"Enseignant : {teacher}" if teacher else "",
                                 school) if x)
    summary = head + (f'<p style="text-align: center;">{_e(sub)}</p>' if sub else "")
    if plan.intro:
        summary += f"<p>{_e(plan.intro)}</p>"
    end = max([cal.end] + [r.end or r.date for r in sch.rows])
    b = CourseBackup(fullname, shortname, cal.start, end + dt.timedelta(days=1), summary=summary,
                     idnumber="", timezone=o.timezone,
                     bank_name=f"Banque de questions du cours {title} ({cal.title or session})")
    b.general.summary = summary
    if plan_pdf:
        b.resource(b.general, "Échéancier", f"Echeancier_{_file_part(code)}_{session}.pdf", plan_pdf,
                   intro="<p>Le calendrier du cours, séance par séance.</p>")
    if ics:
        b.resource(b.general, "Calendrier du cours (.ics)", ics[0], ics[1],
                   intro="<p>Toutes les séances, les examens et les remises du cours, à ajouter à votre agenda : "
                         "téléchargez le fichier puis importez-le dans Google Agenda (Paramètres &gt; Importer et "
                         "exporter), Apple Calendrier (Fichier &gt; Importer) ou Outlook (Ajouter un calendrier &gt; "
                         "Charger à partir d'un fichier).</p>")

    def at(d: dt.date, t: dt.time) -> int:
        return b.ts(dt.datetime.combine(d, t))

    # weeks
    weeks: dict[int, _Week] = {}

    def week_of(d: dt.date) -> _Week:
        n = PL.week_number(cal, d)
        if n not in weeks:
            monday = d - dt.timedelta(days=d.weekday())
            weeks[n] = _Week(max(n, 1), monday)
        return weeks[n]

    for n in range(1, PL.week_number(cal, cal.end) + 1):
        week_of(cal.start + dt.timedelta(days=7 * (n - 1)))
    for r in sch.rows:
        week_of(r.date).rows.append(r)

    def todo(d: dt.date | dt.datetime, text: str) -> None:
        key = d if isinstance(d, dt.datetime) else dt.datetime.combine(d, dt.time(0, 0))
        week_of(key.date()).todo.append((key, text))

    # exams
    exams: list[tuple[PL.Row, PL.Session, list[str]]] = []
    covered: list[str] = []
    for r in sch.rows:
        if r.session is None or r.status not in {"class", "final"}:
            continue
        s = plan.sessions[r.session]
        if s.exam is not None:
            exams.append((r, s, covered))
            covered = []
        else:
            covered += [t for t in s.topics if not re.match(r"(?i)révision|présentation et plan", t)]
    for r, s, topics in exams:
        name = s.activity or ("Examen final" if s.exam == "final" else f"Examen {s.exam}")
        when = (f"du {day_long(r.date)} au {day_long(r.end)}" if r.end and r.end != r.date else day_long(r.date))
        desc = f"<p>{_e(name)} : {_e(when)}.</p>" + (
            "<p>Matière :</p><ul>" + "".join(f"<li>{_e(t)}</li>" for t in topics) + "</ul>" if topics else "")
        dur = ((r.end - r.date).days + 1) * 86400 if r.end and r.end != r.date else 0
        b.course_event(name, desc, at(r.date, dt.time(0, 0)), dur)
        todo(r.date, f"<strong>{_e(name)}</strong> : {_e(when)}.")
        rep.exams += 1

    # hand-ins written in the Échéancier (« À remettre »)
    hand_ins: list[tuple[dt.date, str, PL.Session]] = []
    for r in sch.rows:
        if r.session is None or r.status != "class":
            continue
        s = plan.sessions[r.session]
        for what in s.due:
            hand_ins.append((r.date, what, s))
            todo(dt.datetime.combine(r.date, o.due_time), f"Remettre : {_e(what)} "
                 f"<strong>[Date limite : {_e(day_long(r.date))}, {_e(time_fr(o.due_time))}.]</strong>")

    # quizzes
    quiz_places: list[tuple[dt.date | None, QuizItem]] = []
    for q in quizzes:
        rep.warnings += [f"Quiz {q.name} : {x}" for x in q.skipped]
        if not any(r.kind != "essay" for r, _ in q.questions):
            rep.warnings.append(f"Quiz {q.name} : aucune question de la banque, quiz laissé de côté")
            continue
        quiz_places.append((q.date, q))
    titles = [q.title for _, q in quiz_places]
    for d, q in quiz_places:   # « Préparation au cours de vendredi » every week: add the date
        if d and titles.count(q.title) > 1:
            q.title = f"{q.title} {d.day} {MONTHS_LONG[d.month - 1]}" if q.title.split()[-1] in PL.WEEKDAYS \
                else f"{q.title} ({d.day} {MONTHS_LONG[d.month - 1]})"
        if q.closes:
            what = f"le cours du {day_long(q.date)}" if q.date else "le prochain cours"
            todo(q.closes, f"Faire la lecture et le quiz de préparation pour {_e(what)} "
                 f"<strong>[Date limite : {_e(day_long(q.closes.date()))}, {_e(time_fr(q.closes.time()))}.]</strong>")

    # labs
    for lab in labs:
        rep.labs += 1
        if lab.pdf is None:
            rep.warnings.append(f"{lab.heading} : PDF non produit (LaTeX)")
        if lab.hand_in and lab.due_date:
            t = lab.due_time or o.due_time
            todo(dt.datetime.combine(lab.due_date, t), f"Remettre le travail du laboratoire {lab.number or ''} "
                 f"({_e(lab.hand_in)}) <strong>[Date limite : {_e(day_long(lab.due_date))}, {_e(time_fr(t))}.]</strong>")
        elif lab.hand_in:
            rep.warnings.append(f"{lab.heading} : pas de date de remise, devoir créé sans date limite")

    # ---------------- sections
    ordered = sorted(weeks.values(), key=lambda w: w.number, reverse=o.newest_first)
    week_sections = {}
    for w in ordered:
        sec = b.section(f"Semaine {w.number} ({week_label(w.monday)})", _week_summary(plan, w.rows),
                        available_from=w.monday if o.reveal_weeks else None)
        week_sections[w.number] = sec
        if w.todo:
            items = "".join(f"<li>{t}</li>" for _, t in sorted(w.todo, key=lambda x: x[0]))
            b.label(sec, f"À faire — semaine {w.number}", f"<h4>À faire</h4><ul>{items}</ul>")

    used_names: set[str] = set()
    for sl in sorted(slides or [], key=lambda x: x.date):
        sec = week_sections.get(PL.week_number(cal, sl.date)) or week_sections[max(week_sections)]
        name, n = sl.filename, 2
        while name in used_names:   # two classes with slides of the same name: keep both files apart
            stem, _, ext = sl.filename.rpartition(".")
            name, n = f"{stem}_{n}.{ext}", n + 1
        used_names.add(name)
        b.resource(sec, f"Diapositives — {sl.title}", name, sl.pdf,
                   intro=f"<p>Les diapositives du cours du {_e(day_long(sl.date))}.</p>")
        rep.slides += 1

    for si in sorted(sims or [], key=lambda x: x.date):
        sec = week_sections.get(PL.week_number(cal, si.date)) or week_sections[max(week_sections)]
        name, n = si.filename, 2
        while name in used_names:
            stem, _, ext = si.filename.rpartition(".")
            name, n = f"{stem}_{n}.{ext}", n + 1
        used_names.add(name)
        b.resource(sec, f"Simulation — {si.title}", name, si.data, embed=True,
                   intro=si.intro or f"<p>Simulation du cours du {_e(day_long(si.date))}.</p>")
        rep.simulations += 1

    def sec_for(d: dt.date | None, theme):
        if o.layout == "weeks" and d is not None:
            n = PL.week_number(cal, d)
            return week_sections.get(n) or week_sections[max(week_sections)]
        return theme()

    themes: dict[str, Any] = {}

    def theme(name: str):
        def get():
            if name not in themes:
                themes[name] = b.section(name)
            return themes[name]
        return get

    # thematic sections in Jo's order: quizzes, labs, hand-ins, exams
    for d, q in sorted(quiz_places, key=lambda x: (x[1].closes or dt.datetime.max)):
        sec = sec_for(d, theme("Préparations aux cours"))
        b.quiz(sec, q.title, q.intro_html, q.questions, opens=b.ts(q.opens) if q.opens else 0,
               closes=b.ts(q.closes) if q.closes else 0, grade=o.quiz_grade,
               category=b.question_category(f"{q.title} [{q.name}]"))
        rep.quizzes += 1
        rep.questions += len(q.questions)

    for lab in sorted(labs, key=lambda x: (x.lab_date or dt.date.max, x.number or 0)):
        sec = sec_for(lab.lab_date, theme("Laboratoires"))
        if lab.pdf:
            when = f"<p>Laboratoire du {_e(day_long(lab.lab_date))}.</p>" if lab.lab_date else ""
            b.resource(sec, f"Protocole du {lab.heading[0].lower()}{lab.heading[1:]}", lab.filename or "laboratoire.pdf",
                       lab.pdf, intro=when)
            rep.lab_pdfs += 1
        if lab.hand_in:
            t = lab.due_time or o.due_time
            due = at(lab.due_date, t) if lab.due_date else 0
            intro = lab.hand_in_html or f"<p>{_e(lab.hand_in)}</p>"
            if lab.due_date:
                intro += f"<p><strong>Date limite : {_e(day_long(lab.due_date))}, {_e(time_fr(t))}.</strong></p>"
            intro += lab.grid_html
            n = f" {lab.number}" if lab.number is not None else ""
            b.assign(sec, f"Travail à remettre — laboratoire{n} : {lab.title}", intro,
                     opens=at(lab.lab_date, dt.time(0, 0)) if lab.lab_date else 0, due=due,
                     grade=lab.grid_total if lab.grid_total else o.lab_grade)
            rep.assignments += 1

    if o.hand_in_assignments:
        for d, what, s in hand_ins:
            sec = sec_for(d, theme("Remises"))
            prev = max((r.date for r in sch.rows if r.status == "class" and r.date < d), default=None)
            b.assign(sec, f"À remettre : {what}",
                     f"<p>{_e(what)}</p><p><strong>Date limite : {_e(day_long(d))}, {_e(time_fr(o.due_time))}.</strong></p>",
                     opens=at(prev, dt.time(0, 0)) if prev else 0, due=at(d, o.due_time), grade=100)
            rep.assignments += 1

    if exams:
        sec = theme("Examens")()
        items = []
        for r, s, topics in exams:
            name = s.activity or ("Examen final" if s.exam == "final" else f"Examen {s.exam}")
            when = (f"du {day_long(r.date)} au {day_long(r.end)}" if r.end and r.end != r.date else day_long(r.date))
            matter = ("<ul>" + "".join(f"<li>{_e(t)}</li>" for t in topics) + "</ul>") if topics else ""
            items.append(f"<h4>{_e(name)} — {_e(when)}</h4>" + (f"<p>Matière :</p>{matter}" if matter else ""))
        b.label(sec, "Examens", "".join(items))

    rep.sections = len(b.sections)
    rep.warnings += sch.warnings
    return b, rep


def _week_summary(plan: PL.CoursePlan, rows: list[PL.Row]) -> str:
    """The classes of a week, as in the Échéancier."""
    out = []
    for r in rows:
        if r.status in {"off", "cancelled"}:
            out.append(f"<p><em>{_e(day_long(r.date).capitalize())} : {_e(r.label or 'congé')}</em></p>")
            continue
        s = plan.sessions[r.session] if r.session is not None else None
        if r.status == "final":
            when = (f"Du {day_long(r.date)} au {day_long(r.end)}" if r.end and r.end != r.date else
                    day_long(r.date).capitalize())
            out.append(f"<p><strong>{_e(when)} · {_e(s.activity if s and s.activity else 'Examen final')}</strong></p>")
            continue
        slot = f"{PL.KIND_SHORT.get(r.kind, '')} {r.number}".strip()
        bits = [x for x in (PL.hours_text(r.hours), r.room, r.swap_label) if x]
        line = f"<strong>{_e(day_long(r.date).capitalize())}</strong> · {_e(slot)}" + (f" ({_e(', '.join(bits))})" if bits else "")
        if r.status == "free":
            out.append(f"<p>{line} : <em>période libre</em></p>")
            continue
        body = ""
        if s and s.topics:
            body += "<ul>" + "".join(f"<li>{_e(t)}</li>" for t in s.topics) + "</ul>"
        act = s.activity if s else ""
        if act:
            line += f" — <strong>{_e(act)}</strong>"
        if s and s.note:
            body += f"<p><em>{_e(s.note)}</em></p>"
        out.append(f"<p>{line}</p>{body}")
    return "".join(out)


def _file_part(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9À-ÿ]+", "_", s).strip("_")
