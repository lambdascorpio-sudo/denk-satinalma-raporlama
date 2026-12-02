import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { FilterBar, MoreMenu, gizlenecekCipler } from '../ui'
import { ADMIN, happyHandler, mockServer, renderApp } from './harness'

/**
 * Tur 6 H6 — süzgeç çubuğu tek satır (geri bildirim, KAPI kararları 1–5):
 * sabit yükseklik · sığmayan çip "+N" · kilitli çip hep görünür · Temizle yalnız kaldırılabilir çip varken ·
 * Görünümler + Bağlantıyı kopyala tek "⋯" menüsünde (klavye, aria).
 */
const cssOku = (f: string) => readFileSync(resolve(__dirname, '../ui', f), 'utf8')

describe('gizlenecekCipler (saf hesap)', () => {
  const temel = { gap: 10, moreW: 40, tailW: 60 }
  it('hepsi sığıyorsa hiçbiri gizlenmez, "+N" yeri ayrılmaz', () => {
    // 3×100 + tail 60 + 3 boşluk×10 = 390
    expect(gizlenecekCipler({ ...temel, widths: [100, 100, 100], pinned: [false, false, false], avail: 390 })).toEqual(new Set())
  })
  it('sığmayanlar SONDAN gizlenir ve "+N" genişliği ayrılır', () => {
    // 2 çip + more + tail: 200+40+60+3×10 = 330 ≤ 389; 3 çip + tail = 390 > 389
    expect(gizlenecekCipler({ ...temel, widths: [100, 100, 100], pinned: [false, false, false], avail: 389 })).toEqual(new Set([2]))
    expect(gizlenecekCipler({ ...temel, widths: [100, 100, 100], pinned: [false, false, false], avail: 150 })).toEqual(new Set([0, 1, 2]))
    // "+N" yeri ayrılmasa 2 çip + kuyruk (280) 300'e sığardı; "+N" ile 330 > 300 → yalnız 1 çip
    expect(gizlenecekCipler({ ...temel, widths: [100, 100, 100], pinned: [false, false, false], avail: 300 })).toEqual(new Set([1, 2]))
  })
  it('kilitli (pinned) çip asla gizlenmez ve yeri önce ayrılır', () => {
    const g = gizlenecekCipler({ ...temel, widths: [100, 150, 100, 100], pinned: [false, true, false, false], avail: 400 })
    // sabit 150 + tail 60; 1 çip + more: 150+60+100+40+3×10 = 380 ≤ 400; 2 çip: 480 > 400
    expect(g).toEqual(new Set([2, 3]))
    expect(g.has(1)).toBe(false)
  })
  it('genişlik ölçülemiyorsa (jsdom, 0) hiçbir çip gizlenmez', () => {
    expect(gizlenecekCipler({ ...temel, widths: [100, 100], pinned: [false, false], avail: 0 })).toEqual(new Set())
  })
})

// ── Ölçülü FilterBar: jsdom'da yerleşim yok → genişlikler data-w'den, kap genişliği değişkenden ──────────────
let kapGenislik = 500
let roCb: (() => void) | null = null
function olcumKur() {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const w = this.matches('[data-fbar-slot]')
      ? Number((this.firstElementChild as HTMLElement | null)?.dataset.w ?? 0)
      : this.matches('.dui-fbar__more')
        ? 40
        : this.matches('.dui-fbar__tail')
          ? 60
          : 0
    return { width: w, height: 32, x: 0, y: 0, top: 0, left: 0, right: w, bottom: 32, toJSON: () => ({}) } as DOMRect
  })
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (this: HTMLElement) {
    return this.classList.contains('dui-fbar__items') ? kapGenislik : 0
  })
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(cb: () => void) {
        roCb = cb
      }
      observe() {}
      disconnect() {}
    },
  )
}
afterEach(() => {
  vi.unstubAllGlobals()
  kapGenislik = 500
  roCb = null
})

const cip = (ad: string, w: number) => <span data-w={w}>{ad}</span>

describe('FilterBar tek satır: "+N" genişliğe göre', () => {
  it('sığmayan çipler tek "+N"de; kilitli çip hep görünür; tıklanınca onMore; genişlik büyüyünce yeniden hesap', () => {
    olcumKur()
    const onMore = vi.fn()
    render(
      <FilterBar
        lead={<button type="button">Giriş</button>}
        chips={[
          { key: 'a', node: cip('A', 150) },
          { key: 'b', node: cip('B', 150) },
          { key: 'k', node: cip('Kilit', 150), pinned: true },
          { key: 'c', node: cip('C', 150) },
          { key: 'd', node: cip('D', 150) },
        ]}
        tail={<button type="button">Temizle</button>}
        onMore={onMore}
        moreLabel={(n) => `${n} süzgeç daha`}
      />,
    )
    // avail 500: sabit (kilit 150 + kuyruk 60) + 1 çip 150 + more 40 = 400 ≤ 500; 2 çip = 550 > 500
    const gorunen = () => [...document.querySelectorAll('[data-fbar-slot]:not(.dui-fbar__slot--gizli)')].map((e) => e.textContent)
    expect(gorunen()).toEqual(['A', 'Kilit'])
    const more = screen.getByRole('button', { name: '3 süzgeç daha' })
    expect(more).toHaveTextContent('+3')
    // sıra: çipler → +N → Temizle (aynı satırda, kap içinde)
    const kap = document.querySelector('.dui-fbar__items') as HTMLElement
    expect([...kap.children].map((e) => e.className.split(' ').pop())).toEqual([
      'dui-fbar__slot',
      'dui-fbar__slot--gizli',
      'dui-fbar__slot',
      'dui-fbar__slot--gizli',
      'dui-fbar__slot--gizli',
      'dui-fbar__more',
      'dui-fbar__tail',
    ])
    fireEvent.click(more)
    expect(onMore).toHaveBeenCalledOnce()
    // genişlik değişti → yeniden ölç: hepsi sığar, "+N" kalkar
    kapGenislik = 2000
    act(() => roCb?.())
    expect(gorunen()).toEqual(['A', 'B', 'Kilit', 'C', 'D'])
    expect(screen.queryByRole('button', { name: /süzgeç daha/ })).toBeNull()
    // daralınca yeniden "+N" (hiç kaldırılabilir çip sığmıyor → hepsi +N; kilit kalır)
    kapGenislik = 300
    act(() => roCb?.())
    expect(gorunen()).toEqual(['Kilit'])
    expect(screen.getByRole('button', { name: '4 süzgeç daha' })).toBeInTheDocument()
  })

  it('CSS: çubuk ≥768 sabit yükseklik (--dui-filter-h), tek satır, kaydırma yok; çip ≤200 px; eski "ilk iki çip" kuralı yok', () => {
    const ui = cssOku('ui.css')
    expect(ui).toMatch(/@media \(min-width: 768px\) \{\s*\.dui-filterbar \{\s*height: var\(--dui-filter-h\);\s*flex-wrap: nowrap;/)
    expect(ui).toMatch(/\.dui-fbar > \.dui-fbar__items \{\s*flex-wrap: nowrap;\s*overflow: hidden;/)
    // Tur 77: kaldırılabilir çipin tavanı uzun değeri taşır (200 px'te değere 0 px kalıyordu); kilitli çip aynı
    expect(ui).toMatch(/\.dui-fbar \.dui-dchip \{\s*max-width: 400px;/)
    expect(ui).toMatch(/\.dui-fbar \.dui-chip-lock > \.dui-chip \{\s*max-width: 200px;/)
    expect(ui).not.toMatch(/nth-child\(n \+ 3 of \.dui-dchip\)/)
    expect(cssOku('tokens.css')).toMatch(/--dui-filter-h:\s*40px/) // Mesaj 10: etkin süzgeç satırı 40
  })
})

describe('Süzgeç çubuğu (kabuk): Temizle, çip ipucu', () => {
  it('Temizle çiplerle aynı satırda küçük metin düğmesi; uzun değerin tam metni ipucunda', async () => {
    mockServer(happyHandler)
    renderApp('/ozet?firma=3&yil=2026')
    const firma = await screen.findByRole('button', { name: 'Firma: UC — Üç A.Ş.' })
    const temizle = screen.getByRole('button', { name: 'Temizle' })
    expect(temizle).toHaveClass('dui-fbar__clear')
    expect(temizle.closest('.dui-fbar__items')).toBe(firma.closest('.dui-fbar__items'))
    expect(firma.closest('.dui-dchip')).toHaveAttribute('title', 'Firma: UC — Üç A.Ş.')
  })

  it('yalnız kilitli çip (tek firmaya yetkili izleyici) varken Temizle YOK', async () => {
    mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: { ...ADMIN, id: 2, username: 'izleyici', role: 'viewer' } }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: [{ id: 3, name: 'Üç A.Ş.', code: 'UC' }] }
      return happyHandler(url, init)
    })
    renderApp('/ozet?firma=3')
    expect(await screen.findByTestId('firma-kilit')).toHaveAttribute('title', expect.stringContaining('Firma: UC — Üç A.Ş. · yetki'))
    expect(screen.queryByRole('button', { name: 'Temizle' })).toBeNull()
  })
})

describe('"⋯" Daha fazla menüsü', () => {
  function kur() {
    const kopya = vi.fn()
    render(
      <MoreMenu
        items={[
          { key: 'g', label: 'Görünümler', icon: 'layers', hint: 'Aylık', submenu: { title: 'Kayıtlı görünümler', render: () => <p>liste</p> } },
          { key: 'b', label: 'Bağlantıyı kopyala', icon: 'link', onSelect: kopya },
        ]}
      />,
    )
    return { kopya, tetik: screen.getByRole('button', { name: 'Daha fazla' }) }
  }

  it('aria + klavye: açılınca ilk öğe odakta, ↑↓ Home End, → alt menü, Esc geri ve kapat', async () => {
    const user = userEvent.setup()
    const { tetik } = kur()
    expect(tetik).toHaveAttribute('aria-haspopup', 'menu')
    expect(tetik).toHaveAttribute('aria-expanded', 'false')
    await user.click(tetik)
    expect(tetik).toHaveAttribute('aria-expanded', 'true')
    const menu = screen.getByRole('menu', { name: 'Daha fazla' })
    const [gor, bag] = within(menu).getAllByRole('menuitem')
    expect(gor).toHaveAccessibleName(/Görünümler\s*Aylık/)
    expect(gor).toHaveAttribute('aria-haspopup', 'dialog')
    await waitFor(() => expect(gor).toHaveFocus())
    await user.keyboard('{ArrowDown}')
    expect(bag).toHaveFocus()
    await user.keyboard('{ArrowDown}')
    expect(gor).toHaveFocus() // döner
    await user.keyboard('{End}')
    expect(bag).toHaveFocus()
    await user.keyboard('{Home}')
    expect(gor).toHaveFocus()
    await user.keyboard('{ArrowRight}')
    const alt = await screen.findByRole('dialog', { name: 'Kayıtlı görünümler' })
    expect(within(alt).getByText('liste')).toBeInTheDocument()
    await waitFor(() => expect(within(alt).getByRole('button', { name: 'Geri: Daha fazla' })).toHaveFocus())
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.getByRole('menuitem', { name: /Görünümler/ })).toHaveFocus())
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).toBeNull()
    expect(tetik).toHaveFocus()
  })

  it('Bağlantıyı kopyala: Enter ile seçilir, menü kapanır, odak düğmeye döner', async () => {
    const user = userEvent.setup()
    const { tetik, kopya } = kur()
    await user.click(tetik)
    await user.keyboard('{ArrowDown}{Enter}')
    expect(kopya).toHaveBeenCalledOnce()
    expect(screen.queryByRole('menu')).toBeNull()
    expect(tetik).toHaveFocus()
  })

  it('kabukta: ayrı "Görünümler"/"Bağlantıyı kopyala" düğmesi yok; ⋯ ile kopyalanır ve duyurulur', async () => {
    const user = userEvent.setup()
    const yaz = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: yaz }, configurable: true })
    mockServer(happyHandler)
    renderApp('/ozet?yil=2026')
    await screen.findByTestId('kpi-list')
    // Mesaj 10: "⋯" süzgeç satırında değil — sayfa satırının sağında; yuvayı çizmeyen sayfada (Özet) üst çubukta
    const bar = document.querySelector('.dui-topbar__actions') as HTMLElement
    expect(bar).not.toBeNull()
    expect(within(bar).queryByRole('button', { name: /Görünümler|Bağlantıyı kopyala/ })).toBeNull()
    await user.click(within(bar).getByRole('button', { name: 'Daha fazla' }))
    await user.click(screen.getByRole('menuitem', { name: 'Bağlantıyı kopyala' }))
    expect(yaz).toHaveBeenCalledWith(window.location.href)
    await waitFor(() => expect(within(bar).getByRole('status')).toHaveTextContent('Bağlantı kopyalandı'))
  })
})
