/* Publish a homework or a lab to the students, or change what was published. */
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { FileText, FlaskConical, Loader2, NotebookPen, Send, Upload } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DatePicker } from '@/components/ui/datepicker'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Label, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented, Switch } from '@/components/ui/switch'
import { KIND_LABEL, remises, type FileKind, type Remise, type RemiseChoices, type RemiseForm } from '@/lib/remises'
import { currentScope, sessionName } from '@/lib/sessions'
import { cn, isoDate } from '@/lib/utils'

const OWN = '__pdf'
const DEFAULT_TIME = '23:59'
const HINT: Partial<Record<FileKind, string>> = { pdf: 'PDF (les photos deviennent un PDF)' }
const inDays = (n: number) => { const d = new Date(); d.setDate(d.getDate() + n); return isoDate(d) }
export interface Preset { devoir?: string; labo?: string }

export function RemiseDialog({ remise, preset, onClose, onSaved }: { remise: Remise | null; preset?: Preset; onClose: () => void; onSaved: (r: Remise) => void }) {
  const [src, setSrc] = useState<RemiseChoices | null>(null)
  const [kind, setKind] = useState<'devoir' | 'lab'>(remise?.kind ?? (preset?.labo ? 'lab' : 'devoir'))
  const [place, setPlace] = useState(remise ? `${remise.course}|${remise.session}` : '')
  const [homework, setHomework] = useState(remise ? remise.folder || OWN : '')
  const [lab, setLab] = useState(remise?.kind === 'lab' ? `${remise.lab}|${remise.variant}` : '')
  const [title, setTitle] = useState(remise?.title ?? '')
  const [titled, setTitled] = useState(!!remise)            // the teacher typed the title: a new choice leaves it
  const [due, setDue] = useState<Record<string, string>>(() => Object.fromEntries((remise?.targets ?? []).map((t) => [t.key, t.due])))
  const [formats, setFormats] = useState<FileKind[]>(remise?.formats ?? ['pdf'])
  const [late, setLate] = useState(remise?.late ?? true)
  const [opens, setOpens] = useState(remise?.opens ?? '')
  const [text, setText] = useState(remise?.instructions ?? '')
  const [points, setPoints] = useState(String(remise?.points ?? 10))
  const [statement, setStatement] = useState<'auto' | 'file' | 'none'>(remise?.statement ?? 'auto')
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => { remises.choices().then(setSrc).catch((e) => { toast.error(e.message); onClose() }) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const places = useMemo(() => [...new Map((src?.classes ?? []).map((c) => [`${c.course}|${c.session}`, c])).values()], [src])
  const [course, session] = place.split('|')
  const groups = (src?.classes ?? []).filter((c) => c.course === course && c.session === session)
  const homeworks = (src?.homeworks ?? []).filter((h) => h.course === course && h.session === session)
  const labs = (src?.labs ?? []).filter((l) => l.course === course)
  const chosen = labs.find((l) => `${l.id}|${l.variant}` === lab)

  // what the choices of the bank and the échéancier already say; a published work keeps its own
  function pickPlace(v: string, s = src!) {
    setPlace(v)
    const [c, ss] = v.split('|')
    const h = s.homeworks.find((x) => `${x.course}|${x.folder}` === preset?.devoir) ?? s.homeworks.find((x) => x.course === c && x.session === ss)
    const l = s.labs.find((x) => `${x.id}|${x.variant}` === preset?.labo || x.id === preset?.labo) ?? s.labs.find((x) => x.course === c)
    pickHomework(h && h.course === c && h.session === ss ? h.folder : OWN, v, s)
    if (l && l.course === c) setLab(`${l.id}|${l.variant}`); else setLab('')
    if (kind === 'lab' && l) pickLab(`${l.id}|${l.variant}`, v, s)
  }
  const keysOf = (v: string, s: RemiseChoices) => s.classes.filter((c) => `${c.course}|${c.session}` === v).map((c) => c.key)
  function pickHomework(folder: string, v = place, s = src!) {
    setHomework(folder)
    const h = s.homeworks.find((x) => x.folder === folder && `${x.course}|${x.session}` === v)
    if (!titled) setTitle(h?.title ?? '')
    setFormats(['pdf']); setStatement(h ? 'auto' : 'file')
    setDue(Object.fromEntries(keysOf(v, s).map((k) => [k, `${h?.date || inDays(7)}T${DEFAULT_TIME}`])))
  }
  function pickLab(key: string, v = place, s = src!) {
    setLab(key)
    const l = s.labs.find((x) => `${x.id}|${x.variant}` === key)
    if (!l) return
    if (!titled) setTitle(`${l.number ? `Labo ${l.number} · ` : ''}${l.title}`)
    setFormats(l.files); setStatement('auto')
    const known = keysOf(v, s)
    const planned = known.filter((k) => l.due[k]?.due)
    setDue(Object.fromEntries((planned.length ? planned : known).map((k) => [k, `${l.due[k]?.due || inDays(7)}T${DEFAULT_TIME}`])))
  }
  function pickKind(k: 'devoir' | 'lab') {
    setKind(k)
    if (k === 'lab') pickLab(lab || (labs[0] ? `${labs[0].id}|${labs[0].variant}` : '')); else pickHomework(homework || OWN)
  }
  useEffect(() => {
    if (!src || remise || !places.length) return
    const asked = src.homeworks.find((h) => `${h.course}|${h.folder}` === preset?.devoir)
    const labCourse = preset?.labo?.split('/')[0]
    const scope = currentScope()
    const p = places.find((c) => asked && c.course === asked.course && c.session === asked.session) ?? places.find((c) => c.course === labCourse)
      ?? places.find((c) => c.course === scope.course && (!scope.session || c.session === scope.session)) ?? places[0]
    pickPlace(`${p.course}|${p.session}`)
  }, [src]) // eslint-disable-line react-hooks/exhaustive-deps

  const own = kind === 'devoir' && homework === OWN
  const rows = [...groups.map((g) => ({ key: g.key, group: g.group, plan: g.plan })),
    ...(remise?.targets ?? []).filter((t) => !groups.some((g) => g.key === t.key)).map((t) => ({ key: t.key, group: t.group, plan: t.plan }))]
  const picked = rows.filter((r) => due[r.key])
  const needsFile = statement === 'file' && !file && !(remise?.statement === 'file')
  const ready = !!title.trim() && !!picked.length && !needsFile && (kind === 'devoir' || !!lab)
  async function save() {
    setBusy(true)
    const [labId, variant] = lab.split('|')
    const p: RemiseForm = { kind, course, session, folder: own ? '' : homework, lab: kind === 'lab' ? labId : '', variant: kind === 'lab' ? variant ?? '' : '',
      title, instructions: text, targets: picked.map((r) => ({ key: r.key, due: due[r.key] })), formats, late, opens, points, statement }
    try {
      const r = remise ? await remises.edit(remise.id, p, file) : await remises.publish(p, file)
      toast.success(remise ? 'Travail modifié' : 'Travail publié', remise ? undefined : { description: r.n_students ? `${r.n_students} étudiant${r.n_students > 1 ? 's' : ''} le ${r.n_students > 1 ? 'voient' : 'voit'} dans son espace.` : 'Vos étudiants le verront dès que vous les aurez acceptés.' })
      onSaved(r)
    } catch (e) { toast.error((e as Error).message, { duration: 9000 }) } finally { setBusy(false) }
  }
  const kinds: FileKind[] = kind === 'lab' ? ['pdf', 'excel', 'image', 'texte'] : ['pdf', 'image']
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()} className="max-w-2xl" title={remise ? 'Modifier le travail' : 'Publier un travail à remettre'}
      description="Vos étudiants acceptés le téléchargent et déposent leur copie dans leur espace. Les copies arrivent directement dans la correction.">
      {!src ? <div className="grid place-items-center py-16"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
        : !remise && !places.length ? <p className="text-sm text-muted-foreground">Aucun cours pour cette session. Créez d’abord un <Link to="/echeancier" className="text-primary hover:underline">échéancier</Link>.</p> : (
        <div className="space-y-5">
          {!remise && <>
            <Segmented aria-label="Type de travail" value={kind} onChange={pickKind} options={[
              { value: 'devoir', label: <span className="flex items-center gap-1.5"><NotebookPen className="h-4 w-4" />Devoir</span> },
              { value: 'lab', label: <span className="flex items-center gap-1.5"><FlaskConical className="h-4 w-4" />Laboratoire</span> }]} />
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Cours et session"><Select value={place} onChange={(v) => pickPlace(v)} options={places.map((c) => ({ value: `${c.course}|${c.session}`, label: `${c.course} · ${sessionName(c.session)}` }))} /></Field>
              {kind === 'devoir'
                ? <Field label="Devoir"><Select value={homework} onChange={(v) => pickHomework(v)} options={[...homeworks.map((h) => ({ value: h.folder, label: `${h.title} (produit ici)` })), { value: OWN, label: 'Mon propre PDF' }]} /></Field>
                : <Field label="Laboratoire" hint={!labs.length ? 'Aucun laboratoire avec une grille d’évaluation dans ce cours.' : undefined}>
                    <Select value={lab} onChange={(v) => pickLab(v)} placeholder="Choisir un laboratoire" options={labs.map((l) => ({ value: `${l.id}|${l.variant}`, label: `${l.number ? `Labo ${l.number} · ` : ''}${l.title}${l.variant ? ` · ${l.variant}` : ''}` }))} /></Field>}
            </div>
          </>}
          <Field label="Titre"><Input value={title} maxLength={160} onChange={(e) => { setTitle(e.target.value); setTitled(true) }} placeholder={kind === 'lab' ? 'ex. Labo 2 · Pendule' : 'ex. Devoir 2'} /></Field>

          {(own || kind === 'lab') && <div className="space-y-2">
            <Label>Document à télécharger</Label>
            <div className="flex flex-wrap items-center gap-2">
              <Segmented aria-label="Document à télécharger" value={statement} onChange={setStatement} options={[
                ...(kind === 'lab' ? [{ value: 'auto' as const, label: 'Le labo de la banque' }] : []), { value: 'file' as const, label: 'Mon PDF' }, { value: 'none' as const, label: 'Aucun' }]} />
              {statement === 'file' && <Button size="sm" variant="outline" onClick={() => input.current?.click()}>{file ? <FileText className="h-4 w-4" /> : <Upload className="h-4 w-4" />}<span className="max-w-56 truncate">{file?.name ?? (remise?.statement === 'file' ? 'Remplacer le PDF' : 'Choisir le PDF')}</span></Button>}
              <input ref={input} type="file" accept=".pdf" className="hidden" aria-label="PDF de l’énoncé" onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = '' }} />
            </div>
          </div>}

          <div className="space-y-2">
            <Label>Groupes et date de remise</Label>
            {rows.map((g) => {
              const on = !!due[g.key], [d, h] = (due[g.key] || `${inDays(7)}T${DEFAULT_TIME}`).split('T')
              return (
                <div key={g.key} className={cn('flex flex-wrap items-center gap-3 rounded-lg border px-3 py-2', on && 'border-primary/50 bg-accent/50')}>
                  <label className="flex min-w-28 flex-1 cursor-pointer items-center gap-2.5 text-sm font-medium">
                    <input type="checkbox" checked={on} className="h-4 w-4 accent-[var(--primary)]" onChange={() => setDue(on ? { ...due, [g.key]: '' } : { ...due, [g.key]: `${d}T${h}` })} />
                    <span>{g.group ? `Groupe ${g.group}` : 'Tout le cours'}{rows.some((x) => x !== g && x.group === g.group) && <span className="block text-xs font-normal text-muted-foreground">{g.plan || 'sans échéancier'}</span>}</span>
                  </label>
                  {on && <div className="flex w-full items-center gap-2 sm:w-auto">
                    <div className="min-w-0 flex-1 sm:w-60"><DatePicker value={new Date(`${d}T12:00:00`)} onChange={(x) => setDue({ ...due, [g.key]: `${isoDate(x)}T${h}` })} /></div>
                    <Input type="time" aria-label={`Heure de remise${g.group ? `, groupe ${g.group}` : ''}`} className="w-28 shrink-0" value={h} onChange={(e) => e.target.value && setDue({ ...due, [g.key]: `${d}T${e.target.value}` })} />
                  </div>}
                </div>
              )
            })}
          </div>

          <div className="space-y-2">
            <Label>Fichiers exigés</Label>
            <div className="flex flex-wrap gap-2">{kinds.map((k) => {
              const on = formats.includes(k)
              return <label key={k} className={cn('flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-sm', on && 'border-primary/50 bg-accent font-medium')}>
                <input type="checkbox" className="h-4 w-4 accent-[var(--primary)]" checked={on} onChange={() => setFormats(on ? formats.filter((x) => x !== k) : [...formats, k])} />{HINT[k] ?? KIND_LABEL[k]}</label>
            })}</div>
            <p className="text-xs text-muted-foreground">L’étudiant est averti s’il en manque un. Il peut déposer quand même et compléter ensuite.{chosen && !chosen.files.length ? ' Ce labo n’indique pas les fichiers attendus : cochez-les ici.' : ''}</p>
          </div>

          <Field label="Consignes (facultatif)"><Textarea value={text} maxLength={2000} rows={2} onChange={(e) => setText(e.target.value)} /></Field>
          <div className="flex flex-wrap items-end gap-x-6 gap-y-4">
            <label className="flex cursor-pointer items-center gap-2.5 pb-2 text-sm"><Switch checked={late} onChange={setLate} aria-label="Accepter les retards" />Accepter les retards</label>
            <Field label="Visible à partir du" className="w-44"><Input type="date" value={opens} onChange={(e) => setOpens(e.target.value)} /></Field>
            {own && !remise && <Field label="Points" className="w-24"><Input inputMode="decimal" value={points} onChange={(e) => setPoints(e.target.value)} /></Field>}
          </div>
          {own && !remise && <p className="text-xs text-muted-foreground">Le devoir vaut une seule note sur {points || '10'}. Vous pourrez détailler le barème dans la correction.</p>}
        </div>
      )}
      <div className="mt-6 flex justify-end gap-2 border-t pt-4">
        <Button variant="ghost" onClick={onClose}>Annuler</Button>
        <Button onClick={save} disabled={!src || !ready || busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}{remise ? 'Enregistrer' : 'Publier'}</Button>
      </div>
    </Dialog>
  )
}
