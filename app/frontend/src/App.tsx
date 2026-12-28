import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { Backpack, BarChart3, Bot, BookOpenCheck, Clapperboard, ClipboardList, CalendarDays, Dumbbell, FileText, FileUp, FlaskConical, GraduationCap, Inbox, Home as HomeIcon, ListChecks, Library as LibraryIcon, LogOut, Menu, Moon, NotebookPen, PlusCircle, Settings as SettingsIcon, Sun, Sparkles, Trash2, Users, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { cn } from '@/lib/utils'
import { api } from '@/lib/api'
import Generate from '@/pages/Generate'
import Home from '@/pages/Home'
import Library from '@/pages/Library'
import QuestionEditor from '@/pages/QuestionEditor'
import Settings from '@/pages/Settings'
import Exports from '@/pages/Exports'
import Setup from '@/pages/Setup'
import Admin from '@/pages/Admin'
import Planner from '@/pages/Planner'
import Labs from '@/pages/Labs'
import Quizzes from '@/pages/Quizzes'
import CourseOutline from '@/pages/CourseOutline'
import OutlineTemplates from '@/pages/OutlineTemplates'
import Correction from '@/pages/Correction'
import Remises from '@/pages/Remises'
import Results from '@/pages/Results'
import Stats from '@/pages/Stats'
import Importer from '@/pages/Importer'
import Simulations from '@/pages/Simulations'
import Trash from '@/pages/Trash'
import Students from '@/pages/Students'
import { correction } from '@/lib/correction'
import { useAuth } from '@/lib/auth'
import { setDarkMode, useBranding } from '@/lib/theme'
import UpdateBanner from '@/components/UpdateBanner'
import { RecorderBar } from '@/components/VoiceComment'
import { lastPage, rememberPage } from '@/lib/nav'
import { openSpace, space } from '@/lib/space'
import { Select } from '@/components/ui/select'

type NavItem = { to: string; label: string; icon: typeof HomeIcon; end?: boolean; also?: string[]; ai?: boolean; accounts?: boolean }
type Section = NavItem & { tabs?: NavItem[] }
/** Few entries, each with its tabs: plan the semester, create material from the bank, evaluate, keep the bank. */
export const sections: Section[] = [
  { to: '/', label: 'Mes cours', icon: HomeIcon, end: true },
  { to: '/echeancier', label: 'Planifier', icon: CalendarDays, tabs: [
    { to: '/echeancier', label: 'Échéancier', icon: CalendarDays },
    { to: '/plan-de-cours', label: 'Plan de cours', icon: BookOpenCheck },
  ] },
  { to: '/examens', label: 'Créer du matériel', icon: Sparkles, tabs: [
    { to: '/examens', label: 'Examen', icon: Sparkles },
    { to: '/quiz', label: 'Quiz', icon: ListChecks },
    { to: '/labs', label: 'Labo', icon: FlaskConical },
    { to: '/devoirs', label: 'Devoir', icon: NotebookPen },
    { to: '/simulations', label: 'Simulation', icon: Clapperboard },
    { to: '/exercices', label: 'Exercices', icon: Dumbbell },
    { to: '/importer', label: 'Importer', icon: FileUp },
  ] },
  { to: '/exports', label: 'Évaluer', icon: ClipboardList, tabs: [
    { to: '/exports', label: 'Documents produits', icon: FileText },
    { to: '/travaux', label: 'Travaux à remettre', icon: Inbox, accounts: true },
    { to: '/correction', label: 'Correction assistée', icon: Bot, ai: true },
    { to: '/resultats', label: 'Notes', icon: ClipboardList },
    { to: '/statistiques', label: 'Statistiques', icon: BarChart3 },
  ] },
  { to: '/library', label: 'Banque de questions', icon: LibraryIcon, tabs: [
    { to: '/library', label: 'Questions', icon: LibraryIcon },
    { to: '/question/new', label: 'Nouvelle question', icon: PlusCircle, also: ['/question/edit'] },
  ] },
]
const allTabs: NavItem[] = sections.flatMap((s) => s.tabs ?? [s])
const nav: NavItem[] = [...allTabs, { to: '/corbeille', label: 'Corbeille', icon: Trash2 }, { to: '/settings', label: 'Paramètres', icon: SettingsIcon }]
const matches = (n: NavItem, path: string) => (n.end ? path === n.to : [n.to, ...(n.also ?? [])].some((p) => path === p || path.startsWith(p + '/')))
const sectionOf = (path: string) => sections.find((s) => (s.tabs ?? [s]).some((t) => matches(t, path)))
/** A menu entry or a tab leads back to the last page seen there (with its course and filters), not to its first page. */
const sectionKey = (s: Section) => 'section:' + s.to
const tabKey = (t: NavItem) => 'tab:' + t.to
const linkClass = ({ isActive }: { isActive: boolean }) => cn('flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
  isActive ? 'bg-accent text-primary' : 'text-muted-foreground hover:bg-muted hover:text-foreground')

export default function App() {
  const { state: auth, logout } = useAuth()
  const isAdmin = auth.user?.role === 'admin'
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const [latexOk, setLatexOk] = useState<boolean | null>(null)
  const [needsSetup, setNeedsSetup] = useState<boolean | null>(null)
  const [version, setVersion] = useState('')
  const [desktop, setDesktop] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [aiOn, setAiOn] = useState(false)
  const location = useLocation()
  useEffect(() => { setMenuOpen(false) }, [location.pathname])
  const here = location.pathname + location.search
  useEffect(() => {
    const sec = sectionOf(location.pathname)
    if (!sec?.tabs) return
    // The tab keeps only its own page (« Nouvelle question » never reopens a question being edited).
    const tab = sec.tabs.find((t) => location.pathname === t.to || location.pathname.startsWith(t.to + '/'))
    rememberPage([sectionKey(sec), ...(tab ? [tabKey(tab)] : [])], here)
  }, [here]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!menuOpen) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenuOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [menuOpen])
  useEffect(() => {
    const page = nav.find((n) => matches(n, location.pathname))?.label
      ?? (location.pathname.startsWith('/question/edit') ? 'Modifier une question' : location.pathname === '/admin' ? 'Utilisateurs' : location.pathname === '/etudiants' ? 'Étudiants' : '')
    document.title = page ? `${page} · CourseGen` : 'CourseGen'
  }, [location.pathname])
  const branding = useBranding()
  function toggleDark() { setDarkMode(!dark); setDark(!dark) }
  useEffect(() => { api.health().then((h) => { setLatexOk(!!h.latex); setVersion(h.version); setDesktop(!!h.desktop) }).catch(() => setLatexOk(false)) }, [])
  useEffect(() => { api.config().then((c) => setNeedsSetup(!c.setup_done)).catch(() => setNeedsSetup(false)) }, [])
  useEffect(() => {
    const check = () => correction.status(false).then((s) => setAiOn(s.enabled)).catch(() => setAiOn(false))
    check()
    window.addEventListener('examgen:config-saved', check)
    return () => window.removeEventListener('examgen:config-saved', check)
  }, [])

  if (needsSetup === null) return null
  if (needsSetup) return <Setup onDone={() => setNeedsSetup(false)} />

  const sidebar = (
    <>
      <div className="mb-8 flex items-center gap-2.5 px-2">
        {branding?.logo
          ? <img src={branding.logo} alt={branding.school || 'Logo'} className="h-9 w-9 shrink-0 rounded-lg object-contain" />
          : <div className="grid h-9 w-9 place-items-center rounded-xl bg-primary text-primary-foreground shadow-sm"><GraduationCap className="h-5 w-5" /></div>}
        <div className="min-w-0 leading-tight">
          <div className="font-semibold">CourseGen</div>
          <div className="truncate text-xs text-muted-foreground">{branding?.school || 'vos cours, de A à Z'}</div>
        </div>
      </div>
      {!!auth.teams?.length && (
        <div className="mb-5 px-1">
          <Select aria-label="Espace de travail" value={String(space())} onChange={(v) => openSpace(Number(v), '/')}
            className={cn('h-auto min-h-9 py-1.5', !!space() && 'border-primary/50 bg-accent text-primary')}
            options={[{ value: '0', label: 'Mes cours personnels' }, ...auth.teams.map((t) => ({ value: String(t.id), label: `Équipe : ${t.name}` }))]} />
        </div>
      )}
      <nav className="flex flex-col gap-4" aria-label="Navigation principale">
        <div className="flex flex-col gap-1">
          {sections.map((sec) => {
            const Icon = sec.icon
            const active = sectionOf(location.pathname) === sec
            const to = !sec.tabs ? sec.to : active ? here : lastPage(sectionKey(sec), sec.to)
            return (
              <NavLink key={sec.label} to={to} end={sec.end} className={() => linkClass({ isActive: active })}>
                <Icon className="h-4 w-4" aria-hidden />{sec.label}
              </NavLink>
            )
          })}
        </div>
        <div className="flex flex-col gap-1 border-t pt-3">
        {auth.user && (
          <NavLink to="/etudiants" className={linkClass}>
            <Backpack className="h-4 w-4" aria-hidden />Étudiants
            {!!auth.student_requests && <span className="ml-auto rounded-full bg-primary px-1.5 py-0.5 text-[10px] font-semibold leading-none text-primary-foreground" aria-label={`${auth.student_requests} étudiant(s) en attente`}>{auth.student_requests}</span>}
          </NavLink>
        )}
        <NavLink to="/corbeille" className={linkClass}><Trash2 className="h-4 w-4" aria-hidden />Corbeille</NavLink>
        <NavLink to="/settings" className={linkClass}><SettingsIcon className="h-4 w-4" aria-hidden />Paramètres</NavLink>
        {isAdmin && (
          <NavLink to="/admin" className={linkClass}>
            <Users className="h-4 w-4" aria-hidden />Utilisateurs
            {!!auth.pending && <span className="ml-auto rounded-full bg-primary px-1.5 py-0.5 text-[10px] font-semibold leading-none text-primary-foreground" aria-label={`${auth.pending} demande(s) en attente`}>{auth.pending}</span>}
          </NavLink>
        )}
        </div>
      </nav>
      <div className="mt-auto space-y-3 px-2 pt-6">
        {latexOk === false && (
          <NavLink to="/settings" className="block rounded-lg bg-warning/10 p-2.5 text-xs text-warning hover:bg-warning/15">LaTeX introuvable : les PDF ne peuvent pas être produits. Voir Paramètres.</NavLink>
        )}
        <button onClick={toggleDark} className="flex w-full items-center gap-2 rounded-lg px-1 py-1 text-sm text-muted-foreground hover:text-foreground cursor-pointer">
          {dark ? <Sun className="h-4 w-4" aria-hidden /> : <Moon className="h-4 w-4" aria-hidden />} {dark ? 'Mode clair' : 'Mode sombre'}
        </button>
        {auth.user && (
          <div className="flex items-center gap-2 border-t pt-3">
            <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-accent text-xs font-semibold text-primary" aria-hidden>
              {auth.user.name.split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('')}
            </div>
            <div className="min-w-0 flex-1 leading-tight">
              <div className="truncate text-sm font-medium">{auth.user.name}</div>
              <div className="truncate text-xs text-muted-foreground">{auth.user.email}</div>
            </div>
            <button onClick={logout} title="Se déconnecter" aria-label="Se déconnecter" className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer">
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        )}
        {version && <div className="text-[11px] text-muted-foreground/70">Version {version}</div>}
      </div>
    </>
  )

  return (
    <div className="flex h-full flex-col lg:flex-row">
      <aside className="hidden w-60 shrink-0 flex-col overflow-y-auto border-r bg-card/60 px-3 py-5 backdrop-blur lg:flex">{sidebar}</aside>
      {/* Phones and tablets: a top bar and a slide-in menu instead of the sidebar. */}
      <header className="flex shrink-0 items-center gap-3 border-b bg-card/80 px-4 py-2.5 backdrop-blur lg:hidden">
        <button onClick={() => setMenuOpen(true)} aria-label="Ouvrir le menu" aria-expanded={menuOpen}
          className="-ml-1.5 rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer">
          <Menu className="h-5 w-5" />
        </button>
        {branding?.logo ? <img src={branding.logo} alt="" className="h-7 w-7 rounded-md object-contain" /> : <div className="grid h-7 w-7 place-items-center rounded-lg bg-primary text-primary-foreground"><GraduationCap className="h-4 w-4" /></div>}
        <span className="font-semibold">CourseGen</span>
        {!!auth.pending && isAdmin && <NavLink to="/admin" className="ml-auto rounded-full bg-primary px-2 py-0.5 text-xs font-semibold text-primary-foreground">{auth.pending} en attente</NavLink>}
      </header>
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-black/40" onClick={() => setMenuOpen(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col overflow-y-auto border-r bg-card px-3 py-5 shadow-xl">
            <button onClick={() => setMenuOpen(false)} aria-label="Fermer le menu"
              className="absolute right-3 top-4 rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer">
              <X className="h-5 w-5" />
            </button>
            {sidebar}
          </aside>
        </div>
      )}
      <main className="min-h-0 min-w-0 flex-1 overflow-auto">
        <SectionTabs path={location.pathname} aiOn={aiOn} accounts={!!auth.user} />
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/examens" element={<Generate key="examen" />} />
          <Route path="/simulations" element={<Simulations />} />
          <Route path="/devoirs" element={<Generate key="devoir" material="devoir" />} />
          <Route path="/exercices" element={<Generate key="exercices" material="exercices" />} />
          <Route path="/importer" element={<Importer />} />
          <Route path="/library" element={<Library />} />
          <Route path="/question/new" element={<QuestionEditor />} />
          <Route path="/question/edit/*" element={<QuestionEditor />} />
          <Route path="/echeancier" element={<Planner />} />
          <Route path="/labs" element={<Labs />} />
          <Route path="/quiz" element={<Quizzes />} />
          <Route path="/plan-de-cours" element={<CourseOutline />} />
          <Route path="/plan-de-cours/modeles" element={<OutlineTemplates />} />
          <Route path="/exports" element={<Exports />} />
          {auth.user && <Route path="/travaux" element={<Remises />} />}
          <Route path="/correction" element={<Correction />} />
          <Route path="/correction/:id" element={<Correction />} />
          <Route path="/resultats" element={<Results />} />
          <Route path="/resultats/:id" element={<Results />} />
          <Route path="/statistiques" element={<Stats />} />
          <Route path="/corbeille" element={<Trash />} />
          <Route path="/settings" element={<Settings />} />
          {auth.user && <Route path="/etudiants" element={<Students />} />}
          {isAdmin && <Route path="/admin" element={<Admin />} />}
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      {/* On a shared server only the admin can update it, so only the admin hears about new versions. */}
      <RecorderBar />
      {version && (!auth.user || isAdmin) && <UpdateBanner desktop={desktop} />}
    </div>
  )
}

/** The tabs of the current section (Créer du matériel › Examen, Quiz, Labo…), above the page. */
function SectionTabs({ path, aiOn, accounts }: { path: string; aiOn: boolean; accounts: boolean }) {
  const sec = sectionOf(path)
  const tabs = (sec?.tabs ?? []).filter((t) => (!t.ai || aiOn || path.startsWith(t.to)) && (!t.accounts || accounts))
  if (tabs.length < 2) return null
  return (
    <nav aria-label={sec!.label} className="flex gap-1 overflow-x-auto border-b bg-card/60 px-4 pt-2 sm:px-6 lg:px-8">
      {tabs.map((t) => {
        const on = matches(t, path)
        const Icon = t.icon
        return (
          <Link key={t.to} to={on ? t.to : lastPage(tabKey(t), t.to)} aria-current={on ? 'page' : undefined}
            className={cn('-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium transition-colors',
              on ? 'border-primary text-primary' : 'border-transparent text-muted-foreground hover:text-foreground')}>
            <Icon className="h-3.5 w-3.5" aria-hidden />{t.label}
          </Link>
        )
      })}
    </nav>
  )
}

function NotFound() {
  return (
    <div className="grid min-h-[60vh] place-items-center p-8 text-center">
      <div>
        <h1 className="text-xl font-semibold">Page introuvable</h1>
        <p className="mt-2 text-sm text-muted-foreground">Cette adresse ne correspond à aucun écran.</p>
        <Link to="/" className="mt-4 inline-block text-sm font-medium text-primary hover:underline">Retour à Mes cours</Link>
      </div>
    </div>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="sticky top-0 z-10 flex flex-wrap items-end justify-between gap-x-4 gap-y-3 border-b bg-background/80 px-4 py-4 backdrop-blur sm:px-6 lg:px-8 lg:py-5">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}
