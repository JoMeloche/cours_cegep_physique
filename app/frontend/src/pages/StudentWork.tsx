/* « Travaux » of the student space: download the énoncé, hand in the files, from a computer or a phone. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { AlertTriangle, Camera, Check, CheckCircle2, Download, FileSpreadsheet, FileText, FlaskConical, ImageIcon, Loader2, NotebookPen, Pencil, QrCode, Send, Upload, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Field, Textarea } from '@/components/ui/input'
import { dueText, onPhone, shrinkPhoto, sizeText, work, workFileUrl, workStatementUrl, type PhoneLink, type Work } from '@/lib/remises'
import { sessionName } from '@/lib/sessions'
import type { StudentHome } from '@/lib/students'
import { cn } from '@/lib/utils'

const IMAGE = /\.(png|jpe?g|webp|heic|heif)$/i
const ext = (n: string) => (/\.[^.]+$/.exec(n)?.[0] ?? '').toLowerCase()
const icon = (n: string) => (/\.(xlsx|xlsm|csv)$/i.test(n) ? <FileSpreadsheet className="h-4 w-4 shrink-0 text-success" aria-hidden />
  : IMAGE.test(n) ? <ImageIcon className="h-4 w-4 shrink-0 text-primary" aria-hidden /> : <FileText className="h-4 w-4 shrink-0 text-danger" aria-hidden />)
const list = (xs: string[]) => (xs.length < 2 ? xs.join('') : `${xs.slice(0, -1).join(', ')} et ${xs[xs.length - 1]}`)
const theFile = (labels: string[]) => list(labels.map((l) => `le fichier ${l}`))

/** What is still expected once these files are in. Photos count as a PDF: the server makes one with them. */
function lacking(w: Work, names: string[]) {
  const asked = w.formats.some((f) => f.kind === 'image')
  const have = new Set(names.map((n) => (IMAGE.test(n) && !asked ? '.pdf' : ext(n))))
  return w.formats.filter((f) => !f.ext.some((e) => have.has(e))).map((f) => f.label)
}

export default function StudentWork({ home }: { home: StudentHome }) {
  const [items, setItems] = useState<Work[] | null>(null)
  const [error, setError] = useState('')
  const load = useCallback(() => { work.list().then((r) => { setItems(r.items); setError('') }).catch((e) => setError(e.message)) }, [])
  useEffect(() => {
    load()
    // back from the camera page, or from another tab
    const back = () => { if (!document.hidden) load() }
    document.addEventListener('visibilitychange', back)
    window.addEventListener('pageshow', back)
    return () => { document.removeEventListener('visibilitychange', back); window.removeEventListener('pageshow', back) }
  }, [load])
  if (error && !items) return <p role="alert" className="text-sm text-danger">{error} <button className="cursor-pointer underline" onClick={load}>Réessayer</button></p>
  if (!items) return <div className="grid place-items-center p-12"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" aria-label="Chargement" /></div>
  const change = (w: Work) => setItems((cur) => cur!.map((x) => (x.id === w.id && x.enrolment === w.enrolment ? w : x)))
  const title = (w: Work) => home.enrolments.flatMap((e) => e.classes).find((c) => c.course === w.course)?.title || w.course
  // first what is left to do: nothing handed in, or a file missing
  const todo = items.filter((w) => w.open && !w.handed_by && (!w.depot || w.depot.missing.length))
  const done = items.filter((w) => !todo.includes(w)).reverse()
  return <>
    <h1 className="sr-only">Mes travaux à remettre</h1>
    {!items.length && <Card><CardBody className="grid place-items-center gap-2 py-12 text-center">
      <NotebookPen className="h-8 w-8 text-muted-foreground" aria-hidden />
      <p className="max-w-md text-sm text-muted-foreground">Aucun travail à remettre pour l'instant. Les devoirs et les laboratoires publiés par votre enseignant apparaîtront ici.</p>
    </CardBody></Card>}
    {!!todo.length && <Section title="À remettre">{todo.map((w) => <WorkCard key={`${w.enrolment}/${w.id}`} w={w} course={title(w)} onChange={change} />)}</Section>}
    {!!done.length && <Section title="Remis ou terminés">{done.map((w) => <WorkCard key={`${w.enrolment}/${w.id}`} w={w} course={title(w)} onChange={change} />)}</Section>}
  </>
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="space-y-3"><h2 className="text-sm font-semibold text-muted-foreground">{title}</h2>{children}</section>
}

function Status({ w }: { w: Work }) {
  if (w.handed_by) return <Badge tone="success"><Check className="h-3 w-3" aria-hidden />Remis par {w.handed_by}</Badge>
  if (w.depot?.missing.length) return <Badge tone="warning"><AlertTriangle className="h-3 w-3" aria-hidden />Incomplet</Badge>
  if (w.depot) return <Badge tone={w.depot.late ? 'warning' : 'success'}><Check className="h-3 w-3" aria-hidden />{w.depot.late ? 'Remis en retard' : 'Remis'}</Badge>
  return <Badge tone={w.overdue ? 'danger' : 'primary'}>{w.overdue ? 'En retard' : 'À remettre'}</Badge>
}

function WorkCard({ w, course, onChange }: { w: Work; course: string; onChange: (w: Work) => void }) {
  const Icon = w.kind === 'lab' ? FlaskConical : NotebookPen
  const [editing, setEditing] = useState(false)
  const form = w.open && !w.handed_by && (!w.depot || editing)
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden />{w.title}</span>}
        description={<>{[course, sessionName(w.session), w.teacher].filter(Boolean).join(' · ')}<br /><span className={cn('font-medium', w.overdue && !w.depot ? 'text-danger' : 'text-foreground')}>Pour le {dueText(w.due)}</span></>}
        action={<Status w={w} />} />
      <CardBody className="space-y-4">
        {w.instructions && <p className="whitespace-pre-wrap text-sm">{w.instructions}</p>}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {w.statement && <a href={workStatementUrl(w)} className="inline-flex h-9 items-center gap-2 rounded-lg border bg-card px-3.5 text-sm font-medium hover:bg-muted"><Download className="h-4 w-4" aria-hidden />Télécharger {w.kind === 'lab' ? 'le laboratoire' : 'le devoir'}</a>}
          {!!w.formats.length && <span className="text-sm text-muted-foreground">À déposer : {list(w.formats.map((f) => f.label))}</span>}
        </div>
        {w.depot && !form && <Sent w={w} onEdit={() => setEditing(true)} />}
        {form && <Deposit w={w} onChange={onChange} onDone={() => setEditing(false)} />}
        {!w.open && !w.handed_by && <p className="text-sm text-muted-foreground">{w.reason}</p>}
      </CardBody>
    </Card>
  )
}

function MissingNote({ labels, children }: { labels: string[]; children?: React.ReactNode }) {
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2.5 text-sm">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden />
      <span><strong className="font-semibold">Il manque {theFile(labels)}.</strong> {children}</span>
    </div>
  )
}

function Sent({ w, onEdit }: { w: Work; onEdit: () => void }) {
  const d = w.depot!
  return (
    <div className="space-y-3">
      {!!d.missing.length && <MissingNote labels={d.missing}>{w.open ? 'Votre travail est déposé, mais il est incomplet.' : ''}</MissingNote>}
      <div className="rounded-lg border">
        <div className="flex items-center gap-2 border-b px-3 py-2 text-sm"><CheckCircle2 className="h-4 w-4 shrink-0 text-success" aria-hidden />Déposé {dueText(d.at)}{d.late && ' (en retard)'}</div>
        <ul className="divide-y">{d.files.map((f) => (
          <li key={f.file} className="flex items-center gap-2 px-3 py-2 text-sm">{icon(f.name)}
            <a href={workFileUrl(w, f.file)} target="_blank" rel="noreferrer" className="min-w-0 flex-1 truncate hover:underline">{f.name}</a>
            <span className="shrink-0 text-xs text-muted-foreground">{sizeText(f.size)}</span></li>
        ))}</ul>
      </div>
      {!!d.team.length && <p className="text-sm text-muted-foreground">Avec {list(d.team)}</p>}
      {w.open && <Button variant={d.missing.length ? 'default' : 'outline'} size="sm" onClick={onEdit}>{d.missing.length ? <Upload className="h-4 w-4" /> : <Pencil className="h-4 w-4" />}{d.missing.length ? 'Ajouter le fichier manquant' : 'Modifier mon dépôt'}</Button>}
    </div>
  )
}

function Deposit({ w, onChange, onDone }: { w: Work; onChange: (w: Work) => void; onDone: () => void }) {
  const [files, setFiles] = useState<File[]>([])
  const [keep, setKeep] = useState(() => w.depot?.files ?? [])
  const [team, setTeam] = useState((w.depot?.team ?? []).join('\n'))
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const [warn, setWarn] = useState(false)
  const [phone, setPhone] = useState<PhoneLink | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const mobile = onPhone()
  const names = [...keep.map((f) => f.name), ...files.map((f) => f.name)]
  const lack = lacking(w, names)
  const nPhotos = files.filter((f) => IMAGE.test(f.name)).length

  async function add(l: FileList | File[]) {
    const all = await Promise.all(Array.from(l).map((f) => (IMAGE.test(f.name) ? shrinkPhoto(f) : f)))
    const bad = all.filter((f) => !w.accept.includes(ext(f.name)))
    if (bad.length) {
      const word = bad.some((f) => /\.(docx?|odt|pages|rtf)$/i.test(f.name)), sheet = bad.some((f) => /\.(xls|ods|numbers)$/i.test(f.name))
      toast.error(`Format non accepté : ${bad.map((f) => f.name).join(', ')}`, { duration: 9000,
        description: word ? 'Enregistrez votre document en PDF, puis déposez le PDF.' : sheet ? 'Enregistrez votre classeur au format Excel (.xlsx), puis déposez-le.' : undefined })
    }
    setFiles((cur) => [...cur, ...all.filter((f) => !bad.includes(f) && !cur.some((c) => c.name === f.name && c.size === f.size))])
  }
  async function send() {
    setWarn(false); setBusy(true)
    try {
      const r = await work.send(w, files, keep.map((f) => f.file), team.split(/[\n;]+/).map((x) => x.trim()).filter(Boolean))
      setFiles([]); onChange(r); onDone()
      if (r.depot?.missing.length) toast.warning('Travail déposé, mais incomplet', { description: `Il manque ${theFile(r.depot.missing)}.`, duration: 9000 })
      else toast.success('Travail déposé', { description: 'Votre enseignant l’a reçu.' })
    } catch (e) { toast.error((e as Error).message, { duration: 9000 }) } finally { setBusy(false) }
  }
  async function openPhone() {
    if (mobile && files.length) { toast.error('Déposez d’abord les fichiers choisis, puis prenez vos photos.'); return }
    setBusy(true)
    try {
      const p = await work.phone(w)
      if (mobile) window.location.href = `${p.path}?ici=1`; else setPhone(p)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  const choose = () => input.current?.click()
  const teamChanged = !!w.depot && team.trim() !== w.depot.team.join('\n')
  const changed = !!files.length || (!!w.depot && !!keep.length && keep.length < w.depot.files.length) || (teamChanged && !!keep.length)
  return (
    <div className="space-y-3">
      <input ref={input} type="file" multiple accept={w.accept.join(',') + ',image/*'} className="hidden" aria-label="Choisir des fichiers"
        onChange={(e) => { if (e.target.files) void add(e.target.files); e.target.value = '' }} />
      {mobile ? (
        <div className="grid grid-cols-2 gap-2">
          <Button className="h-12" onClick={openPhone} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Camera className="h-5 w-5" />}Prendre en photo</Button>
          <Button className="h-12" variant="outline" onClick={choose}><Upload className="h-5 w-5" />Choisir un fichier</Button>
        </div>
      ) : <>
        <button type="button" onClick={choose} onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); void add(e.dataTransfer.files) }}
          className={cn('flex w-full cursor-pointer flex-col items-center gap-1.5 rounded-xl border-2 border-dashed px-6 py-7 text-center transition-colors', drag ? 'border-primary bg-accent' : 'hover:border-primary/50 hover:bg-muted/50')}>
          <Upload className="h-5 w-5 text-primary" aria-hidden />
          <span className="text-sm font-medium">Glissez vos fichiers ici, ou cliquez pour les choisir</span>
          <span className="text-xs text-muted-foreground">{w.kind === 'lab' ? 'PDF, Excel (.xlsx) ou photos' : 'PDF ou photos'}, 20 Mo au plus par fichier</span>
        </button>
        <button type="button" onClick={openPhone} disabled={busy} className="flex w-full cursor-pointer items-center gap-3 rounded-xl border bg-card px-4 py-3 text-left transition-colors hover:bg-muted disabled:opacity-50">
          <QrCode className="h-5 w-5 shrink-0 text-primary" aria-hidden />
          <span className="text-sm"><span className="block font-medium">Photographier mes feuilles avec mon cellulaire</span><span className="block text-xs text-muted-foreground">Un code QR ouvre l’appareil photo, sans vous reconnecter.</span></span>
        </button>
      </>}
      {!!names.length && (
        <ul className="divide-y rounded-lg border">
          {keep.map((f) => <FileRow key={f.file} name={f.name} size={f.size} note="déjà déposé" onRemove={() => setKeep(keep.filter((x) => x !== f))} />)}
          {files.map((f) => <FileRow key={f.name + f.size} name={f.name} size={f.size} onRemove={() => setFiles(files.filter((x) => x !== f))} />)}
        </ul>
      )}
      {nPhotos > 0 && !w.formats.some((f) => f.kind === 'image') && <p className="text-xs text-muted-foreground">{nPhotos > 1 ? `Vos ${nPhotos} photos deviendront les pages d’un seul PDF, dans cet ordre.` : 'Votre photo deviendra un PDF.'}</p>}
      {!!names.length && !!lack.length && <MissingNote labels={lack}>Ajoutez-le avant de déposer.</MissingNote>}
      {w.kind === 'lab' && <Field label="Coéquipiers" hint="Un nom par ligne. Un seul dépôt suffit pour toute l’équipe. Laissez vide si vous êtes seul(e).">
        <Textarea className="min-h-[2.5rem]" rows={team.includes('\n') ? 3 : 1} value={team} onChange={(e) => setTeam(e.target.value)} placeholder="Prénom Nom" />
      </Field>}
      <div className="flex justify-end gap-2">
        {w.depot && <Button variant="ghost" onClick={onDone}>Annuler</Button>}
        <Button className={cn(mobile && 'h-12 flex-1')} onClick={() => (lack.length ? setWarn(true) : void send())} disabled={busy || !changed}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}{w.depot ? 'Déposer de nouveau' : 'Déposer mon travail'}</Button>
      </div>
      <Dialog open={warn} onOpenChange={setWarn} title={`Il manque ${theFile(lack)}`}
        description={`Votre enseignant demande ${list(w.formats.map((f) => f.label))} pour ce travail. Vous pouvez déposer maintenant et ajouter le reste plus tard, mais votre travail sera marqué incomplet d’ici là.`}>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="outline" onClick={() => void send()}>Déposer quand même</Button>
          <Button autoFocus onClick={() => { setWarn(false); choose() }}><Upload className="h-4 w-4" />Ajouter le fichier</Button>
        </div>
      </Dialog>
      {phone && <PhoneDialog w={w} link={phone} onClose={() => setPhone(null)} onReceived={(r) => { onChange(r); setPhone(null); if (!files.length) onDone(); else setKeep(r.depot!.files) }} />}
    </div>
  )
}

function FileRow({ name, size, note, onRemove }: { name: string; size: number; note?: string; onRemove: () => void }) {
  return (
    <li className="flex items-center gap-2 px-3 py-2 text-sm">{icon(name)}<span className="min-w-0 flex-1 truncate">{name}</span>
      <span className="shrink-0 text-xs text-muted-foreground">{note ?? sizeText(size)}</span>
      <button type="button" aria-label={`Retirer ${name}`} title="Retirer" onClick={onRemove} className="-mr-1 shrink-0 cursor-pointer rounded p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"><X className="h-4 w-4" /></button>
    </li>
  )
}

/** The QR code; closes by itself when the pages sent by the phone are in. */
function PhoneDialog({ w, link, onClose, onReceived }: { w: Work; link: PhoneLink; onClose: () => void; onReceived: (w: Work) => void }) {
  const before = useRef(w.depot?.at ?? '')
  const received = useRef(onReceived)
  received.current = onReceived
  useEffect(() => {
    const t = setInterval(() => {
      work.get(w).then((r) => {
        if (!r.depot || r.depot.at === before.current) return
        clearInterval(t)
        toast.success('Travail déposé à partir du cellulaire', r.depot.missing.length ? { description: `Il manque encore ${theFile(r.depot.missing)}.`, duration: 9000 } : undefined)
        received.current(r)
      }).catch(() => { /* the next one */ })
    }, 2500)
    return () => clearInterval(t)
  }, [w.id, w.enrolment]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()} title="Déposer avec mon cellulaire" description="Scannez ce code avec l’appareil photo de votre cellulaire, photographiez chaque page, puis déposez.">
      <div className="mx-auto w-56 max-w-full rounded-xl border bg-white p-2" role="img" aria-label="Code QR" dangerouslySetInnerHTML={{ __html: link.qr.replace(/<svg /, '<svg style="width:100%;height:auto" ') }} />
      <p className="mt-3 text-center text-xs text-muted-foreground">Ce code est à vous seul et reste valide {link.minutes} minutes.</p>
      {link.warning && <p className="mt-3 rounded-lg bg-warning/10 p-2.5 text-xs text-warning">{link.warning}</p>}
      <p className="mt-4 flex items-center justify-center gap-2 text-sm"><Loader2 className="h-4 w-4 animate-spin text-muted-foreground" aria-hidden />En attente de votre cellulaire…</p>
    </Dialog>
  )
}
