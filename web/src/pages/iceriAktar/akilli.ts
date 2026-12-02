/**
 * Akıllı içe aktarma (Tur 14 · Mesaj 13) — sunucu gövdelerinin okunması + saf yardımcılar.
 * Kaynak sözleşme: app/routers/import_.py `_oneriler` (tanima · tur_onerisi · profil · dosya) ve apply yanıtı
 * (`kapi` K9, `kontrol_toplami` K1). Alan yoksa null/boş döner; UYDURULMAZ. Kesin eşiği motordan gelir (KAPI kararı 1).
 */
import { arr, num, obj, str } from '../yonetim/istek'

export type Kademe = 'KESIN' | 'ONERI' | 'ADAY_YOK' | 'YOK'

export interface Ortusme {
  hedef: string
  etiket: string
  sayi: number
  toplam: number
  oran: number
  metin: string
}
export interface Kanit {
  tur: string
  metin: string
  sayi: number | null
  toplam: number | null
  gecti: boolean
}
export interface Aday {
  sutun: number
  baslik: string | null
  doluluk: number | null
  farkli: number | null
  ortusme: Ortusme | null
  puan: number | null
}
export interface AlanTanima {
  sutun: number | null
  kademe: Kademe
  puan: number | null
  fark: number | null
  esik: number | null
  kanit: string | null
  kanitlar: Kanit[]
  oneriNedeni: string | null
  adaylar: Aday[]
}
export interface Tanima {
  sutunlar: { sutun: number; baslik: string | null; ortusme: Ortusme | null }[]
  turler: Record<string, Record<string, AlanTanima>>
  kesisim: { durum: string; metin: string | null } | null
}
export interface TurAdayi {
  tur: string
  veriTurleri: string[]
  puan: number | null
  kanit: string[]
}
export interface TurOnerisi {
  tur: string
  veriTurleri: string[]
  emin: boolean
  fark: number | null
  kanit: string[]
  /** 15C: en iyi türün puanı motor eşiğinin altında → "bilinen bir türe uymuyor" (tür önerilmez, elle seçilir) */
  uymuyor: boolean
  puan: number | null
  uyumEsigi: number | null
  adaylar: TurAdayi[]
}
export interface ProfilOneri {
  sablonId: number
  ad: string | null
  veriTuru: string | null
  ortak: number
  toplam: number
  yeniSutunlar: string[]
  kaybolanBasliklar: string[]
}
export interface DosyaParametre {
  baslikSatiri: number
  baslikSatirSayisi: number
  ayikla: number[]
  /** 16D: dosyada başlık satırı yok — uygulamaya `baslik_yok=true` gider (1. satır kayıt) */
  baslikYok: boolean
}
export interface DosyaZekasi {
  baslikSatiri: number | null
  baslikSatirSayisi: number
  kanit: string | null
  ustSatirlar: { satir: number; metin: string }[]
  ayiklanan: { satir: number; tur: string; metin: string }[]
  uygulandi: boolean
  parametreler: DosyaParametre | null
  /** 15C "Başlık satırını değiştir": kullanıcı seçti mi, motorun önerdiği satır (0 tabanlı), seçilebilir ilk satırlar */
  elle: boolean
  oneriSatiri: number | null
  ilkSatirlar: { satir: number; metin: string }[]
  /** 16D "İlk satır: başlık / veri": motorun kararı (null = emin değil → kullanıcı seçer), kanıt, bu okuma başlıksız mı,
   *  kullanıcı bu soruyu yanıtladı mı */
  baslikVar: boolean | null
  baslikKanit: string[]
  baslikYok: boolean
  baslikSecildi: boolean
}
export interface AkilliOnizleme {
  tanima: Tanima | null
  turOnerisi: TurOnerisi | null
  profil: ProfilOneri | null
  dosya: DosyaZekasi | null
}

const parseOrtusme = (v: unknown): Ortusme | null => {
  const o = obj(v)
  if (!o) return null
  const sayi = num(o.sayi)
  const toplam = num(o.toplam)
  if (sayi === null || toplam === null) return null
  return { hedef: str(o.hedef) ?? '', etiket: str(o.etiket) ?? '', sayi, toplam, oran: num(o.oran) ?? 0, metin: str(o.metin) ?? '' }
}

const KADEMELER: Kademe[] = ['KESIN', 'ONERI', 'ADAY_YOK', 'YOK']

function parseAlan(v: unknown): AlanTanima | null {
  const o = obj(v)
  if (!o) return null
  const k = str(o.kademe) as Kademe | null
  return {
    sutun: num(o.sutun),
    kademe: k && KADEMELER.includes(k) ? k : 'YOK',
    puan: num(o.puan),
    fark: num(o.fark),
    esik: num(o.kesin_fark_esigi),
    kanit: str(o.kanit),
    kanitlar: arr(o.kanitlar).flatMap((x) => {
      const e = obj(x)
      const metin = str(e?.metin)
      return e && metin ? [{ tur: str(e.tur) ?? '', metin, sayi: num(e.sayi), toplam: num(e.toplam), gecti: e.gecti !== false }] : []
    }),
    oneriNedeni: str(o.oneri_nedeni),
    adaylar: arr(o.adaylar).flatMap((x) => {
      const a = obj(x)
      const s = num(a?.sutun)
      return a && s !== null ? [{ sutun: s, baslik: str(a.baslik), doluluk: num(a.doluluk), farkli: num(a.farkli), ortusme: parseOrtusme(a.ortusme), puan: num(a.puan) }] : []
    }),
  }
}

export function parseTanima(v: unknown): Tanima | null {
  const o = obj(v)
  if (!o) return null
  const turler: Tanima['turler'] = {}
  for (const [dt, m] of Object.entries(obj(o.turler) ?? {})) {
    const alanlar: Record<string, AlanTanima> = {}
    for (const [f, x] of Object.entries(obj(m) ?? {})) {
      const a = parseAlan(x)
      if (a) alanlar[f] = a
    }
    turler[dt] = alanlar
  }
  const ks = obj(o.kesisim)
  return {
    sutunlar: arr(o.sutunlar).flatMap((x) => {
      const s = obj(x)
      const i = num(s?.sutun)
      return s && i !== null ? [{ sutun: i, baslik: str(s.baslik), ortusme: parseOrtusme(s.ortusme) }] : []
    }),
    turler,
    kesisim: ks ? { durum: str(ks.durum) ?? '', metin: str(ks.metin) } : null,
  }
}

/** K3: dosyada `tur_onerisi`, yapıştırmada `veri_turu_onerisi` (oradaki tur_onerisi zenginleştirme önerisidir). */
export function parseTurOnerisi(v: unknown): TurOnerisi | null {
  const o = obj(v)
  if (!o || !Array.isArray(o.veri_turleri)) return null
  return {
    tur: str(o.tur) ?? '',
    veriTurleri: arr(o.veri_turleri).flatMap((x) => (typeof x === 'string' ? [x] : [])),
    emin: o.emin === true,
    fark: num(o.fark),
    kanit: arr(o.kanit).flatMap((x) => (typeof x === 'string' ? [x] : [])),
    uymuyor: o.uymuyor === true,
    puan: num(o.puan),
    uyumEsigi: num(o.uyum_esigi),
    adaylar: arr(o.adaylar).flatMap((x) => {
      const a = obj(x)
      const t = str(a?.tur)
      return a && t
        ? [{ tur: t, veriTurleri: arr(a.veri_turleri).flatMap((v) => (typeof v === 'string' ? [v] : [])), puan: num(a.puan), kanit: arr(a.kanit).flatMap((v) => (typeof v === 'string' ? [v] : [])) }]
        : []
    }),
  }
}

export function parseProfil(v: unknown): ProfilOneri | null {
  const o = obj(obj(v)?.oneri)
  const id = num(o?.sablon_id)
  if (!o || id === null) return null
  return {
    sablonId: id,
    ad: str(o.ad),
    veriTuru: str(o.veri_turu),
    ortak: num(o.ortak) ?? 0,
    toplam: num(o.toplam) ?? 0,
    yeniSutunlar: arr(o.yeni_sutunlar).flatMap((x) => {
      const b = str(obj(x)?.baslik)
      return b ? [b] : []
    }),
    kaybolanBasliklar: arr(o.kaybolan_basliklar).flatMap((x) => (typeof x === 'string' ? [x] : [])),
  }
}

export function parseDosya(v: unknown): DosyaZekasi | null {
  const o = obj(v)
  if (!o) return null
  const p = obj(o.parametreler)
  const bs = num(p?.baslik_satiri)
  return {
    baslikSatiri: num(o.baslik_satiri),
    baslikSatirSayisi: num(o.baslik_satir_sayisi) ?? 1,
    kanit: str(o.kanit),
    ustSatirlar: arr(o.ust_satirlar).flatMap((x) => {
      const u = obj(x)
      const s = num(u?.satir)
      return u && s !== null ? [{ satir: s, metin: str(u.metin) ?? '' }] : []
    }),
    ayiklanan: arr(o.ayiklanan).flatMap((x) => {
      const u = obj(x)
      const s = num(u?.satir)
      return u && s !== null ? [{ satir: s, tur: str(u.tur) ?? '', metin: str(u.metin) ?? '' }] : []
    }),
    uygulandi: o.uygulandi === true,
    elle: o.elle === true,
    oneriSatiri: num(o.oneri_satiri),
    ilkSatirlar: arr(o.ilk_satirlar).flatMap((x) => {
      const u = obj(x)
      const s = num(u?.satir)
      return u && s !== null ? [{ satir: s, metin: str(u.metin) ?? '' }] : []
    }),
    baslikVar: typeof o.baslik_var === 'boolean' ? o.baslik_var : null,
    baslikKanit: arr(o.baslik_kanit).flatMap((x) => (typeof x === 'string' ? [x] : [])),
    baslikYok: o.baslik_yok === true,
    baslikSecildi: o.baslik_secildi === true,
    parametreler:
      p && bs !== null
        ? {
            baslikSatiri: bs,
            baslikSatirSayisi: num(p.baslik_satir_sayisi) ?? 1,
            ayikla: arr(p.ayikla).flatMap((x) => (num(x) !== null ? [num(x)!] : [])),
            baslikYok: p.baslik_yok === true,
          }
        : null,
  }
}

export function parseAkilli(o: Record<string, unknown>): AkilliOnizleme {
  return {
    tanima: parseTanima(o.tanima),
    turOnerisi: parseTurOnerisi(o.veri_turu_onerisi) ?? parseTurOnerisi(o.tur_onerisi),
    profil: parseProfil(o.profil),
    dosya: parseDosya(o.dosya),
  }
}

// ── Önce dene: K9 kapı + K1 kontrol toplamı ────────────────────────────────

export interface KapiUyari {
  olcu: string
  onceki: number | null
  simdi: number | null
  oran: number | null
  metin: string
}
export interface KapiOlcu {
  olcu: string
  etiket: string
  onceki: number | null
  simdi: number | null
  oran: number | null
}
export interface Kapi {
  oncekiRunId: number | null
  oncekiTs: string | null
  olculer: KapiOlcu[]
  uyarilar: KapiUyari[]
  metin: string | null
}
export interface KontrolToplami {
  esit: boolean
  uyari: string | null
  sutunlar: { sutun: number; alan: string | null; dosya: number | null; kayit: number | null }[]
}

export function parseKapi(v: unknown): Kapi | null {
  const o = obj(v)
  if (!o) return null
  return {
    oncekiRunId: num(o.onceki_run_id),
    oncekiTs: str(o.onceki_ts),
    olculer: arr(o.olculer).flatMap((x) => {
      const e = obj(x)
      return e ? [{ olcu: str(e.olcu) ?? '', etiket: str(e.etiket) ?? str(e.olcu) ?? '', onceki: num(e.onceki), simdi: num(e.simdi), oran: num(e.oran) }] : []
    }),
    uyarilar: arr(o.uyarilar).flatMap((x) => {
      const e = obj(x)
      return e ? [{ olcu: str(e.olcu) ?? '', onceki: num(e.onceki), simdi: num(e.simdi), oran: num(e.oran), metin: str(e.metin) ?? '' }] : []
    }),
    metin: str(o.metin),
  }
}

export function parseKontrol(v: unknown): KontrolToplami | null {
  const o = obj(v)
  if (!o) return null
  return {
    esit: o.esit === true,
    uyari: str(o.uyari),
    sutunlar: arr(o.sutunlar).flatMap((x) => {
      const e = obj(x)
      const s = num(e?.sutun)
      return e && s !== null ? [{ sutun: s, alan: str(e.alan), dosya: num(e.dosya_toplami), kayit: num(e.kayit_toplami) }] : []
    }),
  }
}

// ── Saf yardımcılar (test edilir) ──────────────────────────────────────────

/** Tanıma motorunun bu tür için kesin/öneri atamaları: sütun → alan (yalnız türde olan alanlar). */
export function tanimaOnerileri(t: Tanima | null, dt: string, alanlar: Set<string>): { kesin: Record<number, string>; oneri: Record<number, string> } {
  const kesin: Record<number, string> = {}
  const oneri: Record<number, string> = {}
  for (const [f, a] of Object.entries(t?.turler[dt] ?? {})) {
    if (!alanlar.has(f) || a.sutun === null) continue
    if (a.kademe === 'KESIN') kesin[a.sutun] = f
    else if (a.kademe === 'ONERI') oneri[a.sutun] = f
  }
  return { kesin, oneri }
}

/** Önerilip kullanıcının kabul etmediği eşlemeler (K8 olumsuz): ilk öneride olup son eşlemede aynı sütunda olmayan alanlar. */
export function reddedilenler(ilk: Record<string, number>, son: Record<string, number>): Record<string, number> {
  const out: Record<string, number> = {}
  for (const [f, c] of Object.entries(ilk)) if (son[f] !== c) out[f] = c
  return out
}

/** Parola korumalı dosya: sunucu metni "parola" içerir → kart "açılamadı: parola korumalı" der. */
export const parolaMi = (metin: string) => /parola|şifreli|encrypted/i.test(metin)

export const KADEME_AD: Record<Kademe, string> = { KESIN: 'kesin', ONERI: 'öneri', ADAY_YOK: 'aday yok', YOK: 'tanınmadı' }
