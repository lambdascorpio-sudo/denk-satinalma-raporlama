import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, useLocation } from 'react-router'
import { createQueryClient } from '../api/query'
import { ADMIN, COMPANIES, mockServer, type Handler } from './harness'
import { DrawerHost } from '../drawer/DrawerHost'
import { CekmeceIci, useDrawerStack, type DrawerRef } from '../drawer/drawerState'
import { ESKI_GENISLIK_ANAHTARI, GENISLIK_ANAHTARI, kokDuzeni, yonetici } from '../drawer/cekmeceYoneticisi'

const K = { yil: null, firma: null }

/**
 * Tur 37-P — KÖK çekmece sabit (karar 2026-10-03: "başka bir siparişe tıklayınca ürünün açık olduğu çekmecenin
 * üzerine geliyor, kullanıcı nerede olduğunu kaybediyor. İlk açılan kalsın; bağlantılı açılanlar birbirinin üzerine").
 *  - sayfadan açılan = KÖK; kökün/ikinci yuvanın içinden açılan her şey TEK ikinci yuvada (üst üste, kendi geçmişi);
 *  - ikinci yuvanın "<" düğmesi yalnız kendi geçmişinde geri gider; kök asla değişmez;
 *  - sayfadan yeni kök → ikinci yuva kapanır; kök kapanınca ikisi birden; ikinci kapanınca kök kalır;
 *  - en çok 2 çekmece; dar pencerede (< 840) kök dock çipine iner, çipten köke dönülür. Fixture UYDURMA.
 */

const urun = (id: number, name: string) => ({ product: { id, name }, supplier_comparison: [], orders: [] })
const ted = (id: number, name: string) => ({ supplier: { id, name }, company_breakdown: [], top_products: [], monthly_trend: [] })
const handler: Handler = (url) => {
  const p = url.pathname
  if (p === '/api/auth/me') return { status: 200, body: ADMIN }
  if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
  if (p === '/api/analytics/product/11') return { status: 200, body: urun(11, 'Uyd Kök Bobin') }
  if (p === '/api/analytics/product/12') return { status: 200, body: urun(12, 'Uyd Başka Folyo') }
  if (p === '/api/suppliers/45') return { status: 200, body: ted(45, 'Uyd Ambalaj Ted') }
  return { status: 404, body: { detail: 'yok' } }
}

function Konum() {
  const l = useLocation()
  return <output data-testid="konum">{l.search}</output>
}
function Ac({ r, ad, ebeveyn }: { r: DrawerRef; ad: string; ebeveyn?: DrawerRef }) {
  const { open } = useDrawerStack()
  return (
    <button type="button" onClick={() => open(r, ebeveyn ? { stack: true, ebeveyn } : undefined)}>
      {ad}
    </button>
  )
}
const URUN11: DrawerRef = { kind: 'urun', id: 11 }
const sip = (id: number): DrawerRef => ({ kind: 'siparis', id })

function kur(yol = '/ozet') {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[yol]}>
        <div data-testid="sayfa">
          <Ac r={URUN11} ad="sayfa: ürün 11" />
          <Ac r={{ kind: 'urun', id: 12 }} ad="sayfa: ürün 12" />
        </div>
        <div data-testid="icten">
          <Ac r={sip(1)} ad="ürün içinden: sipariş 1" ebeveyn={URUN11} />
          <Ac r={sip(2)} ad="ürün içinden: sipariş 2" ebeveyn={URUN11} />
          <Ac r={sip(3)} ad="ürün içinden: sipariş 3" ebeveyn={URUN11} />
          <Ac r={{ kind: 'tedarikci', id: 45 }} ad="sipariş içinden: tedarikçi" ebeveyn={sip(3)} />
          <CekmeceIci.Provider value={true}>
            <Ac r={sip(7)} ad="çekmece bağlamında: sipariş 7" />
          </CekmeceIci.Provider>
        </div>
        <DrawerHost />
        <Konum />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}
const tikla = (ad: string) => fireEvent.click(screen.getByRole('button', { name: ad, hidden: true }))
const adres = () => decodeURIComponent(screen.getByTestId('konum').textContent ?? '')
const cekmeceler = () => adres().split(/[?&]/).filter((x) => x.startsWith('cekmece=')).map((x) => x.slice(8))
const katmanlar = () => Array.from(document.querySelectorAll<HTMLElement>('.dui-drawer'))
const basliklar = () => katmanlar().map((k) => k.querySelector('.dui-drawer__title, h2')?.textContent ?? '')
const px = (el: HTMLElement) => Number.parseFloat(el.style.getPropertyValue('--dui-drawer-w'))
const dock = () => screen.queryByRole('region', { name: 'Küçültülen çekmeceler' })
function pencere(w: number) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: w })
  window.dispatchEvent(new Event('resize'))
}

beforeEach(() => {
  localStorage.removeItem(GENISLIK_ANAHTARI)
  localStorage.removeItem(ESKI_GENISLIK_ANAHTARI)
  yonetici.temizle()
  pencere(1440)
  mockServer(handler)
})
afterEach(() => {
  yonetici.temizle()
  pencere(1024)
})

describe('Tur 37-P: kök sabit, bağlantılılar ikinci yuvada üst üste', () => {
  it('kökten 3 farklı sipariş art arda → kök aynı, ikinci yuva son sipariş; "<" ile önceki', async () => {
    kur()
    tikla('sayfa: ürün 11')
    tikla('ürün içinden: sipariş 1')
    tikla('ürün içinden: sipariş 2')
    tikla('ürün içinden: sipariş 3')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    expect(cekmeceler()).toEqual(['urun:11', 'siparis:1', 'siparis:2', 'siparis:3'])
    await waitFor(() => expect(basliklar()[0]).toContain('Uyd Kök Bobin'))
    expect(basliklar()[1]).toContain('#3')
    expect(dock()).toBeNull() // en çok 2 çekmece: geçmiş dock'a itilmez
    // ikinci yuvanın geri düğmesi: önceki sipariş (kök değişmez)
    const geri = katmanlar()[1]!.querySelector<HTMLButtonElement>('.dui-drawer__back')!
    expect(geri.textContent).toContain('#2')
    expect(geri.classList.contains('dui-drawer__back--gecmis')).toBe(true) // masaüstünde de görünür (geçmiş var)
    fireEvent.click(geri)
    await waitFor(() => expect(cekmeceler()).toEqual(['urun:11', 'siparis:1', 'siparis:2']))
    expect(katmanlar()).toHaveLength(2)
    expect(basliklar()[0]).toContain('Uyd Kök Bobin')
    expect(basliklar()[1]).toContain('#2')
    // tek geçmiş girişi kaldı → masaüstünde geri oku yok (kapat düğmesi yeter), telefonda var
    fireEvent.click(katmanlar()[1]!.querySelector<HTMLButtonElement>('.dui-drawer__back')!)
    await waitFor(() => expect(cekmeceler()).toEqual(['urun:11', 'siparis:1']))
    expect(katmanlar()[1]!.querySelector('.dui-drawer__back--gecmis')).toBeNull()
    // kökün geri düğmesi yok
    expect(katmanlar()[0]!.querySelector('.dui-drawer__back')).toBeNull()
  })

  it('ikinci yuvadan tedarikçi → ikinci yuva tedarikçi, kök aynı', async () => {
    kur()
    tikla('sayfa: ürün 11')
    tikla('ürün içinden: sipariş 3')
    tikla('sipariş içinden: tedarikçi')
    await waitFor(() => expect(cekmeceler()).toEqual(['urun:11', 'siparis:3', 'tedarikci:45']))
    await waitFor(() => expect(basliklar()).toHaveLength(2))
    await waitFor(() => expect(basliklar()[1]).toContain('Uyd Ambalaj Ted'))
    expect(basliklar()[0]).toContain('Uyd Kök Bobin')
  })

  it('çekmece bağlamındaki (CekmeceIci) açılış da ikinci yuvaya gider — kökü değiştirmez', async () => {
    kur()
    tikla('sayfa: ürün 11')
    tikla('çekmece bağlamında: sipariş 7')
    await waitFor(() => expect(cekmeceler()).toEqual(['urun:11', 'siparis:7']))
  })

  it('sayfadan yeni kök → ikinci yuva kapanır', async () => {
    kur()
    tikla('sayfa: ürün 11')
    tikla('ürün içinden: sipariş 1')
    tikla('ürün içinden: sipariş 2')
    tikla('sayfa: ürün 12')
    await waitFor(() => expect(cekmeceler()).toEqual(['urun:12']))
    await waitFor(() => expect(katmanlar()).toHaveLength(1))
    expect(dock()).toBeNull()
  })

  it('kök kapatılınca ikisi birlikte kapanır; ikinci kapatılınca kök kalır', async () => {
    kur()
    tikla('sayfa: ürün 11')
    tikla('ürün içinden: sipariş 1')
    tikla('ürün içinden: sipariş 2')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    // ikinci yuvanın kapat (X) düğmesi: yuvanın tamamı kapanır, kök kalır
    fireEvent.click(within(katmanlar()[1]!).getAllByRole('button', { name: 'Çekmeceyi kapat' })[0]!)
    await waitFor(() => expect(cekmeceler()).toEqual(['urun:11']))
    tikla('ürün içinden: sipariş 1')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    fireEvent.click(within(katmanlar()[0]!).getAllByRole('button', { name: 'Çekmeceyi kapat' })[0]!)
    await waitFor(() => expect(cekmeceler()).toEqual([]))
    expect(katmanlar()).toHaveLength(0)
  })

  it('paylaşılan bağlantı: kök + ikinci yuva geçmişiyle aynı düzen gelir', async () => {
    kur('/ozet?cekmece=urun:11&cekmece=siparis:1&cekmece=siparis:2')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    await waitFor(() => expect(basliklar()[0]).toContain('Uyd Kök Bobin'))
    expect(basliklar()[1]).toContain('#2')
    expect(dock()).toBeNull()
  })

  for (const w of [1333, 1440, 1920]) {
    it(`${w}: kök + ikinci yuva yan yana, eşit (560 + 560)`, async () => {
      pencere(w)
      kur('/ozet?cekmece=urun:11&cekmece=siparis:1&cekmece=siparis:2')
      await waitFor(() => expect(katmanlar()).toHaveLength(2))
      expect(katmanlar().map(px)).toEqual([560, 560])
    })
  }

  it('800: tek yuva görünür — ikinci yuva; kök dock çipinde, çipten köke dönülür', async () => {
    pencere(800)
    kur('/ozet?cekmece=urun:11&cekmece=siparis:1&cekmece=siparis:2')
    await waitFor(() => expect(katmanlar()).toHaveLength(1))
    expect(basliklar()[0]).toContain('#2')
    const cip = await waitFor(() => within(dock()!).getByRole('button', { name: /^(Uyd Kök Bobin|Ürün #11)$/ }))
    // geçmiş (sipariş 1) dock'a çip olmaz
    expect(within(dock()!).queryByRole('button', { name: /#1$/ })).toBeNull()
    act(() => fireEvent.click(cip))
    await waitFor(() => expect(basliklar()[0]).toContain('Uyd Kök Bobin'))
    // adres değişmez: kök ve ikinci yuva yerinde
    expect(cekmeceler()).toEqual(['urun:11', 'siparis:1', 'siparis:2'])
  })
})

/**
 * Tur 37-P2 — "kullanıcı nerede olduğunu kaybediyor" (KAPI ekran incelemesi): kök yalnız KENDİNİ gösterir (kırıntı tek öğe,
 * geri yok); ikinci yuvada TEK geri denetimi (geçmiş geri oku) — "Genişlet" geri oku gibi görünmez; ikinci yuvanın kırıntısı
 * kök adı (tıklanır: ikinci yuva kapanır, kök kalır) › yuvanın geçmişi › kendisi, tekrar yok.
 */
describe('Tur 37-P2: kök ve ikinci yuva kendi yerini gösterir', () => {
  const kirinti = (k: HTMLElement) => Array.from(k.querySelectorAll('.dui-drawer__crumbs .dui-crumb')).map((c) => c.textContent ?? '')
  const geriGibi = (k: HTMLElement) =>
    Array.from(k.querySelectorAll<HTMLButtonElement>('button')).filter((b) => b.classList.contains('dui-drawer__back') || (b.querySelector('svg') && /genişlet|daralt|geri/i.test(b.getAttribute('aria-label') ?? '')))

  async function ucSiparis() {
    kur()
    tikla('sayfa: ürün 11')
    tikla('ürün içinden: sipariş 1')
    tikla('ürün içinden: sipariş 2')
    tikla('ürün içinden: sipariş 3')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    await waitFor(() => expect(basliklar()[0]).toContain('Uyd Kök Bobin'))
  }

  it('kökün kırıntısı yalnız kendisi; kökte geri denetimi yok ("Genişlet" simgeli geri oku gibi değil)', async () => {
    await ucSiparis()
    const kok = katmanlar()[0]!
    expect(kirinti(kok)).toEqual(['Uyd Kök Bobin'])
    expect(geriGibi(kok)).toHaveLength(0)
    expect(within(kok).getByRole('button', { name: 'Genişlet' })).toHaveTextContent('Genişlet')
  })

  it('ikinci yuvada tek geri denetimi; kırıntı kök › geçmiş › kendisi (tekrar yok)', async () => {
    await ucSiparis()
    const ikinci = katmanlar()[1]!
    expect(geriGibi(ikinci)).toHaveLength(1)
    expect(geriGibi(ikinci)[0]!.classList.contains('dui-drawer__back--gecmis')).toBe(true)
    await waitFor(() => expect(kirinti(ikinci)).toHaveLength(4))
    const k = kirinti(ikinci)
    expect(k[0]).toBe('Uyd Kök Bobin')
    expect(k[1]).toContain('#1')
    expect(k[2]).toContain('#2')
    expect(k[3]).toContain('#3')
    expect(new Set(k).size).toBe(k.length)
  })

  it('ikinci yuvanın kırıntısındaki kök adı → ikinci yuva kapanır, kök kalır', async () => {
    await ucSiparis()
    fireEvent.click(within(katmanlar()[1]!).getByRole('button', { name: 'Uyd Kök Bobin' }))
    await waitFor(() => expect(cekmeceler()).toEqual(['urun:11']))
    expect(katmanlar()).toHaveLength(1)
    expect(basliklar()[0]).toContain('Uyd Kök Bobin')
  })
})

describe('Tur 37-P: kokDuzeni (saf hesap)', () => {
  it('sayfa çekmecesi yokken: ilk giriş kök, son giriş ikinci yuva, aradakiler geçmiş', () => {
    expect(kokDuzeni([{ kapsam: K, zincir: null }, undefined, undefined], null)).toEqual({ kok: 0, ikinci: 2, gecmis: [1], bayat: [], sayfaBayat: false })
    expect(kokDuzeni([], null)).toEqual({ kok: null, ikinci: null, gecmis: [], bayat: [], sayfaBayat: false })
  })
  it('sayfa çekmecesi kök: ondan önce açılan giriş bayat; sonra açılanlar ikinci yuva', () => {
    const d = kokDuzeni([{ kapsam: K, zincir: null, sira: 1, kok: true }, { kapsam: K, zincir: null, sira: 3 }], 2)
    expect(d).toEqual({ kok: -1, ikinci: 1, gecmis: [], bayat: [0], sayfaBayat: false })
  })
  it('sayfadan sayfa çekmecesinden YENİ kök açıldı → sayfa çekmecesi bayat', () => {
    expect(kokDuzeni([{ kapsam: K, zincir: null, sira: 5, kok: true }], 2)).toMatchObject({ kok: 0, sayfaBayat: true })
  })
  it('adresle gelen giriş: sayfa çekmecesiyle aynı adres girişindeyse ikinci yuva (paylaşılan bağlantı), önceki girişteyse bayat', () => {
    expect(kokDuzeni([{ kapsam: K, zincir: null, konum: 'a' }], 1, 'a')).toMatchObject({ kok: -1, ikinci: 0, bayat: [] })
    expect(kokDuzeni([{ kapsam: K, zincir: null, konum: 'a' }], 1, 'b')).toMatchObject({ kok: -1, ikinci: null, bayat: [0] })
  })
})
