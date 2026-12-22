"""The lab bank: one LaTeX lab per file pair, like questions.

Files in the library:
    labs/<course>/<name>.yaml   title, default number, figures, the « travail à remettre » variants
    labs/<course>/<name>.tex    the lab itself (Buts, Matériel, Théorie, Manipulations, Analyse…)

A lab is printed with a header (course top left, session code such as A26 top right, « Laboratoire 8 :
Transferts de chaleur » centred) and an optional « Travail à remettre » box. The box text comes from one of
the lab's variants (e.g. « Fichier Excel » or « Rapport complet »), chosen per échéancier, so the same lab
can ask for different work from one semester to the next without being copied. Placeholders in the box
text are filled from the échéancier: <<date_remise>>, <<date_labo>>, <<numero>>, <<titre>>, <<session>>,
<<cours>>.

In the body, \\labsection{Buts} prints a section title in the lab style, and \\TravailARemettre places the
box somewhere else than at the end.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .model import NAME_RE

NO_BOX = "aucun"
DEFAULT_BOX_TITLE = "Travail à remettre"
WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre"]
SHARED_SUFFIX = "__p"
_BLANK = r"\rule{3.5cm}{0.4pt}"


class LabError(ValueError):
    pass


def check_name(v: Any, what: str) -> str:
    v = str(v or "").strip()
    if not v or not NAME_RE.match(v):
        raise LabError(f"{what} invalide : {v!r} (lettres, chiffres, - et _ seulement, sans accents ni espaces)")
    return v


def date_long_fr(d: dt.date) -> str:
    """'jeudi 8 mai'"""
    return f"{WEEKDAYS[d.weekday()]} {'1er' if d.day == 1 else d.day} {MONTHS[d.month - 1]}"


@dataclass
class GridItem:
    """One criterion of a lab's grading grid (grille d'évaluation)."""
    criterion: str                # « Tableau des mesures avec incertitudes »
    points: float
    description: str = ""         # what a complete answer looks like (plain text)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"criterion": self.criterion,
                             "points": int(self.points) if float(self.points).is_integer() else self.points}
        if self.description:
            d["description"] = self.description
        return d


# What a student may hand in, by the kind of file the teacher expects (« fichiers attendus » of a variant).
FILE_KINDS: dict[str, tuple[str, ...]] = {
    "pdf": (".pdf",),
    "excel": (".xlsx", ".xlsm", ".csv"),
    "image": (".png", ".jpg", ".jpeg", ".webp"),
    "texte": (".txt",),
}
FILE_KIND_LABELS = {"pdf": "PDF", "excel": "Excel", "image": "image", "texte": "texte"}


@dataclass
class BoxVariant:
    """One way of handing in a lab (« Rapport complet », « Fichier Excel »): the box text, the files expected and,
    when the marking differs, its own grading grid (None = the lab's grid)."""
    name: str
    text: str                     # LaTeX, with <<placeholders>>
    files: list[str] = field(default_factory=list)       # FILE_KINDS keys; empty = anything
    grid: list[GridItem] | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"name": self.name, "text": self.text}
        if self.files:
            d["fichiers"] = list(self.files)
        if self.grid is not None:
            d["grille"] = [c.to_dict() for c in self.grid]
        return d

    @property
    def extensions(self) -> set[str]:
        return {e for k in self.files for e in FILE_KINDS.get(k, ())}


def _files(raw: Any, variant: str) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    out = []
    for f in raw or []:
        k = str(f or "").strip().lower().lstrip(".")
        k = {"xlsx": "excel", "xlsm": "excel", "csv": "excel", "xls": "excel", "png": "image", "jpg": "image",
             "jpeg": "image", "txt": "texte"}.get(k, k)
        if k not in FILE_KINDS:
            raise LabError(f"Type de fichier inconnu pour la variante « {variant} » : {f!r} "
                           f"(choix : {', '.join(FILE_KINDS)})")
        if k not in out:
            out.append(k)
    return out


def _grid(raw: Any) -> list[GridItem]:
    out = []
    for g in raw or []:
        g = g or {}
        crit = str(g.get("criterion") or "").strip()
        if not crit:
            raise LabError("Chaque critère de la grille d'évaluation doit avoir un nom")
        try:
            pts = float(str(g.get("points", 0)).replace(",", "."))
        except ValueError as exc:
            raise LabError(f"Points invalides pour le critère « {crit} »") from exc
        if pts < 0:
            raise LabError(f"Points négatifs pour le critère « {crit} »")
        out.append(GridItem(crit, pts, str(g.get("description") or "").strip()))
    return out


@dataclass
class Lab:
    course: str
    name: str
    title: str
    body: str = ""
    number: int | None = None     # default number, used when no échéancier gives one
    duration_h: float | None = None
    figures: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    box_title: str = DEFAULT_BOX_TITLE
    variants: list[BoxVariant] = field(default_factory=list)
    default_variant: str = ""     # name of a variant, NO_BOX, or "" = the first variant
    grid: list[GridItem] = field(default_factory=list)   # grading grid, printed after the lab and sent to Moodle
    grid_print: bool = True       # print the grid at the end of the student's copy
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def grid_total(self) -> float:
        return sum(g.points for g in self.grid)

    @property
    def has_grid(self) -> bool:
        """A grid somewhere: the lab's, or one of its variants'."""
        return bool(self.grid) or any(v.grid for v in self.variants)

    def grid_for(self, variant: str | None) -> list[GridItem]:
        """The grid that marks this way of handing in: the variant's own, else the lab's."""
        v = self.variant(variant) if variant != NO_BOX else None
        return list(v.grid) if v is not None and v.grid is not None else list(self.grid)

    def for_variant(self, variant: str | None) -> "Lab":
        """This lab as marked for one variant: `grid` is that variant's grid (the rest of the app reads lab.grid)."""
        import dataclasses
        return dataclasses.replace(self, grid=self.grid_for(variant))

    def gradings(self) -> list[dict[str, Any]]:
        """Each way this lab can be marked: one entry per variant (its grid, own or the lab's), or the lab's grid
        alone when it has no variant. Only entries with a grid."""
        out = []
        for v in self.variants:
            g = self.grid_for(v.name)
            if g:
                out.append({"variant": v.name, "own_grid": v.grid is not None, "files": v.files,
                            "grid_total": sum(c.points for c in g), "n_criteria": len(g)})
        if not self.variants and self.grid:
            out.append({"variant": "", "own_grid": False, "files": [], "grid_total": self.grid_total,
                        "n_criteria": len(self.grid)})
        return out

    @property
    def id(self) -> str:
        return f"{self.course}/{self.name}"

    @classmethod
    def from_dict(cls, course: str, name: str, meta: dict[str, Any], body: str = "") -> "Lab":
        meta = dict(meta or {})
        title = str(meta.pop("title", "") or "").strip()
        num = meta.pop("number", None)
        if num in ("", None):
            number = None
        else:
            try:
                number = int(num)
            except (TypeError, ValueError) as exc:
                raise LabError(f"Numéro de laboratoire invalide : {num!r}") from exc
            if not 0 < number < 100:
                raise LabError(f"Numéro de laboratoire invalide : {number}")
        dur = meta.pop("duration_h", None)
        try:
            duration = float(str(dur).replace(",", ".")) if dur not in (None, "") else None
        except ValueError as exc:
            raise LabError(f"Durée invalide : {dur!r}") from exc
        box = meta.pop("remettre", None) or {}
        if isinstance(box, list):
            box = {"variants": box}
        variants = []
        for v in box.get("variants") or []:
            n = str((v or {}).get("name") or "").strip()
            if not n:
                raise LabError("Chaque variante du travail à remettre doit avoir un nom")
            if n.lower() == NO_BOX:
                raise LabError(f"« {NO_BOX} » est réservé : choisissez un autre nom de variante")
            if any(x.name == n for x in variants):
                raise LabError(f"Deux variantes du travail à remettre s'appellent « {n} »")
            vgrid = v.get("grille")
            if isinstance(vgrid, dict):
                vgrid = vgrid.get("criteria")
            variants.append(BoxVariant(n, str(v.get("text") or "").rstrip(), _files(v.get("fichiers"), n),
                                       _grid(vgrid) if vgrid is not None else None))
        default = str(box.get("default") or "").strip()
        if default and default != NO_BOX and default not in {v.name for v in variants}:
            raise LabError(f"Variante par défaut inconnue : {default!r}")
        grid_raw = meta.pop("grille", None) or {}
        if isinstance(grid_raw, list):
            grid_raw = {"criteria": grid_raw}
        grid = _grid(grid_raw.get("criteria"))
        grid_print = grid_raw.get("print", True) is not False
        figs = meta.pop("figures", None) or []
        tags = meta.pop("tags", None) or []
        return cls(course=check_name(course, "Cours"), name=check_name(name, "Nom"), title=title, body=body,
                   number=number, duration_h=duration, figures=[str(f) for f in figs], tags=[str(t) for t in tags],
                   box_title=str(box.get("title") or DEFAULT_BOX_TITLE).strip(), variants=variants,
                   default_variant=default, grid=grid, grid_print=grid_print, extra=meta)

    def meta_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title}
        if self.number is not None:
            out["number"] = self.number
        if self.duration_h:
            out["duration_h"] = int(self.duration_h) if float(self.duration_h).is_integer() else self.duration_h
        if self.figures:
            out["figures"] = self.figures
        if self.tags:
            out["tags"] = self.tags
        box: dict[str, Any] = {}
        if self.box_title != DEFAULT_BOX_TITLE:
            box["title"] = self.box_title
        if self.default_variant:
            box["default"] = self.default_variant
        box["variants"] = [v.to_dict() for v in self.variants]
        out["remettre"] = box
        if self.grid:
            g: dict[str, Any] = {"criteria": [c.to_dict() for c in self.grid]}
            if not self.grid_print:
                g["print"] = False
            out["grille"] = g
        out.update(self.extra)
        return out

    def summary(self) -> dict[str, Any]:
        return {"id": self.id, "course": self.course, "name": self.name, "title": self.title, "number": self.number,
                "duration_h": self.duration_h, "tags": self.tags, "figures": self.figures,
                "variants": [v.name for v in self.variants], "default_variant": self.default_variant,
                "grid_total": self.grid_total if self.grid else None,
                "gradings": self.gradings()}

    def full(self) -> dict[str, Any]:
        return {**self.summary(), "meta": self.meta_dict(), "body": self.body, "problems": self.problems()}

    def variant(self, choice: str | None) -> BoxVariant | None:
        """The box to print: a named variant, none (NO_BOX), or the lab's default."""
        choice = (choice or "").strip() or self.default_variant
        if choice == NO_BOX:
            return None
        if not choice:
            return self.variants[0] if self.variants else None
        return next((v for v in self.variants if v.name == choice), None)

    def problems(self) -> list[str]:
        out = []
        if not self.title:
            out.append("Le laboratoire n'a pas de titre")
        if not self.body.strip():
            out.append("Le texte du laboratoire est vide")
        if self.body.count("{") != self.body.count("}"):
            out.append("Accolades { } non équilibrées dans le texte")
        for v in self.variants:
            if v.text.count("{") != v.text.count("}"):
                out.append(f"Accolades {{ }} non équilibrées dans la variante « {v.name} »")
            if v.grid is not None and not v.grid:
                out.append(f"La variante « {v.name} » a une grille propre, mais sans critère")
        for m in re.findall(r"\\begin\{document\}|\\documentclass", self.body):
            out.append(f"Le texte ne doit pas contenir {m} : il est inséré dans le gabarit du laboratoire")
        return out


# ------------------------------------------------------------------ storage
class LabStore:
    def __init__(self, root: Path):
        self.dir = Path(root) / "labs"
        self.figures_dir = Path(root) / "figures"

    def path(self, course: str, name: str) -> Path:
        return self.dir / check_name(course, "Cours") / f"{check_name(name, 'Nom')}.yaml"

    def ids(self, course: str | None = None) -> list[tuple[str, str]]:
        if not self.dir.exists():
            return []
        pattern = f"{course}/*.yaml" if course else "*/*.yaml"
        if course and not NAME_RE.match(course):
            return []
        return [(p.parent.name, p.stem) for p in sorted(self.dir.glob(pattern))
                if NAME_RE.match(p.parent.name) and NAME_RE.match(p.stem)]

    def get(self, course: str, name: str) -> Lab:
        y = self.path(course, name)
        if not y.exists():
            raise FileNotFoundError(f"{course}/{name}")
        meta = yaml.safe_load(y.read_text(encoding="utf-8")) or {}
        t = y.with_suffix(".tex")
        body = t.read_text(encoding="utf-8") if t.exists() else ""
        return Lab.from_dict(course, name, meta, body)

    def get_id(self, lab_id: str) -> Lab:
        course, _, name = str(lab_id).partition("/")
        return self.get(course, name)

    def all(self, course: str | None = None) -> tuple[list[Lab], dict[str, str]]:
        labs, errors = [], {}
        for c, n in self.ids(course):
            try:
                labs.append(self.get(c, n))
            except (LabError, yaml.YAMLError, OSError, ValueError) as exc:
                errors[f"{c}/{n}"] = str(exc)
        return labs, errors

    def save(self, lab: Lab) -> Path:
        y = self.path(lab.course, lab.name)
        y.parent.mkdir(parents=True, exist_ok=True)
        y.write_text(yaml.safe_dump(lab.meta_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
        y.with_suffix(".tex").write_text(lab.body.rstrip() + "\n", encoding="utf-8")
        return y

    def delete(self, course: str, name: str) -> bool:
        y = self.path(course, name)
        found = y.exists()
        for p in (y, y.with_suffix(".tex")):
            p.unlink(missing_ok=True)
        if y.parent.exists() and not any(y.parent.iterdir()):
            y.parent.rmdir()
        return found

    def copy_figures(self, names: list[str], dest: Path, extra_dirs: list[Path] | None = None) -> list[str]:
        missing = []
        out = dest / "Figures"
        out.mkdir(parents=True, exist_ok=True)
        for n in names:
            for d in [self.figures_dir, *(extra_dirs or [])]:
                src = d / Path(n).name
                if src.is_file():
                    shutil.copy2(src, out / src.name)
                    break
            else:
                missing.append(n)
        return missing


# ------------------------------------------------------------------ rendering
@dataclass
class LabContext:
    """What the échéancier knows about one use of a lab (all optional for a standalone print)."""
    session: str = ""             # A26
    number: int | None = None
    variant: str | None = None    # variant name, NO_BOX, or None = the lab's default
    box_text: str = ""            # custom box text for this semester (replaces the variant's)
    lab_date: dt.date | None = None
    due_date: dt.date | None = None


def _tex_escape(s: str) -> str:
    from .planner import tex_escape
    return tex_escape(s)


def course_label(course: str, cfg: dict[str, Any]) -> str:
    """'Ondes et physique moderne (203-SN3-RE)', as on the lab sheets."""
    from .generate import printed_code
    info = (cfg.get("courses") or {}).get(course) or {}
    title = str(info.get("full_title") or info.get("title") or "").strip()
    code = printed_code(course, cfg)
    return f"{title} ({code})" if title else code


def heading(lab: Lab, number: int | None) -> str:
    n = number if number is not None else lab.number
    return f"Laboratoire {n} : {lab.title}" if n is not None else f"Laboratoire : {lab.title}"


def box_latex(lab: Lab, ctx: LabContext, cfg: dict[str, Any]) -> str:
    """The « Travail à remettre » box, or an empty string."""
    if ctx.variant == NO_BOX:
        return ""
    text = ctx.box_text.strip()
    if not text:
        v = lab.variant(ctx.variant)
        text = v.text.strip() if v else ""
    if not text:
        return ""
    n = ctx.number if ctx.number is not None else lab.number
    fields = {
        "date_remise": date_long_fr(ctx.due_date) if ctx.due_date else _BLANK,
        "date_labo": date_long_fr(ctx.lab_date) if ctx.lab_date else _BLANK,
        "numero": str(n) if n is not None else "",
        "titre": _tex_escape(lab.title),
        "session": _tex_escape(ctx.session),
        "cours": _tex_escape(course_label(lab.course, cfg)),
    }
    text = re.sub(r"<<(\w+)>>", lambda m: fields.get(m.group(1), m.group(0)), text)
    return (r"\par\bigskip\noindent\fcolorbox{labbox}{labboxfill}{\begin{minipage}{\dimexpr\linewidth-2\fboxsep-2\fboxrule\relax}"
            "\n" + rf"\labboxtitle{{{_tex_escape(lab.box_title or DEFAULT_BOX_TITLE)}}}" + "\n" + text +
            "\n" + r"\end{minipage}}\par")


def _pts(x: float) -> str:
    return (str(int(x)) if float(x).is_integer() else f"{x:g}").replace(".", ",")


def grid_latex(lab: Lab) -> str:
    """The grading grid as a table with an empty column for the mark."""
    if not lab.grid:
        return ""
    rows = []
    for g in lab.grid:
        desc = rf"\newline{{\small {_tex_escape(g.description)}}}" if g.description else ""
        rows.append(rf"{_tex_escape(g.criterion)}{desc} & & /{_pts(g.points)} \\ \hline")
    return ("\n" r"\par\bigskip\noindent\labboxtitle{Grille d'évaluation}" "\n"
            r"\noindent\begin{tabular}{|p{0.66\linewidth}|p{0.12\linewidth}|r|}\hline" "\n"
            r"\textbf{Critère} & \textbf{Note} & \textbf{Points} \\ \hline" "\n" + "\n".join(rows) + "\n"
            rf"\multicolumn{{2}}{{|r|}}{{\textbf{{Total}}}} & \textbf{{/{_pts(lab.grid_total)}}} \\ \hline" "\n"
            r"\end{tabular}\par")


def grid_html(lab: Lab) -> str:
    """The grid for the Moodle assignment description."""
    import html
    if not lab.grid:
        return ""
    rows = "".join(f"<tr><td>{html.escape(g.criterion)}" + (f"<br><small>{html.escape(g.description)}</small>" if g.description else "")
                   + f"</td><td style=\"text-align:right\">{_pts(g.points)}</td></tr>" for g in lab.grid)
    return ("<h4>Grille d'évaluation</h4><table border=\"1\" cellpadding=\"4\" style=\"border-collapse:collapse\">"
            "<tr><th>Critère</th><th>Points</th></tr>" + rows +
            f"<tr><th style=\"text-align:right\">Total</th><th style=\"text-align:right\">{_pts(lab.grid_total)}</th></tr></table>")


def render_tex(template: str, lab: Lab, ctx: LabContext, cfg: dict[str, Any]) -> str:
    from .latex import fill
    box = box_latex(lab, ctx, cfg)
    body = lab.body.rstrip()
    if r"\TravailARemettre" in body:
        body = body.replace(r"\TravailARemettre", box)
    else:
        body += "\n\n" + box
    marked = lab.for_variant(ctx.variant)
    if marked.grid and lab.grid_print:
        grid = grid_latex(marked)
        body = body.replace(r"\GrilleEvaluation", grid) if r"\GrilleEvaluation" in body else body + "\n" + grid
    return fill(template, {
        "course": _tex_escape(course_label(lab.course, cfg)),
        "session": _tex_escape(ctx.session),
        "heading": _tex_escape(heading(lab, ctx.number)),
        "body": body,
    })


# ------------------------------------------------------------------ sharing (web app)
def shared_id(lab_id: str, owner_id: int) -> str:
    return f"{lab_id}{SHARED_SUFFIX}{owner_id}"


def split_shared(lab_id: str) -> tuple[str, int] | None:
    head, sep, tail = lab_id.rpartition(SHARED_SUFFIX)
    if not sep or not tail.isdigit() or head.count("/") != 1:
        return None
    return head, int(tail)


@dataclass
class SharedLab:
    lab: Lab                      # with the suffixed name
    owner_name: str
    original: Lab
    store: LabStore


def _signature(lab: Lab) -> tuple:
    return (lab.course, lab.title, lab.body.strip())


def shared_with(viewer, own: LabStore | None = None) -> dict[str, SharedLab]:
    """Labs colleagues shared with `viewer` ('*' whole-bank shares or 'lab:<course>/<name>'), by suffixed id.
    A whole-bank share skips exact copies of the viewer's own labs (the starter bank everyone has)."""
    import dataclasses

    from . import auth, sharing
    s = auth.store()
    out: dict[str, SharedLab] = {}
    seen = {_signature(lab) for lab in own.all()[0]} if own else set()
    for owner_id, targets in sharing.visible_shares(viewer).items():
        owner = s.user_by_id(owner_id)
        if not owner:
            continue
        st = LabStore(auth.library_root(owner))
        labs, _ = st.all()
        for lab in labs:
            explicit = f"lab:{lab.id}" in targets
            if not explicit and ("*" not in targets or _signature(lab) in seen):
                continue
            seen.add(_signature(lab))
            nid = shared_id(lab.id, owner_id)
            out[nid] = SharedLab(dataclasses.replace(lab, name=f"{lab.name}{SHARED_SUFFIX}{owner_id}"),
                                  sharing.owner_label(owner, viewer), lab, st)
    return out


def copy_to(own: LabStore, src: SharedLab) -> str:
    """Copy a shared lab (and its figures) into the viewer's bank. Returns the new id."""
    lab = src.original
    name, n = lab.name, 1
    while own.path(lab.course, name).exists():
        n += 1
        name = f"{lab.name}_{n}"
    import dataclasses
    own.save(dataclasses.replace(lab, name=name))
    own.figures_dir.mkdir(parents=True, exist_ok=True)
    for f in lab.figures:
        sp = src.store.figures_dir / Path(f).name
        if sp.is_file() and not (own.figures_dir / sp.name).exists():
            shutil.copy2(sp, own.figures_dir / sp.name)
    return f"{lab.course}/{name}"
