/* The démarche of a part: steps that earn partial points in the correction assistée when the final answer is wrong.
   A right final answer earns all the points of the part; without steps, a numeric part gets the generic démarche. */
import { useState } from 'react'
import { ChevronDown, ChevronRight, Footprints, Plus, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

export interface EditStep { text: string; points: number | string }

export const MAX_STEPS = 8
const num = (x: number | string | null | undefined) => {
  const v = typeof x === 'number' ? x : Number(String(x ?? '').replace(/\s/g, '').replace(',', '.'))
  return Number.isFinite(v) ? v : 0
}
const fmt = (x: number) => (Number.isInteger(x) ? String(x) : String(Math.round(x * 100) / 100).replace('.', ','))
const halfDown = (x: number) => Math.floor(x * 2 + 1e-9) / 2

/** Same as the server (correction.default_steps): 40 % understanding, 40 % development, half points rounded down. */
export function defaultSteps(points: number): EditStep[] {
  if (points < 1) return []
  return [
    { text: 'Données initiales, bonnes équations ou schéma cohérent (compréhension adéquate du problème)', points: halfDown(points * 0.4) },
    { text: 'Démarche et utilisation correcte des équations', points: halfDown(points * 0.4) },
  ].filter((s) => s.points > 0)
}

export function StepsEditor({ steps, onChange, max, generic = true, label }: {
  steps: EditStep[]; onChange: (s: EditStep[]) => void; max: number
  /** false: no generic démarche applies (a part graded by hand) */
  generic?: boolean; label?: string
}) {
  const [open, setOpen] = useState(false)
  const total = steps.reduce((t, s) => t + (s.text.trim() ? num(s.points) : 0), 0)
  const over = total > max + 1e-9
  const set = (i: number, p: Partial<EditStep>) => onChange(steps.map((s, j) => (j === i ? { ...s, ...p } : s)))
  const defaults = generic ? defaultSteps(max) : []
  const summary = steps.length
    ? `${steps.length} étape${steps.length > 1 ? 's' : ''} · ${fmt(total)} pt${total >= 2 ? 's' : ''} si la réponse finale est fausse`
    : defaults.length ? `par défaut : ${defaults.map((d) => fmt(num(d.points))).join(' + ')} pt si la réponse finale est fausse` : 'aucune (pas de points partiels)'
  return (
    <div className="text-[11px]">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className={cn('flex cursor-pointer items-center gap-1 text-left text-muted-foreground hover:text-foreground', over && 'text-warning')}>
        {open ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
        <Footprints className="h-3 w-3" />
        <span>Démarche{label ? ` ${label}` : ''} : {summary}</span>
      </button>
      {open && (
        <div className="mt-1.5 space-y-1.5 rounded-lg border border-dashed p-2">
          {!steps.length && (
            <p className="text-muted-foreground">
              {defaults.length
                ? <>Sans étapes, l’application accorde {defaults.map((d) => `${fmt(num(d.points))} pt pour « ${d.text.toLowerCase()} »`).join(' et ')}. Le reste va à la réponse finale juste et à son interprétation ; une réponse finale juste vaut toujours tous les points.</>
                : 'Ajoutez les étapes qui méritent des points partiels.'}
              {defaults.length > 0 && <button type="button" className="ml-1 cursor-pointer text-primary hover:underline" onClick={() => onChange(defaults)}>Partir de celles-ci</button>}
            </p>
          )}
          {steps.map((s, i) => (
            <div key={i} className="grid grid-cols-[minmax(0,1fr)_3.5rem_1.75rem] items-center gap-1.5">
              <Input aria-label={`Étape ${i + 1} de la démarche`} className="h-7 text-xs" placeholder="ex. Bonne équation de Doppler (source qui s’approche)"
                value={s.text} onChange={(e) => set(i, { text: e.target.value })} />
              <Input aria-label={`Points de l’étape ${i + 1}`} inputMode="decimal" className="h-7 px-2 text-right text-xs tabular-nums"
                value={String(s.points).replace('.', ',')} onChange={(e) => set(i, { points: e.target.value })} />
              <Button variant="ghost" size="icon" className="h-7 w-7" aria-label={`Retirer l’étape ${i + 1}`}
                onClick={() => onChange(steps.filter((_, j) => j !== i))}><Trash2 className="h-3 w-3" /></Button>
            </div>
          ))}
          {over && <p className="text-warning">Les étapes valent {fmt(total)} pts, plus que la partie ({fmt(max)}).</p>}
          {steps.length < MAX_STEPS && (
            <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => onChange([...steps, { text: '', points: 1 }])}><Plus className="h-3.5 w-3.5" />Étape</Button>
          )}
        </div>
      )}
    </div>
  )
}

/** Steps ready to save: empty rows dropped, numbers as numbers. */
export const cleanSteps = (steps: EditStep[] | undefined) =>
  (steps ?? []).filter((s) => s.text.trim()).map((s) => ({ text: s.text.trim(), points: num(s.points) }))
