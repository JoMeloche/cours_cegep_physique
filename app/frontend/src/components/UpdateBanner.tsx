import { useEffect, useState } from 'react'
import { Download, X } from 'lucide-react'
import { api, type UpdateCheck } from '@/lib/api'

const DISMISS_KEY = 'examgen:update-dismissed'

function dismissedVersion(): string | null {
  try { return localStorage.getItem(DISMISS_KEY) } catch { return null }
}

/** A small card in the corner when GitHub has a newer release. Quiet offline; « Plus tard » hides it until
 *  the next release. `desktop`: the link downloads an installer; otherwise (Docker) it shows the release. */
export default function UpdateBanner({ desktop }: { desktop: boolean }) {
  const [update, setUpdate] = useState<UpdateCheck['update']>(null)
  const [current, setCurrent] = useState('')

  useEffect(() => {
    let alive = true
    api.updateCheck()
      .then((r) => { if (alive && r.update && r.update.version !== dismissedVersion()) { setUpdate(r.update); setCurrent(r.current) } })
      .catch(() => {})
    return () => { alive = false }
  }, [])

  if (!update) return null
  const dismiss = () => {
    try { localStorage.setItem(DISMISS_KEY, update.version) } catch { /* private mode: hide for this session only */ }
    setUpdate(null)
  }

  return (
    <div role="status" aria-live="polite"
      className="fixed inset-x-4 bottom-4 z-30 flex items-start gap-3 rounded-xl border bg-card p-4 shadow-lg sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-96">
      <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent text-primary"><Download className="h-4 w-4" aria-hidden /></div>
      <div className="min-w-0 flex-1">
        <div className="text-sm font-semibold">Nouvelle version disponible : {update.version}</div>
        <p className="mt-0.5 text-xs text-muted-foreground">
          Vous utilisez la version {current}.{desktop ? ' Installez la nouvelle par-dessus : vos cours et vos questions sont conservés.' : ''}
        </p>
        <div className="mt-3 flex items-center gap-2">
          <a href={update.url} target="_blank" rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground hover:bg-primary/90">
            {desktop ? 'Télécharger' : 'Voir les nouveautés'}
          </a>
          <button onClick={dismiss} className="rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer">Plus tard</button>
        </div>
      </div>
      <button onClick={dismiss} aria-label="Fermer" className="-mr-1 -mt-1 rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer">
        <X className="h-4 w-4" />
      </button>
    </div>
  )
}
