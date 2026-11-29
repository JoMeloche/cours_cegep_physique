import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { History, Loader2, RotateCcw, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { api, type HistoryEntry, type QuestionFull, type TrashEntry } from '@/lib/api'
import { cn } from '@/lib/utils'

const stamp = new Intl.DateTimeFormat('fr-CA', { dateStyle: 'medium', timeStyle: 'short' })
const when = (iso: string) => { try { return stamp.format(new Date(iso)) } catch { return iso } }

/** The files of one saved version, side by side with a restore button. */
function SnapshotView({ id, version, trash, onRestore, busy }: { id: string; version: string; trash: boolean; onRestore: () => void; busy: boolean }) {
  const [files, setFiles] = useState<Record<string, string> | null>(null)
  useEffect(() => {
    setFiles(null)
    api.historySnapshot(id, version, trash).then((r) => setFiles(r.files)).catch((e) => toast.error(e.message))
  }, [id, version, trash])
  if (!files) return <div className="py-8 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin" /></div>
  const names = Object.keys(files).sort((a, b) => (a.endsWith('.yaml') ? -1 : b.endsWith('.yaml') ? 1 : a.localeCompare(b)))
  return (
    <div className="space-y-3">
      {names.map((n) => (
        <div key={n}>
          <div className="mb-1 font-mono text-xs text-muted-foreground">{n}</div>
          <pre className="max-h-56 overflow-auto rounded-lg bg-muted p-2 text-[11px] leading-snug">{files[n]}</pre>
        </div>
      ))}
      <div className="flex justify-end">
        <Button onClick={onRestore} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <RotateCcw className="h-4 w-4" />}{trash ? 'Remettre dans la banque' : 'Restaurer cette version'}</Button>
      </div>
    </div>
  )
}

/** Earlier versions of one question; the version on screen goes to the history before a restore. */
export function QuestionHistoryDialog({ id, open, onClose, onRestored }: { id: string; open: boolean; onClose: () => void; onRestored: (q: QuestionFull) => void }) {
  const [items, setItems] = useState<HistoryEntry[] | null>(null)
  const [sel, setSel] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!open) return
    setItems(null); setSel(null)
    api.questionHistory(id).then((r) => { setItems(r); setSel(r[0]?.version ?? null) }).catch((e) => toast.error(e.message))
  }, [open, id])
  async function restore() {
    if (!sel) return
    setBusy(true)
    try { const q = await api.restoreQuestion(id, sel); toast.success('Version restaurée', { description: 'La version remplacée reste dans l’historique.' }); onRestored(q); onClose() }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()} className="max-w-4xl"
      title={<span className="flex items-center gap-2"><History className="h-5 w-5 text-primary" />Historique de la question</span>}
      description="Chaque enregistrement garde la version précédente (les 30 dernières). Restaurer ne perd rien : la version actuelle est d’abord mise dans l’historique.">
      {!items ? <div className="py-10 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin" /></div>
        : !items.length ? <p className="py-6 text-center text-sm text-muted-foreground">Aucune version antérieure : la question n’a pas été modifiée depuis l’arrivée de l’historique.</p>
          : (
            <div className="grid gap-4 md:grid-cols-[220px_minmax(0,1fr)]">
              <div className="max-h-[60vh] space-y-1 overflow-auto">
                {items.map((h) => (
                  <button key={h.version} onClick={() => setSel(h.version)} aria-pressed={sel === h.version}
                    className={cn('w-full rounded-lg border px-3 py-2 text-left text-sm cursor-pointer', sel === h.version ? 'border-primary bg-accent' : 'hover:bg-muted')}>
                    <div className="font-medium">{when(h.date)}</div>
                    <div className="text-xs text-muted-foreground">{[h.reason && `avant : ${h.reason}`, h.author].filter(Boolean).join(' · ')}</div>
                  </button>
                ))}
              </div>
              {sel && <SnapshotView id={id} version={sel} trash={false} onRestore={restore} busy={busy} />}
            </div>
          )}
    </Dialog>
  )
}

/** Deleted questions, kept until the trash is emptied. */
export function TrashDialog({ open, onClose, onRestored }: { open: boolean; onClose: () => void; onRestored: () => void }) {
  const [items, setItems] = useState<TrashEntry[] | null>(null)
  const [sel, setSel] = useState<TrashEntry | null>(null)
  const [busy, setBusy] = useState(false)
  const load = () => api.trash().then((r) => { setItems(r); setSel(r[0] ?? null) }).catch((e) => toast.error(e.message))
  useEffect(() => { if (open) { setItems(null); load() } }, [open]) // eslint-disable-line react-hooks/exhaustive-deps
  async function restore() {
    if (!sel) return
    setBusy(true)
    try {
      await api.restoreQuestion(sel.id, sel.version, true)
      toast.success('Question remise dans la banque', { description: sel.title || sel.id })
      onRestored(); await load()
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  async function empty() {
    if (!items?.length || !window.confirm(`Supprimer définitivement ${items.length} question${items.length > 1 ? 's' : ''} de la corbeille ?`)) return
    try { await api.purgeTrash(); toast.success('Corbeille vidée'); await load() } catch (e) { toast.error((e as Error).message) }
  }
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()} className="max-w-4xl"
      title={<span className="flex items-center gap-2"><Trash2 className="h-5 w-5 text-primary" />Corbeille</span>}
      description="Les questions supprimées ou renommées restent ici jusqu’à ce que vous vidiez la corbeille.">
      {!items ? <div className="py-10 text-center"><Loader2 className="mx-auto h-5 w-5 animate-spin" /></div>
        : !items.length ? <p className="py-6 text-center text-sm text-muted-foreground">La corbeille est vide.</p>
          : (
            <div className="space-y-3">
              <div className="grid gap-4 md:grid-cols-[260px_minmax(0,1fr)]">
                <div className="max-h-[60vh] space-y-1 overflow-auto">
                  {items.map((h) => (
                    <button key={h.id + h.version} onClick={() => setSel(h)} aria-pressed={sel === h}
                      className={cn('w-full rounded-lg border px-3 py-2 text-left text-sm cursor-pointer', sel === h ? 'border-primary bg-accent' : 'hover:bg-muted')}>
                      <div className="truncate font-medium">{h.title || h.id.split('/').pop()}</div>
                      <div className="truncate text-xs text-muted-foreground">{h.id.split('/').slice(0, 2).join(' · ').replace(/_/g, ' ')}</div>
                      <div className="text-xs text-muted-foreground">{when(h.date)}{h.reason && ` · ${h.reason}`}</div>
                    </button>
                  ))}
                </div>
                {sel && <SnapshotView id={sel.id} version={sel.version} trash onRestore={restore} busy={busy} />}
              </div>
              <div className="flex justify-start border-t pt-3"><Button variant="ghost" onClick={empty}><Trash2 className="h-4 w-4" />Vider la corbeille</Button></div>
            </div>
          )}
    </Dialog>
  )
}
