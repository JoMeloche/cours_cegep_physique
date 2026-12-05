import { useEffect, useState } from 'react'

/** The look shared by the whole installation (set by an administrator), public so the sign-in screen has it. */
export interface Branding {
  school: string; theme: string; dark: 'light' | 'dark' | 'auto'; description: string; custom_description: boolean
  logo: string | null; themes: { key: string; label: string; color: string }[]
}
const USER_KEY = 'examgen.accent'        // this teacher's own theme ('' = the cégep's)
const MODE_KEY = 'theme'                 // 'light' | 'dark' (read before the page draws, see public/theme.js)

let cached: Branding | null = null
const listeners = new Set<(b: Branding) => void>()

export async function loadBranding(force = false): Promise<Branding | null> {
  if (cached && !force) return cached
  try {
    const r = await fetch('/api/public/branding', { credentials: 'same-origin' })
    if (!r.ok) return null
    cached = await r.json() as Branding
    let own = null
    try { own = localStorage.getItem(MODE_KEY) } catch { /* private mode */ }
    if (!own && cached.dark !== 'auto') document.documentElement.classList.toggle('dark', cached.dark === 'dark')
    listeners.forEach((f) => f(cached!))
    applyTheme()
    return cached
  } catch { return null }
}

export function useBranding(): Branding | null {
  const [b, setB] = useState<Branding | null>(cached)
  useEffect(() => { listeners.add(setB); loadBranding(); return () => { listeners.delete(setB) } }, [])
  return b
}

export function userAccent(): string { try { return localStorage.getItem(USER_KEY) || '' } catch { return '' } }
export function setUserAccent(v: string) { try { if (v) localStorage.setItem(USER_KEY, v); else localStorage.removeItem(USER_KEY) } catch { /* private mode */ } applyTheme() }

/** A theme key (« vert ») or a #RRGGBB color -> the color. */
function accentColor(theme: string): string {
  if (/^#[0-9a-f]{6}$/i.test(theme)) return theme
  return cached?.themes.find((t) => t.key === theme)?.color ?? '#4F46E5'
}

function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}
function hex([r, g, b]: number[]): string { return '#' + [r, g, b].map((x) => Math.round(Math.max(0, Math.min(255, x))).toString(16).padStart(2, '0')).join('') }
function mix(a: string, b: string, t: number): string { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)) }
function luminance(h: string): number {
  const [r, g, b] = rgb(h).map((v) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4 })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** Set the accent colors (primary, ring, accent) from the teacher's theme, else the cégep's. */
export function applyTheme() {
  const root = document.documentElement
  const dark = root.classList.contains('dark')
  const base = accentColor(userAccent() || cached?.theme || 'indigo')
  const primary = dark ? mix(base, '#ffffff', 0.3) : base
  const s = root.style
  s.setProperty('--primary', primary)
  s.setProperty('--primary-foreground', luminance(primary) > 0.45 ? '#0b0d14' : '#ffffff')
  s.setProperty('--ring', mix(base, '#ffffff', 0.35))
  s.setProperty('--accent', dark ? mix(base, '#0b0d14', 0.75) : mix(base, '#ffffff', 0.9))
}

export function setDarkMode(dark: boolean) {
  document.documentElement.classList.toggle('dark', dark)
  try { localStorage.setItem(MODE_KEY, dark ? 'dark' : 'light') } catch { /* private mode */ }
  applyTheme()
}
