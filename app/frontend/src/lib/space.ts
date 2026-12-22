/* Which library this page works in: the teacher's own bank (0) or a co-teaching team's (its id).
   One browser tab stays in one library until the page is loaded again: `/?espace=3#/echeancier` opens a team's. */

const KEY = 'coursegen:espace'

function read(): number {
  const asked = new URLSearchParams(window.location.search).get('espace')
  try {
    if (asked !== null) {
      sessionStorage.setItem(KEY, asked)
      window.history.replaceState(null, '', window.location.pathname + window.location.hash)
    }
    return Number(asked ?? sessionStorage.getItem(KEY)) || 0
  } catch { return Number(asked) || 0 }
}

const current = read()

/** The team this tab works in, 0 for the teacher's own bank. */
export const space = () => current

/** The address of a page (`/echeancier?course=…`) in a library. Same library: only the hash changes. */
export const spaceHref = (id: number, page = '/') => (id === current ? `#${page}` : `${window.location.pathname}?espace=${id}#${page}`)

export function openSpace(id: number, page = '/') {
  if (id === current) { window.location.hash = page; window.location.reload() } else window.location.assign(spaceHref(id, page))
}

/** Header of the requests: which library they are about. */
export const spaceHeaders = (id = current): Record<string, string> => (id ? { 'X-Examgen-Space': String(id) } : {})

/** A plain link to a file of the API (PDF, image, ZIP): it carries the team in its address. */
export const fileUrl = (url: string) => (current ? `${url}${url.includes('?') ? '&' : '?'}espace=${current}` : url)

/** Browser storage that must not mix two libraries (last page, last course). */
export const spaceKey = (key: string) => (current ? `${key}@${current}` : key)

/** After any answer: the teacher was removed from the team, go back to their own bank. */
export function checkSpace(r: Response) {
  if (r.status === 403 && r.headers.get('X-Space-Denied') && current) openSpace(0)
}

/* ---------- versions of the shared files: a save says which version it started from */

const revs = new Map<string, string>()

/** What identifies a shared file: its address, without what only changes the view of it. */
function revKey(url: string) {
  const [path, query] = url.split('?')
  const material = new URLSearchParams(query).get('material')
  return material && material !== 'examen' ? `${path}?material=${material}` : path
}
export function rememberRev(url: string, r: Response) {
  const rev = r.headers.get('X-Rev')
  if (rev) revs.set(revKey(url), rev)
  else if (r.ok) revs.delete(revKey(url))
}
/** Headers of a save. `from`: the file that was opened; `to`: the file written (another one when renamed). */
export function revHeaders(from: string, to = from, force = false): Record<string, string> {
  if (!current) return {}
  const rev = revs.get(revKey(from))
  return { 'X-Rev-Key': revKey(from), 'X-Rev-New': revKey(to), ...(rev && !force ? { 'If-Match': rev } : {}) }
}
