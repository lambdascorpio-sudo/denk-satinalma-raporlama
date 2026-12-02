/**
 * Tur 47-F — Açık siparişler (Mesaj 36): dört sayaç = sekme, tek "açık" tanımı satırı, boş kuyruk, kural kapalı (asla 0),
 * tedarikçiye göre grupla, Siparişler › Gecikmiş → Açık siparişler bağlantısı. Fixture UYDURMA (adlar sahte).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, mockServer, renderApp, type Handler } from './harness'
import { FATURA_ALT, grupluSatirlar, parseListe, parseOzet, type FaturaAlt, type Kuyruk } from '../pages/acik/veri'
import { acikSiraDegis, acikSutunlari, grupOzetMetni } from '../pages/acik/sutunlar'
import { acikSayaclari, fazlaEksik } from '../pages/AcikSiparislerPage'

/** Mesaj 40 (Tur 52 P1): dört kuyruk sayılı SEKME (eskiden KPI sayacı `kpi-acik-*`) — kimlik `acik-tab-<kuyruk>`. */
const kuyrukSekmesi = (k: string) => document.getElementById(`acik-tab-${k}`) as HTMLElement

afterEach(() => vi.unstubAllGlobals())

const loc = () => screen.getByTestId('location').textContent ?? ''

const kural = (sayi: number | null, durum = 'hesaplandi', ek: Record<string, unknown> = {}) => ({ durum, sayi, birim: 'kalem', ...ek })
const OZET = {
  reference_date: '2026-09-30', tanim: 'açık (teslim bekleyen) kalem: …', tolerans_metni: 'miktar toleransı %20', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 21787, acik_kalem: 2733, hic_gelmedi: 2289, eksik: 444, onay_yok: 14800, onay_yok_uyari: 'x', termin_bos: 74 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 186, tutar_try: 7_900_000, tedarikci: 41 },
    gecikmis: { durum: 'hesaplandi', sayi: 1412, tutar_try: 23_400_000, tedarikci: 300 },
    fatura: { durum: 'hesaplandi', sayi: 6779, fazla_try: 412880, eksik_try: 96410,
      alt: { fiyat: { sayi: 318 }, miktar: { sayi: 790 }, faturasiz: { sayi: 5411 }, fiyatsiz: { sayi: 260 } } },
    baglanti: { durum: 'hesaplandi', sayi: 3188, acik_kural: 4, kapali_kural: 2,
      kurallar: { a: kural(67), b: kural(null, 'kapali', { neden: 'irsaliye no veride yok — kural kapalı.' }),
        c: kural(3105, 'hesaplandi', { kirilim: [{ tip: 'PO006', sayi: 2796, payda: 3000, oran: 0.93, yapisal: true }] }),
        d: kural(14), e: kural(2), f: kural(null, 'beklemede') } },
  },
}
const SATIR = (id: number, sid: number, ad: string, ek: Record<string, unknown> = {}) => ({
  item_id: id, order_id: id, order_no: `PO001-26-${id}`, supplier_id: sid, supplier_name: ad, supplier_code: `T-${sid}`, supplier_vkn: `${sid}000`,
  product_name: 'Uyd Bobin', quantity: 10, received_qty: 0, kalan: 10, unit: 'KG', tutar_try: 1000, promised_date: '2026-10-02', gecikme_gun: -2, buyer: 'EKAYA', ...ek,
})
const GELECEK = {
  durum: 'hesaplandi', toplam: 3, tutar_try: 3000, satirlar: [SATIR(1, 7, 'Uyd Berk'), SATIR(2, 7, 'Uyd Berk'), SATIR(3, 8, 'Uyd Ege')],
  gruplar: [
    { supplier_id: 7, supplier_name: 'Uyd Berk', supplier_code: 'T-7', supplier_vkn: '1234567890', kalem: 9, tutar_try: 3_100_000, en_erken_termin: '2026-10-02' },
    { supplier_id: 8, supplier_name: 'Uyd Ege', supplier_code: 'T-8', supplier_vkn: '3456789012', kalem: 6, tutar_try: 1_400_000, en_erken_termin: '2026-10-03' },
  ],
  dayanak: {},
}

function handler(liste: (u: URL) => unknown): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/liste':
        return { status: 200, body: liste(url) }
      case '/api/orders/':
        return { status: 200, body: { total: 0, page: 1, page_size: 1, data: [], basis: { suzgecler: {} }, ozet: { siparis: 0, kalem: 0, aylik: [] } } }
    }
    return undefined
  }
}

describe('Açık siparişler (Tur 47-F)', () => {
  it('dört sayaç = sekme; tanım satırı bir kez; sayaç tıklanınca kuyruk değişir ve liste ucu o kuyruğu ister', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler((u) => (u.searchParams.get('kuyruk') === 'gelecek' ? GELECEK : { ...GELECEK, gruplar: [] })))
    renderApp('/acik-siparisler?firma=3')
    await waitFor(() => expect(kuyrukSekmesi('gelecek')).toHaveTextContent('186'))
    expect(kuyrukSekmesi('gecikmis')).toHaveTextContent('1.412')
    expect(kuyrukSekmesi('fatura')).toHaveTextContent('6.779')
    expect(kuyrukSekmesi('baglanti')).toHaveTextContent('3.188')
    expect(kuyrukSekmesi('baglanti').getAttribute('title')).toContain('kural isabeti')
    expect(kuyrukSekmesi('gelecek')).toHaveAttribute('aria-selected', 'true')
    const tanim = screen.getAllByTestId('acik-tanim')
    expect(tanim).toHaveLength(1)
    // Tur 63-B: görünür yalnız kısa veri tarihi; tanım + sayılar (i) içinde (bilgi kaybolmaz)
    expect(tanim[0]).not.toHaveTextContent('kalem açık')
    await user.click(within(tanim[0]!).getByRole('button', { name: 'Açık kalem: tanım' }))
    const tb = await screen.findByTestId('acik-tanim-bilgi')
    expect(tb).toHaveTextContent('2.733 / 21.787 kalem açık · 2.289 hiç gelmedi · 444 eksik · tolerans %20 · yaklaşan 14 gün')
    expect(tb).toHaveTextContent('onay tarihi yok — sipariş tarihi kullanıldı · 14.800 kalem')
    await user.click(kuyrukSekmesi('gecikmis'))
    await waitFor(() => expect(loc()).toContain('kuyruk=gecikmis'))
    expect(loc()).toContain('firma=3')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/acik-siparisler/liste' && c.search.includes('kuyruk=gecikmis') && c.search.includes('company_id=3'))).toBe(true))
    expect(kuyrukSekmesi('gecikmis')).toHaveAttribute('aria-selected', 'true')
  })

  it('kuyruk 1 varsayılan tedarikçiye göre gruplu: grup başlığında kod · VKN · kalem · kalan · en erken + Excel (bu tedarikçi); düz listeye geçiş', async () => {
    const user = userEvent.setup()
    mockServer(handler((u) => (u.searchParams.get('grupla') === 'true' ? GELECEK : { ...GELECEK, gruplar: [] })))
    renderApp('/acik-siparisler')
    const grid = await screen.findByRole('grid', { name: 'Gelmesi gereken' })
    const gruplar = await within(grid).findAllByTestId('acik-grup')
    expect(gruplar).toHaveLength(2)
    // grup başlığı sütunlara dağılır (tek dar hücreye sığdırılınca satırlar üst üste biniyordu — canlı 2026-10-11)
    const satir = gruplar[0]!.closest('[role="row"]') as HTMLElement
    expect(gruplar[0]!).toHaveTextContent('T-7')
    // Tur 63-B: özet tarih ÖNDE (sığmazsa sondaki VKN kesilir, tarih değil); tam metin ipucunda
    const ozet = within(satir).getByTestId('acik-grup-ozet')
    expect(ozet.textContent).toBe('en erken 02.10.2026 · 9 kalem · VKN 1234567890')
    expect(ozet).toHaveAttribute('title', 'en erken 02.10.2026 · 9 kalem · VKN 1234567890')
    expect(within(satir).getByTestId('acik-grup-excel-7')).toBeTruthy()
    // Tur 63-B: grup Excel'i tedarikçi adının HÜCRESİNDE (sütun sırasından bağımsız) — Satınalmacı sütununda değil
    const excelHucresi = within(satir).getByTestId('acik-grup-excel-7').closest('[role="gridcell"]') as HTMLElement
    expect(excelHucresi).toHaveTextContent('Uyd Berk')
    // Tur 63-G: grup başlığı ortak tablonun TAM SATIRI — tek gridcell, tüm sütunlara yayılır (sütun sırası / genişliğinden
    // bağımsız: parçalar Satınalmacı ya da başka sütuna kaymaz)
    const hucreler = within(satir).getAllByRole('gridcell')
    expect(hucreler).toHaveLength(1)
    expect(hucreler[0]).toHaveAttribute('aria-colspan', String(within(grid).getAllByRole('columnheader').length))
    expect(within(satir).getByTestId('acik-grup-satiri')).toHaveTextContent('T-7')
    // ortak tablo: genişlik tutamağı her başlıkta (kalıcı genişlik useSutunGenislik)
    expect(within(grid).getByRole('separator', { name: 'Tedarikçi genişliği' })).toBeTruthy()
    expect(screen.getByTestId('acik-grup-excel-7').getAttribute('data-url') ?? screen.getByTestId('acik-grup-excel-7').getAttribute('href')).toContain('supplier_id=7')
    await user.click(screen.getByRole('radio', { name: 'Düz liste' }))
    await waitFor(() => expect(loc()).toContain('grupla=0'))
    await waitFor(() => expect(within(screen.getByRole('grid', { name: 'Gelmesi gereken' })).queryAllByTestId('acik-grup')).toHaveLength(0))
  })

  it('Tur 63-G: grup başlığı sütunlara dağılmaz (tam satır) — sütun ölçüsü yalnız kalem satırından; özet tarih ÖNDE', () => {
    const ac = { kalem: () => undefined, siparis: () => undefined, tedarikci: () => undefined, tedarikciExcel: () => '' }
    const cols = acikSutunlari('gelecek', 'fiyat', ac)
    const l = parseListe(GELECEK)!
    const grup = grupluSatirlar(l.satirlar, l.gruplar, true).find((r) => r.tur === 'grup')!
    for (const c of cols) {
      expect(c.cell(grup)).toBeNull()
      expect(c.text?.(grup) ?? '').toBe('')
    }
    if (grup.tur !== 'grup') throw new Error('grup satırı yok')
    expect(grupOzetMetni(grup.grup, 'gelecek')).toBe('en erken 02.10.2026 · 9 kalem · VKN 1234567890')
  })

  it('boş kuyruk: iyi haber + termini boş kalemler ayrıca (0 tablo çizilmez)', async () => {
    mockServer(handler(() => ({ durum: 'hesaplandi', toplam: 0, satirlar: [], gruplar: [], dayanak: {} })))
    renderApp('/acik-siparisler?kuyruk=gecikmis')
    expect(await screen.findByTestId('acik-bos')).toHaveTextContent('Termini boş 74 açık kalem bu hesaba girmez')
    expect(screen.getByText('Gecikmiş açık kalem yok')).toBeInTheDocument()
    expect(screen.queryByRole('grid')).toBeNull()
  })

  it('kural b kapalı: çip "kapalı" yazar (asla 0), gövde nedenini söyler', async () => {
    mockServer(handler(() => ({ durum: 'kapali', toplam: null, neden: 'irsaliye no veride yok — kural kapalı.', satirlar: [], dayanak: {} })))
    renderApp('/acik-siparisler?kuyruk=baglanti&kural=b')
    expect(await screen.findByTestId('acik-kural-kapali')).toHaveTextContent('irsaliye no veride yok')
    expect(screen.getByTestId('acik-kural-kapali')).toHaveTextContent('0 kayıt demek değildir')
    const cip = screen.getByRole('tab', { name: /^b · Aynı irsaliye no/ })
    expect(cip).toHaveTextContent('kapalı')
    expect(cip.textContent).not.toMatch(/\b0\b/)
    expect(screen.getByRole('tab', { name: /^f · / })).toHaveTextContent('yakında')
    expect(screen.queryByRole('grid')).toBeNull()
  })

  it('kuyruk 4 kanıt hücresi: iki kayıt yan yana (⇄) + neden; yapısal tip tek satır', async () => {
    const KANIT = {
      durum: 'hesaplandi', toplam: 2, satirlar: [
        { kural: 'a', item_id: 11, order_id: 11, order_no: 'PO006-26-0290', supplier_id: 1, supplier_name: 'Uyd Turbin', tutar_try: 186400, neden: 'Aynı fatura numarası 2 farklı tedarikçinin kalemine bağlı.',
          kanit: { sol: { tur: 'kalem', item_id: 11, order_id: 11, order_no: 'PO006-26-0290', supplier_id: 1, supplier_name: 'Uyd Turbin', fatura_no: '2026/4471' },
            sag: { tur: 'kalem', item_id: 12, order_id: 12, order_no: 'PO006-26-0301', supplier_id: 2, supplier_name: 'Uyd Kaya', fatura_no: '2026/4471' }, cakisan: ['fatura_no'] } },
        { kural: 'c', yapisal: true, order_type: 'PO006', item_id: null, kalem_sayisi: 2796, tutar_try: null, neden: 'PO006 tipinin … yapısal', kanit: null },
      ], dayanak: {},
    }
    mockServer(handler(() => KANIT))
    renderApp('/acik-siparisler?kuyruk=baglanti')
    const kanit = await screen.findByTestId('kanit')
    expect(kanit).toHaveTextContent('PO006-26-0290')
    expect(kanit).toHaveTextContent('⇄')
    expect(kanit).toHaveTextContent('PO006-26-0301')
    expect(kanit).toHaveTextContent('Aynı fatura numarası 2 farklı tedarikçinin kalemine bağlı.')
    expect(within(kanit).getAllByText('fatura 2026/4471')[0]?.tagName).toBe('STRONG')
    expect(screen.getByTestId('kanit-yapisal')).toHaveTextContent('PO006 · 2.796 kalem · yapısal')
    const kir = screen.getByTestId('acik-kirilim')
    expect(kir).toHaveTextContent('Evrak tipi')
    expect(kir).not.toHaveTextContent('PO006 2.796')
    await userEvent.setup().click(within(kir).getByRole('button', { name: 'Evrak tipi: açıklama' }))
    expect(await screen.findByTestId('acik-kirilim-bilgi')).toHaveTextContent('PO006 2.796 / 3.000 (yapısal')
  })

  it('Siparişler › Gecikmiş: eski sekme adresi Açık siparişler › Gecikmiş açık kuyruğuna yönlenir (süzgeç korunur)', async () => {
    mockServer(handler(() => GELECEK))
    renderApp('/siparisler?firma=3&sekme=gecikmis')
    await waitFor(() => expect(loc()).toBe('/acik-siparisler?firma=3&kuyruk=gecikmis'))
  })

  it('Siparişler › Gecikmiş kartı süzmez, Açık siparişler › Gecikmiş açık kuyruğuna gider', async () => {
    const user = userEvent.setup()
    mockServer(handler(() => GELECEK))
    renderApp('/siparisler?firma=4')
    await waitFor(() => expect(screen.getByTestId('kpi-gecikmis').tagName).toBe('BUTTON'))
    expect(screen.getByTestId('kpi-gecikmis')).toHaveAttribute('aria-pressed', 'false')
    await user.click(screen.getByTestId('kpi-gecikmis'))
    await waitFor(() => expect(loc()).toBe('/acik-siparisler?firma=4&kuyruk=gecikmis'))
  })
})

describe('veri yardımcıları', () => {
  it('ayrıştırıcı: kilitli kuyruk sayı taşımaz; gruplu satırlar grup başlığı ekler', () => {
    const o = parseOzet({ ...OZET, kuyruklar: { ...OZET.kuyruklar, gelecek: { durum: 'kilitli', sayi: null } } })
    expect(o?.gelecek.durum).toBe('kilitli')
    expect(o?.gelecek.sayi).toBeNull()
    expect(o?.baglanti.kurallar.b.durum).toBe('kapali')
    const l = parseListe(GELECEK)!
    const g = grupluSatirlar(l.satirlar, l.gruplar, true)
    expect(g.map((x) => x.tur)).toEqual(['grup', 'satir', 'satir', 'grup', 'satir'])
    expect(grupluSatirlar(l.satirlar, l.gruplar, false).every((x) => x.tur === 'satir')).toBe(true)
  })
})


/** Tur 47-H — taze göz (DOGRULAMA-47F) bulguları: veri yokken 0 yok · kilit nedeni sunucudan · tutar yok · kural isabeti. */
const VERI_YOK_NEDENI = "'Fatura Birim Fiyatı' sütunu veride yok — sapma hesaplanmaz."
const BOS_OZET = {
  ...OZET,
  kuyruklar: {
    gelecek: { durum: 'kilitli', sayi: null, neden: 'veri yok' },
    gecikmis: { durum: 'kilitli', sayi: null, neden: 'veri yok' },
    fatura: { durum: 'veri-yok', sayi: null, fazla_try: null, eksik_try: null, neden: VERI_YOK_NEDENI,
      alt: Object.fromEntries(['fiyat', 'miktar', 'faturasiz', 'fiyatsiz'].map((x) => [x, { durum: 'veri-yok', sayi: null, neden: VERI_YOK_NEDENI }])) },
    baglanti: { durum: 'veri-yok', sayi: null, ayrik_kalem: null, anahtar: null, acik_kural: 0, kapali_kural: 6, neden: "'Fatura No' sütunu veride yok — kural kapalı.",
      kurallar: Object.fromEntries(['a', 'b', 'c', 'd', 'e', 'f'].map((x) => [x, kural(null, 'kapali', { neden: 'sütun yok' })])) },
  },
}

describe('Açık siparişler — Tur 47-H', () => {
  it('veri yokken: kuyruk 3/4 kartı "veri yok" + sunucu nedeni (0 değil); kilitli kart nedeni sunucudan; fatura gövdesi "Fiyat farkı yok" demez', async () => {
    mockServer((url, init) => {
      if (url.pathname === '/api/acik-siparisler/') return { status: 200, body: BOS_OZET }
      if (url.pathname === '/api/acik-siparisler/liste')
        return { status: 200, body: { durum: 'veri-yok', toplam: null, neden: VERI_YOK_NEDENI, satirlar: [], gruplar: [], dayanak: {} } }
      return handler(() => null)(url, init)
    })
    renderApp('/acik-siparisler?kuyruk=fatura')
    expect(await screen.findByTestId('acik-veri-yok')).toHaveTextContent('Fatura Birim Fiyatı')
    expect(screen.getByTestId('acik-veri-yok')).toHaveTextContent('0 demek değildir')
    expect(screen.queryByText('Fiyat farkı yok')).toBeNull()
    expect(screen.queryByTestId('acik-bos')).toBeNull()
    // Mesaj 40: sekmede sayı yerine "veri yok" (0 değil); sunucu nedeni sekmenin ipucunda
    expect(kuyrukSekmesi('fatura')).toHaveTextContent('veri yok')
    expect(kuyrukSekmesi('fatura').getAttribute('title')).toContain('Fatura Birim Fiyatı')
    expect(kuyrukSekmesi('baglanti')).toHaveTextContent('veri yok')
    expect(kuyrukSekmesi('baglanti').getAttribute('title')).toContain('Fatura No')
    expect(kuyrukSekmesi('gecikmis')).toHaveTextContent('veri yok')
    expect(kuyrukSekmesi('gecikmis').getAttribute('title')).toContain('veri yok — sayı hesaplanmaz')
    expect(kuyrukSekmesi('gecikmis').getAttribute('title')).not.toContain('termin yok')
    expect(screen.getByRole('tab', { name: /^Fiyat farkı/ })).toHaveTextContent('veri yok')
  })

  it('liste kilitli + neden "veri yok": gövde "termin yok" ya da "kalem yok" yazmaz', async () => {
    mockServer((url, init) => {
      if (url.pathname === '/api/acik-siparisler/') return { status: 200, body: BOS_OZET }
      if (url.pathname === '/api/acik-siparisler/liste') return { status: 200, body: { durum: 'kilitli', toplam: null, neden: 'veri yok', satirlar: [], gruplar: [], dayanak: {} } }
      return handler(() => null)(url, init)
    })
    renderApp('/acik-siparisler?kuyruk=gecikmis')
    expect(await screen.findByTestId('acik-kilitli')).toHaveTextContent('sipariş verisi yok')
    expect(screen.queryByText('Gecikmiş açık kalem yok')).toBeNull()
    expect(screen.getByTestId('acik-kilitli').textContent).not.toContain('termin yok')
  })

  it('tutarlar null: "+0 / −0 TL" değil "tutar yok"; kuyruk 4 sayacı kural isabeti + ayrık kalem', () => {
    expect(fazlaEksik(null, null)).toBe('tutar yok')
    expect(fazlaEksik(1500, null)).toBe('+1.500 / −0 TL')   // tek taraf boş küme = gerçek sıfır (sunucu SUM CASE)
    const o = parseOzet({
      ...OZET,
      kuyruklar: {
        ...OZET.kuyruklar,
        fatura: { ...OZET.kuyruklar.fatura, fazla_try: null, eksik_try: null },
        baglanti: { ...OZET.kuyruklar.baglanti, sayi: 4400, ayrik_kalem: 4075, anahtar: 67 },
      },
    })
    const kartlar = acikSayaclari(o, 'gelecek', () => {}, false)
    const fat = kartlar.find((k) => k.id === 'acik-fatura')!
    const bag = kartlar.find((k) => k.id === 'acik-baglanti')!
    expect(fat.state).toBeUndefined()
    expect('context' in fat && fat.context).toBe('fiyat farkı tutar yok')
    expect('unit' in bag && bag.unit).toBe('kural isabeti')
    expect('context' in bag && String(bag.context)).toContain('4.400 kural isabeti = 4.075 ayrık kalem (bir kalem birden çok kurala girebilir) + 67 fatura/irsaliye no')
  })
})

/** Telefon (≤767): satır karta döner — sipariş no başlık, kalan TL değer, gecikme rozet, tedarikçi alt satır. */
function telefon() {
  const eslesen = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
}

describe('Açık siparişler — telefon', () => {
  it('telefonda gecikmiş kuyruk: dört sayaç görünür, satır hücreleri telefon yuvalarına (başlık · değer · rozet · alt) dağılır', async () => {
    telefon()
    const GEC = { ...GELECEK, gruplar: [], satirlar: [SATIR(1, 7, 'Uyd Berk', { gecikme_gun: 12, tutar_try: 2500 })] }
    mockServer(handler(() => GEC))
    renderApp('/acik-siparisler?kuyruk=gecikmis')
    const grid = await screen.findByRole('grid', { name: 'Gecikmiş açık' })
    for (const id of ['acik-gelecek', 'acik-gecikmis', 'acik-fatura', 'acik-baglanti']) expect(kuyrukSekmesi(id.replace('acik-', ''))).toBeInTheDocument()
    const hucre = (slot: string) => grid.querySelector(`[role="row"] .dui-table__cell--ph-${slot}:not([role="columnheader"])`)
    await waitFor(() => expect(within(grid).getByText('PO001-26-1')).toBeInTheDocument())
    const baslik = within(grid).getByText('PO001-26-1').closest('.dui-table__cell--ph-title')
    expect(baslik).not.toBeNull()
    expect(within(grid).getByText('12 gün').closest('.dui-table__cell--ph-badge')).not.toBeNull()
    expect(within(grid).getByText('Uyd Berk').closest('.dui-table__cell--ph-meta')).not.toBeNull()
    expect(hucre('value')).not.toBeNull()
    expect(grid.querySelectorAll('.dui-table__cell--ph-value').length).toBeGreaterThan(0)
  })

  it('her kuyruk ve alt sekmede telefon kartı tam: tek başlık, tek değer (TL), en çok bir rozet; kuyruk 4 kanıtı alt satırda', () => {
    const ac = { kalem: () => {}, siparis: () => {}, tedarikci: () => {}, tedarikciExcel: () => '' }
    const durumlar: [Kuyruk, FaturaAlt][] = [['gelecek', 'fiyat'], ['gecikmis', 'fiyat'], ...FATURA_ALT.map((a): [Kuyruk, FaturaAlt] => ['fatura', a]), ['baglanti', 'fiyat']]
    for (const [k, a] of durumlar) {
      const cols = acikSutunlari(k, a, ac)
      const yuva = (s: string) => cols.filter((c) => c.phoneSlot === s)
      expect(yuva('title'), `${k}/${a}`).toHaveLength(1)
      expect(yuva('value').map((c) => c.key), `${k}/${a}`).toEqual(['tl'])
      expect(yuva('badge').length, `${k}/${a}`).toBeLessThanOrEqual(1)
      expect(yuva('meta').length, `${k}/${a}`).toBeGreaterThanOrEqual(1)
    }
    expect(acikSutunlari('baglanti', 'fiyat', ac).find((c) => c.key === 'kanit')?.phoneSlot).toBe('meta')
  })
})

/** Tur 47-J — ekranda görülen yerleşim hatası: kuyruk 4 kanıt hücresi 36 px satırın altına taşıyordu; tanım satırı kural
 *  çipleriyle aynı 36 px satıra sığmıyordu. jsdom ölçemez → sınıf/öznitelik düzeyinde sınanır. */
describe('Açık siparişler — Tur 47-J yerleşim', () => {
  const KANIT_J = {
    durum: 'hesaplandi', toplam: 2, satirlar: [
      { kural: 'a', item_id: 11, order_id: 11, order_no: 'PO006-26-0290', supplier_id: 1, supplier_name: 'Uyd Turbin', tutar_try: 186400, neden: 'Aynı fatura numarası 2 farklı tedarikçinin kalemine bağlı.',
        kanit: { sol: { tur: 'kalem', item_id: 11, order_id: 11, order_no: 'PO006-26-0290', supplier_id: 1, supplier_name: 'Uyd Turbin', fatura_no: '2026/4471' },
          sag: { tur: 'kalem', item_id: 12, order_id: 12, order_no: 'PO006-26-0301', supplier_id: 2, supplier_name: 'Uyd Kaya', fatura_no: '2026/4471' }, cakisan: ['fatura_no'] } },
      { kural: 'c', yapisal: true, order_type: 'PO006', item_id: null, kalem_sayisi: 2796, tutar_try: null, neden: 'PO006 tipinin … yapısal', kanit: null },
    ], dayanak: {},
  }

  it('kanıt hücresi iki SABİT satır: kayıtlar tek satır (sarmaz, üç nokta, tam metin title) + neden tek satır (title); satır yüksekliği DataTable rowHeight', async () => {
    mockServer(handler(() => KANIT_J))
    renderApp('/acik-siparisler?kuyruk=baglanti')
    const kanit = await screen.findByTestId('kanit')
    // sarma yok: eski flex-wrap kabı (dui-filterline) ve taraf başına blok kesme (dui-truncate) kalktı
    expect(kanit.querySelector('.dui-filterline')).toBeNull()
    for (const t of within(kanit).getAllByTestId('kanit-taraf')) expect(t).not.toHaveClass('dui-truncate')
    const kayit = within(kanit).getByTestId('kanit-kayitlar')
    expect(kayit).toHaveClass('dui-truncate')
    expect(kayit.getAttribute('title')).toContain('PO006-26-0290')
    expect(kayit.getAttribute('title')).toContain(' ⇄ ')
    expect(kayit.getAttribute('title')).toContain('PO006-26-0301 Uyd Kaya · fatura 2026/4471')
    const neden = within(kanit).getByTestId('kanit-neden')
    expect(neden).toHaveClass('dui-truncate')
    expect(neden).toHaveAttribute('title', 'Aynı fatura numarası 2 farklı tedarikçinin kalemine bağlı.')
    // yapısal satır da iki tek satır
    const yap = screen.getByTestId('kanit-yapisal')
    expect(yap.querySelectorAll(':scope > .dui-truncate')).toHaveLength(2)
    // satır yüksekliği DataTable'ın kendi seçeneğinden (sayfaya özel CSS yok): kanıt satırı 56 px
    expect(kanit.closest('[role="row"]')).toHaveStyle({ height: '56px' })
  })

  it('kuyruk 4 kural çipleri sayfa satırında değil kendi satırında; tanım satırı tek satır + tam metin title; kuyruk 1 değişmedi', async () => {
    mockServer(handler((u) => (u.searchParams.get('kuyruk') === 'baglanti' ? KANIT_J : GELECEK)))
    renderApp('/acik-siparisler?kuyruk=baglanti')
    const satir = await screen.findByTestId('acik-kural-satiri')
    expect(within(satir).getByRole('tablist', { name: 'Bağlanma kuralı' })).toBeInTheDocument()
    expect(within(screen.getByTestId('sayfa-eylemleri')).queryByRole('tablist', { name: 'Bağlanma kuralı' })).toBeNull()
    const tanim = await screen.findByTestId('acik-tanim')
    expect(tanim).toHaveClass('dui-truncate')
    await userEvent.setup().click(within(tanim).getByRole('button', { name: 'Açık kalem: tanım' }))
    const tb = await screen.findByTestId('acik-tanim-bilgi')
    expect(tb).toHaveTextContent('2.733 / 21.787 kalem açık')
    expect(tb).toHaveTextContent('onay tarihi yok — sipariş tarihi kullanıldı · 14.800 kalem')
    await userEvent.setup().keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByTestId('acik-tanim-bilgi')).toBeNull())
    // kuyruk 1: çip satırı yok, satır yüksekliği varsayılan (satırda satır içi yükseklik yok)
    await userEvent.setup().click(kuyrukSekmesi('gelecek'))
    await waitFor(() => expect(screen.queryByTestId('acik-kural-satiri')).toBeNull())
    const grid = await screen.findByRole('grid')
    const veriSatiri = within(grid).getAllByRole('row').find((r) => !r.classList.contains('dui-table__row--head'))!
    expect(veriSatiri.style.height).toBe('')
  })
})

describe('Tur 63-G: başlıktan sürükle-sırala → sütun seçiminin sırası (panel + Excel aynı liste)', () => {
  it('ekran anahtarı kataloğa çevrilir; yalnız seçili sütunlar yer değiştirir, tabloda olmayan seçim sonda kalır', () => {
    // gelecek kuyruğu: ted → supplier_name, alici → buyer, urun → product_name (ACIK_TF_KOLONU)
    const secili = ['order_no', 'supplier_name', 'product_name', 'buyer', 'invoice_no']
    expect(acikSiraDegis(['ilk', 'alici', 'ted', 'urun'], 'gelecek', secili)).toEqual(['order_no', 'buyer', 'supplier_name', 'product_name', 'invoice_no'])
    // kuyruk hesap sütunu (kuyruk_ öneki) da aynı yoldan
    expect(acikSiraDegis(['ilk', 'gun', 'kalan'], 'gelecek', ['order_no', 'kuyruk_kalan', 'kuyruk_termine'])).toEqual(['order_no', 'kuyruk_termine', 'kuyruk_kalan'])
  })
})
