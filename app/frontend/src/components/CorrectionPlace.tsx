import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { api } from '@/lib/api'
import { correction, type Job } from '@/lib/correction'
import { sessionChoices, sessionLabel } from '@/lib/sessions'
import { cn } from '@/lib/utils'

export interface Place { course: string; session: string }
const NONE = '__none'

/** Under which course and session a correction is filed (a lab already has its course). */
export function PlaceFields({ value, onChange, noCourse }: { value: Place; onChange: (v: Place) => void; noCourse?: boolean }) {
  const [courses, setCourses] = useState<string[]>([])
  useEffect(() => { if (!noCourse) api.courses().then((cs) => setCourses(cs.map((c) => c.code))).catch(() => {}) }, [noCourse])
  const known = value.course && !courses.includes(value.course) ? [...courses, value.course] : courses
  return (
    <div className={cn('grid gap-4', !noCourse && 'sm:grid-cols-2')}>
      {!noCourse && (
        <Field label="Cours">
          <Select aria-label="Cours" value={value.course || NONE} onChange={(v) => onChange({ ...value, course: v === NONE ? '' : v })}
            options={[{ value: NONE, label: 'Sans cours' }, ...known.map((c) => ({ value: c, label: c }))]} />
        </Field>
      )}
      <Field label="Session">
        <Select aria-label="Session" value={value.session} onChange={(v) => onChange({ ...value, session: v })}
          options={sessionChoices(value.session).map((s) => ({ value: s, label: sessionLabel(s) }))} />
      </Field>
    </div>
  )
}

/** File a correction elsewhere: its marks (Notes, Statistiques) follow. */
export function PlaceDialog({ open, onOpenChange, job, onSaved }: { open: boolean; onOpenChange: (v: boolean) => void; job: Job; onSaved: (j: Job) => void }) {
  const [place, setPlace] = useState<Place>({ course: job.course, session: job.session })
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (open) setPlace({ course: job.course, session: job.session }) }, [open]) // eslint-disable-line react-hooks/exhaustive-deps
  async function save() {
    setBusy(true)
    try { onSaved(await correction.place(job.id, place)); onOpenChange(false); toast.success('Correction classée') }
    catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Classer cette correction"
      description={job.kind === 'lab' ? `Laboratoire du cours ${job.course}. Les notes déjà confirmées suivent dans la session choisie.` : 'Les notes déjà confirmées suivent dans Notes et Statistiques.'}>
      <PlaceFields value={place} onChange={setPlace} noCourse={job.kind === 'lab'} />
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="outline" onClick={() => onOpenChange(false)}>Annuler</Button>
        <Button onClick={save} disabled={busy}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}Classer</Button>
      </div>
    </Dialog>
  )
}
