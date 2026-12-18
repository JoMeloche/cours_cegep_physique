import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { AlertTriangle, CheckCircle2, FlaskConical, History, ImagePlus, ListOrdered, Loader2, Plus, Save, Trash2, Wand2, X } from 'lucide-react'
import { PageHeader } from '@/App'
import { useConfirm } from '@/components/ui/confirm'
import { LatexEditor } from '@/components/LatexEditor'
import { PdfView } from '@/components/PdfView'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented } from '@/components/ui/switch'
import { api, type Course, type GradeItem, type PartSpec, type QType, type QuestionFull, type QuestionMeta, type TestResult, type VariableSpec } from '@/lib/api'
import { QuestionHistoryDialog } from '@/components/HistoryDialog'
import { cleanSteps, StepsEditor } from '@/components/StepsEditor'
import { cn } from '@/lib/utils'
import { pickCourse, useRememberCourse } from '@/lib/nav'

type Mode = QuestionMeta['solution']['mode']
interface VarRow extends VariableSpec { name: string; valuesText?: string }
interface PartRow extends PartSpec { key: string; kind: 'equation' | 'expr' }

const VAR_TYPES = [
  { value: 'integer', label: 'Entier' }, { value: 'decimal', label: 'Décimal' }, { value: 'sigfig', label: 'Chiffres sig.' },
  { value: 'choice', label: 'Liste de nombres' }, { value: 'text', label: 'Liste LaTeX' },
]
const VREF = /\\(?:v|vsi)\{([^{}]+)\}/g

function detect(...texts: string[]) {
  const out: string[] = []
  for (const t of texts) for (const m of t.matchAll(VREF)) if (!out.includes(m[1])) out.push(m[1])
  return out
}

const SI: Record<string, [number, string]> = { g: [0.001, 'kg'], cm: [0.01, 'm'], mm: [0.001, 'm'], km: [1000, 'm'], ms: [0.001, 's'], 'km/h': [1 / 3.6, 'm/s'], kHz: [1000, 'Hz'], 'g/m': [0.001, 'kg/m'], nm: [1e-9, 'm'] }

function guessUnit(text: string, name: string) {
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const m = text.match(new RegExp(`\\\\qty\\{\\\\v\\{${esc}\\}\\}\\{([^}]*)\\}`)) ?? text.match(new RegExp(`\\\\v\\{${esc}\\}\\s*\\\\text\\{\\s*([^}]*)\\}`))
  return m ? m[1].trim() : ''
}

/** Sub-questions of the statement: the \item of its first enumerate (a, b, c…). */
function countItems(body: string) {
  const m = body.match(/\\begin\{enumerate\}([\s\S]*?)\\end\{enumerate\}/)
  return m ? (m[1].match(/\\item\b/g) ?? []).length : 0
}

/** Points split evenly between the parts, in half points, the remainder on the last part. */
function evenScale(n: number, total: number): GradeItem[] {
  if (n <= 0) return []
  const each = Math.floor((total / n) * 2) / 2
  return Array.from({ length: n }, (_, i) => ({ part: String.fromCharCode(97 + i), points: i === n - 1 ? Math.round((total - each * (n - 1)) * 100) / 100 : each }))
}

function emptyVar(name: string, text = ''): VarRow {
  const unit = guessUnit(text, name)
  const si = SI[unit]
  return { name, type: 'decimal', min: 1, max: 10, step: 0.1, unit, label: '', ...(si ? { si: si[0], si_unit: si[1] } : {}) }
}

/** The question page, or (with `id`) the same editor opened over another page, such as an exam being made:
 *  saving then hands the saved id to `onSaved` instead of leaving the page. */
export default function QuestionEditor({ id, onSaved, onClose }: { id?: string; onSaved?: (id: string) => void; onClose?: () => void } = {}) {
  const nav = useNavigate()
  const loc = useLocation()
  const embedded = id !== undefined
  const editId = embedded ? id : loc.pathname.startsWith('/question/edit/') ? decodeURIComponent(loc.pathname.slice('/question/edit/'.length)) : null

  const [courses, setCourses] = useState<Course[]>([])
  const [course, setCourse] = useState('')
  useRememberCourse(course)
  const [topic, setTopic] = useState('')
  const [newTopic, setNewTopic] = useState('')
  const [name, setName] = useState('')
  const [confirmDialog, ask] = useConfirm()
  const [title, setTitle] = useState('')
  const [qtype, setQtype] = useState<QType>('developpement')
  const [points, setPoints] = useState(20)
  const [time, setTime] = useState(15)
  const [difficulty, setDifficulty] = useState(3)
  const [body, setBody] = useState('')
  const [vars, setVars] = useState<VarRow[]>([])
  const [constraints, setConstraints] = useState<string[]>([])
  const [mode, setMode] = useState<Mode>('auto')
  const [parts, setParts] = useState<PartRow[]>([{ key: 'a', kind: 'equation', find: '', equation: '', unit: '', label: '' }])
  const [solution, setSolution] = useState('')
  const [choices, setChoices] = useState<string[]>([])
  const [answer, setAnswer] = useState('')
  const [pinLast, setPinLast] = useState(0)
  const [explanation, setExplanation] = useState('')
  const [subtopic, setSubtopic] = useState('')
  const [figures, setFigures] = useState<string[]>([])
  const [extra, setExtra] = useState<Record<string, unknown>>({})
  const [bareme, setBareme] = useState<GradeItem[]>([])
  const [historyOpen, setHistoryOpen] = useState(false)
  const [test, setTest] = useState<TestResult | null>(null)
  const [busy, setBusy] = useState<'test' | 'save' | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  // Offered by the LaTeX editors' autocompletion after \v{ : the declared variables, then those already used in the text.
  const varNames = useMemo(() => [...new Set([...vars.map((v) => v.name).filter(Boolean), ...detect(body, solution)])], [vars, body, solution])

  useEffect(() => {
    api.courses().then(async (cs) => {
      setCourses(cs)
      if (!editId) { const code = await pickCourse(cs); const c = cs.find((x) => x.code === code); if (c) { setCourse(c.code); setTopic(c.topics[0]?.name ?? '') } }
    })
  }, [editId])

  useEffect(() => {
    if (!editId) return
    api.question(editId).then(loadQuestion).catch((e) => toast.error(e.message))
  }, [editId])

  function loadQuestion(q: QuestionFull) {
    {
      const m = q.meta
      setCourse(q.course); setTopic(q.topic); setName(q.name); setTitle(m.title); setSubtopic(m.subtopic ?? ''); setQtype(m.type)
      setPoints(m.points); setTime(m.time_min); setDifficulty(m.difficulty); setBody(q.body); setSolution(q.solution_tex)
      setVars(Object.entries(m.variables ?? {}).map(([n, v]) => ({ name: n, ...v, valuesText: (v.values ?? []).join(v.type === 'text' ? ' ;; ' : ', ') })))
      setConstraints(m.constraints ?? []); setMode(m.solution.mode)
      const ps = Object.entries(m.solution.parts ?? {}).map(([k, p]) => ({ key: k, kind: (p.expr ? 'expr' : 'equation') as PartRow['kind'], ...p }))
      setParts(ps.length ? ps : [{ key: 'a', kind: 'equation' }])
      setChoices(m.choices ?? []); setAnswer(m.answer ?? ''); setPinLast(Number(m.pin_last ?? 0)); setExplanation(m.explanation ?? '')
      setFigures(m.figures ?? [])
      setBareme(m.bareme ?? [])
      const known = new Set(['title', 'subtopic', 'type', 'points', 'time_min', 'difficulty', 'figures', 'tags', 'variables', 'constraints', 'solution', 'answer', 'explanation', 'choices', 'pin_last', 'history', 'bareme'])
      setExtra(Object.fromEntries(Object.entries(m).filter(([k]) => !known.has(k))))
    }
  }

  // keep one row per \v{...} found in the LaTeX
  const detected = useMemo(() => detect(body, solution, explanation), [body, solution, explanation])
  useEffect(() => {
    setVars((cur) => {
      const have = new Set(cur.map((v) => v.name))
      const add = detected.filter((n) => !have.has(n)).map((n) => emptyVar(n, body + '\n' + solution))
      return add.length ? [...cur, ...add] : cur
    })
  }, [detected])

  const courseObj = courses.find((c) => c.code === course)
  const isConcept = qtype === 'conceptuel'
  // The file name defaults to the title, simplified (accents and spaces removed).
  const autoName = title.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 60)
  const fileName = name || autoName

  function setVar(i: number, patch: Partial<VarRow>) { setVars((vs) => vs.map((v, j) => (j === i ? { ...v, ...patch } : v))) }
  function setPart(i: number, patch: Partial<PartRow>) { setParts((ps) => ps.map((p, j) => (j === i ? { ...p, ...patch } : p))) }

  function payload() {
    const variables: Record<string, VariableSpec> = {}
    for (const v of vars) {
      const { name: n, valuesText, ...spec } = v
      const s: VariableSpec = { type: spec.type, unit: spec.unit || undefined, label: spec.label || undefined, symbol: spec.symbol || undefined }
      if (spec.type === 'choice' || spec.type === 'text') {
        const raw = (valuesText ?? '').split(spec.type === 'text' ? ';;' : /[,;]/).map((x) => x.trim()).filter(Boolean)
        s.values = spec.type === 'choice' ? raw.map((x) => Number(x.replace(',', '.'))) : raw
      } else {
        s.min = Number(spec.min); s.max = Number(spec.max)
        if (spec.type === 'sigfig') s.sigfigs = Number(spec.sigfigs ?? 3)
        else if (spec.step) s.step = Number(spec.step)
      }
      if (spec.si && Number(spec.si) !== 1) { s.si = Number(spec.si); s.si_unit = spec.si_unit || undefined }
      variables[n] = JSON.parse(JSON.stringify(s))
    }
    const partsOut: Record<string, PartSpec> = {}
    for (const p of parts) {
      if (p.kind === 'expr' ? !p.expr : !(p.find && p.equation)) continue
      const o: PartSpec = p.kind === 'expr' ? { expr: p.expr } : { find: p.find, equation: p.equation }
      if (p.unit) o.unit = p.unit
      if (p.label) o.label = p.label
      if (p.symbol) o.symbol = p.symbol
      partsOut[p.key] = o
    }
    const meta: QuestionMeta = {
      ...extra, title: title || name, ...(subtopic.trim() ? { subtopic: subtopic.trim() } : {}), type: qtype, points, time_min: time, difficulty, figures,
      variables, constraints: constraints.filter((c) => c.trim()),
      solution: { mode, ...(Object.keys(partsOut).length ? { parts: partsOut } : {}) },
    }
    const scale = bareme.filter((b) => b.part.trim())
    if (!isConcept && scale.length) meta.bareme = scale.map((b) => {
      const item: GradeItem = { part: b.part.trim(), points: Number(b.points) || 0 }
      if (b.note?.trim()) item.note = b.note.trim()
      const steps = cleanSteps(b.steps)
      if (steps.length) item.steps = steps
      return item
    })
    if (isConcept) {
      if (answer) meta.answer = answer
      if (explanation) meta.explanation = explanation
      if (choices.length) { meta.choices = choices; if (pinLast) meta.pin_last = pinLast }
    }
    return { course, topic: topic === '__new' ? newTopic : topic, name: fileName, meta, body, solution_tex: mode === 'manual' ? solution : '', original_id: editId }
  }

  async function runTest() {
    setBusy('test'); setTest(null)
    try { setTest(await api.testQuestion({ ...payload(), draws: 5 })) } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function save() {
    setBusy('save')
    try {
      const q = await api.saveQuestion({ ...payload(), reviewed: true })
      toast.success('Question enregistrée')
      if (embedded) { onSaved?.(q.id); return }
      if (q.id !== editId) nav(`/question/edit/${q.id}`, { replace: true })
    } catch (e) { toast.error((e as Error).message, { duration: 10000 }) } finally { setBusy(null) }
  }

  async function remove() {
    if (!editId || !(await ask({ title: 'Supprimer cette question ?', description: `« ${title || name} » sera retirée de votre banque et placée dans la corbeille (Bibliothèque › Corbeille). Les examens déjà produits ne changent pas.` }))) return
    try {
      const r = await api.deleteQuestion(editId); nav('/library')
      const qid = editId
      toast.success('Question placée dans la corbeille', { duration: 10000, action: { label: 'Annuler', onClick: async () => {
        try { await api.restoreQuestion(qid, r.version, true); toast.success('Suppression annulée'); nav(`/question/edit/${qid}`) } catch (e) { toast.error((e as Error).message) }
      } } })
    } catch (e) { toast.error((e as Error).message) }
  }

  async function uploadFigure(f: File) {
    try {
      const { name: fn } = await api.uploadFigure(f)
      setFigures((fs) => Array.from(new Set([...fs, fn])))
      setBody((b) => b + `\n\\begin{center}\n    \\includegraphics[width=0.45\\linewidth]{Figures/${fn}}\n\\end{center}\n`)
    } catch (e) { toast.error((e as Error).message) }
  }

  const unused = vars.filter((v) => !detected.includes(v.name)).map((v) => v.name)

  return (
    <div>
      <PageHeader title={editId ? 'Modifier la question' : 'Importer une question'}
        subtitle={embedded ? <>La question est modifiée dans votre banque, puis l'aperçu est refait. <span className="font-mono text-xs">{editId}</span></> : editId ? <span className="font-mono text-xs">{editId}</span> : 'Écrivez la question en LaTeX ; chaque \\v{nom} devient une variable.'}
        actions={<>
          {editId && <Button variant="ghost" onClick={() => setHistoryOpen(true)}><History className="h-4 w-4" />Historique</Button>}
          {editId && !embedded && <Button variant="ghost" onClick={remove}><Trash2 className="h-4 w-4" />Supprimer</Button>}
          <Button variant="outline" onClick={runTest} disabled={!!busy}>{busy === 'test' ? <Loader2 className="h-4 w-4 animate-spin" /> : <FlaskConical className="h-4 w-4" />}Tester (5 tirages)</Button>
          <Button onClick={save} disabled={!!busy || !fileName} title={fileName ? undefined : 'Donnez un titre ou un nom de fichier'}>{busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{embedded ? 'Enregistrer et mettre à jour' : 'Enregistrer'}</Button>
          {onClose && <Button size="icon" variant="ghost" aria-label="Fermer sans enregistrer" title="Fermer sans enregistrer" onClick={onClose}><X className="h-4 w-4" /></Button>}
        </>} />

      <div className="grid grid-cols-1 gap-6 p-4 sm:p-6 lg:p-8 2xl:grid-cols-[minmax(0,1fr)_520px]">
        <div className="space-y-6">
          {Array.isArray(extra.invented) && extra.invented.length > 0 && (
            <div className="rounded-lg border border-warning/40 bg-warning/10 p-4 text-sm">
              <p className="flex items-center gap-2 font-medium"><AlertTriangle className="h-4 w-4 text-warning" />Inventé par l'IA : à vérifier</p>
              <ul className="mt-2 list-disc space-y-0.5 pl-6">{(extra.invented as unknown[]).map((x, i) => <li key={i}>{String(x)}</li>)}</ul>
              <p className="mt-2 text-xs text-muted-foreground">Ces éléments ne venaient pas du document importé. La liste disparaît quand vous enregistrez la question.</p>
            </div>
          )}
          <Card>
            <CardHeader title="Identification" />
            <CardBody className="grid gap-4 md:grid-cols-3">
              <Field label="Cours">
                <Select value={course} onChange={(v) => { setCourse(v); setTopic(courses.find((c) => c.code === v)?.topics[0]?.name ?? '__new') }} options={courses.map((c) => ({ value: c.code, label: c.code }))} />
              </Field>
              <Field label="Section (thème)">
                <Select value={topic} onChange={setTopic} options={[...(courseObj?.topics ?? []).map((t) => ({ value: t.name, label: t.label })), { value: '__new', label: '+ Nouveau thème…' }]} />
              </Field>
              {topic === '__new' && (
                <Field label="Nouveau thème" hint="Sans accents ni espaces, ex. Effet_Compton"><Input value={newTopic} onChange={(e) => setNewTopic(e.target.value)} /></Field>
              )}
              <Field label="Sous-thème (facultatif)" hint="Pour choisir seulement ce sous-thème dans un examen ou un quiz.">
                <Input value={subtopic} list="subtopic-options" placeholder="ex. Miroirs courbes" onChange={(e) => setSubtopic(e.target.value.replace(/\//g, '-'))} />
                <datalist id="subtopic-options">
                  {(courseObj?.topics.find((t) => t.name === topic)?.subtopics ?? []).map((s) => <option key={s.name} value={s.name} />)}
                </datalist>
              </Field>
              <Field label="Nom du fichier" hint={name ? 'Lettres, chiffres, _ et -.' : 'Laissez vide pour le déduire du titre.'}><Input value={name} placeholder={autoName || 'masse_ressort_energie'} onChange={(e) => setName(e.target.value.replace(/[^A-Za-z0-9_-]/g, '_'))} /></Field>
              <Field label="Titre" className="md:col-span-2"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Masse-ressort sachant E, m, k" /></Field>
              <Field label="Type">
                <Segmented value={qtype} onChange={(v) => { setQtype(v); if (v === 'conceptuel') { setPoints(4); setTime(4); setMode('none') } }}
                  options={[{ value: 'developpement', label: 'Développement' }, { value: 'conceptuel', label: 'Conceptuelle' }]} />
              </Field>
              <div className="grid grid-cols-3 gap-3 md:col-span-2">
                <Field label="Points"><Input type="number" value={points} onChange={(e) => setPoints(Number(e.target.value))} /></Field>
                <Field label="Temps estimé (min)"><Input type="number" value={time} onChange={(e) => setTime(Number(e.target.value))} /></Field>
                <Field label="Difficulté">
                  <div className="flex h-9 items-center gap-1">
                    {[1, 2, 3, 4, 5].map((d) => (
                      <button key={d} type="button" onClick={() => setDifficulty(d)}
                        className={cn('h-8 w-8 rounded-md text-sm font-semibold cursor-pointer', d <= difficulty ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground')}>{d}</button>
                    ))}
                  </div>
                </Field>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Énoncé (LaTeX)" description={<>Insérez une valeur avec <code className="rounded bg-muted px-1">{'\\v{m}'}</code>, ex. <code className="rounded bg-muted px-1">{'\\qty{\\v{m}}{g}'}</code></>}
              action={<>
                <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,.pdf" className="hidden" onChange={(e) => e.target.files?.[0] && uploadFigure(e.target.files[0])} />
                <Button size="sm" variant="outline" onClick={() => fileRef.current?.click()}><ImagePlus className="h-3.5 w-3.5" />Figure</Button>
              </>} />
            <CardBody className="space-y-3">
              <LatexEditor value={body} onChange={setBody} variables={varNames} minHeight="200px" placeholder={'L\'énergie mécanique d\'un système bloc-ressort est de \\qty{\\v{Em}}{J}...'} />
              {isConcept && <p className="text-xs text-muted-foreground">Pour des choix mélangés à chaque version, placez <code className="rounded bg-muted px-1">\choices</code> dans l'énoncé et listez les choix plus bas.</p>}
              {figures.length > 0 && <div className="flex flex-wrap gap-2">{figures.map((f) => <Badge key={f}>{f}<button onClick={() => setFigures(figures.filter((x) => x !== f))} className="cursor-pointer"><X className="h-3 w-3" /></button></Badge>)}</div>}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Variables" description="Une ligne par variable détectée : intervalle et type de nombre. Les calculs utilisent les unités SI." />
            <CardBody className="space-y-3">
              {vars.length === 0 && <p className="text-sm text-muted-foreground">Aucune variable : écrivez <code>{'\\v{nom}'}</code> dans l'énoncé.</p>}
              {vars.map((v, i) => (
                <div key={v.name} className={cn('grid grid-cols-12 items-end gap-2 rounded-lg border p-3', unused.includes(v.name) && 'border-dashed opacity-70')}>
                  <div className="col-span-12 flex items-center justify-between md:col-span-2 md:block">
                    <div className="font-mono text-sm font-semibold">{v.name}</div>
                    {unused.includes(v.name) && <button className="text-xs text-danger cursor-pointer" onClick={() => setVars(vars.filter((_, j) => j !== i))}>retirer (inutilisée)</button>}
                  </div>
                  <Field label="Type" className="col-span-6 md:col-span-2"><Select className="h-8 text-xs" value={v.type} onChange={(t) => setVar(i, { type: t as VarRow['type'] })} options={VAR_TYPES} /></Field>
                  {v.type === 'choice' || v.type === 'text' ? (
                    <Field label={v.type === 'text' ? 'Valeurs (séparées par ;;)' : 'Valeurs (séparées par ,)'} className="col-span-6 md:col-span-4">
                      <Input className="h-8 text-xs" value={v.valuesText ?? ''} onChange={(e) => setVar(i, { valuesText: e.target.value })} />
                    </Field>
                  ) : (<>
                    <Field label="Min" className="col-span-3 md:col-span-1"><Input className="h-8 px-2 text-xs" type="number" value={v.min ?? ''} onChange={(e) => setVar(i, { min: e.target.value as unknown as number })} /></Field>
                    <Field label="Max" className="col-span-3 md:col-span-1"><Input className="h-8 px-2 text-xs" type="number" value={v.max ?? ''} onChange={(e) => setVar(i, { max: e.target.value as unknown as number })} /></Field>
                    {v.type === 'sigfig'
                      ? <Field label="C.S." className="col-span-3 md:col-span-2"><Input className="h-8 px-2 text-xs" type="number" value={v.sigfigs ?? 3} onChange={(e) => setVar(i, { sigfigs: Number(e.target.value) })} /></Field>
                      : <Field label="Pas" className="col-span-3 md:col-span-2"><Input className="h-8 px-2 text-xs" type="number" value={v.step ?? ''} onChange={(e) => setVar(i, { step: e.target.value as unknown as number })} /></Field>}
                  </>)}
                  <Field label="Unité" className="col-span-3 md:col-span-1"><Input className="h-8 px-2 text-xs" value={v.unit ?? ''} onChange={(e) => setVar(i, { unit: e.target.value })} /></Field>
                  <Field label="Facteur SI" className="col-span-3 md:col-span-1"><Input className="h-8 px-2 text-xs" type="number" placeholder="1" value={v.si ?? ''} onChange={(e) => setVar(i, { si: e.target.value as unknown as number })} /></Field>
                  <Field label="Description" className="col-span-12 md:col-span-2"><Input className="h-8 text-xs" value={v.label ?? ''} onChange={(e) => setVar(i, { label: e.target.value })} placeholder="Masse du bloc" /></Field>
                </div>
              ))}
              <div className="space-y-2 pt-2">
                <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Contraintes (optionnel)</div>
                {constraints.map((c, i) => (
                  <div key={i} className="flex gap-2">
                    <Input className="font-mono text-xs" value={c} onChange={(e) => setConstraints(constraints.map((x, j) => (j === i ? e.target.value : x)))} placeholder="v < 0.9*sqrt(2*Em/m)" />
                    <Button size="icon" variant="ghost" aria-label={`Retirer la contrainte ${i + 1}`} title="Retirer" onClick={() => setConstraints(constraints.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
                  </div>
                ))}
                <Button size="sm" variant="ghost" className="text-primary" onClick={() => setConstraints([...constraints, ''])}><Plus className="h-3.5 w-3.5" />Ajouter une contrainte</Button>
              </div>
            </CardBody>
          </Card>

          {isConcept && (
            <Card>
              <CardHeader title="Choix de réponse" description="Mélangés à chaque version ; le corrigé suit le mélange." />
              <CardBody className="space-y-2">
                {choices.map((c, i) => (
                  <div key={i} className="flex items-center gap-2">
                    <button onClick={() => setAnswer(String.fromCharCode(65 + i))} title="Bonne réponse"
                      className={cn('grid h-8 w-8 shrink-0 place-items-center rounded-md text-sm font-semibold cursor-pointer', answer === String.fromCharCode(65 + i) ? 'bg-success text-white' : 'bg-muted')}>{String.fromCharCode(65 + i)}</button>
                    <Input value={c} onChange={(e) => setChoices(choices.map((x, j) => (j === i ? e.target.value : x)))} />
                    <Button size="icon" variant="ghost" aria-label={`Retirer le choix ${String.fromCharCode(65 + i)}`} title="Retirer" onClick={() => setChoices(choices.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
                  </div>
                ))}
                <div className="flex flex-wrap items-center gap-4 pt-1">
                  <Button size="sm" variant="ghost" className="text-primary" onClick={() => setChoices([...choices, ''])}><Plus className="h-3.5 w-3.5" />Ajouter un choix</Button>
                  <label className="flex items-center gap-2 text-sm text-muted-foreground">
                    <input type="checkbox" checked={pinLast > 0} onChange={(e) => setPinLast(e.target.checked ? 1 : 0)} />Garder le dernier choix à la fin
                  </label>
                  {!choices.length && <Field label="Bonne réponse"><Input className="w-20" value={answer} onChange={(e) => setAnswer(e.target.value.toUpperCase().slice(0, 1))} /></Field>}
                </div>
                <Field label="Explication (corrigé)"><Textarea value={explanation} onChange={(e) => setExplanation(e.target.value)} /></Field>
              </CardBody>
            </Card>
          )}

          {!isConcept && <BaremeCard value={bareme} onChange={setBareme} points={points} items={countItems(body)} />}

          <Card>
            <CardHeader title="Solution" description="Automatique quand c'est possible, sinon en LaTeX." />
            <CardBody className="space-y-4">
              <Segmented value={mode} onChange={setMode} options={[
                { value: 'auto', label: 'Automatique (étapes)' }, { value: 'answers_only', label: 'Réponses seulement' },
                { value: 'manual', label: 'LaTeX' }, { value: 'none', label: 'Aucune' },
              ]} />
              {(mode === 'auto' || mode === 'answers_only' || mode === 'manual') && (
                <div className="space-y-2">
                  <p className="text-xs text-muted-foreground">
                    {mode === 'auto' ? 'Pour chaque sous-question : l\'équation de départ et l\'inconnue. L\'application isole l\'inconnue et rédige les 5 étapes.'
                      : mode === 'answers_only' ? 'Pour chaque sous-question : la formule de la réponse finale.'
                        : 'Optionnel : formules des réponses pour le corrigé rapide.'}
                  </p>
                  {parts.map((p, i) => (
                    <div key={i} className="grid grid-cols-12 items-end gap-2 rounded-lg border p-3">
                      <Field label="Partie" className="col-span-2 md:col-span-1"><Input className="h-8 px-2 text-xs" value={p.key} onChange={(e) => setPart(i, { key: e.target.value })} /></Field>
                      {mode === 'auto' || p.kind === 'equation' ? (<>
                        <Field label="Inconnue" className="col-span-4 md:col-span-2"><Input className="h-8 font-mono text-xs" value={p.find ?? ''} onChange={(e) => setPart(i, { find: e.target.value, kind: 'equation' })} placeholder="A" /></Field>
                        <Field label="Équation" className="col-span-6 md:col-span-4"><Input className="h-8 font-mono text-xs" value={p.equation ?? ''} onChange={(e) => setPart(i, { equation: e.target.value, kind: 'equation' })} placeholder="Em = k*A**2/2" /></Field>
                      </>) : (
                        <Field label="Formule" className="col-span-10 md:col-span-6"><Input className="h-8 font-mono text-xs" value={p.expr ?? ''} onChange={(e) => setPart(i, { expr: e.target.value })} placeholder="sqrt(2*Em/k)" /></Field>
                      )}
                      <Field label="Unité" className="col-span-4 md:col-span-1"><Input className="h-8 px-2 text-xs" value={p.unit ?? ''} onChange={(e) => setPart(i, { unit: e.target.value })} /></Field>
                      <Field label="Description" className="col-span-6 md:col-span-3"><Input className="h-8 text-xs" value={p.label ?? ''} onChange={(e) => setPart(i, { label: e.target.value })} placeholder="Amplitude" /></Field>
                      <div className="col-span-2 flex justify-end md:col-span-1">
                        <Button size="icon" variant="ghost" aria-label={`Retirer la partie ${i + 1}`} title="Retirer" onClick={() => setParts(parts.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
                      </div>
                    </div>
                  ))}
                  <div className="flex gap-2">
                    <Button size="sm" variant="ghost" className="text-primary" onClick={() => setParts([...parts, { key: String.fromCharCode(97 + parts.length), kind: 'equation' }])}><Plus className="h-3.5 w-3.5" />Équation</Button>
                    {mode !== 'auto' && <Button size="sm" variant="ghost" className="text-primary" onClick={() => setParts([...parts, { key: String.fromCharCode(97 + parts.length), kind: 'expr' }])}><Plus className="h-3.5 w-3.5" />Formule directe</Button>}
                  </div>
                </div>
              )}
              {mode === 'manual' && <LatexEditor value={solution} onChange={setSolution} variables={varNames} minHeight="240px" placeholder={'\\subsubsection*{Question a)}\n... \\fpeval{round(sqrt(2*\\v{Em}/\\v{k}), 3)} ...'} />}
            </CardBody>
          </Card>
        </div>

        <div className="2xl:sticky 2xl:top-24 2xl:self-start">
          <TestPanel test={test} busy={busy === 'test'} onTest={runTest} />
        </div>
      </div>
      {confirmDialog}
      {editId && <QuestionHistoryDialog id={editId} open={historyOpen} onClose={() => setHistoryOpen(false)} onRestored={loadQuestion} />}
    </div>
  )
}

/** Points per part of the question, for consistent marking; printed under the question and in the solutionnaire. */
function BaremeCard({ value, onChange, points, items }: { value: GradeItem[]; onChange: (v: GradeItem[]) => void; points: number; items: number }) {
  const total = value.reduce((a, b) => a + (Number(b.points) || 0), 0)
  const off = value.length > 0 && Math.abs(total - points) > 1e-6
  const set = (i: number, p: Partial<GradeItem>) => onChange(value.map((b, j) => (j === i ? { ...b, ...p } : b)))
  return (
    <Card>
      <CardHeader title="Barème" description="Points par sous-question : imprimés sous la question et, avec les critères, dans le solutionnaire et la clé de correction."
        action={value.length > 0 && <Badge tone={off ? 'warning' : 'success'}>{String(total).replace('.', ',')} / {points} pts</Badge>} />
      <CardBody className="space-y-2">
        {value.map((b, i) => (
          <div key={i} className="grid grid-cols-12 items-end gap-2">
            <Field label={i === 0 ? 'Partie' : ''} className="col-span-2"><Input className="h-8 px-2 text-xs" value={b.part} aria-label={`Partie ${i + 1}`} onChange={(e) => set(i, { part: e.target.value })} /></Field>
            <Field label={i === 0 ? 'Points' : ''} className="col-span-2"><Input className="h-8 px-2 text-xs" type="number" step="0.5" min={0} value={b.points} aria-label={`Points de la partie ${b.part}`} onChange={(e) => set(i, { points: Number(e.target.value) })} /></Field>
            <Field label={i === 0 ? 'Critères de correction (optionnel)' : ''} className="col-span-7"><Input className="h-8 text-xs" value={b.note ?? ''} placeholder="Ex. 2 pts schéma, 3 pts équation, 1 pt unité" aria-label={`Critères, partie ${b.part}`} onChange={(e) => set(i, { note: e.target.value })} /></Field>
            <div className="col-span-1 flex justify-end"><Button size="icon" variant="ghost" className="h-8 w-8" aria-label={`Retirer la partie ${b.part}`} onClick={() => onChange(value.filter((_, j) => j !== i))}><Trash2 className="h-3.5 w-3.5" /></Button></div>
            <div className="col-span-10 col-start-3"><StepsEditor label={`de ${b.part}`} steps={b.steps ?? []} max={Number(b.points) || 0} onChange={(steps) => set(i, { steps })} /></div>
          </div>
        ))}
        {off && <p className="text-xs text-warning">La somme des parties ({String(total).replace('.', ',')}) doit égaler les points de la question ({points}).</p>}
        <div className="flex flex-wrap gap-2 pt-1">
          <Button size="sm" variant="ghost" className="text-primary" onClick={() => onChange([...value, { part: String.fromCharCode(97 + value.length), points: 0 }])}><Plus className="h-3.5 w-3.5" />Ajouter une partie</Button>
          {items > 0 && <Button size="sm" variant="ghost" className="text-primary" onClick={() => onChange(evenScale(items, points))} title="Une ligne par \item de l'énoncé, points répartis également"><ListOrdered className="h-3.5 w-3.5" />Répartir sur les {items} sous-questions</Button>}
          {value.length > 0 && <Button size="sm" variant="ghost" onClick={() => onChange([])}>Retirer le barème</Button>}
        </div>
      </CardBody>
    </Card>
  )
}

function TestPanel({ test, busy, onTest }: { test: TestResult | null; busy: boolean; onTest: () => void }) {
  if (!test) return (
    <Card className="grid min-h-[300px] place-items-center border-dashed p-8 text-center">
      <div>
        <div className="mx-auto mb-3 grid h-12 w-12 place-items-center rounded-2xl bg-accent text-primary"><Wand2 className="h-6 w-6" /></div>
        <p className="text-sm text-muted-foreground">Le test compile la question avec 5 jeux de valeurs aléatoires et affiche le PDF et les réponses.</p>
        <Button className="mt-4" variant="outline" onClick={onTest} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <FlaskConical className="h-4 w-4" />}Tester</Button>
      </div>
    </Card>
  )
  const ok = test.problems.length === 0
  return (
    <Card>
      <CardHeader title={<span className={cn('flex items-center gap-2', ok ? 'text-success' : 'text-danger')}>{ok ? <CheckCircle2 className="h-5 w-5" /> : <AlertTriangle className="h-5 w-5" />}{ok ? 'Compilation réussie' : 'À corriger'}</span>} />
      <CardBody className="space-y-4">
        {!ok && <ul className="space-y-1 text-sm text-danger">{test.problems.map((p) => <li key={p}>• {p}</li>)}</ul>}
        {test.log && <pre className="max-h-40 overflow-auto rounded-lg bg-muted p-2 text-[11px]">{test.log}</pre>}
        {test.draws.length > 0 && (
          <div className="overflow-auto rounded-lg border">
            <table className="w-full text-xs">
              <thead className="bg-muted text-muted-foreground"><tr><th className="px-2 py-1.5 text-left">#</th>{Object.keys(test.draws[0]).map((k) => <th key={k} className="px-2 py-1.5 text-left font-mono">{k}</th>)}{test.answers[0]?.map((a) => <th key={a.key} className="px-2 py-1.5 text-left">{a.key}) {a.name}</th>)}</tr></thead>
              <tbody>{test.draws.map((d, i) => (
                <tr key={i} className="border-t"><td className="px-2 py-1.5">{i + 1}</td>{Object.values(d).map((x, j) => <td key={j} className="px-2 py-1.5 font-mono">{String(x).slice(0, 24)}</td>)}
                  {test.answers[i]?.map((a) => <td key={a.key} className="px-2 py-1.5 font-mono text-primary">{a.value} {a.unit}</td>)}</tr>
              ))}</tbody>
            </table>
          </div>
        )}
        {test.pdf && <PdfView title="Aperçu" url={`/api/previews/${test.pdf}.pdf`} />}
      </CardBody>
    </Card>
  )
}
