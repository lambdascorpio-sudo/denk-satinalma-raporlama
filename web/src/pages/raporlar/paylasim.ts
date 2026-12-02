/**
 * Raporlar 3/3 (Mesaj 28 karar 7–8) — paylaşım, zamanlama ve "Gelen raporlar"ın saf mantığı.
 * Sözleşme: docs/MIMARI.md "Paylaşım · zamanlama · Gelen raporlar". Karar sunucuda: okuyan/alıcı KENDİ yetkisiyle görür;
 * "Onun gözüyle" sunucuda hedef ∩ bakan yetkisiyle hesaplanır — burada yalnız okuma ve metin.
 */
import { fmtDate, fmtInt } from '../../ui/format'
import { RAPOR_IZIN_NEDENI } from '../../auth/yetki'
import { TESIS_ALANI } from '../../shell/filters'
import { readSuzgecler } from '../../shell/suzgec'
import { KIRILIMLAR, SIRALAR, hazirOku, hucreMetni, sayiMetni, type HazirSonuc } from './hazir'
import { haricOku, type HaricBlok } from './haric'

type Obj = Record<string, unknown>
const obj = (v: unknown): Obj | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v : null)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const dizi = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])

/** KAPI 2026-10-13: rolde üç özel izin (rapor.kur · rapor.paylas · rapor.zamanla — sunucu zorlaması tur50-c). Bu
 * ekranlar izni PROP olarak alır (varsayılan açık); kaynağı birleştirmede KAPI bağlar. Kapalı eylem gizlenmez:
 * kilitli + neden. */
export interface RaporIzni {
  kur: boolean
  paylas: boolean
  zamanla: boolean
}
export const TUM_IZIN: RaporIzni = { kur: true, paylas: true, zamanla: true }
/** Tur 50-M: metinler 50-C'nin tek kaynağından (sunucu 403 `detail` ile aynı). */
export const IZIN_NEDENI: Record<keyof RaporIzni, string> = {
  kur: RAPOR_IZIN_NEDENI['rapor.kur'],
  paylas: RAPOR_IZIN_NEDENI['rapor.paylas'],
  zamanla: RAPOR_IZIN_NEDENI['rapor.zamanla'],
}

export type HedefTur = 'kullanici' | 'profil'
export interface Hedef {
  tur: HedefTur
  id: number
  ad: string
  profil: string | null
  kisi: number
}
/** "Tüm kullanıcılar" = profil 0 (eski "paylaşılan"): bugün ve sonra açılan herkes, kendi yetkisiyle */
export const TUM_KULLANICILAR = 0

export function hedefOku(v: unknown): Hedef | null {
  const o = obj(v)
  if (!o || (o.tur !== 'kullanici' && o.tur !== 'profil') || num(o.id) === null) return null
  return {
    tur: o.tur,
    id: num(o.id) as number,
    ad: str(o.ad) ?? '—',
    profil: str(o.profil),
    kisi: num(o.kisi) ?? 0,
  }
}

export const hedefAnahtari = (h: Pick<Hedef, 'tur' | 'id'>) => `${h.tur}:${h.id}`

export interface Alicilar {
  kullanicilar: {
    id: number
    ad: string
    profil: string | null
    ben: boolean
  }[]
  profiller: { id: number; ad: string; kisi: number }[]
  tum: Hedef | null
}

export function alicilarOku(v: unknown): Alicilar {
  const o = obj(v) ?? {}
  return {
    kullanicilar: dizi(o.kullanicilar)
      .map(obj)
      .filter((x): x is Obj => !!x && num(x.id) !== null)
      .map((x) => ({
        id: num(x.id) as number,
        ad: str(x.ad) ?? '—',
        profil: str(x.profil),
        ben: x.ben === true,
      })),
    profiller: dizi(o.profiller)
      .map(obj)
      .filter((x): x is Obj => !!x && num(x.id) !== null)
      .map((x) => ({
        id: num(x.id) as number,
        ad: str(x.ad) ?? '—',
        kisi: num(x.kisi) ?? 0,
      })),
    tum: hedefOku(o.tum_kullanicilar),
  }
}

/** Seçilebilir alıcılar tek listede (arama kutusu için): önce profiller, sonra kişiler; seçilenler hariç. */
export function aliciSecenekleri(a: Alicilar, secili: Pick<Hedef, 'tur' | 'id'>[]): Hedef[] {
  const var_ = new Set(secili.map(hedefAnahtari))
  const tum: Hedef[] = [
    ...(a.tum ? [a.tum] : []),
    ...a.profiller.map((p) => ({
      tur: 'profil' as const,
      id: p.id,
      ad: p.ad,
      profil: null,
      kisi: p.kisi,
    })),
    ...a.kullanicilar.map((k) => ({
      tur: 'kullanici' as const,
      id: k.id,
      ad: k.ben ? `Ben · ${k.ad}` : k.ad,
      profil: k.profil,
      kisi: 1,
    })),
  ]
  return tum.filter((h) => !var_.has(hedefAnahtari(h)))
}

export function hedefAltMetni(h: Hedef): string {
  if (h.tur === 'kullanici') return h.profil ? `· ${h.profil}` : ''
  if (h.id === TUM_KULLANICILAR) return `· ${fmtInt(h.kisi) ?? '—'} kişi · herkes kendi yetkisiyle`
  return `· profil · ${fmtInt(h.kisi) ?? '—'} kişi`
}

export interface AliciGorunumu {
  ayni: boolean | null
  kapsam: string | null
  bos: string | null
  sayilar: { ad: string; deger: number | string | null; birim: string }[]
  /** Mesaj 39 karar 7: alıcının satır sayısı (alıcı ∩ bakan — yalnız sayı) ve bakanın kendi satır sayısı */
  satir: number | null
  benimSatir: number | null
}

export function aliciGorunumuOku(v: unknown): AliciGorunumu | null {
  const o = obj(v)
  if (!o) return null
  return {
    ayni: typeof o.ayni === 'boolean' ? o.ayni : null,
    kapsam: str(o.kapsam),
    bos: str(o.bos),
    sayilar: dizi(o.sayilar)
      .map(obj)
      .filter((x): x is Obj => !!x)
      .map((x) => ({
        ad: str(x.ad) ?? '',
        deger: typeof x.deger === 'string' ? x.deger : num(x.deger),
        birim: str(x.birim) ?? '',
      })),
    satir: num(o.satir),
    benimSatir: num(o.benim_satir),
  }
}

/** Mesaj 39 karar 7 — gönderim öncesi yetki durumu: aynı görür · kendi yetkisiyle görür · gönderilemez (pasif). */
export type OnizlemeDurumu = 'bekliyor' | 'hata' | 'ayni' | 'farkli' | 'herkes' | 'gonderilemez'

export function onizlemeDurumu(h: Pick<Hedef, 'kisi'>, g: AliciGorunumu | null, yukleniyor: boolean, hatali: boolean): OnizlemeDurumu {
  if (h.kisi === 0) return 'gonderilemez'
  if (yukleniyor) return 'bekliyor'
  if (hatali || !g) return 'hata'
  if (g.bos) return 'gonderilemez'
  if (g.ayni === null) return 'herkes'
  return g.ayni ? 'ayni' : 'farkli'
}

/** "aynı görür · 1.723 satır" · "kendi yetkisiyle görür · 214 / 1.723 satır" · "gönderilemez — …". */
export function onizlemeMetni(d: OnizlemeDurumu, g: AliciGorunumu | null): string {
  const satir = g?.satir ?? null
  const benim = g?.benimSatir ?? null
  switch (d) {
    case 'bekliyor':
      return 'Yetkisi kontrol ediliyor…'
    case 'hata':
      return 'yetkisi denetlenemedi'
    case 'gonderilemez':
      return `gönderilemez — ${g?.bos ?? 'profilde etkin kullanıcı yok'}`
    case 'herkes':
      return g?.kapsam ?? 'herkes kendi yetkisiyle görür'
    case 'ayni':
      return `aynı görür${satir !== null ? ` · ${fmtInt(satir)} satır` : ''}`
    case 'farkli':
      return `kendi yetkisiyle görür${satir !== null ? ` · ${fmtInt(satir)}${benim !== null ? ` / ${fmtInt(benim)}` : ''} satır` : ''}`
  }
}

function sayiKisa(s: { ad: string; deger: number | string | null; birim: string }): string {
  if (typeof s.deger === 'string') return `${s.ad} ${s.deger}`
  return `${s.ad} ${s.deger === null ? 'veri yok' : sayiMetni({ deger: s.deger, birim: s.birim })}`
}

/** Alıcı satırının "ne göreceği" metni (karar 7): "sizinle aynı: …" ya da "yalnız A01: …"; boş yetkide "görmez". */
export function aliciMetni(g: Pick<AliciGorunumu, 'ayni' | 'kapsam' | 'bos' | 'sayilar'>): string {
  if (g.bos) return g.bos
  if (g.ayni === null) return g.kapsam ?? 'herkes kendi yetkisiyle görür'
  const sayi = g.sayilar.map(sayiKisa).join(' · ')
  const bas = g.ayni ? 'sizinle aynı' : (g.kapsam ?? 'farklı kapsam')
  return sayi ? `${bas}: ${sayi}` : bas
}

// ─── Zamanlama ────────────────────────────────────────────────────────────────────────────────────────────────────

export type Siklik = 'gunluk' | 'haftalik' | 'aylik'
export type Bicim = 'xlsx' | 'pdf' | 'ikisi'
export type KayanDonem =
  | 'bu_yil'
  | 'gecen_yil'
  | 'tum'
  | 'sabit'
  | 'dun'
  | 'gecen_hafta'
  | 'bu_hafta'
  | 'gecen_ay'
  | 'bu_ay'
  | 'son_7_gun'
  | 'son_30_gun'
  | 'bu_ceyrek'
  | 'gecen_ceyrek'
export const GUNLER = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz'] as const
export const DONEMLER: { value: KayanDonem; label: string }[] = [
  { value: 'bu_yil', label: 'Yılbaşından bugüne' },
  { value: 'gecen_yil', label: 'Geçen yıl' },
  { value: 'tum', label: 'Tüm dönem' },
  { value: 'sabit', label: 'Raporun kendi dönemi' },
]
/** Tur 42 K1 · Tur 78: kayan tarih aralığı — yalnız aralık alan hazır raporda ve rapor oluşturucu kaydında (karşılaştırmasız)
 * sunulur. Tarih hesabı sunucuda tek yerde (`rapor_paylasim.kayan_aralik`); burada yalnız kod ve ad. */
export const ARALIK_DONEMLER: { value: KayanDonem; label: string }[] = [
  { value: 'dun', label: 'Dün' },
  { value: 'gecen_hafta', label: 'Geçen hafta' },
  { value: 'bu_hafta', label: 'Bu hafta' },
  { value: 'gecen_ay', label: 'Geçen ay' },
  { value: 'bu_ay', label: 'Bu ay' },
  { value: 'son_7_gun', label: 'Son 7 gün' },
  { value: 'son_30_gun', label: 'Son 30 gün' },
  { value: 'gecen_ceyrek', label: 'Geçen çeyrek' },
  { value: 'bu_ceyrek', label: 'Bu çeyrek' },
]
/** Sıklığa göre öneri: Pazartesi gönderilen haftalık rapor biten haftayı anlatır. */
export const SIKLIK_ONERISI: Record<Siklik, KayanDonem> = { gunluk: 'dun', haftalik: 'gecen_hafta', aylik: 'gecen_ay' }
/** Rapor türüne göre seçenekler. `hazir`: aralık alan hazır rapor (Sabit aralık tarih girilir); `kayitli`: rapor oluşturucu
 * kaydı (sabit = kendi dönemi); `yok`: aralık almayan rapor, yalnız yıl dönemleri. */
export function donemSecenekleri(tur: 'hazir' | 'kayitli' | 'yok'): { value: KayanDonem; label: string }[] {
  if (tur === 'yok') return DONEMLER
  if (tur === 'kayitli') return [...DONEMLER, ...ARALIK_DONEMLER]
  return [{ value: 'sabit', label: 'Sabit aralık' }, ...ARALIK_DONEMLER, ...DONEMLER.filter((d) => d.value !== 'sabit')]
}
export const donemEtiketi = (d: KayanDonem) => [...DONEMLER, ...ARALIK_DONEMLER].find((x) => x.value === d)?.label ?? d
/** "09.11.2026 08:00: 02.11.2026–08.11.2026" — aralığı olmayan dönemde adı. Değerler sunucudan (`/zamanlamalar/onizle`). */
export function sonrakiAralikMetni(a: { bas: string | null; bit: string | null } | null, donemAdi: string): string {
  return a?.bas && a.bit ? `${fmtDate(a.bas)}–${fmtDate(a.bit)}` : donemAdi
}

export interface Zamanlama {
  id: number
  ad: string
  hazirId: string | null
  raporId: number | null
  siklik: Siklik
  gun: number | null
  saat: string
  siklikMetni: string
  kayanDonem: KayanDonem
  donemMetni: string
  /** Tur 78: saklı sabit aralık · rapor aralık alıyor mu · bir sonraki gönderimin gerçek aralığı */
  bas: string | null
  bit: string | null
  aralikli: boolean
  sonrakiAralik: { bas: string; bit: string } | null
  bicim: Bicim
  veriYoksa: 'gonder' | 'gonderme'
  aktif: boolean
  alicilar: Hedef[]
  aliciSayisi: number
  sahip: string | null
  sonCalisma: string | null
  /** Tur 84: "Şimdi gönder" koşusu arkada sürüyor */
  gonderimSuruyor: boolean
  /** Tur 84: son "Şimdi gönder" kaydının özeti (durum: tamam · hata · atlandi · suruyor · yarim); son_calisma'ya yazılmaz */
  simdiSon: { durum: string; zaman: string } | null
  /** Tur 84: son_sonuc'un tam okuması (kişi sayıları, atlama nedeni); biçim uyumsuzsa null */
  sonGonderim: GonderimSonucu | null
  sonSonuc: {
    gonderilen: number
    alici: number
    bosYetki: number
    veriYok: number
    gonderilmeyen: number
    hata: number
  } | null
  sonraki: string | null
  /** Mesaj 39 karar 9: sonraki 3 gönderim (duraklatılmışta boş) + gönderim geçmişi */
  sonrakiUc: string[]
  gecmis: Kosu[]
}

export interface Kosu {
  vade: string
  gonderilen: number
  bosYetki: number
  veriYok: number
  hata: number
  acilan: number
  hatali: string[]
}

function kosuOku(v: unknown): Kosu | null {
  const o = obj(v)
  if (!o || !str(o.vade)) return null
  return {
    vade: str(o.vade) as string,
    gonderilen: num(o.gonderilen) ?? 0,
    bosYetki: num(o.bos_yetki) ?? 0,
    veriYok: num(o.veri_yok) ?? 0,
    hata: num(o.hata) ?? 0,
    acilan: num(o.acilan) ?? 0,
    hatali: dizi(o.hatali)
      .map(str)
      .filter((x): x is string => !!x),
  }
}

/** Gönderim geçmişi satırı: "2 gitti · 1 açtı · 1 hata: Mert · 1 kişiye veri yok, gönderilmedi" (0 yazılmaz). */
export function kosuMetni(k: Kosu): string {
  return [
    `${k.gonderilen} gitti`,
    k.gonderilen ? `${k.acilan} açtı` : '',
    k.hata ? `${k.hata} hata${k.hatali.length ? `: ${k.hatali.join(', ')}` : ''}` : '',
    k.veriYok ? `${k.veriYok} kişiye veri yok, gönderilmedi` : '',
    k.bosYetki ? `${k.bosYetki} kişiye yetkisi boş, gitmedi` : '',
  ]
    .filter(Boolean)
    .join(' · ')
}

/** Kütüphane rozeti: "Pzt 08:00" · "Her gün 07:30" · "Ayın 1’i 09:00" · "duraklatıldı". */
export function zamanRozeti(z: Pick<Zamanlama, 'aktif' | 'siklik' | 'gun' | 'saat'>): string {
  if (!z.aktif) return 'duraklatıldı'
  if (z.siklik === 'gunluk') return `Her gün ${z.saat}`
  if (z.siklik === 'haftalik') return `${GUNLER[z.gun ?? 0] ?? '—'} ${z.saat}`
  return `Ayın ${z.gun ?? 1}’i ${z.saat}`
}

/** "2026-10-19 08:00" → "Pzt 08:00" (kısa sonraki gönderim). Bozuk metin → zamanMetni. */
export function kisaZaman(s: string | null): string {
  const m = s ? /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(s) : null
  if (!m) return zamanMetni(s)
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
  return `${GUNLER[(d.getDay() + 6) % 7]} ${m[4]}:${m[5]}`
}

/** Karar 9 canlı cümle — pencere ve liste aynı biçimleyiciyi kullanır. */
export function zamanlamaCumlesi(p: { siklik: Siklik; gun: number; saat: string; donem: string; kisi: number; bicim: Bicim; veriYoksa: 'gonder' | 'gonderme'; sonraki?: string | null }): string {
  const ne = p.siklik === 'gunluk' ? `Her gün ${p.saat}` : p.siklik === 'haftalik' ? `Her ${GUNLER[p.gun] ?? '—'} ${p.saat}` : `Her ayın ${p.gun}’i ${p.saat}`
  const kime = p.kisi > 0 ? `${fmtInt(p.kisi)} kişinin Gelen raporlar kutusuna` : 'henüz kimseye'
  const veri = p.veriYoksa === 'gonderme' ? 'veri yoksa gönderilmez' : 'veri yoksa “veri yok” yazılıp gönderilir'
  return `${ne}: “${p.donem}” dönemi, ${kime} ${BICIM_CUMLESI[p.bicim]}; ${veri}.${p.sonraki ? ` ${p.sonraki}.` : ''}`
}

export function zamanlamaOku(v: unknown): Zamanlama | null {
  const o = obj(v)
  if (!o || num(o.id) === null) return null
  const ss = obj(o.son_sonuc)
  const kapsam = obj(o.kapsam)
  const sa = obj(o.sonraki_aralik)
  const saBas = sa ? str(sa.bas) : null
  const saBit = sa ? str(sa.bit) : null
  const simdiSon = obj(o.simdi_son)
  const simdiDurum = simdiSon ? str(simdiSon.durum) : null
  const simdiZaman = simdiSon ? str(simdiSon.zaman) : null
  return {
    id: num(o.id) as number,
    ad: str(o.ad) ?? '—',
    bas: kapsam ? str(kapsam.bas) : null,
    bit: kapsam ? str(kapsam.bit) : null,
    aralikli: o.aralikli === true,
    sonrakiAralik: saBas && saBit ? { bas: saBas, bit: saBit } : null,
    hazirId: str(o.hazir_id),
    raporId: num(o.rapor_id),
    siklik: (['gunluk', 'haftalik', 'aylik'] as const).find((x) => x === o.siklik) ?? 'gunluk',
    gun: num(o.gun),
    saat: str(o.saat) ?? '08:00',
    siklikMetni: str(o.siklik_metni) ?? '',
    kayanDonem: [...DONEMLER, ...ARALIK_DONEMLER].find((d) => d.value === o.kayan_donem)?.value ?? 'bu_yil',
    donemMetni: str(o.donem_metni) ?? '',
    bicim: (['xlsx', 'pdf', 'ikisi'] as const).find((x) => x === o.bicim) ?? 'xlsx',
    veriYoksa: o.veri_yoksa === 'gonderme' ? 'gonderme' : 'gonder',
    aktif: o.aktif === true,
    alicilar: dizi(o.alicilar)
      .map(hedefOku)
      .filter((h): h is Hedef => h !== null),
    aliciSayisi: num(o.alici_sayisi) ?? 0,
    sahip: str(o.sahip),
    sonCalisma: str(o.son_calisma),
    gonderimSuruyor: o.gonderim_suruyor === true,
    simdiSon: simdiDurum && simdiZaman ? { durum: simdiDurum, zaman: simdiZaman } : null,
    sonGonderim: gonderimSonucuOku(o.son_sonuc),
    sonSonuc: ss
      ? {
          gonderilen: num(ss.gonderilen) ?? 0,
          alici: num(ss.alici) ?? 0,
          bosYetki: num(ss.bos_yetki) ?? 0,
          veriYok: num(ss.veri_yok) ?? 0,
          gonderilmeyen: num(ss.gonderilmeyen_veri_yok) ?? 0,
          hata: num(ss.hata) ?? 0,
        }
      : null,
    sonraki: str(o.sonraki),
    sonrakiUc: dizi(o.sonraki_uc)
      .map(str)
      .filter((x): x is string => !!x),
    gecmis: dizi(o.gecmis)
      .map(kosuOku)
      .filter((k): k is Kosu => k !== null),
  }
}

export const zamanlamalarOku = (v: unknown): Zamanlama[] =>
  dizi(v)
    .map(zamanlamaOku)
    .filter((z): z is Zamanlama => z !== null)

/** Tur 89-G: biçim dürüst adıyla — e-posta/ek yok; rapor Gelen raporlar'a düşer, Excel ekli ya da eksiz. PDF'i alıcı
 *  gelen raporda "PDF" ile basar (sunucu PDF üretmez). `ikisi` eski kayıt: Excel ekli ile aynı davranış, yeni kayıtta
 *  seçenek değil (BICIM_SECENEKLERI). */
export const BICIM_ADI: Record<Bicim, string> = {
  xlsx: 'Excel ekli',
  pdf: 'Excel’siz (alıcı PDF olarak basar)',
  ikisi: 'Excel ekli',
}
export const BICIM_SECENEKLERI: readonly Bicim[] = ['xlsx', 'pdf']
const BICIM_CUMLESI: Record<Bicim, string> = { xlsx: 'Excel ekiyle', pdf: 'Excel eki olmadan', ikisi: 'Excel ekiyle' }

/** "8 / 8 gitti" · "3 / 4 · 1 kişiye boş olduğu için gitmedi" (tasarım F). */
export function sonGonderimMetni(z: Zamanlama): string {
  const s = z.sonSonuc
  if (!s) return 'henüz gönderilmedi'
  const ek = [
    s.bosYetki ? `${s.bosYetki} kişiye boş olduğu için gitmedi` : '',
    s.gonderilmeyen ? `${s.gonderilmeyen} kişiye veri yok, gönderilmedi` : '',
    s.hata ? `${s.hata} kişi için üretilemedi` : '',
  ].filter(Boolean)
  return [`${s.gonderilen} / ${s.alici} gitti`, ...ek].join(' · ')
}

/** Tur 84: son gönderimin tarihi. "Şimdi gönder" son_calisma'ya yazmaz (zamanlayıcı vadesi); ikisinin yenisi gösterilir. */
export function sonGonderimZamani(z: Pick<Zamanlama, 'sonCalisma' | 'simdiSon'>): string | null {
  const simdi = z.simdiSon?.zaman ?? null
  return simdi && (!z.sonCalisma || simdi > z.sonCalisma) ? simdi : z.sonCalisma
}

/** Tur 84: "Şimdi gönder" kaydı "hata" ama bazı alıcılara gitti: son_sonuc BU koşunun (vade = başlatma dakikası) ve hem giden
 * hem hata var. Koşu düştüyse son_sonuc önceki koşunundur; onun sayısı bu koşuya yazılmaz. */
function kismiGonderim(z: Pick<Zamanlama, 'simdiSon' | 'sonGonderim'>): GonderimSonucu | null {
  const s = z.sonGonderim
  return z.simdiSon?.durum === 'hata' && s && s.gonderilen > 0 && s.hata > 0 && s.vade === z.simdiSon.zaman ? s : null
}

/** Tur 84: Zamanlananlar "Son gönderim" yazısı: tarih + son sonuç; "Şimdi gönder" yarım kaldıysa sayılar eski koşunundur, yazılmaz. */
export function sonGonderimYazisi(z: Zamanlama): string {
  const zaman = sonGonderimZamani(z)
  if (!zaman) return 'henüz gönderilmedi'
  const yarim = zaman !== z.sonCalisma && (z.simdiSon?.durum === 'yarim' || (z.simdiSon?.durum === 'hata' && !kismiGonderim(z)))
  if (yarim) return `${zamanMetni(zaman)} · Son gönderim tamamlanamadı`
  return z.sonSonuc ? `${zamanMetni(zaman)} · ${sonGonderimMetni(z)}` : zamanMetni(zaman)
}

/** Tur 49-P: bir gönderimin (Paylaş teslimi ya da "Şimdi gönder") sonucu — sessiz başarı yok, sayıyla yazılır. */
export interface GonderimSonucu {
  alici: number
  gonderilen: number
  bosYetki: number
  gonderilmeyen: number
  hata: number
  zatenAlindi: number
  /** Tur 60-B2: kurucunun paylaşma izni yok — başka alıcılara gitmedi (yalnız kendisine) */
  paylasimIzniYok: number
  basarisiz: string[]
  atlandi: string | null
  /** Tur 84: koşunun vadesi ("YYYY-MM-DD SS:DD"); son_sonuc'un hangi koşuya ait olduğunu söyler */
  vade?: string | null
  /** Tur 62-A4 (Ş2): "Şimdi gönder" penceresi içindeki basış — 'suruyor' | 'tamam'; bu basış yeni gönderim başlatmadı.
   * Sayılar ilk koşunun; bilinmiyorsa (koşu sürüyor) sunucu null döner ve `atlandi` açıklar. */
  pencere?: string | null
  /** Tur 84: koşu arkada sürüyor, sayılar henüz yok (sunucu `durum: suruyor`); `alici` gidecek kişi, 0 gönderildi DEĞİL */
  hazirlaniyor?: boolean
  /** Mesaj 39 karar 8: kişi başı sonuç (sunucu döndürmediyse boş — başarı doğrulanamaz) */
  kisiler: GonderimKisi[]
  istekNo: string | null
}

export interface GonderimKisi {
  id: number
  ad: string
  durum: 'gitti' | 'bos_yetki' | 'hata'
  gelenId: number | null
  zaman: string | null
  kod: string | null
}

function kisiOku(v: unknown): GonderimKisi | null {
  const o = obj(v)
  if (!o || num(o.id) === null) return null
  const durum = o.durum === 'gitti' || o.durum === 'bos_yetki' ? o.durum : 'hata'
  return { id: num(o.id) as number, ad: str(o.ad) ?? '—', durum, gelenId: num(o.gelen_id), zaman: str(o.zaman), kod: str(o.kod) }
}

export function gonderimSonucuOku(v: unknown): GonderimSonucu | null {
  const o = obj(v)
  if (o && o.durum === 'suruyor' && num(o.gonderilen) === null)
    return { alici: num(o.alici) ?? 0, gonderilen: 0, bosYetki: 0, gonderilmeyen: 0, hata: 0, zatenAlindi: 0, paylasimIzniYok: 0, basarisiz: [], atlandi: null, kisiler: [], istekNo: null, hazirlaniyor: true }
  if (!o || num(o.gonderilen) === null) return null
  return {
    alici: num(o.alici) ?? 0,
    gonderilen: num(o.gonderilen) ?? 0,
    bosYetki: num(o.bos_yetki) ?? 0,
    gonderilmeyen: num(o.gonderilmeyen_veri_yok) ?? 0,
    hata: num(o.hata) ?? 0,
    zatenAlindi: num(o.zaten_alindi) ?? 0,
    paylasimIzniYok: num(o.paylasim_izni_yok) ?? 0,
    basarisiz: dizi(o.basarisiz)
      .map(str)
      .filter((x): x is string => !!x),
    atlandi: str(o.atlandi),
    vade: str(o.vade),
    pencere: str(o.pencere),
    kisiler: dizi(o.kisiler)
      .map(kisiOku)
      .filter((k): k is GonderimKisi => k !== null),
    istekNo: str(o.istek_no),
  }
}

/** Karar 8: başarı YALNIZ her alıcı için gelen kutusu kaydı (gelen_id) dönünce. "gitti" deyip kayıt kimliği yoksa
 * gitmemiş sayılır. Boş yetkili alıcı önizlemede zaten "gönderilemez"di — hata değil, ayrı sayılır. */
export function paylasimDurumu(s: GonderimSonucu): {
  dogrulandi: boolean
  basarili: boolean
  gidenler: GonderimKisi[]
  gitmeyenler: GonderimKisi[]
  bosYetkili: GonderimKisi[]
} {
  const gidenler = s.kisiler.filter((k) => k.durum === 'gitti' && k.gelenId !== null)
  const bosYetkili = s.kisiler.filter((k) => k.durum === 'bos_yetki')
  const gitmeyenler = s.kisiler.filter((k) => !gidenler.includes(k) && !bosYetkili.includes(k))
  const dogrulandi = s.kisiler.length === s.alici
  return { dogrulandi, basarili: dogrulandi && gitmeyenler.length === 0 && s.hata === 0, gidenler, gitmeyenler, bosYetkili }
}

/** "2 kişinin Gelen raporlar kutusuna düştü · 1 kişiye boş olduğu için gitmedi" (0 yazılmaz). */
export function gonderimMetni(s: GonderimSonucu, ad = 'Gönderim'): string {
  // Tur 84: koşu arkada — sayı yok, "gönderildi" denmez; kişi sayısı bilinmiyorsa yazılmaz
  if (s.hazirlaniyor) return `${ad} hazırlanıyor${s.alici > 0 ? ` (${fmtInt(s.alici)} alıcı)` : ''}. Sonuç Zamanlananlar listesinde görünür.`
  // Tur 62-A4 Ş2: pencere içi basış "gönderilmedi" değildir — ilk basış gönderiyor/gönderdi; sayı bilinmiyorsa uydurulmaz
  if (s.pencere && s.atlandi) return `Yeni gönderim başlatılmadı: ${s.atlandi}`
  if (s.atlandi) return `Gönderilmedi: ${s.atlandi}`
  if (s.alici === 0) return 'Yeni alıcı yok — kimsenin kutusuna yeni kayıt düşmedi'
  const parca = [
    s.gonderilen ? `${s.gonderilen} kişinin “Gelen raporlar” kutusuna düştü` : 'Kimsenin kutusuna düşmedi',
    s.zatenAlindi ? `${s.zatenAlindi} kişi bu gönderimi zaten aldı` : '',
    s.paylasimIzniYok ? `${s.paylasimIzniYok} alıcıya gitmedi: rolünüz paylaşmaya izin vermiyor, yalnız size gönderildi` : '',
    s.bosYetki ? `${s.bosYetki} kişiye yetkisi raporu boşalttığı için gitmedi` : '',
    s.gonderilmeyen ? `${s.gonderilmeyen} kişiye veri yok, gönderilmedi` : '',
    s.hata ? `${s.hata} kişi için üretilemedi${s.basarisiz.length ? `: ${s.basarisiz.join(', ')}` : ''}` : '',
  ].filter(Boolean)
  return parca.join(' · ')
}

/** Tur 84: "Şimdi gönder" sonuç kartının başlığı — `gonderimMetni` ile aynı dallar; kimseye gitmeyene "gönderildi" denmez. */
export function gonderimBasligi(s: GonderimSonucu): string {
  if (s.hazirlaniyor) return 'Gönderim başladı'
  if (s.pencere && s.atlandi) return 'Yeni gönderim başlatılmadı'
  if (s.atlandi) return 'Gönderilmedi'
  if (s.gonderilen === 0) return 'Yeni gönderim olmadı'
  if (s.hata > 0) return 'Kısmen gönderildi'
  return 'Şimdi gönderildi'
}

/** Gönderim hiç kimseye ulaşmadıysa ya da hata varsa uyarı tonunda gösterilir. */
export const gonderimSorunlu = (s: GonderimSonucu) =>
  !s.hazirlaniyor && ((!!s.atlandi && !s.pencere) || s.hata > 0 || s.paylasimIzniYok > 0 || (s.alici > 0 && s.gonderilen === 0 && s.zatenAlindi === 0))

export interface GonderimKarti {
  baslik: string
  metin: string
  sorunlu: boolean
}

/** Sunucu yanıtı okunamadı: "gönderildi" denmez. */
export const GONDERIM_OKUNAMADI: GonderimKarti = { baslik: 'Sonuç okunamadı', metin: 'Gönderim sonucu okunamadı. Gelen raporlar kutusundan kontrol edin.', sorunlu: true }

/** Tur 84: arkadaki koşu bitince "hazırlanıyor" kartının yerine geçecek gerçek sonuç. Satırda bitmiş kayıt yoksa null. */
export function gonderimBitisKarti(z: Zamanlama): GonderimKarti | null {
  const durum = z.simdiSon?.durum
  const kismi = kismiGonderim(z)
  if (kismi) return { baslik: gonderimBasligi(kismi), metin: gonderimMetni(kismi), sorunlu: gonderimSorunlu(kismi) }
  if (durum === 'hata' || durum === 'yarim')
    return { baslik: 'Gönderim tamamlanamadı', metin: 'Rapor hazırlanırken sorun çıktı, kutulara düşmemiş olabilir. Gelen raporlar kutusunu kontrol edip yeniden deneyin.', sorunlu: true }
  const s = z.sonGonderim
  if (durum === 'atlandi') return s?.atlandi ? { baslik: gonderimBasligi(s), metin: gonderimMetni(s), sorunlu: gonderimSorunlu(s) } : { baslik: 'Gönderilmedi', metin: 'Gönderilmedi: zamanlama çalışmadı', sorunlu: true }
  if (durum !== 'tamam') return null
  return s ? { baslik: gonderimBasligi(s), metin: gonderimMetni(s), sorunlu: gonderimSorunlu(s) } : { baslik: 'Gönderim tamamlandı', metin: sonGonderimMetni(z), sorunlu: true }
}

/** Yerel saatle "SS:DD" doğrulaması (sunucu da doğrular). */
export const saatGecerli = (s: string) => /^([01]\d|2[0-3]):[0-5]\d$/.test(s)

// ─── Gelen raporlar ───────────────────────────────────────────────────────────────────────────────────────────────

/** Tur 60-B2: kayıtlı raporun okuyana durumu ve kapalıysa NEDENİ (sunucu RAPOR_ERISIM_MESAJI ile aynı anahtarlar). */
export const RAPOR_ERISIMLERI = ['acik', 'paylasim_kaldirildi', 'hedef_disi', 'paylasilmiyor', 'silindi'] as const
export type RaporErisim = (typeof RAPOR_ERISIMLERI)[number]
export const RAPOR_ERISIM_ROZETI: Record<Exclude<RaporErisim, 'acik'>, string> = {
  paylasim_kaldirildi: 'Paylaşım kaldırıldı',
  hedef_disi: 'Hedefte değilsiniz',
  paylasilmiyor: 'Paylaşılmıyor',
  silindi: 'Rapor silindi',
}

export interface GelenSatir {
  id: number
  baslik: string
  olusma: string
  okundu: boolean
  tur: 'hazir' | 'kayitli' | 'bilgi'
  kurulan: string | null
  /** Tur 49-P: Paylaş ile düşen kayıtta paylaşanın görünen adı. */
  paylasan: string | null
  veriYok: boolean
  dosya: boolean
  hazirId: string | null
  raporId: number | null
  cevap: string | null
  kapsamMetni: string
  /** Sunucunun kapsam kaydı: tesis süzgecinin adı okuyanın listesiyle çözülür (`gelenKapsamMetni`) */
  kapsamHam: Obj | null
  /** Yetki üretildiği andan daraldı / rapor artık görülemiyor: sunucu içeriği vermez (DENETIM-R3). */
  yetkiDegisti: boolean
  yetkiMesaji: string | null
  /** Tur 60-B (BORC B5): kayıtlı rapor okuyana hâlâ açık mı; kapalıysa "Denk'te aç" yerine `raporErisimMesaji` yazılır. */
  raporErisim: RaporErisim | null
  raporErisimMesaji: string | null
}

export interface GelenOzet {
  soru: string
  cevap: string
  sayilar: {
    ad: string
    deger: number | string | null
    birim: string
    n: number | null
    neden: string | null
  }[]
  sutunlar: { anahtar: string; baslik: string; tur: string }[]
  satirlar: Obj[]
  satirSayisi: number
  dayanak: string[]
  dosyaNotu: string | null
  /** Tur 63-H (Mesaj 41 J): rapordan çıkarma işareti (gizli notta yalnız rozet + kayıt sayısı); yoksa null */
  haric: HaricBlok | null
  /** zamanlanmış gönderimde son gönderimden beri kalıcı kural değişimi ("Son gönderimden beri 1 kural eklendi") */
  yeniKural: string | null
  /** Tur 89-G: hazır raporun gelen görüntüsü hazır rapor yanıtı biçiminde (HazirGovde ile çizilir); eski kayıtta null */
  hazir: HazirSonuc | null
  /** Tur 89-G: yönetici özeti sayfası için tüm listeden seçilmiş aday satırlar + listelenen satır sayısı; yoksa null */
  yonetici: { satirlar: Obj[]; listelenen: number | null } | null
}

/** Okuyanın tesis listesi (`useTesisListesi`): yalnız yetkisindeki tesisler gelir, kapı kapalıyken boş. */
export interface TesisAdlari {
  acik: boolean
  tesisler: readonly { id: number; etiket: string }[]
}
const TESIS_ADI_YOK: TesisAdlari = { acik: false, tesisler: [] }

/**
 * Tur 77: süzgeç metni (baskı alt bilgisi, gelen rapor kapsamı). Tesis süzgeci kimlikle saklanır: "tesis:5" yazılmaz, ad
 * okuyanın listesinden çözülür. Listede olmayan kimliğin adı yazılmaz (kısıtlı kullanıcı); hiçbiri çözülmezse süzgecin
 * varlığı söylenir. Kapı kapalıyken ya da liste gelmeden tesisten hiç söz edilmez. Öteki alanlar olduğu gibi.
 */
export function suzgecEtiketleri(f: readonly string[], tesis: TesisAdlari): string[] {
  return f.flatMap((raw) => {
    const s = readSuzgecler([raw]).secimler[0]
    if (s?.alan !== TESIS_ALANI) return [raw]
    if (!tesis.acik) return []
    const adlar = s.degerler.flatMap((v) => tesis.tesisler.filter((t) => String(t.id) === v).map((t) => t.etiket))
    return [adlar.length ? `tesis ${adlar.join(', ')}` : 'tesis süzgeci']
  })
}

/** Kapsamda tesis süzgeci var mı: varsa ekran listeyi ister. */
export function tesisSuzgeciVar(f: readonly string[]): boolean {
  return f.some((raw) => readSuzgecler([raw]).secimler[0]?.alan === TESIS_ALANI)
}

/** Tur 83-E: zamanlamanın rapor parametreleri (İlk N, sıralama, hizmet, kırılım, pencere) görüntünün kapsam metninde. */
function parametreEtiketleri(k: Obj | null): string[] {
  const p = obj(k?.parametre)
  if (!p) return []
  const n = num(p.n)
  const sira = SIRALAR.find((x) => x.value === str(p.sira))
  const kirilim = KIRILIMLAR.find((x) => x.value === str(p.kirilim))
  const hizmet = dizi(p.hizmet).length
  const gun = num(p.gun)
  const enAz = num(p.en_az)
  return [
    n !== null ? `ilk ${fmtInt(n)} ürün` : '',
    sira ? `sıralama ${sira.label.toLocaleLowerCase('tr-TR')}${str(p.birim) ? ` (${str(p.birim)}${str(p.para_birimi) ? ` · ${str(p.para_birimi)}` : ''})` : ''}` : '',
    hizmet ? `${fmtInt(hizmet)} hizmet grubu` : '',
    kirilim ? `kırılım ${kirilim.label.toLocaleLowerCase('tr-TR')}` : '',
    gun !== null ? `pencere ${fmtInt(gun)} gün` : '',
    enAz !== null ? `en az ${fmtInt(enAz)} sipariş` : '',
  ].filter(Boolean)
}

/** Tur 83-E: "Denk’te aç" raporu görüntünün parametreleriyle açar (İlk N 10 gönderildiyse varsayılan 8'e düşmez). */
export function gelenParametreSorgusu(g: Pick<GelenSatir, 'kapsamHam'>): string {
  const p = obj(g.kapsamHam?.parametre)
  if (!p) return ''
  const sp = new URLSearchParams()
  for (const a of ['n', 'sira', 'birim', 'para_birimi', 'kirilim', 'gun', 'en_az'] as const) {
    const v = p[a]
    if (typeof v === 'number' || (typeof v === 'string' && v !== '')) sp.set(a, String(v))
  }
  for (const h of dizi(p.hizmet)) if (typeof h === 'number') sp.append('hizmet', String(h))
  const q = sp.toString()
  return q ? `?${q}` : ''
}

function kapsamMetni(k: Obj | null, tesis: TesisAdlari = TESIS_ADI_YOK): string {
  if (!k) return ''
  if (k.paylasim === true) return `paylaşıldı · ${str(k.donem) ?? 'raporun kendi dönemi'}`
  const yil = num(k.yil)
  return [
    str(k.siklik),
    str(k.donem),
    yil ? String(yil) : 'tüm dönem',
    str(k.firma) ? `firma ${str(k.firma)}` : 'tüm firmalar',
    ...suzgecEtiketleri(kapsamSuzgeci(k), tesis),
    ...parametreEtiketleri(k),
  ]
    .filter(Boolean)
    .join(' · ')
}

function kapsamSuzgeci(k: Obj | null): string[] {
  return dizi(k?.f)
    .map(str)
    .filter((x): x is string => !!x)
}

/** Gelen raporun kapsam metni okuyanın tesis listesiyle; `tesis` verilmezse `g.kapsamMetni` ile aynı. */
export function gelenKapsamMetni(g: Pick<GelenSatir, 'kapsamHam'>, tesis: TesisAdlari): string {
  return kapsamMetni(g.kapsamHam, tesis)
}

export function gelenTesisSuzgeciVar(g: Pick<GelenSatir, 'kapsamHam'>): boolean {
  return tesisSuzgeciVar(kapsamSuzgeci(g.kapsamHam))
}

export function gelenSatirOku(v: unknown): GelenSatir | null {
  const o = obj(v)
  if (!o || num(o.id) === null) return null
  return {
    id: num(o.id) as number,
    baslik: str(o.baslik) ?? 'Rapor',
    olusma: str(o.olusma) ?? '',
    okundu: o.okundu === true,
    tur: o.tur === 'bilgi' ? 'bilgi' : o.tur === 'kayitli' ? 'kayitli' : 'hazir',
    kurulan: str(o.kurulan),
    paylasan: str(o.paylasan),
    veriYok: o.veri_yok === true,
    dosya: o.dosya === true,
    hazirId: str(o.hazir_id),
    raporId: num(o.rapor_id),
    cevap: str(o.cevap),
    kapsamMetni: kapsamMetni(obj(o.kapsam)),
    kapsamHam: obj(o.kapsam),
    yetkiDegisti: o.yetki_degisti === true,
    yetkiMesaji: str(o.yetki_mesaji),
    raporErisim: RAPOR_ERISIMLERI.includes(o.rapor_erisim as RaporErisim) ? (o.rapor_erisim as RaporErisim) : null,
    raporErisimMesaji: str(o.rapor_erisim_mesaji),
  }
}

/** Karar 10 "Gönderdikleriniz": kime gitti, kaçı açtı, hata (alıcının içeriği yok). */
export interface Gonderilen {
  tur: 'zamanlama' | 'paylasim'
  baslik: string
  zaman: string | null
  gitti: number
  acilan: number
  alicilar: string[]
  hata: number
  hatali: string[]
  /** Tur 83-E: zamanlama satırında sıklık metni ("her Pzt 08:00"); paylaşımda null */
  zamanlama: string | null
  /** Tur 83-E: yalnız Yönetici yanıtında — gönderimin görüntüsü (ilk alıcının Gelen kaydı) ve o alıcının adı */
  gelenId: number | null
  goruntuAlici: string | null
}

const adlar = (x: unknown) =>
  dizi(x)
    .map(str)
    .filter((y): y is string => !!y)

function gonderilenOku(v: unknown): Gonderilen | null {
  const o = obj(v)
  if (!o) return null
  return {
    tur: o.tur === 'paylasim' ? 'paylasim' : 'zamanlama',
    baslik: str(o.baslik) ?? 'Rapor',
    zaman: str(o.zaman),
    gitti: num(o.gitti) ?? 0,
    acilan: num(o.acilan) ?? 0,
    alicilar: adlar(o.alicilar),
    hata: num(o.hata) ?? 0,
    hatali: adlar(o.hatali),
    zamanlama: str(o.zamanlama),
    gelenId: num(o.gelen_id),
    goruntuAlici: str(o.goruntu_alici),
  }
}

/** Tur 83-E: `/api/raporlar/gonderilenler` — seçilen kullanıcının gönderimleri; Yönetici yanıtında seçim listesi. */
export function gonderilenlerOku(v: unknown): { kullaniciId: number | null; kayitlar: Gonderilen[]; kullanicilar: { id: number; ad: string }[] } {
  const o = obj(v) ?? {}
  return {
    kullaniciId: num(o.kullanici_id),
    kayitlar: dizi(o.kayitlar)
      .map(gonderilenOku)
      .filter((g): g is Gonderilen => g !== null),
    kullanicilar: dizi(o.kullanicilar)
      .map((x) => {
        const u = obj(x)
        const id = num(u?.id)
        return id === null ? null : { id, ad: str(u?.ad) ?? `#${id}` }
      })
      .filter((u): u is { id: number; ad: string } => u !== null),
  }
}

export function gelenKutusuOku(v: unknown): {
  okunmamis: number
  kayitlar: GelenSatir[]
  gonderdikleriniz: Gonderilen[]
} {
  const o = obj(v) ?? {}
  return {
    okunmamis: num(o.okunmamis) ?? 0,
    kayitlar: dizi(o.kayitlar)
      .map(gelenSatirOku)
      .filter((g): g is GelenSatir => g !== null),
    gonderdikleriniz: dizi(o.gonderdikleriniz)
      .map(gonderilenOku)
      .filter((g): g is Gonderilen => g !== null),
  }
}

export function gelenOzetOku(v: unknown): GelenOzet | null {
  const o = obj(obj(v)?.ozet)
  if (!o) return null
  const d = obj(o.dayanak)
  const dayanak = d
    ? [
        num(d.kayit) !== null ? `${fmtInt(num(d.kayit)) ?? '—'} kayıttan` : '',
        num(d.kur_yok) ? `kur yok ${fmtInt(num(d.kur_yok))} · toplamda yok` : '',
        ...dizi(d.veri_yok)
          .map(str)
          .filter((x): x is string => !!x)
          .map((x) => `veri yok: ${x}`),
        str(d.kapsam_notu) ?? '',
        ...dizi(d.notlar)
          .map(str)
          .filter((x): x is string => !!x),
      ].filter(Boolean)
    : []
  return {
    soru: str(o.soru) ?? '',
    cevap: str(o.cevap) ?? '',
    sayilar: dizi(o.sayilar)
      .map(obj)
      .filter((x): x is Obj => !!x)
      .map((x) => ({
        ad: str(x.ad) ?? '',
        deger: typeof x.deger === 'string' ? x.deger : num(x.deger),
        birim: str(x.birim) ?? '',
        n: num(x.n),
        neden: str(x.neden),
      })),
    sutunlar: dizi(o.sutunlar)
      .map(obj)
      .filter((x): x is Obj => !!x && !!str(x.anahtar))
      .map((x) => ({
        anahtar: str(x.anahtar) as string,
        baslik: str(x.baslik) ?? '',
        tur: str(x.tur) ?? 'text',
      })),
    satirlar: dizi(o.satirlar)
      .map(obj)
      .filter((x): x is Obj => !!x),
    satirSayisi: num(o.satir_sayisi) ?? 0,
    dayanak,
    dosyaNotu: str(o.dosya_notu),
    haric: haricOku(o.haric),
    yeniKural: str(obj(o.yeni_kural)?.metin),
    hazir: gelenHazirOku(o.hazir_gorunum),
    yonetici: yoneticiOku(obj(o.hazir_gorunum)?.yonetici),
  }
}

/** Tur 89-G denetim: alıcının yetkisiyle uygulanamayan süzgeç uyarısı (`uyarilar`, yalnız sayı) hazır gövdenin
 *  "Uygulanmayan süzgeç" kartına ve baskı dayanağına katılır — rapor daha geniş hesaplandıysa sessiz kalmaz. */
function gelenHazirOku(v: unknown): HazirSonuc | null {
  const h = hazirOku(v)
  if (!h) return null
  const uyarilar = dizi(obj(v)?.uyarilar)
    .map(str)
    .filter((x): x is string => !!x)
  return uyarilar.length ? { ...h, dayanak: { ...h.dayanak, uygulanmayan: [...h.dayanak.uygulanmayan, ...uyarilar] } } : h
}

function yoneticiOku(v: unknown): GelenOzet['yonetici'] {
  const y = obj(v)
  if (!y) return null
  return { satirlar: dizi(y.satirlar).map(obj).filter((r): r is Obj => r !== null), listelenen: num(y.listelenen) }
}

/** Tur 89-G: yönetici özeti sayfasının girdisi — görüntünün tablosu 50 satırda kesilir; Öne çıkanlar / Dikkat isteyenler
 *  sunucunun TÜM listeden seçtiği aday satırlardan, "Listelenen ürün" listenin tamamından (sayfa.satir). Aday yoksa null
 *  (eski kayıt: yönetici özeti sayfası çizilmez, kesik tablodan sayı uydurulmaz). */
export function gelenYoneticiGorunumu(oz: GelenOzet): HazirSonuc | null {
  const h = oz.hazir
  if (!h || !h.tablo || !oz.yonetici) return null
  const y = oz.yonetici
  const satirlar = y.satirlar.length ? y.satirlar : h.tablo.satirlar
  return {
    ...h,
    tablo: {
      ...h.tablo,
      satirlar,
      kayitlar: satirlar.map(() => null),
      sayfa: y.listelenen === null ? null : { offset: 0, limit: satirlar.length, satir: y.listelenen },
    },
  }
}

export function ozetSayiMetni(s: { deger: number | string | null; birim: string }): string {
  if (typeof s.deger === 'string') return s.deger
  return sayiMetni({ deger: s.deger, birim: s.birim })
}

export const ozetHucre = (v: unknown, tur: string) => hucreMetni(v, tur)

/** "2026-10-05 08:00" (sunucu yerel saat) → "05.10.2026 08:00". Bozuk metin olduğu gibi. */
export function zamanMetni(s: string | null): string {
  if (!s) return '—'
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(s)
  return m ? `${m[3]}.${m[2]}.${m[1]} ${m[4]}:${m[5]}` : s
}
