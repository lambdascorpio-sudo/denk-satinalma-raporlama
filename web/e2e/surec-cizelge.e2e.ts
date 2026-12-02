import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { ac, satiraTikla, yerlesimOtursun } from './yardimci'

/**
 * Tur 38 (karar: "çekmecelerdeki süreç çizelgesindeki tarihler birbirine girdiği için okunmuyor"):
 * sipariş çekmecesi › Özet › Süreç zaman çizelgesi (bileşenin tek kullanım yeri; Süreç sekmesinde çizelge yok). Adım etiketleri (ad, tarih, not) ve boşluk
 * etiketleri (gün) hiçbir koşulda birbirine binmez, çizelge kutusundan taşmaz/kırpılmaz. Senaryolar UYDURMA:
 * `/process` yanıtının `surec` alanı tarayıcıda değiştirilir (sunucu ve DB'ye dokunulmaz).
 * Ölçüm metnin KENDİ kutusu (Range) üzerinden: taşan yazı da sayılır. CEKMECE_EKRAN=<dizin> → ekran görüntüsü + JSON.
 */
// /api istekleri servis çalışanından geçerse page.route görmez
test.use({ serviceWorkers: 'block' })
const EKRAN = process.env.CEKMECE_EKRAN
const ETIKET = process.env.CEKMECE_ETIKET ?? 'sonra'
const olcum: Record<string, unknown> = {}
test.afterAll(() => {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  writeFileSync(join(EKRAN, `surec-${ETIKET}-olcum.json`), JSON.stringify(olcum, null, 1))
})

type A = Record<string, unknown>
const adim = (key: string, ad: string, tarih: string | null, ek: A = {}): A => ({
  key, ad, durum: tarih ? 'var' : 'veri_yok', tarih, tarih_son: null, kayit: tarih ? 1 : 0, toplam: 1, yer_tutucu_tarih: null, kilit: null, ...ek,
})
const kilitli = (key: string, ad: string): A => ({
  key, ad, durum: 'kilitli', tarih: null, tarih_son: null, kayit: 0, toplam: 0, yer_tutucu_tarih: null,
  kilit: { katalog: key, sutun: `${ad} tarihi`, ozet: 'sütun yüklenmedi', erp: { logo: 'X_DATE' } },
})
const aralik = (key: string, ad: string, gun: number | null, ek: A = {}): A => ({
  key, ad, durum: gun === null ? 'veri_yok' : 'hesaplandi', gun, gun_min: gun, gun_max: gun, kayit: gun === null ? 0 : 1, toplam: 1,
  negatif: 0, acik_kalem: 0, acik_gun: null, medyan: 12, medyan_kayit: 40, ton: 'notr', ...ek,
})
const surec = (adimlar: A[], araliklar: A[]): A => ({
  adimlar, araliklar, etiketler: [], kalem: 4, basis: { kural: 'uydurma', reference_date: '2026-03-31' },
})

const SENARYOLAR: Record<string, A> = {
  // aynı gün 3 adım (talep = sipariş = onay), teslim/fatura 3 gün sonra
  'ayni-gun-3': surec(
    [
      adim('talep', 'Talep', '2026-03-12'),
      adim('siparis_olusturma', 'Sipariş oluşturma', '2026-03-12'),
      adim('onay', 'Onay', '2026-03-12'),
      adim('teslim', 'Teslim', '2026-03-15'),
      adim('fatura', 'Fatura', '2026-03-15'),
      kilitli('odeme', 'Ödeme'),
    ],
    [aralik('talep_onay', 'Talep → onay', 0), aralik('onay_teslim', 'Onay → teslim', 3), aralik('teslim_fatura', 'Teslim → fatura', 0)],
  ),
  // 1 gün arayla 4 adım + fatura
  'bir-gun-4': surec(
    [
      adim('talep', 'Talep', '2026-06-01'),
      adim('siparis_olusturma', 'Sipariş oluşturma', '2026-06-02'),
      adim('onay', 'Onay', '2026-06-03'),
      adim('teslim', 'Teslim', '2026-06-04'),
      adim('fatura', 'Fatura', '2026-06-05'),
      kilitli('odeme', 'Ödeme'),
    ],
    [aralik('onay_teslim', 'Onay → teslim', 1), aralik('teslim_fatura', 'Teslim → fatura', 1)],
  ),
  // 300 gün yayılım + kümeler: ilk üç adım art arda, teslim/fatura kalemler arası aralık (yıl dönümü), geniş boşluklar
  'yayilim-300': surec(
    [
      adim('talep', 'Talep', '2025-03-05'),
      adim('siparis_olusturma', 'Sipariş oluşturma', '2025-03-06'),
      adim('onay', 'Onay', '2025-03-07', {
        onay_kaydi: { durum: 'kismi', gercek_adim: 2, yer_tutucu_adim: 1, yer_tutucu_tarih: null },
      }),
      adim('teslim', 'Teslim', '2025-06-01', { tarih_son: '2025-11-22', durum: 'kismi', kayit: 3, toplam: 4 }),
      adim('fatura', 'Fatura', '2025-06-02', { tarih_son: '2026-01-01', durum: 'kismi', kayit: 3, toplam: 4 }),
      kilitli('odeme', 'Ödeme'),
    ],
    [
      aralik('onay_teslim', 'Onay → teslim', null, { durum: 'hesaplandi', gun: null, gun_min: -3, gun_max: 260, kayit: 3, toplam: 4, ton: 'uyari' }),
      aralik('teslim_fatura', 'Teslim → fatura', null, { durum: 'hesaplandi', gun: null, gun_min: -10, gun_max: 214, kayit: 3, toplam: 4, ton: 'uyari' }),
    ],
  ),
  // açık kalem yaşı + yer tutucu onay (en uzun metinler)
  'acik-yer-tutucu': surec(
    [
      adim('talep', 'Talep', '2025-12-30'),
      adim('siparis_olusturma', 'Sipariş oluşturma', '2025-12-31'),
      adim('onay', 'Onay', null, { durum: 'yer_tutucu', yer_tutucu_tarih: '2100-01-01' }),
      adim('teslim', 'Teslim', '2026-01-02', { tarih_son: '2026-03-30', durum: 'kismi', kayit: 2, toplam: 12 }),
      adim('fatura', 'Fatura', null),
      kilitli('odeme', 'Ödeme'),
    ],
    [
      aralik('onay_teslim', 'Onay → teslim', null, { durum: 'acik', gun: null, gun_min: null, gun_max: null, acik_kalem: 10, acik_gun: 1095, ton: 'uyari' }),
      aralik('teslim_fatura', 'Teslim → fatura', null, { durum: 'acik', gun: null, gun_min: null, gun_max: null, acik_kalem: 2, acik_gun: 88 }),
    ],
  ),
}

let secili = 'ayni-gun-3'
async function surecBagla(p: Page) {
  await p.route('**/api/orders/*/process**', async (r) => {
    const res = await r.fetch()
    const j = (await res.json()) as A
    await r.fulfill({ response: res, json: { ...j, surec: SENARYOLAR[secili] } })
  })
}

/**
 * Çizelgedeki her metin parçasının YAZI kutusu (metin düğümlerinin Range'i: taşan yazı da dahil; ekran okuyucu metni
 * `.dui-sr` sayılmaz) — adım sırasıyla. Farklı adımların yazıları arasında en az ARALIK px boşluk aranır: bitişik
 * tarihler ("12.03.202612.03.2026") kesişmese de okunmaz.
 */
const ARALIK = 6
async function olc(p: Page) {
  await yerlesimOtursun(p)
  return p.locator('.dui-timeline').first().evaluate((ol, aralik) => {
    const kap = ol.getBoundingClientRect()
    const kutular: { adim: number; tur: string; metin: string; sol: number; sag: number; ust: number; alt: number }[] = []
    const kirpik: string[] = []
    Array.from(ol.children).forEach((li, i) => {
      li.querySelectorAll('.dui-timeline__gap, .dui-timeline__label, .dui-timeline__value, .dui-timeline__note').forEach((e) => {
        const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT)
        let sol = Infinity, sag = -Infinity, ust = Infinity, alt = -Infinity, metin = ''
        for (let t = w.nextNode(); t; t = w.nextNode()) {
          if (t.parentElement?.closest('.dui-sr') || !(t.textContent ?? '').trim()) continue
          const r = document.createRange()
          r.selectNodeContents(t)
          for (const b of Array.from(r.getClientRects())) {
            if (b.width === 0) continue
            sol = Math.min(sol, b.left); sag = Math.max(sag, b.right); ust = Math.min(ust, b.top); alt = Math.max(alt, b.bottom)
          }
          metin += t.textContent
        }
        if (sol === Infinity) return
        const tur = (e.className.match(/dui-timeline__(\w+)/) ?? [])[1] ?? '?'
        kutular.push({ adim: i, tur, metin: metin.trim(), sol, sag, ust, alt })
        // kırpılma: yazı çizelge kutusunun dışına taşar ya da öğe kendi kutusundan taşar (overflow gizlenirse görünmez)
        const h = e as HTMLElement
        if (sol < kap.left - 0.5 || sag > kap.right + 0.5) kirpik.push(`${tur}#${i} çizelge dışı "${metin}"`)
        if (h.scrollWidth > h.clientWidth + 1 && getComputedStyle(h).overflow !== 'visible') kirpik.push(`${tur}#${i} kırpık "${metin}"`)
      })
    })
    const kesisim: string[] = []
    for (let a = 0; a < kutular.length; a++)
      for (let b = a + 1; b < kutular.length; b++) {
        const x = kutular[a]!
        const y = kutular[b]!
        const pay = x.adim === y.adim ? 0 : aralik - 0.5
        if (x.sol < y.sag + pay - 0.5 && y.sol < x.sag + pay - 0.5 && x.ust < y.alt - 0.5 && y.ust < x.alt - 0.5)
          kesisim.push(`${x.tur}#${x.adim} "${x.metin}" × ${y.tur}#${y.adim} "${y.metin}" (${Math.round(Math.max(y.sol - x.sag, x.sol - y.sag))} px)`)
      }
    return { genislik: Math.round(kap.width), parca: kutular.length, kesisim, kirpik }
  }, ARALIK)
}

for (const [w, h] of [
  [1280, 800],
  [390, 844],
] as const) {
  for (const ad of Object.keys(SENARYOLAR)) {
    test(`Tur 38: süreç çizelgesi ${w} · ${ad} — etiket kesişimi 0, kırpılma 0 (sipariş çekmecesi › Özet)`, async ({ page }) => {
      secili = ad
      await page.setViewportSize({ width: w, height: h })
      await surecBagla(page)
      await ac(page, '/app/siparisler', 1)
      await satiraTikla(page, 0)
      const cek = page.locator('.dui-drawer').first()
      await expect(cek).toBeVisible()
      for (const sekme of ['Özet']) {
        await cek.getByRole('tab', { name: new RegExp(`^${sekme}`) }).click()
        const cizelge = cek.locator('.dui-timeline').first()
        await expect(cizelge).toBeVisible()
        await cizelge.evaluate((e) => e.scrollIntoView({ block: 'center' }))
        const m = await olc(page)
        olcum[`${w}-${ad}-${sekme}`] = m
        if (EKRAN) {
          mkdirSync(EKRAN, { recursive: true })
          await cizelge.screenshot({ path: join(EKRAN, `surec-${ETIKET}-${w}-${ad}-${sekme === 'Özet' ? 'ozet' : 'surec'}.png`) })
        }
        expect(m.parca, 'çizelgede metin var').toBeGreaterThan(10)
        expect(m.kesisim, `${sekme}: üst üste binen etiket`).toEqual([])
        expect(m.kirpik, `${sekme}: kırpılan/taşan etiket`).toEqual([])
      }
    })
  }
}
