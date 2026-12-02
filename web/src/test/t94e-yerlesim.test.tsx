import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DataTable, type Column } from '../ui/DataTable'
import { PageFrame } from '../ui/PageFrame'
import { HARITA_PARAM, mobilEkrani } from '../pages/mobil/mobilEkran'
import { ekSatirSayisi, haritaAdresi } from '../pages/mobil/MobilOzet'
import { bolgeYaziYeri } from '../ui/Plots'
import { etiketSeritleri, type FlowLink, type FlowNode } from '../ui/FlowMap'
import { cokluDurumMetni } from '../pages/satinalma/tabloFiltreBag'
import { cumleAdi } from '../pages/ozet/karar'
import { grupIciParcalari } from '../pages/AnalizPage'

/** Tur 94-E: yeni yerleşim işlevleri — olağan durum + uç durum (çakışma yok / boş girdi). */

const parcaMetni = (ps: ReturnType<typeof grupIciParcalari>) => ps.map((p) => (typeof p === 'string' ? p : p.text)).join('')

describe('bolgeYaziYeri: bölge yazısı ilk boş köşeye', () => {
  const b = { x0: 44, x1: 300, y0: 22, y1: 150, dis: 'sol' as const }
  const d = { title: 'Kaldıraç', sub: 'teklifle pazarlık' }
  // dört köşenin yazı başlangıç noktaları (sol/sağ × üst/alt)
  const solUst = { cx: 52, cy: 38, r: 6 }
  const sagUst = { cx: 292, cy: 38, r: 6 }
  const solAlt = { cx: 52, cy: 127, r: 6 }
  const sagAlt = { cx: 292, cy: 127, r: 6 }

  it('nokta yoksa dış üst köşe (eski yer)', () => {
    expect(bolgeYaziYeri(b, d, [])).toEqual({ x: 52, y: 38, anchor: 'start' })
  })

  it('dış üst köşe doluysa iç üst köşe, sağa yaslı', () => {
    expect(bolgeYaziYeri(b, d, [solUst])).toEqual({ x: 292, y: 38, anchor: 'end' })
  })

  it('sağ dış bölgede ilk aday sağ üst', () => {
    expect(bolgeYaziYeri({ ...b, dis: 'sag' }, d, [])).toEqual({ x: 292, y: 38, anchor: 'end' })
  })

  it('üst köşeler doluysa dış alt köşe', () => {
    expect(bolgeYaziYeri(b, d, [solUst, sagUst])).toEqual({ x: 52, y: 127, anchor: 'start' })
  })

  it('dört köşe doluysa en az çakışan köşe', () => {
    const r = bolgeYaziYeri(b, d, [solUst, { ...solUst, cx: 60 }, sagUst, solAlt, sagAlt])
    expect(r).toEqual({ x: 292, y: 38, anchor: 'end' })
  })

  it('alt yazısız başlıkta alt köşe satır payı düşer', () => {
    expect(bolgeYaziYeri(b, { title: 'Rutin' }, [{ cx: 52, cy: 38, r: 6 }, { cx: 292, cy: 38, r: 6 }])).toEqual({ x: 52, y: 142, anchor: 'start' })
  })
})

describe('etiketSeritleri: ara sütun etiket şeridi', () => {
  const ns: FlowNode[] = [
    { id: 'a', label: 'Firma', column: 0 },
    { id: 'b', label: 'Makina', column: 1 },
    { id: 'c', label: 'Tedarikçi', column: 2 },
  ]
  const ls: FlowLink[] = [
    { source: 'a', target: 'b', value: 10 },
    { source: 'b', target: 'c', value: 10 },
  ]

  it('olağan: yalnız ara sütun şerit alır (ad genişliği + pay), ilk ve son 0', () => {
    expect(etiketSeritleri(ns, ls, 3, () => 'x', 1000)).toEqual([0, 65, 0])
  })

  it('değer yazısı addan uzunsa genişliği o belirler', () => {
    expect(etiketSeritleri(ns, ls, 3, () => '123.456.789 TL', 1000)).toEqual([0, Math.ceil(14 * 7.8 + 18), 0])
  })

  it('uzun ad 220 px tavanında kesilir; toplam akış alanının yarısını geçmez', () => {
    const uzun = ns.map((n) => (n.column === 1 ? { ...n, label: 'U'.repeat(100) } : n))
    expect(etiketSeritleri(uzun, ls, 3, () => 'x', 1000)).toEqual([0, 220, 0])
    expect(etiketSeritleri(uzun, ls, 3, () => 'x', 200)).toEqual([0, 100, 0])
  })

  it('boş girdi: düğüm yok → hepsi 0; iki sütunda ara sütun yok', () => {
    expect(etiketSeritleri([], [], 3, () => 'x', 1000)).toEqual([0, 0, 0])
    expect(etiketSeritleri(ns, ls, 2, () => 'x', 1000)).toEqual([0, 0])
    expect(etiketSeritleri([], [], 0, () => 'x', 1000)).toEqual([])
  })
})

describe('cokluDurumMetni: sipariş düzeyi durum kümesi', () => {
  it('karışık bilinen durumlar → Kısmen, dağılım ipucunda', () => {
    expect(cokluDurumMetni('delivery_statuses', 'Hiç,OK')).toEqual({ metin: 'Kısmen', ipucu: 'Kalemler: Hiç, OK' })
  })

  it('tek (tekrarlı) değer olduğu gibi', () => {
    expect(cokluDurumMetni('invoice_statuses', 'OK, OK')).toEqual({ metin: 'OK', ipucu: null })
  })

  it('bilinmeyen değer varsa birleştirme uydurulmaz, liste yazılır', () => {
    expect(cokluDurumMetni('delivery_statuses', 'OK,Bekliyor')).toEqual({ metin: 'OK, Bekliyor', ipucu: null })
  })

  it('boş girdi ve küme olmayan sütun ipucusuz', () => {
    expect(cokluDurumMetni('delivery_statuses', '')).toEqual({ metin: '', ipucu: null })
    expect(cokluDurumMetni('delivery_status', 'OK').ipucu).toBeNull()
  })
})

describe('cumleAdi: cümledeki ad şirket türü eklerinden arınır', () => {
  it('olağan: ilk ekte kesilir (büyük/küçük harf, Türkçe İ)', () => {
    expect(cumleAdi('Deneme Makina Tic. A.Ş.')).toBe('Deneme Makina')
    expect(cumleAdi('Örnek San. ve Tic. Ltd. Şti.')).toBe('Örnek')
    expect(cumleAdi('acme tic. aş')).toBe('acme')
  })

  it('uç: ek dışında kelime kalmazsa ad olduğu gibi; ilk kelime ek sayılmaz; boş ad boş', () => {
    expect(cumleAdi('A.Ş.')).toBe('A.Ş.')
    expect(cumleAdi('Ticaret Merkezi')).toBe('Ticaret Merkezi')
    expect(cumleAdi('  Kaya Metal  ')).toBe('Kaya Metal')
    expect(cumleAdi('')).toBe('')
  })
})

describe('grupIciParcalari: Harcama karar cümlesinde grup içi alım', () => {
  it('ölçülemiyorsa öğe yok', () => {
    expect(grupIciParcalari(null, false)).toEqual([])
    expect(grupIciParcalari(undefined, false)).toEqual([])
  })

  it('değer cümlenin sonuna tek öğe; gerçek sıfır "0 TL"; kısmi ölçüm "en az"; cümle başında boşluk yok', () => {
    expect(parcaMetni(grupIciParcalari({ deger: 625400, altSinir: false }, false))).toBe(' Grup içi 625,4 Bin TL.')
    expect(parcaMetni(grupIciParcalari({ deger: 0, altSinir: false }, true))).toBe('Grup içi 0 TL.')
    expect(parcaMetni(grupIciParcalari({ deger: 625400, altSinir: true }, false))).toBe(' Grup içi en az 625,4 Bin TL.')
  })
})

// ── Tur 94-E Z ─────────────────────────────────────────────────────────────
function telefon() {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: q.includes('max-width'),
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
  }))
}
type Satir = { id: number; ad: string; tutar: number; kod: string; durum: string | null }
const SATIRLAR: Satir[] = [
  { id: 1, ad: 'Bir', tutar: 10, kod: 'K1', durum: null },
  { id: 2, ad: 'İki', tutar: 20, kod: 'K2', durum: 'işaret' },
]
const sutun = (key: keyof Satir, slot: Column<Satir>['phoneSlot']): Column<Satir> => ({ key, header: key, cell: (r) => r[key], phoneSlot: slot })
function tablo(columns: Column<Satir>[]) {
  render(
    <PageFrame className="page dui-listpage" baslik="Deneme">
      <DataTable rows={SATIRLAR} columns={columns} rowKey={(r) => String(r.id)} label="Deneme" />
    </PageFrame>,
  )
  return screen.getByRole('grid', { name: 'Deneme' })
}

describe('Z-W3: telefon kartında ikinci satırda yalnız rozet varsa kart tek satır, rozet ilk satırda', () => {
  afterEach(() => vi.unstubAllGlobals())
  it('ad + değer + rozet → tel1 + tel1r', () => {
    telefon()
    const g = tablo([sutun('ad', 'title'), sutun('tutar', 'value'), sutun('durum', 'badge')])
    expect(g.className).toContain('dui-table--tel1')
    expect(g.className).toContain('dui-table--tel1r')
  })
  it('alt satır bilgisi (meta) varsa iki satır kalır, rozet ikinci satırda', () => {
    telefon()
    const g = tablo([sutun('ad', 'title'), sutun('tutar', 'value'), sutun('kod', 'meta'), sutun('durum', 'badge')])
    expect(g.className).toContain('dui-table--tel2')
    expect(g.className).not.toContain('dui-table--tel1')
  })
  it('CSS: tel1r rozeti ilk satıra alır, boş rozet yer tutmaz; seçim kipinde de tek satır', () => {
    const css = readFileSync(resolve(__dirname, '../ui/mobil.css'), 'utf8')
    expect(css).toMatch(/\.dui-table--tel1r \.dui-table__row > \.dui-table__cell--ph-badge \{ grid-area: 1 \/ 2 \/ 2 \/ 3;/)
    expect(css).toMatch(/\.dui-table--tel1r \.dui-table__row:not\(\.dui-table__row--head\) \{ column-gap: 0; \}/)
    expect(css).toMatch(/--ph-badge:not\(:empty\) \{ padding-left: 12px; \}/)
    expect(css).toMatch(/\.dui-table--tel1r\.dui-table--selecting [^{]*--ph-value \{ grid-area: 1 \/ 4 \/ 2 \/ 5; \}/)
  })
})

describe('Z-W2/W4: çekmece telefonda soldan bağlı; alt şerit sonuç satırı tek parça', () => {
  it('ui.css ≤767: çekmece left 0, right auto', () => {
    const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
    const bas = css.indexOf('Tur 94-E Z: telefonda soldan bağlı')
    expect(bas).toBeGreaterThan(0)
    expect(css.slice(bas, bas + 400)).toMatch(/\.dui-drawer \{\s*left: 0;\s*right: auto;/)
  })
  it('mobil.css: .dui-tf-sonuc blok metin, yayılma yok', () => {
    const css = readFileSync(resolve(__dirname, '../ui/mobil.css'), 'utf8')
    const kural = css.match(/\.dui-listfoot__ozet \.dui-tf-sonuc \{[^}]*\}/)?.[0] ?? ''
    expect(kural).toContain('display: block')
    expect(kural).not.toContain('space-between')
  })
})

describe('Z-W6: telefonda Harcama derin bağlantısı Harcama analizini açar; Paranın yolu işaretle', () => {
  it('işaretsiz /analizler/harcama telefon ekranı değil (masaüstü Harcama 390 kurallarıyla)', () => {
    expect(mobilEkrani('/analizler/harcama')).toBeNull()
    expect(mobilEkrani('/analizler/harcama/', '?yil=2025')).toBeNull()
    expect(mobilEkrani('/analizler/harcama', `?yil=2025&${HARITA_PARAM}=1`)).not.toBeNull()
    expect(mobilEkrani('/ozet')).not.toBeNull()
  })
  it('Paranın yolu adresi süzgeci korur, işareti ekler', () => {
    expect(haritaAdresi('?yil=2025&firma=3')).toBe('?yil=2025&firma=3&harita=1')
    expect(haritaAdresi('')).toBe('?harita=1')
  })
})

describe('Z-W5: Özet bekleyen satırları boş kalan yeri doldurur', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    document.body.replaceChildren()
  })
  function kur(cerceveAlt: number, satirH: number, dolu = true) {
    const main = document.createElement('main')
    main.style.paddingBottom = '68px'
    const cerceve = document.createElement('section')
    const kutu = document.createElement('div')
    if (dolu) kutu.setAttribute('data-dolu', '')
    const bas = document.createElement('div')
    const satir = document.createElement('div')
    kutu.append(bas, satir)
    cerceve.append(kutu)
    main.append(cerceve)
    document.body.append(main)
    vi.spyOn(satir, 'getBoundingClientRect').mockReturnValue({ height: satirH } as DOMRect)
    vi.spyOn(cerceve, 'getBoundingClientRect').mockReturnValue({ bottom: cerceveAlt } as DOMRect)
    vi.stubGlobal('innerHeight', 844)
    return kutu
  }
  it('boş yer bir satırdan büyükse ek satır; taşarsa eksi', () => {
    expect(ekSatirSayisi(kur(709, 64))).toBe(1) // 844 − 68 − 709 = 67 → 1 satır
    document.body.replaceChildren()
    expect(ekSatirSayisi(kur(900, 64))).toBe(-2) // 776 − 900 = −124 → 2 satır çıkar
  })
  it('uç durum: liste dolu değil, ölçü yok ya da kutu yok → null (satır sayısı değişmez)', () => {
    expect(ekSatirSayisi(null)).toBeNull()
    expect(ekSatirSayisi(kur(709, 64, false))).toBeNull()
    document.body.replaceChildren()
    expect(ekSatirSayisi(kur(709, 0))).toBeNull()
  })
})
