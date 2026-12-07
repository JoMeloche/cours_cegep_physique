"""Gabarits LaTeX, one set per kind of document (examen, devoir, exercices, laboratoire).

A gabarit is a .tex file with <<champ>> placeholders. The built-in ones ship in examgen/templates/; the teacher's
own copy lives in <bibliothèque>/templates/<nom> (or templates/<cours>/<nom> for one course) and wins over it.
Some gabarits follow another one until the teacher changes them: a devoir's préambule is the examen's préambule,
so a package added there reaches every document.

The plan de cours has its own, richer modèles (pdc_templates) and is not listed here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BUILTIN_DIR = Path(__file__).parent / "templates"
MAX_SIZE = 200_000

_PREAMBLE_FIELDS = {
    "version": "Numéro de la version (1, 2, …)",
    "school": "Établissement",
    "course": "Code imprimé du cours",
    "course_title": "Titre du cours",
}
_HOMEWORK_HEADING_FIELDS = {
    "school": "Établissement",
    "course": "Code imprimé du cours",
    "course_title": "Titre du cours",
    "course_line": "Code et titre du cours, séparés par un point",
    "heading": "Titre du document (ex. Devoir 2)",
    "solution_mark": "« Solutionnaire » à droite du titre, vide pour la copie de l'élève",
    "when": "« À remettre le 3 mars 2027 » (devoir) ou la date (exercices)",
    "date_long": "Date en toutes lettres",
    "professor_line": "Ligne « Professeur : … », vide sans professeur",
    "professor": "Nom des professeurs",
    "professor_label": "Mot « Professeur » (ou son pluriel)",
}


@dataclass(frozen=True)
class GabaritFile:
    name: str                       # file name in templates/
    label: str
    description: str
    fields: dict[str, str]
    follows: str | None = None      # another gabarit used until this one is changed
    builtin: str | None = None      # built-in file when it is not `name`
    standalone: bool = False        # a whole document (\documentclass … \end{document})


@dataclass(frozen=True)
class DocType:
    key: str
    label: str
    description: str
    files: list[GabaritFile] = field(default_factory=list)


DOC_TYPES: list[DocType] = [
    DocType("examen", "Examen", "Les examens en plusieurs versions et leurs solutionnaires.", [
        GabaritFile("preamble.tex", "Préambule",
                    "Classe, paquets, marges et macros. Les devoirs et les exercices le suivent tant que leur propre "
                    "préambule n'est pas modifié ; les figures des quiz et l'aide-mémoire l'utilisent aussi.",
                    _PREAMBLE_FIELDS),
        GabaritFile("cover.tex", "Page couverture",
                    "Imprimée au début de chaque version, après \\begin{document}.", {
                        "logo": "Logo de l'établissement (\\includegraphics…), vide sans logo",
                        "school": "Établissement",
                        "course": "Code imprimé du cours",
                        "course_title": "Titre du cours",
                        "group_paren": "« (groupe) » quand un groupe est indiqué",
                        "professor_label": "Mot « Professeur » (ou son pluriel)",
                        "professor": "Nom des professeurs",
                        "name_label": "Mot « NOM »",
                        "date_long": "Date en toutes lettres",
                        "duration": "Durée (ex. 1 h 50)",
                        "exam_heading": "Titre (ex. Examen #2)",
                        "exam_label": "Mot « Examen »",
                        "exam_number": "Numéro de l'examen",
                        "version_label": "Mot « Version » (ou « Reprise »)",
                        "version": "Numéro de la version",
                        "solution_banner": "Bandeau « SOLUTIONNAIRE », vide sur la copie de l'élève",
                        "instructions": "Consignes (Paramètres › Examens)",
                        "summary": "« 3 questions conceptuelles et 4 problèmes »",
                        "total": "Total des points",
                        "note": "Note en gras (Paramètres › Examens)",
                    }),
    ]),
    DocType("devoir", "Devoir", "Les devoirs : une seule version, sans espace de réponse ni points.", [
        GabaritFile("devoir_preamble.tex", "Préambule", "Suit le préambule des examens tant qu'il n'est pas modifié ici.",
                    _PREAMBLE_FIELDS, follows="preamble.tex"),
        GabaritFile("devoir_heading.tex", "En-tête", "Imprimé en haut de la première page, après \\begin{document}.",
                    _HOMEWORK_HEADING_FIELDS, builtin="homework_heading.tex"),
    ]),
    DocType("exercices", "Exercices", "Les exercices supplémentaires, avec ou sans solutionnaire.", [
        GabaritFile("exercices_preamble.tex", "Préambule",
                    "Suit le préambule des examens tant qu'il n'est pas modifié ici.",
                    _PREAMBLE_FIELDS, follows="preamble.tex"),
        GabaritFile("exercices_heading.tex", "En-tête", "Imprimé en haut de la première page, après \\begin{document}.",
                    _HOMEWORK_HEADING_FIELDS, builtin="homework_heading.tex"),
    ]),
    DocType("laboratoire", "Laboratoire", "Les protocoles de laboratoire : un document complet, du préambule à la fin.", [
        GabaritFile("lab.tex", "Document", "Gabarit complet du protocole. Le texte du laboratoire remplace <<body>>.", {
            "course": "Code et titre du cours",
            "session": "Session (ex. A26)",
            "heading": "Titre (ex. Laboratoire 3 : Pendule simple)",
            "body": "Texte du laboratoire, avec l'encadré du travail à remettre",
        }, standalone=True),
    ]),
]

BY_NAME: dict[str, GabaritFile] = {f.name: f for t in DOC_TYPES for f in t.files}
BY_TYPE: dict[str, DocType] = {t.key: t for t in DOC_TYPES}
NAME_RE = re.compile(r"^[a-z_]+\.tex$")


class GabaritError(ValueError):
    pass


def spec(name: str) -> GabaritFile:
    f = BY_NAME.get(name)
    if not f:
        raise GabaritError(f"Gabarit inconnu : {name}")
    return f


def builtin_text(name: str) -> str:
    return (BUILTIN_DIR / name).read_text(encoding="utf-8")


def user_path(templates_dir: Path, name: str) -> Path:
    spec(name)
    return templates_dir / name


def resolve(templates_dir: Path, name: str, course: str | None = None) -> str:
    """The text a document uses: the teacher's copy (course, then global), else what it follows, else built-in."""
    candidates = [templates_dir / course / name] if course else []
    candidates.append(templates_dir / name)
    for c in candidates:
        if c.is_file():
            return c.read_text(encoding="utf-8")
    f = BY_NAME.get(name)
    if f and f.follows:
        return resolve(templates_dir, f.follows, course)
    return builtin_text(f.builtin if f and f.builtin else name)


def default_text(templates_dir: Path, name: str) -> str:
    """What the gabarit goes back to when it is reset."""
    f = spec(name)
    if f.follows:
        return resolve(templates_dir, f.follows)
    return builtin_text(f.builtin or name)


def describe(templates_dir: Path) -> list[dict[str, Any]]:
    out = []
    for t in DOC_TYPES:
        files = []
        for f in t.files:
            own = templates_dir / f.name
            files.append({
                "name": f.name, "label": f.label, "description": f.description, "fields": f.fields,
                "follows": f.follows, "standalone": f.standalone,
                "customized": own.is_file(),
                "content": resolve(templates_dir, f.name),
                "default": default_text(templates_dir, f.name),
                "per_course": sorted(p.parent.name for p in templates_dir.glob(f"*/{f.name}") if p.is_file()),
            })
        out.append({"key": t.key, "label": t.label, "description": t.description, "files": files})
    return out


def check(name: str, text: str) -> str:
    f = spec(name)
    if not text.strip():
        raise GabaritError("Le gabarit est vide")
    if len(text) > MAX_SIZE:
        raise GabaritError("Le gabarit est trop long")
    has_class = bool(re.search(r"\\documentclass", text))
    has_begin = bool(re.search(r"\\begin\{document\}", text))
    if f.standalone:
        if not (has_class and has_begin and re.search(r"\\end\{document\}", text)):
            raise GabaritError("Ce gabarit doit être un document complet : \\documentclass, \\begin{document} et \\end{document}")
        if "<<body>>" not in text:
            raise GabaritError("Le gabarit doit contenir <<body>> : c'est là que va le texte du laboratoire")
    elif f.name.endswith("preamble.tex"):
        if not has_class:
            raise GabaritError("Le préambule doit contenir \\documentclass")
        if has_begin:
            raise GabaritError("Le préambule s'arrête avant \\begin{document} : l'application l'ajoute")
    elif has_class or has_begin:
        raise GabaritError("Cette partie va après \\begin{document} : retirez \\documentclass et \\begin{document}")
    return text


def save(templates_dir: Path, name: str, text: str) -> bool:
    """Write the teacher's copy; the default text itself removes it, so the gabarit keeps following updates.
    Returns True when a copy is kept."""
    path = user_path(templates_dir, name)
    text = check(name, text.replace("\r\n", "\n"))
    if text == default_text(templates_dir, name):
        path.unlink(missing_ok=True)
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def reset(templates_dir: Path, name: str) -> None:
    user_path(templates_dir, name).unlink(missing_ok=True)


# ------------------------------------------------------------------ preview with sample values
_SAMPLE_QUESTION = r"""\section{Problèmes}
\subsection{(\rule{1cm}{0.4pt}/10 points)}
Un bloc de \qty{2.0}{kg} attaché à un ressort de constante $k = \qty{50}{N/m}$ oscille avec une amplitude de \qty{12}{cm}.
\begin{enumerate}[label=\alph*)]
    \item Quelle est la période du mouvement?
    \item Quelle est la vitesse maximale du bloc?
\end{enumerate}
"""
_SAMPLE_LAB = r"""\labsection{Buts}
Mesurer la période d'un pendule simple et la comparer à la théorie.

\labsection{Matériel}
\begin{itemize}
    \item Une masse de \qty{100}{g} et une ficelle
    \item Un chronomètre
\end{itemize}
"""


def sample_fields(cfg: dict[str, Any], course: str, title: str) -> dict[str, str]:
    cover = cfg.get("cover") or {}
    naming = cfg.get("naming") or {}
    profs = [p for p in (cfg.get("professors") or []) if str(p).strip()] or ["Prénom Nom"]
    prof = str(cfg.get("default_professor") or profs[0])
    return {
        "version": "1", "school": str(cfg.get("school") or "Cégep"), "course": course, "course_title": title,
        "course_line": " · ".join(x for x in (course, title) if x), "group_paren": "",
        "professor": prof, "professor_label": str(cover.get("professor_label") or "Professeur"),
        "professor_line": r"{\small " + str(cover.get("professor_label") or "Professeur") + " : " + prof + r"}\par",
        "name_label": str(cover.get("name_label") or "NOM"), "date_long": "3 mars 2027", "duration": "1 h 50",
        "exam_label": str(naming.get("exam_label") or "Examen"), "exam_number": "1",
        "exam_heading": str(naming.get("exam_label") or "Examen") + r" \#1",
        "version_label": str(naming.get("version_label") or "Version"), "solution_banner": "",
        "instructions": str(cover.get("instructions") or ""), "note": str(cover.get("note") or ""),
        "summary": "3 questions conceptuelles et 4 problèmes", "total": "100", "logo": "",
        "heading": title, "solution_mark": "", "when": "", "session": "A26", "body": _SAMPLE_LAB,
    }


def preview_tex(doc_type: str, drafts: dict[str, str], templates_dir: Path, cfg: dict[str, Any]) -> str:
    """A short document of this kind laid out by the gabarits being edited (`drafts`, by file name), the saved ones
    for the files not sent. Placeholders get sample values."""
    from .latex import fill
    t = BY_TYPE.get(doc_type)
    if not t:
        raise GabaritError(f"Type de document inconnu : {doc_type}")
    for name, text in drafts.items():
        if name not in {f.name for f in t.files}:
            raise GabaritError(f"Le gabarit {name} n'appartient pas à ce type de document")
        check(name, text)

    def get(name: str) -> str:
        return drafts[name] if name in drafts else resolve(templates_dir, name)

    from .generate import latex_escape, printed_code
    from .labs import course_label
    courses = cfg.get("courses") or {}
    code = next(iter(courses), "203-NYA-05")
    course = latex_escape(printed_code(code, cfg))
    title = str((courses.get(code) or {}).get("title") or "Mécanique")
    if doc_type == "examen":
        v = sample_fields(cfg, course, title)
        return "\n\n".join([fill(get("preamble.tex"), v), r"\begin{document}", fill(get("cover.tex"), v),
                            _SAMPLE_QUESTION, r"\end{document}"]) + "\n"
    if doc_type in {"devoir", "exercices"}:
        label = "Devoir 2" if doc_type == "devoir" else "Exercices 2"
        v = sample_fields(cfg, course, title)
        v.update(heading=label, when=("À remettre le " if doc_type == "devoir" else "") + v["date_long"])
        return "\n\n".join([fill(get(f"{doc_type}_preamble.tex"), v), r"\begin{document}",
                            fill(get(f"{doc_type}_heading.tex"), v),
                            r"\par\medskip\noindent\textbf{1.} Un bloc de \qty{2.0}{kg} oscille au bout d'un ressort de "
                            r"constante $k = \qty{50}{N/m}$. Quelle est sa période?",
                            r"\end{document}"]) + "\n"
    v = sample_fields(cfg, latex_escape(course_label(code, cfg)), "Laboratoire 3 : Pendule simple")
    return fill(get("lab.tex"), v)
