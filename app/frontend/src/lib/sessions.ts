import { useEffect, useSyncExternalStore } from 'react'
import { useSearchParams } from 'react-router-dom'
import { spaceKey } from './space'
import { sessionCode } from './utils'

/* ---------- session codes: H26 < E26 < A26 */

const SEASONS: Record<string, [name: string, order: number]> = { H: ['Hiver', 0], E: ['Été', 1], A: ['Automne', 2] }
const parse = (code: string) => /^([A-Z])(\d{2})$/.exec(code)

/** "A26" -> "Automne 2026" */
export function sessionName(code: string) {
  const m = parse(code)
  return m && SEASONS[m[1]] ? `${SEASONS[m[1]][0]} 20${m[2]}` : code
}
/** "A26" -> "Automne 2026 (A26)" */
export const sessionLabel = (code: string) => (sessionName(code) === code ? code : `${sessionName(code)} (${code})`)
export const sessionOrder = (code: string) => { const m = parse(code); return m ? Number(m[2]) * 10 + (SEASONS[m[1]]?.[1] ?? 0) : -1 }
/** The latest session first; what has no session comes last. */
export const bySession = (a: string, b: string) => sessionOrder(b) - sessionOrder(a) || a.localeCompare(b)

/** The sessions to offer for new work: from a year ago to the next year, plus those given. */
export function sessionChoices(...known: string[]): string[] {
  const y = new Date().getFullYear()
  const near = [y - 1, y, y + 1].flatMap((n) => Object.keys(SEASONS).map((s) => `${s}${String(n % 100).padStart(2, '0')}`))
  return [...new Set([...near, ...known.filter(Boolean)])].sort(bySession)
}
export const thisSession = () => sessionCode(new Date())

/* ---------- items filed by session, then by course */

export interface Placed { course?: string | null; session?: string | null }
export interface SessionGroup<T> { session: string; n: number; courses: { course: string; items: T[] }[] }

/** Sessions from the latest to the oldest, courses in alphabetical order; the order of the items is kept. */
export function groupByPlace<T extends Placed>(items: T[]): SessionGroup<T>[] {
  const sessions = new Map<string, Map<string, T[]>>()
  for (const it of items) {
    const courses = sessions.get(it.session || '') ?? new Map<string, T[]>()
    sessions.set(it.session || '', courses)
    courses.set(it.course || '', [...(courses.get(it.course || '') ?? []), it])
  }
  return [...sessions].sort(([a], [b]) => bySession(a, b)).map(([session, courses]) => ({
    session, n: [...courses.values()].reduce((a, c) => a + c.length, 0),
    courses: [...courses].sort(([a], [b]) => (a ? 0 : 1) - (b ? 0 : 1) || a.localeCompare(b)).map(([course, list]) => ({ course, items: list })),
  }))
}

/* ---------- the session and the course shown, the same on every page ('' = all) */

export interface Scope { session: string; course: string }
const KEY = spaceKey('coursegen:scope')
const ALL: Scope = { session: '', course: '' }
const listeners = new Set<() => void>()
let scope: Scope = (() => {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) || 'null') as Partial<Scope> | null
    return { session: String(s?.session ?? ''), course: String(s?.course ?? '') }
  } catch { return ALL }
})()

export const currentScope = () => scope
export function setScope(patch: Partial<Scope>) {
  const next = { ...scope, ...patch }
  if (next.session === scope.session && next.course === scope.course) return
  scope = next
  try {
    localStorage.setItem(KEY, JSON.stringify(scope))
    // the pages that work on one course (Labo, Quiz, Examen…) open on it too
    if (patch.course) localStorage.setItem(spaceKey('coursegen:course'), patch.course)
  } catch { /* private mode: kept until the page is loaded again */ }
  listeners.forEach((f) => f())
}
const subscribe = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f) } }

export const inScope = (x: Placed, s: Scope = scope) => (!s.session || x.session === s.session) && (!s.course || x.course === s.course)

/** The latest session first, then by course. */
export const byPlace = (a: Placed, b: Placed) => bySession(a.session ?? '', b.session ?? '') || (a.course ?? '').localeCompare(b.course ?? '')
/** What to preselect: the first of what matches the session and course shown, else the first of all. */
export const pickInScope = <T extends Placed>(items: T[]): T | undefined => { const l = [...items].sort(byPlace); return l.find((x) => inScope(x)) ?? l[0] }

/** The session and course chosen. A link can choose them (`?session=A26&course=203-SN3-RE`): they are then taken
 *  out of the address, so that coming back to the page later does not undo a newer choice. */
export function useScope(): Scope {
  const [params, setParams] = useSearchParams()
  const session = params.get('session'), course = params.get('course')
  const value = useSyncExternalStore(subscribe, currentScope)
  const asked = session !== null || course !== null
  useEffect(() => {
    if (!asked) return
    setScope({ session: session ?? '', course: course ?? '' })
    setParams((p) => { const n = new URLSearchParams(p); n.delete('session'); n.delete('course'); return n }, { replace: true })
  }, [asked]) // eslint-disable-line react-hooks/exhaustive-deps
  return value
}
