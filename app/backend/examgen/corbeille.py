"""The trash (corbeille): whatever the teacher deletes is moved here first, so a wrong click can be undone.

Each deleted item is one folder <library>/.corbeille/<id>/ holding `meta.json` and its files under `files/`.
The meta records where each file came from, as a path relative to a named base folder ("root" = the library,
"exports" = where generated documents go), never as an absolute path: restoring resolves it against the
current base, so a moved library or a changed export folder still restores to the right place.

Questions keep their own trash (Library.trash_dir) because it also holds their history; the API lists both.
Items stay KEEP_DAYS days, then are deleted for good the next time the trash is read.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

TRASH_DIR = ".corbeille"
KEEP_DAYS = 30
_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9]{6}-[0-9a-f]{4}$")   # sorts by deletion time
_lock = threading.RLock()


class TrashError(ValueError):
    pass


class Conflict(TrashError):
    """Something already sits where the item would go back."""


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _inside(base: Path, rel: str) -> Path:
    p = (base / rel).resolve()
    b = base.resolve()
    if p == b or b not in p.parents:
        raise TrashError(f"Chemin refusé : {rel}")
    return p


class Trash:
    def __init__(self, root: Path, bases: dict[str, Path]):
        self.dir = Path(root) / TRASH_DIR
        self.bases = {k: Path(v) for k, v in bases.items()}

    # -------------------------------------------------------------- put
    def put(self, kind: str, label: str, paths: list[tuple[str, Path]], *, extra: dict[str, Any] | None = None,
            author: str = "") -> str | None:
        """Move `paths` ((base name, file or folder)) into a new trash item. Returns its id, or None when none
        of the paths exists (nothing was deleted)."""
        present = [(b, Path(p)) for b, p in paths if Path(p).exists()]
        if not present:
            return None
        now = _now()
        tid = f"{now:%Y%m%d-%H%M%S-%f}-{uuid.uuid4().hex[:4]}"
        d = self.dir / tid
        files = []
        with _lock:
            (d / "files").mkdir(parents=True)
            try:
                for i, (bname, p) in enumerate(present):
                    base = self.bases[bname].resolve()
                    rp = p.resolve()
                    if base not in rp.parents:
                        raise TrashError(f"{p} n'est pas dans {bname}")
                    rel = rp.relative_to(base).as_posix()
                    shutil.move(str(rp), str(d / "files" / str(i)))
                    files.append({"base": bname, "rel": rel, "dir": (d / "files" / str(i)).is_dir()})
            except Exception:
                self._undo_put(d, files)
                raise
            meta = {"id": tid, "kind": kind, "label": label, "deleted_at": now.isoformat(timespec="seconds"),
                    "author": author, "files": files, "extra": extra or {}}
            (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        return tid

    def _undo_put(self, d: Path, files: list[dict[str, Any]]) -> None:
        for i, f in enumerate(files):
            try:
                dest = _inside(self.bases[f["base"]], f["rel"])
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(d / "files" / str(i)), str(dest))
            except Exception:  # noqa: BLE001 - best effort, the files stay in the trash folder
                return
        shutil.rmtree(d, ignore_errors=True)

    # -------------------------------------------------------------- read
    def _meta(self, tid: str) -> dict[str, Any]:
        if not _ID_RE.match(tid or ""):
            raise KeyError(tid)
        p = self.dir / tid / "meta.json"
        if not p.is_file():
            raise KeyError(tid)
        return json.loads(p.read_text(encoding="utf-8"))

    def has(self, tid: str) -> bool:
        try:
            self._meta(tid)
        except (KeyError, OSError, ValueError):
            return False
        return True

    def items(self) -> list[dict[str, Any]]:
        """Every item, newest first. Items older than KEEP_DAYS are deleted for good on the way."""
        if not self.dir.is_dir():
            return []
        limit = _now() - dt.timedelta(days=KEEP_DAYS)
        out = []
        with _lock:
            for d in sorted(self.dir.iterdir(), reverse=True):
                if not _ID_RE.match(d.name):
                    continue
                try:
                    m = self._meta(d.name)
                    when = dt.datetime.fromisoformat(m["deleted_at"])
                except (KeyError, OSError, ValueError):
                    continue
                if when < limit:
                    shutil.rmtree(d, ignore_errors=True)
                    continue
                m["expires_at"] = (when + dt.timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
                m["size"] = sum(p.stat().st_size for p in (d / "files").rglob("*") if p.is_file())
                out.append(m)
        return out

    # -------------------------------------------------------------- restore / purge
    def restore(self, tid: str, *, overwrite: bool = False) -> dict[str, Any]:
        """Put the item's files back where they were. Raises Conflict when one of them exists again
        (unless `overwrite`: the current one then goes to the trash in its place)."""
        with _lock:
            m = self._meta(tid)
            d = self.dir / tid
            targets = []
            for i, f in enumerate(m["files"]):
                if f["base"] not in self.bases:
                    raise TrashError(f"Dossier inconnu : {f['base']}")
                targets.append((d / "files" / str(i), _inside(self.bases[f["base"]], f["rel"]), f["base"]))
            taken = [t for _, t, _ in targets if t.exists()]
            if taken and not overwrite:
                raise Conflict("Un élément du même nom existe déjà : " + ", ".join(p.name for p in taken))
            if taken:
                self.put(m["kind"], m["label"] + " (remplacé)", [(b, t) for _, t, b in targets if t.exists()],
                         extra=m.get("extra"))
            for src, dest, _ in targets:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dest))
            shutil.rmtree(d, ignore_errors=True)
        return m

    def purge(self, tid: str | None = None) -> int:
        """Delete one item for good, or every item (tid None). Returns how many."""
        with _lock:
            if tid is not None:
                self._meta(tid)
                shutil.rmtree(self.dir / tid)
                return 1
            n = 0
            if self.dir.is_dir():
                for d in self.dir.iterdir():
                    if _ID_RE.match(d.name):
                        shutil.rmtree(d, ignore_errors=True)
                        n += 1
            return n
