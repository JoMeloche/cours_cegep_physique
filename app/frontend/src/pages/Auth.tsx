import { useEffect, useState } from 'react'
import { ArrowLeft, Backpack, CheckCircle2, ChevronRight, Eye, EyeOff, GraduationCap, KeyRound, Loader2, LogIn, ShieldCheck, UserPlus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardBody } from '@/components/ui/card'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { Segmented } from '@/components/ui/switch'
import { authApi } from '@/lib/api'
import { cn } from '@/lib/utils'
import { signupTeachers, type TeacherName } from '@/lib/students'
import { useBranding } from '@/lib/theme'

type Mode = 'login' | 'signup'
type Who = 'teacher' | 'student'

export function PasswordInput(props: React.InputHTMLAttributes<HTMLInputElement>) {
  const [show, setShow] = useState(false)
  return (
    <div className="relative">
      <Input {...props} type={show ? 'text' : 'password'} className="pr-9" />
      <button type="button" tabIndex={-1} onClick={() => setShow(!show)} aria-label={show ? 'Masquer' : 'Afficher'}
        className="absolute right-2 top-2 text-muted-foreground hover:text-foreground cursor-pointer">
        {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
  )
}

export function passwordHint(pw: string): { ok: boolean; text: string } {
  if (!pw) return { ok: false, text: 'Au moins 10 caractères. Une courte phrase est idéale.' }
  if (pw.length < 10) return { ok: false, text: `Encore ${10 - pw.length} caractère${10 - pw.length > 1 ? 's' : ''}.` }
  return { ok: true, text: 'Longueur suffisante.' }
}

function Shell({ children }: { children: React.ReactNode }) {
  const b = useBranding()
  return (
    <div className="grid min-h-full lg:grid-cols-[1.05fr_1fr]">
      <div className="relative hidden overflow-hidden bg-primary p-12 text-primary-foreground lg:flex lg:flex-col">
        <div className="absolute -right-24 -top-24 h-96 w-96 rounded-full bg-white/10 blur-2xl" />
        <div className="absolute -bottom-32 -left-16 h-96 w-96 rounded-full bg-black/10 blur-2xl" />
        <div className="relative flex items-center gap-3">
          {b?.logo ? <img src={b.logo} alt="" className="h-10 w-10 rounded-xl bg-white/90 object-contain p-1" />
            : <div className="grid h-10 w-10 place-items-center rounded-xl bg-white/15"><GraduationCap className="h-5 w-5" /></div>}
          <div className="leading-tight"><div className="text-lg font-semibold">CourseGen</div>{b?.school && <div className="text-sm opacity-80">{b.school}</div>}</div>
        </div>
        <div className="relative mt-auto max-w-md space-y-5">
          <h2 className="text-3xl font-semibold leading-tight">Toute la session d'un cours, au même endroit.</h2>
          <p className="text-sm leading-relaxed opacity-90">{b?.description}</p>
          <ul className="space-y-3 text-sm opacity-90">
            {['Examens, devoirs et exercices tirés de votre banque de questions LaTeX',
              'Échéancier daté, plan de cours, laboratoires et quiz Moodle liés entre eux',
              'Votre banque, la banque intégrée et celle de vos collègues'].map((t) => (
              <li key={t} className="flex gap-2"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />{t}</li>
            ))}
          </ul>
        </div>
      </div>
      <div className="grid place-items-center p-6 sm:p-10">
        <div className="w-full max-w-md">{children}</div>
      </div>
    </div>
  )
}

function WhoCard({ icon: Icon, title, text, onClick }: { icon: typeof GraduationCap; title: string; text: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick}
      className="group flex flex-col items-start gap-3 rounded-xl border-2 bg-card p-5 text-left transition-colors hover:border-primary hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring cursor-pointer">
      <span className="grid h-11 w-11 place-items-center rounded-xl bg-accent text-primary group-hover:bg-card"><Icon className="h-6 w-6" aria-hidden /></span>
      <span><span className="flex items-center gap-1 text-lg font-semibold">{title}<ChevronRight className="h-4 w-4 text-muted-foreground" aria-hidden /></span>
        <span className="mt-1 block text-sm text-muted-foreground">{text}</span></span>
    </button>
  )
}

export function SignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const branding = useBranding()
  const [mode, setMode] = useState<Mode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [who, setWho] = useState<Who | null>(null)   // sign-up: asked first
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [da, setDa] = useState('')
  const [teacher, setTeacher] = useState('')
  const [teachers, setTeachers] = useState<TeacherName[] | null>(null)
  const [name, setName] = useState('')
  const [reason, setReason] = useState('')
  const [website, setWebsite] = useState('')  // honeypot, hidden from people
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [sent, setSent] = useState('')

  const student = mode === 'signup' && who === 'student'
  useEffect(() => {
    if (student && !teachers) signupTeachers().then(setTeachers).catch((err) => setError((err as Error).message))
  }, [student, teachers])

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true); setError('')
    try {
      if (mode === 'login') {
        await authApi.login(email, password)
        onSignedIn()
      } else if (student) {
        const r = await authApi.signupStudent({ first_name: firstName, last_name: lastName, da, teacher_id: Number(teacher), email, password, website })
        setSent(r.message); setPassword('')
      } else {
        const r = await authApi.signup({ name, email, password, reason, website })
        setSent(r.message); setPassword('')
      }
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  const hint = passwordHint(password)
  const reasonOk = reason.trim().length >= 15
  const daOk = /^\d{5,10}$/.test(da.replace(/[\s-]/g, ''))
  const canSubmit = mode === 'login' ? email && password : student ? firstName.trim() && lastName.trim() && daOk && teacher && email && hint.ok : name.trim().length >= 2 && email && hint.ok && reasonOk

  return (
    <Shell>
      <div className="mb-8 space-y-3 lg:hidden">
        <div className="flex items-center gap-3">
          {branding?.logo ? <img src={branding.logo} alt="" className="h-10 w-10 rounded-xl object-contain" />
            : <div className="grid h-10 w-10 place-items-center rounded-xl bg-primary text-primary-foreground"><GraduationCap className="h-5 w-5" /></div>}
          <div className="leading-tight"><div className="text-lg font-semibold">CourseGen</div>{branding?.school && <div className="text-sm text-muted-foreground">{branding.school}</div>}</div>
        </div>
        <p className="text-sm text-muted-foreground">{branding?.description}</p>
      </div>
      <h1 className="text-2xl font-semibold tracking-tight">{mode === 'login' ? 'Connexion' : !who ? 'Créer un compte' : student ? 'Compte étudiant' : 'Compte enseignant'}</h1>
      <p className="mt-1 mb-6 text-sm text-muted-foreground">
        {mode === 'login' ? 'Bon retour ! Entrez vos identifiants.' : !who ? 'Êtes-vous enseignant ou étudiant ?'
          : student ? 'Pour consulter vos notes, vos copies corrigées et votre horaire. Votre enseignant doit accepter votre demande.' : 'Chaque demande est examinée par un administrateur avant l\'activation du compte.'}
      </p>
      <Segmented value={mode} onChange={(m) => { setMode(m); setWho(null); setError(''); setSent('') }}
        options={[{ value: 'login', label: 'Se connecter' }, { value: 'signup', label: 'Créer un compte' }]} />
      {sent ? (
        <Card className="mt-6"><CardBody className="flex gap-3">
          <CheckCircle2 className="h-5 w-5 shrink-0 text-success" />
          <div className="space-y-2 text-sm"><p className="font-medium">{student ? 'Compte étudiant demandé' : 'Demande envoyée'}</p><p className="text-muted-foreground">{sent}</p>
            <Button size="sm" variant="outline" onClick={() => { setSent(''); setMode('login') }}>Retour à la connexion</Button></div>
        </CardBody></Card>
      ) : mode === 'signup' && !who ? (
        <div className="mt-6 grid gap-3 sm:grid-cols-2">
          <WhoCard icon={GraduationCap} title="Enseignant" text="Préparer mes cours, mes examens et corriger." onClick={() => setWho('teacher')} />
          <WhoCard icon={Backpack} title="Étudiant" text="Voir mes notes, mes copies corrigées et mon horaire." onClick={() => setWho('student')} />
        </div>
      ) : (
        <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
          {mode === 'signup' && (
            <button type="button" onClick={() => { setWho(null); setError('') }} className="flex items-center gap-1.5 text-sm font-medium text-primary hover:underline cursor-pointer">
              <ArrowLeft className="h-4 w-4" aria-hidden />Changer de type de compte
            </button>
          )}
          {student && (<>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Prénom"><Input autoFocus autoComplete="given-name" value={firstName} onChange={(e) => setFirstName(e.target.value)} maxLength={60} /></Field>
              <Field label="Nom"><Input autoComplete="family-name" value={lastName} onChange={(e) => setLastName(e.target.value)} maxLength={60} /></Field>
            </div>
            <Field label="Numéro d'admission (DA)" hint="Le numéro de votre carte étudiante et d'Omnivox, 7 chiffres le plus souvent.">
              <Input inputMode="numeric" autoComplete="off" value={da} onChange={(e) => setDa(e.target.value)} maxLength={14} className="tabular-nums" />
            </Field>
            <Field label="Votre enseignant" hint="Vous pourrez en ajouter d'autres ensuite.">
              <Select value={teacher} onChange={setTeacher} placeholder={teachers ? 'Choisir un enseignant' : 'Chargement…'} options={(teachers ?? []).map((t) => ({ value: String(t.id), label: t.name }))} />
            </Field>
          </>)}
          {mode === 'signup' && !student && (
            <Field label="Nom complet"><Input autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Prénom Nom" maxLength={120} /></Field>
          )}
          <Field label="Courriel"><Input autoFocus={mode === 'login'} type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="vous@cegep.qc.ca" maxLength={320} /></Field>
          <Field label="Mot de passe" hint={mode === 'signup' && <span className={cn(hint.ok && 'text-success')}>{hint.text}</span>}>
            <PasswordInput autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password} onChange={(e) => setPassword(e.target.value)} maxLength={256} />
          </Field>
          {mode === 'signup' && (<>
            {!student && <Field label="Pourquoi demandez-vous un compte ?" hint={`${reason.trim().length}/15 caractères minimum · ex. « Enseignant en physique au cégep X, je prépare les examens de NYA. »`}>
              <Textarea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} placeholder="Votre établissement, vos cours, ce que vous voulez faire avec l'application…" />
            </Field>}
            <input type="text" name="website" tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)}
              className="absolute -left-[9999px] h-0 w-0 opacity-0" aria-hidden="true" />
          </>)}
          {error && <div role="alert" className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger">{error}</div>}
          <Button type="submit" size="lg" className="w-full" disabled={busy || !canSubmit}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : mode === 'login' ? <LogIn className="h-4 w-4" /> : <UserPlus className="h-4 w-4" />}
            {mode === 'login' ? 'Se connecter' : student ? 'Créer mon compte étudiant' : 'Envoyer la demande'}
          </Button>
          {mode === 'login' && <p className="text-center text-xs text-muted-foreground">Mot de passe oublié ? Un administrateur peut vous en donner un temporaire.</p>}
        </form>
      )}
    </Shell>
  )
}

export function AdminSetup({ onDone }: { onDone: () => void }) {
  const [token, setToken] = useState('')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const hint = passwordHint(password)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true); setError('')
    try { await authApi.setup({ token, name, email, password }); onDone() } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  return (
    <Shell>
      <div className="mb-6 grid h-11 w-11 place-items-center rounded-xl bg-accent text-primary"><ShieldCheck className="h-6 w-6" /></div>
      <h1 className="text-2xl font-semibold tracking-tight">Créer le compte administrateur</h1>
      <p className="mt-1 mb-6 text-sm text-muted-foreground">
        Première utilisation. Le code de configuration est affiché dans le journal du serveur :
        <code className="ml-1 rounded bg-muted px-1.5 py-0.5 text-xs">docker compose logs examgen</code>
      </p>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Code de configuration"><div className="relative"><KeyRound className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" /><Input autoFocus className="pl-9 font-mono" value={token} onChange={(e) => setToken(e.target.value)} /></div></Field>
        <Field label="Nom complet"><Input autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Courriel"><Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Mot de passe" hint={<span className={cn(hint.ok && 'text-success')}>{hint.text}</span>}>
          <PasswordInput autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        {error && <div role="alert" className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger">{error}</div>}
        <Button type="submit" size="lg" className="w-full" disabled={busy || !token || !email || !hint.ok}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}Créer et se connecter
        </Button>
        <p className="text-xs text-muted-foreground">Ce compte garde la banque de questions déjà présente sur le serveur.</p>
      </form>
    </Shell>
  )
}

export function SignedOut({ needsSetup, refresh }: { needsSetup: boolean; refresh: () => void }) {
  return needsSetup ? <AdminSetup onDone={refresh} /> : <SignIn onSignedIn={refresh} />
}
