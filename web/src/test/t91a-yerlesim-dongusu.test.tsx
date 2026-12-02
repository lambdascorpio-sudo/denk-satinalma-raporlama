/**
 * Tur 91-A (karar 2026-11-25: "İlk 10" yapınca hazır rapor ekranı sürekli titriyor). Kök: rapor gövdesinin genişliği
 * sayfa kaydırma çubuğu çıkınca ~15 px daralır → bir sütun daha gizlenir → Not sütunu genişler, satırlar kısalır →
 * sayfa sığar, çubuk kaybolur → genişlik geri gelir → sütun geri gelir → satırlar uzar → çubuk çıkar… (KAPI ölçümü:
 * 1295×1468'de 1,5 sn'de ~75 yerleşim değişimi). Düzeltme ui.css: kaydırıcılarda `scrollbar-gutter: stable` — pay hep
 * ayrılır, ölçülen genişlik çubuktan bağımsız.
 *
 * jsdom yerleşim yapmaz: tarayıcı SAHTE ölçümle taklit edilir. Gövde genişliği = pencere − (çubuk payı ayrılıyorsa 15);
 * pay `stable` iken HER ZAMAN, değilse yalnız çubuk varken ayrılır. Çubuk = içerik uzun = az sütun gizli (geniş Not,
 * dar Not → satır uzar). Kasten kırmızı: ui.css'teki `html { scrollbar-gutter: stable }` silinince 2. test kırmızı.
 * Veri UYDURMA.
 */
import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { waitFor } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'

const CUBUK = 15
const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
/** seçicinin İLK kural bloğu (ilk `{`…`}`) */
const blok = (secici: string) => {
  const i = css.search(new RegExp(`(^|\\n)${secici.replace(/[.]/g, '\\.')} \\{`))
  return i < 0 ? '' : css.slice(i, css.indexOf('}', i))
}
const payStabil = /scrollbar-gutter:\s*stable/.test(blok('html'))

const NOT = 'kazanan teklif vermemiş — sipariş fiyatına %1 içindeki teklif hariç talebin teklifleri diğer sayıldı · 5 kalem: önceki teklif'
const SUTUNLAR = [
  { anahtar: 'urun', baslik: 'Ürün', tur: 'text', grup: null },
  { anahtar: 'kod', baslik: 'Ürün kodu', tur: 'text', grup: null },
  ...['Adet', 'Ort. fiyat', 'Vade', 'Bizim', 'Diğer', 'Bizim vade', 'Diğer vade', 'Kıyas', 'Sipariş', 'Kalem'].map((b, i) => ({ anahtar: `s${i}`, baslik: b, tur: 'num', grup: null })),
  { anahtar: 'tasarruf', baslik: 'Tasarruf TL', tur: 'money', grup: null },
  { anahtar: 'harcama', baslik: 'Harcama TL', tur: 'money', grup: null },
  { anahtar: 'neden', baslik: 'Not', tur: 'text', grup: null },
]
const SATIRLAR = Array.from({ length: 10 }, (_, i) => ({
  urun: `Ürün ${i + 1}`, kod: `PK.E.1.01.0${i}`, ...Object.fromEntries(Array.from({ length: 10 }, (_, k) => [`s${k}`, 1000 + i * 17 + k])),
  tasarruf: 912_637 - i, harcama: 15_507_512 - i * 1000, neden: NOT,
}))
const RAPOR = {
  id: 'donem-ozeti', konu: 'teklif', soru: 'Dönem özeti: ürünler?', aciklama: 'Uydurma.', cevap: 'Uydurma cevap.', sayilar: [],
  tablo: { sutunlar: SUTUNLAR, satirlar: SATIRLAR, toplam: null, satir_sayisi: 10, kesildi: false, sirali_sutun: 'harcama' },
  grafik: null, dayanak: { kayit: 10, kur_yok: 0, veri_yok: [], kapsam_notu: null, uygulanmayan_suzgecler: [], notlar: [] },
  aralik: true, motor_tanimi: null, kilit: null, parametreler: [],
}
const ok = (body: unknown) => ({ status: 200, body })
const handler: Handler = (url) => {
  switch (url.pathname) {
    case '/api/auth/me': return ok(ADMIN)
    case '/api/analytics/companies': return ok(COMPANIES)
    case '/api/raporlar/katalog': return ok({ konular: [{ anahtar: 'teklif', ad: 'Teklif', raporlar: [{ id: 'donem-ozeti', soru: RAPOR.soru, aciklama: '' }] }] })
    case '/api/raporlar/hazir/donem-ozeti': return ok(RAPOR)
    case '/api/categories/': return ok({ tree: [] })
    case '/api/filters/values': return ok({ label: 'Sipariş tipi', total: 1, values: [{ value: 'PO001', count: 1 }], empty: { count: 0 } })
  }
  return undefined
}

// sahte tarayıcı: gövde genişliği `olcu()`ten; ResizeObserver elle tetiklenir (bir "kare")
let olcu: () => number = () => 0
const gozcular = new Set<{ cb: ResizeObserverCallback; ro: ResizeObserver }>()
beforeEach(() => {
  window.localStorage.clear()
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: false, media: q, onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }))
  vi.stubGlobal('ResizeObserver', class {
    o: { cb: ResizeObserverCallback; ro: ResizeObserver }
    constructor(cb: ResizeObserverCallback) { this.o = { cb, ro: this as unknown as ResizeObserver } }
    observe() { gozcular.add(this.o) }
    unobserve() {}
    disconnect() { gozcular.delete(this.o) }
  })
  const asil = HTMLElement.prototype.getBoundingClientRect
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.classList.contains('dui-rapor-govde')) { const w = olcu(); return { width: w, height: 600, top: 0, left: 0, right: w, bottom: 600, x: 0, y: 0, toJSON: () => ({}) } as DOMRect }
    return asil.call(this)
  })
})
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); gozcular.clear() })

const gizli = () => Number(document.querySelector('[data-testid=rapor-tablet-gizli]')?.textContent?.match(/\d+/)?.[0] ?? 0)
const kare = () => act(() => { for (const g of [...gozcular]) g.cb([], g.ro) })

/** Pencere W'de 15 px fark sütun gizlemeyi değiştiriyor mu: değiştiren ilk W ve iki durumun gizli sayısı */
async function esikBul() {
  let onceki: number | null = null
  for (let w = 600; w <= 2400; w += CUBUK) {
    olcu = () => w
    await kare()
    const g = gizli()
    if (onceki !== null && g !== onceki) return { W: w, darGizli: onceki, genisGizli: g }
    onceki = g
  }
  throw new Error('eşik bulunamadı')
}

/** Tarayıcı taklidi `kareSayisi` kare: çubuk = az gizli (uzun içerik); pay stabilse genişlik çubuktan bağımsız. */
async function oynat(W: number, genisGizli: number, stabil: boolean, kareSayisi = 12) {
  olcu = () => {
    const cubuk = gizli() <= genisGizli
    return stabil || cubuk ? W - CUBUK : W
  }
  const iz: number[] = []
  for (let i = 0; i < kareSayisi; i++) {
    await kare()
    iz.push(gizli())
  }
  return iz.slice(2).reduce((n, g, i, a) => (i && g !== a[i - 1] ? n + 1 : n), 0)
}

async function ac() {
  mockServer(handler)
  renderApp('/raporlar/hazir/donem-ozeti?bas=2025-07-01&bit=2025-09-30')
  await waitFor(() => { if (!document.querySelector('table[aria-label="Rapor tablosu"]')) throw new Error('tablo yok') }, { timeout: 4000 })
}

describe('hazır rapor: genişlik ↔ kaydırma çubuğu yerleşim döngüsü (Tur 91-A)', () => {
  it('mekanizma: çubuk payı sabit DEĞİLSE eşikte gizli sütun her karede gidip gelir (titreme yeniden üretilir)', async () => {
    await ac()
    const { W, darGizli, genisGizli } = await esikBul()
    expect(darGizli).toBeGreaterThan(genisGizli)
    expect(await oynat(W, genisGizli, false)).toBeGreaterThanOrEqual(8)
  }, 20000)

  it('ui.css kök kaydırıcıda payı sabitler → aynı eşikte yerleşim durur (0 değişim)', async () => {
    expect(payStabil, 'html { scrollbar-gutter: stable } yok').toBe(true)
    await ac()
    const { W, genisGizli } = await esikBul()
    expect(await oynat(W, genisGizli, payStabil)).toBe(0)
  }, 20000)

  it('tablo barındıran iç kaydırıcılar da payı sabitler (çekmece gövdesi, kip penceresi)', () => {
    for (const s of ['.dui-drawer__body', '.dui-modal__scroll']) expect(blok(s), s).toMatch(/scrollbar-gutter:\s*stable/)
  })
})
