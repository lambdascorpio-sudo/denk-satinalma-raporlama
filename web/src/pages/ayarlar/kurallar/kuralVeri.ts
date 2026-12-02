/**
 * Tur 53 P1 (Mesaj 38 m38-hesap-kurallari) — Hesap kuralları veri katmanı.
 * Okuma: `GET /api/ayarlar/kurallar` (P0b, RAPOR-53-P0B §1 — alan adları KESİN). Yazma YENİ UÇ AÇMAZ:
 *   depo `settings`  → `PUT /api/settings/{key}` (boş değer = varsayılana dön, settings_.py)
 *   depo `ekip_ayar` → `POST /api/ekip/ayar` (varsayılana dön = anahtarın varsayılan değeri yazılır)
 * Birleşik kural (seri onay, PLAN R6): bir değer İKİ anahtara sırayla yazılır; biri düşerse kısmi sonuç açıkça söylenir.
 * Kırmızı çizgi: her sayı uçtan; alan yoksa null (asla 0). Varsayılan null → "varsayılan bilinmiyor".
 */
import { useQuery } from '@tanstack/react-query'
import { apiGet, type GetPath } from '../../../api/client'
import { arr, num, obj, str, type Obj } from '../../yonetim/istek'
import { trSayi } from '../../yonetim/sayi'

export const KURALLAR_UCU = '/api/ayarlar/kurallar'
/** Yazım sonrası tazelenecek sorgular (useSend `refresh` listesi). */
export const KURAL_TAZELE = [KURALLAR_UCU, '/api/settings/', '/api/ekip/ayar'] as const

export type KuralTuru = 'tamsayi' | 'sayi' | 'kod_listesi' | 'kural_listesi'

export interface SonDegisiklik {
  /** var = denetim kaydında bulundu · kayit_yok = denetim başlangıcından beri kayıt yok ("değişmedi" DEĞİL) */
  durum: 'var' | 'kayit_yok'
  ts: string | null
  kullanici: string | null
  eylem: string | null
  eski: unknown
  yeni: unknown
  kayitBaslangic: string | null
}

export interface KuralAnahtari {
  anahtar: string
  depo: string
  deger: unknown
  varsayilan: unknown
  kayitli: boolean
}

export interface FirmaIstisnasi {
  firmaId: number
  firmaKodu: string | null
  firmaAdi: string | null
  anahtar: string
  deger: number | null
  son: SonDegisiklik
}

export interface Kural {
  anahtar: string
  konu: string
  konuAdi: string
  ad: string
  aciklama: string | null
  birim: string | null
  tur: KuralTuru
  min: number | null
  maks: number | null
  kullanan: string[]
  deger: unknown
  varsayilan: unknown
  /** true/false; bilinmiyorsa null (varsayılan yok, değerler farklı, okuma hatası) */
  farkli: boolean | null
  degerlerFarkli: boolean
  okumaHatasi: string | null
  anahtarlar: KuralAnahtari[]
  firmaIstisnasi: FirmaIstisnasi[] | null
  son: SonDegisiklik
}

export interface Konu {
  anahtar: string
  ad: string
  kuralSayisi: number | null
}

export interface KurallarYaniti {
  toplam: number | null
  denetimBaslangic: string | null
  konular: Konu[]
  kurallar: Kural[]
}

const TURLER: readonly KuralTuru[] = ['tamsayi', 'sayi', 'kod_listesi', 'kural_listesi']

function sonCoz(x: unknown): SonDegisiklik {
  const o = obj(x) ?? {}
  return {
    durum: o.durum === 'var' ? 'var' : 'kayit_yok',
    ts: str(o.ts),
    kullanici: str(o.kullanici),
    eylem: str(o.eylem),
    eski: o.eski ?? null,
    yeni: o.yeni ?? null,
    kayitBaslangic: str(o.kayit_baslangic),
  }
}

function istisnaCoz(x: unknown): FirmaIstisnasi | null {
  const o = obj(x)
  const id = num(o?.firma_id)
  const anahtar = str(o?.anahtar)
  if (!o || id === null || !anahtar) return null
  return { firmaId: id, firmaKodu: str(o.firma_kodu), firmaAdi: str(o.firma_adi), anahtar, deger: num(o.deger), son: sonCoz(o.son_degisiklik) }
}

function kuralCoz(x: unknown): Kural | null {
  const o: Obj | null = obj(x)
  const anahtar = str(o?.anahtar)
  const konu = str(o?.konu)
  const ad = str(o?.ad)
  const tur = str(o?.tur) as KuralTuru | null
  if (!o || !anahtar || !konu || !ad || !tur || !TURLER.includes(tur)) return null
  const ist = o.firma_istisnasi
  return {
    anahtar,
    konu,
    konuAdi: str(o.konu_adi) ?? konu,
    ad,
    aciklama: str(o.aciklama),
    birim: str(o.birim),
    tur,
    min: num(o.min),
    maks: num(o.maks),
    kullanan: arr(o.kullanan).flatMap((k) => (typeof k === 'string' ? [k] : [])),
    deger: o.deger ?? null,
    varsayilan: o.varsayilan ?? null,
    farkli: typeof o.varsayilandan_farkli === 'boolean' ? o.varsayilandan_farkli : null,
    degerlerFarkli: o.degerler_farkli === true,
    okumaHatasi: str(o.okuma_hatasi),
    anahtarlar: arr(o.anahtarlar).flatMap((a) => {
      const r = obj(a)
      const k = str(r?.anahtar)
      const depo = str(r?.depo)
      return r && k && depo ? [{ anahtar: k, depo, deger: r.deger ?? null, varsayilan: r.varsayilan ?? null, kayitli: r.kayitli === true }] : []
    }),
    firmaIstisnasi: Array.isArray(ist) ? ist.flatMap((i) => istisnaCoz(i) ?? []) : null,
    son: sonCoz(o.son_degisiklik),
  }
}

/** Uç yanıtı → tipli liste; tanınmayan gövde → null (ekran "biçim tanınmadı" der, boş liste uydurmaz). */
export function kurallarCoz(x: unknown): KurallarYaniti | null {
  const o = obj(x)
  if (!o || !Array.isArray(o.kurallar)) return null
  return {
    toplam: num(o.toplam),
    denetimBaslangic: str(o.denetim_baslangic),
    konular: arr(o.konular).flatMap((k) => {
      const r = obj(k)
      const a = str(r?.anahtar)
      return r && a ? [{ anahtar: a, ad: str(r.ad) ?? a, kuralSayisi: num(r.kural_sayisi) }] : []
    }),
    kurallar: o.kurallar.flatMap((k) => kuralCoz(k) ?? []),
  }
}

export function kurallarGetir(signal?: AbortSignal): Promise<unknown> {
  // P0b ucu henüz schema.d.ts'te yok (P0a AyarlarAna emsali) — gövde kurallarCoz ile doğrulanır
  return apiGet(KURALLAR_UCU as unknown as GetPath, undefined, signal) as Promise<unknown>
}

export function useKurallar() {
  return useQuery({ queryKey: ['api', KURALLAR_UCU], queryFn: ({ signal }) => kurallarGetir(signal), retry: false })
}

// ── Biçim ───────────────────────────────────────────────────────────────────────────────────────────────────────────

export function sayiMetni(n: number): string {
  return n.toLocaleString('tr-TR', { maximumFractionDigits: 4 })
}

export function sayiBirim(n: number, birim: string | null): string {
  if (birim === '%') return `%${sayiMetni(n)}`
  return birim ? `${sayiMetni(n)} ${birim}` : sayiMetni(n)
}

/** Kod listesi: [] = tüm tipler (sunucu sözleşmesi). */
export function kodListesi(v: unknown): string[] | null {
  return Array.isArray(v) ? v.flatMap((k) => (typeof k === 'string' ? [k] : [])) : null
}

/** Kural değeri (ya da varsayılan) → kısa metin; okunamayan değer null (ekran "veri yok" der). */
export function degerMetni(k: Pick<Kural, 'tur' | 'birim'>, v: unknown): string | null {
  if (k.tur === 'tamsayi' || k.tur === 'sayi') return typeof v === 'number' && Number.isFinite(v) ? sayiBirim(v, k.birim) : null
  if (!Array.isArray(v)) return null
  if (k.tur === 'kod_listesi') return v.length === 0 ? 'tüm tipler' : v.length <= 2 ? v.join(', ') : `${v.length} kod`
  return v.length === 0 ? 'tanım yok' : `${v.length} kural`
}

/** Denetim kaydındaki ham eski/yeni (metin ya da sayı) → gösterim; boş metin = "varsayılan". */
export function kayitDegeri(v: unknown, birim: string | null): string | null {
  if (v === null || v === undefined) return null
  if (typeof v === 'number') return sayiBirim(v, birim)
  if (typeof v === 'string') {
    if (v.trim() === '') return 'varsayılan'
    const n = Number(v)
    return Number.isFinite(n) ? sayiBirim(n, birim) : v
  }
  return null
}

/** Yeni değer doğrulaması: Türkçe sayı (trSayi) + kuralın min/maks sınırı. */
export function yeniDegerDogrula(k: Pick<Kural, 'tur' | 'min' | 'maks' | 'birim'>, ham: string): { ok: true; value: number } | { ok: false; error: string } {
  const p = trSayi(ham, { tamsayi: k.tur === 'tamsayi', min: k.min ?? undefined })
  if (!p.ok) return p
  if (k.maks !== null && p.value > k.maks) return { ok: false, error: `En çok ${sayiBirim(k.maks, k.birim)}` }
  if (k.min !== null && p.value < k.min) return { ok: false, error: `En az ${sayiBirim(k.min, k.birim)}` }
  return { ok: true, value: p.value }
}

// ── Yazım ───────────────────────────────────────────────────────────────────────────────────────────────────────────

/** useSend() imzası (yonetim/istek) — testte sahte gönderici verilebilsin diye gevşek tip. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Gonderici = (method: any, template: any, opts?: any, refresh?: any[]) => Promise<unknown>

export interface YazimSonucu {
  yazilan: string[]
  hata: { anahtar: string; mesaj: unknown } | null
}

/**
 * Kuralın yazım anahtarlarına sırayla yaz. `deger` = sayı (ya da settings için ham metin). `varsayilanaDon` → settings
 * boş değer, ekip anahtarın kendi varsayılanı. Birleşik kuralda biri düşerse kalanlar YAZILMAZ ve yazılanlar söylenir.
 */
export async function kuralYaz(send: Gonderici, k: Pick<Kural, 'anahtarlar'>, deger: number | string | null, varsayilanaDon = false): Promise<YazimSonucu> {
  const yazilan: string[] = []
  for (const a of k.anahtarlar) {
    try {
      if (a.depo === 'ekip_ayar') {
        const v = varsayilanaDon ? a.varsayilan : deger
        if (typeof v !== 'number') throw new Error(`${a.anahtar}: varsayılan bilinmiyor`)
        await send('POST', '/api/ekip/ayar', { body: { [a.anahtar]: v } }, [...KURAL_TAZELE])
      } else {
        await send('PUT', '/api/settings/{key}', { path: { key: a.anahtar }, body: { value: varsayilanaDon || deger === null ? '' : String(deger) } }, [...KURAL_TAZELE])
      }
      yazilan.push(a.anahtar)
    } catch (e) {
      return { yazilan, hata: { anahtar: a.anahtar, mesaj: e } }
    }
  }
  return { yazilan, hata: null }
}

/** Firma istisnası anahtarı (`onay_siniri:<firma_id>`, PLAN §0). Kaldır = boş değer. */
export async function istisnaYaz(send: Gonderici, anahtar: string, deger: number | null): Promise<void> {
  await send('PUT', '/api/settings/{key}', { path: { key: anahtar }, body: { value: deger === null ? '' : String(deger) } }, [...KURAL_TAZELE])
}
