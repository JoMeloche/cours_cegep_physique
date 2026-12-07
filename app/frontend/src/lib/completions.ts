/* Autocomplétion statique (sans IA) des éditeurs de code : LaTeX/TikZ, scènes manim (Python) et pages de simulation (HTML/JS).
   Chaque source lit une liste de noms « vivante » (variables de la question, paramètres de la simulation) à travers une fonction,
   pour que l'extension CodeMirror reste la même d'un rendu à l'autre. */
import { completeAnyWord, snippetCompletion as snip, type Completion, type CompletionContext, type CompletionResult } from '@codemirror/autocomplete'

type Names = () => string[]

const cmd = (label: string, detail: string, template?: string, boost = 0): Completion =>
  template ? { ...snip(template, { label, detail, type: 'function' }), boost } : { label, detail, type: 'function', boost }

const env = (name: string, detail: string, inner = '\t${}'): Completion =>
  ({ ...snip(`\\begin{${name}}\n${inner}\n\\end{${name}}`, { label: `\\begin{${name}}`, detail, type: 'keyword' }), boost: 1 })

// ------------------------------------------------------------------ LaTeX
const LATEX_COMMANDS: Completion[] = [
  // Macros de l'app
  cmd('\\v', 'variable tirée au hasard', '\\v{${nom}}', 5),
  cmd('\\vsi', 'variable en unités SI', '\\vsi{${nom}}', 4),
  cmd('\\Res', 'résultat calculé arrondi (3 c.s.)', '\\Res{${formule}}{${unité}}', 4),
  cmd('\\Val', 'nombre calculé arrondi (4 c.s.)', '\\Val{${formule}}', 3),
  cmd('\\fpeval', 'calcul numérique (xfp)', '\\fpeval{${expression}}', 3),
  cmd('\\qty', 'valeur + unité (siunitx)', '\\qty{${valeur}}{${unité}}', 3),
  cmd('\\num', 'nombre formaté (siunitx)', '\\num{${nombre}}', 2),
  cmd('\\unit', 'unité seule (siunitx)', '\\unit{${unité}}', 2),
  cmd('\\SI', 'valeur + unité (ancienne syntaxe)', '\\SI{${valeur}}{${unité}}'),
  cmd('\\VersionExamen', 'numéro de la version'),
  // Structure et texte
  cmd('\\item', 'élément de liste', '\\item ${}', 2),
  cmd('\\textbf', 'gras', '\\textbf{${}}'),
  cmd('\\textit', 'italique', '\\textit{${}}'),
  cmd('\\emph', 'emphase', '\\emph{${}}'),
  cmd('\\underline', 'souligné', '\\underline{${}}'),
  cmd('\\text', 'texte dans les maths', '\\text{${}}'),
  cmd('\\section*', 'section sans numéro', '\\section*{${titre}}'),
  cmd('\\subsection*', 'sous-section sans numéro', '\\subsection*{${titre}}'),
  cmd('\\subsubsection*', 'sous-sous-section sans numéro', '\\subsubsection*{${titre}}'),
  cmd('\\includegraphics', 'image', '\\includegraphics[width=${0.5}\\linewidth]{${fichier}}'),
  cmd('\\caption', 'légende', '\\caption{${}}'),
  cmd('\\label', 'étiquette', '\\label{${}}'),
  cmd('\\ref', 'renvoi', '\\ref{${}}'),
  cmd('\\vspace', 'espace vertical', '\\vspace{${1cm}}'),
  cmd('\\hspace', 'espace horizontal', '\\hspace{${1cm}}'),
  cmd('\\newline', 'saut de ligne'), cmd('\\newpage', 'nouvelle page'), cmd('\\noindent', 'sans retrait'),
  cmd('\\centering', 'centrer'), cmd('\\hfill', 'remplissage horizontal'), cmd('\\medskip', 'espace moyen'),
  cmd('\\bigskip', 'grand espace'), cmd('\\smallskip', 'petit espace'), cmd('\\linewidth', 'largeur de ligne'),
  cmd('\\small', 'petit'), cmd('\\large', 'grand'), cmd('\\Large', 'plus grand'), cmd('\\footnotesize', 'très petit'),
  // Maths
  cmd('\\frac', 'fraction', '\\frac{${num}}{${den}}', 2),
  cmd('\\dfrac', 'fraction (grande)', '\\dfrac{${num}}{${den}}'),
  cmd('\\sqrt', 'racine', '\\sqrt{${}}', 1),
  cmd('\\vec', 'vecteur', '\\vec{${}}'),
  cmd('\\overrightarrow', 'flèche au-dessus', '\\overrightarrow{${}}'),
  cmd('\\hat', 'chapeau', '\\hat{${}}'), cmd('\\bar', 'barre', '\\bar{${}}'), cmd('\\dot', 'dérivée (point)', '\\dot{${}}'),
  cmd('\\left(', 'parenthèses ajustées', '\\left(${}\\right)'),
  cmd('\\left[', 'crochets ajustés', '\\left[${}\\right]'),
  cmd('\\left|', 'barres ajustées', '\\left|${}\\right|'),
  cmd('\\sum', 'somme', '\\sum_{${i=1}}^{${n}}'),
  cmd('\\int', 'intégrale', '\\int_{${a}}^{${b}}'),
  cmd('\\lim', 'limite', '\\lim_{${x \\to 0}}'),
  cmd('\\sin', 'sinus'), cmd('\\cos', 'cosinus'), cmd('\\tan', 'tangente'), cmd('\\arcsin', 'arc sinus'),
  cmd('\\arccos', 'arc cosinus'), cmd('\\arctan', 'arc tangente'), cmd('\\ln', 'log naturel'), cmd('\\log', 'logarithme'),
  cmd('\\exp', 'exponentielle'), cmd('\\cdot', 'point de multiplication'), cmd('\\times', 'croix ×'),
  cmd('\\pm', '±'), cmd('\\approx', '≈'), cmd('\\neq', '≠'), cmd('\\leq', '≤'), cmd('\\geq', '≥'), cmd('\\propto', '∝'),
  cmd('\\infty', '∞'), cmd('\\partial', '∂'), cmd('\\nabla', '∇'), cmd('\\degree', '°'), cmd('\\circ', '∘ (degrés : ^\\circ)'),
  cmd('\\rightarrow', '→'), cmd('\\Rightarrow', '⇒'), cmd('\\Leftrightarrow', '⇔'), cmd('\\quad', 'espace'), cmd('\\qquad', 'grand espace'),
  ...['alpha', 'beta', 'gamma', 'delta', 'epsilon', 'varepsilon', 'theta', 'lambda', 'mu', 'nu', 'pi', 'rho', 'sigma', 'tau',
    'phi', 'varphi', 'omega', 'Delta', 'Omega', 'Phi', 'Sigma', 'Gamma', 'Theta', 'Lambda'].map((g) => cmd(`\\${g}`, 'lettre grecque')),
  // Examen (classe exam)
  cmd('\\question', 'question (classe exam)', '\\question[${points}] ${}'),
  cmd('\\part', 'sous-question (classe exam)', '\\part[${points}] ${}'),
  cmd('\\choice', 'choix de réponse'), cmd('\\CorrectChoice', 'bonne réponse'),
  // TikZ
  cmd('\\draw', 'TikZ : tracer', '\\draw[${}] (${0,0}) -- (${1,0});', 1),
  cmd('\\node', 'TikZ : étiquette', '\\node[${above}] at (${0,0}) {${texte}};', 1),
  cmd('\\fill', 'TikZ : remplir', '\\fill[${gray!30}] (${0,0}) rectangle (${1,1});'),
  cmd('\\filldraw', 'TikZ : remplir et tracer', '\\filldraw[fill=${gray!20}, draw=${black}] (${0,0}) circle (${0.1});'),
  cmd('\\path', 'TikZ : chemin invisible', '\\path (${0,0}) -- (${1,0});'),
  cmd('\\coordinate', 'TikZ : point nommé', '\\coordinate (${A}) at (${0,0});'),
  cmd('\\foreach', 'TikZ : boucle', '\\foreach \\x in {${0,...,4}} {\n\t${}\n}'),
  cmd('\\clip', 'TikZ : découpe', '\\clip (${0,0}) rectangle (${4,3});'),
  cmd('\\shade', 'TikZ : dégradé', '\\shade[${left color=white, right color=gray}] (${0,0}) rectangle (${1,1});'),
  cmd('\\usetikzlibrary', 'TikZ : bibliothèque', '\\usetikzlibrary{${arrows.meta}}'),
  // Environnements
  env('enumerate', 'liste numérotée (a, b, c…)', '\t\\item ${}'),
  env('itemize', 'liste à puces', '\t\\item ${}'),
  env('center', 'centré'),
  env('figure', 'figure', '\t\\centering\n\t\\includegraphics[width=${0.5}\\linewidth]{${fichier}}'),
  env('tikzpicture', 'dessin TikZ', '\t\\draw[${->}] (0,0) -- (${2,0});'),
  env('scope', 'TikZ : groupe d\'options'),
  env('align*', 'équations alignées', '\t${} &= ${}'),
  env('equation*', 'équation centrée'),
  { ...snip('\\begin{tabular}{${|c|c|}}\n\t\\hline\n\t${a} & ${b} \\\\ \\hline\n\\end{tabular}', { label: '\\begin{tabular}', detail: 'tableau', type: 'keyword' }), boost: 1 },
  { ...snip('\\begin{minipage}{${largeur}\\linewidth}\n\t${}\n\\end{minipage}', { label: '\\begin{minipage}', detail: 'boîte de largeur fixe', type: 'keyword' }), boost: 1 },
  env('parts', 'sous-questions (classe exam)', '\t\\part ${}'),
  env('choices', 'choix de réponse (classe exam)', '\t\\choice ${}'),
  env('solution', 'solution (classe exam)'),
]
const ENVIRONMENTS = ['enumerate', 'itemize', 'center', 'figure', 'tikzpicture', 'scope', 'align', 'align*', 'equation', 'equation*',
  'tabular', 'minipage', 'parts', 'choices', 'checkboxes', 'solution', 'questions', 'flushleft', 'flushright', 'cases', 'pmatrix']
  .map((e) => ({ label: e, type: 'keyword' }))

const TIKZ_OPTIONS = ['->', '<-', '<->', '-{Stealth}', '-{Latex}', 'thick', 'very thick', 'ultra thick', 'thin', 'line width=', 'dashed', 'dotted',
  'densely dashed', 'draw=', 'fill=', 'color=', 'opacity=', 'fill opacity=', 'rounded corners', 'rotate=', 'scale=', 'xshift=', 'yshift=',
  'shift={(,)}', 'anchor=', 'above', 'below', 'left', 'right', 'above right', 'above left', 'below right', 'below left', 'midway',
  'pos=', 'sloped', 'inner sep=', 'minimum size=', 'circle', 'rectangle', 'font=\\small', 'text width=', 'align=center',
  'pattern=north east lines', 'pattern=crosshatch', 'decorate', 'decoration={zigzag, segment length=4, amplitude=3}',
  'decoration={coil, aspect=0.5, segment length=3, amplitude=4}', 'smooth', 'domain=', 'samples=', 'red', 'blue', 'black',
  'gray', 'gray!30', 'white', 'green!50!black', 'orange'].map((o) => ({ label: o, type: 'property' }))

const FPEVAL_FUNCTIONS = ['sqrt', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'sind', 'cosd', 'tand', 'exp', 'ln', 'abs', 'round',
  'trunc', 'min', 'max', 'pi', 'deg'].map((f) => ({ label: f, type: 'function', detail: 'xfp' }))

/** The innermost open `{` group starts right after `\name{`? Returns that name. */
function openGroup(text: string): string | null {
  let depth = 0
  for (let i = text.length - 1; i >= 0; i--) {
    const ch = text[i]
    if (ch === '}') depth++
    else if (ch === '{') {
      if (depth === 0) return text.slice(0, i).match(/\\([A-Za-z]+)$/)?.[1] ?? null
      depth--
    }
  }
  return null
}

const TIKZ_LINE = /\\(draw|node|fill|filldraw|path|shade|clip|coordinate|foreach)\b|\\begin\{(tikzpicture|scope)\}/

export function latexCompletions(variables: Names = () => []) {
  return (ctx: CompletionContext): CompletionResult | null => {
    const line = ctx.state.doc.lineAt(ctx.pos)
    const before = line.text.slice(0, ctx.pos - line.from)

    // \v{…} / \vsi{… : the question's variables
    const v = before.match(/\\(?:v|vsi)\{(\w*)$/)
    if (v) return { from: ctx.pos - v[1].length, options: variables().map((n) => ({ label: n, type: 'variable' })), validFor: /^\w*$/ }

    // \begin{… / \end{…
    const e = before.match(/\\(?:begin|end)\{([\w*]*)$/)
    if (e) return { from: ctx.pos - e[1].length, options: ENVIRONMENTS, validFor: /^[\w*]*$/ }

    // \commande
    const c = ctx.matchBefore(/\\[A-Za-z@*]*/)
    if (c) {
      const vars = variables().map((n) => ({ label: `\\v{${n}}`, detail: 'variable', type: 'variable', boost: 6 }))
      return { from: c.from, options: [...vars, ...LATEX_COMMANDS], validFor: /^\\[A-Za-z@*{}\w]*$/ }
    }

    const word = ctx.matchBefore(/[\w-]+/)
    if (!word && !ctx.explicit) return null
    const from = word ? word.from : ctx.pos

    // Inside \fpeval{…}, \Res{…}, \Val{…}: xfp functions
    const g = openGroup(ctx.state.sliceDoc(Math.max(0, ctx.pos - 2000), ctx.pos))
    if (g && ['fpeval', 'Res', 'Val'].includes(g)) return { from, options: FPEVAL_FUNCTIONS, validFor: /^\w*$/ }

    // TikZ options: inside an open [ … on a line that draws
    const open = before.lastIndexOf('['), close = before.lastIndexOf(']')
    if (open > close && TIKZ_LINE.test(before.slice(0, open + 1)) && /[[,]\s*[\w-]*$/.test(before))
      return { from, options: TIKZ_OPTIONS, validFor: /^[\w-]*$/ }
    return null
  }
}

// ------------------------------------------------------------------ manim (Python)
const kw = (label: string): Completion => ({ label, type: 'keyword' })
const fn = (label: string, detail?: string): Completion => ({ label, detail, type: 'function' })
const cls = (label: string, detail?: string): Completion => ({ label, detail, type: 'class' })
const cst = (label: string, detail?: string): Completion => ({ label, detail, type: 'constant' })

const PY_KEYWORDS = ['def', 'return', 'for', 'in', 'if', 'elif', 'else', 'while', 'lambda', 'import', 'from', 'as', 'class', 'and',
  'or', 'not', 'True', 'False', 'None', 'range', 'len', 'enumerate', 'zip', 'float', 'int', 'abs', 'min', 'max', 'round', 'print',
  'list', 'self'].map(kw)

const MANIM_NAMES: Completion[] = [
  ...['Scene', 'VGroup', 'Group', 'VMobject', 'Text', 'MathTex', 'Tex', 'DecimalNumber', 'Integer', 'Axes', 'NumberPlane',
    'NumberLine', 'Line', 'DashedLine', 'Arrow', 'DoubleArrow', 'Vector', 'Dot', 'Circle', 'Square', 'Rectangle', 'RoundedRectangle',
    'Polygon', 'Triangle', 'Arc', 'Ellipse', 'Brace', 'BraceLabel', 'SurroundingRectangle', 'ParametricFunction', 'FunctionGraph',
    'TracedPath', 'ValueTracker', 'Table'].map((n) => cls(n, 'manim')),
  ...['Create', 'Write', 'FadeIn', 'FadeOut', 'Transform', 'ReplacementTransform', 'TransformMatchingTex', 'GrowArrow',
    'GrowFromCenter', 'Indicate', 'Circumscribe', 'Flash', 'MoveAlongPath', 'Rotate', 'Uncreate', 'DrawBorderThenFill',
    'LaggedStart', 'AnimationGroup', 'Succession', 'Wait'].map((n) => cls(n, 'animation')),
  fn('always_redraw', 'manim : redessiner à chaque image'),
  ...['linear', 'smooth', 'there_and_back', 'rush_into', 'rush_from'].map((n) => fn(n, 'rate_func')),
  ...['UP', 'DOWN', 'LEFT', 'RIGHT', 'ORIGIN', 'UL', 'UR', 'DL', 'DR', 'IN', 'OUT', 'PI', 'TAU', 'DEGREES'].map((n) => cst(n, 'manim')),
  ...['WHITE', 'BLACK', 'GREY', 'GREY_A', 'GREY_B', 'GREY_C', 'GREY_D', 'BLUE', 'BLUE_A', 'BLUE_C', 'BLUE_E', 'RED', 'RED_C',
    'GREEN', 'GREEN_C', 'YELLOW', 'ORANGE', 'PURPLE', 'TEAL', 'GOLD', 'PINK', 'MAROON'].map((n) => cst(n, 'couleur')),
  fn('spring', 'CourseGen : ressort de a à b'), fn('label', 'CourseGen : texte'), fn('fr', 'CourseGen : nombre en français'),
  cst('np', 'numpy'), cst('math'),
]
const NUMPY = ['pi', 'e', 'sin', 'cos', 'tan', 'arcsin', 'arccos', 'arctan', 'arctan2', 'sqrt', 'exp', 'log', 'log10', 'abs', 'radians',
  'degrees', 'clip', 'linspace', 'arange', 'array', 'zeros', 'ones', 'sign', 'floor', 'ceil', 'hypot', 'interp', 'cumsum', 'mean']
  .map((n) => fn(n, 'numpy'))
const SCENE_SELF = ['play', 'wait', 'add', 'remove', 'clear', 'camera', 'renderer', 'next_section', 'add_foreground_mobject']
  .map((n) => fn(n, 'Scene'))
const MOBJECT_METHODS = ['animate', 'move_to', 'next_to', 'shift', 'scale', 'rotate', 'set_color', 'set_fill', 'set_stroke',
  'set_opacity', 'to_edge', 'to_corner', 'align_to', 'arrange', 'get_center', 'get_left', 'get_right', 'get_top', 'get_bottom',
  'get_start', 'get_end', 'add_updater', 'clear_updaters', 'become', 'copy', 'set_value', 'get_value', 'increment_value', 'c2p', 'p2c',
  'plot', 'get_graph_label', 'get_axis_labels', 'get_x_axis_label', 'get_y_axis_label', 'set_points_as_corners', 'put_start_and_end_on',
  'point_from_proportion', 'width', 'height'].map((n) => fn(n))

export function pythonCompletions(params: Names = () => []) {
  return (ctx: CompletionContext): CompletionResult | null => {
    const member = ctx.matchBefore(/(\w+)\.\w*$/)
    if (member) {
      const obj = member.text.slice(0, member.text.indexOf('.')), from = member.from + obj.length + 1
      const options = obj === 'np' ? NUMPY : obj === 'self' ? SCENE_SELF : obj === 'math' ? NUMPY.filter((c) => !['array', 'linspace', 'arange', 'zeros', 'ones', 'clip', 'interp', 'cumsum', 'mean', 'sign', 'abs', 'arctan2'].includes(c.label)) : MOBJECT_METHODS
      return { from, options, validFor: /^\w*$/ }
    }
    const word = ctx.matchBefore(/\w+/)
    if (!word && !ctx.explicit) return null
    const ps = params().map((n) => ({ label: n, detail: 'paramètre', type: 'variable', boost: 5 }))
    return { from: word ? word.from : ctx.pos, options: [...ps, ...MANIM_NAMES, ...PY_KEYWORDS], validFor: /^\w*$/ }
  }
}

// ------------------------------------------------------------------ simulations HTML/JS
const U_HELPERS: Completion[] = [
  { ...snip('arrow(${x1}, ${y1}, ${x2}, ${y2}, ${U.accent})', { label: 'arrow', detail: 'flèche', type: 'function' }) },
  { ...snip("text(${'texte'}, ${x}, ${y}, { ${size: 13} })", { label: 'text', detail: 'texte', type: 'function' }) },
  { ...snip('line([[${x1}, ${y1}], [${x2}, ${y2}]], ${U.ink})', { label: 'line', detail: 'ligne brisée', type: 'function' }) },
  { ...snip('graph({ x: ${x0}, y: ${y0}, w: ${w}, h: ${h} }, (x) => ${f(x)}, { x: [${xmin}, ${xmax}], yMax: ${ymax} })', { label: 'graph', detail: 'graphique de fn(x)', type: 'function' }) },
  { ...snip('spring(${x1}, ${y}, ${x2})', { label: 'spring', detail: 'ressort horizontal', type: 'function' }) },
  fn('fr', 'nombre en français'), fn('hueColor', 'couleur bleu-blanc-rouge'),
  cst('accent', 'couleur d\'accent'), cst('ink', 'couleur du texte'), cst('muted', 'couleur discrète'), cst('grid', 'couleur de grille'),
]
const CANVAS = ['beginPath', 'closePath', 'moveTo', 'lineTo', 'arc', 'arcTo', 'quadraticCurveTo', 'bezierCurveTo', 'rect', 'ellipse',
  'fill', 'stroke', 'fillRect', 'strokeRect', 'clearRect', 'fillText', 'strokeText', 'measureText', 'save', 'restore', 'translate',
  'rotate', 'scale', 'setLineDash', 'createLinearGradient', 'createRadialGradient', 'drawImage'].map((n) => fn(n, 'canvas'))
  .concat(['fillStyle', 'strokeStyle', 'lineWidth', 'lineCap', 'lineJoin', 'font', 'textAlign', 'textBaseline', 'globalAlpha']
    .map((n) => ({ label: n, detail: 'canvas', type: 'property' })))
const MATH = ['PI', 'E', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'atan2', 'sqrt', 'cbrt', 'exp', 'log', 'log10', 'abs', 'min',
  'max', 'round', 'floor', 'ceil', 'sign', 'hypot', 'pow', 'random'].map((n) => fn(n, 'Math'))
const JS_NAMES: Completion[] = [
  ...['const', 'let', 'function', 'return', 'if', 'else', 'for', 'of', 'while', 'new', 'true', 'false', 'null', 'undefined', 'this']
    .map(kw),
  cst('Math'), cst('U', 'outils de dessin CourseGen'), cst('window'), cst('document'),
  { ...snip('prepare(p) {\n\t${}\n\treturn {}\n},', { label: 'prepare', detail: 'modèle : calculs une fois', type: 'method' }) },
  { ...snip('draw(c, W, H, t, p, s, U) {\n\t${}\n},', { label: 'draw', detail: 'modèle : dessin à chaque image', type: 'method' }) },
  { ...snip("info(p, s) {\n\treturn [[${'Période'}, U.fr(${s.T}) + ' s']]\n},", { label: 'info', detail: 'modèle : valeurs affichées', type: 'method' }) },
]
const HTML_TAGS = ['div', 'span', 'p', 'h1', 'h2', 'h3', 'canvas', 'script', 'style', 'input', 'label', 'button', 'select', 'option',
  'table', 'tr', 'td', 'th', 'ul', 'li', 'strong', 'em', 'br', 'svg'].map((t) => ({ label: t, type: 'type' }))

export function simCompletions(params: Names = () => []) {
  return (ctx: CompletionContext): CompletionResult | null => {
    const tag = ctx.matchBefore(/<\/?\w*$/)
    if (tag) return { from: tag.from + (tag.text.startsWith('</') ? 2 : 1), options: HTML_TAGS, validFor: /^\w*$/ }
    const member = ctx.matchBefore(/(\w+)\.\w*$/)
    if (member) {
      const obj = member.text.slice(0, member.text.indexOf('.')), from = member.from + obj.length + 1
      const options = obj === 'U' ? U_HELPERS : obj === 'Math' ? MATH : ['c', 'ctx'].includes(obj) ? CANVAS
        : obj === 'p' ? params().map((n) => ({ label: n, detail: 'paramètre', type: 'variable' })) : null
      return options ? { from, options, validFor: /^\w*$/ } : null
    }
    const word = ctx.matchBefore(/\w+/)
    if (!word && !ctx.explicit) return null
    return { from: word ? word.from : ctx.pos, options: JS_NAMES, validFor: /^\w*$/ }
  }
}

/** Adds the words already in the document (local names, ids…) to a source's list, without duplicates. */
export function withDocumentWords(source: (ctx: CompletionContext) => CompletionResult | null) {
  return async (ctx: CompletionContext): Promise<CompletionResult | null> => {
    const mine = source(ctx)
    if (mine && /[.</]/.test(ctx.state.sliceDoc(mine.from - 1, mine.from))) return mine   // member or tag lists stay as they are
    const words = await completeAnyWord(ctx)
    if (!words) return mine
    if (!mine) return words
    const seen = new Set(mine.options.map((o) => o.label))
    return { ...mine, options: [...mine.options, ...words.options.filter((o) => !seen.has(o.label))] }
  }
}
