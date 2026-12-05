import CodeMirror from '@uiw/react-codemirror'
import { StreamLanguage } from '@codemirror/language'
import { html } from '@codemirror/legacy-modes/mode/xml'
import { python } from '@codemirror/legacy-modes/mode/python'
import { EditorView } from '@codemirror/view'
import { useEffect, useState } from 'react'

const langs = { html: StreamLanguage.define(html), python: StreamLanguage.define(python) }

/** A code editor with syntax colors (the simulations' sim.html and scene.py). */
export function CodeEditor({ value, onChange, language, minHeight = '320px', maxHeight = '560px' }: {
  value: string; onChange: (v: string) => void; language: 'html' | 'python'; minHeight?: string; maxHeight?: string
}) {
  const [dark, setDark] = useState(document.documentElement.classList.contains('dark'))
  useEffect(() => {
    const obs = new MutationObserver(() => setDark(document.documentElement.classList.contains('dark')))
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
    return () => obs.disconnect()
  }, [])
  return (
    <div className="overflow-hidden rounded-lg border text-xs">
      <CodeMirror value={value} onChange={onChange} theme={dark ? 'dark' : 'light'} minHeight={minHeight} maxHeight={maxHeight}
        extensions={[langs[language], EditorView.lineWrapping]} basicSetup={{ foldGutter: true, highlightActiveLine: true }} />
    </div>
  )
}
