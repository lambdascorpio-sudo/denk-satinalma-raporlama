/**
 * Miktar / birim fiyat NEDEN sözlüğü — TEK kaynak (Tur 42). Sunucu anahtarları: rapor_motoru.MIKTAR_NEDENLERI,
 * Excel raporlar.neden_metni, tasarruf `quantity_reason` (metrikler.birim_nedeni). Rapor sihirbazı, Gelişmiş görünüm ve
 * Teklifler sayfası buradan okur; pytest eşitlik testi (test_t41b_miktar) sunucuyla birebirliği korur.
 */
import { str } from './kapsam'

/** Motorun miktar nedeni ANAHTARI → Türkçe metin. */
export const MIKTAR_NEDEN_METNI: Readonly<Record<string, string>> = {
  kalem_yok: 'iptal dışı kalem yok',
  birim_yok: 'birimi bilinmeyen kalem var',
  birim_karisik: 'birden çok birim — toplanmaz',
  miktar_yok: 'miktarı boş ya da ≤ 0 kalem var',
  para_birimi_karisik: 'birden çok para birimi — fiyat ortalanmaz (kur çevrilmez)',
  fiyat_miktar_yok: 'fiyatı ve miktarı dolu kalem yok',
  // Tur 43 T2: teklif birim fiyatı nedenleri (rapor_motoru.TEKLIF_FIYAT_NEDENLERI)
  teklif_yok: 'bu dönemde teklif yok',
  teklif_birim_yok: 'birimi bilinmeyen teklif var',
  urun_karisik: 'birden çok ürün — teklif fiyatı karşılaştırılmaz',
  firma_karisik: 'birden çok firma — teklifler firmaya özgüdür, birlikte verilmez',
  teklif_verisi_yok: 'görünür teklif kaydı yok — teklif dökümü yüklenmemiş olabilir',
  teklif_gizli: 'teklif kayıtları veri yetkinizle görünmüyor',
  // Tur 45-E2: kalemin evrak tipi teklif analizi kapsamı dışında (rapor_motoru.TEKLIF_FIYAT_NEDENLERI)
  evrak_disi: 'evrak tipi teklif analizine girmiyor (Ayarlar › Teklif evrakı)',
}

/** Neden anahtarını metne çevirir; bilinmeyen anahtar "veri yok" (ham anahtar ASLA görünmez), boş → null. */
export const miktarNedenMetni = (v: unknown): string | null => {
  const k = str(v)
  if (k === null) return null
  return (Object.hasOwn(MIKTAR_NEDEN_METNI, k) ? MIKTAR_NEDEN_METNI[k] : undefined) ?? 'veri yok'
}
