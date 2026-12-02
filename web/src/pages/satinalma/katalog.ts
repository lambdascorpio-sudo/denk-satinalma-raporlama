/**
 * Analiz kataloğu (`/api/capabilities/katalog`, Tur 5 E2b) — Geniş analizler ve Veri yol haritası ORTAK okuyucusu.
 * Sütun durumu, öncelik ve olgunluk SUNUCUDA hesaplanır (app/services/capabilities.py katalog + analiz_katalogu.json);
 * burada yalnız okunur. ERP alan adları örnektir; `ornekler` uydurma gösterim verisidir ("örnek" damgasıyla çizilir).
 */
import { arr, num, obj, str } from './kapsam'

export type SutunDurum = 'var' | 'kismi' | 'yok' | 'kapsam_disi'   // kapsam_disi: sütun kuralı gizliyor, yok DEĞİL
export interface KatalogSutun {
  key: string
  label: string
  adim: string
  zorluk: number | null
  durum: SutunDurum
  pct: number | null
  olcu: string | null
  ozet: string | null
  erp: { logo: string | null; mikro: string | null; canias: string | null }
  analiz: number
  analizler: string[]
  ekranlar: string[]
  ekran: number
  oncelik: number | null
  oncelikli: boolean
  /** sütun kuralı nedeni (yalnız durum kapsam_disi iken) */
  kapsamNeden: string | null
}
export interface KatalogAdim {
  key: string
  no: number
  baslik: string
  ozet: string
  durum: 'tamam' | 'siradaki' | 'bekliyor'
  eksik: number
}
export interface OrnekSatir {
  etiket: string
  yuzde: number | null
  tutarMn: number | null
}
export interface OrnekKova {
  etiket: string
  deger: number
  ton: 'iyi' | 'kotu' | 'uyari' | 'notr'
}
export interface KatalogOrnek {
  key: string
  sutun: string
  baslik: string
  alt: string | null
  tur: 'cubuk' | 'histogram'
  birim: string | null
  satirlar: OrnekSatir[]
  kovalar: OrnekKova[]
  not: string | null
}
export interface Katalog {
  adimlar: KatalogAdim[]
  sutunlar: KatalogSutun[]
  eksik: KatalogSutun[]
  /** sütun kuralı yüzünden görünmeyen sütunlar — eksik DEĞİL, eklemekle açılmaz (Tur 5 entegre D1) */
  kapsamDisi: KatalogSutun[]
  /** kapsamDisi: veri yetkisi dışındaki analiz sayısı (anahtar yalnız kural altında; yoksa 0) */
  ozet: { toplam: number; acik: number; kismi: number; kilitli: number; kapsamDisi: number; olgunluk: number | null; eksikSutun: number; acilacak: number; sonraki: string | null
    /** T12D: hesabı bu sürümde yazılmamış kilitli analiz (katalog 'hesap_yok') — sütun eklemek açmaz, `acilacak`a girmez */
    hesapYok: number }
  ornekler: KatalogOrnek[]
  erpNotu: string | null
}

const durum = (v: unknown): SutunDurum => (v === 'var' || v === 'kismi' || v === 'kapsam_disi' ? v : 'yok')
const adimDurum = (v: unknown): KatalogAdim['durum'] => (v === 'tamam' || v === 'siradaki' ? v : 'bekliyor')
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [])
const KOVA_TON: Record<string, OrnekKova['ton']> = { iyi: 'iyi', kotu: 'kotu', dikkat: 'uyari', bilgi: 'notr' }

export function parseKatalog(raw: unknown): Katalog | null {
  const o = obj(raw)
  if (!o) return null
  const oz = obj(o.ozet) ?? {}
  const sutunlar: KatalogSutun[] = arr(o.sutunlar).map((c) => {
    const e = obj(c.erp) ?? {}
    return {
      key: str(c.key) ?? '',
      label: str(c.label) ?? '',
      adim: str(c.adim) ?? '',
      zorluk: num(c.zorluk),
      durum: durum(c.durum),
      pct: num(c.pct),
      olcu: str(c.olcu),
      ozet: str(c.ozet),
      erp: { logo: str(e.logo), mikro: str(e.mikro), canias: str(e.canias) },
      analiz: num(c.analiz) ?? 0,
      analizler: strs(c.analizler),
      ekranlar: strs(c.ekranlar),
      ekran: num(c.ekran) ?? 0,
      oncelik: num(c.oncelik),
      oncelikli: c.oncelikli === true,
      kapsamNeden: c.durum === 'kapsam_disi' ? str(obj(c.kapsam_disi)?.neden) : null,
    }
  })
  const eksik = sutunlar.filter((c) => c.oncelik !== null).sort((a, b) => (a.oncelik ?? 0) - (b.oncelik ?? 0))
  return {
    adimlar: arr(o.adimlar).map((a) => ({
      key: str(a.key) ?? '',
      no: num(a.no) ?? 0,
      baslik: str(a.baslik) ?? '',
      ozet: str(a.ozet) ?? '',
      durum: adimDurum(a.durum),
      eksik: num(a.eksik_sutun) ?? 0,
    })),
    sutunlar,
    eksik,
    kapsamDisi: sutunlar.filter((c) => c.durum === 'kapsam_disi'),
    ozet: {
      toplam: num(oz.toplam) ?? 0,
      acik: num(oz.acik) ?? 0,
      kismi: num(oz.kismi) ?? 0,
      kilitli: num(oz.kilitli) ?? 0,
      kapsamDisi: num(oz.kapsam_disi) ?? 0,
      olgunluk: num(oz.olgunluk_pct),
      eksikSutun: num(oz.eksik_sutun) ?? 0,
      acilacak: num(oz.acilacak_analiz) ?? 0,
      hesapYok: num(oz.hesap_yok) ?? 0,
      sonraki: str(oz.sonraki),
    },
    ornekler: arr(o.ornekler).map((x) => ({
      key: str(x.key) ?? '',
      sutun: str(x.sutun) ?? '',
      baslik: str(x.baslik) ?? '',
      alt: str(x.alt),
      tur: x.tur === 'histogram' ? 'histogram' : 'cubuk',
      birim: str(x.birim),
      satirlar: arr(x.satirlar).map((s) => ({ etiket: str(s.etiket) ?? '', yuzde: num(s.yuzde), tutarMn: num(s.tutar_mn) })),
      kovalar: arr(x.kovalar).map((k) => ({ etiket: str(k.etiket) ?? '', deger: num(k.deger) ?? 0, ton: KOVA_TON[str(k.ton) ?? ''] ?? 'notr' })),
      not: str(x.not),
    })),
    erpNotu: str(obj(o.basis)?.erp_alan_adlari),
  }
}

export type Siralama = 'deger' | 'ekran' | 'zorluk'
/** Geniş analizler sekmeleri: değer = açtığı analiz sayısı (sunucu önceliği) · ekran = etkilediği ekran · zorluk = kolaydan zora. */
export function siralaEksik(xs: readonly KatalogSutun[], s: Siralama): KatalogSutun[] {
  const out = [...xs]
  if (s === 'ekran') out.sort((a, b) => b.ekran - a.ekran || b.analiz - a.analiz || a.label.localeCompare(b.label, 'tr'))
  else if (s === 'zorluk') out.sort((a, b) => (a.zorluk ?? 9) - (b.zorluk ?? 9) || b.analiz - a.analiz || a.label.localeCompare(b.label, 'tr'))
  else out.sort((a, b) => (a.oncelik ?? 99) - (b.oncelik ?? 99))
  return out
}

export const ZORLUK_METNI: Record<number, string> = { 1: 'tek sütun', 2: 'yeni döküm / tablo', 3: 'geçmiş veri' }
