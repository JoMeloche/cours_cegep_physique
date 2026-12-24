import { Fragment, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { AlertTriangle, BarChart3, ChevronDown, ChevronRight, ClipboardList, Info, Loader2, X } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import { Segmented } from '@/components/ui/switch'
import { fr, pct, results, type Describe, type Row, type Stats as StatsData } from '@/lib/results'
import { sessionName, setScope, useScope } from '@/lib/sessions'
import { cn } from '@/lib/utils'

const ALL = '__all'
const FILTERS = ['course', 'session', 'teacher', 'group', 'kind', 'set'] as const
type FilterKey = typeof FILTERS[number]

export default function Stats() {
  const [params, setParams] = useSearchParams()
  const scope = useScope()
  // The course and the session are those chosen on the other pages; one evaluation is shown whatever they are.
  const filters = useMemo(() => {
    const f = Object.fromEntries(FILTERS.map((k) => [k, params.get(k) ?? ''])) as Record<FilterKey, string>
    return { ...f, ...(f.set ? { course: '', session: '' } : scope) }
  }, [params, scope])
  const [data, setData] = useState<StatsData | null>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    setLoading(true)
    results.stats(filters).then(setData).catch((e) => toast.error(e.message)).finally(() => setLoading(false))
  }, [filters])
  const setFilter = (k: FilterKey, v: string) => {
    if (k === 'course' || k === 'session') {
      setScope({ [k]: v === ALL ? '' : v })
      if (!filters.set) return
      k = 'set'; v = ''
    }
    const p = new URLSearchParams(params)
    if (v && v !== ALL) p.set(k, v); else p.delete(k)
    setParams(p, { replace: true })
  }
  const active = FILTERS.filter((k) => filters[k])

  if (!data) return <div className="grid min-h-[50vh] place-items-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
  const o = data.options
  const empty = !data.summary.n
  return (
    <div>
      <PageHeader title="Statistiques" subtitle="Moyennes, réussite et qualité des questions, à partir des notes saisies et des corrections confirmées."
        actions={<Link to="/resultats"><Button variant="outline"><ClipboardList className="h-4 w-4" />Saisie des notes</Button></Link>} />
      <div className="space-y-6 p-4 sm:p-6 lg:p-8">
        {/* filters: one row above every chart */}
        <div className="flex flex-wrap items-end gap-2" role="group" aria-label="Filtres">
          <FilterSelect label="Cours" value={filters.course} onChange={(v) => setFilter('course', v)} options={withChosen(o.courses, filters.course).map((c) => ({ value: c, label: c }))} />
          <FilterSelect label="Session" value={filters.session} onChange={(v) => setFilter('session', v)} options={withChosen(o.sessions, filters.session).map((c) => ({ value: c, label: sessionName(c) }))} />
          <FilterSelect label="Professeur" value={filters.teacher} onChange={(v) => setFilter('teacher', v)} options={o.teachers.map((c) => ({ value: c, label: c }))} />
          <FilterSelect label="Groupe" value={filters.group} onChange={(v) => setFilter('group', v)} options={o.groups.map((c) => ({ value: c, label: `Gr. ${c}` }))} />
          <FilterSelect label="Type" value={filters.kind} onChange={(v) => setFilter('kind', v)} options={[{ value: 'exam', label: 'Examens' }, { value: 'lab', label: 'Laboratoires' }]} />
          <FilterSelect label="Évaluation" value={filters.set} onChange={(v) => setFilter('set', v)} wide
            options={o.sets.filter((s) => (!filters.course || s.course === filters.course) && (!filters.session || s.session === filters.session))
              .map((s) => ({ value: s.id, label: `${s.course} · ${s.title}` }))} />
          {!!active.length && <Button size="sm" variant="ghost" onClick={() => { setScope({ course: '', session: '' }); setParams({}, { replace: true }) }}><X className="h-4 w-4" />Tout effacer</Button>}
          {loading && <Loader2 className="mb-2 h-4 w-4 animate-spin text-muted-foreground" />}
        </div>

        {empty ? <EmptyState filtered={!!active.length} /> : <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
            <Kpi label="Moyenne" value={pct(data.summary.mean)} hint={`Médiane ${pct(data.summary.median)}`} />
            <Kpi label="Taux de réussite" value={pct(data.summary.pass_rate)} hint={`Note ≥ ${fr(data.pass_pct)} %`} />
            <Kpi label="Écart type" value={`${fr(data.summary.sd)} pts`} hint={`Q1 ${pct(data.summary.q1)} · Q3 ${pct(data.summary.q3)}`} />
            <Kpi label="Copies" value={String(data.summary.n)} hint={`${data.summary.n_students} étudiant${data.summary.n_students > 1 ? 's' : ''}`} />
            <Kpi label="Évaluations" value={String(data.summary.n_sets)} hint={`${data.summary.n_questions} questions`} />
            <Kpi label="À suivre" value={String(data.at_risk.length)} hint="moyenne sous le seuil" tone={data.at_risk.length ? 'danger' : undefined} />
          </div>

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-5">
            <Card className="xl:col-span-2">
              <CardHeader title="Répartition des notes" description="Nombre de copies par tranche de 10 %." />
              <CardBody><Histogram bins={data.histogram} pass={data.pass_pct} /></CardBody>
            </Card>
            <Compare data={data} className="xl:col-span-3" />
          </div>

          <Trends data={data} />
          <Evaluations data={data} />
          <Questions data={data} />

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
            {!!data.topics.length && (
              <Card>
                <CardHeader title="Réussite par thème" description="Moyenne des questions de chaque thème, toutes évaluations confondues." />
                <CardBody><BarRows rows={data.topics.map((t) => ({ ...t, sub: `${t.n_questions} question${t.n_questions > 1 ? 's' : ''}` }))} pass={data.pass_pct} /></CardBody>
              </Card>
            )}
            {data.types.length > 1 && (
              <Card>
                <CardHeader title="Par type de question" description="Problèmes de développement et questions conceptuelles." />
                <CardBody><BarRows rows={data.types} pass={data.pass_pct} /></CardBody>
              </Card>
            )}
            {!!data.criteria.length && (
              <Card>
                <CardHeader title="Critères des laboratoires" description="Réussite moyenne de chaque critère de la grille." />
                <CardBody><BarRows rows={data.criteria.map((c) => ({ ...c, key: `${c.lab}|${c.criterion}`, label: c.criterion, sub: c.set_title }))} pass={data.pass_pct} /></CardBody>
              </Card>
            )}
          </div>
          <AtRisk data={data} />
        </>}
      </div>
    </div>
  )
}

/** The choice made on another page stays in the list, even without marks. */
const withChosen = (list: string[], v: string) => (v && !list.includes(v) ? [...list, v] : list)

function FilterSelect({ label, value, onChange, options, wide }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; wide?: boolean }) {
  return (
    <div className={cn('flex flex-col gap-1', wide ? 'w-full sm:w-72' : 'w-[calc(50%-0.25rem)] sm:w-40')}>
      <span className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</span>
      <Select value={value || ALL} onChange={onChange} aria-label={label} className={cn(value && 'border-primary/50 bg-accent/40')}
        options={[{ value: ALL, label: 'Tous' }, ...options]} />
    </div>
  )
}

function EmptyState({ filtered }: { filtered: boolean }) {
  return (
    <Card>
      <CardBody className="grid place-items-center gap-3 py-16 text-center">
        <div className="grid h-12 w-12 place-items-center rounded-2xl bg-accent text-primary"><BarChart3 className="h-6 w-6" /></div>
        <h2 className="text-lg font-semibold">{filtered ? 'Aucune note pour ces filtres' : 'Pas encore de notes'}</h2>
        <p className="max-w-md text-sm text-muted-foreground">
          {filtered ? 'Élargissez la recherche ou effacez les filtres.'
            : 'Saisissez ou collez les notes d’un examen produit ou d’un laboratoire. Les copies confirmées dans la Correction assistée arrivent ici toutes seules.'}
        </p>
        {!filtered && <Link to="/resultats"><Button><ClipboardList className="h-4 w-4" />Saisir des notes</Button></Link>}
      </CardBody>
    </Card>
  )
}

function Kpi({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: 'danger' }) {
  return (
    <Card className="px-4 py-3">
      <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className={cn('mt-1 text-2xl font-semibold tabular-nums', tone === 'danger' && 'text-danger')}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted-foreground">{hint}</div>}
    </Card>
  )
}

/* ------------------------------------------------------------------ charts */
function Histogram({ bins, pass }: { bins: { from: number; to: number; n: number }[]; pass: number }) {
  const max = Math.max(1, ...bins.map((b) => b.n))
  const total = bins.reduce((a, b) => a + b.n, 0)
  return (
    <div>
      <div className="relative flex h-48 items-end gap-[2px] border-b" role="img" aria-label="Histogramme des notes">
        {bins.map((b) => {
          const fail = b.to <= pass
          return (
            <div key={b.from} className="group relative flex h-full flex-1 flex-col justify-end">
              {b.n > 0 && <div className="mb-1 text-center text-[11px] tabular-nums text-muted-foreground">{b.n}</div>}
              <div className={cn('rounded-t-[4px] transition-opacity group-hover:opacity-80', fail ? 'bg-danger/60' : 'bg-primary')}
                style={{ height: `${(b.n / max) * 82}%`, minHeight: b.n ? 3 : 0 }} />
              <Tip>{b.from}–{b.to} % · {b.n} copie{b.n > 1 ? 's' : ''} ({total ? fr((100 * b.n) / total) : 0} %)</Tip>
            </div>
          )
        })}
      </div>
      <div className="mt-1 flex gap-[2px] text-[10px] tabular-nums text-muted-foreground">
        {bins.map((b) => <div key={b.from} className="flex-1 text-center">{b.from}</div>)}
      </div>
      <div className="mt-3 flex flex-wrap gap-4 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-danger/60" />Sous la note de passage ({fr(pass)} %)</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-primary" />Réussite</span>
      </div>
    </div>
  )
}

function Tip({ children }: { children: React.ReactNode }) {
  return (
    <div className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1 hidden -translate-x-1/2 whitespace-nowrap rounded-md border bg-card px-2 py-1 text-xs shadow-lg group-hover:block">
      {children}
    </div>
  )
}

type BarRow = Describe & { key: string; label: string; sub?: string }
/** One horizontal bar per row: the mean on a 0–100 % track, the middle half (Q1–Q3) as a band, the pass mark as a rule. */
function BarRows({ rows, pass, limit }: { rows: BarRow[]; pass: number; limit?: number }) {
  const [all, setAll] = useState(false)
  const shown = limit && !all ? rows.slice(0, limit) : rows
  return (
    <div className="space-y-2.5">
      <div className="grid grid-cols-[minmax(0,10rem)_1fr_3.5rem] items-center gap-3 text-[11px] uppercase tracking-wide text-muted-foreground sm:grid-cols-[minmax(0,14rem)_1fr_3.5rem_4.5rem]">
        <span /><span className="flex justify-between"><span>0 %</span><span>100 %</span></span><span className="text-right">Moy.</span><span className="hidden text-right sm:block">Réussite</span>
      </div>
      {shown.map((r) => (
        <div key={r.key} className="group relative grid grid-cols-[minmax(0,10rem)_1fr_3.5rem] items-center gap-3 sm:grid-cols-[minmax(0,14rem)_1fr_3.5rem_4.5rem]">
          <div className="min-w-0">
            <div className="truncate text-sm">{r.label}</div>
            {r.sub && <div className="truncate text-xs text-muted-foreground">{r.sub}</div>}
          </div>
          <div className="relative h-5 rounded-[4px] bg-muted">
            {r.q1 !== undefined && r.q3 !== undefined && (
              <div className="absolute inset-y-1.5 rounded-[2px] bg-primary/20" style={{ left: `${r.q1}%`, width: `${Math.max(0.5, r.q3 - r.q1)}%` }} />
            )}
            <div className="absolute inset-y-0 left-0 rounded-[4px] bg-primary/85" style={{ width: `${Math.max(0, Math.min(100, r.mean ?? 0))}%`, height: '40%', top: '30%' }} />
            <div className="absolute inset-y-[-3px] w-px bg-foreground/40" style={{ left: `${pass}%` }} aria-hidden />
            <Tip>
              <div className="font-medium">{r.label}</div>
              <div>Moyenne {pct(r.mean)} · médiane {pct(r.median)} · écart type {fr(r.sd)}</div>
              <div>Min {pct(r.min)} · max {pct(r.max)} · {r.n} copie{r.n > 1 ? 's' : ''} · réussite {pct(r.pass_rate)}</div>
            </Tip>
          </div>
          <div className={cn('text-right text-sm font-medium tabular-nums', (r.mean ?? 0) < pass && 'text-danger')}>{fr(r.mean)}</div>
          <div className="hidden text-right text-xs tabular-nums text-muted-foreground sm:block">{pct(r.pass_rate)}<div>n = {r.n}</div></div>
        </div>
      ))}
      {limit && rows.length > limit && (
        <button onClick={() => setAll(!all)} className="text-sm font-medium text-primary hover:underline cursor-pointer">{all ? 'Voir moins' : `Voir les ${rows.length}`}</button>
      )}
      <div className="flex flex-wrap gap-4 pt-1 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span className="h-1.5 w-4 rounded-full bg-primary/85" />Moyenne</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-sm bg-primary/20" />Moitié centrale (Q1–Q3)</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-px bg-foreground/40" />Note de passage</span>
      </div>
    </div>
  )
}

function Compare({ data, className }: { data: StatsData; className?: string }) {
  const tabs: { value: string; label: string; rows: Row[] }[] = [
    { value: 'teacher', label: 'Professeur', rows: data.by_teacher },
    { value: 'session', label: 'Session', rows: data.by_session },
    { value: 'course', label: 'Cours', rows: data.by_course },
    { value: 'group', label: 'Groupe', rows: data.by_group.map((g) => ({ ...g, label: `${g.label} · ${g.course} ${g.session}` })) },
    { value: 'kind', label: 'Type', rows: data.by_kind },
  ]
  const [tab, setTab] = useState('teacher')
  const cur = tabs.find((t) => t.value === tab)!
  return (
    <Card className={className}>
      <CardHeader title="Comparer les moyennes" description="Survolez une barre pour la médiane, l'écart type et les extrêmes." />
      <CardBody className="space-y-4">
        <Segmented value={tab} onChange={setTab} options={tabs.map((t) => ({ value: t.value, label: t.label }))} aria-label="Comparer par" />
        <BarRows rows={cur.rows.map((r) => ({ ...r, sub: tab === 'group' ? r.teacher : undefined }))} pass={data.pass_pct} limit={12} />
      </CardBody>
    </Card>
  )
}

const SERIES = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)']
function Trends({ data }: { data: StatsData }) {
  const sessions = [...new Set(data.trends.flatMap((t) => t.points.map((p) => p.session)))].sort(
    (a, b) => data.options.sessions.indexOf(a) - data.options.sessions.indexOf(b))
  const [hover, setHover] = useState<number | null>(null)
  if (sessions.length < 2) return null
  const lines = data.trends.slice(0, 4)
  const W = 720, H = 240, L = 40, R = 90, T = 16, B = 28
  const x = (i: number) => L + (i * (W - L - R)) / (sessions.length - 1)
  const lo = Math.max(0, Math.floor((Math.min(...lines.flatMap((t) => t.points.map((p) => p.mean ?? 100))) - 10) / 10) * 10)
  const y = (v: number) => T + ((100 - v) * (H - T - B)) / (100 - lo)
  const ticks = Array.from({ length: (100 - lo) / 10 + 1 }, (_, i) => lo + i * 10).filter((v) => (100 - lo) <= 50 || v % 20 === 0)
  return (
    <Card>
      <CardHeader title="Évolution d'une session à l'autre" description={`Moyenne par cours et par session${data.trends.length > 4 ? ' (4 premiers cours ; filtrez pour les autres)' : ''}.`} />
      <CardBody>
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full max-w-4xl" role="img" aria-label="Moyennes par session" onMouseLeave={() => setHover(null)}>
            {ticks.map((v) => (
              <g key={v}>
                <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--border)" strokeDasharray={v === data.pass_pct ? '4 3' : undefined} strokeWidth={1} />
                <text x={L - 8} y={y(v) + 4} textAnchor="end" fontSize={11} fill="var(--muted-foreground)">{v}</text>
              </g>
            ))}
            {sessions.map((s, i) => <text key={s} x={x(i)} y={H - 8} textAnchor="middle" fontSize={11} fill="var(--muted-foreground)">{s}</text>)}
            {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="var(--muted-foreground)" strokeOpacity={0.4} />}
            {lines.map((t, li) => {
              const pts = t.points.filter((p) => p.mean !== undefined).map((p) => ({ i: sessions.indexOf(p.session), v: p.mean! }))
              const last = pts[pts.length - 1]
              return (
                <g key={t.course}>
                  <polyline fill="none" stroke={SERIES[li]} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" points={pts.map((p) => `${x(p.i)},${y(p.v)}`).join(' ')} />
                  {pts.map((p) => <circle key={p.i} cx={x(p.i)} cy={y(p.v)} r={4} fill={SERIES[li]} stroke="var(--card)" strokeWidth={2} />)}
                  {last && <text x={x(last.i) + 8} y={y(last.v) + 4} fontSize={11} fill="var(--foreground)">{t.course}</text>}
                </g>
              )
            })}
            {sessions.map((s, i) => (
              <rect key={s} x={x(i) - (W - L - R) / (2 * (sessions.length - 1))} y={T} width={(W - L - R) / (sessions.length - 1)} height={H - T - B}
                fill="transparent" onMouseEnter={() => setHover(i)} />
            ))}
          </svg>
          {hover !== null && (
            <div className="pointer-events-none absolute top-2 rounded-md border bg-card px-2.5 py-1.5 text-xs shadow-lg"
              style={{ left: `${(x(hover) / W) * 100}%`, transform: hover > sessions.length / 2 ? 'translateX(calc(-100% - 8px))' : 'translateX(8px)' }}>
              <div className="mb-1 font-medium">{sessions[hover]}</div>
              {lines.map((t, li) => {
                const p = t.points.find((p) => p.session === sessions[hover])
                return p ? (
                  <div key={t.course} className="flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full" style={{ background: SERIES[li] }} />
                    <span>{t.course}</span><span className="ml-auto pl-3 tabular-nums">{pct(p.mean)} · n = {p.n}</span>
                  </div>
                ) : null
              })}
            </div>
          )}
        </div>
        <div className="mt-2 flex flex-wrap gap-4 text-xs text-muted-foreground">
          {lines.map((t, li) => <span key={t.course} className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 rounded-full" style={{ background: SERIES[li] }} />{t.course}</span>)}
        </div>
      </CardBody>
    </Card>
  )
}

/* ------------------------------------------------------------------ tables */
function Evaluations({ data }: { data: StatsData }) {
  const [open, setOpen] = useState<string | null>(null)
  return (
    <Card>
      <CardHeader title="Par évaluation" description={<>Fidélité (α de Cronbach) : 0,7 et plus, les questions mesurent la même chose de façon cohérente. Un grand écart entre versions peut signaler une version plus difficile.</>} />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[46rem] text-sm">
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr className="text-right">
              <th className="px-4 py-2 text-left font-medium">Évaluation</th><th className="px-2 py-2 font-medium">Copies</th>
              <th className="px-2 py-2 font-medium">Moyenne</th><th className="px-2 py-2 font-medium">Médiane</th><th className="px-2 py-2 font-medium">Écart type</th>
              <th className="px-2 py-2 font-medium">Réussite</th><th className="px-2 py-2 font-medium">α</th><th className="px-4 py-2 font-medium">Écart entre versions</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {data.evaluations.map((e) => (
              <Fragment key={e.id}>
                <tr className="text-right tabular-nums">
                  <td className="px-4 py-2 text-left">
                    <button className="flex items-center gap-1.5 text-left cursor-pointer" onClick={() => setOpen(open === e.id ? null : e.id)} aria-expanded={open === e.id} disabled={e.versions.length < 2}>
                      {e.versions.length > 1 ? (open === e.id ? <ChevronDown className="h-4 w-4 shrink-0" /> : <ChevronRight className="h-4 w-4 shrink-0" />) : <span className="w-4" />}
                      <span><span className="font-medium">{e.title}</span><span className="block text-xs text-muted-foreground">{e.course}</span></span>
                    </button>
                  </td>
                  <td className="px-2 py-2">{e.n}</td>
                  <td className={cn('px-2 py-2 font-medium', (e.mean ?? 0) < data.pass_pct && 'text-danger')}>{pct(e.mean)}</td>
                  <td className="px-2 py-2">{pct(e.median)}</td><td className="px-2 py-2">{fr(e.sd)}</td><td className="px-2 py-2">{pct(e.pass_rate)}</td>
                  <td className="px-2 py-2">{e.alpha === null ? '—' : <Badge tone={e.alpha >= 0.7 ? 'success' : e.alpha >= 0.5 ? 'warning' : 'danger'}>{fr(e.alpha, 2)}</Badge>}</td>
                  <td className="px-4 py-2">{e.version_spread === null ? '—' : e.version_spread >= 5
                    ? <Badge tone="warning"><AlertTriangle className="h-3 w-3" />{fr(e.version_spread)} pts</Badge> : `${fr(e.version_spread)} pts`}</td>
                </tr>
                {open === e.id && e.versions.map((v) => (
                  <tr key={`${e.id}-${v.version}`} className="bg-muted/30 text-right text-xs tabular-nums text-muted-foreground">
                    <td className="py-1.5 pl-14 pr-4 text-left">Version {v.version ?? '?'}</td><td className="px-2">{v.n}</td>
                    <td className="px-2 font-medium text-foreground">{pct(v.mean)}</td><td className="px-2">{pct(v.median)}</td><td className="px-2">{fr(v.sd)}</td><td className="px-2">{pct(v.pass_rate)}</td><td /><td />
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

const discTone = (d: number | null) => (d === null ? 'default' : d >= 0.3 ? 'success' : d >= 0.2 ? 'primary' : d >= 0 ? 'warning' : 'danger') as 'default' | 'success' | 'primary' | 'warning' | 'danger'
const discLabel = (d: number | null) => (d === null ? 'n/d' : d >= 0.3 ? 'Bonne' : d >= 0.2 ? 'Acceptable' : d >= 0 ? 'Faible' : 'À revoir')
const diffLabel = (m?: number) => (m === undefined ? '' : m >= 80 ? 'Facile' : m >= 50 ? 'Moyenne' : 'Difficile')

function Questions({ data }: { data: StatsData }) {
  const [sort, setSort] = useState<'hard' | 'easy' | 'disc'>('hard')
  const [open, setOpen] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  const qs = useMemo(() => {
    const q = [...data.questions]
    if (sort === 'easy') q.sort((a, b) => (b.mean ?? 0) - (a.mean ?? 0))
    else if (sort === 'disc') q.sort((a, b) => (a.discrimination ?? 9) - (b.discrimination ?? 9))
    return q
  }, [data.questions, sort])
  if (!qs.length) return null
  const shown = all ? qs : qs.slice(0, 15)
  return (
    <Card>
      <CardHeader title="Questions de la banque"
        description={<span className="inline-flex items-start gap-1.5"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />Réussite : moyenne obtenue à la question. Discrimination : corrélation entre la question et le reste de l'examen ; sous 0,2, la question distingue mal les étudiants forts des plus faibles.</span>}
        action={<Segmented value={sort} onChange={setSort} options={[{ value: 'hard', label: 'Plus difficiles' }, { value: 'easy', label: 'Plus faciles' }, { value: 'disc', label: 'À revoir' }]} aria-label="Trier les questions" />} />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[46rem] text-sm">
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr>
              <th className="px-4 py-2 text-left font-medium">Question</th><th className="px-2 py-2 text-left font-medium">Thème</th>
              <th className="w-48 px-2 py-2 text-left font-medium">Réussite</th><th className="px-2 py-2 text-right font-medium">Copies</th>
              <th className="px-4 py-2 text-left font-medium">Discrimination</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {shown.map((q) => (
              <Fragment key={q.question_id}>
                <tr>
                  <td className="px-4 py-2">
                    <button className="flex items-start gap-1.5 text-left cursor-pointer" onClick={() => setOpen(open === q.question_id ? null : q.question_id)} aria-expanded={open === q.question_id}>
                      {open === q.question_id ? <ChevronDown className="mt-0.5 h-4 w-4 shrink-0" /> : <ChevronRight className="mt-0.5 h-4 w-4 shrink-0" />}
                      <span className="min-w-0">
                        <span className="font-medium">{q.title}</span>
                        <span className="block text-xs text-muted-foreground">{q.type === 'conceptuel' ? 'Conceptuelle' : 'Développement'} · {q.used_in.length} évaluation{q.used_in.length > 1 ? 's' : ''}</span>
                      </span>
                    </button>
                  </td>
                  <td className="px-2 py-2 text-muted-foreground">{q.topic || '—'}</td>
                  <td className="px-2 py-2">
                    <div className="flex items-center gap-2">
                      <div className="relative h-2 flex-1 rounded-full bg-muted">
                        <div className="absolute inset-y-0 left-0 rounded-full bg-primary/85" style={{ width: `${q.mean ?? 0}%` }} />
                        <div className="absolute inset-y-[-3px] w-px bg-foreground/40" style={{ left: `${data.pass_pct}%` }} />
                      </div>
                      <span className={cn('w-14 whitespace-nowrap text-right tabular-nums', (q.mean ?? 0) < data.pass_pct && 'text-danger')}>{fr(q.mean)} %</span>
                    </div>
                    <div className="text-[11px] text-muted-foreground">{diffLabel(q.mean)}</div>
                  </td>
                  <td className="px-2 py-2 text-right tabular-nums">{q.n}</td>
                  <td className="px-4 py-2"><Badge tone={discTone(q.discrimination)}>{discLabel(q.discrimination)}{q.discrimination !== null && ` · ${fr(q.discrimination, 2)}`}</Badge></td>
                </tr>
                {open === q.question_id && (
                  <tr key={`${q.question_id}-d`} className="bg-muted/30">
                    <td colSpan={5} className="px-4 py-3 pl-10">
                      {q.parts.length ? (
                        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                          {q.parts.map((p) => (
                            <div key={p.key} className="flex items-center gap-2 text-xs">
                              <span className="w-24 shrink-0 truncate" title={p.label}><span className="font-medium">{p.key ? `${p.key})` : ''}</span> {p.label}</span>
                              <div className="relative h-1.5 flex-1 rounded-full bg-muted"><div className="absolute inset-y-0 left-0 rounded-full bg-primary/85" style={{ width: `${p.mean ?? 0}%` }} /></div>
                              <span className="w-14 whitespace-nowrap text-right tabular-nums">{fr(p.mean)} %</span>
                            </div>
                          ))}
                        </div>
                      ) : <p className="text-xs text-muted-foreground">Une seule réponse : pas de détail par partie.</p>}
                      <p className="mt-2 text-xs text-muted-foreground">Utilisée dans : {q.used_in.join(' · ')} · écart type {fr(q.sd)} · {q.question_id}</p>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {qs.length > 15 && <div className="border-t px-4 py-3"><button onClick={() => setAll(!all)} className="text-sm font-medium text-primary hover:underline cursor-pointer">{all ? 'Voir moins' : `Voir les ${qs.length} questions`}</button></div>}
    </Card>
  )
}

function AtRisk({ data }: { data: StatsData }) {
  const [all, setAll] = useState(false)
  if (!data.at_risk.length) return null
  const shown = all ? data.at_risk : data.at_risk.slice(0, 10)
  return (
    <Card>
      <CardHeader title="Étudiants à suivre" description={`Moyenne sous ${fr(data.pass_pct)} % aux évaluations d'un cours et d'une session.`} />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] text-sm">
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr><th className="px-4 py-2 text-left font-medium">Étudiant</th><th className="px-2 py-2 text-left font-medium">Cours</th><th className="px-2 py-2 text-left font-medium">Groupe</th>
              <th className="px-2 py-2 text-right font-medium">Moyenne</th><th className="px-4 py-2 text-left font-medium">Évaluations</th></tr>
          </thead>
          <tbody className="divide-y">
            {shown.map((s) => (
              <tr key={`${s.course}|${s.session}|${s.name}`}>
                <td className="px-4 py-2 font-medium">{s.name}<div className="text-xs font-normal text-muted-foreground">{s.teacher}</div></td>
                <td className="px-2 py-2 text-muted-foreground">{s.course} · {s.session}</td>
                <td className="px-2 py-2 text-muted-foreground">{s.group ? `Gr. ${s.group}` : '—'}</td>
                <td className="px-2 py-2 text-right font-medium tabular-nums text-danger">{pct(s.mean)}</td>
                <td className="px-4 py-2 text-xs text-muted-foreground">{s.evals.map((e) => `${e.title} : ${fr(e.pct)} %`).join(' · ')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.at_risk.length > 10 && <div className="border-t px-4 py-3"><button onClick={() => setAll(!all)} className="text-sm font-medium text-primary hover:underline cursor-pointer">{all ? 'Voir moins' : `Voir les ${data.at_risk.length}`}</button></div>}
    </Card>
  )
}
