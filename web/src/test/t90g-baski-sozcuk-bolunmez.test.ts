// Tur 90-G (KAPI, fatura fiyat sapması PDF'i): kâğıtta kısa etiket sütunu bir sözcükten dar kalıyor, "Farklı" "Farkl / ı" diye
// harf ortasından bölünüyordu. Kök neden: baskıda `td` için `overflow-wrap: anywhere` en dar genişliği sıfırlıyor. Kural:
// hücre sözcüğü harf ortasından bölmez (`break-word`: yalnız satıra sığmayan dev sözcük kırılır); `anywhere` yalnız (a) sayfayı
// aşacak kalabalık tablonun son çare kademesinde (`--en-sik`), (b) en az 6 em tabanı olan serbest metin/not sütununda (tablonun
// sayfa genişliği supabı: yapışık dev parça sütunu sayfa dışına itmez). Bu dosya CSS'i tarar (ölçüm Playwright PDF'inde: scratchpad t90g).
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

const seciciler = (k: Kural) => k.secici.split(',').map((s) => s.trim())
const deger = (k: Kural, ozellik: string) => (k.bildirim.get(ozellik) ?? '').replace(/\s*!important/, '').trim()
const baskiKurallari = (css: string) => ayristir(css).filter((k) => k.medya.some((m) => /\bprint\b/.test(m)))

/** em cinsinden taban (yoksa 0) */
const tabanEm = (k: Kural) => {
  const m = /^([\d.]+)em$/.exec(deger(k, 'min-width'))
  return m ? Number(m[1]) : 0
}
/** serbest metin/not hücresi: tabanı ≥ 6 em ise supap olarak `anywhere` alabilir */
const SUPAP = /td\.dui-tur-(?:metin|not)$/

/** Harf ortasından bölmeye izin veren (anywhere / break-all) ve izinli istisnaya (en sık kademe, tabanlı metin supabı) girmeyen hücre seçicileri. */
function harfBolenler(kurallar: Kural[]): string[] {
  return kurallar.flatMap((k) => {
    const bolen = deger(k, 'overflow-wrap') === 'anywhere' || deger(k, 'word-break') === 'break-all'
    if (!bolen) return []
    return seciciler(k)
      .filter((s) => /(?:^|\s)(?:td|th)(?![\w-])|\.dui-gtable(?![\w-])/.test(s) && !/(?<!:not\()\.dui-gtable--en-sik/.test(s))
      .filter((s) => !(SUPAP.test(s) && tabanEm(k) >= 6 && deger(k, 'word-break') !== 'break-all'))
  })
}

describe('baskıda sözcük harf ortasından bölünmez (Tur 90-G)', () => {
  const baski = baskiKurallari(oku('../ui/print.css'))

  it('tablo hücresi varsayılanı break-word; anywhere yalnız en sık kademede', () => {
    const td = baski.filter((k) => seciciler(k).includes('.dui-gtable td') && k.bildirim.has('overflow-wrap'))
    expect(deger(td[0]!, 'overflow-wrap')).toBe('break-word')
    expect(harfBolenler(baski)).toEqual([])
    const enSik = baski.find((k) => seciciler(k).includes('.dui-gtable--en-sik td'))!
    expect(deger(enSik, 'overflow-wrap')).toBe('anywhere') // son çare: sayfa genişliği aşılmaz
  })

  it('tarama ölçüsü kasıtlı ihlali yakalar', () => {
    const sahte = baskiKurallari(
      '@media print { .dui-gtable td { overflow-wrap: anywhere } .x td.y { word-break: break-all } .dui-gtable--en-sik td { overflow-wrap: anywhere }' +
        ' .dui-gtable:not(.dui-gtable--en-sik) td.dui-tur-durum { overflow-wrap: anywhere; min-width: 6em }' + // durum etiketi supap değil
        ' .dui-gtable:not(.dui-gtable--en-sik) td.dui-tur-metin { overflow-wrap: anywhere; min-width: 3em }' + // taban yetersiz
        ' .dui-gtable:not(.dui-gtable--en-sik) td.dui-tur-not { overflow-wrap: anywhere; min-width: 6em !important } }' // izinli supap
    )
    expect(harfBolenler(sahte)).toEqual([
      '.dui-gtable td',
      '.x td.y',
      '.dui-gtable:not(.dui-gtable--en-sik) td.dui-tur-durum',
      '.dui-gtable:not(.dui-gtable--en-sik) td.dui-tur-metin',
    ])
  })

  it('kısa etiket türleri (durum, kod, tarih, evet/hayır) baskıda anywhere almaz', () => {
    const kisa = baski.filter((k) => seciciler(k).some((s) => /dui-tur-(?:durum|kod|tarih|evet_hayir)\b/.test(s)))
    expect(kisa.filter((k) => deger(k, 'overflow-wrap') === 'anywhere').map((k) => k.secici)).toEqual([])
  })
})
