import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { tfKosullari, tfSuz, type TabloFiltresi, type TfOkuyucu } from '../ui/tabloKurali'
import { ozetMetni } from '../ui/hucreHesap'
import { pbAdi } from '../pages/FiyatPage'
import { fmtPara, paraBirimiAdi } from '../pages/raporlar/veri'
import { hucreCevir, TEKLIF_NEDENI } from '../pages/secim/veri'
import { NEDEN } from '../pages/TekliflerPage'

/**
 * Tur 47-C — Tur 46'dan kalan küçük açıklar:
 * 1) istemci "termini geçmiş" = sunucu `metrikler.termin_gecmis_sql` (bekleyen kalem + termin < veri tarihi), yalnız termin sütunu;
 * 2) SuzgecKapsami çubukla AYNI /count isteğini paylaşır; 3) ekranda para birimi tek yazım "TL"; 4) Karşılaştır › teklif
 * "Tasarruf" hücresi ham durum kodu yerine okunur metin.
 */

type Satir = Record<string, unknown>
const oku: TfOkuyucu<Satir> = { deger: (r, a) => r[a] }
const KATALOG = {
  // tfKosullari yalnız anahtar · tür · filtrelenir okur
  sutunlar: [
    { anahtar: 'promised_date', ad: 'Termin', grup: 'teslim', tur: 'tarih' as const, varsayilanGorunur: true, filtrelenir: true, siralanir: true, veriYok: false },
    { anahtar: 'order_date', ad: 'Sipariş tarihi', grup: 'siparis', tur: 'tarih' as const, varsayilanGorunur: true, filtrelenir: true, siralanir: true, veriYok: false },
  ],
}
const TF: TabloFiltresi[] = [{ anahtar: 'promised_date', op: 'termin_gecmis', degerler: [], bos: false }]
const REF = '2026-06-30'

describe('1) istemci termin_gecmis = sunucu termin_gecmis_sql (bekleyen + termin < veri tarihi)', () => {
  const rows: Satir[] = [
    { id: 1, promised_date: '2026-05-01', delivery_status: 'Kısmen', line_status: null, stock_entry_date: '2026-05-03' }, // kısmen geldi, kalan bekleniyor → VAR
    { id: 2, promised_date: '2026-05-01', delivery_status: 'OK', line_status: null, stock_entry_date: '2026-05-03' }, // teslim edildi → yok
    { id: 3, promised_date: '2026-05-01', delivery_status: 'Fazla', line_status: null, stock_entry_date: '2026-05-03' }, // fazla teslim = teslim → yok
    { id: 4, promised_date: '2026-05-01', delivery_status: 'Hiç', line_status: 'iptal', stock_entry_date: null }, // iptal → yok
    { id: 5, promised_date: '2026-05-01', delivery_status: 'Hiç', line_status: 'kapandi', stock_entry_date: null }, // kısmi teslimle kapandı → yok
    { id: 6, promised_date: '2026-07-15', delivery_status: 'Hiç', line_status: null, stock_entry_date: null }, // termini gelmedi → yok
    { id: 7, promised_date: '2026-06-30', delivery_status: 'Hiç', line_status: null, stock_entry_date: null }, // termin = veri tarihi (< değil) → yok
    { id: 8, promised_date: '2026-05-01', delivery_status: 'OK', line_status: null, stock_entry_date: '  ' }, // 'OK' ama stok girişi boş → açık (Tur 47 tek tanım) → VAR
    { id: 9, promised_date: null, delivery_status: 'Hiç', line_status: null, stock_entry_date: null }, // termin yok → yok
    { id: 10, promised_date: '2026-05-01 00:00:00', delivery_status: 'Hiç', line_status: 'acik', stock_entry_date: null }, // açık → VAR
    { id: 11, promised_date: '2026-05-01', delivery_status: 'Hiç' }, // stok giriş sütunu yok (sunucu KeyError, sessiz açık yok) → yok
  ]

  it('yalnız teslim bekleyen (iptal/kapandı değil) ve termini veri tarihinden önce olan kalem süzgeçte kalır', () => {
    const { kosullar, gecersiz } = tfKosullari(KATALOG, TF, REF)
    expect(gecersiz).toEqual([])
    expect(tfSuz(rows, kosullar, oku).map((r) => r.id)).toEqual([1, 8, 10])
  })

  it('eski tanım (yalnız tarih < veri tarihi) teslim edilmiş/iptal kalemi de sayıyordu — artık saymaz', () => {
    const { kosullar } = tfKosullari(KATALOG, TF, REF)
    const sonuc = tfSuz(rows, kosullar, oku).map((r) => r.id)
    for (const id of [2, 3, 4, 5]) expect(sonuc).not.toContain(id)
  })

  it('termin dışı tarih sütununda "termini geçmiş" geçersiz (sunucu 400) — uygulanmaz', () => {
    const f: TabloFiltresi[] = [{ anahtar: 'order_date', op: 'termin_gecmis', degerler: [], bos: false }]
    const { kosullar, gecersiz } = tfKosullari(KATALOG, f, REF)
    expect(kosullar).toEqual([])
    expect(gecersiz).toEqual(f)
  })

  it('aynı sütunda başka koşulla VEYA, diğer göreli tarihler eskisi gibi aralık', () => {
    const f: TabloFiltresi[] = [...TF, { anahtar: 'promised_date', op: 'arasinda', degerler: ['2026-07-01', '2026-07-31'], bos: false }]
    const { kosullar } = tfKosullari(KATALOG, f, REF)
    expect(tfSuz(rows, kosullar, oku).map((r) => r.id)).toEqual([1, 6, 8, 10])
    const bu = tfKosullari(KATALOG, [{ anahtar: 'order_date', op: 'bu_ay', degerler: [], bos: false }] as TabloFiltresi[], REF).kosullar[0]
    expect(bu?.op).toBe('arasinda')
    expect(bu?.arg).toEqual(['2026-06-01', '2026-06-30'])
  })
})

const F = 'evrak_tipi:PO002'
const sayimHandler: Handler = (url, init) => {
  if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
  if (url.pathname === '/api/filters/count') {
    const f = url.searchParams.getAll('f')
    return {
      status: 200,
      body: {
        orders: 318, base_orders: 2241,
        filters: f.map((x) => ({ field: x.split(/[~:]/)[0], label: 'Sipariş tipi', values: ['PO002'], value_labels: [], empty: false, text: '', level: 'siparis' })),
        without: [],
        ...(url.searchParams.get('adim') === 'true' ? { adimlar: f.map((x) => ({ field: x.split(/[~:]/)[0], orders: 318 })) } : {}),
        kalem: 1204, tutar_try: 7_812_000, kur_yok: 0,
      },
    }
  }
  return happyHandler(url, init)
}

describe('2) SuzgecKapsami çubukla aynı /api/filters/count isteğini paylaşır', () => {
  it('süzgeçli sayfada sayım yalnız çubuğun anahtarıyla (adim=1) gider; adımsız ikinci istek YOK', async () => {
    const { calls } = mockServer(sayimHandler)
    renderApp(`/ozet?f=${encodeURIComponent(F)}`)
    await screen.findByRole('group', { name: 'Genel filtre' })
    const sayimlar = () => calls.filter((c) => c.path === '/api/filters/count')
    await waitFor(() => expect(sayimlar().length).toBeGreaterThan(0))
    // kapsam cümlesi (SuzgecKapsami) çizildi → sayım okundu
    await waitFor(() => expect(document.body.textContent).toContain('318'))
    const adimsiz = sayimlar().filter((c) => new URLSearchParams(c.search).get('adim') !== 'true')
    expect(adimsiz).toEqual([])
    expect(new Set(sayimlar().map((c) => c.search)).size).toBe(1)
  })
})

describe('3) para birimi: ekranda tek yazım "TL" (kod TRY değişmez)', () => {
  it('ad yardımcıları TRY ve TL kodunu "TL" yazar; diğer kodlar aynen', () => {
    expect(pbAdi('TRY')).toBe('TL')
    expect(pbAdi('TL')).toBe('TL')
    expect(pbAdi('USD')).toBe('USD')
    expect(paraBirimiAdi('TRY')).toBe('TL')
    expect(paraBirimiAdi(null)).toBe('TL')
    expect(paraBirimiAdi('EUR')).toBe('EUR')
    expect(fmtPara(2_500_000, 'TRY')).toMatch(/ TL$/)
  })

  it('hücre seçimi özeti TRY kodlu toplamı "TL" yazar', () => {
    const m = ozetMetni({ hucre: 2, sayi: 2, toplam: 1500, ortalama: 750, birim: 'TRY', karisik: null })
    expect(m).toContain('TL')
    expect(m).not.toMatch(/\bTRY\b/)
  })

  it('Özet ekranında görünen metinde "TRY" yazmaz', async () => {
    mockServer(happyHandler)
    renderApp('/ozet')
    await screen.findByText(/Mn TL · KDV hariç/)
    expect(document.body.textContent ?? '').not.toMatch(/\bTRY\b/)
  })
})

describe('4) Karşılaştır › teklif "Tasarruf" hücresi: durum kodu → okunur metin', () => {
  it('no_order / evrak_disi Türkçe yazılır; sunucu kodu hücrede görünmez', () => {
    expect(hucreCevir('tasarruf', { deger: null, not: 'no_order', dayanak: null, isaret: '', ek: {} } as never).empty).toBe('siparişe bağlantı yok')
    expect(hucreCevir('tasarruf', { deger: null, not: 'evrak_disi', dayanak: null, isaret: '', ek: {} } as never).empty).toBe('evrak dışı')
    expect(hucreCevir('tasarruf', { deger: null, not: 'no_competition', dayanak: null, isaret: '', ek: {} } as never).empty).toBe('rekabet yok (karşılaştırılabilir rakip teklifi yok)')
  })

  it('bilinmeyen kod ve "veri yok" aynen; başka satırın notu çevrilmez', () => {
    expect(hucreCevir('tasarruf', { deger: null, not: 'yeni_kod', dayanak: null, isaret: '', ek: {} } as never).empty).toBe('yeni_kod')
    expect(hucreCevir('tasarruf', { deger: null, not: null, dayanak: null, isaret: '', ek: {} } as never).empty).toBe('veri yok')
    expect(hucreCevir('fark', { deger: null, not: 'no_order', dayanak: null, isaret: '', ek: {} } as never).empty).toBe('no_order')
  })

  it('Teklifler ekranı ile tek kaynak', () => {
    expect(NEDEN).toBe(TEKLIF_NEDENI)
  })
})
