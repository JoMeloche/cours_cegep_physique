"""Built-in physics simulations: each one is a page model (JavaScript, for the interactive HTML page) and a
manim scene (Python, for the video), both driven by the same parameters.

A model is a JavaScript object literal { prepare(p), draw(c, W, H, t, p, cache, U), info(p, cache) } read by
sim_runtime.js. A manim scene is the body of `class Simulation(Scene)`; the parameter values are defined as
Python constants above it (see simulations.manim_script), so the scene reads them by name.
"""
from __future__ import annotations

from typing import Any


def rng(name: str, label: str, unit: str, lo: float, hi: float, default: float, step: float | None = None) -> dict[str, Any]:
    return {"name": name, "label": label, "type": "range", "unit": unit, "min": lo, "max": hi, "default": default,
            "step": step if step is not None else (hi - lo) / 200}


def choice(name: str, label: str, options: list[tuple[str, str]], default: str) -> dict[str, Any]:
    return {"name": name, "label": label, "type": "choice", "options": [{"value": v, "label": l} for v, l in options],
            "default": default}


def flag(name: str, label: str, default: bool = False) -> dict[str, Any]:
    return {"name": name, "label": label, "type": "bool", "default": default}


# Shared manim helpers, put once at the top of every script.
MANIM_HELPERS = r'''
def spring(a, b, coils=12, amp=0.18, color=GREY_B):
    """A zigzag spring from point a to point b (horizontal)."""
    a, b = np.array(a), np.array(b)
    L = b[0] - a[0] - 0.3
    pts = [a, a + RIGHT * 0.15]
    for i in range(1, coils * 2):
        pts.append(a + RIGHT * (0.15 + L * i / (coils * 2)) + UP * (amp if i % 2 else -amp))
    pts += [b - RIGHT * 0.15, b]
    return VMobject(color=color, stroke_width=3).set_points_as_corners(pts)


def label(text, size=26, color=WHITE):
    return Text(text, font_size=size, color=color)


def fr(x, d=3):
    s = f"{x:.{d}g}"
    return s.replace(".", ",")
'''


TEMPLATES: list[dict[str, Any]] = [
    # ------------------------------------------------------------------ MHS
    {
        "key": "mhs_ressort",
        "title": "Masse-ressort (MHS)",
        "topic": "Mouvement harmonique simple",
        "description": "Un bloc attaché à un ressort horizontal oscille sans frottement. Le graphique trace x(t) ; "
                       "la flèche montre la vitesse.",
        "params": [
            rng("m", "Masse m", "kg", 0.1, 5, 1, 0.05),
            rng("k", "Constante k", "N/m", 1, 200, 20, 1),
            rng("A", "Amplitude A", "cm", 1, 20, 10, 0.5),
            rng("phi", "Constante de phase φ", "°", 0, 360, 0, 5),
            flag("vecteurs", "Afficher v et a", True),
        ],
        "js": r"""{
  prepare(p) { const w = Math.sqrt(p.k / p.m); return { w, T: 2 * Math.PI / w } },
  draw(c, W, H, t, p, s, U) {
    const A = p.A / 100, ph = p.phi * Math.PI / 180, x = A * Math.cos(s.w * t + ph), v = -A * s.w * Math.sin(s.w * t + ph)
    const yb = H * 0.28, x0 = W * 0.5, sc = (W * 0.3) / 0.2, wall = W * 0.08
    c.fillStyle = '#cbd5e1'; c.fillRect(wall - 14, yb - 50, 14, 100)
    U.line([[wall, yb + 32], [W - 20, yb + 32]], '#94a3b8', 2)
    U.line([[x0, yb - 48], [x0, yb + 40]], U.muted, 1, [5, 5]); U.text('x = 0', x0, yb + 54, { align: 'center', color: U.muted, size: 12 })
    const bx = x0 + x * sc
    U.spring(wall, yb, bx - 28, 14, 12)
    c.fillStyle = U.accent; c.fillRect(bx - 28, yb - 28, 56, 56)
    U.text(U.fr(p.m) + ' kg', bx, yb + 5, { align: 'center', color: '#fff', bold: true, size: 12 })
    if (p.vecteurs) {
      const vmax = A * s.w, amax = A * s.w * s.w, a = -s.w * s.w * x
      U.arrow(bx, yb - 40, bx + (v / vmax) * 70, yb - 40, '#16a34a'); U.text('v', bx + (v / vmax) * 70 + (v > 0 ? 6 : -14), yb - 36, { color: '#16a34a', bold: true })
      U.arrow(bx, yb - 62, bx + (a / amax) * 70, yb - 62, '#dc2626'); U.text('a', bx + (a / amax) * 70 + (a > 0 ? 6 : -14), yb - 58, { color: '#dc2626', bold: true })
    }
    const span = Math.max(3 * s.T, 2), t0 = Math.max(0, t - span)
    const g = U.graph({ x: 40, y: H * 0.56, w: W - 60, h: H * 0.38 }, (u) => (u <= t ? 100 * A * Math.cos(s.w * u + ph) : null),
      { x: [t0, t0 + span], yMax: p.A * 1.25, label: 'x (cm)', xlabel: 't (s)' })
    c.fillStyle = U.accent; c.beginPath(); c.arc(g.X(t), g.Y(100 * x), 4, 0, 7); c.fill()
  },
  info(p, s) {
    const A = p.A / 100
    return [['ω', U.fr(s.w) + ' rad/s'], ['T', U.fr(s.T) + ' s'], ['f', U.fr(1 / s.T) + ' Hz'],
            ['v max', U.fr(A * s.w) + ' m/s'], ['a max', U.fr(A * s.w * s.w) + ' m/s²'], ['E', U.fr(0.5 * p.k * A * A) + ' J']]
  },
}""",
        "manim": r'''
    def construct(self):
        w = np.sqrt(k / m)
        T = 2 * np.pi / w
        ph = np.radians(phi)
        amp = A / 100
        duration = float(np.clip(3 * T, 4, 20))
        t = ValueTracker(0)
        sc = 3.0 / 0.2                                   # 20 cm -> 3 units
        x = lambda: amp * np.cos(w * t.get_value() + ph)
        y0 = 1.6
        wall = Rectangle(width=0.25, height=1.6, fill_opacity=1, color=GREY_C).move_to(LEFT * 6 + UP * y0)
        floor = Line(LEFT * 6 + UP * (y0 - 0.5), RIGHT * 6.5 + UP * (y0 - 0.5), color=GREY_B)
        eq = DashedLine(UP * (y0 + 0.8), UP * (y0 - 0.6), color=GREY_B)
        block = always_redraw(lambda: Square(0.9, fill_opacity=0.9, color=BLUE).move_to(RIGHT * x() * sc + UP * y0))
        spr = always_redraw(lambda: spring(LEFT * 5.87 + UP * y0, block.get_left()))
        axes = Axes(x_range=[0, duration, T], y_range=[-A * 1.2, A * 1.2, A / 2], x_length=11, y_length=2.6,
                    tips=False).shift(DOWN * 1.9)
        names = VGroup(label("x (cm)", 22).next_to(axes, UP, buff=0.1).align_to(axes, LEFT),
                       label("t (s)", 22).next_to(axes, RIGHT, buff=0.15))
        curve = always_redraw(lambda: axes.plot(lambda s: A * np.cos(w * s + ph),
                                                x_range=[0, max(t.get_value(), 1e-3)], color=YELLOW))
        dot = always_redraw(lambda: Dot(axes.c2p(t.get_value(), 100 * x()), color=YELLOW))
        title = label(f"m = {fr(m)} kg   k = {fr(k)} N/m   A = {fr(A)} cm   T = {fr(T)} s", 24).to_edge(UP)
        self.add(title, wall, floor, eq, spr, block, axes, names, curve, dot)
        self.play(t.animate.set_value(duration), run_time=duration, rate_func=linear)
''',
    },
    {
        "key": "pendule",
        "title": "Pendule simple",
        "topic": "Mouvement harmonique simple",
        "description": "Pendule simple sans frottement, résolu exactement (même aux grands angles). On compare "
                       "la période à celle des petits angles.",
        "params": [
            rng("L", "Longueur L", "m", 0.1, 3, 1, 0.05),
            rng("g", "Gravité g", "m/s²", 1, 25, 9.81, 0.01),
            rng("theta0", "Angle initial θ₀", "°", 1, 170, 15, 1),
        ],
        "js": r"""{
  resetOnChange: true,
  prepare(p) {
    // RK4 sur une période complète, puis on lit la table (le mouvement est périodique)
    const th0 = p.theta0 * Math.PI / 180, dt = 0.0005
    let th = th0, om = 0, t = 0, tab = [[0, th0]], crossed = 0
    const f = (a) => -(p.g / p.L) * Math.sin(a)
    while (t < 200) {
      const k1 = om, l1 = f(th), k2 = om + l1 * dt / 2, l2 = f(th + k1 * dt / 2)
      const k3 = om + l2 * dt / 2, l3 = f(th + k2 * dt / 2), k4 = om + l3 * dt, l4 = f(th + k3 * dt)
      const prev = om
      th += (k1 + 2 * k2 + 2 * k3 + k4) * dt / 6; om += (l1 + 2 * l2 + 2 * l3 + l4) * dt / 6; t += dt
      tab.push([t, th])
      if (prev > 0 && om <= 0) { crossed = t; break }   // retour à θ₀ : une période complète
    }
    return { T: crossed || 2 * Math.PI * Math.sqrt(p.L / p.g), tab, dt, T0: 2 * Math.PI * Math.sqrt(p.L / p.g) }
  },
  draw(c, W, H, t, p, s, U) {
    const u = t % s.T, i = Math.min(s.tab.length - 1, Math.round(u / s.dt)), th = s.tab[i][1]
    const ox = W * 0.3, oy = H * 0.1, Lpx = H * 0.7 * Math.min(1, p.L / 3) + H * 0.1
    U.line([[ox - 60, oy], [ox + 60, oy]], '#94a3b8', 4)
    U.line([[ox, oy], [ox, oy + Lpx + 20]], U.muted, 1, [5, 5])
    const bx = ox + Lpx * Math.sin(th), by = oy + Lpx * Math.cos(th)
    U.line([[ox, oy], [bx, by]], U.ink, 2)
    c.fillStyle = U.accent; c.beginPath(); c.arc(bx, by, 14, 0, 7); c.fill()
    U.text('θ = ' + U.fr(th * 180 / Math.PI, 3) + '°', ox + 12, oy + 40, { color: U.muted })
    const span = 2 * s.T, t0 = Math.max(0, t - span), at = (v) => s.tab[Math.min(s.tab.length - 1, Math.round((v % s.T) / s.dt))][1] * 180 / Math.PI
    U.graph({ x: W * 0.58, y: H * 0.12, w: W * 0.38, h: H * 0.5 }, (v) => (v <= t ? at(v) : null),
      { x: [t0, t0 + span], yMax: p.theta0 * 1.2, label: 'θ (°)', xlabel: 't (s)' })
  },
  info(p, s) {
    return [['T (exacte)', U.fr(s.T, 4) + ' s'], ['T petits angles', U.fr(s.T0, 4) + ' s'],
            ['Écart', U.fr(100 * (s.T - s.T0) / s.T0, 2) + ' %']]
  },
}""",
        "manim": r'''
    def construct(self):
        th0 = np.radians(theta0)
        w = np.sqrt(g / L)
        T = 2 * np.pi / w
        duration = float(np.clip(3 * T, 4, 20))
        # numerical solution (RK4), exact even at large angles
        dt = 1 / 600
        ts, ths, th, om = [0.0], [th0], th0, 0.0
        f = lambda a: -(g / L) * np.sin(a)
        for i in range(int(duration / dt) + 2):
            k1, l1 = om, f(th)
            k2, l2 = om + l1 * dt / 2, f(th + k1 * dt / 2)
            k3, l3 = om + l2 * dt / 2, f(th + k2 * dt / 2)
            k4, l4 = om + l3 * dt, f(th + k3 * dt)
            th += (k1 + 2 * k2 + 2 * k3 + k4) * dt / 6
            om += (l1 + 2 * l2 + 2 * l3 + l4) * dt / 6
            ts.append((i + 1) * dt)
            ths.append(th)
        angle = lambda s: float(np.interp(s, ts, ths))
        t = ValueTracker(0)
        pivot = UP * 3 + LEFT * 3
        Lu = 1.5 + 3.5 * min(1, L / 3)
        bob = always_redraw(lambda: Dot(pivot + Lu * np.array([np.sin(angle(t.get_value())), -np.cos(angle(t.get_value())), 0]),
                                        radius=0.22, color=BLUE))
        rod = always_redraw(lambda: Line(pivot, bob.get_center(), color=WHITE))
        support = Line(pivot + LEFT, pivot + RIGHT, stroke_width=8, color=GREY_B)
        vertical = DashedLine(pivot, pivot + DOWN * (Lu + 0.4), color=GREY_B)
        axes = Axes(x_range=[0, duration, T], y_range=[-theta0 * 1.2, theta0 * 1.2, max(1, round(theta0 / 2))],
                    x_length=5.5, y_length=3.4, tips=False).to_edge(RIGHT, buff=1.1).shift(DOWN * 0.3)
        names = VGroup(label("θ (°)", 22).next_to(axes, UP, buff=0.1).align_to(axes, LEFT),
                       label("t (s)", 22).next_to(axes, RIGHT, buff=0.1))
        curve = always_redraw(lambda: axes.plot(lambda s: np.degrees(angle(s)), x_range=[0, max(t.get_value(), 1e-3), 0.02], color=YELLOW))
        title = label(f"L = {fr(L)} m   g = {fr(g)} m/s²   θ₀ = {fr(theta0)}°", 24).to_edge(UP)
        self.add(title, support, vertical, rod, bob, axes, names, curve)
        self.play(t.animate.set_value(duration), run_time=duration, rate_func=linear)
''',
    },
    # ------------------------------------------------------------------ Ondes
    {
        "key": "onde_progressive",
        "title": "Onde progressive sinusoïdale",
        "topic": "Ondes progressives",
        "description": "y(x, t) = A sin(kx ∓ ωt) sur une corde. Une particule de la corde (en orange) monte et "
                       "descend sur place pendant que l'onde avance.",
        "params": [
            rng("A", "Amplitude A", "cm", 0.5, 5, 2, 0.1),
            rng("lam", "Longueur d'onde λ", "m", 0.2, 4, 1.5, 0.05),
            rng("f", "Fréquence f", "Hz", 0.1, 3, 0.5, 0.05),
            choice("sens", "Sens de propagation", [("+", "vers +x"), ("-", "vers −x")], "+"),
            flag("crete", "Suivre une crête", True),
        ],
        "js": r"""{
  prepare(p) { return { k: 2 * Math.PI / p.lam, w: 2 * Math.PI * p.f, s: p.sens === '-' ? -1 : 1 } },
  draw(c, W, H, t, p, q, U) {
    const Lx = 4, mid = H * 0.5, sx = (W - 80) / Lx, sy = (H * 0.32) / 5
    const y = (x) => p.A * Math.sin(q.k * x - q.s * q.w * t)
    U.line([[40, mid], [W - 40, mid]], U.grid, 1)
    for (let m = 0; m <= Lx; m += 0.5) U.text(U.fr(m) + ' m', 40 + m * sx, mid + H * 0.4, { align: 'center', color: U.muted, size: 11 })
    const pts = []; for (let i = 0; i <= 400; i++) { const x = Lx * i / 400; pts.push([40 + x * sx, mid - y(x) * sy]) }
    U.line(pts, U.accent, 3)
    const xp = 1, yp = y(xp), vy = -q.s * q.w * p.A * Math.cos(q.k * xp - q.s * q.w * t)
    U.line([[40 + xp * sx, mid - p.A * sy - 8], [40 + xp * sx, mid + p.A * sy + 8]], '#f59e0b', 1, [3, 4])
    c.fillStyle = '#f59e0b'; c.beginPath(); c.arc(40 + xp * sx, mid - yp * sy, 7, 0, 7); c.fill()
    U.arrow(40 + xp * sx + 14, mid - yp * sy, 40 + xp * sx + 14, mid - yp * sy - (vy / (q.w * p.A)) * 40, '#16a34a')
    if (p.crete) {   // position d'une crête : kx - sωt = π/2 (mod 2π)
      let xc = ((Math.PI / 2 + q.s * q.w * t) / q.k) % p.lam; if (xc < 0) xc += p.lam
      for (; xc <= Lx; xc += p.lam) { c.fillStyle = '#dc2626'; c.beginPath(); c.arc(40 + xc * sx, mid - p.A * sy - 12, 4, 0, 7); c.fill() }
      U.arrow(W / 2 - 40 * q.s, 30, W / 2 + 40 * q.s, 30, '#dc2626'); U.text('v = ' + U.fr(p.lam * p.f) + ' m/s', W / 2, 52, { align: 'center', color: '#dc2626' })
    }
    const x1 = 40 + (Lx - p.lam) / 2 * sx, x2 = x1 + p.lam * sx
    if (p.lam <= Lx) { U.line([[x1, mid + p.A * sy + 30], [x2, mid + p.A * sy + 30]], U.ink, 1); U.text('λ', (x1 + x2) / 2, mid + p.A * sy + 46, { align: 'center' }) }
  },
  info(p, q) {
    return [['v = λf', U.fr(p.lam * p.f) + ' m/s'], ['T', U.fr(1 / p.f) + ' s'], ['k', U.fr(q.k) + ' rad/m'], ['ω', U.fr(q.w) + ' rad/s'],
            ['y(x, t)', U.fr(p.A / 100) + ' sin(' + U.fr(q.k) + 'x ' + (q.s > 0 ? '−' : '+') + ' ' + U.fr(q.w) + 't) m']]
  },
}""",
        "manim": r'''
    def construct(self):
        kk = 2 * np.pi / lam
        w = 2 * np.pi * f
        s = -1 if sens == "-" else 1
        duration = float(np.clip(3 / f, 4, 20))
        t = ValueTracker(0)
        axes = Axes(x_range=[0, 4, 0.5], y_range=[-A * 1.4, A * 1.4, A], x_length=12, y_length=4, tips=False)
        names = VGroup(label("y (cm)", 22).next_to(axes, UP, buff=0.1).align_to(axes, LEFT),
                       label("x (m)", 22).next_to(axes, RIGHT, buff=0.1))
        wave = always_redraw(lambda: axes.plot(lambda x: A * np.sin(kk * x - s * w * t.get_value()), x_range=[0, 4, 0.01], color=BLUE))
        particle = always_redraw(lambda: Dot(axes.c2p(1, A * np.sin(kk - s * w * t.get_value())), color=ORANGE, radius=0.12))
        title = label(f"A = {fr(A)} cm   λ = {fr(lam)} m   f = {fr(f)} Hz   v = {fr(lam * f)} m/s", 24).to_edge(UP)
        self.add(title, axes, names, wave, particle)
        self.play(t.animate.set_value(duration), run_time=duration, rate_func=linear)
''',
    },
    {
        "key": "onde_stationnaire",
        "title": "Onde stationnaire (corde ou tuyau)",
        "topic": "Ondes stationnaires",
        "description": "Mode n d'une corde fixée aux deux bouts ou d'un tuyau. Les nœuds (N) et les ventres (V) "
                       "sont indiqués. L'animation est ralentie.",
        "params": [
            choice("milieu", "Système", [("corde", "Corde fixe-fixe"), ("ouvert", "Tuyau ouvert-ouvert"),
                                          ("ferme", "Tuyau ouvert-fermé")], "corde"),
            rng("n", "Mode n", "", 1, 7, 3, 1),
            rng("L", "Longueur L", "m", 0.2, 3, 1, 0.05),
            rng("v", "Vitesse de l'onde v", "m/s", 10, 500, 340, 1),
            flag("composantes", "Montrer les deux ondes qui se superposent", False),
        ],
        "js": r"""{
  prepare(p) {
    const n = Math.round(p.n), closed = p.milieu === 'ferme'
    const lam = closed ? 4 * p.L / (2 * n - 1) : 2 * p.L / n
    return { n, closed, lam, f: p.v / lam, k: 2 * Math.PI / lam }
  },
  draw(c, W, H, t, p, s, U) {
    const x0 = 50, x1 = W - 50, mid = H * 0.5, amp = H * 0.25, ph = 2 * Math.PI * 0.5 * t, pipe = p.milieu !== 'corde'
    // corde : y = sin(kx) ; tuyau (déplacement) : ventre à une extrémité ouverte -> cos(kx)
    const shape = (u) => (pipe ? Math.cos(s.k * u) : Math.sin(s.k * u))
    const X = (u) => x0 + (u / p.L) * (x1 - x0)
    if (pipe) {
      c.fillStyle = '#f1f5f9'; c.fillRect(x0, mid - amp - 14, x1 - x0, 2 * amp + 28)
      U.line([[x0, mid - amp - 14], [x1, mid - amp - 14]], U.muted, 3); U.line([[x0, mid + amp + 14], [x1, mid + amp + 14]], U.muted, 3)
      if (s.closed) U.line([[x1, mid - amp - 14], [x1, mid + amp + 14]], U.ink, 6)
    } else {
      c.fillStyle = '#94a3b8'; c.fillRect(x0 - 10, mid - 40, 10, 80); c.fillRect(x1, mid - 40, 10, 80)
    }
    const env = (sign) => { const pts = []; for (let i = 0; i <= 300; i++) { const u = p.L * i / 300; pts.push([X(u), mid - sign * amp * shape(u)]) } return pts }
    U.line(env(1), U.grid, 1.5, [6, 5]); U.line(env(-1), U.grid, 1.5, [6, 5])
    if (p.composantes) {
      const a = [], b = []
      for (let i = 0; i <= 300; i++) { const u = p.L * i / 300; a.push([X(u), mid - amp / 2 * Math.sin(s.k * u - ph + (pipe ? Math.PI / 2 : 0))]); b.push([X(u), mid - amp / 2 * Math.sin(s.k * u + ph + (pipe ? Math.PI / 2 : 0))]) }
      U.line(a, '#f59e0b', 1.5); U.line(b, '#16a34a', 1.5)
    }
    const pts = []; for (let i = 0; i <= 300; i++) { const u = p.L * i / 300; pts.push([X(u), mid - amp * shape(u) * Math.cos(ph)]) }
    U.line(pts, U.accent, 3)
    for (let u = 0; u <= p.L + 1e-9; u += s.lam / 4) {
      const node = Math.abs(shape(u)) < 1e-6
      U.text(node ? 'N' : 'V', X(u), mid + amp + 40, { align: 'center', bold: true, color: node ? '#dc2626' : '#16a34a' })
    }
    U.text(pipe ? 'Déplacement des molécules d\'air' : 'Corde', x0, 26, { color: U.muted })
  },
  info(p, s) {
    return [['λₙ', U.fr(s.lam) + ' m'], ['fₙ', U.fr(s.f) + ' Hz'], ['f₁ (fondamentale)', U.fr(s.closed ? p.v / (4 * p.L) : p.v / (2 * p.L)) + ' Hz'],
            ['Formule', s.closed ? 'fₙ = (2n − 1) v / 4L' : 'fₙ = n v / 2L']]
  },
}""",
        "manim": r'''
    def construct(self):
        nn = int(round(n))
        closed = milieu == "ferme"
        pipe = milieu != "corde"
        lam = 4 * L / (2 * nn - 1) if closed else 2 * L / nn
        kk = 2 * np.pi / lam
        shape = (lambda x: np.cos(kk * x)) if pipe else (lambda x: np.sin(kk * x))
        duration = 8
        t = ValueTracker(0)
        axes = Axes(x_range=[0, L, L / 4], y_range=[-1.3, 1.3, 1], x_length=11, y_length=4, tips=False,
                    axis_config={"include_ticks": False})
        upper = DashedVMobject(axes.plot(shape, x_range=[0, L, L / 300], color=GREY_B))
        lower = DashedVMobject(axes.plot(lambda x: -shape(x), x_range=[0, L, L / 300], color=GREY_B))
        wave = always_redraw(lambda: axes.plot(lambda x: shape(x) * np.cos(np.pi * t.get_value()), x_range=[0, L, L / 300], color=BLUE))
        marks = VGroup()
        u = 0.0
        while u <= L + 1e-9:
            node = abs(shape(u)) < 1e-6
            marks.add(label("N" if node else "V", 26, RED if node else GREEN).next_to(axes.c2p(u, -1.3), DOWN))
            u += lam / 4
        what = {"corde": "Corde fixe-fixe", "ouvert": "Tuyau ouvert-ouvert", "ferme": "Tuyau ouvert-fermé"}[milieu]
        title = label(f"{what}   mode n = {nn}   λ = {fr(lam)} m   f = {fr(v / lam)} Hz", 24).to_edge(UP)
        self.add(title, axes, upper, lower, marks, wave)
        self.play(t.animate.set_value(duration), run_time=duration, rate_func=linear)
''',
    },
    {
        "key": "battements",
        "title": "Battements",
        "topic": "Battements",
        "description": "Deux ondes de fréquences voisines s'additionnent : l'amplitude de la somme varie à la "
                       "fréquence de battement |f₁ − f₂|.",
        "params": [
            rng("f1", "Fréquence f₁", "Hz", 1, 20, 10, 0.1),
            rng("f2", "Fréquence f₂", "Hz", 1, 20, 11, 0.1),
            rng("fen", "Fenêtre de temps", "s", 0.5, 5, 2, 0.1),
        ],
        "js": r"""{
  draw(c, W, H, t, p, s, U) {
    const span = p.fen, t0 = t, gh = (H - 60) / 3
    const y1 = (u) => Math.cos(2 * Math.PI * p.f1 * u), y2 = (u) => Math.cos(2 * Math.PI * p.f2 * u)
    U.graph({ x: 40, y: 10, w: W - 60, h: gh - 10 }, y1, { x: [t0, t0 + span], yMax: 1.3, label: 'y₁ (f₁ = ' + U.fr(p.f1) + ' Hz)', color: '#f59e0b' })
    U.graph({ x: 40, y: 10 + gh, w: W - 60, h: gh - 10 }, y2, { x: [t0, t0 + span], yMax: 1.3, label: 'y₂ (f₂ = ' + U.fr(p.f2) + ' Hz)', color: '#16a34a' })
    const box = { x: 40, y: 10 + 2 * gh, w: W - 60, h: gh + 20 }, dfm = Math.abs(p.f1 - p.f2) / 2
    const env = (u) => 2 * Math.abs(Math.cos(2 * Math.PI * dfm * u))
    U.graph(box, (u) => y1(u) + y2(u), { x: [t0, t0 + span], yMax: 2.4, label: 'y₁ + y₂', xlabel: 't (s)' })
    U.graph(box, env, { x: [t0, t0 + span], yMax: 2.4, noAxes: true, color: '#dc2626', width: 1.5, dash: [6, 4] })
    U.graph(box, (u) => -env(u), { x: [t0, t0 + span], yMax: 2.4, noAxes: true, color: '#dc2626', width: 1.5, dash: [6, 4] })
  },
  info(p) {
    const fb = Math.abs(p.f1 - p.f2)
    return [['f battement = |f₁ − f₂|', U.fr(fb) + ' Hz'], ['T battement', fb ? U.fr(1 / fb) + ' s' : '∞'], ['f moyenne', U.fr((p.f1 + p.f2) / 2) + ' Hz']]
  },
}""",
        "manim": r'''
    def construct(self):
        duration = 8
        t = ValueTracker(0)
        def axes_at(y):
            return Axes(x_range=[0, fen, fen / 4], y_range=[-2.3, 2.3, 1], x_length=10, y_length=1.8, tips=False).shift(UP * y + RIGHT * 1.2)
        a1, a2, a3 = axes_at(2), axes_at(0), axes_at(-2.3)
        y1 = lambda s: np.cos(2 * np.pi * f1 * s)
        y2 = lambda s: np.cos(2 * np.pi * f2 * s)
        def window(ax, fn, color):
            return always_redraw(lambda: ax.plot(lambda u: fn(u + t.get_value()), x_range=[0, fen, fen / 600], color=color))
        dfm = abs(f1 - f2) / 2
        env = lambda s: 2 * abs(np.cos(2 * np.pi * dfm * s))
        c1, c2 = window(a1, y1, ORANGE), window(a2, y2, GREEN)
        c3 = window(a3, lambda s: y1(s) + y2(s), BLUE)
        e1 = window(a3, env, RED)
        e2 = window(a3, lambda s: -env(s), RED)
        names = VGroup(label(f"f₁ = {fr(f1)} Hz", 22).next_to(a1, LEFT, buff=0.1),
                       label(f"f₂ = {fr(f2)} Hz", 22).next_to(a2, LEFT, buff=0.1),
                       label("somme", 22).next_to(a3, LEFT, buff=0.1))
        title = label(f"Battements : f_bat = |f₁ − f₂| = {fr(abs(f1 - f2))} Hz", 26).to_edge(UP)
        self.add(title, a1, a2, a3, names, c1, c2, c3, e1, e2)
        self.play(t.animate.set_value(duration / 4), run_time=duration, rate_func=linear)
''',
    },
    {
        "key": "doppler",
        "title": "Effet Doppler et mur du son",
        "topic": "Effet Doppler",
        "description": "Une source en mouvement émet des fronts d'onde circulaires. Devant elle, les fronts se "
                       "rapprochent (fréquence plus haute) ; derrière, ils s'éloignent. Au-delà de la vitesse du "
                       "son, on voit le cône de Mach.",
        "params": [
            rng("vs", "Vitesse de la source", "m/s", 0, 600, 120, 5),
            rng("v", "Vitesse du son", "m/s", 100, 500, 340, 1),
            rng("f0", "Fréquence émise f", "Hz", 50, 2000, 440, 10),
            rng("fvis", "Fronts émis par seconde (affichage)", "", 1, 12, 5, 1),
        ],
        "js": r"""{
  draw(c, W, H, t, p, s, U) {
    const world = 1200, sc = (W - 20) / world, cy = H * 0.5
    const cross = p.vs > 0 ? world * 0.8 / p.vs : 1e9, start = world * 0.1
    const tl = p.vs > 0 ? t % cross : t
    const xs = (u) => (p.vs > 0 ? start + p.vs * u : world / 2)
    const Te = 1 / p.fvis
    c.save(); c.lineWidth = 1.5
    for (let k = 0; k * Te <= tl; k++) {
      const te = k * Te, r = p.v * (tl - te)
      if (r * sc > W * 1.5) continue
      c.strokeStyle = U.accent; c.globalAlpha = Math.max(0.15, 1 - r / world)
      c.beginPath(); c.arc(10 + xs(te) * sc, cy, r * sc, 0, 7); c.stroke()
    }
    c.restore()
    const sx = 10 + xs(tl) * sc
    c.fillStyle = U.ink; c.beginPath(); c.arc(sx, cy, 8, 0, 7); c.fill()
    if (p.vs > 0) U.arrow(sx, cy, sx + 40, cy, '#16a34a')
    if (p.vs > p.v) {
      const a = Math.asin(p.v / p.vs), Lc = Math.min(sx - 10, W)
      U.line([[sx, cy], [sx - Lc, cy - Lc * Math.tan(a)]], '#dc2626', 2, [6, 4]); U.line([[sx, cy], [sx - Lc, cy + Lc * Math.tan(a)]], '#dc2626', 2, [6, 4])
      U.text('Cône de Mach : sin θ = v / vₛ', 14, 24, { color: '#dc2626', bold: true })
    }
    // observateurs
    const ob = [[W - 30, 'Devant'], [30, 'Derrière']]
    for (const [x, n] of ob) { c.fillStyle = '#f59e0b'; c.fillRect(x - 6, cy + 30, 12, 12); U.text(n, x, cy + 58, { align: 'center', size: 12, color: U.muted }) }
  },
  info(p) {
    const devant = p.vs < p.v ? U.fr(p.f0 * p.v / (p.v - p.vs)) + ' Hz' : '— (bang au passage du cône)'
    return [['Devant : f′ = f v / (v − vₛ)', devant], ['Derrière : f′ = f v / (v + vₛ)', U.fr(p.f0 * p.v / (p.v + p.vs)) + ' Hz'],
            ['Nombre de Mach', U.fr(p.vs / p.v)]]
  },
}""",
        "manim": r'''
    def construct(self):
        duration = 8
        world = 1200.0
        sc = 13.0 / world
        start = -6.0
        Te = 1 / fvis
        t = ValueTracker(0)
        xs = lambda u: start + vs * u * sc if vs > 0 else 0.0
        def fronts():
            g = VGroup()
            now = t.get_value()
            kk = 0
            while kk * Te <= now:
                te = kk * Te
                r = v * (now - te) * sc
                if 0 < r < 16:
                    g.add(Circle(radius=r, color=BLUE, stroke_width=2, stroke_opacity=max(0.2, 1 - r / 13)).move_to(RIGHT * xs(te)))
                kk += 1
            return g
        waves = always_redraw(fronts)
        source = always_redraw(lambda: Dot(RIGHT * xs(t.get_value()), color=WHITE, radius=0.12))
        devant = fr(f0 * v / (v - vs)) + " Hz" if vs < v else "bang"
        title = label(f"vₛ = {fr(vs)} m/s   v = {fr(v)} m/s   devant : {devant}   derrière : {fr(f0 * v / (v + vs))} Hz", 24).to_edge(UP)
        self.add(waves, source, title)
        self.play(t.animate.set_value(min(duration, 12 / max(vs * sc, 1e-9)) if vs > 0 else duration), run_time=duration, rate_func=linear)
''',
    },
    {
        "key": "interference",
        "title": "Interférence de deux sources",
        "topic": "Interférence",
        "description": "Deux sources en phase (ou déphasées) émettent la même longueur d'onde. On voit les "
                       "lignes nodales (interférence destructive) et les zones constructives.",
        "params": [
            rng("lam", "Longueur d'onde λ", "m", 0.2, 2, 0.6, 0.02),
            rng("d", "Distance entre les sources d", "m", 0.2, 5, 1.8, 0.05),
            rng("dphi", "Déphasage des sources", "°", 0, 360, 0, 5),
            flag("moyenne", "Afficher l'intensité moyenne", False),
        ],
        "js": r"""{
  prepare(p) {
    const off = document.createElement('canvas'); off.width = 200; off.height = 120
    return { off, ctx: off.getContext('2d'), img: off.getContext('2d').createImageData(200, 120) }
  },
  draw(c, W, H, t, p, s, U) {
    const k = 2 * Math.PI / p.lam, w = 2 * Math.PI * 0.8, dp = p.dphi * Math.PI / 180
    const Lx = 10, Ly = 6, nx = 200, ny = 120, d = s.img.data
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      const x = (i / nx) * Lx, y = (j / ny - 0.5) * Ly
      const r1 = Math.hypot(x, y - p.d / 2), r2 = Math.hypot(x, y + p.d / 2)
      let v
      if (p.moyenne) { const a = 2 * Math.cos((k * (r1 - r2) - dp) / 2); v = (a * a) / 4 } else v = (Math.cos(k * r1 - w * t) + Math.cos(k * r2 - w * t + dp)) / 2
      const [R, G, B] = p.moyenne ? [255 - 200 * v, 255 - 180 * v, 255] : U.hueColor(v)
      const o = 4 * (j * nx + i); d[o] = R; d[o + 1] = G; d[o + 2] = B; d[o + 3] = 255
    }
    s.ctx.putImageData(s.img, 0, 0)
    c.imageSmoothingEnabled = true; c.drawImage(s.off, 0, 0, W, H)
    const Y = (y) => H * (0.5 + y / Ly)
    for (const y of [-p.d / 2, p.d / 2]) { c.fillStyle = U.ink; c.beginPath(); c.arc(4, Y(y), 6, 0, 7); c.fill() }
  },
  info(p) {
    return [['Différence de marche, maximums', 'Δr = mλ (sources en phase)'], ['Minimums', 'Δr = (m + ½)λ'], ['d / λ', U.fr(p.d / p.lam)],
            ['Nombre de lignes nodales', String(2 * Math.floor(p.d / p.lam + 0.5))]]
  },
}""",
        "manim": r'''
    def construct(self):
        kk = 2 * np.pi / lam
        dp = np.radians(dphi)
        duration = 6
        t = ValueTracker(0)
        sc = 6.0 / 6.0
        def field():
            g = VGroup()
            now = t.get_value()
            for src, phase in ((d / 2, 0.0), (-d / 2, dp)):
                r0 = ((now * 0.8 * lam - phase / kk) % lam)
                r = r0
                while r < 11:
                    if r > 0:
                        g.add(Circle(radius=r * sc, color=BLUE if src > 0 else ORANGE, stroke_width=2, stroke_opacity=0.7)
                              .move_to(LEFT * 6 + UP * src * sc))
                    r += lam
            return g
        waves = always_redraw(field)
        sources = VGroup(Dot(LEFT * 6 + UP * d / 2 * sc), Dot(LEFT * 6 + DOWN * d / 2 * sc))
        title = label(f"λ = {fr(lam)} m   d = {fr(d)} m   déphasage = {fr(dphi)}°", 24).to_edge(UP)
        self.add(waves, sources, title)
        self.play(t.animate.set_value(duration), run_time=duration, rate_func=linear)
''',
    },
    # ------------------------------------------------------------------ Mécanique
    {
        "key": "projectile",
        "title": "Mouvement d'un projectile",
        "topic": "Cinématique 2D",
        "description": "Un projectile lancé avec une vitesse v₀ et un angle θ. Les composantes de la vitesse sont "
                       "dessinées : vₓ reste constante, v_y varie.",
        "params": [
            rng("v0", "Vitesse initiale v₀", "m/s", 1, 50, 20, 0.5),
            rng("angle", "Angle θ", "°", 0, 90, 45, 1),
            rng("h0", "Hauteur initiale", "m", 0, 50, 0, 0.5),
            rng("g", "Gravité g", "m/s²", 1, 25, 9.81, 0.01),
            flag("composantes", "Afficher vₓ et v_y", True),
        ],
        "js": r"""{
  resetOnChange: true,
  prepare(p) {
    const a = p.angle * Math.PI / 180, vx = p.v0 * Math.cos(a), vy = p.v0 * Math.sin(a)
    const tf = (vy + Math.sqrt(vy * vy + 2 * p.g * p.h0)) / p.g
    return { vx, vy, tf, R: vx * tf, hmax: p.h0 + vy * vy / (2 * p.g) }
  },
  draw(c, W, H, t, p, s, U) {
    const u = Math.min(t % (s.tf + 1), s.tf)
    const span = Math.max(s.R, s.hmax * 1.6, 1) * 1.1, sc = Math.min((W - 60) / span, (H - 60) / (s.hmax * 1.15 || 1))
    const X = (x) => 30 + x * sc, Y = (y) => H - 30 - y * sc
    U.line([[0, Y(0)], [W, Y(0)]], '#94a3b8', 2)
    if (p.h0 > 0) { c.fillStyle = '#e2e8f0'; c.fillRect(0, Y(p.h0), 30, p.h0 * sc) }
    const path = []; for (let i = 0; i <= 200; i++) { const q = s.tf * i / 200; path.push([X(s.vx * q), Y(p.h0 + s.vy * q - p.g * q * q / 2)]) }
    U.line(path, U.grid, 2, [6, 5])
    const x = s.vx * u, y = p.h0 + s.vy * u - p.g * u * u / 2, vy = s.vy - p.g * u, k = 2.2
    c.fillStyle = U.accent; c.beginPath(); c.arc(X(x), Y(y), 8, 0, 7); c.fill()
    if (p.composantes) {
      U.arrow(X(x), Y(y), X(x) + s.vx * k, Y(y), '#16a34a'); U.text('vₓ', X(x) + s.vx * k + 6, Y(y) + 4, { color: '#16a34a', bold: true })
      U.arrow(X(x), Y(y), X(x), Y(y) - vy * k, '#dc2626'); U.text('v_y', X(x) + 6, Y(y) - vy * k, { color: '#dc2626', bold: true })
    }
    U.text('x = ' + U.fr(x) + ' m   y = ' + U.fr(y) + ' m   v_y = ' + U.fr(vy) + ' m/s', 14, 22, { color: U.muted })
  },
  info(p, s) {
    return [['Temps de vol', U.fr(s.tf) + ' s'], ['Portée', U.fr(s.R) + ' m'], ['Hauteur maximale', U.fr(s.hmax) + ' m'], ['vₓ', U.fr(s.vx) + ' m/s']]
  },
}""",
        "manim": r'''
    def construct(self):
        a = np.radians(angle)
        vx, vy = v0 * np.cos(a), v0 * np.sin(a)
        tf = (vy + np.sqrt(vy * vy + 2 * g * h0)) / g
        R = vx * tf
        hmax = h0 + vy * vy / (2 * g)
        axes = Axes(x_range=[0, max(R, 1) * 1.1, max(R, 1) / 5], y_range=[0, max(hmax, 1) * 1.2, max(hmax, 1) / 3],
                    x_length=11, y_length=5, tips=False).shift(DOWN * 0.5)
        names = VGroup(label("y (m)", 22).next_to(axes, UP, buff=0.1).align_to(axes, LEFT),
                       label("x (m)", 22).next_to(axes, RIGHT, buff=0.1))
        t = ValueTracker(0)
        pos = lambda s: axes.c2p(vx * s, h0 + vy * s - g * s * s / 2)
        path = DashedVMobject(ParametricFunction(lambda s: pos(s), t_range=[0, tf], color=GREY_B))
        ball = always_redraw(lambda: Dot(pos(t.get_value()), color=BLUE, radius=0.12))
        trail = always_redraw(lambda: ParametricFunction(lambda s: pos(s), t_range=[0, max(t.get_value(), 1e-3)], color=BLUE))
        title = label(f"v₀ = {fr(v0)} m/s   θ = {fr(angle)}°   portée = {fr(R)} m   h max = {fr(hmax)} m", 24).to_edge(UP)
        self.add(title, axes, names, path, trail, ball)
        self.play(t.animate.set_value(tf), run_time=float(np.clip(tf, 2, 12)), rate_func=linear)
''',
    },
]

BY_KEY: dict[str, dict[str, Any]] = {t["key"]: t for t in TEMPLATES}
