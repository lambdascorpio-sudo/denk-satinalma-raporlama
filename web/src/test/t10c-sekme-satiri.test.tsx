/**
 * Tur 10 T10C — sekme satırı (ui/TabStrip): sayı kendi biriminde, bilinmeyen "veri yok"; sığmayan sekmeler "+N" menüsünde,
 * seçili sekme hep görünür; sağ eylem yuvası. Fixture UYDURMA. (Yazan ajanın kendi testi — kanıt sayılmaz.)
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { TabStrip, type TabStripItem } from '../ui'
import { happyHandler, mockServer, renderApp } from './harness'

type K = 'a' | 'b' | 'c' | 'd' | 'e'
const ITEMS: TabStripItem<K>[] = [
  { key: 'a', label: 'Birinci', count: '14 ürün' },
  { key: 'b', label: 'İkinci', count: '11 sipariş' },
  { key: 'c', label: 'Üçüncü', count: null },
  { key: 'd', label: 'Dördüncü', count: '3 kayıt' },
  { key: 'e', label: 'Beşinci', icon: 'lock', count: '4 tür' },
]

function Kap({ ilk = 'a' as K, onChange }: { ilk?: K; onChange?: (k: K) => void }) {
  const [k, setK] = useState<K>(ilk)
  return (
    <TabStrip
      items={ITEMS}
      active={k}
      onChange={(n) => {
        setK(n)
        onChange?.(n)
      }}
      label="Deneme"
      end={<button type="button">Excel</button>}
    />
  )
}

describe('TabStrip — ölçüm yokken', () => {
  it('hepsi görünür; sayı kendi biriminde, bilinmeyen "veri yok"; sağ eylem yuvası çizilir; ok tuşu gezer', async () => {
    render(<Kap />)
    const liste = screen.getByRole('tablist', { name: 'Deneme' })
    expect(within(liste).getAllByRole('tab')).toHaveLength(5)
    expect(screen.getByRole('tab', { name: /Birinci/ })).toHaveTextContent('14 ürün')
    expect(screen.getByRole('tab', { name: /Üçüncü/ })).toHaveTextContent('veri yok')
    expect(screen.queryByTestId('sekme-arti')).toBeNull()
    expect(screen.getByRole('button', { name: 'Excel' })).toBeInTheDocument()
    screen.getByRole('tab', { name: /Birinci/ }).focus()
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: /İkinci/ })).toHaveAttribute('aria-selected', 'true')
  })
})

describe('TabStrip — dar alan: "+N"', () => {
  let offset: PropertyDescriptor | undefined
  let client: PropertyDescriptor | undefined
  beforeEach(() => {
    offset = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetWidth')
    client = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')
    Object.defineProperty(HTMLElement.prototype, 'offsetWidth', {
      configurable: true,
      get(this: HTMLElement) {
        return this.dataset.olcu === 'sekme' ? 100 : this.dataset.olcu === 'arti' ? 30 : 0
      },
    })
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true,
      get(this: Element) {
        return this.classList.contains('dui-tabstrip__tabs') ? 300 : 0
      },
    })
  })
  afterEach(() => {
    if (offset) Object.defineProperty(HTMLElement.prototype, 'offsetWidth', offset)
    if (client) Object.defineProperty(Element.prototype, 'clientWidth', client)
  })

  it('sığan kadar sekme + "+N"; seçili sekme sığmıyorsa son görünenin yerine geçer; menüden seçilir', async () => {
    const onChange = vi.fn()
    render(<Kap ilk="d" onChange={onChange} />)
    // 300 px: 2 × 100 + (30 + 8) sığar, üçüncü sığmaz → 2 görünür; seçili "d" ikincinin yerine
    const gorunen = within(screen.getByRole('tablist')).getAllByRole('tab').map((t) => t.getAttribute('data-sekme'))
    expect(gorunen).toEqual(['a', 'd'])
    const arti = screen.getByTestId('sekme-arti')
    expect(arti).toHaveTextContent('+3')
    await userEvent.click(arti)
    const menu = screen.getByRole('menu')
    expect(within(menu).getAllByRole('menuitem').map((m) => m.textContent)).toEqual(['İkinci11 sipariş', 'Üçüncüveri yok', 'Beşinci4 tür'])
    await userEvent.click(within(menu).getByRole('menuitem', { name: /Beşinci/ }))
    expect(onChange).toHaveBeenCalledWith('e')
    expect(screen.queryByRole('menu')).toBeNull()
    expect(within(screen.getByRole('tablist')).getAllByRole('tab').map((t) => t.getAttribute('data-sekme'))).toEqual(['a', 'e'])
  })
})

describe('Teklifler — durum çipi kaldırılınca liste başa döner (T10B2 kapsam dışı notu)', () => {
  it('2. sayfa yüklüyken "Durum" çipi kaldırılır → sonraki istek page=1 ve durumsuz', async () => {
    const grup = (i: number) => ({ key: `G${i}`, company_name: 'Firma', product_name: `Ürün ${i}`, status: 'computed', quote_count: 2, currency: 'TRY', min_price: 1, max_price: 2, overpaid: 0 })
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/quotes/comparisons') {
        const page = Number(url.searchParams.get('page') ?? '1')
        return { status: 200, body: { total: 300, page, page_size: 200, data: Array.from({ length: page === 1 ? 200 : 100 }, (_, i) => grup((page - 1) * 200 + i)), basis: {} } }
      }
      return happyHandler(url, init)
    })
    renderApp('/teklifler?durum=fark_var')
    const alt = await screen.findByTestId('liste-alt-cubuk')
    await waitFor(() => expect(alt).toHaveTextContent('200 / 300 grup'))
    await userEvent.click(within(alt).getByRole('button', { name: /Sonraki 200 grubu yükle/ }))
    await waitFor(() => expect(alt).toHaveTextContent('300 / 300 grup'))
    const once = calls.length
    await userEvent.click(screen.getByRole('button', { name: 'Durum süzgecini kaldır' }))
    await waitFor(() => {
      const sonraki = calls.slice(once).filter((c) => c.path === '/api/quotes/comparisons')
      expect(sonraki.length).toBeGreaterThan(0)
      expect(sonraki[0]!.search).toContain('page=1')
      expect(sonraki[0]!.search).not.toContain('status=')
    })
    await waitFor(() => expect(screen.getByTestId('liste-alt-cubuk')).toHaveTextContent('200 / 300 grup'))
  })
})
