/**
 * Tur 63-E — KISA BAŞLIK SÖZLÜĞÜ (tek kaynak; sunucu eşi app/services/kisaltmalar.py, pytest test_t63e_basliklar
 * birebirliği korur). karar 2026-10-18: "kısa başlık, üzerine gelince info… BUNU HER TABLODA YAPMAN LAZIM".
 *
 * Her sütun üç alan taşır: `kisa` (ekran/Excel/PDF başlığı, ≤ KISA_EN_COK) · `ad` (tam ad) · `aciklama` (birim, kur,
 * dahil/hariç — başlığa değil ipucuna). Aynı kavram her yerde aynı kısaltma: kısaltma YALNIZ KELIMELER'den.
 *
 * Eşik gerekçesi (15): kullanıcının örneklerinin en uzunu "Diğer tklf ort." 15 karakter; tipik para hücresi
 * "12.345.678 TL" 13 karakter + sıralama oku ≈ 15. Daha uzun başlık sütunun verisinden geniş olur.
 */
export const KISA_EN_COK = 15

/** Kavram → kısaltma (küçük harf). Kısaltma yalnız başlık eşiği aşınca uygulanır. */
export const KELIMELER: Readonly<Record<string, string>> = {
  ortalama: 'ort.',
  sipariş: 'sip.',
  teklif: 'tklf',
  tedarikçi: 'ted.',
  miktar: 'mkt.',
  numarası: 'no',
  tarihi: 'tar.',
  yüzde: '%',
}

/** Değeri olmayan hücrenin TEK metni — neden hücreye yazılmaz, ipucuna (title) ve Excel notuna gider. */
export const VERI_YOK = 'veri yok'

export interface Baslik {
  kisa: string
  ad: string
  aciklama: string | null
}

/** Kelime kelime sözlükten kısaltır (yalnız eşik aşılınca); yine sığmazsa sığan en uzun baş kelimeler. Sunucu `_kisalt` eşi. */
export function kisalt(ad: string): string {
  if (ad.length <= KISA_EN_COK) return ad
  const w = ad.split(/\s+/).filter(Boolean)
  const k = w.map((x, i) => {
    const y = Object.hasOwn(KELIMELER, x.toLocaleLowerCase('tr-TR')) ? KELIMELER[x.toLocaleLowerCase('tr-TR')]! : x
    return i === 0 && y && y[0] === y[0]!.toLocaleLowerCase('tr-TR') && x[0] !== x[0]!.toLocaleLowerCase('tr-TR')
      ? y[0]!.toLocaleUpperCase('tr-TR') + y.slice(1)
      : y
  })
  const s = k.join(' ')
  if (s.length <= KISA_EN_COK) return s
  let bas = k[0] ?? ''
  for (const x of k.slice(1)) {
    if (bas.length + 1 + x.length > KISA_EN_COK) break
    bas = `${bas} ${x}`
  }
  return bas.length <= KISA_EN_COK ? bas : `${bas.slice(0, KISA_EN_COK - 1).trimEnd()}.`
}

/** Serbest başlık → kisa/ad/aciklama: parantez içi açıklamaya gider ("Ay (teklif tarihi)" → "Ay" + "teklif tarihi"). */
export function baslikBol(title: string): Baslik {
  const t = title.trim()
  const m = /^([^()]+?)\s*\((.+)\)\s*$/.exec(t)
  const ad = m ? m[1]!.trim() : t
  return { kisa: kisalt(ad), ad, aciklama: m ? m[2]!.trim() : null }
}

/** Sunucu alanlarını okur; eski yanıtta (kisa yok) başlıktan türetir — ekran kırılmaz. */
export function baslikOku(x: { title?: string | null; kisa?: unknown; ad?: unknown; aciklama?: unknown }): Baslik {
  const kisa = typeof x.kisa === 'string' && x.kisa.trim() ? x.kisa.trim() : null
  if (!kisa) return baslikBol(x.title ?? '')
  const ad = typeof x.ad === 'string' && x.ad.trim() ? x.ad.trim() : kisa
  return { kisa, ad, aciklama: typeof x.aciklama === 'string' && x.aciklama.trim() ? x.aciklama.trim() : null }
}

/** Başlığın ipucu metni (native title / ekran okuyucu): "Tam ad — açıklama"; söyleyecek yoksa null. */
export function baslikIpucu(b: Baslik): string | null {
  if (b.kisa === b.ad && !b.aciklama) return null
  return b.aciklama ? `${b.ad} — ${b.aciklama}` : b.ad
}

/** Tur 63-E EK-2 — liste kataloğu sütun başlığı (sunucu `katalog_kisa` eşi): sunucunun `kisa`sı (sözlük `KATALOG_KISA`,
 *  app/services/kisaltmalar.py) eşiğe sığıyor ve addan kısaysa önce o (Tur 94-E: ad eşiğe sığsa da — "Para birimi" → "PB";
 *  tam ad ipucunda); sayfanın daha kısa ad yazması korunur ("Ürün", sunucu "Malzeme"); yoksa ad eşiğe sığıyorsa kendisi; o da değilse (eski yanıt / sayfanın yerel sütunu) `baslikBol` kısaltması.
 *  Sonuç her durumda ≤ KISA_EN_COK. */
export function kisaBaslik(ad: string, kisa?: string | null): string {
  const a = ad.trim()
  const k = typeof kisa === 'string' ? kisa.trim() : ''
  if (k && k.length <= KISA_EN_COK && (a.length > KISA_EN_COK || k.length < a.length)) return k
  return a.length <= KISA_EN_COK ? a : baslikBol(a).kisa
}
