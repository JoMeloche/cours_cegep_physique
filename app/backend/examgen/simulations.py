"""Simulations: physics simulations made by the local AI (or from a starter model), in two modes.

    interactive   a self-contained HTML5 page (canvas or JSXGraph, KaTeX, sliders) that runs in the browser
    manim         a Manim Community scene (class SimScene) rendered to MP4: 480p draft, 1080p final

Files in the library, one folder per simulation:

    simulations/<course>/<slug>/sim.yaml      title, mode, prompt, source_question, parameters, created_at
    simulations/<course>/<slug>/sim.html      the interactive page (refers to /vendor/jsxgraph… and /vendor/katex…)
    simulations/<course>/<slug>/scene.py      the manim scene, checked (imports, forbidden calls) before it runs
    simulations/<course>/<slug>/preview.mp4   the 480p draft
    simulations/<course>/<slug>/final.mp4     the 1080p export
    simulations/<course>/<slug>/history/      earlier versions (code + parameters), before each AI change, to go back

The page refers to the JSXGraph and KaTeX files bundled with the app (app/frontend/public/vendor); whenever it
leaves the app (preview, student link, download, Moodle) those files are inlined, so it works offline.
"""
from __future__ import annotations

import ast
import base64
import datetime as dt
import difflib
import functools
import html as H
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable

import yaml

from .sim_templates import BY_KEY, MANIM_HELPERS, TEMPLATES

SIM_DIR = "simulations"
TRASH = ".corbeille"
MODES = ("interactive", "manim")
SCENE = "SimScene"
QUALITIES = {"draft": ("l", "preview.mp4", "480p"), "hd": ("h", "final.mp4", "1080p")}
VALIDATE_TIMEOUT = 45          # the draft render that checks a scene
HD_TIMEOUT = 15 * 60
MAX_RETRIES = 2                # the AI gets two chances to fix its own code
MAX_CODE = 400_000
HISTORY = "history"
MAX_HISTORY = 20               # earlier versions kept per simulation (the oldest go first)
VERSION_RE = re.compile(r"^\d{8}-\d{6}-\d{6}$")
RUNTIME = (Path(__file__).parent / "templates" / "sim_runtime.js").read_text(encoding="utf-8")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class SimError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------- model

def slugify(text: str, fallback: str = "simulation") -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:50]
    return s or fallback


def check_slug(slug: Any) -> str:
    s = str(slug or "").strip()
    if not SLUG_RE.match(s):
        raise SimError(f"Nom de simulation invalide : {s!r}")
    return s


def _num(v: Any, what: str) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError) as exc:
        raise SimError(f"{what} : nombre invalide ({v!r})") from exc


def _tidy(x: float) -> int | float:
    return int(x) if float(x).is_integer() else round(x, 6)


def clean_params(raw: Any) -> list[dict[str, Any]]:
    """The sliders of sim.yaml: name, label, min, max, step, default (checked, kept in order)."""
    out, seen = [], set()
    for p in raw or []:
        if not isinstance(p, dict):
            continue
        name = str(p.get("name") or "").strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$", name) or name in seen:
            continue
        seen.add(name)
        d: dict[str, Any] = {"name": name, "label": str(p.get("label") or name).strip()}
        if p.get("type") in ("choice", "bool"):
            d["type"] = p["type"]
            if p["type"] == "choice":
                d["options"] = [{"value": str(o.get("value")), "label": str(o.get("label") or o.get("value"))}
                                for o in p.get("options") or [] if isinstance(o, dict)]
            d["default"] = p.get("default")
            out.append(d)
            continue
        lo, hi = _num(p.get("min", 0), name), _num(p.get("max", 1), name)
        if hi < lo:
            lo, hi = hi, lo
        step = abs(_num(p.get("step") or (hi - lo) / 100 or 1, name)) or 1
        default = min(max(_num(p.get("default", lo), name), lo), hi)
        d.update({"min": _tidy(lo), "max": _tidy(hi), "step": _tidy(step), "default": _tidy(default)})
        if p.get("unit"):
            d["unit"] = str(p["unit"])
        out.append(d)
    return out


@dataclass
class Simulation:
    course: str
    slug: str
    title: str
    mode: str = "interactive"
    prompt: str = ""
    source_question: str = ""
    parameters: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = ""
    template: str = ""              # the starter model it came from, if any
    status: str = "ok"              # ok | a_corriger (the AI could not fix its code: edit it by hand)
    errors: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.course}/{self.slug}"

    @classmethod
    def from_dict(cls, course: str, slug: str, d: dict[str, Any]) -> "Simulation":
        from .planner import check_code
        d = dict(d or {})
        mode = str(d.pop("mode", "interactive") or "interactive")
        if mode not in MODES:
            raise SimError(f"Mode inconnu : {mode!r} (interactive ou manim)")
        d.pop("course", None)
        sim = cls(course=check_code(course, "Cours"), slug=check_slug(slug), title=str(d.pop("title", "") or slug).strip(),
                  mode=mode, prompt=str(d.pop("prompt", "") or "").strip(),
                  source_question=str(d.pop("source_question", "") or "").strip(),
                  parameters=clean_params(d.pop("parameters", None)), created_at=str(d.pop("created_at", "") or ""),
                  template=str(d.pop("template", "") or ""), status=str(d.pop("status", "ok") or "ok"),
                  errors=[str(e) for e in d.pop("errors", None) or []])
        sim.extra = d
        return sim

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title, "course": self.course, "mode": self.mode, "prompt": self.prompt,
                               "source_question": self.source_question, "parameters": self.parameters,
                               "created_at": self.created_at}
        if self.template:
            out["template"] = self.template
        if self.status != "ok":
            out["status"] = self.status
            out["errors"] = self.errors
        out.update(self.extra)
        return out


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(str, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None))


class SimStore:
    def __init__(self, root: Path):
        self.root = Path(root) / SIM_DIR

    def dir(self, course: str, slug: str) -> Path:
        from .planner import check_code
        return self.root / check_code(course, "Cours") / check_slug(slug)

    def exists(self, course: str, slug: str) -> bool:
        try:
            return (self.dir(course, slug) / "sim.yaml").is_file()
        except (SimError, ValueError):
            return False

    def get(self, course: str, slug: str) -> Simulation:
        p = self.dir(course, slug) / "sim.yaml"
        if not p.is_file():
            raise FileNotFoundError(f"{course}/{slug}")
        return Simulation.from_dict(course, slug, yaml.safe_load(p.read_text(encoding="utf-8")) or {})

    def all(self, course: str) -> tuple[list[Simulation], dict[str, str]]:
        from .planner import check_code
        d = self.root / check_code(course, "Cours")
        out, errors = [], {}
        if d.is_dir():
            for sub in sorted(d.iterdir()):
                if sub.is_dir() and (sub / "sim.yaml").is_file():
                    try:
                        out.append(self.get(course, sub.name))
                    except (SimError, ValueError, yaml.YAMLError) as exc:
                        errors[f"{course}/{sub.name}"] = str(exc)
        return out, errors

    def new_slug(self, course: str, title: str) -> str:
        base = slugify(title)
        slug, n = base, 2
        while self.dir(course, slug).exists():
            slug, n = f"{base}_{n}", n + 1
        return slug

    def save(self, sim: Simulation, *, html: str | None = None, scene: str | None = None) -> Path:
        d = self.dir(sim.course, sim.slug)
        d.mkdir(parents=True, exist_ok=True)
        if not sim.created_at:
            sim.created_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        for text, name in ((html, "sim.html"), (scene, "scene.py")):
            if text is not None:
                if len(text) > MAX_CODE:
                    raise SimError("Code trop long (400 000 caractères au plus)")
                (d / name).write_text(text, encoding="utf-8")
        (d / "sim.yaml").write_text(yaml.dump(sim.to_dict(), Dumper=_Dumper, allow_unicode=True, sort_keys=False),
                                    encoding="utf-8")
        return d

    def read(self, course: str, slug: str, name: str) -> str:
        p = self.dir(course, slug) / name
        return p.read_text(encoding="utf-8") if p.is_file() else ""

    # ------------------------------------------------------------------ earlier versions

    def snapshot(self, sim: Simulation, label: str) -> str:
        """Keep the current code and parameters as an earlier version, before a change (« Modifier avec l'IA »,
        « Corriger avec l'IA », a restore). Returns its id; nothing is kept when there is no code yet."""
        html, scene = self.read(sim.course, sim.slug, "sim.html"), self.read(sim.course, sim.slug, "scene.py")
        if not html.strip() and not scene.strip():
            return ""
        d = self.dir(sim.course, sim.slug) / HISTORY
        d.mkdir(parents=True, exist_ok=True)
        now = dt.datetime.now(dt.timezone.utc)
        vid = now.strftime("%Y%m%d-%H%M%S-%f")
        while (d / f"{vid}.json").exists():
            now += dt.timedelta(microseconds=1)
            vid = now.strftime("%Y%m%d-%H%M%S-%f")
        data = {"at": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"), "label": str(label)[:300],
                "title": sim.title, "parameters": sim.parameters, "html": html, "scene": scene}
        (d / f"{vid}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        for old in sorted(d.glob("*.json"))[:-MAX_HISTORY]:
            old.unlink(missing_ok=True)
        return vid

    def history(self, course: str, slug: str) -> list[dict[str, Any]]:
        """The earlier versions, newest first: id, date, what came after it (label), and what it holds."""
        d = self.dir(course, slug) / HISTORY
        out = []
        for p in sorted(d.glob("*.json"), reverse=True) if d.is_dir() else []:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({"id": p.stem, "at": str(data.get("at") or ""), "label": str(data.get("label") or ""),
                        "has_html": bool(str(data.get("html") or "").strip()),
                        "has_scene": bool(str(data.get("scene") or "").strip())})
        return out

    def version(self, course: str, slug: str, vid: str) -> dict[str, Any]:
        if not VERSION_RE.match(str(vid or "")):
            raise SimError(f"Version invalide : {vid!r}")
        p = self.dir(course, slug) / HISTORY / f"{vid}.json"
        if not p.is_file():
            raise FileNotFoundError(f"{course}/{slug}@{vid}")
        return json.loads(p.read_text(encoding="utf-8"))

    def video(self, course: str, slug: str, quality: str) -> Path:
        return self.dir(course, slug) / QUALITIES[quality][1]

    def best_video(self, course: str, slug: str) -> Path | None:
        for q in ("hd", "draft"):
            p = self.video(course, slug, q)
            if p.is_file():
                return p
        return None

    def trash(self, course: str, slug: str) -> Path:
        """Move the folder to simulations/.corbeille/<course>/ (nothing is lost by a wrong click)."""
        src = self.dir(course, slug)
        if not src.is_dir():
            raise FileNotFoundError(f"{course}/{slug}")
        dest = self.root / TRASH / course / f"{slug}-{dt.datetime.now():%Y%m%d-%H%M%S}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), dest)
        return dest


# ---------------------------------------------------------------------------------------------- vendor files

def vendor_dirs() -> list[Path]:
    here = Path(__file__).parent
    out = []
    if os.environ.get("EXAMGEN_STATIC"):
        out.append(Path(os.environ["EXAMGEN_STATIC"]) / "vendor")
    out += [here / "static" / "vendor", here.parents[1] / "frontend" / "public" / "vendor"]
    return out


def vendor_file(rel: str) -> Path | None:
    rel = rel.split("?")[0].lstrip("/")
    if rel.startswith("vendor/"):
        rel = rel[len("vendor/"):]
    if not rel or ".." in rel.split("/"):
        return None
    for d in vendor_dirs():
        p = d / rel
        if p.is_file():
            return p
    return None


# Known CDN addresses of JSXGraph and KaTeX -> the files bundled with the app.
_CDN = [
    (re.compile(r"""(?:https?:)?//[^"'\s>]*jsxgraph[^"'\s>]*/jsxgraphcore(?:\.min)?\.js"""), "/vendor/jsxgraph/jsxgraphcore.js"),
    (re.compile(r"""(?:https?:)?//[^"'\s>]*jsxgraph[^"'\s>]*/jsxgraph(?:\.min)?\.css"""), "/vendor/jsxgraph/jsxgraph.css"),
    (re.compile(r"""(?:https?:)?//[^"'\s>]*katex[^"'\s>]*/auto-render(?:\.min)?\.js"""), "/vendor/katex/contrib/auto-render.min.js"),
    (re.compile(r"""(?:https?:)?//[^"'\s>]*katex[^"'\s>]*/katex(?:\.min)?\.js"""), "/vendor/katex/katex.min.js"),
    (re.compile(r"""(?:https?:)?//[^"'\s>]*katex[^"'\s>]*/katex(?:\.min)?\.css"""), "/vendor/katex/katex.min.css"),
    (re.compile(r"""(?<=["'])(?:\./|/static/)?vendor/"""), "/vendor/"),
]


def rewrite_cdn(html: str) -> str:
    for rx, local in _CDN:
        html = rx.sub(local, html)
    return html


class _Refs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs: list[tuple[str, str, str]] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for key in ("src", "href", "data"):
            v = (a.get(key) or "").strip()
            if v and tag in ("script", "link", "img", "iframe", "audio", "video", "source", "object", "embed"):
                self.refs.append((tag, key, v))


def validate_html(html: str) -> tuple[str, list[str]]:
    """The page with CDN links pointed at the bundled files, and what is still wrong with it."""
    html = rewrite_cdn(html or "")
    errors: list[str] = []
    low = html.lower()
    if "<html" not in low or "<body" not in low:
        errors.append("La page doit être un document HTML complet (<html>, <head>, <body>).")
    p = _Refs()
    try:
        p.feed(html)
    except Exception as exc:   # noqa: BLE001 - html.parser is lenient; anything here is a broken page
        errors.append(f"HTML illisible : {exc}")
    for tag, key, v in p.refs:
        if re.match(r"(?i)^(https?:)?//", v):
            errors.append(f"Ressource externe interdite : <{tag} {key}=\"{v}\"> (la page doit fonctionner hors ligne).")
        elif v.startswith("/vendor/") and vendor_file(v) is None:
            errors.append(f"Fichier inconnu : {v} (seuls JSXGraph et KaTeX sont fournis).")
    if re.search(r"""(?i)@import\s+(url\()?["']?(https?:)?//""", html) or re.search(r"(?i)\bfetch\s*\(\s*['\"]https?:", html):
        errors.append("La page ne doit rien charger d'internet (fetch, @import).")
    errors += lint_api(html, [v for _, _, v in p.refs])
    return html, errors


# The JSXGraph element types (board.create('…')), read from the bundled library; this list if it is missing.
_JSX_TYPES = {"point", "glider", "intersection", "line", "segment", "arrow", "axis", "circle", "ellipse", "polygon",
              "regularpolygon", "polygonalchain", "curve", "functiongraph", "plot", "spline", "arc", "sector", "angle",
              "text", "image", "slider", "grid", "ticks", "transform", "group", "button", "checkbox", "input"}


@functools.lru_cache(maxsize=1)
def jsx_types() -> frozenset[str]:
    f = vendor_file("/vendor/jsxgraph/jsxgraphcore.js")
    found = set(re.findall(r'registerElement\("([A-Za-z0-9_]+)"', f.read_text(encoding="utf-8"))) if f else set()
    return frozenset(t.lower() for t in found) if len(found) > 20 else frozenset(_JSX_TYPES)


_SCRIPTS = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.S | re.I)
_CREATE = re.compile(r"""\.create\(\s*(['"])([A-Za-z0-9_]+)\1\s*,\s*\[""")


def _flat_args(js: str, start: int) -> int | None:
    """How many items the array literal at `start` (just after its « [ ») holds, when none of them is an array."""
    depth, items = 0, 1
    for i in range(start, len(js)):
        c = js[i]
        if c == "[" and depth == 0:
            return None
        if c in "[({":
            depth += 1
        elif c in "])}":
            if depth == 0:
                return items if c == "]" and js[start:i].strip() else None
            depth -= 1
        elif c == "," and depth == 0:
            items += 1
    return None


def lint_api(html: str, refs: list[str]) -> list[str]:
    """Calls the AI often invents in JSXGraph and KaTeX: each one stops the page, or draws nothing, in the browser."""
    js = "\n".join(_SCRIPTS.findall(html))
    has = lambda name: any(name in r for r in refs)   # noqa: E731
    errors: list[str] = []
    if re.search(r"\bJXG\b", js) and not has("jsxgraphcore"):
        errors.append("La page utilise JXG sans charger <script src=\"/vendor/jsxgraph/jsxgraphcore.js\"></script>.")
    if re.search(r"\bkatex\.", js) and not has("katex.min.js"):
        errors.append("La page utilise katex sans charger <script src=\"/vendor/katex/katex.min.js\"></script>.")
    if re.search(r"\bgetBoard\s*\(", js):
        errors.append("JXG.JSXGraph.getBoard n'existe pas : initBoard retourne le tableau, "
                      "const board = JXG.JSXGraph.initBoard('box', {...});")
    if re.search(r"\brenderMathInHTML\b", js):
        errors.append("renderMathInHTML n'existe pas : utilisez katex.render(tex, element, {throwOnError: false}).")
    if re.search(r"\brenderMathInElement\s*\(", js) and not has("auto-render"):
        errors.append("renderMathInElement exige <script src=\"/vendor/katex/contrib/auto-render.min.js\"></script> "
                      "(ou utilisez katex.render).")
    if not re.search(r"\bJXG\b", js):
        return errors
    known = jsx_types()
    bad: list[str] = []
    for m in _CREATE.finditer(js):
        kind = m.group(2).lower()
        if kind not in known:
            bad.append(m.group(2))
            continue
        n = _flat_args(js, m.end())
        if kind in ("arrow", "segment", "line") and n == 4:
            errors.append(f"board.create('{kind}', [x1, y1, x2, y2]) est invalide : "
                          f"board.create('{kind}', [[x1, y1], [x2, y2]]).")
        elif kind == "circle" and n == 3:
            errors.append("board.create('circle', [x, y, r]) est invalide : board.create('circle', [[x, y], r]).")
    for k in dict.fromkeys(bad):
        errors.append(f"board.create('{k}', ...) : « {k} » n'est pas un élément JSXGraph. Utilisez 'polygon' "
                      "(rectangle, forme), 'arrow' (vecteur), 'circle', 'segment', 'point', 'text', 'curve'.")
    return list(dict.fromkeys(errors))


def _font_data(css: str, base: Path) -> str:
    def repl(m: re.Match) -> str:
        name = m.group(1)
        f = base / name
        if not name.endswith(".woff2") or not f.is_file():
            return "url(data:,)"          # only the woff2 fonts are bundled; every current browser reads them
        return "url(data:font/woff2;base64," + base64.b64encode(f.read_bytes()).decode() + ")"
    return re.sub(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", repl, css)


def inline_vendor(html: str) -> str:
    """Put the bundled JSXGraph / KaTeX files inside the page: one file that works anywhere, offline."""
    def script(m: re.Match) -> str:
        f = vendor_file(m.group(2))
        if f is None:
            return m.group(0)
        code = f.read_text(encoding="utf-8").replace("</script", "<\\/script")
        return f"<script>{code}</script>"

    def link(m: re.Match) -> str:
        f = vendor_file(m.group(1))
        if f is None:
            return m.group(0)
        return f"<style>{_font_data(f.read_text(encoding='utf-8'), f.parent)}</style>"

    html = re.sub(r"""<script\b([^>]*?)\bsrc\s*=\s*["'](/vendor/[^"']+)["'][^>]*>\s*</script>""", script, html, flags=re.I)
    html = re.sub(r"""<link\b[^>]*?\bhref\s*=\s*["'](/vendor/[^"']+\.css)["'][^>]*>""", link, html, flags=re.I)
    return html


# Sent to the app by the page in the preview: its errors, with the line of the teacher's code (not of the page with the
# libraries inside), and pages that create JSXGraph objects in their animation loop (they slow down, then freeze).
# One line: put after <head>, it moves no line of the page.
ERROR_REPORTER = ("<script>(function(){var M=__LINES__;"
    "function send(m){try{parent.postMessage({type:'coursegen-sim-error',message:String(m)},'*')}catch(e){}}"
    "function at(L){for(var i=0;i<M.length;i++){var b=M[i];if(L>=b[0]&&L<b[0]+b[2])return ' (ligne '+(L-b[0]+b[1])+' du code)'}"
    "return ' (dans une bibliothèque : vérifiez les arguments passés à JSXGraph ou KaTeX)'}"
    "window.addEventListener('error',function(e){send((e.message||'Erreur')+(e.lineno?at(e.lineno):''))});"
    "window.addEventListener('unhandledrejection',function(e){send(e.reason&&e.reason.message||e.reason)});"
    "window.addEventListener('load',function(){var B=window.JXG&&JXG.Board&&JXG.Board.prototype;if(!B||!B.create)return;"
    "var c=B.create,n=0;B.create=function(){if(++n===400)send(\"Trop d'objets JSXGraph créés après le chargement de la page : "
    "board.create(...) est appelé à chaque image ou à chaque mouvement de curseur, la page ralentit puis gèle. Crée chaque "
    "objet une seule fois au départ, avec des coordonnées en fonctions qui lisent l'état (ex. [() => S.x, () => S.y]), "
    "puis appelle seulement board.update() dans la boucle.\");return c.apply(this,arguments)}});})();</script>")


def _line_map(code: str, page: str) -> list[list[int]]:
    """[first line in the page, same line in the code, how many lines] for each run of lines the two share."""
    a, b = code.split("\n"), page.split("\n")
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return [[m.b + 1, m.a + 1, m.size] for m in blocks if m.size]


# The page runs in an opaque origin (sandbox) and can load nothing: it cannot reach the app or the network.
PAGE_CSP = ("default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval'; style-src 'unsafe-inline'; "
            "img-src data: blob:; font-src data:; media-src data: blob:; sandbox allow-scripts")


def serve_page(html: str, *, report_errors: bool = False) -> str:
    code = rewrite_cdn(html)
    out = inline_vendor(code)
    if report_errors:   # first thing in the page, so it catches the errors of every other script
        rep = ERROR_REPORTER.replace("__LINES__", json.dumps(_line_map(code, out), separators=(",", ":")))
        m = re.search(r"<head[^>]*>", out, re.I)
        out = out[:m.end()] + rep + out[m.end():] if m else rep + out
    return out


# ---------------------------------------------------------------------------------------------- manim

ALLOWED_IMPORTS = {"manim", "numpy", "scipy", "math"}
FORBIDDEN_NAMES = {"os", "sys", "subprocess", "shutil", "socket", "pathlib", "open", "eval", "exec", "compile",
                   "__import__", "globals", "locals", "vars", "getattr", "setattr", "delattr", "input", "breakpoint",
                   "importlib", "builtins", "__builtins__"}
DEPRECATED = {"ShowCreation": "Create", "TextMobject": "Text", "TexMobject": "MathTex"}


def validate_scene(code: str) -> list[str]:
    """Check a manim file before it runs: allowed imports only, no system access, a SimScene class."""
    try:
        tree = ast.parse(code or "")
    except SyntaxError as exc:
        return [f"Erreur de syntaxe Python, ligne {exc.lineno} : {exc.msg}"]
    errors: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    errors.append(f"Import interdit : {a.name} (permis : manim, numpy, scipy, math)")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED_IMPORTS or node.level:
                errors.append(f"Import interdit : from {node.module} (permis : manim, numpy, scipy, math)")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            errors.append(f"Interdit : {node.id} (ligne {node.lineno})")
        elif isinstance(node, ast.Name) and node.id in DEPRECATED:
            errors.append(f"API dépréciée : {node.id} (utilisez {DEPRECATED[node.id]}), ligne {node.lineno}")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            errors.append(f"Attribut interdit : {node.attr} (ligne {node.lineno})")
    if not any(isinstance(n, ast.ClassDef) and n.name == SCENE for n in tree.body):
        errors.append(f"Le fichier doit définir class {SCENE}(Scene).")
    return list(dict.fromkeys(errors))


def find_manim(cfg: dict[str, Any] | None = None) -> list[str] | None:
    """The command that runs manim: the configured path, `manim` on the PATH, or `python -m manim`."""
    from . import latex as LX
    # On a shared server (accounts) the server decides which program runs: a teacher's setting could name any
    # program on the server.
    configured = "" if LX.RESTRICTED else (cfg or {}).get("manim_path")
    custom = str(configured or os.environ.get("EXAMGEN_MANIM") or "").strip()
    if custom:
        return [custom] if Path(custom).is_file() or shutil.which(custom) else None
    exe = shutil.which("manim")
    if exe:
        return [exe]
    try:
        import importlib.util
        if importlib.util.find_spec("manim") is not None:
            return [sys.executable, "-m", "manim"]
    except (ImportError, ValueError):
        pass
    return None


RENDER_SLOTS = threading.BoundedSemaphore(2)   # at most two renders at once: the web app stays responsive


def traceback_tail(text: str, lines: int = 25) -> str:
    keep = [ln for ln in text.strip().splitlines() if ln.strip() and not ln.startswith("Manim Community")]
    return "\n".join(keep[-lines:])


NO_MANIM = ("manim n'est pas installé : le mode Vidéo n'est pas disponible ici (le mode Interactif fonctionne sans "
            "lui). Installez-le avec « pip install manim », ou indiquez son chemin dans Paramètres.")
NO_SANDBOX = ("Sur ce serveur, les vidéos manim sont rendues dans un conteneur isolé qui n'est pas activé : "
              "demandez à l'administrateur d'ajouter le service « isolation » (docker-compose.yml). "
              "Le mode Interactif fonctionne sans lui.")


class RenderUnavailable(SimError):
    """Nothing can render the video here (no manim, isolated service down): not an error in the scene, so the AI is
    not asked to fix it."""


def renderer_url() -> str:
    """The isolated service to render with, or "" to render on this machine (see sandbox.use_remote)."""
    from . import sandbox
    return sandbox.url() if sandbox.use_remote() else ""


def local_render_allowed() -> bool:
    """A manim scene is Python: the AST check is a guard, not a sandbox. On a server with accounts it must not run
    next to every teacher's data, so it goes to the isolated service (sandbox.py); the desktop app renders locally."""
    from . import sandbox
    return sandbox.local_allowed()


def manim_available(cfg: dict[str, Any] | None = None) -> bool:
    return not manim_unavailable_reason(cfg)


def manim_unavailable_reason(cfg: dict[str, Any] | None = None) -> str:
    """"" when videos can be rendered here, otherwise why not (in French, for the teacher)."""
    from . import sandbox
    if renderer_url():
        return "" if sandbox.reachable() else sandbox.unreachable_message()
    if not local_render_allowed():
        return NO_SANDBOX
    return "" if find_manim(cfg) is not None else NO_MANIM


def render(code: str, out: Path, *, quality: str = "draft", cfg: dict[str, Any] | None = None,
           timeout: int | None = None) -> Path:
    """Render scene.py to `out` (MP4). The code is checked first; it runs in an empty temporary folder, in the
    isolated service when one is set ($EXAMGEN_SANDBOX_URL)."""
    errors = validate_scene(code)
    if errors:
        raise SimError("\n".join(errors))
    if quality not in QUALITIES:
        raise SimError(f"Qualité inconnue : {quality!r}")
    timeout = timeout or (VALIDATE_TIMEOUT if quality == "draft" else HD_TIMEOUT)
    if renderer_url():
        try:
            with RENDER_SLOTS:
                data = _remote_render(code, quality, timeout)
            return _write_video(data, out)
        except RenderUnavailable:
            if not local_render_allowed():
                raise
            # Desktop app or single-user server: the service went away, render here as without it.
    if not local_render_allowed():
        raise RenderUnavailable(NO_SANDBOX)
    return render_locally(code, out, quality=quality, cfg=cfg, timeout=timeout)


def render_locally(code: str, out: Path, *, quality: str = "draft", cfg: dict[str, Any] | None = None,
                   timeout: int | None = None) -> Path:
    """Run manim on this machine (the desktop app, or the isolated render service itself)."""
    errors = validate_scene(code)
    if errors:
        raise SimError("\n".join(errors))
    if quality not in QUALITIES:
        raise SimError(f"Qualité inconnue : {quality!r}")
    timeout = timeout or (VALIDATE_TIMEOUT if quality == "draft" else HD_TIMEOUT)
    cmd = find_manim(cfg)
    if not cmd:
        raise RenderUnavailable(NO_MANIM)
    with RENDER_SLOTS:
        return _write_video(_local_render(cmd, code, quality, timeout), out)


def _write_video(data: bytes, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_name(out.stem + ".tmp.mp4")
    tmp_out.write_bytes(data)
    os.replace(tmp_out, out)
    return out


def _local_render(cmd: list[str], code: str, quality: str, timeout: int) -> bytes:
    flag = QUALITIES[quality][0]
    with tempfile.TemporaryDirectory(prefix="coursegen-manim-") as tmp:
        t = Path(tmp)
        (t / "scene.py").write_text(code, encoding="utf-8")
        env = {k: v for k, v in os.environ.items()
               if k in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "TEMP", "TMP", "TEXMFHOME", "TEXMFVAR", "PYTHONPATH")}
        env["HOME"] = tmp
        posix = os.name == "posix"
        try:
            proc = subprocess.Popen([*cmd, f"-q{flag}", "--disable_caching", "--media_dir", str(t / "media"),
                                     "-o", "sim", "scene.py", SCENE], cwd=t, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, env=env, start_new_session=posix)
        except OSError as exc:
            raise SimError(f"manim n'a pas pu démarrer : {exc}") from None
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise SimError(f"Le rendu a dépassé {timeout} secondes : raccourcissez ou simplifiez l'animation.") from None
        finally:
            _kill_group(proc, posix)   # nothing the scene started outlives its render
        found = sorted((t / "media").rglob("sim.mp4"))
        if proc.returncode != 0 or not found:
            raise SimError(traceback_tail(stderr or stdout or "manim a échoué sans message"))
        return found[0].read_bytes()


def _kill_group(proc: subprocess.Popen, posix: bool) -> None:
    if posix:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    elif proc.poll() is None:
        proc.kill()
    try:
        proc.communicate(timeout=5)
    except (subprocess.TimeoutExpired, ValueError, OSError):
        pass


def _remote_render(code: str, quality: str, timeout: int) -> bytes:
    """Ask the isolated service (sandbox_worker.py) for the MP4."""
    from . import sandbox
    try:
        return sandbox.post("/render", json.dumps({"code": code, "quality": quality, "timeout": timeout}).encode(),
                            ctype="application/json", timeout=timeout + 60)
    except sandbox.SandboxUnreachable as exc:
        raise RenderUnavailable(str(exc)) from None
    except sandbox.SandboxError as exc:
        raise SimError(str(exc)) from None


class RenderQueue:
    """Background renders (the draft and the 1080p export); RENDER_SLOTS lets two run at once."""

    def __init__(self):
        self.jobs: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()

    @staticmethod
    def key(root: Path, course: str, slug: str, quality: str) -> str:
        return f"{root}|{course}|{slug}|{quality}"

    def status(self, root: Path, course: str, slug: str, quality: str) -> dict[str, Any]:
        return dict(self.jobs.get(self.key(root, course, slug, quality)) or {"state": "idle", "error": ""})

    def busy(self, root: Path, course: str, slug: str) -> bool:
        return any(self.status(root, course, slug, q)["state"] in ("queued", "running") for q in QUALITIES)

    def submit(self, root: Path, course: str, slug: str, quality: str, code: str,
               cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        k = self.key(root, course, slug, quality)
        with self.lock:
            if (self.jobs.get(k) or {}).get("state") in ("queued", "running"):
                return dict(self.jobs[k])
            self.jobs[k] = {"state": "queued", "error": ""}
        out = SimStore(root).video(course, slug, quality)

        def run():
            self.jobs[k] = {"state": "running", "error": ""}
            try:
                render(code, out, quality=quality, cfg=cfg)
                self.jobs[k] = {"state": "done", "error": ""}
            except SimError as exc:
                self.jobs[k] = {"state": "error", "error": str(exc)}
        threading.Thread(target=run, daemon=True, name=f"manim-{slug}-{quality}").start()
        return dict(self.jobs[k])


QUEUE = RenderQueue()


# ---------------------------------------------------------------------------------------------- starter models

def template_list() -> list[dict[str, Any]]:
    return [{k: t[k] for k in ("key", "title", "topic", "description")} for t in TEMPLATES]


def template_params(key: str) -> list[dict[str, Any]]:
    return clean_params([{k: v for k, v in q.items() if k != "type"} if q["type"] == "range" else dict(q)
                         for q in BY_KEY[key]["params"]])


PAGE_CSS = """
*{box-sizing:border-box}body{margin:0;font:15px/1.45 system-ui,-apple-system,'Segoe UI',sans-serif;color:#1e293b;background:#f8fafc}
.wrap{max-width:1180px;margin:0 auto;padding:16px 20px}
header{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:10px}
h1{font-size:22px;margin:0}.sub{color:#64748b;font-size:13px}
.grid{display:grid;grid-template-columns:minmax(0,1fr) 290px;gap:16px}
@media (max-width:760px){.grid{grid-template-columns:1fr}}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:12px}
canvas{display:block;width:100%;border-radius:8px}
.bar{display:flex;gap:8px;align-items:center;margin:0 0 12px;flex-wrap:wrap}
button,select{font:inherit;border:1px solid #cbd5e1;background:#fff;border-radius:8px;padding:6px 12px;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
#time{margin-left:auto;color:#64748b;font-variant-numeric:tabular-nums}
.ctl{display:block;margin-bottom:14px}.ctl-head{display:flex;justify-content:space-between;font-size:13px;margin-bottom:4px}
.ctl output{font-variant-numeric:tabular-nums;color:var(--accent);font-weight:600}
.ctl input[type=range]{width:100%;accent-color:var(--accent)}.ctl select{width:100%}
.ctl-bool{display:flex;gap:8px;align-items:center;font-size:13px}.ctl-bool .ctl-head{margin:0}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.05em;color:#64748b;margin:4px 0 10px}
dl{margin:0;display:grid;gap:6px}dl div{display:flex;justify-content:space-between;gap:10px;font-size:13px}
dt{color:#64748b}dd{margin:0;font-weight:600;text-align:right;font-variant-numeric:tabular-nums}
"""


def template_html(key: str, title: str, *, accent: str = "#4f46e5") -> str:
    """The starter page: canvas, sliders, Play/Pause/Reset and live readouts (sim_runtime.js)."""
    m = BY_KEY[key]
    accent = accent if COLOR_RE.match(accent or "") else "#4f46e5"
    cfg = {"title": title, "params": m["params"], "values": {q["name"]: q["default"] for q in m["params"]},
           "accent": accent, "ratio": 0.62}
    data = json.dumps(cfg, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{H.escape(title)}</title>
<style>:root{{--accent:{accent}}}{PAGE_CSS}</style></head>
<body><div class="wrap">
<header><h1>{H.escape(title)}</h1><span class="sub">{H.escape(m['topic'])}</span></header>
<div class="bar"><button id="play" class="primary">❚❚ Pause</button><button id="reset">↺ Recommencer</button>
  <select id="speed" aria-label="Vitesse"><option value="0.25">× 0,25</option><option value="0.5">× 0,5</option><option value="1" selected>× 1</option><option value="2">× 2</option></select>
  <span id="time"></span></div>
<div class="grid">
  <div class="card"><canvas id="scene" aria-label="{H.escape(m['description'])}"></canvas></div>
  <div><div class="card"><h2>Paramètres</h2><div id="controls"></div></div>
  <div class="card" style="margin-top:16px"><h2>Valeurs calculées</h2><dl id="info"></dl></div></div>
</div>
</div>
<script>
// Paramètres (curseurs, valeurs de départ) et modèle physique : à modifier ici.
window.SIM = {data};
window.SIM.model = {m['js']};
</script>
<script>{RUNTIME}</script>
</body></html>
"""


def template_scene(key: str, title: str) -> str:
    m = BY_KEY[key]
    consts = "\n".join(f"{q['name']} = {q['default']!r}  # {q['label']}{(' (' + q['unit'] + ')') if q.get('unit') else ''}"
                       for q in m["params"])
    return (f'"""{title} : {m["title"]} (CourseGen). Rendu : manim -pqm scene.py {SCENE}"""\n'
            "from manim import *\nimport numpy as np\n\n"
            f"# Paramètres\n{consts}\n{MANIM_HELPERS}\n\nclass {SCENE}(Scene):{m['manim']}")


# ---------------------------------------------------------------------------------------------- the AI

JSX_CHEATSHEET = r"""Aide-mémoire JSXGraph 1.14 et KaTeX (API réelle : n'invente AUCUNE fonction ni AUCUN type d'élément).
- const board = JXG.JSXGraph.initBoard('box', {boundingbox: [xmin, ymax, xmax, ymin], axis: false,
    keepAspectRatio: true, showCopyright: false, showNavigation: false});
  initBoard RETOURNE le tableau : garde-le dans une variable. JXG.JSXGraph.getBoard n'existe pas.
  boundingbox = [gauche, haut, droite, bas] en unités de la situation (mètres), l'axe y vers le HAUT ; tous les dessins
  doivent être dans ce cadre. Le <div id="box"> doit avoir une hauteur CSS (ex. width:100%; aspect-ratio:16/10).
- Créer : board.create(type, parents, attributs). Types et parents valides :
  'point' [x, y] ; 'segment', 'line' ou 'arrow' [[x1, y1], [x2, y2]] (ou deux points) ; 'circle' [[x, y], r] ;
  'polygon' [[x1, y1], [x2, y2], [x3, y3], …] ; 'text' [x, y, 'texte'] ; 'functiongraph' [f, xmin, xmax] ;
  'curve' [t => x(t), t => y(t), tmin, tmax] ; 'angle', 'arc', 'sector', 'glider', 'slider', 'image'.
  Il n'y a PAS de type 'shape', 'rect', 'rectangle', 'box' ni 'vector' : un rectangle est un 'polygon' de 4 sommets,
  un vecteur est un 'arrow'.
- Attributs : strokeColor, strokeWidth, fillColor, fillOpacity, fixed: true, highlight: false, withLabel: false,
  name, size, visible, lastArrow: true, vertices: {visible: false} (pour un polygon), fontSize (pour un text).
- Animation : crée chaque objet UNE SEULE FOIS, au départ. Ses coordonnées sont des fonctions qui lisent l'état,
  ex. board.create('point', [() => S.x, () => S.y]) ou [[() => S.x, () => S.y], [() => S.x + k*S.F, () => S.y]] pour
  une flèche ; à chaque image (requestAnimationFrame) et à chaque mouvement de curseur, change l'état S puis appelle
  board.update(). Jamais de board.create(...) dans la boucle d'animation ni dans un gestionnaire d'événement.
  Rotation d'un groupe d'objets : const rot = board.create('transform', [() => S.angle, pivot], {type: 'rotate'});
  rot.bindTo([obj1, obj2]).
- Texte dynamique : board.create('text', [x, y, () => 'v = ' + S.v.toFixed(1).replace('.', ',') + ' m/s']).
- KaTeX : katex.render('F = \\frac{m v^2}{R}', element, {throwOnError: false}) ou katex.renderToString(tex).
  renderMathInHTML n'existe pas ; renderMathInElement n'existe que si la page charge aussi
  <script src="/vendor/katex/contrib/auto-render.min.js"></script>.
Exemple minimal qui fonctionne :
```html
<div id="box" style="width:100%;aspect-ratio:16/10"></div>
<script>
const S = {t: 0, x: 0, playing: true};
const board = JXG.JSXGraph.initBoard('box', {boundingbox: [-1, 4, 11, -1], axis: false, keepAspectRatio: true,
  showCopyright: false, showNavigation: false});
board.create('segment', [[-1, 0], [11, 0]], {strokeColor: '#64748b', fixed: true, highlight: false});
const bloc = board.create('polygon', [[() => S.x, 0], [() => S.x + 1, 0], [() => S.x + 1, 1], [() => S.x, 1]],
  {fillColor: '#4f46e5', fillOpacity: 0.8, vertices: {visible: false}, borders: {strokeColor: '#312e81'}, fixed: true});
board.create('arrow', [[() => S.x + 0.5, 0.5], [() => S.x + 2, 0.5]], {strokeColor: '#16a34a', strokeWidth: 3});
let last = null;
function frame(now) {
  const dt = last === null ? 0 : (now - last) / 1000; last = now;
  if (S.playing) { S.t += dt; S.x = (S.t % 5) * 2; board.update(); }
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
</script>
```"""


INTERACTIVE_RULES = """\
Écris UN document HTML5 complet et autonome (un seul fichier).
- Dessine avec <canvas> ou avec JSXGraph (JXG.JSXGraph.initBoard). Pour JSXGraph, charge exactement
  <link rel="stylesheet" href="/vendor/jsxgraph/jsxgraph.css"> et <script src="/vendor/jsxgraph/jsxgraphcore.js"></script>.
- Pour les formules, KaTeX : <link rel="stylesheet" href="/vendor/katex/katex.min.css"> et
  <script src="/vendor/katex/katex.min.js"></script> (katex.render(...)).
- AUCUNE autre ressource : pas de CDN, pas d'adresse http:// ou https://, pas de fetch. La page doit fonctionner hors ligne dans Moodle.
- Une barre propre en haut ou en bas avec les curseurs (input type=range, valeur et unité affichées) et les boutons Lecture, Pause et Recommencer.
- Affiche en direct les grandeurs physiques utiles (vecteurs, énergie, vitesse, temps…) en unités SI, avec la virgule décimale.
- Physique exacte ; animation avec requestAnimationFrame ; le dessin s'adapte à la largeur de la fenêtre.
- Raisonne dans un référentiel inertiel (le sol) : pas de « force centrifuge » ni d'autre force fictive, sauf si
  la consigne la demande. En mouvement circulaire, la force nette vers le centre vaut m v²/R (avec la masse m, pas le poids).
- Interface et commentaires en français, style sobre et moderne (couleur principale {accent})."""


def interactive_rules(accent: str = "") -> str:
    """The rules of a page, then the JSXGraph / KaTeX cheat sheet (small local models invent the API without it)."""
    accent = accent if COLOR_RE.match(accent or "") else "#4f46e5"
    return INTERACTIVE_RULES.format(accent=accent) + "\n\n" + JSX_CHEATSHEET

MANIM_RULES = f"""\
Écris UN fichier Python pour Manim Community v0.18 ou plus récent : from manim import *
- Une seule scène : class {SCENE}(Scene) avec construct().
- Imports permis : manim, numpy, scipy, math. Rien d'autre (pas de os, sys, subprocess, pathlib, open, eval, exec).
- APIs dépréciées interdites : ShowCreation, TextMobject, TexMobject. Utilise Create, Text, MathTex.
- Les paramètres numériques sont des constantes en haut du fichier, commentées, en unités SI.
- Physique exacte ; anime avec ValueTracker et always_redraw ; durée totale entre 8 et 18 secondes.
- Textes à l'écran en français."""

PARAMS_RULE = """\
Après le code, ajoute un bloc ```yaml qui décrit les paramètres réglables, par exemple :
```yaml
parameters:
  - name: theta
    label: "Angle θ (°)"
    min: 5
    max: 60
    step: 1
    default: 30
```"""


def question_context(q: Any) -> tuple[str, list[dict[str, Any]]]:
    """A bank question as context for the AI (its LaTeX with \\v{var}, its variable bounds), and its sliders."""
    params, lines = [], []
    for v in q.variables.values():
        if v.min is None or v.max is None:
            continue
        label = (v.label or v.symbol or v.name) + (f" ({v.unit})" if v.unit else "")
        params.append({"name": v.name, "label": label, "min": v.min, "max": v.max,
                       "step": v.step or (v.max - v.min) / 100, "default": (v.min + v.max) / 2})
        lines.append(f"  {v.name}: {v.type}, de {v.min} à {v.max}{' ' + v.unit if v.unit else ''}")
    text = f"Question de la banque « {q.title} » ({q.id}) :\n{q.body.strip()}"
    if lines:
        text += "\nVariables (\\v{nom} dans le texte) :\n" + "\n".join(lines)
    return text, clean_params(params)


def build_prompt(mode: str, prompt: str, *, course_title: str = "", question: str = "", accent: str = "") -> str:
    if mode not in MODES:
        raise SimError(f"Mode inconnu : {mode!r}")
    if not prompt.strip() and not question.strip():
        raise SimError("Décrivez la situation à simuler, ou choisissez une question de la banque.")
    rules = interactive_rules(accent) if mode == "interactive" else MANIM_RULES
    what = "une simulation interactive" if mode == "interactive" else "une animation vidéo avec manim"
    parts = [f"Tu es enseignant·e de physique au cégep (Québec). Crée {what}"
             + (f" pour le cours « {course_title} »" if course_title else "") + "."]
    if prompt.strip():
        parts.append(f"Situation à simuler :\n{prompt.strip()}")
    if question.strip():
        parts.append(question.strip())
    parts += [rules, PARAMS_RULE,
              f"Réponds avec le code dans un seul bloc ```{'html' if mode == 'interactive' else 'python'}, puis le bloc ```yaml."]
    return "\n\n".join(parts)


def repair_prompt(mode: str, code: str, error: str) -> str:
    lang = "html" if mode == "interactive" else "python"
    rules = interactive_rules() if mode == "interactive" else MANIM_RULES
    return "\n\n".join([
        "Ce code de simulation de physique produit une erreur. Corrige exactement cette erreur, sans rien changer d'autre.",
        f"Erreur :\n```\n{error.strip()[:6000]}\n```", f"Code actuel :\n```{lang}\n{code.strip()}\n```", rules,
        f"Réponds seulement avec le code corrigé complet, dans un seul bloc ```{lang}."])


REVISE_RULE = """\
Tu modifies une simulation existante : NE repars PAS de zéro.
- Applique la consigne de l'enseignant·e, et seulement elle ; garde tout le reste tel quel (mise en page, couleurs,
  textes, physique, animation).
- Garde les mêmes noms de paramètres et les mêmes curseurs, sauf si la consigne demande d'en ajouter, d'en retirer
  ou d'en changer ; un nouveau paramètre suit le même style que les autres, et la physique reste cohérente avec eux."""


def revise_prompt(mode: str, code: str, instruction: str, *, parameters: list[dict[str, Any]] | None = None,
                  history: list[str] | None = None, accent: str = "") -> str:
    """Ask the AI to change the current code as the teacher asks (« rends le camion plus gros »), not to start over."""
    if mode not in MODES:
        raise SimError(f"Mode inconnu : {mode!r}")
    if not instruction.strip():
        raise SimError("Écrivez ce que l'IA doit changer.")
    if not code.strip():
        raise SimError("Rien à modifier : la simulation n'a pas encore de code.")
    lang = "html" if mode == "interactive" else "python"
    rules = interactive_rules(accent) if mode == "interactive" else MANIM_RULES
    parts = ["Tu es enseignant·e de physique au cégep (Québec). Voici le code d'une "
             + ("simulation interactive" if mode == "interactive" else "animation vidéo manim") + " de physique.",
             f"Consigne de l'enseignant·e :\n{instruction.strip()[:4000]}"]
    earlier = [h.strip() for h in history or [] if h.strip()]
    if earlier:
        parts.append("Changements déjà faits (à conserver) :\n" + "\n".join(f"- {h[:300]}" for h in earlier[-5:]))
    parts.append(REVISE_RULE)
    if parameters:
        parts.append("Paramètres actuels :\n```yaml\n" + yaml.dump({"parameters": parameters}, Dumper=_Dumper,
                     allow_unicode=True, sort_keys=False).strip() + "\n```")
    parts += [f"Code actuel :\n```{lang}\n{code.strip()}\n```", rules, PARAMS_RULE,
              f"Réponds avec le code modifié COMPLET dans un seul bloc ```{lang}, puis le bloc ```yaml des paramètres."]
    return "\n\n".join(parts)


FENCE = re.compile(r"```([a-zA-Z0-9_-]*)[^\n]*\n(.*?)```", re.S)


def parse_reply(mode: str, reply: str) -> tuple[str, list[dict[str, Any]] | None]:
    """The code, and the parameters when the AI gave them, from its answer."""
    blocks = FENCE.findall(reply or "")
    params, code_blocks = None, []
    for lang, body in blocks:
        if lang.lower() in ("yaml", "yml"):
            try:
                data = yaml.safe_load(body) or {}
                raw = data.get("parameters") if isinstance(data, dict) else data
                params = clean_params(raw if isinstance(raw, list) else [])
            except (yaml.YAMLError, SimError):
                params = None
        else:
            code_blocks.append(body)
    code = (max(code_blocks, key=len) if code_blocks else ("" if blocks else reply or "")).strip()
    if not code:
        raise SimError("La réponse ne contient pas de code.")
    if mode == "manim" and "from manim import" not in code and "import manim" not in code:
        code = "from manim import *\n\n" + code
    return code + "\n", params


def check(mode: str, code: str, *, cfg: dict[str, Any] | None = None, preview: Path | None = None) -> tuple[str, list[str]]:
    """Validate the code: the page (offline, complete) or the scene (AST, then a 480p draft render to `preview`)."""
    if mode == "interactive":
        return validate_html(code)
    errors = validate_scene(code)
    if errors or preview is None or not manim_available(cfg):
        return code, errors
    try:
        render(code, preview, quality="draft", cfg=cfg)
    except RenderUnavailable:
        raise
    except SimError as exc:
        return code, [str(exc)]
    return code, []


@dataclass
class Generated:
    code: str
    parameters: list[dict[str, Any]] | None
    errors: list[str]
    attempts: int
    fixed: list[str] = field(default_factory=list)   # the errors the AI fixed along the way


def generate(ask: Callable[[str], str] | None, mode: str, prompt: str, *, cfg: dict[str, Any] | None = None,
             preview: Path | None = None, first_reply: str | None = None, retries: int = MAX_RETRIES) -> Generated:
    """Ask the AI, check its code, and send each error back for a fix (two retries at most). `first_reply` is an
    answer the teacher pasted from another AI; without `ask`, its errors are reported instead of fixed."""
    reply = first_reply if first_reply is not None else ask(prompt)   # type: ignore[misc]
    code, params = parse_reply(mode, reply)
    attempts, fixed = 1, []
    while True:
        try:
            code, errors = check(mode, code, cfg=cfg, preview=preview)
        except RenderUnavailable as exc:   # the scene may be fine: nothing here can render it, the AI cannot help
            return Generated(code, params, [str(exc)], attempts, fixed)
        if not errors or ask is None or attempts > retries:
            return Generated(code, params, errors, attempts, fixed)
        fixed.append(errors[0][:300])
        new_code, more = parse_reply(mode, ask(repair_prompt(mode, code, "\n".join(errors))))
        code, params, attempts = new_code, more or params, attempts + 1
