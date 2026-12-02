/**
 * Yükleme geçmişi + yeniden eşleme (mesaj11b, T11F) — sunucu yanıtı okuyucuları.
 * Uçlar: GET /api/import/runs · GET /api/import/runs/{id} · POST /api/import/runs/{id}/yeniden-esle (T11D/T11E).
 * Alan yoksa null döner; sayı UYDURULMAZ (ekran "bilgi yok" der).
 */
import { SIPARIS_ALAN_ACAR, guncelTur } from './etiketler'
import { arr, num, obj, str, type Obj } from '../yonetim/istek'

export interface GecmisKayit {
  id: number
  ts: string | null
  kaynakTur: string | null
  kaynakAd: string | null
  dataType: string
  mode: string | null
  dryRun: boolean
  satir: number | null
  eklenen: number | null
  guncellenen: number | null
  atlanan: number | null
  hata: number | null
  yedek: string | null
  kullanici: string | null
  /** sunucuda saklanan kaynak dosya adı; null = saklanmadı (ya da budandı) */
  kaynakDosya: string | null
  /** bu kayıt bir yeniden eşleme ise bağlı olduğu yükleme */
  oncekiId: number | null
  /** kayıtlı eşleme: alan → sütun no (null = eşlenmedi); eski kayıtta yok */
  mapping: Record<string, number | null> | null
  /** T11G: yeniden eşlemenin temizlemediği, elle düzeltilecek kayıt sayısı (alan yoksa null — rozet gösterilmez) */
  elleDuzeltilecek: number | null
}

/** `temizlenmedi` yükleme kaydında: liste ([{kayit}]) ya da sayı olabilir; başka biçimde null. */
function elleSayi(x: unknown): number | null {
  if (typeof x === 'number' && Number.isFinite(x)) return x
  if (Array.isArray(x)) return x.reduce<number>((t, e) => t + (num(obj(e)?.kayit) ?? 0), 0)
  const o = obj(x)
  return o ? (num(o.toplam) ?? num(o.kayit)) : null
}

function mappingOku(e: Obj | null): Record<string, number | null> | null {
  const m = obj(e?.mapping)
  if (!m) return null
  return Object.fromEntries(Object.entries(m).map(([k, v]) => [k, num(v)]))
}

export function parseKayit(r: unknown): GecmisKayit | null {
  const ro = obj(r)
  const id = num(ro?.id)
  if (!ro || id === null) return null
  return {
    id,
    ts: str(ro.ts),
    kaynakTur: str(ro.kaynak_tur),
    kaynakAd: str(ro.kaynak_ad),
    dataType: str(ro.data_type) ?? '—',
    mode: str(ro.mode),
    dryRun: ro.dry_run === true,
    satir: num(ro.satir),
    eklenen: num(ro.eklenen),
    guncellenen: num(ro.guncellenen),
    atlanan: num(ro.atlanan),
    hata: num(ro.hata),
    yedek: str(ro.yedek_ad),
    kullanici: str(ro.kullanici),
    kaynakDosya: str(ro.kaynak_dosya),
    oncekiId: num(ro.onceki_run_id),
    mapping: mappingOku(obj(ro.esleme)),
    elleDuzeltilecek: elleSayi(ro.temizlenmedi),
  }
}

export function parseGecmis(raw: unknown): { toplam: number | null; kayitlar: GecmisKayit[] } {
  const o = obj(raw)
  return { toplam: num(o?.toplam), kayitlar: arr(o?.kayitlar).flatMap((r) => parseKayit(r) ?? []) }
}

/** Eşlenen alan sayısı (null = eşleme kaydı yok). */
export const eslenenAlan = (m: GecmisKayit['mapping']) => (m ? Object.values(m).filter((v) => v !== null).length : null)

export interface RunDetay extends GecmisKayit {
  dosyaVar: boolean
  sonrakiId: number | null
  yenidenEslenebilir: boolean
  engel: string | null
  basliklar: string[] | null
  matchKey: string | null
}

export function parseRunDetay(raw: unknown): RunDetay | null {
  const k = parseKayit(raw)
  const o = obj(raw)
  if (!k || !o) return null
  const b = Array.isArray(o.basliklar) ? o.basliklar.map((h) => str(h) ?? '') : null
  return {
    ...k,
    dosyaVar: o.dosya_var === true,
    sonrakiId: num(o.sonraki_esleme_id),
    yenidenEslenebilir: o.yeniden_eslenebilir === true,
    engel: str(o.engel),
    basliklar: b,
    matchKey: str(obj(o.esleme)?.match_key),
  }
}

/** Sütun başlığı (boşsa "N. sütun" — önizlemeyle aynı kural). */
export const sutunAdi = (basliklar: string[] | null, i: number | null | undefined): string | null =>
  i === null || i === undefined ? null : basliklar?.[i]?.trim() ? basliklar[i]!.trim() : `${i + 1}. sütun`

// ── Fark (kuru yeniden eşleme) ────────────────────────────────────────────────

export interface Ornek {
  anahtar: string
  once: unknown
  sonra: unknown
}

export interface FarkAlan {
  tablo: string
  duzey: string | null
  alan: string
  para: boolean
  onceSutun: string | null
  sonraSutun: string | null
  degisecek: number
  bosalacak: number
  dolacak: number
  ornekler: Ornek[]
}

export interface Temizlenmedi {
  tablo: string
  duzey: string | null
  alan: string
  kaynakSutun: string | null
  kayit: number | null
  not: string | null
}

export interface Fark {
  kaynakRunId: number | null
  alanlar: FarkAlan[]
  toplam: { degisecek: number; bosalacak: number; dolacak: number } | null
  degisiklikYok: boolean | null
  /** T11G: eşleme değişti ama veri değişmiyor — uygulanabilir, yalnız düzeltilmiş eşleme geçmişe kaydedilir */
  yalnizEsleme: boolean
  /** null = sunucu bu bilgiyi vermedi ("bilgi yok"); [] = temizlenmeyen alan yok */
  temizlenmedi: Temizlenmedi[] | null
  dokunulmayanSatir: number | null
  dokunulmayanYuklemeler: number[] | null
  bulunamayanSatir: number | null
  uyusmayanSatir: number | null
  kalem: { once: number; sonra: number } | null
  teklif: { once: number; sonra: number } | null
}

const sayiCifti = (x: unknown) => {
  const o = obj(x)
  const a = num(o?.once)
  const b = num(o?.sonra)
  return a === null || b === null ? null : { once: a, sonra: b }
}

/** Örnek satırın kimliği: sunucu nesne döner ({siparis_no, kalem_sira} gibi) — değerler " · " ile; metinse aynen. */
export function anahtarMetni(x: unknown): string {
  const o = obj(x)
  if (o) {
    const v = Object.values(o).flatMap((d) => str(d) ?? [])
    return v.length ? v.join(' · ') : '—'
  }
  return str(x) ?? '—'
}

export function parseFark(raw: unknown): Fark | null {
  const y = obj(obj(raw)?.yeniden_esleme)
  if (!y) return null
  const alanlar = arr(y.fark).flatMap((f): FarkAlan[] => {
    const fo = obj(f)
    const alan = str(fo?.alan)
    const tablo = str(fo?.tablo)
    if (!fo || !alan || !tablo) return []
    return [
      {
        tablo,
        alan,
        duzey: str(fo.duzey),
        para: fo.para === true,
        onceSutun: str(fo.once_sutun),
        sonraSutun: str(fo.sonra_sutun),
        degisecek: num(fo.degisecek) ?? 0,
        bosalacak: num(fo.bosalacak) ?? 0,
        dolacak: num(fo.dolacak) ?? 0,
        ornekler: arr(fo.ornekler).flatMap((o) => {
          const oo = obj(o)
          return oo ? [{ anahtar: anahtarMetni(oo.anahtar), once: oo.once, sonra: oo.sonra }] : []
        }),
      },
    ]
  })
  const t = obj(y.toplam)
  const toplam =
    t && num(t.degisecek) !== null && num(t.bosalacak) !== null && num(t.dolacak) !== null
      ? { degisecek: num(t.degisecek)!, bosalacak: num(t.bosalacak)!, dolacak: num(t.dolacak)! }
      : null
  return {
    kaynakRunId: num(y.kaynak_run_id),
    alanlar,
    toplam,
    degisiklikYok: typeof y.degisiklik_yok === 'boolean' ? y.degisiklik_yok : null,
    yalnizEsleme: y.yalniz_esleme_duzeltildi === true || obj(raw)?.yalniz_esleme_duzeltildi === true,
    temizlenmedi: Array.isArray(y.temizlenmedi)
      ? y.temizlenmedi.flatMap((x) => {
          const xo = obj(x)
          const alan = str(xo?.alan)
          return xo && alan
            ? [{ tablo: str(xo.tablo) ?? '', duzey: str(xo.duzey), alan, kaynakSutun: str(xo.kaynak_sutun), kayit: num(xo.kayit), not: str(xo.not) }]
            : []
        })
      : null,
    dokunulmayanSatir: num(y.dokunulmayan_satir),
    dokunulmayanYuklemeler: Array.isArray(y.dokunulmayan_yuklemeler) ? y.dokunulmayan_yuklemeler.flatMap((v) => num(v) ?? []) : null,
    bulunamayanSatir: num(y.bulunamayan_satir),
    uyusmayanSatir: num(y.uyusmayan_satir),
    kalem: sayiCifti(y.kalem_sayisi),
    teklif: sayiCifti(y.teklif_sayisi),
  }
}

/** Serbest alan anahtarı ("alan:proje") → görünen ad; tanınan alanda null. */
export const serbestAd = (alan: string): string | null => (alan.startsWith('alan:') ? alan.slice(5) : null)

/** Örnek hücre metni: boş değer "boş", sayı Türkçe biçim. */
export function hucre(v: unknown): { metin: string; bos: boolean } {
  if (v === null || v === undefined || (typeof v === 'string' && !v.trim())) return { metin: 'boş', bos: true }
  if (typeof v === 'number') return { metin: new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 6 }).format(v), bos: false }
  return { metin: typeof v === 'object' ? JSON.stringify(v) : String(v), bos: false }
}

/** Kaç alanın eşlemesi değişti (eski ↔ yeni; eşlenmemiş = null). */
export function degisenEsleme(eski: Record<string, number | null> | null, yeni: Record<string, number>): string[] {
  const e = eski ?? {}
  const anahtar = new Set([...Object.keys(e), ...Object.keys(yeni)])
  return [...anahtar].filter((k) => (e[k] ?? null) !== (yeni[k] ?? null)).sort()
}

/**
 * "Yeniden hesaplanacak" listesi — alan → analiz eşlemesi Mesaj 11 "ne açar" verisinden (SIPARIS_ALAN_ACAR, TEK kaynak).
 * Veri türünde "ne açar" bilgisi yoksa null (ekran "bilgi yok" der; liste uydurulmaz).
 */
export function yenidenHesaplanacak(dataType: string, alanlar: string[]): string[] | null {
  if (guncelTur(dataType) !== 'orders') return null
  const out: string[] = []
  for (const a of alanlar) {
    const t = SIPARIS_ALAN_ACAR[a]
    if (t && !out.includes(t)) out.push(t)
  }
  return out
}

/** 422 anahtar sütunu değişti: hangi alan hangi sütundan hangisine (T11E d). Başka hata ise null. */
export interface AnahtarDegisimi {
  mesaj: string
  degisen: { alan: string; etiket: string; onceSutun: string | null; sonraSutun: string | null }[]
}
export function parseAnahtar(detail: unknown): AnahtarDegisimi | null {
  const d = obj(detail)
  if (!d || !Array.isArray(d.degisen)) return null
  return {
    mesaj: str(d.mesaj) ?? '',
    degisen: d.degisen.flatMap((x) => {
      const xo = obj(x)
      const alan = str(xo?.alan)
      return xo && alan ? [{ alan, etiket: str(xo.etiket) ?? alan, onceSutun: str(xo.once_sutun), sonraSutun: str(xo.sonra_sutun) }] : []
    }),
  }
}
