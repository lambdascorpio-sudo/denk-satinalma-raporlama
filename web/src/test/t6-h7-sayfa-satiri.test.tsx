import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, excelOgesi, mockServer, renderApp, type Handler } from './harness'
import { FilterBar, notSigar } from '../ui'

/**
 * Tur 6 H7 — başlık alanı "nizami" (geri bildirim, KAPI kararları 1–3):
 * süzgeç kapsam kutusu kalkar, sayı çubuğun sağ ucunda (yer darsa önce o gizlenir) · uyarı şeridi yalnız sayı dışı
 * bilgi varken · Raporlar tek sayfa satırı · Yeni rapor tek sayfa satırı (yol + ad + Excel/PDF/Kaydet).
 * Veri tamamen uydurma.
 */
const ok = (body: unknown) => ({ status: 200, body })
const KATALOG = {
  tabanlar: [{ key: 'firma', title: 'Firma', kilitli: null }],
  boyutlar: [{ dim: 'firma', title: 'Firma', source: 'standart' }],
  olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null }],
  yetki_notu: 'alıcının veri yetkisiyle: rapor çalıştıranın firma ve veri yetkisi uygulanır',
}
const SONUC = {
  ad: 'Rapor',
  taban: { key: 'firma', title: 'Firma' },
  sutunlar: [{ key: 'firma', title: 'Firma', tur: 'text' }],
  gruplar: [],
  olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para' }],
  satirlar: [{ tur: 'satir', hucreler: { firma: 'Uydurma Kuzey' }, degerler: { harcama: 1_000_000 }, kalem: 9 }],
  toplam: { degerler: { harcama: 1_000_000 }, kalem: 9, siparis: 4, satir: 1 },
  para_birimleri: [{ para_birimi: 'TL', tutar: 1_000_000, tl: 1_000_000, kalem: 9, kur_yok: 0 }],
  dayanak: { satir: 1, kesilen_satir: 0, kalem: 9, siparis: 4, kur_yok: 0, tutar_bos: 0, kalemsiz_siparis: 0, suzgec: {}, yetki: KATALOG.yetki_notu },
  uyarilar: [],
}
const FIELDS = {
  fields: [{ field: 'evrak_tipi', label: 'Evrak tipi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 10, total: 10, pct: 100, distinct_values: 2 }],
  hidden_empty: [],
}
function sayim(url: URL) {
  const f = url.searchParams.getAll('f')
  return {
    orders: 36,
    base_orders: 1243,
    filters: f.map((x) => ({ field: 'evrak_tipi', label: 'Evrak tipi', values: [x.split(':')[1]], value_labels: [x.split(':')[1]], empty: false, text: '' })),
    without: [],
  }
}
const handler: Handler = (url) => {
  switch (url.pathname) {
    case '/api/auth/me':
      return ok(ADMIN)
    case '/api/analytics/companies':
      return ok(COMPANIES)
    case '/api/analytics/monthly-trend':
      return ok([])
    case '/api/filters/fields':
      return ok(FIELDS)
    case '/api/filters/count':
      return ok(sayim(url))
    case '/api/raporlar/katalog':
      return ok(KATALOG)
    case '/api/raporlar/calistir':
      return ok(SONUC)
    case '/api/raporlar':
      return ok([])
  }
  return undefined
}
const bar = () => screen.getByRole('group', { name: 'Genel filtre' })
const not = () => bar().querySelector('.dui-fbar__note')

describe('süzgeç kapsamı: sayı çubukta, ayrı kutu yok', () => {
  it('alan süzgeci varken "36 / 1.243 sipariş" çubuğun sağ ucunda (eylemlerden önce); tam metin ipucunda; şerit YOK', async () => {
    mockServer(handler)
    renderApp('/raporlar?f=evrak_tipi:PO001')
    await waitFor(() => expect(not()?.textContent).toBe('36 / 1.243 sipariş'))
    expect(not()?.getAttribute('title')).toBe('36 / 1.243 sipariş · süzgeç: Evrak tipi = PO001')
    // yer: çip satırının sonunda (kuyruktan sonra); Mesaj 10: "⋯" eylemleri bu satırda değil (sayfa satırında)
    const items = bar().querySelector('.dui-fbar__items') as HTMLElement
    expect(items.lastElementChild).toBe(not())
    expect(bar().querySelector('.dui-fbar__end')).toBeNull()
    expect(screen.queryByTestId('suzgec-serit')).toBeNull()
    expect(screen.queryByText(/^süzgeç: Evrak tipi/)).toBeNull()
  })

  it('alan süzgeci yokken sayı yok (firma/yıl yalnız çipte)', async () => {
    mockServer(handler)
    renderApp('/raporlar?yil=2026')
    await screen.findByRole('searchbox', { name: 'Rapor ara' })
    expect(not()).toBeNull()
    expect(screen.queryByTestId('suzgec-serit')).toBeNull()
  })

  it('uyarı korunur: kapsamda olmayan süzgeç varken şerit görünür, yalnız uyarıyı taşır (sayı çubukta)', async () => {
    mockServer(handler)
    renderApp('/raporlar?f=alan:silinmis:x&f=evrak_tipi:PO001')
    const serit = await screen.findByTestId('suzgec-serit')
    expect(serit).toHaveTextContent('1 süzgeç bu kapsamda yok, uygulanmadı (çizgili çip)')
    expect(serit.textContent).not.toMatch(/sipariş|süzgeç:/)
    expect(serit.className).toContain('dui-scope-strip--warn')
    await waitFor(() => expect(not()?.textContent).toBe('36 / 1.243 sipariş'))
  })

  it('okunamayan süzgeç tek başına da uyarı şeridi açar', async () => {
    mockServer(handler)
    renderApp('/raporlar?f=bozuk')
    expect(await screen.findByTestId('suzgec-serit')).toHaveTextContent('1 süzgeç bu kapsamda yok')
  })
})

describe('FilterBar notu: yer darsa ÖNCE not gizlenir, çipler sonra "+N"e', () => {
  it('notSigar saf hesap', () => {
    // 2×100 + kuyruk 60 + not 80 + 3 boşluk×10 = 370
    expect(notSigar({ widths: [100, 100], avail: 370, gap: 10, tailW: 60, noteW: 80 })).toBe(true)
    expect(notSigar({ widths: [100, 100], avail: 369, gap: 10, tailW: 60, noteW: 80 })).toBe(false)
    expect(notSigar({ widths: [100, 100], avail: 0, gap: 10, tailW: 60, noteW: 80 })).toBe(true) // ölçülemiyor → görünür
  })

  afterEach(() => vi.unstubAllGlobals())
  it('ölçülü: çipler sığıyor ama not sığmıyorsa not gizlenir, "+N" açılmaz', () => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const w = this.matches('[data-fbar-slot]') ? 150 : this.matches('.dui-fbar__note') ? 120 : 0
      return { width: w, height: 32, x: 0, y: 0, top: 0, left: 0, right: w, bottom: 32, toJSON: () => ({}) } as DOMRect
    })
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (this: HTMLElement) {
      return this.classList.contains('dui-fbar__items') ? 400 : 0
    })
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
    render(
      <FilterBar
        chips={[
          { key: 'a', node: <span>A</span> },
          { key: 'b', node: <span>B</span> },
        ]}
        note="36 / 1.243 sipariş"
        noteTitle="tam metin"
        onMore={() => {}}
      />,
    )
    // 2×150 + 10 = 310 ≤ 400 çipler sığar; + not 120 + 10 = 440 > 400 → not gizli, çip gizli yok
    expect(document.querySelector('.dui-fbar__note')?.className).toContain('dui-fbar__note--gizli')
    expect(document.querySelectorAll('.dui-fbar__slot--gizli')).toHaveLength(0)
    expect(screen.queryByRole('button', { name: /daha/ })).toBeNull()
  })
})

describe('Raporlar ve Yeni rapor: tek sayfa satırı', () => {
  it('Raporlar (Mesaj 28): ilk öğe sayfa satırı (ipucu), ardından doğrudan arama; "Yeni rapor" sayfa satırında görünür ve süzgeci taşır (karar 2026-10-04: "yeni rapor nereden oluşturuluyor bulamadım")', async () => {
    mockServer(handler)
    renderApp('/raporlar?f=evrak_tipi:PO001')
    const ara = await screen.findByRole('searchbox', { name: 'Rapor ara' })
    const sec = screen.getByRole('region', { name: 'Raporlar' })
    // Tur 54 (karar: "header'ı kaldırmak için sayfa başlığını kaldır"): ayrı baş satırı YOK — başlık + ipucu görsel
    // olarak gizli (erişilebilir), eylemler (Yeni rapor dahil) aramayla AYNI satırın sağ ucunda
    expect(sec.querySelector('[data-yuva="cubuk"]')).toBeNull()
    expect(screen.getByRole('heading', { level: 1, name: 'Raporlar' })).toHaveClass('dui-sr')
    expect(screen.getByText(/satıra tıklayın, rapor açılır/i)).toHaveClass('dui-sr')
    const satir = sec.querySelector('[data-yuva="suzgec"]') as HTMLElement
    expect(satir.contains(ara)).toBe(true)
    const yeni = within(satir).getByRole('link', { name: 'Yeni rapor' })
    expect(yeni.getAttribute('href')).toContain('/raporlar/yeni')
    expect(yeni.getAttribute('href')).toContain('f=evrak_tipi')
    // bölümün öncesinde kapsam kutusu yok
    expect(sec.previousElementSibling?.getAttribute('data-testid')).not.toBe('suzgec-serit')
  })

  it('Yeni rapor: yol + ad (h1) + ipucu + eylem çubuğu (Mesaj 39) TEK satırda; açıklama paragrafı yok; kartta ad tekrarı yok', async () => {
    mockServer(handler)
    renderApp('/raporlar/yeni?gorunum=gelismis')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    const h1 = screen.getByRole('heading', { level: 1, name: 'Yeni rapor' })
    const satir = h1.closest('header') as HTMLElement
    expect(satir.className).toContain('dui-eylem-cubugu')
    expect(satir.parentElement?.firstElementChild).toBe(satir) // sayfanın ilk öğesi
    expect(within(satir).getByRole('link', { name: 'Raporlar' })).toBeInTheDocument()
    // KAPI Tur 56: Excel satırda değil — sayfanın tek "⋯" menüsünün (kabuk üst çubuğu) ilk öğesi
    expect(excelOgesi()).toHaveAttribute('title', '1 satır')
    expect(satir.contains(excelOgesi())).toBe(false)
    expect(within(satir).getByRole('button', { name: 'PDF' })).toHaveAttribute('title', 'A4 yatay')
    expect(within(satir).getByRole('button', { name: 'Kaydet' })).toBeInTheDocument()
    expect(within(satir).getByRole('button', { name: 'Bu rapor' })).toBeInTheDocument()
    // açıklama yalnız ipucunda (ayrı paragraf yok)
    expect(screen.getByTestId('rapor-aciklama')).toHaveTextContent('Süzgeç üst çubuktan')
    expect(document.querySelector('main p.muted')?.textContent ?? '').not.toContain('Süzgeç üst çubuktan')
    // sonuç kartı: ad tekrarı yok; Tur 88-C (karar): "Her satır bir firma" başlığı da yok (seçimi yineliyordu)
    expect(screen.queryByText('Her satır bir firma')).toBeNull()
    expect(screen.queryByText(/Yeni rapor · her satır bir/)).toBeNull()
  })
})
