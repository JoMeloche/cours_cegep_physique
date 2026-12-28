/* Correction assistée (local AI through Ollama): types and calls. Kept apart from api.ts. */
import { checkSpace, fileUrl, spaceHeaders } from './space'
import { ApiError, csrfToken } from '@/lib/api'

export interface CorrectionSettings { url: string; vision_model: string; text_model: string; tolerance_pct: number; min_confidence: number }
export interface CorrectionStatus extends CorrectionSettings {
  enabled: boolean; locked: boolean; reachable: boolean; models: string[]; missing: string[]; error?: string
  training: { folder: string; exam_reads: number; lab_feedback: number }
}
export interface CorrectionSources {
  exams: { course: string; session: string; folder: string; makeup: boolean; date?: string; n_versions?: number | null; modified?: string }[]
  /** one entry per « travail à remettre » with a grid (variant '' = a lab without variants) */
  labs: { id: string; course: string; title: string; number: number | null; variant: string; own_grid: boolean; files: string[]; grid_total: number; n_criteria: number }[]
}
/** Where a comment sits on the copy: a page image (1-based) and a spot on it (fractions, 0 = top/left), or a cell of a sheet. */
export interface Anchor { page?: number; x?: number; y?: number; file?: string; sheet?: string; cell?: string }
/** An Excel or CSV file of a copy, as the viewer shows it. */
/** Where a drawing sits on a sheet: the cell (0-based) where it starts, plus an offset in EMU (9525 per pixel). */
export interface CellPos { col: number; row: number; col_off: number; row_off: number }
export interface ChartSeries {
  name: string; x: (number | string)[]; y: (number | null)[]; color: string; error_bars: boolean
  trend: { type: string; label: string; order: number; show_eq: boolean; show_r2: boolean } | null
}
export interface ChartData { type: string; type_label: string; horizontal: boolean; title: string; x_title: string; y_title: string; series: ChartSeries[] }
/** A chart, a text box or a picture drawn over the cells of a sheet. */
export interface SheetDrawing {
  kind: 'chart' | 'text' | 'image'; from: CellPos; to?: CellPos; size?: { w: number; h: number }
  chart?: ChartData; text?: string; fill?: string; src?: string
}
export interface SheetGrid {
  sheets: { name: string; rows: string[][]; formulas: Record<string, string>; n_rows: number; n_cols: number; truncated: boolean; drawings?: SheetDrawing[] }[]
  charts: string[]
}
const MAKEUP_BASE = 100
export const isMakeup = (v?: number) => (v ?? 0) > MAKEUP_BASE
/** « Version 2 », « Reprise », « Reprise 2 »: as printed on the copy. */
export const versionName = (v: number, short = false) => !isMakeup(v) ? (short ? `v${v}` : `Version ${v}`)
  : `Reprise${v - MAKEUP_BASE > 1 ? ` ${v - MAKEUP_BASE}` : ''}`
export type CopyStatus = 'pending' | 'queued' | 'running' | 'done' | 'error'
/** A step of the démarche: earns partial points when the final answer is wrong. */
export interface Step { text: string; points: number | string }
/** The AI's (or the teacher's) judgment of one step on a copy. */
export interface StepJudgment { question: number; part: string; step: number; found: boolean; confidence: number; page?: number | null }
export interface GradedStep { index: number; text: string; points: number; found: boolean; judged: boolean; confidence: number }
export interface Read { question: number; part: string; value: string; unit: string; choice: string; confidence: number; page?: number | null }
export interface GradedPart {
  key: string; label: string; expected: number | string | null; unit: string; sigfigs: number
  student_raw: string; student_unit: string; student_value: number | null; confidence: number; correct: boolean
  points_max: number; points_auto: number; points: number; overridden: boolean; flagged: boolean; notes: string[]; page?: number | null; y?: number | null
  steps?: GradedStep[]; points_partial?: number; default_steps?: boolean
  /** false: automatic points are off and the teacher has not graded this part yet */
  graded?: boolean; points_proposed?: number
  /** what is said to the student: the teacher's text, else the AI's */
  comment?: string; comment_auto?: string
}
/** A voice comment (MP3); the key of Copy.audio says which comment it belongs to (« 2/a », « 3 », « n:<id> », « general »). */
export interface Voice { file: string; seconds: number }
/** A comment typed or recorded anywhere on the copy. */
export interface FreeNote { id: string; text: string; anchor: Anchor | null }
/** A line drawn on a page: p = x, y, x, y… as fractions of the page; w = a fraction of its width. */
export interface Stroke { id: string; t: 'pen' | 'marker'; c: string; w: number; p: number[] }
export type InkOp = { page: number; add: Stroke } | { page: number; remove: string }
export interface GradedQuestion { number: number; question_id: string; title: string; type: string; points: number; score: number; parts: GradedPart[] }
export interface GradedCriterion {
  index: number; criterion: string; description: string; points_max: number; points_auto: number; points: number
  comment: string; comment_auto: string; confidence: number; flagged: boolean; overridden: boolean; anchor?: Anchor | null
  /** false: the « note de l'IA » is off and the teacher has not given this criterion's points yet */
  graded?: boolean
}
export interface CopyResult { total: number; max: number; flags: number; ai_points?: boolean; to_grade?: number; missing_files?: string[]; questions?: GradedQuestion[]; criteria?: GradedCriterion[] }
export interface Copy {
  id: string; files: string[]; student: string; status: CopyStatus; error?: string; confirmed: boolean
  /** 101, 102… for the versions of the reprise (see versionName) */
  version?: number; version_source?: string; read_version?: number; reads?: Read[]; demarche?: StepJudgment[]; overrides?: Record<string, unknown>
  pages?: string[]; result?: CopyResult; summary?: string; model?: string
  /** comments the teacher placed on the copy (key: criterion index, or « 2/a » for an exam part) */
  anchors?: Record<string, Anchor>
  /** a copy handed in by a team: each member gets its points */
  members?: string[]; student_from?: string
  /** pages (1-based) the AI could not read (it repeated itself without end): the teacher reads them */
  unread_pages?: number[]
  /** a late copy: when it was added to the correction */
  added_at?: string
  /** handed in by the student from their account */
  deposit?: { student_id: number; name: string; at: string; late: boolean; missing: string[] }
  notes?: FreeNote[]; comments?: Record<string, string>; audio?: Record<string, Voice>
}
export interface JobSummary {
  id: string; kind: 'exam' | 'lab'; title: string; course: string; session: string; folder: string; lab: string; variant?: string
  /** graded with a barème typed by the teacher: its course and session are the teacher's choice */
  typed_key?: boolean
  /** the reprise of a produced exam only */
  makeup?: boolean
  created_at: string; updated_at?: string; status: string; error?: string; running: boolean
  n_copies: number; n_done: number; n_confirmed: number; n_flags: number; n_errors: number
  /** copies waiting for a reading (just handed in by students, for instance) */
  n_pending: number
  /** the copies come from the students' accounts (« Travaux à remettre ») */
  remise?: string | null
}
export interface PhoneCopy { file: string; name: string; pages: number; received_at: string }
export interface PhoneSession {
  id: string; kind: 'exam' | 'lab'; title: string; expires_at: string; active: boolean; copies: PhoneCopy[]
  url?: string; qr?: string; warning?: string
}
export interface KeyPart { key: string; label: string; value: number | null; unit: string; points: number; sigfigs: number; steps?: Step[]; default_steps?: boolean }
export interface KeyQuestion { number: number; question_id: string; title: string; type: string; points: number; parts: KeyPart[]; answer: string }
/** Barème typed by the teacher, for an exam the app did not generate. */
export interface TypedPart { key?: string; label: string; value: number | string | null; unit: string; points: number | string; criteria: string; steps?: Step[] }
export interface TypedQuestion { title: string; type: 'developpement' | 'conceptuel'; points: number | string; answer: string; n_choices: number; parts: TypedPart[]; context?: string }
/** A default barème drafted from the exam's own file (questionnaire, corrigé). */
export interface BaremeDraft { key: TypedKey; notes: string[]; pages: number; figures: number; source: 'ia' | 'texte' }
export interface TypedKey { questions: TypedQuestion[] }
export interface Job extends JobSummary {
  key?: TypedKey
  /** points given automatically (false: reads, key and comments only; the teacher gives every point) */
  ai_points?: boolean
  copies: Copy[]; versions?: Record<string, KeyQuestion[]>; grid?: { criterion: string; points: number; description?: string }[]
  lab_title?: string; variant_name?: string; expected_files?: string[]; key_error?: string
  /** the last due date of the « travail à remettre » */
  remise_due?: string
}

async function call<T>(method: string, url: string, body?: unknown | FormData): Promise<T> {
  const form = body instanceof FormData
  const headers: Record<string, string> = spaceHeaders()
  if (body !== undefined && !form) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') headers['X-CSRF-Token'] = csrfToken()
  const r = await fetch(url, { method, credentials: 'same-origin', headers, body: form ? body : body !== undefined ? JSON.stringify(body) : undefined })
  checkSpace(r)
  let data = null
  try { data = await r.json() } catch { data = null }
  if (!r.ok) throw new ApiError(typeof data?.detail === 'string' ? data.detail : `Erreur ${r.status}`, r.status, data)
  return data as T
}

const base = '/api/correction'
/** Install guide and computer requirements. */
export const DOCS_URL = 'https://github.com/JoMeloche/cours_cegep_physique/blob/main/docs/correction_ia.md'
export const correction = {
  status: (probe = true) => call<CorrectionStatus>('GET', `${base}/status${probe ? '' : '?probe=false'}`),
  test: (url: string) => call<{ ok: boolean; models: string[]; error?: string; url?: string }>('POST', `${base}/test`, { url }),
  sources: () => call<CorrectionSources>('GET', `${base}/sources`),
  jobs: () => call<JobSummary[]>('GET', `${base}/jobs`),
  job: (id: string) => call<Job>('GET', `${base}/jobs/${id}`),
  create: (p: { kind: 'exam' | 'lab'; course?: string; folder?: string; lab?: string; variant?: string; session?: string; files: File[]; phone?: string; title?: string; key?: TypedKey; ai_points?: boolean; makeup?: boolean }) => {
    const fd = new FormData()
    fd.append('kind', p.kind)
    if (p.makeup) fd.append('makeup', 'true')
    for (const k of ['course', 'session', 'folder', 'lab', 'variant', 'phone', 'title'] as const) if (p[k]) fd.append(k, p[k]!)
    if (p.key) fd.append('key', JSON.stringify(p.key))
    if (p.ai_points === false) fd.append('ai_points', 'false')
    for (const f of p.files) fd.append('files', f)
    return call<Job>('POST', `${base}/jobs`, fd)
  },
  /** Late copies: they join this correction; known = names left out because they already have a copy in it. */
  addCopies: (id: string, files: File[], phone?: string) => {
    const fd = new FormData()
    fd.append('job', id)
    if (phone) fd.append('phone', phone)
    for (const f of files) fd.append('files', f)
    return call<Job & { added: { ids: string[]; known: string[]; n_known: number } }>('POST', `${base}/jobs`, fd)
  },
  run: (id: string, copies?: string[]) => call<Job>('POST', `${base}/jobs/${id}/run`, { copies: copies ?? [] }),
  /** Open copies without the AI: pages only, the teacher gives every point. */
  runManual: (id: string, copies?: string[]) => call<Job>('POST', `${base}/jobs/${id}/run`, { copies: copies ?? [], manual: true }),
  review: (id: string, copy: string, p: Record<string, unknown>) => call<Copy>('PUT', `${base}/jobs/${id}/copies/${copy}`, p),
  /** Starts reading the exam's file(s) in the background; poll draftStatus with the job id. */
  draftKey: (files: File[]) => {
    const fd = new FormData()
    for (const f of files) fd.append('files', f)
    return call<{ job: string }>('POST', `${base}/bareme/draft`, fd)
  },
  draftStatus: (job: string) => call<{ status: 'running' | 'done' | 'error'; elapsed?: number; result?: BaremeDraft; error?: string }>('GET', `${base}/bareme/draft/${job}`),
  setKey: (id: string, key: TypedKey, title?: string) => call<Job>('PUT', `${base}/jobs/${id}/key`, { key, title }),
  phoneStart: (p: { kind: 'exam' | 'lab'; course?: string; folder?: string; lab?: string; variant?: string; replace?: string; typed_key?: boolean; title?: string; makeup?: boolean }) =>
    call<PhoneSession & { url: string; qr: string; warning: string }>('POST', `${base}/phone`, p),
  phoneStatus: (id: string) => call<PhoneSession>('GET', `${base}/phone/${id}`),
  phoneRemove: (id: string, file: string) => call<PhoneSession>('DELETE', `${base}/phone/${id}/copies/${encodeURIComponent(file)}`),
  phoneClose: (id: string) => call<{ closed: boolean }>('DELETE', `${base}/phone/${id}`),
  options: (id: string, p: { ai_points: boolean }) => call<Job>('PUT', `${base}/jobs/${id}/options`, p),
  place: (id: string, p: { course: string; session: string }) => call<Job>('PUT', `${base}/jobs/${id}/place`, p),
  sheet: (id: string, file: string) => call<SheetGrid>('GET', `${base}/jobs/${id}/sheets/${encodeURIComponent(file)}`),
  ink: (id: string, copy: string) => call<{ pages: Record<string, Stroke[]> }>('GET', `${base}/jobs/${id}/copies/${copy}/ink`),
  saveInk: (id: string, copy: string, ops: InkOp[]) => call<{ strokes: number }>('POST', `${base}/jobs/${id}/copies/${copy}/ink`, { ops }),
  /** Puts a recording on a comment; anchor: where a new comment « n:<id> » goes. */
  saveVoice: (id: string, copy: string, p: { key: string; mp3: Blob; seconds: number; anchor?: Anchor | null }) => {
    const fd = new FormData()
    fd.append('key', p.key)
    fd.append('seconds', String(p.seconds))
    if (p.anchor) fd.append('anchor', JSON.stringify(p.anchor))
    fd.append('file', p.mp3, 'commentaire.mp3')
    return call<Copy>('POST', `${base}/jobs/${id}/copies/${copy}/audio`, fd)
  },
  removeVoice: (id: string, copy: string, key: string) => call<Copy>('DELETE', `${base}/jobs/${id}/copies/${copy}/audio?key=${encodeURIComponent(key)}`),
  /** The AI comments the parts that lost points, in the background; poll commentStatus. */
  aiComments: (id: string, copy: string) => call<{ job: string }>('POST', `${base}/jobs/${id}/copies/${copy}/comments`),
  commentStatus: (job: string) => call<{ status: 'running' | 'done' | 'error'; result?: Copy; error?: string }>('GET', `${base}/bareme/draft/${job}`),
  remove: (id: string) => call<{ deleted: boolean; trash_id?: string | null }>('DELETE', `${base}/jobs/${id}`),
}
export const pageUrl = (job: string, name: string) => fileUrl(`${base}/jobs/${job}/pages/${encodeURIComponent(name)}`)
export const phoneFileUrl = (id: string, file: string) => fileUrl(`${base}/phone/${id}/files/${encodeURIComponent(file)}`)
export const gradesUrl = (job: string) => fileUrl(`${base}/jobs/${job}/grades.csv`)
export const correctedUrl = (job: string, copy: string) => fileUrl(`${base}/jobs/${job}/copies/${copy}/corrected.pdf`)
/** The corrected copy with its voice comments beside it. */
export const correctedWithVoiceUrl = (job: string, copy: string) => fileUrl(`${base}/jobs/${job}/copies/${copy}/corrected.zip`)
export const voiceUrl = (job: string, file: string) => fileUrl(`${base}/jobs/${job}/audio/${encodeURIComponent(file)}`)
export const correctedZipUrl = (job: string, confirmed: boolean) => fileUrl(`${base}/jobs/${job}/corrected.zip${confirmed ? '?confirmed=true' : ''}`)
