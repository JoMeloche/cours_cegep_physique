import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import {
  AlertTriangle, ArrowDown, ArrowUp, CalendarDays, Copy, CopyPlus, Download, FileDown, FileUp, FlaskConical, GraduationCap,
  ListChecks, Loader2, Plus, Save, Share2, Sparkles, Trash2, UserRound, X,
} from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented } from '@/components/ui/switch'
import { PdfView } from '@/components/PdfView'
import { ShareDialog } from '@/components/ShareDialog'
import { DuplicateDialog, ImportCourseDialog, SharedCoursesDialog } from '@/components/CourseDialogs'
import { useAuth } from '@/lib/auth'
import {
  api, courseExportUrl, courseTarget, type CalendarSummary, type Course, type CoursePlan, type ExamId, type Meeting, type MeetingKind, type PlanSession,
  type PlanSummary, type Schedule, type ScheduleRow, type SemesterCalendar, type Weekday,
} from '@/lib/api'
import { cn, examLabel } from '@/lib/utils'

const WEEKDAYS: Weekday[] = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
const dayLabel = (d: string) => d.charAt(0).toUpperCase() + d.slice(1)
const KIND_LABEL: Record<string, string> = { theorie: 'Théorie', labo: 'Labo', final: 'Examen final' }
const planKey = (p: { course: string; name: string }) => `${p.course}/${p.name}`
const lines = (s: string) => s.split('\n').map((x) => x.trim()).filter(Boolean)

function blankCalendar(code: string): SemesterCalendar {
  const y = new Date().getFullYear()
  return { code, title: '', start: `${y}-08-20`, end: `${y}-12-11`, days_off: [], swaps: [], final_exams: null }
}

export default function Planner() {
  const [courses, setCourses] = useState<Course[]>([])
  const [plans, setPlans] = useState<PlanSummary[]>([])
  const [calendars, setCalendars] = useState<CalendarSummary[]>([])
  const [plan, setPlan] = useState<CoursePlan | null>(null)
  const [calendar, setCalendar] = useState<SemesterCalendar | null>(null)
  const [dirty, setDirty] = useState<{ plan: boolean; calendar: boolean }>({ plan: false, calendar: false })
  const [schedule, setSchedule] = useState<Schedule | null>(null)
  const [scheduleError, setScheduleError] = useState('')
  const [tab, setTab] = useState<'sessions' | 'schedule' | 'calendar'>('sessions')
  const [busy, setBusy] = useState<'save' | 'pdf' | null>(null)
  const [pdf, setPdf] = useState<string | null>(null)
  const [newOpen, setNewOpen] = useState(false)
  const [dialog, setDialog] = useState<'duplicate' | 'import' | 'shared' | 'share' | null>(null)
  const [desktop, setDesktop] = useState(false)
  const { state: auth } = useAuth()
  useEffect(() => { api.health().then((h) => setDesktop(h.desktop)).catch(() => {}) }, [])

  async function refreshLists() {
    const [ps, cs] = await Promise.all([api.plans(), api.calendars()])
    setPlans(ps); setCalendars(cs)
    return ps
  }

  useEffect(() => {
    Promise.all([api.courses(), refreshLists()]).then(([cs, ps]) => {
      setCourses(cs)
      const first = ps.find((p) => !p.error)
      if (first) open(first.course, first.name)
    }).catch((e) => toast.error(e.message))
  }, [])

  async function open(course: string, name: string) {
    try {
      const p = await api.coursePlan(course, name)
      setPlan(p)
      setCalendar(await api.calendar(p.calendar).catch(() => null))
      setDirty({ plan: false, calendar: false })
    } catch (e) { toast.error((e as Error).message) }
  }

  async function openNew(course: string, name: string) {
    await refreshLists()
    await open(course, name)
  }

  async function exportCourse() {
    if (!plan) return
    if (isDirty) toast.info("Le fichier contient la dernière version enregistrée.")
    if (!desktop) { window.location.href = courseExportUrl(plan.course, plan.name); return }
    try {
      const f = await api.exportCourseFile(plan.course, plan.name)
      toast.success(`Cours exporté : ${f.name}`)
      api.open(f.path, true).catch(() => {})
    } catch (e) { toast.error((e as Error).message) }
  }

  const editPlan = (f: (p: CoursePlan) => CoursePlan) => { setPlan((p) => (p ? f(p) : p)); setDirty((d) => ({ ...d, plan: true })) }
  const editCalendar = (f: (c: SemesterCalendar) => SemesterCalendar) => { setCalendar((c) => (c ? f(c) : c)); setDirty((d) => ({ ...d, calendar: true })) }

  // live preview of the dated plan, a moment after each edit
  const seq = useRef(0)
  useEffect(() => {
    if (!plan) { setSchedule(null); return }
    const n = ++seq.current
    const t = setTimeout(() => {
      api.schedule(plan, calendar ?? undefined)
        .then((s) => { if (n === seq.current) { setSchedule(s); setScheduleError('') } })
        .catch((e) => { if (n === seq.current) setScheduleError(e.message) })
    }, 250)
    return () => clearTimeout(t)
  }, [plan, calendar])

  const whenBySession = useMemo(() => {
    const m = new Map<number, ScheduleRow>()
    schedule?.rows.forEach((r) => { if (r.session !== null) m.set(r.session, r) })
    return m
  }, [schedule])

  async function save() {
    if (!plan) return
    setBusy('save')
    try {
      if (calendar && dirty.calendar) setCalendar(await api.saveCalendar(calendar))
      const saved = await api.saveCoursePlan(plan)
      setPlan({ ...saved, course: plan.course, name: plan.name })
      setDirty({ plan: false, calendar: false })
      await refreshLists()
      toast.success('Échéancier enregistré')
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function makePdf() {
    if (!plan) return
    setBusy('pdf')
    try { setPdf((await api.planPdf(plan, calendar ?? undefined)).pdf) } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function removePlan() {
    if (!plan || !confirm(`Supprimer l'échéancier ${plan.course} · ${plan.name} ?`)) return
    await api.deleteCoursePlan(plan.course, plan.name)
    setPlan(null); setCalendar(null)
    const ps = await refreshLists()
    const first = ps.find((p) => !p.error)
    if (first) open(first.course, first.name)
  }

  async function switchCalendar(code: string) {
    if (!plan) return
    editPlan((p) => ({ ...p, calendar: code }))
    setCalendar(await api.calendar(code).catch(() => blankCalendar(code)))
    setDirty((d) => ({ ...d, calendar: false }))
  }

  const isDirty = dirty.plan || dirty.calendar
  const courseInfo = courses.find((c) => c.code === plan?.course)

  return (
    <div>
      <PageHeader
        title="Échéancier"
        subtitle="Décrivez l'horaire de la semaine et la liste des séances : chaque séance reçoit sa date selon le calendrier de la session."
        actions={<>
          <div className="w-64">
            <Select aria-label="Échéancier" value={plan ? planKey(plan) : undefined} placeholder="Choisir un échéancier"
              onChange={(v) => { const [c, ...n] = v.split('/'); if (!isDirty || confirm('Abandonner les modifications non enregistrées ?')) open(c, n.join('/')) }}
              options={plans.filter((p) => !p.error).map((p) => ({ value: planKey(p), label: `${p.course} · ${p.name}` }))}
              footer={<>
                <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted cursor-pointer" onClick={() => setNewOpen(true)}><Plus className="h-4 w-4" />Nouvel échéancier</button>
                <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted cursor-pointer" onClick={() => setDialog('import')}><FileUp className="h-4 w-4" />Importer un cours (.cours)</button>
                {auth.sharing && <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted cursor-pointer" onClick={() => setDialog('shared')}><UserRound className="h-4 w-4" />Cours partagés avec moi</button>}
              </>} />
          </div>
          {plan && <>
            <Link to={`/quiz?course=${encodeURIComponent(plan.course)}&plan=${encodeURIComponent(plan.name)}`}>
              <Button variant="outline"><ListChecks className="h-4 w-4" />Quiz</Button>
            </Link>
            <Button variant="outline" onClick={() => setDialog('duplicate')} disabled={isDirty} title={isDirty ? 'Enregistrez d\'abord' : 'Dupliquer pour une autre session ou un autre groupe'}><CopyPlus className="h-4 w-4" />Dupliquer</Button>
            {auth.sharing && (
              <Button variant="outline" onClick={() => setDialog('share')} title="Partager ce cours avec des collègues">
                <Share2 className="h-4 w-4" />{plans.find((p) => p.course === plan.course && p.name === plan.name)?.my_share ? 'Partagé' : 'Partager'}
              </Button>
            )}
            <Button variant="outline" onClick={exportCourse} title="Tout le cours dans un fichier .cours : échéancier, calendrier, examens, questions, labos, quiz"><Download className="h-4 w-4" />Exporter</Button>
            <Button variant="outline" onClick={makePdf} disabled={busy !== null}>
              {busy === 'pdf' ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileDown className="h-4 w-4" />}PDF
            </Button>
            <Button onClick={save} disabled={busy !== null || !isDirty}>
              {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{isDirty ? 'Enregistrer' : 'Enregistré'}
            </Button>
          </>}
        </>}
      />

      {!plan ? (
        <div className="grid min-h-[50vh] place-items-center p-8 text-center">
          <div className="max-w-md">
            <CalendarDays className="mx-auto h-10 w-10 text-muted-foreground" />
            <h2 className="mt-3 text-lg font-semibold">Aucun échéancier</h2>
            <p className="mt-1 text-sm text-muted-foreground">Créez un échéancier pour un cours et une session : l'horaire de la semaine, puis les séances dans l'ordre.</p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              <Button onClick={() => setNewOpen(true)}><Plus className="h-4 w-4" />Nouvel échéancier</Button>
              <Button variant="outline" onClick={() => setDialog('import')}><FileUp className="h-4 w-4" />Importer un cours</Button>
              {auth.sharing && <Button variant="outline" onClick={() => setDialog('shared')}><UserRound className="h-4 w-4" />Cours partagés avec moi</Button>}
            </div>
          </div>
        </div>
      ) : (
        <div className="grid gap-6 p-4 sm:p-6 lg:p-8 xl:grid-cols-[minmax(0,30rem)_minmax(0,1fr)]">
          <div className="min-w-0 space-y-4">
            <Segmented aria-label="Section" value={tab} onChange={setTab} className="w-full [&>button]:flex-1"
              options={[{ value: 'sessions', label: `Séances (${plan.sessions.length})` }, { value: 'schedule', label: 'Horaire' }, { value: 'calendar', label: 'Calendrier' }]} />
            {tab === 'sessions' && <SessionsEditor plan={plan} edit={editPlan} when={whenBySession} exams={courseInfo?.exams ?? []} />}
            {tab === 'schedule' && <ScheduleEditor plan={plan} edit={editPlan} calendars={calendars} onCalendar={switchCalendar} onDelete={removePlan} />}
            {tab === 'calendar' && (calendar
              ? <CalendarEditor cal={calendar} edit={editCalendar} plans={plans} />
              : <Card><CardBody className="text-sm text-muted-foreground">Calendrier « {plan.calendar} » introuvable. <button className="font-medium text-primary hover:underline cursor-pointer" onClick={() => { setCalendar(blankCalendar(plan.calendar)); setDirty((d) => ({ ...d, calendar: true })) }}>Le créer</button></CardBody></Card>)}
          </div>
          <PlanPreview plan={plan} schedule={schedule} error={scheduleError} courseLabel={courseInfo?.full_title} />
        </div>
      )}

      <NewPlanDialog open={newOpen} onOpenChange={setNewOpen} courses={courses} calendars={calendars}
        onCreate={async (p, cal) => {
          try {
            if (cal) await api.saveCalendar(cal)
            await api.saveCoursePlan(p)
            await refreshLists()
            await open(p.course, p.name)
            setTab('schedule'); setNewOpen(false)
          } catch (e) { toast.error((e as Error).message) }
        }} />

      <ImportCourseDialog open={dialog === 'import'} onOpenChange={(v) => setDialog(v ? 'import' : null)} onDone={openNew} />
      {auth.sharing && <SharedCoursesDialog open={dialog === 'shared'} onOpenChange={(v) => setDialog(v ? 'shared' : null)} onDone={openNew} />}
      {plan && <DuplicateDialog plan={plan} calendars={calendars} open={dialog === 'duplicate'} onOpenChange={(v) => setDialog(v ? 'duplicate' : null)} onDone={openNew} />}
      {plan && auth.sharing && (
        <ShareDialog open={dialog === 'share'} onOpenChange={(v) => setDialog(v ? 'share' : null)} target={courseTarget(plan.course, plan.name)}
          title={`${plan.course} · ${plan.name}`} onChanged={refreshLists} />
      )}

      <Dialog open={!!pdf} onOpenChange={(v) => !v && setPdf(null)} title="Échéancier (PDF)" className="max-w-5xl"
        description={pdf && <a className="font-medium text-primary hover:underline" href={`/api/previews/${pdf}.pdf`} download={`${plan?.course}_${plan?.name}_echeancier.pdf`}>Télécharger le PDF</a>}>
        {pdf && <PdfView title="Échéancier" url={`/api/previews/${pdf}.pdf`} className="h-[70vh]" />}
      </Dialog>
    </div>
  )
}

/* ------------------------------------------------------------------ sessions */
function SessionsEditor({ plan, edit, when, exams }: {
  plan: CoursePlan; edit: (f: (p: CoursePlan) => CoursePlan) => void; when: Map<number, ScheduleRow>; exams: ExamId[]
}) {
  const kinds = new Set(plan.meetings.map((m) => m.kind))
  const set = (i: number, s: Partial<PlanSession>) => edit((p) => ({ ...p, sessions: p.sessions.map((x, j) => (j === i ? { ...x, ...s } : x)) }))
  const move = (i: number, d: -1 | 1) => edit((p) => {
    const ss = [...p.sessions]; const j = i + d
    if (j < 0 || j >= ss.length) return p
    ;[ss[i], ss[j]] = [ss[j], ss[i]]
    return { ...p, sessions: ss }
  })
  const insert = (i: number, s: PlanSession) => edit((p) => ({ ...p, sessions: [...p.sessions.slice(0, i), s, ...p.sessions.slice(i)] }))
  const remove = (i: number) => edit((p) => ({ ...p, sessions: p.sessions.filter((_, j) => j !== i) }))
  const nextKind = (): MeetingKind => (kinds.has('theorie') ? 'theorie' : 'labo')
  const examOptions = [{ value: '', label: 'Aucun' }, ...Array.from(new Set<ExamId>([1, 2, 3, ...exams, 'final'])).map((e) => ({ value: String(e), label: examLabel(e) }))]
  let n = { theorie: 0, labo: 0 }

  return (
    <div className="space-y-3">
      {plan.sessions.length === 0 && <p className="text-sm text-muted-foreground">Ajoutez les séances dans l'ordre où elles se donnent : « Cours 1 : MHS », « Labo 1 : pendule », « Examen 1 »…</p>}
      {plan.sessions.map((s, i) => {
        const r = when.get(i)
        if (s.kind !== 'final') n = { ...n, [s.kind]: n[s.kind] + 1 }
        const label = s.kind === 'final' ? 'Examen final' : `${s.kind === 'labo' ? 'Labo' : 'Théo'} ${n[s.kind]}`
        return (
          <Card key={i} className={cn('overflow-hidden', s.exam != null && 'border-primary/50')}>
            <div className="flex flex-wrap items-center gap-2 border-b bg-muted/40 px-3 py-2">
              <span className="text-sm font-semibold">{label}</span>
              {r ? <Badge tone={r.swap_label ? 'warning' : 'default'}>{r.date_label}{r.swap_label ? ` · ${r.swap_label}` : ''}</Badge>
                : <Badge tone="danger">pas de date</Badge>}
              <div className="ml-auto flex items-center gap-0.5">
                <IconBtn label="Monter" onClick={() => move(i, -1)} disabled={i === 0}><ArrowUp className="h-3.5 w-3.5" /></IconBtn>
                <IconBtn label="Descendre" onClick={() => move(i, 1)} disabled={i === plan.sessions.length - 1}><ArrowDown className="h-3.5 w-3.5" /></IconBtn>
                <IconBtn label="Dupliquer" onClick={() => insert(i + 1, { ...s })}><Copy className="h-3.5 w-3.5" /></IconBtn>
                <IconBtn label="Supprimer" onClick={() => remove(i)}><Trash2 className="h-3.5 w-3.5" /></IconBtn>
              </div>
            </div>
            <div className="space-y-3 p-3">
              <Segmented aria-label="Type de séance" value={s.kind} onChange={(k) => set(i, { kind: k, ...(k === 'final' ? { exam: 'final' } : {}) })}
                options={[{ value: 'theorie', label: 'Théorie' }, { value: 'labo', label: 'Labo' }, { value: 'final', label: 'Examen final' }]} />
              <Field label="Notions abordées (une par ligne)">
                <Textarea rows={Math.max(2, (s.topics?.length ?? 0) + 1)} value={(s.topics ?? []).join('\n')}
                  onChange={(e) => set(i, { topics: e.target.value.split('\n') })} onBlur={(e) => set(i, { topics: lines(e.target.value) })}
                  placeholder="Section 1.1 : les MHS" />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Laboratoire / évaluation"><Input value={s.activity ?? ''} onChange={(e) => set(i, { activity: e.target.value })} /></Field>
                <Field label="Examen généré"><Select placeholder="Aucun" value={s.exam == null ? '' : String(s.exam)} onChange={(v) => set(i, { exam: v === '' ? null : v === 'final' ? 'final' : Number(v) })} options={examOptions} /></Field>
                <Field label="À remettre"><Input value={(s.due ?? []).join(', ')} onChange={(e) => set(i, { due: e.target.value.split(',').map((x) => x.trimStart()) })} /></Field>
                <Field label="Remarque"><Input value={s.note ?? ''} onChange={(e) => set(i, { note: e.target.value })} /></Field>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <ListChecks className="h-4 w-4 text-muted-foreground" />
                {s.quiz
                  ? <><span>Quiz :</span><Link className="font-medium text-primary hover:underline" to={`/quiz?course=${encodeURIComponent(plan.course)}&plan=${encodeURIComponent(plan.name)}&quiz=${encodeURIComponent(s.quiz)}`}>{s.quiz}</Link>
                    <button className="text-xs text-muted-foreground hover:text-foreground cursor-pointer" onClick={() => set(i, { quiz: undefined })}>retirer</button></>
                  : r && s.kind !== 'final' ? <Link className="text-muted-foreground hover:text-primary" to={`/quiz?course=${encodeURIComponent(plan.course)}&plan=${encodeURIComponent(plan.name)}&session=${i}`}>Créer un quiz de préparation…</Link>
                  : <span className="text-muted-foreground">Pas de quiz</span>}
              </div>
            </div>
          </Card>
        )
      })}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" onClick={() => insert(plan.sessions.length, { kind: nextKind(), topics: [] })}><Plus className="h-4 w-4" />Séance</Button>
        <Button variant="outline" size="sm" onClick={() => insert(plan.sessions.length, { kind: 'labo', activity: 'Laboratoire ' })}><FlaskConical className="h-4 w-4" />Labo</Button>
        <Button variant="outline" size="sm" onClick={() => insert(plan.sessions.length, { kind: nextKind(), activity: 'Examen ', exam: null })}><GraduationCap className="h-4 w-4" />Examen</Button>
      </div>
    </div>
  )
}

function IconBtn({ label, children, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return <button type="button" title={label} aria-label={label} className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30 cursor-pointer" {...rest}>{children}</button>
}

/* ------------------------------------------------------------------ weekly schedule */
function ScheduleEditor({ plan, edit, calendars, onCalendar, onDelete }: {
  plan: CoursePlan; edit: (f: (p: CoursePlan) => CoursePlan) => void; calendars: CalendarSummary[]
  onCalendar: (code: string) => void; onDelete: () => void
}) {
  const setM = (i: number, m: Partial<Meeting>) => edit((p) => ({ ...p, meetings: p.meetings.map((x, j) => (j === i ? { ...x, ...m } : x)) }))
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Horaire de la semaine" description="Les jours de cours, leur durée et leur type. Une séance de labo se place sur une période de labo ; elle peut aussi couvrir de la théorie : inscrivez les notions et le laboratoire dans la même séance." />
        <CardBody className="space-y-2">
          {plan.meetings.map((m, i) => (
            <div key={i} className="grid grid-cols-[1fr_auto] items-end gap-2 sm:grid-cols-[8rem_auto_5rem_1fr_auto]">
              <Field label="Jour"><Select value={m.day} onChange={(v) => setM(i, { day: v as Weekday })} options={WEEKDAYS.map((d) => ({ value: d, label: dayLabel(d) }))} /></Field>
              <Field label="Type" className="max-sm:order-3"><Segmented value={m.kind} onChange={(k) => setM(i, { kind: k })} options={[{ value: 'theorie', label: 'Théorie' }, { value: 'labo', label: 'Labo' }]} /></Field>
              <Field label="Heures" className="max-sm:order-4"><Input type="number" min={0} max={12} step={0.5} value={m.hours ?? ''} onChange={(e) => setM(i, { hours: e.target.value === '' ? undefined : Number(e.target.value) })} /></Field>
              <Field label="Local" className="max-sm:order-5"><Input value={m.room ?? ''} onChange={(e) => setM(i, { room: e.target.value })} placeholder="B-202" /></Field>
              <IconBtn label="Retirer" onClick={() => edit((p) => ({ ...p, meetings: p.meetings.filter((_, j) => j !== i) }))}><X className="h-4 w-4" /></IconBtn>
            </div>
          ))}
          <Button variant="outline" size="sm" onClick={() => edit((p) => ({ ...p, meetings: [...p.meetings, { day: 'mercredi', kind: 'theorie', hours: 1.5 }] }))}><Plus className="h-4 w-4" />Période</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Session et titre" />
        <CardBody className="grid gap-3 sm:grid-cols-2">
          <Field label="Calendrier de la session"><Select value={plan.calendar} onChange={onCalendar} options={calendars.filter((c) => !c.error).map((c) => ({ value: c.code, label: c.title ? `${c.code} · ${c.title}` : c.code }))} /></Field>
          <Field label="Groupe"><Input value={plan.group ?? ''} onChange={(e) => edit((p) => ({ ...p, group: e.target.value }))} /></Field>
          <Field label="Titre de l'échéancier" className="sm:col-span-2" hint="Vide : « Échéancier — Automne 2026 · Groupe 2 »."><Input value={plan.title ?? ''} onChange={(e) => edit((p) => ({ ...p, title: e.target.value }))} /></Field>
          <Field label="Ligne sous le titre" className="sm:col-span-2"><Input value={plan.intro ?? ''} onChange={(e) => edit((p) => ({ ...p, intro: e.target.value }))} placeholder="Les numéros de section renvoient au manuel…" /></Field>
        </CardBody>
      </Card>
      <Button variant="ghost" size="sm" className="text-danger" onClick={onDelete}><Trash2 className="h-4 w-4" />Supprimer cet échéancier</Button>
    </div>
  )
}

/* ------------------------------------------------------------------ semester calendar */
function CalendarEditor({ cal, edit, plans }: { cal: SemesterCalendar; edit: (f: (c: SemesterCalendar) => SemesterCalendar) => void; plans: PlanSummary[] }) {
  const users = plans.filter((p) => p.calendar === cal.code).length
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title={`Calendrier ${cal.code}`} description={users > 1 ? `Partagé par ${users} échéanciers : une modification les déplace tous.` : 'Les congés et changements d\'horaire de la session.'} />
        <CardBody className="grid gap-3 sm:grid-cols-2">
          <Field label="Nom" className="sm:col-span-2"><Input value={cal.title ?? ''} onChange={(e) => edit((c) => ({ ...c, title: e.target.value }))} placeholder="Automne 2026" /></Field>
          <Field label="Début des cours"><Input type="date" value={cal.start} onChange={(e) => edit((c) => ({ ...c, start: e.target.value }))} /></Field>
          <Field label="Fin des cours"><Input type="date" value={cal.end} onChange={(e) => edit((c) => ({ ...c, end: e.target.value }))} /></Field>
          <Field label="Examens finaux : début"><Input type="date" value={cal.final_exams?.start ?? ''} onChange={(e) => edit((c) => ({ ...c, final_exams: e.target.value ? { start: e.target.value, end: c.final_exams?.end || e.target.value } : null }))} /></Field>
          <Field label="Examens finaux : fin"><Input type="date" value={cal.final_exams?.end ?? ''} disabled={!cal.final_exams} onChange={(e) => edit((c) => ({ ...c, final_exams: c.final_exams ? { ...c.final_exams, end: e.target.value } : null }))} /></Field>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Congés" description="Fériés, journées pédagogiques, semaine de relâche (avec une date de fin)." />
        <CardBody className="space-y-2">
          {cal.days_off.map((o, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2 border-b pb-3 last-of-type:border-0">
              <Field label="Date"><Input type="date" value={o.date} onChange={(e) => edit((c) => ({ ...c, days_off: c.days_off.map((x, j) => (j === i ? { ...x, date: e.target.value } : x)) }))} /></Field>
              <Field label="Jusqu'au"><Input type="date" value={o.end ?? ''} onChange={(e) => edit((c) => ({ ...c, days_off: c.days_off.map((x, j) => (j === i ? { ...x, end: e.target.value || undefined } : x)) }))} /></Field>
              <Field label="Motif" className="order-4 col-span-2"><Input value={o.label ?? ''} onChange={(e) => edit((c) => ({ ...c, days_off: c.days_off.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)) }))} placeholder="Action de grâce" /></Field>
              <IconBtn label="Retirer" onClick={() => edit((c) => ({ ...c, days_off: c.days_off.filter((_, j) => j !== i) }))}><X className="h-4 w-4" /></IconBtn>
            </div>
          ))}
          <Button variant="outline" size="sm" onClick={() => edit((c) => ({ ...c, days_off: [...c.days_off, { date: c.start, label: '' }] }))}><Plus className="h-4 w-4" />Congé</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Changements d'horaire" description="Ex. le jeudi 10 septembre suit l'horaire du lundi : les cours du lundi s'y donnent, ceux du jeudi n'ont pas lieu." />
        <CardBody className="space-y-2">
          {cal.swaps.map((s, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2 border-b pb-3 last-of-type:border-0">
              <Field label="Date"><Input type="date" value={s.date} onChange={(e) => edit((c) => ({ ...c, swaps: c.swaps.map((x, j) => (j === i ? { ...x, date: e.target.value } : x)) }))} /></Field>
              <Field label="Suit l'horaire du"><Select value={s.follows} onChange={(v) => edit((c) => ({ ...c, swaps: c.swaps.map((x, j) => (j === i ? { ...x, follows: v as Weekday } : x)) }))} options={WEEKDAYS.slice(0, 5).map((d) => ({ value: d, label: d }))} /></Field>
              <Field label="Remarque" className="order-4 col-span-2"><Input value={s.label ?? ''} onChange={(e) => edit((c) => ({ ...c, swaps: c.swaps.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)) }))} placeholder={`Horaire du ${s.follows}`} /></Field>
              <IconBtn label="Retirer" onClick={() => edit((c) => ({ ...c, swaps: c.swaps.filter((_, j) => j !== i) }))}><X className="h-4 w-4" /></IconBtn>
            </div>
          ))}
          <Button variant="outline" size="sm" onClick={() => edit((c) => ({ ...c, swaps: [...c.swaps, { date: c.start, follows: 'lundi' }] }))}><Plus className="h-4 w-4" />Changement d'horaire</Button>
        </CardBody>
      </Card>
    </div>
  )
}

/* ------------------------------------------------------------------ the dated plan */
function PlanPreview({ plan, schedule, error, courseLabel }: { plan: CoursePlan; schedule: Schedule | null; error: string; courseLabel?: string }) {
  return (
    <Card className="min-w-0 self-start xl:sticky xl:top-24">
      <CardHeader
        title={<span className="flex flex-wrap items-center gap-2">Aperçu {schedule && <Badge tone="primary">{schedule.session}</Badge>}</span>}
        description={`${plan.course}${courseLabel ? ` · ${courseLabel}` : ''}${plan.group ? ` · groupe ${plan.group}` : ''}`}
        action={schedule && <div className="flex gap-1.5 text-xs">
          {(['theorie', 'labo'] as const).filter((k) => schedule.counts[k].slots || schedule.counts[k].sessions).map((k) => (
            <Badge key={k} tone={schedule.counts[k].sessions > schedule.counts[k].slots ? 'danger' : 'default'}>
              {KIND_LABEL[k]} {schedule.counts[k].sessions}/{schedule.counts[k].slots}
            </Badge>))}
        </div>} />
      {(error || !!schedule?.warnings.length) && (
        <div className="space-y-1 border-b bg-warning/10 px-4 py-2.5 text-sm text-warning sm:px-5">
          {error && <p className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{error}</p>}
          {schedule?.warnings.map((w) => <p key={w} className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{w}</p>)}
        </div>
      )}
      <div className="max-h-[calc(100vh-14rem)] overflow-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 z-[1] bg-card text-left text-xs uppercase tracking-wide text-muted-foreground shadow-[0_1px_0_var(--color-border)]">
            <tr><th className="px-3 py-2 font-medium">Sem.</th><th className="px-3 py-2 font-medium">Date</th><th className="px-3 py-2 font-medium">Séance</th><th className="px-3 py-2 font-medium">Notions abordées</th><th className="px-3 py-2 font-medium">Labo / évaluation</th></tr>
          </thead>
          <tbody>
            {schedule?.rows.map((r, i) => {
              const newWeek = i === 0 || schedule.rows[i - 1].week !== r.week
              const off = r.status === 'off' || r.status === 'cancelled'
              return (
                <tr key={`${r.date}-${r.kind}-${i}`} className={cn('align-top', newWeek && i > 0 && 'border-t', off && 'bg-muted/50 text-muted-foreground', r.exam != null && 'bg-accent/60')}>
                  <td className="px-3 py-2 tabular-nums text-muted-foreground">{newWeek ? r.week : ''}</td>
                  <td className="whitespace-nowrap px-3 py-2">{r.status === 'final' && r.end && r.end !== r.date ? `${r.date_label} →` : r.date_label}
                    {r.swap_label && <div className="text-xs text-warning">{r.swap_label}</div>}</td>
                  <td className="whitespace-nowrap px-3 py-2 font-medium">{off ? <span className="italic font-normal">Congé</span> : r.slot_label}
                    {r.hours_label && !off && <div className="text-xs font-normal text-muted-foreground">{r.hours_label}{r.room ? ` · ${r.room}` : ''}</div>}</td>
                  {off ? <td colSpan={2} className="px-3 py-2 italic">{r.label}</td>
                    : r.status === 'free' ? <td colSpan={2} className="px-3 py-2 italic text-muted-foreground">Période libre</td>
                    : <>
                      <td className="px-3 py-2">{r.topics.map((t) => <div key={t}>{t}</div>)}{r.note && <div className="text-xs text-muted-foreground">{r.note}</div>}</td>
                      <td className="px-3 py-2">
                        {r.activity && <div className={cn(r.exam != null && 'font-semibold')}>{r.activity}</div>}
                        {r.due.length > 0 && <div className="text-xs text-muted-foreground">À remettre : {r.due.join(', ')}</div>}
                        {r.session !== null && plan.sessions[r.session]?.quiz && <Link to={`/quiz?course=${encodeURIComponent(plan.course)}&plan=${encodeURIComponent(plan.name)}&quiz=${encodeURIComponent(plan.sessions[r.session].quiz!)}`} className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"><ListChecks className="h-3 w-3" />Quiz de préparation</Link>}
                        {r.exam != null && <Link to={`/?course=${encodeURIComponent(plan.course)}&exam=${r.exam}&date=${r.date}`} className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"><Sparkles className="h-3 w-3" />Générer l'examen</Link>}
                      </td>
                    </>}
                </tr>
              )
            })}
          </tbody>
        </table>
        {!schedule && !error && <div className="grid h-40 place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>}
      </div>
    </Card>
  )
}

/* ------------------------------------------------------------------ new plan */
function NewPlanDialog({ open, onOpenChange, courses, calendars, onCreate }: {
  open: boolean; onOpenChange: (v: boolean) => void; courses: Course[]; calendars: CalendarSummary[]
  onCreate: (p: CoursePlan, newCalendar?: SemesterCalendar) => void
}) {
  const [course, setCourse] = useState('')
  const [cal, setCal] = useState('')
  const [newCal, setNewCal] = useState('')
  const [group, setGroup] = useState('')
  useEffect(() => {
    if (!open) return
    setCourse((c) => c || courses[0]?.code || '')
    setCal((c) => c || calendars.find((x) => !x.error)?.code || '__new')
  }, [open, courses, calendars])
  const calCode = cal === '__new' ? newCal.trim() : cal
  const name = `${calCode}${group ? `-g${group}` : ''}`
  const valid = course && /^[A-Za-z0-9_-]+$/.test(calCode) && /^[A-Za-z0-9_-]*$/.test(group)
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Nouvel échéancier" description="Un échéancier par cours, session et groupe. Vous pourrez le dupliquer d'une session à l'autre.">
      <div className="space-y-3">
        <Field label="Cours"><Select value={course} onChange={setCourse} options={courses.map((c) => ({ value: c.code, label: c.full_title ? `${c.code} · ${c.full_title}` : c.code }))} /></Field>
        <Field label="Calendrier de la session">
          <Select value={cal} onChange={setCal} options={[...calendars.filter((c) => !c.error).map((c) => ({ value: c.code, label: c.title ? `${c.code} · ${c.title}` : c.code })), { value: '__new', label: 'Nouveau calendrier…' }]} />
        </Field>
        {cal === '__new' && <Field label="Code du nouveau calendrier" hint="Ex. H27 : les congés se règlent ensuite dans l'onglet Calendrier."><Input value={newCal} onChange={(e) => setNewCal(e.target.value.toUpperCase())} placeholder="H27" /></Field>}
        <Field label="Groupe (facultatif)"><Input value={group} onChange={(e) => setGroup(e.target.value)} placeholder="2" /></Field>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button disabled={!valid} onClick={() => onCreate(
            { course, name, calendar: calCode, group, meetings: [{ day: 'lundi', kind: 'theorie', hours: 1.5 }, { day: 'mardi', kind: 'labo', hours: 2 }, { day: 'vendredi', kind: 'theorie', hours: 1.5 }], sessions: [] },
            cal === '__new' ? blankCalendar(calCode) : undefined)}>
            <Plus className="h-4 w-4" />Créer {valid ? name : ''}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
