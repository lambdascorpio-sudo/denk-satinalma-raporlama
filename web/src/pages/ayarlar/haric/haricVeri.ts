/**
 * Tur 63-I (Mesaj 41 G + H) — kalıcı hariç tutma kuralının istemci verisi. Kaynak sözleşme: iç kayıt
 * §3 + EK-F2 (uçlar /api/ayarlar/haric-tutma*, analiz yanıtında `basis.kalici_kural`, ürün çekmecesinde `kalici_kural`).
 * Sunucu yanıtları şemada tipsiz (dict) — burada savunmalı okunur: eksik sayı null ("veri yok"), asla 0 uydurulmaz.
 */
import { arr, num, obj, str } from '../../satinalma/kapsam'
import { ACIKLAMA_SINIR, NEDENLER_VARSAYILAN, olcumOku, type HaricOlcum } from '../../raporlar/haric'

export type KuralDuzeyi = 'urun' | 'kalem'
export type KuralNedeni = 'yillik_anlasma' | 'depozitolu_iade' | 'ek_maliyet' | 'diger'

/** Sunucu `haric_tutma.NEDENLER` ile aynı sıra/ad — TEK KAYNAK rapor tarafı `NEDENLER_VARSAYILAN` (EK-H2); liste yanıtı
 *  `nedenler` verirse o kullanılır. */
export const NEDENLER: { value: KuralNedeni; label: string }[] = NEDENLER_VARSAYILAN.map((n) => ({ value: n.anahtar, label: n.ad }))

/** Sunucu `ACIKLAMA_EN_AZ` / `ACIKLAMA_EN_COK` (CHECK + doğrulama) — tek kaynak `ACIKLAMA_SINIR`. */
export const ACIKLAMA_EN_AZ = ACIKLAMA_SINIR[0]
export const ACIKLAMA_EN_COK = ACIKLAMA_SINIR[1]

export const HARIC_LISTE = '/api/ayarlar/haric-tutma' as const
/** Tur 65-B: Ekle önizlemesi (yazmaz) — kural kaydedilmeden önce → sonra */
export const HARIC_ONIZLEME = '/api/ayarlar/haric-tutma/onizleme' as const

/** Ekle önizlemesi: fiyat / tasarruf hesabına giren kalemler önce → sonra + fark (önce − sonra). Eksik sayı null. */
export interface KuralOnizleme {
  once: HaricOlcum | null
  sonra: HaricOlcum | null
  farkKalem: number | null
  farkSiparis: number | null
  farkTutar: number | null
  zatenKural: boolean
  kapsam: string | null
}

export function kuralOnizlemeOku(v: unknown): KuralOnizleme | null {
  const o = obj(v)
  if (!o) return null
  const f = obj(o.fark) ?? {}
  return {
    once: olcumOku(o.once),
    sonra: olcumOku(o.sonra),
    farkKalem: num(f.kalem),
    farkSiparis: num(f.siparis),
    farkTutar: num(f.tutar),
    zatenKural: o.zaten_kural === true,
    kapsam: str(o.kapsam),
  }
}

/** Kural özeti (kapsam satırı açılır listesi, ürün çekmecesi notu, Ayarlar listesi ortak alanları). */
export interface KuralOzeti {
  id: number
  ne: string | null
  kod: string | null
  duzey: KuralDuzeyi
  duzeyAdi: string
  neden: string | null
  nedenAdi: string | null
  aciklama: string | null
  kim: string | null
  neZaman: string | null
  firmaId: number | null
  /** yalnız kapsam bloğunda: bu süzgeçte kuralın çıkardığı kalem */
  cikarilanKalem: number | null
}

export interface KayitsizUyari {
  adet: number
  metin: string
}

/** Analiz yanıtının `basis.kalici_kural` bloğu (Fiyat analizi, Tasarruf fırsatı). */
export interface KaliciKural {
  kuralSayisi: number
  urun: number
  kalem: number
  cikarilanKalem: number | null
  kalanKalem: number | null
  metin: string | null
  kaynakMetni: string | null
  kurallar: KuralOzeti[]
  kural: string | null
  uyari: KayitsizUyari | null
  /** EK-H4 (F4 Teklifler): KPI şeridi ile liste/Excel farkı ("KPI şeridi kural gereği hariç N teklif grubunu saymaz…") */
  listeFarki: string | null
}

export interface AyarKurali extends KuralOzeti {
  durum: 'etkin' | 'geri_alindi'
  geriAlan: string | null
  geriAlma: string | null
  etki: { kalem: number | null; siparis: number | null; tutar: number | null }
  hedefDurumu: 'eslesiyor' | 'kayit_degisti' | 'kayit_yok' | null
}

export interface HaricListesi {
  kurallar: AyarKurali[]
  etkin: number
  geriAlinan: number
  nedenler: { value: string; label: string }[]
  etkiAlani: string | null
}

export interface KuralErisimi {
  rapor: number | null
  analiz: number | null
  analizler: string[]
  cozulemeyen: number
  etki: { kalem: number | null; siparis: number | null; tutar: number | null }
  metin: string | null
}

function ozetOku(o: Record<string, unknown>): KuralOzeti | null {
  const id = num(o.id)
  const duzey = o.duzey === 'urun' || o.duzey === 'kalem' ? o.duzey : null
  if (id === null || duzey === null) return null
  return {
    id,
    ne: str(o.ne),
    kod: str(o.kod),
    duzey,
    duzeyAdi: str(o.duzey_adi) ?? (duzey === 'urun' ? 'ürün' : 'kalem'),
    neden: str(o.neden),
    nedenAdi: str(o.neden_adi),
    aciklama: str(o.aciklama),
    kim: str(o.kim),
    neZaman: str(o.ne_zaman),
    firmaId: num(o.firma_id),
    cikarilanKalem: num(o.cikarilan_kalem),
  }
}

function uyariOku(v: unknown): KayitsizUyari | null {
  const u = obj(v)
  const adet = num(u?.adet)
  if (!u || !adet) return null
  return { adet, metin: str(u.metin) ?? `${adet} kural kaydı bulunamadı` }
}

/** `basis` → kalıcı kural bloğu; alan yoksa (kural yok) null — ekran birebir eski. */
export function kaliciKuralOku(basis: unknown): KaliciKural | null {
  const k = obj(obj(basis)?.kalici_kural)
  if (!k) return null
  return {
    kuralSayisi: num(k.kural_sayisi) ?? 0,
    urun: num(k.urun) ?? 0,
    kalem: num(k.kalem) ?? 0,
    cikarilanKalem: num(k.cikarilan_kalem),
    kalanKalem: num(k.kalan_kalem),
    metin: str(k.metin),
    kaynakMetni: str(k.kaynak_metni),
    kurallar: arr(k.kurallar)
      .map(ozetOku)
      .filter((x): x is KuralOzeti => x !== null),
    kural: str(k.kural),
    uyari: uyariOku(k.uyari),
    listeFarki: str(k.liste_farki),
  }
}

/** EK-H4: Bulgular yanıtının `basis.kalici_kural`ı (biçimi analizlerden farklı): gizlenen bulgu + bulgu kuralı başına
 * hesaba girmeyen kalem. Alan yoksa (kural etkisi yok) null — ekran birebir eski. */
export interface BulguKurali {
  gizlenen: number
  metin: string | null
  kurallar: { kural: string; kalem: number | null }[]
  kural: string | null
}

export function bulguKuraliOku(basis: unknown): BulguKurali | null {
  const k = obj(obj(basis)?.kalici_kural)
  if (!k) return null
  return {
    gizlenen: num(k.gizlenen) ?? 0,
    metin: str(k.metin),
    kurallar: Object.entries(obj(k.kurallar) ?? {}).map(([kural, n]) => ({ kural, kalem: num(n) })),
    kural: str(k.kural),
  }
}

/** Ürün çekmecesi (`/api/products/{id}/fiyat-gecmisi` → `kalici_kural`); yoksa null. */
export interface UrunKuralNotu {
  metin: string
  urun: KuralOzeti[]
  kalem: KuralOzeti[]
}

export function urunKuralNotuOku(raw: unknown): UrunKuralNotu | null {
  const k = obj(obj(raw)?.kalici_kural)
  if (!k) return null
  const urun = arr(k.urun)
    .map(ozetOku)
    .filter((x): x is KuralOzeti => x !== null)
  const kalem = arr(k.kalem)
    .map(ozetOku)
    .filter((x): x is KuralOzeti => x !== null)
  if (!urun.length && !kalem.length) return null
  return { metin: str(k.metin) ?? 'Fiyat ve tasarruf hesaplarından kural gereği hariç', urun, kalem }
}

const etkiOku = (v: unknown) => {
  const e = obj(v)
  return { kalem: num(e?.kalem), siparis: num(e?.siparis), tutar: num(e?.tutar) }
}

export function haricListesiOku(raw: unknown): HaricListesi {
  const o = obj(raw) ?? {}
  const kurallar = arr(o.kurallar)
    .map((r): AyarKurali | null => {
      const z = ozetOku(r)
      if (!z) return null
      const hd = r.hedef_durumu
      return {
        ...z,
        durum: r.durum === 'geri_alindi' ? 'geri_alindi' : 'etkin',
        geriAlan: str(r.geri_alan),
        geriAlma: str(r.geri_alma),
        etki: etkiOku(r.etki),
        hedefDurumu: hd === 'eslesiyor' || hd === 'kayit_degisti' || hd === 'kayit_yok' ? hd : null,
      }
    })
    .filter((x): x is AyarKurali => x !== null)
  const nd = obj(o.nedenler)
  const nedenler = nd ? Object.entries(nd).map(([value, label]) => ({ value, label: String(label) })) : NEDENLER
  return {
    kurallar,
    etkin: num(o.etkin) ?? kurallar.filter((k) => k.durum === 'etkin').length,
    geriAlinan: num(o.geri_alinan) ?? kurallar.filter((k) => k.durum === 'geri_alindi').length,
    nedenler,
    etkiAlani: str(o.etki_alani),
  }
}

export function erisimOku(raw: unknown): KuralErisimi {
  const o = obj(raw) ?? {}
  const analizler = Array.isArray(o.analizler) ? o.analizler.filter((x): x is string => typeof x === 'string') : []
  return {
    rapor: num(o.rapor),
    analiz: num(o.analiz),
    analizler,
    cozulemeyen: num(o.cozulemeyen_rapor) ?? 0,
    etki: etkiOku(o.etki),
    metin: str(o.metin),
  }
}

/** "2026-10-02 09:14:00" → "02.10.2026" (yerel saat; sunucu yerel yazar). Okunamazsa metnin kendisi. */
export function kuralTarihi(s: string | null): string | null {
  if (!s) return null
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s)
  return m ? `${m[3]}.${m[2]}.${m[1]}` : s
}

/** Hedefi bulunamayan kuralın tek sözcüklük durumu (liste + kapsam uyarısı). */
export function hedefDurumuMetni(d: AyarKurali['hedefDurumu']): string | null {
  return d === 'kayit_yok' ? 'kaydı bulunamadı' : d === 'kayit_degisti' ? 'kaydın kodu değişti' : null
}
