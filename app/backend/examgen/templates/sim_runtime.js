/* CourseGen : moteur des simulations HTML (aucune dépendance, fonctionne hors ligne).
   La page définit window.SIM = { title, params, values, accent, model } où model est
   { prepare(p) -> cache, draw(c, W, H, t, p, cache, U), info(p, cache) -> [[nom, valeur], ...] }. */
(function () {
  const S = window.SIM, M = S.model
  const $ = (s) => document.querySelector(s)
  const canvas = $('#scene'), c = canvas.getContext('2d')
  const p = Object.assign({}, S.values)
  let cache = null, t = 0, playing = true, speed = 1, last = null

  const fr = (x, d = 3) => {
    if (!isFinite(x)) return '∞'
    if (x === 0) return '0'
    const a = Math.abs(x)
    let s = (a >= 1e5 || a < 1e-3) ? x.toExponential(d - 1).replace('e', ' × 10^').replace('^+', '^') : Number(x.toPrecision(d)).toString()
    return s.replace('.', ',')
  }
  const U = {
    fr,
    accent: S.accent || '#4f46e5',
    ink: '#1e293b', muted: '#64748b', grid: '#e2e8f0',
    arrow(x1, y1, x2, y2, color, w = 2.5) {
      const a = Math.atan2(y2 - y1, x2 - x1), L = Math.hypot(x2 - x1, y2 - y1)
      if (L < 1) return
      const h = Math.min(10, L * 0.4)
      c.save(); c.strokeStyle = c.fillStyle = color; c.lineWidth = w
      c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2 - h * Math.cos(a) * 0.8, y2 - h * Math.sin(a) * 0.8); c.stroke()
      c.beginPath(); c.moveTo(x2, y2)
      c.lineTo(x2 - h * Math.cos(a - 0.4), y2 - h * Math.sin(a - 0.4))
      c.lineTo(x2 - h * Math.cos(a + 0.4), y2 - h * Math.sin(a + 0.4)); c.closePath(); c.fill(); c.restore()
    },
    text(s, x, y, o = {}) {
      c.save(); c.fillStyle = o.color || U.ink; c.font = `${o.bold ? '600 ' : ''}${o.size || 13}px system-ui, sans-serif`
      c.textAlign = o.align || 'left'; c.textBaseline = o.base || 'alphabetic'; c.fillText(s, x, y); c.restore()
    },
    line(pts, color, w = 2, dash) {
      c.save(); c.strokeStyle = color; c.lineWidth = w; if (dash) c.setLineDash(dash)
      c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.stroke(); c.restore()
    },
    /** Graph box: fn(x) over [x0, x1], y in [-yMax, yMax] (or [y0, y1]). */
    graph(box, fn, o) {
      const { x, y, w, h } = box
      const [x0, x1] = o.x, [y0, y1] = o.y || [-o.yMax, o.yMax]
      const X = (v) => x + ((v - x0) / (x1 - x0)) * w, Y = (v) => y + h - ((v - y0) / (y1 - y0)) * h
      if (!o.noAxes) {
        c.save(); c.strokeStyle = U.grid; c.lineWidth = 1; c.strokeRect(x, y, w, h)
        if (y0 < 0 && y1 > 0) { c.beginPath(); c.moveTo(x, Y(0)); c.lineTo(x + w, Y(0)); c.stroke() }
        c.restore()
        if (o.label) U.text(o.label, x + 6, y + 15, { color: U.muted, size: 12 })
        if (o.xlabel) U.text(o.xlabel, x + w - 4, y + h - 6, { color: U.muted, size: 12, align: 'right' })
      }
      const pts = [], n = Math.max(2, Math.floor(w))
      for (let i = 0; i <= n; i++) {
        const v = x0 + ((x1 - x0) * i) / n, f = fn(v)
        if (f == null || !isFinite(f)) continue
        pts.push([X(v), Math.max(y - 2, Math.min(y + h + 2, Y(f)))])
      }
      U.line(pts, o.color || U.accent, o.width || 2, o.dash)
      return { X, Y }
    },
    spring(x1, y, x2, coils = 12, amp = 10, color = U.muted) {
      const pts = [[x1, y], [x1 + 10, y]], L = x2 - x1 - 20
      for (let i = 0; i <= coils * 2; i++) pts.push([x1 + 10 + (L * i) / (coils * 2), y + (i === 0 || i === coils * 2 ? 0 : i % 2 ? -amp : amp)])
      pts.push([x2, y]); U.line(pts, color, 2)
    },
    hueColor(v) {   // v in [-1, 1]: blue, white, red
      v = Math.max(-1, Math.min(1, v))
      return v >= 0 ? [255, Math.round(255 * (1 - v)), Math.round(255 * (1 - v))] : [Math.round(255 * (1 + v)), Math.round(255 * (1 + v)), 255]
    },
  }

  window.U = U
  function controls() {
    const box = $('#controls')
    for (const q of S.params) {
      const row = document.createElement('label'); row.className = 'ctl'
      const head = document.createElement('div'); head.className = 'ctl-head'
      const name = document.createElement('span'); name.textContent = q.label
      const val = document.createElement('output')
      head.append(name, val); row.append(head)
      let input
      if (q.type === 'choice') {
        input = document.createElement('select')
        for (const o of q.options) { const op = document.createElement('option'); op.value = o.value; op.textContent = o.label; input.append(op) }
        input.value = p[q.name]; val.textContent = ''
        input.onchange = () => { p[q.name] = input.value; changed() }
      } else if (q.type === 'bool') {
        input = document.createElement('input'); input.type = 'checkbox'; input.checked = !!p[q.name]
        row.classList.add('ctl-bool'); row.prepend(input)
        input.onchange = () => { p[q.name] = input.checked; changed() }
      } else {
        input = document.createElement('input'); input.type = 'range'
        input.min = q.min; input.max = q.max; input.step = q.step || 'any'; input.value = p[q.name]
        const show = () => { val.textContent = `${fr(+p[q.name], 4)}${q.unit ? ' ' + q.unit : ''}` }
        show()
        input.oninput = () => { p[q.name] = +input.value; show(); changed() }
      }
      if (q.type !== 'bool') row.append(input)
      if (S.locked && S.locked.includes(q.name)) { input.disabled = true; row.classList.add('ctl-locked') }
      box.append(row)
    }
  }
  function changed() {
    cache = M.prepare ? M.prepare(p) : null
    if (M.resetOnChange) t = 0
    const info = M.info ? M.info(p, cache) : []
    $('#info').innerHTML = info.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')
  }
  function size() {
    const r = canvas.parentElement.getBoundingClientRect(), dpr = window.devicePixelRatio || 1
    const W = Math.max(300, r.width), H = Math.round(W * (S.ratio || 0.62))
    canvas.style.height = H + 'px'; canvas.width = W * dpr; canvas.height = H * dpr
    c.setTransform(dpr, 0, 0, dpr, 0, 0)
    return { W, H }
  }
  let dims = size()
  window.addEventListener('resize', () => { dims = size() })
  function frame(now) {
    if (last != null && playing) t += Math.min(0.05, (now - last) / 1000) * speed
    last = now
    c.clearRect(0, 0, dims.W, dims.H)
    c.fillStyle = '#fff'; c.fillRect(0, 0, dims.W, dims.H)
    try { M.draw(c, dims.W, dims.H, t, p, cache, U) } catch (e) { U.text('Erreur : ' + e.message, 12, 24, { color: '#dc2626' }) }
    $('#time').textContent = `t = ${fr(t, 3)} s`
    requestAnimationFrame(frame)
  }
  $('#play').onclick = () => { playing = !playing; $('#play').textContent = playing ? '❚❚ Pause' : '▶ Lecture' }
  $('#reset').onclick = () => { t = 0 }
  $('#speed').onchange = (e) => { speed = +e.target.value }
  document.addEventListener('keydown', (e) => { if (e.code === 'Space' && e.target === document.body) { e.preventDefault(); $('#play').click() } })
  controls(); changed(); requestAnimationFrame(frame)
})()
