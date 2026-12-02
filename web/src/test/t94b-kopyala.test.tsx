/**
 * Tur 94-B: Ayarlar › Sistem › Yayın "Diğer bilgisayarlardan" Kopyala. Şifresiz (http) bağlantıda navigator.clipboard
 * yoktur → gizli metin alanı + execCommand('copy'); o da olmazsa kısa uyarı (sessizce hiçbir şey yapmaz). UYDURMA veri.
 * Ortak yardımcı `ui/panoya.ts`; tüm kopyalama yerleri onu kullanır (aşağıdaki tarama denetler).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router'
import { createQueryClient } from '../api/query'
import { readFileSync, readdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { YayinBolumu } from '../pages/ayarlar/Sistem'
import { KOPYALANAMADI, metniKopyala } from '../ui/panoya'
import { baglantiyiPaylas } from '../pages/mobil/paylas'
import { DrawerHost } from '../drawer/DrawerHost'
import { yonetici } from '../drawer/cekmeceYoneticisi'
import { ADMIN, COMPANIES, mockServer } from './harness'

const ADRESLER = ['http://uyd-pc:9000/app', 'http://10.0.0.5:9000/app']
const UYARI = 'Kopyalanamadı; adresleri seçip elle kopyalayın.'

function panoYok() {
  Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })
}
function execCommandOlsun(sonuc: boolean) {
  const f = vi.fn(() => sonuc)
  Object.defineProperty(document, 'execCommand', { value: f, configurable: true, writable: true })
  return f
}

afterEach(() => {
  Reflect.deleteProperty(navigator, 'clipboard')
  Reflect.deleteProperty(document, 'execCommand')
})

function ciz() {
  mockServer((url) => {
    if (url.pathname === '/api/settings/yayin')
      return {
        status: 200,
        body: { calisan_profil: 'ozel-ag', calisan_kaynak: 'denk.ini', kayitli_profil: 'ozel-ag', profiller: ['yerel', 'ozel-ag'], ag_adresleri: ADRESLER, internet_kontrol: [] },
      }
    return { status: 200, body: {} }
  })
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <YayinBolumu />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('metniKopyala', () => {
  it('pano varsa onu kullanır', async () => {
    const yaz = vi.fn(async () => undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: yaz }, configurable: true })
    const ec = execCommandOlsun(true)
    expect(await metniKopyala('abc')).toBe(true)
    expect(yaz).toHaveBeenCalledWith('abc')
    expect(ec).not.toHaveBeenCalled()
  })

  it('pano yoksa gizli metin alanı + execCommand(copy); alan geride kalmaz', async () => {
    panoYok()
    let secili = ''
    const ec = vi.fn(() => {
      secili = document.querySelector('textarea')?.value ?? ''
      return true
    })
    Object.defineProperty(document, 'execCommand', { value: ec, configurable: true, writable: true })
    expect(await metniKopyala('a\nb')).toBe(true)
    expect(ec).toHaveBeenCalledWith('copy')
    expect(secili).toBe('a\nb')
    expect(document.querySelector('textarea')).toBeNull()
  })

  it('execCommand da yoksa / başarısızsa false', async () => {
    panoYok()
    expect(await metniKopyala('x')).toBe(false)
    execCommandOlsun(false)
    expect(await metniKopyala('x')).toBe(false)
  })

  it('pano izin vermezse (reddederse) geri dönüş yoluna geçer; odak geri döner', async () => {
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: vi.fn(async () => Promise.reject(new Error('izin yok'))) }, configurable: true })
    const ec = execCommandOlsun(true)
    const dugme = document.createElement('button')
    document.body.appendChild(dugme)
    dugme.focus()
    expect(await metniKopyala('y')).toBe(true)
    expect(ec).toHaveBeenCalledWith('copy')
    expect(document.activeElement).toBe(dugme)
    dugme.remove()
  })

  it('iOS kalıbı: setSelectionRange ile tüm metni seçer; kullanıcının sayfadaki seçimi geri konur', async () => {
    panoYok()
    execCommandOlsun(true)
    const aralik = vi.spyOn(HTMLTextAreaElement.prototype, 'setSelectionRange')
    const p = document.createElement('p')
    p.textContent = 'uydurma seçili metin'
    document.body.appendChild(p)
    const r = document.createRange()
    r.selectNodeContents(p)
    window.getSelection()?.removeAllRanges()
    window.getSelection()?.addRange(r)
    try {
      expect(await metniKopyala('abcd')).toBe(true)
      expect(aralik).toHaveBeenCalledWith(0, 4)
      expect(window.getSelection()?.toString()).toBe('uydurma seçili metin')
    } finally {
      aralik.mockRestore()
      window.getSelection()?.removeAllRanges()
      p.remove()
    }
  })

  it('ortak yardımcı iş alanı kelimesi içermez', () => {
    const src = readFileSync(resolve(__dirname, '../ui/panoya.ts'), 'utf8')
    expect(src.match(/sipariş|tedarikçi|teklif|ürün|fatura|kalem|firma|satınalma/i)).toBeNull()
  })

  it('genele yayıldı: navigator.clipboard yalnız ortak yardımcıda (hücre seçimi kendi copy olayını kullanır)', () => {
    const kok = resolve(__dirname, '..')
    const kalan = readdirSync(kok, { recursive: true, encoding: 'utf8' })
      .filter((f) => /\.(ts|tsx)$/.test(f) && !/(^|[\\/])test[\\/]/.test(f))
      .filter((f) => !/(^|[\\/])(panoya\.ts|HucreSecimi\.tsx)$/.test(f))
      .filter((f) => /navigator\.clipboard|nav\.clipboard/.test(readFileSync(join(kok, f), 'utf8')))
    expect(kalan).toEqual([])
  })
})

describe('Paylaş (telefon) · pano yokken', () => {
  it('paylaşım sayfası yoksa geri dönüşle kopyalar', async () => {
    panoYok()
    execCommandOlsun(true)
    expect(await baglantiyiPaylas('http://10.0.0.5:9000/app/ozet', 'Özet')).toBe('kopyalandi')
  })
  it('geri dönüş de olmazsa olmadi', async () => {
    panoYok()
    execCommandOlsun(false)
    expect(await baglantiyiPaylas('http://10.0.0.5:9000/app/ozet', 'Özet')).toBe('olmadi')
  })
})

describe('Çekmece › Bağlantıyı kopyala', () => {
  afterEach(() => yonetici.temizle())

  it('kopyalanamazsa çekmecede kısa uyarı gösterir', async () => {
    yonetici.temizle()
    panoYok()
    execCommandOlsun(false)
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (url.pathname === '/api/analytics/product/11')
        return { status: 200, body: { product: { id: 11, name: 'Uyd Kök Bobin' }, supplier_comparison: [], orders: [] } }
      return { status: 404, body: { detail: 'yok' } }
    })
    const qc = createQueryClient()
    qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/ozet?cekmece=urun:11']}>
          <DrawerHost />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(screen.queryByText(KOPYALANAMADI)).toBeNull()
    const [dugme] = await screen.findAllByRole('button', { name: 'Bağlantıyı kopyala', hidden: true })
    fireEvent.click(dugme as HTMLElement)
    expect(await screen.findByText(KOPYALANAMADI)).toBeTruthy()
  })
})

describe('Yayın › Kopyala düğmesi', () => {
  it('pano yokken geri dönüşle kopyalar, uyarı çıkmaz', async () => {
    panoYok()
    const ec = execCommandOlsun(true)
    ciz()
    fireEvent.click(await screen.findByRole('button', { name: /Kopyala/ }))
    await waitFor(() => expect(ec).toHaveBeenCalledWith('copy'))
    expect(screen.queryByText(UYARI)).toBeNull()
  })

  it('kopyalanamazsa Türkçe kısa uyarı gösterir', async () => {
    panoYok()
    execCommandOlsun(false)
    ciz()
    fireEvent.click(await screen.findByRole('button', { name: /Kopyala/ }))
    expect(await screen.findByText(UYARI)).toBeTruthy()
  })
})
