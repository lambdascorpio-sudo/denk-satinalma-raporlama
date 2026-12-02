import { expect, test, type APIRequestContext, type Browser, type Page } from '@playwright/test'
import { essiz } from './yardimci'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

/**
 * Tur 32-C (DENETIM-32A bulgu 2): ekran kapısı uç bazında daraltıldı — KPI/trend/risk/uyum/karne listesi yalnız kendi
 * ekranlarına; kayıt çekmecesi zinciri onu açan ekranların birleşimine. Bu test arayüzün daralmadan sonra 403'e düşen
 * bir uç ÇAĞIRMADIĞINI kanıtlar: yalnız-Ekip, yalnız-Siparişler, yalnız-Özet profilleriyle sayfa + çekmece zinciri açılır,
 * hiçbir /api isteği 403 dönmez, konsolda 403 yok. Tohum UYDURMA (ekip_tohum.py), kullanıcı/profil test içinde sökülür.
 */
const SIFRE = 'E2E-Gecici-Sifre-2026!x'
const YENI = 'E2E-Yeni-Sifre-2026!yz'
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil') =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'ekip_tohum.py'), db(), kip]).toString()) as { kisi: number; siparis: number }

test.beforeAll(() => {
  tohum('ekle')
})
test.afterAll(() => {
  tohum('sil')
})

// Tur 62-B (BORC B12): ad koşu kopyasına özgü — paralel/tekrar kopyalar birbirinin kullanıcı/profilini silmez.
const ESSIZ = essiz()
const ad = (ekran: string) => `e2e-tek-${ekran}-${ESSIZ}`
const profilAdi = (ekran: string) => `E2E tek ekran ${ekran} ${ESSIZ}`

async function temizle(api: APIRequestContext, ekran: string) {
  const users = (await (await api.get('/api/auth/users')).json()) as { id: number; username: string }[]
  for (const u of users.filter((x) => x.username === ad(ekran))) await api.delete(`/api/auth/users/${u.id}`)
  const p = (await (await api.get('/api/auth/profiller')).json()) as { profiller: { id: number; ad: string }[] }
  for (const x of p.profiller.filter((y) => y.ad === profilAdi(ekran))) await api.delete(`/api/auth/profiller/${x.id}`)
}

/** İlk siparişin kimliği ve tedarikçisi (yönetici oturumuyla). */
async function ornekSiparis(api: APIRequestContext): Promise<{ oid: number; sid: number }> {
  const j = (await (await api.get('/api/orders/', { params: { page_size: 50 } })).json()) as Record<string, unknown>
  const satirlar = (Object.values(j).find((v) => Array.isArray(v)) ?? []) as { id: number; supplier_id: number | null }[]
  const o = satirlar.find((s) => s.supplier_id != null)
  expect(o, 'tedarikçili sipariş').toBeTruthy()
  return { oid: o!.id, sid: o!.supplier_id! }
}

type Oturum = { page: Page; hatalar: string[]; kapat: () => Promise<void> }

async function tekEkranliOturum(api: APIRequestContext, browser: Browser, baseURL: string, ekran: string, ekranlar: string[]): Promise<Oturum> {
  await temizle(api, ekran)
  const pr = await api.post('/api/auth/profiller', {
    data: { ad: profilAdi(ekran), aciklama: null, tum_firmalar: true, firmalar: [], kurallar: [], ekranlar },
  })
  expect(pr.status()).toBe(200)
  const pid = ((await pr.json()) as { id: number }).id
  expect((await api.post('/api/auth/users', { data: { username: ad(ekran), password: SIFRE, role: 'viewer', profile_id: pid } })).status()).toBe(200)
  const ctx = await browser.newContext({ baseURL, viewport: { width: 1440, height: 900 } })
  expect((await ctx.request.post('/api/auth/login', { data: { username: ad(ekran), password: SIFRE } })).status()).toBe(200)
  expect((await ctx.request.post('/api/auth/change-password', { data: { old_password: SIFRE, new_password: YENI } })).status()).toBe(200)
  const page = await ctx.newPage()
  const hatalar: string[] = []
  page.on('response', (r) => {
    if (r.url().includes('/api/') && r.status() === 403) hatalar.push(`403 ${r.request().method()} ${new URL(r.url()).pathname}`)
  })
  page.on('console', (m) => {
    if (m.type() === 'error' && /403/.test(m.text())) hatalar.push(`konsol: ${m.text()}`)
  })
  return {
    page,
    hatalar,
    kapat: async () => {
      await ctx.close()
      await temizle(api, ekran)
    },
  }
}

async function sakinlesince(page: Page) {
  await page.waitForLoadState('networkidle')
}

test('yalnız-Ekip profili: Ekip → kişi çekmecesi → İşler → sipariş → tedarikçi; 403 yok', async ({ page: admin, browser, baseURL }) => {
  const { oid, sid } = await ornekSiparis(admin.request)
  const o = await tekEkranliOturum(admin.request, browser, baseURL!, 'ekip', ['ekip', 'ekip.kisi', 'kisi.satinalmaci_adi']) // Tur 53-P5: satınalmacı adı ayrı izin; kapalı rol aşağıdaki Tur 61-H vakasında
  try {
    const p = o.page
    await p.goto('/app/ekip')
    const tablo = p.getByRole('grid', { name: /Kişiler/ })
    await expect(tablo).toBeVisible()
    await tablo.getByTestId('kisi-ad').filter({ hasText: 'Deneme Kurt' }).click()
    await p.getByRole('tablist', { name: 'Kişi sekmeleri' }).getByRole('tab', { name: /İşler/ }).click()
    const isler = p.getByRole('grid', { name: 'Kişinin işleri' })
    await isler.getByRole('button', { name: /E2E-SIP-/ }).first().click()
    await expect(p).toHaveURL(/cekmece=siparis/)
    await sakinlesince(p)
    // zincirin devamı: sipariş → tedarikçi (kişi çekmecesiyle üçü sığmaz, tedarikçi çipe iner → kişi çekmecesiz aç);
    // karne tedarikçinin kendi karnesinden, KPI / karne listesi istenmez
    await p.goto(`/app/ekip?cekmece=${encodeURIComponent(`siparis:${oid}`)}&cekmece=${encodeURIComponent(`tedarikci:${sid}`)}`)
    await tedarikciOzetVeKarne(p)
    await sakinlesince(p)
    expect(o.hatalar).toEqual([])
  } finally {
    await o.kapat()
  }
})

/**
 * Tur 61-H (DOGRULAMA-61B Ş2): Ekip açık, kişi verisi açık, SATINALMACI ADI KAPALI rol. Sunucu satınalmacı rolünün kişi
 * uçlarını 403 + neden verir (Tur 53-P6 kararı: sessiz boş liste yok). Arayüz o ucu ÇAĞIRMAZ: Ekip açılır (Talepçi),
 * Satınalmacı sekmesi kilitli + neden; hiçbir yanıt/ekranda satınalmacı adı yok, 403 yok.
 */
test('Ekip açık, satınalmacı adı kapalı: Ekip açılır, Satınalmacı sekmesi kilitli + neden; 403 yok, ad yok', async ({ browser, baseURL, page: admin }) => {
  const o = await tekEkranliOturum(admin.request, browser, baseURL!, 'ekip-adsiz', ['ekip', 'ekip.kisi'])
  try {
    const p = o.page
    await p.goto('/app/ekip')
    await sakinlesince(p)
    const roller = p.getByRole('tablist', { name: 'Rol' })
    await expect(roller.getByRole('tab', { name: /Talepçi/ })).toHaveAttribute('aria-selected', 'true')
    await expect(p.getByText('Bu görünüm için yetkiniz yok')).toHaveCount(0)
    await expect(p.getByText('Ekip alınamadı')).toHaveCount(0)
    await roller.getByRole('tab', { name: /Satınalmacı/ }).click()
    await expect(p).toHaveURL(/rol=satinalmaci/)
    await expect(p.getByTestId('satinalmaci-kilidi')).toContainText('Bu rol satınalmacı adlarını görmez')
    await sakinlesince(p)
    // satınalmacı adları (ekip_tohum) hiçbir yerde yok
    await expect(p.locator('body')).not.toContainText(/Deneme Kurt|Ornek Satinalmaci|DKURT/)
    // kişi bağlantısı (adres çubuğundan) da satınalmacı ucunu çağırmaz
    await p.goto('/app/ekip?rol=satinalmaci&kisi=x')
    await sakinlesince(p)
    await expect(p.getByTestId('satinalmaci-kilidi')).toBeVisible()
    expect(o.hatalar).toEqual([])
  } finally {
    await o.kapat()
  }
})

// Tur 62-B (BORC B12): talep tohumu iç try'dan ÖNCE yazılıyor — oturum kurulumu kırmızı olursa finally'ye varılmaz ve
// talep ortak DB'de kalırdı. Kalan tohum vaka sonunda geri alınır.
// Tur 62-C: talep no bu dosyaya özel (talep-cekmece 'E2E-TALEP-36B' kullanır; eşzamanlı koşuda biri ötekinin tohumunu
// siliyordu) ve sipariş kalemine BAĞLANMAZ — vaka yalnız talep çekmecesini açar, talep-cekmece'nin kalem bağına dokunmaz.
const TALEP_ARG = ['E2E-TALEP-62C', 'baglama']
let talepTohumlu = false
test.afterEach(() => {
  if (talepTohumlu) execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'talep_tohum.py'), db(), 'sil', ...TALEP_ARG])
  talepTohumlu = false
})

/**
 * Tur 61-H ek: satınalmacı adı kapalı rolde Ekip'e giden DİĞER yollar — talep çekmecesindeki talep eden bağlantısı, kişi
 * çekmecesindeki "… olarak N kayıtta" rol bağlantıları, arama "kişi" sonucu. Hiçbiri 403'e / hata kutusuna düşmez;
 * Satınalmacı rolüne giden bağlantı çizilmez (kilit + neden). Talep eden = satınalmacı tohumundaki "Deneme Kurt" (iki rol).
 */
test('satınalmacı adı kapalı: talep çekmecesi → kişi, kişi çekmecesi rol bağlantıları, arama kişi sonucu; 403 yok', async ({ browser, baseURL, page: admin }) => {
  const py = process.env.E2E_PYTHON ?? 'python'
  const t = JSON.parse(execFileSync(py, [join(import.meta.dirname, 'talep_tohum.py'), db(), 'ekle', ...TALEP_ARG]).toString()) as { talep: number; talep_no: string }
  talepTohumlu = true
  execFileSync(py, ['-c', 'import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute("UPDATE requisitions SET requestor=? WHERE id=?", ("Deneme Kurt", int(sys.argv[2]))); c.commit()', db(), String(t.talep)])
  const o = await tekEkranliOturum(admin.request, browser, baseURL!, 'ekip-adsiz-yol', ['ekip', 'ekip.kisi', 'siparisler'])
  try {
    const p = o.page
    const hataYok = async () => {
      await sakinlesince(p)
      await expect(p.getByText(/Bu görünüm için yetkiniz yok|alınamadı/)).toHaveCount(0)
    }
    // 1) talep çekmecesi → talep eden → Ekip (Talepçi) kişi çekmecesi
    await p.goto(`/app/siparisler?cekmece=${encodeURIComponent(`talep:${t.talep}`)}`)
    const talep = p.locator('.dui-drawer').filter({ has: p.locator('h2.dui-drawer__title', { hasText: `Talep ${t.talep_no}` }) })
    await expect(talep).toBeVisible()
    await talep.getByRole('button', { name: 'Deneme Kurt' }).first().click()
    await expect(p).toHaveURL(/\/app\/ekip\?.*rol=talepci.*kisi=/)
    const kisi = p.locator('.dui-drawer').filter({ hasText: 'Talepçi' }).last()
    await expect(kisi).toBeVisible()
    await hataYok()
    // 2) kişi çekmecesi + Ekip tablosu: Satınalmacı rolüne bağlantı yok (varsa kilitli + neden)
    await expect(p.getByRole('button', { name: /Satınalmacı (olarak|·)/ })).toHaveCount(0)
    const kilitler = p.locator('.dui-badge, [class*=status]').filter({ hasText: /Satınalmacı (olarak|·)/ })
    for (const k of await kilitler.all()) await expect(k).toContainText('Bu rol satınalmacı adlarını görmez')
    // 3) arama "kişi" sonucu → Ekip
    await p.goto('/app/ara')
    await p.getByTestId('ara-kutu').fill('kişi: deneme')
    const kisiSonuc = p.getByTestId('ara-kisi')
    await expect(kisiSonuc).toContainText('Deneme Kurt')
    await expect(kisiSonuc).not.toContainText('Satınalmacı')
    await kisiSonuc.locator('button.dui-touchrow').first().click()
    await expect(p).toHaveURL(/\/app\/ekip\?.*kisi=/)
    await expect(p).not.toHaveURL(/rol=satinalmaci/)
    await hataYok()
    expect(o.hatalar).toEqual([])
  } finally {
    await o.kapat()
    execFileSync(py, [join(import.meta.dirname, 'talep_tohum.py'), db(), 'sil', ...TALEP_ARG])
    talepTohumlu = false
  }
})

/**
 * Tur 36-C (Mesaj 25 r2): tedarikçi Özet'i üst şerit + aylık harcama (KPI/zenginlik uçları dahil) — 403 yok; karne 5 boyutu
 * Karne sekmesinde (tedarikçinin kendi karnesinden, KPI / karne listesi istenmez).
 */
async function tedarikciOzetVeKarne(p: Page) {
  const ted = p.locator('.dui-drawer').filter({ has: p.getByRole('group', { name: 'Tedarikçi üst şerit' }) })
  await expect(ted).toBeVisible()
  await sakinlesince(p)
  await ted.getByRole('tab', { name: /^Karne/ }).click()
  await expect(p.getByTestId('karne-boyutlar')).toBeVisible()
}

test('yalnız-Siparişler profili: liste → sipariş çekmecesi → tedarikçi çekmecesi; 403 yok', async ({ page: admin, browser, baseURL }) => {
  const { oid, sid } = await ornekSiparis(admin.request)
  const o = await tekEkranliOturum(admin.request, browser, baseURL!, 'siparisler', ['siparisler'])
  try {
    const p = o.page
    await p.goto('/app/siparisler')
    await expect(p.getByRole('navigation', { name: 'Ana gezinme' }).getByRole('link', { name: /Siparişler/ })).toBeVisible()
    await sakinlesince(p)
    await p.goto(`/app/siparisler?cekmece=${encodeURIComponent(`siparis:${oid}`)}&cekmece=${encodeURIComponent(`tedarikci:${sid}`)}`)
    await tedarikciOzetVeKarne(p)
    await sakinlesince(p)
    expect(o.hatalar).toEqual([])
  } finally {
    await o.kapat()
  }
})

test('yalnız-Özet profili: Özet + tedarikçi çekmecesi; 403 yok', async ({ page: admin, browser, baseURL }) => {
  const { sid } = await ornekSiparis(admin.request)
  const o = await tekEkranliOturum(admin.request, browser, baseURL!, 'ozet', ['ozet'])
  try {
    const p = o.page
    await p.goto('/app/ozet')
    await expect(p).toHaveURL(/\/app\/ozet/)
    await sakinlesince(p)
    await p.goto(`/app/ozet?cekmece=${encodeURIComponent(`tedarikci:${sid}`)}`)
    await tedarikciOzetVeKarne(p)
    await sakinlesince(p)
    expect(o.hatalar).toEqual([])
  } finally {
    await o.kapat()
  }
})
