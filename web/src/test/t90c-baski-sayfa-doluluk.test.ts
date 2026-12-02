// Tur 90-C (karar, dönem özeti PDF'inde seyrek sayfa): baskıda tablo satırları sayfayı doldurur. Satır bölünmez, ama tablo
// ya da tablonun kabı bütün kalmak için yeni sayfaya atlamaz; zorunlu sayfa kırılması yalnız izinli bloklarda (özet sayfası,
// çağıranın `dui-printbreak` dediği bölüm). Kalabalık tabloda uzun Not sütunu ezilip satırı sayfa boyuna uzatmaz.
// Bu dosya CSS'i tarar (ekran ölçümü Playwright PDF'inde: scratchpad t90/c2).
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

type Kural = { secici: string; medya: string[]; bildirim: Map<string, string> }

const oku = (p: string) => readFileSync(resolve(__dirname, p), 'utf8').replace(/\r\n/g, '\n').replace(/\/\*[\s\S]*?\*\//g, '')

/** Düz kural + iç içe @media; başka at-kural (@page vb.) atlanır. */
function ayristir(css: string, medya: string[] = [], out: Kural[] = []): Kural[] {
  let i = 0
  while (i < css.length) {
    const ac = css.indexOf('{', i)
    if (ac < 0) break
    const bas = css.slice(i, ac).trim()
    let d = 1
    let j = ac + 1
    while (j < css.length && d > 0) {
      if (css[j] === '{') d++
      else if (css[j] === '}') d--
      j++
    }
    const govde = css.slice(ac + 1, j - 1)
    if (bas.startsWith('@media')) ayristir(govde, [...medya, bas.slice(6).trim()], out)
    else if (!bas.startsWith('@')) {
      const bildirim = new Map<string, string>()
      for (const b of govde.split(';')) {
        const k = b.indexOf(':')
        if (k > 0) bildirim.set(b.slice(0, k).trim(), b.slice(k + 1).trim())
      }
      out.push({ secici: bas, medya, bildirim })
    }
    i = j
  }
  return out
}

const kurallar = ayristir(oku('../ui/print.css'))
const baski = kurallar.filter((k) => k.medya.some((m) => /\bprint\b/.test(m)))
const seciciler = (k: Kural) => k.secici.split(',').map((s) => s.trim())
const deger = (k: Kural, ozellik: string) => (k.bildirim.get(ozellik) ?? '').replace(/\s*!important/, '').trim()

/** Tablonun kabı ve tablo öğesi: bunlardan birine `break-inside: avoid` verilirse az satırlı sayfa geri gelir. */
const KAP = /(?:^|\s|>)\.dui-(?:gtable(?:__wrap)?|card|cati-kart|cati-olcu|cati-tavan|rapor-sutun|rapor-govde|pageframe|tf|kayma|tarama(?:__icerik)?)(?![\w-])(?:[.:[][^\s]*)?$/
/** Zorunlu sayfa kırılmasına izinli bloklar (yönetici özeti ayrı sayfa — karar; çağıranın açık `dui-printbreak` dediği bölüm). */
const KIRMA_IZINLI = new Set(['.dui-ozet-sayfa', '.dui-printbreak'])

describe('baskıda sayfa doluluğu (Tur 90-C)', () => {
  it('tablo ve tablonun kabı bölünmezlik almaz (break-inside: avoid yok)', () => {
    const ihlal = baski.flatMap((k) =>
      seciciler(k)
        .filter((s) => KAP.test(s))
        .filter(() => /avoid/.test(deger(k, 'break-inside')) || /avoid/.test(deger(k, 'page-break-inside')))
    )
    expect(ihlal).toEqual([])
  })

  it('tarama ölçüsü gerçekten kabı yakalar (kasıtlı ihlal yakalanır)', () => {
    const sahte = ayristir('@media print { .dui-gtable__wrap { break-inside: avoid; } .dui-card.x { page-break-inside: avoid } .dui-gtable__block { break-inside: avoid } }')
    const yakalanan = sahte.flatMap((k) => seciciler(k).filter((s) => KAP.test(s) && /avoid/.test(deger(k, 'break-inside') + deger(k, 'page-break-inside'))))
    expect(yakalanan).toEqual(['.dui-gtable__wrap', '.dui-card.x'])
  })

  it('zorunlu sayfa kırılması yalnız izinli bloklarda', () => {
    const zorunlu = (v: string) => /\b(page|always|left|right)\b/.test(v)
    const kiran = baski
      .filter((k) => ['break-before', 'break-after', 'page-break-before', 'page-break-after'].some((o) => zorunlu(deger(k, o))))
      .flatMap(seciciler)
    expect(kiran.filter((s) => !KIRMA_IZINLI.has(s))).toEqual([])
    expect(kiran).toContain('.dui-ozet-sayfa') // yönetici özeti ayrı sayfa kalır
  })

  it('satır bölünmez; tablonun ilk/grupsuz parçası akar; toplam yalnız son sayfada; başlık her sayfada', () => {
    /** seçicinin o özelliği taşıyan SON kuralı (sonraki kural öncekini ezer) */
    const son = (s: string, o: string) => deger(baski.filter((k) => seciciler(k).includes(s) && k.bildirim.has(o)).at(-1)!, o)
    expect(son('.dui-gtable tr', 'break-inside')).toBe('avoid')
    expect(son('.dui-gtable__block--flow', 'break-inside')).toBe('auto')
    expect(son('.dui-gtable tfoot', 'display')).toBe('table-row-group')
    expect(son('.dui-gtable thead', 'display')).toBe('table-header-group')
  })

  it('kalabalık tabloda sayı bölünmez ama birim boşlukta alt satıra iner; sarılan Not en az 12 em', () => {
    const say = baski.find((k) => seciciler(k).includes('.dui-gtable.dui-gtable--cok-sik td.dui-gtable__end'))!
    expect(seciciler(say)).toContain('.dui-gtable.dui-gtable--sik td.dui-gtable__end')
    expect(deger(say, 'white-space')).toBe('normal')
    expect(deger(say, 'overflow-wrap')).toBe('normal') // anywhere değil: rakam ortadan bölünmez
    const not = baski.find((k) => seciciler(k).some((s) => s.endsWith('span.dui-gtable__not--sar')))!
    expect(deger(not, 'min-width')).toBe('12em')
  })
})
