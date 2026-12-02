/**
 * Tur 20B (Mesaj 16) — eşleme sihirbazı verisinin ayrıştırılması ve saf yardımcıları.
 * Tipler: ../../api/sihirbaz.ts (ELLE; /preview response_model taşımaz). Sunucu `sihirbaz_hata` verdiyse ya da
 * `saglama` yoksa `parseSihirbaz` null döner → ekran sihirbaz bölümlerini sessizce gizler, eski akış aynen sürer.
 * Pano yalan söylemez: sunucunun vermediği sayı (min/max, tutan…) uydurulmaz; yoksa "veri yok" yazılır.
 */
import type {
  CarpimOrnegi,
  CarpimSaglamasi,
  KayitKarti,
  KurSaglamasi,
  OrnekSatir,
  SihirbazVerisi,
  SutunKartiVerisi,
  TarihSupheli,
  ToplamSaglamasi,
  YerDegistirme,
} from '../../api/sihirbaz'
import { arr, num, obj, str, type Obj } from '../yonetim/istek'

const bool = (x: unknown) => x === true

function parseKart(s: Obj): SutunKartiVerisi | null {
  const i = num(s.sutun)
  if (i === null) return null
  // kart alanları yoksa (eski sunucu) bu sütunun kartı yok sayılır
  if (!('en_sik' in s) && !('desen' in s) && !('min' in s)) return null
  const ta = obj(s.tarih_araligi)
  return {
    sutun: i,
    baslik: str(s.baslik),
    doluluk: num(s.doluluk),
    farkli: num(s.farkli),
    min: num(s.min),
    max: num(s.max),
    tarihAraligi: ta ? { min: str(ta.min), max: str(ta.max), yerTutucu: num(ta.yer_tutucu) ?? 0 } : null,
    enSik: arr(s.en_sik).flatMap((x) => {
      const e = obj(x)
      const d = str(e?.deger)
      const n = num(e?.adet)
      return d !== null && n !== null ? [{ deger: d, adet: n }] : []
    }),
    desen: arr(s.desen).flatMap((d) => (typeof d === 'string' ? [d] : [])),
  }
}

function parseSatir(x: unknown): OrnekSatir | null {
  const e = obj(x)
  const sira = num(e?.sira)
  if (!e || sira === null) return null
  const b = str(e.bolge)
  return {
    sira,
    degerler: arr(e.degerler).map((d) => str(d) ?? ''),
    bolge: b === 'bas' || b === 'orta' || b === 'son' ? b : null,
    uc: arr(e.uc).flatMap((u) => {
      const o = obj(u)
      const c = num(o?.sutun)
      return c !== null ? [{ sutun: c, yon: str(o?.yon) ?? '' }] : []
    }),
    toplamSatiri: bool(e.toplam_satiri),
  }
}

function parseCarpim(v: unknown): CarpimSaglamasi | null {
  const c = obj(v)
  if (!c) return null
  const s = obj(c.sutunlar)
  return {
    durum: c.durum === 'hesaplandi' ? 'hesaplandi' : 'yapilamadi',
    neden: str(c.neden),
    sutunlar: { miktar: num(s?.miktar), fiyat: num(s?.fiyat), tutar: num(s?.tutar) },
    tutan: num(c.tutan),
    toplam: num(c.toplam),
    atlanan: num(c.atlanan),
    kdvDahil: bool(c.kdv_dahil),
    tolerans: str(c.tolerans),
    ornekler: arr(c.ornekler).flatMap((x): CarpimOrnegi[] => {
      const o = obj(x)
      const sira = num(o?.sira)
      return o && sira !== null
        ? [{ sira, miktar: num(o.miktar), fiyat: num(o.fiyat), tutar: num(o.tutar), beklenen: num(o.beklenen), fark: num(o.fark), tutuyor: bool(o.tutuyor) }]
        : []
    }),
  }
}

function parseYer(v: unknown): YerDegistirme | null {
  const y = obj(v)
  const a = num(y?.a_sutun)
  const b = num(y?.b_sutun)
  if (!y || a === null || b === null) return null
  return {
    aSutun: a,
    bSutun: b,
    rol: str(y.rol) ?? '',
    aAlan: str(y.a_alan),
    bAlan: str(y.b_alan),
    aBaslik: str(y.a_baslik) ?? '',
    bBaslik: str(y.b_baslik) ?? '',
    oncekiOran: num(y.onceki_oran) ?? 0,
    sonrakiOran: num(y.sonraki_oran) ?? 0,
    tutan: num(y.tutan),
    toplam: num(y.toplam),
    metin: str(y.metin) ?? '',
  }
}

function parseToplam(v: unknown): ToplamSaglamasi | null {
  const t = obj(v)
  if (!t) return null
  const d = obj(t.dip_toplam_satiri)
  return {
    dosya: num(t.dosya),
    yazilacak: num(t.yazilacak),
    dipToplamSatiri: d
      ? { sira: num(d.sira), dosyaSatiri: num(d.dosya_satiri), metin: str(d.metin) ?? '', tur: str(d.tur) ?? '', genel: bool(d.genel), ayiklandi: bool(d.ayiklandi) }
      : null,
    toplamSatiri: num(t.toplam_satiri) ?? 0,
  }
}

/** T27A: kur sağlaması; alan yoksa (eski sunucu) null — kart gizlenir. Sunucunun vermediği sayı uydurulmaz. */
export function parseKur(v: unknown): KurSaglamasi | null {
  const k = obj(v)
  if (!k) return null
  return {
    durum: str(k.durum) === 'hesaplandi' ? 'hesaplandi' : 'yapilamadi',
    neden: str(k.neden),
    paraBirimleri: arr(k.para_birimleri).flatMap((x) => {
      const p = obj(x)
      const pb = str(p?.para_birimi)
      if (!p || !pb) return []
      const kr = obj(p.kur)
      return [
        {
          paraBirimi: pb,
          satir: num(p.satir) ?? 0,
          tutar: num(p.tutar),
          tlKarsiligi: num(p.tl_karsiligi),
          cevrilemeyenTutar: num(p.cevrilemeyen_tutar),
          kur: kr ? { gecerli: num(kr.gecerli) ?? 0, min: num(kr.min), medyan: num(kr.medyan), maks: num(kr.maks) } : null,
        },
      ]
    }),
    tlKarsiligi: num(k.tl_karsiligi),
    cevrilemeyen: arr(k.cevrilemeyen).flatMap((x) => {
      const c = obj(x)
      const pb = str(c?.para_birimi)
      return c && pb ? [{ paraBirimi: pb, tutar: num(c.tutar) }] : []
    }),
    uyarilar: arr(k.uyarilar).flatMap((x) => {
      const u = obj(x)
      const tur = str(u?.tur)
      return u && tur ? [{ tur, satir: num(u.satir) ?? 0, metin: str(u.metin) ?? '' }] : []
    }),
  }
}

/** Önizleme yanıtından sihirbaz bölümü; hata/eksikse null (bölümler gizlenir). */
export function parseSihirbaz(o: Obj): SihirbazVerisi | null {
  if (str(o.sihirbaz_hata)) return null
  const sg = obj(o.saglama)
  if (!sg) return null
  const kartlar: Record<number, SutunKartiVerisi> = {}
  for (const x of arr(obj(o.tanima)?.sutunlar)) {
    const s = obj(x)
    const k = s ? parseKart(s) : null
    if (k) kartlar[k.sutun] = k
  }
  const os = obj(o.ornek_satirlar)
  const tr = obj(sg.tarih)
  return {
    kartlar,
    ornekSatirlar: {
      ilk: arr(os?.ilk).flatMap((x) => parseSatir(x) ?? []),
      dagitik: arr(os?.dagitik).flatMap((x) => parseSatir(x) ?? []),
    },
    saglama: {
      carpim: parseCarpim(sg.carpim),
      yerDegistirme: parseYer(sg.yer_degistirme),
      tarih: tr
        ? {
            min: str(tr.min),
            max: str(tr.max),
            supheli: arr(tr.supheli).flatMap((x): TarihSupheli[] => {
              const e = obj(x)
              const c = num(e?.sutun)
              const d = str(e?.deger)
              return e && c !== null && d !== null ? [{ sutun: c, baslik: str(e.baslik), deger: d, adet: num(e.adet) ?? 0, neden: str(e.neden) ?? '' }] : []
            }),
          }
        : null,
      toplam: parseToplam(sg.toplam),
      kur: parseKur(sg.kur),
    },
    kayitKarti: arr(o.kayit_karti).flatMap((x): KayitKarti[] => {
      const e = obj(x)
      const sira = num(e?.sira)
      if (!e || sira === null) return []
      return [
        {
          sira,
          veriTuru: str(e.veri_turu) ?? '',
          alanlar: arr(e.alanlar).flatMap((a) => {
            const f = obj(a)
            const c = num(f?.sutun)
            const al = str(f?.alan)
            if (!f || c === null || !al) return []
            const d = f.deger
            return [{ alan: al, etiket: str(f.etiket) ?? al, sutun: c, baslik: str(f.baslik) ?? '', ham: str(f.ham) ?? '', deger: typeof d === 'number' || typeof d === 'string' ? d : null, not: str(f.not) }]
          }),
          serbest: arr(e.serbest).flatMap((a) => {
            const f = obj(a)
            const c = num(f?.sutun)
            return f && c !== null ? [{ sutun: c, baslik: str(f.baslik) ?? '', deger: str(f.deger) ?? '' }] : []
          }),
        },
      ]
    }),
    veriTuru: str(o.sihirbaz_veri_turu),
  }
}

/** Excel sütun harfi: 0 → A, 25 → Z, 26 → AA. */
export function sutunHarfi(i: number): string {
  let s = ''
  let n = i + 1
  while (n > 0) {
    const r = (n - 1) % 26
    s = String.fromCharCode(65 + r) + s
    n = Math.floor((n - 1) / 26)
  }
  return s
}

/** Desen ipucu → sade Türkçe (Mesaj 16 §2). */
export const DESEN_METNI: Record<string, string> = {
  sabit: 'Hepsi aynı değer',
  tekrarsiz: 'Tekrarsız — belge numarası gibi',
  sirali: 'Sıralı artıyor (1, 2, 3 …) — sıra/kalem numarası olabilir',
  tamsayi: 'Hepsi tam sayı',
  negatif: 'Eksi değer var',
  birim_metni: 'Birim adı içeriyor (Adet, Kg …)',
  para_birimi: 'Para birimi içeriyor (TL, USD …)',
  yer_tutucu_tarih: 'Yer tutucu tarih var (boş tarih yerine konmuş olabilir)',
  karisik_tur: 'Türler karışık (sayı, tarih, metin bir arada)',
}
/** dikkat isteyen desenler (uyarı tonu) */
export const UYARI_DESEN = new Set(['sabit', 'yer_tutucu_tarih', 'karisik_tur', 'negatif'])

export const ROL_ETIKET: Record<string, string> = { miktar: 'Miktar', fiyat: 'Birim fiyat', tutar: 'Tutar' }

/**
 * Kritik alanlar (Mesaj 16 §4: Miktar, Birim fiyat, Tutar, Para birimi, Tarih, Tedarikçi). Veri türlerinin alan
 * anahtarları (importer.DATA_TYPES); türde olmayan anahtar sessizce yok sayılır.
 */
export const KRITIK_ALANLAR = new Set([
  'quantity',
  'unit_price',
  'price',
  'amount',
  'amount_excl_tax',
  'amount_incl_tax',
  'currency',
  'supplier_name',
  'order_date',
  'approval_date',
  'request_date',
  'quote_date',
  'date',
])

/** Otomatik eşlenen kritik alanlar: şu anki sütunu motorun önerdiği sütunla AYNI olanlar (elle seçilen girmez). */
export function kritikOtomatik(
  fields: { key: string; label: string }[],
  kullanim: Record<number, string>,
  oneri: Record<string, number | null> | undefined,
): { key: string; label: string; sutun: number }[] {
  const alanSutun = new Map(Object.entries(kullanim).map(([c, f]) => [f, Number(c)]))
  return fields.flatMap((f) => {
    const c = alanSutun.get(f.key)
    return KRITIK_ALANLAR.has(f.key) && c !== undefined && oneri?.[f.key] === c ? [{ key: f.key, label: f.label, sutun: c }] : []
  })
}

/** Sağlamanın şu anki eşlemeyle ilişkisi: önerilenle aynı · önerilen yer değiştirme uygulanmış · değişmiş. */
export type SaglamaDurumu = 'guncel' | 'takas' | 'degisti'
export function saglamaDurumu(sih: SihirbazVerisi, turKey: string, kullanim: Record<number, string>, oneri: Record<string, number | null> | undefined): SaglamaDurumu {
  if (sih.veriTuru && sih.veriTuru !== turKey) return 'degisti'
  const yer = sih.saglama.yerDegistirme
  const beklenen = (takas: boolean): Record<number, string> => {
    const out: Record<number, string> = {}
    for (const [f, c] of Object.entries(oneri ?? {})) if (c != null && out[c] === undefined) out[c] = f
    if (takas && yer) {
      const a = out[yer.aSutun]
      const b = out[yer.bSutun]
      delete out[yer.aSutun]
      delete out[yer.bSutun]
      if (a) out[yer.bSutun] = a
      if (b) out[yer.aSutun] = b
    }
    return out
  }
  const ayni = (m: Record<number, string>) => {
    const kritik = (x: Record<number, string>) =>
      Object.entries(x)
        .filter(([, f]) => KRITIK_ALANLAR.has(f))
        .map(([c, f]) => `${f}:${c}`)
        .sort()
        .join('|')
    return kritik(m) === kritik(kullanim)
  }
  if (ayni(beklenen(false))) return 'guncel'
  if (yer && ayni(beklenen(true))) return 'takas'
  return 'degisti'
}

/** Izgarada gösterilecek satırlar. `heryer`: ilk 3 + dağıtık (uç değer, baş/orta/son); `ilk`: ilk satırlar. */
export function izgaraSatirlari(sih: SihirbazVerisi, kip: 'heryer' | 'ilk'): OrnekSatir[] {
  const { ilk, dagitik } = sih.ornekSatirlar
  if (kip === 'ilk' || dagitik.length === 0) return ilk
  const goruldu = new Set<number>()
  const out: OrnekSatir[] = []
  for (const s of [...ilk.slice(0, 3), ...dagitik]) {
    if (goruldu.has(s.sira)) continue
    goruldu.add(s.sira)
    out.push(s)
  }
  return out.sort((a, b) => a.sira - b.sira)
}

/** Satır numarasının yanındaki neden: ilk · baş · orta · son · en büyük X · en küçük X. */
export function satirNedeni(s: OrnekSatir, ad: (i: number) => string, ilkMi: boolean): string {
  if (s.uc.length) {
    const u = s.uc[0]!
    return `${u.yon === 'min' ? 'en küçük' : 'en büyük'} ${ad(u.sutun)}`
  }
  if (s.bolge) return s.bolge === 'bas' ? 'baş' : s.bolge
  return ilkMi ? 'ilk' : ''
}

/** Şüpheli sütunlar ve nedenleri: motor şüphesi + yer değiştirme + tarih yer tutucusu + uyarı desenleri. */
export function sutunSuphesi(
  sih: SihirbazVerisi | null,
  motor: { sutun: number | null; neden: string }[],
): Map<number, string[]> {
  const m = new Map<number, string[]>()
  const ekle = (c: number, t: string) => m.set(c, [...(m.get(c) ?? []), t])
  for (const s of motor) if (s.sutun !== null) ekle(s.sutun, s.neden)
  if (!sih) return m
  const y = sih.saglama.yerDegistirme
  if (y) {
    ekle(y.aSutun, `${y.bBaslik} ile yer değiştirmiş olabilir`)
    ekle(y.bSutun, `${y.aBaslik} ile yer değiştirmiş olabilir`)
  }
  for (const t of sih.saglama.tarih?.supheli ?? []) ekle(t.sutun, t.neden === 'yer_tutucu' ? `${t.adet} satırda ${t.deger}: boş tarih yerine konmuş olabilir` : `${t.adet} satırda ileri tarih ${t.deger}`)
  return m
}
