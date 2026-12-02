/**
 * Analizler › Nakliye ve ticari şartlar — `/api/analytics/nakliye` yanıtının görünüm modeli (Mesaj 29, m29b).
 * Tarayıcı hesap yapmaz: her sayı sunucudan; eksik = null ("veri yok"), 0 değil. Olası bağ toplama girmez (KAPI kararı 1).
 */
import { num, str } from './veri'
import { YUKLEME_TIPI_ADI } from '../../drawer/teklifKarsilastirmaVeri'

function rec(v: unknown): Record<string, unknown> | null {
  return v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
}
function arr(v: unknown): unknown[] {
  return Array.isArray(v) ? v : []
}

/** Tur 77: tesis kırılımı kovası; ölçüler firma satırıyla aynı birimde. Kapı kapalıyken sunucu boş liste döner. */
export interface NakliyeTesisKovasi {
  tesis: unknown
  nakliye: number | null
  mal: number | null
  nakliyeKalem: number
  malKalem: number
}

export interface NakliyeSatir {
  key: string
  id: number | null
  ad: string
  /** tedarikçinin TÜM nakliye kalemleri (kesin + olası + bağlanamayan) */
  nakliye: number | null
  /** yalnız kesin bağlı nakliye — malın yüzdesinin payı */
  nakliyeKesin: number | null
  nakliyeOlasi: number | null
  nakliyeBaglanamayan: number | null
  mal: number | null
  /** malın yüzdesi = kesin nakliye / mal (sunucu, MALIN_YUZDESI_KURALI) */
  oran: number | null
  nakliyeKalem: number
  kesin: number
  olasi: number
  baglanamayan: number
  teklif: Record<string, number> | null
  /** Tur 77: kapı kapalıyken boş */
  tesisKirilimi: NakliyeTesisKovasi[]
}

export interface BagSinifi {
  siparis: number
  nakliye: number | null
  kurYok: number
}

/** Malın yüzdesi — TEK tanım (başlık, şerit, tablo Toplam satırı): kesin nakliye / ayrı nakliye ödediğimiz tedarikçilerin
 * malı. Toplam = satırların toplamı (sunucu). `diger`: listede gösterilmeyen tedarikçilerin aynı alanları. */
export interface MalinYuzdesi {
  tedarikci: number
  nakliye: number | null
  mal: number | null
  oran: number | null
  olasi: number | null
  baglanamayan: number | null
  kural: string | null
}

export interface NakliyeAnalizi {
  kuralTanimli: boolean
  neden: string | null
  veriYok: boolean
  kural: string | null
  baglantiKurali: string | null
  pencereGun: number | null
  toplam: {
    nakliye: number | null
    mal: number | null
    harcamaPayi: number | null
    nakliyeli: number
    karma: number
    yalniz: number
    kurYok: number
  } | null
  baglanti: { kesin: BagSinifi; olasi: BagSinifi; baglanamayan: BagSinifi } | null
  malinYuzdesi: MalinYuzdesi | null
  diger: MalinYuzdesi | null
  ayriOdenen: {
    nakliyeli: { tedarikci: number; mal: number | null; pay: number | null }
    nakliyesiz: { tedarikci: number; mal: number | null; pay: number | null }
    kural: string | null
  } | null
  tedarikci: NakliyeSatir[]
  tedarikciSayisi: number
  nakliyesiz: NakliyeSatir[]
  nakliyesizSayisi: number
  firma: NakliyeSatir[]
  kategori: NakliyeSatir[]
  egilim: { ay: string; nakliye: number | null }[]
  teklif: { teklif: number | null; bilinen: number | null; veriYok: boolean; kapsamDisi: boolean; kural: string | null; dagilim: { tip: string; etiket: string; teklif: number; pay: number | null }[] } | null
  /** Siparişlerde yükleme tipi (sipariş düzeyi değer sunucuda; tarayıcı hesap yapmaz) */
  siparis: SiparisYukleme | null
  basis: { kalem: number | null; siparis: number | null; tedarikci: number | null; kurYok: number | null }
}

export interface SiparisYukleme {
  siparis: number | null
  bilinen: number | null
  veriYok: boolean
  neden: string | null
  kural: string | null
  dagilim: { tip: string; etiket: string; siparis: number; tutar: number | null; kurYok: number; pay: number | null }[]
}

function siparisYukleme(v: unknown): SiparisYukleme | null {
  const y = rec(v)
  if (!y) return null
  return {
    siparis: num(y.siparis),
    bilinen: num(y.bilinen),
    veriYok: y.veri_yok === true,
    neden: str(y.neden),
    kural: str(y.kural),
    dagilim: arr(y.dagilim).map((x) => {
      const d = rec(x) ?? {}
      return { tip: str(d.yukleme_tipi) ?? '', etiket: str(d.kime_ait) ?? '', siparis: num(d.siparis) ?? 0, tutar: num(d.tutar_try), kurYok: num(d.kur_yok) ?? 0, pay: num(d.pay_pct) }
    }),
  }
}

function satir(v: unknown, i: number, ad: (r: Record<string, unknown>) => string | null, id: (r: Record<string, unknown>) => number | null): NakliyeSatir {
  const r = rec(v) ?? {}
  const t = rec(r.teklif_yukleme)
  const teklif: Record<string, number> | null = t ? Object.fromEntries(Object.entries(t).map(([k, x]) => [k, num(x) ?? 0])) : null
  return {
    key: `${id(r) ?? ad(r) ?? 'x'}-${i}`,
    id: id(r),
    ad: ad(r) ?? '—',
    nakliye: num(r.nakliye_try),
    nakliyeKesin: num(r.nakliye_kesin_try),
    nakliyeOlasi: num(r.nakliye_olasi_try),
    nakliyeBaglanamayan: num(r.nakliye_baglanamayan_try),
    mal: num(r.mal_try),
    oran: num(r.oran_pct),
    nakliyeKalem: num(r.nakliye_kalem) ?? 0,
    kesin: num(r.siparis_kesin) ?? 0,
    olasi: num(r.siparis_olasi) ?? 0,
    baglanamayan: num(r.siparis_baglanamayan) ?? 0,
    teklif,
    tesisKirilimi: arr(r.tesis_kirilimi).flatMap((x) => {
      const k = rec(x)
      return k ? [{ tesis: k.tesis, nakliye: num(k.nakliye_try), mal: num(k.mal_try), nakliyeKalem: num(k.nakliye_kalem) ?? 0, malKalem: num(k.mal_kalem) ?? 0 }] : []
    }),
  }
}

function malinYuzdesi(v: unknown): MalinYuzdesi | null {
  const r = rec(v)
  if (!r) return null
  return {
    tedarikci: num(r.tedarikci) ?? 0,
    nakliye: num(r.nakliye_try),
    mal: num(r.mal_try),
    oran: num(r.oran_pct),
    olasi: num(r.olasi_try),
    baglanamayan: num(r.baglanamayan_try),
    kural: str(r.kural),
  }
}

function bag(v: unknown): BagSinifi {
  const r = rec(v) ?? {}
  return { siparis: num(r.siparis) ?? 0, nakliye: num(r.nakliye_try), kurYok: num(r.kur_yok) ?? 0 }
}

export function parseNakliyeAnalizi(raw: unknown): NakliyeAnalizi | null {
  const r = rec(raw)
  if (!r) return null
  const t = rec(r.toplam)
  const b = rec(r.baglanti)
  const ao = rec(r.ayri_odenen)
  const ns = rec(r.ayri_nakliyesiz_tedarikci)
  const ty = rec(r.teklif_yukleme)
  const bs = rec(r.basis) ?? {}
  const tedAd = (x: Record<string, unknown>) => str(x.tedarikci)
  const tedId = (x: Record<string, unknown>) => num(x.supplier_id)
  const grup = (x: unknown) => {
    const g = rec(x) ?? {}
    return { tedarikci: num(g.tedarikci) ?? 0, mal: num(g.mal_try), pay: num(g.pay_pct) }
  }
  return {
    kuralTanimli: r.kural_tanimli === true,
    neden: str(r.neden),
    veriYok: r.veri_yok === true,
    kural: str(r.kural),
    baglantiKurali: str(r.baglanti_kurali),
    pencereGun: num(r.pencere_gun),
    toplam: t
      ? {
          nakliye: num(t.nakliye_try),
          mal: num(t.mal_try),
          harcamaPayi: num(t.harcama_payi_pct),
          nakliyeli: num(t.siparis_nakliyeli) ?? 0,
          karma: num(t.siparis_karma) ?? 0,
          yalniz: num(t.siparis_yalniz_nakliye) ?? 0,
          kurYok: num(t.kur_yok) ?? 0,
        }
      : null,
    baglanti: b
      ? {
          kesin: bag(b.kesin),
          olasi: bag(b.olasi),
          baglanamayan: bag(b.baglanamayan),
        }
      : null,
    malinYuzdesi: malinYuzdesi(r.malin_yuzdesi),
    diger: malinYuzdesi(r.tedarikci_diger),
    ayriOdenen: ao ? { nakliyeli: grup(ao.nakliyeli), nakliyesiz: grup(ao.nakliyesiz), kural: str(ao.kural) } : null,
    tedarikci: arr(r.tedarikci).map((x, i) => satir(x, i, tedAd, tedId)),
    tedarikciSayisi: num(r.tedarikci_sayisi) ?? 0,
    nakliyesiz: arr(ns?.ilk).map((x, i) => satir(x, i, tedAd, tedId)),
    nakliyesizSayisi: num(ns?.sayi) ?? 0,
    firma: arr(r.firma).map((x, i) => satir(x, i, (y) => str(y.firma), (y) => num(y.company_id))),
    kategori: arr(r.kategori).map((x, i) => satir(x, i, (y) => str(y.kategori), () => null)),
    egilim: arr(r.egilim).map((x) => {
      const y = rec(x) ?? {}
      return { ay: str(y.ay) ?? '', nakliye: num(y.nakliye_try) }
    }),
    teklif: ty
      ? {
          teklif: num(ty.teklif),
          bilinen: num(ty.bilinen),
          veriYok: ty.veri_yok === true,
          kapsamDisi: rec(ty.kapsam_disi) !== null,
          kural: str(ty.kural),
          dagilim: arr(ty.dagilim).map((x) => {
            const y = rec(x) ?? {}
            return { tip: str(y.yukleme_tipi) ?? '', etiket: str(y.etiket) ?? '', teklif: num(y.teklif) ?? 0, pay: num(y.pay_pct) }
          }),
        }
      : null,
    siparis: siparisYukleme(r.siparis_yukleme),
    basis: { kalem: num(bs.kalem), siparis: num(bs.siparis), tedarikci: num(bs.tedarikci), kurYok: num(bs.kur_yok) },
  }
}

/** Yükleme tipi kodu → "kime ait" etiketi (TEK sözlük: YUKLEME_TIPI_ADI) + bilinmiyor. */
export const YUKLEME_ADI: Record<string, string> = { ...YUKLEME_TIPI_ADI, bilinmiyor: 'bilinmiyor' }

/** Teklif sayımı → "Nakliye Dahil · 7 / 7" (sütun başlığı "Teklifte") (en sık bilinen tip / bilinen teklif); bilinen yoksa null. */
export function teklifOzeti(t: Record<string, number> | null): string | null {
  if (!t) return null
  const bilinen = Object.entries(t).filter(([k]) => k !== 'bilinmiyor')
  const toplam = bilinen.reduce((a, [, v]) => a + v, 0)
  if (!toplam) return null
  const ilk = bilinen.sort((a, b) => b[1] - a[1])[0]
  if (!ilk) return null
  const [tip, n] = ilk
  return `${YUKLEME_ADI[tip] ?? tip} · ${n} / ${toplam}`
}

/** Önceki yıla göre % değişim; iki taraftan biri yoksa null. */
export function degisimPct(simdi: number | null, once: number | null): number | null {
  if (simdi === null || once === null || once === 0) return null
  return ((simdi - once) / once) * 100
}
