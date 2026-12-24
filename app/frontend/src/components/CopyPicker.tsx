/* The student copies of a correction, before they are read: files dropped or chosen, the zip of a platform, photos from
   a phone. Used by a new correction and to add late copies to an existing one. */
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { CheckCircle2, FileArchive, FileSpreadsheet, FileText, ImageIcon, Loader2, QrCode, Smartphone, Upload, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { correction, phoneFileUrl, type PhoneSession } from '@/lib/correction'
import { cn } from '@/lib/utils'

function fileIcon(name: string) {
  const n = name.toLowerCase()
  if (/\.(xlsx|xlsm|csv)$/.test(n)) return <FileSpreadsheet className="h-4 w-4 text-success" />
  if (/\.(png|jpe?g|webp)$/.test(n)) return <ImageIcon className="h-4 w-4 text-primary" />
  if (n.endsWith('.zip')) return <FileArchive className="h-4 w-4 text-primary" />
  return <FileText className="h-4 w-4 text-danger" />
}

/** storageKey: where this browser remembers the phone session, so its copies survive a change of page. */
export function useCopyPicker(kind: 'exam' | 'lab', storageKey: string) {
  const [files, setFiles] = useState<File[]>([])
  const [phone, setPhone] = useState<PhoneSession | null>(null)
  const [qrOpen, setQrOpen] = useState(false)
  const phoneId = phone?.id
  // the phone's copies arrive while the QR code is open, and until the reading is launched
  useEffect(() => {
    if (!phoneId) return
    const t = setInterval(() => {
      correction.phoneStatus(phoneId).then((p) => setPhone((cur) => {
        if (cur && p.copies.length > cur.copies.length) toast.success(`Reçu du téléphone : ${p.copies[p.copies.length - 1].name || p.copies[p.copies.length - 1].file}`)
        return cur ? { ...cur, ...p } : cur
      })).catch(() => {})
    }, 2500)
    return () => clearInterval(t)
  }, [phoneId])
  // copies already received survive a change of page: the phone session is found again
  useEffect(() => {
    let id = ''
    try { id = sessionStorage.getItem(storageKey) ?? '' } catch { /* private mode */ }
    if (id) correction.phoneStatus(id).then((p) => setPhone((cur) => cur ?? p)).catch(() => { try { sessionStorage.removeItem(storageKey) } catch { /* */ } })
  }, [storageKey])
  useEffect(() => { try { if (phoneId) sessionStorage.setItem(storageKey, phoneId); else sessionStorage.removeItem(storageKey) } catch { /* */ } }, [phoneId, storageKey])
  const phoneCopies = phone?.copies ?? []
  const accept = (kind !== 'lab' ? '.pdf,.png,.jpg,.jpeg,.webp' : '.pdf,.png,.jpg,.jpeg,.webp,.xlsx,.xlsm,.csv') + ',.zip'
  const ok = (f: File) => accept.split(',').some((e) => f.name.toLowerCase().endsWith(e))
  function add(list: FileList | File[]) {
    const all = Array.from(list)
    const bad = all.filter((f) => !ok(f))
    if (bad.length) toast.error(`Ignoré : ${bad.map((f) => f.name).join(', ')}`)
    setFiles((cur) => [...cur, ...all.filter((f) => ok(f) && !cur.some((c) => c.name === f.name && c.size === f.size))])
  }
  // same stem = one student's copy (rapport.pdf + données.xlsx); a Moodle or Omnivox zip: one copy per student,
  // counted by the server
  const isZip = (f: File) => f.name.toLowerCase().endsWith('.zip')
  const nZips = files.filter(isZip).length
  const nCopies = new Set(files.filter((f) => !isZip(f)).map((f) => f.name.replace(/\.[^.]+$/, '').toLowerCase())).size + phoneCopies.length
  return { kind, files, setFiles, phone, setPhone, qrOpen, setQrOpen, phoneCopies, accept, add, nCopies, nZips }
}

export function CopyPicker({ picker, onOpenPhone, disabled }: { picker: ReturnType<typeof useCopyPicker>; onOpenPhone: (replace?: string) => void; disabled?: boolean }) {
  const { kind, files, setFiles, phone, setPhone, qrOpen, setQrOpen, phoneCopies, accept, add, nCopies, nZips } = picker
  const [drag, setDrag] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  return (
    <>
      <div role="button" tabIndex={0} onClick={() => input.current?.click()} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') input.current?.click() }}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files) }}
        className={cn('flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors',
          drag ? 'border-primary bg-accent' : 'hover:border-primary/50 hover:bg-muted/50')}>
        <div className="grid h-11 w-11 place-items-center rounded-full bg-accent text-primary"><Upload className="h-5 w-5" /></div>
        <div className="text-sm font-medium">Déposez les copies ici, ou cliquez pour choisir</div>
        <div className="text-xs text-muted-foreground">{kind !== 'lab' ? 'PDF numérisés, PDF remplis ou photos (PNG, JPG)' : 'PDF, photos, Excel (.xlsx) ou CSV'}</div>
        <div className="text-xs text-muted-foreground">ou le <span className="font-medium text-foreground">zip des travaux remis</span> téléchargé de Moodle ou d’Omnivox : une copie par étudiant ou par équipe</div>
        <input ref={input} type="file" multiple accept={accept} className="hidden" onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = '' }} />
      </div>
      <button type="button" onClick={() => (phone?.active ? setQrOpen(true) : onOpenPhone(phone?.id))} disabled={disabled}
        className="flex w-full cursor-pointer items-center gap-3 rounded-xl border bg-card px-4 py-3 text-left transition-colors hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50">
        <div className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-accent text-primary"><Smartphone className="h-5 w-5" /></div>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium">Photographier les copies avec un téléphone</div>
          <div className="text-xs text-muted-foreground">{phone ? `${phoneCopies.length} copie${phoneCopies.length > 1 ? 's' : ''} reçue${phoneCopies.length > 1 ? 's' : ''} · ${phone.active ? 'code QR actif' : 'code expiré, cliquez pour un nouveau'}` : 'Un code QR ouvre l’appareil photo du téléphone ; les photos arrivent ici, sans passer par la galerie.'}</div>
        </div>
        <QrCode className="h-5 w-5 shrink-0 text-muted-foreground" />
      </button>
      {!!phoneCopies.length && (
        <div className="flex max-h-40 flex-wrap gap-1.5 overflow-auto">
          {phoneCopies.map((c) => (
            <span key={c.file} className="flex max-w-full items-center gap-1.5 rounded-md border bg-card px-2 py-1 text-xs">
              <Smartphone className="h-3.5 w-3.5 text-primary" />
              <a href={phoneFileUrl(phone!.id, c.file)} target="_blank" rel="noreferrer" className="truncate hover:underline">{c.name || c.file}</a>
              <span className="text-muted-foreground">{c.pages} p.</span>
              <button aria-label={`Retirer ${c.name || c.file}`} className="cursor-pointer text-muted-foreground hover:text-foreground"
                onClick={() => correction.phoneRemove(phone!.id, c.file).then((p) => setPhone({ ...phone!, ...p })).catch((e) => toast.error(e.message))}><X className="h-3 w-3" /></button>
            </span>
          ))}
        </div>
      )}
      {phone && <PhoneDialog open={qrOpen} onOpenChange={setQrOpen} phone={phone} onRenew={() => onOpenPhone(phone.id)} />}
      {!!files.length && (
        <div className="space-y-2">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>{files.length} fichier{files.length > 1 ? 's' : ''}{nCopies ? ` · ${nCopies} copie${nCopies > 1 ? 's' : ''}` : ''}{nZips ? `${nCopies ? ' + ' : ' · '}les copies du zip, une par remise` : ''}</span>
            <button className="cursor-pointer hover:text-foreground" onClick={() => setFiles([])}>Tout retirer</button>
          </div>
          <div className="flex max-h-48 flex-wrap gap-1.5 overflow-auto">
            {files.map((f) => (
              <span key={f.name + f.size} className="flex max-w-full items-center gap-1.5 rounded-md border bg-card px-2 py-1 text-xs">
                {fileIcon(f.name)}<span className="truncate">{f.name}</span>
                <button aria-label={`Retirer ${f.name}`} className="cursor-pointer text-muted-foreground hover:text-foreground" onClick={() => setFiles(files.filter((x) => x !== f))}><X className="h-3 w-3" /></button>
              </span>
            ))}
          </div>
        </div>
      )}
    </>
  )
}

function PhoneDialog({ open, onOpenChange, phone, onRenew }: { open: boolean; onOpenChange: (v: boolean) => void; phone: PhoneSession; onRenew: () => void }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { if (!open) return; const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t) }, [open])
  const left = Math.max(0, Math.round((new Date(phone.expires_at).getTime() - now) / 1000))
  const n = phone.copies.length
  return (
    <Dialog open={open} onOpenChange={onOpenChange} className="max-w-xl" title="Envoyer les copies avec un téléphone"
      description="Scannez le code avec l’appareil photo du téléphone. Chaque copie photographiée arrive ici en un PDF.">
      <div className="grid gap-5 sm:grid-cols-[13rem_1fr]">
        <div className="space-y-2">
          <div className={cn('rounded-xl border bg-white p-2', !left && 'opacity-20')} aria-label="Code QR" role="img"
            dangerouslySetInnerHTML={{ __html: (phone.qr ?? '').replace(/<svg /, '<svg style="width:100%;height:auto" ') }} />
          <div className="text-center text-xs text-muted-foreground tabular-nums">
            {left ? `Valide encore ${Math.floor(left / 60)} min ${String(left % 60).padStart(2, '0')} s` : <button className="cursor-pointer font-medium text-primary hover:underline" onClick={onRenew}>Code expiré : nouveau code</button>}
          </div>
        </div>
        <div className="min-w-0 space-y-3 text-sm">
          <ol className="space-y-2">
            {['Le téléphone doit être sur le même Wi-Fi que cet ordinateur.', 'Tapez le nom de l’étudiant, photographiez chaque page, puis « Envoyer la copie ».', 'Passez à l’étudiant suivant. Les photos ne restent pas dans la galerie.'].map((t, i) => (
              <li key={i} className="flex gap-2"><span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-accent text-[11px] font-semibold text-primary">{i + 1}</span><span>{t}</span></li>
            ))}
          </ol>
          <div className="break-all rounded-lg bg-muted px-2.5 py-1.5 font-mono text-[11px] text-muted-foreground">{phone.url}</div>
          {phone.warning && <div className="rounded-lg bg-warning/10 p-2.5 text-xs text-warning">{phone.warning}</div>}
          <div className="flex items-center gap-2 rounded-lg border px-3 py-2">
            {n ? <CheckCircle2 className="h-4 w-4 text-success" /> : <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
            <span className="min-w-0 flex-1 truncate">{n ? `${n} copie${n > 1 ? 's' : ''} reçue${n > 1 ? 's' : ''} · dernière : ${phone.copies[n - 1].name || phone.copies[n - 1].file}` : 'En attente du téléphone…'}</span>
          </div>
        </div>
      </div>
      <div className="mt-5 flex justify-end"><Button onClick={() => onOpenChange(false)}>Terminé</Button></div>
    </Dialog>
  )
}
