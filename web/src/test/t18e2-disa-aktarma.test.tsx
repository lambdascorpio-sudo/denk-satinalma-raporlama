/**
 * Tur 18E2 — dışa aktarma tek kuralı + indirme hata yolu (KAPI kararı). Uydurma adresler; ağ sahte (fetch taklidi).
 * - Etiket (Tur 61-C, K1: ad eylem sözlüğünden): seçim varsa "Excel · seçili N", yoksa "Excel"; `e` ile düğme AYNI adresi indirir.
 * - `e`: değiştirici tuşla, yazı alanında, kısayol kapalıyken (Listeler bölümü) hiçbir şey yapmaz.
 * - Hata yolu: fetch → blob; 401 → oturum dinleyicisi (giriş ekranı), bildirim yok; diğer hata → Türkçe bildirim;
 *   sayfa terk edilmez. Sunucu `X-Secim-Atlanan` dediyse bilgi bildirimi.
 * - Kaynak taraması: sayfalarda `window.location.assign` ya da `<a … download>` indirme noktası kalmadı.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { onAuthFailure } from '../api/client'
import { DisaAktarDugmesi, IndirmeBildirimi } from '../components/IndirmeBildirimi'
import { disaAktarEtiketi, indirmeBildiriminiKapat, useDisaAktar, type DisaAktarSecenek } from '../components/indirme'

const here = dirname(fileURLToPath(import.meta.url))

function Sahne(o: DisaAktarSecenek & { input?: boolean }) {
  const da = useDisaAktar(o)
  return (
    <>
      <DisaAktarDugmesi da={da} testId="excel" />
      {o.input && <input aria-label="ara" />}
      <IndirmeBildirimi />
    </>
  )
}

function ciz(o: DisaAktarSecenek & { input?: boolean }) {
  return render(
    <MemoryRouter initialEntries={['/liste']}>
      <Sahne {...o} />
    </MemoryRouter>,
  )
}

type Yanit = { status: number; body?: unknown; headers?: Record<string, string>; blob?: boolean }
function sahteAg(y: Yanit) {
  const f = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    expect(init.credentials).toBe('include')
    void input
    if (y.blob) return new Response(new Blob(['PK']), { status: y.status, headers: { 'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'content-disposition': 'attachment; filename="siparisler.xlsx"', ...(y.headers ?? {}) } })
    return new Response(JSON.stringify(y.body ?? {}), { status: y.status, headers: { 'content-type': 'application/json', ...(y.headers ?? {}) } })
  })
  vi.stubGlobal('fetch', f)
  return f
}

const SECIM = '/api/export/orders.xlsx?secim=siparis%3A1%7C2%7C3'
const LISTE = '/api/export/orders.xlsx?year=2025'
let tiklanan: string[] = []

beforeEach(() => {
  tiklanan = []
  Object.assign(URL, { createObjectURL: () => 'blob:sahte', revokeObjectURL: () => undefined })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    tiklanan.push(this.download)
  })
})
afterEach(() => {
  act(() => indirmeBildiriminiKapat())
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Tek kural: etiket + `e` + düğme', () => {
  it('etiket seçim sayısını söyler', () => {
    expect(disaAktarEtiketi(0)).toBe('Excel')
    expect(disaAktarEtiketi(3)).toBe('Excel · seçili 3')
    expect(disaAktarEtiketi(1250)).toBe('Excel · seçili 1.250')
  })

  it('seçim varken düğme de `e` de SEÇİMİ indirir; düğme etiketi "Excel · seçili N"', async () => {
    const f = sahteAg({ status: 200, blob: true })
    ciz({ secimSayisi: 3, secimUrl: SECIM, listeUrl: LISTE })
    const btn = screen.getByTestId('excel')
    expect(btn).toHaveAccessibleName('Excel · seçili 3')
    expect(btn).toHaveAttribute('data-url', SECIM)
    fireEvent.click(btn)
    await waitFor(() => expect(f).toHaveBeenCalledTimes(1))
    fireEvent.keyDown(document, { key: 'e' })
    await waitFor(() => expect(f).toHaveBeenCalledTimes(2))
    expect(f.mock.calls.map((c) => String(c[0]))).toEqual([SECIM, SECIM])
    await waitFor(() => expect(tiklanan).toEqual(['siparisler.xlsx', 'siparisler.xlsx']))
  })

  it('seçim yokken ikisi de ekrandaki süzgeçli listeyi indirir', async () => {
    const f = sahteAg({ status: 200, blob: true })
    ciz({ secimSayisi: 0, secimUrl: null, listeUrl: LISTE })
    expect(screen.getByTestId('excel')).toHaveAccessibleName('Excel')
    fireEvent.keyDown(document, { key: 'e' })
    // Tur 67-A: aynı adres inerken ikinci istek yok sayılır (çift tıklama engeli) — ikincisi ilk indirme bitince
    await waitFor(() => expect(tiklanan).toEqual(['siparisler.xlsx']))
    fireEvent.click(screen.getByTestId('excel'))
    await waitFor(() => expect(f).toHaveBeenCalledTimes(2))
    expect(f.mock.calls.map((c) => String(c[0]))).toEqual([LISTE, LISTE])
  })

  it('Tur 67-A: aynı adres inerken ikinci tetikleme yeni istek açmaz (çift tıklama engeli)', async () => {
    let bitir: (r: Response) => void = () => undefined
    const f = vi.fn(() => new Promise<Response>((r) => (bitir = r)))
    vi.stubGlobal('fetch', f)
    ciz({ secimSayisi: 0, secimUrl: null, listeUrl: LISTE })
    fireEvent.keyDown(document, { key: 'e' })
    fireEvent.click(screen.getByTestId('excel'))
    await waitFor(() => expect(f).toHaveBeenCalledTimes(1))
    await act(async () => bitir(new Response(new Blob(['PK']), { status: 200, headers: { 'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'content-disposition': 'attachment; filename="siparisler.xlsx"' } })))
    await waitFor(() => expect(tiklanan).toEqual(['siparisler.xlsx']))
    expect(f).toHaveBeenCalledTimes(1)
  })

  it('`e`: Listeler bölümünde (kısayol kapalı), değiştirici tuşla ve yazı alanında hiçbir şey yapmaz', async () => {
    const f = sahteAg({ status: 200, blob: true })
    const { unmount } = ciz({ secimSayisi: 2, secimUrl: SECIM, listeUrl: LISTE, kisayol: false })
    fireEvent.keyDown(document, { key: 'e' })
    unmount()
    ciz({ secimSayisi: 2, secimUrl: SECIM, listeUrl: LISTE, input: true })
    fireEvent.keyDown(document, { key: 'e', ctrlKey: true })
    fireEvent.keyDown(document, { key: 'e', metaKey: true })
    fireEvent.keyDown(document, { key: 'e', altKey: true })
    fireEvent.keyDown(screen.getByRole('textbox', { name: 'ara' }), { key: 'e' })
    await new Promise((r) => setTimeout(r, 20))
    expect(f).not.toHaveBeenCalled()
  })

  it('sınırı aşan seçim tüm listeye DÜŞMEZ: indirme yok, açık bildirim', async () => {
    const f = sahteAg({ status: 200, blob: true })
    ciz({ secimSayisi: 1001, secimUrl: SECIM, listeUrl: LISTE })
    fireEvent.keyDown(document, { key: 'e' })
    expect(await screen.findByTestId('indirme-bildirimi')).toHaveTextContent('en çok 1.000')
    expect(f).not.toHaveBeenCalled()
  })
})

describe('İndirme hata yolu', () => {
  it('sunucu hatası → Türkçe bildirim (ham JSON sayfası yok, sayfa terk edilmez)', async () => {
    sahteAg({ status: 400, body: { detail: 'en çok 1000 kalem seçilebilir' } })
    const once = window.location.href
    ciz({ secimSayisi: 0, secimUrl: null, listeUrl: LISTE })
    fireEvent.click(screen.getByTestId('excel'))
    const b = await screen.findByTestId('indirme-bildirimi')
    expect(b).toHaveTextContent('Excel indirilemedi')
    expect(b).toHaveTextContent('en çok 1000 kalem seçilebilir')
    expect(window.location.href).toBe(once)
    expect(tiklanan).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Bildirimi kapat' }))
    expect(screen.queryByTestId('indirme-bildirimi')).toBeNull()
  })

  it('ağ yok → "Sunucuya ulaşılamadı" bildirimi', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('ağ'))))
    ciz({ secimSayisi: 0, secimUrl: null, listeUrl: LISTE })
    fireEvent.click(screen.getByTestId('excel'))
    expect(await screen.findByTestId('indirme-bildirimi')).toHaveTextContent('Sunucuya ulaşılamadı')
  })

  it('401 → oturum dinleyicisi (giriş ekranına düşer); hata bildirimi yok', async () => {
    sahteAg({ status: 401, body: { detail: 'Giriş yapılmamış' } })
    const dinleyici = vi.fn()
    const birak = onAuthFailure(dinleyici)
    try {
      ciz({ secimSayisi: 0, secimUrl: null, listeUrl: LISTE })
      fireEvent.keyDown(document, { key: 'e' })
      await waitFor(() => expect(dinleyici).toHaveBeenCalledWith(401))
      expect(screen.queryByTestId('indirme-bildirimi')).toBeNull()
      expect(tiklanan).toEqual([])
    } finally {
      birak()
    }
  })

  it('sunucu seçimden kayıt düşürdüyse (X-Secim-Atlanan) indirme sürer + bilgi bildirimi', async () => {
    sahteAg({ status: 200, blob: true, headers: { 'X-Secim-Atlanan': '2' } })
    ciz({ secimSayisi: 3, secimUrl: SECIM, listeUrl: LISTE })
    fireEvent.click(screen.getByTestId('excel'))
    const b = await screen.findByTestId('indirme-bildirimi')
    expect(b).toHaveTextContent('seçili 2 kayıt atlandı')
    expect(tiklanan).toEqual(['siparisler.xlsx'])
  })
})

describe('Kaynak taraması: indirme yalnız ortak yardımcıdan', () => {
  function dosyalar(kok: string): string[] {
    return readdirSync(kok).flatMap((ad) => {
      const p = join(kok, ad)
      if (statSync(p).isDirectory()) return ad === 'test' || ad === 'node_modules' ? [] : dosyalar(p)
      return /\.(tsx?)$/.test(ad) && !/\.test\./.test(ad) ? [p] : []
    })
  }
  it('sayfalarda window.location.assign ya da <a … download> indirme noktası yok', () => {
    const src = resolve(here, '..')
    const ihlal: string[] = []
    for (const p of dosyalar(src)) {
      const m = readFileSync(p, 'utf8')
      if (/window\.location\.assign\(/.test(m)) ihlal.push(`${p}: location.assign`)
      if (/<a\b[^>]*\bdownload\b/.test(m)) ihlal.push(`${p}: <a download>`)
    }
    expect(ihlal).toEqual([])
  })
})
