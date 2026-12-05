import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { CloudDownload, Loader2, LogOut, RefreshCw, Server } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field, Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { PasswordInput } from '@/pages/Auth'
import { api, type RemoteState } from '@/lib/api'

function when(iso: string | null) {
  if (!iso) return 'jamais'
  return new Date(iso).toLocaleString('fr-CA', { dateStyle: 'medium', timeStyle: 'short' })
}

/** Desktop app: sign in to the cégep's server to keep the work in both places and receive colleagues' questions. */
export function ServerCard() {
  const [st, setSt] = useState<RemoteState | null>(null)
  const [form, setForm] = useState({ url: '', email: '', password: '' })
  const [busy, setBusy] = useState(false)
  useEffect(() => { api.remote().then((s) => { setSt(s); setForm((f) => ({ ...f, url: s.url, email: s.email })) }).catch(() => setSt(null)) }, [])
  if (!st) return null
  async function run(f: () => Promise<RemoteState>, ok: string) {
    setBusy(true)
    try { const s = await f(); setSt(s); if (s.last_error) toast.error(s.last_error); else toast.success(ok) } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const r = st.last_report
  const moved = (x?: Record<string, number>) => (x ? (x.added ?? 0) + (x.updated ?? 0) : 0)
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><Server className="h-4 w-4 text-muted-foreground" />Serveur du cégep</span>}
        description="Connectez l'application à la version web de votre cégep : votre travail est gardé sur cet ordinateur et sur le serveur, et vous recevez les questions que vos collègues partagent." />
      <CardBody className="space-y-4">
        {!st.connected ? (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => api.remoteConnect(form), 'Connecté au serveur') }}>
            <Field label="Adresse du serveur"><Input value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://coursegen.moncegep.qc.ca" /></Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Courriel"><Input type="email" autoComplete="username" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
              <Field label="Mot de passe"><PasswordInput autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
            </div>
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs text-muted-foreground">Le mot de passe n'est pas gardé sur cet ordinateur.</p>
              <Button type="submit" disabled={busy || !form.url || !form.email || !form.password}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}Se connecter</Button>
            </div>
          </form>
        ) : (
          <div className="space-y-3 text-sm">
            <p><b>{st.user || st.email}</b> sur <span className="font-mono text-xs">{st.url}</span></p>
            <p className="text-muted-foreground">Dernière synchronisation : {when(st.last_sync)}
              {r && ` · ${moved(r.pull)} reçu(s), ${moved(r.push)} envoyé(s)`}
              {st.colleagues.length > 0 && ` · questions de ${st.colleagues.map((c) => c.name).join(', ')}`}</p>
            {st.last_error && <p className="text-xs text-danger">{st.last_error}</p>}
            <label className="flex items-center gap-2"><Switch checked={st.auto} onChange={(v) => run(() => api.remoteSettings({ auto: v }), v ? 'Synchronisation automatique activée' : 'Synchronisation automatique arrêtée')} aria-label="Synchroniser automatiquement" />Synchroniser automatiquement (toutes les 15 minutes)</label>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => run(() => api.remoteSync('both'), 'Synchronisé')} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}Synchroniser maintenant</Button>
              <Button size="sm" variant="ghost" onClick={() => run(() => api.remoteDisconnect(), 'Déconnecté du serveur')} disabled={busy}><LogOut className="h-4 w-4" />Se déconnecter</Button>
            </div>
            <p className="text-xs text-muted-foreground">Rien n'est jamais effacé par la synchronisation ; quand une question a changé des deux côtés, la plus récente l'emporte et l'autre reste dans son historique.</p>
          </div>
        )}
      </CardBody>
    </Card>
  )
}

/** Web app: everything of mine in one .zip (the same archive the desktop app synchronises). */
export function DownloadMyWorkCard() {
  return (
    <Card>
      <CardHeader title="Ma sauvegarde" description="Tout votre travail (vos questions, examens, échéanciers, labos, quiz, plans de cours et réglages) dans un fichier .zip. L'application de bureau peut aussi se connecter à ce serveur pour tout garder à jour des deux côtés." />
      <CardBody><a href="/api/sync/archive" className="inline-flex h-9 items-center gap-2 rounded-lg border px-3 text-sm font-medium hover:bg-muted"><CloudDownload className="h-4 w-4" />Télécharger</a></CardBody>
    </Card>
  )
}
