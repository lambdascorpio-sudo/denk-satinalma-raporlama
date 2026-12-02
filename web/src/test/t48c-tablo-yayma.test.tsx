/**
 * Tur 48-C (Mesaj 37 yayma + 48-A açıkları + KAPI 1990 ölçümü). Saf işlev: ideal genişlik hücre boşluğu + huni + ok
 * payını içerir; 6 adım sonucu 1280/1568/1990/2560 kapta kaydırma çubuğu payıyla birlikte kaba sığar, sayı/tutar idealinin
 * altına inmez; 2.560'ta 2.200 tavan + sarma. Ölçülü GroupTable sabit düzen + %100 (CSS `width:auto` yok, satır içi stil yok).
 * "Sayı/tutar kesilmez" CSS kuralı korunur. DataTable 6 adım; çatı satır yok / hepsi filtrelendi. Veri UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import * as UI from '../ui'
import { DataTable, GroupTable, HUCRE_PAYI, HUNI_PAYI, KAYDIRMA_PAYI, OK_PAYI, TABLO_TAVAN, idealGenislik, metinGenisligi, sutunGenislikleri, turDavranisi, type Column, type GenislikSutunu } from '../ui'
import { dataTableGenislikleri } from '../ui/DataTable'
import { filtreTuru } from '../ui/tabloKurali'
import { FiltreliTablo, type TabloFiltreDenetimi } from '../ui/TabloFiltre'

const kaynak = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8')

describe('ideal genişlik: hücre boşluğu + huni + sıralama oku (KAPI 1990 taşması)', () => {
  it('başlık ölçüsü = metin + huni + ok + iki yan boşluk; değer ölçüsü türün yazısıyla + boşluk', () => {
    expect(idealGenislik({ baslik: 'Tasarruf TL', tur: 'tutar', degerler: [] })).toBe(Math.ceil(metinGenisligi('Tasarruf TL') + HUNI_PAYI + OK_PAYI + HUCRE_PAYI))
    const uzun = '12.345.678.901'
    expect(idealGenislik({ baslik: 'TL', tur: 'tutar', degerler: [uzun] })).toBe(Math.ceil(metinGenisligi(uzun, true) + HUCRE_PAYI))
    expect(idealGenislik({ baslik: 'Not', tur: 'not', degerler: [], huni: false, ok: false })).toBe(Math.ceil(metinGenisligi('Not') + HUCRE_PAYI))
  })
})

/** Dönem özeti benzeri sütun seti (uydurma ölçüler): ad, kod, 9 sayı/tutar, not. */
const DONEM: GenislikSutunu[] = [
  { anahtar: 'urun', tur: 'metin', ideal: 322 },
  { anahtar: 'kod', tur: 'kod', ideal: 130 },
  ...Array.from({ length: 9 }, (_, i): GenislikSutunu => ({ anahtar: `s${i}`, tur: i % 2 ? 'tutar' : 'sayi', ideal: 96 + i * 4 })),
  { anahtar: 'not', tur: 'not', ideal: 337 },
]

describe('6 adım: kabul genişliklerinde taşma yok (wrap.scrollWidth ≤ clientWidth)', () => {
  for (const kap of [1280, 1568, 1990, 2560]) {
    it(`${kap} px kap: toplam + kaydırma payı ≤ kap; sayı/tutar idealinin altında değil`, () => {
      const r = sutunGenislikleri(DONEM, kap - KAYDIRMA_PAYI)
      expect(r.kaydir).toBe(false)
      expect(r.toplam + KAYDIRMA_PAYI).toBeLessThanOrEqual(kap)
      for (const s of DONEM) {
        const w = r.genislik[s.anahtar]
        if (w === undefined) continue // 3. adımda gizlendi (çatıda "N sütun gizli" notu)
        if (turDavranisi(s.tur).kesme === 'asla') expect(w).toBeGreaterThanOrEqual(s.ideal)
      }
    })
  }
  it('2.560: 2.200 tavanında durur → tavanda (kart sarılır, ortalanır)', () => {
    const r = sutunGenislikleri(DONEM, 2560 - KAYDIRMA_PAYI)
    expect(r.tavanda).toBe(true)
    expect(r.toplam).toBeLessThanOrEqual(TABLO_TAVAN)
  })
  it('gizleme kapalı (DataTable / "göster"): hiçbir sütun gizlenmez, sığmazsa yatay kaydırma', () => {
    const r = sutunGenislikleri(DONEM, 900, TABLO_TAVAN, { gizle: false })
    expect(r.gizli).toEqual([])
    expect(Object.keys(r.genislik)).toHaveLength(DONEM.length)
    expect(r.kaydir).toBe(true)
  })
})

describe('ölçülü GroupTable: sabit düzen gerçekten uygulanır', () => {
  it('col genişlikleri colgroup içinde; satır içi stil yok (CSP); CSS ölçülü kuralı sabit düzen + %100 (width:auto YOK)', () => {
    const { container } = render(
      <GroupTable label="Uyd rapor" head={['Ürün', 'Tutar']} turler={['metin', 'tutar']} genislikler={[200, 130]} blocks={[{ key: 'b', rows: [{ key: '1', cells: ['Uyd', '10'] }] }]} />,
    )
    const t = container.querySelector('table')!
    expect(t).toHaveClass('dui-gtable--olculu')
    expect(t.getAttribute('style')).toBeNull()
    expect([...container.querySelectorAll('col')].map((c) => c.getAttribute('width'))).toEqual(['200', '130'])
    const kural = /\.dui-gtable\.dui-gtable--olculu\s*\{([^}]*)\}/.exec(kaynak('ui/ui.css'))?.[1] ?? ''
    expect(kural).toMatch(/table-layout:\s*fixed/)
    expect(kural).toMatch(/width:\s*100%/)
    expect(kural).not.toMatch(/width:\s*auto/)
  })
})

describe('sayı / tutar asla kesilmez (CSS koruması)', () => {
  it('tür kuralı: sağa, tek satır, taşma görünür, kesme işareti yok', () => {
    const css = kaynak('ui/tablo-filtre.css')
    const kural = /\.dui-tur-sayi,\s*\.dui-tur-tutar\s*\{([^}]*)\}/.exec(css)?.[1] ?? ''
    expect(kural).toMatch(/text-align:\s*right/)
    expect(kural).toMatch(/white-space:\s*nowrap/)
    expect(kural).toMatch(/overflow:\s*visible/)
    expect(kural).toMatch(/text-overflow:\s*clip/)
    expect(kural).not.toMatch(/ellipsis/)
    // hiçbir kural sayı/tutar hücresine "…" koymaz
    for (const m of (css + kaynak('ui/ui.css')).matchAll(/([^{}]*)\{([^}]*)\}/g)) {
      if (/dui-tur-(sayi|tutar)/.test(m[1]!)) expect(m[2]).not.toMatch(/ellipsis/)
    }
  })
})

type R = { id: string; ad: string; tutar: number; tarih: string }
const ROWS: R[] = [
  { id: '1', ad: 'Uyd A', tutar: 12345678901.25, tarih: '2026-01-02' },
  { id: '2', ad: 'Uyd B', tutar: 5, tarih: '2026-02-03' },
]
const KOLON: Column<R>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad, tur: 'metin' },
  { key: 'tutar', header: 'Tutar TL', cell: (r) => String(r.tutar), sortValue: (r) => r.tutar, tur: 'tutar' },
  { key: 'tarih', header: 'Tarih', cell: (r) => r.tarih, sortValue: (r) => r.tarih, tur: 'tarih' },
]

describe('DataTable: 6 adımlı genişlik (masaüstü)', () => {
  // Tur 54 (karar: "tablolar kenara oturmuyor" + "açılıp sonra daralıyor"): esnek iz yoksa izler ORTALANMAZ — ölçülen iz
  // `minmax(<ölçü>px, <ölçü>fr)`: en az ölçü, artan yer orantılı → tablo kabı doldurur
  it('tutar sabit 124 değil: en geniş değere göre ölçülür; esnek iz yoksa izler kabı doldurur (ortalama yok); toplam kaba sığar', () => {
    const g = dataTableGenislikleri(KOLON, ROWS, 1400)!
    const tutarPx = Number(/^minmax\((\d+)px, \1fr\)$/.exec(g.izler[1]!)?.[1])
    expect(tutarPx).toBeGreaterThan(124)
    expect(tutarPx).toBeGreaterThanOrEqual(metinGenisligi((12345678901.25).toLocaleString('tr-TR', { maximumFractionDigits: 2 }), true))
    expect(g.ortala).toBe(false)
    expect(g.min).toBeLessThanOrEqual(1400 - KAYDIRMA_PAYI)
  })
  it('açık genişlikli / türsüz sütun ölçülmez, kendi izinde kalır; hiç türlü sütun yoksa ölçüm yok', () => {
    const g = dataTableGenislikleri([...KOLON, { key: 'x', header: 'X', cell: () => 'x' }], ROWS, 1400)!
    expect(g.izler[3]).toBe('minmax(120px, 1fr)')
    expect(g.ortala).toBe(false)
    expect(dataTableGenislikleri([{ key: 'x', header: 'X', cell: () => 'x' }], ROWS, 1400)).toBeNull()
  })
  it('ilk tık sıralama yönü türden: metin A→Z, tutar büyükten', () => {
    render(<DataTable rows={ROWS} columns={KOLON} rowKey={(r) => r.id} label="Uyd sıralama" />)
    const grid = screen.getByRole('grid', { name: 'Uyd sıralama' })
    fireEvent.click(within(grid).getByRole('button', { name: 'Ad' }))
    expect(within(grid).getByRole('columnheader', { name: /Ad/ })).toHaveAttribute('aria-sort', 'ascending')
    fireEvent.click(within(grid).getByRole('button', { name: 'Tutar TL' }))
    expect(within(grid).getByRole('columnheader', { name: /Tutar TL/ })).toHaveAttribute('aria-sort', 'descending')
  })
})

describe('tek kaynak: filtre türü türün davranışından; ui dışa aktarımı', () => {
  it('filtreTuru = turDavranisi(tür).filtreTuru; ui/index sutunTurleri verir, ScopeLine yok', () => {
    for (const t of ['metin', 'kod', 'not', 'sayi', 'tutar', 'para', 'tarih', 'durum', 'evet_hayir'] as const) expect(filtreTuru(t)).toBe(turDavranisi(t).filtreTuru)
    expect(filtreTuru('kod')).toBe('metin')
    expect(filtreTuru('tutar')).toBe('para')
    expect(typeof UI.sutunGenislikleri).toBe('function')
    expect(typeof UI.turDavranisi).toBe('function')
    expect('ScopeLine' in UI).toBe(false)
  })
})

describe('çatı: satır yok / hepsi filtrelendi', () => {
  const d = (satir: number, toplamSatir: number, filtreli: boolean): TabloFiltreDenetimi => ({
    katalog: { tablo: 'uyd', gruplar: [{ anahtar: 'g', ad: 'G' }], sutunlar: [{ anahtar: 'ad', ad: 'Ad', grup: 'g', tur: 'metin', varsayilanGorunur: true, filtrelenir: true, siralanir: true, veriYok: false }] },
    filtreler: filtreli ? [{ anahtar: 'ad', op: 'in', degerler: ['zzz'] }] : [],
    onFiltreler: () => undefined,
    sutunlar: ['ad'],
    onSutunlar: () => undefined,
    degerYukle: async () => null,
    ozet: { satir, toplamSatir, toplamTry: 1000, kural: null, n: null },
    excel: <button type="button">Excel</button>,
  })
  it('satır yok: Filtre ekle ve Excel pasif; toplam yerine "satır yok"', () => {
    render(<FiltreliTablo {...d(0, 0, false)}>{() => null}</FiltreliTablo>)
    expect(screen.getByRole('button', { name: 'Filtre ekle' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Excel' })).toBeDisabled()
    expect(screen.getByTestId('tablo-ozet')).toHaveTextContent(/satır · satır yok/)
    expect(screen.getByTestId('tablo-ozet')).not.toHaveTextContent(/TL/)
  })
  it('hepsi filtrelendi: pasif + "hepsi filtrelendi" (0 TL toplam yazılmaz)', () => {
    render(<FiltreliTablo {...d(0, 12, true)}>{() => null}</FiltreliTablo>)
    expect(screen.getByRole('button', { name: 'Filtre ekle' })).toBeDisabled()
    expect(screen.getByTestId('cati-excel-pasif')).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByTestId('tablo-ozet')).toHaveTextContent(/hepsi filtrelendi/)
    expect(screen.getByTestId('tablo-ozet')).not.toHaveTextContent(/TL/)
  })
  it('satır varken etkin', () => {
    render(<FiltreliTablo {...d(3, 12, false)}>{() => null}</FiltreliTablo>)
    expect(screen.getByRole('button', { name: 'Filtre ekle' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Excel' })).toBeEnabled()
  })
  // Tur 48-H KAPI kararı: Excel dosyası bu tablonun satırlarına bağlı değilse (excelSerbest) boş / sıfır sonuçta pasifleşmez
  it.each([
    ['satır yok', 0, 0, false],
    ['hepsi filtrelendi', 0, 12, true],
  ] as const)('excelSerbest + %s: Excel AÇIK, pasif sarmalı yok (Filtre ekle yine pasif)', (_ad, satir, toplam, filtreli) => {
    render(<FiltreliTablo {...d(satir, toplam, filtreli)} excelSerbest>{() => null}</FiltreliTablo>)
    expect(screen.getByRole('button', { name: 'Excel' })).toBeEnabled()
    expect(screen.queryByTestId('cati-excel-pasif')).toBeNull()
    expect(screen.getByRole('button', { name: 'Filtre ekle' })).toBeDisabled()
  })
})
