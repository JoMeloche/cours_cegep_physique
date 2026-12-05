import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { Check, ImagePlus, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Segmented } from '@/components/ui/switch'
import { api } from '@/lib/api'
import { loadBranding, setUserAccent, useBranding, userAccent, type Branding } from '@/lib/theme'
import { cn } from '@/lib/utils'

function Swatches({ themes, value, onChange, allowDefault }: { themes: Branding['themes']; value: string; onChange: (v: string) => void; allowDefault?: string }) {
  const custom = /^#[0-9a-f]{6}$/i.test(value) ? value : ''
  return (
    <div className="flex flex-wrap items-center gap-2">
      {allowDefault !== undefined && (
        <button type="button" onClick={() => onChange('')} aria-pressed={!value}
          className={cn('h-8 rounded-full border px-3 text-xs font-medium cursor-pointer', !value ? 'border-primary text-primary' : 'text-muted-foreground hover:text-foreground')}>
          {allowDefault}
        </button>
      )}
      {themes.map((t) => (
        <button key={t.key} type="button" title={t.label} aria-label={t.label} aria-pressed={value === t.key} onClick={() => onChange(t.key)}
          className={cn('grid h-8 w-8 place-items-center rounded-full ring-offset-2 ring-offset-card cursor-pointer', value === t.key && 'ring-2 ring-foreground/60')} style={{ background: t.color }}>
          {value === t.key && <Check className="h-4 w-4 text-white" />}
        </button>
      ))}
      <label title="Couleur personnalisée" className={cn('relative grid h-8 w-8 cursor-pointer place-items-center overflow-hidden rounded-full border', custom && 'ring-2 ring-foreground/60 ring-offset-2 ring-offset-card')}
        style={{ background: custom || 'conic-gradient(red, yellow, lime, aqua, blue, magenta, red)' }}>
        <input type="color" className="absolute inset-0 cursor-pointer opacity-0" value={custom || '#4f46e5'} onChange={(e) => onChange(e.target.value.toUpperCase())} aria-label="Couleur personnalisée" />
      </label>
    </div>
  )
}

/** Each teacher's own color theme, kept in this browser. */
export function AppearanceCard() {
  const b = useBranding()
  const [accent, setAccent] = useState(userAccent())
  if (!b) return null
  const schoolTheme = b.themes.find((t) => t.key === b.theme)?.label ?? 'personnalisé'
  return (
    <Card>
      <CardHeader title="Apparence" description="Votre couleur, sur cet ordinateur. Le mode sombre se change au bas du menu." />
      <CardBody>
        <Swatches themes={b.themes} value={accent} onChange={(v) => { setAccent(v); setUserAccent(v) }} allowDefault={`Celle du cégep (${schoolTheme})`} />
      </CardBody>
    </Card>
  )
}

/** For the whole installation: the cégep's name and logo, the default theme, the sign-in welcome text. */
export function SchoolIdentityCard() {
  const b = useBranding()
  const [draft, setDraft] = useState<{ school?: string; description?: string }>({})
  const logoInput = useRef<HTMLInputElement>(null)
  if (!b) return null
  async function save(patch: Parameters<typeof api.saveBranding>[0]) {
    try { await api.saveBranding(patch); await loadBranding(true); setDraft({}); toast.success('Apparence du cégep enregistrée') } catch (e) { toast.error((e as Error).message) }
  }
  async function onLogo(f: File | undefined) {
    if (!f) return
    try { await api.uploadBrandingLogo(f); await loadBranding(true); toast.success('Logo ajouté') } catch (e) { toast.error((e as Error).message) }
  }
  const school = draft.school ?? b.school
  const description = draft.description ?? (b.custom_description ? b.description : '')
  const changed = draft.school !== undefined || draft.description !== undefined
  return (
    <Card>
      <CardHeader title="Identité du cégep" description="Pour tous les utilisateurs : le logo et le nom dans le menu, la couleur par défaut et le texte d'accueil de la page de connexion."
        action={changed && <Button size="sm" onClick={() => save({ school, description })}>Enregistrer</Button>} />
      <CardBody className="space-y-4">
        <div className="space-y-4">
          <Field label="Nom affiché"><Input value={school} placeholder="Cégep de …" onChange={(e) => setDraft({ ...draft, school: e.target.value })} /></Field>
          <Field label="Logo">
            <div className="flex items-center gap-3">
              {b.logo ? <img src={b.logo} alt="Logo" className="h-12 w-12 rounded-lg border bg-white object-contain p-1" /> : <div className="grid h-12 w-12 place-items-center rounded-lg border border-dashed text-muted-foreground"><ImagePlus className="h-5 w-5" /></div>}
              <input ref={logoInput} type="file" accept=".png,.jpg,.jpeg,.svg,.webp" className="hidden" onChange={(e) => onLogo(e.target.files?.[0])} />
              <Button size="sm" variant="outline" onClick={() => logoInput.current?.click()}>{b.logo ? 'Remplacer' : 'Ajouter'}</Button>
              {b.logo && <Button size="sm" variant="ghost" onClick={async () => { await api.deleteBrandingLogo(); await loadBranding(true) }}><Trash2 className="h-4 w-4" /></Button>}
            </div>
          </Field>
          <Field label="Couleur par défaut"><Swatches themes={b.themes} value={b.theme} onChange={(v) => save({ theme: v || 'indigo' })} /></Field>
          <Field label="Mode par défaut">
            <Segmented value={b.dark} onChange={(v) => save({ dark: v })} options={[{ value: 'auto', label: 'Selon l’ordinateur' }, { value: 'light', label: 'Clair' }, { value: 'dark', label: 'Sombre' }]} />
          </Field>
        </div>
        <Field label="Texte d'accueil de la connexion" hint="Vide : la description par défaut de CourseGen.">
          <Textarea rows={4} value={description} placeholder={b.custom_description ? '' : b.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
        </Field>
      </CardBody>
    </Card>
  )
}
