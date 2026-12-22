import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { AlertTriangle, CalendarPlus, FileUp, Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { api, type Course, type IcsImport } from '@/lib/api'
import { cn } from '@/lib/utils'

const NAME_RE = /^[A-Za-z0-9_-]{1,40}$/

/** An échéancier made from an agenda file (.ics): read without AI, reviewed here, then saved as a new échéancier. */
export function IcsImportDialog({ open, onOpenChange, courses, initialCourse, teacher, onDone }: {
  open: boolean; onOpenChange: (v: boolean) => void; courses: Course[]; initialCourse?: string; teacher?: string
  onDone: (course: string, name: string) => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [course, setCourse] = useState('')
  const [r, setR] = useState<IcsImport | null>(null)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState<'read' | 'save' | null>(null)
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const seq = useRef(0)
  useEffect(() => {
    if (!open) return
    seq.current++
    setFile(null); setR(null); setName(''); setBusy(null)
    setCourse((initialCourse && courses.some((c) => c.code === initialCourse) ? initialCourse : courses[0]?.code) ?? '')
  }, [open]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (open && !course && courses.length) setCourse(courses[0].code) }, [open, course, courses])

  /** Read the file with these choices; without them, the server picks the course and the calendar. */
  async function read(f: File, c: string, opts: { calendar?: string; series?: string[] } = {}) {
    const n = ++seq.current
    setBusy('read')
    try {
      const x = await api.readIcs(f, c, opts)
      if (n !== seq.current) return
      setFile(f); setR(x); setName(x.plan.name)
    } catch (e) {
      if (n === seq.current) toast.error((e as Error).message)
    } finally { if (n === seq.current) setBusy(null) }
  }
  const pick = (f: File | undefined) => { if (f && course) { setR(null); read(f, course) } }
  const selected = r?.series.filter((s) => s.selected).map((s) => s.key) ?? []
  function toggle(key: string) {
    if (!file || !r) return
    const series = selected.includes(key) ? selected.filter((k) => k !== key) : [...selected, key]
    if (series.length) read(file, course, { series })
  }

  async function save() {
    if (!r) return
    setBusy('save')
    try {
      const mine = (await api.plans()).some((p) => p.course === r.plan.course && p.name === name)
      if (mine) throw new Error(`Un échéancier ${r.plan.course} · ${name} existe déjà : choisissez un autre nom.`)
      if (r.new_calendar) await api.saveCalendar(r.new_calendar)
      await api.saveCoursePlan({ ...r.plan, name, teacher: teacher || undefined })
      toast.success(`Échéancier ${name} créé`, { description: 'Relisez les séances avant de le distribuer.' })
      onDone(r.plan.course, name); onOpenChange(false)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  const rows = r?.schedule.rows.filter((x) => x.status !== 'free') ?? []
  const warnings = r ? [...r.warnings, ...r.schedule.warnings] : []
  const n = r?.plan.sessions.length ?? 0
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Importer un agenda (.ics)" className="max-w-3xl"
      description="Un calendrier exporté de Google Agenda, Outlook, Apple Calendrier ou CourseGen devient un nouvel échéancier : l'horaire de la semaine, les séances et leurs dates. Sans IA, et rien n'est enregistré avant votre accord.">
      <div className="space-y-4">
        <Field label="Cours"><Select value={course} onChange={(c) => { setCourse(c); if (file) read(file, c) }}
          options={courses.map((c) => ({ value: c.code, label: c.full_title ? `${c.code} · ${c.full_title}` : c.code }))} /></Field>
        <input ref={input} type="file" accept=".ics,.ical,.zip,text/calendar" className="hidden" onChange={(e) => { pick(e.target.files?.[0]); e.target.value = '' }} />
        <button type="button" onClick={() => input.current?.click()} disabled={!course || busy === 'save'}
          onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); pick(e.dataTransfer.files[0]) }}
          className={cn('flex w-full cursor-pointer items-center gap-3 rounded-lg border border-dashed px-4 py-4 text-left text-sm hover:bg-muted', dragging && 'border-primary bg-primary/5')}>
          {busy === 'read' ? <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /> : <FileUp className="h-5 w-5 text-muted-foreground" />}
          <span className="min-w-0 flex-1 truncate">{file ? file.name : 'Choisir un fichier .ics, ou le glisser ici'}</span>
          {file && <span className="text-xs text-primary">Changer</span>}
        </button>

        {r && file && <>
          {r.series.length > 1 && (
            <fieldset className="space-y-1.5" disabled={!!busy}>
              <legend className="mb-1.5 text-sm font-medium">Événements du cours dans ce fichier</legend>
              {r.series.map((s) => (
                <label key={s.key} className="flex cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2 text-sm hover:bg-muted/60">
                  <input type="checkbox" className="mt-0.5 accent-[var(--color-primary)]" checked={s.selected} onChange={() => toggle(s.key)} />
                  <span className="min-w-0 flex-1"><span className="font-medium">{s.label}</span>
                    <span className="block truncate text-xs text-muted-foreground">{s.examples.join(' · ')}</span></span>
                  <Badge>{s.count}</Badge>
                </label>
              ))}
            </fieldset>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Calendrier de la session" hint={r.new_calendar ? "Début, fin et congés tirés du fichier. À compléter ensuite dans l'onglet Calendrier." : 'Ce qui diffère de ce calendrier est noté pour ce groupe seulement.'}>
              <Select value={r.calendar} onChange={(calendar) => read(file, course, { calendar, series: selected })} options={r.calendars} />
            </Field>
            <Field label="Nom de l'échéancier" hint="Lettres, chiffres, - et _."><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          </div>
          {warnings.length > 0 && (
            <ul className="space-y-1.5 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2.5 text-sm">
              {warnings.map((w) => <li key={w} className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />{w}</li>)}
            </ul>
          )}
          <div className={cn('transition-opacity', busy === 'read' && 'opacity-50')}>
            <p className="mb-1.5 text-sm font-medium">{n} séance{n > 1 ? 's' : ''}
              <span className="font-normal text-muted-foreground"> · {r.plan.groups[0].meetings.map((m) =>
                `${m.day}${m.start ? ` ${m.start}` : ''} (${m.kind === 'labo' ? 'labo' : 'théorie'}${m.room ? `, ${m.room}` : ''})`).join(', ')}</span></p>
            <div className="max-h-72 overflow-auto rounded-lg border">
              <table className="w-full text-left text-sm">
                <tbody>
                  {rows.map((x, i) => (
                    <tr key={i} className={cn('border-b align-top last:border-0', x.session === null && 'text-muted-foreground')}>
                      <td className="w-28 whitespace-nowrap py-1.5 pl-3 pr-2" style={x.color ? { borderLeft: `3px solid ${x.color}` } : undefined}>{x.date_label}</td>
                      <td className="w-20 whitespace-nowrap py-1.5 pr-2">{x.slot_label}</td>
                      <td className="py-1.5 pr-3">
                        {x.session === null ? <i>{x.label}</i> : <>
                          {x.activity && <span className="font-medium">{x.activity}</span>}
                          {x.topics.length > 0 && <span className="block">{x.topics.join(' ; ')}</span>}
                          {x.due.length > 0 && <span className="block text-xs text-muted-foreground">À remettre : {x.due.join(', ')}</span>}
                          {!x.activity && !x.topics.length && <span className="text-muted-foreground">Notions à compléter</span>}
                        </>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button onClick={save} disabled={!r || !!busy || !NAME_RE.test(name)}>{busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <CalendarPlus className="h-4 w-4" />}Créer l'échéancier</Button>
        </div>
      </div>
    </Dialog>
  )
}
