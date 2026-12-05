"""Simulations: interactive HTML pages and manim videos, built from a physics model or written by an AI.

Files in the library:
    simulations/<course>/<name>.yaml   title, model (a key of sim_templates or « custom »), parameter values,
                                       locked parameters, instructions for students, and for a custom simulation
                                       its HTML page and/or its manim scene.

A simulation gives two things:
  * a self-contained HTML page (canvas, sliders, play/pause; no internet needed) to put on Moodle, open in class
    or send to students;
  * a manim video (MP4), rendered here when manim is installed, otherwise the Python script to render elsewhere.
"""
from __future__ import annotations

import html as H
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .model import NAME_RE
from .sim_templates import BY_KEY, MANIM_HELPERS, TEMPLATES

CUSTOM = "custom"
SCENE = "Simulation"
RUNTIME = (Path(__file__).parent / "templates" / "sim_runtime.js").read_text(encoding="utf-8")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
QUALITIES = {"l": "480p", "m": "720p", "h": "1080p"}
MAX_CODE = 400_000


class SimError(ValueError):
    pass


def check_name(v: Any, what: str) -> str:
    v = str(v or "").strip()
    if not v or not NAME_RE.match(v):
        raise SimError(f"{what} invalide : {v!r} (lettres, chiffres, - et _ seulement, sans accents ni espaces)")
    return v


def template_list() -> list[dict[str, Any]]:
    return [{k: t[k] for k in ("key", "title", "topic", "description", "params")} for t in TEMPLATES]


def clean_values(template: str, values: dict[str, Any] | None) -> dict[str, Any]:
    """The model's parameters, each one checked and kept in its range (defaults for the missing ones)."""
    t = BY_KEY.get(template)
    if not t:
        return {}
    values = values or {}
    out: dict[str, Any] = {}
    for q in t["params"]:
        v = values.get(q["name"], q["default"])
        if q["type"] == "range":
            try:
                v = float(str(v).replace(",", "."))
            except ValueError as exc:
                raise SimError(f"Valeur invalide pour « {q['label']} » : {v!r}") from exc
            if v != v:   # NaN
                v = q["default"]
            v = min(max(v, q["min"]), q["max"])
            out[q["name"]] = int(v) if float(v).is_integer() else round(v, 6)
        elif q["type"] == "choice":
            ok = [o["value"] for o in q["options"]]
            out[q["name"]] = v if v in ok else q["default"]
        else:
            out[q["name"]] = bool(v)
    return out


@dataclass
class Simulation:
    course: str
    name: str
    title: str
    template: str = "mhs_ressort"
    values: dict[str, Any] = field(default_factory=dict)
    locked: list[str] = field(default_factory=list)     # parameters students cannot change
    show_info: bool = True                              # show the computed values (T, f, v…) beside the scene
    instructions: str = ""                              # text above the page: what students should do
    html: str = ""                                      # custom: the whole page
    manim: str = ""                                     # custom: the whole Python file (class Simulation(Scene))
    tags: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.course}/{self.name}"

    @property
    def model(self) -> dict[str, Any] | None:
        return BY_KEY.get(self.template)

    @classmethod
    def from_dict(cls, course: str, name: str, meta: dict[str, Any]) -> "Simulation":
        meta = dict(meta or {})
        template = str(meta.pop("template", "") or "mhs_ressort")
        if template != CUSTOM and template not in BY_KEY:
            raise SimError(f"Modèle de simulation inconnu : {template!r}")
        html, code = str(meta.pop("html", "") or ""), str(meta.pop("manim", "") or "")
        if len(html) > MAX_CODE or len(code) > MAX_CODE:
            raise SimError("Code trop long (400 000 caractères au plus)")
        if template == CUSTOM and not html.strip() and not code.strip():
            raise SimError("Une simulation sur mesure doit avoir une page HTML ou une scène manim")
        model = BY_KEY.get(template)
        names = {q["name"] for q in model["params"]} if model else set()
        sim = cls(course=check_name(course, "Cours"), name=check_name(name, "Nom"),
                  title=str(meta.pop("title", "") or "").strip(), template=template,
                  values=clean_values(template, meta.pop("values", None) or {}),
                  locked=[str(x) for x in meta.pop("locked", None) or [] if str(x) in names],
                  show_info=meta.pop("show_info", True) is not False,
                  instructions=str(meta.pop("instructions", "") or "").strip(),
                  html=html if template == CUSTOM else "", manim=code if template == CUSTOM else "",
                  tags=[str(t) for t in meta.pop("tags", None) or []])
        sim.extra = meta
        if not sim.title:
            raise SimError("Donnez un titre à la simulation")
        return sim

    def meta_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title, "template": self.template}
        if self.values:
            out["values"] = self.values
        if self.locked:
            out["locked"] = self.locked
        if not self.show_info:
            out["show_info"] = False
        if self.instructions:
            out["instructions"] = self.instructions
        if self.tags:
            out["tags"] = self.tags
        if self.template == CUSTOM:
            if self.html.strip():
                out["html"] = self.html
            if self.manim.strip():
                out["manim"] = self.manim
        out.update(self.extra)
        return out

    def summary(self) -> dict[str, Any]:
        m = self.model
        return {"id": self.id, "course": self.course, "name": self.name, "title": self.title, "template": self.template,
                "template_title": m["title"] if m else "Sur mesure", "topic": m["topic"] if m else "",
                "has_html": bool(m) or bool(self.html.strip()), "has_manim": bool(m) or bool(self.manim.strip()),
                "tags": self.tags}

    def full(self) -> dict[str, Any]:
        return {**self.summary(), "meta": self.meta_dict()}


class _Dumper(yaml.SafeDumper):
    pass


def _str(dumper, data: str):
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|" if "\n" in data else None)


_Dumper.add_representer(str, _str)


class SimStore:
    def __init__(self, root: Path):
        self.root = Path(root) / "simulations"

    def path(self, course: str, name: str) -> Path:
        return self.root / check_name(course, "Cours") / f"{check_name(name, 'Nom')}.yaml"

    def get(self, course: str, name: str) -> Simulation:
        p = self.path(course, name)
        if not p.exists():
            raise FileNotFoundError(f"{course}/{name}")
        return Simulation.from_dict(course, name, yaml.safe_load(p.read_text(encoding="utf-8")) or {})

    def get_id(self, sim_id: str) -> Simulation:
        course, _, name = sim_id.partition("/")
        return self.get(course, name)

    def all(self, course: str | None = None) -> tuple[list[Simulation], dict[str, str]]:
        out, errors = [], {}
        if not self.root.is_dir():
            return out, errors
        for d in sorted(self.root.iterdir()):
            if not d.is_dir() or (course and d.name != course):
                continue
            for p in sorted(d.glob("*.yaml")):
                try:
                    out.append(self.get(d.name, p.stem))
                except (SimError, ValueError, yaml.YAMLError) as exc:
                    errors[f"{d.name}/{p.stem}"] = str(exc)
        return out, errors

    def save(self, sim: Simulation) -> Path:
        p = self.path(sim.course, sim.name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.dump(sim.meta_dict(), Dumper=_Dumper, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return p

    def delete(self, course: str, name: str) -> bool:
        p = self.path(course, name)
        if not p.exists():
            return False
        p.unlink()
        return True


# ---------------------------------------------------------------------------------------------- HTML page

PAGE_CSS = """
*{box-sizing:border-box}body{margin:0;font:15px/1.45 system-ui,-apple-system,'Segoe UI',sans-serif;color:#1e293b;background:#f8fafc}
.wrap{max-width:1180px;margin:0 auto;padding:20px}
header{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:12px}
h1{font-size:22px;margin:0}.sub{color:#64748b;font-size:13px}
.consignes{background:#fff;border:1px solid #e2e8f0;border-left:4px solid var(--accent);border-radius:10px;padding:12px 16px;margin-bottom:14px;white-space:pre-wrap}
.grid{display:grid;grid-template-columns:minmax(0,1fr) 290px;gap:16px}
@media (max-width:820px){.grid{grid-template-columns:1fr}}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:12px}
canvas{display:block;width:100%;border-radius:8px}
.bar{display:flex;gap:8px;align-items:center;margin-top:10px;flex-wrap:wrap}
button,select{font:inherit;border:1px solid #cbd5e1;background:#fff;border-radius:8px;padding:6px 12px;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
#time{margin-left:auto;color:#64748b;font-variant-numeric:tabular-nums}
.ctl{display:block;margin-bottom:14px}.ctl-head{display:flex;justify-content:space-between;font-size:13px;margin-bottom:4px}
.ctl output{font-variant-numeric:tabular-nums;color:var(--accent);font-weight:600}
.ctl input[type=range]{width:100%;accent-color:var(--accent)}.ctl select{width:100%}
.ctl-bool{display:flex;gap:8px;align-items:center;font-size:13px}.ctl-bool .ctl-head{margin:0}
.ctl-locked{opacity:.6}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.05em;color:#64748b;margin:4px 0 10px}
dl{margin:0;display:grid;gap:6px}dl div{display:flex;justify-content:space-between;gap:10px;font-size:13px}
dt{color:#64748b}dd{margin:0;font-weight:600;text-align:right;font-variant-numeric:tabular-nums}
footer{margin-top:14px;color:#94a3b8;font-size:12px}
"""


def render_html(sim: Simulation, *, accent: str = "", school: str = "", course_title: str = "") -> str:
    """The page students open. A custom simulation is its own page; a model gets the CourseGen page."""
    if sim.template == CUSTOM:
        if not sim.html.strip():
            raise SimError("Cette simulation n'a pas de page HTML (seulement une scène manim)")
        return sim.html
    m = sim.model
    assert m is not None
    accent = accent if COLOR_RE.match(accent or "") else "#4f46e5"
    cfg = {"title": sim.title, "params": m["params"], "values": clean_values(sim.template, sim.values),
           "locked": sim.locked, "accent": accent, "ratio": 0.62}
    data = json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/")
    model_js = m["js"].replace("</", "<\\/")
    sub = " · ".join(x for x in (course_title, m["topic"]) if x)
    info = ('<div class="card" style="margin-top:16px"><h2>Valeurs calculées</h2><dl id="info"></dl></div>'
            if sim.show_info else '<dl id="info" hidden></dl>')
    consignes = f'<div class="consignes">{H.escape(sim.instructions)}</div>' if sim.instructions else ""
    footer = " · ".join(x for x in (school, "Simulation produite avec CourseGen") if x)
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{H.escape(sim.title)}</title><style>:root{{--accent:{accent}}}{PAGE_CSS}</style></head>
<body><div class="wrap">
<header><h1>{H.escape(sim.title)}</h1><span class="sub">{H.escape(sub)}</span></header>
{consignes}
<div class="grid">
  <div class="card"><canvas id="scene" aria-label="{H.escape(m['description'])}"></canvas>
    <div class="bar"><button id="play" class="primary">❚❚ Pause</button><button id="reset">↺ Recommencer</button>
      <select id="speed" aria-label="Vitesse"><option value="0.25">× 0,25</option><option value="0.5">× 0,5</option><option value="1" selected>× 1</option><option value="2">× 2</option></select>
      <span id="time"></span></div></div>
  <div><div class="card"><h2>Paramètres</h2><div id="controls"></div></div>{info}</div>
</div>
<footer>{H.escape(footer)}</footer>
</div>
<script>window.SIM = {data}; window.SIM.model = {model_js};</script>
<script>{RUNTIME}</script>
</body></html>
"""


# ---------------------------------------------------------------------------------------------- manim

def manim_script(sim: Simulation) -> str:
    """The Python file for manim: `manim -pql simulation.py Simulation`."""
    if sim.template == CUSTOM:
        if not sim.manim.strip():
            raise SimError("Cette simulation n'a pas de scène manim (seulement une page HTML)")
        return sim.manim
    m = sim.model
    assert m is not None
    values = clean_values(sim.template, sim.values)
    consts = "\n".join(f"{k} = {v!r}" for k, v in values.items())
    return (f'"""{sim.title} : {m["title"]}.\n\nProduit par CourseGen. Pour la vidéo :\n'
            f'    manim -pqm {sim.name}.py {SCENE}\n"""\n'
            "from manim import *\nimport numpy as np\n\n"
            f"# Paramètres\n{consts}\n{MANIM_HELPERS}\n\nclass {SCENE}(Scene):{m['manim']}")


def find_manim(cfg: dict[str, Any] | None = None) -> list[str] | None:
    """The command that runs manim: the configured path, `manim` on the PATH, or `python -m manim`."""
    custom = str((cfg or {}).get("manim_path") or "").strip()
    if custom:
        return [custom] if Path(custom).exists() or shutil.which(custom) else None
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


def render_video(sim: Simulation, workdir: Path, *, cfg: dict[str, Any] | None = None, quality: str = "l",
                 timeout: int = 600) -> Path:
    cmd = find_manim(cfg)
    if not cmd:
        raise SimError("manim n'est pas installé sur cet ordinateur : téléchargez le script .py, ou installez manim "
                       "(pip install manim) et indiquez son chemin dans Paramètres.")
    if quality not in QUALITIES:
        quality = "l"
    workdir.mkdir(parents=True, exist_ok=True)
    script = workdir / "simulation.py"
    script.write_text(manim_script(sim), encoding="utf-8")
    try:
        r = subprocess.run([*cmd, f"-q{quality}", "--disable_caching", "--media_dir", str(workdir / "media"),
                            "-o", "simulation", str(script), SCENE],
                           cwd=workdir, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise SimError(f"manim a pris plus de {timeout // 60} minutes : essayez une qualité plus basse") from exc
    found = sorted((workdir / "media").rglob("simulation.mp4"))
    if r.returncode != 0 or not found:
        tail = "\n".join((r.stderr or r.stdout or "").strip().splitlines()[-15:])
        raise SimError(f"manim n'a pas pu produire la vidéo.\n{tail}")
    return found[0]


# ---------------------------------------------------------------------------------------------- AI

HTML_RULES = """\
Écris UNE page HTML complète et autonome (un seul fichier : HTML, CSS et JavaScript dans la page).
Règles :
- Aucune ressource externe (pas de CDN, pas de police web, pas d'image distante) : la page doit fonctionner hors ligne et sur Moodle.
- Interface en français : titre, curseurs (input type=range) avec leur valeur et leur unité, boutons Lecture/Pause et Recommencer.
- Dessin dans un <canvas> qui s'adapte à la largeur de l'écran (et à devicePixelRatio), animation avec requestAnimationFrame.
- Physique exacte en unités SI ; affiche à côté les valeurs calculées utiles (période, fréquence, vitesse…), avec la virgule décimale.
- Style sobre et moderne (fond clair, coins arrondis, couleur principale {accent}).
- Code commenté en français, lisible par un enseignant."""

MANIM_RULES = """\
Écris UN fichier Python pour manim Community Edition (from manim import *).
Règles :
- Une seule scène : class Simulation(Scene) avec construct().
- Utilise Text(...) pour tout le texte, jamais Tex ni MathTex (LaTeX n'est pas toujours disponible).
- Les paramètres numériques sont des constantes en haut du fichier, commentées, en unités SI.
- Physique exacte ; anime avec ValueTracker et always_redraw ; la vidéo dure 20 secondes au plus.
- Textes à l'écran en français ; code commenté en français."""


def ai_prompt(kind: str, request: str, *, course_title: str = "", accent: str = "#4f46e5",
              current: str = "") -> str:
    if kind not in ("html", "manim"):
        raise SimError(f"Type inconnu : {kind!r}")
    request = request.strip()
    if not request:
        raise SimError("Décrivez la simulation voulue")
    rules = HTML_RULES.format(accent=accent if COLOR_RE.match(accent or "") else "#4f46e5") if kind == "html" else MANIM_RULES
    what = "une simulation interactive de physique" if kind == "html" else "une animation de physique avec manim"
    parts = [f"Tu es enseignant·e de physique au cégep (Québec). Crée {what}"
             + (f" pour le cours « {course_title} »" if course_title else "") + ".",
             f"Ce que la simulation doit montrer :\n{request}", rules]
    if current.strip():
        parts.append("Voici la version actuelle, à modifier selon la demande (garde ce qui fonctionne) :\n"
                     f"```{'html' if kind == 'html' else 'python'}\n{current.strip()}\n```")
    parts.append(f"Réponds seulement avec le code, dans un seul bloc ```{'html' if kind == 'html' else 'python'}.")
    return "\n\n".join(parts)


FENCE = re.compile(r"```[a-zA-Z0-9_-]*\s*\n(.*?)```", re.S)


def extract_code(reply: str, kind: str) -> str:
    """The code from an AI's answer: the largest fenced block, or the whole answer when there is none."""
    blocks = FENCE.findall(reply or "")
    code = max(blocks, key=len) if blocks else (reply or "")
    code = code.strip()
    if not code:
        raise SimError("La réponse ne contient pas de code")
    if kind == "html":
        low = code.lower()
        if "<html" not in low and "<canvas" not in low and "<script" not in low:
            raise SimError("La réponse ne ressemble pas à une page HTML")
        if "<html" not in low:
            code = f'<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8"></head><body>\n{code}\n</body></html>'
    else:
        if f"class {SCENE}" not in code:
            raise SimError(f"La réponse doit définir class {SCENE}(Scene)")
        if "from manim import" not in code and "import manim" not in code:
            code = "from manim import *\n\n" + code
    return code + "\n"
