import { fileUrl } from '@/lib/space'
import { useEffect, useRef, useState } from 'react'
import { deletedToast } from '@/lib/undo'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { ArrowDown, ArrowLeft, ArrowUp, Building2, Copy, Download, Eye, FileCode2, Loader2, Plus, Save, Star, Trash2, Type, Upload } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { useConfirm } from '@/components/ui/confirm'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import { LogoEditor } from '@/components/ConfigEditors'
import { PdfView } from '@/components/PdfView'
import { api, type Course, type OutlineBlock, type OutlineSection, type OutlineTemplate, type OutlineTemplates as Templates, type PlanSummary } from '@/lib/api'
import { cn } from '@/lib/utils'

const KIND_LABEL: Record<string, string> = { text: 'Texte du cégep', latex: 'LaTeX' }

/** Modèles de plan de cours: one per cégep, edited here, picked per course in the Plan de cours screen. */
export default function OutlineTemplates() {
  const [data, setData] = useState<Templates | null>(null)
  const [sel, setSel] = useState('')
  const [t, setT] = useState<OutlineTemplate | null>(null)
  const [saved, setSaved] = useState('')
  const [busy, setBusy] = useState<'save' | 'pdf' | 'new' | 'import' | null>(null)
  const [courses, setCourses] = useState<Course[]>([])
  const [plans, setPlans] = useState<PlanSummary[]>([])
  const [course, setCourse] = useState('')
  const [planName, setPlanName] = useState('')
  const [pdf, setPdf] = useState<{ id: string; name: string } | null>(null)
  const [confirmDialog, ask] = useConfirm()
  const fileRef = useRef<HTMLInputElement>(null)
  const [params] = useSearchParams()
  const navigate = useNavigate()

  async function reload(select?: string) {
    const d = await api.outlineTemplates()
    setData(d)
    const id = select ?? (sel || params.get('modele') || d.default)
    const found = d.templates.find((x) => x.id === id) ?? d.templates[0]
    pick(found)
  }
  function pick(x: OutlineTemplate) { setSel(x.id); setT(x); setSaved(JSON.stringify(strip(x))) }

  useEffect(() => {
    reload().catch((e) => toast.error(e.message))
    Promise.all([api.courses(), api.plans()]).then(([cs, ps]) => {
      setCourses(cs); setPlans(ps)
      const c = cs.find((x) => x.code === params.get('course')) ?? cs.find((x) => ps.some((p) => p.course === x.code && !p.error)) ?? cs[0]
      if (c) setCourse(c.code)
    }).catch(() => undefined)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const coursePlans = plans.filter((p) => p.course === course && !p.error)
  useEffect(() => { setPlanName(coursePlans[0]?.name ?? '') }, [course, plans]) // eslint-disable-line react-hooks/exhaustive-deps

  const dirty = !!t && JSON.stringify(strip(t)) !== saved
  const ro = !!t?.builtin
  const set = (p: Partial<OutlineTemplate>) => t && !ro && setT({ ...t, ...p })
  const setSec = (i: number, p: Partial<OutlineSection>) => t && set({ sections: t.sections.map((s, j) => (j === i ? { ...s, ...p } : s)) })
  const move = (i: number, d: number) => {
    if (!t) return
    const s = [...t.sections]; const [x] = s.splice(i, 1); s.splice(i + d, 0, x); set({ sections: s })
  }
  const blocks = data?.blocks ?? ({} as Record<OutlineBlock, string>)
  const missing = (Object.keys(blocks) as OutlineBlock[]).filter((b) => !t?.sections.some((s) => s.kind === b))

  async function guard() {
    return !dirty || await ask({ title: 'Abandonner les modifications ?', description: 'Le modèle ouvert a des modifications non enregistrées.', confirmLabel: 'Abandonner' })
  }
  async function save() {
    if (!t || ro) return
    setBusy('save')
    try { const r = await api.saveOutlineTemplate(t); pick(r); setData((d) => d && { ...d, templates: d.templates.map((x) => (x.id === r.id ? r : x)) }); toast.success('Modèle enregistré') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  async function create(from?: string) {
    if (!(await guard())) return
    setBusy('new')
    try {
      const base = data?.templates.find((x) => x.id === from)
      const r = await api.createOutlineTemplate(base && !base.builtin ? `Copie de ${base.name}` : 'Mon cégep', from)
      await reload(r.id)
      toast.success('Modèle créé', { description: 'Donnez-lui le nom de votre cégep, puis ajoutez ses textes obligatoires.' })
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  async function remove() {
    if (!t || ro || !(await ask({ title: `Supprimer « ${t.name} » ?`, description: 'Les cours qui l’utilisent reprendront le modèle par défaut.' }))) return
    try {
      const r = await api.deleteOutlineTemplate(t.id); await reload(data?.default === t.id ? 'defaut' : data?.default ?? 'defaut')
      deletedToast('Modèle supprimé', r.trash_id, () => void reload(t.id))
    }
    catch (e) { toast.error((e as Error).message) }
  }
  async function makeDefault() {
    if (!t) return
    try { await api.setDefaultOutlineTemplate(t.id); setData((d) => d && { ...d, default: t.id }); toast.success(`« ${t.name} » est le modèle par défaut`, { description: 'Les cours sans modèle choisi l’utilisent.' }) }
    catch (e) { toast.error((e as Error).message) }
  }
  async function importFile(f: File) {
    if (!(await guard())) return
    setBusy('import')
    try { const r = await api.importOutlineTemplate(f); await reload(r.id); toast.success(`Modèle « ${r.name} » importé`) }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(null); if (fileRef.current) fileRef.current.value = '' }
  }
  async function preview() {
    if (!t || !course || !planName) return
    setBusy('pdf')
    try { const r = await api.courseOutlinePdf(course, planName, undefined, t); setPdf({ id: r.pdf, name: r.name }); r.problems.forEach((p) => toast.warning(p)) }
    catch (e) { toast.error((e as Error).message, { duration: 12000 }) } finally { setBusy(null) }
  }

  return (
    <div>
      <PageHeader title="Modèles de plan de cours"
        subtitle="Un modèle par cégep : logo, en-tête, mise en page et sections obligatoires (PIEA, politiques). Partagez-le avec vos collègues en un fichier."
        actions={<>
          {dirty && <span className="text-sm text-warning" role="status">Modifications non enregistrées</span>}
          <Button variant="ghost" onClick={() => navigate(`/plan-de-cours${course ? `?course=${encodeURIComponent(course)}` : ''}`)}><ArrowLeft className="h-4 w-4" />Plan de cours</Button>
          <input ref={fileRef} type="file" accept=".json,application/json" className="hidden" onChange={(e) => e.target.files?.[0] && importFile(e.target.files[0])} />
          <Button variant="outline" onClick={() => fileRef.current?.click()} disabled={!!busy}>{busy === 'import' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}Importer</Button>
          <Button onClick={save} disabled={!t || ro || !dirty || !!busy}>{busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}Enregistrer</Button>
        </>} />

      <div className="grid grid-cols-1 gap-6 p-4 sm:p-6 lg:grid-cols-[17rem_minmax(0,1fr)] lg:p-8">
        {/* ---- list */}
        <div className="space-y-2">
          {data?.templates.map((x) => (
            <button key={x.id} type="button" onClick={async () => x.id !== sel && (await guard()) && pick(x)}
              className={cn('w-full cursor-pointer rounded-xl border bg-card p-3 text-left shadow-sm transition-colors hover:bg-muted', x.id === sel && 'border-primary ring-1 ring-primary')}>
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 shrink-0 rounded-full border" style={{ background: `#${x.accent}` }} aria-hidden />
                <span className="truncate text-sm font-medium">{x.name}</span>
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                {x.school && <span className="truncate">{x.school}</span>}
                {data.default === x.id && <Badge tone="primary">Par défaut</Badge>}
                {x.builtin && <Badge>Base</Badge>}
              </div>
            </button>
          ))}
          <Button variant="outline" className="w-full" onClick={() => create()} disabled={!!busy}>{busy === 'new' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}Nouveau modèle</Button>
          <p className="px-1 text-xs text-muted-foreground">Un collègue vous a envoyé le modèle de votre cégep ? Utilisez <b>Importer</b> : le logo suit.</p>
        </div>

        {!t ? <div className="py-16 text-center"><Loader2 className="mx-auto h-6 w-6 animate-spin text-muted-foreground" /></div> : (
          <div className="min-w-0 space-y-6">
            {ro && (
              <Card className="border-primary/40 bg-accent/40">
                <CardBody className="flex flex-wrap items-center justify-between gap-3">
                  <p className="text-sm">Le modèle de base de CourseGen ne se modifie pas. Dupliquez-le pour créer celui de votre cégep.</p>
                  <Button onClick={() => create(t.id)} disabled={!!busy}><Copy className="h-4 w-4" />Dupliquer pour mon cégep</Button>
                </CardBody>
              </Card>
            )}

            <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_15rem]">
              <Card>
                <CardHeader title="Identité du cégep" action={<div className="flex flex-wrap gap-1">
                  {data?.default !== t.id && <Button size="sm" variant="ghost" onClick={makeDefault}><Star className="h-3.5 w-3.5" />Par défaut</Button>}
                  <a href={fileUrl(`/api/pdc-modeles/${encodeURIComponent(t.id)}/export`)} download className="inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-sm font-medium hover:bg-muted"><Download className="h-3.5 w-3.5" />Exporter</a>
                  {!ro && <Button size="sm" variant="ghost" onClick={remove} aria-label="Supprimer le modèle"><Trash2 className="h-3.5 w-3.5" /></Button>}
                </div>} />
                <CardBody className="grid gap-3 sm:grid-cols-2">
                  <Field label="Nom du modèle"><Input value={t.name} disabled={ro} onChange={(e) => set({ name: e.target.value })} /></Field>
                  <Field label="Cégep" hint={ro ? 'Celui des Paramètres.' : 'Vide : celui des Paramètres.'}><Input value={t.school} disabled={ro} placeholder="Cégep de …" onChange={(e) => set({ school: e.target.value })} /></Field>
                  <Field label="Département"><Input value={t.department} disabled={ro} placeholder="Département de physique" onChange={(e) => set({ department: e.target.value })} /></Field>
                  <Field label="Couleur principale">
                    <div className="flex items-center gap-2">
                      <input type="color" aria-label="Choisir la couleur" disabled={ro} value={`#${t.accent}`} onChange={(e) => set({ accent: e.target.value.slice(1).toUpperCase() })} className="h-9 w-12 cursor-pointer rounded-lg border bg-card p-1" />
                      <Input value={t.accent} disabled={ro} maxLength={6} className="font-mono uppercase" onChange={(e) => set({ accent: e.target.value.replace(/[^0-9a-f]/gi, '').toUpperCase() })} />
                    </div>
                  </Field>
                  <Field label="Logo" className="sm:col-span-2">{ro ? <span className="text-sm text-muted-foreground">Celui des Paramètres</span> : <LogoEditor value={t.logo} onChange={(logo) => set({ logo })} />}</Field>
                  {!!t.logo && <>
                    <Field label="Position du logo"><Segmented value={t.logo_position} onChange={(v) => set({ logo_position: v })} options={[{ value: 'titre', label: 'Au-dessus' }, { value: 'gauche', label: 'À gauche' }, { value: 'entete', label: 'En-tête' }]} /></Field>
                    <Field label="Hauteur du logo (cm)"><Input type="number" min={0.5} max={6} step={0.1} value={t.logo_height} onChange={(e) => set({ logo_height: Number(e.target.value) })} /></Field>
                  </>}
                </CardBody>
              </Card>
              <MiniPage t={t} blocks={blocks} />
            </div>

            <Card>
              <CardHeader title="Mise en page" />
              <CardBody className="grid gap-4 sm:grid-cols-2">
                <Field label="Titre du document"><Input value={t.title} disabled={ro} onChange={(e) => set({ title: e.target.value })} /></Field>
                <Field label="Bloc titre"><Segmented value={t.title_style} onChange={(v) => set({ title_style: v })} options={[{ value: 'centre', label: 'Centré' }, { value: 'gauche', label: 'À gauche' }, { value: 'bandeau', label: 'Bandeau' }]} /></Field>
                <Field label="Renseignements sur le cours"><Segmented value={t.info_style} onChange={(v) => set({ info_style: v })} options={[{ value: 'ligne', label: 'Sur une ligne' }, { value: 'tableau', label: 'En tableau' }]} /></Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Taille du texte"><Segmented value={String(t.font_size) as '10' | '11' | '12'} onChange={(v) => set({ font_size: Number(v) })} options={[{ value: '10', label: '10' }, { value: '11', label: '11' }, { value: '12', label: '12' }]} /></Field>
                  <Field label="Marges (cm)"><Input type="number" min={1} max={4} step={0.25} value={t.margin} disabled={ro} onChange={(e) => set({ margin: Number(e.target.value) })} /></Field>
                </div>
                <Field label="En-tête, à gauche"><Input value={t.header_left} disabled={ro} onChange={(e) => set({ header_left: e.target.value })} /></Field>
                <Field label="En-tête, à droite"><Input value={t.header_right} disabled={ro} onChange={(e) => set({ header_right: e.target.value })} /></Field>
                <Field label="Pied de page" className="sm:col-span-2"><Input value={t.footer} disabled={ro} onChange={(e) => set({ footer: e.target.value })} /></Field>
                <Field label="Texte sous le titre" className="sm:col-span-2"><Textarea rows={2} value={t.intro} disabled={ro} placeholder="Ex. : Ce plan de cours est conforme à la PIEA du {cegep}." onChange={(e) => set({ intro: e.target.value })} /></Field>
                <Placeholders list={data?.placeholders ?? {}} />
              </CardBody>
            </Card>

            <Card>
              <CardHeader title="Sections, dans l'ordre du document"
                description="Les blocs gris se remplissent avec les données du cours. Ajoutez les textes que votre cégep exige dans chaque plan de cours (PIEA, politique linguistique, droits et responsabilités…)." />
              <CardBody className="space-y-2">
                {t.sections.map((s, i) => {
                  const isBlock = s.kind !== 'text' && s.kind !== 'latex'
                  return (
                    <div key={i} className={cn('rounded-lg border p-3', isBlock ? 'bg-muted/50' : 'bg-card', s.enabled === false && 'opacity-60')}>
                      <div className="flex flex-wrap items-center gap-2">
                        <Switch checked={s.enabled !== false} onChange={(v) => setSec(i, { enabled: v })} aria-label={`Afficher la section ${s.title || blocks[s.kind as OutlineBlock] || ''}`} />
                        <Badge tone={isBlock ? 'default' : 'primary'}>{isBlock ? 'Données du cours' : KIND_LABEL[s.kind]}</Badge>
                        <Input className="h-8 min-w-[12rem] flex-1 text-sm font-medium" value={s.title ?? ''} disabled={ro} aria-label="Titre de la section"
                          placeholder={isBlock ? blocks[s.kind as OutlineBlock] : s.kind === 'latex' ? 'Sans titre' : 'Titre de la section'} onChange={(e) => setSec(i, { title: e.target.value })} />
                        <label className="flex items-center gap-1.5 text-xs text-muted-foreground"><input type="checkbox" className="h-3.5 w-3.5" disabled={ro} checked={!!s.newpage} onChange={(e) => setSec(i, { newpage: e.target.checked })} />Nouvelle page</label>
                        <Button size="icon" variant="ghost" className="h-8 w-8" disabled={ro || i === 0} aria-label="Monter" onClick={() => move(i, -1)}><ArrowUp className="h-3.5 w-3.5" /></Button>
                        <Button size="icon" variant="ghost" className="h-8 w-8" disabled={ro || i === t.sections.length - 1} aria-label="Descendre" onClick={() => move(i, 1)}><ArrowDown className="h-3.5 w-3.5" /></Button>
                        <Button size="icon" variant="ghost" className="h-8 w-8" disabled={ro} aria-label="Retirer la section" onClick={() => set({ sections: t.sections.filter((_, j) => j !== i) })}><Trash2 className="h-3.5 w-3.5" /></Button>
                      </div>
                      {!isBlock && (
                        <Textarea className={cn('mt-2', s.kind === 'latex' && 'font-mono text-xs')} rows={s.kind === 'latex' ? 5 : 4} value={s.text ?? ''} disabled={ro}
                          aria-label={`Texte : ${s.title || 'section'}`}
                          placeholder={s.kind === 'latex' ? '\\begin{tabular}…  (LaTeX inséré tel quel ; {cours}, {session}… sont remplacés)' : "Texte obligatoire du cégep. Une ligne vide sépare les paragraphes ; « - » au début d'une ligne fait une puce. {cegep}, {cours}, {session}… sont remplacés."}
                          onChange={(e) => setSec(i, { text: e.target.value })} />
                      )}
                    </div>
                  )
                })}
                {!ro && <div className="flex flex-wrap gap-2 pt-1">
                  <Button size="sm" variant="outline" onClick={() => set({ sections: [...t.sections, { kind: 'text', title: '', text: '' }] })}><Type className="h-4 w-4" />Texte du cégep</Button>
                  <Button size="sm" variant="outline" onClick={() => set({ sections: [...t.sections, { kind: 'latex', title: '', text: '' }] })}><FileCode2 className="h-4 w-4" />Bloc LaTeX</Button>
                  {missing.length > 0 && <div className="w-56"><Select className="h-8 text-sm" value="" placeholder="Remettre un bloc du cours…" onChange={(v) => set({ sections: [...t.sections, { kind: v as OutlineBlock }] })} options={missing.map((b) => ({ value: b, label: blocks[b] }))} /></div>}
                </div>}
                {t.problems && t.problems.length > 0 && !dirty && <ul className="pt-2 text-xs text-warning">{t.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
              </CardBody>
            </Card>

            <Card>
              <CardHeader title="Aperçu" description="Le PDF avec les données d'un de vos cours, sans enregistrer le modèle." />
              <CardBody className="grid items-end gap-3 md:grid-cols-[1fr_1fr_auto]">
                <Field label="Cours"><Select value={course} onChange={setCourse} options={courses.map((c) => ({ value: c.code, label: c.code }))} /></Field>
                <Field label="Échéancier" hint={coursePlans.length ? undefined : <>Aucun échéancier pour ce cours : <Link className="text-primary hover:underline" to="/echeancier">créez-en un</Link>.</>}>
                  <Select value={planName} onChange={setPlanName} placeholder="Aucun échéancier" options={coursePlans.map((p) => ({ value: p.name, label: p.name }))} />
                </Field>
                <Button variant="outline" onClick={preview} disabled={!planName || !!busy}>{busy === 'pdf' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Eye className="h-4 w-4" />}Aperçu PDF</Button>
              </CardBody>
            </Card>

            {!ro && (
              <details className="rounded-xl border bg-card shadow-sm">
                <summary className="cursor-pointer px-4 py-3 text-sm font-medium sm:px-5">Avancé : préambule LaTeX</summary>
                <div className="border-t p-4 sm:p-5">
                  <Textarea rows={4} className="font-mono text-xs" value={t.preamble} placeholder={'\\usepackage{helvet}\n\\renewcommand{\\familydefault}{\\sfdefault}'} onChange={(e) => set({ preamble: e.target.value })} />
                  <p className="mt-1.5 text-xs text-muted-foreground">Ajouté avant \begin{'{document}'} : polices, paquets, commandes de votre cégep.</p>
                </div>
              </details>
            )}
          </div>
        )}
      </div>

      <Dialog open={!!pdf} onOpenChange={(v) => !v && setPdf(null)} title={`Aperçu · ${t?.name ?? ''}`} className="max-w-4xl"
        description={pdf && <a className="inline-flex items-center gap-1 font-medium text-primary hover:underline" href={`/api/previews/${pdf.id}.pdf`} download={pdf.name}><Download className="h-4 w-4" />Télécharger {pdf.name}</a>}>
        {pdf && <PdfView title="Aperçu du plan de cours" url={`/api/previews/${pdf.id}.pdf`} name={pdf.name} className="h-[75vh]" />}
      </Dialog>
      {confirmDialog}
    </div>
  )
}

function Placeholders({ list }: { list: Record<string, string> }) {
  return (
    <div className="sm:col-span-2">
      <p className="mb-1.5 text-xs text-muted-foreground">Champs remplacés dans l’en-tête, le pied de page et les textes :</p>
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(list).map(([k, label]) => (
          <button key={k} type="button" title={`${label} · cliquer pour copier`} className="cursor-pointer rounded-md border bg-muted px-1.5 py-0.5 font-mono text-xs hover:bg-accent"
            onClick={() => navigator.clipboard?.writeText(`{${k}}`).then(() => toast.success(`{${k}} copié`), () => undefined)}>{`{${k}}`}</button>
        ))}
      </div>
    </div>
  )
}

/** A thumbnail of the first page: title block, colour and the order of the sections. */
function MiniPage({ t, blocks }: { t: OutlineTemplate; blocks: Record<string, string> }) {
  const accent = `#${t.accent}`
  const logo = t.logo ? <img src={fileUrl(`/api/figures/${encodeURIComponent(t.logo)}`)} alt="" className="max-h-6 max-w-12 object-contain" /> : t.builtin ? null : <Building2 className="h-5 w-5 text-neutral-300" />
  const titleLines = <><div className="text-[10px] font-bold leading-tight" style={{ color: t.title_style === 'bandeau' ? '#fff' : accent }}>{t.title || 'Plan de cours'}</div><div className="text-[7px] leading-tight opacity-80">{t.school || 'Cégep'}</div></>
  return (
    <div className="hidden xl:block" aria-hidden>
      <div className="sticky top-24 aspect-[8.5/11] overflow-hidden rounded-md border bg-white p-3 text-neutral-800 shadow-md">
        <div className="mb-2 flex justify-between text-[6px] text-neutral-400">
          <span className="flex items-center gap-1">{t.logo_position === 'entete' && t.logo && <img src={fileUrl(`/api/figures/${encodeURIComponent(t.logo)}`)} alt="" className="h-2.5" />}{t.header_left}</span><span>{t.header_right}</span>
        </div>
        {t.title_style === 'bandeau' ? (
          <div className={cn('flex items-center gap-2', t.logo_position !== 'gauche' && 'flex-col items-stretch')}>
            {t.logo_position !== 'entete' && logo && <div className="flex justify-center">{logo}</div>}
            <div className="flex-1 rounded-sm p-1.5 text-white" style={{ background: accent }}>{titleLines}</div>
          </div>
        ) : t.title_style === 'gauche' || t.logo_position === 'gauche' ? (
          <div className="flex items-center gap-2 border-b pb-1" style={{ borderColor: accent }}>{t.logo_position !== 'entete' && logo}<div>{titleLines}</div></div>
        ) : (
          <div className="flex flex-col items-center gap-0.5 text-center">{t.logo_position !== 'entete' && logo}{titleLines}</div>
        )}
        <div className="mt-2 space-y-1.5">
          {t.sections.filter((s) => s.enabled !== false).slice(0, 9).map((s, i) => (
            <div key={i}>
              <div className="truncate text-[7px] font-semibold" style={{ color: accent }}>{s.title || blocks[s.kind] || (s.kind === 'latex' ? 'LaTeX' : 'Texte')}</div>
              <div className="mt-0.5 h-1 w-full rounded bg-neutral-200" /><div className="mt-0.5 h-1 w-2/3 rounded bg-neutral-200" />
            </div>
          ))}
        </div>
        <div className="absolute inset-x-0 bottom-1.5 text-center text-[6px] text-neutral-400">{t.footer}</div>
      </div>
    </div>
  )
}

/** Fields compared to detect unsaved changes (the server adds problems). */
function strip(t: OutlineTemplate) {
  const { problems: _p, ...rest } = t
  void _p
  return rest
}
