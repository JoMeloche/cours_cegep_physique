import type { ChartData, ChartSeries } from '@/lib/correction'

/** Excel's default series colors, so the chart looks like the one the student made. */
const PALETTE = ['#4472C4', '#ED7D31', '#A5A5A5', '#FFC000', '#5B9BD5', '#70AD47', '#264478', '#9E480E']
const fmt = (v: number) => (Math.abs(v) >= 1e5 || (v !== 0 && Math.abs(v) < 1e-3) ? v.toExponential(2) : String(Number(v.toPrecision(4)))).replace('.', ',')

function niceTicks(lo: number, hi: number, n = 5): number[] {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0, 1]
  if (lo === hi) { lo -= 1; hi += 1 }
  const raw = (hi - lo) / n
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw
  const out: number[] = []
  for (let v = Math.floor(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(Math.round(v / step) * step)
  if (out[out.length - 1] < hi) out.push(out[out.length - 1] + step)
  return out
}

/** Least squares on (x, y), for Excel's linear, exponential, logarithmic, power and polynomial trend lines. */
export function fitTrend(kind: string, order: number, pts: [number, number][]): { f: (x: number) => number; eq: string; r2: number } | null {
  const ok = pts.filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y)
    && (kind !== 'exp' || y > 0) && (kind !== 'log' || x > 0) && (kind !== 'power' || (x > 0 && y > 0)))
  if (ok.length < 2) return null
  const tx = (x: number) => (kind === 'log' || kind === 'power' ? Math.log(x) : x)
  const ty = (y: number) => (kind === 'exp' || kind === 'power' ? Math.log(y) : y)
  const deg = kind === 'poly' ? Math.max(2, Math.min(6, order)) : 1
  // normal equations for a polynomial of degree deg in tx, solved by Gaussian elimination
  const m = deg + 1
  const A = Array.from({ length: m }, () => new Array(m + 1).fill(0))
  for (const [x0, y0] of ok) {
    const x = tx(x0), y = ty(y0)
    for (let i = 0; i < m; i++) {
      for (let j = 0; j < m; j++) A[i][j] += x ** (i + j)
      A[i][m] += y * x ** i
    }
  }
  for (let c = 0; c < m; c++) {
    let p = c
    for (let r = c + 1; r < m; r++) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r
    ;[A[c], A[p]] = [A[p], A[c]]
    if (Math.abs(A[c][c]) < 1e-12) return null
    for (let r = 0; r < m; r++) if (r !== c) { const k = A[r][c] / A[c][c]; for (let j = c; j <= m; j++) A[r][j] -= k * A[c][j] }
  }
  const b = A.map((row, i) => row[m] / A[i][i])   // b[0] + b[1] x + b[2] x² …
  const poly = (x: number) => b.reduce((s, bi, i) => s + bi * x ** i, 0)
  const f = (x: number) => (kind === 'exp' ? Math.exp(b[0] + b[1] * x) : kind === 'power' ? Math.exp(b[0]) * x ** b[1]
    : kind === 'log' ? b[0] + b[1] * Math.log(x) : poly(x))
  const mean = ok.reduce((s, [, y]) => s + ty(y), 0) / ok.length
  const ssTot = ok.reduce((s, [, y]) => s + (ty(y) - mean) ** 2, 0)
  const ssRes = ok.reduce((s, [x, y]) => s + (ty(y) - (kind === 'exp' || kind === 'power' ? Math.log(f(x)) : f(x))) ** 2, 0)
  const sgn = (v: number) => (v < 0 ? ' − ' : ' + ') + fmt(Math.abs(v))
  const eq = kind === 'exp' ? `y = ${fmt(Math.exp(b[0]))}e^${fmt(b[1])}x` : kind === 'power' ? `y = ${fmt(Math.exp(b[0]))}x^${fmt(b[1])}`
    : kind === 'log' ? `y = ${fmt(b[1])}ln(x)${sgn(b[0])}`
    : `y = ${b.slice(1).map((bi, i) => ({ bi, p: i + 1 })).reverse().map(({ bi, p }, k) => `${k ? sgn(bi) : fmt(bi)}x${p > 1 ? `^${p}` : ''}`).join('')}${sgn(b[0])}`
  return { f, eq, r2: ssTot ? 1 - ssRes / ssTot : 1 }
}

/** A chart of the student's workbook, drawn from its data: scatter, line, bar/column, area, pie. */
export function SheetChart({ chart, width, height }: { chart: ChartData; width: number; height: number }) {
  const series = chart.series.filter((s) => s.y.some((v) => v !== null))
  const color = (s: ChartSeries, i: number) => s.color || PALETTE[i % PALETTE.length]
  const head = chart.title ? 26 : 8
  const legend = series.length > 1 || chart.type === 'pieChart' ? 18 : 0
  if (!series.length) return <div className="grid h-full place-items-center p-2 text-center text-xs text-muted-foreground">{chart.title || 'Graphique'} : aucune valeur enregistrée dans le fichier</div>
  if (chart.type === 'pieChart' || chart.type === 'doughnutChart' || chart.type === 'pie3DChart') {
    const s = series[0]
    const vals = s.y.map((v) => Math.max(0, v ?? 0))
    const tot = vals.reduce((a, b) => a + b, 0) || 1
    const r = Math.max(10, Math.min(width, height - head - legend) / 2 - 8)
    const cx = width / 2, cy = head + (height - head - legend) / 2
    let a0 = -Math.PI / 2
    return (
      <svg width={width} height={height} className="text-foreground">
        {chart.title && <text x={width / 2} y={18} textAnchor="middle" className="fill-current text-[13px] font-medium">{chart.title}</text>}
        {vals.map((v, i) => {
          const a1 = a0 + (2 * Math.PI * v) / tot
          const d = `M${cx},${cy} L${cx + r * Math.cos(a0)},${cy + r * Math.sin(a0)} A${r},${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${cx + r * Math.cos(a1)},${cy + r * Math.sin(a1)} Z`
          a0 = a1
          return <path key={i} d={d} fill={PALETTE[i % PALETTE.length]} stroke="white" strokeWidth={1}><title>{`${s.x[i] ?? i + 1} : ${fmt(v)}`}</title></path>
        })}
        <Legend items={vals.map((_, i) => ({ label: String(s.x[i] ?? i + 1), color: PALETTE[i % PALETTE.length] }))} y={height - 6} width={width} />
      </svg>
    )
  }
  const numericX = chart.type === 'scatterChart' && series.every((s) => s.x.length && s.x.every((x) => typeof x === 'number'))
  const cats = numericX ? [] : (series.find((s) => s.x.length)?.x ?? series[0].y.map((_, i) => i + 1)).map(String)
  const bars = chart.type.startsWith('bar')
  const horizontal = bars && chart.horizontal
  const ys = series.flatMap((s) => s.y.filter((v): v is number => v !== null))
  const yTicks = niceTicks(Math.min(0, ...ys), Math.max(...ys))
  const xs = numericX ? series.flatMap((s) => s.x as number[]) : []
  const xTicks = numericX ? niceTicks(Math.min(0, ...xs), Math.max(...xs)) : []
  const pad = { l: 44 + (chart.y_title ? 14 : 0), r: 12, t: head, b: 24 + (chart.x_title ? 14 : 0) + legend }
  const W = Math.max(20, width - pad.l - pad.r), H = Math.max(20, height - pad.t - pad.b)
  const vLo = yTicks[0], vHi = yTicks[yTicks.length - 1]
  const val = (v: number) => (horizontal ? pad.l + ((v - vLo) / (vHi - vLo)) * W : pad.t + H - ((v - vLo) / (vHi - vLo)) * H)
  const n = Math.max(1, cats.length)
  const band = (horizontal ? H : W) / n
  const catPos = (i: number) => (horizontal ? pad.t + band * (i + 0.5) : pad.l + band * (i + 0.5))
  const X = (x: number | string, i: number) => (numericX ? pad.l + (((x as number) - xTicks[0]) / (xTicks[xTicks.length - 1] - xTicks[0])) * W : catPos(i))
  const valueTicks = yTicks, catLabelsEvery = Math.ceil(n / Math.max(1, Math.floor((horizontal ? H : W) / 40)))
  return (
    <svg width={width} height={height} className="text-foreground">
      {chart.title && <text x={width / 2} y={18} textAnchor="middle" className="fill-current text-[13px] font-medium">{chart.title}</text>}
      {/* value grid and its labels */}
      {valueTicks.map((t) => horizontal
        ? <g key={t}><line x1={val(t)} x2={val(t)} y1={pad.t} y2={pad.t + H} stroke="#e5e7eb" /><text x={val(t)} y={pad.t + H + 14} textAnchor="middle" className="fill-muted-foreground text-[10px]">{fmt(t)}</text></g>
        : <g key={t}><line x1={pad.l} x2={pad.l + W} y1={val(t)} y2={val(t)} stroke="#e5e7eb" /><text x={pad.l - 4} y={val(t) + 3} textAnchor="end" className="fill-muted-foreground text-[10px]">{fmt(t)}</text></g>)}
      {numericX && xTicks.map((t) => <text key={t} x={X(t, 0)} y={pad.t + H + 14} textAnchor="middle" className="fill-muted-foreground text-[10px]">{fmt(t)}</text>)}
      {!numericX && cats.map((c, i) => i % catLabelsEvery === 0 && (horizontal
        ? <text key={i} x={pad.l - 4} y={catPos(i) + 3} textAnchor="end" className="fill-muted-foreground text-[10px]">{c.slice(0, 10)}</text>
        : <text key={i} x={catPos(i)} y={pad.t + H + 14} textAnchor="middle" className="fill-muted-foreground text-[10px]">{c.slice(0, 10)}</text>))}
      <line x1={pad.l} x2={pad.l} y1={pad.t} y2={pad.t + H} stroke="#9ca3af" />
      <line x1={pad.l} x2={pad.l + W} y1={pad.t + H} y2={pad.t + H} stroke="#9ca3af" />
      {chart.x_title && <text x={pad.l + W / 2} y={pad.t + H + 30} textAnchor="middle" className="fill-current text-[11px]">{horizontal ? chart.y_title : chart.x_title}</text>}
      {chart.y_title && <text transform={`translate(12 ${pad.t + H / 2}) rotate(-90)`} textAnchor="middle" className="fill-current text-[11px]">{horizontal ? chart.x_title : chart.y_title}</text>}
      {series.map((s, k) => {
        const c = color(s, k)
        if (bars) {
          const bw = (band * 0.7) / series.length
          return <g key={k}>{s.y.map((v, i) => {
            if (v === null) return null
            const off = catPos(i) - band * 0.35 + bw * k
            const a = val(Math.max(vLo, 0)), b2 = val(v)
            return horizontal
              ? <rect key={i} x={Math.min(a, b2)} y={off} width={Math.abs(b2 - a)} height={bw} fill={c}><title>{`${s.name} · ${cats[i] ?? i + 1} : ${fmt(v)}`}</title></rect>
              : <rect key={i} x={off} y={Math.min(a, b2)} width={bw} height={Math.abs(b2 - a)} fill={c}><title>{`${s.name} · ${cats[i] ?? i + 1} : ${fmt(v)}`}</title></rect>
          })}</g>
        }
        const pts = s.y.map((v, i) => (v === null ? null : [X(s.x[i] ?? i, i), val(v)] as [number, number]))
        const line = chart.type !== 'scatterChart' && pts.filter(Boolean).map((p, i) => `${i ? 'L' : 'M'}${p![0]},${p![1]}`).join(' ')
        const area = chart.type.startsWith('area') && pts.filter(Boolean).length > 1
        return (
          <g key={k}>
            {area && <path d={`${line} L${pts.filter(Boolean).at(-1)![0]},${val(Math.max(vLo, 0))} L${pts.find(Boolean)![0]},${val(Math.max(vLo, 0))} Z`} fill={c} opacity={0.35} />}
            {line && <path d={line} fill="none" stroke={c} strokeWidth={2} />}
            {!area && pts.map((p, i) => p && <circle key={i} cx={p[0]} cy={p[1]} r={3.5} fill={c}><title>{`${s.name} : (${typeof s.x[i] === 'number' ? fmt(s.x[i] as number) : s.x[i] ?? i + 1} ; ${fmt(s.y[i]!)})`}</title></circle>)}
            {s.trend && <Trend s={s} c={c} numericX={numericX} X={X} val={val} lo={numericX ? xTicks[0] : 0} hi={numericX ? xTicks[xTicks.length - 1] : n - 1} pad={pad} W={W} />}
          </g>
        )
      })}
      {legend > 0 && <Legend items={series.map((s, k) => ({ label: s.name, color: color(s, k) }))} y={height - 6} width={width} />}
    </svg>
  )
}

function Trend({ s, c, numericX, X, val, lo, hi, pad, W }: {
  s: ChartSeries; c: string; numericX: boolean; X: (x: number, i: number) => number; val: (v: number) => number
  lo: number; hi: number; pad: { l: number; t: number }; W: number
}) {
  const pts = s.y.map((y, i) => [numericX ? (s.x[i] as number) : i + 1, y] as [number, number | null]).filter((p): p is [number, number] => p[1] !== null)
  const fit = fitTrend(s.trend!.type, s.trend!.order, pts)
  if (!fit) return null
  const steps = 40
  const a = numericX ? Math.max(lo, s.trend!.type === 'log' || s.trend!.type === 'power' ? 1e-9 : lo) : 1
  const b = numericX ? hi : pts.length
  const d = Array.from({ length: steps + 1 }, (_, k) => {
    const x = a + ((b - a) * k) / steps
    return `${k ? 'L' : 'M'}${numericX ? X(x, 0) : X(0, x - 1)},${val(fit.f(x))}`
  }).join(' ')
  const label = [s.trend!.show_eq && fit.eq, s.trend!.show_r2 && `R² = ${fit.r2.toFixed(4).replace('.', ',')}`].filter(Boolean)
  return (
    <g>
      <path d={d} fill="none" stroke={c} strokeWidth={1.5} strokeDasharray="4 3" />
      {label.map((t, i) => <text key={i} x={pad.l + W - 4} y={pad.t + 14 + i * 13} textAnchor="end" className="fill-current text-[10px]">{t}</text>)}
    </g>
  )
}

function Legend({ items, y, width }: { items: { label: string; color: string }[]; y: number; width: number }) {
  const each = Math.min(140, width / Math.max(1, items.length))
  const x0 = (width - each * items.length) / 2
  return <g>{items.map((it, i) => (
    <g key={i} transform={`translate(${x0 + i * each} ${y - 8})`}>
      <rect width={9} height={9} fill={it.color} />
      <text x={13} y={8} className="fill-current text-[10px]">{it.label.slice(0, Math.floor(each / 6))}</text>
    </g>
  ))}</g>
}
