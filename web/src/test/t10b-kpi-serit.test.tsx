/// <reference types="node" />
// Tur 10 T10B — KPI şeridi (mesaj10 N1) + bulgu satırı (N2) + kart süzgeci (PUAN karar 6). Uydurma fixture.
import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { FindingRow, KpiStrip, type KpiCardProps } from '../ui'
import { readFileSync, readdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { aylikEgilim, donemMetni, parseSiparisOzeti, siparisKartlari } from '../pages/SiparislerPage'
import { parseTedarikciOzeti, tedarikciKartlari } from '../pages/TedarikcilerPage'
import { teklifKartlari, parseSummary } from '../pages/TekliflerPage'
import { urunKartlari } from '../pages/UrunlerPage'

const here = dirname(fileURLToPath(import.meta.url))
const loc = () => screen.getByTestId('location').textContent ?? ''

const YEDI: KpiCardProps[] = [
  { id: 'bilgi', label: 'Hacim', value: '1.243', unit: 'adet', context: '5.191 alt kayıt' },
  { id: 'egilim', label: 'Tutar', value: '373,9', unit: 'Mn TRY', context: 'dönem', visual: { kind: 'trend', values: [1, 2, null, 4], label: 'eğilim' } },
  { id: 'pay', label: 'Pay', value: '%86,4', unit: 'kayıt', visual: { kind: 'share', ratio: 0.864, label: 'pay' } },
  { id: 'kritik', label: 'Kritik', value: '116', unit: 'kayıt', critical: true, filter: { active: false, onToggle: () => {} } },
  { id: 'etkin', label: 'Etkin', value: '9', unit: 'kayıt', critical: true, filter: { active: true, onToggle: () => {} } },
  { id: 'yok', label: 'Veri yok', state: 'veri-yok', reason: 'dönemde kayıt yok' },
  { id: 'kilit', label: 'Kilitli', state: 'kilitli', lock: <span>gerekli sütun</span> },
]

describe('KpiStrip (ui)', () => {
  it('7 hâl: veri yok 0 yazmaz, kilitli çağıranın desenini çerçeveler, süzer kart düğmedir', async () => {
    const tik: string[] = []
    const cards = YEDI.map((c) => (c.state === undefined && c.filter ? { ...c, filter: { ...c.filter, onToggle: () => tik.push(c.id) } } : c))
    render(<KpiStrip cards={cards} />)
    const serit = screen.getByTestId('kpi-serit')
    expect(serit.querySelectorAll('.dui-kpicard')).toHaveLength(7)
    expect(screen.getByTestId('kpi-yok')).toHaveTextContent('veri yok')
    expect(screen.getByTestId('kpi-yok').textContent).not.toMatch(/\b0\b/)
    expect(screen.getByTestId('kpi-kilit')).toHaveAttribute('data-state', 'kilitli')
    expect(within(screen.getByTestId('kpi-kilit')).getByText('gerekli sütun')).toBeInTheDocument()
    expect(screen.getByTestId('kpi-egilim').querySelector('svg polyline')).not.toBeNull()
    expect(screen.getByTestId('kpi-pay').querySelector('.dui-kpicard__sharefill')).toHaveStyle({ width: '86.4%' })
    expect(screen.getByTestId('kpi-etkin')).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByTestId('kpi-bilgi').tagName).toBe('ARTICLE')
    await userEvent.click(screen.getByTestId('kpi-kritik'))
    expect(tik).toEqual(['kritik'])
  })

  it('şeritte en çok 2 kritik ton (K6); üçüncü kritik kart nötr çizilir', () => {
    const k = (id: string): KpiCardProps => ({ id, label: id, value: '1', unit: 'kayıt', critical: true })
    render(<KpiStrip cards={[k('a'), k('b'), k('c')]} />)
    expect(document.querySelectorAll('.dui-kpicard--kritik')).toHaveLength(2)
    expect(screen.getByTestId('kpi-c')).not.toHaveClass('dui-kpicard--kritik')
  })

  it('değer null → veri yok (0 değil); birim sayıyla birlikte', () => {
    render(<KpiStrip cards={[{ id: 'x', label: 'X', value: null, unit: 'kayıt', context: 'neden' }, { id: 'y', label: 'Y', value: '5', unit: 'kayıt' }]} />)
    expect(screen.getByTestId('kpi-x')).toHaveTextContent('veri yok')
    expect(screen.getByTestId('kpi-y')).toHaveTextContent('5kayıt')
  })

  it('ui bileşenleri iş alanı kelimesi içermez', () => {
    const yasak = /sipariş|tedarikçi|teklif|ürün|fatura|kalem|firma/i
    for (const f of readdirSync(resolve(here, '../ui')).filter((f) => f === 'KpiStrip.tsx' || f === 'FindingRow.tsx')) {
      const src = readFileSync(resolve(here, '../ui', f), 'utf8')
      expect(src.match(yasak), f).toBeNull()
    }
  })
})

describe('FindingRow (ui)', () => {
  it('cümle hep görünür, ayrıntı varsayılan kapalı, açık/kapalı anahtar başına hatırlanır', async () => {
    localStorage.removeItem('t10b.test.1')
    const { unmount } = render(<FindingRow sentence="Cümle burada." detail={<p>ayrıntı metni</p>} storageKey="t10b.test.1" />)
    expect(screen.getByTestId('bulgu-cumle')).toHaveTextContent('Cümle burada.')
    expect(screen.queryByText('ayrıntı metni')).toBeNull()
    await userEvent.click(screen.getByTestId('bulgu-ayrinti'))
    expect(screen.getByText('ayrıntı metni')).toBeInTheDocument()
    unmount()
    render(<FindingRow sentence="Cümle burada." detail={<p>ayrıntı metni</p>} storageKey="t10b.test.1" />)
    expect(screen.getByText('ayrıntı metni')).toBeInTheDocument() // hatırlandı
    render(<FindingRow sentence="Başka." detail={<p>ikinci ayrıntı</p>} storageKey="t10b.test.2" />)
    expect(screen.queryByText('ikinci ayrıntı')).toBeNull() // başka anahtar (kullanıcı) etkilenmez
  })

  it('bulgu yoksa sakin metin; ayrıntı düğmesi çizilmez', () => {
    render(<FindingRow sentence={null} detail={<p>x</p>} />)
    expect(screen.queryByTestId('bulgu-ayrinti')).toBeNull()
  })
})

describe('sayfa yardımcıları', () => {
  it('dönem metni, aylık eğilimde boş ay gerçek 0 · kursuz ay null', () => {
    expect(donemMetni('2026-01-02', '2026-07-23')).toBe('Oca–Tem 2026')
    expect(donemMetni('2025-11-02', '2026-02-01')).toBe('Kas 2025–Şub 2026')
    expect(donemMetni(null, '2026-01-01')).toBeNull()
    expect(aylikEgilim([{ ay: '2026-01', tutarTry: 5 }, { ay: '2026-03', tutarTry: null }], 3)).toEqual([5, 0, null])
  })

  // ── Tur 10 T10B3 — taze göz denetimi (DENETIM-T10B) ────────────────────────────────────────────────────────
  it('B2: ilk veri ayından ÖNCEKİ aylar veri yok (null, çizilmez); aralık içindeki boş ay gerçek 0', () => {
    // veri Oca 2026'da başlıyor → Ağu–Ara 2025 0 TL değil null
    const a = aylikEgilim([{ ay: '2026-01', tutarTry: 5 }, { ay: '2026-03', tutarTry: 7 }, { ay: '2026-02', tutarTry: null }], 7)
    expect(a).toEqual([null, null, null, null, 5, null, 7])
    expect(aylikEgilim([{ ay: '2026-01', tutarTry: 5 }, { ay: '2026-04', tutarTry: 2 }], 6)).toEqual([null, null, 5, 0, 0, 2])
    expect(aylikEgilim([], 12)).toEqual([])
  })

  it('B1/B3: Faturası gelmemiş kartı tutarı faturasız KALEMLERDEN (Risk tanımı) yazar; siparişin tüm kalemlerinden değil; kur yok N', () => {
    const tum = parseSiparisOzeti({ ozet: { siparis: 10, kalem: 40, tutar_try: 1_000_000, aylik: [] } })
    const inv = (f: Record<string, unknown> | undefined) => parseSiparisOzeti({ ozet: { siparis: 560, kalem: 2000, tutar_try: 112_613_504.89, aylik: [], faturasiz: f } })
    const kart = (i: ReturnType<typeof inv>) => siparisKartlari({ tum, late: null, inv: i, loading: false, tab: 'tum', onFilter: () => {}, lock: null }).find((c) => c.id === 'faturasiz')
    expect(kart(inv({ kalem: 1202, tutar_try: 58_800_000, kur_yok_kalem: 0 }))).toMatchObject({ value: '560', unit: 'sipariş', context: '1.202 kalem · 58,8 Mn TL' })
    expect(kart(inv({ kalem: 1202, tutar_try: 58_800_000, kur_yok_kalem: 91 }))).toMatchObject({ context: '1.202 kalem · 58,8 Mn TL · kur yok 91 kalem' })
    expect(kart(inv({ kalem: 3, tutar_try: null, kur_yok_kalem: 3 }))).toMatchObject({ context: '3 kalem · tutar veri yok · kur yok 3 kalem' })
    // sunucu faturasız bloğu göndermezse siparişin tüm-kalem tutarına düşmez
    const eski = kart(inv(undefined))
    expect(eski && 'context' in eski ? eski.context : '').not.toContain('112,6')
  })

  it('Ş2/B3: Tek kaynak kartı liste birimini (tedarikçi) yazar; ürün + tutar bağlamda; ilk N ve tek kaynak kur yok N', () => {
    const tb = { aktif_tedarikci: 627, ilk_n: 10, ilk_n_try: 177_043_962.86, toplam_try: 373_867_326.64, ilk_n_pay_pct: 47.35, basis: {} }
    const k = (ozet: Record<string, unknown>) => tedarikciKartlari({ oz: parseTedarikciOzeti({ ozet: { ...tb, ...ozet } }), loading: false, tekKaynakEtkin: false, onTekKaynak: () => {}, lock: null })
    const a = k({ kur_yok_kalem: 0, tek_kaynak: { urun: 181, tedarikci: 67, tutar_try: 117_309_497.81, kur_yok_kalem: 0 } })
    expect(a.find((c) => c.id === 'tek-kaynak')).toMatchObject({ value: '67', unit: 'tedarikçi', context: '181 ürün · 117,3 Mn TL' })
    expect(a.find((c) => c.id === 'ilk-n')).toMatchObject({ context: '177,0 Mn / 373,9 Mn TL' })
    const b = k({ kur_yok_kalem: 244, tek_kaynak: { urun: 181, tedarikci: 67, tutar_try: 117_309_497.81, kur_yok_kalem: 12 } })
    expect(b.find((c) => c.id === 'tek-kaynak')).toMatchObject({ context: '181 ürün · 117,3 Mn TL · kur yok 12 kalem' })
    expect(b.find((c) => c.id === 'ilk-n')).toMatchObject({ context: '177,0 Mn / 373,9 Mn TL · kur yok 244 kalem' })
  })

  // Tur 67-B (karar): sipariş özet cümlesi kalktı — sayıları kartlarda (siparisKartlari testleri); özet yoksa null kalır
  it('sipariş özeti yoksa null (sayı uydurulmaz)', () => {
    expect(parseSiparisOzeti({ total: 3 })).toBeNull()
  })

  it('tedarikçi (T10B2): kimlik tekrarı ve kazanma oranı sunucu özetinden; hesaplanamayan veri yok (0 değil)', () => {
    const tb = { aktif_tedarikci: 3, ilk_n: 10, ilk_n_pay_pct: null, tek_kaynak: { urun: 0, tedarikci: 0, tutar_try: null }, basis: {} }
    const kart = (ozet: Record<string, unknown>, id: string) =>
      tedarikciKartlari({ oz: parseTedarikciOzeti({ ozet: { ...tb, ...ozet } }), loading: false, tekKaynakEtkin: false, onTekKaynak: () => {}, lock: null }).find((c) => c.id === id)
    expect(kart({ kimlik_tekrari: { kayit: 4, kume: 2, tedarikci: 30 } }, 'kimlik-tekrari')).toMatchObject({ value: '4', unit: 'kayıt', context: '2 küme · 30 tedarikçi tarandı' })
    expect(kart({ kimlik_tekrari: null }, 'kimlik-tekrari')).toMatchObject({ value: null })
    expect(kart({ kazanma_orani: { medyan_pct: 20.71, tedarikci: 88, min_payda: 10 } }, 'kazanma')).toMatchObject({ value: '%20,7', unit: 'medyan', context: '88 tedarikçi · en az 10 sonuçlu grup' })
    expect(kart({ kazanma_orani: { medyan_pct: null, tedarikci: 0, min_payda: 10 } }, 'kazanma')).toMatchObject({ value: null })
    expect(kart({ kazanma_orani: { medyan_pct: null, tedarikci: null, kapsam_disi: { neden: 'sütun kuralı' } } }, 'kazanma')).toMatchObject({ state: 'veri-yok', reason: 'sütun kuralı' })
    const k = tedarikciKartlari({ oz: parseTedarikciOzeti({ ozet: tb }), loading: false, tekKaynakEtkin: false, onTekKaynak: () => {}, lock: null })
    const pay = k.find((c) => c.id === 'ilk-n')
    expect(pay && pay.state !== 'veri-yok' && pay.state !== 'kilitli' ? pay.value : 'x').toBeNull()
  })

  it('teklif (T10B2): gerçekleşen tasarruf Özet ek bloğundan (TL + döviz ayrı); en ucuz seçilmedi = groups_overpaid_positive', () => {
    const temel = { total_groups: 10, groups_with_competition: 4, groups_overpaid_positive: 2, groups_no_order: 3, overpaid_by_currency: { TL: 1500, EUR: 20 }, basis: {} }
    const tas = (t: unknown) => teklifKartlari({ s: parseSummary({ ...temel, gerceklesen_tasarruf: t }), loading: false, farkEtkin: false, onFark: () => {}, lock: null }).find((c) => c.id === 'gerceklesen-tasarruf')
    expect(tas({ durum: 'hesaplandi', try: { currency: 'TL', tutar: 11278346.18, kalem: 1801, urun: 978 }, doviz: [{ currency: 'USD', tutar: 551350, kalem: 162 }] })).toMatchObject({
      unit: 'TL',
      context: expect.stringContaining('1.801 kalem'),
    })
    expect(tas({ durum: 'hesaplandi', try: { currency: 'TL', tutar: 11278346.18, kalem: 1801, urun: 978 }, doviz: [{ currency: 'USD', tutar: 551350, kalem: 162 }] })).toMatchObject({
      context: expect.stringContaining('USD'),
    })
    expect(tas({ durum: 'veri_yok', neden: 'en az 2 teklifli, siparişe bağlanan kalem yok', try: null, doviz: [] })).toMatchObject({ state: 'veri-yok', reason: 'en az 2 teklifli, siparişe bağlanan kalem yok' })
    expect(tas({ durum: 'hesaplandi', try: null, doviz: [{ currency: 'EUR', tutar: -10328, kalem: 145 }] })).toMatchObject({ unit: 'EUR' })
    const k = teklifKartlari({ s: parseSummary(temel), loading: false, farkEtkin: false, onFark: () => {}, lock: null })
    const f = k.find((c) => c.id === 'en-ucuz-secilmedi')
    // T12B: başlık birimi söyler — Bulgular'ın "En ucuz teklif seçilmedi"si KALEM sayar, bu kart GRUP
    expect(f?.label).toBe('En ucuz seçilmedi · grup')
    expect(f && f.state !== 'veri-yok' && f.state !== 'kilitli' ? [f.value, f.context] : null).toEqual(['2', '1.500 TL fark · +1 para birimi · para birimleri toplanmaz'])
    const b = k.find((c) => c.id === 'baglanamadi')
    expect(b).toMatchObject({ value: '3', unit: 'grup' })
    // süzmeyen kart süzer gibi görünmez (KAPI T10B2 madde 5): süzgeç yok → ikon yok, düğme değil
    expect(b && 'filter' in b ? b.filter : undefined).toBeUndefined()
    render(<KpiStrip cards={k} />)
    expect(screen.getByTestId('kpi-baglanamadi').querySelector('.dui-kpicard__filtericon')).toBeNull()
    expect(screen.getByTestId('kpi-baglanamadi').tagName).toBe('ARTICLE')
  })
})

describe('süzmeyen kart süzer gibi görünmez (KAPI T10B2 madde 5)', () => {
  it('Ürünler kritik kartları (pahalı, şüpheli) süzgeçsiz: ikon yok, düğme değil; kritik ton kalır', () => {
    const fiyat = { pahaliKalem: 5, pahaliEtkiTry: 1000, karsilastirilan: 10, supheKalem: 2, supheKurali: null, endeksPct: null, endeksUrun: null, endeksDegerler: [], endeksKurali: null, donem: null }
    const k = urunKartlari({ b: null, total: 3, aSinifi: 1, fiyat, loading: false, fiyatLoading: false })
    render(<KpiStrip cards={k} />)
    for (const id of ['son-alim-pahali', 'supheli']) {
      const kart = screen.getByTestId(`kpi-${id}`)
      expect(kart.tagName).toBe('ARTICLE')
      expect(kart.querySelector('.dui-kpicard__filtericon')).toBeNull()
      expect(kart).toHaveClass('dui-kpicard--kritik')
    }
  })
})

// ── Siparişler: kart tabloyu süzer + çip + sayaç tam küme (PUAN karar 6) ─────────────────────────────────────
const row = (id: number) => ({ id, order_no: `00${id}`, supplier_name: `T${id}`, approval_date: '2026-01-05', total_excl_tax: 100, currency: 'TL', item_count: 1 })
function handler(): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/analiz/ozet-ek': // Tur 94-C A5: termin yüklenmemiş → sunucu "kilitli" der
        return { status: 200, body: { teslim: { zamaninda: 'kilitli' }, acik_taahhut: {} } }
      case '/api/orders/': {
        const late = url.searchParams.get('gecikmis') === 'true'
        const inv = url.searchParams.get('faturasiz') === 'true'
        const total = late ? 2 : inv ? 1 : 3
        const data = (late ? [1, 2] : inv ? [3] : [1, 2, 3]).map(row).slice(0, Number(url.searchParams.get('page_size') ?? 50))
        const ozet =
          url.searchParams.get('ozet') === 'true'
            ? { siparis: total, kalem: total * 4, tedarikci: 2, tutar_try: late ? null : 2_500_000, kur_yok_kalem: 0, teslim_ok_kalem: 8, teslim_bilinen_kalem: 10, teslim_pay_pct: 80, donem: { ilk: '2026-01-05', son: '2026-03-01' }, aylik: [{ ay: '2026-01', tutar_try: 1 }, { ay: '2026-03', tutar_try: 2 }] }
            : undefined
        return { status: 200, body: { total, page: 1, page_size: 500, data, basis: { suzgecler: late ? { gecikmis: { tanim: 'tanım G', reference_date: '2026-03-01', threshold_days: 90 } } : {} }, ozet } }
      }
    }
    return undefined
  }
}

describe('Siparişler KPI şeridi', () => {
  it('Gecikmiş kartı tabloyu süzer, çip ekler; sayaç süzgeçli tam kümeyi anlatır; tekrar tıklama kaldırır', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler())
    renderApp('/siparisler')
    await screen.findByRole('grid', { name: 'Sipariş listesi' })
    await waitFor(() => expect(screen.getByTestId('kpi-harcama')).toHaveTextContent('2,5Mn TL'))
    expect(screen.getByTestId('kpi-siparis')).toHaveTextContent('3sipariş')
    expect(screen.getByTestId('kpi-tam-teslim')).toHaveTextContent('%80,0kalem')
    expect(screen.getByTestId('kpi-zamaninda')).toHaveAttribute('data-state', 'kilitli')
    expect(calls.some((c) => c.path === '/api/orders/' && c.search.includes('ozet=true') && c.search.includes('gecikmis=true'))).toBe(true)
    // T10B2: süzgeçsiz hâlde "Etkin süzgeç" satırı yok; kart çipi bulgu satırında DEĞİL
    expect(screen.queryByText('Etkin süzgeç')).toBeNull()
    expect(screen.queryByTestId('kart-suzgec-cipi')).toBeNull()
    // Tur 47-F: Gecikmiş kartı artık Açık siparişler'e gider — kart süzgeci Faturası gelmemiş ile sınanır
    await user.click(screen.getByTestId('kpi-faturasiz'))
    await waitFor(() => expect(loc()).toContain('sekme=faturasiz'))
    const satir = (await screen.findByText('Etkin süzgeç')).closest('.dui-filterbar') as HTMLElement
    expect(within(satir).getByRole('button', { name: 'Durum süzgecini kaldır' })).toBeInTheDocument()
    expect(satir).toHaveTextContent('Faturası gelmemiş')
    expect(screen.getByRole('button', { name: 'Süzgeç · 1 etkin' })).toBeInTheDocument() // rozet kart süzgecini sayar
    expect(screen.queryByTestId('kart-suzgec-cipi')).toBeNull()
    expect(screen.getByTestId('kpi-faturasiz')).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() => expect(screen.getByText(/1 \/ 1 sipariş yüklendi/)).toBeInTheDocument())
    await user.click(screen.getByTestId('kpi-faturasiz'))
    await waitFor(() => expect(loc()).not.toContain('sekme=faturasiz'))
    expect(screen.queryByText('Etkin süzgeç')).toBeNull()
  })

  it('Temizle kart süzgecini de firma/yıl süzgeciyle birlikte kaldırır', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/siparisler?sekme=faturasiz&yil=2026')
    await screen.findByRole('grid', { name: 'Sipariş listesi' })
    expect(await screen.findByRole('button', { name: 'Süzgeç · 2 etkin' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Temizle' }))
    await waitFor(() => expect(loc()).not.toContain('sekme='))
    expect(loc()).not.toContain('yil=')
  })

  it('sayfa başına tek h1 (ekran okuyucu başlığı liste sayfası yuvasından)', async () => {
    mockServer(handler())
    renderApp('/siparisler')
    await screen.findByRole('grid', { name: 'Sipariş listesi' })
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    expect(screen.getByRole('heading', { level: 1, name: 'Siparişler' })).toBeInTheDocument()
  })

  it('çipteki kaldır düğmesi süzgeci kaldırır', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/siparisler?sekme=faturasiz')
    await screen.findByRole('grid', { name: 'Sipariş listesi' })
    expect(await screen.findByText('Faturası gelmemiş', { selector: '.dui-dchip__value' })).toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'Durum süzgecini kaldır' }))
    await waitFor(() => expect(loc()).not.toContain('sekme=faturasiz'))
  })
})
