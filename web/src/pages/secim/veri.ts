/**
 * Seçim · Karşılaştır · Toplu analiz · Kayıtlı listeler (Tur 14C, mesaj12) — yanıt ayrıştırıcıları ve biçimleyiciler.
 * Uçlar Tur 14B: /api/karsilastir/{urun,tedarikci,kalem,teklif} · /api/secim/analiz · /api/listeler.
 * KURAL: "en iyi / en kötü / en büyük fırsat" işareti YALNIZ sunucunun `isaret` alanından gelir; burada hesaplanmaz.
 * Tek istisna GÖRÜNÜM kuralıdır (Tur 18E3, `satirHucreleri`): ekranda aynı yazan değerler aynı işareti taşır; "en iyi"
 * ile "en kötü" aynı yazıyorsa satırda iyi/kötü işareti YOK (sunucu 2 ondalıkla ayırır, ekran 1 ondalık gösterir).
 */
import { COMPARE_PATTERNS, fmtAmount, fmtDate, fmtDec, fmtInt, fmtPct, isNum, type CompareCell, type CompareMark, type ComparePattern } from '../../ui'
import { KARSILASTIR_EN_AZ, KARSILASTIR_EN_COK, type KarsilastirHedef } from '../../drawer/drawerState'

export { KARSILASTIR_EN_AZ, KARSILASTIR_EN_COK }
/** Toplu analiz ve kayıtlı liste sınırı (sunucu SECIM_EN_COK). */
export const SECIM_EN_COK = 1000
export const LISTE_TURLERI = ['urun', 'tedarikci', 'siparis', 'kalem'] as const
export type ListeTur = (typeof LISTE_TURLERI)[number]
export type SecimTur = ListeTur | 'teklif'
/** Kayıtlı liste türleri (Tur 19B): teklif listesi grup ANAHTARI (metin) tutar, diğerleri kayıt kimliği. */
export const KAYITLI_LISTE_TURLERI = [...LISTE_TURLERI, 'teklif'] as const

export const TUR_BIRIM: Record<SecimTur, string> = { urun: 'ürün', tedarikci: 'tedarikçi', siparis: 'sipariş', kalem: 'kalem', teklif: 'teklif grubu' }
/** Seçimin kaynak sayfası (kapsamı kaldır / listeler için geri dönüş). */
export const TUR_SAYFA: Record<SecimTur, string> = { urun: '/urunler', tedarikci: '/tedarikciler', siparis: '/siparisler', kalem: '/siparisler?gorunum=kalem', teklif: '/teklifler' }
export const TUR_SAYFA_ADI: Record<SecimTur, string> = { urun: 'Ürünler', tedarikci: 'Tedarikçiler', siparis: 'Siparişler', kalem: 'Siparişler', teklif: 'Teklifler' }

const rec = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)
const num = (v: unknown): number | null => (isNum(v) ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v : null)
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])

// ── Karşılaştır eylemi: 2–6 dışında kapalı + neden ─────────────────────────────

export function karsilastirNedeni(n: number, hedef: SecimTur | null): string | null {
  if (hedef === null) return 'Bu görünümde karşılaştırma yok — kalem görünümüne geçin'
  if (n < KARSILASTIR_EN_AZ) return `Karşılaştırma için en az ${KARSILASTIR_EN_AZ} kayıt seçin`
  if (n > KARSILASTIR_EN_COK) return `Karşılaştırma en çok ${KARSILASTIR_EN_COK} kayıt`
  return null
}

export function topluAnalizNedeni(n: number, tur: SecimTur): string | null {
  if (tur === 'teklif') return 'Teklif gruplarında toplu analiz yok'
  if (n > SECIM_EN_COK) return `Toplu analiz en çok ${fmtInt(SECIM_EN_COK)} kayıt`
  return null
}

/** Toplu analiz adresi: kimlikler ya da kayıtlı liste. */
export function topluAnalizYolu(tur: ListeTur, ids: readonly (string | number)[]): string {
  const sp = new URLSearchParams({ tur, id: ids.join(',') })
  return `/toplu-analiz?${sp.toString()}`
}
export function listeAnalizYolu(listeId: number): string {
  return `/toplu-analiz?liste=${listeId}`
}

/** Mevcut uçlara seçim kapsamı (`?secim=tedarikci:1|2`) — yalnız tedarikçi ve sipariş (14B: ürün/kalem 400). */
export function secimParam(tur: 'tedarikci' | 'siparis', ids: readonly (string | number)[]): string {
  return `${tur}:${ids.join('|')}`
}

// ── Karşılaştır yanıtı ────────────────────────────────────────────────────────

export interface KSutun {
  id: string | null
  baslik: string | null
  alt: string | null
  bulunamadi: boolean
  tedarikci: string | null
  siparisId: number | null
}
export interface KHucre {
  deger: unknown
  dayanak: string | null
  isaret: CompareMark
  not: string | null
  ek: Record<string, unknown>
}
export type KSatir = { grup: string } | { anahtar: string; etiket: string; isaretli: boolean; degerler: KHucre[] }
export interface KSeri {
  id: string
  alim: number | null
  aylik: { ay: string; fiyat: number | null }[]
}
export interface KFiyatPaneli {
  paraBirimi: string
  birim: string | null
  seriler: KSeri[]
}
export interface KOrtakUrunler {
  hepsinde: number | null
  enAzIki: number | null
  ciftler: { a: number; b: number; ortak: number }[]
  satirlar: { urunId: number | null; urun: string | null; paraBirimi: string | null; birim: string | null; satan: number | null; fiyatlar: KHucre[] }[]
  toplamSatir: number | null
}
/** Tur 37-A: ortak ürün aylık fiyat endeksi (tedarikçi başına seri, ortak sepet). null değer = o ay veri yok. */
export interface KOrtakEndeks {
  aylar: string[]
  etiketler: string[]
  sepetUrun: number | null
  seriler: { id: string; degerler: (number | null)[]; durum: string | null; degisimPct: number | null; tutarBilinmeyenCift: number | null }[]
  neden: string | null
  kural: string | null
  /** kur yok: TL ağırlığı bilinmeyen, endekse girmeyen ürün çifti (sunucu toplamı) */
  tutarBilinmeyenCift: number | null
}
export interface Karsilastirma {
  tur: string
  sutunlar: KSutun[]
  satirlar: KSatir[]
  fiyatSerileri: KFiyatPaneli[]
  ortak: KOrtakUrunler | null
  ortakEndeks: KOrtakEndeks | null
  basis: Record<string, unknown>
}

/** Seri boyu ay sayısıyla aynı değilse (bozuk yanıt) seri atılır — eksik ay 0'a çevrilmez. */
export function parseOrtakEndeks(v: unknown): KOrtakEndeks | null {
  const o = rec(v)
  if (!o) return null
  const aylar = arr(o.aylar).filter((a): a is string => typeof a === 'string')
  const etiketler = arr(o.etiketler).filter((a): a is string => typeof a === 'string')
  return {
    aylar,
    etiketler: etiketler.length === aylar.length ? etiketler : aylar,
    sepetUrun: num(o.sepet_urun),
    seriler: arr(o.seriler)
      .map((x) => {
        const s = rec(x) ?? {}
        return { id: String(s.id ?? ''), degerler: arr(s.degerler).map((d) => num(d)), durum: str(s.durum), degisimPct: num(s.degisim_pct), tutarBilinmeyenCift: num(s.tutar_bilinmeyen_cift) }
      })
      .filter((s) => s.degerler.length === aylar.length),
    neden: str(o.neden),
    kural: str(o.kural),
    tutarBilinmeyenCift: num(o.tutar_bilinmeyen_cift),
  }
}

/** Sunucunun işaret adı → ızgara işareti. Bilinmeyen/boş → işaretsiz (arayüz tahmin etmez). */
export function isaretCevir(v: unknown): CompareMark {
  return v === 'en_iyi' ? 'best' : v === 'en_kotu' ? 'worst' : v === 'en_buyuk_firsat' ? 'opportunity' : ''
}

function parseHucre(v: unknown): KHucre {
  const o = rec(v) ?? {}
  const { deger, dayanak, isaret, not, ...ek } = o
  return { deger: deger ?? null, dayanak: str(dayanak), isaret: isaretCevir(isaret), not: str(not), ek }
}

export function parseKarsilastirma(raw: unknown): Karsilastirma | null {
  const o = rec(raw)
  if (!o) return null
  const sutunlar = arr(o.sutunlar).map((s) => {
    const r = rec(s) ?? {}
    return {
      id: r.id === null || r.id === undefined ? null : String(r.id),
      baslik: str(r.baslik),
      alt: str(r.alt),
      bulunamadi: r.bulunamadi === true,
      tedarikci: str(r.tedarikci),
      siparisId: num(r.siparis_id),
    }
  })
  const satirlar: KSatir[] = arr(o.satirlar).map((s) => {
    const r = rec(s) ?? {}
    if (typeof r.grup === 'string') return { grup: r.grup }
    return { anahtar: String(r.anahtar ?? ''), etiket: str(r.etiket) ?? String(r.anahtar ?? ''), isaretli: r.isaretli === true, degerler: arr(r.degerler).map(parseHucre) }
  })
  const fiyatSerileri = arr(o.fiyat_serileri).map((p) => {
    const r = rec(p) ?? {}
    return {
      paraBirimi: str(r.para_birimi) ?? '—',
      birim: str(r.birim),
      seriler: arr(r.seriler).map((x) => {
        const s = rec(x) ?? {}
        return { id: String(s.id ?? ''), alim: num(s.alim), aylik: arr(s.aylik).map((a) => ({ ay: String(rec(a)?.ay ?? ''), fiyat: num(rec(a)?.fiyat) })) }
      }),
    }
  })
  const ou = rec(o.ortak_urunler)
  const ortak: KOrtakUrunler | null = ou
    ? {
        hepsinde: num(ou.hepsinde),
        enAzIki: num(ou.en_az_iki),
        ciftler: arr(ou.ciftler).map((c) => ({ a: num(rec(c)?.a) ?? 0, b: num(rec(c)?.b) ?? 0, ortak: num(rec(c)?.ortak_urun) ?? 0 })),
        satirlar: arr(ou.satirlar).map((x) => {
          const r = rec(x) ?? {}
          return { urunId: num(r.urun_id), urun: str(r.urun), paraBirimi: str(r.para_birimi), birim: str(r.birim), satan: num(r.satan), fiyatlar: arr(r.fiyatlar).map(parseHucre) }
        }),
        toplamSatir: num(ou.toplam_satir),
      }
    : null
  return { tur: String(o.tur ?? ''), sutunlar, satirlar, fiyatSerileri, ortak, ortakEndeks: parseOrtakEndeks(o.ortak_endeks), basis: rec(o.basis) ?? {} }
}

export const HARFLER = ['A', 'B', 'C', 'D', 'E', 'F'] as const
export function sutunDeseni(i: number): ComparePattern {
  return COMPARE_PATTERNS[i % COMPARE_PATTERNS.length]!
}

/** Birim fiyat: küçük değer 0,00'a yuvarlanıp yok gibi görünmesin diye basamak değere göre (en çok 4). */
export function fiyatMetni(v: unknown): string | null {
  if (!isNum(v)) return null
  const a = Math.abs(v)
  return fmtDec(v, a === 0 || a >= 1 ? 2 : a >= 0.1 ? 3 : 4)
}
const birimli = (pb: unknown, birim: unknown) => [str(pb), str(birim)].filter(Boolean).join(' / ')

function riskMetni(v: unknown): string | null {
  const xs = arr(v)
    .map((x) => (typeof x === 'string' ? x : str(rec(x)?.etiket) ?? str(rec(x)?.label) ?? str(rec(x)?.text)))
    .filter((x): x is string => !!x)
  return xs.length ? xs.join(' · ') : null
}

/**
 * Sunucu hücresi → ızgara hücresi. Değer biçimi satır anahtarına göre; işaret sunucudan AYNEN.
 * deger null → value null + sunucunun notu ("veri yok", "tek teklif", "bulunamadı"…) — asla 0.
 */
/** Teklif grubunun fazla ödenen (tasarruf) hesaplanamama nedeni — sunucu kodu (app/routers/quotes.py `overpaid_status`)
 *  → ekranda okunur metin. Kod sunucuda aynen kalır; yalnız gösterim çevrilir (Teklifler + Karşılaştır tek kaynak). */
export const TEKLIF_NEDENI: Readonly<Record<string, string>> = {
  computed: 'Hesaplandı',
  no_order: 'siparişe bağlantı yok',
  evrak_disi: 'evrak dışı',
  yetki_disi: 'siparişe döndü · yetki dışı',
  split_order: 'sipariş birden çok tedarikçiye bölünmüş',
  winner_not_quoted: 'kazananın teklifi yok',
  winner_ambiguous: 'kazanan belirsiz',
  no_competition: 'rekabet yok (karşılaştırılabilir rakip teklifi yok)',
  price_basis_mismatch: 'fiyat birimi uyuşmuyor',
  scale_suspect: 'olası 10× birim farkı',
  no_quantity: 'sipariş miktarı yok',
  no_comparable_quote: 'karşılaştırılabilir teklif yok',
}

export function hucreCevir(anahtar: string, h: KHucre): CompareCell {
  const e = h.ek
  const base = { mark: h.isaret }
  if (h.deger === null || h.deger === undefined || (Array.isArray(h.deger) && h.deger.length === 0)) {
    // Tur 47-C: Karşılaştır › teklif "Tasarruf" hücresi ham durum kodu (no_order / evrak_disi …) yazıyordu
    const not = anahtar === 'tasarruf' && h.not ? (TEKLIF_NEDENI[h.not] ?? h.not) : h.not
    return { value: null, empty: not ?? 'veri yok', sub: h.not && h.dayanak && h.not !== 'bulunamadı' ? h.dayanak : undefined }
  }
  const d = h.deger
  const dayanak = h.dayanak ?? undefined
  switch (anahtar) {
    case 'harcama_try': {
      const ky = num(e.kur_yok)
      return { ...base, value: fmtAmount(d), sub: [dayanak, ky ? `kur yok ${fmtInt(ky)} kalem` : null].filter(Boolean).join(' · ') }
    }
    case 'siparis':
    case 'teklif_sayisi':
    case 'acik_kalem':
    case 'gecikme':
      return { ...base, value: fmtInt(d), sub: [dayanak, h.not].filter(Boolean).join(' · ') || undefined }
    case 'tedarikci_sayisi':
      return { ...base, value: fmtInt(d), sub: e.tek_kaynak ? 'tek kaynak' : dayanak }
    case 'son_fiyat': {
      const tl = num(e.tl_karsiligi)
      const alt = [fmtDate(e.tarih), tl !== null ? `kurla ${fiyatMetni(tl)} TL` : null, e.karsilastirilamaz ? 'birim karışık' : null].filter(Boolean).join(' · ')
      return { ...base, value: `${fiyatMetni(d)} ${birimli(e.para_birimi, e.birim)}`, sub: alt || dayanak }
    }
    case 'degisim_12_ay':
    case 'ortalamaya_gore':
      return { ...base, value: fmtPct(d, { signed: true }), sub: [dayanak, num(e.ortalama) !== null ? `ortalama ${fiyatMetni(e.ortalama)}` : null].filter(Boolean).join(' · ') || undefined }
    case 'en_ucuz_tedarikci':
      return { ...base, value: `${fiyatMetni(d)} ${birimli(e.para_birimi, e.birim)}`.trim(), sub: str(e.tedarikci) ?? dayanak }
    case 'tasarruf': {
      const diger = rec(e.diger_para_birimleri)
      const dg = diger ? Object.entries(diger).map(([c, v]) => `${fmtAmount(v)} ${c}`).join(' · ') : null
      return { ...base, value: `${fmtAmount(d)} ${str(e.para_birimi) ?? ''}`.trim(), sub: [dayanak, dg ? `ayrıca ${dg}` : null].filter(Boolean).join(' · ') || undefined }
    }
    case 'risk':
      return { ...base, value: riskMetni(d) ?? '—', plain: true, sub: dayanak }
    case 'pay':
    case 'otif':
    case 'zamaninda':
      return { ...base, value: fmtPct(d), sub: [dayanak, num(e.teslim_durumu_bos) ? `teslim durumu boş ${fmtInt(e.teslim_durumu_bos)}` : null].filter(Boolean).join(' · ') || undefined }
    case 'karne':
      return { ...base, value: `${fmtOne1(d)}${num(e.sira) !== null ? ` · ${fmtInt(e.sira)}. sıra` : ''}`, sub: dayanak }
    case 'talep_onay_gun':
    case 'onay_teslim_gun':
      return { ...base, value: `${fmtInt(d)} gün`, sub: dayanak }
    case 'birim_fiyat':
      return { ...base, value: `${fiyatMetni(d)} ${birimli(e.para_birimi, e.birim)}`.trim(), sub: dayanak }
    case 'fiyat_araligi':
      return {
        ...base,
        value: `${fiyatMetni(e.en_ucuz)} – ${fiyatMetni(e.en_pahali)} ${str(e.para_birimi) ?? ''}`.trim(),
        sub: `${fmtPct(d)} fark`,
      }
    case 'secilen':
      return { ...base, value: `${fiyatMetni(d)} ${str(e.para_birimi) ?? ''}`.trim(), sub: [str(e.tedarikci), e.en_ucuz_secildi === true ? 'en ucuz seçildi' : null].filter(Boolean).join(' · ') || dayanak }
    case 'secilen_eksi_en_ucuz': {
      const m = num(e.miktar)
      const t = num(e.tutar)
      return {
        ...base,
        value: `${fmtSigned2(d)} ${str(e.para_birimi) ?? ''}`.trim(),
        sub: m !== null && t !== null ? `× ${fmtInt(m)} = ${fmtAmount(t)} ${str(e.para_birimi) ?? ''}`.trim() : dayanak,
      }
    }
    case 'teslim': {
      const m = num(e.miktar)
      const t = num(e.teslim_alinan)
      return { ...base, value: String(d), plain: true, sub: m !== null && t !== null ? `${fmtInt(t)} / ${fmtInt(m)}` : dayanak }
    }
    default:
      return { ...base, value: isNum(d) ? (fmtDec(d, Number.isInteger(d) ? 0 : 2) ?? '') : typeof d === 'string' ? d : null, plain: typeof d === 'string', empty: 'veri yok', sub: dayanak }
  }
}

/**
 * Satırın hücreleri (Tur 18E3): `hucreCevir` + görünen değer kuralı. İşaret sunucudan gelir; ekran ise değeri
 * yuvarlayarak yazar (ör. %89,04 ve %88,96 → ikisi de "%89,0"). Kural:
 * 1) "en iyi" ile "en kötü" hücrelerinden biri aynı görünen değeri paylaşıyorsa satırda iyi/kötü işareti kalmaz
 *    (fark ekranda yok — biri iyi biri kötü görünemez).
 * 2) Aksi hâlde işaretli bir hücreyle aynı görünen değeri (aynı birimle) taşıyan işaretsiz hücre aynı işareti alır
 *    (sunucunun "eşitler aynı işareti alır" kuralının ekran karşılığı). Değersiz hücre işaret almaz.
 */
export function satirHucreleri(anahtar: string, degerler: KHucre[]): CompareCell[] {
  const hucreler = degerler.map((h) => hucreCevir(anahtar, h))
  const metin = (c: CompareCell) => (c.value === null || c.value === undefined ? null : String(c.value))
  const gorunen = (m: CompareMark) => new Set(hucreler.filter((c) => c.mark === m).map(metin).filter((x): x is string => x !== null))
  const iyi = gorunen('best')
  const kotu = gorunen('worst')
  if ([...iyi].some((x) => kotu.has(x))) {
    return hucreler.map((c) => (c.mark === 'best' || c.mark === 'worst' ? { ...c, mark: '' } : c))
  }
  const firsat = gorunen('opportunity')
  return hucreler.map((c) => {
    const m = metin(c)
    if (c.mark || m === null) return c
    const mark: CompareMark = iyi.has(m) ? 'best' : kotu.has(m) ? 'worst' : firsat.has(m) ? 'opportunity' : ''
    return mark ? { ...c, mark } : c
  })
}

function fmtOne1(v: unknown): string {
  return isNum(v) ? (fmtDec(v, Number.isInteger(v) ? 0 : 1) ?? '') : String(v)
}
function fmtSigned2(v: unknown): string {
  if (!isNum(v)) return String(v)
  const b = fmtDec(Math.abs(v), 2) ?? ''
  return v > 0 ? `+${b}` : v < 0 ? `−${b}` : b
}

/** Tedarikçi 6 ay eğilimi: hücre değeri dizi (ayrı çizim; dizi hücresi `hucreCevir`e girmez). */
export function egilimDegerleri(h: KHucre): (number | null)[] {
  return arr(h.deger).map((x) => num(rec(x)?.spend))
}

// ── Toplu analiz yanıtı ──────────────────────────────────────────────────────

export interface TopluAnaliz {
  kapsam: { tur: string; secilen: number | null; bulunamayan: number | null; gorunen: number | null; suzgecte: number | null; suzgecDisi: number | null; not: string | null }
  ozet: { harcamaTry: number | null; kurYokKalem: number | null; siparis: number | null; kalem: number | null; tedarikci: number | null; tasarruf: Record<string, number> | null; tasarrufUrun: number | null; tasarrufKapsamDisi: string | null }
  egilim: { ay: string; harcamaTry: number | null; siparis: number | null; kurYok: number | null }[]
  yogunlasma: { ilk: { id: number | null; ad: string | null; harcamaTry: number | null; payPct: number | null }[]; diger: { tedarikci: number | null; harcamaTry: number | null; payPct: number | null }; tedarikcisiz: { harcamaTry: number | null; payPct: number | null }; harcamasizTedarikci: number | null; genelIlkPayPct: number | null }
  fiyat: { medyanPct: number | null; hesaplanan: number | null; hesaplanamayan: number | null; alimsiz: number | null; genelMedyanPct: number | null; enCokArtan: { id: number | null; urun: string | null; pct: number | null; alim: number | null; paraBirimi: string | null; birim: string | null }[] }
  risk: { tekKaynakUrun: number | null; gecikmisKalem: number | null; gecikmisTedarikci: number | null; pahaliKalem: number | null; pahaliEtkiTry: number | null; kurYokKalem: number | null }
  genel: { harcamaTry: number | null; kalem: number | null }
  basis: Record<string, unknown>
}

export function parseTopluAnaliz(raw: unknown): TopluAnaliz | null {
  const o = rec(raw)
  if (!o) return null
  const k = rec(o.kapsam) ?? {}
  const oz = rec(o.ozet) ?? {}
  const ts = rec(oz.tasarruf) ?? {}
  const tpb = rec(ts.para_birimi)
  const y = rec(o.yogunlasma) ?? {}
  const yd = rec(y.diger) ?? {}
  const yb = rec(y.tedarikcisiz) ?? {}
  const f = rec(o.fiyat_degisimi) ?? {}
  const r = rec(o.risk) ?? {}
  const pah = rec(r.onceki_alima_gore_pahali) ?? {}
  const g = rec(o.genel) ?? {}
  return {
    kapsam: { tur: String(k.tur ?? ''), secilen: num(k.secilen), bulunamayan: num(k.bulunamayan), gorunen: num(k.gorunen), suzgecte: num(k.suzgecte), suzgecDisi: num(k.suzgec_disi), not: str(k.not) },
    ozet: {
      harcamaTry: num(oz.harcama_try),
      kurYokKalem: num(oz.kur_yok_kalem),
      siparis: num(oz.siparis),
      kalem: num(oz.kalem),
      tedarikci: num(oz.tedarikci),
      tasarruf: tpb ? Object.fromEntries(Object.entries(tpb).filter(([, v]) => isNum(v)) as [string, number][]) : null,
      tasarrufUrun: num(ts.urun),
      tasarrufKapsamDisi: str(ts.kapsam_disi),
    },
    egilim: arr(o.egilim).map((x) => {
      const e = rec(x) ?? {}
      return { ay: String(e.ay ?? ''), harcamaTry: num(e.harcama_try), siparis: num(e.siparis), kurYok: num(e.kur_yok_kalem) }
    }),
    yogunlasma: {
      ilk: arr(y.ilk).map((x) => {
        const e = rec(x) ?? {}
        return { id: num(e.tedarikci_id), ad: str(e.tedarikci), harcamaTry: num(e.harcama_try), payPct: num(e.pay_pct) }
      }),
      diger: { tedarikci: num(yd.tedarikci), harcamaTry: num(yd.harcama_try), payPct: num(yd.pay_pct) },
      tedarikcisiz: { harcamaTry: num(yb.harcama_try), payPct: num(yb.pay_pct) },
      harcamasizTedarikci: num(y.harcamasiz_tedarikci),
      genelIlkPayPct: num(y.genel_ilk_pay_pct),
    },
    fiyat: {
      medyanPct: num(f.medyan_pct),
      hesaplanan: num(f.hesaplanan_urun),
      hesaplanamayan: num(f.hesaplanamayan_urun),
      alimsiz: num(f.alimsiz_urun),
      genelMedyanPct: num(f.genel_medyan_pct),
      enCokArtan: arr(f.en_cok_artan).map((x) => {
        const e = rec(x) ?? {}
        return { id: num(e.urun_id), urun: str(e.urun), pct: num(e.pct), alim: num(e.alim), paraBirimi: str(e.para_birimi), birim: str(e.birim) }
      }),
    },
    risk: {
      tekKaynakUrun: num(r.tek_kaynak_urun),
      gecikmisKalem: num(r.gecikmis_kalem),
      gecikmisTedarikci: num(r.gecikmis_tedarikci),
      pahaliKalem: num(pah.kalem),
      pahaliEtkiTry: num(pah.etki_try),
      kurYokKalem: num(r.kur_yok_kalem),
    },
    genel: { harcamaTry: num(g.harcama_try), kalem: num(g.kalem) },
    basis: rec(o.basis) ?? {},
  }
}

// ── Kayıtlı listeler ─────────────────────────────────────────────────────────

export interface KayitliListe {
  id: number
  ad: string
  tur: SecimTur
  olusturma: string | null
  kayit: number | null
  silinen: number | null
}
export interface AcikListe extends KayitliListe {
  kayitIds: number[]
  /** Teklif listesinde görünen grup anahtarları (Tur 19B); diğer türlerde boş */
  anahtarlar: string[]
}

function listeTur(v: unknown): SecimTur | null {
  return (KAYITLI_LISTE_TURLERI as readonly string[]).includes(String(v)) ? (v as SecimTur) : null
}

function parseListe(v: unknown): KayitliListe | null {
  const r = rec(v)
  const id = num(r?.id)
  const tur = listeTur(r?.tur)
  if (!r || id === null || !tur) return null
  return { id, ad: str(r.ad) ?? `Liste ${id}`, tur, olusturma: str(r.olusturma), kayit: num(r.kayit), silinen: num(r.silinen) }
}

export function parseListeler(raw: unknown): KayitliListe[] {
  return arr(rec(raw)?.data)
    .map(parseListe)
    .filter((x): x is KayitliListe => x !== null)
}

export function parseAcikListe(raw: unknown): AcikListe | null {
  const l = parseListe(raw)
  if (!l) return null
  return { ...l, kayitIds: arr(rec(raw)?.kayit_ids).filter(isNum), anahtarlar: arr(rec(raw)?.anahtarlar).filter((x): x is string => typeof x === 'string' && x !== '') }
}

export type { KarsilastirHedef }
