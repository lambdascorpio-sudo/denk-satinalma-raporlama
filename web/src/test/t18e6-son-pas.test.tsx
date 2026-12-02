/**
 * Tur 18E6 — son düzeltme pası (arayüz).
 * - Adım çubuğu (Stepper): telefonda (≤599 px) sayfayı yatay taşırmaz — geçerli adım dışındaki adlar görsel olarak
 *   gizlenir (ekran okuyucuda kalır), satır kırılabilir. Gerçek ölçüm Playwright'ta (390/768/1440 taşma 0, RAPOR-18E6);
 *   burada kural ve erişilebilirlik sözleşmesi bekçidir.
 * - Seçim çubuğu: bağlantı (`href`/`download`) eylem dalı yok; indirme ortak yardımcıdan (onClick).
 * - Oturum yoklaması: /me `?yokla=true` ile sorulur; 200 {girisli:false} → giriş ekranı (konsola 401 düşmez); eski 401
 *   yolu da giriş ekranı; giriş açıkken kabuk aynen.
 */
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SelectionBar, Stepper } from '../ui'
import { ADMIN, mockServer, renderApp } from './harness'

const here = dirname(fileURLToPath(import.meta.url))
const oku = (p: string) => readFileSync(resolve(here, '..', p), 'utf8')

describe('Stepper dar ekranda taşmaz', () => {
  const css = oku('ui/forms.css')
  const dar = css.match(/@media \(max-width: 599px\) \{\s*\.dui-steps \{[\s\S]*?\n\}/)?.[0] ?? ''
  it('telefon kuralı var: satır kırılır, geçerli olmayan adın adı görsel olarak gizlenir', () => {
    expect(dar).toMatch(/\.dui-steps \{[^}]*flex-wrap: wrap/)
    expect(dar).toMatch(/\.dui-steps__item:not\(\.dui-steps__item--on\) \.dui-steps__label \{[^}]*clip: rect\(0 0 0 0\)/)
  })
  it('geniş ekran kuralı değişmedi: ad kısalmaz (nowrap), display:none ile silinmez', () => {
    expect(css).toMatch(/\.dui-steps__label \{\s*white-space: nowrap;\s*\}/)
    expect(dar).not.toMatch(/display: none/)
  })
  it('tüm adımların adı erişilebilirlik ağacında kalır', () => {
    render(<Stepper steps={['Kaynak', 'Veri türü', 'Eşleme', 'Önce dene', 'Sonuç']} current={2} label="Adımlar" />)
    const ol = screen.getByRole('list', { name: 'Adımlar' })
    for (const ad of ['Kaynak', 'Veri türü', 'Eşleme', 'Önce dene', 'Sonuç']) expect(ol.textContent).toContain(ad)
    expect(screen.getByText('Eşleme').closest('li')?.getAttribute('aria-current')).toBe('step')
  })
})

describe('SelectionBar bağlantı eylem dalı yok', () => {
  it('kaynakta href/download eylemi ve <a> çizimi kalmadı', () => {
    const src = oku('ui/SelectionBar.tsx')
    expect(src).not.toMatch(/\bhref\??:/)
    expect(src).not.toMatch(/\bdownload\??:/)
    expect(src).not.toMatch(/<a\b/)
  })
  it('eylem düğme olarak çizilir ve onClick çağrılır', () => {
    let n = 0
    render(<SelectionBar count={2} onClear={() => {}} actions={[{ key: 'x', label: 'Excel', icon: 'download', enabled: true, onClick: () => n++, testId: 'x' }]} />)
    const b = screen.getByTestId('x')
    expect(b.tagName).toBe('BUTTON')
    b.click()
    expect(n).toBe(1)
  })
})

describe('Oturum yoklaması (girişten önce konsolda 401 yok)', () => {
  const veri = (calls: { path: string }[]) => calls.filter((c) => !c.path.startsWith('/api/auth/'))
  it('/me yoklama biçimiyle sorulur; 200 {girisli:false} → giriş ekranı, veri ucu çağrılmaz', async () => {
    const { calls } = mockServer((url) =>
      url.pathname === '/api/auth/me' ? { status: 200, body: url.searchParams.get('yokla') === 'true' ? { girisli: false } : ADMIN } : undefined,
    )
    renderApp('/ozet')
    expect(await screen.findByRole('heading', { name: 'Giriş' })).toBeInTheDocument()
    const me = calls.filter((c) => c.path === '/api/auth/me')
    expect(me.length).toBeGreaterThan(0)
    expect(me.every((c) => new URLSearchParams(c.search).get('yokla') === 'true')).toBe(true)
    expect(veri(calls)).toEqual([])
  })
  it('girişliyken yoklama yanıtı kimliktir → kabuk açılır', async () => {
    mockServer((url) => (url.pathname === '/api/auth/me' ? { status: 200, body: ADMIN } : undefined))
    renderApp('/ozet')
    expect(await screen.findByRole('navigation', { name: 'Ana gezinme' })).toBeInTheDocument()
  })
})
