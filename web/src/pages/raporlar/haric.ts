/**
 * Tur 63-H (Mesaj 41) — rapordan satır çıkarma: sunucu `haric` bloğu, `haric_yetki` ve `cikarilanlar` listesinin
 * okunuşu + ekran kuralları (saf işlevler; bileşen RaporCikarma.tsx). Sözleşme: iç kayıt §3.
 * PANO YALAN SÖYLEMEZ: değer yoksa null ("veri yok"), 0 değil; tüm satırlar çıkınca toplamlar null gelir.
 */
import { arr, bool, num, obj, str, type Obj } from '../satinalma/kapsam'
import { fmtInt } from '../../ui'
import type { ChangeTotal } from '../../ui'
import { basligi, fmtOlcu, sonucOku, type Satir, type Sonuc } from './veri'
import { ayarYolu } from '../ayarlar/yonlendirme'

export type HaricDuzey = 'urun' | 'kalem' | 'tedarikci' | 'siparis'
const DUZEYLER: readonly HaricDuzey[] = ['urun', 'kalem', 'tedarikci', 'siparis']
const duzeyOku = (v: unknown): HaricDuzey | null => (DUZEYLER.includes(v as HaricDuzey) ? (v as HaricDuzey) : null)

export const DUZEY_ETIKETI: Record<HaricDuzey, string> = { urun: 'ürün', kalem: 'kalem', tedarikci: 'tedarikçi', siparis: 'sipariş' }

/** Sunucu yanıtı gelmeden (ya da eski yanıtta) kullanılan sabitler — sunucu HT.NEDENLER / ACIKLAMA_EN_AZ/EN_COK ile aynı */
export const NEDENLER_VARSAYILAN = [
  { anahtar: 'yillik_anlasma', ad: 'Yıllık anlaşma' },
  { anahtar: 'depozitolu_iade', ad: 'Depozitolu iade' },
  { anahtar: 'ek_maliyet', ad: 'Ek maliyet (nakliye/gümrük)' },
  { anahtar: 'diger', ad: 'Diğer' },
] as const
export const ACIKLAMA_SINIR: readonly [number, number] = [10, 160]
/** Not listesi sayfa boyu (Mesaj 41 C: 8'er; iç kaydırma yok) */
export const NOT_SAYFA = 8
/** Etki önizlemesi KAYDETMEZ ama sunucu gövdeyi doğrular: neden/açıklama sayılara etki etmez, sabit metin gider */
export const ONIZLEME_GOVDESI = { neden: 'diger', aciklama: 'etki önizlemesi (kaydedilmez)', kapsam: 'rapor' } as const
/** Kalıcı kuralın geri alındığı yer (Ayarlar › Hesap kuralları › Hariç tutma) — tek kaynak Ayarlar adres tablosu (63-I) */
export const KURAL_AYARI = ayarYolu('kurallar', 'haric')
export const KAYIT_DEGISMEZ = 'Kayıtlar değişmez · veri düzeltme değildir'

export interface HaricMiktar {
  birim: string | null
  deger: number | null
}
export interface HaricOlcum {
  kalem: number | null
  siparis: number | null
  tutar: number | null
  agirlikKg: number | null
  miktar: HaricMiktar[]
  olculer: Record<string, number | null>
}
export interface HaricEtki {
  kalem: number | null
  siparis: number | null
  tutar: number | null
  agirlikKg: number | null
  siparisNotu: string | null
}
export interface HaricSatiri {
  id: string
  kaynak: 'rapor' | 'kural'
  ne: string
  duzey: HaricDuzey | null
  duzeyAdi: string
  hedef: number | null
  neden: string
  nedenAdi: string
  aciklama: string
  kim: string
  neZaman: string
  kapsam: string
  geriAlinabilir: boolean
  geriAlYeri: string | null
  yeni: boolean
  etki: HaricEtki
}
export interface HaricBlok {
  adet: number
  rozet: string | null
  raporAdet: number
  kuralAdet: number
  notGizli: boolean
  notGizleyen: string | null
  kayit: { kalem: number | null; siparis: number | null }
  dayanak: { metin: string; kalemOnce: number | null; kalemSonra: number | null; siparisOnce: number | null; siparisSonra: number | null } | null
  tumuCikarildi: boolean
  veriYok: string | null
  once: HaricOlcum | null
  sonra: HaricOlcum | null
  /** null = ayrıntı okuyana gelmedi (not gizli, okuyan sahip/yönetici değil) */
  satirlar: HaricSatiri[] | null
  ipucu: string | null
  kuralUyari: string | null
  kural: string | null
  kuralEtkiAlani: string | null
}
export interface HaricYetki {
  cikarabilir: boolean
  neden: string | null
  kuralKurabilir: boolean
  kuralNeden: string | null
  notDegistirebilir: boolean
  duzey: HaricDuzey | null
  nedenler: { anahtar: string; ad: string }[]
  aciklamaSinir: readonly [number, number]
  /** EK-H3: hazır raporun motor tanımı yok — "Rapordan çıkar" kilitli, satırdan yalnız kalıcı kural (yönetici) */
  yalnizKural: boolean
  /** EK-H3: kalıcı kural BU raporun sayılarını değiştirir mi (fiyat / tasarruf kaynağı); null = bilinmiyor / önemsiz */
  kuralEtkili: boolean | null
  /** Tur 65-B: hazır raporun satırı tek kayda inmiyor (toplam / oran) — çıkarma kilitli + neden, kalıcı kural Ayarlar'da */
  toplu: boolean
  /** EK-H3: kopyaya (Raporlarım) geçmeyen sütunlar — çıkarma diyaloğu söyler */
  kopyaNotu: string | null
}
export interface Cikarilan {
  satir: Satir
  durum: { tur: 'satir' | 'kismi'; kapsam: string | null; metin: string }
}
export interface Cikarilanlar {
  satirlar: Cikarilan[]
  satir: number
  kesildi: boolean
}

/** Önce / sonra ölçümü (rapor çıkarma önizlemesi ve Ayarlar › Ekle önizlemesi ortak — Tur 65-B) */
export function olcumOku(v: unknown): HaricOlcum | null {
  const o = obj(v)
  if (!o) return null
  return {
    kalem: num(o.kalem),
    siparis: num(o.siparis),
    tutar: num(o.tutar),
    agirlikKg: num(o.agirlik_kg),
    miktar: arr(o.miktar).map((m) => ({ birim: str(m.birim), deger: num(m.deger) })),
    olculer: Object.fromEntries(Object.entries(obj(o.olculer) ?? {}).map(([k, x]) => [k, num(x)])),
  }
}

function satirOku(s: Obj): HaricSatiri {
  const e = obj(s.etki) ?? {}
  const kural = s.kaynak === 'kural'
  return {
    id: str(s.id) ?? '',
    kaynak: kural ? 'kural' : 'rapor',
    ne: str(s.ne) ?? '—',
    duzey: duzeyOku(s.duzey),
    duzeyAdi: str(s.duzey_adi) ?? '',
    hedef: num(s.hedef),
    neden: str(s.neden) ?? '',
    nedenAdi: str(s.neden_adi) ?? '',
    aciklama: str(s.aciklama) ?? '',
    kim: str(s.kim) ?? '',
    neZaman: str(s.ne_zaman) ?? '',
    kapsam: str(s.kapsam) ?? (kural ? 'Kalıcı kural' : 'Yalnız bu rapor'),
    // kalıcı kural rapordan geri alınmaz (sunucu `kural-*` → 400): Ayarlar bağlantısı
    geriAlinabilir: !kural && s.geri_alinabilir !== false,
    geriAlYeri: str(s.geri_al_yeri),
    yeni: s.yeni === true,
    etki: { kalem: num(e.kalem), siparis: num(e.siparis), tutar: num(e.tutar), agirlikKg: num(e.agirlik_kg), siparisNotu: str(e.siparis_notu) },
  }
}

/** Sunucu `haric` bloğu (çalıştır ya da önizleme yanıtının `haric` alanı). Çıkarma yoksa null. */
export function haricOku(v: unknown): HaricBlok | null {
  const h = obj(v)
  if (!h) return null
  const adet = num(h.adet) ?? 0
  if (adet <= 0) return null
  const d = obj(h.dayanak)
  const k = obj(h.kayit) ?? {}
  const uy = obj(h.kural_uyari)
  return {
    adet,
    rozet: str(h.rozet) ?? `${fmtInt(adet)} satır çıkarıldı`,
    raporAdet: num(h.rapor_adet) ?? 0,
    kuralAdet: num(h.kural_adet) ?? 0,
    notGizli: bool(h.not_gizli) === true,
    notGizleyen: str(h.not_gizleyen),
    kayit: { kalem: num(k.kalem), siparis: num(k.siparis) },
    dayanak: d
      ? {
          metin: str(d.metin) ?? '',
          kalemOnce: num(obj(d.kalem)?.once),
          kalemSonra: num(obj(d.kalem)?.sonra),
          siparisOnce: num(obj(d.siparis)?.once),
          siparisSonra: num(obj(d.siparis)?.sonra),
        }
      : null,
    tumuCikarildi: h.tumu_cikarildi === true,
    veriYok: str(h.veri_yok),
    once: olcumOku(h.once),
    sonra: olcumOku(h.sonra),
    satirlar: Array.isArray(h.satirlar) ? arr(h.satirlar).map(satirOku) : null,
    ipucu: str(h.ipucu),
    kuralUyari: str(uy?.metin),
    kural: str(h.kural),
    kuralEtkiAlani: str(h.kural_etki_alani),
  }
}

/** EK-H4 (F4 `haric.etkisiz[]`): rapor süzgeci sonradan değişince kapsam dışına düşen SAKLI çıkarmalar — rozete ve adede
 * girmez, tanımda kalır (Geri al ile silinir). `satirlar` null = not gizli, okuyana yalnız sayı geldi. */
export interface EtkisizBlok {
  adet: number
  satirlar: (HaricSatiri & { etkisizMetni: string })[] | null
}
export const ETKISIZ_VARSAYILAN = 'Rapor süzgecinde olmadığı için etkisi yok'

export function etkisizOku(v: unknown): EtkisizBlok | null {
  const h = obj(v)
  if (!h) return null
  const ham = Array.isArray(h.etkisiz) ? arr(h.etkisiz) : null
  const adet = num(h.etkisiz_adet) ?? ham?.length ?? 0
  if (adet <= 0) return null
  return { adet, satirlar: ham ? ham.map((s) => ({ ...satirOku(s), etkisizMetni: str(s.etkisiz_metni) ?? ETKISIZ_VARSAYILAN })) : null }
}

/** Raporun üst düzey `kural_uyari`sı (kural hiç etkilemediyse blok yoktur ama uyarı vardır) ya da bloğunki */
export function kuralUyarisi(v: unknown, blok: HaricBlok | null): string | null {
  return blok?.kuralUyari ?? str(obj(obj(v)?.kural_uyari)?.metin) ?? null
}

export function haricYetkiOku(v: unknown): HaricYetki | null {
  const y = obj(v)
  if (!y) return null
  const ham = Array.isArray(y.aciklama_sinir) ? y.aciklama_sinir : []
  const enAz = num(ham[0])
  const enCok = num(ham[1])
  const nedenler = arr(y.nedenler)
    .map((n) => ({ anahtar: str(n.anahtar) ?? '', ad: str(n.ad) ?? '' }))
    .filter((n) => n.anahtar)
  return {
    cikarabilir: y.cikarabilir === true,
    neden: str(y.neden),
    kuralKurabilir: y.kural_kurabilir === true,
    kuralNeden: str(y.kural_neden),
    notDegistirebilir: y.not_degistirebilir === true,
    duzey: duzeyOku(y.duzey),
    nedenler: nedenler.length ? nedenler : [...NEDENLER_VARSAYILAN],
    aciklamaSinir: ham.length === 2 && enAz !== null && enCok !== null ? [enAz, enCok] : ACIKLAMA_SINIR,
    yalnizKural: y.yalniz_kural === true,
    kuralEtkili: typeof y.kural_etkili === 'boolean' ? y.kural_etkili : null,
    toplu: y.toplu === true,
    kopyaNotu: str(y.kopya_notu),
  }
}

export function cikarilanlarOku(v: unknown): Cikarilanlar | null {
  const c = obj(v)
  if (!c) return null
  const ham = arr(c.satirlar)
  const parsed = sonucOku({ satirlar: ham })?.satirlar ?? []
  return {
    satirlar: parsed.map((s, i) => {
      const d = obj(ham[i]?.durum) ?? {}
      return { satir: s, durum: { tur: d.tur === 'kismi' ? 'kismi' : 'satir', kapsam: str(d.kapsam), metin: str(d.metin) ?? 'çıkarıldı' } }
    }),
    satir: num(c.satir) ?? parsed.length,
    kesildi: c.kesildi === true,
  }
}

/** Taralı satırın tek sözcük durumu (Mesaj 41 E): Kural / Çıkarıldı / Kısmi */
export function durumSozcugu(c: Cikarilan): string {
  if (c.durum.tur === 'kismi') return 'Kısmi'
  return c.durum.kapsam === 'Kalıcı kural' ? 'Kural' : 'Çıkarıldı'
}

/** Satırın çıkarma hedefi: tamsayı taban anahtarı; yoksa (ürünsüz kalem, boş anahtar) null — eylem kapalı + nedenli */
export function satirHedefi(r: Pick<Satir, 'anahtar' | 'tur'>): number | null {
  if (r.tur !== 'satir') return null
  const a = typeof r.anahtar === 'string' && /^\d{1,18}$/.test(r.anahtar) ? Number(r.anahtar) : r.anahtar
  return typeof a === 'number' && Number.isInteger(a) && a > 0 ? a : null
}

/** Satırdaki "Rapordan çıkar" eyleminin kilidi (null = açık). Kapalı eylem GİZLENMEZ: kilit + neden (Mesaj 40). */
export function cikarmaKilidi(p: { yetki: HaricYetki | null; kayitsiz: boolean; hazir: boolean; kurIzni: boolean; hedef: number | null }): string | null {
  if (p.kayitsiz && !p.hazir) return 'Satır çıkarmak için önce raporu kaydedin'
  if (p.yetki && !p.yetki.cikarabilir) return p.yetki.neden ?? 'Bu raporda satır çıkaramazsınız'
  if (!p.yetki && !p.kurIzni) return 'Rapor kurma izniniz yok — yalnız rapor sahibi ve yönetici çıkarır'
  if (p.hedef === null) return 'Bu satırın kaydı yok (boş anahtar) — çıkarılamaz'
  return null
}

/** Açıklama doğrulaması (sunucuyla aynı: boşluklar tekleşir, 10–160) — hata metni ya da null */
export function aciklamaHatasi(v: string, sinir: readonly [number, number] = ACIKLAMA_SINIR): string | null {
  const n = v.split(/\s+/).filter(Boolean).join(' ').length
  if (n < sinir[0]) return `En az ${sinir[0]} karakter (${n} / ${sinir[1]})`
  if (n > sinir[1]) return `En çok ${sinir[1]} karakter (${n} / ${sinir[1]})`
  return null
}

/** Cikarılanlar arasında aynı düzey + hedefteki rapor çıkarması (taralı satırın Geri al'ı) */
export function raporCikarmasi(blok: HaricBlok | null, duzey: HaricDuzey | null, hedef: number | null): HaricSatiri | null {
  if (!blok?.satirlar || duzey === null || hedef === null) return null
  return blok.satirlar.find((s) => s.kaynak === 'rapor' && s.duzey === duzey && s.hedef === hedef) ?? null
}

const tamSayi = (n: number) => fmtInt(n) ?? String(n)
const ondalik = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 })

/**
 * Etki şeridi (önce → sonra) hücreleri: tutar (TL) · kalem · sipariş · ağırlık (kg) · birim başına miktar (çok satırlı
 * hücre) · raporun kendi ölçüleri (taban tutarla aynı olmayan). Tüm satırlar çıktıysa sonra = "veri yok" (null).
 */
export function etkiHucreleri(once: HaricOlcum | null, sonra: HaricOlcum | null, s: Pick<Sonuc, 'olculer'> | null, tumu = false): ChangeTotal[] {
  if (!once || !sonra) return []
  const son = <T,>(v: T | null): T | null => (tumu ? null : v)
  const out: ChangeTotal[] = [
    { label: 'Tutar', from: once.tutar, value: son(sonra.tutar), format: tamSayi, unit: 'TL' },
    { label: 'Kalem', from: once.kalem, value: son(sonra.kalem), format: tamSayi },
    { label: 'Sipariş', from: once.siparis, value: son(sonra.siparis), format: tamSayi },
    { label: 'Ağırlık', from: once.agirlikKg, value: son(sonra.agirlikKg), format: (n) => ondalik.format(n), unit: 'kg' },
  ]
  const birimler = [...new Set([...once.miktar, ...sonra.miktar].map((m) => m.birim ?? '(birim yok)'))]
  if (birimler.length) {
    out.push({
      label: 'Miktar',
      value: null,
      format: (n) => ondalik.format(n),
      lines: birimler.map((b) => {
        const o = once.miktar.find((m) => (m.birim ?? '(birim yok)') === b)
        const z = sonra.miktar.find((m) => (m.birim ?? '(birim yok)') === b)
        const from = o?.deger ?? null
        const value = son(z?.deger ?? null)
        return { key: b, label: b, from, value, note: from !== null && from === value ? 'değişmedi' : undefined }
      }),
    })
  }
  for (const m of s?.olculer ?? []) {
    if (!(m.key in once.olculer) || m.bicim === 'miktar') continue
    const ad = basligi(m).kisa
    const from = once.olculer[m.key] ?? null
    const value = son(sonra.olculer[m.key] ?? null)
    // aynı sayıyı iki kez yazma: ölçü tutar ya da kalem hücresiyle birebir aynıysa (harcama = tutar) atlanır
    if (out.some((x) => x.label === ad || (!x.lines && x.from === from && x.value === value))) continue
    out.push({ label: ad, from, value, format: (n) => fmtOlcu(n, m.bicim) })
  }
  return out
}

/** Etki sütunu metni (tek satır): "−64 kalem · −2.140.000 TL · −22 sipariş" — sipariş notu ayrıca */
export function etkiMetni(e: HaricEtki): string {
  const p: string[] = []
  if (e.kalem !== null) p.push(`−${tamSayi(e.kalem)} kalem`)
  if (e.tutar !== null) p.push(`−${tamSayi(Math.round(e.tutar))} TL`)
  if (e.siparis !== null) p.push(e.siparis === 0 ? 'sipariş düşmez' : `−${tamSayi(e.siparis)} sipariş`)
  if (e.agirlikKg !== null && e.agirlikKg > 0) p.push(`−${ondalik.format(e.agirlikKg)} kg`)
  return p.join(' · ') || 'veri yok'
}

/** İzleyici görünümü (not gizli): işaret + (i) metni — sunucu `ipucu` yoksa kayıt sayısından */
export function gizliNotMetni(b: HaricBlok): string {
  return b.ipucu ?? `Ayrıntıyı rapor sahibi gizledi · toplamlar ${b.kayit.kalem === null ? 'veri yok' : tamSayi(b.kayit.kalem)} kalemden`
}

/** Hazır rapordan çıkarma gövdesinin kapsam alanları (sunucu HazirHaricBody: year, company_id, f, bas, bit) */
export function hazirKapsami(sz: { yil: number | null; firma: number | null; f: string[] }, donem: { bas: string; bit: string } | null | undefined): Obj {
  return { year: sz.yil ?? undefined, company_id: sz.firma ?? undefined, f: sz.f, bas: donem?.bas, bit: donem?.bit }
}

/** Rapor tabanı → satır düzeyi (sunucu HT.TABAN_DUZEYI). Firma / teklif / talep tabanında satır çıkarılmaz → null. */
export function tabanDuzeyi(taban: string): HaricDuzey | null {
  return duzeyOku(taban)
}
