import { useEffect, useMemo, useState } from 'react'
import { deletedToast } from '@/lib/undo'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import {
  AlertTriangle, ArrowDown, ArrowUp, CalendarDays, Check, ClipboardCopy, Download, Eye, Lightbulb, ListChecks, Loader2,
  MessageSquare, Plus, Save, Search, Sigma, Sparkles, Trash2, Wand2, X,
} from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import { useConfirm } from '@/components/ui/confirm'
import { MathHtml } from '@/components/MathHtml'
import { BankSourcePicker, keepSource, rememberedSources } from '@/components/BankSourcePicker'
import {
  api, moodleXmlUrl, planIcsUrl, quizItem, type Course, type CoursePlan, type MoodleReport, type PlanSummary, type QuestionSummary, type BankSources,
  type Quiz, type QuizItem, type QuizPreview, type QuizSummary, type Schedule, type Topic,
} from '@/lib/api'
import { cn } from '@/lib/utils'
import { pickCourse, useRememberCourse } from '@/lib/nav'

const KIND_LABEL: Record<string, string> = { multichoice: 'Choix multiple', calculated: 'Calculée', numerical: 'Numérique', essay: 'Texte libre' }
const when = (iso?: string) => {
  if (!iso) return ''
  const d = new Date(iso)
  return d.toLocaleString('fr-CA', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export default function Quizzes() {
  const [params, setParams] = useSearchParams()
  const [courses, setCourses] = useState<Course[]>([])
  const [plans, setPlans] = useState<PlanSummary[]>([])
  const course = params.get('course') || ''
  useRememberCourse(course)
  const planName = params.get('plan') || ''
  const groupParam = params.get('group') || ''
  const [list, setList] = useState<QuizSummary[] | null>(null)
  const [quiz, setQuiz] = useState<Quiz | null>(null)
  const [dirty, setDirty] = useState(false)
  const [plan, setPlan] = useState<CoursePlan | null>(null)
  const [schedule, setSchedule] = useState<Schedule | null>(null)
  const [attach, setAttach] = useState<number | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [picker, setPicker] = useState(false)
  const [preview, setPreview] = useState<QuizPreview | null>(null)
  const [exportOpen, setExportOpen] = useState(false)
  const [autoOpen, setAutoOpen] = useState(false)
  const [confirmDialog, ask] = useConfirm()

  const setParam = (k: string, v: string) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set(k, v); else n.delete(k); return n }, { replace: true })

  useEffect(() => {
    Promise.all([api.courses(), api.plans()]).then(async ([cs, ps]) => {
      setCourses(cs); setPlans(ps.filter((p) => !p.error))
      if (!params.get('course')) {
        const c = await pickCourse(cs)
        const p = ps.find((x) => !x.error && x.course === c)
        setParams((q) => { const n = new URLSearchParams(q); n.set('course', c); if (p) n.set('plan', p.name); return n }, { replace: true })
      }
    }).catch((e) => toast.error(e.message))
  }, [])

  async function refresh() {
    if (!course) return []
    const qs = await api.quizzes(course)
    setList(qs)
    return qs
  }
  useEffect(() => { setList(null); setQuiz(null); refresh().catch((e) => toast.error(e.message)) }, [course])

  useEffect(() => {
    setPlan(null); setSchedule(null)
    if (!course || !planName) return
    api.coursePlan(course, planName).then(async (p) => {
      setPlan(p)
      const g = p.groups.some((x) => x.code === groupParam) ? groupParam : p.groups[0]?.code ?? ''
      setSchedule(await api.schedule(p, undefined, g))
    }).catch(() => setPlan(null))
  }, [course, planName, groupParam])
  // the group whose dates are shown (every group of the échéancier takes the same quizzes, on its own dates)
  const groups = plan?.groups.map((g) => g.code) ?? []
  const group = groups.includes(groupParam) ? groupParam : groups[0] ?? ''
  const manyGroups = groups.length > 1
  const ofGroup = (s: { plan: string; group?: string }) => s.plan === planName && (!manyGroups || s.group === group)

  // open ?quiz=…, or create one for ?session=… (from the Échéancier screen)
  useEffect(() => {
    if (!list) return
    const q = params.get('quiz')
    if (q && quiz?.name !== q) openQuiz(q)
    else if (!q && params.get('session') && plan && schedule) {
      const i = Number(params.get('session'))
      newQuiz(i)
      setParam('session', '')
    }
  }, [list, plan, schedule])

  const sessionRows = useMemo(() => {
    const m = new Map<number, Schedule['rows'][number]>()
    schedule?.rows.forEach((r) => { if (r.session !== null && r.status === 'class') m.set(r.session, r) })
    return m
  }, [schedule])

  async function openQuiz(name: string) {
    if (dirty && !(await ask({ title: 'Abandonner les modifications ?', confirmLabel: 'Abandonner' }))) return
    try {
      const q = await api.quiz(course, name)
      setQuiz(q); setDirty(false); setPreview(null)
      const s = q.sessions?.find((x) => x.plan === planName)
      setAttach(s ? s.session : null)
      setParam('quiz', name)
    } catch (e) { toast.error((e as Error).message) }
  }

  function newQuiz(session?: number) {
    const r = session !== undefined ? sessionRows.get(session) : undefined
    const s = session !== undefined ? plan?.sessions[session] : undefined
    const existing = new Set((list ?? []).map((q) => q.name))
    let name = r ? `${planName}-prep-${String((session ?? 0) + 1).padStart(2, '0')}` : 'quiz'
    for (let i = 2; existing.has(name); i++) name = name.replace(/-\d+$/, '') + `-${i}`
    // groups may meet on other days: then the title names no weekday
    const weekday = manyGroups ? '' : r?.weekday ?? 'vendredi'
    setQuiz({
      course, name, title: r ? (weekday ? `Préparation au cours de ${weekday}` : 'Préparation au cours') : 'Nouveau quiz',
      intro: s?.topics?.length ? [weekday ? `Lecture pour le cours de ${weekday} :` : 'Lecture pour le prochain cours :', ...s.topics.map((t) => `- ${t}`), 'Complétez ensuite le petit quiz de préparation au cours.'].join('\n') : '',
      questions: [], comments: true, tolerance: 2,
    })
    setAttach(session ?? null); setDirty(true); setPreview(null)
    setParam('quiz', '')
  }

  const edit = (f: (q: Quiz) => Quiz) => { setQuiz((q) => (q ? f(q) : q)); setDirty(true) }

  async function save() {
    if (!quiz) return
    setBusy('save')
    try {
      const saved = await api.saveQuiz(quiz, plan && attach !== null ? { plan: plan.name, session: attach } : undefined)
      setQuiz(saved); setDirty(false)
      setParam('quiz', saved.name)
      await refresh()
      if (plan) setPlan(await api.coursePlan(course, plan.name))
      toast.success('Quiz enregistré')
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function remove() {
    if (!quiz || !(await ask({ title: `Supprimer le quiz « ${quiz.title} » ?`, description: 'Il est aussi retiré des séances de l\'échéancier. Les questions restent dans la banque.' }))) return
    const r = await api.deleteQuiz(course, quiz.name).catch((e) => { toast.error(e.message); return null })
    if (r) deletedToast(`Quiz « ${quiz.title} » supprimé`, r.trash_id, () => void refresh())
    setQuiz(null); setDirty(false); setParam('quiz', '')
    await refresh()
  }

  async function showPreview() {
    if (!quiz) return
    setBusy('preview')
    try { setPreview(await api.previewQuiz(quiz)) } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  const linked = useMemo(() => {
    const m = new Map<string, QuizSummary['sessions'][number]>()
    list?.forEach((q) => { const s = q.sessions.find(ofGroup) ?? q.sessions.find((x) => x.plan === planName) ?? q.sessions[0]; if (s) m.set(q.name, s) })
    return m
  }, [list, planName, group, manyGroups])
  const sorted = useMemo(() => [...(list ?? [])].sort((a, b) => (linked.get(a.name)?.date ?? '9').localeCompare(linked.get(b.name)?.date ?? '9') || a.name.localeCompare(b.name)), [list, linked])
  const coursePlans = plans.filter((p) => p.course === course)

  return (
    <div>
      {confirmDialog}
      <PageHeader title="Quiz"
        subtitle="Des quiz faits de questions de la banque, attachés aux séances de l'échéancier, à importer dans Moodle."
        actions={<>
          <div className="w-44"><Select aria-label="Cours" value={course || undefined} onChange={(v) => { setParams({ course: v }, { replace: true }) }} options={courses.map((c) => ({ value: c.code, label: c.code }))} /></div>
          <div className="w-44"><Select aria-label="Échéancier" value={planName || '__none'} onChange={(v) => setParam('plan', v === '__none' ? '' : v)}
            options={[{ value: '__none', label: 'Sans échéancier' }, ...coursePlans.map((p) => ({ value: p.name, label: p.name }))]} /></div>
          {manyGroups && <div className="w-32"><Select aria-label="Groupe" value={group} onChange={(v) => setParam('group', v)}
            options={groups.map((g) => ({ value: g, label: `Groupe ${g}` }))} /></div>}
          {plan && <Button variant="outline" onClick={() => setAutoOpen(true)}><Wand2 className="h-4 w-4" />Créer les quiz de préparation</Button>}
          <Button onClick={() => setExportOpen(true)} disabled={!list?.length}><Download className="h-4 w-4" />Exporter pour Moodle</Button>
        </>} />

      <div className="grid gap-6 p-4 sm:p-6 lg:p-8 xl:grid-cols-[20rem_minmax(0,1fr)]">
        <Card className="self-start">
          <CardHeader title="Quiz du cours" description={list ? `${list.length} quiz` : undefined}
            action={<Button size="sm" variant="outline" onClick={() => newQuiz()}><Plus className="h-4 w-4" />Nouveau</Button>} />
          <div className="max-h-[calc(100vh-15rem)] overflow-auto pb-2">
            {!list && <div className="grid h-24 place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>}
            {list?.length === 0 && <p className="px-5 pb-4 text-sm text-muted-foreground">Aucun quiz. {plan ? 'Créez les quiz de préparation d\'un coup à partir des notions de l\'échéancier, ou un quiz à la fois.' : 'Choisissez un échéancier pour dater les quiz.'}</p>}
            {sorted.map((q) => {
              const s = linked.get(q.name)
              return (
                <button key={q.name} onClick={() => openQuiz(q.name)}
                  className={cn('flex w-full flex-col gap-0.5 border-l-2 px-5 py-2.5 text-left hover:bg-muted cursor-pointer', quiz?.name === q.name ? 'border-primary bg-accent/50' : 'border-transparent')}>
                  <span className="text-sm font-medium">{q.title}</span>
                  <span className="text-xs text-muted-foreground">
                    {s ? `${s.label ? s.label + ' · ' : ''}${s.date_label}` : 'Pas attaché à une séance'} · {q.n_questions} question{q.n_questions > 1 ? 's' : ''}
                  </span>
                </button>
              )
            })}
          </div>
        </Card>

        {!quiz ? (
          <div className="grid min-h-[40vh] place-items-center text-center">
            <div className="max-w-md">
              <ListChecks className="mx-auto h-10 w-10 text-muted-foreground" />
              <h2 className="mt-3 text-lg font-semibold">Préparation au cours</h2>
              <p className="mt-1 text-sm text-muted-foreground">Un quiz par semaine, comme dans Moodle : la lecture à faire et quelques questions conceptuelles ou numériques. Les questions numériques gardent leurs valeurs aléatoires : chaque étudiant reçoit les siennes.</p>
            </div>
          </div>
        ) : (
          <div className="min-w-0 space-y-4">
            <Card>
              <CardHeader title={quiz.title || 'Quiz'} description={<span className="font-mono text-xs">{course}/{quiz.name}</span>}
                action={<div className="flex flex-wrap gap-2">
                  <Button variant="outline" size="sm" onClick={showPreview} disabled={busy !== null || !quiz.questions.length}>
                    {busy === 'preview' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Eye className="h-4 w-4" />}Aperçu Moodle
                  </Button>
                  <Button size="sm" onClick={save} disabled={busy !== null || !dirty}>
                    {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{dirty ? 'Enregistrer' : 'Enregistré'}
                  </Button>
                </div>} />
              <CardBody className="grid gap-3 sm:grid-cols-2">
                <Field label="Titre"><Input value={quiz.title} onChange={(e) => edit((q) => ({ ...q, title: e.target.value }))} /></Field>
                <Field label="Nom du fichier" hint={quiz.sessions ? 'Fixé après le premier enregistrement.' : 'Lettres, chiffres, - et _.'}>
                  <Input value={quiz.name} disabled={!!quiz.sessions} onChange={(e) => edit((q) => ({ ...q, name: e.target.value.replace(/[^A-Za-z0-9_-]/g, '-') }))} />
                </Field>
                <Field label="Séance de l'échéancier" className="sm:col-span-2"
                  hint={plan ? 'Le quiz ferme à 23 h 59 la veille de cette séance et ouvre le jour de la séance précédente.' : 'Choisissez un échéancier en haut pour attacher le quiz à une séance.'}>
                  <Select value={attach === null ? '__none' : String(attach)} onChange={(v) => { setAttach(v === '__none' ? null : Number(v)); setDirty(true) }}
                    options={[{ value: '__none', label: 'Aucune' }, ...(plan?.sessions ?? []).map((s, i) => ({ value: String(i), i, s })).filter((x) => sessionRows.has(x.i)).map(({ value, i, s }) => {
                      const r = sessionRows.get(i)!
                      return { value, label: `${r.slot_label} · ${r.date_label}${s.quiz && s.quiz !== quiz.name ? ` · (quiz ${s.quiz})` : ''} — ${s.topics?.[0] ?? s.activity ?? ''}` }
                    })]} />
                </Field>
                {quiz.sessions?.filter((s) => s.plan === planName).map((s) => (
                  <p key={`${s.plan}-${s.group}`} className={cn('flex items-center gap-2 text-sm sm:col-span-2', ofGroup(s) ? 'text-muted-foreground' : 'text-muted-foreground/70')}><CalendarDays className="h-4 w-4" />
                    {manyGroups && <span className="font-medium">Groupe {s.group} :</span>}
                    Ouvert du {when(quiz.opens || s.opens)} au {when(quiz.closes || s.closes)}</p>
                ))}
                <Field label="Consignes (page du quiz dans Moodle)" className="sm:col-span-2" hint="Les lignes qui commencent par « - » deviennent une liste en gras, comme vos lectures.">
                  <Textarea rows={4} value={quiz.intro ?? ''} onChange={(e) => edit((q) => ({ ...q, intro: e.target.value }))} />
                </Field>
                <div className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2">
                  <span className="flex items-center gap-2 text-sm"><MessageSquare className="h-4 w-4 text-muted-foreground" />Terminer par « Questions ou commentaires? »</span>
                  <Switch checked={quiz.comments} onChange={(v) => edit((q) => ({ ...q, comments: v }))} aria-label="Question de commentaires" />
                </div>
                <Field label="Tolérance des réponses numériques (%)"><Input type="number" min={0} max={50} step={0.5} value={quiz.tolerance} onChange={(e) => edit((q) => ({ ...q, tolerance: Number(e.target.value) }))} /></Field>
              </CardBody>
            </Card>

            <QuestionList quiz={quiz} edit={edit} onAdd={() => setPicker(true)} />

            <div className="flex justify-end">
              <Button variant="ghost" size="sm" className="text-danger" onClick={remove}><Trash2 className="h-4 w-4" />Supprimer ce quiz</Button>
            </div>
          </div>
        )}
      </div>

      {quiz && <QuestionPicker open={picker} onOpenChange={setPicker} course={course} quiz={quiz}
        courseTopics={courses.find((c) => c.code === course)?.topics ?? []}
        topics={attach !== null ? plan?.sessions[attach]?.topics ?? [] : []}
        onAdd={(ids) => edit((q) => ({ ...q, questions: [...q.questions, ...ids.filter((id) => !q.questions.some((x) => quizItem(x).question === id))] }))} />}

      <Dialog open={!!preview} onOpenChange={(v) => !v && setPreview(null)} title={`Aperçu · ${quiz?.title ?? ''}`} className="max-w-3xl"
        description="Ce que les étudiants verront dans Moodle. Les questions calculées montrent la première série de valeurs.">
        {preview && <PreviewBody p={preview} />}
      </Dialog>

      <ExportDialog open={exportOpen} onOpenChange={setExportOpen} course={course} plan={planName} quiz={quiz?.name} group={group} groups={plan ? groups : []} />
      {plan && <AutoDialog open={autoOpen} onOpenChange={setAutoOpen} course={course} plan={plan.name}
        onDone={async () => { await refresh(); setPlan(await api.coursePlan(course, plan.name)) }} />}
    </div>
  )
}

/* ------------------------------------------------------------------ the question list */
function QuestionList({ quiz, edit, onAdd }: { quiz: Quiz; edit: (f: (q: Quiz) => Quiz) => void; onAdd: () => void }) {
  const [info, setInfo] = useState<Record<string, { title: string; type: string; parts: { key: string; label: string }[] } | null>>({})
  useEffect(() => {
    const missing = quiz.questions.map((x) => quizItem(x).question).filter((id) => !(id in info))
    missing.forEach((id) => {
      setInfo((m) => ({ ...m, [id]: null }))
      api.question(id).then((q) => setInfo((m) => ({
        ...m, [id]: { title: q.title, type: q.type, parts: Object.entries(q.meta.solution?.parts ?? {}).filter(([, p]) => p.expr || p.equation).map(([k, p]) => ({ key: k, label: p.label || p.find || k })) },
      }))).catch(() => setInfo((m) => ({ ...m, [id]: { title: 'Question introuvable', type: '', parts: [] } })))
    })
  }, [quiz.questions])
  const setItem = (i: number, it: QuizItem) => edit((q) => ({ ...q, questions: q.questions.map((x, j) => (j === i ? (it.parts?.length || it.points ? it : it.question) : x)) }))
  const move = (i: number, d: -1 | 1) => edit((q) => {
    const xs = [...q.questions]; const j = i + d
    if (j < 0 || j >= xs.length) return q
    ;[xs[i], xs[j]] = [xs[j], xs[i]]
    return { ...q, questions: xs }
  })
  return (
    <Card>
      <CardHeader title="Questions" description="Une question par page dans Moodle. Les questions de développement deviennent une question calculée par partie."
        action={<Button size="sm" onClick={onAdd}><Plus className="h-4 w-4" />Ajouter</Button>} />
      <div className="divide-y">
        {quiz.questions.length === 0 && <p className="px-5 pb-5 text-sm text-muted-foreground">Aucune question. Ajoutez-en de la banque : les suggestions viennent des notions de la séance.</p>}
        {quiz.questions.map((x, i) => {
          const it = quizItem(x)
          const q = info[it.question]
          const dev = q?.type === 'developpement'
          return (
            <div key={it.question} className="flex flex-wrap items-start gap-3 px-5 py-3">
              <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full bg-muted text-xs font-semibold tabular-nums">{i + 1}</span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium">{q?.title ?? '…'}</span>
                  {q && <Badge tone={dev ? 'primary' : 'default'}>{dev ? <><Sigma className="mr-1 inline h-3 w-3" />Numérique</> : 'Choix multiple'}</Badge>}
                </div>
                <div className="truncate font-mono text-xs text-muted-foreground">{it.question}</div>
                {dev && q.parts.length > 0 && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <span className="text-xs text-muted-foreground">Parties :</span>
                    {q.parts.map((p) => {
                      const on = !it.parts?.length || it.parts.includes(p.key)
                      return (
                        <button key={p.key} title={p.label} onClick={() => {
                          const cur = it.parts?.length ? it.parts : q.parts.map((x) => x.key)
                          const next = on ? cur.filter((k) => k !== p.key) : [...cur, p.key].sort()
                          if (next.length) setItem(i, { ...it, parts: next.length === q.parts.length ? [] : next })
                        }}
                          className={cn('rounded-md border px-2 py-0.5 text-xs cursor-pointer', on ? 'border-primary bg-accent text-primary' : 'text-muted-foreground hover:bg-muted')}>
                          {on && <Check className="mr-0.5 inline h-3 w-3" />}{p.key}) {p.label}
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>
              <div className="flex items-center gap-1">
                <Input aria-label="Points" title="Points" className="h-8 w-16" type="number" min={0} step={0.5} placeholder="1"
                  value={it.points ?? ''} onChange={(e) => setItem(i, { ...it, points: e.target.value === '' ? undefined : Number(e.target.value) })} />
                <IconBtn label="Monter" onClick={() => move(i, -1)} disabled={i === 0}><ArrowUp className="h-3.5 w-3.5" /></IconBtn>
                <IconBtn label="Descendre" onClick={() => move(i, 1)} disabled={i === quiz.questions.length - 1}><ArrowDown className="h-3.5 w-3.5" /></IconBtn>
                <IconBtn label="Retirer" onClick={() => edit((qq) => ({ ...qq, questions: qq.questions.filter((_, j) => j !== i) }))}><X className="h-4 w-4" /></IconBtn>
              </div>
            </div>
          )
        })}
      </div>
    </Card>
  )
}

function IconBtn({ label, children, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return <button type="button" title={label} aria-label={label} className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30 cursor-pointer" {...rest}>{children}</button>
}

/* ------------------------------------------------------------------ adding questions */
function QuestionPicker({ open, onOpenChange, course, quiz, topics, courseTopics, onAdd }: {
  open: boolean; onOpenChange: (v: boolean) => void; course: string; quiz: Quiz; topics: string[]; courseTopics: Topic[]; onAdd: (ids: string[]) => void
}) {
  const [topic, setTopic] = useState('__all')
  const [subtopic, setSubtopic] = useState('__all')
  const subtopics = courseTopics.find((t) => t.name === topic)?.subtopics ?? []
  const [tab, setTab] = useState<'suggest' | 'bank'>('suggest')
  const [type, setType] = useState<'all' | 'conceptuel' | 'developpement'>('conceptuel')
  const [search, setSearch] = useState('')
  const [items, setItems] = useState<QuestionSummary[] | null>(null)
  const [picked, setPicked] = useState<string[]>([])
  const [sources, setSources] = useState<BankSources>(rememberedSources)
  const inQuiz = new Set(quiz.questions.map((x) => quizItem(x).question))
  useEffect(() => { if (open) { setPicked([]); setTab(topics.length ? 'suggest' : 'bank') } }, [open])
  useEffect(() => {
    if (!open) return
    setItems(null)
    const t = setTimeout(() => {
      const p = tab === 'suggest'
        ? api.suggestQuestions({ course, topics, n: 12, numeric: type !== 'conceptuel', exclude: [...inQuiz], sources })
          .then((xs) => (type === 'developpement' ? xs.filter((x) => x.type === 'developpement') : xs))
        : api.questions({
          course, type: type === 'all' ? undefined : type, q: search || undefined, scope: 'all',
          topic: topic === '__all' ? undefined : topic, subtopic: topic === '__all' || subtopic === '__all' ? undefined : subtopic,
        }).then((r) => r.items.filter((q) => keepSource(q, sources)))
      p.then(setItems).catch((e) => toast.error(e.message))
    }, 150)
    return () => clearTimeout(t)
  }, [open, tab, type, search, topic, subtopic, sources])
  const toggle = (id: string) => setPicked((xs) => (xs.includes(id) ? xs.filter((x) => x !== id) : [...xs, id]))
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Ajouter des questions" className="max-w-2xl"
      description={topics.length ? `Notions de la séance : ${topics.join(' · ')}` : 'Attachez le quiz à une séance pour obtenir des suggestions.'}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Segmented value={tab} onChange={setTab} options={[{ value: 'suggest', label: <span className="flex items-center gap-1.5"><Lightbulb className="h-3.5 w-3.5" />Suggestions</span> }, { value: 'bank', label: 'Toute la banque' }]} />
          <Segmented value={type} onChange={setType} options={[{ value: 'conceptuel', label: 'Conceptuelles' }, { value: 'developpement', label: 'Numériques' }, { value: 'all', label: 'Toutes' }]} />
        </div>
        <BankSourcePicker course={course} value={sources} onChange={setSources} />
        {tab === 'bank' && (
          <div className="flex flex-wrap gap-2">
            <Select className="h-9 min-w-0 flex-1 basis-48" aria-label="Thème" value={topic} onChange={(v) => { setTopic(v); setSubtopic('__all') }}
              options={[{ value: '__all', label: 'Tous les thèmes' }, ...courseTopics.map((t) => ({ value: t.name, label: t.label }))]} />
            {subtopics.length > 0 && (
              <Select className="h-9 min-w-0 flex-1 basis-48" aria-label="Sous-thème" value={subtopic} onChange={setSubtopic}
                options={[{ value: '__all', label: 'Tous les sous-thèmes' }, ...subtopics.map((s) => ({ value: s.name, label: `${s.name} (${s.n_dev + s.n_concept})` }))]} />
            )}
          </div>
        )}
        {tab === 'bank' && <div className="relative"><Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" /><Input className="pl-9" placeholder="Chercher (titre, thème, texte)" value={search} onChange={(e) => setSearch(e.target.value)} /></div>}
        <div className="max-h-[50vh] divide-y overflow-auto rounded-lg border">
          {!items && <div className="grid h-24 place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>}
          {items?.length === 0 && <p className="p-4 text-sm text-muted-foreground">{tab === 'suggest' ? 'Aucune question de la banque ne correspond aux notions de cette séance.' : 'Aucune question.'}</p>}
          {items?.map((q) => {
            const already = inQuiz.has(q.id)
            const on = picked.includes(q.id)
            return (
              <label key={q.id} className={cn('flex cursor-pointer items-start gap-3 px-3 py-2.5 hover:bg-muted/60', already && 'opacity-50')}>
                <input type="checkbox" className="mt-1 accent-[var(--color-primary)]" checked={on || already} disabled={already} onChange={() => toggle(q.id)} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 text-sm font-medium">{q.title}
                    <Badge tone={q.type === 'developpement' ? 'primary' : 'default'}>{q.type === 'developpement' ? 'Numérique' : 'Choix multiple'}</Badge>
                    {q.times_used > 0 && <span className="text-xs font-normal text-muted-foreground">utilisée {q.times_used}×</span>}
                  </div>
                  <div className="text-xs text-muted-foreground">{q.topic.replace(/_/g, ' ')}{q.subtopic ? ` › ${q.subtopic}` : ''}{q.excerpt ? ` · ${q.excerpt}` : ''}</div>
                </div>
              </label>
            )
          })}
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button disabled={!picked.length} onClick={() => { onAdd(picked); onOpenChange(false) }}><Plus className="h-4 w-4" />Ajouter {picked.length || ''}</Button>
        </div>
      </div>
    </Dialog>
  )
}

/* ------------------------------------------------------------------ preview */
function PreviewBody({ p }: { p: QuizPreview }) {
  return (
    <div className="space-y-4">
      {p.intro_html && <MathHtml html={p.intro_html} className="rounded-lg bg-muted/50 p-4 text-sm" />}
      {p.skipped.map((s) => <p key={s} className="flex gap-2 rounded-lg bg-warning/10 p-2.5 text-sm text-warning"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />Non exportée : {s}</p>)}
      {p.questions.map((q, i) => (
        <div key={i} className="rounded-xl border">
          <div className="flex flex-wrap items-center gap-2 border-b bg-muted/40 px-4 py-2 text-sm">
            <span className="font-semibold">Question {i + 1}</span>
            <Badge tone={q.kind === 'calculated' ? 'primary' : 'default'}>{KIND_LABEL[q.kind]}</Badge>
            <span className="text-xs text-muted-foreground">{q.grade} pt</span>
            {q.kind === 'calculated' && <span className="ml-auto text-xs text-muted-foreground">{q.sets} séries de valeurs</span>}
          </div>
          <div className="space-y-3 p-4">
            <MathHtml html={q.html} className="text-sm" />
            {q.answers && <ol className="space-y-1.5">{q.answers.map((a, j) => (
              <li key={j} className={cn('flex gap-2 rounded-lg border px-3 py-1.5 text-sm', a.correct && 'border-success/60 bg-success/10')}>
                <span className="font-semibold">{String.fromCharCode(65 + j)}.</span><MathHtml html={a.html} />
              </li>))}</ol>}
            {q.kind === 'essay' && <div className="h-16 rounded-lg border border-dashed" />}
            {(q.kind === 'calculated' || q.kind === 'numerical') && <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <span className="rounded-md border px-2 py-1">Réponse : ______</span>
              {q.kind === 'calculated' && <span className="font-mono">= {q.formula}</span>}
              {q.kind === 'numerical' && <span>attendu : {q.answer}</span>}
            </div>}
            {q.feedback && <MathHtml html={q.feedback} className="rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground" />}
            {q.note && <p className="text-xs text-warning">{q.note.replace('valeurs fixes', 'Valeurs fixes (une seule version)')}</p>}
            {q.warnings.map((w) => <p key={w} className="text-xs text-warning">{w}</p>)}
          </div>
        </div>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------ export */
function ExportDialog({ open, onOpenChange, course, plan, quiz, group, groups }: {
  open: boolean; onOpenChange: (v: boolean) => void; course: string; plan: string; quiz?: string; group: string; groups: string[]
}) {
  const [scope, setScope] = useState<'plan' | 'one'>('plan')
  const [rep, setRep] = useState<MoodleReport | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { if (open) setScope(plan ? 'plan' : 'one') }, [open])
  const opts = scope === 'plan' ? { plan: plan || undefined } : { plan: plan || undefined, names: quiz ? [quiz] : [] }
  useEffect(() => {
    if (!open) return
    setRep(null); setError('')
    api.moodleReport(course, opts).then(setRep).catch((e) => setError(e.message))
  }, [open, scope])
  const copy = (t: string) => navigator.clipboard.writeText(t).then(() => toast.success('Copié'))
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Exporter pour Moodle" className="max-w-3xl"
      description="Un fichier XML Moodle : dans votre cours, Banque de questions › Importer › « Format XML Moodle », en cochant « Obtenir la catégorie à partir du fichier ».">
      <div className="space-y-4">
        {quiz && <Segmented value={scope} onChange={setScope} options={[{ value: 'plan', label: plan ? `Tous les quiz de ${plan}` : 'Tous les quiz du cours' }, { value: 'one', label: 'Ce quiz seulement' }]} />}
        {error && <p className="rounded-lg bg-danger/10 p-3 text-sm text-danger">{error}</p>}
        {!rep && !error && <div className="grid h-24 place-items-center text-sm text-muted-foreground"><Loader2 className="mb-2 h-5 w-5 animate-spin" />Préparation des questions et des figures…</div>}
        {rep && <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label="Questions" value={rep.questions} />
            <Stat label="Calculées (valeurs aléatoires)" value={rep.calculated} />
            <Stat label="Quiz" value={rep.quizzes.length} />
          </div>
          <div className="flex flex-wrap gap-2">
            <a href={moodleXmlUrl(course, opts)} download><Button><Download className="h-4 w-4" />Télécharger le fichier XML</Button></a>
            {plan && (groups.length > 1
              ? groups.map((g) => <a key={g} href={planIcsUrl(course, plan, g)} download><Button variant="outline"><CalendarDays className="h-4 w-4" />Calendrier .ics · gr. {g}</Button></a>)
              : <a href={planIcsUrl(course, plan, group)} download><Button variant="outline"><CalendarDays className="h-4 w-4" />Calendrier .ics</Button></a>)}
          </div>
          {[...rep.skipped.map((s) => `Non exportée : ${s}`), ...rep.fixed.map((s) => `Valeurs fixes : ${s.replace(/ : valeurs fixes : /, ' — ')}`), ...rep.warnings].length > 0 && (
            <details className="rounded-lg border p-3 text-sm">
              <summary className="cursor-pointer font-medium">{rep.skipped.length + rep.fixed.length + rep.warnings.length} remarque(s)</summary>
              <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
                {rep.skipped.map((s) => <li key={s} className="text-warning">Non exportée : {s}</li>)}
                {rep.fixed.map((s) => <li key={s}>Une seule version (valeurs fixes) : {s}</li>)}
                {rep.warnings.map((s) => <li key={s}>{s}</li>)}
              </ul>
            </details>
          )}
          <div>
            <h3 className="mb-1 text-sm font-semibold">Ensuite, dans Moodle, pour chaque quiz</h3>
            <p className="mb-2 text-xs text-muted-foreground">Ajoutez une activité Test avec ces dates, puis « Ajouter › depuis la banque de questions » et choisissez sa catégorie (dans « {rep.category_root.replace(/^top\//, '')} »).</p>
            {rep.quizzes.some((q) => q.groups.length > 1) && <p className="mb-2 text-xs text-muted-foreground">Plusieurs groupes : les questions sont les mêmes pour tous. Donnez au test les dates du premier groupe, puis, pour chaque autre groupe, ajoutez une dérogation (Paramètres du test › Dérogations › Dérogations de groupe) avec ses dates.</p>}
            <div className="max-h-72 overflow-auto rounded-lg border">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-card text-left text-xs text-muted-foreground"><tr><th className="px-3 py-2 font-medium">Quiz</th><th className="px-3 py-2 font-medium">Ouverture</th><th className="px-3 py-2 font-medium">Fermeture</th><th /></tr></thead>
                <tbody className="divide-y">
                  {rep.quizzes.map((q) => (
                    <tr key={q.name} className="align-top">
                      <td className="px-3 py-2"><div className="font-medium">{q.title}</div>
                        {q.groups.length > 1
                          ? q.groups.map((g) => <div key={g.group} className="text-xs text-muted-foreground">Groupe {g.group} · {g.week ? `semaine ${g.week} · ` : ''}{g.date_label}</div>)
                          : <div className="text-xs text-muted-foreground">{q.week ? `Semaine ${q.week} · ` : ''}{q.date_label}</div>}</td>
                      <td className="whitespace-nowrap px-3 py-2">{q.groups.length > 1 ? q.groups.map((g) => <div key={g.group}>{when(g.opens) || '—'}</div>) : when(q.opens) || '—'}</td>
                      <td className="whitespace-nowrap px-3 py-2">{q.groups.length > 1 ? q.groups.map((g) => <div key={g.group}>{when(g.closes) || '—'}</div>) : when(q.closes) || '—'}</td>
                      <td className="px-3 py-2 text-right">{q.intro && <button title="Copier la description" aria-label="Copier la description" className="rounded-md p-1.5 text-muted-foreground hover:bg-muted cursor-pointer" onClick={() => copy(q.intro.replace(/^- /gm, '• '))}><ClipboardCopy className="h-4 w-4" /></button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>}
      </div>
    </Dialog>
  )
}

function Stat({ label, value }: { label: string; value: number }) {
  return <div className="rounded-lg border p-3"><div className="text-2xl font-semibold tabular-nums">{value}</div><div className="text-xs text-muted-foreground">{label}</div></div>
}

/* ------------------------------------------------------------------ automatic quizzes */
function AutoDialog({ open, onOpenChange, course, plan, onDone }: { open: boolean; onOpenChange: (v: boolean) => void; course: string; plan: string; onDone: () => void }) {
  const [n, setN] = useState(4)
  const [labs, setLabs] = useState(false)
  const [numeric, setNumeric] = useState(false)
  const [busy, setBusy] = useState(false)
  async function go() {
    setBusy(true)
    try {
      const r = await api.autoQuizzes(course, plan, { n_questions: n, kinds: labs ? ['theorie', 'labo'] : ['theorie'], numeric })
      toast.success(r.created.length ? `${r.created.length} quiz créé(s)` : 'Toutes les séances ont déjà un quiz')
      r.notes.forEach((x) => toast.warning(x))
      onDone(); onOpenChange(false)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Créer les quiz de préparation"
      description={`Un quiz « Préparation au cours de … » pour chaque séance de ${plan} qui n'en a pas : la lecture tirée des notions, et des questions de la banque choisies d'après ces notions (les moins utilisées d'abord). Vous pourrez tout modifier.`}>
      <div className="space-y-3">
        <Field label="Questions par quiz"><Input type="number" min={1} max={10} value={n} onChange={(e) => setN(Number(e.target.value))} /></Field>
        <label className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-sm">Aussi pour les séances de labo<Switch checked={labs} onChange={setLabs} /></label>
        <label className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-sm">Inclure des questions numériques (valeurs aléatoires)<Switch checked={numeric} onChange={setNumeric} /></label>
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button onClick={go} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}Créer</Button>
        </div>
      </div>
    </Dialog>
  )
}

