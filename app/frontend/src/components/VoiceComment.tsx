import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { FileAudio, Loader2, Mic, Pause, Play, RotateCcw, Square, Trash2, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useConfirm } from '@/components/ui/confirm'
import { correction, voiceUrl, type Anchor, type Copy, type Job, type Voice } from '@/lib/correction'
import { addSoundFile, cancelRecording, canRecord, MAX_SECONDS, pauseRecording, save, startRecording, stopRecording, useRecorder } from '@/lib/recorder'
import { cn } from '@/lib/utils'

export function clock(seconds: number) {
  const s = Math.max(0, Math.round(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

let playing: HTMLAudioElement | null = null      // one voice at a time

export function VoicePlayer({ job, voice, children }: { job: string; voice: Voice; children?: React.ReactNode }) {
  const audio = useRef<HTMLAudioElement>(null)
  const [on, setOn] = useState(false)
  const [at, setAt] = useState(0)
  const [len, setLen] = useState(voice.seconds)
  useEffect(() => { setLen(voice.seconds); setAt(0); setOn(false) }, [voice.file, voice.seconds])
  function toggle() {
    const a = audio.current
    if (!a) return
    if (!a.paused) { a.pause(); return }
    if (playing !== a) playing?.pause()
    playing = a
    a.play().catch((e) => { if ((e as DOMException).name !== 'AbortError') toast.error('Ce commentaire audio n’a pas pu être lu') })
  }
  return (
    <div className="flex items-center gap-1.5 rounded-full border bg-muted/50 py-0.5 pl-0.5 pr-2 text-xs">
      <audio ref={audio} src={voiceUrl(job, voice.file)} preload="none" onPlay={() => setOn(true)} onPause={() => setOn(false)}
        onEnded={() => { setOn(false); setAt(0) }} onTimeUpdate={(e) => setAt(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => { if (Number.isFinite(e.currentTarget.duration)) setLen(e.currentTarget.duration) }} />
      <button type="button" onClick={toggle} aria-label={on ? 'Mettre en pause' : 'Écouter le commentaire audio'}
        className="grid h-7 w-7 shrink-0 cursor-pointer place-items-center rounded-full bg-primary text-primary-foreground hover:opacity-90">
        {on ? <Pause className="h-3.5 w-3.5" /> : <Play className="ml-0.5 h-3.5 w-3.5" />}
      </button>
      <input type="range" min={0} max={len || 1} step={0.1} value={Math.min(at, len || 1)} aria-label="Position dans le commentaire audio"
        onChange={(e) => { const t = Number(e.target.value); setAt(t); if (audio.current) audio.current.currentTime = t }}
        className="h-1 min-w-0 flex-1 cursor-pointer accent-primary" />
      <span className="shrink-0 tabular-nums text-muted-foreground">{clock(on || at ? at : len)}</span>
      {children}
    </div>
  )
}

/** The recording of one comment: a button to make it, then its player. */
export function VoiceComment({ job, copy, commentKey, label, anchor, onChange }: {
  job: Job; copy: Copy; commentKey: string; label: string; anchor?: Anchor | null; onChange: (c: Copy) => void
}) {
  const rec = useRecorder()
  const [confirmDialog, ask] = useConfirm()
  const picker = useRef<HTMLInputElement>(null)
  const voice = copy.audio?.[commentKey]
  const target = { job: job.id, copy: copy.id, key: commentKey, label, student: copy.student, anchor }
  const mine = rec.target?.job === job.id && rec.target.copy === copy.id && rec.target.key === commentKey
  async function record() {
    if (!canRecord()) {
      // http on the network: no microphone for the page, but a phone's own recorder can still give a file
      toast.info('Le navigateur ne donne le micro qu’à une page en https. Choisissez plutôt un fichier audio, par exemple une note vocale du téléphone.')
      picker.current?.click()
      return
    }
    playing?.pause()
    try { await startRecording(target) } catch (e) { toast.error((e as Error).message) }
  }
  async function again() {
    if (await ask({ title: 'Recommencer cet enregistrement ?', description: 'L’ancien reste jusqu’à ce que le nouveau soit terminé.', confirmLabel: 'Recommencer', danger: false })) await record()
  }
  async function remove() {
    if (!(await ask({ title: 'Supprimer ce commentaire audio ?', description: `${label} · ${clock(voice?.seconds ?? 0)}` }))) return
    try { onChange(await correction.removeVoice(job.id, copy.id, commentKey)) } catch (e) { toast.error((e as Error).message) }
  }
  const icon = 'shrink-0 cursor-pointer p-0.5 text-muted-foreground disabled:cursor-default disabled:opacity-40'
  const off = rec.phase !== 'idle'
  return (
    <div className="py-1">
      {confirmDialog}
      <input ref={picker} type="file" accept="audio/*,.m4a,.mp3,.wav" className="hidden" aria-hidden tabIndex={-1}
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void addSoundFile(target, f) }} />
      {mine ? (
        <span className="flex items-center gap-1.5 py-1 text-[11px] text-danger">
          {rec.phase === 'recording' || rec.phase === 'paused'
            ? <><span className={cn('h-2 w-2 rounded-full bg-danger', rec.phase === 'recording' && 'animate-pulse')} />{rec.phase === 'paused' ? 'En pause' : 'Enregistrement'} {clock(rec.seconds)}</>
            : rec.phase === 'failed' ? 'Non enregistré' : <span className="flex items-center gap-1.5 text-muted-foreground"><Loader2 className="h-3 w-3 animate-spin" />{rec.phase === 'asking' ? 'Micro…' : 'Sauvegarde…'}</span>}
        </span>
      ) : voice ? (
        <VoicePlayer job={job.id} voice={voice}>
          <button type="button" onClick={again} disabled={off} title="Recommencer l’enregistrement" aria-label={`Recommencer l’enregistrement : ${label}`} className={cn(icon, 'hover:text-foreground')}><RotateCcw className="h-3 w-3" /></button>
          <button type="button" onClick={remove} disabled={off} title="Supprimer le commentaire audio" aria-label={`Supprimer le commentaire audio : ${label}`} className={cn(icon, 'hover:text-danger')}><Trash2 className="h-3 w-3" /></button>
        </VoicePlayer>
      ) : (
        <span className="flex items-center gap-3 text-[11px] text-muted-foreground">
          <button type="button" onClick={record} disabled={off} aria-label={`Enregistrer un commentaire audio : ${label}`} className="inline-flex cursor-pointer items-center gap-1 py-1 hover:text-primary disabled:cursor-default disabled:opacity-40"><Mic className="h-3 w-3" />Commentaire audio</button>
          <button type="button" onClick={() => picker.current?.click()} disabled={off} title="Prendre un fichier audio, par exemple une note vocale du téléphone" aria-label={`Choisir un fichier audio : ${label}`} className="cursor-pointer p-1 hover:text-primary disabled:cursor-default disabled:opacity-40"><FileAudio className="h-3 w-3" /></button>
        </span>
      )}
    </div>
  )
}

/** What is being recorded, over every page: the teacher keeps correcting while speaking. */
export function RecorderBar() {
  const r = useRecorder()
  if (r.phase === 'idle' || r.phase === 'asking') return null
  const live = r.phase === 'recording' || r.phase === 'paused'
  return (
    <div role="region" aria-label="Commentaire audio en cours"
      className="fixed inset-x-2 bottom-3 z-50 mx-auto flex w-fit max-w-[calc(100vw-1rem)] flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl border bg-card px-3 py-2 text-sm shadow-xl">
      {live ? <span className="relative grid h-7 w-7 shrink-0 place-items-center">
        <span className="absolute inset-0 rounded-full bg-danger/25 transition-transform" style={{ transform: `scale(${0.45 + 0.75 * r.level})` }} />
        <span className={cn('h-3 w-3 rounded-full', r.phase === 'paused' ? 'bg-muted-foreground' : 'bg-danger')} />
      </span> : r.phase === 'saving' ? <Loader2 className="h-5 w-5 shrink-0 animate-spin text-primary" /> : <X className="h-5 w-5 shrink-0 text-danger" />}
      <span className="min-w-0 flex-1 max-sm:min-w-[75%]">
        <span className="block max-w-56 truncate font-medium">{r.target?.label}</span>
        <span className={cn('block max-w-56 text-xs', r.phase === 'failed' ? 'text-danger' : 'truncate text-muted-foreground')}>{r.phase === 'failed' ? r.error : r.phase === 'saving' ? 'Sauvegarde…' : r.target?.student || 'Sans nom'}</span>
      </span>
      {live && <>
        <span className="tabular-nums" title={`Au plus ${MAX_SECONDS / 60} minutes`}>{clock(r.seconds)}</span>
        <Button variant="ghost" size="icon" className="h-8 w-8" onClick={pauseRecording} aria-label={r.phase === 'paused' ? 'Reprendre l’enregistrement' : 'Mettre l’enregistrement en pause'}>{r.phase === 'paused' ? <Mic className="h-4 w-4" /> : <Pause className="h-4 w-4" />}</Button>
        <Button variant="ghost" size="sm" onClick={cancelRecording}>Annuler</Button>
        <Button size="sm" onClick={stopRecording}><Square className="h-3.5 w-3.5 fill-current" />Terminer</Button>
      </>}
      {r.phase === 'failed' && <>
        <Button variant="ghost" size="sm" onClick={cancelRecording}>Abandonner</Button>
        <Button size="sm" onClick={() => void save()}><RotateCcw className="h-3.5 w-3.5" />Réessayer</Button>
      </>}
    </div>
  )
}
