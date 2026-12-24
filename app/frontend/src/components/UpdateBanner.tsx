import { useEffect, useState } from 'react'
import { AlertTriangle, Download, Loader2, X } from 'lucide-react'
import { api, type UpdateCheck, type UpdateStatus } from '@/lib/api'
import { useUpdate } from '@/lib/update'

const DISMISS_KEY = 'examgen:update-dismissed'
const PRIMARY = 'inline-flex cursor-pointer items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground hover:bg-primary/90'
const QUIET = 'rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer'

function dismissedVersion(): string | null {
  try { return localStorage.getItem(DISMISS_KEY) } catch { return null }
}

/** A small card in the corner when a newer release is out. Quiet offline; « Plus tard » hides it until the next
 *  release. The desktop app downloads it by itself and installs it on one click; the web app, and a desktop app that
 *  cannot replace itself, show a link. */
export default function UpdateBanner({ desktop }: { desktop: boolean }) {
  const { status, install, run } = useUpdate(desktop)
  const [web, setWeb] = useState<UpdateCheck | null>(null)
  const [dismissed, setDismissed] = useState(dismissedVersion)

  useEffect(() => {
    if (desktop) return
    let alive = true
    api.updateCheck().then((r) => { if (alive) setWeb(r) }).catch(() => {})
    return () => { alive = false }
  }, [desktop])

  const info: UpdateCheck | UpdateStatus | null = desktop ? status : web
  const update = info?.update
  if (!info || !update) return null
  const own = desktop && status?.supported && status.available ? status : null   // the app does it itself
  if (own?.phase !== 'installing' && update.version === dismissed) return null
  // downloading, or a download to try again later: Paramètres shows it, no need to interrupt the teacher
  if (own && (own.phase === 'downloading' || own.phase === 'error' || (own.phase === 'idle' && own.auto))) return null

  const dismiss = () => {
    try { localStorage.setItem(DISMISS_KEY, update.version) } catch { /* private mode: hide for this session only */ }
    setDismissed(update.version)
  }
  const installing = own?.phase === 'installing'
  const failed = own?.phase === 'failed'
  const Icon = installing ? Loader2 : failed ? AlertTriangle : Download
  const title = installing ? `Installation de la version ${update.version}…`
    : failed ? `La version ${update.version} n’a pas été installée`
    : own?.phase === 'ready' ? `Version ${update.version} prête à installer`
    : `Nouvelle version disponible : ${update.version}`
  const text = installing ? `${own.asks_password ? 'Entrez votre mot de passe si l’ordinateur le demande. ' : ''}CourseGen va se fermer, puis se rouvrir.`
    : failed ? own.error
    : own?.phase === 'ready' ? `CourseGen se ferme, s’installe et se rouvre. Vos cours et vos questions sont conservés.${own.asks_password ? ' Votre mot de passe sera demandé.' : ''}`
    : `Vous utilisez la version ${info.current}.${desktop && !own ? ' Installez la nouvelle par-dessus : vos cours et vos questions sont conservés.' : ''}`

  return (
    <div role="status" aria-live="polite"
      className="fixed inset-x-4 bottom-4 z-30 flex items-start gap-3 rounded-xl border bg-card p-4 shadow-lg sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-96">
      <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent text-primary"><Icon className={installing ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} aria-hidden /></div>
      <div className="min-w-0 flex-1">
        <div className="text-sm font-semibold">{title}</div>
        <p className="mt-0.5 break-words text-xs text-muted-foreground">{text}</p>
        {!installing && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {own?.phase === 'ready' && <button onClick={install} className={PRIMARY}>Redémarrer et installer</button>}
            {(own?.phase === 'idle' || failed) && <button onClick={() => run(api.updateDownload)} className={PRIMARY}>{failed ? 'Réessayer' : 'Télécharger'}</button>}
            {(!own || failed) && <a href={update.url} target="_blank" rel="noreferrer" className={own ? QUIET : PRIMARY}>
              {!desktop ? 'Voir les nouveautés' : failed ? 'Installer à la main' : 'Télécharger'}
            </a>}
            <button onClick={dismiss} className={QUIET}>Plus tard</button>
          </div>
        )}
      </div>
      {!installing && (
        <button onClick={dismiss} aria-label="Fermer" className="-mr-1 -mt-1 rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer">
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  )
}
