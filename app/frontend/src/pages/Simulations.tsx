import { useEffect, useMemo, useRef, useState } from 'react'
import { deletedToast } from '@/lib/undo'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import {
  AlertTriangle, Bot, ChevronDown, ChevronRight, Clapperboard, ClipboardCopy, Code2, Download, Film, History, Link2, Loader2,
  MessageSquarePlus, MonitorPlay, Play, Plus, RotateCcw, Sparkles, Trash2, Wand2, Wrench,
} from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented } from '@/components/ui/switch'
import { useConfirm } from '@/components/ui/confirm'
import { CodeEditor } from '@/components/CodeEditor'
import {
  api, simDownloadUrl, simPageUrl, simVideoUrl, type QuestionSummary, type SimFull, type SimInfo, type SimMode,
  type SimQuality, type SimSummary,
} from '@/lib/api'
import { cn } from '@/lib/utils'
import { pickCourse, useRememberCourse } from '@/lib/nav'

/** The accent color of the teacher's theme, so the generated pages look like the app. */
function accent(): string {
  const v = getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()
  return /^#[0-9a-f]{6}$/i.test(v) ? v : ''
}
const busyState = (s: SimFull | null) => !!s && Object.values(s.videos).some((v) => v.state === 'queued' || v.state === 'running')

export default function Simulations() {
  const [params, setParams] = useSearchParams()
  const [info, setInfo] = useState<SimInfo | null>(null)
  const [courses, setCourses] = useState<string[]>([])
  const [course, setCourse] = useState('')
  useRememberCourse(course)
  const [items, setItems] = useState<SimSummary[] | null>(null)
  const [sim, setSim] = useState<SimFull | null>(null)
  const [showForm, setShowForm] = useState(false)
  const [reload, setReload] = useState(0)
  const [confirmDialog, ask] = useConfirm()
  const selected = params.get('sim')

  useEffect(() => {
    Promise.all([api.simInfo(), api.courses()]).then(async ([i, cs]) => {
      setInfo(i)
      const codes = cs.map((c) => c.code)
      setCourses(codes)
      const asked = params.get('course')
      const d = await pickCourse(cs, asked)
      setCourse((c) => c || d)
    }).catch((e) => toast.error(e.message))
  }, [])

  useEffect(() => {
    if (!course) return
    setItems(null)
    api.simulations(course).then((r) => { setItems(r.items); if (!r.items.length) setShowForm(true) }).catch((e) => toast.error(e.message))
  }, [course, reload])

  useEffect(() => {
    if (!selected || !course) { setSim(null); return }
    if (sim?.slug === selected && sim.course === course) return
    api.simulation(course, selected).then(setSim).catch((e) => { toast.error(e.message); setParams({}) })
  }, [selected, course])

  // Renders run in the background: ask for their status until they end.
  useEffect(() => {
    if (!busyState(sim)) return
    const t = setTimeout(() => {
      api.simulation(sim!.course, sim!.slug).then((s) => {
        setSim(s)
        if (!busyState(s)) {
          setReload((x) => x + 1)
          const errs = Object.values(s.videos).filter((v) => v.state === 'error')
          if (errs.length) toast.error('Le rendu a échoué : voyez l\'erreur sous la vidéo')
          else toast.success('Vidéo prête')
        }
      }).catch(() => {})
    }, 2000)
    return () => clearTimeout(t)
  }, [sim])

  function open(s: SimFull, fresh = false) {
    setSim(s); setShowForm(false); setParams({ sim: s.slug }); setReload((x) => x + 1)
    if (fresh) setFresh(s.slug)
  }
  const [fresh, setFresh] = useState('')

  return (
    <div>
      {confirmDialog}
      <PageHeader title="Simulations"
        subtitle="Des simulations de physique interactives (HTML) ou en vidéo (manim), créées par l'IA ou à partir d'un modèle."
        actions={<>
          <Select value={course} onChange={(c) => { setCourse(c); setSim(null); setParams({}) }}
            options={courses.map((c) => ({ value: c, label: c }))} className="w-44" aria-label="Cours" />
          <Button onClick={() => { setShowForm(true); setSim(null); setParams({}) }}><Plus className="h-4 w-4" />Nouvelle simulation</Button>
        </>} />

      <div className="grid gap-6 p-4 sm:p-6 lg:grid-cols-[340px_minmax(0,1fr)] lg:p-8">
        <div className="space-y-6">
          {showForm && info && <NewSimulation info={info} course={course} onDone={(s) => open(s, true)} />}
          <Card>
            <CardHeader title="Simulations du cours" description={course} />
            <CardBody>
              {items === null ? <Loader2 className="mx-auto h-4 w-4 animate-spin text-muted-foreground" />
                : items.length === 0 ? <p className="text-sm text-muted-foreground">Aucune simulation pour ce cours.</p>
                : <ul className="-mx-1 space-y-0.5">{items.map((s) => (
                  <li key={s.id}>
                    <button onClick={() => { setShowForm(false); setParams({ sim: s.slug }) }}
                      className={cn('flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-muted cursor-pointer', sim?.slug === s.slug && 'bg-accent text-primary')}>
                      {s.mode === 'manim' ? <Film className="h-4 w-4 shrink-0 opacity-70" /> : <MonitorPlay className="h-4 w-4 shrink-0 opacity-70" />}
                      <span className="min-w-0 flex-1 truncate font-medium">{s.title}</span>
                      {s.status === 'a_corriger' && <AlertTriangle className="h-4 w-4 shrink-0 text-warning" aria-label="À corriger" />}
                    </button>
                  </li>))}</ul>}
            </CardBody>
          </Card>
        </div>

        {sim ? <SimView key={sim.id} sim={sim} setSim={setSim} info={info} autoRepair={fresh === sim.slug}
          onDeleted={() => { setSim(null); setParams({}); setReload((x) => x + 1) }} ask={ask} onChanged={() => setReload((x) => x + 1)} />
          : !showForm && <Card><CardBody className="py-16 text-center text-sm text-muted-foreground">
            Choisissez une simulation à gauche, ou créez-en une nouvelle.</CardBody></Card>}
      </div>
    </div>
  )
}

function NewSimulation({ info, course, onDone }: { info: SimInfo; course: string; onDone: (s: SimFull) => void }) {
  const [mode, setMode] = useState<SimMode>('interactive')
  const [prompt, setPrompt] = useState('')
  const [question, setQuestion] = useState('')
  const [questions, setQuestions] = useState<QuestionSummary[]>([])
  const [template, setTemplate] = useState('')
  const [reply, setReply] = useState('')
  const [pasting, setPasting] = useState(false)
  const [busy, setBusy] = useState<'ai' | 'prompt' | 'reply' | 'template' | null>(null)

  useEffect(() => {
    if (!course) return
    api.questions({ course }).then((r) => setQuestions(r.items)).catch(() => setQuestions([]))
  }, [course])
  const qOptions = useMemo(() => [{ value: '', label: 'Aucune' }, ...questions.map((q) => ({ value: q.id, label: `${q.title} · ${q.topic}` }))], [questions])
  const ready = !!prompt.trim() || !!question

  async function run(kind: 'ai' | 'reply' | 'template') {
    setBusy(kind)
    try {
      const s = await api.generateSimulation(course, {
        mode, prompt, source_question: question || undefined, accent: accent(),
        ...(kind === 'reply' ? { reply } : {}), ...(kind === 'template' ? { template } : {}),
      })
      if (s.status === 'a_corriger') toast.warning('Simulation créée, mais il reste une erreur : corrigez-la avec l\'IA ou dans le code.')
      else toast.success(s.fixed?.length ? `Simulation créée (l'IA a corrigé ${s.fixed.length} erreur${s.fixed.length > 1 ? 's' : ''})` : 'Simulation créée')
      setReply(''); setPasting(false)
      onDone(s)
    } catch (e) { toast.error((e as Error).message, { duration: 10_000 }) } finally { setBusy(null) }
  }
  async function copyPrompt() {
    setBusy('prompt')
    try {
      const r = await api.simPrompt({ mode, prompt, course, source_question: question || undefined, accent: accent() })
      await navigator.clipboard.writeText(r.prompt)
      setPasting(true)
      toast.success('Prompt copié : collez-le dans votre IA, puis sa réponse ci-dessous')
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  return (
    <Card>
      <CardHeader title="Nouvelle simulation" />
      <CardBody className="space-y-4">
        <Segmented value={mode} onChange={setMode} aria-label="Mode" className="w-full"
          options={[{ value: 'interactive', label: 'Interactif (Canvas / JSXGraph)' }, { value: 'manim', label: 'Vidéo (Manim)' }]} />
        {mode === 'manim' && !info.manim && <p className="text-xs text-warning">{info.manim_note || 'manim n\'est pas disponible ici.'} La scène sera créée ; la vidéo pourra être rendue quand ce sera réglé.</p>}
        <Field label="Situation à simuler">
          <Textarea rows={4} value={prompt} onChange={(e) => setPrompt(e.target.value)}
            placeholder="Ex. : bloc de masse m sur un plan incliné d'angle θ avec frottement cinétique μk ; vecteurs des forces ; énergie." />
        </Field>
        <Field label="Importer depuis une question de la banque">
          <Select value={question} onChange={setQuestion} options={qOptions} placeholder="Aucune" aria-label="Question de la banque" />
        </Field>
        <div className="flex flex-wrap gap-2">
          {info.local_ai && <Button onClick={() => run('ai')} disabled={!ready || !!busy}>
            {busy === 'ai' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Bot className="h-4 w-4" />}{busy === 'ai' ? 'Génération…' : 'Générer avec l\'IA locale'}</Button>}
          <Button variant={info.local_ai ? 'outline' : 'default'} onClick={copyPrompt} disabled={!ready || !!busy}><ClipboardCopy className="h-4 w-4" />Copier le prompt</Button>
        </div>
        {busy === 'ai' && <p className="text-xs text-muted-foreground">L'IA écrit le code, puis l'app le vérifie{mode === 'manim' ? ' et rend un brouillon' : ''}. Une erreur lui est renvoyée pour correction (deux fois au plus).</p>}
        {pasting && <div className="space-y-2">
          <Field label="Réponse de l'IA">
            <Textarea rows={4} value={reply} onChange={(e) => setReply(e.target.value)} className="font-mono text-xs" placeholder="```html … ``` et ```yaml … ```" />
          </Field>
          <Button variant="outline" onClick={() => run('reply')} disabled={!reply.trim() || !!busy}>
            {busy === 'reply' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}Utiliser cette réponse</Button>
        </div>}
        <div className="border-t pt-4">
          <Field label="Ou partir d'un modèle (sans IA)">
            <div className="flex gap-2">
              <Select value={template} onChange={setTemplate} placeholder="Choisir un modèle" aria-label="Modèle"
                options={info.templates.map((t) => ({ value: t.key, label: t.title }))} />
              <Button variant="outline" onClick={() => run('template')} disabled={!template || !!busy}>
                {busy === 'template' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}Créer</Button>
            </div>
          </Field>
        </div>
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />Vérifiez toujours la physique d'une simulation produite par une IA avant de la montrer.</p>
      </CardBody>
    </Card>
  )
}

function SimView({ sim, setSim, info, autoRepair, onDeleted, onChanged, ask }: {
  sim: SimFull; setSim: (s: SimFull) => void; info: SimInfo | null; autoRepair: boolean
  onDeleted: () => void; onChanged: () => void; ask: (a: { title: string; description?: string; confirmLabel?: string; danger?: boolean }) => Promise<boolean>
}) {
  const hasPage = !!sim.html.trim()
  const hasScene = !!sim.scene.trim()
  const [view, setView] = useState<'page' | 'video'>(sim.meta.mode === 'manim' || !hasPage ? 'video' : 'page')
  const [v, setV] = useState(Date.now())
  const [jsError, setJsError] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [codeOpen, setCodeOpen] = useState(sim.status === 'a_corriger')
  const [html, setHtml] = useState(sim.html)
  const [scene, setScene] = useState(sim.scene)
  const paramNames = useMemo(() => sim.meta.parameters.map((p) => p.name), [sim.meta.parameters])
  const [title, setTitle] = useState(sim.meta.title)
  // Automatic fixes left: a fresh page from the AI, or one it just changed, that fails in the preview goes back to it (twice at most).
  const autoFixes = useRef(autoRepair ? 2 : 0)
  const frame = useRef<HTMLIFrameElement>(null)
  const dirty = html !== sim.html || scene !== sim.scene

  useEffect(() => { setHtml(sim.html); setScene(sim.scene) }, [sim.html, sim.scene])
  // Errors of the page in the preview (sent by the page itself): show them, fix them with the AI.
  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (e.source !== frame.current?.contentWindow || e.data?.type !== 'coursegen-sim-error') return
      const msg = String(e.data.message || 'Erreur')
      setJsError((old) => !old ? msg : old.includes(msg) || old.split('\n').length >= 4 ? old : `${old}\n${msg}`)
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [])
  useEffect(() => {   // a page the AI just wrote fails in the preview: send the errors back automatically
    if (!jsError || busy || !info?.local_ai || autoFixes.current <= 0) return
    const t = setTimeout(() => { autoFixes.current -= 1; repair('html', jsError) }, 1500)   // gather the errors of the first seconds
    return () => clearTimeout(t)
  }, [jsError, busy])

  async function act(label: string, f: () => Promise<SimFull>, ok?: string | ((s: SimFull) => string)): Promise<boolean> {
    setBusy(label)
    try {
      const s = await f(); setSim(s); setV(Date.now()); setJsError(''); onChanged()
      if (label === 'revise') autoFixes.current = 2   // the AI changed the page: its new errors go back to it too
      if (s.status === 'a_corriger' && label === 'revise') toast.warning('Modification faite, mais il reste une erreur : corrigez-la avec l\'IA ou revenez à la version précédente.')
      else if (ok) toast.success(typeof ok === 'string' ? ok : ok(s))
      return true
    } catch (e) { toast.error((e as Error).message, { duration: 10_000 }); return false } finally { setBusy(null) }
  }
  const repair = (target: 'html' | 'scene', error?: string) =>
    act('repair', () => api.repairSimulation(sim.course, sim.slug, { target, error }), 'Code corrigé par l\'IA')
  const render = (quality: SimQuality) => act(quality, () => api.renderSimulation(sim.course, sim.slug, { quality }))
  const test = () => act('test', () => api.renderSimulation(sim.course, sim.slug, {
    ...(html !== sim.html ? { html } : {}), ...(scene !== sim.scene ? { scene } : {}),
    ...(view === 'video' && hasScene && info?.manim ? { quality: 'draft' as SimQuality } : {}),
  }), 'Enregistré')
  async function remove() {
    if (!(await ask({ title: `Supprimer « ${sim.meta.title} » ?`, description: 'Elle va dans la corbeille, d’où vous pouvez la remettre.', confirmLabel: 'Supprimer', danger: true }))) return
    try { const r = await api.deleteSimulation(sim.course, sim.slug); deletedToast('Simulation supprimée', r.trash_id); onDeleted() } catch (e) { toast.error((e as Error).message) }
  }
  async function copyLink() {
    const url = sim.public.page || sim.public.video
    if (!url) return toast.error('Pas de lien public : indiquez l\'adresse publique du serveur dans Paramètres.')
    await navigator.clipboard.writeText(url); toast.success('Lien pour les élèves copié')
  }

  const video = sim.videos.hd.exists ? 'hd' : sim.videos.draft.exists ? 'draft' : null
  const states = (['draft', 'hd'] as SimQuality[]).map((q) => ({ q, ...sim.videos[q] }))
  const rendering = states.find((s) => s.state === 'queued' || s.state === 'running')
  const renderError = states.find((s) => s.state === 'error')

  return (
    <div className="min-w-0 space-y-6">
      <Card>
        <CardBody className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Titre" className="h-10 max-w-md flex-1 text-base font-semibold"
              onBlur={() => title.trim() && title !== sim.meta.title && act('title', () => api.renderSimulation(sim.course, sim.slug, { title }))} />
            <Badge tone={sim.meta.mode === 'manim' ? 'primary' : 'default'}>{sim.meta.mode === 'manim' ? 'Vidéo (Manim)' : 'Interactif'}</Badge>
            {sim.status === 'a_corriger' && <Badge tone="warning">À corriger</Badge>}
            <div className="ml-auto flex flex-wrap gap-1">
              <Button variant="ghost" size="sm" onClick={copyLink}><Link2 className="h-4 w-4" />Lien élèves</Button>
              {hasPage && <a href={simDownloadUrl(sim.course, sim.slug, 'html')}><Button variant="ghost" size="sm"><Download className="h-4 w-4" />.html</Button></a>}
              {hasScene && <a href={simDownloadUrl(sim.course, sim.slug, 'scene')}><Button variant="ghost" size="sm"><Download className="h-4 w-4" />.py</Button></a>}
              {video && <a href={simDownloadUrl(sim.course, sim.slug, 'video')}><Button variant="ghost" size="sm"><Download className="h-4 w-4" />.mp4</Button></a>}
              <Button variant="ghost" size="sm" onClick={remove} aria-label="Supprimer"><Trash2 className="h-4 w-4" /></Button>
            </div>
          </div>
          {sim.meta.prompt && <p className="text-sm text-muted-foreground">{sim.meta.prompt}</p>}
          {sim.meta.parameters.length > 0 && <div className="flex flex-wrap gap-1.5">{sim.meta.parameters.map((p) => (
            <span key={p.name} className="rounded-md bg-muted px-2 py-0.5 text-xs">{p.label}{p.min !== undefined ? ` : ${p.min} à ${p.max}` : ''}</span>))}</div>}
          {sim.status === 'a_corriger' && sim.errors.length > 0 && (
            <ErrorBox title="L'IA n'a pas pu corriger ces erreurs" text={sim.errors.join('\n')} busy={busy === 'repair'} ai={!!info?.local_ai}
              onFix={() => repair(sim.meta.mode === 'manim' ? 'scene' : 'html', sim.errors.join('\n'))} />)}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Aperçu" action={hasPage && hasScene ? <Segmented value={view} onChange={setView} aria-label="Affichage"
          options={[{ value: 'page', label: 'Interactif' }, { value: 'video', label: 'Vidéo' }]} /> : undefined} />
        <CardBody className="space-y-3">
          {view === 'page' && hasPage && <>
            <iframe ref={frame} key={v} title="Aperçu de la simulation" src={simPageUrl(sim.course, sim.slug, v)} sandbox="allow-scripts"
              className="h-[680px] w-full rounded-lg border bg-white" />
            {jsError && <ErrorBox title="Erreur JavaScript dans la page" text={jsError} busy={busy === 'repair'} ai={!!info?.local_ai}
              onFix={() => repair('html', jsError)} />}
          </>}
          {view === 'video' && <>
            {video ? <video key={`${video}-${sim.videos[video].mtime}`} src={simVideoUrl(sim.course, sim.slug, video, sim.videos[video].mtime)}
              controls loop autoPlay muted className="w-full rounded-lg border bg-black" />
              : <div className="grid h-64 place-items-center rounded-lg border border-dashed text-sm text-muted-foreground">
                {rendering ? 'Rendu en cours…' : hasScene ? 'Pas encore de vidéo.' : 'Pas de scène manim.'}</div>}
            <div className="flex flex-wrap items-center gap-2">
              {hasScene && <>
                <Button variant="outline" size="sm" onClick={() => render('draft')} disabled={!info?.manim || !!rendering || !!busy}><Play className="h-4 w-4" />Brouillon (480p)</Button>
                <Button size="sm" onClick={() => render('hd')} disabled={!info?.manim || !!rendering || !!busy}><Clapperboard className="h-4 w-4" />Rendre en HD (1080p)</Button>
              </>}
              <span className="text-xs text-muted-foreground">
                {rendering ? <><Loader2 className="mr-1 inline h-3.5 w-3.5 animate-spin" />{rendering.state === 'queued' ? 'En file d\'attente' : `Rendu ${rendering.label} en cours`}…</>
                  : video ? `Vidéo affichée : ${sim.videos[video].label}` : ''}
                {!info?.manim && hasScene && <span className="text-warning">{info?.manim_note || 'manim n\'est pas disponible ici.'} Vous pouvez aussi télécharger scene.py pour la produire ailleurs.</span>}
              </span>
            </div>
            {renderError && !rendering && <ErrorBox title={`Le rendu ${renderError.label} a échoué`} text={renderError.error} busy={busy === 'repair'} ai={!!info?.local_ai}
              onFix={() => repair('scene', renderError.error)} />}
          </>}
          {(hasPage || hasScene) && <ReviseBox sim={sim} ai={!!info?.local_ai} busy={busy}
            target={(view === 'page' && hasPage) || !hasScene ? 'html' : 'scene'}
            run={async (label, f, ok) => {
              if (dirty && !(await ask({ title: 'Modifications non enregistrées', description: 'L\'IA part du code enregistré : vos changements dans l\'éditeur seront perdus.', confirmLabel: 'Continuer' }))) return false
              return act(label, f, ok)
            }} ask={ask} />}
        </CardBody>
      </Card>

      <Card>
        <button onClick={() => setCodeOpen(!codeOpen)} className="flex w-full items-center gap-2 px-5 py-4 text-left font-medium cursor-pointer">
          {codeOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}<Code2 className="h-4 w-4" />Code
          <span className="text-sm font-normal text-muted-foreground">{[hasPage && 'sim.html', hasScene && 'scene.py'].filter(Boolean).join(' · ')}</span>
          {dirty && <Badge tone="warning" className="ml-auto">Non enregistré</Badge>}
        </button>
        {codeOpen && <CardBody className="space-y-3 border-t pt-4">
          {(view === 'page' && hasPage) || !hasScene
            ? <CodeEditor language="html" value={html} onChange={setHtml} names={paramNames} />
            : <CodeEditor language="python" value={scene} onChange={setScene} names={paramNames} />}
          <div className="flex flex-wrap gap-2">
            <Button onClick={test} disabled={!!busy}>{busy === 'test' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wrench className="h-4 w-4" />}Tester / Recompiler</Button>
            <Button variant="ghost" onClick={() => { setHtml(sim.html); setScene(sim.scene) }} disabled={!dirty}>Annuler les changements</Button>
          </div>
          <p className="text-xs text-muted-foreground">La page peut charger JSXGraph (/vendor/jsxgraph/…) et KaTeX (/vendor/katex/…), fournis avec l'app ; rien d'autre d'internet. La scène n'a droit qu'à manim, numpy, scipy et math.</p>
        </CardBody>}
      </Card>
    </div>
  )
}

type Act = (label: string, f: () => Promise<SimFull>, ok?: string | ((s: SimFull) => string)) => Promise<boolean>

/** « Modifier avec l'IA » : the teacher says what to change, the AI edits the current code (not from scratch); every
 *  earlier version stays in the history, one click away. Works with the local AI or by copy-paste with another AI. */
function ReviseBox({ sim, ai, busy, target, run, ask }: {
  sim: SimFull; ai: boolean; busy: string | null; target: 'html' | 'scene'; run: Act
  ask: (a: { title: string; description?: string; confirmLabel?: string; danger?: boolean }) => Promise<boolean>
}) {
  const [text, setText] = useState('')
  const [pasting, setPasting] = useState(false)
  const [reply, setReply] = useState('')
  const [copying, setCopying] = useState(false)
  const [showHistory, setShowHistory] = useState(false)
  const what = target === 'html' ? 'la page interactive' : 'la scène manim'
  const ready = !!text.trim() && !busy

  async function revise(pasted?: string) {
    const instruction = text.trim()
    const done = await run('revise', () => api.reviseSimulation(sim.course, sim.slug, {
      instruction, target, accent: accent(), ...(pasted !== undefined ? { reply: pasted } : {}),
    }), (s) => s.fixed?.length ? `Simulation modifiée (l'IA a aussi corrigé ${s.fixed.length} erreur${s.fixed.length > 1 ? 's' : ''})` : 'Simulation modifiée')
    if (done) { setText(''); setReply(''); setPasting(false) }
  }
  async function copyPrompt() {
    setCopying(true)
    try {
      const r = await api.revisePrompt(sim.course, sim.slug, { instruction: text, target, accent: accent() })
      await navigator.clipboard.writeText(r.prompt)
      setPasting(true)
      toast.success('Prompt copié : collez-le dans votre IA, puis sa réponse ci-dessous')
    } catch (e) { toast.error((e as Error).message) } finally { setCopying(false) }
  }
  async function restore(id: string, label: string) {
    if (!(await ask({ title: 'Revenir à cette version ?', description: `${label || 'Version précédente'}. La version actuelle reste dans l'historique : vous pourrez y revenir.`, confirmLabel: 'Revenir' }))) return
    await run('restore', () => api.restoreSimulation(sim.course, sim.slug, id), 'Version précédente rétablie')
  }
  const when = (at: string) => { const d = new Date(at); return isNaN(+d) ? at : d.toLocaleString('fr-CA', { dateStyle: 'medium', timeStyle: 'short' }) }

  return (
    <div className="space-y-3 rounded-lg border bg-muted/30 p-3">
      <div className="text-sm"><span className="inline-flex items-center gap-2 whitespace-nowrap font-medium"><MessageSquarePlus className="h-4 w-4 text-primary" />Modifier avec l'IA</span>
        <span className="text-muted-foreground"> · ce n'est pas ce que vous vouliez ? Dites ce qu'il faut changer dans {what}.</span></div>
      <Textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} aria-label="Consigne pour l'IA"
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && ready && ai) { e.preventDefault(); revise() } }}
        placeholder="Ex. : rends le camion plus gros ; ajoute un vecteur de friction ; affiche l'énergie cinétique en direct ; ralentis l'animation." />
      <div className="flex flex-wrap items-center gap-2">
        {ai && <Button size="sm" onClick={() => revise()} disabled={!ready}>
          {busy === 'revise' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Bot className="h-4 w-4" />}{busy === 'revise' ? 'Modification…' : 'Modifier avec l\'IA'}</Button>}
        <Button size="sm" variant={ai ? 'ghost' : 'outline'} onClick={copyPrompt} disabled={!ready || copying}>
          {copying ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardCopy className="h-4 w-4" />}Copier le prompt (autre IA)</Button>
        {sim.history.length > 0 && <Button size="sm" variant="ghost" className="ml-auto" onClick={() => setShowHistory(!showHistory)}>
          <History className="h-4 w-4" />Versions précédentes ({sim.history.length})</Button>}
      </div>
      {busy === 'revise' && <p className="text-xs text-muted-foreground">L'IA modifie le code actuel (sans repartir de zéro), puis l'app le vérifie{target === 'scene' ? ' et rend un brouillon' : ''}. La version actuelle est gardée dans l'historique.</p>}
      {pasting && <div className="space-y-2">
        <Textarea rows={4} value={reply} onChange={(e) => setReply(e.target.value)} className="font-mono text-xs" aria-label="Réponse de l'IA"
          placeholder="Collez ici la réponse de l'IA : ```html … ``` (ou ```python … ```) et ```yaml … ```" />
        <Button size="sm" variant="outline" onClick={() => revise(reply)} disabled={!reply.trim() || !text.trim() || !!busy}>
          {busy === 'revise' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}Utiliser cette réponse</Button>
      </div>}
      {sim.revisions.length > 0 && <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span className="text-muted-foreground">Consignes déjà données :</span>
        {sim.revisions.slice(-6).map((r, i) => <span key={i} title={when(r.at)} className="max-w-[18rem] truncate rounded-md bg-background px-2 py-0.5 ring-1 ring-border">{r.instruction}</span>)}
      </div>}
      {showHistory && sim.history.length > 0 && <ul className="divide-y rounded-lg border bg-background text-sm">
        {sim.history.map((h) => (
          <li key={h.id} className="flex items-center gap-3 px-3 py-2">
            <span className="w-36 shrink-0 text-xs text-muted-foreground">{when(h.at)}</span>
            <span className="min-w-0 flex-1 truncate">{h.label || 'Version précédente'}</span>
            <Button size="sm" variant="ghost" onClick={() => restore(h.id, h.label)} disabled={!!busy}>
              {busy === 'restore' ? <Loader2 className="h-4 w-4 animate-spin" /> : <RotateCcw className="h-4 w-4" />}Revenir</Button>
          </li>))}
      </ul>}
    </div>
  )
}

function ErrorBox({ title, text, onFix, busy, ai }: { title: string; text: string; onFix: () => void; busy: boolean; ai: boolean }) {
  return (
    <div className="rounded-lg border border-warning/40 bg-warning/5 p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <AlertTriangle className="h-4 w-4 text-warning" /><span className="font-medium">{title}</span>
        <div className="ml-auto flex gap-2">
          {ai && <Button size="sm" onClick={onFix} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Bot className="h-4 w-4" />}Corriger avec l'IA</Button>}
          <Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(text).then(() => toast.success('Erreur copiée'))}><ClipboardCopy className="h-4 w-4" />Copier</Button>
        </div>
      </div>
      <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-xs text-muted-foreground">{text}</pre>
    </div>
  )
}
