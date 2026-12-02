/**
 * Tur 41 — Mesaj 31 "Rapor sihirbazı": saf mantık. Sihirbaz ve Gelişmiş görünüm AYNI rapor nesnesini (veri.ts `Tanim`)
 * düzenler; burada yalnız ekranın sade kelimeleri, hazır dönemler, karşılaştırma kipi, raporun cümlesi, Atla
 * varsayılanları ve sihirbazın söyleyemediği (gelişmiş) ayarlar hesaplanır. Rapor nesnesine YENİ ALAN EKLENMEZ
 * (kayıtlı/zamanlanmış raporlar aynen açılır): dönem kipi ve karşılaştırma kipi tarihlerden geri okunur.
 *
 * Ekran kelimeleri (Mesaj 31 sözlüğü): sihirbaz metninde teknik adlar YOKTUR — `YASAK_KELIMELER` + `yasakBul`
 * (vitest ekranı tarar).
 */
import { fmtDate } from '../../ui/format'
import { GRAFIK_TURLERI, birimliOlcu, darTaban, tabanDegistir, tabanSecenekleri, varsayilanOlcu, type Aralik, type Grafik, type Katalog, type Taban, type Tanim } from './veri'

export type AdimNo = 1 | 2 | 3 | 4 | 5 | 6
export const ADIMLAR: readonly { no: AdimNo; soru: string; kisa: string }[] = [
  { no: 1, soru: 'Ne öğrenmek istiyorsun?', kisa: 'Soru' },
  { no: 2, soru: 'Neyin raporu?', kisa: 'Neyin' },
  { no: 3, soru: 'Hangi dönem?', kisa: 'Dönem' },
  { no: 4, soru: 'Ne görmek istiyorsun?', kisa: 'Sayılar' },
  { no: 5, soru: 'Nasıl gösterelim?', kisa: 'Gösterim' },
  { no: 6, soru: 'Önizleme ve kaydet', kisa: 'Önizleme' },
]
/** Tur 49-Q (karar: "en çok 4 sayı saçma"): sayı seçimi sınırsız (tabanın tüm sayıları); ayırım en çok 4 (sunucu
 *  GRUP_EN_COK) — çapraz tablo ayrıca satır + sütun (2). */
export const AYIRIM_EN_COK = 4

// ── Tarih yardımcıları (yerel takvim; saat dilimi kayması yok) ───────────────────────────────────────────────────────
const iki = (n: number) => String(n).padStart(2, '0')
const iso = (y: number, m: number, d: number) => {
  const t = new Date(y, m - 1, d)
  return `${t.getFullYear()}-${iki(t.getMonth() + 1)}-${iki(t.getDate())}`
}
const parca = (s: string) => s.split('-').map(Number) as [number, number, number]
const ayGun = (y: number, m: number) => new Date(y, m, 0).getDate()
const gunEkle = (s: string, n: number) => {
  const [y, m, d] = parca(s)
  return iso(y, m, d + n)
}
const gunFarki = (a: string, b: string) => {
  const [y1, m1, d1] = parca(a)
  const [y2, m2, d2] = parca(b)
  return Math.round((Date.UTC(y2, m2 - 1, d2) - Date.UTC(y1, m1 - 1, d1)) / 86_400_000)
}
/** "01.01.2026–31.07.2026" (GG.AA.YYYY, iki uç dahil) */
export const aralikMetni = (a: Aralik, ayrac = '–') => `${fmtDate(a.bas) ?? a.bas}${ayrac}${fmtDate(a.bit) ?? a.bit}`

export type DonemKodu = 'bu_ay' | 'gecen_ay' | 'bu_ceyrek' | 'gecen_ceyrek' | 'ytd' | 'gecen_yil' | 'son12' | 'tum' | 'ozel'
export const DONEM_ADI: Record<DonemKodu, string> = {
  bu_ay: 'Bu ay',
  gecen_ay: 'Geçen ay',
  bu_ceyrek: 'Bu çeyrek',
  gecen_ceyrek: 'Geçen çeyrek',
  ytd: 'Yılbaşından bugüne',
  gecen_yil: 'Geçen yıl',
  son12: 'Son 12 ay',
  tum: 'Tüm dönem',
  ozel: 'Özel aralık',
}

/** Hazır dönemler (bugüne göre). "Tüm dönem" aralıksızdır (null); "Özel aralık" listede yok — iki tarih alanı. */
export function hazirDonemler(bugun: Date): { kod: DonemKodu; ad: string; aralik: Aralik | null }[] {
  const y = bugun.getFullYear()
  const m = bugun.getMonth() + 1
  const d = bugun.getDate()
  const b = iso(y, m, d)
  const cBas = Math.floor((m - 1) / 3) * 3 + 1
  const liste: [DonemKodu, Aralik | null][] = [
    ['bu_ay', { bas: iso(y, m, 1), bit: b }],
    ['gecen_ay', { bas: iso(y, m - 1, 1), bit: iso(y, m, 0) }],
    ['bu_ceyrek', { bas: iso(y, cBas, 1), bit: b }],
    ['gecen_ceyrek', { bas: iso(y, cBas - 3, 1), bit: iso(y, cBas, 0) }],   // Tur 42 K1
    ['ytd', { bas: iso(y, 1, 1), bit: b }],
    ['gecen_yil', { bas: iso(y - 1, 1, 1), bit: iso(y - 1, 12, 31) }],
    ['son12', { bas: iso(y, m - 11, 1), bit: b }],
    ['tum', null],
  ]
  return liste.map(([kod, aralik]) => ({ kod, ad: DONEM_ADI[kod], aralik }))
}

export function donemKodu(donem: Aralik | null | undefined, bugun: Date): DonemKodu {
  if (!donem) return 'tum'
  const h = hazirDonemler(bugun).find((x) => x.aralik && x.aralik.bas === donem.bas && x.aralik.bit === donem.bit)
  return h ? h.kod : 'ozel'
}

const GENIS: DonemKodu[] = ['bu_ay', 'bu_ceyrek', 'ytd', 'son12', 'tum']
/** Boş sonuçta "Dönemi genişlet": bir üst hazır dönem (tüm dönemden sonra yok). */
export function genisDonem(kod: DonemKodu): DonemKodu | null {
  if (kod === 'gecen_ay') return 'bu_ceyrek'
  if (kod === 'gecen_ceyrek') return 'son12'
  if (kod === 'gecen_yil' || kod === 'ozel') return 'tum'
  const i = GENIS.indexOf(kod)
  return i >= 0 && i < GENIS.length - 1 ? (GENIS[i + 1] ?? null) : null
}

/** Önceki dönem: ay başı–ay sonu hizalı aralıkta aynı ay sayısı geriye; değilse aynı gün sayısı, hemen öncesi. */
export function oncekiDonem(a: Aralik): Aralik {
  const [y1, m1, d1] = parca(a.bas)
  const [y2, m2, d2] = parca(a.bit)
  if (d1 === 1 && d2 === ayGun(y2, m2)) {
    const ay = (y2 - y1) * 12 + (m2 - m1) + 1
    return { bas: iso(y1, m1 - ay, 1), bit: iso(y1, m1, 0) }
  }
  const n = gunFarki(a.bas, a.bit)
  const bit = gunEkle(a.bas, -1)
  return { bas: gunEkle(bit, -n), bit }
}

/** Geçen yılın aynı dönemi (29 Şubat → 28 Şubat). */
export function gecenYilAyni(a: Aralik): Aralik {
  const geri = (s: string) => {
    const [y, m, d] = parca(s)
    return iso(y - 1, m, Math.min(d, ayGun(y - 1, m)))
  }
  return { bas: geri(a.bas), bit: geri(a.bit) }
}

export type KarsKip = 'onceki' | 'gecen_yil' | 'aralik'
export const KARS_ADI: Record<KarsKip, string> = { onceki: 'Önceki dönemle', gecen_yil: 'Geçen yılın aynı dönemiyle', aralik: 'Başka bir aralıkla' }
const ayni = (a: Aralik, b: Aralik) => a.bas === b.bas && a.bit === b.bit

/** Karşılaştırma: Önceki dönem = c1, Bu dönem = c2 (fark = Bu − Önceki, sunucu kuralı). */
export function karsKur(kip: KarsKip, bu: Aralik, onceki?: Aralik): { c1: Aralik; c2: Aralik } {
  const c1 = kip === 'onceki' ? oncekiDonem(bu) : kip === 'gecen_yil' ? gecenYilAyni(bu) : (onceki ?? oncekiDonem(bu))
  return { c1, c2: bu }
}

export function karsKipi(t: Tanim): KarsKip | null {
  const k = t.karsilastirma
  if (!k) return null
  if (ayni(k.c1, oncekiDonem(k.c2))) return 'onceki'
  if (ayni(k.c1, gecenYilAyni(k.c2))) return 'gecen_yil'
  return 'aralik'
}

// ── Sade kelimeler ───────────────────────────────────────────────────────────────────────────────────────────────────
export const TABAN_KART: Record<Taban, { ad: string; cumle: string; birim: string; parca: string; sinir?: string; tarih: string }> = {
  siparis: { ad: 'Siparişler', cumle: 'Her satır bir sipariş: kime, ne zaman, ne kadar.', birim: 'sipariş', parca: 'Siparişlere göre', tarih: 'sipariş tarihi (yoksa onay tarihi)' },
  kalem: { ad: 'Sipariş satırları', cumle: 'Her satır bir ürün ya da hizmet kalemi.', birim: 'kalem', parca: 'Sipariş satırlarına göre', tarih: 'sipariş tarihi (yoksa onay tarihi)' },
  urun: { ad: 'Ürünler', cumle: 'Her satır bir ürün: ne aldık, kaç kez, kaça.', birim: 'ürün', parca: 'Ürünlere göre', tarih: 'sipariş tarihi (yoksa onay tarihi)' },
  tedarikci: { ad: 'Tedarikçiler', cumle: 'Her satır bir tedarikçi: kime ne kadar.', birim: 'tedarikçi', parca: 'Tedarikçilere göre', tarih: 'sipariş tarihi (yoksa onay tarihi)' },
  firma: { ad: 'Firmalar', cumle: 'Her satır bir grup firması.', birim: 'firma', parca: 'Firmalara göre', tarih: 'sipariş tarihi (yoksa onay tarihi)' },
  tesis: { ad: 'Tesisler', cumle: 'Her satır bir tesis: nerede, ne kadar alındı.', birim: 'tesis', parca: 'Tesislere göre', tarih: 'sipariş tarihi (yoksa onay tarihi)' },
  teklif: {
    ad: 'Teklifler',
    cumle: 'Her satır bir teklif: kim, kaça verdi.',
    birim: 'teklif',
    parca: 'Tekliflere göre',
    sinir: 'Tekliflerde karşılaştırma, çapraz tablo ve alan daraltma yok.',
    tarih: 'teklif tarihi',
  },
  talep: {
    ad: 'Talepler',
    cumle: 'Her satır bir talep kalemi: kim istedi, siparişe döndü mü.',
    birim: 'talep kalemi',
    parca: 'Talep kalemlerine göre',
    sinir: 'Taleplerde karşılaştırma, çapraz tablo ve alan daraltma yok; talepte fiyat yok.',
    tarih: 'talep tarihi',
  },
}
/** Kart sırası (Mesaj 31 adım 2): Talepler Siparişler ile aynı düzeyde, kendi türü (karar 3). */
export const TABAN_SIRASI: readonly Taban[] = ['siparis', 'kalem', 'urun', 'tedarikci', 'firma', 'tesis', 'teklif', 'talep']

// ── Seçilemeyen alanlar (Tur 49-Q) ───────────────────────────────────────────────────────────────────────────────────
// karar: "eklenemese de en azından görmek isterim". Bu raporun türünde seçilemeyen sayı/ayırım soluk + nedeniyle
// listelenir: (1) başka rapor türünde var → "X raporunda yok — Y raporuna geç" (katalogdan); (2) sunucunun
// `gorunmeyen` listesi (yetki yok, veri yüklenmemiş). Seçilemez; rapor nesnesi değişmez.
type Grup = 'siparis' | 'teklif' | 'talep'
const grupOf = (t: Taban): Grup => (t === 'teklif' || t === 'talep' ? t : 'siparis')
const SIPARIS_HEDEF: readonly Taban[] = ['kalem', 'siparis', 'urun', 'tedarikci', 'firma']
export interface Secilemeyen {
  key: string
  title: string
  neden: string
}
export function secilemeyenler(k: Katalog, taban: Taban, tur: 'boyut' | 'olcu'): Secilemeyen[] {
  const liste = (s: { boyutlar: { key: string; title: string; kilitli: string | null }[]; olculer: { key: string; title: string; kilitli: string | null }[] }) =>
    tur === 'boyut' ? s.boyutlar : s.olculer.filter((o) => !o.kilitli)
  const simdiki = tur === 'boyut' ? tabanSecenekleri(k, taban).boyutlar : tabanSecenekleri(k, taban).olculer
  const anahtar = new Set(simdiki.map((x) => x.key))
  const ad = new Set(simdiki.map((x) => x.title.toLocaleLowerCase('tr-TR')))
  const acik = (t: Taban) => k.tabanlar.some((x) => x.key === t && !x.kilitli)
  const hedef: Record<Grup, Taban | undefined> = {
    siparis: SIPARIS_HEDEF.find(acik),
    teklif: acik('teklif') ? 'teklif' : undefined,
    talep: acik('talep') ? 'talep' : undefined,
  }
  const kaynak: Record<Grup, { key: string; title: string }[]> = {
    siparis: liste({ boyutlar: k.boyutlar, olculer: k.olculer }),
    teklif: k.teklif ? liste(k.teklif) : [],
    talep: k.talep ? liste(k.talep) : [],
  }
  const benim = grupOf(taban)
  const bulunan = new Map<string, { title: string; hedefler: Taban[] }>()
  for (const g of ['siparis', 'teklif', 'talep'] as const) {
    const h = hedef[g]
    if (g === benim || !h) continue
    for (const x of kaynak[g]) {
      if (anahtar.has(x.key) || ad.has(x.title.toLocaleLowerCase('tr-TR'))) continue
      const v = bulunan.get(x.key)
      if (v) v.hedefler.push(h)
      else bulunan.set(x.key, { title: x.title, hedefler: [h] })
    }
  }
  const out: Secilemeyen[] = [...bulunan].map(([key, v]) => ({
    key,
    title: v.title,
    neden: `${TABAN_KART[taban].ad} raporunda yok — ${v.hedefler.map((h) => `"${TABAN_KART[h].ad}"`).join(' ya da ')} raporuna geç`,
  }))
  const gorulen = new Set([...anahtar, ...bulunan.keys()])
  for (const x of k.gorunmeyen) {
    // Tur 77: kapı kapalıyken tesis "seçilemeyen" listesinde de adıyla görünmez (sunucu ekranı kapalı teklif/talep listesinden yazar)
    if (x.key === 'tesis' && !k.boyutlar.some((b) => b.key === 'tesis')) continue
    if (x.tur !== tur || (x.grup !== benim && x.grup !== 'hepsi') || gorulen.has(x.key)) continue
    gorulen.add(x.key)
    out.push({ key: x.key, title: x.title, neden: x.neden })
  }
  return out
}
/** Aynı nedenli seçilemeyenler bir arada (ekranda neden bir kez yazılır). */
export function nedeneGore(xs: readonly Secilemeyen[]): { neden: string; ogeler: Secilemeyen[] }[] {
  const m = new Map<string, Secilemeyen[]>()
  for (const x of xs) m.set(x.neden, [...(m.get(x.neden) ?? []), x])
  return [...m].map(([neden, ogeler]) => ({ neden, ogeler }))
}

const OLCU_KART: Record<string, { ad: string; anlam: string }> = {
  harcama: { ad: 'Harcama', anlam: 'TL; dövizli kalem sipariş günü kuruyla' },
  siparis_sayisi: { ad: 'Sipariş sayısı', anlam: 'farklı sipariş no' },
  kalem_sayisi: { ad: 'Kalem sayısı', anlam: 'sipariş satırı' },
  tedarikci_sayisi: { ad: 'Tedarikçi sayısı', anlam: 'farklı tedarikçi' },
  // motor "tam teslim"i teslim durumundan sayar, termine bakmaz — ad buna göre (pano yalan söylemez)
  otif: { ad: 'Tam teslim', anlam: 'teslim durumu tam olan kalem · durumu bilinen kalemden' },
  teslim_suresi: { ad: 'Teslim süresi', anlam: 'siparişten stok girişine · ortalama gün' },
  teklif_sayisi: { ad: 'Teklif sayısı', anlam: 'her teklif bir kez' },
  teklif_tedarikci_sayisi: { ad: 'Teklif veren tedarikçi', anlam: 'farklı tedarikçi' },
  teklif_tutari: { ad: 'Teklif tutarı', anlam: 'TL; teklifin kendi kuruyla' },
  talep_kalem_sayisi: { ad: 'Talep kalemi', anlam: 'her talep satırı' },
  talep_sayisi: { ad: 'Talep sayısı', anlam: 'farklı talep no' },
  siparise_donen: { ad: 'Siparişe dönen kalem', anlam: 'talep no bağıyla sipariş kalemi olan' },
  donusum_orani: { ad: 'Siparişe dönüş', anlam: 'dönen kalem ÷ tüm kalem' },
  bekleme_gun: { ad: 'Ortalama bekleme', anlam: 'talepten ilk siparişe · gün' },
}
const KILIT_NEDENI: Record<string, string> = {
  onceki_alim_pct: 'aynı ürünün önceki siparişiyle eşleşme henüz kurulmadı',
  en_ucuz_farki: 'teklif kalemi ile sipariş kalemi henüz eşlenmiyor',
  kazanim: 'teklif sonucu dökümde yok',
}
/** Katalogdan gelen başlık sade değilse (parantezli teknik açıklama) yalnız ilk kısmı. */
const sadeBaslik = (title: string) => title.split(' — ')[0]?.replace(/\s*\(.*\)\s*$/, '').trim() || title

/** Sayı kartı: bilinen anahtar sade adıyla; katalogda yeni gelen sayı (başka işten) kendi başlığıyla — liste dinamik.
 *  Birimi karışabilen sayı (miktar, birim fiyat) toplanmaz: "ürüne göre ayırınca" (karar 4). */
export function olcuKarti(key: string, title: string): { ad: string; anlam: string } {
  const bilinen = OLCU_KART[key]
  if (bilinen) return bilinen
  const birimli = /miktar|birim_fiyat|fiyat/.test(key)
  return { ad: sadeBaslik(title), anlam: birimli ? 'aynı birimde; ürüne göre ayırınca' : '' }
}
export const kilitNedeni = (key: string): string => KILIT_NEDENI[key] ?? 'henüz hesaplanmıyor'
export const kilitAdi = (title: string): string => sadeBaslik(title)

export const GRAFIK_ADI: Record<Grafik, string> = { cubuk: 'Çubuk', cizgi: 'Çizgi', yigilmis: 'Yığılmış %', isi: 'Isı haritası' }
export { GRAFIK_TURLERI }

const kucuk = (s: string) => s.toLocaleLowerCase('tr-TR')
const ve = (xs: string[]) => (xs.length <= 1 ? xs.join('') : `${xs.slice(0, -1).join(', ')} ve ${xs[xs.length - 1]}`)
/** Tur 63-D (karar: cümle/ray/alt çubuk tüm sayıları tek tek yazıp taşıyordu): 3'ten çok sayı → ilk ikisi + "ve N sayı daha" */
const kisaVe = (xs: string[]) => (xs.length <= 3 ? ve(xs) : `${xs.slice(0, 2).join(', ')} ve ${xs.length - 2} sayı daha`)
const kisaNokta = (xs: string[]) => (xs.length <= 3 ? xs.join(' · ') : `${xs.slice(0, 2).join(' · ')} · +${xs.length - 2} sayı`)
const olcuAdlari = (t: Tanim, k: Katalog) => {
  const sec = tabanSecenekleri(k, t.taban).olculer
  return t.olculer.map((o) => olcuKarti(o, sec.find((x) => x.key === o)?.title ?? o).ad)
}
const boyutAdi = (t: Tanim, k: Katalog, dim: string) => tabanSecenekleri(k, t.taban).boyutlar.find((b) => b.key === dim)?.title ?? dim
/** "aya göre", "firmaya göre" — Türkçe yönelme eki (son ünlü + kaynaştırma). */
export function goreEki(ad: string): string {
  const s = kucuk(sadeBaslik(ad))
  const unlu = [...s].reverse().find((c) => 'aeıioöuü'.includes(c)) ?? 'e'
  const son = s[s.length - 1] ?? ''
  const kalin = 'aıou'.includes(unlu)
  const ek = kalin ? 'a' : 'e'
  return `${s}${'aeıioöuü'.includes(son) ? `y${ek}` : ek} göre`
}

export type Gorunum = 'liste' | 'capraz' | 'grafik'
export const gorunumu = (t: Tanim): Gorunum => (t.pivot ? 'capraz' : t.grafik ? 'grafik' : 'liste')

function donemParcasi(t: Tanim, yil: number | null): string {
  if (t.donem) return aralikMetni(t.donem)
  return yil ? `${yil} yılı` : 'tüm dönem'
}
function karsParcasi(t: Tanim): string | null {
  const kip = karsKipi(t)
  if (!kip || !t.karsilastirma) return null
  if (kip === 'onceki') return 'önceki dönemle karşılaştırmalı'
  if (kip === 'gecen_yil') return 'geçen yılın aynı dönemiyle karşılaştırmalı'
  return `${aralikMetni(t.karsilastirma.c1)} ile karşılaştırmalı`
}
function gosterimParcasi(t: Tanim, k: Katalog): string | null {
  const p: string[] = []
  if (t.gruplar.length) p.push(`${t.gruplar.map((g) => kucuk(sadeBaslik(boyutAdi(t, k, g)))).join(' › ')} ayrımıyla`)
  const g = gorunumu(t)
  if (g === 'capraz' && t.pivot) p.push(`çapraz tablo: satırda ${kucuk(boyutAdi(t, k, t.pivot.satir))}, sütunda ${kucuk(boyutAdi(t, k, t.pivot.sutun))}`)
  if (g === 'grafik' && t.grafik) p.push(`${kucuk(GRAFIK_ADI[t.grafik])} grafik`)
  return p.length ? p.join(' · ') : null
}

export interface Parca {
  adim: AdimNo
  metin: string
}
/** Raporun cümlesi (imza an, karar 1): her CEVAPLANAN adım tıklanabilir bir parça ekler (parça adımını bilir). */
export function cumleParcalari(t: Tanim, k: Katalog, cevap: ReadonlySet<number>, yil: number | null): Parca[] {
  const p: Parca[] = []
  if (cevap.has(2)) p.push({ adim: 2, metin: TABAN_KART[t.taban].parca })
  if (cevap.has(4)) p.push({ adim: 4, metin: kucuk(kisaVe(olcuAdlari(t, k))) })
  if (cevap.has(3)) {
    p.push({ adim: 3, metin: donemParcasi(t, yil) })
    const kp = karsParcasi(t)
    if (kp) p.push({ adim: 3, metin: kp })
  }
  if (cevap.has(5)) {
    const g = gosterimParcasi(t, k)
    if (g) p.push({ adim: 5, metin: g })
  }
  return p
}
export const cumleMetni = (p: readonly Parca[]): string => p.map((x) => x.metin).join(' · ')

/** Hazır sorunun tarifi (karar 2, yeşil satır): "Tedarikçiler · aya göre · harcama". */
export function tarifMetni(t: Tanim, k: Katalog): string {
  const p = [TABAN_KART[t.taban].ad]
  t.gruplar.forEach((g) => p.push(goreEki(boyutAdi(t, k, g))))
  p.push(kucuk(olcuAdlari(t, k).join(', ')))
  if (t.grafik) p.push(`${kucuk(GRAFIK_ADI[t.grafik])} grafik`)
  return p.join(' · ')
}

function siraMetni(t: Tanim, k: Katalog): string {
  if (t.siralama.alan === 'etiket') return `ada göre ${t.siralama.yon === 'azalan' ? 'Z’den A’ya' : 'A’dan Z’ye'}`
  const key = t.siralama.alan.slice(5)
  const sec = tabanSecenekleri(k, t.taban).olculer
  return `${goreEki(olcuKarti(key, sec.find((x) => x.key === key)?.title ?? key).ad)} ${t.siralama.yon === 'azalan' ? 'büyükten küçüğe' : 'küçükten büyüğe'}`
}
const GORUNUM_ADI: Record<Gorunum, string> = { liste: 'liste', capraz: 'çapraz tablo', grafik: 'grafik' }

/** Rayda adımın cevabı (kısa cümle). */
export function adimOzeti(adim: AdimNo, t: Tanim, k: Katalog, yil: number | null, ek?: { soru?: string | null; sayi?: string | null }): string {
  if (adim === 1) return ek?.soru ?? 'Kendim kurayım'
  if (adim === 2) return [TABAN_KART[t.taban].ad, ek?.sayi].filter(Boolean).join(' · ')
  if (adim === 3) {
    const kp = karsKipi(t)
    const d = t.donem ? aralikMetni(t.donem, ' – ') : donemParcasi(t, yil)
    return kp ? `${d} · ${kucuk(KARS_ADI[kp])}` : d
  }
  if (adim === 4) return kisaNokta(olcuAdlari(t, k))
  if (adim === 5) {
    const ayir = t.gruplar.length ? t.gruplar.map((g) => sadeBaslik(boyutAdi(t, k, g))).join(' › ') : TABAN_KART[t.taban].ad
    return `${ayir} başına · ${siraMetni(t, k)} · ${GORUNUM_ADI[gorunumu(t)]}`
  }
  return ''
}

/** Atla (karar 7): cevaplanmamış adımda varsayılanı uygular; cevaplanmışta seçim AYNEN kalır. Cümle her iki halde de
 *  ne kullanılacağını söyler — rayda "Atlandı · …". */
export function atlaVarsayilani(adim: AdimNo, t: Tanim, k: Katalog, bugun: Date, cevaplandi: boolean): { cumle: string; uygula: (x: Tanim) => Tanim } {
  const ayni = (x: Tanim) => x
  if (adim === 2) {
    if (cevaplandi) return { cumle: TABAN_KART[t.taban].ad, uygula: ayni }
    return { cumle: TABAN_KART.kalem.ad, uygula: (x) => (x.taban === 'kalem' ? x : tabanDegistir(x, 'kalem', k)) }
  }
  if (adim === 3) {
    if (cevaplandi) {
      const kp = karsKipi(t)
      return { cumle: `${t.donem ? DONEM_ADI[donemKodu(t.donem, bugun)] : 'Tüm dönem'} · ${kp ? kucuk(KARS_ADI[kp]) : 'karşılaştırma yok'}`, uygula: ayni }
    }
    const ytd = hazirDonemler(bugun).find((d) => d.kod === 'ytd')?.aralik ?? null
    return { cumle: 'Yılbaşından bugüne · karşılaştırma yok', uygula: (x) => ({ ...x, donem: ytd, karsilastirma: null }) }
  }
  if (adim === 4) {
    if (cevaplandi) return { cumle: kisaNokta(olcuAdlari(t, k)), uygula: ayni }
    const v = varsayilanOlcu(t.taban)
    const sec = tabanSecenekleri(k, t.taban).olculer
    return {
      cumle: olcuKarti(v, sec.find((o) => o.key === v)?.title ?? v).ad,
      uygula: (x) => ({ ...x, olculer: [v], siralama: { alan: `olcu:${v}`, yon: 'azalan' }, pivot: x.pivot ? { ...x.pivot, deger: v } : null }),
    }
  }
  if (adim === 5) {
    if (cevaplandi) return { cumle: adimOzeti(5, t, k, null), uygula: ayni }
    const ilk = t.olculer[0] ?? varsayilanOlcu(t.taban)
    const sec = tabanSecenekleri(k, t.taban).olculer
    return {
      cumle: `ayırım yok · ${goreEki(olcuKarti(ilk, sec.find((o) => o.key === ilk)?.title ?? ilk).ad)} · liste`,
      uygula: (x) => ({ ...x, gruplar: [], siralama: { alan: `olcu:${ilk}`, yon: 'azalan' }, pivot: null, grafik: null }),
    }
  }
  return { cumle: '', uygula: ayni }
}

/** Sihirbazın adımlarıyla SÖYLEYEMEDİĞİ ayarlar (karar 10): silinmez, adım 5'te kutuda ve rayda sayıyla yazılır. */
export function gelismisAyarlar(t: Tanim, k: Katalog): string[] {
  const out: string[] = []
  if (t.pivot && t.karsilastirma) out.push('Çapraz tablo ve karşılaştırma birlikte')
  if (t.pivot && t.grafik) out.push('Çapraz tablo ve grafik birlikte')
  // Tur 51-A: varsayılan sınır yok (eskiden 1.000) — sayı varsa kullanıcı bilerek koymuştur
  if (typeof t.limit === 'number') out.push(`Satır sınırı ${t.limit}`)
  const ko = t.karsilastirma?.olcu
  if (ko && ko !== t.olculer[0]) {
    const sec = tabanSecenekleri(k, t.taban).olculer
    out.push(`Karşılaştırılan sayı: ${olcuKarti(ko, sec.find((o) => o.key === ko)?.title ?? ko).ad}`)
  }
  if (t.karsilastirma && t.donem && !ayni(t.karsilastirma.c2, t.donem)) out.push('Bu dönem rapor döneminden farklı')
  return out
}

/** Seçili, birimi satıra göre değişen sayılar (miktar, ortalama birim fiyat): bunlarla karşılaştırma ve çapraz tablo
 *  yapılamaz (sunucu 400 — dönemler/hücreler arasında birim farklı olabilir). Sade adlarıyla. */
export function birimliSecili(t: Tanim, k: Katalog): string[] {
  const sec = tabanSecenekleri(k, t.taban).olculer
  return t.olculer
    .filter((o) => birimliOlcu(o, sec.find((x) => x.key === o)?.bicim))
    .map((o) => olcuKarti(o, sec.find((x) => x.key === o)?.title ?? o).ad)
}
export const birimliNedeni = (adlar: string[], ne: 'karşılaştırma' | 'çapraz tablo') =>
  `Bu sayılarla ${ne} yapılamaz: ${adlar.join(' · ')} (birim satıra ve döneme göre değişebilir).`

/** Konu → en yakın tür ("Benzerini kendim kurayım", hazır sayfadan). */
export function benzerTaban(konu: string): Taban {
  if (/talep/.test(konu)) return 'talep'
  if (/teklif|tasarruf/.test(konu)) return 'teklif'
  if (/ekip|kisi/.test(konu)) return 'kalem'
  if (/teslim|karne|tedarik/.test(konu)) return 'tedarikci'
  return 'siparis'
}

/** Tür için dar sınırlar (çapraz tablo / karşılaştırma / alan daraltma yok). */
export const sinirli = (t: Taban): boolean => darTaban(t)

// ── Yasak kelimeler (Mesaj 31 anayasa 1) ─────────────────────────────────────────────────────────────────────────────
export const YASAK_KELIMELER = ['taban', 'kayıt türü', 'ölçü', 'boyut', 'pivot', 'Ç1', 'Ç2', 'alan süzgeci', 'tanım', 'beyaz liste', 'additive', 'kapsam dışı'] as const
const kacis = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
/** Metinde geçen yasak kelimeler (kelime başında, büyük/küçük harf duyarsız; liste sırasıyla). */
export function yasakBul(metin: string): string[] {
  // "ölçü birimi" (birim) günlük Türkçedir; yasak olan teknik "ölçü" (metrik) anlamı — Tur 43 KAPI kararı
  const m = metin.toLocaleLowerCase('tr-TR').replace(/ölçü birim/gu, 'birim')
  return YASAK_KELIMELER.filter((w) => new RegExp(`(^|[^\\p{L}\\p{N}])${kacis(w.toLocaleLowerCase('tr-TR'))}`, 'u').test(m))
}

/** Sunucunun reddetme metni (400) teknik adlar taşır ("Pivot sütunu en çok 60 değer", "Bu ölçü talep tabanında yok").
 *  Sihirbaz ve Gelişmiş görünüm onu sade kelimeyle yazar (karar 11/12). Çeviriden sonra hâlâ teknik ad kalırsa metin
 *  uydurulmaz: genel cümle döner — ekran yasak kelime taşımaz. Kelime sınırı Türkçe harfle (\b ASCII'dir). */
const SADE: readonly [RegExp, string][] = [
  [/(?<!\p{L})Pivot sütunu en çok (\d+) değer \((\d+) var\) — süzgeç ekleyin/gu, 'Çapraz tablonun sütununda en çok $1 değer olabilir ($2 var) — dönemi ya da firmayı daraltın'],
  [/(?<!\p{L})Pivot(?!\p{L})/gu, 'Çapraz tablo'],
  [/(?<!\p{L})pivot(?!\p{L})/gu, 'çapraz tablo'],
  [/(?<!\p{L})Ç1(?!\p{L})/gu, 'önceki dönem'],
  [/(?<!\p{L})Ç2(?!\p{L})/gu, 'bu dönem'],
  [/(?<!\p{L})karsilastirma:/gu, 'Karşılaştırma:'],
  [/(?<!\p{L})olculer(?!\p{L})/gu, 'Sayılar'],
  [/(?<!\p{L})Alan süzgeci/gu, 'Alan çipi'],
  [/(?<!\p{L})alan süzgeci/gu, 'alan çipi'],
  [/(?<!\p{L})ölçüsü(?!\p{L})/gu, 'sayısı'],
  [/(?<!\p{L})Ölçü(?!\p{L})/gu, 'Sayı'],
  [/(?<!\p{L})ölçü(?!\p{L})/gu, 'sayı'],
  [/(?<!\p{L})boyutla(?!\p{L})/gu, 'ayırımla'],
  [/(?<!\p{L})Boyut(?!\p{L})/gu, 'Ayırım'],
  [/(?<!\p{L})boyut(?!\p{L})/gu, 'ayırım'],
  [/(?<!\p{L})tabanında(?!\p{L})/gu, 'türünde'],
  [/(?<!\p{L})Taban(?!\p{L})/gu, 'Tür'],
  [/(?<!\p{L})taban(?!\p{L})/gu, 'tür'],
  [/(?<!\p{L})Tanım(?!\p{L})/gu, 'Rapor'],
  [/(?<!\p{L})tanım(?!\p{L})/gu, 'rapor'],
]
export const SADE_GENEL_HATA = 'Bu seçim kabul edilmedi; bir önceki adımda seçimi değiştirin'
export function sadeHata(metin: string): string {
  const s = SADE.reduce((m, [r, y]) => m.replace(r, y), metin)
  return yasakBul(s).length ? SADE_GENEL_HATA : s
}
