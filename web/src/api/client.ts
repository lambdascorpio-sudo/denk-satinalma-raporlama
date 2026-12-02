/**
 * İnce, tipli fetch sarmalayıcı.
 * - Oturum çerezle taşınır (credentials: 'include'); token JS'e hiç girmez (httponly çerez).
 * - Yol ve sorgu parametreleri FastAPI OpenAPI şemasından (schema.d.ts) tiplenir.
 * - Hata mesajı her zaman DÜZ METİN döner (HTML olarak basılmaz).
 * - Veri uçlarında 401/403 → oturum dinleyicisi tetiklenir; /me yeniden sorulur ve
 *   kabuk giriş ekranına ya da şifre kapısına düşer (karar /me'nin cevabına göre verilir,
 *   hata metnine göre değil).
 */
import type { paths } from './schema'

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

type AuthFailureListener = (status: 401 | 403) => void
let authFailureListener: AuthFailureListener | null = null

/** Kabuk tek bir dinleyici kaydeder; dönen fonksiyon kaydı siler. */
export function onAuthFailure(fn: AuthFailureListener): () => void {
  authFailureListener = fn
  return () => {
    if (authFailureListener === fn) authFailureListener = null
  }
}

// Bu uçların 401/403'ü kendi ekranlarında ele alınır (yanlış şifre, oturum yok…).
const AUTH_SELF_HANDLED = new Set([
  '/api/auth/login',
  '/api/auth/me',
  '/api/auth/change-password',
  '/api/auth/logout',
  '/api/auth/kurulum',
])

// ── Şemadan türeyen tipler ──────────────────────────────────────────────────

type JsonOf<R> = R extends { content: { 'application/json': infer J } } ? J : unknown
type Op<P extends keyof paths, M extends 'get' | 'post'> = NonNullable<paths[P][M]>

export type GetPath = {
  [P in keyof paths]: paths[P] extends { get: { parameters: unknown } } ? P : never
}[keyof paths]
export type PostPath = {
  [P in keyof paths]: paths[P] extends { post: { parameters: unknown } } ? P : never
}[keyof paths]

type ParamsOf<O> = O extends { parameters: infer Prm } ? Prm : never
type QueryOf<O> = ParamsOf<O> extends { query?: infer Q } ? Q : never
type PathOf<O> = ParamsOf<O> extends { path?: infer Pp } ? Pp : never

export type GetParams<P extends GetPath> = {
  query?: QueryOf<Op<P, 'get'>>
  path?: PathOf<Op<P, 'get'>>
}
export type GetResponse<P extends GetPath> = Op<P, 'get'> extends { responses: { 200: infer R } }
  ? JsonOf<R>
  : unknown
type PostBody<P extends PostPath> = Op<P, 'post'> extends {
  requestBody: { content: { 'application/json': infer B } }
}
  ? B
  : Op<P, 'post'> extends { requestBody?: { content: { 'application/json': infer B } } }
    ? B
    : undefined
export type PostResponse<P extends PostPath> = Op<P, 'post'> extends {
  responses: { 200: infer R }
}
  ? JsonOf<R>
  : unknown

// ── URL kurulum ─────────────────────────────────────────────────────────────

export function buildUrl(
  template: string,
  pathParams?: Record<string, string | number> | null,
  query?: Record<string, unknown> | null,
): string {
  const path = template.replace(/\{([^}]+)\}/g, (_m, name: string) => {
    const v = pathParams?.[name]
    if (v === undefined || v === null || v === '') {
      throw new Error(`Eksik yol parametresi: ${name}`)
    }
    return encodeURIComponent(String(v))
  })
  const qs = new URLSearchParams()
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v === undefined || v === null || v === '') continue
      // dizi = tekrarlı parametre (?f=a&f=b — alan süzgeçleri); boş öğe atlanır
      if (Array.isArray(v)) {
        for (const x of v as unknown[]) if (x !== undefined && x !== null && x !== '') qs.append(k, String(x))
        continue
      }
      qs.set(k, String(v))
    }
  }
  const s = qs.toString()
  return s ? `${path}?${s}` : path
}

// ── Hata metni ──────────────────────────────────────────────────────────────

const MAX_MSG = 300

function toPlainText(detail: unknown): string | null {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    // FastAPI doğrulama hatası: [{loc, msg, type}]
    const msgs = detail
      .map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : ''))
      .filter(Boolean)
    return msgs.length ? msgs.join('; ') : null
  }
  return null
}

async function errorMessage(res: Response): Promise<string> {
  let msg: string | null = null
  try {
    const ct = res.headers.get('content-type') ?? ''
    if (ct.includes('application/json')) {
      const body: unknown = await res.json()
      if (body && typeof body === 'object' && 'detail' in body) {
        msg = toPlainText((body as { detail: unknown }).detail)
      }
    }
  } catch {
    msg = null
  }
  const text = msg ?? `Sunucu hatası (HTTP ${res.status})`
  return text.length > MAX_MSG ? `${text.slice(0, MAX_MSG)}…` : text
}

// ── İstek ───────────────────────────────────────────────────────────────────

async function request(
  method: 'GET' | 'POST',
  template: string,
  url: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<unknown> {
  return (await requestRaw(method, template, url, body, signal)).body
}

/** Gövde + yanıt başlıkları (liste uçlarının dayanağı `X-Basis` başlığında gelir). */
async function requestRaw(
  method: 'GET' | 'POST',
  template: string,
  url: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<{ body: unknown; headers: Headers }> {
  let res: Response
  try {
    res = await fetch(url, {
      method,
      credentials: 'include',
      headers:
        body === undefined
          ? { Accept: 'application/json' }
          : { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError(0, 'Sunucuya ulaşılamadı')
  }

  if (!res.ok) {
    const msg = await errorMessage(res)
    if ((res.status === 401 || res.status === 403) && !AUTH_SELF_HANDLED.has(template)) {
      authFailureListener?.(res.status)
    }
    throw new ApiError(res.status, msg)
  }
  if (res.status === 204) return { body: undefined, headers: res.headers }
  const ct = res.headers.get('content-type') ?? ''
  if (!ct.includes('application/json')) {
    throw new ApiError(res.status, 'Sunucu beklenmeyen bir yanıt döndürdü (JSON değil)')
  }
  return { body: await res.json(), headers: res.headers }
}

export function apiGet<P extends GetPath>(
  path: P,
  params?: GetParams<P>,
  signal?: AbortSignal,
): Promise<GetResponse<P>> {
  const url = buildUrl(
    path,
    (params?.path ?? null) as Record<string, string | number> | null,
    (params?.query ?? null) as Record<string, unknown> | null,
  )
  return request('GET', path, url, undefined, signal) as Promise<GetResponse<P>>
}

export function apiPost<P extends PostPath>(
  path: P,
  body?: PostBody<P>,
): Promise<PostResponse<P>> {
  return request('POST', path, path, body ?? {}) as Promise<PostResponse<P>>
}

/** `X-Basis` başlığını güvenle çözer; yoksa/bozuksa null (dayanak yok ≠ dayanak boş). */
export function parseBasisHeader(h: Headers): unknown {
  const raw = h.get('x-basis')
  if (!raw) return null
  try {
    return JSON.parse(raw) as unknown
  } catch {
    return null
  }
}

/** GET + dayanak: liste dönen analitik uçlarda gövde biçimi korunur, dayanak başlıktan okunur. */
export async function apiGetWithBasis<P extends GetPath>(
  path: P,
  params?: GetParams<P>,
  signal?: AbortSignal,
): Promise<{ data: GetResponse<P>; basis: unknown }> {
  const url = buildUrl(
    path,
    (params?.path ?? null) as Record<string, string | number> | null,
    (params?.query ?? null) as Record<string, unknown> | null,
  )
  const r = await requestRaw('GET', path, url, undefined, signal)
  return { data: r.body as GetResponse<P>, basis: parseBasisHeader(r.headers) }
}

// ── Dosya indirme (Tur 18E2) ────────────────────────────────────────────────

/** `Content-Disposition` dosya adı (filename* UTF-8 öncelikli); yoksa null. */
export function dosyaAdiOku(cd: string | null): string | null {
  if (!cd) return null
  const utf = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(cd)
  if (utf?.[1]) {
    try {
      return decodeURIComponent(utf[1].trim())
    } catch {
      /* düz ada düş */
    }
  }
  const duz = /filename\s*=\s*"?([^";]+)"?/i.exec(cd)
  return duz?.[1]?.trim() || null
}

/**
 * Dosya indirme isteği: fetch → blob (sayfadan ayrılmaz; ham JSON hata sayfası açılmaz).
 * 401/403 → oturum dinleyicisi tetiklenir (kabuk /me'yi yeniden sorar → giriş ekranı) ve ApiError atılır;
 * diğer hata → düz metin ApiError. Başarıda blob + dosya adı + yanıt başlıkları.
 */
export async function indirDosya(url: string, signal?: AbortSignal): Promise<{ blob: Blob; dosyaAdi: string | null; headers: Headers }> {
  let res: Response
  try {
    res = await fetch(url, { method: 'GET', credentials: 'include', signal })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError(0, 'Sunucuya ulaşılamadı')
  }
  if (!res.ok) {
    const msg = await errorMessage(res)
    if (res.status === 401 || res.status === 403) authFailureListener?.(res.status)
    throw new ApiError(res.status, msg)
  }
  return { blob: await res.blob(), dosyaAdi: dosyaAdiOku(res.headers.get('content-disposition')), headers: res.headers }
}
