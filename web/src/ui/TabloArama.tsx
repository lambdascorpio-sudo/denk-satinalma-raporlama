import { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type Ref } from 'react'
import { createPortal } from 'react-dom'
import { useInRouterContext, useSearchParams } from 'react-router'
import { Input } from './Controls'
import { Icon } from './Icon'
import { MQ_PHONE, useMedia } from './useMedia'
import { TelefonListeContext } from './Controls'

/** araç satırının sardığı aralığın üstü (m40.css: ≥1024 satır sarmaz) */
const MQ_SATIR_SARAR = '(max-width: 1023px)'

/**
 * Tablo araması (Tur 64-A, karar: "tüm listelerde … ne yazarsa onu filtrelesin"): her listede TEK arama kutusu.
 * - Yazılan metin satırın HERHANGİ bir görünen sütununda geçiyorsa satır kalır; virgül / noktalı virgül ayırır (rakam,rakam
 *   ondalıktır: "1250,5" tek terim), her
 *   terim bir sütunda geçmeli (VE). Katlama sunucuyla AYNI (app/services/arama.py `bitisik`): büyük/küçük, Türkçe
 *   harf (İ/ı) ve noktalama farkı yok — "1.250", "1250", "1250,5" ve "12.03.2026" görünen biçimle eşleşir.
 * - Kalıcılık URL'de (`?ara=…` ya da verilen ad): paylaşılır, yenilenince kalır.
 * - Yapışkan: kutu tablonun hemen üstünde, sayfa kayınca üst çubuğun altına yapışır; tablonun yapışık başlığı kutunun
 *   altına (`--dui-tablo-ust` kutu yüksekliği kadar artar — sabit px yok, ölçülür).
 * Sunucu listeleri değeri sorguya verir (tüm kayıtlarda arar); istemci tabloları `satirlariAra` ile süzer.
 * - Tur 67-B (karar: "arama ile sağdaki filtre, sütun gibi butonlarla aynı sıraya"): sayfanın araç satırı
 *   (`BulguSatiri`) varsa masaüstü/tablette kutu O SATIRA çizilir (sol grup → arama → tablo çatısı → "⋯"); satır kutuyla
 *   birlikte yapışır, tablo başlığı satırın altına iner. Telefonda (<768) 64-A düzeni: kutu tablonun hemen üstünde.
 * - Tur 67-D: satıra çıkmayan kutu (kart içi tablo, sayfanın ikinci tablosu, çekmece) tablonun ÇATISINA çizilir
 *   (sayım · [ARAMA] Görünüm · Filtre ekle · Sütunlar); çatı kutuyla birlikte yapışır. Tek başına arama satırı yok.
 */

/** Arama katlaması — harf/rakam dışı her şey atılır ('PO-0012' = 'po 0012'; 'İSTANBUL' = 'istanbul' = 'ıstanbul'). */
export function aramaBitisik(s: string): string {
  return s
    .toLocaleLowerCase('tr')
    .replace(/ı/g, 'i')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^\p{L}\p{N}]/gu, '')
}

/**
 * Terim ayırıcı (sunucu `arama._AYRAC` ile AYNI desen, Tur 65-A): noktalı virgül her zaman; virgül yalnız iki rakamın
 * arasında DEĞİLSE — "1250,5" tek terim (Türkçe ondalık), "elma, armut" iki terim.
 */
export const ARAMA_AYRACI = /;|(?<!\d),|,(?!\d)/

/** Sorgu → katlanmış terimler (virgül / noktalı virgül ayırır; boş terim yok sayılır). */
export function aramaTerimleri(q: string): string[] {
  return q
    .split(ARAMA_AYRACI)
    .map(aramaBitisik)
    .filter(Boolean)
}

const ISO_TARIH = /^(\d{4})-(\d{2})-(\d{2})(?:[T ]|$)/
const SAYI_TR = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const TAM_TR = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 })

/** Değerin ekranda görünebilen yazımları (sunucu `bicimler` eşi): sayı ham + Türkçe; ISO tarih + gg.aa.yyyy. */
export function degerBicimleri(v: unknown): string[] {
  if (v === null || v === undefined || v === '' || typeof v === 'boolean') return []
  if (typeof v === 'number') {
    if (!Number.isFinite(v)) return []
    const out = [String(v), SAYI_TR.format(v)]
    if (Number.isInteger(v)) out.push(TAM_TR.format(v))
    return out
  }
  const s = String(v)
  const m = ISO_TARIH.exec(s)
  return m ? [s, `${m[3]}.${m[2]}.${m[1]}`] : [s]
}

/** Her terim değerlerden birinde geçiyor mu (terim yoksa her satır uyar). */
export function satirEslesir(terimler: readonly string[], degerler: readonly unknown[]): boolean {
  if (!terimler.length) return true
  const katli = degerler.flatMap(degerBicimleri).map(aramaBitisik).filter(Boolean)
  return terimler.every((t) => katli.some((k) => k.includes(t)))
}

/** İstemci tablosu: aramaya uyan satırlar (sorgu boşsa aynı dizi). */
export function satirlariAra<T>(rows: readonly T[], degerler: (r: T) => readonly unknown[], q: string): readonly T[] {
  const terimler = aramaTerimleri(q)
  return terimler.length ? rows.filter((r) => satirEslesir(terimler, degerler(r))) : rows
}

export interface TabloAramaDurumu {
  /** URL'deki (uygulanan) arama */
  deger: string
  /** kutudaki yazım (gecikmeyle URL'e yazılır) */
  taslak: string
  setTaslak: (v: string) => void
  temizle: () => void
}

/**
 * Arama kutusunun durumu: URL tek kaynak. Yazım `gecikme` ms sonra URL'e yazılır (geçmişe yeni kayıt açmaz);
 * `gecerli` false dönen yazım yazılmaz (ör. sunucu sınırını aşan — liste son geçerli aramayla kalır).
 * `sifirla`: arama değişince URL'den silinecek anahtarlar (ör. sayfa numarası).
 */
export function useTabloArama(param = 'ara', ayar: { gecikme?: number; gecerli?: (q: string) => boolean; sifirla?: readonly string[] } = {}): TabloAramaDurumu {
  const { gecikme = 300, gecerli, sifirla } = ayar
  // yönlendirici dışında (vitrin / birim testi) yerel durum — bağlam bileşen ömrü boyunca değişmez
  const yonlendirici = useInRouterContext()
  const [yerel, setYerel] = useState(() => new URLSearchParams())
  // eslint-disable-next-line react-hooks/rules-of-hooks -- koşul bileşen ömrü boyunca sabit
  const [sp, setSp] = yonlendirici ? useSearchParams() : ([yerel, (f: (p: URLSearchParams) => URLSearchParams, ayar?: { replace?: boolean }) => { void ayar; setYerel(f) }] as const)
  const deger = sp.get(param) ?? ''
  const [taslak, setTaslak] = useState(deger)
  const yazilan = useRef(deger)
  // URL dışarıdan değişince (geri, bağlantı, temizle) kutu eşitlenir
  useEffect(() => {
    if (deger !== yazilan.current) {
      yazilan.current = deger
      setTaslak(deger)
    }
  }, [deger])
  const yaz = useCallback(
    (v: string) => {
      yazilan.current = v
      setSp(
        (prev) => {
          const n = new URLSearchParams(prev)
          if (v) n.set(param, v)
          else n.delete(param)
          for (const k of sifirla ?? []) n.delete(k)
          return n
        },
        { replace: true },
      )
    },
    [param, setSp, sifirla],
  )
  useEffect(() => {
    const v = taslak.trim()
    if (v === deger || (gecerli && !gecerli(taslak))) return
    const t = setTimeout(() => yaz(v), gecikme)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- yalnız yazım tetikler
  }, [taslak])
  const temizle = useCallback(() => {
    setTaslak('')
    yaz('')
  }, [yaz])
  return { deger, taslak, setTaslak, temizle }
}

/**
 * Tur 67-B: araç satırının arama yuvası (`PageFrame` sağlar, `BulguSatiri` öğeyi bildirir). Sayfanın İLK arama kutusu
 * yuvayı üstlenir (sonraki kutular yerinde kalır); kaldırılınca bırakır.
 */
export interface AramaYuvasi {
  el: HTMLElement | null
  set: (el: HTMLElement | null) => void
  sahip: string | null
  sahiplen: (id: string) => void
  birak: (id: string) => void
}
export const AramaYuvasiContext = createContext<AramaYuvasi | null>(null)

/** Sağlayıcı değeri (çerçeve kurar). */
export function useAramaYuvasiDegeri(): AramaYuvasi {
  const [el, set] = useState<HTMLElement | null>(null)
  const [sahip, setSahip] = useState<string | null>(null)
  const sahiplen = useCallback((id: string) => setSahip((s) => s ?? id), [])
  const birak = useCallback((id: string) => setSahip((s) => (s === id ? null : s)), [])
  return useMemo(() => ({ el, set, sahip, sahiplen, birak }), [el, sahip, sahiplen, birak])
}

/**
 * Tur 67-D (karar: "Açık siparişlerde de arama kısmı tek başına"): araç satırına çıkmayan kutu (kart içi tablo, ikinci
 * tablo, çekmece) masaüstü/tablette KENDİ tablosunun çatısına çizilir — `FiltreliTablo` çatısında düğmelerin soluna
 * yuva açar ve öğeyi bu işlevle bildirir. Telefonda (<768) yuva yok: 64-A düzeni.
 */
export const CatiAramaYuvasiContext = createContext<((el: HTMLElement | null) => void) | null>(null)
/** Tur 86: rapor çerçevesinde telefon tablo çatısı tek satır; arama ve araçlar ⋯ panelinde (arama kutusu oraya taşınır). */
export const RaporTabloSikiContext = createContext(false)

/** Etkin arama (tablo çatısı çip olarak gösterir: "ara: 1250 ×"). */
export const TabloAramaContext = createContext<{ deger: string; temizle: () => void } | null>(null)

export function useEtkinArama() {
  return useContext(TabloAramaContext)
}

/**
 * Arama kutusu + altındaki tablo. Kutu yapışkandır; `bos` (arama etkin, sonuç yok) ise "Aramaya uyan kayıt yok" ve
 * temizle — asla sessiz boş tablo. Kutu tablodan bağımsız durur: liste yeniden yüklenirken (iskelet) kutu ve odak kalır.
 */
export function TabloArama({
  arama,
  etiket = 'Tabloda ara',
  yer = 'Ara: no, ad, tutar, tarih…',
  yerKisa = 'Ara: no, ad, tutar',
  bos = false,
  inputRef,
  testId = 'tablo-ara',
  ek,
  children,
}: {
  arama: TabloAramaDurumu
  etiket?: string
  yer?: string
  /** Tur 88-F: telefonda (<768) kesilmeyen kısa yer tutucu; tam ipucu (`yer`) title'da kalır */
  yerKisa?: string
  /** arama etkin ve hiç satır yok */
  bos?: boolean
  inputRef?: Ref<HTMLInputElement>
  testId?: string
  /** kutunun altında tek satır (ör. sınır uyarısı) */
  ek?: ReactNode
  children?: ReactNode
}) {
  const kokRef = useRef<HTMLDivElement>(null)
  const kutuRef = useRef<HTMLDivElement>(null)
  // Tur 67-B: araç satırı yuvası (masaüstü/tablet) — sayfanın ilk kutusu üstlenir; telefonda yuva istenmez (64-A)
  const phone = useMedia(MQ_PHONE)
  const yuva = useContext(AramaYuvasiContext)
  const yuvaId = useId()
  const yuvaIster = !!yuva && !phone
  const yuvaSahip = yuva?.sahip ?? null
  const yuvaSahiplen = yuva?.sahiplen
  const yuvaBirak = yuva?.birak
  useLayoutEffect(() => {
    // çekmece / pencere içindeki kutu sayfanın satırına çıkmaz (kendi gövdesinde kalır)
    const katmanda = !!kokRef.current?.closest('[role="dialog"]')
    if (yuvaIster && !katmanda && yuvaSahip === null) yuvaSahiplen?.(yuvaId)
    else if ((!yuvaIster || katmanda) && yuvaSahip === yuvaId) yuvaBirak?.(yuvaId)
  }, [yuvaIster, yuvaSahip, yuvaSahiplen, yuvaBirak, yuvaId])
  useLayoutEffect(() => (yuvaBirak ? () => yuvaBirak(yuvaId) : undefined), [yuvaBirak, yuvaId])
  // Tur 67-D: araç satırı ≥1024'te sarmaz (arama satırın yuvasında); 768–1023 arasında satır sarar — kutu satırın yuvasında
  // kalırsa çatı alt satıra inip kutuyu tek başına bırakabilir. Orada (ve satıra çıkmayan kutuda: kart içi tablo, ikinci
  // tablo, çekmece) kutu tablonun ÇATISINA, düğmelerin başına çizilir: sarınca düğmelerle birlikte iner.
  const sarar = useMedia(MQ_SATIR_SARAR)
  const [catiEl, setCatiEl] = useState<HTMLElement | null>(null)
  const satirSahibi = yuvaIster && yuvaSahip === yuvaId && !!yuva?.el
  const raporSiki = useContext(RaporTabloSikiContext)
  const catiIster = (!phone || raporSiki) && (!satirSahibi || sarar)
  const catiYeri = catiIster ? catiEl : null
  // çatı yuvası yoksa (tablo çatısız: yükleniyor, hata) satırın yuvası
  const satirYeri = !catiYeri && satirSahibi ? (yuva?.el ?? null) : null
  // Tur 86: telefon liste ekranında sayfanın ilk araması "Filtre · ⋯" ile aynı satırda
  const telefonListe = useContext(TelefonListeContext)
  const listeSahiplen = telefonListe?.sahiplen
  const listeBirak = telefonListe?.birak
  const listeSahip = telefonListe?.aramaSahip ?? null
  useLayoutEffect(() => {
    if (listeSahiplen && listeSahip === null) listeSahiplen('arama', yuvaId)
  }, [listeSahiplen, listeSahip, yuvaId])
  useLayoutEffect(() => (listeBirak ? () => listeBirak('arama', yuvaId) : undefined), [listeBirak, yuvaId])
  const telefonYeri = listeSahip === yuvaId ? (telefonListe?.aramaEl ?? null) : null
  const yerEl = satirYeri ?? catiYeri ?? telefonYeri
  // yapışık katın yüksekliği → --dui-tarama-h (tablo başlığı onun hemen altına yapışır; ölçülür, tahmin edilmez):
  // yerinde kutunun kendisi; araç satırında (satırın yuvası ya da satırdaki çatı) satırın tamamı — satır kutuyla birlikte
  // yapışır; kart/çekmece çatısındaysa çatı
  useLayoutEffect(() => {
    const kok = kokRef.current
    const olcu = yerEl ? (yerEl.closest('.dui-ritim__satir') ?? yerEl.closest('.dui-cati') ?? yerEl) : kutuRef.current
    if (!kok || !olcu) return
    const yaz = () => kok.style.setProperty('--dui-tarama-h', `${Math.round(olcu.getBoundingClientRect().height)}px`)
    yaz()
    if (typeof ResizeObserver !== 'function') return
    const ro = new ResizeObserver(yaz)
    ro.observe(olcu)
    return () => ro.disconnect()
  }, [yerEl])
  const { deger, temizle } = arama
  const kutu = (
    <div className="dui-tarama__kutu" ref={kutuRef} role="search">
      <Input
        icon="search"
        label={etiket}
        placeholder={phone ? yerKisa : yer}
        title={phone ? yer : undefined}
        value={arama.taslak}
        maxLength={500}
        autoComplete="off"
        enterKeyHint="search"
        onChange={(e) => arama.setTaslak(e.currentTarget.value)}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && arama.taslak) {
            e.stopPropagation()
            temizle()
          }
        }}
        data-testid={testId}
        inputRef={inputRef}
      />
      {arama.taslak && (
        <button type="button" className="dui-btn dui-btn--ghost dui-tarama__temizle" aria-label="Aramayı temizle" title="Aramayı temizle" onClick={temizle}>
          <Icon name="x" />
        </button>
      )}
    </div>
  )
  return (
    <TabloAramaContext.Provider value={deger ? { deger, temizle } : null}>
      <div className="dui-tarama" ref={kokRef} data-arama={deger ? (bos ? 'bos' : 'etkin') : undefined} data-yer={satirYeri ? 'satir' : catiYeri ? 'cati' : undefined}>
        {yerEl ? createPortal(kutu, yerEl) : kutu}
        <CatiAramaYuvasiContext.Provider value={catiIster ? setCatiEl : null}>
        <div className="dui-tarama__icerik">
          {ek}
          {bos && deger && (
            <p className="dui-tarama__bos" role="status" data-testid="arama-bos">
              <Icon name="search" />
              <span>
                Aramaya uyan kayıt yok: “{deger}”
              </span>
              <button type="button" className="dui-btn dui-btn--default" onClick={temizle}>
                Aramayı temizle
              </button>
            </p>
          )}
          {children}
        </div>
        </CatiAramaYuvasiContext.Provider>
      </div>
    </TabloAramaContext.Provider>
  )
}
