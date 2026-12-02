/**
 * Açık siparişler (Tur 47-F, Mesaj 36) — veri tipleri ve ayrıştırıcılar. Sunucu: `/api/acik-siparisler/` (dört sayaç +
 * tek "açık" tanımı) · `/liste` (kuyruk listesi, sayfalı; toplamlar tüm kümeden) · `/excel`. Tanımlar sunucuda TEK yerde
 * (app/services/analytics/acik_siparis.py → metrikler). Takip notu / tedarikçiyle iletişim YOK.
 */
import { arr, bool, num, obj, str, type Obj } from '../satinalma/kapsam'

export const KUYRUKLAR = ['gelecek', 'gecikmis', 'fatura', 'baglanti'] as const
export type Kuyruk = (typeof KUYRUKLAR)[number]
export const FATURA_ALT = ['fiyat', 'miktar', 'faturasiz', 'fiyatsiz'] as const
export type FaturaAlt = (typeof FATURA_ALT)[number]
/** Tur 48-U: kuyruk 1 alt sekmeleri — Yaklaşan (Ayarlar'daki N gün, varsayılan) · Tümü (termin ≥ veri tarihi, sınırsız) ·
 * Termin yok (açık, termini boş). Açık kalem = gecikmiş ∪ Tümü ∪ Termin yok (ayrık; sunucu testi t48u). */
export const GELECEK_ALT = ['yaklasan', 'tumu', 'termin_yok'] as const
export type GelecekAlt = (typeof GELECEK_ALT)[number]
export const KURALLAR = ['a', 'b', 'c', 'd', 'e', 'f'] as const
export type Kural = (typeof KURALLAR)[number]

export const KUYRUK_ADI: Record<Kuyruk, string> = {
  gelecek: 'Gelmesi gereken',
  gecikmis: 'Gecikmiş açık',
  fatura: 'Fatura sapmaları',
  baglanti: 'Yanlış bağlanma şüphesi',
}
export const ALT_ADI: Record<FaturaAlt, string> = {
  fiyat: 'Fiyat farkı',
  miktar: 'Miktar farkı',
  faturasiz: 'Faturasız teslim',
  fiyatsiz: 'Fiyatsız faturalı',
}
export const KURAL_ADI: Record<Kural, string> = {
  a: 'Aynı fatura no',
  b: 'Aynı irsaliye no',
  c: 'Tarih sırası',
  d: 'Fiyat parmak izi',
  e: 'Gelmeden faturalı',
  f: 'Birim/tutar uyumsuz',
}

export function parseKuyruk(v: string | null): Kuyruk {
  return (KUYRUKLAR as readonly string[]).includes(v ?? '') ? (v as Kuyruk) : 'gelecek'
}
export function parseAlt(v: string | null): FaturaAlt {
  return (FATURA_ALT as readonly string[]).includes(v ?? '') ? (v as FaturaAlt) : 'fiyat'
}
export function parseGelecekAlt(v: string | null): GelecekAlt {
  return (GELECEK_ALT as readonly string[]).includes(v ?? '') ? (v as GelecekAlt) : 'yaklasan'
}
/** Alt sekme adı — Yaklaşan'da gün sayısı adın içinde (Ayarlar: termin_yaklasan_gun). */
export function gelecekAltAdi(a: GelecekAlt, gun: number | null): string {
  if (a === 'tumu') return 'Tümü'
  if (a === 'termin_yok') return 'Termin yok'
  return gun !== null ? `Yaklaşan (${gun} gün)` : 'Yaklaşan'
}
export function parseKural(v: string | null): Kural | null {
  return (KURALLAR as readonly string[]).includes(v ?? '') ? (v as Kural) : null
}
/** Varsayılan görünüm (Mesaj 36 karar 4): kuyruk 1 tedarikçiye göre gruplu, diğerleri düz. */
export function varsayilanGrupla(k: Kuyruk): boolean {
  return k === 'gelecek'
}

/** 'kilitli' termin/veri yok (kuyruk 1–2) · 'veri-yok' gereken sütun kapsamda hiç yüklenmemiş (kuyruk 3–4, Tur 47-H) ·
 * 'kapali' kural için gereken sütun yok — hepsinde sayı YOK (0 değil), sunucu `neden` verir. */
export type KuyrukDurum = 'hesaplandi' | 'kilitli' | 'kapali' | 'beklemede' | 'veri-yok'
const durum = (v: unknown): KuyrukDurum =>
  v === 'kilitli' || v === 'kapali' || v === 'beklemede' || v === 'veri-yok' ? v : 'hesaplandi'

export interface KuralOzeti {
  durum: KuyrukDurum
  sayi: number | null
  birim: string | null
  neden: string | null
  tanim: string | null
  kirilim: { tip: string | null; sayi: number | null; payda: number | null; oran: number | null; yapisal: boolean }[]
}
export interface Ozet {
  refDate: string | null
  tanim: string | null
  toleransMetni: string | null
  toleransPct: number | null
  yaklasanGun: number | null
  acik: { toplam: number | null; acik: number | null; hicGelmedi: number | null; eksik: number | null; onayYok: number | null; onayYokUyari: string | null; terminBos: number | null }
  gelecek: KuyrukOzeti
  /** Tur 48-U: kuyruk 1 alt sekmelerinin sayaçları (`gelecek` = varsayılan Yaklaşan) */
  gelecekAlt: Record<GelecekAlt, KuyrukOzeti>
  gecikmis: KuyrukOzeti
  fatura: {
    durum: KuyrukDurum
    neden: string | null
    sayi: number | null
    fazla: number | null
    eksik: number | null
    /** `sayi` = sapma sayısı (toplama girenler) · `listede` = listede görünen satır (fiyat farkında + ayrı sayılanlar) */
    alt: Record<FaturaAlt, { durum: KuyrukDurum; neden: string | null; sayi: number | null; listede: number | null; tutar: number | null; fazla: number | null; eksik: number | null }>
  }
  /** `sayi` = kural isabeti (bir kalem birden çok kurala girebilir) · `ayrikKalem` = c–f'de ayrık kalem · `anahtar` = a/b no */
  baglanti: {
    durum: KuyrukDurum
    neden: string | null
    sayi: number | null
    ayrikKalem: number | null
    anahtar: number | null
    acikKural: number | null
    kapaliKural: number | null
    kurallar: Record<Kural, KuralOzeti>
  }
}
export interface KuyrukOzeti {
  durum: KuyrukDurum
  /** kilit nedeni (sunucudan: "termin yok" · "veri yok") */
  neden: string | null
  sayi: number | null
  tutar: number | null
  tedarikci: number | null
}

function kuralOzeti(v: unknown): KuralOzeti {
  const r = obj(v) ?? {}
  return {
    durum: durum(r.durum),
    sayi: num(r.sayi),
    birim: str(r.birim),
    neden: str(r.neden),
    tanim: str(r.tanim),
    kirilim: arr(r.kirilim).map((x) => ({ tip: str(x.tip), sayi: num(x.sayi), payda: num(x.payda), oran: num(x.oran), yapisal: x.yapisal === true })),
  }
}

export function parseOzet(d: unknown): Ozet | null {
  const r = obj(d)
  if (!r) return null
  const a = obj(r.acik) ?? {}
  const k = obj(r.kuyruklar) ?? {}
  const kq = (x: unknown) => {
    const o = obj(x) ?? {}
    return { durum: durum(o.durum), neden: str(o.neden), sayi: num(o.sayi), tutar: num(o.tutar_try), tedarikci: num(o.tedarikci) }
  }
  const f = obj(k.fatura) ?? {}
  const fa = obj(f.alt) ?? {}
  const b = obj(k.baglanti) ?? {}
  const bk = obj(b.kurallar) ?? {}
  return {
    refDate: str(r.reference_date),
    tanim: str(r.tanim),
    toleransMetni: str(r.tolerans_metni),
    toleransPct: num(r.tolerans_pct),
    yaklasanGun: num(r.yaklasan_gun),
    acik: {
      toplam: num(a.toplam_kalem),
      acik: num(a.acik_kalem),
      hicGelmedi: num(a.hic_gelmedi),
      eksik: num(a.eksik),
      onayYok: num(a.onay_yok),
      onayYokUyari: str(a.onay_yok_uyari),
      terminBos: num(a.termin_bos),
    },
    gelecek: kq(k.gelecek),
    gelecekAlt: Object.fromEntries(GELECEK_ALT.map((x) => [x, kq((obj(obj(k.gelecek)?.alt) ?? {})[x])])) as Ozet['gelecekAlt'],
    gecikmis: kq(k.gecikmis),
    fatura: {
      durum: durum(f.durum),
      neden: str(f.neden),
      sayi: num(f.sayi),
      fazla: num(f.fazla_try),
      eksik: num(f.eksik_try),
      alt: Object.fromEntries(
        FATURA_ALT.map((x) => {
          const o = obj(fa[x]) ?? {}
          const sayi = num(o.sayi)
          // Tur 90-B: fiyat farkı listesinde ayrı sayılan satırlar da GÖRÜNÜR (KDV doğrulanamaz · kur farkı olabilir) —
          // sekme rozeti listede görünen satır sayısını yazar (sayaç 2.280, liste 2.357 tutarsızlığı)
          const ayri = x === 'fiyat' ? (num(o.kdv_belirsiz) ?? 0) + (num(o.kdv_tutarsiz) ?? 0) + (num(o.fatura_kur_farki) ?? 0) : 0
          return [x, { durum: durum(o.durum), neden: str(o.neden), sayi, listede: sayi === null ? null : sayi + ayri, tutar: num(o.tutar_try), fazla: num(o.fazla_try), eksik: num(o.eksik_try) }]
        }),
      ) as Ozet['fatura']['alt'],
    },
    baglanti: {
      durum: durum(b.durum),
      neden: str(b.neden),
      sayi: num(b.sayi),
      ayrikKalem: num(b.ayrik_kalem),
      anahtar: num(b.anahtar),
      acikKural: num(b.acik_kural),
      kapaliKural: num(b.kapali_kural),
      kurallar: Object.fromEntries(KURALLAR.map((x) => [x, kuralOzeti(bk[x])])) as Record<Kural, KuralOzeti>,
    },
  }
}

/** Kanıt hücresinin bir tarafı (kalem · sipariş · aday kalem · fatura). */
export interface KanitKaydi {
  tur: 'kalem' | 'siparis' | 'aday' | 'fatura'
  itemId: number | null
  orderId: number | null
  orderNo: string | null
  supplierId: number | null
  supplier: string | null
  supplierCode: string | null
  faturaNo: string | null
  faturaTarihi: string | null
  siparisTarihi: string | null
  stokGirisi: string | null
  siparisBr: number | null
  faturaBr: number | null
  gelen: number | null
  pb: string | null
  unit: string | null
  irsaliyeNo: string | null
  sapmaPct: number | null
  oran: number | null
}
function kanitKaydi(v: unknown): KanitKaydi | null {
  const r = obj(v)
  if (!r) return null
  const t = r.tur
  return {
    tur: t === 'siparis' || t === 'aday' || t === 'fatura' ? t : 'kalem',
    itemId: num(r.item_id),
    orderId: num(r.order_id),
    orderNo: str(r.order_no),
    supplierId: num(r.supplier_id),
    supplier: str(r.supplier_name),
    supplierCode: str(r.supplier_code),
    faturaNo: str(r.fatura_no),
    faturaTarihi: str(r.fatura_tarihi),
    siparisTarihi: str(r.siparis_tarihi),
    stokGirisi: str(r.stok_girisi),
    siparisBr: num(r.siparis_br),
    faturaBr: num(r.fatura_br),
    gelen: num(r.gelen),
    pb: str(r.pb),
    unit: str(r.unit),
    irsaliyeNo: str(r.irsaliye_no),
    sapmaPct: num(r.sapma_pct),
    oran: num(r.oran),
  }
}

/** Liste satırı — dört kuyruğun ortak biçimi (kuyruğa özgü alanlar boş kalabilir). */
export interface Satir {
  anahtar: string
  itemId: number | null
  orderId: number | null
  orderNo: string | null
  orderType: string | null
  supplierId: number | null
  supplier: string | null
  supplierCode: string | null
  supplierVkn: string | null
  product: string | null
  miktar: number | null
  gelen: number | null
  kalan: number | null
  unit: string | null
  siparisBr: number | null
  faturaBr: number | null
  pb: string | null
  termin: string | null
  stokGirisi: string | null
  faturaNo: string | null
  faturaTarihi: string | null
  /** Tur 48-J: sipariş tarihi (fatura kuyruğu + bağlanma varsayılan sütunu) */
  siparisTarihi: string | null
  /** Tur 48-J: fatura para birimi TAHMİNİ (veride yok — fiyat oranı ve kurdan; sunucu acik_siparis.FATURA_PB) */
  faturaPb: string | null
  /** Tur 48-L: fatura PB dökümden mi (false = tahmin) · KDV dahil 1/0/null · KDV dahilse düşülen oran (%20/%10/%1) */
  faturaPbDokumden: boolean
  kdvDahil: number | null
  kdvOrani: number | null
  /** Tur 48-T: KDV dahil ama gerçek oran yok ('belirsiz') / tutarsız ('tutarsiz') — fark doğrulanamaz; ipucu aday sapmalar */
  kdvDurumu: string | null
  kdvIpucu: string | null
  /** Tur 90-B: fiyat farkı satırının kur notu (sunucu `kur_notu`): kullanılan fatura günü kuru ve kaynağı ya da "kur farkı
   *  olabilir — fatura günü kuru yok" (tutar boş, toplama girmez); değilse null */
  kurNotu: string | null
  gecikmeGun: number | null
  tutar: number | null
  buyer: string | null
  onayYok: boolean
  miktarSinifi: string | null
  // kuyruk 4
  kural: Kural | null
  neden: string | null
  yapisal: boolean
  kalemSayisi: number | null
  oran: number | null
  sol: KanitKaydi | null
  sag: KanitKaydi | null
  cakisan: string[]
  /** Tur 48-J: kalemin TAM kalem kataloğu gövdesi (anahtar → değer; sunucu `ham_ekle`) — Sütunlar menüsünün kalem alanları
   *  (`katalogKolonu` ile aynı okuma); kalemi olmayan satırda (yapısal) boş */
  ham: Record<string, unknown>
}

/** Tur 48-J: çok faturalı kalemin fatura no'ları (kaynakta ; , | ya da satır sonuyla) → tekrarsız, virgülle (sunucu
 *  acik_siparis.fatura_nolari ile aynı kural). */
export function faturaNolari(v: string | null): string | null {
  if (v === null) return null
  const p = [...new Set(v.split(/[;,|\r\n]+/).map((x) => x.trim()).filter(Boolean))]
  return p.length ? p.join(', ') : null
}

export function parseSatir(v: Obj): Satir {
  const k = obj(v.kanit)
  const ham = obj(v.ham) ?? {}
  const kural = parseKural(str(v.kural))
  const itemId = num(v.item_id)
  return {
    anahtar: kural ? `${kural}-${itemId ?? str(v.order_type) ?? str(v.anahtar) ?? ''}` : String(itemId ?? ''),
    itemId,
    orderId: num(v.order_id),
    orderNo: str(v.order_no),
    orderType: str(v.order_type),
    supplierId: num(v.supplier_id),
    supplier: str(v.supplier_name),
    supplierCode: str(v.supplier_code),
    supplierVkn: str(v.supplier_vkn),
    product: str(v.product_name),
    miktar: num(v.quantity),
    gelen: num(v.received_qty),
    kalan: num(v.kalan),
    unit: str(v.unit),
    siparisBr: num(v.unit_price),
    faturaBr: num(v.invoice_unit_price),
    pb: str(v.pb),
    termin: str(v.promised_date),
    stokGirisi: str(v.stock_entry_date),
    faturaNo: str(v.invoice_no) ?? str(ham.invoice_no),
    faturaTarihi: str(v.invoice_date) ?? str(ham.invoice_date),
    siparisTarihi: str(v.order_date) ?? str(ham.order_date),
    faturaPb: str(v.fatura_pb),
    faturaPbDokumden: v.fatura_pb_dokumden === 1 || v.fatura_pb_dokumden === true,
    kdvDahil: num(v.kdv_dahil),
    kdvOrani: num(v.kdv_orani),
    kdvDurumu: str(v.kdv_durumu),
    kdvIpucu: str(v.kdv_ipucu),
    kurNotu: str(v.kur_notu),
    gecikmeGun: num(v.gecikme_gun),
    tutar: num(v.tutar_try),
    buyer: str(v.buyer),
    onayYok: bool(v.onay_yok) === true,
    miktarSinifi: str(v.miktar_sinifi),
    kural,
    neden: str(v.neden),
    yapisal: v.yapisal === true,
    kalemSayisi: num(v.kalem_sayisi),
    oran: num(v.oran),
    sol: kanitKaydi(k?.sol),
    sag: kanitKaydi(k?.sag),
    cakisan: Array.isArray(k?.cakisan) ? (k.cakisan as unknown[]).filter((x): x is string => typeof x === 'string') : [],
    ham,
  }
}

export interface Grup {
  supplierId: number | null
  supplier: string | null
  supplierCode: string | null
  supplierVkn: string | null
  kalem: number | null
  tutar: number | null
  enErkenTermin: string | null
  enEskiGecikme: number | null
}
export interface Plan {
  aylik: { ay: string | null; kalem: number | null; fazla: number | null; eksik: number | null }[]
  tedarikci: { supplierId: number | null; supplier: string | null; kalem: number | null; net: number | null }[]
  tedarikciSayisi: number | null
  net: number | null
}
export interface Liste {
  durum: KuyrukDurum
  neden: string | null
  toplam: number | null
  tutar: number | null
  fazla: number | null
  eksik: number | null
  tutarYok: number
  /** Tur 90-B: fiyat farkı listesinde görünen ama fiyat farkına/toplama girmeyen satırlar (tablo filtresi dahil); diğer kuyrukta 0 */
  ayri: { kdvBelirsiz: number; kdvTutarsiz: number; kurFarki: number }
  satirlar: Satir[]
  gruplar: Grup[]
  plan: Plan | null
  dayanak: Obj
}

export function parseListe(d: unknown): Liste | null {
  const r = obj(d)
  if (!r) return null
  const p = obj(r.plan)
  return {
    durum: durum(r.durum),
    neden: str(r.neden),
    toplam: num(r.toplam),
    tutar: num(r.tutar_try),
    fazla: num(r.fazla_try),
    eksik: num(r.eksik_try),
    tutarYok: num(r.tutar_yok) ?? 0,
    ayri: { kdvBelirsiz: num(r.kdv_belirsiz) ?? 0, kdvTutarsiz: num(r.kdv_tutarsiz) ?? 0, kurFarki: num(r.fatura_kur_farki) ?? 0 },
    satirlar: arr(r.satirlar).map(parseSatir),
    gruplar: arr(r.gruplar).map((g) => ({
      supplierId: num(g.supplier_id),
      supplier: str(g.supplier_name),
      supplierCode: str(g.supplier_code),
      supplierVkn: str(g.supplier_vkn),
      kalem: num(g.kalem),
      tutar: num(g.tutar_try),
      enErkenTermin: str(g.en_erken_termin),
      enEskiGecikme: num(g.en_eski_gecikme),
    })),
    plan: p
      ? {
          aylik: arr(p.aylik).map((x) => ({ ay: str(x.ay), kalem: num(x.kalem), fazla: num(x.fazla_try), eksik: num(x.eksik_try) })),
          tedarikci: arr(p.tedarikci).map((x) => ({ supplierId: num(x.supplier_id), supplier: str(x.supplier_name), kalem: num(x.kalem), net: num(x.net_try) })),
          tedarikciSayisi: num(p.tedarikci_sayisi),
          net: num(p.net_try),
        }
      : null,
    dayanak: obj(r.dayanak) ?? {},
  }
}

/** Gruplu görünüm: sayfadaki satırların önüne tedarikçi başlık satırı (başlık bilgisi TÜM kümeden — `gruplar`). */
export type GorunenSatir = { tur: 'grup'; anahtar: string; grup: Grup } | { tur: 'satir'; anahtar: string; satir: Satir }

export function grupluSatirlar(satirlar: Satir[], gruplar: Grup[], grupla: boolean): GorunenSatir[] {
  if (!grupla) return satirlar.map((s) => ({ tur: 'satir', anahtar: `s-${s.anahtar}`, satir: s }))
  const bas = new Map(gruplar.map((g) => [g.supplierId ?? -1, g]))
  const out: GorunenSatir[] = []
  let onceki: number | null | undefined
  for (const s of satirlar) {
    const sid = s.supplierId ?? -1
    if (sid !== onceki) {
      const g = bas.get(sid) ?? { supplierId: s.supplierId, supplier: s.supplier, supplierCode: s.supplierCode, supplierVkn: s.supplierVkn, kalem: null, tutar: null, enErkenTermin: null, enEskiGecikme: null }
      out.push({ tur: 'grup', anahtar: `g-${sid}-${out.length}`, grup: g })
      onceki = sid
    }
    out.push({ tur: 'satir', anahtar: `s-${s.anahtar}`, satir: s })
  }
  return out
}
