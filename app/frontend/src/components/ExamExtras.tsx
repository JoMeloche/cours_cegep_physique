import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { AlertTriangle, BookOpen, Check, Copy, Dices, Eye, HelpCircle, Loader2, Printer, Save, Accessibility, Target } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { LatexEditor } from '@/components/LatexEditor'
import { PdfView } from '@/components/PdfView'
import { api, type AdaptOptions, type Coverage, type ExamId } from '@/lib/api'
import { cn, durationText } from '@/lib/utils'

/* ------------------------------------------------------------------ draw number (seed) */

/** Plain-language explanation of the draw number, for teachers who never heard of a « seed ». */
export function SeedExplainer({ className }: { className?: string }) {
  return (
    <div className={cn('space-y-2 rounded-lg bg-muted p-3 text-xs leading-relaxed text-muted-foreground', className)}>
      <p>
        Le <b className="text-foreground">numéro de tirage</b> est comme le numéro d'une partie de dés : c'est lui qui décide quelles
        questions sont choisies et quelles valeurs sont tirées pour chaque version.
      </p>
      <p>
        <b className="text-foreground">Même numéro = même examen</b>, tant que le cours, la structure et la banque de questions n'ont
        pas changé. Il est imprimé sur chaque solutionnaire et sur la clé de correction.
      </p>
      <p>
        <b className="text-foreground">Pour refaire un examen</b> (copie perdue, PDF effacé) : inscrivez son numéro ici, puis
        Générer. Encore plus simple : dans <i>Examens produits</i>, le bouton <i>Refaire</i> rouvre l'examen avec tous ses réglages.
      </p>
      <p>Laissez le champ vide pour obtenir un nouveau tirage à chaque fois.</p>
    </div>
  )
}

/** The field where a teacher types a draw number back, with the explanation one click away. */
export function SeedField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [help, setHelp] = useState(false)
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <label htmlFor="seed" className="text-sm font-medium">Numéro de tirage <span className="font-normal text-muted-foreground">(optionnel)</span></label>
        <button type="button" onClick={() => setHelp(!help)} aria-expanded={help}
          className="flex items-center gap-1 text-xs text-primary hover:underline cursor-pointer">
          <HelpCircle className="h-3.5 w-3.5" />{help ? 'Masquer' : "C'est quoi ?"}
        </button>
      </div>
      <div className="relative">
        <Dices className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input id="seed" inputMode="numeric" className="pl-9 font-mono tabular-nums" placeholder="Nouveau tirage à chaque fois"
          value={value} onChange={(e) => onChange(e.target.value.replace(/\D/g, '').slice(0, 10))} />
      </div>
      {help && <SeedExplainer />}
    </div>
  )
}

/** The draw number of the exam on screen, easy to read and to copy. */
export function SeedBadge({ seed, onReuse }: { seed: number; onReuse?: () => void }) {
  const [copied, setCopied] = useState(false)
  const [help, setHelp] = useState(false)
  async function copy() {
    try { await navigator.clipboard.writeText(String(seed)); setCopied(true); setTimeout(() => setCopied(false), 1500) }
    catch { toast.info(`Numéro de tirage : ${seed}`) }
  }
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-dashed px-3 py-2">
        <Dices className="h-4 w-4 text-primary" aria-hidden />
        <span className="text-sm text-muted-foreground">Numéro de tirage</span>
        <span className="font-mono text-base font-semibold tabular-nums tracking-wider" aria-label={`Numéro de tirage ${seed}`}>{seed}</span>
        <div className="ml-auto flex items-center gap-1">
          <Button size="sm" variant="ghost" onClick={copy} title="Copier le numéro">{copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}{copied ? 'Copié' : 'Copier'}</Button>
          {onReuse && <Button size="sm" variant="ghost" onClick={onReuse} title="Garder ce numéro pour les prochaines générations">Garder ce numéro</Button>}
          <Button size="icon" variant="ghost" className="h-8 w-8" aria-label="À quoi sert le numéro de tirage ?" aria-expanded={help} onClick={() => setHelp(!help)}><HelpCircle className="h-4 w-4" /></Button>
        </div>
      </div>
      {help && <SeedExplainer />}
    </div>
  )
}

/* ------------------------------------------------------------------ print and adapted copies */
const TIME_OPTIONS = [25, 33, 50, 100]
const FONT_OPTIONS = [12, 14, 17, 20]
const SPACING_OPTIONS = [1, 1.25, 1.5, 2]

export const DEFAULT_ADAPT: AdaptOptions = { extra_time: 33, font_size: 14, sans: true, spacing: 1.5, one_per_page: true, versions: [] }

export function CopiesCard({ copies, onCopies, duplex, onDuplex, adaptOn, onAdaptOn, adapt, onAdapt, nVersions, duration }: {
  copies: number; onCopies: (n: number) => void; duplex: boolean; onDuplex: (v: boolean) => void
  adaptOn: boolean; onAdaptOn: (v: boolean) => void; adapt: AdaptOptions; onAdapt: (a: AdaptOptions) => void
  nVersions: number; duration: number
}) {
  const set = (p: Partial<AdaptOptions>) => onAdapt({ ...adapt, ...p })
  const adapted = Math.ceil((duration * (1 + adapt.extra_time / 100)) / 5) * 5
  const chosen = adapt.versions ?? []
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><Printer className="h-4 w-4 text-primary" />Impression et copies adaptées</span>}
        description="Produits avec les PDF de l'examen" />
      <CardBody className="space-y-5">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Copies à imprimer" hint="0 : pas de fichier d'impression">
            <Input type="number" min={0} max={500} value={copies || ''} placeholder="0" onChange={(e) => onCopies(Math.max(0, Math.min(500, Number(e.target.value) || 0)))} />
          </Field>
          <Field label="Recto verso" hint="Chaque copie commence sur une nouvelle feuille">
            <div className="flex h-9 items-center gap-2 text-sm"><Switch checked={duplex} onChange={onDuplex} aria-label="Impression recto verso" />{duplex ? 'Oui' : 'Non'}</div>
          </Field>
        </div>
        {copies > 0 && (
          <p className="-mt-2 text-xs text-muted-foreground">
            Un seul PDF avec les versions en alternance ({Array.from({ length: Math.min(copies, Math.max(nVersions, 1) + 1) }, (_, i) => `v${(i % Math.max(nVersions, 1)) + 1}`).join(', ')}…),
            dans l'ordre où vous les distribuez : deux voisins n'ont jamais la même version.
          </p>
        )}
        <div className="space-y-3 border-t pt-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 text-sm font-medium"><Accessibility className="h-4 w-4 text-primary" />Copies adaptées (services adaptés)</div>
              <p className="text-xs text-muted-foreground">Même examen, plus de temps, texte plus gros et aéré.</p>
            </div>
            <Switch checked={adaptOn} onChange={onAdaptOn} aria-label="Produire des copies adaptées" />
          </div>
          {adaptOn && (
            <div className="space-y-3 rounded-lg bg-muted/60 p-3">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Temps supplémentaire" hint={<>Durée imprimée : <b>{durationText(adapted)}</b></>}>
                  <Select value={String(adapt.extra_time)} onChange={(v) => set({ extra_time: Number(v) })}
                    options={(TIME_OPTIONS.includes(adapt.extra_time) ? TIME_OPTIONS : [...TIME_OPTIONS, adapt.extra_time].sort((a, b) => a - b)).map((t) => ({ value: String(t), label: `+${t} %` }))} />
                </Field>
                <Field label="Taille du texte">
                  <Select value={String(adapt.font_size)} onChange={(v) => set({ font_size: Number(v) })}
                    options={(FONT_OPTIONS.includes(adapt.font_size) ? FONT_OPTIONS : [...FONT_OPTIONS, adapt.font_size].sort((a, b) => a - b)).map((t) => ({ value: String(t), label: `${t} pt${t === 14 ? ' (conseillé)' : ''}` }))} />
                </Field>
                <Field label="Interligne">
                  <Select value={String(adapt.spacing)} onChange={(v) => set({ spacing: Number(v) })}
                    options={SPACING_OPTIONS.map((t) => ({ value: String(t), label: String(t).replace('.', ',') }))} />
                </Field>
                <Field label="Versions adaptées" hint="Aucune cochée : toutes">
                  <div className="flex flex-wrap gap-1">
                    {Array.from({ length: nVersions }, (_, i) => i + 1).map((n) => (
                      <button key={n} type="button" aria-pressed={chosen.includes(n)}
                        onClick={() => set({ versions: chosen.includes(n) ? chosen.filter((x) => x !== n) : [...chosen, n].sort() })}
                        className={cn('h-8 min-w-8 rounded-md border px-2 text-xs font-medium cursor-pointer', chosen.includes(n) ? 'border-primary bg-accent text-primary' : 'bg-card hover:bg-muted')}>v{n}</button>
                    ))}
                  </div>
                </Field>
              </div>
              <label className="flex items-center gap-2 text-sm"><Switch checked={adapt.sans} onChange={(v) => set({ sans: v })} aria-label="Police sans empattement" />Police sans empattement (plus lisible pour plusieurs élèves dyslexiques)</label>
              <label className="flex items-center gap-2 text-sm"><Switch checked={adapt.one_per_page} onChange={(v) => set({ one_per_page: v })} aria-label="Une question par page" />Une question par page, conceptuelles comprises</label>
            </div>
          )}
        </div>
      </CardBody>
    </Card>
  )
}

/* ------------------------------------------------------------------ formula sheet */
export function FormulaSheetRow({ course, exam, enabled, onEnabled, available, onChanged }: {
  course: string; exam: ExamId; enabled: boolean; onEnabled: (v: boolean) => void; available: boolean | null; onChanged: () => void
}) {
  const [open, setOpen] = useState(false)
  return (
    <div className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2.5">
      <div className="min-w-0">
        <div className="flex items-center gap-2 text-sm font-medium"><BookOpen className="h-4 w-4 text-primary" />Aide-mémoire à la fin de la copie</div>
        <p className="text-xs text-muted-foreground">{available === false ? 'Ce cours n’a pas encore d’aide-mémoire.' : 'Feuille de formules imprimée sur une page à part.'}</p>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>{available === false ? 'Créer' : 'Modifier'}</Button>
        <Switch checked={enabled && available !== false} onChange={onEnabled} aria-label="Imprimer l'aide-mémoire" />
      </div>
      <FormulaSheetDialog open={open} onClose={() => setOpen(false)} course={course} exam={exam} onSaved={onChanged} />
    </div>
  )
}

export function FormulaSheetDialog({ open, onClose, course, exam, onSaved }: { open: boolean; onClose: () => void; course: string; exam: ExamId; onSaved: () => void }) {
  const [text, setText] = useState('')
  const [forExam, setForExam] = useState(false)
  const [source, setSource] = useState('')
  const [pdf, setPdf] = useState<string | null>(null)
  const [busy, setBusy] = useState<'preview' | 'save' | null>(null)
  useEffect(() => {
    if (!open) return
    setPdf(null)
    api.formulaSheet(course, exam).then((r) => { setText(r.text); setSource(r.source); setForExam(r.source === 'exam') }).catch((e) => toast.error(e.message))
  }, [open, course, exam])
  async function preview() {
    setBusy('preview')
    try { setPdf((await api.previewFormulaSheet(course, text)).pdf) } catch (e) { toast.error((e as Error).message, { duration: 10000 }) } finally { setBusy(null) }
  }
  async function save() {
    setBusy('save')
    try {
      await api.saveFormulaSheet(course, { text, exam, for_exam: forExam })
      toast.success(forExam ? 'Aide-mémoire de cet examen enregistré' : `Aide-mémoire du cours ${course} enregistré`)
      onSaved(); onClose()
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(null) }
  }
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()} title="Aide-mémoire" className="max-w-4xl"
      description={source === 'bank' ? 'Ce cours utilise l’aide-mémoire de la banque dont il tire ses questions. Enregistrez pour en faire une copie propre à ce cours.'
        : 'Formules et constantes en LaTeX, imprimées sur une page à part à la fin de chaque copie.'}>
      <div className="space-y-3">
        <LatexEditor value={text} onChange={setText} minHeight="280px" placeholder={'\\[ v = \\lambda f \\qquad f_n = \\frac{n v}{2L} \\]'} />
        <label className="flex items-center gap-2 text-sm"><Switch checked={forExam} onChange={setForExam} aria-label="Propre à cet examen" />
          Propre à cet examen seulement (sinon : pour tous les examens du cours)</label>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="outline" onClick={preview} disabled={!!busy || !text.trim()}>{busy === 'preview' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Eye className="h-4 w-4" />}Aperçu</Button>
          <Button onClick={save} disabled={!!busy}>{busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}Enregistrer</Button>
        </div>
        {pdf && <PdfView title="Aperçu de l'aide-mémoire" url={`/api/previews/${pdf}.pdf`} />}
      </div>
    </Dialog>
  )
}

/* ------------------------------------------------------------------ competency coverage */
export function CoverageView({ c }: { c: Coverage }) {
  return (
    <div className="space-y-2 rounded-xl border p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
        <Target className="h-4 w-4 text-primary" />Éléments de la compétence {c.code && <Badge tone="primary">{c.code}</Badge>}
      </div>
      {!c.mapped ? (
        <p className="text-xs text-muted-foreground">Associez les thèmes aux éléments de compétence dans <i>Plan de cours</i> pour voir ce que couvre l'examen.</p>
      ) : (
        <div className="space-y-1.5">
          {c.elements.map((e) => (
            <div key={e.id} className="grid grid-cols-[2rem_minmax(0,1fr)_7rem] items-center gap-2 text-xs">
              <span className={cn('font-semibold tabular-nums', e.points === 0 && 'text-warning')}>{e.id}.</span>
              <span className="truncate" title={e.text}>{e.text || `Élément ${e.id}`}</span>
              <span className="flex items-center gap-1.5">
                <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted"><span className={cn('block h-full rounded-full', e.points ? 'bg-primary' : 'bg-warning')} style={{ width: `${Math.min(100, e.pct)}%` }} /></span>
                <span className="w-9 text-right tabular-nums">{e.pct} %</span>
              </span>
            </div>
          ))}
          {c.unmapped_points > 0 && <p className="text-xs text-muted-foreground">{c.unmapped_points} points sur des thèmes sans élément : {c.unmapped_topics.map((t) => t.replace(/_/g, ' ')).join(', ')}</p>}
          {c.missing.length > 0 && (
            <p className={cn('flex gap-1.5 text-xs', c.is_final ? 'text-warning' : 'text-muted-foreground')}>
              {c.is_final && <AlertTriangle className="h-3.5 w-3.5 shrink-0" />}
              {c.is_final ? 'L’examen final ne couvre pas ' : 'Non couverts par cet examen : '}
              {c.missing.length > 1 ? 'les éléments ' : 'l’élément '}{c.missing.join(', ')}.
            </p>
          )}
        </div>
      )}
    </div>
  )
}
