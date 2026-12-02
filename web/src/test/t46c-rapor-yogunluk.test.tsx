// Tur 46-C — Mesaj 35 hazır rapor sayfası yoğunluğu: yoğunluk belirteçleri (Sıkı/Rahat, kişiye kayıt), kalınlık kuralı,
// sütun grupları, Kapsam sayaçları Kalem hücresinde, boş sütun gizle/göster, Grafik düğmesi, eksik ölçü tek satır,
// ilk 50 + toplam tümünden, tek satırda toplam yok, telefon kart düzeni, tablet sütun gizleme. Uydurma fixture (Mazot
// benzeri: Bizim (kıyas) < Diğer → dikkat yok; Bizim (kıyas) > Diğer → dikkat).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.setConfig({ testTimeout: 20_000 })
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { DensityProvider, DensityToggle, GroupTable, groupSpans } from '../ui'
import { bosSutunlar, dayanakCipleri, hazirOku, icHucreEki, kpiEtiketi, olcuEksik } from '../pages/raporlar/hazir'
import { yogunlukAnahtari } from '../pages/raporlar/HazirRaporPage'

const ok = (body: unknown) => ({ status: 200, body })

const SUTUNLAR = [
  { anahtar: 'urun', baslik: 'Ürün', tur: 'text', grup: null },
  // Tur 47-N: sunucu düzeni — "Tüm alım" (kıyas değil) · "Kıyas" (Bizim · Diğer · Tasarruf aynı kalemlerden)
  { anahtar: 'miktar', baslik: 'Adet', tur: 'num', grup: 'Tüm alım' },
  { anahtar: 'ort_fiyat', baslik: 'Ort. fiyat', aciklama: 'Ort. birim fiyat (miktar ağırlıklı) · dönemdeki tüm alımlar, rakip teklifi olmayanlar dahil · 15 kalem', tur: 'num', grup: 'Tüm alım' },
  { anahtar: 'kiyas_fiyat', baslik: 'Bizim', aciklama: 'Bizim birim fiyat (kıyas) · yalnız rakip teklifi olan 9 kalem', tur: 'num', grup: 'Kıyas', dikkat_ust: 'diger_fiyat' },
  { anahtar: 'diger_fiyat', baslik: 'Diğer', aciklama: 'Diğer teklif ort. birim fiyat · yalnız rakip teklifi olan 9 kalem', tur: 'num', grup: 'Kıyas' },
  { anahtar: 'tasarruf', baslik: 'Tasarruf TL', aciklama: 'Ortalamaya göre tasarruf (TL) · yalnız rakip teklifi olan 9 kalem', tur: 'money', grup: 'Kıyas' },
  { anahtar: 'harcama', baslik: 'Harcama TL', aciklama: 'Harcama (TL)', tur: 'money', grup: 'Kapsam' },
  { anahtar: 'kalem', baslik: 'Kalem', tur: 'int', toplanir: true, grup: 'Kapsam' },
  { anahtar: 'olasi', baslik: 'Olası', aciklama: 'Olası teklif bağlı kalem', tur: 'int', toplanir: true, grup: 'Kapsam', icinde: 'kalem' },
  { anahtar: 'onceki', baslik: 'Önceki teklif', aciklama: 'Önceki teklife bağlı kalem', tur: 'int', toplanir: true, grup: 'Kapsam', icinde: 'kalem' },
  { anahtar: 'ek_siparis', baslik: 'Ek sipariş', tur: 'int', toplanir: true, grup: 'Kapsam', icinde: 'kalem' },
  { anahtar: 'bos', baslik: 'Boş ölçü', aciklama: 'Hep sıfır olan ölçü', tur: 'int', grup: null },
  { anahtar: 'neden', baslik: 'Not', tur: 'text', grup: null },
]
const satir = (urun: string, harcama: number, x: Record<string, unknown> = {}) => ({
  urun, miktar: 10, ort_fiyat: 10, kiyas_fiyat: 9, diger_fiyat: 10, tasarruf: 10, harcama, kalem: 2, olasi: 0, onceki: 0, ek_siparis: 0, bos: 0, neden: null, ...x,
})
const SATIRLAR = [
  satir('Big Bag Çuval', 3_741_093, { kalem: 5, olasi: 1 }),
  satir('Mazot', 3_121_910, { ort_fiyat: 63.71, kiyas_fiyat: 60.5, diger_fiyat: 61.22, tasarruf: 46_053, kalem: 5, neden: 'kazanan teklif vermemiş — talebin tüm teklifleri diğer sayıldı' }),
  satir('Pahalı Ürün', 1_000, { kiyas_fiyat: 12, diger_fiyat: 10, tasarruf: -20 }),
]
function rapor(over: Record<string, unknown> = {}, tablo: Record<string, unknown> = {}) {
  return {
    id: 'donem-ozeti',
    konu: 'teklif',
    soru: 'Dönem satınalma özeti: ürünler?',
    aciklama: 'Kazananın birim fiyatı diğer teklif ortalamasıyla kıyaslanır.',
    cevap: 'İlk ürünlerde diğer teklif verenlerin ortalamasına göre 46.043 TL tasarruf ettik (12 kalemde kıyas).',
    sayilar: [
      { anahtar: 'tasarruf_tl', ad: 'Ortalamaya göre tasarruf (ilk ürünler, TL)', deger: 46_043, birim: 'TL', kural: 'k', n: 12, neden: null },
      { anahtar: 'malzeme_hizmet', ad: 'Malzeme / hizmet (ilk ürünler, TL payı)', deger: null, birim: '', kural: 'k', n: null, neden: 'hizmet grupları seçilmedi' },
    ],
    tablo: { sutunlar: SUTUNLAR, satirlar: SATIRLAR, toplam: null, satir_sayisi: 40, kesildi: true, sirali_sutun: 'harcama', ...tablo },
    grafik: { tur: 'cubuk', seri: SATIRLAR.map((r) => ({ etiket: r.urun, deger: r.tasarruf })), deger_turu: 'money' },
    dayanak: {
      kayit: 2305, kur_yok: 2, veri_yok: [], kapsam_notu: null, uygulanmayan_suzgecler: [],
      notlar: ['Kazananın teklif vermediği kalem: 409 kalem — kazanan talebe teklif vermemiş; ortalama ve tasarruf hesaplandı',
        'Seçilen belirsiz kalem: 4 kalem — sipariş fiyatı birden çok teklifle örtüşüyor; ortalama ve tasarruf hesaplanmaz',
        'Ek sipariş olası kalem: 0 kalem — teklifsiz ek sipariş olabilir'],
    },
    aralik: true,
    motor_tanimi: null,
    kilit: null,
    parametreler: [],
    ...over,
  }
}
const KATALOG = { konular: [{ anahtar: 'teklif', ad: 'Teklif', raporlar: [{ id: 'donem-ozeti', soru: 'Dönem satınalma özeti: ürünler?', aciklama: '' }] }] }
function handler(body: unknown, calls: URL[] = []): Handler {
  return (url) => {
    calls.push(url)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok(KATALOG)
      case '/api/raporlar/hazir/donem-ozeti':
        return ok(body)
      case '/api/categories/':
        return ok({ tree: [] })
      case '/api/filters/values':
        return ok({ label: 'Sipariş tipi', total: 1, values: [{ value: 'PO001', count: 1 }], empty: { count: 0 } })
    }
    return undefined
  }
}
const ADRES = '/raporlar/hazir/donem-ozeti?bas=2025-07-01&bit=2025-09-30'

/** `eslesen`: hangi max-width sorguları eşleşsin (telefon 767 · tablet 1023/1279) */
function ekran(eslesen: (q: string) => boolean = () => false) {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: eslesen(q),
    media: q,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }))
}
beforeEach(() => {
  window.localStorage.clear()
  ekran()
})
afterEach(() => vi.unstubAllGlobals())

// rol sorgusu bu büyük DOM'da yavaş (jsdom): tablo aria-label ile bulunur
const tabloAl = () => document.querySelector<HTMLElement>('table[aria-label="Rapor tablosu"]')
const tablo = () => waitFor(() => {
  const t = tabloAl()
  if (!t) throw new Error('tablo yok')
  return t
}, { timeout: 4000 })
const basliklar = (t: HTMLElement) => [...t.querySelectorAll('thead tr.dui-gtable__headrow th')].map((th) => th.querySelector('.dui-gtable__headtext')?.textContent ?? th.textContent?.replace(' ↓', ''))

describe('yoğunluk belirteçleri (karar 1)', () => {
  it('ui.css: Sıkı ve Rahat değerleri tek belirteç setinde (satır 32/40, dolgu 8/12, gövde 13/14, sayı 12,5/14, başlık 12/12,5, toplam 34/42)', () => {
    const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
    const blok = (d: string) => css.slice(css.indexOf(`.dui-yogunluk[data-yogunluk='${d}'] {`)).split('}')[0] ?? ''
    for (const [d, v] of [
      ['siki', ['--dui-d-row-h: 32px', '--dui-d-cell-px: 8px', '--dui-d-fs-body: 13px', '--dui-d-fs-num: 12.5px', '--dui-d-fs-head: 12px', '--dui-d-total-h: 34px', '--dui-d-answer: 18px', '--dui-d-kpi-h: 62px']],
      ['rahat', ['--dui-d-row-h: 40px', '--dui-d-cell-px: 12px', '--dui-d-fs-body: 14px', '--dui-d-fs-num: 14px', '--dui-d-fs-head: 12.5px', '--dui-d-total-h: 42px', '--dui-d-answer: 20px', '--dui-d-kpi-h: 74px']],
    ] as const) {
      for (const x of v) expect(blok(d)).toContain(x)
    }
    // başlık Plex Sans 500 (Mono değil), tek satır, asla "…"
    expect(css).toMatch(/\.dui-yogunluk \.dui-gtable th \{[^}]*font-family: var\(--dui-font\);[^}]*font-weight: 500;[^}]*white-space: nowrap;[^}]*text-overflow: clip/)
    // ui/ altında iş alanı kelimesi yok: belirteç adları genel
    expect(readFileSync(resolve(__dirname, '../ui/Density.tsx'), 'utf8')).not.toMatch(/rapor|tasarruf|teklif/i)
  })

  it('varsayılan Sıkı; Rahat seçimi KİŞİYE kaydedilir (kullanıcı adıyla anahtar) ve yeniden açılışta okunur', async () => {
    mockServer(handler(rapor()))
    const { unmount } = renderApp(ADRES)
    await tablo()
    const kap = document.querySelector('.dui-yogunluk') as HTMLElement
    expect(kap.dataset.yogunluk).toBe('siki')
    fireEvent.click(within(screen.getByRole('radiogroup', { name: 'Yoğunluk' })).getByRole('radio', { name: 'Rahat' }))
    expect(kap.dataset.yogunluk).toBe('rahat')
    expect(window.localStorage.getItem(yogunlukAnahtari('admin'))).toBe('rahat')
    expect(yogunlukAnahtari('admin')).not.toBe(yogunlukAnahtari('elif'))
    unmount()
    renderApp(ADRES)
    await tablo()
    expect((document.querySelector('.dui-yogunluk') as HTMLElement).dataset.yogunluk).toBe('rahat')
  })

  it('DensityProvider anahtarsız da çalışır (seçim yalnız görünümde)', () => {
    render(
      <DensityProvider>
        <DensityToggle />
      </DensityProvider>,
    )
    fireEvent.click(screen.getByRole('radio', { name: 'Rahat' }))
    expect((document.querySelector('.dui-yogunluk') as HTMLElement).dataset.yogunluk).toBe('rahat')
  })
})

describe('tablo: kalınlık, gruplar, kapsam hücresi, başlık kuralı', () => {
  it('kalınlık yalnız toplam · sıralanan sütun · dikkat değeri; başlıklar Mono değil', async () => {
    mockServer(handler(rapor()))
    renderApp(ADRES)
    const t = await tablo()
    // başlıklarda dui-num (Mono) yok
    expect(t.querySelectorAll('thead th.dui-num')).toHaveLength(0)
    const sirali = within(t).getByRole('columnheader', { name: /Harcama TL/ })
    expect(sirali).toHaveAttribute('aria-sort', 'descending')
    expect(sirali).toHaveClass('dui-gtable__sorted')
    expect(sirali.textContent).toContain('↓')
    const govde = [...t.querySelectorAll('tbody tr')]
    const hi = basliklar(t).indexOf('Harcama TL')
    expect(govde.every((tr) => tr.querySelectorAll('td')[hi]?.classList.contains('dui-gtable__sorted'))).toBe(true)
    // diğer veri hücrelerinde kalınlık sınıfı yok; <b> yok
    expect(t.querySelectorAll('tbody b, tbody strong')).toHaveLength(0)
    // dikkat: YALNIZ Bizim (kıyas) > Diğer (Pahalı Ürün); Mazot'ta kıyas fiyatı (60,5) diğerinden düşük → dikkat yok
    const dikkat = [...t.querySelectorAll('tbody .dui-gtable__dikkat')]
    expect(dikkat).toHaveLength(1)
    expect(dikkat[0]?.closest('tr')?.textContent).toContain('Pahalı Ürün')
    expect(t.querySelector('tfoot tr')).toHaveClass('dui-gtable__total')
  })

  it('sütun grupları başlık üstünde (Tüm alım · Kıyas · Kapsam); başlık + ilk sütun sabit', async () => {
    mockServer(handler(rapor()))
    renderApp(ADRES)
    const t = await tablo()
    const gruplar = [...t.querySelectorAll('thead tr.dui-gtable__groups th')].map((th) => [th.textContent, (th as HTMLTableCellElement).colSpan])
    expect(gruplar).toEqual([['', 1], ['Tüm alım', 2], ['Kıyas', 3], ['Kapsam', 2], ['', 1]])
    expect(t.closest('.dui-gtable__wrap')).toHaveClass('dui-gtable--ilk-sabit', 'dui-gtable--sabit-bas')
    expect(groupSpans(['a', 'a', null, 'b'])).toEqual([{ label: 'a', span: 2 }, { label: null, span: 1 }, { label: 'b', span: 1 }])
  })

  it('KAPI: Olası / Önceki / Ek sipariş ayrı sütun değil, Kalem hücresinde ("5 · olası 1"), yalnız 0 değilse; tam adlar ipucunda', async () => {
    mockServer(handler(rapor()))
    renderApp(ADRES)
    const t = await tablo()
    const b = basliklar(t)
    expect(b).not.toContain('Olası')
    expect(b).not.toContain('Önceki teklif')
    const ki = b.indexOf('Kalem')
    const satirlar = [...t.querySelectorAll('tbody tr')]
    expect(satirlar[0]?.querySelectorAll('td')[ki]?.textContent).toBe('5 · olası 1')
    expect(satirlar[1]?.querySelectorAll('td')[ki]?.textContent).toBe('5')
    expect(satirlar[0]?.querySelectorAll('td')[ki]?.querySelector('[title]')?.getAttribute('title')).toBe('Olası teklif bağlı kalem: 1')
    expect(within(t).getByRole('columnheader', { name: 'Kalem' })).toHaveAttribute('title', expect.stringContaining('Olası teklif bağlı kalem'))
    // toplam satırında da: 12 · olası 1
    expect(t.querySelectorAll('tfoot td')[ki]?.textContent).toBe('12 · olası 1')
    expect(icHucreEki({ a: 0, b: 2 }, [{ anahtar: 'a', baslik: 'A', tur: 'int', toplanir: true, toplamAyrac: null, toplamKarisik: null }, { anahtar: 'b', baslik: 'Ek sip.', tur: 'int', toplanir: true, toplamAyrac: null, toplamKarisik: null }])?.metin).toBe('ek sip. 2')
  })

  it('başlık kısa ad, tam ad ipucunda (title); KPI etiketi kesilmez: kısa ad + parantez içi alt satırda', async () => {
    mockServer(handler(rapor()))
    renderApp(ADRES)
    const t = await tablo()
    expect(within(t).getByRole('columnheader', { name: 'Ort. fiyat' })).toHaveAttribute('title', 'Ort. birim fiyat (miktar ağırlıklı) · dönemdeki tüm alımlar, rakip teklifi olmayanlar dahil · 15 kalem')
    const serit = screen.getByRole('group', { name: 'Raporun sayıları' })
    expect(within(serit).getByText('Ortalamaya göre tasarruf')).toBeInTheDocument()
    expect(within(serit).getByText('ilk ürünler, TL')).toBeInTheDocument()
    expect(within(serit).getByText('hizmet grupları seçilmedi')).toBeInTheDocument() // eksik değerde neden
    expect(kpiEtiketi('Kıyaslanan kalem')).toEqual({ etiket: 'Kıyaslanan kalem', ek: null })
  })
})

describe('boş sütun, grafik, eksik ölçü, cevap ve Dayanak', () => {
  it('tümü 0 sütun varsayılan gizli + "1 sütun bu raporda boş · göster"; tıklayınca görünür', async () => {
    mockServer(handler(rapor()))
    renderApp(ADRES)
    const t = await tablo()
    expect(basliklar(t)).not.toContain('Boş ölçü')
    const dugme = screen.getByTestId('rapor-bos-sutun')
    expect(dugme).toHaveTextContent('1 sütun bu raporda boş · göster')
    fireEvent.click(dugme)
    await waitFor(() => expect(basliklar(tabloAl()!)).toContain('Boş ölçü'))
    const h = hazirOku(rapor())!
    expect(bosSutunlar(h.tablo!.sutunlar, h.tablo!.satirlar)).toEqual(['bos'])
  })

  it('grafik "Grafik" düğmesinin arkasında (çubuk varsayılan kapalı); cevap başlık boyunda, afiş kartı yok', async () => {
    mockServer(handler(rapor()))
    renderApp(ADRES)
    await tablo()
    expect(screen.queryByRole('list', { name: /Çubuk grafik/ })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Grafik' }))
    expect(await screen.findByRole('list', { name: /Çubuk grafik/ })).toBeInTheDocument()
    const cevap = screen.getByTestId('rapor-cevap')
    expect(cevap).toHaveClass('dui-cevap__metin')
    expect(cevap.closest('.dui-card')).toBeNull()
    // "hazır rapor" etiketi + uzun metin ipucunda
    expect(within(screen.getByTestId('hazir-sayfa-notu')).getByText('hazır rapor').closest('.dui-chip')).toHaveAttribute('title', expect.stringContaining('Bu soru hazır rapordur'))
  })

  it('eksik ölçü (Tur 45-E): sunucunun kendi veri yok metni tek satır; grafik ve düğmesi hiç yok; "PO001 seç" düğmesi YOK', async () => {
    const neden = 'veri yok — teklif analizi yalnız PO001 evraklarında (Ayarlar)'
    const bosRapor = rapor(
      {
        grafik: { tur: 'cubuk', seri: SATIRLAR.map((r) => ({ etiket: r.urun, deger: null })), deger_turu: 'money' },
        sayilar: [{ anahtar: 'tasarruf_tl', ad: 'Ortalamaya göre tasarruf (ilk ürünler, TL)', deger: null, birim: 'TL', kural: 'k', n: null, neden }],
        dayanak: { kayit: 10, kur_yok: 0, veri_yok: [{ anahtar: 'tasarruf_tl', ad: 'Ortalamaya göre tasarruf (ilk ürünler, TL)', neden }], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
      },
      { satirlar: SATIRLAR.map((r) => ({ ...r, kiyas_fiyat: null, diger_fiyat: null, tasarruf: null })) },
    )
    mockServer(handler(bosRapor))
    renderApp(ADRES)
    const t = await tablo()
    expect(screen.getByTestId('rapor-eksik-olcu')).toHaveTextContent('Ortalamaya göre tasarruf (TL) · yalnız rakip teklifi olan 9 kalem: veri yok — teklif analizi yalnız PO001 evraklarında (Ayarlar)')
    expect(screen.queryByRole('button', { name: 'Grafik' })).toBeNull()
    expect(screen.queryByRole('list', { name: /Çubuk grafik/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /PO001 seç/ })).toBeNull()
    // boş kıyas sütunları gizli (veri yok ≠ 0: gizlenen sayısı görünür)
    expect(basliklar(t)).not.toContain('Tasarruf TL')
    expect(screen.getByTestId('rapor-bos-sutun')).toHaveTextContent('4 sütun bu raporda boş · göster')
    expect(olcuEksik(hazirOku(bosRapor)!)?.neden).toBe('teklif analizi yalnız PO001 evraklarında (Ayarlar)')
  })

  it('Dayanak çip listesi: turuncu = hariç / şüpheli; 0 sayaç çip olmaz; tam metin "Tam metin" ile açılır', async () => {
    mockServer(handler(rapor()))
    renderApp(ADRES)
    await tablo()
    const cipler = screen.getByTestId('rapor-dayanak-cipleri')
    const metin = [...cipler.querySelectorAll('li')].map((li) => [li.textContent, li.hasAttribute('data-dikkat')])
    expect(metin).toEqual([
      ['2.305 kayıttan', false],
      ['kur yok · 2', true],
      ['kazananın teklif vermediği kalem · 409', false],
      ['seçilen belirsiz kalem · 4', true],
    ])
    const tam = screen.getByTestId('rapor-dayanak-tam')
    expect(tam).not.toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: 'Tam metin' }))
    expect(tam).toBeVisible()
    expect(dayanakCipleri(hazirOku(rapor())!.dayanak).some((c) => c.metin.startsWith('ek sipariş'))).toBe(false)
  })
})

describe('satır sayısı durumları ve cihaz', () => {
  it('60 satır: sayfada ilk 50 (Mesaj 39 sayfalama), Toplam 60 satırın TÜMÜNDEN; sayaç 1–50 / 60', async () => {
    const cok = Array.from({ length: 60 }, (_, i) => satir(`Ürün ${i + 1}`, 100, { kalem: 1 }))
    mockServer(handler(rapor({}, { satirlar: cok, satir_sayisi: 60, kesildi: false })))
    renderApp(ADRES)
    const t = await tablo()
    expect(t.querySelectorAll('tbody tr')).toHaveLength(50)
    const ki = basliklar(t).indexOf('Kalem')
    expect(t.querySelectorAll('tfoot tr.dui-gtable__total td')[ki]?.textContent).toBe('60')
    expect(t.querySelector('tfoot tr.dui-gtable__total td')?.textContent).toBe('Toplam · 60 satırın tümü')
    expect(t.querySelector('tfoot .dui-gtable__note')?.textContent).toMatch(/Toplam satırların tümünden \(60\); sayfada 50/)
    // Mesaj 39 karar 6: kalan satırlar "yalnız Excel'de" değil — sayfalamada (tablonun altında)
    expect(screen.queryByTestId('rapor-ilk-n')).toBeNull()
    expect(screen.getByTestId('rapor-sayfa-sayac')).toHaveTextContent('1–50 / 60 satır')
    fireEvent.click(screen.getByRole('button', { name: 'Sonraki sayfa' }))
    expect(t.querySelectorAll('tbody tr')).toHaveLength(10)
    expect(screen.getByTestId('rapor-sayfa-sayac')).toHaveTextContent('51–60 / 60 satır')
    expect(t.querySelectorAll('tfoot tr.dui-gtable__total td')[ki]?.textContent).toBe('60')   // toplam sayfadan bağımsız
  })

  it('1 satır: Toplam satırı yok (satırla aynı olurdu)', async () => {
    mockServer(handler(rapor({}, { satirlar: [SATIRLAR[0]], satir_sayisi: 1, kesildi: false })))
    renderApp(ADRES)
    const t = await tablo()
    expect(t.querySelector('tfoot')).toBeNull()
  })

  it('kesik (ilk N) tablo: Toplam etiketi "ilk N" der — tümün toplamı sanılmasın', async () => {
    mockServer(handler(rapor()))
    renderApp(ADRES)
    const t = await tablo()
    expect(t.querySelector('tfoot tr.dui-gtable__total td')?.textContent).toBe('Toplam · ilk 3')
  })

  it('telefon: her zaman kart düzeni (tablo yok); kartta ad + sıralanan sütun + dolu alanlar', async () => {
    ekran((q) => /max-width/.test(q))
    mockServer(handler(rapor()))
    renderApp(ADRES)
    const kartlar = await screen.findByTestId('rapor-kartlari')
    expect(tabloAl()).toBeNull()
    const ilk = kartlar.querySelectorAll('li')[0]!
    expect(ilk.querySelector('.dui-satirkart__ad')?.textContent).toBe('Big Bag Çuval')
    expect(ilk.querySelector('.dui-satirkart__deger')?.textContent).toBe('3.741.093 TL')
    expect(ilk.textContent).toContain('5 · olası 1')
  })

  it('tablet (820): en çok 9 sütun, kalanı "N sütun gizli · göster"', async () => {
    ekran((q) => /1023|1279/.test(q))
    const genis = [...SUTUNLAR, ...['a', 'b', 'c', 'd'].map((k) => ({ anahtar: k, baslik: k.toUpperCase(), tur: 'int', grup: null }))]
    mockServer(handler(rapor({}, { sutunlar: genis, satirlar: SATIRLAR.map((r) => ({ ...r, neden: 'not', bos: 1, a: 1, b: 1, c: 1, d: 1 })) })))
    renderApp(ADRES)
    const t = await tablo()
    expect(basliklar(t)).toHaveLength(9)
    expect(basliklar(t)).toContain('Harcama TL')
    const dugme = screen.getByTestId('rapor-tablet-gizli')
    fireEvent.click(dugme)
    await waitFor(() => expect(basliklar(tabloAl()!).length).toBeGreaterThan(9))
  })

  // Tur 87 ("pano yalan söylemez"): TL dışı satır varken para birimi sütunu ölçüyle düşmez — döviz fiyatı TL sanılmasın
  it('tablet: TL dışı satır varken Para birimi sütunu gizlenmez; hepsi TL ise gizlenebilir', async () => {
    ekran((q) => /1023|1279/.test(q))
    const pb = { anahtar: 'para_birimi', baslik: 'Para birimi', tur: 'text', grup: 'Tüm alım' }
    const genis = [...SUTUNLAR.slice(0, 2), pb, ...SUTUNLAR.slice(2), ...['a', 'b', 'c', 'd'].map((k) => ({ anahtar: k, baslik: k.toUpperCase(), tur: 'int', grup: null }))]
    const satirlar = (pbler: string[]) => SATIRLAR.map((r, i) => ({ ...r, para_birimi: pbler[i], neden: 'not', bos: 1, a: 1, b: 1, c: 1, d: 1 }))
    mockServer(handler(rapor({}, { sutunlar: genis, satirlar: satirlar(['TL', 'EUR', 'TL']) })))
    const pbVar = (t: HTMLElement) => basliklar(t).some((b) => b === 'Para birimi' || b === 'PB')
    const { unmount } = renderApp(ADRES)
    expect(pbVar(await tablo())).toBe(true)
    unmount()
    mockServer(handler(rapor({}, { sutunlar: genis, satirlar: satirlar(['TL', 'TL', 'TRY']) })))
    renderApp(ADRES)
    expect(pbVar(await tablo())).toBe(false)
  })

  it('GroupTable gruplar verilmezse grup satırı çizmez (diğer raporlar grupsuz)', () => {
    render(<GroupTable label="t" head={['A', 'B']} blocks={[{ key: 'b', rows: [{ key: 'r', cells: ['x', '1'] }] }]} />)
    expect(document.querySelector('.dui-gtable__groups')).toBeNull()
  })
})
