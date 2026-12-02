// @vitest-environment node
/// <reference types="node" />
/**
 * Servis çalışanı (web/public/sw.js) davranış testi: dosya OLDUĞU GİBİ sahte bir çalışan ortamında
 * çalıştırılır (self, caches, fetch). Kanıtlanan: önbellek anahtarları, auth/export HARİÇ, silme
 * koşulları, çevrimdışı kimliğin 24 saat sınırı ve şifre kapısı, sahip eşleşmesi, kabuk budama.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const SW = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../public/sw.js'), 'utf8')
const ORIGIN = 'http://localhost'
const SAAT = 60 * 60 * 1000

type Listener = (e: unknown) => void
interface Me {
  id: number
  username: string
  role: string
  must_change_password: boolean
}
interface Env {
  online: boolean
  me: Me | null
  store: Map<string, Map<string, Response>>
  posted: Record<string, unknown>[]
  istek(path: string, init?: RequestInit): Promise<Response | 'dokunulmadi'>
  mesaj(data: unknown): Promise<void>
  kur(): Promise<void>
  veriAnahtarlari(): string[]
  policy: {
    veriUygunMu(u: URL, m: string): boolean
    VERI: string
    KABUK: string
    H_CEVRIMDISI: string
    H_SAHIP: string
    H_GECERLI_SON: string
    CEVRIMDISI_KIMLIK_SURESI_MS: number
  }
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

function ortam(ek?: (path: string) => Response | undefined): Env {
  const listeners: Record<string, Listener> = {}
  const store = new Map<string, Map<string, Response>>()
  const key = (r: RequestInfo | URL) => {
    const u = new URL(typeof r === 'string' ? r : r instanceof Request ? r.url : String(r), ORIGIN)
    return u.pathname + u.search
  }
  const env = { online: true, me: null, posted: [] } as unknown as Env
  const sunucu = (path: string): Response => {
    const e = ek?.(path)
    if (e) return e
    if (path.startsWith('/api/auth/me')) return env.me ? json(env.me) : json({ detail: 'oturum yok' }, 401)
    if (path.startsWith('/api/auth/')) return json({ ok: true })
    if (path.startsWith('/api/analytics/kpis')) return json({ total_spend: 1500, basis: {} })
    if (path.startsWith('/api/export/') || path.includes('/export/')) return new Response('xlsx', { headers: { 'content-type': 'application/json' } })
    return json([])
  }
  const fetchImpl = async (r: RequestInfo | URL, init?: RequestInit) => {
    const req = r instanceof Request ? r : new Request(new URL(String(r), ORIGIN), init)
    if (!env.online) throw new TypeError('Failed to fetch')
    return sunucu(key(req))
  }
  const caches = {
    async open(n: string) {
      if (!store.has(n)) store.set(n, new Map())
      const m = store.get(n)!
      return {
        match: async (r: RequestInfo | URL) => m.get(key(r))?.clone(),
        put: async (r: RequestInfo | URL, res: Response) => void m.set(key(r), res),
        add: async (u: string) => void m.set(key(u), await fetchImpl(u)),
        keys: async () => [...m.keys()],
        delete: async (r: RequestInfo | URL) => m.delete(key(r)),
      }
    },
    delete: async (n: string) => store.delete(n),
    keys: async () => [...store.keys()],
  }
  const self = {
    location: new URL(`${ORIGIN}/app/sw.js`),
    addEventListener: (t: string, f: Listener) => void (listeners[t] = f),
    skipWaiting: async () => {},
    clients: { matchAll: async () => [{ postMessage: (m: Record<string, unknown>) => env.posted.push(m) }], claim: async () => {} },
  } as Record<string, unknown>
  new Function('self', 'caches', 'fetch', SW)(self, caches, fetchImpl)
  env.store = store
  env.policy = self.denkSW as Env['policy']
  env.istek = async (path, init) => {
    let p: Promise<Response> | undefined
    listeners.fetch!({ request: new Request(`${ORIGIN}${path}`, init), respondWith: (x: Promise<Response>) => void (p = x) })
    return p ? await p : 'dokunulmadi'
  }
  env.mesaj = async (data) => {
    const waits: Promise<unknown>[] = []
    listeners.message!({ data, waitUntil: (x: Promise<unknown>) => waits.push(x) })
    await Promise.all(waits)
  }
  env.kur = async () => {
    const waits: Promise<unknown>[] = []
    listeners.install!({ waitUntil: (x: Promise<unknown>) => waits.push(x) })
    await Promise.all(waits)
  }
  env.veriAnahtarlari = () => [...(store.get(env.policy.VERI)?.keys() ?? [])].filter((k) => !k.includes('__denk-sahip'))
  return env
}

const AYSE: Me = { id: 1, username: 'ayse', role: 'viewer', must_change_password: false }
const MEHMET: Me = { id: 2, username: 'mehmet', role: 'admin', must_change_password: false }

/** Çevrimiçi giriş: SW /api/auth/me 200'ü görür → sahip + doğrulama zamanı. */
async function girisli(env: Env, me: Me = AYSE) {
  env.me = me
  env.online = true
  await env.istek('/api/auth/me')
}
const sonuc = async (p: Promise<Response | 'dokunulmadi'>) => (await p) as Response

afterEach(() => {
  vi.restoreAllMocks()
})

describe('servis çalışanı — önbellek politikası', () => {
  it('izin listesi: analitik/sipariş/tedarikçi evet; kimlik, dışa aktarma, ayar, içe aktarma, GET dışı HAYIR', () => {
    const { policy } = ortam()
    const u = (p: string) => new URL(`${ORIGIN}${p}`)
    expect(policy.veriUygunMu(u('/api/analytics/kpis?company_id=3'), 'GET')).toBe(true)
    expect(policy.veriUygunMu(u('/api/orders/?page=1'), 'GET')).toBe(true)
    expect(policy.veriUygunMu(u('/api/suppliers/45'), 'GET')).toBe(true)
    for (const p of ['/api/auth/me', '/api/auth/users', '/api/export/orders.xlsx', '/api/orders/export/csv', '/api/settings/', '/api/import/runs']) {
      expect(policy.veriUygunMu(u(p), 'GET'), p).toBe(false)
    }
    expect(policy.veriUygunMu(u('/api/analytics/kpis'), 'POST')).toBe(false)
    expect(policy.veriUygunMu(new URL('https://baska.site/api/analytics/kpis'), 'GET')).toBe(false)
    expect(policy.CEVRIMDISI_KIMLIK_SURESI_MS).toBe(24 * SAAT)
  })

  it('sahip bilinmeden hiçbir yanıt saklanmaz; girişten sonra anahtar = yol + sorgu, sahibiyle', async () => {
    const env = ortam()
    await env.istek('/api/analytics/kpis?company_id=3')
    expect(env.veriAnahtarlari()).toEqual([])
    await girisli(env)
    await env.istek('/api/analytics/kpis?company_id=3')
    expect(env.veriAnahtarlari()).toEqual(['/api/analytics/kpis?company_id=3'])
    expect(env.store.get(env.policy.VERI)!.get('/api/analytics/kpis?company_id=3')!.headers.get(env.policy.H_SAHIP)).toBe('1')
  })

  it('kimlik ve dışa aktarma yanıtları ASLA önbelleğe girmez', async () => {
    const env = ortam()
    await girisli(env)
    expect(await env.istek('/api/export/orders.xlsx')).toBe('dokunulmadi')
    expect(await env.istek('/api/orders/export/csv')).toBe('dokunulmadi')
    expect(await env.istek('/api/auth/users')).toBe('dokunulmadi')
    expect(env.veriAnahtarlari()).toEqual([])
    for (const [, m] of env.store) for (const k of m.keys()) expect(k).not.toMatch(/\/api\/(auth|export)\/|\/export\//)
  })

  it('çevrimdışı: son kopya işaretli döner, zamanı ve geçerlilik sonu sayfaya bildirilir; kopyası olmayan 503', async () => {
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis?year=2026')
    env.online = false
    const r = await sonuc(env.istek('/api/analytics/kpis?year=2026'))
    expect(r.status).toBe(200)
    expect(r.headers.get(env.policy.H_CEVRIMDISI)).toBe('1')
    expect(await r.json()).toEqual({ total_spend: 1500, basis: {} })
    await new Promise((res) => setTimeout(res, 0))
    expect(env.posted).toContainEqual(
      expect.objectContaining({ tur: 'denk-baglanti', durum: 'cevrimdisi', anahtar: '/api/analytics/kpis?year=2026', alindi: expect.any(Number), gecerliSon: expect.any(Number) }),
    )
    expect((await sonuc(env.istek('/api/analytics/kpis?year=2020'))).status).toBe(503)
  })

  it('M4: çevrimdışı kopya başka sahibe aitse VERİLMEZ', async () => {
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    const m = env.store.get(env.policy.VERI)!
    const eski = m.get('/api/analytics/kpis')!
    const h = new Headers(eski.headers)
    h.set(env.policy.H_SAHIP, '99')
    m.set('/api/analytics/kpis', new Response(await eski.clone().blob(), { status: 200, headers: h }))
    env.online = false
    expect((await sonuc(env.istek('/api/analytics/kpis'))).status).toBe(503)
  })
})

describe('servis çalışanı — çevrimdışı kimlik (B1, B2)', () => {
  it('çevrimdışı açılış yalnız son ÇEVRİMİÇİ doğrulamadan sonraki 24 saat içinde; gerçek must_change değeriyle', async () => {
    const t0 = 1_800_000_000_000
    const now = vi.spyOn(Date, 'now').mockReturnValue(t0)
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    env.online = false
    now.mockReturnValue(t0 + 24 * SAAT - 1000)
    const r = await sonuc(env.istek('/api/auth/me'))
    expect(r.status).toBe(200)
    expect(await r.json()).toEqual({ id: 1, username: 'ayse', role: 'viewer', must_change_password: false })
    expect(r.headers.get(env.policy.H_GECERLI_SON)).toBe(String(t0 + 24 * SAAT))
    expect((await sonuc(env.istek('/api/analytics/kpis'))).status).toBe(200)
  })

  it('24 saat dolunca: /me hata ("bağlanıp giriş yapın"), veri + sahip SİLİNİR', async () => {
    const t0 = 1_800_000_000_000
    const now = vi.spyOn(Date, 'now').mockReturnValue(t0)
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    env.online = false
    now.mockReturnValue(t0 + 24 * SAAT + 1000)
    expect((await sonuc(env.istek('/api/analytics/kpis'))).status).toBe(503)
    const r = await sonuc(env.istek('/api/auth/me'))
    expect(r.status).toBe(503)
    expect((await r.json()).detail).toMatch(/giriş yapın/)
    expect([...(env.store.get(env.policy.VERI)?.keys() ?? [])]).toEqual([]) // veri de sahip kaydı da yok
  })

  it('sahip mesajı süre UZATMAZ: sayfa bildirimi doğrulama zamanı yazmaz', async () => {
    const env = ortam()
    await env.mesaj({ tur: 'denk-sahip', kullanici: AYSE })
    env.online = false
    expect((await sonuc(env.istek('/api/auth/me'))).status).toBe(503)
  })

  it('çevrimiçi /me must_change_password=true → veri silinir, çevrimdışı açılış YOK', async () => {
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    expect(env.veriAnahtarlari().length).toBe(1)
    await girisli(env, { ...AYSE, must_change_password: true })
    expect(env.veriAnahtarlari()).toEqual([])
    await env.istek('/api/analytics/kpis') // şifre kapısındaki hesabın verisi saklanmaz
    expect(env.veriAnahtarlari()).toEqual([])
    env.online = false
    const r = await sonuc(env.istek('/api/auth/me'))
    expect(r.status).toBe(503)
  })

  it('M1: /me 401 OLDUĞU GİBİ döner (üretilmiş kimlik yok) ve veri silinir', async () => {
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    env.me = null
    const r = await sonuc(env.istek('/api/auth/me'))
    expect(r.status).toBe(401)
    expect(r.headers.get(env.policy.H_CEVRIMDISI)).toBeNull()
    expect(env.store.has(env.policy.VERI)).toBe(false)
  })

  it('Tur 18E6: oturum yoklaması 200 {girisli:false} = 401 ile aynı — veri silinir, yanıt olduğu gibi döner', async () => {
    let anonim = false
    const env = ortam((p) => (anonim && p.startsWith('/api/auth/me?yokla=') ? json({ girisli: false }) : undefined))
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    expect(env.veriAnahtarlari()).not.toEqual([])
    anonim = true
    const r = await sonuc(env.istek('/api/auth/me?yokla=true'))
    expect(r.status).toBe(200)
    expect(await r.json()).toEqual({ girisli: false })
    expect(env.store.has(env.policy.VERI)).toBe(false)
  })

  it('çevrimiçi /me 200 başka kullanıcı → önceki kullanıcının verisi silinir', async () => {
    const env = ortam()
    await girisli(env, AYSE)
    await env.istek('/api/analytics/kpis?company_id=3')
    await girisli(env, MEHMET)
    expect(env.veriAnahtarlari()).toEqual([])
    env.online = false
    expect(await (await sonuc(env.istek('/api/auth/me'))).json()).toMatchObject({ id: 2 })
  })

  it('S2 sert yenileme: SW /me görmese de sayfa başka kullanıcı bildirirse silinir, çevrimdışı açılış kapanır', async () => {
    const env = ortam()
    await girisli(env, AYSE)
    await env.istek('/api/analytics/kpis')
    await env.mesaj({ tur: 'denk-sahip', kullanici: MEHMET })
    expect(env.veriAnahtarlari()).toEqual([])
    env.online = false
    expect((await sonuc(env.istek('/api/auth/me'))).status).toBe(503)
  })
})

describe('servis çalışanı — silme', () => {
  it('ÇIKIŞ: POST /api/auth/logout görülünce API kopyaları ve sahip silinir (sunucuya ulaşılamasa da)', async () => {
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    expect(env.veriAnahtarlari().length).toBe(1)
    env.online = false
    await env.istek('/api/auth/logout', { method: 'POST' }).catch(() => undefined)
    expect(env.store.has(env.policy.VERI)).toBe(false)
    expect((await sonuc(env.istek('/api/auth/me'))).status).toBe(503)
    expect((await sonuc(env.istek('/api/analytics/kpis'))).status).toBe(503)
  })

  it('giriş POST\'u ve "temizle" mesajı da siler', async () => {
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    await env.istek('/api/auth/login', { method: 'POST' })
    expect(env.veriAnahtarlari()).toEqual([])
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    await env.mesaj({ tur: 'denk-temizle' })
    expect(env.veriAnahtarlari()).toEqual([])
  })

  it('başarısız yanıt (403/500) saklanmaz — yetkisiz firma çevrimdışı "veri" olarak geri gelmez', async () => {
    const env = ortam((p) => (p.includes('company_id=9') ? json({ detail: 'Bu firmanın verisini görme yetkiniz yok' }, 403) : undefined))
    await girisli(env)
    expect((await sonuc(env.istek('/api/analytics/kpis?company_id=9'))).status).toBe(403)
    expect(env.veriAnahtarlari()).toEqual([])
  })
})

describe('servis çalışanı — kabuk (S5)', () => {
  it('kurulumda yalnız güncel derlemenin dosyaları kalır (index + css url), eski derleme dosyası silinir', async () => {
    const env = ortam((p) => {
      if (p === '/app/') return new Response('<script src="/app/assets/yeni.js"></script><link href="/app/assets/a.css">', { headers: { 'content-type': 'text/html' } })
      if (p === '/app/assets/a.css') return new Response('@font-face{src:url(./font.woff2)} .x{background:url(data:image/png;base64,AA)}', { headers: { 'content-type': 'text/css' } })
      if (p.startsWith('/app/assets/')) return new Response('x')
      return undefined
    })
    const k = await caches_ac(env)
    k.set('/app/assets/eski.js', new Response('eski'))
    await env.kur()
    const keys = [...env.store.get(env.policy.KABUK)!.keys()]
    expect(keys).toEqual(expect.arrayContaining(['/app/', '/app/assets/yeni.js', '/app/assets/a.css', '/app/assets/font.woff2']))
    expect(keys).not.toContain('/app/assets/eski.js')
  })
})

async function caches_ac(env: Env) {
  if (!env.store.has(env.policy.KABUK)) env.store.set(env.policy.KABUK, new Map())
  return env.store.get(env.policy.KABUK)!
}

describe('servis çalışanı — KAPI ek (ikinci denetim Y1, Y2, ŞÜ1)', () => {
  it('Y1: cihaz saati geri alınırsa (son görülen zamandan önce) çevrimdışı erişim YOK, veri silinir', async () => {
    const t0 = 1_800_000_000_000
    const now = vi.spyOn(Date, 'now').mockReturnValue(t0)
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    env.online = false
    now.mockReturnValue(t0 + 2 * SAAT)
    expect((await sonuc(env.istek('/api/analytics/kpis'))).status).toBe(200)
    now.mockReturnValue(t0 + 1 * SAAT) // saat geri alındı
    expect((await sonuc(env.istek('/api/analytics/kpis'))).status).toBe(503)
    expect(env.veriAnahtarlari()).toEqual([])
  })

  it('Y1: saat son doğrulamadan önceye (1 yıl geri) alınırsa /me çevrimdışı üretilmez', async () => {
    const t0 = 1_800_000_000_000
    const now = vi.spyOn(Date, 'now').mockReturnValue(t0)
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    env.online = false
    now.mockReturnValue(t0 - 365 * 24 * SAAT)
    expect((await sonuc(env.istek('/api/auth/me'))).status).toBe(503)
    expect(env.veriAnahtarlari()).toEqual([])
  })

  it('Y2: AYNI kullanıcının sayfa bildirimi doğrulama zamanını ilerletmez (24 saat yine dolar)', async () => {
    const t0 = 1_800_000_000_000
    const now = vi.spyOn(Date, 'now').mockReturnValue(t0)
    const env = ortam()
    await girisli(env)
    await env.istek('/api/analytics/kpis')
    now.mockReturnValue(t0 + 23 * SAAT)
    await env.mesaj({ tur: 'denk-sahip', kullanici: AYSE }) // Shell her açılışta bildirir
    env.online = false
    now.mockReturnValue(t0 + 25 * SAAT)
    expect((await sonuc(env.istek('/api/auth/me'))).status).toBe(503)
  })

  it('ŞÜ1: istek sürerken kullanıcı değişirse yanıt yeni kullanıcı adına önbelleğe GİRMEZ', async () => {
    const env: Env = ortam((path) => {
      if (!path.startsWith('/api/analytics/yavas')) return undefined
      // yanıt yoldayken çıkış + başka kullanıcı girişi (sahip kaydı değişti)
      env.store.get(env.policy.VERI)!.set('/app/__denk-sahip', json({ ...MEHMET, dogrulandi: Date.now() }))
      return json({ ayse_verisi: true })
    })
    await girisli(env)
    await env.istek('/api/analytics/yavas')
    expect(env.veriAnahtarlari()).not.toContain('/api/analytics/yavas')
  })
})
