"""Plan de cours and compétences.

One file per course in the library:
    plans_de_cours/<course>.yaml

It holds what a cégep plan de cours needs beyond the échéancier: the ministerial competency (code, statement and
its elements), which topics of the bank serve which element, the teachers' contact details and availability, the
evaluations and their weights, the course description, the material and the departmental policies.

The plan de cours PDF takes its dates from an échéancier of the course (exam dates, labs, weekly topics), so one
course file serves every group and semester. The same competency data tells the exam generator which elements an
exam covers, and warns when the final exam leaves one out.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import planner as PL

CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class CourseInfoError(ValueError):
    pass


def _s(v: Any) -> str:
    return str(v or "").strip()


@dataclass
class Element:
    id: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "text": self.text}


@dataclass
class Competency:
    code: str = ""                # « 00UT »
    statement: str = ""           # « Analyser différentes situations… »
    elements: list[Element] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> "Competency":
        d = d or {}
        els, seen = [], set()
        for i, e in enumerate(d.get("elements") or [], start=1):
            e = e if isinstance(e, dict) else {"text": e}
            eid = _s(e.get("id")) or str(i)
            if eid in seen:
                raise CourseInfoError(f"Deux éléments de compétence portent le numéro {eid}")
            seen.add(eid)
            els.append(Element(eid, _s(e.get("text"))))
        return cls(_s(d.get("code")), _s(d.get("statement")), els)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "statement": self.statement, "elements": [e.to_dict() for e in self.elements]}


@dataclass
class Contact:
    name: str
    office: str = ""
    email: str = ""
    phone: str = ""
    availability: str = ""        # « Mardi 13 h à 15 h, jeudi 10 h à 11 h, ou sur rendez-vous »

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Contact":
        return cls(_s(d.get("name")), _s(d.get("office")), _s(d.get("email")), _s(d.get("phone")),
                   _s(d.get("availability")))

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v}


@dataclass
class Evaluation:
    label: str                    # « Examen 1 », « Rapports de laboratoire »
    weight: float = 0.0           # percent of the final grade
    ref: str = ""                 # exam:1, exam:final, labs, quizzes, or "" (date written by hand)
    when: str = ""                # date or period written by hand, when ref gives none
    note: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Evaluation":
        try:
            w = float(str(d.get("weight") or 0).replace(",", "."))
        except ValueError as exc:
            raise CourseInfoError(f"Pondération invalide pour « {d.get('label')} »") from exc
        if not 0 <= w <= 100:
            raise CourseInfoError(f"Pondération invalide pour « {d.get('label')} » : {w}")
        return cls(_s(d.get("label")), w, _s(d.get("ref")), _s(d.get("when")), _s(d.get("note")))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"label": self.label, "weight": int(self.weight) if float(self.weight).is_integer() else self.weight}
        for k in ("ref", "when", "note"):
            if getattr(self, k):
                out[k] = getattr(self, k)
        return out


@dataclass
class Policy:
    title: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"title": self.title, "text": self.text}


DEFAULT_POLICIES = [
    Policy("Présence et participation", "La présence aux cours et aux laboratoires est fortement recommandée. "
           "Un étudiant absent à un laboratoire doit en aviser son enseignant le plus tôt possible."),
    Policy("Absence à une évaluation", "Une absence à une évaluation doit être motivée par une pièce justificative "
           "remise dans les plus brefs délais. L'enseignant fixe alors avec l'étudiant la date de l'examen de reprise."),
    Policy("Retards dans la remise des travaux", "Les travaux remis en retard sont pénalisés selon la politique du "
           "département."),
    Policy("Qualité du français", "La qualité de la langue est évaluée selon la politique institutionnelle."),
    Policy("Plagiat et fraude", "Tout plagiat, toute tentative de plagiat ou toute fraude entraîne la note zéro pour "
           "l'évaluation concernée, conformément à la Politique institutionnelle d'évaluation des apprentissages (PIEA)."),
    Policy("Services adaptés", "Les étudiants qui ont un plan d'intervention des services adaptés doivent en informer "
           "leur enseignant dès le début de la session afin que les mesures prévues soient mises en place."),
]


@dataclass
class CourseInfo:
    course: str
    competency: Competency = field(default_factory=Competency)
    topic_elements: dict[str, list[str]] = field(default_factory=dict)   # topic -> element ids
    ponderation: str = ""         # « 3-2-3 »
    credits: str = ""             # « 2,66 unités »
    program: str = ""             # « Sciences de la nature (200.B0) »
    prerequisites: str = ""
    description: str = ""
    contacts: list[Contact] = field(default_factory=list)
    evaluations: list[Evaluation] = field(default_factory=list)
    materials: str = ""
    policies: list[Policy] = field(default_factory=lambda: [Policy(p.title, p.text) for p in DEFAULT_POLICIES])

    @classmethod
    def from_dict(cls, course: str, d: dict[str, Any] | None) -> "CourseInfo":
        d = d or {}
        te = {}
        for t, ids in (d.get("topic_elements") or {}).items():
            ids = [ids] if isinstance(ids, (str, int)) else ids
            te[str(t)] = [str(x) for x in ids or [] if str(x).strip()]
        pol = d.get("policies")
        return cls(
            course=course,
            competency=Competency.from_dict(d.get("competency")),
            topic_elements={k: v for k, v in te.items() if v},
            ponderation=_s(d.get("ponderation")), credits=_s(d.get("credits")), program=_s(d.get("program")),
            prerequisites=_s(d.get("prerequisites")), description=str(d.get("description") or "").strip(),
            contacts=[Contact.from_dict(c) for c in d.get("contacts") or [] if _s((c or {}).get("name"))],
            evaluations=[Evaluation.from_dict(e) for e in d.get("evaluations") or [] if _s((e or {}).get("label"))],
            materials=str(d.get("materials") or "").strip(),
            policies=[Policy(_s(p.get("title")), str(p.get("text") or "").strip()) for p in pol if _s(p.get("title"))]
            if isinstance(pol, list) else [Policy(p.title, p.text) for p in DEFAULT_POLICIES],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "competency": self.competency.to_dict(), "topic_elements": self.topic_elements,
            "ponderation": self.ponderation, "credits": self.credits, "program": self.program,
            "prerequisites": self.prerequisites, "description": self.description,
            "contacts": [c.to_dict() for c in self.contacts], "evaluations": [e.to_dict() for e in self.evaluations],
            "materials": self.materials, "policies": [p.to_dict() for p in self.policies],
        }

    @property
    def total_weight(self) -> float:
        return round(sum(e.weight for e in self.evaluations), 2)

    def problems(self) -> list[str]:
        out = []
        if self.evaluations and abs(self.total_weight - 100) > 0.01:
            out.append(f"La somme des pondérations est de {_fmt(self.total_weight)} % (100 % attendu)")
        ids = {e.id for e in self.competency.elements}
        for t, els in self.topic_elements.items():
            for e in els:
                if e not in ids:
                    out.append(f"Le thème « {t.replace('_', ' ')} » renvoie à l'élément {e}, qui n'existe pas")
        return out


def _fmt(x: float) -> str:
    return (str(int(x)) if float(x).is_integer() else f"{x:.2f}".rstrip("0").rstrip(".")).replace(".", ",")


class CourseInfoStore:
    def __init__(self, root: Path):
        self.dir = Path(root) / "plans_de_cours"

    def path(self, course: str) -> Path:
        if not CODE_RE.match(course or ""):
            raise CourseInfoError(f"Cours invalide : {course!r}")
        return self.dir / f"{course}.yaml"

    def get(self, course: str) -> CourseInfo:
        p = self.path(course)
        d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None
        return CourseInfo.from_dict(course, d)

    def exists(self, course: str) -> bool:
        return self.path(course).is_file()

    def save(self, info: CourseInfo) -> Path:
        p = self.path(info.course)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(info.to_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
        return p


# ------------------------------------------------------------------ competency coverage of an exam
def coverage(info: CourseInfo, placed: list[tuple[str, float]]) -> dict[str, Any] | None:
    """Points of an exam per element of the competency. `placed` is [(topic, points)] for one version.
    A question whose topic serves several elements splits its points between them."""
    els = info.competency.elements
    if not els:
        return None
    pts = {e.id: 0.0 for e in els}
    unmapped = 0.0
    unmapped_topics: set[str] = set()
    for topic, p in placed:
        ids = [i for i in info.topic_elements.get(topic, []) if i in pts]
        if not ids:
            unmapped += p
            unmapped_topics.add(topic)
            continue
        for i in ids:
            pts[i] += p / len(ids)
    total = sum(p for _, p in placed) or 1
    return {
        "code": info.competency.code,
        "elements": [{"id": e.id, "text": e.text, "points": round(pts[e.id], 2), "pct": round(100 * pts[e.id] / total)}
                     for e in els],
        "missing": [e.id for e in els if pts[e.id] == 0],
        "unmapped_points": round(unmapped, 2),
        "unmapped_topics": sorted(unmapped_topics),
        "mapped": bool(info.topic_elements),
    }


# ------------------------------------------------------------------ suggestions from an échéancier
def suggest_evaluations(plan: PL.CoursePlan, labs_count: int, quizzes: int) -> list[Evaluation]:
    """A starting list of evaluations read from the échéancier: its exams, its labs and its quizzes."""
    from .library import FINAL
    out: list[Evaluation] = []
    exams = [s.exam for s in plan.sessions if s.exam is not None]
    regular = [e for e in exams if e != FINAL]
    for e in regular:
        out.append(Evaluation(f"Examen {e}", 0, f"exam:{e}"))
    if FINAL in exams or any(s.kind == "final" for s in plan.sessions):
        out.append(Evaluation("Examen final", 0, "exam:final"))
    if labs_count:
        out.append(Evaluation(f"Laboratoires ({labs_count} rapport{'s' if labs_count > 1 else ''})", 0, "labs"))
    if quizzes:
        out.append(Evaluation("Quiz de préparation", 0, "quizzes"))
    # spread the weights: 60 % on the exams (final counts double), 30 % labs, 10 % quizzes
    n_exam = len(regular) + (2 if any(e.ref == "exam:final" for e in out) else 0)
    exam_share = 100 - (30 if labs_count else 0) - (10 if quizzes else 0)
    for ev in out:
        if ev.ref.startswith("exam:") and n_exam:
            ev.weight = round(exam_share / n_exam * (2 if ev.ref == "exam:final" else 1))
        elif ev.ref == "labs":
            ev.weight = 30
        elif ev.ref == "quizzes":
            ev.weight = 10
    diff = 100 - sum(e.weight for e in out)
    if out and diff:
        out[-1 if out[-1].ref.startswith("exam:") else 0].weight += diff
    return out


# ------------------------------------------------------------------ PDF
def _esc(s: str) -> str:
    return PL.tex_escape(s)


def _para(s: str) -> str:
    """Plain text with blank lines between paragraphs and « - » bullets, as LaTeX."""
    out, items = [], []
    for block in re.split(r"\n\s*\n", (s or "").strip()):
        lines = [x.strip() for x in block.splitlines() if x.strip()]
        if lines and all(x.startswith(("- ", "• ", "* ")) for x in lines):
            items = [_esc(x[2:].strip()) for x in lines]
            out.append(r"\begin{itemize}[noitemsep,topsep=2pt]" + "".join(rf"\item {i}" for i in items) + r"\end{itemize}")
        elif lines:
            out.append(r"\newline ".join(_esc(x) for x in lines))
    return "\n\n".join(out)


def eval_dates(plan: PL.CoursePlan, sch: PL.Schedule) -> dict[str, str]:
    """ref -> date text, read from the dated échéancier."""
    out: dict[str, str] = {}
    lab_dates: list[dt.date] = []
    for r in sch.rows:
        if r.session is None:
            continue
        s = plan.sessions[r.session]
        if s.exam is not None:
            key = f"exam:{s.exam}"
            if r.status == "final":
                out[key] = "Période des examens finaux"
            else:
                out.setdefault(key, PL.date_short_fr(r.date))
        if s.lab and r.status == "class":
            lab_dates.append(r.date)
        if r.status == "final" and "exam:final" not in out:
            out["exam:final"] = "Période des examens finaux"
    if lab_dates:
        out["labs"] = f"Du {PL.date_short_fr(min(lab_dates))} au {PL.date_short_fr(max(lab_dates))}"
    out.setdefault("quizzes", "Avant chaque cours de théorie")
    return out


def weekly_rows(plan: PL.CoursePlan, sch: PL.Schedule) -> list[tuple[str, list[str], list[str]]]:
    """[(« Semaine 3 · 31 août », topics, evaluations)] for the plan de cours calendar."""
    weeks: dict[int, dict[str, Any]] = {}
    for r in sch.rows:
        w = weeks.setdefault(r.week, {"start": r.date, "topics": [], "evals": []})
        if r.session is None:
            if r.status in {"off", "cancelled"} and r.label:
                w["evals"].append(f"Congé : {r.label}")
            continue
        s = plan.sessions[r.session]
        for t in s.topics:
            if t not in w["topics"]:
                w["topics"].append(t)
        if s.exam is not None:
            w["evals"].append(s.activity or ("Examen final" if s.exam == "final" else f"Examen {s.exam}"))
        elif s.lab or (r.kind == "labo" and s.activity):
            w["evals"].append(s.activity or "Laboratoire")
        for d in s.due:
            w["evals"].append(f"À remettre : {d}")
    out = []
    for n in sorted(weeks):
        w = weeks[n]
        out.append((f"Semaine {n} · {PL.date_short_fr(w['start'])}", w["topics"], w["evals"]))
    return out


def plan_de_cours_tex(info: CourseInfo, cal: PL.Calendar, plan: PL.CoursePlan, cfg: dict[str, Any], *,
                      printed_code: str, session: str, professors: list[str] | None = None) -> str:
    course_cfg = (cfg.get("courses") or {}).get(info.course) or {}
    title = _s(course_cfg.get("full_title") or course_cfg.get("title"))
    school = _esc(_s(cfg.get("school")))
    sch = PL.build_schedule(cal, plan)
    dates = eval_dates(plan, sch)
    group = plan.group or _s(course_cfg.get("group"))
    lines = []
    for label, val in (("Programme", info.program), ("Pondération", info.ponderation), ("Unités", info.credits),
                       ("Préalable", info.prerequisites), ("Groupe", group), ("Session", cal.title or session)):
        if val:
            lines.append(rf"\textbf{{{label} :}} {_esc(val)}")
    head = r" \quad ".join(lines)
    parts: list[str] = []
    contacts = info.contacts or [Contact(n) for n in professors or []]
    if contacts:
        rows = [rf"{_esc(c.name)} & {_esc(c.office)} & {_esc(c.email)}{(r'\newline ' + _esc(c.phone)) if c.phone else ''} & {_esc(c.availability)} \\ \hline"
                for c in contacts]
        parts.append(r"\section*{Enseignant" + ("s" if len(contacts) > 1 else "") + "}\n"
                     r"\begin{longtable}{|p{3.6cm}|p{2.2cm}|p{4.6cm}|p{6cm}|}\hline" "\n"
                     r"\textbf{Nom} & \textbf{Bureau} & \textbf{Courriel / téléphone} & \textbf{Disponibilités} \\ \hline" "\n"
                     + "\n".join(rows) + "\n" r"\end{longtable}")
    if info.description:
        parts.append(r"\section*{Présentation du cours}" + "\n" + _para(info.description))
    comp = info.competency
    if comp.code or comp.statement or comp.elements:
        body = rf"\textbf{{{_esc(comp.code)}}}" + (rf" --- {_esc(comp.statement)}" if comp.statement else "")
        if comp.elements:
            topics_of: dict[str, list[str]] = {}
            for t, ids in info.topic_elements.items():
                for i in ids:
                    topics_of.setdefault(i, []).append(t.replace("_", " "))
            items = []
            for e in comp.elements:
                extra = rf" {{\small\textit{{({_esc(', '.join(topics_of[e.id]))})}}}}" if topics_of.get(e.id) else ""
                items.append(rf"\item[{_esc(e.id)}.] {_esc(e.text)}{extra}")
            body += "\n\n" r"\textbf{Éléments de la compétence}" "\n" r"\begin{itemize}[leftmargin=2em,noitemsep]" + "\n".join(items) + r"\end{itemize}"
        parts.append(r"\section*{Compétence visée}" + "\n" + body)
    if info.evaluations:
        rows = []
        for e in info.evaluations:
            when = e.when or dates.get(e.ref, "")
            note = rf"\newline{{\small {_esc(e.note)}}}" if e.note else ""
            rows.append(rf"{_esc(e.label)}{note} & {_esc(when)} & {_fmt(e.weight)} \% \\ \hline")
        total = info.total_weight
        warn = "" if abs(total - 100) < 0.01 else r"\textcolor{red!70!black}{(100 \% attendu)}"
        parts.append(r"\section*{Évaluation des apprentissages}" "\n"
                     r"\begin{longtable}{|p{8.4cm}|p{5.2cm}|r|}\hline" "\n"
                     r"\textbf{Évaluation} & \textbf{Date} & \textbf{Pondération} \\ \hline" "\n"
                     + "\n".join(rows) + "\n"
                     rf"\multicolumn{{2}}{{|r|}}{{\textbf{{Total}} {warn}}} & \textbf{{{_fmt(total)} \%}} \\ \hline" "\n"
                     r"\end{longtable}")
    weeks = weekly_rows(plan, sch)
    if weeks:
        rows = [rf"{_esc(w)} & {_esc(', '.join(t.replace('_', ' ') for t in topics))} & {r'\newline '.join(_esc(x) for x in evals)} \\ \hline"
                for w, topics, evals in weeks]
        parts.append(r"\section*{Calendrier de la session}" "\n"
                     r"{\small\begin{longtable}{|p{3.4cm}|p{8.6cm}|p{5cm}|}\hline" "\n"
                     r"\textbf{Semaine} & \textbf{Notions} & \textbf{Évaluations et remises} \\ \hline\endhead" "\n"
                     + "\n".join(rows) + "\n" r"\end{longtable}}" "\n"
                     r"{\footnotesize L'échéancier détaillé, séance par séance, est remis séparément.}")
    if info.materials:
        parts.append(r"\section*{Matériel requis et médiagraphie}" + "\n" + _para(info.materials))
    if info.policies:
        pol = "\n\n".join(rf"\subsection*{{{_esc(p.title)}}}" + "\n" + _para(p.text) for p in info.policies if p.text)
        parts.append(r"\section*{Politiques et règles}" + "\n" + pol)
    hdr_title = " · ".join(x for x in (printed_code, title) if x)
    school_line = rf"{{\small {school}}}\\[4pt]" + "\n" if school else ""
    return rf"""\documentclass[11pt]{{article}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{lmodern}}
\usepackage[french]{{babel}}
\usepackage[letterpaper,margin=2cm]{{geometry}}
\usepackage{{longtable,array,enumitem}}
\usepackage{{xcolor}}
\setlength{{\parindent}}{{0pt}}
\setlength{{\parskip}}{{4pt}}
\renewcommand{{\arraystretch}}{{1.3}}
\makeatletter
\def\ps@pdc{{\def\@oddhead{{\small {_esc(hdr_title)}\hfill {_esc(session)}}}\let\@evenhead\@oddhead
  \def\@oddfoot{{\hfil\small Page \thepage\hfil}}\let\@evenfoot\@oddfoot}}
\makeatother
\pagestyle{{pdc}}
\begin{{document}}
\begin{{center}}
{school_line}{{\LARGE\bfseries Plan de cours}}\\[4pt]
{{\Large {_esc(hdr_title)}}}\\[6pt]
{{\small {head}}}
\end{{center}}
{chr(10).join(parts)}
\end{{document}}
"""
