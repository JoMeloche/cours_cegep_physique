import { useCallback, useEffect, useMemo, useState } from 'react'
import { deletedToast } from '@/lib/undo'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { ArrowLeft, BarChart3, Bot, ClipboardList, ClipboardPaste, Download, FileText, FlaskConical, Loader2, Plus, Save, Trash2, Upload, Users } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { useConfirm } from '@/components/ui/confirm'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import { fr, notesCsvUrl, omnivoxCsvUrl, omnivoxPreview, pct, results, type OmnivoxOptions, type OmnivoxPreview, type ResultSet, type SetSummary, type Sources, type StudentRow } from '@/lib/results'
import { PlaceGroups, ScopeEmpty, ScopePicker } from '@/components/SessionScope'
import { byPlace, currentScope, inScope, sessionChoices, sessionLabel, sessionName, useScope } from '@/lib/sessions'
import { cn } from '@/lib/utils'

export default function Results() {
  const { id } = useParams()
  return id ? <SetEditor id={id} /> : <Overview />
}

/* ------------------------------------------------------------------ list + new */
function Overview() {
  const [sets, setSets] = useState<SetSummary[] | null>(null)
  const scope = useScope()
  const shown = (sets ?? []).filter((s) => inScope(s, scope))
  useEffect(() => { results.sets().then(setSets).catch((e) => { toast.error(e.message); setSets([]) }) }, [])
  return (
    <div>
      <PageHeader title="Saisie des notes" subtitle="Les notes de chaque examen et laboratoire corrigé : tapées ici, collées depuis Excel ou venues de la Correction assistée."
        actions={<>
          {!!sets?.length && <ScopePicker items={sets} />}
          <Link to="/statistiques"><Button variant="outline"><BarChart3 className="h-4 w-4" />Statistiques</Button></Link>
        </>} />
      <div className="grid grid-cols-1 gap-6 p-4 sm:p-6 lg:p-8 xl:grid-cols-5">
        <div className="xl:col-span-2"><NewSet /></div>
        <Card className="xl:col-span-3">
          <CardHeader title="Évaluations corrigées" description="Les copies confirmées dans la Correction assistée s'ajoutent toutes seules." />
          <CardBody className="p-0 sm:p-0">
            {sets === null ? <div className="grid place-items-center p-10"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
              : !sets.length ? <p className="p-6 text-sm text-muted-foreground">Aucune note pour l'instant. Choisissez un examen produit ou un laboratoire pour commencer.</p>
              : !shown.length ? <ScopeEmpty what="Aucune note" hidden={sets.length} />
              : <div className="p-3 sm:p-4"><PlaceGroups id="notes" dense items={shown} noun={(n) => `${n} évaluation${n > 1 ? 's' : ''}`} render={(list) => <ul className="divide-y overflow-hidden rounded-lg border">
                {list.map((s) => (
                  <li key={s.id}>
                    <Link to={`/resultats/${s.id}`} className="flex items-center gap-4 px-4 py-3 hover:bg-muted/60 sm:px-5">
                      <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent text-primary">
                        {s.kind === 'exam' ? <FileText className="h-4 w-4" /> : <FlaskConical className="h-4 w-4" />}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium">{s.title}</div>
                        <div className="truncate text-xs text-muted-foreground">{s.professors.length ? s.professors.join(', ') : s.kind === 'exam' ? 'Examen' : 'Laboratoire'}</div>
                      </div>
                      <div className="hidden text-right text-xs text-muted-foreground sm:block">
                        <div>{s.n_graded} copie{s.n_graded > 1 ? 's' : ''}</div>
                        {!!s.n_from_correction && <div className="inline-flex items-center gap-1"><Bot className="h-3 w-3" />{s.n_from_correction} de l'IA</div>}
                      </div>
                      {s.published && <Badge tone="success" className="hidden sm:inline-flex">Publié</Badge>}
                      <Badge tone={s.mean === null ? 'default' : 'primary'} className="w-16 justify-center tabular-nums">{pct(s.mean)}</Badge>
                    </Link>
                  </li>
                ))}
              </ul>} /></div>}
          </CardBody>
        </Card>
      </div>
    </div>
  )
}

function NewSet() {
  const nav = useNavigate()
  const [src, setSrc] = useState<Sources | null>(null)
  const [kind, setKind] = useState<'exam' | 'lab'>('exam')
  const [exam, setExam] = useState('')
  const [lab, setLab] = useState('')
  const [session, setSession] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { results.sources().then((s) => { setSrc(s); setSession(currentScope().session || s.session) }).catch((e) => toast.error(e.message)) }, [])
  const labKey = (l: Sources['labs'][number]) => `${l.id}|${l.variant}`
  const examKey = (e: Sources['exams'][number]) => `${e.course}|${e.folder}|${e.makeup ? 1 : 0}`
  const create = async () => {
    setBusy(true)
    try {
      let rs: ResultSet
      if (kind === 'exam') {
        const e = src!.exams.find((x) => examKey(x) === exam)!
        rs = await results.create({ kind, course: e.course, folder: e.folder, makeup: e.makeup })
      } else {
        const l = src!.labs.find((x) => labKey(x) === lab)!
        rs = await results.create({ kind, lab: l.id, variant: l.variant || undefined, session })
      }
      nav(`/resultats/${rs.id}`)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Card>
      <CardHeader title="Nouvelle saisie" description="Une évaluation à la fois. Si elle existe déjà, vous la retrouvez telle quelle." />
      <CardBody className="space-y-4">
        <Segmented value={kind} onChange={setKind} options={[{ value: 'exam', label: 'Examen' }, { value: 'lab', label: 'Laboratoire' }]} aria-label="Type d'évaluation" />
        {!src ? <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /> : kind === 'exam' ? (
          <Field label="Examen produit" hint={!src.exams.length ? 'Générez d’abord un examen : sa structure (questions, parties, points par version) sert à la saisie.' : undefined}>
            <Select value={exam} onChange={setExam} placeholder="Choisir un examen"
              options={[...src.exams].sort(byPlace).map((e) => ({ value: examKey(e), group: sessionName(e.session), label: `${e.course} · ${e.label} · ${e.session}${e.n_versions ? ` · ${e.n_versions} versions` : ''}` }))} />
          </Field>
        ) : (
          <div className="grid gap-4">
            <Field label="Laboratoire" hint={!src.labs.length ? 'Ajoutez une grille d’évaluation à un laboratoire pour saisir ses notes.' : undefined}>
              <Select value={lab} onChange={setLab} placeholder="Choisir un laboratoire"
                options={[...src.labs].sort(byPlace).map((l) => ({ value: labKey(l), label: `${l.course} · ${l.number ? `Labo ${l.number} : ` : ''}${l.title}${l.variant ? ` · ${l.variant}` : ''} (/${String(l.grid_total).replace('.', ',')})` }))} />
            </Field>
            <Field label="Session"><Select aria-label="Session" value={session} onChange={setSession} options={sessionChoices(session).map((s) => ({ value: s, label: sessionLabel(s) }))} /></Field>
          </div>
        )}
        <Button onClick={create} disabled={busy || (kind === 'exam' ? !exam : !lab || !/^[AHE]\d{2}$/.test(session))}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}Saisir les notes
        </Button>
      </CardBody>
    </Card>
  )
}

/* ------------------------------------------------------------------ the grid */
const ALL = '__'
const newRow = (): StudentRow => ({ id: `n${Math.random().toString(36).slice(2, 10)}`, name: '', da: '', group: '', teacher: '', version: null, absent: false, scores: {}, source: 'manuel' })
const num = (s: string) => { const x = Number(s.replace(',', '.').trim()); return s.trim() === '' || !Number.isFinite(x) ? null : x }

function SetEditor({ id }: { id: string }) {
  const nav = useNavigate()
  const [rs, setRs] = useState<ResultSet | null>(null)
  const [rows, setRows] = useState<StudentRow[]>([])
  const [groups, setGroups] = useState<{ code: string; teacher: string }[]>([])
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [paste, setPaste] = useState(false)
  const [teamOpen, setTeamOpen] = useState(false)
  const [omnivoxOpen, setOmnivoxOpen] = useState(false)
  const [confirmEl, confirm] = useConfirm()
  const apply = useCallback((r: ResultSet) => { setRs(r); setRows(r.students); setGroups(r.groups); setDirty(false) }, [])
  useEffect(() => { results.get(id).then(apply).catch((e) => toast.error(e.message)) }, [id, apply])
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const versions = useMemo(() => Object.keys(rs?.versions ?? {}).sort((a, b) => Number(a) - Number(b)), [rs])
  /** Which columns exist in each version (a « different » exam has other questions per version). */
  const colsOf = useMemo(() => {
    const m: Record<string, Set<string>> = {}
    for (const v of versions) m[v] = new Set((rs?.versions?.[v] ?? []).flatMap((q) => q.parts.map((p) => `${q.number}/${p.key}`)))
    return m
  }, [rs, versions])
  const maxOf = (v?: number | null) => {
    if (!rs) return 0
    if (rs.kind === 'lab') return rs.columns.reduce((a, c) => a + c.points, 0)
    const qs = rs.versions?.[String(v ?? versions[0])] ?? []
    return qs.reduce((a, q) => a + q.parts.reduce((b, p) => b + p.points, 0), 0)
  }
  const totalOf = (r: StudentRow) => {
    if (r.absent) return null
    const sc = r.scores
    if ('total' in sc) return sc.total
    const keys = rs?.kind === 'exam' ? [...(colsOf[String(r.version ?? versions[0])] ?? [])] : rs?.columns.map((c) => c.key) ?? []
    const vals = keys.map((k) => sc[k]).filter((x) => x !== undefined)
    const whole = Object.entries(sc).filter(([k]) => k.endsWith('/*')).reduce((a, [, v]) => a + v, 0)
    return vals.length || whole ? vals.reduce((a, b) => a + b, 0) + whole : null
  }
  const edit = (i: number, patch: Partial<StudentRow>) => { setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r))); setDirty(true) }
  const setScore = (i: number, key: string, raw: string) => {
    const x = num(raw)
    const sc = { ...rows[i].scores }
    if (x === null) delete sc[key]; else sc[key] = x
    edit(i, { scores: sc })
  }
  const save = async () => {
    setSaving(true)
    try {
      const r = await results.save(id, { students: rows.filter((r) => r.name.trim()), groups })
      apply(r)
      toast.success('Notes enregistrées')
    } catch (e) { toast.error((e as Error).message) } finally { setSaving(false) }
  }
  const remove = async () => {
    if (!(await confirm({ title: 'Supprimer ces notes ?', description: 'Les notes de cette évaluation sortent des statistiques. Les corrections de l’IA restent dans Correction assistée.' }))) return
    const r = await results.remove(id).catch((e) => { toast.error((e as Error).message); return null })
    if (!r) return
    deletedToast('Notes supprimées', r.trash_id, () => nav(`/resultats/${id}`))
    nav('/resultats')
  }
  if (!rs) return <div className="grid min-h-[50vh] place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
  const groupCodes = groups.map((g) => g.code)
  const teacherOptions = [...new Set([...(rs.professors ?? []), ...groups.map((g) => g.teacher), ...rs.teachers].filter(Boolean))]
  const graded = rows.map(totalOf)
  const pcts = graded.map((t, i) => (t === null ? null : (100 * t) / (maxOf(rows[i].version) || 1)))
  const valid = pcts.filter((x): x is number => x !== null)
  const mean = valid.length ? valid.reduce((a, b) => a + b, 0) / valid.length : null

  return (
    <div>
      {confirmEl}
      <PageHeader title={rs.title} subtitle={<>{rs.course}{rs.professors.length ? ` · ${rs.professors.join(', ')}` : ''} · {rs.kind === 'exam' ? `${versions.length} version${versions.length > 1 ? 's' : ''}` : `${rs.columns.length} critères`}</>}
        actions={<>
          <Link to="/resultats"><Button variant="ghost"><ArrowLeft className="h-4 w-4" />Évaluations</Button></Link>
          <Link to={`/statistiques?set=${rs.id}`}><Button variant="outline"><BarChart3 className="h-4 w-4" />Statistiques</Button></Link>
          <Button onClick={save} disabled={!dirty || saving}>{saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}Enregistrer</Button>
        </>} />
      <div className="space-y-6 p-4 sm:p-6 lg:p-8">
        <div className="grid gap-4 sm:grid-cols-4">
          <Tile label="Copies saisies" value={String(valid.length)} />
          <Tile label="Moyenne" value={pct(mean)} />
          <Tile label="Absents" value={String(rows.filter((r) => r.absent).length)} />
          <Tile label="Venues de l'IA" value={String(rows.filter((r) => r.source.startsWith('correction')).length)} />
        </div>
        <Card>
          <CardHeader title="Notes" description={<>Points par {rs.kind === 'exam' ? 'partie de question' : 'critère'} ; une case vide compte pour 0. Collez un tableau Excel pour aller plus vite.</>}
            action={<div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" onClick={() => setTeamOpen(true)}><Users className="h-4 w-4" />Groupes et professeurs</Button>
              <Button size="sm" variant="outline" onClick={() => setPaste(true)} disabled={dirty} title={dirty ? 'Enregistrez d’abord' : undefined}><ClipboardPaste className="h-4 w-4" />Coller depuis Excel</Button>
              <Button size="sm" variant="outline" onClick={() => setOmnivoxOpen(true)} disabled={dirty} title={dirty ? 'Enregistrez d’abord' : 'Fichier à importer dans Léa (Omnivox)'}><Upload className="h-4 w-4" />Exporter pour Omnivox</Button>
              <a href={notesCsvUrl(rs.id)}><Button size="sm" variant="ghost"><Download className="h-4 w-4" />Gabarit / export CSV</Button></a>
            </div>} />
          <div className="overflow-x-auto">
            <table className="w-full min-w-max text-sm">
              <thead className="bg-muted/50 text-xs text-muted-foreground">
                <tr>
                  <th className="sticky left-0 z-[1] bg-muted px-3 py-2 text-left font-medium">Étudiant</th>
                  <th className="px-2 py-2 text-left font-medium" title="Numéro de demande d'admission (matricule) : c'est lui qui relie la note à l'étudiant dans Omnivox">No de DA</th>
                  <th className="px-2 py-2 text-left font-medium">Groupe</th>
                  <th className="px-2 py-2 text-left font-medium">Professeur</th>
                  {rs.kind === 'exam' && versions.length > 1 && <th className="px-2 py-2 text-left font-medium">Version</th>}
                  <th className="px-2 py-2 font-medium">Abs.</th>
                  {rs.columns.map((c) => (
                    <th key={c.key} className="px-1 py-2 text-center font-medium" title={c.label}>
                      <div className="text-foreground">{c.short}</div><div className="font-normal">/{fr(c.points, 2)}</div>
                    </th>
                  ))}
                  <th className="px-3 py-2 text-right font-medium">Total</th>
                  <th className="px-2 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((r, i) => {
                  const here = rs.kind === 'exam' ? colsOf[String(r.version ?? versions[0])] : null
                  const p = pcts[i]
                  return (
                    <tr key={r.id} className={cn(r.absent && 'text-muted-foreground')}>
                      <td className="sticky left-0 z-[1] bg-card px-2 py-1">
                        <div className="flex items-center gap-1.5">
                          {r.source.startsWith('correction') && <span title={`Correction assistée${r.job ? ` : ${r.job}` : ''}`}><Bot className="h-3.5 w-3.5 shrink-0 text-primary" /></span>}
                          <Input value={r.name} onChange={(e) => edit(i, { name: e.target.value })} className="h-8 w-48" aria-label="Nom de l'étudiant" placeholder="Nom" />
                        </div>
                      </td>
                      <td className="px-1 py-1">
                        <Input value={r.da ?? ''} onChange={(e) => edit(i, { da: e.target.value })} className="h-8 w-24 tabular-nums" inputMode="numeric" aria-label={`No de DA ${r.name}`} />
                      </td>
                      <td className="px-1 py-1">
                        <Input value={r.group} onChange={(e) => edit(i, { group: e.target.value })} className="h-8 w-16" list="rs-groups" aria-label="Groupe" />
                      </td>
                      <td className="px-1 py-1">
                        <Input value={r.teacher} onChange={(e) => edit(i, { teacher: e.target.value })} className="h-8 w-36" list="rs-teachers" aria-label="Professeur"
                          placeholder={groups.find((g) => g.code === r.group)?.teacher || (rs.professors.length === 1 ? rs.professors[0] : '')} />
                      </td>
                      {rs.kind === 'exam' && versions.length > 1 && (
                        <td className="px-1 py-1">
                          <Select value={r.version ? String(r.version) : ''} onChange={(v) => edit(i, { version: Number(v) })} className="h-8 w-16" aria-label="Version"
                            options={versions.map((v) => ({ value: v, label: v }))} placeholder="?" />
                        </td>
                      )}
                      <td className="px-2 py-1 text-center"><input type="checkbox" checked={r.absent} onChange={(e) => edit(i, { absent: e.target.checked })} aria-label="Absent" className="h-4 w-4 accent-[var(--primary)]" /></td>
                      {rs.columns.map((c) => {
                        const off = (here && !here.has(c.key)) || r.absent || 'total' in r.scores
                        return (
                          <td key={c.key} className="px-0.5 py-1">
                            <Input disabled={!!off} value={off ? '' : r.scores[c.key] !== undefined ? String(r.scores[c.key]).replace('.', ',') : ''}
                              onChange={(e) => setScore(i, c.key, e.target.value)} inputMode="decimal" aria-label={`${c.short} ${r.name}`}
                              className={cn('h-8 w-14 px-1.5 text-center tabular-nums', r.scores[c.key] !== undefined && r.scores[c.key] > c.points && 'border-danger text-danger')} />
                          </td>
                        )
                      })}
                      <td className="px-3 py-1 text-right tabular-nums">
                        {graded[i] === null ? <span className="text-muted-foreground">—</span> : <>
                          <span className="font-medium">{fr(graded[i], 2)}</span><span className="text-muted-foreground">/{fr(maxOf(r.version), 2)}</span>
                          <div className={cn('text-xs', p !== null && p < 60 ? 'text-danger' : 'text-muted-foreground')}>{pct(p)}</div>
                        </>}
                      </td>
                      <td className="px-2 py-1">
                        <button onClick={() => { setRows(rows.filter((_, j) => j !== i)); setDirty(true) }} aria-label={`Retirer ${r.name}`}
                          className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-danger cursor-pointer"><Trash2 className="h-4 w-4" /></button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <datalist id="rs-groups">{groupCodes.map((g) => <option key={g} value={g} />)}</datalist>
            <datalist id="rs-teachers">{teacherOptions.map((t) => <option key={t} value={t} />)}</datalist>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-3 sm:px-5">
            <Button size="sm" variant="ghost" onClick={() => { setRows([...rows, newRow()]); setDirty(true) }}><Plus className="h-4 w-4" />Ajouter un étudiant</Button>
            <Button size="sm" variant="ghost" className="text-danger" onClick={remove}><Trash2 className="h-4 w-4" />Supprimer cette évaluation</Button>
          </div>
        </Card>
        {rs.audience && <PublishCard rs={rs} dirty={dirty} onDone={apply} />}
        {rs.kind === 'exam' && <KeyCard rs={rs} versions={versions} />}
      </div>
      <PasteDialog open={paste} onOpenChange={setPaste} rs={rs} onDone={apply} />
      <OmnivoxDialog open={omnivoxOpen} onOpenChange={setOmnivoxOpen} rs={rs} />
      <TeamDialog open={teamOpen} onOpenChange={setTeamOpen} groups={groups} teachers={teacherOptions}
        onChange={(g) => { setGroups(g); setDirty(true) }} />
    </div>
  )
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <Card className="px-4 py-3">
      <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{value}</div>
    </Card>
  )
}

function KeyCard({ rs, versions }: { rs: ResultSet; versions: string[] }) {
  const [v, setV] = useState(versions[0] ?? '1')
  const qs = rs.versions?.[v] ?? []
  return (
    <Card>
      <CardHeader title="Structure de l'examen" description="Les colonnes Q1a, Q1b… et leurs points, selon la version."
        action={versions.length > 1 ? <Segmented value={v} onChange={setV} options={versions.map((x) => ({ value: x, label: `Version ${x}` }))} /> : undefined} />
      <CardBody className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-2 xl:grid-cols-3">
        {qs.map((q) => (
          <div key={q.number} className="min-w-0">
            <div className="truncate"><span className="font-medium">Q{q.number}</span> · {q.title}</div>
            <div className="text-xs text-muted-foreground">{q.parts.map((p) => `${p.key ? `${p.key}) ` : ''}${fr(p.points, 2)} pt`).join(' · ')}{q.topic ? ` · ${q.topic}` : ''}</div>
          </div>
        ))}
      </CardBody>
    </Card>
  )
}

/** What the students with an account see of this evaluation: nothing until the teacher turns it on. */
function PublishCard({ rs, dirty, onDone }: { rs: ResultSet; dirty: boolean; onDone: (r: ResultSet) => void }) {
  const [busy, setBusy] = useState(false)
  const a = rs.audience!
  const set = async (published: boolean, copies: boolean) => {
    setBusy(true)
    try {
      onDone(await results.publish(rs.id, published, copies))
      toast.success(!published ? 'Notes cachées aux étudiants' : rs.published ? 'Publication mise à jour' : 'Notes publiées')
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const fromCorrection = rs.students.some((s) => s.source.startsWith('correction'))
  return (
    <Card>
      <CardHeader title="Publication aux étudiants" description="Chaque étudiant accepté dans ce cours voit seulement sa propre note, jamais celles des autres ni la moyenne."
        action={<Badge tone={rs.published ? 'success' : 'default'}>{rs.published ? 'Publié' : 'Caché'}</Badge>} />
      <CardBody className="space-y-4">
        <label className="flex items-start gap-3">
          <Switch className="mt-0.5" checked={rs.published} onChange={(v) => { if (!busy && !dirty) set(v, rs.published ? rs.published_copies : true) }} aria-label="Publier les notes" />
          <span><span className="block text-sm font-medium">Publier les notes</span><span className="block text-xs text-muted-foreground">{dirty ? 'Enregistrez d’abord les notes modifiées.' : 'Le total et les points par question ou par critère. Vos changements suivants se voient aussitôt.'}</span></span>
        </label>
        {rs.published && fromCorrection && (
          <label className="flex items-start gap-3">
            <Switch className="mt-0.5" checked={rs.published_copies} onChange={(v) => { if (!busy && !dirty) set(true, v) }} aria-label="Publier les copies corrigées" />
            <span><span className="block text-sm font-medium">Avec la copie corrigée</span><span className="block text-xs text-muted-foreground">Le PDF de la Correction assistée, avec vos traits et vos commentaires (audio compris), pour les copies confirmées.</span></span>
          </label>
        )}
        <div className="text-sm text-muted-foreground">
          {!a.accepted ? <>Aucun étudiant accepté dans ce cours pour cette session. <Link to="/etudiants" className="font-medium text-primary hover:underline">Voir les demandes</Link></>
            : <>Notes reliées à un compte étudiant : {a.linked} sur {a.accepted} accepté{a.accepted > 1 ? 's' : ''} dans ce cours.</>}
          {!!a.unlinked.length && <p className="mt-1 text-warning">Sans note reliée : {a.unlinked.join(', ')}. Inscrivez leur numéro d’admission dans la colonne « No de DA ».</p>}
        </div>
      </CardBody>
    </Card>
  )
}

function PasteDialog({ open, onOpenChange, rs, onDone }: { open: boolean; onOpenChange: (v: boolean) => void; rs: ResultSet; onDone: (r: ResultSet) => void }) {
  const [text, setText] = useState('')
  const [replace, setReplace] = useState(false)
  const [busy, setBusy] = useState(false)
  const head = ['Étudiant', 'No de DA', 'Groupe', ...(rs.kind === 'exam' ? ['Version'] : []), ...rs.columns.slice(0, 4).map((c) => c.short), rs.columns.length > 4 ? '…' : ''].filter(Boolean).join('  ')
  const go = async () => {
    setBusy(true)
    try {
      const r = await results.importText(rs.id, text, replace)
      onDone(r)
      toast.success(`${r.imported} étudiant${r.imported > 1 ? 's' : ''} importé${r.imported > 1 ? 's' : ''}`,
        { description: r.ignored_columns.length ? `Colonnes ignorées : ${r.ignored_columns.join(', ')}` : undefined })
      setText('')
      onOpenChange(false)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const onFile = async (f: File | undefined) => { if (f) setText(await f.text()) }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Coller depuis Excel" className="max-w-2xl"
      description={<>Copiez le tableau avec sa ligne d'en-tête. Colonnes reconnues : <span className="font-mono text-xs">{head}</span>, Professeur, Absent, ou une seule colonne Total.</>}>
      <div className="space-y-4">
        <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={10} className="font-mono text-xs" placeholder={head.replace(/ {2}/g, '\t')} aria-label="Tableau des notes" />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-primary hover:underline">
            <ClipboardList className="h-4 w-4" />Ou choisir un fichier CSV
            <input type="file" accept=".csv,.txt,.tsv" className="sr-only" onChange={(e) => onFile(e.target.files?.[0])} />
          </label>
          <label className="flex items-center gap-2 text-sm"><Switch checked={replace} onChange={setReplace} aria-label="Remplacer" />Remplacer les notes tapées</label>
        </div>
        <p className="text-xs text-muted-foreground">Un étudiant déjà présent (même nom) est mis à jour. Les copies de la Correction assistée sont toujours gardées.</p>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)}>Annuler</Button>
          <Button onClick={go} disabled={busy || !text.trim()}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardPaste className="h-4 w-4" />}Importer</Button>
        </div>
      </div>
    </Dialog>
  )
}

const SCALES: { value: OmnivoxOptions['scale']; label: string }[] = [
  { value: 'pct', label: 'En pourcentage (sur 100)' },
  { value: 'points', label: "En points (sur le total de l'examen)" },
  { value: 'sur20', label: 'Sur 20' },
  { value: 'sur10', label: 'Sur 10' },
]
const OMNIVOX_KEY = 'examgen.omnivox'

function OmnivoxDialog({ open, onOpenChange, rs }: { open: boolean; onOpenChange: (v: boolean) => void; rs: ResultSet }) {
  const [o, setO] = useState<OmnivoxOptions>(() => {
    const d: OmnivoxOptions = { scale: 'pct', group: '', decimals: 1, absent: '' }
    try { return { ...d, ...JSON.parse(localStorage.getItem(OMNIVOX_KEY) || '{}'), group: '' } } catch { return d }
  })
  const [prev, setPrev] = useState<OmnivoxPreview | null>(null)
  useEffect(() => {
    if (!open) return
    try { localStorage.setItem(OMNIVOX_KEY, JSON.stringify({ ...o, group: '' })) } catch { /* private mode */ }
    omnivoxPreview(rs.id, o).then(setPrev).catch((e) => toast.error(e.message))
  }, [open, rs.id, o])
  const set = (p: Partial<OmnivoxOptions>) => setO((x) => ({ ...x, ...p }))
  const max = prev?.rows.find((r) => r.max)?.max
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Exporter pour Omnivox" className="max-w-2xl"
      description="Un fichier CSV (No de DA, Nom, Prénom, Groupe, Note) à importer dans l'évaluation correspondante de Léa. Léa relie chaque note à l'étudiant par son numéro de DA.">
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Note exportée" hint={o.scale === 'points' && max ? <>Dans Léa, l'évaluation doit être notée sur <b>{fr(max, 2)}</b>.</> : o.scale === 'pct' ? "Dans Léa, l'évaluation est notée sur 100." : undefined}>
            <Select value={o.scale} onChange={(v) => set({ scale: v as OmnivoxOptions['scale'] })} options={SCALES} aria-label="Note exportée" />
          </Field>
          <Field label="Groupe" hint="Léa a une liste par groupe : un fichier par groupe est plus simple à importer.">
            <Select value={o.group || ALL} onChange={(v) => set({ group: v === ALL ? '' : v })} aria-label="Groupe"
              options={[{ value: ALL, label: 'Tous les groupes' }, ...(prev?.groups ?? []).map((g) => ({ value: g, label: `Groupe ${g}` }))]} />
          </Field>
          <Field label="Décimales">
            <Segmented value={String(o.decimals)} onChange={(v) => set({ decimals: Number(v) })} options={['0', '1', '2'].map((v) => ({ value: v, label: v }))} />
          </Field>
          <Field label="Étudiant absent" hint="Laissé vide, la note reste à saisir dans Léa.">
            <Segmented value={o.absent ? 'ABS' : ''} onChange={(v) => set({ absent: v })} options={[{ value: '', label: 'Case vide' }, { value: 'ABS', label: '« ABS »' }]} />
          </Field>
        </div>
        {!!prev?.missing_da.length && (
          <p className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
            {prev.missing_da.length} étudiant{prev.missing_da.length > 1 ? 's n’ont' : ' n’a'} pas de numéro de DA : {prev.missing_da.slice(0, 6).join(', ')}{prev.missing_da.length > 6 ? '…' : ''}.
            Ajoutez-le dans la colonne « No de DA » (ou collez-le depuis la liste de classe d'Omnivox), sinon Léa ne pourra pas relier la note.
          </p>
        )}
        {prev && (
          <div className="max-h-64 overflow-auto rounded-lg border">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-muted text-xs text-muted-foreground"><tr>
                <th className="px-3 py-1.5 text-left font-medium">No de DA</th><th className="px-3 py-1.5 text-left font-medium">Nom</th>
                <th className="px-3 py-1.5 text-left font-medium">Prénom</th><th className="px-3 py-1.5 text-left font-medium">Gr.</th>
                <th className="px-3 py-1.5 text-right font-medium">Note</th>
              </tr></thead>
              <tbody className="divide-y">
                {prev.rows.map((r, i) => (
                  <tr key={i}>
                    <td className={cn('px-3 py-1 tabular-nums', !r.da && 'text-danger')}>{r.da || 'manquant'}</td>
                    <td className="px-3 py-1">{r.last}</td><td className="px-3 py-1">{r.first}</td><td className="px-3 py-1">{r.group}</td>
                    <td className="px-3 py-1 text-right tabular-nums">{r.note || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)}>Fermer</Button>
          <a href={omnivoxCsvUrl(rs.id, o)}><Button disabled={!prev?.rows.length}><Download className="h-4 w-4" />Télécharger le CSV</Button></a>
        </div>
      </div>
    </Dialog>
  )
}

function TeamDialog({ open, onOpenChange, groups, teachers, onChange }: {
  open: boolean; onOpenChange: (v: boolean) => void; groups: { code: string; teacher: string }[]; teachers: string[]; onChange: (g: { code: string; teacher: string }[]) => void
}) {
  const set = (i: number, p: Partial<{ code: string; teacher: string }>) => onChange(groups.map((g, j) => (j === i ? { ...g, ...p } : g)))
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Groupes et professeurs"
      description="Qui enseigne à chaque groupe : un étudiant sans professeur prend celui de son groupe. Repris des échéanciers quand il y en a.">
      <div className="space-y-2">
        {groups.map((g, i) => (
          <div key={i} className="flex items-center gap-2">
            <Input value={g.code} onChange={(e) => set(i, { code: e.target.value })} className="w-20" placeholder="Gr." aria-label="Groupe" />
            {teachers.length ? (
              <Select value={g.teacher || ALL} onChange={(v) => set(i, { teacher: v === ALL ? '' : v })} className="flex-1" aria-label="Professeur"
                options={[{ value: ALL, label: 'Non précisé' }, ...teachers.map((t) => ({ value: t, label: t }))]} />
            ) : <Input value={g.teacher} onChange={(e) => set(i, { teacher: e.target.value })} placeholder="Professeur" aria-label="Professeur" />}
            <button onClick={() => onChange(groups.filter((_, j) => j !== i))} aria-label="Retirer le groupe" className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-danger cursor-pointer"><Trash2 className="h-4 w-4" /></button>
          </div>
        ))}
        <Button size="sm" variant="ghost" onClick={() => onChange([...groups, { code: '', teacher: '' }])}><Plus className="h-4 w-4" />Ajouter un groupe</Button>
        <div className="flex justify-end pt-2"><Button onClick={() => onOpenChange(false)}>OK</Button></div>
      </div>
    </Dialog>
  )
}
