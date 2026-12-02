import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { formatF, kosulMetni, parseF, readSuzgecler, secimCumlesi, writeSuzgecler, yazSuzgecler } from '../shell/suzgec'
import { parseMe } from '../auth/session'
import { DismissChip, FacetValuePicker } from '../ui'

/**
 * Tur 46-B — Mesaj 34 Süzgeç v2 arayüzü (BITTI kararları 1–14; SOZLESME Tur 46). Sunucu yanıtları SAHTE: alan
 * listesi `tur` taşır (Ajan A sözleşmesi), /me `satinalmaci_adlari` + `kisi_izni` taşır.
 */
const loc = () => screen.getByTestId('location').textContent ?? ''
const fler = (search: string) => new URLSearchParams(search).getAll('f')
const adresF = () => fler(loc().split('?')[1] ?? '')

const TUTAR = 'tutar~arasinda:10000|50000'
const HARIC = 'evrak_tipi~nin:PO001'
const BENIM = 'satinalmaci:EKAYA|E.KAYA'

function alanlar(kisi: boolean) {
  return {
    fields: [
      { field: 'evrak_tipi', label: 'Sipariş tipi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 2241, total: 2241, pct: 100, distinct_values: 3, tur: 'liste' },
      ...(kisi ? [{ field: 'satinalmaci', label: 'Satınalmacı', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 2145, total: 2241, pct: 95.7, distinct_values: 4, tur: 'liste' }] : []),
      { field: 'para_birimi', label: 'Para birimi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 2241, total: 2241, pct: 100, distinct_values: 3, tur: 'liste' },
      { field: 'tutar', label: 'Tutar, TL', group: 'taninan', level: 'kalem', unit: 'kalem', filled: 9800, total: 9870, pct: 99.3, distinct_values: 5000, tur: 'para' },
      { field: 'teklif_no', label: 'Teklif no', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 900, total: 2241, pct: 40, distinct_values: 412, tur: 'metin' },
      { field: 'donem_tarihi', label: 'Dönem tarihi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 2241, total: 2241, pct: 100, distinct_values: 90, tur: 'tarih' },
    ],
    hidden_empty: [],
  }
}
const DEGERLER = {
  field: 'evrak_tipi', label: 'Sipariş tipi', level: 'siparis', unit: 'sipariş', total: 2241,
  values: [
    { value: 'PO001', label: 'PO001', count: 1902, share: 0.85 },
    { value: 'PO006', label: 'PO006', count: 211, share: 0.09 },
    { value: 'PO003', label: 'PO003', count: 128, share: 0.06 },
  ],
  empty: { count: 0, share: 0 }, distinct_values: 3, truncated: false, dominant: null,
}
const SATINALMACILAR = {
  field: 'satinalmaci', label: 'Satınalmacı', level: 'siparis', unit: 'sipariş', total: 2241,
  values: [
    { value: 'EKAYA', label: 'EKAYA', count: 318, share: 0.14 },
    { value: 'SOZISIK', label: 'SOZISIK', count: 244, share: 0.11 },
  ],
  empty: { count: 96, share: 0.04 }, distinct_values: 2, truncated: false, dominant: null,
}

function say(f: string[]): number {
  const k = f.join('&')
  if (f.includes('para_birimi:GBP')) return 0
  if (k === TUTAR) return 1163
  if (k === `${TUTAR}&${HARIC}`) return 176
  if (k === BENIM) return 318
  if (k === `${BENIM}&${HARIC}`) return 120 // Tur 90-A: Benim sayısı diğer çiplerle
  if (k === HARIC) return 339
  if (k === 'satinalmaci:SOZISIK') return 244
  return f.length ? 1000 : 2241
}

function handler(me: Record<string, unknown>, ek?: (url: URL) => ReturnType<Handler>): Handler {
  const kisi = me.kisi_izni === true
  return (url, init) => {
    const e = ek?.(url)
    if (e) return e
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: me }
      case '/api/filters/fields':
        return { status: 200, body: alanlar(kisi) }
      case '/api/filters/values':
        return { status: 200, body: url.searchParams.get('field') === 'satinalmaci' ? SATINALMACILAR : DEGERLER }
      case '/api/filters/count': {
        const f = url.searchParams.getAll('f')
        const n = say(f)
        return {
          status: 200,
          body: {
            orders: n, base_orders: 2241,
            filters: f.map((x) => ({ field: x.split(/[~:]/)[0], label: x.startsWith('para') ? 'Para birimi' : x.startsWith('evrak') ? 'Sipariş tipi' : x.startsWith('tutar') ? 'Tutar, TL' : 'Satınalmacı', values: [], value_labels: [], empty: false, text: '', level: x.startsWith('tutar') ? 'kalem' : 'siparis' })),
            without: n === 0 ? [{ kind: 'alan', field: 'para_birimi', label: 'Para birimi', orders: 318 }] : [],
            // Tur 46-D: huni tek istekten (`?adim=1` → çip sırasıyla kümülatif)
            ...(url.searchParams.get('adim') === 'true' ? { adimlar: f.map((x, i) => ({ field: x.split(/[~:]/)[0], orders: say(f.slice(0, i + 1)) })) } : {}),
          },
        }
      }
      case '/api/analytics/monthly-trend':
        return { status: 200, body: [] }
      case '/api/views':
        return { status: 200, body: [] }
    }
    return happyHandler(url, init)
  }
}

const ELIF = { ...ADMIN, username: 'elif', kisi_izni: true, satinalmaci_adlari: ['EKAYA', 'E.KAYA'] }

afterEach(() => vi.unstubAllGlobals())

describe('suzgec.ts — koşullu süzgeç tam çip (karar 3)', () => {
  it('ayrıştırır, adres sırasını korur, koşulluyu birleştirmez; yazım düz', () => {
    expect(parseF(TUTAR)).toEqual({ alan: 'tutar', degerler: ['10000', '50000'], bos: false, op: 'arasinda' })
    expect(parseF('evrak_tipi~nin:PO001|')).toEqual({ alan: 'evrak_tipi', degerler: ['PO001'], bos: true, op: 'nin' })
    expect(parseF('evrak_tipi~in:PO001')).toEqual({ alan: 'evrak_tipi', degerler: ['PO001'], bos: false })   // ≡ klasik
    expect(parseF('donem_tarihi~bu_ceyrek:')).toEqual({ alan: 'donem_tarihi', degerler: [], bos: false, op: 'bu_ceyrek' })
    expect(parseF('tutar~yok:1')).toBeNull()
    expect(parseF('tutar~arasinda:10000|')).toBeNull()
    for (const raw of [TUTAR, HARIC, 'evrak_tipi~nin:PO001|', 'teklif_no~icerir:tk', 'tutar~gt:50000', 'talep_no~bos:']) expect(formatF(parseF(raw)!)).toBe(raw)
    const r = readSuzgecler(['tutar~ge:10', 'evrak_tipi:A', 'tutar~le:50', 'evrak_tipi:B', 'tutar~ge:10'])
    expect(r.secimler.map(formatF)).toEqual(['tutar~ge:10', 'evrak_tipi:A|B', 'tutar~le:50'])
    // çubuk tam yazar (koşullu kaldırılabilir); eski çağıran koşulluyu düşürmez ve İKİ KEZ yazmaz
    const sp = new URLSearchParams(`f=${TUTAR}&f=evrak_tipi:A`)
    expect(yazSuzgecler(sp, []).getAll('f')).toEqual([])
    expect(writeSuzgecler(sp, readSuzgecler(sp.getAll('f')).secimler).getAll('f')).toEqual([TUTAR, 'evrak_tipi:A'])
  })

  it('özet metni sunucunun alan_suzgec_ozeti ile aynı Türkçe', () => {
    expect(kosulMetni(parseF(TUTAR)!, 'para')).toBe('10.000–50.000 TL')
    expect(kosulMetni(parseF('tutar~gt:50000')!, 'para')).toBe('> 50.000 TL')
    expect(kosulMetni(parseF(HARIC)!)).toBe('PO001 hariç')
    expect(kosulMetni(parseF('urun~icerir:demir')!, 'metin')).toBe('içerir “demir”')
    expect(kosulMetni(parseF('donem_tarihi~arasinda:2026-07-01|2026-09-30')!, 'tarih')).toBe('01.07.2026–30.09.2026')
    expect(kosulMetni(parseF('donem_tarihi~bu_ay:')!, 'tarih')).toBe('bu ay')
    expect(secimCumlesi('Tutar', parseF(TUTAR)!, 'para')).toBe('Tutar: 10.000–50.000 TL')
    expect(secimCumlesi('Sipariş tipi', parseF('evrak_tipi:PO002|')!)).toBe('Sipariş tipi = PO002 veya (boş)')
  })

  it('/me: kişi izni yalnız açıkça true; ad listesi tekrarsız, boş = tanımsız', () => {
    expect(parseMe({ ...ADMIN }).kisiIzni).toBe(false)
    expect(parseMe({ ...ADMIN, kisi_izni: 'evet' }).kisiIzni).toBe(false)
    expect(parseMe({ ...ADMIN, kisi_izni: true, satinalmaci_adlari: ['EKAYA', 'EKAYA', '', 3] }).satinalmaciAdlari).toEqual(['EKAYA'])
    expect(parseMe({ ...ADMIN, satinalmaci_adlari: null }).satinalmaciAdlari).toEqual([])
  })
})

describe('panel: alan · koşul · değer', () => {
  it('Tutar "arasında" ile açılır; "10.000" API ve adrese DÜZ gider (karar 6)', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler(ADMIN))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    const panel = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    expect(within(panel).getByText('Kalem · herhangi bir kalemi uyan')).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: /Tutar, TL/ }))
    const d = await screen.findByRole('dialog', { name: 'Tutar, TL' })
    expect(within(d).getByRole('radio', { name: 'arasında' })).toBeChecked()
    expect(within(d).getByRole('radio', { name: '≥' })).toBeInTheDocument()
    await user.type(within(d).getByRole('textbox', { name: 'Alt sınır' }), '10.000')
    await user.type(within(d).getByRole('textbox', { name: 'Üst sınır' }), '50.000')
    await user.click(await within(d).findByRole('button', { name: 'Uygula · 1.163 sipariş' }))
    await waitFor(() => expect(adresF()).toEqual([TUTAR]))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/analytics/kpis' && fler(c.search).includes(TUTAR))).toBe(true))
    expect(calls.some((c) => fler(c.search).some((x) => x.includes('10.000')))).toBe(false)
  })

  it('liste "şunlar hariç" → `~nin`; (boş) dışarıda kalmaz, kural yazılı; (boş) işaretlenince o da çıkar (karar 5)', async () => {
    const user = userEvent.setup()
    mockServer(handler(ADMIN))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    await user.click(within(await screen.findByRole('dialog', { name: /Süzgeç ekle/ })).getByRole('button', { name: /Sipariş tipi/ }))
    const d = await screen.findByRole('dialog', { name: 'Sipariş tipi' })
    await user.click(within(d).getByRole('radio', { name: 'şunlar hariç' }))
    expect(within(d).getByTestId('haric-kurali').textContent).toContain('(boş) dahil')
    expect(within(d).getByText('bu dönemde boş yok')).toBeInTheDocument()
    await user.click(await within(d).findByRole('checkbox', { name: /PO001/ }))
    await user.click(await within(d).findByRole('button', { name: 'Uygula · 339 sipariş' }))
    await waitFor(() => expect(adresF()).toEqual([HARIC]))
    // çipten yeniden aç → (boş) da işaretle
    await user.click(await screen.findByRole('button', { name: 'Sipariş tipi: PO001 hariç' }))
    const d2 = await screen.findByRole('dialog', { name: 'Sipariş tipi' })
    expect(within(d2).getByRole('radio', { name: 'şunlar hariç' })).toBeChecked()
    await user.click(within(d2).getByRole('checkbox', { name: /\(boş\)/ }))
    await user.click(within(d2).getByRole('button', { name: /^Uygula/ }))
    await waitFor(() => expect(adresF()).toEqual(['evrak_tipi~nin:PO001|']))
  })
})

describe('çipler: sayı, huni, kalem rozeti, kapsam satırı', () => {
  it('çipte o çipe kadar kalan sayı ("2.241 → 1.163 → 176"), kalem rozeti, kapsam cümlesi (karar 1, 2, 4)', async () => {
    const user = userEvent.setup()
    mockServer(handler(ADMIN))
    renderApp(`/ozet?f=${encodeURIComponent(TUTAR)}&f=${encodeURIComponent(HARIC)}`)
    const bar = await screen.findByRole('group', { name: 'Genel filtre' })
    expect(within(bar).getByText('tüm panel')).toBeInTheDocument()
    await waitFor(() => expect(within(bar).getAllByTestId('cip-sayisi').map((e) => e.textContent)).toEqual(['1.163', '176']))
    const tutar = within(bar).getByRole('button', { name: 'Tutar, TL: 10.000–50.000 TL' })
    expect(within(tutar).getByText('kalem')).toBeInTheDocument()
    expect(within(within(bar).getByRole('button', { name: 'Sipariş tipi: PO001 hariç' })).queryByText('kalem')).toBeNull()
    // Tur 48-K: ayrı kapsam satırı YOK; kalem düzeyi şeritte görünmediği için kapsam cümlesi şeridin (i)'sinde
    expect(screen.queryByTestId('kapsam-satiri')).toBeNull()
    await user.click(within(bar).getByRole('button', { name: 'Etkin süzgeç: kapsam notu' }))
    const ki = await screen.findByTestId('suzgec-kapsam-bilgi')
    await waitFor(() => expect(ki.textContent).toContain('Tutar, TL: 10.000–50.000 TL · Sipariş tipi: PO001 hariç'))
    expect(ki.textContent).toContain('Kalem düzeyi: eşleşen kalemler')
    // panel altında aynı huni
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    const panel = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    await waitFor(() => expect(panel.textContent).toContain('2.241 → Tutar, TL 1.163 → PO001 hariç 176 sipariş'))
  })

  it('sayım başarısız: çipler kalır, sayı "—", "sayılar alınamadı" + Tekrar dene (durum: hata)', async () => {
    const user = userEvent.setup()
    let bozuk = true
    const { calls } = mockServer(handler(ADMIN, (url) => (url.pathname === '/api/filters/count' && bozuk ? { status: 500, body: { detail: 'x' } } : undefined)))
    renderApp(`/ozet?f=${encodeURIComponent(TUTAR)}`)
    const bar = await screen.findByRole('group', { name: 'Genel filtre' })
    await waitFor(() => expect(within(bar).getByText('sayılar alınamadı')).toBeInTheDocument())
    expect(within(bar).getByTestId('cip-sayisi').textContent).toBe('—')
    bozuk = false
    const once = calls.filter((c) => c.path === '/api/filters/count').length
    await user.click(within(bar).getByRole('button', { name: 'Tekrar dene' }))
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/filters/count').length).toBeGreaterThan(once))
    await waitFor(() => expect(within(bar).getByTestId('cip-sayisi').textContent).toBe('1.163'))
  })

  it('hesaplanıyor: sayı yerine dönen simge, eski sayı yok', () => {
    render(<DismissChip label="Tutar" value="10–50 bin TL" count={null} onRemove={() => {}} badge="kalem" />)
    expect(screen.getByTestId('cip-sayisi').textContent).toBe('sayılıyor')
  })

  it('boş sonuç: boşaltan çip yazılır, tek dokunuşla kaldırılır (durum: boş)', async () => {
    const user = userEvent.setup()
    mockServer(handler(ADMIN))
    renderApp(`/ozet?f=${encodeURIComponent('evrak_tipi:PO001')}&f=para_birimi:GBP`)
    expect((await screen.findByTestId('bosaltan-cip')).textContent).toContain('Boşaltan çip: Para birimi. Diğer çiplerle 318 sipariş var.')
    await user.click(screen.getByRole('button', { name: /Para birimi süzgecini kaldır · 318 sipariş/ }))
    await waitFor(() => expect(adresF()).toEqual(['evrak_tipi:PO001']))
  })

  it('uygulanamaz çip: Teklifler kalem Tutar — kesikli/üstü çizili, "—", tek satır + çipsiz sayı; API’ye gitmez (karar 13)', async () => {
    const { calls } = mockServer(handler(ADMIN))
    renderApp(`/teklifler?f=${encodeURIComponent(TUTAR)}&f=${encodeURIComponent(HARIC)}`)
    const bar = await screen.findByRole('group', { name: 'Genel filtre' })
    const tutar = (await within(bar).findByRole('button', { name: 'Tutar, TL: 10.000–50.000 TL' })).closest('.dui-dchip') as HTMLElement
    expect(tutar.className).toContain('dui-dchip--na')
    expect(within(tutar).getByTestId('cip-sayisi').textContent).toBe('—')
    await waitFor(() => expect(screen.getByTestId('uygulanamaz-satiri').textContent).toContain('Bu sayfa Tutar, TL çipini uygulayamaz; sayılar bu çip olmadan: 339 sipariş'))
    // Tur 48-K: uygulanamayan çip şeridin (i)'sinde de; Teklifler'de Özet kısayolu yok
    await userEvent.setup().click(within(bar).getByRole('button', { name: 'Etkin süzgeç: kapsam notu' }))
    expect((await screen.findByTestId('suzgec-kapsam-bilgi')).textContent).toContain('Bu sayfa Tutar, TL çipini uygulayamaz')
    expect(within(bar).queryByRole('button', { name: /Benim verilerim|gözüyle/ })).toBeNull()
    expect(calls.filter((c) => c.path !== '/api/filters/fields').some((c) => fler(c.search).includes(TUTAR))).toBe(false)
  })
})

describe('Benim verilerim (karar 8–10, 14)', () => {
  it('Özet süzgeç şeridinden 1 dokunuş: sıradan çip f=satinalmaci:a|b + bant (kişi, "EKAYA +1", sayı); Kapat kaldırır', async () => {
    const user = userEvent.setup()
    mockServer(handler(ELIF))
    renderApp('/ozet?yil=2026')
    await screen.findByTestId('kpi-list')
    const serit = await screen.findByRole('group', { name: 'Genel filtre' })
    expect(screen.queryByTestId('kapsam-satiri')).toBeNull()
    expect(screen.queryByTestId('kisi-bandi')).toBeNull()
    await user.click(await within(serit).findByRole('button', { name: 'Benim verilerim · 318 sipariş' }))
    await waitFor(() => expect(adresF()).toEqual([BENIM]))
    expect(loc()).toContain('yil=2026')
    const bant = await screen.findByTestId('kisi-bandi')
    expect(bant.textContent).toContain('elif olarak satınalmacı')
    expect(bant.textContent).toContain('EKAYA +1')
    await waitFor(() => expect(bant.textContent).toContain('318 sipariş'))
    const bar = screen.getByRole('group', { name: 'Genel filtre' })
    expect(within(bar).getByRole('button', { name: 'Benim verilerim: EKAYA +1' })).toBeInTheDocument()
    // açıkken kısayol düğmesi çekilir (çip + bant söylüyor); kapsam satırı yok
    await waitFor(() => expect(within(bar).queryByRole('button', { name: /^Benim verilerim ·/ })).toBeNull())
    expect(screen.queryByTestId('kapsam-satiri')).toBeNull()
    await user.click(within(bant).getByRole('button', { name: 'Benim verilerim: Kapat' }))
    await waitFor(() => expect(adresF()).toEqual([]))
    expect(screen.queryByTestId('kisi-bandi')).toBeNull()
  })

  it('profil menüsünde anahtar ve salt okunur ad; panelin üstünde kısayol', async () => {
    const user = userEvent.setup()
    mockServer(handler(ELIF))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ }))
    const anahtar = await screen.findByTestId('benim-anahtari')
    expect(anahtar.textContent).toContain('Satınalmacı adım: EKAYA +1')
    expect(within(anahtar).getByRole('switch', { name: /Benim verilerim · 318 sipariş/ })).toHaveAttribute('aria-checked', 'false')
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ }))
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    const panel = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    await user.click(await within(panel).findByRole('switch', { name: /Benim verilerim/ }))
    await waitFor(() => expect(adresF()).toEqual([BENIM]))
  })

  it('kişi izni + ad yoksa kısayol, anahtar, bant ve Satınalmacı alanı YOK (yetki yok = alan yok)', async () => {
    const user = userEvent.setup()
    mockServer(handler({ ...ADMIN, kisi_izni: false, satinalmaci_adlari: [] }))
    renderApp('/ozet')
    await screen.findByRole('button', { name: /^Süzgeç/ })
    expect(screen.queryByTestId('kisi-bandi')).toBeNull()
    expect(screen.queryByTestId('benim-anahtari')).toBeNull()
    expect(screen.queryByRole('button', { name: /Benim verilerim/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Bir satınalmacının gözüyle/ })).toBeNull()
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    const panel = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    await within(panel).findByRole('button', { name: /Sipariş tipi/ })
    expect(within(panel).queryByRole('button', { name: /Satınalmacı/ })).toBeNull()
    expect(within(panel).queryByRole('switch')).toBeNull()
  })

  // Tur 47-L (KAPI kararı): kendi adıyla süzme kişi izni İSTEMEZ — ad tanımlıysa Benim anahtarı izinsizde de var;
  // Satınalmacı alanını serbest seçme ve "gözüyle" (başka ad) yine kişi izniyle
  it('kişi izni yok + kendi adı var: Benim anahtarı VAR, Satınalmacı alanı ve gözüyle YOK', async () => {
    const user = userEvent.setup()
    mockServer(handler({ ...ADMIN, kisi_izni: false, satinalmaci_adlari: ['EKAYA', 'E.KAYA'] }))
    renderApp('/ozet')
    await screen.findByRole('button', { name: /^Süzgeç/ })
    expect(screen.queryByRole('button', { name: /Bir satınalmacının gözüyle/ })).toBeNull()
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    const panel = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    await within(panel).findByRole('button', { name: /Sipariş tipi/ })
    expect(within(panel).queryByRole('button', { name: /^Satınalmacı/ })).toBeNull()
    await user.click(within(panel).getByRole('switch', { name: /Benim verilerim/ }))
    await waitFor(() => expect(adresF()).toEqual([BENIM]))
  })

  it('ad tanımsız: ölü düğme yok, neden yazılır', async () => {
    const user = userEvent.setup()
    mockServer(handler({ ...ADMIN, kisi_izni: true, satinalmaci_adlari: [] }))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    const t = await screen.findByTestId('benim-tanimsiz')
    expect(t.getAttribute('title')).toBe('Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin')
    expect(screen.queryByRole('button', { name: /^Benim verilerim/ })).toBeNull()
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ }))
    expect((await screen.findByTestId('benim-anahtari')).textContent).toContain('Satınalmacı adım: tanımsız')
    expect(screen.getByTestId('benim-anahtari').textContent).toContain('Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin')
    expect(within(screen.getByTestId('benim-anahtari')).queryByRole('switch')).toBeNull()
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ }))
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    expect((await screen.findByRole('dialog', { name: /Süzgeç ekle/ })).textContent).toContain('Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin')
  })

  it('yönetici "Bir satınalmacının gözüyle": yalnız Satınalmacı çipi, bant YOK', async () => {
    const user = userEvent.setup()
    mockServer(handler(ELIF))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    await user.click(await screen.findByRole('button', { name: 'Bir satınalmacının gözüyle' }))
    const d = await screen.findByRole('dialog', { name: 'Bir satınalmacının gözüyle' })
    await user.click(await within(d).findByRole('radio', { name: /SOZISIK/ }))
    await waitFor(() => expect(adresF()).toEqual(['satinalmaci:SOZISIK']))
    expect(await screen.findByRole('button', { name: 'Satınalmacı: SOZISIK' })).toBeInTheDocument()
    expect(screen.queryByTestId('kisi-bandi')).toBeNull()
  })
})

describe('telefon 390 (karar 7)', () => {
  it('liste değerinin yanında "hariç" düğmesi (≥44 px sınıfı) → `~nin`, koşulu değiştirmeden', async () => {
    const tel = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: tel.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
    const user = userEvent.setup()
    mockServer(handler(ADMIN))
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /^Süzgeç/ }))
    await user.click(within(await screen.findByRole('dialog', { name: /Süzgeç ekle/ })).getByRole('button', { name: /Sipariş tipi/ }))
    const d = await screen.findByRole('dialog', { name: 'Sipariş tipi' })
    expect(within(d).getByTestId('haric-kurali')).toBeInTheDocument()       // kural telefonda da yazılı
    const haric = await within(d).findByRole('button', { name: 'PO001 hariç' })
    expect(haric.className).toBe('dui-facet__ex')
    expect(within(d).getByRole('radio', { name: 'şunlardan biri' })).toBeChecked()
    await user.click(haric)
    expect(haric.getAttribute('aria-pressed')).toBe('true')
    await user.click(await within(d).findByRole('button', { name: 'Uygula · 339 sipariş' }))
    await waitFor(() => expect(adresF()).toEqual([HARIC]))
  })
})

// Tur 48-K (karar 2026-10-12): süzgeç çubuğunun altındaki ayrı "Kapsam … / Benim verilerim / gözüyle" satırı kalktı;
// kısayollar şeritte çiplerin sağında, sayımın solunda. Yetki koşulları DEĞİŞMEDİ (yukarıdaki izin testleri).
describe('Tur 48-K — kapsam satırı yok, kısayollar süzgeç şeridinde', () => {
  it('süzgeçsiz Özet: şerit yalnız kısayollar için açılır ("Etkin süzgeç" etiketi ve boş metin yok)', async () => {
    mockServer(handler(ELIF))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    const serit = await screen.findByRole('group', { name: 'Genel filtre' })
    expect(await within(serit).findByRole('button', { name: 'Benim verilerim · 318 sipariş' })).toBeInTheDocument()
    expect(within(serit).getByRole('button', { name: 'Bir satınalmacının gözüyle' })).toBeInTheDocument()
    expect(within(serit).queryByText('Etkin süzgeç')).toBeNull()
    expect(within(serit).queryByRole('button', { name: 'Temizle' })).toBeNull()
    expect(within(serit).queryByRole('button', { name: 'Etkin süzgeç: kapsam notu' })).toBeNull()
    expect(screen.queryByTestId('kapsam-satiri')).toBeNull()
  })

  it('sıra: çipler → kısayollar → sayım; kalem/uygulanamaz yokken (i) yok', async () => {
    mockServer(handler(ELIF))
    renderApp(`/ozet?f=${encodeURIComponent(HARIC)}`)
    const serit = await screen.findByRole('group', { name: 'Genel filtre' })
    const cip = await within(serit).findByRole('button', { name: 'Sipariş tipi: PO001 hariç' })
    const benim = await within(serit).findByRole('button', { name: 'Benim verilerim · 120 sipariş' })
    const goz = within(serit).getByRole('button', { name: 'Bir satınalmacının gözüyle' })
    const sayim = await within(serit).findByText('339 / 2.241 sipariş')
    const once = (a: Node, b: Node) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0
    expect(once(cip, benim)).toBe(true)
    expect(once(benim, goz)).toBe(true)
    expect(once(goz, sayim)).toBe(true)
    expect(within(serit).queryByRole('button', { name: 'Etkin süzgeç: kapsam notu' })).toBeNull()
    expect(screen.queryByTestId('kapsam-satiri')).toBeNull()
  })

  it('Özet dışı ekranda kısayol yok; süzgeçsizse şerit de yok', async () => {
    mockServer(handler(ELIF))
    renderApp('/teklifler')
    await screen.findByRole('button', { name: /^Süzgeç/ })
    await new Promise((r) => setTimeout(r, 30))
    expect(screen.queryByRole('button', { name: /^Benim verilerim ·/ })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Bir satınalmacının gözüyle' })).toBeNull()
    expect(screen.queryByTestId('kapsam-satiri')).toBeNull()
  })

  it('telefon 390: kısayollar ikon + kısa etiket ("Benim", "Gözüyle"), tam ad erişilebilir adda; gözüyle paneli açılır', async () => {
    const tel = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: tel.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
    const user = userEvent.setup()
    mockServer(handler(ELIF))
    renderApp('/ozet')
    const serit = await screen.findByRole('group', { name: 'Genel filtre' })
    const benim = await within(serit).findByRole('button', { name: /^Benim verilerim/ })
    expect(benim.textContent).toBe('Benim')
    const goz = within(serit).getByRole('button', { name: 'Bir satınalmacının gözüyle' })
    expect(goz.textContent).toBe('Gözüyle')
    await user.click(goz)
    const d = await screen.findByRole('dialog', { name: 'Bir satınalmacının gözüyle' })
    // panel şeridin kırpan kabının (overflow: hidden) dışına çizilir
    expect(serit.contains(d)).toBe(false)
    await user.click(await within(d).findByRole('radio', { name: /SOZISIK/ }))
    await waitFor(() => expect(adresF()).toEqual(['satinalmaci:SOZISIK']))
  })

  it('telefon 390: ad tanımsız uyarısı kısa ("Benim: tanımsız"), nedeni ipucunda', async () => {
    const tel = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: tel.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
    mockServer(handler({ ...ADMIN, kisi_izni: true, satinalmaci_adlari: [] }))
    renderApp('/ozet')
    const serit = await screen.findByRole('group', { name: 'Genel filtre' })
    const t = await within(serit).findByTestId('benim-tanimsiz')
    expect(t.textContent).toBe('Benim: tanımsız')
    expect(t.getAttribute('title')).toBe('Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin')
  })
})

describe('çok değer: arama, eşleşme sayısı, seçilenler üstte', () => {
  it('arama "N eşleşme" yazar; seçili değer listenin başında', async () => {
    const user = userEvent.setup()
    const values = Array.from({ length: 20 }, (_, i) => ({ key: `k${i}`, label: i === 15 ? 'Orta Anadolu Lojistik' : `Anadolu ${i}`, count: 20 - i, share: 0.01 }))
    render(
      <FacetValuePicker values={values} empty={{ label: '(boş)', count: 0, share: 0 }} selected={new Set(['k15'])} emptySelected={false} onToggle={() => {}} onToggleEmpty={() => {}} />,
    )
    expect(screen.getAllByRole('checkbox')[0]).toBeChecked()
    await user.type(screen.getByRole('searchbox', { name: 'Değer ara' }), 'anadolu 1')
    expect(screen.getByText('10 eşleşme')).toBeInTheDocument()
  })
})
