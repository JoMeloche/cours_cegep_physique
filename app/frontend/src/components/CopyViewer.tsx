import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { BarChart3, FileSpreadsheet, FileText, Loader2, MapPin, MessageSquare, MessageSquareOff, MessageSquarePlus, Move, PenLine, Undo2, X, ZoomIn, ZoomOut } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { correction, pageUrl, type Anchor, type Copy, type Job, type SheetDrawing, type SheetGrid } from '@/lib/correction'
import { SheetChart } from '@/components/SheetChart'
import { InkLayer, InkToolbar, useDrawing } from '@/components/InkLayer'
import { useInk, type Ink } from '@/lib/ink'
import { cn } from '@/lib/utils'

/** One comment (lab criterion) or one graded part (exam) as the viewer pins it on the copy. */
export interface CopyNote {
  key: string
  label: string
  title: string
  score: string
  tone: 'ok' | 'partial' | 'wrong' | 'todo' | 'note'
  flagged?: boolean
  text: string
  anchor: Anchor | null
  moved: boolean
  /** points and comment, edited right on the copy */
  editor?: React.ReactNode
  /** the player of its recording, shown even when the comment is not open */
  voice?: React.ReactNode
}

const SHEET_RE = /\.(xlsx|xlsm|csv)$/i
const TONE: Record<CopyNote['tone'], string> = {
  ok: 'bg-success text-white ring-success/30',
  partial: 'bg-warning text-white ring-warning/30',
  wrong: 'bg-danger text-white ring-danger/30',
  todo: 'bg-muted-foreground text-white ring-muted-foreground/30',
  note: 'bg-primary text-primary-foreground ring-primary/30',
}
const BORDER: Record<CopyNote['tone'], string> = { ok: 'border-l-success', partial: 'border-l-warning', wrong: 'border-l-danger', todo: 'border-l-muted-foreground', note: 'border-l-primary' }

export function anchorLabel(a: Anchor | null | undefined): string {
  if (!a) return ''
  if (a.cell) return `${a.sheet ? `${a.sheet}!` : ''}${a.cell}`
  return a.page ? `p. ${a.page}` : ''
}

function colLetter(n: number) {
  let s = ''
  for (let m = n; m > 0; m = Math.floor((m - 1) / 26)) s = String.fromCharCode(65 + ((m - 1) % 26)) + s
  return s
}

/** `placing` holds this while the teacher chooses where a new comment goes. */
export const NEW_NOTE = 'n:+'

/**
 * The student's copy while grading: its pages and its Excel/CSV files, with each comment pinned where it belongs.
 * The teacher draws on the pages with a pen, a finger or the mouse, and types comments anywhere on the copy.
 * Comments sit in the margin at the height of the work they are about; a pin can be dragged, or placed with a click.
 */
export function CopyViewer({ job, copy, notes, active, onActive, placing, onPlacing, onPlace, onNewNote, toolbar, wide }: {
  job: Job; copy: Copy; notes: CopyNote[]; active: string | null; onActive: (k: string | null) => void
  placing: string | null; onPlacing: (k: string | null) => void; onPlace: (key: string, a: Anchor | null) => void
  onNewNote: (a: Anchor) => void; toolbar?: React.ReactNode; wide?: boolean
}) {
  const pages = useMemo(() => copy.pages ?? [], [copy.pages])
  const sheetFiles = useMemo(() => copy.files.filter((f) => SHEET_RE.test(f)), [copy.files])
  const tabs = useMemo(() => [...(pages.length ? ['pages'] : []), ...sheetFiles], [pages.length, sheetFiles])
  const [tab, setTab] = useState(tabs[0] ?? '')
  const [zoom, setZoom] = useState(1)
  const [showNotes, setShowNotes] = useState(true)
  const [drawing, setDrawing] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)
  const book = useInk(job.id, copy.id)
  const inking = drawing && tab === 'pages'
  const pen = useDrawing({ on: inking, book, scroller, zoom, setZoom, onNote: (page, x, y) => onNewNote({ page, x, y }) })
  useEffect(() => { if (!tabs.includes(tab)) setTab(tabs[0] ?? '') }, [tabs, tab])

  // a comment chosen in the grading panel: show its file, then scroll to it
  useEffect(() => {
    if (!active) return
    const n = notes.find((x) => x.key === active)
    const want = n?.anchor?.file && sheetFiles.includes(n.anchor.file) ? n.anchor.file : n?.anchor?.page ? 'pages' : null
    if (want && want !== tab) setTab(want)
    const t = setTimeout(() => {
      scroller.current?.querySelector(`[data-pin="${CSS.escape(active)}"]`)?.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'smooth' })
    }, want && want !== tab ? 250 : 0)
    return () => clearTimeout(t)
  }, [active]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!placing) return
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onPlacing(null)
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [placing, onPlacing])

  const place = useCallback((a: Anchor) => {
    if (!placing) return
    if (placing === NEW_NOTE) { onNewNote(a); onPlacing(null); return }
    onPlace(placing, a)
    onActive(placing)
    onPlacing(null)
  }, [placing, onPlace, onNewNote, onActive, onPlacing])

  const unplaced = notes.filter((n) => !n.anchor || (n.anchor.page && !pages.length) || (n.anchor.file && !sheetFiles.includes(n.anchor.file)))
  const placingNote = notes.find((n) => n.key === placing)
  const open = notes.find((n) => n.key === active)

  if (!tabs.length) return (
    <Card className="grid place-items-center p-8 text-center text-sm text-muted-foreground">
      <div>{copy.files.map((f) => <div key={f} className="flex items-center justify-center gap-2"><FileText className="h-4 w-4" />{f}</div>)}<p className="mt-2 text-xs">Fichier lu comme texte : aucune image à afficher.</p></div>
    </Card>
  )
  return (
    <Card className={cn('flex min-h-[20rem] flex-col overflow-hidden', wide ? 'max-h-[85vh]' : 'max-h-[80vh]',
      // on a phone or a tablet, the whole screen is for the copy while drawing
      inking && 'max-xl:fixed max-xl:inset-0 max-xl:z-30 max-xl:max-h-none max-xl:rounded-none')}>
      {inking && <InkToolbar d={pen} book={book} onDone={() => setDrawing(false)} />}
      <div className={cn('flex flex-wrap items-center gap-2 border-b px-2 py-1.5 text-xs text-muted-foreground', inking && 'max-xl:hidden')}>
        <div role="tablist" aria-label="Fichiers de la copie" className="flex min-w-0 flex-wrap gap-1">
          {tabs.map((t) => (
            <button key={t} role="tab" aria-selected={t === tab} onClick={() => setTab(t)}
              className={cn('flex cursor-pointer items-center gap-1.5 rounded-md px-2 py-1 font-medium transition-colors', t === tab ? 'bg-accent text-foreground' : 'hover:bg-muted')}>
              {t === 'pages' ? <FileText className="h-3.5 w-3.5" /> : <FileSpreadsheet className="h-3.5 w-3.5 text-success" />}
              {t === 'pages' ? `${pages.length} page${pages.length > 1 ? 's' : ''}` : t}
            </button>
          ))}
        </div>
        <span className="ml-auto flex flex-wrap items-center justify-end gap-1">
          {toolbar}
          {!inking && <>
            {pages.length > 0 && (
              <Button variant="subtle" size="sm" className="h-8 px-2.5 text-xs" onClick={() => { setTab('pages'); onPlacing(null); setDrawing(true) }}
                title="Écrire sur la copie avec un stylet, un doigt ou la souris"><PenLine className="h-3.5 w-3.5" />Stylo</Button>
            )}
            <Button variant="ghost" size="sm" className="h-8 px-2 text-xs" onClick={() => onPlacing(placing === NEW_NOTE ? null : NEW_NOTE)} aria-pressed={placing === NEW_NOTE}
              title="Taper un commentaire à un endroit de la copie"><MessageSquarePlus className="h-3.5 w-3.5" />Ajouter</Button>
          </>}
          <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => setShowNotes((v) => !v)} aria-pressed={showNotes} aria-label="Commentaires dans la marge"
            title={showNotes ? 'Cacher les commentaires dans la marge' : 'Afficher les commentaires dans la marge'}>
            {showNotes ? <MessageSquare className="h-3.5 w-3.5" /> : <MessageSquareOff className="h-3.5 w-3.5" />}<span className="max-sm:hidden">Commentaires</span>
          </Button>
          {tab === 'pages' && <>
            <Button variant="ghost" size="icon" className="h-7 w-7" aria-label="Réduire" onClick={() => setZoom((z) => Math.max(0.5, z - 0.2))}><ZoomOut className="h-3.5 w-3.5" /></Button>
            <Button variant="ghost" size="icon" className="h-7 w-7" aria-label="Agrandir" onClick={() => setZoom((z) => Math.min(5, z + 0.2))}><ZoomIn className="h-3.5 w-3.5" /></Button>
          </>}
        </span>
      </div>
      {placing === NEW_NOTE ? (
        <div className="flex flex-wrap items-center gap-2 border-b bg-primary/10 px-3 py-2 text-sm text-primary" role="status">
          <MapPin className="h-4 w-4 shrink-0" />
          <span className="min-w-0 flex-1">Touchez {tab === 'pages' ? 'la page' : 'la cellule'} où va votre commentaire.</span>
          <Button variant="ghost" size="sm" className="h-7 text-xs" onClick={() => onPlacing(null)}><X className="h-3.5 w-3.5" />Annuler</Button>
        </div>
      ) : placingNote ? (
        <div className="flex flex-wrap items-center gap-2 border-b bg-primary/10 px-3 py-2 text-sm text-primary" role="status">
          <MapPin className="h-4 w-4 shrink-0" />
          <span className="min-w-0 flex-1">Cliquez sur {tab === 'pages' ? 'la page' : 'la cellule'} où va « {placingNote.title} »{tabs.length > 1 ? ' (changez d’onglet au besoin)' : ''}. Échap pour annuler.</span>
          {placingNote.moved && <Button variant="ghost" size="sm" className="h-7 text-xs" onClick={() => { onPlace(placingNote.key, null); onPlacing(null) }}><Undo2 className="h-3.5 w-3.5" />Où l’IA l’avait mis</Button>}
          <Button variant="ghost" size="sm" className="h-7 text-xs" onClick={() => onPlacing(null)}><X className="h-3.5 w-3.5" />Annuler</Button>
        </div>
      ) : unplaced.length > 0 && !inking && (
        <div className="flex flex-wrap items-center gap-1.5 border-b bg-muted/40 px-3 py-1.5 text-xs text-muted-foreground">
          <span>Sans emplacement sur la copie :</span>
          {unplaced.map((n) => (
            <button key={n.key} onClick={() => onPlacing(n.key)} title={`Placer « ${n.title} » sur la copie`}
              className="flex cursor-pointer items-center gap-1 rounded-full border bg-card px-2 py-0.5 font-medium text-foreground hover:border-primary">
              <span className={cn('grid h-4 min-w-4 place-items-center rounded-full px-1 text-[10px]', TONE[n.tone])}>{n.label}</span><MapPin className="h-3 w-3" />Placer
            </button>
          ))}
        </div>
      )}
      <div ref={scroller} className={cn('min-h-0 flex-1 overflow-auto bg-muted/60', placing && 'cursor-crosshair', inking && 'touch-none select-none cursor-crosshair [-webkit-touch-callout:none]')}>
        {tab === 'pages'
          ? <PagesView job={job} pages={pages} notes={notes} zoom={zoom} showNotes={showNotes} active={active} onActive={onActive}
              placing={!!placing} onPlaceAt={place} onMove={onPlace} onPlacing={onPlacing} ink={book.ink} inking={inking} />
          : <SheetView key={tab} job={job} file={tab} notes={notes} showNotes={showNotes} active={active} onActive={onActive}
              placing={!!placing} onPlaceAt={place} onPlacing={onPlacing} />}
      </div>
      {/* no room for a margin on a phone: the comment that was touched opens under the copy */}
      {open && !placing && tab === 'pages' && <div className="max-h-[45dvh] overflow-auto border-t bg-muted/60 p-2 sm:hidden"><Bubble n={open} active onActive={onActive} onPlacing={onPlacing} /></div>}
    </Card>
  )
}

/* ------------------------------------------------------------------ pages: pins on the image, comments in the margin */
function PagesView({ job, pages, notes, zoom, showNotes, active, onActive, placing, onPlaceAt, onMove, onPlacing, ink, inking }: {
  job: Job; pages: string[]; notes: CopyNote[]; zoom: number; showNotes: boolean; active: string | null; onActive: (k: string | null) => void
  placing: boolean; onPlaceAt: (a: Anchor) => void; onMove: (k: string, a: Anchor) => void; onPlacing: (k: string | null) => void
  ink: Ink; inking: boolean
}) {
  const [ratios, setRatios] = useState<Record<number, number>>({})       // height / width of each page, known once loaded
  const [drag, setDrag] = useState<{ key: string; page: number; x: number; y: number } | null>(null)
  return (
    <div className="space-y-4 p-3">
      {pages.map((p, i) => {
        const page = i + 1
        const here = notes.filter((n) => (drag?.key === n.key ? drag.page : n.anchor?.page) === page && !n.anchor?.file)
        // a comment known only by its page waits at the top of it, one under the other
        let stack = 0
        const placed = here.map((n) => {
          const d = drag?.key === n.key ? drag : null
          const y = d ? d.y : n.anchor?.y ?? 0.03 + 0.06 * stack++
          return { n, y, x: d ? d.x : n.anchor?.x }
        }).sort((a, b) => a.y - b.y)
        // pins at the same height side by side, not on top of one another
        const shift = new Map<string, number>()
        placed.forEach((it, k) => {
          if (it.x !== undefined) return
          const prev = placed.slice(0, k).filter((o) => o.x === undefined && Math.abs(o.y - it.y) < 0.02).length
          shift.set(it.n.key, prev)
        })
        return (
          <figure key={p} className="mx-auto flex items-start gap-2" style={{ width: `${zoom * 100}%` }}>
            <div className="relative min-w-0 flex-1" data-page-img={page}
              onClick={(e) => {
                if (!placing) return
                const r = e.currentTarget.getBoundingClientRect()
                onPlaceAt({ page, x: Math.round(((e.clientX - r.left) / r.width) * 1000) / 1000, y: Math.round(((e.clientY - r.top) / r.height) * 1000) / 1000 })
              }}>
              <img src={pageUrl(job.id, p)} alt={`Page ${page}`} loading="lazy" draggable={false} onLoad={(e) => { const { naturalWidth: w, naturalHeight: h } = e.currentTarget; if (w) setRatios((r) => ({ ...r, [page]: h / w })) }} className="block w-full select-none rounded-md bg-white shadow-sm ring-1 ring-border" />
              {ratios[page] !== undefined && <InkLayer strokes={ink[page]} ratio={ratios[page]} />}
              {placed.map(({ n, y, x }) => (
                <Pin key={n.key} n={n} still={inking} active={active === n.key} style={{ top: `${y * 100}%`, ...(x !== undefined ? { left: `${x * 100}%` } : { right: `${0.25 + 1.9 * (shift.get(n.key) ?? 0)}rem` }) }}
                  onClick={() => onActive(active === n.key ? null : n.key)}
                  onDrag={(pos) => setDrag(pos ? { key: n.key, ...pos } : null)}
                  onDrop={(pos) => { setDrag(null); onMove(n.key, pos) }} />
              ))}
              <figcaption className="pointer-events-none absolute bottom-1 left-1/2 -translate-x-1/2 rounded bg-card/80 px-1.5 text-[11px] text-muted-foreground">Page {page}</figcaption>
            </div>
            {showNotes && placed.length > 0 && (
              <Margin items={placed} active={active} onActive={onActive} onPlacing={onPlacing} />
            )}
          </figure>
        )
      })}
    </div>
  )
}

/** A numbered pin on the page; drag it to move the comment (to another page too). */
function Pin({ n, active, still, style, onClick, onDrag, onDrop }: {
  n: CopyNote; active: boolean; still: boolean; style: React.CSSProperties; onClick: () => void
  onDrag: (pos: { page: number; x: number; y: number } | null) => void; onDrop: (a: Anchor) => void
}) {
  const start = useRef<{ x: number; y: number; moved: boolean } | null>(null)
  function at(e: React.PointerEvent) {
    const el = document.elementsFromPoint(e.clientX, e.clientY).find((x) => (x as HTMLElement).dataset?.pageImg) as HTMLElement | undefined
    if (!el) return null
    const r = el.getBoundingClientRect()
    return { page: Number(el.dataset.pageImg), x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) }
  }
  return (
    <button type="button" data-pin={n.key} style={style}
      aria-label={`${n.title}${n.score ? ` : ${n.score}` : ''}. Glisser pour déplacer`} title={`${n.title}${n.score ? ` · ${n.score}` : ''}\n${n.text}`}
      className={cn('absolute z-10 grid h-6 min-w-6 -translate-y-1/2 cursor-grab touch-none place-items-center rounded-full px-1.5 text-[11px] font-semibold shadow-md ring-4 transition-transform active:cursor-grabbing',
        TONE[n.tone], still && 'pointer-events-none opacity-70', style.left !== undefined && '-translate-x-1/2', active && 'scale-125 outline-2 outline-offset-2 outline-primary', n.flagged && 'outline-dashed outline-2 outline-warning')}
      onPointerDown={(e) => { e.stopPropagation(); (e.target as HTMLElement).setPointerCapture(e.pointerId); start.current = { x: e.clientX, y: e.clientY, moved: false } }}
      onPointerMove={(e) => {
        if (!start.current) return
        if (!start.current.moved && Math.hypot(e.clientX - start.current.x, e.clientY - start.current.y) < 4) return
        start.current.moved = true
        const p = at(e)
        if (p) onDrag(p)
      }}
      onPointerUp={(e) => {
        const s = start.current
        start.current = null
        if (!s?.moved) { onClick(); return }
        const p = at(e)
        if (p) onDrop({ page: p.page, x: Math.round(p.x * 1000) / 1000, y: Math.round(p.y * 1000) / 1000 })
        else onDrag(null)
      }}
      onClick={(e) => e.stopPropagation()}>
      {n.label}
    </button>
  )
}

/** The comments of one page, in its margin, each as near as it can be to the height of its pin. */
function Margin({ items, active, onActive, onPlacing }: {
  items: { n: CopyNote; y: number }[]; active: string | null; onActive: (k: string | null) => void; onPlacing: (k: string | null) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const [h, setH] = useState(0)
  useLayoutEffect(() => {
    const el = box.current?.parentElement?.firstElementChild as HTMLElement | null
    if (!el) return
    const ro = new ResizeObserver(() => setH(el.getBoundingClientRect().height))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  // push each bubble below the previous one so none overlaps
  useLayoutEffect(() => {
    let bottom = 0
    for (const child of Array.from(box.current?.children ?? []) as HTMLElement[]) {
      const want = Number(child.dataset.y) * h - 12
      const top = Math.max(want, bottom)
      child.style.top = `${top}px`
      bottom = top + child.offsetHeight + 6
    }
    if (box.current) box.current.style.minHeight = `${bottom}px`
  })
  return (
    <div ref={box} data-margin className="relative w-56 shrink-0 self-stretch max-sm:hidden">
      {items.map(({ n, y }) => (
        <Bubble key={n.key} n={n} y={y} active={active === n.key} onActive={onActive} onPlacing={onPlacing} />
      ))}
    </div>
  )
}

function Bubble({ n, y, active, onActive, onPlacing, className }: {
  n: CopyNote; y?: number; active: boolean; onActive: (k: string | null) => void; onPlacing: (k: string | null) => void; className?: string
}) {
  return (
    <div data-y={y} data-note={n.key} onClick={(e) => { e.stopPropagation(); if (!active) onActive(n.key) }}
      className={cn('rounded-lg border border-l-4 bg-card p-2 text-xs shadow-sm transition-shadow', y !== undefined && 'absolute inset-x-0', BORDER[n.tone],
        active ? 'z-20 shadow-lg ring-2 ring-primary/40' : 'cursor-pointer hover:shadow-md', className)}>
      <div className="flex items-start gap-1.5">
        <span className={cn('grid h-4 min-w-4 shrink-0 place-items-center rounded-full px-1 text-[10px] font-semibold', TONE[n.tone])}>{n.label}</span>
        <span className="min-w-0 flex-1 font-medium leading-4">{n.title}</span>
        <span className="shrink-0 font-semibold tabular-nums">{n.score}</span>
      </div>
      {active && n.editor
        ? <div className="mt-2 space-y-2" onClick={(e) => e.stopPropagation()}>
            {n.editor}
            <div className="flex justify-between">
              <button className="flex cursor-pointer items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground" onClick={() => onPlacing(n.key)}><Move className="h-3 w-3" />Déplacer</button>
              <button className="cursor-pointer text-[11px] text-muted-foreground hover:text-foreground" onClick={() => onActive(null)}>Fermer</button>
            </div>
          </div>
        : <>
            {n.voice && <div className="mt-1.5" onClick={(e) => e.stopPropagation()}>{n.voice}</div>}
            {n.text && <p className="mt-1 line-clamp-4 whitespace-pre-line text-muted-foreground">{n.text}</p>}
          </>}
    </div>
  )
}

/* ------------------------------------------------------------------ sheets: the workbook as a grid */
const gridCache = new Map<string, SheetGrid>()

function SheetView({ job, file, notes, showNotes, active, onActive, placing, onPlaceAt, onPlacing }: {
  job: Job; file: string; notes: CopyNote[]; showNotes: boolean; active: string | null; onActive: (k: string | null) => void
  placing: boolean; onPlaceAt: (a: Anchor) => void; onPlacing: (k: string | null) => void
}) {
  const ck = `${job.id}/${file}`
  const [grid, setGrid] = useState<SheetGrid | null>(gridCache.get(ck) ?? null)
  const [error, setError] = useState('')
  const [sheet, setSheet] = useState(0)
  const [cell, setCell] = useState<string>('')
  const [objects, setObjects] = useState(true)
  const table = useRef<HTMLTableElement>(null)
  useEffect(() => {
    if (gridCache.has(ck)) return
    correction.sheet(job.id, file).then((g) => { gridCache.set(ck, g); setGrid(g) }).catch((e) => setError((e as Error).message))
  }, [ck, job.id, file])
  const mine = notes.filter((n) => n.anchor?.file === file)
  // the sheet of the comment chosen elsewhere
  useEffect(() => {
    const n = mine.find((x) => x.key === active)
    if (!n || !grid) return
    const i = grid.sheets.findIndex((s) => s.name === n.anchor?.sheet)
    if (i >= 0 && i !== sheet) setSheet(i)
  }, [active, grid]) // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <div className="p-6 text-center text-sm text-danger">{error}</div>
  if (!grid) return <div className="grid h-40 place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
  const s = grid.sheets[sheet] ?? grid.sheets[0]
  if (!s) return <div className="p-6 text-center text-sm text-muted-foreground">Classeur vide</div>
  const here = mine.filter((n) => (n.anchor?.sheet || grid.sheets[0]?.name) === s.name)
  const byCell = new Map<string, CopyNote[]>()
  for (const n of here) byCell.set(n.anchor!.cell!, [...(byCell.get(n.anchor!.cell!) ?? []), n])
  const drawings = s.drawings ?? []
  // the grid reaches as far as the charts and text boxes placed beyond the data
  const reach = drawings.map((d) => d.to ? [d.to.col + 2, d.to.row + 2] : [d.from.col + Math.ceil((d.size?.w ?? 480) / 64) + 2, d.from.row + Math.ceil((d.size?.h ?? 280) / 21) + 2])
  const width = Math.min(200, Math.max(1, ...s.rows.map((r) => r.length), ...reach.map((r) => r[0])))
  const nRows = Math.min(1000, Math.max(s.rows.length, ...reach.map((r) => r[1])))
  const rows = s.rows.length >= nRows ? s.rows : [...s.rows, ...Array.from({ length: nRows - s.rows.length }, () => [] as string[])]
  const [cc, rr] = (() => { const m = /^([A-Z]+)(\d+)$/.exec(cell); return m ? [m[1], Number(m[2])] : ['', 0] })()
  const ci = cc ? cc.split('').reduce((a, ch) => a * 26 + ch.charCodeAt(0) - 64, 0) : 0
  const value = rr ? s.rows[rr - 1]?.[ci - 1] ?? '' : ''
  return (
    <div className="flex min-h-full flex-col bg-card">
      <div className="sticky top-0 z-20 flex items-center gap-2 border-b bg-card px-2 py-1 font-mono text-xs">
        <span className="w-14 shrink-0 rounded border px-1.5 py-0.5 text-center text-muted-foreground">{cell || ' '}</span>
        <span className="text-muted-foreground">ƒx</span>
        <span className="min-w-0 flex-1 truncate" title={s.formulas[cell] ?? value}>{s.formulas[cell] ?? value}</span>
        {s.formulas[cell] && value && value !== s.formulas[cell] && <span className="shrink-0 text-muted-foreground">= {value}</span>}
        {drawings.length > 0 && (
          <button type="button" onClick={() => setObjects((v) => !v)} aria-pressed={objects}
            title={objects ? 'Cacher les graphiques et zones de texte pour voir les cellules dessous' : 'Afficher les graphiques et zones de texte'}
            className={cn('flex shrink-0 cursor-pointer items-center gap-1 rounded px-1.5 py-0.5 font-sans', objects ? 'bg-accent text-foreground' : 'text-muted-foreground hover:text-foreground')}>
            <BarChart3 className="h-3.5 w-3.5" />{drawings.length} objet{drawings.length > 1 ? 's' : ''}
          </button>
        )}
      </div>
      <div className="flex min-h-0 flex-1 items-start">
        <div className="min-w-0 flex-1 overflow-auto">
          <div className="relative w-max">
          <table ref={table} className="border-separate border-spacing-0 font-mono text-xs">
            <thead>
              <tr>
                <th className="sticky left-0 top-0 z-10 w-10 border-b border-r bg-muted" />
                {Array.from({ length: width }, (_, j) => (
                  <th key={j} className={cn('sticky top-0 min-w-16 border-b border-r bg-muted px-2 py-0.5 text-center font-medium text-muted-foreground', ci === j + 1 && 'bg-accent text-foreground')}>{colLetter(j + 1)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i}>
                  <th className={cn('sticky left-0 border-b border-r bg-muted px-1.5 text-right font-medium text-muted-foreground', rr === i + 1 && 'bg-accent text-foreground')}>{i + 1}</th>
                  {Array.from({ length: width }, (_, j) => {
                    const ref = `${colLetter(j + 1)}${i + 1}`
                    const v = row[j] ?? ''
                    const ns = byCell.get(ref)
                    const f = s.formulas[ref]
                    const num = v !== '' && !Number.isNaN(Number(v))
                    return (
                      <td key={j} data-pin={ns?.[0]?.key}
                        onClick={() => { setCell(ref); if (placing) onPlaceAt({ file, sheet: s.name, cell: ref }); else if (ns) onActive(ns[0].key) }}
                        title={f ? `${ref} ${f}` : undefined}
                        className={cn('relative max-w-48 cursor-cell truncate border-b border-r px-2 py-0.5', num && 'text-right tabular-nums', f && 'text-primary',
                          cell === ref && 'outline-2 -outline-offset-2 outline-primary', ns && 'bg-warning/15 pr-5', ns?.some((n) => n.key === active) && 'outline-2 -outline-offset-2 outline-warning')}>
                        {v}
                        {ns && <span className={cn('absolute right-0 top-0 grid h-3.5 min-w-3.5 place-items-center rounded-bl px-0.5 text-[9px] font-semibold', TONE[ns[0].tone])}>{ns.map((n) => n.label).join(',')}</span>}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          {objects && drawings.length > 0 && <DrawingLayer table={table} drawings={drawings} sheet={s.name} />}
          </div>
          {s.truncated && <p className="p-2 text-xs text-muted-foreground">Feuille tronquée : {s.n_rows} lignes × {s.n_cols} colonnes, seules les premières sont affichées.</p>}
          {grid.charts.length > 0 && !grid.sheets.some((x) => x.drawings?.length) && (
            <div className="space-y-1.5 border-t p-3 font-sans text-xs">
              <div className="font-medium">Graphiques du classeur</div>
              {grid.charts.map((c, i) => <pre key={i} className="whitespace-pre-wrap rounded-md bg-muted p-2 font-sans text-muted-foreground">{c}</pre>)}
            </div>
          )}
        </div>
        {showNotes && here.length > 0 && (
          <div className="sticky top-8 w-56 shrink-0 space-y-2 border-l bg-muted/40 p-2 font-sans">
            {here.map((n) => (
              <div key={n.key}>
                <button className="mb-0.5 cursor-pointer font-mono text-[10px] text-muted-foreground hover:text-foreground" onClick={() => { setCell(n.anchor!.cell!); onActive(n.key) }}>{n.anchor!.cell}</button>
                <Bubble n={n} active={active === n.key} onActive={onActive} onPlacing={onPlacing} />
              </div>
            ))}
          </div>
        )}
      </div>
      {grid.sheets.length > 1 && (
        <div role="tablist" aria-label="Feuilles" className="sticky bottom-0 z-20 flex gap-0.5 overflow-x-auto border-t bg-muted px-1 pt-0.5 font-sans text-xs">
          {grid.sheets.map((x, i) => {
            const n = mine.filter((m) => m.anchor?.sheet === x.name).length
            return (
              <button key={x.name} role="tab" aria-selected={i === sheet} onClick={() => { setSheet(i); setCell('') }}
                className={cn('cursor-pointer rounded-b-md px-3 py-1', i === sheet ? 'bg-card font-medium shadow-sm' : 'text-muted-foreground hover:text-foreground')}>
                {x.name}{n ? <span className="ml-1 rounded-full bg-warning/20 px-1 text-[10px] text-warning">{n}</span> : null}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}

/** The charts, text boxes and pictures of a sheet, over its cells where the student placed them. */
function DrawingLayer({ table, drawings, sheet }: { table: React.RefObject<HTMLTableElement | null>; drawings: SheetDrawing[]; sheet: string }) {
  const [grid, setGrid] = useState<{ cols: number[]; rows: number[] } | null>(null)
  useLayoutEffect(() => {
    const t = table.current
    if (!t) return
    const measure = () => {
      const ths = Array.from(t.tHead?.rows[0]?.cells ?? []).slice(1)
      const trs = Array.from(t.tBodies[0]?.rows ?? [])
      const end = (el?: HTMLElement) => (el ? el.offsetLeft + el.offsetWidth : 0)
      setGrid({ cols: [...ths.map((c) => c.offsetLeft), end(ths.at(-1))], rows: [...trs.map((r) => r.offsetTop), trs.length ? trs.at(-1)!.offsetTop + trs.at(-1)!.offsetHeight : 0] })
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(t)
    return () => ro.disconnect()
  }, [table, sheet, drawings])
  if (!grid) return null
  const at = (axis: number[], i: number, off: number, step: number) => (i < axis.length ? axis[i] : axis[axis.length - 1] + (i - axis.length + 1) * step) + off / 9525
  return (
    <>
      {drawings.map((d, k) => {
        const x = at(grid.cols, d.from.col, d.from.col_off, 64), y = at(grid.rows, d.from.row, d.from.row_off, 21)
        const w = d.to ? at(grid.cols, d.to.col, d.to.col_off, 64) - x : d.size?.w ?? 480
        const h = d.to ? at(grid.rows, d.to.row, d.to.row_off, 21) - y : d.size?.h ?? 280
        const box = { left: x, top: y, width: Math.max(40, w), height: Math.max(24, h) }
        if (d.kind === 'chart' && d.chart) return (
          <div key={k} className="absolute z-[5] overflow-hidden rounded border bg-white font-sans shadow-sm" style={box} title={`Graphique (${d.chart.type_label})`}>
            <SheetChart chart={d.chart} width={box.width - 2} height={box.height - 2} />
          </div>
        )
        if (d.kind === 'image' && d.src) return <img key={k} src={d.src} alt="Image du classeur" className="absolute z-[5] object-contain" style={box} />
        return (
          <div key={k} className="absolute z-[5] overflow-auto whitespace-pre-wrap rounded border border-foreground/30 p-1.5 font-sans text-[11px] leading-snug text-foreground shadow-sm"
            style={{ ...box, background: d.fill || 'var(--color-card, white)' }}>{d.text}</div>
        )
      })}
    </>
  )
}
