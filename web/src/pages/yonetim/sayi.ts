/**
 * Türkçe sayı girişi — tek ayrıştırıcı (Tur 4 M2-b denetim B8).
 * "50.000" = elli bin (nokta binlik ayracı), "2,5" = iki buçuk (virgül ondalık), "1.234,56" birlikte.
 * Belirsiz ya da tanınmayan biçim HATA döner — sessiz yorum/yuvarlama YOK:
 *   "2.5" (nokta binlik değilse ondalık mı?) · "1.23" · "0.500" · "abc" · "1e3" · boş.
 * Tam sayı alanına ondalık girilirse hata (sunucu int() ile sessizce keserdi).
 */
export type SayiSonuc = { ok: true; value: number } | { ok: false; error: string }

const DUZ = /^\d+(,\d+)?$/
// binlik gruplu biçimde ilk grup 0 ile başlayamaz: "0.500" (yarım mı, beş yüz mü?) belirsiz → hata
const GRUPLU = /^[1-9]\d{0,2}(\.\d{3})+(,\d+)?$/

export function trSayi(raw: string, opts: { tamsayi?: boolean; min?: number } = {}): SayiSonuc {
  const s = raw.trim().replace(/\s/g, '') // \s bölünmez boşluğu da kapsar
  if (!s) return { ok: false, error: 'Değer girin' }
  const neg = s.startsWith('-') || s.startsWith('−')
  const body = neg ? s.slice(1) : s
  if (!DUZ.test(body) && !GRUPLU.test(body)) {
    return { ok: false, error: 'Sayı biçimi tanınmadı — binlik için nokta, ondalık için virgül (ör. 50.000 ya da 2,5)' }
  }
  const [tam, ondalik] = body.split(',')
  if (opts.tamsayi && ondalik !== undefined) return { ok: false, error: 'Tam sayı olmalı — ondalık girmeyin' }
  const v = Number(`${neg ? '-' : ''}${tam!.replace(/\./g, '')}${ondalik !== undefined ? `.${ondalik}` : ''}`)
  if (!Number.isFinite(v)) return { ok: false, error: 'Sayı çok büyük' }
  if (opts.min !== undefined && v < opts.min) return { ok: false, error: `En az ${opts.min} olmalı` }
  return { ok: true, value: v }
}
