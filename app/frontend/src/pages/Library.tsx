import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { AlertTriangle, CheckSquare, Clock, CopyPlus, Eye, FileUp, Loader2, Plus, Search, Share2, Tags, Trash2, UserRound, X } from 'lucide-react'
import { StatusBadge, TopicStatusDialog, statusSuffix } from '@/components/TopicStatus'
import { TrashDialog } from '@/components/HistoryDialog'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { useConfirm } from '@/components/ui/confirm'
import { Badge, Card, Difficulty } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Dialog } from '@/components/ui/dialog'
import { Select } from '@/components/ui/select'
import { Segmented } from '@/components/ui/switch'
import { api, shareApi, type Course, type QuestionSummary, type BankInfo, type BankOrigin } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { ShareDialog } from '@/components/ShareDialog'
import { PdfView } from '@/components/PdfView'
import { cn } from '@/lib/utils'
import { pickCourse, useRememberCourse, useStoredState } from '@/lib/nav'

const MODE_LABEL: Record<string, string> = { auto: 'Auto', manual: 'LaTeX', answers_only: 'Réponses', none: 'Aucune' }

export default function Library() {
  const nav = useNavigate()
  const [courses, setCourses] = useState<Course[]>([])
  const [course, setCourse] = useState<string>('')
  useRememberCourse(course)
  const [topic, setTopic] = useStoredState<string>('library:topic', '')
  const [type, setType] = useStoredState<'all' | 'developpement' | 'conceptuel'>('library:type', 'all')
  const [search, setSearch] = useStoredState('library:search', '')
  const [review, setReview] = useState(false)
  const [sort, setSort] = useStoredState<'topic' | 'unused' | 'difficulty'>('library:sort', 'topic')
  const [subtopic, setSubtopic] = useStoredState('library:subtopic', '')
  const [items, setItems] = useState<QuestionSummary[] | null>(null)
  const [previewing, setPreviewing] = useState<string | null>(null)
  const [pdf, setPdf] = useState<{ url: string; title: string } | null>(null)
  const { state: auth } = useAuth()
  const [bank, setBank] = useStoredState<'all' | BankOrigin>('library:bank', 'all')
  const [teacher, setTeacher] = useState('')
  const [bankInfo, setBankInfo] = useState<BankInfo | null>(null)
  const scope = bank === 'colleagues' ? 'shared' : 'mine' 
  const [sharing, setSharing] = useState<{ target: string; title: string } | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [trashOpen, setTrashOpen] = useState(false)
  const [statusOpen, setStatusOpen] = useState(false)
  const [selecting, setSelecting] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [deleting, setDeleting] = useState(false)
  const [confirmDialog, ask] = useConfirm()

  const [params] = useSearchParams()
  useEffect(() => { api.courses().then(async (cs) => {
    setCourses(cs)
    const c = await pickCourse(cs, params.get('course'))
    // the theme kept from last time belongs to another course: show all of this one
    if (!cs.find((x) => x.code === c)?.topics.some((t) => t.name === topic)) { setTopic(''); setSubtopic('') }
    setCourse(c)
  }) }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!course) return
    setItems(null)
    const t = setTimeout(() => api.questions({ course, topic: topic || undefined, subtopic: (topic && subtopic) || undefined, type: type === 'all' ? undefined : type, q: search || undefined, scope, origin: bank === 'all' ? undefined : bank, teacher: teacher ? Number(teacher) : undefined })
      .then((r) => setItems(r.items)).catch((e) => toast.error(e.message)), 150)
    return () => clearTimeout(t)
  }, [course, topic, subtopic, type, search, bank, teacher, reloadKey])
  useEffect(() => { setSelected(new Set()) }, [course, topic, subtopic, type, search, bank, teacher])
  useEffect(() => { if (bank === 'colleagues') setSelecting(false) }, [bank])
  useEffect(() => { if (course) api.sources(course).then(setBankInfo).catch(() => setBankInfo(null)) }, [course, reloadKey])
  // a bank kept from last time that is no longer offered (no colleagues on this computer): show them all
  useEffect(() => { if (bankInfo && bank !== 'all' && !bankInfo.sources.some((b) => b.key === bank && b.available)) setBank('all') }, [bankInfo]) // eslint-disable-line react-hooks/exhaustive-deps

  async function copyToMine(q: QuestionSummary) {
    try {
      const r = await shareApi.copy(q.id)
      toast.success('Copiée dans votre banque', { action: { label: 'Modifier', onClick: () => nav(`/question/edit/${r.id}`) } })
    } catch (e) { toast.error((e as Error).message) }
  }

  function toggle(id: string) {
    setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  }

  /** Questions go to the trash (Bibliothèque › Corbeille) with their solution; « Annuler » puts them back. */
  async function remove(qs: QuestionSummary[]) {
    qs = qs.filter((q) => !q.read_only)
    if (!qs.length) return
    const integrated = qs.filter((q) => q.origin === 'integrated').length
    const one = qs.length === 1
    const ok = await ask({
      title: one ? 'Supprimer cette question ?' : `Supprimer ces ${qs.length} questions ?`,
      description: (one ? `« ${qs[0].title} » sera retirée` : `Elles seront retirées`) + ' de votre bibliothèque, avec leur solution, et placées dans la corbeille'
        + ' (Bibliothèque › Corbeille), d\'où vous pouvez les remettre. Les examens déjà produits ne changent pas.'
        + (integrated ? ` ${one ? 'Cette question vient' : `${integrated} d'entre elles viennent`} de la banque intégrée : seule votre copie est retirée, l'application ne la remettra pas d'elle-même.` : ''),
      confirmLabel: one ? 'Supprimer' : `Supprimer ${qs.length} questions`,
    })
    if (!ok) return
    setDeleting(true)
    try {
      const r = await api.deleteQuestions(qs.map((q) => q.id))
      const gone = new Set(r.deleted.map((d) => d.id))
      setItems((xs) => xs?.filter((q) => !gone.has(q.id)) ?? xs)
      setSelected((s) => new Set([...s].filter((id) => !gone.has(id))))
      api.sources(course).then(setBankInfo).catch(() => { /* counts refresh later */ })
      api.courses().then(setCourses).catch(() => { /* keep the list */ })
      if (r.errors.length) toast.error(`${r.errors.length} question${r.errors.length > 1 ? 's' : ''} non supprimée${r.errors.length > 1 ? 's' : ''} : ${r.errors.map((e) => e.error).join(' · ')}`)
      if (r.deleted.length) {
        if (!r.errors.length) setSelecting(false)
        toast.success(r.deleted.length === 1 ? 'Question placée dans la corbeille' : `${r.deleted.length} questions placées dans la corbeille`, {
          duration: 10000,
          action: { label: 'Annuler', onClick: () => void undo(r.deleted) },
        })
      }
    } catch (e) { toast.error((e as Error).message) } finally { setDeleting(false) }
  }

  async function undo(deleted: { id: string; version: string }[]) {
    const failed: string[] = []
    for (const d of deleted) {
      try { await api.restoreQuestion(d.id, d.version, true) } catch (e) { failed.push((e as Error).message) }
    }
    setReloadKey((k) => k + 1)
    api.courses().then(setCourses).catch(() => { /* keep the list */ })
    if (failed.length) toast.error(`Remise impossible : ${failed.join(' · ')}`)
    else toast.success(deleted.length === 1 ? 'Question remise dans la banque' : `${deleted.length} questions remises dans la banque`)
  }

  const courseObj = courses.find((c) => c.code === course)
  const shown = useMemo(() => {
    let xs = items ?? []
    if (review) xs = xs.filter((q) => q.needs_review)
    if (sort === 'unused') xs = [...xs].sort((a, b) => (a.last_used || '').localeCompare(b.last_used || ''))
    if (sort === 'difficulty') xs = [...xs].sort((a, b) => a.difficulty - b.difficulty)
    return xs
  }, [items, review, sort])

  const grouped = useMemo(() => {
    const m = new Map<string, QuestionSummary[]>()
    // by topic, then by subtopic inside it (« Optique géométrique › Miroirs courbes »)
    for (const q of shown) { const k = sort === 'topic' ? `${q.topic}/${q.subtopic ?? ''}` : ''; m.set(k, [...(m.get(k) ?? []), q]) }
    return [...m.entries()]
  }, [shown, sort])

  async function preview(q: QuestionSummary) {
    setPreviewing(q.id)
    try {
      const full = await api.question(q.id)
      const r = await api.testQuestion({ course: full.course, topic: full.topic, name: full.name, meta: full.meta, body: full.body, solution_tex: full.solution_tex, draws: 1 })
      if (r.pdf) setPdf({ url: `/api/previews/${r.pdf}.pdf`, title: q.title })
      else toast.error(r.problems.join(' · '))
    } catch (e) { toast.error((e as Error).message) } finally { setPreviewing(null) }
  }

  const label = (t: string) => courseObj?.topics.find((x) => x.name === t)?.label ?? t.replace(/_/g, ' ')
  const subtopics = courseObj?.topics.find((x) => x.name === topic)?.subtopics ?? []
  const reviewCount = (items ?? []).filter((q) => q.needs_review).length
  const deletable = shown.filter((q) => !q.read_only)
  const allSelected = deletable.length > 0 && deletable.every((q) => selected.has(q.id))
  const chosen = deletable.filter((q) => selected.has(q.id))

  return (
    <div>
      <PageHeader title="Bibliothèque" subtitle={items ? `${shown.length} question${shown.length > 1 ? 's' : ''}` : 'Chargement…'}
        actions={<>
          {auth.sharing && <Button variant="outline" onClick={() => setSharing({ target: '*', title: '' })}><Share2 className="h-4 w-4" />Partager ma banque</Button>}
          {scope === 'mine' && courseObj && <Button variant="outline" onClick={() => setStatusOpen(true)} title="Devis ministériel : sujets obligatoires (DM), au choix (C) ou non enseignés (NE)"><Tags className="h-4 w-4" />DM / C / NE</Button>}
          {bank !== 'colleagues' && <Button variant={selecting ? 'default' : 'outline'} onClick={() => { setSelecting(!selecting); setSelected(new Set()) }} title="Cocher des questions pour les supprimer d'un coup">
            {selecting ? <X className="h-4 w-4" /> : <CheckSquare className="h-4 w-4" />}{selecting ? 'Terminer' : 'Sélectionner'}</Button>}
          <Button variant="ghost" onClick={() => setTrashOpen(true)} title="Questions supprimées, à remettre dans la banque"><Trash2 className="h-4 w-4" />Corbeille</Button>
          <Button variant="outline" onClick={() => nav('/importer')} title="Importer des questions de vos documents (aussi dans Créer du matériel)"><FileUp className="h-4 w-4" />Importer</Button>
          <Button onClick={() => nav('/question/new')}><Plus className="h-4 w-4" />Nouvelle question</Button>
        </>} />
      <div className="space-y-6 p-4 sm:p-6 lg:p-8">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <Segmented aria-label="Banque" value={bank} onChange={(v) => { setBank(v); setTeacher('') }} options={[
              { value: 'all', label: 'Toutes' },
              ...(bankInfo?.sources ?? []).filter((b) => b.available).map((b) => ({ value: b.key, label: <span className="flex items-center gap-1.5">{b.key === 'colleagues' && <UserRound className="h-3.5 w-3.5" />}{b.label} <span className="text-xs text-muted-foreground">{b.count}</span></span> })),
            ]} />
            {bank === 'colleagues' && (bankInfo?.teachers.length ?? 0) > 0 && (
              <Select className="h-9 w-56" aria-label="Collègue" value={teacher} onChange={setTeacher}
                options={[{ value: '', label: 'Tous les collègues' }, ...bankInfo!.teachers.map((t) => ({ value: String(t.id), label: `${t.name} (${t.count})` }))]} />
            )}
          </div>
          {bank !== 'all' && <p className="text-xs text-muted-foreground">{bankInfo?.sources.find((b) => b.key === bank)?.description}</p>}
        </div>        <Card className="flex flex-wrap items-center gap-3 p-3">
          <div className="relative w-full min-w-0 flex-1 sm:min-w-[240px]">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
            <Input className="pl-9" aria-label="Rechercher une question" type="search" placeholder="Rechercher dans le titre ou le texte…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <Select className="w-full sm:w-44" aria-label="Cours" value={course} onChange={(v) => { setCourse(v); setTopic(''); setSubtopic('') }} options={courses.map((c) => ({ value: c.code, label: c.code }))} />
          <Select className="w-full sm:w-56" aria-label="Thème" value={topic || '__all'} onChange={(v) => { setTopic(v === '__all' ? '' : v); setSubtopic('') }}
            options={[{ value: '__all', label: 'Tous les thèmes' }, ...(courseObj?.topics ?? []).map((t) => ({ value: t.name, label: `${t.label}${statusSuffix(t.status)} (${t.n_dev + t.n_concept})` }))]} />
          {subtopics.length > 0 && (
            <Select className="w-full sm:w-56" aria-label="Sous-thème" value={subtopic || '__all'} onChange={(v) => setSubtopic(v === '__all' ? '' : v)}
              options={[{ value: '__all', label: 'Tous les sous-thèmes' }, ...subtopics.map((s) => ({ value: s.name, label: `${s.name} (${s.n_dev + s.n_concept})` }))]} />
          )}
          <Segmented value={type} onChange={setType} options={[{ value: 'all', label: 'Toutes' }, { value: 'developpement', label: 'Développement' }, { value: 'conceptuel', label: 'Conceptuelles' }]} />
          <Select className="w-full sm:w-48" aria-label="Ordre" value={sort} onChange={(v) => setSort(v as typeof sort)} options={[{ value: 'topic', label: 'Par thème' }, { value: 'unused', label: 'Moins utilisées d\'abord' }, { value: 'difficulty', label: 'Par difficulté' }]} />
          {reviewCount > 0 && (
            <button onClick={() => setReview(!review)} className={cn('flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm cursor-pointer', review ? 'bg-warning/15 text-warning' : 'text-muted-foreground hover:bg-muted')}>
              <AlertTriangle className="h-4 w-4" />À réviser ({reviewCount})
            </button>
          )}
        </Card>

        {!items && <div className="py-20 text-center"><Loader2 className="mx-auto h-6 w-6 animate-spin text-muted-foreground" /></div>}
        {grouped.map(([key, qs]) => {
          const [t, sub] = [key.split('/')[0], key.split('/').slice(1).join('/')]
          return (
          <section key={key}>
            {t && <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold">{label(t)}{sub && <span className="font-normal text-muted-foreground">› {sub}</span>} <StatusBadge status={courseObj?.topics.find((x) => x.name === t)?.status} /><Badge>{qs.length}</Badge></h2>}
            <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
              {qs.map((q) => (
                <Card key={q.id} className={cn('group flex flex-col p-4 transition-shadow hover:shadow-md', selecting && selected.has(q.id) && 'ring-2 ring-primary')}>
                  <div className="mb-2 flex items-start justify-between gap-2">
                    {selecting && !q.read_only && (
                      <input type="checkbox" className="mt-1 h-4 w-4 shrink-0 cursor-pointer accent-[var(--color-primary)]" aria-label={`Sélectionner « ${q.title} »`}
                        checked={selected.has(q.id)} onChange={() => toggle(q.id)} />
                    )}
                    {selecting && !q.read_only
                      ? <button type="button" onClick={() => toggle(q.id)} className="mr-auto cursor-pointer text-left font-medium leading-snug hover:text-primary">{q.title}</button>
                      : q.read_only
                      ? <span className="font-medium leading-snug">{q.title}</span>
                      : <Link to={`/question/edit/${q.id}`} className="font-medium leading-snug hover:text-primary">{q.title}</Link>}
                    <Badge tone={q.type === 'conceptuel' ? 'primary' : 'default'}>{q.type === 'conceptuel' ? 'Conceptuelle' : 'Développement'}</Badge>
                  </div>
                  <p className="line-clamp-2 flex-1 text-sm text-muted-foreground">{q.excerpt}</p>
                  <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                    <span className="flex items-center gap-1"><Clock className="h-3.5 w-3.5" />{q.time_min} min</span>
                    <Difficulty value={q.difficulty} />
                    <span>{q.n_variables} var.</span>
                    {q.type === 'conceptuel'
                      ? <Badge tone={q.answer ? 'success' : 'warning'}>{q.answer ? `Réponse : ${q.answer}` : 'Réponse manquante'}</Badge>
                      : <Badge tone={q.solution_mode === 'none' ? 'warning' : 'success'}>Solution : {MODE_LABEL[q.solution_mode]}</Badge>}
                    {q.needs_review && <Badge tone="warning">À réviser</Badge>}
                    {q.shared_by && <Badge tone="primary"><UserRound className="h-3 w-3" />{q.shared_by}</Badge>}
                    {q.my_share && <Badge tone="primary"><Share2 className="h-3 w-3" />Partagée</Badge>}
                    <span className="ml-auto">{q.times_used ? `utilisée ${q.times_used}× · ${q.last_used}` : 'jamais utilisée'}</span>
                  </div>
                  <div className="mt-3 flex gap-2 border-t pt-3 opacity-70 transition-opacity group-hover:opacity-100">
                    <Button size="sm" variant="outline" onClick={() => preview(q)} disabled={previewing === q.id}>
                      {previewing === q.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Eye className="h-3.5 w-3.5" />}Aperçu PDF
                    </Button>
                    {q.read_only
                      ? <Button size="sm" variant="ghost" onClick={() => copyToMine(q)}><CopyPlus className="h-3.5 w-3.5" />Copier dans ma banque</Button>
                      : <Button size="sm" variant="ghost" onClick={() => nav(`/question/edit/${q.id}`)}>Modifier</Button>}
                    {auth.sharing && !q.read_only && (
                      <Button size="sm" variant="ghost" className="ml-auto" onClick={() => setSharing({ target: q.id, title: q.title })}><Share2 className="h-3.5 w-3.5" />Partager</Button>
                    )}
                    {!q.read_only && (
                      <Button size="sm" variant="ghost" className={cn('text-muted-foreground hover:text-danger', !auth.sharing && 'ml-auto')} disabled={deleting}
                        onClick={() => remove([q])} title="Supprimer (va dans la corbeille)" aria-label={`Supprimer « ${q.title} »`}><Trash2 className="h-3.5 w-3.5" /></Button>
                    )}
                  </div>
                </Card>
              ))}
            </div>
          </section>
          )
        })}
        {items && !shown.length && <p className="py-16 text-center text-muted-foreground">
          {scope === 'shared' ? 'Aucun collègue ne vous a encore partagé de questions pour ce cours.' : 'Aucune question ne correspond.'}</p>}
        <Dialog open={!!pdf} onOpenChange={(v) => !v && setPdf(null)} title={pdf?.title ?? ''} className="max-w-4xl"
          description={<>Aperçu avec un jeu de valeurs tiré au hasard. <a href={pdf?.url} target="_blank" rel="noreferrer" className="text-primary hover:underline">Ouvrir dans un onglet</a></>}>
          {pdf && <PdfView title={`Aperçu PDF : ${pdf.title}`} url={pdf.url} />}
        </Dialog>
        <ShareDialog open={!!sharing} onOpenChange={(v) => !v && setSharing(null)} target={sharing?.target ?? '*'} title={sharing?.title ?? ''}
          onChanged={() => setReloadKey((k) => k + 1)} />
        {courseObj && <TopicStatusDialog open={statusOpen} onClose={() => setStatusOpen(false)} course={course} topics={courseObj.topics}
          onSaved={() => api.courses().then(setCourses).catch(() => { /* keep the list */ })} />}
        {selecting && (
          <div className="sticky bottom-4 z-20 mx-auto flex w-fit max-w-full flex-wrap items-center gap-3 rounded-xl border bg-card px-4 py-2.5 shadow-lg">
            <span className="text-sm font-medium">{chosen.length} sélectionnée{chosen.length > 1 ? 's' : ''}</span>
            <Button size="sm" variant="ghost" disabled={!deletable.length}
              onClick={() => setSelected(allSelected ? new Set() : new Set(deletable.map((q) => q.id)))}>
              {allSelected ? 'Tout désélectionner' : `Tout sélectionner (${deletable.length})`}
            </Button>
            <Button size="sm" variant="danger" disabled={!chosen.length || deleting} onClick={() => remove(chosen)}>
              {deleting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}Supprimer
            </Button>
            <Button size="sm" variant="outline" onClick={() => { setSelecting(false); setSelected(new Set()) }}>Annuler</Button>
          </div>
        )}
        {confirmDialog}
        <TrashDialog open={trashOpen} onClose={() => setTrashOpen(false)} onRestored={() => setReloadKey((k) => k + 1)} />
      </div>
    </div>
  )
}
