/**
 * m29a (Mesaj 29 · m29-teklif-sartlar): teklif karşılaştırma pop-up'ının "Ticari şartlar" bloğu, Toplam maliyet satırı,
 * "Sırala: Birim fiyat / Toplam maliyet", en ucuz fiyat ≠ en ucuz toplam cümlesi ve başlık etiketleri; teklif grubu
 * çekmecesinin nokta grafiği + "Ticari şartlar" sekmesi; "En ucuz teklif seçilmedi" bulgusunun iki sayısı. Arayüz
 * HESAPLAMAZ: sıra, en ucuz fiyat/toplam ve toplam maliyet sunucudan (fixture değerleri elle). Uydurma veri.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/query'
import { TeklifKarsilastirmaPopup } from '../drawer/TeklifKarsilastirma'
import {
  nakliyeBedeliMetni,
  parseTeklifKarsilastirma,
  siraliSutunlar,
  sutunEtiketleri,
  teklifPopup,
  ticariCumle,
  ticariSayac,
  toplamMaliyetMetni,
} from '../drawer/teklifKarsilastirmaVeri'
import { bulguSeridi, parseBulgular, toplamMaliyetCumlesi } from '../pages/BulgularPage'
import { ADMIN, mockServer, renderApp } from './harness'

const sut = (o: Record<string, unknown>) => ({
  tedarikci_kodu: null, para_birimi: 'TL', para_birimi_ham: 'TRY', yerel: true, kur_durumu: 'gecerli', kur: null, kur_en_az: null, kur_en_cok: null,
  medyan_kur: null, sorunlu_kur: null, siparis_kuru: null, kur_farkli: false, secilen: false, en_dusuk_sutun: false, teklif_verilen_kalem: 1,
  eksik_kalem: 0, en_dusuk_kalem: 0, termine_uyan: null, termin_bilinen: 0, odeme_vadesi: null, secilene_gore: null, secilene_gore_kalem: null,
  ticari_sart_karisik: [], nakliye_bedeli: null, sart_farki: null, secilene_gore_toplam_maliyet: null, secilene_gore_toplam_maliyet_notu: null,
  en_ucuz_toplam_sutun: false, toplam_maliyet_notu: null,
  ...o,
})
const ts = (yt: string | null, odeme: string | null, gun: number | null, son: string | null = null) => ({ yukleme_tipi: yt, odeme_kosulu: odeme, teslim_gunu: gun, gecerlilik_tarihi: son })
const A = '1|TL' // Uyd Mavi — fiyatta en ucuz, Nakliye Hariç, bedel bilinmiyor
const B = '2|TL' // Uyd Yesil — seçilen, Nakliye Hariç, bedel siparişten
const C = '3|TL' // Uyd Sari — Nakliye Dahil, bilinen toplamda en ucuz
const D = '4|TL' // Uyd Mor — Kendi Aracımız
const h = (fiyat: number, tutar: number) => ({ birim_fiyat: fiyat, para_birimi: 'TRY', kur: null, tl_birim: fiyat, tutar, tl_tutar: tutar, teklif_miktari: null, miktar_farkli: false, tarih: '2025-02-02', adet: 1, termin: null, termin_gecikme_gun: null, son_alima_gore_pct: null })
export const YANIT = {
  siparis: { id: 1, siparis_no: 'UYD-1', para_birimi: 'TRY', kur: null, tedarikci_id: 2, tedarikci: 'Uyd Yesil' },
  teklif_sayisi: 4, eslesmeyen_teklif: 0, kalem_sayisi: 1, karsilastirilabilir: 4, neden: null, tum_yerel: true, termin_var: false, secilen: B,
  sutunlar: [
    sut({ anahtar: A, tedarikci_id: 1, tedarikci: 'Uyd Mavi', en_dusuk_sutun: true, toplam: 900, toplam_tl: 900, secilene_gore: -100, secilene_gore_kalem: 1, ticari_sartlar: ts('nakliye_haric', '30 GÜN', 21, '2025-03-01'), toplam_maliyet: null, toplam_maliyet_notu: 'nakliye hariç · bedeli bilinmiyor', sart_farki: 'fark ticari şarttan olabilir: ödeme koşulu farklı (30 GÜN / 60 GÜN)' }),
    sut({ anahtar: B, tedarikci_id: 2, tedarikci: 'Uyd Yesil', secilen: true, toplam: 1000, toplam_tl: 1000, ticari_sartlar: ts('nakliye_haric', '60 GÜN', 14), nakliye_bedeli: 80, toplam_maliyet: 1080, toplam_maliyet_notu: 'nakliye bedeli siparişin ayrı nakliye kaleminden' }),
    sut({ anahtar: C, tedarikci_id: 3, tedarikci: 'Uyd Sari', en_ucuz_toplam_sutun: true, toplam: 1050, toplam_tl: 1050, secilene_gore: 50, secilene_gore_kalem: 1, ticari_sartlar: ts('nakliye_dahil', '45 GÜN', null), toplam_maliyet: 1050, secilene_gore_toplam_maliyet: -30 }),
    sut({ anahtar: D, tedarikci_id: 4, tedarikci: 'Uyd Mor', toplam: 1100, toplam_tl: 1100, secilene_gore: 100, secilene_gore_kalem: 1, ticari_sartlar: ts('kendi_aracimiz', null, null), toplam_maliyet: null, toplam_maliyet_notu: 'kendi aracımız · bedeli bilinmiyor' }),
  ],
  satirlar: [{ no: 1, kalem_id: 1, urun_id: 1, kalem: 'Uyd Urun', urun_kodu: 'P1', miktar: 10, birim: 'KG', istenen_termin: null, hucreler: { [A]: h(90, 900), [B]: h(100, 1000), [C]: h(105, 1050), [D]: h(110, 1100) }, en_dusuk: [A], son_alim: null }],
  analiz: { en_buyuk_fark: [] },
  ticari_ozet: {
    en_ucuz_fiyat: A, en_ucuz_toplam: C, durum: 'karsilastirilamaz', sutun: 4, yukleme_tipi_bilinen: 4, nakliye_bedeli_bilinen: 1, nakliye_bedeli_gereken: 3,
    teslim_gunu_bilinen: 2, toplam_maliyet_bilinen: 2, toplam_maliyet_sira: [C, B, A, D], kural: 'ozet kurali',
  },
  basis: { kural: { tl_karsiligi: 'x', secilene_gore: 'y' }, kur_suphe_kat: 5, toplam_maliyet: 'toplam maliyet kurali' },
}

afterEach(() => {
  vi.unstubAllGlobals()
  teklifPopup.kapat()
})

describe('ticari şartlar: sunucu çıktısından görünüm (hesap yok)', () => {
  const d = parseTeklifKarsilastirma(YANIT)!
  const c = (a: string) => d.sutunlar.find((x) => x.anahtar === a)!
  it('Sırala: birim fiyat = sunucu sırası, toplam maliyet = sunucunun toplam sırası (bilinmeyen sonda)', () => {
    expect(siraliSutunlar(d, 'fiyat').map((x) => x.tedarikci)).toEqual(['Uyd Mavi', 'Uyd Yesil', 'Uyd Sari', 'Uyd Mor'])
    expect(siraliSutunlar(d, 'toplam').map((x) => x.tedarikci)).toEqual(['Uyd Sari', 'Uyd Yesil', 'Uyd Mavi', 'Uyd Mor'])
  })
  it('başlık etiketleri: ayrışmada "En ucuz fiyat" / "En ucuz toplam · bilinen" + seçilen', () => {
    expect(sutunEtiketleri(c(A), d)).toEqual(['En ucuz fiyat'])
    expect(sutunEtiketleri(c(C), d)).toEqual(['En ucuz toplam · bilinen'])
    expect(sutunEtiketleri(c(B), d)).toEqual(['Siparişte seçilen'])
    // ayrışma yoksa eski etiket (Mesaj 20) korunur
    const ayni = { ...d, ticariOzet: { ...d.ticariOzet, durum: 'ayni' as const } }
    expect(sutunEtiketleri(c(A), ayni)).toEqual(['En düşük · ortak kalemde'])
  })
  it('nakliye bedeli ve toplam maliyet hücreleri: siparişten · dahil · bizde · bilinmiyor · "+ nakliye"', () => {
    expect(nakliyeBedeliMetni(c(B))).toEqual({ deger: '80', alt: 'siparişten', bos: null })
    expect(nakliyeBedeliMetni(c(C)).bos).toBe('dahil')
    expect(nakliyeBedeliMetni(c(D)).bos).toBe('bizde · bedel yok')
    expect(nakliyeBedeliMetni(c(A)).bos).toBe('bilinmiyor')
    expect(toplamMaliyetMetni(c(A))).toMatchObject({ deger: '900', ek: '+ nakliye' })
    expect(toplamMaliyetMetni(c(D))).toMatchObject({ deger: '1.100', ek: '+ kendi aracımız' })
    expect(toplamMaliyetMetni(c(B))).toEqual({ deger: '1.080', ek: null, not: null })
  })
  it('sayaç ve cümle: en ucuz fiyatın toplamı bilinmiyorsa "karşılaştırılamaz" — ayrışma iddia edilmez', () => {
    expect(ticariSayac(d.ticariOzet)).toBe('yükleme tipi 4 / 4 · nakliye bedeli 1 / 3 · teslim günü 2 / 4')
    const cu = ticariCumle(d)!
    expect(cu.baslik).toBe('Toplam maliyet karşılaştırılamaz.')
    expect(cu.govde).toContain('Fiyatta en ucuz Uyd Mavi; toplam maliyeti bilinmiyor.')
    const ayr = { ...d, ticariOzet: { ...d.ticariOzet, durum: 'ayrisiyor' as const, enUcuzFiyat: B } }
    expect(ticariCumle(ayr)!.baslik).toBe('En ucuz fiyat, toplam maliyette en ucuz değil.')
    expect(ticariCumle(ayr)!.govde).toContain('Uyd Yesil fiyatta en ucuz; Nakliye hariç, nakliye bedeli 80 TL → toplam 1.080 TL. Bilinen toplamda en ucuz Uyd Sari: 1.050 TL, Nakliye dahil.')
    expect(ticariCumle({ ...d, ticariOzet: { ...d.ticariOzet, durum: 'ayni' as const } })).toBeNull()
  })
})

function ciz() {
  mockServer((u) => (u.pathname === '/api/orders/1/teklif-karsilastirma' ? { status: 200, body: YANIT } : undefined))
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  render(
    <QueryClientProvider client={qc}>
      <TeklifKarsilastirmaPopup orderId={1} donus={null} onKucult={vi.fn()} onKapat={vi.fn()} onTedarikci={vi.fn()} />
    </QueryClientProvider>,
  )
}

describe('pop-up çizimi: Ticari şartlar bloğu', () => {
  it('blok fiyatın altında; bilinmeyen gizlenmez (taralı "veri yok"); Sırala sütun sırasını değiştirir', async () => {
    ciz()
    await screen.findAllByTestId('tk-sutun-ad')
    expect(screen.getByTestId('tk-ticari-bas').textContent).toContain('yükleme tipi 4 / 4 · nakliye bedeli 1 / 3')
    expect(screen.getAllByTestId('tk-yukleme-tipi').map((x) => x.textContent)).toEqual(['Nakliye hariç', 'Nakliye hariç', 'Nakliye dahil', 'Kendi aracımız'])
    expect(screen.getAllByTestId('tk-toplam-maliyet').map((x) => x.textContent)).toEqual(['900 + nakliye', '1.080', '1.050', '1.100 + kendi aracımız'])
    // Ödeme şekli / Teslim şekli hiçbir sütunda yok → 4'er taralı "veri yok" hücresi (satır gizlenmez)
    const tablo = screen.getByTestId('tk-tablo')
    expect(tablo.querySelectorAll('.dui-pivot__bos--tarali').length).toBeGreaterThanOrEqual(8)
    expect(within(tablo).getByText('Ödeme şekli')).toBeTruthy()
    expect(within(tablo).getByText('Teslim şekli · Incoterms')).toBeTruthy()
    expect(screen.getAllByTestId('tk-toplam-maliyet-farki').map((x) => x.textContent)).toEqual(['bilinmiyor', '0 · seçilen', '−30', 'bilinmiyor'])
    expect(screen.getByTestId('tk-ticari-cumle').textContent).toContain('Uyd Mavi')
    expect(screen.getAllByTestId('tk-sutun-etiket').map((x) => x.textContent)).toEqual(['En ucuz fiyat', 'Siparişte seçilen', 'En ucuz toplam · bilinen'])
    fireEvent.click(within(screen.getByTestId('tk-sirala')).getByRole('radio', { name: 'Toplam maliyet' }))
    expect(screen.getAllByTestId('tk-sutun-ad').map((x) => x.textContent)).toEqual(['Uyd Sari', 'Uyd Yesil', 'Uyd Mavi', 'Uyd Mor'])
  })
})

describe('Bulgular › En ucuz teklif seçilmedi: iki sayı (KAPI 5)', () => {
  const satir = { ad: 'Uyd Urun', alt: 'Uyd Yesil', deger: '100 → en ucuz 95 TRY', tutar_try: 50, cekmece: { kind: 'kalem', id: 1 }, toplam_maliyet_try: 130, not: 'fark ticari şarttan olabilir: nakliye dahil (seçilen: nakliye hariç)' }
  const v = parseBulgular({
    items: [{
      kural: 'en-ucuz-teklif', alan: 'Fiyat', baslik: 'En ucuz teklif seçilmedi · kalem', olcu: 'en ucuz teklife göre', grup: 'firsat', hedef: '/teklifler', hedef_ad: 'Teklifler',
      hesap: 'bulgu', sayi: 2, birim: 'kalem', tutar_try: 75, kur_yok: 0, haric: [], durum: 'acik',
      toplam_maliyet: { tutar_try: 130, bilinen: 1, toplam: 2, bilinmiyor: 1, sart_farkli: 1, kural: 'tm kurali' },
      kanit: { sutunlar: ['Ürün · tedarikçi', 'Fiyat', 'TRY', 'Toplam maliyet farkı · bilinen', 'Ticari şart'], satirlar: [satir], toplam: 2 },
    }],
    sayac: {}, kapsam: {},
  })!
  const b = v.items[0]!
  it('şerit: ana sayı bilinen toplam maliyet farkı, fiyat farkı yanında', () => {
    const s = bulguSeridi(b, { kisitli: true })
    expect(s.slice(0, 2).map((x) => [x.label, x.value])).toEqual([['Toplam maliyet farkı', '130'], ['Fiyat farkı', '75']])
    expect(s[0]!.sub).toBe('bilinen · 1 / 2 kalem')
    expect(b.kanit.satirlar[0]).toMatchObject({ toplamMaliyet: 130, not: satir.not })
  })
  it('kanıt cümlesi: fiyat farkı ve bilinen fark ayrı; bilinmeyen kalem sayılır, 0 denmez', () => {
    expect(toplamMaliyetCumlesi(b)).toBe('Fiyata bakınca 75 TL kaçmış görünüyor; nakliye hesaba katılınca bilinen fark 130 TL (1 / 2 kalem). 1 kalemde fark ticari şarttan olabilir, 1 kalemde toplam maliyet bilinmiyor.')
    expect(toplamMaliyetCumlesi({ tutar: 75, toplamMaliyet: { ...b.toplamMaliyet!, tutar: null, bilinen: 0 } })).toContain('fark hiçbir kalemde bilinmiyor')
    expect(toplamMaliyetCumlesi({ tutar: 75, toplamMaliyet: null })).toBeNull()
  })
})

describe('Teklif grubu çekmecesi: fiyat → toplam maliyet ve Ticari şartlar sekmesi', () => {
  it('nokta grafiği tutar varsa; sekmede kazanan ile en ucuz yan yana, farklı şart işaretli, bilinmeyen "veri yok"', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/quotes/comparisons/K1')
        return {
          status: 200,
          body: {
            group: { key: 'K1', product_code: 'UYD-1', product_name: 'Uyd Ürün', product_id: 5, currency: 'TRY', quote_count: 2, supplier_count: 2, min_price: 10, overpaid: 20, overpaid_status: 'computed', winner_is_cheapest: false, fiyat_farki: 20, toplam_maliyet_farki: null, toplam_maliyet_notu: 'toplam maliyet farkı bilinmiyor: nakliye hariç · bedeli bilinmiyor', sart_farki: 'fark ticari şarttan olabilir: nakliye hariç (seçilen: nakliye dahil)', winner: { supplier_name: 'Uyd Kazanan', quote_price: 12, ordered_qty: 10, order_ids: [9], order_nos: ['S9'] } },
            quotes: [
              { id: 1, supplier_id: 3, supplier_name: 'Uyd Kazanan', price: 12, currency: 'TRY', is_winner: true, is_lowest: false, excluded_reason: null, notes: null, ticari_sartlar: ts('nakliye_dahil', '60 GÜN', 14), tutar: 120, toplam_maliyet: 120 },
              { id: 2, supplier_id: 4, supplier_name: 'Uyd Ucuz', price: 10, currency: 'TRY', is_winner: false, is_lowest: true, excluded_reason: null, ticari_sartlar: ts('nakliye_haric', '60 GÜN', null), tutar: 100, toplam_maliyet: null, toplam_maliyet_notu: 'nakliye hariç · bedeli bilinmiyor' },
            ],
            basis: {},
            ticari_ozet: { yukleme_tipi: { bilinen: 2, teklif: 2 }, nakliye_bedeli: { bilinen: 0, gereken: 1 }, miktar: 10, kural: 'grup kurali' },
          },
        }
      return undefined
    })
    renderApp('/teklifler?grup=K1')
    const cek = await screen.findByTestId('teklif-grubu')
    const grafik = within(cek).getByTestId('grup-toplam-maliyet')
    expect(within(grafik).getByText(/Uyd Ucuz · Nakliye hariç, toplam bilinmiyor/)).toBeTruthy()
    expect(within(grafik).getAllByRole('img').length).toBe(3) // kazanan 2 nokta (tutar + toplam), ucuz yalnız tutar
    expect(within(cek).getByText('0 / 1')).toBeTruthy() // nakliye bedeli: hariç tekliflerde bilinen
    fireEvent.click(screen.getByRole('tab', { name: /^Ticari şartlar/ }))
    const t = await screen.findByTestId('grup-sart-tablosu')
    expect(within(t).getAllByRole('img', { name: 'farklı şart' }).length).toBe(1) // yalnız yükleme tipi (ödeme koşulu aynı)
    expect(within(t).getAllByText('veri yok').length).toBeGreaterThanOrEqual(4) // ödeme şekli + teslim şekli × 2
    expect(screen.getByTestId('grup-sart-farki').textContent).toContain('nakliye hariç (seçilen: nakliye dahil)')
  })
})
