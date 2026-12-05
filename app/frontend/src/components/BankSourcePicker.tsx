import { useEffect, useState } from 'react'
import { BookMarked, Check, Sparkles, UserRound, Users } from 'lucide-react'
import { api, type BankInfo, type BankOrigin, type BankSources, type QuestionSummary } from '@/lib/api'
import { cn } from '@/lib/utils'

export const DEFAULT_SOURCES: BankSources = { integrated: true, mine: true, colleagues: false, teachers: [] }
const KEY = 'examgen.bankSources'
const ICONS: Record<BankOrigin, typeof Sparkles> = { integrated: Sparkles, mine: BookMarked, colleagues: Users }

/** The banks chosen last time (all screens share the choice, so it is set once). */
export function rememberedSources(): BankSources {
  try { return { ...DEFAULT_SOURCES, ...JSON.parse(localStorage.getItem(KEY) || '{}') } } catch { return DEFAULT_SOURCES }
}

/** Whether a listed question belongs to the chosen banks. */
export function keepSource(q: QuestionSummary, s: BankSources): boolean {
  const o = q.origin ?? (q.shared_by ? 'colleagues' : 'mine')
  if (o === 'colleagues') return s.colleagues && (!s.teachers.length || (q.shared_by_id != null && s.teachers.includes(q.shared_by_id)))
  return s[o]
}

/** Three boxes: the integrated bank, my bank, my colleagues' bank (with a teacher filter). Used wherever questions are
 *  drawn: exams, quizzes, homework, extra exercises. */
export function BankSourcePicker({ course, value, onChange }: { course?: string; value: BankSources; onChange: (v: BankSources) => void }) {
  const [info, setInfo] = useState<BankInfo | null>(null)
  useEffect(() => { api.sources(course).then(setInfo).catch(() => setInfo(null)) }, [course])
  const set = (v: BankSources) => { localStorage.setItem(KEY, JSON.stringify(v)); onChange(v) }
  const boxes = (info?.sources ?? []).filter((s) => s.available)
  const none = !value.integrated && !value.mine && !value.colleagues
  return (
    <div className="space-y-2">
      <div className={cn('grid gap-2', boxes.length >= 3 ? 'sm:grid-cols-3' : 'sm:grid-cols-2')}>
        {boxes.map((s) => {
          const on = value[s.key]
          const Icon = ICONS[s.key]
          return (
            <div key={s.key} className={cn('rounded-xl border p-3 transition-colors', on ? 'border-primary bg-primary/5' : 'bg-card')}>
              <button type="button" aria-pressed={on} onClick={() => set({ ...value, [s.key]: !on })} className="flex w-full items-start gap-2 text-left cursor-pointer" title={s.description}>
                <span className={cn('mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded border', on ? 'border-primary bg-primary text-primary-foreground' : 'border-input')}>{on && <Check className="h-3 w-3" />}</span>
                <span className="min-w-0">
                  <span className="flex items-center gap-1.5 text-sm font-medium"><Icon className="h-3.5 w-3.5 text-muted-foreground" />{s.label}</span>
                  <span className="block text-xs text-muted-foreground">{s.count} question{s.count > 1 ? 's' : ''}{s.key === 'integrated' ? ' · en partie générées par IA' : ''}</span>
                </span>
              </button>
              {s.key === 'colleagues' && on && (info?.teachers.length ?? 0) > 0 && (
                <TeacherFilter teachers={info!.teachers} value={value.teachers} onChange={(teachers) => set({ ...value, teachers })} />
              )}
            </div>
          )
        })}
      </div>
      {none && <p className="text-xs text-danger">Choisissez au moins une banque.</p>}
    </div>
  )
}

function TeacherFilter({ teachers, value, onChange }: { teachers: BankInfo['teachers']; value: number[]; onChange: (v: number[]) => void }) {
  const [open, setOpen] = useState(false)
  const label = value.length === 0 ? 'Tous les collègues' : teachers.filter((t) => value.includes(t.id)).map((t) => t.name).join(', ')
  return (
    <div className="relative mt-2">
      <button type="button" onClick={() => setOpen(!open)} className="flex h-8 w-full items-center gap-1.5 truncate rounded-md border bg-card px-2 text-left text-xs cursor-pointer" aria-haspopup="listbox" aria-expanded={open}>
        <UserRound className="h-3.5 w-3.5 shrink-0 text-muted-foreground" /><span className="truncate">{label}</span>
      </button>
      {open && (
        <div role="listbox" aria-multiselectable className="absolute z-20 mt-1 max-h-60 w-full overflow-auto rounded-md border bg-card p-1 shadow-lg" onMouseLeave={() => setOpen(false)}>
          <button type="button" className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs hover:bg-muted cursor-pointer" onClick={() => { onChange([]); setOpen(false) }}>
            <span className="w-3">{value.length === 0 && <Check className="h-3 w-3" />}</span>Tous les collègues
          </button>
          {teachers.map((t) => {
            const on = value.includes(t.id)
            return (
              <button key={t.id} type="button" role="option" aria-selected={on} className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs hover:bg-muted cursor-pointer"
                onClick={() => onChange(on ? value.filter((x) => x !== t.id) : [...value, t.id])}>
                <span className="w-3">{on && <Check className="h-3 w-3" />}</span><span className="flex-1 truncate">{t.name}</span><span className="text-muted-foreground">{t.count}</span>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
