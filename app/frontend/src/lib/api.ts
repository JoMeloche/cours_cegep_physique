export type QType = 'developpement' | 'conceptuel'

/** Status of a topic in the course: devis ministériel (obligatory), au choix, non enseigné; '' = not tagged. */
export type TopicStatus = 'dm' | 'c' | 'ne' | ''
/** A finer grouping inside a topic (« Miroirs courbes » in Optique géométrique); optional on each question. */
export interface Subtopic { name: string; n_dev: number; n_concept: number }
export interface Topic { name: string; label: string; n_dev: number; n_concept: number; status?: TopicStatus; subtopics?: Subtopic[] }
export interface TaughtTopics {
  plan: { course: string; name: string; title: string } | null
  since_last: string[]; so_far: string[]; in_plan: string[]; sources: Record<string, string[]>; exam_found: boolean
}
export interface TopicCheck {
  statuses: Record<string, TopicStatus>; session: string; taught: TaughtTopics; evaluated: Record<string, string[]>
  dm_total: number; dm_remaining: { topic: string; maybe: boolean; taught: boolean; in_plan: boolean }[]
  ne_selected: string[]; is_final: boolean
}
/** An exam of a course: 1, 2, 3, … or the end-of-term exam. */
export type ExamId = number | 'final'
export interface Course { code: string; print_code?: string; title?: string; full_title?: string; group?: string; topics: Topic[]; exams: ExamId[]; exam_titles?: Record<string, string>; homework?: Partial<Record<Material, ExamId[]>> }
/** What a structure of the bank makes: an exam, a homework (devoir) or extra exercises. */
import type { Branding } from './theme'
import { checkSpace, fileUrl, rememberRev, revHeaders, spaceHeaders } from './space'
/** The desktop app connected to the cégep's server: synchronisation both ways and the colleagues' bank. */
export interface RemoteState {
  connected: boolean; url: string; email: string; user: string; auto: boolean; last_sync: string | null; last_error: string
  last_report: { pull?: Record<string, number>; push?: Record<string, number>; colleagues?: { questions: number; colleagues: number } | null } | null
  colleagues: { id: number; name: string }[]
}
/** Importing a teacher's documents with an AI (local, or any AI through a copied prompt). */
export type ImportKind = 'questions' | 'labo' | 'echeancier' | 'plan_de_cours'
export interface ImportInfo { kinds: Record<ImportKind, string>; extensions: string[]; local_ai: boolean; model: string }
/** A change to an imported question's variable in the preview; null keeps the document's value as written. */
export type ImportVarEdit = { type?: 'integer' | 'decimal'; min?: number; max?: number; step?: number; decimals?: number; unit?: string; label?: string } | null
/** By question number, then variable name. */
export type ImportVarEdits = Record<string, Record<string, ImportVarEdit>>
export interface ImportRequest {
  kind: ImportKind; course: string; reply: string; name?: string; calendar?: string
  /** turn the document's values written with a unit into variables (on by default) */
  auto_variables?: boolean
  variables?: ImportVarEdits
  /** redraw the figures in TikZ (on by default) */
  tikz?: boolean
  /** questions that keep the document's images instead of the TikZ drawings */
  images_for?: number[]
  /** the Moodle file the questions come from (its images stay on the server) */
  moodle?: string
}
/** A Moodle question bank read on the server: its categories, and what has no equivalent here. */
export interface MoodleBank {
  token: string; total: number
  categories: { path: string; count: number; types: Record<string, number>; topic: string }[]
  skipped: { type: string; count: number; names: string[] }[]
}
export interface ImportVariable {
  name: string; type: string; min?: number; max?: number; step?: number; decimals?: number; values?: unknown[]
  unit?: string; label?: string; si?: number
  /** the document's value, as written */
  value?: string | null
  /** found in the document by the app (not written by the AI) */
  auto?: boolean
}
export interface ImportQuestionDraft {
  index: number; id?: string; title?: string; type?: QType; topic?: string; problems?: string[]; error?: string
  variables?: ImportVariable[]
  /** variables the teacher kept as written */
  fixed?: { name: string; value: string }[]
  /** the answers' formulas computed with the document's values */
  answers?: { key: string; label: string; value: number; unit: string }[]
  /** the solutionnaire: written (manual, from the document) or auto (from the equations of the answers) */
  solution?: 'manual' | 'auto' | 'answers_only' | 'none'
  /** what the AI made up because the document did not give it (values, ranges, answers, steps…) */
  invented?: string[]
  /** the images drawn in TikZ in this question */
  tikz?: number[]
  /** a drawing did not compile: the document's images are used (tikz_error says why) */
  tikz_failed?: boolean; tikz_error?: string
  /** drawings exist but the teacher chose the images */
  tikz_available?: boolean
  /** compiled once at reading: the preview PDF id, or the TeX error explained */
  preview?: string; compile_error?: string; hint?: string; near?: string; log?: string
  /** what the AI must still correct or complete (no solutionnaire, an equation that fails, a range where an answer is impossible…) */
  issues?: string[]
  /** a question of the bank with the same text */
  duplicate?: string
  payload?: { meta?: { figures?: string[] } }
}
export interface ImportFailure { title: string; error: string; hint?: string; near?: string; index?: number; issues?: string[] }
export interface ImportPreview {
  questions?: ImportQuestionDraft[]
  /** images of the document sent along (null: no document) */
  images?: number | null
  lab?: { name: string; title: string; duration_h: number | null; grid_total: number | null }
  plan?: CoursePlan
  course_info?: Record<string, unknown>
  /** faults of the AI's YAML corrected while reading it */
  repaired?: string[]
  /** the local AI's own corrections, question by question: sent back, made better, still to correct */
  auto_fix?: { sent: number; improved: number; left: number }
}
export type Material = 'examen' | 'devoir' | 'exercices'
export const MATERIAL_LABEL: Record<Material, string> = { examen: 'Examen', devoir: 'Devoir', exercices: 'Exercices supplémentaires' }
export interface CourseInfo { print_code?: string; title?: string; full_title?: string; group?: string; questions_from?: string[] }
export interface Config {
  setup_done: boolean
  school: string
  logo: string
  professors: string[]
  default_professor: string
  courses: Record<string, CourseInfo>
  topics: Record<string, string>
  latex: { engine: string; path: string }
  time_margin: number
  default_versions: number
  naming: { file_pattern: string; solution_suffix: string; exam_label: string; version_label: string }
  sessions: Record<string, number[]>
  cover: { instructions: string; note: string; professor_label: string; professors_label?: string; name_label: string }
  print?: PrintOptions
  adapted?: AdaptOptions
  /** Course folders: "course/session/firstname" (203-NYC-05/A26/Jo) or "teacher/session/course" (before 2.2). */
  folder_layout?: string
}
/** Where generated files go. `editable`: the folder can be changed (desktop app). */
export interface ExportsLocation { path: string; default: string; custom: boolean; layout: string; editable: boolean }
/** Sauvegarde des notes et des corrections. `editable`/`auto`: the backup folder (desktop app). */
export interface BackupArchive { name: string; size: number; date: string; auto: boolean }
export interface BackupStatus {
  folder: string; every_hours: number; keep: number; copies: boolean; editable: boolean; auto: boolean
  evaluations: number; corrections: number; examples: number; last_change: string; up_to_date: boolean
  archives: BackupArchive[]; folder_exists: boolean; error: string
}
export interface BackupInfo { manifest: { created_at: string; copies: boolean; app_version?: string; evaluations: number; corrections: number; examples: number }; evaluations: number; corrections: number; size: number }
export interface RestoreResult { mode: 'merge' | 'replace'; added: { evaluations: number; corrections: number; examples: number }; kept: { evaluations: number; corrections: number }; safety: string }
/** What goes with every exported exam. */
export interface PrintOptions { footer?: boolean; bareme_on_copy?: boolean; answer_key?: boolean; seed_on_solution?: boolean }
/** Adapted copies for students with accommodations (services adaptés). */
export interface AdaptOptions { extra_time: number; font_size: number; sans: boolean; spacing: number; one_per_page: boolean; versions?: number[] }
export interface QuestionSummary {
  id: string; course: string; topic: string; subtopic?: string; name: string; title: string; type: QType; points: number
  time_min: number; difficulty: number; solution_mode: string; n_variables: number; tags: string[]
  last_used: string; times_used: number; needs_review: boolean; excerpt?: string; answer?: string
  shared_by?: string; shared_by_id?: number; read_only?: boolean; my_share?: 'all' | 'users' | null; has_bareme?: boolean
  /** Which bank it belongs to: the integrated starter bank (unchanged), my own, or a colleague's. */
  origin?: BankOrigin
}
export type BankOrigin = 'integrated' | 'mine' | 'colleagues'
/** The banks an exam, a homework or a quiz draws from. `teachers`: colleague ids (empty = every colleague). */
export interface BankSources { integrated: boolean; mine: boolean; colleagues: boolean; teachers: number[] }
export interface BankInfo {
  sources: { key: BankOrigin; label: string; description: string; count: number; available: boolean }[]
  teachers: { id: number; name: string; count: number }[]
}
/** One line of a question's grading scale: a part and its points. */
export interface GradeItem { part: string; points: number; note?: string; steps?: { text: string; points: number | string }[] }
export interface VariableSpec {
  type: 'integer' | 'decimal' | 'sigfig' | 'choice' | 'text'
  min?: number; max?: number; step?: number; decimals?: number; sigfigs?: number; values?: (string | number)[]
  unit?: string; label?: string; si?: number; si_unit?: string; symbol?: string
}
export interface PartSpec { find?: string; equation?: string; expr?: string; unit?: string; label?: string; symbol?: string; root?: string }
export interface QuestionMeta {
  title: string; subtopic?: string; type: QType; points: number; time_min: number; difficulty: number; figures: string[]; tags?: string[]
  variables?: Record<string, VariableSpec>; constraints?: string[]
  solution: { mode: 'manual' | 'auto' | 'answers_only' | 'none'; file?: string; parts?: Record<string, PartSpec> }
  answer?: string; explanation?: string; choices?: string[]; bareme?: GradeItem[]; [k: string]: unknown
}
export interface QuestionFull extends QuestionSummary {
  meta: QuestionMeta; body: string; solution_tex: string; problems: string[]; usage: { date: string; exam: string }[]
}
/** A slot draws from its topics; an entry « Topic/Subtopic » narrows a topic to one of its subtopics. */
export interface ExamSlot { topic?: string; topics?: string[]; count: number; points?: number | null }
export interface ExamSection { title: string; type: QType; points?: number | null; slots: ExamSlot[] }
export interface ExamDef { course: string; number: ExamId; title?: string; duration_min: number; sections: ExamSection[]; saved?: boolean; formula_sheet?: boolean; material?: Material }
export interface Placed {
  slot: string; section: number; question_id: string; points: number; values: Record<string, unknown>
  answer: string; title?: string; time_min?: number; difficulty?: number; type?: QType; topic?: string; subtopic?: string; shared_by?: string
}
export interface Coverage {
  code: string; elements: { id: string; text: string; points: number; pct: number }[]; missing: string[]
  unmapped_points: number; unmapped_topics: string[]; mapped: boolean; is_final?: boolean
}
export interface Plan {
  seed: number; warnings: string[]; session: string; export_dir: string; exam_def: ExamDef
  versions: { number: number; basename: string; placed: Placed[] }[]
  excluded?: number; formula_sheet?: boolean; coverage?: Coverage | null
}
export interface ExamRequest {
  course: string; exam_number: ExamId; date: string; professors: string[]; duration_min: number; n_versions: number
  mode: 'same' | 'different'; seed?: number; locks?: Record<string, string>; exam_def?: ExamDef
  shuffle_conceptual?: boolean; shuffle_choices?: boolean; sources?: BankSources; material?: Material
  swaps?: Record<string, string>
  /** examen de reprise: no question of the regular exam of this session */
  makeup?: boolean
  /** who writes the reprise: the questions each one already had are kept out */
  makeup_students?: { name: string; da: string }[]
  /** one print-ready PDF with the versions alternated, this many copies */
  print_copies?: number; duplex?: boolean
  adapted?: (AdaptOptions & { enabled?: boolean }) | null
  formula_sheet?: boolean | null
}
export type ExportFileKind = 'exam' | 'solution' | 'key' | 'print' | 'adapted'
export interface ExportResult { folder: string; course: string; name: string; files: { name: string; url: string; path: string; kind?: ExportFileKind }[]; warnings: string[]; seed: number }
export interface TestResult { problems: string[]; pdf: string | null; draws: Record<string, string>[]; answers: { key: string; name: string; value: string; unit: string }[][]; log?: string }

export interface ExportItem {
  course: string; name: string; files: string[]; folder: string; modified: string
  date?: string; professor?: string; professors?: string[]; n_versions?: number | null
  /** session code of the exam's date, e.g. A26 */
  session?: string
  pairs?: { exam: string | null; solution: string | null }[]
  /** the files that have a Word version (their LaTeX source was kept) */
  word?: string[]
  seed?: number
  extras?: { name: string; kind: ExportFileKind }[]
  records?: { makeup: boolean; seed: number; request: ExamRequest; generated_at?: string; n_versions?: number | null }[]
}

/* ---------- bank history and trash */
export interface HistoryEntry { version: string; date: string; author: string; reason: string; title: string }
export interface TrashEntry extends HistoryEntry { id: string }
/** Something else deleted (an exam, a document, a correction, notes…), kept in the corbeille for a while. */
export type TrashKind = 'exam' | 'export' | 'calendar' | 'plan' | 'lab' | 'quiz' | 'pdc_template' | 'correction' | 'results' | 'remise' | 'simulation'
export interface TrashItem { id: string; kind: TrashKind; label: string; deleted_at: string; expires_at: string; author: string; size: number; extra: Record<string, unknown> }

/* ---------- plan de cours and competency */
export interface Competency { code: string; statement: string; elements: { id: string; text: string }[] }
export interface Contact { name: string; office?: string; email?: string; phone?: string; availability?: string }
export interface Evaluation { label: string; weight: number; ref?: string; when?: string; note?: string }
export interface CourseOutline {
  course: string; competency: Competency; topic_elements: Record<string, string[]>
  ponderation: string; credits: string; program: string; prerequisites: string; description: string
  contacts: Contact[]; evaluations: Evaluation[]; materials: string; policies: { title: string; text: string }[]
  /** Modèle de plan de cours; empty = the library's default modèle. */
  template?: string
  total_weight?: number; problems?: string[]; saved?: boolean
}
/** A section of a modèle: a block filled from the course, a fixed text, or raw LaTeX. */
export type OutlineBlock = 'contacts' | 'description' | 'competency' | 'evaluations' | 'calendar' | 'materials' | 'policies'
export interface OutlineSection { kind: OutlineBlock | 'text' | 'latex'; title?: string; text?: string; enabled?: boolean; newpage?: boolean }
/** Modèle de plan de cours: what a cégep imposes on every plan de cours (logo, header, layout, mandatory texts). */
export interface OutlineTemplate {
  id: string; builtin?: boolean; name: string; school: string; department: string
  logo: string; logo_height: number; logo_position: 'titre' | 'gauche' | 'entete'
  accent: string; title: string; title_style: 'centre' | 'gauche' | 'bandeau'; info_style: 'ligne' | 'tableau'
  font_size: number; margin: number; header_left: string; header_right: string; footer: string
  intro: string; preamble: string; sections: OutlineSection[]; problems?: string[]
}
export interface OutlineTemplates { templates: OutlineTemplate[]; default: string; placeholders: Record<string, string>; blocks: Record<OutlineBlock, string> }

/** Link to a ZIP of one generated exam's PDFs, or of their Word versions. */
export function exportZipUrl(course: string, name: string, which: 'all' | 'exams' | 'solutions' = 'all', format: 'pdf' | 'docx' = 'pdf') {
  return fileUrl(`/api/exports/${encodeURIComponent(course)}/${encodeURIComponent(name)}.zip?which=${which}${format === 'docx' ? '&format=docx' : ''}`)
}

export function saveBlob(blob: Blob, name: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob); a.download = name; a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000)
}

/** The Word version of a PDF of the API (`….pdf` → `….docx`). The browser downloads it; the desktop app, which cannot,
 * writes it to disk: its path is returned. */
export async function downloadDocx(pdf: string, name?: string): Promise<string | null> {
  const url = pdf.replace(/\.pdf(?=$|\?)/, '.docx') + (name ? `${pdf.includes('?') ? '&' : '?'}name=${encodeURIComponent(name)}` : '')
  const r = await fetch(url, { credentials: 'same-origin', headers: spaceHeaders() })
  checkSpace(r)
  if (!r.ok) throw new ApiError((await r.json().catch(() => null))?.detail ?? `Erreur ${r.status}`, r.status, null)
  const saved = r.headers.get('X-Saved-Path')
  if (saved) return decodeURIComponent(saved)
  const given = /filename\*=UTF-8''([^;]+)/.exec(r.headers.get('Content-Disposition') ?? '')?.[1]
  saveBlob(await r.blob(), given ? decodeURIComponent(given) : 'document.docx')
  return null
}


/* ---------- course plans: semester calendar + weekly schedule + sessions -> dated plan */
export type Weekday = 'lundi' | 'mardi' | 'mercredi' | 'jeudi' | 'vendredi' | 'samedi' | 'dimanche'
export type MeetingKind = 'theorie' | 'labo'
export interface DayOff { date: string; end?: string; label?: string }
export interface DaySwap { date: string; follows: Weekday; label?: string }
export interface SemesterCalendar {
  code: string; title?: string; session?: string; start: string; end: string
  days_off: DayOff[]; swaps: DaySwap[]; final_exams?: { start: string; end: string } | null
}
export interface CalendarSummary { code: string; title?: string; start?: string; end?: string; session?: string; error?: string }
export interface Meeting { day: Weekday; kind: MeetingKind; start?: string; hours?: number; room?: string }
/** `when`: days from the date of the séance (0: that day, -1: the day before), or 'now'. */
export interface CourseNote { file: string; title: string; when: number | 'now' }
export interface PlanSession {
  kind: MeetingKind | 'final'; topics?: string[]; activity?: string; due?: string[]; exam?: ExamId | null; note?: string
  /** a lab of the bank, "<course>/<name>" */
  lab?: string; lab_number?: number | null
  /** « travail à remettre » variant of the lab, 'aucun', or empty for the lab's default */
  remettre?: string; remettre_text?: string; remettre_date?: string | null
  /** Name of the quiz (quizzes/<course>/<name>.yaml) that prepares this session. */
  quiz?: string
  /** The class's presentation (.pptx…) in slides/<course>/: what the teacher's views link to. */
  slides?: string
  /** The same slides as a PDF (converted or uploaded): what students get. */
  slides_pdf?: string
  /** Course notes (PDFs in notes_cours/<course>/) students get on the séance's date. */
  notes_cours?: CourseNote[]
  /** Simulations of the course shown at this séance (slugs of simulations/<course>/). */
  simulations?: string[]
  /** Color code of the séance; absent: found from its text (an exam, a lab, a review…). */
  category?: PlanCategory
  /** Other keys are kept as they are. */
  [key: string]: unknown
}
/** One group of a course: its weekly schedule, and the days that differ from the semester calendar for it only. */
export interface PlanGroup {
  code: string; title?: string
  /** who teaches this group; empty: the plan's teacher */
  teacher?: string
  meetings: Meeting[]; days_off?: DayOff[]; swaps?: DaySwap[]
}
export type PlanPlacement = 'type' | 'ordre'
export interface CoursePlan {
  course: string; name: string; calendar: string; title?: string; intro?: string
  /** 'ordre': one list of séances in order, labs only in a lab room (labs are not every week). 'type' (older files): each kind in its own periods. */
  placement?: PlanPlacement
  /** Names the course folder <course>/<session>/<first name>/ (default: the default teacher in Settings). */
  teacher?: string
  /** Read only: the course folder, relative to the exports folder, e.g. "203-SN3-RE/A26/Jo". */
  folder?: string
  /** Every group follows the same sessions, on its own days. The API always sends at least one group. */
  groups: PlanGroup[]; sessions: PlanSession[]
  /** Colors of the color code changed from the defaults: category -> "#RRGGBB". */
  colors?: Partial<Record<PlanCategory, string>>
}
export type PlanCategory = 'theorie' | 'labo' | 'examen' | 'quiz' | 'evaluation' | 'revision' | 'conge'
/** One color of the échéancier's color code. */
export interface PlanCategoryInfo { key: PlanCategory; label: string; color: string; default: string }
export interface PlanSummary { course: string; name: string; calendar?: string; title?: string; group?: string; groups?: string[]; n_sessions?: number; error?: string
  /** session code (A26), and the teacher of each group, in the order of `groups` */
  session?: string; teachers?: string[]; my_share?: 'all' | 'users' | null }

/** An échéancier read from an agenda file (.ics), to review before it is saved. */
export interface IcsImport {
  /** the courses found in the file; the selected ones make the échéancier */
  series: { key: string; label: string; count: number; selected: boolean; examples: string[] }[]
  /** a calendar's code, or "new:H27" for the one made from the file (new_calendar) */
  calendar: string; calendars: { value: string; label: string }[]; new_calendar: SemesterCalendar | null
  plan: CoursePlan; schedule: Schedule; warnings: string[]
}

/* ---------- whole courses: .cours files, duplicates, sharing */
export interface CoursePackSummary {
  course: string; name: string; title: string; calendar: string; calendar_title: string; author: string; created: string
  app_version: string; contents: Record<string, number>; course_info: CourseInfo
}
export interface ImportReport {
  course: string; name: string; renamed_plan: boolean; course_added?: boolean; warnings: string[]
  calendar: { code: string; original: string; status: 'added' | 'same' | 'renamed' }
  exams: { added: string[]; same: string[]; kept: string[]; replaced: string[] }
  questions: { added: number; same: number; renamed: string[] }
  figures: { added: number; same: number; kept: string[] }
  files: { added: number; same: number; kept: string[] }
}
export interface SharedCourse {
  owner_id: number; owner: string; course: string; name: string; title?: string; group?: string; groups?: string[]
  calendar: { code: string; title?: string; start?: string }; n_sessions: number
}
export interface SharedCourseView {
  owner: string; plan: CoursePlan; calendar: SemesterCalendar | null; summary: CoursePackSummary; report: ImportReport
}
export const courseTarget = (course: string, name: string) => `cours:${course}/${name}`
export const courseExportUrl = (course: string, name: string) => fileUrl(`/api/plans/${encodeURIComponent(course)}/${encodeURIComponent(name)}/export`)
export interface ScheduleRow {
  date: string; end: string | null; date_label: string; weekday: Weekday; week: number
  status: 'class' | 'off' | 'cancelled' | 'free' | 'final'; kind: MeetingKind | 'final' | ''; number: number
  slot_label: string; hours: number; hours_label: string; room: string; session: number | null; start: string | null
  /** The period's room: a lab room ('labo') or a classroom ('theorie'); `kind` is the séance placed there. */
  room_kind?: MeetingKind
  swap_label: string; label: string; topics: string[]; activity: string; due: string[]; exam: ExamId | null; note: string
  lab: string | null; lab_number: number | null; lab_missing: boolean; due_labs: string[]
  slides: string; slides_pdf: string
  /** color code of the row ('' for a free period) and its color */
  category: PlanCategory | ''; color: string | null
}
export interface SlidesUpload { slides: string | null; slides_pdf: string | null; converted: boolean; warning: string | null }
/** The teacher's own copy of a class's slides (presentation or PDF). */
export const slidesUrl = (course: string, name: string) => fileUrl(`/api/slides/${encodeURIComponent(course)}/${encodeURIComponent(name)}`)
export const courseNoteUrl = (course: string, name: string) => fileUrl(`/api/notes-de-cours/${encodeURIComponent(course)}/${encodeURIComponent(name)}`)
export interface PlanLabUse { number: number | null; sessions: number[]; lab_date: string | null; due_date: string | null; remettre: string }
export interface Schedule {
  rows: ScheduleRow[]; warnings: string[]; session: string; placement?: PlanPlacement
  counts: Record<MeetingKind, { slots: number; sessions: number }>
  labs: Record<string, PlanLabUse>
  /** the color code, and each séance's category (chosen or found from its text) */
  categories: PlanCategoryInfo[]; session_categories: { category: PlanCategory; auto: PlanCategory }[]
  /** the group these dates are for, and every group of the plan with its number of warnings */
  group: string; groups: { code: string; warnings: number }[]
}

/* ---------- the whole course as a Moodle backup (.mbz) */
export interface MoodleCourseOptions {
  layout?: 'themes' | 'weeks'; newest_first?: boolean; reveal_weeks?: boolean; due_time?: string
  hand_in_assignments?: boolean; lab_grade?: number; quiz_grade?: number | null; calendar_file?: boolean
}
export interface MoodleCourseReport {
  sections: number; quizzes: number; questions: number; labs: number; lab_pdfs: number; assignments: number; exams: number
  warnings: string[]
}
export interface MoodleCourseResult { id: string; name: string; size: number; report: MoodleCourseReport; path?: string }
export const moodleCourseUrl = (id: string) => `/api/moodle-course/${id}.mbz`

/* ---------- lab bank */
/** One way of handing in a lab. fichiers: expected kinds of file; grille: its own grading grid (absent = the lab's). */
export type LabFileKind = 'pdf' | 'excel' | 'image' | 'texte'
export interface LabVariant { name: string; text: string; fichiers?: LabFileKind[]; grille?: GridCriterion[] }
export interface LabGrading { variant: string; own_grid: boolean; files: LabFileKind[]; grid_total: number; n_criteria: number }
export interface GridCriterion { criterion: string; points: number; description?: string }
export interface LabMeta {
  title: string; number?: number | null; duration_h?: number | null; figures?: string[]; tags?: string[]
  remettre?: { title?: string; default?: string; variants: LabVariant[] }
  grille?: { criteria: GridCriterion[]; print?: boolean }; [k: string]: unknown
}
export interface LabSummary {
  id: string; course: string; name: string; title: string; number: number | null; duration_h: number | null
  tags: string[]; figures: string[]; variants: string[]; default_variant: string; gradings?: LabGrading[]
  shared_by?: string; read_only?: boolean; my_share?: 'all' | 'users' | null
}
export interface LabFull extends LabSummary { meta: LabMeta; body: string; problems: string[] }
export interface LabPreviewOptions { session?: string; number?: number | null; variant?: string; box_text?: string; due_date?: string; lab_date?: string }
/* ---------- quizzes (exported as Moodle XML) */
export interface QuizItem { question: string; parts?: string[]; points?: number }
export interface QuizSlot {
  plan: string; session: number; date: string; date_label: string; weekday: Weekday; week: number; label: string
  topics: string[]; opens: string; closes: string; group: string
}
export interface Quiz {
  course: string; name: string; title: string; intro?: string; questions: (string | QuizItem)[]
  comments: boolean; tolerance: number; opens?: string; closes?: string; sessions?: QuizSlot[]
}
export interface QuizSummary { course: string; name: string; title: string; n_questions: number; sessions: QuizSlot[]; error?: string }
export interface PreviewQuestion {
  kind: 'multichoice' | 'calculated' | 'numerical' | 'essay'; name: string; html: string; source: string; grade: number
  note: string; warnings: string[]; answers?: { html: string; correct: boolean }[]; feedback?: string
  formula?: string; sets?: number; example?: Record<string, number>; answer?: number
}
export interface QuizPreview { questions: PreviewQuestion[]; skipped: string[]; intro_html: string }
export interface MoodleReport {
  questions: number; calculated: number; fixed: string[]; skipped: string[]; warnings: string[]; category_root: string
  quizzes: {
    name: string; title: string; category: string; opens: string; closes: string; date_label: string; week: number | null; intro_html: string; intro: string
    /** with several groups: each group's dates (the first ones are the quiz's, the others go in group overrides) */
    groups: { group: string; opens: string; closes: string; date_label: string; week: number | null }[]
  }[]
}
export const quizItem = (x: string | QuizItem): QuizItem => (typeof x === 'string' ? { question: x } : x)

export function moodleXmlUrl(course: string, o: { plan?: string; names?: string[]; group?: string } = {}) {
  const s = new URLSearchParams()
  if (o.plan) s.set('plan', o.plan)
  if (o.group) s.set('group', o.group)
  if (o.names?.length) s.set('names', o.names.join(','))
  return fileUrl(`/api/quizzes/${encodeURIComponent(course)}/export/moodle.xml?${s}`)
}
export type IcsVersion = 'etudiant' | 'enseignant'
export const planIcsUrl = (course: string, name: string, group?: string, version: IcsVersion = 'etudiant') => {
  const q = new URLSearchParams({ version })
  if (group) q.set('group', group)
  return fileUrl(`/api/plans/${encodeURIComponent(course)}/${encodeURIComponent(name)}/calendar.ics?${q}`)
}

export class ApiError extends Error {
  constructor(message: string, public status: number, public data: unknown) { super(message) }
}

export interface AuthUser { id: number; email: string; name: string; role: 'admin' | 'user' | 'student'; status: string }
export interface AuthState {
  enabled: boolean; user: AuthUser | null; needs_setup?: boolean; pending?: number
  /** students waiting for this teacher's answer */
  student_requests?: number
  library_mode: 'per-user' | 'shared' | 'local'; sharing: boolean
  /** the administrator turned on the course notes for students */
  course_notes?: boolean
  /** the co-teaching teams of the teacher; absent or null where there are no teams (desktop app, shared bank) */
  teams?: Team[] | null
}
/** What an administrator turns on for the whole server. */
export interface ServerOptions { course_notes: boolean }
export type TeamRole = 'responsable' | 'membre'
export interface TeamMember extends Person { role: TeamRole }
/** Teachers who work on the same version of a course, in a library of their own. */
export interface Team { id: number; name: string; members: TeamMember[]; can_manage: boolean; last_edit: { by: string; at: string } | null }
/** `students`: the students' accounts, apart from the teachers'. */
export type UserTab = UserStatus | 'students'
export type UserStatus = 'pending' | 'approved' | 'rejected' | 'disabled'
export interface AdminUser extends AuthUser {
  status: UserStatus; reason: string; note: string; created_at: string; decided_at: string | null
  decided_by: string | null; last_login: string | null
}
export interface Person { id: number; name: string; email: string }
export interface Share { id: number; target: string; audience: 'all' | 'users'; created_at: string; users: Person[] }

/** CSRF: the server checks that writes echo the token it put in this (non-HttpOnly) cookie. */
export function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)examgen_csrf=([^;]+)/)
  return m ? decodeURIComponent(m[1]) : ''
}

function headersFor(method: string, json: boolean, team?: number): Record<string, string> {
  const h: Record<string, string> = spaceHeaders(team)
  if (json) h['Content-Type'] = 'application/json'
  if (!['GET', 'HEAD'].includes(method)) h['X-CSRF-Token'] = csrfToken()
  return h
}

interface ReqOptions {
  /** another library than the one this tab works in (the home page shows them all) */
  team?: number
  /** the shared file a save opened and the one it writes, when the address does not say it */
  from?: string; to?: string
  /** save over a colleague's version */
  force?: boolean
}

async function req<T>(method: string, url: string, body?: unknown, o: ReqOptions = {}): Promise<T> {
  const from = o.from ?? url
  const r = await fetch(url, {
    method,
    credentials: 'same-origin',
    headers: { ...headersFor(method, body !== undefined, o.team), ...(method === 'PUT' ? revHeaders(from, o.to ?? from, o.force) : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  checkSpace(r)
  if (o.team === undefined && (method === 'GET' || (method === 'PUT' && r.ok))) rememberRev(o.to ?? from, r)
  const text = await r.text()
  let data = null
  try { data = text ? JSON.parse(text) : null } catch { data = null }
  if (r.status === 401 && !url.startsWith('/api/auth/')) window.dispatchEvent(new Event('examgen:signed-out'))
  if (r.status === 409 && data?.conflict) {
    if (window.confirm(`${data.detail}\n\nOK : enregistrer votre version par-dessus.\nAnnuler : ne rien enregistrer. Rechargez la page pour voir la version de l'équipe.`)) {
      return req<T>(method, url, body, { ...o, force: true })
    }
    throw new ApiError("Rien n'a été enregistré. Rechargez la page pour voir la version de l'équipe.", 409, data)
  }
  if (!r.ok) {
    let msg = `Erreur ${r.status}`
    const d = data?.detail
    if (typeof d === 'string') msg = d
    else if (d?.detail) msg = d.detail + (d.problems ? ' : ' + d.problems.join(' · ') : '')
    throw new ApiError(msg, r.status, data)
  }
  return data as T
}

async function upload<T>(url: string, file: File | File[], fields: Record<string, string> = {}): Promise<T> {
  const fd = new FormData(); for (const f of Array.isArray(file) ? file : [file]) fd.append('file', f)
  for (const [k, v] of Object.entries(fields)) fd.append(k, v)
  const r = await fetch(url, { method: 'POST', body: fd, credentials: 'same-origin', headers: headersFor('POST', false) })
  checkSpace(r)
  let data = null
  try { data = await r.json() } catch { data = null }
  if (!r.ok) throw new ApiError(typeof data?.detail === 'string' ? data.detail : `Erreur ${r.status}`, r.status, data)
  return data as T
}

/** An import request as form fields (lists as JSON), to send with the document. */
function importFields(p: object): Record<string, string> {
  const out: Record<string, string> = {}
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null) out[k] = typeof v === 'string' ? v : JSON.stringify(v)
  return out
}

/** A long import runs on the server as a job: ask about it every 2 s until it is done (no proxy timeout, 504). */
async function inBackground<T>(start: Promise<{ job: string }>): Promise<T> {
  const { job } = await start
  for (;;) {
    await new Promise((r) => setTimeout(r, 2000))
    let s: { status: string; result?: T; error?: unknown; code?: number }
    try { s = await req('GET', `/api/import/jobs/${job}`) } catch (e) {
      if (e instanceof ApiError && e.status >= 500) continue   // the proxy or a restart: ask again
      throw e
    }
    if (s.status === 'done') return s.result as T
    if (s.status === 'error') {
      const d = s.error as { detail?: string; problems?: string[] } | string | undefined
      const msg = typeof d === 'string' ? d : d?.detail ? d.detail + (d.problems ? ' : ' + d.problems.join(' · ') : '') : 'Erreur'
      throw new ApiError(msg, s.code ?? 500, { detail: d })
    }
  }
}

async function formPost<T>(url: string, fields: Record<string, string>): Promise<T> {
  const fd = new FormData()
  for (const [k, v] of Object.entries(fields)) fd.append(k, v)
  const r = await fetch(url, { method: 'POST', body: fd, credentials: 'same-origin', headers: headersFor('POST', false) })
  checkSpace(r)
  let data = null
  try { data = await r.json() } catch { data = null }
  if (!r.ok) throw new ApiError(typeof data?.detail === 'string' ? data.detail : `Erreur ${r.status}`, r.status, data)
  return data as T
}
/** `update` is the newest GitHub release when it is newer than this app, else null. */
export type UpdateCheck = { current: string; update: { version: string; url: string; name: string; published_at: string | null } | null }
/** The desktop app updating itself; `supported` is false where it cannot (web app, read-only folder…). */
export type UpdateStatus = UpdateCheck & {
  supported: boolean; available: boolean; auto: boolean; asks_password: boolean
  phase: 'idle' | 'downloading' | 'ready' | 'installing' | 'error' | 'failed'; version: string; progress: number; error: string
}

const enc = (id: string) => id.split('/').map(encodeURIComponent).join('/')


/** Simulations (simulations/<course>/<slug>/): an interactive HTML page and/or a manim video. */
export type SimMode = 'interactive' | 'manim'
export type SimQuality = 'draft' | 'hd'
export interface SimParameter { name: string; label: string; min?: number; max?: number; step?: number; default?: number | string | boolean; unit?: string; type?: 'choice' | 'bool' }
export interface SimInfo { templates: { key: string; title: string; topic: string; description: string }[]; manim: boolean; manim_note?: string; local_ai: boolean; model: string; vendor: boolean }
export interface SimSummary { id: string; slug: string; title: string; mode: SimMode; status: 'ok' | 'a_corriger'; created_at: string; template: string; source_question: string; has_video: boolean }
export interface SimVideo { label: string; exists: boolean; mtime: number; state: 'idle' | 'queued' | 'running' | 'done' | 'error'; error: string }
export interface SimVersion { id: string; at: string; label: string; has_html: boolean; has_scene: boolean }
export interface SimFull {
  id: string; course: string; slug: string; status: 'ok' | 'a_corriger'; errors: string[]
  meta: { title: string; mode: SimMode; prompt: string; source_question: string; parameters: SimParameter[]; created_at: string; template?: string }
  html: string; scene: string; videos: Record<SimQuality, SimVideo>; public: { page: string | null; video: string | null }
  /** Earlier versions (newest first), kept before each AI change; and the instructions given to the AI. */
  history: SimVersion[]; revisions: { at: string; instruction: string }[]
  attempts?: number; fixed?: string[]
}
export interface SimGenerate { mode: SimMode; prompt?: string; title?: string; source_question?: string; template?: string; reply?: string; accent?: string }
const simBase = (course: string, slug?: string) => `/api/simulations/${encodeURIComponent(course)}${slug ? `/${encodeURIComponent(slug)}` : ''}`
export const simPageUrl = (course: string, slug: string, v = 0) => fileUrl(`${simBase(course, slug)}/page?v=${v}`)
export const simVideoUrl = (course: string, slug: string, q: SimQuality, v = 0) => fileUrl(`${simBase(course, slug)}/video/${q}?v=${v}`)
export const simDownloadUrl = (course: string, slug: string, what: 'html' | 'scene' | 'video') => fileUrl(`${simBase(course, slug)}/download/${what}`)

export const api = {
  health: () => req<{ version: string; root: string; desktop: boolean; latex: string | null; platform: string; auth?: boolean; latex_locked?: boolean; slides_converter?: boolean }>('GET', '/api/health'),
  updateCheck: () => req<UpdateCheck>('GET', '/api/update-check'),
  updateStatus: () => req<UpdateStatus>('GET', '/api/update'),
  updateCheckNow: () => req<UpdateStatus>('POST', '/api/update/check'),
  updateDownload: () => req<UpdateStatus>('POST', '/api/update/download'),
  updateInstall: (force = false) => req<UpdateStatus>('POST', '/api/update/install', { force }),
  updateAuto: (auto: boolean) => req<UpdateStatus>('PUT', '/api/update/settings', { auto }),
  config: () => req<Config>('GET', '/api/config'),
  saveConfig: (c: Partial<Config>) => req<Config>('PUT', '/api/config', c),
  courses: () => req<Course[]>('GET', '/api/courses'),
  sources: (course?: string) => req<BankInfo>('GET', `/api/sources${course ? `?course=${encodeURIComponent(course)}` : ''}`),
  questions: (p: { course?: string; topic?: string; subtopic?: string; type?: string; q?: string; scope?: 'mine' | 'shared' | 'all'; origin?: BankOrigin; teacher?: number } = {}) => {
    const s = new URLSearchParams(Object.entries(p).filter(([, v]) => v).map(([k, v]) => [k, String(v)]))
    return req<{ items: QuestionSummary[]; errors: Record<string, string> }>('GET', `/api/questions?${s}`)
  },
  question: (id: string) => req<QuestionFull>('GET', `/api/questions/${enc(id)}`),
  saveQuestion: (p: { course: string; topic: string; name: string; original_id?: string | null; [key: string]: unknown }) => {
    const to = `/api/questions/${enc(`${p.course}/${p.topic}/${p.name}`)}`
    return req<QuestionFull>('PUT', '/api/questions', p, { from: p.original_id ? `/api/questions/${enc(p.original_id)}` : to, to })
  },
  deleteQuestion: (id: string) => req<{ deleted: string; version: string }>('DELETE', `/api/questions/${enc(id)}`),
  /** Several at once: each goes to the trash (`version` puts it back with restoreQuestion(id, version, true)). */
  deleteQuestions: (ids: string[]) => req<{ deleted: { id: string; version: string }[]; errors: { id: string; error: string }[] }>('POST', '/api/questions/delete', { ids }),
  testQuestion: (p: unknown) => req<TestResult>('POST', '/api/questions/test', p),
  examDef: (course: string, n: ExamId, date?: string, material: Material = 'examen') => req<ExamDef>('GET', `/api/exams/${encodeURIComponent(course)}/${n}?material=${material}${date ? `&date=${date}` : ''}`),
  topicStatus: (course: string) => req<{ statuses: Record<string, TopicStatus>; own: Record<string, TopicStatus> }>('GET', `/api/courses/${encodeURIComponent(course)}/topic-status`),
  saveTopicStatus: (course: string, statuses: Record<string, TopicStatus>) =>
    req<{ statuses: Record<string, TopicStatus>; own: Record<string, TopicStatus> }>('PUT', `/api/courses/${encodeURIComponent(course)}/topic-status`, { statuses }),
  suggestExam: (p: { course: string; exam_number: ExamId; date: string }) =>
    req<{ exam_def: ExamDef; topics: string[]; taught: TaughtTopics }>('POST', '/api/exams/suggest', p),
  topicCheck: (p: { course: string; exam_number: ExamId; date: string; exam_def?: ExamDef; placed_topics?: string[] }) =>
    req<TopicCheck>('POST', '/api/exams/topic-check', p),
  deleteExamDef: (course: string, n: ExamId, material: Material = 'examen') => req<{ deleted: boolean; trash_id?: string | null; exams: ExamId[] }>('DELETE', `/api/exams/${encodeURIComponent(course)}/${n}?material=${material}`),
  saveExamDef: (e: ExamDef) => req<ExamDef>('PUT', `/api/exams/${encodeURIComponent(e.course)}/${e.number}`, e,
    { from: `/api/exams/${encodeURIComponent(e.course)}/${e.number}?material=${e.material ?? 'examen'}` }),
  plan: (r: ExamRequest) => req<Plan>('POST', '/api/exams/plan', r),
  alternatives: (r: ExamRequest & { slot: string; exclude: string[] }) => req<QuestionSummary[]>('POST', '/api/exams/alternatives', r),
  exportExam: (r: ExamRequest) => req<ExportResult>('POST', '/api/exams/export', r),
  exports: () => req<ExportItem[]>('GET', '/api/exports'),
  deleteExport: (course: string, name: string) => req<{ ok: boolean; trash_id?: string | null }>('DELETE', `/api/exports/${encodeURIComponent(course)}/${encodeURIComponent(name)}`),
  coursePlanFolder: (course: string, name: string) =>
    req<{ path: string; relative: string }>('POST', `/api/plans/${encodeURIComponent(course)}/${encodeURIComponent(name)}/folder`, {}),
  exportsLocation: () => req<ExportsLocation>('GET', '/api/exports/location'),
  setExportsLocation: (path: string, move: boolean) => req<ExportsLocation & { skipped: string[] }>('PUT', '/api/exports/location', { path, move }),
  backup: () => req<BackupStatus>('GET', '/api/sauvegarde'),
  setBackup: (p: Partial<Pick<BackupStatus, 'folder' | 'every_hours' | 'keep' | 'copies'>>) => req<BackupStatus>('PUT', '/api/sauvegarde', p),
  backupNow: () => req<BackupStatus & { name: string; path: string }>('POST', '/api/sauvegarde/now', {}),
  openBackupFolder: () => req<{ ok: boolean }>('POST', '/api/sauvegarde/open', {}),
  backupUrl: (copies: boolean) => fileUrl(`/api/sauvegarde/archive?copies=${copies}`),
  inspectBackup: (src: File | string) => src instanceof File
    ? upload<BackupInfo>('/api/sauvegarde/inspect', src)
    : formPost<BackupInfo>('/api/sauvegarde/inspect', { name: src }),
  restoreBackup: (src: File | string, mode: 'merge' | 'replace') => src instanceof File
    ? upload<RestoreResult>('/api/sauvegarde/restore', src, { mode })
    : formPost<RestoreResult>('/api/sauvegarde/restore', { name: src, mode }),
  reorganizeExports: () => req<{ moved: string[]; skipped: string[]; layout: string }>('POST', '/api/exports/reorganize', {}),
  open: (path: string, reveal = false) => req<{ ok: boolean }>('POST', '/api/open', { path, reveal }),
  figures: () => req<string[]>('GET', '/api/figures'),
  calendars: () => req<CalendarSummary[]>('GET', '/api/calendars'),
  saveBranding: (b: Partial<{ theme: string; dark: 'light' | 'dark' | 'auto'; school: string; description: string }>) => req<Branding>('PUT', '/api/branding', b),
  uploadBrandingLogo: (file: File) => upload<Branding>('/api/branding/logo', file),
  deleteBrandingLogo: () => req<Branding>('DELETE', '/api/branding/logo'),
  remote: () => req<RemoteState>('GET', '/api/remote'),
  remoteSettings: (p: { auto: boolean }) => req<RemoteState>('PUT', '/api/remote', p),
  remoteConnect: (p: { url: string; email: string; password: string }) => req<RemoteState>('POST', '/api/remote/connect', p),
  remoteSync: (direction: 'both' | 'pull' | 'push' = 'both') => req<RemoteState>('POST', '/api/remote/sync', { direction }),
  remoteDisconnect: () => req<RemoteState>('POST', '/api/remote/disconnect', {}),
  importInfo: () => req<ImportInfo>('GET', '/api/import/info'),
  importPrompt: (p: { kind: ImportKind; course?: string; text?: string; tikz?: boolean; names?: string[] }) => req<{ prompt: string }>('POST', '/api/import/prompt', p),
  /** One document, or several read as one (their images numbered one after the other). */
  importExtract: (file: File | File[]) => upload<{ name: string; text: string; chars: number; images: number; skipped: string[] }>('/api/import/extract', file),
  importLocal: (p: { kind: ImportKind; course: string; file?: File | File[]; text?: string; auto_variables?: boolean; tikz?: boolean }) => {
    const fields = { kind: p.kind, course: p.course, text: p.text ?? '', auto_variables: p.auto_variables === false ? 'false' : 'true', tikz: p.tikz === false ? 'false' : 'true', background: 'true' }
    return inBackground<ImportPreview & { reply: string }>(p.file && (!Array.isArray(p.file) || p.file.length) ? upload('/api/import/local', p.file, fields) : formPost('/api/import/local', fields))
  },
  /** With the document, its images go with the questions that use them. */
  importParse: (p: ImportRequest, file?: File | File[] | null) =>
    inBackground<ImportPreview>(file ? upload('/api/import/parse', file, importFields({ ...p, background: true }))
      : req('POST', '/api/import/parse', { ...p, background: true })),
  importSave: (p: ImportRequest & { keep?: number[] }, file?: File | File[] | null) =>
    file ? upload<{ saved: string[] }>('/api/import/save', file, importFields(p)) : req<{ saved: string[] }>('POST', '/api/import/save', p),
  importMoodle: (file: File, course: string) =>
    inBackground<MoodleBank>(upload('/api/import/moodle', file, { course, background: 'true' })),
  importMoodleQuestions: (p: { moodle: string; course: string; topics: Record<string, string> }) =>
    inBackground<ImportPreview & { reply: string }>(req('POST', '/api/import/moodle/questions', { ...p, background: true })),
  readIcs: (file: File, course: string, p: { calendar?: string; series?: string[] } = {}) =>
    upload<IcsImport>('/api/import/ics', file, importFields({ course, ...p })),
  importFixPrompt: (reply: string, failures: ImportFailure[]) => req<{ prompt: string }>('POST', '/api/import/fix-prompt', { reply, failures }),
  importFix: (p: ImportRequest & { failures: ImportFailure[] }, file?: File | File[] | null) =>
    inBackground<ImportPreview & { reply: string }>(file ? upload('/api/import/fix', file, importFields({ ...p, background: true }))
      : formPost('/api/import/fix', importFields({ ...p, background: true }))),
  calendar: (code: string) => req<SemesterCalendar>('GET', `/api/calendars/${encodeURIComponent(code)}`),
  saveCalendar: (c: SemesterCalendar) => req<SemesterCalendar>('PUT', `/api/calendars/${encodeURIComponent(c.code)}`, c),
  deleteCalendar: (code: string) => req<{ deleted: boolean; trash_id?: string | null }>('DELETE', `/api/calendars/${encodeURIComponent(code)}`),
  plans: () => req<PlanSummary[]>('GET', '/api/plans'),
  coursePlan: (course: string, name: string) => req<CoursePlan>('GET', `/api/plans/${encodeURIComponent(course)}/${encodeURIComponent(name)}`),
  saveCoursePlan: (p: CoursePlan) => req<CoursePlan>('PUT', `/api/plans/${encodeURIComponent(p.course)}/${encodeURIComponent(p.name)}`, p),
  deleteCoursePlan: (course: string, name: string) => req<{ deleted: boolean; trash_id?: string | null }>('DELETE', `/api/plans/${encodeURIComponent(course)}/${encodeURIComponent(name)}`),
  schedule: (plan: CoursePlan, calendar?: SemesterCalendar, group?: string) => req<Schedule>('POST', '/api/plans/schedule', { plan, calendar, group }),
  planPdf: (plan: CoursePlan, calendar?: SemesterCalendar, group?: string, version: 'etudiant' | 'enseignant' = 'etudiant') =>
    req<{ pdf: string }>('POST', '/api/plans/pdf', { plan, calendar, group, version }),
  uploadSlides: (course: string, file: File) => upload<SlidesUpload>(`/api/slides/${encodeURIComponent(course)}`, file),
  /** `replace`: the file this one is a new version of (it keeps its name). */
  uploadCourseNote: (course: string, file: File, replace?: string) =>
    upload<{ file: string; title: string }>(`/api/notes-de-cours/${encodeURIComponent(course)}`, file, replace ? { replace } : {}),
  convertSlides: (course: string, name: string) =>
    req<{ slides_pdf: string; converted: boolean }>('POST', `/api/slides/${encodeURIComponent(course)}/${encodeURIComponent(name)}/convert`, {}),
  moodleCourse: (plan: CoursePlan, options: MoodleCourseOptions, calendar?: SemesterCalendar, group?: string) =>
    req<MoodleCourseResult>('POST', '/api/plans/moodle-course', { plan, calendar, options, group }),
  labs: (p: { course?: string; scope?: 'mine' | 'shared' | 'all' } = {}) => {
    const s = new URLSearchParams(Object.entries(p).filter(([, v]) => v) as [string, string][])
    return req<{ items: LabSummary[]; errors: Record<string, string> }>('GET', `/api/labs?${s}`)
  },
  lab: (id: string) => req<LabFull>('GET', `/api/labs/${enc(id)}`),
  saveLab: (p: { course: string; name: string; meta: LabMeta; body: string; original_id?: string; overwrite?: boolean }) => {
    const to = `/api/labs/${enc(`${p.course}/${p.name}`)}`
    return req<LabFull>('PUT', '/api/labs', p, { from: p.original_id ? `/api/labs/${enc(p.original_id)}` : to, to })
  },
  deleteLab: (id: string) => req<{ deleted: string; trash_id?: string | null }>('DELETE', `/api/labs/${enc(id)}`),
  copyLab: (id: string) => req<{ id: string }>('POST', '/api/labs/copy', { id }),
  simInfo: () => req<SimInfo>('GET', '/api/simulations/info'),
  simulations: (course: string) => req<{ items: SimSummary[]; errors: Record<string, string> }>('GET', simBase(course)),
  simulation: (course: string, slug: string) => req<SimFull>('GET', simBase(course, slug)),
  generateSimulation: (course: string, p: SimGenerate) => req<SimFull>('POST', `${simBase(course)}/generate`, p),
  simPrompt: (p: { mode: SimMode; prompt: string; course: string; source_question?: string; accent?: string }) => req<{ prompt: string }>('POST', '/api/simulations/prompt', p),
  renderSimulation: (course: string, slug: string, p: { quality?: SimQuality; html?: string; scene?: string; title?: string; mode?: SimMode }) => req<SimFull>('POST', `${simBase(course, slug)}/render`, p),
  repairSimulation: (course: string, slug: string, p: { error?: string; target: 'html' | 'scene' }) => req<SimFull>('POST', `${simBase(course, slug)}/repair`, p),
  reviseSimulation: (course: string, slug: string, p: { instruction: string; target: 'html' | 'scene'; reply?: string; accent?: string }) => req<SimFull>('POST', `${simBase(course, slug)}/revise`, p),
  revisePrompt: (course: string, slug: string, p: { instruction: string; target: 'html' | 'scene'; accent?: string }) => req<{ prompt: string }>('POST', `${simBase(course, slug)}/revise-prompt`, p),
  restoreSimulation: (course: string, slug: string, version: string) => req<SimFull>('POST', `${simBase(course, slug)}/restore/${encodeURIComponent(version)}`),
  deleteSimulation: (course: string, slug: string) => req<{ deleted: string; trash_id?: string | null }>('DELETE', simBase(course, slug)),
  previewLab: (p: { course: string; name: string; meta: LabMeta; body: string; options?: LabPreviewOptions }) =>
    req<{ pdf: string | null; problems: string[]; log?: string }>('POST', '/api/labs/preview', p),
  planLabPdf: (plan: CoursePlan, lab: string, calendar?: SemesterCalendar, group?: string) => req<{ pdf: string; name: string }>('POST', '/api/plans/lab-pdf', { plan, calendar, lab, group }),
  planLabsZip: async (plan: CoursePlan, calendar?: SemesterCalendar, group?: string, format: 'pdf' | 'docx' = 'pdf') => {
    const r = await fetch('/api/plans/labs.zip', { method: 'POST', credentials: 'same-origin', headers: headersFor('POST', true), body: JSON.stringify({ plan, calendar, group, format }) })
    if (!r.ok) { let m = `Erreur ${r.status}`; try { m = (await r.json()).detail ?? m } catch { /* not JSON */ } throw new ApiError(m, r.status, null) }
    return r.blob()
  },
  quizzes: (course: string) => req<QuizSummary[]>('GET', `/api/quizzes?course=${encodeURIComponent(course)}`),
  quiz: (course: string, name: string) => req<Quiz>('GET', `/api/quizzes/${encodeURIComponent(course)}/${encodeURIComponent(name)}`),
  saveQuiz: (q: Quiz, attach?: { plan: string; session: number }) =>
    req<Quiz>('PUT', `/api/quizzes/${encodeURIComponent(q.course)}/${encodeURIComponent(q.name)}`, { ...q, attach }),
  deleteQuiz: (course: string, name: string) => req<{ deleted: boolean; trash_id?: string | null }>('DELETE', `/api/quizzes/${encodeURIComponent(course)}/${encodeURIComponent(name)}`),
  previewQuiz: (q: Quiz) => req<QuizPreview>('POST', '/api/quizzes/preview', q),
  suggestQuestions: (p: { course: string; topics: string[]; n?: number; numeric?: boolean; exclude?: string[]; sources?: BankSources }) => req<QuestionSummary[]>('POST', '/api/quizzes/suggest', p),
  moodleReport: (course: string, o: { plan?: string; names?: string[]; group?: string } = {}) =>
    req<MoodleReport>('GET', moodleXmlUrl(course, o).replace('/export/moodle.xml?', '/export/report?')),
  autoQuizzes: (course: string, plan: string, o: { n_questions?: number; kinds?: MeetingKind[]; numeric?: boolean } = {}) =>
    req<{ created: string[]; notes: string[] }>('POST', `/api/plans/${encodeURIComponent(course)}/${encodeURIComponent(plan)}/quizzes/auto`, o),
  duplicatePlan: (course: string, name: string, newName: string, calendar?: string) =>
    req<CoursePlan>('POST', `/api/plans/${encodeURIComponent(course)}/${encodeURIComponent(name)}/duplicate`, { name: newName, calendar }),
  exportCourseFile: (course: string, name: string) =>
    req<{ path: string; name: string }>('POST', `/api/plans/${encodeURIComponent(course)}/${encodeURIComponent(name)}/export-file`, {}),
  inspectCourse: (file: File) => upload<{ summary: CoursePackSummary; report: ImportReport }>('/api/course-packs/inspect', file),
  importCourse: (file: File, opts: { name?: string; replace_exams?: boolean }) =>
    upload<ImportReport>('/api/course-packs/import', file, { name: opts.name ?? '', replace_exams: opts.replace_exams ? 'true' : 'false' }),
  sharedCourses: () => req<SharedCourse[]>('GET', '/api/shared-courses'),
  sharedCourse: (c: { owner_id: number; course: string; name: string }) =>
    req<SharedCourseView>('GET', `/api/shared-courses/${c.owner_id}/${encodeURIComponent(c.course)}/${encodeURIComponent(c.name)}`),
  copySharedCourse: (p: { owner_id: number; course: string; name: string; new_name?: string; replace_exams?: boolean }) =>
    req<ImportReport>('POST', '/api/shared-courses/copy', p),
  questionHistory: (id: string) => req<HistoryEntry[]>('GET', `/api/history/questions/${enc(id)}`),
  historySnapshot: (id: string, version: string, trash = false) =>
    req<{ id: string; version: string; files: Record<string, string> }>('GET', `/api/history/snapshot?id=${encodeURIComponent(id)}&version=${encodeURIComponent(version)}&trash=${trash}`),
  restoreQuestion: (id: string, version: string, trash = false, overwrite = false) =>
    req<QuestionFull>('POST', '/api/history/restore', { id, version, trash, overwrite }),
  trash: () => req<TrashEntry[]>('GET', '/api/trash'),
  corbeille: () => req<{ items: TrashItem[]; keep_days: number }>('GET', '/api/corbeille'),
  restoreTrashItem: (id: string, overwrite = false) =>
    req<{ restored: string; kind: TrashKind; label: string; extra: Record<string, unknown> }>('POST', `/api/corbeille/${encodeURIComponent(id)}/restore`, { overwrite }),
  purgeTrashItem: (id: string) => req<{ deleted: number }>('DELETE', `/api/corbeille/${encodeURIComponent(id)}`),
  emptyCorbeille: () => req<{ deleted: number }>('DELETE', '/api/corbeille'),
  purgeTrash: (id?: string, version?: string) =>
    req<{ deleted: number }>('DELETE', `/api/trash${id && version ? `?id=${encodeURIComponent(id)}&version=${encodeURIComponent(version)}` : ''}`),
  formulaSheet: (course: string, exam?: ExamId) =>
    req<{ course: string; exam: ExamId | null; text: string; source: '' | 'exam' | 'course' | 'bank'; course_text: string }>('GET', `/api/formula-sheets/${encodeURIComponent(course)}${exam !== undefined ? `?exam=${exam}` : ''}`),
  saveFormulaSheet: (course: string, p: { text: string; exam?: ExamId; for_exam?: boolean }) =>
    req<{ text: string; source: '' | 'exam' | 'course' | 'bank'; course_text: string }>('PUT', `/api/formula-sheets/${encodeURIComponent(course)}`, p),
  previewFormulaSheet: (course: string, text: string) => req<{ pdf: string }>('POST', '/api/formula-sheets/preview', { course, text }),
  gabarits: () => req<GabaritType[]>('GET', '/api/gabarits'),
  saveGabarit: (name: string, content: string) => req<GabaritType[]>('PUT', `/api/gabarits/${encodeURIComponent(name)}`, { content }),
  resetGabarit: (name: string) => req<GabaritType[]>('DELETE', `/api/gabarits/${encodeURIComponent(name)}`),
  previewGabarit: (type: string, drafts: Record<string, string>) => req<{ pdf: string }>('POST', '/api/gabarits/apercu', { type, drafts }),
  courseOutline: (course: string) => req<CourseOutline>('GET', `/api/plans-de-cours/${encodeURIComponent(course)}`),
  saveCourseOutline: (o: CourseOutline) => req<CourseOutline>('PUT', `/api/plans-de-cours/${encodeURIComponent(o.course)}`, o),
  suggestEvaluations: (course: string, plan: string) => req<Evaluation[]>('POST', `/api/plans-de-cours/${encodeURIComponent(course)}/suggest`, { plan }),
  courseOutlinePdf: (course: string, plan: string, info?: CourseOutline, template?: OutlineTemplate) =>
    req<{ pdf: string; name: string; problems: string[]; template: string }>('POST', `/api/plans-de-cours/${encodeURIComponent(course)}/pdf`, { plan, info, template }),
  outlineTemplates: () => req<OutlineTemplates>('GET', '/api/pdc-modeles'),
  createOutlineTemplate: (name: string, from?: string) => req<OutlineTemplate>('POST', '/api/pdc-modeles', { name, from }),
  saveOutlineTemplate: (t: OutlineTemplate) => req<OutlineTemplate>('PUT', `/api/pdc-modeles/${encodeURIComponent(t.id)}`, t),
  deleteOutlineTemplate: (id: string) => req<{ ok: boolean; trash_id?: string | null }>('DELETE', `/api/pdc-modeles/${encodeURIComponent(id)}`),
  setDefaultOutlineTemplate: (id: string) => req<{ default: string }>('POST', `/api/pdc-modeles/${encodeURIComponent(id)}/default`, {}),
  importOutlineTemplate: (file: File) => upload<OutlineTemplate>('/api/pdc-modeles/import', file),
  uploadFigure: async (file: File) => {
    const fd = new FormData(); fd.append('file', file)
    const r = await fetch('/api/figures', { method: 'POST', body: fd, headers: headersFor('POST', false) })
    if (!r.ok) throw new ApiError((await r.json()).detail ?? 'Erreur', r.status, null)
    return (await r.json()) as { name: string }
  },
}

export const authApi = {
  state: () => req<AuthState>('GET', '/api/auth/state'),
  login: (email: string, password: string) => req<{ user: AuthUser }>('POST', '/api/auth/login', { email, password }),
  logout: () => req<{ ok: boolean }>('POST', '/api/auth/logout', {}),
  signup: (p: { name: string; email: string; password: string; reason: string; website?: string }) =>
    req<{ ok: boolean; message: string }>('POST', '/api/auth/signup', p),
  signupStudent: (p: { first_name: string; last_name: string; da: string; teacher_id: number; email: string; password: string; website?: string }) =>
    req<{ ok: boolean; message: string }>('POST', '/api/auth/signup', { account: 'etudiant', ...p }),
  setup: (p: { token: string; name: string; email: string; password: string }) => req<{ user: AuthUser }>('POST', '/api/auth/setup', p),
  changePassword: (current_password: string, new_password: string) =>
    req<{ ok: boolean }>('POST', '/api/auth/password', { current_password, new_password }),
  options: () => req<ServerOptions>('GET', '/api/admin/options'),
  saveOptions: (p: ServerOptions) => req<ServerOptions>('PUT', '/api/admin/options', p),
  users: (status?: UserTab) => req<{ users: AdminUser[]; counts: Record<UserTab, number> }>('GET', `/api/admin/users${status ? `?status=${status}` : ''}`),
  act: (id: number, action: 'approve' | 'reject' | 'disable' | 'enable' | 'make-admin' | 'make-user' | 'reset-password', note?: string) =>
    req<{ user: AdminUser; temporary_password?: string }>('POST', `/api/admin/users/${id}/${action}`, note ? { note } : {}),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/api/admin/users/${id}`),
}

/** The same lists as `api`, for a library other than this tab's (the home page shows them all). */
export const libraryApi = (team: number) => ({
  courses: () => req<Course[]>('GET', '/api/courses', undefined, { team }),
  plans: () => req<PlanSummary[]>('GET', '/api/plans', undefined, { team }),
  labs: () => req<{ items: LabSummary[] }>('GET', '/api/labs', undefined, { team }).then((r) => r.items),
  exports: () => req<ExportItem[]>('GET', '/api/exports', undefined, { team }),
  quizzes: (course: string) => req<QuizSummary[]>('GET', `/api/quizzes?course=${encodeURIComponent(course)}`, undefined, { team }),
})

export const teamApi = {
  /** Approved colleagues, to choose from. */
  people: () => req<{ users: Person[] }>('GET', '/api/teams/people').then((r) => r.users),
  create: (p: { name: string; course: string; plan: string; user_ids: number[]; remove_mine: boolean }) =>
    req<{ team: Team; course: string; plan: string; trash_id: string | null }>('POST', '/api/teams', p),
  update: (id: number, p: { name?: string; members?: { id: number; role: TeamRole }[] }) => req<{ team: Team | null }>('PUT', `/api/teams/${id}`, p),
  leave: (id: number) => req<{ ok: boolean }>('POST', `/api/teams/${id}/leave`, {}),
  remove: (id: number) => req<{ ok: boolean }>('DELETE', `/api/teams/${id}`),
  copy: (id: number, course: string, plan: string) => req<ImportReport>('POST', `/api/teams/${id}/copy`, { course, plan }),
}

export const shareApi = {
  list: () => req<{ shares: Share[]; users: Person[] }>('GET', '/api/shares'),
  set: (target: string, audience: 'all' | 'users', user_ids: number[]) => req<Share>('PUT', '/api/shares', { target, audience, user_ids }),
  remove: (id: number) => req<{ deleted: number }>('DELETE', `/api/shares/${id}`),
  copy: (id: string) => req<{ id: string }>('POST', '/api/shares/copy', { id }),
}

/** A LaTeX gabarit (template) of one kind of document, as GET /api/gabarits lists it. */
export interface GabaritFile {
  name: string; label: string; description: string; fields: Record<string, string>
  follows: string | null; standalone: boolean; customized: boolean
  content: string; default: string; per_course: string[]
}
export interface GabaritType { key: string; label: string; description: string; files: GabaritFile[] }
