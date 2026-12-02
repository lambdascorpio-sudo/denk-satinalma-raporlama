/**
 * Tur 53 P0a (Mesaj 38) — Ayarlar adresleri. Tek eşleme tablosu: eski `/ayarlar?bolum=X&…` → `/ayarlar/:grup/:bolum` + kalan sorgu.
 * Bileşen import ETMEZ (bağlantı üreten ekranlar bunu içeri alır; ayar bölümleri onların paketine taşınmasın).
 * Eşleme: iç kayıt §1. Bilinmeyen anahtar → /ayarlar (ana sayfa).
 */

export type AyarGrubuAnahtari = 'veri' | 'tanim' | 'erisim' | 'kurallar' | 'sistem'

/** grup → bölüm anahtarları (menü sırası). Kayıt defteri (kayit.ts) bu listeyle birebir tutar — test denetler. */
export const AYAR_YOLLARI = {
  veri: ['duzeltme', 'basliklar', 'yuklemeler', 'yedekler'],
  tanim: ['sozluk', 'birim', 'kisi', 'kategori', 'tesisler', 'grup-vkn'],
  erisim: ['kullanicilar', 'roller'],
  kurallar: ['tumu', 'teslim', 'fiyat', 'haric', 'teklif', 'risk', 'ekip', 'nakliye'],
  sistem: ['yayin', 'denetim', 'yol'],
} as const satisfies Record<AyarGrubuAnahtari, readonly string[]>

export type AyarBolumuAnahtari<G extends AyarGrubuAnahtari = AyarGrubuAnahtari> = (typeof AYAR_YOLLARI)[G][number]

/** Eski `?bolum=` anahtarı → yeni yer. 17 bugünkü anahtar + eski `veri-yetkisi` (Tur 32-B'de profillere taşındı). */
export const ESKI_BOLUMLER: Record<string, { grup: AyarGrubuAnahtari; bolum: string }> = {
  kullanicilar: { grup: 'erisim', bolum: 'kullanicilar' },
  'yetki-profilleri': { grup: 'erisim', bolum: 'roller' },
  'veri-yetkisi': { grup: 'erisim', bolum: 'roller' },
  sozluk: { grup: 'tanim', bolum: 'sozluk' },
  'kisi-esleme': { grup: 'tanim', bolum: 'kisi' },
  nakliye: { grup: 'kurallar', bolum: 'nakliye' },
  yedekler: { grup: 'veri', bolum: 'yedekler' },
  kategoriler: { grup: 'tanim', bolum: 'kategori' },
  'birim-esleme': { grup: 'tanim', bolum: 'birim' },
  'veri-duzeltme': { grup: 'veri', bolum: 'duzeltme' },
  ogrenilen: { grup: 'veri', bolum: 'basliklar' },
  'veri-yonetimi': { grup: 'veri', bolum: 'yuklemeler' },
  yayin: { grup: 'sistem', bolum: 'yayin' },
  denetim: { grup: 'sistem', bolum: 'denetim' },
  esikler: { grup: 'kurallar', bolum: 'tumu' },
  'surec-esikleri': { grup: 'kurallar', bolum: 'tumu' },
  'veri-yol-haritasi': { grup: 'sistem', bolum: 'yol' },
  'ekip-esikleri': { grup: 'kurallar', bolum: 'ekip' },
}

/** Sorgu nesnesi → `?a=b` (boş/null değerler atlanır). */
function sorguMetni(sorgu?: Record<string, string | number | null | undefined> | URLSearchParams): string {
  if (!sorgu) return ''
  const qs = new URLSearchParams()
  if (sorgu instanceof URLSearchParams) sorgu.forEach((v, k) => qs.append(k, v))
  else for (const [k, v] of Object.entries(sorgu)) if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
  const s = qs.toString()
  return s ? `?${s}` : ''
}

/** Yeni adres: `ayarYolu('veri', 'yuklemeler', { islem: 'geri_al', run: 7 })` → `/ayarlar/veri/yuklemeler?islem=geri_al&run=7` */
export function ayarYolu<G extends AyarGrubuAnahtari>(grup: G, bolum?: AyarBolumuAnahtari<G>, sorgu?: Record<string, string | number | null | undefined>): string {
  return `/ayarlar/${grup}${bolum ? `/${bolum}` : ''}${sorguMetni(sorgu)}`
}

/**
 * `/ayarlar?bolum=X&…` → yeni adres. `bolum` dışındaki sorgu (sekme, islem, run, yedek, tf, sutunlar, tg, …) aynen taşınır.
 * Bilinmeyen anahtar → `/ayarlar` (sorgu atılır: başka bölümün parametresi ana sayfada anlamsız).
 */
export function eskiAdresiCevir(sp: URLSearchParams): string {
  const anahtar = sp.get('bolum') ?? ''
  // yalnız tablonun kendi anahtarları (`constructor` gibi nesne özellikleri yol üretmez)
  const hedef = Object.prototype.hasOwnProperty.call(ESKI_BOLUMLER, anahtar) ? ESKI_BOLUMLER[anahtar] : undefined
  if (!hedef) return '/ayarlar'
  const kalan = new URLSearchParams(sp)
  kalan.delete('bolum')
  return `/ayarlar/${hedef.grup}/${hedef.bolum}${sorguMetni(kalan)}`
}

export function gecerliGrup(g: string | undefined): g is AyarGrubuAnahtari {
  return !!g && Object.prototype.hasOwnProperty.call(AYAR_YOLLARI, g)
}
