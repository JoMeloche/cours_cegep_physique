import { useEffect, useMemo, useRef, useState } from 'react'
import { deletedToast } from '@/lib/undo'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import {
  AlertTriangle, Copy, Eye, FlaskConical, ImagePlus, Loader2, Plus, Save, Search, Send, Share2, Trash2, Upload, X, FileUp } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field, Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import { useConfirm } from '@/components/ui/confirm'
import { LatexEditor } from '@/components/LatexEditor'
import { PdfView } from '@/components/PdfView'
import { ShareDialog } from '@/components/ShareDialog'
import { api, ApiError, type Config, type GridCriterion, type LabFull, type LabMeta, type LabFileKind, type LabSummary, type LabVariant } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { cn, sessionCode } from '@/lib/utils'
import { pickCourse, useRememberCourse } from '@/lib/nav'

const NO_BOX = 'aucun'
const NAME_RE = /^[A-Za-z0-9_-]+$/

const STARTER_BODY = String.raw`\labsection{Buts}
\begin{itemize}
  \item
\end{itemize}

\labsection{Liste de matériel}
\begin{itemize}
  \item
\end{itemize}

\labsection{Théorie}


\labsection{Manipulations}
\begin{enumerate}
  \item
\end{enumerate}

\labsection{Analyse}
\begin{enumerate}[label=\textbf{\alph*)}]
  \item
\end{enumerate}
`

interface Draft {
  original_id: string | null
  course: string; name: string; title: string; number: string; duration: string; tags: string
  body: string; figures: string[]; boxTitle: string; variants: LabVariant[]; defaultVariant: string
  grid: GridCriterion[]; gridPrint: boolean
  extra: Record<string, unknown>
  read_only?: boolean; shared_by?: string; my_share?: 'all' | 'users' | null
}

function slug(s: string) {
  return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 50)
}

function toDraft(l: LabFull): Draft {
  const { title, number, duration_h, figures, tags, remettre, grille, ...extra } = l.meta
  return {
    original_id: l.id, course: l.course, name: l.name, title: title ?? '', number: number == null ? '' : String(number),
    duration: duration_h == null ? '' : String(duration_h), tags: (tags ?? []).join(', '), body: l.body,
    figures: figures ?? [], boxTitle: remettre?.title ?? 'Travail à remettre', variants: remettre?.variants ?? [],
    defaultVariant: remettre?.default ?? '', grid: grille?.criteria ?? [], gridPrint: grille?.print !== false, extra, read_only: l.read_only, shared_by: l.shared_by, my_share: l.my_share,
  }
}

function blankDraft(course: string): Draft {
  return {
    original_id: null, course, name: '', title: '', number: '', duration: '', tags: '', body: STARTER_BODY, figures: [],
    boxTitle: 'Travail à remettre', defaultVariant: '', extra: {}, grid: [], gridPrint: true,
    variants: [{ name: 'Rapport', text: 'Remettez votre rapport sur \\textit{Moodle} avant le <<date_remise>>.' }],
  }
}

const FILE_KINDS: { value: LabFileKind; label: string }[] = [
  { value: 'pdf', label: 'PDF' }, { value: 'excel', label: 'Excel' }, { value: 'image', label: 'Image' }, { value: 'texte', label: 'Texte' },
]

function cleanGrid(g: GridCriterion[]): GridCriterion[] {
  return g.filter((c) => c.criterion.trim()).map((c) => ({ criterion: c.criterion.trim(), points: Number(c.points) || 0, ...(c.description?.trim() ? { description: c.description.trim() } : {}) }))
}

function toMeta(d: Draft): LabMeta {
  const num = d.number.trim() === '' ? null : Number(d.number)
  const dur = d.duration.trim() === '' ? null : Number(d.duration.replace(',', '.'))
  return {
    ...d.extra, title: d.title.trim(), ...(num != null ? { number: num } : {}), ...(dur ? { duration_h: dur } : {}),
    figures: d.figures, tags: d.tags.split(',').map((t) => t.trim()).filter(Boolean),
    remettre: { title: d.boxTitle.trim() || 'Travail à remettre', ...(d.defaultVariant ? { default: d.defaultVariant } : {}),
      variants: d.variants.map((v) => ({
        name: v.name.trim(), text: v.text,
        ...(v.fichiers?.length ? { fichiers: v.fichiers } : {}),
        ...(v.grille ? { grille: cleanGrid(v.grille) } : {}),
      })) },
    ...(d.grid.some((g) => g.criterion.trim()) ? {
      grille: {
        criteria: cleanGrid(d.grid),
        ...(d.gridPrint ? {} : { print: false }),
      },
    } : {}),
  }
}

export default function Labs() {
  const { state: auth } = useAuth()
  const [params, setParams] = useSearchParams()
  const [config, setConfig] = useState<Config | null>(null)
  const [courses, setCourses] = useState<string[]>([])
  const [course, setCourse] = useState('')
  useRememberCourse(course)
  const [scope, setScope] = useState<'mine' | 'shared'>('mine')
  const [items, setItems] = useState<LabSummary[] | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [search, setSearch] = useState('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState<'save' | 'preview' | null>(null)
  const [preview, setPreview] = useState<{ pdf: string | null; problems: string[]; log?: string } | null>(null)
  const [sharing, setSharing] = useState<{ target: string; title: string } | null>(null)
  const [confirmDialog, ask] = useConfirm()
  const selected = params.get('id')

  useEffect(() => {
    Promise.all([api.config(), api.courses()]).then(async ([cfg, cs]) => {
      setConfig(cfg)
      const codes = cs.map((c) => c.code)
      setCourses(codes)
      const fromId = selected?.split('/')[0]
      const asked = params.get('course')
      const d = await pickCourse(cs, asked && codes.includes(asked) ? asked : fromId)
      setCourse((c) => c || d)
    }).catch((e) => toast.error(e.message))
  }, [])

  const [reloadKey, setReloadKey] = useState(0)
  useEffect(() => {
    if (!course) return
    setItems(null)
    api.labs({ course, scope }).then((r) => { setItems(r.items); setErrors(r.errors) }).catch((e) => toast.error(e.message))
  }, [course, scope, reloadKey])

  useEffect(() => {
    if (!selected) { if (draft?.original_id) setDraft(null); return }
    if (draft?.original_id === selected) return
    api.lab(selected).then((l) => { setDraft(toDraft(l)); setDirty(false); setPreview(null) })
      .catch((e) => { toast.error(e.message); setParams({}) })
  }, [selected])

  const shown = useMemo(() => {
    const f = search.trim().toLowerCase()
    return (items ?? []).filter((l) => !f || `${l.number ?? ''} ${l.title} ${l.name} ${l.tags.join(' ')}`.toLowerCase().includes(f))
  }, [items, search])

  const edit = (f: Partial<Draft>) => { setDraft((d) => (d ? { ...d, ...f } : d)); setDirty(true) }

  async function leave(): Promise<boolean> {
    return !dirty || ask({ title: 'Abandonner les modifications ?', description: 'Le laboratoire en cours n\'est pas enregistré.', confirmLabel: 'Abandonner' })
  }
  async function openLab(id: string) { if (await leave()) setParams({ id }) }
  async function newLab() {
    if (!(await leave())) return
    setParams({}); setDraft(blankDraft(course)); setDirty(false); setPreview(null)
  }

  async function save(overwrite = false) {
    if (!draft) return
    const name = draft.name || slug(draft.title)
    if (!NAME_RE.test(name)) { toast.error('Nom de fichier invalide : lettres, chiffres, - et _ seulement'); return }
    setBusy('save')
    try {
      const saved = await api.saveLab({ course: draft.course, name, meta: toMeta(draft), body: draft.body, original_id: draft.original_id ?? undefined, overwrite })
      setDraft(toDraft(saved)); setDirty(false)
      setParams({ id: saved.id }, { replace: true })
      setCourse(saved.course); setReloadKey((k) => k + 1)
      toast.success('Laboratoire enregistré')
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && await ask({ title: 'Remplacer ?', description: e.message, confirmLabel: 'Remplacer', danger: true })) {
        setBusy(null); return save(true)
      }
      toast.error((e as Error).message)
    } finally { setBusy(null) }
  }

  async function remove() {
    if (!draft?.original_id || !(await ask({ title: `Supprimer « ${draft.title} » ?`, description: 'Les échéanciers qui le lient afficheront un avertissement.' }))) return
    const r = await api.deleteLab(draft.original_id).catch((e) => { toast.error(e.message); return null })
    if (r) deletedToast(`« ${draft.title} » supprimé`, r.trash_id, () => setReloadKey((k) => k + 1))
    setDraft(null); setDirty(false); setParams({}); setReloadKey((k) => k + 1)
  }

  async function copyShared() {
    if (!draft?.original_id) return
    try {
      const { id } = await api.copyLab(draft.original_id)
      toast.success('Copié dans votre banque'); setScope('mine'); setDraft(null); setParams({ id })
    } catch (e) { toast.error((e as Error).message) }
  }

  function duplicate() {
    if (!draft) return
    setDraft({ ...draft, original_id: null, name: `${draft.name}_copie`, title: `${draft.title} (copie)`, read_only: false, shared_by: undefined, my_share: null })
    setParams({}); setDirty(true)
  }

  return (
    <div>
      <PageHeader title="Laboratoires"
        subtitle="La banque de laboratoires : le texte en LaTeX, l'en-tête de la session et l'encadré « Travail à remettre » propre à chaque session."
        actions={<>
          <div className="w-48"><Select aria-label="Cours" value={course} onChange={(c) => { setCourse(c); setSearch('') }} options={courses.map((c) => ({ value: c, label: c }))} /></div>
          <Link to={`/importer?kind=labo&course=${encodeURIComponent(course)}`} className="inline-flex h-9 items-center gap-1.5 rounded-lg px-3 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"><FileUp className="h-4 w-4" />Importer</Link>
          {auth.sharing && <Button variant="outline" onClick={() => setSharing({ target: '*', title: '' })}><Share2 className="h-4 w-4" />Partager ma banque</Button>}
          <Button onClick={newLab}><Plus className="h-4 w-4" />Nouveau laboratoire</Button>
        </>} />
      <div className="grid gap-6 p-4 sm:p-6 lg:grid-cols-[minmax(0,19rem)_minmax(0,1fr)] lg:p-8">
        <div className="min-w-0 space-y-3">
          {auth.sharing && <Segmented aria-label="Banque" value={scope} onChange={setScope} className="w-full [&>button]:flex-1"
            options={[{ value: 'mine', label: 'Mes labos' }, { value: 'shared', label: 'Partagés avec moi' }]} />}
          <div className="relative">
            <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
            <Input aria-label="Rechercher" className="pl-8" placeholder="Rechercher…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {Object.entries(errors).map(([k, v]) => <p key={k} className="rounded-lg bg-danger/10 px-3 py-2 text-xs text-danger"><b>{k}</b> : {v}</p>)}
          {items === null ? <div className="grid h-24 place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
            : shown.length === 0 ? <p className="px-1 py-6 text-center text-sm text-muted-foreground">
              {scope === 'shared' ? 'Aucun collègue ne vous a encore partagé de laboratoire pour ce cours.' : 'Aucun laboratoire pour ce cours.'}</p>
            : <ul className="space-y-1.5">
              {shown.map((l) => (
                <li key={l.id}>
                  <button onClick={() => openLab(l.id)}
                    className={cn('w-full rounded-lg border px-3 py-2.5 text-left transition-colors cursor-pointer',
                      selected === l.id ? 'border-primary bg-accent' : 'bg-card hover:bg-muted')}>
                    <div className="flex items-start gap-2">
                      <span className="mt-0.5 grid h-6 min-w-6 place-items-center rounded-md bg-primary/10 px-1 text-xs font-semibold text-primary">{l.number ?? '–'}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{l.title || l.name}</span>
                        <span className="block truncate text-xs text-muted-foreground">
                          {l.variants.length ? `${l.variants.length} variante${l.variants.length > 1 ? 's' : ''} à remettre` : 'Sans encadré'}
                          {l.shared_by ? ` · de ${l.shared_by}` : ''}
                        </span>
                      </span>
                      {l.my_share && <Badge tone="primary" title="Partagé"><Share2 className="h-3 w-3" /></Badge>}
                    </div>
                  </button>
                </li>
              ))}
            </ul>}
        </div>

        {!draft ? (
          <div className="grid min-h-[50vh] place-items-center rounded-xl border border-dashed p-8 text-center">
            <div className="max-w-md">
              <FlaskConical className="mx-auto h-10 w-10 text-muted-foreground" />
              <h2 className="mt-3 text-lg font-semibold">Choisissez un laboratoire</h2>
              <p className="mt-1 text-sm text-muted-foreground">Ou créez-en un : le texte s'écrit en LaTeX, comme les questions. Le numéro, la session et la date de remise viennent de l'échéancier.</p>
              <Button className="mt-4" onClick={newLab}><Plus className="h-4 w-4" />Nouveau laboratoire</Button>
            </div>
          </div>
        ) : (
          <LabEditor draft={draft} edit={edit} courses={courses} config={config} dirty={dirty} busy={busy}
            preview={preview} setPreview={setPreview} setBusy={setBusy}
            onSave={() => save()} onDelete={remove} onCopy={copyShared} onDuplicate={duplicate}
            publishTo={auth.user && draft.original_id && !draft.read_only ? `/travaux?labo=${encodeURIComponent(draft.original_id)}` : undefined}
            onShare={auth.sharing && draft.original_id && !draft.read_only ? () => setSharing({ target: `lab:${draft.original_id}`, title: draft.title }) : undefined} />
        )}
      </div>
      {confirmDialog}
      {sharing && <ShareDialog open={!!sharing} onOpenChange={(v) => !v && setSharing(null)} target={sharing.target} title={sharing.title}
        onChanged={() => setReloadKey((k) => k + 1)} />}
    </div>
  )
}

function LabEditor({ draft, edit, courses, config, dirty, busy, setBusy, preview, setPreview, onSave, onDelete, onCopy, onDuplicate, onShare, publishTo }: {
  draft: Draft; edit: (f: Partial<Draft>) => void; courses: string[]; config: Config | null; dirty: boolean
  busy: 'save' | 'preview' | null; setBusy: (b: 'save' | 'preview' | null) => void
  preview: { pdf: string | null; problems: string[]; log?: string } | null; setPreview: (p: { pdf: string | null; problems: string[]; log?: string } | null) => void
  onSave: () => void; onDelete: () => void; onCopy: () => void; onDuplicate: () => void; onShare?: () => void; publishTo?: string
}) {
  const ro = !!draft.read_only
  const [session, setSession] = useState(() => sessionCode(new Date(), config?.sessions))
  const [variant, setVariant] = useState('')
  const [due, setDue] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  useEffect(() => { setVariant('') }, [draft.original_id])

  const variantNames = draft.variants.map((v) => v.name).filter(Boolean)
  const setVariantAt = (i: number, v: Partial<LabVariant>) => {
    const old = draft.variants[i]
    const variants = draft.variants.map((x, j) => (j === i ? { ...x, ...v } : x))
    edit({ variants, ...(v.name !== undefined && draft.defaultVariant === old.name ? { defaultVariant: v.name } : {}) })
  }

  async function runPreview() {
    setBusy('preview')
    try {
      const r = await api.previewLab({
        course: draft.course, name: draft.name || slug(draft.title) || 'apercu', meta: toMeta(draft), body: draft.body,
        options: { session, variant: variant || undefined, due_date: due || undefined, number: draft.number ? Number(draft.number) : undefined },
      })
      setPreview(r)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function uploadFigure(f: File) {
    try {
      const { name } = await api.uploadFigure(f)
      if (!draft.figures.includes(name)) edit({ figures: [...draft.figures, name] })
      toast.success(`Figure ajoutée : insérez \\includegraphics[width=0.6\\linewidth]{Figures/${name}}`)
    } catch (e) { toast.error((e as Error).message) }
  }

  return (
    <div className="min-w-0 space-y-4">
      {ro && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-accent px-4 py-3 text-sm text-primary">
          <span>Laboratoire partagé par <b>{draft.shared_by}</b>, en lecture seule. Copiez-le pour le modifier ; vous pouvez déjà le lier à vos échéanciers.</span>
          <Button size="sm" onClick={onCopy}><Copy className="h-4 w-4" />Copier dans ma banque</Button>
        </div>
      )}
      <Card>
        <CardHeader title={draft.original_id ? (draft.title || draft.name) : 'Nouveau laboratoire'}
          description={draft.original_id ? `${draft.course}/${draft.name}` : 'Le nom de fichier se déduit du titre.'}
          action={<div className="flex flex-wrap gap-2">
            {onShare && <Button variant="outline" size="sm" onClick={onShare}><Share2 className="h-4 w-4" />{draft.my_share ? 'Partagé' : 'Partager'}</Button>}
            {publishTo && <Link to={publishTo} className="inline-flex h-8 items-center gap-1.5 rounded-lg border px-3 text-sm font-medium hover:bg-muted"><Send className="h-4 w-4" />Publier aux étudiants</Link>}
            {draft.original_id && <Button variant="outline" size="sm" onClick={onDuplicate}><Copy className="h-4 w-4" />Dupliquer</Button>}
            {!ro && <Button size="sm" onClick={onSave} disabled={busy !== null || (!dirty && !!draft.original_id) || !draft.title.trim()}>
              {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{dirty || !draft.original_id ? 'Enregistrer' : 'Enregistré'}
            </Button>}
          </div>} />
        <CardBody className="grid gap-3 sm:grid-cols-6">
          <Field label="Titre" className="sm:col-span-4"><Input disabled={ro} value={draft.title} onChange={(e) => edit({ title: e.target.value })} placeholder="Transferts de chaleur" /></Field>
          <Field label="Numéro par défaut" className="sm:col-span-2" hint="L'échéancier le remplace."><Input disabled={ro} type="number" min={1} max={99} value={draft.number} onChange={(e) => edit({ number: e.target.value })} /></Field>
          <Field label="Cours" className="sm:col-span-2"><Select value={draft.course} onChange={(c) => !ro && edit({ course: c })} options={courses.map((c) => ({ value: c, label: c }))} /></Field>
          <Field label="Nom de fichier" className="sm:col-span-2"><Input disabled={ro} value={draft.name} placeholder={slug(draft.title) || 'transferts_chaleur'} onChange={(e) => edit({ name: e.target.value })} /></Field>
          <Field label="Durée (h)" className="sm:col-span-2"><Input disabled={ro} value={draft.duration} onChange={(e) => edit({ duration: e.target.value })} placeholder="3" /></Field>
          <Field label="Mots-clés (séparés par des virgules)" className="sm:col-span-6"><Input disabled={ro} value={draft.tags} onChange={(e) => edit({ tags: e.target.value })} /></Field>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Texte du laboratoire"
          description={<>En LaTeX, sans préambule. <code className="text-xs">\labsection{'{Buts}'}</code> donne un titre de section ; <code className="text-xs">\TravailARemettre</code> place l'encadré ailleurs qu'à la fin.</>}
          action={!ro && <>
            <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,.pdf" className="hidden" onChange={(e) => { if (e.target.files?.[0]) uploadFigure(e.target.files[0]); e.target.value = '' }} />
            <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()}><ImagePlus className="h-4 w-4" />Figure</Button>
          </>} />
        <CardBody className="space-y-3">
          {draft.figures.length > 0 && <div className="flex flex-wrap gap-2">{draft.figures.map((f) => (
            <Badge key={f}>{f}{!ro && <button aria-label={`Retirer ${f}`} onClick={() => edit({ figures: draft.figures.filter((x) => x !== f) })} className="cursor-pointer"><X className="h-3 w-3" /></button>}</Badge>))}</div>}
          <LatexEditor value={draft.body} onChange={(v) => !ro && edit({ body: v })} minHeight="420px" />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Travail à remettre"
          description={<>Une variante par façon de remettre ce labo. Chaque échéancier choisit la sienne, sans copier le labo. Champs remplis par l'échéancier : <code className="text-xs">{'<<date_remise>>'}</code>, <code className="text-xs">{'<<date_labo>>'}</code>, <code className="text-xs">{'<<numero>>'}</code>, <code className="text-xs">{'<<session>>'}</code>.</>} />
        <CardBody className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Titre de l'encadré"><Input disabled={ro} value={draft.boxTitle} onChange={(e) => edit({ boxTitle: e.target.value })} /></Field>
            <Field label="Par défaut"><Select value={draft.defaultVariant || '__first'} onChange={(v) => !ro && edit({ defaultVariant: v === '__first' ? '' : v })}
              options={[{ value: '__first', label: 'La première variante' }, ...variantNames.map((n) => ({ value: n, label: n })), { value: NO_BOX, label: 'Aucun encadré' }]} /></Field>
          </div>
          {draft.variants.map((v, i) => (
            <div key={i} className="space-y-2 rounded-lg border p-3">
              <div className="flex items-end gap-2">
                <Field label={`Variante ${i + 1}`} className="flex-1"><Input disabled={ro} value={v.name} onChange={(e) => setVariantAt(i, { name: e.target.value })} placeholder="Rapport complet" /></Field>
                {!ro && <Button variant="ghost" size="sm" aria-label="Retirer la variante" onClick={() => edit({ variants: draft.variants.filter((_, j) => j !== i), ...(draft.defaultVariant === v.name ? { defaultVariant: '' } : {}) })}><Trash2 className="h-4 w-4" /></Button>}
              </div>
              <LatexEditor value={v.text} onChange={(t) => !ro && setVariantAt(i, { text: t })} minHeight="70px" />
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-1">
                <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={`Fichiers attendus : ${v.name || `variante ${i + 1}`}`}>
                  <span className="text-xs font-medium text-muted-foreground">Fichiers attendus</span>
                  {FILE_KINDS.map((k) => {
                    const on = !!v.fichiers?.includes(k.value)
                    return (
                      <button key={k.value} type="button" disabled={ro} aria-pressed={on}
                        onClick={() => setVariantAt(i, { fichiers: on ? v.fichiers!.filter((x) => x !== k.value) : [...(v.fichiers ?? []), k.value] })}
                        className={cn('rounded-md border px-2 py-0.5 text-xs font-medium transition-colors', on ? 'border-primary bg-accent text-primary' : 'text-muted-foreground hover:text-foreground', !ro && 'cursor-pointer')}>
                        {k.label}
                      </button>
                    )
                  })}
                </div>
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={!!v.grille} aria-label={`Grille propre à : ${v.name || `variante ${i + 1}`}`}
                    onChange={(on) => !ro && setVariantAt(i, { grille: on ? (draft.grid.length ? draft.grid.map((g) => ({ ...g })) : [{ criterion: '', points: 0 }]) : undefined })} />
                  Grille de correction propre à ce travail
                </label>
                {!v.grille && <span className="text-xs text-muted-foreground">{draft.grid.length ? 'Corrigé avec la grille générale' : 'Aucune grille : ce travail ne peut pas être corrigé'}</span>}
              </div>
              {v.grille && (
                <div className="rounded-md bg-muted/50 p-2">
                  <GridEditor grid={v.grille} ro={ro} onChange={(g) => setVariantAt(i, { grille: g })} />
                </div>
              )}
            </div>
          ))}
          {!ro && <Button variant="outline" size="sm" onClick={() => edit({ variants: [...draft.variants, { name: '', text: '' }] })}><Plus className="h-4 w-4" />Variante</Button>}
        </CardBody>
      </Card>

      <GridCard draft={draft} ro={ro} edit={edit} />

      <Card>
        <CardHeader title="Aperçu" description="Le PDF tel qu'imprimé, avec un code de session et une date de remise d'essai. Dans l'échéancier, ils viennent du calendrier." />
        <CardBody className="space-y-3">
          <div className="grid items-end gap-3 sm:grid-cols-[7rem_1fr_11rem_auto]">
            <Field label="Session"><Input value={session} onChange={(e) => setSession(e.target.value.toUpperCase())} /></Field>
            <Field label="Encadré"><Select value={variant || '__default'} onChange={(v) => setVariant(v === '__default' ? '' : v)}
              options={[{ value: '__default', label: 'Par défaut' }, ...variantNames.map((n) => ({ value: n, label: n })), { value: NO_BOX, label: 'Aucun' }]} /></Field>
            <Field label="Date de remise"><Input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
            <Button onClick={runPreview} disabled={busy !== null || !draft.title.trim()}>
              {busy === 'preview' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Eye className="h-4 w-4" />}Aperçu PDF
            </Button>
          </div>
          {preview?.problems.length ? (
            <div className="space-y-1 rounded-lg bg-warning/10 px-3 py-2 text-sm text-warning">
              {preview.problems.map((p) => <p key={p} className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{p}</p>)}
              {preview.log && <pre className="max-h-40 overflow-auto whitespace-pre-wrap text-xs text-muted-foreground">{preview.log}</pre>}
            </div>
          ) : null}
          {preview?.pdf && <>
            <PdfView title="Aperçu du laboratoire" url={`/api/previews/${preview.pdf}.pdf`} name={`${draft.course}_${draft.name || 'labo'}`} className="h-[80vh]" />
            <a className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline" href={`/api/previews/${preview.pdf}.pdf`} download={`${draft.course}_${draft.name || 'labo'}.pdf`}><Upload className="h-4 w-4 rotate-180" />Télécharger le PDF</a>
          </>}
        </CardBody>
      </Card>

      {draft.original_id && !ro && <Button variant="ghost" size="sm" className="text-danger" onClick={onDelete}><Trash2 className="h-4 w-4" />Supprimer ce laboratoire</Button>}
    </div>
  )
}

/** The lab's general grading grid, for the variants without their own: printed after the lab (or where
 *  \\GrilleEvaluation is), and in the Moodle assignment. */
function GridCard({ draft, ro, edit }: { draft: Draft; ro: boolean; edit: (p: Partial<Draft>) => void }) {
  const own = draft.variants.filter((v) => v.grille).length
  const anyGrid = draft.grid.length > 0 || own > 0
  return (
    <Card>
      <CardHeader title="Grille d'évaluation générale"
        description={<>Utilisée par chaque travail à remettre qui n'a pas sa propre grille (un fichier Excel seul ne se corrige pas comme un rapport complet : donnez-lui sa grille dans l'encadré ci-dessus). La grille du travail choisi par l'échéancier est imprimée à la fin du labo (ou à l'endroit de <code className="text-xs">\GrilleEvaluation</code>) et sert de barème au devoir Moodle et à la correction.</>}
        action={own > 0 && <Badge>{own} grille{own > 1 ? 's' : ''} propre{own > 1 ? 's' : ''} à un travail</Badge>} />
      <CardBody className="space-y-2">
        <GridEditor grid={draft.grid} ro={ro} onChange={(grid) => edit({ grid })} />
        {!ro && anyGrid && <label className="flex items-center gap-2 pt-1 text-sm"><Switch checked={draft.gridPrint} onChange={(v) => edit({ gridPrint: v })} aria-label="Imprimer la grille avec le labo" />Imprimer la grille avec le labo</label>}
      </CardBody>
    </Card>
  )
}

/** Criteria and points of one grid, with its total. */
function GridEditor({ grid, ro, onChange }: { grid: GridCriterion[]; ro: boolean; onChange: (g: GridCriterion[]) => void }) {
  const total = grid.reduce((a, g) => a + (Number(g.points) || 0), 0)
  const set = (i: number, p: Partial<GridCriterion>) => onChange(grid.map((g, j) => (j === i ? { ...g, ...p } : g)))
  return (
    <div className="space-y-2">
      {grid.map((g, i) => (
        <div key={i} className="grid grid-cols-12 items-end gap-2">
          <Field label={i === 0 ? 'Critère' : ''} className="col-span-5"><Input disabled={ro} className="h-8 text-xs" value={g.criterion} placeholder="Tableau des mesures avec incertitudes" aria-label={`Critère ${i + 1}`} onChange={(e) => set(i, { criterion: e.target.value })} /></Field>
          <Field label={i === 0 ? 'Points' : ''} className="col-span-2"><Input disabled={ro} className="h-8 px-2 text-xs" type="number" min={0} step="0.5" value={g.points} aria-label={`Points du critère ${i + 1}`} onChange={(e) => set(i, { points: Number(e.target.value) })} /></Field>
          <Field label={i === 0 ? 'Ce qui est attendu (optionnel)' : ''} className="col-span-4"><Input disabled={ro} className="h-8 text-xs" value={g.description ?? ''} aria-label={`Description du critère ${i + 1}`} onChange={(e) => set(i, { description: e.target.value })} /></Field>
          <div className="col-span-1 flex justify-end">{!ro && <Button size="icon" variant="ghost" className="h-8 w-8" aria-label={`Retirer le critère ${i + 1}`} onClick={() => onChange(grid.filter((_, j) => j !== i))}><Trash2 className="h-3.5 w-3.5" /></Button>}</div>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-3 pt-1">
        {!ro && <Button variant="outline" size="sm" onClick={() => onChange([...grid, { criterion: '', points: 0 }])}><Plus className="h-4 w-4" />Critère</Button>}
        {grid.length > 0 && <Badge tone="primary">Total {String(total).replace('.', ',')} pts</Badge>}
      </div>
    </div>
  )
}
