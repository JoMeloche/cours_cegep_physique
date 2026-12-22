import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { AlertTriangle, BookCheck, Bot, Check, CheckCircle2, ClipboardCopy, Cpu, Eye, FileUp, GraduationCap, ImageIcon, Loader2, PenTool, Pin, RefreshCw, ShieldAlert, Shuffle, Undo2, Variable, Wand2, X } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import { Dialog } from '@/components/ui/dialog'
import { PdfView } from '@/components/PdfView'
import { MoodleSource } from '@/components/MoodleSource'
import { api, type CalendarSummary, type Course, type ImportFailure, type ImportInfo, type ImportKind, type ImportPreview, type ImportQuestionDraft, type ImportVarEdit, type ImportVarEdits, type ImportVariable } from '@/lib/api'
import { cn } from '@/lib/utils'
import { pickCourse, useRememberCourse } from '@/lib/nav'

const MAX_DOCS = 10   // documents imported together (the server's limit)

const KINDS: { value: ImportKind; label: string; done: string; target: string }[] = [
  { value: 'questions', label: 'Questions', done: 'Ajouter à ma banque', target: '/library' },
  { value: 'labo', label: 'Laboratoire', done: 'Créer le labo', target: '/labs' },
  { value: 'echeancier', label: 'Échéancier', done: "Créer l'échéancier", target: '/echeancier' },
  { value: 'plan_de_cours', label: 'Plan de cours', done: 'Mettre à jour le plan de cours', target: '/plan-de-cours' },
]

/** Turn a teacher's own .pdf / .docx / .doc into questions, a lab, an échéancier or a plan de cours with an AI. */
export default function Importer() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  const [info, setInfo] = useState<ImportInfo | null>(null)
  const [courses, setCourses] = useState<Course[]>([])
  const [calendars, setCalendars] = useState<CalendarSummary[]>([])
  const [kind, setKind] = useState<ImportKind>((KINDS.find((k) => k.value === params.get('kind'))?.value) ?? 'questions')
  const [course, setCourse] = useState(params.get('course') ?? '')
  useRememberCourse(course)
  const [planName, setPlanName] = useState('')
  const [calendar, setCalendar] = useState('')
  const [route, setRoute] = useState<'other' | 'local' | 'moodle'>(params.get('source') === 'moodle' ? 'moodle' : 'other')
  const [moodle, setMoodle] = useState('')   // the Moodle file on the server, once its questions are converted
  const [files, setFiles] = useState<File[]>([])
  const [dragging, setDragging] = useState(false)
  const [reply, setReply] = useState('')
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [keep, setKeep] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState<'prompt' | 'local' | 'parse' | 'save' | 'fix' | null>(null)
  const [found, setFound] = useState<{ images: number; skipped: string[] } | null>(null)
  const [pdf, setPdf] = useState<{ url: string; title: string } | null>(null)
  const [copied, setCopied] = useState(false)
  const [autoVars, setAutoVars] = useState(true)
  const [edits, setEdits] = useState<ImportVarEdits>({})
  const [applied, setApplied] = useState(true)   // the preview shows the edits
  const [tikz, setTikz] = useState(true)
  const [imagesFor, setImagesFor] = useState<Set<number>>(new Set())
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api.importInfo().then((i) => { setInfo(i); if (i.local_ai) setRoute((r) => (r === 'moodle' ? r : 'local')) }).catch(() => setInfo(null))
    api.courses().then(async (cs) => { setCourses(cs); const d = await pickCourse(cs); setCourse((c) => c || d) }).catch(() => {})
    api.calendars().then((cs) => { setCalendars(cs); setCalendar(cs[cs.length - 1]?.code ?? '') }).catch(() => {})
  }, [])
  useEffect(() => { setPreview(null) }, [kind, course])
  const k = KINDS.find((x) => x.value === kind)!
  const fromMoodle = route === 'moodle' && kind === 'questions'
  const req = (withEdits = true) => ({ kind, course, reply, name: planName, calendar, auto_variables: autoVars && !fromMoodle, tikz: tikz && !fromMoodle,
    ...(fromMoodle && moodle ? { moodle } : {}),
    ...(withEdits ? { variables: edits, images_for: [...imagesFor] } : {}) })
  function toggleImages(index: number) {
    setImagesFor((s) => { const n = new Set(s); if (n.has(index)) n.delete(index); else n.add(index); return n })
    setApplied(false)
  }
  function edit(index: number, name: string, change: ImportVarEdit | undefined) {
    setEdits((e) => {
      const q = { ...(e[index] ?? {}) }
      if (change === undefined) delete q[name]
      else q[name] = change === null ? null : { ...(q[name] ?? {}), ...change }
      return { ...e, [index]: q }
    })
    setApplied(false)
  }

  // the documents of one import, in order: their images are numbered one after the other
  const docs = files.length && !fromMoodle ? files : null
  const many = files.length > 1
  function setDocs(list: File[]) {
    setFiles(list); setFound(null)
    if (list.some((f) => /\.(docx|pdf)$/i.test(f.name))) api.importExtract(list).then((r) => setFound({ images: r.images, skipped: r.skipped })).catch(() => { /* shown at conversion */ })
  }
  function addFiles(list: FileList | null) {
    if (!list?.length) return
    const exts = info?.extensions ?? ['.pdf', '.docx', '.doc']
    const ok = [...list].filter((f) => exts.some((x) => f.name.toLowerCase().endsWith(x)))
    if (ok.length < list.length) toast.error('Format non pris en charge', { description: `Formats acceptés : ${exts.join(', ')}` })
    const fresh = ok.filter((f) => !files.some((g) => g.name === f.name && g.size === f.size))
    const next = [...files, ...fresh]
    if (next.length > MAX_DOCS) toast.error(`${MAX_DOCS} documents au plus à la fois`)
    if (fresh.length) setDocs(next.slice(0, MAX_DOCS))
  }
  function removeFile(i: number) { setDocs(files.filter((_, j) => j !== i)) }

  async function copyPrompt(withText: boolean) {
    setBusy('prompt')
    try {
      const text = withText && docs ? (await api.importExtract(docs)).text : undefined
      const { prompt } = await api.importPrompt({ kind, course, text, tikz, names: text ? undefined : files.map((f) => f.name) })
      await navigator.clipboard.writeText(prompt)
      setCopied(true); setTimeout(() => setCopied(false), 2500)
      toast.success('Prompt copié', { description: text ? `Le texte ${many ? 'des documents est inclus' : 'du document est inclus'} : collez-le dans votre IA.` : `Collez-le dans votre IA et joignez-y ${many ? 'vos documents, dans le même ordre' : 'votre document'}.` })
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function runLocal() {
    if (!docs && !reply.trim()) return
    setBusy('local')
    try {
      const r = await api.importLocal({ kind, course, file: docs ?? undefined, auto_variables: autoVars, tikz })
      setReply(r.reply); show(r)
      if (r.auto_fix?.sent) toast[r.auto_fix.left ? 'warning' : 'success'](`L'IA a repris ${r.auto_fix.sent} question${r.auto_fix.sent > 1 ? 's' : ''} une à une`,
        { description: r.auto_fix.left ? `${r.auto_fix.left} reste${r.auto_fix.left > 1 ? 'nt' : ''} à corriger : voyez « À corriger » sous chaque question.` : 'Solutionnaires rédigés et vérifiés.' })
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  function show(p: ImportPreview, keepEdits = false) {
    setPreview(p)
    // a drawing that did not compile: the question keeps the document's images, also when saved
    const failed = (p.questions ?? []).filter((q) => q.tikz_failed).map((q) => q.index)
    if (!keepEdits) { setEdits({}); setImagesFor(new Set(failed)) } else setImagesFor((s) => new Set([...s, ...failed]))
    setApplied(true)
    // a question that does not compile would break the exam: left out until it is corrected
    setKeep(new Set((p.questions ?? []).filter((q) => !q.error && !q.compile_error && !q.duplicate).map((q) => q.index)))
  }

  async function parse() {
    setBusy('parse')
    try { show(await api.importParse(req(false), docs)) } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  /** Compile again with the teacher's changes to the variables. */
  async function apply() {
    setBusy('parse')
    try { show(await api.importParse(req(), docs), true) } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  const failures: ImportFailure[] = (preview?.questions ?? []).filter((q) => q.compile_error || q.issues?.length)
    .map((q) => ({ title: q.title ?? `Question ${q.index}`, error: q.compile_error ?? '', hint: q.hint, near: q.near, index: q.index, issues: q.issues }))
  const broken = failures.filter((f) => f.error).length

  async function fix() {
    setBusy('fix')
    try {
      if (route === 'local' && info?.local_ai) {
        const r = await api.importFix({ ...req(false), failures }, docs)
        setReply(r.reply); show(r)
        const left = (r.questions ?? []).filter((q) => q.compile_error || q.issues?.length).length
        toast[left ? 'warning' : 'success'](left ? `${left} question${left > 1 ? 's' : ''} encore à corriger` : 'Toutes les questions sont complètes et compilent')
      } else {
        const { prompt } = await api.importFixPrompt(reply, failures)
        await navigator.clipboard.writeText(prompt)
        toast.success('Demande de correction copiée', { description: "Collez-la dans la même conversation avec l'IA, puis remplacez la réponse ci-dessus par la nouvelle et cliquez sur « Lire la réponse »." })
      }
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function save() {
    setBusy('save')
    try {
      const r = await api.importSave({ ...req(), keep: [...keep] }, docs)
      toast.success(kind === 'questions' ? `${r.saved.length} question${r.saved.length > 1 ? 's' : ''} ajoutée${r.saved.length > 1 ? 's' : ''} à ma banque` : 'Importé',
        { description: 'Relisez avant de les utiliser.', action: { label: 'Ouvrir', onClick: () => nav(`${k.target}?course=${encodeURIComponent(course)}`) } })
      setPreview(null); setReply(''); setFiles([]); setFound(null); setMoodle('')
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  return (
    <div>
      <PageHeader title="Importer des documents" subtitle="Vos questions, labos, échéanciers et plans de cours en .pdf, .docx ou .doc, convertis par une IA, et vos banques de questions Moodle, sans IA." />
      <div className="mx-auto max-w-4xl space-y-6 p-4 sm:p-6 lg:p-8">
        <Card>
          <CardHeader title="1. Quoi importer" />
          <CardBody className="space-y-4">
            <Segmented aria-label="Type de document" value={kind} onChange={setKind} options={KINDS.map((x) => ({ value: x.value, label: x.label }))} />
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Cours"><Select value={course} onChange={setCourse} options={courses.map((c) => ({ value: c.code, label: c.code }))} /></Field>
              {kind === 'echeancier' && <>
                <Field label="Nom de l'échéancier"><Input value={planName} onChange={(e) => setPlanName(e.target.value.replace(/[^A-Za-z0-9_-]/g, ''))} placeholder="H27-g1" /></Field>
                <Field label="Calendrier de la session"><Select value={calendar} onChange={setCalendar} options={calendars.map((c) => ({ value: c.code, label: c.code }))} /></Field>
              </>}
            </div>
            {kind === 'echeancier' && <p className="text-sm text-muted-foreground">Vous avez un agenda (Google, Outlook, Apple) ? <Link className="font-medium text-primary hover:underline" to={`/echeancier?importer=ics${course ? `&course=${encodeURIComponent(course)}` : ''}`}>Importer un fichier .ics</Link>, sans IA.</p>}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="2. Convertir" description="Toutes les façons donnent le même format, que vous pouvez corriger avant l'ajout." />
          <CardBody className="space-y-4">
            <Segmented aria-label="Façon de convertir" value={route === 'moodle' && !fromMoodle ? 'other' : route} onChange={(r) => { setRoute(r); setPreview(null); setReply(''); setMoodle('') }} options={[
              ...(kind === 'questions' ? [{ value: 'moodle' as const, label: <span className="flex items-center gap-1.5"><GraduationCap className="h-3.5 w-3.5" />Depuis Moodle</span> }] : []),
              { value: 'local', label: <span className="flex items-center gap-1.5"><Cpu className="h-3.5 w-3.5" />IA locale</span> },
              { value: 'other', label: <span className="flex items-center gap-1.5"><Bot className="h-3.5 w-3.5" />Avec une autre IA</span> },
            ]} />
            {fromMoodle && <MoodleSource course={course} known={(courses.find((c) => c.code === course)?.topics ?? []).map((t) => t.name)} busy={!!busy} onReset={() => { setPreview(null); setReply(''); setMoodle('') }}
              onQuestions={(token, r) => { setMoodle(token); setReply(r.reply); show(r) }} />}
            {!fromMoodle && <div onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)}
              onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files) }}
              className={cn('space-y-2 rounded-lg border border-dashed px-3 py-3 transition-colors', dragging && 'border-primary bg-primary/5')}>
              <input ref={fileInput} type="file" multiple className="hidden" accept={(info?.extensions ?? ['.pdf', '.docx', '.doc']).join(',')}
                onChange={(e) => { addFiles(e.target.files); e.target.value = '' }} />
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="outline" onClick={() => fileInput.current?.click()} disabled={files.length >= MAX_DOCS}><FileUp className="h-4 w-4" />{files.length ? 'Ajouter des documents' : 'Choisir les documents'}</Button>
                <span className="text-xs text-muted-foreground">ou glissez-les ici · .pdf, .docx, .doc, .odt, .txt ou .tex · {MAX_DOCS} au plus</span>
              </div>
              {files.length > 0 && (
                <ul className="flex flex-wrap gap-1.5" aria-label="Documents choisis">
                  {files.map((f, i) => (
                    <li key={`${f.name}-${f.size}`} className="flex items-center gap-1 rounded-full border bg-card py-0.5 pl-2.5 pr-1 text-xs">
                      {many && <span className="text-muted-foreground">{i + 1}.</span>}<span className="max-w-56 truncate" title={f.name}>{f.name}</span>
                      <button type="button" className="cursor-pointer rounded-full p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground" onClick={() => removeFile(i)} aria-label={`Retirer ${f.name}`} disabled={!!busy}><X className="h-3 w-3" /></button>
                    </li>
                  ))}
                </ul>
              )}
            </div>}
            {!fromMoodle && found && found.images > 0 && <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><ImageIcon className="h-3.5 w-3.5" />{found.images} image{found.images > 1 ? 's' : ''} trouvée{found.images > 1 ? 's' : ''} : elles seront ajoutées aux questions qui les utilisent. Les équations Word sont converties en LaTeX.</p>}
            {!fromMoodle && found && found.skipped.length > 0 && <p className="flex items-center gap-1.5 text-xs text-warning"><AlertTriangle className="h-3.5 w-3.5" />Non lues : {found.skipped.join(', ')}. Ajoutez-les ensuite avec le bouton Figure de la question (enregistrées en .png depuis Word).</p>}
            {fromMoodle ? null : route === 'local' ? (
              info?.local_ai ? (
                <div className="space-y-2">
                  <Button onClick={runLocal} disabled={!files.length || !!busy}>{busy === 'local' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}Convertir avec {info.model}</Button>
                  <p className="text-xs text-muted-foreground">{many ? `Les documents restent sur votre serveur Ollama. Ils sont convertis l'un après l'autre${kind === 'questions' ? '' : ' en un seul'} : comptez quelques minutes par document.` : 'Le document reste sur votre serveur Ollama. Un long document peut prendre quelques minutes.'}</p>
                </div>
              ) : (
                <p className="rounded-lg bg-muted px-3 py-2 text-sm text-muted-foreground">Aucune IA locale n'est configurée. Entrez l'adresse d'un serveur Ollama dans <Link to="/settings" className="font-medium text-primary hover:underline">Paramètres</Link>, ou utilisez une autre IA.</p>
              )
            ) : (
              <ol className="list-decimal space-y-2 pl-5 text-sm">
                <li>
                  <span className="mr-2">Copiez le prompt.</span>
                  <Button size="sm" variant="outline" onClick={() => copyPrompt(false)} disabled={!!busy}>{copied ? <Check className="h-3.5 w-3.5" /> : <ClipboardCopy className="h-3.5 w-3.5" />}Copier le prompt</Button>
                  {docs && <Button size="sm" variant="ghost" onClick={() => copyPrompt(true)} disabled={!!busy} title="Pour une IA qui n'accepte pas de fichier joint">{many ? 'Avec le texte des documents' : 'Avec le texte du document'}</Button>}
                </li>
                <li>Collez-le dans ChatGPT, Claude, Copilot ou Gemini et joignez-y {many ? 'vos documents (le prompt donne leur ordre)' : 'votre document'}.</li>
                <li>Collez sa réponse ci-dessous{kind === 'questions' ? (many ? ' (gardez les documents choisis ici : leurs images iront avec les questions)' : ' (gardez le document choisi ici : ses images iront avec les questions)') : ''}.</li>
              </ol>
            )}
            {kind === 'questions' && !fromMoodle && (
              <label className="flex items-start gap-3 rounded-lg border px-3 py-2.5 text-sm">
                <Switch checked={autoVars} onChange={setAutoVars} aria-label="Rendre les données variables" className="mt-0.5" />
                <span><span className="font-medium">Rendre les données variables</span>
                  <span className="block text-xs text-muted-foreground">Chaque valeur avec une unité (2,5 m, 440 Hz…) devient une variable tirée dans une plage autour de la valeur du document, comme vos questions de la banque. L'IA écrit aussi les formules des réponses quand elle le peut. Vous ajustez les plages à l'étape 3.</span></span>
              </label>
            )}
            {kind === 'questions' && !fromMoodle && (
              <label className="flex items-start gap-3 rounded-lg border px-3 py-2.5 text-sm">
                <Switch checked={tikz} onChange={setTikz} aria-label="Redessiner les figures en TikZ" className="mt-0.5" />
                <span><span className="font-medium">Redessiner les figures en TikZ</span>
                  <span className="block text-xs text-muted-foreground">Les schémas du document (ressorts, plans inclinés, cordes, circuits…) sont redessinés en TikZ : nets à toute taille et modifiables. {route === 'local' && info?.local_ai ? "Avec l'IA locale, c'est son modèle de vision qui les dessine (une à deux minutes par image)." : "Recopiez le prompt après avoir changé ce choix."} Une figure qui ne compile pas reprend l'image du document.</span></span>
              </label>
            )}
            {(!fromMoodle || reply) && <Field label={fromMoodle ? 'Questions converties (format YAML, modifiable)' : "Réponse de l'IA (format YAML, modifiable)"}>
              <Textarea rows={8} className="font-mono text-xs" value={reply} onChange={(e) => setReply(e.target.value)} placeholder={'questions:\n  - title: …'} />
            </Field>}
            {(!fromMoodle || reply) && <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><ShieldAlert className="h-3.5 w-3.5" />{fromMoodle ? 'Relisez ce qui est importé, surtout les questions qui portent une remarque.' : 'Une IA peut se tromper : relisez ce qui est importé.'}</p>
              <Button variant="outline" onClick={parse} disabled={!reply.trim() || !!busy || (kind === 'echeancier' && (!planName || !calendar))}>{busy === 'parse' && <Loader2 className="h-4 w-4 animate-spin" />}{fromMoodle ? 'Relire après modification' : 'Lire la réponse'}</Button>
            </div>}
          </CardBody>
        </Card>

        {preview && (
          <Card>
            <CardHeader title="3. Vérifier et ajouter" action={
              <Button onClick={save} disabled={!!busy || (kind === 'questions' && keep.size === 0)}>{busy === 'save' && <Loader2 className="h-4 w-4 animate-spin" />}{k.done}</Button>} />
            <CardBody>
              {preview.questions && !applied && (
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-primary/10 px-3 py-2 text-sm">
                  <span>Modifications non compilées : elles seront enregistrées ainsi. Mettez l'aperçu à jour pour les voir.</span>
                  <Button size="sm" variant="outline" onClick={apply} disabled={!!busy}>{busy === 'parse' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}Mettre à jour l'aperçu</Button>
                </div>
              )}
              {!!preview.repaired?.length && <p className="mb-2 text-xs text-muted-foreground">Réponse de l'IA réparée à la lecture : {preview.repaired.join(' ; ')}.</p>}
              {preview.questions && <QuestionDrafts questions={preview.questions} keep={keep} setKeep={setKeep} edits={edits} onEdit={edit} imagesFor={imagesFor} onToggleImages={toggleImages}
                onPreview={(q) => setPdf({ url: `/api/previews/${q.preview}.pdf`, title: q.title ?? `Question ${q.index}` })} />}
              {failures.length > 0 && (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-danger/10 px-3 py-2 text-sm">
                  <span>{failures.length} question{failures.length > 1 ? 's' : ''} à corriger ou à compléter{broken > 0 && <> ; {broken} ne compile{broken > 1 ? 'nt' : ''} pas : laissée{broken > 1 ? 's' : ''} de côté</>}.</span>
                  <Button size="sm" variant="outline" onClick={fix} disabled={!!busy}>{busy === 'fix' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />}
                    {route === 'local' && info?.local_ai ? "Faire corriger par l'IA" : 'Copier une demande de correction'}</Button>
                </div>
              )}
              {preview.lab && <p className="text-sm"><b>{preview.lab.title}</b>{preview.lab.duration_h ? ` · ${preview.lab.duration_h} h` : ''}{preview.lab.grid_total ? ` · grille sur ${preview.lab.grid_total} points` : ''}</p>}
              {preview.plan && <p className="text-sm">{preview.plan.sessions.length} séance{preview.plan.sessions.length > 1 ? 's' : ''}, {preview.plan.groups[0]?.meetings.length ?? 0} période(s) par semaine. Les dates suivront le calendrier {calendar}.</p>}
              {preview.course_info && <p className="text-sm">Les champs trouvés remplaceront ceux du plan de cours de {course} ; les autres restent tels quels.</p>}
            </CardBody>
          </Card>
        )}

        <Dialog open={!!pdf} onOpenChange={(v) => !v && setPdf(null)} title={pdf?.title ?? ''} className="max-w-4xl"
          description="La question telle qu'elle sera imprimée, avec un jeu de valeurs.">
          {pdf && <PdfView title={`Aperçu PDF : ${pdf.title}`} url={pdf.url} />}
        </Dialog>

        <p className="text-xs text-muted-foreground">Autres façons d'ajouter du contenu : écrire une <Link to="/question/new" className="text-primary hover:underline">nouvelle question</Link>, ou importer un ancien dossier d'examen LaTeX (commande <code>examgen import-folder</code>).</p>
      </div>
    </div>
  )
}

/** The imported questions, each compiled once: preview, or what is wrong in plain French. */
function QuestionDrafts({ questions, keep, setKeep, onPreview, edits, onEdit, imagesFor, onToggleImages }: {
  questions: ImportQuestionDraft[]; keep: Set<number>; setKeep: (f: (s: Set<number>) => Set<number>) => void
  onPreview: (q: ImportQuestionDraft) => void
  edits: ImportVarEdits; onEdit: (index: number, name: string, change: ImportVarEdit | undefined) => void
  imagesFor: Set<number>; onToggleImages: (index: number) => void
}) {
  const [logOpen, setLogOpen] = useState<number | null>(null)
  return (
    <div className="divide-y rounded-lg border">
      {questions.map((q) => {
        const figs = q.payload?.meta?.figures?.length ?? 0
        return (
          <div key={q.index} className={cn('flex items-start gap-3 px-3 py-2.5 hover:bg-muted/60', q.error && 'opacity-60')}>
            <input type="checkbox" aria-label={`Ajouter ${q.title ?? `la question ${q.index}`}`} className="mt-1 accent-[var(--color-primary)]" disabled={!!q.error} checked={keep.has(q.index)}
              onChange={() => setKeep((s) => { const n = new Set(s); if (n.has(q.index)) n.delete(q.index); else n.add(q.index); return n })} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
                {q.preview && <CheckCircle2 className="h-4 w-4 text-success" aria-label="Compile" />}
                {q.compile_error && <AlertTriangle className="h-4 w-4 text-danger" aria-label="Ne compile pas" />}
                {q.title ?? `Question ${q.index}`}
                {q.type && <Badge tone={q.type === 'developpement' ? 'primary' : 'default'}>{q.type === 'developpement' ? 'Problème' : 'Choix multiple'}</Badge>}
                {figs > 0 && <Badge><ImageIcon className="h-3 w-3" />{figs} image{figs > 1 ? 's' : ''}</Badge>}
                {(q.solution === 'manual' || q.solution === 'auto') && <Badge tone="success" title={q.solution === 'auto' ? "Rédigé par l'application à partir des équations des réponses, pour chaque version" : 'La solution du document'}><BookCheck className="h-3 w-3" />{q.solution === 'auto' ? 'Solutionnaire automatique' : 'Solutionnaire rédigé'}</Badge>}
                {!!q.tikz?.length && <Badge tone="success"><PenTool className="h-3 w-3" />{q.tikz.length} figure{q.tikz.length > 1 ? 's' : ''} TikZ</Badge>}
                {q.topic && <span className="text-xs font-normal text-muted-foreground">{q.topic.replace(/_/g, ' ')}</span>}
              </div>
              {q.error && <p className="text-xs text-danger">{q.error}</p>}
              {q.compile_error && (
                <div className="mt-1 space-y-0.5 text-xs">
                  <p className="text-danger">{q.hint || q.compile_error}{q.near && <> Près de : <code className="rounded bg-muted px-1">{q.near}</code></>}</p>
                  {q.log && <button type="button" className="cursor-pointer text-muted-foreground underline" onClick={() => setLogOpen(logOpen === q.index ? null : q.index)}>{logOpen === q.index ? 'Masquer les détails techniques' : 'Détails techniques'}</button>}
                  {logOpen === q.index && <pre className="max-h-40 overflow-auto rounded-lg bg-muted p-2 text-[11px]">{q.compile_error}{'\n\n'}{q.log}</pre>}
                </div>
              )}
              {q.duplicate && <p className="text-xs text-muted-foreground">Déjà dans la banque : <Link to={`/question/edit/${q.duplicate}`} className="text-primary hover:underline">{q.duplicate}</Link></p>}
              {!!q.problems?.length && <p className="text-xs text-warning">{q.problems.join(' · ')}</p>}
              {!!q.issues?.length && (
                <div className="mt-1 rounded-md border border-danger/30 bg-danger/5 px-2 py-1.5 text-xs">
                  <p className="font-medium">À corriger :</p>
                  <ul className="list-disc pl-5">{q.issues.map((x, k) => <li key={k}>{x}</li>)}</ul>
                </div>
              )}
              {!!q.invented?.length && (
                <div className="mt-1 rounded-md border border-warning/40 bg-warning/10 px-2 py-1.5 text-xs">
                  <p className="font-medium">Inventé par l'IA (à vérifier) :</p>
                  <ul className="list-disc pl-5">{q.invented.map((x, k) => <li key={k}>{x}</li>)}</ul>
                </div>
              )}
              {q.tikz_failed && <p className="text-xs text-warning" title={q.tikz_error}>Le dessin TikZ ne compile pas : l'image du document est utilisée.</p>}
              {!q.error && (!!q.tikz?.length || q.tikz_available || (imagesFor.has(q.index) && !q.tikz_failed)) && (
                <button type="button" className="mt-0.5 flex cursor-pointer items-center gap-1 text-xs text-muted-foreground underline hover:text-foreground" onClick={() => onToggleImages(q.index)}>
                  {imagesFor.has(q.index) ? <><PenTool className="h-3 w-3" />Utiliser les figures TikZ</> : <><ImageIcon className="h-3 w-3" />Utiliser les images du document</>}
                </button>
              )}
              {!q.error && <DraftVariables q={q} edits={edits[q.index] ?? {}} onEdit={(name, c) => onEdit(q.index, name, c)} />}
            </div>
            {q.preview && <Button size="sm" variant="ghost" onClick={() => onPreview(q)}><Eye className="h-3.5 w-3.5" />Aperçu</Button>}
          </div>
        )
      })}
    </div>
  )
}

const fr = (x: number | undefined | null) => (x === undefined || x === null ? '' : String(x).replace('.', ','))
const num = (s: string) => { const x = parseFloat(s.replace(',', '.')); return Number.isFinite(x) ? x : undefined }

/** The variables of an imported question: the document's value, the range drawn from (editable), or kept as written. */
function DraftVariables({ q, edits, onEdit }: {
  q: ImportQuestionDraft; edits: Record<string, ImportVarEdit>
  onEdit: (name: string, change: ImportVarEdit | undefined) => void
}) {
  const vars = (q.variables ?? []).filter((v) => edits[v.name] !== null)
  // kept as written, in this preview or since the last update
  const fixed = [...(q.fixed ?? []), ...(q.variables ?? []).filter((v) => edits[v.name] === null && v.value).map((v) => ({ name: v.name, value: v.value! }))]
  const [open, setOpen] = useState(vars.some((v) => v.auto))
  if (!vars.length && !fixed.length && !q.answers?.length) return null
  const val = (v: ImportVariable, k: 'min' | 'max' | 'step') => { const e = edits[v.name]; return e && e[k] !== undefined ? e[k] : v[k] }
  return (
    <div className="mt-1.5 text-xs">
      <button type="button" className="flex cursor-pointer items-center gap-1.5 text-muted-foreground hover:text-foreground" onClick={() => setOpen(!open)} aria-expanded={open}>
        <Variable className="h-3.5 w-3.5" />{vars.length} variable{vars.length > 1 ? 's' : ''}
        {fixed.length > 0 && <> · {fixed.length} valeur{fixed.length > 1 ? 's' : ''} fixe{fixed.length > 1 ? 's' : ''}</>}
        {!!q.answers?.length && <> · réponses calculées</>}
        <span className="underline">{open ? 'masquer' : 'voir et ajuster'}</span>
      </button>
      {open && (
        <div className="mt-1.5 space-y-2 rounded-lg border bg-card p-2">
          {vars.length > 0 && (
            <table className="w-full text-left">
              <thead className="text-muted-foreground"><tr>
                <th className="py-1 pr-2 font-medium">Variable</th><th className="pr-2 font-medium">Document</th>
                <th className="pr-2 font-medium">Min</th><th className="pr-2 font-medium">Max</th><th className="pr-2 font-medium">Pas</th><th />
              </tr></thead>
              <tbody>
                {vars.map((v) => (
                  <tr key={v.name} className="border-t">
                    <td className="py-1 pr-2"><code className="rounded bg-muted px-1">{v.name}</code> <span className="text-muted-foreground">{v.label}</span>
                      {v.auto && <span className="ml-1 text-muted-foreground" title="Trouvée dans le document par l'application"><Shuffle className="inline h-3 w-3" /></span>}</td>
                    <td className="pr-2 whitespace-nowrap">{v.value ? `${fr(num(v.value))} ${v.unit ?? ''}` : '—'}</td>
                    {v.type === 'integer' || v.type === 'decimal' || v.type === 'sigfig' ? (['min', 'max', 'step'] as const).map((k) => (
                      <td key={k} className="pr-2"><Input aria-label={`${k} de ${v.name}`} className="h-7 w-20 px-1.5 text-xs" inputMode="decimal" defaultValue={fr(val(v, k))}
                        onBlur={(e) => { const x = num(e.target.value); if (x !== undefined && x !== v[k]) onEdit(v.name, { [k]: x, ...(v.type === 'integer' && !Number.isInteger(x) ? { type: 'decimal' as const } : {}) }) }} /></td>
                    )) : <td colSpan={3} className="pr-2 text-muted-foreground">{(v.values ?? []).join(', ')}</td>}
                    <td className="text-right">{v.value && <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => onEdit(v.name, null)} title="Garder la valeur du document, sans tirage">
                      <Pin className="h-3 w-3" />Garder fixe</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {fixed.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-muted-foreground">Fixes :</span>
              {fixed.map((f) => (
                <button key={f.name} type="button" className="flex cursor-pointer items-center gap-1 rounded-full border px-2 py-0.5 hover:bg-muted" onClick={() => onEdit(f.name, undefined)} title="Redevenir une variable">
                  <code>{f.name}</code> = {fr(num(f.value))}<Undo2 className="h-3 w-3" />
                </button>
              ))}
            </div>
          )}
          {!!q.answers?.length && (
            <p><span className="text-muted-foreground">Réponses avec les valeurs du document : </span>
              {q.answers.map((a) => `${a.key}) ${fr(a.value)}${a.unit ? ` ${a.unit}` : ''}`).join(' · ')}
              <span className="text-muted-foreground"> (à comparer avec le document)</span></p>
          )}
        </div>
      )}
    </div>
  )
}
