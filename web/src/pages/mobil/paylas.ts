/**
 * Paylaşılan bağlantı (Tur 4 M3, madde 3): bağlantı YALNIZ URL durumunu taşır — süzgeç, ekran,
 * sekme, açık çekmece/risk anahtarı. Tutar, ad listesi, sonuç gibi VERİ taşımaz; alıcı açınca kendi
 * oturumu ve kendi firma yetkisiyle sunucudan çeker (sunucu süzer; yetkisiz firma → 403).
 */
import { metniKopyala } from '../../ui/panoya'

/**
 * Paylaşılan bağlantıya girebilen sorgu anahtarları ve DEĞER BİÇİMLERİ — tek kaynak. Değer yalnız sayı
 * (kimlik, yıl) ya da sabit ekran/sekme adı olabilir; ad, tutar, serbest metin biçime uymaz ve düşer (KAPI B4).
 */
export const PAYLASIM_BICIMLERI: Readonly<Record<string, RegExp>> = {
  firma: /^[1-9]\d{0,8}$/,
  yil: /^\d{4}$/,
  cekmece: /^(siparis|tedarikci|urun):[1-9]\d{0,9}(:[a-z-]{1,20})?$/,
  risk: /^(gecikmis|kalem|fatura|onay|tekkaynak):[1-9]\d{0,9}$/, // T15D: kalem eklendi; eski dört biçim aynen geçer
  gorunum: /^[a-z-]{1,20}$/,
  duzey: /^(fk|kt)$/,
}
export const PAYLASIM_ANAHTARLARI = Object.keys(PAYLASIM_BICIMLERI)

/** Uygulamanın taban yolu (main.tsx BrowserRouter basename ve vite `base` ile aynı). */
export const TABAN = '/app'

export function paylasimBaglantisi(origin: string, pathname: string, search: string): string {
  const inSp = new URLSearchParams(search)
  const out = new URLSearchParams()
  for (const [k, re] of Object.entries(PAYLASIM_BICIMLERI)) {
    for (const v of inSp.getAll(k)) if (re.test(v)) out.append(k, v)
  }
  const s = out.toString()
  const path = pathname.startsWith('/') ? pathname : `/${pathname}`
  return `${origin}${TABAN}${path}${s ? `?${s}` : ''}`
}

export type PaylasimSonucu = 'paylasildi' | 'kopyalandi' | 'vazgecildi' | 'olmadi'

/** Cihazın paylaşım sayfası varsa onu, yoksa panoya kopyalamayı kullanır. Metin + bağlantı; veri yok. */
export async function baglantiyiPaylas(url: string, baslik: string): Promise<PaylasimSonucu> {
  const nav = typeof navigator !== 'undefined' ? navigator : undefined
  if (nav && typeof nav.share === 'function') {
    try {
      await nav.share({ title: baslik, url })
      return 'paylasildi'
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') return 'vazgecildi'
    }
  }
  return (await metniKopyala(url)) ? 'kopyalandi' : 'olmadi'
}

export const PAYLASIM_NOTU = 'Bağlantı yalnız ekranı ve süzgeci taşır, veriyi taşımaz; alıcı kendi yetkisiyle görür. Yalnız şirket ağında açılır.'
