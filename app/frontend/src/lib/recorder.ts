/* Voice comments: record the microphone (or take an audio file), make an MP3 of it, and save it on its comment.
   One recording at a time for the whole app, kept outside the pages: the teacher can scroll, draw on the copy or
   change copy while speaking. */
import { useSyncExternalStore } from 'react'
import { correction, type Anchor, type Copy } from '@/lib/correction'

export interface Target { job: string; copy: string; key: string; label: string; student: string; anchor?: Anchor | null }
export interface RecorderState {
  phase: 'idle' | 'asking' | 'recording' | 'paused' | 'saving' | 'failed'
  target: Target | null; seconds: number; level: number; error: string
}
export const MAX_SECONDS = 600
const RATE = 24000          // voice: 24 kHz mono at 48 kbit/s, about 360 KB a minute
const KBPS = 48
const IDLE: RecorderState = { phase: 'idle', target: null, seconds: 0, level: 0, error: '' }

let state = IDLE
const watchers = new Set<() => void>()
const set = (p: Partial<RecorderState>) => { state = { ...state, ...p }; watchers.forEach((f) => f()) }
export const useRecorder = () => useSyncExternalStore((f) => { watchers.add(f); return () => { watchers.delete(f) } }, () => state)

const savedCbs = new Set<(job: string, copy: Copy) => void>()
export function onVoiceSaved(f: (job: string, copy: Copy) => void) { savedCbs.add(f); return () => { savedCbs.delete(f) } }

/* ---------- MP3 */
interface Encoder { encodeBuffer(pcm: Int16Array): Uint8Array; flush(): Uint8Array }
type Lame = { Mp3Encoder: new (channels: number, rate: number, kbps: number) => Encoder }
let lame: Promise<Lame> | null = null
function loadLame(): Promise<Lame> {
  lame ??= new Promise<Lame>((resolve, reject) => {
    const s = document.createElement('script')
    s.src = '/vendor/lamejs/lame.min.js'
    s.onload = () => resolve((window as unknown as { lamejs: Lame }).lamejs)
    s.onerror = () => { lame = null; s.remove(); reject(new Error('L’encodeur audio n’a pas pu être chargé')) }
    document.head.append(s)
  })
  return lame
}

async function toMp3(sound: Blob): Promise<{ mp3: Blob; seconds: number }> {
  const { Mp3Encoder } = await loadLame()
  let audio: AudioBuffer
  try {
    audio = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await sound.arrayBuffer())    // resampled to RATE
  } catch { throw new Error('Ce son n’a pas pu être lu') }
  if (audio.duration > MAX_SECONDS + 5) throw new Error(`Au plus ${MAX_SECONDS / 60} minutes par commentaire`)
  const channels = Array.from({ length: audio.numberOfChannels }, (_, i) => audio.getChannelData(i))
  const enc = new Mp3Encoder(1, RATE, KBPS)
  const out: Uint8Array[] = []
  const BLOCK = 1152 * 20
  for (let i = 0; i < audio.length; i += BLOCK) {
    const n = Math.min(BLOCK, audio.length - i)
    const pcm = new Int16Array(n)
    for (let k = 0; k < n; k++) {
      let v = 0
      for (const c of channels) v += c[i + k]
      pcm[k] = Math.max(-1, Math.min(1, v / channels.length)) * 32767
    }
    out.push(enc.encodeBuffer(pcm).slice())
    if ((i / BLOCK) % 20 === 19) await new Promise((r) => setTimeout(r))     // let the page breathe
  }
  out.push(enc.flush().slice())
  return { mp3: new Blob(out as BlobPart[], { type: 'audio/mpeg' }), seconds: audio.duration }
}

/* ---------- recording */
interface Session { rec: MediaRecorder; stream: MediaStream; ctx: AudioContext | null; timer: ReturnType<typeof setInterval>; keep: boolean }
let session: Session | null = null
let pending: Blob | null = null        // recorded, not saved yet: kept when the network fails

const leaving = (e: BeforeUnloadEvent) => e.preventDefault()
function busy(on: boolean) { if (on) window.addEventListener('beforeunload', leaving); else window.removeEventListener('beforeunload', leaving) }
function reset() { pending = null; busy(false); set(IDLE) }

/** The browser gives the microphone only to a page served by https, or by this very computer. */
export const canRecord = () => !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined'

function micError(e: unknown): string {
  const name = (e as DOMException)?.name
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'Le micro est bloqué : autorisez-le pour ce site dans le navigateur (et dans les réglages de confidentialité de l’ordinateur)'
  if (name === 'NotFoundError') return 'Aucun micro trouvé sur cet appareil'
  if (name === 'NotReadableError') return 'Le micro est déjà utilisé par une autre application'
  return 'L’enregistrement n’a pas pu commencer'
}

export async function startRecording(target: Target) {
  if (state.phase !== 'idle') return
  set({ ...IDLE, phase: 'asking', target })
  let stream: MediaStream | null = null
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    const type = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'].find((t) => MediaRecorder.isTypeSupported(t))
    const rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined)
    const chunks: Blob[] = []
    rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data) }
    // also when the microphone is unplugged: what was said until then is saved
    rec.onstop = () => {
      const keep = session?.keep ?? false
      close()
      if (keep && chunks.length) { pending = new Blob(chunks, { type: rec.mimeType }); void save() } else reset()
    }
    const s: Session = { rec, stream, ctx: null, keep: true, timer: setInterval(tick, 100) }
    session = s
    let level = () => 0
    try {
      s.ctx = new AudioContext()
      const an = s.ctx.createAnalyser()
      an.fftSize = 512
      s.ctx.createMediaStreamSource(stream).connect(an)
      const buf = new Float32Array(an.fftSize)
      level = () => { an.getFloatTimeDomainData(buf); return Math.min(1, 4 * Math.sqrt(buf.reduce((a, v) => a + v * v, 0) / buf.length)) }
    } catch { /* no meter: the recording goes on */ }
    let last = performance.now()
    let ms = 0
    function tick() {
      const now = performance.now()
      if (state.phase === 'recording') ms += now - last
      last = now
      set({ seconds: ms / 1000, level: state.phase === 'recording' ? level() : 0 })
      if (ms / 1000 >= MAX_SECONDS) stopRecording()
    }
    rec.start(1000)
    busy(true)
    set({ phase: 'recording' })
  } catch (e) {
    stream?.getTracks().forEach((t) => t.stop())
    close()
    reset()
    throw new Error(micError(e))
  }
}

function close() {
  if (!session) return
  clearInterval(session.timer)
  session.stream.getTracks().forEach((t) => t.stop())
  void session.ctx?.close().catch(() => undefined)
  session = null
}

export function pauseRecording() {
  if (!session) return
  if (session.rec.state === 'recording') { session.rec.pause(); set({ phase: 'paused' }) }
  else if (session.rec.state === 'paused') { session.rec.resume(); set({ phase: 'recording' }) }
}
export function stopRecording() { if (session && session.rec.state !== 'inactive') session.rec.stop() }
export function cancelRecording() {
  if (session) { session.keep = false; stopRecording() } else if (state.phase === 'failed') reset()
}

/** A sound recorded elsewhere (a phone's voice memo). */
export async function addSoundFile(target: Target, file: File) {
  if (state.phase !== 'idle') return
  set({ ...IDLE, target })
  pending = file
  await save()
}

/** Encode and send what was recorded; it stays here until the server has it. */
export async function save() {
  const { target } = state
  if (!pending || !target) return
  busy(true)
  set({ phase: 'saving', error: '', level: 0 })
  try {
    const { mp3, seconds } = await toMp3(pending)
    const copy = await correction.saveVoice(target.job, target.copy, { key: target.key, mp3, seconds, anchor: target.anchor })
    savedCbs.forEach((f) => f(target.job, copy))
    reset()
  } catch (e) { set({ phase: 'failed', error: (e as Error).message }) }
}
