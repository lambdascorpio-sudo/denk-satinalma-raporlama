import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { InlineEdit, MiniTable } from '../ui'

/**
 * Tur 6 H8 — (1) MiniTable kendi sarmalayıcısında yatay kayar, telefonda sayfa taşmaz (ui düzeyi);
 * (2) Yeni rapor / rapor düzenle sayfa satırında rapor adı yerinde düzenlenir (Enter kaydeder yerel, Esc vazgeçer,
 * boş ad olmaz, sunucuya yazma yalnız Kaydet ile). Veri tamamen uydurma.
 */
const ok = (body: unknown) => ({ status: 200, body })

describe('MiniTable: kaydırma sarmalayıcısı', () => {
  it('tablo odaklanabilir, adlı bir bölge içinde; varsayılan ad sütun başlıklarından, çağıran verirse onunki', () => {
    const { container, rerender } = render(<MiniTable head={['Ad', 'Değer', '']} rows={[{ key: 'a', cells: ['x', '1', ''] }]} />)
    const wrap = container.querySelector('.dui-minitable-wrap') as HTMLElement
    expect(wrap.tagName).toBe('DIV')
    expect(wrap.className).toBe('dui-minitable-wrap')
    expect(wrap.getAttribute('role')).toBe('region')
    expect(wrap.tabIndex).toBe(0)
    expect(wrap.getAttribute('aria-label')).toBe('Tablo: Ad, Değer')
    expect(within(wrap).getByRole('table').className).toBe('dui-minitable')
    rerender(<MiniTable label="Örnek liste" head={['Ad']} rows={[]} />)
    expect(screen.getByRole('region', { name: 'Örnek liste' })).toBeInTheDocument()
  })

  it('CSS: sarmalayıcı yatay kayar (overflow-x:auto, genişlik tavanı %100); baskıda kırpmaz', () => {
    const css = readFileSync(resolve(__dirname, '../ui/cells.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')
    const kural = css.match(/\n\.dui-minitable-wrap\s*\{([^}]*)\}/)?.[1] ?? ''
    expect(kural).toMatch(/overflow-x:\s*auto/)
    expect(kural).toMatch(/max-width:\s*100%/)
    expect(css).toMatch(/@media print\s*\{\s*\.dui-minitable-wrap\s*\{\s*overflow:\s*visible/)
  })
})

describe('InlineEdit (ui)', () => {
  const kur = (value = 'Eski ad') => {
    const onCommit = vi.fn()
    render(<InlineEdit value={value} onCommit={onCommit} label="Ad" maxLength={12} />)
    return onCommit
  }

  it('düğme rolüyle görünür; tıklayınca adlı kutu açılır, sınır çağırandan', () => {
    kur()
    fireEvent.click(screen.getByRole('button', { name: 'Eski ad' }))
    const kutu = screen.getByRole('textbox', { name: 'Ad' })
    expect(kutu).toHaveValue('Eski ad')
    expect(kutu).toHaveAttribute('maxLength', '12')
    expect(kutu).toHaveFocus()
  })

  it('Enter kırpılmış yeni adı bildirir, kutu kapanır, odak düğmeye döner', async () => {
    const onCommit = kur()
    fireEvent.click(screen.getByRole('button', { name: 'Eski ad' }))
    const kutu = screen.getByRole('textbox', { name: 'Ad' })
    fireEvent.change(kutu, { target: { value: '  Yeni ad  ' } })
    fireEvent.keyDown(kutu, { key: 'Enter' })
    expect(onCommit).toHaveBeenCalledTimes(1)
    expect(onCommit).toHaveBeenCalledWith('Yeni ad')
    expect(screen.queryByRole('textbox')).toBeNull()
    await waitFor(() => expect(screen.getByRole('button')).toHaveFocus())
  })

  it('Esc vazgeçer: bildirim yok, eski ad kalır', async () => {
    const onCommit = kur()
    fireEvent.click(screen.getByRole('button', { name: 'Eski ad' }))
    const kutu = screen.getByRole('textbox', { name: 'Ad' })
    fireEvent.change(kutu, { target: { value: 'Başka' } })
    fireEvent.keyDown(kutu, { key: 'Escape' })
    fireEvent.blur(kutu)
    expect(onCommit).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Eski ad' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button')).toHaveFocus())
  })

  it('boş ad olmaz: Enter kutuyu açık tutar ve geçersiz işaretler; odak dışarı çıkınca vazgeçilir', () => {
    const onCommit = kur()
    fireEvent.click(screen.getByRole('button', { name: 'Eski ad' }))
    const kutu = screen.getByRole('textbox', { name: 'Ad' })
    fireEvent.change(kutu, { target: { value: '   ' } })
    fireEvent.keyDown(kutu, { key: 'Enter' })
    expect(onCommit).not.toHaveBeenCalled()
    expect(screen.getByRole('textbox', { name: 'Ad' })).toHaveAttribute('aria-invalid', 'true')
    fireEvent.blur(screen.getByRole('textbox', { name: 'Ad' }))
    expect(onCommit).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Eski ad' })).toBeInTheDocument()
  })

  it('değişmeyen ad bildirilmez', () => {
    const onCommit = kur()
    fireEvent.click(screen.getByRole('button', { name: 'Eski ad' }))
    fireEvent.keyDown(screen.getByRole('textbox', { name: 'Ad' }), { key: 'Enter' })
    expect(onCommit).not.toHaveBeenCalled()
  })
})

// ── Rapor sayfası ────────────────────────────────────────────────────────────────────────────────
const KATALOG = {
  tabanlar: [{ key: 'firma', title: 'Firma', kilitli: null }],
  boyutlar: [{ dim: 'firma', title: 'Firma', source: 'standart' }],
  olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null }],
  yetki_notu: 'alıcının veri yetkisiyle',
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
  uyarilar: [],
}
const KAYITLI = [{ id: 7, name: 'Uydurma aylık rapor', taban: 'firma', owner: 'admin', mine: true, shared: false, last_run_at: null, dropped: 0 }]
const handler: Handler = (url, init) => {
  switch (url.pathname) {
    case '/api/auth/me':
      return ok(ADMIN)
    case '/api/analytics/companies':
      return ok(COMPANIES)
    case '/api/raporlar/katalog':
      return ok(KATALOG)
    case '/api/raporlar/calistir':
      return ok(SONUC)
    case '/api/raporlar':
      return init.method === 'GET' ? ok(KAYITLI) : ok({ id: 8 })
    case '/api/raporlar/7':
      return ok({ id: 7 })
  }
  return url.pathname.startsWith('/api/filters') ? ok({ fields: [], hidden_empty: [] }) : undefined
}
const yazmalar = (calls: { method: string; path: string }[]) => calls.filter((c) => c.method !== 'GET' && c.path.startsWith('/api/raporlar'))

describe('Rapor adı sayfa satırında yerinde düzenlenir', () => {
  it('Yeni rapor: ad h1 içinde düğme; Enter adı değiştirir (başlık + baskı başlığı), sunucuya yazılmaz; Kaydet penceresi aynı adı ve sınırı taşır', async () => {
    const { calls } = mockServer(handler)
    renderApp('/raporlar/yeni?gorunum=gelismis')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    const h1 = screen.getByRole('heading', { level: 1, name: 'Yeni rapor' })
    fireEvent.click(within(h1).getByRole('button', { name: 'Yeni rapor' }))
    const kutu = within(h1).getByRole('textbox', { name: 'Rapor adı' })
    expect(kutu).toHaveAttribute('maxLength', '80')
    fireEvent.change(kutu, { target: { value: 'Çeyrek özeti' } })
    fireEvent.keyDown(kutu, { key: 'Enter' })
    expect(screen.getByRole('heading', { level: 1, name: 'Çeyrek özeti' })).toBeInTheDocument()
    // baskı (PDF) başlığı aynı ad
    const tablo = screen.getByRole('table', { name: 'Rapor tablosu' })
    expect(tablo.querySelector('thead')?.textContent).toContain('Çeyrek özeti ·')
    // kayıtsız raporda "kaydedilmemiş" noktası yok (kayıt yok ki)
    expect(screen.queryByRole('img', { name: 'kaydedilmemiş değişiklik' })).toBeNull()
    expect(yazmalar(calls)).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
    const pencere = await screen.findByRole('dialog')
    const alan = within(pencere).getByRole('textbox', { name: 'Rapor adı' })
    expect(alan).toHaveValue('Çeyrek özeti')
    expect(alan).toHaveAttribute('maxLength', '80')
  })

  it('kayıtlı rapor: ad değişince "kaydedilmemiş değişiklik" işareti; Esc vazgeçer; yazma yalnız Kaydet ile', async () => {
    const { calls } = mockServer(handler)
    renderApp('/raporlar/7?gorunum=gelismis')
    const h1 = await screen.findByRole('heading', { level: 1, name: 'Uydurma aylık rapor' })
    // Esc: değişiklik yok, işaret yok
    fireEvent.click(within(h1).getByRole('button', { name: 'Uydurma aylık rapor' }))
    fireEvent.change(within(h1).getByRole('textbox', { name: 'Rapor adı' }), { target: { value: 'Vazgeçilen' } })
    fireEvent.keyDown(within(h1).getByRole('textbox', { name: 'Rapor adı' }), { key: 'Escape' })
    expect(screen.getByRole('heading', { level: 1, name: 'Uydurma aylık rapor' })).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'kaydedilmemiş değişiklik' })).toBeNull()
    // Enter: yeni ad, işaret görünür, sunucuya yazma yok
    fireEvent.click(within(h1).getByRole('button', { name: 'Uydurma aylık rapor' }))
    fireEvent.change(within(h1).getByRole('textbox', { name: 'Rapor adı' }), { target: { value: 'Yeni ad' } })
    fireEvent.keyDown(within(h1).getByRole('textbox', { name: 'Rapor adı' }), { key: 'Enter' })
    expect(screen.getByRole('heading', { level: 1, name: 'Yeni ad' })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'kaydedilmemiş değişiklik' })).toBeInTheDocument()
    expect(yazmalar(calls)).toHaveLength(0)
    // Kaydet → Üzerine kaydet: yeni ad PUT ile gider
    fireEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Üzerine kaydet' }))
    await waitFor(() => expect(yazmalar(calls)).toHaveLength(1))
    const put = yazmalar(calls)[0] as { method: string; path: string; body: { name?: string } }
    expect(put.method).toBe('PUT')
    expect(put.body.name).toBe('Yeni ad')
  })
})
