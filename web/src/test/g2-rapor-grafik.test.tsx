/**
 * Tur 5 G2 — rapor oluşturucuda grafik seçimi (çubuk · çizgi · yığılmış % · ısı haritası) + A4 baskı.
 * Grafik yalan söylemez: veri yok 0 çizilmez, tek nokta çizilmez, para ekseni yalnız TRY ve "kur yok N" yazılı,
 * eksik ay boşluk kalır, pay yalnız toplanabilir ve negatifsiz ölçüde. Veriler uydurma.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ADMIN, mockServer, renderApp, type Handler } from './harness'
import { aySirasi, grafikVerisi, paraNotu, CIZGI_SERI_EN_COK, CUBUK_EN_COK, type GrafikVeri } from '../pages/raporlar/grafik'
import { RaporGrafik, kisaSutunlar, tabloDuzeni } from '../pages/raporlar/RaporOlusturucuPage'
import { baskiSatirNotu } from '../pages/raporlar/veri'
import { fmtHucre, fmtOlcu, fmtPara, sonucOku, tanimOku, kayitTanimi, BOS_TANIM, type Sonuc, type Tanim } from '../pages/raporlar/veri'
import { firmaRenkTablosu } from '../shell/firmaRenk'
import { GroupTable, LineChart } from '../ui'
import { printChunks } from '../ui/GroupTable'

const ok = (body: unknown) => ({ status: 200, body })
const HARCAMA = { key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para' }
const OTIF = { key: 'otif', title: 'OTIF %', additive: false, bicim: 'yuzde' }
const FIRMALAR = [
  { id: 1, name: 'Alfa', total_spend: 900 },
  { id: 2, name: 'Beta', total_spend: 500 },
  { id: 3, name: 'Gama', total_spend: 100 },
]
const RENK = firmaRenkTablosu(FIRMALAR) // Alfa 0 · Beta 1 · Gama 2

const grup = (etiket: string, h: number | null, extra: Record<string, number | null> = {}) => ({ tur: 'grup', seviye: 0, etiket, degerler: { harcama: h, ...extra }, kalem: 1, satir: 1 })
const pivotSatir = (etiket: string, hucreler: (number | null)[]) => ({ etiket, toplam: hucreler.reduce<number>((a, v) => a + (v ?? 0), 0), hucreler })

function sonuc(o: Record<string, unknown> = {}): Sonuc {
  const s = sonucOku({
    ad: 'Rapor',
    taban: { key: 'tedarikci', title: 'Tedarikçi' },
    sutunlar: [{ key: 'tedarikci', title: 'Tedarikçi', tur: 'text' }],
    gruplar: [{ dim: 'firma', title: 'Firma' }],
    olculer: [HARCAMA],
    satirlar: [grup('Gama', 300), grup('Alfa', 1_000), grup('Yok Firma', null), grup('Beta', 700)],
    toplam: { degerler: { harcama: 2_000 }, kalem: 9, siparis: 4, satir: 4 },
    para_birimleri: [
      { para_birimi: 'TL', tutar: 1_500, tl: 1_500, kalem: 6, kur_yok: 0 },
      { para_birimi: 'EUR', tutar: 10, tl: 500, kalem: 2, kur_yok: 0 },
      { para_birimi: 'USD', tutar: 7, tl: null, kalem: 3, kur_yok: 3 },
    ],
    pivot: null,
    karsilastirma: null,
    dayanak: { satir: 4, kalem: 9, siparis: 4, kur_yok: 3 },
    uyarilar: [],
    ...o,
  })
  if (!s) throw new Error('sonuç ayrıştırılamadı')
  return s
}

function pivot(satirlar: ReturnType<typeof pivotSatir>[], sutunlar: string[], o: Record<string, unknown> = {}) {
  return {
    satir: { dim: 'firma', title: 'Firma' },
    sutun: { dim: 'ay', title: 'Ay (sipariş onay)' },
    deger: HARCAMA,
    sutunlar: sutunlar.map((e, j) => ({ etiket: e, toplam: satirlar.reduce<number | null>((a, r) => (r.hucreler[j] === null ? a : (a ?? 0) + (r.hucreler[j] ?? 0)), null) })),
    satirlar,
    toplam: satirlar.reduce((a, r) => a + r.toplam, 0),
    kesilen_satir: 0,
    para_birimleri: [
      { para_birimi: 'TL', tutar: 100, tl: 100, kalem: 4, kur_yok: 0 },
      { para_birimi: 'USD', tutar: 5, tl: null, kalem: 2, kur_yok: 2 },
    ],
    ...o,
  }
}

const TANIM: Tanim = { ...BOS_TANIM, taban: 'tedarikci', gruplar: ['firma'] }
const gv = (s: Sonuc, tur: 'cubuk' | 'cizgi' | 'yigilmis' | 'isi', t: Tanim = TANIM) => grafikVerisi(s, t, tur, RENK)

describe('G2 grafik verisi — çubuk', () => {
  it('sıralı (büyükten küçüğe), veri yok en sonda taralı (0 değil), firma boyutunda X7 renkleri', () => {
    const g = gv(sonuc(), 'cubuk')
    expect(g.tur).toBe('cubuk')
    if (g.tur !== 'cubuk') return
    expect(g.cubuklar.map((c) => c.etiket)).toEqual(['Alfa', 'Beta', 'Gama', 'Yok Firma'])
    expect(g.cubuklar.map((c) => c.deger)).toEqual([1_000, 700, 300, null])
    expect(g.cubuklar.map((c) => c.ton)).toEqual([0, 1, 2, 'diger']) // tablo sırası, süzgeçten bağımsız
    expect(g.max).toBe(1_000)
    expect(g.notlar.join(' · ')).toMatch(/1 satırda veri yok \(taralı, 0 değil\)/)
  })

  it('firma dışı boyutta renk yok (tek renk, yargısız); en çok 15 çubuk, kalanı tabloda', () => {
    const satirlar = Array.from({ length: 20 }, (_, i) => grup(`T${i}`, 100 + i))
    const g = gv(sonuc({ gruplar: [{ dim: 'tedarikci', title: 'Tedarikçi' }], satirlar }), 'cubuk', { ...TANIM, gruplar: ['tedarikci'] })
    if (g.tur !== 'cubuk') throw new Error(g.tur)
    expect(g.cubuklar).toHaveLength(CUBUK_EN_COK)
    expect(g.cubuklar[0]?.etiket).toBe('T19')
    expect(g.cubuklar.every((c) => c.ton === undefined)).toBe(true)
    expect(g.notlar.join(' · ')).toMatch(/ilk 15 gösterildi, kalan 5 satır tabloda/)
  })

  it('grupsuz firma tabanında satırlar firma, ölçü sıralama ölçüsü', () => {
    const s = sonuc({
      gruplar: [],
      olculer: [HARCAMA, OTIF],
      sutunlar: [{ key: 'firma', title: 'Firma', tur: 'text' }],
      satirlar: [
        { tur: 'satir', hucreler: { firma: 'Beta' }, degerler: { harcama: 5, otif: 90 }, kalem: 1 },
        { tur: 'satir', hucreler: { firma: 'Alfa' }, degerler: { harcama: 9, otif: 40 }, kalem: 1 },
      ],
    })
    const g = gv(s, 'cubuk', { ...BOS_TANIM, taban: 'firma', olculer: ['harcama', 'otif'], siralama: { alan: 'olcu:otif', yon: 'azalan' } })
    if (g.tur !== 'cubuk') throw new Error(g.tur)
    expect(g.olcu?.key).toBe('otif')
    expect(g.cubuklar.map((c) => [c.etiket, c.deger, c.ton])).toEqual([['Beta', 90, 1], ['Alfa', 40, 0]])
    expect(g.notlar.join(' ')).not.toMatch(/TRY/) // yüzde ölçüsünde para notu yok
  })
})

describe('G2 grafik verisi — boş veri ve tek nokta çizilmez', () => {
  const bos = sonuc({ satirlar: [grup('Alfa', null), grup('Beta', null)] })
  it.each(['cubuk', 'yigilmis'] as const)('%s: hiç değer yok → "veri yok", 0 çizilmez', (tur) => {
    const g = gv(bos, tur)
    expect(g.tur).toBe('yok')
    if (g.tur === 'yok') expect(`${g.baslik} ${g.neden}`).toMatch(/değer yok[\s\S]*0 çizilmez/)
  })
  it('çubuk: tek değer → çizilmez, değer yazılı', () => {
    const g = gv(sonuc({ satirlar: [grup('Alfa', 1_234_567), grup('Beta', null)] }), 'cubuk')
    expect(g.tur).toBe('yok')
    if (g.tur === 'yok') expect(g.neden).toMatch(/Alfa: 1,2 Mn TL/)
  })
  it('çizgi: tek ay → eğilim yok; boş pivot → veri yok', () => {
    const tek = gv(sonuc({ pivot: pivot([pivotSatir('Alfa', [5])], ['2025-03']) }), 'cizgi')
    expect(tek.tur === 'yok' && tek.baslik).toMatch(/Tek zaman noktası/)
    const hic = gv(sonuc({ pivot: pivot([pivotSatir('Alfa', [null, null])], ['2025-01', '2025-02']) }), 'cizgi')
    expect(hic.tur === 'yok' && hic.neden).toMatch(/0 çizilmez/)
  })
  it('çizgi ve ısı haritası zaman ekseni ister (ay yoksa neden + yol)', () => {
    expect(gv(sonuc(), 'cizgi').tur === 'yok' && (gv(sonuc(), 'cizgi') as { neden: string }).neden).toMatch(/“Ay” seçin/)
    const g = gv(sonuc(), 'isi')
    expect(g.tur === 'yok' && g.neden).toMatch(/Çapraz tablo ekleyin/)
  })
  it('yığılmış %: tek dilim, negatif değer ve toplanamaz ölçü çizilmez', () => {
    expect(gv(sonuc({ satirlar: [grup('Alfa', 5), grup('Beta', null)] }), 'yigilmis').tur).toBe('yok')
    const neg = gv(sonuc({ satirlar: [grup('Alfa', 5), grup('Beta', -2)] }), 'yigilmis')
    expect(neg.tur === 'yok' && neg.baslik).toMatch(/Negatif/)
    const oran = gv(sonuc({ olculer: [OTIF], satirlar: [grup('Alfa', null, { otif: 50 }), grup('Beta', null, { otif: 70 })] }), 'yigilmis', { ...TANIM, olculer: ['otif'], siralama: { alan: 'olcu:otif', yon: 'azalan' } })
    expect(oran.tur === 'yok' && oran.neden).toMatch(/toplanabilir değil/)
  })
})

describe('G2 grafik verisi — karışık para birimi', () => {
  it('eksen TRY, döviz kur çevrimli yazılı, "kur yok N" TRY toplamından hariç', () => {
    const g = gv(sonuc(), 'cubuk')
    const n = g.notlar.join(' · ')
    expect(n).toMatch(/Eksen TL: EUR, USD sipariş günü kuruyla TL’ye çevrildi; farklı para birimi aynı eksene konmaz/)
    expect(n).toMatch(/kur yok 3 kalem — TL toplamından ve grafikten hariç/)
  })
  it('pivot kaynaklı grafikte kur yok sayısı pivotun para birimlerinden', () => {
    const g = gv(sonuc({ pivot: pivot([pivotSatir('Alfa', [1, 2]), pivotSatir('Beta', [3, 4])], ['2025-01', '2025-02']) }), 'cizgi')
    expect(g.notlar.join(' · ')).toMatch(/kur yok 2 kalem/)
  })
  it('yalnız TRY ise döviz cümlesi yok; kur yok 0 ise kur yok yazılmaz; para dışı ölçüde not yok', () => {
    const tl = [{ pb: 'TL', tutar: 1, tl: 1, kalem: 1, kurYok: 0 }]
    expect(paraNotu({ key: 'harcama', title: 'H', bicim: 'para', additive: true }, 0, tl)).toEqual(['Eksen TL'])
    expect(paraNotu({ key: 'otif', title: 'O', bicim: 'yuzde', additive: false }, 5, tl)).toEqual([])
  })
})

describe('G2 grafik verisi — çizgi · yığılmış % · ısı haritası', () => {
  const P = pivot(
    [pivotSatir('Alfa', [100, 110, 99]), pivotSatir('Beta', [50, null, 60]), pivotSatir('Gama', [10, 10, 10])],
    ['2025-01', '2025-02', '2025-04'],
  )
  it('aySirasi: eksik ay boşluk olarak eklenir (komşu aylar birleştirilmez)', () => {
    expect(aySirasi(['2025-11', '2026-02'])).toEqual({ x: ['2025-11', '2025-12', '2026-01', '2026-02'], idx: [0, null, null, 1] })
    expect(aySirasi(['A', 'B'])).toEqual({ x: ['A', 'B'], idx: [0, 1] })
  })
  it('çizgi: firma serileri X7 renkli, eksik ay null (çizgi kesilir), en çok 5 seri', () => {
    const g = gv(sonuc({ pivot: P }), 'cizgi')
    if (g.tur !== 'cizgi') throw new Error(g.tur)
    expect(g.x).toEqual(['2025-01', '2025-02', '2025-03', '2025-04'])
    expect(g.seriler.map((s) => [s.label, s.tone])).toEqual([['Alfa', 0], ['Beta', 1], ['Gama', 2]])
    expect(g.seriler[0]?.values).toEqual([100, 110, null, 99])
    expect(g.seriler[1]?.values).toEqual([50, null, null, 60])
    const cok = pivot(Array.from({ length: 8 }, (_, i) => pivotSatir(`S${i}`, [i + 1, i + 2])), ['2025-01', '2025-02'], { satir: { dim: 'tedarikci', title: 'Tedarikçi' } })
    const g2 = gv(sonuc({ pivot: cok }), 'cizgi')
    if (g2.tur !== 'cizgi') throw new Error(g2.tur)
    expect(g2.seriler).toHaveLength(CIZGI_SERI_EN_COK)
    expect(g2.seriler.map((s) => s.tone)).toEqual([0, 1, 2, 3, 4]) // firma dışı: sıra rengi
    expect(g2.notlar.join(' ')).toMatch(/kalan 3 seri tabloda/)
  })
  it('çizgi: Grup 1 = Ay ise tek seri, (boş) ay dışarıda', () => {
    const s = sonuc({ gruplar: [{ dim: 'ay', title: 'Ay' }], satirlar: [grup('2025-02', 20), grup('2025-01', 10), grup('(boş)', 5)] })
    const g = gv(s, 'cizgi', { ...TANIM, gruplar: ['ay'] })
    if (g.tur !== 'cizgi') throw new Error(g.tur)
    expect(g.x).toEqual(['2025-01', '2025-02'])
    expect(g.seriler[0]?.values).toEqual([10, 20])
    expect(g.notlar.join(' ')).toMatch(/tarihi boş kalemler çizgiye girmez/)
  })
  it('yığılmış %: pivot sütunu başına bir satır, 5 seri + Diğer, kesit toplamı yazılı', () => {
    const rows = Array.from({ length: 7 }, (_, i) => pivotSatir(`F${i}`, [70 - i * 10, 10]))
    const g = gv(sonuc({ pivot: pivot(rows, ['2025-01', '2025-02'], { satir: { dim: 'tedarikci', title: 'Tedarikçi' } }) }), 'yigilmis')
    if (g.tur !== 'yigilmis') throw new Error(g.tur)
    expect(g.satirlar).toHaveLength(2)
    expect(g.seriler.map((s) => s.label)).toEqual(['F0', 'F1', 'F2', 'F3', 'F4', 'Diğer (2)'])
    const ocak = g.satirlar[0]?.segments ?? []
    expect(ocak.at(-1)).toMatchObject({ key: 'diger', value: 20 + 10, tone: 'diger' }) // F5 + F6 = sütun toplamı − ilk 5
    expect(ocak.reduce((a, x) => a + x.value, 0)).toBe(70 + 60 + 50 + 40 + 30 + 20 + 10)
    expect(g.satirlar[0]?.note).toBe('280 TL')
  })
  it('yığılmış %: pivotsuz tabloda tek çubuk, en büyük 5 + Diğer, firma renkleri', () => {
    const satirlar = ['Alfa', 'Beta', 'Gama', 'D1', 'D2', 'D3', 'D4'].map((e, i) => grup(e, 70 - i * 10))
    const g = gv(sonuc({ satirlar }), 'yigilmis')
    if (g.tur !== 'yigilmis' || !g.tek) throw new Error(g.tur)
    expect(g.tek.map((x) => x.label)).toEqual(['Alfa', 'Beta', 'Gama', 'D1', 'D2', 'Diğer (2)'])
    expect(g.tek.map((x) => x.tone)).toEqual([0, 1, 2, 'diger', 'diger', 'diger'])
    expect(g.tek.at(-1)?.value).toBe(20 + 10)
  })
  it('ısı haritası: önceki aya göre değişim %, eksik ay ve veri yok null (taralı)', () => {
    const g = gv(sonuc({ pivot: P }), 'isi')
    if (g.tur !== 'isi') throw new Error(g.tur)
    expect(g.sutunlar).toEqual(['2025-02', '2025-03', '2025-04'])
    expect(g.satirlar[0]?.cells.map((v) => (v === null ? null : Math.round(v * 10) / 10))).toEqual([10, null, null]) // 2025-03 yok → 04 de önceki ay yok
    expect(g.satirlar[1]?.cells).toEqual([null, null, null])
    expect(g.satirlar[2]?.cells).toEqual([0, null, null])
    expect(g.notlar.join(' ')).toMatch(/önceki aya göre değişim %.*±%2 nötr.*0 değil/)
  })
})

// ── Ekran: seçim, kayıt, çalıştırma isteği, baskı ───────────────────────────────────────────────────────

const KATALOG = {
  tabanlar: [{ key: 'firma', title: 'Firma', kilitli: null }, { key: 'tedarikci', title: 'Tedarikçi', kilitli: null }],
  boyutlar: [{ dim: 'firma', title: 'Firma' }, { dim: 'ay', title: 'Ay (sipariş onay)' }],
  olculer: [HARCAMA],
  yetki_notu: 'alıcının veri yetkisiyle',
}
const HAM = {
  ad: 'Rapor',
  taban: { key: 'firma', title: 'Firma' },
  sutunlar: [{ key: 'firma', title: 'Firma', tur: 'text' }],
  gruplar: [],
  olculer: [HARCAMA],
  satirlar: [
    { tur: 'satir', hucreler: { firma: 'Beta' }, degerler: { harcama: 400 }, kalem: 2 },
    { tur: 'satir', hucreler: { firma: 'Alfa <b>x</b>' }, degerler: { harcama: 900 }, kalem: 3 },
  ],
  toplam: { degerler: { harcama: 1_300 }, kalem: 5, siparis: 2, satir: 2 },
  para_birimleri: [{ para_birimi: 'TL', tutar: 1_300, tl: 1_300, kalem: 4, kur_yok: 0 }, { para_birimi: 'USD', tutar: 3, tl: null, kalem: 1, kur_yok: 1 }],
  pivot: pivot([pivotSatir('Alfa', [100, 130]), pivotSatir('Beta', [80, 60])], ['2025-01', '2025-02']),
  karsilastirma: null,
  dayanak: { satir: 2, kalem: 5, siparis: 2, kur_yok: 1 },
  uyarilar: [],
}

function handler(bodies: unknown[] = []): Handler {
  return (url, init) => {
    if (init.method !== 'GET' && url.pathname.startsWith('/api/raporlar')) {
      bodies.push(typeof init.body === 'string' ? JSON.parse(init.body) : null)
      return ok({ id: 7 })
    }
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(FIRMALAR)
      case '/api/raporlar/katalog':
        return ok(KATALOG)
      case '/api/raporlar/calistir':
        return ok(HAM)
      case '/api/raporlar':
        return ok([{ id: 9, name: 'Isı', taban: 'firma', owner: 'admin', mine: true, shared: false, last_run_at: null, dropped: 0, tanim: { ...BOS_TANIM, pivot: { satir: 'firma', sutun: 'ay', deger: 'harcama' }, grafik: 'isi' } }])
    }
    return undefined
  }
}

describe('G2 ekran — grafik seçimi', () => {
  it('beş seçenek; varsayılan yalnız tablo; seçim çalıştırma isteğine GİTMEZ (sonuç aynı), grafik tablodan önce basılır', async () => {
    const { calls } = mockServer(handler())
    renderApp('/raporlar/yeni?gorunum=gelismis')
    const grup = await screen.findByRole('radiogroup', { name: 'Grafik türü' })
    expect(within(grup).getAllByRole('radio').map((r) => r.textContent)).toEqual([
      'Çubuk sıralı karşılaştırma', 'Çizgi zaman · en çok 5 seri', 'Yığılmış % pay · en çok 6 dilim', 'Isı haritası satır × ay değişimi', 'Yalnız tablo',
    ])
    expect(within(grup).getByRole('radio', { name: /Yalnız tablo/ })).toHaveAttribute('aria-checked', 'true')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(screen.queryByRole('list', { name: /Çubuk grafik/ })).toBeNull()
    const once = calls.filter((c) => c.path === '/api/raporlar/calistir').length
    fireEvent.click(within(grup).getByRole('radio', { name: /Çubuk/ }))
    const liste = await screen.findByRole('list', { name: 'Çubuk grafik · Harcama (TRY, kur çevrimli)' })
    expect(within(liste).getAllByRole('listitem').map((l) => l.textContent)).toEqual(['Alfa <b>x</b>900 TL', 'Beta400 TL']) // sıralı + DB metni kaçışlı
    expect(screen.getByText(/kur yok 1 kalem — TL toplamından ve grafikten hariç/)).toBeInTheDocument()
    expect(calls.filter((c) => c.path === '/api/raporlar/calistir').length).toBe(once)
    // baskı: grafik kartı noprint içinde değil, tablodan önce, bölünmez sınıfı var; seçim paneli noprint
    const kart = liste.closest('.dui-card') as HTMLElement
    expect(kart.className).toMatch(/dui-printblock/)
    expect(kart.className).toMatch(/dui-printchart/)
    expect(kart.closest('.dui-noprint')).toBeNull()
    expect(grup.closest('.dui-noprint')).not.toBeNull()
    const tablo = screen.getByRole('table', { name: 'Rapor tablosu' })
    expect(kart.compareDocumentPosition(tablo) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('çizgi · yığılmış % · ısı haritası çizilir (pivot firma × ay); firma rengi gösterge ile', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni?gorunum=gelismis')
    const grup = await screen.findByRole('radiogroup', { name: 'Grafik türü' })
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(grup).getByRole('radio', { name: /Çizgi/ }))
    expect(await screen.findByRole('img', { name: /Çizgi grafik/ })).toBeInTheDocument()
    const gosterge = screen.getByRole('list', { name: 'Çizgi grafik — gösterge' })
    expect(gosterge.querySelectorAll('.dui-stackbar__seg--0, .dui-stackbar__seg--1')).toHaveLength(2)
    fireEvent.click(within(grup).getByRole('radio', { name: /Yığılmış/ }))
    expect(await screen.findByRole('img', { name: /2025-01: Alfa %55,6, Beta %44,4/ })).toBeInTheDocument()
    fireEvent.click(within(grup).getByRole('radio', { name: /Isı/ }))
    const isi = await screen.findByRole('table', { name: /Isı haritası/ })
    expect(within(isi).getByText('+%30,0')).toBeInTheDocument()
    expect(within(isi).getByText('−%25,0')).toBeInTheDocument()
  })

  it('kayıt gövdesi grafik seçimini taşır; kayıtlı tanımdaki grafik açılışta seçili gelir', async () => {
    const bodies: unknown[] = []
    mockServer(handler(bodies))
    renderApp('/raporlar/9?gorunum=gelismis')
    const grup = await screen.findByRole('radiogroup', { name: 'Grafik türü' })
    await waitFor(() => expect(within(grup).getByRole('radio', { name: /Isı/ })).toHaveAttribute('aria-checked', 'true'))
    expect(await screen.findByRole('table', { name: /Isı haritası/ })).toBeInTheDocument()
    fireEvent.click(within(grup).getByRole('radio', { name: /Çubuk/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Üzerine kaydet' }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect((bodies[0] as { tanim: { grafik?: string } }).tanim.grafik).toBe('cubuk')
    expect(kayitTanimi('{"taban":"firma"}', null)).toEqual({ taban: 'firma' }) // yalnız tablo: alan gönderilmez
    expect(tanimOku({ taban: 'firma', grafik: 'pasta' })?.grafik).toBeNull() // beyaz liste dışı okunmaz
  })

  it('çizilemeyen seçimde grafik yerine neden (bilgi kartı), grafik uydurulmaz', () => {
    const g: GrafikVeri = { tur: 'yok', baslik: 'Tek zaman noktası — eğilim yok', neden: 'Eğilim için en az iki ay gerekir', olcu: null, notlar: [] }
    const { container } = render(<RaporGrafik g={g} baslik="R" suzgec="Süzgeç: yok" />)
    expect(screen.getByText('Tek zaman noktası — eğilim yok')).toBeInTheDocument()
    expect(container.querySelector('svg.dui-plot, .dui-hbar, .dui-stackbar, .dui-heat')).toBeNull()
  })
})

describe('G2 ui — LineChart geniş kap', () => {
  it('uzun y etiketi kesilmez (sol boşluk etikete göre); uç adı kapatılabilir; çizim alanı verilen boyutta', () => {
    const { container } = render(
      <LineChart labels={['a', 'b']} series={[{ key: 's', label: 'Uzun seri adı', tone: 0, values: [1_000_000, 2_000_000] }]} formatValue={(v) => `${(v / 1e6).toFixed(1)} milyon TRY`} label="L" width={1080} height={300} endLabels={false} />,
    )
    const svg = container.querySelector('svg') as SVGSVGElement
    expect(svg.getAttribute('viewBox')).toBe('0 0 1080 300')
    const tik = [...svg.querySelectorAll('.dui-plot__tick--y')].map((t) => Number(t.getAttribute('x')))
    expect(Math.min(...tik)).toBeGreaterThanOrEqual(12 + 7 * '2.0 milyon TRY'.length - 6) // etiket sağa yaslı: x ≥ genişliği
    expect(svg.querySelector('.dui-line__end')).toBeNull()
    const { container: c2 } = render(<LineChart labels={['a', 'b']} series={[{ key: 's', label: 'S', tone: 0, values: [1, 2] }]} formatValue={String} label="L2" />)
    expect(c2.querySelector('svg')?.getAttribute('viewBox')).toBe('0 0 600 230') // varsayılan (Fiyat ekranı) değişmez
    expect(c2.querySelector('.dui-line__end')).not.toBeNull()
  })
})

describe('G2 A4 baskı', () => {
  const css = readFileSync(resolve(__dirname, '../ui/print.css'), 'utf8')
  const baski = css.slice(css.indexOf('@media print'))
  it('uzun hücre metni satır kaydırır, sayılar bölünmez (sağ sütunlar kesilmez)', () => {
    expect(baski).toMatch(/\.dui-gtable th,\s*\.dui-gtable td\s*{[^}]*white-space:\s*normal !important;[^}]*min-width:\s*0 !important/)
    expect(baski).toMatch(/\.dui-gtable td\s*{\s*overflow-wrap:\s*break-word/) // Tur 90-G: sözcük harf ortasından bölünmez
    expect(baski).toMatch(/\.dui-gtable td\.dui-gtable__end,\s*\.dui-gtable \.dui-gtable__keep\s*{\s*white-space:\s*nowrap/)
    const { container } = render(<GroupTable label="t" head={['Ad', 'Tarih', 'Tutar']} align={['start', 'start', 'end']} keep={[true, true, false]} blocks={[{ key: 'b', rows: [{ key: 'g', group: 0, cells: ['Uzun grup başlığı · 12 satır', '', '9'] }, { key: 'r', cells: ['K-1', '01.02.2026', '5'] }] }]} />)
    // grup başlığı satırında keep YOK (uzun etiket ilk sütunu şişirmesin), veri satırında var
    expect([...container.querySelectorAll('tbody tr')].map((tr) => [...tr.querySelectorAll('td')].map((td) => td.className))).toEqual([
      ['', '', 'dui-gtable__end dui-num'],
      ['dui-gtable__keep', 'dui-gtable__keep', 'dui-gtable__end dui-num'],
    ])
    // rapor tablosu: tarih ve kısa kod/para birimi sütunu bölünmez, uzun ad sütunu kayar
    const k = sonuc({
      gruplar: [],
      sutunlar: [{ key: 'no', title: 'No', tur: 'text' }, { key: 't', title: 'Tarih', tur: 'date' }, { key: 'ad', title: 'Ad', tur: 'text' }, { key: 'pb', title: 'PB', tur: 'text' }],
      satirlar: [{ tur: 'satir', hucreler: { no: '000000000861', t: '2026-05-07', ad: 'Çok uzun bir ürün adı (kod 604 MM & UNI 100)', pb: 'EUR' }, degerler: { harcama: 1 }, kalem: 1 }],
    })
    expect(kisaSutunlar(k)).toEqual([true, true, false, true])
    expect(baski).toMatch(/\.dui-gtable__wrap\s*{\s*overflow:\s*visible/)
    expect(baski).toMatch(/\.dui-gtable td\s*{[^}]*padding:\s*2px 4px !important/) // A4 yoğunluğu
  })
  it('grafik baskıya girer: renkler basılır, sayfada bölünmez, yükseklik sınırlı', () => {
    expect(baski).toMatch(/\.dui-printchart \*\s*{[^}]*print-color-adjust:\s*exact/)
    expect(baski).toMatch(/\.dui-printchart\s*{[^}]*break-inside:\s*avoid/)
    expect(baski).toMatch(/\.dui-printchart \.dui-plot\s*{\s*max-height/)
  })
})

// ── Takip turu (KAPI): para her yerde birimiyle · baskıda "ilk N + kalanı sayıyla", toplamlar TAM kümeden ─────

describe('G2 takip — para birimiyle', () => {
  it('ölçü TRY; küçük tutar da birimli; döviz kendi birimiyle; TRY ve TL tek yazım TL (Tur 47-C); veri yok birimsiz', () => {
    expect(fmtOlcu(373_900_000, 'para')).toBe('373,9 Mn TL')
    expect(fmtOlcu(4_098, 'para')).toBe('4.098 TL')
    expect(fmtOlcu(224, 'para')).toBe('224 TL')
    expect(fmtOlcu(null, 'para')).toBe('veri yok')
    expect(fmtPara(2_000_000, 'EUR')).toBe('2,0 Mn EUR')
    expect(fmtPara(5, 'TL')).toBe('5 TL')
    expect(fmtHucre(45_800, 'money', 'EUR')).toBe('45,8 Bin EUR') // kalem tutarı kendi para biriminde
    expect(fmtHucre(45_800, 'money', undefined)).toBe('45,8 Bin (para birimi yok)') // birim uydurulmaz
    expect(fmtOlcu(12, 'sayi')).toBe('12') // para dışı ölçü birimsiz
  })
  it('rapor yüzeyleri: tablo, pivot hücre/toplam, pivot para birimi notu, dayanak dövizi — birimsiz para yok', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni?gorunum=gelismis')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    const pivotT = screen.getByRole('table', { name: 'Çapraz tablo' })
    const birimsiz = /^−?[\d.,]+( (Bin|Mn|Mr))?$/
    // Kalem sütunu (son) sayıdır, para değil: yalnız para sütunları denetlenir
    const paraHucre = (t: HTMLElement, sonHaric: boolean) =>
      [...t.querySelectorAll('tr')].flatMap((tr) => {
        const td = [...tr.querySelectorAll('td.dui-gtable__end')]
        return (sonHaric ? td.slice(0, -1) : td).map((x) => x.textContent ?? '')
      })
    const hepsi = [...paraHucre(tablo, true), ...paraHucre(pivotT, false)]
    expect(hepsi.length).toBeGreaterThan(4)
    expect(hepsi.filter((t) => birimsiz.test(t))).toEqual([])
    expect(pivotT.querySelector('tfoot')?.textContent).toMatch(/Para birimi başına: 100 TL · 5 USD \(kur yok 2 kalem/)
    expect(tablo.querySelector('tfoot')?.textContent).toMatch(/döviz: 3 USD \(1 kalem\)/)
  })
  it('D1: tablo filtreli çalıştırmada sunucu tavanı aşıldıysa "yalnız ilk 5000 satırda" uyarısı', async () => {
    const h = handler()
    const tfIstek: string[][] = []
    mockServer((url, init) => {
      if (url.pathname === '/api/raporlar/calistir' && url.searchParams.getAll('tf').length) {
        tfIstek.push(url.searchParams.getAll('tf'))
        return ok({ ...HAM, tablo_filtresi: { tavan_asildi: true, tavan: 5000 } })
      }
      return h(url, init)
    })
    renderApp('/raporlar/yeni?gorunum=gelismis')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(screen.queryByText(/Filtre yalnız ilk/)).toBeNull()
    const kart = tablo.closest('.dui-card') as HTMLElement
    fireEvent.click(within(kart).getAllByRole('button', { name: /filtresi$/ })[0]!)
    const pen = await screen.findByRole('dialog', { name: /filtresi$/ })
    const kutular = await within(pen).findAllByRole('checkbox')
    fireEvent.click(kutular[kutular.length - 1]!)
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    expect(await screen.findByText(/Filtre yalnız ilk 5\.000 satırda uygulandı — raporu daralt\./)).toBeInTheDocument()
    expect(tfIstek.length).toBeGreaterThan(0)
  })
  it('D1: pivot tablo filtresi açıkken "Para birimi başına" (tümün toplamı) yazılmaz', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni?gorunum=gelismis')
    const pivotT = await screen.findByRole('table', { name: 'Çapraz tablo' })
    const kart = pivotT.closest('.dui-card') as HTMLElement
    fireEvent.click(within(kart).getAllByRole('button', { name: /filtresi$/ })[0]!)
    const pen = await screen.findByRole('dialog', { name: /filtresi$/ })
    const kutular = await within(pen).findAllByRole('checkbox')
    fireEvent.click(kutular[kutular.length - 1]!)
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(screen.getByRole('table', { name: 'Çapraz tablo' }).querySelector('tfoot')?.textContent).toMatch(/Tablo filtresi ·/))
    const not = screen.getByRole('table', { name: 'Çapraz tablo' }).querySelector('tfoot')?.textContent ?? ''
    expect(not).not.toMatch(/Para birimi başına/)
    expect(not).toMatch(/para birimi başına toplamlar gizli/)
  })
})

describe('Tur 78-p — PDF ekrandaki sayfayı basar', () => {
  const satir = (ad: string, h: number | null, kalem = 1) => ({ tur: 'satir', hucreler: { tedarikci: ad }, degerler: { harcama: h, otif: 50 }, kalem })
  it('gruplu: ekrana gelen her satır baskıda da var, grup başına kesme ve "+N satır daha" yok', () => {
    // Grup A: 20 satır (sunucu 7'sini gönderdi), Grup B: 3 satır
    const s = sonuc({
      satirlar: [
        { tur: 'grup', seviye: 0, etiket: 'A', degerler: { harcama: 1_000, otif: 70 }, kalem: 20, satir: 20 },
        ...[300, 200, 100, 90, 80, 70, 60].map((h, i) => satir(`a${i}`, h, 2)),
        { tur: 'grup', seviye: 0, etiket: 'B', degerler: { harcama: 30, otif: 40 }, kalem: 3, satir: 3 },
        satir('b0', 10),
        satir('b1', 10),
        satir('b2', 10),
      ],
      toplam: { degerler: { harcama: 1_030, otif: 65 }, kalem: 23, siparis: 5, satir: 23 },
    })
    const { bloklar, basilan } = tabloDuzeni(s)
    expect(basilan).toBe(10)
    expect(bloklar.flatMap((b) => b.rows).filter((r) => r.only)).toEqual([])
    expect(bloklar[0]?.rows.filter((r) => r.group === undefined).map((r) => r.cells[0])).toEqual(['a0', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6'])
    expect(bloklar.flatMap((b) => b.rows).map((r) => String(r.cells[0])).join(' ')).not.toMatch(/satır daha/)
  })
  it('grupsuz 50 satırlık sayfa: 50 satır basılır (eski kural 5 basıyordu)', () => {
    const liste = sonuc({ gruplar: [], satirlar: Array.from({ length: 50 }, (_, i) => satir(`s${i}`, 10)), toplam: { degerler: { harcama: 5_000 }, kalem: 500, siparis: 500, satir: 500 } })
    const { bloklar, basilan } = tabloDuzeni(liste)
    expect(basilan).toBe(50)
    expect(bloklar[0]?.rows).toHaveLength(50)
    expect(bloklar[0]?.rows.some((r) => r.only)).toBe(false)
    expect(baskiSatirNotu(basilan, 500, 0)).toBe('ilk 50 / 500 satır')
    expect(baskiSatirNotu(basilan, 500, 50)).toBe('51–100 / 500 satır')
    expect(baskiSatirNotu(50, 50, 0)).toBeNull()
  })
  it('ekranda tam liste (kesilenler DOM’da), baskıda gizli; kalan satırı yalnız baskıda; parçalama basılan satırı sayar', () => {
    const rows = [
      { key: 'g', group: 0 as const, cells: ['G', '1'] },
      ...Array.from({ length: 6 }, (_, i) => ({ key: `r${i}`, cells: [`r${i}`, '1'], ...(i >= 2 ? { only: 'screen' as const } : {}) })),
      { key: 'k', only: 'print' as const, cells: ['+ 4', '4'] },
    ]
    expect(printChunks({ key: 'b', rows }, 4)).toHaveLength(1) // 4 basılan satır → tek parça (gizli satırlar sayılmaz)
    // 3'lük parçada: G r0 r1 | + 4 (gizli r2–r5 parça saymaz, ilk parçada kalır)
    expect(printChunks({ key: 'b', rows }, 3).map((p) => p.rows.map((r) => r.key))).toEqual([['g', 'r0', 'r1', 'r2', 'r3', 'r4', 'r5'], ['k']])
    const { container } = render(<GroupTable label="t" head={['A', 'B']} blocks={[{ key: 'b', rows }]} printChunk={4} />)
    expect(container.querySelectorAll('tr.dui-screenonly')).toHaveLength(4)
    expect(container.querySelectorAll('tr.dui-printonly')).toHaveLength(1)
    const { container: c2 } = render(<GroupTable label="t2" head={['A', 'B']} keep={[true, false]} blocks={[{ key: 'b', rows: [{ key: 'v', cells: ['K-1', '1'] }, { key: 'k', only: 'print', cells: ['+ 9 satır daha · kalan toplam', '9'] }] }]} />)
    // uzun özet etiketi sütunu şişirmesin: keep yalnız veri satırında
    expect([...c2.querySelectorAll('tbody tr')].map((tr) => tr.querySelector('td')?.className)).toEqual(['dui-gtable__keep', ''])
    const css = readFileSync(resolve(__dirname, '../ui/print.css'), 'utf8')
    expect(css).toMatch(/^\.dui-printonly\s*{\s*display:\s*none/m)
    const baski = css.slice(css.indexOf('@media print'))
    expect(baski).toMatch(/\.dui-screenonly\s*{\s*display:\s*none !important/)
    expect(baski).toMatch(/tr\.dui-printonly\s*{\s*display:\s*table-row/)
  })
})
