import { useCallback, useEffect, useMemo, useState } from 'react'
import { deletedToast } from '@/lib/undo'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import {
  AlertTriangle, ArrowLeft, Bot, Check, CheckCircle2, CircleDashed, Cpu, Download, FilePlus2, FlaskConical, Inbox, Footprints, Columns2,
  ListChecks, MapPin, Maximize2, Users, Loader2, Pencil, RotateCcw, ScanLine, Settings as SettingsIcon, Trash2, X, XCircle,
  MessageSquarePlus, MessageSquareText, FileArchive,
} from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { useConfirm } from '@/components/ui/confirm'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import { BaremeEditor, emptyKey, keyTotal, toEdit, toKey, type EditKey } from '@/components/BaremeEditor'
import { BaremeFromExam } from '@/components/BaremeFromExam'
import { CopyPicker, useCopyPicker } from '@/components/CopyPicker'
import { anchorLabel, CopyViewer, type CopyNote } from '@/components/CopyViewer'
import { PlaceGroups, ScopeEmpty, ScopePicker } from '@/components/SessionScope'
import { PlaceDialog, PlaceFields, type Place } from '@/components/CorrectionPlace'
import { byPlace, currentScope, inScope, pickInScope, sessionName, thisSession, useScope } from '@/lib/sessions'
import { newId } from '@/lib/ink'
import { cancelRecording, onVoiceSaved, useRecorder } from '@/lib/recorder'
import { VoiceComment, VoicePlayer } from '@/components/VoiceComment'
import { useStoredState } from '@/lib/nav'
import {
  correction, correctedUrl, correctedWithVoiceUrl, correctedZipUrl, DOCS_URL, gradesUrl, isMakeup, pageUrl, versionName, voiceUrl, type Anchor, type Copy, type CorrectionSources, type CorrectionStatus, type GradedPart, type Job, type JobSummary, type Read,
} from '@/lib/correction'
import { dueText } from '@/lib/remises'
import { cn } from '@/lib/utils'

const stampFmt = new Intl.DateTimeFormat('fr-CA', { dateStyle: 'medium', timeStyle: 'short' })
const dayFmt = new Intl.DateTimeFormat('fr-CA', { dateStyle: 'medium' })
const SUP: Record<string, string> = { '-': '⁻', '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹' }

/** 32000 with 3 sig. figs -> « 3,20 × 10⁴ »; 12.5 -> « 12,5 ». */
export function fmtSig(v: number | null | undefined, sig = 3): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return ''
  if (v === 0) return '0'
  const mag = Math.floor(Math.log10(Math.abs(v)))
  if (mag < -3 || mag >= 6) {
    const [m, e] = v.toExponential(sig - 1).split('e')
    return `${m.replace('.', ',')} × 10${String(Number(e)).split('').map((c) => SUP[c] ?? c).join('')}`
  }
  return Number(v.toPrecision(sig)).toLocaleString('fr-CA', { maximumSignificantDigits: Math.max(sig, mag + 1), useGrouping: false })
}
const pts = (x: number) => (Number.isInteger(x) ? String(x) : x.toFixed(2).replace(/0+$/, '').replace('.', ','))

export default function Correction() {
  const { id } = useParams()
  const [status, setStatus] = useState<CorrectionStatus | null>(null)
  const loadStatus = useCallback(() => correction.status().then(setStatus).catch((e) => toast.error(e.message)), [])
  useEffect(() => { loadStatus() }, [loadStatus])
  if (!status) return <div className="grid min-h-[50vh] place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
  if (id) return <JobView id={id} status={status} />
  return <Overview status={status} reload={loadStatus} />
}

/* ------------------------------------------------------------------ overview: new correction + list */
function Overview({ status, reload }: { status: CorrectionStatus; reload: () => void }) {
  const [jobs, setJobs] = useState<JobSummary[] | null>(null)
  const load = useCallback(() => correction.jobs().then(setJobs).catch(() => setJobs([])), [])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!jobs?.some((j) => j.running)) return
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [jobs, load])
  return (
    <div>
      <PageHeader title="Correction assistée" subtitle="Une IA locale lit les copies ; l'application calcule la note avec la clé de chaque version ; vous confirmez."
        actions={<>{!!jobs?.length && <ScopePicker items={jobs} />}<ServerBadge status={status} onRefresh={reload} /></>} />
      <div className="grid grid-cols-1 gap-6 p-4 sm:p-6 lg:p-8 xl:grid-cols-5">
        {!status.enabled ? <SetupCard status={status} /> : <>
          <div className="space-y-6 xl:col-span-3">
            <ServerWarnings status={status} />
            <NewCorrection />
          </div>
          <div className="space-y-6 xl:col-span-2">
            <JobsCard jobs={jobs} />
            <TrainingCard status={status} />
          </div>
        </>}
      </div>
    </div>
  )
}

function ServerBadge({ status, onRefresh }: { status: CorrectionStatus; onRefresh?: () => void }) {
  if (!status.enabled) return <Badge>IA désactivée</Badge>
  return (
    <button onClick={onRefresh} title={status.error ?? status.url} className="cursor-pointer">
      <Badge tone={status.reachable ? 'success' : 'danger'} className="gap-1.5 py-1">
        <span className={cn('h-2 w-2 rounded-full', status.reachable ? 'bg-success' : 'bg-danger')} />
        {status.reachable ? `Ollama · ${status.vision_model}` : 'Ollama injoignable'}
      </Badge>
    </button>
  )
}

function ServerWarnings({ status }: { status: CorrectionStatus }) {
  if (status.reachable && !status.missing.length) return null
  return (
    <div className="flex gap-3 rounded-xl border border-warning/30 bg-warning/5 p-4 text-sm">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
      <div className="min-w-0 space-y-1.5">
        {!status.reachable && <p><strong>Le serveur Ollama ne répond pas</strong> ({status.url}). Démarrez Ollama sur votre ordinateur, puis rechargez la page.</p>}
        {status.reachable && <p><strong>Modèles à télécharger.</strong> Dans un terminal :</p>}
        {status.missing.map((m) => <code key={m} className="block rounded bg-muted px-2 py-1 font-mono text-xs">ollama pull {m}</code>)}
      </div>
    </div>
  )
}

function SetupCard({ status }: { status: CorrectionStatus }) {
  const steps = [
    <>Installez <a className="font-medium text-primary hover:underline" href="https://ollama.com/download" target="_blank" rel="noreferrer">Ollama</a> sur l'ordinateur qui a la carte graphique.</>,
    status.vision_model === status.text_model
      ? <>Téléchargez le modèle (il lit les copies et écrit les commentaires) : <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">ollama pull {status.vision_model}</code></>
      : <>Téléchargez les deux modèles : <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">ollama pull {status.vision_model}</code> et <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">ollama pull {status.text_model}</code></>,
    status.locked
      ? <>Sur un serveur, l'administrateur définit <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">EXAMGEN_OLLAMA_URL</code>.</>
      : <>Entrez l'adresse du serveur (souvent <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">http://localhost:11434</code>) dans <Link to="/settings?section=ia" className="font-medium text-primary hover:underline">Paramètres</Link>.</>,
  ]
  return (
    <Card className="xl:col-span-5">
      <CardBody className="grid gap-8 p-6 md:grid-cols-[1fr_1.2fr] md:p-8">
        <div>
          <div className="mb-4 grid h-12 w-12 place-items-center rounded-2xl bg-accent text-primary"><Bot className="h-6 w-6" /></div>
          <h2 className="text-lg font-semibold">Corrigez avec une IA qui reste chez vous</h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Déposez les copies numérisées, les PDF ou les fichiers Excel des laboratoires. Un modèle local lit les réponses finales
            et propose des commentaires selon la grille ; l'application compare chaque réponse à la clé de la bonne version.
            Rien ne quitte votre ordinateur, et vous confirmez chaque copie.
          </p>
          <div className="mt-4 rounded-lg bg-muted p-3 text-xs text-muted-foreground">
            <div className="mb-1 font-medium text-foreground">Ordinateur où tourne l'IA</div>
            Minimum : carte NVIDIA 6 Go ou Mac à puce Apple de 16 Go (qwen3.5:4b). Recommandé : 8 à 16 Go de mémoire
            graphique (qwen3.5:9b). Carte de 24 Go : qwen3.6:27b. Un portable sans carte graphique peut utiliser l'IA d'un autre PC du réseau.
          </div>
          <a href={DOCS_URL} target="_blank" rel="noreferrer" className="mt-3 inline-block text-sm font-medium text-primary hover:underline">Guide d'installation et configurations conseillées →</a>
        </div>
        <ol className="space-y-4">
          {steps.map((s, i) => (
            <li key={i} className="flex gap-3 text-sm">
              <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">{i + 1}</span>
              <span className="pt-0.5">{s}</span>
            </li>
          ))}
          {!status.locked && <li><Link to="/settings?section=ia"><Button size="sm"><SettingsIcon className="h-4 w-4" />Ouvrir les paramètres</Button></Link></li>}
        </ol>
      </CardBody>
    </Card>
  )
}

/** A lab entry of the sources: the lab and the « travail à remettre » marked, as one select value. */
const labKey = (l: { id: string; variant: string }) => `${l.id}|${l.variant}`
/** A produced exam or its reprise, as one select value. */
const examKey = (e: { course: string; folder: string; makeup: boolean }) => `${e.course}|${e.folder}|${e.makeup ? 'reprise' : ''}`
const examTarget = (v: string) => { const [course = '', folder = '', m] = v.split('|'); return { course, folder, makeup: m === 'reprise' } }
/** Points given automatically (exam: answer compared to the key; lab: proposed by the AI), or the teacher gives every point. */
function AiPointsField({ value, onChange, compact }: { value: boolean; onChange: (v: boolean) => void; compact?: boolean }) {
  return (
    <label className={cn('flex cursor-pointer items-start gap-3', compact ? 'items-center rounded-lg border px-2.5 py-1.5' : 'rounded-lg border bg-muted/30 p-3')}
      title={compact ? (value ? 'Les points sont donnés automatiquement ; vous les ajustez' : 'L’IA lit et commente seulement ; vous donnez chaque note') : undefined}>
      <Switch checked={value} onChange={onChange} aria-label="Note de l'IA" className={compact ? '' : 'mt-0.5'} />
      <span className={compact ? 'text-sm font-medium' : 'text-sm'}>
        <span className="font-medium">Note de l’IA</span>
        {!compact && <span className="block text-xs text-muted-foreground">{value
          ? 'Les points sont donnés automatiquement (réponse comparée à la clé pour un examen, points proposés par l’IA pour un laboratoire) ; vous les ajustez.'
          : 'L’IA lit les réponses et écrit les commentaires, sans donner de points. Vous donnez vous-même chaque note, en vous fiant à ce qui a été lu, à la clé et aux commentaires.'}</span>}
      </span>
    </label>
  )
}

function labTarget(key: string) {
  const i = key.indexOf('|')
  return i < 0 ? { lab: key } : { lab: key.slice(0, i), variant: key.slice(i + 1) || undefined }
}
const FILE_KIND: Record<string, string> = { pdf: 'PDF', excel: 'Excel', image: 'image', texte: 'texte' }
const fileKind = (k: string) => FILE_KIND[k] ?? k

function NewCorrection() {
  const [kind, setKind] = useState<'exam' | 'lab' | 'typed'>('exam')
  const [aiPoints, setAiPoints] = useStoredState('correction.ai_points', true)
  const [title, setTitle] = useState('')
  // where a lab or an exam graded with a barème is filed; a produced exam has its own course and session
  const [place, setPlace] = useState<Place>(() => ({ course: currentScope().course, session: currentScope().session || thisSession() }))
  const scope = useScope()
  useEffect(() => { setPlace((p) => ({ course: scope.course || p.course, session: scope.session || p.session })) }, [scope])
  // the barème being typed survives a change of page (draft kept in this browser)
  const [bareme, setBareme] = useState<EditKey>(() => { try { const d = localStorage.getItem('correction-bareme'); if (d) return JSON.parse(d) } catch { /* */ } return emptyKey() })
  useEffect(() => { try { localStorage.setItem('correction-bareme', JSON.stringify(bareme)) } catch { /* private mode */ } }, [bareme])
  const [src, setSrc] = useState<CorrectionSources | null>(null)
  const [confirmReplace, askReplace] = useConfirm()
  const [exam, setExam] = useState('')
  const [lab, setLab] = useState('')
  const [busy, setBusy] = useState(false)
  const navigate = useNavigate()
  const picker = useCopyPicker(kind === 'lab' ? 'lab' : 'exam', 'correction-phone')
  const { files, setFiles, phone, setPhone, setQrOpen, nCopies, nZips } = picker
  async function openPhone(replace?: string) {
    const { course, folder, makeup } = examTarget(exam)
    try {
      const p = await correction.phoneStart(kind === 'exam' ? { kind, course, folder, makeup, replace }
        : kind === 'typed' ? { kind: 'exam', typed_key: true, title, replace } : { kind, ...labTarget(lab), replace })
      setPhone(p); setQrOpen(true)
    } catch (e) { toast.error((e as Error).message) }
  }
  useEffect(() => { correction.sources().then((s) => { setSrc(s); 
    const e = pickInScope(s.exams), l = s.labs.find((x) => x.course === currentScope().course) ?? s.labs[0]
    setExam(e ? examKey(e) : ''); setLab(l ? labKey(l) : '')
  }).catch((e) => toast.error(e.message)) }, [])
  async function go() {
    setBusy(true)
    try {
      const { course, folder, makeup } = examTarget(exam)
      const job = await correction.create(kind === 'exam' ? { kind, course, folder, makeup, files, phone: phone?.id, ai_points: aiPoints }
        : kind === 'typed' ? { kind: 'exam', title, ...place, key: toKey(bareme), files, phone: phone?.id, ai_points: aiPoints }
        : { kind, ...labTarget(lab), session: place.session, files, phone: phone?.id, ai_points: aiPoints })
      setPhone(null)   // the server moved the phone's copies into the correction
      if (kind === 'typed') { setBareme(emptyKey()); setTitle('') }
      const z = (job as Job & { zip?: { source: string; copies: number; n_skipped: number; skipped: string[] } }).zip
      toast.success(`${job.copies.length} copie${job.copies.length > 1 ? 's' : ''} en lecture`, z ? {
        description: `${z.copies} remise${z.copies > 1 ? 's' : ''} trouvée${z.copies > 1 ? 's' : ''} dans le zip (${z.source})`
          + (z.n_skipped ? ` · ${z.n_skipped} fichier${z.n_skipped > 1 ? 's' : ''} ignoré${z.n_skipped > 1 ? 's' : ''} : ${z.skipped.slice(0, 4).join(', ')}${z.n_skipped > 4 ? '…' : ''}` : ''),
      } : undefined)
      navigate(`/correction/${job.id}`)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const examOptions = [...(src?.exams ?? [])].sort(byPlace).map((e) => ({ value: examKey(e), group: sessionName(e.session) || 'Sans session', label: `${e.course} · ${e.folder.replace(/_/g, ' ')}${e.makeup ? ' · Reprise' : ''}${e.n_versions ? ` · ${e.n_versions} version${e.n_versions > 1 ? 's' : ''}` : ''}` }))
  const hasMakeup = (src?.exams ?? []).some((e) => e.makeup && examKey({ ...e, makeup: false }) === exam)
  const labOptions = [...(src?.labs ?? [])].sort(byPlace).map((l) => ({ value: labKey(l), label: `${l.course} · ${l.number ? `Labo ${l.number} · ` : ''}${l.title}${l.variant ? ` · ${l.variant}` : ''} (/${pts(l.grid_total)})` }))
  const chosenLab = (src?.labs ?? []).find((l) => labKey(l) === lab)
  const total = keyTotal(bareme)
  const target = kind === 'exam' ? exam : kind === 'typed' ? (total > 0 ? 'bareme' : '') : lab
  return (
    <Card>
      <CardHeader title="Nouvelle correction" description={kind === 'typed' ? 'Un examen qui n’a pas été produit ici : entrez le barème, puis déposez les copies (un fichier par étudiant).' : 'Un fichier par étudiant, ou le zip des travaux remis exporté de Moodle ou d’Omnivox. Pour un laboratoire, un PDF et un Excel du même nom forment une seule copie.'} />
      <CardBody className="space-y-5">
        <Segmented value={kind} onChange={(v) => { setKind(v); setFiles([]) }} aria-label="Type de correction"
          options={[{ value: 'exam', label: <span className="flex items-center gap-1.5"><ScanLine className="h-4 w-4" />Examen produit</span> },
                    { value: 'typed', label: <span className="flex items-center gap-1.5"><ListChecks className="h-4 w-4" />Examen avec un barème</span> },
                    { value: 'lab', label: <span className="flex items-center gap-1.5"><FlaskConical className="h-4 w-4" />Rapport de laboratoire</span> }]} />
        {kind === 'typed'
          ? <div className="space-y-4">
              <Field label="Titre de la correction"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="ex. Mini-test 2 · Ondes" /></Field>
              <PlaceFields value={place} onChange={setPlace} />
              <div className="space-y-1.5">
                <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Barème</div>
                <p className="text-xs text-muted-foreground">L’IA lit les réponses finales sans voir ce barème. Une valeur numérique est comparée à la réponse de l’étudiant (tolérance des paramètres) ; un critère vous est présenté pour corriger à la main. Vous pourrez modifier le barème après la lecture.</p>
              </div>
              <BaremeFromExam onDraft={async (d) => {
                const typed = bareme.questions.length > 1 || bareme.questions.some((q) => q.title || q.parts.some((p) => p.label || String(p.value ?? '') || p.criteria))
                if (typed && !(await askReplace({ title: 'Remplacer le barème entré ?', description: 'Le barème par défaut lu dans l’examen remplace celui que vous avez commencé.', confirmLabel: 'Remplacer', danger: false }))) return
                setBareme(toEdit(d.key))
              }} />
              {confirmReplace}
              <BaremeEditor value={bareme} onChange={setBareme} />
            </div>
          : kind === 'exam'
          ? <Field label="Examen produit" hint={src && !src.exams.length ? 'Aucun examen produit : générez-en un d’abord, la clé de chaque version vient de là.' : examTarget(exam).makeup ? 'Toutes les copies sont corrigées avec le corrigé de la reprise.' : hasMakeup ? 'La clé de chaque version vient de cet examen. Une copie de la reprise est reconnue aussi, et corrigée avec son propre corrigé.' : 'La clé de correction de chaque version vient de cet examen.'}>
              <Select value={exam} onChange={setExam} options={examOptions} placeholder="Choisir un examen" />
            </Field>
          : <div className="space-y-4"><Field label="Laboratoire et travail à remettre" hint={src && !src.labs.length ? 'Aucun laboratoire avec une grille d’évaluation : ajoutez une grille dans Laboratoires.'
              : `Les points et les commentaires suivent la grille de ce travail à remettre${chosenLab && !chosenLab.own_grid && chosenLab.variant ? ' (grille générale du labo)' : ''}${chosenLab?.files.length ? ` · fichiers attendus : ${chosenLab.files.map(fileKind).join(', ')}` : ''}.`}>
              <Select value={lab} onChange={setLab} options={labOptions} placeholder="Choisir un laboratoire" />
            </Field>
            <PlaceFields value={place} onChange={setPlace} noCourse /></div>}
        <CopyPicker picker={picker} onOpenPhone={openPhone} disabled={!target} />
        <AiPointsField value={aiPoints} onChange={setAiPoints} />
        <div className="flex items-center justify-between gap-3 border-t pt-4">
          <p className="text-xs text-muted-foreground">Les copies restent dans votre bibliothèque (dossier .correction), jamais dans Git.</p>
          <Button onClick={go} disabled={busy || (!nCopies && !nZips) || !target}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Bot className="h-4 w-4" />}Lancer la lecture
          </Button>
        </div>
      </CardBody>
    </Card>
  )
}

function Progress({ done, total, confirmed, className }: { done: number; total: number; confirmed: number; className?: string }) {
  const pc = (x: number) => (total ? (100 * x) / total : 0)
  return (
    <div className={cn('relative h-1.5 overflow-hidden rounded-full bg-muted', className)} role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}>
      <div className="absolute inset-y-0 left-0 rounded-full bg-primary/35 transition-all" style={{ width: `${pc(done)}%` }} />
      <div className="absolute inset-y-0 left-0 rounded-full bg-success transition-all" style={{ width: `${pc(confirmed)}%` }} />
    </div>
  )
}

function JobsCard({ jobs }: { jobs: JobSummary[] | null }) {
  const scope = useScope()
  const shown = (jobs ?? []).filter((j) => inScope(j, scope))
  return (
    <Card>
      <CardHeader title="Corrections" />
      <CardBody className="space-y-2">
        {jobs === null && <Loader2 className="mx-auto h-4 w-4 animate-spin text-muted-foreground" />}
        {jobs?.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground">Aucune correction pour l'instant.</p>}
        {!!jobs?.length && !shown.length && <ScopeEmpty what="Aucune correction" hidden={jobs.length} />}
        <PlaceGroups id="corrections" dense items={shown} noun={(n) => `${n} correction${n > 1 ? 's' : ''}`} render={(list) => <div className="space-y-2">{list.map((j) => (
          <Link key={j.id} to={`/correction/${j.id}`} className="block rounded-lg border p-3 transition-colors hover:bg-muted">
            <div className="flex items-center gap-2">
              {j.kind === 'exam' ? <ScanLine className="h-4 w-4 shrink-0 text-primary" /> : <FlaskConical className="h-4 w-4 shrink-0 text-primary" />}
              <span className="min-w-0 flex-1 truncate text-sm font-medium">{j.title}</span>
              {j.running && <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />}
            </div>
            <Progress className="mt-2.5" done={j.n_done} total={j.n_copies} confirmed={j.n_confirmed} />
            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
              <span>{j.n_done}/{j.n_copies} lues</span>
              <span>{j.n_confirmed} confirmée{j.n_confirmed > 1 ? 's' : ''}</span>
              {!!j.n_pending && !j.running && <span className="font-medium text-primary">{j.n_pending} à corriger</span>}
              {!!j.n_flags && <span className="text-warning">{j.n_flags} à vérifier</span>}
              {!!j.n_errors && <span className="text-danger">{j.n_errors} erreur{j.n_errors > 1 ? 's' : ''}</span>}
              <span className="ml-auto">{stampFmt.format(new Date(j.created_at))}</span>
            </div>
          </Link>
        ))}</div>} />
      </CardBody>
    </Card>
  )
}

function TrainingCard({ status }: { status: CorrectionStatus }) {
  const t = status.training
  return (
    <Card>
      <CardHeader title="Ce que l'IA apprend de vous" description="Chaque copie confirmée devient un exemple pour ajuster les modèles plus tard (fine-tuning LoRA)." />
      <CardBody className="grid grid-cols-2 gap-3">
        <div className="rounded-lg bg-muted p-3"><div className="text-2xl font-semibold tabular-nums">{t.exam_reads}</div><div className="text-xs text-muted-foreground">copies d'examen lues et corrigées</div></div>
        <div className="rounded-lg bg-muted p-3"><div className="text-2xl font-semibold tabular-nums">{t.lab_feedback}</div><div className="text-xs text-muted-foreground">rapports commentés</div></div>
        <p className="col-span-2 break-all font-mono text-[11px] text-muted-foreground">{t.folder}</p>
      </CardBody>
    </Card>
  )
}

/* ------------------------------------------------------------------ one correction: copies + review */
function statusIcon(c: Copy) {
  if (c.confirmed) return <CheckCircle2 className="h-4 w-4 text-success" aria-label="Confirmée" />
  if (c.status === 'error') return <XCircle className="h-4 w-4 text-danger" aria-label="Erreur" />
  if (c.status === 'running') return <Loader2 className="h-4 w-4 animate-spin text-primary" aria-label="Lecture" />
  if (c.status === 'done') return (c.result?.flags || c.unread_pages?.length ? <AlertTriangle className="h-4 w-4 text-warning" aria-label="À vérifier" /> : <Check className="h-4 w-4 text-primary" aria-label="Lue" />)
  return <CircleDashed className="h-4 w-4 text-muted-foreground" aria-label="En attente" />
}

function JobView({ id, status }: { id: string; status: CorrectionStatus }) {
  const [job, setJob] = useState<Job | null>(null)
  const [sel, setSel] = useState<string>('')
  const [confirmDialog, ask] = useConfirm()
  const [keyDialog, setKeyDialog] = useState(false)
  const [placeDialog, setPlaceDialog] = useState(false)
  const [addDialog, setAddDialog] = useState(false)
  const [download, setDownload] = useState(false)
  const navigate = useNavigate()
  // a recording ends when it ends: its copy may no longer be the one on screen
  useEffect(() => onVoiceSaved((jobId, c) => setJob((j) => (j?.id === jobId ? { ...j, copies: j.copies.map((x) => (x.id === c.id ? c : x)) } : j))), [])
  const load = useCallback(() => correction.job(id).then((j) => { setJob(j); setSel((s) => s || (j.copies.find((c) => c.status === 'done' && !c.confirmed) ?? j.copies[0])?.id || '') })
    .catch((e) => { toast.error(e.message); navigate('/correction') }), [id, navigate])
  useEffect(() => { load() }, [load])
  const busy = !!job && (job.running || job.copies.some((c) => c.status === 'queued' || c.status === 'running'))
  useEffect(() => {
    if (!busy) return
    const t = setInterval(load, 2000)
    return () => clearInterval(t)
  }, [busy, load])
  if (!job) return <div className="grid min-h-[50vh] place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
  const copy = job.copies.find((c) => c.id === sel)
  const replace = (c: Copy) => setJob((j) => j && { ...j, copies: j.copies.map((x) => (x.id === c.id ? c : x)) })
  function next(after: string) {
    const i = job!.copies.findIndex((c) => c.id === after)
    const rest = [...job!.copies.slice(i + 1), ...job!.copies.slice(0, i)]
    const n = rest.find((c) => c.status === 'done' && !c.confirmed)
    if (n) setSel(n.id)
    else toast.success('Toutes les copies lues sont confirmées')
  }
  async function rerun(copies?: string[]) {
    try { setJob(await correction.run(job!.id, copies)) } catch (e) { toast.error((e as Error).message) }
  }
  /** The copies handed in by the students wait here until the teacher starts: a copy that is read can no longer be replaced. */
  async function start(manual: boolean, copies?: string[]) {
    if (job!.remise_due && new Date(job!.remise_due) > new Date() && !(await ask({ title: 'Commencer avant la date de remise ?', danger: false, confirmLabel: 'Commencer',
      description: `La remise est ouverte jusqu’au ${dueText(job!.remise_due)}. Un étudiant dont la copie est commencée ne peut plus la remplacer.` }))) return
    try { setJob(await (manual ? correction.runManual : correction.run)(job!.id, copies)) } catch (e) { toast.error((e as Error).message) }
  }
  async function remove() {
    if (!(await ask({ title: 'Supprimer cette correction ?', description: 'Les copies déposées, les images et les notes vont dans la corbeille, d’où vous pouvez les remettre. Les copies déjà confirmées restent comme exemples d’entraînement (dossier .correction/training).' }))) return
    const id = job!.id
    try { const r = await correction.remove(id); deletedToast('Correction supprimée', r.trash_id, () => navigate(`/correction/${id}`)); navigate('/correction') } catch (e) { toast.error((e as Error).message) }
  }
  const avg = (() => {
    const done = job.copies.filter((c) => c.result)
    if (!done.length) return null
    return done.reduce((s, c) => s + (c.result!.max ? c.result!.total / c.result!.max : 0), 0) / done.length
  })()
  const nErr = job.copies.filter((c) => c.status === 'error').length
  return (
    <div className="flex h-full flex-col">
      {confirmDialog}
      <PageHeader title={job.title}
        subtitle={<span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Link to="/correction" className="inline-flex items-center gap-1 text-primary hover:underline"><ArrowLeft className="h-3.5 w-3.5" />Corrections</Link>
          {job.kind === 'exam' && !job.typed_key ? <span>{[job.course, sessionName(job.session)].filter(Boolean).join(' · ')}</span>
            : <button onClick={() => setPlaceDialog(true)} title="Changer le cours ou la session" className="inline-flex cursor-pointer items-center gap-1 hover:text-foreground hover:underline">{[job.course || 'Sans cours', sessionName(job.session)].join(' · ')}<Pencil className="h-3 w-3" aria-hidden /></button>}
          <span>{job.n_done}/{job.n_copies} lues · {job.n_confirmed} confirmée{job.n_confirmed > 1 ? "s" : ""}{job.n_flags ? ` · ${job.n_flags} à vérifier` : ''}</span>
          {avg !== null && <span>Moyenne {(Math.round(avg * 1000) / 10).toLocaleString("fr-CA")} %</span>}
        </span>}
        actions={<>
          <ServerBadge status={status} />
          {<AiPointsField compact value={job.ai_points !== false} onChange={async (v) => {
            try { setJob(await correction.options(job.id, { ai_points: v })); toast.success(v ? 'Les points automatiques sont remis là où vous n’avez rien noté' : 'Points automatiques retirés : la lecture et les commentaires restent, à vous de noter') }
            catch (e) { toast.error((e as Error).message) }
          }} />}
          {!!nErr && !busy && <Button variant="outline" size="sm" onClick={() => rerun()}><RotateCcw className="h-4 w-4" />Relire {nErr} copie{nErr > 1 ? 's' : ''} en erreur</Button>}
          {job.typed_key && <Button variant="outline" size="sm" onClick={() => setKeyDialog(true)} disabled={busy} title={busy ? 'Attendez la fin de la lecture' : undefined}><Pencil className="h-4 w-4" />Barème</Button>}
          <Button variant="outline" size="sm" onClick={() => setAddDialog(true)} disabled={!status.enabled || !!job.key_error}
            title="Un étudiant oublié, ou qui a fait l’examen plus tard : les copies déjà corrigées ne changent pas"><FilePlus2 className="h-4 w-4" />Ajouter des copies</Button>
          {job.copies.some((c) => c.result) && <Button variant="outline" size="sm" onClick={() => setDownload(true)}><FileArchive className="h-4 w-4" />Copies corrigées</Button>}
          <a href={gradesUrl(job.id)}><Button variant="outline" size="sm"><Download className="h-4 w-4" />Notes (CSV)</Button></a>
          <Button variant="ghost" size="icon" onClick={remove} aria-label="Supprimer la correction" title="Supprimer"><Trash2 className="h-4 w-4" /></Button>
        </>} />
      <PlaceDialog open={placeDialog} onOpenChange={setPlaceDialog} job={job} onSaved={setJob} />
      {job.typed_key && <KeyDialog open={keyDialog} onOpenChange={setKeyDialog} job={job} onSaved={setJob} />}
      <AddCopiesDialog open={addDialog} onOpenChange={setAddDialog} job={job} onAdded={setJob} />
      <DownloadDialog open={download} onOpenChange={setDownload} job={job} />
      {job.key_error && <div className="mx-4 mt-4 rounded-lg bg-danger/10 p-3 text-sm text-danger sm:mx-6 lg:mx-8">{job.key_error}</div>}
      {job.error && <div className="mx-4 mt-4 rounded-lg bg-warning/10 p-3 text-sm text-warning sm:mx-6 lg:mx-8">{job.error}</div>}
      {!!job.n_pending && !busy && !job.key_error && (
        <div className="mx-4 mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-primary/30 bg-accent px-4 py-3 text-sm sm:mx-6 lg:mx-8">
          <Inbox className="h-5 w-5 shrink-0 text-primary" aria-hidden />
          <span className="min-w-48 flex-1"><strong className="font-semibold">{job.n_pending} copie{job.n_pending > 1 ? 's' : ''} {job.remise ? `déposée${job.n_pending > 1 ? 's' : ''} par vos étudiants` : 'en attente'}</strong>, à corriger.</span>
          <span className="flex flex-wrap gap-2">
            {status.enabled && <Button size="sm" onClick={() => void start(false)}><Bot className="h-4 w-4" />Lire avec l’IA</Button>}
            <Button size="sm" variant={status.enabled ? 'outline' : 'default'} onClick={() => void start(true)} title="Ouvrir les copies sans lecture par l’IA ; vous donnez chaque note"><Pencil className="h-4 w-4" />Corriger moi-même</Button>
          </span>
        </div>
      )}
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 p-4 sm:p-6 lg:grid-cols-[15rem_1fr] lg:p-8">
        <Card className="flex max-h-[70vh] flex-col lg:max-h-none">
          <div className="border-b px-3 py-2.5"><Progress done={job.n_done} total={job.n_copies} confirmed={job.n_confirmed} /></div>
          <ul className="min-h-0 flex-1 overflow-auto p-1.5" aria-label="Copies">
            {job.copies.map((c) => (
              <li key={c.id}>
                <button onClick={() => setSel(c.id)} aria-current={c.id === sel}
                  className={cn('flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors cursor-pointer', c.id === sel ? 'bg-accent' : 'hover:bg-muted')}>
                  {statusIcon(c)}
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1 truncate text-sm font-medium">{c.members?.length ? <Users className="h-3.5 w-3.5 shrink-0 text-primary" aria-label="Équipe" /> : null}<span className="truncate">{c.student || 'Sans nom'}</span></span>
                    {!!c.members?.length && <span className="block truncate text-[11px] text-muted-foreground" title={c.members.join(', ')}>{c.members.join(' · ')}</span>}
                    <span className="block truncate text-[11px] text-muted-foreground">{c.version && !job.typed_key ? `${versionName(c.version, true)} · ` : ''}{c.files.join(' + ')}</span>
                    {c.deposit && <span className={cn('block truncate text-[11px]', c.deposit.late || c.deposit.missing.length ? 'text-warning' : 'text-muted-foreground')}>Déposée {stampFmt.format(new Date(c.deposit.at))}{c.deposit.late ? ' · en retard' : ''}{c.deposit.missing.length ? ` · manque ${c.deposit.missing.join(', ')}` : ''}</span>}
                    {c.added_at && <span className="block truncate text-[11px] text-muted-foreground">Ajoutée le {dayFmt.format(new Date(c.added_at))}</span>}
                  </span>
                  {c.result && <span className="shrink-0 text-xs font-semibold tabular-nums">{pts(c.result.total)}<span className="font-normal text-muted-foreground">/{pts(c.result.max)}</span></span>}
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <div className="min-w-0">
          {!copy ? null
            : copy.status !== 'done'
              ? <CopyPending copy={copy} job={job.id} onRetry={() => rerun([copy.id])} />
              : job.kind === 'exam'
                ? <ExamReview key={copy.id} job={job} copy={copy} onChange={replace} onNext={() => next(copy.id)} onRerun={() => rerun([copy.id])} />
                : <LabReview key={copy.id} job={job} copy={copy} onChange={replace} onNext={() => next(copy.id)} onRerun={() => rerun([copy.id])} />}
        </div>
      </div>
    </div>
  )
}

/* the corrected copies of the group, to hand back: one PDF per copy in a ZIP */
function DownloadDialog({ open, onOpenChange, job }: { open: boolean; onOpenChange: (v: boolean) => void; job: Job }) {
  const read = job.copies.filter((c) => c.result).length
  const confirmed = job.copies.filter((c) => c.result && c.confirmed).length
  const choice = (label: string, n: number, only: boolean, main: boolean) => (
    <a href={correctedZipUrl(job.id, only)} onClick={() => onOpenChange(false)}>
      <Button variant={main ? 'default' : 'outline'} className="w-full justify-between"><span className="flex items-center gap-2"><Download className="h-4 w-4" />{label}</span><span className="tabular-nums">{n}</span></Button>
    </a>
  )
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Télécharger les copies corrigées"
      description="Un ZIP avec un PDF par copie : la note, les points et les commentaires, puis les pages avec ce que vous y avez écrit. Les commentaires audio sont à côté, en MP3, et les notes en CSV.">
      <div className="grid gap-2">
        {confirmed > 0 && choice(confirmed === read ? 'Toutes les copies' : 'Copies confirmées', confirmed, confirmed < read, true)}
        {confirmed < read && choice('Toutes les copies lues', read, false, !confirmed)}
        {confirmed < read && <p className="text-xs text-muted-foreground">Une copie que vous n’avez pas confirmée porte la mention « Correction provisoire ».</p>}
      </div>
    </Dialog>
  )
}

function KeyDialog({ open, onOpenChange, job, onSaved }: { open: boolean; onOpenChange: (v: boolean) => void; job: Job; onSaved: (j: Job) => void }) {
  const [draft, setDraft] = useState<EditKey>(() => toEdit(job.key))
  const [title, setTitle] = useState(job.title)
  const [saving, setSaving] = useState(false)
  useEffect(() => { if (open) { setDraft(toEdit(job.key)); setTitle(job.title) } }, [open, job.key, job.title])
  async function save() {
    setSaving(true)
    try {
      const j = await correction.setKey(job.id, toKey(draft), title)
      onSaved(j); onOpenChange(false)
      toast.success('Barème enregistré : les copies sont recalculées')
    } catch (e) { toast.error((e as Error).message) } finally { setSaving(false) }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} className="max-w-3xl" title="Modifier le barème"
      description="Les copies déjà lues sont recalculées avec le nouveau barème, sans nouvelle lecture. Les points que vous avez changés à la main sont gardés.">
      <div className="space-y-4">
        <Field label="Titre"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
        <BaremeEditor value={draft} onChange={setDraft} />
        <div className="flex justify-end gap-2 border-t pt-4">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button onClick={save} disabled={saving}>{saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}Enregistrer et recalculer</Button>
        </div>
      </div>
    </Dialog>
  )
}

/** Late copies: a forgotten one, or an exam written at a later date. They are read with this correction's key or grid. */
function AddCopiesDialog({ open, onOpenChange, job, onAdded }: { open: boolean; onOpenChange: (v: boolean) => void; job: Job; onAdded: (j: Job) => void }) {
  const picker = useCopyPicker(job.kind, `correction-phone-${job.id}`)
  const { files, setFiles, phone, setPhone, setQrOpen, nCopies, nZips } = picker
  const [busy, setBusy] = useState(false)
  async function openPhone(replace?: string) {
    try {
      const p = await correction.phoneStart(job.kind === 'lab' ? { kind: 'lab', lab: job.lab, variant: job.variant || undefined, replace }
        : job.typed_key ? { kind: 'exam', typed_key: true, title: job.title, replace } : { kind: 'exam', course: job.course, folder: job.folder, makeup: job.makeup, replace })
      setPhone(p); setQrOpen(true)
    } catch (e) { toast.error((e as Error).message) }
  }
  async function add() {
    setBusy(true)
    try {
      const { added, ...j } = await correction.addCopies(job.id, files, phone?.id)
      setPhone(null); setFiles([])
      onAdded(j); onOpenChange(false)
      const n = added.ids.length
      toast.success(`${n} copie${n > 1 ? 's' : ''} ajoutée${n > 1 ? 's' : ''}, en lecture`, added.n_known ? {
        description: `Déjà dans cette correction, laissée${added.n_known > 1 ? 's' : ''} telle${added.n_known > 1 ? 's' : ''} quelle${added.n_known > 1 ? 's' : ''} : ${added.known.slice(0, 5).join(', ')}${added.n_known > 5 ? '…' : ''}`,
      } : undefined)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} className="max-w-2xl" title="Ajouter des copies"
      description={`Un étudiant oublié, ou qui a fait ${job.kind === 'lab' ? 'le travail' : 'l’examen'} plus tard. Les nouvelles copies sont lues avec ${job.kind === 'lab' ? 'la même grille' : 'la même clé'} ; les copies déjà corrigées, leurs points et leurs commentaires ne changent pas.`}>
      <div className="space-y-4">
        <CopyPicker picker={picker} onOpenPhone={openPhone} />
        <div className="flex justify-end gap-2 border-t pt-4">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button onClick={add} disabled={busy || (!nCopies && !nZips)}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <FilePlus2 className="h-4 w-4" />}Ajouter et lire</Button>
        </div>
      </div>
    </Dialog>
  )
}

function CopyPending({ copy, job, onRetry }: { copy: Copy; job: string; onRetry: () => void }) {
  return (
    <Card>
      <CardBody className="flex flex-col items-center gap-3 py-16 text-center">
        {copy.status === 'error'
          ? <><XCircle className="h-8 w-8 text-danger" /><div className="font-medium">Lecture impossible</div>
              <p className="max-w-md text-sm text-muted-foreground">{copy.error}</p>
              <Button variant="outline" size="sm" onClick={onRetry}><RotateCcw className="h-4 w-4" />Relire</Button></>
          : copy.status === 'pending' ? <><Inbox className="h-8 w-8 text-primary" /><div className="font-medium">{copy.student || 'Copie'} : pas encore corrigée</div>
              <div className="flex flex-wrap justify-center gap-2">{copy.files.map((f) => <a key={f} href={pageUrl(job, f)} target="_blank" rel="noreferrer" className="rounded-lg border px-3 py-1.5 text-sm hover:bg-muted">{f}</a>)}</div></>
          : <><Loader2 className={cn('h-8 w-8 text-primary', copy.status === 'running' && 'animate-spin')} />
              <div className="font-medium">{copy.status === 'running' ? 'Lecture en cours…' : 'En attente'}</div>
              <p className="text-sm text-muted-foreground">{copy.files.join(' + ')}</p></>}
      </CardBody>
    </Card>
  )
}

/* the copy and the grading: side by side, or the copy in full width with the comments in its margin */
function useCopyView(save: (p: Record<string, unknown>) => unknown) {
  const [active, setActive] = useState<string | null>(null)
  const [placing, setPlacing] = useState<string | null>(null)
  const [layout, setLayout] = useStoredState<'side' | 'copy'>('correction.layout', 'side')
  const onPlace = useCallback((key: string, a: Anchor | null) => { save({ anchors: { [key]: a } }) }, [save])
  const focus = useCallback((k: string) => { setActive(k) }, [])
  return { active, setActive, placing, setPlacing, onPlace, layout, setLayout, focus }
}

/** The comments typed anywhere on the copy, as the viewer pins them. A new one is saved once it has a text. */
function useFreeNotes(job: Job, copy: Copy, save: (p: Record<string, unknown>) => Promise<Copy | undefined>, view: ReturnType<typeof useCopyView>, onChange: (c: Copy) => void) {
  const [draft, setDraft] = useState<{ id: string; anchor: Anchor } | null>(null)
  const rec = useRecorder()
  const recording = rec.target?.job === job.id && rec.target.copy === copy.id ? rec.target.key : ''
  const saved = copy.notes ?? []
  const isDraft = (id: string) => draft?.id === id && !saved.some((n) => n.id === id)     // a recording saves it too
  const all = draft && isDraft(draft.id) ? [...saved, { ...draft, text: '' }] : saved
  const commit = async (id: string, text: string) => {
    if (draft && isDraft(id)) { if (text.trim() && await save({ note: { id, text, anchor: draft.anchor } })) setDraft(null) }
    else await save({ note: { id, text } })
  }
  const notes: CopyNote[] = all.map((n, i) => ({
    key: `n:${n.id}`, label: `C${i + 1}`, title: 'Commentaire', score: '', tone: 'note', text: n.text, anchor: n.anchor, moved: false, voice: playerOf(job, copy, `n:${n.id}`),
    editor: <>
      <NoteComment value={n.text} label={`commentaire ${i + 1}`} onCommit={(t) => { void commit(n.id, t) }} />
      <VoiceComment job={job} copy={copy} commentKey={`n:${n.id}`} label={`Commentaire C${i + 1}`} anchor={n.anchor} onChange={onChange} />
      <button className="flex cursor-pointer items-center gap-1 text-[11px] text-danger hover:underline" onMouseDown={(e) => e.preventDefault()}
        onClick={() => { view.setActive(null); if (recording === `n:${n.id}`) cancelRecording(); if (isDraft(n.id)) setDraft(null); else void save({ note: { id: n.id, remove: true } }) }}><Trash2 className="h-3 w-3" />Supprimer</button>
    </>,
  }))
  const onNewNote = (anchor: Anchor) => { const id = newId(); setDraft({ id, anchor }); view.setActive(`n:${id}`) }
  const onPlace = (key: string, a: Anchor | null) => {
    if (!key.startsWith('n:')) { view.onPlace(key, a); return }
    const id = key.slice(2)
    if (isDraft(id)) { if (a) setDraft({ id, anchor: a }) } else void save({ note: { id, anchor: a } })
  }
  // a new comment left empty goes away, unless it is being recorded
  const { active } = view
  useEffect(() => { if (draft && active !== `n:${draft.id}` && recording !== `n:${draft.id}`) setDraft(null) }, [active, recording]) // eslint-disable-line react-hooks/exhaustive-deps
  return { notes, onNewNote, onPlace }
}

const playerOf = (job: Job, copy: Copy, key: string) => copy.audio?.[key] && <VoicePlayer src={voiceUrl(job.id, copy.audio[key].file)} seconds={copy.audio[key].seconds} />

/** « Commentaires de l'IA » of an exam copy: asked in the background, the copy comes back with them. */
function useAiComments(job: Job, copy: Copy, onChange: (c: Copy) => void) {
  const [busy, setBusy] = useState(false)
  async function ask() {
    setBusy(true)
    try {
      const { job: id } = await correction.aiComments(job.id, copy.id)
      for (;;) {
        await new Promise((r) => setTimeout(r, 1500))
        const st = await correction.commentStatus(id)
        if (st.status === 'error') throw new Error(st.error)
        if (st.status === 'done' && st.result) {
          onChange(st.result)
          const n = st.result.result?.questions?.flatMap((q) => q.parts).filter((p) => p.comment_auto).length ?? 0
          toast.success(n ? `${n} commentaire${n > 1 ? 's' : ''} de l’IA sur cette copie` : 'L’IA n’a rien à commenter sur cette copie')
          return
        }
      }
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  return { busy, ask }
}

function ReviewLayout({ view, viewer, panel }: { view: ReturnType<typeof useCopyView>; viewer: (toolbar: React.ReactNode, wide: boolean) => React.ReactNode; panel: React.ReactNode }) {
  const wide = view.layout === 'copy'
  const toggle = (
    <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => view.setLayout(wide ? 'side' : 'copy')}
      title={wide ? 'La copie à gauche, la correction à droite' : 'La copie en pleine largeur, les commentaires dans sa marge'}>
      {wide ? <Columns2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}{wide ? 'Côte à côte' : 'Copie en grand'}
    </Button>
  )
  return (
    <div className={cn('grid gap-4', !wide && 'xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]')}>
      {viewer(toggle, wide)}
      {panel}
    </div>
  )
}

/** Where a comment is on the copy, in the grading panel: a click shows it there; the pin icon places it. */
function AnchorChip({ anchor, moved, onShow, onPlace }: { anchor: Anchor | null | undefined; moved?: boolean; onShow: () => void; onPlace: () => void }) {
  const label = anchorLabel(anchor)
  return label
    ? <button type="button" onClick={onShow} title={`Voir sur la copie${moved ? ' (placé par vous)' : ''}`}
        className="inline-flex cursor-pointer items-center gap-0.5 rounded-full border px-1.5 py-px text-[10px] font-medium text-muted-foreground hover:border-primary hover:text-primary">
        <MapPin className="h-2.5 w-2.5" />{label}
      </button>
    : <button type="button" onClick={onPlace} title="Placer ce commentaire sur la copie"
        className="inline-flex cursor-pointer items-center gap-0.5 rounded-full border border-dashed px-1.5 py-px text-[10px] text-muted-foreground hover:border-primary hover:text-primary">
        <MapPin className="h-2.5 w-2.5" />Placer
      </button>
}

function tone(points: number, max: number): CopyNote['tone'] {
  return points >= max ? 'ok' : points > 0 ? 'partial' : 'wrong'
}

function ScoreChip({ copy, saving, onConfirm }: { copy: Copy; saving: boolean; onConfirm: () => void }) {
  return (
    <span className="mr-1 flex items-center gap-2 border-r pr-2">
      <span className="text-sm font-semibold tabular-nums text-foreground">{pts(copy.result?.total ?? 0)}<span className="font-normal text-muted-foreground">/{pts(copy.result?.max ?? 0)}</span></span>
      <Button size="sm" className="h-7 px-2 text-xs" onClick={onConfirm} disabled={saving} variant={copy.confirmed ? 'outline' : 'default'}>
        {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}{copy.confirmed ? 'Suivante' : 'Confirmer'}
      </Button>
    </span>
  )
}

/** The comment of a criterion, edited in its bubble on the copy. */
function NoteComment({ value, label, autoFocus = true, onCommit }: { value: string; label: string; autoFocus?: boolean; onCommit: (t: string) => void }) {
  const [txt, setTxt] = useState(value)
  useEffect(() => setTxt(value), [value])
  return <Textarea aria-label={`Commentaire : ${label}`} autoFocus={autoFocus} className="min-h-[72px] text-xs" value={txt} onChange={(e) => setTxt(e.target.value)} onBlur={() => txt !== value && onCommit(txt)} />
}

function Confidence({ value, flagged }: { value: number; flagged: boolean }) {
  const tone = flagged ? 'warning' : value >= 0.9 ? 'success' : 'default'
  return <Badge tone={tone} className="px-1.5 py-0 text-[10px] tabular-nums" title="Certitude de la lecture par l'IA">lu à {Math.round(value * 100)} %</Badge>
}

function PointsInput({ value, max, auto, onCommit, blank, resetTitle }: { value: number; max: number; auto: number; onCommit: (v: number | null) => void; blank?: boolean; resetTitle?: string }) {
  const [txt, setTxt] = useState(blank ? '' : pts(value))
  useEffect(() => setTxt(blank ? '' : pts(value)), [value, blank])
  return (
    <span className="flex items-center gap-1 whitespace-nowrap">
      <Input aria-label="Points" inputMode="decimal" className={cn('h-8 w-14 px-2 text-right tabular-nums', blank ? 'border-dashed border-warning' : value !== auto && 'border-primary')} value={txt}
        onChange={(e) => setTxt(e.target.value)}
        placeholder={blank ? '—' : undefined}
        onBlur={() => {
          if (blank && !txt.trim()) return
          const v = Number(txt.replace(',', '.'))
          if (!txt.trim() || !Number.isFinite(v)) { setTxt(blank ? '' : pts(value)); return }
          if (blank || v !== value) onCommit(Math.min(max, Math.max(0, v)))
        }} />
      <span className="text-xs text-muted-foreground">/{pts(max)}</span>
      {!blank && value !== auto && <button title={resetTitle ?? `Revenir aux points calculés (${pts(auto)})`} aria-label={resetTitle ?? 'Revenir aux points calculés'} onClick={() => onCommit(null)} className="cursor-pointer text-muted-foreground hover:text-foreground"><RotateCcw className="h-3 w-3" /></button>}
    </span>
  )
}

function ReviewFooter({ job, copy, saving, onConfirm, onRerun, children }: { job: Job; children?: React.ReactNode; copy: Copy; saving: boolean; onConfirm: () => void; onRerun: () => void }) {
  return (
    <div className="bottom-0 z-10 -mx-px flex sm:sticky flex-wrap items-center justify-between gap-3 rounded-b-xl border-t bg-card/95 px-4 py-3 backdrop-blur sm:px-5">
      <div className="flex flex-wrap items-center gap-1">
        <Button variant="ghost" size="sm" onClick={onRerun} title="Faire relire cette copie par l'IA"><Bot className="h-4 w-4" />Relire avec l'IA</Button>
        {children}
        {Object.keys(copy.audio ?? {}).length > 0
          ? <a href={correctedWithVoiceUrl(job.id, copy.id)}><Button variant="ghost" size="sm" title="Un ZIP : la copie corrigée en PDF et les commentaires audio en MP3"><FileArchive className="h-4 w-4" />Copie corrigée (PDF et audio)</Button></a>
          : <a href={correctedUrl(job.id, copy.id)}><Button variant="ghost" size="sm" title="La copie corrigée : note, commentaires et ce que vous avez écrit dessus"><Download className="h-4 w-4" />Copie corrigée (PDF)</Button></a>}
      </div>
      <div className="flex items-center gap-3">
        {copy.model && <span className="hidden items-center gap-1 text-[11px] text-muted-foreground sm:flex"><Cpu className="h-3 w-3" />{copy.model}</span>}
        <Button onClick={onConfirm} disabled={saving} variant={copy.confirmed ? 'outline' : 'default'}>
          {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}{copy.confirmed ? 'Confirmée · suivante' : 'Confirmer et suivante'}
        </Button>
      </div>
    </div>
  )
}

function ScoreHeader({ copy, children }: { copy: Copy; children: React.ReactNode }) {
  const r = copy.result!
  const pc = r.max ? Math.round((1000 * r.total) / r.max) / 10 : 0
  return (
    <div className="flex flex-wrap items-end gap-4 border-b px-4 py-4 sm:px-5">
      <div className="grid min-w-0 flex-1 gap-3 sm:grid-cols-2">{children}</div>
      <div className="text-right">
        <div className="text-3xl font-semibold tabular-nums tracking-tight">{pts(r.total)}<span className="text-lg font-normal text-muted-foreground"> / {pts(r.max)}</span></div>
        <div className="text-xs text-muted-foreground">{pc.toLocaleString('fr-CA')} %{r.ai_points === false
          ? (r.to_grade ? <span className="text-warning"> · {r.to_grade} {r.questions ? 'partie' : 'critère'}{r.to_grade > 1 ? 's' : ''} à noter</span> : <span className="text-success"> · tout est noté</span>)
          : r.flags ? <span className="text-warning"> · {r.flags} à vérifier</span> : ''}</div>
      </div>
    </div>
  )
}

/* a copy handed in by a team: every member listed here gets its points (grades file, Résultats) */
function TeamField({ copy, save }: { copy: Copy; save: (p: Record<string, unknown>) => void }) {
  const initial = (copy.members ?? []).join(' ; ')
  const [text, setText] = useState(initial)
  useEffect(() => setText(initial), [initial])
  const n = text.split(/[;\n]+/).map((x) => x.trim()).filter(Boolean).length
  return (
    <div className="sm:col-span-2">
      <Field label={`Équipe${n > 1 ? ` · ${n} membres, chacun reçoit cette note` : ''}`}
        hint={n > 1 ? undefined : 'Travail remis en équipe : un nom par membre, séparés par « ; ». Vide pour un travail individuel.'}>
        <Input value={text} placeholder="ex. Marie Tremblay ; Jean Roy ; Léa Côté" onChange={(e) => setText(e.target.value)}
          onBlur={() => text.trim() !== initial && save({ members: text })} />
      </Field>
    </div>
  )
}

/** Pages the AI could not read: what is on them is not graded until the teacher types it. */
function UnreadPages({ copy }: { copy: Copy }) {
  const p = copy.unread_pages ?? []
  if (!p.length) return null
  return (
    <p className="flex items-center gap-2 border-b bg-warning/10 px-4 py-2 text-sm text-warning sm:px-5">
      <AlertTriangle className="h-4 w-4 shrink-0" />{p.length > 1 ? `Pages ${p.join(', ')} non lues` : `Page ${p[0]} non lue`} par l’IA, qui se répétait sans fin : vérifiez {p.length > 1 ? 'ces pages' : 'cette page'} vous-même.
    </p>
  )
}

function useReview(job: Job, copy: Copy, onChange: (c: Copy) => void, onNext: () => void) {
  const [saving, setSaving] = useState(false)
  const save = useCallback(async (p: Record<string, unknown>) => {
    setSaving(true)
    try { const c = await correction.review(job.id, copy.id, p); onChange(c); return c } catch (e) { toast.error((e as Error).message) } finally { setSaving(false) }
  }, [job.id, copy.id, onChange])
  const confirm = async (p: Record<string, unknown> = {}) => { const c = await save({ ...p, confirmed: true }); if (c) onNext() }
  return { saving, save, confirm }
}

/* exam copy: what was read, the key of the version, the points */
function ExamReview({ job, copy, onChange, onNext, onRerun }: { job: Job; copy: Copy; onChange: (c: Copy) => void; onNext: () => void; onRerun: () => void }) {
  const { saving, save, confirm } = useReview(job, copy, onChange, onNext)
  const [student, setStudent] = useState(copy.student)
  const reads = useMemo(() => copy.reads ?? [], [copy.reads])
  const overrides = (copy.overrides ?? {}) as Record<string, number>
  const versions = Object.keys(job.versions ?? {})
  function setRead(q: number, part: string, patch: Partial<Read>) {
    const found = reads.find((r) => r.question === q && r.part.toLowerCase() === part.toLowerCase())
    const next = found ? reads.map((r) => (r === found ? { ...r, ...patch, confidence: 1 } : r))
      : [...reads, { question: q, part, value: '', unit: '', choice: '', confidence: 1, ...patch }]
    save({ reads: next })
  }
  const demarche = useMemo(() => copy.demarche ?? [], [copy.demarche])
  function setStep(q: number, part: string, step: number, found: boolean) {
    const k = part.toLowerCase()
    const old = demarche.find((d) => d.question === q && d.part === k && d.step === step)
    const next = old ? demarche.map((d) => (d === old ? { ...d, found, confidence: 1 } : d)) : [...demarche, { question: q, part: k, step, found, confidence: 1 }]
    save({ demarche: next })
  }
  function setPoints(key: string, v: number | null) {
    const o = { ...overrides }
    if (v === null) delete o[key]; else o[key] = v
    save({ overrides: o })
  }
  const view = useCopyView(save)
  const free = useFreeNotes(job, copy, save, view, onChange)
  const ai = useAiComments(job, copy, onChange)
  const [summary, setSummary] = useState(copy.summary ?? '')
  function setComment(key: string, text: string | null) { save({ comments: { [key]: text } }) }
  const notes: CopyNote[] = (copy.result?.questions ?? []).flatMap((q) => q.parts.map((p) => {
    const key = `${q.number}/${p.key}`
    const conceptual = q.type === 'conceptuel'
    const expected = conceptual ? String(p.expected ?? '') : typeof p.expected === 'number' ? `${fmtSig(p.expected, p.sigfigs)} ${p.unit}` : ''
    const read = p.student_raw ? `${p.student_raw}${p.student_unit ? ` ${p.student_unit}` : ''}` : 'non trouvée'
    const auto = p.page ? { page: p.page, ...(p.y != null ? { y: p.y } : {}) } : null
    const todo = p.graded === false
    return {
      key, label: `${q.number}${p.key}`, title: `Question ${q.number}${p.key ? ` ${p.key})` : ''}`, score: `${todo ? '—' : pts(p.points)}/${pts(p.points_max)}`,
      tone: todo ? 'todo' : tone(p.points, p.points_max), flagged: p.flagged && !todo, text: [...(p.comment ? [p.comment] : []), `Lu : ${read}${expected ? ` · clé : ${expected}` : ''}`, ...p.notes].join('\n'),
      anchor: copy.anchors?.[key] ?? auto, moved: !!copy.anchors?.[key], voice: playerOf(job, copy, key),
      editor: <>
        <div className="flex items-center justify-between gap-2 text-xs"><span className="text-muted-foreground">Points</span><PointsInput value={p.points} max={p.points_max} auto={p.points_auto} blank={todo} resetTitle={job.ai_points === false ? 'Retirer votre note' : undefined} onCommit={(v) => setPoints(key, v)} /></div>
        <NoteComment value={p.comment ?? ''} label={`question ${q.number}${p.key}`} autoFocus={false} onCommit={(t) => setComment(key, t)} />
        <VoiceComment job={job} copy={copy} commentKey={key} label={`Question ${q.number}${p.key ? ` ${p.key})` : ''}`} onChange={onChange} />
      </>,
    }
  }))
  const chip = (key: string) => {
    const n = notes.find((x) => x.key === key)
    return <AnchorChip anchor={n?.anchor} moved={n?.moved} onShow={() => view.focus(key)} onPlace={() => view.setPlacing(key)} />
  }
  const confirmNow = () => confirm({ ...(student !== copy.student ? { student } : {}), ...(summary !== (copy.summary ?? '') ? { summary } : {}) })
  return (
    <ReviewLayout view={view}
      viewer={(toolbar, wide) => <CopyViewer job={job} copy={copy} notes={[...notes, ...free.notes]} onNewNote={free.onNewNote} active={view.active} onActive={view.setActive}
        placing={view.placing} onPlacing={view.setPlacing} onPlace={free.onPlace} wide={wide}
        toolbar={<>{wide && <ScoreChip copy={copy} saving={saving} onConfirm={confirmNow} />}{toolbar}</>} />}
      panel={
      <Card className="flex min-w-0 flex-col">
        <ScoreHeader copy={copy}>
          <Field label="Étudiant"><Input value={student} onChange={(e) => setStudent(e.target.value)} onBlur={() => student !== copy.student && save({ student })} /></Field>
          {job.typed_key ? <Field label="Barème"><div className="flex h-9 items-center text-sm text-muted-foreground">Saisi dans l’application · {pts(copy.result?.max ?? 0)} points</div></Field> : <Field label={`Version${copy.version_source ? ` · ${copy.version_source === 'professeur' ? 'choisie par vous' : copy.version_source === 'défaut' ? 'non trouvée, à vérifier' : `lue (${copy.version_source})`}` : ''}`}>
            <Select value={String(copy.version ?? '')} onChange={(v) => save({ version: Number(v) })} options={versions.map((v) => ({ value: v, label: versionName(Number(v)) }))} />
          </Field>}
          <TeamField copy={copy} save={save} />
        </ScoreHeader>
        <UnreadPages copy={copy} />
        {isMakeup(copy.version) !== isMakeup(copy.read_version) && <p className="flex items-center gap-2 border-b bg-warning/10 px-4 py-2 text-sm text-warning sm:px-5">
          <AlertTriangle className="h-4 w-4 shrink-0" />Cette copie a été lue avec les questions {isMakeup(copy.version) ? 'de l’examen régulier' : 'de la reprise'} : cliquez « Relire avec l’IA » pour la relire avec celles de la version choisie.
        </p>}
        <div className="min-w-0 flex-1 overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="border-b text-left text-[11px] uppercase tracking-wide text-muted-foreground">
              <th className="w-10 px-4 py-2 font-medium sm:pl-5"><span className="sr-only">Partie</span></th><th className="px-2 py-2 font-medium">Réponse lue</th>
              <th className="px-2 py-2 font-medium">Clé</th><th className="px-4 py-2 font-medium sm:pr-5">Points</th>
            </tr></thead>
            <tbody>
              {copy.result?.questions?.map((q) => [
                <tr key={q.number} className="border-t bg-muted/40">
                  <td colSpan={4} className="px-4 py-1.5 sm:px-5">
                    <div className="flex items-baseline gap-2 text-xs">
                      <span className="font-semibold text-foreground">Question {q.number}</span>
                      <span className="min-w-0 flex-1 truncate text-muted-foreground" title={q.title}>{q.type === 'conceptuel' ? 'Choix de réponse' : q.title}</span>
                      <span className="shrink-0 font-medium tabular-nums">{pts(q.score)}/{pts(q.points)}</span>
                    </div>
                  </td>
                </tr>,
                ...q.parts.map((p) => (
                  <PartRow key={`${q.number}/${p.key}`} q={q.number} conceptual={q.type === 'conceptuel'} p={p} chip={chip(`${q.number}/${p.key}`)} aiOff={job.ai_points === false}
                    onRead={(patch) => setRead(q.number, p.key, patch)} onPoints={(v) => setPoints(`${q.number}/${p.key}`, v)}
                    onStep={(step, found) => setStep(q.number, p.key, step, found)} onComment={(t) => setComment(`${q.number}/${p.key}`, t)}
                    voice={<VoiceComment job={job} copy={copy} commentKey={`${q.number}/${p.key}`} label={`Question ${q.number}${p.key ? ` ${p.key})` : ''}`} onChange={onChange} />} />
                )),
              ])}
            </tbody>
          </table>
          <div className="border-t px-4 py-4 sm:px-5">
            <Field label="Commentaire général"><Textarea className="min-h-[52px] text-sm" value={summary} onChange={(e) => setSummary(e.target.value)} onBlur={() => summary !== (copy.summary ?? '') && save({ summary })} /></Field>
            <VoiceComment job={job} copy={copy} commentKey={'general'} label={'Commentaire général'} onChange={onChange} />
          </div>
        </div>
        <ReviewFooter job={job} copy={copy} saving={saving} onRerun={onRerun} onConfirm={confirmNow}>
          <Button variant="ghost" size="sm" onClick={ai.ask} disabled={ai.busy} title="L'IA commente les parties qui ont perdu des points. Vos commentaires restent.">
            {ai.busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <MessageSquareText className="h-4 w-4" />}{ai.busy ? 'L’IA commente…' : 'Commentaires de l’IA'}
          </Button>
        </ReviewFooter>
      </Card>} />
  )
}

function PartRow({ q, conceptual, p, chip, voice, aiOff, onRead, onPoints, onStep, onComment }: {
  q: number; conceptual: boolean; p: GradedPart; chip?: React.ReactNode; voice?: React.ReactNode; aiOff?: boolean; onRead: (patch: Partial<Read>) => void; onPoints: (v: number | null) => void
  onStep: (step: number, found: boolean) => void; onComment: (t: string | null) => void
}) {
  const [val, setVal] = useState(p.student_raw)
  const [unit, setUnit] = useState(p.student_unit)
  useEffect(() => { setVal(p.student_raw); setUnit(p.student_unit) }, [p.student_raw, p.student_unit])
  const commit = () => {
    if (val === p.student_raw && unit === p.student_unit) return
    onRead(conceptual ? { choice: val.trim().toUpperCase().slice(0, 1), value: '' } : { value: val, unit })
  }
  const criterion = !conceptual && typeof p.expected === 'string' && p.expected ? p.expected : ''
  const expected = conceptual ? String(p.expected ?? '') : typeof p.expected === 'number' ? `${fmtSig(p.expected, p.sigfigs)} ${p.unit}` : '—'
  const steps = !conceptual && !p.correct ? p.steps ?? [] : []
  return (<>
    <tr className={cn('align-top', p.flagged && 'bg-warning/5')}>
      <td className="px-4 py-2 pt-3.5 text-muted-foreground sm:pl-5" title={p.label}>{p.key ? `${p.key})` : ''}</td>
      <td className="px-2 py-2">
        <div className="flex gap-1">
          <Input aria-label={`Réponse lue, question ${q}${p.key ? ` ${p.key}` : ''}`} className={cn('h-8 px-2 font-mono text-xs', conceptual ? 'w-12 text-center uppercase' : 'w-24')}
            value={val} placeholder={conceptual ? '?' : 'non trouvée'} onChange={(e) => setVal(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()} />
          {!conceptual && <Input aria-label="Unité lue" className="h-8 w-14 px-2 font-mono text-xs" value={unit} placeholder={p.unit || 'unité'}
            onChange={(e) => setUnit(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()} />}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px]">
          {p.student_raw || p.confidence ? <Confidence value={p.confidence} flagged={p.flagged} /> : null}
          {!!p.notes.length && <span className="text-warning">{p.notes.join(' · ')}</span>}
          {chip}
        </div>
      </td>
      <td className="px-2 py-2">
        <span className="flex items-center gap-1.5 whitespace-nowrap pt-1.5 font-mono text-xs">
          {!criterion && p.expected !== '' && p.expected !== null && (p.correct ? <Check className="h-3.5 w-3.5 text-success" aria-label="Juste" /> : <X className="h-3.5 w-3.5 text-danger" aria-label="Différente" />)}
          {criterion ? null : expected}
        </span>
        {criterion && <span className="block max-w-[16rem] whitespace-normal pt-1 text-xs text-muted-foreground" title="Critère de votre barème">{criterion}</span>}
      </td>
      <td className="px-4 py-2 sm:pr-5"><PointsInput value={p.points} max={p.points_max} auto={p.points_auto} blank={p.graded === false} resetTitle={aiOff ? 'Retirer votre note' : undefined} onCommit={onPoints} /></td>
    </tr>
    {steps.length > 0 && <StepsRow q={q} p={p} steps={steps} onStep={onStep} />}
    <tr className={cn('align-top', p.flagged && 'bg-warning/5')}>
      <td />
      <td colSpan={3} className="px-2 pb-2.5 pr-4 sm:pr-5"><PartComment label={`question ${q}${p.key ? ` ${p.key}` : ''}`} value={p.comment ?? ''} auto={p.comment_auto ?? ''} onCommit={onComment} />{voice}</td>
    </tr>
  </>)
}

/** What the student is told about this part: drafted by the AI when points were lost, or typed. */
function PartComment({ label, value, auto, onCommit }: { label: string; value: string; auto: string; onCommit: (t: string | null) => void }) {
  const [open, setOpen] = useState(false)
  const [txt, setTxt] = useState(value)
  useEffect(() => setTxt(value), [value])
  const back = auto && value !== auto && <button type="button" onClick={() => onCommit(null)} className="cursor-pointer text-[11px] text-muted-foreground hover:text-foreground">Reprendre celui de l’IA</button>
  if (!value && !open) return (
    <span className="flex items-center gap-3">
      <button type="button" onClick={() => setOpen(true)} aria-label={`Commenter la ${label}`} className="inline-flex cursor-pointer items-center gap-1 py-1 text-[11px] text-muted-foreground hover:text-primary"><MessageSquarePlus className="h-3 w-3" />Commenter</button>{back}
    </span>
  )
  return (
    <div>
      <Textarea aria-label={`Commentaire : ${label}`} autoFocus={open && !value} className="min-h-[52px] text-xs" value={txt} onChange={(e) => setTxt(e.target.value)}
        onBlur={() => { setOpen(false); if (txt !== value) onCommit(txt) }} />
      {auto && value === auto ? <span className="text-[11px] text-muted-foreground">Proposé par l’IA, à vérifier</span> : back}
    </div>
  )
}

/* the démarche of a part whose final answer is wrong: the steps the AI saw done earn partial points; one click toggles */
function StepsRow({ q, p, steps, onStep }: { q: number; p: GradedPart; steps: NonNullable<GradedPart['steps']>; onStep: (step: number, found: boolean) => void }) {
  return (
    <tr className={cn('align-top', p.flagged && 'bg-warning/5')}>
      <td />
      <td colSpan={3} className="px-2 pb-2.5 pr-4 sm:pr-5">
        <div className="rounded-lg border border-dashed bg-muted/30 px-2.5 py-1.5">
          <div className="mb-1 flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <Footprints className="h-3 w-3" />
            <span>Démarche{p.default_steps ? ' (par défaut)' : ''} · points partiels</span>
            <span className="ml-auto font-medium tabular-nums text-foreground">{pts(p.points_partial ?? 0)} pt</span>
          </div>
          <ul className="space-y-0.5">
            {steps.map((s) => (
              <li key={s.index}>
                <button type="button" role="checkbox" aria-checked={s.found} onClick={() => onStep(s.index, !s.found)}
                  aria-label={`Question ${q}${p.key ? ` ${p.key}` : ''}, étape ${s.index} : ${s.text}`}
                  className="flex w-full cursor-pointer items-start gap-2 rounded px-1 py-0.5 text-left text-xs hover:bg-muted">
                  <span className={cn('mt-0.5 grid h-3.5 w-3.5 shrink-0 place-items-center rounded border', s.found ? 'border-success bg-success text-white' : 'border-muted-foreground/40')}>
                    {s.found && <Check className="h-2.5 w-2.5" />}
                  </span>
                  <span className={cn('min-w-0 flex-1', !s.found && 'text-muted-foreground')}>{s.text}</span>
                  {s.judged && s.confidence < 1 && <span className="shrink-0 text-[10px] tabular-nums text-muted-foreground" title="Certitude de l'IA">IA {Math.round(s.confidence * 100)} %</span>}
                  {!s.judged && <span className="shrink-0 text-[10px] text-muted-foreground" title="L'IA n'a pas jugé cette étape">non vue</span>}
                  <span className="shrink-0 tabular-nums text-muted-foreground">{pts(s.points)} pt</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </td>
    </tr>
  )
}

/* lab report: points and comments per criterion of the grid */
function LabReview({ job, copy, onChange, onNext, onRerun }: { job: Job; copy: Copy; onChange: (c: Copy) => void; onNext: () => void; onRerun: () => void }) {
  const { saving, save, confirm } = useReview(job, copy, onChange, onNext)
  const [student, setStudent] = useState(copy.student)
  const [summary, setSummary] = useState(copy.summary ?? '')
  const overrides = (copy.overrides ?? {}) as Record<string, { points?: number; comment?: string }>
  function setCrit(i: number, patch: { points?: number | null; comment?: string }) {
    const k = String(i)
    const o: Record<string, { points?: number; comment?: string }> = { ...overrides, [k]: { ...overrides[k] } }
    if (patch.points === null) delete o[k].points
    else if (patch.points !== undefined) o[k].points = patch.points
    if (patch.comment !== undefined) o[k].comment = patch.comment
    if (!Object.keys(o[k]).length) delete o[k]
    save({ overrides: o })
  }
  const pending = () => ({ ...(student !== copy.student ? { student } : {}), ...(summary !== (copy.summary ?? '') ? { summary } : {}) })
  const view = useCopyView(save)
  const free = useFreeNotes(job, copy, save, view, onChange)
  const aiOff = job.ai_points === false
  const notes: CopyNote[] = (copy.result?.criteria ?? []).map((c) => {
    const key = String(c.index)
    return {
      key, label: key, title: c.criterion, score: `${c.graded === false ? '—' : pts(c.points)}/${pts(c.points_max)}`,
      tone: c.graded === false ? 'todo' : tone(c.points, c.points_max), flagged: c.flagged && c.graded !== false,
      text: c.comment, anchor: copy.anchors?.[key] ?? c.anchor ?? null, moved: !!copy.anchors?.[key], voice: playerOf(job, copy, key),
      editor: <>
        <div className="flex items-center justify-between gap-2 text-xs"><span className="text-muted-foreground">Points</span><PointsInput value={c.points} max={c.points_max} auto={c.points_auto} blank={c.graded === false} resetTitle={aiOff ? 'Retirer votre note' : undefined} onCommit={(v) => setCrit(c.index, { points: v })} /></div>
        <NoteComment value={c.comment} label={c.criterion} onCommit={(t) => setCrit(c.index, { comment: t })} />
        <VoiceComment job={job} copy={copy} commentKey={key} label={c.criterion} onChange={onChange} />
      </>,
    }
  })
  return (
    <ReviewLayout view={view}
      viewer={(toolbar, wide) => <CopyViewer job={job} copy={copy} notes={[...notes, ...free.notes]} onNewNote={free.onNewNote} active={view.active} onActive={view.setActive}
        placing={view.placing} onPlacing={view.setPlacing} onPlace={free.onPlace} wide={wide}
        toolbar={<>{wide && <ScoreChip copy={copy} saving={saving} onConfirm={() => confirm(pending())} />}{toolbar}</>} />}
      panel={
      <Card className="flex min-w-0 flex-col">
        <ScoreHeader copy={copy}>
          <Field label="Étudiant"><Input value={student} onChange={(e) => setStudent(e.target.value)} onBlur={() => student !== copy.student && save({ student })} /></Field>
          <Field label="Laboratoire"><div className="flex h-9 items-center truncate text-sm" title={job.variant_name ? `Travail à remettre : ${job.variant_name}` : undefined}>{job.lab_title}{job.variant_name ? ` · ${job.variant_name}` : ''}</div></Field>
          <TeamField copy={copy} save={save} />
        </ScoreHeader>
        <UnreadPages copy={copy} />
        {copy.result?.missing_files?.length ? (
          <p className="flex items-center gap-2 border-b bg-warning/10 px-4 py-2 text-sm text-warning sm:px-5">
            <AlertTriangle className="h-4 w-4 shrink-0" />Fichier attendu absent de cette copie : {copy.result.missing_files.join(', ')}
          </p>
        ) : null}
        <div className="flex-1 divide-y">
          {copy.result?.criteria?.map((c) => (
            <CriterionRow key={c.index} c={c} aiOff={aiOff} chip={<AnchorChip anchor={notes.find((n) => n.key === String(c.index))?.anchor} moved={!!copy.anchors?.[String(c.index)]}
              onShow={() => view.focus(String(c.index))} onPlace={() => view.setPlacing(String(c.index))} />} onPoints={(v) => setCrit(c.index, { points: v })} onComment={(t) => setCrit(c.index, { comment: t })}
              voice={<VoiceComment job={job} copy={copy} commentKey={String(c.index)} label={c.criterion} onChange={onChange} />} />
          ))}
          <div className="space-y-1.5 px-4 py-4 sm:px-5">
            <Field label="Commentaire général"><Textarea value={summary} onChange={(e) => setSummary(e.target.value)} onBlur={() => summary !== (copy.summary ?? '') && save({ summary })} /></Field>
            <VoiceComment job={job} copy={copy} commentKey={'general'} label={'Commentaire général'} onChange={onChange} />
          </div>
        </div>
        <ReviewFooter job={job} copy={copy} saving={saving} onRerun={onRerun} onConfirm={() => confirm(pending())} />
      </Card>} />
  )
}

function CriterionRow({ c, chip, voice, aiOff, onPoints, onComment }: { c: NonNullable<NonNullable<Copy['result']>['criteria']>[number]; chip?: React.ReactNode; voice?: React.ReactNode; aiOff?: boolean; onPoints: (v: number | null) => void; onComment: (t: string) => void }) {
  const [txt, setTxt] = useState(c.comment)
  useEffect(() => setTxt(c.comment), [c.comment])
  return (
    <div className={cn('space-y-2 px-4 py-3.5 sm:px-5', c.flagged && 'bg-warning/5')}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5 text-sm font-medium">{c.index}. {c.criterion}{chip}</div>
          {c.description && <div className="text-xs text-muted-foreground">{c.description}</div>}
        </div>
        <div className="flex items-center gap-2"><Confidence value={c.confidence} flagged={c.flagged} /><PointsInput value={c.points} max={c.points_max} auto={c.points_auto} blank={c.graded === false} resetTitle={aiOff ? 'Retirer votre note' : undefined} onCommit={onPoints} /></div>
      </div>
      <Textarea aria-label={`Commentaire : ${c.criterion}`} className="min-h-[52px] text-sm" value={txt} onChange={(e) => setTxt(e.target.value)} onBlur={() => txt !== c.comment && onComment(txt)} />
      {voice}
    </div>
  )
}
