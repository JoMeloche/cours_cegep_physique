import { useEffect, useRef } from 'react'
import renderMathInElement from 'katex/contrib/auto-render'
import 'katex/dist/katex.min.css'
import { cn } from '@/lib/utils'

/** HTML from the server (already escaped) with \( … \) and \[ … \] math, rendered with KaTeX the way
 *  Moodle's MathJax filter will render it.  */
export function MathHtml({ html, className }: { html: string; className?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.innerHTML = html
    try {
      renderMathInElement(el, {
        delimiters: [{ left: '\\[', right: '\\]', display: true }, { left: '\\(', right: '\\)', display: false }],
        throwOnError: false,
        strict: 'ignore',
      })
    } catch { /* leave the raw LaTeX visible */ }
  }, [html])
  return <div ref={ref} className={cn('moodle-html', className)} />
}
