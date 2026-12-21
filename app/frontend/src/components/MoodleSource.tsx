import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { FileUp, Loader2, Wand2, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { api, type ImportPreview, type MoodleBank } from '@/lib/api'
import { cn } from '@/lib/utils'

const MAX_BATCH = 200   // questions converted at once (the server's limit)
const plural = (n: number, word: string) => `${n} ${word}${n > 1 ? 's' : ''}`

/** A Moodle question bank (« Format XML Moodle » or a .mbz backup): choose its categories and their themes. */
export function MoodleSource({ course, known, busy, onQuestions, onReset }: {
  course: string; known: string[]; busy: boolean
  onQuestions: (token: string, r: ImportPreview & { reply: string }) => void; onReset: () => void
}) {
  const [name, setName] = useState('')
  const [bank, setBank] = useState<MoodleBank | null>(null)
  const [chosen, setChosen] = useState<Set<string>>(new Set())
  const [topics, setTopics] = useState<Record<string, string>>({})
  const [working, setWorking] = useState<'read' | 'convert' | null>(null)
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  function reset() { setBank(null); setName(''); onReset() }

  async function read(file: File | undefined) {
    if (!file) return
    reset(); setName(file.name); setWorking('read')
    try {
      const b = await api.importMoodle(file, course)
      setBank(b)
      setTopics(Object.fromEntries(b.categories.map((c) => [c.path, c.topic])))
      // as many whole categories as one import takes
      let n = 0
      setChosen(new Set(b.categories.filter((c) => { if (n + c.count > MAX_BATCH) return false; n += c.count; return true }).map((c) => c.path)))
    } catch (e) { setName(''); toast.error((e as Error).message) } finally { setWorking(null) }
  }

  async function convert() {
    if (!bank) return
    setWorking('convert')
    try {
      const picked = Object.fromEntries(bank.categories.filter((c) => chosen.has(c.path)).map((c) => [c.path, topics[c.path] || c.topic]))
      onQuestions(bank.token, await api.importMoodleQuestions({ moodle: bank.token, course, topics: picked }))
    } catch (e) { toast.error((e as Error).message) } finally { setWorking(null) }
  }

  const off = busy || !!working
  const count = (bank?.categories ?? []).filter((c) => chosen.has(c.path)).reduce((n, c) => n + c.count, 0)
  return (
    <div className="space-y-4">
      <div onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); if (!off) read(e.dataTransfer.files[0]) }}
        className={cn('flex flex-wrap items-center gap-2 rounded-lg border border-dashed px-3 py-3 transition-colors', dragging && 'border-primary bg-primary/5')}>
        <input ref={input} type="file" className="hidden" accept=".xml,.mbz" aria-label="Fichier de Moodle" onChange={(e) => { read(e.target.files?.[0]); e.target.value = '' }} />
        <Button variant="outline" onClick={() => input.current?.click()} disabled={off}>
          {working === 'read' ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}{name ? 'Choisir un autre fichier' : 'Choisir le fichier de Moodle'}</Button>
        {name ? (
          <span className="flex items-center gap-1 rounded-full border bg-card py-0.5 pl-2.5 pr-1 text-xs"><span className="max-w-72 truncate" title={name}>{name}</span>
            <button type="button" className="cursor-pointer rounded-full p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground" onClick={reset} aria-label={`Retirer ${name}`} disabled={off}><X className="h-3 w-3" /></button></span>
        ) : <span className="text-xs text-muted-foreground">ou glissez-le ici · .xml ou .mbz</span>}
      </div>

      {!bank && (
        <div className="space-y-1.5 rounded-lg bg-muted px-3 py-2.5 text-sm">
          <p className="font-medium">Où trouver ce fichier dans Moodle</p>
          <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
            <li>Dans votre cours, ouvrez <b>Banque de questions</b>, puis choisissez <b>Exporter</b> dans le menu déroulant.</li>
            <li>Choisissez <b>Format XML Moodle</b> et la catégorie à exporter, puis <b>Exporter les questions vers un fichier</b>.</li>
            <li>Déposez ici le fichier .xml téléchargé.</li>
          </ol>
          <p className="text-xs text-muted-foreground">Pour toutes les catégories d'un coup, déposez plutôt une sauvegarde du cours (.mbz) qui inclut la banque de questions.</p>
        </div>
      )}

      {bank && (
        <div className="space-y-3">
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted-foreground"><tr className="border-b">
                <th className="w-8 px-3 py-2"><input type="checkbox" aria-label="Toutes les catégories" className="accent-[var(--color-primary)]" checked={chosen.size === bank.categories.length} disabled={off}
                  onChange={(e) => setChosen(new Set(e.target.checked ? bank.categories.map((c) => c.path) : []))} /></th>
                <th className="px-2 py-2 font-medium">Catégorie dans Moodle</th><th className="px-2 py-2 font-medium">Questions</th><th className="px-3 py-2 font-medium">Thème dans ma banque</th>
              </tr></thead>
              <tbody className="divide-y">
                {bank.categories.map((c) => {
                  const label = c.path || 'Sans catégorie'
                  return (
                    <tr key={c.path} className={cn(!chosen.has(c.path) && 'opacity-60')}>
                      <td className="px-3 py-2"><input type="checkbox" aria-label={`Importer ${label}`} className="accent-[var(--color-primary)]" checked={chosen.has(c.path)} disabled={off}
                        onChange={() => setChosen((s) => { const n = new Set(s); if (n.has(c.path)) n.delete(c.path); else n.add(c.path); return n })} /></td>
                      <td className="px-2 py-2">{label}</td>
                      <td className="px-2 py-2"><span className="tabular-nums">{c.count}</span>
                        <span className="block text-xs text-muted-foreground">{Object.entries(c.types).map(([t, n]) => `${n} ${t}`).join(' · ')}</span></td>
                      <td className="min-w-48 px-3 py-2"><Input list="moodle-topics" aria-label={`Thème de ${label}`} value={topics[c.path] ?? ''} disabled={off}
                        onChange={(e) => setTopics((t) => ({ ...t, [c.path]: e.target.value }))} /></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <datalist id="moodle-topics">{known.map((t) => <option key={t} value={t} />)}</datalist>
          </div>
          {bank.skipped.length > 0 && <p className="text-xs text-warning">Laissées de côté, sans équivalent ici : {bank.skipped.map((s) => `${s.count} ${s.type}`).join(', ')}.</p>}
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={convert} disabled={off || !course || !count || count > MAX_BATCH}>{working === 'convert' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}Convertir {plural(count, 'question')}</Button>
            <span className={cn('text-xs', count > MAX_BATCH ? 'text-danger' : 'text-muted-foreground')}>{count > MAX_BATCH ? `${MAX_BATCH} questions au plus à la fois : décochez des catégories, puis revenez pour les autres.`
              : working === 'convert' ? 'Chaque question est compilée pour vérifier son impression.' : 'Aucune IA : la conversion est automatique.'}</span>
          </div>
        </div>
      )}
    </div>
  )
}
