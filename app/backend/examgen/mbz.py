"""Moodle course backup (.mbz) writer: a course with sections, labels, files, pages, assignments and quizzes,
ready for Moodle's « Restaurer » (Administration du cours > Restauration, or a new course from a backup).

The layout follows what Moodle 5.1 writes itself (checked against a backup made by Moodle 5.1 and against Jo's
course backup), without user data: no users, enrolments, grades or attempts. A backup is a gzipped tar of XML
files plus a content-addressed file pool:

    moodle_backup.xml            what the backup holds and the settings it was made with
    course/course.xml            the course (name, format, start date…)
    sections/section_<id>/       one folder per section: section.xml + inforef.xml
    activities/<mod>_<cmid>/     one folder per activity: module.xml, <mod>.xml, inforef.xml, grades.xml…
    questions.xml                question categories and questions (in the course question bank, mod_qbank)
    files.xml + files/ab/<sha1>  every file (lab PDFs, figures of questions)

Ids only need to be unique inside the backup; Moodle gives new ids when it restores. Times are Unix timestamps.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import random
import string
import tarfile
import time
from dataclasses import dataclass, field
from typing import Any, Iterable
from xml.sax.saxutils import escape as _esc
from zoneinfo import ZoneInfo

from .moodle import Rendered

NULL = "$@NULL@$"
MOODLE_VERSION = "2025100600"     # Moodle 5.1, the version of the reference backups
MOODLE_RELEASE = "5.1"
BACKUP_VERSION = "2025100600"
MODULE_VERSION = {"label": "2025100600", "resource": "2025100601", "page": "2025100600", "assign": "2025100600",
                  "quiz": "2025100602", "qbank": "2025100601", "url": "2025100600"}
CONTEXT_MODULE = 70
_EMPTY_SHA1 = hashlib.sha1(b"").hexdigest()


# ------------------------------------------------------------------ tiny XML
def _text(v: Any) -> str:
    if v is None:
        return NULL
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        return f"{v:.7f}"
    return _esc(str(v))


def _attrs(a: dict[str, Any] | None) -> str:
    return "".join(f' {k}="{_esc(str(v), {chr(34): "&quot;"})}"' for k, v in (a or {}).items())


def node(tag: str, value: Any = None, attrs: dict[str, Any] | None = None, depth: int = 0) -> str:
    """One element. value: a scalar (text, None = Moodle's null marker), or a list of child tuples
    (tag, value[, attrs])."""
    pad = "  " * depth
    if isinstance(value, list):
        inner = "".join(node(*c, depth=depth + 1) if len(c) == 3 else node(c[0], c[1], None, depth + 1) for c in value)
        return f"{pad}<{tag}{_attrs(attrs)}>\n{inner}{pad}</{tag}>\n"
    return f"{pad}<{tag}{_attrs(attrs)}>{_text(value)}</{tag}>\n"


def doc(tag: str, value: Any, attrs: dict[str, Any] | None = None) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + node(tag, value, attrs).rstrip("\n")


def _empty(tag: str, *children: str) -> str:
    return doc(tag, [(c, []) for c in children])


# ------------------------------------------------------------------ the model
@dataclass
class FileRec:
    id: int
    contextid: int
    component: str
    filearea: str
    itemid: int
    filename: str
    data: bytes
    mimetype: str
    sortorder: int = 0

    @property
    def sha1(self) -> str:
        return hashlib.sha1(self.data).hexdigest()


@dataclass
class Section:
    id: int
    number: int
    name: str | None
    summary: str = ""
    visible: bool = True
    available_from: int | None = None   # Unix time: hidden behind a date restriction until then
    modules: list["Module"] = field(default_factory=list)


@dataclass
class Module:
    id: int                       # course module id
    modname: str
    instance: int
    contextid: int
    section: Section
    title: str
    body: list[tuple]             # children of <modname id=…> in <modname>.xml
    visible: bool = True
    visibleoncoursepage: bool = True
    showdescription: bool = False
    files: list[FileRec] = field(default_factory=list)
    grade_item: dict[str, Any] | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    categories: list[int] = field(default_factory=list)   # question categories this module refers to


@dataclass
class QCategory:
    id: int
    name: str
    parent: int
    info: str = ""
    sortorder: int = 999
    entries: list[tuple[int, int, Rendered, float]] = field(default_factory=list)  # (entry id, question id, q, mark)


class MbzError(ValueError):
    pass


def _mime(name: str) -> str:
    n = name.lower()
    for ext, m in ((".pdf", "application/pdf"), (".png", "image/png"), (".jpg", "image/jpeg"), (".jpeg", "image/jpeg"),
                   (".svg", "image/svg+xml"), (".gif", "image/gif"), (".zip", "application/zip"),
                   (".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                   (".tex", "text/plain"), (".txt", "text/plain"), (".ics", "text/calendar")):
        if n.endswith(ext):
            return m
    return "application/octet-stream"


class CourseBackup:
    """Build a course, then `write()` it as an .mbz."""

    def __init__(self, fullname: str, shortname: str, start: dt.datetime | dt.date, end: dt.datetime | dt.date | None = None,
                 *, summary: str = "", idnumber: str = "", course_format: str = "topics", lang: str = "fr",
                 timezone: str = "America/Toronto", bank_name: str = ""):
        self.tz = ZoneInfo(timezone)
        self.fullname = fullname.strip() or shortname
        self.shortname = shortname.strip() or fullname[:100]
        self.idnumber = idnumber
        self.summary = summary
        self.format = course_format
        self.lang = lang
        self.start = self.ts(start)
        self.end = self.ts(end) if end else 0
        self.now = int(time.time())
        self._id = 100
        self.course_id = self.new_id()
        self.course_context = self.new_id()
        self.sections: list[Section] = []
        self.files: list[FileRec] = []
        self.course_events: list[dict[str, Any]] = []
        self.grade_category = self.new_id()
        self.course_grade_item = self.new_id()
        self.categories: list[QCategory] = []
        self._rng = random.Random(f"{shortname}|{self.start}")
        self.section(None)            # section 0, the course's general section
        self.bank: Module | None = None
        self.bank_name = bank_name or f"Banque de questions du cours {self.fullname}"
        self._bank_default: QCategory | None = None
        self._bank_top: QCategory | None = None

    # ids and times
    def new_id(self) -> int:
        self._id += 1
        return self._id

    def ts(self, v: dt.datetime | dt.date | int | None) -> int:
        """Local date or time (the school's time zone) -> Unix time. A date means midnight."""
        if v is None:
            return 0
        if isinstance(v, int):
            return v
        if not isinstance(v, dt.datetime):
            v = dt.datetime.combine(v, dt.time(0, 0))
        if v.tzinfo is None:
            v = v.replace(tzinfo=self.tz)
        return int(v.timestamp())

    def _stamp(self) -> str:
        t = time.strftime("%y%m%d%H%M%S", time.gmtime(self.now))
        return f"examgen+{t}+" + "".join(self._rng.choice(string.ascii_letters + string.digits) for _ in range(6))

    # sections
    def section(self, name: str | None, summary: str = "", *, visible: bool = True,
                available_from: dt.datetime | dt.date | int | None = None) -> Section:
        s = Section(self.new_id(), len(self.sections), name, summary, visible,
                    self.ts(available_from) if available_from is not None else None)
        self.sections.append(s)
        return s

    @property
    def general(self) -> Section:
        return self.sections[0]

    def _module(self, sec: Section, modname: str, title: str, body: list[tuple], **kw: Any) -> Module:
        m = Module(self.new_id(), modname, self.new_id(), self.new_id(), sec, title, body, **kw)
        sec.modules.append(m)
        return m

    def _file(self, m: Module, component: str, filearea: str, name: str, data: bytes, itemid: int = 0,
              sortorder: int = 0) -> FileRec:
        f = FileRec(self.new_id(), m.contextid, component, filearea, itemid, name, data, _mime(name), sortorder)
        m.files.append(f)
        self.files.append(f)
        return f

    # activities
    def label(self, sec: Section, name: str, html: str, *, visible: bool = True) -> Module:
        return self._module(sec, "label", name, [("name", name[:255]), ("intro", html), ("introformat", 1),
                                                 ("timemodified", self.now)], visible=visible)

    def page(self, sec: Section, name: str, html: str, *, intro: str = "", visible: bool = True) -> Module:
        return self._module(sec, "page", name, [
            ("name", name), ("intro", intro), ("introformat", 1), ("content", html), ("contentformat", 1),
            ("legacyfiles", 0), ("legacyfileslast", None), ("display", 5),
            ("displayoptions", 'a:2:{s:10:"printintro";i:0;s:17:"printlastmodified";i:1;}'),
            ("revision", 1), ("timemodified", self.now)], visible=visible, showdescription=bool(intro))

    def resource(self, sec: Section, name: str, filename: str, data: bytes, *, intro: str = "",
                 visible: bool = True, embed: bool = False) -> Module:
        """A file students open from the course page (a lab PDF, the échéancier…). `embed`: shown inside the
        course page (a simulation's HTML page or its video) instead of downloaded."""
        m = self._module(sec, "resource", name, [
            ("name", name), ("intro", intro), ("introformat", 1), ("tobemigrated", 0), ("legacyfiles", 0),
            ("legacyfileslast", None), ("display", 1 if embed else 0),
            ("displayoptions", 'a:2:{s:10:"printintro";i:1;s:12:"showsize";i:1;}' if intro else
                               'a:1:{s:10:"printintro";i:0;}'),
            ("filterfiles", 0), ("revision", 1), ("timemodified", self.now)],
            visible=visible, showdescription=bool(intro))
        self._file(m, "mod_resource", "content", filename, data, sortorder=1)
        return m

    def assign(self, sec: Section, name: str, intro: str, *, opens: int = 0, due: int = 0, cutoff: int = 0,
               grade: float = 100, max_files: int = 1, filetypes: str = "", online_text: bool = False,
               visible: bool = True) -> Module:
        """An assignment (« devoir ») with a file drop box and a due date."""
        cfg = [("onlinetext", "assignsubmission", "enabled", int(online_text)),
               ("file", "assignsubmission", "enabled", 1),
               ("file", "assignsubmission", "maxfilesubmissions", max_files),
               ("file", "assignsubmission", "maxsubmissionsizebytes", 0),
               ("file", "assignsubmission", "filetypeslist", filetypes),
               ("comments", "assignsubmission", "enabled", 1),
               ("comments", "assignfeedback", "enabled", 1),
               ("editpdf", "assignfeedback", "enabled", 1),
               ("offline", "assignfeedback", "enabled", 0),
               ("file", "assignfeedback", "enabled", 0)]
        body = [("name", name), ("intro", intro), ("introformat", 1), ("alwaysshowdescription", 1),
                ("submissiondrafts", 0), ("sendnotifications", 0), ("sendlatenotifications", 0),
                ("sendstudentnotifications", 1), ("duedate", due), ("cutoffdate", cutoff), ("gradingduedate", 0),
                ("allowsubmissionsfromdate", opens), ("grade", _num(grade)), ("timemodified", self.now),
                ("completionsubmit", 1), ("requiresubmissionstatement", 0), ("teamsubmission", 0),
                ("requireallteammemberssubmit", 0), ("teamsubmissiongroupingid", 0), ("blindmarking", 0),
                ("hidegrader", 0), ("revealidentities", 0), ("attemptreopenmethod", "untilpass"), ("maxattempts", -1),
                ("markingworkflow", 0), ("markingallocation", 0), ("markinganonymous", 0),
                ("preventsubmissionnotingroup", 0), ("activity", ""), ("activityformat", 1), ("timelimit", 0),
                ("submissionattachments", 0), ("gradepenalty", 0), ("userflags", []), ("submissions", []),
                ("grades", []),
                ("plugin_configs", [("plugin_config", [("plugin", p), ("subtype", st), ("name", n), ("value", v)],
                                     {"id": self.new_id()}) for p, st, n, v in cfg]),
                ("overrides", [])]
        m = self._module(sec, "assign", name, body, visible=visible, showdescription=True)
        m.grade_item = {"name": name, "max": grade}
        if due:
            m.events.append({"name": name, "eventtype": "due", "time": due})
        return m

    # questions
    def _ensure_bank(self) -> None:
        if self.bank:
            return
        self.bank = self._module(self.general, "qbank", self.bank_name, [
            ("name", self.bank_name), ("timecreated", self.now), ("timemodified", 0), ("intro", None),
            ("introformat", 0), ("type", "standard")], visible=False, visibleoncoursepage=False)
        self._bank_top = QCategory(self.new_id(), "top", 0, sortorder=0)
        self._bank_default = QCategory(self.new_id(), f"Défaut pour {self.bank_name}"[:255], self._bank_top.id,
                                       f"La catégorie par défaut pour les questions partagées dans le contexte "
                                       f"« {self.bank_name} ».")
        self.categories += [self._bank_top, self._bank_default]

    def question_category(self, name: str, info: str = "", parent: QCategory | None = None) -> QCategory:
        self._ensure_bank()
        c = QCategory(self.new_id(), name[:255], (parent or self._bank_top).id, info)  # type: ignore[union-attr]
        self.categories.append(c)
        return c

    def quiz(self, sec: Section, name: str, intro: str, questions: list[tuple[Rendered, float]], *,
             opens: int = 0, closes: int = 0, grade: float | None = None, category: QCategory | None = None,
             attempts: int = 1, behaviour: str = "interactive", visible: bool = True) -> Module:
        """A quiz whose questions live in the course question bank (one category per quiz)."""
        self._ensure_bank()
        cat = category or self.question_category(name)
        slots = []
        for r, mark in questions:
            entry, qid = self.new_id(), self.new_id()
            cat.entries.append((entry, qid, r, float(mark)))
            for fname, data in r.files.items():
                f = FileRec(self.new_id(), self.bank.contextid, "question", "questiontext", qid, fname, data,  # type: ignore[union-attr]
                            _mime(fname))
                self.files.append(f)
                if f"@@PLUGINFILE@@/{fname}" in (r.feedback or ""):
                    self.files.append(FileRec(self.new_id(), f.contextid, "question", "generalfeedback", qid, fname,
                                              data, f.mimetype))
            slots.append((entry, float(mark)))
        total = sum(m for _, m in slots)
        grade = total if grade is None else grade
        quiz_id = self.new_id()
        instances = []
        for k, (entry, mark) in enumerate(slots, start=1):
            instances.append(("question_instance", [
                ("quizid", quiz_id), ("slot", k), ("page", k), ("displaynumber", None), ("requireprevious", 0),
                ("maxmark", mark), ("quizgradeitemid", None),
                ("question_reference", [("usingcontextid", "__CTX__"), ("component", "mod_quiz"),
                                        ("questionarea", "slot"), ("questionbankentryid", entry),
                                        ("version", None)], {"id": self.new_id()})], {"id": self.new_id()}))
        review = 69904
        body = [("name", name), ("intro", intro), ("introformat", 1), ("timeopen", opens), ("timeclose", closes),
                ("timelimit", 0), ("overduehandling", "autosubmit"), ("graceperiod", 0),
                ("preferredbehaviour", behaviour), ("canredoquestions", 0), ("attempts_number", attempts),
                ("attemptonlast", 0), ("grademethod", 1), ("decimalpoints", 2), ("questiondecimalpoints", -1),
                ("reviewattempt", review), ("reviewcorrectness", review), ("reviewmaxmarks", review),
                ("reviewmarks", review), ("reviewspecificfeedback", review), ("reviewgeneralfeedback", review),
                ("reviewrightanswer", review), ("reviewoverallfeedback", 4368), ("questionsperpage", 1),
                ("navmethod", "free"), ("shuffleanswers", 1), ("sumgrades", f"{total:.5f}"),
                ("grade", f"{grade:.5f}"), ("timecreated", self.now), ("timemodified", self.now), ("password", ""),
                ("subnet", ""), ("browsersecurity", "-"), ("delay1", 0), ("delay2", 0), ("showuserpicture", 0),
                ("showblocks", 0), ("completionattemptsexhausted", 0), ("completionminattempts", 0),
                ("allowofflineattempts", 0), ("precreateattempts", None), ("subplugin_quizaccess_seb_quiz", []),
                ("quiz_grade_items", []), ("question_instances", instances),
                ("sections", [("section", [("firstslot", 1), ("heading", ""), ("shufflequestions", 0)],
                               {"id": self.new_id()})] if slots else []),
                ("feedbacks", [("feedback", [("feedbacktext", ""), ("feedbacktextformat", 1), ("mingrade", "0.00000"),
                                             ("maxgrade", f"{grade + 1:.5f}")], {"id": self.new_id()})]),
                ("overrides", []), ("grades", []), ("attempts", [])]
        m = self._module(sec, "quiz", name, body, visible=visible, showdescription=True)
        m.instance = quiz_id
        m.grade_item = {"name": name, "max": grade}
        m.categories = [self._bank_top.id, cat.id]  # type: ignore[union-attr]
        if opens:
            m.events.append({"name": f"{name} (ouverture)", "eventtype": "open", "time": opens})
        if closes:
            m.events.append({"name": f"{name} (fermeture)", "eventtype": "close", "time": closes})
        return m

    def course_event(self, name: str, description: str, start: int, duration: int = 0) -> None:
        """An event in the course calendar (an exam, a hand-in without a Moodle assignment…)."""
        self.course_events.append({"name": name, "description": description, "time": start, "duration": duration})

    # ------------------------------------------------------------------ writing
    def modules(self) -> Iterable[Module]:
        for s in self.sections:
            yield from s.modules

    def write(self, out: io.BufferedIOBase | None = None, filename: str = "course.mbz") -> bytes:
        files = self._render(filename)
        buf = io.BytesIO()
        names = sorted(files)
        dirs = sorted({"/".join(n.split("/")[:i]) + "/" for n in names for i in range(1, n.count("/") + 1)})
        index = [f"Moodle archive file index. Count: {len(dirs) + len(names)}"]
        index += [f"{d}\td\t0\t?" for d in dirs]
        index += [f"{n}\tf\t{len(files[n])}\t{self.now}" for n in names]
        files[".ARCHIVE_INDEX"] = ("\n".join(index) + "\n").encode()
        with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.PAX_FORMAT) as tar:
            for d in dirs:
                ti = tarfile.TarInfo(d.rstrip("/"))
                ti.type, ti.mode, ti.mtime = tarfile.DIRTYPE, 0o755, self.now
                tar.addfile(ti)
            for n in [".ARCHIVE_INDEX", *names]:
                data = files[n]
                ti = tarfile.TarInfo(n)
                ti.size, ti.mode, ti.mtime = len(data), 0o644, self.now
                tar.addfile(ti, io.BytesIO(data))
        b = buf.getvalue()
        if out is not None:
            out.write(b)
        return b

    def _render(self, filename: str) -> dict[str, bytes]:
        out: dict[str, str | bytes] = {}
        mods = list(self.modules())
        # --- activities
        for m in mods:
            d = f"activities/{m.modname}_{m.id}"
            body = _replace_ctx(m.body, m.contextid)
            out[f"{d}/module.xml"] = doc("module", [
                ("modulename", m.modname), ("sectionid", m.section.id), ("sectionnumber", m.section.number),
                ("idnumber", ""), ("added", self.now), ("score", 0), ("indent", 0), ("visible", int(m.visible)),
                ("visibleoncoursepage", int(m.visibleoncoursepage)), ("visibleold", int(m.visible)),
                ("groupmode", 0), ("groupingid", 0), ("completion", 0), ("completiongradeitemnumber", None),
                ("completionpassgrade", 0), ("completionview", 0), ("completionexpected", 0),
                ("availability", None), ("showdescription", int(m.showdescription)), ("downloadcontent", 1),
                ("lang", None), ("enableaitools", None), ("enabledaiactions", None), ("tags", [])],
                {"id": m.id, "version": MODULE_VERSION.get(m.modname, "2025100600")})
            out[f"{d}/{m.modname}.xml"] = doc("activity", [(m.modname, body, {"id": m.instance})],
                                              {"id": m.instance, "moduleid": m.id, "modulename": m.modname,
                                               "contextid": m.contextid})
            ref: list[tuple] = []
            if m.files:
                ref.append(("fileref", [("file", [("id", f.id)]) for f in self._with_dirs(m.files)]))
            gi = None
            if m.grade_item:
                gi = self.new_id()
                ref.append(("grade_itemref", [("grade_item", [("id", gi)])]))
            if m.modname == "qbank":
                ref.append(("question_categoryref", [("question_category", [("id", c.id)]) for c in self.categories]))
            elif m.categories:
                ref.append(("question_categoryref", [("question_category", [("id", c)]) for c in m.categories]))
            out[f"{d}/inforef.xml"] = doc("inforef", ref)
            items = []
            if m.grade_item:
                items.append(("grade_item", _grade_item(self, m.grade_item["name"], "mod", m.modname, m.instance, 0,
                                                        m.grade_item["max"], self.grade_category), {"id": gi}))
            out[f"{d}/grades.xml"] = doc("activity_gradebook", [("grade_items", items), ("grade_letters", [])])
            out[f"{d}/grade_history.xml"] = doc("grade_history", [("grade_grades", [])])
            out[f"{d}/calendar.xml"] = doc("events", [("event", _event(self, e["name"], "", m.modname, m.instance,
                                                                        e["eventtype"], e["time"]), {"id": self.new_id()})
                                                      for e in m.events])
            out[f"{d}/roles.xml"] = _empty("roles", "role_overrides", "role_assignments")
            out[f"{d}/filters.xml"] = _empty("filters", "filter_actives", "filter_configs")
            out[f"{d}/competencies.xml"] = _empty("course_module_competencies", "competencies")
            out[f"{d}/comments.xml"] = doc("comments", [])
            out[f"{d}/completion.xml"] = _empty("completions", "completionviews")
            out[f"{d}/xapistate.xml"] = doc("states", [])
            if m.modname == "assign":
                out[f"{d}/grading.xml"] = doc("areas", [])
        # --- sections
        for s in self.sections:
            d = f"sections/section_{s.id}"
            avail = None
            if s.available_from:
                avail = ('{"op":"&","c":[{"type":"date","d":">=","t":%d}],"showc":[true]}' % s.available_from)
            out[f"{d}/section.xml"] = doc("section", [
                ("number", s.number), ("name", s.name), ("summary", s.summary), ("summaryformat", 1),
                ("sequence", ",".join(str(m.id) for m in s.modules)), ("visible", int(s.visible)),
                ("availabilityjson", avail), ("component", None), ("itemid", None), ("timemodified", self.now)],
                {"id": s.id})
            out[f"{d}/inforef.xml"] = doc("inforef", [])
        # --- course
        out["course/course.xml"] = doc("course", [
            ("shortname", self.shortname), ("fullname", self.fullname), ("idnumber", self.idnumber),
            ("summary", self.summary), ("summaryformat", 1), ("format", self.format), ("showgrades", 1),
            ("newsitems", 0), ("startdate", self.start), ("enddate", self.end), ("marker", 0), ("maxbytes", 0),
            ("legacyfiles", 0), ("showreports", 0), ("visible", 0), ("groupmode", 0), ("groupmodeforce", 0),
            ("defaultgroupingid", 0), ("lang", self.lang), ("theme", ""), ("timecreated", self.now),
            ("timemodified", self.now), ("requested", 0), ("showactivitydates", 1), ("showcompletionconditions", 1),
            ("pdfexportfont", None), ("enablecompletion", 1), ("completionnotify", 0), ("enableaitools", None),
            ("category", [("name", "Divers"), ("description", None)], {"id": 1}), ("tags", []), ("customfields", []),
            ("courseformatoptions", [
                ("courseformatoption", [("format", self.format), ("sectionid", 0), ("name", "hiddensections"),
                                        ("value", 1)]),
                ("courseformatoption", [("format", self.format), ("sectionid", 0), ("name", "coursedisplay"),
                                        ("value", 0)])])],
            {"id": self.course_id, "contextid": self.course_context})
        out["course/inforef.xml"] = doc("inforef", [])
        out["course/roles.xml"] = _empty("roles", "role_overrides", "role_assignments")
        out["course/enrolments.xml"] = _empty("enrolments", "enrols")
        out["course/calendar.xml"] = doc("events", [
            ("event", _event(self, e["name"], e["description"], "", 0, "course", e["time"], e["duration"]),
             {"id": self.new_id()}) for e in self.course_events])
        out["course/comments.xml"] = doc("comments", [])
        out["course/competencies.xml"] = _empty("course_competencies", "competencies", "user_competencies")
        out["course/completiondefaults.xml"] = doc("course_completion_defaults", [])
        out["course/contentbank.xml"] = doc("contents", [])
        out["course/filters.xml"] = _empty("filters", "filter_actives", "filter_configs")
        # --- root files
        out["questions.xml"] = self._questions_xml()
        out["files.xml"] = doc("files", [("file", _file_xml(f, self.now), {"id": f.id}) for f in self._with_dirs(self.files)])
        for f in self.files:
            out[f"files/{f.sha1[:2]}/{f.sha1}"] = f.data
        out[f"files/{_EMPTY_SHA1[:2]}/{_EMPTY_SHA1}"] = b""
        out["gradebook.xml"] = doc("gradebook", [
            ("attributes", []),
            ("grade_categories", [("grade_category", [
                ("parent", None), ("depth", 1), ("path", f"/{self.grade_category}/"), ("fullname", "?"),
                ("aggregation", 13), ("keephigh", 0), ("droplow", 0), ("aggregateonlygraded", 1),
                ("aggregateoutcomes", 0), ("timecreated", self.now), ("timemodified", self.now), ("hidden", 0)],
                {"id": self.grade_category})]),
            ("grade_items", [("grade_item", _grade_item(self, None, "course", None, self.grade_category, None,
                                                        100, None), {"id": self.course_grade_item})]),
            ("grade_letters", []),
            ("grade_settings", [("grade_setting", [("name", "minmaxtouse"), ("value", 1)], {"id": ""})])])
        out["grade_history.xml"] = doc("grade_history", [("grade_grades", [])])
        out["roles.xml"] = doc("roles_definition", [])
        out["groups.xml"] = doc("groups", [("groupings", [])])
        out["outcomes.xml"] = doc("outcomes_definition", [])
        out["scales.xml"] = doc("scales_definition", [])
        out["badges.xml"] = doc("badges", [])
        out["completion.xml"] = doc("course_completion", [])
        out["moodle_backup.log"] = ""
        out["moodle_backup.xml"] = self._backup_xml(filename, mods)
        return {k: (v.encode() if isinstance(v, str) else v) for k, v in out.items()}

    def _with_dirs(self, files: list[FileRec]) -> list[FileRec]:
        """Moodle stores a '.' directory record beside the files of each area; add them."""
        out, seen = [], set()
        for f in files:
            out.append(f)
            key = (f.contextid, f.component, f.filearea, f.itemid)
            if key in seen:
                continue
            seen.add(key)
            d = getattr(self, "_dirs", None)
            if d is None:
                d = self._dirs = {}
            if key not in d:
                d[key] = FileRec(self.new_id(), f.contextid, f.component, f.filearea, f.itemid, ".", b"", "")
            out.append(d[key])
        return out

    def _questions_xml(self) -> str:
        if not self.bank:
            return doc("question_categories", [])
        cats = []
        for c in self.categories:
            entries = []
            for entry, qid, r, mark in c.entries:
                entries.append(("question_bank_entry", [
                    ("questioncategoryid", c.id), ("idnumber", None), ("ownerid", None), ("nextversion", 2),
                    ("question_version", [("question_versions", [
                        ("version", 1), ("status", "ready"),
                        ("questions", [("question", _question(self, r, mark), {"id": qid})])],
                        {"id": self.new_id()})])], {"id": entry}))
            cats.append(("question_category", [
                ("name", c.name), ("contextid", self.bank.contextid), ("contextlevel", CONTEXT_MODULE),
                ("contextinstanceid", self.bank.id), ("info", c.info), ("infoformat", 1 if c.info.startswith("<") else 0),
                ("stamp", self._stamp()), ("parent", c.parent), ("sortorder", c.sortorder), ("idnumber", None),
                ("question_bank_entries", entries)], {"id": c.id}))
        return doc("question_categories", cats)

    def _backup_xml(self, filename: str, mods: list[Module]) -> str:
        settings: list[tuple] = [("setting", [("level", "root"), ("name", "filename"), ("value", filename)])]
        for name, value in (("imscc11", 0), ("users", 0), ("anonymize", 0), ("role_assignments", 0), ("activities", 1),
                            ("blocks", 0), ("files", 1), ("filters", 0), ("comments", 0), ("badges", 0),
                            ("calendarevents", 1), ("userscompletion", 0), ("logs", 0), ("grade_histories", 0),
                            ("groups", 0), ("competencies", 0), ("customfield", 0), ("contentbankcontent", 0),
                            ("xapistate", 0), ("legacyfiles", 0)):
            settings.append(("setting", [("level", "root"), ("name", name), ("value", value)]))
        for s in self.sections:
            for what in ("included", "userinfo"):
                settings.append(("setting", [("level", "section"), ("section", f"section_{s.id}"),
                                             ("name", f"section_{s.id}_{what}"), ("value", int(what == "included"))]))
            for m in s.modules:
                for what in ("included", "userinfo"):
                    key = f"{m.modname}_{m.id}"
                    settings.append(("setting", [("level", "activity"), ("activity", key),
                                                 ("name", f"{key}_{what}"), ("value", int(what == "included"))]))
        info = [
            ("name", filename), ("moodle_version", MOODLE_VERSION), ("moodle_release", MOODLE_RELEASE),
            ("backup_version", BACKUP_VERSION), ("backup_release", MOODLE_RELEASE), ("backup_date", self.now),
            ("mnet_remoteusers", 0), ("include_files", 1), ("include_file_references_to_external_content", 0),
            ("original_wwwroot", "https://examgen.invalid"),
            ("original_site_identifier_hash", hashlib.md5(b"examgen").hexdigest()),
            ("original_course_id", self.course_id), ("original_course_format", self.format),
            ("original_course_fullname", self.fullname), ("original_course_shortname", self.shortname),
            ("original_course_startdate", self.start), ("original_course_enddate", self.end),
            ("original_course_contextid", self.course_context), ("original_system_contextid", 1),
            ("details", [("detail", [("type", "course"), ("format", "moodle2"), ("interactive", 1), ("mode", 10),
                                     ("execution", 1), ("executiontime", 0)],
                          {"backup_id": hashlib.md5(f"{self.shortname}{self.now}".encode()).hexdigest()})]),
            ("contents", [
                ("activities", [("activity", [("moduleid", m.id), ("sectionid", m.section.id), ("modulename", m.modname),
                                              ("title", m.title), ("directory", f"activities/{m.modname}_{m.id}"),
                                              ("insubsection", "")]) for m in mods]),
                ("sections", [("section", [("sectionid", s.id), ("title", s.name or str(s.number)),
                                           ("directory", f"sections/section_{s.id}"), ("parentcmid", ""),
                                           ("modname", "")]) for s in self.sections]),
                ("course", [("courseid", self.course_id), ("title", self.shortname), ("directory", "course")])]),
            ("settings", settings)]
        return doc("moodle_backup", [("information", info)])


# ------------------------------------------------------------------ pieces
def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:.5f}"


def _replace_ctx(body: list[tuple], ctx: int) -> list[tuple]:
    out = []
    for c in body:
        tag, value, *attrs = c
        if isinstance(value, list):
            value = _replace_ctx(value, ctx)
        elif value == "__CTX__":
            value = ctx
        out.append((tag, value, *attrs))
    return out


def _file_xml(f: FileRec, now: int) -> list[tuple]:
    directory = f.filename == "."
    return [("contenthash", _EMPTY_SHA1 if directory else f.sha1), ("contextid", f.contextid),
            ("component", f.component), ("filearea", f.filearea), ("itemid", f.itemid), ("filepath", "/"),
            ("filename", f.filename), ("userid", None), ("filesize", len(f.data)),
            ("mimetype", None if directory else f.mimetype), ("status", 0), ("timecreated", now),
            ("timemodified", now), ("source", None if directory else f.filename), ("author", None),
            ("license", None if directory else "allrightsreserved"), ("sortorder", f.sortorder),
            ("repositorytype", None), ("repositoryid", None), ("reference", None)]


def _grade_item(b: CourseBackup, name: str | None, itemtype: str, module: str | None, instance: int,
                number: int | None, grademax: float, category: int | None) -> list[tuple]:
    return [("categoryid", category), ("itemname", name), ("itemtype", itemtype), ("itemmodule", module),
            ("iteminstance", instance), ("itemnumber", number), ("iteminfo", None), ("idnumber", None if itemtype == "course" else ""),
            ("calculation", None), ("gradetype", 1), ("grademax", f"{grademax:.5f}"), ("grademin", "0.00000"),
            ("scaleid", None), ("outcomeid", None), ("gradepass", "0.00000"), ("multfactor", "1.00000"),
            ("plusfactor", "0.00000"), ("aggregationcoef", "0.00000"), ("aggregationcoef2", "0.00000"),
            ("weightoverride", 0), ("sortorder", 1 if itemtype == "course" else 2), ("display", 0), ("decimals", None),
            ("hidden", 0), ("locked", 0), ("locktime", 0), ("needsupdate", 1), ("timecreated", b.now),
            ("timemodified", b.now), ("grade_grades", [])]


def _event(b: CourseBackup, name: str, description: str, module: str, instance: int, eventtype: str, start: int,
           duration: int = 0) -> list[tuple]:
    return [("name", name), ("description", description), ("format", 1), ("courseid", b.course_id), ("groupid", 0),
            ("userid", None), ("repeatid", 0), ("modulename", module or ""), ("instance", instance),
            ("type", 1 if module else 0), ("eventtype", eventtype), ("timestart", start),
            ("timeduration", duration), ("timesort", start if module else None), ("visible", 1), ("uuid", ""),
            ("sequence", 1), ("timemodified", b.now), ("priority", None), ("location", None)]


def _answer(b: CourseBackup, aid: int, text: str, fmt: int, fraction: float, feedback: str = "") -> tuple:
    return ("answer", [("answertext", text), ("answerformat", fmt), ("fraction", fraction), ("feedback", feedback),
                       ("feedbackformat", 1)], {"id": aid})


def _units(b: CourseBackup) -> list[tuple]:
    return [("numerical_units", []),
            ("numerical_options", [("numerical_option", [("showunits", 3), ("unitsleft", 0), ("unitgradingtype", 0),
                                                         ("unitpenalty", 0.1)], {"id": b.new_id()})])]


_FB = {"correct": "Votre réponse est correcte.", "partial": "Votre réponse est partiellement correcte.",
       "incorrect": "Votre réponse est incorrecte."}


def _question(b: CourseBackup, r: Rendered, mark: float) -> list[tuple]:
    kind = r.kind
    if kind == "multichoice":
        plugin = ("plugin_qtype_multichoice_question", [
            ("answers", [_answer(b, b.new_id(), a, 1, f / 100) for f, a in r.answers]),
            ("multichoice", [("layout", 0), ("single", 1), ("shuffleanswers", int(r.shuffle)),
                             ("correctfeedback", _FB["correct"]), ("correctfeedbackformat", 1),
                             ("partiallycorrectfeedback", _FB["partial"]), ("partiallycorrectfeedbackformat", 1),
                             ("incorrectfeedback", _FB["incorrect"]), ("incorrectfeedbackformat", 1),
                             ("answernumbering", "ABCD"), ("shownumcorrect", 1), ("showstandardinstruction", 0)],
             {"id": b.new_id()})])
    elif kind == "numerical":
        aid = b.new_id()
        plugin = ("plugin_qtype_numerical_question", [
            ("answers", [_answer(b, aid, _float(r.answer), 0, 1.0)]), *_units(b),
            ("numerical_records", [("numerical_record", [("answer", aid), ("tolerance", _float(abs(r.answer) * r.tolerance))],
                                    {"id": b.new_id()})])])
    elif kind == "calculated":
        aid = b.new_id()
        defs = []
        for w, col in r.datasets.items():
            lo, hi, dec = r.dataset_range[w]
            defs.append(("dataset_definition", [
                ("category", 0), ("name", w), ("type", 1), ("options", f"uniform:{_float(lo)}:{_float(hi)}:{dec}"),
                ("itemcount", len(col)),
                ("dataset_items", [("dataset_item", [("number", i), ("value", _float(v))], {"id": b.new_id()})
                                   for i, v in enumerate(col, start=1)])], {"id": b.new_id()}))
        plugin = ("plugin_qtype_calculated_question", [
            ("answers", [_answer(b, aid, r.formula, 0, 1.0)]), *_units(b),
            ("dataset_definitions", defs),
            ("calculated_records", [("calculated_record", [("answer", aid), ("tolerance", _float(r.tolerance)),
                                                           ("tolerancetype", 1), ("correctanswerlength", r.sigfigs),
                                                           ("correctanswerformat", 2)], {"id": b.new_id()})]),
            ("calculated_options", [("calculated_option", [
                ("synchronize", 0), ("single", 0), ("shuffleanswers", 0), ("correctfeedback", _FB["correct"]),
                ("correctfeedbackformat", 1), ("partiallycorrectfeedback", _FB["partial"]),
                ("partiallycorrectfeedbackformat", 1), ("incorrectfeedback", _FB["incorrect"]),
                ("incorrectfeedbackformat", 1), ("answernumbering", "abc"), ("shownumcorrect", 0)],
                {"id": b.new_id()})])])
    elif kind == "essay":
        plugin = ("plugin_qtype_essay_question", [("essay", [
            ("responseformat", "editor"), ("responserequired", 1), ("responsefieldlines", 15), ("minwordlimit", 0),
            ("maxwordlimit", 0), ("attachments", 0), ("attachmentsrequired", 0), ("graderinfo", ""),
            ("graderinfoformat", 1), ("responsetemplate", ""), ("responsetemplateformat", 1), ("filetypeslist", ""),
            ("maxbytes", 0)], {"id": b.new_id()})])
    else:
        raise MbzError(f"Type de question non pris en charge : {kind}")
    return [("parent", 0), ("name", r.name[:255]), ("questiontext", r.text), ("questiontextformat", 1),
            ("generalfeedback", r.feedback or ""), ("generalfeedbackformat", 1), ("defaultmark", float(mark)),
            ("penalty", 0.0 if kind == "essay" else 0.3333333), ("qtype", kind), ("length", 1), ("stamp", b._stamp()),
            ("timecreated", b.now), ("timemodified", b.now), ("createdby", None), ("modifiedby", None), plugin,
            ("plugin_qbank_comment_question", [("comments", [])]),
            ("plugin_qbank_customfields_question", [("customfields", [])]),
            ("question_hints", []), ("tags", [])]


def _float(x: float) -> str:
    if float(x) == 0:
        return "0"
    r = repr(float(x))
    return r[:-2] if r.endswith(".0") else r
