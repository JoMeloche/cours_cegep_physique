r"""Questions of a Moodle question bank -> questions of our bank, without any AI.

Two files Moodle gives a teacher:
  - « Format XML Moodle » (Banque de questions › Exporter), the format our own export (moodle.py) writes;
  - a backup of the course, of a quiz or of a question bank (.mbz), whose questions.xml holds the questions.
Moodle has no web service that gives the questions of a bank, so there is no import from its address alone.

Each question becomes an entry of the YAML that doc_import reads, so the preview, the compile check, the edits and the
saving are those of the document import:
    choix multiple (one answer), vrai/faux, calculée à choix multiples  -> conceptuel
    calculée, calculée simple     -> développement, its wildcards as variables, its formula as the answer
    numérique, réponse courte, composition, appariement, cloze, choix multiple à plusieurs réponses -> développement
"""
from __future__ import annotations

import ast
import base64
import binascii
import hashlib
import html
import json
import math
import re
import tarfile
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterator
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from . import expr as E
from . import import_vars as IV
from .doc_import import DocImage, ImportError_, _image_name, _usable_image
from .htmltex import Converter, escape, one_line
from .values import fmt_plain

EXTENSIONS = {".xml", ".mbz"}
MAX_XML = 300 * 1024 * 1024          # one XML file, uncompressed
MAX_UNPACKED = 8 * 1024 ** 3         # everything read in a backup (a compression bomb stops here)
MAX_PICTURE = 25 * 1024 * 1024
MAX_QUESTIONS = 5000
_BROKEN = "Sauvegarde Moodle illisible (fichier incomplet ou d'un autre format)."

TYPES = {"multichoice": "choix multiple", "truefalse": "vrai/faux", "numerical": "numérique",
         "calculated": "calculée", "calculatedsimple": "calculée simple", "calculatedmulti": "calculée à choix multiples",
         "shortanswer": "réponse courte", "essay": "composition", "match": "appariement", "multianswer": "cloze"}
OTHER = {"description": "description (texte sans question)", "random": "question aléatoire",
         "randomsamatch": "appariement aléatoire", "gapselect": "mots manquants", "ddwtos": "glisser-déposer sur texte",
         "ddimageortext": "glisser-déposer sur image", "ddmarker": "marqueurs à déposer", "ordering": "mise en ordre"}


# ------------------------------------------------------------------ the questions, whatever the file
@dataclass
class Text:
    html: str = ""
    fmt: str = "html"
    files: dict[str, str] = field(default_factory=dict)      # file name -> key of its bytes (sha1)


@dataclass
class Answer:
    text: Text
    fraction: float = 0.0                                     # percent
    tolerance: float = 0.0


@dataclass
class Dataset:
    lo: float
    hi: float
    decimals: int
    items: list[float] = field(default_factory=list)


@dataclass
class Raw:
    kind: str
    name: str
    category: str = ""
    text: Text = field(default_factory=Text)
    feedback: Text = field(default_factory=Text)
    grade: float = 1.0
    answers: list[Answer] = field(default_factory=list)
    single: bool = True
    shuffle: bool = True
    units: list[tuple[float, str]] = field(default_factory=list)
    datasets: dict[str, Dataset] = field(default_factory=dict)
    pairs: list[tuple[Text, str]] = field(default_factory=list)
    grader: Text = field(default_factory=Text)


@dataclass
class Bank:
    """What the file holds: its questions, those left out (type, name) and the bytes of the images."""
    questions: list[Raw] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    blobs: dict[str, bytes] = field(default_factory=dict)


def _txt(el: ET.Element | None, path: str = "", default: str = "") -> str:
    v = (el.findtext(path) if path else el.text) if el is not None else None
    return default if v is None or v == "$@NULL@$" else v


def _float(v: Any, default: float = 0.0) -> float:
    try:
        x = float(str(v).strip().replace(",", "."))
    except (TypeError, ValueError):
        return default
    return x if math.isfinite(x) else default


def _category(parts: list[str]) -> str:
    """« $course$/top/Ondes/Doppler » → « Ondes / Doppler »."""
    parts = [html.unescape(p).strip() for p in parts]
    return " / ".join(p for i, p in enumerate(parts)
                      if p and not re.fullmatch(r"\$\w+\$", p) and not (p.lower() == "top" and i < 2))


def _root(data: bytes) -> ET.Element:
    if re.search(rb"<!(DOCTYPE|ENTITY)", data[:4096]):
        raise ImportError_("Fichier XML refusé : il contient une déclaration DOCTYPE, que Moodle n'écrit pas.")
    try:
        return ET.fromstring(data)
    except (ET.ParseError, ValueError, LookupError) as exc:
        raise ImportError_(f"Fichier XML illisible : {exc}") from exc


def _dataset(options: list[str], items: list[float]) -> Dataset:
    lo, hi, dec = ([_float(x, math.nan) for x in options] + [math.nan] * 3)[:3]
    decimals = 0 if math.isnan(dec) else max(0, min(9, int(dec)))
    if not lo < hi and items:
        lo, hi = min(items), max(items)
    return Dataset(0.0 if math.isnan(lo) else lo, 0.0 if math.isnan(hi) else hi, decimals, items)


# ---- « Format XML Moodle »
def _xml_text(el: ET.Element | None, bank: Bank) -> Text:
    if el is None:
        return Text()
    files = {}
    for f in el.findall("file"):
        name, raw = f.get("name") or "", (f.text or "").strip()
        if name and raw:
            try:
                blob = base64.b64decode(raw)
            except (binascii.Error, ValueError):
                continue
            key = hashlib.sha1(blob).hexdigest()
            bank.blobs[key] = blob
            files[name] = key
    return Text(_txt(el, "text", _txt(el).strip()), el.get("format") or "html", files)


def _read_xml(data: bytes) -> Bank:
    root = _root(data)
    if root.tag != "quiz":
        raise ImportError_("Ce fichier XML n'est pas un export de questions de Moodle : dans Moodle, choisissez "
                           "« Format XML Moodle » à la page Banque de questions › Exporter.")
    bank, category = Bank(), ""
    for q in root.findall("question"):
        kind = q.get("type") or ""
        if kind == "category":
            category = _category([p.replace("//", "/") for p in re.split(r"(?<!/)/(?!/)", _txt(q, "category/text"))])
            continue
        name = one_line(_txt(q, "name/text"))
        if kind not in TYPES:
            bank.skipped.append((kind, name))
            continue
        r = Raw(kind, name, category, _xml_text(q.find("questiontext"), bank), _xml_text(q.find("generalfeedback"), bank),
                _float(_txt(q, "defaultgrade"), 1.0))
        r.single = _txt(q, "single", "true").strip().lower() in ("true", "1")
        r.shuffle = _txt(q, "shuffleanswers", "true").strip().lower() in ("true", "1")
        r.grader = _xml_text(q.find("graderinfo"), bank)
        for a in q.findall("answer"):
            r.answers.append(Answer(_xml_text(a, bank), _float(a.get("fraction")), _float(_txt(a, "tolerance"))))
        r.units = [(_float(_txt(u, "multiplier"), 1.0), _txt(u, "unit_name").strip()) for u in q.findall("units/unit")]
        for d in q.findall("dataset_definitions/dataset_definition"):
            r.datasets[_txt(d, "name/text").strip()] = _dataset(
                [_txt(d, f"{k}/text") for k in ("minimum", "maximum", "decimals")],
                [_float(_txt(i, "value")) for i in d.findall("dataset_items/dataset_item")])
        r.pairs = [(_xml_text(s, bank), _txt(s, "answer/text")) for s in q.findall("subquestion")]
        bank.questions.append(r)
    return bank


# ---- a backup (.mbz: a gzipped tar, or a zip for the old ones)
def _members(f: BinaryIO, zipped: bool) -> Iterator[tuple[str, int, Callable[[], bytes]]]:
    """(name, size, read) of each file of the archive, in order; nothing is written on the disk."""
    f.seek(0)
    total = 0
    if zipped:
        with zipfile.ZipFile(f) as z:
            for i in z.infolist():
                if not i.is_dir():
                    yield i.filename, i.file_size, lambda i=i: z.read(i)
        return
    with tarfile.open(fileobj=f, mode="r|gz") as t:
        for m in t:
            total += m.size
            if total > MAX_UNPACKED:
                raise ImportError_("Cette sauvegarde est trop grosse une fois décompressée. Exportez plutôt la "
                                   "banque de questions en « Format XML Moodle ».")
            if m.isfile():
                yield m.name, m.size, lambda m=m: t.extractfile(m).read()


def _read_mbz(f: BinaryIO, zipped: bool) -> Bank:
    xml: dict[str, bytes] = {}
    for name, size, read in _members(f, zipped):
        name = name.removeprefix("./")
        if name in ("questions.xml", "files.xml"):
            if size > MAX_XML:
                raise ImportError_(f"{name} est trop gros dans cette sauvegarde.")
            xml[name] = read()
    if "questions.xml" not in xml:
        raise ImportError_("Cette sauvegarde ne contient pas de banque de questions. Dans Moodle, cochez « Inclure la "
                           "banque de questions » en faisant la sauvegarde.")
    files: dict[tuple[str, str], dict[str, str]] = {}
    for x in _root(xml["files.xml"]).findall("file") if "files.xml" in xml else []:
        comp, name = _txt(x, "component"), _txt(x, "filename")
        if (comp == "question" or comp.startswith("qtype_")) and name not in ("", "."):
            files.setdefault((_txt(x, "filearea"), _txt(x, "itemid")), {})[name] = _txt(x, "contenthash")
    bank = _backup_questions(_root(xml["questions.xml"]), files)
    wanted = {k for q in bank.questions for t in _texts(q) for k in t.files.values()}
    if wanted:
        for name, size, read in _members(f, zipped):
            key = name.rsplit("/", 1)[-1]
            if key in wanted and "files/" in name and size <= MAX_PICTURE:
                bank.blobs[key] = read()
    return bank


def _texts(q: Raw) -> list[Text]:
    return [q.text, q.feedback, q.grader, *(a.text for a in q.answers), *(t for t, _ in q.pairs)]


_FORMATS = {"0": "moodle_auto_format", "1": "html", "2": "plain_text", "4": "markdown"}


def _backup_questions(root: ET.Element, files: dict[tuple[str, str], dict[str, str]]) -> Bank:
    bank = Bank()
    cats = {c.get("id"): c for c in root.findall("question_category")}

    def path(c: ET.Element) -> str:
        names: list[str] = []
        seen: set[str | None] = set()
        cur: ET.Element | None = c
        while cur is not None and cur.get("id") not in seen:
            seen.add(cur.get("id"))
            names.insert(0, _txt(cur, "name"))
            cur = cats.get(_txt(cur, "parent"))
        return _category(names)

    def text(el: ET.Element | None, tag: str, area: str, item: str | None) -> Text:
        return Text(_txt(el, tag), _FORMATS.get(_txt(el, tag + "format", "1"), "html"), files.get((area, item or ""), {}))

    for c in cats.values():
        category = path(c)
        found: list[ET.Element] = []
        for entry in c.findall("question_bank_entries/question_bank_entry"):      # 4.0 and later: the last version
            versions = entry.findall("question_version/question_versions")
            versions = [v for v in versions if _txt(v, "status") != "hidden"]
            if versions:
                found += max(versions, key=lambda v: _float(_txt(v, "version"))).findall("questions/question")
        found += [q for q in c.findall("questions/question") if _txt(q, "hidden") != "1"]   # before 4.0
        by_id = {q.get("id"): q for q in c.iter("question") if q.get("id")}
        for q in found:
            if _txt(q, "parent", "0") not in ("", "0"):       # a piece of a cloze question
                continue
            kind, name, qid = _txt(q, "qtype"), one_line(html.unescape(_txt(q, "name"))), q.get("id")
            if kind not in TYPES:
                bank.skipped.append((kind, name))
                continue
            r = Raw(kind, name, category, text(q, "questiontext", "questiontext", qid),
                    text(q, "generalfeedback", "generalfeedback", qid), _float(_txt(q, "defaultmark"), 1.0))
            p = q.find(f"plugin_qtype_{kind}_question")
            if p is not None:
                _backup_plugin(r, p, text, by_id)
            bank.questions.append(r)
    return bank


def _backup_plugin(r: Raw, p: ET.Element, text: Callable[..., Text], by_id: dict[str | None, ET.Element]) -> None:
    tolerance = {_txt(x, "answer"): _float(_txt(x, "tolerance"))
                 for x in [*p.iter("numerical_record"), *p.iter("calculated_record")]}
    for a in p.findall("answers/answer"):
        r.answers.append(Answer(text(a, "answertext", "answer", a.get("id")), _float(_txt(a, "fraction")) * 100,
                                tolerance.get(a.get("id") or "", 0.0)))
    for opts in [*p.findall("multichoice"), *p.iter("calculated_option")]:
        r.single, r.shuffle = _txt(opts, "single", "1") == "1", _txt(opts, "shuffleanswers", "1") == "1"
    tf = p.find("truefalse")
    if tf is not None:                                        # the order and the language of the answers vary
        right = next((a.fraction for a, x in zip(r.answers, p.findall("answers/answer"))
                      if x.get("id") == _txt(tf, "trueanswer")), 0.0)
        r.answers = [Answer(Text("true"), right), Answer(Text("false"), 100 - right)]
    r.units = [(_float(_txt(u, "multiplier"), 1.0), _txt(u, "unit").strip()) for u in p.iter("numerical_unit")]
    for d in p.iter("dataset_definition"):
        r.datasets[_txt(d, "name").strip()] = _dataset(_txt(d, "options").split(":")[1:],
                                                       [_float(_txt(i, "value")) for i in d.iter("dataset_item")])
    essay = p.find("essay")
    if essay is not None:
        r.grader = text(essay, "graderinfo", "graderinfo", None)
    for m in p.findall("matches/match"):
        r.pairs.append((text(m, "questiontext", "subquestion", m.get("id")), _txt(m, "answertext")))
    seq = p.find("multianswer")
    if seq is not None:                                       # {#1} stands for the code of the first piece
        ids = [x for x in _txt(seq, "sequence").split(",")]

        def code(m: re.Match) -> str:
            i = int(m.group(1)) - 1
            return _txt(by_id.get(ids[i]), "questiontext") if 0 <= i < len(ids) else ""
        r.text.html = re.sub(r"\{#(\d+)\}", code, r.text.html)


def read_bank(name: str, f: BinaryIO) -> Bank:
    """The questions of a Moodle file, from its content (its extension may have been changed)."""
    f.seek(0)
    head = f.read(4)
    if head[:2] == b"\x1f\x8b" or head == b"PK\x03\x04":
        try:
            bank = _read_mbz(f, head[:2] == b"PK")
        except (tarfile.TarError, zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError) as exc:
            raise ImportError_(_BROKEN) from exc
    elif name.lower().endswith(".mbz"):
        raise ImportError_(_BROKEN)
    else:
        f.seek(0)
        data = f.read(MAX_XML + 1)
        if len(data) > MAX_XML:
            raise ImportError_("Fichier XML trop gros : exportez une catégorie à la fois.")
        if b"<" not in data[:200]:
            raise ImportError_("Ce fichier n'est pas un export de Moodle en « Format XML Moodle » ni une sauvegarde .mbz.")
        bank = _read_xml(data.lstrip(b"\r\n\t "))
    if not bank.questions and not bank.skipped:
        raise ImportError_("Aucune question dans ce fichier.")
    if len(bank.questions) > MAX_QUESTIONS:
        raise ImportError_(f"Trop de questions ({len(bank.questions)}, au plus {MAX_QUESTIONS}) : exportez une catégorie "
                           "à la fois.")
    return bank


# ------------------------------------------------------------------ formulas of calculated questions
class Formula(ValueError):
    pass


_WILD = re.compile(r"\{([^{}=][^{}]*)\}")
_BANK_FUNCS = {"rad2deg": "deg", "deg2rad": "rad", **{f: f for f in (
    "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "exp", "log", "log10", "abs", "floor", "ceil")}}
_FP_FUNCS = {"log": "ln", **{f: f for f in ("sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "exp", "abs", "floor",
                                            "ceil", "round", "min", "max")}}


def formula(source: str, var: Callable[[str], str], *, tex: bool = False) -> str:
    """A Moodle formula in the bank's syntax (`expr`), or in that of \\fpeval with `tex`."""
    names: list[str] = []

    def wild(m: re.Match) -> str:
        names.append(m.group(1).strip())
        return f" w_{len(names) - 1}_ "
    src = _WILD.sub(wild, source.strip().lstrip("=")).strip()
    try:
        tree = ast.parse(src, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise Formula(source) from exc
    pw = "^" if tex else "**"

    def go(n: ast.AST) -> str:
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return repr(n.value)
        if isinstance(n, ast.Name) and (m := re.fullmatch(r"w_(\d+)_", n.id)):
            return var(names[int(m.group(1))])
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return ("(-" if isinstance(n.op, ast.USub) else "(") + go(n.operand) + ")"
        if isinstance(n, ast.BinOp):
            op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: pw}.get(type(n.op))
            if op:
                return f"({go(n.left)}{op}{go(n.right)})"
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            f, a = n.func.id.lower(), [go(x) for x in n.args]
            if f == "pi" and not a:
                return "pi"
            if f == "pow" and len(a) == 2:
                return f"(({a[0]}){pw}({a[1]}))"
            if tex and len(a) == 1 and f in ("rad2deg", "deg2rad", "log10"):
                return {"rad2deg": f"(({a[0]})*180/pi)", "deg2rad": f"(({a[0]})*pi/180)", "log10": f"(ln({a[0]})/ln(10))"}[f]
            known = _FP_FUNCS if tex else _BANK_FUNCS
            if f in known and (len(a) == 1 or tex and a and f in ("round", "min", "max")):
                return f"{known[f]}({','.join(a)})"
        raise Formula(source)

    out = go(tree.body)
    return out[1:-1] if isinstance(tree.body, ast.BinOp) else out


# ------------------------------------------------------------------ one question -> one entry of the YAML
def _ascii_name(name: str) -> str:
    greek = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "Δ": "Delta", "ε": "epsilon", "θ": "theta",
             "λ": "lam", "μ": "mu", "µ": "mu", "ρ": "rho", "σ": "sigma", "φ": "phi", "ω": "omega", "Ω": "Omega"}
    s = unicodedata.normalize("NFKD", "".join(greek.get(c, c) for c in name)).encode("ascii", "ignore").decode()
    s = re.sub(r"\W+", "_", s).strip("_")
    return s if s[:1].isalpha() else "x" + s


_UNIT_CHARS = {"µ": r"\micro ", "μ": r"\micro ", "Ω": r"\ohm ", "Ω": r"\ohm ", "°C": r"\degreeCelsius ",
               "°": r"\degree ", "%": r"\percent ", "²": "^2", "³": "^3", "⁻": "^-", "¹": "1", "·": ".", "*": ".",
               "−": "-", "⋅": "."}


def unit_tex(unit: str) -> str:
    """A unit typed in Moodle as siunitx reads it, « » when it is not one."""
    u = unit.strip()
    for a, b in _UNIT_CHARS.items():
        u = u.replace(a, b)
    u = re.sub(r"\^-\^?(\d)", r"^{-\1}", u).strip()
    if re.fullmatch(r"(?:\\(?:micro|ohm|degreeCelsius|degree|percent) ?|[A-Za-z0-9/. ()]|\^\{?-?\d\}?)+", u):
        return re.sub(r"(?<=[A-Za-z]) +(?=[A-Za-z])", ".", u) if "\\" not in u else u
    return ""


def _qty(value: str, unit: str) -> str:
    return rf"\qty{{{value}}}{{{unit}}}" if unit else rf"\num{{{value}}}"


_NUMBER = re.compile(r"^[-+−]?\d*[.,]?\d+(?:[eE][-+]?\d+)?$")
_CLOZE = re.compile(r"\{(\d*):([A-Z_]+):((?:\\.|[^\\}])*)\}", re.S)
_BLANK = r"\underline{\hspace{2.5cm}}"


class _One:
    """The conversion of one question."""

    def __init__(self, r: Raw, image: Callable[[Text, str], int | None]):
        self.r, self.notes, self._img = r, [], image
        self.text = Text()
        self.names: dict[str, str] = {}
        self.fixed: dict[str, float] = {}
        self.conv = Converter(lambda src: self._img(self.text, src), self._value if r.datasets else None,
                              self._computed if r.datasets else None)

    # ---- texts
    def tex(self, t: Text) -> str:
        self.text = t
        return self.conv.convert(t.html, t.fmt)

    def line(self, t: Text) -> str:
        return one_line(self.tex(t))

    def choice(self, t: Text) -> str:
        """A choice, never empty: a dropped one would shift the letter of the right answer."""
        s = self.line(t)
        return ("{}" if s.startswith("[") else "") + s if s else r"\fbox{Choix à compléter}"   # \choice [x] is a label

    def note(self, s: str) -> None:
        if s not in self.notes:
            self.notes.append(s)

    # ---- wildcards
    def _value(self, name: str) -> str | None:
        name = name.strip()
        if name in self.fixed:
            return rf"\num{{{fmt_plain(self.fixed[name])}}}"
        return rf"\num{{\v{{{self.names[name]}}}}}" if name in self.names else None

    def _fp_var(self, name: str) -> str:
        if name in self.fixed:
            return f"({self.fixed[name]!r})"
        if name in self.names:
            return rf"\v{{{self.names[name]}}}"
        raise Formula(name)

    def _bank_var(self, name: str) -> str:
        if name in self.fixed:
            return f"({self.fixed[name]!r})"
        if name in self.names:
            return self.names[name]
        raise Formula(name)

    def _computed(self, source: str) -> str:
        try:
            return rf"\num[round-mode=figures,round-precision=3]{{\fpeval{{{formula(source, self._fp_var, tex=True)}}}}}"
        except Formula:
            self.note(f"La formule « {source.strip()[:60]} » n'a pas pu être convertie : à récrire dans l'énoncé.")
            return r"\fbox{" + escape(source.strip()) + "}"

    def _wildcards(self) -> dict[str, Any]:
        """The wildcards as variables; or all fixed to one set of Moodle's values when some go together."""
        r = self.r
        used_text = {m.strip() for t in _texts(r) if t is not r.feedback for m in _WILD.findall(t.html)
                     } if r.kind == "calculatedmulti" else {m.strip() for m in _WILD.findall(r.text.html)}
        used_text |= {m.strip() for c in re.findall(r"\{=((?:[^{}]|\{[^{}]*\})*)\}", r.text.html) for m in _WILD.findall(c)}
        in_formula = {m.strip() for a in r.answers for m in _WILD.findall(a.text.html)}
        ds = {n: d for n, d in r.datasets.items() if n in used_text | in_formula}
        varying = {n for n, d in ds.items() if d.lo < d.hi}
        hidden = varying - used_text
        # r1, r2… of our own export: numbers computed from the others, so not free either
        linked = {n for n in varying - in_formula if re.fullmatch(r"r\d+", n)}
        why = ""
        if hidden or linked:
            why = f"la valeur de {', '.join(sorted(hidden | linked))} dépend des autres"
        else:
            taken = set(IV.RESERVED)
            for n in ds:
                base = _ascii_name(n)
                self.names[n] = IV._name(base, taken)
                taken.add(self.names[n])
            try:
                for a in r.answers:
                    if r.kind != "calculatedmulti" and a.fraction >= 100:
                        E.parse(formula(a.text.html, self._bank_var), set(self.names.values()))
            except (Formula, E.ExprError):
                why = "la formule de la réponse n'a pas d'équivalent ici"
        if why:
            self.names = {}
            self.fixed = {n: d.items[0] if d.items else round((d.lo + d.hi) / 2, d.decimals) for n, d in ds.items()}
            self.note(f"Importée avec un seul jeu de valeurs : {why}.")
            return {}
        out: dict[str, Any] = {}
        for n, d in ds.items():
            if not d.lo < d.hi:
                out[self.names[n]] = {"type": "choice", "values": [_plain(d.lo)]}
            elif d.decimals:
                out[self.names[n]] = {"type": "decimal", "min": d.lo, "max": d.hi, "step": _plain(10.0 ** -d.decimals),
                                      "decimals": d.decimals}
            else:
                out[self.names[n]] = {"type": "integer", "min": math.ceil(d.lo), "max": math.floor(d.hi), "step": 1}
            if d.lo < d.hi and d.items:
                out[self.names[n]]["value"] = fmt_plain(d.items[0])
        return out

    # ---- the question
    def item(self) -> dict[str, Any]:
        r = self.r
        out: dict[str, Any] = {"title": r.name or "Question"}
        if r.grade > 1:
            out["points"] = _plain(r.grade)
        variables = self._wildcards() if r.datasets else {}
        if variables:
            out["variables"] = variables
        kind = {"calculatedsimple": "calculated"}.get(r.kind, r.kind)
        if kind in ("multichoice", "calculatedmulti") and (
                not r.single or sum(a.fraction >= 99.9 for a in r.answers) != 1):
            kind = "multiresponse"
        getattr(self, "_" + kind)(out)
        notes = self.notes + [n for n in self.conv.notes if n not in self.notes]
        if notes:
            out["notes"] = notes
        return out

    def _finish(self, out: dict[str, Any], answer: str) -> None:
        """A développement question: its solution is Moodle's general feedback, then the answer."""
        out["type"] = "developpement"
        fb = self.tex(self.r.feedback)
        out["solution"] = "\n\n".join(x for x in (fb, answer) if x)

    def _choices(self, out: dict[str, Any], choices: list[str], right: int) -> None:
        out.update(type="conceptuel", choices=choices, answer=chr(65 + right))
        fb = self.tex(self.r.feedback)
        if fb:
            out["explanation"] = fb

    def _multichoice(self, out: dict[str, Any]) -> None:
        out["body"] = self.tex(self.r.text)
        answers = [a for a in self.r.answers if a.text.html.strip()][:26]
        choices = [self.choice(a.text) for a in answers]
        self._choices(out, choices, next((i for i, a in enumerate(answers) if a.fraction >= 99.9), 0))
        if not self.r.shuffle:
            out["pin_last"] = len(choices)

    _calculatedmulti = _multichoice

    def _truefalse(self, out: dict[str, Any]) -> None:
        out["body"] = self.tex(self.r.text)
        true = next((a.fraction for a in self.r.answers if a.text.html.strip().lower() == "true"), 0.0)
        self._choices(out, ["Vrai", "Faux"], 0 if true > 50 else 1)
        out["pin_last"] = 2

    def _multiresponse(self, out: dict[str, Any]) -> None:
        answers = [a for a in self.r.answers if a.text.html.strip()][:26]
        items = "\n".join(r"\item " + self.choice(a.text) for a in answers)
        out["body"] = (self.tex(self.r.text) + "\n\n" + (r"\textit{Choisissez toutes les bonnes réponses.}" + "\n"
                       if not self.r.single else "") + "\\begin{enumerate}[label=\\Alph*)]\n" + items + "\n\\end{enumerate}")
        right = [chr(65 + i) + ("" if a.fraction >= 99.9 or not self.r.single else f" ({_plain(round(a.fraction))} \\%)")
                 for i, a in enumerate(answers) if a.fraction > 0]
        self._finish(out, r"\textbf{Réponse :} " + (", ".join(right) or "aucune"))
        self.note("Choix multiple à plusieurs bonnes réponses : devient une question à développement.")

    def _unit(self) -> str:
        name = next((n for m, n in self.r.units if m == 1 and n), self.r.units[0][1] if self.r.units else "")
        tex = unit_tex(name)
        if name and not tex:
            self.note(f"Unité de la réponse à récrire : « {name} ».")
        return tex

    def _numerical(self, out: dict[str, Any]) -> None:
        out["body"] = self.tex(self.r.text)
        unit, shown = self._unit(), []
        for a in self.r.answers:
            v = one_line(html.unescape(a.text.html)).replace("−", "-").replace(",", ".")
            if a.fraction >= 99.9 and _NUMBER.match(v):
                shown.append(_qty(v, unit) + (rf" ($\pm$ {_qty(fmt_plain(a.tolerance), unit)})" if a.tolerance else ""))
        self._finish(out, r"\textbf{Réponse :} " + " ou ".join(shown) if shown else "")

    def _calculated(self, out: dict[str, Any]) -> None:
        out["body"] = self.tex(self.r.text)
        unit = self._unit()
        good = next((a.text.html for a in self.r.answers if a.fraction >= 99.9), "")
        answer = ""
        if good and self.fixed:
            src = _WILD.sub(lambda m: f"({self.fixed.get(m.group(1).strip(), 0.0)!r})", good)
            try:
                val = E.evaluate(formula(src, self._bank_var), {})
                answer = r"\textbf{Réponse :} " + _qty(f"{float(val):.4g}", unit)
            except (Formula, E.ExprError, TypeError, ValueError, OverflowError):
                self.note(f"Réponse à calculer : formule de Moodle « {good[:80]} ».")
        elif good:
            out["answers"] = {"a": {"expr": formula(good, self._bank_var), "unit": unit, "label": "Réponse"}}
            if self.r.feedback.html.strip():      # its written solution, then the answer computed for each version
                try:
                    answer = r"\textbf{Réponse :} \Res{" + formula(good, self._fp_var, tex=True) + "}{" + unit + "}"
                except Formula:
                    pass
        self._finish(out, answer)

    def _shortanswer(self, out: dict[str, Any]) -> None:
        out["body"] = self.tex(self.r.text)
        good = [escape(html.unescape(a.text.html).strip()) for a in self.r.answers if a.fraction >= 99.9]
        self._finish(out, r"\textbf{Réponse :} " + " ou ".join(good) if good else "")

    def _essay(self, out: dict[str, Any]) -> None:
        out["body"] = self.tex(self.r.text)
        self._finish(out, self.tex(self.r.grader))

    def _match(self, out: dict[str, Any]) -> None:
        options = sorted({one_line(html.unescape(a)) for _, a in self.r.pairs if a.strip()}, key=str.casefold)[:26]
        letter = {o: chr(65 + i) for i, o in enumerate(options)}
        asked = [(self.line(t), letter.get(one_line(html.unescape(a)), "?")) for t, a in self.r.pairs if t.html.strip()]
        out["body"] = (self.tex(self.r.text) + "\n\n\\begin{enumerate}\n"
                       + "\n".join(r"\item \underline{\hspace{1cm}} " + q for q, _ in asked) + "\n\\end{enumerate}\n"
                       + "\\begin{enumerate}[label=\\Alph*)]\n" + "\n".join(r"\item {}" + escape(o) for o in options)
                       + "\n\\end{enumerate}")
        self._finish(out, r"\textbf{Réponses :} " + ", ".join(f"{i}) {a}" for i, (_, a) in enumerate(asked, 1)))

    def _multianswer(self, out: dict[str, Any]) -> None:
        right: list[str] = []

        def blank(m: re.Match) -> str:
            kind, opts = m.group(2), []
            for a in re.split(r"(?<!\\)~", m.group(3)):
                a = re.split(r"(?<!\\)#", a)[0]
                p = re.match(r"\s*(?:(=)|%(-?[\d.]+)%)?(.*)", a, re.S)
                if p and p.group(3).strip():
                    good = 100.0 if p.group(1) else _float(p.group(2))
                    opts.append((re.sub(r"\\([}#~/\"\\])", r"\1", p.group(3)).strip(), good))
            if kind.startswith(("NUMERICAL", "NM")):
                shown = [(_qty(v.split(":")[0].replace(",", "."), "") if _NUMBER.match(v.split(":")[0]) else escape(v), g)
                         for v, g in opts]
            else:
                shown = [(one_line(Converter(lambda src: None).convert(v)), g) for v, g in opts]
            n = len(right) + 1
            right.append(f"{n}) " + (" ou ".join(v for v, g in shown if g >= 99.9) or "?"))
            if kind.startswith(("MULTICHOICE", "MC", "MULTIRESPONSE", "MR")):
                return self.conv.stash(rf"({n})~[\,{' / '.join(v for v, _ in shown)}\,]")
            return self.conv.stash(rf"({n})~{_BLANK}")
        t = self.r.text
        out["body"] = self.tex(Text(_CLOZE.sub(blank, t.html), t.fmt, t.files))
        self._finish(out, r"\textbf{Réponses :} " + " ; ".join(right) if right else "")


def _plain(x: float) -> int | float:
    return int(x) if float(x).is_integer() else float(f"{x:.12g}")


# ------------------------------------------------------------------ the file, kept until the questions are saved
class Import:
    """The converted questions and the images of one Moodle file, in a folder of the server until they are saved."""

    def __init__(self, folder: Path):
        self.dir = folder

    @classmethod
    def create(cls, folder: Path, name: str, f: BinaryIO) -> "Import":
        bank = read_bank(name, f)
        folder.mkdir(parents=True, exist_ok=True)
        numbers: dict[str, int] = {}
        images: list[dict[str, Any]] = []

        def image(t: Text, src: str) -> int | None:
            blob, ext = b"", ""
            m = re.match(r"data:image/([\w.+-]+);base64,(.*)", src, re.S)
            if m:
                try:
                    blob, ext = base64.b64decode(m.group(2)), "." + m.group(1).lower().split("+")[0]
                except (binascii.Error, ValueError):
                    return None
            elif src.startswith("@@PLUGINFILE@@"):
                file = unquote(src.split("?")[0].rsplit("/", 1)[-1])
                blob, ext = bank.blobs.get(t.files.get(file, ""), b""), Path(file).suffix.lower()
            if not blob or len(blob) > MAX_PICTURE:
                return None
            ext = ext if re.fullmatch(r"\.[a-z0-9]{1,5}", ext) else ""
            key = hashlib.sha1(blob).hexdigest()
            if key not in numbers:
                numbers[key] = len(numbers) + 1
                (folder / f"{numbers[key]}.bin").write_bytes(blob)
                images.append({"n": numbers[key], "ext": ext})
            return numbers[key]

        items = []
        for r in bank.questions:
            try:
                item = _One(r, image).item()
            except (Formula, ValueError, IndexError, RecursionError) as exc:   # one odd question must not stop the others
                item = {"title": r.name or "Question", "type": "developpement", "body": escape(re.sub(r"<[^>]+>", " ", r.text.html)),
                        "notes": [f"Conversion incomplète ({type(exc).__name__}) : comparez avec Moodle."]}
            items.append({"category": r.category, "kind": r.kind, "item": item})
        skipped: dict[str, list[str]] = {}
        for kind, title in bank.skipped:
            skipped.setdefault(OTHER.get(kind, kind or "type inconnu"), []).append(title)
        (folder / "bank.json").write_text(json.dumps(
            {"items": items, "images": images, "skipped": skipped}, ensure_ascii=False), encoding="utf-8")
        return cls(folder)

    def _data(self) -> dict[str, Any]:
        try:
            return json.loads((self.dir / "bank.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ImportError_("Ce fichier Moodle n'est plus sur le serveur : choisissez-le de nouveau.") from None

    def summary(self) -> dict[str, Any]:
        """The categories (in the file's order) with their question types, and what is left out."""
        data = self._data()
        cats: dict[str, dict[str, Any]] = {}
        for x in data["items"]:
            c = cats.setdefault(x["category"], {"path": x["category"], "count": 0, "types": {}})
            c["count"] += 1
            label = TYPES[x["kind"]]
            c["types"][label] = c["types"].get(label, 0) + 1
        return {"total": len(data["items"]), "categories": list(cats.values()),
                "skipped": [{"type": k, "count": len(v), "names": v[:20]} for k, v in data["skipped"].items()]}

    def questions(self, topics: dict[str, str]) -> list[dict[str, Any]]:
        """The entries of the chosen categories (path -> theme that receives them)."""
        return [{"title": x["item"]["title"], "topic": topics[x["category"]], **x["item"]}
                for x in self._data()["items"] if x["category"] in topics]

    def images(self, reply: str) -> list[DocImage]:
        """The images the questions of `reply` use, in a format pdflatex reads (converted once)."""
        wanted = {int(n) for n in re.findall(r"\[\s*Image\s+(\d+)", reply)}
        out = []
        for im in self._data()["images"]:
            n = im["n"]
            if n not in wanted:
                continue
            raw = (self.dir / f"{n}.bin").read_bytes()
            done = next(iter(self.dir.glob(f"{n}.ok.*")), None)
            if done is not None:
                usable: tuple[bytes, str] | None = (done.read_bytes(), done.suffix)
            else:
                usable = _usable_image(raw, _sniff(raw) or im["ext"])
                if usable:
                    (self.dir / f"{n}.ok{usable[1]}").write_bytes(usable[0])
            if usable:
                out.append(DocImage(n, _image_name(raw, usable[1]), usable[0]))
        return out


def _sniff(data: bytes) -> str:
    """The real format of an image (a .png that is a JPEG would stop pdflatex)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"GIF8":
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".svg" if b"<svg" in data[:2000] else ""


def default_topic(path: str, topics: list[str], slug: Callable[..., str]) -> str:
    """The theme of the course named like the category (its last level first), else one named after it."""
    parts = [p for p in path.split(" / ") if p and not re.match(r"(Défaut pour|Default for|Par défaut)", p, re.I)]
    known = {slug(t).casefold(): t for t in topics}
    for p in reversed(parts):
        if slug(p).casefold() in known:
            return known[slug(p).casefold()]
    return slug(parts[-1], "Importees") if parts else "Importees"
