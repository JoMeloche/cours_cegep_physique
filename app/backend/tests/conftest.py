"""Shared test setup: a throwaway copy of the repository's question bank."""
import os
import shutil
from pathlib import Path

# The repository root holds the starter library (questions/, figures/, exams/, config.yaml).
# Set EXAMGEN_TEST_LIB to test against another library folder.
SRC = Path(os.environ.get("EXAMGEN_TEST_LIB", Path(__file__).resolve().parents[3]))
LIBRARY_PARTS = ("questions", "figures", "exams", "calendars", "echeanciers", "labs", "formulas", "plans_de_cours", "config.yaml")


def copy_library(dst: Path) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    for part in LIBRARY_PARTS:
        p = SRC / part
        if p.is_dir():
            shutil.copytree(p, dst / part)
        elif p.is_file():
            shutil.copy2(p, dst / part)
    return dst


import datetime as _dt
import functools as _ft

import pytest as _pytest


@_pytest.fixture()
def in_session(monkeypatch):
    """Student links expire after the échéancier's last date (A26 of the starter library ends 2026-12-18): the
    tests that open one check it as on a day of that session, not on the day the tests run."""
    from examgen import slides as SL
    monkeypatch.setattr(SL, "check_token", _ft.partial(SL.check_token, today=_dt.date(2026, 10, 1)))
