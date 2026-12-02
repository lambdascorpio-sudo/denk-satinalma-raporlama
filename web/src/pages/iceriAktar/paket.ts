/**
 * Tur 19C (Mesaj 15): toplu içe aktarma paketi — sunucu yanıtı okuyucuları + ekranın saf kararları.
 * Sözleşme: iç kayıt + RAPOR-18G.md (paket uçları, sira/sira_kurali, tamam_uyarili, çift replace reddi).
 * Alan yoksa null — UYDURULMAZ. Kararlar (dahil mi, ne bekliyor, sıra, düğme durumu) burada; bileşen yalnız çizer.
 */
import { parseKapi, type Kapi } from './akilli'
import { detailText, arr, num, obj, str } from '../yonetim/istek'
import type { VeriTuru } from './veri'

/** Sunucunun uygulama sırası (import_paket.SIRA) — ekran sırayı yalnız gösterir, sunucu uygular. */
export const PAKET_TURLER = ['orders', 'requisitions', 'quotes', 'ledger'] as const
export const TUR_KISA: Record<string, string> = {
  orders: 'Sipariş',
  requisitions: 'Talep',
  quotes: 'Teklif',
  ledger: 'Borç-Alacak',
}
export const turKisa = (t: string | null | undefined): string => (t ? (TUR_KISA[t] ?? t) : '—')
export const SIRA_NOTU = 'Teklifler siparişlere, talep türetme taleplere bağlanır · sırayı sistem belirler'

export type KaynakDurum = 'hazir' | 'onay_bekler' | 'atlandi' | 'hata'

export interface PaketKaynak {
  kaynak: string
  dosyaId: string
  dosya: string
  sayfa: string | null
  sayfaSirasi: number
  sayfaSayisi: number
  yukleme: string | null
  durum: KaynakDurum
  nedenler: string[]
  satir: number | null
  tur: {
    veriTuru: string | null
    puan: number | null
    emin: boolean
    uymuyor: boolean
    kanit: string[]
    adaylar: { veriTuru: string; puan: number | null }[]
  } | null
  esleme: {
    veriTuru: string | null
    mapping: Record<string, number>
    kaynagi: 'oneri' | 'profil'
    profil: { sablonId: number | null; ad: string | null } | null
    eksik: { alan: string; etiket: string }[]
    alanSayisi: number
    sutunSayisi: number
  } | null
  kapi: Kapi | null
  /** önizleme ilk satırın başlık mı veri mi olduğunu kestiremedi (sunucu nedeni) */
  baslikBelirsiz: boolean
}

export interface PaketDosya {
  dosyaId: string
  ad: string
  hata: string | null
  kaynaklar: string[]
}

export interface Paket {
  paket: string
  dosyalar: PaketDosya[]
  kaynaklar: PaketKaynak[]
  sureSn: number | null
  /** Tur 21-B: sunucunun TÜR kümelemesi (RAPOR-21A); alan yoksa boş — tür kartı çizilmez, bugünkü kartlar aynen */
  turler: PaketTur[]
}

// ── Tur 21-B: tür kümelemesi (aynı tür + aynı sütunlar = tek eşleme) ───────────────────────────────

export type MukerrerSecim = 'atla' | 'guncelle' | 'hepsi'
/** Tur 21D Ş1 (KAPI kararı): tür kartında mükerrer seçimi varsayılanı — ERP'den yeniden alınan güncel döküm
 *  veritabanındaki kaydı günceller (eski /apply merge davranışı), son dosya kazanır. Sunucunun önerisinden bağımsız. */
export const VARSAYILAN_MUKERRER: MukerrerSecim = 'guncelle'
export const MUKERRER_SECIMLERI: { value: MukerrerSecim; label: string }[] = [
  { value: 'atla', label: 'Atla' },
  { value: 'guncelle', label: 'Güncelle' },
  { value: 'hepsi', label: 'Hepsini yaz' },
]
/** Dosya bazlı çarpım sağlaması eşiği — eşleme sihirbazının "tutuyor" eşiğiyle aynı (EslemeSihirbazi carpimOrani, %90). */
export const SAGLAMA_ESIK = 90

export interface TurDosya {
  dosyaId: string
  kaynak: string
  ad: string
  sayfa: string | null
  satir: number | null
  /** türün sütunlarıyla aynı mı (değilse `durum: farkli`, türün eşlemesiyle birleştirilmez) */
  uyumlu: boolean
  durum: string
  neden: string | null
  mukerrer: {
    dosyalarArasi: number | null
    veritabaninda: number | null
    dosyaIci: number | null
  } | null
}
export interface SaglamaDosya {
  dosyaId: string
  kaynak: string
  dosya: string
  /** çarpım sağlamasının tutma oranı (yüzde); hesaplanamadıysa null */
  oran: number | null
  durum: string | null
  neden: string | null
}
export interface MukerrerOrnek {
  kaynak: string
  dosya: string
  sayfa: string | null
  satir: number | null
  tur: string | null
}
export interface Mukerrer {
  dosyalarArasi: number | null
  /** kimlik yoksa / karşılaştırılamadıysa null — 0 GÖSTERİLMEZ */
  veritabaninda: number | null
  dosyaIci: number | null
  icerikFarkli: number | null
  toplam: number | null
  /** kimlik (ör. firma + sipariş no) eşlendi mi: evet = kesin, hayır = olası (birebir satır) */
  kimlikVar: boolean
  ornekler: MukerrerOrnek[]
}
export interface PaketTur {
  veriTuru: string
  etiket: string | null
  durum: string
  guven: number | null
  emin: boolean
  profil: { sablonId: number | null; ad: string | null } | null
  esleme: {
    kaynagi: 'oneri' | 'profil'
    tam: boolean
    mapping: Record<string, number>
  } | null
  temsilci: string | null
  dosyalar: TurDosya[]
  dosyaSayisi: number
  toplamSatir: number | null
  /** birleşik sağlama — tek dosya önizlemesinin `saglama` biçimi (20-A); eşleme sihirbazının okuyucusu çözer */
  saglama: unknown
  saglamaDosya: SaglamaDosya[]
  mukerrer: Mukerrer | null
  mukerrerSecim: MukerrerSecim
  /** Tur 31E/31F: güncelle/hepsi seçiminde dosyada karşılığı olmayan silinecek kalem (kimlik tabanlı); bölünmüş = paketin
   *  önceki dosyasından, veritabanı = veritabanındaki kalemden gelen kısmı (null: ölçülemedi) */
  kalemKaybi: KalemKaybi | null
}
export interface KalemKaybi {
  siparis: number | null
  kalem: number | null
  ornekler: string[]
  bolunmusSiparis: number | null
  bolunmusKalem: number | null
  bolunmusOrnekler: string[]
  veritabaniSiparis: number | null
  veritabaniKalem: number | null
}

const metinler = (v: unknown): string[] => arr(v).flatMap((x) => (str(x) ? [str(x)!] : []))

function kalemKaybiOku(v: unknown): KalemKaybi | null {
  const o = obj(v)
  if (!o) return null
  return {
    siparis: num(o.siparis),
    kalem: num(o.kalem),
    ornekler: metinler(o.ornekler),
    bolunmusSiparis: num(o.bolunmus_siparis),
    bolunmusKalem: num(o.bolunmus_kalem),
    bolunmusOrnekler: metinler(o.bolunmus_ornekler),
    veritabaniSiparis: num(o.veritabani_siparis),
    veritabaniKalem: num(o.veritabani_kalem),
  }
}

const secimOku = (v: unknown): MukerrerSecim => (v === 'guncelle' || v === 'hepsi' ? v : 'atla')

function turOku(x: unknown): PaketTur[] {
  const t = obj(x)
  const vt = str(t?.veri_turu)
  if (!t || !vt) return []
  const e = obj(t.esleme)
  const pr = obj(t.profil)
  const m = obj(t.mukerrer)
  return [
    {
      veriTuru: vt,
      etiket: str(t.etiket),
      durum: str(t.durum) ?? 'onay_bekler',
      guven: num(t.guven),
      emin: t.emin === true,
      profil: pr ? { sablonId: num(pr.sablon_id), ad: str(pr.ad) } : null,
      esleme: e
        ? {
            kaynagi: e.kaynagi === 'profil' ? 'profil' : 'oneri',
            tam: e.tam === true,
            mapping: mappingOku(e.mapping),
          }
        : null,
      temsilci: str(t.temsilci),
      dosyalar: arr(t.dosyalar).flatMap((y): TurDosya[] => {
        const d = obj(y)
        const kid = str(d?.kaynak)
        if (!d || !kid) return []
        const dm = obj(d.mukerrer)
        return [
          {
            dosyaId: str(d.dosya_id) ?? '',
            kaynak: kid,
            ad: str(d.ad) ?? '',
            sayfa: str(d.sayfa),
            satir: num(d.satir),
            uyumlu: d.uyumlu !== false,
            durum: str(d.durum) ?? 'hazir',
            neden: str(d.neden),
            mukerrer: dm
              ? {
                  dosyalarArasi: num(dm.dosyalar_arasi),
                  veritabaninda: num(dm.veritabaninda),
                  dosyaIci: num(dm.dosya_ici),
                }
              : null,
          },
        ]
      }),
      dosyaSayisi: num(t.dosya_sayisi) ?? 0,
      toplamSatir: num(t.toplam_satir),
      saglama: t.saglama ?? null,
      saglamaDosya: arr(t.saglama_dosya).flatMap((y): SaglamaDosya[] => {
        const d = obj(y)
        const kid = str(d?.kaynak)
        return d && kid
          ? [
              {
                dosyaId: str(d.dosya_id) ?? '',
                kaynak: kid,
                dosya: str(d.dosya) ?? '',
                oran: num(d.oran),
                durum: str(d.durum),
                neden: str(d.neden),
              },
            ]
          : []
      }),
      mukerrer: m
        ? {
            dosyalarArasi: num(m.dosyalar_arasi),
            veritabaninda: num(m.veritabaninda),
            dosyaIci: num(m.dosya_ici),
            icerikFarkli: num(m.icerik_farkli),
            toplam: num(m.toplam),
            kimlikVar: m.kimlik_var === true,
            ornekler: arr(m.ornekler).flatMap((y): MukerrerOrnek[] => {
              const o = obj(y)
              return o
                ? [
                    {
                      kaynak: str(o.kaynak) ?? '',
                      dosya: str(o.dosya) ?? '',
                      sayfa: str(o.sayfa),
                      satir: num(o.satir),
                      tur: str(o.tur),
                    },
                  ]
                : []
            }),
          }
        : null,
      mukerrerSecim: secimOku(t.mukerrer_secim),
      kalemKaybi: kalemKaybiOku(t.kalem_kaybi),
    },
  ]
}

/** Tür kartı alan türler: sütunları aynı 2+ dosya. Tek dosyalı tür bugünkü kaynak kartıyla çizilir (şartname §1). */
export function turGruplari(p: Pick<Paket, 'turler'>): PaketTur[] {
  return p.turler.filter((t) => t.dosyalar.filter((d) => d.uyumlu).length >= 2)
}

/** Tur 31F (DENETIM-31E ORTA-2): tür kartı ALMAYAN (tek uyumlu kaynaklı) türün kalem kaybı — kaynak kartında gösterilir.
 *  Kaynağın seçili türü o tür değilse (kullanıcı türü değiştirdi) null. */
export function kaynakKalemKaybi(p: Pick<Paket, 'turler'> | null, kaynak: string, tur: string | null): KalemKaybi | null {
  const t = p?.turler.find((x) => x.veriTuru === tur && x.dosyalar.some((d) => d.uyumlu && d.kaynak === kaynak))
  return t && t.dosyalar.filter((d) => d.uyumlu).length < 2 ? t.kalemKaybi : null
}

/** Tür kararı = kaynak kararı + mükerrer seçimi; eşleme türün TÜM uyumlu dosyalarına gider. */
export interface TurKarar extends Karar {
  mukerrerSecim?: MukerrerSecim
}

/** Kümeleme: uyumlu üye kaynak → türü; sütunları farklı (ve "Ayrı eşle" denmemiş) kaynaklar — pakete girmez. */
export function turUyelik(p: Pick<Paket, 'turler'>, ayri: Set<string>): { uye: Map<string, string>; farkli: Set<string> } {
  const uye = new Map<string, string>()
  const farkli = new Set<string>()
  for (const g of turGruplari(p))
    for (const d of g.dosyalar) {
      if (d.uyumlu) uye.set(d.kaynak, g.veriTuru)
      else if (!ayri.has(d.kaynak)) farkli.add(d.kaynak)
    }
  return { uye, farkli }
}

/** Türün sunucu eşlemesi (yoksa temsilci kaynağınki) — kullanıcı düzeltmediyse gövdeye bu gider. */
export function turEslemesi(g: PaketTur, kaynaklar: PaketKaynak[]): Record<string, number> {
  if (g.esleme && Object.keys(g.esleme.mapping).length) return g.esleme.mapping
  const t = kaynaklar.find((k) => k.kaynak === g.temsilci) ?? kaynaklar.find((k) => g.dosyalar.some((d) => d.uyumlu && d.kaynak === k.kaynak))
  return t?.esleme?.veriTuru === g.veriTuru ? t.esleme.mapping : {}
}

/** Üye kaynağın kararı tür kararından türer (tür emin değilse onay türde verilir). */
export function turUyeKarari(g: PaketTur, tk: TurKarar | undefined): Karar {
  const k = tk ?? BOS_KARAR
  return {
    veriTuru: g.veriTuru,
    turSecildi: g.emin || k.turSecildi,
    mapping: k.mapping,
    eslemeAcildi: k.eslemeAcildi,
    mode: k.mode,
    replaceOnay: k.replaceOnay,
    gerekce: k.gerekce,
  }
}

/** Tür geri alma deneme sayımı (POST /paket-kayit/{kimlik}/geri-al, uygula false). */
export interface TurGeriAlSayim {
  veriTuru: string
  onayMetni: string
  beklenen: {
    run_id: number
    toplam: number | null
    geri_donen: number | null
  }[]
  kayitlar: {
    runId: number
    kaynak: string | null
    dosya: string | null
    toplam: number | null
    hata: string | null
    durum: string | null
  }[]
}
export function parseTurGeriAl(raw: unknown): TurGeriAlSayim | null {
  const o = obj(raw)
  const vt = str(o?.veri_turu)
  const onay = str(o?.onay_metni)
  if (!o || !vt || onay === null) return null
  return {
    veriTuru: vt,
    onayMetni: onay,
    beklenen: arr(o.beklenen).flatMap((x) => {
      const b = obj(x)
      const id = num(b?.run_id)
      return b && id !== null ? [{ run_id: id, toplam: num(b.toplam), geri_donen: num(b.geri_donen) }] : []
    }),
    kayitlar: arr(o.kayitlar).flatMap((x) => {
      const k = obj(x)
      const id = num(k?.run_id)
      if (!k || id === null) return []
      const h = obj(k.hata)
      return [
        {
          runId: id,
          kaynak: str(k.kaynak),
          dosya: str(k.dosya),
          toplam: num(k.toplam),
          hata: h ? hataMetni(h.mesaj) : null,
          durum: str(k.durum),
        },
      ]
    }),
  }
}

const DURUMLAR: KaynakDurum[] = ['hazir', 'onay_bekler', 'atlandi', 'hata']

function mappingOku(v: unknown): Record<string, number> {
  const out: Record<string, number> = {}
  for (const [f, c] of Object.entries(obj(v) ?? {})) {
    const n = num(c)
    if (n !== null) out[f] = n
  }
  return out
}

export function parsePaket(raw: unknown): Paket | null {
  const o = obj(raw)
  const id = str(o?.paket)
  if (!o || !id) return null
  const kaynaklar = arr(o.kaynaklar).flatMap((x): PaketKaynak[] => {
    const k = obj(x)
    const kid = str(k?.kaynak)
    if (!k || !kid) return []
    const t = obj(k.tur)
    const e = obj(k.esleme)
    const pr = obj(e?.profil)
    const durum = DURUMLAR.find((d) => d === k.durum) ?? 'hata'
    const nedenler = arr(k.nedenler).flatMap((n) => (str(n) ? [str(n)!] : []))
    return [
      {
        kaynak: kid,
        dosyaId: str(k.dosya_id) ?? '',
        dosya: str(k.dosya) ?? '',
        sayfa: str(k.sayfa),
        sayfaSirasi: num(k.sayfa_sirasi) ?? 1,
        sayfaSayisi: num(k.sayfa_sayisi) ?? 1,
        yukleme: str(k.yukleme_belirteci),
        durum,
        nedenler,
        satir: num(k.satir),
        tur: t
          ? {
              veriTuru: str(t.veri_turu),
              puan: num(t.puan),
              emin: t.emin === true,
              uymuyor: t.uymuyor === true,
              kanit: arr(t.kanit).flatMap((n) => (str(n) ? [str(n)!] : [])),
              adaylar: arr(t.adaylar).flatMap((a) => {
                const aa = obj(a)
                const vt = str(aa?.veri_turu)
                return vt ? [{ veriTuru: vt, puan: num(aa?.puan) }] : []
              }),
            }
          : null,
        esleme: e
          ? {
              veriTuru: str(e.veri_turu),
              mapping: mappingOku(e.mapping),
              kaynagi: e.kaynagi === 'profil' ? 'profil' : 'oneri',
              profil: pr ? { sablonId: num(pr.sablon_id), ad: str(pr.ad) } : null,
              eksik: arr(e.eksik_zorunlu).flatMap((x) => {
                const z = obj(x)
                const alan = str(z?.alan)
                return alan ? [{ alan, etiket: str(z?.etiket) ?? alan }] : []
              }),
              alanSayisi: num(e.alan_sayisi) ?? 0,
              sutunSayisi: num(e.sutun_sayisi) ?? 0,
            }
          : null,
        kapi: parseKapi(k.kapi),
        baslikBelirsiz: nedenler.some((n) => n.startsWith('İlk satırın başlık')),
      },
    ]
  })
  const dosyalar = arr(o.dosyalar).flatMap((x): PaketDosya[] => {
    const d = obj(x)
    const did = str(d?.dosya_id)
    return d && did
      ? [
          {
            dosyaId: did,
            ad: str(d.ad) ?? '',
            hata: str(d.hata),
            kaynaklar: arr(d.kaynaklar).flatMap((k) => (str(k) ? [str(k)!] : [])),
          },
        ]
      : []
  })
  return {
    paket: id,
    dosyalar,
    kaynaklar,
    sureSn: num(o.sure_sn),
    turler: arr(o.turler).flatMap(turOku),
  }
}

// ── Kullanıcı kararı (kaynak başına) ───────────────────────────────────────────────────────────

export interface Karar {
  /** kullanıcının seçtiği tür (null = sunucunun önerisi) */
  veriTuru: string | null
  /** tür kullanıcıdan mı (belirsiz / atlanan kaynakta onay sayılır) */
  turSecildi: boolean
  /** düzeltilmiş eşleme (null = sunucunun önerisi) */
  mapping: Record<string, number> | null
  /** eşleme panosu açılıp dönüldü (başlık belirsizliği doğrulandı) */
  eslemeAcildi: boolean
  mode: 'merge' | 'replace'
  replaceOnay: boolean
  gerekce: string
  /** tür değişti, yeni türün önerisi sunucudan bekleniyor */
  yukleniyor?: boolean
  /** Tur 35C: eşleme ekranında eşlenmemiş sütunlar toplu "Yok say" → gövdede store_unmapped false (yoksa Sakla) */
  yokSay?: boolean
}

export const BOS_KARAR: Karar = {
  veriTuru: null,
  turSecildi: false,
  mapping: null,
  eslemeAcildi: false,
  mode: 'merge',
  replaceOnay: false,
  gerekce: '',
}

export interface KaynakHali {
  /** pakete girer mi (okunamayan ve tür seçilmemiş atlanan girmez) */
  dahil: boolean
  tur: string | null
  mapping: Record<string, number>
  /** uygulamayı bekleten nedenler (boş = hazır) */
  bekleyen: string[]
  eksik: string[]
  kapiBekliyor: boolean
}

export function kaynakHali(k: PaketKaynak, karar: Karar | undefined, types: VeriTuru[]): KaynakHali {
  const kr = karar ?? BOS_KARAR
  const tur = kr.veriTuru ?? k.tur?.veriTuru ?? null
  const ayniTur = tur === (k.esleme?.veriTuru ?? null)
  const mapping = kr.mapping ?? (ayniTur ? (k.esleme?.mapping ?? {}) : {})
  const bos: KaynakHali = {
    dahil: false,
    tur,
    mapping,
    bekleyen: [],
    eksik: [],
    kapiBekliyor: false,
  }
  if (k.durum === 'hata') return bos
  if (k.durum === 'atlandi' && !kr.turSecildi) return bos
  const bekleyen: string[] = []
  if (!tur) bekleyen.push('Veri türü seçilmedi')
  else if (k.durum !== 'atlandi' && (!k.tur || k.tur.uymuyor || !k.tur.emin) && !kr.turSecildi) bekleyen.push('Veri türü belirsiz')
  if (kr.yukleniyor) bekleyen.push('Eşleme önerisi yükleniyor')
  const tt = types.find((t) => t.key === tur)
  const eksik = tt && !kr.yukleniyor ? tt.fields.filter((f) => f.required && mapping[f.key] === undefined).map((f) => f.label) : []
  if (eksik.length) bekleyen.push(`Zorunlu alan eşlenmedi: ${eksik.join(', ')}`)
  // kapı sunucunun önerdiği eşlemeyle hesaplandı; eşleme değiştiyse yeniden hesabı uygulamadaki ön kontrol yapar
  const kapiBekliyor = (k.kapi?.uyarilar.length ?? 0) > 0 && kr.mapping === null && ayniTur && !kr.gerekce.trim()
  if (kapiBekliyor) bekleyen.push('Güvenlik kapısı uyarısı — gerekçe gerekir')
  if (k.baslikBelirsiz && !kr.eslemeAcildi) bekleyen.push('İlk satırın başlık mı veri mi olduğu belirsiz — eşlemeyi açıp doğrulayın')
  if (kr.mode === 'replace' && !kr.replaceOnay) bekleyen.push('“Tümünü yaz” onayı verilmedi')
  return { dahil: true, tur, mapping, bekleyen, eksik, kapiBekliyor }
}

/** Sunucunun sıralama kuralı (import_paket SIRA + SIRA_KURALI): tür sırası, tür içinde önce tümünü yaz, eşitlikte istek sırası. */
export function siraHesapla(kaynaklar: PaketKaynak[], haller: Record<string, KaynakHali>, kararlar: Record<string, Karar>): string[] {
  const idx = (t: string | null) => {
    const i = PAKET_TURLER.indexOf((t ?? '') as (typeof PAKET_TURLER)[number])
    return i < 0 ? PAKET_TURLER.length : i
  }
  return kaynaklar
    .map((k, i) => ({ k, i }))
    .filter(({ k }) => haller[k.kaynak]?.dahil)
    .sort((a, b) => {
      const ta = idx(haller[a.k.kaynak]!.tur)
      const tb = idx(haller[b.k.kaynak]!.tur)
      if (ta !== tb) return ta - tb
      const ma = kararlar[a.k.kaynak]?.mode === 'replace' ? 0 : 1
      const mb = kararlar[b.k.kaynak]?.mode === 'replace' ? 0 : 1
      return ma !== mb ? ma - mb : a.i - b.i
    })
    .map(({ k }) => k.kaynak)
}

export interface UygulaDurumu {
  sira: string[]
  uygulanacak: number
  bekleyen: number
  satir: number
  kapali: boolean
  /** alt çubuğun ana cümlesi */
  neden: string
  /** alt çubuğun ikinci cümlesi */
  not: string | null
  atlanan: number
  okunamayan: number
}

/** "Paketi uygula": onay bekleyen kaynak, sürmekte olan önizleme ya da uygulanacak kaynak yokken KAPALI; neden sayılır. */
export function uygulaDurumu(
  p: { kaynaklar: PaketKaynak[]; dosyalar: PaketDosya[] },
  haller: Record<string, KaynakHali>,
  kararlar: Record<string, Karar>,
  suren: number,
): UygulaDurumu {
  const sira = siraHesapla(p.kaynaklar, haller, kararlar)
  const bekleyen = sira.filter((id) => haller[id]!.bekleyen.length > 0).length
  const satir = sira.reduce((s, id) => s + (p.kaynaklar.find((k) => k.kaynak === id)?.satir ?? 0), 0)
  const atlanan = p.kaynaklar.filter((k) => !haller[k.kaynak]?.dahil && k.durum !== 'hata').length
  const okunamayan =
    p.dosyalar.filter((d) => d.hata).length + p.kaynaklar.filter((k) => k.durum === 'hata' && !p.dosyalar.find((d) => d.dosyaId === k.dosyaId)?.hata).length
  const disarida = atlanan + okunamayan
  const not = disarida
    ? `· ${disarida === 1 && atlanan === 1 ? '1 atlanan kaynak' : disarida === 1 ? '1 okunamayan dosya' : `${disarida} atlanan ve okunamayan kaynak`} uygulanmaz`
    : null
  if (suren > 0)
    return {
      sira,
      uygulanacak: sira.length,
      bekleyen,
      satir,
      kapali: true,
      neden: `${suren} dosyanın önizlemesi sürüyor · bitmeden uygulanamaz`,
      not: null,
      atlanan,
      okunamayan,
    }
  if (sira.length === 0)
    return {
      sira,
      uygulanacak: 0,
      bekleyen,
      satir,
      kapali: true,
      neden: 'Uygulanacak kaynak yok',
      not,
      atlanan,
      okunamayan,
    }
  if (bekleyen > 0)
    return {
      sira,
      uygulanacak: sira.length,
      bekleyen,
      satir,
      kapali: true,
      neden: `${bekleyen} kaynak kararınızı bekliyor.`,
      not: 'Uygulama açılmadan önce düzeltin.',
      atlanan,
      okunamayan,
    }
  return {
    sira,
    uygulanacak: sira.length,
    bekleyen: 0,
    satir,
    kapali: false,
    neden: `${sira.length} kaynak hazır`,
    not,
    atlanan,
    okunamayan,
  }
}

/** Uygulama isteği gövdesi — tür ve eşleme her kaynakta AÇIKÇA gider (sunucu öneriyi kendiliğinden uygulamaz).
 *  Tur 21-B: tür kartındaki (2+ uyumlu dosya) kaynaklar `turler[]` ile TEK eşleme + mükerrer seçimiyle gider (kaynak
 *  listesi açık: uygulanmış / ayrı eşlenmiş olan girmez); sütunları farklı ve "Ayrı eşle" denmemiş kaynak hiç gitmez. */
export function uygulaGovdesi(
  p: Paket,
  haller: Record<string, KaynakHali>,
  kararlar: Record<string, Karar>,
  dry: boolean,
  yalniz?: string[],
  turKararlari: Record<string, TurKarar> = {},
  ayri: Set<string> = new Set(),
) {
  const sira = siraHesapla(p.kaynaklar, haller, kararlar).filter((id) => !yalniz || yalniz.includes(id))
  const { uye, farkli } = turUyelik(p, ayri)
  const turler = turGruplari(p).flatMap((g) => {
    const ids = sira.filter((id) => uye.get(id) === g.veriTuru)
    if (!ids.length) return []
    const tk = turKararlari[g.veriTuru] ?? BOS_KARAR
    const profil = tk.mapping === null ? (g.profil?.sablonId ?? null) : null
    return [
      {
        veri_turu: g.veriTuru,
        mapping: tk.mapping ?? turEslemesi(g, p.kaynaklar),
        kaynaklar: ids,
        mode: tk.mode,
        replace_onay: tk.mode === 'replace' && tk.replaceOnay,
        gerekce: tk.gerekce.trim(),
        mukerrer_secim: (tk as TurKarar).mukerrerSecim ?? VARSAYILAN_MUKERRER,
        ...(profil !== null ? { sablon_id: profil } : {}),
        ...(tk.yokSay ? { store_unmapped: false } : {}),
      },
    ]
  })
  return {
    dry_run: dry,
    ...(turler.length ? { turler } : {}),
    kaynaklar: sira
      .filter((id) => !uye.has(id) && !farkli.has(id))
      .map((id) => {
        const k = p.kaynaklar.find((x) => x.kaynak === id)!
        const h = haller[id]!
        const kr = kararlar[id] ?? BOS_KARAR
        const profil = h.tur === k.esleme?.veriTuru && kr.mapping === null ? (k.esleme?.profil?.sablonId ?? null) : null
        return {
          kaynak: id,
          veri_turu: h.tur!,
          mapping: h.mapping,
          mode: kr.mode,
          replace_onay: kr.mode === 'replace' && kr.replaceOnay,
          gerekce: kr.gerekce.trim(),
          ...(profil !== null ? { sablon_id: profil } : {}),
          ...(kr.yokSay ? { store_unmapped: false } : {}),
        }
      }),
  }
}

// ── Sonuç ──────────────────────────────────────────────────────────────────────────────────────

export type PaketDurum = 'tamam' | 'tamam_uyarili' | 'yarim' | 'hicbiri'
export interface SonucKaynak {
  kaynak: string
  dosya: string
  sayfa: string | null
  veriTuru: string | null
  sira: number
  mode: string | null
  durum: 'uygulandi' | 'hata' | 'yapilmadi'
  importRunId: number | null
  eklenen: number | null
  guncellenen: number | null
  atlanan: number | null
  hataSayisi: number | null
  yedek: string | null
  silinen: {
    birim: string
    kayit: number
    kalem: number | null
    firmalar: string[]
  } | null
  uyari: string | null
  hata: { http: number | null; mesaj: string } | null
  /** Tur 21-B: mükerrer seçimiyle atlanan satır (seçimsiz eski çağrıda null) */
  mukerrerAtlandi?: number | null
  /** Tur 21D Ş2: dosya içi birebir aynı satır sayısı (atlanmaz, yalnız sayılır; yoksa null) */
  mukerrerDosyaIci?: number | null
  /** Tur 31F: kaynağın sayacı — dosyada karşılığı olmayan silinen/silinecek kalem (sipariş dışı tür / eski yanıt: null) */
  kalemKaybi?: { kalem: number; siparis: number; ornekler: string[] } | null
  /** Tur 47 G: veritabanındakiyle birebir aynı, değişmeden yeniden yazılan teklif (sunucu quotes_unchanged; `atlanan` bunu
   *  içerir; teklif dışı tür / eski yanıt: null) */
  aynen?: number | null
}
export interface PaketSonuc {
  ok: boolean
  durum: PaketDurum
  metin: string | null
  kimlik: string | null
  dryRun: boolean
  kaynaklar: SonucKaynak[]
  uyarilar: { kaynak: string; metin: string }[]
}

/** replace_kapsami — tek dosya akışının okuyucusuyla (veri.ts parseReplace) aynı alanlar. */
function silinenOku(v: unknown): SonucKaynak['silinen'] {
  const o = obj(v)
  const kayit = num(o?.kayit_silinen)
  if (!o || kayit === null) return null
  return {
    birim: str(o.birim) ?? 'kayit',
    kayit,
    kalem: num(o.kalem_silinen),
    firmalar: arr(o.firmalar).flatMap((f) => (str(f) ? [str(f)!] : [])),
  }
}

const BIRIM: Record<string, string> = {
  siparis: 'sipariş',
  talep: 'talep',
  teklif: 'teklif',
  cari: 'cari kayıt',
}
/** "2 sipariş ve 3 kalem" · "4 cari kayıt" (IceriAktarPage silinecekMetni ile aynı biçim). */
export function silinenMetni(s: NonNullable<SonucKaynak['silinen']>, fmt: (n: number) => string): string {
  const b = `${fmt(s.kayit)} ${BIRIM[s.birim] ?? 'kayıt'}`
  return s.kalem === null ? b : `${b} ve ${fmt(s.kalem)} kalem`
}

const hataMetni = (v: unknown): string => (typeof v === 'string' ? v : (detailText(v) ?? 'bilinmeyen hata'))

/** Tur 35C: uygulama ilerlemesi (GET /paket/{paket}?ilerleme=true). Okunamazsa null — ekran yalnız süreyi sayar. */
export interface PaketIlerleme {
  durum: 'yok' | 'hazirlaniyor' | 'yaziliyor' | 'bitti' | 'durdu'
  /** yazımı biten kaynak */
  islenen: number
  toplam: number
  /** ön denetimde okunan kaynak (yazım başlamadan her kaynak okunur) */
  denetlenen: number
  sira: number | null
  dosya: string | null
  /** uygulanan kaynak (DENETIM-35C: durdu hâlinde "kaç yazıldı") */
  yazilan: number
  /** durdu: hata veren kaynağın sırası ve dosyası (yoksa null) */
  hataSira: number | null
  hataDosya: string | null
}

export function parsePaketIlerleme(raw: unknown): PaketIlerleme | null {
  const o = obj(obj(raw)?.ilerleme)
  if (!o) return null
  const durum = (['yok', 'hazirlaniyor', 'yaziliyor', 'bitti', 'durdu'] as const).find((d) => d === o.durum)
  const toplam = num(o.toplam)
  if (!durum || toplam === null) return null
  return {
    durum,
    islenen: num(o.islenen) ?? 0,
    toplam,
    denetlenen: num(o.denetlenen) ?? 0,
    sira: num(o.sira),
    dosya: str(o.dosya),
    yazilan: num(o.yazilan) ?? 0,
    hataSira: num(o.hata_sira),
    hataDosya: str(o.hata_dosya),
  }
}

/** İlerleme metni + yüzdesi: ön denetim yazımın önünde ayrı sayılır (ikisi de kaynak başına). */
export function ilerlemeOzeti(il: PaketIlerleme, bicim: (n: number) => string | null): { metin: string; yuzde: number | null } {
  const fmt = (n: number) => bicim(n) ?? String(n)
  if (il.toplam <= 0 || il.durum === 'yok') return { metin: 'ilerleme bekleniyor', yuzde: null }
  if (il.durum === 'durdu') {
    const yer = il.hataSira !== null ? ` · ${fmt(il.hataSira)}. kaynakta${il.hataDosya ? ` (${il.hataDosya})` : ''}` : ''
    return { metin: `durdu${yer} · ${fmt(il.yazilan)} / ${fmt(il.toplam)} kaynak yazıldı`, yuzde: (100 * il.yazilan) / il.toplam }
  }
  if (il.durum === 'hazirlaniyor') return { metin: `ön denetim · ${fmt(il.denetlenen)} / ${fmt(il.toplam)} kaynak okundu`, yuzde: (100 * il.denetlenen) / il.toplam }
  const su = il.durum === 'yaziliyor' && il.dosya ? ` · şu an ${il.sira !== null ? `${fmt(il.sira)}. ` : ''}${il.dosya}` : ''
  return { metin: `${fmt(il.islenen)} / ${fmt(il.toplam)} kaynak yazıldı${su}`, yuzde: (100 * il.islenen) / il.toplam }
}

export function parsePaketSonuc(raw: unknown): PaketSonuc | null {
  const o = obj(raw)
  if (!o) return null
  const durum = (['tamam', 'tamam_uyarili', 'yarim', 'hicbiri'] as PaketDurum[]).find((d) => d === o.durum)
  if (!durum) return null
  const ustHata = obj(o.hata)
  return {
    ok: o.ok === true,
    durum,
    metin: str(o.metin),
    kimlik: str(o.paket_kimligi),
    dryRun: o.dry_run === true,
    kaynaklar: arr(o.kaynaklar).flatMap((x, i): SonucKaynak[] => {
      const k = obj(x)
      const id = str(k?.kaynak)
      if (!k || !id) return []
      const d = k.durum === 'uygulandi' || k.durum === 'hata' ? k.durum : 'yapilmadi'
      const h = obj(k.hata) ?? (d === 'hata' && ustHata && ustHata.kaynak === id ? ustHata : null)
      return [
        {
          kaynak: id,
          dosya: str(k.dosya) ?? '',
          sayfa: str(k.sayfa),
          veriTuru: str(k.veri_turu),
          sira: num(k.sira) ?? i + 1,
          mode: str(k.mode),
          durum: d,
          importRunId: num(k.import_run_id),
          eklenen: num(k.inserted),
          guncellenen: num(k.updated),
          atlanan: num(k.skipped),
          hataSayisi: num(k.hata_sayisi),
          yedek: str(k.yedek),
          silinen: silinenOku(k.replace_kapsami),
          uyari: str(k.uyari),
          hata: h ? { http: num(h.http), mesaj: hataMetni(h.mesaj) } : null,
          mukerrerAtlandi: num(k.mukerrer_atlandi),
          mukerrerDosyaIci: num(obj(k.mukerrer)?.dosya_ici),
          aynen: num(k.quotes_unchanged),
          kalemKaybi:
            num(k.kalem_silinen_dosyada_yok) === null
              ? null
              : { kalem: num(k.kalem_silinen_dosyada_yok)!, siparis: num(k.kalem_azalan_siparis) ?? 0, ornekler: metinler(k.kalem_azalan_ornekler) },
        },
      ]
    }),
    uyarilar: arr(o.uyarilar).flatMap((u) => {
      const uu = obj(u)
      const k = str(uu?.kaynak)
      const m = str(uu?.metin)
      return k && m ? [{ kaynak: k, metin: m }] : []
    }),
  }
}

/** KAPI cevabı 1: yarım pakette "Uygulananı geri al" kısayolu YALNIZ tek kaynak uygulandıysa. */
export function geriAlKisayolu(s: PaketSonuc): SonucKaynak | null {
  if (s.durum !== 'yarim') return null
  const u = s.kaynaklar.filter((k) => k.durum === 'uygulandi' && k.importRunId !== null)
  return u.length === 1 ? u[0]! : null
}

/** "Kalanları yeniden dene" sonucu öncekiyle birleşir: önceden uygulananlar başta kalır, durum yeniden hesaplanır. */
export function sonucBirlestir(onceki: PaketSonuc, yeni: PaketSonuc): PaketSonuc {
  const eski = onceki.kaynaklar.filter((k) => k.durum === 'uygulandi' && !yeni.kaynaklar.some((y) => y.kaynak === k.kaynak))
  const kaynaklar = [...eski, ...yeni.kaynaklar].map((k, i) => ({
    ...k,
    sira: i + 1,
  }))
  const uygulanan = kaynaklar.filter((k) => k.durum === 'uygulandi')
  const hata = kaynaklar.some((k) => k.durum === 'hata')
  const uyarilar = [...onceki.uyarilar.filter((u) => eski.some((k) => k.kaynak === u.kaynak)), ...yeni.uyarilar]
  const durum: PaketDurum = hata ? (uygulanan.length ? 'yarim' : 'hicbiri') : uyarilar.length ? 'tamam_uyarili' : 'tamam'
  return { ...yeni, ok: !hata, durum, kaynaklar, uyarilar }
}

// ── Ön kontrol reddi (400 — hiçbir şey yazılmadı) ──────────────────────────────────────────────

export interface Ret {
  mesaj: string
  /** kaynak → kartın altındaki tek cümle */
  kaynaklar: Record<string, string>
}

export function retOku(detail: unknown, p: Paket): Ret {
  const d = obj(detail)
  const mesaj = typeof detail === 'string' ? detail : (str(d?.mesaj) ?? detailText(detail) ?? 'Ön kontrol reddetti')
  const out: Record<string, string> = {}
  const tek = str(d?.kaynak)
  if (tek) out[tek] = mesaj
  for (const x of arr(d?.kaynaklar)) {
    const k = obj(x)
    const id = str(k?.kaynak)
    if (id) out[id] = k?.kapi ? 'Gerekçe yazılmadı — gerekçe olmadan bu kaynak yazılmaz.' : mesaj
  }
  for (const c of arr(d?.cakismalar)) {
    for (const x of arr(obj(c)?.kaynaklar)) {
      const id = str(obj(x)?.kaynak)
      if (id) out[id] = 'Aynı firmaya ikinci “Tümünü yaz” — birini “Ekle ve güncelle” yapın ya da dosyaları birleştirin.'
    }
  }
  // sunucu kaynak kimliği vermediyse ret yine ekranda (kart işaretsiz) — sessiz kalmaz
  void p
  return { mesaj, kaynaklar: out }
}

/** "Siparişler" (çok sayfalı) · "Tek sayfa" (csv / tek sayfa). */
export const kaynakAdi = (k: { sayfa: string | null; sayfaSayisi?: number }): string => k.sayfa ?? 'Tek sayfa'
