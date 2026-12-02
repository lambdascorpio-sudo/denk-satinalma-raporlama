import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/query'
import { ALICI_ZAMAN_ASIMI_MS, PaylasZamanlaDialog } from '../pages/raporlar/PaylasZamanla'
import { Segmented } from '../ui/Controls'
import { Dialog } from '../ui/Dialog'
import { FlowMap, isaretTamSigar } from '../ui/FlowMap'
import { EylemCubugu } from '../ui/RaporCercevesi'
import { mockServer, type Handler } from './harness'

/**
 * Tur 85 ikinci paket — ekran düzeltmeleri. jsdom yerleşim hesaplamaz: yerleşim sonucu CSS kuralı ve DOM yapısıyla sınanır;
 * gerçek ölçüm tarayıcıda ayrı koşulur. Veri tamamen uydurma.
 */
const kaynak = (d: string) => readFileSync(resolve(__dirname, '..', d), 'utf8').replace(/\r\n/g, '\n')
const forms = kaynak('ui/forms.css')
const kural = (css: string, secici: string) => {
  const i = css.indexOf(`${secici} {`)
  expect(i, `kural yok: ${secici}`).toBeGreaterThan(-1)
  return css.slice(i, css.indexOf('}', i))
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

function telefon() {
  vi.stubGlobal('matchMedia', (q: string) => {
    const m = /max-width:\s*(\d+)px/.exec(q)
    return { matches: m ? 360 <= Number(m[1]) : false, media: q, onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }
  })
}

const ok = (body: unknown) => ({ status: 200, body })
const ALICILAR = { kullanicilar: [{ id: 5, ad: 'ayse', profil: 'Satınalma', ben: false }], profiller: [], tum_kullanicilar: null }

function sunucu(alicilar: unknown | 'yanitsiz') {
  const temel: Handler = (url) => {
    if (url.pathname === '/api/raporlar/alicilar') return ok(alicilar)
    if (url.pathname === '/api/raporlar/7/paylasim') return ok({ rapor_id: 7, hedefler: [], alici_sayisi: 0 })
    if (url.pathname.endsWith('/zamanlamalar/onizle')) return ok({ sonraki: '2026-11-16 08:00', bas: null, bit: null })
    return undefined
  }
  const { fetchMock } = mockServer(temel)
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://localhost')
    if (url.pathname === '/api/raporlar/alicilar' && alicilar === 'yanitsiz') return new Promise(() => undefined)
    return fetchMock(input, init)
  })
}

function pencere(sekme: 'paylas' | 'zamanla' = 'zamanla', onClose: () => void = () => undefined) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/raporlar/7']}>
        <PaylasZamanlaDialog kaynak={{ raporId: 7 }} ad="Ortak" open onClose={onClose} sekme={sekme} izin={{ kur: true, paylas: true, zamanla: true }} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Tur 85b · 1 Zamanla penceresi', () => {
  it('başlık ve eylem satırı sabit, yalnız gövde kayar (kök neden ortak Dialog)', () => {
    expect(kural(forms, '\n.dui-dialog')).toMatch(/overflow: hidden/)
    expect(kural(forms, '\n.dui-dialog__body')).toMatch(/overflow: auto/)
    expect(kural(forms, '\n.dui-dialog__body')).toMatch(/min-height: 0/)
    expect(kural(forms, '\n.dui-dialog__head')).toMatch(/flex: none/)
    expect(kural(forms, '\n.dui-dialog__foot')).toMatch(/flex: none/)
  })

  it('Zamanla ve Vazgeç aynı alt satırda; gövdede ikinci birincil düğme yok', async () => {
    sunucu(ALICILAR)
    pencere()
    const dlg = await screen.findByRole('dialog')
    const alt = dlg.querySelector('.dui-dialog__foot') as HTMLElement
    await waitFor(() => expect(within(alt).getByRole('button', { name: 'Zamanla' })).toBeTruthy())
    expect(within(alt).getByRole('button', { name: 'Vazgeç' })).toBeTruthy()
    expect(within(dlg.querySelector('.dui-dialog__body') as HTMLElement).queryByRole('button', { name: 'Zamanla' })).toBeNull()
  })

  it('Paylaş sekmesinin düğmesi de alt satırda', async () => {
    sunucu(ALICILAR)
    pencere('paylas')
    const dlg = await screen.findByRole('dialog')
    const alt = dlg.querySelector('.dui-dialog__foot') as HTMLElement
    await waitFor(() => expect(within(alt).getByRole('button', { name: 'Gönderilecek kişi yok' })).toBeTruthy())
  })

  it('dokunmatikte kapatma düğmesi var ve kapatır; Esc rozeti onun yerine gizlenir; ilk odak almaz', () => {
    const kapat = vi.fn()
    render(
      <Dialog open title="Sınama" onClose={kapat} actions={<button type="button">Tamam</button>}>
        gövde
      </Dialog>,
    )
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Tamam' }))
    fireEvent.click(screen.getByRole('button', { name: 'Pencereyi kapat' }))
    expect(kapat).toHaveBeenCalledTimes(1)
    expect(forms).toMatch(/@media \(max-width: 767px\), \(hover: none\), \(pointer: coarse\) \{\n {2}\.dui-dialog__esc \{\n {4}display: none;/)
  })

  it('telefonda Haftanın günü seçimi kısılmaz, seçili değer görünür; adım başlığı alanın üstünde', () => {
    telefon()
    render(<Segmented<string> label="Haftanın günü" value="2" onChange={() => undefined} options={['Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar'].map((g, i) => ({ value: String(i), label: g }))} />)
    const sec = screen.getByRole('combobox', { name: 'Haftanın günü' }) as HTMLSelectElement
    expect(sec.selectedOptions[0]?.textContent).toBe('Çarşamba')
    expect(kural(forms, '.dui-chip.dui-seg-secim > select')).toMatch(/min-width: 4\.5em/)
    const app = kaynak('styles/app.css')
    expect(kural(app, '@media (max-width: 767px) {\n  .dui-pz-soru')).toMatch(/grid-template-columns: minmax\(0, 1fr\)/)
  })

  it('alıcı listesi yanıt vermezse sonsuza dek "yükleniyor" yazmaz; yeniden denenebilir', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    sunucu('yanitsiz')
    pencere()
    const dlg = await screen.findByRole('dialog')
    expect(await within(dlg).findByRole('option', { name: 'yükleniyor…' })).toBeTruthy()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ALICI_ZAMAN_ASIMI_MS + 10)
    })
    expect(within(dlg).getByText('Alıcı listesi alınamadı')).toBeTruthy()
    expect(within(dlg).queryByRole('option', { name: 'yükleniyor…' })).toBeNull()
    expect(within(dlg).getByRole('button', { name: 'Yeniden dene' })).toBeTruthy()
  })

  it('eklenecek kimse kalmadıysa boş "Seçin…" yerine durum yazar', async () => {
    sunucu({ kullanicilar: [], profiller: [], tum_kullanicilar: null })
    pencere()
    const dlg = await screen.findByRole('dialog')
    expect(await within(dlg).findByRole('option', { name: 'Eklenecek kişi yok' })).toBeTruthy()
  })
})

describe('Tur 85b · 2 Gelen okuma baş satırı', () => {
  const cubuk = (ek: { adAyriSatir?: boolean }) => render(<EylemCubugu baslik="Uzun rapor adı" tur="gelen" eylemler={{}} {...ek} />)

  it('gelen kipi: telefonda ad kendi satırında en çok iki satır, çubuk öbürlerinde değişmez', () => {
    cubuk({ adAyriSatir: true })
    expect(screen.getByTestId('rapor-eylem-cubugu').className).toContain('dui-eylem-cubugu--ad-satir')
    const css = kaynak('ui/rapor-cercevesi.css')
    const ad = kural(css, '.dui-eylem-cubugu--ad-satir .dui-pagerow__name')
    expect(ad).toMatch(/flex: 1 1 100%/)
    expect(ad).toMatch(/-webkit-line-clamp: 2/)
    expect(ad).toMatch(/white-space: normal/)
  })

  it('varsayılan çubukta ayrı satır sınıfı yok (hazır rapor, oluşturucu)', () => {
    cubuk({})
    expect(screen.getByTestId('rapor-eylem-cubugu').className).toBe('dui-eylem-cubugu')
  })

  it('Gelen okuma sayfası ayrı satır kipini kullanır', () => {
    expect(kaynak('pages/raporlar/GelenRaporlarPage.tsx')).toMatch(/excelCubukta\n\s+adAyriSatir\n/)
  })
})

describe('Tur 85b · 3 Özet satırı', () => {
  it('dayanak kısa sütunda aylık harcamanın altında: tablet ve dengesiz masaüstü', () => {
    const css = kaynak('ui/ui.css')
    expect(kural(css, '.dui-grid-summary.dui-grid-summary--dengeli')).toMatch(/grid-template-areas: 'a b' 'a c'/)
    expect(css).toMatch(/@media \(max-width: 1279px\) \{[\s\S]*?\.dui-grid-summary \{[^}]*grid-template-areas: 'a b' 'a c'/)
    expect(css).not.toContain("grid-template-areas: 'a b' 'c c'")
    expect(kural(css, '.dui-grid-summary.dui-grid-summary--dengeli')).toMatch(/grid-template-rows: auto 1fr/)
  })
})

describe('Tur 85b · 4 Akış haritası işareti', () => {
  const NODES = [
    { id: 'f:a', label: 'Firma A', column: 0 },
    { id: 'd:a', label: 'Gıda ambalaj grubu', column: 1 },
    { id: 't:a', label: 'Tedarikçi Anadolu', column: 2 },
  ]
  const LINKS = [
    { source: 'f:a', target: 'd:a', value: 100 },
    { source: 'd:a', target: 't:a', value: 100 },
  ]
  const METIN = 'faturası gelmemiş (tümü) · 1,2 Mn TL'

  function harita(genislik: number) {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        cb: ResizeObserverCallback
        constructor(cb: ResizeObserverCallback) {
          this.cb = cb
        }
        observe() {
          this.cb([{ contentRect: { width: genislik } } as ResizeObserverEntry], this as unknown as ResizeObserver)
        }
        disconnect() {}
        unobserve() {}
      },
    )
    return render(<FlowMap nodes={NODES} links={LINKS} columns={['Firma', 'Grup', 'Tedarikçi']} formatValue={(v) => `${v} TL`} label="Akış" markers={[{ nodeId: 'd:a', text: METIN, tone: 'warn', icon: 'file-x' }]} />)
  }
  const isaret = (c: HTMLElement) => c.querySelector('.dui-flow__marker') as SVGGElement

  it('kesişen kutu varsa tam yazı sığmaz; kesişmiyorsa sığar', () => {
    const k = { x0: 100, x1: 200, y0: 10, y1: 30 }
    expect(isaretTamSigar({ x0: 150, x1: 300, y0: 12, y1: 28 }, [k])).toBe(false)
    expect(isaretTamSigar({ x0: 210, x1: 300, y0: 12, y1: 28 }, [k])).toBe(true)
    expect(isaretTamSigar({ x0: 150, x1: 300, y0: 40, y1: 60 }, [k])).toBe(true)
  })

  it('dar haritada (760) işaret kısa: ikon, tam metin ipucunda; komşu etiket görünür kalır', () => {
    const { container } = harita(760)
    const g = isaret(container)
    expect(g.querySelector('text')).toBeNull()
    expect(g.querySelector('title')?.textContent).toBe(METIN)
    expect(g.querySelector('rect')?.getAttribute('width')).toBe('32')
    expect(container.textContent).toContain('Tedarikçi Anadolu')
  })

  it('geniş haritada (1800) işaret tam yazılı', () => {
    const { container } = harita(1800)
    const g = isaret(container)
    expect(g.querySelector('text')?.textContent).toBe(METIN)
    expect(g.querySelector('title')).toBeNull()
  })
})
