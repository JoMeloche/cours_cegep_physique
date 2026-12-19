/* Barème typed by the teacher, for an exam the app did not generate: questions, parts, expected answers, points.
   A part with a number is graded automatically (tolerance of the settings); a part with a criterion is graded by hand.
   A wrong final answer still earns the steps of its démarche that the AI saw done (generic démarche by default). */
import { CircleDot, ImageIcon, ListChecks, Plus, Trash2, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Segmented } from '@/components/ui/switch'
import type { TypedKey, TypedPart, TypedQuestion } from '@/lib/correction'
import { cn } from '@/lib/utils'
import { StepsEditor } from '@/components/StepsEditor'

export interface EditPart extends TypedPart { manual?: boolean }
export interface EditQuestion extends Omit<TypedQuestion, 'parts'> { parts: EditPart[] }
export type EditKey = { questions: EditQuestion[] }

const LETTERS = 'ABCDEFGH'
const num = (x: number | string | null | undefined) => {
  const v = typeof x === 'number' ? x : Number(String(x ?? '').replace(/\s/g, '').replace(',', '.'))
  return Number.isFinite(v) ? v : 0
}
const fmt = (x: number) => (Number.isInteger(x) ? String(x) : String(Math.round(x * 100) / 100).replace('.', ','))
const shown = (v: number | string | null | undefined) => (v === null || v === undefined ? '' : String(v).replace('.', ','))

export const newPart = (): EditPart => ({ label: '', value: '', unit: '', points: 1, criteria: '' })
export const newQuestion = (): EditQuestion => ({ title: '', type: 'developpement', points: 1, answer: '', n_choices: 4, parts: [newPart()] })
export const emptyKey = (): EditKey => ({ questions: [newQuestion()] })

/** The barème saved on the server, ready to edit (numbers shown with a comma, manual parts recognized). */
export function toEdit(k: TypedKey | undefined): EditKey {
  if (!k?.questions?.length) return emptyKey()
  return {
    questions: k.questions.map((q) => ({
      ...q, points: shown(q.points),
      parts: (q.parts ?? []).map((p) => ({ ...p, value: shown(p.value), points: shown(p.points), manual: p.value === null || p.value === '' })),
    })),
  }
}

/** What the server receives: a manual part sends no value, a numeric part no criterion. */
export function toKey(k: EditKey): TypedKey {
  return {
    questions: k.questions.map((q) => ({
      ...q,
      parts: q.type === 'conceptuel' ? [] : q.parts.map(({ manual, ...p }) => (manual ? { ...p, value: '' } : { ...p, criteria: '' })),
    })),
  }
}

export function keyTotal(k: EditKey): number {
  return k.questions.reduce((s, q) => s + (q.type === 'conceptuel' ? num(q.points) : q.parts.reduce((t, p) => t + num(p.points), 0)), 0)
}

export function BaremeEditor({ value, onChange }: { value: EditKey; onChange: (k: EditKey) => void }) {
  const qs = value.questions
  const setQ = (i: number, patch: Partial<EditQuestion>) => onChange({ questions: qs.map((q, j) => (j === i ? { ...q, ...patch } : q)) })
  const setP = (i: number, k: number, patch: Partial<EditPart>) => setQ(i, { parts: qs[i].parts.map((p, j) => (j === k ? { ...p, ...patch } : p)) })
  const total = keyTotal(value)
  return (
    <div className="space-y-3">
      {qs.map((q, i) => {
        const qPts = q.type === 'conceptuel' ? num(q.points) : q.parts.reduce((t, p) => t + num(p.points), 0)
        return (
          <div key={i} className="rounded-xl border bg-card">
            <div className="flex flex-wrap items-center gap-2 border-b bg-muted/40 px-3 py-2">
              <span className="text-sm font-semibold">Question {i + 1}</span>
              <Segmented value={q.type} aria-label={`Type de la question ${i + 1}`} className="text-xs"
                onChange={(t) => setQ(i, { type: t, parts: t === 'developpement' && !q.parts.length ? [newPart()] : q.parts })}
                options={[{ value: 'developpement', label: <span className="flex items-center gap-1 text-xs"><ListChecks className="h-3.5 w-3.5" />Développement</span> },
                          { value: 'conceptuel', label: <span className="flex items-center gap-1 text-xs"><CircleDot className="h-3.5 w-3.5" />Choix multiple</span> }]} />
              <span className="ml-auto text-xs font-medium tabular-nums text-muted-foreground">{fmt(qPts)} pt{qPts > 1 ? 's' : ''}</span>
              <Button variant="ghost" size="icon" className="h-7 w-7" aria-label={`Retirer la question ${i + 1}`} disabled={qs.length < 2}
                onClick={() => onChange({ questions: qs.filter((_, j) => j !== i) })}><Trash2 className="h-3.5 w-3.5" /></Button>
            </div>
            <div className="space-y-2.5 p-3">
              <Input aria-label={`Titre de la question ${i + 1}`} placeholder="Titre ou sujet (aide l'IA à repérer la question, facultatif)"
                value={q.title} onChange={(e) => setQ(i, { title: e.target.value })} />
              {q.context && (
                <div className="flex items-start gap-1.5 rounded-md bg-muted/60 px-2.5 py-1.5 text-xs text-muted-foreground">
                  <ImageIcon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                  <span className="min-w-0 flex-1"><span className="font-medium text-foreground">Figure ou données lues dans l’examen : </span>{q.context}</span>
                  <button type="button" aria-label="Retirer cette note" className="cursor-pointer hover:text-foreground" onClick={() => setQ(i, { context: '' })}><X className="h-3 w-3" /></button>
                </div>
              )}
              {q.type === 'conceptuel' ? (
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
                  <span className="flex items-center gap-1.5">
                    <span className="text-xs text-muted-foreground">Choix</span>
                    <Input aria-label="Nombre de choix" type="number" min={2} max={8} className="h-8 w-14 px-2 text-right"
                      value={q.n_choices} onChange={(e) => { const n = Math.max(2, Math.min(8, Number(e.target.value) || 4)); setQ(i, { n_choices: n, answer: LETTERS.indexOf(q.answer) < n ? q.answer : '' }) }} />
                  </span>
                  <span className="flex items-center gap-1.5" role="radiogroup" aria-label="Bonne réponse">
                    <span className="text-xs text-muted-foreground">Bonne réponse</span>
                    {LETTERS.slice(0, q.n_choices).split('').map((l) => (
                      <button key={l} type="button" role="radio" aria-checked={q.answer === l} onClick={() => setQ(i, { answer: l })}
                        className={cn('grid h-8 w-8 cursor-pointer place-items-center rounded-full border text-xs font-semibold transition-colors',
                          q.answer === l ? 'border-primary bg-primary text-primary-foreground' : 'hover:bg-muted')}>{l}</button>
                    ))}
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="text-xs text-muted-foreground">Points</span>
                    <Input aria-label="Points" inputMode="decimal" className="h-8 w-16 px-2 text-right tabular-nums" value={q.points} onChange={(e) => setQ(i, { points: e.target.value })} />
                  </span>
                </div>
              ) : (
                <>
                  <div className="hidden grid-cols-[1.5rem_minmax(0,1fr)_minmax(0,1.6fr)_4rem_2rem] gap-2 px-0.5 text-[11px] uppercase tracking-wide text-muted-foreground sm:grid">
                    <span /><span>Ce qui est demandé</span><span>Réponse attendue</span><span className="text-right">Points</span><span />
                  </div>
                  {q.parts.map((p, k) => (
                    <div key={k} className="grid grid-cols-[1.5rem_minmax(0,1fr)_4rem_2rem] items-start gap-2 sm:grid-cols-[1.5rem_minmax(0,1fr)_minmax(0,1.6fr)_4rem_2rem]">
                      <span className="pt-2 text-sm text-muted-foreground">{'abcdefghijklmno'[k]})</span>
                      <Input aria-label={`Partie ${'abcdefghijklmno'[k]} : ce qui est demandé`} className="h-8" placeholder="ex. Période"
                        value={p.label} onChange={(e) => setP(i, k, { label: e.target.value })} />
                      <div className="col-span-3 col-start-2 row-start-2 space-y-1 sm:col-span-1 sm:col-start-auto sm:row-start-auto">
                        {p.manual
                          ? <Input aria-label="Critère de correction" className="h-8" placeholder="Ce que vous attendez (corrigé à la main)"
                              value={p.criteria} onChange={(e) => setP(i, k, { criteria: e.target.value })} />
                          : <div className="flex gap-1.5">
                              <Input aria-label="Valeur attendue" inputMode="decimal" className="h-8 font-mono text-xs" placeholder="ex. 3,2e4 ou 3,2 × 10^4"
                                value={p.value ?? ''} onChange={(e) => setP(i, k, { value: e.target.value })} />
                              <Input aria-label="Unité" className="h-8 w-20 font-mono text-xs" placeholder="unité" value={p.unit} onChange={(e) => setP(i, k, { unit: e.target.value })} />
                            </div>}
                        <button type="button" className="cursor-pointer text-[11px] text-primary hover:underline" onClick={() => setP(i, k, { manual: !p.manual })}>
                          {p.manual ? 'Une valeur numérique à la place (corrigée automatiquement)' : 'Pas de nombre ? Un critère à corriger à la main'}
                        </button>
                        <StepsEditor steps={p.steps ?? []} onChange={(steps) => setP(i, k, { steps })} max={num(p.points)} generic={!p.manual} />
                      </div>
                      <Input aria-label="Points" inputMode="decimal" className="h-8 px-2 text-right tabular-nums" value={p.points} onChange={(e) => setP(i, k, { points: e.target.value })} />
                      <Button variant="ghost" size="icon" className="h-8 w-8" aria-label={`Retirer la partie ${'abcdefghijklmno'[k]}`} disabled={q.parts.length < 2}
                        onClick={() => setQ(i, { parts: q.parts.filter((_, j) => j !== k) })}><Trash2 className="h-3.5 w-3.5" /></Button>
                    </div>
                  ))}
                  {q.parts.length < 15 && <Button variant="ghost" size="sm" onClick={() => setQ(i, { parts: [...q.parts, newPart()] })}><Plus className="h-4 w-4" />Partie</Button>}
                </>
              )}
            </div>
          </div>
        )
      })}
      <div className="flex items-center justify-between">
        <Button variant="outline" size="sm" onClick={() => onChange({ questions: [...qs, newQuestion()] })} disabled={qs.length >= 80}><Plus className="h-4 w-4" />Question</Button>
        <span className="text-sm">Total : <strong className="tabular-nums">{fmt(total)}</strong> point{total > 1 ? 's' : ''}</span>
      </div>
    </div>
  )
}
