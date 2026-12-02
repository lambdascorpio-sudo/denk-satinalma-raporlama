// Tur 49-Q — rapor oluşturucu (karar: "en çok 4 sayı saçma, seçebildiğim kadar"; "eklenemese de görmek isterim"):
// sayı seçimi sınırsız, ayırım en çok 4, seçilemeyen sayı/ayırım soluk + nedeniyle (başka rapor türünde var / sunucunun
// `gorunmeyen` listesi), eski sunucu (gorunmeyen yok) bozulmaz. Uydurma fixture.
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { AYIRIM_EN_COK, nedeneGore, secilemeyenler, yasakBul } from '../pages/raporlar/sihirbaz'
import { katalogOku, type Katalog } from '../pages/raporlar/veri'

const ok = (body: unknown) => ({ status: 200, body })
const o = (key: string, title: string, bicim = 'sayi') => ({ key, title, additive: true, bicim, kilitli: null })

const KATALOG = {
  tabanlar: [
    { key: 'kalem', title: 'Kalem', kilitli: null },
    { key: 'siparis', title: 'Sipariş', kilitli: null },
    { key: 'firma', title: 'Firma', kilitli: null },
    { key: 'teklif', title: 'Teklif', kilitli: null },
  ],
  boyutlar: [
    { dim: 'firma', title: 'Firma', source: 'standart' },
    { dim: 'ay', title: 'Ay', source: 'standart' },
    { dim: 'para_birimi', title: 'Para birimi', source: 'standart' },
    { dim: 'siparis_tipi', title: 'Sipariş tipi', source: 'standart' },
    { dim: 'alan:proje', title: 'Proje Kodu', source: 'excel' },
  ],
  olculer: [
    o('harcama', 'Harcama (TRY, kur çevrimli)', 'para'),
    o('siparis_sayisi', 'Sipariş sayısı'),
    o('kalem_sayisi', 'Kalem sayısı'),
    o('tedarikci_sayisi', 'Tedarikçi sayısı'),
    o('otif', 'Tam teslim %', 'yuzde'),
    o('teslim_suresi', 'Teslim süresi (gün)', 'gun'),
  ],
  teklif: {
    boyutlar: [
      { dim: 'firma', title: 'Firma', source: 'standart' },
      { dim: 'talep_no', title: 'Talep no (firma içinde)', source: 'standart' },
    ],
    olculer: [o('teklif_sayisi', 'Teklif sayısı')],
    kur_kurali: 'teklifin kendi kuru',
  },
  talep: null,
  gorunmeyen: [
    { tur: 'olcu', key: 'talep_kalem_sayisi', title: 'Talep kalemi', grup: 'hepsi', neden: 'Siparişler ekranı profilinize açık değil — yetkin yok' },
    { tur: 'boyut', key: 'alan:satinalmaci', title: 'Satınalmacı', grup: 'siparis', neden: 'Kişi bazlı veriyi görme izniniz yok' },
    { tur: 'boyut', key: 'tedarikci', title: 'Tedarikçi', grup: 'siparis', neden: 'Tedarikçiler ekranı profilinize açık değil — yetkin yok' },
  ],
  yetki_notu: 'alıcının veri yetkisiyle',
  konular: [],
}

function sonuc(taban: string, olculer: string[], gruplar: string[] = []) {
  const deg = Object.fromEntries(olculer.map((x) => [x, 10]))
  return {
    ad: 'Rapor',
    taban: { key: taban, title: taban },
    kayit_birimi: 'kalem',
    sutunlar: [{ key: 'ad', title: 'Ad', tur: 'text' }],
    gruplar: gruplar.map((g) => ({ dim: g, title: g })),
    olculer: olculer.map((x) => ({ key: x, title: x, additive: true, bicim: 'sayi' })),
    satirlar: [{ tur: 'satir', hucreler: { ad: 'A' }, degerler: deg, n: deg, kalem: 1 }],
    toplam: { degerler: deg, n: deg, kalem: 1, siparis: 1, satir: 1 },
    para_birimleri: [],
    dayanak: { satir: 1, kesilen_satir: 0, gosterilen_satir: 1, kalem: 1, siparis: 1, kur_yok: 0, tutar_bos: 0, kalemsiz_siparis: 0, teslim_durumu_yok: 0, suzgec: {}, yetki: 'x' },
    uyarilar: [],
  }
}

function handler(calls: URL[]): Handler {
  return (url) => {
    calls.push(url)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok(KATALOG)
      case '/api/raporlar':
        return ok([])
      case '/api/raporlar/calistir': {
        const t = JSON.parse(url.searchParams.get('tanim') ?? '{}') as { taban?: string; olculer?: string[]; gruplar?: string[] }
        return ok(sonuc(t.taban ?? 'kalem', t.olculer ?? ['harcama'], t.gruplar ?? []))
      }
    }
    return undefined
  }
}
const tanimlar = (calls: URL[]) =>
  calls.filter((u) => u.pathname === '/api/raporlar/calistir').map((u) => JSON.parse(u.searchParams.get('tanim') ?? '{}') as { olculer?: string[]; gruplar?: string[]; limit?: number })

afterEach(() => vi.restoreAllMocks())

describe('seçilemeyenler (saf mantık)', () => {
  const k = katalogOku(KATALOG) as Katalog
  it('başka türde olan → "X raporunda yok — Y raporuna geç"; sunucu listesi kendi grubunda + hepsi; aynı anahtar/ad tekrarlanmaz', () => {
    const tek = secilemeyenler(k, 'teklif', 'olcu')
    expect(tek.map((x) => x.key)).toEqual(['harcama', 'siparis_sayisi', 'kalem_sayisi', 'tedarikci_sayisi', 'otif', 'teslim_suresi', 'talep_kalem_sayisi'])
    expect(tek[0]?.neden).toBe('Teklifler raporunda yok — "Sipariş satırları" raporuna geç')
    expect(tek[6]?.neden).toContain('yetkin yok')
    const sip = secilemeyenler(k, 'kalem', 'boyut')
    // teklifin "Firma"sı sipariş listesinde zaten var → yok; talep no yalnız teklifte → var; sunucunun iki boyutu
    expect(sip.map((x) => x.key)).toEqual(['talep_no', 'alan:satinalmaci', 'tedarikci'])
    expect(sip[0]?.neden).toBe('Sipariş satırları raporunda yok — "Teklifler" raporuna geç')
    // teklif türünde sipariş grubuna özgü sunucu boyutları görünmez; serbest alan (alan:*) listede
    const tb = secilemeyenler(k, 'teklif', 'boyut').map((x) => x.key)
    expect(tb).toContain('alan:proje')
    expect(tb).not.toContain('alan:satinalmaci')
    expect(nedeneGore(sip).map((g) => g.ogeler.length)).toEqual([1, 1, 1])
    for (const x of [...tek, ...sip]) expect(yasakBul(x.neden)).toEqual([])
  })
  it('eski sunucu (gorunmeyen alanı yok) → yalnız türler arası fark; hedef tür kapalıysa önerilmez', () => {
    const eski = katalogOku({ ...KATALOG, gorunmeyen: undefined, tabanlar: KATALOG.tabanlar.filter((t) => t.key !== 'teklif') }) as Katalog
    expect(eski.gorunmeyen).toEqual([])
    expect(secilemeyenler(eski, 'kalem', 'olcu')).toEqual([])
  })
})

describe('sihirbaz ekranı', () => {
  it('sayılar: 4 sınırı yok — 6 sayının hepsi seçilir ve sunucuya gider; seçilemeyen sayılar soluk + neden', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/yeni?adim=4')
    await screen.findByText(/İstediğin kadar sayı seç/)
    for (const key of ['siparis_sayisi', 'kalem_sayisi', 'tedarikci_sayisi', 'otif', 'teslim_suresi']) {
      const kart = screen.getByTestId(`sihirbaz-sayi-${key}`)
      expect(kart).not.toBeDisabled()
      if (kart.getAttribute('aria-checked') !== 'true') fireEvent.click(kart)
    }
    await waitFor(() => expect(tanimlar(calls).some((t) => t.olculer?.length === 6 && t.limit !== 1)).toBe(true))
    const bolum = screen.getByTestId('sihirbaz-sayi-secilemeyen')
    expect(bolum).toHaveTextContent('Teklif sayısı')
    expect(bolum).toHaveTextContent('raporunda yok — "Teklifler" raporuna geç')
    expect(bolum).toHaveTextContent('Siparişler ekranı profilinize açık değil — yetkin yok')
    expect(screen.getByTestId('sihirbaz-sayi-yok-teklif_sayisi')).toBeDisabled()
    // örnek değerler tek sorguda (eskiden 4'lük parçalar; 12 üstü örneksizdi)
    expect(tanimlar(calls).filter((t) => t.limit === 1).every((t) => t.olculer?.length === 6)).toBe(true)
  })

  it(`ayırım: en çok ${AYIRIM_EN_COK} sırayla açılır; seçili olan sonraki sırada tekrar sunulmaz; ayrılamayanlar soluk + neden`, async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/yeni?adim=5')
    const seç = (sira: number, ad: string) => fireEvent.click(within(screen.getByRole('radiogroup', { name: `${sira}. ayırım` })).getByRole('radio', { name: ad }))
    await screen.findByRole('radiogroup', { name: '1. ayırım' })
    seç(1, 'Firma')
    seç(2, 'Ay')
    seç(3, 'Para birimi')
    expect(within(screen.getByRole('radiogroup', { name: '4. ayırım' })).queryByRole('radio', { name: 'Firma' })).toBeNull()
    seç(4, 'Sipariş tipi')
    await waitFor(() => expect(tanimlar(calls).some((t) => (t.gruplar ?? []).join() === 'firma,ay,para_birimi,siparis_tipi')).toBe(true))
    expect(screen.queryByRole('radiogroup', { name: '5. ayırım' })).toBeNull()
    const yok = screen.getByTestId('sihirbaz-ayirim-secilemeyen')
    expect(within(yok).getByRole('button', { name: 'Satınalmacı' })).toBeDisabled()
    expect(yok).toHaveTextContent('Kişi bazlı veriyi görme izniniz yok')
    expect(yok).toHaveTextContent('Talep no (firma içinde)')
  })
})

describe('gelişmiş görünüm', () => {
  it('Sayılar "en çok 4" değil seçili sayısı; seçilemeyen sayı kutusu soluk + neden; ayırım listesinde seçilemeyen seçenek pasif', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(screen.getByText('1 / 6 seçili')).toBeInTheDocument()            // Sayılar: sınır yok, kaç seçili
    expect(screen.getByRole('checkbox', { name: /Teklif sayısı/ })).toBeDisabled()
    const g1 = screen.getByRole('combobox', { name: '1. ayırım' })
    const pasif = within(g1).getByRole('option', { name: /Satınalmacı · Kişi bazlı veriyi görme izniniz yok/ }) as HTMLOptionElement
    expect(pasif.disabled).toBe(true)
  })
})
