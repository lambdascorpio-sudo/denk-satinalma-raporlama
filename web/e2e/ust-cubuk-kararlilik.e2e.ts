import { expect, test, type APIRequestContext, type Page, type PlaywrightWorkerArgs } from '@playwright/test'
import { writeFileSync } from 'node:fs'
import { ADMIN, essiz } from './yardimci'

// Tur 38 menü kararlılığı (karar, canlı): "menü kapanıp açılıyor, aynı çözünürlükte sayfadan sayfaya değişiyor".
// Üst çubuk kademesi (düz / sık / dar) ve gezinme görünümü aynı pencere genişliğinde ve aynı oturumda TÜM sayfalarda
// aynı olmalı; sayfa geçişinden sonraki 2 sn içinde çubuk hiç değişmemeli (titreşim yok). Geçiş uygulama içi
// (yönlendirici) yapılır — gerçek kullanımda olduğu gibi kabuk yeniden kurulmaz.
const SAYFALAR = ['/app/ozet', '/app/siparisler', '/app/tedarikciler', '/app/analizler', '/app/raporlar', '/app/yonetici', '/app/ayarlar']

interface Olcum {
  yol: string
  imza: string
  degisim: number
  imzalar: string[]
}

/** Uygulama içi geçiş + 2 sn boyunca her animasyon karesinde imza; kaç kez değiştiği ve son imza. */
async function gecVeIzle(p: Page, yol: string): Promise<Olcum> {
  const r = await p.evaluate(
    async (yol) => {
      // Çubuk imzası: kademe + grup sayısı + etkin OLMAYAN grupların görünümü (açık öğeler mi düğme mi). Etkin grubun
      // görünümü kademeden çıkar (ui.css); hangi grubun etkin olduğu — ya da hiç olmadığı (Ayarlar) — sayfaya bağlıdır.
      const imza = (): string => {
        const bar = document.querySelector('.dui-topbar')
        if (!bar) return 'cubuk-yok'
        const kademe = bar.classList.contains('dui-topbar--dar') ? 'dar' : bar.classList.contains('dui-topbar--sik') ? 'sik' : 'duz'
        const gor = (e: Element | null) => !!e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().width > 0
        const gruplar = [...bar.querySelectorAll('.dui-navgroup')]
        const diger = gruplar
          .filter((g) => !g.classList.contains('dui-navgroup--on'))
          .map((g) => (gor(g.querySelector('.dui-navgroup__inline')) ? 'acik' : gor(g.querySelector('.dui-navgroup__btn')) ? 'dugme' : 'yok'))
        return `${kademe}|${gruplar.length}|${[...new Set(diger)].sort().join(',')}`
      }
      const kare = () => new Promise<void>((ok) => requestAnimationFrame(() => ok()))
      const once = imza()
      const imzalar = [once]
      history.pushState({}, '', yol)
      dispatchEvent(new PopStateEvent('popstate'))
      const bitis = performance.now() + 2000
      let son = once
      let degisim = 0
      while (performance.now() < bitis) {
        await kare()
        const s = imza()
        if (s !== son) {
          degisim++
          imzalar.push(s)
          son = s
        }
      }
      return { imza: son, degisim, imzalar }
    },
    yol,
  )
  return { yol, ...r }
}

async function tur(p: Page, w: number): Promise<Olcum[]> {
  await p.setViewportSize({ width: w, height: 800 })
  await p.goto(SAYFALAR[SAYFALAR.length - 1])
  await expect(p.locator('main').first()).toBeVisible()
  await p.waitForLoadState('networkidle')
  const sonuc: Olcum[] = []
  // iki tam tur: ilk turda veriler önbelleğe girer, ikinci tur önbellekli geçişi ölçer — ikisi de kararlı olmalı
  for (let i = 0; i < 2; i++) for (const yol of SAYFALAR) sonuc.push(await gecVeIzle(p, yol))
  return sonuc
}

function dogrula(olcumler: Olcum[], etiket: string) {
  const imzalar = [...new Set(olcumler.map((o) => o.imza))]
  const salinan = olcumler.filter((o) => o.degisim > 0).map((o) => `${o.yol}: ${o.imzalar.join(' → ')}`)
  expect(salinan, `${etiket}: sayfa geçişinde çubuk değişti`).toEqual([])
  expect(imzalar, `${etiket}: sayfalar arası çubuk durumu farklı`).toHaveLength(1)
}

// Tanı tablosu (kalıcı test değil): UST_CUBUK_TABLO=<dosya.json> verilirse 5 genişlik × 7 sayfa ölçülür, dosyaya yazılır.
test('üst çubuk tanı tablosu', async ({ page }) => {
  test.skip(!process.env.UST_CUBUK_TABLO, 'yalnız tanı için')
  test.setTimeout(300_000)
  const tablo: Record<string, Olcum[]> = {}
  for (const w of [1280, 1366, 1440, 1536, 1920]) tablo[w] = await tur(page, w)
  writeFileSync(process.env.UST_CUBUK_TABLO!, JSON.stringify(tablo, null, 1))
})

for (const w of [1280, 1440]) {
  test(`üst çubuk kararlılığı · yönetici @${w}`, async ({ page }) => {
    test.setTimeout(120_000)
    dogrula(await tur(page, w), `yönetici @${w}`)
  })
}

// Tur 62-C: koşu kopyasına özel ad (eşzamanlı/tekrar koşu birbirinin izleyicisini silmesin); uzunluk eski 'e2e-cubuk-izleyici'
// ile AYNI (18 karakter) — ölçülen yerleşim değişmesin. essiz() en az 9 karakter; son 8'i (zaman + rastgele) alınır.
const IZLEYICI = `e2e-cubuk-${essiz().slice(-8)}`
const GECICI = 'E2E-Gecici-Sifre-2026!uc'
const YENI = 'E2E-Yeni-Sifre-2026!ucz'

async function izleyiciSil(api: APIRequestContext) {
  const r = await api.get('/api/auth/users')
  expect(r.status()).toBe(200)
  for (const u of ((await r.json()) as { id: number; username: string }[]).filter((x) => x.username === IZLEYICI))
    expect((await api.delete(`/api/auth/users/${u.id}`)).status()).toBe(200)
}

// Tur 62-C: izleyici KENDİ yönetici oturumuyla kurulur/silinir. Ortak oturum (storageState) eşzamanlı yetki.e2e'nin
// "profille önizle"sine girince sunucu önizlemeyi oturum anahtarına bağladığından yönetim uçları 403 döner — finally'deki
// silme "users.filter is not a function" ile çöküp vakanın asıl hatasını örtüyordu (62-B tam koşu izi: GET users 403).
async function yoneticiOturumu(playwright: PlaywrightWorkerArgs['playwright'], baseURL: string | undefined): Promise<APIRequestContext> {
  const api = await playwright.request.newContext({ baseURL })
  expect((await api.post('/api/auth/login', { data: { username: ADMIN.kullanici, password: ADMIN.sifre } })).status()).toBe(200)
  return api
}

test('üst çubuk kararlılığı · izleyici @1280/1440', async ({ browser, baseURL, playwright }) => {
  test.setTimeout(180_000)
  const api = await yoneticiOturumu(playwright, baseURL)
  await izleyiciSil(api)
  try {
    const p = (await (await api.get('/api/auth/profiller')).json()) as { profiller: { id: number; yerlesik: string | null }[] }
    const izleyici = p.profiller.find((x) => x.yerlesik === 'izleyici')!
    const ur = await api.post('/api/auth/users', { data: { username: IZLEYICI, password: GECICI, role: 'viewer', profile_id: izleyici.id } })
    expect(ur.status()).toBe(200)
    const ctx = await browser.newContext({ baseURL, viewport: { width: 1280, height: 800 } })
    try {
      expect((await ctx.request.post('/api/auth/login', { data: { username: IZLEYICI, password: GECICI } })).status()).toBe(200)
      expect((await ctx.request.post('/api/auth/change-password', { data: { old_password: GECICI, new_password: YENI } })).status()).toBe(200)
      const iz = await ctx.newPage()
      for (const w of [1280, 1440]) dogrula(await tur(iz, w), `izleyici @${w}`)
    } finally {
      await ctx.close()
    }
  } finally {
    try {
      await izleyiciSil(api)
    } finally {
      await api.dispose()
    }
  }
})
