import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, excelOgesi, mockServer, renderApp, type Handler } from './harness'
import { buildFiyatSentence, parseFiyat } from '../pages/FiyatPage'
import { buildPortfoySentence, parsePortfoy } from '../pages/PortfoyPage'
import { buildNakitSentence, parseNakit } from '../pages/MaliIslerPage'
import { heatStep } from '../ui'
import { suzgecMetni } from '../pages/TedarikcilerPage'
import { buildAbc } from '../pages/AnalizPage'

/** Tur 5 E2a — Analizler: Fiyat · Tedarikçi portföyü · Nakit ve vade (r2) + D açığı (tedarikçi listesi süzgeci).
 * Uydurma fixture; gerçek firma/ürün adı yok. */

type Res = { status: number; body?: unknown; headers?: Record<string, string> }
const ok = (body: unknown): Res => ({ status: 200, body })
// firma renk tablosu harcamaya göre: Firma Bir (renk 0), Firma İki (1), Firma Üç (2)
const FIRMALAR = [
  { id: 7, name: 'Firma Bir', code: 'F1', total_spend: 900 },
  { id: 8, name: 'Firma İki', code: 'F2', total_spend: 500 },
  { id: 9, name: 'Firma Üç', code: 'F3', total_spend: 100 },
]
const DONEM = { baslangic: '2026-01-02', bitis: '2026-07-23', ay: 7, gun: 203, aylar: ['2026-01', '2026-02', '2026-03'], metin: 'dönem (7 ay)' }
const BASIS = { donem: DONEM, karsilastirma: { onceki_yil_verisi: false, yil: 2026 }, birim_bilinmeyen_kalem: 4 }

const FIYAT = {
  endeks: {
    aylar: ['2026-01', '2026-02', '2026-03'],
    etiketler: ['Oca', 'Şub', 'Mar'],
    seriler: [
      { currency: 'TL', degerler: [100, 110, 142], urun: 20, degisim_pct: 42, zincir_koptu: false },
      { currency: 'EUR', degerler: [100, null, null], urun: 3, degisim_pct: null, zincir_koptu: true },
      { currency: 'GBP', degerler: [null, null, 100], urun: 0, degisim_pct: null, zincir_koptu: false },
    ],
  },
  isi_haritasi: {
    aylar: ['2026-01', '2026-02', '2026-03'],
    etiketler: ['Oca', 'Şub', 'Mar'],
    satirlar: [{ product_id: 1, product_name: 'Ürün Alfa', currency: 'TL', degisim_pct: [0, null, 25] }],
    aday: 9,
  },
  onceki_alim: { kalem: 516, karsilastirilan: 900, etki_try: 8_100_000, kur_yok: 2 },
  konsolidasyon: { toplam_try: 11_900_000, satirlar: [{ product_id: 1, product_name: 'Ürün Alfa', etki_try: 500_000 }], diger: { urun: 30, etki_try: 11_400_000 }, kur_yok: 0, kural: 'kural metni' },
  kardes: { anahtar: 2, etki_ucuza_try: 6_500_000, etki_ortalamaya_try: 4_000_000, satirlar: [{ product_id: 1, product_name: 'Ürün Alfa', currency: 'TL', pahali_firma: 'Firma İki', ucuz_firma: 'Firma Bir', fark_pct: 42.6 }] },
  anomali: { kalem: 19, tutar_try: 100, liste: [] },
  belirsiz: { kalem: 4, tutar_try: 10 },
  suphe: { kalem: 27, tutar_try: 50, liste: [{ item_id: 5, order_id: 55, order_no: 'S-55', product_name: 'Ürün Beta', company: 'Firma Bir', unit_price: 1000, currency: 'TL', medyan: 10, oran: 100 }] },
  basis: BASIS,
}

const PORTFOY = {
  ozet: { tedarikci: 627, firma: 3 },
  segmentler: {
    satirlar: [
      { segment: 'strategic', tedarikci: 12, harcama_try: 580, pay_pct: 58.4, tek_kaynakli: 3 },
      { segment: 'important', tedarikci: 61, harcama_try: 302, pay_pct: 30.2, tek_kaynakli: 0 },
      { segment: 'transactional', tedarikci: 120, harcama_try: 60, pay_pct: 6, tek_kaynakli: 0 },
      { segment: 'routine', tedarikci: 434, harcama_try: 54, pay_pct: 5.4, tek_kaynakli: 0 },
    ],
    kur_yok: 0,
    kural: 'segment kuralı',
    tek_kaynak_notu: 'tek kaynak notu',
  },
  hhi: {
    satirlar: [
      { grup_id: 1, grup: 'Grup A', hhi: 8420, tedarikci: 2, harcama_try: 100, yogun: true },
      { grup_id: 2, grup: 'Grup B', hhi: 1480, tedarikci: 30, harcama_try: 50, yogun: false },
    ],
    esik: 2500,
    kategorisiz_kalem: 3,
  },
  kazanim: { satirlar: [{ supplier_id: 4, supplier: 'Tedarikçi K', talep: 12, kazanilan: 3, oran_pct: 25, esik_ustu: true }], tedarikci: 5, hic_kazanamayan: 1, min_talep: 10, esik_pct: 20 },
  artis: { satirlar: [{ supplier_id: 6, supplier: 'Tedarikçi A', aylik_pct: 2.1, urun: 4 }], tedarikci: 214, grup_medyan_pct: 0.9, min_ara_gun: 30 },
  kuyruk: { bas_tedarikci: 73, bas_pay_pct: 88.6, kuyruk_tedarikci: 554, kuyruk_pay_pct: 11.4, kuyruk_harcama_try: 42_800_000, tek_siparisli: 318, ortalama_siparis_try: 38_000 },
  ortak: { tedarikci: 86, satirlar: [{ supplier_id: 2, supplier: 'Ortak Ted', firmalar: [{ company: 'Firma İki', harcama_try: 70 }, { company: 'Firma Bir', harcama_try: 30 }] }] },
  basis: BASIS,
}

const NAKIT = {
  pesin_kart: {
    satirlar: [{ company_id: 7, company: 'Firma Bir', harcama_try: 900, pesin_pct: 31, kart_pct: 4 }],
    diger: { company: null, firma: 2, harcama_try: 600, pesin_pct: 21, kart_pct: 3 },
    grup_pesin_pct: 19,
    grup_kart_pct: 3,
    kur_yok: 0,
  },
  vade: {
    satirlar: [{ supplier_id: 3, supplier: 'Ted Vade', etki_try: 14_600_000, noktalar: [{ company_id: 9, company: 'Firma Üç', gun: 30 }, { company_id: 7, company: 'Firma Bir', gun: 90 }] }],
    tedarikci: 5,
    farkli_vadeli: 3,
    etki_try: 14_600_000,
    ortalama_ek_gun: 38,
    kural: 'vade kuralı',
  },
  doviz: {
    satirlar: [
      { currency: 'TL', tutar: 172, tutar_try: 172, pay_pct: 46, kur_yok: 0 },
      { currency: 'GBP', tutar: 9400, tutar_try: null, pay_pct: null, kur_yok: 1 },
    ],
    doviz_pay_pct: 54,
    kur_yok: 1,
  },
  yaslandirma: {
    kovalar: [
      { kova: '0-30', kalem: 3, tutar_try: 2_800_000 },
      { kova: '31-90', kalem: 5, tutar_try: 16_200_000 },
      { kova: '91-180', kalem: 4, tutar_try: 20_400_000 },
      { kova: '180+', kalem: 0, tutar_try: 0 },
    ],
    tarih_yok: { kova: 'tarih yok', kalem: 0, tutar_try: 0 },
    kalem: 12,
    toplam_try: 39_400_000,
    otuz_ustu_try: 36_600_000,
  },
  faturali_teslimsiz: { kalem: 18, tutar_try: 3_100_000, pesin: { kalem: 11, tutar_try: 2_200_000 }, vadeli_ya_da_bilinmeyen: { kalem: 7, tutar_try: 900_000 }, kural: 'kural' },
  kilitli: [
    { key: 'odeme_tarihi', sutun: 'gerçek ödeme tarihi', neden: 'Gerçek DPO için gerekli.' },
    { key: 'cari_bakiye', sutun: 'tedarikçi bakiye dökümü', neden: 'Borç yaşlandırma için gerekli.' },
  ],
  basis: BASIS,
}

function handler(extra: Record<string, () => Res> = {}): Handler {
  return (url) => {
    const f = extra[url.pathname]
    if (f) return f()
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(FIRMALAR)
      case '/api/analiz/fiyat':
        return ok(FIYAT)
      case '/api/analiz/portfoy':
        return ok(PORTFOY)
      case '/api/analiz/nakit':
        return ok(NAKIT)
    }
    return undefined
  }
}

// ── Fiyat ────────────────────────────────────────────────────────────────────

describe('Fiyat (E2a)', () => {
  it('karar cümlesi: TRY endeksi + son alıma göre pahalı + konsolidasyon; dönem dili (X4)', () => {
    const f = parseFiyat(FIYAT)!
    const text = buildFiyatSentence(f).map((p) => (typeof p === 'string' ? p : p.text)).join('')
    expect(text).toContain('TL fiyatları dönem (7 ay) %42,0 arttı')
    expect(text).toContain('516 kalem son alıma göre pahalı (8,1 Mn TL)')
    expect(text).toContain('hep en ucuzdan alınsaydı 11,9 Mn daha az ödenirdi.')
  })

  it('veri yoksa cümle uydurulmaz (boş parça → "veri yok")', () => {
    const f = parseFiyat({ endeks: { seriler: [{ currency: 'TL', degerler: [100], urun: 0, degisim_pct: null }] }, onceki_alim: { kalem: 0, etki_try: null }, konsolidasyon: { toplam_try: null }, basis: {} })!
    expect(buildFiyatSentence(f)).toEqual([])
  })

  it('ısı basamakları: ±%2 dahil nötr, 20 ve üstü uç', () => {
    expect(heatStep(2)).toBe(0)
    expect(heatStep(-2)).toBe(0)
    expect(heatStep(5)).toBe(1)
    expect(heatStep(-10)).toBe(-2)
    expect(heatStep(20)).toBe(3)
  })

  it('ekran: kural bir kez yazılı (X6), X1 notu, ısı haritası boş hücre taralı, tek aylık seri çizilmez, süzgeç API’ye gider', async () => {
    const { calls } = mockServer(handler())
    renderApp('/analizler/fiyat?firma=7&yil=2026')
    expect(await screen.findByText(/516 kalem/)).toBeInTheDocument()
    // mesaj18: cümle kuralı (i) içinde — kural yine BİR kez yazılı
    expect(screen.queryByText(/Karşılaştırma kuralı \(bu ekranın tümü\)/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Cümle kuralı' }))
    expect(screen.getAllByText(/Karşılaştırma kuralı \(bu ekranın tümü\)/)).toHaveLength(1)
    expect(screen.getByTestId('karsilastirma-kurali')).toHaveTextContent('aynı ürün kodu, aynı para birimi')
    expect(screen.getByText(/yıl karşılaştırması henüz yok/)).toBeInTheDocument()
    const isi = screen.getByRole('table', { name: 'Fiyat değişimi ısı haritası' })
    expect(within(isi).getAllByText('veri yok')).toHaveLength(1) // Şub: alım yok → taralı, 0 değil
    expect(within(isi).getByText('+25')).toBeInTheDocument()
    // GBP (hiç eşleşme yok) endekste çizilmez; lejantta yalnız eşleşen para birimleri
    const lejant = screen.getByRole('list', { name: 'Para birimleri' })
    expect(within(lejant).queryByText('GBP')).toBeNull()
    expect(within(lejant).getByText('TL')).toBeInTheDocument()
    const c = calls.find((x) => x.path === '/api/analiz/fiyat')!
    expect(c.search).toContain('company_id=7')
    expect(c.search).toContain('year=2026')
    // kardeş firma: firma adları X7 renk karesiyle
    expect(screen.getByText('Firma İki')).toBeInTheDocument()
  })

  it('hepsi kursuz: konsolidasyon ve kardeş "kur yok — N kalem hesaplanamadı" der (B6); kardeş kur yok sayacı (B5)', async () => {
    const kursuz = {
      ...FIYAT,
      konsolidasyon: { toplam_try: null, neden: 'kur_yok', satirlar: [], diger: null, kur_yok: 4, miktar_yok: 0, anahtar: 1 },
      kardes: { anahtar: 1, etki_ucuza_try: null, etki_ortalamaya_try: null, neden: 'kur_yok', kur_yok: 5, satirlar: FIYAT.kardes.satirlar },
    }
    mockServer(handler({ '/api/analiz/fiyat': () => ok(kursuz) }))
    renderApp('/analizler/fiyat')
    expect(await screen.findByText('Kur yok — 4 kalem hesaplanamadı')).toBeInTheDocument()
    expect(screen.getByText('Kur yok — 5 kalem hesaplanamadı')).toBeInTheDocument()
    expect(screen.queryByText(/en az iki tedarikçiden alan kalem yok/)).toBeNull()
  })

  it('kardeş: kur yok sayacı tablonun altında; fark yok gerçek sıfır', async () => {
    const biraz = {
      ...FIYAT,
      konsolidasyon: { toplam_try: 0, neden: 'fark_yok', satirlar: [], diger: null, kur_yok: 0, anahtar: 2 },
      kardes: { ...FIYAT.kardes, kur_yok: 3 },
    }
    mockServer(handler({ '/api/analiz/fiyat': () => ok(biraz) }))
    renderApp('/analizler/fiyat')
    expect(await screen.findByText('Kur yok 3 kalem hariç.')).toBeInTheDocument()
    expect(screen.getByText('Fiyat farkı yok')).toBeInTheDocument()
  })

  it('şüpheli kalemler listelenir; satır sipariş çekmecesini açar', async () => {
    mockServer(handler())
    renderApp('/analizler/fiyat')
    const btn = await screen.findByRole('button', { name: '27 kalemi listele' })
    btn.click()
    const grid = await screen.findByRole('grid', { name: 'Birim/kayıt şüphesi kalemleri' })
    expect(within(grid).getByText('Ürün Beta')).toBeInTheDocument()
    expect(within(grid).getByText('100,0×')).toBeInTheDocument()
  })

  it('10× belirsiz notu eşiği "3’ten az pozitif" diye yazar (g5: ≤0 değer eşiğe sayılmaz)', async () => {
    mockServer(handler())
    renderApp('/analizler/fiyat')
    expect(await screen.findByText(/pozitif fiyatlı alımı 3’ten az grupta 10×’u aşan fark/)).toBeInTheDocument()
    expect(screen.queryByText(/3 alımdan az grupta/)).toBeNull()
  })

  it('Tur 6: 10× şüpheli ve 10× belirsiz her yerde "dikkat" tonu (kötü değil) — çekmece özet rozetiyle aynı', async () => {
    mockServer(handler())
    renderApp('/analizler/fiyat')
    for (const ad of ['Birim/kayıt şüphesi', '10× belirsiz (az örnek)']) {
      const bar = (await screen.findByText(ad, { selector: '.dui-hbar__label' })).closest('.dui-hbar') as HTMLElement
      expect(bar).toHaveClass('dui-hbar--uyari')
      expect(bar).not.toHaveClass('dui-hbar--kotu')
    }
  })
})

// ── Tedarikçi portföyü ───────────────────────────────────────────────────────

describe('Tedarikçi portföyü (E2a)', () => {
  it('karar cümlesi: stratejik pay · yoğun grup (HHI) · kuyruk', () => {
    const p = parsePortfoy(PORTFOY)!
    const text = buildPortfoySentence(p).map((x) => (typeof x === 'string' ? x : x.text)).join('')
    expect(text).toBe('12 stratejik tedarikçi harcamanın %58,4 payını alıyor; “Grup A” grubu yoğun (HHI 8.420). Kuyruktaki 554 tedarikçinin payı yalnız %11,4.')
  })

  it('segmentler Tedarikçiler sekmesiyle aynı adlarla; kur yok 0 iken sayaç yazılmaz, >0 iken yazılır (B2/B5)', async () => {
    mockServer(handler())
    renderApp('/analizler/tedarikci-portfoyu')
    expect(await screen.findByText('Stratejik')).toBeInTheDocument()
    expect(screen.getByText('Önemli')).toBeInTheDocument()
    expect(screen.getByText('İşlemsel')).toBeInTheDocument()
    expect(screen.queryByText('Kaldıraç')).toBeNull()
    expect(screen.getByText(/3 tek kaynaklı/)).toBeInTheDocument()
    expect(screen.getByText(/Tedarikçiler › Stratejik sekmesiyle aynı tanım/)).toBeInTheDocument()
    expect(screen.queryByText(/Kur yok/)).toBeNull()
  })

  it('segment adı doğru satıra düşer: Stratejik satırında 12 tedarikçi, Önemli 61, İşlemsel 120, Rutin 434 (N4)', async () => {
    mockServer(handler())
    renderApp('/analizler/tedarikci-portfoyu')
    const satir = async (ad: string) => (await screen.findByText(ad, { selector: '.dui-hbar__label' })).closest('.dui-hbar') as HTMLElement
    expect(await satir('Stratejik')).toHaveTextContent(/12 tedarikçi/)
    expect(await satir('Stratejik')).toHaveTextContent('%58,4')
    expect(await satir('Stratejik')).toHaveTextContent(/3 tek kaynaklı/)
    expect(await satir('Önemli')).toHaveTextContent(/61 tedarikçi/)
    expect(await satir('Önemli')).toHaveTextContent('%30,2')
    expect(await satir('İşlemsel')).toHaveTextContent(/120 tedarikçi/)
    expect(await satir('Rutin')).toHaveTextContent(/434 tedarikçi/)
  })

  it('kur yok N: segment, HHI ve kuyruk kartlarında görünür (B5)', async () => {
    mockServer(handler({ '/api/analiz/portfoy': () => ok({ ...PORTFOY, segmentler: { ...PORTFOY.segmentler, kur_yok: 4 }, hhi: { ...PORTFOY.hhi, kur_yok: 2 } }) }))
    renderApp('/analizler/tedarikci-portfoyu')
    expect(await screen.findByText('Grup A')).toBeInTheDocument()
    expect(screen.getAllByText(/Kur yok 4 kalem hariç/)).toHaveLength(2) // segment + kuyruk
    expect(screen.getByText(/Kur yok 2 kalem hariç/)).toBeInTheDocument() // HHI
  })

  it('ekran: HHI çubuk uzunluğu = değer (0–10.000), eşik işareti Ayarlar değerinde; kazanım göstergesi; ortak tedarikçi firma rengi', async () => {
    mockServer(handler())
    renderApp('/analizler/tedarikci-portfoyu')
    expect(await screen.findByText('Grup A')).toBeInTheDocument()
    const hbar = screen.getByText('Grup A').closest('.dui-hbar') as HTMLElement
    const fill = hbar.querySelector('.dui-hbar__fill') as HTMLElement
    expect(fill.style.width).toBe('84.2%') // 8420 / 10000
    expect((hbar.querySelector('.dui-hbar__mark') as HTMLElement).style.left).toBe('25%') // eşik 2500
    expect(hbar.className).toContain('dui-hbar--uyari')
    expect(screen.getByRole('list', { name: 'Kazanım eşiği' })).toHaveTextContent('kazanım ≥ %20,0')
    expect(screen.getByText('3 / 12 talep')).toBeInTheDocument()
    // ortak tedarikçi: Firma İki renk tablosunda 1. sırada (tone 1), Firma Bir 0
    const seg = screen.getByRole('img', { name: 'Ortak Ted firma dağılımı' })
    const parcalar = [...seg.querySelectorAll('.dui-stackbar__seg')].map((e) => e.className)
    expect(parcalar[0]).toContain('dui-stackbar__seg--1')
    expect(parcalar[1]).toContain('dui-stackbar__seg--0')
  })
})

// ── Nakit ve vade (r2) ───────────────────────────────────────────────────────

describe('Nakit ve vade (E2a, r2)', () => {
  it('karar cümlesi: peşin + döviz + işletme sermayesi', () => {
    const n = parseNakit(NAKIT)!
    const text = buildNakitSentence(n).map((x) => (typeof x === 'string' ? x : x.text)).join('')
    expect(text).toBe('Peşin ödeme payı %19,0, döviz payı %54,0. Aynı tedarikçiye firmalar farklı vadeyle ödüyor: en uzun vadeye çekmek ≈ 14,6 Mn TL işletme sermayesi açar.')
  })

  it('ekran: vade noktaları firma rengi (X7) + gösterge; kur yok para birimi hariç; 180+ gerçek sıfır; kilitli analizler', async () => {
    mockServer(handler())
    renderApp('/analizler/nakit-vade')
    expect(await screen.findByText('Ted Vade')).toBeInTheDocument()
    const dots = screen.getByRole('list', { name: 'Tedarikçiye göre firma vadeleri' })
    expect(within(dots).getByRole('img', { name: 'Firma Üç: 30,0 gün' }).className).toContain('dui-stackbar__seg--2')
    expect(within(dots).getByRole('img', { name: 'Firma Bir: 90,0 gün' }).className).toContain('dui-stackbar__seg--0')
    const lejant = screen.getByRole('list', { name: 'Firmalar' })
    expect(within(lejant).getByText('Firma Üç')).toBeInTheDocument()
    expect(screen.getByText('kur yok, hariç')).toBeInTheDocument()
    expect(screen.getByText(/180\+ gerçek sıfır/)).toBeInTheDocument()
    expect(screen.getByText('gerçek ödeme tarihi sütunu')).toBeInTheDocument()
    expect(screen.getByText('tedarikçi bakiye dökümü sütunu')).toBeInTheDocument()
    expect(screen.getByText(/Diğer 2 firma/)).toBeInTheDocument()
  })

  it('kilit (M12): Nakit kilitleri katalog sütununa eşlenir, ERP örnek adları çizilir (denetim B5)', async () => {
    const erp = (logo: string) => ({ logo, mikro: null, canias: null })
    const katalog = {
      adimlar: [],
      sutunlar: [
        { key: 'gercek_odeme_tarihi', label: 'Gerçek ödeme tarihi', adim: 'nakit', durum: 'yok', erp: erp('ORNEK.ODEME_ALANI'), analizler: [], ekranlar: [] },
        { key: 'tedarikci_bakiye', label: 'Tedarikçi bakiye', adim: 'nakit', durum: 'yok', erp: erp('ORNEK.BAKIYE_ALANI'), analizler: [], ekranlar: [] },
      ],
      ozet: {},
      ornekler: [],
    }
    mockServer(handler({ '/api/capabilities/katalog': () => ok(katalog) }))
    renderApp('/analizler/nakit-vade')
    expect(await screen.findByText('ORNEK.ODEME_ALANI')).toBeInTheDocument()
    expect(screen.getByText('ORNEK.BAKIYE_ALANI')).toBeInTheDocument()
  })

  it('hepsi kursuz: yaşlandırma ve faturalı-teslimsiz "kur yok — N kalem hesaplanamadı" der, "kalem yok" DEMEZ (B6); vade kur yok sayacı (B5)', async () => {
    const kursuz = {
      ...NAKIT,
      vade: { ...NAKIT.vade, kur_yok: 5 },
      yaslandirma: { kovalar: [{ kova: '0-30', kalem: 2, tutar_try: null, kur_yok: 2 }], tarih_yok: null, kalem: 2, toplam_try: null, otuz_ustu_try: null, kur_yok: 2, veri_yok: false },
      faturali_teslimsiz: { kalem: 3, tutar_try: null, kur_yok: 3, veri_yok: false, pesin: { kalem: 0, tutar_try: 0 }, vadeli_ya_da_bilinmeyen: { kalem: 3, tutar_try: null }, kural: 'kural' },
    }
    mockServer(handler({ '/api/analiz/nakit': () => ok(kursuz) }))
    renderApp('/analizler/nakit-vade')
    expect(await screen.findByText('Kur yok — 2 kalem hesaplanamadı')).toBeInTheDocument()
    expect(screen.getByText('Kur yok — 3 kalem hesaplanamadı')).toBeInTheDocument()
    expect(screen.queryByText('Bu seçimde sipariş kalemi yok')).toBeNull()
    expect(screen.getByText(/Kur yok 5 kalem hariç/)).toBeInTheDocument()
  })

  it('kur yok N: yaşlandırma ve faturalı-teslimsiz kart altında; 0 ise yazılmaz (B5)', async () => {
    const biraz = {
      ...NAKIT,
      yaslandirma: { ...NAKIT.yaslandirma, kur_yok: 6 },
      faturali_teslimsiz: { ...NAKIT.faturali_teslimsiz, kur_yok: 7 },
    }
    mockServer(handler({ '/api/analiz/nakit': () => ok(biraz) }))
    renderApp('/analizler/nakit-vade')
    expect(await screen.findByText(/Kur yok 6 kalem hariç/)).toBeInTheDocument()
    expect(screen.getByText(/Kur yok 7 kalem hariç/)).toBeInTheDocument()
    expect(screen.queryByText(/Kur yok 0/)).toBeNull()
  })

  it('kalem yok (veri_yok): "Bu seçimde sipariş kalemi yok"', async () => {
    const bos = {
      ...NAKIT,
      yaslandirma: { kovalar: [], tarih_yok: null, kalem: 0, toplam_try: null, otuz_ustu_try: null, kur_yok: 0, veri_yok: true },
      faturali_teslimsiz: { kalem: 0, tutar_try: null, kur_yok: 0, veri_yok: true, pesin: { kalem: 0, tutar_try: null }, vadeli_ya_da_bilinmeyen: { kalem: 0, tutar_try: null }, kural: 'kural' },
    }
    mockServer(handler({ '/api/analiz/nakit': () => ok(bos) }))
    renderApp('/analizler/nakit-vade')
    expect(await screen.findAllByText('Bu seçimde sipariş kalemi yok')).toHaveLength(2)
    expect(screen.queryByText(/hesaplanamadı/)).toBeNull()
  })

  it('hata: eski sayı bırakılmaz', async () => {
    mockServer(handler({ '/api/analiz/nakit': () => ({ status: 500, body: { detail: 'x' } }) }))
    renderApp('/analizler/nakit-vade')
    expect(await screen.findByText('Nakit ve vade alınamadı')).toBeInTheDocument()
  })
})

// ── D açığı: tedarikçi listesi süzgeci ──────────────────────────────────────

describe('Tedarikçi listesi süzgeci (E2a — D açığı)', () => {
  it('firma/yıl/alan süzgeci /api/suppliers/ isteğine gider; "uygulamaz" şeridi yok', async () => {
    const { calls } = mockServer(
      handler({
        '/api/suppliers/': () => ok({ total: 0, page: 1, page_size: 50, data: [], basis: {} }),
        '/api/filters/fields': () => ok({ fields: [{ field: 'evrak_tipi', label: 'Evrak tipi' }], hidden_empty: [] }),
        '/api/filters/count': () => ok({ orders: 3, base: 10, without: [] }),
      }),
    )
    renderApp('/tedarikciler?firma=7&yil=2026&f=evrak_tipi:PO1')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/suppliers/' && c.search.includes('company_id=7'))).toBe(true))
    const c = calls.filter((x) => x.path === '/api/suppliers/')
    expect(c.every((x) => x.search.includes('company_id=7') && x.search.includes('year=2026'))).toBe(true)
    await waitFor(() => expect(c.some((x) => x.search.includes('f=evrak_tipi'))).toBe(true))
    expect(screen.queryByText(/alan süzgecini uygulamaz/)).toBeNull()
  })

  it('süzgeç şeridi sunucu kuralından: uygulandıysa kural yazılır, "süzgeci almaz" YOK; Excel adresi süzgeci + sekmeyi taşır (N1/N2)', async () => {
    const basis = { grand_total_try: 100, kur_kurali: 'KUR', trend_months: [], sekme: { stratejik: 'STRATEJİK TANIMI' }, risk_tanim: {}, suzgec: { uygulandi: true, year: 2026, company_id: 7, kural: 'SÜZGEÇ KURALI' } }
    mockServer(
      handler({
        '/api/suppliers/': () => ok({ total: 0, page: 1, page_size: 50, data: [], basis }),
        '/api/analytics/supplier-scorecard': () => ok([]),
        '/api/filters/fields': () => ok({ fields: [{ field: 'evrak_tipi', label: 'Evrak tipi' }], hidden_empty: [] }),
        '/api/filters/count': () => ok({ orders: 3, base: 10, without: [] }),
      }),
    )
    renderApp('/tedarikciler?firma=7&yil=2026&f=evrak_tipi:PO1&sekme=stratejik')
    // Tur 39 (karar): Tedarikçiler özet cümlesinin info simgesi kalktı — kural metni ekranda değil; Excel süzgeci taşır
    // Mesaj 40 (Tur 52 P1): Excel eylem çubuğunda, adı hep "Excel"
    const excel = await waitFor(() => excelOgesi())
    expect(screen.queryByTestId('tedarikci-kurali')).toBeNull()
    const href = excel.getAttribute('data-url') ?? ''
    const u = new URL(href, 'http://x')
    expect(u.pathname).toBe('/api/export/suppliers.xlsx')
    expect(u.searchParams.get('company_id')).toBe('7')
    expect(u.searchParams.get('year')).toBe('2026')
    expect(u.searchParams.getAll('f')).toEqual(['evrak_tipi:PO1'])
    expect(u.searchParams.get('sekme')).toBe('stratejik')
  })

  it('süzgeç seçili değilse şerit bunu söyler; basis.suzgec gelmezse süzgeç iddiası yazılmaz (N1)', async () => {
    const basis = { grand_total_try: 100, kur_kurali: 'KUR', trend_months: [], sekme: {}, risk_tanim: {}, suzgec: { uygulandi: false, year: null, company_id: null, kural: 'SÜZGEÇ KURALI' } }
    mockServer(handler({ '/api/suppliers/': () => ok({ total: 0, page: 1, page_size: 50, data: [], basis }), '/api/analytics/supplier-scorecard': () => ok([]) }))
    renderApp('/tedarikciler')
    // Tur 39 (karar): info simgesi kalktı; metin kuralı (suzgecMetni) birim olarak doğrulanır
    await waitFor(() => excelOgesi())
    expect(screen.queryByTestId('tedarikci-kurali')).toBeNull()
    expect(suzgecMetni(null)).toBe('')
  })
})

// ── Kümülatif sınıflama detektörü (web eşi; sunucu tarafı tests/test_kumulatif_detektor.py) ─────────────
describe('ABC (web buildAbc): payı eklenmeden ÖNCEKİ kümülatif — tek baskın ürün A (E2a son tur)', () => {
  const it_ = (id: number, spend: number) => ({ productId: id, name: `Ürün ${id}`, spend, suppliers: 1 })
  it('%94 baskın ürün A (80/95 ve 70/90); sonrakiler önceki birikime göre', () => {
    expect(buildAbc([it_(1, 94), it_(2, 3), it_(3, 3)], 100, 3, '80/95')!.classes.map((c) => c.products)).toEqual([1, 1, 1])
    expect(buildAbc([it_(1, 94), it_(2, 3), it_(3, 3)], 100, 3, '70/90')!.classes.map((c) => c.products)).toEqual([1, 0, 2])
  })
  it('tam sınır: önceki %80 → B (A değil), önceki %95 → C', () => {
    const r = buildAbc([it_(1, 80), it_(2, 15), it_(3, 5)], 100, 3, '80/95')!
    expect(r.classes.map((c) => c.products)).toEqual([1, 1, 1])
  })
})
