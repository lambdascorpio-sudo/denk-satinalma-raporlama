import { expect, test, type APIRequestContext, type BrowserContext, type Page, type PlaywrightWorkerArgs } from '@playwright/test'
import { ADMIN, essiz, yatayTasma } from './yardimci'

// 18E3 madde 4 (B3): ana sayfalarda yatay taşma 0 — 1280 / 1440 / 390.
// Tur 37-M: 1366 eklendi; izleyici oturumu da ölçülür (yönetici oturumunda üst çubukta fazladan "Yönetici" grubu var —
// 37-J'de /app/analizler @1280 7 px taşıyordu). Kullanıcı menüsü düğmesi de görünür genişliğin içinde kalmalı.
const SAYFALAR = ['/app/ozet', '/app/siparisler', '/app/urunler', '/app/tedarikciler', '/app/teklifler', '/app/bulgular',
  '/app/analizler', '/app/risk', '/app/ayarlar', '/app/iceri-aktar', '/app/raporlar']
const GENISLIK = [
  { ad: '1280', w: 1280, h: 800, telefon: false },
  { ad: '1366', w: 1366, h: 768, telefon: false },
  { ad: '1440', w: 1440, h: 900, telefon: false },
  { ad: '390', w: 390, h: 844, telefon: true },
]

/** kullanıcı menüsü düğmesinin sağ kenarı görünür genişliği aşan px (masaüstü; düğme yoksa 0) */
const menuTasma = (p: Page): Promise<number> =>
  p.evaluate(() => {
    const b = document.querySelector('.dui-usermenu__btn')?.getBoundingClientRect()
    return b ? Math.max(0, Math.ceil(b.right - document.documentElement.clientWidth)) : 0
  })

async function olc(page: Page, yol: string) {
  await page.goto(yol)
  await expect(page.locator('main').first()).toBeVisible()
  await page.waitForLoadState('networkidle')
  await expect.poll(() => yatayTasma(page), { timeout: 5_000, message: `${yol} sayfa taşması` }).toBe(0)
  await expect.poll(() => menuTasma(page), { timeout: 5_000, message: `${yol} kullanıcı menüsü` }).toBe(0)
}

for (const g of GENISLIK) {
  test.describe(`yatay taşma ${g.ad}`, () => {
    test.use({ viewport: { width: g.w, height: g.h }, isMobile: g.telefon, hasTouch: g.telefon })
    for (const yol of SAYFALAR) {
      // 390'da İçeri aktar adım çubuğu taşması 18E6'da düzeltildi (208 → 0 px); fixme kaldırıldı (KAPI birleşimi).
      test(`${yol} @${g.ad}`, async ({ page }) => {
        await olc(page, yol)
      })
    }
  })
}

// Tur 62-C: koşu kopyasına özel ad (eşzamanlı/tekrar koşu birbirinin izleyicisini silmesin); uzunluk eski 'e2e-tasma-izleyici'
// ile AYNI (18 karakter) — ölçülen yerleşim değişmesin. essiz() en az 9 karakter; son 8'i (zaman + rastgele) alınır.
const IZLEYICI = `e2e-tasma-${essiz().slice(-8)}`
const GECICI = 'E2E-Gecici-Sifre-2026!ts'
const YENI = 'E2E-Yeni-Sifre-2026!tsz'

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

// Tur 62-C: izleyici ölçümü sayfa başına ayrı vaka (yönetici ölçümleriyle aynı yapı). Eskiden 3 genişlik × 11 sayfa TEK
// vakadaydı: sayfa başı ~2 sn (yüklü makinede 3–5 sn) → 33 ölçüm 60 sn vaka süresini aşıyordu (62-C tekrar koşusu 3/3
// "Test timeout of 60000ms exceeded"; 62-B HEAD'de "tasma:52"). Kullanıcı bir kez kurulur, oturumu vakalara taşınır.
test.describe('yatay taşma · izleyici oturumu', () => {
  let api: APIRequestContext | undefined
  let oturum: Awaited<ReturnType<BrowserContext['storageState']>>
  test.beforeAll(async ({ browser, playwright }, info) => {
    const baseURL = info.project.use.baseURL
    api = await yoneticiOturumu(playwright, baseURL)
    await izleyiciSil(api)
    const p = (await (await api.get('/api/auth/profiller')).json()) as { profiller: { id: number; yerlesik: string | null }[] }
    const izleyici = p.profiller.find((x) => x.yerlesik === 'izleyici')!
    const ur = await api.post('/api/auth/users', { data: { username: IZLEYICI, password: GECICI, role: 'viewer', profile_id: izleyici.id } })
    expect(ur.status()).toBe(200)
    const ctx = await browser.newContext({ baseURL })
    try {
      expect((await ctx.request.post('/api/auth/login', { data: { username: IZLEYICI, password: GECICI } })).status()).toBe(200)
      expect((await ctx.request.post('/api/auth/change-password', { data: { old_password: GECICI, new_password: YENI } })).status()).toBe(200)
      oturum = await ctx.storageState()
    } finally {
      await ctx.close()
    }
  })
  test.afterAll(async () => {
    if (!api) return
    try {
      await izleyiciSil(api)
    } finally {
      await api.dispose()
    }
  })
  for (const w of [1280, 1366, 1440]) {
    for (const yol of SAYFALAR) {
      test(`${yol} @${w}`, async ({ browser, baseURL }) => {
        const ctx = await browser.newContext({ baseURL, storageState: oturum, viewport: { width: w, height: 800 } })
        try {
          await olc(await ctx.newPage(), yol)
        } finally {
          await ctx.close()
        }
      })
    }
  }
})
