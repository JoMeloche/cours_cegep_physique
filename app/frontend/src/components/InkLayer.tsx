import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { AlertTriangle, Check, CloudCheck, Eraser, Hand, Highlighter, Loader2, MessageSquarePlus, Pen, Redo2, Undo2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { newId, type InkBook } from '@/lib/ink'
import { useStoredState } from '@/lib/nav'
import type { Stroke } from '@/lib/correction'
import { cn } from '@/lib/utils'

const UNIT = 1000            // the drawing is 1000 units wide, whatever the size of the page on screen
const NS = 'http://www.w3.org/2000/svg'
export type Tool = 'pen' | 'marker' | 'eraser' | 'note'
const COLORS = [['#dc2626', 'Rouge'], ['#2563eb', 'Bleu'], ['#059669', 'Vert'], ['#111827', 'Noir'], ['#facc15', 'Jaune']] as const
const WIDTHS = [[0.0022, 'Fin'], [0.004, 'Moyen'], [0.0075, 'Épais']] as const
const MARKER = 5             // a highlighter is this many times wider than the pen

/** The curve through the points of a stroke; corrected_pdf.py draws the same one. */
function pathOf(p: number[], ratio: number): string {
  const at = (i: number) => [p[2 * i] * UNIT, p[2 * i + 1] * UNIT * ratio] as const
  const f = (x: number, y: number) => `${x.toFixed(1)} ${y.toFixed(1)}`
  const n = p.length / 2
  let d = `M${f(...at(0))}`
  if (n === 1) return `${d}h0.01`
  for (let i = 1; i < n - 1; i++) {
    const [cx, cy] = at(i), [nx, ny] = at(i + 1)
    d += `Q${f(cx, cy)} ${f((cx + nx) / 2, (cy + ny) / 2)}`
  }
  return `${d}L${f(...at(n - 1))}`
}

function dress(el: Element, s: Pick<Stroke, 't' | 'c' | 'w'>) {
  for (const [k, v] of Object.entries({ fill: 'none', stroke: s.c, 'stroke-width': s.w * UNIT, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'stroke-opacity': s.t === 'marker' ? 0.35 : 1 })) el.setAttribute(k, String(v))
}

/** What is drawn on one page, over its image. */
export const InkLayer = memo(function InkLayer({ strokes, ratio }: { strokes: Stroke[] | undefined; ratio: number }) {
  return (
    <svg data-ink viewBox={`0 0 ${UNIT} ${UNIT * ratio}`} className="pointer-events-none absolute inset-0 z-[5] h-full w-full" aria-hidden>
      {strokes?.map((s) => (
        <path key={s.id} d={pathOf(s.p, ratio)} fill="none" stroke={s.c} strokeWidth={s.w * UNIT} strokeLinecap="round" strokeLinejoin="round" strokeOpacity={s.t === 'marker' ? 0.35 : 1} />
      ))}
    </svg>
  )
})

/** Is the point within `r` of the line? Everything in fractions of the page's width (y too). */
function touches(s: Stroke, x: number, y: number, r: number, ratio: number): boolean {
  const reach = r + s.w / 2
  const n = s.p.length / 2
  for (let i = 0; i < n; i++) {
    const ax = s.p[2 * i], ay = s.p[2 * i + 1] * ratio
    const j = Math.min(i + 1, n - 1)
    const bx = s.p[2 * j], by = s.p[2 * j + 1] * ratio
    const l2 = (bx - ax) ** 2 + (by - ay) ** 2
    const t = l2 ? Math.max(0, Math.min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / l2)) : 0
    if (Math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)) <= reach) return true
  }
  return false
}

interface Gesture {
  id: number; type: string; page: number; el: HTMLElement; erase: boolean; note: boolean
  p: number[]; live: SVGPathElement | null; erased: { page: number; s: Stroke }[]; x: number; y: number
}

/**
 * The pen on the copy: which tool is in hand, and the gestures over the pages.
 * A pen or the mouse draws. A finger draws too until a pen is used on this device; from then on fingers scroll, so a
 * hand resting on the screen leaves no mark (the button with a hand changes it back). Two fingers scroll and zoom.
 */
export function useDrawing({ on, book, scroller, zoom, setZoom, onNote }: {
  on: boolean; book: InkBook; scroller: React.RefObject<HTMLDivElement | null>; zoom: number; setZoom: (z: number) => void
  onNote: (page: number, x: number, y: number) => void
}) {
  const [tool, setTool] = useState<Tool>('pen')
  const [color, setColor] = useStoredState<string>('ink.color', COLORS[0][0])
  const [width, setWidth] = useStoredState<number>('ink.width', WIDTHS[1][0])
  const [finger, setFinger] = useStoredState<boolean>('ink.finger', true)
  const chosen = useRef(false)                       // the teacher decided what a finger does: a pen no longer changes it
  const before = useRef<Tool>('pen')
  const pick = (t: Tool) => { if (tool !== 'note') before.current = tool; setTool(t) }

  // the handlers read the latest values without being attached again in the middle of a line
  const now = useRef({ tool, color, width, finger, book, zoom, setZoom, onNote, setFinger })
  useLayoutEffect(() => { now.current = { tool, color, width, finger, book, zoom, setZoom, onNote, setFinger } })

  // zooming with two fingers: the spot between them stays under them
  const hold = useRef<{ el: HTMLElement; fx: number; fy: number; x: number; y: number } | null>(null)
  const settle = useCallback(() => {
    const h = hold.current, box = scroller.current
    if (!h || !box) return
    const r = h.el.getBoundingClientRect()
    box.scrollLeft += r.left + h.fx * r.width - h.x
    box.scrollTop += r.top + h.fy * r.height - h.y
  }, [scroller])
  useLayoutEffect(settle, [zoom, settle])

  useEffect(() => {
    const box = scroller.current
    if (!on || !box) return
    let g: Gesture | null = null
    const fingers = new Map<number, { x: number; y: number }>()
    let pinch: { dist: number; zoom: number } | null = null

    const spot = (el: HTMLElement, e: { clientX: number; clientY: number }) => {
      const r = el.getBoundingClientRect()
      const c = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 10000) / 10000
      return [c((e.clientX - r.left) / r.width), c((e.clientY - r.top) / r.height), r.height / r.width] as const
    }
    const cancel = () => {
      g?.live?.remove()
      if (g?.erased.length) now.current.book.erased(g.erased)
      g = null
    }
    const rub = (e: PointerEvent) => {
      if (!g) return
      const [x, y, ratio] = spot(g.el, e)
      const r = Math.max(0.008, 9 / g.el.getBoundingClientRect().width)
      const gone = g.erased.map((i) => i.s.id)
      const hit = (now.current.book.ink[g.page] ?? []).filter((s) => !gone.includes(s.id) && touches(s, x, y * ratio, r, ratio)).map((s) => ({ page: g!.page, s }))
      if (hit.length) { g.erased.push(...hit); now.current.book.erase(hit) }
    }
    const startPan = () => {
      cancel()
      const pts = [...fingers.values()]
      const mx = pts.reduce((a, p) => a + p.x, 0) / pts.length, my = pts.reduce((a, p) => a + p.y, 0) / pts.length
      pinch = pts.length > 1 ? { dist: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1, zoom: now.current.zoom } : null
      let best: HTMLElement | null = null, far = Infinity
      for (const el of box.querySelectorAll<HTMLElement>('[data-page-img]')) {
        const r = el.getBoundingClientRect()
        const d = Math.max(r.top - my, my - r.bottom, 0)
        if (d < far) { far = d; best = el }
      }
      if (!best) { hold.current = null; return }
      const r = best.getBoundingClientRect()
      hold.current = { el: best, fx: (mx - r.left) / r.width, fy: (my - r.top) / r.height, x: mx, y: my }
    }
    const down = (e: PointerEvent) => {
      const at = e.target as HTMLElement
      if (at.closest('[data-margin]')) return
      const el = at.closest<HTMLElement>('[data-page-img]')
      const { tool, color, width, finger, setFinger } = now.current
      if (e.pointerType === 'touch') {
        if (g && g.type !== 'touch') return                       // a hand resting while the pen draws
        fingers.set(e.pointerId, { x: e.clientX, y: e.clientY })
        if (fingers.size > 1 || (!finger && tool !== 'note') || !el) { startPan(); box.setPointerCapture(e.pointerId); return }
      } else {
        if (e.pointerType === 'mouse' && e.button !== 0) return
        if (e.pointerType === 'pen') {
          if (finger && !chosen.current) setFinger(false)
          if (g?.type === 'touch') cancel()                       // the hand came down just before the pen
          fingers.clear()
          pinch = null
          hold.current = null
        }
        if (g || !el) return
      }
      e.preventDefault()
      ;(document.activeElement as HTMLElement | null)?.blur?.()   // a comment being typed is saved first
      box.setPointerCapture(e.pointerId)
      const [x, y, ratio] = spot(el!, e)
      const erase = tool === 'eraser' || (e.buttons & 32) !== 0   // 32: the other end of the pen
      g = { id: e.pointerId, type: e.pointerType, page: Number(el!.dataset.pageImg), el: el!, erase, note: tool === 'note' && !erase, p: [x, y], live: null, erased: [], x: e.clientX, y: e.clientY }
      if (erase) rub(e)
      else if (!g.note) {
        const svg = el!.querySelector('[data-ink]')
        g.live = document.createElementNS(NS, 'path')
        dress(g.live, { t: tool as 'pen' | 'marker', c: color, w: tool === 'marker' ? width * MARKER : width })
        g.live.setAttribute('d', pathOf(g.p, ratio))
        svg?.appendChild(g.live)
      }
    }
    const move = (e: PointerEvent) => {
      if (fingers.has(e.pointerId)) {
        fingers.set(e.pointerId, { x: e.clientX, y: e.clientY })
        if (hold.current) {
          const pts = [...fingers.values()]
          hold.current.x = pts.reduce((a, p) => a + p.x, 0) / pts.length
          hold.current.y = pts.reduce((a, p) => a + p.y, 0) / pts.length
          if (pinch && pts.length > 1) {
            const z = Math.min(5, Math.max(0.5, pinch.zoom * Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) / pinch.dist))
            if (Math.abs(z - now.current.zoom) > 0.01) now.current.setZoom(z)
          }
          settle()
          return
        }
      }
      if (!g || g.id !== e.pointerId || g.note) return
      if (g.erase) { rub(e); return }
      const all = e.getCoalescedEvents?.() ?? []
      let ratio = 1
      for (const ev of all.length ? all : [e]) {
        const [x, y, r] = spot(g.el, ev)
        ratio = r
        const n = g.p.length
        // points closer than about half a pixel add nothing but weight
        if (n < 8000 && Math.hypot(x - g.p[n - 2], (y - g.p[n - 1]) * r) > 0.0008) g.p.push(x, y)
      }
      g.live?.setAttribute('d', pathOf(g.p, ratio))
    }
    const up = (e: PointerEvent) => {
      if (fingers.delete(e.pointerId) && hold.current) {
        // from two fingers to one: go on scrolling from here
        if (fingers.size) startPan(); else { hold.current = null; pinch = null }
        return
      }
      if (!g || g.id !== e.pointerId) return
      const done = g
      g = null
      const { book, tool, color, width, onNote } = now.current
      if (e.type === 'pointercancel') {
        done.live?.remove()
        if (done.erased.length) book.erased(done.erased)
        return
      }
      if (done.erase) { book.erased(done.erased); return }
      if (done.note) {
        if (Math.hypot(e.clientX - done.x, e.clientY - done.y) < 12) { onNote(done.page, done.p[0], done.p[1]); setTool(before.current) }
        return
      }
      const t = tool === 'marker' ? 'marker' : 'pen'
      book.add(done.page, { id: newId(), t, c: color, w: t === 'marker' ? width * MARKER : width, p: done.p })
      requestAnimationFrame(() => done.live?.remove())            // the saved line is on screen by then
    }
    box.addEventListener('pointerdown', down)
    box.addEventListener('pointermove', move)
    box.addEventListener('pointerup', up)
    box.addEventListener('pointercancel', up)
    return () => {
      cancel()
      hold.current = null
      box.removeEventListener('pointerdown', down)
      box.removeEventListener('pointermove', move)
      box.removeEventListener('pointerup', up)
      box.removeEventListener('pointercancel', up)
    }
  }, [on, scroller, settle])

  // Ctrl+Z and Ctrl+Y, except in a comment being typed
  useEffect(() => {
    if (!on) return
    const keys = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || (e.target as HTMLElement).closest?.('input, textarea')) return
      const k = e.key.toLowerCase()
      if (k === 'y' || (k === 'z' && e.shiftKey)) { e.preventDefault(); now.current.book.redo() }
      else if (k === 'z') { e.preventDefault(); now.current.book.undo() }
    }
    window.addEventListener('keydown', keys)
    return () => window.removeEventListener('keydown', keys)
  }, [on])

  return { tool, pick, color, setColor, width, setWidth, finger, setFinger: (v: boolean) => { chosen.current = true; setFinger(v) } }
}

export function InkToolbar({ d, book, onDone }: { d: ReturnType<typeof useDrawing>; book: InkBook; onDone: () => void }) {
  const tools = [['pen', Pen, 'Stylo'], ['marker', Highlighter, 'Surligneur'], ['eraser', Eraser, 'Gomme'], ['note', MessageSquarePlus, 'Commentaire tapé']] as const
  const square = 'grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-lg transition-colors'
  return (
    <div role="toolbar" aria-label="Écrire sur la copie" className="flex flex-wrap items-center gap-x-1 gap-y-1 border-b bg-card sm:gap-x-2 px-2 py-1.5">
      <div className="flex gap-0.5">
        {tools.map(([t, Icon, label]) => (
          <button key={t} type="button" aria-pressed={d.tool === t} aria-label={label} title={label} onClick={() => d.pick(t)}
            className={cn(square, d.tool === t ? 'bg-primary text-primary-foreground' : 'hover:bg-muted')}><Icon className="h-5 w-5" /></button>
        ))}
      </div>
      <div className="flex border-l pl-2" role="group" aria-label="Couleur">
        {COLORS.map(([c, label]) => (
          <button key={c} type="button" aria-pressed={d.color === c} aria-label={label} title={label} onClick={() => { d.setColor(c); if (d.tool === 'eraser' || d.tool === 'note') d.pick('pen') }}
            className="grid h-10 w-8 shrink-0 cursor-pointer place-items-center">
            <span className={cn('h-5 w-5 rounded-full border border-foreground/20', d.color === c && 'ring-2 ring-primary ring-offset-2 ring-offset-card')} style={{ background: c }} />
          </button>
        ))}
      </div>
      <div className="flex sm:border-l sm:pl-1" role="group" aria-label="Épaisseur">
        {WIDTHS.map(([w, label], i) => (
          <button key={w} type="button" aria-pressed={d.width === w} aria-label={`Trait ${label.toLowerCase()}`} title={`Trait ${label.toLowerCase()}`} onClick={() => d.setWidth(w)}
            className={cn('grid h-10 w-8 shrink-0 cursor-pointer place-items-center rounded-lg', d.width === w ? 'bg-accent' : 'hover:bg-muted')}>
            <span className="rounded-full bg-foreground" style={{ width: 5 + 4 * i, height: 5 + 4 * i }} />
          </button>
        ))}
      </div>
      <div className="flex border-l pl-1 sm:gap-0.5 sm:pl-2">
        <button type="button" aria-label="Annuler le dernier trait" title="Annuler (Ctrl+Z)" disabled={!book.canUndo} onClick={book.undo} className={cn(square, 'hover:bg-muted disabled:opacity-40')}><Undo2 className="h-5 w-5" /></button>
        <button type="button" aria-label="Rétablir" title="Rétablir (Ctrl+Y)" disabled={!book.canRedo} onClick={book.redo} className={cn(square, 'hover:bg-muted disabled:opacity-40')}><Redo2 className="h-5 w-5" /></button>
        <button type="button" aria-pressed={!d.finger} aria-label="Le doigt fait défiler la page" onClick={() => d.setFinger(!d.finger)}
          title={d.finger ? 'Un doigt dessine, deux doigts font défiler. Toucher pour que le doigt fasse défiler.' : 'Le doigt fait défiler, le stylet dessine. Toucher pour dessiner au doigt.'}
          className={cn(square, '[@media(any-pointer:coarse)]:grid hidden', d.finger ? 'hover:bg-muted' : 'bg-accent text-primary')}><Hand className="h-5 w-5" /></button>
      </div>
      <span className="ml-auto flex items-center gap-2">
        {book.state === 'error'
          ? <button type="button" onClick={() => { void book.retry() }} title={book.error} className="flex cursor-pointer items-center gap-1 text-xs text-danger"><AlertTriangle className="h-4 w-4" />Non enregistré, réessayer</button>
          : <span className="text-muted-foreground" role="status" aria-label={book.state === 'saving' ? 'Enregistrement' : 'Enregistré'} title={book.state === 'saving' ? 'Enregistrement…' : 'Enregistré'}>
              {book.state === 'saving' ? <Loader2 className="h-4 w-4 animate-spin" /> : <CloudCheck className="h-4 w-4" />}</span>}
        <Button onClick={onDone} aria-label="Terminer" className="max-sm:px-3"><Check className="h-4 w-4" /><span className="max-sm:hidden">Terminer</span></Button>
      </span>
    </div>
  )
}
