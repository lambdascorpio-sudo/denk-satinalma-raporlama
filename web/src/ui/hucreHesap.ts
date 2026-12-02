/**
 * Denk UI — tablo hücre seçiminin SAF mantığı (iş alanından bağımsız): ekrandaki Türkçe biçimli metni ham sayıya
 * çevirme, aralık / birleşim, seçim özeti (toplam · ortalama · sayı) ve Excel'e yapıştırılabilir TSV.
 * DOM ve olay işleyişi `HucreSecimi.tsx`'te; bu dosya test edilebilir saf işlevlerdir.
 * Kural (pano yalan söylemez): yalnız sayıya çözülen hücre toplanır; farklı para birimi/birim karışıksa toplam YOK.
 */
import { fmtInt, fmtSayi } from './format'

export interface Hucre {
  r: number
  c: number
}
/** Sürükleme/Shift aralığı: başladığı hücre (çapa) ve şu anki uç; dikdörtgen. */
export interface Aralik {
  capa: Hucre
  uc: Hucre
}
export interface SayiDegeri {
  deger: number
  /** 'TRY' | 'USD' … (para) · '%' · birim sözcüğü · null (çıplak sayı) */
  birim: string | null
}
/** Bir hücrenin okunan değeri: ekrandaki metin ve (varsa) ham sayı — sanal ızgara veriden verir. */
export interface HucreDegeri {
  metin: string
  ham?: number | null
}
export interface Ozet {
  hucre: number
  sayi: number
  toplam: number | null
  ortalama: number | null
  birim: string | null
  karisik: 'para birimi' | 'birim' | null
}

const SIMGE: Record<string, string> = {
  '₺': 'TRY',
  TL: 'TRY',
  TRY: 'TRY',
  $: 'USD',
  '€': 'EUR',
  '£': 'GBP',
}
const OLCEK: Record<string, number> = {
  bin: 1e3,
  mn: 1e6,
  milyon: 1e6,
  mr: 1e9,
  milyar: 1e9,
}
const SAYI =
  /^([+-])?\s*([%₺$€£])?\s*([+-])?\s*(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)\s*(bin|mn|mr|milyon|milyar)?\s*([%₺$€£]|[A-Za-zÇĞİÖŞÜçğıöşü]{1,12})?$/i

/** Para birimi kodu mu (üç büyük harf)? */
export const paraBirimiMi = (b: string | null): boolean => b !== null && /^[A-Z]{3}$/.test(b)

function birimAdi(ham: string | undefined): string | null {
  if (!ham) return null
  if (ham === '%') return '%'
  const s = SIMGE[ham] ?? SIMGE[ham.toUpperCase()]
  if (s) return s
  if (/^[A-Z]{3}$/.test(ham)) return ham
  return ham.toLocaleLowerCase('tr-TR')
}

/** Ekrandaki metin → ham sayı + birim; sayı değilse null ("—", tarih, kod, ad). */
export function sayiCoz(metin: string): SayiDegeri | null {
  const s = metin
    .replace(/[\u00a0\u202f\u2009]/g, ' ')
    .replace(/[\u2212\u2013]/g, '-')
    .trim()
  if (!s) return null
  // W43 (DENETIM 4): vade hücresi "Peşin" = 0 gün (birimsiz vade sayısıyla aynı sınıf) — ortalama/toplam onu da sayar
  if (s.toLocaleLowerCase('tr-TR') === 'peşin') return { deger: 0, birim: null }
  const m = SAYI.exec(s)
  if (!m) return null
  const [, isaret1, onSimge, isaret2, govde, olcek, sonSimge] = m
  if (onSimge && sonSimge && onSimge !== '%' && sonSimge !== '%') return null
  let deger = Number((govde ?? '').replace(/\./g, '').replace(',', '.'))
  if (!Number.isFinite(deger)) return null
  if (olcek) deger = yuvarla(deger * (OLCEK[olcek.toLocaleLowerCase('tr-TR')] ?? 1))
  if (isaret1 === '-' || isaret2 === '-') deger = -deger
  return { deger, birim: birimAdi(onSimge ?? sonSimge) }
}

const yuvarla = (v: number) => Math.round(v * 1e10) / 1e10

/** Aralığın kapsadığı hücreler (satır sonra sütun sırasıyla); sürükleme yönünden bağımsız. */
export function aralikHucreleri(a: Aralik): Hucre[] {
  const r1 = Math.min(a.capa.r, a.uc.r)
  const r2 = Math.max(a.capa.r, a.uc.r)
  const c1 = Math.min(a.capa.c, a.uc.c)
  const c2 = Math.max(a.capa.c, a.uc.c)
  const l: Hucre[] = []
  for (let r = r1; r <= r2; r++) for (let c = c1; c <= c2; c++) l.push({ r, c })
  return l
}

/** Aralıkların birleşimi — çakışan hücre bir kez; `var` verilirse tabloda olmayan konum düşer. Sıra: satır, sütun. */
export function birlesim(araliklar: readonly Aralik[], varMi?: (h: Hucre) => boolean): Hucre[] {
  const gor = new Map<string, Hucre>()
  for (const a of araliklar)
    for (const h of aralikHucreleri(a)) {
      const k = `${h.r}:${h.c}`
      if (!gor.has(k) && (!varMi || varMi(h))) gor.set(k, h)
    }
  return [...gor.values()].sort((x, y) => x.r - y.r || x.c - y.c)
}

/** Seçimin özeti: yalnız sayıya çözülen hücreler toplanır; birim (para birimi dahil) tek değilse toplam yok. */
export function ozetle(hucreler: readonly HucreDegeri[]): Ozet {
  const sayilar: SayiDegeri[] = []
  for (const h of hucreler) {
    const coz = sayiCoz(h.metin)
    if (typeof h.ham === 'number' && Number.isFinite(h.ham)) sayilar.push({ deger: h.ham, birim: coz?.birim ?? null })
    else if (coz) sayilar.push(coz)
  }
  const birimler = new Set(sayilar.map((s) => s.birim))
  const bos: Ozet = {
    hucre: hucreler.length,
    sayi: sayilar.length,
    toplam: null,
    ortalama: null,
    birim: null,
    karisik: null,
  }
  if (!sayilar.length) return bos
  if (birimler.size > 1)
    return {
      ...bos,
      karisik: [...birimler].some(paraBirimiMi) ? 'para birimi' : 'birim',
    }
  const toplam = yuvarla(sayilar.reduce((t, s) => t + s.deger, 0))
  return {
    ...bos,
    toplam,
    ortalama: yuvarla(toplam / sayilar.length),
    birim: sayilar[0]!.birim,
  }
}

function birimli(v: number, birim: string | null): string {
  const n = fmtSayi(v, 2) ?? '—'
  if (birim === '%') return v < 0 ? `-%${n.replace('-', '')}` : `%${n}`
  return birim ? `${n} ${birim === 'TRY' ? 'TL' : birim}` : n // kod TRY kalır, ekranda tek yazım "TL" (Tur 47-C)
}

/** Şerit metni: "Seçili N hücre · Toplam X · Ortalama Y · Sayı Z" (karışıkta toplam yerine "para birimi karışık"). */
export function ozetMetni(o: Ozet): string {
  const p = [`Seçili ${fmtInt(o.hucre) ?? '0'} hücre`]
  if (o.karisik) p.push(`${o.karisik} karışık`)
  else if (o.toplam !== null && o.ortalama !== null) p.push(`Toplam ${birimli(o.toplam, o.birim)}`, `Ortalama ${birimli(o.ortalama, o.birim)}`)
  p.push(`Sayı ${fmtInt(o.sayi) ?? '0'}`)
  return p.join(' · ')
}

/** Tek hücrenin TSV değeri: sayı ham (binliksiz, simgesiz, Türkçe ondalık virgülü); metin tek satır; "—" boş. */
export function tsvDegeri(metin: string, ham?: number | null): string {
  if (typeof ham === 'number' && Number.isFinite(ham)) return String(ham).replace('.', ',')
  const coz = sayiCoz(metin)
  if (coz) return String(coz.deger).replace('.', ',')
  const s = metin
    .replace(/[\t\r\n]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  return s === '—' ? '' : s
}

/** Seçili hücrelerin kapsadığı satır × sütun ızgarası (Excel'e yapıştırılır); seçilmeyen konum boş kalır. */
export function tsv(hucreler: readonly Hucre[], deger: (h: Hucre) => string | HucreDegeri): string {
  const secili = new Set(hucreler.map((h) => `${h.r}:${h.c}`))
  const satirlar = [...new Set(hucreler.map((h) => h.r))].sort((a, b) => a - b)
  const sutunlar = [...new Set(hucreler.map((h) => h.c))].sort((a, b) => a - b)
  return satirlar
    .map((r) =>
      sutunlar
        .map((c) => {
          if (!secili.has(`${r}:${c}`)) return ''
          const d = deger({ r, c })
          return typeof d === 'string' ? tsvDegeri(d) : tsvDegeri(d.metin, d.ham)
        })
        .join('\t'),
    )
    .join('\n')
}
