"""The échéancier as an iCalendar file (.ics): class sessions, exams, hand-ins and quiz deadlines.

Students or the teacher can import it in Moodle (Calendrier > Importer) or any calendar app. Class times are not
known, so sessions are all-day events; quiz deadlines are timed (local time, no time zone).
"""
from __future__ import annotations

import datetime as dt
import hashlib

from . import planner as PL


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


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


def plan_ics(cal: PL.Calendar, plan: PL.CoursePlan, *, quiz_titles: dict[str, str] | None = None) -> str:
    """The calendar of the plan's active group (pass plan.for_group(code) for another group)."""
    from .quiz import quiz_slots
    sch = PL.build_schedule(cal, plan)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    events: list[list[str]] = []

    def uid(*parts: object) -> str:
        return hashlib.sha1("|".join(map(str, (plan.course, plan.name, *((f"g{plan.group}",) if plan.n_groups > 1 else ()), *parts))).encode()).hexdigest() + "@examgen"

    def allday(d: dt.date, summary: str, desc: str, key: str, end: dt.date | None = None) -> None:
        events.append([f"UID:{uid(key)}", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{d:%Y%m%d}",
                       f"DTEND;VALUE=DATE:{(end or d) + dt.timedelta(days=1):%Y%m%d}",
                       f"SUMMARY:{_esc(summary)}"] + ([f"DESCRIPTION:{_esc(desc)}"] if desc else []))

    for r in sch.rows:
        if r.status not in {"class", "final"} or r.session is None:
            continue
        s = plan.sessions[r.session]
        slot = "Examen final" if r.status == "final" else f"{PL.KIND_SHORT[r.kind]} {r.number}"
        title = s.activity or (s.topics[0] if s.topics else PL.KINDS.get(r.kind, ""))
        desc = "\n".join(s.topics + ([f"À remettre : {', '.join(s.due)}"] if s.due else []) + ([s.note] if s.note else []))
        allday(r.date, f"{plan.course} · {slot} : {title}", desc, f"s{r.session}", r.end)
        for i, d in enumerate(s.due):
            allday(r.date, f"{plan.course} · À remettre : {d}", "", f"d{r.session}-{i}")
    titles = quiz_titles or {}
    for q in quiz_slots(cal, plan):
        name = titles.get(q.quiz, q.quiz)
        events.append([f"UID:{uid('q', q.quiz, q.session)}", f"DTSTAMP:{stamp}",
                       f"DTSTART:{q.closes:%Y%m%dT%H%M00}", f"DTEND:{q.closes:%Y%m%dT%H%M00}",
                       f"SUMMARY:{_esc(f'{plan.course} · Quiz : {name} (fermeture)')}",
                       f"DESCRIPTION:{_esc('Ouvert à partir du ' + PL.date_short_fr(q.opens.date()))}"])
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//examgen//echeancier//FR", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{_esc(plan.title or plan.course)}"]
    for e in events:
        lines += ["BEGIN:VEVENT", *e, "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
