/*
 * Denk Satınalma Raporlama — servis çalışanı (elle yazıldı, eklenti yok · Tur 4 M3). Kapsam: /app/.
 *
 * ÖNBELLEK POLİTİKASI (tek kaynak; rapor: iç kayıt)
 *  - Kabuk (denk-kabuk-*): /app/ index.html + güncel derlemenin /app/assets/* dosyaları + manifest/ikon.
 *    Kabuk listesi (index + css içindeki url'ler) her yeni index.html'de yeniden kurulur; listede olmayan
 *    eski derleme dosyaları silinir.
 *  - Veri (denk-veri-*): YALNIZ izinli okuma uçlarının son BAŞARILI (200, JSON) GET yanıtı; her kayıt
 *    sahibinin kullanıcı kimliği ve alınma zamanıyla. Ağ önce; ağ yoksa son kopya + "çevrimdışı" işareti.
 *  - ASLA önbelleğe girmez: /api/auth/* (kimlik), /api/export/* ve her ".../export/..." (dışa aktarma),
 *    ayar/içe aktarma uçları, GET dışı her istek, 200 dışı her yanıt, sahibi bilinmeyen yanıt.
 *  - SİLİNİR: çıkış/giriş POST'u görülünce (sunucuya ulaşılamasa da) · /api/auth/me 401 ya da oturum yoklamasının
 *    (`?yokla=1`, Tur 18E6) 200 `{girisli:false}` yanıtı (ikisi AYNI anlam: oturum yok) · /me 200'de
 *    kullanıcı sahipten farklı · /me 200'de must_change_password=true · sayfa başka kullanıcı bildirince ·
 *    sayfa "temizle" deyince · çevrimdışı erişim süresi dolunca.
 *  - SAHİP KAYDI: {id, username, role, must_change_password, dogrulandi}. `dogrulandi` = SW'nin gördüğü son
 *    çevrimiçi /api/auth/me 200 zamanı. Kimlik yanıtının kendisi saklanmaz.
 *  - ÇEVRİMDIŞI AÇILIŞ: /me ağa ulaşamazsa kimlik YALNIZ şu koşulların hepsinde üretilir: sahip var,
 *    must_change_password=false, `dogrulandi` var ve üzerinden CEVRIMDISI_KIMLIK_SURESI_MS geçmemiş.
 *    Süre dolmuşsa veri + sahip silinir ve "şirket ağına bağlanıp giriş yapın" hatası döner.
 */
/* global self, caches */
'use strict'

const SURUM = 'v1'
const KABUK = `denk-kabuk-${SURUM}`
const VERI = `denk-veri-${SURUM}`
const TABAN = '/app/'
const SAHIP_ANAHTARI = '/app/__denk-sahip'
const KABUK_LISTESI = '/app/__denk-kabuk-listesi'
const H_ALINDI = 'x-denk-alindi'
const H_SAHIP = 'x-denk-sahip'
const H_CEVRIMDISI = 'x-denk-cevrimdisi'
const H_GECERLI_SON = 'x-denk-gecerli-son'
/** Son çevrimiçi kimlik doğrulamasından sonra çevrimdışı açılışın geçerli olduğu süre (KAPI kararı B1: 24 saat). */
const CEVRIMDISI_KIMLIK_SURESI_MS = 24 * 60 * 60 * 1000
const BAGLANIN = 'Şirket ağına bağlı değilsiniz. Şirket ağına bağlanıp giriş yapın.'
const SURE_DOLDU = 'Çevrimdışı erişim süresi doldu (son çevrimiçi girişten 24 saat). Şirket ağına bağlanıp giriş yapın.'

/** Önbelleğe girebilen okuma uçları (izin listesi — bilinmeyen uç girmez). */
const VERI_ONEKLERI = ['/api/analytics/', '/api/orders/', '/api/suppliers/', '/api/quotes/', '/api/categories/', '/api/capabilities']

function veriUygunMu(url, method) {
  if (method !== 'GET') return false
  if (url.origin !== self.location.origin) return false
  const p = url.pathname
  if (p.startsWith('/api/auth/')) return false
  if (p.startsWith('/api/export/') || p.includes('/export/') || p.includes('/export.')) return false
  return VERI_ONEKLERI.some((o) => p === o.replace(/\/$/, '') || p.startsWith(o))
}

function veriAnahtari(url) {
  return url.pathname + url.search
}

async function veriyiSil() {
  await caches.delete(VERI)
}

async function sahipOku() {
  const c = await caches.open(VERI)
  const r = await c.match(SAHIP_ANAHTARI)
  if (!r) return null
  try {
    const s = await r.json()
    return s && typeof s.id === 'number' && typeof s.username === 'string' ? s : null
  } catch {
    return null
  }
}

async function sahipKaydet(s) {
  const c = await caches.open(VERI)
  await c.put(SAHIP_ANAHTARI, new Response(JSON.stringify(s), { headers: { 'content-type': 'application/json' } }))
}

/** Çevrimdışı erişim geçerli mi? Geçerliyse bitiş zamanı (ms), değilse null. */
function cevrimdisiGecerliSon(s, simdi) {
  if (!s || s.must_change_password !== false || typeof s.dogrulandi !== 'number') return null
  // Cihaz saati geri alınmış (son doğrulamadan ya da cihazın son gördüğü zamandan önce) → güvenilmez: erişim yok.
  const altSinir = Math.max(s.dogrulandi, typeof s.sonGorulen === 'number' ? s.sonGorulen : 0)
  if (simdi < altSinir) return null
  const son = s.dogrulandi + CEVRIMDISI_KIMLIK_SURESI_MS
  return simdi <= son ? son : null
}

/** Çevrimdışı erişimde görülen en ileri zamanı kaydeder (saat geri alma tespiti; yalnız ileri gider). */
async function sonGorulenYaz(s, simdi) {
  if (!s || (typeof s.sonGorulen === 'number' && s.sonGorulen >= simdi)) return
  await sahipKaydet({ ...s, sonGorulen: simdi })
}

/** Sayfanın bildirdiği kullanıcı (Shell açılınca). Farklı kişiyse önceki kişinin verisi silinir. */
async function sahipYaz(k) {
  const onceki = await sahipOku()
  const ayni = onceki && onceki.id === k.id
  if (!ayni) await veriyiSil()
  const must = k.must_change_password !== false
  if (must) await veriyiSil()
  await sahipKaydet({
    id: k.id,
    username: k.username,
    role: k.role === 'admin' ? 'admin' : 'viewer',
    must_change_password: must,
    // doğrulama zamanı YALNIZ SW'nin gördüğü çevrimiçi /me'den gelir; sayfa bildirimi süre uzatmaz
    dogrulandi: ayni && !must ? (onceki.dogrulandi ?? null) : null,
    // saat geri alma tespiti sayfa bildirimiyle sıfırlanmaz
    sonGorulen: ayni && !must ? onceki.sonGorulen : undefined,
  })
}

async function bildir(mesaj) {
  if (!self.clients || typeof self.clients.matchAll !== 'function') return
  const list = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
  for (const c of list) c.postMessage({ tur: 'denk-baglanti', ...mesaj })
}

function hataYaniti(status, detail) {
  return new Response(JSON.stringify({ detail }), {
    status,
    headers: { 'content-type': 'application/json', [H_CEVRIMDISI]: '1' },
  })
}

async function veriIstegi(req, url) {
  const anahtar = veriAnahtari(url)
  const istekSahibi = await sahipOku() // yanıt bu kişiye aittir (istek sürerken çıkış/giriş olabilir)
  let res
  try {
    res = await fetch(req)
  } catch {
    const sahip = await sahipOku()
    const simdi = Date.now()
    const gecerliSon = cevrimdisiGecerliSon(sahip, simdi)
    if (sahip && gecerliSon === null && sahip.must_change_password === false && typeof sahip.dogrulandi === 'number') {
      await veriyiSil() // süre doldu ya da saat geri alındı: cihazdaki kopya da gider
    }
    if (gecerliSon !== null) await sonGorulenYaz(sahip, simdi)
    const c = await caches.open(VERI)
    const hit = gecerliSon !== null ? await c.match(anahtar) : undefined
    if (hit && hit.headers.get(H_SAHIP) === String(sahip.id)) {
      const alindi = Number(hit.headers.get(H_ALINDI)) || null
      void bildir({ durum: 'cevrimdisi', anahtar, alindi, gecerliSon })
      const h = new Headers(hit.headers)
      h.set(H_CEVRIMDISI, '1')
      h.set(H_GECERLI_SON, String(gecerliSon))
      return new Response(await hit.blob(), { status: 200, headers: h })
    }
    void bildir({ durum: 'cevrimdisi', anahtar, alindi: null, gecerliSon })
    return hataYaniti(503, 'Sunucuya ulaşılamıyor ve bu veri cihazdaki son kopyada yok.')
  }
  const ct = res.headers.get('content-type') || ''
  if (res.status === 200 && ct.includes('application/json')) {
    void bildir({ durum: 'cevrimici', anahtar })
    const sahip = await sahipOku()
    const ayniKisi = istekSahibi && sahip && istekSahibi.id === sahip.id
    if (ayniKisi && sahip.must_change_password === false) {
      const h = new Headers(res.headers)
      h.set(H_ALINDI, String(Date.now()))
      h.set(H_SAHIP, String(sahip.id))
      const body = await res.clone().blob()
      const c = await caches.open(VERI)
      await c.put(anahtar, new Response(body, { status: 200, headers: h }))
    }
  }
  return res
}

async function meIstegi(req) {
  let res
  try {
    res = await fetch(req)
  } catch {
    const sahip = await sahipOku()
    const simdi = Date.now()
    const gecerliSon = cevrimdisiGecerliSon(sahip, simdi)
    if (gecerliSon === null) {
      if (sahip) await veriyiSil() // süresi dolmuş / şifre kapısında / doğrulanmamış sahip: veri cihazda kalmaz
      void bildir({ durum: 'cevrimdisi', anahtar: null, alindi: null, gecerliSon: null })
      return hataYaniti(503, sahip && typeof sahip.dogrulandi === 'number' && sahip.must_change_password === false ? SURE_DOLDU : BAGLANIN)
    }
    await sonGorulenYaz(sahip, simdi)
    void bildir({ durum: 'cevrimdisi', anahtar: null, alindi: null, gecerliSon })
    return new Response(
      JSON.stringify({ id: sahip.id, username: sahip.username, role: sahip.role, must_change_password: sahip.must_change_password }),
      { status: 200, headers: { 'content-type': 'application/json', [H_CEVRIMDISI]: '1', [H_GECERLI_SON]: String(gecerliSon) } },
    )
  }
  if (res.status === 401) {
    await veriyiSil() // oturum yok: önceki oturumun verisi silinir; 401 OLDUĞU GİBİ döner
    return res
  }
  if (res.status === 200) {
    try {
      const me = await res.clone().json()
      if (me && me.girisli === false) {
        await veriyiSil() // oturum yoklaması "oturum yok" (Tur 18E6) = 401 ile aynı: önceki oturumun verisi silinir
      } else if (me && typeof me.id === 'number' && typeof me.username === 'string') {
        const onceki = await sahipOku()
        const must = me.must_change_password !== false
        if (!onceki || onceki.id !== me.id || must) await veriyiSil()
        await sahipKaydet({
          id: me.id,
          username: me.username,
          role: me.role === 'admin' ? 'admin' : 'viewer',
          must_change_password: must,
          dogrulandi: must ? null : Date.now(),
        })
      }
    } catch {
      /* gövde çözülemedi: sahip değişmez */
    }
  }
  return res
}

async function oturumDegisimi(req) {
  await veriyiSil() // giriş/çıkış: istek sunucuya ulaşsın ulaşmasın cihazdaki veri silinir
  return fetch(req)
}

/** index.html'in ve css dosyalarının gösterdiği güncel derleme dosyaları. */
async function kabukListesi(html, c) {
  const set = new Set()
  const re = /(?:src|href)="(\/app\/[^"]+)"/g
  let m
  while ((m = re.exec(html)) !== null) set.add(m[1])
  for (const u of [...set]) {
    if (!u.endsWith('.css')) continue
    try {
      let r = await c.match(u)
      if (!r) {
        r = await fetch(u)
        if (r.ok) await c.put(u, r.clone())
      }
      const css = await r.text()
      const ure = /url\(\s*['"]?([^'")]+)['"]?\s*\)/g
      let k
      while ((k = ure.exec(css)) !== null) {
        if (k[1].startsWith('data:')) continue
        set.add(new URL(k[1], new URL(u, self.location.origin)).pathname)
      }
    } catch {
      /* css okunamadı: yalnız index listesi */
    }
  }
  return set
}

/** Kabuğu güncel derlemeye göre kurar: listedeki dosyalar önbelleğe, listede olmayan eski /app/assets/* silinir. */
async function kabuguKur(html) {
  const c = await caches.open(KABUK)
  const liste = await kabukListesi(html, c)
  await Promise.all(
    [...liste].map(async (u) => {
      if (await c.match(u)) return
      try {
        const r = await fetch(u)
        if (r.ok) await c.put(u, r)
      } catch {
        /* sonraki açılışta */
      }
    }),
  )
  for (const req of await c.keys()) {
    const p = new URL(typeof req === 'string' ? req : req.url, self.location.origin).pathname
    if (p.startsWith('/app/assets/') && !liste.has(p)) await c.delete(req)
  }
  await c.put(KABUK_LISTESI, new Response(JSON.stringify([...liste]), { headers: { 'content-type': 'application/json' } }))
}

async function kabukIstegi(req) {
  const c = await caches.open(KABUK)
  try {
    const res = await fetch(req)
    if (res.ok) {
      const html = await res.clone().text()
      const eski = await c.match(TABAN)
      const eskiHtml = eski ? await eski.text() : null
      await c.put(TABAN, res.clone())
      if (eskiHtml !== html) void kabuguKur(html).catch(() => undefined)
    }
    return res
  } catch {
    const hit = await c.match(TABAN)
    return hit || Response.error()
  }
}

async function varlikIstegi(req, url) {
  const c = await caches.open(KABUK)
  if (url.pathname.startsWith('/app/assets/')) {
    const hit = await c.match(req)
    if (hit) return hit
  }
  try {
    const res = await fetch(req)
    if (res.ok) await c.put(req, res.clone())
    return res
  } catch {
    const hit = await c.match(req)
    return hit || Response.error()
  }
}

async function kabuguHazirla() {
  const res = await fetch(TABAN, { cache: 'no-cache' })
  if (!res.ok) return
  const html = await res.clone().text()
  const c = await caches.open(KABUK)
  await c.put(TABAN, res)
  await kabuguKur(html)
}

self.addEventListener('install', (e) => {
  e.waitUntil(kabuguHazirla().catch(() => undefined).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('denk-') && k !== KABUK && k !== VERI).map((k) => caches.delete(k))))
      .then(() => self.clients && self.clients.claim && self.clients.claim()),
  )
})

self.addEventListener('message', (e) => {
  const d = e.data || {}
  if (d.tur === 'denk-sahip' && d.kullanici && typeof d.kullanici.id === 'number') e.waitUntil(sahipYaz(d.kullanici))
  else if (d.tur === 'denk-temizle') e.waitUntil(veriyiSil())
})

self.addEventListener('fetch', (e) => {
  const req = e.request
  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return
  const p = url.pathname
  if (req.method === 'POST' && (p === '/api/auth/logout' || p === '/api/auth/login')) {
    e.respondWith(oturumDegisimi(req))
    return
  }
  if (req.method === 'GET' && p === '/api/auth/me') {
    e.respondWith(meIstegi(req))
    return
  }
  if (veriUygunMu(url, req.method)) {
    e.respondWith(veriIstegi(req, url))
    return
  }
  if (p.startsWith('/api/')) return // kimlik, dışa aktarma, ayar, içe aktarma: dokunulmaz
  if (req.method !== 'GET' || !p.startsWith(TABAN)) return
  if (req.mode === 'navigate') {
    e.respondWith(kabukIstegi(req))
    return
  }
  e.respondWith(varlikIstegi(req, url))
})

// Birim testleri için politika yüzeyi (davranışı değiştirmez).
self.denkSW = { veriUygunMu, KABUK, VERI, SAHIP_ANAHTARI, H_ALINDI, H_SAHIP, H_CEVRIMDISI, H_GECERLI_SON, CEVRIMDISI_KIMLIK_SURESI_MS }
