import type { IconName } from './ui'

/**
 * Gezinme — TEK KAYNAK (Tur 6 K1; tasarım mesaj8 kabuk-ust-cubuk + kabuk-mobil-390).
 * Üst çubuk grupları: İzle · Kayıtlar · Analiz. ≥1440 tüm öğeler açık, 1280'de etkin grup açık, daha dar çubukta
 * grup düğmesi (açılır menü); etkin grup etiketinde etkin sayfa adı görünür ("Kayıtlar · Siparişler").
 * Analiz ekranları "Analizler" merkezinde sekmedir (sekme listesi: pages/AnalizlerPage.tsx `ANALIZ_SEKMELERI`).
 * İçeri Aktar ve Ayarlar gezinmede değil: yönetici için kullanıcı menüsünde.
 * Telefon + tablet dikey (≤1023 px): üst gezinme yok; alt çubukta `MOBIL_BIRINCIL` + "Daha fazla" (grup başlıklarıyla
 * kalanlar). Daha fazla'daki bir sayfa açıkken beşinci sekme o sayfanın adını alır.
 */
export type NavGroupKey = 'izle' | 'kayitlar' | 'analiz' | 'yonetici'

export interface NavItem {
  path: string
  label: string
  group?: NavGroupKey
  adminOnly?: boolean
}

export const NAV_GROUPS: readonly { key: NavGroupKey; label: string }[] = [
  { key: 'izle', label: 'İzle' },
  { key: 'kayitlar', label: 'Kayıtlar' },
  { key: 'analiz', label: 'Analiz' },
  // Tur 37-J (Mesaj 26 karar 1): son grup, tek öğe; yalnız ekranı açık profilde görünür (gizli ekran — auth/yetki.tsx)
  { key: 'yonetici', label: 'Yönetici' },
]

export const NAV: readonly NavItem[] = [
  { path: 'ozet', label: 'Özet', group: 'izle' },
  // Tur 47-F (Mesaj 36 · Seçenek A): Özet'in yanında; kodda 'Satınalma' grubu yok → İzle
  { path: 'acik-siparisler', label: 'Açık siparişler', group: 'izle' },
  { path: 'bulgular', label: 'Bulgular', group: 'izle' },
  { path: 'risk', label: 'Risk', group: 'izle' },
  { path: 'talepler', label: 'Talepler', group: 'kayitlar' },
  { path: 'siparisler', label: 'Siparişler', group: 'kayitlar' },
  { path: 'tedarikciler', label: 'Tedarikçiler', group: 'kayitlar' },
  { path: 'urunler', label: 'Ürünler', group: 'kayitlar' },
  { path: 'teklifler', label: 'Teklifler', group: 'kayitlar' },
  { path: 'analizler', label: 'Analizler', group: 'analiz' },
  { path: 'ekip', label: 'Ekip', group: 'analiz' },
  { path: 'raporlar', label: 'Raporlar', group: 'analiz' },
]

/**
 * Tur 37-J (Mesaj 26 karar 1–2): GİZLİ ekranların gezinme öğeleri — NAV'dan AYRI tutulur (NAV her profilin olası
 * ekranlarıdır; açılış sırası ve "gezinmede olmayan ekran yok" kuralı ona bakar). Kabuk bunları YALNIZ ekran açık
 * profilde menüye, "Daha fazla"ya ve kısayola ekler (auth/yetki.tsx GIZLI_EKRANLAR); kapalıda hiçbir izi yoktur.
 */
export const GIZLI_NAV: readonly NavItem[] = [{ path: 'yonetici', label: 'Yönetici Göstergeleri', group: 'yonetici' }]

/** Alt çubuğun birincil dört hedefi (mesaj8 K4: masaüstündeki İzle grubu + Ara). Kalanlar "Daha fazla"da, grup başlığıyla. */
export const MOBIL_BIRINCIL: readonly { path: string; label: string; icon: IconName }[] = [
  { path: 'ozet', label: 'Özet', icon: 'pie-chart' },
  { path: 'bulgular', label: 'Bulgular', icon: 'lightbulb' },
  { path: 'risk', label: 'Risk', icon: 'octagon-alert' },
  { path: 'ara', label: 'Ara', icon: 'search' },
]

/** Yönetici bağlantıları — kullanıcı menüsünde (üst çubuk) ve "Daha fazla" sayfasında; gezinme gruplarında değil. */
export const YONETIM_NAV: readonly NavItem[] = [
  { path: 'iceri-aktar', label: 'İçeri Aktar', adminOnly: true },
  { path: 'ayarlar', label: 'Ayarlar', adminOnly: true },
]

/**
 * Adresin gezinme öğesi (ilk yol parçası; /analizler/fiyat → Analizler). Gezinmede olmayan adres → null.
 * GİZLİ ekranları (GIZLI_NAV) TANIMAZ — yetkiden bağımsız bir yerde gizli ekranın adı sızmasın (Tur 37-J2). Kabuk ve
 * geçmiş adı `auth/yetki.tsx` `gorunurNavItem` kullanır: gizli ekran yalnız oturumda açıksa tanınır.
 */
export function navItemOf(pathname: string): NavItem | null {
  const ilk = pathname.split('/').filter(Boolean)[0] ?? ''
  return NAV.find((n) => n.path === ilk) ?? null
}
