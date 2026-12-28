import { useEffect, useMemo, useRef, useState } from 'react'
import { deletedToast } from '@/lib/undo'
import { toast } from 'sonner'
import {
  AlertTriangle, ArrowLeftRight, Clock, Download, FileCheck2, FolderOpen, Loader2, Lock, Minus, Plus,
  Pencil, RefreshCw, Send, Sparkles, Trash2, Unlock, UserPlus, Wand2, X, FilePlus2, GraduationCap,
} from 'lucide-react'
import { PageHeader } from '@/App'
import { WordButton } from '@/components/WordButton'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader, Difficulty } from '@/components/ui/card'
import { BankSourcePicker, rememberedSources } from '@/components/BankSourcePicker'
import { DatePicker } from '@/components/ui/datepicker'
import { Dialog } from '@/components/ui/dialog'
import * as RD from '@radix-ui/react-dialog'
import QuestionEditor from '@/pages/QuestionEditor'
import { Field, Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import {
  api, shareApi, exportZipUrl, type Config, type Course, type ExamDef, type ExamId, type ExamRequest, type ExportResult, type Placed, type Plan,
  type ExamSlot, type QType, type QuestionSummary, type Topic,
} from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { cn, durationText, examLabel, fileBaseName, frNumber, isoDate, sessionCode } from '@/lib/utils'
import { Link, useLocation } from 'react-router-dom'
import { CopiesCard, CoverageView, DEFAULT_ADAPT, FormulaSheetRow, SeedBadge, SeedField } from '@/components/ExamExtras'
import type { AdaptOptions, BankSources, Material } from '@/lib/api'
import { ExamTopicsCard, statusSuffix } from '@/components/TopicStatus'
import { MakeupStudentsCard, type MakeupStudent } from '@/components/MakeupStudents'
import { fileUrl } from '@/lib/space'
import { pickCourse, useRememberCourse } from '@/lib/nav'

const PROFS_KEY = 'examgen.professors.'
const COPIES_KEY = 'examgen.copies.'

/** Print and adapted-copy settings last used for this course on this browser. */
function rememberedCopies(course: string): { copies?: number; duplex?: boolean; adaptOn?: boolean; adapt?: AdaptOptions } {
  try { return JSON.parse(localStorage.getItem(COPIES_KEY + course) || '{}') || {} } catch { return {} }
}

/** Teachers last chosen for this course on this browser (co-taught courses keep their team). */
function rememberedProfessors(course: string): string[] | null {
  try {
    const v = JSON.parse(localStorage.getItem(PROFS_KEY + course) || 'null')
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && !!x) : null
  } catch { return null }
}

/** One or several teachers: removable chips in print order, plus a menu to add a colleague. */
function ProfessorsPicker({ value, onChange, options, onNew }: { value: string[]; onChange: (v: string[]) => void; options: string[]; onNew: () => void }) {
  const rest = options.filter((p) => !value.includes(p))
  const newButton = <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm text-primary hover:bg-muted cursor-pointer" onClick={onNew}><UserPlus className="h-4 w-4" />Nouveau professeur</button>
  return (
    <div className="space-y-2">
      {value.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Professeurs de l'examen">
          {value.map((p) => (
            <li key={p} className="inline-flex items-center gap-1 rounded-full border bg-muted/60 py-0.5 pl-3 pr-1 text-sm">
              {p}
              <button type="button" className="rounded-full p-0.5 text-muted-foreground hover:bg-background hover:text-foreground cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                aria-label={`Retirer ${p}`} title={value.length === 1 ? 'Au moins un professeur' : 'Retirer'} disabled={value.length === 1}
                onClick={() => onChange(value.filter((x) => x !== p))}><X className="h-3.5 w-3.5" /></button>
            </li>
          ))}
        </ul>
      )}
      <Select key={value.join("\u0001")} value="" onChange={(v) => onChange([...value, v])} aria-label="Ajouter un professeur"
        placeholder={value.length ? 'Ajouter un co-enseignant…' : 'Choisir un professeur…'}
        options={rest.map((p) => ({ value: p, label: p }))} footer={newButton} />
    </div>
  )
}

const DURATIONS = [60, 75, 90, 105, 120, 135, 150, 165, 180, 210, 240]

function nextExamDate() {
  const d = new Date(); d.setDate(d.getDate() + 7); return d
}

export default function Generate({ material = 'examen' }: { material?: Material }) {
  const isExam = material === 'examen'
  const examLayout = isExam   // cover page, answer space, a duration
  const word = { examen: 'Examen', devoir: 'Devoir', exercices: 'Exercices' }[material]
  const numbered = (n: ExamId, title?: string) => (isExam ? examLabel(n, title) : title || `${word} ${n === 'final' ? 'de fin de session' : n}`)
  const [config, setConfig] = useState<Config | null>(null)
  const [courses, setCourses] = useState<Course[]>([])
  const [professors, setProfessors] = useState<string[]>([])
  const [course, setCourse] = useState('')
  useRememberCourse(course)
  const [examNumber, setExamNumber] = useState<ExamId>(1)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [date, setDate] = useState<Date>(nextExamDate)
  const [duration, setDuration] = useState(120)
  const [nVersions, setNVersions] = useState(3)
  const [mode, setMode] = useState<'same' | 'different'>('same')
  const [shuffle, setShuffle] = useState(true)
  const [examDef, setExamDef] = useState<ExamDef | null>(null)
  const [plan, setPlan] = useState<Plan | null>(null)
  const [lastReq, setLastReq] = useState<ExamRequest | null>(null)
  const [locked, setLocked] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState<'plan' | 'export' | null>(null)
  const [result, setResult] = useState<ExportResult | null>(null)
  const [activeVersion, setActiveVersion] = useState(1)
  const [swapSlot, setSwapSlot] = useState<{ key: string; version: number; current: string } | null>(null)
  const [editSlot, setEditSlot] = useState<{ key: string; version: number; original: string; id: string } | null>(null)
  const [addProfOpen, setAddProfOpen] = useState(false)
  const [desktop, setDesktop] = useState(false)
  const [sources, setSources] = useState<BankSources>(rememberedSources)
  const [makeup, setMakeup] = useState(false)
  const [makeupWho, setMakeupWho] = useState<MakeupStudent[]>([])
  const [seedText, setSeedText] = useState('')
  const [copies, setCopies] = useState(0)
  const [duplex, setDuplex] = useState(true)
  const [adaptOn, setAdaptOn] = useState(false)
  const [adapt, setAdapt] = useState<AdaptOptions>(DEFAULT_ADAPT)
  const [sheetAvailable, setSheetAvailable] = useState<boolean | null>(null)
  const location = useLocation()
  const { state: auth } = useAuth()
  // « Refaire » in Examens produits: the whole request of an earlier exam, applied once the course is loaded
  const restoring = useRef<ExamRequest | null>((location.state as { request?: ExamRequest } | null)?.request ?? null)

  useEffect(() => {
    Promise.all([api.config(), api.courses(), api.health()]).then(async ([cfg, cs, h]) => {
      setConfig(cfg); setCourses(cs); setDesktop(h.desktop)
      const def = cfg.default_professor || cfg.professors[0]
      setProfessors(def ? [def] : [])
      setNVersions(cfg.default_versions || 3)
      if (cfg.adapted) setAdapt({ ...DEFAULT_ADAPT, ...cfg.adapted, versions: [] })
      const r = restoring.current
      if (r) {
        const m = r.date.match(/^(\d{4})-(\d{2})-(\d{2})/)
        if (m) setDate(new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])))
        setCourse(r.course); setExamNumber(r.exam_number)
        return
      }
      // opened from a course plan: /examens?course=203-SN3-RE&exam=1&date=2026-09-28
      const q = new URLSearchParams(location.search)
      const wanted = cs.find((c) => c.code === q.get('course'))
      const first = wanted?.code ?? await pickCourse(cs)
      if (first) setCourse(first)
      const ex = q.get('exam')
      if (wanted && ex) setExamNumber(ex === 'final' ? 'final' : Math.max(1, Number(ex) || 1))
      const m = q.get('date')?.match(/^(\d{4})-(\d{2})-(\d{2})$/)
      if (m) setDate(new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])))
    }).catch((e) => toast.error(e.message))
  }, [])

  useEffect(() => {
    if (!course) return
    setPlan(null); setResult(null); setLocked(new Set())
    refreshSheet()
    const r = restoring.current
    if (r && r.course === course && r.exam_number === examNumber) {
      restoring.current = null
      setProfessors(r.professors ?? []); setDuration(r.duration_min); setNVersions(r.n_versions); setMode(r.mode)
      setShuffle(r.shuffle_conceptual !== false); setMakeup(!!r.makeup); setMakeupWho(r.makeup_students ?? []); setSeedText(r.seed ? String(r.seed) : '')
      setCopies(r.print_copies ?? 0); setDuplex(r.duplex !== false)
      setAdaptOn(!!r.adapted); if (r.adapted) setAdapt({ ...DEFAULT_ADAPT, ...r.adapted })
      if (r.exam_def) setExamDef(r.exam_def)
      const locks = { ...(r.locks ?? {}), ...(r.swaps ?? {}) }
      setLocked(new Set(Object.keys(locks)))
      runPlan({ ...r, locks, swaps: {} })
      toast.success('Examen rouvert avec son numéro de tirage', { description: 'Exportez-le pour refaire les mêmes PDF.' })
      return
    }
    const remembered = rememberedProfessors(course)
    if (remembered?.length) setProfessors(remembered)
    const c = rememberedCopies(course)
    setCopies(c.copies ?? 0); setDuplex(c.duplex !== false); setAdaptOn(!!c.adaptOn)
    if (c.adapt) setAdapt({ ...DEFAULT_ADAPT, ...c.adapt })
    api.examDef(course, examNumber, isoDate(date), material).then((d) => { setExamDef(d); setDuration(examLayout ? d.duration_min || 120 : 600) })
  }, [course, examNumber]) // eslint-disable-line react-hooks/exhaustive-deps

  function refreshSheet() {
    if (!course) return
    api.formulaSheet(course, examNumber).then((r) => setSheetAvailable(!!r.text.trim())).catch(() => setSheetAvailable(null))
  }

  useEffect(() => {
    if (!course) return
    try { localStorage.setItem(COPIES_KEY + course, JSON.stringify({ copies, duplex, adaptOn, adapt: { ...adapt, versions: [] } })) } catch { /* private mode */ }
  }, [course, copies, duplex, adaptOn, adapt])

  const courseObj = courses.find((c) => c.code === course)
  const topicLabel = (t: string) => courseObj?.topics.find((x) => x.name === t)?.label ?? t.replace(/_/g, ' ')
  const session = sessionCode(date, config?.sessions)
  const fileName = fileBaseName(config?.naming?.file_pattern, { course: courseObj?.print_code || course, exam: examNumber, session, version: 1, date }) + '.pdf'

  function buildRequest(extra: Partial<ExamRequest> = {}): ExamRequest {
    return {
      course, exam_number: examNumber, date: isoDate(date), professors, duration_min: duration, n_versions: isExam ? nVersions : 1, material,
      mode, shuffle_conceptual: shuffle, shuffle_choices: shuffle, sources, exam_def: examDef ? { ...examDef, duration_min: duration } : undefined,
      makeup, makeup_students: makeup ? makeupWho : [], print_copies: copies, duplex, adapted: adaptOn ? { ...adapt, enabled: true } : null,
      seed: seedText ? Number(seedText) : undefined,
      ...extra,
    }
  }

  function lockKey(version: number, slot: string) { return mode === 'different' ? `${version}:${slot}` : slot }

  function currentLocks(p: Plan | null, onlyLocked: boolean): Record<string, string> {
    const out: Record<string, string> = {}
    if (!p) return out
    for (const v of p.versions) {
      if (mode === 'same' && v.number > 1) break
      for (const q of v.placed) {
        const k = lockKey(v.number, q.slot)
        if (!onlyLocked || locked.has(k)) out[k] = q.question_id
      }
    }
    return out
  }

  async function runPlan(r: ExamRequest) {
    setBusy('plan'); setResult(null)
    try {
      const p = await api.plan(r)
      setPlan(p); setLastReq({ ...r, seed: p.seed }); setActiveVersion(1)
      p.warnings.forEach((w) => toast.warning(w))
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  const generate = () => runPlan(buildRequest({ locks: currentLocks(plan, true) }))
  /** « Nouvelles valeurs »: a new draw, even when a draw number was typed. */
  const redraw = () => { setSeedText(''); runPlan(buildRequest({ locks: currentLocks(plan, true), seed: undefined })) }

  async function doExport() {
    if (!lastReq) return
    setBusy('export')
    try {
      // print and adapted-copy options may change after the preview without changing the questions
      const r = await api.exportExam({ ...lastReq, print_copies: copies, duplex, adapted: adaptOn ? { ...adapt, enabled: true } : null,
        exam_def: lastReq.exam_def && examDef ? { ...lastReq.exam_def, formula_sheet: examDef.formula_sheet } : lastReq.exam_def })
      setResult(r)
      toast.success(`${r.files.length} PDF créés`, { description: `Numéro de tirage ${r.seed}` })
      r.warnings.forEach((w) => toast.warning(w))
    } catch (e) { toast.error((e as Error).message, { duration: 12000 }) } finally { setBusy(null) }
  }

  async function applySwap(newId: string) {
    if (!swapSlot || !lastReq) return
    const locks = currentLocks(plan, false)
    const k = lockKey(swapSlot.version, swapSlot.key)
    locks[k] = newId
    setLocked((s) => new Set(s).add(k))
    setSwapSlot(null)
    await runPlan({ ...lastReq, locks })
  }

  /** Open a drawn question in the editor, over the exam. A colleague's question is first copied into my bank. */
  async function openEditor(p: Placed, version: number) {
    const slot = { key: p.slot, version, original: p.question_id }
    if (!p.shared_by) { setEditSlot({ ...slot, id: p.question_id }); return }
    try {
      const r = await shareApi.copy(p.question_id)
      toast.success('Copiée dans votre banque', { description: `La question de ${p.shared_by} reste intacte ; vous modifiez votre copie.` })
      setEditSlot({ ...slot, id: r.id })
    } catch (e) { toast.error((e as Error).message) }
  }

  /** Saved: the exam keeps this question (under its new id if it was renamed or copied) and the preview is drawn again with the same draw number. */
  async function questionSaved(newId: string) {
    if (!editSlot || !lastReq) { setEditSlot(null); return }
    const locks = currentLocks(plan, false)
    for (const k of Object.keys(locks)) if (locks[k] === editSlot.original) locks[k] = newId
    const k = lockKey(editSlot.version, editSlot.key)
    locks[k] = newId
    setLocked((s) => new Set(s).add(k))
    setEditSlot(null)
    await runPlan({ ...lastReq, locks })
  }

  async function saveStructure() {
    if (!examDef) return
    try {
      await api.saveExamDef({ ...examDef, duration_min: duration, material })
      toast.success(`Structure de « ${numbered(examNumber, examDef.title)} » enregistrée`)
      await refreshCourses()
    } catch (e) { toast.error((e as Error).message) }
  }

  async function refreshCourses() {
    try { setCourses(await api.courses()) } catch { /* keep the current list */ }
  }

  /** Add the next numbered exam, or the final exam, with a starting structure saved right away. */
  async function addExam(n: ExamId) {
    try {
      const d = await api.examDef(course, n, isoDate(date), material)
      await api.saveExamDef({ ...d, material })
      await refreshCourses()
      setExamNumber(n)
      toast.success(`${numbered(n)} ajouté`, { description: n === 'final' ? 'Il pige dans tous les thèmes du cours. Ajustez la structure au besoin.' : undefined })
    } catch (e) { toast.error((e as Error).message) }
  }

  async function removeExam() {
    try {
      const { exams, trash_id } = await api.deleteExamDef(course, examNumber, material)
      const restored = () => void refreshCourses()
      await refreshCourses()
      setDeleteOpen(false)
      if (typeof examNumber === 'number' && examNumber <= 3) {
        deletedToast(`${numbered(examNumber)} réinitialisé`, trash_id, restored)
        const d = await api.examDef(course, examNumber, isoDate(date), material); setExamDef(d); setDuration(examLayout ? d.duration_min || 120 : 600)
      } else {
        deletedToast(`${numbered(examNumber, examDef?.title)} retiré`, trash_id, restored)
        setExamNumber(exams[0] ?? 1)
      }
    } catch (e) { toast.error((e as Error).message) }
  }

  function pickProfessors(list: string[]) {
    setProfessors(list)
    if (course) try { localStorage.setItem(PROFS_KEY + course, JSON.stringify(list)) } catch { /* private mode */ }
  }

  async function addProfessor(name: string) {
    if (!config || !name.trim()) return
    const professors = Array.from(new Set([...config.professors, name.trim()]))
    const cfg = await api.saveConfig({ professors })
    setConfig(cfg); pickProfessors([...professors.filter((p) => p !== name.trim()), name.trim()]); setAddProfOpen(false)
  }

  const solSuffix = config?.naming?.solution_suffix || '_solution'
  const isSol = (name: string) => name.replace(/\.pdf$/i, '').endsWith(solSuffix)
  const version = plan?.versions.find((v) => v.number === activeVersion) ?? plan?.versions[0]
  const stats = useMemo(() => {
    if (!version) return null
    const time = version.placed.reduce((a, p) => a + (p.time_min ?? 0), 0)
    const pts = version.placed.reduce((a, p) => a + p.points, 0)
    const diff = version.placed.reduce((a, p) => a + (p.difficulty ?? 0), 0) / Math.max(1, version.placed.length)
    return { time, pts, diff }
  }, [version])

  // topics of the questions drawn (all versions), for the DM / NE warnings once the exam is generated
  const placedTopics = useMemo(() => {
    if (!plan || !examDef || JSON.stringify(plan.exam_def.sections) !== JSON.stringify(examDef.sections)) return []
    return [...new Set(plan.versions.flatMap((v) => v.placed.map((p) => p.topic ?? '')).filter(Boolean))]
  }, [plan, examDef])

  const savedExams = (isExam ? courseObj?.exams : courseObj?.homework?.[material]) ?? []
  const examIds = useMemo(() => {
    // exams 1 to 3 are always offered; teachers add more and the final exam as needed
    const ids = new Set<ExamId>([1, 2, 3, ...savedExams])
    ids.add(examNumber)
    const key = (n: ExamId) => (n === 'final' ? Infinity : n)
    return [...ids].sort((a, b) => key(a) - key(b))
  }, [savedExams, examNumber])
  const examOptions = examIds.map((n) => {
    const title = n === examNumber && examDef?.number === n ? examDef.title : isExam ? courseObj?.exam_titles?.[String(n)] : undefined
    return { value: String(n), label: n === 'final' ? <span className="flex items-center gap-1.5"><GraduationCap className="h-3.5 w-3.5 text-primary" />{numbered(n, title)}</span> : numbered(n, title) }
  })
  const nextNumber = Math.max(0, ...examIds.filter((n): n is number => n !== 'final')) + 1
  const hasFinal = examIds.includes('final')
  const isBuiltIn = typeof examNumber === 'number' && examNumber <= 3
  const examFooter = (
    <>
      <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm text-primary hover:bg-muted cursor-pointer" onClick={() => addExam(nextNumber)}><FilePlus2 className="h-4 w-4" />Ajouter : {numbered(nextNumber)}</button>
      {isExam && !hasFinal && <button className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm text-primary hover:bg-muted cursor-pointer" onClick={() => addExam('final')}><GraduationCap className="h-4 w-4" />Ajouter l'examen final</button>}
    </>
  )

  return (
    <div>
      <PageHeader title={{ examen: 'Générer un examen', devoir: 'Créer un devoir', exercices: 'Créer des exercices supplémentaires' }[material]}
        subtitle={isExam ? 'Choisissez les paramètres, vérifiez la sélection, puis exportez les PDF.'
          : 'Une seule version, un en-tête simple et les questions à la suite, sans espace pour répondre. Le solutionnaire suit.'}
        actions={plan && (
          <Button size="lg" onClick={doExport} disabled={!!busy}>
            {busy === 'export' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
            Exporter les PDF
          </Button>
        )} />

      <div className="grid grid-cols-1 gap-6 p-4 sm:p-6 lg:p-8 xl:grid-cols-[400px_minmax(0,1fr)]">
        <div className="space-y-6">
          <Card>
            <CardHeader title="Paramètres" description={examLayout ? 'Ce qui apparaît sur la page couverture' : 'Ce qui apparaît dans l\'en-tête'} />
            <CardBody className="space-y-4">
              <Field label={professors.length > 1 ? 'Professeurs' : 'Professeur'} hint={professors.length > 1 ? 'Tous les noms sont imprimés sur la page couverture, dans cet ordre.' : undefined}>
                <ProfessorsPicker value={professors} onChange={pickProfessors} options={config?.professors ?? []} onNew={() => setAddProfOpen(true)} />
              </Field>
              <Field label="Cours">
                <Select value={course} onChange={setCourse}
                  options={courses.map((c) => ({ value: c.code, label: <span>{c.code} <span className="text-muted-foreground">· {c.full_title ?? c.title}</span></span> }))} />
              </Field>
              <div className={cn('grid gap-3', examLayout && 'grid-cols-2')}>
                <Field label={examLayout ? 'Examen' : material === 'devoir' ? 'Devoir' : 'Série'}>
                  <Select value={String(examNumber)} onChange={(v) => setExamNumber(v === 'final' ? 'final' : Number(v))} options={examOptions} footer={examFooter} />
                </Field>
                {examLayout && <Field label="Durée">
                  <Select value={String(duration)} onChange={(v) => setDuration(Number(v))}
                    options={DURATIONS.map((d) => ({ value: String(d), label: durationText(d) }))} />
                </Field>}
              </div>
              <Field label={examLayout ? 'Date' : material === 'devoir' ? 'Date de remise' : 'Date'} hint={<>Session <b>{session}</b> déduite de la date</>}>
                <DatePicker value={date} onChange={setDate} />
              </Field>
              {isExam && <>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Versions">
                  <div className="flex h-9 items-center justify-between rounded-lg border bg-card px-1">
                    <Button size="icon" variant="ghost" className="h-7 w-7" aria-label="Une version de moins" disabled={nVersions <= 1} onClick={() => setNVersions(Math.max(1, nVersions - 1))}><Minus className="h-3.5 w-3.5" /></Button>
                    <span className="font-semibold tabular-nums" aria-live="polite" aria-label={`${nVersions} version${nVersions > 1 ? 's' : ''}`}>{nVersions}</span>
                    <Button size="icon" variant="ghost" className="h-7 w-7" aria-label="Une version de plus" disabled={nVersions >= 8} onClick={() => setNVersions(Math.min(8, nVersions + 1))}><Plus className="h-3.5 w-3.5" /></Button>
                  </div>
                </Field>
                <Field label="Mélanger" hint="Ordre des questions conceptuelles et des choix de réponse.">
                  <div className="flex h-9 items-center gap-2 text-sm"><Switch checked={shuffle} onChange={setShuffle} aria-label="Mélanger les questions conceptuelles et les choix" />{shuffle ? 'Oui' : 'Non'}</div>
                </Field>
              </div>
              <Field label="Type d'examen" hint={makeup ? 'Aucune question des versions régulières déjà exportées pour cette session, ni des questions que les élèves choisis ont déjà eues.' : undefined}>
                <Segmented value={makeup ? 'makeup' : 'regular'} onChange={(v) => { const m = v === 'makeup'; setMakeup(m); if (m) setNVersions(1); else setNVersions(config?.default_versions || 3) }} options={[
                  { value: 'regular', label: 'Examen régulier' },
                  { value: 'makeup', label: 'Reprise' },
                ]} />
              </Field>
              <Field label="Versions différentes par">
                <Segmented value={mode} onChange={setMode} options={[
                  { value: 'same', label: 'Valeurs seulement' },
                  { value: 'different', label: 'Questions différentes' },
                ]} />
              </Field>
              </>}
              <SeedField value={seedText} onChange={setSeedText} />
              <div className="rounded-lg bg-muted px-3 py-2 font-mono text-xs text-muted-foreground">{!isExam ? `${courseObj?.print_code || course}_${word}_${examNumber}_${session}.pdf` : makeup ? fileName.replace(/_v1\.pdf$/, '_reprise.pdf') : fileName}</div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Banques de questions" description="D'où viennent les questions tirées." />
            <CardBody><BankSourcePicker course={course} value={sources} onChange={setSources} /></CardBody>
          </Card>

          {makeup && course && (
            <MakeupStudentsCard course={course} exam={examNumber} date={isoDate(date)} value={makeupWho} onChange={setMakeupWho} />
          )}

          {isExam && <CopiesCard copies={copies} onCopies={setCopies} duplex={duplex} onDuplex={setDuplex} adaptOn={adaptOn} onAdaptOn={setAdaptOn}
            adapt={adapt} onAdapt={setAdapt} nVersions={nVersions} duration={duration} />}

          {isExam && examDef && course && (
            <FormulaSheetRow course={course} exam={examNumber} enabled={examDef.formula_sheet !== false} available={sheetAvailable}
              onEnabled={(v) => setExamDef({ ...examDef, formula_sheet: v })} onChanged={refreshSheet} />
          )}

          {isExam && examDef && courseObj && (
            <ExamTopicsCard course={course} exam={examNumber} date={isoDate(date)} def={examDef} placedTopics={placedTopics}
              topics={courseObj.topics} onApply={setExamDef} onStatusChanged={refreshCourses} />
          )}

          {examDef && courseObj && (
            <StructureEditor def={examDef} onChange={setExamDef} courseTopics={courseObj.topics} topics={courseObj.topics.map((t) => ({ value: t.name, label: t.label + statusSuffix(t.status) }))}
              onSave={saveStructure} canDelete={savedExams.includes(examNumber)} deleteLabel={isBuiltIn ? 'Réinitialiser la structure' : `Retirer : ${numbered(examNumber)}`} onDelete={() => setDeleteOpen(true)} />
          )}

          <Button size="lg" className="w-full" onClick={generate} disabled={!!busy || !course}>
            {busy === 'plan' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            {plan ? 'Régénérer' : examLayout ? "Générer l'examen" : 'Choisir les questions'}
          </Button>
        </div>

        <div className="space-y-6">
          {!plan && (
            <Card className="grid min-h-[420px] place-items-center border-dashed">
              <div className="max-w-sm text-center">
                <div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-accent text-primary"><Wand2 className="h-7 w-7" /></div>
                <h3 className="text-lg font-semibold">Prêt à générer</h3>
                <p className="mt-2 text-sm text-muted-foreground">L'application choisit des questions qui respectent la structure et la durée, tire de nouvelles valeurs pour chaque version et calcule les solutions.</p>
              </div>
            </Card>
          )}

          {plan && version && stats && (
            <Card>
              <CardHeader
                title={<span className="flex items-center gap-3">Aperçu <Badge tone="primary">{plan.session}</Badge>{makeup && <Badge tone="warning">Reprise</Badge>}</span>}
                description={<span className="font-mono text-xs">{version.basename}.pdf</span>}
                action={<Button variant="outline" size="sm" onClick={redraw} disabled={!!busy}><RefreshCw className="h-3.5 w-3.5" />Nouvelles valeurs</Button>} />
              <CardBody className="space-y-5">
                <SeedBadge seed={plan.seed} onReuse={seedText === String(plan.seed) ? undefined : () => { setSeedText(String(plan.seed)); toast.success(`Le numéro ${plan.seed} sera réutilisé`, { description: 'Videz le champ « Numéro de tirage » pour revenir aux tirages au hasard.' }) }} />
                {makeup && plan.excluded !== undefined && plan.excluded > 0 && (
                  <p className="text-xs text-muted-foreground">{plan.excluded} question{plan.excluded > 1 ? 's' : ''} déjà vue{plan.excluded > 1 ? 's' : ''} (examen régulier{makeupWho.length ? ' et élèves choisis' : ''}) mise{plan.excluded > 1 ? 's' : ''} de côté.</p>
                )}
                {plan.versions.length > 1 && (
                  <div className="flex flex-wrap gap-2">
                    {plan.versions.map((v) => (
                      <button key={v.number} onClick={() => setActiveVersion(v.number)}
                        className={cn('rounded-lg border px-3 py-1.5 text-sm font-medium cursor-pointer', v.number === version.number ? 'border-primary bg-accent text-primary' : 'hover:bg-muted')}>
                        Version {v.number}
                      </button>
                    ))}
                  </div>
                )}
                {examLayout && <TimeBar time={stats.time} duration={duration} margin={config?.time_margin ?? 0.2} points={stats.pts} diff={stats.diff} />}
                {plan.exam_def.sections.map((sec, si) => {
                  const items = version.placed.filter((p) => p.section === si)
                  if (!items.length) return null
                  return (
                    <div key={si}>
                      <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{sec.title}</h4>
                      <div className="divide-y rounded-xl border">
                        {items.map((p, i) => (
                          <QuestionRow key={p.slot + i} p={p} index={i + 1} topicLabel={topicLabel(p.topic ?? '') + (p.subtopic ? ` › ${p.subtopic}` : '')}
                            locked={locked.has(lockKey(version.number, p.slot))}
                            onLock={() => setLocked((s) => { const n = new Set(s); const k = lockKey(version.number, p.slot); if (n.has(k)) n.delete(k); else n.add(k); return n })}
                            onSwap={() => setSwapSlot({ key: p.slot, version: version.number, current: p.question_id })}
                            onEdit={() => openEditor(p, version.number)} />
                        ))}
                      </div>
                    </div>
                  )
                })}
                {plan.coverage && <CoverageView c={plan.coverage} />}
                {plan.warnings.length > 0 && (
                  <div className="space-y-1 rounded-lg bg-warning/10 p-3 text-sm text-warning">
                    {plan.warnings.map((w) => <div key={w} className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{w}</div>)}
                  </div>
                )}
              </CardBody>
            </Card>
          )}

          {result && (
            <Card>
              <CardHeader title={<span className="flex items-center gap-2"><FileCheck2 className="h-5 w-5 text-success" />Documents prêts</span>}
                description={desktop ? <span className="break-all font-mono text-xs">{result.folder}</span> : <>Aussi dans <Link to="/exports" className="text-primary hover:underline">Examens produits</Link>.</>}
                action={desktop
                  ? <Button variant="outline" size="sm" onClick={() => api.open(result.folder)}><FolderOpen className="h-3.5 w-3.5" />Ouvrir le dossier</Button>
                  : <a href={exportZipUrl(result.course, result.name)} className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-primary px-3 text-sm font-medium text-primary-foreground hover:opacity-90"><Download className="h-3.5 w-3.5" />Tout télécharger (ZIP)</a>} />
              <CardBody className="grid gap-2 sm:grid-cols-2">
                {result.files.map((f) => (
                  <div key={f.name} className="flex min-w-0 items-center gap-2">
                    <a href={fileUrl(f.url)} target="_blank" rel="noreferrer"
                      onClick={(e) => { if (desktop) { e.preventDefault(); api.open(f.path) } }}
                      className={cn('flex min-w-0 flex-1 items-center gap-3 rounded-lg border px-3 py-2.5 text-sm hover:bg-muted', isSol(f.name) && 'bg-accent/40')}>
                      <FileText2 solution={isSol(f.name)} kind={f.kind} />
                      <span className="truncate font-mono text-xs">{f.name}</span>
                    </a>
                    {f.kind !== 'print' && <WordButton pdf={fileUrl(f.url)} name={f.name} />}
                  </div>
                ))}
                {material === 'devoir' && auth.user && (
                  <Link to={`/travaux?devoir=${encodeURIComponent(`${result.course}|${result.name}`)}`} className="flex items-center gap-3 rounded-lg border border-primary/40 bg-accent px-3 py-2.5 text-sm font-medium text-primary hover:opacity-90 sm:col-span-2">
                    <Send className="h-4 w-4 shrink-0" />Publier aux étudiants, qui déposeront leur copie ici</Link>
                )}
              </CardBody>
            </Card>
          )}
        </div>
      </div>

      <EditQuestionDialog id={editSlot?.id ?? null} onClose={() => setEditSlot(null)} onSaved={questionSaved} />
      <SwapDialog open={!!swapSlot} onClose={() => setSwapSlot(null)} req={lastReq} slot={swapSlot}
        exclude={version?.placed.map((p) => p.question_id) ?? []} onPick={applySwap} />
      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}
        title={isBuiltIn ? `Réinitialiser « ${examLabel(examNumber, examDef?.title)} » ?` : `Retirer « ${examLabel(examNumber, examDef?.title)} » ?`}
        description={isBuiltIn
          ? "La structure enregistrée sera supprimée et l'examen reprendra la structure par défaut. Les PDF déjà exportés et les questions de la banque ne sont pas touchés."
          : "L'examen sera retiré de la liste de ce cours. Les PDF déjà exportés et les questions de la banque ne sont pas touchés."}>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setDeleteOpen(false)}>Annuler</Button>
          <Button variant="danger" onClick={removeExam}><Trash2 className="h-4 w-4" />{isBuiltIn ? 'Réinitialiser' : "Retirer l'examen"}</Button>
        </div>
      </Dialog>
      <AddProfessorDialog open={addProfOpen} onClose={() => setAddProfOpen(false)} onAdd={addProfessor} />
    </div>
  )
}

const KIND_BADGE: Record<string, { label: string; title: string; cls: string }> = {
  key: { label: 'CLÉ', title: 'Clé de correction : toutes les versions côte à côte', cls: 'bg-success/15 text-success' },
  print: { label: 'IMP', title: 'Fichier d’impression : versions en alternance', cls: 'bg-warning/15 text-warning' },
  adapted: { label: 'ADA', title: 'Copie adaptée', cls: 'bg-accent text-primary' },
}

export function FileText2({ solution, kind }: { solution: boolean; kind?: string }) {
  const k = kind ? KIND_BADGE[kind] : undefined
  if (k) return <span title={k.title} className={cn('grid h-8 w-8 shrink-0 place-items-center rounded-md text-[10px] font-bold', k.cls)}>{k.label}</span>
  return <span className={cn('grid h-8 w-8 shrink-0 place-items-center rounded-md text-[10px] font-bold', solution ? 'bg-primary text-primary-foreground' : 'bg-danger/10 text-danger')}>{solution ? 'SOL' : 'PDF'}</span>
}

function TimeBar({ time, duration, margin, points, diff }: { time: number; duration: number; margin: number; points: number; diff: number }) {
  const target = duration * (1 - margin)
  const pct = Math.min(100, (time / duration) * 100)
  const over = time > target
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <div className="sm:col-span-2">
        <div className="mb-1.5 flex justify-between text-xs text-muted-foreground">
          <span className="flex items-center gap-1"><Clock className="h-3.5 w-3.5" />Temps estimé {Math.round(time)} min</span>
          <span>cible ≤ {Math.round(target)} min sur {durationText(duration)}</span>
        </div>
        <div className="relative h-2.5 overflow-hidden rounded-full bg-muted">
          <div className={cn('h-full rounded-full transition-all', over ? 'bg-warning' : 'bg-primary')} style={{ width: `${pct}%` }} />
          <div className="absolute top-0 h-full w-0.5 bg-foreground/40" style={{ left: `${(1 - margin) * 100}%` }} />
        </div>
      </div>
      <div className="flex items-center justify-around rounded-lg bg-muted px-2 text-center">
        <div><div className="text-lg font-semibold tabular-nums">{Math.round(points)}</div><div className="text-[10px] uppercase text-muted-foreground">points</div></div>
        <div><div className="text-lg font-semibold tabular-nums">{frNumber(diff)}</div><div className="text-[10px] uppercase text-muted-foreground">difficulté</div></div>
      </div>
    </div>
  )
}

function fmtValues(v: Record<string, unknown>) {
  return Object.entries(v).map(([k, x]) => `${k} = ${typeof x === 'number' ? String(x).replace('.', ',') : String(x).slice(0, 18)}`).join('  ·  ')
}

function QuestionRow({ p, index, topicLabel, locked, onLock, onSwap, onEdit }: { p: Placed; index: number; topicLabel: string; locked: boolean; onLock: () => void; onSwap: () => void; onEdit: () => void }) {
  return (
    <div className="group flex items-center gap-4 px-4 py-3">
      <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-muted text-sm font-semibold tabular-nums">{index}</div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate font-medium">{p.title}</span>
          {p.shared_by && <Badge tone="primary" className="shrink-0">{p.shared_by}</Badge>}
          <Badge>{topicLabel}</Badge>
          {p.answer && <Badge tone="success">Rép. {p.answer}</Badge>}
        </div>
        <div className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">{fmtValues(p.values) || 'aucune variable'}</div>
      </div>
      <div className="hidden items-center gap-4 text-xs text-muted-foreground md:flex">
        <span className="tabular-nums">{p.time_min} min</span>
        <Difficulty value={p.difficulty ?? 0} />
        <span className="w-12 text-right font-medium tabular-nums text-foreground">{Number.isInteger(p.points) ? p.points : frNumber(p.points, 2)} pts</span>
      </div>
      <div className="flex items-center gap-1">
        <Button size="icon" variant="ghost" title={p.shared_by ? 'Modifier une copie de cette question' : 'Modifier cette question'} aria-label={`Modifier la question ${index} : ${p.title}`} onClick={onEdit}><Pencil className="h-4 w-4" /></Button>
        <Button size="icon" variant="ghost" title="Remplacer cette question" aria-label={`Remplacer la question ${index} : ${p.title}`} onClick={onSwap}><ArrowLeftRight className="h-4 w-4" /></Button>
        <Button size="icon" variant={locked ? 'subtle' : 'ghost'} title={locked ? 'Déverrouiller' : 'Verrouiller (garder lors de la régénération)'} aria-label={locked ? `Déverrouiller la question ${index}` : `Verrouiller la question ${index}`} aria-pressed={locked} onClick={onLock}>
          {locked ? <Lock className="h-4 w-4" /> : <Unlock className="h-4 w-4 opacity-50" />}
        </Button>
      </div>
    </div>
  )
}

/** The question editor, nearly full screen, over the exam being made. */
function EditQuestionDialog({ id, onClose, onSaved }: { id: string | null; onClose: () => void; onSaved: (id: string) => void }) {
  return (
    <RD.Root open={!!id} onOpenChange={(v) => !v && onClose()}>
      <RD.Portal>
        <RD.Overlay className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[2px]" />
        <RD.Content aria-describedby={undefined} onEscapeKeyDown={(e) => e.preventDefault()} onPointerDownOutside={(e) => e.preventDefault()}
          className="fixed inset-2 z-50 overflow-auto rounded-xl border bg-background shadow-2xl sm:inset-4 lg:inset-6">
          <RD.Title className="sr-only">Modifier la question</RD.Title>
          {id && <QuestionEditor key={id} id={id} onSaved={onSaved} onClose={onClose} />}
        </RD.Content>
      </RD.Portal>
    </RD.Root>
  )
}

function SwapDialog({ open, onClose, req, slot, exclude, onPick }: { open: boolean; onClose: () => void; req: ExamRequest | null; slot: { key: string; current: string } | null; exclude: string[]; onPick: (id: string) => void }) {
  const [items, setItems] = useState<QuestionSummary[] | null>(null)
  useEffect(() => {
    if (!open || !req || !slot) return
    setItems(null)
    api.alternatives({ ...req, slot: slot.key, exclude }).then(setItems).catch((e) => toast.error(e.message))
  }, [open, slot?.key]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()} title="Remplacer la question" description="Choisissez une autre question du même thème." className="max-w-2xl">
      {!items ? <div className="py-10 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin" /></div> :
        items.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">Aucune autre question disponible pour ce thème.</p> :
          <div className="max-h-[60vh] divide-y overflow-auto rounded-xl border">
            {items.map((q) => (
              <button key={q.id} onClick={() => onPick(q.id)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-muted cursor-pointer">
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{q.title}{q.shared_by && <span className="ml-2 text-xs font-normal text-primary">· {q.shared_by}</span>}</div>
                  <div className="text-xs text-muted-foreground">{q.topic.replace(/_/g, ' ')}{q.subtopic ? ` › ${q.subtopic}` : ''} · {q.time_min} min · utilisée {q.times_used}×</div>
                </div>
                <Difficulty value={q.difficulty} />
              </button>
            ))}
          </div>}
    </Dialog>
  )
}

function AddProfessorDialog({ open, onClose, onAdd }: { open: boolean; onClose: () => void; onAdd: (n: string) => void }) {
  const [name, setName] = useState('')
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()} title="Ajouter un professeur">
      <form onSubmit={(e) => { e.preventDefault(); onAdd(name); setName('') }} className="space-y-4">
        <Input autoFocus placeholder="Prénom Nom" value={name} onChange={(e) => setName(e.target.value)} />
        <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={onClose}>Annuler</Button><Button type="submit">Ajouter</Button></div>
      </form>
    </Dialog>
  )
}

/** The entries of a slot as written in the exam file: « Topic » or « Topic/Subtopic ». */
function slotEntries(sl: ExamSlot): string[] { return sl.topics ?? (sl.topic ? [sl.topic] : []) }
const baseTopic = (entry: string) => entry.split('/')[0]
const subOf = (entry: string) => entry.includes('/') ? entry.slice(entry.indexOf('/') + 1) : ''

/** A slot drawing from one topic, or only from some of its subtopics (none chosen = the whole topic). */
function withSubtopics(sl: ExamSlot, topic: string, subs: string[]): ExamSlot {
  return subs.length ? { ...sl, topic: undefined, topics: subs.map((s) => `${topic}/${s}`) } : { ...sl, topic, topics: undefined }
}

function SubtopicChips({ topic, type, selected, count: wanted, onChange }: { topic: Topic; type: QType; selected: string[]; count: number; onChange: (subs: string[]) => void }) {
  const subs = topic.subtopics ?? []
  const n = (s: { n_dev: number; n_concept: number }) => (type === 'conceptuel' ? s.n_concept : s.n_dev)
  const available = selected.length ? subs.filter((s) => selected.includes(s.name)).reduce((a, s) => a + n(s), 0) : n(topic)
  const chip = 'rounded-full border px-2.5 py-0.5 text-[11px] transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-ring'
  return (
    <div className="flex flex-wrap items-center gap-1.5 pl-1" role="group" aria-label={`Sous-thèmes de ${topic.label}`}>
      <button type="button" aria-pressed={!selected.length} onClick={() => onChange([])}
        className={cn(chip, !selected.length ? 'border-primary bg-primary/10 font-medium text-primary' : 'text-muted-foreground hover:bg-muted')}>
        Tout le thème
      </button>
      {subs.map((s) => {
        const on = selected.includes(s.name)
        const count = n(s)
        return (
          <button key={s.name} type="button" aria-pressed={on} disabled={!count && !on}
            title={count ? `${count} question${count > 1 ? 's' : ''} ${type === 'conceptuel' ? 'conceptuelle' : 'à développement'}${count > 1 ? 's' : ''}` : 'Aucune question de ce type'}
            onClick={() => onChange(on ? selected.filter((x) => x !== s.name) : [...selected, s.name])}
            className={cn(chip, on ? 'border-primary bg-primary text-primary-foreground' : 'hover:bg-muted', !count && !on && 'cursor-not-allowed opacity-40')}>
            {s.name} <span className={cn('tabular-nums', on ? 'opacity-80' : 'text-muted-foreground')}>{count}</span>
          </button>
        )
      })}
      {selected.length > 0 && available < wanted && (
        <span className="text-[11px] text-warning">Seulement {available} question{available > 1 ? 's' : ''} dans ce choix pour {wanted} demandée{wanted > 1 ? 's' : ''} : il en manquera {wanted - available}.</span>
      )}
    </div>
  )
}

function StructureEditor({ def, onChange, topics, courseTopics, onSave, canDelete, deleteLabel, onDelete }: { def: ExamDef; onChange: (d: ExamDef) => void; topics: { value: string; label: string }[]; courseTopics: Topic[]; onSave: () => void; canDelete: boolean; deleteLabel: string; onDelete: () => void }) {
  const update = (fn: (d: ExamDef) => void) => { const d = structuredClone(def); fn(d); onChange(d) }
  const total = def.sections.reduce((a, s) => a + (s.type === 'conceptuel' && s.points ? s.points : s.slots.reduce((b, sl) => b + (sl.points ?? 0) * sl.count, 0)), 0)
  return (
    <Card>
      <CardHeader title="Structure" description={<>Thèmes et nombre de questions · <b>{total} points</b></>}
        action={<div className="flex items-center gap-1">
          {canDelete && <Button size="icon" variant="ghost" className="h-8 w-8" aria-label={deleteLabel} title={deleteLabel} onClick={onDelete}><Trash2 className="h-3.5 w-3.5" /></Button>}
          <Button variant="ghost" size="sm" onClick={onSave}>Enregistrer</Button>
        </div>} />
      <CardBody className="space-y-5">
        <Field label="Titre sur la copie" hint={def.number === 'final' ? 'Laissez vide pour « Examen final ».' : `Laissez vide pour « Examen #${def.number} ». Ex. : Examen de mi-session.`}>
          <Input value={def.title ?? ''} placeholder={def.number === 'final' ? 'Examen final' : `Examen #${def.number}`} aria-label="Titre de l'examen sur la copie"
            onChange={(e) => update((d) => { d.title = e.target.value })} />
        </Field>
        {def.sections.map((sec, si) => (
          <div key={si} className="space-y-2" role="group" aria-label={sec.title}>
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium">{sec.title}</span>
              {sec.type === 'conceptuel' && (
                <span className="flex items-center gap-1 text-xs text-muted-foreground">total
                  <Input className="h-7 w-14 px-2 text-xs" type="number" min={0} aria-label={`Points totaux, ${sec.title}`} value={sec.points ?? ''} onChange={(e) => update((d) => { d.sections[si].points = Number(e.target.value) })} /> pts
                </span>
              )}
            </div>
            {sec.slots.length > 0 && (
              <div className="flex items-center gap-2 text-[10px] font-medium uppercase tracking-wide text-muted-foreground" aria-hidden>
                <span className="flex-1">Thème</span><span className="w-12 text-center">Nb</span>
                {sec.type !== 'conceptuel' && <span className="w-14 text-center">Points</span>}<span className="w-8" />
              </div>
            )}
            {sec.slots.map((sl, li) => {
              const entries = slotEntries(sl)
              const t = [...new Set(entries.map(baseTopic))]
              const topicObj = t.length === 1 ? courseTopics.find((x) => x.name === t[0]) : undefined
              const chosen = entries.map(subOf).filter(Boolean)
              return (
                <div key={li} className="space-y-1.5">
                <div className="flex items-center gap-2">
                  <Select className="h-8 flex-1 text-xs" value={t[0]} onChange={(v) => update((d) => { d.sections[si].slots[li] = withSubtopics(sl, v, []) })}
                    options={topics} placeholder="Thème" aria-label={`Thème ${li + 1}`} />
                  {t.length > 1 && <Badge title={t.join(', ')}>+{t.length - 1}</Badge>}
                  <Input className="h-8 w-12 px-2 text-center text-xs" type="number" min={1} value={sl.count} title="Nombre de questions" aria-label={`Nombre de questions, thème ${li + 1}`}
                    onChange={(e) => update((d) => { d.sections[si].slots[li].count = Math.max(1, Number(e.target.value)) })} />
                  {sec.type !== 'conceptuel' && (
                    <Input className="h-8 w-14 px-2 text-center text-xs" type="number" min={0} value={sl.points ?? ''} title="Points par question" aria-label={`Points par question, thème ${li + 1}`}
                      onChange={(e) => update((d) => { d.sections[si].slots[li].points = Number(e.target.value) })} />
                  )}
                  <Button size="icon" variant="ghost" className="h-8 w-8" aria-label={`Retirer le thème ${li + 1}`} title="Retirer" onClick={() => update((d) => { d.sections[si].slots.splice(li, 1) })}><Trash2 className="h-3.5 w-3.5" /></Button>
                </div>
                {!!topicObj?.subtopics?.length && (
                  <SubtopicChips topic={topicObj} type={sec.type} selected={chosen} count={sl.count}
                    onChange={(subs) => update((d) => { d.sections[si].slots[li] = withSubtopics(sl, topicObj.name, subs) })} />
                )}
                </div>
              )
            })}
            <Button variant="ghost" size="sm" className="text-primary" onClick={() => update((d) => { d.sections[si].slots.push({ topic: topics[0]?.value, count: 1, points: sec.type === 'conceptuel' ? undefined : 20 }) })}>
              <Plus className="h-3.5 w-3.5" />Ajouter un thème
            </Button>
          </div>
        ))}
      </CardBody>
    </Card>
  )
}
