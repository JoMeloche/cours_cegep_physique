import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { ClipboardList, Copy, Eye, FileText, FlaskConical, GraduationCap, Loader2, NotebookPen, RotateCcw, Save, Undo2 } from 'lucide-react'
import { LatexEditor } from '@/components/LatexEditor'
import { PdfView } from '@/components/PdfView'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { useConfirm } from '@/components/ui/confirm'
import { api, ApiError, type GabaritType } from '@/lib/api'
import { cn } from '@/lib/utils'

const ICONS: Record<string, typeof FileText> = { examen: GraduationCap, devoir: NotebookPen, exercices: ClipboardList, laboratoire: FlaskConical }
const PLAN = 'plan-de-cours'

/** The LaTeX gabarits of each kind of document: edit, preview with sample values, go back to the default. */
export function GabaritsCard({ onDirty }: { onDirty?: (dirty: boolean) => void }) {
  const [types, setTypes] = useState<GabaritType[] | null>(null)
  const [type, setType] = useState('examen')
  const [file, setFile] = useState<Record<string, string>>({})          // selected file per type
  const [drafts, setDrafts] = useState<Record<string, string>>({})       // file name -> text being edited
  const [busy, setBusy] = useState<'' | 'save' | 'reset' | 'preview'>('')
  const [preview, setPreview] = useState<{ pdf?: string; error?: string; log?: string } | null>(null)
  const [confirmDialog, ask] = useConfirm()
  useEffect(() => { api.gabarits().then(setTypes).catch((e) => toast.error((e as Error).message)) }, [])

  const saved = useMemo(() => Object.fromEntries((types ?? []).flatMap((t) => t.files.map((f) => [f.name, f.content]))), [types])
  const changed = (name: string) => name in drafts && drafts[name] !== saved[name]
  const anyChanged = Object.keys(drafts).some(changed)
  useEffect(() => { onDirty?.(anyChanged) }, [anyChanged, onDirty])
  useEffect(() => {
    if (!anyChanged) return
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [anyChanged])

  if (!types) return <Card><CardBody className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" />Chargement des gabarits…</CardBody></Card>
  const t = types.find((x) => x.key === type)
  const f = t ? t.files.find((x) => x.name === file[t.key]) ?? t.files[0] : undefined
  const text = f ? drafts[f.name] ?? f.content : ''
  const followed = f?.follows ? types.flatMap((x) => x.files).find((x) => x.name === f.follows) : undefined

  function refresh(next: GabaritType[], names: string[]) {
    setTypes(next)
    setDrafts((d) => { const c = { ...d }; for (const n of names) delete c[n]; return c })
  }
  async function save() {
    if (!t) return
    const names = t.files.map((x) => x.name).filter(changed)
    setBusy('save')
    try {
      let next = types!
      for (const n of names) next = await api.saveGabarit(n, drafts[n])
      refresh(next, names)
      toast.success(names.length > 1 ? `Gabarits « ${t.label} » enregistrés` : 'Gabarit enregistré')
    } catch (e) { toast.error((e as Error).message, { duration: 10000 }) } finally { setBusy('') }
  }
  async function reset() {
    if (!f || !t) return
    if (!(await ask({ title: `Rétablir le gabarit par défaut ?`, confirmLabel: 'Rétablir',
      description: `${t.label} › ${f.label} : vos modifications à ce gabarit seront effacées${f.follows ? ' et il suivra de nouveau le préambule des examens' : ''}.` }))) return
    setBusy('reset')
    try { refresh(await api.resetGabarit(f.name), [f.name]); toast.success('Gabarit par défaut rétabli') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy('') }
  }
  async function runPreview() {
    if (!t) return
    const sent = Object.fromEntries(t.files.filter((x) => x.name in drafts).map((x) => [x.name, drafts[x.name]]))
    setBusy('preview'); setPreview(null)
    try { setPreview({ pdf: (await api.previewGabarit(t.key, sent)).pdf }) }
    catch (e) {
      const log = e instanceof ApiError ? (e.data as { log?: string } | null)?.log : undefined
      setPreview({ error: (e as Error).message, log })
    } finally { setBusy('') }
  }
  function copyField(k: string) {
    navigator.clipboard?.writeText(`<<${k}>>`).then(() => toast.success(`<<${k}>> copié`), () => {})
  }

  const tabs = [...types.map((x) => ({ key: x.key, label: x.label, icon: ICONS[x.key] ?? FileText, dirty: x.files.some((y) => changed(y.name)), custom: x.files.some((y) => y.customized) })),
    { key: PLAN, label: 'Plan de cours', icon: FileText, dirty: false, custom: false }]

  return (
    <Card>
      <CardHeader title="Gabarits LaTeX par type de document"
        description="Le préambule, l'en-tête et la mise en page de chaque type de document. Les champs entre << >> sont remplacés à la génération." />
      <CardBody className="space-y-4">
        <div role="tablist" aria-label="Type de document" className="flex flex-wrap gap-1.5">
          {tabs.map((x) => (
            <button key={x.key} role="tab" aria-selected={type === x.key} onClick={() => { setType(x.key); setPreview(null) }}
              className={cn('inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm transition-colors',
                type === x.key ? 'border-primary bg-accent font-medium text-primary' : 'hover:bg-muted')}>
              <x.icon className="h-4 w-4" aria-hidden />{x.label}
              {x.dirty ? <span className="h-1.5 w-1.5 rounded-full bg-warning" title="Modifications non enregistrées" />
                : x.custom && <span className="h-1.5 w-1.5 rounded-full bg-primary" title="Gabarit personnalisé" />}
            </button>
          ))}
        </div>

        {type === PLAN || !t || !f ? (
          <div className="rounded-lg bg-muted p-4 text-sm">
            Le plan de cours a ses propres modèles : en-tête, logo, couleur, ordre des sections et textes obligatoires du cégep, avec un aperçu.{' '}
            <Link to="/plan-de-cours/modeles" className="font-medium text-primary hover:underline">Ouvrir les modèles de plan de cours</Link>
          </div>
        ) : <>
          <p className="text-sm text-muted-foreground">{t.description}</p>
          {t.files.length > 1 && (
            <div className="inline-flex rounded-lg bg-muted p-1" role="tablist" aria-label="Partie du gabarit">
              {t.files.map((x) => (
                <button key={x.name} role="tab" aria-selected={x.name === f.name} onClick={() => setFile({ ...file, [t.key]: x.name })}
                  className={cn('cursor-pointer rounded-md px-3 py-1 text-sm', x.name === f.name ? 'bg-card font-medium shadow-sm' : 'text-muted-foreground hover:text-foreground')}>
                  {x.label}{changed(x.name) && ' •'}
                </button>
              ))}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-mono text-muted-foreground">{f.name}</span>
            {f.customized ? <Badge tone="primary">Personnalisé</Badge>
              : f.follows ? <Badge>Suit {followed ? `le ${followed.label.toLowerCase()} des examens` : f.follows}</Badge>
              : <Badge>Par défaut</Badge>}
            {changed(f.name) && <Badge tone="warning">Non enregistré</Badge>}
          </div>
          <p className="text-xs text-muted-foreground">{f.description}</p>
          {f.per_course.length > 0 && (
            <p className="rounded-lg bg-warning/10 px-3 py-2 text-xs text-warning">
              Un gabarit propre à un cours remplace celui-ci pour {f.per_course.join(', ')} (dossier templates/&lt;cours&gt;/ de la bibliothèque).
            </p>
          )}
          <div className="grid gap-4 lg:grid-cols-[1fr_15rem]">
            <LatexEditor value={text} onChange={(v) => setDrafts({ ...drafts, [f.name]: v })} minHeight="360px" />
            <div className="space-y-1.5">
              <div className="text-xs font-medium text-muted-foreground">Champs disponibles (clic pour copier)</div>
              <div className="max-h-[360px] space-y-1 overflow-y-auto pr-1">
                {Object.entries(f.fields).map(([k, d]) => (
                  <button key={k} type="button" onClick={() => copyField(k)} title={d}
                    className={cn('group flex w-full cursor-pointer items-start gap-1.5 rounded-md px-2 py-1 text-left hover:bg-muted', text.includes(`<<${k}>>`) ? '' : 'opacity-60')}>
                    <Copy className="mt-0.5 h-3 w-3 shrink-0 opacity-0 group-hover:opacity-100" aria-hidden />
                    <span className="min-w-0"><span className="block font-mono text-xs">&lt;&lt;{k}&gt;&gt;</span><span className="block text-[11px] text-muted-foreground">{d}</span></span>
                  </button>
                ))}
              </div>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={save} disabled={!t.files.some((x) => changed(x.name)) || !!busy}>
              {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}Enregistrer le gabarit
            </Button>
            <Button variant="outline" onClick={runPreview} disabled={!!busy}>
              {busy === 'preview' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Eye className="h-4 w-4" />}Aperçu PDF
            </Button>
            {changed(f.name) && <Button variant="ghost" onClick={() => setDrafts((d) => { const c = { ...d }; delete c[f.name]; return c })} disabled={!!busy}>
              <Undo2 className="h-4 w-4" />Annuler les modifications
            </Button>}
            <Button variant="ghost" onClick={reset} disabled={!f.customized || !!busy} title={f.customized ? undefined : 'Ce gabarit est déjà celui par défaut'}>
              <RotateCcw className="h-4 w-4" />Rétablir par défaut
            </Button>
          </div>
          {preview?.error && (
            <div className="space-y-2 rounded-lg bg-danger/10 p-3 text-sm text-danger" role="alert">
              <div>{preview.error}</div>
              {preview.log && <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-card p-2 font-mono text-xs text-foreground">{preview.log}</pre>}
            </div>
          )}
          {preview?.pdf && <PdfView title={`Aperçu : ${t.label}`} url={`/api/previews/${preview.pdf}.pdf`} className="h-[70vh]" />}
          <p className="text-xs text-muted-foreground">L'aperçu utilise un exemple de question et les réglages de l'établissement ; il compile les modifications non enregistrées.</p>
        </>}
      </CardBody>
      {confirmDialog}
    </Card>
  )
}
