/**
 * Yazma istekleri (POST/PUT/DELETE, dosya yükleme) — yönetim ekranları için.
 * api/client.ts yalnız GET + JSON POST taşıyor ve bu turda kapsam dışı; burada AYNI sözleşme uygulanır:
 * çerezle kimlik (credentials: include), düz metin hata, 401/403'te /me yeniden sorulur (kapı karar verir).
 * Yol şablonu OpenAPI şemasındaki yollarla sınırlı (`keyof paths`).
 */
import { useQueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { ApiError, buildUrl } from '../../api/client'
import type { paths } from '../../api/schema'
import { ME_KEY } from '../../auth/session'

export type ApiPath = keyof paths
type Method = 'POST' | 'PUT' | 'DELETE'

/** Sunucu hatası + yapılandırılmış `detail` (ör. yayın profili şart listesi, belirsiz sayı sütunları). */
export class SendError extends ApiError {
  readonly detail: unknown
  constructor(status: number, message: string, detail: unknown) {
    super(status, message)
    this.name = 'SendError'
    this.detail = detail
  }
}

const MAX_MSG = 300

export function detailText(detail: unknown): string | null {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const m = detail
      .map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : ''))
      .filter(Boolean)
    return m.length ? m.join('; ') : null
  }
  if (detail && typeof detail === 'object' && 'mesaj' in detail) return String((detail as { mesaj: unknown }).mesaj)
  return null
}

export interface SendOpts {
  path?: Record<string, string | number>
  /** sorgu parametreleri (dizi = tekrarlı ?f=a&f=b) — kapsamı GET ile aynı taşıyan yazma uçları (Bulgular) */
  query?: Record<string, unknown>
  body?: unknown
  form?: FormData
  /** Tur 16F: iptal edilebilir istek — yenisi başlayınca eskisi kesilir (AbortError olduğu gibi fırlatılır) */
  signal?: AbortSignal
}

export async function apiSend(method: Method, template: ApiPath, opts: SendOpts = {}, onAuthFailure?: () => void): Promise<unknown> {
  const url = buildUrl(template, opts.path ?? null, opts.query ?? null)
  let res: Response
  try {
    res = await fetch(url, {
      method,
      credentials: 'include',
      headers: opts.form ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: opts.form ?? JSON.stringify(opts.body ?? {}),
      signal: opts.signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError(0, 'Sunucuya ulaşılamadı')
  }
  const ct = res.headers.get('content-type') ?? ''
  let body: unknown = undefined
  if (ct.includes('application/json')) {
    try {
      body = await res.json()
    } catch {
      body = undefined
    }
  }
  if (!res.ok) {
    const detail = body && typeof body === 'object' && 'detail' in body ? (body as { detail: unknown }).detail : undefined
    const t = detailText(detail) ?? `Sunucu hatası (HTTP ${res.status})`
    if (res.status === 401 || res.status === 403) onAuthFailure?.()
    throw new SendError(res.status, t.length > MAX_MSG ? `${t.slice(0, MAX_MSG)}…` : t, detail)
  }
  // client.ts ile aynı: 204 dışındaki başarılı yanıt JSON değilse hata (sessiz undefined yok)
  if (res.status !== 204 && !ct.includes('application/json')) {
    throw new ApiError(res.status, 'Sunucu beklenmeyen bir yanıt döndürdü (JSON değil)')
  }
  return body
}

/** Oturuma bağlı gönderici: 401/403 → /me yeniden sorulur; `refresh` verilen GET önbellekleri tazelenir. */
export function useSend() {
  const qc = useQueryClient()
  return useCallback(
    async (method: Method, template: ApiPath, opts: SendOpts = {}, refresh: ApiPath[] = []) => {
      const out = await apiSend(method, template, opts, () => void qc.invalidateQueries({ queryKey: ME_KEY }))
      await Promise.all(refresh.map((p) => qc.invalidateQueries({ queryKey: ['api', p] })))
      return out
    },
    [qc],
  )
}

/**
 * Veri değiştiren işlemden (içe aktarma, zenginleştirme, geri yükleme, kategori uygulama) sonra oturum dışındaki
 * TÜM sorgular bayat sayılır — analiz ekranları eski rakam göstermesin (staleTime 30 sn beklenmez).
 */
export function useInvalidateData() {
  const qc = useQueryClient()
  return useCallback(() => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] }), [qc])
}

// ── Gövde okuyucular: şemada gövde tipi yok (FastAPI dict) — alan yoksa null, UYDURULMAZ ────────────

export type Obj = Record<string, unknown>
export const obj = (x: unknown): Obj | null => (x && typeof x === 'object' && !Array.isArray(x) ? (x as Obj) : null)
export const arr = (x: unknown): unknown[] => (Array.isArray(x) ? x : [])
export const str = (x: unknown): string | null => (typeof x === 'string' ? x : typeof x === 'number' ? String(x) : null)
export const num = (x: unknown): number | null => (typeof x === 'number' && Number.isFinite(x) ? x : null)
export const bool = (x: unknown): boolean | null => (typeof x === 'boolean' ? x : null)

/**
 * Zaman → "25.09.2026 11:02" (tarayıcı saatiyle; `bicim: 'tarih'` → yalnız "25.09.2026"); tanınmazsa ham metin.
 * `kaynak`: sunucunun bölge bilgisi taşımayan metni nasıl yazdığı — SQLite datetime('now') UTC'dir
 * (audit_log.ts, users.created_at, degisiklik_kaydi.zaman, ogrenilen_basliklar.ne_zaman, finding_history.ts,
 * import_templates.created_at, saved_reports.last_run_at, kayitli_listeler.olusturma); Python datetime.now()
 * yereldir (import_runs.ts, yedek zamanı, veri_sifirlama.zaman). UTC saklanan zaman ham dilimlenmez/fmtDate'e
 * verilmez — gün de yerel güne çevrilir (detektör: test/t17f-duzeltmeler.test.tsx).
 */
export function fmtTs(x: unknown, kaynak: 'utc' | 'yerel' = 'yerel', bicim: 'tarih-saat' | 'tarih' = 'tarih-saat'): string | null {
  const s = str(x)
  if (!s) return null
  const iso = s.replace(' ', 'T')
  const zoned = /(Z|[+-]\d\d:?\d\d)$/.test(iso)
  const d = new Date(zoned || kaynak === 'yerel' ? iso : `${iso}Z`)
  if (Number.isNaN(d.getTime())) return s
  if (bicim === 'tarih') return d.toLocaleDateString('tr-TR', { day: '2-digit', month: '2-digit', year: 'numeric' })
  return d.toLocaleString('tr-TR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function fmtBytes(x: unknown): string | null {
  const n = num(x)
  if (n === null) return null
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toLocaleString('tr-TR', { maximumFractionDigits: 1 })} KB`
  return `${(n / 1024 / 1024).toLocaleString('tr-TR', { maximumFractionDigits: 1 })} MB`
}
