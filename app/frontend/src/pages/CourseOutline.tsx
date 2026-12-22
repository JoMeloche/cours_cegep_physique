import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { AlertTriangle, Download, Eye, FileUp, LayoutTemplate, Loader2, Plus, Save, Sparkles, Trash2 } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { PdfView } from '@/components/PdfView'
import { api, type Course, type CourseOutline as Outline, type Evaluation, type OutlineTemplates, type PlanSummary } from '@/lib/api'
import { cn } from '@/lib/utils'
import { pickCourse, useRememberCourse } from '@/lib/nav'

const fr = (n: number) => String(Math.round(n * 100) / 100).replace('.', ',')

export default function CourseOutline() {
  const [courses, setCourses] = useState<Course[]>([])
  const [plans, setPlans] = useState<PlanSummary[]>([])
  const [course, setCourse] = useState('')
  useRememberCourse(course)
  const [planName, setPlanName] = useState('')
  const [o, setO] = useState<Outline | null>(null)
  const [saved, setSaved] = useState('')
  const [busy, setBusy] = useState<'save' | 'pdf' | 'suggest' | null>(null)
  const [pdf, setPdf] = useState<{ id: string; name: string } | null>(null)
  const [tpls, setTpls] = useState<OutlineTemplates | null>(null)

  const [params] = useSearchParams()
  useEffect(() => {
    api.outlineTemplates().then(setTpls).catch(() => undefined)
    Promise.all([api.courses(), api.plans()]).then(async ([cs, ps]) => {
      setCourses(cs); setPlans(ps)
      const first = await pickCourse(cs, params.get('course'))
      if (first) setCourse(first)
    }).catch((e) => toast.error(e.message))
  }, [])

  const coursePlans = plans.filter((p) => p.course === course && !p.error)
  useEffect(() => {
    if (!course) return
    setO(null)
    api.courseOutline(course).then((r) => { setO(r); setSaved(JSON.stringify(strip(r))) }).catch((e) => toast.error(e.message))
    setPlanName(coursePlans[0]?.name ?? '')
  }, [course, plans]) // eslint-disable-line react-hooks/exhaustive-deps

  const courseObj = courses.find((c) => c.code === course)
  const topics = courseObj?.topics ?? []
  const dirty = !!o && JSON.stringify(strip(o)) !== saved
  const set = (p: Partial<Outline>) => o && setO({ ...o, ...p })
  const total = useMemo(() => (o?.evaluations ?? []).reduce((a, e) => a + (Number(e.weight) || 0), 0), [o])
  const examRefs = (courseObj?.exams ?? []).map((n) => ({ value: `exam:${n}`, label: n === 'final' ? 'Examen final' : `Examen ${n}` }))
  const refOptions = [{ value: '__none', label: 'Date écrite à la main' }, ...examRefs,
    ...(examRefs.some((x) => x.value === 'exam:final') ? [] : [{ value: 'exam:final', label: 'Examen final' }]),
    { value: 'labs', label: 'Laboratoires (période)' }, { value: 'quizzes', label: 'Quiz de préparation' }]

  async function save() {
    if (!o) return
    setBusy('save')
    try { const r = await api.saveCourseOutline(o); setO(r); setSaved(JSON.stringify(strip(r))); toast.success('Plan de cours enregistré') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  async function suggest() {
    if (!planName) return
    setBusy('suggest')
    try {
      const ev = await api.suggestEvaluations(course, planName)
      set({ evaluations: ev })
      toast.success(`${ev.length} évaluation${ev.length > 1 ? 's' : ''} tirée${ev.length > 1 ? 's' : ''} de l'échéancier`, { description: 'Ajustez les pondérations selon votre département.' })
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  async function makePdf() {
    if (!o || !planName) return
    setBusy('pdf')
    try { const r = await api.courseOutlinePdf(course, planName, o); setPdf({ id: r.pdf, name: r.name }); r.problems.forEach((p) => toast.warning(p)) }
    catch (e) { toast.error((e as Error).message, { duration: 12000 }) } finally { setBusy(null) }
  }

  const comp = o?.competency
  return (
    <div>
      <PageHeader title="Plan de cours" subtitle="Compétence, évaluations et politiques : le PDF prend ses dates dans l'échéancier choisi."
        actions={<>
          {dirty && <span className="text-sm text-warning" role="status">Modifications non enregistrées</span>}
          <Link to={`/importer?kind=plan_de_cours&course=${encodeURIComponent(course)}`} className="inline-flex h-9 items-center gap-1.5 rounded-lg px-3 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"><FileUp className="h-4 w-4" />Importer</Link>
          <Button variant="outline" onClick={makePdf} disabled={!o || !planName || !!busy} title={planName ? undefined : "Créez d'abord un échéancier pour ce cours"}>
            {busy === 'pdf' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Eye className="h-4 w-4" />}PDF du plan de cours</Button>
          <Button onClick={save} disabled={!o || !dirty || !!busy}>{busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}Enregistrer</Button>
        </>} />
      <div className="grid grid-cols-1 gap-6 p-4 sm:p-6 lg:p-8 xl:grid-cols-2">
        <Card className="xl:col-span-2">
          <CardBody className="grid gap-4 pt-5 md:grid-cols-3">
            <Field label="Cours"><Select value={course} onChange={setCourse} options={courses.map((c) => ({ value: c.code, label: <span>{c.code} <span className="text-muted-foreground">· {c.full_title ?? c.title}</span></span> }))} /></Field>
            <Field label="Échéancier (dates du PDF)" hint={coursePlans.length ? undefined : 'Aucun échéancier pour ce cours : créez-en un dans l’écran Échéancier.'}>
              <Select value={planName} onChange={setPlanName} placeholder="Aucun échéancier" options={coursePlans.map((p) => ({ value: p.name, label: `${p.name}${p.group ? ` · groupe ${p.group}` : ''}` }))} />
            </Field>
            <Field label="Modèle du cégep" hint={<Link to={`/plan-de-cours/modeles${course ? `?course=${encodeURIComponent(course)}` : ''}`} className="inline-flex items-center gap-1 font-medium text-primary hover:underline"><LayoutTemplate className="h-3.5 w-3.5" />Gérer les modèles (logo, en-tête, PIEA…)</Link>}>
              <Select value={o?.template || '__default'} onChange={(v) => set({ template: v === '__default' ? '' : v })}
                options={[{ value: '__default', label: `Par défaut · ${tpls?.templates.find((x) => x.id === tpls.default)?.name ?? 'Modèle de base'}` },
                  ...(tpls?.templates ?? []).map((x) => ({ value: x.id, label: x.name })),
                  ...(o?.template && tpls && !tpls.templates.some((x) => x.id === o.template) ? [{ value: o.template, label: `${o.template} (supprimé : modèle par défaut)` }] : [])]} />
            </Field>
          </CardBody>
        </Card>

        {!o ? <div className="py-16 text-center xl:col-span-2"><Loader2 className="mx-auto h-6 w-6 animate-spin text-muted-foreground" /></div> : <>
          <Card>
            <CardHeader title="Le cours" />
            <CardBody className="grid gap-3 sm:grid-cols-2">
              <Field label="Programme"><Input value={o.program} placeholder="Sciences de la nature (200.B0)" onChange={(e) => set({ program: e.target.value })} /></Field>
              <Field label="Pondération"><Input value={o.ponderation} placeholder="3-2-3" onChange={(e) => set({ ponderation: e.target.value })} /></Field>
              <Field label="Unités"><Input value={o.credits} placeholder="2,66" onChange={(e) => set({ credits: e.target.value })} /></Field>
              <Field label="Préalable"><Input value={o.prerequisites} onChange={(e) => set({ prerequisites: e.target.value })} /></Field>
              <Field label="Présentation du cours" className="sm:col-span-2"><Textarea rows={5} value={o.description} onChange={(e) => set({ description: e.target.value })}
                placeholder="Place du cours dans le programme, intentions éducatives… Une ligne vide sépare les paragraphes ; « - » au début d'une ligne fait une puce." /></Field>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Enseignants" description="Vide : le professeur par défaut des Paramètres." />
            <CardBody className="space-y-3">
              {o.contacts.map((c, i) => (
                <div key={i} className="grid gap-2 rounded-lg border p-3 sm:grid-cols-2">
                  <Field label="Nom"><Input value={c.name} onChange={(e) => set({ contacts: o.contacts.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} /></Field>
                  <Field label="Bureau"><Input value={c.office ?? ''} onChange={(e) => set({ contacts: o.contacts.map((x, j) => (j === i ? { ...x, office: e.target.value } : x)) })} /></Field>
                  <Field label="Courriel"><Input value={c.email ?? ''} onChange={(e) => set({ contacts: o.contacts.map((x, j) => (j === i ? { ...x, email: e.target.value } : x)) })} /></Field>
                  <Field label="Téléphone (poste)"><Input value={c.phone ?? ''} onChange={(e) => set({ contacts: o.contacts.map((x, j) => (j === i ? { ...x, phone: e.target.value } : x)) })} /></Field>
                  <Field label="Disponibilités" className="sm:col-span-2"><Input value={c.availability ?? ''} placeholder="Mardi 13 h à 15 h, jeudi 10 h à 11 h, ou sur rendez-vous" onChange={(e) => set({ contacts: o.contacts.map((x, j) => (j === i ? { ...x, availability: e.target.value } : x)) })} /></Field>
                  <div className="sm:col-span-2"><Button size="sm" variant="ghost" onClick={() => set({ contacts: o.contacts.filter((_, j) => j !== i) })}><Trash2 className="h-3.5 w-3.5" />Retirer</Button></div>
                </div>
              ))}
              <Button size="sm" variant="outline" onClick={() => set({ contacts: [...o.contacts, { name: '' }] })}><Plus className="h-4 w-4" />Enseignant</Button>
            </CardBody>
          </Card>

          <Card className="xl:col-span-2">
            <CardHeader title="Compétence visée" description="Le code et les éléments du devis ministériel. Associez chaque thème de la banque aux éléments qu'il sert : l'écran Générer montre alors ce que couvre chaque examen." />
            <CardBody className="space-y-4">
              <div className="grid gap-3 md:grid-cols-[10rem_minmax(0,1fr)]">
                <Field label="Code"><Input value={comp!.code} placeholder="00UT" onChange={(e) => set({ competency: { ...comp!, code: e.target.value } })} /></Field>
                <Field label="Énoncé"><Input value={comp!.statement} placeholder="Énoncé de la compétence, tel que dans le devis" onChange={(e) => set({ competency: { ...comp!, statement: e.target.value } })} /></Field>
              </div>
              <div className="space-y-2">
                <div className="text-sm font-medium">Éléments de la compétence</div>
                {comp!.elements.map((el, i) => (
                  <div key={i} className="flex items-center gap-2">
                    <Input className="h-8 w-14 px-2 text-center text-xs" value={el.id} aria-label={`Numéro de l'élément ${i + 1}`} onChange={(e) => set({ competency: { ...comp!, elements: comp!.elements.map((x, j) => (j === i ? { ...x, id: e.target.value } : x)) } })} />
                    <Input className="h-8 flex-1 text-xs" value={el.text} aria-label={`Texte de l'élément ${i + 1}`} onChange={(e) => set({ competency: { ...comp!, elements: comp!.elements.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) } })} />
                    <Button size="icon" variant="ghost" className="h-8 w-8" aria-label={`Retirer l'élément ${el.id}`} onClick={() => set({ competency: { ...comp!, elements: comp!.elements.filter((_, j) => j !== i) } })}><Trash2 className="h-3.5 w-3.5" /></Button>
                  </div>
                ))}
                <Button size="sm" variant="ghost" className="text-primary" onClick={() => set({ competency: { ...comp!, elements: [...comp!.elements, { id: String(comp!.elements.length + 1), text: '' }] } })}><Plus className="h-3.5 w-3.5" />Ajouter un élément</Button>
              </div>
              {comp!.elements.length > 0 && topics.length > 0 && (
                <div className="overflow-x-auto rounded-lg border">
                  <table className="w-full text-sm">
                    <thead className="bg-muted text-xs text-muted-foreground"><tr><th className="px-3 py-2 text-left font-medium">Thème de la banque</th>
                      {comp!.elements.map((e) => <th key={e.id} className="px-2 py-2 text-center font-medium" title={e.text}>Élém. {e.id}</th>)}</tr></thead>
                    <tbody>
                      {topics.map((t) => {
                        const ids = o.topic_elements[t.name] ?? []
                        return (
                          <tr key={t.name} className="border-t">
                            <td className="px-3 py-1.5">{t.label}</td>
                            {comp!.elements.map((e) => (
                              <td key={e.id} className="px-2 py-1.5 text-center">
                                <input type="checkbox" className="h-4 w-4 cursor-pointer accent-[var(--color-primary,#4f46e5)]" aria-label={`${t.label} sert l'élément ${e.id}`} checked={ids.includes(e.id)}
                                  onChange={(ev) => {
                                    const next = ev.target.checked ? [...ids, e.id] : ids.filter((x) => x !== e.id)
                                    const te = { ...o.topic_elements }
                                    if (next.length) te[t.name] = next; else delete te[t.name]
                                    set({ topic_elements: te })
                                  }} />
                              </td>
                            ))}
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </CardBody>
          </Card>

          <Card className="xl:col-span-2">
            <CardHeader title="Évaluation des apprentissages"
              description="Les dates viennent de l'échéancier : examens, période des laboratoires, quiz."
              action={<div className="flex items-center gap-2">
                <Badge tone={Math.abs(total - 100) < 0.01 ? 'success' : 'warning'}>Total {fr(total)} %</Badge>
                <Button size="sm" variant="outline" onClick={suggest} disabled={!planName || !!busy}>{busy === 'suggest' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}Proposer d'après l'échéancier</Button>
              </div>} />
            <CardBody className="space-y-2">
              {o.evaluations.map((ev, i) => {
                const upd = (p: Partial<Evaluation>) => set({ evaluations: o.evaluations.map((x, j) => (j === i ? { ...x, ...p } : x)) })
                return (
                  <div key={i} className="grid grid-cols-12 items-end gap-2">
                    <Field label={i === 0 ? 'Évaluation' : ''} className="col-span-12 md:col-span-4"><Input className="h-8 text-xs" value={ev.label} onChange={(e) => upd({ label: e.target.value })} /></Field>
                    <Field label={i === 0 ? 'Date' : ''} className="col-span-6 md:col-span-3"><Select className="h-8 text-xs" value={ev.ref || '__none'} onChange={(v) => upd({ ref: v === '__none' ? '' : v })} options={refOptions} /></Field>
                    <Field label={i === 0 ? 'Date à la main' : ''} className="col-span-6 md:col-span-3"><Input className="h-8 text-xs" value={ev.when ?? ''} placeholder={ev.ref ? 'Selon l’échéancier' : 'Semaine 15'} onChange={(e) => upd({ when: e.target.value })} /></Field>
                    <Field label={i === 0 ? '%' : ''} className="col-span-8 md:col-span-1"><Input className="h-8 px-2 text-xs" type="number" min={0} max={100} value={ev.weight} onChange={(e) => upd({ weight: Number(e.target.value) })} /></Field>
                    <div className="col-span-4 flex justify-end md:col-span-1"><Button size="icon" variant="ghost" className="h-8 w-8" aria-label={`Retirer ${ev.label}`} onClick={() => set({ evaluations: o.evaluations.filter((_, j) => j !== i) })}><Trash2 className="h-3.5 w-3.5" /></Button></div>
                  </div>
                )
              })}
              {Math.abs(total - 100) > 0.01 && o.evaluations.length > 0 && <p className="flex items-center gap-1.5 text-xs text-warning"><AlertTriangle className="h-3.5 w-3.5" />La somme des pondérations doit faire 100 %.</p>}
              <Button size="sm" variant="ghost" className="text-primary" onClick={() => set({ evaluations: [...o.evaluations, { label: '', weight: 0 }] })}><Plus className="h-3.5 w-3.5" />Ajouter une évaluation</Button>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Matériel requis et médiagraphie" />
            <CardBody><Textarea rows={6} value={o.materials} placeholder={'- Calculatrice scientifique non programmable\n- Manuel : …'} onChange={(e) => set({ materials: e.target.value })} /></CardBody>
          </Card>

          <Card>
            <CardHeader title="Politiques et règles" description="Règles propres à ce cours ou à votre département. Les textes que le cégep impose à tous (PIEA…) vont dans le modèle du cégep." />
            <CardBody className="space-y-3">
              {o.policies.map((p, i) => (
                <div key={i} className="space-y-1.5 rounded-lg border p-3">
                  <div className="flex items-center gap-2">
                    <Input className="h-8 flex-1 text-sm font-medium" value={p.title} aria-label={`Titre de la politique ${i + 1}`} onChange={(e) => set({ policies: o.policies.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)) })} />
                    <Button size="icon" variant="ghost" className="h-8 w-8" aria-label={`Retirer ${p.title}`} onClick={() => set({ policies: o.policies.filter((_, j) => j !== i) })}><Trash2 className="h-3.5 w-3.5" /></Button>
                  </div>
                  <Textarea rows={3} value={p.text} aria-label={`Texte : ${p.title}`} onChange={(e) => set({ policies: o.policies.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })} />
                </div>
              ))}
              <Button size="sm" variant="outline" onClick={() => set({ policies: [...o.policies, { title: '', text: '' }] })}><Plus className="h-4 w-4" />Politique</Button>
            </CardBody>
          </Card>
        </>}
      </div>

      <Dialog open={!!pdf} onOpenChange={(v) => !v && setPdf(null)} title="Plan de cours" className="max-w-4xl"
        description={pdf && <a className={cn('inline-flex items-center gap-1 font-medium text-primary hover:underline')} href={`/api/previews/${pdf.id}.pdf`} download={pdf.name}><Download className="h-4 w-4" />Télécharger {pdf.name}</a>}>
        {pdf && <PdfView title="Plan de cours" url={`/api/previews/${pdf.id}.pdf`} name={pdf.name} className="h-[75vh]" />}
      </Dialog>
    </div>
  )
}

/** Fields compared to detect unsaved changes (the server adds totals and problems). */
function strip(o: Outline) {
  const { total_weight: _t, problems: _p, saved: _s, ...rest } = o
  void _t; void _p; void _s
  return rest
}
