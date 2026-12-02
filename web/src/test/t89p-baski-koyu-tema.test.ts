// Tur 89-P (karar, koyu temada basılan PDF): kâğıt her zaman açık. Baskıda koyu tema belirteçleri (renk, zebra zemini,
// "veri yok" taraması, grup bandı) devreye girmez; koyu temada basılan sayfa açık temadakiyle aynı belirteçleri görür.
// Bu dosya CSS'in kökte (html) çözülen belirteçlerini medya sorgusuyla birlikte basit bir zincirle hesaplar.
import { readFileSync, readdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

type Kural = { secici: string; medya: string[]; bildirim: Map<string, string>; sira: number }

const yorumsuz = (s: string) => s.replace(/\r\n/g, '\n').replace(/\/\*[\s\S]*?\*\//g, '')

/** Düz kural + iç içe @media; başka at-kural (@page, @keyframes, @font-face) belirteç taşımaz, atlanır. */
function ayristir(css: string, sira: { n: number }, medya: string[] = [], out: Kural[] = []): Kural[] {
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
    if (bas.startsWith('@media')) ayristir(govde, sira, [...medya, bas.slice(6).trim()], out)
    else if (!bas.startsWith('@')) {
      const bildirim = new Map<string, string>()
      for (const b of govde.split(';')) {
        const k = b.indexOf(':')
        if (k > 0) bildirim.set(b.slice(0, k).trim(), b.slice(k + 1).trim())
      }
      out.push({ secici: bas, medya, bildirim, sira: sira.n++ })
    }
    i = j
  }
  return out
}

/** Medya sorgusu: ortam (print|screen) ve tema; `prefers-color-scheme: dark` koyu temada doğru sayılır, ölçü koşulları doğru. */
function medyaUyar(kosul: string, ortam: 'print' | 'screen', tema: 'acik' | 'koyu'): boolean {
  return kosul.split(',').some((p) => {
    let q = p.trim()
    const degil = q.startsWith('not ')
    if (degil) q = q.slice(4).trim()
    let tamam = true
    for (const parca of q.split(/\s+and\s+/)) {
      const t = parca.trim()
      if (t === 'print' || t === 'screen') tamam &&= t === ortam
      else if (/prefers-color-scheme:\s*dark/.test(t)) tamam &&= tema === 'koyu'
      else if (/prefers-color-scheme:\s*light/.test(t)) tamam &&= tema === 'acik'
    }
    return degil ? !tamam : tamam
  })
}

/** Kök öğe <html data-tema="…">ye uyan seçici ve özgüllüğü; uymazsa null. */
function kokOzgulluk(secici: string, tema: 'acik' | 'koyu'): number | null {
  let s = secici.trim().replace(/"/g, "'")
  let oz = 0
  if (s.startsWith(':root')) {
    s = s.slice(5)
    oz += 10
  } else if (s.startsWith('html')) {
    s = s.slice(4)
    oz += 1
  }
  if (s === '') return oz || null
  if (s === '[data-tema]' || s === `[data-tema='${tema}']`) return oz + 10
  return null
}

function kokBelirtecleri(kurallar: Kural[], ortam: 'print' | 'screen', tema: 'acik' | 'koyu'): Map<string, string> {
  const uyan: { oz: number; sira: number; bildirim: Map<string, string> }[] = []
  for (const k of kurallar) {
    if (!k.medya.every((m) => medyaUyar(m, ortam, tema))) continue
    const oz = Math.max(-1, ...k.secici.split(',').map((s) => kokOzgulluk(s, tema) ?? -1))
    if (oz >= 0) uyan.push({ oz, sira: k.sira, bildirim: k.bildirim })
  }
  uyan.sort((a, b) => a.oz - b.oz || a.sira - b.sira)
  const sonuc = new Map<string, string>()
  for (const u of uyan) for (const [ad, deger] of u.bildirim) sonuc.set(ad, deger)
  return sonuc
}

// tüm arayüz CSS'i (ui/ önce tokens.css, sonra diğerleri; styles/ eski köprü)
const dizin = (d: string) =>
  readdirSync(resolve(__dirname, d))
    .filter((f) => f.endsWith('.css'))
    .sort((a, b) => (a === 'tokens.css' ? -1 : b === 'tokens.css' ? 1 : a.localeCompare(b)))
    .map((f) => ({ ad: `${d}/${f}`, css: yorumsuz(readFileSync(resolve(__dirname, d, f), 'utf8')) }))
const DOSYALAR = [...dizin('../ui'), ...dizin('../styles')]
const sira = { n: 0 }
const KURALLAR = DOSYALAR.flatMap((f) => ayristir(f.css, sira))
const RENK = /^(--dui-(color|cat|div|seq|hatch|print|status|select)|color-scheme$)/

describe('Tur 89-P — baskı her temada açık belirteçlerle', () => {
  it('ekranda koyu tema gerçekten farklı (ölçü aletinin kendisi: koyu bloğu görüyor)', () => {
    const koyu = kokBelirtecleri(KURALLAR, 'screen', 'koyu')
    const acik = kokBelirtecleri(KURALLAR, 'screen', 'acik')
    expect(koyu.get('--dui-color-text')).toBe('#eeebe4')
    expect(acik.get('--dui-color-text')).toBe('#1a2029')
    expect(koyu.get('color-scheme')).toBe('dark')
  })

  it('baskıda koyu tema belirteçleri açık temanınkiyle birebir aynı (metin, zemin, zebra, tarama, bant)', () => {
    const koyu = kokBelirtecleri(KURALLAR, 'print', 'koyu')
    const acik = kokBelirtecleri(KURALLAR, 'print', 'acik')
    const adlar = [...new Set([...koyu.keys(), ...acik.keys()])].filter((a) => RENK.test(a))
    expect(adlar.length).toBeGreaterThan(40)
    for (const ad of adlar) expect(koyu.get(ad), ad).toBe(acik.get(ad))
    // baskı kurallarının kullandığı belirteçler açık değerde (print.css: metin, zebra, grup bandı, tarama)
    expect(koyu.get('--dui-color-text')).toBe('#1a2029')
    expect(koyu.get('--dui-color-bg')).toBe('#f6f3ec')
    expect(koyu.get('--dui-color-sunken')).toBe('#efebe2')
    expect(koyu.get('--dui-color-hatch')).toBe('#d5d0c6')
    expect(koyu.get('--dui-seq-1')).toBe('#e3efed')
    expect(koyu.get('color-scheme')).toBe('light')
  })

  it('kök dışındaki koyu tema / koyu renk tercihi seçicisi de baskıya sızmaz (yalnız `not print` ya da `screen` içinde)', () => {
    const sizan = KURALLAR.filter(
      (k) =>
        (/data-tema=['"]?koyu/.test(k.secici) || k.medya.some((m) => /prefers-color-scheme:\s*dark/.test(m))) &&
        k.medya.every((m) => medyaUyar(m, 'print', 'koyu')),
    ).map((k) => k.secici)
    expect(sizan).toEqual([])
  })
})
