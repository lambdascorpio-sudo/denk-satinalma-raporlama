/** Tur 83-I — karar 2026-11-07 (2026-10-16 "TÜM sütun başlıkları ortalı" kuralının YERİNE): sütun başlığı DEĞERLE
 *  AYNI HİZADA — metin sütunu sola, sayı/tutar sağa, tarih/kod/durum ortaya (hiza sütun türünden; başlık hücresi gövde
 *  hücresiyle aynı hiza sınıfını taşır). Gerekçe: geniş ekranda geniş izde ortalı başlık değerden 150-200 px kopuyordu.
 *  Sağa hizalı sütunda değerle hizalı kalan başlık METNİDİR: sıralama oku ve bilgi ikonu metnin solunda. Uydurma veri. */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { DataTable, MiniTable, type Column } from '../ui'

const UI = join(__dirname, '..', 'ui')
const oku = (ad: string) => readFileSync(join(UI, ad), 'utf8')
const CSS = ['ui.css', 'tablo-filtre.css', 'cells.css', 'forms.css', 'print.css', 'changeset.css'].map(oku).join('\n')

/** yorumları atılmış CSS'in en içteki kuralları: { secici, govde } (medya sorgusu kabı atlanır) */
const kurallar = (css: string) =>
  [...css.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ secici: (m[1] ?? '').trim(), govde: m[2] ?? '' }))

/** başlığı hedefleyen seçici: ızgara başlık hücresi ya da tablo başlığı (th / thead) */
const BASLIK = /columnheader|(^|[\s>+~])th\b|thead/
/** ortalanması değerden gelen seçici: orta hiza sınıfı (kod/tarih/durum) ya da değeri de ortalı ızgara (takvim, boş pivot) */
const ORTA_DEGER = /--orta|__orta|dui-tur-(kod|tarih|durum|evet_hayir)|dui-tarih__izgara|dui-pivot__bos/

type R = { id: string; urun: string; tutar: number; vade: string }
const ROWS: R[] = [
  { id: '1', urun: 'Uyd Ürün 1', tutar: 1200, vade: '01.03.2026' },
  { id: '2', urun: 'Uyd Ürün 2', tutar: 75, vade: '15.03.2026' },
]
const COLS: Column<R>[] = [
  { key: 'urun', header: 'Ürün', tur: 'metin', text: (r) => r.urun, cell: (r) => r.urun, sortValue: (r) => r.urun, info: 'Uyd ürün tanımı' },
  { key: 'tutar', header: 'Tutar', tur: 'tutar', text: (r) => String(r.tutar), cell: (r) => String(r.tutar), sortValue: (r) => r.tutar, info: 'Uyd tutar tanımı' },
  { key: 'vade', header: 'Vade', tur: 'tarih', text: (r) => r.vade, cell: (r) => r.vade },
]
/** başlık ↔ hücre hizasını belirleyen sınıflar */
const HIZA = /^(dui-table__cell--end|dui-table__cell--orta|dui-hiza-sol|dui-tur-.+)$/
const hiza = (el: Element) => [...el.classList].filter((c) => HIZA.test(c)).sort()

describe('Başlık değerle aynı hizada (karar 2026-11-07)', () => {
  it('CSS: "tüm başlıklar ortalı" kuralı yok — hiçbir başlık seçicisi orta hiza sınıfı olmadan text-align/justify-content: center vermez', () => {
    const ihlal: string[] = []
    for (const { secici, govde } of kurallar(CSS)) {
      if (!/text-align:\s*center|justify-content:\s*center/.test(govde)) continue
      for (const s of secici.split(',').map((x) => x.trim()))
        if (BASLIK.test(s) && !ORTA_DEGER.test(s)) ihlal.push(s)
    }
    expect(ihlal).toEqual([])
  })

  it('CSS: düz tabloların başlığı varsayılan sola (tarayıcının th ortalaması ezilir), sağ/orta yalnız hiza sınıfıyla', () => {
    expect(oku('cells.css')).toMatch(/\.dui-minitable th \{\s*text-align: left;/)
    expect(oku('forms.css')).toMatch(/\.dui-ptable th \{[^}]*text-align: left;/)
    expect(oku('print.css')).toMatch(/\.dui-gtable th \{\s*text-align: left;/)
    expect(oku('changeset.css')).toMatch(/\.dui-vshift th \{\s*text-align: left;/)
  })

  it('CSS: sağa hizalı başlıkta sıralama oku metnin solunda (metin değerin sağ kenarında kalır)', () => {
    expect(oku('ui.css')).toMatch(/\.dui-table__cell--end > \.dui-table__sort,\s*\.dui-gtable__end > \.dui-table__sort \{\s*flex-direction: row-reverse;/)
  })

  it('DataTable: tutar başlığı sağ (--end + dui-tur-tutar), metin sol (sınıfsız sol), tarih orta; başlık = gövde hiza sınıfı', () => {
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Uyd hiza" />)
    const grid = screen.getByRole('grid', { name: 'Uyd hiza' })
    const [bas, ...govde] = within(grid).getAllByRole('row')
    const basHucre = within(bas as HTMLElement).getAllByRole('columnheader')
    expect(basHucre.map((h) => h.textContent?.replace(/\s+/g, ' ').trim())).toEqual(['Ürün', 'Tutar', 'Vade'])
    expect(hiza(basHucre[0] as Element)).toEqual(['dui-tur-metin'])
    expect(hiza(basHucre[1] as Element)).toEqual(['dui-table__cell--end', 'dui-tur-tutar'])
    expect(hiza(basHucre[2] as Element)).toEqual(['dui-table__cell--orta', 'dui-tur-tarih'])
    expect(govde.length).toBeGreaterThan(0)
    for (const r of govde) within(r).getAllByRole('gridcell').forEach((h, i) => expect(hiza(h)).toEqual(hiza(basHucre[i] as Element)))
  })

  it('DataTable: bilgi ikonu sağa hizalı başlıkta metnin SOLUNDA, sola hizalı başlıkta sağında', () => {
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Uyd ikon" />)
    const grid = screen.getByRole('grid', { name: 'Uyd ikon' })
    const [tutarBas, urunBas] = ['Tutar', 'Ürün'].map((ad) => within(grid).getAllByRole('columnheader').find((h) => h.textContent?.includes(ad)) as HTMLElement)
    const once = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)
    const tutarBilgi = within(tutarBas as HTMLElement).getByRole('button', { name: 'Tutar: tanım' })
    const tutarSira = within(tutarBas as HTMLElement).getByRole('button', { name: /^Tutar$/ })
    expect(once(tutarBilgi, tutarSira), 'sağ hizada bilgi metinden önce').toBe(true)
    const urunBilgi = within(urunBas as HTMLElement).getByRole('button', { name: 'Ürün: tanım' })
    const urunSira = within(urunBas as HTMLElement).getByRole('button', { name: /^Ürün$/ })
    expect(once(urunSira, urunBilgi), 'sol hizada bilgi metinden sonra').toBe(true)
  })

  it('MiniTable: başlık th hiza sınıfı hücreyle aynı — tutar sağ, metin sol (sınıfsız), tarih orta', () => {
    render(
      <MiniTable
        head={['Ürün', 'Tutar', 'Vade']}
        turler={['metin', 'tutar', 'tarih']}
        rows={ROWS.map((r) => ({ key: r.id, cells: [r.urun, String(r.tutar), r.vade] }))}
        tabloAdi="Uyd mini"
      />,
    )
    const tablo = screen.getByRole('table', { name: 'Uyd mini' })
    const th = [...tablo.querySelectorAll('thead th')]
    expect(th.map((h) => h.className)).toEqual(['', 'dui-minitable--end', 'dui-minitable--orta'])
    const td = [...(tablo.querySelector('tbody tr') as HTMLElement).querySelectorAll('td')]
    const miniHiza = (el: Element | undefined) => [...(el?.classList ?? [])].filter((c) => /^dui-minitable--(end|orta)$/.test(c))
    td.forEach((h, i) => expect(miniHiza(h), `sütun ${i}`).toEqual(miniHiza(th[i])))
  })
})
