import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Check, CheckCircle2, Loader2, Pencil, TriangleAlert, UserMinus, Users, X } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card } from '@/components/ui/card'
import { useConfirm } from '@/components/ui/confirm'
import { Dialog } from '@/components/ui/dialog'
import { Segmented } from '@/components/ui/switch'
import { useAuth } from '@/lib/auth'
import { sessionName } from '@/lib/sessions'
import { longDate, rosterApi, type Roster, type StudentRequest } from '@/lib/students'
import { cn } from '@/lib/utils'

type Tab = 'pending' | 'accepted' | 'other'
const tabOf = (s: StudentRequest): Tab => (s.status === 'pending' || s.status === 'accepted' ? s.status : 'other')
const EMPTY: Record<Tab, string> = {
  pending: 'Aucune demande en attente. Vos étudiants créent leur compte sur la page de connexion, en choisissant « Étudiant » puis votre nom.',
  accepted: "Aucun étudiant accepté pour l'instant.", other: 'Aucune demande refusée ni accès terminé.',
}
const className = (c: { course: string; group: string; session: string }) => [c.course, c.group && `gr. ${c.group}`, sessionName(c.session)].filter(Boolean).join(' · ')

/** The teacher's own students: requests to accept one by one, and who has access to what. */
export default function Students() {
  const { refresh } = useAuth()
  const [data, setData] = useState<Roster | null>(null)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<Tab>('pending')
  const [editing, setEditing] = useState<StudentRequest | null>(null)
  const [busy, setBusy] = useState(false)
  const [picked, setPicked] = useState<string[]>([])
  const [last, setLast] = useState<string[]>([])          // the class of the previous student is proposed for the next
  const [confirmEl, confirm] = useConfirm()
  const load = useCallback(() => { rosterApi.list().then((d) => { setData(d); setError('') }).catch((e) => setError(e.message)) }, [])
  useEffect(() => {
    rosterApi.list().then((d) => { setData(d); if (!d.students.some((s) => s.status === 'pending') && d.students.some((s) => s.status === 'accepted')) setTab('accepted') })
      .catch((e) => setError(e.message))
  }, [])

  const edit = (s: StudentRequest) => {
    const own = s.classes.map((c) => c.key)
    setPicked(own.length ? own : last.length ? last : data!.classes.length === 1 ? [data!.classes[0].key] : [])
    setEditing(s)
  }
  const accept = async () => {
    const s = editing!
    setBusy(true)
    try {
      setData(await rosterApi.accept(s.id, picked))
      setLast(picked); setEditing(null); refresh()
      toast.success(s.status === 'accepted' ? 'Cours enregistrés' : `${s.first_name} ${s.last_name} a maintenant accès`)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const remove = async (s: StudentRequest) => {
    const was = s.status === 'accepted'
    if (!(await confirm(was
      ? { title: `Retirer l'accès de ${s.first_name} ${s.last_name} ?`, description: 'Cette personne ne verra plus ses notes ni son horaire dans vos cours. Vos notes ne changent pas.', confirmLabel: "Retirer l'accès" }
      : { title: `Refuser la demande de ${s.first_name} ${s.last_name} ?`, description: 'La personne verra que sa demande est refusée et pourra en faire une autre.', confirmLabel: 'Refuser' }))) return
    try { setData(await rosterApi.remove(s.id)); refresh() } catch (e) { toast.error((e as Error).message) }
  }

  const count = (t: Tab) => data?.students.filter((s) => tabOf(s) === t).length ?? 0
  const shown = data?.students.filter((s) => tabOf(s) === tab) ?? []
  if (tab !== 'pending') shown.sort((a, b) => a.last_name.localeCompare(b.last_name, 'fr') || a.first_name.localeCompare(b.first_name, 'fr'))
  // a class that is over is not offered any more, but stays listed for a student who is in it
  const options = [...(data?.classes ?? []), ...(editing?.classes ?? []).filter((c) => !data!.classes.some((o) => o.key === c.key)).map((c) => ({ ...c, team: '', title: '' }))]
  return (
    <div>
      {confirmEl}
      <PageHeader title="Étudiants" subtitle="Acceptez vos étudiants un à un. Chacun voit seulement son horaire et les notes que vous publiez."
        actions={<Segmented aria-label="Demandes affichées" value={tab} onChange={setTab} options={([['pending', 'En attente'], ['accepted', 'Acceptés'], ['other', 'Refusés ou terminés']] as [Tab, string][]).map(([value, label]) => ({
          value, label: <span className="flex items-center gap-1.5">{label}{count(value) > 0 && <span className="rounded-full bg-primary/10 px-1.5 text-xs text-primary">{count(value)}</span>}</span> }))} />} />
      <div className="space-y-3 p-4 sm:p-6 lg:p-8">
        {error && <p role="alert" className="text-sm text-danger">{error} <button className="underline cursor-pointer" onClick={load}>Réessayer</button></p>}
        {!data && !error && <div className="py-20 text-center"><Loader2 className="mx-auto h-6 w-6 animate-spin text-muted-foreground" /></div>}
        {data && !shown.length && <div className="mx-auto max-w-md py-20 text-center text-sm text-muted-foreground"><Users className="mx-auto mb-3 h-8 w-8 opacity-40" aria-hidden />{EMPTY[tab]}</div>}
        {shown.map((s) => (
          <Card key={s.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:gap-5 sm:px-5">
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
                <span className="font-medium">{s.first_name} {s.last_name}</span>
                <span className="text-sm tabular-nums">DA {s.da}</span>
                <span className="break-all text-sm text-muted-foreground">{s.email}</span>
              </div>
              {s.status !== 'refused' && s.check.level === 'ok' && <p className="flex items-center gap-1.5 text-xs text-success"><CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden />{s.check.text}</p>}
              {s.status !== 'refused' && s.check.level === 'warning' && <p className="flex items-start gap-1.5 text-xs font-medium text-warning"><TriangleAlert className="h-3.5 w-3.5 shrink-0" aria-hidden />{s.check.text}</p>}
              {s.classes.map((c) => <p key={c.key} className="text-xs text-muted-foreground">{className(c)} · {c.active ? "accès jusqu'au" : 'accès terminé le'} {longDate(c.until)}</p>)}
              {s.status === 'pending' && <p className="text-xs text-muted-foreground">Demande du {longDate(s.created_at)}</p>}
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {s.status === 'pending' && <>
                <Button size="sm" onClick={() => edit(s)}><Check className="h-3.5 w-3.5" />Accepter</Button>
                <Button size="sm" variant="outline" onClick={() => remove(s)}><X className="h-3.5 w-3.5" />Refuser</Button>
              </>}
              {s.status === 'accepted' && <>
                <Button size="sm" variant="ghost" onClick={() => edit(s)}><Pencil className="h-3.5 w-3.5" />Cours</Button>
                <Button size="sm" variant="ghost" onClick={() => remove(s)}><UserMinus className="h-3.5 w-3.5" />Retirer</Button>
              </>}
              {s.status === 'refused' && <><Badge tone="danger">Refusé</Badge><Button size="sm" variant="outline" onClick={() => edit(s)}>Accepter</Button></>}
              {s.status === 'ended' && <Badge>Session terminée</Badge>}
            </div>
          </Card>
        ))}
      </div>
      <Dialog open={!!editing} onOpenChange={(v) => !v && setEditing(null)} title={editing?.status === 'accepted' ? `Cours de ${editing.first_name} ${editing.last_name}` : `Accepter ${editing?.first_name ?? ''} ${editing?.last_name ?? ''}`}
        description={`Dans quel cours et quel groupe ? L'accès se ferme ${data?.grace_days ?? 30} jours après la fin de la session.`}>
        {editing?.check.level === 'warning' && <p className="mb-3 flex items-start gap-2 rounded-lg bg-warning/10 px-3 py-2 text-sm text-warning"><TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />{editing.check.text}. Vérifiez l'identité avant d'accepter.</p>}
        {!options.length ? <p className="text-sm text-muted-foreground">Aucun cours pour cette session. Créez d'abord un cours ou un échéancier.</p> : (
          <div className="max-h-[45vh] space-y-2 overflow-auto">
            {options.map((c) => {
              const on = picked.includes(c.key)
              return (
                <label key={c.key} className={cn('flex cursor-pointer items-start gap-3 rounded-lg border px-3 py-2.5 hover:bg-muted/60', on && 'border-primary/60 bg-accent')}>
                  <input type="checkbox" checked={on} onChange={() => setPicked(on ? picked.filter((k) => k !== c.key) : [...picked, c.key])} className="mt-0.5 h-4 w-4 accent-[var(--primary)]" />
                  <span className="min-w-0 text-sm">
                    <span className="block font-medium">{c.title || c.course}{c.group && ` · groupe ${c.group}`}</span>
                    <span className="block text-xs text-muted-foreground">{[c.title && c.course, sessionName(c.session), c.team && `équipe ${c.team}`, c.plan ? `échéancier ${c.plan}` : 'notes seulement, sans échéancier'].filter(Boolean).join(' · ')}</span>
                  </span>
                </label>
              )
            })}
          </div>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="outline" onClick={() => setEditing(null)}>Annuler</Button>
          <Button onClick={accept} disabled={!picked.length || busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}{editing?.status === 'accepted' ? 'Enregistrer' : 'Accepter'}</Button>
        </div>
      </Dialog>
    </div>
  )
}
