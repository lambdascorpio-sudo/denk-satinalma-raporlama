/**
 * Tur 94-A: kullanıcı menüsü "Hakkında" penceresi (ürün adı, sürüm, lisans, açık kaynak bileşenler) ve ürün adının tek
 * kaynağı (src/urun.ts) — index.html ve manifest düz dosya olduğundan adı elle taşır; burada eşitliği denetlenir.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp } from './harness'
import { GELISTIRICI, URUN_ADI, URUN_KISA } from '../urun'
import { GelistiriciImzasi } from '../auth/GelistiriciImzasi'

const BILESENLER = [
  { ad: 'fastapi', surum: '0.115.5', lisans: 'MIT License', tur: 'python' },
  { ad: 'react', surum: '18.3.1', lisans: 'MIT', tur: 'web' },
]

describe('Hakkında (kabuk kullanıcı menüsü)', () => {
  it('menüden açılır: ad, sürüm, geliştiren, lisans, sorumluluk ve açık kaynak bileşenler tek satır', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/surum') return { status: 200, body: { ad: URUN_ADI, surum: '1.0.0', kaynak_sha: 'abc1234' } }
      if (url.pathname.endsWith('/ucuncu-taraf.json')) return { status: 200, body: BILESENLER }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /Kullanıcı menüsü/ }))
    await user.click(await screen.findByRole('button', { name: 'Hakkında' }))
    const dlg = await screen.findByRole('dialog', { name: 'Hakkında' })
    expect(within(dlg).getByLabelText('Ürün')).toHaveTextContent(`Ürün${URUN_ADI}`)
    expect(await within(dlg).findByText('1.0.0')).toHaveAttribute('title', 'abc1234')
    expect(dlg).toHaveTextContent(`Geliştiren${GELISTIRICI.ad}`)
    expect(GELISTIRICI.ad).toBe('Sercan Başar')
    expect(dlg).toHaveTextContent('Ücretsiz kullanılabilir; satılamaz, başka adla dağıtılamaz. Tam metin: LICENSE')
    expect(dlg).toHaveTextContent('Olduğu gibi sunulur; hesaplar kaynak verinin doğruluğuna bağlıdır.')
    const liste = await within(dlg).findByLabelText('Açık kaynak bileşenler')
    expect(liste).toHaveTextContent('fastapi0.115.5 · MIT License')
    expect(liste).toHaveTextContent('react18.3.1 · MIT')
    expect(calls.some((c) => c.path === '/api/surum')).toBe(true)
    expect(calls.some((c) => c.path === `${import.meta.env.BASE_URL}ucuncu-taraf.json`)).toBe(true)
    await user.click(within(dlg).getByRole('button', { name: 'Kapat' }))
    expect(screen.queryByRole('dialog', { name: 'Hakkında' })).toBeNull()
  })

  it('sürüm ucu hata verirse sürüm "veri yok" der, uydurmaz', async () => {
    const user = userEvent.setup()
    mockServer((url, init) => {
      if (url.pathname === '/api/surum') return { status: 500, body: { detail: 'x' } }
      if (url.pathname.endsWith('/ucuncu-taraf.json')) return { status: 200, body: BILESENLER }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /Kullanıcı menüsü/ }))
    await user.click(await screen.findByRole('button', { name: 'Hakkında' }))
    const dlg = await screen.findByRole('dialog', { name: 'Hakkında' })
    expect(await within(dlg).findByText('veri yok')).toBeInTheDocument()
  })
})

describe('geliştirici imzası', () => {
  it('giriş ekranında sağ alt köşede tek satır; alt yazı satırı yok', async () => {
    mockServer((url) => (url.pathname === '/api/auth/me' ? { status: 401, body: { detail: 'x' } } : undefined))
    const { container } = renderApp('/ozet')
    await screen.findByRole('heading', { level: 1 })
    const kose = container.querySelector('.dui-split__main > .dui-split__corner')
    expect(kose?.textContent).toBe(GELISTIRICI.ad)
    expect(container.querySelector('.dui-split__foot')).toBeNull()
  })

  it('adres yoksa tıklanamaz düz yazı', () => {
    render(<GelistiriciImzasi g={{ ad: 'Ad Soyad', eposta: null, linkedin: null }} />)
    expect(screen.getByText('Ad Soyad').tagName).toBe('SPAN')
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('iki adres: kart e-posta (mailto) ve LinkedIn (yeni sekme, noopener noreferrer) açar', async () => {
    const user = userEvent.setup()
    render(<GelistiriciImzasi g={{ ad: 'Ad Soyad', eposta: 'ornek@example.test', linkedin: 'https://example.test/in/ornek' }} />)
    await user.click(screen.getByRole('button', { name: 'Ad Soyad: iletişim' }))
    const kart = await screen.findByRole('dialog', { name: 'Ad Soyad' })
    expect(within(kart).getByRole('link', { name: 'E-posta gönder' })).toHaveAttribute('href', 'mailto:ornek@example.test')
    const li = within(kart).getByRole('link', { name: 'LinkedIn profili' })
    expect(li).toHaveAttribute('href', 'https://example.test/in/ornek')
    expect(li).toHaveAttribute('target', '_blank')
    expect(li).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('yalnız biri doluysa yalnız o seçenek', async () => {
    const user = userEvent.setup()
    render(<GelistiriciImzasi g={{ ad: 'Ad Soyad', eposta: null, linkedin: 'https://example.test/in/ornek' }} />)
    await user.click(screen.getByRole('button', { name: 'Ad Soyad: iletişim' }))
    const kart = await screen.findByRole('dialog', { name: 'Ad Soyad' })
    expect(within(kart).queryByRole('link', { name: 'E-posta gönder' })).toBeNull()
    expect(within(kart).getAllByRole('link')).toHaveLength(1)
  })
})

describe('ürün adı tek kaynak', () => {
  const web = resolve(__dirname, '..', '..')
  it('index.html başlığı ve manifest adı src/urun.ts ile aynı', () => {
    const html = readFileSync(resolve(web, 'index.html'), 'utf8')
    expect(html).toContain(`<title>${URUN_ADI}</title>`)
    expect(html).toContain(`name="apple-mobile-web-app-title" content="${URUN_KISA}"`)
    const m = JSON.parse(readFileSync(resolve(web, 'public', 'manifest.webmanifest'), 'utf8')) as { name: string; short_name: string }
    expect(m.name).toBe(URUN_ADI)
    expect(m.short_name).toBe(URUN_KISA)
  })
})
