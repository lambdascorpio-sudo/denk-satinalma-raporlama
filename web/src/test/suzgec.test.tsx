import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler, bilgiMetni } from './harness'
import { buildUrl } from '../api/client'
import { BOSLUK, boslukKirp, degerKacir, degerleriAyir, formatF, kosulluMu, parseF, readSuzgecler, secimMetni, writeSuzgecler } from '../shell/suzgec'
import { cipMetni, parseValues } from '../shell/SuzgecCubugu'
import { durumAdresi, durumAnahtari, ekranVeSekme } from '../shell/Gorunumler'

const loc = () => screen.getByTestId('location').textContent ?? ''
const fler = (search: string) => new URLSearchParams(search).getAll('f')

const FIELDS = {
  fields: [
    { field: 'evrak_tipi', label: 'Evrak tipi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 2241, total: 2241, pct: 100, distinct_values: 2 },
    { field: 'odeme_yontemi', label: 'Ödeme yöntemi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 2150, total: 2241, pct: 95.9, distinct_values: 5 },
    { field: 'alan:teslim_yeri', label: 'TESLIM_YERI', group: 'serbest', level: 'kalem', unit: 'kalem', filled: 71, total: 100, pct: 71, distinct_values: 38 },
  ],
  hidden_empty: [{ field: 'talep_eden', label: 'Talep eden' }, { field: 'firma_kodu', label: 'Firma kodu' }],
}
const VALUES = {
  field: 'evrak_tipi', label: 'Evrak tipi', level: 'siparis', unit: 'sipariş', total: 2241,
  values: [
    { value: 'PO001', label: 'PO001', count: 2239, share: 0.9991 },
    { value: 'PO002', label: 'PO002', count: 2, share: 0.0009 },
  ],
  empty: { count: 0, share: 0 }, distinct_values: 2, truncated: false,
  dominant: { value: 'PO001', label: 'PO001', share: 0.9991 }, dominant_threshold: 0.9,
}

function sayim(url: URL) {
  const f = url.searchParams.getAll('f')
  const n = f.length === 0 ? 2241 : f.some((x) => x.startsWith('firma_kodu')) ? 0 : f.includes('evrak_tipi:PO002') ? 2 : 2239
  return {
    orders: n,
    base_orders: 2241,
    filters: f.map((x) => ({ field: x.split(':')[0], label: x.startsWith('evrak') ? 'Evrak tipi' : 'Firma kodu', values: [x.split(':')[1]], value_labels: [x.split(':')[1]], empty: false, text: '' })),
    without: n === 0 ? [{ kind: 'alan', field: 'evrak_tipi', label: 'Evrak tipi', orders: 612 }, { kind: 'alan', field: 'firma_kodu', label: 'Firma kodu', orders: 2 }] : [],
  }
}

const handler: Handler = (url, init) => {
  switch (url.pathname) {
    case '/api/filters/fields':
      return { status: 200, body: FIELDS }
    case '/api/filters/values':
      return { status: 200, body: VALUES }
    case '/api/filters/count':
      return { status: 200, body: sayim(url) }
    case '/api/analytics/monthly-trend':
      return { status: 200, body: [] }
    case '/api/views':
      if (init.method === 'POST') return { status: 200, body: { id: 9, name: 'Yurtdışı', screen: 'ozet', state: {}, shared: false, owner: 'admin', mine: true } }
      return {
        status: 200,
        body: [
          { id: 7, name: 'Yurtdışı alımlar 2026', screen: 'ozet', state: { firma: null, yil: 2026, f: ['evrak_tipi:PO002'], sekme: null }, shared: false, owner: 'admin', mine: true },
          { id: 8, name: 'Yönetim · aylık', screen: 'ozet', state: { firma: 3, yil: null, f: [], sekme: null }, shared: true, owner: 'murat', mine: false, dropped: 1, warnings: ['Yetkiniz dışındaki ya da bulunamayan 1 süzgeç uygulanmadı'] },
        ],
      }
  }
  return happyHandler(url, init)
}

describe('süzgeç biçimi (sunucu app/filters.py ile birebir)', () => {
  it('ayrıştırır, kaçışı çözer, boş kovayı ayırır', () => {
    expect(parseF('evrak_tipi:PO001|PO002')).toEqual({ alan: 'evrak_tipi', degerler: ['PO001', 'PO002'], bos: false })
    expect(parseF('evrak_tipi:PO002|')).toEqual({ alan: 'evrak_tipi', degerler: ['PO002'], bos: true })
    expect(parseF('alan:teslim_yeri:Depo 1')).toEqual({ alan: 'alan:teslim_yeri', degerler: ['Depo 1'], bos: false })
    expect(degerleriAyir('a|b\\|c|')).toEqual(['a', 'b|c', ''])
    expect(parseF('evrak_tipi:' + degerKacir('X|Y\\Z'))?.degerler).toEqual(['X|Y\\Z'])
    const s = { alan: 'evrak_tipi', degerler: ['X|Y', 'Z'], bos: true }
    expect(parseF(formatF(s))).toEqual(s)
    for (const kotu of ['evrak_tipi', "evrak') --:x", 'Evrak:x', 'alan:BÜYÜK:x', ':x']) expect(parseF(kotu)).toBeNull()
  })

  it('boşluk kümesi sunucuyla aynı (NBSP, sekme, satır sonu; em-boşluk DEĞİL)', () => {
    expect(boslukKirp('\u00a0 PO009\t\n\u3000\ufeff')).toBe('PO009')
    expect(boslukKirp(BOSLUK)).toBe('')
    expect(boslukKirp('\u2003X\u2003')).toBe('\u2003X\u2003') // sunucu da kırpmaz → aynı değer gider
    expect(parseF('evrak_tipi:PO009\u00a0|\t')).toEqual({ alan: 'evrak_tipi', degerler: ['PO009'], bos: true })
  })

  it('aynı alan birleşir (VEYA), bozuk olan ayrılır; yazınca sayfa başa döner', () => {
    const r = readSuzgecler(['evrak_tipi:PO001', 'evrak_tipi:PO002|', 'bozuk', 'odeme_yontemi:Havale'])
    expect(r.secimler).toEqual([
      { alan: 'evrak_tipi', degerler: ['PO001', 'PO002'], bos: true },
      { alan: 'odeme_yontemi', degerler: ['Havale'], bos: false },
    ])
    expect(r.bozuk).toEqual(['bozuk'])
    const sp = writeSuzgecler(new URLSearchParams('firma=3&sayfa=4&f=eski:1'), r.secimler)
    expect(sp.getAll('f')).toEqual(['evrak_tipi:PO001|PO002|', 'odeme_yontemi:Havale'])
    expect(sp.get('sayfa')).toBeNull()
    expect(sp.get('firma')).toBe('3')
  })

  it('Tur 46 doğrulama B2: tek değerli koşulda kaçış gidiş-dönüşte bozulmaz', () => {
    const sp = new URLSearchParams()
    const g1 = String.raw`talep_no~icerir:a\|b`       // URL'de kaçışlı boru → değer "a|b"
    const g2 = String.raw`teklif_no~esit:c\\d`        // URL'de kaçışlı ters bölü → değer "c\d"
    sp.append('f', g1)
    sp.append('f', g2)
    const s = readSuzgecler(sp.getAll('f'))
    expect(s.secimler.map((x) => x.degerler[0])).toEqual(['a|b', String.raw`c\d`])
    const geri = writeSuzgecler(new URLSearchParams(), s.secimler).getAll('f')
    expect(geri).toEqual([g1, g2])
  })

  it('Tur 45-C: koşullu süzgeç (alan~koşul:değer) yazarken aynen korunur', () => {
    expect(kosulluMu('satinalmaci~nin:Ali')).toBe(true)
    expect(kosulluMu('alan:proje_kodu~icerir:P')).toBe(true)
    expect(kosulluMu('tutar~arasinda:10000|50000')).toBe(true)
    expect(kosulluMu('evrak_tipi:PO~1')).toBe(false)          // `~` değerde: koşul değil
    expect(kosulluMu('bozuk')).toBe(false)
    const ham = 'firma=3&f=satinalmaci~nin:Ali&f=evrak_tipi:PO001&f=tutar~arasinda:10000|50000'
    const r = readSuzgecler(new URLSearchParams(ham).getAll('f'))
    // Tur 46-B (Mesaj 34): koşullu süzgeç artık tam seçim (adres sırasıyla, op taşır) — eskiden bozuk sayılıp düşerdi
    expect(r.secimler).toEqual([
      { alan: 'satinalmaci', degerler: ['Ali'], bos: false, op: 'nin' },
      { alan: 'evrak_tipi', degerler: ['PO001'], bos: false },
      { alan: 'tutar', degerler: ['10000', '50000'], bos: false, op: 'arasinda' },
    ])
    expect(r.bozuk).toEqual([])
    const sp = writeSuzgecler(new URLSearchParams(ham), [{ alan: 'evrak_tipi', degerler: ['PO002'], bos: false }])
    expect(sp.getAll('f')).toEqual(['evrak_tipi:PO002', 'satinalmaci~nin:Ali', 'tutar~arasinda:10000|50000'])
    expect(writeSuzgecler(new URLSearchParams(ham), []).getAll('f')).toEqual(['satinalmaci~nin:Ali', 'tutar~arasinda:10000|50000'])
  })

  it('metinler: çip ve dayanak cümlesi', () => {
    expect(cipMetni({ alan: 'x', degerler: ['A', 'B'], bos: true })).toBe('A +2')
    expect(secimMetni('Evrak tipi', ['PO002'], true)).toBe('Evrak tipi = PO002 veya (boş)')
    expect(secimMetni('Tedarikçi', ['A', 'B', 'C'], false)).toBe('Tedarikçi = A, B +1')
  })

  it('buildUrl dizi = tekrarlı parametre', () => {
    expect(buildUrl('/api/x', null, { f: ['a:1', 'b:2|'], year: 2026, bos: [] })).toBe('/api/x?f=a%3A1&f=b%3A2%7C&year=2026')
  })

  it('değer gövdesi çalışma anında süzülür', () => {
    expect(parseValues({ values: 'x' })).toBeNull()
    const v = parseValues(VALUES)
    expect(v?.values.map((x) => x.key)).toEqual(['PO001', 'PO002'])
    expect(v?.dominant?.share).toBeCloseTo(0.9991)
  })

  it('görünüm durumu: adres ve kirlilik karşılaştırması f sırasından bağımsız', () => {
    const d = { firma: 3, yil: 2026, f: ['b:1', 'a:2'], sekme: null }
    expect(durumAnahtari(d)).toBe(durumAnahtari({ ...d, f: ['a:2', 'b:1'] }))
    expect(durumAdresi(d, 7)).toBe('?firma=3&yil=2026&f=b%3A1&f=a%3A2&gorunum=7')
    expect(ekranVeSekme('/analizler/pareto')).toEqual({ ekran: 'analizler', sekme: 'pareto' })
  })
})

describe('gelişmiş süzgeç çubuğu (kabuk)', () => {
  it('+ Süzgeç → alan → değer → Uygula: URL ve tüm veri istekleri f taşır', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler)
    renderApp('/ozet?yil=2026')
    await screen.findByTestId('kpi-list')
    // süzgeç yokken alan listesi / sayı sorulmaz (ek istek yok)
    expect(calls.some((c) => c.path.startsWith('/api/filters/'))).toBe(false)

    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    const panel = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    // Tur 46-B (Mesaj 34 karar 3): alanlar sipariş / kalem düzeyi ve "dosyanızdaki diğer alanlar" diye gruplanır
    expect(within(panel).getByText('Sipariş · bütün sipariş')).toBeInTheDocument()
    expect(within(panel).getByText('Dosyanızdaki diğer alanlar')).toBeInTheDocument()
    expect(within(panel).getByText(/Değeri olmayan alanlar listelenmez: Talep eden, Firma kodu/)).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: /Evrak tipi/ }))

    const deger = await screen.findByRole('dialog', { name: 'Evrak tipi' })
    await within(deger).findByText('PO002')
    expect(within(deger).getByText('2.239')).toBeInTheDocument()
    expect(within(deger).getByText('(boş)')).toBeInTheDocument()            // sayısı 0 olsa da görünür
    expect(within(deger).getByText(/Tek değer baskın: PO001/)).toBeInTheDocument()
    const values = calls.find((c) => c.path === '/api/filters/values')
    expect(new URLSearchParams(values?.search).get('field')).toBe('evrak_tipi')
    expect(new URLSearchParams(values?.search).get('year')).toBe('2026')

    await user.click(within(deger).getByRole('checkbox', { name: /PO002/ }))
    const uygula = await within(deger).findByRole('button', { name: 'Uygula · 2 sipariş' })
    await user.click(uygula)
    await waitFor(() => expect(fler(loc().split('?')[1] ?? '')).toEqual(['evrak_tipi:PO002']))
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/analytics/kpis' && fler(c.search).includes('evrak_tipi:PO002'))).toBe(true),
    )
    // çip + çubuğun sağ ucunda sonuç sayısı (Tur 6 H7: ayrı şerit yok, süzgeç cümlesi ipucunda) + KPI kapsam notu
    expect(await screen.findByRole('button', { name: 'Evrak tipi süzgecini kaldır' })).toBeInTheDocument()
    const bar = screen.getByRole('group', { name: 'Genel filtre' })
    await waitFor(() => expect(bar.querySelector('.dui-fbar__note')?.textContent).toBe('2 / 2.241 sipariş'))
    expect(bar.querySelector('.dui-fbar__note')?.getAttribute('title')).toBe('2 / 2.241 sipariş · süzgeç: Evrak tipi = PO002')
    expect(screen.queryByTestId('suzgec-serit')).toBeNull()
    // mesaj18: KPI kapsam notu (i) içinde
    await waitFor(() => expect(bilgiMetni(screen.getByRole('article', { name: 'Harcama' }))).toContain('Evrak tipi = PO002'))
    // menü bağlantıları süzgeci taşır (aynı mekanizma)
    expect(screen.getByRole('link', { name: 'Siparişler' }).getAttribute('href')).toContain('f=evrak_tipi%3APO002')
  })

  it('0 kayıt: sayfa çizilmez, hangi süzgeç kaldırılınca kaç kayıt geleceği yazılır', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/ozet?f=evrak_tipi:PO002&f=firma_kodu:B02')
    const bos = await screen.findByRole('heading', { name: /0 kayıt — süzgeç:/ })
    expect(bos.textContent).toContain('Evrak tipi = PO002')
    expect(screen.queryByTestId('kpi-list')).toBeNull()                    // grafik/KPI çizilmedi
    const kaldir = screen.getByRole('button', { name: /Evrak tipi süzgecini kaldır · 612 sipariş/ })
    expect(screen.getByRole('button', { name: /Firma kodu süzgecini kaldır · 2 sipariş/ })).toBeInTheDocument()
    await user.click(kaldir)
    await waitFor(() => expect(fler(loc().split('?')[1] ?? '')).toEqual(['firma_kodu:B02']))
  })

  // Tur 45 doğrulama: koşullu süzgeç writeSuzgecler'de korunur — çip kaldırırken ikinci kez eklenip katlanmamalı
  it('koşullu süzgeç çip kaldırınca adreste TEK kalır (katlanmaz)', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/ozet?f=evrak_tipi:PO002&f=firma_kodu:B02&f=satinalmaci~nin:Ali')
    // Tur 46-D: düğme çubuğun içinde aranır — 0 kayıt kartının "Evrak tipi süzgecini kaldır" eylemi aynı adı taşır (yarış)
    await user.click(await within(await screen.findByRole("group", { name: "Genel filtre" })).findByRole("button", { name: /Evrak tipi süzgecini kaldır/ }))
    await waitFor(() => expect(fler(loc().split('?')[1] ?? '').sort()).toEqual(['firma_kodu:B02', 'satinalmaci~nin:Ali']))
  })

  it('Temizle koşullu süzgeci de kaldırır', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/ozet?f=evrak_tipi:PO002&f=tutar~arasinda:10000|50000')
    await user.click(await screen.findByRole('button', { name: 'Temizle' }))
    await waitFor(() => expect(loc()).not.toContain('f='))
  })

  it('kapsamda olmayan alan çizgili çip olur ve API’ye GİTMEZ; Temizle hepsini kaldırır', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler)
    renderApp('/ozet?f=alan:silinmis:x&f=evrak_tipi:PO002')
    await screen.findByTestId('kpi-list')
    await waitFor(() => expect(screen.getByTestId('suzgec-serit').textContent).toContain('1 süzgeç bu kapsamda yok'))
    await waitFor(() => {
      const son = [...calls].reverse().find((c) => c.path === '/api/analytics/kpis')
      expect(fler(son?.search ?? '')).toEqual(['evrak_tipi:PO002'])
    })
    await user.click(screen.getByRole('button', { name: 'Temizle' }))
    await waitFor(() => expect(loc()).not.toContain('f='))
  })
})

describe('kayıtlı görünümler', () => {
  it('listeler (benim + paylaşılan), uygular, kirliyse turuncu nokta ve kaydet penceresi', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler)
    renderApp('/ozet?yil=2026&f=evrak_tipi:PO002&gorunum=7')
    await screen.findByTestId('kpi-list')
    // Tur 6 H6: Görünümler çubukta ayrı düğme değil — "⋯ Daha fazla" menüsünün alt menüsü; açık görünümün adı öğede
    const tetik = screen.getByRole('button', { name: 'Daha fazla' })
    expect(within(tetik).queryByLabelText('kaydedilmemiş görünüm değişikliği')).toBeNull()   // temiz
    await user.click(tetik)
    await user.click(await screen.findByRole('menuitem', { name: /Görünümler\s*Yurtdışı alımlar 2026/ }))
    const menu = await screen.findByRole('dialog', { name: 'Kayıtlı görünümler' })
    expect(within(menu).getByText(/murat · paylaşıldı/)).toBeInTheDocument()
    await user.click(within(menu).getByRole('button', { name: /Yönetim · aylık/ }))
    await waitFor(() => expect(loc()).toBe('/ozet?firma=3&gorunum=8'))
    expect(screen.getByTestId('gorunum-bilgi').textContent).toContain('1 süzgeç uygulanmadı')   // Ş1: sessiz değil

    // aktif görünümden farklı adres → kirli
    // Tur 6 K2: yıl, Süzgeç panelinin Yıl bölümünden seçilir (ayrı seçim kutusu yok)
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    await user.click(within(await screen.findByRole('dialog', { name: /Süzgeç ekle/ })).getByRole('button', { name: /Tüm yıllar/ }))
    await user.click(within(await screen.findByRole('dialog', { name: 'Yıl' })).getByRole('radio', { name: '2026' }))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(within(screen.getByRole('button', { name: 'Daha fazla' })).getByLabelText('kaydedilmemiş görünüm değişikliği')).toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: 'Daha fazla' }))
    await user.click(await screen.findByRole('menuitem', { name: /Görünümler\s*Yönetim · aylık/ }))
    const menu2 = await screen.findByRole('dialog', { name: 'Kayıtlı görünümler' })
    expect(within(menu2).queryByRole('button', { name: 'Üzerine kaydet' })).toBeNull()   // başkasının görünümü
    await user.click(within(menu2).getByRole('button', { name: 'Yeni görünüm olarak kaydet' }))
    const dlg = await screen.findByRole('dialog', { name: 'Görünümü kaydet' })
    await user.type(within(dlg).getByRole('textbox'), 'Yurtdışı')
    await user.click(within(dlg).getByRole('checkbox', { name: /Ekiple paylaş/ }))
    await user.click(within(dlg).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/views')).toBe(true))
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/views')
    expect(post?.body).toEqual({ name: 'Yurtdışı', screen: 'ozet', state: { firma: 3, yil: 2026, f: [], sekme: null }, shared: true })
    await waitFor(() => expect(loc()).toContain('gorunum=9'))
  })
})
