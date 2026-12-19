/* Default barème for an exam the app did not produce: the teacher drops the questionnaire (and the corrigé when
   they have it); every page is looked at by the local AI, figures, graphs and tables included, and the barème comes
   back with the app's default points, ready to adjust in the editor below. */
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { AlertTriangle, FileText, ImageIcon, Loader2, Sparkles, Upload, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { correction, type BaremeDraft } from '@/lib/correction'
import { cn } from '@/lib/utils'

const ACCEPT = '.pdf,.docx,.doc,.odt,.png,.jpg,.jpeg,.webp,.tex,.txt,.md'
const MAX = 4

export function BaremeFromExam({ onDraft }: { onDraft: (d: BaremeDraft) => void }) {
  const [files, setFiles] = useState<File[]>([])
  const [drag, setDrag] = useState(false)
  const [job, setJob] = useState('')
  const [elapsed, setElapsed] = useState(0)
  const [notes, setNotes] = useState<string[]>([])
  const input = useRef<HTMLInputElement>(null)
  const onDraftRef = useRef(onDraft)
  onDraftRef.current = onDraft

  function add(list: FileList | File[]) {
    const ok = Array.from(list).filter((f) => ACCEPT.split(',').some((e) => f.name.toLowerCase().endsWith(e)))
    if (ok.length < Array.from(list).length) toast.error('Format non pris en charge : PDF, Word, photos ou LaTeX')
    setFiles((cur) => [...cur, ...ok.filter((f) => !cur.some((c) => c.name === f.name && c.size === f.size))].slice(0, MAX))
  }

  useEffect(() => {
    if (!job) return
    const t = setInterval(() => {
      correction.draftStatus(job).then((st) => {
        if (st.status === 'running') { setElapsed(st.elapsed ?? 0); return }
        setJob('')
        if (st.status === 'error' || !st.result) { toast.error(st.error || 'Lecture de l’examen impossible'); return }
        setNotes(st.result.notes)
        onDraftRef.current(st.result)
        const n = st.result.key.questions.length
        toast.success(`Barème par défaut : ${n} question${n > 1 ? 's' : ''}`, {
          description: `${st.result.pages} page${st.result.pages > 1 ? 's' : ''} examinée${st.result.pages > 1 ? 's' : ''}`
            + (st.result.figures ? ` · ${st.result.figures} question${st.result.figures > 1 ? 's' : ''} avec figure, graphique ou tableau` : '')
            + (st.result.source === 'texte' ? ' · tiré du texte (sans IA)' : ''),
        })
      }).catch((e) => { setJob(''); toast.error((e as Error).message) })
    }, 1500)
    return () => clearInterval(t)
  }, [job])

  async function go() {
    setNotes([])
    try { setJob((await correction.draftKey(files)).job); setElapsed(0) } catch (e) { toast.error((e as Error).message) }
  }

  const busy = !!job
  return (
    <div className="space-y-2.5 rounded-xl border bg-accent/30 p-3">
      <div className="flex items-start gap-2.5">
        <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent text-primary"><Sparkles className="h-4 w-4" /></div>
        <div className="min-w-0">
          <div className="text-sm font-medium">Barème par défaut à partir de l’examen</div>
          <p className="text-xs text-muted-foreground">Déposez le questionnaire, et le corrigé si vous l’avez. Chaque page est examinée en entier, figures, graphiques et tableaux compris. Les points imprimés sont gardés ; sinon 20 points par question à développement et 20 points pour les choix multiples. Tout reste modifiable ci-dessous.</p>
        </div>
      </div>
      <div role="button" tabIndex={0} aria-label="Déposer le fichier de l’examen" onClick={() => !busy && input.current?.click()}
        onKeyDown={(e) => { if (!busy && (e.key === 'Enter' || e.key === ' ')) input.current?.click() }}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); if (!busy) add(e.dataTransfer.files) }}
        className={cn('flex cursor-pointer items-center justify-center gap-2 rounded-lg border-2 border-dashed px-4 py-4 text-center text-xs transition-colors',
          drag ? 'border-primary bg-accent' : 'hover:border-primary/50 hover:bg-muted/50', busy && 'cursor-wait opacity-60')}>
        <Upload className="h-4 w-4 text-primary" />
        <span><span className="font-medium text-foreground">Fichier de l’examen</span> <span className="text-muted-foreground">· PDF, Word, photos ou .tex · {MAX} fichiers au plus</span></span>
        <input ref={input} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = '' }} />
      </div>
      {!!files.length && (
        <div className="flex flex-wrap items-center gap-1.5">
          {files.map((f) => (
            <span key={f.name + f.size} className="flex max-w-full items-center gap-1.5 rounded-md border bg-card px-2 py-1 text-xs">
              {/\.(png|jpe?g|webp)$/i.test(f.name) ? <ImageIcon className="h-3.5 w-3.5 text-primary" /> : <FileText className="h-3.5 w-3.5 text-primary" />}
              <span className="truncate">{f.name}</span>
              <button aria-label={`Retirer ${f.name}`} disabled={busy} className="cursor-pointer text-muted-foreground hover:text-foreground disabled:cursor-not-allowed"
                onClick={() => setFiles((cur) => cur.filter((c) => c !== f))}><X className="h-3 w-3" /></button>
            </span>
          ))}
          <Button size="sm" className="ml-auto" onClick={go} disabled={busy}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            {busy ? `Lecture des pages… ${elapsed ? `${elapsed} s` : ''}` : 'Préparer le barème'}
          </Button>
        </div>
      )}
      {!!notes.length && (
        <ul className="space-y-1 text-xs text-muted-foreground">
          {notes.map((n) => <li key={n} className="flex items-start gap-1.5"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />{n}</li>)}
        </ul>
      )}
    </div>
  )
}
