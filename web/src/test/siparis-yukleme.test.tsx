/** Sipariş Yükleme Tipi (2026-10-04): çekmece kesin bilgi / hariç-kalemsiz / çelişki kaynağı / teklif ≠ sipariş ·
 * Analizler › Nakliye "Siparişlerde yükleme tipi" · TEK sözlük (kime ait). Fixture uydurma. */
import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { SiparisNakliye, parseSiparisNakliye } from '../drawer/SiparisNakliye'
import { YUKLEME_TIPI_ADI } from '../drawer/teklifKarsilastirmaVeri'
import { YUKLEME_ADI, parseNakliyeAnalizi } from '../pages/satinalma/nakliye'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })
const noop = () => {}

const TABAN = {
  kural_tanimli: true, neden: null, olasi: null, nakliye_mal_orani_pct: null, siparis_yalniz_nakliye: false,
  bagli_mal_siparisi: null, pencere_gun: 7, celiski: false, celiski_kaynagi: null, haric_kalemsiz: false,
  haric_kalemsiz_notu: null, teklif_farki: null, teklif: null, siparis: null,
}
const sip = (yt: string, kime: string | null) => ({ yukleme_tipi: yt, kime_ait: kime, karisik: false, kalem: 2, dagilim: [{ yukleme_tipi: yt, kime_ait: kime, kalem: 2 }] })

const HARIC_KALEMSIZ = {
  nakliye: {
    ...TABAN, durum: 'yok', ayri_nakliye: { yok: 'Siparişte: Nakliye hariç' },
    siparis: sip('nakliye_haric', 'Nakliye hariç'), haric_kalemsiz: true,
    haric_kalemsiz_notu: 'nakliye ayrı ödenmeli; kalemi bulunamadı',
  },
}
const SIP_CELISKI = {
  nakliye: {
    ...TABAN, durum: 'kesin',
    ayri_nakliye: { var: true, tutar_try: 50, kalem: 1, kur_yok: 0, kaynak: [{ order_id: 1, order_no: 'S-1', bag: 'ayni_siparis', kalem: 1, tutar_try: 50 }] },
    nakliye_mal_orani_pct: 5, siparis: sip('nakliye_dahil', 'Nakliye dahil'), celiski: true, celiski_kaynagi: 'siparis',
    teklif: { yukleme_tipi: 'nakliye_haric', etiket: 'Nakliye hariç', karisik: false, teklif: 1, teklif_no: 'T-1' },
    teklif_farki: { teklif: 'nakliye_haric', siparis: 'nakliye_dahil', not: 'teklifte Nakliye hariç, siparişte Nakliye dahil' },
  },
}
const KARISIK = {
  nakliye: {
    ...TABAN, durum: 'yok', ayri_nakliye: { yok: 'Siparişte: karışık (kalemlerde farklı)' },
    siparis: {
      yukleme_tipi: 'karisik', kime_ait: null, karisik: true, kalem: 3,
      dagilim: [{ yukleme_tipi: 'nakliye_haric', kime_ait: 'Nakliye hariç', kalem: 2 }, { yukleme_tipi: 'bilinmiyor', kime_ait: null, kalem: 1 }],
    },
  },
}

describe('Sipariş çekmecesi › Nakliye: sipariş Yükleme Tipi', () => {
  it('siparişte "hariç" + kalem yok: kesin bilgi + "kalemi bulunamadı"; "dahil olabilir" YOK', () => {
    render(<SiparisNakliye v={parseSiparisNakliye(HARIC_KALEMSIZ)!} onOpen={noop} tedarikci="Uyd Ted" />)
    expect(screen.getByTestId('nakliye-cumle')).toHaveTextContent(/Siparişte: Nakliye hariç kesin/)
    expect(screen.getByTestId('nakliye-haric-kalemsiz')).toHaveTextContent('nakliye ayrı ödenmeli; kalemi bulunamadı')
    expect(screen.getByTestId('siparis-nakliye')).not.toHaveTextContent(/dahil olabilir/)
  })

  it('sipariş "dahil" + ayrı nakliye: çelişki kaynağı sipariş; teklifte X, siparişte Y notu', () => {
    render(<SiparisNakliye v={parseSiparisNakliye(SIP_CELISKI)!} onOpen={noop} tedarikci="Uyd Ted" />)
    const s = screen.getByTestId('siparis-nakliye')
    expect(s).toHaveAttribute('data-celiski', 'evet')
    expect(within(s).getByText('siparişle çelişiyor')).toBeInTheDocument()
    expect(within(s).queryByText('teklifle çelişiyor')).toBeNull()
    expect(screen.getByTestId('nakliye-teklif-farki')).toHaveTextContent('teklifte Nakliye hariç, siparişte Nakliye dahil')
  })

  it('karışık sipariş: kesin denmez, dağılım yazılır', () => {
    render(<SiparisNakliye v={parseSiparisNakliye(KARISIK)!} onOpen={noop} tedarikci="Uyd Ted" />)
    expect(screen.getByTestId('nakliye-cumle')).toHaveTextContent('siparişte kalemlerin yükleme tipi farklı')
    expect(screen.getByTestId('nakliye-siparis-karisik')).toHaveTextContent(/Nakliye hariç 2 kalem · bilinmiyor 1 kalem/)
  })

  it('sütun yok: eski davranış — "dahil olabilir, bilinmiyor" + siparişte veri yok', () => {
    const v = parseSiparisNakliye({ nakliye: { ...TABAN, durum: 'yok', ayri_nakliye: { yok: 'dahil olabilir, bilinmiyor' } } })!
    render(<SiparisNakliye v={v} onOpen={noop} tedarikci="Uyd Ted" />)
    expect(screen.getByTestId('nakliye-cumle')).toHaveTextContent('Ayrı nakliye kalemi yok · dahil olabilir, bilinmiyor')
    expect(screen.getByText(/siparişte Yükleme Tipi sütunu yok/)).toBeInTheDocument()
  })
})

describe('TEK sözlük', () => {
  it('kime ait etiketleri; Analizler adı aynı sözlükten', () => {
    expect(YUKLEME_TIPI_ADI).toEqual({
      nakliye_dahil: 'Nakliye dahil', nakliye_haric: 'Nakliye hariç',
      kendi_aracimiz: 'Kendi aracımız', kargo: 'Kargo', kargo_karsi_odemeli: 'Kargo (karşı ödemeli)',
    })
    expect(YUKLEME_ADI.nakliye_haric).toBe(YUKLEME_TIPI_ADI.nakliye_haric)
  })
})

// m29b-nakliye.test.tsx ANALIZ fikstürünün kopyası (test dosyası içe aktarılamaz — describe blokları yeniden koşar)
const ANALIZ = {
  kural_tanimli: true, neden: null, veri_yok: false, kural: 'analiz kuralı', baglanti_kurali: 'bağ kuralı', pencere_gun: 7,
  toplam: { nakliye_try: 7010000, mal_try: 404000000, harcama_payi_pct: 1.7, siparis_nakliyeli: 1380, siparis_karma: 756, siparis_yalniz_nakliye: 624, kur_yok: 0 },
  baglanti: {
    kesin: { siparis: 756, nakliye_try: 3920000, kur_yok: 0 },
    olasi: { siparis: 401, nakliye_try: 1740000, kur_yok: 0 },
    baglanamayan: { siparis: 223, nakliye_try: 1350000, kur_yok: 0 },
  },
  ayri_odenen: { nakliyeli: { tedarikci: 38, mal_try: 211300000, pay_pct: 67 }, nakliyesiz: { tedarikci: 175, mal_try: 104600000, pay_pct: 33, not: 'dahil olabilir, bilinmiyor' }, kural: 'pay kuralı' },
  tedarikci: [
    { supplier_id: 1, tedarikci: 'Uyd Çelik', nakliye_try: 1210000, nakliye_kesin_try: 1210000, nakliye_olasi_try: null, nakliye_baglanamayan_try: null, mal_try: 41300000, oran_pct: 2.93, nakliye_kalem: 142, siparis_kesin: 142, siparis_olasi: 0, siparis_baglanamayan: 0, teklif_yukleme: { nakliye_haric: 3 } },
  ],
  tedarikci_sayisi: 1,
  malin_yuzdesi: { tedarikci: 1, nakliye_try: 1210000, mal_try: 41300000, oran_pct: 2.93, olasi_try: 0, baglanamayan_try: 0, kur_yok: 0, kural: 'malın yüzdesi kuralı' },
  ayri_nakliyesiz_tedarikci: { sayi: 0, ilk: [], not: 'dahil olabilir, bilinmiyor' },
  firma: [{ company_id: 1, firma: 'Uyd A', nakliye_try: 3430000, nakliye_kalem: 10 }],
  kategori: [{ kategori: 'Kağıt', nakliye_try: 2380000, nakliye_kalem: 5 }],
  egilim: [{ ay: '2024-01', nakliye_try: 500000 }, { ay: '2024-02', nakliye_try: 600000 }],
  teklif_yukleme: { teklif: 17042, bilinen: 17042, veri_yok: false, kural: 't', dagilim: [{ yukleme_tipi: 'nakliye_dahil', etiket: 'Nakliye dahil', teklif: 15114, pay_pct: 88.7 }] },
  basis: { kalem: 30000, nakliye_kalem: 1400, kur_yok: 0, siparis: 4618, tedarikci: 214 },
}

const analizHandler = (nak: unknown): Handler => (url) => (url.pathname === '/api/analytics/nakliye' ? ok(nak) : happyHandler(url, {}))
const SY = {
  siparis: 3, bilinen: 3, veri_yok: false, neden: null, kural: 'sipariş kuralı',
  dagilim: [
    { yukleme_tipi: 'nakliye_haric', kime_ait: 'Nakliye hariç', siparis: 2, tutar_try: 1500, kur_yok: 0, pay_pct: 66.67 },
    { yukleme_tipi: 'karisik', kime_ait: 'karışık (kalemlerde farklı)', siparis: 1, tutar_try: null, kur_yok: 1, pay_pct: 33.33 },
  ],
}

describe('Analizler › Nakliye: siparişlerde yükleme tipi', () => {
  it('parse: dağılım sunucudan', () => {
    const a = parseNakliyeAnalizi({ ...ANALIZ, siparis_yukleme: SY })!
    expect(a.siparis?.dagilim.map((d) => [d.tip, d.siparis, d.tutar])).toEqual([['nakliye_haric', 2, 1500], ['karisik', 1, null]])
    expect(parseNakliyeAnalizi(ANALIZ)!.siparis).toBeNull()
  })

  it('ekran: tekliflerdekinin yanında aynı bileşen; sipariş sayısı ve tutar', async () => {
    mockServer(analizHandler({ ...ANALIZ, siparis_yukleme: SY }))
    renderApp('/analizler/nakliye')
    const l = await screen.findByRole('list', { name: 'Siparişlerde yükleme tipi' })
    expect(within(l).getByText('Nakliye hariç')).toBeInTheDocument()
    expect(within(l).getByText('karışık (kalemlerde farklı)')).toBeInTheDocument()
    expect(l).toHaveTextContent(/2 sipariş · 1\.500 TL · %66,7/)
    expect(l).toHaveTextContent(/1 sipariş · kur yok/)
    expect(screen.getByRole('list', { name: 'Tekliflerde yükleme tipi' })).toBeInTheDocument()
  })

  it('veri yok: "Sipariş dökümüne Yükleme Tipi sütunu eklenince açılır" (0 değil)', async () => {
    mockServer(analizHandler({ ...ANALIZ, siparis_yukleme: { siparis: 4, bilinen: 0, veri_yok: true, neden: 'Sipariş dökümüne Yükleme Tipi sütunu eklenince açılır', kural: 'k', dagilim: [] } }))
    renderApp('/analizler/nakliye')
    expect(await screen.findByText('Siparişlerde Yükleme Tipi yok')).toBeInTheDocument()
    expect(screen.getByText(/Sipariş dökümüne Yükleme Tipi sütunu eklenince açılır/)).toBeInTheDocument()
  })
})
