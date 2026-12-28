/* Travaux à remettre: what a teacher publishes (/api/remises) and what a student hands in (/api/etudiant/travaux). */
import { checkSpace, fileUrl, spaceHeaders } from './space'
import { ApiError, csrfToken } from '@/lib/api'

export type FileKind = 'pdf' | 'excel' | 'image' | 'texte'
export const KIND_LABEL: Record<FileKind, string> = { pdf: 'PDF', excel: 'Excel', image: 'Image', texte: 'Texte' }
export interface SentFile { file: string; name: string; size: number }

/* ---------- the student */
export interface Work {
  id: string; enrolment: number; teacher: string; kind: 'devoir' | 'lab'; title: string; course: string; session: string
  /** local time of the server, '2026-10-25T23:59' */
  due: string
  instructions: string; statement: boolean; open: boolean; reason: string; overdue: boolean
  formats: { kind: FileKind; label: string; ext: string[] }[]; accept: string[]
  /** the teammate who handed in for this student */
  handed_by: string
  depot: { at: string; late: boolean; team: string[]; missing: string[]; files: SentFile[] } | null
}
export interface PhoneLink { path: string; url: string; qr: string; warning: string; minutes: number }

/* ---------- the teacher */
export interface Target { key: string; plan: string; group: string; due: string; statement: boolean }
export interface RemiseStudent {
  id: number; name: string; group: string; at: string; late: boolean; missing: string[]; team: string[]; files: SentFile[]
  /** the teammate whose copy names this student */
  with: string
  reopened: boolean; locked: boolean
}
export interface Remise {
  id: string; kind: 'devoir' | 'lab'; title: string; course: string; session: string; folder: string; lab: string; variant: string
  formats: FileKind[]; late: boolean; opens: string; instructions: string; points: number; statement: 'auto' | 'file' | 'none'
  created_at: string; targets: Target[]; due: string; job: string
  n_students: number; n_in: number; n_copies: number; n_late: number; n_incomplete: number; n_to_read: number; n_confirmed: number
  students?: RemiseStudent[]
}
export interface RemiseChoices {
  classes: { key: string; course: string; plan: string; group: string; session: string; title: string }[]
  homeworks: { course: string; folder: string; session: string; date: string; title: string }[]
  /** due: by group (« plan|group »), from the échéancier */
  labs: { id: string; course: string; title: string; number: number | null; variant: string; files: FileKind[]; due: Record<string, { due: string; variant: string }> }[]
}
export interface RemiseForm {
  kind: 'devoir' | 'lab'; course: string; session: string; folder: string; lab: string; variant: string; title: string; instructions: string
  targets: { key: string; due: string }[]; formats: FileKind[]; late: boolean; opens: string; points: number | string; statement: 'auto' | 'file' | 'none'
}

async function call<T>(method: string, url: string, body?: unknown | FormData, student = false): Promise<T> {
  const form = body instanceof FormData
  const headers: Record<string, string> = student ? {} : spaceHeaders()
  if (body !== undefined && !form) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') headers['X-CSRF-Token'] = csrfToken()
  const r = await fetch(url, { method, credentials: 'same-origin', headers, body: form ? body : body !== undefined ? JSON.stringify(body) : undefined })
  if (!student) checkSpace(r)
  let data = null
  try { data = await r.json() } catch { data = null }
  if (r.status === 401) window.dispatchEvent(new Event('examgen:signed-out'))
  if (r.status === 413 && !data) throw new ApiError('Vos fichiers sont trop gros pour un seul envoi (25 Mo). Déposez-les un à la fois.', 413, data)
  if (!r.ok) throw new ApiError(typeof data?.detail === 'string' ? data.detail : `Erreur ${r.status}`, r.status, data)
  return data as T
}

const base = '/api/remises'
const pack = (p: RemiseForm, file: File | null) => {
  const fd = new FormData()
  fd.append('payload', JSON.stringify(p))
  if (file) fd.append('file', file)
  return fd
}
export const remises = {
  list: () => call<{ items: Remise[] }>('GET', base).then((r) => r.items),
  choices: () => call<RemiseChoices>('GET', `${base}/choix`),
  get: (id: string) => call<Remise>('GET', `${base}/${id}`),
  publish: (p: RemiseForm, file: File | null) => call<Remise>('POST', base, pack(p, file)),
  edit: (id: string, p: RemiseForm, file: File | null) => call<Remise>('PUT', `${base}/${id}`, pack(p, file)),
  remove: (id: string) => call<{ trash_id: string | null }>('DELETE', `${base}/${id}`),
  /** The correction where the copies already are. */
  correct: (id: string) => call<{ job: string }>('POST', `${base}/${id}/corriger`, {}),
  reopen: (id: string, student: number, reopened: boolean) => call<Remise>('PUT', `${base}/${id}/etudiants/${student}`, { reopened }),
}
export const statementUrl = (id: string, key: string) => fileUrl(`${base}/${id}/enonce.pdf?groupe=${encodeURIComponent(key)}`)
export const sentUrl = (id: string, student: number, file: string) => fileUrl(`${base}/${id}/etudiants/${student}/${encodeURIComponent(file)}`)

const mine = (w: Pick<Work, 'id' | 'enrolment'>) => `/api/etudiant/travaux/${w.enrolment}/${w.id}`
export const work = {
  list: () => call<{ now: string; items: Work[] }>('GET', '/api/etudiant/travaux', undefined, true),
  get: (w: Work) => call<Work>('GET', mine(w), undefined, true),
  send: (w: Work, files: File[], keep: string[], team: string[]) => {
    const fd = new FormData()
    fd.append('keep', JSON.stringify(keep))
    if (w.kind === 'lab') fd.append('team', JSON.stringify(team))
    for (const f of files) fd.append('files', f)
    return call<Work>('POST', mine(w), fd, true)
  },
  phone: (w: Work) => call<PhoneLink>('POST', `${mine(w)}/telephone`, {}, true),
}
export const workStatementUrl = (w: Work) => `${mine(w)}/enonce.pdf`
export const workFileUrl = (w: Work, file: string) => `${mine(w)}/fichiers/${encodeURIComponent(file)}`

/** « dim. 25 octobre à 23 h 59 » */
export function dueText(iso: string) {
  const d = new Date(iso)
  const time = `${d.getHours()} h${d.getMinutes() ? ` ${String(d.getMinutes()).padStart(2, '0')}` : ''}`
  return `${d.toLocaleDateString('fr-CA', { weekday: 'short', day: 'numeric', month: 'long' })} à ${time}`
}
export const sizeText = (n: number) => (n >= 1e6 ? `${(n / 1e6).toLocaleString('fr-CA', { maximumFractionDigits: 1 })} Mo` : `${Math.max(1, Math.round(n / 1000))} ko`)

/** The student is already on their phone or tablet: its camera opens at once, no QR code needed. */
export function onPhone(): boolean {
  const ua = navigator as Navigator & { userAgentData?: { mobile?: boolean } }
  return !!ua.userAgentData?.mobile || /iPhone|iPod|Android.*Mobile/i.test(navigator.userAgent) || window.matchMedia('(hover: none) and (pointer: coarse)').matches
}

/** A photo as the phone page sends it: at most 2200 px, in JPG (also turns a HEIC into a JPG where the browser reads it). */
export function shrinkPhoto(f: File): Promise<File> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(f), img = new Image()
    const end = (out: File) => { URL.revokeObjectURL(url); resolve(out) }
    img.onload = () => {
      const k = Math.min(1, 2200 / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement('canvas')
      c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k)
      c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height)
      c.toBlob((b) => end(b ? new File([b], f.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg' }) : f), 'image/jpeg', 0.85)
    }
    img.onerror = () => end(f)
    img.src = url
  })
}
