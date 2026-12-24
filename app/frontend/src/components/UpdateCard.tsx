import { useState } from 'react'
import { Download, Loader2, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Switch } from '@/components/ui/switch'
import { api } from '@/lib/api'
import { useUpdate } from '@/lib/update'

/** Desktop app: its version, and how it updates. */
export function UpdateCard() {
  const { status: s, install, run } = useUpdate(true)
  const [checking, setChecking] = useState(false)
  if (!s) return null
  const check = async () => { setChecking(true); await run(api.updateCheckNow); setChecking(false) }
  const busy = s.phase === 'downloading' || s.phase === 'installing'
  const pct = Math.round(s.progress * 100)
  const line = s.phase === 'installing' ? `Installation de la version ${s.version}…`
    : s.phase === 'downloading' ? `Téléchargement de la version ${s.version} : ${pct} %`
    : s.phase === 'ready' ? `La version ${s.version} est prête à installer.`
    : s.phase === 'error' || s.phase === 'failed' ? s.error
    : s.update ? `La version ${s.update.version} est disponible.`
    : 'Aucune nouvelle version trouvée.'
  return (
    <Card>
      <CardHeader title="Mises à jour" description={`Vous utilisez la version ${s.current}.`} />
      <CardBody className="space-y-4">
        <p className="break-words text-sm" role="status">{line}</p>
        {s.phase === 'downloading' && (
          <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label="Téléchargement" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full rounded-full bg-primary transition-[width]" style={{ width: `${pct}%` }} />
          </div>
        )}
        {s.supported ? <>
          <div className="flex flex-wrap gap-2">
            {s.phase === 'ready' && <Button size="sm" onClick={install}>Redémarrer et installer</Button>}
            {!busy && s.phase !== 'ready' && s.available && <Button size="sm" onClick={() => run(api.updateDownload)}><Download className="h-4 w-4" />{s.error ? 'Réessayer' : 'Télécharger'}</Button>}
            {!busy && <Button size="sm" variant="outline" onClick={check} disabled={checking}>
              {checking ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}Vérifier maintenant
            </Button>}
          </div>
          <label className="flex items-start gap-3">
            <Switch className="mt-0.5" checked={s.auto} onChange={(v) => run(() => api.updateAuto(v))} aria-label="Télécharger les mises à jour automatiquement" />
            <span><span className="block text-sm font-medium">Télécharger les mises à jour automatiquement</span>
              <span className="block text-xs text-muted-foreground">En arrière-plan (100 à 300 Mo). Rien n’est installé sans votre accord.</span></span>
          </label>
        </> : <p className="text-xs text-muted-foreground">
          Cette installation ne peut pas se remplacer elle-même. {s.update
            ? <a className="text-primary hover:underline" href={s.update.url} target="_blank" rel="noreferrer">Télécharger la version {s.update.version}</a>
            : 'Les nouvelles versions vous seront signalées avec un lien.'}
        </p>}
      </CardBody>
    </Card>
  )
}
