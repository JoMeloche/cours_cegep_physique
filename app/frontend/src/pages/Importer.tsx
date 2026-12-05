import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Bot, Check, ClipboardCopy, Cpu, FileUp, Loader2, ShieldAlert, Wand2 } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented } from '@/components/ui/switch'
import { api, type CalendarSummary, type Course, type ImportInfo, type ImportKind, type ImportPreview } from '@/lib/api'
import { cn } from '@/lib/utils'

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
  const [planName, setPlanName] = useState('')
  const [calendar, setCalendar] = useState('')
  const [route, setRoute] = useState<'other' | 'local'>('other')
  const [file, setFile] = useState<File | null>(null)
  const [reply, setReply] = useState('')
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [keep, setKeep] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState<'prompt' | 'local' | 'parse' | 'save' | null>(null)
  const [copied, setCopied] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api.importInfo().then((i) => { setInfo(i); if (i.local_ai) setRoute('local') }).catch(() => setInfo(null))
    api.courses().then((cs) => { setCourses(cs); setCourse((c) => c || cs.find((x) => x.topics.length)?.code || cs[0]?.code || '') }).catch(() => {})
    api.calendars().then((cs) => { setCalendars(cs); setCalendar(cs[cs.length - 1]?.code ?? '') }).catch(() => {})
  }, [])
  useEffect(() => { setPreview(null) }, [kind, course])
  const k = KINDS.find((x) => x.value === kind)!
  const req = () => ({ kind, course, reply, name: planName, calendar })

  async function copyPrompt(withText: boolean) {
    setBusy('prompt')
    try {
      const text = withText && file ? (await api.importExtract(file)).text : undefined
      const { prompt } = await api.importPrompt({ kind, course, text })
      await navigator.clipboard.writeText(prompt)
      setCopied(true); setTimeout(() => setCopied(false), 2500)
      toast.success('Prompt copié', { description: text ? 'Le texte du document est inclus : collez-le dans votre IA.' : 'Collez-le dans votre IA et joignez-y votre document.' })
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function runLocal() {
    if (!file && !reply.trim()) return
    setBusy('local')
    try {
      const r = await api.importLocal({ kind, course, file: file ?? undefined })
      setReply(r.reply); show(r)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  function show(p: ImportPreview) {
    setPreview(p)
    setKeep(new Set((p.questions ?? []).filter((q) => !q.error).map((q) => q.index)))
  }

  async function parse() {
    setBusy('parse')
    try { show(await api.importParse(req())) } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function save() {
    setBusy('save')
    try {
      const r = await api.importSave({ ...req(), keep: [...keep] })
      toast.success(kind === 'questions' ? `${r.saved.length} question${r.saved.length > 1 ? 's' : ''} ajoutée${r.saved.length > 1 ? 's' : ''} à ma banque` : 'Importé',
        { description: 'Relisez avant de les utiliser.', action: { label: 'Ouvrir', onClick: () => nav(`${k.target}?course=${encodeURIComponent(course)}`) } })
      setPreview(null); setReply(''); setFile(null)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  return (
    <div>
      <PageHeader title="Importer des documents" subtitle="Vos questions, labos, échéanciers et plans de cours en .pdf, .docx ou .doc, convertis par une IA." />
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
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="2. Convertir" description="Les deux façons donnent le même format, que vous pouvez corriger avant l'ajout." />
          <CardBody className="space-y-4">
            <Segmented aria-label="Façon de convertir" value={route} onChange={setRoute} options={[
              { value: 'local', label: <span className="flex items-center gap-1.5"><Cpu className="h-3.5 w-3.5" />IA locale</span> },
              { value: 'other', label: <span className="flex items-center gap-1.5"><Bot className="h-3.5 w-3.5" />Avec une autre IA</span> },
            ]} />
            <div className="flex flex-wrap items-center gap-2">
              <input ref={fileInput} type="file" className="hidden" accept={(info?.extensions ?? ['.pdf', '.docx', '.doc']).join(',')} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <Button variant="outline" onClick={() => fileInput.current?.click()}><FileUp className="h-4 w-4" />{file ? file.name : 'Choisir le document'}</Button>
              <span className="text-xs text-muted-foreground">.pdf, .docx, .doc, .odt, .txt ou .tex</span>
            </div>
            {route === 'local' ? (
              info?.local_ai ? (
                <div className="space-y-2">
                  <Button onClick={runLocal} disabled={!file || !!busy}>{busy === 'local' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}Convertir avec {info.model}</Button>
                  <p className="text-xs text-muted-foreground">Le document reste sur votre serveur Ollama. Un long document peut prendre quelques minutes.</p>
                </div>
              ) : (
                <p className="rounded-lg bg-muted px-3 py-2 text-sm text-muted-foreground">Aucune IA locale n'est configurée. Entrez l'adresse d'un serveur Ollama dans <Link to="/settings" className="font-medium text-primary hover:underline">Paramètres</Link>, ou utilisez une autre IA.</p>
              )
            ) : (
              <ol className="list-decimal space-y-2 pl-5 text-sm">
                <li>
                  <span className="mr-2">Copiez le prompt.</span>
                  <Button size="sm" variant="outline" onClick={() => copyPrompt(false)} disabled={!!busy}>{copied ? <Check className="h-3.5 w-3.5" /> : <ClipboardCopy className="h-3.5 w-3.5" />}Copier le prompt</Button>
                  {file && <Button size="sm" variant="ghost" onClick={() => copyPrompt(true)} disabled={!!busy} title="Pour une IA qui n'accepte pas de fichier joint">Avec le texte du document</Button>}
                </li>
                <li>Collez-le dans ChatGPT, Claude, Copilot ou Gemini et joignez-y votre document.</li>
                <li>Collez sa réponse ci-dessous.</li>
              </ol>
            )}
            <Field label="Réponse de l'IA (format YAML, modifiable)">
              <Textarea rows={8} className="font-mono text-xs" value={reply} onChange={(e) => setReply(e.target.value)} placeholder={'questions:\n  - title: …'} />
            </Field>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><ShieldAlert className="h-3.5 w-3.5" />Une IA peut se tromper : relisez ce qui est importé.</p>
              <Button variant="outline" onClick={parse} disabled={!reply.trim() || !!busy || (kind === 'echeancier' && (!planName || !calendar))}>{busy === 'parse' && <Loader2 className="h-4 w-4 animate-spin" />}Lire la réponse</Button>
            </div>
          </CardBody>
        </Card>

        {preview && (
          <Card>
            <CardHeader title="3. Vérifier et ajouter" action={
              <Button onClick={save} disabled={!!busy || (kind === 'questions' && keep.size === 0)}>{busy === 'save' && <Loader2 className="h-4 w-4 animate-spin" />}{k.done}</Button>} />
            <CardBody>
              {preview.questions && (
                <div className="divide-y rounded-lg border">
                  {preview.questions.map((q) => (
                    <label key={q.index} className={cn('flex cursor-pointer items-start gap-3 px-3 py-2.5 hover:bg-muted/60', q.error && 'cursor-not-allowed opacity-60')}>
                      <input type="checkbox" className="mt-1 accent-[var(--color-primary)]" disabled={!!q.error} checked={keep.has(q.index)}
                        onChange={() => setKeep((s) => { const n = new Set(s); if (n.has(q.index)) n.delete(q.index); else n.add(q.index); return n })} />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2 text-sm font-medium">{q.title ?? `Question ${q.index}`}
                          {q.type && <Badge tone={q.type === 'developpement' ? 'primary' : 'default'}>{q.type === 'developpement' ? 'Problème' : 'Choix multiple'}</Badge>}
                          {q.topic && <span className="text-xs font-normal text-muted-foreground">{q.topic.replace(/_/g, ' ')}</span>}
                        </div>
                        {q.error && <p className="text-xs text-danger">{q.error}</p>}
                        {!!q.problems?.length && <p className="text-xs text-warning">{q.problems.join(' · ')}</p>}
                      </div>
                    </label>
                  ))}
                </div>
              )}
              {preview.lab && <p className="text-sm"><b>{preview.lab.title}</b>{preview.lab.duration_h ? ` · ${preview.lab.duration_h} h` : ''}{preview.lab.grid_total ? ` · grille sur ${preview.lab.grid_total} points` : ''}</p>}
              {preview.plan && <p className="text-sm">{preview.plan.sessions.length} séance{preview.plan.sessions.length > 1 ? 's' : ''}, {preview.plan.groups[0]?.meetings.length ?? 0} période(s) par semaine. Les dates suivront le calendrier {calendar}.</p>}
              {preview.course_info && <p className="text-sm">Les champs trouvés remplaceront ceux du plan de cours de {course} ; les autres restent tels quels.</p>}
            </CardBody>
          </Card>
        )}

        <p className="text-xs text-muted-foreground">Autres façons d'ajouter du contenu : écrire une <Link to="/question/new" className="text-primary hover:underline">nouvelle question</Link>, ou importer un ancien dossier d'examen LaTeX (commande <code>examgen import-folder</code>).</p>
      </div>
    </div>
  )
}
