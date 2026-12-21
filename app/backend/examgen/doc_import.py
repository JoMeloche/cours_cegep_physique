"""Import a teacher's own documents (.pdf, .docx, .doc, .txt, .tex) as questions, a lab, an échéancier or a plan de
cours, with the help of an AI.

Three routes, one format:
  1. local AI: the app sends the document's text and the instructions to the Ollama server set in Paramètres;
  2. any AI: the app gives the instructions as a prompt to copy into ChatGPT, Claude, Copilot… with the document
     attached; the teacher pastes the answer back (always offered, even when a local AI is set);
  3. by hand: the same YAML format, written or adjusted in the text box.
Either way the answer is YAML, read here into drafts the teacher reviews before anything is saved. The AI can be
wrong: every imported question is marked « à vérifier ».
"""
from __future__ import annotations

import hashlib
import io
import re
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import yaml

from . import import_check as IC, import_tikz as TZ, import_vars as IV, labs as LB, omml as OM, plan_cours as PC, planner as PL
from . import visuals as VS
from .library import Library
from .model import NAME_RE, Question, QuestionError

KINDS = {
    "questions": "Questions",
    "labo": "Laboratoire",
    "echeancier": "Échéancier",
    "plan_de_cours": "Plan de cours",
}
EXTENSIONS = {".pdf", ".docx", ".doc", ".odt", ".txt", ".tex", ".md"}
MAX_TEXT = 60_000   # characters of the document sent to the local AI


class ImportError_(ValueError):
    pass


# ------------------------------------------------------------------ text (and images) of a document
@dataclass
class DocImage:
    """An image of the document, numbered in reading order: [Image n] in the text, figure `name` once imported."""
    n: int
    name: str        # import_<hash>.png : the same image keeps the same name, imported twice or not
    data: bytes


@dataclass
class Extracted:
    text: str
    images: list[DocImage] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)   # images that could not be read (format), by « Image n »


MAX_IMAGES = 80
MIN_PDF_IMAGE = 48   # px: smaller images of a PDF are bullets, logos and rules


def extract_text(name: str, data: bytes) -> str:
    return extract(name, data).text


_CACHE: dict[str, Extracted] = {}


def extract(name: str, data: bytes) -> Extracted:
    """Text of the document, its images marked [Image n] where they are, and the images themselves (.docx, .pdf)."""
    ext = Path(name).suffix.lower()
    if ext not in EXTENSIONS:
        raise ImportError_(f"Format non pris en charge : {ext or name} ({', '.join(sorted(EXTENSIONS))})")
    key = ext + hashlib.sha1(data).hexdigest()
    if key in _CACHE:
        return _CACHE[key]
    if ext in {".txt", ".tex", ".md"}:
        out = Extracted(data.decode("utf-8", "replace"))
    elif ext == ".pdf":
        out = _pdf(data)
    elif ext == ".docx":
        out = _docx(data)
    else:
        out = Extracted(_office_text(name, data))   # .doc, .odt
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[key] = out
    return out


MAX_DOCS = 10   # documents imported together


def shifted(ex: Extracted, offset: int) -> Extracted:
    """The same document with its images numbered from offset + 1: the next document of an import continues the
    numbering of the one before, so that [Image N] names one image in all of them."""
    if not offset:
        return ex
    text = re.sub(r"\[Image (\d+)\]", lambda m: f"[Image {int(m.group(1)) + offset}]", ex.text)
    skipped = [re.sub(r"^Image (\d+)", lambda m: f"Image {int(m.group(1)) + offset}", s) for s in ex.skipped]
    return Extracted(text, [DocImage(im.n + offset, im.name, im.data) for im in ex.images], skipped)


def extract_each(files: list[tuple[str, bytes]]) -> list[Extracted]:
    """Each document of an import, its images numbered after those of the documents before it."""
    if len(files) > MAX_DOCS:
        raise ImportError_(f"Trop de documents : {MAX_DOCS} au plus à la fois.")
    out: list[Extracted] = []
    offset = 0
    for name, data in files:
        try:
            ex = shifted(extract(name, data), offset)
        except ImportError_ as exc:
            if len(files) > 1:
                raise ImportError_(f"{name} : {exc}") from exc
            raise
        out.append(ex)
        offset += len(ex.images)
    return out


def extract_many(files: list[tuple[str, bytes]]) -> Extracted:
    """Several documents as one: their texts one after the other, each under its name, and all their images."""
    parts = extract_each(files)
    if len(parts) == 1:
        return parts[0]
    text = "\n\n".join(f"===== Document {i} : {name} =====\n{ex.text}" for i, ((name, _), ex) in
                        enumerate(zip(files, parts), 1))
    return Extracted(text, [im for ex in parts for im in ex.images], [s for ex in parts for s in ex.skipped])


class _Block(yaml.SafeDumper):
    pass


_Block.add_representer(str, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None))


def merge_replies(replies: list[str]) -> str:
    """The answers of the AI for each document of an import, as one answer: all the questions, in order (and the
    `tikz` blocks). Other kinds are converted in one answer."""
    replies = [r for r in replies if r.strip()]
    if len(replies) == 1:
        return replies[0]
    questions: list[Any] = []
    tikz: dict[Any, Any] = {}
    for i, r in enumerate(replies, 1):
        try:
            data = parse_reply(r)
        except ImportError_ as exc:
            raise ImportError_(f"Document {i} : {exc}") from exc
        questions += [q for q in data.get("questions") or [] if q]
        raw = data.get("tikz")
        if isinstance(raw, dict):
            tikz.update(raw)
    out: dict[str, Any] = {"questions": questions}
    if tikz:
        out["tikz"] = tikz
    return "```yaml\n" + yaml.dump(out, Dumper=_Block, allow_unicode=True, sort_keys=False, width=1000) + "```"


def _image_name(data: bytes, ext: str) -> str:
    return f"import_{hashlib.sha1(data).hexdigest()[:12]}{ext}"


def _usable_image(raw: bytes, ext: str) -> tuple[bytes, str] | None:
    """The image as pdflatex reads it (png, jpg or pdf), or None. Word's drawings in WMF/EMF (often MathType
    equations) go through LibreOffice when it is there."""
    ext = ext.lower()
    if ext in {".png", ".jpg", ".jpeg"}:
        return raw, (".jpg" if ext == ".jpeg" else ext)
    if ext in {".gif", ".bmp", ".tif", ".tiff", ".webp"}:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as im:
                buf = io.BytesIO()
                im.convert("RGBA" if im.mode in ("P", "RGBA", "LA") else "RGB").save(buf, "PNG")
            return buf.getvalue(), ".png"
        except Exception:  # noqa: BLE001
            return None
    if ext in {".wmf", ".emf", ".svg"}:
        pdf = _office_convert("image" + ext, raw, "pdf")
        return (pdf, ".pdf") if pdf else None
    return None


def _office_convert(name: str, data: bytes, to: str) -> bytes | None:
    """LibreOffice conversion (isolated service on a server with accounts), or None when it is not available."""
    from . import sandbox
    from .slides import SlidesError, convert_locally, find_converter
    ext = Path(name).suffix.lower()
    try:
        if sandbox.use_remote():
            return sandbox.post("/convert", data, ctype="application/octet-stream", timeout=180,
                                params={"ext": ext, "to": to})
        if not sandbox.local_allowed() or not find_converter():
            return None
        with tempfile.TemporaryDirectory(prefix="examgen-import-") as tmp:
            src = Path(tmp) / ("in" + ext)
            src.write_bytes(data)
            return convert_locally(src, Path(tmp) / f"out.{to}", to=to).read_bytes()
    except (sandbox.SandboxError, SlidesError, OSError):
        return None


def _pdf(data: bytes) -> Extracted:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = reader.pages[:80]
        texts = [(p.extract_text() or "").strip() for p in pages]
    except Exception as exc:  # noqa: BLE001
        raise ImportError_(f"PDF illisible : {exc}") from exc
    if len("".join(texts).strip()) < 40 * max(1, len(pages)):
        raise ImportError_("Ce PDF semble numérisé (des images, pas de texte) : utilisez « Avec une autre IA » "
                           "et joignez-y le fichier.")
    images: list[DocImage] = []
    seen: dict[str, int] = {}
    out = []
    # graphs and diagrams drawn in vectors (LaTeX/TikZ, Word, Excel) are not pictures in the PDF: rendered here
    vector = VS.pdf_vector_figures_placed(data, max_pages=len(pages), max_figures=MAX_IMAGES)
    for idx, (page, text) in enumerate(zip(pages, texts)):
        marks = []
        try:
            page_images = list(page.images)
        except Exception:  # noqa: BLE001 - an odd image filter: keep the text
            page_images = []
        for img in page_images:
            if len(images) >= MAX_IMAGES:
                break
            try:
                pil = img.image
                if pil is None or min(pil.size) < MIN_PDF_IMAGE:
                    continue
                buf = io.BytesIO()
                pil.convert("RGBA" if pil.mode in ("P", "RGBA", "LA") else "RGB").save(buf, "PNG")
            except Exception:  # noqa: BLE001
                continue
            raw = buf.getvalue()
            fname = _image_name(raw, ".png")
            if fname not in seen:
                seen[fname] = len(images) + 1
                images.append(DocImage(seen[fname], fname, raw))
            marks.append(f"[Image {seen[fname]}]")
        for raw, above in vector.get(idx, []):
            if len(images) >= MAX_IMAGES:
                break
            fname = _image_name(raw, ".png")
            if fname not in seen:
                seen[fname] = len(images) + 1
                images.append(DocImage(seen[fname], fname, raw))
            text = _mark_after(text, above, f"[Image {seen[fname]}]") if above else text
            if f"[Image {seen[fname]}]" not in text:
                marks.append(f"[Image {seen[fname]}]")
        out.append(text + ("\n" + " ".join(marks) if marks else ""))
    return Extracted("\n\n".join(out).strip(), images)


def _mark_after(text: str, line: str, mark: str) -> str:
    """The page's text with `mark` on its own line after the line that reads `line` (the text above a figure)."""
    squash = lambda t: re.sub(r"\s+", "", t)  # noqa: E731 - the two extractions space words differently
    target = squash(line)
    if len(target) < 4:
        return text
    lines = text.split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if target in squash(lines[i]) or (squash(lines[i]) and squash(lines[i]) in target and len(squash(lines[i])) > 8):
            return "\n".join(lines[: i + 1] + [mark] + lines[i + 1:])
    return text


MAX_DOCX_XML = 200 * 1024 * 1024
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = OM.M
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_V = "{urn:schemas-microsoft-com:vml}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_CH = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
_GROUPS = {"{http://schemas.microsoft.com/office/word/2010/wordprocessingGroup}wgp",
           "{http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas}wpc"}
_VML_SHAPES = {_V + t for t in ("line", "polyline", "oval", "arc", "curve", "shape", "rect", "roundrect")}


def _has_shapes(el: ET.Element) -> bool:
    """True when a Word drawing is made of shapes (arrows, lines, a canvas or a group): a schema, not a text box."""
    for x in el.iter():
        if x.tag in _GROUPS:
            return True
        if x.tag == _WPS + "wsp" and x.find(_WPS + "txbx") is None:
            return True
    if any(x.tag == _A + "graphicData" for x in el.iter()):
        return False   # modern drawing with only text boxes; its VML fallback would say the same
    for x in el.iter():
        if x.tag in _VML_SHAPES and x.find(_V + "textbox") is None and x.find(_V + "imagedata") is None:
            return True
    return False


_SKIP = {_W + "pPr", _W + "rPr", _W + "delText", _W + "instrText", _W + "del", _MC + "Fallback"}


def _docx(data: bytes) -> Extracted:
    """Paragraphs of a Word document: numbered lists, equations in LaTeX, and [Image n] where each image is."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if z.getinfo("word/document.xml").file_size > MAX_DOCX_XML:   # zip bomb
                raise ImportError_("Document Word trop gros une fois décompressé.")
            root = ET.fromstring(z.read("word/document.xml"))
            rels: dict[str, str] = {}
            if "word/_rels/document.xml.rels" in z.namelist():
                for r in ET.fromstring(z.read("word/_rels/document.xml.rels")):
                    if r.get("TargetMode") != "External" and r.get("Id") and r.get("Target"):
                        t = r.get("Target", "").lstrip("/")
                        rels[r.get("Id", "")] = t if t.startswith("word/") else "word/" + t
            media = {}
            charts: dict[str, str] = {}
            for target in set(rels.values()):
                if (target.startswith("word/media/") and target in z.namelist()
                        and z.getinfo(target).file_size <= 30 * 1024 * 1024):
                    media[target] = z.read(target)
                elif (target.startswith("word/charts/") and target in z.namelist()
                        and z.getinfo(target).file_size <= 20 * 1024 * 1024):
                    charts[target] = VS.chart_text(z.read(target))   # the plotted data is cached in the chart
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise ImportError_(f"Document Word illisible : {exc}") from exc

    images: list[DocImage] = []
    by_target: dict[str, int] = {}
    skipped: list[str] = []
    unreadable: dict[str, int] = {}
    drawings: list[int] = []

    def image_mark(el: ET.Element) -> str:
        rid = None
        for x in el.iter():
            if x.tag == _A + "blip":
                rid = x.get(_R + "embed") or x.get(_R + "link")
            elif x.tag == _V + "imagedata":
                rid = x.get(_R + "id")
            if rid:
                break
        if not rid:   # a chart (its data written out) or a drawing made of Word shapes (that cannot be imported)
            return chart_or_shapes(el)
        target = rels.get(rid or "")
        if not target or target not in media:
            return ""
        if target in by_target:
            return f"[Image {by_target[target]}]"
        if target in unreadable:
            return f"[Image {unreadable[target]} : format non lu]"
        n = len(images) + len(unreadable) + 1
        usable = _usable_image(media[target], Path(target).suffix) if len(images) < MAX_IMAGES else None
        if not usable:
            unreadable[target] = n
            skipped.append(f"Image {n} ({Path(target).suffix.lstrip('.').upper() or '?'})")
            return f"[Image {n} : format non lu]"
        raw, ext = usable
        images.append(DocImage(n, _image_name(raw, ext), raw))
        by_target[target] = n
        return f"[Image {n}]"

    def chart_or_shapes(el: ET.Element) -> str:
        for x in el.iter(_CH + "chart"):
            t = charts.get(rels.get(x.get(_R + "id") or "", ""), "")
            if t:
                return "\n[" + t + "]\n"
        if _has_shapes(el):
            n = len(images) + len(unreadable) + len(drawings) + 1
            drawings.append(n)
            skipped.append(f"Dessin {n} (formes Word)")
            return f"[Dessin {n} : schéma en formes Word, à ajouter en image]"
        return ""

    def walk(el: ET.Element, parts: list[str]) -> None:
        for c in el:
            tag = c.tag
            if tag in _SKIP:
                continue
            if tag in (_M + "oMath", _M + "oMathPara"):
                parts.append(OM.to_latex(c))
            elif tag == _W + "t" and c.text:
                parts.append(c.text)
            elif tag == _W + "tab":
                parts.append("\t")
            elif tag in (_W + "br", _W + "cr"):
                parts.append("\n")
            elif tag in (_W + "drawing", _W + "pict", _W + "object"):
                mark = image_mark(c)
                if mark:
                    parts.append(" " + mark + " ")
            elif tag == _W + "p":   # a paragraph inside a text box: read on its own
                continue
            else:
                walk(c, parts)

    out: list[str] = []
    for p in root.iter(f"{_W}p"):
        parts: list[str] = []
        walk(p, parts)
        line = re.sub(r"[ ]{2,}", " ", "".join(parts)).strip()
        if p.find(f"{_W}pPr/{_W}numPr") is not None and line:
            line = "- " + line
        out.append(line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return Extracted(text, images, skipped)


def _office_text(name: str, data: bytes) -> str:
    """Old Word (.doc) and OpenDocument: LibreOffice turns them into text (in the isolated service on a server with
    accounts, see sandbox.py)."""
    from . import sandbox
    from .slides import SlidesError, convert_locally, find_converter
    ext = Path(name).suffix.lower()
    if sandbox.use_remote():
        try:
            return sandbox.post("/convert", data, ctype="application/octet-stream", timeout=180,
                                params={"ext": ext, "to": "txt"}).decode("utf-8", "replace")
        except sandbox.SandboxError as exc:
            raise ImportError_(f"Conversion impossible : {exc}") from None
    if not sandbox.local_allowed() or not find_converter():
        raise ImportError_(f"Pour lire un fichier {ext}, enregistrez-le en .docx ou en .pdf"
                           + ("." if not sandbox.local_allowed() else " (ou installez LibreOffice)."))
    with tempfile.TemporaryDirectory(prefix="examgen-import-") as tmp:
        src = Path(tmp) / ("in" + ext)
        src.write_bytes(data)
        try:
            return convert_locally(src, Path(tmp) / "out.txt", to="txt").read_text(encoding="utf-8", errors="replace")
        except SlidesError:
            raise ImportError_("Conversion impossible : enregistrez le fichier en .docx ou en .pdf.") from None


# ------------------------------------------------------------------ the prompt
_COMMON = """Tu convertis un document d'enseignant (cégep, Québec) pour l'application CourseGen.
Réponds UNIQUEMENT avec un bloc ```yaml … ```, sans autre texte.
Règles YAML : chaque texte en LaTeX s'écrit en bloc littéral (`|`) pour garder les barres obliques inverses ;
garde le français du document."""

_NO_INVENT = """N'invente rien qui n'est pas dans le document : laisse un champ vide plutôt que de deviner."""

_INVENT = """Tu travailles seul, sans poser de question : chaque problème doit sortir complet, avec ses variables, leurs
intervalles, l'équation de chaque réponse et sa solution. Quand le document ne donne pas un élément nécessaire
(une valeur, un intervalle, une réponse, une étape, une hypothèse, la bonne réponse ou l'explication d'un choix
multiple), invente-le de façon réaliste et cohérente avec la physique. Tout ce que tu inventes doit être listé
sous `invente:`, la DERNIÈRE clé de la question, une ligne courte par élément (ex. « Intervalle de L : 0,5 à
2,0 m », « Masse m = 2 kg ajoutée : l'énoncé n'en donnait pas », « Frottement négligé »). Les intervalles déduits
de la valeur du document n'ont pas à être listés ; tout le reste qui ne vient pas du document, oui. Rien
d'inventé : `invente: []`."""

_FORMATS = {
    "questions": """Format attendu (une entrée par question du document) :
```yaml
questions:
  - title: Pendule sur la Lune          # titre court
    topic: {topic_hint}
    subtopic: Pendule simple            # facultatif
    type: developpement                 # developpement (problème) ou conceptuel (choix multiple)
    points: 20
    time_min: 15                        # temps estimé pour un élève
    difficulty: 3                       # 1 à 5
    body: |
      Un pendule de \\qty{{\\v{{L}}}}{{m}} oscille sur la Lune. Trouvez :
      \\begin{{enumerate}}[label=\\alph*)]
          \\item sa période ;
          \\item sa fréquence.
      \\end{{enumerate}}
    variables:                          # les données numériques de l'énoncé, qui changeront d'une version à l'autre
      L: {{value: 1.2, min: 0.5, max: 2.0, step: 0.1, unit: m, label: Longueur}}
    answers:                            # une équation par sous-question (unités SI) : la solution en découle
      a: {{find: T, equation: "T = 2*pi*sqrt(L/g_L)", unit: s, label: Période}}
      b: {{find: f, equation: "f = 1/T", unit: Hz, label: Fréquence}}
    constants:                          # valeurs fixes utilisées par les équations, s'il y en a
      g_L: {{value: 1.62, unit: m/s^2, label: Gravité lunaire}}
<<SOLUTION_EXAMPLE>>
    invente:                            # TOUJOURS en dernier : ce qui ne vient pas du document
      - "Réponses calculées : le document n'en donnait pas"
  - title: Ce que transporte une onde
    topic: Ondes
    type: conceptuel
    points: 4
    time_min: 4
    difficulty: 1
    body: |
      Que transporte une onde à la surface de l'eau ?
    choices: [De l'eau, De l'eau et de l'énergie, De l'énergie sans déplacement net de l'eau]
    answer: C                           # lettre de la bonne réponse
    explanation: |                      # pourquoi c'est la bonne réponse (rédigée par toi si le document n'en a pas)
      Une onde transporte de l'énergie : chaque particule d'eau oscille autour de sa position d'équilibre,
      sans se déplacer avec l'onde.
    invente: []
```
LaTeX : \\qty{{valeur}}{{unité}} pour une valeur et son unité (siunitx), $...$ pour les maths.
Variables (obligatoires dans chaque problème) : chaque donnée numérique d'un problème (une valeur avec son unité, que l'élève utilise dans ses calculs)
devient une variable \\v{{nom}} (nom court : lettres et chiffres, sans accent ; pas g, c, h, e, pi ni sigma, réservés
aux constantes), écrite \\qty{{\\v{{nom}}}}{{unité}} dans `body`. Décris-la sous `variables` avec `value` (la valeur du
document), un intervalle réaliste autour d'elle (`min`, `max`, `step` avec autant de décimales que le document) et
`unit` ; ajoute `si: 0.01` (cm), `si: 0.001` (g, ms) ou `si: 1000` (km, kHz) quand l'unité n'est pas SI.
Choisis l'intervalle pour que toutes les versions restent physiquement possibles (pas de racine négative,
vitesse de la source sous celle du son…). Un problème sans aucune donnée chiffrée en reçoit une que tu inventes.
Les constantes physiques (g, vitesse de la lumière, du son…) restent écrites telles quelles.
Réponses (obligatoires dans chaque problème) : sous `answers`, une entrée par sous-question numérique (a, b, c…)
avec `find` (le symbole cherché, pas le nom d'une variable), `equation`, l'équation physique en Python qui le relie aux variables
(SI, **, sqrt, sin, cos, log, pi, g, c ; une réponse précédente par son `find`), `unit` (SI) et `label`. Une
valeur fixe de l'énoncé qui n'est pas une variable va sous `constants`. Vérifie que l'équation redonne la
réponse du document avec ses valeurs ; si le document n'a pas de réponse, résous le problème toi-même et écris
l'équation qui y mène (une réponse que tu trouves seul se liste sous `invente`). Angles en degrés : sin(rad(th))
dans une équation, th = deg(atan(...)) pour un angle cherché, `unit: \\degree`. Une équation du second degré
prend `root: positive` (ou min, max, negative) pour choisir sa racine.
<<SOLUTION_RULES>>
N'écris pas d'espace pour répondre (pas de \\vfill ni de lignes) : l'application l'ajoute.
Les équations déjà écrites en LaTeX dans le document ($…$ ou \\[…\\]) se gardent telles quelles.
Images : les images du document sont numérotées dans l'ordre où elles apparaissent (1 pour la première) ; dans
le texte fourni, chacune est marquée [Image N]. Quand une question a besoin d'une image (schéma, graphique, figure),
écris [Image N] dans `body` à l'endroit où elle doit paraître et ajoute `figures: [N]` à la question.
L'application y place l'image elle-même : n'écris pas de \\includegraphics.""",
    "labo": """Format attendu (un seul laboratoire) :
```yaml
lab:
  title: Oscillations d'un pendule
  duration_h: 2                         # durée de la séance de labo, en heures
  body: |
    \\section*{{But}}
    ...
    \\section*{{Manipulations}}
    \\begin{{enumerate}}
      \\item ...
    \\end{{enumerate}}
  grid:                                 # grille d'évaluation, si le document en a une
    - {{criterion: Tableau des mesures avec incertitudes, points: 4}}
    - {{criterion: Analyse graphique, points: 6}}
```""",
    "echeancier": """Format attendu (l'échéancier d'une session : l'horaire de la semaine et les séances dans l'ordre) :
```yaml
echeancier:
  title: Échéancier — Automne 2026
  meetings:                             # périodes de la semaine ; kind = labo pour un local de labo
    - {{day: lundi, kind: theorie, hours: 2, room: B-202}}
    - {{day: jeudi, kind: labo, hours: 3, room: D-324}}
  sessions:                             # une entrée par séance, dans l'ordre du document
    - kind: theorie                     # theorie, labo (séance en local de labo) ou final
      topics: [Présentation du cours, "Section 1.1 : les MHS"]
    - kind: labo
      activity: "Laboratoire 1 : pendule simple"
    - kind: theorie
      activity: Examen 1
      exam: 1                           # numéro de l'examen, s'il y en a un à cette séance
```
Ne mets pas de dates : l'application date les séances d'après le calendrier de la session.""",
    "plan_de_cours": """Format attendu (les renseignements du plan de cours) :
```yaml
plan_de_cours:
  program: Sciences de la nature (200.B0)
  ponderation: 3-2-3
  credits: 2,66 unités
  prerequisites: ...
  description: |
    ...
  competency:
    code: 00UT
    statement: Analyser différentes situations ...
    elements:
      - {{id: "1", text: ...}}
  evaluations:
    - {{label: Examen 1, weight: 20, when: semaine 6}}
    - {{label: Rapports de laboratoire, weight: 25}}
  materials: |
    Manuel : ...
  contacts:
    - {{name: ..., office: ..., email: ..., availability: ...}}
  policies:
    - {{title: Remise des travaux en retard, text: ...}}
```""",
}


_TIKZ = """Figures en TikZ : redessine en TikZ chaque schéma du document utilisé par une question (masse-ressort, pendule,
plan incliné, corde, tuyau, sources et observateur, circuit, graphique simple…). Écris le dessin directement dans
`body`, à l'endroit de la figure : la marque [Image N] sur sa ligne, puis tout de suite le tikzpicture.
```yaml
    body: |
      Un bloc est attaché à un ressort.
      [Image 2]
      \\begin{{tikzpicture}}
        \\fill[pattern=north east lines] (0,-0.2) rectangle (6,0);
        \\draw[decorate,decoration={{coil,segment length=4pt}}] (0,0.4) -- (3,0.4);
        \\draw (3,0) rectangle (4,0.8) node[midway] {{$m$}};
      \\end{{tikzpicture}}
      Trouvez la période.
    figures: [2]
```
Bibliothèques permises : patterns, decorations.pathmorphing, arrows.meta (pas de \\usetikzlibrary). Garde les
étiquettes du schéma ; une valeur devenue variable s'y écrit \\qty{{\\v{{nom}}}}{{unité}}. Une photo ou une image
trop complexe garde seulement sa marque [Image N] : l'application place l'image du document."""


# the solutionnaire asked of the AI: written in full, Jo's five steps, each result a \Res that follows the values drawn
_SOLUTION_EXAMPLE = r"""    solution: |                         # le solutionnaire complet, une section par sous-question
      \subsubsection*{Question a) Période}
      \begin{enumerate}[label=\arabic*)]
          \item \textbf{Variables connues et recherchées :} $L = \qty{\v{L}}{m}$, $g_L = \qty{1.62}{m/s^2}$ ; variable recherchée : $T$
          \item \textbf{Équations pertinentes :}
          \[ T = 2\pi\sqrt{\frac{L}{g_L}} \]
          \item \textbf{Isolation de la variable recherchée :} $T$ est déjà isolée.
          \item \textbf{Résolution numérique :}
          \[ T = 2\pi\sqrt{\frac{\num{\v{L}}}{\num{1.62}}} = \Res{2*pi*sqrt((\v{L})/1.62)}{s} \]
          \item \textbf{Réponse :} $T = \mathbf{\Res{2*pi*sqrt((\v{L})/1.62)}{s}}$
      \end{enumerate}
      \subsubsection*{Question b) Fréquence}
      \begin{enumerate}[label=\arabic*)]
          \item \textbf{Variables connues et recherchées :} $T$ trouvée en a) ; variable recherchée : $f$
          \item \textbf{Équations pertinentes :}
          \[ f = \frac{1}{T} \]
          \item \textbf{Isolation de la variable recherchée :} $f$ est déjà isolée.
          \item \textbf{Résolution numérique :}
          \[ f = \frac{1}{\Res{2*pi*sqrt((\v{L})/1.62)}{s}} = \Res{1/(2*pi*sqrt((\v{L})/1.62))}{Hz} \]
          \item \textbf{Réponse :} $f = \mathbf{\Res{1/(2*pi*sqrt((\v{L})/1.62))}{Hz}}$
      \end{enumerate}"""

_SOLUTION_RULES = r"""Solutionnaire (obligatoire dans chaque problème) : `solution` contient le solutionnaire complet en LaTeX, comme
dans l'exemple, avec une section \subsubsection*{Question a) titre} par sous-question. Une sous-question numérique
suit toujours les 5 étapes numérotées : variables connues et recherchées ; équations pertinentes ; isolation de la
variable recherchée (l'équation réarrangée, en LaTeX) ; résolution numérique ; réponse en gras. Si le document a une
solution rédigée, suis ses étapes dans ce format.
Les données s'y écrivent \v{nom} (\qty{\v{nom}}{unité} ou \num{\v{nom}}) et chaque résultat \Res{formule}{unité}
(\Val{formule} pour un nombre sans unité) : LaTeX calcule la formule avec \fpeval pour chaque version tirée. Dans
une formule : chaque donnée s'écrit \v{nom}, entre parenthèses quand elle est élevée à une puissance ou peut être
négative ((\v{x})^2) ; * pour multiplier ; sqrt, ln, exp, pi ; sin, cos, tan en radians, sind, cosd, tand et
asind, acosd, atand en degrés ; aucun nom de variable nu (pas L, mais \v{L}) ; un résultat précédent se réécrit par
sa formule complète. Avec les valeurs du document, chaque \Res donne le même nombre que l'équation de `answers`,
dans l'unité affichée (en cm si l'énoncé est en cm).
Une sous-question qui n'est pas un calcul (explication, justification, tracé) s'explique en phrases complètes.<<DRAW>>
Un choix multiple a toujours `answer` et `explanation`."""

_SOLUTION_DRAW = """ Un
tracé demandé (rayons principaux, diagramme des forces, image formée, onde…) se dessine dans `solution` avec un
tikzpicture complet, sans marque [Image N]."""

_SOLUTION_LATER_EXAMPLE = """    solution: ''                        # vide : le solutionnaire est rédigé ensuite, question par question"""

_SOLUTION_LATER = """Solutionnaire : laisse `solution: ''` vide ; l'application le fait rédiger ensuite, question par question, à partir
de tes `answers`. Une sous-question qui n'est pas un calcul (explication, tracé) s'explique alors aussi.
Un choix multiple a toujours `answer` et `explanation`."""

_CHECK = """Avant de répondre, relis chaque problème : chaque nombre de l'énoncé utilisé dans un calcul est une variable
\\v{{nom}} déclarée sous `variables`, et chaque variable déclarée paraît dans `body` ; chaque équation n'utilise que des
variables, des `constants`, g, c, pi et les `find` des sous-questions précédentes ; avec les `value`, elle redonne la
réponse du document ; avec les `min` et les `max`, toutes les réponses restent réelles et physiques{res} ; le YAML
est valide (tout texte qui contient \\ est un bloc `|`, jamais entre guillemets doubles) ; `invente` est la dernière
clé de chaque question."""


def _solution_rules(tikz: bool = True) -> str:
    return _SOLUTION_RULES.replace("<<DRAW>>", _SOLUTION_DRAW if tikz else "")


def _questions_rules(fmt: str, solutions: bool, tikz: bool = True) -> str:
    return (fmt.replace("<<SOLUTION_EXAMPLE>>", _SOLUTION_EXAMPLE if solutions else _SOLUTION_LATER_EXAMPLE)
            .replace("<<SOLUTION_RULES>>", _solution_rules(tikz) if solutions else _SOLUTION_LATER))


def build_prompt(kind: str, *, course: str = "", topics: list[str] | None = None, text: str | None = None,
                 tikz: bool = True, names: list[str] | None = None, solutions: bool = True) -> str:
    """The instructions for the AI. With `text`, the document is inside the prompt (local AI, or a copy with the
    text pasted); without it, the teacher attaches the file to their own AI.
    `solutions`: the full solutionnaire in the same answer (False: left empty, written question by question after,
    `build_question_fix_prompt`, shorter answers for a local model)."""
    if kind not in KINDS:
        raise ImportError_(f"Type d'import inconnu : {kind}")
    hint = ("MHS                           # un de ces thèmes du cours : " + ", ".join(topics[:40])) if topics else \
        "MHS                           # le thème (chapitre) de la question"
    fmt = _FORMATS[kind].format(topic_hint=hint)
    parts = [_COMMON, _INVENT if kind == "questions" else _NO_INVENT,
             _questions_rules(fmt, solutions, tikz) if kind == "questions" else fmt]
    if kind == "questions" and tikz:
        parts.append(_TIKZ.format())
    if kind == "questions":
        parts.append(_CHECK.format(res=" ; chaque \\Res de la solution donne la même valeur que son équation"
                                   if solutions else ""))
    if course:
        parts.append(f"Cours : {course}.")
    if text is not None:
        parts.append("Document à convertir :\n<<<\n" + text[:MAX_TEXT] + "\n>>>")
    elif names and len(names) > 1:
        parts.append(f"Les {len(names)} documents à convertir sont joints à ce message, dans cet ordre : "
                     + ", ".join(f"{i}. {n}" for i, n in enumerate(names, 1)) + ". Convertis-les tous dans une seule "
                     "réponse. Numérote les images à la suite d'un document à l'autre : la première image du "
                     "document 2 suit la dernière du document 1, et ainsi de suite.")
    else:
        parts.append("Le document à convertir est joint à ce message.")
    return "\n\n".join(parts)


def _yaml_of(reply: str) -> str:
    m = re.search(r"```(?:ya?ml|json)?\s*\n(.*?)```", reply, re.S)
    return (m.group(1) if m else reply).strip()


def _failure_line(f: dict[str, Any]) -> str:
    head = f"- « {f.get('title') or '?'} »" + (f" (question {f['index']})" if f.get("index") else "")
    reasons = [str(x) for x in f.get("issues") or [] if x]
    if f.get("error"):
        line = f"{f['error']}"
        if f.get("near"):
            line += f" (près de : {f['near']})"
        if f.get("hint"):
            line += f". {f['hint']}"
        reasons.insert(0, "Ne compile pas avec pdflatex : " + line)
    return head + " :\n" + "\n".join(f"    - {r}" for r in reasons or ["erreur LaTeX"])


def build_fix_prompt(reply: str, failures: list[dict[str, Any]]) -> str:
    """Ask the AI to correct the questions that did not compile or were found incomplete (`issues`), and to send the
    whole YAML back (the route of « Avec une autre IA »: the answer replaces the earlier one)."""
    if not reply.strip():
        raise ImportError_("Aucune réponse à corriger.")
    if not failures:
        raise ImportError_("Aucune question à corriger.")
    return "\n\n".join([
        _COMMON,
        "Voici une conversion en YAML pour CourseGen. Les questions ci-dessous ne compilent pas avec pdflatex ou sont "
        "incomplètes. Corrige seulement ce qui est signalé (LaTeX : accolades, $…$, commandes inconnues, caractères "
        "spéciaux ; variables, équations, intervalles, solutionnaire complet avec \\Res) sans changer le sens ni les "
        "autres questions, et renvoie le bloc ```yaml complet, toutes les questions comprises, dans le même ordre. "
        "Garde les marques [Image N] et les tikzpicture qui les suivent, les listes `figures`, les listes `invente` "
        "et le bloc `tikz` s'il y en a un (corrige aussi le TikZ s'il est en cause).",
        "À corriger :\n" + "\n".join(_failure_line(f) for f in failures),
        "Règles du format (rappel) :\n" + _solution_rules(),
        "YAML à corriger :\n```yaml\n" + _yaml_of(reply) + "\n```",
    ])


def build_question_fix_prompt(item: dict[str, Any] | str, reasons: list[str], *, course: str = "",
                              topics: list[str] | None = None, tikz: bool = True) -> str:
    """One question sent back to the AI with what is wrong with it (or its solutionnaire to write): a short prompt
    that a local model answers well, its answer put back in place of the question (`replace_question`)."""
    hint = ("MHS                           # un de ces thèmes du cours : " + ", ".join((topics or [])[:40])) if topics \
        else "MHS                           # le thème (chapitre) de la question"
    rules = _questions_rules(_FORMATS["questions"].format(topic_hint=hint), True, tikz)
    raw = item if isinstance(item, str) else yaml.dump({"questions": [_clean_item(item)]}, Dumper=_Block,
                                                       allow_unicode=True, sort_keys=False, width=1000)
    parts = [_COMMON, _INVENT, rules]
    if tikz:
        parts.append(_TIKZ.format())
    if course:
        parts.append(f"Cours : {course}.")
    parts += [
        "Voici UNE question déjà convertie pour CourseGen. Corrige-la et complète-la :\n"
        + "\n".join(f"- {r}" for r in reasons),
        "Garde ce qui est bon : l'énoncé, les valeurs du document, les marques [Image N] et les tikzpicture qui les "
        "suivent, `figures`, `invente` (ajoute-y ce que tu inventes). Réponds avec un seul bloc ```yaml qui "
        "commence par « questions: » et contient cette seule question, complète, avec `invente` en dernier.",
        "Question :\n```yaml\n" + raw.strip() + "\n```",
    ]
    return "\n\n".join(parts)


def _clean_item(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if not str(k).startswith("_")}


def parse_question(reply: str) -> dict[str, Any] | None:
    """The question of an answer to `build_question_fix_prompt`, or None when it cannot be read."""
    try:
        data = parse_reply(reply)
    except ImportError_:
        return None
    qs = data.get("questions")
    item = qs[0] if isinstance(qs, list) and qs else data if "body" in data else None
    if not isinstance(item, dict) or "_unreadable" in item or not (item.get("body") or item.get("enonce")):
        return None
    return _clean_item(item)


def dump_reply(data: dict[str, Any]) -> str:
    """An answer as the app writes it back (the text the teacher sees and can still edit)."""
    out = {k: v for k, v in data.items() if not str(k).startswith("_")}
    if isinstance(out.get("questions"), list):
        out["questions"] = [(q["_unreadable"] if isinstance(q, dict) and "_unreadable" in q else q)
                            for q in out["questions"]]
        if any(isinstance(q, str) for q in out["questions"]):   # an unreadable one stays as it was written
            return "```yaml\n" + _dump_with_raw(out) + "```"
    return "```yaml\n" + yaml.dump(out, Dumper=_Block, allow_unicode=True, sort_keys=False, width=1000) + "```"


def _dump_with_raw(out: dict[str, Any]) -> str:
    text = "questions:\n"
    for q in out["questions"]:
        if isinstance(q, str):   # re-indented under « questions: » like the others
            lines = q.rstrip().split("\n")
            cut = len(lines[0]) - len(lines[0].lstrip(" "))
            text += "".join("  " + (ln[cut:] if ln[:cut].strip() == "" else ln.lstrip()) + "\n" for ln in lines)
        else:
            dumped = yaml.dump([q], Dumper=_Block, allow_unicode=True, sort_keys=False, width=1000)
            text += "".join("  " + ln + "\n" for ln in dumped.rstrip("\n").split("\n"))
    rest = {k: v for k, v in out.items() if k != "questions"}
    if rest:
        text += yaml.dump(rest, Dumper=_Block, allow_unicode=True, sort_keys=False, width=1000)
    return text


# ------------------------------------------------------------------ reading the answer
def parse_reply(text: str) -> dict[str, Any]:
    """The AI's YAML (or JSON), even wrapped in ``` fences or preceded by a sentence."""
    t = (text or "").strip()
    m = re.search(r"```(?:ya?ml|json)?\s*\n(.*?)```", t, re.S)
    if m:
        t = m.group(1)
    else:   # no fences, or an answer cut before its closing ``` (a local model's limit): what came is read
        start = re.search(r"^(questions|lab|echeancier|plan_de_cours)\s*:", t, re.M)
        if start:
            t = t[start.start():]
    try:
        data, repaired = IC.load_yaml(t)
    except yaml.YAMLError as exc:
        raise ImportError_(f"Réponse illisible (YAML attendu) : {str(exc).splitlines()[0]}") from exc
    if isinstance(data, list):
        data = {"questions": data}
    if not isinstance(data, dict):
        raise ImportError_("Réponse illisible : le format attendu commence par « questions: », « lab: », "
                           "« echeancier: » ou « plan_de_cours: ».")
    if repaired:
        data["_repaired"] = repaired
    return data


def slug(text: str, fallback: str = "question") -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:48]
    return t or fallback


def _num(v: Any, default: float) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default


_IMG_MARK = re.compile(r"\[\s*Image\s+(\d+)[^\]]*\]", re.I)
_IMG_INCLUDE = re.compile(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{\s*(?:Figures/)?image[-_ ]?(\d+)(?:\.\w+)?\s*\}", re.I)


def _place_inline(text: str, images: list[DocImage] | None, used: list[str], missing: list[str]) -> str:
    """The images marked in a choice or an explanation, within its line."""
    by_n = {im.n: im for im in images or []}

    def repl(m: re.Match) -> str:
        im = by_n.get(int(m.group(1)))
        if im is None:
            if f"Image {m.group(1)}" not in missing:
                missing.append(f"Image {m.group(1)}")
            return f"\\fbox{{Image {m.group(1)} manquante}}"
        if im.name not in used:
            used.append(im.name)
        return f"\\includegraphics[width=0.3\\linewidth]{{Figures/{im.name}}}"
    return _IMG_MARK.sub(repl, text)


def _figure_tex(name: str) -> str:
    width = "0.45" if not name.endswith(".pdf") else "0.6"
    return f"\n\\begin{{center}}\n    \\includegraphics[width={width}\\linewidth]{{Figures/{name}}}\n\\end{{center}}\n"


def place_figures(body: str, wanted: list[int], images: list[DocImage] | None,
                  tikz: dict[int, str] | None = None, drawn: list[int] | None = None) -> tuple[str, list[str], list[str]]:
    """Put the document's images where the AI marked them ([Image N]) and the others it listed at the end; an image
    with a TikZ drawing in `tikz` is drawn instead (its number added to `drawn`).
    Returns the body, the figure names it now uses, and what is missing."""
    by_n = {im.n: im for im in images or []}
    tikz = tikz or {}
    used: list[str] = []
    missing: list[str] = []

    def repl(m: re.Match) -> str:
        n = int(m.group(1))
        if n in tikz:
            if drawn is not None and n not in drawn:
                drawn.append(n)
            return TZ.block(tikz[n], n)
        im = by_n.get(n)
        if im is None:
            if f"Image {n}" not in missing:
                missing.append(f"Image {n}")
            return f"\\fbox{{Image {n} manquante}}"
        if im.name not in used:
            used.append(im.name)
        return _figure_tex(im.name)

    body = _IMG_INCLUDE.sub(repl, _IMG_MARK.sub(repl, body))
    for n in wanted:
        im = by_n.get(n)
        if n in tikz:
            if drawn is not None and n not in drawn:
                drawn.append(n)
                body = body.rstrip() + "\n" + TZ.block(tikz[n], n)
        elif im is None:
            if f"Image {n}" not in missing:
                missing.append(f"Image {n}")
        elif im.name not in used:
            used.append(im.name)
            body = body.rstrip() + "\n" + _figure_tex(im.name)
    return body, used, missing


def _figure_numbers(v: Any) -> list[int]:
    items = v if isinstance(v, list) else [v] if v not in (None, "") else []
    out = []
    for x in items:
        m = re.search(r"\d+", str(x))
        if m and int(m.group()) not in out:
            out.append(int(m.group()))
    return out


_RES_MACROS = (r"\providecommand{\Res}[2]{\qty[round-mode=figures,round-precision=3]{\fpeval{#1}}{#2}}" "\n"
               r"\providecommand{\Val}[1]{\num[round-mode=figures,round-precision=4]{\fpeval{#1}}}" "\n")


def _invented(item: dict[str, Any]) -> list[str]:
    """What the AI says it made up (`invente:`, the last key of a question): values, ranges, answers, steps…"""
    raw = next((item[k] for k in ("invente", "invented", "inventions") if k in item), None)
    if isinstance(raw, str):
        raw = re.split(r"\n+|\s*;\s*", raw)
    elif isinstance(raw, dict):
        raw = [f"{k} : {v}" for k, v in raw.items()]
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for x in raw:
        text = " : ".join(map(str, x.values())) if isinstance(x, dict) else str(x)
        t = re.sub(r"^[-*•]\s*", "", re.sub(r"\s+", " ", text)).strip()
        if t and t.lower().rstrip(".") not in ("rien", "aucun", "aucune", "none", "-") and t not in out:
            out.append(t[:300])
    return out[:30]


def _variables(item: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """The AI's variables as the bank writes them, and the document's value of each (its `value`)."""
    raw = item.get("variables")
    out: dict[str, Any] = {}
    values: dict[str, str] = {}
    if not isinstance(raw, dict):
        return out, values
    for k, v in raw.items():
        k = str(k)
        if not isinstance(v, dict):
            out[k] = {"type": "choice", "values": [v]}
            continue
        v = dict(v)
        val = v.pop("value", None)
        if val not in (None, ""):
            try:
                IV._number(str(val))
                values[k] = str(val)
            except ValueError:
                pass
        if "type" not in v and "values" not in v:
            dec = max((IV._decimals(str(v.get(x))) for x in ("min", "max", "step") if v.get(x) is not None), default=0)
            v["type"] = "decimal" if dec else "integer"
            if dec:
                v.setdefault("decimals", dec)
        out[k] = v
    return out, values


_PART_KEYS = ("find", "equation", "expr", "unit", "label", "symbol", "root")


def _constants(item: dict[str, Any], taken: set[str]) -> dict[str, Any]:
    """`constants` (g_L: {value: 1.62, unit, label}): fixed values that the equations use, as variables with a
    single value, so that the solutionnaire names them (« Gravité lunaire : g_L = 1,62 m/s² »)."""
    raw = item.get("constants")
    out: dict[str, Any] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            k = str(k)
            d = v if isinstance(v, dict) else {"value": v}
            try:
                val = IV._number(str(d.get("value")))
            except (TypeError, ValueError):
                continue
            if IV.valid_name(k) and k not in taken and k not in IV.RESERVED:
                out[k] = {"type": "choice", "values": [int(val) if val.is_integer() else val],
                          "label": str(d.get("label") or "Constante"), **({"unit": str(d["unit"])} if d.get("unit") else {})}
    return out


def _answers(item: dict[str, Any], variables: set[str]) -> dict[str, Any]:
    """`answers` as the parts of the solution, each an equation the app isolates and solves for every version
    (solution « auto »: Jo's five steps). A bare formula (`expr`) becomes `find = formula`; the constants of
    `constants` are written into the equations; a later answer may name an earlier one by its letter."""
    raw = item.get("answers") or item.get("reponses")
    if isinstance(raw, list):
        raw = {chr(97 + i): a for i, a in enumerate(raw)}
    if not isinstance(raw, dict):
        return {}
    taken = set(variables) | IV.RESERVED
    finds: dict[str, str] = {}
    parts: dict[str, Any] = {}
    for k, a in raw.items():
        key = str(k).strip(") ").lower()
        if isinstance(a, str):
            a = {"equation": a} if "=" in a else {"expr": a}
        if not isinstance(a, dict):
            continue
        p = {x: str(a[x]).strip() for x in _PART_KEYS if a.get(x) not in (None, "")}
        if p.get("equation") and "=" not in p["equation"]:
            p["expr"] = p.pop("equation")
        if not p.get("equation") and not p.get("expr"):
            continue
        find = p.get("find", "")
        if not IV.valid_name(find) or find in taken:
            if p.get("equation"):
                lhs = p["equation"].split("=", 1)[0].strip()
                find = lhs if IV.valid_name(lhs) and lhs not in taken else ""
            if not find:
                base = IV.UNITS.get(p.get("unit", ""), ("x",))[0]
                find = IV._name(base if base not in taken else "x", taken)
        taken.add(find)
        p["find"] = find
        if p.get("expr") and not p.get("equation"):
            p["equation"] = f"{find} = {p.pop('expr')}"
        p.pop("expr", None)
        for old, new in [(k2, f) for k2, f in finds.items() if k2 != f]:
            p["equation"] = re.sub(r"(?<![\w.])" + re.escape(old) + r"(?![\w(])", new, p["equation"])
        finds[key] = find
        parts[key] = p
    return parts


def question_drafts(L: Library, course: str, data: dict[str, Any],
                    images: list[DocImage] | None = None, *, auto_vars: bool = True,
                    edits: dict[str, Any] | None = None, tikz: bool = True,
                    images_for: set[int] | None = None, check: bool = True) -> list[dict[str, Any]]:
    """One draft per question: the payload the question editor saves, its problems, or why it was skipped.
    `images`: the document's images, placed where the AI asked for them (None: the document was not given).
    `auto_vars`: a problem without variables gets the document's values as variables (import_vars.detect).
    `edits`: the teacher's changes to the variables in the preview, by question number (import_vars.apply_edits).
    `tikz`: figures drawn in TikZ (the answer's `tikz:` block) instead of the document's images, except for the
    questions in `images_for` (the teacher's choice, or a drawing that did not compile).
    `check`: each question checked (import_check): `issues` lists what the AI must correct (sent back to it as is),
    also shown with the `problems`. False for questions no AI wrote (moodle_import): only what the teacher must see."""
    raw = data.get("questions")
    if not isinstance(raw, list) or not raw:
        raise ImportError_("Aucune question dans la réponse (une liste « questions: » est attendue).")
    taken = {q.id for q in L.questions(course)}
    drawings = TZ.drawings(data) if tikz else {}
    out = []
    for i, item in enumerate(raw, start=1):
        if isinstance(item, dict) and "_unreadable" in item:
            out.append({"index": i, "title": _title_of(item["_unreadable"], i),
                        "error": f"YAML illisible : {item.get('_error') or ''}".strip(" :"),
                        "issues": [f"Le YAML de cette question est illisible ({item.get('_error') or 'syntaxe'}) : "
                                   "renvoie-la complète, en YAML valide (textes LaTeX en bloc « | »)."]})
            continue
        if not isinstance(item, dict):
            out.append({"index": i, "error": "Entrée illisible", "issues": ["Cette entrée n'est pas une question."]})
            continue
        qtype = "conceptuel" if str(item.get("type") or "").lower().startswith("concept") or item.get("choices") else "developpement"
        topic = slug(item.get("topic") or "", "Importees")
        name = slug(item.get("name") or item.get("title") or f"question_{i}")
        base, n = name, 1
        while f"{course}/{topic}/{name}" in taken:
            n += 1
            name = f"{base}_{n}"
        taken.add(f"{course}/{topic}/{name}")
        body = TZ.strip_inline(str(item.get("body") or item.get("enonce") or "")).strip()
        wanted = _figure_numbers(item.get("figures"))
        mine_tikz = {} if i in (images_for or set()) else drawings
        drawn: list[int] = []
        body, figures, missing = place_figures(body, wanted, images, mine_tikz, drawn)
        meta: dict[str, Any] = {
            "title": str(item.get("title") or name.replace("_", " ")).strip(),
            "subtopic": str(item.get("subtopic") or "").strip(),
            "type": qtype,
            "points": _num(item.get("points"), 4 if qtype == "conceptuel" else 20),
            "time_min": _num(item.get("time_min"), 4 if qtype == "conceptuel" else 15),
            "difficulty": int(min(5, max(1, _num(item.get("difficulty"), 3)))),
            "tags": ["importée"],
            "needs_review": True,
        }
        invented = _invented(item)
        if invented:
            meta["invented"] = invented
        variables, values = _variables(item)
        if item.get("answers") or item.get("reponses"):
            variables.update(_constants(item, set(variables)))
        if variables:
            meta["variables"] = variables
        parts = _answers(item, set(variables))
        if qtype == "conceptuel":
            choices = [_place_inline(str(c).strip(), images, figures, missing) for c in item.get("choices") or []
                       if str(c).strip()]
            meta["choices"] = choices
            meta["answer"] = str(item.get("answer") or "").strip().upper()[:1]
            if item.get("explanation"):
                meta["explanation"] = _place_inline(str(item["explanation"]).strip(), images, figures, missing)
            if item.get("pin_last"):   # choices whose order is kept (« Toutes ces réponses », Vrai/Faux)
                meta["pin_last"] = int(_num(item["pin_last"], 0))
            if choices and r"\choices" not in body:
                body += "\n\n\\choices"
        sol = TZ.strip_inline(str(item.get("solution") or "")).strip()
        detected: list[IV.Found] = []
        if auto_vars and qtype == "developpement" and not variables:
            body, sol, detected = IV.detect(body, sol)
            if detected:
                meta["variables"] = {f.name: f.spec for f in detected}
                values.update({f.name: f.text for f in detected})
        # the solutionnaire: the document's (written), or the app's from the equations of the answers
        meta["solution"] = {"mode": "manual", "file": f"{name}.sol.tex"} if sol else {"mode": "auto" if parts else "none"}
        if parts:
            if detected:   # the AI's equations name its own variables: they were not replaced by detected ones
                parts = {}
                meta["solution"].pop("parts", None)
                if not sol:
                    meta["solution"]["mode"] = "none"
            else:
                meta["solution"]["parts"] = parts
        doc_values = dict(values)
        mine = (edits or {}).get(str(i)) or {}
        body, sol = IV.apply_edits(meta, body, sol, values, mine)
        if "\\Res{" in sol and "\\providecommand{\\Res}" not in sol:
            sol = _RES_MACROS + sol
        sol, sol_figures, sol_missing = place_figures(sol, [], images, mine_tikz, drawn)
        figures += [f for f in sol_figures if f not in figures]
        missing += [m for m in sol_missing if m not in missing]
        if figures:
            meta["figures"] = figures

        payload = {"course": course, "topic": topic, "name": name, "meta": meta, "body": body + "\n", "solution_tex": sol}
        draft: dict[str, Any] = {"index": i, "id": f"{course}/{topic}/{name}", "title": meta["title"], "type": qtype,
                                 "topic": topic, "payload": payload, "tikz": drawn, "invented": invented}
        if drawn:   # the same question with the document's images, if a drawing does not compile
            b2, f2, m2 = place_figures(TZ.as_images(body), [], images)
            s2, sf2, sm2 = place_figures(TZ.as_images(sol), [], images)
            draft["with_images"] = {"body": b2 + "\n", "solution_tex": s2, "figures": f2 + [f for f in sf2 if f not in f2],
                                    "missing": m2 + [x for x in sm2 if x not in m2]}
        elif i in (images_for or set()) and any(n in drawings for n in TZ.wanted({"questions": [item]})):
            draft["tikz_available"] = True
        try:
            if not NAME_RE.match(topic) or not NAME_RE.match(name):
                raise QuestionError("nom invalide")
            q = Question.from_dict(draft["id"], meta, payload["body"], solution_tex=sol)
            draft["problems"] = q.problems()
            draft["variables"] = [{"name": n, "value": values.get(n), "auto": any(f.name == n for f in detected),
                                   **v.to_dict()} for n, v in q.variables.items()]
            draft["fixed"] = [{"name": n, "value": doc_values[n]} for n, c in mine.items()
                              if c is None and n in doc_values and n not in q.variables]
            draft["answers"], why = IV.answers(q, values)
            if why:
                draft["problems"].append(why)
            draft["solution"] = q.solution_mode
            if q.type == "developpement" and q.solution_mode == "none":
                draft["problems"].append("Aucun solutionnaire : ni solution dans le document, ni équation des réponses "
                                         "(ajoutez `answers` à la réponse de l'IA, ou rédigez-la dans l'éditeur)." if check
                                         else "Aucun solutionnaire : rédigez-le dans l'éditeur.")
            if detected and sol:
                draft["problems"].append("Valeurs du document devenues variables : les résultats écrits dans la solution "
                                         "restent ceux du document, à remplacer par \\Res{formule}{unité}.")
            if missing:
                draft["problems"].append(
                    f"{', '.join(missing)} du document introuvable"
                    + (" : choisissez le document (étape 2) pour importer ses images." if images is None else "."))
            if isinstance(item.get("notes"), list):
                draft["problems"] += [str(x) for x in item["notes"]]
            if not check and not why:
                draft["problems"] += [x for xs in IC.numeric_issues(q, values) for x in xs]
            if check:
                issues = IC.item_issues(item)
                if why:
                    issues.append(why + " : corrige l'équation (noms, parenthèses, unités SI).")
                more, warnings = IC.numeric_issues(q, values) if not why else ([], [])
                issues += more
                draft["issues"] = [x for x in dict.fromkeys(issues) if x not in draft["problems"]]
                draft["problems"] += [x for x in warnings if x not in draft["problems"]]
        except (QuestionError, ValueError, TypeError) as exc:
            draft["error"] = str(exc)
            draft["issues"] = [f"La question ne se lit pas : {exc}."]
        out.append(draft)
    return out


def _title_of(raw: str, i: int) -> str:
    m = re.search(r"title\s*:\s*(.+)", raw or "")
    return m.group(1).strip().strip("'\"")[:80] if m else f"Question {i}"


def save_questions(L: Library, drafts: list[dict[str, Any]], author: str = "",
                   images: list[DocImage] | None = None) -> list[str]:
    """Save the drafts in my bank (« à réviser »), with the document's images they use as figures."""
    by_name = {im.name: im for im in images or []}
    saved = []
    for d in drafts:
        for f in (d.get("payload") or d).get("meta", {}).get("figures") or []:
            im = by_name.get(f)
            dest = L.figures_dir / f
            if im is not None and not dest.exists():
                L.figures_dir.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(im.data)
    for d in drafts:
        p = d.get("payload") or d
        qid = f"{p['course']}/{p['topic']}/{p['name']}"
        if not all(NAME_RE.match(x or "") for x in (p.get("course"), p.get("topic"), p.get("name"))):
            raise ImportError_(f"Nom invalide : {qid}")
        q = Question.from_dict(qid, p.get("meta") or {}, p.get("body") or "", solution_tex=p.get("solution_tex") or "")
        q.extra["needs_review"] = True
        L.save_question(q, author=author)
        saved.append(qid)
    return saved


def lab_draft(course: str, data: dict[str, Any]) -> dict[str, Any]:
    raw = data.get("lab") or data.get("labo")
    if not isinstance(raw, dict):
        raise ImportError_("Aucun laboratoire dans la réponse (« lab: » est attendu).")
    title = str(raw.get("title") or "Laboratoire importé").strip()
    meta: dict[str, Any] = {"title": title, "tags": ["importé"]}
    if raw.get("duration_h") not in (None, ""):
        meta["duration_h"] = _num(raw.get("duration_h"), 0) or None
    grid = [g for g in raw.get("grid") or [] if isinstance(g, dict) and g.get("criterion")]
    if grid:
        meta["grille"] = {"criteria": grid}
    lab = LB.Lab.from_dict(course, slug(title, "labo").lower(), meta, str(raw.get("body") or "").strip() + "\n")
    return {"name": lab.name, "title": lab.title, "duration_h": lab.duration_h, "meta": lab.meta_dict(), "body": lab.body,
            "grid_total": lab.grid_total or None}


def plan_draft(course: str, name: str, calendar: str, data: dict[str, Any]) -> PL.CoursePlan:
    raw = data.get("echeancier")
    if not isinstance(raw, dict):
        raise ImportError_("Aucun échéancier dans la réponse (« echeancier: » est attendu).")
    sessions = []
    for s in raw.get("sessions") or []:
        if not isinstance(s, dict):
            continue
        s = {k: v for k, v in s.items() if k in {"kind", "topics", "activity", "exam", "note", "due"}}
        sessions.append(s)
    d = {"calendar": calendar, "title": str(raw.get("title") or "").strip(), "placement": "ordre",
         "meetings": [m for m in raw.get("meetings") or [] if isinstance(m, dict)], "sessions": sessions}
    return PL.CoursePlan.from_dict(course, name, d)


def course_info_draft(course: str, data: dict[str, Any], current: PC.CourseInfo | None = None) -> PC.CourseInfo:
    """The imported fields over the current plan de cours: what the document does not give stays as it was."""
    raw = data.get("plan_de_cours") or data.get("plan")
    if not isinstance(raw, dict):
        raise ImportError_("Aucun plan de cours dans la réponse (« plan_de_cours: » est attendu).")
    base = current.to_dict() if current is not None else {}
    merged = {**base, **{k: v for k, v in raw.items() if v not in (None, "", [], {})}}
    return PC.CourseInfo.from_dict(course, merged)
