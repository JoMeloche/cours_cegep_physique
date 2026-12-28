import { useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { BarChart3, Bot, BookOpenCheck, CalendarDays, CalendarRange, Clapperboard, FileText, FlaskConical, Inbox, Library as LibraryIcon, ListChecks, Loader2, RotateCcw, Sparkles, Trash2, type LucideIcon } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import { useConfirm } from '@/components/ui/confirm'
import { api, type TrashEntry, type TrashItem, type TrashKind } from '@/lib/api'

type Kind = TrashKind | 'question'
const KINDS: Record<Kind, { label: string; icon: LucideIcon }> = {
  question: { label: 'Question', icon: LibraryIcon },
  exam: { label: 'Structure d’examen', icon: Sparkles },
  export: { label: 'Document produit', icon: FileText },
  correction: { label: 'Correction', icon: Bot },
  remise: { label: 'Travail à remettre', icon: Inbox },
  results: { label: 'Notes', icon: BarChart3 },
  plan: { label: 'Échéancier', icon: CalendarDays },
  calendar: { label: 'Calendrier', icon: CalendarRange },
  quiz: { label: 'Quiz', icon: ListChecks },
  lab: { label: 'Laboratoire', icon: FlaskConical },
  simulation: { label: 'Simulation', icon: Clapperboard },
  pdc_template: { label: 'Modèle de plan de cours', icon: BookOpenCheck },
}

/** One row of the page: an item of the corbeille or a deleted question (kept in the bank's own trash). */
interface Row { key: string; kind: Kind; label: string; date: string; author: string; expires?: string; size?: number; item?: TrashItem; question?: TrashEntry }

const stamp = new Intl.DateTimeFormat('fr-CA', { dateStyle: 'medium', timeStyle: 'short' })
const day = new Intl.DateTimeFormat('fr-CA', { dateStyle: 'long' })
const fmt = (iso: string, f = stamp) => { const d = new Date(iso); return isNaN(+d) ? iso : f.format(d) }
const size = (n: number) => n < 1024 ? `${n} o` : n < 1048576 ? `${Math.round(n / 1024)} Ko` : `${(n / 1048576).toFixed(1)} Mo`

export default function Trash() {
  const [rows, setRows] = useState<Row[] | null>(null)
  const [keepDays, setKeepDays] = useState(30)
  const [kind, setKind] = useState<'' | Kind>('')
  const [busy, setBusy] = useState<string | null>(null)
  const [confirmDialog, ask] = useConfirm()

  async function load() {
    try {
      const [c, qs] = await Promise.all([api.corbeille(), api.trash()])
      setKeepDays(c.keep_days)
      const out: Row[] = [
        ...c.items.map((i) => ({ key: 'c:' + i.id, kind: i.kind as Kind, label: i.label, date: i.deleted_at, author: i.author, expires: i.expires_at, size: i.size, item: i })),
        ...qs.map((q) => ({ key: `q:${q.id}:${q.version}`, kind: 'question' as Kind, label: `${q.title || q.id.split('/').pop()} — ${q.id}`, date: q.date, author: q.author, question: q })),
      ]
      setRows(out.sort((a, b) => (+new Date(b.date) || 0) - (+new Date(a.date) || 0)))
    } catch (e) { toast.error((e as Error).message); setRows([]) }
  }
  useEffect(() => { void load() }, [])

  const kindsHere = useMemo(() => [...new Set((rows ?? []).map((r) => r.kind))], [rows])
  const shown = (rows ?? []).filter((r) => !kind || r.kind === kind)

  async function restore(r: Row, overwrite = false) {
    setBusy(r.key)
    try {
      if (r.item) await api.restoreTrashItem(r.item.id, overwrite)
      else if (r.question) await api.restoreQuestion(r.question.id, r.question.version, true, overwrite)
      toast.success('Remis à sa place', { description: r.label })
      await load()
    } catch (e) {
      const msg = (e as Error).message
      if (!overwrite && /existe déjà/.test(msg)
        && await ask({ title: 'Remplacer l’élément actuel ?', description: `${msg}. L’élément actuel ira à la corbeille à sa place.`, confirmLabel: 'Remplacer', danger: false })) {
        setBusy(null); return restore(r, true)
      }
      toast.error(msg)
    } finally { setBusy(null) }
  }

  async function purge(r: Row) {
    if (!(await ask({ title: 'Supprimer définitivement ?', description: `« ${r.label} » sera effacé pour de bon. Cette action ne peut pas être annulée.`, confirmLabel: 'Supprimer définitivement' }))) return
    setBusy(r.key)
    try {
      if (r.item) await api.purgeTrashItem(r.item.id)
      else if (r.question) await api.purgeTrash(r.question.id, r.question.version)
      await load()
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }

  async function empty() {
    if (!rows?.length || !(await ask({ title: 'Vider la corbeille ?', description: `Les ${rows.length} éléments seront effacés pour de bon. Cette action ne peut pas être annulée.`, confirmLabel: 'Vider la corbeille' }))) return
    try { const r = await api.emptyCorbeille(); toast.success(`Corbeille vidée (${r.deleted} élément${r.deleted > 1 ? 's' : ''})`); await load() }
    catch (e) { toast.error((e as Error).message) }
  }

  return (
    <div>
      {confirmDialog}
      <PageHeader title="Corbeille"
        subtitle={`Ce que vous supprimez arrive ici : examens, documents produits, corrections, notes, échéanciers, quiz, labos, questions… Remettez-le en un clic. Les éléments sont effacés pour de bon après ${keepDays} jours (les questions restent jusqu’à ce que vous vidiez la corbeille).`}
        actions={<div className="flex flex-wrap gap-2">
          {kindsHere.length > 1 && <Select className="w-56" value={kind || '__all'} onChange={(v) => setKind(v === '__all' ? '' : v as Kind)}
            options={[{ value: '__all', label: 'Tout' }, ...kindsHere.map((k) => ({ value: k, label: KINDS[k]?.label ?? k }))]} />}
          {!!rows?.length && <Button variant="outline" onClick={empty}><Trash2 className="h-4 w-4" />Vider la corbeille</Button>}
        </div>} />
      <div className="space-y-3 p-4 sm:p-6 lg:p-8">
        {!rows && <div className="py-20 text-center"><Loader2 className="mx-auto h-6 w-6 animate-spin text-muted-foreground" /></div>}
        {rows && !rows.length && (
          <Card className="grid min-h-[280px] place-items-center border-dashed p-8 text-center">
            <div className="max-w-sm">
              <div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-accent text-primary"><Trash2 className="h-7 w-7" /></div>
              <h2 className="text-lg font-semibold">La corbeille est vide</h2>
              <p className="mt-2 text-sm text-muted-foreground">Quand vous supprimez quelque chose, il arrive ici et vous pouvez le remettre.</p>
            </div>
          </Card>
        )}
        {shown.map((r) => {
          const K = KINDS[r.kind] ?? { label: r.kind, icon: Trash2 }
          const Icon = K.icon
          return (
            <Card key={r.key} className="flex flex-wrap items-center gap-3 p-3 sm:p-4">
              <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent text-primary"><Icon className="h-5 w-5" /></div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2"><span className="truncate font-medium">{r.label}</span><Badge>{K.label}</Badge></div>
                <div className="text-xs text-muted-foreground">
                  Supprimé le {fmt(r.date)}{r.author ? ` par ${r.author}` : ''}
                  {r.size ? ` · ${size(r.size)}` : ''}
                  {r.expires ? ` · effacé pour de bon le ${fmt(r.expires, day)}` : ''}
                </div>
              </div>
              <div className="flex gap-2">
                <Button size="sm" onClick={() => restore(r)} disabled={busy === r.key}>
                  {busy === r.key ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw className="h-3.5 w-3.5" />}Restaurer
                </Button>
                <Button size="sm" variant="ghost" aria-label={`Supprimer définitivement ${r.label}`} title="Supprimer définitivement" onClick={() => purge(r)} disabled={busy === r.key}><Trash2 className="h-3.5 w-3.5" /></Button>
              </div>
            </Card>
          )
        })}
      </div>
    </div>
  )
}
