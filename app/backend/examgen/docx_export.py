"""A LaTeX document of the app (exam, solutions, answer key, homework, lab, échéancier, plan de cours) as a Word file.

Every PDF comes from a .tex kept next to it, so one converter serves all of them:
    docx_tex.Expander        user macros, \\fpeval and conditions -> plain LaTeX
    Converter / Flow         text, lists, tables, boxes, headers -> WordprocessingML
    docx_math.MathWriter     formulas -> Word equations (editable)
    figures                  images as they are; TikZ drawings compiled with the document's own preamble, then PNG

No Word, LibreOffice or pandoc is needed: the file is written directly (a .docx is a ZIP of XML).
"""
from __future__ import annotations

import datetime as dt
import io
import math
import re
import struct
import tempfile
import zipfile
import zlib
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from . import docx_math as DM
from . import docx_si as SI
from . import latex as LX
from .docx_math import read_env, read_group, read_optional, split_top
from .docx_tex import DocxError, Expander, strip_comments

__all__ = ["DocxError", "MIME", "convert", "convert_file"]

MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TWIPS = 567.0          # per cm
EMU = 360000           # per cm
PT = 0.0351459804      # cm per TeX point

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')

# sizes of \small, \large… relative to the base size (article/exam at 10, 11 and 12 pt are close to these)
SIZES = {"tiny": 0.55, "scriptsize": 0.73, "footnotesize": 0.82, "small": 0.91, "normalsize": 1.0, "large": 1.1,
         "Large": 1.31, "LARGE": 1.57, "huge": 1.89, "Huge": 2.27}
COLORS = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "00FF00", "blue": "0000FF", "cyan": "00FFFF",
          "magenta": "FF00FF", "yellow": "FFFF00", "gray": "808080", "grey": "808080", "darkgray": "404040",
          "lightgray": "BFBFBF", "brown": "BF8040", "lime": "BFFF00", "olive": "808000", "orange": "FF8000",
          "pink": "FFBFBF", "purple": "BF0040", "teal": "008080", "violet": "800080"}
MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*", "displaymath", "multline", "multline*",
             "eqnarray", "eqnarray*", "alignat", "alignat*", "flalign", "flalign*", "math"}
NUMBERED = {"equation", "align", "gather", "multline", "eqnarray", "alignat", "flalign"}
TABLES = {"tabular", "tabular*", "longtable", "tabularx", "array", "tabulary", "supertabular"}
SKIP_ONE = {"label", "pagestyle", "thispagestyle", "bibliographystyle", "pagenumbering", "vskip", "hskip", "addvspace",
            "input", "include", "usepackage", "phantomsection", "captionsetup", "sisetup", "usetikzlibrary",
            "enlargethispage", "linespread", "hyphenation", "setcounter*"}
SKIP_TWO = {"setlength", "addtolength", "setcounter", "addtocounter", "settowidth", "fontsize", "setlist"}
SKIP_NONE = {"noindent", "indent", "centerline", "addpoints", "relax", "protect", "null", "leavevmode", "selectfont",
             "allowbreak", "nobreak", "sloppy", "unskip", "nopagebreak", "samepage", "ignorespaces", "strut", "makeatletter",
             "makeatother", "frenchspacing", "displaystyle", "textstyle", "arraybackslash", "boldmath", "unboldmath",
             "maketitle", "tableofcontents", "ignorespacesafterend", "begingroup", "endgroup", "bgroup", "egroup",
             "nointerlineskip", "raggedbottom", "flushbottom", "lefteqn", "smash", "choices", "break", "penalty", "z",
             "expandafter", "csname", "endcsname", "global", "long", "documentclass", "footnotemark", "nolinebreak"}


# ------------------------------------------------------------------ small helpers
def png_bytes(width: int, height: int, stride: int, data: bytes, channels: int, dpi: float) -> bytes:
    """Raw rows -> PNG, without Pillow (the desktop builds leave it out)."""
    row = width * channels
    raw = b"".join(b"\0" + data[y * stride:y * stride + row] for y in range(height))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    ppm = round(dpi / 0.0254)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, {1: 0, 3: 2, 4: 6}[channels], 0, 0, 0))
            + chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def pdf_pages_png(data: bytes, dpi: float = 220) -> list[tuple[bytes, float, float]]:
    """Each page of a PDF: (PNG, width cm, height cm)."""
    import pypdfium2 as pdfium
    out = []
    doc = pdfium.PdfDocument(data)
    try:
        for k in range(len(doc)):
            page = doc[k]
            w, h = page.get_size()
            scale = min(dpi / 72, 6000 / max(w, h, 1))
            bmp = page.render(scale=scale, rev_byteorder=True)
            channels = len(bmp.mode) if bmp.mode in {"RGB", "RGBA", "L", "RGBX"} else 3
            buf = bytes(bmp.buffer)
            if bmp.mode == "RGBX":          # drop the filler byte
                buf = bytes(b for i, b in enumerate(buf) if i % 4 != 3)
                png = png_bytes(bmp.width, bmp.height, bmp.stride // 4 * 3, buf, 3, scale * 72)
            else:
                png = png_bytes(bmp.width, bmp.height, bmp.stride, buf, channels, scale * 72)
            out.append((png, w * 2.54 / 72, h * 2.54 / 72))
    finally:
        doc.close()
    return out


def image_size(data: bytes) -> tuple[str, float, float] | None:
    """(extension, width cm, height cm) of a PNG or JPEG, at its own resolution (72 dpi without one, as pdfTeX)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        w, h = struct.unpack(">II", data[16:24])
        dx = dy = 72.0
        k = data.find(b"pHYs", 0, 4096)
        if k > 0:
            x, y, u = struct.unpack(">IIB", data[k + 4:k + 13])
            if u == 1 and x > 100 and y > 100:
                dx, dy = x * 0.0254, y * 0.0254
        return "png", w / dx * 2.54, h / dy * 2.54
    if data[:2] == b"\xff\xd8":
        i, dx, dy = 2, 72.0, 72.0
        while i + 9 < len(data) and data[i] == 0xFF:
            mark, size = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
            if mark == 0xE0 and data[i + 4:i + 8] == b"JFIF":
                u, x, y = struct.unpack(">BHH", data[i + 11:i + 16])
                if x > 1 and y > 1 and u in (1, 2):
                    dx, dy = (x, y) if u == 1 else (x * 2.54, y * 2.54)
            if 0xC0 <= mark <= 0xCF and mark not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return "jpeg", w / dx * 2.54, h / dy * 2.54
            i += 2 + size
    return None


def _clean(s: str) -> str:
    """Characters XML 1.0 refuses would make Word say the file is damaged."""
    return re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", s)


# ------------------------------------------------------------------ state
@dataclass(frozen=True)
class Ctx:
    """Font and alignment in force, scoped by { } as in TeX."""
    b: bool = False
    i: bool = False
    u: bool = False
    caps: bool = False
    small_caps: bool = False
    sans: bool = False
    mono: bool = False
    size: float = 1.0
    color: str = ""
    shade: str = ""
    border: str = ""
    vert: str = ""
    align: str = ""


@dataclass
class Block:
    xml: str
    height: float = 0.0          # estimated, cm
    kind: str = "p"              # p, table, fill (stretchable answer space), break

    def keep_next(self) -> None:
        if self.xml.startswith("<w:p><w:pPr>") and "<w:keepNext/>" not in self.xml:
            self.xml = re.sub(r"^<w:p><w:pPr>(<w:pStyle [^>]*/>)?", r"\g<0><w:keepNext/>", self.xml, count=1)


@dataclass
class Media:
    name: str
    data: bytes
    rid: str


@dataclass
class Converter:
    figure_dirs: list[Path] = field(default_factory=list)
    engine: str = "pdflatex"
    engine_path: str = ""
    warnings: list[str] = field(default_factory=list)

    # page and base font
    paper: tuple[float, float] = (21.59, 27.94)
    margins: dict[str, float] = field(default_factory=lambda: {"top": 2.5, "bottom": 2.5, "left": 3.0, "right": 3.0})
    base: float = 10.0
    linespread: float = 1.0
    sans: bool = False
    stretch: float = 1.0                 # \arraystretch
    heading_color: str = ""
    bullet: str = "•"
    colors: dict[str, str] = field(default_factory=lambda: dict(COLORS))

    def __post_init__(self) -> None:
        self.media: dict[bytes, Media] = {}
        self.links: dict[str, str] = {}
        self.nums: list[str] = []        # one abstractNum per list
        self.pictures: dict[str, tuple[bytes, float, float] | None] = {}
        self.equations = 0
        self._draw = 0
        self.math = DM.MathWriter(self.warnings, font=self.font, color=self.color)

    @property
    def font(self) -> str:
        return "Arial" if self.sans else "Cambria"

    @property
    def text_width(self) -> float:
        return self.paper[0] - self.margins["left"] - self.margins["right"]

    @property
    def text_height(self) -> float:
        return self.paper[1] - self.margins["top"] - self.margins["bottom"]

    def warn(self, text: str) -> None:
        if text not in self.warnings:
            self.warnings.append(text)

    # ------------------------------------------------------------ lengths and colors
    def length(self, s: str, width: float) -> float:
        """A TeX length in cm. `width`: the current \\linewidth."""
        s = re.sub(r"\\(dimexpr|relax|glueexpr)(?![A-Za-z])", " ", s)
        s = re.sub(r"\b(plus|minus)\b.*", "", s).replace(",", ".")
        total = 0.0
        for sign, term in re.findall(r"([-+]?)\s*([^-+]+)", s):
            m = re.match(r"\s*(\d*\.?\d*)\s*\*?\s*(\\[A-Za-z]+|[a-z]{2})?", term)
            if not m or not m.group(0).strip():
                continue
            k = float(m.group(1)) if m.group(1) not in {"", "."} else 1.0
            unit = m.group(2) or "pt"
            em = self.base * PT
            v = {"\\linewidth": width, "\\textwidth": self.text_width, "\\columnwidth": width, "\\hsize": width,
                 "\\textheight": self.text_height, "\\paperwidth": self.paper[0], "\\paperheight": self.paper[1],
                 "\\tabcolsep": 6 * PT, "\\fboxsep": 3 * PT, "\\fboxrule": 0.4 * PT, "\\baselineskip": 1.2 * em,
                 "\\parskip": 0.2, "\\parindent": 0.0, "pt": PT, "cm": 1.0, "mm": 0.1, "in": 2.54, "bp": 2.54 / 72,
                 "pc": 12 * PT, "em": em, "ex": 0.45 * em, "sp": 0.0}.get(unit, 0.0)
            total += (-1 if sign == "-" else 1) * k * v
        return total

    def color(self, name: str, model: str = "") -> str:
        """xcolor name or mix (red!70!black) as RRGGBB; '' when unknown."""
        name = name.strip()
        try:
            if model == "HTML":
                return name.upper() if re.fullmatch(r"[0-9A-Fa-f]{6}", name) else ""
            if model in {"rgb", "RGB", "gray", "cmyk"}:
                v = [float(x) for x in name.split(",")]
                if model == "gray":
                    v = v * 3
                if model == "cmyk":
                    v = [(1 - x) * (1 - v[3]) for x in v[:3]]
                return "".join(f"{max(0, min(255, round(x if model == 'RGB' else x * 255))):02X}" for x in v[:3])
            parts = name.split("!")
            cur = self.colors.get(parts[0].strip(), "")
            if not cur:
                return ""
            k = 1
            while k < len(parts):
                pct = float(parts[k]) / 100
                other = self.colors.get(parts[k + 1].strip(), "FFFFFF") if k + 1 < len(parts) else "FFFFFF"
                cur = "".join(f"{round(int(cur[j:j + 2], 16) * pct + int(other[j:j + 2], 16) * (1 - pct)):02X}" for j in (0, 2, 4))
                k += 2
            return cur
        except (ValueError, IndexError):
            return ""

    # ------------------------------------------------------------ preamble
    def read_preamble(self, tex: str, ex: Expander) -> None:
        m = re.search(r"\\documentclass\s*(\[[^\]]*\])?", tex)
        opts = m.group(1) or "" if m else ""
        if m := re.search(r"(\d+)pt", opts):
            self.base = float(m.group(1))
        self.paper = (21.0, 29.7) if "a4paper" in tex else (21.59, 27.94)
        geo = re.findall(r"\\usepackage\s*\[([^\]]*)\]\s*\{geometry\}", tex) + re.findall(r"\\geometry\{([^{}]*)\}", tex)
        landscape = "landscape" in opts
        for g in geo:
            items = [x.partition("=") for x in g.split(",")]
            for key, _, val in items:
                key, val = key.strip(), val.strip()
                if key == "landscape":
                    landscape = True
                elif key in {"margin", "hmargin", "vmargin"}:
                    for side in {"margin": ("top", "bottom", "left", "right"), "hmargin": ("left", "right"),
                                 "vmargin": ("top", "bottom")}[key]:
                        self.margins[side] = self.length(val, 0)
                elif {"lmargin": "left", "rmargin": "right", "tmargin": "top", "bmargin": "bottom", "inner": "left",
                      "outer": "right"}.get(key, key) in self.margins and val:
                    side = {"lmargin": "left", "rmargin": "right", "tmargin": "top", "bmargin": "bottom",
                            "inner": "left", "outer": "right"}.get(key, key)
                    self.margins[side] = self.length(val, 0)
        if landscape:
            self.paper = (self.paper[1], self.paper[0])
        for m in re.finditer(r"\\(?:definecolor|providecolor)\s*\{([^{}]*)\}\s*\{([^{}]*)\}\s*\{([^{}]*)\}", tex):
            if c := self.color(m.group(3), m.group(2)):
                self.colors[m.group(1).strip()] = c
        for m in re.finditer(r"\\colorlet\s*\{([^{}]*)\}\s*\{([^{}]*)\}", tex):
            if c := self.color(m.group(2)):
                self.colors[m.group(1).strip()] = c
        if m := re.search(r"\\changefontsizes(?:\[[^\]]*\])?\{([\d.]+)(?:pt)?\}", tex):
            self.base = float(m.group(1))
        if m := re.search(r"\\linespread\{([\d.]+)\}", tex):
            self.linespread = float(m.group(1))
        if m := re.search(r"\\renewcommand\{?\\arraystretch\}?\{([\d.]+)\}", tex):
            self.stretch = float(m.group(1))
        if "french" in tex and "StandardItemLabels" not in tex:      # babel-french lists use dashes
            self.bullet = "—"
        self.sans = bool(re.search(r"\\renewcommand\{?\\familydefault\}?\{\\sfdefault\}", tex))
        if m := re.search(r"\\renewcommand\{?\\section\}?\{.*?\\color\{([^{}]*)\}", tex):
            self.heading_color = self.color(m.group(1))
        self.math.font = self.font
        # macros of the preamble (the page style's internals are read apart)
        for m in re.finditer(r"\\(newcommand|renewcommand|providecommand|DeclareMathOperator|def)\*?(?=[\s{\\])", tex):
            if "@" in tex[m.end():m.end() + 14] or tex[max(0, m.start() - 1):m.start()] == "{":
                continue
            if m.group(1) == "def":
                ex._def(tex, m.end(), None)
            else:
                ex._newcommand(m.group(1), tex, m.end())
        ex.preamble = set(ex.macros)

    def page_style(self, tex: str) -> tuple[str, str]:
        """(header, footer) as LaTeX. '' = nothing; the page number alone is the classes' default."""
        head = foot = None

        def exam(name: str) -> str | None:
            found = None
            for m in re.finditer(r"\\" + name + r"(?=\s*[\[{])", tex):
                if tex[max(0, m.start() - 9):m.start()].endswith("\\ifdefined"):
                    continue
                _, i = read_optional(tex, m.end())
                three = []
                for _k in range(3):
                    g, i = read_group(tex, i)
                    three.append(g)
                found = three
            if found is None:
                return None
            return rf"{found[0]}\hfill {found[1]}\hfill {found[2]}" if any(x.strip() for x in found) else ""

        def inner(name: str) -> str | None:
            m = None
            for m in re.finditer(r"\\def\\@" + name + r"(?=\{)", tex):
                pass
            return read_group(tex, m.end())[0] if m else None
        head = exam("header") if (h := inner("oddhead")) is None else h
        foot = exam("footer") if (f := inner("oddfoot")) is None else f
        if re.search(r"\\pagestyle\{empty\}", tex):
            return "", ""
        if foot is None:
            foot = r"\hfil Page \thepage\hfil" if re.search(r"\\documentclass[^{]*\{exam\}", tex) else r"\hfil\thepage\hfil"
        return head or "", foot

    # ------------------------------------------------------------ files in the package
    def image(self, data: bytes, ext: str) -> str:
        key = zlib.crc32(data).to_bytes(4, "big") + len(data).to_bytes(8, "big")
        if key not in self.media:
            n = len(self.media) + 1
            self.media[key] = Media(f"image{n}.{ext}", data, f"rIdImg{n}")
        return self.media[key].rid

    def link(self, url: str) -> str:
        return self.links.setdefault(url, f"rIdLnk{len(self.links) + 1}")

    def drawing(self, data: bytes, ext: str, w: float, h: float, alt: str = "Figure") -> str:
        rid = self.image(data, ext)
        self._draw += 1
        cx, cy = max(1, round(w * EMU)), max(1, round(h * EMU))
        return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
                f'<wp:docPr id="{self._draw}" name="Figure {self._draw}" descr={quoteattr(alt)}/>'
                '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
                '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
                f'<pic:nvPicPr><pic:cNvPr id="{self._draw}" name="Figure {self._draw}"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
                '</wp:inline></w:drawing></w:r>')

    def find_figure(self, name: str) -> tuple[bytes, str, float, float] | None:
        """An \\includegraphics file, looked up by its name only, in the folders given by the caller."""
        base = Path(name.strip().strip('"').replace("\\", "/")).name
        for d in self.figure_dirs:
            for ext in ("", ".pdf", ".png", ".jpg", ".jpeg"):
                p = Path(d) / (base + ext)
                if not base or not p.is_file():
                    continue
                data = p.read_bytes()
                if p.suffix.lower() == ".pdf":
                    try:
                        png, w, h = pdf_pages_png(data)[0]
                    except Exception:  # noqa: BLE001 - a damaged figure is reported, the document still comes out
                        continue
                    return png, "png", w, h
                if size := image_size(data):
                    return data, *size
        return None

    # ------------------------------------------------------------ TikZ
    def compile_pictures(self, preamble: str, body: str) -> None:
        """Every tikzpicture of the document as an image: all in one LaTeX run, one page each."""
        sources = list(dict.fromkeys(tikz_sources(body)))
        if not sources:
            return
        with tempfile.TemporaryDirectory(prefix="examgen-docx-") as tmp:
            done = self._compile(preamble, sources, Path(tmp), "figs")
            if done is None:          # one of them fails: find out which
                done = [(self._compile(preamble, [s], Path(tmp), f"fig{k}") or [None])[0] for k, s in enumerate(sources)]
        for s, png in zip(sources, done):
            self.pictures[s] = png
            if png is None:
                self.warn("Une figure TikZ n'a pas pu être convertie en image")

    def _compile(self, preamble: str, sources: list[str], wd: Path, job: str) -> list | None:
        pages = "\n".join(
            "\\begingroup\\setbox0=\\hbox{" + figure_source(s) + "}%\n"
            "\\ifdefined\\pdfpagewidth\\else\\let\\pdfpagewidth\\pagewidth\\let\\pdfpageheight\\pageheight\\fi\n"
            "\\global\\pdfpagewidth=\\dimexpr\\wd0+4pt\\relax\\global\\pdfpageheight=\\dimexpr\\ht0+\\dp0+4pt\\relax\n"
            "\\global\\hoffset=\\dimexpr 2pt-1in\\relax\\global\\voffset=\\dimexpr 2pt-1in\\relax\n"
            "\\shipout\\vbox{\\box0}\\endgroup" for s in sources)
        tex = preamble + "\n\\begin{document}\n" + pages + "\n\\end{document}\n"
        try:
            pdf = LX.compile_tex(tex, wd, job, engine=self.engine, engine_path=self.engine_path, runs=1).pdf
            out = pdf_pages_png(pdf.read_bytes())
        except Exception:  # noqa: BLE001 - no LaTeX, TeX error, timeout: reported as a missing figure
            return None
        return out if len(out) == len(sources) else None

    # ------------------------------------------------------------ whole document
    def convert(self, tex: str, *, title: str = "") -> bytes:
        tex = strip_comments(_clean(tex))
        m = re.search(r"\\begin\s*\{document\}", tex)
        if not m:
            raise DocxError("Ce document LaTeX n'a pas de \\begin{document}")
        preamble, body = tex[:m.start()], tex[m.end():]
        body = body[:body.rfind("\\end{document}")] if "\\end{document}" in body else body
        ex = Expander(self.warnings, protected=PROTECTED)
        self.read_preamble(preamble, ex)
        head, foot = self.page_style(preamble)
        body, head, foot = ex.expand(body), ex.expand(head), ex.expand(foot)
        self.compile_pictures(preamble, body)
        flow = Flow(self, self.text_width)
        blocks = flow.finish(flow.parse(body, Ctx()))
        parts = {}
        for name, src in (("header", head), ("footer", foot)):
            f = Flow(self, self.text_width, tight=True)
            parts[name] = "".join(b.xml for b in f.finish(f.parse(src, Ctx())))
        return package(self, stretch(blocks, self.text_height), parts["header"], parts["footer"], title)


_TIKZ_RE = re.compile(r"\\begin\{tikzpicture\}")


def tikz_sources(body: str) -> Iterable[str]:
    i = 0
    while m := _TIKZ_RE.search(body, i):
        src, i = read_env(body, m.end(), "tikzpicture")
        yield src


def figure_source(src: str) -> str:
    """A tikzpicture body, the document's macros it uses defined before it (see Expander._figure_macros)."""
    defs = "".join(re.findall(r"%%DEF(.*?)%%END", src, re.S))
    return defs + "\\begin{tikzpicture}" + re.sub(r"%%DEF.*?%%END", "", src, flags=re.S) + "\\end{tikzpicture}"


def stretch(blocks: list[Block], page: float) -> list[Block]:
    """Turn each \\vfill into answer space: what the page has left, shared between them. Heights are estimates, so
    only part of the free space is used: a page that overflows would be worse than a shorter blank."""
    out: list[Block] = []
    seg: list[Block] = []

    def close() -> None:
        while seg and seg[-1].kind == "fill":
            seg.pop()                                   # before a page break: the rest of the page is blank anyway
        fills = sum(b.kind == "fill" for b in seg)
        if fills:
            used = sum(b.height for b in seg)
            each = 1.0 if used > page else max(1.0, min(14.0, 0.8 * (page - used) / (fills + 1)))
            for b in seg:
                if b.kind == "fill":
                    b.xml = blank(each)
        out.extend(seg)
        seg.clear()
    for b in blocks:
        if b.kind == "break":
            close()
        seg.append(b)
    close()
    return out


def blank(cm: float) -> str:
    """An empty paragraph of a fixed height: the teacher can delete it or drag it."""
    tw = max(20, min(31000, round(cm * TWIPS)))
    return f'<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="{tw}" w:lineRule="exact"/></w:pPr></w:p>'


# ------------------------------------------------------------------ text
class Flow:
    """Paragraphs, lists and tables of one column of text (the page, a cell, a box)."""

    def __init__(self, conv: Converter, width: float, *, tight: bool = False, align: str = ""):
        self.c = conv
        self.width = width
        self.tight = tight               # table cells and headers: no space between paragraphs
        self.base_align = align
        self.blocks: list[Block] = []
        self.runs: list[str] = []
        self.chars = 0.0                 # width of the text of this paragraph, in average characters
        self.tall = 0.0                  # tallest image of this paragraph
        self.breaks = 0
        self.tabs: list[str] = []        # \hfill and \hrulefill of this paragraph
        self.space = True                # at the start or after a space: another one is dropped
        self.indent = 0.0
        self.item: tuple[str, str] | None = None     # list label waiting for its paragraph: ("num", id) or ("run", xml)
        self.before = 0.0                # \vspace waiting for the next paragraph, cm
        self.page_break = False
        self.center_once = False
        self.depth_enum = 0
        self.in_list = 0

    # ------------------------------------------------------------ runs
    def rpr(self, x: Ctx) -> str:
        c = self.c
        font = "Courier New" if x.mono else "Arial" if x.sans and not c.sans else ""
        size = round(c.base * x.size * 2)
        out = ((f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>' if font else "")
               + ("<w:b/>" if x.b else "") + ("<w:i/>" if x.i else "") + ("<w:caps/>" if x.caps else "")
               + ("<w:smallCaps/>" if x.small_caps else "") + (f'<w:color w:val="{x.color}"/>' if x.color else "")
               + (f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>' if x.size != 1.0 else "")
               + ('<w:u w:val="single"/>' if x.u else "")
               + (f'<w:bdr w:val="single" w:sz="4" w:space="0" w:color="{x.border}"/>' if x.border else "")
               + (f'<w:shd w:val="clear" w:color="auto" w:fill="{x.shade}"/>' if x.shade else "")
               + (f'<w:vertAlign w:val="{x.vert}"/>' if x.vert else ""))
        return f"<w:rPr>{out}</w:rPr>" if out else ""

    def add(self, text: str, x: Ctx) -> None:
        if not text:
            return
        self.runs.append(f'<w:r>{self.rpr(x)}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>')
        self.chars += len(text) * x.size * (0.6 if x.vert else 1)
        self.space = text[-1] == " "

    def words(self, raw: str, x: Ctx) -> None:
        text = DM.typography(re.sub(r"[ \t\n]+", " ", raw))
        if self.space:
            text = text.lstrip(" ")
        self.add(text, x)

    def math_style(self, x: Ctx) -> DM.Style:
        return DM.Style(bold=False, size=round(self.c.base * x.size * 2) if x.size != 1.0 else 0, color=x.color)

    def inline_math(self, tex: str, x: Ctx) -> None:
        self.runs.append(self.c.math.omath(tex, self.math_style(x)))
        self.chars += 0.8 * len(re.sub(r"\\[A-Za-z]+|[{}^_\s]", "x", tex)) * x.size
        if re.search(r"\\d?frac", tex):
            self.tall = max(self.tall, 0.8)
        self.space = False

    def tab(self, kind: str, x: Ctx) -> None:
        while self.runs and self.space and self.runs[-1].endswith("> </w:t></w:r>"):
            self.runs.pop()
        self.tabs.append(kind)
        self.runs.append(f"<w:r>{self.rpr(x)}<w:tab/></w:r>")
        self.space = True

    # ------------------------------------------------------------ paragraphs
    @property
    def line(self) -> float:
        return self.c.base * PT * 1.22 * self.c.linespread

    def end(self, x: Ctx, *, style: str = "", num: str = "", after: float | None = None, force: bool = False) -> None:
        """Close the paragraph (nothing happens when it is empty)."""
        while self.runs and self.runs[-1].endswith('<w:t xml:space="preserve"> </w:t></w:r>'):
            self.runs.pop()
        if not self.runs and not force:
            self.space = True
            return
        align = x.align or self.base_align
        if self.center_once and not style:
            align = "center"
        room = max(1.0, self.width - self.indent)
        ppr = f'<w:pStyle w:val="{style}"/>' if style else ""
        if self.page_break:
            ppr += "<w:pageBreakBefore/>"
        left, hanging, lead = self.indent, 0.0, ""
        if num:
            ppr += f'<w:numPr><w:ilvl w:val="{num}"/><w:numId w:val="1"/></w:numPr>'
        elif self.item:
            hanging = 0.75
            kind, val = self.item
            if kind == "num":
                ppr += f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{val}"/></w:numPr>'
            else:
                lead = val + "<w:r><w:tab/></w:r>"
            self.item = None
        if self.tabs:
            stops = ""
            n = len(self.tabs)
            for k, t in enumerate(self.tabs, start=1):
                pos = round((left + room * k / n) * TWIPS)
                jc = "right" if k == n else "center" if n == 2 else "left"
                stops += (f'<w:tab w:val="{jc}"' + (' w:leader="underscore"' if t == "rule" else "") + f' w:pos="{pos}"/>')
            ppr += f"<w:tabs>{stops}</w:tabs>"
            align = "left"
        before = 0 if style else round(max(0.0, self.before) * TWIPS)       # titles have their own spacing
        aft = 0 if self.tight else 40 if self.in_list else None
        if after is not None:
            aft = round(max(0.0, after) * TWIPS)
        if before or aft is not None:
            ppr += "<w:spacing" + (f' w:before="{before}"' if before else "") + (f' w:after="{aft}"' if aft is not None else "") + "/>"
        if left or hanging:
            ppr += f'<w:ind w:left="{round(left * TWIPS)}"' + (f' w:hanging="{round(hanging * TWIPS)}"' if hanging else "") + "/>"
        if not align and not style and not self.breaks and not self.tight:
            align = "both"
        if align:
            ppr += f'<w:jc w:val="{align}"/>'
        self.blocks.append(Block(f"<w:p><w:pPr>{ppr}</w:pPr>{lead}{''.join(self.runs)}</w:p>", self._height(room, before, aft),
                                 "break" if self.page_break else "p"))
        self._reset()

    def _height(self, room: float, before: float, aft: float | None) -> float:
        per_line = room / (self.c.base * PT * 0.47)
        lines = max(1, math.ceil(self.chars / per_line)) + self.breaks
        return lines * self.line + self.tall + before / TWIPS + (0.2 if aft is None else aft / TWIPS)

    def _reset(self) -> None:
        self.runs, self.tabs = [], []
        self.chars = self.tall = self.before = 0.0
        self.breaks = 0
        self.space, self.page_break, self.center_once = True, False, False

    def block(self, xml: str, height: float, kind: str = "table") -> None:
        """A table or a box: what waits for the next paragraph (page break, list label, space) goes before it."""
        if self.item or self.page_break or self.before > 0.15:
            if self.item:
                self.end(Ctx(), force=True)
            else:
                small = '<w:rPr><w:sz w:val="4"/></w:rPr>'
                self.blocks.append(Block(f'<w:p><w:pPr>{"<w:pageBreakBefore/>" if self.page_break else ""}<w:spacing '
                                         f'w:before="{round(max(0.0, self.before) * TWIPS)}" w:after="0"/>{small}</w:pPr></w:p>',
                                         max(0.0, self.before), "break" if self.page_break else "p"))
                self._reset()
        self.blocks.append(Block(xml, height, kind))

    def finish(self, x: Ctx = Ctx()) -> list[Block]:
        """The blocks; `x` is what parse() returned (a \\centering still holds for the last paragraph)."""
        self.end(replace(x, b=False, i=False))
        if self.item:
            self.end(Ctx(), force=True)
        if not self.blocks or (self.tight and self.blocks[-1].kind == "table"):     # a cell must end with a paragraph
            self.blocks.append(Block('<w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p>', self.line))
        return self.blocks

    def inner(self, tex: str, x: Ctx, width: float, *, align: str = "", tight: bool = True) -> list[Block]:
        f = Flow(self.c, width, tight=tight, align=align)
        return f.finish(f.parse(tex, replace(x, align="")))

    # ------------------------------------------------------------ reading
    def parse(self, s: str, x: Ctx) -> Ctx:
        """Convert a piece of LaTeX; the font changes it makes are returned (they end with its group)."""
        i, n = 0, len(s)
        pat = re.compile(r"[\\{}$~&]|\n[ \t]*\n\s*")
        while i < n:
            m = pat.search(s, i)
            j = m.start() if m else n
            if j > i:
                self.words(s[i:j], x)
            if not m:
                break
            c, i = m.group(0), m.end()
            if c[0] == "\n":
                self.end(x)
            elif c == "~":
                self.add("\u00a0", x)
            elif c == "{":
                g, i = read_group(s, j)
                self.parse(g, x)
            elif c == "$":
                if s.startswith("$", i):
                    k = s.find("$$", i + 1)
                    k = n if k < 0 else k
                    self.display(s[i + 1:k], x)
                    i = k + 2
                else:
                    k = self._dollar(s, i)
                    self.inline_math(s[i:k], x)
                    i = k + 1
            elif c == "\\":
                x, i = self.macro(s, j, x)
        return x

    @staticmethod
    def _dollar(s: str, i: int) -> int:
        """The $ that closes a formula (not one inside \\text{… $x$ …})."""
        depth, k = 0, i
        while k < len(s):
            if s[k] == "\\":
                k += 2
                continue
            depth += {"{": 1, "}": -1}.get(s[k], 0)
            if s[k] == "$" and depth <= 0:
                return k
            k += 1
        return len(s)

    def macro(self, s: str, i: int, x: Ctx) -> tuple[Ctx, int]:  # noqa: C901 - one case per command
        m = re.compile(r"\\([A-Za-z@]+|.)", re.S).match(s, i)
        if not m:
            return x, i + 1
        name, i = m.group(1), m.end()
        word = name[0].isalpha()
        if word:
            while i < len(s) and s[i] in " \t":
                i += 1
            if i < len(s) and s[i] == "\n" and not re.match(r"\n[ \t]*\n", s[i:]):
                i += 1
            if s.startswith("{}", i) and name in _EMPTY_ARG:
                i += 2
        if not word:
            return self._symbol(name, s, i, x)
        if name in DM._PLAIN:
            self.add(DM._PLAIN[name], x)
            return x, i
        # ---- fonts
        if name in _FONTS:
            g, i = read_group(s, i)
            self.parse(g, replace(x, **_FONTS[name]))
            return x, i
        if name in _SWITCHES:
            return replace(x, **_SWITCHES[name]), i
        if name in SIZES:
            return replace(x, size=SIZES[name]), i
        if name in {"MakeUppercase", "uppercase"}:
            g, i = read_group(s, i)
            self.parse(g, replace(x, caps=True))
            return x, i
        if name in {"mbox", "text", "hbox", "makebox", "raisebox", "centerline", "texorpdfstring", "vbox", "vtop", "adjustbox",
                    "resizebox", "scalebox", "rotatebox"}:
            if name in {"raisebox", "adjustbox", "scalebox", "rotatebox"}:
                _, i = read_group(s, i)
            if name == "resizebox":
                _, i = read_group(s, i)
                _, i = read_group(s, i)
            for _k in range(2):
                _, i = read_optional(s, i)
            g, i = read_group(s, i)
            self.parse(g, x)
            if name == "texorpdfstring":
                _, i = read_group(s, i)
            return x, i
        if name in {"color", "textcolor"}:
            model, i = read_optional(s, i)
            col, i = read_group(s, i)
            new = replace(x, color=self.c.color(col, model) or x.color)
            if name == "color":
                return new, i
            g, i = read_group(s, i)
            self.parse(g, new)
            return x, i
        # ---- paragraphs and space
        if name == "par":
            self.end(x)
            return x, i
        if name in {"newline", "linebreak"}:
            _, i = read_optional(s, i)
            self._break()
            return x, i
        if name in {"newpage", "clearpage", "pagebreak", "cleardoublepage"}:
            _, i = read_optional(s, i)
            self.end(x)
            if self.blocks:
                self.page_break = True
            return x, i
        if name == "vfill":
            self.end(x)
            if not self.page_break:
                self.blocks.append(Block(blank(1.0), 0.0, "fill"))
            return x, i
        if name in {"vspace", "vskip", "addvspace"}:
            if s.startswith("*", i):
                i += 1
            if name == "vskip":
                m = re.compile(r"\s*-?[\d.]+\s*[a-z]{2}").match(s, i)
                g, i = (m.group(0), m.end()) if m else ("0pt", i)
            else:
                g, i = read_group(s, i)
            if "\\fill" in g or "\\stretch" in g:
                self.end(x)
                self.blocks.append(Block(blank(1.0), 0.0, "fill"))
                return x, i
            self._vspace(self.c.length(g, self.width), x)
            return x, i
        if name in {"smallskip", "medskip", "bigskip"}:
            self._vspace({"smallskip": 0.1, "medskip": 0.2, "bigskip": 0.42}[name], x)
            return x, i
        if name in {"hspace", "hskip", "kern"}:
            if s.startswith("*", i):
                i += 1
            if name == "hspace":
                g, i = read_group(s, i)
            else:
                m = re.compile(r"\s*-?[\d.]+\s*[a-z]{2}").match(s, i)
                g, i = (m.group(0), m.end()) if m else ("0pt", i)
            if "\\fill" in g:
                self.tab("fill", x)
            else:
                self._blank(self.c.length(g, self.width), x)
            return x, i
        if name in {"hfill", "hfil", "dotfill", "hrulefill", "hss"}:
            if name in {"hfil", "hss"}:
                self.center_once = self.center_once or not self.runs
            elif s[i:].strip()[:1] or name == "hrulefill":
                self.tab("rule" if name == "hrulefill" else "fill", x)
            return x, i
        if name in {"rule", "hrule"}:
            return x, self._rule(name, s, i, x)
        # ---- numbers and units
        if name in {"qty", "SI", "num", "unit", "si", "ang", "qtyrange", "SIrange", "numrange"}:
            return x, self._quantity(name, s, i, x)
        # ---- blocks
        if name == "begin":
            env, i = read_group(s, i)
            return x, self.environment(env.strip(), s, i, x)
        if name == "end":
            _, i = read_group(s, i)
            return x, i
        if name in {"section", "subsection", "subsubsection", "paragraph", "chapter", "part", "subparagraph"}:
            return x, self._heading(name, s, i, x)
        if name in {"fbox", "framebox", "colorbox", "fcolorbox", "parbox", "tcbox"}:
            return x, self._box(name, s, i, x)
        if name == "includegraphics":
            opts, i = read_optional(s, i)
            g, i = read_group(s, i)
            self._figure(g, opts, x)
            return x, i
        if name in {"thepage", "numpages", "pageref"}:
            if name == "pageref":
                _, i = read_group(s, i)
            self.runs.append(f'<w:fldSimple w:instr="{"PAGE" if name == "thepage" else "NUMPAGES"}"><w:r>{self.rpr(x)}'
                             "<w:t>1</w:t></w:r></w:fldSimple>")
            self.space = False
            return x, i
        if name in {"href", "url", "nolinkurl"}:
            url, i = read_group(s, i)
            url = re.sub(r"\\([%#&_~{}$])", r"\1", url).strip()
            text = url
            if name == "href":
                text, i = read_group(s, i)
            if not re.match(r"(https?://|mailto:)", url):
                self.parse(text, x)
                return x, i
            keep, self.runs = self.runs, []
            y = replace(x, color=x.color or "0563C1", u=True)
            if name == "href":
                self.parse(text, y)
            else:
                self.add(text, y)
            inside, self.runs = "".join(self.runs), keep
            self.runs.append(f'<w:hyperlink r:id="{self.c.link(url)}">{inside}</w:hyperlink>')
            return x, i
        if name == "ref" or name == "eqref":
            _, i = read_group(s, i)
            return x, i
        if name == "footnote":
            g, i = read_group(s, i)
            self.add(" (", x)
            self.parse(g, x)
            self.add(")", x)
            return x, i
        if name == "caption":
            _, i = read_optional(s, i)
            g, i = read_group(s, i)
            self.end(x)
            self.parse(g, replace(x, i=True, align="center"))
            self.end(replace(x, align="center"))
            return x, i
        if name == "item":            # outside a list
            _, i = read_optional(s, i)
            self.end(x)
            return x, i
        if name in SKIP_NONE:
            return x, i
        if name in SKIP_ONE or name in SKIP_TWO:
            for _k in range(2 if name in SKIP_TWO else 1):
                if s.startswith("*", i):
                    i += 1
                _, i = read_optional(s, i)
                if i < len(s) and s[i] in "{\\":
                    _, i = read_group(s, i)
            return x, i
        # ---- unknown: keep the text of its arguments
        if name in DM.GREEK or name in DM.CAPITALS or name in DM.RELATION or name in DM.BINARY or name in DM.ORDINARY:
            self.inline_math("\\" + name, x)
            return x, i
        self.c.warn(f"Commande LaTeX non convertie : \\{name}")
        _, i = read_optional(s, i)
        while i < len(s) and s[i] == "{":
            g, i = read_group(s, i)
            self.parse(g, x)
        return x, i

    def _symbol(self, name: str, s: str, i: int, x: Ctx) -> tuple[Ctx, int]:
        if name == "\\":
            if s.startswith("*", i):
                i += 1
            opt, i = read_optional(s, i)
            extra = self.c.length(opt, self.width) if opt else 0.0
            if extra > 0.05 or self.tabs:
                self.end(x, after=max(0.0, extra))
            else:
                self._break()
        elif name in "([":
            close = s.find("\\)" if name == "(" else "\\]", i)
            close = len(s) if close < 0 else close
            if name == "(":
                self.inline_math(s[i:close], x)
            else:
                self.display(s[i:close], x)
            i = close + 2
        elif name in "%#$_&{}":
            self.add(name, x)
        elif name in ",;: \n":
            self.add({",": "\u202f"}.get(name, "\u00a0" if name in ";:" else " "), x)
        elif name in DM._ACCENT:
            m = re.compile(r"\s*(\{[^{}]*\}|\\i\b|.)", re.S).match(s, i)
            if m:
                self.add(DM.plain("\\" + name + m.group(1)), x)
                i = m.end()
        return x, i

    def _break(self) -> None:
        if not self.runs:
            return
        while self.runs and self.runs[-1].endswith('<w:t xml:space="preserve"> </w:t></w:r>'):
            self.runs.pop()
        self.runs.append("<w:r><w:br/></w:r>")
        self.breaks += 1
        self.space = True

    def _vspace(self, cm: float, x: Ctx) -> None:
        if self.runs and self.tight:
            return
        self.end(x)
        self.before += cm

    def _blank(self, cm: float, x: Ctx) -> None:
        """Horizontal space. Underlined (a line to write on), it is made of underscores that show in any editor."""
        if cm <= 0:
            return
        em = self.c.base * x.size * PT
        if x.u:
            self.add("_" * max(1, round(cm / (0.5 * em))), replace(x, u=False))
        else:
            self.add("\u2003" * round(cm / em) or "\u00a0", x)

    def _rule(self, name: str, s: str, i: int, x: Ctx) -> int:
        if name == "hrule":
            m = re.compile(r"(\s*(height|width|depth)\s*[\d.]+\s*[a-z]{2})*").match(s, i)
            i = m.end() if m else i
            w, h = self.width, 0.02
        else:
            _, i = read_optional(s, i)
            a, i = read_group(s, i)
            b, i = read_group(s, i)
            w, h = self.c.length(a, self.width), self.c.length(b, self.width)
        if w <= 0.02 or h <= 0:
            return i                                   # a strut
        if w < 0.9 * (self.width - self.indent):
            if h < 0.1:
                self._blank(w, replace(x, u=True))
            return i
        self.end(x)
        color = x.color or "auto"
        # lines to write on are followed by \\[…]; a separator is not
        m = re.compile(r"\s*\\\\\*?(\s*\[([^\]]*)\])?").match(s, i)
        writing = bool(m) or (self.blocks and 'w:leader="underscore"' in self.blocks[-1].xml)
        if writing:
            self.keep_together()
            self.before = max(self.before, 0.45)
            self.tab("rule", x)
            self.end(x, after=0)
            return m.end() if m else i
        ind = f'<w:ind w:left="{round(self.indent * TWIPS)}"/>' if self.indent else ""
        pb = "<w:pageBreakBefore/>" if self.page_break else ""
        before = round(max(0.0, self.before) * TWIPS)
        self.blocks.append(Block(
            f'<w:p><w:pPr>{pb}<w:pBdr><w:bottom w:val="single" w:sz="{max(4, min(24, round(h / PT * 8)))}" w:space="0" w:color="{color}"/>'
            f'</w:pBdr><w:spacing w:before="{before}" w:after="80" w:line="60" w:lineRule="exact"/>{ind}</w:pPr></w:p>',
            0.25 + before / TWIPS, "break" if self.page_break else "p"))
        self._reset()
        return i

    def _quantity(self, name: str, s: str, i: int, x: Ctx) -> int:
        opts, i = read_optional(s, i)
        a, i = read_group(s, i)
        if name in {"unit", "si"}:
            self._qty("", a, opts, x)
        elif name == "num":
            self._qty(a, "", opts, x)
        elif name == "ang":
            self._qty(a, r"\degree", opts, x)
        else:
            b, i = read_group(s, i)
            if name in {"qty", "SI"}:
                self._qty(a, b, opts, x)
            else:
                u = ""
                if name != "numrange":
                    u, i = read_group(s, i)
                self._qty(a, u, opts, x)
                self.add(" à ", x)
                self._qty(b, u, opts, x)
        return i

    def _qty(self, value: str, unit: str, opts: str, x: Ctx) -> None:
        if value.strip():
            mant, exp = SI.number(value, opts)
            if exp is None:
                self.add(mant, x)
            else:
                self.add((mant + "\u00a0×\u00a0" if mant else "") + "10", x)
                self.add(exp, replace(x, vert="superscript"))
        parts = SI.unit(unit)
        if parts and value.strip() and parts[0][0] not in SI.TIGHT:
            self.add("\u00a0", x)
        for sym, power in parts:
            self.add(sym, x)
            if power:
                self.add(power, replace(x, vert="superscript"))

    # ------------------------------------------------------------ headings, boxes, figures
    def _heading(self, name: str, s: str, i: int, x: Ctx) -> int:
        star = s.startswith("*", i)
        i += star
        _, i = read_optional(s, i)
        g, i = read_group(s, i)
        self.end(x)
        level = {"chapter": 1, "part": 1, "section": 1, "subsection": 2}.get(name, 3)
        if star and not g.strip():
            return i
        self.parse(g, replace(Ctx(), size=1.0))
        # the style gives the font: only what the title itself changes stays on its runs
        self.end(Ctx(align=x.align if x.align != "both" else ""), style=f"Heading{level}",
                 num="" if star or level > 2 else str(level - 1), force=True)
        self.blocks[-1].height += 0.5
        return i

    def _box(self, name: str, s: str, i: int, x: Ctx) -> int:
        border, fill = "", ""
        width = None
        if name in {"colorbox", "fcolorbox"}:
            model, i = read_optional(s, i)
            if name == "fcolorbox":
                b, i = read_group(s, i)
                border = self.c.color(b, model) or "000000"
            f, i = read_group(s, i)
            fill = self.c.color(f, model)
        elif name in {"fbox", "framebox", "tcbox"}:
            border = "000000"
            for _k in range(2):
                _, i = read_optional(s, i)
        elif name == "parbox":
            for _k in range(3):
                _, i = read_optional(s, i)
            w, i = read_group(s, i)
            width = self.c.length(w, self.width)
        g, i = read_group(s, i)
        block = re.match(r"\s*(\\begin\{(minipage|tabular)|\\parbox)", g) or (width and width > 0.6 * self.width)
        if name == "parbox" and not (width and width < 0.9 * self.width and self.runs):
            self.parse(g, x)
            return i
        if not block:
            if not re.sub(r"\\rule\s*\{[^{}]*\}\s*\{[^{}]*\}|\\strut|[\s~]", "", g):       # a colored square (legend)
                self.add("\u2003", replace(x, shade=fill, border=border))
                return i
            self.parse(g, replace(x, shade=fill or x.shade, border=border or x.border))
            return i
        if m := re.match(r"\s*\\begin\{minipage\}", g):
            k = m.end()
            for _k in range(3):
                _, k = read_optional(g, k)
            _, k = read_group(g, k)
            g, _ = read_env(g, k, "minipage")
        elif m := re.match(r"\s*\\parbox", g):
            k = m.end()
            for _k in range(3):
                _, k = read_optional(g, k)
            _, k = read_group(g, k)
            g, _ = read_group(g, k)
        self.boxed(g, x, border, fill)
        return i

    def boxed(self, tex: str, x: Ctx, border: str, fill: str) -> None:
        """A framed or shaded block: a table of one cell."""
        self.end(x)
        room = self.width - self.indent
        cell = self.inner(tex, x, room - 0.5, tight=False)
        edge = f'w:val="single" w:sz="6" w:space="0" w:color="{border}"' if border else 'w:val="nil"'
        borders = "".join(f"<w:{side} {edge}/>" for side in ("top", "left", "bottom", "right"))
        shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
        w = round(room * TWIPS)
        xml = (f'<w:tbl><w:tblPr><w:tblW w:w="{w}" w:type="dxa"/>{self._tbl_ind()}<w:tblBorders>{borders}</w:tblBorders>'
               '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="110" w:type="dxa"/><w:left w:w="140" w:type="dxa"/>'
               f'<w:bottom w:w="110" w:type="dxa"/><w:right w:w="140" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
               f'<w:gridCol w:w="{w}"/></w:tblGrid><w:tr><w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shade}</w:tcPr>'
               f'{"".join(b.xml for b in cell)}</w:tc></w:tr></w:tbl>')
        self.block(xml, sum(b.height for b in cell) + 0.4)
        self._after_table()

    def _tbl_ind(self) -> str:
        return f'<w:tblInd w:w="{round(self.indent * TWIPS)}" w:type="dxa"/>' if self.indent else ""

    def _after_table(self) -> None:
        """Word joins two tables that touch: a thin paragraph keeps them apart."""
        self.blocks.append(Block('<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="120" w:lineRule="exact"/></w:pPr></w:p>', 0.2))

    def _figure(self, path: str, opts: str, x: Ctx) -> None:
        fig = self.c.find_figure(path)
        if not fig:
            self.c.warn(f"Figure introuvable : {Path(path).name}")
            self.add("[Figure]", x)
            return
        data, ext, w, h = fig
        o = dict(kv.split("=", 1) for kv in split_top(opts, (",",)) if "=" in kv)
        o = {k.strip(): v.strip() for k, v in o.items()}
        ratio = h / w if w else 1.0
        if "width" in o:
            w = self.c.length(o["width"], self.width)
            h = w * ratio
            if "height" in o:
                hh = self.c.length(o["height"], self.width)
                if "keepaspectratio" in opts:
                    w, h = min(w, hh / ratio), min(h, hh)
                else:
                    h = hh
        elif "height" in o:
            h = self.c.length(o["height"], self.width)
            w = h / ratio
        elif "scale" in o:
            try:
                w, h = w * float(o["scale"]), h * float(o["scale"])
            except ValueError:
                pass
        self.picture(data, ext, w, h)

    def picture(self, data: bytes, ext: str, w: float, h: float) -> None:
        room = max(1.0, self.width - self.indent)
        k = min(1.0, room / w if w else 1.0, 0.9 * self.c.text_height / h if h else 1.0)
        w, h = w * k, h * k
        self.runs.append(self.c.drawing(data, ext, w, h))
        self.chars += w / (self.c.base * PT * 0.47)
        self.tall = max(self.tall, h)
        self.space = False

    # ------------------------------------------------------------ environments
    def environment(self, env: str, s: str, i: int, x: Ctx) -> int:
        if env in {"enumerate", "itemize", "description", "compactitem", "compactenum", "parts", "questions"}:
            opts, i = read_optional(s, i)
            body, i = read_env(s, i, env)
            self.list(env, opts, body, x)
            return i
        if env == "tikzpicture":
            body, i = read_env(s, i, env)
            pic = self.c.pictures.get(body)
            if pic:
                self.picture(pic[0], "png", pic[1], pic[2])
            else:
                self.add("[Figure]", x)
            return i
        if env in MATH_ENVS:
            if env.startswith("alignat"):
                _, i = read_group(s, i)
            body, i = read_env(s, i, env)
            if env == "math":
                self.inline_math(body, x)
            else:
                self.equation(env, body, x)
            return i
        if env in TABLES:
            total = None
            if env in {"tabular*", "tabularx", "tabulary"}:
                w, i = read_group(s, i)
                total = self.c.length(w, self.width)
            _, i = read_optional(s, i)
            spec, i = read_group(s, i)
            body, i = read_env(s, i, env)
            self.table(spec, body, x, total=total, full=env == "longtable")
            return i
        if env == "minipage":
            return self.minipages(s, i, x)
        if env in {"center", "figure", "figure*", "table", "table*", "flushleft", "flushright", "wrapfigure", "raggedright"}:
            if env == "wrapfigure":
                _, i = read_optional(s, i)
                _, i = read_group(s, i)
                _, i = read_group(s, i)
            elif env[:4] in {"figu", "tabl"}:
                _, i = read_optional(s, i)
            body, i = read_env(s, i, env)
            y = replace(x, align={"flushleft": "left", "raggedright": "left", "flushright": "right"}.get(env, "center"))
            self.end(x)
            z = self.parse(body, y)
            self.end(replace(z, align=y.align))
            return i
        if env in {"tcolorbox", "mdframed", "framed", "shaded", "leftbar"}:
            _, i = read_optional(s, i)
            body, i = read_env(s, i, env)
            self.boxed(body, x, "808080", "")
            return i
        if env in SIZES:
            body, i = read_env(s, i, env)
            self.parse(body, replace(x, size=SIZES[env]))
            return i
        if env in {"quote", "quotation", "verse", "adjustwidth"}:
            if env == "adjustwidth":
                _, i = read_group(s, i)
                _, i = read_group(s, i)
            body, i = read_env(s, i, env)
            self.end(x)
            self.indent += 1.0
            self.end(self.parse(body, x))
            self.indent -= 1.0
            return i
        if env in {"verbatim", "lstlisting", "alltt"}:
            _, i = read_optional(s, i)
            body, i = read_env(s, i, env)
            self.end(x)
            for line in body.strip("\n").split("\n"):
                self.add(line.replace(" ", "\u00a0") or "\u00a0", replace(x, mono=True))
                self._break()
            self.end(replace(x, align="left"))
            return i
        if env == "multicols":
            _, i = read_group(s, i)
        elif env not in {"document", "spacing", "samepage", "sloppypar", "scope", "titlepage", "abstract", "solution"}:
            self.c.warn(f"Environnement LaTeX non converti : {env}")
        body, i = read_env(s, i, env)
        self.parse(body, x)
        return i

    def list(self, env: str, opts: str, body: str, x: Ctx) -> None:
        self.end(x)
        if self.item:                                 # \item directly followed by a list
            self.end(x, force=True)
        ordered = env in {"enumerate", "compactenum", "parts", "questions"}
        o = {k.strip(): v.strip() for k, _, v in (kv.partition("=") for kv in split_top(opts, (",",)))}
        label = o.get("label")
        if label is None and opts and "=" not in opts and "," not in opts:
            label = opts                              # \begin{enumerate}[a)] (package enumerate)
            for ch, cmd in (("1", "\\arabic*"), ("a", "\\alph*"), ("A", "\\Alph*"), ("i", "\\roman*"), ("I", "\\Roman*")):
                if re.search(rf"(?<![A-Za-z\\]){ch}(?![A-Za-z])", label):
                    label = re.sub(rf"(?<![A-Za-z\\]){ch}(?![A-Za-z])", lambda _m, c=cmd: c, label, count=1)
                    break
        if label is None:
            if ordered:
                label = ("\\arabic*.", "(\\alph*)", "\\roman*.", "\\Alph*.")[min(self.depth_enum, 3)]
            else:
                label = self.c.bullet
        else:
            label = label.strip()
            if label.startswith("{") and label.endswith("}"):
                label = label[1:-1]
        start = int(o["start"]) if o.get("start", "").isdigit() else 1
        num = self._numbering(label, start)
        self.indent += 0.75
        self.depth_enum += ordered
        self.in_list += 1
        for custom, content in items(body):
            self.end(x)
            if self.item:
                self.end(x, force=True)
            if custom is None:
                self.item = ("num", num)
            else:
                keep, self.runs = self.runs, []
                chars = self.chars
                self.parse(custom, replace(x, b=x.b or env == "description"))
                self.item = ("run", "".join(self.runs))
                self.runs, self.space, self.chars = keep, True, chars
            y = self.parse(content, x)
            self.end(replace(y, align=x.align))
        if self.item:
            self.end(x, force=True)
        self.indent -= 0.75
        self.depth_enum -= ordered
        self.in_list -= 1
        if not self.in_list:
            self.before = max(self.before, 0.12)

    def _numbering(self, label: str, start: int) -> str:
        """The numId of a new list whose label is `label` (\\arabic*, \\alph*…, or a fixed sign)."""
        fmt, text = "bullet", label
        m = re.search(r"\\(arabic|alph|Alph|roman|Roman)\s*\*", label)
        if m:
            fmt = {"arabic": "decimal", "alph": "lowerLetter", "Alph": "upperLetter", "roman": "lowerRoman",
                   "Roman": "upperRoman"}[m.group(1)]
            text = label[:m.start()] + "%1" + label[m.end():]
            text = text.replace("%1", "\ue002")
        bold = bool(re.search(r"\\(textbf|bfseries|bf)(?![A-Za-z])", label))
        italic = bool(re.search(r"\\(textit|itshape|emph)(?![A-Za-z])", label))
        text = DM.plain(text.replace("$", "")).strip().replace("\ue002", "%1") or "•"
        if text == "-":
            text = "–"
        n = len(self.c.nums) + 2                       # 1 is the headings' numbering
        rpr = ("<w:b/>" if bold else '<w:b w:val="0"/>') + ("<w:i/>" if italic else '<w:i w:val="0"/>')
        self.c.nums.append(
            f'<w:abstractNum w:abstractNumId="{n}"><w:multiLevelType w:val="singleLevel"/><w:lvl w:ilvl="0"><w:start w:val="{start}"/>'
            f'<w:numFmt w:val="{fmt}"/><w:lvlText w:val={quoteattr(text)}/><w:lvlJc w:val="left"/>'
            f'<w:pPr><w:ind w:left="425" w:hanging="425"/></w:pPr><w:rPr>{rpr}</w:rPr></w:lvl></w:abstractNum>')
        return str(n)

    # ------------------------------------------------------------ displayed formulas
    def keep_together(self) -> None:
        """No page break between a question and the lines to answer it."""
        for b in reversed(self.blocks):
            if b.kind != "p":
                break
            b.keep_next()
            if 'w:val="Heading' in b.xml:
                break

    def display(self, tex: str, x: Ctx, number: str = "") -> None:
        self.end(x)
        if self.item:
            self.end(x, force=True)
        tex = re.sub(r"\\label\{[^{}]*\}", "", tex)
        if not number and len(rows := self._fit(tex, x)) > 1:
            for row in rows:
                self.display(row, x)
            return
        if self.blocks and self.blocks[-1].kind in {"p", "break"} and not self.page_break:
            self.blocks[-1].keep_next()               # « Résolution numérique : » stays with its formula
        omath = self.c.math.omath(tex, self.math_style(x))
        lines = 1 + len(re.findall(r"\\\\", tex))
        height = 1.3 * lines * x.size * self.c.base / 11
        para = f"<m:oMathPara><m:oMathParaPr><m:jc m:val=\"center\"/></m:oMathParaPr>{omath}</m:oMathPara>"
        if not number:
            ind = f'<w:ind w:left="{round(self.indent * TWIPS)}"/>' if self.indent else ""
            pb = "<w:pageBreakBefore/>" if self.page_break else ""
            self.blocks.append(Block(f'<w:p><w:pPr>{pb}<w:spacing w:before="60" w:after="120"/>{ind}<w:jc w:val="center"/></w:pPr>{para}</w:p>',
                                     height, "break" if self.page_break else "p"))
            self._reset()
            return
        room = self.width - self.indent
        side = 1.4
        cells = [("", side, "left"), (para, room - 2 * side, "center"),
                 (f'<w:r>{self.rpr(x)}<w:t>({number})</w:t></w:r>', side, "right")]
        tcs = "".join(f'<w:tc><w:tcPr><w:tcW w:w="{round(w * TWIPS)}" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr><w:p><w:pPr>'
                      f'<w:spacing w:before="40" w:after="40"/><w:jc w:val="{jc}"/></w:pPr>{r}</w:p></w:tc>' for r, w, jc in cells)
        grid = "".join(f'<w:gridCol w:w="{round(w * TWIPS)}"/>' for _, w, _ in cells)
        self.block(f'<w:tbl><w:tblPr><w:tblW w:w="{round(room * TWIPS)}" w:type="dxa"/>{self._tbl_ind()}<w:tblLayout w:type="fixed"/>'
                   f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid><w:tr>{tcs}</w:tr></w:tbl>', height)
        self._after_table()

    def _fit(self, tex: str, x: Ctx) -> list[str]:
        """Formulas side by side (\\quad, \\qquad) too wide for the column: on several lines."""
        parts = [p for p in split_top(tex, ("\\qquad", "\\quad")) if p.strip()]
        if len(parts) < 2 or "\\\\" in tex:
            return [tex]

        def wide(s: str) -> float:
            s = re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", lambda m: max(m.group(1), m.group(2), key=len), s)
            return len(re.sub(r"\\(left|right|,|;|!|text|mathrm)|[{}^_\s]", "", re.sub(r"\\[A-Za-z]{3,}", "x", s))) + 0.0
        char = self.c.base * PT * 0.62 * x.size
        room, out = (self.width - self.indent) / char, [parts[0]]
        for p in parts[1:]:
            if wide(out[-1]) + wide(p) + 3 > room:
                out.append(p)
            else:
                out[-1] += r"\qquad " + p
        return out

    def equation(self, env: str, body: str, x: Ctx) -> None:
        base = env.rstrip("*")
        if env not in NUMBERED:
            wrap = base in {"align", "gather", "eqnarray", "alignat", "flalign", "multline"}
            self.display(rf"\begin{{{'gather*' if base in {'gather', 'multline'} else 'align*'}}}{body}\end{{{'gather*' if base in {'gather', 'multline'} else 'align*'}}}"
                         if wrap else body, x)
            return
        rows = split_top(body, ("\\\\",)) if base in {"align", "gather", "eqnarray", "alignat", "flalign"} else [body]
        for r in rows:
            if not r.strip():
                continue
            if tag := re.search(r"\\tag\*?\{([^{}]*)\}", r):
                self.display(r.replace(tag.group(0), "").replace("&", ""), x, tag.group(1))
            elif re.search(r"\\(nonumber|notag)(?![A-Za-z])", r):
                self.display(r.replace("&", ""), x)
            else:
                self.c.equations += 1
                self.display(r if base in {"equation", "multline"} else r.replace("&", ""), x, str(self.c.equations))

    # ------------------------------------------------------------ side by side
    def minipages(self, s: str, i: int, x: Ctx) -> int:
        """\\begin{minipage}…: alone it is plain text; several on one line become a table without borders."""
        found: list[tuple[float, str]] = []
        while True:
            for _k in range(3):
                _, i = read_optional(s, i)
            w, i = read_group(s, i)
            body, i = read_env(s, i, "minipage")
            found.append((self.c.length(w, self.width), body))
            m = re.compile(r"(?:\s|~|\\(?:hfill|hfil|quad|qquad|enspace|hspace\*?\{[^{}]*\}|,|;)(?![A-Za-z]))*\\begin\{minipage\}").match(s, i)
            if not m or re.search(r"\n[ \t]*\n", m.group(0)):
                break
            i = m.end()
        if len(found) == 1:
            if not self.tight:
                self.end(x)
            self.parse(found[0][1], x)
            self.end(x) if not self.tight else None
            return i
        self.end(x)
        room = self.width - self.indent
        total = sum(w for w, _ in found) or 1.0
        widths = [w / total * room for w, _ in found]
        cells, height = "", 0.0
        for w, (_, body) in zip(widths, found):
            f = Flow(self.c, w - 0.3)
            blocks = f.finish(f.parse(body, replace(x, align="")))
            height = max(height, sum(b.height for b in blocks))
            if blocks[-1].kind == "table":
                blocks.append(Block('<w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p>'))
            cells += (f'<w:tc><w:tcPr><w:tcW w:w="{round(w * TWIPS)}" w:type="dxa"/></w:tcPr>'
                      + "".join(blank(1.0) if b.kind == "fill" else b.xml for b in blocks) + "</w:tc>")
        grid = "".join(f'<w:gridCol w:w="{round(w * TWIPS)}"/>' for w in widths)
        self.block(f'<w:tbl><w:tblPr><w:tblW w:w="{round(room * TWIPS)}" w:type="dxa"/>{self._tbl_ind()}<w:tblLayout w:type="fixed"/>'
                   '<w:tblCellMar><w:left w:w="0" w:type="dxa"/><w:right w:w="170" w:type="dxa"/></w:tblCellMar></w:tblPr>'
                   f"<w:tblGrid>{grid}</w:tblGrid><w:tr>{cells}</w:tr></w:tbl>", height)
        self._after_table()
        return i

    # ------------------------------------------------------------ tables
    def table(self, spec: str, body: str, x: Ctx, *, total: float | None = None, full: bool = False) -> None:
        cols = columns(spec)
        if not cols:
            return
        inline = bool(self.runs) and not full
        rows, heads = table_rows(body)
        if not rows:
            return
        room = self.width - self.indent
        widths = self._widths(cols, rows, total, room)
        y = replace(x, align="")
        out, height = [], 0.0
        for r_no, row in enumerate(rows):
            tcs, k, tallest = "", 0, self.line
            row_shade = ""
            if m := re.search(r"\\rowcolor\s*(\[[^\]]*\])?\s*\{([^{}]*)\}(\[[^\]]*\]){0,2}", row.cells[0]):
                row_shade = self.c.color(m.group(2), (m.group(1) or "")[1:-1])
                row.cells[0] = row.cells[0].replace(m.group(0), "")
            for cell in row.cells:
                if k >= len(cols):
                    break
                span, col, vm = 1, cols[k], ""
                text = cell.strip()
                if m := re.match(r"\\multicolumn\s*", text):
                    n, j = read_group(text, m.end())
                    sp, j = read_group(text, j)
                    inner, j = read_group(text, j)
                    span = max(1, min(int(n) if n.strip().isdigit() else 1, len(cols) - k))
                    col = (columns(sp) or [col])[0]
                    text = inner + text[j:]
                if m := re.search(r"\\multirow\s*(\[[^\]]*\])?", text):
                    n, j = read_group(text, m.end())
                    _, j = read_group(text, j)
                    inner, j = read_group(text, j)
                    text = text[:m.start()] + inner + text[j:]
                    vm = '<w:vMerge w:val="restart"/>'
                    row.merge[k] = abs(int(n)) if n.strip().lstrip("-").isdigit() else 1
                elif any(rows[p].merge.get(k, 0) > r_no - p for p in range(r_no)):
                    vm = "<w:vMerge/>"
                shade = row_shade
                if m := re.search(r"\\cellcolor\s*(\[[^\]]*\])?\s*\{([^{}]*)\}", text):
                    shade = self.c.color(m.group(2), (m.group(1) or "")[1:-1])
                    text = text.replace(m.group(0), "")
                w = sum(widths[k:k + span])
                last = r_no == len(rows) - 1
                sides = {"top": row.above(k, span), "left": col.left or (k > 0 and cols[k - 1].right and span == 1 and col is cols[k]),
                         "bottom": row.below if last else rows[r_no + 1].above(k, span), "right": col.right}
                borders = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="auto"/>' for side, on in sides.items() if on)
                f = Flow(self.c, max(0.5, w - 0.4), tight=True, align=col.align)
                blocks = f.finish(f.parse(col.before + " " + text, y))
                tallest = max(tallest, sum(b.height for b in blocks))
                tcs += (f'<w:tc><w:tcPr><w:tcW w:w="{round(w * TWIPS)}" w:type="dxa"/>'
                        + (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "") + vm
                        + (f"<w:tcBorders>{borders}</w:tcBorders>" if borders else "")
                        + (f'<w:shd w:val="clear" w:color="auto" w:fill="{shade}"/>' if shade else "")
                        + (f'<w:vAlign w:val="{col.valign}"/>' if col.valign else "") + "</w:tcPr>"
                        + "".join(blank(0.5) if b.kind == "fill" else b.xml for b in blocks) + "</w:tc>")
                k += span
            while k < len(cols):
                tcs += (f'<w:tc><w:tcPr><w:tcW w:w="{round(widths[k] * TWIPS)}" w:type="dxa"/></w:tcPr>'
                        '<w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p></w:tc>')
                k += 1
            head = "<w:tblHeader/>" if r_no < heads else ""
            out.append(f"<w:tr><w:trPr><w:cantSplit/>{head}</w:trPr>{tcs}</w:tr>")
            height += tallest + 0.1 * self.c.stretch
        pad = round(20 + 60 * (self.c.stretch - 1) + (20 if any(r.lines for r in rows) else 0))
        jc = {"center": "center", "right": "right"}.get(x.align or self.base_align, "")
        width = round(sum(widths) * TWIPS)
        xml = (f'<w:tbl><w:tblPr><w:tblW w:w="{width}" w:type="dxa"/>' + (f'<w:jc w:val="{jc}"/>' if jc else self._tbl_ind())
               + f'<w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="{pad}" w:type="dxa"/><w:left w:w="100" w:type="dxa"/>'
               f'<w:bottom w:w="{pad}" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
               + "".join(f'<w:gridCol w:w="{round(w * TWIPS)}"/>' for w in widths) + f'</w:tblGrid>{"".join(out)}</w:tbl>')
        if inline or self.runs:
            self.end(x)
        self.block(xml, height)
        self._after_table()

    def _widths(self, cols: list[Column], rows: list[Row], total: float | None, room: float) -> list[float]:
        char = self.c.base * PT * 0.52
        out: list[float] = []
        for k, col in enumerate(cols):
            if col.width:
                out.append(self.c.length(col.width, self.width) + 12 * PT)
                continue
            longest = 1
            for r in rows:
                if k < len(r.cells) and len(r.cells) == len(cols) and "\\multicolumn" not in r.cells[k]:
                    t = r.cells[k]
                    if "\\begin{tikzpicture}" in t or "\\includegraphics" in t:
                        longest = max(longest, 20)
                        continue
                    t = re.sub(r"\\(?:qty|SI|num)\s*\[[^\]]*\]", "", t)
                    longest = max(longest, len(re.sub(r"\\[A-Za-z]+|[{}$^_\\]", "", t).strip()))
            out.append(longest * char + 0.45)
        flexible = [k for k, c in enumerate(cols) if c.flexible]
        target = total or 0.0
        if flexible:
            rest = max(1.0, (target or room) - sum(w for k, w in enumerate(out) if k not in flexible))
            for k in flexible:
                out[k] = rest / len(flexible)
        elif target:
            out = [w * target / sum(out) for w in out]
        if sum(out) > room:
            out = [w * room / sum(out) for w in out]
        return out


_FONTS = {"textbf": {"b": True}, "textit": {"i": True}, "emph": {"i": True}, "textsl": {"i": True},
          "underline": {"u": True}, "uline": {"u": True}, "texttt": {"mono": True}, "textsf": {"sans": True},
          "textsc": {"small_caps": True}, "textsuperscript": {"vert": "superscript"},
          "textsubscript": {"vert": "subscript"}, "textrm": {"sans": False}, "textnormal": {"b": False, "i": False},
          "textmd": {"b": False}, "textup": {"i": False}}
_SWITCHES = {"bfseries": {"b": True}, "bf": {"b": True}, "itshape": {"i": True}, "it": {"i": True}, "em": {"i": True},
             "sffamily": {"sans": True}, "sf": {"sans": True}, "ttfamily": {"mono": True}, "tt": {"mono": True},
             "scshape": {"small_caps": True}, "mdseries": {"b": False}, "upshape": {"i": False}, "rmfamily": {"sans": False},
             "normalfont": {"b": False, "i": False, "sans": False, "mono": False}, "slshape": {"i": True},
             "centering": {"align": "center"}, "raggedright": {"align": "left"}, "raggedleft": {"align": "right"}}
_EMPTY_ARG = set(DM._PLAIN) | {"thepage", "numpages", "hfill", "par", "noindent", "newline", "smallskip", "medskip", "bigskip"}
# commands a document may redefine that the converter handles itself
PROTECTED = frozenset({"section", "subsection", "subsubsection", "paragraph", "item", "par", "label", "arraystretch",
                       "familydefault", "labelitemi", "thepage", "textbf", "textit", "qty", "num", "unit", "SI", "begin", "end",
                       "footer", "header", "headrulewidth", "footrulewidth", "baselinestretch", "vec"} | set(SIZES))


# ------------------------------------------------------------------ reading lists and tables
def items(body: str) -> list[tuple[str | None, str]]:
    """[(custom label or None, content)] of a list; nested environments stay whole."""
    out: list[tuple[str | None, str]] = []
    depth, start, label = 0, None, None
    for m in re.finditer(r"\\(begin|end)\s*\{|\\(item|part|question)(?![A-Za-z])", body):
        if m.group(1):
            depth += 1 if m.group(1) == "begin" else -1
            continue
        if depth or m.start() < (start or 0):
            continue
        if start is not None:
            out.append((label, body[start:m.start()]))
        opt, start = read_optional(body, m.end())
        label = opt if start != m.end() and m.group(2) == "item" else None
    if start is not None:
        out.append((label, body[start:]))
    return out


@dataclass
class Column:
    align: str = "left"
    width: str = ""
    left: bool = False
    right: bool = False
    before: str = ""             # >{…}
    flexible: bool = False       # X
    valign: str = ""


def columns(spec: str) -> list[Column]:
    """A tabular column specification: '|l|p{3cm}|r|', '*{3}{c}', '>{\\raggedright}p{2cm}'."""
    out: list[Column] = []
    before, bar, i = "", False, 0
    while i < len(spec):
        c = spec[i]
        i += 1
        if c == "|":
            if out and not before:
                out[-1].right = True
            bar = True
        elif c in "@!<":
            _, i = read_group(spec, i)
        elif c == ">":
            g, i = read_group(spec, i)
            before += g
        elif c == "*":
            n, i = read_group(spec, i)
            g, i = read_group(spec, i)
            spec = spec[:i] + g * min(int(n) if n.strip().isdigit() else 1, 60) + spec[i:]
        elif c in "lcrSXLCRJpmbw":
            col = Column(left=bar, before=before)
            if c in "pmb":
                col.width, i = read_group(spec, i)
                col.valign = {"m": "center", "b": "bottom"}.get(c, "")
            elif c == "w":
                a, i = read_group(spec, i)
                col.width, i = read_group(spec, i)
                c = a.strip()[:1] or "l"
            col.flexible = c in "XLCRJ" and c.isupper()
            col.align = {"c": "center", "r": "right", "S": "center", "C": "center", "R": "right"}.get(c, "left")
            if "\\centering" in before:
                col.align = "center"
            elif "\\raggedleft" in before:
                col.align = "right"
            out.append(col)
            before, bar = "", False
    return out


@dataclass
class Row:
    cells: list[str]
    lines: list[tuple[int, int]] = field(default_factory=list)       # \hline (0, 999) and \cline{a-b} above the row
    below: bool = False
    merge: dict[int, int] = field(default_factory=dict)

    def above(self, k: int, span: int) -> bool:
        return any(a <= k and k + span - 1 <= b for a, b in self.lines)


_LINE_RE = re.compile(r"\s*\\(?:(hline|toprule|midrule|bottomrule|specialrule)(?![A-Za-z])|(?:cline|cmidrule)(?:\([a-z]*\))?\{(\d+)-(\d+)\}"
                      r"|(endhead|endfirsthead|endfoot|endlastfoot)(?![A-Za-z])|(?:noalign|arrayrulecolor)\{[^{}]*\})")


def table_rows(body: str) -> tuple[list[Row], int]:
    """(rows, number of heading rows repeated on each page)."""
    rows: list[Row] = []
    heads = 0
    pending: list[tuple[int, int]] = []
    for raw in split_top(body, ("\\\\", "\\tabularnewline")):
        while m := _LINE_RE.match(raw):
            raw = raw[m.end():]
            if m.group(1):
                pending.append((0, 999))
            elif m.group(2):
                pending.append((int(m.group(2)) - 1, int(m.group(3)) - 1))
            elif m.group(4) in {"endhead", "endfirsthead"}:
                if m.group(4) == "endhead" and heads:          # the heading of the next pages repeats the first one
                    del rows[heads:]
                else:
                    heads = len(rows)
        if not raw.strip():
            continue
        rows.append(Row(split_top(raw, ("&",)), pending))
        pending = []
    if rows and pending:
        rows[-1].below = True
    return rows, heads if heads < len(rows) else 0


# ------------------------------------------------------------------ the package
def styles(c: Converter) -> str:
    sz = round(c.base * 2)
    line = round(240 * max(1.0, c.linespread))
    color = f'<w:color w:val="{c.heading_color}"/>' if c.heading_color else ""

    def heading(n: int, k: float, before: int, after: int, col: str = "") -> str:
        s = round(c.base * k * 2)
        return (f'<w:style w:type="paragraph" w:styleId="Heading{n}"><w:name w:val="heading {n}"/><w:basedOn w:val="Normal"/>'
                f'<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:keepLines/><w:spacing w:before="{before}" w:after="{after}"/>'
                f'<w:outlineLvl w:val="{n - 1}"/></w:pPr><w:rPr><w:b/>{col}<w:sz w:val="{s}"/><w:szCs w:val="{s}"/></w:rPr></w:style>')
    return (f'<w:styles {NS}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="{c.font}" w:hAnsi="{c.font}" w:eastAsia="{c.font}" '
            f'w:cs="{c.font}"/><w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/><w:lang w:val="fr-CA" w:eastAsia="fr-CA" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>'
            f'<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="{line}" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
            '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont"><w:name w:val="Default Paragraph Font"/><w:uiPriority w:val="1"/><w:semiHidden/></w:style>'
            '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:uiPriority w:val="99"/><w:semiHidden/>'
            '<w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/>'
            '<w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
            + heading(1, 1.31, 280, 140, color) + heading(2, 1.1, 220, 100) + heading(3, 1.0, 180, 80) + "</w:styles>")


def numbering(c: Converter) -> str:
    levels = "".join(
        f'<w:lvl w:ilvl="{k}"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:pStyle w:val="Heading{k + 1}"/><w:suff w:val="space"/>'
        f'<w:lvlText w:val="{t}"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="0" w:firstLine="0"/></w:pPr></w:lvl>'
        for k, t in enumerate(("%1 ", "%1.%2 ")))
    # the styles do not carry the numbering (starred titles have none), so w:pStyle is left out of the levels
    levels = re.sub(r"<w:pStyle [^>]*/>", "", levels)
    ids = [1, *range(2, len(c.nums) + 2)]
    return (f'<w:numbering {NS}><w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="multilevel"/>{levels}</w:abstractNum>'
            + "".join(c.nums) + "".join(f'<w:num w:numId="{n}"><w:abstractNumId w:val="{n}"/></w:num>' for n in ids) + "</w:numbering>")


def package(c: Converter, blocks: list[Block], header: str, footer: str, title: str) -> bytes:
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    w, h = (round(v * TWIPS) for v in c.paper)
    mar = {k: round(v * TWIPS) for k, v in c.margins.items()}
    edge = max(280, min(mar["top"], mar["bottom"]) // 2 - 60)
    sect = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdHeader"/><w:footerReference w:type="default" r:id="rIdFooter"/>'
            f'<w:pgSz w:w="{w}" w:h="{h}"' + (' w:orient="landscape"' if w > h else "") + "/>"
            f'<w:pgMar w:top="{mar["top"]}" w:right="{mar["right"]}" w:bottom="{mar["bottom"]}" w:left="{mar["left"]}" '
            f'w:header="{edge}" w:footer="{edge}" w:gutter="0"/></w:sectPr>')
    body = "".join(b.xml for b in blocks)
    common = ("".join(f'<Relationship Id="{m.rid}" Type="{rel}/image" Target="media/{m.name}"/>' for m in c.media.values())
              + "".join(f'<Relationship Id="{rid}" Type="{rel}/hyperlink" Target={quoteattr(url)} TargetMode="External"/>'
                        for url, rid in c.links.items()))
    rels = f'{head}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    ct = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    files = {
        "[Content_Types].xml": f'{head}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
            '<Default Extension="jpeg" ContentType="image/jpeg"/>'
            f'<Override PartName="/word/document.xml" ContentType="{ct}.document.main+xml"/>'
            + "".join(f'<Override PartName="/word/{n}.xml" ContentType="{ct}.{t}+xml"/>' for n, t in (
                ("styles", "styles"), ("numbering", "numbering"), ("settings", "settings"), ("header1", "header"), ("footer1", "footer")))
            + '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
        "_rels/.rels": f'{rels}<Relationship Id="rId1" Type="{rel}/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
            'Target="docProps/core.xml"/></Relationships>',
        "docProps/core.xml": f'{head}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{escape(_clean(title))}</dc:title>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>',
        "word/document.xml": f"{head}<w:document {NS}><w:body>{body}{sect}</w:body></w:document>",
        "word/_rels/document.xml.rels": f'{rels}<Relationship Id="rIdStyles" Type="{rel}/styles" Target="styles.xml"/>'
            f'<Relationship Id="rIdNum" Type="{rel}/numbering" Target="numbering.xml"/><Relationship Id="rIdSet" Type="{rel}/settings" Target="settings.xml"/>'
            f'<Relationship Id="rIdHeader" Type="{rel}/header" Target="header1.xml"/><Relationship Id="rIdFooter" Type="{rel}/footer" Target="footer1.xml"/>'
            f"{common}</Relationships>",
        "word/header1.xml": f"{head}<w:hdr {NS}>{header}</w:hdr>",
        "word/footer1.xml": f"{head}<w:ftr {NS}>{footer}</w:ftr>",
        "word/_rels/header1.xml.rels": f"{rels}{common}</Relationships>",
        "word/_rels/footer1.xml.rels": f"{rels}{common}</Relationships>",
        "word/styles.xml": head + styles(c),
        "word/numbering.xml": head + numbering(c),
        "word/settings.xml": f'{head}<w:settings {NS}><w:defaultTabStop w:val="425"/><w:characterSpacingControl w:val="doNotCompress"/>'
            '<w:compat><w:doNotExpandShiftReturn/><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>'
            '<m:mathPr><m:mathFont m:val="Cambria Math"/><m:dispDef/><m:defJc m:val="centerGroup"/><m:intLim m:val="subSup"/><m:naryLim m:val="undOvr"/></m:mathPr>'
            '<w:themeFontLang w:val="fr-CA"/><w:decimalSymbol w:val=","/><w:listSeparator w:val=";"/></w:settings>',
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text.encode("utf-8"))
        for m in c.media.values():
            z.writestr(f"word/media/{m.name}", m.data)
    return out.getvalue()


# ------------------------------------------------------------------ entry points
def convert(tex: str, *, figure_dirs: Iterable[Path] = (), latex_cfg: dict | None = None, title: str = "") -> tuple[bytes, list[str]]:
    """A whole LaTeX document -> (the .docx, what could not be converted)."""
    cfg = latex_cfg or {}
    c = Converter([Path(d) for d in figure_dirs], cfg.get("engine", "pdflatex"), cfg.get("path", ""))
    data = c.convert(tex, title=title)
    return data, list(dict.fromkeys(c.warnings))


def convert_file(src: Path, *, figure_dirs: Iterable[Path] = (), latex_cfg: dict | None = None, title: str = "") -> tuple[bytes, list[str]]:
    """The .docx of a .tex file; its figures are looked up next to it, in Figures/, then in `figure_dirs`."""
    src = Path(src)
    return convert(src.read_text(encoding="utf-8"), latex_cfg=latex_cfg, title=title or src.stem,
                   figure_dirs=[src.parent, src.parent / "Figures", *figure_dirs])
