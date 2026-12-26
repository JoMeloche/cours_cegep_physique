import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { AlertTriangle, CalendarDays, CheckCircle2, CopyPlus, FileUp, Loader2, UserRound } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import {
  api, type CalendarSummary, type CoursePackSummary, type CoursePlan, type ImportReport, type Schedule, type SharedCourse,
  type SharedCourseView,
} from '@/lib/api'
import { cn } from '@/lib/utils'

const NAME_RE = /^[A-Za-z0-9_-]{1,40}$/

/** "A26-g2" -> "H27-g2" when the calendar changes from A26 to H27. */
function suggestName(name: string, from: string, to: string) {
  const n = from && from !== to && name.startsWith(from) ? to + name.slice(from.length) : name
  return n === name ? `${name}-copie` : n
}

/* ------------------------------------------------------------------ duplicate for another semester or group */
export function DuplicateDialog({ plan, calendars, open, onOpenChange, onDone }: {
  plan: CoursePlan; calendars: CalendarSummary[]; open: boolean; onOpenChange: (v: boolean) => void
  onDone: (course: string, name: string) => void
}) {
  const [cal, setCal] = useState(plan.calendar)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (open) { setCal(plan.calendar); setName(suggestName(plan.name, plan.calendar, plan.calendar)) } }, [open, plan])
  const changeCal = (c: string) => { setCal(c); setName((n) => (n === suggestName(plan.name, plan.calendar, cal) ? suggestName(plan.name, plan.calendar, c) : n)) }
  async function go() {
    setBusy(true)
    try {
      const p = await api.duplicatePlan(plan.course, plan.name, name, cal)
      toast.success(`Échéancier ${p.name} créé`)
      onDone(p.course, p.name); onOpenChange(false)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Dupliquer l'échéancier"
      description="Les mêmes séances, l'horaire et les liens vers les labos et quiz, sous un nouveau nom. Choisissez le calendrier d'une autre session pour que tout se replace à ses dates.">
      <div className="space-y-3">
        <Field label="Calendrier"><Select value={cal} onChange={changeCal} options={calendars.filter((c) => !c.error).map((c) => ({ value: c.code, label: c.title ? `${c.code} · ${c.title}` : c.code }))} /></Field>
        <Field label="Nom du nouvel échéancier" hint="Lettres, chiffres, - et _."><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button onClick={go} disabled={busy || !NAME_RE.test(name)}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <CopyPlus className="h-4 w-4" />}Dupliquer</Button>
        </div>
      </div>
    </Dialog>
  )
}

/* ------------------------------------------------------------------ what a course holds, and what a copy does */
function Contents({ s }: { s: CoursePackSummary }) {
  const c = s.contents
  const items: [string, string, number | undefined][] = [['séance', 'séances', c.sessions], ['examen', 'examens', c.exams],
    ['question', 'questions', c.questions], ['figure', 'figures', c.figures], ['labo', 'labos', c.labs], ['quiz', 'quiz', c.quizzes], ['notes de cours', 'notes de cours', c.notes_cours]]
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.filter(([, , n]) => n).map(([one, many, n]) => <Badge key={one}>{n} {n! > 1 ? many : one}</Badge>)}
    </div>
  )
}

export function ReportView({ r, done }: { r: ImportReport; done: boolean }) {
  const q = r.questions
  const lines: string[] = []
  lines.push(`Échéancier ${r.course} · ${r.name}${r.renamed_plan ? ' (nom déjà pris : suffixe ajouté)' : ''}`)
  lines.push(r.calendar.status === 'same' ? `Calendrier ${r.calendar.code} : le vôtre, identique` :
    r.calendar.status === 'added' ? `Calendrier ${r.calendar.code} : ajouté` : `Calendrier : enregistré sous ${r.calendar.code}`)
  const ex = [r.exams.added.length && `${r.exams.added.length} ajoutée(s)`, r.exams.replaced.length && `${r.exams.replaced.length} remplacée(s)`,
    r.exams.kept.length && `${r.exams.kept.length} conservée(s) (les vôtres)`, r.exams.same.length && `${r.exams.same.length} identique(s)`].filter(Boolean)
  if (ex.length) lines.push(`Structures d'examen : ${ex.join(', ')}`)
  lines.push(`Questions : ${q.added} nouvelle(s)${q.renamed.length ? `, ${q.renamed.length} sous un autre nom` : ''}${q.same ? `, ${q.same} déjà dans votre banque` : ''}`)
  if (r.figures.added || r.figures.kept.length) lines.push(`Figures : ${r.figures.added} nouvelle(s)${r.figures.kept.length ? `, ${r.figures.kept.length} conservée(s)` : ''}`)
  if (r.files.added || r.files.kept.length) lines.push(`Labos et quiz : ${r.files.added} fichier(s) nouveau(x)${r.files.kept.length ? `, ${r.files.kept.length} conservé(s)` : ''}`)
  return (
    <div className="space-y-2 rounded-lg border p-3 text-sm">
      <p className="flex items-center gap-2 font-medium">{done ? <CheckCircle2 className="h-4 w-4 text-success" /> : null}{done ? 'Ajouté à votre banque' : 'Ce que la copie ajoutera à votre banque'}</p>
      <ul className="list-disc space-y-0.5 pl-5 text-muted-foreground">{lines.map((l) => <li key={l}>{l}</li>)}</ul>
      {r.warnings.map((w) => <p key={w} className="flex gap-2 text-warning"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{w}</p>)}
      {!done && <p className="text-xs text-muted-foreground">Rien de ce qui est déjà dans votre banque n'est écrasé.</p>}
    </div>
  )
}

function CopyOptions({ r, name, setName, replace, setReplace }: {
  r: ImportReport; name: string; setName: (v: string) => void; replace: boolean; setReplace: (v: boolean) => void
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Nom de votre échéancier" hint="Laissez vide pour garder ce nom"><Input value={name} placeholder={r.name} onChange={(e) => setName(e.target.value)} /></Field>
      {r.exams.kept.length > 0 && (
        <label className="flex items-center gap-2 self-end pb-2 text-sm">
          <Switch checked={replace} onChange={setReplace} aria-label="Remplacer mes structures d'examen" />Remplacer mes structures d'examen
        </label>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ import a .cours file */
export function ImportCourseDialog({ open, onOpenChange, onDone }: {
  open: boolean; onOpenChange: (v: boolean) => void; onDone: (course: string, name: string) => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [info, setInfo] = useState<{ summary: CoursePackSummary; report: ImportReport } | null>(null)
  const [done, setDone] = useState<ImportReport | null>(null)
  const [name, setName] = useState('')
  const [replace, setReplace] = useState(false)
  const [busy, setBusy] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => { if (open) { setFile(null); setInfo(null); setDone(null); setName(''); setReplace(false) } }, [open])

  async function pick(f: File | undefined) {
    if (!f) return
    setFile(f); setInfo(null); setBusy(true)
    try { setInfo(await api.inspectCourse(f)) } catch (e) { toast.error((e as Error).message); setFile(null) } finally { setBusy(false) }
  }
  async function go() {
    if (!file) return
    setBusy(true)
    try { setDone(await api.importCourse(file, { name: name.trim() || undefined, replace_exams: replace })) }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const s = info?.summary
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Importer un cours" className="max-w-xl"
      description="Un fichier .cours exporté par vous ou un collègue : l'échéancier, son calendrier, les structures d'examen, les questions, les figures, les labos et les quiz.">
      <div className="space-y-4">
        <input ref={input} type="file" accept=".cours,application/zip" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />
        {!done && (
          <button type="button" onClick={() => input.current?.click()}
            className="flex w-full items-center gap-3 rounded-lg border border-dashed px-4 py-4 text-left text-sm hover:bg-muted cursor-pointer">
            {busy && !info ? <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /> : <FileUp className="h-5 w-5 text-muted-foreground" />}
            <span className="flex-1">{file ? file.name : 'Choisir un fichier .cours'}</span>
            {file && <span className="text-xs text-primary">Changer</span>}
          </button>
        )}
        {s && (
          <div className="space-y-2">
            <div>
              <p className="font-medium">{s.course}{s.title ? ` · ${s.title}` : ''}</p>
              <p className="text-xs text-muted-foreground">
                {[s.calendar_title || s.calendar, s.author && `par ${s.author}`, s.created && new Date(s.created).toLocaleDateString('fr-CA')].filter(Boolean).join(' · ')}
              </p>
            </div>
            <Contents s={s} />
          </div>
        )}
        {info && !done && <CopyOptions r={info.report} name={name} setName={setName} replace={replace} setReplace={setReplace} />}
        {(done || info) && <ReportView r={done ?? info!.report} done={!!done} />}
        <div className="flex justify-end gap-2">
          {done ? <Button onClick={() => { onDone(done.course, done.name); onOpenChange(false) }}>Ouvrir l'échéancier</Button> : <>
            <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
            <Button onClick={go} disabled={!info || busy || (!!name && !NAME_RE.test(name))}>{busy && info ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}Importer</Button>
          </>}
        </div>
      </div>
    </Dialog>
  )
}

/* ------------------------------------------------------------------ courses colleagues shared with me */
export function SharedCoursesDialog({ open, onOpenChange, onDone }: {
  open: boolean; onOpenChange: (v: boolean) => void; onDone: (course: string, name: string) => void
}) {
  const [list, setList] = useState<SharedCourse[] | null>(null)
  const [sel, setSel] = useState<SharedCourse | null>(null)
  const [view, setView] = useState<SharedCourseView | null>(null)
  const [schedule, setSchedule] = useState<Schedule | null>(null)
  const [done, setDone] = useState<ImportReport | null>(null)
  const [name, setName] = useState('')
  const [replace, setReplace] = useState(false)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!open) return
    setList(null); setSel(null); setView(null); setDone(null)
    api.sharedCourses().then(setList).catch((e) => { toast.error(e.message); setList([]) })
  }, [open])

  async function choose(c: SharedCourse) {
    setSel(c); setView(null); setSchedule(null); setDone(null); setName(''); setReplace(false)
    try {
      const v = await api.sharedCourse(c)
      setView(v)
      api.schedule(v.plan, v.calendar ?? undefined).then(setSchedule).catch(() => {})
    } catch (e) { toast.error((e as Error).message) }
  }
  async function copy() {
    if (!sel) return
    setBusy(true)
    try { setDone(await api.copySharedCourse({ owner_id: sel.owner_id, course: sel.course, name: sel.name, new_name: name.trim() || undefined, replace_exams: replace })) }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const key = (c: SharedCourse) => `${c.owner_id}/${c.course}/${c.name}`

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Cours partagés avec moi" className="max-w-4xl"
      description="Consultez le cours d'un collègue, puis copiez-le dans votre banque pour l'adapter. Son original ne change pas.">
      {!list ? <div className="py-10 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin text-muted-foreground" /></div>
        : !list.length ? <p className="py-8 text-center text-sm text-muted-foreground">Aucun collègue ne vous a encore partagé de cours. Un cours se partage depuis l'écran Échéancier, bouton Partager.</p>
        : (
          <div className="grid gap-4 md:grid-cols-[16rem_minmax(0,1fr)]">
            <div className="space-y-1 md:max-h-[65vh] md:overflow-auto">
              {list.map((c) => (
                <button key={key(c)} type="button" onClick={() => choose(c)}
                  className={cn('w-full rounded-lg border px-3 py-2 text-left text-sm cursor-pointer transition-colors', sel && key(sel) === key(c) ? 'border-primary bg-accent' : 'hover:bg-muted')}>
                  <div className="font-medium">{c.course} · {c.name}</div>
                  <div className="flex items-center gap-1 text-xs text-muted-foreground"><UserRound className="h-3 w-3" />{c.owner}</div>
                  <div className="flex items-center gap-1 text-xs text-muted-foreground"><CalendarDays className="h-3 w-3" />{c.calendar.title || c.calendar.code} · {c.n_sessions} séances</div>
                </button>
              ))}
            </div>
            <div className="min-w-0 space-y-3">
              {!sel ? <p className="py-8 text-center text-sm text-muted-foreground">Choisissez un cours.</p>
                : !view ? <div className="py-10 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin text-muted-foreground" /></div>
                : <>
                  <div>
                    <p className="font-medium">{view.plan.title || `${view.plan.course} · ${view.plan.name}`}</p>
                    <p className="text-xs text-muted-foreground">Partagé par {view.owner}</p>
                  </div>
                  <Contents s={view.summary} />
                  <div className="max-h-64 overflow-auto rounded-lg border">
                    <table className="w-full text-xs">
                      <tbody>
                        {schedule?.rows.filter((r) => r.status === 'class' || r.status === 'final').map((r, i) => (
                          <tr key={i} className="border-b align-top last:border-0">
                            <td className="whitespace-nowrap px-2 py-1.5 text-muted-foreground">{r.date_label}</td>
                            <td className="whitespace-nowrap px-2 py-1.5 font-medium">{r.slot_label}</td>
                            <td className="px-2 py-1.5">{[...r.topics, r.activity].filter(Boolean).join(' · ')}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {!schedule && <div className="grid h-20 place-items-center"><Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /></div>}
                  </div>
                  {!done && <CopyOptions r={view.report} name={name} setName={setName} replace={replace} setReplace={setReplace} />}
                  <ReportView r={done ?? view.report} done={!!done} />
                  <div className="flex justify-end gap-2">
                    {done ? <Button onClick={() => { onDone(done.course, done.name); onOpenChange(false) }}>Ouvrir ma copie</Button>
                      : <Button onClick={copy} disabled={busy || (!!name && !NAME_RE.test(name))}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <CopyPlus className="h-4 w-4" />}Copier dans ma banque</Button>}
                  </div>
                </>}
            </div>
          </div>
        )}
    </Dialog>
  )
}
