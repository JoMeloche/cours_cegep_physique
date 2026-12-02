"""Quizzes: short lists of bank questions attached to sessions of an échéancier, exported as Moodle XML.

Files in the library:
    quizzes/<course>/<name>.yaml     one quiz, e.g. quizzes/203-SN3-RE/prep-05.yaml

    title: Préparation au cours de vendredi
    intro: |                          # shown to students on the Moodle quiz page (optional)
      Lecture pour le cours de vendredi : …
    questions:
    - 203-SN3-RE/Battements/c_bat_cire                     # a question id
    - {question: 203-SN3-RE/Battements/bat_deux_diapasons, parts: [a], points: 2}
    comments: true                    # end with « Questions ou commentaires? »
    tolerance: 2                      # % accepted on numeric answers
    opens: 2026-09-14T08:00           # optional; otherwise from the échéancier
    closes: 2026-09-17T23:59

A session of an échéancier names its quiz with `quiz: prep-05`. The échéancier then gives the dates:
the quiz closes at 23:59 the day before the class and opens on the day of the class before it
(at least three days earlier).
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import moodle as M
from . import planner as PL
from .library import Library
from .model import Question

NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]+/[^/\s]+/[A-Za-z0-9_-]+$")


class QuizError(ValueError):
    pass


def check_name(name: str) -> str:
    name = str(name or "").strip()
    if not NAME_RE.match(name):
        raise QuizError(f"Nom de quiz invalide : {name!r} (lettres, chiffres, - et _ seulement)")
    return name


@dataclass
class QuizItem:
    question: str
    parts: list[str] = field(default_factory=list)   # développement: which parts (empty = all)
    points: float | None = None

    @classmethod
    def from_any(cls, v: Any) -> "QuizItem":
        if isinstance(v, str):
            d: dict[str, Any] = {"question": v}
        elif isinstance(v, dict):
            d = v
        else:
            raise QuizError(f"Question invalide dans le quiz : {v!r}")
        qid = str(d.get("question") or "").strip()
        if not ID_RE.match(qid):
            raise QuizError(f"Identifiant de question invalide : {qid!r}")
        parts = d.get("parts") or []
        if isinstance(parts, str):
            parts = [p.strip() for p in parts.split(",") if p.strip()]
        pts = d.get("points")
        try:
            pts = float(pts) if pts not in (None, "") else None
        except (TypeError, ValueError) as exc:
            raise QuizError(f"Points invalides : {pts!r}") from exc
        return cls(qid, [str(p) for p in parts], pts)

    def to_yaml(self) -> Any:
        if not self.parts and self.points is None:
            return self.question
        out: dict[str, Any] = {"question": self.question}
        if self.parts:
            out["parts"] = self.parts
        if self.points is not None:
            out["points"] = int(self.points) if float(self.points).is_integer() else self.points
        return out


@dataclass
class Quiz:
    course: str
    name: str
    title: str = ""
    intro: str = ""
    items: list[QuizItem] = field(default_factory=list)
    comments: bool = True
    tolerance: float = 2.0
    opens: str = ""
    closes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, course: str, name: str, d: dict[str, Any]) -> "Quiz":
        d = dict(d or {})
        try:
            tol = float(str(d.get("tolerance", 2)).replace(",", "."))
        except ValueError as exc:
            raise QuizError("Tolérance invalide") from exc
        if not 0 <= tol <= 50:
            raise QuizError("La tolérance doit être entre 0 et 50 %")
        for k in ("opens", "closes"):
            if d.get(k):
                _when(d[k])
        known = {"title", "intro", "questions", "comments", "tolerance", "opens", "closes"}
        return cls(course=PL.check_code(course, "Cours"), name=check_name(name),
                   title=str(d.get("title") or "").strip(), intro=str(d.get("intro") or "").strip(),
                   items=[QuizItem.from_any(x) for x in d.get("questions") or []],
                   comments=bool(d.get("comments", True)), tolerance=tol,
                   opens=str(d.get("opens") or "").strip(), closes=str(d.get("closes") or "").strip(),
                   extra={k: v for k, v in d.items() if k not in known})

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title}
        if self.intro:
            out["intro"] = self.intro
        out["questions"] = [i.to_yaml() for i in self.items]
        out["comments"] = self.comments
        out["tolerance"] = int(self.tolerance) if float(self.tolerance).is_integer() else self.tolerance
        if self.opens:
            out["opens"] = self.opens
        if self.closes:
            out["closes"] = self.closes
        out.update(self.extra)
        return out

    @property
    def display_title(self) -> str:
        return self.title or self.name


def _when(v: Any) -> dt.datetime:
    if isinstance(v, dt.datetime):
        return v
    if isinstance(v, dt.date):
        return dt.datetime.combine(v, dt.time(23, 59))
    t = str(v).strip().replace(" ", "T")
    try:
        if len(t) == 10:
            return dt.datetime.combine(dt.date.fromisoformat(t), dt.time(23, 59))
        return dt.datetime.fromisoformat(t)
    except ValueError as exc:
        raise QuizError(f"Date invalide : {v!r} (AAAA-MM-JJ HH:MM)") from exc


# ------------------------------------------------------------------ storage
class QuizStore:
    def __init__(self, root: Path):
        self.dir = Path(root) / "quizzes"

    def path(self, course: str, name: str) -> Path:
        return self.dir / PL.check_code(course, "Cours") / f"{check_name(name)}.yaml"

    def names(self, course: str | None = None) -> list[tuple[str, str]]:
        if not self.dir.exists():
            return []
        out = []
        for p in sorted(self.dir.glob("*/*.yaml")):
            if (course is None or p.parent.name == course) and PL.CODE_RE.match(p.parent.name) and NAME_RE.match(p.stem):
                out.append((p.parent.name, p.stem))
        return out

    def get(self, course: str, name: str) -> Quiz:
        p = self.path(course, name)
        if not p.exists():
            raise FileNotFoundError(f"{course}/{name}")
        return Quiz.from_dict(course, name, yaml.safe_load(p.read_text(encoding="utf-8")) or {})

    def save(self, q: Quiz) -> Path:
        p = self.path(q.course, q.name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(q.to_dict(), allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
        return p

    def delete(self, course: str, name: str) -> bool:
        p = self.path(course, name)
        if p.exists():
            p.unlink()
            return True
        return False

    def free_name(self, course: str, base: str) -> str:
        existing = {n for _, n in self.names(course)}
        if base not in existing:
            return base
        i = 2
        while f"{base}-{i}" in existing:
            i += 1
        return f"{base}-{i}"


# ------------------------------------------------------------------ the échéancier side
def session_quiz(s: PL.Session) -> str:
    v = s.extra.get("quiz") if hasattr(s, "extra") else None
    return str(v).strip() if v else ""


@dataclass
class QuizSlot:
    """Where and when a quiz runs in one échéancier."""
    quiz: str
    session: int
    date: dt.date
    weekday: str
    week: int
    opens: dt.datetime
    closes: dt.datetime
    label: str                      # "Théo 5"
    topics: list[str]
    group: str = ""                 # the group whose dates these are


def all_quiz_slots(cal: PL.Calendar, plan: PL.CoursePlan) -> list[QuizSlot]:
    """The quizzes of every group of the plan: one slot per quiz and group."""
    return [slot for v in plan.views() for slot in quiz_slots(cal, v)]


def quiz_slots(cal: PL.Calendar, plan: PL.CoursePlan) -> list[QuizSlot]:
    """The quizzes of the plan's active group, with their dates (plan.for_group(code) for another group)."""
    sch = PL.build_schedule(cal, plan)
    class_rows = [r for r in sch.rows if r.status in {"class", "final"} and r.session is not None]
    out = []
    for k, r in enumerate(class_rows):
        s = plan.sessions[r.session]
        name = session_quiz(s)
        if not name:
            continue
        closes = dt.datetime.combine(r.date - dt.timedelta(days=1), dt.time(23, 59))
        prev = next((x for x in reversed(class_rows[:k]) if x.date < r.date), None)
        # open from the class before, and for at least three days
        start = min(prev.date if prev else r.date - dt.timedelta(days=7), r.date - dt.timedelta(days=4))
        opens = dt.datetime.combine(start, dt.time(0, 0))
        label = f"{PL.KIND_SHORT.get(r.kind, '')} {r.number}".strip() if r.number else ""
        out.append(QuizSlot(name, r.session, r.date, PL.WEEKDAYS[r.date.weekday()], r.week, opens, closes, label,
                            s.topics, plan.group))
    return out


def default_intro(weekday: str, topics: list[str]) -> str:
    lines = [f"Lecture pour le cours de {weekday} :" if weekday else "Lecture pour le prochain cours :"] + [f"- {t}" for t in topics]
    lines.append("Complétez ensuite le petit quiz de préparation au cours.")
    return "\n".join(lines)


def intro_html(text: str) -> str:
    """The intro as Moodle HTML: lines starting with '- ' become a bold list, as in Jo's quizzes."""
    import html as H
    out, items = [], []
    for line in text.splitlines():
        t = line.strip()
        if t.startswith("- "):
            items.append(f"<li><strong>{H.escape(t[2:])}</strong></li>")
            continue
        if items:
            out.append("<ul>" + "".join(items) + "</ul>")
            items = []
        if t:
            out.append(f"<p>{H.escape(t)}</p>")
    if items:
        out.append("<ul>" + "".join(items) + "</ul>")
    return "".join(out)


# ------------------------------------------------------------------ suggestions from the session topics
_STOP = {"section", "sections", "les", "des", "une", "partie", "et", "de", "du", "la", "le", "d", "l", "en", "au",
         "aux", "par", "sur", "pour", "choisis", "morceaux", "revision", "examen", "presentation", "plan", "cours",
         "minutes", "un", "son", "ses", "effet", "partie", "dans", "si", "necessaire", "laboratoire", "calcul", "methode"}


def _tokens(text: str) -> set[str]:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    out = set()
    for w in re.findall(r"[a-z]{3,}", t.replace("_", " ")):
        if w in _STOP:
            continue
        if w.endswith("aux") and len(w) > 5:
            w = w[:-3] + "al"
        if w[-1] in "sx" and len(w) > 4:
            w = w[:-1]
        if w.endswith("e") and len(w) > 4:
            w = w[:-1]
        out.add(w)
    return out


def suggest(lib: Library, course: str, topics: list[str], n: int = 4, *, kinds: tuple[str, ...] = ("conceptuel",),
            exclude: set[str] | None = None) -> list[Question]:
    """Bank questions that match the topics of a session, least used first."""
    from .generate import load_usage
    want = _tokens(" ".join(topics))
    if not want:
        return []
    usage = load_usage(lib)
    exclude = exclude or set()
    pool = lib.questions(course)
    # a word shared by many themes (« onde ») says less than one theme's own word (« Doppler »)
    df: dict[str, int] = {}
    for t in {q.topic for q in pool}:
        for w in _tokens(t):
            df[w] = df.get(w, 0) + 1
    scored = []
    for q in pool:
        if q.type not in kinds or q.id in exclude or q.problems():
            continue
        if q.type == "conceptuel" and not (q.choices and q.answer):
            continue
        if q.type == "developpement" and not any(p.expr or (p.equation and p.find) for p in q.parts):
            continue
        topic_score = sum(3 / df.get(w, 1) for w in want & _tokens(q.topic))
        title_hits = len(want & _tokens(q.title))
        sub_hits = len(want & _tokens(q.subtopic))   # a session on « miroirs courbes » favours that subtopic
        if topic_score >= 1.5:
            scored.append((-(topic_score + 0.5 * title_hits + sub_hits), len(usage.get(q.id, [])), q.id, q, topic_score))
    if not scored:
        return []
    best = max(x[4] for x in scored)
    scored = [x[:4] for x in scored if x[4] >= best / 2]  # themes well below the best match are left out
    scored.sort(key=lambda x: x[:3])
    # take the themes in turn, so « Doppler et battements » gets questions on both
    by_topic: dict[str, list[Question]] = {}
    for *_, q in scored:
        by_topic.setdefault(q.topic, []).append(q)
    out: list[Question] = []
    while len(out) < n and any(by_topic.values()):
        for t in list(by_topic):
            if by_topic[t] and len(out) < n:
                out.append(by_topic[t].pop(0))
    return out


def build_prep_quizzes(lib: Library, store: QuizStore, cal: PL.Calendar, plan: PL.CoursePlan, *, n_questions: int = 4,
                       kinds: tuple[str, ...] = ("theorie",), numeric: bool = False,
                       only_missing: bool = True) -> tuple[list[Quiz], list[str]]:
    """One « Préparation au cours » quiz per class session with topics, as in Jo's Moodle course.

    Returns the new quizzes (already saved) and messages; the plan's sessions get their `quiz:` key (the caller
    saves the plan)."""
    # every group of the plan follows the same sessions, on its own days
    per_group = [{r.session: r for r in PL.build_schedule(cal, v).rows if r.status == "class" and r.session is not None}
                 for v in plan.views()]
    rows = per_group[0] if len(per_group) == 1 else {k: v for g in reversed(per_group) for k, v in g.items()}
    used: set[str] = set()
    for _, name in store.names(plan.course):
        try:
            used |= {i.question for i in store.get(plan.course, name).items}
        except (QuizError, OSError, ValueError):
            pass
    made, notes = [], []
    for idx, s in enumerate(plan.sessions):
        if s.kind not in kinds or not _tokens(" ".join(s.topics)) or idx not in rows:
            continue
        if only_missing and session_quiz(s):
            continue
        r = rows[idx]
        days = {PL.WEEKDAYS[g[idx].date.weekday()] for g in per_group if idx in g}
        weekday = days.pop() if len(days) == 1 else ""   # groups that meet on other days: no weekday in the title
        picks = suggest(lib, plan.course, s.topics, n_questions, kinds=("conceptuel",), exclude=used)
        if numeric:  # mostly conceptual, as in Jo's quizzes, ending with one numeric question
            dev = suggest(lib, plan.course, s.topics, 1, kinds=("developpement",), exclude=used)
            picks = picks[:max(1, n_questions - len(dev))] + dev if picks else dev
        used |= {q.id for q in picks}
        name = store.free_name(plan.course, f"{plan.name}-prep-{idx + 1:02d}")
        quiz = Quiz(plan.course, name, title=f"Préparation au cours de {weekday}" if weekday else "Préparation au cours",
                    intro=default_intro(weekday, s.topics),
                    items=[QuizItem(q.id, [p.key for p in q.parts[-1:]] if q.type == "developpement" else [])
                           for q in picks])
        store.save(quiz)
        s.extra["quiz"] = name
        made.append(quiz)
        if not picks:
            notes.append(f"{PL.date_short_fr(r.date)} : aucune question de la banque ne correspond aux notions, "
                         "quiz créé vide.")
    return made, notes


# ------------------------------------------------------------------ export
@dataclass
class ExportReport:
    xml: str
    questions: int
    calculated: int
    fixed: list[str]
    skipped: list[str]
    warnings: list[str]


def render_quiz(lib: Library, quiz: Quiz, builder: M.Builder) -> tuple[list[tuple[M.Rendered, float]], list[str]]:
    """The quiz's questions as Moodle questions (with their grade), and what could not be exported."""
    out, skipped = [], []
    for it in quiz.items:
        try:
            q = lib.get(it.question)
        except KeyError:
            skipped.append(f"{it.question} : question introuvable")
            continue
        try:
            if q.type == "conceptuel":
                out.append((builder.concept(q), it.points or 1.0))
            else:
                rs = builder.development(q, it.parts or None)
                for r in rs:
                    out.append((r, (it.points or float(len(rs))) / len(rs)))
        except (M.ExportError, M.T.TexError, ValueError) as exc:
            msg = str(exc)
            skipped.append(msg if msg.startswith(q.id) else f"{q.id} : {msg}")
    if quiz.comments:
        out.append((M.essay_comments(), 1.0))
    return out, skipped


def export_moodle(lib: Library, quizzes: list[Quiz], *, category_root: str, inline: bool = False,
                  infos: dict[str, str] | None = None) -> ExportReport:
    """Every quiz in its own question category under `category_root`, in one Moodle XML file."""
    preamble = lib.template("preamble.tex")
    figs = M.Figures(lib.figures_dir, preamble, inline=inline, latex_cfg=lib.config.get("latex") or {})
    chunks, n, calc, fixed, skipped, warns = [], 0, 0, [], [], []
    for quiz in quizzes:
        builder = M.Builder(figs, tolerance=quiz.tolerance / 100)
        cat = f"{category_root}/{_cat(quiz.display_title)} [{quiz.name}]"
        chunks.append(M.category_xml(cat, (infos or {}).get(quiz.name, "")))
        rendered, sk = render_quiz(lib, quiz, builder)
        skipped += [f"{quiz.name} · {s}" for s in sk]
        for r, grade in rendered:
            chunks.append(M.question_xml(r, grade))
            n += 1
            calc += r.kind == "calculated"
            if r.note:
                fixed.append(f"{quiz.name} · {r.source} : {r.note}")
            warns += [f"{quiz.name} · {r.source} : {w}" for w in r.warnings]
    return ExportReport(M.document(chunks), n, calc, fixed, skipped, warns)


def _cat(s: str) -> str:
    return s.replace("/", "-").strip() or "Quiz"
