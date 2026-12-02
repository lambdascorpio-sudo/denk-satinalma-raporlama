/**
 * Tur 14C (mesaj12): seçim çubuğu · seçimin süzgeç değişiminde yaşaması · sayfadan çıkış bildirimi · Karşılaştır
 * çekmecesi URL'i · işaretin YALNIZ sunucudan gelmesi · veri yok durumu · kayıtlı liste akışı. Uydurma fixture.
 */
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { act, render, renderHook, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { CompareGrid, SelectionBar, TouchRow } from '../ui'
import { drawerRefToParam, karsilastirRef, parseDrawerRef } from '../drawer/drawerState'
import { hucreCevir, parseKarsilastirma, isaretCevir } from '../pages/secim/veri'
import { _secimDeposunuSifirla, seciminiGeriYukle, secimiKoru, useSecim, useSecimBildirimi } from '../pages/secim/secimDeposu'
import { ListelerPaneli } from '../pages/secim/Listeler'
import { createQueryClient } from '../api/query'
import { ADMIN, mockServer, renderApp, type Handler } from './harness'

const here = dirname(fileURLToPath(import.meta.url))

beforeEach(() => {
  _secimDeposunuSifirla()
})

describe('SelectionBar (ui)', () => {
  const eylem = (n: number) => [
    { key: 'karsilastir', label: 'Karşılaştır', enabled: n >= 2 && n <= 6, reason: n < 2 ? 'Karşılaştırma için en az 2 kayıt seçin' : n > 6 ? 'Karşılaştırma en çok 6 kayıt' : undefined, primary: true, onClick: () => undefined },
    { key: 'toplu', label: 'Toplu analiz', enabled: true, onClick: () => undefined },
  ]

  it('kapalı eylem kilitli ve NEDENİ çubuğun içinde yazar (ipucunda saklanmaz)', () => {
    const { rerender } = render(<SelectionBar count={1} unit="kayıt" actions={eylem(1)} onClear={() => undefined} />)
    const bar = screen.getByRole('region', { name: 'Seçim' })
    expect(bar).toHaveTextContent('1 kayıt seçili')
    expect(within(bar).getByTestId('secim-neden-karsilastir')).toHaveTextContent('Karşılaştırma için en az 2 kayıt seçin')
    expect(within(bar).getByRole('button', { name: /Karşılaştır/ })).toBeDisabled()
    expect(within(bar).getByRole('button', { name: /Toplu analiz/ })).toBeEnabled()

    rerender(<SelectionBar count={7} unit="kayıt" actions={eylem(7)} onClear={() => undefined} />)
    expect(screen.getByTestId('secim-neden-karsilastir')).toHaveTextContent('en çok 6')

    rerender(<SelectionBar count={3} unit="kayıt" actions={eylem(3)} onClear={() => undefined} />)
    expect(screen.queryByTestId('secim-neden-karsilastir')).toBeNull()
    expect(screen.getByRole('button', { name: /Karşılaştır/ })).toBeEnabled()
  })

  it('seçim yokken çubuk yok; ipucu verildiyse ipucu', () => {
    const { rerender } = render(<SelectionBar count={0} onClear={() => undefined} />)
    expect(screen.queryByRole('region', { name: 'Seçim' })).toBeNull()
    rerender(<SelectionBar count={0} onClear={() => undefined} emptyHint="Satır seçin" />)
    expect(screen.getByTestId('secim-ipucu')).toHaveTextContent('Satır seçin')
  })

  it('SelectionBar · CompareGrid · ScopeBanner iş alanı kelimesi içermez', () => {
    const yasak = /sipariş|tedarikçi|teklif|ürün|fatura|kalem|firma/i
    for (const f of ['SelectionBar.tsx', 'CompareGrid.tsx', 'ScopeBanner.tsx']) {
      const src = readFileSync(resolve(here, '../ui', f), 'utf8')
      expect(src.match(yasak), f).toBeNull()
    }
  })
})

function wrap({ children }: { children: React.ReactNode }) {
  return <MemoryRouter initialEntries={['/urunler?sekme=a']}>{children}</MemoryRouter>
}

describe('Seçim süzgeç değişiminde yaşar', () => {
  it('görünmeyen seçili korunur ve sayılır; tablo yalnız görüneni değiştirir', () => {
    const { result, rerender } = renderHook(({ g }: { g: string[] }) => useSecim('urunler', { tur: 'urun', sayfaAdi: 'Ürünler', gorunenler: g }), {
      wrapper: wrap,
      initialProps: { g: ['1', '2', '3'] },
    })
    act(() => result.current.tablodan(new Set(['1', '2'])))
    expect(result.current.ids).toEqual(['1', '2'])
    // süzgeç değişti: 2 artık görünmüyor
    rerender({ g: ['1', '4'] })
    expect(result.current.ids).toEqual(['1', '2'])
    expect(result.current.gizli).toBe(1)
    // tablo "tümünü seç" → görünen 1 ve 4; görünmeyen 2 KORUNUR
    act(() => result.current.tablodan(new Set(['1', '4'])))
    expect(result.current.ids).toEqual(['1', '2', '4'])
    // tablo "hiçbiri" → görünenler düşer, görünmeyen kalır
    act(() => result.current.tablodan(new Set()))
    expect(result.current.ids).toEqual(['2'])
  })

  it('sayfadan çıkınca seçim temizlenir ve bildirilir; geri yükleme seçimi geri verir', async () => {
    vi.useFakeTimers()
    try {
      const { result, unmount } = renderHook(() => useSecim('urunler', { tur: 'urun', sayfaAdi: 'Ürünler', gorunenler: ['1', '2'] }), { wrapper: wrap })
      act(() => result.current.tablodan(new Set(['1', '2'])))
      const b = renderHook(() => useSecimBildirimi())
      unmount()
      act(() => {
        vi.runAllTimers()
      })
      expect(b.result.current).toMatchObject({ sayfa: 'urunler', ids: ['1', '2'], sayfaAdi: 'Ürünler', yol: '/urunler?sekme=a' })
      act(() => seciminiGeriYukle(b.result.current!))
      expect(b.result.current).toBeNull()
      const geri = renderHook(() => useSecim('urunler', { tur: 'urun', sayfaAdi: 'Ürünler', gorunenler: [] }), { wrapper: wrap })
      expect(geri.result.current.ids).toEqual(['1', '2'])
      expect(geri.result.current.gizli).toBe(2)
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('Seçim akışında ayrılma (Toplu analiz)', () => {
  it('secimiKoru → sayfadan çıkışta bildirim YOK, dönünce seçim yerinde', () => {
    vi.useFakeTimers()
    try {
      const { result, unmount } = renderHook(() => useSecim('tedarikciler', { tur: 'tedarikci', sayfaAdi: 'Tedarikçiler', gorunenler: ['7', '8'] }), { wrapper: wrap })
      act(() => result.current.tablodan(new Set(['7', '8'])))
      const b = renderHook(() => useSecimBildirimi())
      secimiKoru('tedarikciler')
      unmount()
      act(() => {
        vi.runAllTimers()
      })
      expect(b.result.current).toBeNull()
      const geri = renderHook(() => useSecim('tedarikciler', { tur: 'tedarikci', sayfaAdi: 'Tedarikçiler', gorunenler: ['7', '8'] }), { wrapper: wrap })
      expect(geri.result.current.ids).toEqual(['7', '8'])
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('Telefon: uzun bas → seçim', () => {
  it('uzun basış (bağlam menüsü) seçer; seçim kipinde dokunuş seçer, çekmece açmaz', async () => {
    const onOpen = vi.fn()
    const onSelect = vi.fn()
    const { rerender } = render(<TouchRow primary="Kurgu kayıt" onOpen={onOpen} onSelect={onSelect} />)
    const row = screen.getByRole('button', { name: /Kurgu kayıt/ })
    act(() => {
      row.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true }))
    })
    expect(onSelect).toHaveBeenCalledTimes(1)
    rerender(<TouchRow primary="Kurgu kayıt" onOpen={onOpen} onSelect={onSelect} selecting selected />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: /Kurgu kayıt/ }))
    expect(onSelect).toHaveBeenCalledTimes(2)
    expect(onOpen).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: /Kurgu kayıt/ })).toHaveAttribute('aria-pressed', 'true')
  })
})

describe('Karşılaştır çekmecesi URL', () => {
  it('ayrıştırır, sekmeyi taşır, sınır dışını reddeder', () => {
    expect(parseDrawerRef('karsilastir:urun:1,2,3:fiyat')).toEqual({ kind: 'karsilastir', id: 3, hedef: 'urun', anahtarlar: ['1', '2', '3'], tab: 'fiyat' })
    expect(parseDrawerRef('karsilastir:urun:1')).toBeNull()
    expect(parseDrawerRef('karsilastir:urun:1,2,3,4,5,6,7')).toBeNull()
    expect(parseDrawerRef('karsilastir:tedarikci:1,x')).toBeNull()
    expect(parseDrawerRef('karsilastir:siparis:1,2')).toBeNull()
  })

  it('teklif grubu anahtarı (serbest metin, virgül ve iki nokta içerebilir) gidiş-dönüş bozulmaz', () => {
    const ref = karsilastirRef('teklif', ['3_TL-1,2_9', '3_A:B_9'])
    const p = drawerRefToParam(ref)
    expect(p.split(':').length).toBe(3)
    expect(parseDrawerRef(p)).toEqual(ref)
  })
})

describe('İşaret yalnız sunucudan', () => {
  it('isaret yoksa daha düşük/yüksek değer İŞARETLENMEZ; sunucu işaretleri aynen çevrilir', () => {
    expect(isaretCevir('en_iyi')).toBe('best')
    expect(isaretCevir('en_kotu')).toBe('worst')
    expect(isaretCevir('en_buyuk_firsat')).toBe('opportunity')
    expect(isaretCevir('baska')).toBe('')
    const k = parseKarsilastirma({
      tur: 'urun',
      sutunlar: [
        { id: 1, baslik: 'Kurgu 1', alt: 'K-1', bulunamadi: false },
        { id: 2, baslik: 'Kurgu 2', alt: 'K-2', bulunamadi: false },
      ],
      satirlar: [
        { anahtar: 'harcama_try', etiket: 'Harcama TL', isaretli: false, degerler: [{ deger: 10, dayanak: '1 siparişten', isaret: null }, { deger: 900, dayanak: '9 siparişten', isaret: null }] },
        { anahtar: 'tasarruf', etiket: 'Tasarruf fırsatı', isaretli: true, degerler: [{ deger: 50, isaret: 'en_buyuk_firsat', para_birimi: 'TL' }, { deger: 5, isaret: null, para_birimi: 'TL' }] },
      ],
    })!
    const rows = k.satirlar.filter((s): s is Extract<typeof s, { anahtar: string }> => 'anahtar' in s)
    expect(rows[0]!.degerler.map((h) => hucreCevir('harcama_try', h).mark)).toEqual(['', ''])
    expect(rows[1]!.degerler.map((h) => hucreCevir('tasarruf', h).mark)).toEqual(['opportunity', ''])
    render(
      <CompareGrid
        label="Deneme"
        columns={k.sutunlar.map((s, i) => ({ id: String(s.id), letter: 'AB'[i]!, title: s.baslik }))}
        rows={rows.map((r) => ({ key: r.anahtar, label: r.etiket, values: r.degerler.map((h) => hucreCevir(r.anahtar, h)) }))}
      />,
    )
    const grid = screen.getByRole('table', { name: 'Deneme' })
    expect(within(grid).getAllByText('en büyük fırsat')).toHaveLength(1)
    expect(within(grid).queryByText('en iyi')).toBeNull()
    expect(within(grid).queryByText('en kötü')).toBeNull()
  })
})

describe('Veri yok', () => {
  it('değer null → çizgili hücre + sunucunun notu ya da "veri yok"; 0 yazılmaz', () => {
    const tek = hucreCevir('teklif_sayisi', { deger: null, dayanak: null, isaret: '', not: 'tek teklif', ek: {} })
    const yok = hucreCevir('son_fiyat', { deger: null, dayanak: null, isaret: '', not: null, ek: {} })
    render(
      <CompareGrid
        label="Boş"
        columns={[
          { id: 'a', letter: 'A', title: 'A kaydı' },
          { id: 'b', letter: 'B', title: 'B kaydı', missing: true },
        ]}
        rows={[{ key: 'x', label: 'Satır', values: [tek, yok] }]}
      />,
    )
    const cells = screen.getAllByRole('cell')
    expect(cells[1]).toHaveClass('dui-cmp__cell--empty')
    expect(cells[1]).toHaveTextContent('tek teklif')
    expect(cells[2]).toHaveTextContent('veri yok')
    expect(cells[2]).not.toHaveTextContent('0')
  })
})

const LISTELER = [
  { id: 11, ad: 'Kurgu grup', tur: 'urun', olusturma: '2026-09-28 10:00:00', kayit: 3, silinen: 1, sahip: 1 },
  { id: 12, ad: 'Tekli', tur: 'urun', olusturma: '2026-09-01 10:00:00', kayit: 1, silinen: 0, sahip: 1 },
]

function renderPanel(handler: Handler) {
  const srv = mockServer(handler)
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/urunler?bolum=listeler']}>
        <ListelerPaneli tur="urun" />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return srv
}

describe('Kayıtlı liste akışı', () => {
  it('liste: sayı + silinen bildirimi; 2–6 dışı Karşılaştır kapalı; sil onayla DELETE', async () => {
    let silindi = false
    const srv = renderPanel((url, init) => {
      if (url.pathname === '/api/listeler/' && init.method === 'GET') return { status: 200, body: { data: silindi ? LISTELER.slice(1) : LISTELER, basis: {} } }
      if (url.pathname === '/api/listeler/11' && init.method === 'DELETE') {
        silindi = true
        return { status: 200, body: { ok: true } }
      }
      return undefined
    })
    expect(await screen.findByTestId('liste-11')).toHaveTextContent('Kurgu grup')
    expect(screen.getByTestId('liste-silinen-11')).toHaveTextContent('1 kayıt silinmiş')
    expect(screen.queryByTestId('liste-silinen-12')).toBeNull()
    const satir12 = screen.getByTestId('liste-12').closest('tr')!
    expect(within(satir12).getByRole('button', { name: /Karşılaştır/ })).toBeDisabled()
    const satir11 = screen.getByTestId('liste-11').closest('tr')!
    expect(within(satir11).getByRole('button', { name: /Karşılaştır/ })).toBeEnabled()
    const user = userEvent.setup()
    await user.click(within(satir11).getByRole('button', { name: 'Kurgu grup listesini sil' }))
    // Mesaj 40 kural B: Sil asla birincil değil (tehlikeli stil); onay düğmesi neyin silineceğini söyler
    const silOnay = await screen.findByTestId('liste-sil-onay')
    expect(silOnay).not.toHaveClass('dui-btn--primary')
    expect(silOnay).toHaveClass('dui-eylem--tehlikeli')
    expect(silOnay).toHaveTextContent('“Kurgu grup” listesini sil')
    await user.click(silOnay)
    await waitFor(() => expect(screen.queryByTestId('liste-11')).toBeNull())
    expect(srv.calls.some((c) => c.method === 'DELETE' && c.path === '/api/listeler/11')).toBe(true)
  })
})

const ANALIZ = {
  kapsam: { tur: 'urun', secilen: 3, bulunamayan: 1, gorunen: 2, suzgecte: 1, suzgec_disi: 1, suzgec_disi_ids: [4], not: 'kurgu not' },
  ozet: { harcama_try: 330, kur_yok_kalem: 0, siparis: 3, kalem: 3, tedarikci: 2, tasarruf: { para_birimi: null, urun: 0, kapsam_disi: null } },
  egilim: [{ ay: '2025-01', harcama_try: 330, siparis: 3, kur_yok_kalem: 0 }],
  yogunlasma: { ilk: [{ tedarikci_id: 1, tedarikci: 'Kurgu Ted', harcama_try: 210, pay_pct: 63.64 }], diger: { tedarikci: 0, harcama_try: null, pay_pct: null }, hhi: 1, genel_ilk_pay_pct: 50 },
  fiyat_degisimi: { medyan_pct: 10, hesaplanan_urun: 1, hesaplanamayan_urun: 0, alimsiz_urun: 0, en_cok_artan: [], genel_medyan_pct: 5 },
  risk: { tek_kaynak_urun: 0, tek_kaynak_urun_ids: [], gecikmis_kalem: 1, gecikmis_tedarikci: 1, onceki_alima_gore_pahali: { kalem: 0, etki_try: null }, kur_yok_kalem: 0 },
  genel: { harcama_try: 1000, kalem: 10 },
  basis: {},
}
const KARSI = {
  tur: 'urun',
  sutunlar: [
    { id: 1, baslik: 'Kurgu Urun 1', alt: 'KU-1', bulunamadi: false },
    { id: null, baslik: null, alt: null, bulunamadi: true },
  ],
  satirlar: [
    { grup: 'Harcama ve hacim' },
    { anahtar: 'harcama_try', etiket: 'Harcama TL', isaretli: false, degerler: [{ deger: 330, dayanak: '3 siparişten', isaret: null, kur_yok: 0 }, { deger: null, not: 'bulunamadı', dayanak: null, isaret: null }] },
    { anahtar: 'son_fiyat', etiket: 'Son fiyat', isaretli: true, degerler: [{ deger: 11, isaret: 'en_kotu', para_birimi: 'TL', birim: 'AD', tarih: '2025-06-10', tl_karsiligi: null }, { deger: null, not: 'bulunamadı', isaret: null }] },
  ],
  fiyat_serileri: [{ para_birimi: 'TL', birim: 'AD', seriler: [{ id: 1, alim: 3, aylik: [{ ay: '2025-01', fiyat: 10 }, { ay: '2025-02', fiyat: 11 }] }] }],
  basis: { isaret_kurali: 'kurgu kural' },
}

describe('Toplu analiz: Tedarikçi yoğunlaşması (Tur 80)', () => {
  const adlar = Array.from({ length: 12 }, (_, i) => `Kurgu Ted ${i + 1}`)
  const analiz = {
    ...ANALIZ,
    ozet: { ...ANALIZ.ozet, tedarikci: 18 },
    yogunlasma: {
      ilk: adlar.map((ad, i) => ({ tedarikci_id: i + 1, tedarikci: ad, harcama_try: 100 - i, pay_pct: i === 0 ? 41 : 3 })),
      diger: { tedarikci: 5, harcama_try: 90, pay_pct: 16 },
      tedarikcisiz: { harcama_try: 30, pay_pct: 10 },
      harcamasiz_tedarikci: 1,
      hhi: 1,
      genel_ilk_pay_pct: 50,
    },
    fiyat_degisimi: {
      ...ANALIZ.fiyat_degisimi,
      hesaplanan_urun: 15,
      en_cok_artan: Array.from({ length: 12 }, (_, i) => ({ urun_id: i + 1, urun: `Kurgu Urun ${i + 1}`, pct: 30 - i, alim: 2, para_birimi: 'TL', birim: 'AD' })),
    },
  }

  it('yalnız tedarikçisi boş harcama varsa satır görünür, "harcama yok" denmez', async () => {
    const yalniz = {
      ...analiz,
      yogunlasma: { ...analiz.yogunlasma, ilk: [], diger: { tedarikci: 0, harcama_try: 0, pay_pct: null }, tedarikcisiz: { harcama_try: 30, pay_pct: 100 } },
    }
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/secim/analiz') return { status: 200, body: yalniz }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: [] }
      return undefined
    })
    renderApp('/toplu-analiz?tur=urun&id=1,2,3')
    const kart = await screen.findByTestId('toplu-yogunlasma')
    expect(kart).toHaveTextContent('Tedarikçisi boş kalem')
    expect(kart).not.toHaveTextContent('Tedarikçi harcaması yok')
  })

  it('tüm tedarikçiler adıyla ve sırayla çizilir, çubuk boyu payın kendisidir, ad çekmeceyi açar; kalan sessiz kesilmez', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/secim/analiz') return { status: 200, body: analiz }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: [] }
      return undefined
    })
    renderApp('/toplu-analiz?tur=urun&id=1,2,3')
    const kart = await screen.findByTestId('toplu-yogunlasma')
    const dugmeler = within(kart).getAllByRole('button')
    expect(dugmeler.map((d) => d.textContent)).toEqual(adlar)
    const satirlar = [...kart.querySelectorAll('.dui-hbar')]
    expect(satirlar).toHaveLength(14)
    expect(satirlar[12]).toHaveTextContent('Diğer 5 tedarikçi')
    expect(satirlar[13]).toHaveTextContent('Tedarikçisi boş kalem')
    const genislik = (i: number) => (satirlar[i]!.querySelector('.dui-hbar__fill') as HTMLElement).style.width
    expect(genislik(0)).toBe('41%')
    expect(genislik(1)).toBe('3%')
    expect(genislik(12)).toBe('16%')
    expect(genislik(13)).toBe('10%')
    expect(screen.getByTestId('toplu-harcamasiz')).toHaveTextContent('1 tedarikçinin TL harcaması hesaplanamadı')
    // KPI özeti kartla karışmaz: tüm satırların değil ilk 3'ün payı
    await userEvent.click(screen.getByRole('button', { name: 'Tedarikçi: açıklama' }))
    expect(screen.getByTestId('kpi-tedarikci-bilgi')).toHaveTextContent('ilk 3 tedarikçi harcamanın')
    // Fiyat değişimi: 12 satır çizilir, kalan sayaçla yazılır
    expect(screen.getByTestId('toplu-fiyat-alt')).toHaveTextContent('12 / 15 ürün')
    await userEvent.click(dugmeler[1]!)
    await waitFor(() => expect(document.querySelector('.dui-drawer')).not.toBeNull())
  })
})

describe('Toplu analiz: yerleşim tedarikçi satır sayısına uyar (Tur 80)', () => {
  const sunucu = (satir: number) =>
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: [] }
      if (url.pathname === '/api/secim/analiz')
        return {
          status: 200,
          body: {
            ...ANALIZ,
            yogunlasma: {
              ...ANALIZ.yogunlasma,
              ilk: Array.from({ length: satir }, (_, i) => ({ tedarikci_id: i + 1, tedarikci: `Kurgu Ted ${i + 1}`, harcama_try: 100 - i, pay_pct: 5 })),
            },
          },
        }
      return undefined
    })
  const sutunlar = async () => {
    const liste = await screen.findByTestId('toplu-yogunlasma')
    const [sol, sag] = [...liste.closest('.dui-pano__satir')!.children] as [HTMLElement, HTMLElement]
    return { sol, sag, liste, risk: screen.getByTestId('toplu-risk'), egilim: screen.getByRole('figure', { name: 'Seçimin aylık TL harcaması' }) }
  }

  it('10 satırın altında (9): solda yalnız Eğilim, sağda Tedarikçi sonra Risk; grafik kabı doldurur', async () => {
    sunucu(9)
    renderApp('/toplu-analiz?tur=urun&id=1,2,3')
    const { sol, sag, liste, risk, egilim } = await sutunlar()
    expect(sol).toContainElement(egilim)
    expect(sol).not.toContainElement(risk)
    expect(sag).toContainElement(liste)
    expect(sag).toContainElement(risk)
    expect(liste.compareDocumentPosition(risk) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(egilim.parentElement).toHaveClass('dui-grafik-dolgu')
  })

  it('10 satırda: solda Eğilim sonra Risk, sağda yalnız Tedarikçi; grafik sabit yükseklikte', async () => {
    sunucu(10)
    renderApp('/toplu-analiz?tur=urun&id=1,2,3')
    const { sol, sag, liste, risk, egilim } = await sutunlar()
    expect(sol).toContainElement(egilim)
    expect(sol).toContainElement(risk)
    expect(egilim.compareDocumentPosition(risk) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(sag).toContainElement(liste)
    expect(sag).not.toContainElement(risk)
    expect(egilim.parentElement).not.toHaveClass('dui-grafik-dolgu')
  })
})

describe('Toplu analiz + Karşılaştır çekmecesi (uygulama)', () => {
  it('kapsam şeridi süzgeçten bağımsız seçimi yazar; çekmece URL ile açılır, sunucu işaretini gösterir, bulunamayan sütun kalır', async () => {
    const srv = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/secim/analiz') return { status: 200, body: ANALIZ }
      if (url.pathname === '/api/karsilastir/urun') return { status: 200, body: KARSI }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: [] }
      return undefined
    })
    renderApp('/toplu-analiz?tur=urun&id=1,2,3&cekmece=karsilastir:urun:1,99')
    const serit = await screen.findByTestId('kapsam-seridi')
    expect(serit).toHaveTextContent('Seçim: 3 ürün')
    expect(serit).toHaveTextContent('kaydedilmedi')
    // Tur 18E6: seçim süzgeçten bağımsız — süzgeç dışı sayacı yalnız bilgi
    await waitFor(() => expect(screen.getByTestId('kapsam-notu')).toHaveTextContent('Seçim süzgeçten bağımsız: 2 kayıt analizde'))
    expect(screen.getByTestId('kapsam-notu')).toHaveTextContent('1’i bu süzgeçte görünmüyor (seçimde kalır)')
    expect(screen.getByTestId('kapsam-notu')).not.toHaveTextContent('analize girmez')
    const analiz = srv.calls.find((c) => c.path === '/api/secim/analiz')!
    expect(new URLSearchParams(analiz.search).getAll('id')).toEqual(['1', '2', '3'])

    const grid = await screen.findByRole('table', { name: /Karşılaştırma: 2 ürün/ })
    expect(within(grid).getByText('Kurgu Urun 1')).toBeInTheDocument()
    expect(within(grid).getAllByText('bulunamadı').length).toBeGreaterThan(0)
    expect(within(grid).getByText('en kötü')).toBeInTheDocument()
    expect(within(grid).queryByText('en iyi')).toBeNull()
    const kc = srv.calls.find((c) => c.path === '/api/karsilastir/urun')!
    expect(new URLSearchParams(kc.search).getAll('id')).toEqual(['1', '99'])
  })
})
