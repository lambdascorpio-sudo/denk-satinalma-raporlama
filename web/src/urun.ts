/**
 * Tur 94-A: ürün adının web tarafındaki TEK kaynağı (sunucudaki eşi app/surum.py). ui/ iş alanı kelimesi taşımaz:
 * ad kabuğa/giriş ekranına prop ile geçer. index.html ve manifest.webmanifest düz dosya olduğundan adı elle taşır;
 * eşitliği src/test/t94a-hakkinda.test.tsx denetler. GELISTIRICI: imza (Hakkında + giriş ekranı sağ alt köşesi); eposta /
 * linkedin null ise o bağlantı çizilmez, ikisi de null ise imza tıklanamaz düz yazı.
 */
export const URUN_KISA = 'Denk'
export const URUN_ALT = 'Satınalma Raporlama'
export const URUN_ADI = `${URUN_KISA} ${URUN_ALT}`
export interface Gelistirici {
  ad: string
  eposta: string | null
  linkedin: string | null
}
export const GELISTIRICI: Gelistirici = { ad: 'Sercan Başar', eposta: 'sercan_basar@windowslive.com', linkedin: 'https://www.linkedin.com/in/sercanbasar/' }
