/**
 * Tur 86 birinci paket: telefon liste ekranı. Üst alan (arama + Filtre · n + ⋯), hızlı süzgecin Filtre alt sayfasına
 * girmesi (aynı durum), seçili etiket, seçim kipi, alt şerit, 66 px satır, kapalı eylem nedeni; 768 ve üstü dokunulmaz.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { useContext, useLayoutEffect, useState } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Segmented, TelefonListeContext } from '../ui/Controls'
import { PageFrame, TelefonAraci } from '../ui/PageFrame'
import { ListFooter, SelectionBar } from '../ui/SelectionBar'

function ekran(telefon: boolean) {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: telefon ? q.includes('max-width') : false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
  }))
}

function Liste({ secili = 0 }: { secili?: number }) {
  const [cur, setCur] = useState('tum')
  return (
    <PageFrame className="page dui-listpage dui-ritim" baslik="Kalemler">
      <Segmented label="Para birimi" value={cur} onChange={setCur} options={[{ value: 'tum', label: 'Tümü' }, { value: 'usd', label: 'USD' }]} />
      <output data-testid="durum">{cur}</output>
      <TelefonAraci className="dui-ritim__kpi">KPI özeti</TelefonAraci>
      <SelectionBar
        count={secili}
        actions={[
          { key: 'ana', label: 'Toplu analiz', enabled: true, primary: true },
          { key: 'k', label: 'Kaydet', enabled: true },
          { key: 'kar', label: 'Karşılaştır', enabled: false, reason: 'En az 2 kalem seçin' },
        ]}
        onClear={() => {}}
      />
      <ListFooter hints={[]} count="12 kalem" />
    </PageFrame>
  )
}

function TumunuKur() {
  const liste = useContext(TelefonListeContext)
  const kur = liste?.setTumunuSec
  useLayoutEffect(() => {
    kur?.(() => {})
  }, [kur])
  return null
}

function blokCss() {
  const css = readFileSync(resolve(__dirname, '../ui/mobil.css'), 'utf8')
  const bas = css.indexOf('Tur 86: telefon liste')
  return css.slice(bas, css.indexOf('@media print', bas))
}

function oran(a: string, b: string) {
  const L = (h: string) => {
    const k = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    return 0.2126 * k[0]! + 0.7152 * k[1]! + 0.0722 * k[2]!
  }
  const [u, d] = [L(a), L(b)].sort((x, y) => y - x)
  return (u! + 0.05) / (d! + 0.05)
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.className = ''
})

describe('Tur 86 telefon liste', () => {
  it('üst alan tek satır: arama yuvası, Filtre, ⋯; KPI ⋯ sayfasına gider', () => {
    ekran(true)
    render(<Liste />)
    const serit = screen.getByTestId('telefon-serit')
    expect(serit.querySelector('[data-yuva="telefon-arama"]')).toBeTruthy()
    expect(screen.getByTestId('telefon-filtre-ac').textContent).toBe('Filtre')
    expect(screen.getByTestId('telefon-araclar').textContent).toContain('KPI özeti')
  })

  it('segment sayfadan kalkar, Filtre sayfasında aynı durumu değiştirir; seçili etiket × ile kalkar', () => {
    ekran(true)
    render(<Liste />)
    expect(screen.queryByRole('radiogroup', { name: 'Para birimi' })).toBeNull()
    fireEvent.click(screen.getByTestId('telefon-filtre-ac'))
    fireEvent.click(screen.getByRole('button', { name: 'USD' }))
    expect(screen.getByTestId('durum').textContent).toBe('usd')
    expect(screen.getByTestId('telefon-filtre-ac').textContent).toBe('Filtre · 1')
    fireEvent.click(screen.getByRole('button', { name: 'Para birimi USD süzgecini kaldır' }))
    expect(screen.getByTestId('durum').textContent).toBe('tum')
    expect(screen.getByTestId('telefon-filtre-ac').textContent).toBe('Filtre')
  })

  it('tablo yokken sayı uydurulmaz: "Sonuçları göster"', () => {
    ekran(true)
    render(<Liste />)
    fireEvent.click(screen.getByTestId('telefon-filtre-ac'))
    expect(screen.getByRole('button', { name: 'Sonuçları göster' })).toBeTruthy()
  })

  it('seçim kipi: "n seçili", gövde sınıfı, iki açık eylem üstte; kapalı eylemin nedeni ⋯ içinde yazılı', () => {
    ekran(true)
    render(<Liste secili={1} />)
    expect(screen.getByTestId('secim-bas').textContent).toContain('1 seçili')
    expect(document.body.classList.contains('dui-secim-kipi')).toBe(true)
    const cubuk = screen.getByTestId('secim-eylemler')
    expect(cubuk.textContent).toContain('Toplu analiz')
    expect(cubuk.textContent).toContain('Kaydet')
    expect(cubuk.textContent).not.toContain('Karşılaştır')
    fireEvent.click(screen.getByTestId('secim-diger'))
    expect(screen.getByTestId('secim-neden-kar').textContent).toBe('En az 2 kalem seçin')
  })

  it('alt şeritte sonuç yuvası var; 66 px ve 30 px kuralları yalnız telefon bloğunda', () => {
    ekran(true)
    render(<Liste />)
    expect(screen.getByTestId('liste-alt-ozet')).toBeTruthy()
    const css = readFileSync(resolve(__dirname, '../ui/mobil.css'), 'utf8')
    const bas = css.indexOf('Tur 86: telefon liste')
    const blok = css.slice(bas, css.indexOf('@media print', bas))
    expect(blok).toContain('@media screen and (max-width: 767px)')
    expect(blok).toMatch(/height: 66px/)
    expect(blok).toMatch(/--dui-listfoot-h: 30px/)
    expect(blok).toMatch(/\.dui-tel-secim-cubuk \{[^}]*height: 64px/)
  })

  it('görünüm seçici Filtre değildir: yerinde kalır, sayılmaz, etiketi çıkmaz', () => {
    ekran(true)
    function Gorunum() {
      const [v, setV] = useState('grup')
      return (
        <PageFrame className="page dui-listpage dui-ritim" baslik="Açık">
          <Segmented label="Görünüm" gorunumSecici value={v} onChange={setV} options={[{ value: 'duz', label: 'Düz liste' }, { value: 'grup', label: 'Tedarikçiye göre' }]} />
        </PageFrame>
      )
    }
    render(<Gorunum />)
    expect(screen.getByRole('radiogroup', { name: 'Görünüm' })).toBeTruthy()
    expect(screen.getByTestId('telefon-filtre-ac').textContent).toBe('Filtre')
    expect(screen.queryByRole('button', { name: /süzgecini kaldır/ })).toBeNull()
  })

  it('seçim çubuğu: alt menü ve şeritler gövde sınıfıyla gizli, çubuk tek satır 64 px, seç düğmesi yalnız görüneni vaat eder', () => {
    ekran(true)
    function Secimli() {
      return (
        <PageFrame className="page dui-listpage dui-ritim" baslik="Kalemler">
          <TumunuKur />
          <SelectionBar count={2} actions={[{ key: 'a', label: 'Analiz', enabled: true, primary: true }]} onClear={() => {}} />
        </PageFrame>
      )
    }
    render(<Secimli />)
    expect(document.body.classList.contains('dui-secim-kipi')).toBe(true)
    expect(screen.getByTestId('secim-tumu').textContent).toBe('Görünenleri seç')
    const b = blokCss()
    expect(b).toMatch(/body\.dui-secim-kipi \.dui-thumbbar[^{]*\{ display: none; \}/)
    expect(b).toMatch(/\.dui-tel-secim-cubuk \{[^}]*height: 64px[^}]*display: flex/)
    expect(b).not.toMatch(/\.dui-tel-secim-cubuk \{[^}]*flex-wrap/)
  })

  it('satır düzeni: 66 px, ad + değer üstte, ayrıntı altta; grup satırı kırpılmaz; sayfalama akışta', () => {
    const b = blokCss()
    expect(b).toMatch(/\.dui-table--tel2 \.dui-table__row:not\(\.dui-table__row--head\) \{[^}]*height: 66px/)
    expect(b).toMatch(/__cell--ph-title \{ grid-area: 1 \/ 1 \/ 2 \/ 3;/)
    expect(b).toMatch(/__cell--ph-value \{ grid-area: 1 \/ 3 \/ 2 \/ 4;/)
    expect(b).toMatch(/__cell--ph-alt \{ grid-area: 2 \/ 1 \/ 3 \/ 2;/)
    expect(b).toMatch(/\.dui-table--tel2 \.dui-table__tam-ic \{ position: static; max-width: 100%/)
    expect(b).toMatch(/\.dui-listpage \.dui-sayfalama \{ position: static; \}/)
  })

  it('kapalı düğme okunur: saydamlık yok ve renk 4,5:1 üstü (açık ve koyu tema), neden yazılı', () => {
    const b = blokCss()
    const kural = b.match(/([^}]*\.dui-tel-secim-menu__oge:disabled[^{]*)\{ opacity: 1; color: var\(--dui-color-text-2\); \}/)
    expect(kural).not.toBeNull()
    for (const s of ['.dui-tel-secenek:disabled', '.dui-tf-alanbtn:disabled', '.dui-btn:disabled']) expect(kural![1]).toContain(s)
    const tok = readFileSync(resolve(__dirname, '../ui/tokens.css'), 'utf8')
    const renkler = (ad: string) => [...tok.matchAll(new RegExp(`--dui-color-${ad}: (#[0-9a-f]{6})`, 'g'))].map((m) => m[1]!)
    const y = renkler('text-2'), z = renkler('surface')
    expect(y.length).toBeGreaterThanOrEqual(2)
    y.forEach((c, i) => expect(oran(c, z[i]!)).toBeGreaterThanOrEqual(4.5))
    ekran(true)
    render(<Liste secili={1} />)
    fireEvent.click(screen.getByTestId('secim-diger'))
    expect((screen.getByTestId('secim-neden-kar').closest('button') as HTMLButtonElement).disabled).toBe(true)
  })

  it('768 ve üstünde eski düzen: şerit yok, segment yerinde', () => {
    ekran(false)
    render(<Liste />)
    expect(screen.queryByTestId('telefon-serit')).toBeNull()
    expect(screen.getByRole('radiogroup', { name: 'Para birimi' })).toBeTruthy()
    expect(screen.getByText('KPI özeti').closest('[data-testid="telefon-araclar"]')).toBeNull()
  })
})
