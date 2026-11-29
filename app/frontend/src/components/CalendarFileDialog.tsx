import { useEffect, useState } from 'react'
import { CalendarDays, Download, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Segmented } from '@/components/ui/switch'
import { api, planIcsUrl, type CoursePlan, type IcsVersion } from '@/lib/api'

/** The échéancier as an .ics file for Google Agenda, Apple Calendrier, Outlook or Moodle. */
export function CalendarFileDialog({ open, onOpenChange, plan, group, dirty, desktop }: {
  open: boolean; onOpenChange: (v: boolean) => void; plan: CoursePlan; group: string; dirty: boolean; desktop: boolean
}) {
  const [version, setVersion] = useState<IcsVersion>('etudiant')
  const [busy, setBusy] = useState(false)
  const [g, setG] = useState(group)
  useEffect(() => { if (open) setG(group) }, [open, group])
  const groups = plan.groups.map((x) => x.code)
  const current = plan.groups.find((x) => x.code === g) ?? plan.groups[0]
  const url = planIcsUrl(plan.course, plan.name, groups.length > 1 ? current?.code : undefined, version)
  const timed = (current?.meetings ?? []).some((m) => m.start)

  async function saveDesktop() {
    setBusy(true)
    try {
      const r = await fetch(url)
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Erreur ${r.status}`)
      const path = decodeURIComponent(r.headers.get('X-Saved-Path') ?? '')
      toast.success('Calendrier enregistré')
      if (path) api.open(path, true).catch(() => {})
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Calendrier (.ics)" className="max-w-xl"
      description="Toutes les séances de l'échéancier dans un fichier à importer dans un agenda : date, heure, local, notions, laboratoires, examens et remises. Un fichier par groupe.">
      <div className="space-y-4">
        {groups.length > 1 && <Segmented aria-label="Groupe" value={current?.code ?? ''} onChange={(v) => setG(v)}
          options={groups.map((c) => ({ value: c, label: `Groupe ${c}` }))} />}
        <Segmented aria-label="Version" value={version} onChange={(v) => setVersion(v)} options={[
          { value: 'etudiant', label: 'Pour les étudiants' },
          { value: 'enseignant', label: 'Pour moi (enseignant)' },
        ]} />
        <p className="text-sm text-muted-foreground">
          {version === 'etudiant'
            ? "Ce qui figure sur l'échéancier imprimé. À déposer dans Moodle ou à envoyer au groupe : chacun l'importe dans son agenda."
            : "En plus : l'examen du générateur, le labo de la banque et sa variante de remise, le quiz de préparation de chaque séance."}
        </p>
        {!timed && <p className="rounded-lg border border-amber-300/60 bg-amber-50 p-3 text-xs text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
          Aucune heure de début dans l'horaire de la semaine : les séances seront des événements « toute la journée ». Ajoutez l'heure de chaque période (onglet Horaire{groups.length > 1 ? `, groupe ${current?.code}` : ''}) pour des événements à l'heure du cours.
        </p>}
        {dirty && <p className="text-xs text-muted-foreground">Le fichier contient la dernière version enregistrée.</p>}
        <details className="rounded-lg border p-3 text-sm">
          <summary className="cursor-pointer font-medium">Comment l'importer</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">
            <li>Google Agenda (ordinateur) : Paramètres › Importer et exporter › Importer. Choisir un agenda dédié au cours pour pouvoir le retirer d'un coup.</li>
            <li>Apple Calendrier : ouvrir le fichier, ou Fichier › Importer. Sur iPhone, toucher le fichier reçu par courriel.</li>
            <li>Outlook : Ajouter un calendrier › Charger à partir d'un fichier.</li>
            <li>Moodle : Calendrier › Importer ou exporter des calendriers. L'export Moodle (.mbz) l'ajoute aussi au cours.</li>
            <li>Échéancier modifié : réimporter le nouveau fichier met à jour les mêmes événements dans Apple et Outlook ; dans Google, supprimer l'agenda du cours et réimporter.</li>
          </ul>
        </details>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Fermer</Button>
          {desktop
            ? <Button onClick={saveDesktop} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}Enregistrer le .ics</Button>
            : <a href={url} download><Button><CalendarDays className="h-4 w-4" />Télécharger le .ics</Button></a>}
        </div>
      </div>
    </Dialog>
  )
}
