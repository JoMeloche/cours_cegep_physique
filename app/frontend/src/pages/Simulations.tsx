import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Bot, Clapperboard, ClipboardCopy, Code2, Download, FileCode2, Loader2, Lock, Plus, Save, Search, Sparkles, Trash2, Unlock, Wand2 } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import { useConfirm } from '@/components/ui/confirm'
import { api, type SimInfo, type SimMeta, type SimParam, type SimSummary, type SimTemplate } from '@/lib/api'
import { cn } from '@/lib/utils'

const CUSTOM = 'custom'
const NAME_RE = /^[A-Za-z0-9_-]+$/
type Kind = 'html' | 'manim'
interface Draft { original_id: string | null; course: string; name: string; meta: SimMeta }

function slug(s: string) {
  return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 50)
}
function defaults(t: SimTemplate): Record<string, number | string | boolean> {
  return Object.fromEntries(t.params.map((p) => [p.name, p.default]))
}
/** The accent color of the teacher's theme, so the pages look like the app. */
function accent(): string {
  const v = getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()
  return /^#[0-9a-f]{6}$/i.test(v) ? v : ''
}
function save(blob: Blob, name: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob); a.download = name; a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 30_000)
}
const fr = (x: number) => String(Number(x.toPrecision(4))).replace('.', ',')

export default function Simulations() {
  const [params, setParams] = useSearchParams()
  const [info, setInfo] = useState<SimInfo | null>(null)
  const [courses, setCourses] = useState<{ code: string; title: string }[]>([])
  const [course, setCourse] = useState('')
  const [items, setItems] = useState<SimSummary[] | null>(null)
  const [search, setSearch] = useState('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [page, setPage] = useState<string>('')
  const [pageError, setPageError] = useState('')
  const [video, setVideo] = useState<{ url: string; name: string } | null>(null)
  const [quality, setQuality] = useState('l')
  const [reload, setReload] = useState(0)
  const [confirmDialog, ask] = useConfirm()
  const selected = params.get('id')

  useEffect(() => {
    Promise.all([api.simInfo(), api.courses()]).then(([i, cs]) => {
      setInfo(i)
      const list = cs.map((c) => ({ code: c.code, title: c.full_title ?? c.title ?? '' }))
      setCourses(list)
      const codes = list.map((c) => c.code)
      const fromId = selected?.split('/')[0]
      setCourse((c) => c || (fromId && codes.includes(fromId) ? fromId : codes.find((x) => x.includes('SN3')) ?? codes[0] ?? ''))
    }).catch((e) => toast.error(e.message))
  }, [])

  useEffect(() => {
    if (!course) return
    setItems(null)
    api.simulations(course).then((r) => setItems(r.items)).catch((e) => toast.error(e.message))
  }, [course, reload])

  useEffect(() => {
    if (!selected) return
    if (draft?.original_id === selected) return
    api.simulation(selected).then((s) => { setDraft({ original_id: s.id, course: s.course, name: s.name, meta: s.meta }); setDirty(false); setVideo(null) })
      .catch((e) => { toast.error(e.message); setParams({}) })
  }, [selected])

  const template = useMemo(() => info?.templates.find((t) => t.key === draft?.meta.template) ?? null, [info, draft?.meta.template])
  const custom = draft?.meta.template === CUSTOM
  const payload = draft ? { course: draft.course, name: draft.name || 'apercu', meta: draft.meta, accent: accent() } : null

  // Preview: the page as it stands, a moment after the last change.
  const lastReq = useRef(0)
  useEffect(() => {
    if (!payload) { setPage(''); return }
    if (custom && !draft?.meta.html?.trim()) { setPage(''); setPageError(''); return }
    const id = ++lastReq.current
    const h = setTimeout(() => {
      api.simPage({ ...payload, meta: { ...payload.meta, title: payload.meta.title || 'Aperçu' } })
        .then((r) => { if (id === lastReq.current) { setPage(r.url); setPageError('') } })
        .catch((e) => { if (id === lastReq.current) setPageError(e.message) })
    }, 400)
    return () => clearTimeout(h)
  }, [JSON.stringify(draft?.meta), draft?.course])

  const shown = useMemo(() => {
    const f = search.trim().toLowerCase()
    return (items ?? []).filter((s) => !f || `${s.title} ${s.template_title} ${s.topic} ${s.tags.join(' ')}`.toLowerCase().includes(f))
  }, [items, search])

  function patch(m: Partial<SimMeta>) {
    setDraft((d) => (d ? { ...d, meta: { ...d.meta, ...m } } : d)); setDirty(true)
  }
  async function leave(): Promise<boolean> {
    return !dirty || ask({ title: 'Quitter sans enregistrer ?', description: 'Les changements à cette simulation seront perdus.', confirmLabel: 'Quitter', danger: true })
  }
  async function start(t: SimTemplate | null) {
    if (!(await leave())) return
    setParams({}); setVideo(null)
    setDraft({
      original_id: null, course, name: '',
      meta: t ? { title: t.title, template: t.key, values: defaults(t), locked: [], show_info: true, instructions: '' }
        : { title: '', template: CUSTOM, show_info: true, instructions: '', html: '', manim: '' },
    })
    setDirty(true)
  }
  async function open(id: string) {
    if (id === draft?.original_id || !(await leave())) return
    setDirty(false); setParams({ id })
  }

  async function doSave() {
    if (!draft) return
    const name = draft.name.trim() || slug(draft.meta.title)
    if (!draft.meta.title.trim()) return toast.error('Donnez un titre à la simulation')
    if (!NAME_RE.test(name)) return toast.error('Nom de fichier : lettres, chiffres, - et _ seulement')
    setBusy('save')
    try {
      const r = await api.saveSimulation({ course: draft.course, name, meta: draft.meta, original_id: draft.original_id })
      setDraft({ original_id: r.id, course: r.course, name: r.name, meta: r.meta }); setDirty(false)
      setParams({ id: r.id }); setReload((x) => x + 1)
      toast.success('Simulation enregistrée')
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  async function doDelete() {
    if (!draft?.original_id) { setDraft(null); setDirty(false); return }
    if (!(await ask({ title: `Supprimer « ${draft.meta.title} » ?`, confirmLabel: 'Supprimer', danger: true }))) return
    try {
      await api.deleteSimulation(draft.original_id)
      setDraft(null); setDirty(false); setParams({}); setReload((x) => x + 1)
      toast.success('Simulation supprimée')
    } catch (e) { toast.error((e as Error).message) }
  }
  const fileBase = () => draft?.name || slug(draft?.meta.title || '') || 'simulation'
  async function run(label: string, f: () => Promise<void>) {
    setBusy(label)
    try { await f() } catch (e) { toast.error((e as Error).message, { duration: 10_000 }) } finally { setBusy(null) }
  }
  const downloadHtml = () => run('html', async () => save(await api.simHtmlFile(payload!), `${fileBase()}.html`))
  const downloadScript = () => run('script', async () => save(await api.simScript(payload!), `${fileBase()}.py`))
  const makeVideo = () => run('video', async () => {
    const blob = await api.simVideo({ ...payload!, quality })
    if (video) URL.revokeObjectURL(video.url)
    setVideo({ url: URL.createObjectURL(blob), name: `${fileBase()}.mp4` })
  })
  /** A model becomes a custom simulation: its page and its manim scene, to change freely (or with an AI). */
  const toCode = () => run('code', async () => {
    const [p, s] = await Promise.all([api.simPage(payload!), api.simScript(payload!).then((b) => b.text())])
    patch({ template: CUSTOM, html: p.html, manim: s, values: undefined, locked: undefined })
    toast.success('Le code est prêt à modifier')
  })

  const hasManim = !!draft && (!custom || !!draft.meta.manim?.trim())
  const canRender = !!info?.manim && (!custom || info.custom_video)

  return (
    <div>
      {confirmDialog}
      <PageHeader title="Simulations"
        subtitle="Des pages interactives et des vidéos manim pour montrer un phénomène en classe ou sur Moodle."
        actions={<>
          <Select value={course} onChange={async (c) => { if (await leave()) { setCourse(c); setDraft(null); setDirty(false); setParams({}) } }}
            options={courses.map((c) => ({ value: c.code, label: c.code }))} className="w-44" aria-label="Cours" />
          <Button onClick={async () => { if (await leave()) { setDraft(null); setDirty(false); setParams({}) } }} variant="outline"><Plus className="h-4 w-4" />Nouvelle simulation</Button>
        </>} />

      <div className="grid gap-6 p-4 sm:p-6 lg:grid-cols-[280px_minmax(0,1fr)] lg:p-8">
        <Card className="h-fit">
          <CardHeader title="Mes simulations" description={course} />
          <CardBody className="space-y-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Chercher" className="pl-8" aria-label="Chercher" />
            </div>
            {items === null ? <div className="py-6 text-center text-sm text-muted-foreground"><Loader2 className="mx-auto h-4 w-4 animate-spin" /></div>
              : shown.length === 0 ? <p className="py-4 text-sm text-muted-foreground">Aucune simulation pour ce cours. Choisissez un modèle à droite.</p>
              : <ul className="-mx-1 space-y-0.5">{shown.map((s) => (
                <li key={s.id}>
                  <button onClick={() => open(s.id)} className={cn('w-full rounded-lg px-2.5 py-2 text-left text-sm hover:bg-muted cursor-pointer', draft?.original_id === s.id && 'bg-accent text-primary')}>
                    <div className="truncate font-medium">{s.title}</div>
                    <div className="truncate text-xs text-muted-foreground">{s.template_title}</div>
                  </button>
                </li>))}</ul>}
          </CardBody>
        </Card>

        {!draft ? <Gallery info={info} onPick={start} /> : (
          <div className="min-w-0 space-y-6">
            <Card>
              <CardHeader title={draft.original_id ? draft.meta.title || 'Simulation' : 'Nouvelle simulation'}
                description={custom ? 'Sur mesure' : template ? `${template.title} · ${template.topic}` : ''}
                action={<div className="flex flex-wrap gap-2">
                  <Button onClick={doSave} disabled={busy === 'save'}>{busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}Enregistrer</Button>
                  <Button variant="ghost" onClick={doDelete} aria-label="Supprimer"><Trash2 className="h-4 w-4" /></Button>
                </div>} />
              <CardBody className="grid gap-4 sm:grid-cols-2">
                <Field label="Titre"><Input value={draft.meta.title} onChange={(e) => patch({ title: e.target.value })} placeholder="Ex. : Le ressort de la balance" /></Field>
                <Field label="Nom du fichier" hint={draft.original_id ? undefined : 'Tiré du titre si vide.'}>
                  <Input value={draft.name} placeholder={slug(draft.meta.title) || 'masse_ressort'} onChange={(e) => { setDraft({ ...draft, name: e.target.value }); setDirty(true) }} />
                </Field>
                <Field label="Consignes aux élèves (en haut de la page)" className="sm:col-span-2">
                  <Textarea value={draft.meta.instructions ?? ''} onChange={(e) => patch({ instructions: e.target.value })} rows={2}
                    placeholder="Ex. : Doublez la masse. Que devient la période ? Vérifiez avec T = 2π√(m/k)." />
                </Field>
                {!custom && <label className="flex items-center gap-2 text-sm sm:col-span-2">
                  <Switch checked={draft.meta.show_info !== false} onChange={(v) => patch({ show_info: v })} aria-label="Afficher les valeurs calculées" />
                  Afficher les valeurs calculées (période, fréquence…) aux élèves
                </label>}
              </CardBody>
            </Card>

            {template && <ParamsCard template={template} meta={draft.meta} patch={patch} />}
            {custom && <AiCard info={info} course={draft.course} meta={draft.meta} patch={patch} />}

            <Card>
              <CardHeader title="Aperçu" description={custom && !draft.meta.html?.trim() ? undefined : 'La page telle que les élèves la verront.'}
                action={<div className="flex flex-wrap gap-2">
                  {!custom && <Button variant="ghost" size="sm" onClick={toCode} disabled={!!busy}><Code2 className="h-4 w-4" />Modifier le code</Button>}
                  <Button variant="outline" size="sm" onClick={downloadHtml} disabled={!page || !!busy}>{busy === 'html' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}Page HTML</Button>
                </div>} />
              <CardBody>
                {pageError ? <p className="text-sm text-danger">{pageError}</p>
                  : page ? <iframe title="Aperçu de la simulation" src={page} sandbox="allow-scripts" className="h-[780px] w-full rounded-lg border bg-white" />
                  : <p className="text-sm text-muted-foreground">{custom ? 'Pas encore de page HTML : créez-la avec une IA ou collez son code ci-dessus.' : 'Préparation…'}</p>}
                <p className="mt-2 text-xs text-muted-foreground">Le fichier .html fonctionne seul, sans internet : déposez-le sur Moodle (Ressource › Fichier) ou ouvrez-le en classe.</p>
              </CardBody>
            </Card>

            {hasManim && (
              <Card>
                <CardHeader title="Vidéo manim" description={info?.manim ? 'Une animation MP4 à projeter ou à mettre dans vos diapositives.' : 'manim n\'est pas installé ici : téléchargez le script et produisez la vidéo sur votre ordinateur.'} />
                <CardBody className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2">
                    {canRender && <>
                      <Segmented value={quality} onChange={setQuality} aria-label="Qualité"
                        options={Object.entries(info?.qualities ?? {}).map(([value, label]) => ({ value, label }))} />
                      <Button onClick={makeVideo} disabled={!!busy}>{busy === 'video' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Clapperboard className="h-4 w-4" />}{busy === 'video' ? 'Production… (jusqu\'à une minute)' : 'Produire la vidéo'}</Button>
                    </>}
                    <Button variant="outline" onClick={downloadScript} disabled={!!busy}><FileCode2 className="h-4 w-4" />Script .py</Button>
                  </div>
                  {custom && info?.manim && !info.custom_video && <p className="text-xs text-muted-foreground">Sur le serveur, seules les simulations faites d'un modèle deviennent des vidéos ; une scène sur mesure se produit sur votre ordinateur.</p>}
                  {!info?.manim && <p className="text-xs text-muted-foreground">Pour la produire : <code className="rounded bg-muted px-1">pip install manim</code> puis <code className="rounded bg-muted px-1">manim -pqm {fileBase()}.py Simulation</code>. Le chemin de manim se règle aussi dans Paramètres (<code>manim_path</code>).</p>}
                  {video && <div className="space-y-2">
                    <video src={video.url} controls className="w-full rounded-lg border bg-black" />
                    <a href={video.url} download={video.name} className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"><Download className="h-4 w-4" />Télécharger {video.name}</a>
                  </div>}
                </CardBody>
              </Card>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

function Gallery({ info, onPick }: { info: SimInfo | null; onPick: (t: SimTemplate | null) => void }) {
  if (!info) return <div className="py-10 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin text-muted-foreground" /></div>
  return (
    <div className="min-w-0 space-y-4">
      <div>
        <h2 className="text-lg font-semibold">Partir d'un modèle</h2>
        <p className="text-sm text-muted-foreground">Chaque modèle donne une page interactive et une vidéo manim avec les mêmes paramètres.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {info.templates.map((t) => (
          <button key={t.key} onClick={() => onPick(t)} className="group rounded-xl border bg-card p-4 text-left shadow-xs transition hover:border-primary/50 hover:shadow-sm cursor-pointer">
            <Badge tone="primary">{t.topic}</Badge>
            <div className="mt-2 font-medium group-hover:text-primary">{t.title}</div>
            <p className="mt-1 line-clamp-3 text-sm text-muted-foreground">{t.description}</p>
          </button>
        ))}
        <button onClick={() => onPick(null)} className="group rounded-xl border border-dashed bg-card p-4 text-left transition hover:border-primary/50 cursor-pointer">
          <Badge><Sparkles className="mr-1 inline h-3 w-3" />IA</Badge>
          <div className="mt-2 font-medium group-hover:text-primary">Sur mesure</div>
          <p className="mt-1 text-sm text-muted-foreground">Décrivez ce que vous voulez montrer : une IA écrit la page HTML ou la scène manim.</p>
        </button>
      </div>
    </div>
  )
}

function ParamsCard({ template, meta, patch }: { template: SimTemplate; meta: SimMeta; patch: (m: Partial<SimMeta>) => void }) {
  const values = { ...Object.fromEntries(template.params.map((p) => [p.name, p.default])), ...(meta.values ?? {}) }
  const locked = new Set(meta.locked ?? [])
  const set = (name: string, v: number | string | boolean) => patch({ values: { ...values, [name]: v } })
  const toggle = (name: string) => { const s = new Set(locked); if (s.has(name)) s.delete(name); else s.add(name); patch({ locked: [...s] }) }
  return (
    <Card>
      <CardHeader title="Paramètres de départ" description="Les valeurs à l'ouverture de la page et dans la vidéo. Le cadenas empêche les élèves de changer une valeur." />
      <CardBody className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
        {template.params.map((p) => (
          <ParamRow key={p.name} p={p} value={values[p.name]} locked={locked.has(p.name)} onChange={(v) => set(p.name, v)} onLock={() => toggle(p.name)} />
        ))}
      </CardBody>
    </Card>
  )
}

function ParamRow({ p, value, locked, onChange, onLock }: { p: SimParam; value: unknown; locked: boolean; onChange: (v: number | string | boolean) => void; onLock: () => void }) {
  const lock = (
    <button onClick={onLock} title={locked ? 'Les élèves ne peuvent pas changer cette valeur' : 'Les élèves peuvent changer cette valeur'}
      aria-label={`${locked ? 'Déverrouiller' : 'Verrouiller'} ${p.label}`} className={cn('rounded-md p-1 hover:bg-muted cursor-pointer', locked ? 'text-primary' : 'text-muted-foreground/60')}>
      {locked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
    </button>
  )
  if (p.type === 'bool') {
    return <label className="flex items-center gap-2 text-sm"><Switch checked={!!value} onChange={onChange} aria-label={p.label} /><span className="flex-1">{p.label}</span>{lock}</label>
  }
  if (p.type === 'choice') {
    return <div><div className="mb-1 flex items-center justify-between text-sm"><span>{p.label}</span>{lock}</div>
      <Select value={String(value)} onChange={onChange} options={p.options} aria-label={p.label} /></div>
  }
  const n = Number(value)
  return (
    <div>
      <div className="mb-1 flex items-center justify-between gap-2 text-sm">
        <span>{p.label}</span>
        <span className="flex items-center gap-1"><span className="font-medium tabular-nums text-primary">{fr(n)}{p.unit ? ` ${p.unit}` : ''}</span>{lock}</span>
      </div>
      <input type="range" min={p.min} max={p.max} step={p.step} value={n} onChange={(e) => onChange(Number(e.target.value))}
        className="w-full accent-[var(--primary)]" aria-label={p.label} />
    </div>
  )
}

function AiCard({ info, course, meta, patch }: { info: SimInfo | null; course: string; meta: SimMeta; patch: (m: Partial<SimMeta>) => void }) {
  const [kind, setKind] = useState<Kind>('html')
  const [request, setRequest] = useState('')
  const [reply, setReply] = useState('')
  const [busy, setBusy] = useState<'local' | 'prompt' | 'parse' | null>(null)
  const current = (kind === 'html' ? meta.html : meta.manim) ?? ''
  const body = () => ({ kind, request, course, accent: accent(), current })
  async function local() {
    setBusy('local')
    try { const r = await api.simAiLocal(body()); patch(kind === 'html' ? { html: r.code } : { manim: r.code }); toast.success('Code reçu : vérifiez l\'aperçu') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  async function copyPrompt() {
    setBusy('prompt')
    try { const r = await api.simAiPrompt(body()); await navigator.clipboard.writeText(r.prompt); toast.success('Prompt copié : collez-le dans votre IA, puis sa réponse ici') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  async function parse() {
    setBusy('parse')
    try { const r = await api.simAiParse({ kind, reply }); patch(kind === 'html' ? { html: r.code } : { manim: r.code }); setReply(''); toast.success('Code ajouté') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  return (
    <Card>
      <CardHeader title="Créer avec une IA" description="Vérifiez toujours la physique d'une simulation écrite par une IA avant de la montrer."
        action={<Segmented value={kind} onChange={setKind} aria-label="Type de code" options={[{ value: 'html', label: 'Page HTML' }, { value: 'manim', label: 'Scène manim' }]} />} />
      <CardBody className="space-y-4">
        <Field label={current.trim() ? 'Ce qu\'il faut changer' : 'Ce que la simulation doit montrer'}>
          <Textarea value={request} onChange={(e) => setRequest(e.target.value)} rows={3}
            placeholder={current.trim() ? 'Ex. : ajoute un curseur pour le frottement et le graphique de l\'énergie.' : 'Ex. : un circuit RC qui se charge ; curseurs R, C et V ; graphique de q(t) et de i(t) ; constante de temps affichée.'} />
        </Field>
        <div className="flex flex-wrap gap-2">
          {info?.local_ai && <Button onClick={local} disabled={!request.trim() || !!busy}>{busy === 'local' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Bot className="h-4 w-4" />}Avec l'IA locale{info.model ? ` (${info.model})` : ''}</Button>}
          <Button variant={info?.local_ai ? 'outline' : 'default'} onClick={copyPrompt} disabled={!request.trim() || !!busy}><ClipboardCopy className="h-4 w-4" />Copier le prompt pour une autre IA</Button>
        </div>
        <Field label="Réponse de l'IA (collez-la ici)">
          <Textarea value={reply} onChange={(e) => setReply(e.target.value)} rows={3} className="font-mono text-xs" placeholder="```html …```" />
        </Field>
        <Button variant="outline" onClick={parse} disabled={!reply.trim() || !!busy}><Wand2 className="h-4 w-4" />Utiliser cette réponse</Button>
        <Field label={kind === 'html' ? 'Code de la page HTML' : 'Code de la scène manim (class Simulation)'}>
          <Textarea value={current} onChange={(e) => patch(kind === 'html' ? { html: e.target.value } : { manim: e.target.value })}
            rows={12} spellCheck={false} className="font-mono text-xs" />
        </Field>
      </CardBody>
    </Card>
  )
}
