import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'
import { TotalList } from '../ui/TotalList'
import type { Column } from '../ui/DataTable'

/**
 * Tur 61-G — sonsuz yüklemeli tablo KENDİLİĞİNDEN sayfa çekmez. Sonraki sayfa yalnız (a) tabloyu TAŞIYAN kabın (ata/belge)
 * kullanıcı kaydırmasıyla ve tablonun sonu gerçekten görünür bandda iken, ya da (b) kap kaydırılamıyorsa (çıkışsız kalmasın)
 * gelir. jsdom düzen yapmaz: tarayıcıdaki ölçü (e2e teşhisi: kök 2444/2444, çekmece gövdesi 2696/804) sınıf adına göre
 * taklit edilir. Kasten kırmızı: eski kodda 1–3 kırmızıydı (RAPOR-61G).
 */
type Satir = { id: number; ad: string }
const SUTUNLAR: Column<Satir>[] = [{ key: 'ad', header: 'Ad', cell: (r) => r.ad, compact: 'id' }]
const satirlar = (n: number) => Array.from({ length: n }, (_, i) => ({ id: i, ad: `Satır ${i}` }))

/** sınıf → ölçü; `kap` = kaydıran ata (çekmece gövdesi), `tablo` = DataTable kökü */
let olcu: { kap: { sh: number; ch: number; top: number; bottom: number }; tablo: { top: number; bottom: number } }
const tanimlar: [string, PropertyDescriptor | undefined][] = []
function tanimla(ad: string, d: PropertyDescriptor) {
  tanimlar.push([ad, Object.getOwnPropertyDescriptor(HTMLElement.prototype, ad)])
  Object.defineProperty(HTMLElement.prototype, ad, { configurable: true, ...d })
}
const rect = (top: number, bottom: number) => ({ top, bottom, left: 0, right: 800, width: 800, height: bottom - top, x: 0, y: top, toJSON: () => ({}) }) as DOMRect

beforeEach(() => {
  tanimla('clientHeight', {
    get(this: HTMLElement) {
      if (this.classList.contains('kap')) return olcu.kap.ch
      if (this.classList.contains('dui-table')) return olcu.tablo.bottom - olcu.tablo.top
      return 0
    },
  })
  tanimla('scrollHeight', {
    get(this: HTMLElement) {
      if (this.classList.contains('kap')) return olcu.kap.sh
      if (this.classList.contains('dui-table')) return olcu.tablo.bottom - olcu.tablo.top // sayfa kipi: kök dikey KAYMAZ
      return 0
    },
  })
  tanimla('getBoundingClientRect', {
    value(this: HTMLElement) {
      if (this.classList.contains('kap')) return rect(olcu.kap.top, olcu.kap.bottom)
      if (this.classList.contains('dui-table')) return rect(olcu.tablo.top, olcu.tablo.bottom)
      return rect(0, 0)
    },
  })
})
afterEach(() => {
  for (const [ad, d] of tanimlar.splice(0).reverse()) {
    if (d) Object.defineProperty(HTMLElement.prototype, ad, d)
    else delete (HTMLElement.prototype as unknown as Record<string, unknown>)[ad]
  }
})

function ciz(onLoadMore: () => void, n = 20) {
  const liste = (
    <TotalList title="Ürünler" label="Deneme listesi" rows={satirlar(n)} total={47} columns={SUTUNLAR} rowKey={(r) => String(r.id)} mode="sekme" tabLabel="Ürünler" onLoadMore={onLoadMore} fitWidth={420} />
  )
  const agac = () => (
    <div>
      <div className="kap" style={{ overflowY: 'auto' }}>
        <div style={{ height: 300 }}>başlık / sekmeler</div>
        {liste}
      </div>
      <div className="komsu" style={{ overflowY: 'auto' }}>
        komşu kap
      </div>
    </div>
  )
  const r = render(agac())
  return { ...r, kap: r.container.querySelector('.kap') as HTMLElement, komsu: r.container.querySelector('.komsu') as HTMLElement, agac }
}

describe('Tur 61-G — sonsuz yüklemeli tablo kendiliğinden sayfa çekmez', () => {
  it('ilk çizim + yeniden çizim: kap kaydırılabiliyor, tablo sonu ekranın altında → YÜKLEME YOK ("20 / 47" kalır)', () => {
    // e2e teşhisi (1600×1000): çekmece gövdesi taşıyor (sh 2696 > ch 804), tablo sonu bandın çok altında
    olcu = { kap: { sh: 2696, ch: 768, top: 0, bottom: 768 }, tablo: { top: 340, bottom: 340 + 20 * 52 } }
    const yukle = vi.fn()
    const r = ciz(yukle)
    for (let i = 0; i < 3; i++) r.rerender(r.agac()) // her çizim (eski: TotalList'in bağımlılıksız etkisi)
    expect(yukle).not.toHaveBeenCalled()
    expect(r.container.textContent).toMatch(/20\s*\/\s*47/)
  })

  it('ilgisiz (komşu) kabın kaydırması bu listeyi yüklemez; TAŞIYAN kabın kaydırması sonda yükler', () => {
    // tablo sonu görünür bandda, ama kap hâlâ aşağı kayabiliyor → ilk çizimde yükleme yok
    olcu = { kap: { sh: 2696, ch: 768, top: 0, bottom: 768 }, tablo: { top: -300, bottom: 700 } }
    const yukle = vi.fn()
    const r = ciz(yukle)
    fireEvent.scroll(r.komsu)
    expect(yukle).not.toHaveBeenCalled()
    fireEvent.scroll(r.kap)
    expect(yukle).toHaveBeenCalledTimes(1)
  })

  it('tablo bandın altından başlıyorsa (ofset) kullanıcı kaydırması sona varmadan yüklemez', () => {
    // tablo kabın 340 px aşağısından başlar; 20 satır (1040 px) bandın (768) altına taşar
    olcu = { kap: { sh: 2696, ch: 768, top: 0, bottom: 768 }, tablo: { top: 340, bottom: 340 + 20 * 52 } }
    const yukle = vi.fn()
    const r = ciz(yukle)
    olcu.tablo = { top: 200, bottom: 200 + 20 * 52 } // 140 px kaydırdı: son satırlar hâlâ görünmüyor
    fireEvent.scroll(r.kap)
    expect(yukle).not.toHaveBeenCalled()
    olcu.tablo = { top: -300, bottom: -300 + 20 * 52 } // sona geldi: alt kenar bandın içinde
    fireEvent.scroll(r.kap)
    expect(yukle).toHaveBeenCalledTimes(1)
  })

  it('kaydırılamayan kap (içerik sığıyor) çıkışsız kalmaz: sıradaki dilim kendiliğinden gelir', () => {
    olcu = { kap: { sh: 700, ch: 768, top: 0, bottom: 768 }, tablo: { top: 0, bottom: 640 } }
    const yukle = vi.fn()
    ciz(yukle)
    expect(yukle).toHaveBeenCalledTimes(1)
  })

  it('düzen ölçülmemişken (yükseklik 0) karar verilmez', () => {
    olcu = { kap: { sh: 0, ch: 0, top: 0, bottom: 0 }, tablo: { top: 0, bottom: 0 } }
    const yukle = vi.fn()
    ciz(yukle)
    expect(yukle).not.toHaveBeenCalled()
  })
})

// ── Tur 61-H (DOGRULAMA-61B Ş1): olaysız düzen değişimi + çıkışsız liste düğmesi ─────────────────────────────────────────
// jsdom'da ResizeObserver yok: sahte gözlemci, tarayıcının "boyut değişti" bildirimini elle verir (`boyutDegisti`).
// Kasten kırmızı: DataTable'daki ResizeObserver bloğu silinince 1. test, TotalList'teki düğme dalı silinince 3. test kırmızı.
describe('Tur 61-H — kap olaysız kısalınca ve kaydırılamayan kapta liste çıkışsız kalmaz', () => {
  let gozlemciler: { cb: () => void; hedef: Set<Element> }[] = []
  /** doğruysa gözlemcinin ilk bildirimi `observe` anında (React yeniden çizmeden, aynı düzende) gelir */
  let aninda = false
  beforeEach(() => {
    gozlemciler = []
    aninda = false
    class SahteRO {
      private k: { cb: () => void; hedef: Set<Element> }
      constructor(cb: () => void) {
        this.k = { cb, hedef: new Set() }
        gozlemciler.push(this.k)
      }
      observe(e: Element) {
        if (aninda && this.k.hedef.size === 0) this.k.cb()
        this.k.hedef.add(e)
      }
      unobserve(e: Element) {
        this.k.hedef.delete(e)
      }
      disconnect() {
        this.k.hedef.clear()
      }
    }
    vi.stubGlobal('ResizeObserver', SahteRO)
  })
  afterEach(() => vi.unstubAllGlobals())
  /** `el` izlenen her gözlemciye boyut bildirimi (tarayıcı: düzen sonrası) */
  const boyutDegisti = (el: Element) =>
    act(() => {
      for (const g of gozlemciler) if (g.hedef.has(el)) g.cb()
    })

  it('kap kaydırılabilirken üstteki içerik OLAYSIZ kısalır (kaydırma yok, pencere aynı) → sıradaki dilim gelir', () => {
    // önce: kap taşıyor, tablo sonu bandın altında → yükleme yok (61-G garantisi)
    olcu = { kap: { sh: 2696, ch: 768, top: 0, bottom: 768 }, tablo: { top: 340, bottom: 340 + 20 * 52 } }
    const yukle = vi.fn()
    const r = ciz(yukle)
    boyutDegisti(r.kap) // ilk gözlem bildirimi: hâlâ kaydırılabilir → yükleme yok
    expect(yukle).not.toHaveBeenCalled()
    // üstteki başlık/sekme şeridi kısaldı: kap artık taşmıyor, tablo sonu bandın içinde; scrollTop=0, kaydırma olayı YOK
    olcu = { kap: { sh: 700, ch: 768, top: 0, bottom: 768 }, tablo: { top: 40, bottom: 40 + 12 * 52 } }
    r.rerender(r.agac())
    r.rerender(r.agac())
    const kisalan = r.kap.firstElementChild as HTMLElement
    boyutDegisti(kisalan)
    expect(yukle).toHaveBeenCalledTimes(1)
  })

  it('kaydırılamayan kapta ilk ölçüm + gözlemcinin ilk bildirimi (aynı düzen) tek dilim çeker (çift yükleme yok)', () => {
    // eldeki 47 satırın 20'si görünür; düzen görünen satıra bağlı: 20 satırda kap taşmaz, 40 satırda taşar (kaydırılabilir)
    const gorunen = () => Number(/(\d+)\s*\/\s*47/.exec(document.body.textContent ?? '')?.[1] ?? 20)
    olcu = {
      kap: { get sh() { return gorunen() > 20 ? 2696 : 700 }, ch: 768, top: 0, bottom: 768 },
      tablo: { top: 0, get bottom() { return gorunen() * 52 / 1.625 } }, // 20 → 640 (bandda), 40 → 1280 (bandın altında)
    }
    aninda = true
    const r = ciz(vi.fn(), 47)
    expect(r.container.textContent).toMatch(/40\s*\/\s*47/) // bir dilim (çift ölçüm iki dilim çekseydi 47 / 47)
  })

  it('kaydırılamayan kapta tablo sonu görünmüyorsa (kırpılmış) "Sonraki N yükle" düğmesi çıkar ve yükler', () => {
    olcu = { kap: { sh: 700, ch: 768, top: 0, bottom: 768 }, tablo: { top: 0, bottom: 1040 } }
    const yukle = vi.fn()
    const r = ciz(yukle)
    expect(yukle).not.toHaveBeenCalled() // sonu görünmüyor → kendiliğinden yükleme yok
    expect(r.container.textContent).toMatch(/20\s*\/\s*47/)
    fireEvent.click(screen.getByRole('button', { name: 'Sonraki 20 yükle' }))
    expect(yukle).toHaveBeenCalledTimes(1)
  })

  it('kaydırılabilen kapta düğme yok (yükleme kullanıcının kaydırmasıyla)', () => {
    olcu = { kap: { sh: 2696, ch: 768, top: 0, bottom: 768 }, tablo: { top: 340, bottom: 340 + 20 * 52 } }
    const r = ciz(vi.fn())
    boyutDegisti(r.kap)
    expect(screen.queryByRole('button', { name: /Sonraki \d+ yükle/ })).toBeNull()
    expect(r.container.textContent).toMatch(/20\s*\/\s*47/)
  })
})

// ── Detektör (bug SINIFI): "kap taşmıyor → kendiliğinden sonraki sayfa" kararını DataTable dışında kuran kod ──────────────
// Sayfa kipinde (Mesaj 40) tablo kökü ve çoğu sarmal dikey KAYMAZ; kendi `scrollHeight ≤ clientHeight`ını ölçen her
// "kısa içerik" kararı tarayıcıda hep doğru çıkar ve listeyi sonuna kadar kendiliğinden yükler (Tur 61-G kökü).
// Sonsuz yükleme kararı tek kapıdadır: DataTable `onNearEnd` (kaydıran ata + tablonun alt kenarı).
const KOK = resolve(__dirname, '..')
function kaynaklar(dizin: string): string[] {
  return readdirSync(dizin, { withFileTypes: true }).flatMap((g) => {
    const yol = join(dizin, g.name)
    if (g.isDirectory()) return g.name === 'test' ? [] : kaynaklar(yol)
    return /\.(ts|tsx)$/.test(g.name) && !/\.test\.tsx?$/.test(g.name) ? [yol] : []
  })
}
describe('Tur 61-G detektör — kendi taşmasını ölçüp kendiliğinden yükleyen liste yok', () => {
  it('kaynakta "scrollHeight <= clientHeight" (kısa içerik) kararı yok', () => {
    const desen = /scrollHeight\s*<=?\s*[\w.?]*clientHeight|(?<!\+\s*[\w.?]*)clientHeight\s*>=?\s*[\w.?]*scrollHeight/ // `scrollTop + clientHeight >= …` = kullanıcı kaydırması, serbest
    const bulunan = kaynaklar(KOK).filter((f) => desen.test(readFileSync(f, 'utf8'))).map((f) => relative(KOK, f))
    expect(bulunan).toEqual([])
  })
  it('sonsuz yükleme yalnız DataTable `onNearEnd` kapısından: liste bileşenleri yüklemeyi etkide çağırmaz', () => {
    // TotalList/drawer'lar `onLoadMore`/`dahasi`yi yalnız tablo olayına (onNearEnd) bağlar; useEffect içinden çağrı = kendiliğinden yükleme
    const desen = /useEffect\(\(\)\s*=>\s*\{[^}]*\b(ilerle|onLoadMore|dahasi)\(\)/
    const bulunan = kaynaklar(KOK).filter((f) => desen.test(readFileSync(f, 'utf8'))).map((f) => relative(KOK, f))
    expect(bulunan).toEqual([])
  })
})
