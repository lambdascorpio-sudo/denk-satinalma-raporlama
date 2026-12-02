import { expect, test, type Page } from '@playwright/test'
import { existsSync, mkdirSync } from 'node:fs'
import { join } from 'node:path'

/**
 * Izgara kullanılabilirliği (karar 2026-10-04): büyük dosyada (onlarca sütun, on binlerce satır) eşleme ızgarası.
 *   1) Yatay kaydırmada sabit "satır" sütunu veriyi örtmez: sabit alan yalnız satır no (dar), başlık ve gövde hizalı,
 *      sabit hücre her zaman en üstte (başlık/hücre altına girmez), kaydırma sonunda son sütun tamamen görünür.
 *   2) Performans: DOM'daki satır/hücre sayısı + üzerinde gezinme (vurgu) ve tekerlek kaydırma gecikmesi.
 *   3) Alanlar paneli: Eşlenen/Boşta/Zorunlu/Tümü süzgeci + ad araması; sayfa içi kayan kutu YOK (Tur 61-A3 YapisikPanel:
 *      ekrana sığarsa yapışır, sığmazsa sayfayla akar) — her alana sayfa kaydırmasıyla erişilir ve eşlenebilir.
 * Uydurma CSV; yalnız önizleme, hiçbir şey yazılmaz. E2E_BUYUK_XLSX verilirse aynı ölçüm o dosyada da koşar
 * (yerel demo dosyası; depoya girmez). E2E_EKRAN verilirse ekran görüntüleri o klasöre yazılır.
 */
const EKRAN = process.env.E2E_EKRAN
const XLSX = process.env.E2E_BUYUK_XLSX
async function ekran(p: Page, ad: string): Promise<void> {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  await p.screenshot({ path: join(EKRAN, `${ad}.png`) })
}

const BASLIK = [
  'Sipariş No',
  'Firma Kodu',
  'Tedarikçi Adı',
  'Malzeme/Hizmet Adı',
  'VKN/TCKN',
  'Malzeme Kodu',
  'Talep Tarihi',
  'Sipariş Tarihi',
  'Sipariş Tipi',
  'Miktar',
  'Birim',
  'Birim Fiyat',
  'Para Birimi',
  'Kur',
  'Tutar',
  'Ödeme Şekli',
  'Ödeme Koşulu',
  'Teslim Durumu',
  'Fatura Durumu',
  'Gelen Miktar',
  'Stok Giriş Tarihi',
  'Fatura Tarihi',
  'Talepçi Adı',
  'Onay Bilgileri',
  'Söz Verilen Teslim',
  'Fatura Tutarı',
  'Fatura No',
  'Sipariş Durumu',
  'Kapanma Tarihi',
  'Talep No',
  'Teklif No',
  'Dahili Not',
  'Ek Alan 1',
  'Ek Alan 2',
  'Ek Alan 3',
  'Ek Alan 4',
]
const SATIR = 21_787
function buyukCsv() {
  const g = (d: number) => `2026-${String((d % 12) + 1).padStart(2, '0')}-${String((d % 28) + 1).padStart(2, '0')}`
  const satirlar: string[] = [BASLIK.join(',')]
  for (let i = 0; i < SATIR; i++) {
    satirlar.push(
      [
        `E2E-BY-${String(i + 1).padStart(6, '0')}`,
        'Z01',
        `E2E Tedarikci ${(i % 40) + 1}`,
        `E2E Uzun Malzeme Adi Numara ${(i % 900) + 1} Paket`,
        String(1_000_000_000 + (i % 40)),
        `E2E-MK-${i % 900}`,
        g(i),
        g(i + 3),
        'Normal',
        String((i % 50) + 1),
        'ADET',
        String((i % 97) + 1),
        'TRY',
        '1',
        String(((i % 50) + 1) * ((i % 97) + 1)),
        'Havale',
        '30 Gun',
        'Tam',
        'Tam',
        String((i % 50) + 1),
        g(i + 9),
        g(i + 12),
        `E2E Kisi ${i % 12}`,
        'onayli',
        g(i + 7),
        String(((i % 50) + 1) * ((i % 97) + 1)),
        `E2E-FT-${i}`,
        'Kapandi',
        g(i + 20),
        `E2E-TL-${i % 3000}`,
        `E2E-TK-${i % 2000}`,
        'not',
        `x${i % 7}`,
        `y${i % 5}`,
        `z${i % 3}`,
        `w${i % 2}`,
      ].join(','),
    )
  }
  return {
    name: 'uyd-buyuk.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(satirlar.join('\n'), 'utf-8'),
  }
}

async function izgarayaGel(page: Page, dosya: Parameters<Page['setInputFiles']>[1]) {
  await page.goto('/app/iceri-aktar')
  await page.getByLabel('bilgisayardan seçin').setInputFiles(dosya)
  const devam = page.getByRole('button', { name: 'Devam: veri türü' })
  await expect(devam).toBeEnabled({ timeout: 120_000 })
  await devam.click()
  const tur = page.getByRole('radiogroup', { name: 'Veri türü' }).getByRole('checkbox', { name: /^Sipariş/ })
  if (!(await tur.isChecked())) await tur.click()
  await page.getByRole('button', { name: 'Sütunları eşle' }).click()
  await expect(page.getByTestId('izgara-tablo')).toBeVisible({
    timeout: 120_000,
  })
}

type Ortusme = {
  sabitGenislik: number
  ortusmeBaslangic: number
  ustteDegil: number
  hizasiz: number
  sonSutunTasma: number
}
/** sabit sütun ölçümü: kaydırma başında ilk veri sütunu sabit alanın altında mı, kaydırınca sabit hücre en üstte mi,
 *  başlık ve gövde sabit hücre genişliği aynı mı, kaydırma sonunda son sütun tam görünür mü (px). */
async function ortusme(page: Page): Promise<Ortusme> {
  return page.getByTestId('izgara-tablo').evaluate(async (wrap: HTMLElement) => {
    const kare = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
    wrap.scrollLeft = 0
    wrap.scrollTop = 0
    await kare()
    const tablo = wrap.querySelector('table')!
    const basSabit = tablo.querySelector('thead tr:last-child > th:first-child') as HTMLElement
    const govSabit = tablo.querySelector('tbody tr > td:first-child') as HTMLElement
    const ilkVeri = tablo.querySelector('tbody tr > td:nth-child(2)') as HTMLElement
    const sabitGenislik = basSabit.getBoundingClientRect().width
    const ortusmeBaslangic = Math.max(0, basSabit.getBoundingClientRect().right - ilkVeri.getBoundingClientRect().left)
    const hizasiz = Math.abs(basSabit.getBoundingClientRect().width - govSabit.getBoundingClientRect().width)
    // kaydırma boyunca: sabit hücrelerin ortasındaki noktada en üstteki öğe sabit hücrenin içinde olmalı
    let ustteDegil = 0
    const adim = Math.max(1, Math.floor((wrap.scrollWidth - wrap.clientWidth) / 6))
    for (let x = adim; x <= wrap.scrollWidth - wrap.clientWidth + adim; x += adim) {
      wrap.scrollLeft = x
      await kare()
      for (const sabit of [basSabit, govSabit, tablo.querySelector('thead tr:first-child > :first-child') as HTMLElement]) {
        const r = sabit.getBoundingClientRect()
        for (const fx of [0.25, 0.75]) {
          const ust = document.elementFromPoint(r.left + r.width * fx, r.top + r.height / 2)
          if (ust && !sabit.contains(ust)) ustteDegil++
        }
      }
    }
    wrap.scrollLeft = wrap.scrollWidth
    await kare()
    const sonHucre = tablo.querySelector('thead tr:last-child > :last-child') as HTMLElement
    const sonSutunTasma = Math.max(0, sonHucre.getBoundingClientRect().right - wrap.getBoundingClientRect().right - 1 + (wrap.offsetWidth - wrap.clientWidth))
    wrap.scrollLeft = 0
    await kare()
    return {
      sabitGenislik,
      ortusmeBaslangic,
      ustteDegil,
      hizasiz,
      sonSutunTasma,
    }
  })
}

type Perf = {
  dSatir: number
  dHucre: number
  dDugum: number
  gezinmeMs: number
  gezinmeEnKotu: number
  suzgecMs: number
  kaydirFps: number
  kaydirP95: number
}
/** Ölçüm sayfanın İÇİNDE (Playwright gidiş-dönüşü sayılmaz); `hiz`: işlemci yavaşlatma (4 ≈ orta sınıf dizüstü).
 *  gezinme = başlığa fare girişi → sonraki karenin çizimi; süzgeç = "Tümü" tıklaması → iki kare; kaydırma = imleç ızgaranın
 *  üstündeyken 60 kare boyunca yatay+dikey kaydırma (her karede imlecin altına giren hücreye mouseover — tarayıcının yaptığı gibi). */
async function performans(page: Page, hiz: number): Promise<Perf> {
  const tablo = page.getByTestId('izgara-tablo')
  const dom = await tablo.evaluate((w) => ({
    dSatir: w.querySelectorAll('tbody tr').length,
    dHucre: w.querySelectorAll('tbody td').length,
    dDugum: w.querySelectorAll('*').length,
  }))
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: hiz })
  try {
    const olcum = await tablo.evaluate(async (w: HTMLElement) => {
      const kare = () => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())))
      // olaydan sonraki ilk karenin çizimi bitene kadar (rAF + görev): iki kare beklemek ölçüme sabit ~1 kare ekliyordu
      const sonraki = () => new Promise<void>((r) => requestAnimationFrame(() => setTimeout(r, 0)))
      const gir = (el: Element, onceki: Element | null) => el.dispatchEvent(new MouseEvent('mouseover', { bubbles: true, relatedTarget: onceki }))
      const bas = () => [...w.querySelectorAll('thead tr:last-child > th[data-testid^="izgara-sutun-"]')]
      const sureler: number[] = []
      let onceki: Element | null = null
      for (const th of bas().slice(0, 12)) {
        const t0 = performance.now()
        gir(th, onceki)
        await sonraki()
        sureler.push(performance.now() - t0)
        onceki = th
      }
      sureler.sort((a, b) => a - b)
      // süzgeç: Tümü → Açık
      const seg = (ad: RegExp) =>
        [...document.querySelectorAll('[role=radiogroup][aria-label="Sütun süzgeci"] [role=radio]')].find((b) => ad.test(b.textContent ?? '')) as HTMLElement
      const t0 = performance.now()
      seg(/^Tümü/).click()
      await kare()
      const suzgecMs = performance.now() - t0
      seg(/^Açık/).click()
      await kare()
      // kaydırma
      w.scrollLeft = 0
      w.scrollTop = 0
      await kare()
      const r = w.getBoundingClientRect()
      const kareler: number[] = []
      let son = performance.now()
      onceki = null
      for (let k = 0; k < 60; k++) {
        w.scrollLeft += 40
        if (k % 3 === 0) w.scrollTop += 20
        const alt = document.elementFromPoint(r.left + r.width / 2, r.top + 60)
        if (alt && alt !== onceki) gir(alt, onceki)
        onceki = alt
        await new Promise<void>((res) => requestAnimationFrame(() => res()))
        const simdi = performance.now()
        kareler.push(simdi - son)
        son = simdi
      }
      kareler.sort((a, b) => a - b)
      const toplam = kareler.reduce((a, b) => a + b, 0)
      return {
        gezinmeMs: Math.round(sureler[Math.floor(sureler.length / 2)] ?? 0),
        gezinmeEnKotu: Math.round(sureler[sureler.length - 1] ?? 0),
        suzgecMs: Math.round(suzgecMs),
        kaydirFps: Math.round((kareler.length / toplam) * 1000),
        kaydirP95: Math.round(kareler[Math.floor(kareler.length * 0.95)] ?? 0),
      }
    })
    return { ...dom, ...olcum }
  } finally {
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 1 })
  }
}

async function senaryo(page: Page, ad: string, dosya: Parameters<Page['setInputFiles']>[1]) {
  await izgarayaGel(page, dosya)
  for (const g of [1280, 1440, 1920]) {
    await page.setViewportSize({ width: g, height: 900 })
    await page.getByTestId('izgara-tablo').scrollIntoViewIfNeeded()
    const o = await ortusme(page)
    console.log(`[${ad} ${g}] ortusme ${JSON.stringify(o)}`)
    expect.soft(o.ortusmeBaslangic, `${g}: ilk veri sütunu sabit alanın altında`).toBe(0)
    expect.soft(o.ustteDegil, `${g}: kaydırınca sabit hücre başka hücrenin altında`).toBe(0)
    expect.soft(o.hizasiz, `${g}: başlık/gövde sabit hücre genişliği`).toBeLessThanOrEqual(1)
    expect.soft(o.sonSutunTasma, `${g}: kaydırma sonunda son sütun`).toBe(0)
    expect.soft(o.sabitGenislik, `${g}: sabit alan yalnız satır no`).toBeLessThanOrEqual(110)
    await page.getByTestId('izgara-tablo').evaluate((w) => (w.scrollLeft = w.scrollWidth / 3))
    await ekran(page, `${ad}-${g}-kaydirilmis`)
    await page.getByTestId('izgara-tablo').evaluate((w) => (w.scrollLeft = 0))
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  const p1 = await performans(page, 1)
  console.log(`[${ad} 1440 1x] performans ${JSON.stringify(p1)}`)
  const p = await performans(page, 4)
  console.log(`[${ad} 1440 4x] performans ${JSON.stringify(p)}`)
  expect.soft(p1.gezinmeEnKotu, 'üzerinde gezinme gecikmesi').toBeLessThan(100)
  expect.soft(p.gezinmeMs, 'üzerinde gezinme gecikmesi, ortanca (4× yavaş işlemci)').toBeLessThan(50)
  expect.soft(p.kaydirP95, 'kaydırma karesi p95 (4× yavaş işlemci)').toBeLessThan(50)

  // Alanlar paneli: süzgeç + arama; kendi içinde kaymaz (Tur 61-A3), sığarsa yapışır, sığmazsa sayfayla akar
  const liste = page.getByTestId('alanlar-listesi')
  const suz = page.getByRole('radiogroup', { name: 'Alan süzgeci' })
  await expect(suz).toBeVisible()
  const sayi = async (ad: string) => Number(((await suz.getByRole('radio', { name: new RegExp(`^${ad}`) }).textContent()) ?? '').replace(/\D/g, ''))
  const [esl, bos, zor, tum] = [await sayi('Eşlenen'), await sayi('Boşta'), await sayi('Zorunlu'), await sayi('Tümü')]
  expect(esl + bos).toBe(tum)
  expect(zor).toBeGreaterThan(0)
  await suz.getByRole('radio', { name: /^Boşta/ }).click()
  await expect(liste.locator('[data-testid^="alan-satiri-"]')).toHaveCount(bos)
  await suz.getByRole('radio', { name: /^Tümü/ }).click()
  await page.getByRole('searchbox', { name: 'Alanlarda ara' }).fill('tarih')
  const bulunan = await liste.locator('[data-testid^="alan-satiri-"]').count()
  expect(bulunan).toBeGreaterThan(0)
  expect(bulunan).toBeLessThan(tum)
  await page.getByRole('searchbox', { name: 'Alanlarda ara' }).fill('')
  const kay = await page.getByTestId('alanlar-kaydir').evaluate((e) => {
    const ray = e.closest('[data-testid="alanlar-ray"]') as HTMLElement
    const ust = parseFloat(getComputedStyle(ray).getPropertyValue('--dui-sticky-top')) || 0
    return {
      s: e.scrollHeight,
      c: e.clientHeight,
      tasma: getComputedStyle(e).overflowY,
      vh: innerHeight,
      rayH: ray.offsetHeight,
      sigar: ray.offsetHeight + ust + 24 <= innerHeight,
      yapisik: getComputedStyle(ray).position === 'sticky',
    }
  })
  console.log(`[${ad}] alanlar ${JSON.stringify({ esl, bos, zor, tum, bulunan, ...kay })}`)
  // iç kaydırma kutusu yok: liste tüm boyuyla çizilir
  expect(kay.s - kay.c, 'Alanlar listesi kendi içinde kaymaz').toBeLessThanOrEqual(1)
  expect(['auto', 'scroll']).not.toContain(kay.tasma)
  // sığarsa yapışır, sığmazsa sayfayla akar (YapisikPanel kuralı)
  expect(kay.yapisik, `Alanlar paneli ${kay.sigar ? 'sığıyor → yapışık' : 'sığmıyor → akar'}`).toBe(kay.sigar)
  // erişim: listenin en altındaki alana sayfa kaydırmasıyla ulaşılır ve tam görünür (kırpılmaz)
  const son = liste.locator('[data-testid^="alan-satiri-"]').last()
  await son.scrollIntoViewIfNeeded()
  await expect(son).toBeInViewport({ ratio: 1 })
  await ekran(page, `${ad}-1440-alanlar`)
}

test('büyük dosya ızgarası: sabit satır sütunu örtmez, son sütun görünür, gezinme hızlı, Alanlar süzgeçli ve iç kaydırmasız', async ({ page }) => {
  test.setTimeout(300_000)
  await senaryo(page, 'uydurma', buyukCsv())
})

test('demo dosyası (yerel, E2E_BUYUK_XLSX): aynı ölçüm', async ({ page }) => {
  test.skip(!XLSX || !existsSync(XLSX), 'E2E_BUYUK_XLSX yok')
  test.setTimeout(400_000)
  await senaryo(page, 'demo', XLSX!)
})
