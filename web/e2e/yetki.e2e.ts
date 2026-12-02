import { expect, test, type APIRequestContext } from '@playwright/test'
import { ADMIN, essiz } from './yardimci'

/**
 * Tur 32-B (Mesaj 22): yetki profili uçtan uca — profil oluştur → kullanıcıya ata → o kullanıcıyla giriş → menüde yalnız
 * açık ekranlar + kilitli kapsam çipi → kapalı ekrana doğrudan adres → "açık değil" sayfası; yöneticide "Bu profille
 * önizle" aç / Esc ile çık. Tohum UYDURMA ve test içinde kurulup sökülür (ortak e2e tohumu değişmez).
 * Tur 62-C EK: önizleme KENDİ yönetici oturumunda (ayrı tarayıcı bağlamı + giriş) açılır. Sunucu önizlemeyi oturum
 * anahtarına bağlar; eskiden ortak çerezle (storageState) açılıyordu → o sırada eşzamanlı her vakanın yönetim uçları 403
 * alıyor, GET'leri önizlenen profilin verisini görüyordu (62-B tam koşu: ust-cubuk GET /api/auth/users 403).
 */
// Tur 62-B (BORC B12): ad koşu kopyasına özgü — paralel/tekrar kopyalar birbirinin kullanıcı/profilini silmez.
const ESSIZ = essiz()
const PROFIL = `E2E kısıtlı profil ${ESSIZ}`
const KULLANICI = `e2e-kisitli-${ESSIZ}`
const GECICI = 'E2E-Gecici-Sifre-2026!x'
const YENI = 'E2E-Yeni-Sifre-2026!yz'

async function temizle(api: APIRequestContext) {
  const users = (await (await api.get('/api/auth/users')).json()) as { id: number; username: string }[]
  for (const u of users.filter((x) => x.username === KULLANICI)) await api.delete(`/api/auth/users/${u.id}`)
  const p = (await (await api.get('/api/auth/profiller')).json()) as { profiller: { id: number; ad: string }[] }
  for (const x of p.profiller.filter((y) => y.ad === PROFIL)) await api.delete(`/api/auth/profiller/${x.id}`)
}

test('yetki profili: oluştur → ata → girişte yalnız açık ekranlar + kapsam çipi + kapalı ekran sayfası; önizleme aç/çık', async ({ page, browser, baseURL }) => {
  const api = page.request
  await temizle(api)
  try {
    const firmalar = (await (await api.get('/api/analytics/companies')).json()) as { id: number; code: string | null; name: string | null }[]
    expect(firmalar.length).toBeGreaterThan(0)
    const firma = firmalar[0]!
    const pr = await api.post('/api/auth/profiller', {
      data: { ad: PROFIL, aciklama: null, tum_firmalar: false, firmalar: [firma.id], kurallar: [], ekranlar: ['ozet', 'siparisler'] },
    })
    expect(pr.status()).toBe(200)
    const pid = ((await pr.json()) as { id: number }).id
    const ur = await api.post('/api/auth/users', { data: { username: KULLANICI, password: GECICI, role: 'viewer', profile_id: pid } })
    expect(ur.status()).toBe(200)

    // Arayüzde atama görünür: Kullanıcılar tablosunda profil adı
    await page.goto('/app/ayarlar?bolum=kullanicilar')
    const satir = page.getByRole('grid', { name: 'Kullanıcılar' }).getByRole('row').filter({ hasText: KULLANICI })
    await expect(satir.getByTestId('profil-hucre')).toHaveText(PROFIL)

    // Kısıtlı kullanıcıyla giriş (ayrı tarayıcı bağlamı, ilk girişte şifre değişimi)
    const ctx = await browser.newContext({ baseURL, viewport: { width: 1440, height: 900 } })
    try {
      expect((await ctx.request.post('/api/auth/login', { data: { username: KULLANICI, password: GECICI } })).status()).toBe(200)
      expect((await ctx.request.post('/api/auth/change-password', { data: { old_password: GECICI, new_password: YENI } })).status()).toBe(200)
      const p2 = await ctx.newPage()
      await p2.goto('/app/')
      await expect(p2).toHaveURL(/\/app\/ozet/)
      const nav = p2.getByRole('navigation', { name: 'Ana gezinme' })
      await expect(nav.getByRole('link', { name: /Siparişler/ })).toBeVisible()
      for (const kapali of ['Risk', 'Bulgular', 'Ekip', 'Analizler', 'Raporlar']) await expect(nav.getByRole('link', { name: new RegExp(`^${kapali}`) })).toHaveCount(0)
      const cip = p2.getByTestId('kapsam-cipi')
      await expect(cip).toBeVisible()
      await expect(cip).toContainText(firma.code ?? firma.name ?? '')
      // kapalı ekrana doğrudan adres
      await p2.goto('/app/ekip')
      await expect(p2.getByTestId('ekran-kapali')).toContainText('Bu ekran profilinize açık değil')
      await expect(p2.getByTestId('ekran-kapali')).toContainText('Erişim için:')
      // sunucu da kapalı ekranın ucunu 403'ler (arayüz karar vermez)
      expect((await ctx.request.get('/api/ekip/ozet')).status()).toBe(403)
      await expect(p2.locator('body')).not.toContainText(/gizlendi|kayıt daha/)
    } finally {
      await ctx.close()
    }

    // Önizleme: yönetici profili açar → koyu şerit, menü önizlenen profilden, Esc ile çıkış — kendi yönetici oturumunda
    const yon = await browser.newContext({ baseURL, viewport: { width: 1440, height: 900 } })
    try {
      expect((await yon.request.post('/api/auth/login', { data: { username: ADMIN.kullanici, password: ADMIN.sifre } })).status()).toBe(200)
      const yp = await yon.newPage()
      await yp.goto('/app/ayarlar?bolum=yetki-profilleri')
      await yp.getByRole('grid', { name: 'Roller' }).getByRole('button', { name: PROFIL }).click()
      await yp.getByTestId('profille-onizle').click()
      const serit = yp.getByTestId('onizleme-seridi')
      await expect(serit).toBeVisible()
      await expect(serit).toContainText(`${PROFIL} · salt okunur`)
      await expect(yp.getByRole('navigation', { name: 'Ana gezinme' }).getByRole('link', { name: /^Risk/ })).toHaveCount(0)
      // salt okunur: sunucu önizlemedeki oturumda GET dışını 403'ler; ortak oturum önizlemeye girmez
      const yaz = { data: { ad: 'olmamalı', tum_firmalar: true, firmalar: [], kurallar: [], ekranlar: [] } }
      expect((await yon.request.post('/api/auth/profiller', yaz)).status()).toBe(403)
      expect((await api.get('/api/auth/users')).status()).toBe(200)
      await yp.keyboard.press('Escape')
      await expect(serit).toHaveCount(0)
      await expect(yp).toHaveURL(/\/ayarlar\/erisim\/roller/) // Tur 61: ?bolum=yetki-profilleri → /ayarlar/erisim/roller
      await expect(yp.getByRole('grid', { name: 'Roller' })).toBeVisible()
    } finally {
      // kırmızıda Esc'e varılmazsa önizleme sunucuda (bellekte) kalmasın; oturum da kapanır
      await yon.request.post('/api/auth/profil-onizle/cik')
      await yon.request.post('/api/auth/logout')
      await yon.close()
    }
  } finally {
    await temizle(api)
  }
})
