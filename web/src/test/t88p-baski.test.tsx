// Tur 88-P: renkli ve okunaklı baskı + dönem özeti yönetici özeti sayfası. Tam sayfa kanıtı gerçek PDF'tir (bu dosya kuralı
// kilitler). Veriler uydurma.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { kpiAltSatiri, artiIyiSutun } from '../pages/raporlar/HazirRaporPage'
import { OZET_SATIR_EN_COK, YoneticiOzeti, harcamaToplami, listelenenUrun, ozetSatirlari } from '../pages/raporlar/YoneticiOzeti'
import type { HazirSonuc } from '../pages/raporlar/hazir'
import { GroupTable } from '../ui/GroupTable'
import { baskiBilgisiCss } from '../ui/useMedia'

const oku = (p: string) => readFileSync(resolve(__dirname, p), 'utf8').replace(/\r\n/g, '\n')
const css = oku('../ui/print.css')
const baski = css.slice(css.indexOf('@media print'))
const kural = (secici: string) => {
  const i = baski.indexOf(`\n  ${secici} {`)
  expect(i, secici).toBeGreaterThan(-1)
  return baski.slice(i, baski.indexOf('}', i))
}

// teklifli: kıyaslanan kalem (sunucu `teklifli_kalem`); varsayılan: tasarrufu olan 1, olmayan 0 (kıyassız)
const satir = (urun: string, tasarruf: number | null, harcama: number | null, bizim: number | null = null, diger: number | null = null, teklifli: number = tasarruf === null ? 0 : 1) => ({
  urun,
  tasarruf,
  harcama,
  kiyas_fiyat: bizim,
  diger_fiyat: diger,
  teklifli,
})
function sonuc(id: string, satirlar: Record<string, unknown>[]): HazirSonuc {
  return {
    id,
    konu: 'teklif',
    soru: 'Dönem özeti',
    aciklama: '',
    cevap: 'İlk ürünlerde 100 TL tasarruf ettik.',
    sayilar: [
      { anahtar: 'tasarruf_oran', ad: 'Tasarruf oranı (taban)', deger: 12.5, birim: '%', kural: null, n: 3, neden: null, alt: 'taban: 800 TL diğer-teklif tutarı · 3 kalem' },
      { anahtar: 'teklifli', ad: 'Diğer teklifle kıyaslanan kalem (ilk ürünler)', deger: 3, birim: 'kalem', kural: null, n: 3, neden: null },
      { anahtar: 'grupsuz', ad: 'Ürün grubu boş (dönemin tamamı)', deger: null, birim: '%', kural: null, n: null, neden: 'veri yok' },
    ],
    tablo: { sutunlar: [], satirlar, kayitlar: [], kayitSutun: null, toplam: null, satirSayisi: 40, kesildi: true },
    grafik: null,
    dayanak: { kayit: 120, kurYok: null, veriYok: [], kapsamNotu: null, notlar: [], uygulanmayan: [] },
    motor: null,
    kilit: null,
  }
}

describe('yönetici özeti (yalnız dönem özeti, yalnız baskıda)', () => {
  const satirlar = [
    ...Array.from({ length: 8 }, (_, i) => satir(`Artı ${i}`, (i + 1) * 100, 1000, 9, 10)),
    satir('Pahalı az', -50, 500, 11, 10),
    satir('Pahalı çok', -300, 400, 13, 10),
    satir('Kıyassız büyük', null, 9000),
    satir('Kıyassız küçük', null, 10),
  ]
  it('Öne çıkanlar en yüksek tasarruftan, en çok 6; Dikkat: önce olumsuz (en kötü başta), sonra kıyassız büyük harcama', () => {
    const { one, dikkat } = ozetSatirlari(sonuc('donem-ozeti', satirlar))
    expect(one).toHaveLength(OZET_SATIR_EN_COK)
    expect(one[0]).toMatchObject({ ad: 'Artı 7', ton: 'iyi', alt: 'diğer tekliflerin ortalamasından %10,0 ucuz' })
    expect(dikkat.map((s) => s.ad)).toEqual(['Pahalı çok', 'Pahalı az', 'Kıyassız büyük', 'Kıyassız küçük'])
    expect(dikkat[0]).toMatchObject({ ton: 'kotu', alt: 'diğer tekliflerin ortalamasından %30,0 pahalı' })
    expect(dikkat[2]?.ton).toBe('notr')
  })
  it('dönem özetinde printonly sayfa: cevap, 4 kutu, iki liste, dayanak şeridi; eksik değer "veri yok" (0 değil)', () => {
    const { getByTestId } = render(<YoneticiOzeti h={sonuc('donem-ozeti', satirlar)} />)
    const k = getByTestId('yonetici-ozeti')
    expect(k).toHaveClass('dui-printonly', 'dui-ozet-sayfa')
    expect(k.querySelectorAll('.dui-ozet-sayfa__kutu')).toHaveLength(4)
    expect(k.querySelector('.dui-ozet-sayfa__kutu')?.textContent).toContain('taban: 800 TL')
    expect(k.querySelectorAll('.dui-ozet-sayfa__liste')).toHaveLength(2)
    expect(k.textContent).toContain('veri yok')
    expect(k.querySelector('.dui-ozet-sayfa__serit')?.textContent).toContain('Kur yok')
  })
  it('başka raporda ve kilitli raporda yok', () => {
    expect(render(<YoneticiOzeti h={sonuc('tedarikci-harcama', satirlar)} />).container).toBeEmptyDOMElement()
    expect(render(<YoneticiOzeti h={{ ...sonuc('donem-ozeti', satirlar), kilit: 'kilit' }} />).container).toBeEmptyDOMElement()
  })
  it('sayfa kendi sayfasında: sonrasında sayfa kırılır', () => {
    expect(kural('.dui-ozet-sayfa')).toMatch(/break-after:\s*page/)
  })
})

describe('yönetici özeti — pano yalan söylemez (Tur 88-E)', () => {
  const kutu = (k: HTMLElement, etiket: string) =>
    [...k.querySelectorAll('.dui-ozet-sayfa__kutu')].find((x) => x.querySelector('.dui-ozet-sayfa__etiket')?.textContent === etiket)
  it('"kıyaslanabilir teklif yok" yalnız kıyaslanan kalemi olmayan üründe (teklifli 0); diğer teklifi olup tasarrufu boş olan listelenmez', () => {
    const { dikkat } = ozetSatirlari(sonuc('donem-ozeti', [satir('Kursuz teklifli', null, 9000, 9, 10, 2), satir('Gerçek kıyassız', null, 500), satir('Teklifli alanı yok', null, 700, null, null, Number.NaN)]))
    expect(dikkat.map((s) => s.ad)).toEqual(['Gerçek kıyassız'])
    expect(dikkat[0]).toMatchObject({ ton: 'notr', alt: 'kıyaslanabilir teklif yok · tutar harcamadır' })
  })
  it('fark yüzdesi tasarrufla ters yöndeyse ya da %0,0 okunuyorsa yazılmaz ("%-3,0 ucuz" yok)', () => {
    const { one, dikkat } = ozetSatirlari(
      sonuc('donem-ozeti', [satir('Artı ters', 100, 1000, 10.3, 10), satir('Artı sıfır', 90, 1000, 9.999, 10), satir('Artı doğru', 80, 1000, 9, 10), satir('Eksi ters', -100, 1000, 9, 10), satir('Eksi doğru', -50, 1000, 11, 10)]),
    )
    const alt = (ad: string) => [...one, ...dikkat].find((s) => s.ad === ad)?.alt
    expect(alt('Artı ters')).toBe('diğer tekliflerin ortalamasına göre')
    expect(alt('Artı sıfır')).toBe('diğer tekliflerin ortalamasına göre')
    expect(alt('Artı doğru')).toBe('diğer tekliflerin ortalamasından %10,0 ucuz')
    expect(alt('Eksi ters')).toBe('diğer tekliflerin ortalamasından pahalı')
    expect(alt('Eksi doğru')).toBe('diğer tekliflerin ortalamasından %10,0 pahalı')
    for (const s of [...one, ...dikkat]) expect(s.alt).not.toMatch(/%-/)
  })
  it('Harcama ve Listelenen ürün sayfadan değil sunucu toplamından; harcaması bilinmeyen ürün sayısı alt satırda', () => {
    const sayfa = Array.from({ length: 20 }, (_, i) => satir(`Ürün ${i}`, 10, 100))
    const h = sonuc('donem-ozeti', sayfa)
    const t = { ...h.tablo!, sayfa: { offset: 0, limit: 20, satir: 50 }, toplam: { harcama: 123456, harcama_bos: 2 } }
    const k = render(<YoneticiOzeti h={{ ...h, tablo: t }} />).getByTestId('yonetici-ozeti')
    const harcama = kutu(k, 'Harcama')
    expect(harcama?.querySelector('.dui-ozet-sayfa__deger')?.textContent).toBe('123.456 TL')
    expect(harcama?.querySelector('.dui-ozet-sayfa__alt')?.textContent).toBe('listelenen 50 ürün · harcaması bilinmeyen 2 ürün toplama girmedi')
    expect(k.querySelector('.dui-ozet-sayfa__serit')?.textContent).toContain('Listelenen ürün50')
    expect(listelenenUrun({ ...h, tablo: t })).toBe(50)
  })
  it('sayfalı yanıtta sunucu toplamı yoksa sayfa toplanmaz: "veri yok"; sayfasız yanıtta boş harcama sayılır', () => {
    const h = sonuc('donem-ozeti', [satir('A', 10, 100), satir('B', 10, null), satir('C', 10, 50)])
    expect(harcamaToplami({ ...h, tablo: { ...h.tablo!, sayfa: { offset: 0, limit: 2, satir: 3 } } })).toEqual({ toplam: null, bos: null })
    expect(harcamaToplami(h)).toEqual({ toplam: 150, bos: 1 })
    expect(harcamaToplami({ ...h, tablo: { ...h.tablo!, toplam: { harcama: null, harcama_bos: 3 } } })).toEqual({ toplam: null, bos: 3 })
    const k = render(<YoneticiOzeti h={{ ...h, tablo: { ...h.tablo!, sayfa: { offset: 0, limit: 2, satir: 3 } } }} />).getByTestId('yonetici-ozeti')
    expect(kutu(k, 'Harcama')?.textContent).toContain('veri yok')
    expect(kutu(k, 'Harcama')?.textContent).not.toMatch(/\b0 TL/)
  })
})

describe('baskı kuralları (Tur 88-P)', () => {
  it('renk basılır; yeni baskı belirteçleri tokens.css te', () => {
    expect(baski).toMatch(/print-color-adjust:\s*exact/)
    const tokens = oku('../ui/tokens.css')
    expect(tokens).toMatch(/--dui-print-band-kapsam-bg:\s*#/)
    expect(tokens).toMatch(/--dui-print-neg-bg:\s*#/)
  })
  it('grup bantları sırayla renklenir (ad değil): GroupTable başlıklı grubun sırasını sınıfa yazar', () => {
    const head = ['A', 'B', 'C', 'D', 'E']
    const { container } = render(
      <GroupTable label="t" head={head} groups={[null, 'Bir', 'İki', 'Üç', null]} blocks={[{ key: 'b', rows: [{ key: 'r', cells: head }] }]} />,
    )
    const g = [...container.querySelectorAll('.dui-gtable__grouphead')].map((e) => e.className)
    expect(g).toEqual(['dui-gtable__grouphead dui-gtable__grouphead--1', 'dui-gtable__grouphead dui-gtable__grouphead--2', 'dui-gtable__grouphead dui-gtable__grouphead--3'])
    expect(kural('.dui-gtable__groups th.dui-gtable__grouphead--2')).toMatch(/background:\s*var\(--dui-seq-1\)/)
    expect(kural('.dui-gtable__groups th.dui-gtable__grouphead--3')).toMatch(/var\(--dui-print-band-kapsam-bg\)/)
  })
  it('zebra, vurgulu toplam, olumsuz kırmızı zemin, olumlu yeşil', () => {
    expect(baski).toMatch(/tbody tr:not\(\.dui-gtable__group\)[^{]*:nth-child\(even\) td \{\s*background:/)
    expect(kural('.dui-gtable__total td')).toMatch(/font-weight:\s*700/)
    expect(baski).toMatch(/td:has\(\.dui-isaret-eksi\)[^{]*\{\s*background:\s*var\(--dui-print-neg-bg\)/)
    expect(kural('.dui-isaret-arti')).toMatch(/var\(--dui-color-positive\)/)
    expect(artiIyiSutun('tasarruf')).toBe(true)
    expect(artiIyiSutun('fark')).toBe(false)
  })
  it('baskıda gizlenenler: sayaçlar, süzgeç çipleri, sıralama oku, hücre içi uyarı simgesi; veri yok hapı düz metin', () => {
    for (const s of ['.dui-tf-sonuc,', '.dui-cati__not,', '.dui-tf-cipler,', '.dui-tf-huni,', '.dui-gtable__dikkat svg,', ".dui-gtable th [aria-hidden='true']"]) expect(baski).toContain(s)
    expect(kural('.dui-nodata')).toMatch(/border:\s*0 !important/)
  })
  it('çok sayfalı tablo: başlık her sayfada, satır bölünmez', () => {
    expect(baski).toMatch(/\.dui-gtable thead \{\s*display: table-header-group/)
    expect(kural('.dui-gtable tr')).toMatch(/break-inside:\s*avoid/)
  })
  it('KPI "…parametresini seçin" yönergesi yalnız ekranda; altbilgi IBM Plex Sans', () => {
    const { container } = render(<span>{kpiAltSatiri("hizmet grupları seçilmedi — 'Hizmet grupları' parametresini seçin")}</span>)
    expect(container.textContent).toBe("hizmet grupları seçilmedi — 'Hizmet grupları' parametresini seçin")
    expect(container.querySelector('.dui-noprint')?.textContent).toContain('parametresini seçin')
    expect(kpiAltSatiri('dönemin tamamı')).toBe('dönemin tamamı')
    expect(baskiBilgisiCss('Üst', 'Alt')).toContain("font-family: 'IBM Plex Sans'")
  })
})
