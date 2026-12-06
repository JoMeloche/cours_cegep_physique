"""Where a question comes from: the three banks a teacher draws from.

    integrated   the starter bank shipped with the app, unchanged (some of its questions were written with AI help)
    mine         questions the teacher created, or starter questions they modified
    colleagues   questions colleagues shared with them (read-only, `<name>__p<owner id>`)

A starter question stays « integrated » as long as its files are byte-for-byte those of the starter bank (the seed
folder the library was copied from). The first edit makes it the teacher's own.
"""
from __future__ import annotations

import os
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .library import Library
from .model import Question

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
        key = (str(mine), st.st_mtime_ns, st.st_size)
        with _lock:
            hit = _cache.get(key)
        if hit is None:
            try:
                hit = theirs.stat().st_size == st.st_size and theirs.read_bytes() == mine.read_bytes()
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
