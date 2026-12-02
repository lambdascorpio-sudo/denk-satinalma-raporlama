/** Tur 83-H (karar, ~1900 px: "alt tablonun başlıkları değerle hizalı değil; açılan grubun nerede başlayıp bittiği belli
 *  değil"): Teklifler açılır panelindeki alt tablo başlığı hücreyle AYNI ızgara ve AYNI hiza sınıfıyla çizilir; başlık hizası
 *  panelde sütun türünden (genel "başlık ortalı" kuralı geniş izde başlığı değerden koparıyordu); açık satır ve açılan
 *  bölüm grup kabı sınıflarıyla tek blok. Uydurma veri; ağ sahte. */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { ADMIN, mockServer, renderApp } from './harness'
import { DataTable, type Column } from '../ui'

const css = readFileSync(join(__dirname, '..', 'ui', 'ui.css'), 'utf8')
/** başlık ↔ hücre hizasını belirleyen sınıflar */
const HIZA = /^(dui-table__cell--end|dui-table__cell--orta|dui-hiza-sol|dui-tur-.+)$/
const hiza = (el: Element) => [...el.classList].filter((c) => HIZA.test(c)).sort()

const q = (id: number, durum: string, price: number, ek: Record<string, unknown> = {}) => ({
  id, supplier_id: id, supplier_name: `Uyd ${id}`, price, currency: 'TRY', quote_date: '2026-03-01', durum, durum_neden: null, fark_kazanana_pct: null, bagli_siparis: [], is_winner: durum === 'kazandi', is_lowest: false, excluded_reason: null, ticari_sartlar: { odeme_kosulu: '60 GÜN' }, ...ek,
})
const grup = {
  key: 'K1', product_code: 'UYD-1', product_name: 'Uyd Ürün', product_id: 5, currency: 'TRY', quote_count: 2, supplier_count: 2, status: 'computed', link_status: 'linked', kaybeden_sayisi: 1, bagli_siparisler: [{ id: 9, order_no: 'S9' }],
}
const grup2 = { ...grup, key: 'K2', product_code: 'UYD-2', product_name: 'Uyd Öteki' }
const sunucu = () =>
  mockServer((url) => {
    if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
    if (url.pathname === '/api/quotes/comparisons') return { status: 200, body: { data: [grup, grup2], total: 2, page: 1 } }
    if (url.pathname === '/api/quotes/comparisons/K1')
      return { status: 200, body: { group: grup, quotes: [q(2, 'kaybetti', 12, { fark_kazanana_pct: 20 }), q(1, 'kazandi', 10, { bagli_siparis: [{ id: 9, order_no: 'S9' }] })], basis: {}, ayni_talep: [] } }
    if (url.pathname === '/api/orders/9/teklif-karsilastirma') return { status: 200, body: { sutunlar: [], satirlar: [], karsilastirma_var: false } }
    return undefined
  })

async function paneliAc() {
  sunucu()
  renderApp('/teklifler')
  const satir = (await screen.findByText('Uyd Ürün')).closest('[role=row]') as HTMLElement
  fireEvent.click(satir)
  const panel = await screen.findByTestId('teklif-paneli')
  const tablo = await within(panel).findByRole('grid', { name: 'Grubun teklifleri' })
  await within(tablo).findByText('Uyd 1')
  return { satir, panel, tablo }
}

describe('Teklif paneli alt tablosu: başlık değerle aynı ızgara ve hiza', () => {
  it('başlık hücresi sayısı = satır hücresi sayısı; aynı sütun şablonu; her sütunda başlık ve hücre aynı hiza sınıfı', async () => {
    const { tablo } = await paneliAc()
    const [bas, ...govde] = within(tablo).getAllByRole('row')
    const basHucre = within(bas as HTMLElement).getAllByRole('columnheader')
    expect(basHucre.map((h) => h.textContent)).toEqual(['Tedarikçi', 'Fiyat', 'Fark %', 'Vade', 'Tarih', 'Durum', 'Bağlı sipariş'])
    expect(govde.length).toBe(2)
    for (const r of govde) {
      const hucre = within(r).getAllByRole('gridcell')
      expect(hucre).toHaveLength(basHucre.length)
      expect(r.style.getPropertyValue('--dui-tpl-d')).toBe((bas as HTMLElement).style.getPropertyValue('--dui-tpl-d'))
      expect(r.style.getPropertyValue('--dui-tpl-d')).not.toBe('')
      hucre.forEach((h, i) => expect(hiza(h), basHucre[i]?.textContent ?? '').toEqual(hiza(basHucre[i] as Element)))
    }
    // tür hizası: sayı/tutar sağ, metin sol (sınıfsız), tarih/durum orta
    expect(hiza(basHucre[1] as Element)).toContain('dui-table__cell--end')
    expect(hiza(basHucre[2] as Element)).toContain('dui-table__cell--end')
    expect(hiza(basHucre[0] as Element)).toEqual([])
    expect(hiza(basHucre[3] as Element)).toEqual([])
    expect(hiza(basHucre[4] as Element)).toContain('dui-table__cell--orta')
  })

  it('panelde başlık hizası genel kuraldan (karar 2026-11-07: başlık değerle aynı hizada, tüm tablolar): panelin ayrı hiza istisnası yok', () => {
    // istisna gereksiz: genel kural artık başlığı ortalamıyor, başlık hücresi gövdeyle aynı tür hiza sınıfını taşıyor
    expect(css).not.toMatch(/\.dui-table__panel [^{]*\[role='columnheader'\]/)
    expect(css).not.toMatch(/\.dui-table__cell\[role='columnheader'\],\s*\.dui-table__cell--end\[role='columnheader'\],\s*\.dui-table__cell--orta\[role='columnheader'\] \{\s*text-align: center;/)
  })

  it('alt başlık ikincil: gömük zemin ve gölge yok, daha alçak satır', () => {
    expect(css).toMatch(/\.dui-table__panel \.dui-table \.dui-table__row--head \{\s*height: 28px;\s*background: transparent;\s*box-shadow: none;/)
  })
})

describe('Açılan bölüm grup kabında: açık satır + bölüm tek blok', () => {
  it('Teklifler: panel grup kabı sınıfıyla sarılı, açık ana satır işaretli, kapalı satır işaretsiz', async () => {
    const { satir, panel } = await paneliAc()
    const kap = panel.closest('[data-testid=tablo-satir-paneli]') as HTMLElement
    expect(kap).toHaveClass('dui-table__acilir', 'dui-table__ayrinti-satir')
    expect(satir).toHaveClass('dui-table__row--acik')
    // blok sırası: açık satır → grup kabı → sonraki ana satır
    expect(satir.nextElementSibling).toBe(kap)
    const oteki = screen.getByText('Uyd Öteki').closest('[role=row]') as HTMLElement
    expect(kap.nextElementSibling).toBe(oteki)
    expect(oteki).not.toHaveClass('dui-table__row--acik')
    fireEvent.click(satir)
    expect(satir).not.toHaveClass('dui-table__row--acik')
  })

  it('ortak DataTable dar kip satır ayrıntısı da aynı grup kabı (Teklifler dışı tüm dar tablolar)', () => {
    interface R { id: string; ad: string }
    const kolonlar: Column<R>[] = [
      { key: 'ad', header: 'Ad', cell: (r) => r.ad, compact: 'id' },
      { key: 'not', header: 'Not', cell: (r) => `not ${r.ad}`, compact: 'detail' },
    ]
    render(<DataTable rows={[{ id: 'a', ad: 'a' }]} columns={kolonlar} rowKey={(r) => r.id} label="Dar" fit fitWidth={600} />)
    const satir = screen.getByText('a').closest('[role=row]') as HTMLElement
    fireEvent.click(satir)
    expect(satir).toHaveClass('dui-table__row--acik')
    expect(screen.getByLabelText('Satır ayrıntısı').closest('[role=row]')).toHaveClass('dui-table__acilir')
  })

  it('CSS: grup çizgisi mevcut vurgu belirteciyle, bölüm altı kalın ayraç, açık satırın alt çizgisi yok', () => {
    expect(css).toMatch(/\.dui-table__row\.dui-table__row--acik \{\s*border-bottom-color: transparent;\s*box-shadow: inset 3px 0 0 var\(--dui-color-accent\);/)
    expect(css).toMatch(/\.dui-table__ayrinti-satir\.dui-table__acilir \{\s*border-bottom: 2px solid var\(--dui-color-line\);\s*box-shadow: inset 3px 0 0 var\(--dui-color-accent\);/)
  })
})
