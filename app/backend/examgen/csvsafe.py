"""CSV files the teacher opens in Excel or LibreOffice: a cell that starts with = + - @ (a student's name typed on a
phone, a name in an imported list) would run as a formula there (« CSV injection »). Such cells get a leading
apostrophe, which the spreadsheet shows as plain text; numbers (-2,5) and a lone « - » are left as they are."""
from __future__ import annotations

import csv
import re
from typing import Any, Iterable

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_NUMBER_RE = re.compile(r"^[+-]?\s*\d[\d\s]*([.,]\d+)?\s*%?$")


def cell(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(_FORMULA_START) and value != "-" and not _NUMBER_RE.match(value):
        return "'" + value
    return value


def unquote(value: str) -> str:
    """The value written by :func:`cell`, read back (a table exported here, filled, then imported)."""
    if value.startswith("'") and value[1:].startswith(_FORMULA_START):
        return value[1:]
    return value


class _Writer:
    def __init__(self, w: Any):
        self._w = w

    def writerow(self, row: Iterable[Any]) -> Any:
        return self._w.writerow([cell(v) for v in row])

    def writerows(self, rows: Iterable[Iterable[Any]]) -> None:
        for r in rows:
            self.writerow(r)


def writer(f: Any, **kw: Any) -> _Writer:
    return _Writer(csv.writer(f, **kw))
