"""An échéancier read back from an iCalendar file (.ics): the inverse of ics.py, without any AI.

The file can come from CourseGen (bouton Agenda), or from Google Agenda, Outlook, Apple Calendrier or a school
portal: weekly recurring events are expanded, the events of one course are picked among the others, and

    the weekly schedule   comes from the days and times that come back every week,
    the séances           are the events in order (title, description, room),
    the dates             stay those of the file: a week without class becomes a day off, a class held on another
                          weekday a day swap, of the group (or of the calendar, when it is made from the file).

Nothing is saved here: `read_plan` returns drafts to review, with warnings for what could not be kept.
"""
from __future__ import annotations

import datetime as dt
import html
import io
import re
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Any

from . import planner as PL
from .generate import session_code

MAX_BYTES = 5 * 1024 * 1024
MAX_EVENTS = 20_000        # VEVENTs in a file, and occurrences once expanded
MAX_OCCURRENCES = 1_000    # of one recurring event
MIN_SERIES = 3             # events that look alike before they are listed as a course of their own
OTHER = "autres"
NEW = "new:"               # calendar choice « made from the file »: "new:H27"
_SEASONS = {"A": "Automne", "H": "Hiver", "E": "Été"}


class IcsError(ValueError):
    pass


@dataclass
class Event:
    start: dt.datetime            # local (Québec) time; midnight for an all-day event
    end: dt.datetime              # exclusive
    all_day: bool
    summary: str = ""
    description: str = ""
    location: str = ""
    categories: str = ""

    @property
    def date(self) -> dt.date:
        return self.start.date()

    @property
    def last_date(self) -> dt.date:
        return max(self.date, (self.end - dt.timedelta(seconds=1)).date())

    @property
    def hours(self) -> float:
        return 0.0 if self.all_day else (self.end - self.start).total_seconds() / 3600


# ------------------------------------------------------------------ the file
def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _texts(data: bytes) -> list[str]:
    """The calendars of the file: an .ics, or the .zip of .ics files that Google Agenda exports."""
    if len(data) > MAX_BYTES:
        raise IcsError("Fichier trop gros (5 Mo au plus)")
    if not data.startswith(b"PK\x03\x04"):
        return [_decode(data)]
    out, left = [], MAX_BYTES
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for info in z.infolist():
                if info.is_dir() or not info.filename.lower().endswith(".ics"):
                    continue
                with z.open(info) as f:
                    raw = f.read(left + 1)
                left -= len(raw)
                if left < 0:
                    raise IcsError("Fichier trop gros (5 Mo au plus une fois décompressé)")
                out.append(_decode(raw))
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as exc:
        raise IcsError("Ce .zip est illisible.") from exc
    if not out:
        raise IcsError("Ce .zip ne contient aucun fichier .ics.")
    return out


_LINE_RE = re.compile(r'([A-Za-z0-9-]+)((?:;[^=;:]+=(?:"[^"]*"|[^";:,]*)(?:,(?:"[^"]*"|[^";:,]*))*)*):(.*)', re.S)
_ESC_RE = re.compile(r"\\([nN\\;,])")


def _unescape(v: str) -> str:
    return _ESC_RE.sub(lambda m: "\n" if m.group(1) in "nN" else m.group(1), v)


def _sunday(year: int, month: int, nth: int) -> dt.date:
    first = dt.date(year, month, 1)
    return first + dt.timedelta(days=(6 - first.weekday()) % 7 + 7 * (nth - 1))


def _from_utc(t: dt.datetime) -> dt.datetime:
    """UTC to Québec time (rule since 2007). By hand: Windows has no time zone database for zoneinfo."""
    summer = (dt.datetime.combine(_sunday(t.year, 3, 2), dt.time(7)) <= t
              < dt.datetime.combine(_sunday(t.year, 11, 1), dt.time(6)))
    return t - dt.timedelta(hours=4 if summer else 5)


def _when(value: str) -> tuple[dt.datetime, bool]:
    """(local time, all day). A time with a TZID is taken as written: it is the clock of the class."""
    v = value.strip()
    try:
        if re.fullmatch(r"\d{8}", v):
            return dt.datetime.strptime(v, "%Y%m%d"), True
        m = re.fullmatch(r"(\d{8}T\d{6})(Z?)", v)
        if m:
            t = dt.datetime.strptime(m.group(1), "%Y%m%dT%H%M%S")
            if not 1970 <= t.year <= 2200:
                raise ValueError(v)
            return (_from_utc(t) if m.group(2) else t), False
    except (ValueError, OverflowError):
        pass
    raise IcsError(f"Date illisible : {value[:40]!r}")


_DUR_RE = re.compile(r"\+?P(?:(\d{1,4})W)?(?:(\d{1,4})D)?(?:T(?:(\d{1,4})H)?(?:(\d{1,5})M)?(?:(\d{1,6})S)?)?")


def _duration(v: str) -> dt.timedelta:
    m = _DUR_RE.fullmatch(v.strip().upper())
    w, d, h, mi, s = (int(x or 0) for x in m.groups()) if m else (0,) * 5
    return dt.timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)


def _components(text: str) -> list[dict[str, list[str]]]:
    """The properties of each VEVENT (name -> values); alarms and other nested parts are skipped."""
    text = re.sub(r"\n[ \t]", "", text.replace("\r\n", "\n").replace("\r", "\n"))
    out: list[dict[str, list[str]]] = []
    cur: dict[str, list[str]] | None = None
    nested = 0
    for line in text.split("\n"):
        tag = line.strip().upper()
        if tag == "BEGIN:VEVENT":
            cur, nested = {}, 0
        elif cur is None:
            continue
        elif tag == "END:VEVENT":
            out.append(cur)
            cur = None
            if len(out) > MAX_EVENTS:
                raise IcsError("Ce fichier contient trop d'événements.")
        elif tag.startswith("BEGIN:"):
            nested += 1
        elif tag.startswith("END:"):
            nested = max(0, nested - 1)
        elif not nested and (m := _LINE_RE.fullmatch(line)):
            cur.setdefault(m.group(1).upper(), []).append(m.group(3))
    return out


_ICS_DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _occurrences(start: dt.datetime, rrule: str) -> list[dt.datetime]:
    """The starts of a daily or weekly recurring event. Other frequencies (a birthday) give the first one only."""
    rule = dict(p.upper().split("=", 1) for p in rrule.split(";") if "=" in p)
    freq = rule.get("FREQ")

    def number(key: str, default: int) -> int:
        v = rule.get(key, "")
        return max(1, int(v)) if re.fullmatch(r"\d{1,6}", v) else default

    if freq not in {"DAILY", "WEEKLY"}:
        return [start]
    step, count = number("INTERVAL", 1), min(number("COUNT", MAX_OCCURRENCES), MAX_OCCURRENCES)
    until = dt.datetime.max
    if rule.get("UNTIL"):
        until, whole = _when(rule["UNTIL"])
        if whole:
            until += dt.timedelta(hours=23, minutes=59)
    days = {_ICS_DAYS.index(d) for d in rule.get("BYDAY", "").split(",") if d in _ICS_DAYS}
    if freq == "WEEKLY":
        days = days or {start.weekday()}
        monday = start - dt.timedelta(days=start.weekday())
        offsets = sorted(days)
    out: list[dt.datetime] = []
    for i in range(MAX_OCCURRENCES * 7):
        if freq == "WEEKLY":
            batch = [monday + dt.timedelta(days=7 * step * i + o) for o in offsets]
        else:
            t = start + dt.timedelta(days=step * i)
            batch = [t] if not days or t.weekday() in days else []
        for t in batch:
            if t < start:
                continue
            if t > until or len(out) >= count or t.year > 2200:
                return out
            out.append(t)
    return out


def parse(data: bytes) -> list[Event]:
    """Every event of the file, recurring ones expanded, cancelled ones left out, in order."""
    out: list[Event] = []
    texts = _texts(data)
    if not any("BEGIN:VCALENDAR" in t.upper() for t in texts):
        raise IcsError("Ce n'est pas un fichier de calendrier (.ics).")
    for text in texts:
        comps = _components(text)
        moved: dict[str, set[dt.datetime]] = {}   # occurrences replaced by an event of their own
        for c in comps:
            if c.get("RECURRENCE-ID"):
                try:
                    moved.setdefault(c.get("UID", [""])[0], set()).add(_when(c["RECURRENCE-ID"][0])[0])
                except IcsError:
                    pass
        for c in comps:
            get = lambda k: _unescape(c[k][0]).strip() if c.get(k) else ""  # noqa: E731, B023
            if get("STATUS").upper() == "CANCELLED" or not c.get("DTSTART"):
                continue
            try:
                start, all_day = _when(c["DTSTART"][0])
                if c.get("DTEND"):
                    length = _when(c["DTEND"][0])[0] - start
                elif c.get("DURATION"):
                    length = _duration(c["DURATION"][0])
                else:
                    length = dt.timedelta(days=1 if all_day else 0)
                starts = [start]
                if c.get("RRULE") and not c.get("RECURRENCE-ID"):
                    starts = _occurrences(start, c["RRULE"][0])
                extra = [_when(v)[0] for line in c.get("RDATE", []) for v in line.split(",") if "/" not in v]
                skip = {_when(v)[0] for line in c.get("EXDATE", []) for v in line.split(",") if v.strip()}
            except (IcsError, OverflowError):
                continue   # one unreadable event must not stop the others
            if not c.get("RECURRENCE-ID"):
                skip |= moved.get(c.get("UID", [""])[0], set())
            length = max(length, dt.timedelta(days=1) if all_day else dt.timedelta(0))
            base = Event(start, start, all_day, re.sub(r"\s+", " ", get("SUMMARY")[:500]), _plain(get("DESCRIPTION")[:20_000]),
                         re.sub(r"\s+", " ", get("LOCATION")[:200]), _unescape(" ".join(c.get("CATEGORIES", []))[:500]))
            for t in sorted({*starts, *extra} - skip):
                out.append(replace(base, start=t, end=t + length))
            if len(out) > MAX_EVENTS:
                raise IcsError("Ce fichier contient trop d'événements.")
    if not out:
        raise IcsError("Aucun événement dans ce fichier.")
    return sorted(out, key=lambda e: (e.start, e.end))


def _plain(s: str) -> str:
    """A description without the HTML that Google Agenda and Outlook put in it."""
    if re.search(r"<(br|p|div|ul|ol|li|b|i|u|a|span|html)\b", s, re.I):
        s = re.sub(r"(?i)<li[^>]*>", "\n• ", s)
        s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|ul|ol|h\d)>", "\n", s)
        s = html.unescape(re.sub(r"<[^<>]*>", "", s))
    return s.replace("\xa0", " ").strip()


# ------------------------------------------------------------------ which course an event is about
_OWN_RE = re.compile(r"(?P<code>.+?) · (?:(?P<kind>Théo|Labo) \d+|(?P<final>Examen final)) : (?P<title>.*)")
_OWN_DUE_RE = re.compile(r"(?P<code>.+?) · À remettre : (?P<what>.*)")
_OWN_QUIZ_RE = re.compile(r"(?P<code>.+?) · Quiz : .* \(fermeture\)")
_CODE_RE = re.compile(r"\b\d{3}[- ]?[A-Z0-9]{3}[- ]?[A-Z0-9]{2}\b", re.I)
_OWN_GROUP_RE = re.compile(r"\(gr\. ([^)/]{1,40})\) · semaine \d")
_GROUP_RE = re.compile(r"\bgr(?:oupe\b|p?\b\.?)\s*[:#]?\s*(\d{1,5}[A-Za-z]?)\b", re.I)
_LAB_RE = re.compile(r"\blab(?:os?|oratoires?)?\b", re.I)
_KIND_WORDS_RE = re.compile(r"\b(?:th[ée]o(?:rie)?|labo?s?|laboratoires?|cours|s[ée]ances?|le[çc]ons?|groupe|gr)\b\.?", re.I)
_SEP_RE = re.compile(r"\s+[-–—|·]\s+|\s*:\s+")
_HOLIDAY_RE = re.compile(r"\s*(?:cong[ée]|(?:jour(?:n[ée]e)? )?f[ée]ri[ée]|f[êe]te\b|rel[âa]che|pas de cours|aucun cours|suspension|"
                         r"semaine (?:de lecture|de relâche|de mise à jour|d.encadrement)|"
                         r"journ[ée]e (?:p[ée]dagogique|d.encadrement|de mise à jour|institutionnelle)|action de gr[âa]ce|holiday)", re.I)
_FINAL_RE = re.compile(r"\s*(?:examen final|[ée]preuve finale|final exam)\b", re.I)
_DUE_RE = re.compile(r"\s*(?:à remettre|(?:date (?:limite )?de )?remise|date limite|[ée]ch[ée]ance)\b\s*(?:d[eu]s?\b|de la\b)?\s*:?\s*", re.I)
_SWAP_RE = re.compile(r"\bhoraire (?:du |de |d.un )?(" + "|".join(PL.WEEKDAYS) + r")\b", re.I)
_EXAM_NUM_RE = re.compile(r"\s*(?:examen|intra|exam)\s*(?:partiel\s*)?(?:n[°o]\s*)?(\d)\b", re.I)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in s if not unicodedata.combining(c)))


def _own(e: Event) -> re.Match[str] | None:
    return _OWN_RE.fullmatch(e.summary) or _OWN_DUE_RE.fullmatch(e.summary) or _OWN_QUIZ_RE.fullmatch(e.summary)


def _is_holiday(e: Event) -> bool:
    return e.all_day and not _own(e) and bool(_HOLIDAY_RE.match(e.summary))


def _group_of(e: Event) -> str:
    m = _OWN_GROUP_RE.search(e.description) or _GROUP_RE.search(e.summary) or _GROUP_RE.search(e.description)
    return m.group(1) if m else ""


@dataclass
class Series:
    """The events of one course and group in the file, or everything that looks like no course (OTHER)."""
    key: str
    label: str
    code: str = ""
    group: str = ""
    events: list[Event] = field(default_factory=list)


def find_series(events: list[Event]) -> list[Series]:
    """The courses of the file: by course code, else by the common part of the titles. Largest first, « autres » last."""
    found: dict[str, Series] = {}
    loose: list[Event] = []   # hand-ins and quizzes of CourseGen do not name their group
    for e in events:
        if _is_holiday(e):
            continue
        own = _own(e)
        m = _CODE_RE.search(e.summary) or _CODE_RE.search(e.categories) or _CODE_RE.search(e.description)
        code = own.group("code").strip() if own else m.group(0).upper().replace(" ", "-") if m else ""
        group = _group_of(e)
        if own and not _OWN_RE.fullmatch(e.summary):
            loose.append(e)
            continue
        if code:
            label = code
        else:
            stem = _SEP_RE.split(re.sub(r"\([^)]*\)", " ", e.summary))[0]
            label = re.sub(r"\s+", " ", _KIND_WORDS_RE.sub(" ", re.sub(r"\d+$", "", stem.strip()))).strip(" -–:.,#")
        key = f"{_norm(label)}|{_norm(group)}" if label else OTHER
        s = found.setdefault(key, Series(key, label + (f" (gr. {group})" if group else ""), code, group))
        s.events.append(e)
    for e in loose:
        code = _norm(_own(e).group("code"))  # type: ignore[union-attr]
        same = [s for s in found.values() if _norm(s.code) == code]
        for s in same:
            s.events.append(e)
        if not same:
            found.setdefault(OTHER, Series(OTHER, "")).events.append(e)
    big = [s for s in found.values() if s.key != OTHER and (len(s.events) >= MIN_SERIES or s.code)]
    keys = {s.key for s in big}
    rest = [e for s in found.values() if s.key not in keys for e in s.events]
    big.sort(key=lambda s: -len(s.events))
    if rest:
        big.append(Series(OTHER, "Autres événements" if big else "Tous les événements", events=rest))
    for s in big:
        s.events.sort(key=lambda e: (e.start, e.end))
    return big


def default_series(series: list[Series], names: list[str]) -> list[str]:
    """The course of the file that is the chosen one (its code, printed code or title), else the largest."""
    wanted = [n for n in (_norm(x) for x in names if x) if len(n) >= 3]
    match = [s for s in series if s.code and _norm(s.code) in wanted] or [
        s for s in series if s.key != OTHER and not s.code and any(n == _norm(s.label) or len(n) >= 6 and n in _norm(s.label) for n in wanted)]
    if match:   # one group per échéancier; events that name no group go with the first
        first = match[0]
        return [first.key] + [s.key for s in match[1:] if not s.group and first.group]
    return [series[0].key] if series else []


# ------------------------------------------------------------------ what an event says
@dataclass
class _Class:
    """One period taught: its session, and where the file puts it."""
    event: Event
    session: PL.Session
    date: dt.date
    swap: int | None = None       # weekday whose schedule this day runs, when the event says so


def _list_lines(desc: str) -> list[str]:
    return [re.sub(r"\s+", " ", x).strip() for x in desc.split("\n")]


def _own_session(e: Event, m: re.Match[str]) -> PL.Session:
    """An event written by ics.plan_ics, read back."""
    kind = "final" if m.group("final") else "labo" if m.group("kind") == "Labo" else "theorie"
    title = m.group("title").strip()
    topics: list[str] = []
    due: list[str] = []
    notes: list[str] = []
    skipping = False    # « Matière : » and « Pour l'enseignant : » are derived from the rest of the échéancier
    for line in _list_lines(e.description):
        if not line:
            skipping = False
        elif skipping or re.search(r"· semaine \d+(?: ·.*)?$", line) or re.search(r" : https?://\S+$", line):
            continue
        elif line in {"Matière :", "Pour l'enseignant :"}:
            skipping = True
        elif line.startswith("• "):
            topics.append(line[2:].strip())
        elif line.startswith("À remettre : "):
            due += [x.strip() for x in line[len("À remettre : "):].split(" ; ") if x.strip()]
        elif line != title:
            notes.append(line)
    activity = "" if title in {*PL.KINDS.values(), *topics[:1]} else title
    return PL.Session(kind=kind, topics=topics, activity=activity, due=due, note=" ".join(notes))


def _session(e: Event, shared: Counter[str], shared_lines: Counter[str], strip: list[str]) -> PL.Session:
    """The séance an event of any other agenda describes. What comes back every week (the course's name, the room
    or the link of the class) says nothing about this one."""
    title = _GROUP_RE.sub(" ", _CODE_RE.sub(" ", e.summary))
    parts = [p.strip(" -–—:|·()") for p in _SEP_RE.split(title)]
    full = _norm(e.summary)
    known = {_norm(x) for x in strip if x}
    while parts and (not parts[0] or _norm(parts[0]) in known or shared[_norm(parts[0])] >= MIN_SERIES
                     or not _KIND_WORDS_RE.sub("", re.sub(r"\d+", "", parts[0])).strip(" .#()-")):
        if len(parts) == 1 and (PL._REVIEW_RE.match(parts[0]) or PL._EXAM_RE.search(parts[0])
                                or re.search(r"\d", parts[0]) and _LAB_RE.search(parts[0])):
            break
        if len(parts) > 1 and re.search(r"\d", parts[0]) and _LAB_RE.search(parts[0]):
            break   # « Labo 3 : pendule » keeps its number
        parts.pop(0)
    # the title as written, from the first part kept
    title = title[title.find(parts[0]):].strip(" -–—:|·") if parts else ""
    title = re.sub(r"\s+", " ", title)
    text = " ".join((e.summary, e.categories, e.location))
    kind = "labo" if _LAB_RE.search(text) and not PL._REVIEW_RE.match(title) else "theorie"
    if _FINAL_RE.match(title):
        kind = "final"
    s = PL.Session(kind=kind)
    if title and not PL._REVIEW_RE.match(title) and (kind == "final" or _LAB_RE.search(title) or any(
            r.search(title) for r in (PL._EXAM_RE, PL._QUIZ_RE, PL._EVAL_RE))):
        s.activity = title[:300]
    elif title:
        s.topics.append(title[:300])
    for line in _list_lines(e.description):
        line = line.lstrip("•*-– ").strip()
        if not line or shared_lines[line] >= MIN_SERIES or re.search(r"https?://|^[-_=.·]*$", line) or _norm(line) in {full, *known}:
            continue
        m = _DUE_RE.match(line)
        if m and line[m.end():].strip():
            s.due.append(line[m.end():].strip()[:300])
        elif line not in s.topics and line != s.activity and len(s.topics) < 15:
            s.topics.append(line[:300])
    return s


# ------------------------------------------------------------------ the weekly schedule
@dataclass
class _Slot:
    """A period of the week: a weekday and a time."""
    day: int
    start: dt.time | None
    end: dt.time | None
    kind_key: str = ""            # all-day events: two a day are told apart by their kind
    by_date: dict[dt.date, list[_Class]] = field(default_factory=dict)

    def add(self, c: _Class) -> None:
        self.by_date.setdefault(c.date, []).append(c)

    def overlaps(self, e: Event) -> bool:
        if e.all_day or self.start is None or self.end is None:
            return e.all_day and self.start is None
        return e.start.time() < self.end and (e.end.time() > self.start or e.end.date() > e.date)

    @property
    def classes(self) -> list[_Class]:
        return [c for cs in self.by_date.values() for c in cs]

    @property
    def kind(self) -> str:
        return "labo" if any(c.session.kind == "labo" for c in self.classes) else "theorie"

    def meeting(self) -> PL.Meeting:
        hours = Counter(round(sum(c.event.hours for c in cs), 2) for cs in self.by_date.values())
        rooms = Counter(c.event.location for c in self.classes if c.event.location)
        return PL.Meeting(self.day, self.kind, min(12.0, hours.most_common(1)[0][0]),
                          rooms.most_common(1)[0][0][:80] if rooms else "", self.start)


def _slots_of_day(day: int, classes: list[_Class]) -> list[_Slot]:
    slots: list[_Slot] = []
    timed = [c for c in classes if not c.event.all_day]
    times = Counter((c.event.start.time(), c.event.end.time()) for c in timed)
    for c in sorted(timed, key=lambda c: (-times[c.event.start.time(), c.event.end.time()], c.event.start)):
        s = next((s for s in slots if s.overlaps(c.event)), None)
        if s is None:
            end = c.event.end.time() if c.event.end.date() == c.date else dt.time(23, 59)
            slots.append(s := _Slot(day, c.event.start.time(), end))
        s.add(c)
    whole = [c for c in classes if c.event.all_day]
    two = max(Counter(c.date for c in whole).values(), default=0) > 1
    for c in whole:
        key = c.session.kind if two else ""
        s = slots[0] if timed else next((s for s in slots if s.kind_key == key), None)
        if s is None:
            slots.append(s := _Slot(day, None, None, key))
        s.add(c)
    return slots


def _merge(classes: list[_Class], kind: str) -> PL.Session:
    """The events of one period as one séance."""
    first = classes[0].session
    if len(classes) == 1:
        return first
    out = replace(first, topics=list(first.topics), due=list(first.due))
    for c in classes[1:]:
        s = c.session
        out.topics += [t for t in s.topics if t not in out.topics]
        out.due += [d for d in s.due if d not in out.due]
        if s.activity and s.activity != out.activity:
            out.activity = " ; ".join(x for x in (out.activity, s.activity) if x)
        if s.note and s.note != out.note:
            out.note = " ".join(x for x in (out.note, s.note) if x)
        if s.kind == "labo" and kind == "labo":
            out.kind = "labo"
    return out


def _dates(ds: list[dt.date]) -> str:
    ds = sorted(set(ds))
    return ", ".join(PL.date_short_fr(d) for d in ds[:6]) + (f" et {len(ds) - 6} autres" if len(ds) > 6 else "")


def _weekly(classes: list[_Class], cal: PL.Calendar | None, warnings: list[str]) -> tuple[list[_Slot], dict[dt.date, int]]:
    """The periods of the week, with their classes, and the days that run another weekday's schedule."""
    swaps: dict[dt.date, int] = {}
    by_day: dict[int, list[_Class]] = {}
    for c in classes:
        known = cal.swap(c.date) if cal else None
        day = known.follows if known else c.swap if c.swap is not None else c.date.weekday()
        if day != c.date.weekday():
            swaps[c.date] = day
        by_day.setdefault(day, []).append(c)
    slots = [s for day in sorted(by_day) for s in _slots_of_day(day, by_day[day])]

    # a period that comes back only once or twice is a class moved to another day, not a period of the week
    most = max(len(s.by_date) for s in slots)
    need = max(2, -(-most // 4)) if most >= 3 else 1
    regular = [s for s in slots if len(s.by_date) >= need]
    odd: dict[dt.date, list[_Class]] = {}
    for s in slots:
        if s not in regular:
            for c in s.classes:
                odd.setdefault(c.date, []).append(c)
    held = {c.date for s in regular for c in s.classes}
    other_time: list[dt.date] = []
    together: list[dt.date] = []
    for date, cs in sorted(odd.items()):
        def score(day: int) -> tuple[int, int, int]:
            mine = [s for s in regular if s.day == day]
            fit = sum(any(s.overlaps(c.event) and (not c.event.all_day or s.kind == c.session.kind) for s in mine) for c in cs)  # noqa: B023
            # the class it replaces: that weekday's nearest date without class
            gap = min((abs(k) for k in range(-14, 15)
                       if (date + dt.timedelta(days=k)).weekday() == day and date + dt.timedelta(days=k) not in held), default=99)  # noqa: B023
            return fit, int(day == date.weekday()), -gap  # noqa: B023
        if date in held:
            day = swaps.get(date, date.weekday())
            together.append(date)
        else:
            day = max(sorted({s.day for s in regular}), key=score)
        mine = sorted((s for s in regular if s.day == day), key=lambda s: s.start or dt.time(0))
        if day != date.weekday():
            swaps[date] = day
        else:
            swaps.pop(date, None)
        for i, c in enumerate(sorted(cs, key=lambda c: c.event.start)):
            s = next((s for s in mine if s.overlaps(c.event) and c.date not in s.by_date), None)
            if s is None:
                if date not in together:
                    other_time.append(date)
                s = mine[min(i, len(mine) - 1)]
            s.add(c)
    if other_time:
        warnings.append(f"Heure différente de l'horaire de la semaine : {_dates(other_time)}. La date est gardée, "
                        "mais la séance s'affiche à l'heure habituelle.")
    if together:
        warnings.append(f"Cours ajouté le même jour qu'un cours habituel : {_dates(together)}. Les deux sont réunis en une séance.")

    # the échéancier holds one period of each kind a day
    out: list[_Slot] = []
    for s in sorted(regular, key=lambda s: (s.day, s.start or dt.time(0))):
        kind = s.kind
        twin = next((o for o in out if o.day == s.day and o.kind == kind), None)
        if twin is None:
            out.append(s)
            continue
        for c in s.classes:
            twin.add(c)
        warnings.append(f"Deux périodes de {PL.KINDS[kind].lower()} le {PL.WEEKDAYS[s.day]} : réunies en une seule.")
    return out, swaps


# ------------------------------------------------------------------ the échéancier
def _runs(days: list[dt.date], label: str) -> list[PL.DayOff]:
    out: list[PL.DayOff] = []
    for d in sorted(days):
        if out and d - (out[-1].end or out[-1].date) == dt.timedelta(days=1):
            out[-1].end = d
        else:
            out.append(PL.DayOff(d, None, label))
    return out


def _sessions_found(events: list[Event], sessions_cfg: dict[str, list[int]] | None) -> dict[str, list[Event]]:
    out: dict[str, list[Event]] = {}
    for e in events:
        out.setdefault(session_code(e.date, sessions_cfg), []).append(e)
    return out


def _covers(cal: PL.Calendar, e: Event) -> bool:
    return cal.start <= e.date <= max(cal.end, cal.finals_end or cal.end + dt.timedelta(days=21))


def _pick_calendar(events: list[Event], calendars: list[PL.Calendar], found: dict[str, list[Event]]) -> str:
    """The calendar the dates belong to: one of the teacher's, else a new one for the latest full session."""
    most = max(len(v) for v in found.values())
    code = max((k for k, v in found.items() if len(v) * 2 >= most), key=lambda k: found[k][0].start)
    mine = found[code]
    best = max(calendars, key=lambda c: sum(_covers(c, e) for e in mine), default=None)
    if best and sum(_covers(best, e) for e in mine) >= 0.8 * len(mine):
        return best.code
    return NEW + code


def read_plan(data: bytes, course: str, *, calendars: list[PL.Calendar] | None = None, calendar: str = "",
              series: list[str] | None = None, names: list[str] | None = None, taken: set[str] | None = None,
              sessions_cfg: dict[str, list[int]] | None = None) -> dict[str, Any]:
    """The échéancier of `course` that the file describes. `calendar` is the code of one of `calendars`, or
    "new:H27" to make one from the file; `series` the keys of the events to take. Both are chosen when empty
    (`names`: how the course can be called in the file). `taken`: names of the course's other échéanciers."""
    calendars = calendars or []
    events = parse(data)
    all_series = find_series(events)
    keys = [s.key for s in all_series]
    chosen = [k for k in series or [] if k in keys] or default_series(all_series, [course, *(names or [])])
    if not chosen:
        raise IcsError("Aucun cours dans ce fichier : il ne contient que des congés.")
    mine = [s for s in all_series if s.key in chosen]
    picked = list({id(e): e for s in mine for e in s.events}.values())
    picked.sort(key=lambda e: (e.start, e.end))
    found = _sessions_found(picked, sessions_cfg)
    by_code = {c.code: c for c in calendars}
    if not (calendar in by_code or calendar.startswith(NEW) and calendar[len(NEW):] in found):
        calendar = _pick_calendar(picked, calendars, found)

    warnings: list[str] = []
    cal = by_code.get(calendar)
    if cal:
        window = [e for e in picked if _covers(cal, e)]
        if not window:
            raise IcsError(f"Aucun événement de ce cours pendant la session {cal.code} "
                           f"({cal.start} au {cal.end}) : choisissez un autre calendrier.")
    else:
        window = found[calendar[len(NEW):]]
    if len(window) < len(picked):
        n = len(picked) - len(window)
        warnings.append(f"{n} événement{'s' if n > 1 else ''} hors de la session laissé{'s' if n > 1 else ''} de côté.")

    group = next((s.group for s in mine if s.group), "")
    strip = [x for s in mine for x in (s.label, s.code) if s.key != OTHER] + [course]
    classes, finals, dues = _read_events(window, strip, warnings, cal)
    if not classes:
        raise IcsError("Aucune séance de cours dans les événements choisis.")

    slots, swaps = _weekly(classes, cal, warnings)
    holidays = [e for e in events if _is_holiday(e)]
    new_cal = None
    if cal is None:
        code = calendar[len(NEW):]
        new_cal = cal = _new_calendar(code, code if code not in by_code else f"{code}-ics", classes, finals, holidays,
                                      {c.date: c.swap for c in classes if c.swap is not None and swaps.get(c.date) == c.swap})
    plan = _build(course, cal, slots, swaps, holidays, finals, dues, group, warnings)
    base = plan.name
    n = 1
    while plan.name in (taken or set()):
        n += 1
        plan.name = f"{base}-{n}"

    options = [{"value": c.code, "label": f"{c.code} · {c.title}" if c.title else c.code} for c in calendars]
    options += [{"value": NEW + k, "label": f"Nouveau calendrier {k}, d'après le fichier"} for k in sorted(found, key=lambda k: found[k][0].start)]
    return {
        "series": [{"key": s.key, "label": s.label, "count": len(s.events), "selected": s.key in chosen,
                    "examples": list(dict.fromkeys(e.summary for e in s.events if e.summary))[:3]} for s in all_series],
        "calendar": calendar, "calendars": options,
        "new_calendar": {"code": new_cal.code, **new_cal.to_dict()} if new_cal else None,
        "plan": {"course": plan.course, "name": plan.name, **plan.to_dict(as_groups=True)},
        "schedule": PL.schedule_payload(cal, plan, session_code(cal.start, sessions_cfg)),
        "warnings": warnings,
    }


def _read_events(window: list[Event], strip: list[str], warnings: list[str],
                 cal: PL.Calendar | None) -> tuple[list[_Class], list[_Class], list[tuple[dt.date, str]]]:
    """The window's events sorted into classes, final exams and hand-ins."""
    shared: Counter[str] = Counter()
    shared_lines: Counter[str] = Counter()
    for e in window:
        if _own(e):
            continue
        shared.update({_norm(p) for p in _SEP_RE.split(_GROUP_RE.sub(" ", _CODE_RE.sub(" ", e.summary))) if _norm(p)})
        shared_lines.update({x.lstrip("•*-– ").strip() for x in _list_lines(e.description)})
    timed = any(e.hours for e in window if not _own(e))
    classes: list[_Class] = []
    finals: list[_Class] = []
    dues: list[tuple[dt.date, str]] = []
    left: list[Event] = []
    for e in window:
        own = _OWN_RE.fullmatch(e.summary)
        if _OWN_QUIZ_RE.fullmatch(e.summary):
            continue   # the closing date follows the quiz, once it is linked again
        if m := _OWN_DUE_RE.fullmatch(e.summary):
            dues.append((e.date, m.group("what").strip()))
            continue
        s = _own_session(e, own) if own else _session(e, shared, shared_lines, strip)
        what = s.activity or (s.topics[0] if s.topics else e.summary)
        if s.kind != "final" and cal and e.date > cal.end and PL._EXAM_RE.search(what):
            s.kind = "final"
        if s.kind == "final":
            s.exam = "final"
            if not own and not (cal and e.date == cal.finals_start and e.last_date == cal.finals_end):
                s.note = " ".join(x for x in (s.note, f"Le {PL.date_short_fr(e.date)}" + (f" à {e.start:%H:%M}" if e.hours else "")
                                              + (f", {e.location}" if e.location else "") + ".") if x)
            finals.append(_Class(e, s, e.date))
            continue
        if not own:
            m = _DUE_RE.match(what)
            if m or (not e.all_day and not e.hours):   # a moment without length is a deadline, not a class
                text = what[m.end():].strip() if m else what
                dues.append((e.date, (text or what)[:300]))
                continue
            if e.all_day and (timed or e.last_date > e.date) or e.hours > 12:
                left.append(e)
                continue
        if m := _EXAM_NUM_RE.match(s.activity):
            s.exam = int(m.group(1)) or None
        sw = _SWAP_RE.search(e.description.split("\n")[-1] if own else f"{e.summary}\n{e.description}")
        swap = PL.weekday_index(sw.group(1).lower()) if sw else None
        classes.append(_Class(e, s, e.date, swap))
    if left:
        warnings.append(f"Événements d'une journée entière laissés de côté : {_dates([e.date for e in left])}.")
    return classes, finals, dues


def _new_calendar(session: str, code: str, classes: list[_Class], finals: list[_Class], holidays: list[Event],
                  swaps: dict[dt.date, int]) -> PL.Calendar:
    """The semester calendar the file gives: first and last class, named holidays, announced day swaps."""
    held = {c.date for c in classes}
    start, end = min(held), max(held)
    offs: list[PL.DayOff] = []
    seen: set[dt.date] = set()
    for h in holidays:
        days = [h.date + dt.timedelta(days=k) for k in range(min(31, (h.last_date - h.date).days + 1))]
        days = [d for d in days if start <= d <= end and d not in held and d not in seen]
        seen.update(days)
        offs += _runs(days, h.summary[:120])
    title = f"{_SEASONS[session[0]]} {start.year}" if session[:1] in _SEASONS else ""
    fs = min((c.event.date for c in finals), default=None)
    fe = max((c.event.last_date for c in finals), default=None)
    return PL.Calendar(code=PL.check_code(code, "Calendrier"), title=title, start=start, end=end,
                       days_off=sorted(offs, key=lambda o: o.date),
                       swaps=[PL.Swap(d, w, f"Horaire du {PL.WEEKDAYS[w]}") for d, w in sorted(swaps.items())],
                       finals_start=fs, finals_end=fe, session=session if code != session else "")


def _build(course: str, cal: PL.Calendar, slots: list[_Slot], swaps: dict[dt.date, int], holidays: list[Event],
           finals: list[_Class], dues: list[tuple[dt.date, str]], group: str, warnings: list[str]) -> PL.CoursePlan:
    """The plan whose dates are those of the classes. What the calendar does not explain goes to the group."""
    meetings = {id(s): s.meeting() for s in slots}
    g = PL.Group(code=group, meetings=[meetings[id(s)] for s in slots])
    known = {s.date: s.follows for s in cal.swaps}
    g.swaps = [PL.Swap(d, w, "" if d in known else f"Horaire du {PL.WEEKDAYS[w]}") for d, w in sorted(swaps.items()) if known.get(d) != w]
    follows = {**known, **swaps}
    last = max(d for s in slots for d in s.by_date)
    sessions: list[PL.Session] = []
    dates: list[dt.date] = []
    none: dict[str, list[dt.date]] = {}
    on_holiday: list[dt.date] = []
    empty = 0
    d = cal.start
    while d <= min(cal.end, last):
        runs = sorted((s for s in slots if s.day == follows.get(d, d.weekday())), key=lambda s: (s.start or dt.time(0), s.kind != "theorie"))
        here = [s for s in runs if d in s.by_date]
        if here and cal.day_off(d):
            on_holiday.append(d)
        if runs and not here and not cal.day_off(d):
            label = next((h.summary[:120] for h in holidays if h.date <= d <= h.last_date), "Pas de cours")
            none.setdefault(label, []).append(d)
        for s in runs if here else []:
            cs = sorted(s.by_date.get(d, []), key=lambda c: c.event.start)
            if not cs:
                empty += 1
                sessions.append(PL.Session())
            else:
                one = _merge(cs, s.kind)
                room = cs[0].event.location
                if room and room != meetings[id(s)].room:
                    one.note = " ".join(x for x in (one.note, f"Local : {room}.") if x)
                sessions.append(one)
            dates.append(d)
        d += dt.timedelta(days=1)
    late = [x for s in slots for x in s.by_date if x > cal.end]
    for s in slots:   # classes after the calendar's last day are kept, at the end of the list
        for x in sorted(x for x in s.by_date if x > cal.end):
            sessions.append(_merge(s.by_date[x], s.kind))
            dates.append(x)
    g.days_off = sorted((o for label, days in none.items() for o in _runs(days, label)), key=lambda o: o.date)
    if late:
        warnings.append(f"Après la fin des cours du calendrier {cal.code} ({PL.date_short_fr(cal.end)}) : {_dates(late)}. "
                        "Prolongez la session dans l'onglet Calendrier pour leur donner une date.")
    if on_holiday:
        warnings.append(f"Cours un jour de congé du calendrier {cal.code} : {_dates(on_holiday)}. La séance passe à la "
                        "période suivante, et celles d'après aussi : corrigez le calendrier ou choisissez-en un nouveau.")
    if empty:
        warnings.append(f"{empty} période{'s' if empty > 1 else ''} sans événement : séance{'s' if empty > 1 else ''} vide{'s' if empty > 1 else ''} à remplir ou à supprimer.")

    for date, text in dues:
        i = next((i for i, x in enumerate(dates) if x >= date), len(dates) - 1)
        due = sessions[i].due
        if not any(_norm(text) == _norm(x) for x in due) and not any(x == date and _norm(text) in map(_norm, s.due) for x, s in zip(dates, sessions)):
            due.append(text if dates[i] == date else f"{text} (le {PL.date_short_fr(date)})")

    sessions += [c.session for c in finals]
    if finals and not cal.finals_start:
        warnings.append(f"Examen final le {_dates([c.date for c in finals])} : ajoutez la période des examens finaux au calendrier {cal.code}.")
    name = re.sub(r"[^A-Za-z0-9_-]+", "", f"{cal.code}-g{group}" if group else cal.code)[:36]
    title = f"Échéancier — {cal.title or cal.code}" + (f" · Groupe {group}" if group else "")
    draft = PL.CoursePlan(course=course, name=name, calendar=cal.code, title=title, groups=[g], sessions=sessions, placement="ordre")
    # through from_dict: the same checks as a plan typed on screen
    return PL.CoursePlan.from_dict(course, name, draft.to_dict(as_groups=True))
