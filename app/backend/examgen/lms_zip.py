"""The « télécharger tous les travaux remis » zip of Moodle or Omnivox (Léa), read as one copy per student.

Moodle (devoir → Télécharger tous les travaux remis):
  - in folders (4.x default):  « Marie Tremblay_123456_assignsubmission_file/rapport.pdf »
  - flat:                      « Marie Tremblay_123456_assignsubmission_file_rapport.pdf »
  Online text (« _assignsubmission_onlinetext_ ») and feedback files are not copies and are left out.
  A team submission comes once, under the group's name (« Équipe 3_4521_123456_assignsubmission_file »): its
  members are read on the copy by the AI and can be corrected by the teacher (correction.clean_members).
Omnivox / Léa and any other export: one folder per student (« Tremblay, Marie (2134567)/… »), or flat files that
carry the student's DA (« Tremblay_Marie_2134567_rapport.pdf »). Otherwise files of the same stem make one copy,
as with files dropped one by one.

A student's own zip inside the export is opened once (no deeper). Paths never leave memory: only the base name
of each file is kept, so « ../ » in an entry cannot write anywhere.
"""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import BinaryIO

MAX_ENTRIES = 3000
MAX_TOTAL = 1024 ** 3              # uncompressed, the whole export (a zip bomb stops here)
MAX_ENTRY = 200 * 1024 ** 2

# a team submission (devoir « remis en groupe ») is named after the group: « Équipe 3_4521_123456_assignsubmission_file »
_MOODLE = re.compile(r"^(?P<name>.+?)(?:_(?P<group>\d+))?_(?P<id>\d+)_assign(?P<plugin>submission|feedback)_(?P<type>[a-z]+)(?:_(?P<rest>.*))?$")
_DA = re.compile(r"(?<!\d)(\d{7}|\d{9})(?!\d)")    # numéro de DA : 7 chiffres (9 dans certains cégeps)
_JUNK = re.compile(r"(^|/)(__MACOSX|\.DS_Store|Thumbs\.db|desktop\.ini)(/|$)|(^|/)\._", re.I)


class ZipImportError(ValueError):
    pass


@dataclass
class Submission:
    key: str                                   # groups the files of one student
    student: str                               # as the platform wrote it, « » when unknown
    files: list[tuple[str, bytes]] = field(default_factory=list)


@dataclass
class Export:
    source: str                                # « Moodle », « Omnivox » or « zip »
    submissions: list[Submission]
    skipped: list[str]                         # files that are not copies (wrong type, online text, feedback…)


def is_zip(name: str, data: bytes) -> bool:
    return name.lower().endswith(".zip") or data[:4] == b"PK\x03\x04"


def _nice(name: str) -> str:
    """« Tremblay, Marie (2134567) » → « Marie Tremblay »; « TREMBLAY_Marie » → « Tremblay Marie »."""
    n = _DA.sub(" ", name)
    n = re.sub(r"[()\[\]{}]", " ", n)
    n = re.sub(r"[_]+", " ", n)
    n = re.sub(r"\s+", " ", n).strip(" -,.")
    if n.count(",") == 1:                      # « Nom, Prénom »
        last, first = (p.strip() for p in n.split(","))
        n = f"{first} {last}".strip()
    if n.isupper() or n.islower():
        n = n.title()
    return n[:80]


def _entries(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    infos = [i for i in zf.infolist() if not i.is_dir() and not _JUNK.search(i.filename)]
    if len(infos) > MAX_ENTRIES:
        raise ZipImportError(f"Ce zip contient trop de fichiers ({len(infos)}, au plus {MAX_ENTRIES})")
    total = 0
    for i in infos:
        if i.file_size > MAX_ENTRY:
            raise ZipImportError(f"Fichier trop gros dans le zip : {PurePosixPath(i.filename).name}")
        total += i.file_size
    if total > MAX_TOTAL:
        raise ZipImportError("Ce zip est trop gros une fois décompressé (1 Go au plus)")
    return infos


def _open(data: bytes | BinaryIO) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data)
    except zipfile.BadZipFile as exc:
        raise ZipImportError("Ce fichier n'est pas un zip valide") from exc


def _parts(path: str) -> list[str]:
    return [p for p in path.replace("\\", "/").split("/") if p and p not in {".", ".."}]


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    try:
        return zf.read(info)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:   # chiffré, méthode inconnue, CRC
        raise ZipImportError(f"Fichier illisible dans le zip : {PurePosixPath(info.filename).name}") from exc


def read_export(data: bytes | BinaryIO, allowed: set[str]) -> Export:
    """data: the zip, in memory or as a file (an upload spooled to disk). allowed: the extensions of a copy."""
    zf = _open(data)
    infos = _entries(zf)
    paths = [_parts(i.filename) for i in infos]
    # a single folder around everything (« Devoir 3-12345/… ») says nothing about the students
    while (paths and all(len(p) > 1 for p in paths) and len({p[0] for p in paths}) == 1
           and not _MOODLE.match(paths[0][0])):   # … unless it is the one student's own Moodle folder
        paths = [p[1:] for p in paths]
    subs: dict[str, Submission] = {}
    skipped: list[str] = []
    moodle = omnivox = False
    budget = [sum(i.file_size for i in infos)]

    def add(key: str, student: str, name: str, blob: bytes, depth: int = 0) -> None:
        ext = PurePosixPath(name).suffix.lower()
        if ext == ".zip" and depth == 0:   # the student handed in a zip: its files are the copy
            try:
                inner = _open(blob)
                infos_in = _entries(inner)
                budget[0] += sum(i.file_size for i in infos_in)
                if budget[0] > MAX_TOTAL:
                    raise ZipImportError("Ce zip est trop gros une fois décompressé (1 Go au plus)")
                for i in infos_in:
                    add(key, student, PurePosixPath(i.filename.replace("\\", "/")).name or "copie", _read(inner, i), depth + 1)
            except ZipImportError as exc:
                if "trop gros" in str(exc):
                    raise
                skipped.append(name)
            return
        if ext not in allowed:
            skipped.append(name)
            return
        subs.setdefault(key, Submission(key, student)).files.append((name, blob))

    for info, p in zip(infos, paths):
        if not p:
            continue
        name = p[-1]
        top = p[0]
        m = _MOODLE.match(top)
        if m:
            moodle = True
            if m["plugin"] == "feedback" or m["type"] != "file":   # online text, comments, feedback files
                skipped.append(name if len(p) > 1 else (m["rest"] or name))
                continue
            fname = name if len(p) > 1 else (m["rest"] or name)
            key = f"moodle-groupe:{m['group']}" if m["group"] else f"moodle:{m['id']}"
            add(key, _nice(m["name"]), fname, _read(zf, info))
        elif len(p) > 1:                   # one folder per student
            omnivox = omnivox or bool(_DA.search(top))
            add(f"dir:{top.lower()}", _nice(top), name, _read(zf, info))
        else:
            stem = PurePosixPath(name).stem
            da = _DA.search(stem)
            if da:                         # « Tremblay_Marie_2134567_rapport.pdf »: the name is before the DA
                omnivox = True
                before = stem[:da.start()].strip(" _-")
                add(f"da:{da.group(1)}", _nice(before) or da.group(1), name, _read(zf, info))
            else:
                add(f"stem:{_fold(stem)}", "", name, _read(zf, info))
    out = [s for s in subs.values() if s.files]
    if not out:
        raise ZipImportError("Aucune copie dans ce zip" + (f" (fichiers ignorés : {', '.join(skipped[:5])})" if skipped else ""))
    return Export("Moodle" if moodle else "Omnivox" if omnivox else "zip", out, skipped)


def _fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
