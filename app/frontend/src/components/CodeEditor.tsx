import CodeMirror from '@uiw/react-codemirror'
import { StreamLanguage } from '@codemirror/language'
import { html } from '@codemirror/legacy-modes/mode/xml'
import { python } from '@codemirror/legacy-modes/mode/python'
import { EditorView } from '@codemirror/view'
import { autocompletion } from '@codemirror/autocomplete'
import { useEffect, useMemo, useRef, useState } from 'react'
import { pythonCompletions, simCompletions, withDocumentWords } from '@/lib/completions'

const langs = { html: StreamLanguage.define(html), python: StreamLanguage.define(python) }

/** A code editor with syntax colors and autocompletion (the simulations' sim.html and scene.py).
 *  `names` are the simulation's parameters, offered as completions. */
export function CodeEditor({ value, onChange, language, minHeight = '320px', maxHeight = '560px', names }: {
  value: string; onChange: (v: string) => void; language: 'html' | 'python'; minHeight?: string; maxHeight?: string; names?: string[]
}) {
  const known = useRef(names ?? [])
  known.current = names ?? []
  const extensions = useMemo(() => {
    const lang = langs[language], source = withDocumentWords((language === 'python' ? pythonCompletions : simCompletions)(() => known.current))
    return [lang, autocompletion({ override: [source] }), EditorView.lineWrapping]   // override: the legacy modes' own keyword lists would mix in
  }, [language])
  const [dark, setDark] = useState(document.documentElement.classList.contains('dark'))
  useEffect(() => {
    const obs = new MutationObserver(() => setDark(document.documentElement.classList.contains('dark')))
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
    return () => obs.disconnect()
  }, [])
  return (
    <div className="overflow-hidden rounded-lg border text-xs">
      <CodeMirror value={value} onChange={onChange} theme={dark ? 'dark' : 'light'} minHeight={minHeight} maxHeight={maxHeight}
        extensions={extensions} basicSetup={{ foldGutter: true, highlightActiveLine: true }} />
    </div>
  )
}
