"""Modèles de plan de cours, one per cégep (or per department).

A modèle sets everything a cégep imposes on a plan de cours and that no course should have to retype: its name and
logo, the header and footer of every page, the colour and layout of the title block, the order of the sections and
the mandatory texts (PIEA, policies of the institution, services adaptés…). The course file
(plans_de_cours/<course>.yaml) keeps what belongs to the course: competency, evaluations, teachers, description.

    plans_de_cours/modeles/<id>.yaml

A section is either a block filled from the course data (teachers, competency, evaluations, calendar…), a text written
once in the modèle (placeholders such as {cours} or {session} are replaced), or raw LaTeX for what the form cannot do.
A modèle travels as one JSON file with its logo inside, so a colleague of the same cégep imports it in one click.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
COLOR_RE = re.compile(r"^[0-9A-Fa-f]{6}$")
LOGO_RE = re.compile(r"^[A-Za-z0-9_.-]+\.(png|jpe?g|pdf|eps)$", re.I)
BUILTIN_ID = "defaut"
EXPORT_FORMAT = "coursegen-modele-plan-de-cours"
MAX_LOGO = 5 * 1024 * 1024

# blocks filled from the course data -> default heading
BLOCKS: dict[str, str] = {
    "contacts": "Enseignant",          # « Enseignants » when there are several
    "description": "Présentation du cours",
    "competency": "Compétence visée",
    "evaluations": "Évaluation des apprentissages",
    "calendar": "Calendrier de la session",
    "materials": "Matériel requis et médiagraphie",
    "policies": "Politiques et règles",
}
KINDS = set(BLOCKS) | {"text", "latex"}

PLACEHOLDERS: dict[str, str] = {
    "cours": "Code du cours (ex. 203-NYC-05)",
    "titre": "Titre du cours",
    "session": "Session (ex. A26)",
    "groupe": "Groupe",
    "cegep": "Nom du cégep",
    "departement": "Département",
    "enseignant": "Premier enseignant",
    "enseignants": "Tous les enseignants",
    "programme": "Programme",
    "ponderation": "Pondération (3-2-3)",
    "unites": "Unités",
    "prealable": "Préalable",
    "competence": "Code de la compétence",
    "page": "Numéro de page (en-tête et pied de page)",
    "pages": "Nombre de pages (en-tête et pied de page)",
}


class TemplateError(ValueError):
    pass


def _s(v: Any) -> str:
    return str(v or "").strip()


def _num(v: Any, default: float, lo: float, hi: float, label: str) -> float:
    if v in (None, ""):
        return default
    try:
        x = float(str(v).replace(",", "."))
    except ValueError as exc:
        raise TemplateError(f"{label} invalide : {v}") from exc
    if not lo <= x <= hi:
        raise TemplateError(f"{label} doit être entre {lo:g} et {hi:g}")
    return x


@dataclass
class Section:
    kind: str
    title: str = ""         # heading; empty = the block's default heading (text and latex: no heading)
    text: str = ""          # text and latex sections
    enabled: bool = True
    newpage: bool = False   # start the section on a new page

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Section":
        kind = _s(d.get("kind") or d.get("block"))
        if kind not in KINDS:
            raise TemplateError(f"Type de section inconnu : {kind or '(vide)'}")
        return cls(kind, _s(d.get("title")), str(d.get("text") or "").strip("\n"),
                   d.get("enabled", True) is not False, bool(d.get("newpage")))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind}
        if self.title:
            out["title"] = self.title
        if self.kind in {"text", "latex"}:
            out["text"] = self.text
        if not self.enabled:
            out["enabled"] = False
        if self.newpage:
            out["newpage"] = True
        return out


def default_sections() -> list[Section]:
    return [Section(k) for k in BLOCKS]


@dataclass
class Template:
    id: str
    name: str = ""
    school: str = ""            # empty = the établissement of the Paramètres
    department: str = ""
    logo: str = ""              # image in figures/; empty = no logo
    logo_height: float = 1.6    # cm
    logo_position: str = "titre"  # titre (above the title) | gauche (beside the title) | entete (page header)
    accent: str = "000000"      # colour of the headings and of the band
    title: str = "Plan de cours"
    title_style: str = "centre"   # centre | gauche | bandeau
    info_style: str = "ligne"     # ligne | tableau
    font_size: int = 11
    margin: float = 2.0         # cm
    header_left: str = "{cours} · {titre}"
    header_right: str = "{session}"
    footer: str = "Page {page}"
    intro: str = ""             # text under the title block
    preamble: str = ""          # extra LaTeX before \begin{document}
    sections: list[Section] = field(default_factory=default_sections)
    builtin: bool = False

    @classmethod
    def from_dict(cls, tid: str, d: dict[str, Any] | None) -> "Template":
        d = d or {}
        if not ID_RE.match(tid or ""):
            raise TemplateError("Identifiant de modèle invalide : lettres, chiffres, - et _ seulement")
        accent = _s(d.get("accent") or "000000").lstrip("#")
        if not COLOR_RE.match(accent):
            raise TemplateError(f"Couleur invalide : {accent} (format 1F4E79)")
        logo = Path(_s(d.get("logo"))).name
        if logo and not LOGO_RE.match(logo):
            raise TemplateError(f"Logo invalide : {logo}")

        def pick(key: str, allowed: set[str], default: str) -> str:
            v = _s(d.get(key)) or default
            if v not in allowed:
                raise TemplateError(f"Valeur invalide pour {key} : {v}")
            return v

        secs = d.get("sections")
        sections = [Section.from_dict(x) for x in secs if isinstance(x, dict)] if isinstance(secs, list) else default_sections()
        return cls(
            id=tid, name=_s(d.get("name")) or tid, school=_s(d.get("school")), department=_s(d.get("department")),
            logo=logo, logo_height=_num(d.get("logo_height"), 1.6, 0.5, 6, "Hauteur du logo"),
            logo_position=pick("logo_position", {"titre", "gauche", "entete"}, "titre"),
            accent=accent.upper(), title=_s(d.get("title")) or "Plan de cours",
            title_style=pick("title_style", {"centre", "gauche", "bandeau"}, "centre"),
            info_style=pick("info_style", {"ligne", "tableau"}, "ligne"),
            font_size=int(_num(d.get("font_size"), 11, 10, 12, "Taille du texte")),
            margin=_num(d.get("margin"), 2.0, 1.0, 4.0, "Marges"),
            header_left=str(d["header_left"] if d.get("header_left") is not None else "{cours} · {titre}").strip(),
            header_right=str(d["header_right"] if d.get("header_right") is not None else "{session}").strip(),
            footer=str(d["footer"] if d.get("footer") is not None else "Page {page}").strip(),
            intro=str(d.get("intro") or "").strip(), preamble=str(d.get("preamble") or "").strip(),
            sections=sections,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "school": self.school, "department": self.department, "logo": self.logo,
            "logo_height": self.logo_height, "logo_position": self.logo_position, "accent": self.accent,
            "title": self.title, "title_style": self.title_style, "info_style": self.info_style,
            "font_size": self.font_size, "margin": self.margin, "header_left": self.header_left,
            "header_right": self.header_right, "footer": self.footer, "intro": self.intro, "preamble": self.preamble,
            "sections": [s.to_dict() for s in self.sections],
        }

    def problems(self) -> list[str]:
        out = []
        if not any(s.enabled for s in self.sections):
            out.append("Aucune section n'est activée")
        for s in self.sections:
            if s.enabled and s.kind in {"text", "latex"} and not s.text.strip():
                out.append(f"La section « {s.title or s.kind} » est vide")
        for k in BLOCKS:
            if not any(s.kind == k and s.enabled for s in self.sections) and k in {"evaluations", "competency"}:
                out.append(f"La section « {BLOCKS[k]} » n'est pas dans le modèle")
        return out


def builtin() -> Template:
    t = Template(BUILTIN_ID, name="Modèle de base (CourseGen)")
    t.builtin = True
    return t


class TemplateStore:
    def __init__(self, root: Path):
        self.dir = Path(root) / "plans_de_cours" / "modeles"

    def path(self, tid: str) -> Path:
        if not ID_RE.match(tid or "") or tid == BUILTIN_ID:
            raise TemplateError(f"Modèle invalide : {tid!r}")
        return self.dir / f"{tid}.yaml"

    def list(self) -> list[Template]:
        out = [builtin()]
        if self.dir.is_dir():
            for p in sorted(self.dir.glob("*.yaml")):
                try:
                    out.append(Template.from_dict(p.stem, yaml.safe_load(p.read_text(encoding="utf-8"))))
                except (TemplateError, yaml.YAMLError, OSError):
                    continue
        return out

    def get(self, tid: str) -> Template:
        if not tid or tid == BUILTIN_ID:
            return builtin()
        p = self.path(tid)
        if not p.is_file():
            raise FileNotFoundError(tid)
        return Template.from_dict(tid, yaml.safe_load(p.read_text(encoding="utf-8")))

    def exists(self, tid: str) -> bool:
        return tid == BUILTIN_ID or (ID_RE.match(tid or "") is not None and (self.dir / f"{tid}.yaml").is_file())

    def save(self, t: Template) -> Path:
        p = self.path(t.id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(t.to_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
        return p

    def delete(self, tid: str) -> None:
        self.path(tid).unlink(missing_ok=True)

    def free_id(self, base: str) -> str:
        base = slug(base) or "modele"
        tid, n = base, 2
        while self.exists(tid):
            tid, n = f"{base}-{n}", n + 1
        return tid


def slug(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()[:50]


# ------------------------------------------------------------------ sharing as a file
def export_json(t: Template, figures_dir: Path) -> str:
    out: dict[str, Any] = {"format": EXPORT_FORMAT, "version": 1, "id": t.id, "template": t.to_dict()}
    logo = figures_dir / t.logo if t.logo else None
    if logo and logo.is_file():
        out["logo"] = {"name": t.logo, "data": base64.b64encode(logo.read_bytes()).decode()}
    return json.dumps(out, ensure_ascii=False, indent=2)


def import_json(raw: bytes | str, store: TemplateStore, figures_dir: Path) -> Template:
    try:
        d = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise TemplateError("Ce fichier n'est pas un modèle de plan de cours (JSON illisible)") from exc
    if not isinstance(d, dict) or d.get("format") != EXPORT_FORMAT or not isinstance(d.get("template"), dict):
        raise TemplateError("Ce fichier n'est pas un modèle de plan de cours exporté par CourseGen")
    tpl = dict(d["template"])
    logo = d.get("logo") if isinstance(d.get("logo"), dict) else None
    if logo:
        name = Path(_s(logo.get("name"))).name
        if not LOGO_RE.match(name):
            raise TemplateError(f"Logo invalide : {name}")
        try:
            data = base64.b64decode(logo.get("data") or "", validate=True)
        except ValueError as exc:
            raise TemplateError("Le logo du modèle est illisible") from exc
        if len(data) > MAX_LOGO:
            raise TemplateError("Le logo du modèle dépasse 5 Mo")
        tpl["logo"] = _store_logo(figures_dir, name, data)
    elif tpl.get("logo") and not (figures_dir / Path(_s(tpl["logo"])).name).is_file():
        tpl["logo"] = ""
    base = _s(d.get("id")) or _s(tpl.get("name")) or "modele"
    t = Template.from_dict(store.free_id(base if ID_RE.match(base) and base != BUILTIN_ID else slug(base) or "modele"), tpl)
    store.save(t)
    return t


def _store_logo(figures_dir: Path, name: str, data: bytes) -> str:
    """Keep an identical file, never overwrite a different one: logo.png -> logo-2.png."""
    figures_dir.mkdir(parents=True, exist_ok=True)
    stem, ext = Path(name).stem, Path(name).suffix
    cand, n = name, 2
    digest = hashlib.sha256(data).digest()
    while (figures_dir / cand).exists():
        if hashlib.sha256((figures_dir / cand).read_bytes()).digest() == digest:
            return cand
        cand, n = f"{stem}-{n}{ext}", n + 1
    (figures_dir / cand).write_bytes(data)
    return cand
