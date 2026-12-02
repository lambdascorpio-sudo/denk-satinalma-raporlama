/**
 * Alan süzgeçleri — URL'de `f=<alan>:<değer1>|<değer2>` (tekrarlanabilir), sunucu sözleşmesiyle BİREBİR
 * (app/filters.py): alanlar arası VE, alan içinde VEYA; boş değer = "(boş)" kovası; değerdeki `|` ve `\`
 * ters bölüyle kaçılır. Firma/yıl ile aynı mekanizma: durum adreste, paylaşılan bağlantı alıcının yetkisiyle açılır.
 * Tur 46-B (Mesaj 34): koşullu süzgeç `alan~koşul:değer` (Tur 45-C sözdizimi, RAPOR-45C) artık tam seçimdir — `op`
 * taşır, çip olarak çizilir ve API'ye gider. Koşullu süzgeç birleşmez (her biri ayrı VE); `alan:a` ≡ `alan~in:a`.
 */

/** Sunucu koşulları (RAPOR-45C): liste in/nin · metin · sayı/para · tarih (göreli dahil) · bos/dolu. */
export const KOSULLAR = ['in', 'nin', 'icerir', 'baslar', 'esit', 'esit_degil', 'gt', 'ge', 'lt', 'le', 'arasinda', 'bos', 'dolu', 'bu_ay', 'son_30', 'bu_ceyrek', 'bu_yil', 'gecen_yil'] as const
export type Kosul = (typeof KOSULLAR)[number]
/** Değer almayan koşullar (adreste `alan~bos:`). */
export const DEGERSIZ: readonly Kosul[] = ['bos', 'dolu', 'bu_ay', 'son_30', 'bu_ceyrek', 'bu_yil', 'gecen_yil']
export const GORELI: readonly Kosul[] = ['bu_ay', 'son_30', 'bu_ceyrek', 'bu_yil', 'gecen_yil']

/** /api/filters/fields `tur` (SOZLESME): liste · metin · sayi · para · tarih. */
export type AlanTuru = 'liste' | 'metin' | 'sayi' | 'para' | 'tarih'
export const ALAN_TURLERI: readonly AlanTuru[] = ['liste', 'metin', 'sayi', 'para', 'tarih']
/** Türe göre koşul sırası (Mesaj 34 karar 3; sözlük Mesaj 30 tablo filtresiyle aynı). */
export const TUR_KOSULLARI: Readonly<Record<AlanTuru, readonly Kosul[]>> = {
  liste: ['in', 'nin', 'bos', 'dolu'],
  metin: ['icerir', 'baslar', 'esit', 'esit_degil', 'bos', 'dolu'],
  sayi: ['esit', 'esit_degil', 'gt', 'ge', 'lt', 'le', 'arasinda', 'bos', 'dolu'],
  para: ['esit', 'esit_degil', 'gt', 'ge', 'lt', 'le', 'arasinda', 'bos', 'dolu'],
  tarih: ['bu_ay', 'son_30', 'bu_ceyrek', 'bu_yil', 'gecen_yil', 'arasinda', 'bos', 'dolu'],
}
/** Alan açılınca hazır gelen koşul — Tutar "arasında" ile açılır (karar 6). */
export const VARSAYILAN_KOSUL: Readonly<Record<AlanTuru, Kosul>> = { liste: 'in', metin: 'icerir', sayi: 'arasinda', para: 'arasinda', tarih: 'bu_ay' }
/** Alan türünün küçük işareti (karar 3): ≡ liste · Aa metin · # sayı · 31 tarih. */
export const TUR_ISARETI: Readonly<Record<AlanTuru, string>> = { liste: '≡', metin: 'Aa', sayi: '#', para: '#', tarih: '31' }

/** Koşul düğmesinin adı (panel ve telefon). */
export const KOSUL_ADI: Readonly<Record<Kosul, string>> = {
  in: 'şunlardan biri',
  nin: 'şunlar hariç',
  icerir: 'içerir',
  baslar: 'ile başlar',
  esit: '=',
  esit_degil: '≠',
  gt: '>',
  ge: '≥',
  lt: '<',
  le: '≤',
  arasinda: 'arasında',
  bos: 'boş',
  dolu: 'dolu',
  bu_ay: 'bu ay',
  son_30: 'son 30 gün',
  bu_ceyrek: 'bu çeyrek',
  bu_yil: 'bu yıl',
  gecen_yil: 'geçen yıl',
}

export interface AlanSecimi {
  /** 'evrak_tipi' | 'alan:<anahtar>' */
  alan: string
  /** dolu değerler (tekrarsız, sıralı); arasinda: [alt, üst]; tek değerli koşul: [x]; değersiz koşul: [] */
  degerler: string[]
  /** "(boş)" kovası seçili mi (yalnız klasik seçim ve nin) */
  bos: boolean
  /** koşul; yok = klasik "şunlardan biri" (`alan:a|b`) */
  op?: Exclude<Kosul, 'in'>
}

const STD_AD = /^[a-z_]{1,32}$/
const ANAHTAR = /^[a-z0-9_]{1,64}$/
export const ALAN_ONEK = 'alan:'
export const SUZGEC_EN_COK = 20

/** Boşluk kümesi — sunucu app/filters.py BOSLUK ile BİREBİR (KAPI B2). String.trim() KULLANILMAZ: daha geniş küme kırpar. */
export const BOSLUK = ' \t\n\r\v\f   　﻿'

export function boslukKirp(v: string): string {
  let a = 0
  let b = v.length
  while (a < b && BOSLUK.includes(v.charAt(a))) a++
  while (b > a && BOSLUK.includes(v.charAt(b - 1))) b--
  return v.slice(a, b)
}

export function degerKacir(v: string): string {
  return v.replace(/\\/g, '\\\\').replace(/\|/g, '\\|')
}

export function degerleriAyir(metin: string): string[] {
  const out: string[] = []
  let cur = ''
  for (let i = 0; i < metin.length; i++) {
    const ch = metin[i]
    if (ch === '\\' && i + 1 < metin.length && (metin[i + 1] === '|' || metin[i + 1] === '\\')) {
      cur += metin[i + 1]
      i++
      continue
    }
    if (ch === '|') {
      out.push(cur)
      cur = ''
    } else cur += ch
  }
  out.push(cur)
  return out
}

/** Tek `f` parametresi → seçim; biçim bozuksa null (adreste kalır ama API'ye gitmez, çip çizgili görünür). */
export function parseF(raw: string): AlanSecimi | null {
  const onek = raw.startsWith(ALAN_ONEK) ? ALAN_ONEK : ''
  const gov = raw.slice(onek.length)
  const i = gov.indexOf(':')
  if (i < 0) return null
  const j = gov.indexOf('~')
  const kosullu = j > 0 && j < i
  const ad = gov.slice(0, kosullu ? j : i)
  if (!(onek ? ANAHTAR : STD_AD).test(ad)) return null
  const opHam = kosullu ? gov.slice(j + 1, i) : 'in'
  if (!(KOSULLAR as readonly string[]).includes(opHam)) return null
  const op = opHam as Kosul
  const ham = gov.slice(i + 1)
  const alan = onek + ad
  if (op === 'in' || op === 'nin') {
    const degerler: string[] = []
    let bos = false
    for (const v of degerleriAyir(ham)) {
      const t = boslukKirp(v)
      if (!t) bos = true
      else if (!degerler.includes(t)) degerler.push(t)
    }
    return op === 'nin' ? { alan, degerler, bos, op } : { alan, degerler, bos }
  }
  if (DEGERSIZ.includes(op)) return { alan, degerler: [], bos: false, op }
  if (op === 'arasinda') {
    const p = degerleriAyir(ham).map(boslukKirp)
    if (p.length !== 2 || !p[0] || !p[1]) return null
    return { alan, degerler: p, bos: false, op }
  }
  // tek değerli koşul da kaçışı çözer (sunucu _degerleri_ayir ile aynı): `a\|b` → "a|b"; yazarken formatF yeniden kaçışlar
  // (Tur 46 doğrulama B2: çözülmezse gidiş-dönüşte `a\\|b` olup sunucu yanlış metni arıyordu)
  const parcalar = degerleriAyir(ham)
  if (parcalar.length !== 1) return null
  const tek = boslukKirp(parcalar[0] ?? '')
  if (!tek) return null
  return { alan, degerler: [tek], bos: false, op }
}

export function formatF(s: AlanSecimi): string {
  if (!s.op) {
    const parts = s.degerler.map(degerKacir)
    if (s.bos) parts.push('')
    return `${s.alan}:${parts.join('|')}`
  }
  let deger = ''
  if (s.op === 'nin') deger = [...s.degerler.map(degerKacir), ...(s.bos ? [''] : [])].join('|')
  else if (s.op === 'arasinda') deger = s.degerler.slice(0, 2).map(degerKacir).join('|')
  else if (!DEGERSIZ.includes(s.op)) deger = degerKacir(s.degerler[0] ?? '')
  return `${s.alan}~${s.op}:${deger}`
}

/** Seçim boş mu (uygulanacak bir şey yok)? Değersiz koşul her zaman doludur. */
export function secimBos(s: AlanSecimi): boolean {
  if (!s.op || s.op === 'nin') return s.degerler.length === 0 && !s.bos
  if (DEGERSIZ.includes(s.op)) return false
  if (s.op === 'arasinda') return s.degerler.length < 2 || !s.degerler[0] || !s.degerler[1]
  return !s.degerler[0]
}

/**
 * Adresteki tüm f'ler → seçimler, ADRES SIRASIYLA (huni sırası). Klasik `alan:a|b` aynı alanda birleşir (VEYA);
 * koşullu süzgeç birleşmez (her biri ayrı VE; aynısı iki kez yazılmışsa tek sayılır). Bozuk olanlar `bozuk`ta.
 */
export function readSuzgecler(all: string[]): { secimler: AlanSecimi[]; bozuk: string[] } {
  const out: AlanSecimi[] = []
  const by = new Map<string, AlanSecimi>()
  const gorulen = new Set<string>()
  const bozuk: string[] = []
  for (const raw of all) {
    const s = parseF(raw)
    if (!s || secimBos(s)) {
      bozuk.push(raw)
      continue
    }
    if (s.op) {
      const k = formatF(s)
      if (!gorulen.has(k)) {
        gorulen.add(k)
        out.push(s)
      }
      continue
    }
    const e = by.get(s.alan)
    if (e) {
      for (const v of s.degerler) if (!e.degerler.includes(v)) e.degerler.push(v)
      e.bos = e.bos || s.bos
    } else {
      const yeni = { ...s, degerler: [...s.degerler] }
      by.set(s.alan, yeni)
      out.push(yeni)
    }
  }
  return { secimler: out, bozuk }
}

/** Tur 45-C: ham `f` koşullu sözdiziminde mi (`alan~koşul:değer`)? Tur 46-B'den beri parseF de ayrıştırır. */
export function kosulluMu(raw: string): boolean {
  const onek = raw.startsWith(ALAN_ONEK) ? ALAN_ONEK : ''
  const gov = raw.slice(onek.length)
  const i = gov.indexOf(':')
  const j = gov.indexOf('~')
  return i > 0 && j > 0 && j < i && (onek ? ANAHTAR : STD_AD).test(gov.slice(0, j))
}

/** Seçimin kimliği (çip anahtarı, huni sırası): adresteki biçimi. */
export function secimAnahtari(s: AlanSecimi): string {
  return formatF(s)
}

/**
 * Seçimleri adrese yazar (f'ler baştan kurulur; sayfalama başa döner). Boş seçim alanı kaldırır. Adresteki koşullu
 * süzgeç `secimler`de yoksa AYNEN korunur (yalnız klasik seçimleri veren eski çağıranlar onu düşürmesin); varsa bir
 * kez yazılır. Süzgeç çubuğu tam yazım için `yazSuzgecler` kullanır (koşullu çip de kaldırılabilsin).
 */
export function writeSuzgecler(sp: URLSearchParams, secimler: AlanSecimi[]): URLSearchParams {
  const next = yazSuzgecler(sp, secimler)
  const yazilan = new Set(next.getAll('f'))
  for (const raw of sp.getAll('f').filter(kosulluMu)) {
    const s = parseF(raw)
    const k = s ? formatF(s) : raw
    if (!yazilan.has(k)) {
      yazilan.add(k)
      next.append('f', raw)
    }
  }
  return next
}

/** Tam yazım: adresteki f'lerin yerine YALNIZ verilen seçimler (sırasıyla) — koşullu dahil. */
export function yazSuzgecler(sp: URLSearchParams, secimler: AlanSecimi[]): URLSearchParams {
  const next = new URLSearchParams(sp)
  next.delete('f')
  for (const s of secimler) if (!secimBos(s)) next.append('f', formatF(s))
  next.delete('sayfa')
  return next
}

/** "Evrak tipi = PO002 veya (boş)" — dayanak / KPI altı / 0 kayıt cümlesi için tek biçim. */
export function secimMetni(label: string, degerEtiketleri: string[], bos: boolean): string {
  const v = [...degerEtiketleri, ...(bos ? ['(boş)'] : [])]
  if (v.length <= 2) return `${label} = ${v.join(' veya ')}`
  return `${label} = ${v.slice(0, 2).join(', ')} +${v.length - 2}`
}

// ── Koşul metni (çip değeri ve kapsam satırı) — sunucu `alan_suzgec_ozeti` ile aynı Türkçe ──────────────
const NF = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 4 })
function sayiYaz(v: string): string {
  const n = Number(v)
  return v !== '' && Number.isFinite(n) ? NF.format(n) : v
}
function tarihYaz(v: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v)
  return m ? `${m[3]}.${m[2]}.${m[1]}` : v
}

/** Liste değerlerinin kısa yazımı: "PO001" · "PO001 +2" · "(boş)". */
export function listeMetni(degerler: string[], bos: boolean): string {
  const all = [...degerler, ...(bos ? ['(boş)'] : [])]
  return all.length <= 1 ? (all[0] ?? '') : `${all[0]} +${all.length - 1}`
}

/**
 * Çip değeri: "PO001 hariç" · "10.000–50.000 TL" · "> 50.000 TL" · "içerir “demir”" · "bu ay" · "boş".
 * `etiketler`: sunucunun değer adları (kod sözlüğü) — sayısı değerlerle tutarsa onlar yazılır.
 */
export function kosulMetni(s: AlanSecimi, tur?: AlanTuru, etiketler?: string[]): string {
  const v = etiketler && etiketler.length === s.degerler.length ? etiketler : s.degerler
  const birim = tur === 'para' ? ' TL' : ''
  const yaz = (x: string) => (tur === 'tarih' ? tarihYaz(x) : tur === 'sayi' || tur === 'para' ? sayiYaz(x) : x)
  switch (s.op) {
    case undefined:
      return listeMetni(v, s.bos)
    case 'nin':
      return `${listeMetni(v, s.bos)} hariç`
    case 'arasinda':
      return `${yaz(s.degerler[0] ?? '')}–${yaz(s.degerler[1] ?? '')}${birim}`
    case 'icerir':
      return `içerir “${s.degerler[0] ?? ''}”`
    case 'baslar':
      return `ile başlar “${s.degerler[0] ?? ''}”`
    case 'esit':
    case 'esit_degil':
    case 'gt':
    case 'ge':
    case 'lt':
    case 'le':
      return `${KOSUL_ADI[s.op]} ${yaz(s.degerler[0] ?? '')}${birim}`
    default:
      return KOSUL_ADI[s.op]
  }
}

/** Kapsam satırı / dayanak parçası: klasik seçimde "Evrak tipi = PO002 veya (boş)", koşulluda "Tutar: 10.000–50.000 TL". */
export function secimCumlesi(label: string, s: AlanSecimi, tur?: AlanTuru, etiketler?: string[], sunucuMetni?: string): string {
  if (!s.op) {
    const et = etiketler && etiketler.length === s.degerler.length ? etiketler : s.degerler
    return secimMetni(label, et, s.bos)
  }
  return `${label}: ${sunucuMetni || kosulMetni(s, tur, etiketler)}`
}
