import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Copy, Loader2, LogOut, Trash2, Users, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { PeoplePicker } from '@/components/PeoplePicker'
import { teamApi, type Person, type PlanSummary, type Team, type TeamRole } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { openSpace } from '@/lib/space'

export const planPage = (p: { course: string; name: string }) => `/echeancier?course=${encodeURIComponent(p.course)}&plan=${encodeURIComponent(p.name)}`

/** Several teachers on one version of a course: copy an échéancier and what it uses into a team they all work in. */
export function NewTeamDialog({ plans, initial, open, onOpenChange }: {
  plans: PlanSummary[]; initial?: { course: string; name: string }; open: boolean; onOpenChange: (v: boolean) => void
}) {
  const ok = plans.filter((p) => !p.error)
  const key = (p: { course: string; name: string }) => `${p.course}/${p.name}`
  const [chosen, setChosen] = useState('')
  const [name, setName] = useState<string | null>(null)
  const [people, setPeople] = useState<Person[] | null>(null)
  const [ids, setIds] = useState<Set<number>>(new Set())
  const [removeMine, setRemoveMine] = useState(true)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!open) return
    setChosen(initial ? key(initial) : ok[0] ? key(ok[0]) : ''); setName(null); setIds(new Set()); setRemoveMine(true)
    teamApi.people().then(setPeople).catch((e) => toast.error(e.message))
  }, [open]) // eslint-disable-line react-hooks/exhaustive-deps
  const plan = ok.find((p) => key(p) === chosen)
  const teamName = name ?? (plan ? `${plan.course} · ${plan.session || plan.calendar || plan.name}` : '')

  async function go() {
    if (!plan) return
    setBusy(true)
    try {
      const r = await teamApi.create({ name: teamName, course: plan.course, plan: plan.name, user_ids: [...ids], remove_mine: removeMine })
      openSpace(r.team.id, planPage({ course: r.course, name: r.plan }))
    } catch (e) { toast.error((e as Error).message); setBusy(false) }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Donner un cours à plusieurs"
      description="Tous les membres de l'équipe travaillent sur le même contenu : échéancier, examens, questions, labos, quiz et diapositives. Les notes et les corrections restent propres à chaque enseignant.">
      {!ok.length ? <p className="text-sm text-muted-foreground">Créez d'abord l'échéancier du cours : l'équipe part de lui.</p> : (
        <div className="space-y-4">
          {!initial && <Field label="Version du cours">
            <Select value={chosen} onChange={setChosen} options={ok.map((p) => ({ value: key(p), label: `${p.course} · ${p.title || p.name}` }))} />
          </Field>}
          <Field label="Nom de l'équipe"><Input value={teamName} maxLength={80} onChange={(e) => setName(e.target.value)} /></Field>
          <div className="space-y-1.5">
            <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Collègues</div>
            {people ? <PeoplePicker people={people} chosen={ids} onChange={setIds} /> : <Loader2 className="mx-auto h-5 w-5 animate-spin text-muted-foreground" />}
          </div>
          <label className="flex items-start gap-3 text-sm">
            <Switch checked={removeMine} onChange={setRemoveMine} aria-label="Retirer mon échéancier personnel" className="mt-0.5" />
            <span>Retirer cet échéancier de mes cours personnels
              <span className="block text-xs text-muted-foreground">Il va dans votre corbeille : le cours n'existe alors qu'à un endroit, dans l'équipe. Vos questions, labos et examens personnels restent.</span></span>
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
            <Button onClick={go} disabled={busy || !plan || teamName.trim().length < 2}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Users className="h-4 w-4" />}Créer l'équipe
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  )
}

/** Who is in the team, what one can take from it, and how to leave it. */
export function TeamDialog({ team, plan, open, onOpenChange }: {
  team: Team; plan?: { course: string; name: string }; open: boolean; onOpenChange: (v: boolean) => void
}) {
  const { state: auth, refresh } = useAuth()
  const me = auth.user?.id
  const [name, setName] = useState(team.name)
  const [members, setMembers] = useState(team.members)
  const [people, setPeople] = useState<Person[]>([])
  const [adding, setAdding] = useState(false)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!open) return
    setName(team.name); setMembers(team.members); setAdding(false)
    if (team.can_manage) teamApi.people().then(setPeople).catch((e) => toast.error(e.message))
  }, [open, team])

  async function act(f: () => Promise<unknown>) {
    setBusy(true)
    try { await f() } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const save = () => act(async () => {
    await teamApi.update(team.id, { name, members: members.map(({ id, role }) => ({ id, role })) })
    await refresh(); toast.success('Équipe mise à jour'); onOpenChange(false)
  })
  const copy = () => act(async () => {
    const r = await teamApi.copy(team.id, plan!.course, plan!.name)
    toast.success(`Copié dans vos cours personnels : ${r.course} · ${r.name}`, { duration: 10_000, action: { label: 'Ouvrir', onClick: () => openSpace(0, planPage(r)) } })
  })
  const leave = () => {
    if (!confirm(`Quitter l'équipe « ${team.name} » ? Vous n'aurez plus accès au cours, ni aux notes et aux corrections que vous y avez faites.`)) return
    void act(async () => { await teamApi.leave(team.id); openSpace(0) })
  }
  const remove = () => {
    if (!confirm(`Supprimer l'équipe « ${team.name} » pour ses ${team.members.length} membres ? Le cours, et les notes et corrections que chacun y a faites, ne seront plus accessibles dans l'application.`)) return
    void act(async () => { await teamApi.remove(team.id); openSpace(0) })
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={`Équipe « ${team.name} »`}
      description="Chaque membre peut modifier tout le contenu du cours. Les notes et les corrections restent propres à chacun.">
      <div className="space-y-4">
        {team.can_manage && <Field label="Nom de l'équipe"><Input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} /></Field>}
        <ul className="divide-y rounded-lg border">
          {members.map((m) => (
            <li key={m.id} className="flex items-center gap-3 px-3 py-2 text-sm">
              <span className="min-w-0 flex-1"><span className="block truncate font-medium">{m.name}{m.id === me ? ' (vous)' : ''}</span>
                <span className="block truncate text-xs text-muted-foreground">{m.email}</span></span>
              {team.can_manage ? <>
                <Select aria-label={`Rôle de ${m.name}`} className="w-36" value={m.role} options={[{ value: 'responsable', label: 'Responsable' }, { value: 'membre', label: 'Membre' }]}
                  onChange={(v) => setMembers(members.map((x) => (x.id === m.id ? { ...x, role: v as TeamRole } : x)))} />
                <button type="button" aria-label={`Retirer ${m.name}`} title={m.id === me ? 'Utilisez « Quitter »' : 'Retirer'} disabled={m.id === me}
                  className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30 cursor-pointer"
                  onClick={() => setMembers(members.filter((x) => x.id !== m.id))}><X className="h-4 w-4" /></button>
              </> : <span className="text-xs text-muted-foreground">{m.role === 'responsable' ? 'Responsable' : 'Membre'}</span>}
            </li>
          ))}
        </ul>
        {team.can_manage && (adding
          ? <PeoplePicker people={people.filter((p) => !members.some((m) => m.id === p.id))} chosen={new Set()}
              onChange={(v) => { const p = people.find((x) => v.has(x.id)); if (p) setMembers([...members, { ...p, role: 'membre' }]) }} />
          : <Button variant="outline" size="sm" onClick={() => setAdding(true)}><Users className="h-4 w-4" />Ajouter des collègues</Button>)}
        <div className="flex flex-wrap items-center gap-2 border-t pt-4">
          {plan && <Button variant="outline" size="sm" onClick={copy} disabled={busy} title="Une copie indépendante, par exemple pour la donner seul une autre session"><Copy className="h-4 w-4" />Copier dans mes cours</Button>}
          {team.members.length > 1 && <Button variant="ghost" size="sm" onClick={leave} disabled={busy}><LogOut className="h-4 w-4" />Quitter</Button>}
          {team.can_manage && <Button variant="ghost" size="sm" className="text-danger" onClick={remove} disabled={busy}><Trash2 className="h-4 w-4" />Supprimer l'équipe</Button>}
          {team.can_manage && <Button className="ml-auto" onClick={save} disabled={busy || name.trim().length < 2}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}Enregistrer</Button>}
        </div>
      </div>
    </Dialog>
  )
}
