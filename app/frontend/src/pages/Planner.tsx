import { useEffect, useMemo, useRef, useState } from 'react'
import { deletedToast } from '@/lib/undo'
import { Link, useLocation } from 'react-router-dom'
import { toast } from 'sonner'
import {
  AlertTriangle, ArrowDown, BookOpen, Clapperboard, ArrowUp, CalendarDays, Copy, CopyPlus, Download, ExternalLink, FileArchive, FileDown, FileUp, FlaskConical,
  FolderOpen, GraduationCap, ListChecks, Loader2, Plus, Presentation, Save, Share2, Sparkles, Trash2, UserRound, Users, X } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { MoodleCourseDialog } from '@/components/MoodleCourseDialog'
import { CalendarFileDialog } from '@/components/CalendarFileDialog'
import { IcsImportDialog } from '@/components/IcsImportDialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented } from '@/components/ui/switch'
import { PdfView } from '@/components/PdfView'
import { ShareDialog } from '@/components/ShareDialog'
import { DuplicateDialog, ImportCourseDialog, SharedCoursesDialog } from '@/components/CourseDialogs'
import { NewTeamDialog, TeamDialog } from '@/components/TeamDialogs'
import { useAuth } from '@/lib/auth'
import { space } from '@/lib/space'
import {
  api, courseExportUrl, courseNoteUrl, courseTarget, slidesUrl, type CourseNote, type CalendarSummary, type Course, type CoursePlan, type DayOff, type ExamId, type LabSummary, type Meeting,
  type MeetingKind, type PlanCategory, type PlanCategoryInfo, type PlanGroup, type PlanLabUse, type PlanSession, type PlanSummary, type Schedule, type ScheduleRow, type SemesterCalendar, type SimSummary, type Weekday,
  saveBlob,
} from '@/lib/api'
import { cn, examLabel } from '@/lib/utils'
import { pickCourse, useRememberCourse } from '@/lib/nav'
import { byPlace, inScope, sessionName } from '@/lib/sessions'

const WEEKDAYS: Weekday[] = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
const dayLabel = (d: string) => d.charAt(0).toUpperCase() + d.slice(1)
const KIND_LABEL: Record<string, string> = { theorie: 'Théorie', labo: 'Labo', final: 'Examen final' }
/** A color with some transparency ("#RRGGBB" + alpha), for the tint behind a row. */
const tint = (color: string | null | undefined, alpha = '1f') => (color ? `${color}${alpha}` : undefined)
const planKey = (p: { course: string; name: string }) => `${p.course}/${p.name}`
const lines = (s: string) => s.split('\n').map((x) => x.trim()).filter(Boolean)
const sameName = (a?: string, b?: string) => !!a && !!b && a.trim().toLocaleLowerCase('fr') === b.trim().toLocaleLowerCase('fr')
/** The selected group (by its number), or the first one. */
const groupIndex = (p: CoursePlan, code: string) => Math.max(0, p.groups.findIndex((g) => g.code === code))
/** Link to the Quiz screen for this échéancier and group. */
const quizLink = (p: CoursePlan, group: string, extra: string) =>
  `/quiz?course=${encodeURIComponent(p.course)}&plan=${encodeURIComponent(p.name)}${p.groups.length > 1 && group ? `&group=${encodeURIComponent(group)}` : ''}${extra}`

function blankCalendar(code: string): SemesterCalendar {
  const y = new Date().getFullYear()
  return { code, title: '', start: `${y}-08-20`, end: `${y}-12-11`, days_off: [], swaps: [], final_exams: null }
}

export default function Planner() {
  const [courses, setCourses] = useState<Course[]>([])
  const [plans, setPlans] = useState<PlanSummary[]>([])
  const [calendars, setCalendars] = useState<CalendarSummary[]>([])
  const [plan, setPlan] = useState<CoursePlan | null>(null)
  useRememberCourse(plan?.course ?? '')
  const [group, setGroup] = useState('')
  const [calendar, setCalendar] = useState<SemesterCalendar | null>(null)
  const [dirty, setDirty] = useState<{ plan: boolean; calendar: boolean }>({ plan: false, calendar: false })
  const [schedule, setSchedule] = useState<Schedule | null>(null)
  const [scheduleError, setScheduleError] = useState('')
  const [tab, setTab] = useState<'sessions' | 'schedule' | 'calendar'>('sessions')
  const [busy, setBusy] = useState<'save' | 'pdf' | 'zip' | 'zip-word' | null>(null)
  const [labs, setLabs] = useState<LabSummary[]>([])
  const [labPdf, setLabPdf] = useState<{ pdf: string; name: string } | null>(null)
  const [labBusy, setLabBusy] = useState<string | null>(null)
  const [pdf, setPdf] = useState<string | null>(null)
  const [newOpen, setNewOpen] = useState(false)
  const [dialog, setDialog] = useState<'duplicate' | 'import' | 'shared' | 'share' | 'moodle' | 'ics' | 'ics-import' | 'team' | null>(null)
  const [desktop, setDesktop] = useState(false)
  const [converter, setConverter] = useState(true)
  const [pdfVersion, setPdfVersion] = useState<'etudiant' | 'enseignant'>('etudiant')
  const [teachers, setTeachers] = useState<{ list: string[]; default: string }>({ list: [], default: '' })
  useEffect(() => { api.config().then((c) => setTeachers({ list: c.professors ?? [], default: c.default_professor || c.professors?.[0] || '' })).catch(() => {}) }, [])
  const { state: auth } = useAuth()
  const team = auth.teams?.find((t) => t.id === space())
  useEffect(() => { api.health().then((h) => { setDesktop(h.desktop); setConverter(h.slides_converter ?? true) }).catch(() => {}) }, [])

  async function refreshLists() {
    const [ps, cs] = await Promise.all([api.plans(), api.calendars()])
    setPlans(ps); setCalendars(cs)
    return ps
  }

  const location = useLocation()
  useEffect(() => {
    Promise.all([api.courses(), refreshLists()]).then(async ([cs, ps]) => {
      setCourses(cs)
      // opened from the home page: /echeancier?course=203-SN3-RE[&plan=A26-g2 | &session=H27]
      const q = new URLSearchParams(location.search)
      const ok = ps.filter((p) => !p.error)
      const first = ok.find((p) => p.course === q.get('course') && (!q.get('plan') || p.name === q.get('plan')) && (!q.get('session') || p.session === q.get('session')))
        ?? (q.get('course') ? undefined : await pickPlan(ok))
      if (first) open(first.course, first.name)
      else if (q.get('course') && q.get('importer') !== 'ics') setNewOpen(true)
      if (q.get('importer') === 'ics') setDialog('ics-import')
    }).catch((e) => toast.error(e.message))
  }, [])

  async function open(course: string, name: string) {
    try {
      const p = await api.coursePlan(course, name)
      setPlan(p)
      // the teacher's own group first
      const mine = auth.user && p.groups.find((g) => sameName(g.teacher, auth.user!.name))
      setGroup((mine ?? p.groups[0])?.code ?? '')
      setCalendar(await api.calendar(p.calendar).catch(() => null))
      setDirty({ plan: false, calendar: false })
    } catch (e) { toast.error((e as Error).message) }
  }

  async function openNew(course: string, name: string) {
    await refreshLists()
    await open(course, name)
  }

  async function openFolder() {
    if (!plan) return
    try {
      const f = await api.coursePlanFolder(plan.course, plan.name)
      if (desktop) api.open(f.path).catch(() => {})
      else toast.success(`Dossier du cours : ${f.relative}`, { description: 'Dans le dossier des examens produits. Tous les groupes du cours le partagent.' })
    } catch (e) { toast.error((e as Error).message) }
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
      api.schedule(plan, calendar ?? undefined, group)
        .then((s) => { if (n === seq.current) { setSchedule(s); setScheduleError('') } })
        .catch((e) => { if (n === seq.current) setScheduleError(e.message) })
    }, 250)
    return () => clearTimeout(t)
  }, [plan, calendar, group])

  const planCourse = plan?.course
  useEffect(() => {
    if (!planCourse) { setLabs([]); return }
    api.labs({ course: planCourse, scope: 'all' }).then((r) => setLabs(r.items)).catch(() => setLabs([]))
  }, [planCourse])

  async function openLabPdf(lab: string) {
    if (!plan) return
    setLabBusy(lab)
    try { setLabPdf(await api.planLabPdf(plan, lab, calendar ?? undefined, group)) } catch (e) { toast.error((e as Error).message) } finally { setLabBusy(null) }
  }

  async function labsZip(format: 'pdf' | 'docx') {
    if (!plan) return
    setBusy(format === 'docx' ? 'zip-word' : 'zip')
    try {
      const blob = await api.planLabsZip(plan, calendar ?? undefined, group, format)
      saveBlob(blob, `${plan.course}_${plan.name}${groupSuffix}_laboratoires${format === 'docx' ? '_word' : ''}.zip`)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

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

  async function makePdf(version: 'etudiant' | 'enseignant' = pdfVersion) {
    if (!plan) return
    setBusy('pdf')
    setPdfVersion(version)
    try { setPdf((await api.planPdf(plan, calendar ?? undefined, group, version)).pdf) } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function removePlan() {
    if (!plan || !confirm(`Supprimer l'échéancier ${plan.course} · ${plan.name} ?`)) return
    const r = await api.deleteCoursePlan(plan.course, plan.name)
    const { course: pc, name: pn } = plan
    deletedToast(`Échéancier ${pc} · ${pn} supprimé`, r.trash_id, () => { void refreshLists().then(() => open(pc, pn)) })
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
  const groupSuffix = plan && plan.groups.length > 1 && group ? `_gr${group}` : ''
  const pdfName = `${plan?.course}_${plan?.name}${groupSuffix}_echeancier${pdfVersion === 'enseignant' ? '_enseignant' : ''}`

  return (
    <div>
      <PageHeader
        title="Échéancier"
        subtitle="Décrivez l'horaire de la semaine et la liste des séances : chaque séance reçoit sa date selon le calendrier de la session."
        actions={<>
          <div className="w-64">
            <Select aria-label="Échéancier" value={plan ? planKey(plan) : undefined} placeholder="Choisir un échéancier"
              onChange={(v) => { const [c, ...n] = v.split('/'); if (!isDirty || confirm('Abandonner les modifications non enregistrées ?')) open(c, n.join('/')) }}
              options={plans.filter((p) => !p.error).sort(byPlace).map((p) => ({ value: planKey(p), group: p.session ? sessionName(p.session) : 'Sans session', label: `${p.course} · ${p.name}` }))}
              footer={<>
                <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted cursor-pointer" onClick={() => setNewOpen(true)}><Plus className="h-4 w-4" />Nouvel échéancier</button>
                <Link className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted" to={`/importer?kind=echeancier${plan ? `&course=${encodeURIComponent(plan.course)}` : ''}`}><FileUp className="h-4 w-4" />Importer un document…</Link>
                <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted cursor-pointer" onClick={() => setDialog('ics-import')}><CalendarDays className="h-4 w-4" />Importer un agenda (.ics)</button>
                <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted cursor-pointer" onClick={() => setDialog('import')}><FileUp className="h-4 w-4" />Importer un cours (.cours)</button>
                {auth.sharing && <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted cursor-pointer" onClick={() => setDialog('shared')}><UserRound className="h-4 w-4" />Cours partagés avec moi</button>}
              </>} />
          </div>
          {plan && <>
            {plan.sessions.some((s) => s.lab) && <Button variant="outline" onClick={() => labsZip('pdf')} disabled={busy !== null} title="Tous les laboratoires liés, avec leur numéro, la session et la date de remise">
              {busy === 'zip' ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileArchive className="h-4 w-4" />}Labos (ZIP)
            </Button>}
            {plan.sessions.some((s) => s.lab) && <Button variant="outline" onClick={() => labsZip('docx')} disabled={busy !== null} title="Les mêmes laboratoires en version Word (.docx), dans un ZIP">
              {busy === 'zip-word' ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileArchive className="h-4 w-4" />}Labos (Word)
            </Button>}
            <Link to={quizLink(plan, group, '')}>
              <Button variant="outline"><ListChecks className="h-4 w-4" />Quiz</Button>
            </Link>
            <Button variant="outline" onClick={() => setDialog('duplicate')} disabled={isDirty} title={isDirty ? 'Enregistrez d\'abord' : 'Dupliquer pour une autre session ou un autre groupe'}><CopyPlus className="h-4 w-4" />Dupliquer</Button>
            {auth.teams && (
              <Button variant="outline" onClick={() => setDialog('team')} disabled={!team && isDirty}
                title={team ? 'Les membres de l\'équipe' : isDirty ? 'Enregistrez d\'abord' : 'Travailler à plusieurs enseignants sur ce même cours'}>
                <Users className="h-4 w-4" />{team ? `Équipe (${team.members.length})` : 'Collaborer'}
              </Button>
            )}
            {auth.sharing && (
              <Button variant="outline" onClick={() => setDialog('share')} title="Partager ce cours avec des collègues">
                <Share2 className="h-4 w-4" />{plans.find((p) => p.course === plan.course && p.name === plan.name)?.my_share ? 'Partagé' : 'Partager'}
              </Button>
            )}
            <Button variant="outline" onClick={() => setDialog('moodle')} title="Tout le cours dans une sauvegarde Moodle (.mbz) à restaurer : semaines, labos, remises, quiz, examens"><GraduationCap className="h-4 w-4" />Moodle</Button>
            <Button variant="outline" onClick={() => setDialog('ics')} title="L'échéancier dans un fichier .ics pour Google Agenda, Apple Calendrier ou Outlook, à partager avec le groupe"><CalendarDays className="h-4 w-4" />Agenda</Button>
            <Button variant="outline" onClick={openFolder} disabled={dirty.plan} title={`Dossier du cours${plan.folder ? ` : ${plan.folder}` : ''} (examens, échéancier, labos, quiz, Moodle)`}><FolderOpen className="h-4 w-4" />Dossier</Button>
            <Button variant="outline" onClick={exportCourse} title="Tout le cours dans un fichier .cours : échéancier, calendrier, examens, questions, labos, quiz"><Download className="h-4 w-4" />Exporter</Button>
            <Button variant="outline" onClick={() => makePdf()} disabled={busy !== null}>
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
              <Button variant="outline" onClick={() => setDialog('ics-import')}><CalendarDays className="h-4 w-4" />Importer un agenda (.ics)</Button>
              <Button variant="outline" onClick={() => setDialog('import')}><FileUp className="h-4 w-4" />Importer un cours</Button>
              {auth.sharing && <Button variant="outline" onClick={() => setDialog('shared')}><UserRound className="h-4 w-4" />Cours partagés avec moi</Button>}
            </div>
          </div>
        </div>
      ) : (
        <div className="grid gap-6 p-4 sm:p-6 lg:p-8 xl:grid-cols-[minmax(0,30rem)_minmax(0,1fr)]">
          <div className="min-w-0 space-y-4">
            <GroupBar plan={plan} group={group} onGroup={setGroup} edit={editPlan} schedule={schedule} />
            <Segmented aria-label="Section" value={tab} onChange={setTab} className="w-full [&>button]:flex-1"
              options={[{ value: 'sessions', label: `Séances (${plan.sessions.length})` }, { value: 'schedule', label: 'Horaire' }, { value: 'calendar', label: 'Calendrier' }]} />
            {tab === 'sessions' && <SessionsEditor plan={plan} group={group} edit={editPlan} when={whenBySession} exams={courseInfo?.exams ?? []}
              labs={labs} labUses={schedule?.labs ?? {}} categories={schedule?.categories ?? []} sessionCategories={schedule?.session_categories ?? []} onLabPdf={openLabPdf} labBusy={labBusy} converter={converter} />}
            {tab === 'schedule' && <ScheduleEditor plan={plan} categories={schedule?.categories ?? []} teachers={teachers} group={group} onGroup={setGroup} edit={editPlan} calendars={calendars} onCalendar={switchCalendar} onDelete={removePlan} />}
            {tab === 'calendar' && (calendar
              ? <CalendarEditor cal={calendar} edit={editCalendar} plans={plans} />
              : <Card><CardBody className="text-sm text-muted-foreground">Calendrier « {plan.calendar} » introuvable. <button className="font-medium text-primary hover:underline cursor-pointer" onClick={() => { setCalendar(blankCalendar(plan.calendar)); setDirty((d) => ({ ...d, calendar: true })) }}>Le créer</button></CardBody></Card>)}
          </div>
          <PlanPreview plan={plan} group={group} schedule={schedule} error={scheduleError} courseLabel={courseInfo?.full_title} onLabPdf={openLabPdf} labBusy={labBusy} />
        </div>
      )}

      <NewPlanDialog open={newOpen} onOpenChange={setNewOpen} courses={courses} calendars={calendars} teachers={teachers}
        initialCourse={new URLSearchParams(location.search).get('course') ?? undefined} initialSession={new URLSearchParams(location.search).get('session') ?? undefined}
        onCreate={async (p, cal) => {
          try {
            if (cal) await api.saveCalendar(cal)
            await api.saveCoursePlan(p)
            await refreshLists()
            await open(p.course, p.name)
            setTab('schedule'); setNewOpen(false)
          } catch (e) { toast.error((e as Error).message) }
        }} />

      <Dialog open={!!labPdf} onOpenChange={(v) => !v && setLabPdf(null)} title="Laboratoire (PDF)" className="max-w-4xl"
        description={labPdf && <a className="font-medium text-primary hover:underline" href={`/api/previews/${labPdf.pdf}.pdf`} download={labPdf.name}>Télécharger {labPdf.name}</a>}>
        {labPdf && <PdfView title="Laboratoire" url={`/api/previews/${labPdf.pdf}.pdf`} name={labPdf.name} className="h-[70vh]" />}
      </Dialog>
      <IcsImportDialog open={dialog === 'ics-import'} onOpenChange={(v) => setDialog(v ? 'ics-import' : null)} courses={courses}
        initialCourse={plan?.course ?? new URLSearchParams(location.search).get('course') ?? undefined} teacher={plan?.teacher || teachers.default} onDone={openNew} />
      <ImportCourseDialog open={dialog === 'import'} onOpenChange={(v) => setDialog(v ? 'import' : null)} onDone={openNew} />
      {auth.sharing && <SharedCoursesDialog open={dialog === 'shared'} onOpenChange={(v) => setDialog(v ? 'shared' : null)} onDone={openNew} />}
      {plan && <DuplicateDialog plan={plan} calendars={calendars} open={dialog === 'duplicate'} onOpenChange={(v) => setDialog(v ? 'duplicate' : null)} onDone={openNew} />}
      {plan && auth.sharing && (
        <ShareDialog open={dialog === 'share'} onOpenChange={(v) => setDialog(v ? 'share' : null)} target={courseTarget(plan.course, plan.name)}
          title={`${plan.course} · ${plan.name}`} onChanged={refreshLists} />
      )}

      {plan && team && <TeamDialog team={team} plan={plan} open={dialog === 'team'} onOpenChange={(v) => setDialog(v ? 'team' : null)} />}
      {plan && auth.teams && !team && <NewTeamDialog plans={plans} initial={plan} open={dialog === 'team'} onOpenChange={(v) => setDialog(v ? 'team' : null)} />}
      {plan && <MoodleCourseDialog open={dialog === 'moodle'} onOpenChange={(v) => setDialog(v ? 'moodle' : null)} plan={plan} group={group}
        calendar={calendar ?? undefined} dirty={isDirty} />}
      {plan && <CalendarFileDialog open={dialog === 'ics'} onOpenChange={(v) => setDialog(v ? 'ics' : null)} plan={plan} group={group}
        dirty={isDirty} desktop={desktop} />}
      <Dialog open={!!pdf} onOpenChange={(v) => !v && setPdf(null)} title="Échéancier (PDF)" className="max-w-5xl"
        description={pdf && <span className="flex flex-wrap items-center gap-3">
          <Segmented aria-label="Version" value={pdfVersion} onChange={(v) => makePdf(v)}
            options={[{ value: 'etudiant', label: 'Étudiants' }, { value: 'enseignant', label: 'Enseignant' }]} />
          <span className="text-xs text-muted-foreground">{pdfVersion === 'etudiant' ? 'Les diapositives sont liées en PDF.' : 'Les diapositives sont liées en PowerPoint.'}</span>
          <a className="font-medium text-primary hover:underline" href={`/api/previews/${pdf}.pdf`} download={`${pdfName}.pdf`}>Télécharger le PDF</a>
        </span>}>
        {pdf && <PdfView title="Échéancier" url={`/api/previews/${pdf}.pdf`} name={pdfName} className="h-[70vh]" />}
      </Dialog>
    </div>
  )
}

/* ------------------------------------------------------------------ sessions */
function SessionsEditor({ plan, group, edit, when, exams, labs, labUses, categories, sessionCategories, onLabPdf, labBusy, converter }: {
  plan: CoursePlan; group: string; edit: (f: (p: CoursePlan) => CoursePlan) => void; when: Map<number, ScheduleRow>; exams: ExamId[]
  labs: LabSummary[]; labUses: Record<string, PlanLabUse>; categories: PlanCategoryInfo[]; sessionCategories: { category: PlanCategory; auto: PlanCategory }[]; onLabPdf: (lab: string) => void; labBusy: string | null; converter: boolean
}) {
  const kinds = new Set(plan.groups.flatMap((g) => g.meetings.map((m) => m.kind)))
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
  const catInfo = (k: string | undefined) => categories.find((c) => c.key === k)
  const dot = (color: string) => <span className="inline-block h-2.5 w-2.5 shrink-0 rounded-full align-middle" style={{ background: color }} />
  const courseNotes = useAuth().state.course_notes
  let n = { theorie: 0, labo: 0 }

  return (
    <div className="space-y-3">
      {plan.sessions.length === 0 && <p className="text-sm text-muted-foreground">Ajoutez les séances dans l'ordre où elles se donnent : « Cours 1 : MHS », « Labo 1 : pendule », « Examen 1 »…</p>}
      {plan.sessions.map((s, i) => {
        const r = when.get(i)
        if (s.kind !== 'final') n = { ...n, [s.kind]: n[s.kind] + 1 }
        const label = s.kind === 'final' ? 'Examen final' : `${s.kind === 'labo' ? 'Labo' : 'Théo'} ${n[s.kind]}`
        const sc = sessionCategories[i]
        const cat = catInfo(s.category ?? sc?.category)
        const auto = catInfo(sc?.auto)
        return (
          <Card key={i} className={cn('overflow-hidden', s.exam != null && 'border-primary/50')} style={cat ? { borderLeft: `4px solid ${cat.color}` } : undefined}>
            <div className="flex flex-wrap items-center gap-2 border-b bg-muted/40 px-3 py-2" style={cat ? { background: tint(cat.color, '14') } : undefined}>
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
              {categories.length > 0 && <Field label="Couleur dans l'échéancier">
                <Select aria-label="Couleur dans l'échéancier" value={s.category ?? 'auto'} onChange={(v) => set(i, { category: v === 'auto' ? undefined : v as PlanCategory })}
                  options={[{ value: 'auto', label: <span className="inline-flex items-center gap-2">{auto && dot(auto.color)}Automatique{auto ? ` (${auto.label})` : ''}</span> },
                    ...categories.filter((c) => c.key !== 'conge').map((c) => ({ value: c.key, label: <span className="inline-flex items-center gap-2">{dot(c.color)}{c.label}</span> }))]} />
              </Field>}
              <Field label="Notions abordées (une par ligne)">
                <Textarea rows={Math.max(2, (s.topics?.length ?? 0) + 1)} value={(s.topics ?? []).join('\n')}
                  onChange={(e) => set(i, { topics: e.target.value.split('\n') })} onBlur={(e) => set(i, { topics: lines(e.target.value) })}
                  placeholder="Section 1.1 : les MHS" />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Laboratoire / évaluation"><Input value={s.activity ?? ''} placeholder={s.lab ? (r?.activity || 'Laboratoire N : titre') : ''} onChange={(e) => set(i, { activity: e.target.value })} /></Field>
                <Field label="Examen généré"><Select placeholder="Aucun" value={s.exam == null ? '' : String(s.exam)} onChange={(v) => set(i, { exam: v === '' ? null : v === 'final' ? 'final' : Number(v) })} options={examOptions} /></Field>
                <Field label="À remettre"><Input value={(s.due ?? []).join(', ')} onChange={(e) => set(i, { due: e.target.value.split(',').map((x) => x.trimStart()) })} /></Field>
                <Field label="Remarque"><Input value={s.note ?? ''} onChange={(e) => set(i, { note: e.target.value })} /></Field>
              </div>
              {(s.kind === 'labo' || s.lab) && <LabLink s={s} i={i} set={set} labs={labs} use={s.lab ? labUses[s.lab] : undefined}
                first={!s.lab || plan.sessions.findIndex((x) => x.lab === s.lab) === i} onLabPdf={onLabPdf} busy={labBusy === s.lab} />}
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <ListChecks className="h-4 w-4 text-muted-foreground" />
                {s.quiz
                  ? <><span>Quiz :</span><Link className="font-medium text-primary hover:underline" to={quizLink(plan, group, `&quiz=${encodeURIComponent(s.quiz)}`)}>{s.quiz}</Link>
                    <button className="text-xs text-muted-foreground hover:text-foreground cursor-pointer" onClick={() => set(i, { quiz: undefined })}>retirer</button></>
                  : r && s.kind !== 'final' ? <Link className="text-muted-foreground hover:text-primary" to={quizLink(plan, group, `&session=${i}`)}>Créer un quiz de préparation…</Link>
                  : <span className="text-muted-foreground">Pas de quiz</span>}
              </div>
              {s.kind !== 'final' && <SlidesField course={plan.course} s={s} i={i} set={set} converter={converter} />}
              {courseNotes && <NotesField course={plan.course} s={s} i={i} edit={edit} date={r?.date} />}
              <SimsField course={plan.course} s={s} i={i} set={set} />
            </div>
          </Card>
        )
      })}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" onClick={() => insert(plan.sessions.length, { kind: nextKind(), topics: [] })}><Plus className="h-4 w-4" />Séance</Button>
        <Button variant="outline" size="sm" onClick={() => insert(plan.sessions.length, { kind: 'labo', activity: labs.length ? '' : 'Laboratoire ' })}><FlaskConical className="h-4 w-4" />Labo</Button>
        <Button variant="outline" size="sm" onClick={() => insert(plan.sessions.length, { kind: nextKind(), activity: 'Examen ', exam: null })}><GraduationCap className="h-4 w-4" />Examen</Button>
      </div>
    </div>
  )
}

/** The class's slides: the teacher's presentation, and the PDF students get (converted, or uploaded by hand). */
function SlidesField({ course, s, i, set, converter }: {
  course: string; s: PlanSession; i: number; set: (i: number, s: Partial<PlanSession>) => void; converter: boolean
}) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState<'upload' | 'convert' | null>(null)
  async function onFile(f: File | undefined) {
    if (!f) return
    setBusy('upload')
    try {
      const r = await api.uploadSlides(course, f)
      const patch: Partial<PlanSession> = {}
      if (r.slides) { patch.slides = r.slides; patch.slides_pdf = r.slides_pdf ?? undefined }
      else if (r.slides_pdf) patch.slides_pdf = r.slides_pdf
      set(i, patch)
      if (r.warning) toast.warning(r.warning)
      else toast.success(r.converted ? 'Diapositives ajoutées et converties en PDF' : 'Diapositives ajoutées')
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null); if (input.current) input.current.value = '' }
  }
  async function convert() {
    if (!s.slides) return
    setBusy('convert')
    try { set(i, { slides_pdf: (await api.convertSlides(course, s.slides)).slides_pdf }); toast.success('PDF produit') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  const fileLink = (name: string, label: string) => (
    <a className="inline-flex max-w-[14rem] items-center gap-1 truncate font-medium text-primary hover:underline" href={slidesUrl(course, name)} target="_blank" rel="noreferrer" title={name}>{label}</a>
  )
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <Presentation className="h-4 w-4 text-muted-foreground" />
      <input ref={input} type="file" className="hidden" accept=".pptx,.ppt,.ppsx,.pps,.odp,.key,.pdf" onChange={(e) => onFile(e.target.files?.[0])} />
      {!s.slides && !s.slides_pdf && <button className="text-muted-foreground hover:text-primary cursor-pointer disabled:opacity-50" disabled={busy !== null} onClick={() => input.current?.click()}>
        {busy === 'upload' ? 'Téléversement…' : 'Ajouter les diapositives (PowerPoint ou PDF)…'}</button>}
      {(s.slides || s.slides_pdf) && <>
        <span>Diapositives :</span>
        {s.slides && fileLink(s.slides, s.slides)}
        {s.slides_pdf
          ? fileLink(s.slides_pdf, s.slides ? 'PDF (étudiants)' : s.slides_pdf)
          : <span className="inline-flex items-center gap-1 text-xs text-warning"><AlertTriangle className="h-3.5 w-3.5" />pas de PDF pour les étudiants</span>}
        {s.slides && !s.slides_pdf && converter && <button className="text-xs text-primary hover:underline cursor-pointer disabled:opacity-50" disabled={busy !== null} onClick={convert}>
          {busy === 'convert' ? 'Conversion…' : 'convertir'}</button>}
        <button className="text-xs text-muted-foreground hover:text-foreground cursor-pointer disabled:opacity-50" disabled={busy !== null} onClick={() => input.current?.click()}
          title={s.slides && !s.slides_pdf ? 'Téléversez le PDF, ou une nouvelle version de la présentation' : 'Une nouvelle version (même nom : les liens restent les mêmes)'}>
          {busy === 'upload' ? 'téléversement…' : s.slides && !s.slides_pdf ? 'téléverser le PDF' : 'remplacer'}</button>
        <button className="text-xs text-muted-foreground hover:text-foreground cursor-pointer" onClick={() => set(i, { slides: undefined, slides_pdf: undefined })}>retirer</button>
      </>}
    </div>
  )
}

const WHEN: { value: string; label: string }[] = [
  { value: 'now', label: 'Tout de suite' }, { value: '-7', label: 'Une semaine avant' }, { value: '-2', label: 'Deux jours avant' },
  { value: '-1', label: 'La veille' }, { value: '0', label: 'Le jour du cours' }, { value: '1', label: 'Le lendemain' },
]
/** '2026-09-02', -1 -> « 1 sept. » */
const openingDay = (date: string, days: number) => {
  const d = new Date(`${date}T12:00:00`); d.setDate(d.getDate() + days)
  return d.toLocaleDateString('fr-CA', { day: 'numeric', month: 'short' })
}

/** The class's course notes: PDFs the accepted students open from their own space, from the chosen day on. */
function NotesField({ course, s, i, edit, date }: {
  course: string; s: PlanSession; i: number; edit: (f: (p: CoursePlan) => CoursePlan) => void; date?: string
}) {
  const input = useRef<HTMLInputElement>(null)
  const replacing = useRef('')
  const [busy, setBusy] = useState(false)
  const notes = s.notes_cours ?? []
  const change = (f: (list: CourseNote[]) => CourseNote[]) => edit((p) => ({ ...p, sessions: p.sessions.map((x, j) => {
    if (j !== i) return x
    const list = f(x.notes_cours ?? [])
    return { ...x, notes_cours: list.length ? list : undefined }
  }) }))
  const patch = (file: string, v: Partial<CourseNote>) => change((list) => list.map((n) => (n.file === file ? { ...n, ...v } : n)))
  const pick = (replace = '') => { replacing.current = replace; input.current?.click() }
  async function onFiles(files: File[]) {
    if (!files.length) return
    setBusy(true)
    try {
      if (replacing.current) {
        await api.uploadCourseNote(course, files[0], replacing.current)
        toast.success('Nouvelle version en ligne')
      } else {
        for (const f of files) {
          const r = await api.uploadCourseNote(course, f)
          change((list) => (list.some((n) => n.file === r.file) ? list : [...list, { ...r, when: 0 }]))
        }
        toast.success("Notes de cours ajoutées. Enregistrez l'échéancier pour les publier à la date prévue.")
      }
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false); if (input.current) input.current.value = '' }
  }
  return (
    <div className="space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <BookOpen className="h-4 w-4 text-muted-foreground" aria-hidden />
        <input ref={input} type="file" className="hidden" multiple accept=".pdf,application/pdf" aria-label="Notes de cours (PDF)" onChange={(e) => onFiles(Array.from(e.target.files ?? []))} />
        {!!notes.length && <span>Notes de cours :</span>}
        <button className="text-muted-foreground hover:text-primary cursor-pointer disabled:opacity-50" disabled={busy} onClick={() => pick()}>
          {busy ? 'Téléversement…' : notes.length ? 'ajouter un PDF…' : 'Ajouter des notes de cours (PDF)…'}</button>
      </div>
      {notes.map((n) => {
        const when = String(n.when)
        const options = WHEN.some((w) => w.value === when) ? WHEN : [...WHEN, { value: when, label: `${Math.abs(Number(when))} jours ${Number(when) < 0 ? 'avant' : 'après'}` }]
        return (
          <div key={n.file} className="flex flex-wrap items-center gap-2 rounded-lg border p-2">
            <Input aria-label="Titre des notes de cours" className="min-w-40 flex-1" value={n.title} maxLength={150} onChange={(e) => patch(n.file, { title: e.target.value })} />
            <Select aria-label="Visible par les étudiants" className="w-44" value={when} onChange={(v) => patch(n.file, { when: v === 'now' ? 'now' : Number(v) })} options={options} />
            <div className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
              <span>{n.when === 'now' ? "Visible dès l'enregistrement" : date ? `Visible le ${openingDay(date, n.when)}` : 'Sans date : pas visible'}</span>
              <a className="font-medium text-primary hover:underline" href={courseNoteUrl(course, n.file)} target="_blank" rel="noreferrer">ouvrir</a>
              <button className="hover:text-foreground cursor-pointer disabled:opacity-50" disabled={busy} onClick={() => pick(n.file)}>remplacer</button>
              <button className="hover:text-foreground cursor-pointer" onClick={() => change((list) => list.filter((x) => x.file !== n.file))}>retirer</button>
            </div>
          </div>
        )
      })}
    </div>
  )
}

/** The course's simulations, loaded once per course for every session row. */
const simCache = new Map<string, Promise<SimSummary[]>>()
function useCourseSims(course: string) {
  const [items, setItems] = useState<SimSummary[] | null>(null)
  useEffect(() => {
    let live = true
    if (!simCache.has(course)) simCache.set(course, api.simulations(course).then((r) => r.items).catch(() => { simCache.delete(course); return [] }))
    simCache.get(course)!.then((x) => { if (live) setItems(x) })
    return () => { live = false }
  }, [course])
  return items
}

/** Simulations shown in this class: linked in the students' calendar and embedded in the Moodle week. */
function SimsField({ course, s, i, set }: { course: string; s: PlanSession; i: number; set: (i: number, s: Partial<PlanSession>) => void }) {
  const sims = useCourseSims(course)
  const chosen = s.simulations ?? []
  if (!chosen.length && !sims?.length) return null
  const title = (slug: string) => sims?.find((x) => x.slug === slug)?.title ?? `${slug} (introuvable)`
  const left = (sims ?? []).filter((x) => !chosen.includes(x.slug))
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <Clapperboard className="h-4 w-4 text-muted-foreground" />
      {chosen.length > 0 && <span>Simulations :</span>}
      {chosen.map((slug) => (
        <span key={slug} className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5">
          <Link className="font-medium text-primary hover:underline" to={`/simulations?course=${encodeURIComponent(course)}&sim=${encodeURIComponent(slug)}`}>{title(slug)}</Link>
          <button className="text-muted-foreground hover:text-foreground cursor-pointer" title="Retirer" onClick={() => set(i, { simulations: chosen.filter((x) => x !== slug) })}><X className="h-3 w-3" /></button>
        </span>
      ))}
      {left.length > 0 && <select className="h-7 rounded-md border bg-background px-1 text-xs text-muted-foreground" value=""
        onChange={(e) => e.target.value && set(i, { simulations: [...chosen, e.target.value] })}>
        <option value="">{chosen.length ? 'Ajouter…' : 'Joindre une simulation…'}</option>
        {left.map((x) => <option key={x.slug} value={x.slug}>{x.title}{x.mode === 'manim' ? ' (vidéo)' : ''}</option>)}
      </select>}
    </div>
  )
}

const NO_BOX = 'aucun'
const CUSTOM_BOX = '__custom'

/** Link a session to a lab of the bank, and choose what students hand in for it this semester. */
function LabLink({ s, i, set, labs, use, first, onLabPdf, busy }: {
  s: PlanSession; i: number; set: (i: number, s: Partial<PlanSession>) => void; labs: LabSummary[]
  use?: PlanLabUse; first: boolean; onLabPdf: (lab: string) => void; busy: boolean
}) {
  const lab = labs.find((l) => l.id === s.lab)
  const missing = !!s.lab && !lab && labs.length > 0
  const boxValue = s.remettre_text?.trim() ? CUSTOM_BOX : s.remettre || ''
  const options = [{ value: '', label: 'Aucun' }, ...labs.map((l) => ({
    value: l.id, label: `${l.number != null ? `Labo ${l.number} · ` : ''}${l.title}${l.shared_by ? ` (${l.shared_by})` : ''}`,
  }))]
  if (missing) options.push({ value: s.lab!, label: `${s.lab} (introuvable)` })
  const dateLabel = (d: string | null | undefined) => d ? new Date(`${d}T12:00`).toLocaleDateString('fr-CA', { weekday: 'short', day: 'numeric', month: 'short' }) : ''
  return (
    <div className="space-y-3 rounded-lg border border-dashed p-3">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Laboratoire de la banque" className="min-w-0 flex-1">
          <Select value={s.lab ?? ''} placeholder="Aucun" onChange={(v) => set(i, v ? { lab: v } : { lab: undefined, lab_number: undefined, remettre: undefined, remettre_text: undefined, remettre_date: undefined })} options={options} />
        </Field>
        {s.lab && lab && <>
          <Button variant="outline" size="sm" onClick={() => onLabPdf(s.lab!)} disabled={busy} title="Le labo avec son numéro, la session et la date de remise">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileDown className="h-4 w-4" />}PDF
          </Button>
          <Link to={`/labs?id=${encodeURIComponent(s.lab)}`} className="inline-flex h-8 items-center gap-1 rounded-lg px-2 text-sm text-muted-foreground hover:bg-muted hover:text-foreground" title="Modifier le laboratoire"><ExternalLink className="h-4 w-4" /></Link>
        </>}
      </div>
      {missing && <p className="flex gap-1.5 text-xs text-danger"><AlertTriangle className="h-3.5 w-3.5 shrink-0" />Ce laboratoire n'est plus dans la banque.</p>}
      {s.lab && !first && <p className="text-xs text-muted-foreground">Suite du laboratoire {use?.number ?? ''} : le travail à remettre se règle à sa première séance.</p>}
      {s.lab && first && <>
        {use && <div className="flex flex-wrap gap-1.5">
          <Badge tone="primary">Laboratoire {use.number}</Badge>
          {use.due_date && boxValue !== NO_BOX && <Badge>Remise : {dateLabel(use.due_date)}{s.remettre_date ? '' : ' (période suivante)'}</Badge>}
        </div>}
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Numéro"><Input type="number" min={1} max={99} value={s.lab_number ?? ''} placeholder={use?.number != null ? String(use.number) : ''}
            onChange={(e) => set(i, { lab_number: e.target.value === '' ? undefined : Number(e.target.value) })} /></Field>
          <Field label="Travail à remettre" className="sm:col-span-2">
            <Select value={boxValue || '__default'} onChange={(v) => set(i, v === CUSTOM_BOX
              ? { remettre: undefined, remettre_text: s.remettre_text || 'Remettez … avant le <<date_remise>>.' }
              : { remettre: v === '__default' ? undefined : v, remettre_text: undefined })}
              options={[{ value: '__default', label: `Par défaut${lab?.default_variant && lab.default_variant !== NO_BOX ? ` (${lab.default_variant})` : lab?.variants[0] && !lab?.default_variant ? ` (${lab.variants[0]})` : ''}` },
                ...(lab?.variants ?? []).map((v) => ({ value: v, label: v })), { value: CUSTOM_BOX, label: 'Texte propre à cette session…' }, { value: NO_BOX, label: 'Aucun encadré' }]} />
          </Field>
        </div>
        {boxValue === CUSTOM_BOX && <Field label="Texte de l'encadré (LaTeX)" hint="<<date_remise>> et <<date_labo>> sont remplacés par les dates de l'échéancier.">
          <Textarea rows={3} value={s.remettre_text ?? ''} onChange={(e) => set(i, { remettre_text: e.target.value })} />
        </Field>}
        {boxValue !== NO_BOX && <Field label="Date de remise" hint="Vide : la période de labo qui suit.">
          <Input type="date" value={s.remettre_date ?? ''} onChange={(e) => set(i, { remettre_date: e.target.value || undefined })} />
        </Field>}
      </>}
    </div>
  )
}

function IconBtn({ label, children, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return <button type="button" title={label} aria-label={label} className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30 cursor-pointer" {...rest}>{children}</button>
}

/* ------------------------------------------------------------------ groups */
/** The groups of the course: same sessions, each on its own weekly schedule. Picks the group shown everywhere. */
function GroupBar({ plan, group, onGroup, edit, schedule }: {
  plan: CoursePlan; group: string; onGroup: (g: string) => void; edit: (f: (p: CoursePlan) => CoursePlan) => void; schedule: Schedule | null
}) {
  const cur = groupIndex(plan, group)
  const warnings = new Map(schedule?.groups?.map((g) => [g.code, g.warnings]) ?? [])
  function add() {
    const codes = plan.groups.map((g) => g.code)
    const first = codes[0] || '1'
    let n = Number(first) && /^\d+$/.test(first) ? Number(first) + 1 : plan.groups.length + 1
    while (codes.includes(String(n))) n++
    const code = /^0\d+$/.test(first) ? String(n).padStart(first.length, '0') : String(n)
    const base = plan.groups[cur]
    edit((p) => ({ ...p, groups: [...p.groups.map((g, i) => (i === 0 && !g.code ? { ...g, code: '1' } : g)), { code, teacher: base.teacher, meetings: base.meetings.map((m) => ({ ...m })) }] }))
    onGroup(code)
    toast.info(`Groupe ${code} ajouté avec l'horaire du groupe ${base.code || '1'} : ajustez ses jours dans l'onglet Horaire.`)
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5 rounded-xl border bg-card px-3 py-2">
      <span className="mr-1 text-sm text-muted-foreground">Groupe{plan.groups.length > 1 ? 's' : ''}</span>
      {plan.groups.map((g, i) => (
        <button key={i} type="button" onClick={() => onGroup(g.code)} aria-pressed={i === cur}
          title={[g.teacher, warnings.get(g.code) ? `${warnings.get(g.code)} avertissement(s) pour ce groupe` : ''].filter(Boolean).join(' · ') || undefined}
          className={cn('inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-sm font-medium cursor-pointer',
            i === cur ? 'border-primary bg-accent text-primary' : 'text-muted-foreground hover:bg-muted hover:text-foreground')}>
          {g.code || 'sans numéro'}{g.teacher && <span className="font-normal text-muted-foreground">{g.teacher.split(' ')[0]}</span>}
          {!!warnings.get(g.code) && <AlertTriangle className="h-3.5 w-3.5 text-warning" />}
        </button>
      ))}
      <button type="button" onClick={add} title="Un autre groupe du même cours : mêmes séances, autre horaire"
        className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-sm text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer">
        <Plus className="h-3.5 w-3.5" />Groupe
      </button>
    </div>
  )
}

/* ------------------------------------------------------------------ weekly schedule */
function ScheduleEditor({ plan, categories, teachers, group, onGroup, edit, calendars, onCalendar, onDelete }: {
  plan: CoursePlan; categories: PlanCategoryInfo[]; teachers: { list: string[]; default: string }; group: string; onGroup: (g: string) => void; edit: (f: (p: CoursePlan) => CoursePlan) => void; calendars: CalendarSummary[]
  onCalendar: (code: string) => void; onDelete: () => void
}) {
  const gi = groupIndex(plan, group)
  const g = plan.groups[gi]
  const many = plan.groups.length > 1
  const setG = (f: (g: PlanGroup) => PlanGroup) => edit((p) => ({ ...p, groups: p.groups.map((x, j) => (j === gi ? f(x) : x)) }))
  const setM = (i: number, m: Partial<Meeting>) => setG((x) => ({ ...x, meetings: x.meetings.map((y, j) => (j === i ? { ...y, ...m } : y)) }))
  const setOff = (i: number, o: Partial<DayOff>) => setG((x) => ({ ...x, days_off: (x.days_off ?? []).map((y, j) => (j === i ? { ...y, ...o } : y)) }))
  const codeTaken = many && plan.groups.some((x, j) => j !== gi && x.code === g.code)
  const inOrder = plan.placement === 'ordre'
  function removeGroup() {
    if (!confirm(`Retirer le groupe ${g.code} ? Les séances restent : elles sont communes à tous les groupes.`)) return
    const next = plan.groups.filter((_, j) => j !== gi)
    edit((p) => ({ ...p, groups: next }))
    onGroup(next[0]?.code ?? '')
  }
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title={many ? `Horaire du groupe ${g.code}` : 'Horaire de la semaine'}
          description={(many ? 'Chaque groupe suit les mêmes séances, dans le même ordre, selon son propre horaire. ' : '')
            + (inOrder
              ? 'Les jours de cours, leur durée et leur local. Un labo ne se place que dans un local de labo ; la théorie va partout, y compris dans un local de labo les semaines sans labo.'
              : 'Les jours de cours, leur durée et leur type. Une séance de labo se place sur une période de labo.')} />
        <CardBody className="space-y-2">
          <Field label="Placement des séances" hint={inOrder
            ? 'Les séances suivent leur ordre ; un labo attend la prochaine période en local de labo. La durée d\'un labo de la banque est vérifiée.'
            : 'Chaque séance de labo prend la période de labo suivante, chaque semaine.'}>
            <Segmented aria-label="Placement des séances" value={plan.placement ?? 'type'} onChange={(v) => edit((p) => ({ ...p, placement: v }))}
              options={[{ value: 'ordre', label: 'Dans l\'ordre' }, { value: 'type', label: 'Labo chaque semaine' }]} />
          </Field>
          {g.meetings.map((m, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_1fr_auto] items-end gap-2 border-b pb-3 last-of-type:border-0">
              <Field label="Jour"><Select value={m.day} onChange={(v) => setM(i, { day: v as Weekday })} options={WEEKDAYS.map((d) => ({ value: d, label: dayLabel(d) }))} /></Field>
              <Field label={inOrder ? 'Local' : 'Type'} className="col-span-2"><Segmented value={m.kind} onChange={(k) => setM(i, { kind: k })} options={inOrder ? [{ value: 'theorie', label: 'Classe' }, { value: 'labo', label: 'Local de labo' }] : [{ value: 'theorie', label: 'Théorie' }, { value: 'labo', label: 'Labo' }]} /></Field>
              <Field label="Début" className="order-5"><Input type="time" step={300} value={m.start ?? ''} onChange={(e) => setM(i, { start: e.target.value || undefined })} /></Field>
              <Field label="Heures" className="order-6"><Input type="number" min={0} max={12} step={0.5} value={m.hours ?? ''} onChange={(e) => setM(i, { hours: e.target.value === '' ? undefined : Number(e.target.value) })} /></Field>
              <Field label="Salle" className="order-7"><Input value={m.room ?? ''} onChange={(e) => setM(i, { room: e.target.value })} placeholder="B-202" /></Field>
              <div className="order-4 pb-1"><IconBtn label="Retirer" onClick={() => setG((x) => ({ ...x, meetings: x.meetings.filter((_, j) => j !== i) }))}><X className="h-4 w-4" /></IconBtn></div>
            </div>
          ))}
          <Button variant="outline" size="sm" onClick={() => setG((x) => ({ ...x, meetings: [...x.meetings, { day: 'mercredi', kind: 'theorie', hours: 1.5 }] }))}><Plus className="h-4 w-4" />Période</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={many ? `Groupe ${g.code}` : 'Groupe'} description="Le numéro imprimé sur l'échéancier, et les jours sans cours propres à ce groupe (sortie, absence…) : les congés de toute la session vont dans l'onglet Calendrier." />
        <CardBody className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Numéro du groupe" hint={codeTaken ? 'Un autre groupe porte déjà ce numéro.' : undefined}>
              <Input value={g.code} aria-invalid={codeTaken || (many && !g.code)} onChange={(e) => { const v = e.target.value.replace('/', ''); setG((x) => ({ ...x, code: v })); onGroup(v) }} placeholder="2" />
            </Field>
            {many && <Field label="Titre propre à ce groupe" hint="Vide : le titre de l'échéancier, avec le groupe."><Input value={g.title ?? ''} onChange={(e) => setG((x) => ({ ...x, title: e.target.value }))} /></Field>}
          </div>
          {(g.days_off ?? []).map((o, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2 border-b pb-3 last-of-type:border-0">
              <Field label="Pas de cours le"><Input type="date" value={o.date} onChange={(e) => setOff(i, { date: e.target.value })} /></Field>
              <Field label="Jusqu'au"><Input type="date" value={o.end ?? ''} onChange={(e) => setOff(i, { end: e.target.value || undefined })} /></Field>
              <Field label="Motif" className="order-4 col-span-2"><Input value={o.label ?? ''} onChange={(e) => setOff(i, { label: e.target.value })} placeholder="Sortie au musée" /></Field>
              <IconBtn label="Retirer" onClick={() => setG((x) => ({ ...x, days_off: (x.days_off ?? []).filter((_, j) => j !== i) }))}><X className="h-4 w-4" /></IconBtn>
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => setG((x) => ({ ...x, days_off: [...(x.days_off ?? []), { date: new Date().toISOString().slice(0, 10), label: '' }] }))}><Plus className="h-4 w-4" />Jour sans cours pour ce groupe</Button>
            {many && <Button variant="ghost" size="sm" className="text-danger" onClick={removeGroup}><Trash2 className="h-4 w-4" />Retirer ce groupe</Button>}
          </div>
        </CardBody>
      </Card>
      {many && <Card>
        <CardHeader title="Enseignant de chaque groupe" description="Son nom est imprimé sur l'échéancier du groupe et dans son cours Moodle." />
        <CardBody className="space-y-2">
          {plan.groups.map((x, j) => (
            <div key={j} className="flex items-center gap-3">
              <span className="w-24 shrink-0 text-sm font-medium">Groupe {x.code || '?'}</span>
              <Input list="planner-teachers" aria-label={`Enseignant du groupe ${x.code}`} value={x.teacher ?? ''} placeholder={plan.teacher || teachers.default}
                onChange={(e) => { const v = e.target.value; edit((p) => ({ ...p, groups: p.groups.map((y, k) => (k === j ? { ...y, teacher: v } : y)) })) }} />
            </div>
          ))}
        </CardBody>
      </Card>}
      <Card>
        <CardHeader title="Session et titre" description={many ? 'Communs à tous les groupes.' : undefined} />
        <CardBody className="grid gap-3 sm:grid-cols-2">
          <Field label="Calendrier de la session" className="sm:col-span-2"><Select value={plan.calendar} onChange={onCalendar} options={calendars.filter((c) => !c.error).map((c) => ({ value: c.code, label: c.title ? `${c.code} · ${c.title}` : c.code }))} /></Field>
          <Field label={many ? 'Enseignant par défaut' : 'Enseignant'} className="sm:col-span-2"
            hint={`Nomme le dossier du cours${plan.folder ? ` : ${plan.folder}` : ' : Cours/Session/Prénom'}, partagé par tous les groupes.`}>
            <Input list="planner-teachers" value={plan.teacher ?? ''} placeholder={teachers.default} onChange={(e) => edit((p) => ({ ...p, teacher: e.target.value }))} />
            <datalist id="planner-teachers">{teachers.list.map((t) => <option key={t} value={t} />)}</datalist>
          </Field>
          <Field label="Titre de l'échéancier" className="sm:col-span-2" hint={many ? 'Vide : « Échéancier — Automne 2026 · Groupe 2 ». Le numéro de chaque groupe est ajouté au titre.' : 'Vide : « Échéancier — Automne 2026 · Groupe 2 ».'}><Input value={plan.title ?? ''} onChange={(e) => edit((p) => ({ ...p, title: e.target.value }))} /></Field>
          <Field label="Ligne sous le titre" className="sm:col-span-2"><Input value={plan.intro ?? ''} onChange={(e) => edit((p) => ({ ...p, intro: e.target.value }))} placeholder="Les numéros de section renvoient au manuel…" /></Field>
        </CardBody>
      </Card>
      {categories.length > 0 && <Card>
        <CardHeader title="Code de couleur" description="La couleur de chaque type de séance, à l'écran et dans le PDF de l'échéancier. Le type de chaque séance se choisit dans l'onglet Séances (automatique par défaut)." />
        <CardBody className="grid gap-2 sm:grid-cols-2">
          {categories.map((c) => (
            <label key={c.key} className="flex items-center gap-2.5 rounded-lg border px-2.5 py-1.5 text-sm" style={{ background: tint(c.color, '14') }}>
              <input type="color" aria-label={`Couleur : ${c.label}`} value={c.color.toLowerCase()} className="h-7 w-9 shrink-0 cursor-pointer rounded border-0 bg-transparent p-0"
                onChange={(e) => { const v = e.target.value.toUpperCase(); edit((p) => ({ ...p, colors: { ...p.colors, [c.key]: v } })) }} />
              <span className="flex-1">{c.label}</span>
              {c.color.toUpperCase() !== c.default.toUpperCase() && <button type="button" className="text-xs text-muted-foreground hover:text-foreground cursor-pointer"
                onClick={() => edit((p) => { const { [c.key]: _, ...rest } = p.colors ?? {}; return { ...p, colors: rest } })}>par défaut</button>}
            </label>
          ))}
        </CardBody>
      </Card>}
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
function PlanPreview({ plan, group, schedule, error, courseLabel, onLabPdf, labBusy }: {
  plan: CoursePlan; group: string; schedule: Schedule | null; error: string; courseLabel?: string; onLabPdf: (lab: string) => void; labBusy: string | null
}) {
  return (
    <Card className="min-w-0 self-start xl:sticky xl:top-24">
      <CardHeader
        title={<span className="flex flex-wrap items-center gap-2">Aperçu {schedule && <Badge tone="primary">{schedule.session}</Badge>}</span>}
        description={`${plan.course}${courseLabel ? ` · ${courseLabel}` : ''}${group ? ` · groupe ${group}` : ''}`}
        action={schedule && <div className="flex gap-1.5 text-xs">
          {(['theorie', 'labo'] as const).filter((k) => schedule.counts[k].slots || schedule.counts[k].sessions).map((k) => (
            <Badge key={k} tone={schedule.counts[k].sessions > schedule.counts[k].slots ? 'danger' : 'default'}>
              {schedule.placement === 'ordre' ? (k === 'theorie' ? 'Séances' : 'Labos / locaux de labo') : KIND_LABEL[k]} {schedule.counts[k].sessions}/{schedule.counts[k].slots}
            </Badge>))}
        </div>} />
      {schedule && <ColorLegend categories={schedule.categories} rows={schedule.rows} />}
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
                <tr key={`${r.date}-${r.kind}-${i}`} className={cn('align-top', newWeek && i > 0 && 'border-t', off && 'text-muted-foreground')}
                  style={r.color ? { background: tint(r.color) } : undefined}>
                  <td className="px-3 py-2 tabular-nums text-muted-foreground" style={r.color ? { boxShadow: `inset 4px 0 0 ${r.color}` } : undefined}>{newWeek ? r.week : ''}</td>
                  <td className="whitespace-nowrap px-3 py-2">{r.status === 'final' && r.end && r.end !== r.date ? `${r.date_label} →` : r.date_label}
                    {r.swap_label && <div className="text-xs text-warning">{r.swap_label}</div>}</td>
                  <td className="whitespace-nowrap px-3 py-2 font-medium">{off ? <span className="italic font-normal">Congé</span> : r.slot_label}
                    {r.hours_label && !off && <div className="text-xs font-normal text-muted-foreground">{r.start ? `${r.start.replace(':', ' h ')} · ` : ''}{r.hours_label}{r.room ? ` · ${r.room}` : ''}</div>}</td>
                  {off ? <td colSpan={2} className="px-3 py-2 italic">{r.label}</td>
                    : r.status === 'free' ? <td colSpan={2} className="px-3 py-2 italic text-muted-foreground">Période libre
                        {r.due_labs.length > 0 && <div className="text-xs not-italic font-medium text-primary">À remettre : {r.due_labs.join(', ')}</div>}</td>
                    : <>
                      <td className="px-3 py-2">{r.topics.map((t) => <div key={t}>{t}</div>)}{r.note && <div className="text-xs text-muted-foreground">{r.note}</div>}</td>
                      <td className="px-3 py-2">
                        {r.activity && <div className={cn(r.exam != null && 'font-semibold')}>{r.activity}</div>}
                        {r.lab && !r.lab_missing && <button type="button" onClick={() => onLabPdf(r.lab!)} disabled={labBusy === r.lab}
                          className="mt-0.5 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline cursor-pointer disabled:opacity-50">
                          {labBusy === r.lab ? <Loader2 className="h-3 w-3 animate-spin" /> : <FlaskConical className="h-3 w-3" />}PDF du labo</button>}
                        {r.lab_missing && <div className="text-xs text-danger">Labo introuvable : {r.lab}</div>}
                        {r.due.length > 0 && <div className="text-xs text-muted-foreground">À remettre : {r.due.join(', ')}</div>}
                        {r.due_labs.length > 0 && <div className="text-xs font-medium text-primary">À remettre : {r.due_labs.join(', ')}</div>}
                        {r.session !== null && plan.sessions[r.session]?.quiz && <Link to={quizLink(plan, group, `&quiz=${encodeURIComponent(plan.sessions[r.session].quiz!)}`)} className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"><ListChecks className="h-3 w-3" />Quiz de préparation</Link>}
                        {r.exam != null && <Link to={`/examens?course=${encodeURIComponent(plan.course)}&exam=${r.exam}&date=${r.date}`} className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"><Sparkles className="h-3 w-3" />Générer l'examen</Link>}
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

/** The color code above the preview: the colors the échéancier uses, with how many séances each. */
function ColorLegend({ categories, rows }: { categories: PlanCategoryInfo[]; rows: ScheduleRow[] }) {
  const count = new Map<string, number>()
  for (const r of rows) if (r.category) count.set(r.category, (count.get(r.category) ?? 0) + 1)
  const used = categories.filter((c) => count.has(c.key))
  if (!used.length) return null
  return (
    <div className="flex flex-wrap gap-1.5 border-b px-4 py-2 sm:px-5" aria-label="Code de couleur">
      {used.map((c) => (
        <span key={c.key} className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs" style={{ background: tint(c.color), borderColor: tint(c.color, '66') }}>
          <span className="h-2 w-2 rounded-full" style={{ background: c.color }} />{c.label}<span className="tabular-nums text-muted-foreground">{count.get(c.key)}</span>
        </span>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------ new plan */
function NewPlanDialog({ open, onOpenChange, courses, calendars, teachers, onCreate, initialCourse, initialSession }: {
  initialCourse?: string; initialSession?: string
  open: boolean; onOpenChange: (v: boolean) => void; courses: Course[]; calendars: CalendarSummary[]; teachers: { list: string[]; default: string }
  onCreate: (p: CoursePlan, newCalendar?: SemesterCalendar) => void
}) {
  const [course, setCourse] = useState('')
  const [cal, setCal] = useState('')
  const [newCal, setNewCal] = useState('')
  const [group, setGroup] = useState('')
  const [teacher, setTeacher] = useState('')
  useEffect(() => {
    if (!open) return
    setTeacher((t) => t || teachers.default)
    setCourse((c) => c || (initialCourse && courses.some((x) => x.code === initialCourse) ? initialCourse : courses[0]?.code) || '')
    // asked for one session: its calendar, or a new one with its code
    const own = initialSession && calendars.find((x) => !x.error && (x.session || x.code) === initialSession)?.code
    if (initialSession && !own) setNewCal((c) => c || initialSession)
    setCal((c) => c || own || (initialSession ? '__new' : calendars.find((x) => !x.error)?.code) || '__new')
  }, [open, courses, calendars]) // eslint-disable-line react-hooks/exhaustive-deps
  const calCode = cal === '__new' ? newCal.trim() : cal
  const name = `${calCode}${group && /^[A-Za-z0-9_-]+$/.test(group) ? `-g${group}` : ''}`
  const valid = course && /^[A-Za-z0-9_-]+$/.test(calCode) && !group.includes('/')
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Nouvel échéancier" description="Un échéancier par cours et session. Ajoutez ensuite les autres groupes du cours dans l'onglet Horaire : ils suivent les mêmes séances, chacun selon son horaire.">
      <div className="space-y-3">
        <Field label="Cours"><Select value={course} onChange={setCourse} options={courses.map((c) => ({ value: c.code, label: c.full_title ? `${c.code} · ${c.full_title}` : c.code }))} /></Field>
        <Field label="Calendrier de la session">
          <Select value={cal} onChange={setCal} options={[...calendars.filter((c) => !c.error).map((c) => ({ value: c.code, label: c.title ? `${c.code} · ${c.title}` : c.code })), { value: '__new', label: 'Nouveau calendrier…' }]} />
        </Field>
        {cal === '__new' && <Field label="Code du nouveau calendrier" hint="Ex. H27 : les congés se règlent ensuite dans l'onglet Calendrier."><Input value={newCal} onChange={(e) => setNewCal(e.target.value.toUpperCase())} placeholder="H27" /></Field>}
        <Field label="Enseignant" hint={`Crée le dossier du cours ${[teacher.trim(), calCode || 'Session', courses.find((c) => c.code === course)?.print_code || course].filter(Boolean).join('/')}/ (examens, échéancier, labos, quiz, Moodle), partagé par tous les groupes.`}>
          <Input list="new-plan-teachers" value={teacher} onChange={(e) => setTeacher(e.target.value)} placeholder="Votre nom" />
          <datalist id="new-plan-teachers">{teachers.list.map((t) => <option key={t} value={t} />)}</datalist>
        </Field>
        <Field label="Premier groupe (facultatif)"><Input value={group} onChange={(e) => setGroup(e.target.value)} placeholder="2" /></Field>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button disabled={!valid} onClick={() => onCreate(
            { course, name, calendar: calCode, teacher: teacher.trim() || undefined, placement: 'ordre', groups: [{ code: group, meetings: [{ day: 'lundi', kind: 'theorie', hours: 1.5 }, { day: 'mardi', kind: 'labo', hours: 2 }, { day: 'vendredi', kind: 'theorie', hours: 1.5 }] }], sessions: [] },
            cal === '__new' ? blankCalendar(calCode) : undefined)}>
            <Plus className="h-4 w-4" />Créer {valid ? name : ''}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

/** The schedule opened first: one of the last course chosen, else of a course taught this session. */
async function pickPlan(all: PlanSummary[]): Promise<PlanSummary | undefined> {
  // the session and course chosen on the other pages come first
  const inside = all.filter((p) => inScope(p))
  const plans = inside.length ? inside : all
  const course = await pickCourse([...new Set(plans.map((p) => p.course))])
  return plans.find((p) => p.course === course) ?? plans[0]
}
