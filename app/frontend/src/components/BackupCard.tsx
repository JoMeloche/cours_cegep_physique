import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { AlertTriangle, ArchiveRestore, CheckCircle2, Download, FolderOpen, Loader2, Save, ShieldCheck } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { Segmented, Switch } from '@/components/ui/switch'
import { api, type BackupInfo, type BackupStatus } from '@/lib/api'

const EVERY = [{ value: '1', label: 'Chaque heure' }, { value: '4', label: 'Toutes les 4 h' }, { value: '24', label: 'Chaque jour' }]

function size(n: number) {
  if (n < 1024) return `${n} o`
  if (n < 1024 ** 2) return `${Math.round(n / 1024)} Ko`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1).replace('.', ',')} Mo`
  return `${(n / 1024 ** 3).toFixed(1).replace('.', ',')} Go`
}
function when(iso: string) {
  if (!iso) return ''
  const d = new Date(iso)
  return d.toLocaleString('fr-CA', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}
const plural = (n: number, one: string, many: string) => `${n} ${n > 1 ? many : one}`

/** Sauvegarde des notes et des corrections: what Git never sees (.resultats, .correction), as a zip to keep. */
export function BackupCard() {
  const [st, setSt] = useState<BackupStatus | null>(null)
  const [folder, setFolder] = useState('')
  const [copies, setCopies] = useState(false)
  const [busy, setBusy] = useState(false)
  const [restore, setRestore] = useState<File | string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const load = (s: BackupStatus) => { setSt(s); setFolder(s.folder) }
  useEffect(() => { api.backup().then(load).catch(() => {}) }, [])
  if (!st) return null

  async function apply(patch: Parameters<typeof api.setBackup>[0], msg?: string) {
    setBusy(true)
    try {
      const s = await api.setBackup(patch)
      load(s)
      if (msg) toast.success(msg)
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }
  async function now() {
    setBusy(true)
    try {
      const r = await api.backupNow()
      load(r)
      toast.success('Sauvegarde faite', { description: r.name })
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }

  const folderChanged = folder.trim() !== st.folder
  const empty = !st.evaluations && !st.corrections && !st.examples
  return (
    <Card className="xl:col-span-2" id="sauvegarde-notes">
      <CardHeader title="Sauvegarde des notes et corrections"
        description="Les notes des étudiants et la correction assistée restent hors de Git, sur cet ordinateur seulement. Gardez-en une copie ailleurs." />
      <CardBody className="grid gap-6 md:grid-cols-2">
        <div className="space-y-4">
          <div className="rounded-lg bg-muted p-3 text-sm">
            <div className="font-medium">
              {empty ? 'Aucune note ni correction pour l’instant'
                : [plural(st.evaluations, 'évaluation corrigée', 'évaluations corrigées'), plural(st.corrections, 'correction assistée', 'corrections assistées'),
                  st.examples ? plural(st.examples, 'correction confirmée gardée en exemple', 'corrections confirmées gardées en exemple') : ''].filter(Boolean).join(' · ')}
            </div>
            {st.auto && !empty && <div className="mt-1 flex items-center gap-1.5 text-xs">
              {st.up_to_date
                ? <><CheckCircle2 className="h-3.5 w-3.5 text-success" />À jour : rien n’a changé depuis la dernière sauvegarde automatique</>
                : <><AlertTriangle className="h-3.5 w-3.5 text-warning" />Modifié le {when(st.last_change)}, pas encore sauvegardé</>}
            </div>}
          </div>

          <div className="space-y-2">
            <label className="flex items-center gap-2 text-sm"><Switch checked={copies} onChange={setCopies} aria-label="Inclure les copies numérisées" />Inclure les copies numérisées (plus lourd)</label>
            <div className="flex flex-wrap gap-2">
              <a href={api.backupUrl(copies)} download
                className="inline-flex h-9 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground shadow-sm hover:opacity-90">
                <Download className="h-4 w-4" />Télécharger une sauvegarde (.zip)
              </a>
              <Button variant="outline" onClick={() => fileInput.current?.click()}><ArchiveRestore className="h-4 w-4" />Restaurer…</Button>
              <input ref={fileInput} type="file" accept=".zip,application/zip" className="hidden"
                onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) setRestore(f) }} />
            </div>
            <p className="text-xs text-muted-foreground">Le fichier contient les notes de chaque évaluation, les lectures de l’IA, vos corrections et commentaires confirmés{copies ? ', et les copies des étudiants' : ''}. Ce sont des données d’étudiants : gardez-le en lieu sûr.</p>
          </div>
        </div>

        <div className="space-y-3">
          {st.editable ? <>
            <Field label="Sauvegardes automatiques" hint="Un dossier hors de la bibliothèque : clé USB, autre disque, OneDrive, Dropbox… Vide : désactivées.">
              <Input className="font-mono text-sm" value={folder} placeholder="D:\Sauvegardes\Notes" onChange={(e) => setFolder(e.target.value)} />
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => apply({ folder: folder.trim() }, folder.trim() ? 'Sauvegardes automatiques activées' : 'Sauvegardes automatiques désactivées')} disabled={!folderChanged || busy}>
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{folder.trim() ? 'Utiliser ce dossier' : 'Désactiver'}
              </Button>
              {st.auto && <>
                <Button variant="outline" onClick={now} disabled={busy}><ShieldCheck className="h-4 w-4" />Sauvegarder maintenant</Button>
                <Button variant="outline" onClick={() => api.openBackupFolder().catch((e) => toast.error((e as Error).message))}><FolderOpen className="h-4 w-4" />Ouvrir</Button>
              </>}
            </div>
            {st.auto && <>
              <div className="flex flex-wrap items-end gap-3">
                <Field label="Fréquence" hint="Seulement si quelque chose a changé.">
                  <Segmented value={String(st.every_hours)} onChange={(v) => apply({ every_hours: Number(v) })} options={EVERY} aria-label="Fréquence" />
                </Field>
                <Field label="Garder" hint="Les plus anciennes sont effacées.">
                  <Input type="number" min={1} max={500} className="w-24" defaultValue={st.keep} key={st.keep}
                    onBlur={(e) => { const n = Number(e.target.value); if (n >= 1 && n !== st.keep) apply({ keep: n }) }} />
                </Field>
              </div>
              <label className="flex items-center gap-2 text-sm"><Switch checked={st.copies} onChange={(v) => apply({ copies: v })} aria-label="Copies numérisées dans les sauvegardes automatiques" />Inclure les copies numérisées</label>
              {st.error && <p className="flex items-start gap-1.5 text-xs text-danger"><AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />{st.error}</p>}
              {st.archives.length > 0 && <div className="rounded-lg border">
                <div className="border-b px-3 py-2 text-xs font-medium text-muted-foreground">Dernières sauvegardes</div>
                <ul className="max-h-48 divide-y overflow-auto text-sm">
                  {st.archives.slice(0, 8).map((a) => (
                    <li key={a.name} className="flex items-center justify-between gap-2 px-3 py-1.5">
                      <span className="min-w-0 truncate">{when(a.date)}{!a.auto && <span className="ml-1.5 text-xs text-muted-foreground">avant restauration</span>}<span className="ml-1.5 text-xs text-muted-foreground">{size(a.size)}</span></span>
                      <Button size="sm" variant="ghost" onClick={() => setRestore(a.name)}>Restaurer</Button>
                    </li>
                  ))}
                </ul>
              </div>}
            </>}
          </> : <div className="rounded-lg bg-muted p-3 text-sm">
            Sur le web, les notes restent sur le serveur. Téléchargez une sauvegarde après chaque correction importante.
          </div>}
        </div>
      </CardBody>
      <RestoreDialog src={restore} onClose={() => setRestore(null)} onDone={() => api.backup().then(load).catch(() => {})} />
    </Card>
  )
}

function RestoreDialog({ src, onClose, onDone }: { src: File | string | null; onClose: () => void; onDone: () => void }) {
  const [info, setInfo] = useState<BackupInfo | null>(null)
  const [error, setError] = useState('')
  const [mode, setMode] = useState<'merge' | 'replace'>('merge')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    setInfo(null); setError(''); setMode('merge')
    if (src) api.inspectBackup(src).then(setInfo).catch((e) => setError((e as Error).message))
  }, [src])

  async function go() {
    if (!src) return
    setBusy(true)
    try {
      const r = await api.restoreBackup(src, mode)
      const a = r.added
      toast.success('Sauvegarde restaurée', {
        description: [`${a.evaluations} évaluation(s) et ${a.corrections} correction(s) ajoutée(s)`,
          r.kept.evaluations + r.kept.corrections ? `${r.kept.evaluations + r.kept.corrections} déjà présente(s), gardée(s) telle(s) quelle(s)` : '',
          r.safety ? `état précédent gardé dans ${r.safety}` : ''].filter(Boolean).join(' · '),
        duration: 10000,
      })
      onDone(); onClose()
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }

  const m = info?.manifest
  return (
    <Dialog open={src !== null} onOpenChange={(v) => { if (!v && !busy) onClose() }} title="Restaurer une sauvegarde"
      description={src instanceof File ? src.name : src ?? ''}>
      {error ? <p className="flex items-start gap-1.5 text-sm text-danger"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{error}</p>
        : !info ? <div className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" />Vérification du fichier…</div>
        : <div className="space-y-4">
            <div className="rounded-lg bg-muted p-3 text-sm">
              <div className="font-medium">{plural(info.evaluations, 'évaluation', 'évaluations')} · {plural(info.corrections, 'correction assistée', 'corrections assistées')}{m?.examples ? ` · ${plural(m.examples, 'exemple', 'exemples')}` : ''}</div>
              <div className="mt-0.5 text-xs text-muted-foreground">Faite le {when(m?.created_at ?? '')}{m?.copies ? ' · avec les copies numérisées' : ' · sans les copies numérisées'} · {size(info.size)}</div>
            </div>
            <Segmented value={mode} onChange={setMode} aria-label="Mode de restauration"
              options={[{ value: 'merge', label: 'Ajouter ce qui manque' }, { value: 'replace', label: 'Remplacer tout' }]} />
            <p className="text-sm text-muted-foreground">
              {mode === 'merge'
                ? 'Les évaluations et corrections absentes d’ici sont ajoutées. Celles déjà présentes restent telles quelles.'
                : 'Les notes et corrections actuelles sont remplacées par celles de la sauvegarde. Une copie de l’état actuel est faite avant, au cas où.'}
            </p>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={onClose} disabled={busy}>Annuler</Button>
              <Button variant={mode === 'replace' ? 'danger' : 'default'} onClick={go} disabled={busy}>
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArchiveRestore className="h-4 w-4" />}{mode === 'replace' ? 'Remplacer' : 'Restaurer'}
              </Button>
            </div>
          </div>}
    </Dialog>
  )
}
