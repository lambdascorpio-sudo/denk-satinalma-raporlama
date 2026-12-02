/** Tur 84: Gelen raporlar — rapor tam genişlikte açılır (liste yok, "Listeye dön"); PDF hazır raporla aynı A4 yatay baskı;
 * Excel rapor çubuğunda görünür (dosya varsa iner, yoksa kilitli + neden). Veriler uydurma. */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { baskiBilgisiCss } from '../ui/useMedia'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })
const ozet = { soru: 'S', cevap: 'Cevap', sayilar: [], sutunlar: [], satirlar: [], satir_sayisi: 0, dayanak: null }
const satir = (id: number, ek: object = {}) => ({
  id, baslik: `Rapor ${id}`, olusma: '2026-11-06 14:29', okundu: true, tur: 'hazir', kurulan: 'kullanıcı', paylasan: null, veri_yok: false,
  kapsam: null, dosya: true, hazir_id: 'donem-ozeti', rapor_id: null, cevap: 'Cevap', yetki_degisti: false, yetki_mesaji: null, ...ek,
})

function sunucu(kayit: object): Handler {
  return (url) => {
    if (url.pathname === '/api/auth/me') return ok(ADMIN)
    if (url.pathname === '/api/analytics/companies') return ok(COMPANIES)
    if (url.pathname === '/api/raporlar/gelen') return ok({ okunmamis: 0, kayitlar: [satir(1), satir(2)], gonderdikleriniz: [] })
    if (url.pathname === '/api/raporlar/gelen/sayi') return ok({ okunmamis: 0 })
    if (url.pathname === '/api/raporlar/gonderilenler') return ok({ kullanici_id: 1, kullanicilar: [], kayitlar: [] })
    if (url.pathname === '/api/raporlar/gelen/1') return ok(kayit)
    if (url.pathname === '/api/raporlar/gelen/1/okundu') return ok({})
    return undefined
  }
}

const css = (yol: string) => readFileSync(resolve(__dirname, yol), 'utf8')
const excelDugmesi = async () => {
  const cubuk = await screen.findByTestId('rapor-eylem-cubugu')
  return within(cubuk).getByRole('button', { name: /Excel/ })
}

afterEach(() => vi.unstubAllGlobals())

describe('Gelen raporlar: tam genişlik', () => {
  it('rapor seçiliyken liste yok, "Listeye dön" sorguyu koruyarak listeye götürür', async () => {
    mockServer(sunucu({ ...satir(1), ozet }))
    renderApp('/raporlar/gelen?g=1&gk=7')
    expect(await screen.findByTestId('okuma-cercevesi')).toBeInTheDocument()
    expect(screen.queryByTestId('gelen-bolmeler')).toBeNull()
    expect(screen.queryByRole('list', { name: 'Gelen raporlar' })).toBeNull()
    expect(screen.getByRole('link', { name: 'Listeye dön' })).toHaveAttribute('href', '/raporlar/gelen?gk=7')
  })

  it('seçim yokken Gelen ve Gönderdikleriniz iki sütun, "Listeye dön" yok', async () => {
    mockServer(sunucu({ ...satir(1), ozet }))
    renderApp('/raporlar/gelen')
    const bolme = await screen.findByTestId('gelen-bolmeler')
    await waitFor(() => expect(bolme.children).toHaveLength(2))
    expect(within(bolme.children[0] as HTMLElement).getByRole('heading', { level: 2, name: 'Gelen' })).toBeInTheDocument()
    expect(within(bolme.children[1] as HTMLElement).getByRole('heading', { level: 2, name: 'Gönderdikleriniz' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Listeye dön' })).toBeNull()
  })

  it('baş satırı yapışmaz (amaç satırı listenin ve rapor çubuğunun üstüne binmez); dar ekranda tek sütun', () => {
    const app = css('../styles/app.css')
    expect(app).toMatch(/\.dui-pageframe\.dui-gr-sayfa > \.dui-pageframe__bas--std \{\s*position: static/)
    expect(app).toMatch(/@media \(max-width: 1023px\) \{\s*\.dui-gr-bolme \{\s*grid-template-columns: minmax\(0, 1fr\);/)
  })
})

describe('Gelen raporlar: PDF', () => {
  it('rapor A4 yatay varsayılan baskıda: eski dikey sınıf yok, hazır raporun %82 ölçeği geçerli', async () => {
    mockServer(sunucu({ ...satir(1), ozet }))
    renderApp('/raporlar/gelen?g=1')
    const cerceve = await screen.findByTestId('okuma-cercevesi')
    expect(cerceve).not.toHaveClass('dui-print-dikey')
    expect(document.querySelector('.dui-print-dikey')).toBeNull()
    const baski = css('../ui/print.css')
    expect(baski).toMatch(/@page \{\s*size: A4 landscape/)
    // Tur 88-P: dikey yalnız adlandırılmış sayfada (grafikli/dar rapor); varsayılan yatay kalır
    expect(baski).toMatch(/@page dikey \{\s*size: A4 portrait/)
    // Tur 88-P: hazır ve gelen rapor aynı ÖLÇEKSİZ baskıda (eski %82 zoom kalktı; yazı print.css'te gerçek pt)
    expect(css('../ui/ui.css')).not.toMatch(/zoom:\s*0\.82/)
  })

  it('sayfa numarası her zaman kenar kutusunda', () => {
    expect(baskiBilgisiCss('Üst', 'Alt')).toContain('"Alt" " · " "Sayfa " counter(page) " / " counter(pages)')
  })
})

describe('Gelen raporlar: Excel', () => {
  it('dosya varsa düğme çubukta açık, tıklayınca kaydın dosyasını indirir', async () => {
    const { calls } = mockServer(sunucu({ ...satir(1), ozet }))
    renderApp('/raporlar/gelen?g=1')
    const b = await excelDugmesi()
    expect(b).not.toHaveAttribute('data-kilitli')
    expect(b).toHaveAttribute('data-url', '/api/raporlar/gelen/1/dosya')
    fireEvent.click(b)
    await waitFor(() => expect(calls.some((c) => c.path === '/api/raporlar/gelen/1/dosya')).toBe(true))
  })

  it('dosya yoksa düğme yine görünür: kilitli, nedeni yazılı', async () => {
    mockServer(sunucu({ ...satir(1, { dosya: false }), ozet }))
    renderApp('/raporlar/gelen?g=1')
    const b = await excelDugmesi()
    expect(b).toHaveAttribute('data-kilitli', 'true')
    expect(b).toHaveAttribute('title', 'Excel kilitli: Bu kayıtta Excel dosyası yok')
  })

  it('dosya sunucuda yazılmadıysa sunucunun nedeni okunur (yetki yok, boyut tavanı)', async () => {
    const notu = 'Excel indirme yetkiniz yok — dosya eklenmedi'
    mockServer(sunucu({ ...satir(1, { dosya: false }), ozet: { ...ozet, dosya_notu: notu } }))
    renderApp('/raporlar/gelen?g=1')
    const b = await excelDugmesi()
    expect(b).toHaveAttribute('title', `Excel kilitli: ${notu}`)
  })
})
