import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api, ApiError, type UpdateStatus } from '@/lib/api'

/** Is a page holding work that is not saved? The pages already say so when the window is about to be left. */
function unsavedWork(): boolean {
  const e = new Event('beforeunload', { cancelable: true })
  window.dispatchEvent(e)
  return e.defaultPrevented
}

/** The state of the desktop app's own update, followed closely while something is going on. */
export function useUpdate(enabled: boolean) {
  const [status, setStatus] = useState<UpdateStatus | null>(null)
  const busy = status?.phase === 'downloading' || status?.phase === 'installing'
  useEffect(() => {
    if (!enabled) return
    let alive = true
    const load = () => { api.updateStatus().then((s) => { if (alive) setStatus(s) }).catch(() => {}) }
    load()
    const t = setInterval(load, busy ? 1000 : 30_000)
    return () => { alive = false; clearInterval(t) }
  }, [enabled, busy])

  const run = useCallback(async (call: () => Promise<UpdateStatus>) => {
    try { const s = await call(); setStatus(s); return s } catch (e) { toast.error((e as Error).message); return null }
  }, [])
  const install = useCallback(async () => {
    if (unsavedWork() && !window.confirm('Des modifications de cette page ne sont pas enregistrées et seront perdues.\n\nInstaller quand même ?')) return
    try { setStatus(await api.updateInstall()) } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        if (window.confirm(`${e.message}\n\nInstaller quand même ?`)) await run(() => api.updateInstall(true))
      } else toast.error((e as Error).message)
    }
  }, [run])
  return { status, install, run }
}
