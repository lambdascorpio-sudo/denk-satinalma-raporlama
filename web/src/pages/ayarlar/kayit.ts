/**
 * Tur 53 P0a (Mesaj 38 ayarlar-ana-notes §8) — tek `settingsRegistry`. Yan menü, ana sayfa sütunları, telefon grup
 * listesi ve Ayarlarda arama BURADAN üretilir. Bölüm bileşenlerinin içi değişmez; yalnız yeni çerçeveye girer.
 * Yollar `yonlendirme.ts` AYAR_YOLLARI ile birebir (m38-yonlendirme testi denetler).
 * Hesap kuralları (Tur 53 P1): Tümü + 6 konu, hepsi kural kaydından (KurallarBolumu konuyu rotadan okur); Nakliye kendi düzenleyicisiyle.
 */
import { createElement, useContext, type ComponentType } from 'react'
import { useNavigate } from 'react-router'
import { katla, type IconName } from '../../ui'
import { MeContext } from '../../auth/MeContext'
import { ayarErisimi, type AyarErisimi } from '../../auth/yetki'
import { KullanicilarBolumu } from './Kullanicilar'
import { YedeklerBolumu } from './Yedekler'
import { VeriYonetimiBolumu } from './VeriYonetimi'
import { OgrenilenBasliklarBolumu } from './OgrenilenBasliklar'
import { KategorilerBolumu } from './Kategoriler'
import { KodSozluguBolumu } from './Sozluk'
import { BirimEslemeBolumu } from './BirimEsleme'
import { YetkiProfilleriBolumu } from './YetkiProfilleri'
import { DenetimBolumu, YayinBolumu } from './Sistem'
import { VeriYolHaritasiBolumu } from './VeriYolHaritasi'
import { VeriDuzeltmeBolumu } from './VeriDuzeltme'
import { KisiEslemeBolumu } from './KisiEsleme'
import { KurallarBolumu } from './kurallar/KuralListesi'
import { NakliyeAyarBolumu } from './NakliyeAyar'
import { HaricTutmaBolumu } from './haric/HaricTutma'
import { TesislerBolumu } from './Tesisler'
import { GrupVknBolumu } from './GrupVkn'
import { AYAR_YOLLARI, ESKI_BOLUMLER, ayarYolu, type AyarGrubuAnahtari } from './yonlendirme'

/** Menü sayacının kaynağı (yalnız zaten istenen listelerden; bilinmiyorsa sayı yazılmaz). */
export type AyarSayaci = 'kullanici' | 'profil' | 'yedek' | 'elle'

export interface AyarGrubu {
  anahtar: AyarGrubuAnahtari
  ad: string
  ikon: IconName
  /** ne sıklıkla açılır (ana sayfa sütun başlığı) */
  siklik: string
  amac: string
}

/**
 * Tur 53 P2 (S1=B sınırlı): bölümü görmek için gereken izin. `yonetici` = yalnız yönetici (Erişim, Hesap kuralları,
 * Sistem, Yedekler; tehlikeli işlemler bu bölümlerin içinde). `iceri_aktar` / `tanimlar` = rolde devredilebilen izin
 * (/me `yetki_devri`). Yönetici her bölümü görür. Asıl kapı sunucuda (uç başına 403, RAPOR-53-P6 §1).
 */
export type AyarIzni = 'yonetici' | 'iceri_aktar' | 'tanimlar'

export interface AyarBolumu {
  grup: AyarGrubuAnahtari
  /** bölümü görmek için gereken izin (Tur 53 P2) */
  izin: AyarIzni
  anahtar: string
  ad: string
  ikon: IconName
  /** tek cümlelik amaç (çerçeve başlığının altı, ana sayfa satırı, arama) */
  amac: string
  bilesen: ComponentType
  sayac?: AyarSayaci
  /** eşanlamlılar / eylem adları (arama) */
  arama: string[]
}

/** Sıklık sırası (Mesaj 38 karar 1): Veri bakımı · Tanımlar · Erişim · Hesap kuralları · Sistem. */
export const AYAR_GRUPLARI: AyarGrubu[] = [
  { anahtar: 'veri', ad: 'Veri bakımı', ikon: 'database', siklik: 'her hafta', amac: 'Yüklenen verinin düzeltilmesi, yüklemeler ve yedekler.' },
  { anahtar: 'tanim', ad: 'Tanımlar', ikon: 'tag', siklik: 'ayda bir', amac: 'Ham değere anlam verme: kod, birim, kişi, kategori, tesis.' },
  { anahtar: 'erisim', ad: 'Erişim', ikon: 'lock', siklik: 'ayda bir', amac: 'Kim giriş yapar, hangi rolle neyi görür.' },
  { anahtar: 'kurallar', ad: 'Hesap kuralları', ikon: 'filter', siklik: 'kurulumda', amac: 'Analizlerin ve uyarıların eşikleri.' },
  { anahtar: 'sistem', ad: 'Sistem', ikon: 'layers', siklik: 'kurulumda', amac: 'Yayın, denetim kaydı ve veri yol haritası.' },
]

/** Veri düzeltme: bileşenin kendi "Ayarlar" bağlantısı ana sayfaya döner. */
function VeriDuzeltme() {
  const navigate = useNavigate()
  return createElement(VeriDuzeltmeBolumu, { onAyarlar: () => void navigate('/ayarlar') })
}

export const AYAR_BOLUMLERI: AyarBolumu[] = [
  // Veri bakımı
  { grup: 'veri', izin: 'iceri_aktar', anahtar: 'duzeltme', ad: 'Veri düzeltme', ikon: 'refresh-cw', amac: 'Eksik, çakışan ve benzer adlı kayıtları düzeltin.', bilesen: VeriDuzeltme, sayac: 'elle', arama: ['eksik tarih', 'benzer ad', 'birleştir', 'mükerrer', 'çakışma', 'elle düzeltme'] },
  { grup: 'veri', izin: 'iceri_aktar', anahtar: 'basliklar', ad: 'Öğrenilen başlıklar', ikon: 'bookmark', amac: 'İçeri aktarmada öğrenilen sütun başlığı eşlemeleri.', bilesen: OgrenilenBasliklarBolumu, arama: ['sütun başlığı', 'başlık eşleme', 'öğrenilen'] },
  { grup: 'veri', izin: 'iceri_aktar', anahtar: 'yuklemeler', ad: 'Yüklemeler', ikon: 'file-spreadsheet', amac: 'İçeri aktarılan dosyalar; yükleme geri alma ve veri silme.', bilesen: VeriYonetimiBolumu, arama: ['veri yönetimi', 'geri al', 'yükleme', 'sil', 'fabrika ayarları'] },
  { grup: 'veri', izin: 'yonetici', anahtar: 'yedekler', ad: 'Yedekler', ikon: 'clock', amac: 'Veritabanı yedekleri; elle yedek ve geri yükleme.', bilesen: YedeklerBolumu, sayac: 'yedek', arama: ['yedek', 'geri yükle', 'yedek al'] },
  // Tanımlar
  { grup: 'tanim', izin: 'tanimlar', anahtar: 'sozluk', ad: 'Kod sözlüğü', ikon: 'tag', amac: 'Ham kodlara görünen ad verin.', bilesen: KodSozluguBolumu, arama: ['kod', 'sözlük', 'evrak tipi', 'görünen ad', 'kod adı', 'kullanıcı kodu'] },
  { grup: 'tanim', izin: 'tanimlar', anahtar: 'birim', ad: 'Birim eşleme', ikon: 'layers', amac: 'Farklı yazılmış birimleri tek birime bağlayın.', bilesen: BirimEslemeBolumu, arama: ['birim', 'ölçü birimi', 'adet', 'kg'] },
  { grup: 'tanim', izin: 'tanimlar', anahtar: 'kisi', ad: 'Kişi eşleme', ikon: 'user', amac: 'Kayıtlardaki kişi adlarını kişilere bağlayın.', bilesen: KisiEslemeBolumu, arama: ['kişi', 'satınalmacı', 'onaycı', 'talepçi'] },
  { grup: 'tanim', izin: 'tanimlar', anahtar: 'kategori', ad: 'Kategoriler', ikon: 'grid-3x3', amac: 'Ürün kategori ağacı ve kategori ataması.', bilesen: KategorilerBolumu, arama: ['kategori', 'kategori ağacı', 'kategorisiz'] },
  { grup: 'tanim', izin: 'tanimlar', anahtar: 'tesisler', ad: 'Tesisler', ikon: 'building', amac: 'Tesis kodlarına görünen ad verin; adsız tesisleri görün.', bilesen: TesislerBolumu, arama: ['tesis', 'tesisler', 'tesis adı', 'tesis kodu', 'panel adı', 'adsız tesis', 'atanmamış kalem'] },
  { grup: 'tanim', izin: 'yonetici', anahtar: 'grup-vkn', ad: 'Grup VKN', ikon: 'building', amac: 'Grup şirketlerinin vergi numaraları; eşleşen tedarikçi grup içi işaretlenir.', bilesen: GrupVknBolumu, arama: ['grup', 'grup içi', 'grup şirketi', 'vkn', 'vergi numarası', 'aday cari', 'cari kod öneki'] },
  // Erişim
  { grup: 'erisim', izin: 'yonetici', anahtar: 'kullanicilar', ad: 'Kullanıcılar', ikon: 'user', amac: 'Kim giriş yapar; şifre, durum ve rol.', bilesen: KullanicilarBolumu, sayac: 'kullanici', arama: ['kullanıcı', 'şifre', 'şifre sıfırla', 'giriş', 'pasif', 'kullanıcı ekle'] },
  { grup: 'erisim', izin: 'yonetici', anahtar: 'roller', ad: 'Roller', ikon: 'lock', amac: 'Rol başına açık ekranlar, veri kapsamı ve sütunlar.', bilesen: YetkiProfilleriBolumu, sayac: 'profil', arama: ['rol', 'yetki', 'yetki profili', 'veri yetkisi', 'kapsam'] },
  // Hesap kuralları
  { grup: 'kurallar', izin: 'yonetici', anahtar: 'tumu', ad: 'Tümü', ikon: 'filter', amac: 'Bütün hesap kuralları konu başlıklı; değer, varsayılan ve son değişiklik.', bilesen: KurallarBolumu, arama: ['eşik', 'analiz eşikleri', 'süreç eşikleri', 'kural', 'varsayılan'] },
  { grup: 'kurallar', izin: 'yonetici', anahtar: 'teslim', ad: 'Teslim', ikon: 'clock', amac: 'Gecikme, geç fatura, miktar toleransı ve termin kuralları.', bilesen: KurallarBolumu, arama: ['gecikme', 'geç fatura', 'miktar toleransı', 'tolerans', 'termin'] },
  { grup: 'kurallar', izin: 'yonetici', anahtar: 'fiyat', ad: 'Fiyat', ikon: 'coins', amac: 'Fatura fiyat farkı ve oynak fiyat kuralları.', bilesen: KurallarBolumu, arama: ['fiyat farkı', 'oynak fiyat', 'birim fiyat'] },
  // Tur 63-I (Mesaj 41 H): kalıcı hariç tutma kuralları — yalnız yönetici (kendi bileşeni; kural kaydında değil)
  { grup: 'kurallar', izin: 'yonetici', anahtar: 'haric', ad: 'Fiyat hesabından hariç tut', ikon: 'filter', amac: 'Yalnız fiyat, tasarruf ve teklif hesaplarında; harcama raporları ve Özet değişmez. Kalıcı kurallar ve geçmişi.', bilesen: HaricTutmaBolumu, arama: ['hariç tutma', 'hariç tut', 'kalıcı kural', 'rapordan çıkar', 'satır çıkarma', 'yıllık anlaşma', 'depozito', 'hesaptan çıkar'] },
  { grup: 'kurallar', izin: 'yonetici', anahtar: 'teklif', ad: 'Teklif', ikon: 'file-text', amac: 'Teklif pencereleri, evrak tipleri ve kazanım oranı kuralları.', bilesen: KurallarBolumu, arama: ['teklif penceresi', 'tasarruf', 'evrak tipi', 'kazanım'] },
  { grup: 'kurallar', izin: 'yonetici', anahtar: 'risk', ad: 'Risk', ikon: 'triangle-alert', amac: 'Tek kaynak, yoğunlaşma, kilit kişi ve onaysız tutar kuralları.', bilesen: KurallarBolumu, arama: ['tek kaynak', 'HHI', 'yoğunlaşma', 'kilit kişi', 'onaysız'] },
  { grup: 'kurallar', izin: 'yonetici', anahtar: 'ekip', ad: 'Ekip', ikon: 'user', amac: 'Onay sınırı ve firma istisnaları, onay hızı, seri onay, portföy.', bilesen: KurallarBolumu, arama: ['ekip eşikleri', 'onay sınırı', 'seri onay', 'toplu onay', 'onay hızı', 'portföy'] },
  { grup: 'kurallar', izin: 'yonetici', anahtar: 'nakliye', ad: 'Nakliye', ikon: 'route', amac: 'Nakliye penceresi, nakliye kalemi kuralı ve ticari şartlar.', bilesen: NakliyeAyarBolumu, arama: ['nakliye', 'ticari şartlar', 'navlun', 'BT sütunları'] },
  // Sistem
  { grup: 'sistem', izin: 'yonetici', anahtar: 'yayin', ad: 'Yayın', ikon: 'share-2', amac: 'Panelin yayın profili.', bilesen: YayinBolumu, arama: ['yayın profili', 'yayın'] },
  { grup: 'sistem', izin: 'yonetici', anahtar: 'denetim', ad: 'Denetim kaydı', ikon: 'eye', amac: 'Kim, ne zaman, neyi değiştirdi.', bilesen: DenetimBolumu, arama: ['denetim', 'kayıt', 'değişiklik', 'log'] },
  { grup: 'sistem', izin: 'yonetici', anahtar: 'yol', ad: 'Veri yol haritası', ikon: 'route', amac: 'Hangi veri hangi ekranı besler; eksik kaynaklar.', bilesen: VeriYolHaritasiBolumu, arama: ['yol haritası', 'veri kaynağı', 'eksik sütun'] },
]

export const settingsRegistry = { gruplar: AYAR_GRUPLARI, bolumler: AYAR_BOLUMLERI }

export function grupBul(g: string | undefined): AyarGrubu | null {
  return AYAR_GRUPLARI.find((x) => x.anahtar === g) ?? null
}

/** Tüm izinler açık (yönetici) — erişim verilmeyen çağrılar bugünkü davranışı sürdürür. */
export const TAM_ERISIM: AyarErisimi = { yonetici: true, iceriAktar: true, tanimlar: true }

/** Bölüm bu erişimle görünür mü (yönetici her şeyi; devir yalnız kendi bölümlerini). */
export function bolumAcik(b: Pick<AyarBolumu, 'izin'>, er: AyarErisimi = TAM_ERISIM): boolean {
  if (er.yonetici) return true
  return b.izin === 'iceri_aktar' ? er.iceriAktar : b.izin === 'tanimlar' ? er.tanimlar : false
}

/**
 * Oturumun Ayarlar erişimi. MeContext yoksa (bileşen oturum dışında, yalnız testte) TAM: sayfa zaten App.tsx'te
 * RequireAdmin ile korunur; karar sunucuda.
 */
export function useAyarErisimi(): AyarErisimi {
  const me = useContext(MeContext)
  return me ? ayarErisimi(me) : TAM_ERISIM
}

export function grubunBolumleri(g: AyarGrubuAnahtari, er: AyarErisimi = TAM_ERISIM): AyarBolumu[] {
  const sira: readonly string[] = AYAR_YOLLARI[g]
  return AYAR_BOLUMLERI.filter((b) => b.grup === g && bolumAcik(b, er)).sort((a, b) => sira.indexOf(a.anahtar) - sira.indexOf(b.anahtar))
}

/** En az bir bölümü görünen gruplar (sıklık sırasıyla). */
export function gorunurGruplar(er: AyarErisimi = TAM_ERISIM): AyarGrubu[] {
  return AYAR_GRUPLARI.filter((g) => grubunBolumleri(g.anahtar, er).length > 0)
}

export function bolumBul(g: string | undefined, b: string | undefined): AyarBolumu | null {
  return AYAR_BOLUMLERI.find((x) => x.grup === g && x.anahtar === b) ?? null
}

export function bolumYolu(b: Pick<AyarBolumu, 'grup' | 'anahtar'>, sorgu?: Record<string, string | number | null | undefined>): string {
  return ayarYolu(b.grup, b.anahtar as never, sorgu)
}

/** Bölümün eski `?bolum=` anahtarları (arama: eski adı bilen kullanıcı da bulur). */
export function eskiAnahtarlar(b: Pick<AyarBolumu, 'grup' | 'anahtar'>): string[] {
  return Object.entries(ESKI_BOLUMLER)
    .filter(([, h]) => h.grup === b.grup && h.bolum === b.anahtar)
    .map(([k]) => k)
}

export interface AramaSonucu {
  bolum: AyarBolumu
  grup: AyarGrubu
  /** eşleşmenin nedeni (ad · eşanlamlı · açıklama) */
  neden: 'ad' | 'esanlamli' | 'aciklama'
  /** eşanlamlıdan geldiyse eşleşen sözcük */
  eslesen?: string
}

/**
 * Ayarlarda arama (notes §4): ad, eşanlamlı ve (i)/amaç metni üzerinde, Türkçe katlamalı. Sıra: ad başta eşleşen →
 * ad içinde → eşanlamlı → açıklama. Değer üzerinde arama kural değerleriyle (P1, kurallar ucu) gelir.
 */
export function ayarAra(sorgu: string, er: AyarErisimi = TAM_ERISIM): AramaSonucu[] {
  const q = katla(sorgu.trim())
  if (!q) return []
  const puanli: { s: AramaSonucu; p: number; i: number }[] = []
  AYAR_BOLUMLERI.forEach((b, i) => {
    const grup = grupBul(b.grup)
    if (!grup || !bolumAcik(b, er)) return
    const ad = katla(b.ad)
    const tamAd = katla(`${grup.ad} ${b.ad}`)
    if (ad.startsWith(q)) return void puanli.push({ s: { bolum: b, grup, neden: 'ad' }, p: 0, i })
    if (ad.includes(q) || tamAd.includes(q)) return void puanli.push({ s: { bolum: b, grup, neden: 'ad' }, p: 1, i })
    const es = [...b.arama, ...eskiAnahtarlar(b)].find((a) => katla(a).includes(q))
    if (es) return void puanli.push({ s: { bolum: b, grup, neden: 'esanlamli', eslesen: es }, p: 2, i })
    if (katla(b.amac).includes(q)) puanli.push({ s: { bolum: b, grup, neden: 'aciklama' }, p: 3, i })
  })
  return puanli.sort((a, b) => a.p - b.p || a.i - b.i).map((x) => x.s)
}
