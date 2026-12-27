import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Building2, CheckCircle2, Cpu, FileCode2, FolderOpen, GraduationCap, KeyRound, Loader2, Palette, Plus, Save, Sparkles, Trash2, UserRound, XCircle } from 'lucide-react'
import { PageHeader } from '@/App'
import { BackupCard } from '@/components/BackupCard'
import { GabaritsCard } from '@/components/GabaritsCard'
import { LatexEditor } from '@/components/LatexEditor'
import { CoursesEditor, LogoEditor, ProfessorsEditor, bankFoldersOf } from '@/components/ConfigEditors'
import { Button } from '@/components/ui/button'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { AppearanceCard, SchoolIdentityCard } from '@/components/AppearanceCards'
import { UpdateCard } from '@/components/UpdateCard'
import { DownloadMyWorkCard, ServerCard } from '@/components/ServerCard'
import { Field, Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { api, authApi, type AdaptOptions, type Config, type ExportsLocation, type PrintOptions } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { PasswordInput, passwordHint } from '@/pages/Auth'
import { cn, fileBaseName, sessionCode } from '@/lib/utils'
import { correction, DOCS_URL, type CorrectionSettings } from '@/lib/correction'

/** The subsections of Paramètres, in the order of the side menu. `?section=` opens one (old links: correction → ia). */
const SECTIONS = [
  { key: 'general', label: 'Général', icon: Palette, hint: 'Apparence de l’application.' },
  { key: 'etablissement', label: 'Établissement et cours', icon: Building2, hint: 'Établissement, professeurs, cours, noms des fichiers et sessions.' },
  { key: 'examens', label: 'Examens', icon: GraduationCap, hint: 'Page couverture et ce qui accompagne chaque examen.' },
  { key: 'gabarits', label: 'Gabarits', icon: FileCode2, hint: 'Gabarits LaTeX de chaque type de document.' },
  { key: 'latex', label: 'LaTeX et génération', icon: Cpu, hint: 'Installation LaTeX, marge de temps et nombre de versions.' },
  { key: 'sauvegarde', label: 'Fichiers et sauvegarde', icon: FolderOpen, hint: 'Dossier des fichiers produits, sauvegardes et synchronisation.' },
  { key: 'ia', label: 'IA locale', icon: Sparkles, hint: 'Serveur Ollama et modèles pour la correction et l’importation.' },
  { key: 'compte', label: 'Mon compte', icon: UserRound, hint: 'Mot de passe.' },
] as const
type SectionKey = typeof SECTIONS[number]['key']
const ALIASES: Record<string, SectionKey> = { correction: 'ia', cours: 'etablissement', comptes: 'compte' }

const MONTHS = ['jan', 'fév', 'mar', 'avr', 'mai', 'juin', 'juil', 'août', 'sep', 'oct', 'nov', 'déc']

export default function Settings() {
  const [cfg, setCfg] = useState<Config | null>(null)
  const [health, setHealth] = useState<{ root: string; latex: string | null; version: string; desktop: boolean; latex_locked?: boolean } | null>(null)
  const [saved, setSaved] = useState('')
  const { state: auth } = useAuth()
  const [folders, setFolders] = useState<string[]>([])
  const [params, setParams] = useSearchParams()
  const [gabaritsDirty, setGabaritsDirty] = useState(false)
  useEffect(() => {
    api.config().then((c) => { setCfg(c); setSaved(JSON.stringify(c)) }); api.health().then(setHealth)
    api.courses().then((cs) => setFolders(cs.filter((c) => c.topics.length).map((c) => c.code)))
  }, [])
  const dirty = !!cfg && saved !== '' && JSON.stringify(cfg) !== saved
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])
  if (!cfg) return null
  const set = (patch: Partial<Config>) => setCfg({ ...cfg, ...patch })
  const today = new Date()
  const firstCourse = Object.keys(cfg.courses)[0] ?? '203-NYA-05'
  const preview = fileBaseName(cfg.naming.file_pattern, { course: firstCourse, exam: 1, session: sessionCode(today, cfg.sessions), version: 1, date: today })

  async function save() {
    try { const c = await api.saveConfig({ ...cfg!, professors: cfg!.professors.filter((p) => p.trim()) }); setCfg(c); setSaved(JSON.stringify(c)); setHealth(await api.health()); window.dispatchEvent(new Event('examgen:config-saved')); toast.success('Paramètres enregistrés') } catch (e) { toast.error((e as Error).message) }
  }

  function monthOwner(m: number) { return Object.entries(cfg!.sessions).find(([, ms]) => ms.includes(m))?.[0] ?? '' }
  function setMonth(m: number, letter: string) {
    const s: Record<string, number[]> = {}
    for (const [k, ms] of Object.entries(cfg!.sessions)) s[k] = ms.filter((x) => x !== m)
    if (letter) s[letter] = [...(s[letter] ?? []), m].sort((a, b) => a - b)
    set({ sessions: s })
  }
  const letters = Object.keys(cfg.sessions)

  const visible = SECTIONS.filter((x) => x.key !== 'compte' || auth.user)
  const asked = params.get('section') ?? ''
  const section: SectionKey = visible.find((x) => x.key === (ALIASES[asked] ?? asked))?.key ?? 'general'
  const current = SECTIONS.find((x) => x.key === section)!
  const go = (key: SectionKey) => { setParams({ section: key }, { replace: true }); window.scrollTo({ top: 0 }) }
  const isAdmin = !auth.enabled || auth.user?.role === 'admin'

  return (
    <div>
      <PageHeader title="Paramètres"
        subtitle={health?.desktop ? <span className="break-all font-mono text-xs">Bibliothèque : {health.root}</span> : 'Établissement, cours, gabarits des documents, sauvegarde et IA locale.'}
        actions={<>
          {dirty && <span className="text-sm text-warning" role="status">Modifications non enregistrées</span>}
          <Button onClick={save} disabled={!dirty}><Save className="h-4 w-4" />Enregistrer</Button>
        </>} />
      <div className="flex flex-col gap-6 p-4 sm:p-6 lg:flex-row lg:p-8">
        <nav aria-label="Sections des paramètres" className="-mx-4 shrink-0 overflow-x-auto px-4 sm:mx-0 sm:px-0 lg:sticky lg:top-28 lg:w-56 lg:self-start">
          <ul className="flex gap-1 lg:flex-col">
            {visible.map((x) => (
              <li key={x.key}>
                <button type="button" onClick={() => go(x.key)} aria-current={section === x.key ? 'page' : undefined}
                  className={cn('flex w-full cursor-pointer items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-left text-sm transition-colors',
                    section === x.key ? 'bg-accent font-medium text-primary' : 'text-muted-foreground hover:bg-muted hover:text-foreground')}>
                  <x.icon className="h-4 w-4 shrink-0" aria-hidden />{x.label}
                  {x.key === 'gabarits' && gabaritsDirty && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-warning" title="Gabarit non enregistré" />}
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <div className="min-w-0 flex-1 space-y-6">
          <div>
            <h2 className="text-lg font-semibold">{current.label}</h2>
            <p className="text-sm text-muted-foreground">{current.hint}</p>
          </div>
          {section === 'general' && <div className="grid gap-6 xl:grid-cols-2">
            <AppearanceCard />
            {health?.desktop && <UpdateCard />}
            {isAdmin && <SchoolIdentityCard />}
          </div>}

          {section === 'etablissement' && <>
            <div className="grid gap-6 xl:grid-cols-2">
              <Card>
                <CardHeader title="Établissement et professeurs" />
                <CardBody className="space-y-4">
                  <Field label="Établissement"><Input value={cfg.school} onChange={(e) => set({ school: e.target.value })} /></Field>
                  <Field label="Logo (page couverture)"><LogoEditor value={cfg.logo} onChange={(logo) => set({ logo })} /></Field>
                  <Field label="Professeurs"><ProfessorsEditor value={cfg.professors} onChange={(professors) => set({ professors })} /></Field>
                  <Field label="Professeur par défaut">
                    <Select value={cfg.default_professor} onChange={(v) => set({ default_professor: v })} options={cfg.professors.filter(Boolean).map((p) => ({ value: p, label: p }))} />
                  </Field>
                </CardBody>
              </Card>

              <Card>
                <CardHeader title="Noms des fichiers et sessions" />
                <CardBody className="space-y-4">
                  <Field label="Modèle de nom de fichier" hint={<>Variables : {'{course} {exam} {session} {version} {date} {year}'}</>}>
                    <Input className="font-mono text-sm" value={cfg.naming.file_pattern} onChange={(e) => set({ naming: { ...cfg.naming, file_pattern: e.target.value } })} />
                  </Field>
                  <div className="rounded-lg bg-muted px-3 py-2 font-mono text-xs">{preview}.pdf · {preview}{cfg.naming.solution_suffix}.pdf</div>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <Field label="Suffixe solution"><Input value={cfg.naming.solution_suffix} onChange={(e) => set({ naming: { ...cfg.naming, solution_suffix: e.target.value } })} /></Field>
                    <Field label="Mot « Examen »"><Input value={cfg.naming.exam_label} onChange={(e) => set({ naming: { ...cfg.naming, exam_label: e.target.value } })} /></Field>
                    <Field label="Mot « Version »"><Input value={cfg.naming.version_label} onChange={(e) => set({ naming: { ...cfg.naming, version_label: e.target.value } })} /></Field>
                  </div>
                  <Field label="Lettre de session par mois" hint="Ex. A = automne, H = hiver, E = été. Ajoutez une lettre si votre cégep en utilise d'autres.">
                    <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">
                      {MONTHS.map((mn, i) => (
                        <div key={mn} className="flex flex-col items-center gap-1 rounded-lg border p-1.5">
                          <span className="text-[11px] text-muted-foreground">{mn}</span>
                          <select aria-label={`Lettre de session pour ${mn}`} className="w-full cursor-pointer rounded-md bg-muted text-center text-sm" value={monthOwner(i + 1)} onChange={(e) => setMonth(i + 1, e.target.value)}>
                            <option value="">–</option>
                            {letters.map((l) => <option key={l} value={l}>{l}</option>)}
                          </select>
                        </div>
                      ))}
                    </div>
                  </Field>
                  <div className="flex flex-wrap items-center gap-2">
                    {letters.map((l) => (
                      <span key={l} className="flex items-center gap-1 rounded-md bg-muted px-2 py-1 text-xs">{l}
                        <button className="cursor-pointer" title={`Retirer la lettre ${l}`} aria-label={`Retirer la lettre ${l}`} onClick={() => { const s = { ...cfg.sessions }; delete s[l]; set({ sessions: s }) }}><Trash2 className="h-3 w-3" /></button>
                      </span>
                    ))}
                    <form className="flex gap-1" onSubmit={(e) => { e.preventDefault(); const v = (new FormData(e.currentTarget).get('l') as string || '').trim().toUpperCase(); if (v && !cfg.sessions[v]) set({ sessions: { ...cfg.sessions, [v]: [] } }); e.currentTarget.reset() }}>
                      <Input name="l" aria-label="Nouvelle lettre de session" className="h-7 w-14 px-2 text-xs" placeholder="P" maxLength={3} />
                      <Button size="sm" variant="ghost" type="submit"><Plus className="h-3.5 w-3.5" />Lettre</Button>
                    </form>
                  </div>
                </CardBody>
              </Card>
            </div>
            <Card className="xl:col-span-2">
              <CardHeader title="Cours" description="Le code imprimé et le titre apparaissent sur l’en-tête de l’examen ; le code imprimé sert aussi au nom des fichiers." />
              <CardBody><CoursesEditor value={cfg.courses} onChange={(courses) => set({ courses })} bankFolders={bankFoldersOf(cfg, folders)} /></CardBody>
            </Card>
          </>}

          {section === 'examens' && <>
            <Card className="xl:col-span-2">
              <CardHeader title="Page couverture" description="Texte LaTeX imprimé sous l'en-tête de chaque examen." />
              <CardBody className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-3 md:w-3/4">
                  <Field label="Mot « Professeur »"><Input value={cfg.cover.professor_label} onChange={(e) => set({ cover: { ...cfg.cover, professor_label: e.target.value } })} /></Field>
                  <Field label="Pluriel (plusieurs professeurs)" hint="Laissez vide pour ajouter un « s »."><Input value={cfg.cover.professors_label ?? ''} placeholder={`${cfg.cover.professor_label || 'Professeur'}s`} onChange={(e) => set({ cover: { ...cfg.cover, professors_label: e.target.value } })} /></Field>
                  <Field label="Mot « NOM »"><Input value={cfg.cover.name_label} onChange={(e) => set({ cover: { ...cfg.cover, name_label: e.target.value } })} /></Field>
                </div>
                <Field label="Consignes"><LatexEditor value={cfg.cover.instructions} onChange={(v) => set({ cover: { ...cfg.cover, instructions: v } })} minHeight="180px" /></Field>
                <Field label="Note en gras (sous le résumé)"><LatexEditor value={cfg.cover.note} onChange={(v) => set({ cover: { ...cfg.cover, note: v } })} minHeight="60px" /></Field>
              </CardBody>
            </Card>
            <PrintCard print={cfg.print ?? {}} onPrint={(p) => set({ print: { ...cfg.print, ...p } })}
              adapted={{ extra_time: 33, font_size: 14, sans: true, spacing: 1.5, one_per_page: true, ...cfg.adapted }} onAdapted={(a) => set({ adapted: a })} />
          </>}

          {section === 'gabarits' && <GabaritsCard onDirty={setGabaritsDirty} />}

          {section === 'latex' && <>
            <Card className="xl:col-span-2">
              <CardHeader title="LaTeX et génération" />
              <CardBody className="grid gap-4 md:grid-cols-2">
                <div className="space-y-4">
                  <div className="flex items-center gap-2 rounded-lg bg-muted p-3 text-sm">
                    {health?.latex ? <CheckCircle2 className="h-4 w-4 text-success" /> : <XCircle className="h-4 w-4 text-danger" />}
                    <span className="truncate font-mono text-xs">{health?.latex ?? 'Aucune installation LaTeX trouvée'}</span>
                  </div>
                  {health?.latex_locked
                    ? <p className="text-xs text-muted-foreground">Le serveur fournit LaTeX ; ce réglage n'est pas modifiable dans l'application web.</p>
                    : <Field label="Chemin de LaTeX (optionnel)" hint="Laisser vide pour utiliser le LaTeX inclus ou celui du système.">
                        <Input value={cfg.latex.path} onChange={(e) => set({ latex: { ...cfg.latex, path: e.target.value } })} placeholder="C:\…\bin\windows" />
                      </Field>}
                </div>
                <div className="grid grid-cols-2 gap-3 self-start">
                  <Field label="Marge de temps" hint="Temps visé = durée × (1 − marge)">
                    <Input type="number" step="0.05" min="0" max="0.6" value={cfg.time_margin} onChange={(e) => set({ time_margin: Number(e.target.value) })} />
                  </Field>
                  <Field label="Versions par défaut"><Input type="number" min="1" max="8" value={cfg.default_versions} onChange={(e) => set({ default_versions: Number(e.target.value) })} /></Field>
                </div>
              </CardBody>
            </Card>
          </>}

          {section === 'sauvegarde' && <>
            <SaveFolderCard layout={cfg.folder_layout || 'course/session/firstname'} onLayout={(folder_layout) => set({ folder_layout })}
              layoutDirty={dirty && cfg.folder_layout !== (JSON.parse(saved) as Config).folder_layout}
              example={{ course: firstCourse, session: sessionCode(today, cfg.sessions), teacher: cfg.default_professor || cfg.professors[0] || '' }} />
            <BackupCard />
            {auth.enabled ? <DownloadMyWorkCard /> : <ServerCard />}
          </>}

          {section === 'ia' && <>
            <CorrectionCard value={(cfg as Config & { correction?: CorrectionSettings }).correction}
              onChange={(c) => setCfg({ ...cfg, correction: c } as Config)} />
          </>}

          {section === 'compte' && auth.user && <AccountCard />}
        </div>
      </div>
    </div>
  )
}

export function AccountCard({ narrow }: { narrow?: boolean }) {
  const { state } = useAuth()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const hint = passwordHint(next)
  async function change(e: React.FormEvent) {
    e.preventDefault()
    if (next !== confirm) { toast.error('Les deux nouveaux mots de passe ne correspondent pas'); return }
    setBusy(true)
    try {
      await authApi.changePassword(current, next)
      setCurrent(''); setNext(''); setConfirm('')
      toast.success('Mot de passe changé. Vos autres sessions ont été fermées.')
    } catch (err) { toast.error((err as Error).message) } finally { setBusy(false) }
  }
  return (
    <Card className="xl:col-span-2">
      <CardHeader title="Mon compte" description={`${state.user!.name} · ${state.user!.email}${state.user!.role === 'admin' ? ' · administrateur' : state.user!.role === 'student' ? ' · étudiant' : ''}`} />
      <CardBody>
        <form onSubmit={change} className={narrow ? 'grid max-w-sm gap-4' : 'grid gap-4 md:grid-cols-4 md:items-end'}>
          <Field label="Mot de passe actuel"><PasswordInput autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
          <Field label="Nouveau mot de passe" hint={hint.text}><PasswordInput autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} /></Field>
          <Field label="Confirmer" hint={confirm && confirm !== next ? 'Ne correspond pas' : ' '}><PasswordInput autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} /></Field>
          <Button type="submit" className={narrow ? undefined : 'md:mb-5'} disabled={busy || !current || !hint.ok || next !== confirm}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}Changer le mot de passe
          </Button>
        </form>
      </CardBody>
    </Card>
  )
}

function PrintCard({ print, onPrint, adapted, onAdapted }: { print: PrintOptions; onPrint: (p: PrintOptions) => void; adapted: AdaptOptions; onAdapted: (a: AdaptOptions) => void }) {
  const rows: { key: keyof PrintOptions; label: string; hint: string }[] = [
    { key: 'footer', label: 'Pied de page', hint: '« 203-NYC-05 · Examen #1 … Version 2 · Page 3 de 7 » sur chaque page : une feuille détachée retrouve sa copie.' },
    { key: 'bareme_on_copy', label: 'Barème sur la copie', hint: '« Barème : a) 5 pts · b) 10 pts » sous chaque question qui a un barème. Il est toujours dans le solutionnaire.' },
    { key: 'answer_key', label: 'Clé de correction', hint: 'Une page avec les réponses finales de toutes les versions côte à côte.' },
    { key: 'seed_on_solution', label: 'Numéro de tirage sur le solutionnaire', hint: 'Pour refaire exactement le même examen plus tard.' },
  ]
  return (
    <Card className="xl:col-span-2">
      <CardHeader title="Avec chaque examen" description="Ce qui est produit avec les PDF de l'examen, et les réglages de départ des copies adaptées." />
      <CardBody className="grid gap-6 md:grid-cols-2">
        <div className="space-y-3">
          {rows.map((r) => (
            <label key={r.key} className="flex items-start gap-3">
              <Switch className="mt-0.5" checked={print[r.key] !== false} onChange={(v) => onPrint({ [r.key]: v })} aria-label={r.label} />
              <span><span className="block text-sm font-medium">{r.label}</span><span className="block text-xs text-muted-foreground">{r.hint}</span></span>
            </label>
          ))}
        </div>
        <div className="space-y-3">
          <div className="text-sm font-medium">Copies adaptées (services adaptés) : réglages de départ</div>
          <div className="grid grid-cols-3 gap-3">
            <Field label="Temps en plus (%)"><Input type="number" min={0} max={200} value={adapted.extra_time} onChange={(e) => onAdapted({ ...adapted, extra_time: Number(e.target.value) })} /></Field>
            <Field label="Texte (pt)"><Input type="number" min={10} max={24} value={adapted.font_size} onChange={(e) => onAdapted({ ...adapted, font_size: Number(e.target.value) })} /></Field>
            <Field label="Interligne"><Input type="number" min={1} max={2.5} step={0.25} value={adapted.spacing} onChange={(e) => onAdapted({ ...adapted, spacing: Number(e.target.value) })} /></Field>
          </div>
          <label className="flex items-center gap-2 text-sm"><Switch checked={adapted.sans} onChange={(v) => onAdapted({ ...adapted, sans: v })} aria-label="Police sans empattement" />Police sans empattement</label>
          <label className="flex items-center gap-2 text-sm"><Switch checked={adapted.one_per_page} onChange={(v) => onAdapted({ ...adapted, one_per_page: v })} aria-label="Une question par page" />Une question par page</label>
        </div>
      </CardBody>
    </Card>
  )
}

const AI_DEFAULTS: CorrectionSettings = { url: '', vision_model: 'qwen3.5:9b', text_model: 'qwen3.5:9b', tolerance_pct: 2, min_confidence: 0.7 }

/** One click per kind of computer. Qwen 3.5 / 3.6 read images and text in one model: the same name in both fields,
 * so the GPU never swaps models between a scan and a comment. */
const AI_PRESETS = [
  { value: 'small', label: 'Carte 6 Go ou Mac 16 Go · qwen3.5:4b', vision_model: 'qwen3.5:4b', text_model: 'qwen3.5:4b' },
  { value: 'mid', label: 'Carte 8 à 16 Go ou Mac 24 Go (recommandé) · qwen3.5:9b', vision_model: 'qwen3.5:9b', text_model: 'qwen3.5:9b' },
  { value: 'big', label: 'Carte 24 Go ou Mac 32 Go et plus · qwen3.6:27b', vision_model: 'qwen3.6:27b', text_model: 'qwen3.6:27b' },
  { value: 'legacy', label: 'Anciens modèles · qwen2.5vl:7b + qwen2.5:14b', vision_model: 'qwen2.5vl:7b', text_model: 'qwen2.5:14b' },
]
const isLegacyModel = (m: string) => /^qwen2(\.5)?(vl)?[:-]|^llava|^llama3\.2-vision|^minicpm-v/.test(m)

/** Correction assistée: the local Ollama server and its models. Off while the address is empty. */
function CorrectionCard({ value, onChange }: { value?: CorrectionSettings; onChange: (c: CorrectionSettings) => void }) {
  const c = { ...AI_DEFAULTS, ...value }
  const [locked, setLocked] = useState<{ locked: boolean; url: string } | null>(null)
  const [test, setTest] = useState<{ ok: boolean; models: string[]; error?: string } | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { correction.status(false).then((s) => setLocked({ locked: s.locked, url: s.url })).catch(() => {}) }, [])
  const set = (p: Partial<CorrectionSettings>) => onChange({ ...c, ...p })
  async function probe() {
    setBusy(true)
    try { setTest(await correction.test(c.url)) } catch (e) { setTest({ ok: false, models: [], error: (e as Error).message }) } finally { setBusy(false) }
  }
  const models = test?.models ?? []
  const modelField = (label: string, key: 'vision_model' | 'text_model', hint: string) => (
    <Field label={label} hint={hint}>
      {models.length
        ? <Select value={c[key]} onChange={(v) => set({ [key]: v })} options={[...new Set([c[key], ...models])].map((m) => ({ value: m, label: models.includes(m) ? m : `${m} (absent du serveur)` }))} />
        : <Input className="font-mono text-sm" value={c[key]} onChange={(e) => set({ [key]: e.target.value })} />}
    </Field>
  )
  return (
    <Card className="xl:col-span-2" id="correction">
      <CardHeader title="Correction assistée (IA locale)"
        description="Lecture des copies et commentaires des rapports par un modèle qui tourne sur votre ordinateur avec Ollama. Laissez l'adresse vide pour ne pas afficher cette fonction." />
      <CardBody className="grid gap-6 md:grid-cols-2">
        <div className="space-y-4">
          {locked?.locked
            ? <div className="rounded-lg bg-muted p-3 text-sm">{locked.url ? <>Serveur fourni par l'administrateur : <span className="font-mono text-xs">{locked.url}</span></> : <>Sur un serveur partagé, l'adresse d'Ollama est définie par l'administrateur (variable <span className="font-mono text-xs">EXAMGEN_OLLAMA_URL</span>).</>}</div>
            : <Field label="Adresse du serveur Ollama" hint="Ex. http://localhost:11434, ou l'adresse du PC qui a la carte graphique.">
                <div className="flex gap-2">
                  <Input className="font-mono text-sm" value={c.url} placeholder="http://localhost:11434" onChange={(e) => { set({ url: e.target.value }); setTest(null) }} />
                  <Button variant="outline" onClick={probe} disabled={busy || !c.url}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Tester'}</Button>
                </div>
              </Field>}
          {test && (
            <div className={`flex items-start gap-2 rounded-lg p-3 text-sm ${test.ok ? 'bg-success/10 text-success' : 'bg-danger/10 text-danger'}`} role="status">
              {test.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0" />}
              <span>{test.ok ? `Connecté · ${test.models.length} modèle${test.models.length > 1 ? 's' : ''} installé${test.models.length > 1 ? 's' : ''}` : test.error}</span>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Tolérance (%)" hint="Écart accepté avec la clé.">
              <Input type="number" min={0} max={20} step={0.5} value={c.tolerance_pct} onChange={(e) => set({ tolerance_pct: Number(e.target.value) })} />
            </Field>
            <Field label="Seuil de certitude" hint="En dessous, la lecture est à vérifier.">
              <Input type="number" min={0} max={1} step={0.05} value={c.min_confidence} onChange={(e) => set({ min_confidence: Number(e.target.value) })} />
            </Field>
          </div>
        </div>
        <div className="space-y-4">
          <Field label="Configuration conseillée" hint="Remplit les deux champs ci-dessous selon la carte graphique de l'ordinateur où tourne Ollama.">
            <Select value={AI_PRESETS.find((p) => p.vision_model === c.vision_model && p.text_model === c.text_model)?.value ?? ''}
              placeholder="Configuration personnalisée"
              onChange={(v) => { const p = AI_PRESETS.find((x) => x.value === v); if (p) set({ vision_model: p.vision_model, text_model: p.text_model }) }}
              options={AI_PRESETS.map(({ value, label }) => ({ value, label }))} aria-label="Configuration conseillée" />
          </Field>
          {(isLegacyModel(c.vision_model) || isLegacyModel(c.text_model)) && (
            <div className="rounded-lg bg-accent p-3 text-sm">
              Vous utilisez des modèles de la génération Qwen 2.5. <strong>qwen3.5:9b</strong> lit les images et le texte dans un seul
              modèle, demande moins de mémoire que la paire actuelle et évite d'échanger de modèle entre deux copies.{' '}
              <button type="button" className="font-medium text-primary hover:underline" onClick={() => set({ vision_model: 'qwen3.5:9b', text_model: 'qwen3.5:9b' })}>Passer à qwen3.5:9b</button>
              <span className="block text-xs text-muted-foreground">Puis, sur l'ordinateur d'Ollama : <code className="font-mono">ollama pull qwen3.5:9b</code>. Rien ne change tant que vous n'enregistrez pas.</span>
            </div>
          )}
          {modelField('Modèle de vision', 'vision_model', 'Lit l’écriture, les équations et les tableaux des copies, et redessine les figures importées en TikZ.')}
          {modelField('Modèle texte', 'text_model', 'Lit les PDF remplis, rédige les commentaires des rapports, importe les documents et écrit les simulations. Peut être le même que le modèle de vision.')}
          <p className="text-xs text-muted-foreground">La note d'un examen n'est jamais décidée par l'IA : elle lit la réponse finale, l'application la compare à la clé de la version.</p>
          <p className="text-xs text-muted-foreground">Ordinateur conseillé : carte graphique de 8 à 16 Go (6 Go minimum) ou Mac à puce Apple de 16 Go et plus.{' '}
            <a href={DOCS_URL} target="_blank" rel="noreferrer" className="font-medium text-primary hover:underline">Installer Ollama (Windows, macOS, Linux) et configurations</a></p>
        </div>
      </CardBody>
    </Card>
  )
}

const LAYOUTS = [
  { value: 'course/session/firstname', label: 'Cours / Session / Prénom', example: (c: string, s: string, t: string) => `${c}/${s}/${firstName(t) || 'Prénom'}` },
  { value: 'teacher/session/course', label: 'Enseignant / Session / Cours (avant 2.2)', example: (c: string, s: string, t: string) => `${t || 'Enseignant'}/${s}/${c}` },
]
function firstName(t: string) { return t.trim().split(/\s+/)[0] ?? '' }

/** Where generated files go (the folder can be changed in the desktop app) and how the course folders inside it are named. */
function SaveFolderCard({ layout, onLayout, layoutDirty, example }: { layout: string; onLayout: (l: string) => void; layoutDirty: boolean; example: { course: string; session: string; teacher: string } }) {
  const [loc, setLoc] = useState<ExportsLocation | null>(null)
  const [path, setPath] = useState('')
  const [move, setMove] = useState(true)
  const [busy, setBusy] = useState(false)
  useEffect(() => { api.exportsLocation().then((l) => { setLoc(l); setPath(l.custom ? l.path : '') }).catch(() => {}) }, [])
  if (!loc) return null
  const changed = (path.trim() || loc.default) !== loc.path
  async function apply(p: string) {
    setBusy(true)
    try {
      const r = await api.setExportsLocation(p, move)
      setLoc(r); setPath(r.custom ? r.path : '')
      toast.success(`Dossier de sauvegarde : ${r.path}`, r.skipped.length ? { description: `${r.skipped.length} fichier(s) déjà présent(s) laissé(s) dans l'ancien dossier.` } : undefined)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  async function reorganize() {
    setBusy(true)
    try {
      const r = await api.reorganizeExports()
      if (!r.moved.length) toast.success('Les dossiers des cours sont déjà bien organisés')
      else toast.success(`${r.moved.length} dossier(s) de cours déplacé(s)`, { description: r.moved.join(' · ') + (r.skipped.length ? ` · ${r.skipped.length} fichier(s) déjà présent(s) laissé(s) en place` : '') })
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const ex = LAYOUTS.find((l) => l.value === layout) ?? LAYOUTS[0]
  return (
    <Card className="xl:col-span-2" id="sauvegarde">
      <CardHeader title="Dossier de sauvegarde" description="Où vont les examens, échéanciers, labos, quiz et sauvegardes Moodle produits." />
      <CardBody className="grid gap-6 md:grid-cols-2">
        <div className="space-y-3">
          {loc.editable ? <>
            <Field label="Dossier" hint={`Chemin complet. Vide : ${loc.default}`}>
              <Input className="font-mono text-sm" value={path} placeholder={loc.default} onChange={(e) => setPath(e.target.value)} />
            </Field>
            <label className="flex items-center gap-2 text-sm"><Switch checked={move} onChange={setMove} aria-label="Déplacer les fichiers existants" />Déplacer les fichiers existants dans le nouveau dossier</label>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => apply(path)} disabled={!changed || busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <FolderOpen className="h-4 w-4" />}Utiliser ce dossier</Button>
              <Button variant="outline" onClick={() => api.open(loc.path).catch((e) => toast.error((e as Error).message))}>Ouvrir</Button>
            </div>
          </> : <div className="rounded-lg bg-muted p-3 text-sm">
            <span className="block break-all font-mono text-xs">{loc.path}</span>
            <span className="mt-1 block text-xs text-muted-foreground">Le dossier se choisit dans l'application de bureau ; sur le web, les fichiers restent sur le serveur.</span>
          </div>}
        </div>
        <div className="space-y-3">
          <Field label="Dossier de chaque cours" hint={<>Par exemple : <span className="font-mono">{ex.example(example.course, example.session, example.teacher)}/Examens</span></>}>
            <Select value={layout} onChange={onLayout} options={LAYOUTS.map((l) => ({ value: l.value, label: l.label }))} />
          </Field>
          <Button variant="outline" onClick={reorganize} disabled={busy || layoutDirty} title={layoutDirty ? 'Enregistrez d’abord les paramètres' : undefined}>Réorganiser les dossiers existants</Button>
          <p className="text-xs text-muted-foreground">Déplace les dossiers des cours faits avec l'autre organisation. Les fichiers déjà présents à destination ne sont pas remplacés.</p>
        </div>
      </CardBody>
    </Card>
  )
}
