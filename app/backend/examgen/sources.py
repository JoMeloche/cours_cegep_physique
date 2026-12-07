"""Where a question comes from: the three banks a teacher draws from.

    integrated   the starter bank shipped with the app, unchanged (some of its questions were written with AI help)
    mine         questions the teacher created, or starter questions they modified
    colleagues   questions colleagues shared with them (read-only, `<name>__p<owner id>`)

A starter question stays « integrated » as long as its files are those of the starter bank (the seed folder the
library was copied from; line endings aside). The first edit makes it the teacher's own.

A library seeded by an older version of the app holds older versions of the starter questions. Those copies were never
touched by the teacher, so they are not « mine » either: `upgrade_starter_copies` recognises them (every version the
starter bank ever had is listed in data/starter_history.json, see tools/starter_history.py, and each library remembers
the versions it met in `.starter_versions.json`) and replaces them with the current version, keeping the old one in the
question's history.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .library import Library
from .model import Question

log = logging.getLogger(__name__)

ORIGINS = ("integrated", "mine", "colleagues")
LABELS = {
    "integrated": "Banque intégrée",
    "mine": "Ma banque",
    "colleagues": "Banque des collègues",
}
DESCRIPTIONS = {
    "integrated": "Les questions fournies avec l'application, telles quelles. Une partie a été rédigée avec l'aide "
                  "d'une IA puis revue : relisez-les avant un examen.",
    "mine": "Les questions que vous avez créées, importées ou modifiées (une question intégrée modifiée devient la vôtre).",
    "colleagues": "Les questions que vos collègues partagent avec vous, en lecture seule.",
}


def seed_root() -> Path | None:
    """The starter bank the library was seeded from: EXAMGEN_SEED (web app, Docker), the installer's seed folder
    (desktop app), or the repository itself (development)."""
    env = os.environ.get("EXAMGEN_SEED", "").strip()
    candidates = [Path(env)] if env else []
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidates += [base / "seed", Path(sys.executable).parent / "seed"]
    here = Path(__file__).resolve()
    up = here.parents   # Docker: /app/examgen/sources.py has only three parents, there is no parents[3]
    candidates += [up[i] / sub for i, sub in ((2, "seed"), (3, "")) if i < len(up)]
    for c in candidates:
        if (c / "questions").is_dir():
            return c
    return None


_cache: dict[tuple[str, int, int], bool] = {}
_lock = threading.Lock()
_TEXT = (".tex", ".yaml", ".yml")
HISTORY_FILE = Path(__file__).resolve().parent / "data" / "starter_history.json"
SEEN_FILE = ".starter_versions.json"   # in each library: the starter versions this library has met


def content_hash(name: str | Path, data: bytes) -> str:
    """Short hash of a file of the bank. Text files are compared without their line endings (a bank copied on
    Windows has CRLF)."""
    if str(name).lower().endswith(_TEXT):
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()[:16]


def _same(mine: Path, theirs: Path) -> bool:
    a, b = mine.read_bytes(), theirs.read_bytes()
    return a == b or content_hash(mine.name, a) == content_hash(theirs.name, b)


_history: dict[str, frozenset[str]] | None = None


def _shipped_history() -> dict[str, frozenset[str]]:
    global _history
    if _history is None:
        try:
            raw = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            _history = {k: frozenset(v) for k, v in raw.items()}
        except (OSError, ValueError) as exc:
            log.warning("Historique de la banque intégrée illisible (%s) : %s", HISTORY_FILE, exc)
            _history = {}
    return _history


def _seen(root: Path) -> dict[str, set[str]]:
    try:
        raw = json.loads((root / SEEN_FILE).read_text(encoding="utf-8"))
        return {k: set(v) for k, v in raw.items() if isinstance(v, list)}
    except (OSError, ValueError, AttributeError):
        return {}


def known_versions(root: Path) -> dict[str, set[str]]:
    """Every version of every starter file this library may hold: `questions/<course>/<topic>/<file>` → hashes."""
    out = {k: set(v) for k, v in _shipped_history().items()}
    for k, v in _seen(root).items():
        out.setdefault(k, set()).update(v)
    return out


def _seed_versions(seed: Path) -> dict[str, str]:
    q = seed / "questions"
    out = {}
    for f in sorted(q.glob("*/*/*")):
        if f.is_file() and f.name.lower().endswith(_TEXT):
            out[f.relative_to(seed).as_posix()] = content_hash(f.name, f.read_bytes())
    return out


def _remember(root: Path, current: dict[str, str]) -> None:
    seen = _seen(root)
    changed = False
    for k, h in current.items():
        if h not in seen.setdefault(k, set()):
            seen[k].add(h)
            changed = True
    if changed:
        tmp = root / (SEEN_FILE + ".tmp")
        tmp.write_text(json.dumps({k: sorted(v) for k, v in sorted(seen.items())}, ensure_ascii=False,
                                  separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, root / SEEN_FILE)


def upgrade_starter_copies(L: Library, seed: Path | None = None) -> int:
    """Bring untouched copies of older starter questions up to date, so that they are « integrated » again.

    A copy is replaced only when each of its files is, byte for byte (line endings aside), a version the starter bank
    once shipped: anything the teacher changed stays theirs. The replaced version is kept in the question's history.
    Returns the number of questions brought up to date."""
    seed = seed if seed is not None else seed_root()
    if seed is None or not L.questions_dir.is_dir():
        return 0
    try:
        if L.root.resolve() == seed.resolve():
            return 0   # development: the library is the repository itself
    except OSError:
        return 0
    known = known_versions(L.root)
    current = _seed_versions(seed)
    for k, h in current.items():
        known.setdefault(k, set()).add(h)
    n = 0
    for q in list(L._load_all().values()):
        if is_integrated(L, q, seed):
            continue
        own_dir = L.questions_dir / q.course / q.topic
        seed_dir = seed / "questions" / q.course / q.topic
        if not (seed_dir / f"{q.name}.yaml").is_file():
            continue
        prefix = f"questions/{q.course}/{q.topic}/"
        own = [own_dir / f for f in _files(q) if (own_dir / f).is_file()]
        try:
            untouched = all(content_hash(f.name, f.read_bytes()) in known.get(prefix + f.name, ()) for f in own)
            sq = Question.load(seed_dir / f"{q.name}.yaml", seed / "questions") if untouched else None
        except Exception:  # noqa: BLE001 - a starter question that does not load is left alone
            continue
        if sq is None:
            continue
        names = [f for f in _files(sq) if (seed_dir / f).is_file()]
        try:
            L._snapshot(q.id, author="CourseGen", reason="mise à jour de la banque intégrée")
            for f in names:
                shutil.copyfile(seed_dir / f, own_dir / f)
            for f in own:
                if f.name not in names:
                    f.unlink()
        except OSError as exc:
            log.warning("Mise à jour de la question intégrée %s impossible : %s", q.id, exc)
            continue
        n += 1
    try:
        _remember(L.root, current)
    except OSError as exc:
        log.warning("Versions de la banque intégrée non enregistrées dans %s : %s", L.root, exc)
    if n:
        L.reload()
        log.info("Banque intégrée : %d question(s) non modifiée(s) mise(s) à jour dans %s", n, L.root)
    return n


def _files(q: Question) -> list[str]:
    names = [f"{q.name}.yaml", f"{q.name}.tex"]
    if q.solution_file:
        names.append(q.solution_file)
    return names


def is_integrated(L: Library, q: Question, seed: Path | None = None) -> bool:
    """True when every file of the question is the starter bank's, unchanged."""
    seed = seed if seed is not None else seed_root()
    if seed is None:
        return False
    own_dir = L.questions_dir / q.course / q.topic
    seed_dir = seed / "questions" / q.course / q.topic
    if own_dir.resolve() == seed_dir.resolve():
        return True   # development: the library is the repository itself
    for name in _files(q):
        mine, theirs = own_dir / name, seed_dir / name
        try:
            st = mine.stat()
        except OSError:
            if theirs.exists():
                return False
            continue
        if not theirs.exists():
            return False
        key = (str(mine), st.st_mtime_ns, st.st_size)
        with _lock:
            hit = _cache.get(key)
        if hit is None:
            try:
                hit = _same(mine, theirs)
            except OSError:
                hit = False
            with _lock:
                _cache[key] = hit
        if not hit:
            return False
    return True


def origin_of(L: Library, q: Question, seed: Path | None = None) -> str:
    origins = getattr(L, "origins", None)
    if origins and q.id in origins:
        return "colleagues"
    return "integrated" if is_integrated(L, q, seed) else "mine"


@dataclass
class Sources:
    """The banks to draw from. `teachers`: colleague user ids to keep (empty = every colleague)."""
    integrated: bool = True
    mine: bool = True
    colleagues: bool = False
    teachers: list[int] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: Any, *, include_shared: bool = False) -> "Sources":
        if not isinstance(d, dict):
            return cls(colleagues=bool(include_shared))
        teachers = []
        for t in d.get("teachers") or []:
            try:
                teachers.append(int(t))
            except (TypeError, ValueError):
                continue
        return cls(bool(d.get("integrated", True)), bool(d.get("mine", True)), bool(d.get("colleagues", False)), teachers)

    def to_dict(self) -> dict[str, Any]:
        return {"integrated": self.integrated, "mine": self.mine, "colleagues": self.colleagues, "teachers": self.teachers}

    @property
    def everything_own(self) -> bool:
        return self.integrated and self.mine

    def keeps(self, L: Library, q: Question, seed: Path | None) -> bool:
        origins = getattr(L, "origins", None) or {}
        o = origins.get(q.id)
        if o is not None:
            return self.colleagues and (not self.teachers or o.owner_id in self.teachers)
        if self.everything_own:
            return True
        integ = is_integrated(L, q, seed)
        return self.integrated if integ else self.mine


class SourceView(Library):
    """A library seen through a choice of banks: `questions()` (what exams and quizzes draw from) keeps only the
    chosen banks; `get()` still finds any question, so a locked or swapped question keeps working."""

    def __init__(self, base: Library, sources: Sources):
        self.__dict__.update(base.__dict__)
        self._base = base
        self.sources = sources
        self._seed = seed_root()

    def _load_all(self) -> dict[str, Question]:
        return self._base._load_all()

    def __getattr__(self, name: str) -> Any:   # methods SharedLibrary adds (origins, copy_figures…)
        return getattr(self._base, name)

    def copy_figures(self, names: list[str], dest: Path) -> list[str]:
        return self._base.copy_figures(names, dest)

    def topics(self, course: str) -> list[str]:
        return self._base.topics(course)

    @property
    def origins(self) -> dict:
        return getattr(self._base, "origins", {}) or {}

    def questions(self, course: str | None = None, topic: str | None = None, qtype: str | None = None,
                  subtopic: str | None = None) -> list[Question]:
        qs = self._base.questions(course, topic, qtype, subtopic=subtopic)
        return [q for q in qs if self.sources.keeps(self._base, q, self._seed)]


def counts(L: Library, qs: Iterable[Question]) -> dict[str, int]:
    seed = seed_root()
    out = {k: 0 for k in ORIGINS}
    for q in qs:
        out[origin_of(L, q, seed)] += 1
    return out
