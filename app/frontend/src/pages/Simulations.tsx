import { Clapperboard, MousePointerClick } from 'lucide-react'
import { PageHeader } from '@/App'
import { Badge, Card, CardBody, CardHeader } from '@/components/ui/card'

/** Placeholder for the Simulations feature (interactive HTML and Manim videos), planned for version 3. */
export default function Simulations() {
  return (
    <>
      <PageHeader title="Simulations" subtitle="Des simulations de physique à montrer en classe ou à donner aux élèves." />
      <div className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6 lg:p-8">
        <Card>
          <CardHeader title="Bientôt dans CourseGen 3" action={<Badge>À venir</Badge>}
            description="Décrivez une situation, ou partez d'une question de la banque, et l'IA crée la simulation." />
          <CardBody className="grid gap-4 sm:grid-cols-2">
            <div className="flex gap-3">
              <MousePointerClick className="mt-0.5 size-5 shrink-0 text-primary" />
              <div>
                <p className="font-medium">Interactive</p>
                <p className="text-sm text-muted-foreground">Une page HTML avec des curseurs pour les paramètres, qui fonctionne hors ligne et dans Moodle.</p>
              </div>
            </div>
            <div className="flex gap-3">
              <Clapperboard className="mt-0.5 size-5 shrink-0 text-primary" />
              <div>
                <p className="font-medium">Vidéo</p>
                <p className="text-sm text-muted-foreground">Une animation Manim, en brouillon rapide puis en 1080p.</p>
              </div>
            </div>
          </CardBody>
        </Card>
      </div>
    </>
  )
}
