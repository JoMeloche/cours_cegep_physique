/* Résultats et statistiques: the marks of corrected exams and labs, and the dashboard. Kept apart from api.ts. */
import { checkSpace, fileUrl, spaceHeaders } from './space'
import { ApiError, csrfToken } from '@/lib/api'

export type Kind = 'exam' | 'lab'
export interface Describe { n: number; mean?: number; median?: number; sd?: number; min?: number; max?: number; q1?: number; q3?: number; pass_rate?: number }
export interface SetSummary {
  id: string; kind: Kind; course: string; folder: string; makeup: boolean; lab: string; variant?: string; session: string
  exam_number?: number | string | null; date?: string; title: string; professors: string[]; created_at: string; updated_at?: string
  n_students: number; n_graded: number; n_from_correction: number; mean: number | null
  /** shown to the students of the course who have an account, with their corrected copy or not */
  published: boolean; published_copies: boolean
}
export interface Column { key: string; short: string; label: string; points: number; number?: number; part?: string }
export interface StudentRow {
  id: string; name: string; da?: string; group: string; teacher: string; version?: number | null; absent: boolean
  scores: Record<string, number>; source: string; job?: string; synced?: string
}
export interface KeyQuestion { number: number; question_id: string; title: string; type: string; topic: string; points: number; parts: { key: string; label: string; points: number }[] }
export interface ResultSet extends SetSummary {
  columns: Column[]; students: StudentRow[]; groups: { code: string; teacher: string }[]; teachers: string[]
  versions?: Record<string, KeyQuestion[]>; criteria?: { index: number; criterion: string; points: number }[]
  results: Record<string, { total: number; max: number; pct: number } | null>
  /** web app only: how many accepted students of the course have a row surely theirs, and who does not */
  audience?: { accepted: number; linked: number; unlinked: string[] }
}
export interface Sources {
  exams: { course: string; folder: string; makeup: boolean; date?: string; session: string; label: string; n_versions?: number | null; professors: string[] }[]
  /** one entry per « travail à remettre » with a grid (variant '' = a lab without variants) */
  labs: { id: string; course: string; title: string; number: number | null; variant: string; grid_total: number }[]
  session: string; teachers: string[]
}
export interface Row extends Describe { key: string; label: string; course?: string; session?: string; teacher?: string }
export interface Evaluation extends Describe {
  id: string; title: string; course: string; session: string; kind: Kind; date?: string; makeup?: boolean; max: number
  versions: ({ version: number | null } & Describe)[]; version_spread: number | null; alpha: number | null
}
export interface QuestionStat extends Describe {
  question_id: string; title: string; topic: string; type: string; points: number; discrimination: number | null
  used_in: string[]; parts: ({ key: string; label: string; max: number } & Describe)[]
}
export interface Stats {
  pass_pct: number
  options: { courses: string[]; sessions: string[]; teachers: string[]; groups: string[]; sets: { id: string; title: string; course: string; session: string; kind: Kind }[] }
  filters: Record<string, string>
  summary: Describe & { n_sets: number; n_students: number; n_questions: number }
  histogram: { from: number; to: number; n: number }[]
  by_teacher: Row[]; by_session: Row[]; by_course: Row[]; by_group: Row[]; by_kind: Row[]
  evaluations: Evaluation[]; questions: QuestionStat[]; topics: (Row & { n_questions: number })[]; types: Row[]
  criteria: ({ lab: string; set_title: string; criterion: string; max: number } & Describe)[]
  trends: { course: string; points: ({ session: string } & Describe)[] }[]
  at_risk: { name: string; course: string; session: string; group: string; teacher: string; mean: number; n: number; evals: { title: string; pct: number }[] }[]
}

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = spaceHeaders()
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') headers['X-CSRF-Token'] = csrfToken()
  const r = await fetch(url, { method, credentials: 'same-origin', headers, body: body !== undefined ? JSON.stringify(body) : undefined })
  checkSpace(r)
  let data = null
  try { data = await r.json() } catch { data = null }
  if (!r.ok) throw new ApiError(typeof data?.detail === 'string' ? data.detail : `Erreur ${r.status}`, r.status, data)
  return data as T
}

const base = '/api/resultats'
export const results = {
  sources: () => call<Sources>('GET', `${base}/sources`),
  sets: () => call<SetSummary[]>('GET', `${base}/sets`),
  get: (id: string) => call<ResultSet>('GET', `${base}/sets/${id}`),
  create: (p: { kind: Kind; course?: string; folder?: string; makeup?: boolean; lab?: string; variant?: string; session?: string; professors?: string[] }) =>
    call<ResultSet>('POST', `${base}/sets`, p),
  save: (id: string, p: Partial<Pick<ResultSet, 'title' | 'professors' | 'groups' | 'students'>>) => call<ResultSet>('PUT', `${base}/sets/${id}`, p),
  publish: (id: string, published: boolean, copies: boolean) => call<ResultSet>('PUT', `${base}/sets/${id}/publication`, { published, copies }),
  importText: (id: string, text: string, replace = false) =>
    call<ResultSet & { imported: number; ignored_columns: string[] }>('POST', `${base}/sets/${id}/import`, { text, replace }),
  remove: (id: string) => call<{ deleted: boolean; trash_id?: string | null }>('DELETE', `${base}/sets/${id}`),
  stats: (f: Record<string, string>) => call<Stats>('GET', `${base}/stats?${new URLSearchParams(Object.entries(f).filter(([, v]) => v))}`),
}
export const notesCsvUrl = (id: string) => fileUrl(`${base}/sets/${id}/notes.csv`)

/** Export for Omnivox / Léa: the mark on which scale, for which group. */
export type OmnivoxScale = 'pct' | 'points' | 'sur20' | 'sur10'
export interface OmnivoxOptions { scale: OmnivoxScale; group: string; decimals: number; absent: string }
export interface OmnivoxPreview {
  rows: { da: string; last: string; first: string; name: string; group: string; note: string; max: number }[]
  missing_da: string[]; groups: string[]
}
const omnivoxQuery = (o: OmnivoxOptions) => new URLSearchParams({ scale: o.scale, group: o.group, decimals: String(o.decimals), absent: o.absent })
export const omnivoxPreview = (id: string, o: OmnivoxOptions) => call<OmnivoxPreview>('GET', `${base}/sets/${id}/omnivox?${omnivoxQuery(o)}`)
export const omnivoxCsvUrl = (id: string, o: OmnivoxOptions) => fileUrl(`${base}/sets/${id}/omnivox.csv?${omnivoxQuery(o)}`)

/** The students of a course this semester, to choose who writes a reprise. */
export interface KnownStudent { name: string; da: string; group: string; in_exam: boolean; absent: boolean; version: number | null; pct: number | null }
export const makeupStudents = (course: string, exam: string | number, date: string) =>
  call<{ session: string; students: KnownStudent[] }>('GET', `${base}/eleves?${new URLSearchParams({ course, exam_number: String(exam), date })}`)

/** 72.456 -> « 72,5 » */
export const fr = (x: number | null | undefined, digits = 1) =>
  x === null || x === undefined || !Number.isFinite(x) ? '—' : x.toLocaleString('fr-CA', { maximumFractionDigits: digits, minimumFractionDigits: 0 })
export const pct = (x: number | null | undefined) => (x === null || x === undefined ? '—' : `${fr(x)} %`)
