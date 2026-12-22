import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Globe, Loader2, Users } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { PeoplePicker } from '@/components/PeoplePicker'
import { shareApi, type Person, type Share } from '@/lib/api'
import { cn } from '@/lib/utils'

/** Share one question (target = its id), one lab ('lab:<course>/<name>'), a course ('cours:<course>/<name>') or the whole bank ('*'). */
export function ShareDialog({ target, title, open, onOpenChange, onChanged }: {
  target: string; title: string; open: boolean; onOpenChange: (v: boolean) => void; onChanged?: () => void
}) {
  const [shares, setShares] = useState<Share[] | null>(null)
  const [people, setPeople] = useState<Person[]>([])
  const [audience, setAudience] = useState<'all' | 'users'>('users')
  const [chosen, setChosen] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!open) return
    setShares(null)
    shareApi.list().then((r) => {
      setShares(r.shares); setPeople(r.users)
      const cur = r.shares.find((s) => s.target === target)
      setAudience(cur?.audience ?? 'users')
      setChosen(new Set(cur?.users.map((u) => u.id) ?? []))
    }).catch((e) => toast.error(e.message))
  }, [open, target])

  const current = shares?.find((s) => s.target === target)
  const whole = target !== '*' && !target.includes(':') ? shares?.find((s) => s.target === '*') : undefined

  async function save() {
    setBusy(true)
    try {
      await shareApi.set(target, audience, [...chosen])
      toast.success(audience === 'all' ? 'Partagé avec tous les utilisateurs' : `Partagé avec ${chosen.size} personne${chosen.size > 1 ? 's' : ''}`)
      onChanged?.(); onOpenChange(false)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  async function stop() {
    if (!current) return
    setBusy(true)
    try { await shareApi.remove(current.id); toast.success('Partage arrêté'); onChanged?.(); onOpenChange(false) }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={target === '*' ? 'Partager toute ma banque' : `Partager « ${title} »`}
      description={target.startsWith('cours:')
        ? "Les personnes choisies voient votre échéancier, son calendrier, vos structures d'examen, les questions, labos et quiz du cours, et peuvent tout copier dans leur banque pour l'adapter. Vos fichiers ne changent pas."
        : target.startsWith('lab:')
        ? "Les personnes choisies voient le laboratoire en lecture seule, peuvent le copier dans leur banque et le lier à leurs échéanciers."
        : target === '*' ? "Les personnes choisies voient vos questions et vos laboratoires en lecture seule et peuvent les copier dans leur banque."
        : "Les personnes choisies voient la question en lecture seule, peuvent la copier dans leur banque et l'utiliser dans leurs examens."}>
      {!shares ? <div className="py-10 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin text-muted-foreground" /></div> : (
        <div className="space-y-4">
          {whole && (
            <p className="rounded-lg bg-accent px-3 py-2 text-xs text-primary">
              Toute votre banque est déjà partagée {whole.audience === 'all' ? 'avec tous les utilisateurs' : `avec ${whole.users.map((u) => u.name).join(', ')}`}.
              Ce partage s'ajoute pour cet élément.
            </p>
          )}
          <div className="grid grid-cols-2 gap-2">
            {([['users', Users, 'Certaines personnes'], ['all', Globe, 'Tous les utilisateurs']] as const).map(([v, Icon, label]) => (
              <button key={v} type="button" onClick={() => setAudience(v)}
                className={cn('flex items-center gap-2 rounded-lg border px-3 py-2.5 text-sm cursor-pointer transition-colors', audience === v ? 'border-primary bg-accent text-primary' : 'hover:bg-muted')}>
                <Icon className="h-4 w-4" />{label}
              </button>
            ))}
          </div>
          {audience === 'users' && (
            <PeoplePicker people={people} chosen={chosen} onChange={setChosen} />
          )}
          <div className="flex items-center justify-between gap-2 pt-1">
            {current ? <Button variant="ghost" className="text-danger" onClick={stop} disabled={busy}>Arrêter le partage</Button> : <span />}
            <div className="flex gap-2">
              <Button variant="ghost" onClick={() => onOpenChange(false)}>Annuler</Button>
              <Button onClick={save} disabled={busy || (audience === 'users' && !chosen.size)}>
                {busy && <Loader2 className="h-4 w-4 animate-spin" />}{current ? 'Mettre à jour' : 'Partager'}
              </Button>
            </div>
          </div>
        </div>
      )}
    </Dialog>
  )
}
