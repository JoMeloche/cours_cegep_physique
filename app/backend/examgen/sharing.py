"""Question sharing between teachers (web app, one bank per teacher).

A share belongs to its owner and names a target ('*' = the whole bank, or one question id) and an
audience ('all' approved users, or chosen users). Shared questions are read-only for others: they
appear in their library under a suffixed name (`<name>__p<owner id>`), can be copied into their own
bank, and can be drawn into their exams when they ask for it.
"""
from __future__ import annotations

import dataclasses
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from . import auth, teams
from .library import Library
from .model import Question

SUFFIX = "__p"
# Share targets other than questions: "<kind>:<course>/<name>", e.g. "cours:203-SN3-RE/A26-g2" (an échéancier and
# everything it uses), "lab:203-SN3-RE/pendule". The whole-bank share ('*') does not cover courses.
PREFIXED_TARGETS = {"cours", "lab", "quiz"}


def split_target(target: str) -> tuple[str, str, str] | None:
    """'cours:203-SN3-RE/A26-g2' -> ('cours', '203-SN3-RE', 'A26-g2'); None for '*' and question ids."""
    kind, sep, rest = target.partition(":")
    if not sep or kind not in PREFIXED_TARGETS or rest.count("/") != 1:
        return None
    course, name = rest.split("/")
    if not course or not name:
        return None
    return kind, course, name


def course_target(course: str, name: str) -> str:
    return f"cours:{course}/{name}"


def shared_id(qid: str, owner_id: int) -> str:
    return f"{qid}{SUFFIX}{owner_id}"


def split_shared_id(qid: str) -> tuple[str, int] | None:
    head, sep, tail = qid.rpartition(SUFFIX)
    if not sep or not tail.isdigit() or head.count("/") != 2:
        return None
    return head, int(tail)


# ------------------------------------------------------------------ share records
def my_shares(owner: auth.User) -> list[dict[str, Any]]:
    s = auth.store()
    out = []
    for sid, target, audience, created in s.q(
            "SELECT id, target, audience, created_at FROM shares WHERE owner_id = ? ORDER BY target", (owner.id,)):
        members = s.q("SELECT u.id, u.name, u.email FROM share_members m JOIN users u ON u.id = m.user_id "
                      "WHERE m.share_id = ? ORDER BY u.name", (sid,))
        out.append({"id": sid, "target": target, "audience": audience, "created_at": auth._iso(created),
                    "users": [{"id": i, "name": n, "email": e} for i, n, e in members]})
    return out


def set_share(owner: auth.User, target: str, audience: str, user_ids: list[int]) -> dict[str, Any]:
    if audience not in {"all", "users"}:
        raise auth.AuthError(400, "Audience invalide")
    if target != "*" and target.count("/") != 2 and not split_target(target):
        raise auth.AuthError(400, "Partage invalide")
    s = auth.store()
    ids = sorted({int(u) for u in user_ids if int(u) != owner.id})
    if audience == "users":
        if not ids:
            raise auth.AuthError(400, "Choisissez au moins un utilisateur")
        ok = {r[0] for r in s.q(f"SELECT id FROM users WHERE status = 'approved' AND role != 'student' AND id IN ({','.join('?' * len(ids))})",
                                tuple(ids))}
        if ok != set(ids):
            raise auth.AuthError(400, "Utilisateur inconnu")
    s.x("INSERT INTO shares (owner_id, target, audience, created_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(owner_id, target) DO UPDATE SET audience = excluded.audience", (owner.id, target, audience, time.time()))
    sid = s.q("SELECT id FROM shares WHERE owner_id = ? AND target = ?", (owner.id, target))[0][0]
    s.x("DELETE FROM share_members WHERE share_id = ?", (sid,))
    for uid in ids if audience == "users" else []:
        s.x("INSERT INTO share_members (share_id, user_id) VALUES (?, ?)", (sid, uid))
    return next(x for x in my_shares(owner) if x["id"] == sid)


def delete_share(owner: auth.User, share_id: int) -> None:
    s = auth.store()
    if not s.q("SELECT 1 FROM shares WHERE id = ? AND owner_id = ?", (share_id, owner.id)):
        raise auth.AuthError(404, "Partage introuvable")
    s.x("DELETE FROM shares WHERE id = ?", (share_id,))


def unshare_question(owner: auth.User, qid: str) -> None:
    auth.store().x("DELETE FROM shares WHERE owner_id = ? AND target = ?", (owner.id, qid))


def visible_shares(viewer: auth.User) -> dict[int, set[str]]:
    """owner id -> targets that `viewer` may see ('*' or question ids)."""
    rows = auth.store().q(
        "SELECT s.owner_id, s.target FROM shares s JOIN users o ON o.id = s.owner_id "
        "WHERE o.status = 'approved' AND s.owner_id != ? AND (s.audience = 'all' OR EXISTS "
        "(SELECT 1 FROM share_members m WHERE m.share_id = s.id AND m.user_id = ?))", (viewer.id, viewer.id))
    out: dict[int, set[str]] = {}
    for owner, target in rows:
        out.setdefault(owner, set()).add(target)
    if teams.current.get():   # in a team, one's own bank is one more bank to draw from and copy from
        out[viewer.id] = {"*"}
    return out


def owner_label(owner: auth.User, viewer: auth.User) -> str:
    return "Ma banque personnelle" if owner.id == viewer.id else owner.name


def shared_courses(viewer: auth.User) -> list[tuple[auth.User, str, str]]:
    """(owner, course, échéancier name) of every course colleagues shared with `viewer`."""
    s = auth.store()
    out = []
    for owner_id, targets in visible_shares(viewer).items():
        owner = s.user_by_id(owner_id)
        if not owner:
            continue
        for t in sorted(targets):
            st = split_target(t)
            if st and st[0] == "cours":
                out.append((owner, st[1], st[2]))
    return out


def can_see(viewer: auth.User, owner_id: int, target: str) -> bool:
    return target in visible_shares(viewer).get(owner_id, set())


def owner_library(owner: auth.User) -> Library:
    return _owner_lib(auth.library_root(owner))


def directory(viewer: auth.User) -> list[dict[str, Any]]:
    """Approved colleagues a teacher can share with."""
    rows = auth.store().q("SELECT id, name, email FROM users WHERE status = 'approved' AND role != 'student' AND id != ? ORDER BY name",
                          (viewer.id,))
    return [{"id": i, "name": n, "email": e} for i, n, e in rows]


# ------------------------------------------------------------------ libraries with shared questions
@dataclasses.dataclass
class Origin:
    owner_id: int
    owner_name: str
    original_id: str
    library: Library


_owner_libs: dict[Path, Library] = {}
_owner_lock = threading.Lock()


def _owner_lib(root: Path) -> Library:
    with _owner_lock:
        L = _owner_libs.get(root)
        if L is None:
            L = _owner_libs[root] = Library(root)
    L.refresh()
    return L


def _signature(q: Question) -> tuple:
    return (q.course, q.topic, q.body.strip(), q.solution_tex.strip())


class SharedLibrary(Library):
    """The viewer's own library plus the questions colleagues shared with them (read-only, suffixed ids)."""

    def __init__(self, own: Library, viewer: auth.User, include_own: bool = True):
        super().__init__(own.root)
        self.own = own
        self.viewer = viewer
        self.include_own = include_own
        self.origins: dict[str, Origin] = {}

    def _load_all(self) -> dict[str, Question]:
        if self._cache is not None:
            return self._cache
        own = self.own._load_all()
        qs: dict[str, Question] = dict(own) if self.include_own else {}
        seen = {_signature(q) for q in own.values()}  # skip copies identical to one of mine (starter bank)
        s = auth.store()
        origins: dict[str, Origin] = {}
        for owner_id, targets in visible_shares(self.viewer).items():
            owner = s.user_by_id(owner_id)
            if not owner:
                continue
            olib = _owner_lib(auth.library_root(owner))
            for q in olib._load_all().values():
                if "*" not in targets and q.id not in targets:
                    continue
                if q.id not in targets and _signature(q) in seen:
                    continue  # whole-bank share: skip exact copies of my questions (starter bank)
                seen.add(_signature(q))
                nid = shared_id(q.id, owner_id)
                qs[nid] = dataclasses.replace(q, id=nid, name=f"{q.name}{SUFFIX}{owner_id}", history=[])
                origins[nid] = Origin(owner_id, owner_label(owner, self.viewer), q.id, olib)
        self.origins = origins
        self._errors = self.own._errors
        self._cache = qs
        return qs

    def topics(self, course: str) -> list[str]:
        out = set(super().topics(course)) if self.include_own else set()
        sources = set(self.course_sources(course))
        out |= {q.topic for q in self._load_all().values() if q.course in sources}
        return sorted(out)

    def copy_figures(self, names: list[str], dest: Path) -> list[str]:
        missing = super().copy_figures(names, dest)
        if not missing:
            return []
        self._load_all()
        still = []
        libs = {id(o.library): o.library for o in self.origins.values()}.values()
        for n in missing:
            for ol in libs:
                src = ol.figures_dir / Path(n).name
                if src.exists():
                    shutil.copy2(src, dest / "Figures" / src.name)
                    break
            else:
                still.append(n)
        return still

    def save_question(self, q: Question, **kw: Any) -> Path:
        if split_shared_id(q.id):
            raise auth.AuthError(403, "Question partagée : copiez-la dans votre banque pour la modifier.")
        return self.own.save_question(q, **kw)

    def delete_question(self, qid: str, **kw: Any) -> str:
        if qid in self.origins or split_shared_id(qid):
            raise auth.AuthError(403, "Question partagée : seul son auteur peut la supprimer.")
        return self.own.delete_question(qid, **kw)


class CachedColleaguesLibrary(SharedLibrary):
    """Desktop app connected to a server: my library plus the colleagues' questions the last synchronisation
    brought (sync.cached_colleagues), read-only like on the server."""

    def __init__(self, own: Library, folders: list[tuple[int, str, Path]]):
        super().__init__(own, None)  # type: ignore[arg-type]
        self.folders = folders

    def _load_all(self) -> dict[str, Question]:
        if self._cache is not None:
            return self._cache
        own = self.own._load_all()
        qs: dict[str, Question] = dict(own)
        seen = {_signature(q) for q in own.values()}
        origins: dict[str, Origin] = {}
        for owner_id, name, folder in self.folders:
            olib = _owner_lib(folder)
            for q in olib._load_all().values():
                if _signature(q) in seen:
                    continue
                seen.add(_signature(q))
                nid = shared_id(q.id, owner_id)
                qs[nid] = dataclasses.replace(q, id=nid, name=f"{q.name}{SUFFIX}{owner_id}", history=[])
                origins[nid] = Origin(owner_id, name, q.id, olib)
        self.origins = origins
        self._errors = self.own._errors
        self._cache = qs
        return qs


def copy_to_own(view: SharedLibrary, qid: str) -> str:
    """Copy a shared question (and its figures) into the viewer's bank. Returns the new id."""
    view._load_all()
    origin = view.origins.get(qid)
    if not origin:
        raise auth.AuthError(404, "Question partagée introuvable")
    src = origin.library.get(origin.original_id)
    own = view.own
    name, n = src.name, 1
    while (own.questions_dir / src.course / src.topic / f"{name}.yaml").exists():
        n += 1
        name = f"{src.name}_{n}"
    src_dir = origin.library.questions_dir / src.course / src.topic
    dst_dir = own.questions_dir / src.course / src.topic
    dst_dir.mkdir(parents=True, exist_ok=True)
    for ext in (".yaml", ".tex"):
        shutil.copy2(src_dir / f"{src.name}{ext}", dst_dir / f"{name}{ext}")
    if src.solution_file and (src_dir / src.solution_file).exists():
        target = src.solution_file.replace(src.name, name, 1) if src.solution_file.startswith(src.name) else src.solution_file
        shutil.copy2(src_dir / src.solution_file, dst_dir / target)
        if target != src.solution_file:
            import yaml
            y = dst_dir / f"{name}.yaml"
            meta = yaml.safe_load(y.read_text(encoding="utf-8")) or {}
            meta.setdefault("solution", {})["file"] = target
            y.write_text(yaml.safe_dump(meta, allow_unicode=True, sort_keys=False), encoding="utf-8")
    own.figures_dir.mkdir(parents=True, exist_ok=True)
    for f in src.figures:
        sp = origin.library.figures_dir / Path(f).name
        if sp.exists() and not (own.figures_dir / sp.name).exists():
            shutil.copy2(sp, own.figures_dir / sp.name)
    own.reload()
    return f"{src.course}/{src.topic}/{name}"
