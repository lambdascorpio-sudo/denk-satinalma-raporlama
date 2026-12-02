/**
 * Tur 78 — Ayarlar › Tesisler. Fikstürler uydurma (Kurgu…); sayılar ve etiketler yalnız sahte uç yanıtından.
 * Liste tüm sayfalar, ad kaydet/temizle PUT gövdesi, kaynak rozeti uçtan, boş metin, sayfalama, "Birleştir" yok, kapı.
 */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { tesisSayfaBoyu } from '../pages/ayarlar/Tesisler'
import { ADMIN, mockServer, renderApp, type Handler } from './harness'

afterEach(() => vi.unstubAllGlobals())

const YOL = '/api/settings/tesisler'
const konum = () => screen.getByTestId('location').textContent

function satir(id: number, ek: Record<string, unknown> = {}) {
  return {
    tesis_id: id,
    company_id: 1,
    company_code: 'K01',
    company_name: 'Kurgu Holding',
    tesis_kodu: String(id).padStart(2, '0'),
    aciklama: null,
    ad_panel: null,
    name: null,
    etiket: `K01 / ${String(id).padStart(2, '0')}`,
    kalem: 3,
    son_veri: null,
    ad_kaynak: 'kod',
    ...ek,
  }
}

const OZET = { firma: 2, adsiz: 1, kalem_atanmis: 30, kalem_atanmamis: 7, boyut_acik: true }

function sunucu(satirlar: ReturnType<typeof satir>[], ozet: Record<string, unknown> = OZET, onPut?: Handler) {
  return mockServer((url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === YOL && init.method === 'GET') {
      const sayfa = Number(url.searchParams.get('sayfa') ?? 1)
      const boyut = Number(url.searchParams.get('boyut') ?? 500)
      return { status: 200, body: { toplam: satirlar.length, sayfa, boyut, tesisler: satirlar.slice((sayfa - 1) * boyut, sayfa * boyut), ozet } }
    }
    if (p.startsWith(`${YOL}/`) && init.method === 'PUT' && onPut) return onPut(url, init)
    return undefined
  })
}

describe('Ayarlar › Tesisler', () => {
  it('kısa adres asıl yere yönlenir; menüde ve başlıkta Tesisler', async () => {
    sunucu([satir(1)])
    renderApp('/ayarlar/tesisler')
    await waitFor(() => expect(konum()).toBe('/ayarlar/tanim/tesisler'))
    expect(await screen.findByTestId('ayar-bolum-tanim-tesisler')).toBeInTheDocument()
  })

  it('tesis yoksa boş metni söyler, 0 yazmaz', async () => {
    sunucu([], { firma: 0, adsiz: 0, kalem_atanmis: 0, kalem_atanmamis: 0, boyut_acik: false })
    renderApp('/ayarlar/tanim/tesisler')
    expect(await screen.findByText('Henüz tesis yok, tesis kolonlu Excel yüklenince burada listelenir')).toBeInTheDocument()
  })

  it('tüm sayfalar okunur (500 üstü sessiz kesilmez), süzme istemcide, gezgin gerçek toplamı yazar', async () => {
    const liste = Array.from({ length: 501 }, (_, i) => satir(i + 1))
    const s = sunucu(liste)
    renderApp('/ayarlar/tanim/tesisler')
    expect(await screen.findByTestId('tablo-sayfa')).toHaveTextContent('/ 501')
    const istekler = s.calls.filter((c) => c.path === YOL).map((c) => c.search)
    expect(istekler).toEqual(['?sayfa=1&boyut=500', '?sayfa=2&boyut=500'])
    fireEvent.change(screen.getByTestId('tesis-ara'), { target: { value: '501' } })
    await waitFor(() => expect(screen.queryByTestId('tablo-sayfa')).toBeNull())
    expect(screen.getByLabelText('Panel adı, K01 / 501')).toBeInTheDocument()
  })

  it('ad kaydı PUT gövdesiyle gider; boş bırakmak null gönderir; etiket ve rozet uçtan', async () => {
    const govdeler: unknown[] = []
    const kayit = satir(1, { aciklama: 'KURGU DOKUM', etiket: 'K01 / 01 - KURGU DOKUM', ad_kaynak: 'dokum' })
    const liste = [kayit]
    sunucu(liste, OZET, (_u, init) => {
      const g = JSON.parse(String(init.body)) as { ad_panel: string | null }
      govdeler.push(g)
      kayit.ad_panel = g.ad_panel as never
      kayit.etiket = g.ad_panel ? `K01 / 01 - ${g.ad_panel}` : 'K01 / 01 - KURGU DOKUM'
      kayit.ad_kaynak = g.ad_panel ? 'panel' : 'dokum'
      return { status: 200, body: kayit }
    })
    renderApp('/ayarlar/tanim/tesisler')
    const alan = (await screen.findByLabelText('Panel adı, K01 / 01')) as HTMLInputElement
    expect(screen.getByText('K01 / 01 - KURGU DOKUM')).toBeInTheDocument()

    fireEvent.change(alan, { target: { value: '  Kurgu Merkez  ' } })
    fireEvent.blur(alan)
    expect(await screen.findByText('K01 / 01 - Kurgu Merkez')).toBeInTheDocument()
    expect(govdeler).toEqual([{ ad_panel: 'Kurgu Merkez' }])
    await waitFor(() => expect(alan.value).toBe('Kurgu Merkez'))

    fireEvent.change(alan, { target: { value: '   ' } })
    fireEvent.blur(alan)
    expect(await screen.findByText('K01 / 01 - KURGU DOKUM')).toBeInTheDocument()
    expect(govdeler).toEqual([{ ad_panel: 'Kurgu Merkez' }, { ad_panel: null }])
  })

  it('değişmeyen ad ve Esc istek atmaz; sunucu hatası ekranda, yazılan değer korunur', async () => {
    let put = 0
    sunucu([satir(1)], OZET, () => {
      put += 1
      return { status: 400, body: { detail: 'Kurgu red' } }
    })
    renderApp('/ayarlar/tanim/tesisler')
    const alan = (await screen.findByLabelText('Panel adı, K01 / 01')) as HTMLInputElement
    fireEvent.blur(alan)
    fireEvent.change(alan, { target: { value: 'vazgeç' } })
    fireEvent.keyDown(alan, { key: 'Escape' })
    expect(alan.value).toBe('')
    fireEvent.blur(alan)
    expect(put).toBe(0)

    fireEvent.change(alan, { target: { value: 'Kurgu Ad' } })
    fireEvent.blur(alan)
    expect(await screen.findByText(/K01 \/ 01 kaydedilemedi: Kurgu red/)).toBeInTheDocument()
    expect(alan.value).toBe('Kurgu Ad')
  })

  it('üst şerit uçtan; Yalnız adsızlar süzer; atanmamış bağlantısı yalnız boyut açıkken', async () => {
    const adli = satir(2, { ad_panel: 'Kurgu Ad', etiket: 'K01 / 02 - Kurgu Ad', ad_kaynak: 'panel' })
    sunucu([satir(1), adli])
    const { unmount } = renderApp('/ayarlar/tanim/tesisler')
    const serit = await screen.findByRole('group', { name: 'Tesis özeti' })
    expect(within(serit).getByText('2 firmada, 30 kalemden')).toBeInTheDocument()
    expect(within(serit).getByRole('link', { name: 'Atanmamış kalem' })).toHaveAttribute('href', expect.stringContaining('/siparisler?f='))
    expect(screen.getByLabelText('Panel adı, K01 / 02')).toBeInTheDocument()
    fireEvent.click(within(serit).getByRole('button', { name: 'Yalnız adsızlar' }))
    await waitFor(() => expect(screen.queryByLabelText('Panel adı, K01 / 02')).toBeNull())
    unmount()
    vi.unstubAllGlobals()

    sunucu([satir(1)], { ...OZET, boyut_acik: false })
    renderApp('/ayarlar/tanim/tesisler')
    const kapali = await screen.findByRole('group', { name: 'Tesis özeti' })
    expect(within(kapali).queryByRole('link', { name: 'Atanmamış kalem' })).toBeNull()
    expect(within(kapali).getByText('Atanmamış kalem')).toBeInTheDocument()
  })

  it('özet sayısı yoksa veri yok der, 0 yazmaz; "Birleştir" hiçbir yerde yok', async () => {
    sunucu([satir(1)], { boyut_acik: false })
    renderApp('/ayarlar/tanim/tesisler')
    const serit = await screen.findByRole('group', { name: 'Tesis özeti' })
    expect(within(serit).getAllByText('veri yok').length).toBeGreaterThanOrEqual(2)
    expect(document.body.textContent).not.toMatch(/Birleştir/i)
  })

  it('sayfa boyu: telefonda 5; geniş ekranda yükseklikle artar, sınırlıdır', () => {
    expect(tesisSayfaBoyu(915, true, true, false)).toBe(5)
    expect(tesisSayfaBoyu(500, false, false, true)).toBe(5)
    expect(tesisSayfaBoyu(768, false, false, true)).toBe(6)
    expect(tesisSayfaBoyu(1080, false, false, true)).toBe(12)
    expect(tesisSayfaBoyu(3000, false, false, true)).toBe(25)
    expect(tesisSayfaBoyu(1024, false, true, false)).toBe(3)
    expect(tesisSayfaBoyu(768, false, true, true)).toBe(4)
  })
})
