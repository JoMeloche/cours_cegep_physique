import { useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { AlertTriangle, Ban, CalendarRange, Loader2, Tags, Wand2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { api, type ExamDef, type ExamId, type Topic, type TopicCheck, type TopicStatus } from '@/lib/api'
import { cn, examLabel } from '@/lib/utils'

export const STATUS_INFO: Record<Exclude<TopicStatus, ''>, { short: string; label: string; hint: string; cls: string }> = {
  dm: { short: 'DM', label: 'Devis ministériel', hint: 'Obligatoire : à évaluer pendant la session', cls: 'bg-primary/15 text-primary ring-primary/30' },
  c: { short: 'C', label: 'Au choix', hint: "Enseigné au choix de l'enseignant", cls: 'bg-muted text-foreground ring-border' },
  ne: { short: 'NE', label: 'Non enseigné', hint: 'Pas enseigné : avertit si une question en est tirée', cls: 'bg-danger/10 text-danger ring-danger/30' },
}

/** DM / C / NE pill; nothing for an untagged topic. */
export function StatusBadge({ status, className }: { status?: TopicStatus; className?: string }) {
  if (!status) return null
  const s = STATUS_INFO[status]
  return <span title={`${s.label} · ${s.hint}`} className={cn('inline-flex h-5 items-center rounded px-1.5 text-[10px] font-bold tracking-wide ring-1 ring-inset', s.cls, className)}>{s.short}</span>
}

/** Text after a topic's name in a menu: « Effet Doppler · DM ». */
export function statusSuffix(status?: TopicStatus) {
  return status ? ` · ${STATUS_INFO[status].short}` : ''
}

function StatusPicker({ value, onChange, label, disabled }: { value: TopicStatus; onChange: (v: TopicStatus) => void; label: string; disabled?: boolean }) {
  const opts: TopicStatus[] = ['dm', 'c', 'ne', '']
  return (
    <div role="radiogroup" aria-label={`Statut : ${label}`} className="inline-flex shrink-0 rounded-lg border bg-card p-0.5">
      {opts.map((o) => {
        const on = value === o
        return (
          <button key={o || 'none'} type="button" role="radio" aria-checked={on} disabled={disabled}
            title={o ? `${STATUS_INFO[o].label} · ${STATUS_INFO[o].hint}` : 'Aucun statut'}
            onClick={() => !on && onChange(o)}
            className={cn('h-7 min-w-9 rounded-md px-2 text-xs font-semibold cursor-pointer disabled:cursor-wait',
              on ? (o ? STATUS_INFO[o].cls + ' ring-1 ring-inset' : 'bg-muted text-foreground') : 'text-muted-foreground hover:bg-muted')}>
            {o ? STATUS_INFO[o].short : '—'}
          </button>
        )
      })}
    </div>
  )
}

/** Tag every topic of a course: DM (devis ministériel), C (au choix) or NE (non enseigné). Saved at each click. */
export function TopicStatusDialog({ open, onClose, course, topics, onSaved }: {
  open: boolean; onClose: () => void; course: string; topics: Topic[]; onSaved: () => void
}) {
  const [status, setStatus] = useState<Record<string, TopicStatus>>({})
  const [busy, setBusy] = useState<string | null>(null)
  const [filter, setFilter] = useState('')
  useEffect(() => {
    if (!open || !course) return
    api.topicStatus(course).then((r) => setStatus(r.statuses)).catch((e) => toast.error(e.message))
  }, [open, course])

  async function change(changes: Record<string, TopicStatus>, key: string) {
    setBusy(key)
    try {
      const r = await api.saveTopicStatus(course, changes)
      setStatus(r.statuses); onSaved()
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase()
    return f ? topics.filter((t) => t.label.toLowerCase().includes(f) || t.name.toLowerCase().includes(f)) : topics
  }, [topics, filter])
  const counts = useMemo(() => {
    const c = { dm: 0, c: 0, ne: 0, '': 0 } as Record<TopicStatus, number>
    for (const t of topics) c[status[t.name] ?? '']++
    return c
  }, [topics, status])
  const untagged = topics.filter((t) => !status[t.name])

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()} className="max-w-2xl" title={`Statut des sujets · ${course}`}
      description={<>Selon le devis ministériel : <b>DM</b> obligatoire, <b>C</b> au choix, <b>NE</b> non enseigné. L'écran « Générer un examen » s'en sert pour proposer les sujets et vous avertir.</>}>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span><b className="text-foreground">{counts.dm}</b> DM</span>·<span><b className="text-foreground">{counts.c}</b> C</span>·
        <span><b className="text-foreground">{counts.ne}</b> NE</span>·<span><b className="text-foreground">{counts['']}</b> sans statut</span>
        {untagged.length > 0 && (
          <Button size="sm" variant="ghost" className="ml-auto h-7 text-xs" disabled={!!busy}
            onClick={() => change(Object.fromEntries(untagged.map((t) => [t.name, 'c' as TopicStatus])), '*')}>
            Marquer les {untagged.length} autres « au choix »
          </Button>
        )}
      </div>
      <Input type="search" placeholder="Filtrer les sujets…" aria-label="Filtrer les sujets" value={filter} onChange={(e) => setFilter(e.target.value)} className="mb-3" />
      <ul className="max-h-[55vh] divide-y overflow-auto rounded-xl border">
        {shown.map((t) => (
          <li key={t.name} className="flex items-center gap-3 px-3 py-2">
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium">{t.label}</div>
              <div className="text-xs text-muted-foreground">{t.n_dev} dév. · {t.n_concept} concept.</div>
            </div>
            {busy === t.name && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
            <StatusPicker label={t.label} value={status[t.name] ?? ''} disabled={!!busy} onChange={(v) => change({ [t.name]: v }, t.name)} />
          </li>
        ))}
        {!shown.length && <li className="px-3 py-6 text-center text-sm text-muted-foreground">Aucun sujet.</li>}
      </ul>
    </Dialog>
  )
}

/** On the exam screen: the topics taught before this exam (from the échéancier), a button that proposes the
 * structure from them, and the warnings: obligatory topics not evaluated yet, topics not taught in the exam. */
export function ExamTopicsCard({ course, exam, date, def, placedTopics, topics, onApply, onStatusChanged }: {
  course: string; exam: ExamId; date: string; def: ExamDef | null; placedTopics: string[]; topics: Topic[]
  onApply: (d: ExamDef) => void; onStatusChanged: () => void
}) {
  const [check, setCheck] = useState<TopicCheck | null>(null)
  const [busy, setBusy] = useState(false)
  const [dialog, setDialog] = useState(false)
  const [reload, setReload] = useState(0)
  const defKey = JSON.stringify(def?.sections ?? null)
  const placedKey = placedTopics.join('|')
  useEffect(() => {
    if (!course || !def) return
    const t = setTimeout(() => {
      api.topicCheck({ course, exam_number: exam, date, exam_def: def, placed_topics: placedTopics })
        .then(setCheck).catch(() => setCheck(null))
    }, 250)
    return () => clearTimeout(t)
  }, [course, exam, date, defKey, placedKey, reload]) // eslint-disable-line react-hooks/exhaustive-deps

  const label = (n: string) => topics.find((t) => t.name === n)?.label ?? n.replace(/_/g, ' ')
  const status = (n: string) => check?.statuses[n] ?? topics.find((t) => t.name === n)?.status ?? ''

  async function propose() {
    if (!def) return
    setBusy(true)
    try {
      const r = await api.suggestExam({ course, exam_number: exam, date })
      onApply({ ...def, sections: r.exam_def.sections })
      toast.success('Structure proposée', { description: r.taught.plan ? `${r.topics.length} sujet${r.topics.length > 1 ? 's' : ''} d'après l'échéancier. Ajustez-la, puis enregistrez.` : 'Aucun échéancier : tous les sujets sauf ceux non enseignés.' })
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }

  const taught = check?.taught
  const list = taught ? (exam === 'final' ? taught.so_far : taught.since_last) : []
  const untagged = check && Object.keys(check.statuses).length === 0
  return (
    <Card>
      <CardHeader title="Sujets de l'examen"
        description={taught?.plan
          ? <span className="flex items-center gap-1.5"><CalendarRange className="h-3.5 w-3.5 shrink-0" />{taught.plan.title || `Échéancier ${taught.plan.name}`}</span>
          : 'Aucun échéancier pour ce cours : la proposition reprend tous les sujets.'}
        action={<Button variant="ghost" size="sm" onClick={() => setDialog(true)} title="Statut des sujets : DM, C ou NE"><Tags className="h-3.5 w-3.5" />DM / C / NE</Button>} />
      <CardBody className="space-y-3">
        {taught?.plan && (
          <div>
            <p className="mb-1.5 text-xs text-muted-foreground">
              {exam === 'final' ? 'Vus pendant la session :' : taught.exam_found ? `Vus depuis l'examen précédent jusqu'à ${examLabel(exam)} :` : "Vus depuis l'examen précédent jusqu'à la date de l'examen :"}
            </p>
            {list.length ? (
              <ul className="flex flex-wrap gap-1.5">
                {list.map((t) => (
                  <li key={t} title={(taught.sources[t] ?? []).join('\n')}
                    className={cn('inline-flex items-center gap-1.5 rounded-full border py-0.5 pl-2.5 pr-1 text-xs', status(t) === 'ne' && 'border-danger/40 text-danger line-through decoration-danger/40')}>
                    {label(t)}<StatusBadge status={status(t)} />
                  </li>
                ))}
              </ul>
            ) : <p className="text-xs text-muted-foreground">Aucun sujet de la banque reconnu dans ces séances.</p>}
          </div>
        )}
        <Button variant="outline" size="sm" className="w-full" onClick={propose} disabled={busy || !def}>
          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />}Proposer la structure à partir de ces sujets
        </Button>

        {check && check.ne_selected.length > 0 && (
          <div role="alert" className="flex gap-2 rounded-lg bg-danger/10 p-3 text-sm text-danger">
            <Ban className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <b>Sujet non enseigné choisi.</b> Cet examen pige dans {check.ne_selected.length > 1 ? 'des sujets marqués' : 'un sujet marqué'} NE : {check.ne_selected.map(label).join(', ')}.
            </div>
          </div>
        )}
        {check && check.dm_remaining.length > 0 && (
          <div role="status" className="flex gap-2 rounded-lg bg-warning/10 p-3 text-sm text-warning">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div className="min-w-0">
              <b>{check.dm_remaining.length} sujet{check.dm_remaining.length > 1 ? 's' : ''} obligatoire{check.dm_remaining.length > 1 ? 's' : ''} (DM) {check.is_final ? 'évalué' + (check.dm_remaining.length > 1 ? 's' : '') + ' dans aucun examen' : 'encore à évaluer'} cette session ({check.session}).</b>
              <ul className="mt-1 space-y-0.5">
                {check.dm_remaining.map((r) => (
                  <li key={r.topic}>
                    {label(r.topic)}
                    <span className="text-xs opacity-80">
                      {r.maybe ? ' · peut-être pigé dans cet examen' : ''}
                      {taught?.plan && !r.in_plan ? " · absent de l'échéancier" : taught?.plan && !r.taught ? ' · pas encore vu en classe' : ''}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
        {check && check.dm_total > 0 && check.dm_remaining.length === 0 && (
          <p className="text-xs text-success">Tous les sujets obligatoires (DM) sont évalués cette session.</p>
        )}
        {untagged && (
          <p className="text-xs text-muted-foreground">Marquez les sujets DM, C ou NE pour recevoir les avertissements du devis ministériel.</p>
        )}
      </CardBody>
      <TopicStatusDialog open={dialog} onClose={() => setDialog(false)} course={course} topics={topics}
        onSaved={() => { setReload((k) => k + 1); onStatusChanged() }} />
    </Card>
  )
}
