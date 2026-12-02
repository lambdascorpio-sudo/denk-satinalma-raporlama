/**
 * Tur 25A (Mesaj 19) — eşleme doğrudan ızgarada: saf kurallar.
 *   Hücre denetimi yalnız örnek satırlarda (≤200) ve SEÇİLEN ALANIN TÜRÜNDEN: kural tablosu istemcide, alan türü veri türü
 *   tablosundan (`kind`) gelir; sunucu vermediyse sütunun çoğunluk türünden (kimlik kartı) ve bu açıkça söylenir.
 *   ERP/şirkete özel sabit yok: yer tutucu tarih sunucunun saptadığı değerdir (kodda yıl yok).
 * Pano yalan söylemez: boş hücre hata sayılmaz (doluluk ayrı ölçülür); tüm dosyanın sayısı kimlik kartı + sağlamadadır.
 */
import type { SutunKartiVerisi } from '../../api/sihirbaz'

export type AlanTuru = 'tarih' | 'sayi' | 'metin'

/** Veri türü tablosundaki `kind` → kural türü. Bilinmeyen tür denetlenmez (null). */
export function turuCoz(kind: unknown): AlanTuru | null {
  if (typeof kind !== 'string') return null
  const k = kind.toLowerCase()
  if (k === 'date' || k === 'datetime' || k === 'tarih') return 'tarih'
  if (['number', 'numeric', 'int', 'integer', 'float', 'decimal', 'money', 'sayi'].includes(k)) return 'sayi'
  if (k === 'text' || k === 'string' || k === 'metin') return 'metin'
  return null
}

/** Alanın kural türü: önce veri türü tablosu; yoksa sütunun çoğunluk türü (kart). Kaynak ipucunda söylenir. */
export function alanTuruCoz(
  alan: { tur?: AlanTuru | null } | null | undefined,
  kart: Pick<SutunKartiVerisi, 'min' | 'max' | 'tarihAraligi'> | null,
): { tur: AlanTuru; kaynak: 'alan' | 'sutun' } | null {
  if (alan?.tur) return { tur: alan.tur, kaynak: 'alan' }
  if (!kart) return null
  if (kart.tarihAraligi && (kart.tarihAraligi.min || kart.tarihAraligi.max)) return { tur: 'tarih', kaynak: 'sutun' }
  if (kart.min !== null && kart.max !== null) return { tur: 'sayi', kaynak: 'sutun' }
  return null
}

const iki = (n: number) => String(n).padStart(2, '0')
function gecerli(y: number, m: number, d: number): string | null {
  if (m < 1 || m > 12 || d < 1 || d > 31 || y < 1000 || y > 9999) return null
  const t = new Date(Date.UTC(y, m - 1, d))
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d ? `${y}-${iki(m)}-${iki(d)}` : null
}

/** Tarih okunur mu → ISO gün (yyyy-mm-dd) ya da null. ISO · gün.ay.yıl (/ - .) · Excel seri sayısı. */
export function tarihOkunur(v: string): string | null {
  const s = v.trim()
  let m = /^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ][\d:.]+Z?)?$/.exec(s)
  if (m) return gecerli(+m[1]!, +m[2]!, +m[3]!)
  m = /^(\d{1,2})[./-](\d{1,2})[./-](\d{2}|\d{4})(?: [\d:.]+)?$/.exec(s)
  if (m) {
    const y = m[3]!.length === 2 ? 2000 + +m[3]! : +m[3]!
    return gecerli(y, +m[2]!, +m[1]!)
  }
  if (/^\d{4,5}(?:\.0+)?$/.test(s)) {
    const n = Math.floor(Number(s))
    if (n >= 1 && n <= 2958465) {
      const t = new Date(Date.UTC(1899, 11, 30) + n * 86400000)
      return `${t.getUTCFullYear()}-${iki(t.getUTCMonth() + 1)}-${iki(t.getUTCDate())}`
    }
  }
  return null
}

/** Sayı okunur mu: eksi, binlik/ondalık ayırıcı, yüzde; başta/sonda tek kelimelik birim ya da para birimi eki. */
export function sayiOkunur(v: string): boolean {
  let s = v.trim().replace(/\u00a0/g, ' ')
  s = s.replace(/^[\p{L}$€£₺]{1,6}\s*/u, '').replace(/\s*[\p{L}$€£₺.]{1,8}$/u, '')
  s = s.replace(/^%\s*/, '').replace(/\s*%$/, '').replace(/\s/g, '')
  return /^[-+]?(?:\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,]\d+)?$/.test(s) || /^[-+]?[.,]\d+$/.test(s)
}

/**
 * Kural tablosu (alan türü → hücre denetimi). Yer tutucular sunucunun saptadığı tarih değerleridir (ISO).
 * Döner: nedeni (ipucunda gösterilir) ya da null. Boş hücre hata değildir.
 */
export const HUCRE_KURALLARI: Record<AlanTuru, (v: string, yerTutucu: readonly string[]) => string | null> = {
  tarih: (v, yt) => {
    const iso = tarihOkunur(v)
    if (!iso) return 'tarih olarak okunamadı'
    return yt.includes(iso) ? 'boş tarih yerine konmuş olabilir (yer tutucu); hesaba girmez' : null
  },
  sayi: (v) => (sayiOkunur(v) ? null : 'sayı değil'),
  metin: () => null,
}

export function hucreNedeni(tur: AlanTuru, v: string, yerTutucu: readonly string[]): string | null {
  if (!v.trim()) return null
  return HUCRE_KURALLARI[tur](v, yerTutucu)
}

/** Seçici altındaki kaynak işareti: kayıtlı profil · öğrenilmiş · öneri · onaylandı. */
export type EslemeKaynagi = 'profil' | 'ogrenilmis' | 'oneri' | 'onay'
export const KAYNAK_METNI: Record<EslemeKaynagi, string> = { profil: 'kayıtlı profil', ogrenilmis: 'öğrenilmiş', oneri: 'öneri', onay: 'onaylandı' }

/**
 * Güven (3 kademe, nötr renk). Kullanıcının kendi onayı tam (3). Motor kararı: KESİN 3 · ÖNERİ 2 · puan (≥80 / ≥50).
 * Kayıtlı profil/öğrenilmiş: başlık birebir uyduğu için 3. Başlıksız dosyada (öneri değerlerden üretilir) en çok 2.
 */
export function guvenKademesi(a: { kaynak: EslemeKaynagi; kademe: string | null; puan: number | null; basliksiz: boolean }): 1 | 2 | 3 {
  if (a.kaynak === 'onay') return 3
  let g: 1 | 2 | 3
  if (a.kaynak === 'profil' || a.kaynak === 'ogrenilmis') g = 3
  else if (a.kademe === 'KESIN') g = 3
  else if (a.kademe === 'ONERI') g = 2
  else if (a.puan !== null) g = a.puan >= 80 ? 3 : a.puan >= 50 ? 2 : 1
  else g = 2
  return a.basliksiz && g > 2 ? 2 : g
}

export type IsaretTon = 'tehlike' | 'uyari' | 'notr'
/**
 * Seçicinin altındaki TEK işaret (yalnız gerekirse). Renk tek anlam: kırmızı = yanlış (hatalı hücre), turuncu = dikkat,
 * gri = bilgi. Eşli ve sakin sütunda işaret yok ("her şey yolunda" yazısı yok).
 * `dikkat`: eşlenmemiş dolu sütun için sunucu bir alan öneriyor/şüpheli aday gösteriyor.
 */
export function sutunIsareti(d: {
  esli: boolean
  hatali: number
  supheli: boolean
  ayniBaslik: boolean
  dolu: boolean
  saklar: boolean
  dikkat: boolean
}): { ton: IsaretTon; metin: string } | null {
  if (d.hatali > 0) return { ton: 'tehlike', metin: `${d.hatali} hücre` }
  if (d.supheli) return { ton: 'uyari', metin: 'şüpheli' }
  if (d.ayniBaslik) return { ton: 'uyari', metin: 'aynı başlık' }
  if (d.esli) return null
  if (!d.dolu) return { ton: 'notr', metin: 'boş sütun' }
  if (d.dikkat || !d.saklar) return { ton: 'uyari', metin: 'dolu, eşlenmedi' }
  return { ton: 'notr', metin: 'saklanır' }
}

export type GorunumParcasi = { tur: 'sutun'; i: number } | { tur: 'serit'; sutunlar: number[] }
/** "Açık" görünüm: eşli + şüpheli sütunlar açık; ardışık eşlenmeyenler tek şeritte toplanır. */
export function acikGorunum(n: number, esli: (i: number) => boolean, supheli: (i: number) => boolean): GorunumParcasi[] {
  const out: GorunumParcasi[] = []
  for (let i = 0; i < n; i++) {
    if (esli(i) || supheli(i)) out.push({ tur: 'sutun', i })
    else {
      const son = out[out.length - 1]
      if (son?.tur === 'serit') son.sutunlar.push(i)
      else out.push({ tur: 'serit', sutunlar: [i] })
    }
  }
  return out
}

/**
 * Eksik zorunlu alanın aday sütunu (çip tıklanınca oraya kaydırılır): motorun aday listesi > sunucunun önerisi >
 * şüpheli aday. Başka alana eşli sütun aday sayılmaz.
 */
export function adaySutun(
  alan: string,
  kullanim: Record<number, string>,
  tanima: { adaylar: { sutun: number | null }[] } | null,
  oneri: Record<string, number | null> | undefined,
  supheli: { sutun: number | null; alan: string }[],
): number | null {
  const bos = (c: number | null | undefined): c is number => c !== null && c !== undefined && kullanim[c] === undefined
  for (const a of tanima?.adaylar ?? []) if (bos(a.sutun)) return a.sutun
  const o = oneri?.[alan]
  if (bos(o)) return o
  const s = supheli.find((x) => x.alan === alan && bos(x.sutun))
  return s ? s.sutun : null
}

/** Yeniden eşlemede seçici altındaki fark çipi: "Tutar → Net Tutar". Değişmediyse null. */
export function farkCipi(onceki: Record<number, string>, simdi: Record<number, string>, i: number, ad: (k: string) => string): string | null {
  const a = onceki[i]
  const b = simdi[i]
  if ((a ?? '') === (b ?? '')) return null
  return `${a ? ad(a) : 'eşleme yok'} → ${b ? ad(b) : 'eşleme yok'}`
}

/** Kısa alan adı (seçici sütun genişliğini aşmaz; tam ad üzerine gelince): ilk kelime(ler), en çok `n` harf. */
export function kisaAd(label: string, n = 14): string {
  if (label.length <= n) return label
  const k = label.split(/[\s/(]+/).filter(Boolean)
  let s = ''
  for (const w of k) {
    if ((s ? s.length + 1 : 0) + w.length > n) break
    s = s ? `${s} ${w}` : w
  }
  return s ? `${s}…` : `${label.slice(0, n - 1)}…`
}

/**
 * Tur 25A EK: hedef alanların kaynak grupları (sıra = ekrandaki sıra). Yalnız `dosya` grubu açık başlar ve "N kaldı"
 * sayacına girer; diğer ikisi katlanmış başlar, sayaca girmez (alanın etiketi sunucudan: `kaynakNotu`).
 */
export const KAYNAK_GRUPLARI = [
  { kaynak: 'dosya', ad: 'Bu raporda beklenen' },
  { kaynak: 'baska_rapor', ad: 'Başka rapordan gelir' },
  { kaynak: 'hesaplanir', ad: 'Hesaplanır' },
] as const

/** "N kaldı": yalnız bu raporda beklenen (`dosya`) ve henüz eşlenmemiş alanlar. */
export function kalanBeklenen(fields: readonly { key: string; kaynak?: string }[], esli: (key: string) => boolean): number {
  return fields.filter((f) => (f.kaynak ?? 'dosya') === 'dosya' && !esli(f.key)).length
}

/** Paket (tür kartı → "Eşlemeyi düzelt"): türün TÜM dosyalarından örnek satır; satır başında dosya numarası ("3/12"). */
export type PaketOrnek = { lead: string; sira: number; degerler: string[] }
/**
 * Dosyaların önizleme satırlarını temsilci dosyanın sütun düzenine BAŞLIK ADIYLA hizalar (dosyalarda sütun sırası farklı
 * olabilir; başlık yoksa aynı sıra). Önizlemesi henüz gelmeyen dosya (null) atlanır, numarası korunur. Satırlar dosyalar
 * arasında sırayla dağıtılır; toplam `tavan`ı (≤200, hücre denetiminin örneği) geçmez. Tek dosyada boş döner.
 */
export function paketOrnekleri(
  basliklar: readonly string[],
  dosyalar: readonly ({ headers: readonly string[]; rows: readonly (readonly unknown[])[] } | null)[],
  tavan = 200,
): PaketOrnek[] {
  const N = dosyalar.length
  if (N < 2 || !dosyalar.some(Boolean)) return []
  const norm = (h: string) => h.trim().toLocaleLowerCase('tr-TR')
  const hizali = dosyalar.map((d) => {
    if (!d) return []
    const yer = new Map<string, number>()
    d.headers.forEach((h, i) => {
      const a = norm(h)
      if (a && !yer.has(a)) yer.set(a, i)
    })
    const idx = basliklar.map((h, i) => (norm(h) ? (yer.get(norm(h)) ?? null) : i < d.headers.length ? i : null))
    return d.rows.map((row) => idx.map((i) => (i === null ? '' : String(row[i] ?? ''))))
  })
  const out: PaketOrnek[] = []
  for (let r = 0; out.length < tavan && hizali.some((h) => r < h.length); r++)
    hizali.forEach((h, k) => {
      if (r < h.length && out.length < tavan) out.push({ lead: `${k + 1}/${N}`, sira: r + 1, degerler: h[r]! })
    })
  return out
}

/** Alanlar paneli süzgeci (karar 2026-10-04): eşlenen / boşta / zorunlu / tümü + ad araması. Eşlenen + Boşta = Tümü. */
export type AlanSuzgec = 'eslenen' | 'bosta' | 'zorunlu' | 'tumu'
type SuzAlan = { key: string; label: string; required?: boolean }
/** Süzgeç sayıları — aramadan bağımsız (segment her zaman tüm listeyi sayar). */
export function alanSayilari(fields: readonly SuzAlan[], esli: (key: string) => boolean): Record<AlanSuzgec, number> {
  const e = fields.filter((f) => esli(f.key)).length
  return { eslenen: e, bosta: fields.length - e, zorunlu: fields.filter((f) => f.required).length, tumu: fields.length }
}
/** Süzgeç + ad araması (`katla`: Türkçe büyük/küçük ve aksan duyarsız). */
export function alanSuz<F extends SuzAlan>(fields: readonly F[], esli: (key: string) => boolean, s: AlanSuzgec, ara: string, katla: (t: string) => string): F[] {
  const q = katla(ara.trim())
  return fields.filter((f) => (s === 'tumu' || (s === 'eslenen' ? esli(f.key) : s === 'bosta' ? !esli(f.key) : !!f.required)) && (!q || katla(f.label).includes(q)))
}
