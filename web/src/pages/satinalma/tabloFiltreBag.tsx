/**
 * Mesaj 30 — tablo filtresi sayfa bağı: sözleşme uçları (katalog, değer listesi), adres durumu (`tf`, `sutunlar`, `tg`),
 * terfi / indir (Süzgeç `f` ile), kayıtlı görünüm (mevcut `saved_views` ucu, ekran `tablo-<tablo>`).
 * Sözleşme: EMIR-denk-dashboard-tablo-filtre.md "Ortak sözleşme"; gerçek uç app/routers/tablolar.py (tipli: schema.d.ts).
 * Yanıt biçimi yine parse işlevlerinde doğrulanır (bozuk yanıt → katman çizilmez, eski tablo).
 */
import { TesisBaglantisi } from '../../drawer/TesisBaglantisi'
import { isValidElement, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigationType, useSearchParams } from 'react-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { apiGet, type GetParams, type GetPath } from '../../api/client'
import { useApiGet } from '../../api/query'
import { apiSend, detailText, SendError } from '../yonetim/istek'
import { formatF, parseF } from '../../shell/suzgec'
import { kisaBaslik } from '../../lib/kisaltmalar'
import {
  DataTable,
  FiltreliTablo,
  GroupTable,
  Bilgi,
  CellStack,
  NoData,
  fmtDate,
  fmtInt,
  sortRows,
  turluKolon,
  type Column,
  type SortState,
  durumEtiketi,
  filtreEtiketi,
  formatTf,
  parseKatalog,
  sutunlarCoz,
  sutunlarYaz,
  tfListesi,
  type HazirSet,
  type Katalog,
  type KatalogSutun,
  type TabloFiltresi,
  type TabloGorunumu,
  type GroupTableRow,
  type TabloFiltreDenetimi,
  type TabloOzeti,
  useSutunGenislik,
  useSutunSirasi,
  TabloArama,
  satirlariAra,
  useTabloArama,
} from '../../ui'
import {
  GORELI_ETIKET,
  bugunIso,
  tfDegerListesi,
  tfKosullari,
  tfNormal,
  tfSuz,
  tfTarih,
  type SutunTuru,
  type TfOkuyucu,
} from '../../ui/tabloKurali'
import type { TelefonSiralama } from '../../ui/DataTable'

export type TabloAdi = 'siparisler' | 'kalemler' | 'tedarikciler' | 'urunler' | 'teklifler' | 'talepler' | 'tasarruf' | 'denetim'

/** Yanıtın veri tarihi (`reference_date`, YYYY-AA-GG) → istemci tablosunun `refTarih`'i; yoksa / bozuksa undefined (bugün).
 * Göreli tarih (Son 30 gün…) sunucunun veri tarihine göre süzülür — Kişi › İşler deseni (Z2), Yönetici / hazır rapor (Z5). */
export function veriTarihi(yanit: unknown): string | undefined {
  const v = yanit && typeof yanit === 'object' ? (yanit as { reference_date?: unknown }).reference_date : undefined
  return typeof v === 'string' && /^\d{4}-\d{2}-\d{2}/.test(v) ? v.slice(0, 10) : undefined
}

const sayiMi = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined)
const metinler = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : typeof v === 'string' ? [v] : undefined)

/** Süzgeç kapsamı (değer listesine giden): yalnız firma, yıl, alan süzgeçleri (sunucu değer listesi aramayı uygulamaz). */
export function suzgecKapsami(base: Record<string, unknown>) {
  return { company_id: sayiMi(base.company_id), year: sayiMi(base.year), f: metinler(base.f) }
}

/** Terfi ("tüm sayfaya uygula") hedefi: katalogdaki `suzgec_anahtari`; yoksa terfi yok. */
export function terfiAlani(s: KatalogSutun | undefined): string | null {
  return s?.suzgecAnahtari ?? null
}

/** Katalog sütununa göre sunucu sıralaması (`siralama=<anahtar>:<yön>`); sıralanmayan / bilinmeyen sütun → yok. */
export function sunucuSiralamasi(k: Katalog | null, sort: { key: string; dir: 'asc' | 'desc' } | null): string | undefined {
  if (!k || !sort) return undefined
  const s = k.sutunlar.find((x) => x.anahtar === sort.key)
  return s?.siralanir ? `${s.anahtar}:${sort.dir}` : undefined
}

/** Excel `sutunlar`: görünen sütunlardan YALNIZ sunucu kataloğundakiler (sayfanın yerel sütunu sunucuda yok → 400). */
export function excelSutunlari(gorunen: readonly string[], sunucuKatalogu: Katalog | null): string | undefined {
  if (!sunucuKatalogu) return undefined
  const var_ = new Set(sunucuKatalogu.sutunlar.map((s) => s.anahtar))
  const l = gorunen.filter((a) => var_.has(a))
  return l.length ? l.join(',') : undefined
}

/** Sütun kataloğu; uç yoksa / bozuksa null → sayfa eski tabloyla çalışır (filtre katmanı çizilmez). */
export function useTabloKatalogu(tablo: TabloAdi, kapsam: Record<string, unknown>) {
  const q = useQuery({
    queryKey: ['tablo-katalog', tablo, kapsam.company_id ?? null, kapsam.year ?? null],
    queryFn: async ({ signal }) =>
      parseKatalog(await apiGet('/api/tablolar/{tablo}/sutunlar', { path: { tablo } }, signal)),
    retry: false,
    staleTime: 60_000,
    // Tur 93-B: firma/yıl değişince (yeni anahtar) katalog yeniden gelene kadar önceki katalog kalır. İstek kapsam
    // taşımaz (yanıt aynı); boşa düşseydi tablo bir an eski tabloya döner, tf'siz liste isteği gider ve kayıtlı
    // görünümün açılış kuralı "tablo kapandı" sanıp yeniden kurulurdu.
    placeholderData: (onceki, oncekiSorgu) => (oncekiSorgu?.queryKey[1] === tablo ? onceki : undefined),
  })
  return q.data ?? null
}

/** Değer listesi isteğine ekranın tabloya özel ek süzgeçleri: Tasarruf `currency`; Denetim eski süzgeçleri (`eylem`,
 * `kullanici`, `basarili`, `baslangic`, `bitis` — `/api/settings/denetim` ile aynı ad). Boş değer gönderilmez. */
export type DegerEkSuzgec = Readonly<Record<string, string | number | boolean | null | undefined>>

export function degerYukleyici(tablo: TabloAdi, kapsam: Record<string, unknown>, ek: DegerEkSuzgec = {}) {
  // ek süzgeç: değer listesi sayıları tablodaki satırlarla aynı kapsamda (sunucu parametresi D2 — şema tipi henüz eski
  // olabilir, ek alanlar yerel tipten geçer)
  const ekTemiz = Object.fromEntries(Object.entries(ek).filter(([, v]) => v !== undefined && v !== null && v !== ''))
  return (sutun: string, ara: string, digerTf: string[], signal: AbortSignal): Promise<unknown> =>
    apiGet(
      '/api/tablolar/{tablo}/degerler',
      { path: { tablo }, query: { ...suzgecKapsami(kapsam), ...(ekTemiz as object), sutun, ara: ara || undefined, tf: digerTf } },
      signal,
    )
}

/** Göreli tarih ek etiketi (sözleşmedeki tabloya özel kural). */
export const GORELI_EK = { termin_gecmis: 'Termini geçmiş' }

/** Hazır sütun setleri (sözleşme grup anahtarları). */
export const HAZIR_SETLER: HazirSet[] = [
  { ad: 'Özet' },
  { ad: 'Finans', gruplar: ['siparis', 'tedarikci', 'tutar', 'fatura'] },
  { ad: 'Lojistik', gruplar: ['siparis', 'malzeme', 'teslim', 'nakliye'] },
  { ad: 'Tümü', tumu: true },
]

/**
 * Adres durumu: `tf` (tekrarlı), `sutunlar` (virgüllü; varsayılan = parametre yok). Terfi: `in` koşulu Süzgeç'e `f`
 * olarak taşınır (tabloda kalmaz) + Geri al; indir: Süzgeç `f` çipi tablo `tf`'sine iner.
 */
/** Adreste bir anahtarın tüm değerlerini yeniden kurar (yaz işlemleri tekrar çağrılsa da sonuç aynı — idempotent). */
function kur(n: URLSearchParams, ad: string, cikar: (x: string) => boolean, ekle?: string) {
  const kalan = n.getAll(ad).filter((x) => !cikar(x) && x !== ekle)
  n.delete(ad)
  for (const x of kalan) n.append(ad, x)
  if (ekle !== undefined) n.append(ad, ekle)
}
const tfAnahtari = (x: string) => tfListesi([x])[0]?.anahtar
/** Tablo adresinin (tf, sütunlar, görünüm) imzası — dış gezinme / kendi yazım ayrımı için. */
const tabloImzasi = (n: URLSearchParams) => JSON.stringify([n.getAll('tf'), n.get('sutunlar'), n.get('tg')])

export function useTabloAdresi(katalog: Katalog | null) {
  const [sp, setSp] = useSearchParams()
  const tfKey = JSON.stringify(sp.getAll('tf'))
  const filtreler = useMemo(() => tfListesi(JSON.parse(tfKey) as string[]), [tfKey])
  const tf = useMemo(() => filtreler.map(formatTf), [filtreler])
  const sutunHam = sp.get('sutunlar')
  const sutunlar = useMemo(() => (katalog ? sutunlarCoz(sutunHam, katalog) : []), [katalog, sutunHam])
  const [terfiNotu, setTerfiNotu] = useState<{ metin: string; geriAl: () => void } | null>(null)
  const byKey = useMemo(() => new Map(katalog?.sutunlar.map((s) => [s.anahtar, s]) ?? []), [katalog])

  // Tur 93-B: bu tablonun KENDİ yazımının bıraktığı tablo adresi imzası; görünüm kancası dışarıdan gelen gezinmeyi
  // (aynı sayfadayken çekmecenin "Tümü · filtreyle" bağlantısı) kullanıcının kendi tablo işleminden bununla ayırır
  const kendiImza = useRef<string | null>(null)
  const yaz = useCallback(
    (fn: (n: URLSearchParams) => void) =>
      setSp((prev) => {
        const n = new URLSearchParams(prev)
        fn(n)
        n.delete('sayfa')
        kendiImza.current = tabloImzasi(n)
        return n
      }),
    [setSp],
  )
  /** imza son kendi yazımımızın sonucu mu (bir kez sorulur, sonra unutulur) */
  const kendiYazimiMi = useCallback((imza: string) => {
    const k = kendiImza.current === imza
    kendiImza.current = null
    return k
  }, [])
  const yazRef = useRef(yaz)
  useLayoutEffect(() => {
    yazRef.current = yaz
  })
  const setFiltreler = useCallback(
    (list: TabloFiltresi[]) => {
      yaz((n) => {
        n.delete('tf')
        for (const f of list) n.append('tf', formatTf(f))
      })
    },
    [yaz],
  )
  const setSutunlar = useCallback(
    (list: string[]) => {
      if (!katalog) return
      const v = sutunlarYaz(list, katalog)
      yaz((n) => (v === null ? n.delete('sutunlar') : n.set('sutunlar', v)))
    },
    [katalog, yaz],
  )

  const terfi = useMemo(
    () => ({
      uygun: (a: string) => terfiAlani(byKey.get(a)) !== null,
      uygula: (f: TabloFiltresi) => {
        const alan = terfiAlani(byKey.get(f.anahtar))
        if (alan === null) return
        const fStr = formatF({ alan, degerler: f.degerler, bos: !!f.bos })
        const tfStr = formatTf(f)
        yaz((n) => {
          kur(n, 'tf', (x) => tfAnahtari(x) === f.anahtar)
          kur(n, 'f', (x) => x === fStr, fStr)
        })
        setTerfiNotu({
          metin: `${filtreEtiketi(f, byKey.get(f.anahtar))} Süzgeç’e taşındı. Sayfadaki kartlar ve diğer tablolar da daraldı.`,
          geriAl: () => {
            setTerfiNotu(null)
            // Geri al sonradan tıklanır: react-router setSearchParams işlevi KENDİ çizimindeki adresi kullanır (bayat
            // kapanış → eski adres yeniden yazılırdı). Bu yüzden o anki `yaz` ref'ten okunur.
            yazRef.current((n) => {
              kur(n, 'f', (x) => x === fStr)
              kur(n, 'tf', (x) => tfAnahtari(x) === f.anahtar, tfStr)
            })
          },
        })
      },
    }),
    [yaz, byKey],
  )

  const fKey = JSON.stringify(sp.getAll('f'))
  const indir = useMemo(() => {
    if (!katalog) return []
    // Süzgeç alanı → tablo sütunu (katalog `suzgec_anahtari` tersinden)
    const sutunu = new Map(katalog.sutunlar.filter((s) => s.suzgecAnahtari && s.filtrelenir).map((s) => [s.suzgecAnahtari!, s]))
    return (JSON.parse(fKey) as string[])
      .map((raw) => ({ raw, s: parseF(raw) }))
      .filter((x): x is { raw: string; s: NonNullable<ReturnType<typeof parseF>> } => !!x.s && !x.s.op && sutunu.has(x.s.alan))   // 46-B: koşullu f eskisi gibi indirilmez
      .map(({ raw, s }) => {
        const k = sutunu.get(s.alan)!
        const f: TabloFiltresi = s.bos ? { anahtar: k.anahtar, op: 'in', degerler: s.degerler, bos: true } : { anahtar: k.anahtar, op: 'in', degerler: s.degerler }
        return {
          etiket: filtreEtiketi(f, k),
          uygula: () =>
            yaz((n) => {
              kur(n, 'f', (x) => x === raw)
              kur(n, 'tf', (x) => tfAnahtari(x) === f.anahtar, formatTf(f))
            }),
        }
      })
  }, [katalog, fKey, yaz])

  return { filtreler, tf, sutunlar, setFiltreler, setSutunlar, terfi, terfiNotu, indir, sp, yaz, kendiYazimiMi }
}

// ── Kayıtlı görünüm (mevcut saved_views; durum sözleşmesi: {tablo, tf[], siralama, sutunlar[], varsayilan, yildiz}) ──

export interface TabloGorunumDurumu {
  tablo: string
  tf: string[]
  siralama: string | null
  sutunlar: string[]
  varsayilan: boolean
  yildiz: boolean
}

function durumOku(v: unknown): TabloGorunumDurumu | null {
  if (!v || typeof v !== 'object') return null
  const o = v as Record<string, unknown>
  const dizi = (x: unknown) => (Array.isArray(x) ? x.filter((y): y is string => typeof y === 'string') : [])
  if (typeof o.tablo !== 'string') return null
  return { tablo: o.tablo, tf: dizi(o.tf), siralama: typeof o.siralama === 'string' ? o.siralama : null, sutunlar: dizi(o.sutunlar), varsayilan: o.varsayilan === true, yildiz: o.yildiz === true }
}

// Son açılan görünüm tarayıcıda (kişisel kolaylık; sunucuya gitmez). Erişilemezse sessizce yok sayılır.
const sonAnahtar = (tablo: string) => `denk.sonGorunum.${tablo}`
function sonGorunumOku(tablo: string): string | null {
  try {
    return localStorage.getItem(sonAnahtar(tablo))
  } catch {
    return null
  }
}
function sonGorunumYaz(tablo: string, id: string | null) {
  try {
    if (id === null) localStorage.removeItem(sonAnahtar(tablo))
    else localStorage.setItem(sonAnahtar(tablo), id)
  } catch {
    // özel pencere / engelli depolama: hatırlama yok, görünüm yine çalışır
  }
}

export function useTabloGorunumleri({
  tablo,
  katalog,
  adres,
  siralama,
  setSiralama,
  siralamaParam,
}: {
  tablo: TabloAdi
  katalog: Katalog | null
  adres: ReturnType<typeof useTabloAdresi>
  siralama: string | null
  setSiralama: (s: string | null) => void
  /** Sıralama adreste bu parametredeyse (Tur 71): görünüm sıralamayı filtre/sütunlarla AYNI adres yazımında kurar.
   *  Ayrı `setSiralama` çağrısı react-router'ın aynı çizimdeki adresinden yazdığı için önceki yazımı (tf/sütunlar/tg) eziyordu. */
  siralamaParam?: string
}) {
  const ekran = `tablo-${tablo}`
  const qc = useQueryClient()
  const [hata, setHata] = useState<string | null>(null)
  const q = useApiGet('/api/views', { query: { screen: ekran } }, { enabled: !!katalog })
  const liste = useMemo(() => {
    const ham = Array.isArray(q.data) ? (q.data as unknown[]) : []
    return ham
      .map((r) => (r && typeof r === 'object' ? (r as Record<string, unknown>) : {}))
      .map((r) => ({ id: typeof r.id === 'number' ? String(r.id) : null, ad: typeof r.name === 'string' ? r.name : '', mine: r.mine !== false, owner: typeof r.owner === 'string' ? r.owner : null, durum: durumOku(r.state) }))
      .filter((r): r is { id: string; ad: string; mine: boolean; owner: string | null; durum: TabloGorunumDurumu } => r.id !== null && r.durum !== null && r.durum.tablo === tablo)
  }, [q.data, tablo])
  const aktifId = adres.sp.get('tg')
  const aktif = liste.find((g) => g.id === aktifId) ?? null
  const simdi: TabloGorunumDurumu = { tablo, tf: adres.tf, siralama, sutunlar: adres.sutunlar, varsayilan: aktif?.durum.varsayilan ?? false, yildiz: aktif?.durum.yildiz ?? false }
  const ayni = (a: TabloGorunumDurumu) => a.tf.join('&') === simdi.tf.join('&') && a.siralama === simdi.siralama && a.sutunlar.join(',') === simdi.sutunlar.join(',')
  const degisti = aktif ? !ayni(aktif.durum) : false

  const uygula = useCallback(
    (id: string | null, d: TabloGorunumDurumu | null, opt?: { filtreAdrestenKalsin?: boolean }) => {
      // filtreAdrestenKalsin (Tur 93-B): süzgeçli bağlantıyla girişte bağlantının tf'si ve adresteki sıralama kalır;
      // görünümden yalnız sütunlar (sıra, gizli) ve — adreste sıralama yoksa — sıralama gelir
      const kalsin = !!opt?.filtreAdrestenKalsin
      const adresSiralamasi = kalsin && siralamaParam ? adres.sp.get(siralamaParam) : null
      adres.yaz((n) => {
        if (!kalsin) n.delete('tf')
        n.delete('sutunlar')
        if (id === null) n.delete('tg')
        else n.set('tg', id)
        if (d) {
          if (!kalsin) for (const x of d.tf) n.append('tf', x)
          if (katalog) {
            const v = sutunlarYaz(sutunlarCoz(d.sutunlar.join(','), katalog), katalog)
            if (v !== null) n.set('sutunlar', v)
          }
        }
        if (siralamaParam && adresSiralamasi === null) {
          if (d?.siralama) n.set(siralamaParam, d.siralama)
          else n.delete(siralamaParam)
        }
      })
      if (!siralamaParam) setSiralama(d?.siralama ?? null)
      sonGorunumYaz(tablo, id)
    },
    [adres, katalog, setSiralama, siralamaParam, tablo],
  )

  // Açılış: adreste tablo durumu yoksa sayfa bir kez SON açılan görünümle (Tur 71, karar: "kaydediyorum, sayfaya geri
  // gelince gidiyor"), o yoksa varsayılan görünümle açılır. "Tüm …" seçilmişse son görünüm silinir → varsayılana döner.
  // Tur 93-B (karar: "kaydettiğim sütun listesi sayfaya her girdiğimde başa dönüyor"): açılış kuralı kancanın ömrüne
  // değil TABLONUN görünür oluşuna bağlı. Aynı sayfada tablo gizlenip geri gelince (Siparişler › Kalemler → Siparişler,
  // Teklifler › Tasarruf → Gruplar) bileşen sökülmez, sekme değişimi tablo adresini (tf/sütunlar/tg) siler; eskiden
  // `acildi` true kaldığı için görünüm yeniden kurulmuyor, tablo varsayılan sütunlarla açılıyordu. Tablo kapanınca
  // (katalog null — çağıran o tabloyu çizmiyor) bayrak iner; geri gelince kural yeniden işler.
  const acildi = useRef(false)
  // Tur 93-B (ekran ölçümü): sayfa AÇIKKEN aynı sayfaya gezinme (Siparişler'de sipariş çekmecesinden "Tümü · filtreyle")
  // bileşeni sökmez; adres tg/sütunlarsız tf'li olur ama `acildi` true kaldığı için kural işlemiyordu → varsayılan sütunlar.
  // Tablo adresi DIŞARIDAN değişince (kendi yazımımız değil, geri/ileri tuşu değil) ve adreste görünüm/sütun yoksa kural
  // yeniden işler. Kullanıcının kendi süzgeç değişikliği, "Tüm …" seçimi (ikisi de `adres.yaz`) görünümü geri yazmaz.
  const gezinme = useNavigationType()
  const imza = tabloImzasi(adres.sp)
  const oncekiImza = useRef(imza)
  const { kendiYazimiMi, sp: adresSp } = adres
  useEffect(() => {
    if (imza === oncekiImza.current) return
    oncekiImza.current = imza
    const kendi = kendiYazimiMi(imza)
    if (kendi || gezinme === 'POP') return
    if (!adresSp.has('sutunlar') && !adresSp.has('tg')) acildi.current = false
  }, [imza, gezinme, kendiYazimiMi, adresSp])
  useEffect(() => {
    if (!katalog) {
      acildi.current = false
      return
    }
    if (acildi.current || !q.isSuccess) return
    acildi.current = true
    // Adreste sütun ya da görünüm varsa adres esastır (yer imi, geri tuşu, paylaşılan bağlantı).
    // Tur 93-B: adres YALNIZ tf taşıyorsa (çekmecenin "Tümü · filtreyle" bağlantısı, karışık tesis bağlantısı) eskiden
    // görünüm hiç uygulanmıyor, sütunlar varsayılana dönüyordu. Artık görünümün sütunları gelir, süzgeç bağlantınınki kalır
    // (görünümün süzgeci eklenmez). Düğme görünüm adını + değişiklik noktasını gösterir: ekrandaki süzgeç görünümden farklı,
    // "Geri al" görünümün kendi süzgecine döner. (Arama `ara` tablo adresi değildir, zaten engellemez.)
    if (adres.sp.has('sutunlar') || adres.sp.has('tg')) return
    const son = sonGorunumOku(tablo)
    const v = liste.find((g) => g.id === son) ?? liste.find((g) => g.mine && g.durum.varsayilan)
    if (v) uygula(v.id, v.durum, { filtreAdrestenKalsin: adres.sp.has('tf') })
  }, [katalog, q.isSuccess, liste, adres.sp, uygula, tablo])

  const yenile = () => qc.invalidateQueries({ queryKey: ['api', '/api/views'] })
  const hataMetni = (e: unknown) => (e instanceof SendError ? (detailText(e.detail) ?? e.message) : e instanceof Error ? e.message : 'Kaydedilemedi')
  const gorunumler: TabloGorunumu[] = liste.map((g) => ({
    id: g.id,
    ad: g.ad,
    tarif: `${g.durum.tf.length} filtre · ${g.durum.sutunlar.length} sütun`,
    yildiz: g.durum.yildiz,
    varsayilan: g.durum.varsayilan,
    paylasilan: g.mine ? null : (g.owner ?? 'paylaşılan'),
    // Tur 39: tek görünüm menüsünde sil (yalnız kendi görünümü); açık görünüm silinirse tablo tümüne döner
    onSil: g.mine
      ? async () => {
          setHata(null)
          try {
            await apiSend('DELETE', '/api/views/{view_id}', { path: { view_id: Number(g.id) } })
            await yenile()
            if (g.id === aktifId) uygula(null, null)
          } catch (e) {
            setHata(hataMetni(e))
          }
        }
      : undefined,
  }))

  return {
    gorunumler,
    aktifId: aktif?.id ?? null,
    degisti,
    hata,
    onAc: (id: string | null) => {
      const g = liste.find((x) => x.id === id) ?? null
      uygula(g?.id ?? null, g?.durum ?? null)
    },
    onGeriAl: () => uygula(aktif?.id ?? null, aktif?.durum ?? null),
    onKaydet: async () => {
      if (!aktif) return
      try {
        await apiSend('PUT', '/api/views/{view_id}', { path: { view_id: Number(aktif.id) }, body: { state: { ...simdi } } })
        await yenile()
      } catch (e) {
        setHata(hataMetni(e))
      }
    },
    onYeni: async (ad: string, s: { varsayilan: boolean; yildiz: boolean }) => {
      setHata(null)
      try {
        const r = (await apiSend('POST', '/api/views', { body: { name: ad, screen: ekran, state: { ...simdi, ...s }, shared: false } })) as { id?: unknown }
        await yenile()
        if (typeof r?.id === 'number') {
          adres.yaz((n) => n.set('tg', String(r.id)))
          sonGorunumYaz(tablo, String(r.id))
        }
      } catch (e) {
        setHata(hataMetni(e))
        throw e
      }
    },
  }
}

/** Sıfır sonuçta: verilen tf listesiyle kaç satır (liste ucu, tek satırlık sayfa; tablo_ozet.satir ya da total). */
export function satirSayaci<P extends GetPath>(path: P, params: Record<string, unknown>) {
  return async (tf: string[], signal: AbortSignal): Promise<number | null> => {
    const query = { ...params, tf, limit: 1, offset: 0, page: 1, page_size: 1 } as GetParams<P>['query']
    const o = (await apiGet(path, { query } as GetParams<P>, signal)) as Record<string, unknown> | null
    const oz = o && typeof o.tablo_ozet === 'object' && o.tablo_ozet ? (o.tablo_ozet as Record<string, unknown>) : null
    const n = oz?.satir ?? o?.total
    return typeof n === 'number' && Number.isFinite(n) ? n : null
  }
}

// ── Katalog sütunu → tablo sütunu (Siparişler, Talepler … aynı kural) ──

// Mesaj 37: türe göre genişlik/hizalama/yazı tek tanımdan (ui/sutunTurleri) — burada tablo tutulmaz

// Tur 65-A: ondalık gösterilen TUTAR sütunu (sunucu kataloğunda `sayi` + tutar/fatura grubu; kur, yüzde ve sayaç hariç)
// her zaman 2 hane ("277,50"; tam sayı da "1.250,00" — sütun içinde karışık yazım yok). Birim FİYAT 2 hane en az, 4 en çok
// ("0,0125" kesilmez). `para` (TL toplamı) tam sayı kalır (fmtInt) — değişmez.
const TUTAR_DISI = /(_pct|_items|_count|_kalem|_orani)$|^exchange_rate$/
const EK_TUTAR = new Set(['saving', 'fatura_farki'])
const TUTAR_2 = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const FIYAT_2_4 = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 4 })

/** Katalog sütunu ondalıklı tutar/fiyat mı (2 hane sabit gösterilir) — `para`/`tutar` türü (tam sayı TL) DEĞİL. */
export function ondalikTutarSutunu(s: Pick<KatalogSutun, 'anahtar' | 'tur' | 'grup'>): boolean {
  if (s.tur !== 'sayi') return false
  if (EK_TUTAR.has(s.anahtar)) return true
  return (s.grup === 'tutar' || s.grup === 'fatura') && !TUTAR_DISI.test(s.anahtar)
}

/** Tutar hücresi metni: fiyat sütunu (anahtarda `price`) 2–4 hane, diğer tutar 2 hane sabit (tr-TR). */
export function tutarMetni(v: number, anahtar: string): string {
  return (/price/.test(anahtar) ? FIYAT_2_4 : TUTAR_2).format(v)
}

/** Sipariş düzeyi durum sütunları: değer kalem durumlarının virgüllü kümesi (sunucu `delivery_statuses` / `invoice_statuses`). */
const COKLU_DURUM = new Set(['delivery_statuses', 'invoice_statuses'])
/** Dökümün kalem durum sözcükleri (Hiç · Kısmen · OK). */
const KALEM_DURUMLARI = new Set(['OK', 'Hiç', 'Kısmen'])

/**
 * Tur 94-E (Siparişler 1440: hücrede ham "Hiç,OK"): sipariş düzeyi durum kümesi okunur yazıya. Tek değer olduğu gibi; birden
 * çok bilinen değer = "Kısmen" (dökümün kendi kısmi sözcüğü — kalemlerin bir kısmı tamam), kalem dağılımı ipucunda; bilinmeyen
 * değer varsa virgül + boşlukla liste (uydurma birleştirme yok). Hücre, Excel/kopya metni aynı işlevden.
 */
export function cokluDurumMetni(anahtar: string, v: string): { metin: string; ipucu: string | null } {
  if (!COKLU_DURUM.has(anahtar)) return { metin: durumEtiketi(anahtar, v), ipucu: null }
  const p = [...new Set(v.split(',').map((x) => x.trim()).filter(Boolean))]
  if (p.length <= 1) return { metin: p[0] ?? v, ipucu: null }
  const liste = p.join(', ')
  return p.every((x) => KALEM_DURUMLARI.has(x)) ? { metin: 'Kısmen', ipucu: `Kalemler: ${liste}` } : { metin: liste, ipucu: null }
}

function katalogHucresi(v: unknown, tur: KatalogSutun['tur'], anahtar: string, grup = ''): ReactNode {
  if (v === null || v === undefined || v === '') return <NoData />
  if (tur === 'durum' && typeof v === 'string' && COKLU_DURUM.has(anahtar)) {
    const d = cokluDurumMetni(anahtar, v)
    return <span className="dui-truncate" title={d.ipucu ?? d.metin}>{d.metin}</span>
  }
  if (tur === 'durum' && typeof v === 'string') {
    const ad = durumEtiketi(anahtar, v)
    return <span className="dui-truncate" title={ad}>{ad}</span>
  }
  if (typeof v === 'boolean' || (tur === 'evet_hayir' && typeof v === 'number')) return v ? 'Evet' : 'Hayır'
  if (typeof v === 'number') {
    if (Number.isFinite(v) && ondalikTutarSutunu({ anahtar, tur, grup })) return tutarMetni(v, anahtar)
    if (tur === 'para' || tur === 'tutar' || Number.isInteger(v)) return fmtInt(v) ?? <NoData />
    return v.toLocaleString('tr-TR', { maximumFractionDigits: 4 })
  }
  if (tur === 'tarih') return fmtDate(v) ?? String(v)
  return typeof v === 'string' ? <span className="dui-truncate" title={v}>{v}</span> : String(v)
}

/** Görünüm türü (Tur 56 hiza kuralı): sunucu kataloğunda kimlik/kod alanları (`*_no`, `*_code`, `*_vkn`) `metin` gelir;
 * ekranda kısa sabit değer gibi ORTAYA hizalanır. Süzgeç türü değişmez (kod → metin süzgeci). */
export function gorunumTuru(s: Pick<KatalogSutun, 'anahtar' | 'tur'>): KatalogSutun['tur'] | 'kod' {
  return s.tur === 'metin' && /_(no|code|vkn)$/.test(s.anahtar) ? 'kod' : s.tur
}

export const TESIS_SUTUNU = 'tesis'
export const TESIS_ATANMAMIS = 'Tesis atanmamış'
export const TESIS_KISMI_NOTU = 'Bu kaydın bir kısmı yetkiniz dışında'

/**
 * Tur 77: tesis hücresinin metni. Sunucu alanı hazır etikettir (`01 / 02 - Ad`, karışıkta "Karışık"), arayüz yeniden kurmaz.
 * Alan yanıtta hiç yoksa null: "atanmamış" denmez (sunucu henüz göndermiyor); alan null ise atanmamış; 0 ya da firma adı yazılmaz.
 */
export function tesisMetni(v: unknown): string | null {
  if (v === undefined) return null
  return typeof v === 'string' && v ? v : TESIS_ATANMAMIS
}

function tesisHucresi(v: unknown, kismi: unknown): ReactNode {
  const metin = tesisMetni(v)
  if (metin === null) return <NoData />
  const ana = metin === TESIS_ATANMAMIS ? <span className="dui-card__sub">{metin}</span> : <span className="dui-truncate" title={metin}>{metin}</span>
  return kismi === true ? <CellStack title={metin} primary={ana} secondary={TESIS_KISMI_NOTU} /> : ana
}

/** Tesis sütunu, satırdan okuyucuyla (istemci tablosu). Katalog sütunu `katalogKolonu` içinde aynı hücreyi alır. */
export function tesisKolonu<T>(oku: (r: T) => unknown, kismi?: (r: T) => unknown): Column<T> {
  return {
    key: TESIS_SUTUNU,
    header: 'Tesis',
    tur: 'metin',
    cell: (r) => tesisHucresi(oku(r), kismi?.(r)),
    text: (r) => tesisMetni(oku(r)) ?? '',
    sortValue: (r) => tesisMetni(oku(r)),
    width: 'minmax(130px, 1.2fr)',
    phoneSlot: 'alt',
  }
}

/** Tur 77: satır içi tesis kırılımı elemanı; `tesis` sunucunun hazır etiketi, ölçüler yanıtta firma satırıyla aynı birimde. */
export type TesisKirilimOgesi = { tesis?: unknown; tesis_id?: unknown }

/** Ham yanıt alanı → kırılım listesi; alan yoksa ya da bozuksa boş (kapı kapalı yanıtla aynı). */
export function tesisKirilimOku(v: unknown): Record<string, unknown>[] {
  return Array.isArray(v) ? v.filter((x): x is Record<string, unknown> => !!x && typeof x === 'object') : []
}

/** Kapı kapalıyken sunucu `[]` döner: hiçbir satırda kırılım yoksa sütun da yok. */
export function tesisKirilimiVar<T>(rows: readonly T[], oku: (r: T) => readonly unknown[] | null | undefined): boolean {
  return rows.some((r) => (oku(r)?.length ?? 0) > 0)
}

/**
 * "N tesis" + kırılım paneli. Panel `Bilgi`: tablo satırı sabit yükseklikli ve hücresi `overflow: hidden` (ui.css
 * `.dui-table__row`, `.dui-table__cell`), satır içinde açılan içerik kesilirdi; panel gövdeye çizilir, telefonda alt sayfadır.
 * Metne tıklama da satırı açmaz.
 */
export function TesisKirilimHucresi<K extends TesisKirilimOgesi>({ satirlar, deger }: { satirlar: readonly K[] | null | undefined; deger: (k: K) => ReactNode }) {
  if (!satirlar || satirlar.length === 0) return <NoData />
  const metin = `${fmtInt(satirlar.length)} tesis`
  return (
    <span className="dui-cellstack__row" data-testid="tesis-kirilim" onClick={(e) => e.stopPropagation()}>
      <span className="dui-truncate">{metin}</span>
      <Bilgi label={`${metin}: kırılım`} title="Tesis kırılımı" align="end">
        {satirlar.map((k, i) => (
          <span key={i} className="dui-cellstack" data-testid="tesis-kirilim-satir">
            <span>{typeof k.tesis_id === 'number' && k.tesis_id > 0 ? <TesisBaglantisi id={k.tesis_id}>{tesisMetni(k.tesis) ?? `Tesis #${k.tesis_id}`}</TesisBaglantisi> : (tesisMetni(k.tesis) ?? TESIS_ATANMAMIS)}</span>
            <span className="dui-num">{deger(k)}</span>
          </span>
        ))}
      </Bilgi>
    </span>
  )
}

/** Firma toplamı satırının kırılım sütunu; çağıran `tesisKirilimiVar` ile koşullar. */
export function tesisKirilimKolonu<T, K extends TesisKirilimOgesi>(oku: (r: T) => readonly K[] | null | undefined, deger: (k: K) => ReactNode): Column<T> {
  return {
    key: TESIS_SUTUNU,
    header: 'Tesis',
    cell: (r) => <TesisKirilimHucresi satirlar={oku(r)} deger={deger} />,
    text: (r) => {
      const n = oku(r)?.length ?? 0
      return n > 0 ? `${n} tesis` : ''
    },
    sortValue: (r) => oku(r)?.length ?? 0,
    width: 'minmax(110px, 0.8fr)',
    phoneSlot: 'alt',
  }
}

/** Katalog sütunu → tablo sütunu (değer ham satırdan anahtarla; yoksa "veri yok", 0 değil). */
export function katalogKolonu<T extends { ham: Record<string, unknown> }>(s: KatalogSutun, px?: number): Column<T> {
  if (s.anahtar === TESIS_SUTUNU) {
    // kapı kapalıyken sunucu kataloğunda bu sütun yok; sıralama sunucuda (`sortValue` istemci sıralaması açmaz)
    return {
      ...tesisKolonu<T>((r) => r.ham[TESIS_SUTUNU], (r) => r.ham.kismi),
      header: kisaBaslik(s.ad, s.kisa),
      ...(px ? { width: `${px}px` } : {}),
      sortValue: s.siralanir ? () => null : undefined,
      ...(s.kural ? { info: s.kural } : {}),
    }
  }
  // Tur 63-E EK-2: başlık KISA (≤ 15, sözlük KATALOG_KISA); tam ad + kural ipucunda (i)
  const header = kisaBaslik(s.ad, s.kisa)
  const bilgi = [header !== s.ad ? s.ad : null, s.kural, s.kaynakBaslik && s.kaynakBaslik !== s.ad ? `Dosyadaki başlık: ${s.kaynakBaslik}` : null].filter(Boolean).join(' · ')
  return {
    key: s.anahtar,
    header,
    cell: (r) => katalogHucresi(r.ham[s.anahtar], s.tur, s.anahtar, s.grup),
    text: (r) => {
      const v = r.ham[s.anahtar]
      return typeof v === 'string' ? (s.tur === 'durum' ? cokluDurumMetni(s.anahtar, v).metin : v) : v === null || v === undefined ? '' : String(v)
    },
    tur: gorunumTuru(s),
    ...(px ? { width: `${px}px` } : {}),
    // sunucu sıralar (`siralama=<anahtar>:<yön>`); istemci yeniden sıralamaz
    ...(s.siralanir ? { sortValue: () => null } : {}),
    ...(bilgi ? { info: bilgi } : {}),
  }
}

// ── G1 (filtre yayma): sayfanın kendi zengin sütunlarını katalogla birleştirme — Tedarikçiler, Ürünler, Teklifler ──

/** Sayfanın hesapladığı, sunucu kataloğunda olmayan sütun (ör. 6 ay eğilimi, karne). Filtrelenmez; sıralanabilirse
 * sıralamayı sayfa kendisi (eski `sort_by`) yapar. */
export interface YerelSutun {
  anahtar: string
  ad: string
  tur?: KatalogSutun['tur']
  siralanir?: boolean
  grup?: string
  kural?: string
}

/** Kataloğa sayfanın yerel sütunlarını ekler (zaten varsa dokunmaz); grup yoksa "Hesaplanan" eklenir. */
export function katalogaYerelSutunlar(k: Katalog, yerel: readonly YerelSutun[]): Katalog {
  const var_ = new Set(k.sutunlar.map((s) => s.anahtar))
  const ek: KatalogSutun[] = yerel
    .filter((y) => !var_.has(y.anahtar))
    .map((y) => ({ anahtar: y.anahtar, ad: y.ad, grup: y.grup ?? 'hesaplanan', tur: y.tur ?? 'metin', varsayilanGorunur: false, filtrelenir: false, siralanir: !!y.siralanir, veriYok: false, ...(y.kural ? { kural: y.kural } : {}) }))
  if (!ek.length) return k
  const gruplar = [...k.gruplar]
  for (const g of new Set(ek.map((s) => s.grup))) if (!gruplar.some((x) => x.anahtar === g)) gruplar.push({ anahtar: g, ad: g === 'hesaplanan' ? 'Hesaplanan' : g })
  return { ...k, gruplar, sutunlar: [...k.sutunlar, ...ek] }
}

/**
 * Sayfanın varsayılan görünümü: `sira`daki sütunlar (katalogda olanlar) bu sırayla başa gelir ve görünür, kalanlar
 * gizli (sütun seçiciden açılır). Böylece katalog kipi açılınca tablo eski görünümüyle açılır; ilk sütun sabit.
 */
export function katalogVarsayilani(k: Katalog, sira: readonly string[]): Katalog {
  const byKey = new Map(k.sutunlar.map((s) => [s.anahtar, s]))
  const bas = sira.map((a) => byKey.get(a)).filter((s): s is KatalogSutun => !!s).map((s) => ({ ...s, varsayilanGorunur: true }))
  if (!bas.length) return k
  const secili = new Set(bas.map((s) => s.anahtar))
  return { ...k, sutunlar: [...bas, ...k.sutunlar.filter((s) => !secili.has(s.anahtar)).map((s) => ({ ...s, varsayilanGorunur: false }))] }
}

/** Liste yanıtının ham satırları, kimlik alanına göre (katalog sütunları anahtarla buradan okunur). */
export function hamSatirlar(raw: unknown, kimlik: (r: Record<string, unknown>) => string | null): Map<string, Record<string, unknown>> {
  const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  const out = new Map<string, Record<string, unknown>>()
  for (const r of Array.isArray(o.data) ? o.data : []) {
    if (!r || typeof r !== 'object') continue
    const k = kimlik(r as Record<string, unknown>)
    if (k !== null) out.set(k, r as Record<string, unknown>)
  }
  return out
}

/** Adresteki sıralama: eski kısa anahtar ya da katalog anahtarı (`alan:` dahil); bozuksa `varsayilan`. */
export function parseTabloSiralama(v: string | null, varsayilan: { key: string; dir: 'asc' | 'desc' }): { key: string; dir: 'asc' | 'desc' } {
  const m = /^((?:alan:)?[a-z0-9_]{1,64}):(asc|desc)$/.exec(v ?? '')
  return m ? { key: m[1] as string, dir: m[2] as 'asc' | 'desc' } : varsayilan
}

/**
 * Görünen sütunlar → tablo sütunları: `ozel[anahtar]` (sayfanın zengin hücresi, katalog sütunu ya da yerel sütun için)
 * varsa o, yoksa katalog hücresi; genişlik tutamacıyla ayarlanan px uygulanır. Bilinmeyen anahtar düşer.
 */
export function tabloKolonlari<T extends { ham: Record<string, unknown> }>(
  katalog: Katalog,
  gorunen: readonly string[],
  ozel: Readonly<Record<string, Column<T>>>,
  genislik: Readonly<Record<string, number>> = {},
): Column<T>[] {
  const byKey = new Map(katalog.sutunlar.map((s) => [s.anahtar, s]))
  return gorunen
    .map((a): Column<T> | null => {
      const px = genislik[a]
      const s = byKey.get(a)
      const o = ozel[a]
      if (o) {
        const c: Column<T> = { ...o, key: a }
        // Mesaj 37: sayfanın zengin hücresi türünü vermediyse kataloğun türü (hiza/genişlik tek kaynaktan)
        if (s && !c.tur) c.tur = s.tur
        if (s?.siralanir && !c.sortValue) c.sortValue = () => null
        if (s?.kural && !c.info) c.info = s.kural
        return px ? { ...c, width: `${px}px` } : c
      }
      return s ? katalogKolonu<T>(s, px) : null
    })
    .filter((c): c is Column<T> => c !== null)
}

// ── İstemci tablosu (Mesaj 30 yayma, G2): tam verisi istemcide olan analiz / izleme tabloları ──
// Katalog sayfanın kendi sütun tanımından (Column<T> + tür) üretilir; koşul kuralı `ui/tabloKurali` istemci karşılığı
// (sunucu `tablo_filtre.uyar` ile birebir — eşitlik testi ortak fikstürle). Durum bileşende (adres değil): bir sayfada
// birden çok tablo / analiz kartı vardır ve filtre YALNIZ o tabloyu daraltır (tasarım karar 11).


/** İstemci tablosunun sütun erişimi: tür + satır → ham değer (+ para sütununda kur yok bayrağı). Kural `ui/tabloKurali`. */
export interface IstemciSutun<T> {
  tur: SutunTuru
  deger: (r: T) => unknown
  kurYok?: (r: T) => unknown
  /** değer listesinde kova → okunur ad */
  etiketler?: Readonly<Record<string, string>>
}

/** Sütun erişiminden tek kuralın satır okuyucusu (`tfSuz`). Erişimi olmayan sütun filtrelenmez (koşulu kurulmaz). */
function okuyucu<T>(erisim: ReadonlyMap<string, IstemciSutun<T>>): TfOkuyucu<T> {
  return {
    deger: (r, a) => erisim.get(a)?.deger(r),
    kurYok: (r, a) => Boolean(erisim.get(a)?.kurYok?.(r)),
  }
}

export interface IstemciTabloAyari<T> {
  /** tablo kimliği (katalog adı) */
  tablo: string
  rows: readonly T[]
  columns: readonly Column<T>[]
  /** sütun türü; verilmezse sütun tanımından çıkarılır (sayısal `sortValue` → sayı, ISO tarih → tarih, metin) */
  turler?: Readonly<Partial<Record<string, SutunTuru>>>
  /** sütunun filtre değeri; verilmezse türüne göre `sortValue` / `text` */
  degerler?: Readonly<Partial<Record<string, (r: T) => unknown>>>
  /** para sütununda satırın kur yok bayrağı (sütun anahtarı → işlev) */
  kurYok?: Readonly<Partial<Record<string, (r: T) => unknown>>>
  /** göreli tarihin referansı (veri tarihi); yoksa bugün */
  refTarih?: string | null
  /** sonuç satırının toplam metni (filtreli satırlardan); verilmezse toplam parçası yazılmaz (toplanacak sütun yok);
   *  null dönerse "toplam veri yok" (toplanır ama değer yok) */
  toplamMetni?: (rows: readonly T[]) => string | null
  /** sayfalı liste: eldeki satırlar listenin tamamı mı (varsayılan evet). Değilse filtre ve değer listesi önce
   *  `tumunuYukle` ister — süzme yalnız yüklenen sayfada DEĞİL listenin tamamında (çekmece deseni) */
  tamYuklu?: boolean
  tumunuYukle?: () => void
  /** listenin gerçek toplamı (sonuç satırının paydası); yoksa eldeki satır */
  toplamSatir?: number | null
  /** filtrelenmeyen sütunlar (ör. işlem düğmeleri) — sütun seçicide kalır, hunisi çizilmez */
  filtrelenmez?: readonly string[]
  /** Tur 64-A: uygulanan tablo araması (görünen her sütunda; tablo filtresiyle VE) */
  arama?: string
  /** Tur 64-A: arama kutusu çizilmez (tablonun kendi araması var / tek satırlık özet) */
  aramaYok?: boolean
}

/** Tur 64-A: satırın aranan değerleri — görünen sütunların düz metni + sıralama/metin değeri (tutar, tarih ham). */
export function aramaDegerleri<T>(columns: readonly Column<T>[], r: T): unknown[] {
  const out: unknown[] = []
  for (const c of columns) {
    out.push(hucreMetni(c.cell(r)))
    if (c.text) out.push(c.text(r))
    if (c.sortValue) out.push(c.sortValue(r))
  }
  return out
}

/** Arama kutusu bu satır sayısından büyük tablolarda çizilir (küçük tablo zaten bir bakışta okunur); arama etkinse her zaman. */
export const ARAMA_ESIGI = 10

const ORNEK = 300

/**
 * Hücrenin görünen düz metni (sütunda `sortValue`/`text` yoksa filtre değeri): çocuk metinleri toplanır; çocuksuz
 * öğede `label`/`title`. Bileşen ÇAĞRILMAZ (kanca güvenliği) — iç bileşenin kendi çizdiği metin alınamaz (boş kalır).
 */
export function hucreMetni(n: ReactNode): string {
  if (n === null || n === undefined || typeof n === 'boolean') return ''
  if (typeof n === 'string' || typeof n === 'number') return String(n)
  if (Array.isArray(n)) return n.map(hucreMetni).filter(Boolean).join(' ')
  if (isValidElement(n)) {
    const p = n.props as Record<string, unknown>
    if (p.children !== undefined && p.children !== null) return hucreMetni(p.children as ReactNode)
    if (typeof p.label === 'string' || typeof p.label === 'number') return String(p.label)
    if (typeof p.title === 'string') return p.title
  }
  return ''
}

function turCikar<T>(c: Column<T>, rows: readonly T[], deger?: (r: T) => unknown): SutunTuru | null {
  const ornek = rows.slice(0, ORNEK)
  const al = deger ?? c.sortValue ?? c.text
  if (!al) return null
  const dolu = ornek.map((r) => al(r)).filter((v) => v !== null && v !== undefined && v !== '')
  if (dolu.length && dolu.every((v) => typeof v === 'number')) {
    // sayısal sıralama anahtarı + okunur metin + sola yaslı = sıra/derece (durum gibi); metni filtrelenir
    // (Mesaj 37: hiza/Mono türden de gelebilir — türü verilmiş sayı sütunu sıra sayılmaz)
    const k = turluKolon(c)
    if (!deger && c.text && k.align !== 'end' && !k.mono) return 'metin'
    return 'sayi'
  }
  if (dolu.length && dolu.every((v) => typeof v === 'string' && tfTarih(v) !== null && /^\d{4}-\d{2}-\d{2}/.test(v))) return 'tarih'
  if (dolu.length && dolu.every((v) => typeof v === 'boolean')) return 'evet_hayir'
  return 'metin'
}

/** Sayfanın sütun tanımı → katalog + sütun erişimi (filtre değeri). Değeri alınamayan sütun filtrelenmez. */
export function kolonKatalogu<T>(a: Pick<IstemciTabloAyari<T>, 'tablo' | 'rows' | 'columns' | 'turler' | 'degerler' | 'kurYok' | 'filtrelenmez'>): {
  katalog: Katalog
  erisim: Map<string, IstemciSutun<T>>
} {
  const erisim = new Map<string, IstemciSutun<T>>()
  const sutunlar: KatalogSutun[] = a.columns.map((c) => {
    if (a.filtrelenmez?.includes(c.key)) {
      return { anahtar: c.key, ad: c.header || c.key, grup: 'tablo', tur: 'metin', varsayilanGorunur: true, filtrelenir: false, siralanir: !!c.sortValue, veriYok: false }
    }
    // sıralama anahtarı / metni olmayan sütun: görünen düz metin (bütün satırlarda boşsa filtrelenmez — "veri yok" denmez)
    const gorunen = !a.degerler?.[c.key] && !c.sortValue && !c.text ? (r: T) => hucreMetni(c.cell(r)) || null : undefined
    const ozel = a.degerler?.[c.key] ?? (gorunen && a.rows.some((r) => gorunen(r) !== null) ? gorunen : undefined)
    const tur = a.turler?.[c.key] ?? (gorunen && ozel ? 'metin' : turCikar(c, a.rows, ozel))
    const al = ozel ?? (tur === 'metin' || tur === 'durum' ? (c.text ?? c.sortValue) : (c.sortValue ?? c.text))
    if (tur && al) {
      const ky = a.kurYok?.[c.key]
      erisim.set(c.key, { tur, deger: al, ...(ky ? { kurYok: ky } : {}) })
    }
    const veriYok = !!al && a.rows.length > 0 && a.rows.every((r) => tfNormal(tur ?? 'metin', al(r)) === null)
    return {
      anahtar: c.key,
      ad: c.header || c.key,
      grup: 'tablo',
      tur: tur ?? 'metin',
      varsayilanGorunur: true,
      filtrelenir: !!(tur && al),
      siralanir: !!c.sortValue,
      veriYok,
    }
  })
  return { katalog: { tablo: a.tablo, gruplar: [{ anahtar: 'tablo', ad: 'Sütunlar' }], sutunlar }, erisim }
}

/** İstemci tablosunun filtre + sütun seçici durumu ve FiltreliTablo denetimi. Satırlar ve sütunlar süzülmüş döner. */
export function useIstemciTablo<T>(a: IstemciTabloAyari<T>) {
  // durum tablo kimliğine bağlı: aynı yerde başka tablo çizilince (sekme değişimi) filtre taşınmaz
  const [durum, setDurum] = useState<{ tablo: string; filtreler: TabloFiltresi[] }>({ tablo: a.tablo, filtreler: [] })
  const filtreler = durum.tablo === a.tablo ? durum.filtreler : []
  const setFiltreler = (f: TabloFiltresi[]) => setDurum({ tablo: a.tablo, filtreler: f })
  // Tur 63-A: sütun seçimi/sırası sayfadan çıkınca kaybolmaz — kişisel tercih (tablo kimliğine bağlı, bu tarayıcıda)
  const { sira: secim, setSira: setSecim } = useSutunSirasi(a.tablo)
  const ref = a.refTarih ?? bugunIso()
  const { katalog, erisim } = kolonKatalogu(a)
  const oku = okuyucu(erisim)
  const { kosullar } = tfKosullari(katalog, filtreler, ref)
  const gecerli = new Set(a.columns.map((c) => c.key))
  const ilk = a.columns[0]?.key
  const sutunlar = secim
    ? [...(ilk ? [ilk] : []), ...secim.filter((k) => k !== ilk && gecerli.has(k))]
    : a.columns.map((c) => c.key)
  const byKey = new Map(a.columns.map((c) => [c.key, c]))
  const columns = sutunlar.map((k) => byKey.get(k)).filter((c): c is Column<T> => !!c)
  const arama = a.arama?.trim() ?? ''
  const tfRows = kosullar.length ? tfSuz(a.rows, kosullar, oku) : [...a.rows]
  // Tur 64-A: arama görünen sütunlarda (tablo filtresiyle VE)
  const aranan = arama ? [...satirlariAra(tfRows, (r) => aramaDegerleri(columns, r), arama)] : tfRows
  // Tur 67-A H4: başlıkla sıralama (yalnız çağıran `siraDegis` kullanırsa; DataTable kendi sıralar) — süzülen + aranan
  // satırların TAMAMINDA (sayfalı listede önce kalan sayfalar istenir, filtre deseni). Sayı sayısal, metin tr-TR harf sırası.
  const [siraDurumu, setSiraDurumu] = useState<{ tablo: string; sira: SortState }>({ tablo: a.tablo, sira: null })
  const sira0 = siraDurumu.tablo === a.tablo ? siraDurumu.sira : null
  const siraKolon = sira0 ? a.columns.find((c) => c.key === sira0.key && !!c.sortValue) : undefined
  const sira = siraKolon ? sira0 : null
  const rows = sira && siraKolon ? sortRows(aranan, siraKolon, sira.dir) : aranan
  // ilk tık azalan, ikinci artan (karar 2026-10-20); başka sütun → yine azalandan başlar
  const siraDegis = (key: string) =>
    setSiraDurumu({ tablo: a.tablo, sira: sira && sira.key === key ? { key, dir: sira.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: 'desc' } })
  // Sayfalı liste (Z1): filtre / değer listesi listenin TAMAMINDA — önce kalan sayfalar (useIstemciTabloFiltresi deseni)
  const tamYuklu = a.tamYuklu ?? true
  const aktif = filtreler.length > 0 || !!arama || !!sira
  const bekliyor = aktif && !tamYuklu && !!a.tumunuYukle
  const canli = useRef({ rows: a.rows, katalog, oku, erisim, tamYuklu, tumunuYukle: a.tumunuYukle })
  const bekleyen = useRef<(() => void)[]>([])
  useLayoutEffect(() => {
    canli.current = { rows: a.rows, katalog, oku, erisim, tamYuklu, tumunuYukle: a.tumunuYukle }
    if (tamYuklu && bekleyen.current.length) {
      const b = bekleyen.current
      bekleyen.current = []
      b.forEach((f) => f())
    }
  })
  useEffect(() => {
    if (aktif && !tamYuklu) canli.current.tumunuYukle?.()
  }, [aktif, tamYuklu])
  const eksikKural =
    !tamYuklu && !a.tumunuYukle && a.toplamSatir != null && a.toplamSatir > a.rows.length
      ? `; süzme yalnız gelen ${fmtInt(a.rows.length)} satırda (listenin tamamı ${fmtInt(a.toplamSatir)})`
      : ''
  const suz = (tf: readonly string[]) => tfSuz(a.rows, tfKosullari(katalog, tfListesi(tf), ref).kosullar, oku)
  const ozet: TabloOzeti = {
    satir: bekliyor ? null : rows.length,
    toplamSatir: a.toplamSatir ?? a.rows.length,
    toplamTry: null,
    kural: `satır = tablo filtresi${arama ? ` ve arama (“${arama}”, görünen sütunlarda)` : ''} uygulanmış (yalnız bu tablo, ekrandaki veriden); toplam satır = tablonun tümü${eksikKural}`,
    n: null,
    // Tur 63-A (KAPI): toplanacak sütunu olmayan tabloda toplam parçası HİÇ yazılmaz ("toplam veri yok" veri eksik sanılır)
    toplamMetni: a.toplamMetni ? (a.toplamMetni(rows) ?? null) : '',
  }
  const denetim: TabloFiltreDenetimi = {
    katalog,
    filtreler,
    onFiltreler: setFiltreler,
    sutunlar,
    onSutunlar: (next) => setSecim(next.length === a.columns.length && next.every((k, i) => k === a.columns[i]?.key) ? null : next),
    degerYukle: async (anahtar, ara, digerTf, signal) => {
      if (!canli.current.tamYuklu && canli.current.tumunuYukle) {
        canli.current.tumunuYukle()
        await new Promise<void>((res, rej) => {
          bekleyen.current.push(res)
          signal.addEventListener('abort', () => rej(new DOMException('iptal', 'AbortError')), { once: true })
        })
      }
      const c = canli.current
      const s = c.erisim.get(anahtar)
      if (!s) return null
      const satirlar = tfSuz(c.rows, tfKosullari(c.katalog, tfListesi(digerTf), ref).kosullar, c.oku)
      return tfDegerListesi(s, satirlar.map((r) => [s.deger(r), s.kurYok ? Boolean(s.kurYok(r)) : undefined] as const), ara || undefined, s.etiketler)
    },
    ozetBekliyor: bekliyor,
    ozet,
    hazirSetler: [{ ad: 'Tümü', tumu: true }],
    birakilincaSay: (tf) => Promise.resolve(suz(tf).length),
  }
  return { denetim, rows, columns, secimVar: secim !== null, filtreli: kosullar.length > 0 || !!arama, filtreler, bekliyor, sirala: denetim.onSutunlar, sira, siraDegis }
}

/** Tur 67-A H2/H4: sunucu indirmesinin (Excel) ekranla aynı satırları vermesi için tablo araması + sıralama eki.
 * `ara`: uygulanan arama · `ara_sutun`: aramanın baktığı görünen sütunlar · `sirala`: `<anahtar>:<asc|desc>`. */
export interface TabloIndirmeEki {
  ara?: string
  ara_sutun?: string[]
  sirala?: string
  /** Tur 78-X: sütun seçicide kaldırılan varsa görünen sütunlar `a,b,c`; Excel de o sütunlarla iner */
  sutunlar?: string
}

/** Ekin adres parametreleri (boş alanlar yazılmaz) */
export function indirmeEkiSorgusu(e: TabloIndirmeEki | null | undefined): TabloIndirmeEki {
  if (!e) return {}
  return {
    ...(e.ara ? { ara: e.ara, ...(e.ara_sutun?.length ? { ara_sutun: e.ara_sutun } : {}) } : {}),
    ...(e.sirala ? { sirala: e.sirala } : {}),
    ...(e.sutunlar ? { sutunlar: e.sutunlar } : {}),
  }
}

function ayniSatirlar<T>(a: readonly T[] | null, b: readonly T[] | null, kimlik?: (r: T) => unknown): boolean {
  if (a === b) return true
  if (!a || !b || a.length !== b.length) return false
  return a.every((x, i) => x === b[i] || (!!kimlik && kimlik(x) === kimlik(b[i] as T)))
}

/** Satır anahtarlarının süzülmüş alt kümesi (Excel'e gider) — filtre yoksa null (tüm tablo). */
export function suzulmusAnahtarlar<T>(t: { filtreli: boolean; rows: readonly T[] }, anahtar: (r: T) => string): string[] | null {
  return t.filtreli ? t.rows.map(anahtar) : null
}

/**
 * Sayfa içi tek tablo için hazır sarmal: filtre şeridi + başlık hunisi + sütun seçici; `children` süzülmüş satır ve
 * görünen sütunlarla tabloyu çizer. `onSuz`: süzülmüş satırlar değişince (Excel satır kümesi için) bildirilir.
 */
export function IstemciFiltreliTablo<T>({
  children,
  gorunum,
  grafik,
  notlar,
  onSuz,
  onTf,
  onIndirmeEki,
  onSira,
  satirKimligi,
  telefonSiralama,
  ...a
}: IstemciTabloAyari<T> & {
  children: (
    h: { basEki: (key: string) => ReactNode; basSinifi: (key: string) => string | undefined },
    t: { rows: T[]; columns: Column<T>[]; secimVar: boolean; filtreli: boolean; sirala: (sira: string[]) => void; sira: SortState; siraDegis: (key: string) => void },
  ) => ReactNode
  gorunum?: ReactNode
  /** Mesaj 37 çatı: Grafik düğmesi (sağda, Filtre ekle'den sonra) */
  grafik?: ReactNode
  /** Mesaj 37 çatı: not çipleri (solda); süzülmüş satır/görünen sütunlara bağlıysa işlev */
  notlar?: ReactNode | ((t: { rows: T[]; columns: Column<T>[]; secimVar: boolean; filtreli: boolean }) => ReactNode)
  onSuz?: (rows: T[] | null, etiketler: string[]) => void
  /** filtre değişince `tf` metinleri (sunucu indirmesi aynı kuralla süzsün; filtre yoksa boş) */
  onTf?: (tf: string[]) => void
  /** Tur 67-A: arama / sıralama değişince sunucu indirmesinin eki (Excel ekrandaki satırları aynı sırayla versin) */
  onIndirmeEki?: (ek: TabloIndirmeEki) => void
  /** Tur 67-A H4: kullanıcı başlıkla sıralamayı değiştirdi (çağıran 1. sayfaya döner) */
  onSira?: (sira: SortState) => void
  /** satır kimliği (tablonun `rowKey`'i): çağıran satır nesnelerini her çizimde yeniden kursa da aynı kimlikler yeniden
   * bildirilmez (bildirim → çağıranın durumu → yeni nesneler döngüsü olmaz) */
  satirKimligi?: (r: T) => unknown
  /** Tur 69-A: çağıran başlıkla `siraDegis` ile sıralıyor (ör. rapor tablosu) — telefonda başlık yok, çatıda "Sırala"
   *  menüsü aynı `siraDegis`i sürer (Excel eki ve 1. sayfaya dönüş masaüstüyle aynı yoldan). DataTable çizen sarmallar
   *  vermez: DataTable kendi sıralamasını çatıya bildirir. */
  telefonSiralama?: boolean
}) {
  // Tur 64-A: tablo araması — URL'de tabloya özel anahtar (sayfada birden çok tablo olabilir), görünen sütunlarda
  const arama = useTabloArama(`ara-${a.tablo}`)
  const t = useIstemciTablo({ ...a, arama: a.aramaYok ? undefined : arama.deger })
  // son bildirim: filtre imzası + süzülmüş satırların kendisi (öğe öğe kimlik). İlk çizimde `null` → her zaman bildirilir
  // (yeniden bağlanan tablo önceki tablonun anahtarlarını Excel'de bırakmaz); veri değişip sayılar aynı kalsa da yeni
  // satır nesneleri yeniden bildirilir. Aynı nesneler yeni dizide gelirse (çağıran her çizimde süzüyorsa) bildirim yok.
  const sonBildirim = useRef<{ imza: string; rows: readonly T[] | null } | null>(null)
  const onSuzRef = useRef(onSuz)
  const onTfRef = useRef(onTf)
  const onEkRef = useRef(onIndirmeEki)
  useLayoutEffect(() => {
    onSuzRef.current = onSuz
    onTfRef.current = onTf
    onEkRef.current = onIndirmeEki
  })
  // Tur 67-A H2: arama (görünen sütunlarda) ve sıralama sunucu indirmesine — yalnız değişince bildirilir
  const aramaDegeri = a.aramaYok ? '' : arama.deger.trim()
  const ek: TabloIndirmeEki = {
    ...(aramaDegeri ? { ara: aramaDegeri, ara_sutun: t.columns.map((c) => c.key) } : {}),
    ...(t.sira ? { sirala: `${t.sira.key}:${t.sira.dir}` } : {}),
    ...(t.columns.length > 0 && t.columns.length < t.denetim.katalog.sutunlar.length ? { sutunlar: t.columns.map((c) => c.key).join(',') } : {}),
  }
  const ekImza = JSON.stringify(ek)
  const sonEk = useRef<string | null>(null)
  useEffect(() => {
    if (sonEk.current === ekImza) return
    sonEk.current = ekImza
    onEkRef.current?.(JSON.parse(ekImza) as TabloIndirmeEki)
  }, [ekImza])
  const siraDegis = (key: string) => {
    t.siraDegis(key)
    onSira?.(t.sira && t.sira.key === key ? { key, dir: t.sira.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: 'desc' })
  }
  const imza = t.filtreli ? `${t.bekliyor ? 'b' : ''}:${JSON.stringify(t.filtreler.map(formatTf))}:${a.aramaYok ? '' : arama.deger}` : ''
  const bildirilen = t.filtreli ? t.rows : null
  useEffect(() => {
    const son = sonBildirim.current
    if (son && son.imza === imza && ayniSatirlar(son.rows, bildirilen, satirKimligi)) return
    sonBildirim.current = { imza, rows: bildirilen }
    const kat = new Map(t.denetim.katalog.sutunlar.map((s) => [s.anahtar, s]))
    const etiketler = t.filtreler.map((f) => filtreEtiketi(f, kat.get(f.anahtar), GORELI_ETIKET))
    onSuzRef.current?.(bildirilen, !a.aramaYok && arama.deger ? [...etiketler, `ara: ${arama.deger}`] : etiketler)
    // `tf` yalnız filtreye bağlı: satırlar değişti diye yeniden bildirilmez (çağıran tf ile yeniden istek atıyorsa
    // her yanıt yeni satır nesnesi → yeni tf dizisi → yeni istek döngüsü olmaz)
    if (!son || son.imza !== imza) onTfRef.current?.(t.filtreli ? t.filtreler.map(formatTf) : [])
  })
  // tablo kaldırılınca (sekme / koşullu çizim) Excel tüm tabloya döner — eski anahtarlar ve etiketler kalmaz
  useEffect(
    () => () => {
      sonBildirim.current = null
      onSuzRef.current?.(null, [])
      onTfRef.current?.([])
      onEkRef.current?.({})
    },
    [],
  )
  const siralama: TelefonSiralama | null = telefonSiralama
    ? {
        secenekler: t.columns.filter((c) => !!c.sortValue && !!c.header).map((c) => ({ key: c.key, ad: c.header })),
        sira: t.sira,
        sec: siraDegis,
        yon: () => {
          if (t.sira) siraDegis(t.sira.key)
        },
      }
    : null
  const tablo = (
    <FiltreliTablo {...t.denetim} siralama={siralama} gorunum={gorunum} grafik={grafik} notlar={typeof notlar === 'function' ? notlar({ rows: t.rows, columns: t.columns, secimVar: t.secimVar, filtreli: t.filtreli }) : notlar}>
      {(h) => children(h, { rows: t.rows, columns: t.columns, secimVar: t.secimVar, filtreli: t.filtreli, sirala: t.sirala, sira: t.sira, siraDegis })}
    </FiltreliTablo>
  )
  if (a.aramaYok || (a.rows.length <= ARAMA_ESIGI && !arama.deger && !arama.taslak)) return tablo
  return (
    <TabloArama arama={arama} bos={!!arama.deger && t.rows.length === 0 && !t.bekliyor} testId={`tablo-ara-${a.tablo}`}>
      {tablo}
    </TabloArama>
  )
}

/**
 * DataTable + istemci tablo filtresi (tek satırlık geçiş: `<DataTable …>` → `<FiltreliDataTable tablo="…" …>`).
 * Filtre sonucu boşsa tablonun kendi "gerçek sıfır" metni yerine "bu filtrelerle satır yok" yazılır (sıfır yalan söylemez).
 */
export function FiltreliDataTable<T>({
  tablo,
  turler,
  degerler,
  kurYok,
  refTarih,
  toplamMetni,
  onSuz,
  onTf,
  gorunum,
  tamYuklu,
  tumunuYukle,
  toplamSatir,
  filtrelenmez,
  ...tp
}: Parameters<typeof DataTable<T>>[0] &
  Omit<IstemciTabloAyari<T>, 'rows' | 'columns'> & {
    onSuz?: (rows: T[] | null, etiketler: string[]) => void
    onTf?: (tf: string[]) => void
    gorunum?: ReactNode
  }) {
  // Tur 63-A: listelerle aynı — genişlik tutamağı (kişisel tercih, tablo kimliğine bağlı) ve başlıktan sürükle-taşı
  const g = useSutunGenislik(`tablo:${tablo}`)
  return (
    <IstemciFiltreliTablo
      tablo={tablo}
      rows={tp.rows}
      columns={tp.columns}
      turler={turler}
      degerler={degerler}
      kurYok={kurYok}
      refTarih={refTarih}
      toplamMetni={toplamMetni}
      onSuz={onSuz}
      onTf={onTf}
      gorunum={gorunum}
      filtrelenmez={filtrelenmez}
      tamYuklu={tamYuklu}
      tumunuYukle={tumunuYukle}
      toplamSatir={toplamSatir}
      satirKimligi={tp.rowKey}
    >
      {(h, t) => (
        <DataTable
          {...tp}
          rows={t.rows}
          columns={t.columns}
          elleGenislik={tp.onResize ? tp.elleGenislik : g.genislikler}
          onResize={tp.onResize ?? g.onResize}
          onSiraDegis={tp.onSiraDegis ?? t.sirala}
          headerExtra={h.basEki}
          headerClass={h.basSinifi}
          empty={t.filtreli ? <NoData>bu filtrelerle satır yok</NoData> : tp.empty}
        />
      )}
    </IstemciFiltreliTablo>
  )
}

// ── Gruplu tablo (Mesaj 30 yayma, G2 eksikleri — Z1; Tur 61-A2: FiltreliMiniTablo / FiltreliPTablo / FiltreliElleTablo kalktı) ─────────────────────────────────────────────────────
// Elle çizilen tablo (GroupTable) aynı istemci kuralıyla: sütun tanımı Column<T> (+ tür), başlık hunisi
// başlık hücresinde, "Bu tablo" şeridi ve sütun seçici tablonun üstünde. Küçük tabloda kompakt (karar 11).

type ElleTabloAyari<T> = IstemciTabloAyari<T> & {
  /** tablonun erişilebilir adı */
  label: string
  rowKey: (r: T) => string
  onSuz?: (rows: T[] | null, etiketler: string[]) => void
  onTf?: (tf: string[]) => void
  gorunum?: ReactNode
}

/**
 * GroupTable (rapor / baskı tablosu) + istemci tablo filtresi: düz satır listesi tek blokta. `foot` görünen sütunlarla
 * çağrılır; tümün toplamı süzülmüş satırların toplamı gibi gösterilmesin diye çağıran `filtreli`de gizler.
 */
export function FiltreliGrupTablo<T>({
  label,
  rowKey,
  foot,
  caption,
  printChunk,
  keep,
  kucuk,
  satir,
  ...a
}: ElleTabloAyari<T> & {
  foot?: (filtreli: boolean, rows: readonly T[], columns: readonly Column<T>[]) => { cells: ReactNode[]; note?: ReactNode } | undefined
  caption?: ReactNode[]
  printChunk?: number
  /** baskıda bölünmeyen sütun (anahtar) */
  keep?: (key: string) => boolean
  /** küçük tablo (kompakt şerit) */
  kucuk?: boolean
  /** satırın grup / yalnız-ekran işareti (GroupTableRow alanları) */
  satir?: (r: T) => Pick<GroupTableRow, 'group' | 'only'>
}) {
  const tablo = (
    <IstemciFiltreliTablo {...a} satirKimligi={rowKey}>
      {(h, t) => (
        <>
          <GroupTable
            label={label}
            head={t.columns.map((c) => c.header)}
            turler={t.columns.map((c) => c.tur)}
            keep={keep ? t.columns.map((c) => keep(c.key)) : undefined}
            caption={caption}
            printChunk={printChunk}
            basEki={(i) => h.basEki(t.columns[i]?.key ?? '')}
            basSinifi={(i) => h.basSinifi(t.columns[i]?.key ?? '')}
            blocks={[{ key: 'tum', rows: t.rows.map((r) => ({ key: rowKey(r), cells: t.columns.map((c) => c.cell(r)), ...satir?.(r) })) }]}
            foot={foot?.(t.filtreli, t.rows, t.columns)}
          />
          {t.filtreli && t.rows.length === 0 && <NoData>bu filtrelerle satır yok</NoData>}
        </>
      )}
    </IstemciFiltreliTablo>
  )
  return kucuk ? <div className="dui-tf-kucuk">{tablo}</div> : tablo
}
