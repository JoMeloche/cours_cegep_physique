import { useState } from 'react'
import { FileText, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { api, downloadDocx } from '@/lib/api'
import { cn } from '@/lib/utils'

/** The Word version of a PDF of the app: same address, with .docx instead of .pdf. In the browser it is downloaded;
 * in the desktop app it is saved with the other documents and opened. `name`: the file name, any extension. */
export function WordButton({ pdf, name, label = 'Word', className }: { pdf: string; name?: string; label?: string; className?: string }) {
  const [busy, setBusy] = useState(false)

  async function run() {
    setBusy(true)
    try {
      const saved = await downloadDocx(pdf, name)
      if (saved) { toast.success('Document Word enregistré', { description: saved }); await api.open(saved) }
    } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <button type="button" onClick={run} disabled={busy} title="Version Word (.docx), à modifier au besoin"
      aria-label={name ? `Version Word de ${name}` : 'Version Word'}
      className={cn('inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border bg-card px-2.5 py-1.5 text-xs font-medium hover:bg-muted disabled:opacity-50', className)}>
      {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileText className="h-3.5 w-3.5 text-primary" />}{label}
    </button>
  )
}
