/**
 * Tur 77: firma sütunu gösteren her tablo tesis sütununu da göstermeli. Kaynak taraması; test/ ve api/ taranmaz.
 * Göç etmemiş yüzeyler BEKLEYEN listesinde açıkça durur; liste yalnız küçülür. Bayat satır (firma sütunu kalkmış ya da
 * tesis eklenmiş ama listede duruyor) kırmızıdır.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const HARIC_DIZIN = new Set(['test', 'api'])

function dosyalar(): string[] {
  const out: string[] = []
  const gez = (d: string, ust: boolean) => {
    for (const ad of readdirSync(d)) {
      const p = join(d, ad)
      if (statSync(p).isDirectory()) {
        if (!(ust && HARIC_DIZIN.has(ad))) gez(p, false)
      } else if (/\.tsx?$/.test(ad) && !/\.test\./.test(ad)) out.push(p)
    }
  }
  gez(SRC, true)
  return out
}
const yol = (p: string) => relative(SRC, p).replace(/\\/g, '/')

/** yorum satırlarını ve import satırlarını atar; satır numarası korunur */
function kodSatirlari(metin: string): { no: number; satir: string }[] {
  return metin
    .split(/\r?\n/)
    .map((satir, i) => ({ no: i + 1, satir }))
    .filter(({ satir }) => !/^\s*(\/\/|\*|\/\*|import\b)/.test(satir))
}

const FIRMA = [/key: ['"]firma['"]/g, /<Card title="Firma"/g, /columns:.*\['Firma'/g]
/** generic çağrı var (`tesisKolonu<Satir>(...)`); düz desen onu kaçırır */
const TESIS = [/tesisKolonu(?:<[^>]*>)?\(/g, /tesisKirilimKolonu(?:<[^()]*>)?\(/g, /<TesisKirilimHucresi/g, /key: ['"]tesis['"]/g]
/** SuzgecCubugu firma sütunu çizmez, süzgeç satırı; tabloFiltreBag tesisKolonu'nun tanımı */
const FIRMA_HARIC = new Set(['shell/SuzgecCubugu.tsx'])
const TESIS_HARIC = new Set(['pages/satinalma/tabloFiltreBag.tsx'])

function say(satirlar: { no: number; satir: string }[], desenler: RegExp[]): number {
  let n = 0
  for (const { satir } of satirlar) for (const d of desenler) n += (satir.match(d) ?? []).length
  return n
}

/** Dosya başına eksik tesis sütunu: firma sayısı − tesis sayısı. Firma sayısı 0 olan dosya tabloya alınmaz. */
export function eksikTablosu(kaynaklar: Record<string, string>): Record<string, number> {
  const out: Record<string, number> = {}
  for (const [ad, metin] of Object.entries(kaynaklar)) {
    const satirlar = kodSatirlari(metin)
    const firma = FIRMA_HARIC.has(ad) ? 0 : say(satirlar, FIRMA)
    if (firma === 0) continue
    const tesis = TESIS_HARIC.has(ad) ? 0 : say(satirlar, TESIS)
    out[ad] = firma - tesis
  }
  return out
}

/** Beklenenle farklar; boş liste = yeşil. */
export function farklar(eksik: Record<string, number>, bekleyen: Record<string, number>): string[] {
  const out: string[] = []
  for (const [ad, n] of Object.entries(eksik)) {
    // Listedeki dosya tam tutar (bayat sayı yakalanır); liste dışında fazla tesis yüzeyi ihlal değil, eksik tesis ihlal.
    const b = bekleyen[ad]
    if (b === undefined ? n > 0 : n !== b) out.push(`${ad}: firma-tesis=${n}, beklenen ${b ?? 0}`)
  }
  for (const ad of Object.keys(bekleyen)) {
    if (!(ad in eksik)) out.push(`${ad}: firma sütunu yok, BEKLEYEN satırı bayat`)
  }
  return out
}

const BEKLEYEN: Record<string, number> = {
  // Açık istisna: CARI_COLS; cari dökümünde tesis yok (suppliers.py `cari_satirlari`: tesis_id/tesis boş).
  'drawer/TedarikciSekmeleri.tsx': 1,
  // Açık istisna: yükleme yeni kayıtları; yanıtta tesis alanı yok (import_.py yukleme_yenileri: kimlik, no, tarih, firma, tedarikçi).
  'pages/iceriAktar/YuklemeGecmisi.tsx': 1,
  // Açık istisna: akış haritası başlığı, sütun değil; kırılım bağ ipucunda (buildFlow `note`, tesis-sutun3.test.tsx).
  'pages/ozet/ParaninYolu.tsx': 1,
  // Açık istisna: klasik yedek tablo; tesis katalog yolundan gelir, DOM testi tesis-suzgec.test.tsx'te.
  'pages/SiparislerPage.tsx': 1,
}

describe('tesis sütunu detektörü', () => {
  const kaynaklar = Object.fromEntries(dosyalar().map((p) => [yol(p), readFileSync(p, 'utf8')]))

  it('kaynak taraması gerçekten dosya görüyor; test/ ve api/ taranmıyor', () => {
    const adlar = Object.keys(kaynaklar)
    expect(adlar).toContain('pages/satinalma/gecikmisKalem.tsx')
    expect(adlar.filter((a) => a.startsWith('test/') || a.startsWith('api/'))).toEqual([])
  })

  it('firma sütunu gösteren her tablo tesis sütununu da gösterir (BEKLEYEN dışında)', () => {
    expect(farklar(eksikTablosu(kaynaklar), BEKLEYEN)).toEqual([])
  })

  it('gecikmisKalem firma ve tesis sütununu birlikte taşır', () => {
    expect(eksikTablosu(kaynaklar)['pages/satinalma/gecikmisKalem.tsx']).toBe(0)
  })

  it('kural: yeni firma sütunu, bayat satır, generic çağrı, yorum ve import ayırt edilir', () => {
    const firma = "const c = [{ key: 'firma' }]"
    expect(farklar(eksikTablosu({ 'a.tsx': firma }), {})).toEqual(['a.tsx: firma-tesis=1, beklenen 0'])
    expect(farklar(eksikTablosu({}), { 'a.tsx': 1 })).toEqual(['a.tsx: firma sütunu yok, BEKLEYEN satırı bayat'])
    expect(eksikTablosu({ 'a.tsx': `${firma}\nconst t = tesisKolonu<Satir>((s) => s.tesis)` })).toEqual({ 'a.tsx': 0 })
    expect(eksikTablosu({ 'a.tsx': `${firma}\nconst t = { key: "tesis" }` })).toEqual({ 'a.tsx': 0 })
    expect(eksikTablosu({ 'a.tsx': `// ${firma}` })).toEqual({})
    expect(eksikTablosu({ 'a.tsx': `${firma}\nimport { tesisKolonu } from './b'` })).toEqual({ 'a.tsx': 1 })
    expect(eksikTablosu({ 'a.tsx': `<Card title="Firma">` })).toEqual({ 'a.tsx': 1 })
    expect(eksikTablosu({ 'a.tsx': `columns: ['Firma', 'Tutar']` })).toEqual({ 'a.tsx': 1 })
    expect(eksikTablosu({ 'shell/SuzgecCubugu.tsx': firma })).toEqual({})
    // liste dışında fazla tesis (UyumPage: düz sütun + kırılımlar) yeşil; listedeki dosyada sayı tam tutmalı
    expect(farklar({ 'a.tsx': -2 }, {})).toEqual([])
    expect(farklar({ 'a.tsx': -2 }, { 'a.tsx': 1 })).toEqual(['a.tsx: firma-tesis=-2, beklenen 1'])
    // firma 0, tesis 1 (TekliflerPage): denetlenmez, BEKLEYEN'de de değilse sorun yok
    expect(farklar(eksikTablosu({ 'a.tsx': 'const t = tesisKolonu((s) => s.tesis)' }), {})).toEqual([])
  })
})
