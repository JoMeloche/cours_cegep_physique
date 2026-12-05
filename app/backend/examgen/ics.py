"""The échéancier as an iCalendar file (.ics): class sessions, exams, hand-ins and quiz deadlines.

Students or the teacher import it in Google Agenda, Apple Calendrier, Outlook or Moodle (Calendrier > Importer).
One file per group: pass plan.for_group(code) for a group other than the first. Each group has its own events.

    version « etudiant »     what is on the printed échéancier: notions, activity, room, work to hand in, exam matter
    version « enseignant »   the same, plus what only the teacher needs: the generated exam, the lab of the bank and
                             its « travail à remettre » variant, and the quiz names

A weekly period with a start time (« lundi 13 h, 3 h ») gives timed events in the school's time zone; without
one, the session is an all-day event. Re-importing an updated file updates the events (stable UIDs).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re

from . import planner as PL

VERSIONS = ("etudiant", "enseignant")
TZID = "America/Toronto"   # Québec time (America/Montreal is an alias of it)

# Eastern time since 2007: EDT from the 2nd Sunday of March, EST from the 1st Sunday of November.
_VTIMEZONE = [
    "BEGIN:VTIMEZONE", f"TZID:{TZID}", "X-LIC-LOCATION:America/Toronto",
    "BEGIN:DAYLIGHT", "TZOFFSETFROM:-0500", "TZOFFSETTO:-0400", "TZNAME:EDT", "DTSTART:19700308T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU", "END:DAYLIGHT",
    "BEGIN:STANDARD", "TZOFFSETFROM:-0400", "TZOFFSETTO:-0500", "TZNAME:EST", "DTSTART:19701101T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU", "END:STANDARD",
    "END:VTIMEZONE",
]


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, cur = [], line.encode()
    while len(cur) > 74:
        cut = 74
        while cut > 0 and (cur[cut] & 0xC0) == 0x80:  # never split a UTF-8 character
            cut -= 1
        out.append(cur[:cut].decode())
        cur = b" " + cur[cut:]
    out.append(cur.decode())
    return "\r\n".join(out)


def _local(t: dt.datetime) -> str:
    return f"TZID={TZID}:{t:%Y%m%dT%H%M00}"


def filename(plan: PL.CoursePlan, version: str = "etudiant", code: str = "") -> str:
    group = f"_gr{plan.group}" if plan.group else ""
    who = "_enseignant" if version == "enseignant" else ""
    return re.sub(r'[<>:"/\\|?*\s]+', "_", f"calendrier_{code or plan.course}_{plan.name}{group}{who}") + ".ics"


def plan_ics(cal: PL.Calendar, plan: PL.CoursePlan, *, quiz_titles: dict[str, str] | None = None,
             version: str = "etudiant", course_title: str = "", code: str = "", labs: dict | None = None,
             hand_in_time: dt.time | None = None, slide_link: PL.SlideLink | None = None,
             sim_links: PL.SimLinks | None = None) -> str:
    """The whole échéancier as one VCALENDAR. `code` is the printed course code, `labs` the lab bank (titles,
    variants), `hand_in_time` the time of day work is due (all-day events when None), `slide_link(s)` the
    (url, label) of a séance's slides: the PDF for students, the presentation for the teacher."""
    from .quiz import quiz_slots, session_quiz
    if version not in VERSIONS:
        raise PL.PlanError(f"Version inconnue : {version!r} (etudiant ou enseignant)")
    teacher = version == "enseignant"
    code = code or plan.course
    sch = PL.build_schedule(cal, plan)
    uses, extra_due = PL.lab_due_items(plan, sch, labs)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    events: list[list[str]] = []
    group = f" (gr. {plan.group})" if plan.group else ""

    def uid(*parts: object) -> str:   # same in both versions: importing one then the other does not duplicate
        grp = (f"g{plan.group}",) if plan.n_groups > 1 else ()
        return hashlib.sha1("|".join(map(str, (plan.course, plan.name, *grp, *parts))).encode()).hexdigest() + "@examgen"

    def event(key: str, summary: str, desc: str, start: dt.date | dt.datetime, *, end: dt.date | None = None,
              minutes: float = 0, location: str = "", category: str = "", url: str = "") -> None:
        if isinstance(start, dt.datetime):
            stop = start + dt.timedelta(minutes=minutes)
            when = [f"DTSTART;{_local(start)}", f"DTEND;{_local(stop)}"]
        else:
            when = [f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
                    f"DTEND;VALUE=DATE:{(end or start) + dt.timedelta(days=1):%Y%m%d}"]
        e = [f"UID:{uid(key)}", f"DTSTAMP:{stamp}", *when, f"SUMMARY:{_esc(summary)}"]
        if desc:
            e.append(f"DESCRIPTION:{_esc(desc)}")
        if location:
            e.append(f"LOCATION:{_esc(location)}")
        if category:
            e.append(f"CATEGORIES:{_esc(category)}")
        if url:
            e.append(f"URL:{url}")
            e.append(f"ATTACH:{url}")
        if isinstance(start, dt.date) and not isinstance(start, dt.datetime):
            e.append("TRANSP:TRANSPARENT")   # an all-day reminder does not block the day
        events.append(e)

    covered: list[str] = []   # notions since the last exam: the exam's matter
    for j, r in enumerate(sch.rows):
        if r.status not in {"class", "final"} or r.session is None:
            continue
        s = plan.sessions[r.session]
        u = uses.get(s.lab) if s.lab else None
        activity = PL.lab_activity(s, u, labs)
        is_exam = s.exam is not None or r.status == "final"
        slot = "Examen final" if r.status == "final" else f"{PL.KIND_SHORT[r.kind]} {r.number}"
        title = activity or (s.topics[0] if s.topics else PL.KINDS.get(r.kind, ""))
        due = s.due + extra_due.get(j, [])
        lines: list[str] = []
        if activity and s.topics:
            lines.append(activity)
        lines += [f"• {t}" for t in s.topics]
        if is_exam and covered:
            lines += ["", "Matière :"] + [f"• {t}" for t in covered]
        if due:
            lines += ["", "À remettre : " + " ; ".join(due)]
        if s.note:
            lines += ["", s.note]
        link = slide_link(s) if slide_link else None
        if link:
            lines += ["", f"{link[1]} : {link[0]}"]
        sims = sim_links(s) if sim_links else []
        if sims:
            lines += [""] + [f"{label} : {url}" for url, label in sims]
        if teacher:
            extra = []
            if s.exam is not None:
                extra.append("Examen du générateur : " + ("final" if s.exam == "final" else f"examen {s.exam}"))
            if s.lab:
                lab = (labs or {}).get(s.lab)
                v = "aucun" if s.remettre == "aucun" else (s.remettre or "par défaut")
                extra.append(f"Labo de la banque : {lab.title if lab is not None else s.lab} (travail à remettre : {v})")
                if s.remettre_text.strip():
                    extra.append("Texte de remise : " + s.remettre_text.strip())
            q = session_quiz(s)
            if q:
                extra.append("Quiz de préparation : " + (quiz_titles or {}).get(q, q))
            if extra:
                lines += ["", "Pour l'enseignant :"] + extra
        lines += ["", f"{code}{group} · semaine {r.week}" + (f" · {r.swap_label}" if r.swap_label else "")]
        desc = "\n".join(lines).strip()
        summary = f"{code} · {slot} : {title}"
        cat = "Examen" if is_exam else PL.CATEGORIES[s.color_category][0]
        if r.start and r.status == "class":
            event(f"s{r.session}", summary, desc, dt.datetime.combine(r.date, r.start),
                  minutes=(r.hours or 1) * 60, location=r.room, category=cat, url=link[0] if link else "")
        else:
            event(f"s{r.session}", summary, desc, r.date, end=r.end, location=r.room, category=cat,
                  url=link[0] if link else "")
        for i, d in enumerate(due):
            key = f"d{r.session}-{i}" if i < len(s.due) else f"l{j}-{i}"
            what = f"{code} · À remettre : {d}"
            if hand_in_time:
                event(key, what, f"À remettre le {PL.date_short_fr(r.date)}.", dt.datetime.combine(r.date, hand_in_time),
                      category="Remise")
            else:
                event(key, what, "", r.date, category="Remise")
        if is_exam:
            covered = []
        else:
            covered += [t for t in s.topics if not re.match(r"(?i)révision|présentation et plan", t)]

    titles = quiz_titles or {}
    for q in quiz_slots(cal, plan):
        name = titles.get(q.quiz, q.quiz)
        event(f"q|{q.quiz}|{q.session}", f"{code} · Quiz : {name} (fermeture)",
              f"Ouvert à partir du {PL.date_short_fr(q.opens.date())}.", q.closes, category="Quiz")

    name = (course_title + " " if course_title else "") + f"{code}{group}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//examgen//echeancier//FR", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(name + (' (enseignant)' if teacher else ''))}",
             f"X-WR-CALDESC:{_esc(plan.title or 'Échéancier')}", f"X-WR-TIMEZONE:{TZID}", *_VTIMEZONE]
    for e in events:
        lines += ["BEGIN:VEVENT", *e, "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
