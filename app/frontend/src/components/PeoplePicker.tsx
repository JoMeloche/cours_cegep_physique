import { useMemo, useState } from 'react'
import { Check, Search } from 'lucide-react'
import { Input } from '@/components/ui/input'
import type { Person } from '@/lib/api'
import { cn } from '@/lib/utils'

/** Choose colleagues in a searchable list. */
export function PeoplePicker({ people, chosen, onChange }: { people: Person[]; chosen: Set<number>; onChange: (v: Set<number>) => void }) {
  const [filter, setFilter] = useState('')
  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase()
    return f ? people.filter((p) => (p.name + ' ' + p.email).toLowerCase().includes(f)) : people
  }, [people, filter])
  const toggle = (id: number) => { const s = new Set(chosen); if (s.has(id)) s.delete(id); else s.add(id); onChange(s) }
  return (
    <div className="rounded-lg border">
      <div className="relative border-b p-2">
        <Search className="absolute left-4 top-4 h-4 w-4 text-muted-foreground" />
        <Input className="pl-8" aria-label="Rechercher un collègue" placeholder="Rechercher un collègue…" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      <div className="max-h-60 overflow-auto p-1">
        {!people.length && <p className="p-4 text-center text-sm text-muted-foreground">Aucun autre utilisateur approuvé pour l'instant.</p>}
        {shown.map((p) => (
          <button key={p.id} type="button" aria-pressed={chosen.has(p.id)} onClick={() => toggle(p.id)}
            className="flex w-full items-center gap-3 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted cursor-pointer">
            <span className={cn('grid h-4 w-4 shrink-0 place-items-center rounded border', chosen.has(p.id) && 'border-primary bg-primary text-primary-foreground')}>
              {chosen.has(p.id) && <Check className="h-3 w-3" />}
            </span>
            <span className="flex-1 truncate">{p.name}</span>
            <span className="truncate text-xs text-muted-foreground">{p.email}</span>
          </button>
        ))}
      </div>
    </div>
  )
}
