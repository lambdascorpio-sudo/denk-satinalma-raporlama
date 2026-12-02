/**
 * Mesaj 40 (Tur 52 P0) — tek sayfa çerçevesi (kural A). Üç yoğunluk: liste · pano · belge; Ayarlar tek istisna: iki bölme.
 * Yuva sırası HİÇ değişmez: yol · başlık + amaç · eylem çubuğu (sağ) · sekmeler · genel süzgeç · içerik.
 * Boş yuva yer kaplamaz (sarmalayıcısı da çizilmez). Başlıktan başka bir şey taşımayan baş satırı çizilmez — h1
 * doğrudan kökün çocuğudur (gezinmede ad görünüyorsa kabuk onu görsel olarak gizler, erişilebilir kalır).
 * Baş satırı (yol + başlık + eylemler) belge yoğunluğunda sayfaya yapışır; yüksekliği ölçülür ve tablo başlığının
 * yapışma payına eklenir (`--dui-pageframe-bas-h`) — tablo başı çubuğun altına yapışır. Sabit px yok.
 * Bileşen iş alanı bilmez: başlık, amaç ve eylemler çağırandan gelir.
 */
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { AracYuvasiContext, CatiYuvasiContext, useAracYuvasi } from './TabloFiltre'
import { Button, TelefonListeContext, useDengesizSatir, type TelefonListeDegeri, type TelefonSegment } from './Controls'
import { TekSatirMetin } from './Bilgi'
import { fmtInt } from './format'
import { Icon } from './Icon'
import { MQ_PHONE, useMedia } from './useMedia'
import { TelefonFiltreSayfasi } from './TabloFiltre'
import { MoreMenu, type MoreMenuItem } from './ViewMenu'
import { EylemMenusuContext, useEylemMenusuToplayici } from './ActionBar'
import { AramaYuvasiContext, useAramaYuvasiDegeri } from './TabloArama'
import { BulguIpucuContext } from './FindingRow'

export type PageDensity = 'liste' | 'pano' | 'belge'

export interface PageFrameProps {
  /** liste (tablo sayfası) · pano (kartlar) · belge (rapor, içeri aktarma) */
  density?: PageDensity
  /** iki bölme (Ayarlar istisnası): içerik iki sütunlu ızgarada */
  twoPane?: boolean
  /** yol izi */
  yol?: ReactNode
  /** sayfa adı (h1) */
  baslik?: ReactNode
  baslikId?: string
  /** h1 sınıfı (varsayılan `dui-pageframe__baslik`; adaptörler eski sınıfı korur) */
  baslikSinifi?: string
  baslikIpucu?: string
  /** tek cümlelik amaç (başlığın altında) */
  amac?: ReactNode
  /** eylem çubuğu (sağ) — `ActionBar` */
  eylemler?: ReactNode
  /** hazır baş satırı (adaptörler: yol/başlık/amaç/eylemler yerine tek parça). Verilirse onlar yok sayılır. */
  bas?: ReactNode
  /** sekmeler — `Tabs` */
  sekmeler?: ReactNode
  /** genel süzgeç / parametreler */
  suzgec?: ReactNode
  children?: ReactNode
  /** kök öğe (çerçeve başka bir sayfanın içinde kuruluyorsa `div`) */
  as?: 'section' | 'div'
  className?: string
  /** yuva sarmalayıcılarına ek sınıf (adaptörler eski sınıfları korur) */
  sinif?: { bas?: string; sekmeler?: string; suzgec?: string }
  /** baş satırı yüksekliğinin yazıldığı CSS değişkeni (varsayılan `--dui-pageframe-bas-h`) */
  basOlcuDegiskeni?: string
  /** baş satırı yüksekliği ölçülsün mü (varsayılan: belge yoğunluğunda) */
  olc?: boolean
  /**
   * Kabuk bağı (Tur 52a-D): sayfa kabuğun araç yuvasını (`AracYuvasiContext`: sayfanın ilk tablosu sayfa görünümlerini
   * toplar) ve "⋯" menüsünü (`SayfaEylemleri`: kabuğun Görünümler / Bağlantıyı kopyala öğeleri, eylem çubuğunun
   * sağında) çerçeveden alır — sayfa elle sarmaz. Varsayılan: liste yoğunluğunda açık.
   */
  kabuk?: boolean
  /** kabuk açıkken sayfaya özgü "⋯" öğeleri (kabuğun öğeleriyle tek menüde) */
  dahaFazla?: MoreMenuItem[]
  testId?: string
  /** Tur 60: başlığı çerçeve dışında çizilen sayfa (ör. karar başlığının h1'i) — bölümün adı bu kimlikten (`aria-labelledby`) */
  etiketId?: string
  /** Tur 86: liste sayfası olmayan ekranın tablosu da telefonda tek şerit (arama · Filtre · ⋯); sekmeler sayfada kalır, tablosuz bölümde şerit çizilmez */
  telefonSerit?: boolean
  /** Tur 86-h: telefon şeridinin solu (ekran seçici ya da özet sayısı); Filtre + ⋯ ile aynı satır, tablosuz bölümde tek başına */
  telefonSeritSol?: ReactNode
  /** Tur 88-F: telefonda eylemler (⋯) kabuğun üst çubuğuna (Süzgeç'in yanına) çizilir; cevap cümlesi tam genişlik kalır */
  telefonUstEylem?: boolean
}

/** Tur 88-F: telefonda üst çubuğun sayfa eylem yuvası (kabuk sağlar; `telefonUstEylem` isteyen çerçeve oraya çizer). */
export const TelefonUstUcContext = createContext<HTMLElement | null>(null)

export function PageFrame({
  density = 'liste',
  twoPane,
  yol,
  baslik,
  baslikId = 'sayfa-baslik',
  baslikSinifi,
  baslikIpucu,
  amac,
  eylemler: eylemlerProp,
  bas,
  sekmeler,
  suzgec,
  children,
  as = 'section',
  className,
  sinif,
  basOlcuDegiskeni = '--dui-pageframe-bas-h',
  olc,
  kabuk,
  dahaFazla,
  testId,
  etiketId,
  telefonSerit = false,
  telefonSeritSol,
  telefonUstEylem = false,
}: PageFrameProps) {
  const ref = useRef<HTMLDivElement>(null)
  const telefon = useMedia(MQ_PHONE)
  const telefonListe = telefon && !twoPane && (telefonSerit || (density === 'liste' && /\bdui-listpage\b/.test(className ?? '')))
  const liste = useTelefonListeDegeri()
  // Tur 86: `telefonSerit` ekranında tablo yoksa (ayar formu, boş bölüm) şerit ve ⋯ taşıması yok
  // Tur 88-A: tablosuz bölümde hızlı süzgeç (Segmented) varsa da Filtre şeritte durur
  const seritGorunur = telefonListe && (!telefonSerit || liste.deger.tabloSahip !== null || liste.deger.aramaSahip !== null || liste.deger.segmentler.length > 0)
  const yuva = useAracYuvasi()
  const kabukBagi = kabuk ?? density === 'liste'
  const eylemler = kabukBagi && (eylemlerProp || dahaFazla) ? <SayfaEylemleri dahaFazla={dahaFazla}>{eylemlerProp}</SayfaEylemleri> : eylemlerProp
  // Tur 54 (karar: "kocaman başlık, altına yazı… bu kadar uzatma"): liste ve pano yoğunluğunda başlık ve amaç GÖRSEL
  // olarak çizilmez (h1 + amaç erişilebilir kalır; sayfa adı üst gezinmede). Eylemler kendi satırını açmaz: süzgeç
  // satırının → sekme satırının → dış uç yuvasının (Analizler alt sekmeleri) → cevap cümlesinin sağ ucuna girer.
  const sikisik = density !== 'belge' && !twoPane
  const disUc = useContext(SayfaUcuContext)
  const [cevapUcu, setCevapUcu] = useState<HTMLElement | null>(null)
  // Tur 56 (karar: "her şey tablonun üstündeki TEK araç satırında"): bulgu satırı varsa süzgeç (segment + arama) onun
  // SOLUNA, eylemler (⋯) onun SAĞ UCUNA girer — ayrı süzgeç / eylem satırı açılmaz. Düz metin yol izi (ör. "Kayıtlar")
  // sıkışık düzende yalnız etikettir: görünür satır açmaz (erişilebilir kalır); bağlantı olan yol izi kalır.
  const [aracBas, setAracBas] = useState<HTMLElement | null>(null)
  const [aracSon, setAracSon] = useState<HTMLElement | null>(null)
  const aracSatiri = useMemo<AracSatiri | null>(() => (sikisik ? { setBas: setAracBas, setSon: setAracSon } : null), [sikisik])
  const etiketYol = sikisik && (typeof yol === 'string' || typeof yol === 'number')
  const gorunurYol = etiketYol ? null : yol
  const suzgecSatirda = sikisik && !!suzgec && !!aracBas
  const [catiEl, setCatiEl] = useState<HTMLElement | null>(null)
  const catiYuvasi = useMemo(() => ({ el: catiEl, set: setCatiEl }), [catiEl])
  // Tur 67-B: araç satırının arama yuvası (sayfanın ilk tablo araması masaüstü/tablette oraya çizilir)
  const aramaYuvasi = useAramaYuvasiDegeri()
  const basSatiri = bas !== undefined && bas !== null && bas !== false
  const ustUc = useContext(TelefonUstUcContext)
  const eylemYeri: 'bas' | 'satir' | 'suzgec' | 'sekmeler' | 'uc' | 'telefon' | 'ust' =
    telefon && telefonUstEylem && ustUc
      ? 'ust'
      : seritGorunur && !aracSon
      ? 'telefon'
      : basSatiri || !sikisik || gorunurYol
      ? 'bas'
      : aracSon
        ? 'satir'
        : suzgec && !suzgecSatirda
          ? 'suzgec'
          : sekmeler
            ? 'sekmeler'
            : disUc || cevapUcu
              ? 'uc'
              : 'bas'
  const [h, setH] = useState(0)
  const olcer = olc ?? density === 'belge'
  const stdSatir = !basSatiri && (sikisik ? !!gorunurYol || (!!eylemler && eylemYeri === 'bas') : !!(yol || amac || eylemler))
  useLayoutEffect(() => {
    const el = ref.current
    if (!olcer || !el) return
    const yaz = () => setH(Math.round(el.getBoundingClientRect().height))
    yaz()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(yaz)
    ro.observe(el)
    return () => ro.disconnect()
  }, [olcer, basSatiri, stdSatir])
  const amacId = `${baslikId}-amac`
  const h1Sinifi = baslikSinifi ?? 'dui-pageframe__baslik'
  const h1 = baslik ? (
    <h1 id={baslikId} className={sikisik && !h1Sinifi.split(' ').includes('dui-sr') ? `${h1Sinifi} dui-sr` : h1Sinifi} title={baslikIpucu}>
      {baslik}
    </h1>
  ) : null
  const gizliYol = etiketYol && yol ? <span className="dui-pageframe__yol dui-sr">{yol}</span> : null
  const gizliAmac = sikisik && amac ? (
    <p id={amacId} className="dui-pageframe__amac dui-sr">
      {amac}
    </p>
  ) : null
  const eylemKutusu = eylemler ? <div className="dui-pageframe__eylemler">{eylemler}</div> : null
  const Kok = as
  const stil = olcer ? ({ [basOlcuDegiskeni]: `${h}px` } as CSSProperties) : undefined
  const cerceve = (
    <Kok
      className={['dui-pageframe', `dui-pageframe--${density}`, twoPane ? 'dui-pageframe--iki' : '', className].filter(Boolean).join(' ')}
      aria-labelledby={as === 'section' ? (baslik ? baslikId : etiketId) : undefined}
      aria-describedby={gizliAmac ? amacId : undefined}
      data-density={density}
      data-testid={testId}
      style={stil}
    >
      {basSatiri ? (
        <div ref={ref} className={['dui-pageframe__bas', sinif?.bas].filter(Boolean).join(' ')} data-yuva="cubuk">
          {bas}
        </div>
      ) : stdSatir ? (
        <div ref={ref} className={['dui-pageframe__bas', 'dui-pageframe__bas--std', sinif?.bas].filter(Boolean).join(' ')} data-yuva="cubuk">
          <div className="dui-pageframe__ad">
            {gorunurYol && <span className="dui-pageframe__yol">{gorunurYol}</span>}
            {gizliYol}
            {h1}
            {amac && !sikisik && (
              <TekSatirMetin as="p" className="dui-pageframe__amac" baslik="Sayfanın amacı">
                {amac}
              </TekSatirMetin>
            )}
            {gizliAmac}
          </div>
          {eylemYeri === 'bas' && eylemKutusu}
        </div>
      ) : (
        <>
          {gizliYol}
          {h1}
        </>
      )}
      {!stdSatir && gizliAmac}
      {telefonListe && <TelefonListeSeridi d={liste.deger} n={liste.etkinSayi} gorunur={seritGorunur} sol={telefonSeritSol} />}
      {sekmeler &&
        (telefonListe && !telefonSerit && liste.deger.aracEl ? (
          createPortal(
            <div className={['dui-pageframe__sekmeler', sinif?.sekmeler].filter(Boolean).join(' ')} data-yuva="sekmeler">
              {sekmeler}
            </div>,
            liste.deger.aracEl,
          )
        ) : (
          <div className={['dui-pageframe__sekmeler', sinif?.sekmeler].filter(Boolean).join(' ')} data-yuva="sekmeler">
            {sekmeler}
            {eylemYeri === 'sekmeler' && eylemKutusu}
          </div>
        ))}
      {suzgec && !suzgecSatirda && (
        <div className={['dui-pageframe__suzgec', sinif?.suzgec].filter(Boolean).join(' ')} data-yuva="suzgec">
          {suzgec}
          {eylemYeri === 'suzgec' && eylemKutusu}
        </div>
      )}
      {suzgecSatirda &&
        aracBas &&
        createPortal(
          <div className={['dui-pageframe__suzgec', 'dui-pageframe__suzgec--satir', sinif?.suzgec].filter(Boolean).join(' ')} data-yuva="suzgec">
            {suzgec}
          </div>,
          aracBas,
        )}
      {eylemYeri === 'satir' && eylemKutusu && aracSon && createPortal(eylemKutusu, aracSon)}
      {eylemYeri === 'uc' && eylemKutusu && createPortal(eylemKutusu, (disUc ?? cevapUcu) as HTMLElement)}
      {eylemYeri === 'telefon' && eylemKutusu && liste.deger.aracEl && createPortal(eylemKutusu, liste.deger.aracEl)}
      {eylemYeri === 'ust' && eylemKutusu && ustUc && createPortal(eylemKutusu, ustUc)}
      <TelefonListeContext.Provider value={telefonListe ? liste.deger : null}>
      <SayfaUcuContext.Provider value={null}>
        <CevapUcuContext.Provider value={sikisik && !disUc && eylemYeri !== 'ust' ? setCevapUcu : null}>
          <CatiYuvasiContext.Provider value={catiYuvasi}>
            <AramaYuvasiContext.Provider value={sikisik ? aramaYuvasi : null}>
              <AracSatiriContext.Provider value={aracSatiri}>
                {twoPane ? <IkiBolme>{children}</IkiBolme> : children}
              </AracSatiriContext.Provider>
            </AramaYuvasiContext.Provider>
          </CatiYuvasiContext.Provider>
        </CevapUcuContext.Provider>
      </SayfaUcuContext.Provider>
      </TelefonListeContext.Provider>
    </Kok>
  )
  return kabukBagi ? <AracYuvasiContext.Provider value={yuva.deger}>{cerceve}</AracYuvasiContext.Provider> : cerceve
}

// ── Kabuk eylem yuvası (Mesaj 10; Tur 52a-D'de shell/FilterBar'dan ui'ya taşındı — Provider'ı kabuk kurar) ──────────
export interface EylemYuvasi {
  eylemler: (ek?: MoreMenuItem[]) => ReactNode
  /** sayfa yuvayı üstlenince çağrılır; dönen işlev bırakır. Üstlenen yoksa kabuk eylemleri üst çubukta çizer. */
  sahiplen: () => () => void
}

export const EylemYuvasiContext = createContext<EylemYuvasi | null>(null)

// ── Tur 54: sıkışık düzen yuvaları ──────────────────────────────────────────────────────────────────────────────────
/**
 * Dış uç yuvası: sayfanın ÜSTÜNDEKİ satırın (ör. Analizler alt sekmeleri) sağ ucu. Sağlayan kabuk/sayfa öğeyi verir;
 * pano/liste çerçevesi eylemlerini (Excel…) ayrı satır açmadan oraya çizer. Çerçeve çocuklarına `null` geçirir
 * (iç içe çerçeve aynı yuvayı iki kez doldurmaz).
 */
export const SayfaUcuContext = createContext<HTMLElement | null>(null)
/** Cevap cümlesinin sağ ucu: `DecisionHeader` öğeyi bildirir; dış uç yoksa çerçeve eylemleri oraya çizer. */
export const CevapUcuContext = createContext<((el: HTMLElement | null) => void) | null>(null)

/** Tur 56: sayfanın tek araç satırı (bulgu satırı) — çerçeve süzgecini soluna, eylemlerini sağ ucuna çizer. */
interface AracSatiri {
  setBas: (el: HTMLElement | null) => void
  setSon: (el: HTMLElement | null) => void
}
const AracSatiriContext = createContext<AracSatiri | null>(null)

/** Araç satırının boş yuvası: `yer` öğeyi bağlama bildirir. */
function AracYuvasi({ yer, sinif, yuva }: { yer: (el: HTMLElement | null) => void; sinif: string; yuva: string }) {
  return <div ref={yer} className={sinif} data-yuva={yuva} />
}

/**
 * Liste ritminin TEK araç satırı (Tur 54 → Tur 56 → Tur 67-B): solda çerçevenin süzgeci (segment), bulgu (i)'si, sonra
 * tablo araması (esneyen genişlik; Tur 67-B), sağda sayfanın ilk tablosunun çatısı (sayım ·
 * Görünüm · Filtre ekle · Sütunlar), en sağda çerçevenin eylemleri (tek "⋯", Excel içinde). `son`: adaptörün kendi
 * sağ ucu. Boş yuva yer kaplamaz; telefonda satır sarar. Tablo yoksa (yükleniyor, hata, telefon) çatı yuvası boştur.
 */
export function BulguSatiri({ children, son }: { children?: ReactNode; son?: ReactNode }) {
  const yuva = useContext(CatiYuvasiContext)
  const arac = useContext(AracSatiriContext)
  const arama = useContext(AramaYuvasiContext)
  const telefonListe = useContext(TelefonListeContext)
  // Tur 67-B: bulgu cümlesi satırda yazılmaz — (i) arkasına geçer (FindingRow ipucu kipi); arama kutusu çatıdan önce
  // Tur 86: telefon liste ekranında satır (bulgu, kural ipuçları, eylemler) ⋯ alt sayfasındadır, sayfada yer kaplamaz
  const satir = (
    <div className="dui-ritim__satir">
      {arac && <AracYuvasi yer={arac.setBas} sinif="dui-ritim__bas" yuva="arac-bas" />}
      <div className="dui-ritim__sol">
        <BulguIpucuContext.Provider value>{children}</BulguIpucuContext.Provider>
      </div>
      {arama && <AracYuvasi yer={arama.set} sinif="dui-ritim__ara" yuva="arama" />}
      <div ref={yuva?.set} className="dui-ritim__arac" data-yuva="cati" />
      {arac && <AracYuvasi yer={arac.setSon} sinif="dui-ritim__son" yuva="arac-son" />}
      {son}
    </div>
  )
  return telefonListe?.aracEl ? createPortal(satir, telefonListe.aracEl) : satir
}

// ── Tur 86: telefon liste ekranı ────────────────────────────────────────────────────────────────────────────────────
/** İçeriği telefon liste ekranında ⋯ alt sayfasına taşır (KPI şeridi, kural ipuçları); başka her yerde yerinde çizer. */
export function TelefonAraci({ as: Kok = 'div', className, children, ...rest }: { as?: 'div' | 'span'; className?: string; children?: ReactNode; 'data-testid'?: string }) {
  const liste = useContext(TelefonListeContext)
  const oge = (
    <Kok className={className} {...rest}>
      {children}
    </Kok>
  )
  return liste?.aracEl ? createPortal(oge, liste.aracEl) : oge
}

/** Bileşen telefon liste şeridi olan bir ekranda mı (⋯ ve etiket satırı var mı). */
export function useTelefonListede(): boolean {
  return useContext(TelefonListeContext) !== null
}

/**
 * Telefon liste ekranında etiket satırına kaldırılamaz bilgi yazar: ⋯ içine giden kuyruk/uyarı listenin neyi gösterdiğini
 * değiştirdiğinden gözden kaybolmaz. Filtre sayısına girmez; başka her yerde çizilmez.
 */
export function TelefonKapsam({ uyari = false, children }: { uyari?: boolean; children: ReactNode }) {
  const etiketEl = useContext(TelefonListeContext)?.etiketEl
  return etiketEl ? createPortal(<span className={uyari ? 'dui-tel-kapsam dui-tel-kapsam--uyari' : 'dui-tel-kapsam'} data-testid="telefon-kapsam">{children}</span>, etiketEl) : null
}

function useTelefonListeDegeri(): { deger: TelefonListeDegeri; etkinSayi: number } {
  const [aracEl, setAracEl] = useState<HTMLElement | null>(null)
  const [aramaEl, setAramaEl] = useState<HTMLElement | null>(null)
  const [etiketEl, setEtiketEl] = useState<HTMLElement | null>(null)
  const [altEl, setAltEl] = useState<HTMLElement | null>(null)
  const [segmentler, setSegmentler] = useState<TelefonSegment[]>([])
  const [filtreAcik, setFiltreAcik] = useState(false)
  const [sahipler, setSahipler] = useState<{ tablo: string | null; arama: string | null }>({ tablo: null, arama: null })
  const [tabloFiltre, setTabloFiltre] = useState(0)
  const [tumunuSec, setTumunuSecDurum] = useState<(() => void) | null>(null)
  const segmentKaydet = useCallback(
    (s: TelefonSegment) => setSegmentler((l) => (l.some((x) => x.id === s.id) ? l.map((x) => (x.id === s.id ? s : x)) : [...l, s])),
    [],
  )
  const segmentSil = useCallback((id: string) => setSegmentler((l) => l.filter((x) => x.id !== id)), [])
  const sahiplen = useCallback((tur: 'tablo' | 'arama', id: string) => setSahipler((s) => (s[tur] ? s : { ...s, [tur]: id })), [])
  const birak = useCallback((tur: 'tablo' | 'arama', id: string) => setSahipler((s) => (s[tur] === id ? { ...s, [tur]: null } : s)), [])
  const setTumunuSec = useCallback((f: (() => void) | null) => setTumunuSecDurum(() => f), [])
  const deger = useMemo<TelefonListeDegeri>(
    () => ({
      aracEl, aramaEl, etiketEl, altEl, setAltEl, segmentler, segmentKaydet, segmentSil, filtreAcik, setFiltreAcik,
      tabloSahip: sahipler.tablo, aramaSahip: sahipler.arama, sahiplen, birak, setTabloFiltre, tumunuSec, setTumunuSec,
      setAracEl, setAramaEl, setEtiketEl,
    }),
    [aracEl, aramaEl, etiketEl, altEl, segmentler, segmentKaydet, segmentSil, filtreAcik, sahipler, sahiplen, birak, tumunuSec, setTumunuSec],
  )
  return { deger, etkinSayi: tabloFiltre + segmentler.filter((s) => s.value !== s.options[0]?.value).length }
}

export interface TelefonSeciciSecenek {
  value: string
  label: string
}

/** Tur 86: telefonda alt menünün tek satırı ("Analiz: Fiyat ▾"); seçenekler alt sayfada, `ust` listenin üstünde (ör. arama). */
/** Tur 88-A: `baslik` = seçici sayfanın adıdır (şeridin solunda, başlık yazısıyla); "Ad:" öneki yalnız ekran okuyucuda kalır. */
export function TelefonSecici({ ad, secili, secenekler, deger, onSec, ust, testId, baslik = false }: { ad: string; secili: string; secenekler: TelefonSeciciSecenek[]; deger: string; onSec: (v: string) => void; ust?: ReactNode; testId?: string; baslik?: boolean }) {
  const [acik, setAcik] = useState(false)
  // alt sayfanın içindeki arama da gezinebilir: seçim değişince sayfa kapanır (effect'siz)
  const [sonDeger, setSonDeger] = useState(deger)
  if (sonDeger !== deger) {
    setSonDeger(deger)
    setAcik(false)
  }
  useEffect(() => {
    if (!acik) return
    const tus = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setAcik(false)
    }
    document.addEventListener('keydown', tus)
    return () => document.removeEventListener('keydown', tus)
  }, [acik])
  return (
    <>
      <button type="button" className={baslik ? 'dui-tel-secici dui-tel-secici--baslik' : 'dui-tel-secici'} aria-haspopup="dialog" aria-expanded={acik} data-testid={testId} onClick={() => setAcik(true)}>
        {baslik ? (
          <span className="dui-tel-secici__metin">
            <span className="dui-sr">{`${ad}: `}</span>
            {secili}
          </span>
        ) : (
          <span className="dui-tel-secici__metin">{`${ad}: ${secili}`}</span>
        )}
        <Icon name="chevron-down" size={18} />
      </button>
      {acik &&
        createPortal(
          <div className="dui-tel-sayfa-kok">
            <div className="dui-tel-perde" aria-hidden="true" onClick={() => setAcik(false)} />
            <section className="dui-tel-sayfa" role="dialog" aria-label={ad} data-testid={testId ? `${testId}-sayfa` : undefined}>
              <div className="dui-tel-sayfa__bas">
                <h2>{ad}</h2>
                <button type="button" className="dui-tel-sayfa__kapat" aria-label="Kapat" onClick={() => setAcik(false)}>
                  <Icon name="x" size={22} />
                </button>
              </div>
              <div className="dui-tel-sheet__body">
                {ust}
                <div className="dui-tel-secici__liste">
                  {secenekler.map((s) => (
                    <button key={s.value} type="button" className="dui-tel-secici__oge" aria-current={s.value === deger ? 'page' : undefined} onClick={() => { setAcik(false); onSec(s.value) }}>
                      {s.label}
                    </button>
                  ))}
                </div>
              </div>
            </section>
          </div>,
          document.body,
        )}
    </>
  )
}

/** Arama + "Filtre · n" + ⋯; seçili süzgeçlerin etiket satırı (yalnız seçiliyse); ⋯ alt sayfası; tablosuz Filtre sayfası. */
function TelefonListeSeridi({ d, n, gorunur, sol }: { d: TelefonListeDegeri; n: number; gorunur: boolean; sol?: ReactNode }) {
  const { setAracEl, setAramaEl, setEtiketEl, segmentler, setFiltreAcik, filtreAcik, tabloSahip } = d
  const [araclar, setAraclar] = useState(false)
  const secili = segmentler.filter((s) => s.value !== s.options[0]?.value)
  return (
    <>
      <div className="dui-tel-serit dui-noprint" data-testid="telefon-serit" hidden={!gorunur && !sol}>
        {sol && <div className="dui-tel-serit__sol" data-testid="telefon-serit-sol">{sol}</div>}
        <div ref={setAramaEl} className="dui-tel-serit__ara" data-yuva="telefon-arama" />
        <button type="button" className="dui-tel-serit__filtre" aria-haspopup="dialog" data-testid="telefon-filtre-ac" hidden={!gorunur} onClick={() => setFiltreAcik(true)}>
          {n > 0 ? `Filtre · ${fmtInt(n) ?? n}` : 'Filtre'}
        </button>
        <button type="button" className="dui-tel-serit__daha" aria-label="Diğer: sırala, sütun, görünüm" aria-expanded={araclar} data-testid="telefon-araclar-ac" hidden={!gorunur} onClick={() => setAraclar(true)}>
          <Icon name="ellipsis" size={20} />
        </button>
      </div>
      <div className="dui-tel-etiketler dui-noprint" data-testid="telefon-etiketler">
        {secili.map((s) => {
          const ad = s.options.find((o) => o.value === s.value)?.label ?? s.value
          return (
            <button key={s.id} type="button" className="dui-tel-etiket" aria-label={`${s.label} ${ad} süzgecini kaldır`} onClick={() => s.onChange(s.options[0]!.value)}>
              <span className="dui-tel-etiket__ic">
                <span>{ad}</span>
                <Icon name="x" size={14} />
              </span>
            </button>
          )
        })}
        <span ref={setEtiketEl} className="dui-tel-etiketler__tablo" />
      </div>
      <div className="dui-tel-sayfa-kok" hidden={!araclar}>
        <div className="dui-tel-perde" aria-hidden="true" onClick={() => setAraclar(false)} />
        <section className="dui-tel-sayfa" role="dialog" aria-label="Liste araçları" data-testid="telefon-araclar">
          <div className="dui-tel-sayfa__bas">
            <h2>Liste araçları</h2>
            <button type="button" className="dui-tel-sayfa__kapat" aria-label="Kapat" onClick={() => setAraclar(false)}>
              <Icon name="x" size={22} />
            </button>
          </div>
          <div ref={setAracEl} className="dui-tel-sheet__body" />
        </section>
      </div>
      {filtreAcik && tabloSahip === null && <TelefonFiltreSayfasi segmentler={segmentler} onKapat={() => setFiltreAcik(false)} />}
    </>
  )
}

/**
 * Sayfa eylem yuvası (Mesaj 10): eylem çubuğunun SAĞ ucu — [sayfanın eylemleri] [tek "⋯"]. `dahaFazla`: sayfanın "⋯"
 * öğeleri; kabuğun Görünümler / Bağlantıyı kopyala öğeleriyle AYNI menüde. Yuvayı çizmeyen sayfada kabuk eylemleri
 * kaybolmaz (üst çubukta çizilir). Yeni sayfa bunu elle kurmaz — `PageFrame` (liste yoğunluğu ya da `kabuk`) kurar.
 */
export function SayfaEylemleri({ children, dahaFazla }: { children?: ReactNode; dahaFazla?: MoreMenuItem[] }) {
  const yuva = useContext(EylemYuvasiContext)
  const sahiplen = yuva?.sahiplen
  useLayoutEffect(() => (sahiplen ? sahiplen() : undefined), [sahiplen])
  // Tur 56: eylem çubuğunun menüye giden eylemleri (Excel) bu "⋯"ın İLK öğeleri — ayrı düğme yok
  const { menu, ogeler } = useEylemMenusuToplayici()
  const ek = ogeler.length > 0 ? [...ogeler, ...(dahaFazla ?? [])] : dahaFazla
  return (
    <span className="dui-pageactions" data-testid="sayfa-eylemleri">
      <EylemMenusuContext.Provider value={menu}>{children}</EylemMenusuContext.Provider>
      {yuva ? yuva.eylemler(ek) : ogeler.length > 0 && <MoreMenu items={ek ?? ogeler} />}
    </span>
  )
}

// ── Ortak sayfalama (Tur 52a-D; `RaporSayfalama` bunun adaptörü) ───────────────────────────────────────────────────
/** Sayfa başına satır seçenekleri (karar 6). */
export const SAYFA_BOYUTLARI = [50, 100, 500] as const
export const SAYFA_VARSAYILAN = 50

export interface SayfaDurumu {
  offset: number
  limit: number
}

/** Sayfa durumu; `kimlik` (sorgu + süzgeç) değişince ilk sayfaya döner, boyut korunur. */
export function useSayfalama(kimlik: string): [SayfaDurumu, (s: SayfaDurumu) => void] {
  const [d, setD] = useState<{ kimlik: string; s: SayfaDurumu }>({ kimlik, s: { offset: 0, limit: SAYFA_VARSAYILAN } })
  const s = d.kimlik === kimlik ? d.s : { offset: 0, limit: d.s.limit }
  return [s, (yeni) => setD({ kimlik, s: yeni })]
}

/** "201–300 / 3.000" — sayaç her zaman TÜM satırlardan (sunucu toplamı). */
export function sayfaAraligi(offset: number, limit: number, toplam: number): string {
  if (toplam <= 0) return '0 / 0'
  const bas = Math.min(offset, toplam - 1) + 1
  const son = Math.min(offset + limit, toplam)
  return `${fmtInt(bas) ?? bas}–${fmtInt(son) ?? son} / ${fmtInt(toplam) ?? toplam}`
}

/**
 * Sayfalama çubuğu (liste ve rapor): tablonun altında; uzun tabloda alta yapışık. Toplam sunucudan gelir — sayfa
 * değişince DEĞİŞMEZ. Toplam ≤ en küçük sayfa boyutuysa yalnız sayaç. `sayac`: sayaç metni (verilmezse aralık + birim).
 */
export function Pagination({
  offset,
  limit,
  toplam,
  birim = 'satır',
  onDegis,
  sayac,
  testId = 'sayfalama',
  sayacTestId = 'sayfalama-sayac',
  sabitBoyut = false,
}: {
  offset: number
  limit: number
  toplam: number
  birim?: string
  onDegis: (s: SayfaDurumu) => void
  sayac?: ReactNode
  testId?: string
  sayacTestId?: string
  /** Tur 63-H: sayfa boyu çağırandan sabit (ör. 8'er) — "Sayfa başına" seçimi çizilmez, tek sayfada gezinme yok */
  sabitBoyut?: boolean
}) {
  const sayfaSayisi = Math.max(1, Math.ceil(toplam / limit))
  const sayfa = Math.min(sayfaSayisi, Math.floor(offset / limit) + 1)
  const [yazilan, setYazilan] = useState<string | null>(null)
  const git = (n: number) => onDegis({ offset: (Math.min(sayfaSayisi, Math.max(1, n)) - 1) * limit, limit })
  const tek = sabitBoyut ? toplam <= limit : toplam <= SAYFA_BOYUTLARI[0]
  return (
    <nav className="dui-sayfalama dui-noprint" aria-label="Sayfalama" data-testid={testId}>
      <span className="dui-num" data-testid={sayacTestId}>
        {sayac ?? (tek ? `${fmtInt(toplam) ?? toplam} ${birim}` : `${sayfaAraligi(offset, limit, toplam)} ${birim}`)}
      </span>
      {!tek && (
        <>
{!sabitBoyut && (
                    <label className="dui-sayfalama__boyut">
            <span className="muted">Sayfa başına</span>
            <select value={limit} onChange={(e) => onDegis({ offset: 0, limit: Number(e.currentTarget.value) })} aria-label="Sayfa başına satır">
              {SAYFA_BOYUTLARI.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          </label>
          )}
          <span className="dui-sayfalama__git">
            <Button icon="chevron-left" label="Önceki sayfa" disabled={sayfa <= 1} neden="İlk sayfa" onClick={() => git(sayfa - 1)} />
            <span className="muted">Sayfa</span>
            <input
              className="dui-input dui-sayfalama__no"
              inputMode="numeric"
              aria-label="Sayfa numarası"
              value={yazilan ?? String(sayfa)}
              onChange={(e) => setYazilan(e.currentTarget.value.replace(/\D/g, ''))}
              onBlur={() => {
                if (yazilan) git(Number(yazilan))
                setYazilan(null)
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') e.currentTarget.blur()
              }}
            />
            <span className="muted">/ {fmtInt(sayfaSayisi) ?? sayfaSayisi}</span>
            <Button icon="chevron-right" label="Sonraki sayfa" disabled={sayfa >= sayfaSayisi} neden="Son sayfa" onClick={() => git(sayfa + 1)} />
          </span>
        </>
      )}
    </nav>
  )
}

/**
 * İki bölme (liste + okuma). Tur 63-G2 (kullanıcı ekran kuralı: asimetrik alan yok, şişirerek doldurma yok): iki bölmenin
 * doğal boyları dengesizse (`useDengesizSatir`, @1366+: uzun liste ↔ tek satırlık boş okuma bölmesi) satır
 * TEK SÜTUN olur (`dui-yigin`) — kısa bölme uzatılmaz. Sıra sayfanın CSS'inde.
 */
function IkiBolme({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const yigin = useDengesizSatir(ref)
  return (
    <div ref={ref} className={yigin ? 'dui-pageframe__iki dui-yigin' : 'dui-pageframe__iki'} data-yigin={yigin || undefined}>
      {children}
    </div>
  )
}
