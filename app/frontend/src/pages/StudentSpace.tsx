import { useCallback, useEffect, useState } from 'react'
import { Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { toast } from 'sonner'
import { BookOpen, CalendarDays, CalendarPlus, ChevronDown, ClipboardList, Clock, FileText, FlaskConical, GraduationCap, Hourglass, Loader2, LogOut, Mic, Moon, NotebookPen, Send, Sun, UserRound } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { VoicePlayer } from '@/components/VoiceComment'
import { useAuth } from '@/lib/auth'
import { fr, pct } from '@/lib/results'
import { sessionName } from '@/lib/sessions'
import { copyUrl, icsUrl, longDate, noteUrl, studentApi, studentVoiceUrl, type EnrolmentStatus, type Mark, type Schedule, type ScheduleRow, type StudentHome, type StudentNote } from '@/lib/students'
import { setDarkMode, useBranding } from '@/lib/theme'
import { cn } from '@/lib/utils'
import { AccountCard } from '@/pages/Settings'
import StudentWork from '@/pages/StudentWork'

const tabs = [
  { to: '/travaux', label: 'Travaux', icon: NotebookPen },
  { to: '/notes', label: 'Notes', icon: ClipboardList },
  { to: '/notes-de-cours', label: 'Notes de cours', icon: BookOpen },
  { to: '/horaire', label: 'Horaire', icon: CalendarDays },
  { to: '/compte', label: 'Mon compte', icon: UserRound },
]
const STATUS: Record<EnrolmentStatus, { label: string; tone: 'success' | 'warning' | 'danger' | 'default' }> = {
  accepted: { label: 'Accepté', tone: 'success' }, pending: { label: 'En attente', tone: 'warning' },
  refused: { label: 'Refusé', tone: 'danger' }, ended: { label: 'Session terminée', tone: 'default' },
}
const Wait = () => <div className="grid place-items-center p-12"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" aria-label="Chargement" /></div>

/** The whole app of a student: the work they hand in, their marks, their corrected copies, their schedule. */
export default function StudentSpace() {
  const { state, logout } = useAuth()
  const branding = useBranding()
  const [home, setHome] = useState<StudentHome | null>(null)
  const [error, setError] = useState('')
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const load = useCallback(() => { studentApi.home().then((h) => { setHome(h); setError('') }).catch((e) => setError(e.message)) }, [])
  useEffect(() => { document.title = 'Mon espace étudiant · CourseGen'; load() }, [load])
  const open = !!home?.enrolments.some((e) => e.status === 'accepted')
  return (
    <div className="flex h-full flex-col">
      <header className="shrink-0 border-b bg-card/80 backdrop-blur">
        <div className="mx-auto flex max-w-4xl items-center gap-3 px-4 pt-3 sm:px-6">
          {branding?.logo ? <img src={branding.logo} alt="" className="h-9 w-9 rounded-lg object-contain" />
            : <div className="grid h-9 w-9 place-items-center rounded-xl bg-primary text-primary-foreground"><GraduationCap className="h-5 w-5" /></div>}
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate font-semibold">{state.user!.name}</div>
            <div className="truncate text-xs text-muted-foreground">Espace étudiant{branding?.school ? ` · ${branding.school}` : ''}</div>
          </div>
          <Button size="icon" variant="ghost" onClick={() => { setDarkMode(!dark); setDark(!dark) }} aria-label={dark ? 'Mode clair' : 'Mode sombre'} title={dark ? 'Mode clair' : 'Mode sombre'}>
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </Button>
          <Button size="icon" variant="ghost" onClick={logout} aria-label="Se déconnecter" title="Se déconnecter"><LogOut className="h-4 w-4" /></Button>
        </div>
        <nav aria-label="Navigation principale" className="mx-auto mt-2 flex max-w-4xl gap-1 overflow-x-auto px-1 sm:px-5">
          {tabs.filter((t) => t.to !== '/notes-de-cours' || state.course_notes).map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} className={({ isActive }) => cn('-mb-px flex shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 px-2.5 py-2 sm:px-3 text-sm font-medium transition-colors',
              isActive ? 'border-primary text-primary' : 'border-transparent text-muted-foreground hover:text-foreground')}>
              <Icon className="hidden h-4 w-4 sm:block" aria-hidden />{label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main className="min-h-0 flex-1 overflow-auto">
        <div className="mx-auto max-w-4xl space-y-5 p-4 sm:p-6">
          {error ? <p role="alert" className="text-sm text-danger">{error} <button className="underline cursor-pointer" onClick={load}>Réessayer</button></p> : !home ? <Wait /> : (
            <Routes>
              <Route path="/travaux" element={open ? <StudentWork home={home} /> : <NotYet home={home} />} />
              <Route path="/notes" element={open ? <Marks home={home} /> : <NotYet home={home} />} />
              {state.course_notes && <Route path="/notes-de-cours" element={open ? <CourseNotes home={home} /> : <NotYet home={home} />} />}
              <Route path="/horaire" element={open ? <Schedules home={home} /> : <NotYet home={home} />} />
              <Route path="/compte" element={<><Teachers home={home} onChange={setHome} /><AccountCard narrow /></>} />
              <Route path="*" element={<Navigate to="/travaux" replace />} />
            </Routes>
          )}
        </div>
      </main>
    </div>
  )
}

function NotYet({ home }: { home: StudentHome }) {
  const waiting = home.enrolments.filter((e) => e.status === 'pending').map((e) => e.teacher)
  return (
    <Card><CardBody className="grid place-items-center gap-3 py-12 text-center">
      <Hourglass className="h-8 w-8 text-muted-foreground" aria-hidden />
      {waiting.length ? (<>
        <h1 className="text-lg font-semibold">En attente de votre enseignant</h1>
        <p className="max-w-md text-sm text-muted-foreground">{waiting.join(', ')} doit accepter votre demande. Vos travaux à remettre, vos notes, vos copies corrigées et votre horaire apparaîtront ensuite ici.</p>
      </>) : (<>
        <h1 className="text-lg font-semibold">Aucun cours ouvert</h1>
        <p className="max-w-md text-sm text-muted-foreground">Votre demande a été refusée ou la session est terminée. Vous pouvez faire une demande à un enseignant dans « Mon compte ».</p>
      </>)}
    </CardBody></Card>
  )
}

/* ------------------------------------------------------------------ marks */
function Marks({ home }: { home: StudentHome }) {
  const [marks, setMarks] = useState<Mark[] | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { studentApi.marks().then(setMarks).catch((e) => setError(e.message)) }, [])
  if (error) return <p role="alert" className="text-sm text-danger">{error}</p>
  if (!marks) return <Wait />
  const places = new Map<string, { course: string; title: string; session: string; teacher: string; marks: Mark[] }>()
  for (const e of home.enrolments) for (const c of e.classes) {
    const key = `${e.teacher_id}|${c.course}|${c.session}`
    if (!places.has(key)) places.set(key, { ...c, teacher: e.teacher, marks: marks.filter((m) => m.teacher_id === e.teacher_id && m.course === c.course && m.session === c.session) })
  }
  return <>
    <h1 className="sr-only">Mes notes</h1>
    {[...places].map(([key, p]) => (
      <Card key={key}>
        <CardHeader title={p.title || p.course} description={[p.title && p.course, sessionName(p.session), p.teacher].filter(Boolean).join(' · ')} />
        {!p.marks.length ? <CardBody><p className="text-sm text-muted-foreground">Aucune note publiée pour l'instant.</p></CardBody>
          : <ul className="divide-y">{p.marks.map((m) => <MarkRow key={m.id} m={m} />)}</ul>}
      </Card>
    ))}
  </>
}

function MarkRow({ m }: { m: Mark }) {
  const [open, setOpen] = useState(false)
  const Icon = m.kind === 'exam' ? FileText : FlaskConical
  return (
    <li className="px-4 py-3 sm:px-5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent text-primary"><Icon className="h-4 w-4" aria-hidden /></div>
        <div className="min-w-0 flex-1">
          <div className="font-medium">{m.title}</div>
          {m.date && <div className="text-xs text-muted-foreground">{longDate(m.date)}</div>}
        </div>
        {m.absent || m.total === null ? <Badge tone="warning">Absent</Badge> : (
          <div className="text-right tabular-nums">
            <div className="text-lg font-semibold leading-tight">{pct(m.pct)}</div>
            <div className="text-xs text-muted-foreground">{fr(m.total, 2)} / {fr(m.max, 2)}</div>
          </div>
        )}
      </div>
      {(m.copy || !!m.questions.length) && (
        <div className="mt-2 flex flex-wrap gap-2 sm:pl-13">
          {m.copy && (
            <a href={copyUrl(m.id)} target="_blank" rel="noreferrer" className="inline-flex h-8 items-center gap-1.5 rounded-lg border bg-card px-3 text-sm font-medium hover:bg-muted">
              <FileText className="h-4 w-4" aria-hidden />Voir ma copie corrigée
            </a>
          )}
          {!!m.questions.length && (
            <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
              Points par {m.kind === 'exam' ? 'question' : 'critère'}<ChevronDown className={cn('h-4 w-4 transition-transform', open && 'rotate-180')} aria-hidden />
            </Button>
          )}
        </div>
      )}
      {!!m.voices.length && (
        <section aria-label="Commentaires audio de votre enseignant" className="mt-3 rounded-lg border sm:ml-13">
          <h2 className="flex items-center gap-1.5 border-b px-3 py-2 text-xs font-medium text-muted-foreground"><Mic className="h-3.5 w-3.5" aria-hidden />Commentaires audio de votre enseignant</h2>
          <ul className="divide-y">
            {m.voices.map((v) => (
              <li key={v.file} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-3 py-2">
                <span className="min-w-32 flex-1 text-sm font-medium">{v.title}{v.where && <span className="ml-2 text-xs font-normal text-muted-foreground">{v.where}</span>}</span>
                <div className="w-full sm:w-72"><VoicePlayer src={studentVoiceUrl(m.id, v.file)} seconds={v.seconds} /></div>
              </li>
            ))}
          </ul>
        </section>
      )}
      {open && (
        <dl className="mt-3 divide-y rounded-lg border text-sm sm:ml-13">
          {m.questions.map((q) => (
            <div key={q.label} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 px-3 py-2">
              <dt className="min-w-0 flex-1 font-medium">{q.label}
                {!!q.parts.length && <span className="ml-3 text-xs font-normal text-muted-foreground tabular-nums">{q.parts.map((p) => `${p.label} ${fr(p.points, 2)}/${fr(p.max, 2)}`).join('   ')}</span>}
              </dt>
              <dd className="tabular-nums">{fr(q.points, 2)} / {fr(q.max, 2)}</dd>
            </div>
          ))}
        </dl>
      )}
    </li>
  )
}

/* ------------------------------------------------------------------ course notes */
function NoteLinks({ notes, link }: { notes: StudentNote[]; link: (file: string) => string }) {
  return (
    <ul className="mt-2 flex flex-wrap gap-2">
      {notes.map((n) => (
        <li key={n.file} className="min-w-0 max-w-full">
          <a href={link(n.file)} target="_blank" rel="noreferrer" className="inline-flex min-h-8 max-w-full items-center gap-1.5 rounded-lg border bg-card px-3 py-1 text-sm font-medium hover:bg-muted">
            <BookOpen className="h-4 w-4 shrink-0 text-primary" aria-hidden /><span className="min-w-0 break-words">{n.title}</span>
          </a>
        </li>
      ))}
    </ul>
  )
}

/** The course notes already open, the latest class first. */
function CourseNotes({ home }: { home: StudentHome }) {
  const classes = home.enrolments.flatMap((e) => e.classes.filter((c) => c.schedule).map((c) => ({ ...c, eid: e.id, teacher: e.teacher })))
  return <>
    <h1 className="sr-only">Mes notes de cours</h1>
    {!classes.length && <Card><CardBody><p className="text-sm text-muted-foreground">Votre enseignant n'a pas mis d'échéancier en ligne pour ce cours.</p></CardBody></Card>}
    {classes.map((c) => (
      <Card key={`${c.eid}/${c.index}`}>
        <CardHeader title={c.title || c.course} description={[c.title && c.course, c.group && `groupe ${c.group}`, sessionName(c.session), c.teacher].filter(Boolean).join(' · ')} />
        <ClassNotes eid={c.eid} index={c.index} />
      </Card>
    ))}
  </>
}

function ClassNotes({ eid, index }: { eid: number; index: number }) {
  const [data, setData] = useState<Schedule | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { studentApi.schedule(eid, index).then(setData).catch((e) => setError(e.message)) }, [eid, index])
  if (error) return <CardBody><p role="alert" className="text-sm text-danger">{error}</p></CardBody>
  if (!data) return <Wait />
  const rows = data.rows.filter((r) => r.course_notes.length).reverse()
  const link = (f: string) => noteUrl(eid, index, f)
  if (!rows.length && !data.undated_notes.length) return <CardBody><p className="text-sm text-muted-foreground">Aucune note de cours pour l'instant. Elles apparaissent ici au fil de la session.</p></CardBody>
  return (
    <ul className="divide-y">
      {!!data.undated_notes.length && <li className="px-4 py-3 sm:px-5"><div className="text-sm font-medium">Pour la session</div><NoteLinks notes={data.undated_notes} link={link} /></li>}
      {rows.map((r, i) => (
        <li key={`${r.date}-${i}`} className="px-4 py-3 text-sm sm:px-5">
          <div className="font-medium">{r.activity || r.topics[0] || r.slot_label}</div>
          <div className="text-xs text-muted-foreground">{[r.slot_label, r.date_label].filter(Boolean).join(' · ')}</div>
          <NoteLinks notes={r.course_notes} link={link} />
        </li>
      ))}
    </ul>
  )
}

/* ------------------------------------------------------------------ schedule */
function Schedules({ home }: { home: StudentHome }) {
  const all = home.enrolments.flatMap((e) => e.classes.map((c) => ({ ...c, eid: e.id, teacher: e.teacher, key: `${e.id}/${c.index}` })))
  const withPlan = all.filter((c) => c.schedule)
  const [pick, setPick] = useState(withPlan[0]?.key ?? '')
  const [data, setData] = useState<Schedule | null>(null)
  const [error, setError] = useState('')
  const [past, setPast] = useState(false)
  const cur = withPlan.find((c) => c.key === pick)
  useEffect(() => {
    if (!cur) return
    let here = true
    setData(null); setError('')
    studentApi.schedule(cur.eid, cur.index).then((d) => { if (here) setData(d) }).catch((e) => { if (here) setError(e.message) })
    return () => { here = false }
  }, [pick]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!cur) return <Card><CardBody><p className="text-sm text-muted-foreground">Votre enseignant n'a pas mis d'échéancier en ligne pour ce cours.</p></CardBody></Card>
  const over = (r: ScheduleRow) => (r.end ?? r.date) < (data?.today ?? '')
  const nPast = data?.rows.filter(over).length ?? 0
  const rows = data?.rows.filter((r) => past || !over(r)) ?? []
  return (
    <Card>
      <CardHeader title={<h1>{cur.title || cur.course}</h1>} description={[cur.title && cur.course, cur.group && `groupe ${cur.group}`, sessionName(cur.session), cur.teacher].filter(Boolean).join(' · ')}
        action={<a href={icsUrl(cur.eid, cur.index)} className="inline-flex h-8 items-center gap-1.5 rounded-lg border bg-card px-3 text-sm font-medium hover:bg-muted"><CalendarPlus className="h-4 w-4" aria-hidden />Ajouter à mon agenda</a>} />
      {withPlan.length > 1 && (
        <div className="border-b px-4 py-3 sm:px-5">
          <Select aria-label="Cours" value={pick} onChange={setPick} options={withPlan.map((c) => ({ value: c.key, label: [c.title || c.course, c.group && `groupe ${c.group}`, c.teacher].filter(Boolean).join(' · ') }))} />
        </div>
      )}
      {error ? <CardBody><p role="alert" className="text-sm text-danger">{error}</p></CardBody> : !data ? <Wait /> : <>
        {!!nPast && <div className="border-b px-3 py-2 sm:px-4"><Button size="sm" variant="ghost" onClick={() => setPast(!past)}><Clock className="h-4 w-4" />{past ? 'Cacher les dates passées' : `Voir les ${nPast} dates passées`}</Button></div>}
        {!rows.length && <CardBody><p className="text-sm text-muted-foreground">Plus rien à l'horaire pour cette session.</p></CardBody>}
        <ol className="divide-y">{rows.map((r, i) => <Day key={`${r.date}-${i}`} r={r} today={r.date === data.today} link={(f) => noteUrl(cur.eid, cur.index, f)} />)}</ol>
      </>}
    </Card>
  )
}

function Day({ r, today, link }: { r: ScheduleRow; today: boolean; link: (file: string) => string }) {
  const off = r.status === 'off' || r.status === 'cancelled'
  const due = [...r.due, ...r.due_labs]
  const title = r.activity || r.topics[0] || r.slot_label
  const more = r.activity ? r.topics : r.topics.slice(1)
  return (
    <li className={cn('flex gap-3 px-4 py-3 sm:gap-5 sm:px-5', today && 'bg-accent/60')}>
      <div className="w-24 shrink-0 text-sm sm:w-28">
        <div className="font-medium">{r.date_label}</div>
        <div className="text-xs text-muted-foreground">{today ? "Aujourd'hui" : r.end ? `au ${longDate(r.end)}` : `Semaine ${r.week}`}</div>
      </div>
      <div className="w-1 shrink-0 rounded-full" style={{ background: r.color ?? 'var(--border)' }} aria-hidden />
      <div className="min-w-0 flex-1 text-sm">
        {off ? <div className="text-muted-foreground">{r.label}</div> : <>
          <div className="font-medium">{title}</div>
          <div className="text-xs text-muted-foreground">{[r.slot_label !== title && r.slot_label, r.start && r.start.replace(':', ' h '), r.hours_label, r.room, r.swap_label].filter(Boolean).join(' · ')}</div>
          {!!more.length && <ul className="mt-1 list-disc pl-4 text-muted-foreground">{more.map((t) => <li key={t}>{t}</li>)}</ul>}
          {r.note && <p className="mt-1 whitespace-pre-wrap">{r.note}</p>}
          {!!r.course_notes.length && <NoteLinks notes={r.course_notes} link={link} />}
        </>}
        {!!due.length && <p className="mt-1.5"><Badge tone="warning">À remettre</Badge> {due.join(' ; ')}</p>}
      </div>
    </li>
  )
}

/* ------------------------------------------------------------------ teachers */
function Teachers({ home, onChange }: { home: StudentHome; onChange: (h: StudentHome) => void }) {
  const [teacher, setTeacher] = useState('')
  const [busy, setBusy] = useState(false)
  const taken = new Set(home.enrolments.filter((e) => e.status === 'pending' || e.status === 'accepted').map((e) => e.teacher_id))
  const free = home.teachers.filter((t) => !taken.has(t.id))
  const ask = async () => {
    setBusy(true)
    try { onChange(await studentApi.ask(Number(teacher))); setTeacher(''); toast.success('Demande envoyée') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const s = home.student
  return (
    <Card>
      <CardHeader title={<h1>Mes enseignants</h1>} description={`${s.first_name} ${s.last_name} · numéro d'admission ${s.da}`} />
      <ul className="divide-y">
        {home.enrolments.map((e) => (
          <li key={e.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 sm:px-5">
            <div className="min-w-0 flex-1">
              <div className="font-medium">{e.teacher}</div>
              {e.classes.map((c) => <div key={c.index} className="text-xs text-muted-foreground">{[c.title || c.course, c.group && `groupe ${c.group}`, sessionName(c.session)].filter(Boolean).join(' · ')} · accès jusqu'au {longDate(c.until)}</div>)}
            </div>
            <Badge tone={STATUS[e.status].tone}>{STATUS[e.status].label}</Badge>
          </li>
        ))}
      </ul>
      <CardBody className="border-t">
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Ajouter un enseignant" className="min-w-56 flex-1">
            <Select value={teacher} onChange={setTeacher} placeholder="Choisir un enseignant" options={free.map((t) => ({ value: String(t.id), label: t.name }))} />
          </Field>
          <Button onClick={ask} disabled={!teacher || busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}Envoyer la demande</Button>
        </div>
      </CardBody>
    </Card>
  )
}
