import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { Bilgi, Card, CellStack, DataTable, DecisionHeader, FindingRow, InsightBlock, KpiStrip, type InsightRow } from '../ui'

/**
 * Tur 22-A (mesaj18 yazı bütçesi): (i) bilgi seviyesi — klavye (Tab · Enter · Esc), üzerine gelme, dışarı tıklama,
 * telefonda alt sayfa; dayanak metni SİLİNMEZ, (i) içinde aynen durur. Varsayılan görünümde yardımcı satır yok.
 */

function ekran(genislik: 'telefon' | 'masaustu') {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: genislik === 'telefon' ? q.includes('max-width') : false,
    media: q,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }))
}
afterEach(() => vi.unstubAllGlobals())

describe('Bilgi (i) — klavye ve açılır kutu', () => {
  it('Tab odakla açar, Esc kapatır ve odak düğmede kalır; Enter sabitler, ikinci Enter kapatır', async () => {
    ekran('masaustu')
    const u = userEvent.setup()
    render(
      <>
        <button type="button">önce</button>
        <Bilgi label="Harcama: dayanak" testId="b">
          Termin ve miktar birlikte.
        </Bilgi>
      </>,
    )
    const btn = screen.getByRole('button', { name: 'Harcama: dayanak' })
    expect(screen.queryByTestId('b')).toBeNull() // kapalıyken metin yok (varsayılan görünüm = sayı + etiket)
    await u.tab()
    await u.tab()
    expect(btn).toHaveFocus()
    expect(btn).toHaveAttribute('aria-expanded', 'true')
    const panel = screen.getByTestId('b')
    expect(panel).toHaveTextContent('Termin ve miktar birlikte.')
    expect(panel).toHaveAttribute('role', 'dialog')
    expect(btn.getAttribute('aria-controls')).toBe(panel.id)
    await u.keyboard('{Escape}')
    expect(screen.queryByTestId('b')).toBeNull()
    expect(btn).toHaveFocus()
    await u.keyboard('{Enter}')
    expect(btn).toHaveAttribute('data-hal', 'sabit')
    expect(screen.getByTestId('b')).toBeInTheDocument()
    await u.keyboard('{Enter}')
    expect(screen.queryByTestId('b')).toBeNull()
  })

  it('Esc yalnız (i)yi kapatır: alttaki katmanın (çekmece) Esc dinleyicisine ulaşmaz', async () => {
    ekran('masaustu')
    const cekmeceEsc = vi.fn()
    const dinle = (e: KeyboardEvent) => e.key === 'Escape' && cekmeceEsc()
    document.addEventListener('keydown', dinle)
    try {
      render(<Bilgi label="Kapsam">Kapsam metni</Bilgi>)
      fireEvent.click(screen.getByRole('button', { name: 'Kapsam' }))
      expect(screen.getByRole('dialog')).toHaveTextContent('Kapsam metni')
      fireEvent.keyDown(document, { key: 'Escape' })
      expect(screen.queryByRole('dialog')).toBeNull()
      expect(cekmeceEsc).not.toHaveBeenCalled()
    } finally {
      document.removeEventListener('keydown', dinle)
    }
  })

  it('üzerine gelme geçici açar, ayrılınca kapanır; tıklama sabitler; dışarı tıklama kapatır', async () => {
    ekran('masaustu')
    vi.useFakeTimers()
    try {
      render(
        <>
          <span data-testid="disari">dışarı</span>
          <Bilgi label="Tanım">Tanım metni</Bilgi>
        </>,
      )
      const btn = screen.getByRole('button', { name: 'Tanım' })
      fireEvent.mouseEnter(btn)
      expect(btn).toHaveAttribute('data-hal', 'gecici')
      fireEvent.mouseLeave(btn)
      act(() => vi.advanceTimersByTime(200))
      expect(screen.queryByRole('dialog')).toBeNull()
      fireEvent.click(btn)
      expect(btn).toHaveAttribute('data-hal', 'sabit')
      fireEvent.mouseLeave(btn)
      act(() => vi.advanceTimersByTime(200))
      expect(screen.getByRole('dialog')).toBeInTheDocument() // sabit: ayrılınca kapanmaz
      fireEvent.mouseDown(screen.getByTestId('disari'))
      expect(screen.queryByRole('dialog')).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })

  it('panel içindeki tıklama ataya kabarmaz (tablo satırı açılmaz)', () => {
    ekran('masaustu')
    const satir = vi.fn()
    render(
      <div onClick={satir} role="presentation">
        <Bilgi label="Satır bilgisi">Ayrıntı</Bilgi>
      </div>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Satır bilgisi' }))
    fireEvent.click(screen.getByRole('dialog'))
    expect(satir).not.toHaveBeenCalled()
  })

  it('telefon: odak açmaz, dokunuş alt sayfa açar (örtü + Kapat); örtüye dokunma kapatır', () => {
    ekran('telefon')
    render(<Bilgi label="Dayanak">Telefon metni</Bilgi>)
    const btn = screen.getByRole('button', { name: 'Dayanak' })
    fireEvent.focus(btn)
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(btn)
    const panel = screen.getByRole('dialog')
    expect(panel).toHaveClass('dui-bilgi__panel--sayfa')
    expect(screen.getByRole('button', { name: 'Kapat' })).toBeInTheDocument()
    fireEvent.mouseDown(document.querySelector('.dui-bilgi__scrim') as Element)
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('ui katmanı: Bilgi iş alanı kelimesi içermez', () => {
    const src = readFileSync(resolve(__dirname, '../ui/Bilgi.tsx'), 'utf8')
    expect(src).not.toMatch(/satınalma|satinalma|ürün|urun|tedarikçi|tedarikci|sipariş|siparis|firma/i)
  })
})

describe('Yazı bütçesi kuralları (bileşen düzeyi)', () => {
  it('KPI kartı: bağlam satırı (i) içinde; yalnız kritik kartta görünür (istisna)', () => {
    ekran('masaustu')
    render(
      <KpiStrip
        cards={[
          { id: 'a', label: 'Aktif', value: '8', unit: 'adet', context: 'dönemde en az 1 kayıt' },
          { id: 'k', label: 'Tek kaynak', value: '53', unit: 'adet', context: '3’ü A sınıfında', critical: true },
        ]}
      />,
    )
    expect(screen.getByTestId('kpi-a')).not.toHaveTextContent('dönemde en az 1 kayıt')
    fireEvent.click(screen.getByRole('button', { name: 'Aktif: açıklama' }))
    expect(screen.getByTestId('kpi-a-bilgi')).toHaveTextContent('dönemde en az 1 kayıt')
    expect(screen.getByTestId('kpi-k')).toHaveTextContent('3’ü A sınıfında')
  })

  it('Kart: kısa etiket görünür; uzun alt başlık ve `info` başlıktaki (i) içinde', () => {
    render(
      <>
        <Card title="Birimli" sub="Mn TRY · KDV hariç">
          x
        </Card>
        <Card title="Açıklamalı" sub="zincir endeks · ilk ay = 100 · para birimi başına" info="ek dayanak">
          y
        </Card>
      </>,
    )
    expect(screen.getByText('Mn TRY · KDV hariç')).toBeInTheDocument()
    expect(screen.queryByText(/zincir endeks/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Açıklamalı: açıklama' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('zincir endeks · ilk ay = 100 · para birimi başına')
    expect(screen.getByRole('dialog')).toHaveTextContent('ek dayanak')
  })

  it('Karar cümlesi: kural varsayılan görünümde yok, (i) içinde aynen', () => {
    render(<DecisionHeader title="T" parts={['Cümle.']} rule="Cümle kurala göre yazılır." />)
    expect(screen.getByTestId('karar-cumlesi')).toHaveTextContent('Cümle.')
    expect(screen.queryByText('Cümle kurala göre yazılır.')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Cümle kuralı' }))
    expect(screen.getByTestId('karar-kurali')).toHaveTextContent('Cümle kurala göre yazılır.')
  })

  it('Tablo satırı: 0 yardımcı satır — hücre alt bilgisi (i) içinde; tablo dışında iki satır kalır', () => {
    render(
      <>
        <DataTable
          rows={[{ id: 1 }]}
          rowKey={(r) => String(r.id)}
          label="Tablo"
          columns={[{ key: 'a', header: 'Ad', cell: () => <CellStack primary="Kalem A" secondary="12 kayıttan" />, info: 'Ad sütunu tanımı' }]}
        />
        <CellStack primary="Dışarıda" secondary="alt satır" />
      </>,
    )
    const grid = screen.getByRole('grid', { name: 'Tablo' })
    expect(grid.querySelector('.dui-cellstack__sub')).toBeNull()
    expect(grid).not.toHaveTextContent('12 kayıttan')
    fireEvent.click(screen.getByRole('button', { name: 'Kalem A: ayrıntı' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('12 kayıttan')
    fireEvent.keyDown(document, { key: 'Escape' })
    fireEvent.click(screen.getByRole('button', { name: 'Ad: tanım' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('Ad sütunu tanımı')
    expect(screen.getByText('alt satır')).toHaveClass('dui-cellstack__sub')
  })

  it('İçgörü: sayı nötr, renk yalnız 8 px işarette; ilk 3 + Tümü (N)', () => {
    const r = (key: string, tone: InsightRow['tone']): InsightRow => ({ key, tone, sentence: `S ${key}`, value: 1, unit: 'gün', impact_try: null, ratio: null, basis: 'b', status: 'hesaplandi' })
    render(<InsightBlock rows={[r('a', 'kotu'), r('b', 'dikkat'), r('c', 'notr'), r('d', 'iyi')]} />)
    const rows = screen.getAllByRole('listitem')
    expect(rows).toHaveLength(3)
    expect(rows[0]?.querySelector('.dui-isaret--kotu')).not.toBeNull()
    expect(rows[1]?.querySelector('.dui-isaret--dikkat')).not.toBeNull()
    // değer hücresi ton sınıfı taşımaz (renk CSS'te nötr — ui.css `.dui-insight__value`)
    expect(rows[0]?.querySelector('.dui-insight__value')?.className).toBe('dui-insight__value dui-num')
    expect(screen.getByRole('button', { name: 'Tümü (4)' })).toBeInTheDocument()
    const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
    const kural = /\.dui-insight__value \{[^}]*\}/.exec(css)?.[0] ?? ''
    expect(kural).toContain('color: var(--dui-color-text)')
  })

  it('Bulgu satırı: bulgu yoksa "her şey normal" metni görünmez (yalnız ekran okuyucuya)', () => {
    render(<FindingRow sentence={null} />)
    const c = screen.getByTestId('bulgu-cumle')
    expect(c.querySelector('.dui-sr')).toHaveTextContent('Bu süzgeçte öne çıkan bulgu yok.')
  })
})
