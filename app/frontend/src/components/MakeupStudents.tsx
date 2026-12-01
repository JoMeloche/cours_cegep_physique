import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Loader2, Plus, UserRoundCheck, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { makeupStudents, pct, type KnownStudent } from '@/lib/results'
import { cn } from '@/lib/utils'

export interface MakeupStudent { name: string; da: string }

const key = (s: { name: string; da?: string }) => s.da || s.name.trim().toLowerCase()

/** Who writes the reprise: the questions each one already had (every graded exam of the course, the version they
 * wrote) are kept out of it. Students come from Résultats; a name can also be typed. */
export function MakeupStudentsCard({ course, exam, date, value, onChange }: {
  course: string; exam: string | number; date: string; value: MakeupStudent[]; onChange: (v: MakeupStudent[]) => void
}) {
  const [known, setKnown] = useState<KnownStudent[] | null>(null)
  const [typed, setTyped] = useState('')
  useEffect(() => {
    if (!course) return
    setKnown(null)
    makeupStudents(course, exam, date).then((r) => setKnown(r.students)).catch(() => setKnown([]))
  }, [course, exam, date])
  const chosen = new Set(value.map(key))
  const toggle = (s: MakeupStudent) => onChange(chosen.has(key(s)) ? value.filter((x) => key(x) !== key(s)) : [...value, { name: s.name, da: s.da }])
  const add = () => {
    const name = typed.trim()
    if (name && !chosen.has(key({ name }))) onChange([...value, { name, da: '' }])
    setTyped('')
  }
  const extra = value.filter((v) => !(known ?? []).some((k) => key(k) === key(v)))
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><UserRoundCheck className="h-4 w-4 text-primary" />Élèves de la reprise</span>}
        description="Les questions que chacun a déjà eues ce cours-ci (sa version de chaque examen corrigé) sont écartées. Sans élève choisi : seules les questions de l'examen régulier sont évitées." />
      <CardBody className="space-y-3">
        {known === null ? <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
          : !known.length ? (
            <p className="text-sm text-muted-foreground">
              Aucune note saisie pour ce cours cette session. Entrez les notes dans <Link to="/resultats" className="text-primary hover:underline">Saisie des notes</Link> pour
              que l'application sache quelle version chaque élève a eue, ou tapez le nom ci-dessous.
            </p>
          ) : (
            <ul className="max-h-60 divide-y overflow-auto rounded-lg border">
              {known.map((s) => {
                const on = chosen.has(key(s))
                return (
                  <li key={key(s)}>
                    <label className={cn('flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-muted/60', on && 'bg-accent/60')}>
                      <input type="checkbox" checked={on} onChange={() => toggle(s)} className="h-4 w-4 accent-[var(--primary)]" aria-label={s.name} />
                      <span className="min-w-0 flex-1 truncate">{s.name}{s.group && <span className="text-muted-foreground"> · gr. {s.group}</span>}</span>
                      {s.absent ? <Badge tone="warning">Absent</Badge>
                        : s.in_exam ? <span className="text-xs text-muted-foreground tabular-nums">{s.version ? `v${s.version} · ` : ''}{pct(s.pct)}</span>
                        : <span className="text-xs text-muted-foreground">pas de note</span>}
                    </label>
                  </li>
                )
              })}
            </ul>
          )}
        {extra.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {extra.map((s) => (
              <Badge key={key(s)} className="gap-1">{s.name}
                <button onClick={() => toggle(s)} aria-label={`Retirer ${s.name}`} className="cursor-pointer"><X className="h-3 w-3" /></button>
              </Badge>
            ))}
          </div>
        )}
        <div className="flex gap-2">
          <Input value={typed} onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add() } }}
            placeholder="Autre élève (nom)" aria-label="Ajouter un élève" />
          <Button variant="outline" onClick={add} disabled={!typed.trim()}><Plus className="h-4 w-4" />Ajouter</Button>
        </div>
        {value.length > 0 && <p className="text-xs text-muted-foreground">{value.length} élève{value.length > 1 ? 's' : ''} choisi{value.length > 1 ? 's' : ''}.</p>}
      </CardBody>
    </Card>
  )
}
