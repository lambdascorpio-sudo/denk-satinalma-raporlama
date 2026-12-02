/**
 * Tablo filtresi katmanı (Mesaj 30): başlık hunisi + türe göre açılır pencere, "Bu tablo" şeridi, "+ Filtre ekle",
 * sütun seçici, telefon "Filtre N" sayfası, sıfır sonuç açıklaması, terfi / indir. Durum çağıranda (adres); bu katman
 * yalnız çizer ve değişikliği bildirir. Sayılar sunucudan (değer listesi, sonuç satırı) — yüklü satırlardan sayılmaz.
 * İş alanı kelimesi YOK: sütun adı, grup adı, hazır set ve göreli tarih ek etiketleri çağırandan gelir.
 */
import { cloneElement, createContext, isValidElement, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode, type RefObject } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { createPortal } from 'react-dom'
import { Bilgi } from './Bilgi'
import { Icon } from './Icon'
import { CatiAramaYuvasiContext, RaporTabloSikiContext, useEtkinArama } from './TabloArama'
import { katla } from './SearchSelect'
import { DateRange } from './DateRange'
import { fmtAmount, fmtInt } from './format'
import { MQ_PHONE, useMedia } from './useMedia'
import { TelefonListeContext, type TelefonSegment } from './Controls'
import { CatiGizlemeContext, TelefonSiralamaContext, type CatiGizleme, type TelefonSiralama } from './DataTable'
import { MoreMenu } from './ViewMenu'
import {
  GORELI_ETIKET,
  KUR_YOK,
  durumEtiketi,
  filtreEtiketi,
  formatTf,
  hazirSetSutunlari,
  sayiMetni,
  varsayilanSutunlar,
  type FiltreOp,
  type HazirSet,
  type Katalog,
  type KatalogSutun,
  type TabloFiltresi,
} from './tabloKurali'
import { filtreTuru, istemciKatalogu, parseTf, tfDegerListesi, tfKosullari, tfSayi, tfSuz, type IstemciSutunTanimi, type TfOkuyucu } from './tabloKurali'

// ── Sunucu yanıtları ────────────────────────────────────────────────────────────────────────────────

export interface DegerListesi {
  degerler: { deger: string; ad: string | null; sayi: number | null }[]
  bos: number | null
  toplamFarkli: number | null
  kesik: boolean
}
export interface SayiDagilimi {
  min: number | null
  max: number | null
  ceyrekler: number[]
  esikler: number[]
}
export interface TabloOzeti {
  satir: number | null
  toplamSatir: number | null
  toplamTry: number | null
  kural: string | null
  n: number | null
  /** tablonun kendi toplam metni (ör. tutarı olmayan tablo) — verilirse TL toplamının yerine yazılır */
  toplamMetni?: string | null
}

/** Sonuç satırının toplam parçası: tablonun kendi metni > TL toplamı > "toplam veri yok". */
export function tabloOzetToplami(ozet: TabloOzeti): string {
  if (ozet.toplamMetni) return ozet.toplamMetni
  return ozet.toplamTry === null ? 'toplam veri yok' : `toplam ${fmtAmount(ozet.toplamTry) ?? 'veri yok'} TL`
}

/** Tur 90-B: Sonuç satırı (i) — toplamın kaç kayıttan hesaplandığı. Bilinmiyorsa "veri yok" (0 değil); toplama giren
 *  kayıt yoksa bunu açık yazar ("0 kayıttan" dolu listede yalan gibi okunur). */
export function sonucKayitMetni(n: number | null): string {
  if (n === null) return 'kaç kayıttan: veri yok'
  if (n === 0) return 'toplama giren kayıt yok'
  return `${fmtInt(n)} kayıttan`
}

const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const nums = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is number => typeof x === 'number' && Number.isFinite(x)) : [])

export function parseDegerListesi(raw: unknown): DegerListesi | null {
  if (!raw || typeof raw !== 'object' || !Array.isArray((raw as Record<string, unknown>).degerler)) return null
  const o = raw as Record<string, unknown>
  return {
    degerler: (o.degerler as unknown[])
      .filter((d): d is Record<string, unknown> => !!d && typeof d === 'object' && typeof (d as Record<string, unknown>).deger === 'string')
      .map((d) => ({ deger: d.deger as string, ad: typeof d.ad === 'string' && d.ad ? d.ad : null, sayi: num(d.sayi) })),
    bos: num(o.bos),
    toplamFarkli: num(o.toplam_farkli),
    kesik: o.kesik === true,
  }
}

export function parseSayiDagilimi(raw: unknown): SayiDagilimi | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, unknown>
  if (!('min' in o) && !('esikler' in o)) return null
  return { min: num(o.min), max: num(o.max), ceyrekler: nums(o.ceyrekler), esikler: nums(o.esikler) }
}

export function parseTabloOzeti(raw: unknown): TabloOzeti | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, unknown>
  return { satir: num(o.satir), toplamSatir: num(o.toplam_satir), toplamTry: num(o.toplam_try), kural: typeof o.kural === 'string' ? o.kural : null, n: num(o.n) }
}

// ── Katman sözleşmesi ───────────────────────────────────────────────────────────────────────────────

export interface TabloFiltreDenetimi {
  katalog: Katalog
  filtreler: TabloFiltresi[]
  onFiltreler: (next: TabloFiltresi[]) => void
  /** görünen sütunlar, sırayla (ilk = sabit) */
  sutunlar: string[]
  onSutunlar: (next: string[]) => void
  /** değer listesi / sayı dağılımı ham yanıtı; `digerTf` = bu sütun HARİÇ tablo filtreleri */
  degerYukle: (anahtar: string, ara: string, digerTf: string[], signal: AbortSignal) => Promise<unknown>
  ozet: TabloOzeti | null
  /** yeni filtre hesaplanırken eski sayı soluk durur */
  ozetBekliyor?: boolean
  hazirSetler?: HazirSet[]
  /** göreli tarih ek etiketleri (alan özel olanlar, ör. tablonun kendi süre kuralı) */
  goreliEk?: Record<string, string>
  /** Süzgeç'te de olan sütun: "Bu filtreyi tüm sayfaya uygula" */
  terfi?: { uygun: (anahtar: string) => boolean; uygula: (f: TabloFiltresi) => void }
  /** terfi sonrası not + Geri al */
  terfiNotu?: { metin: string; geriAl: () => void } | null
  /** Süzgeç çiplerinden tabloya indirilebilenler */
  indir?: { etiket: string; uygula: () => void }[]
  /** sıfır sonuçta: verilen tf listesiyle kaç satır olurdu */
  birakilincaSay?: (tf: string[], signal: AbortSignal) => Promise<number | null>
  /** çatının sağı (Mesaj 37 sabit sıra): [görünüm yuvası] · Filtre ekle · Grafik · Sütunlar · Excel */
  gorunum?: ReactNode
  excel?: ReactNode
  /** Excel dosyası bu tablonun satırlarına bağlı değil (birden çok tablo tek dosyada): satırsız / sıfır sonuçta pasifleşmez */
  excelSerbest?: boolean
  /** Mesaj 37: Grafik düğmesi (varsa) — grafik kartın içinde, çatı ile tablo başlığı arasında açılır */
  grafik?: ReactNode
  /** Mesaj 37: not çipleri (ör. "2 sütun gizli · göster", "toplam: veri yok") — solda sayımdan sonra */
  notlar?: ReactNode
  /** Tur 69-A: telefonda "Sırala" menüsünün kaynağı (başlıkla sıralayan elle tablo, ör. rapor kartları). Verilmezse
   *  çatının içindeki DataTable kendi sıralamasını bildirir (`TelefonSiralamaContext`). */
  siralama?: TelefonSiralama | null
}

// ── Araç satırı yuvası (Tur 39 → Mesaj 37) ──────────────────────────────────────────────────────────
// Mesaj 37: tablo denetimleri artık sayfanın araç satırına TAŞINMAZ — her tablo kendi çatısını (40 px başlık satırı)
// çizer; aynı sayfadaki 2. tablo da. Yuva yalnız "sayfanın ilk tablosu kim" bilgisini taşır: o tablonun görünüm menüsü
// sayfa görünümlerini kendi menüsünde toplar (`AracSatirindaContext`, Tur 39 davranışı korunur).

export interface AracYuvasiDegeri {
  sahip: string | null
  sahiplen: (id: string) => void
  birak: (id: string) => void
}

export const AracYuvasiContext = createContext<AracYuvasiDegeri | null>(null)
/** yuvaya çizilen denetimler bunu görür (ör. görünüm menüsü sayfa görünümlerini kendi menüsünde toplar) */
export const AracSatirindaContext = createContext(false)
/** Tur 48-E: çatının sağ araçlarına çizilen çağıran düğmesi (ör. dışa aktarma) bunu görür → çatının düğme stili (ghost) */
export const CatiAraciContext = createContext(false)
/**
 * Tur 54: bulgu satırının araç yuvası (`BulguSatiri` öğeyi bildirir, `PageFrame` sağlar). Sayfanın İLK tablosu (masaüstü)
 * çatısını (sayım · Görünüm · Filtre ekle · indir · Sütunlar) ayrı satır açmadan oraya çizer; yuva yoksa yerinde.
 */
export const CatiYuvasiContext = createContext<{ el: HTMLElement | null; set: (el: HTMLElement | null) => void } | null>(null)
/** Sayfanın eylem çubuğundaki yer: verilirse (masaüstü) tablonun "Sütunlar" düğmesi çatı yerine oraya çizilir — basılacak
 *  sütunlar PDF düğmesinin yanında değiştirilir. Bir sayfada tek tablo üstlenir; diğer tablolar `null` ile kapatır. */
export const SutunDugmesiYeriContext = createContext<HTMLElement | null>(null)

/** Sağlayıcı: `deger` bağlama konur (Mesaj 37: araç satırında yuva öğesi YOK — tablolar kendi çatısını çizer). */
export function useAracYuvasi(): { deger: AracYuvasiDegeri } {
  const [sahip, setSahip] = useState<string | null>(null)
  const sahiplen = useCallback((id: string) => setSahip((s) => s ?? id), [])
  const birak = useCallback((id: string) => setSahip((s) => (s === id ? null : s)), [])
  const deger = useMemo(() => ({ sahip, sahiplen, birak }), [sahip, sahiplen, birak])
  return { deger }
}

/** `kaynak`: pencere başlık hunisinden mi açıldı (uygulanan filtre çipte "başlıkta" işaretlenir) */
type Acik = { anahtar: string; x: number; y: number; w: number; kaynak?: 'baslik' } | null

function konumu(el: Element | null): { x: number; y: number; w: number } {
  const r = el?.getBoundingClientRect()
  return r ? { x: r.left, y: r.bottom + 4, w: r.width } : { x: 16, y: 120, w: 0 }
}

/**
 * Çatı not çipi (`dui-cati__not`, `notlar` yuvasına): `onClick` verilirse düğmedir (ör. "3 sütun boş · göster") ve
 * yazdırılmaz; verilmezse yalnız bilgi notudur (yazdırılır).
 */
export function CatiNotu({ onClick, title, testId, children }: { onClick?: () => void; title?: string; testId?: string; children: ReactNode }) {
  return onClick ? (
    <button type="button" className="dui-cati__not dui-noprint" onClick={onClick} title={title} data-testid={testId}>
      {children}
    </button>
  ) : (
    <span className="dui-cati__not" title={title} data-testid={testId}>
      {children}
    </span>
  )
}

/**
 * Tur 69-A: telefon "Sırala" menüsü (çatının sağ araçlarında, diğer düğmelerle aynı satır). Öğeler yalnız sıralanabilir
 * sütunlar; seçilen sütun ✓ + yönü; aynı sütun yeniden seçilince ya da "Yönü çevir" ile yön döner. Seçenek yoksa çizilmez.
 */
export function TelefonSiralaMenusu({ s }: { s: TelefonSiralama }) {
  if (s.secenekler.length === 0) return null
  const yonAdi = (dir: 'asc' | 'desc') => (dir === 'asc' ? 'artan ↑' : 'azalan ↓')
  const secili = s.sira ? s.secenekler.find((o) => o.key === s.sira?.key) : undefined
  const etiket = secili && s.sira ? `Sırala: ${secili.ad}, ${yonAdi(s.sira.dir)}` : 'Sırala'
  return (
    <span className="dui-tf-sirala" data-testid="telefon-sirala">
      <MoreMenu
        label={etiket}
        icon="arrow-up-down"
        items={[
          ...s.secenekler.map((o) => ({
            key: `sira-${o.key}`,
            label: o.ad,
            ...(secili?.key === o.key && s.sira ? { icon: 'check' as const, hint: yonAdi(s.sira.dir) } : {}),
            testId: `telefon-sirala-${o.key}`,
            onSelect: () => s.sec(o.key),
          })),
          ...(secili && s.sira
            ? [{ key: 'sira-yon', label: 'Yönü çevir', icon: 'arrow-up-down' as const, hint: yonAdi(s.sira.dir === 'asc' ? 'desc' : 'asc'), testId: 'telefon-sirala-yon', onSelect: s.yon }]
            : []),
        ]}
      />
    </span>
  )
}

/**
 * Katman + Mesaj 37 tablo çatısı: tablonun kendi 40 px başlık satırı (ayrı kart yok, "Bu tablo" etiketi yok).
 * Sol: sayım `a / b satır` + (i) · not çipleri · filtre çipleri (başlıktan eklenen "başlıkta" işaretli) · 2+ çipte Temizle.
 * Sağ, sabit sıra: [görünüm yuvası] · Filtre ekle · Grafik (varsa) · Sütunlar · Excel. Tabloya başlık eki (`basEki`,
 * huni her başlıkta görünür) ve başlık sınıfı (`basSinifi`) verir. `children` tabloyu çizer:
 * `<DataTable headerExtra={h.basEki} headerClass={h.basSinifi} … />`. Tur 54: kap içerik alanının tam genişliğidir (2.200 px tavan kalktı — tablo kenara oturur).
 */
export function FiltreliTablo({ children, ...d }: TabloFiltreDenetimi & { children: (h: { basEki: (key: string) => ReactNode; basSinifi: (key: string) => string | undefined }) => ReactNode }) {
  const phone = useMedia(MQ_PHONE)
  const yuva = useContext(AracYuvasiContext)
  const yuvaId = useId()
  const yuvaIster = !!yuva && !phone
  const yuvaSahip = yuva?.sahip ?? null
  const yuvaSahiplen = yuva?.sahiplen
  const yuvaBirak = yuva?.birak
  // sayfanın ilk tablosu yuvayı üstlenir (yalnız görünüm menüsü bağlamı için); kaldırılınca bırakır (sıradaki üstlenir)
  useLayoutEffect(() => {
    if (yuvaIster && yuvaSahip === null) yuvaSahiplen?.(yuvaId)
    else if (!yuvaIster && yuvaSahip === yuvaId) yuvaBirak?.(yuvaId)
  }, [yuvaIster, yuvaSahip, yuvaSahiplen, yuvaBirak, yuvaId])
  useLayoutEffect(() => (yuvaBirak ? () => yuvaBirak(yuvaId) : undefined), [yuvaBirak, yuvaId])
  const ilkTablo = yuvaIster && yuvaSahip === yuvaId
  // Tur 86: telefon liste ekranının ilk tablosu çatı satırı çizmez: araçlar ⋯ sayfasına, çipler etiket satırına, sonuç alt şeride
  const liste = useContext(TelefonListeContext)
  const listeSahiplen = liste?.sahiplen
  const listeBirak = liste?.birak
  const listeSahip = liste?.tabloSahip ?? null
  const telefonSahip = !!liste && listeSahip === yuvaId
  const setTabloFiltre = liste?.setTabloFiltre
  const filtreSayisi = d.filtreler.length
  useLayoutEffect(() => {
    if (listeSahiplen && listeSahip === null) listeSahiplen('tablo', yuvaId)
  }, [listeSahiplen, listeSahip, yuvaId])
  useLayoutEffect(() => (listeBirak ? () => listeBirak('tablo', yuvaId) : undefined), [listeBirak, yuvaId])
  useLayoutEffect(() => {
    if (!telefonSahip || !setTabloFiltre) return
    setTabloFiltre(filtreSayisi)
    return () => setTabloFiltre(0)
  }, [telefonSahip, setTabloFiltre, filtreSayisi])
  const catiYuvasi = useContext(CatiYuvasiContext)
  // Tur 64-A: etkin tablo araması çatıda çip olarak görünür (sayımın yanında: "ara: 1250 ×")
  const arama = useEtkinArama()
  // Tur 67-D: araç satırının yuvasına çıkmayan tablo araması (kart içi tablo, çekmece; 768–1023'te satırdaki çatı)
  // çatının düğme grubunun başına çizilir — sığmazsa düğmelerle BİRLİKTE alt satıra iner, tek başına kalmaz
  const catiArama = useContext(CatiAramaYuvasiContext)
  // Tur 86: rapor çerçevesinde telefonda çatı tek satır (sayı + Filtre + ⋯); arama ve araçlar ⋯ panelinde
  const raporSiki = useContext(RaporTabloSikiContext)
  const siki = phone && raporSiki
  const [dahaAcik, setDahaAcik] = useState(false)
  const [acik, setAcik] = useState<Acik>(null)
  const [secici, setSecici] = useState(false)
  const [ekle, setEkle] = useState<{ x: number; y: number } | null>(null)
  const [telefon, setTelefon] = useState(false)
  // Tur 69-A: telefonda başlık yok → içteki tablonun sıralaması çatıda menü (masaüstü başlığıyla aynı durum)
  const [bildirilenSira, setBildirilenSira] = useState<TelefonSiralama | null>(null)
  const siralama = d.siralama ?? bildirilenSira
  /** başlık hunisinden uygulanan filtreler (çipte "başlıkta") */
  const [baslikta, setBaslikta] = useState<ReadonlySet<string>>(() => new Set())
  const ekleRef = useRef<HTMLButtonElement>(null)
  const byKey = useMemo(() => new Map(d.katalog.sutunlar.map((s) => [s.anahtar, s])), [d.katalog])
  // Tur 57 (karar: "kolon ekledikçe sağa kaymıyor"): sığmayan sütun artık GİZLENMEZ (Tur 48-D'nin 3. adımı kapalı) —
  // Sütunlar'da seçili her sütun görünür, sığmayan tablo yatay kayar.
  const korunanKey = d.sutunlar.filter((a) => byKey.get(a)?.varsayilanGorunur === false).join('\u0000')
  const bildir = useCallback(() => {}, [])
  const gizleme = useMemo<CatiGizleme>(
    () => ({ goster: true, korunan: new Set(korunanKey ? korunanKey.split('\u0000') : []), bildir }),
    [korunanKey, bildir],
  )
  const fMap = useMemo(() => new Map(d.filtreler.map((f) => [f.anahtar, f])), [d.filtreler])
  const goreli = { ...GORELI_ETIKET, ...(d.goreliEk ?? {}) }

  function uygula(anahtar: string, f: TabloFiltresi | null, kaynak?: 'baslik' | 'ekle') {
    const kalan = d.filtreler.filter((x) => x.anahtar !== anahtar)
    d.onFiltreler(f ? [...kalan, f] : kalan)
    setBaslikta((b) => {
      const n = new Set(b)
      if (f && kaynak === 'baslik') n.add(anahtar)
      else if (!f || kaynak === 'ekle') n.delete(anahtar)
      return n.size === b.size && [...n].every((k) => b.has(k)) ? b : n
    })
    setAcik(null)
  }

  // Mesaj 37 karar 3: huni HER başlıkta görünür (10 px soluk); etkin filtrede dolu + sütun hafif vurgulu
  const basEki = (key: string) => {
    const s = byKey.get(key)
    if (phone || !s || !s.filtrelenir) return null
    const on = fMap.has(key)
    return (
      <button
        type="button"
        className={on ? 'dui-tf-huni dui-tf-huni--on' : 'dui-tf-huni'}
        aria-label={`${s.ad} filtresi`}
        aria-haspopup="dialog"
        aria-pressed={on}
        disabled={s.veriYok}
        title={s.veriYok ? 'bu sütunda veri yok' : undefined}
        onClick={(e) => setAcik({ anahtar: key, kaynak: 'baslik', ...konumu(e.currentTarget.closest('[role="columnheader"]') ?? e.currentTarget) })}
        onKeyDown={(e) => e.stopPropagation()}
      >
        <Icon name="filter" size={10} />
      </button>
    )
  }
  const basSinifi = (key: string) => (fMap.has(key) ? 'dui-table__cell--filtreli' : undefined)

  const acikSutun = acik ? byKey.get(acik.anahtar) : undefined
  const sifir = d.ozet?.satir === 0 && d.filtreler.length > 0
  // Mesaj 37: satır yok (tablo boş) ya da hepsi filtrelendi → Filtre ekle ve Excel pasif (süzülecek / indirilecek satır yok)
  const bosTablo = d.ozet?.toplamSatir === 0
  const pasif = bosTablo || sifir
  const pasifNeden = bosTablo ? 'Bu tabloda satır yok' : 'Bu filtrelerle satır yok — önce bir filtreyi kaldırın'
  const cipler = d.filtreler.length > 0 && (
    <ul className="dui-tf-cipler" aria-label="Tablo filtreleri">
      {d.filtreler.map((f) => (
        <Cip
          key={f.anahtar}
          f={f}
          s={byKey.get(f.anahtar)}
          goreli={goreli}
          gizli={!d.sutunlar.includes(f.anahtar)}
          baslikta={baslikta.has(f.anahtar)}
          terfi={d.terfi && f.op === 'in' && d.terfi.uygun(f.anahtar) ? () => d.terfi!.uygula(f) : undefined}
          onDuzenle={(el) => setAcik({ anahtar: f.anahtar, ...konumu(el) })}
          onKaldir={() => uygula(f.anahtar, null)}
        />
      ))}
    </ul>
  )

  // Tur 54: sayfanın ilk tablosu çatısını bulgu satırının sağına çizer (ayrı satır açmaz)
  const catiYeri = ilkTablo ? (catiYuvasi?.el ?? null) : null
  const sutunYeri = useContext(SutunDugmesiYeriContext)
  const sutunDugmesi = (
    <button type="button" className="dui-btn dui-btn--ghost" aria-label="Sütunlar" title="Sütunlar" aria-haspopup="dialog" onClick={() => setSecici(true)}>
      <Icon name="columns-3" />
      <span className="dui-tf-arac__ad">Sütunlar</span>
    </button>
  )
  const telefonParcalari = telefonSahip && liste && (
    <>
      {liste.altEl ? createPortal(<SonucSatiri ozet={d.ozet} bekliyor={!!d.ozetBekliyor} filtreli={d.filtreler.length > 0} />, liste.altEl) : <SonucSatiri ozet={d.ozet} bekliyor={!!d.ozetBekliyor} filtreli={d.filtreler.length > 0} />}
      {liste.etiketEl &&
        createPortal(
          <>
            {arama && (
              <span className="dui-tf-cip" data-testid="arama-cipi">
                <span className="dui-tf-cip__ad">ara: {arama.deger}</span>
                <button type="button" className="dui-tf-cip__x" aria-label="Aramayı temizle" onClick={arama.temizle}>
                  <Icon name="x" size={12} />
                </button>
              </span>
            )}
            {cipler}
          </>,
          liste.etiketEl,
        )}
      {liste.aracEl &&
        createPortal(
          <span role="group" aria-label="Tablo araçları" className="dui-cati__sag dui-tf-arac">
            {d.notlar}
            {d.gorunum}
            {d.indir && d.indir.length > 0 && <IndirMenusu adaylar={d.indir} />}
            {d.grafik}
            {siralama && <TelefonSiralaMenusu s={siralama} />}
            {sutunDugmesi}
            <CatiAraciContext.Provider value>
              {d.excel && pasif && !d.excelSerbest ? (
                <span className="dui-cati__pasif" aria-disabled="true" title={pasifNeden} data-testid="cati-excel-pasif">
                  {isValidElement<{ disabled?: boolean }>(d.excel) ? cloneElement(d.excel, { disabled: true }) : d.excel}
                </span>
              ) : (
                d.excel
              )}
            </CatiAraciContext.Provider>
          </span>,
          liste.aracEl,
        )}
    </>
  )
  const cati = telefonParcalari ? null : (
    <section role="region" aria-label="Bu tablo" title="Bu tablonun filtreleri ve araçları — yalnız bu tabloya uygulanır" className={siki ? 'dui-cati dui-cati--siki' : 'dui-cati'} data-testid="tablo-cati">
      <div className="dui-cati__sol">
        <SonucSatiri ozet={d.ozet} bekliyor={!!d.ozetBekliyor} filtreli={d.filtreler.length > 0} />
        {phone ? (
          <button type="button" className="dui-btn dui-btn--default dui-tf-telefon-dugme" onClick={() => setTelefon(true)}>
            <Icon name="filter" />
            Filtre{d.filtreler.length ? ` ${d.filtreler.length}` : ''}
          </button>
        ) : null}
        {d.notlar}
        {arama && (
          <span className="dui-tf-cip" data-testid="arama-cipi" title="Tablo araması — görünen her sütunda">
            <span className="dui-tf-cip__ad">ara: {arama.deger}</span>
            <button type="button" className="dui-tf-cip__x" aria-label="Aramayı temizle" onClick={arama.temizle}>
              <Icon name="x" size={12} />
            </button>
          </span>
        )}
        {cipler}
        {d.filtreler.length > 1 && (
          <button type="button" className="dui-btn dui-btn--ghost dui-cati__temizle" aria-label="Tümünü temizle" onClick={() => d.onFiltreler([])}>
            Temizle
          </button>
        )}
      </div>
      {siki && (
        <button type="button" className="dui-btn dui-btn--ghost dui-cati__daha-dugme" aria-label="Diğer tablo araçları: ara, sütunlar" aria-expanded={dahaAcik} title="Ara, sütunlar ve diğer araçlar" onClick={() => setDahaAcik((a) => !a)} data-testid="tablo-diger">
          <Icon name="ellipsis" size={20} />
        </button>
      )}
      <DahaPaneli siki={siki} acik={dahaAcik}>
      <AracSatirindaContext.Provider value={ilkTablo}>
        <span role="group" aria-label="Tablo araçları" className="dui-cati__sag dui-tf-arac">
          {catiArama && (!phone || siki) && <span ref={catiArama} className="dui-cati__ara" data-yuva="cati-arama" />}
          {d.gorunum}
          <button ref={ekleRef} type="button" className="dui-btn dui-btn--ghost" aria-label="Filtre ekle" title={pasif ? pasifNeden : 'Filtre ekle'} aria-haspopup="dialog" disabled={pasif} onClick={(e) => setEkle(konumu(e.currentTarget))}>
            <Icon name="plus" />
            <span className="dui-tf-arac__ad">Filtre ekle</span>
          </button>
          {d.indir && d.indir.length > 0 && <IndirMenusu adaylar={d.indir} />}
          {d.grafik}
          {phone && siralama && <TelefonSiralaMenusu s={siralama} />}
          {sutunYeri && !phone ? createPortal(sutunDugmesi, sutunYeri) : sutunDugmesi}
          <CatiAraciContext.Provider value>
            {d.excel && pasif && !d.excelSerbest ? (
              <span className="dui-cati__pasif" aria-disabled="true" title={pasifNeden} data-testid="cati-excel-pasif">
                {isValidElement<{ disabled?: boolean }>(d.excel) ? cloneElement(d.excel, { disabled: true }) : d.excel}
              </span>
            ) : (
              d.excel
            )}
          </CatiAraciContext.Provider>
        </span>
      </AracSatirindaContext.Provider>
      </DahaPaneli>
    </section>
  )
  return (
    <div className={catiYeri ? 'dui-tf dui-cati-tavan dui-tf--cati-disarida' : 'dui-tf dui-cati-tavan'}>
      {/* kapsam ("Bu tablo") görünür etiket değil: çatı tablonun içinde; erişilebilir ad ve ipucunda */}
      {telefonParcalari}
      {cati && (catiYeri ? createPortal(cati, catiYeri) : cati)}
      {d.terfiNotu && (
        <div className="dui-tf-not" role="status">
          <span>{d.terfiNotu.metin}</span>
          <button type="button" className="dui-btn dui-btn--ghost" onClick={d.terfiNotu.geriAl}>
            <Icon name="undo-2" />
            Geri al
          </button>
        </div>
      )}
      {sifir && <SifirSonuc d={d} byKey={byKey} goreli={goreli} />}
      <TelefonSiralamaContext.Provider value={setBildirilenSira}>
        <CatiGizlemeContext.Provider value={gizleme}>{children({ basEki, basSinifi })}</CatiGizlemeContext.Provider>
      </TelefonSiralamaContext.Provider>
      {acik && acikSutun && (
        <FiltrePenceresi
          key={acik.anahtar}
          sutun={acikSutun}
          konum={phone ? null : acik}
          mevcut={fMap.get(acik.anahtar) ?? null}
          digerTf={d.filtreler.filter((f) => f.anahtar !== acik.anahtar).map(formatTf)}
          degerYukle={d.degerYukle}
          goreli={goreli}
          terfi={d.terfi?.uygun(acik.anahtar) ? (f) => { setAcik(null); d.terfi!.uygula(f) } : undefined}
          onUygula={(f) => uygula(acik.anahtar, f, acik.kaynak ?? (fMap.has(acik.anahtar) ? undefined : 'ekle'))}
          onKapat={() => setAcik(null)}
        />
      )}
      {secici && <SutunSecici d={d} onKapat={() => setSecici(false)} />}
      {ekle && (
        <AlanListesi
          katalog={d.katalog}
          baslik="Filtre ekle"
          konum={phone ? null : ekle}
          gorunen={d.sutunlar}
          filtreli={fMap}
          onSec={(s) => {
            setEkle(null)
            setAcik({ anahtar: s.anahtar, ...konumu(ekleRef.current) })
          }}
          onKapat={() => setEkle(null)}
        />
      )}
      {(telefon || (telefonSahip && liste?.filtreAcik)) && (
        <TelefonFiltre
          d={d}
          byKey={byKey}
          goreli={goreli}
          segmentler={telefonSahip ? liste?.segmentler : undefined}
          onSutun={(s) => setAcik({ anahtar: s.anahtar, x: 0, y: 0, w: 0 })}
          onKapat={() => {
            setTelefon(false)
            liste?.setFiltreAcik(false)
          }}
        />
      )}
    </div>
  )
}

// ── Şerit parçaları ─────────────────────────────────────────────────────────────────────────────────

function Cip({
  f,
  s,
  goreli,
  gizli,
  baslikta,
  terfi,
  onDuzenle,
  onKaldir,
}: {
  f: TabloFiltresi
  s: KatalogSutun | undefined
  goreli: Record<string, string>
  gizli: boolean
  /** Mesaj 37 karar 2: başlık hunisinden eklendi */
  baslikta?: boolean
  terfi?: () => void
  onDuzenle: (el: Element) => void
  onKaldir: () => void
}) {
  const [menu, setMenu] = useState(false)
  const menuTut = useEkrandaTut<HTMLDivElement>()
  const ref = useRef<HTMLLIElement>(null)
  useDisTik(ref, menu, () => setMenu(false))
  const etiket = filtreEtiketi(f, s, goreli)
  return (
    <li ref={ref} className={s ? 'dui-tf-cip' : 'dui-tf-cip dui-tf-cip--bozuk'}>
      <button type="button" className="dui-tf-cip__ad" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu((m) => !m)}>
        {etiket}
      </button>
      {baslikta && <span className="dui-tf-cip__not">başlıkta</span>}
      {gizli && <span className="dui-tf-cip__not">gizli sütun</span>}
      <button type="button" className="dui-tf-cip__x" aria-label={`${s?.ad ?? f.anahtar} filtresini kaldır`} onClick={onKaldir}>
        <Icon name="x" size={12} />
      </button>
      {menu && (
        <div ref={menuTut} role="menu" className="dui-tf-menu" aria-label={etiket}>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setMenu(false)
              if (ref.current) onDuzenle(ref.current)
            }}
          >
            Düzenle
          </button>
          {terfi && (
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setMenu(false)
                terfi()
              }}
            >
              Bu filtreyi tüm sayfaya uygula
            </button>
          )}
          <button type="button" role="menuitem" onClick={onKaldir}>
            Kaldır
          </button>
        </div>
      )}
    </li>
  )
}

function IndirMenusu({ adaylar }: { adaylar: { etiket: string; uygula: () => void }[] }) {
  const [menu, setMenu] = useState(false)
  const menuTut = useEkrandaTut<HTMLDivElement>()
  const ref = useRef<HTMLSpanElement>(null)
  useDisTik(ref, menu, () => setMenu(false))
  return (
    <span ref={ref} className="dui-tf-indir">
      <button type="button" className="dui-btn dui-btn--ghost" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu((m) => !m)}>
        Süzgeç’ten indir
      </button>
      {menu && (
        <div ref={menuTut} role="menu" className="dui-tf-menu dui-tf-menu--end" aria-label="Yalnız bu tabloya indir">
          {adaylar.map((a) => (
            <button
              key={a.etiket}
              type="button"
              role="menuitem"
              onClick={() => {
                setMenu(false)
                a.uygula()
              }}
            >
              {a.etiket} · yalnız bu tabloya indir
            </button>
          ))}
        </div>
      )}
    </span>
  )
}

function SonucSatiri({ ozet, bekliyor, filtreli }: { ozet: TabloOzeti | null; bekliyor: boolean; filtreli: boolean }) {
  if (!ozet) return null
  // boş toplam metni: tablonun toplamı kendi satırında (ör. rapor) — sayımın yanına toplam yazılmaz. Mesaj 37: satır yok /
  // hepsi filtrelendi → toplam yerine açıklama (boş kümenin toplamı "0 TL" değildir)
  const aciklama = ozet.toplamSatir === 0 ? 'satır yok' : ozet.satir === 0 && filtreli ? 'hepsi filtrelendi' : null
  // Tur 63-A (KAPI): toplanacak sütunu olmayan tablo toplamMetni '' verir (istemci tabloları kendiliğinden) → toplam parçası
  // HİÇ yazılmaz; "toplam veri yok" yalnız toplanabilir tabloda değer yoksa
  const toplam = aciklama ?? (ozet.toplamMetni === '' ? null : tabloOzetToplami(ozet))
  return (
    <p className={bekliyor ? 'dui-tf-sonuc dui-tf-sonuc--bekliyor' : 'dui-tf-sonuc'} data-testid="tablo-ozet" aria-busy={bekliyor || undefined}>
      <span className="dui-num">{fmtInt(ozet.satir) ?? 'veri yok'}</span>
      {' / '}
      <span className="dui-num">{fmtInt(ozet.toplamSatir) ?? 'veri yok'}</span>
      {toplam === null ? ' satır' : ` satır · ${toplam}`}
      {ozet.kural && (
        <Bilgi label="Sonuç satırı: kural" title="Sonuç satırı">
          {ozet.kural}
          {` · ${sonucKayitMetni(ozet.n)}`}
        </Bilgi>
      )}
    </p>
  )
}

function SifirSonuc({ d, byKey, goreli }: { d: TabloFiltreDenetimi; byKey: Map<string, KatalogSutun>; goreli: Record<string, string> }) {
  const anahtar = JSON.stringify(d.filtreler.map(formatTf))
  const [sayim, setSayim] = useState<{ k: string; say: Record<string, number | null> }>({ k: '', say: {} })
  const say = sayim.k === anahtar ? sayim.say : {}
  // sayaç işlevi her çizimde yeni olabilir: yalnız filtre kümesi değişince sayılır (yoksa istek döngüsü)
  const fnRef = useRef(d.birakilincaSay)
  useLayoutEffect(() => {
    fnRef.current = d.birakilincaSay
  })
  useEffect(() => {
    const fn = fnRef.current
    if (!fn) return
    const ac = new AbortController()
    for (const f of d.filtreler) {
      const kalan = d.filtreler.filter((x) => x !== f).map(formatTf)
      fn(kalan, ac.signal).then(
        (n) => !ac.signal.aborted && setSayim((p) => ({ k: anahtar, say: { ...(p.k === anahtar ? p.say : {}), [f.anahtar]: n } })),
        () => undefined,
      )
    }
    return () => ac.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anahtar])
  const enCok = Math.max(-1, ...Object.values(say).map((n) => n ?? -1))
  return (
    <div className="dui-tf-sifir" role="status">
      <strong>Bu filtrelerle satır yok.</strong>
      <span>
        Süzgeç’te {fmtInt(d.ozet?.toplamSatir) ?? 'veri yok'} satır var; tablo filtreleri birlikte hiçbirini bırakmıyor. Tek tek kaldırınca:
      </span>
      <ul>
        {d.filtreler.map((f) => {
          const n = say[f.anahtar]
          return (
            <li key={f.anahtar} data-testid="acan-cip">
              <button type="button" className="dui-tf-sifir__cip" onClick={() => d.onFiltreler(d.filtreler.filter((x) => x !== f))}>
                {filtreEtiketi(f, byKey.get(f.anahtar), goreli)}
              </button>
              {' → '}
              <span className="dui-num">{n === undefined ? 'hesaplanıyor' : n === null ? 'veri yok' : `${fmtInt(n)} satır`}</span>
              {n !== undefined && n !== null && n === enCok && n > 0 && <span className="dui-tf-sifir__en"> · en çok açan</span>}
            </li>
          )
        })}
      </ul>
      <button type="button" className="dui-btn dui-btn--ghost" onClick={() => d.onFiltreler([])}>
        Tümünü temizle · {fmtInt(d.ozet?.toplamSatir) ?? 'veri yok'} satır
      </button>
    </div>
  )
}

// ── Ortak: dışarı tıklama + Esc ─────────────────────────────────────────────────────────────────────

function useDisTik(ref: RefObject<HTMLElement>, acik: boolean, kapat: () => void) {
  const k = useRef(kapat)
  useLayoutEffect(() => {
    k.current = kapat
  })
  useEffect(() => {
    if (!acik) return
    const down = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) k.current()
    }
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      k.current()
    }
    document.addEventListener('mousedown', down)
    document.addEventListener('keydown', key, true)
    return () => {
      document.removeEventListener('mousedown', down)
      document.removeEventListener('keydown', key, true)
    }
  }, [acik, ref])
}

/** Katman EKRANDA kalır: alta sığmıyorsa (< 320 px) yukarı kayar; yükseklik ekranın altında biter (Uygula görünür). */
export function katmanKonumu(konum: { x: number; y: number }, w: number, gw: number, gh: number): { left: number; top: number; width: number; maxHeight: number } {
  const tavan = Math.min(560, gh - 16)
  const top = gh - konum.y - 8 >= Math.min(320, tavan) ? konum.y : Math.max(8, gh - tavan - 8)
  return { left: Math.max(8, Math.min(konum.x, gw - w - 8)), top, width: w, maxHeight: Math.min(tavan, gh - top - 8) }
}

/** Sabit konumlu katman (tablonun kaydırma kabı kesmesin); telefonda tam ekran sayfa. */
function Katman({ etiket, konum, genislik = 320, onKapat, children, sinif }: { etiket: string; konum: { x: number; y: number; w?: number } | null; genislik?: number; onKapat: () => void; children: ReactNode; sinif?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const tut = useEkrandaTut<HTMLDivElement>(undefined, ref)
  const once = useRef<Element | null>(null)
  useDisTik(ref, true, onKapat)
  useEffect(() => {
    once.current = document.activeElement
    ref.current?.focus({ preventScroll: true })
    return () => {
      const p = once.current
      if (p instanceof HTMLElement && p.isConnected) p.focus({ preventScroll: true })
    }
  }, [])
  const w = Math.max(genislik, konum?.w ?? 0)
  const style = konum && typeof window !== 'undefined' ? katmanKonumu(konum, w, window.innerWidth, window.innerHeight) : undefined
  return (
    <div
      ref={tut}
      role="dialog"
      aria-label={etiket}
      tabIndex={-1}
      className={[konum ? 'dui-tf-katman' : 'dui-tf-katman dui-tf-katman--sayfa', sinif ?? ''].join(' ').trim()}
      style={style}
    >
      {children}
    </div>
  )
}

// ── Türe göre açılır pencere ────────────────────────────────────────────────────────────────────────

const METIN_KOSUL: { op: FiltreOp; ad: string }[] = [
  { op: 'in', ad: 'Listeden seç' },
  { op: 'icerir', ad: 'İçerir' },
  { op: 'baslar', ad: 'İle başlar' },
  { op: 'esit', ad: 'Eşittir' },
  { op: 'esit_degil', ad: 'Eşit değil' },
  { op: 'bos', ad: 'Boş' },
  { op: 'dolu', ad: 'Boş değil' },
]
const SAYI_KOSUL: { op: FiltreOp; ad: string }[] = [
  { op: 'esit', ad: '=' },
  { op: 'esit_degil', ad: '≠' },
  { op: 'gt', ad: '>' },
  { op: 'ge', ad: '≥' },
  { op: 'lt', ad: '<' },
  { op: 'le', ad: '≤' },
  { op: 'arasinda', ad: 'arasında' },
]
const TARIH_KOSUL: { op: FiltreOp; ad: string }[] = [
  { op: 'arasinda', ad: 'Arasında' },
  { op: 'lt', ad: 'Önce' },
  { op: 'gt', ad: 'Sonra' },
  { op: 'esit', ad: 'Tek gün' },
]

/** "100.000" / "1.240.000,5" / "100000" → "100000" / "1240000.5"; sayı değilse null. */
export function sayiGirdisi(v: string): string | null {
  const t = v.replace(/\s/g, '')
  if (!t) return null
  const n = /,/.test(t) ? Number(t.replace(/\./g, '').replace(',', '.')) : /^\d{1,3}(\.\d{3})+$/.test(t) ? Number(t.replace(/\./g, '')) : Number(t)
  return Number.isFinite(n) ? String(n) : null
}

export function FiltrePenceresi({
  sutun,
  konum,
  mevcut,
  digerTf,
  degerYukle,
  goreli,
  terfi,
  onUygula,
  onKapat,
}: {
  sutun: KatalogSutun
  konum: { x: number; y: number; w: number } | null
  mevcut: TabloFiltresi | null
  digerTf: string[]
  degerYukle: TabloFiltreDenetimi['degerYukle']
  goreli: Record<string, string>
  terfi?: (f: TabloFiltresi) => void
  onUygula: (f: TabloFiltresi | null) => void
  onKapat: () => void
}) {
  const ft = filtreTuru(sutun.tur)
  const sayisal = ft === 'sayi' || ft === 'para'
  const tarih = ft === 'tarih'
  const kosullar = sayisal ? SAYI_KOSUL : tarih ? TARIH_KOSUL : ft === 'metin' ? METIN_KOSUL : null
  const ilkOp: FiltreOp = mevcut?.op ?? (sayisal ? 'gt' : tarih ? 'arasinda' : 'in')
  const [op, setOp] = useState<FiltreOp>(ilkOp)
  const [d1, setD1] = useState(mevcut && mevcut.op !== 'in' && mevcut.op !== 'nin' ? (mevcut.degerler[0] ?? '') : '')
  const [d2, setD2] = useState(mevcut?.op === 'arasinda' ? (mevcut.degerler[1] ?? '') : '')
  // tarih kutusu dolu ama geçersizken değer '' olur; Uygula/Enter o hâlde filtreyi kaldırırdı → geçersizken gönderilmez
  const [d1Gecerli, setD1Gecerli] = useState(true)
  const [d2Gecerli, setD2Gecerli] = useState(true)
  const [secili, setSecili] = useState<Set<string>>(() => new Set(mevcut?.op === 'in' ? mevcut.degerler : []))
  const [bosSecili, setBosSecili] = useState(mevcut?.op === 'in' ? !!mevcut.bos : false)
  const [ara, setAra] = useState('')
  const [liste, setListe] = useState<DegerListesi | null>(null)
  const [dagilim, setDagilim] = useState<SayiDagilimi | null>(null)
  const [hata, setHata] = useState(false)
  const id = useId()
  const listeKipi = op === 'in' && !sayisal && !tarih
  const kurYok = ft === 'para' && op === 'in'

  // değer listesi / dağılım sunucudan; arama 250 ms bekler
  useEffect(() => {
    if (tarih) return
    const ac = new AbortController()
    const t = setTimeout(
      () => {
        degerYukle(sutun.anahtar, sayisal ? '' : ara, digerTf, ac.signal).then(
          (raw) => {
            if (ac.signal.aborted) return
            setHata(false)
            if (sayisal) setDagilim(parseSayiDagilimi(raw))
            else setListe(parseDegerListesi(raw))
          },
          (e: unknown) => {
            if (!ac.signal.aborted && !(e instanceof DOMException && e.name === 'AbortError')) setHata(true)
          },
        )
      },
      ara ? 250 : 0,
    )
    return () => {
      clearTimeout(t)
      ac.abort()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ara, sutun.anahtar, digerTf.join('&')])

  function sonuc(): TabloFiltresi | null {
    const a = sutun.anahtar
    if (listeKipi || kurYok) {
      const degerler = kurYok ? [KUR_YOK] : [...secili]
      if (!degerler.length && !bosSecili) return null
      return bosSecili && !kurYok ? { anahtar: a, op: 'in', degerler, bos: true } : { anahtar: a, op: 'in', degerler }
    }
    if (op === 'bos' || op === 'dolu' || op in goreli) return { anahtar: a, op, degerler: [] }
    const v1 = sayisal ? sayiGirdisi(d1) : d1.trim()
    if (!v1) return null
    if (op === 'arasinda') {
      const v2 = sayisal ? sayiGirdisi(d2) : d2.trim()
      return v2 ? { anahtar: a, op, degerler: [v1, v2] } : null
    }
    return { anahtar: a, op, degerler: [v1] }
  }

  const girdiGorunur = !listeKipi && !kurYok && !(op === 'bos' || op === 'dolu' || op in goreli)
  const tarihGecersiz = tarih && girdiGorunur && (!d1Gecerli || (op === 'arasinda' && !d2Gecerli))

  function gonder(e?: FormEvent) {
    e?.preventDefault()
    if (tarihGecersiz) return
    onUygula(sonuc())
  }
  const hazir = sonuc()
  const seciliSayi = liste && listeKipi ? [...secili].reduce((n, v) => n + (liste.degerler.find((x) => x.deger === v)?.sayi ?? 0), 0) + (bosSecili ? (liste.bos ?? 0) : 0) : null

  return (
    <Katman etiket={`${sutun.ad} filtresi`} konum={konum} onKapat={onKapat}>
      <form className="dui-tf-pencere dui-tf-pencere--bolmeli" onSubmit={gonder}>
        <div className="dui-tf-pencere__bas">
          <span className="dui-tf-pencere__ad">{sutun.ad}</span>
          <span className="dui-tf-pencere__tur">{TUR_AD[sutun.tur]}</span>
          <button type="button" className="dui-pop__close" aria-label="Kapat" onClick={onKapat}>
            <Icon name="x" />
          </button>
        </div>
        <div className="dui-tf-pencere__govde">
          {kosullar && (
            <label className="dui-tf-alan">
              <select aria-label="Koşul" value={op in goreli ? 'arasinda' : op} onChange={(e) => setOp(e.target.value as FiltreOp)} className="dui-tf-select">
                {kosullar.map((k) => (
                  <option key={k.op} value={k.op}>
                    {k.ad}
                  </option>
                ))}
              </select>
            </label>
          )}

          {listeKipi && (
            <>
              <input type="search" aria-label="Değer ara" placeholder="Değer ara" className="dui-tf-input" value={ara} onChange={(e) => setAra(e.target.value)} />
              <div className="dui-tf-pencere__arac">
                <button type="button" className="dui-tf-link" onClick={() => setSecili(new Set(liste?.degerler.map((x) => x.deger) ?? []))}>
                  Tümünü seç
                </button>
                {' · '}
                <button
                  type="button"
                  className="dui-tf-link"
                  onClick={() => {
                    setSecili(new Set())
                    setBosSecili(false)
                  }}
                >
                  Hiçbiri
                </button>
                {liste && <span className="dui-tf-pencere__not">{fmtInt(liste.toplamFarkli ?? liste.degerler.length)} değer · en sık önce</span>}
              </div>
              <ul className="dui-tf-degerler" aria-label="Değerler">
                {hata && <li className="dui-tf-pencere__not">Değerler alınamadı</li>}
                {!liste && !hata && <li className="dui-tf-pencere__not">yükleniyor</li>}
                {liste?.degerler.map((v) => (
                  <li key={v.deger}>
                    <label className="dui-tf-deger">
                      <input
                        type="checkbox"
                        checked={secili.has(v.deger)}
                        onChange={() =>
                          setSecili((p) => {
                            const n = new Set(p)
                            if (n.has(v.deger)) n.delete(v.deger)
                            else n.add(v.deger)
                            return n
                          })
                        }
                      />
                      <Vurgulu metin={v.ad ?? (sutun.tur === 'durum' ? (sutun.etiketler?.[v.deger] ?? durumEtiketi(sutun.anahtar, v.deger)) : v.deger)} ara={ara} />
                      <span className="dui-num dui-tf-deger__sayi">{fmtInt(v.sayi) ?? 'veri yok'}</span>
                    </label>
                  </li>
                ))}
                {liste && liste.bos !== null && liste.bos > 0 && (
                  <li>
                    <label className="dui-tf-deger">
                      <input type="checkbox" checked={bosSecili} onChange={() => setBosSecili((b) => !b)} />
                      <span className="dui-tf-deger__bos">(boş)</span>
                      <span className="dui-num dui-tf-deger__sayi">{fmtInt(liste.bos)}</span>
                    </label>
                  </li>
                )}
                {liste?.kesik && (
                  <li className="dui-tf-pencere__not">
                    + {fmtInt(Math.max(0, (liste.toplamFarkli ?? 0) - liste.degerler.length))} değer · aramayla daraltın
                  </li>
                )}
              </ul>
              <p className="dui-tf-pencere__not">Liste ve sayılar sunucuda; Süzgeç ve diğer tablo filtreleri uygulanmış. Yalnız yetkinizdeki değerler gelir.</p>
            </>
          )}

          {!listeKipi && !kurYok && !(op === 'bos' || op === 'dolu' || op in goreli) && (
            <div className="dui-tf-pencere__girdi">
              {tarih ? (
                <DateRange
                  satirIci
                  kip={op === 'arasinda' ? 'aralik' : 'tek'}
                  id={`${id}-d1`}
                  etiketler={{ bas: op === 'arasinda' ? 'Başlangıç' : 'Değer', bit: 'Bitiş' }}
                  girdiSinifi="dui-tf-input dui-num"
                  bas={d1}
                  onBas={setD1}
                  onBasGecerlilik={setD1Gecerli}
                  bit={d2}
                  onBit={setD2}
                  onBitGecerlilik={setD2Gecerli}
                />
              ) : (
                <>
                  <input
                    id={`${id}-d1`}
                    aria-label={op === 'arasinda' ? 'Başlangıç' : 'Değer'}
                    className="dui-tf-input dui-num"
                    type="text"
                    inputMode={sayisal ? 'decimal' : undefined}
                    value={d1}
                    onChange={(e) => setD1(e.target.value)}
                  />
                  {op === 'arasinda' && (
                    <>
                      <span aria-hidden="true">–</span>
                      <input aria-label="Bitiş" className="dui-tf-input dui-num" type="text" inputMode={sayisal ? 'decimal' : undefined} value={d2} onChange={(e) => setD2(e.target.value)} />
                    </>
                  )}
                </>
              )}
              {ft === 'para' && <span className="dui-tf-pencere__not">TL</span>}
            </div>
          )}
          {ft === 'metin' && (op === 'icerir' || op === 'baslar') && (
            <p className="dui-tf-pencere__not">Büyük-küçük harf ve Türkçe karakter fark etmez.</p>
          )}

          {sayisal && (
            <div className="dui-tf-hazir" aria-label="Hızlı aralıklar">
              {dagilim?.esikler.map((e) => (
                <button
                  key={e}
                  type="button"
                  className="dui-tf-hazir__btn dui-num"
                  aria-pressed={op === 'gt' && sayiGirdisi(d1) === String(e)}
                  onClick={() => {
                    setOp('gt')
                    setD1(String(e))
                  }}
                >
                  {`> ${sayiMetni(String(e))}`}
                </button>
              ))}
              {dagilim && dagilim.ceyrekler.length === 3 && (
                <>
                  <span className="dui-tf-pencere__not">veriden · çeyrekler</span>
                  {[[null, dagilim.ceyrekler[0]], [dagilim.ceyrekler[0], dagilim.ceyrekler[1]], [dagilim.ceyrekler[1], dagilim.ceyrekler[2]], [dagilim.ceyrekler[2], null]].map(([a, b], i) => (
                    <button
                      key={i}
                      type="button"
                      className="dui-tf-hazir__btn dui-num"
                      onClick={() => {
                        if (a === null || a === undefined) {
                          setOp('le')
                          setD1(String(b))
                        } else if (b === null || b === undefined) {
                          setOp('gt')
                          setD1(String(a))
                        } else {
                          setOp('arasinda')
                          setD1(String(a))
                          setD2(String(b))
                        }
                      }}
                    >
                      {a === null || a === undefined ? `≤ ${sayiMetni(String(b))}` : b === null || b === undefined ? `> ${sayiMetni(String(a))}` : `${sayiMetni(String(a))} – ${sayiMetni(String(b))}`}
                    </button>
                  ))}
                </>
              )}
              {hata && <span className="dui-tf-pencere__not">Dağılım alınamadı</span>}
            </div>
          )}
          {ft === 'para' && (
            <>
              <label className="dui-tf-deger">
                <input type="checkbox" checked={kurYok} onChange={() => setOp(kurYok ? 'gt' : 'in')} />
                <span>{KUR_YOK}</span>
                <span className="dui-tf-pencere__not">tutarı hesaplanamayan</span>
              </label>
              <p className="dui-tf-pencere__not">
                TL karşılığı{sutun.kural ? `: ${sutun.kural}` : ''}. Kuru olmayan satır hiçbir tutar koşuluna girmez; “{KUR_YOK}” ayrıca seçilir.
              </p>
            </>
          )}

          {tarih && (
            <>
              <div className="dui-tf-hazir" aria-label="Hazır aralıklar">
                {Object.entries(goreli).filter(([k]) => k !== 'termin_gecmis' || sutun.termin === true).map(([k, ad]) => (
                  <button key={k} type="button" className="dui-tf-hazir__btn" aria-pressed={op === k} onClick={() => setOp(k as FiltreOp)}>
                    {ad}
                  </button>
                ))}
              </div>
              <p className="dui-tf-pencere__not">Hazır aralıklar veri tarihine göre (son içeri aktarma); görünüme kayan tarih olarak kaydedilir.</p>
            </>
          )}

          {sutun.kural && ft !== 'para' && <p className="dui-tf-pencere__not">{sutun.kural}</p>}
        </div>
        <div className="dui-tf-pencere__alt">
          {listeKipi && seciliSayi !== null && (secili.size > 0 || bosSecili) && (
            <span className="dui-tf-pencere__not">
              {secili.size + (bosSecili ? 1 : 0)} seçili · <span className="dui-num">{fmtInt(seciliSayi)}</span> satır
            </span>
          )}
          {terfi && hazir && hazir.op === 'in' && (
            <button type="button" className="dui-tf-link" onClick={() => terfi(hazir)}>
              Tüm sayfaya uygula
            </button>
          )}
          <button type="button" className="dui-btn dui-btn--ghost" onClick={() => onUygula(null)}>
            Temizle
          </button>
          <button type="submit" className="dui-btn dui-btn--primary" disabled={tarihGecersiz} title={tarihGecersiz ? 'Geçersiz tarih (GG.AA.YYYY)' : undefined}>
            Uygula
          </button>
        </div>
      </form>
    </Katman>
  )
}

const TUR_AD: Record<KatalogSutun['tur'], string> = {
  metin: 'metin · liste',
  sayi: 'sayı',
  para: 'tutar',
  tutar: 'tutar',
  kod: 'kod · liste',
  not: 'not · metin',
  tarih: 'tarih',
  durum: 'durum',
  evet_hayir: 'evet / hayır',
}

function Vurgulu({ metin, ara }: { metin: string; ara: string }) {
  const q = katla(ara.trim())
  if (!q) return <span className="dui-tf-deger__ad">{metin}</span>
  // katla uzunluğu korumayabilir (İ→i\u0307): yalnız uzunluk eşitse vurgula, değilse düz yaz
  const k = katla(metin)
  const i = k.length === metin.length ? k.indexOf(q) : -1
  if (i < 0) return <span className="dui-tf-deger__ad">{metin}</span>
  return (
    <span className="dui-tf-deger__ad">
      {metin.slice(0, i)}
      <mark>{metin.slice(i, i + q.length)}</mark>
      {metin.slice(i + q.length)}
    </span>
  )
}

// ── + Filtre ekle: gruplu, aranır alan listesi (gizli sütunlar dahil) ────────────────────────────────

function gruplu(k: Katalog, q: string): { grup: string; ad: string; sutunlar: KatalogSutun[] }[] {
  const w = katla(q).split(/\s+/).filter(Boolean)
  const uy = (s: KatalogSutun) => {
    const l = katla(`${s.ad} ${s.kaynakBaslik ?? ''}`)
    return w.every((x) => l.includes(x))
  }
  const sira = [...k.gruplar.map((g) => g.anahtar), ...k.sutunlar.map((s) => s.grup)]
  const gor = [...new Set(sira)]
  return gor
    .map((g) => ({ grup: g, ad: k.gruplar.find((x) => x.anahtar === g)?.ad ?? g, sutunlar: k.sutunlar.filter((s) => s.grup === g && uy(s)) }))
    .filter((g) => g.sutunlar.length > 0)
}

function AlanListesi({
  katalog,
  baslik,
  konum,
  gorunen,
  filtreli,
  onSec,
  onKapat,
}: {
  katalog: Katalog
  baslik: string
  konum: { x: number; y: number } | null
  gorunen: string[]
  filtreli: Map<string, TabloFiltresi>
  onSec: (s: KatalogSutun) => void
  onKapat: () => void
}) {
  const [q, setQ] = useState('')
  const gr = gruplu({ ...katalog, sutunlar: katalog.sutunlar.filter((s) => s.filtrelenir) }, q)
  // Tur 39: kutu sıkı — grup adı yalnız birden çok grup varken ve arama yokken, küçük ara etiket olarak
  const grupAdi = gr.length > 1 && !q.trim()
  return (
    <Katman etiket={baslik} konum={konum} genislik={280} onKapat={onKapat}>
      <div className="dui-tf-pencere dui-tf-pencere--sik">
        <input type="search" aria-label="Alan ara" placeholder="Alan ara" className="dui-tf-input" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="dui-tf-gruplar">
          {gr.map((g) => (
            <section key={g.grup} className="dui-tf-grup" aria-label={g.ad}>
              {grupAdi && <span className="dui-tf-grup__ad dui-tf-grup__ad--ara">{g.ad}</span>}
              {g.sutunlar.map((s) => (
                <button key={s.anahtar} type="button" className="dui-tf-alanbtn" disabled={s.veriYok} title={s.veriYok ? 'bu sütunda veri yok' : undefined} onClick={() => onSec(s)}>
                  <span>{s.ad}</span>
                  {s.kaynakBaslik && s.kaynakBaslik !== s.ad && <span className="dui-tf-pencere__not">dosyada: {s.kaynakBaslik}</span>}
                  {!gorunen.includes(s.anahtar) && <span className="dui-tf-pencere__not">gizli</span>}
                  {filtreli.has(s.anahtar) && <span className="dui-tf-pencere__not">filtre var</span>}
                  {s.veriYok && <span className="dui-tf-pencere__not">veri yok</span>}
                </button>
              ))}
            </section>
          ))}
          {gr.length === 0 && <p className="dui-tf-pencere__not">Eşleşen alan yok</p>}
        </div>
      </div>
    </Katman>
  )
}

// ── Sütun seçici ────────────────────────────────────────────────────────────────────────────────────

function SutunSecici({ d, onKapat }: { d: TabloFiltreDenetimi; onKapat: () => void }) {
  const [q, setQ] = useState('')
  const [surukle, setSurukle] = useState<string | null>(null)
  const k = d.katalog
  const ilk = k.sutunlar[0]!.anahtar
  const gorunen = d.sutunlar
  const byKey = new Map(k.sutunlar.map((s) => [s.anahtar, s]))
  const fset = new Set(d.filtreler.map((f) => f.anahtar))
  const gr = gruplu(k, q)

  function degistir(a: string) {
    if (a === ilk) return
    d.onSutunlar(gorunen.includes(a) ? gorunen.filter((x) => x !== a) : [...gorunen, a])
  }
  function tasi(a: string, hedef: number) {
    const i = gorunen.indexOf(a)
    if (i <= 0 || hedef < 1 || hedef >= gorunen.length) return
    const n = gorunen.filter((x) => x !== a)
    n.splice(hedef, 0, a)
    d.onSutunlar(n)
  }
  function grubuSec(g: string) {
    const ek = k.sutunlar.filter((s) => s.grup === g && !gorunen.includes(s.anahtar)).map((s) => s.anahtar)
    d.onSutunlar([...gorunen, ...ek])
  }

  return (
    <Katman etiket="Sütunlar" konum={null} onKapat={onKapat} sinif="dui-tf-secici">
      <div className="dui-tf-pencere dui-tf-pencere--bolmeli">
        <div className="dui-tf-pencere__bas">
          <span className="dui-tf-pencere__ad">Sütunlar</span>
          <span className="dui-num dui-tf-pencere__tur">{`${gorunen.length} / ${k.sutunlar.length} sütun`}</span>
          <button type="button" className="dui-pop__close" aria-label="Kapat" onClick={onKapat}>
            <Icon name="x" />
          </button>
        </div>
        <div className="dui-tf-pencere__govde">
          {d.hazirSetler && d.hazirSetler.length > 0 && (
            <div className="dui-tf-hazir" aria-label="Hazır setler">
              {d.hazirSetler.map((h) => (
                <button key={h.ad} type="button" className="dui-tf-hazir__btn" onClick={() => d.onSutunlar(hazirSetSutunlari(h, k))}>
                  {h.ad}
                </button>
              ))}
            </div>
          )}
          <input type="search" aria-label="Sütun ara" placeholder="Sütun ara" className="dui-tf-input" value={q} onChange={(e) => setQ(e.target.value)} />
          {!q && (
            <section className="dui-tf-grup" aria-label="Görünen sütunlar">
              <h4 className="dui-tf-grup__ad">Görünen · sürükleyerek sıralayın</h4>
              <ol className="dui-tf-sira">
                {gorunen.map((a, i) => {
                  const s = byKey.get(a)
                  if (!s) return null
                  const sabit = a === ilk
                  return (
                    <li
                      key={a}
                      className={surukle === a ? 'dui-tf-sira__ogesi dui-tf-sira__ogesi--surukle' : 'dui-tf-sira__ogesi'}
                      draggable={!sabit}
                      onDragStart={() => setSurukle(a)}
                      onDragEnd={() => setSurukle(null)}
                      onDragOver={(e) => {
                        if (surukle && !sabit) e.preventDefault()
                      }}
                      onDrop={(e) => {
                        e.preventDefault()
                        if (surukle) tasi(surukle, i)
                        setSurukle(null)
                      }}
                    >
                      <Icon name={sabit ? 'lock' : 'grip-vertical'} size={14} className="dui-muted-icon" />
                      <span className="dui-tf-sira__ad">{s.ad}</span>
                      {sabit ? (
                        <span className="dui-tf-pencere__not">sabit · taşınmaz</span>
                      ) : (
                        <>
                          <button type="button" className="dui-tf-ok" aria-label={`${s.ad} yukarı`} disabled={i <= 1} onClick={() => tasi(a, i - 1)}>
                            <Icon name="chevron-up" size={14} />
                          </button>
                          <button type="button" className="dui-tf-ok" aria-label={`${s.ad} aşağı`} disabled={i >= gorunen.length - 1} onClick={() => tasi(a, i + 1)}>
                            <Icon name="chevron-down" size={14} />
                          </button>
                        </>
                      )}
                    </li>
                  )
                })}
              </ol>
            </section>
          )}
          <div className="dui-tf-gruplar">
            {gr.map((g) => (
              <section key={g.grup} className="dui-tf-grup" aria-label={g.ad}>
                <h4 className="dui-tf-grup__ad">
                  {g.ad}
                  <button type="button" className="dui-tf-link" onClick={() => grubuSec(g.grup)}>
                    Grubu seç
                  </button>
                </h4>
                {g.sutunlar.map((s) => (
                  <label key={s.anahtar} className="dui-tf-deger">
                    <input type="checkbox" aria-label={s.ad} checked={gorunen.includes(s.anahtar)} disabled={s.anahtar === ilk} onChange={() => degistir(s.anahtar)} />
                    <span className="dui-tf-deger__ad" aria-hidden="true">
                      {s.ad}
                    </span>
                    {s.anahtar === ilk && <span className="dui-tf-pencere__not">sabit</span>}
                    {s.veriYok && <span className="dui-tf-pencere__not">veri yok</span>}
                    {!gorunen.includes(s.anahtar) && fset.has(s.anahtar) && <span className="dui-tf-pencere__not">filtre geçerli</span>}
                  </label>
                ))}
              </section>
            ))}
          </div>
        </div>
        <div className="dui-tf-pencere__alt">
          <button type="button" className="dui-btn dui-btn--ghost" onClick={() => d.onSutunlar(varsayilanSutunlar(k))}>
            Varsayılana dön
          </button>
          <button type="button" className="dui-btn dui-btn--primary" onClick={onKapat}>
            Bitti
          </button>
        </div>
      </div>
    </Katman>
  )
}

// ── Telefon: "Filtre N" → sütun listesi → tek sütun sayfası ──────────────────────────────────────────

/** Tur 86: sıkı rapor çatısında araçlar kapalıyken de DOM'da kalır (arama kutusu buraya taşınmış olur); diğer ekranlarda sarmalamaz. */
function DahaPaneli({ siki, acik, children }: { siki: boolean; acik: boolean; children: ReactNode }) {
  if (!siki) return <>{children}</>
  return (
    <div className="dui-cati__daha" hidden={!acik}>
      {children}
    </div>
  )
}

function TelefonFiltre({
  d,
  byKey,
  goreli,
  segmentler = [],
  onSutun,
  onKapat,
}: {
  d: TabloFiltreDenetimi
  byKey: Map<string, KatalogSutun>
  goreli: Record<string, string>
  segmentler?: TelefonSegment[]
  onSutun: (s: KatalogSutun) => void
  onKapat: () => void
}) {
  const fMap = new Map(d.filtreler.map((f) => [f.anahtar, f]))
  const satir = d.ozetBekliyor ? null : fmtInt(d.ozet?.satir)
  const temizle = () => {
    segmentler.forEach((s) => s.onChange(s.options[0]!.value))
    d.onFiltreler([])
  }
  const sira = [...d.sutunlar.map((a) => byKey.get(a)).filter((s): s is KatalogSutun => !!s), ...d.katalog.sutunlar.filter((s) => !d.sutunlar.includes(s.anahtar))].filter(
    (s) => s.filtrelenir,
  )
  return (
    <Katman etiket="Filtre" konum={null} onKapat={onKapat}>
      <div className="dui-tf-pencere dui-tf-pencere--bolmeli">
        <div className="dui-tf-pencere__bas">
          <span className="dui-tf-pencere__ad">Filtre</span>
          <button type="button" className="dui-tel-temizle" data-testid="telefon-filtre-temizle" onClick={temizle}>
            Temizle
          </button>
          <button type="button" className="dui-pop__close" aria-label="Kapat" onClick={onKapat}>
            <Icon name="x" />
          </button>
        </div>
        <div className="dui-tf-pencere__govde">
          <TelefonSegmentGrubu segmentler={segmentler} />
          <ul className="dui-tf-telefon-liste">
            {sira.map((s) => {
              const f = fMap.get(s.anahtar)
              return (
                <li key={s.anahtar}>
                  <button type="button" className="dui-tf-alanbtn" disabled={s.veriYok} onClick={() => onSutun(s)}>
                    <span>{s.ad}</span>
                    <span className="dui-tf-pencere__not">{s.veriYok ? 'veri yok' : f ? filtreEtiketi(f, s, goreli).slice(s.ad.length).replace(/^:\s*/, '') : 'tümü'}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
        <div className="dui-tf-pencere__alt">
          <button type="button" className="dui-btn dui-btn--primary dui-tel-goster" data-testid="telefon-filtre-goster" onClick={onKapat}>
            {satir ? `${satir} kaydı göster` : 'Sonuçları göster'}
          </button>
        </div>
      </div>
    </Katman>
  )
}

/** Tur 86: Filtre alt sayfasının hızlı süzgeçleri; değer değişince sayfanın kendi durumu değişir (Segmented ile aynı). */
function TelefonSegmentGrubu({ segmentler }: { segmentler: TelefonSegment[] }) {
  return (
    <>
      {segmentler.map((s) =>
        segmentTekSatiraSigar(s.options) ? (
          <div key={s.id} role="group" aria-label={s.label} className="dui-tel-segment" data-testid="telefon-segment">
            <div className="dui-tel-segment__ad">{s.label}</div>
            <div className="dui-tel-segment__izgara">
              {s.options.map((o) => (
                <button key={o.value} type="button" className="dui-tel-secenek" aria-pressed={o.value === s.value} disabled={o.disabled} title={o.disabled ? o.reason : undefined} onClick={() => s.onChange(o.value)}>
                  {o.label}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <TelefonSegmentSecici key={s.id} s={s} />
        ),
      )}
    </>
  )
}

/**
 * Tur 88-A (ekran kuralı A4): seçenek kümesi 360 px'te tek satıra sığıyorsa düğme satırı kalır, sığmıyorsa tek satır
 * seçiciye iner ("Para birimi: Tümü ▾"). Ölçü: en dar telefonda (360) pencere içi ~280 px; harf ~8 px, düğme payı 24 px.
 */
export function segmentTekSatiraSigar(options: readonly { label: string }[]): boolean {
  if (options.length > 4) return false
  return options.reduce((t, o) => t + [...o.label].length * 8 + 24, 0) <= 280
}

/** Filtre penceresinin içinde açılan liste (alt sayfa açılmaz: pencerenin dışına tık pencereyi kapatırdı). */
function TelefonSegmentSecici({ s }: { s: TelefonSegment }) {
  const [acik, setAcik] = useState(false)
  const id = useId()
  const secili = s.options.find((o) => o.value === s.value) ?? s.options[0]
  return (
    <div role="group" aria-label={s.label} className="dui-tel-segment" data-testid="telefon-segment">
      <button type="button" className="dui-tel-secici" aria-expanded={acik} aria-controls={id} onClick={() => setAcik((a) => !a)}>
        <span className="dui-tel-secici__metin">{`${s.label}: ${secili?.label ?? ''}`}</span>
        <Icon name={acik ? 'chevron-up' : 'chevron-down'} size={18} />
      </button>
      {acik && (
        <div id={id} className="dui-tel-secici__liste">
          {s.options.map((o) => (
            <button
              key={o.value}
              type="button"
              className="dui-tel-secici__oge"
              aria-pressed={o.value === s.value}
              aria-current={o.value === s.value ? 'true' : undefined}
              disabled={o.disabled}
              title={o.disabled ? o.reason : undefined}
              onClick={() => {
                s.onChange(o.value)
                setAcik(false)
              }}
            >
              {o.label}
              {o.disabled && o.reason ? <span className="dui-tel-secici__neden">{o.reason}</span> : null}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Tablo çizilmeden (yükleniyor, hata) açılan Filtre sayfası: yalnız hızlı süzgeçler; sayı bilinmediğinden "Sonuçları göster". */
export function TelefonFiltreSayfasi({ segmentler, onKapat }: { segmentler: TelefonSegment[]; onKapat: () => void }) {
  return (
    <Katman etiket="Filtre" konum={null} onKapat={onKapat}>
      <div className="dui-tf-pencere dui-tf-pencere--bolmeli">
        <div className="dui-tf-pencere__bas">
          <span className="dui-tf-pencere__ad">Filtre</span>
          <button type="button" className="dui-tel-temizle" onClick={() => segmentler.forEach((s) => s.onChange(s.options[0]!.value))}>
            Temizle
          </button>
          <button type="button" className="dui-pop__close" aria-label="Kapat" onClick={onKapat}>
            <Icon name="x" />
          </button>
        </div>
        <div className="dui-tf-pencere__govde">
          <TelefonSegmentGrubu segmentler={segmentler} />
        </div>
        <div className="dui-tf-pencere__alt">
          <button type="button" className="dui-btn dui-btn--primary dui-tel-goster" onClick={onKapat}>
            Sonuçları göster
          </button>
        </div>
      </div>
    </Katman>
  )
}

// ── İstemci tablosu (tam veri istemcide: çekmece listesi, küçük tablo) ─────────────────────────────────────────────
// Sunucu kataloğu/uç yok: katalog sütun tanımından, süzme + değer listesi + sonuç satırı `tabloKurali` istemci kuralıyla
// (sunucu `tablo_filtre` ile aynı anlam). Sayfalı listede filtre ve değer listesi eldeki 20 satırda DEĞİL, listenin
// tamamında çalışır: önce `tumunuYukle`, sonra hesap.

export interface IstemciFiltreSutunu<T> extends IstemciSutunTanimi {
  deger: (row: T) => unknown
  /** para sütunu: satırın kuru yok (hiçbir tutar koşuluna girmez, "(kur yok)" kovası) */
  kurYok?: (row: T) => boolean
  /** durum kodu → okunur ad (değer listesinde) */
  etiketler?: Readonly<Record<string, string>>
}

export interface IstemciTabloFiltresiAyari<T> {
  tablo: string
  rows: readonly T[]
  sutunlar: readonly IstemciFiltreSutunu<T>[]
  /** eldeki satırlar listenin tamamı mı; değilse filtre/değer listesi önce `tumunuYukle` ister */
  tamYuklu?: boolean
  tumunuYukle?: () => void
  /** göreli tarih referansı (veri tarihi, YYYY-AA-GG); yoksa bugün */
  ref?: string
  /** listenin gerçek toplamı (sonuç satırının paydası); yoksa eldeki satır */
  toplamSatir?: number | null
  /** sonuç satırı toplamı: para sütununun anahtarı (kursuz satır toplama girmez) */
  toplamSutunu?: string
  /** toplam yerine yazılacak metin (tutarı olmayan tablo) */
  toplamMetni?: string
  /** sonuç satırı (i) kuralı */
  kural?: string
}

const ISTEMCI_KURAL = 'satır = tablo filtresi uygulanmış; toplam satır = listenin tümü; süzme listenin tamamında'

/** Çağıran `FiltreliTablo`'ya `denetim`i verir, tabloya `suzulmus` satırları ve `gorunen` sütunları çizer. */
export function useIstemciTabloFiltresi<T>(a: IstemciTabloFiltresiAyari<T>) {
  const imza = a.sutunlar.map((s) => `${s.anahtar}\u0001${s.ad}\u0001${s.tur}\u0001${s.filtrelenir}\u0001${s.gorunur}\u0001${s.veriYok}`).join('\u0002')
  // sütun tanımı her çizimde yeni dizi olabilir: katalog ve okuyucu yalnız tanım DEĞİŞİNCE yenilenir (pencere korunur)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const katalog = useMemo(() => istemciKatalogu(a.tablo, a.sutunlar), [a.tablo, imza])
  const [filtreler, setFiltreler] = useState<TabloFiltresi[]>([])
  const [secim, setSecim] = useState<string[] | null>(null)
  const gorunen = useMemo(() => {
    const gecerli = new Set(katalog.sutunlar.map((s) => s.anahtar))
    const v = secim?.filter((k) => gecerli.has(k))
    return v && v.length ? v : varsayilanSutunlar(katalog)
  }, [secim, katalog])

  const tamYuklu = a.tamYuklu ?? true
  const oku: TfOkuyucu<T> = useMemo(() => {
    const by = new Map(a.sutunlar.map((s) => [s.anahtar, s]))
    return { deger: (r, k) => by.get(k)?.deger(r), kurYok: (r, k) => by.get(k)?.kurYok?.(r) ?? false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [imza])

  const { kosullar } = useMemo(() => tfKosullari(katalog, filtreler, a.ref), [katalog, filtreler, a.ref])
  const suzulmus = useMemo(() => (kosullar.length ? tfSuz(a.rows, kosullar, oku) : a.rows), [a.rows, kosullar, oku])

  // Son değerler (değer listesi isteği çizimden sonra çalışır): çizimde değil, etkide güncellenir
  const canli = useRef({ sutunlar: a.sutunlar, rows: a.rows, oku, tamYuklu, tumunuYukle: a.tumunuYukle })
  const bekleyen = useRef<(() => void)[]>([])
  useLayoutEffect(() => {
    canli.current = { sutunlar: a.sutunlar, rows: a.rows, oku, tamYuklu, tumunuYukle: a.tumunuYukle }
    // Değer listesi listenin tamamından: tam yüklenince bekleyenler çözülür
    if (tamYuklu && bekleyen.current.length) {
      const b = bekleyen.current
      bekleyen.current = []
      b.forEach((f) => f())
    }
  })

  // Filtre var, liste eksik: tümünü iste (çekmece "20 / 37": filtre 200 satırın hepsinde)
  const aktif = filtreler.length > 0
  useEffect(() => {
    if (aktif && !tamYuklu) canli.current.tumunuYukle?.()
  }, [aktif, tamYuklu])

  const degerYukle = useMemo(
    () =>
      async (anahtar: string, ara: string, digerTf: string[], signal: AbortSignal): Promise<unknown> => {
        if (!canli.current.tamYuklu) {
          canli.current.tumunuYukle?.()
          await new Promise<void>((res, rej) => {
            bekleyen.current.push(res)
            signal.addEventListener('abort', () => rej(new DOMException('iptal', 'AbortError')), { once: true })
          })
        }
        const c = canli.current
        const s = c.sutunlar.find((x) => x.anahtar === anahtar)
        if (!s) return null
        const diger = digerTf.map(parseTf).filter((f): f is TabloFiltresi => f !== null)
        const rows = tfSuz(c.rows, tfKosullari(katalog, diger, a.ref).kosullar, c.oku, anahtar)
        return tfDegerListesi(s, rows.map((r) => [s.deger(r), s.kurYok?.(r)] as const), ara || undefined, s.etiketler)
      },
    [katalog, a.ref],
  )

  const ozet: TabloOzeti = useMemo(() => {
    let toplamTry: number | null = null
    let n: number | null = null
    let ky = 0
    const ts = a.toplamSutunu ? a.sutunlar.find((s) => s.anahtar === a.toplamSutunu) : undefined
    if (ts) {
      let t = 0
      let say = 0
      for (const r of suzulmus) {
        if (ts.kurYok?.(r)) {
          ky++
          continue
        }
        const x = tfSayi(ts.deger(r))
        if (x !== null) {
          t += x
          say++
        }
      }
      toplamTry = say ? Math.round(t * 100) / 100 : null
      n = say
    }
    const kural = [a.kural ?? ISTEMCI_KURAL, ts ? `toplam = filtreli satırların TL karşılığı; kuru olmayan ${ky} satır toplama girmedi` : null].filter(Boolean).join('; ')
    return {
      satir: aktif && !tamYuklu ? null : suzulmus.length,
      toplamSatir: a.toplamSatir ?? a.rows.length,
      toplamTry,
      kural,
      n,
      // Tur 63-A: toplanacak sütun da tablo metni de yoksa toplam parçası yazılmaz ('' — "toplam veri yok" değil)
      ...(!ts ? { toplamMetni: a.toplamMetni || '' } : {}),
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [suzulmus, aktif, tamYuklu, a.toplamSatir, a.rows.length, a.toplamSutunu, a.toplamMetni, a.kural, imza])

  const denetim: TabloFiltreDenetimi = {
    katalog,
    filtreler,
    onFiltreler: setFiltreler,
    sutunlar: gorunen,
    onSutunlar: setSecim,
    degerYukle,
    ozet,
    ozetBekliyor: aktif && !tamYuklu,
  }
  return { katalog, filtreler, setFiltreler, gorunen, suzulmus, bekliyor: aktif && !tamYuklu, denetim }
}
