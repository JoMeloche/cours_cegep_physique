/* Student accounts: what a student reads (/api/etudiant/…) and what a teacher decides (/api/etudiants). */
import { ApiError, csrfToken } from '@/lib/api'

export type EnrolmentStatus = 'pending' | 'accepted' | 'refused' | 'ended'

/** A class a teacher can accept a student into: a group of an échéancier, or a course without one (plan ''). */
export interface ClassOption {
  key: string; space: number; team: string; course: string; plan: string; group: string; session: string; ends: string; title: string
}
export interface StudentRequest {
  id: number; first_name: string; last_name: string; da: string; email: string; status: EnrolmentStatus
  classes: (Omit<ClassOption, 'team' | 'title'> & { until: string; active: boolean })[]
  created_at: string; decided_at: string | null
  /** does the request agree with the names and numbers already in the teacher's marks? */
  check: { level: 'ok' | 'warning' | 'unknown'; text: string }
}
export interface Roster { students: StudentRequest[]; classes: ClassOption[]; grace_days: number }

export interface StudentClass { index: number; course: string; title: string; group: string; session: string; schedule: boolean; until: string }
export interface MyTeacher { id: number; teacher_id: number; teacher: string; status: EnrolmentStatus; classes: StudentClass[] }
export interface TeacherName { id: number; name: string }
export interface StudentHome {
  student: { first_name: string; last_name: string; da: string; email: string }
  enrolments: MyTeacher[]; teachers: TeacherName[]
}
export interface Mark {
  id: string; kind: 'exam' | 'lab'; title: string; course: string; session: string; date: string; teacher_id: number
  absent: boolean; total: number | null; max: number | null; pct: number | null; copy: boolean
  /** the teacher's voice comments on the corrected copy, when it is published */
  voices: { file: string; seconds: number; title: string; where: string }[]
  questions: { label: string; points: number; max: number; parts: { label: string; points: number; max: number }[] }[]
}
export interface ScheduleRow {
  date: string; end: string | null; date_label: string; week: number; status: 'class' | 'off' | 'cancelled' | 'final'; kind: string
  slot_label: string; hours: number; hours_label: string; start: string | null; room: string; swap_label: string; label: string
  topics: string[]; activity: string; due: string[]; due_labs: string[]; note: string; category: string; color: string | null
  /** the course notes already open; the server says nothing of the others */
  course_notes: StudentNote[]
}
export interface StudentNote { file: string; title: string }
export interface Schedule {
  title: string; intro: string; group: string; session: string; today: string
  categories: { key: string; label: string; color: string }[]; rows: ScheduleRow[]
  /** notes of a séance that has no date this semester */
  undated_notes: StudentNote[]
}

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') headers['X-CSRF-Token'] = csrfToken()
  const r = await fetch(url, { method, credentials: 'same-origin', headers, body: body !== undefined ? JSON.stringify(body) : undefined })
  let data = null
  try { data = await r.json() } catch { data = null }
  if (r.status === 401) window.dispatchEvent(new Event('examgen:signed-out'))
  if (!r.ok) throw new ApiError(typeof data?.detail === 'string' ? data.detail : `Erreur ${r.status}`, r.status, data)
  return data as T
}

export const signupTeachers = () => call<{ teachers: TeacherName[] }>('GET', '/api/auth/teachers').then((r) => r.teachers)

export const rosterApi = {
  list: () => call<Roster>('GET', '/api/etudiants'),
  accept: (id: number, classes: string[]) => call<Roster>('PUT', `/api/etudiants/${id}`, { classes }),
  remove: (id: number) => call<Roster>('DELETE', `/api/etudiants/${id}`),
}

export const studentApi = {
  home: () => call<StudentHome>('GET', '/api/etudiant/accueil'),
  ask: (teacher_id: number) => call<StudentHome>('POST', '/api/etudiant/demandes', { teacher_id }),
  marks: () => call<{ evaluations: Mark[] }>('GET', '/api/etudiant/notes').then((r) => r.evaluations),
  schedule: (enrolment: number, index: number) => call<Schedule>('GET', `/api/etudiant/horaire/${enrolment}/${index}`),
}
export const copyUrl = (setId: string) => `/api/etudiant/notes/${setId}/copie.pdf`
export const noteUrl = (enrolment: number, index: number, file: string) => `/api/etudiant/notes-de-cours/${enrolment}/${index}/${encodeURIComponent(file)}`
export const studentVoiceUrl = (setId: string, file: string) => `/api/etudiant/notes/${setId}/audio/${encodeURIComponent(file)}`
export const icsUrl = (enrolment: number, index: number) => `/api/etudiant/horaire/${enrolment}/${index}/calendrier.ics`

/** '2027-01-17' -> « 17 janvier 2027 » */
export const longDate = (iso: string) => new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString('fr-CA', { day: 'numeric', month: 'long', year: 'numeric' })
