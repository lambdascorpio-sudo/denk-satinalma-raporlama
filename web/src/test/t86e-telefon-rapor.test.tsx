/** Tur 86 kol C: Zamanla / Paylaş ve rapor parametreleri telefonda onaylı düzende; masaüstü metni aynı kalır. */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PaylasZamanlaDialog } from '../pages/raporlar/PaylasZamanla'
import { canliKisa } from '../pages/raporlar/RaporSihirbazi'
import { RaporCercevesi } from '../ui/RaporCercevesi'
import { RaporTabloSikiContext } from '../ui/TabloArama'
import { FiltreliTablo } from '../ui/TabloFiltre'

function ekran(telefon: boolean) {
  window.matchMedia = ((q: string) => ({ matches: telefon && q.includes('767'), media: q, onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false })) as unknown as typeof window.matchMedia
}

const ZAMANLAMA = { id: 7, ad: 'Rapor', rapor_id: 5, hazir_id: null, siklik: 'haftalik', gun: 0, saat: '09:00', siklik_metni: 'Haftalık · Pazartesi 09:00', kayan_donem: 'bu_yil', alici_sayisi: 3, bicim: 'xlsx', veri_yoksa: 'gonder' }

function sunucu() {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (girdi) => {
    const url = String(girdi)
    const govde = url.includes('/zamanlamalar/onizle') ? { sonraki: null } : url.includes('/zamanlamalar') ? [ZAMANLAMA] : url.includes('/alicilar') ? { kullanicilar: [], profiller: [] } : url.includes('/paylasim') ? { hedefler: [] } : {}
    return new Response(JSON.stringify(govde), { status: 200, headers: { 'content-type': 'application/json' } })
  })
}

function pencere(sekme: 'paylas' | 'zamanla') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <PaylasZamanlaDialog kaynak={{ raporId: 5 }} ad="Uzun rapor adı" open sekme={sekme} onClose={() => undefined} izin={{ paylas: true, zamanla: true, kur: true }} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.restoreAllMocks())

describe('Tur 86 telefon: Zamanla ve Paylaş', () => {
  it('Zamanla: Kime ilk alan, özet ve uzun açıklama yok, gereksiz alan kapalı bölümde', async () => {
    ekran(true)
    sunucu()
    pencere('zamanla')
    const kok = await screen.findByTestId('zamanla-telefon')
    await waitFor(() => expect(within(kok).getByText('Kime')).toBeTruthy())
    expect(kok.textContent!.indexOf('Kime')).toBeLessThan(kok.textContent!.indexOf('Sıklık'))
    expect(screen.queryByTestId('zamanla-cumle')).toBeNull()
    expect(screen.queryByText(/e-posta yok/)).toBeNull()
    expect(screen.queryByText(/her alıcı kendi yetkisiyle/)).toBeNull()
    expect(screen.queryByText(/kutuda cevap cümlesi/)).toBeNull()
    const diger = screen.getByTestId('zamanla-diger')
    expect(diger.tagName).toBe('DETAILS')
    expect((diger as HTMLDetailsElement).open).toBe(false)
    expect(within(diger).getByText('İlk raporu şimdi de gönder')).toBeTruthy()
    expect(within(diger).getByRole('group', { name: 'Veri yoksa' })).toBeTruthy()
  })

  it('Zamanla: gün seçimi tek kutu, mevcut zamanlama kapalı bölümde', async () => {
    ekran(true)
    sunucu()
    pencere('zamanla')
    expect(await screen.findByRole('combobox', { name: 'Haftanın günü' })).toBeTruthy()
    const mevcut = await screen.findByTestId('zamanla-mevcut')
    expect(mevcut.textContent).toContain('Haftalık · Pazartesi 09:00')
    expect(mevcut.textContent).toContain('3 alıcı')
  })

  it('kapalı Zamanla ve Gönder düğmesi nedenini yazar', async () => {
    ekran(true)
    sunucu()
    const { unmount } = pencere('zamanla')
    expect(await screen.findByText('Önce alıcı ekleyin')).toBeTruthy()
    const zamanla = screen.getAllByRole('button', { name: 'Zamanla' }).find((b) => (b as HTMLButtonElement).disabled)
    expect(zamanla).toBeTruthy()
    unmount()
    pencere('paylas')
    expect(await screen.findByText('Önce alıcı ekleyin')).toBeTruthy()
    expect((await screen.findByRole('button', { name: 'Gönder' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.queryByTestId('paylas-cumle')).toBeNull()
  })

  it('masaüstünde beş soru, cümle ve dipnot aynen durur', async () => {
    ekran(false)
    sunucu()
    pencere('zamanla')
    expect(await screen.findByTestId('zamanla-cumle')).toBeTruthy()
    expect(screen.getByText('1 · Ne zaman')).toBeTruthy()
    expect(screen.getByText(/e-posta yok/)).toBeTruthy()
    expect(screen.queryByTestId('zamanla-telefon')).toBeNull()
  })
})

describe('Tur 86 telefon: rapor parametreleri', () => {
  const cerceve = () => render(<RaporCercevesi cubuk={<div>çubuk</div>} parametreOzeti="2026 · firma A" parametreler={<label>Dönem denetimi</label>} />)

  it('telefonda tek satır özet, parametreler dokununca alt pencerede', () => {
    ekran(true)
    cerceve()
    const ozet = screen.getByTestId('rapor-parametre-ozet')
    expect(ozet.textContent).toContain('2026 · firma A')
    expect(screen.queryByText('Dönem denetimi')).toBeNull()
    fireEvent.click(ozet)
    expect(within(screen.getByRole('dialog')).getByText('Dönem denetimi')).toBeTruthy()
  })

  it('masaüstünde parametreler şeritte, özet düğmesi yok', () => {
    ekran(false)
    cerceve()
    expect(screen.getByText('Dönem denetimi')).toBeTruthy()
    expect(screen.queryByTestId('rapor-parametre-ozet')).toBeNull()
  })
})

describe('Tur 86 telefon: sihirbaz özeti ve tablo çatısı', () => {
  afterEach(() => cleanup())
  const cati = () => {
    const d = { sutunlar: [], katalog: { sutunlar: [], gruplar: [] }, filtreler: [], onFiltreler: () => undefined, onSutunlar: () => undefined, ozet: { satir: 21, toplamSatir: 21 } } as never
    return render(
      <RaporTabloSikiContext.Provider value>
        <MemoryRouter>
          <FiltreliTablo {...(d as object as Parameters<typeof FiltreliTablo>[0])}>{() => <span>tablo</span>}</FiltreliTablo>
        </MemoryRouter>
      </RaporTabloSikiContext.Provider>,
    )
  }

  it('canlı sayı telefonda ön eksiz kısa biçim; sayı korunur', () => {
    expect(canliKisa('Bu seçimle 21 firma · 21.787 kalem')).toBe('21 firma · 21.787 kalem')
    expect(canliKisa('Erişiminizde 21.787 kalem · 9 sipariş')).toBe('21.787 kalem · 9 sipariş')
    expect(canliKisa('Veri yetkiniz bu kayıtları kapsamıyor')).toBe('Veri yetkiniz bu kayıtları kapsamıyor')
  })

  it('tablo çatısı: rapor çerçevesinde telefonda ⋯ araçları açar, kapalıyken gizli', () => {
    ekran(true)
    cati()
    const dugme = screen.getByTestId('tablo-diger')
    const panel = document.querySelector('.dui-cati__daha') as HTMLElement
    expect(panel.hidden).toBe(true)
    expect(document.querySelector('.dui-cati--siki')).not.toBeNull()
    fireEvent.click(dugme)
    expect(panel.hidden).toBe(false)
    expect(dugme).toHaveAttribute('aria-expanded', 'true')
  })

  it('tablo çatısı: masaüstünde ⋯ yok, araçlar çatıda', () => {
    ekran(false)
    cati()
    expect(screen.queryByTestId('tablo-diger')).toBeNull()
    expect(document.querySelector('.dui-cati__daha')).toBeNull()
    expect(screen.getByRole('group', { name: 'Tablo araçları' })).toBeInTheDocument()
  })
})

describe('Tur 86 telefon: yalnız ≤767 ve baskı bozulmaz', () => {
  const css = readFileSync(resolve(__dirname, '../ui/mobil.css'), 'utf8')
  const blok = css.slice(css.indexOf('Tur 86-h kol C'))

  it('blok yalnız telefon medyasının içinde', () => {
    expect(blok).toMatch(/@media \(max-width: 767px\) \{/)
    expect(blok).not.toContain('@media print')
  })

  it('kapalı düğme soluklaştırılmaz', () => {
    expect(blok).toMatch(/\.dui-btn:disabled \{ opacity: 1;/)
  })
})
