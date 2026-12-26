"""Voice comments on a student's copy: one recording per comment, played in the grading screen and handed back
with the corrected copy.

A recording is an MP3 made by the browser (lib/recorder.ts), because every phone and computer plays one. It is kept in
<job>/audio/<copy>_<random>.mp3; the copy says which comment it belongs to: copy["audio"] = {key: {"file", "seconds"}}.
The keys are those of the comments: « 2/a » (an exam's part), « 3 » (a lab criterion), « n:<id> » (a comment placed
on the copy), and « general » (the general comment).
"""
from __future__ import annotations

import re
import secrets
from pathlib import Path
from typing import Any

from . import copy_notes as CN

GENERAL = "general"
MAX_BYTES = 12 * 1024 * 1024        # 10 minutes take about 4 MB
MAX_SECONDS = 1800
_FILE_RE = re.compile(r"^c\d{1,6}_[a-f0-9]{12}\.mp3$")


def _is_mp3(data: bytes) -> bool:
    """An ID3 tag, or the header of an MPEG layer III frame."""
    return data[:3] == b"ID3" or (len(data) > 3 and data[0] == 0xFF and data[1] & 0xE6 == 0xE2)


def _known(copy: dict[str, Any], key: str) -> bool:
    if key == GENERAL:
        return True
    if key.startswith("n:"):
        return any(n["id"] == key[2:] for n in copy.get("notes") or [])
    res = copy.get("result") or {}
    return key in {f"{q['number']}/{p['key']}" for q in res.get("questions") or [] for p in q["parts"]} \
        or key in {str(c["index"]) for c in res.get("criteria") or []}


def path_of(job_dir: Path, name: str) -> Path | None:
    p = job_dir / "audio" / name if _FILE_RE.match(name or "") else None
    return p if p is not None and p.is_file() else None


def sweep(job_dir: Path, copy: dict[str, Any]) -> None:
    """Delete the recordings of this copy that no comment uses any more."""
    used = {a["file"] for a in (copy.get("audio") or {}).values()}
    for p in (job_dir / "audio").glob(f"{copy['id']}_*.mp3"):
        if p.name not in used:
            p.unlink(missing_ok=True)


def attach(job_dir: Path, copy: dict[str, Any], key: str, data: bytes, seconds: Any, anchor: Any, n_pages: int,
           sheets: dict[str, list[str]]) -> None:
    """Put a recording on a comment, in place of the one it had. A comment « n:… » that does not exist yet is created
    at `anchor`, without a text."""
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Enregistrement vide" if not data else "Enregistrement trop long")
    if not _is_mp3(data):
        raise ValueError("Enregistrement illisible : fichier MP3 attendu")
    try:
        sec = float(seconds)
    except (TypeError, ValueError):
        sec = 0.0
    sec = round(min(MAX_SECONDS, max(0.0, sec)), 1) if sec == sec else 0.0
    if key.startswith("n:") and not _known(copy, key):
        CN.add_empty_note(copy, key[2:], anchor, n_pages, sheets)
    if not _known(copy, key):
        raise ValueError("Commentaire introuvable")
    name = f"{copy['id']}_{secrets.token_hex(6)}.mp3"
    folder = job_dir / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    copy["audio"] = {**(copy.get("audio") or {}), key: {"file": name, "seconds": sec}}
    sweep(job_dir, copy)


def detach(job_dir: Path, copy: dict[str, Any], key: str) -> None:
    """Remove a recording; a comment placed on the copy that has no text either goes with it."""
    copy["audio"] = {k: v for k, v in (copy.get("audio") or {}).items() if k != key}
    if key.startswith("n:"):
        copy["notes"] = [n for n in copy.get("notes") or [] if n["id"] != key[2:] or n["text"]]
    sweep(job_dir, copy)


def duration(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d}"


def handed_back(job_dir: Path, comments: list[dict[str, Any]], copy: dict[str, Any]) -> dict[str, tuple[str, Path]]:
    """{key: (name for the student, file)} of the recordings that go with the corrected copy: « audio_Q1a.mp3 »,
    « audio_C2.mp3 », named after the pins drawn on the copy."""
    out: dict[str, tuple[str, Path]] = {}
    recs = copy.get("audio") or {}
    for key, label in [*((c["key"], c["label"]) for c in comments), (GENERAL, GENERAL)]:
        p = path_of(job_dir, recs[key]["file"]) if key in recs else None
        if p is None:
            continue
        kind = "" if key == GENERAL or key.startswith("n:") else "Q" if "/" in key else "critere_"
        out[key] = (f"audio_{kind}{re.sub(r'[^A-Za-z0-9]+', '', label)}.mp3", p)
    return out
