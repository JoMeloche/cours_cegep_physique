import type { ReactNode } from 'react'
import { ChevronDown, FolderSearch } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import { useStoredState } from '@/lib/nav'
import { bySession, groupByPlace, sessionLabel, sessionName, setScope, useScope, type Placed } from '@/lib/sessions'
import { cn } from '@/lib/utils'

const ALL = '__all'

/** The two filters of the pages that list work: which session, which course. The choice follows from page to page. */
export function ScopePicker({ items, noCourse }: { items: Placed[]; noCourse?: boolean }) {
  const scope = useScope()
  // the choice made on another page stays visible here, even when nothing is filed under it
  const sessions = [...new Set([...items.map((i) => i.session ?? ''), scope.session])].filter(Boolean).sort(bySession)
  const courses = [...new Set([...items.map((i) => i.course ?? ''), scope.course])].filter(Boolean).sort()
  const on = 'border-primary/50 bg-accent text-primary'
  if (!sessions.length && !courses.length) return null
  return (
    <div className="flex w-full items-center gap-2 sm:w-auto" role="group" aria-label="Session et cours affichés">
      <Select aria-label="Session affichée" className={cn('w-auto min-w-0 flex-1 sm:w-52 sm:flex-none', scope.session && on)} value={scope.session || ALL} onChange={(v) => setScope({ session: v === ALL ? '' : v })}
        options={[{ value: ALL, label: 'Toutes les sessions' }, ...sessions.map((s) => ({ value: s, label: sessionLabel(s) }))]} />
      {!noCourse && <Select aria-label="Cours affiché" className={cn('w-auto min-w-0 flex-1 sm:w-44 sm:flex-none', scope.course && on)} value={scope.course || ALL} onChange={(v) => setScope({ course: v === ALL ? '' : v })}
        options={[{ value: ALL, label: 'Tous les cours' }, ...courses.map((c) => ({ value: c, label: c }))]} />}
    </div>
  )
}

/** Nothing under the session and course chosen, but there is work elsewhere. */
export function ScopeEmpty({ what, hidden, className }: { what: string; hidden: number; className?: string }) {
  const { session, course } = useScope()
  return (
    <div className={cn('grid place-items-center gap-2 px-6 py-10 text-center', className)}>
      <FolderSearch className="h-7 w-7 text-muted-foreground" aria-hidden />
      <p className="text-sm">{what} pour {[course, session && sessionName(session)].filter(Boolean).join(', ')}.</p>
      <Button size="sm" variant="outline" onClick={() => setScope({ session: '', course: '' })}>Tout afficher ({hidden})</Button>
    </div>
  )
}

/** Items under their session, then their course. The latest session is open, the older ones are folded (the choice is kept). */
export function PlaceGroups<T extends Placed>({ id, items, noun, render, dense, noCourse = 'Sans cours' }: {
  id: string; items: T[]; noun: (n: number) => string; render: (items: T[]) => ReactNode; dense?: boolean; noCourse?: string
}) {
  const [open, setOpen] = useStoredState<Record<string, boolean>>(`plis-${id}`, {})
  const groups = groupByPlace(items)
  return (
    <div className={dense ? 'space-y-3' : 'space-y-8'}>
      {groups.map((g, i) => {
        const shown = groups.length === 1 || (open[g.session] ?? i === 0)
        const body = `${id}-${g.session || 'sans'}`
        return (
          <section key={g.session} aria-label={g.session ? sessionName(g.session) : 'Sans session'}>
            <h2>
              <button type="button" aria-expanded={shown} aria-controls={body} disabled={groups.length === 1} onClick={() => setOpen({ ...open, [g.session]: !shown })}
                className={cn('flex w-full items-center gap-2 text-left enabled:cursor-pointer enabled:hover:text-primary', dense ? 'px-1 py-1 text-sm font-semibold' : 'border-b pb-2 text-lg font-semibold')}>
                {groups.length > 1 && <ChevronDown className={cn('h-4 w-4 shrink-0 text-muted-foreground transition-transform', !shown && '-rotate-90')} aria-hidden />}
                <span>{g.session ? sessionName(g.session) : 'Sans session'}</span>
                <span className="ml-auto text-xs font-normal text-muted-foreground">{g.courses.length > 1 ? `${g.courses.length} cours · ` : ''}{noun(g.n)}</span>
              </button>
            </h2>
            {shown && (
              <div id={body} className={dense ? 'mt-1 space-y-3' : 'mt-4 space-y-6'}>
                {g.courses.map((c) => (
                  <div key={c.course}>
                    <h3 className={cn('font-medium text-muted-foreground', dense ? 'mb-1.5 px-1 text-xs' : 'mb-2 text-sm')}>{c.course || noCourse}</h3>
                    {render(c.items)}
                  </div>
                ))}
              </div>
            )}
          </section>
        )
      })}
    </div>
  )
}
