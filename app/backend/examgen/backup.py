"""Sauvegarde des notes et des corrections: one zip file with what Git never sees.

The marks (<library>/.resultats/) and the Correction assistée (<library>/.correction/: the AI readings, the
teacher's confirmed corrections, the training examples, and optionally the scanned copies) stay out of Git on
purpose: they are students' data. This module gives them a backup:

- an archive to download at any time (Paramètres > Sauvegarde des notes);
- automatic archives in a folder the teacher chooses (desktop app): one every few hours while something changed,
  the oldest removed past the number kept;
- a restore that adds what is missing (« fusionner ») or puts the library back as it was (« remplacer »,
  after an automatic safety archive of the current state).

Layout of an archive:
    manifest.json                         what it holds and when it was made
    resultats/<id>.json                   one evaluation (marks of an exam or a lab)
    correction/jobs/<id>/job.json         one Correction assistée (readings, grades, comments, confirmations)
    correction/jobs/<id>/ink/<copy>.json  what the teacher drew on a copy
    correction/jobs/<id>/files/…          the copies as they were sent       (only with « copies »)
    correction/jobs/<id>/pages/…          their page images                  (only with « copies »)
    correction/remises/<id>/…             the work students hand in from their account: what was asked, who handed
                                          in what (their files, only with « copies »)
    correction/training/<kind>.jsonl      the teacher's corrections kept as examples for the models

An archive is checked entry by entry before anything is written: only these paths, no "..", sizes bounded.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

FORMAT = 1
PREFIX = "sauvegarde-notes"
MAX_TOTAL = 4 * 1024 ** 3          # 4 Go once unpacked
MAX_ENTRIES = 200_000
SAFETY_DIR = ".sauvegardes"         # <library>/.sauvegardes: archive made before a « remplacer » without a folder

_ID = r"[a-f0-9]{12}"
_LEAF = r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,200}"
_ALLOWED = [
    re.compile(rf"^resultats/{_ID}\.json$"),
    re.compile(rf"^correction/jobs/{_ID}/job\.json$"),
    re.compile(rf"^correction/jobs/{_ID}/ink/c\d{{1,6}}\.json$"),
    re.compile(rf"^correction/jobs/{_ID}/audio/c\d{{1,6}}_[a-f0-9]{{12}}\.mp3$"),
    re.compile(rf"^correction/jobs/{_ID}/(files|pages)/{_LEAF}$"),
    re.compile(rf"^correction/remises/{_ID}/(remise\.json|enonce-\d{{1,3}}\.pdf|depots/\d{{1,9}}/(depot\.json|files/{_LEAF}))$"),
    re.compile(r"^correction/training/[a-z_]{1,40}\.jsonl$"),
]
_lock = threading.RLock()


class BackupError(ValueError):
    pass


def _dirs(root: Path) -> dict[str, Path]:
    return {"resultats": Path(root) / ".resultats", "correction": Path(root) / ".correction"}


# ------------------------------------------------------------------ what there is to save
def entries(root: Path, copies: bool = True) -> list[tuple[str, Path]]:
    """(name in the archive, file on disk) of everything to save."""
    d = _dirs(root)
    out: list[tuple[str, Path]] = []
    if d["resultats"].is_dir():
        for p in sorted(d["resultats"].glob("*.json")):
            out.append((f"resultats/{p.name}", p))
    jobs = d["correction"] / "jobs"
    if jobs.is_dir():
        for j in sorted(jobs.iterdir()):
            if not (j / "job.json").is_file():
                continue
            out.append((f"correction/jobs/{j.name}/job.json", j / "job.json"))
            out += [(f"correction/jobs/{j.name}/ink/{p.name}", p) for p in sorted((j / "ink").glob("c*.json"))]
            out += [(f"correction/jobs/{j.name}/audio/{p.name}", p) for p in sorted((j / "audio").glob("c*.mp3"))]
            if copies:
                for sub in ("files", "pages"):
                    if (j / sub).is_dir():
                        for p in sorted((j / sub).iterdir()):
                            if p.is_file():
                                out.append((f"correction/jobs/{j.name}/{sub}/{p.name}", p))
    remises = d["correction"] / "remises"
    if remises.is_dir():
        out += [(f"correction/remises/{p.relative_to(remises).as_posix()}", p) for p in sorted(remises.rglob("*"))
                if p.is_file() and (copies or p.parent.name != "files")]
    training = d["correction"] / "training"
    if training.is_dir():
        for p in sorted(training.glob("*.jsonl")):
            out.append((f"correction/training/{p.name}", p))
    return [(n, p) for n, p in out if allowed(n)]


def counts(root: Path) -> dict[str, int]:
    d = _dirs(root)
    jobs = d["correction"] / "jobs"
    training = d["correction"] / "training"
    n_train = 0
    if training.is_dir():
        for p in training.glob("*.jsonl"):
            try:
                n_train += sum(1 for line in p.read_text(encoding="utf-8").splitlines() if line.strip())
            except OSError:
                continue
    return {
        "evaluations": len(list(d["resultats"].glob("*.json"))) if d["resultats"].is_dir() else 0,
        "corrections": sum(1 for j in jobs.iterdir() if (j / "job.json").is_file()) if jobs.is_dir() else 0,
        "examples": n_train,
    }


def last_change(root: Path) -> float:
    """Most recent modification of the saved data (0 when there is none)."""
    latest = 0.0
    for key, d in _dirs(root).items():
        if not d.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(d):
            top = Path(dirpath) == d
            if top:
                dirnames[:] = [n for n in dirnames if n != "phone"]   # phone upload links, not saved
            if not (top and key == "correction"):                     # a folder's date changes when a file goes
                try:
                    latest = max(latest, os.stat(dirpath).st_mtime)
                except OSError:
                    pass
            for f in filenames:
                try:
                    latest = max(latest, os.stat(os.path.join(dirpath, f)).st_mtime)
                except OSError:
                    continue
    return latest


# ------------------------------------------------------------------ making an archive
def archive_name(when: dt.datetime | None = None, tag: str = "") -> str:
    when = when or dt.datetime.now()
    return f"{PREFIX}{'-' + tag if tag else ''}_{when:%Y-%m-%d_%H%M%S}.zip"


def write_archive(root: Path, out: BinaryIO | Path, *, copies: bool = True, app_version: str = "") -> dict[str, Any]:
    """Write the archive to `out` (a path or a binary file). Returns its manifest."""
    files = entries(root, copies)
    manifest = {"format": FORMAT, "app": "CourseGen", "app_version": app_version, "kind": "notes-corrections",
                "created_at": dt.datetime.now().isoformat(timespec="seconds"), "copies": bool(copies),
                **counts(root), "files": len(files)}
    with _lock, zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
        for name, p in files:
            try:
                data = p.read_bytes()
            except OSError:
                continue
            # page images and PDFs are already compressed
            kind = zipfile.ZIP_STORED if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".pdf", ".heic"} else zipfile.ZIP_DEFLATED
            z.writestr(zipfile.ZipInfo(name, date_time=_zip_time(p)), data, compress_type=kind)
    return manifest


def _zip_time(p: Path) -> tuple:
    try:
        t = dt.datetime.fromtimestamp(p.stat().st_mtime)
    except OSError:
        t = dt.datetime.now()
    return (max(t.year, 1980), t.month, t.day, t.hour, t.minute, t.second)


def save_to_folder(root: Path, folder: Path, *, copies: bool, keep: int, tag: str = "",
                   app_version: str = "") -> Path:
    """A new archive in `folder` (written to a temporary name, then renamed), then the oldest beyond `keep`."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / archive_name(tag=tag)
    tmp = folder / (final.name + ".part")
    try:
        write_archive(root, tmp, copies=copies, app_version=app_version)
        tmp.replace(final)
    finally:
        tmp.unlink(missing_ok=True)
    if not tag:
        prune(folder, keep)
    return final


def archives(folder: Path) -> list[dict[str, Any]]:
    """The archives in a backup folder, newest first."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    out = []
    for p in folder.glob(f"{PREFIX}*.zip"):
        try:
            s = p.stat()
        except OSError:
            continue
        out.append({"name": p.name, "size": s.st_size, "mtime": s.st_mtime,
                    "date": dt.datetime.fromtimestamp(s.st_mtime).isoformat(timespec="seconds"),
                    "auto": p.name.startswith(PREFIX + "_")})
    return sorted(out, key=lambda a: a["mtime"], reverse=True)


def prune(folder: Path, keep: int) -> list[str]:
    """Remove the oldest automatic archives beyond `keep` (archives made before a restore are left alone)."""
    keep = max(1, int(keep or 1))
    removed = []
    for a in [a for a in archives(folder) if a["auto"]][keep:]:
        try:
            (Path(folder) / a["name"]).unlink()
            removed.append(a["name"])
        except OSError:
            continue
    return removed


# ------------------------------------------------------------------ reading an archive
def allowed(name: str) -> bool:
    return any(r.match(name) for r in _ALLOWED)


def inspect(src: Path | BinaryIO) -> dict[str, Any]:
    """Check an archive without writing anything; returns its manifest and what it holds."""
    try:
        z = zipfile.ZipFile(src)
    except (zipfile.BadZipFile, OSError) as exc:
        raise BackupError("Ce fichier n'est pas une sauvegarde valide (zip illisible)") from exc
    with z:
        names = z.namelist()
        if "manifest.json" not in names:
            raise BackupError("Ce fichier n'est pas une sauvegarde des notes (manifest.json manquant)")
        try:
            manifest = json.loads(z.read("manifest.json").decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise BackupError("manifest.json illisible") from exc
        if manifest.get("kind") != "notes-corrections":
            raise BackupError("Ce fichier n'est pas une sauvegarde des notes et corrections")
        if int(manifest.get("format") or 0) > FORMAT:
            raise BackupError("Sauvegarde faite par une version plus récente de l'application : mettez-la à jour")
        if len(names) > MAX_ENTRIES:
            raise BackupError("Sauvegarde trop grande (trop de fichiers)")
        total = 0
        bad = []
        for info in z.infolist():
            if info.filename == "manifest.json" or info.is_dir():
                continue
            if not allowed(info.filename) or PurePosixPath(info.filename).name != info.filename.rsplit("/", 1)[-1]:
                bad.append(info.filename)
                continue
            total += info.file_size
        if bad:
            raise BackupError(f"Fichier inattendu dans la sauvegarde : {bad[0]}")
        if total > MAX_TOTAL:
            raise BackupError("Sauvegarde trop grande (plus de 4 Go une fois décompressée)")
        sets = sorted({n.split("/")[1][:-5] for n in names if n.startswith("resultats/")})
        jobs = sorted({n.split("/")[2] for n in names if n.startswith("correction/jobs/")})
    return {"manifest": manifest, "evaluations": len(sets), "corrections": len(jobs), "size": total}


def restore(root: Path, src: Path, *, mode: str = "merge") -> dict[str, Any]:
    """Put an archive back into the library.

    merge:   evaluations and corrections that are not here are added; those already here (same id, or the same
             exam/lab) are kept as they are; training examples are joined line by line.
    replace: the notes and corrections here are removed, then the archive's are written.
    """
    if mode not in {"merge", "replace"}:
        raise BackupError("Mode de restauration inconnu")
    info = inspect(src)
    d = _dirs(root)
    added = {"evaluations": 0, "corrections": 0, "examples": 0}
    kept = {"evaluations": 0, "corrections": 0}
    with _lock, zipfile.ZipFile(src) as z:
        names = [n for n in z.namelist() if n != "manifest.json" and not n.endswith("/")]
        # everything is unpacked in a staging folder first: a broken archive leaves the library untouched
        stage = Path(tempfile.mkdtemp(prefix=".restauration-", dir=root))
        try:
            for n in names:
                data = z.read(n)
                if n.endswith(".json"):
                    try:
                        json.loads(data.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError) as exc:
                        raise BackupError(f"Fichier abîmé dans la sauvegarde : {n}") from exc
                target = stage / n
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            if mode == "replace":
                for key in ("resultats",):
                    shutil.rmtree(d[key], ignore_errors=True)
                for sub in ("jobs", "training"):
                    shutil.rmtree(d["correction"] / sub, ignore_errors=True)
            # evaluations
            local_keys = {_set_key(rs): rs.get("id") for rs in _local_sets(d["resultats"])}
            for p in sorted((stage / "resultats").glob("*.json")) if (stage / "resultats").is_dir() else []:
                dest = d["resultats"] / p.name
                rs = json.loads(p.read_text(encoding="utf-8"))
                if dest.exists() or (_set_key(rs) in local_keys and local_keys[_set_key(rs)] != rs.get("id")):
                    kept["evaluations"] += 1
                    continue
                d["resultats"].mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), dest)
                added["evaluations"] += 1
            # corrections
            sjobs = stage / "correction" / "jobs"
            for j in sorted(sjobs.iterdir()) if sjobs.is_dir() else []:
                dest = d["correction"] / "jobs" / j.name
                if dest.exists():
                    kept["corrections"] += 1
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(j), dest)
                added["corrections"] += 1
            # the work asked from students: what is not here is added (in both modes)
            srem = stage / "correction" / "remises"
            for j in sorted(srem.iterdir()) if srem.is_dir() else []:
                dest = d["correction"] / "remises" / j.name
                if not dest.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(j), dest)
            # training examples, joined by id
            strain = stage / "correction" / "training"
            for p in sorted(strain.glob("*.jsonl")) if strain.is_dir() else []:
                added["examples"] += _join_jsonl(p, d["correction"] / "training" / p.name)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    return {"mode": mode, "added": added, "kept": kept, "manifest": info["manifest"]}


def _local_sets(folder: Path) -> list[dict[str, Any]]:
    out = []
    if folder.is_dir():
        for p in folder.glob("*.json"):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    return out


def _set_key(rs: dict[str, Any]) -> tuple:
    """The same evaluation, whatever its id: one exam folder (regular or reprise), or one lab in one semester."""
    if rs.get("kind") == "lab":
        return ("lab", rs.get("lab") or "", rs.get("session") or "")
    return ("exam", rs.get("course") or "", rs.get("folder") or "", bool(rs.get("makeup")))


def _join_jsonl(src: Path, dest: Path) -> int:
    def lines(p: Path) -> list[str]:
        try:
            return [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        except OSError:
            return []

    def key(line: str) -> str:
        try:
            return str(json.loads(line).get("id") or line)
        except ValueError:
            return line

    here = lines(dest)
    seen = {key(ln) for ln in here}
    new = [ln for ln in lines(src) if key(ln) not in seen]
    if new:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("\n".join(here + new) + "\n", encoding="utf-8")
    return len(new)


# ------------------------------------------------------------------ automatic backups
def due(root: Path, folder: Path, every_hours: float) -> bool:
    """True when the data changed since the newest archive and that archive is old enough."""
    changed = last_change(root)
    if not changed:
        return False
    newest = next((a for a in archives(folder) if a["auto"]), None)
    if newest is None:
        return True
    if changed <= newest["mtime"]:
        return False
    return (dt.datetime.now().timestamp() - newest["mtime"]) >= max(0.0, float(every_hours)) * 3600 - 60


def to_bytes(root: Path, *, copies: bool, app_version: str = "") -> bytes:
    buf = io.BytesIO()
    write_archive(root, buf, copies=copies, app_version=app_version)
    return buf.getvalue()
