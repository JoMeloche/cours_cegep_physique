import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Download, FolderOpen, GraduationCap, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { Segmented, Switch } from '@/components/ui/switch'
import {
  api, moodleCourseUrl, type CoursePlan, type MoodleCourseOptions, type MoodleCourseResult, type SemesterCalendar,
} from '@/lib/api'

const STORE = 'examgen.moodleCourse'

function loadOptions(): MoodleCourseOptions {
  const d: MoodleCourseOptions = { layout: 'themes', newest_first: true, reveal_weeks: false, due_time: '23:59', hand_in_assignments: true, calendar_file: true }
  try { return { ...d, ...JSON.parse(localStorage.getItem(STORE) || '{}') } } catch { return d }
}

/** The whole course (weeks, Échéancier, labs, assignments, quizzes, exams) as a Moodle backup to restore. */
export function MoodleCourseDialog({ open, onOpenChange, plan, calendar, dirty, group }: {
  open: boolean; onOpenChange: (v: boolean) => void; plan: CoursePlan; calendar?: SemesterCalendar; dirty: boolean
  /** the group whose dates the course takes (one Moodle backup per group) */
  group?: string
}) {
  const [o, setO] = useState<MoodleCourseOptions>(loadOptions)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<MoodleCourseResult | null>(null)
  useEffect(() => { if (open) setResult(null) }, [open])
  const set = (p: Partial<MoodleCourseOptions>) => {
    const n = { ...o, ...p }
    setO(n); setResult(null)
    try { localStorage.setItem(STORE, JSON.stringify(n)) } catch { /* private window */ }
  }

  async function build() {
    setBusy(true)
    try {
      const r = await api.moodleCourse(plan, o, calendar, group)
      setResult(r)
      if (r.path) api.open(r.path, true).catch(() => {})
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }

  const rep = result?.report
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={plan.groups.length > 1 && group ? `Cours Moodle (.mbz) · groupe ${group}` : 'Cours Moodle (.mbz)'} className="max-w-2xl"
      description="Tout le cours dans une sauvegarde Moodle : une section par semaine, l'échéancier, les laboratoires et leurs remises, les quiz avec leurs dates, les examens. Dans Moodle : Administration du cours › Restauration.">
      <div className="space-y-4">
        <Field label="Organisation">
          <Segmented aria-label="Organisation" value={o.layout ?? 'themes'} onChange={(v) => set({ layout: v })} options={[
            { value: 'themes', label: 'Semaines + sections Quiz, Labos, Examens' },
            { value: 'weeks', label: 'Tout dans les semaines' },
          ]} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>Semaine en cours en haut<span className="block text-xs text-muted-foreground">La semaine 1 en bas, comme dans votre cours</span></span>
            <Switch checked={!!o.newest_first} onChange={(v) => set({ newest_first: v })} aria-label="Semaine en cours en haut" />
          </label>
          <label className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>Ouvrir chaque semaine le lundi<span className="block text-xs text-muted-foreground">Restriction par date sur les sections</span></span>
            <Switch checked={!!o.reveal_weeks} onChange={(v) => set({ reveal_weeks: v })} aria-label="Ouvrir chaque semaine le lundi" />
          </label>
          <label className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>Devoir pour chaque « À remettre »<span className="block text-xs text-muted-foreground">En plus des travaux de labo</span></span>
            <Switch checked={!!o.hand_in_assignments} onChange={(v) => set({ hand_in_assignments: v })} aria-label="Devoir pour chaque remise" />
          </label>
          <label className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>Calendrier .ics pour les étudiants<span className="block text-xs text-muted-foreground">À importer dans Google Agenda, Apple ou Outlook</span></span>
            <Switch checked={o.calendar_file !== false} onChange={(v) => set({ calendar_file: v })} aria-label="Calendrier .ics pour les étudiants" />
          </label>
          <Field label="Heure limite des remises" hint="Sauf si l'encadré du labo donne l'heure (« à 8 h 10 »)">
            <Input type="time" value={o.due_time ?? '23:59'} onChange={(e) => set({ due_time: e.target.value })} />
          </Field>
        </div>
        {dirty && <p className="text-xs text-muted-foreground">L'export prend l'échéancier tel qu'il est à l'écran, même non enregistré.</p>}

        {rep && (
          <div className="rounded-lg border bg-muted/40 p-3 text-sm">
            <div className="flex items-center gap-2 font-medium"><CheckCircle2 className="h-4 w-4 text-emerald-600" />{result!.name} · {(result!.size / 1e6).toFixed(1)} Mo</div>
            <p className="mt-1 text-muted-foreground">
              {rep.sections} sections · {rep.quizzes} quiz ({rep.questions} questions) · {rep.lab_pdfs}/{rep.labs} labos en PDF · {rep.assignments} devoirs · {rep.exams} examens
            </p>
            {rep.warnings.length > 0 && (
              <ul className="mt-2 max-h-40 space-y-1 overflow-auto text-xs">
                {rep.warnings.map((w, i) => <li key={i} className="flex gap-1.5"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />{w}</li>)}
              </ul>
            )}
          </div>
        )}

        <div className="flex justify-end gap-2">
          {result && !result.path && (
            <a href={moodleCourseUrl(result.id)} download={result.name}>
              <Button><Download className="h-4 w-4" />Télécharger</Button>
            </a>
          )}
          {result?.path && <Button variant="outline" onClick={() => api.open(result.path!, true)}><FolderOpen className="h-4 w-4" />Afficher le fichier</Button>}
          <Button variant={result ? 'outline' : 'default'} onClick={build} disabled={busy}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <GraduationCap className="h-4 w-4" />}{result ? 'Refaire' : 'Créer la sauvegarde'}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
