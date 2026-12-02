/**
 * Tur 52 — Mesaj 40 "tek tasarım dili" detektörü. Kaynak taraması + DOM. P0 iskeleti; Tur 52a-D'de 20 todo gerçek
 * kurala çevrildi: her kural TÜM dosyalarda koşar, göç etmemiş 52b yüzeyleri `BEKLEYEN_52B` listesinde açıkça durur. Kural numaraları: iç kayıt "Detektör kuralları (16)".
 * Kural açılınca todo → it; kural metni burada, kanıt (dosya:satır) hata iletisinde.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { render, waitFor } from '@testing-library/react'
import { createElement } from 'react'
import { describe, expect, it } from 'vitest'
import { DataTable, type Column } from '../ui'
import { happyHandler, hizaUyumsuzlari, mockServer, renderApp } from './harness'

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), '..')

function dosyalar(dizin: string, uzanti: RegExp): string[] {
  const kok = join(SRC, dizin)
  const out: string[] = []
  const gez = (d: string) => {
    for (const ad of readdirSync(d)) {
      const p = join(d, ad)
      if (statSync(p).isDirectory()) gez(p)
      else if (uzanti.test(ad) && !/\.test\./.test(ad)) out.push(p)
    }
  }
  gez(kok)
  return out
}
const oku = (p: string) => readFileSync(p, 'utf8')
const yol = (p: string) => relative(SRC, p).replace(/\\/g, '/')

/** yorum satırlarını (// ve * ile başlayan) atar; satır numarası korunur */
function kodSatirlari(metin: string): { no: number; satir: string }[] {
  return metin
    .split(/\r?\n/)
    .map((satir, i) => ({ no: i + 1, satir }))
    .filter(({ satir }) => !/^\s*(\/\/|\*|\/\*)/.test(satir))
}

function ihlaller(dizinler: string[], uzanti: RegExp, desen: RegExp, haric: (p: string) => boolean = () => false): string[] {
  const out: string[] = []
  for (const d of dizinler)
    for (const f of dosyalar(d, uzanti)) {
      if (haric(f)) continue
      for (const { no, satir } of kodSatirlari(oku(f))) if (desen.test(satir)) out.push(`${yol(f)}:${no}: ${satir.trim().slice(0, 120)}`)
    }
  return out
}

describe('M40 detektör — açık kurallar', () => {
  it('K10 (ui): tablo kutusunda sabit yükseklik yok — DataTable/CompactTable/MiniTable kaynağında maxHeight yok', () => {
    const v = ihlaller(['ui'], /^(DataTable|CompactTable|Cells)\.tsx$/, /max-?[hH]eight/)
    expect(v).toEqual([])
  })

  it('K10 (DOM): DataTable sayısal height verilse de iç kaydırma kutusu çizmez (sayfa kipi, maxHeight yok)', () => {
    const rows = Array.from({ length: 30 }, (_, i) => ({ id: String(i), ad: `s${i}` }))
    const columns: Column<{ id: string; ad: string }>[] = [{ key: 'ad', header: 'Ad', cell: (r) => r.ad }]
    const { container } = render(createElement(DataTable<{ id: string; ad: string }>, { label: 'T', rows, rowKey: (r) => r.id, height: 300, columns }))
    const t = container.querySelector('.dui-table') as HTMLElement
    expect(t).toHaveClass('dui-table--sayfa')
    expect(t.style.maxHeight).toBe('')
  })

  it('K1 (ui): ACTIONS dışında Excel adı yazılmaz — ui/*.tsx dizgelerinde "Excel" yalnız ActionBar.tsx kaydında', () => {
    const v = ihlaller(['ui'], /\.tsx?$/, /(['"`])[^'"`\n]*Excel[^'"`\n]*\1/, (p) => /[\\/]ActionBar\.tsx$/.test(p))
    expect(v).toEqual([])
  })

  // KAPI Tur 84, Tur 56 kuralının TEK muafiyeti: gelen raporda Excel dışa aktarma eylemi değil gelen kaydın ekidir, çubukta
  // görünür. Hazır rapor, Rapor oluşturucu ve diğer sayfalar açamaz; muafiyet genişlemez.
  it('Tur 56 muafiyeti: Excel çubukta yalnız Gelen raporlar sayfasında açılır (excelCubukta)', () => {
    const acan = ihlaller(['pages', 'drawer', 'components', 'shell', 'ui'], /\.tsx$/, /\bexcelCubukta\b/, (p) => /[\\/]ui[\\/](ActionBar|RaporCercevesi)\.tsx$/.test(p))
    expect(acan.map((s) => s.split(':')[0])).toEqual(['pages/raporlar/GelenRaporlarPage.tsx'])
  })

  it('Modal yalnız adaptör: ui/ içinde <Modal kullanılmaz; Modal = <Dialog size="genis">; ekranlarda en çok 1 (P1 → 0)', () => {
    expect(ihlaller(['ui'], /\.tsx$/, /<Modal\b/)).toEqual([])
    const d = oku(join(SRC, 'ui/Dialog.tsx'))
    expect(d).toMatch(/export function Modal\([^)]*\)[^{]*\{\s*return <Dialog open size="genis"/)
    const ekran = ihlaller(['pages', 'drawer', 'components', 'shell'], /\.tsx$/, /<Modal\b/)
    expect(ekran.length).toBeLessThanOrEqual(1)
  })

  it('K14 (kısmi): "error-box" sınıfı yalnız ui/ (ErrorState) — ekran ve components dosyalarında yok', () => {
    expect(ihlaller(['pages', 'drawer', 'components', 'shell'], /\.tsx$/, /error-box/)).toEqual([])
  })

  it('K6 (kısmi): ortak çerçeveler PageFrame üstünde — Page/ListeSayfasi/RaporCercevesi elle <section className="page" kurmaz', () => {
    expect(ihlaller(['pages'], /^Page\.tsx$/, /<section className="page/)).toEqual([])
    expect(oku(join(SRC, 'ui/RaporCercevesi.tsx'))).toMatch(/<PageFrame\b/)
  })

  it('Tokenlar: m40.css yalnız mevcut CSS değişkenleri — sabit renk yok, sabit px yükseklik yok', () => {
    const css = oku(join(SRC, 'ui/m40.css'))
    expect(css.match(/#[0-9a-fA-F]{3,8}\b/g) ?? []).toEqual([])
    expect(css.match(/(^|[\s;{])(max-)?height:\s*\d+px/g) ?? []).toEqual([])
  })

  it('Eylem sözlüğü: ui/ içinde eylem adı yalnız kayıttan — RaporCercevesi adları ACTIONS\'tan okur', () => {
    const r = oku(join(SRC, 'ui/RaporCercevesi.tsx'))
    for (const k of ['excel', 'pdf', 'paylas', 'zamanla', 'duzenle', 'kaydet']) expect(r).toContain(`ACTIONS.${k}.ad`)
  })
})

// ═══ Tur 52a-D: envanterin 16 kuralı + 4 M40 kuralı — TÜM dosyalarda koşar ════════════════════════════════════════
/**
 * Mekanizma: her kural ihlalleri ANAHTAR başına toplar (anahtar = `dosya`, dosya içi çekmece bölümü için `dosya#İşlev`,
 * CSS için `dosya::seçici`). Göç etmemiş 52b yüzeyleri (panolar, raporlar/*, iceriAktar, ekip/*, drawer/*, ayarlar/*,
 * yonetici/*, mobil/*, paylaşılan satinalma/* yardımcıları) `BEKLEYEN_52B[kural]` listesinde AÇIKÇA durur.
 * - Listede olmayan ihlal → KIRMIZI ("yeni ihlal").
 * - Listedeki anahtar artık kuralı tutuyorsa → KIRMIZI ("listeden çıkar") — liste yalnız küçülür.
 * - Liste uzunluğu `TAVAN` (52a-D anındaki sayı) üstüne çıkamaz.
 * - P1 liste sayfaları İSTİSNASIZ: listede çıplak P1 dosyası olamaz; yalnız dosya içindeki ÇEKMECE bölümü
 *   (`CEKMECE_BOLUMLERI`, P4 = 52b) `dosya#İşlev` olarak bekleyebilir.
 */
const LISTE_SAYFALARI = [
  'pages/SiparislerPage.tsx',
  'pages/AcikSiparislerPage.tsx',
  'pages/TaleplerPage.tsx',
  'pages/TekliflerPage.tsx',
  'pages/TedarikcilerPage.tsx',
  'pages/UrunlerPage.tsx',
  'pages/BulgularPage.tsx',
  'pages/RiskPage.tsx',
  'pages/TopluAnalizPage.tsx',
]
const listeSayfasi = (anahtar: string) => {
  const d = anahtar.split(/[#:]/)[0] ?? ''
  return LISTE_SAYFALARI.includes(d) || /^pages\/(secim|acik)\//.test(d)
}
/** P1 dosyalarının içindeki çekmeceler (P4 / 52b) — yalnız bunlar `dosya#İşlev` olarak bekleyebilir */
const CEKMECE_BOLUMLERI: Record<string, string[]> = {
  'pages/TekliflerPage.tsx': ['GroupDrawer', 'SartTablosu'],
  'pages/BulgularPage.tsx': ['Gecmis', 'BulguCekmecesi'],
}

/** satır → içinde bulunduğu üst düzey işlev adı (yalnız CEKMECE_BOLUMLERI dosyaları için) */
function bolumHaritasi(dosya: string, satirlar: string[]): (string | null)[] {
  const adlar = CEKMECE_BOLUMLERI[dosya]
  let son: string | null = null
  return satirlar.map((s) => {
    const m = /^(?:export\s+)?(?:function|const)\s+([A-Za-z0-9_]+)/.exec(s)
    if (m) son = m[1] ?? null
    return adlar && son && adlar.includes(son) ? son : null
  })
}

type Ihlaller = Map<string, string[]>
function ekle(m: Ihlaller, anahtar: string, kanit: string) {
  const l = m.get(anahtar) ?? []
  l.push(kanit)
  m.set(anahtar, l)
}

/** Satır taraması (yorumlar hariç). */
function tara(dizinler: string[], uzanti: RegExp, desen: RegExp, haric: (y: string) => boolean = () => false): Ihlaller {
  const m: Ihlaller = new Map()
  for (const d of dizinler)
    for (const f of dosyalar(d, uzanti)) {
      const y = yol(f)
      if (haric(y)) continue
      const satirlar = oku(f).split(/\r?\n/)
      const bolum = bolumHaritasi(y, satirlar)
      satirlar.forEach((s, i) => {
        if (/^\s*(\/\/|\*|\/\*)/.test(s) || !desen.test(s)) return
        ekle(m, bolum[i] ? `${y}#${bolum[i]}` : y, `${y}:${i + 1}: ${s.trim().slice(0, 100)}`)
      })
    }
  return m
}

/**
 * JSX öğesinin sonu — DENGELİ tarama (Tur 60, denetim 52b B4): süslü parantez derinliği ve tırnaklar izlenir; `{…}`
 * içindeki `=>`, `<`, `>` (ok işlevi, karşılaştırma, iç JSX) öğeyi bitirmez. `bas` = `<Ad` sonrası.
 */
function ogeSonu(metin: string, bas: number): number {
  let derin = 0
  for (let i = bas; i < metin.length; i++) {
    const c = metin[i]
    if (c === '"' || c === "'" || c === '`') {
      // tırnaklı metin opak (şablon içindeki `${…}` metin içinde kalır)
      const k = metin.indexOf(c, i + 1)
      if (k < 0) return metin.length
      i = k
      continue
    }
    if (c === '{') derin++
    else if (c === '}') derin = Math.max(0, derin - 1)
    else if (c === '>' && derin === 0) return i + 1
  }
  return metin.length
}

/** Çok satırlı JSX öğesi taraması: `<Ad … />` ya da `<Ad …>` (dengeli); `kosul` öğe metninde aranır. */
function taraOge(dizinler: string[], adlar: string, kosul: (oge: string) => boolean): Ihlaller {
  const m: Ihlaller = new Map()
  const re = new RegExp(`<(?:${adlar})\\b`, 'g')
  for (const d of dizinler)
    for (const f of dosyalar(d, /\.tsx$/)) {
      const y = yol(f)
      const metin = oku(f)
      const satirlar = metin.split(/\r?\n/)
      const bolum = bolumHaritasi(y, satirlar)
      for (const x of metin.matchAll(re)) {
        const oge = metin.slice(x.index, ogeSonu(metin, x.index + x[0].length))
        if (!kosul(oge)) continue
        const no = metin.slice(0, x.index).split('\n').length
        ekle(m, bolum[no - 1] ? `${y}#${bolum[no - 1]}` : y, `${y}:${no}: ${oge.replace(/\s+/g, ' ').slice(0, 100)}`)
      }
    }
  return m
}

/**
 * `className=` DEĞERİ taraması (Tur 60, denetim 52b B6): değer çok satırlı olsa da tamamı (dengeli `{…}` / tırnak)
 * okunur; aynı satırdaki başka öznitelik (ör. `data-testid="yg-veri-yok"`) değer sayılmaz. Yorum satırları hariç.
 */
function taraSinif(dizinler: string[], desen: RegExp): Ihlaller {
  const m: Ihlaller = new Map()
  for (const d of dizinler)
    for (const f of dosyalar(d, /\.tsx$/)) {
      const y = yol(f)
      const metin = oku(f)
      const satirlar = metin.split(/\r?\n/)
      const bolum = bolumHaritasi(y, satirlar)
      for (const x of metin.matchAll(/\bclassName=/g)) {
        const no = metin.slice(0, x.index).split('\n').length
        if (/^\s*(\/\/|\*|\/\*)/.test(satirlar[no - 1] ?? '')) continue
        const deger = sinifDegeri(metin, x.index + x[0].length)
        if (!desen.test(deger)) continue
        ekle(m, bolum[no - 1] ? `${y}#${bolum[no - 1]}` : y, `${y}:${no}: ${deger.replace(/\s+/g, ' ').slice(0, 100)}`)
      }
    }
  return m
}

/** `className=` sonrasındaki değer: `"…"` / `'…'` ya da dengeli `{…}` (çok satırlı olabilir). */
function sinifDegeri(metin: string, bas: number): string {
  const ilk = metin[bas]
  if (ilk === '"' || ilk === "'") {
    const k = metin.indexOf(ilk, bas + 1)
    return metin.slice(bas, k < 0 ? metin.length : k + 1)
  }
  if (ilk !== '{') return ''
  let derin = 0
  for (let i = bas; i < metin.length; i++) {
    if (metin[i] === '{') derin++
    else if (metin[i] === '}' && --derin === 0) return metin.slice(bas, i + 1)
  }
  return metin.slice(bas)
}

const birlesik = (...ms: Ihlaller[]): Ihlaller => {
  const m: Ihlaller = new Map()
  for (const x of ms) for (const [k, v] of x) for (const e of v) ekle(m, k, e)
  return m
}

/** K10 tablo / iskelet bileşenleri (sayfa tarafı) */
// Tur 61-B (KAPI): filtreli sarmalayıcıların TÜM ailesi (Filtreli* / IstemciFiltreli*) — height alt tabloya geçer (ör. FiltreliTotalList)
const K10_BILESENLER = 'DataTable|TotalList|GroupTable|SheetGrid|Skeleton|MiniTable|CompactTable|(?:Istemci)?Filtreli\\w*'

/** Tur 60-F: `height={…}` / `maxHeight={…}` değeri sayıyla BAŞLAMIYOR ama hesaplanıyor (sayıyla başlayanı K10 yakalar); `'fill'` serbest. */
function k10Hesaplanan(oge: string): boolean {
  for (const x of oge.matchAll(/\b(?:height|maxHeight)=\{\s*/g)) {
    const deger = oge.slice((x.index ?? 0) + x[0].length)
    if (/^\d/.test(deger) || /^(['"])fill\1\s*\}/.test(deger)) continue
    return true
  }
  return false
}

const BEKLEYEN_52B: Record<string, string[]> = {
  // raporlar/* + TeklifKarsilastirma (P3/P4); components/indirme(.ts|Bildirimi) = çatı yolu altyapısı (52b panoları kullandıkça kalır)
  K1: [],
  // Tur 52b P2: panolar + satinalma/* çatı yolu göç etti — Excel eylem çubuğunda; liste boş kalır (yeni çatı Excel'i kırmızı)
  K1_cati: [],
  K2: [],
  K3: [
  ],
  K4: [
  ],
  K5: [
  ],
  K6: [],
  K7: [
  ],
  K8: [
  ],
  // Tur 60: İçeri aktar ekranı (IceriAktarPage + iceriAktar/*) ortak tabloya (MiniTable / SheetGrid / FiltreliDataTable) geçti
  K9: [
  ],
  // panolar, ekip, iceriAktar, mobil, ayarlar, drawer + P1 dosyalarındaki çekmeceler (#GroupDrawer, #Gecmis = P4)
  K10: [],
  // Tur 60-F: hesaplanan yükseklik (satır × px). DataTable sayıyı zaten YOK SAYAR (Mesaj 40) — ölü öznitelik. Tur 61-B: çekmeceler,
  // ekip ve yönetim/durum QueryBlock iskeleti de temizlendi — liste boş (baştan boş kalır; yeni hesaplanan yükseklik kırmızı).
  K10_HESAP: [
  ],
  // ekip-/yg-/yp-/gr-/pz-/rk- önekleri (P3, yönetici, Ayarlar)
  K11: [
  ],
  K12: [
  ],
  // aynı: P1 içindeki çekmeceler P4
  K13: [
  ],
  // Tur 61-C: components/DataView + shell/ form-error kalanları göç etti (baştan boş)
  K14: [],
  // P3 (rapor oluşturucu/sihirbaz, VeriYonetimi) + shell süzgeç tarihi
  K15: [
  ],
  // Ayarlar (M38), iceriAktar, yönetici, panolar + Bulgular çekmecesi #Gecmis (P4)
  K16: [
  ],
  // ui/*.css seçicileri görsel ölçümsüz değiştirilmedi (D-görsel / P4); PaketAkisi (P3); yg- (yönetici)
  TASMA: [
  ],
  BIRINCIL: [],
  // Tur 56: Excel ayrı düğme değil — "⋯" menüsünde; arama kutusu tablonun üstündeki TEK araç satırında (baştan boş)
  EXCEL_MENU: [],
  ARAMA_SATIRI: [],
  HIZA: [],
  // Tur 60: elle tablo hizası (dui-ptable__end / __orta) sayfada yazılmaz — `tabloHizaSinifi(tur)` (baştan boş)
  HIZA_ELLE: [],
  // KAPI Tur 56 ölçümü: sayfada tek "⋯" (kabuğun üst çubuk menüsü varsa Excel onun ilk öğesi)
  TEK_MENU: [],
  // panolar, ayarlar, ekip, iceriAktar, drawer + Teklifler çekmecesi #GroupDrawer (P4)
  VERI_YOK: [
  ],
}
/** Bekleyen liste boyları (Tur 52b sonu) — eşitlikle denetlenir; büyütmek iki yerde bilinçli değişiklik ister */
const TAVAN: Record<string, number> = {
  K1: 0, K1_cati: 0, K2: 0, K3: 0, K4: 0, K5: 0, K6: 0, K7: 0, K8: 0, K9: 0,
  K10: 0, K10_HESAP: 0, K11: 0, K12: 0, K13: 0, K14: 0, K15: 0, K16: 0, TASMA: 0, BIRINCIL: 0, VERI_YOK: 0,
  EXCEL_MENU: 0, ARAMA_SATIRI: 0, HIZA: 0, HIZA_ELLE: 0, TEK_MENU: 0,
}

function kural(ad: string, m: Ihlaller) {
  const bekleyen = BEKLEYEN_52B[ad] ?? []
  const yeni = [...m.keys()].filter((k) => !bekleyen.includes(k)).flatMap((k) => m.get(k) ?? [])
  const cikar = bekleyen.filter((k) => !m.has(k)).map((k) => `${k} artık kuralı tutuyor → BEKLEYEN_52B.${ad} listesinden çıkar`)
  expect(yeni, `${ad}: yeni ihlal (listede yok)`).toEqual([])
  expect(cikar, `${ad}: liste küçülmeli`).toEqual([])
  // Tur 52b denetim B2: tavan = liste boyu (eşitlik) — dosya çıkınca tavan da düşer, liste sessizce genişleyemez
  expect(bekleyen.length, `${ad}: TAVAN liste boyuna eşit olmalı`).toBe(TAVAN[ad] ?? 0)
}

const EKRAN = ['pages', 'drawer', 'components', 'shell']

describe('M40 detektör — envanter 16 kuralı (tüm dosyalar; 52b istisnaları BEKLEYEN_52B listesinde)', () => {
  it('liste sayfaları (P1) istisnasız: BEKLEYEN_52B\'de çıplak P1 dosyası yok; yalnız tanımlı çekmece bölümleri', () => {
    const kotu: string[] = []
    for (const [k, l] of Object.entries(BEKLEYEN_52B))
      for (const a of l) {
        if (!listeSayfasi(a)) continue
        const [d, fn] = a.split('#')
        if (!fn || !(CEKMECE_BOLUMLERI[d ?? ''] ?? []).includes(fn)) kotu.push(`${k}: ${a}`)
      }
    expect(kotu).toEqual([])
  })

  it('K1: Excel adı yalnız eylem sözlüğünden — ekranlarda "Excel’e aktar" / "Seçimi Excel’e aktar (N)" metni yok', () => {
    kural('K1', tara(EKRAN, /\.tsx?$/, /Excel[’']e aktar|Seçimi Excel/))
  })

  it('K1 (çatı yolu): tablo çatısına Excel konmaz — `excel=` / useCatiExcel / DisaAktarDugmesi yalnız göç etmemiş 52b ekranlarında', () => {
    kural('K1_cati', tara(['pages', 'drawer'], /\.tsx$/, /\bexcel=\{|useCatiExcel\(|<DisaAktarDugmesi\b/))
  })

  it('HIZA (Tur 56): sayfa sütun başına elle hiza vermez — hiza YALNIZ türden (ui kuralı tek kaynak; `tur` verilir)', () => {
    kural('HIZA', tara(EKRAN, /\.tsx?$/, /\balign: ?'(start|end|center)'|\balign=\{|textAlign/))
  })

  it('HIZA_ELLE (Tur 60): elle tablo hücresi hizayı sınıf adıyla yazmaz (dui-ptable__end / __orta) — tabloHizaSinifi(tur)', () => {
    kural('HIZA_ELLE', tara(EKRAN, /\.tsx?$/, /dui-ptable__(end|orta)\b/))
  })

  it('K2: IndirDugmesi\'ne className verilmez', () => {
    kural('K2', taraOge(EKRAN, 'IndirDugmesi', (o) => /\bclassName=/.test(o)))
  })

  it('K3: Yazdır/PDF tek sabit (ACTIONS.pdf) — ekranlarda "Yazdır" / "PDF · …" metni yok', () => {
    kural('K3', tara(EKRAN, /\.tsx?$/, /Yazdır|PDF · /))
  })

  it('K4: pages/ içinde dui-btn sınıfı ve ham <button> yok — eylemler ActionBar / Button / EntityLink', () => {
    kural('K4', tara(['pages'], /\.tsx$/, /dui-btn|<button\b/))
  })

  it('K5: Sil birincil değil — "Sil" adlı birincil düğme yok (Button variant="primary" / dui-btn--primary)', () => {
    const silBirincil = (o: string) => /variant="primary"|dui-btn--primary/.test(o) && /(label=["{`][^"}`]*\bSil\b|\bSil\b[^<]*$)/.test(o)
    // öğe açılışı + ardından gelen çocuk metni (kapanışa kadar) birlikte okunur
    const m: Ihlaller = new Map()
    for (const d of EKRAN)
      for (const f of dosyalar(d, /\.tsx$/)) {
        const y = yol(f)
        const metin = oku(f)
        for (const x of metin.matchAll(/<(Button|button)\b(?:=>|[^<>])*?>([^<]*)<\/\1>/g)) {
          const ac = x[0].slice(0, x[0].length - (x[2] ?? '').length - (x[1] ?? '').length - 3)
          if (/variant="primary"|dui-btn--primary/.test(ac) && /(^|\s|“|")Sil\b|\bsil\b/.test(x[2] + ' ' + (/label=["{`]([^"}`]*)/.exec(ac)?.[1] ?? '')))
            ekle(m, y, `${y}:${metin.slice(0, x.index).split('\n').length}: ${x[0].replace(/\s+/g, ' ').slice(0, 100)}`)
        }
        for (const x of metin.matchAll(/<Button\b(?:=>|[^<>])*?\/>/g)) if (silBirincil(x[0])) ekle(m, y, `${y}:${metin.slice(0, x.index).split('\n').length}: ${x[0].slice(0, 100)}`)
      }
    kural('K5', m)
  })

  it('K6: <section/div className="page…"> elle kurulmaz; her *Page.tsx bir çerçeveyle (PageFrame ya da adaptörü) çizilir', () => {
    const elle = tara(['pages'], /\.tsx$/, /<(section|div) className="page[ "]/)
    const cercevesiz: Ihlaller = new Map()
    for (const f of dosyalar('pages', /Page\.tsx$/)) {
      const y = yol(f)
      if (y === 'pages/Page.tsx') continue
      if (!/<(PageFrame|Page|ListeSayfasi|RaporCercevesi)\b/.test(oku(f))) ekle(cercevesiz, y, `${y}: PageFrame yok`)
    }
    kural('K6', birlesik(elle, cercevesiz))
  })

  it('K7: dui-pagehead__row / __actions / dui-pagerow pages/ içinde yok', () => {
    kural('K7', tara(['pages'], /\.tsx$/, /dui-pagehead__row|dui-pagehead__actions|dui-pagerow/))
  })

  it('K8: elle <nav aria-label="Yol"> yok — yol PageFrame yuvasında', () => {
    kural('K8', tara(EKRAN, /\.tsx$/, /<nav aria-label="Yol"/))
  })

  it('K9: pages/ içinde <table> / dui-ptable yok — DataTable · CompactTable · CompareGrid', () => {
    kural('K9', tara(['pages'], /\.tsx$/, /<table\b|dui-ptable/))
  })

  it('K10 (sayfalar): tablo / iskelet bileşenlerine sayısal yükseklik verilmez; ui tablolarında sabit yükseklik yok', () => {
    const sayfa = taraOge(['pages', 'drawer', 'components'], K10_BILESENLER, (o) => /\b(height|maxHeight)=\{\d/.test(o))
    const ui = tara(['ui'], /^(GroupTable|SheetGrid|TotalList|PivotGrid|CompareGrid|ChangeSet|Ledger)\.tsx$/, /calc\(100vh|max-?[hH]eight|height:\s*\d/)
    kural('K10', birlesik(sayfa, ui))
  })

  it('K10_HESAP: tablo / iskelet bileşenine HESAPLANAN yükseklik de verilmez (satır sayısı × px → iç kaydırma kutusu)', () => {
    // Tur 60-F: K10 yalnız sayıyla başlayanı yakalıyordu; `height={(n > 8 ? 8 : n) * 44 + 48}` kaçıyordu. Yalnız 'fill' serbest.
    kural('K10_HESAP', taraOge(['pages', 'drawer', 'components'], K10_BILESENLER, k10Hesaplanan))
  })

  it('K11: pages/ içinde dui- dışı sınıf yok (beyaz liste: muted, page); app.css\'te sayfa önekli (ekip-/yg-/yp-) sınıf yok', () => {
    const BEYAZ = new Set(['muted', 'page'])
    const m: Ihlaller = new Map()
    for (const f of dosyalar('pages', /\.tsx$/)) {
      const y = yol(f)
      const satirlar = oku(f).split(/\r?\n/)
      const bolum = bolumHaritasi(y, satirlar)
      satirlar.forEach((s, i) => {
        for (const x of s.matchAll(/className=(?:"([^"]*)"|\{`([^`]*)`\}|\{'([^']*)'\})/g)) {
          const yabanci = (x[1] ?? x[2] ?? x[3] ?? '').replace(/\$\{[^}]*\}/g, ' ').split(/\s+/).filter((t) => t && !t.startsWith('dui-') && !BEYAZ.has(t))
          if (yabanci.length) ekle(m, bolum[i] ? `${y}#${bolum[i]}` : y, `${y}:${i + 1}: ${yabanci.join(' ')}`)
        }
      })
    }
    const app = oku(join(SRC, 'styles/app.css'))
    for (const on of ['ekip-', 'yg-', 'yp-']) {
      const n = (app.match(new RegExp(`\\.${on}[a-z]`, 'g')) ?? []).length
      if (n) ekle(m, `styles/app.css::${on}`, `styles/app.css: ${n} adet .${on}* seçici`)
    }
    kural('K11', m)
  })

  it('K12: pages/ ve drawer/ içinde satır içi stil (style={{) yok', () => {
    kural('K12', tara(['pages', 'drawer'], /\.tsx$/, /style=\{\{/))
  })

  it('K13: boş sonuç tek bileşen — EmptyState (EmptyResult / NoticeCard kind="bos" yok)', () => {
    // Tur 61-A2: NoticeCard öğesi dengeli okunur — `kind="bos"` başka satırda / başka öznitelikten sonra da yakalanır
    const D = ['pages', 'drawer', 'components']
    kural('K13', birlesik(tara(D, /\.tsx$/, /<EmptyResult\b/), taraOge(D, 'NoticeCard', (o) => /\bkind="bos"/.test(o))))
  })

  it('K14: form-error / veri-yok / error-box sınıfları yalnız ui/', () => {
    // Tur 60 (B6): değer bazlı — çok satırlı className yakalanır, aynı satırdaki data-testid yanlış pozitif vermez
    kural('K14', taraSinif(EKRAN, /\b(form-error|veri-yok|error-box)\b/))
  })

  it('K15: çıplak TarihAlani yok — tarih girişi DateRange (aralık / tek · açılır / satır içi); ui tüketicileri de taranır', () => {
    // Tur 61-C (KAPI): ui/ altındaki tüketiciler (ör. TabloFiltre) de kapsamda; yalnız DateRange'in kendi kaynağı ve TarihAlani tanımı hariç
    kural('K15', tara([...EKRAN, 'ui'], /\.tsx$/, /<TarihAlani\b/, (y) => y === 'ui/DateRange.tsx' || y === 'ui/TarihAlani.tsx'))
  })

  it('K16: yeni filtreli sarmalayıcı türü yok (tanım kümesi sabit); FiltreliMiniTablo / ElleTablo / PTablo kullanımı yalnız bekleyenlerde', () => {
    const tanimlar = new Set<string>()
    for (const d of ['ui', 'pages', 'drawer', 'components', 'shell'])
      for (const f of dosyalar(d, /\.tsx?$/)) for (const x of oku(f).matchAll(/export (?:function|const) ((?:Istemci)?Filtreli\w*)/g)) tanimlar.add(x[1] ?? '')
    // Tur 61-A2: FiltreliMiniTablo / FiltreliElleTablo / FiltreliPTablo kalktı — küme daraldı; geri dönen ad yeni tür sayılır (kırmızı)
    expect([...tanimlar].sort()).toEqual(['FiltreliDataTable', 'FiltreliGrupTablo', 'FiltreliTablo', 'FiltreliTotalList', 'IstemciFiltreliTablo'])
    kural('K16', tara(['pages', 'drawer', 'components'], /\.tsx$/, /<(FiltreliMiniTablo|FiltreliElleTablo|FiltreliPTablo)\b/))
  })
})

describe('M40 detektör — dört M40 kuralı', () => {
  it('M40 taşma: dikey overflow:auto/scroll yalnız katmanlarda (çekmece gövdesi, pencere, açılır menü) — sayfa içi kayan kutu yok', () => {
    /** katman = sayfanın ÜSTÜNDE açılan yüzey; sayfa içi bölme değildir (gerekçe: Mesaj 40 "kaydırma yalnız Drawer gövdesinde") */
    // Tur 58 (karar): süzgeç penceresinde alan ve değer sütunları kendi içinde kayar — pencerenin (katman) parçaları
    // Tur 72 (karar 2026-10-22, açık istek): içe aktarma eşleme ızgarası kendi kutusunda kayar, dibi ekranın tabanına
    // oturur (`sheetgrid--kutu`) — sayfayla akınca yatay çubuk çok altta kalıyor, başlıklar satırlara biniyordu. Tek istisna.
    const KATMAN = /drawer__body|dialog|modal|pop__panel|vmenu__panel|sheet__body|ssel__list|tf-katman|tf-menu|tf-degerler|bilgi__panel|facet__body|facet__col--(alan|deger)|sheetgrid--kutu|gridrail--sigdir/
    const m: Ihlaller = new Map()
    for (const d of ['ui', 'styles'])
      for (const f of dosyalar(d, /\.css$/)) {
        const y = yol(f)
        const css = oku(f).replace(/\/\*[\s\S]*?\*\//g, '')
        for (const x of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
          const sec = (x[1] ?? '').trim().replace(/\s+/g, ' ')
          if (/(^|[;{\s])overflow(-y)?\s*:\s*(auto|scroll)/.test(x[2] ?? '') && !KATMAN.test(sec)) ekle(m, `${y}::${sec}`, `${y}: ${sec}`)
        }
      }
    for (const [k, v] of tara(['pages', 'drawer', 'components', 'shell', 'ui'], /\.tsx$/, /overflow(Y)?:\s*['"](auto|scroll)/)) for (const e of v) ekle(m, k, e)
    kural('TASMA', m)
  })

  // hesaplanmış sıfır (boş küme toplamı, sayaç haritasında olmayan anahtar) satır sonu `// gercek-sifir: neden` ile işaretlenir
  it('M40 null → "veri yok": ekranda null girdi `?? 0` / `|| 0` (ikinci argüman, iç çağrı dahil) ile sayıya çevrilip biçimlenmez', () => {
    kural('VERI_YOK', tara(['pages', 'drawer', 'components'], /\.tsx$/, /^(?!.*gercek-sifir).*fmt(Int|Amount|Pct|Num|Money|Para)\w*\((?:[^()]|\([^()]*\))*?(\?\?|\|\|)\s*0\s*[,)]/))
  })
})

/** Tur 56: masaüstünde sayfadaki ayrı Excel düğmeleri (menü öğesi olmayan; telefon eylem sayfası / pencere dışında) */
function ayriExcelDugmeleri(kok: ParentNode = document): HTMLElement[] {
  return [...kok.querySelectorAll<HTMLElement>('button, a')].filter((b) => {
    if (b.getAttribute('role') === 'menuitem' || b.closest('[role="dialog"], [role="menu"]')) return false
    const ad = (b.getAttribute('aria-label') ?? b.textContent ?? '').trim()
    return b.dataset.eylem === 'excel' || /excel$/.test(b.dataset.testid ?? '') || /^Excel\b/.test(ad)
  })
}

/** Tur 56: liste çerçevesinin araması tablonun üstündeki TEK araç satırında (`.dui-ritim__satir`) değilse */
function ayriAramalar(kok: ParentNode = document): HTMLElement[] {
  return [...kok.querySelectorAll<HTMLElement>('.dui-pageframe--liste')].flatMap((f) => {
    const satir = f.querySelector('.dui-ritim__satir')
    const aramalar = [...f.querySelectorAll<HTMLElement>('[data-yuva="suzgec"] input')].filter((i) => i.closest('.dui-pageframe--liste') === f)
    return aramalar.filter((i) => !satir || !satir.contains(i))
  })
}

describe('M40 detektör — Tur 56 EK-2: sütun hizası türden (başlık = hücre)', () => {
  // Siparişler ve Tedarikçiler ekran render'ı: ekran2.test.tsx (gerçek satırlarla) — hizaUyumsuzlari aynı denetçi
  it('KAPI 1366 ölçümü: Ürünler sütunlarının HEPSİ türlü (katalog türü görüntüyü ezmez); sayı/tutar sağ, ad/risk sol, ABC orta', async () => {
    const { urunSutunlari } = await import('../pages/urunler/sutunlar')
    const t = Object.fromEntries(urunSutunlari(() => undefined).map((c) => [c.key, c.tur ?? '-']))
    expect(Object.entries(t).filter(([, v]) => v === '-'), 'türsüz sütun').toEqual([])
    expect(t).toMatchObject({ urun: 'metin', fiyat: 'sayi', sapma: 'sayi', risk: 'metin', abc: 'kod', son: 'tarih', tutar: 'tutar' })
    // bileşik hücre (yığın, delta) hücrenin hizasını izler — iç kutu içerik genişliğinde, kenara oturur
    const css = oku(join(SRC, 'ui/ui.css'))
    expect(css).toMatch(/\.dui-table__cell--end > :is\(div, \.dui-cellstack, \.dui-overflow, \.dui-delta\) \{\s*width: fit-content;\s*margin-left: auto;/)
    expect(css).toMatch(/\.dui-table__cell--orta > :is\(div, \.dui-cellstack, \.dui-overflow, \.dui-delta\) \{\s*width: fit-content;\s*margin-inline: auto;/)
  })
  it('türlü sütun: DataTable başlık ve hücre aynı hiza sınıfını taşır (kod/tarih ortada, tutar sağda, metin solda)', () => {
    type S = { a: string; k: string; t: string; n: number }
    const kol = (key: string, tur: Column<S>['tur']): Column<S> => ({ key, header: key, tur, cell: (r) => String(r[key as keyof S]) })
    const { container } = render(createElement(DataTable<S>, { rows: [{ a: 'Ad', k: '02', t: '2025-01-01', n: 5 }], columns: [kol('a', 'metin'), kol('k', 'kod'), kol('t', 'tarih'), kol('n', 'tutar')], rowKey: (r) => r.a, label: 'uyd' }))
    expect(container.querySelectorAll('.dui-table__cell[class*="dui-tur-"]').length).toBeGreaterThanOrEqual(8)
    expect(hizaUyumsuzlari(container)).toEqual([])
    expect(container.querySelectorAll('.dui-table__cell--orta').length).toBe(4)
  })
})

describe('M40 detektör — DOM: birincil ≤ 1 · Excel yalnız "⋯" · arama araç satırında (tüm gezinme rotaları)', () => {
  const ROTALAR = [
    '/ozet', '/acik-siparisler', '/bulgular', '/risk', '/talepler', '/siparisler', '/tedarikciler', '/urunler', '/teklifler',
    '/toplu-analiz?tur=urun&id=1,2', '/analizler', '/ekip', '/raporlar', '/raporlar/yeni', '/raporlar/gelen', '/iceri-aktar', '/ayarlar', '/yonetici',
  ]
  it('her rotada birincil düğme ≤ 1 ve hiçbiri "Sil" değil; ayrı Excel düğmesi yok; liste araması tek araç satırında', async () => {
    const m: Ihlaller = new Map()
    const excel: Ihlaller = new Map()
    const arama: Ihlaller = new Map()
    const tekMenu: Ihlaller = new Map()
    for (const r of ROTALAR) {
      mockServer(happyHandler)
      const { unmount } = renderApp(r)
      // sayfa gövdesi çizilene ve ilk istekler yanıtlanana kadar (Ekip/Ayarlar h1 taşımıyor — K6 bekleyeni)
      await waitFor(() => expect(document.querySelector('main')?.childElementCount ?? 0, `${r}: gövde çizilmedi`).toBeGreaterThan(0))
      await new Promise((ok) => setTimeout(ok, 60))
      const birincil = [...document.querySelectorAll<HTMLElement>('.dui-btn--primary, [data-stil="birincil"]')].filter((b) => !b.closest('[role="dialog"]'))
      const adlar = [...new Set(birincil)].map((b) => (b.getAttribute('aria-label') ?? b.textContent ?? '').trim())
      if (adlar.length > 1) ekle(m, r, `${r}: ${adlar.length} birincil — ${adlar.join(' · ')}`)
      for (const a of adlar) if (/(^|\s)Sil\b/.test(a)) ekle(m, r, `${r}: "Sil" birincil — ${a}`)
      for (const b of ayriExcelDugmeleri()) ekle(excel, r, `${r}: ayrı Excel düğmesi — ${b.tagName} ${(b.textContent ?? '').slice(0, 120)}`)
      for (const i of ayriAramalar()) ekle(arama, r, `${r}: arama araç satırında değil — ${i.tagName} ${i.getAttribute('aria-label') ?? ''}`)
      const ucNokta = [...document.querySelectorAll<HTMLElement>('.dui-vmenu__trigger')].filter((b) => !b.closest('[role="dialog"]'))
      if (ucNokta.length > 1) ekle(tekMenu, r, `${r}: ${ucNokta.length} "⋯" — ${ucNokta.map((b) => b.getAttribute('aria-label')).join(' · ')}`)
      unmount()
    }
    kural('BIRINCIL', m)
    kural('EXCEL_MENU', excel)
    kural('ARAMA_SATIRI', arama)
    kural('TEK_MENU', tekMenu)
  }, 90_000)
})

// ── Tur 54 — sıkışık sayfa (karar: "kocaman başlık, altına yazı, altına KPI… bu kadar uzatma"; "tablolar kenara
// oturmuyor"; "sütun genişliği çizgileri görünmüyor"; "taleplerde KPI yok"). Kurallar YENİ düzeni zorlar. ──────────
describe('M40 detektör — Tur 54 sıkışık düzen', () => {
  const h = createElement
  it('liste: başlık ve amaç GÖRSEL değil (h1 + amaç .dui-sr), eylemler ayrı satır açmaz — süzgeç satırının sağ ucunda', async () => {
    const { PageFrame } = await import('../ui')
    const { container } = render(
      h(PageFrame, { density: 'liste', baslik: 'Uyd liste', amac: 'Uyd amaç cümlesi', eylemler: h('button', { type: 'button' }, 'Uyd eylem'), suzgec: h('input', { 'aria-label': 'ara' }) }, h('p', null, 'gövde')),
    )
    const kok = container.querySelector('.dui-pageframe')!
    expect(kok.querySelector('[data-yuva="cubuk"]'), 'liste sayfasında başlık/eylem satırı açılmaz').toBeNull()
    expect(kok.querySelector('h1')!.classList.contains('dui-sr')).toBe(true)
    const amac = [...kok.querySelectorAll('.dui-pageframe__amac')]
    expect(amac.length).toBe(1)
    expect(amac.every((p) => p.classList.contains('dui-sr')), 'görünür açıklama satırı yok').toBe(true)
    expect(kok.getAttribute('aria-describedby')).toBe(amac[0]!.id)
    const eylem = kok.querySelector('.dui-pageframe__eylemler')!
    expect(eylem.closest('[data-yuva="suzgec"]'), 'eylemler arama + sekmeler satırının sağ ucunda').not.toBeNull()
  })
  it('pano: eylemler dış uca (Analizler alt sekme satırı) ya da cevap cümlesinin sağına girer; kendi satırı yalnız yuva yoksa', async () => {
    const { PageFrame, SayfaUcuContext, DecisionHeader } = await import('../ui')
    const uc = document.createElement('div')
    document.body.appendChild(uc)
    const dis = render(h(SayfaUcuContext.Provider, { value: uc }, h(PageFrame, { density: 'pano', eylemler: h('button', { type: 'button' }, 'Uyd Excel') }, h('p', null, 'kutu'))))
    expect(dis.container.querySelector('[data-yuva="cubuk"]'), 'dış uç varken eylem satırı açılmaz').toBeNull()
    expect(uc.textContent).toContain('Uyd Excel')
    dis.unmount()
    uc.remove()
    const cevap = render(h(PageFrame, { density: 'pano', eylemler: h('button', { type: 'button' }, 'Uyd Excel') }, h(DecisionHeader, { title: 'Uyd', parts: [] })))
    expect(cevap.container.querySelector('[data-yuva="cubuk"]'), 'cevap yuvası varken eylem satırı açılmaz').toBeNull()
    expect(cevap.container.querySelector('[data-yuva="cevap-ucu"]')!.textContent).toContain('Uyd Excel')
    cevap.unmount()
    const yalniz = render(h(PageFrame, { density: 'pano', eylemler: h('button', { type: 'button' }, 'Uyd Excel') }, h('p', null, 'kutu')))
    expect(yalniz.container.querySelector('[data-yuva="cubuk"]')!.textContent).toContain('Uyd Excel')
  })
  it('liste: sayfanın ilk tablosunun çatısı (sayım + araçlar) bulgu satırının SAĞINDA — ayrı satır açmaz', async () => {
    const { PageFrame, BulguSatiri, FiltreliTablo } = await import('../ui')
    const d = {
      katalog: { tablo: 'uyd', gruplar: [{ anahtar: 'g', ad: 'G' }], sutunlar: [{ anahtar: 'a', ad: 'A', grup: 'g', tur: 'metin' as const, varsayilanGorunur: true, filtrelenir: true, siralanir: true, veriYok: false }] },
      filtreler: [],
      onFiltreler: () => undefined,
      sutunlar: ['a'],
      onSutunlar: () => undefined,
      degerYukle: async () => null,
      ozet: { satir: 3, toplamSatir: 3, toplamTry: null, kural: null, n: null },
    }
    const { container } = render(h(PageFrame, { density: 'liste', baslik: 'Uyd' }, h(BulguSatiri, null, h('span', null, 'Uyd bulgu cümlesi')), h(FiltreliTablo, { ...d, children: () => h('div', null, 'tablo') })))
    await waitFor(() => expect(container.querySelector('.dui-ritim__satir [data-testid="tablo-cati"]'), 'çatı bulgu satırında').not.toBeNull())
    expect(container.querySelector('.dui-tf > [data-testid="tablo-cati"]'), 'tablonun üstünde ikinci satır yok').toBeNull()
  })
  it('Tur 56: TEK araç satırı — süzgeç (arama) solda, bulgu ortada, eylemler (⋯, Excel içinde) en sağda; ayrı süzgeç/eylem satırı yok', async () => {
    const { PageFrame, BulguSatiri, ActionBar } = await import('../ui')
    const { container } = render(
      h(
        PageFrame,
        { density: 'liste', yol: 'Kayıtlar', baslik: 'Uyd', eylemler: h(ActionBar, { eylemler: { excel: { onClick: () => undefined } } }), suzgec: h('input', { 'aria-label': 'ara' }) },
        h('div', { className: 'dui-ritim__kpi' }, 'kpi'),
        h(BulguSatiri, null, h('span', null, 'Uyd bulgu cümlesi')),
        h('p', null, 'tablo'),
      ),
    )
    const kok = container.querySelector('.dui-pageframe')!
    const satir = kok.querySelector('.dui-ritim__satir')!
    expect(kok.querySelector(':scope > [data-yuva="suzgec"]'), 'ayrı süzgeç satırı yok').toBeNull()
    expect(kok.querySelector('[data-yuva="cubuk"]'), 'düz metin yol izi ayrı satır açmaz').toBeNull()
    expect(satir.querySelector('[data-yuva="arac-bas"] input[aria-label="ara"]'), 'arama satırın solunda').not.toBeNull()
    // Tur 67-B: tablo araması yuvası (`__ara`) bulgu (i)'sinden sonra, tablo çatısından önce
    expect([...satir.children].map((c) => c.className.split(' ')[0])).toEqual(['dui-ritim__bas', 'dui-ritim__sol', 'dui-ritim__ara', 'dui-ritim__arac', 'dui-ritim__son'])
    expect(satir.querySelector('[data-yuva="arac-son"] .dui-vmenu__trigger'), '"⋯" satırın sağ ucunda').not.toBeNull()
    expect(ayriExcelDugmeleri(kok), 'Excel ayrı düğme değil').toEqual([])
    expect(ayriAramalar(kok)).toEqual([])
  })
  it('Tur 56 EK-1 + Tur 58 (karar: ad sığmıyordu; tek satırda daha çok alan): [ok] [işaret] [ad · meta TEK satır]; ad metaya yer kaybetmez', async () => {
    const { FacetFieldList } = await import('../ui')
    const ad = 'Sipariş tipi çok uzun bir alan adı ki sığmaz'
    const { container } = render(
      h(FacetFieldList, { fields: [{ key: 'a', label: ad, meta: '6 değer · %100 dolu', group: 'g', mark: '≡' }], groups: [{ key: 'g', title: 'Sipariş · bütün sipariş' }], onPick: () => undefined }),
    )
    const satir = container.querySelector('.dui-facet__field')!
    expect([...satir.children].map((c) => (c.tagName === 'svg' ? 'ok' : c.className.split(' ')[0]))).toEqual(['ok', 'dui-facet__mark', 'dui-facet__field-metin'])
    expect([...satir.querySelector('.dui-facet__field-metin')!.children].map((c) => c.className.split(' ')[0])).toEqual(['dui-facet__field-label', 'dui-facet__field-meta'])
    expect(satir.querySelector('.dui-facet__field-label')).toHaveAttribute('title', ad)
    const css = oku(join(SRC, 'ui/facets.css'))
    const kural = (sec: string) => new RegExp(`(^|\\n)${sec.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{([^}]*)\\}`).exec(css)?.[2] ?? ''
    const alan = kural('.dui-facet__field')
    expect(alan, 'satır flex, sarmaz (ızgara 4 çocuğu sığdıramıyordu)').toMatch(/display: flex;[\s\S]*flex-wrap: nowrap;[\s\S]*justify-content: flex-start;/)
    expect(alan).not.toMatch(/grid-template-columns/)
    expect(kural('.dui-facet__field-label'), 'ad sola yaslı, üç nokta').toMatch(/text-align: left;[\s\S]*text-overflow: ellipsis;/)
    expect(kural('.dui-facet__field-metin'), 'ad + meta yan yana, kalan genişlik').toMatch(/flex: 1 1 auto;[\s\S]*flex-direction: row;/)
    const meta = kural('.dui-facet__field-meta')
    expect(meta, 'meta en sağda, kesilir, ÖNCE o kısalır (ad korunur)').toMatch(/flex: 0 100 auto;[\s\S]*margin-left: auto;[\s\S]*text-overflow: ellipsis;/)
    expect(oku(join(SRC, 'ui/facets.css')), 'alan sütunu ≥340px, koşul tabanda').toMatch(/grid-template-columns: 340px minmax\(0, 1fr\);[\s\S]*grid-template-areas: 'alan deger' 'kosul kosul';/)
    expect(kural('.dui-facet__group-title')).toMatch(/text-align: left;/)
  })
  it('Tur 56 (KAPI 1366): ≥1024 px araç satırı SARMAZ — bulgu ve çatı metni kısalır, "⋯" / düğmeler daralmaz; sarma yalnız <1024', () => {
    const css = oku(join(SRC, 'ui/m40.css'))
    const i = css.indexOf('@media (min-width: 1024px)')
    expect(i, '≥1024 bloğu').toBeGreaterThan(-1)
    let d = 0
    let j = css.indexOf('{', i)
    const bas = j
    for (; j < css.length; j++) {
      if (css[j] === '{') d++
      else if (css[j] === '}' && --d === 0) break
    }
    const blok = css.slice(bas, j)
    const kural = (sec: string) => {
      const k = blok.indexOf(sec)
      if (k < 0) return ''
      const a = blok.indexOf('{', k)
      return blok.slice(a + 1, blok.indexOf('}', a))
    }
    expect(kural('.dui-ritim__satir,'), 'satır sarmaz').toMatch(/flex-wrap: nowrap/)
    expect(kural('.dui-ritim__satir > .dui-ritim__bas ~ .dui-ritim__sol,'), 'bulgu kalan genişlik, daralabilir').toMatch(/flex: 1 1 0;[\s\S]*min-width: 0/)
    expect(kural('.dui-ritim__arac .dui-cati__sol > .dui-cati__not'), '"N sütun gizli" kısalır').toMatch(/text-overflow: ellipsis/)
    expect(kural('.dui-ritim__arac .dui-cati__sag,'), 'düğmeler ve "⋯" daralmaz').toMatch(/flex: none/)
    // <1024 sarma serbest: temel kural wrap
    expect(css).toMatch(/\.dui-ritim__satir \{[^}]*flex-wrap: wrap/)
  })
  it('kaynak: pages/ bulgu satırını elle kurmaz (BulguSatiri) — çatı yuvası her liste sayfasında aynı', () => {
    expect(ihlaller(['pages'], /\.tsx$/, /className="dui-ritim__(satir|sol)"/)).toEqual([])
  })
  it('kaynak: tablo kabında genişlik tavanı / ortalama yok — tablo içerik alanının tam genişliği (kenara oturur)', () => {
    const css = oku(join(SRC, 'ui/tablo-filtre.css'))
    const kural = /\.dui-cati-tavan\s*\{([^}]*)\}/.exec(css)?.[1] ?? ''
    expect(kural).toMatch(/width:\s*100%/)
    expect(kural).not.toMatch(/max-width|margin-inline/)
    const pad = /--dui-page-pad:\s*(\d+)px/.exec(oku(join(SRC, 'ui/tokens.css')))
    expect(Number(pad?.[1])).toBeLessThanOrEqual(12)
  })
  it('kaynak: sütun genişliği tutamağı her zaman görünür ≥2 px çizgi (token rengi), tutma alanı ≥8 px', () => {
    const css = oku(join(SRC, 'ui/tablo-filtre.css'))
    const kok = /^\.dui-table__resize\s*\{([^}]*)\}/m.exec(css)?.[1] ?? ''
    expect(Number(/width:\s*(\d+)px/.exec(kok)?.[1])).toBeGreaterThanOrEqual(8)
    const cizgi = /\.dui-table__resize::after\s*\{([^}]*)\}/.exec(css)?.[1] ?? ''
    expect(Number(/width:\s*(\d+)px/.exec(cizgi)?.[1])).toBeGreaterThanOrEqual(2)
    expect(cizgi).toMatch(/background:\s*var\(--dui-color-/)
  })
  it('Talepler KPI: yalnız uçtan gelen sayılar; null → "veri yok" kartı (0 yazılmaz)', async () => {
    const { talepKpiKartlari } = await import('../pages/TaleplerPage')
    const { KpiStrip } = await import('../ui')
    const bos = talepKpiKartlari({ toplam: null, bekleyen: null, ortBekleme: null, beklemeN: null })
    expect(bos.map((k) => k.id)).toEqual(['talep-kalem', 'talep-bekliyor', 'talep-ort-bekleme'])
    expect(bos.every((k) => k.state === 'veri-yok')).toBe(true)
    const { container, unmount } = render(h(KpiStrip, { cards: bos, label: 'Talep' }))
    expect(container.querySelectorAll('.dui-kpicard--veriyok').length).toBe(3)
    expect(container.textContent).not.toMatch(/\b0\b/)
    unmount()
    const dolu = talepKpiKartlari({ toplam: 1200, bekleyen: 300, ortBekleme: 12.34, beklemeN: 900 })
    expect(dolu.map((k) => (k.state === 'veri-yok' || k.state === 'kilitli' ? null : k.value))).toEqual(['1.200', '300', '12,3'])
    const durumsuz = talepKpiKartlari({ toplam: 5, bekleyen: null, ortBekleme: null, beklemeN: null, durumYok: true })
    expect(durumsuz[1]!.state).toBe('veri-yok')
  })
})

// ── Tur 54 Madde 8 (karar: "sayfayı ilk açtığımda tablolar tam genişlikte açılıp sonra daralıyor") ──────────────────
describe('M40 detektör — Tur 54 Madde 8: tablo ilk çizimden itibaren son genişliğinde', () => {
  type R = { id: string; ad: string; tutar: number }
  const kolon: Column<R>[] = [
    { key: 'id', header: 'No', tur: 'kod', cell: (r) => r.id },
    { key: 'ad', header: 'Ad', tur: 'metin', cell: (r) => r.ad },
    { key: 'tutar', header: 'Tutar', tur: 'tutar', cell: (r) => String(r.tutar) },
  ]
  const izler = (el: Element) => (el as HTMLElement).style.getPropertyValue('--dui-tpl-d').trim().split(/\s+(?![^(]*\))/)
  it('kaynak: kap genişliği boyamadan ÖNCE ölçülür (useElementWidth → useLayoutEffect)', () => {
    const src = oku(join(SRC, 'ui/useMedia.ts'))
    const govde = src.slice(src.indexOf('export function useElementWidth'), src.indexOf('export function kaydiranAta'))
    expect(govde).toMatch(/useLayoutEffect\(/)
    expect(govde).not.toMatch(/\buseEffect\(/)
  })
  it('ölçüldükten sonra izler kabı DOLDURUR (ilk çizimdeki fr düzeniyle aynı dış genişlik) — ortalanmış dar tablo yok', () => {
    const asil = HTMLElement.prototype.getBoundingClientRect
    const asilRo = globalThis.ResizeObserver
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver
    HTMLElement.prototype.getBoundingClientRect = function () {
      return { width: 1600, height: 400, top: 0, left: 0, right: 1600, bottom: 400, x: 0, y: 0, toJSON: () => ({}) } as DOMRect
    }
    try {
      const { container, rerender } = render(createElement(DataTable<R>, { rows: [], columns: kolon, rowKey: (r: R) => r.id, label: 'Uyd m8' }))
      const kok = () => container.querySelector('.dui-table')!
      const satir = () => container.querySelector('.dui-table__row--head') ?? kok()
      rerender(createElement(DataTable<R>, { rows: [{ id: 'A1', ad: 'Uyd kısa', tutar: 12 }], columns: kolon, rowKey: (r: R) => r.id, label: 'Uyd m8' }))
      expect(kok().classList.contains('dui-table--olculu'), 'ölçü yolu koştu').toBe(true)
      expect(kok().classList.contains('dui-table--ortala'), 'ölçülü tablo ortalanıp daralmaz').toBe(false)
      const sonra = izler(satir())
      expect(sonra.length).toBe(3)
      expect(sonra.every((i) => /fr\)?$/.test(i)), `her iz kalan yeri paylaşır: ${sonra.join(' | ')}`).toBe(true)
    } finally {
      HTMLElement.prototype.getBoundingClientRect = asil
      globalThis.ResizeObserver = asilRo
    }
  })
})
/**
 * Tur 55 — vurgu dili (KAPI kuralı): renk YALNIZ yargı taşıyan değerde, renk tek başına anlam taşımaz (işaret/kelime),
 * düz tutar renk almaz, kart kenarlığı/zemini boyanmaz. Kaynak taraması — kanıt (dosya:satır) hata iletisinde.
 * pages/ayarlar başka dalda (Tur 55 kapsam dışı) — taranmaz.
 */
describe('Tur 55 vurgu dili — detektör', () => {
  const EKRAN = ['pages', 'drawer', 'components', 'shell']
  const ayarlarHaric = (p: string) => /[/]pages[/]ayarlar[/]/.test(p)
  /** metin rengini durum rengine boyayan sınıflar (renk = yargı) */
  const RENK_SINIFI = /dui-ton--|dui-text--(uyari|tehlike|iyi)\b|dui-tone-(warning|danger|positive)\b|dui-gtable__dikkat|dui-linked--(uyari|tehlike|iyi)\b/
  /** işaret ya da kelime taşıyan kaynaklar: Lucide ikonu, TonDeger, StatusBadge, ekran okuyucu kelimesi */
  const ISARET = /<Icon\b|<TonDeger\b|<StatusBadge\b|dui-sr/

  it('V1: ekranda durum renk sınıfı işaretsiz kullanılmaz (aynı satır + 3 satır içinde Icon/TonDeger/StatusBadge/dui-sr)', () => {
    const v: string[] = []
    for (const d of EKRAN)
      for (const f of dosyalar(d, /\.tsx$/)) {
        if (ayarlarHaric(f)) continue
        const satirlar = oku(f).split(/\r?\n/)
        satirlar.forEach((s, i) => {
          if (/^\s*(\/\/|\*|\/\*)/.test(s) || !RENK_SINIFI.test(s)) return
          const pencere = satirlar.slice(Math.max(0, i - 1), i + 4).join('\n')
          if (!ISARET.test(pencere)) v.push(`${yol(f)}:${i + 1}: ${s.trim().slice(0, 120)}`)
        })
      }
    expect(v).toEqual([])
  })

  it('V2: ekran kodu `dui-ton--*` sınıfını elle yazmaz — ton yalnız TonDeger/vurguSinifi ile (işaret garantisi)', () => {
    expect(ihlaller(EKRAN, /\.tsx?$/, /dui-ton--/, ayarlarHaric)).toEqual([])
  })

  it('V3: düz tutar renk almaz — başlığı tutar/TL/harcama/toplam olan tablo sütunu ton (TonDeger/durum rengi) taşımaz', () => {
    const PARA = /^(.*\b(Tutar|TL|Harcama|Toplam|Ciro|Bütçe)\b.*)$/
    const TON = /<TonDeger\b|dui-ton--|dui-tone-|dui-text--(uyari|tehlike|iyi)|vurguSinifi\(/
    const v: string[] = []
    for (const d of EKRAN)
      for (const f of dosyalar(d, /\.tsx?$/)) {
        if (ayarlarHaric(f)) continue
        const metin = oku(f)
        const re = /header:\s*(['"`])([^'"`\n]*)\1/g
        let m: RegExpExecArray | null
        while ((m = re.exec(metin))) {
          const baslik = m[2] ?? ''
          if (!PARA.test(baslik)) continue
          const son = metin.indexOf('header:', m.index + 7)
          const parca = metin.slice(m.index, son === -1 ? m.index + 600 : Math.min(son, m.index + 600))
          if (TON.test(parca)) v.push(`${yol(f)}:${metin.slice(0, m.index).split('\n').length}: sütun "${baslik}" ton taşıyor`)
        }
      }
    expect(v).toEqual([])
  })

  it('V4 (ui.css): KPI kartı ve metrik kenarlığı durum rengine boyanmaz — değer rengi + işaret yeter', () => {
    const css = oku(join(SRC, 'ui/ui.css'))
    const bloklar = [...css.matchAll(/([^{}]*(dui-kpicard--(kritik|ton-[a-z]+)|dui-metric--(kotu|dikkat))[^{}]*)\{([^}]*)\}/g)]
    const kotu = bloklar.filter((b) => /(box-shadow|border[a-z-]*|background)\s*:[^;]*--dui-(status-(tehlike|dikkat|iyi)|color-(danger|warning|positive)|metric-tone)/.test(b[5] ?? ''))
    expect(kotu.map((b) => (b[1] ?? '').trim())).toEqual([])
  })

  it('V5 (ui): tonlu değer üreten bileşenler işaret taşır — TonDeger/LinkedValue/KpiCard kaynağında VURGU_ISARET kullanılır', () => {
    for (const ad of ['StatusBadge.tsx', 'Answer.tsx', 'KpiStrip.tsx', 'FindingRow.tsx']) {
      const k = oku(join(SRC, 'ui', ad))
      expect(k, ad).toMatch(/VURGU_ISARET|<TonDeger\b/)
    }
  })
})

describe('M40 detektör — tarayıcıların kendisi (Tur 60, denetim 52b B4 / B6)', () => {
  it('B4: öğe sonu dengeli — `=>` ve öznitelikteki < > öğeyi bitirmez; sayısal yükseklik yakalanır', () => {
    const t = '<DataTable rows={a} rowKey={(r) => r.key} empty={<Bos />} sort={x > 1} height={340} />\n<b>x</b>'
    const son = ogeSonu(t, '<DataTable'.length)
    expect(t.slice(0, son)).toBe('<DataTable rows={a} rowKey={(r) => r.key} empty={<Bos />} sort={x > 1} height={340} />')
    expect(/\b(height|maxHeight)=\{\d/.test(t.slice(0, son))).toBe(true)
    // eski tembel desen `=>`'nin `>`'ında bitiyordu → height görünmüyordu
    const eski = /<(?:DataTable)\b(?:=>|[^<>])*?(?:\/>|>)/.exec(t)?.[0] ?? ''
    expect(/height=/.test(eski)).toBe(false)
  })
  it('B6: className değeri çok satırlı okunur; aynı satırdaki data-testid değer sayılmaz', () => {
    const cok = 'className={[\n  "a",\n  "dui-x veri-yok",\n].join(" ")} data-testid="t"'
    expect(sinifDegeri(cok, 'className='.length)).toContain('veri-yok')
    const ayni = 'className="yg-satir" data-testid="yg-veri-yok"'
    expect(/\b(form-error|veri-yok|error-box)\b/.test(sinifDegeri(ayni, 'className='.length))).toBe(false)
  })
  it('K10_HESAP: hesaplanan yükseklik yakalanır; sayı (K10) ve fill serbest', () => {
    expect(k10Hesaplanan('<FiltreliDataTable rows={r} fit height={(n > 8 ? 8 : n) * 44 + 48} />')).toBe(true)
    expect(k10Hesaplanan('<DataTable rows={r} height={Math.min(320, (r.length + 1) * 44 + 2)} />')).toBe(true)
    expect(k10Hesaplanan('<Skeleton height={height} />')).toBe(true)
    expect(k10Hesaplanan('<DataTable rows={r} height={340} />')).toBe(false) // K10'un işi
    expect(k10Hesaplanan("<DataTable rows={r} height={'fill'} />")).toBe(false)
    expect(k10Hesaplanan('<DataTable rows={r} height="fill" rowHeight={48} />')).toBe(false)
  })
})
