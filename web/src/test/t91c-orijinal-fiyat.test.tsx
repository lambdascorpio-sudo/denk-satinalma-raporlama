/** Tur 91-C: farklı para birimli teklif TL karşılığıyla kıyaslanır; teklifin ORİJİNAL fiyatı küçük ek ("(4,10 USD)") ve kur
 *  kaynağı ipucuyla görünür. Ayırt edici: aynı para biriminde (sunucu ham alanları null) ek YOK, farklıda VAR. Ekranlar:
 *  Teklifler paneli, Tedarikçi çekmecesi Teklifler sekmesi, sipariş Teklif karşılaştırması (kur kaynağı), ürün Fiyat
 *  geçmişi (teklif noktası + son teklif cümlesi), hazır rapor "Diğer orijinal" eki. Uydurma veri; ağ sahte. */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { TedarikciTeklifSekmesi, parseTedarikciTeklifleri } from '../drawer/TedarikciCekmece'
import { UrunFiyatGecmisi } from '../drawer/UrunFiyat'
import { kurIfadesi, kurNotu, parseTeklifKarsilastirma } from '../drawer/teklifKarsilastirmaVeri'
import { icHucreEki, type HazirSutun } from '../pages/raporlar/hazir'
import { hamEkli } from '../pages/satinalma/hamEk'
import { DataTable, StatusBadge, type Column } from '../ui'
import { ADMIN, mockServer, renderApp } from './harness'

type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })

function sar(children: ReactNode) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <MeContext.Provider value={ADMIN as Me}>{children}</MeContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const satirOf = (el: HTMLElement) => el.closest('[role="row"]') as HTMLElement
/** Satırdaki orijinal fiyat ekleri: "(4,10 USD)" biçimli `.dui-gtable__ek` */
const ekler = (row: HTMLElement) => [...row.querySelectorAll('.dui-gtable__ek')].filter((e) => /^\s*\(.+\)\s*$/.test(e.textContent ?? ''))

afterEach(() => vi.unstubAllGlobals())

// ── Teklifler paneli ──────────────────────────────────────────────────────────────────────────────────────────
const NOT_USD = 'teklif 4,10 USD · kur 30,00 (teklif kuru)'
const q = (id: number, durum: string, price: number, ek: Record<string, unknown> = {}) => ({
  id, supplier_id: id, supplier_name: `Uyd ${id}`, price, currency: 'TRY', quote_date: '2026-03-01', durum, durum_neden: null, fark_kazanana_pct: null,
  bagli_siparis: [], is_winner: durum === 'kazandi', is_lowest: false, excluded_reason: null, ticari_sartlar: {}, ham_fiyat: null, ham_pb: null, kur_notu: null, ...ek,
})
const grup = { key: 'K1', product_code: 'UYD-1', product_name: 'Uyd Ürün', product_id: 5, currency: 'TRY', quote_count: 2, supplier_count: 2, status: 'computed', link_status: 'linked', kaybeden_sayisi: 1, bagli_siparisler: [] }

describe('Teklifler paneli: çevrilen teklifin orijinali', () => {
  it('çevrilen satırda "(4,10 USD)" eki + kur notu ipucu; aynı para birimli satırda ek yok', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return ok(ADMIN)
      if (url.pathname === '/api/quotes/comparisons') return ok({ data: [grup], total: 1, page: 1 })
      if (url.pathname === '/api/quotes/comparisons/K1')
        return ok({ group: grup, quotes: [q(2, 'kaybetti', 123, { ham_fiyat: 4.1, ham_pb: 'USD', kur_notu: NOT_USD }), q(1, 'kazandi', 100)], basis: {}, ayni_talep: [] })
      return undefined
    })
    renderApp('/teklifler')
    fireEvent.click(satirOf(await screen.findByText('Uyd Ürün')))
    const tablo = await within(await screen.findByTestId('teklif-paneli')).findByRole('grid', { name: 'Grubun teklifleri' })
    const cevrilen = satirOf(await within(tablo).findByText('Uyd 2'))
    const ayni = satirOf(within(tablo).getByText('Uyd 1'))
    const ek = ekler(cevrilen)
    expect(ek).toHaveLength(1)
    expect(ek[0]?.textContent).toBe(' (4,10 USD)')
    expect(ek[0]?.getAttribute('title')).toBe(NOT_USD)
    expect(cevrilen.textContent).toContain('123')
    expect(ekler(ayni)).toHaveLength(0)
    expect(ayni.textContent).not.toContain('USD')
  })
})

// ── Tedarikçi çekmecesi › Teklifler ──────────────────────────────────────────────────────────────────────────
const tsatir = (o: Record<string, unknown>) => ({
  key: 'k1', tarih: '2025-03-04', product_name: 'Deneme Vida', product_code: 'URN-1', fiyat: 10, para_birimi: 'TRY',
  kazanan_fiyat: 9, kazanan_para_birimi: 'TRY', fark_pct: 11.11, fark_neden: null, rakip: 2, sira: 2, sonuc: 'elendi',
  sonuc_adi: 'Elendi', sonuc_neden_metni: 'sipariş başka tedarikçiye verildi', elenme_nedeni: 'bilinmiyor',
  bu_ham_fiyat: null, bu_ham_pb: null, bu_kur_notu: null, kazanan_ham_fiyat: null, kazanan_ham_pb: null, kazanan_kur_notu: null, ...o,
})
const NOT_EUR = 'teklif 7,20 EUR · kur 37,50 (sipariş kuru, aynı gün)'
const NOT_TL = 'teklif 255,00 TL · kur 30,00 (teklif kuru)'
const TEKLIFLER = {
  supplier_id: 7, total: 3, page: 1, page_size: 500,
  data: [
    tsatir({ key: 'a', product_name: 'Deneme Cevrik', fiyat: 9, para_birimi: 'USD', kazanan_fiyat: 8.5, kazanan_para_birimi: 'USD', fark_pct: 5.88,
      bu_ham_fiyat: 7.2, bu_ham_pb: 'EUR', bu_kur_notu: NOT_EUR, kazanan_ham_fiyat: 255, kazanan_ham_pb: 'TL', kazanan_kur_notu: NOT_TL }),
    tsatir({ key: 'b', product_name: 'Deneme Ayni' }),
    tsatir({ key: 'c', product_name: 'Deneme Kursuz', fark_pct: null, fark_neden: 'para_birimi_farkli', sira: null, para_birimi: 'EUR', fiyat: 7 }),
  ],
  sayac: { tumu: 3, kazandi: 0, elendi: 3, bolundu: 0, baglanamadi: 0, belirsiz: 0 },
  ozet: { kazanim: { tumu: 3, kazandi: 0, elendi: 3, bolundu: 0, baglanamadi: 0, belirsiz: 0, payda: 3, sonucu_bilinmeyen: 0, oran_pct: 0 } },
  kimlik: { vkn_var: true, kismi: false },
  basis: { oran_kurali: 'x' },
}
const ENDEKS = { aylar: [], etiketler: [], tedarikci: { durum: 'yetersiz', degerler: [], en_cok_cift: 0 }, grup: { durum: 'yetersiz', degerler: [] }, basis: { min_cift: 3 } }

describe('Tedarikçi çekmecesi Teklifler: Bu tedarikçi + Kazanan orijinali (K2), kur bulunamadı metni (S4)', () => {
  it('ayrıştırma: ham alanlar okunur, aynı para biriminde null kalır', () => {
    const t = parseTedarikciTeklifleri(TEKLIFLER)
    expect(t?.satirlar[0]).toMatchObject({ buHam: 7.2, buHamPb: 'EUR', buKurNotu: NOT_EUR, kazananHam: 255, kazananHamPb: 'TL', kazananKurNotu: NOT_TL })
    expect(t?.satirlar[1]).toMatchObject({ buHam: null, buHamPb: null, buKurNotu: null, kazananHam: null, kazananHamPb: null, kazananKurNotu: null })
  })
  it('çevrilen satırda iki ek (Bu tedarikçi + Kazanan) ve ipuçları; aynı para birimli satırda ek yok; kursuz farkın nedeni "kur bulunamadı"', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/suppliers/7/teklifler') return ok(TEKLIFLER)
      if (url.pathname === '/api/suppliers/7/fiyat-endeksi') return ok(ENDEKS)
      return undefined
    })
    sar(<TedarikciTeklifSekmesi id={7} />)
    const cevrik = satirOf(await screen.findByText('Deneme Cevrik'))
    const ek = ekler(cevrik)
    expect(ek.map((e) => e.textContent)).toEqual([' (7,20 EUR)', ' (255,00 TL)'])
    expect(ek.map((e) => e.getAttribute('title'))).toEqual([NOT_EUR, NOT_TL])
    expect(cevrik.textContent).toContain('9,00 USD')
    expect(ekler(satirOf(screen.getByText('Deneme Ayni')))).toHaveLength(0)
    const kursuz = satirOf(screen.getByText('Deneme Kursuz'))
    expect(ekler(kursuz)).toHaveLength(0)
    const basliklar = [...kursuz.querySelectorAll('[title]')].map((e) => e.getAttribute('title'))
    expect(basliklar).toContain('farklı para birimi, kur bulunamadı')
    expect(basliklar.some((b) => b?.includes('kur çevrilmez'))).toBe(false)
  })
})

// ── Sipariş › Teklif karşılaştırması: kur kaynağı ─────────────────────────────────────────────────────────────
const sut = (o: Record<string, unknown>) => ({
  anahtar: '12|USD', tedarikci_id: 12, tedarikci: 'Uyd Iki', para_birimi: 'USD', para_birimi_ham: 'USD', yerel: false, kur_durumu: 'gecerli',
  kur: 30, kur_en_az: 30, kur_en_cok: 30, medyan_kur: 30, sorunlu_kur: null, siparis_kuru: null, kur_farkli: false, kur_kaynagi: 'teklif',
  teklif_verilen_kalem: 1, eksik_kalem: 0, toplam: 1, toplam_tl: 30, en_dusuk_kalem: 1, ...o,
})

describe('Teklif karşılaştırması: Kur = teklifin kendi kuru, kıyas kuru ipucunda (Tur 91-E)', () => {
  // Tur 91-E: eski "(sipariş kuru)" eki ve "Teklifte kur … kullanılamaz" notu kaldırıldı — sipariş günü kuru artık İLK tercih
  // (teklif kuru geçerliyken de gelir); başlık teklifin KENDİ kurunu gösterir, kıyasta kullanılan kur (i) notunda.
  it('teklif kuruyla kıyas: not yok; sipariş günü kuru: kendi kur başlıkta, kıyas kuru notta; kendi kuru boş: "teklif kuru yok"', () => {
    const d = parseTeklifKarsilastirma({
      siparis: {},
      satirlar: [],
      sutunlar: [
        sut({ kiyas_kur: 30, kiyas_kur_en_az: 30, kiyas_kur_en_cok: 30 }),
        sut({ anahtar: '13|USD', kur_kaynagi: 'siparis', kiyas_kur: 31.5, kiyas_kur_en_az: 31.5, kiyas_kur_en_cok: 31.5, kur_farkli: true }),
        sut({ anahtar: '14|USD', kur_kaynagi: 'siparis', teklif_kur_durumu: 'supheli', sorunlu_kur: 0.03, kur: null, kur_en_az: null, kur_en_cok: null, kiyas_kur: 31.5, kiyas_kur_en_az: 31.5, kiyas_kur_en_cok: 31.5 }),
        sut({ anahtar: '15|USD', kur_kaynagi: 'karisik', kiyas_kur: null, kiyas_kur_en_az: 30, kiyas_kur_en_cok: 31.5 }),
      ],
    })
    const [teklif, siparis, supheli, karisik] = d!.sutunlar
    expect(kurIfadesi(teklif!)).toBe('kur 30,0000')
    expect(kurNotu(teklif!, null)).toBeNull()
    expect(kurIfadesi(siparis!)).toBe('kur 30,0000')
    expect(kurNotu(siparis!, null)).toBe(
      'Teklif kuru 30,0000 (bilgi). TL karşılığı kıyas kuruyla 31,5000 hesaplandı (sipariş günü kuru: aynı firmanın aynı para birimli siparişleri, sipariş tarihine en yakın, en çok ±7 gün).',
    )
    expect(kurIfadesi(supheli!)).toBe('teklif kuru şüpheli')
    expect(kurNotu(supheli!, null)).toMatch(/^Teklifte kur 0,0300 şüpheli, kullanılmadı\. TL karşılığı kıyas kuruyla 31,5000 hesaplandı \(sipariş günü kuru/)
    expect(kurNotu(karisik!, null)).toMatch(/TL karşılığı kıyas kuruyla 30,0000–31,5000 hesaplandı \(kaleme göre sipariş günü kuru/)
    for (const c of [teklif, siparis, supheli, karisik]) expect(kurNotu(c!, null) ?? '').not.toMatch(/teklif kuruyla hesaplanır|kullanılamaz/)
  })
  it('kur yok: sipariş günü kuru da yok denir', () => {
    const d = parseTeklifKarsilastirma({ siparis: {}, satirlar: [], sutunlar: [sut({ kur_durumu: 'yok', teklif_kur_durumu: 'yok', kur: null, kur_en_az: null, kur_en_cok: null })] })
    expect(kurNotu(d!.sutunlar[0]!, null)).toBe(
      'Teklifte kur değeri boş. Sipariş günü kuru da yok (aynı firmada aynı para birimli sipariş, ±7 gün). TL karşılığı hesaplanmadı; sıralamaya ve en ucuz hesabına girmez.',
    )
  })
})

// ── Teklifler › grup çekmecesi: Kur = teklifin kendi kuru, kıyas kuru ipucunda (Tur 91-E) ─────────────────────────────
describe('Teklifler grup çekmecesi: Kur sütunu', () => {
  it('çevrilen satırda Kur teklifin kendi kuru + "(kıyasta sipariş kuru)" eki; kıyasta kullanılan kur ipucunda', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return ok(ADMIN)
      if (url.pathname === '/api/quotes/comparisons') return ok({ data: [grup], total: 1, page: 1 })
      if (url.pathname === '/api/quotes/comparisons/K1')
        return ok({
          group: grup,
          quotes: [
            q(2, 'kaybetti', 123, { ham_fiyat: 4.1, ham_pb: 'EUR', kur_notu: NOT_USD, exchange_rate: 38, kur_kaynak: 'siparis', kiyas_kuru: 37.5, kiyas_pb_kuru: null }),
            q(1, 'kazandi', 100),
          ],
          basis: {},
          ayni_talep: [],
        })
      return undefined
    })
    renderApp('/teklifler?grup=K1')
    await screen.findByTestId('teklif-grubu')
    fireEvent.click(screen.getByRole('tab', { name: /^Teklifler/ }))
    const tablo = await screen.findByRole('grid', { name: 'Gruptaki teklifler' })
    const cevrilen = satirOf(await within(tablo).findByText('Uyd 2'))
    const ek = within(cevrilen).getByText('(kıyasta sipariş kuru)', { exact: false })
    const hucre = ek.parentElement as HTMLElement
    expect(hucre.textContent).toBe('38 (kıyasta sipariş kuru)')   // fmtSayi: anlamlı basamak (32,5 emsali t45b)
    expect(hucre.getAttribute('title')).toBe(`${NOT_USD} · kıyasta kullanılan EUR kuru 37,5`)
  })

  // Tur 91-G (1366 çekmecede "1,76 EUR (2,0…" ve "Kaybeden · en…"): rozet yalnız ayraçtan sarar, ek kesen sınıfın içinde değil
  it('"Kaybeden · en düşük" rozeti bölünmez boşluklu (ayraçtan sarar); orijinal ek kesen sınıfın içinde değil', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return ok(ADMIN)
      if (url.pathname === '/api/quotes/comparisons') return ok({ data: [grup], total: 1, page: 1 })
      if (url.pathname === '/api/quotes/comparisons/K1')
        return ok({ group: grup, quotes: [q(2, 'kaybetti', 123, { ham_fiyat: 4.1, ham_pb: 'USD', kur_notu: NOT_USD, is_lowest: true }), q(1, 'kazandi', 130)], basis: {}, ayni_talep: [] })
      return undefined
    })
    renderApp('/teklifler?grup=K1')
    await screen.findByTestId('teklif-grubu')
    fireEvent.click(screen.getByRole('tab', { name: /^Teklifler/ }))
    const tablo = await screen.findByRole('grid', { name: 'Gruptaki teklifler' })
    const satir = satirOf(await within(tablo).findByText('Uyd 2'))
    const rozet = within(satir).getByText('Kaybeden · en düşük').closest('.dui-badge') as HTMLElement
    expect(rozet.textContent).toBe('Kaybeden · en düşük')
    const [ek] = ekler(satir)
    expect(ek).toBeDefined()
    expect(ek!.closest('.dui-truncate, .dui-gtable__ad, .dui-gtable__not, .dui-table__kimlik')).toBeNull()
  })
})

// ── Dar kip (çekmece 560/420): ek değerin altında kendi satırında, rozet sarar — kesilmez (Tur 91-G) ──────────────────
describe('Dar tablo hücresi: orijinal ek ve uzun rozet kesilmez', () => {
  type R = { id: string; ad: string; fiyat: number; ham: number }
  const kolonlar: Column<R>[] = [
    { key: 'ad', header: 'Tedarikçi', cell: (r) => r.ad, compact: 'id' },
    { key: 'fiyat', header: 'Birim fiyat', tur: 'tutar', cell: (r) => hamEkli(`${r.fiyat} EUR`, r.ham, 'USD', 'kur notu'), compact: 'value' },
    { key: 'durum', header: 'Durum', tur: 'durum', cell: () => <StatusBadge kind="uyari">{'Kaybeden · en düşük'}</StatusBadge>, compact: 'status' },
  ]
  it('ek değer hücresinin doğrudan çocuğu (kesen sarmalayıcı yok); ui.css dar kipte eki blok yapar, rozeti sarar', () => {
    const { container } = render(<DataTable label="Dar" rows={[{ id: '1', ad: 'Uyd', fiyat: 1.76, ham: 2.03 }]} columns={kolonlar} rowKey={(r) => r.id} fit fitWidth={420} />)
    expect(screen.getByRole('grid', { name: 'Dar' })).toHaveClass('dui-table--dar')
    const ek = container.querySelector('.dui-table__row--dar .dui-gtable__ek') as HTMLElement
    expect(ek).not.toBeNull()
    expect(ek.parentElement).toHaveClass('dui-table__cell')
    expect(ek.closest('.dui-truncate')).toBeNull()
    const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
    expect(css).toMatch(/\.dui-table--dar \.dui-table__cell \.dui-gtable__ek \{[^}]*display: block;[^}]*white-space: normal;/)
    expect(css).toMatch(/\.dui-table--dar \.dui-table__cell \.dui-badge \{[^}]*white-space: normal;/)
  })
})

// ── Ürün › Fiyat geçmişi: teklif noktası ve son teklif cümlesi ────────────────────────────────────────────────
function seri(nokta: Record<string, unknown>) {
  return {
    anahtar: '1|TRY|AD', firma_id: 1, firma: 'Deneme Firma', para_birimi: 'TRY', birim: 'AD', birim_bilinmiyor: false,
    ozet: { alim: 2, olcekte: 2, supheli: 0, belirsiz: 0, gun: 2, birimsiz_haric: 0, agirlikli_ort: 130, en_dusuk: { fiyat: 120, tarih: '2026-01-10', tedarikci: 'Deneme Ted' }, son: null },
    grafik: true,
    alimlar: [
      { kalem_id: 1, order_id: 1, order_no: 'S-1', tarih: '2026-01-10', fiyat: 120, miktar: 10, tedarikci_id: 1, tedarikci: 'Deneme Ted', sinif: 'temiz', medyana_oran: null },
      { kalem_id: 2, order_id: 2, order_no: 'S-2', tarih: '2026-03-03', fiyat: 140, miktar: 10, tedarikci_id: 1, tedarikci: 'Deneme Ted', sinif: 'temiz', medyana_oran: null },
    ],
    gunler: [{ tarih: '2026-01-10', fiyat: 120, ayni_gun: 1, kalemler: [1] }, { tarih: '2026-03-03', fiyat: 140, ayni_gun: 1, kalemler: [2] }],
    degisim: [],
    aylik: [{ ay: '2026-01', fiyat: 120, alim: 1 }, { ay: '2026-02', fiyat: null, alim: 0 }, { ay: '2026-03', fiyat: 140, alim: 1 }],
    tedarikciler: [{ id: 1, ad: 'Deneme Ted', alim: 2 }],
    teklif: { durum: 'var', neden: null, noktalar: [{ kalem_id: 2, tarih: '2026-03-03', fiyat: 123, alim_fiyati: 140, rakip_fiyat: 123, pct: 13.82, ...nokta }], nedenler: {} },
  }
}
const yanit = (s: unknown) => ({ urun: { id: 77, kod: 'U77', ad: 'Deneme ürün' }, seriler: [s], para_birimleri: [], basis: { notr_esik_pct: 2, haric: { fiyatsiz: 0, tarihsiz: 0, birimsiz: 0 } } })
async function urun(body: unknown) {
  mockServer((url) => (url.pathname === '/api/products/77/fiyat-gecmisi' ? ok(body) : undefined))
  const r = sar(<UrunFiyatGecmisi id={77} />)
  await waitFor(() => expect(r.container.querySelector('[data-testid="teklif-cumle"]')).not.toBeNull())
  return r
}

describe('Ürün Fiyat geçmişi: teklif noktasının orijinali', () => {
  it('çevrilen noktada ipucu "TL karşılığıyla çevrildi: …", cümlede "· teklif 4,10 USD" eki', async () => {
    const { container, unmount } = await urun(yanit(seri({ ham_fiyat: 4.1, ham_pb: 'USD', kur_notu: NOT_USD, rakip_ham_fiyat: 4.1, rakip_ham_pb: 'USD', rakip_kur_notu: NOT_USD })))
    expect(container.querySelector('.dui-tplot__marker title')?.textContent).toContain(`TL karşılığıyla çevrildi: ${NOT_USD}`)
    const ek = screen.getByTestId('teklif-cumle').querySelector('.dui-gtable__ek')
    expect(ek?.textContent).toBe(' · teklif 4,10 USD')
    expect(ek?.getAttribute('title')).toBe(NOT_USD)
    unmount()
  })
  it('aynı para birimli noktada ipucunda çevrim yok, cümlede ek yok', async () => {
    const { container } = await urun(yanit(seri({})))
    const t = container.querySelector('.dui-tplot__marker title')?.textContent ?? ''
    expect(t).toContain('en ucuz teklifi')
    expect(t).not.toContain('çevrildi')
    expect(screen.getByTestId('teklif-cumle').querySelector('.dui-gtable__ek')).toBeNull()
  })
})

// ── Hazır rapor: "Diğer orijinal" Diğer hücresinin eki ───────────────────────────────────────────────────────
describe('Hazır rapor "Diğer orijinal" eki', () => {
  const ic: HazirSutun[] = [{ anahtar: 'diger_orijinal', baslik: 'Diğer orijinal', aciklama: 'Diğer teklifin orijinal fiyatı ve para birimi · TL karşılığıyla çevrildiyse', tur: 'text', toplanir: false, toplamAyrac: null, toplamKarisik: null } as HazirSutun]
  it('çevrilen satırda metin AYNEN, ipucu açıklama + değer; çevrim yoksa (null / boş) ek yok', () => {
    expect(icHucreEki({ diger_orijinal: 'orijinal 8,10 EUR' }, ic)).toEqual({
      metin: 'orijinal 8,10 EUR',
      ipucu: 'Diğer teklifin orijinal fiyatı ve para birimi · TL karşılığıyla çevrildiyse: orijinal 8,10 EUR',
    })
    expect(icHucreEki({ diger_orijinal: null }, ic)).toBeNull()
    expect(icHucreEki({ diger_orijinal: '' }, ic)).toBeNull()
  })
})
