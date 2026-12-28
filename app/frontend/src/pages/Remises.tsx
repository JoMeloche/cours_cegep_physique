/* « Travaux à remettre »: what the students see, who handed in, and the way to the correction. */
import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { AlertTriangle, CheckCircle2, ChevronDown, CircleDashed, FileText, FlaskConical, Inbox, ListChecks, Loader2, NotebookPen, Pencil, Plus, Trash2, Unlock } from 'lucide-react'
import { PageHeader } from '@/App'
import { RemiseDialog, type Preset } from '@/components/RemiseDialog'
import { PlaceGroups, ScopeEmpty, ScopePicker } from '@/components/SessionScope'
import { Button } from '@/components/ui/button'
import { Badge, Card } from '@/components/ui/card'
import { useConfirm } from '@/components/ui/confirm'
import { dueText, KIND_LABEL, remises, sentUrl, statementUrl, type Remise, type RemiseStudent } from '@/lib/remises'
import { inScope, useScope } from '@/lib/sessions'
import { deletedToast } from '@/lib/undo'
import { cn } from '@/lib/utils'

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n > 1 ? many : one}`

export default function Remises() {
  const [items, setItems] = useState<Remise[] | null>(null)
  const [error, setError] = useState('')
  const [dialog, setDialog] = useState<{ remise: Remise | null; preset?: Preset } | null>(null)
  const [params, setParams] = useSearchParams()
  const [confirmEl, confirm] = useConfirm()
  const scope = useScope()
  const load = useCallback(() => { remises.list().then((l) => { setItems(l); setError('') }).catch((e) => setError(e.message)) }, [])
  useEffect(() => { load(); const t = setInterval(() => { if (!document.hidden) load() }, 30000); return () => clearInterval(t) }, [load])
  // « Publier aux étudiants » of a homework or a lab leads here
  useEffect(() => {
    const devoir = params.get('devoir') ?? undefined, labo = params.get('labo') ?? undefined
    if (!devoir && !labo) return
    setDialog({ remise: null, preset: { devoir, labo } })
    setParams((p) => { const n = new URLSearchParams(p); n.delete('devoir'); n.delete('labo'); return n }, { replace: true })
  }, [params, setParams])
  async function remove(r: Remise) {
    if (!(await confirm({ title: `Retirer « ${r.title} » ?`, description: 'Vos étudiants ne le verront plus et ne pourront plus déposer. Les copies déjà reçues restent dans la correction.', confirmLabel: 'Retirer' }))) return
    try { const x = await remises.remove(r.id); deletedToast('Travail retiré', x.trash_id, load); load() } catch (e) { toast.error((e as Error).message) }
  }
  const shown = (items ?? []).filter((r) => inScope(r, scope))
  return (
    <div>
      {confirmEl}
      <PageHeader title="Travaux à remettre" subtitle="Vos étudiants téléchargent et déposent ici ; les copies sont déjà dans la correction."
        actions={<>{!!items?.length && <ScopePicker items={items} />}<Button onClick={() => setDialog({ remise: null })}><Plus className="h-4 w-4" />Publier un travail</Button></>} />
      <div className="space-y-4 p-4 sm:p-6 lg:p-8">
        {error && <p role="alert" className="text-sm text-danger">{error} <button className="cursor-pointer underline" onClick={load}>Réessayer</button></p>}
        {!items && !error && <div className="grid place-items-center py-20"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>}
        {items?.length === 0 && <div className="mx-auto max-w-md py-20 text-center text-sm text-muted-foreground"><Inbox className="mx-auto mb-3 h-8 w-8 opacity-40" aria-hidden />
          Publiez un devoir ou un laboratoire : vos <Link to="/etudiants" className="text-primary hover:underline">étudiants acceptés</Link> le verront dans leur espace, avec la date de remise.</div>}
        {!!items?.length && !shown.length && <ScopeEmpty what="Aucun travail" hidden={items.length} />}
        <PlaceGroups id="travaux" items={shown} noun={(n) => plural(n, 'travail', 'travaux')} render={(l) => <div className="space-y-3">{l.map((r) => <Row key={r.id} r={r} onEdit={() => setDialog({ remise: r })} onRemove={() => void remove(r)} />)}</div>} />
      </div>
      {dialog && <RemiseDialog {...dialog} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); load() }} />}
    </div>
  )
}

function Row({ r, onEdit, onRemove }: { r: Remise; onEdit: () => void; onRemove: () => void }) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const navigate = useNavigate()
  const Icon = r.kind === 'lab' ? FlaskConical : NotebookPen
  async function correct() {
    setBusy(true)
    try { navigate(`/correction/${(await remises.correct(r.id)).job}`) } catch (e) { toast.error((e as Error).message); setBusy(false) }
  }
  const dates = [...new Set(r.targets.map((t) => t.due))]
  return (
    <Card>
      <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:gap-5 sm:px-5">
        <div className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-accent text-primary max-sm:hidden"><Icon className="h-5 w-5" aria-hidden /></div>
        <div className="min-w-0 flex-1 space-y-1">
          <div className="font-medium">{r.title}</div>
          <div className="text-xs text-muted-foreground">
            {dates.length === 1 ? `${r.targets.some((t) => t.group) ? `Gr. ${r.targets.map((t) => t.group).join(', ')} · ` : ''}pour le ${dueText(dates[0])}` : r.targets.map((t) => `gr. ${t.group} : ${dueText(t.due)}`).join(' · ')}
            {!!r.formats.length && ` · ${r.formats.map((f) => KIND_LABEL[f]).join(' et ')}`}</div>
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
            <Badge tone={r.n_students && r.n_in >= r.n_students ? 'success' : 'primary'} className="tabular-nums">{r.n_in} / {r.n_students} remis</Badge>
            {!!r.n_incomplete && <Badge tone="warning">{plural(r.n_incomplete, 'incomplet')}</Badge>}
            {!!r.n_late && <Badge tone="warning">{r.n_late} en retard</Badge>}
            {!!r.n_confirmed && <Badge tone="success">{plural(r.n_confirmed, 'corrigé')}</Badge>}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          <Button size="sm" onClick={correct} disabled={busy || !r.n_copies} title={r.n_copies ? undefined : 'Aucune copie déposée pour l’instant'}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ListChecks className="h-4 w-4" />}Corriger{r.n_copies ? ` (${r.n_copies})` : ''}</Button>
          <Button size="sm" variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>Qui a remis<ChevronDown className={cn('h-4 w-4 transition-transform', open && 'rotate-180')} /></Button>
          <Button size="icon" variant="ghost" aria-label={`Modifier ${r.title}`} title="Modifier" onClick={onEdit}><Pencil className="h-4 w-4" /></Button>
          <Button size="icon" variant="ghost" aria-label={`Retirer ${r.title}`} title="Retirer" onClick={onRemove}><Trash2 className="h-4 w-4" /></Button>
        </div>
      </div>
      {open && <Who r={r} />}
    </Card>
  )
}

function Who({ r }: { r: Remise }) {
  const [full, setFull] = useState<Remise | null>(null)
  useEffect(() => { remises.get(r.id).then(setFull).catch((e) => toast.error(e.message)) }, [r])
  if (!full) return <div className="grid place-items-center border-t p-6"><Loader2 className="h-4 w-4 animate-spin text-muted-foreground" /></div>
  const statement = full.targets.find((t) => t.statement)
  const several = new Set(full.students!.map((s) => s.group)).size > 1
  async function reopen(s: RemiseStudent) {
    try { setFull(await remises.reopen(r.id, s.id, !s.reopened)); toast.success(s.reopened ? 'Dépôt refermé' : `${s.name} peut déposer de nouveau`) } catch (e) { toast.error((e as Error).message) }
  }
  const over = (s: RemiseStudent) => { const t = full.targets.find((x) => x.group === s.group); return !!t && new Date(t.due) < new Date() }
  return (
    <div className="border-t">
      {statement && <a href={statementUrl(r.id, statement.key)} target="_blank" rel="noreferrer" className="flex items-center gap-2 border-b px-4 py-2.5 text-sm text-primary hover:underline sm:px-5"><FileText className="h-4 w-4" aria-hidden />Voir ce que les étudiants téléchargent</a>}
      {!full.students!.length && <p className="px-5 py-6 text-center text-sm text-muted-foreground">Aucun étudiant accepté dans ce cours. Acceptez-les dans <Link to="/etudiants" className="text-primary hover:underline">Étudiants</Link>.</p>}
      <ul className="divide-y">{full.students!.map((s) => (
        <li key={s.id} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-2.5 text-sm sm:px-5">
          {s.missing.length ? <AlertTriangle className="h-4 w-4 shrink-0 text-warning" aria-label="Incomplet" /> : s.files.length || s.with ? <CheckCircle2 className="h-4 w-4 shrink-0 text-success" aria-label="Remis" /> : <CircleDashed className="h-4 w-4 shrink-0 text-muted-foreground" aria-label="Pas remis" />}
          <div className="min-w-40 flex-1"><span className="font-medium">{s.name}</span>{several && s.group && <span className="ml-2 text-xs text-muted-foreground">gr. {s.group}</span>}
            <div className="text-xs text-muted-foreground">{s.files.length ? `${dueText(s.at)}${s.team.length ? ` · avec ${s.team.join(', ')}` : ''}` : s.with ? `Dans la copie de ${s.with}` : 'Rien de déposé'}</div></div>
          <div className="flex flex-wrap items-center gap-1.5">
            {s.late && <Badge tone="warning">En retard</Badge>}
            {!!s.missing.length && <Badge tone="warning">Manque : {s.missing.join(', ')}</Badge>}
            {s.files.map((f) => <a key={f.file} href={sentUrl(r.id, s.id, f.file)} target="_blank" rel="noreferrer" className="max-w-44 truncate rounded-md border px-2 py-0.5 text-xs hover:bg-muted">{f.name}</a>)}
            {(s.locked || s.reopened || (over(s) && !r.late)) && <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => void reopen(s)}><Unlock className="h-3.5 w-3.5" />{s.reopened ? 'Refermer' : 'Permettre un nouveau dépôt'}</Button>}
          </div>
        </li>
      ))}</ul>
    </div>
  )
}
