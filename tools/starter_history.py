#!/usr/bin/env python3
"""Record every version the starter bank (questions/) ever had, from the git history.

    python tools/starter_history.py        (from the repository, with its full history: git fetch --unshallow)

Writes app/backend/examgen/data/starter_history.json: for each file of the starter bank, the short hashes of all its
past versions. A library seeded by an older version of the app still holds those versions; the app recognises them
as « banque intégrée » questions left untouched and brings them up to date (sources.upgrade_starter_copies) instead
of counting them in « Ma banque ».

Run it again after changing questions of the starter bank (the app also remembers, in each library, the versions it
has met at start-up, so a forgotten run only matters for libraries that skipped a version).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))
from examgen.sources import content_hash  # noqa: E402

OUT = ROOT / "app" / "backend" / "examgen" / "data" / "starter_history.json"
PARTS = ("questions",)


def git(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], input=data, capture_output=True, check=True).stdout


def main() -> None:
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        sys.exit("Historique incomplet : lancez d'abord  git fetch --unshallow")
    blobs: dict[str, set[str]] = {}
    for commit in git("rev-list", "HEAD", "--", *PARTS).split():
        for entry in git("ls-tree", "-r", "-z", commit.decode(), "--", *PARTS).split(b"\0"):
            if not entry:
                continue
            meta, path = entry.split(b"\t", 1)
            kind, sha = meta.split()[1:3]
            if kind == b"blob":
                blobs.setdefault(path.decode("utf-8"), set()).add(sha.decode())
    shas = sorted({s for v in blobs.values() for s in v})
    raw = git("cat-file", "--batch", data="".join(s + "\n" for s in shas).encode())
    content: dict[str, bytes] = {}
    pos = 0
    for sha in shas:   # each answer: "<sha> blob <size>\n<content>\n"
        eol = raw.index(b"\n", pos)
        size = int(raw[pos:eol].split()[2])
        content[sha] = raw[eol + 1:eol + 1 + size]
        pos = eol + 1 + size + 1
    out = {path: sorted({content_hash(path, content[s]) for s in v}) for path, v in sorted(blobs.items())}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)} : {len(out)} fichiers, {sum(map(len, out.values()))} versions")


if __name__ == "__main__":
    main()
