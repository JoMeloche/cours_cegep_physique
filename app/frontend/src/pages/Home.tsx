import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { ArrowRight, BookOpenCheck, CalendarDays, FlaskConical, GraduationCap, Library as LibraryIcon, ListChecks, Plus, Sparkles, Users } from 'lucide-react'
import { PageHeader } from '@/App'
import { Button } from '@/components/ui/button'
import { Badge, Card } from '@/components/ui/card'
import { Select } from '@/components/ui/select'
import { NewTeamDialog } from '@/components/TeamDialogs'
import { libraryApi, type Course, type ExportItem, type LabSummary, type PlanSummary, type Team } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { useStoredState } from '@/lib/nav'
import { space, spaceHref } from '@/lib/space'
import { cn } from '@/lib/utils'

/** The steps of a semester, in the order a teacher usually does them. */
const steps = [
  { to: '/echeancier', icon: CalendarDays, title: 'Échéancier', text: 'Calendrier de la session, horaire de chaque groupe, séances datées.' },
  { to: '/plan-de-cours', icon: BookOpenCheck, title: 'Plan de cours', text: 'Compétence, évaluations et politiques, daté d’après l’échéancier.' },
  { to: '/labs', icon: FlaskConical, title: 'Laboratoires', text: 'Banque de labos LaTeX, travail à remettre propre à la session.' },
  { to: '/quiz', icon: ListChecks, title: 'Quiz', text: 'Quiz de préparation liés aux séances, pour Moodle.' },
  { to: '/examens', icon: Sparkles, title: 'Examens', text: 'Versions, solutionnaires, clé de correction, reprise.' },
  { to: '/echeancier', icon: GraduationCap, title: 'Cours Moodle', text: 'Tout le cours dans une sauvegarde Moodle (bouton Moodle de l’échéancier).' },
]

interface CourseStats { plans: PlanSummary[]; labs: number; quizzes: number | null; exports: ExportItem[] }
/** A course of one library: the teacher's own bank, or a team's. */
interface Entry { key: string; team: Team | null; course: Course; stats: CourseStats }

const SEASONS: Record<string, [name: string, order: number]> = { H: ['Hiver', 0], E: ['Été', 1], A: ['Automne', 2] }
const parse = (code: string) => /^([A-Z])(\d{2})$/.exec(code)
/** "A26" -> "Automne 2026 (A26)" */
function sessionLabel(code: string) {
  const m = parse(code)
  return m && SEASONS[m[1]] ? `${SEASONS[m[1]][0]} 20${m[2]} (${code})` : code
}
const sessionOrder = (code: string) => { const m = parse(code); return m ? Number(m[2]) * 10 + (SEASONS[m[1]]?.[1] ?? 0) : -1 }

async function loadLibrary(team: Team | null): Promise<Entry[]> {
  const lib = libraryApi(team?.id ?? 0)
  const [courses, plans, labs, exports] = await Promise.all([
    lib.courses(),
    lib.plans().catch(() => [] as PlanSummary[]),
    lib.labs().catch(() => [] as LabSummary[]),
    lib.exports().catch(() => [] as ExportItem[]),
  ])
  return courses.map((course) => ({
    key: `${team?.id ?? 0}/${course.code}`, team, course,
    stats: {
      plans: plans.filter((p) => p.course === course.code && !p.error),
      labs: labs.filter((l) => l.course === course.code).length,
      quizzes: null,
      exports: exports.filter((e) => e.course === course.code),
    },
  }))
}

export default function Home() {
  const { state: auth } = useAuth()
  const [entries, setEntries] = useState<Entry[] | null>(null)
  const [stored, setSession] = useStoredState('accueil-session', '')
  const [newTeam, setNewTeam] = useState(false)
  const teams = auth.teams

  useEffect(() => {
    let live = true
    Promise.all([null, ...(teams ?? [])].map((t) => loadLibrary(t).catch((e) => { toast.error((e as Error).message); return [] as Entry[] }))).then((all) => {
      if (!live) return
      // Courses with a schedule first (a team's before one's own), then those with questions, then the rest.
      const score = (e: Entry) => (e.stats.plans.length ? 4 : 0) + (e.team ? 2 : 0) + (e.course.topics.length ? 1 : 0)
      const list = all.flat().sort((a, b) => score(b) - score(a))
      setEntries(list)
      for (const e of list) {
        if (!e.stats.plans.length) continue
        libraryApi(e.team?.id ?? 0).quizzes(e.course.code).then((q) => {
          if (live) setEntries((old) => old && old.map((x) => (x.key === e.key ? { ...x, stats: { ...x.stats, quizzes: q.length } } : x)))
        }).catch(() => {})
      }
    })
    return () => { live = false }
  }, [teams])

  const sessions = [...new Set((entries ?? []).flatMap((e) => e.stats.plans.map((p) => p.session ?? '')))].filter(Boolean)
    .sort((a, b) => sessionOrder(b) - sessionOrder(a) || a.localeCompare(b))
  const session = sessions.includes(stored) ? stored : ''
  const shown = !entries || !session ? entries : entries.filter((e) => e.stats.plans.some((p) => p.session === session)).map((e) => ({
    ...e, stats: { ...e.stats, plans: e.stats.plans.filter((p) => p.session === session), exports: e.stats.exports.filter((x) => x.session === session) },
  }))
  const hidden = (entries?.length ?? 0) - (shown?.length ?? 0)
  const ownPlans = (entries ?? []).filter((e) => !e.team).flatMap((e) => e.stats.plans)

  return (
    <div>
      <PageHeader title="Mes cours"
        subtitle="Tout ce qu’il faut pour une session : échéancier, plan de cours, laboratoires, quiz, examens et cours Moodle."
        actions={<>
          {sessions.length > 0 && (
            <Select aria-label="Session affichée" className="w-52" value={session || '__all'} onChange={(v) => setSession(v === '__all' ? '' : v)}
              options={[{ value: '__all', label: 'Toutes les sessions' }, ...sessions.map((s) => ({ value: s, label: sessionLabel(s) }))]} />
          )}
          {teams && !space() && <Button variant="outline" onClick={() => setNewTeam(true)} disabled={!entries}><Users className="h-4 w-4" />Donner un cours à plusieurs</Button>}
        </>} />
      {teams && <NewTeamDialog plans={ownPlans} open={newTeam} onOpenChange={setNewTeam} />}
      <div className="mx-auto max-w-6xl space-y-8 p-4 sm:p-6 lg:p-8">
        <section aria-labelledby="steps-title">
          <h2 id="steps-title" className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted-foreground">Préparer une session</h2>
          <ol className="grid grid-cols-2 gap-3 lg:grid-cols-3">
            {steps.map(({ to, icon: Icon, title, text }, i) => (
              <li key={title}>
                <Link to={to} className="group flex h-full items-start gap-3 rounded-xl border bg-card p-3 sm:p-4 shadow-sm transition-colors hover:border-primary/40 hover:bg-accent/40">
                  <span className="hidden h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent text-primary sm:grid"><Icon className="h-4 w-4" aria-hidden /></span>
                  <span className="min-w-0">
                    <span className="flex items-center gap-2 font-medium"><span className="text-xs text-muted-foreground">{i + 1}</span>{title}</span>
                    <span className="mt-0.5 hidden text-sm text-muted-foreground sm:block">{text}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="courses-title">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h2 id="courses-title" className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">Cours</h2>
            <Link to="/settings?section=etablissement" className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"><Plus className="h-4 w-4" />Ajouter un cours</Link>
          </div>
          {!shown ? <div className="h-40 animate-pulse rounded-xl bg-muted" /> : <>
            <div className="grid gap-4 md:grid-cols-2">
              {shown.map((e) => <CourseCard key={e.key} entry={e} me={auth.user?.name} />)}
            </div>
            {hidden > 0 && (
              <p className="mt-4 text-sm text-muted-foreground">
                {hidden} cours sans échéancier pour la session {session}. <button className="font-medium text-primary hover:underline cursor-pointer" onClick={() => setSession('')}>Afficher toutes les sessions</button>
              </p>
            )}
          </>}
        </section>
      </div>
    </div>
  )
}

/** A link to a page of the entry's library; another library than this tab's loads the page again. */
function LibraryLink({ team, to, ...rest }: { team: number; to: string; className?: string; title?: string; children: React.ReactNode }) {
  return team === space() ? <Link to={to} {...rest} /> : <a href={spaceHref(team, to)} {...rest} />
}

function CourseCard({ entry: { course: c, stats: s, team }, me }: { entry: Entry; me?: string }) {
  const q = `?course=${encodeURIComponent(c.code)}`
  const lib = team?.id ?? 0
  const nQuestions = c.topics.reduce((a, t) => a + t.n_dev + t.n_concept, 0)
  const plan = s.plans[0]
  const planLabel = plan ? (plan.title || plan.name) + (s.plans.length > 1 ? ` (+${s.plans.length - 1})` : '') : null
  const planLink = plan ? `/echeancier${q}&plan=${encodeURIComponent(plan.name)}` : `/echeancier${q}`
  const groups = s.plans.flatMap((p) => (p.groups ?? []).map((code, i) => ({ code, teacher: p.teachers?.[i] ?? '' }))).filter((g) => g.code)
  const same = (a: string, b: string) => a.trim().toLocaleLowerCase('fr') === b.trim().toLocaleLowerCase('fr')
  const mine = me ? groups.filter((g) => same(g.teacher, me)).map((g) => g.code) : []
  const rows: { to: string; icon: typeof CalendarDays; label: string; value: React.ReactNode; empty?: boolean }[] = [
    { to: planLink, icon: CalendarDays, label: 'Échéancier', value: planLabel ?? 'À créer', empty: !plan },
    ...(groups.length > 1 ? [{ to: planLink, icon: Users, label: 'Groupes', value: `${groups.length} groupes${mine.length ? ` · les vôtres : ${mine.join(', ')}` : ''}` }] : []),
    { to: `/plan-de-cours${q}`, icon: BookOpenCheck, label: 'Plan de cours', value: 'Ouvrir' },
    { to: `/labs${q}`, icon: FlaskConical, label: 'Laboratoires', value: s.labs ? `${s.labs} labo${s.labs > 1 ? 's' : ''}` : 'Aucun', empty: !s.labs },
    { to: `/quiz${q}`, icon: ListChecks, label: 'Quiz', value: s.quizzes != null ? `${s.quizzes} quiz` : plan ? '…' : 'Après l’échéancier', empty: !s.quizzes },
    { to: `/examens${q}`, icon: Sparkles, label: 'Examens', value: !c.exams.length ? 'Aucun' : `${c.exams.length} examen${c.exams.length > 1 ? 's' : ''} prévu${c.exams.length > 1 ? 's' : ''}${s.exports.length ? ` · ${s.exports.length} produit${s.exports.length > 1 ? 's' : ''}` : ''}`, empty: !c.exams.length },
    { to: `/library${q}`, icon: LibraryIcon, label: 'Banque de questions', value: `${nQuestions} question${nQuestions > 1 ? 's' : ''}`, empty: !nQuestions },
  ]
  return (
    <Card className="flex min-w-0 flex-col">
      <div className="flex items-start justify-between gap-3 border-b px-4 py-4 sm:px-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold">{c.print_code || c.code}</h3>
            {c.print_code && c.print_code !== c.code && <Badge>{c.code}</Badge>}
            {plan?.calendar && <Badge tone="primary">{plan.session || plan.calendar}</Badge>}
            {team && <Badge tone="success" title={team.members.map((m) => m.name).join(', ')}><Users className="h-3 w-3" aria-hidden />{team.members.length} enseignant{team.members.length > 1 ? 's' : ''}</Badge>}
          </div>
          <p className="mt-0.5 truncate text-sm text-muted-foreground">{[c.title, c.full_title].filter(Boolean).join(' · ')}</p>
          {team && <p className="mt-0.5 truncate text-xs text-muted-foreground">Équipe « {team.name} »{team.last_edit ? ` · modifié par ${team.last_edit.by} le ${new Date(team.last_edit.at).toLocaleString('fr-CA', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}` : ''}</p>}
        </div>
        <LibraryLink team={lib} to={planLink} className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-primary hover:underline">
          {plan ? 'Ouvrir' : 'Commencer'}<ArrowRight className="h-4 w-4" aria-hidden />
        </LibraryLink>
      </div>
      <ul className="divide-y">
        {rows.map(({ to, icon: Icon, label, value, empty }) => (
          <li key={label}>
            <LibraryLink team={lib} to={to} className="flex items-center gap-3 px-4 py-2.5 text-sm hover:bg-muted/60 sm:px-5">
              <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="shrink-0">{label}</span>
              <span className={cn('min-w-0 flex-1 truncate text-right', empty ? 'text-muted-foreground' : 'font-medium')}>{value}</span>
            </LibraryLink>
          </li>
        ))}
      </ul>
    </Card>
  )
}
