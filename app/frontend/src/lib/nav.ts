import { useEffect, useState } from 'react'
import { api, type Course } from './api'
import { spaceKey } from './space'

/* ---------- where the teacher was: each menu entry and each tab reopens the last page seen there */

const PAGES_KEY = spaceKey('coursegen:last-pages')

function readPages(): Record<string, string> {
  try { return JSON.parse(localStorage.getItem(PAGES_KEY) || '{}') || {} } catch { return {} }
}

/** Remembers `url` (path + query) as the last page seen under each of `keys` (a section, a tab). */
export function rememberPage(keys: string[], url: string) {
  const pages = readPages()
  if (keys.every((k) => pages[k] === url)) return
  for (const k of keys) pages[k] = url
  try { localStorage.setItem(PAGES_KEY, JSON.stringify(pages)) } catch { /* private mode: forget on reload */ }
}

/** The last page seen under `key`, or `fallback` the first time. */
export function lastPage(key: string, fallback: string): string {
  return readPages()[key] || fallback
}

/* ---------- which course to open: the one chosen last, else one taught this session */

const COURSE_KEY = spaceKey('coursegen:course')

export function rememberedCourse(): string {
  try { return localStorage.getItem(COURSE_KEY) || '' } catch { return '' }
}

/** Keeps the course chosen on a page, so the next page opens on it too. */
export function useRememberCourse(course: string) {
  useEffect(() => {
    if (course) try { localStorage.setItem(COURSE_KEY, course) } catch { /* private mode */ }
  }, [course])
}

let current: Promise<string[]> | null = null

/** The courses that have a schedule (échéancier) in the session under way, or in the next one when between sessions. */
export function sessionCourses(): Promise<string[]> {
  current ??= Promise.all([api.calendars(), api.plans()]).then(([cals, plans]) => {
    const today = new Date().toISOString().slice(0, 10)
    const ok = cals.filter((c) => !c.error && c.start)
    // Under way today; else the latest one already started (the session just ended, before the next one is ready).
    const now = ok.filter((c) => c.start! <= today && (!c.end || today <= c.end))
    const latest = [...ok].sort((a, b) => (b.start! < a.start! ? -1 : 1))
    const upcoming = latest.filter((c) => c.start! > today).at(-1)
    const chosen = now.length ? now : upcoming ? [upcoming] : latest.slice(0, 1)
    const codes = new Set(chosen.map((c) => c.code))
    return [...new Set(plans.filter((p) => !p.error && p.calendar && codes.has(p.calendar)).map((p) => p.course))]
  }).catch(() => { current = null; return [] })
  return current
}

/** Which course a page opens on: the one in the address, else the last one chosen, else one taught this session
 *  (with questions first), else any course with questions. Never a hard-coded course. */
export async function pickCourse(courses: (Course | string)[], asked?: string | null): Promise<string> {
  const list = courses.map((c) => (typeof c === 'string' ? { code: c, topics: [1] } : c))
  const has = (code?: string | null) => !!code && list.some((c) => c.code === code)
  if (has(asked)) return asked!
  const last = rememberedCourse()
  if (has(last)) return last
  const now = await sessionCourses()
  const ofSession = list.filter((c) => now.includes(c.code))
  return (ofSession.find((c) => c.topics.length) ?? ofSession[0] ?? list.find((c) => c.topics.length) ?? list[0])?.code ?? ''
}

/** Like useState, but kept in the browser so the filters of a page are the same when the teacher comes back. */
export function useStoredState<T>(key: string, init: T): [T, (v: T) => void] {
  const full = 'coursegen:' + key
  const [v, setV] = useState<T>(() => {
    try { const s = localStorage.getItem(full); return s === null ? init : JSON.parse(s) as T } catch { return init }
  })
  const set = (n: T) => {
    setV(n)
    try { localStorage.setItem(full, JSON.stringify(n)) } catch { /* private mode */ }
  }
  return [v, set]
}
