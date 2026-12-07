import CodeMirror from '@uiw/react-codemirror'
import { StreamLanguage } from '@codemirror/language'
import { stex } from '@codemirror/legacy-modes/mode/stex'
import { EditorView } from '@codemirror/view'
import { autocompletion } from '@codemirror/autocomplete'
import { useEffect, useMemo, useRef, useState } from 'react'
import { latexCompletions } from '@/lib/completions'

const lang = StreamLanguage.define(stex)

/** LaTeX editor with autocompletion of commands, environments, TikZ options and the question's variables (`\v{…}`). */
export function LatexEditor({ value, onChange, minHeight = '160px', placeholder, variables }: {
  value: string; onChange: (v: string) => void; minHeight?: string; placeholder?: string; variables?: string[]
}) {
  const vars = useRef(variables ?? [])
  vars.current = variables ?? []
  const extensions = useMemo(() => [lang, autocompletion({ override: [latexCompletions(() => vars.current)] }), EditorView.lineWrapping], [])
  const [dark, setDark] = useState(document.documentElement.classList.contains('dark'))
  useEffect(() => {
    const obs = new MutationObserver(() => setDark(document.documentElement.classList.contains('dark')))
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
    return () => obs.disconnect()
  }, [])
  return (
    <div className="overflow-hidden rounded-lg border">
      <CodeMirror value={value} onChange={onChange} theme={dark ? 'dark' : 'light'} placeholder={placeholder}
        extensions={extensions} minHeight={minHeight}
        basicSetup={{ foldGutter: false, highlightActiveLine: false }} />
    </div>
  )
}
