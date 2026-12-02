/**
 * İçeri Aktar — ekrana giden her ad TÜRKÇE etiketle (Tur 4 M2-b denetim B5; kırmızı çizgi 5).
 * Öncelik: sunucunun verdiği etiket (GET /api/import/data-types alan etiketleri) → bu dosyadaki TEK eşleme tablosu
 * (sunucuda etiketi olup API'de yayınlanmayan tanınan/kayıt alanları: importer.RECOGNIZED_FIELDS,
 * zenginlestirme.TEDARIKCI_ALANLARI) → bilinmiyorsa "tanımsız alan" (ham anahtar basılmaz).
 */
import type { VeriTuru } from './veri'

/** Sunucuda etiketi olan ama data-types ucunda yayınlanmayan alanlar (etiketler sunucudaki metinle aynı). */
const ALAN_ETIKET: Record<string, string> = {
  malzeme_grubu: 'Malzeme Grubu',
  alt_grup: 'Alt Grup',
  marka: 'Marka',
  masraf_merkezi: 'Masraf Merkezi',
  proje: 'Proje',
  depo: 'Depo',
  termin_tarihi: 'Termin Tarihi',
  departman: 'Departman',
  satinalmaci: 'Satınalmacı',
  supplier_code: 'Tedarikçi kodu',
  vkn: 'VKN / TCKN',
  country: 'Ülke',
  code: 'Kod',
  name: 'Ad',
  order_no: 'Sipariş No',
}

export function alanEtiketi(key: string | null | undefined, types: VeriTuru[]): string {
  if (!key) return 'tanımsız alan'
  for (const t of types) {
    const f = t.fields.find((x) => x.key === key)
    if (f) return f.label
  }
  return ALAN_ETIKET[key] ?? 'tanımsız alan'
}

const HEDEF: Record<string, string> = { products: 'ürün', suppliers: 'tedarikçi', purchase_orders: 'sipariş', order_items: 'sipariş kalemi' }

/** Eski veri türü adları (T16B: sipariş ayrımı kalktı) → güncel ad. Sunucudaki `importer.VERI_TURU_TAKMA` ile aynı. */
const ESKI_TUR: Record<string, string> = { orders_sa: 'orders', orders_sd: 'orders' }
export const guncelTur = (dt: string): string => ESKI_TUR[dt] ?? dt

/** "orders" → sunucu etiketi · "zenginlestirme:products" → "Zenginleştirme · ürün". */
export function turEtiketi(dt: string | null | undefined, types: VeriTuru[]): string {
  if (!dt) return 'tanımsız tür'
  const t = types.find((x) => x.key === guncelTur(dt))
  if (t) return t.label
  if (dt === 'zenginlestirme') return 'Zenginleştirme'
  if (dt.startsWith('zenginlestirme:')) {
    const h = HEDEF[dt.slice('zenginlestirme:'.length)]
    return h ? `Zenginleştirme · ${h}` : 'Zenginleştirme'
  }
  return 'tanımsız tür'
}

const MOD: Record<string, string> = {
  merge: 'ekle / güncelle',
  replace: 'sil ve yeniden yaz',
  varsayilan: 'varsayılan karar',
  yeniyi_al: 'yeniyi al',
  eskiyi_koru: 'eskiyi koru',
  satir_bazli: 'satır bazlı karar',
}
export const modEtiketi = (m: string | null | undefined) => (m ? (MOD[m] ?? 'tanımsız') : '—')

const KAYNAK_TUR: Record<string, string> = { excel: 'Excel', csv: 'CSV', pano: 'yapıştırma', sql: 'ERP bağlantısı' }
/** Yükleme kaydı kaynağı: tür etiketi + (dosya adıysa) ad; "pano" adı tekrar edilmez. */
export function kaynakEtiketi(tur: string | null | undefined, ad: string | null | undefined): string {
  const t = tur ? (KAYNAK_TUR[tur] ?? 'tanımsız kaynak') : '—'
  return ad && ad !== 'pano' ? `${t} · ${ad}` : t
}

const ZEN_TUR: Record<string, string> = { taninan: 'tanınan alan', serbest: 'serbest alan', standart: 'kayıt alanı' }
export const zenTurEtiketi = (t: string | null | undefined) => (t ? (ZEN_TUR[t] ?? 'tanımsız') : '')

const ESKI_KAYNAK: Record<string, string> = {
  veri: 'içe aktarılmış',
  elle: 'elle',
  'kod-oneki': 'kod hiyerarşisi',
  'anahtar-kelime': 'anahtar kelime',
  dis: 'dışarıdan',
  kategorisiz: 'kategorisiz',
}
export const eskiKaynakEtiketi = (k: string | null | undefined) => (k ? (ESKI_KAYNAK[k] ?? 'bilinmeyen kaynak') : '')

const KARAR: Record<string, string> = { yeniyi_al: 'yeniyi al', eskiyi_koru: 'eskiyi koru' }
export const kararEtiketi = (k: string | null | undefined) => (k ? (KARAR[k] ?? 'tanımsız') : '—')

// ── Tür seçimi ve eşleme panosu (mesaj11) ────────────────────────────────────
// Sunucu (`/api/import/data-types`) alan adı + zorunluluk + tanınan alan bilgisini verir; aşağıdakiler SUNUCUDA YOK:
// kart gruplaması, "açtığı yerler" metni ve serbest alan davranışı. Kaynakları yanlarında.

/** Tür kartları (m11-tur-secimi). Siparişler tek tür: ayrım gerekiyorsa Sipariş Tipi sütunundan yapılır. */
export const TUR_KARTLARI: { id: string; ad: string; turler: string[]; acar: string; not?: string }[] = [
  {
    id: 'siparisler',
    ad: 'Siparişler',
    turler: ['orders'],
    acar: 'Özet, Siparişler, Tedarikçiler, Ürünler, Risk, Bulgular',
    not: 'Sipariş Tipi doluysa siparişler tipe göre ayrılır.',
  },
  { id: 'talepler', ad: 'Talepler', turler: ['requisitions'], acar: 'Süreç: talep adımı · siparişe dönmeyen talep' },
  {
    id: 'teklifler',
    ad: 'Teklifler',
    turler: ['quotes'],
    acar: 'Teklifler, Kazanma oranı, Tasarruf, Daha ucuz teklif seçilmedi',
    not: 'Dahili Sipariş No teklifi siparişe bağlar. Önce siparişleri yükleyin.',
  },
  { id: 'borc-alacak', ad: 'Borç / Alacak', turler: ['ledger'], acar: 'Tedarikçi bakiyesi · cari kimlik eşleşmesi', not: 'Yaşlandırma için vade gerekir; bu türde vade alanı yok.' },
]

/** Eşlenmeyen dolu sütunu serbest alan olarak SAKLAYAN türler — `app/services/importer.py` FREE_ENTITY_BY_TYPE ile aynı. */
export const SERBEST_SAKLAYAN = new Set(['orders', 'quotes'])

/** Bağlantı alanları: kayıtları birbirine ya da aynı kimliğe bağlar. Eksikse uyarı verilir, içeri aktarma engellenmez. */
export const BAGLANTI_ALANLARI = new Set(['supplier_code', 'supplier_vkn', 'product_code', 'req_no', 'rfq_no', 'internal_req_no', 'cari_code'])

/** Sipariş türünde alanın ne açtığı — "ne açar" ipucu (m11-esleme). Diğer türlerde ipucu yok (uydurulmaz). */
export const SIPARIS_ALAN_ACAR: Record<string, string> = {
  order_no: 'siparişi tekil sayar: tüm ekranlar',
  company_code: 'kardeş firmayı ayırır: Firmalar, süzgeç',
  product_name: 'Ürünler, fiyat geçmişi',
  supplier_code: 'aynı tedarikçiyi kodla birleştirir',
  supplier_vkn: 'kimlik tekrarını çözer: Tedarikçiler, kazanma oranı',
  product_code: 'ürünü firmalar arası eşler: kardeş firmaya farklı fiyat',
  req_no: 'siparişi talebe bağlar: Süreç',
  rfq_no: 'siparişi teklif isteğine bağlar',
  internal_req_no: 'teklifi siparişe bağlar: Teklifler, Tasarruf, Kazanma oranı',
  company_name: 'firma adını gösterir; yoksa kod yazar',
  request_date: 'Süreç: talep → onay süresi',
  order_date: 'Süreç: talep → sipariş, sipariş → onay süresi; onay boşsa dönem süzgeci',
  approval_date: 'dönem süzgeci, Süreç, Gecikmiş',
  order_type: 'Analizler: tipe göre kırılım',
  quantity: 'tam teslim, birim fiyat kontrolü',
  unit: 'fiyatı aynı birimle karşılaştırır: fiyat geçmişi',
  unit_price: 'fiyat geçmişi, son alıma göre pahalı, Fazla ödeme',
  currency: 'dövizli taahhüt; yoksa TL varsayılmaz',
  exchange_rate: 'döviz maruziyeti, kur sapması',
  amount_excl_tax: 'harcama: tüm tutarlar',
  amount_incl_tax: 'yalnız gösterim; hesaplar KDV hariç',
  payment_terms: 'aynı tedarikçi, farklı vade bulgusu',
  delivery_status: 'tam teslim, Gecikmiş',
  invoice_status: 'faturası gelmemiş teslim',
  received_qty: 'tam teslim oranı',
  invoice_date: 'Süreç: teslim → fatura süresi',
  approval_info: 'kilit kişi, onay kaydı boş',
}

/** Bağlantı alanı eşlenmezse ne kaybolur (alt bardaki sarı uyarı). */
export const BAGLANTI_KAYIP: Record<string, string> = {
  supplier_vkn: 'aynı tedarikçinin farklı adları birleşmez',
  supplier_code: 'tedarikçi kodla birleştirilmez',
  product_code: 'ürün firmalar arası eşlenmez',
  req_no: 'talebe bağlanmaz',
  rfq_no: 'teklif isteğine bağlanmaz',
  internal_req_no: 'teklif ile sipariş birbirine bağlanmaz',
  cari_code: 'cari kimlik eşleşmez',
}
