/* What the teacher draws on a copy: the strokes, undo and redo, and saving them as they are made. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '@/lib/api'
import { correction, type InkOp, type Stroke } from '@/lib/correction'

export type Ink = Record<number, Stroke[]>
type Item = { page: number; s: Stroke }
/** One gesture: a line drawn, or the lines an eraser went over. */
interface Change { add: Item[]; remove: Item[] }
export type InkState = 'saved' | 'saving' | 'error'

export const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(36).padStart(2, '0')).join('').slice(0, 16)

const SENDING = 200                                    // operations per request
const sends = new Map<string, Promise<unknown>>()      // a copy left while its last strokes are still on their way

export function useInk(job: string, copy: string) {
  const [ink, setInk] = useState<Ink>({})
  const [state, setState] = useState<InkState>('saved')
  const [error, setError] = useState('')
  const [history, setHistory] = useState<{ undo: Change[]; redo: Change[] }>({ undo: [], redo: [] })
  const queue = useRef<InkOp[]>([])
  const sending = useRef(false)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const key = `${job}/${copy}`

  const flush = useCallback(async () => {
    clearTimeout(timer.current)
    if (sending.current || !queue.current.length) return
    sending.current = true
    setState('saving')
    try {
      while (queue.current.length) {
        const ops = queue.current.slice(0, SENDING)
        const send = correction.saveInk(job, copy, ops)
        sends.set(key, send)
        await send
        queue.current = queue.current.slice(ops.length)
      }
      setState('saved')
      setError('')
    } catch (e) {
      setState('error')
      setError((e as Error).message)
      // the network went away: try again soon. A refusal (session ended, copy deleted) waits for the teacher.
      if (!(e instanceof ApiError)) timer.current = setTimeout(() => { void flush() }, 4000)
    } finally {
      sending.current = false
      sends.delete(key)
    }
  }, [job, copy, key])

  const load = useCallback(async () => {
    await sends.get(key)?.catch(() => undefined)
    const r = await correction.ink(job, copy)
    if (queue.current.length || sending.current) return        // drawn meanwhile: what is on screen is newer
    setInk(Object.fromEntries(Object.entries(r.pages).map(([p, s]) => [Number(p), s])))
  }, [job, copy, key])

  useEffect(() => {
    load().catch((e) => { setState('error'); setError((e as Error).message) })
    // back on this screen: show what was drawn on another device meanwhile
    const seen = () => { if (document.visibilityState === 'visible') load().catch(() => undefined); else void flush() }
    const leave = (e: BeforeUnloadEvent) => { if (queue.current.length) { void flush(); e.preventDefault() } }
    document.addEventListener('visibilitychange', seen)
    window.addEventListener('beforeunload', leave)
    return () => {
      document.removeEventListener('visibilitychange', seen)
      window.removeEventListener('beforeunload', leave)
      void flush()
    }
  }, [load, flush])

  const apply = useCallback((c: Change) => {
    setInk((old) => {
      const next = { ...old }
      for (const { page, s } of c.remove) next[page] = (next[page] ?? []).filter((x) => x.id !== s.id)
      for (const { page, s } of c.add) next[page] = [...(next[page] ?? []).filter((x) => x.id !== s.id), s]
      return next
    })
    queue.current.push(...c.remove.map(({ page, s }) => ({ page, remove: s.id })), ...c.add.map(({ page, s }) => ({ page, add: s })))
    clearTimeout(timer.current)
    timer.current = setTimeout(() => { void flush() }, 300)
  }, [flush])

  const record = useCallback((c: Change) => setHistory((h) => ({ undo: [...h.undo.slice(-199), c], redo: [] })), [])
  const add = useCallback((page: number, s: Stroke) => {
    const c = { add: [{ page, s }], remove: [] }
    apply(c)
    record(c)
  }, [apply, record])
  /** Erased during a gesture; `erased` closes the gesture, so one undo brings everything back. */
  const erase = useCallback((items: Item[]) => apply({ add: [], remove: items }), [apply])
  const erased = useCallback((items: Item[]) => { if (items.length) record({ add: [], remove: items }) }, [record])
  const undo = useCallback(() => {
    const c = history.undo.at(-1)
    if (!c) return
    apply({ add: c.remove, remove: c.add })
    setHistory({ undo: history.undo.slice(0, -1), redo: [...history.redo, c] })
  }, [history, apply])
  const redo = useCallback(() => {
    const c = history.redo.at(-1)
    if (!c) return
    apply(c)
    setHistory({ undo: [...history.undo, c], redo: history.redo.slice(0, -1) })
  }, [history, apply])

  return { ink, state, error, add, erase, erased, undo, redo, canUndo: history.undo.length > 0, canRedo: history.redo.length > 0, retry: flush }
}
export type InkBook = ReturnType<typeof useInk>
