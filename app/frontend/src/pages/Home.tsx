import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { ArrowRight, BookOpenCheck, CalendarDays, FlaskConical, GraduationCap, Library as LibraryIcon, ListChecks, Plus, Sparkles } from 'lucide-react'
import { PageHeader } from '@/App'
import { Badge, Card } from '@/components/ui/card'
import { api, type Course, type ExportItem, type LabSummary, type PlanSummary } from '@/lib/api'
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

interface CourseStats { plans: PlanSummary[]; labs: number; quizzes: number | null; exports: number }

export default function Home() {
  const [courses, setCourses] = useState<Course[] | null>(null)
  const [stats, setStats] = useState<Record<string, CourseStats>>({})

  useEffect(() => {
    Promise.all([
      api.courses(),
      api.plans().catch(() => [] as PlanSummary[]),
      api.labs().then((r) => r.items).catch(() => [] as LabSummary[]),
      api.exports().catch(() => [] as ExportItem[]),
    ]).then(([cs, plans, labs, exports]) => {
      const s: Record<string, CourseStats> = {}
      for (const c of cs) {
        s[c.code] = {
          plans: plans.filter((p) => p.course === c.code && !p.error),
          labs: labs.filter((l) => l.course === c.code).length,
          quizzes: null,
          exports: exports.filter((e) => e.course === c.code).length,
        }
      }
      setStats(s)
      // Courses with a schedule first, then those with questions, then the rest.
      const score = (c: Course) => (s[c.code].plans.length ? 2 : 0) + (c.topics.length ? 1 : 0)
      setCourses([...cs].sort((a, b) => score(b) - score(a)))
      for (const c of cs) {
        if (!s[c.code].plans.length) continue
        api.quizzes(c.code).then((q) => setStats((old) => ({ ...old, [c.code]: { ...old[c.code], quizzes: q.length } }))).catch(() => {})
      }
    }).catch((e) => toast.error(e.message))
  }, [])

  return (
    <div>
      <PageHeader title="Mes cours"
        subtitle="Tout ce qu’il faut pour une session : échéancier, plan de cours, laboratoires, quiz, examens et cours Moodle." />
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
          {!courses ? <div className="h-40 animate-pulse rounded-xl bg-muted" /> : (
            <div className="grid gap-4 md:grid-cols-2">
              {courses.map((c) => <CourseCard key={c.code} course={c} stats={stats[c.code]} />)}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

function CourseCard({ course: c, stats: s }: { course: Course; stats?: CourseStats }) {
  const q = `?course=${encodeURIComponent(c.code)}`
  const nQuestions = c.topics.reduce((a, t) => a + t.n_dev + t.n_concept, 0)
  const plan = s?.plans[0]
  const planLabel = plan ? (plan.title || plan.name) + (s!.plans.length > 1 ? ` (+${s!.plans.length - 1})` : '') : null
  const rows: { to: string; icon: typeof CalendarDays; label: string; value: React.ReactNode; empty?: boolean }[] = [
    { to: `/echeancier${q}`, icon: CalendarDays, label: 'Échéancier', value: planLabel ?? 'À créer', empty: !plan },
    { to: `/plan-de-cours${q}`, icon: BookOpenCheck, label: 'Plan de cours', value: 'Ouvrir' },
    { to: `/labs${q}`, icon: FlaskConical, label: 'Laboratoires', value: s ? (s.labs ? `${s.labs} labo${s.labs > 1 ? 's' : ''}` : 'Aucun') : '…', empty: !!s && !s.labs },
    { to: `/quiz${q}`, icon: ListChecks, label: 'Quiz', value: s?.quizzes != null ? `${s.quizzes} quiz` : plan ? '…' : 'Après l’échéancier', empty: !s?.quizzes },
    { to: `/examens${q}`, icon: Sparkles, label: 'Examens', value: !c.exams.length ? 'Aucun' : `${c.exams.length} examen${c.exams.length > 1 ? 's' : ''} prévu${c.exams.length > 1 ? 's' : ''}${s?.exports ? ` · ${s.exports} produit${s.exports > 1 ? 's' : ''}` : ''}`, empty: !c.exams.length },
    { to: `/library${q}`, icon: LibraryIcon, label: 'Banque de questions', value: `${nQuestions} question${nQuestions > 1 ? 's' : ''}`, empty: !nQuestions },
  ]
  return (
    <Card className="flex min-w-0 flex-col">
      <div className="flex items-start justify-between gap-3 border-b px-4 py-4 sm:px-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold">{c.print_code || c.code}</h3>
            {c.print_code && c.print_code !== c.code && <Badge>{c.code}</Badge>}
            {plan?.calendar && <Badge tone="primary">{plan.calendar}</Badge>}
          </div>
          <p className="mt-0.5 truncate text-sm text-muted-foreground">{[c.title, c.full_title].filter(Boolean).join(' · ')}</p>
        </div>
        <Link to={`/echeancier${q}`} className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-primary hover:underline">
          {plan ? 'Ouvrir' : 'Commencer'}<ArrowRight className="h-4 w-4" aria-hidden />
        </Link>
      </div>
      <ul className="divide-y">
        {rows.map(({ to, icon: Icon, label, value, empty }) => (
          <li key={label}>
            <Link to={to} className="flex items-center gap-3 px-4 py-2.5 text-sm hover:bg-muted/60 sm:px-5">
              <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="shrink-0">{label}</span>
              <span className={cn('min-w-0 flex-1 truncate text-right', empty ? 'text-muted-foreground' : 'font-medium')}>{value}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}
