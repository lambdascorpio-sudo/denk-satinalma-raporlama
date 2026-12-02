/**
 * Tur 60-C — eski tablolar ortak düzene + hiza türden + küçük UI borçları. Uydurma veri; ağ sahte.
 * - MiniTable: tablonun kendi adı (`tabloAdi`), sayfalama (`sayfaBoyu`, sessiz kesme yok), satır uyarısı/öznitelikleri.
 * - Hiza YALNIZ türden: `tabloHizaSinifi(tur)`; FiltreliDataTable sütun türünden hizalar (Tur 61: elle tablolar kalktı) (sayfa sınıf yazmaz).
 * - SheetGrid: tıklanabilir başlık ui düğmesiyle (`headButton` + `headSub`) — sayfa ham <button> yazmaz.
 * - Kategoriler iki bölme eşit yükseklik; ölü `.dui-gr-bolme` kuralı yok; PageFrame `etiketId`; Keşfet kilit nedeni sırası.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { MiniTable, PageFrame, SheetGrid, tabloHizaSinifi } from '../ui'
import { ADMIN, COMPANIES, menudenAl, mockServer, renderApp } from './harness'

const SRC = join(__dirname, '..')
const css = (yol: string) => readFileSync(join(SRC, yol), 'utf8')

describe('MiniTable (Tur 60)', () => {
  const satirlar = (n: number) => Array.from({ length: n }, (_, i) => ({ key: String(i + 1), cells: [`Uyd ${i + 1}`, String((i + 1) * 10)] }))

  it('tabloAdi tablonun kendi adı; tür sayı → hücre sağa yaslı (dui-num)', () => {
    render(<MiniTable tabloAdi="Uyd tablo" label="Uyd tablo" head={['Ad', 'Adet']} turler={['metin', 'sayi']} rows={satirlar(2)} />)
    const t = screen.getByRole('table', { name: 'Uyd tablo' })
    const td = within(t).getAllByRole('cell')
    expect(td[0]).not.toHaveClass('dui-minitable--end')
    expect(td[1]).toHaveClass('dui-minitable--end', 'dui-num')
  })

  it('sayfaBoyu: 45 satır → 20 görünür + gezgin "1–20 / 45"; Sonraki → 21–40; sessiz kesme yok', () => {
    render(<MiniTable tabloAdi="Uzun" head={['Ad', 'Adet']} turler={['metin', 'sayi']} rows={satirlar(45)} sayfaBoyu={20} />)
    const t = screen.getByRole('table', { name: 'Uzun' })
    expect(within(t).getAllByRole('row')).toHaveLength(21)
    const nav = screen.getByRole('navigation', { name: 'Uzun sayfaları' })
    expect(nav).toHaveTextContent('1–20 / 45')
    fireEvent.click(within(nav).getByRole('button', { name: /Sonraki/ }))
    expect(nav).toHaveTextContent('21–40 / 45')
    expect(within(t).getByText('Uyd 21')).toBeInTheDocument()
    fireEvent.click(within(nav).getByRole('button', { name: /Sonraki/ }))
    expect(within(t).getAllByRole('row')).toHaveLength(6)
  })

  it('sayfaBoyu altında gezgin yok; satır uyarısı ve öznitelikleri satıra geçer', () => {
    const f = vi.fn()
    render(
      <MiniTable
        tabloAdi="Kısa"
        head={['Ad']}
        rows={[{ key: 'a', cells: ['Uyd'], uyari: true, ozellik: { 'data-testid': 'uyd-satir', 'data-durum': 'hata', onMouseEnter: f } }]}
        sayfaBoyu={20}
      />,
    )
    expect(screen.queryByTestId('tablo-sayfa')).toBeNull()
    const tr = screen.getByTestId('uyd-satir')
    expect(tr).toHaveClass('dui-minitable__uyari')
    expect(tr).toHaveAttribute('data-durum', 'hata')
    fireEvent.mouseEnter(tr)
    expect(f).toHaveBeenCalled()
  })
})

describe('Hiza türden (Tur 60)', () => {
  it('tabloHizaSinifi: metin/not sol · sayı/tutar sağ · kod/tarih/durum/evet-hayır orta · türsüz sol', () => {
    expect(tabloHizaSinifi('metin')).toBe('')
    expect(tabloHizaSinifi('not')).toBe('')
    expect(tabloHizaSinifi('sayi')).toBe('dui-ptable__end')
    expect(tabloHizaSinifi('tutar')).toBe('dui-ptable__end')
    expect(tabloHizaSinifi('para')).toBe('dui-ptable__end')
    for (const t of ['kod', 'tarih', 'durum', 'evet_hayir'] as const) expect(tabloHizaSinifi(t)).toBe('dui-ptable__orta')
    expect(tabloHizaSinifi(undefined)).toBe('')
  })

  it('başlık değerle aynı hizada (karar 2026-11-07): ptable başlığı hücreyle aynı hiza sınıfından — genel "başlıklar ortalı" kuralı yok', () => {
    expect(css('ui/ui.css')).not.toMatch(/table\.dui-ptable\.dui-ptable thead th\.dui-ptable__end/)
    expect(css('ui/forms.css')).toMatch(/\.dui-ptable td\.dui-ptable__end,\s*\.dui-ptable th\.dui-ptable__end \{\s*text-align: right;/)
    expect(css('ui/forms.css')).toMatch(/\.dui-ptable td\.dui-ptable__orta,\s*\.dui-ptable th\.dui-ptable__orta \{\s*text-align: center;/)
  })
})

describe('SheetGrid başlık düğmesi (Tur 60)', () => {
  it('headButton → ui düğmesi (ad + alt satır), tıklanınca çağrılır; data-vurgu başlıkta', () => {
    const f = vi.fn()
    render(
      <SheetGrid
        label="Uyd ızgara"
        columns={[{ kind: 'column', key: 0, testId: 'uyd-sutun', highlight: true, head: 'Tutar', headSub: 'A · eşlenmedi', headButton: { label: 'A · Tutar sütunu', onClick: f } }]}
        rows={[{ key: 1, num: 1, cells: ['10'] }]}
      />,
    )
    const th = screen.getByTestId('uyd-sutun')
    expect(th).toHaveAttribute('data-vurgu', 'true')
    const b = within(th).getByRole('button', { name: 'A · Tutar sütunu' })
    expect(b).toHaveTextContent('A · eşlenmedi')
    expect(b).toHaveTextContent('Tutar')
    fireEvent.click(b)
    expect(f).toHaveBeenCalledTimes(1)
  })
})

describe('Küçük UI borçları (Tur 60)', () => {
  it('Kategoriler: iki bölme eşit yükseklik (stretch) ve sayfa gezgini bölme tabanında', () => {
    const app = css('styles/app.css')
    const blok = /\.dui-ayar-tanim-bolme \{([^}]*)\}/.exec(app)?.[1] ?? ''
    expect(blok).toMatch(/align-items: stretch;/)
    expect(blok).not.toMatch(/align-items: start;/)
    expect(app).toMatch(/\.dui-ayar-tanim-bolme__pane > nav \{\s*margin-top: auto;/)
  })

  // Tur 84: .dui-gr-bolme Gelen + Gönderdikleriniz iki eşit sütunu; kural ölü kalmasın: kullanan sayfa var
  it('Ş3: .dui-gr-bolme kuralı ölü değil (Gelen raporlar kullanıyor)', () => {
    expect(css('styles/app.css')).toMatch(/\.dui-gr-bolme\b/)
    expect(css('pages/raporlar/GelenRaporlarPage.tsx')).toMatch(/"dui-gr-bolme\b/)
  })

  it('Ş2: PageFrame etiketId → bölüm adı dışarıdaki başlıktan (aria-labelledby)', () => {
    render(
      <>
        <h1 id="uyd-baslik">Uyd özet</h1>
        <PageFrame density="pano" etiketId="uyd-baslik">
          <p>içerik</p>
        </PageFrame>
      </>,
    )
    expect(screen.getByRole('region', { name: 'Uyd özet' })).toBeInTheDocument()
  })

  it('Ş1: Keşfet — rolde Excel kapalıysa rol nedeni kilit nedenini EZMEZ (MobilBekleyenler ile aynı sıra)', async () => {
    const caps = { analyses: [{ key: 'serbest_kirilim', status: 'kapali', requires: [{ field: 'x', label: 'Uydurma', status: 'kapali' }] }], summary: {}, fields: [], breakdown_dims: [], basis: {} }
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: { ...ADMIN, ozel_anahtarlar: [] } }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (url.pathname === '/api/capabilities') return { status: 200, body: caps }
      return undefined
    })
    renderApp('/analizler/kesfet')
    await waitFor(() => expect(screen.getByText(/Serbest kırılım yapılamaz/)).toBeInTheDocument())
    const btn = await waitFor(() => menudenAl('kesfet-excel'))
    expect(btn).toHaveAttribute('data-kilitli', 'true')
    expect(btn.getAttribute('title')).toBe('Excel indir kilitli: Rolünüzde Excel’e aktarma kapalı')
  })
})
