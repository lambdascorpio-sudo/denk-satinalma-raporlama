/**
 * Raporlar 2/3 (Mesaj 28 karar 4, 9, 10) — hazır rapor sayfası. Mesaj 35 (Tur 46-C): yoğunluk belirteçleri.
 * Okuma sırası: soru (+ "hazır rapor" etiketi) → kapsam çipleri (kabuğun süzgeç çubuğu) → başlık boyunda tek cümle cevap →
 * tek KPI şeridi (her biri (i) kural + kayıt sayısı) → tablo (gruplu, sabit başlık + ilk sütun; grafik "Grafik" düğmesinde)
 * → Dayanak çipleri + tam metin. Yoğunluk Sıkı (varsayılan) / Rahat — seçim KİŞİYE (bu tarayıcıda, kullanıcı adıyla
 * anahtarlı), tüm raporlar için. Excel sunucunun .xlsx'i; Yazdır = A4 yatay, ölçeksiz (Tur 88-P: gövde 9 pt, ui/print.css);
 * dönem özetinde baskının ilk sayfası yönetici özeti (YoneticiOzeti.tsx, yalnız baskıda).
 * Telefonda kart düzeni; okunur, yıldızlanır, indirilir; düzenleme masaüstünde. Zamanla (Rapor 3/3) masaüstünde; hazır
 * rapor herkesin kütüphanesinde olduğu için "Paylaş" yalnız kayıtlı raporda (Raporlarım).
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { apiGet, buildUrl } from '../../api/client'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useApiGet, useApiGetWithBasis } from '../../api/query'
import { useCurrentUser } from '../../auth/MeContext'
import { baskiOneki } from '../../auth/session'
import { useDrawerStack } from '../../drawer/drawerState'
import { hazirAralikBildir } from '../../drawer/cekmeceYoneticisi'
import { errorText } from '../../components/ErrorBox'
import { indir } from '../../components/indirme'
import { useExcelAcik, useRaporIzinleri } from '../../auth/yetki'
import { useFilters, useTesisListesi } from '../../shell/filters'
import { dataYears, parseCompanies } from '../../shell/FilterBar'
import { suzgecEtiketleri, tesisSuzgeciVar } from './paylasim'
import { ACTIONS, Bilgi, Pagination, Segmented, Button, Card, CatiNotu, Checkbox, MoreMenu, SelectionBar, DensityProvider, DensityToggle, EmptyState, EntityLink, ErrorState, EylemCubugu, GroupTable, HBar, LineChart, MetricStrip, NoticeCard, PageFrame, RaporCercevesi, RaporSayfalama, Skeleton, TekSatirMetin, TonDeger, fmtInt, useMedia, useRaporSayfasi, MQ_NAV_BOTTOM, MQ_PHONE, type Column, type RaporIzinleri, type RaporSayfasi } from '../../ui'
import { HUCRE_PAYI, KAYDIRMA_PAYI, SutunDugmesiYeriContext, TABLO_TAVAN, idealGenislik, kisaAd, metinGenisligi, sutunGenislikleri, turAdi, turDavranisi, useBaskiKipi, useElementWidth, type GenislikSonucu, type GenislikSutunu } from '../../ui'
import { MotorVaryantSonucu, RaporOlusturucuPage } from './RaporOlusturucuPage'
import { baskiSatirNotu, darTaban, katalogOku, paraBirimiAdi, tanimJson } from './veri'
import { IstemciFiltreliTablo, indirmeEkiSorgusu, veriTarihi, type TabloIndirmeEki } from '../satinalma/tabloFiltreBag'
import type { SutunTuru } from '../../ui/tabloKurali'
import { HazirKaydetDialog, PaylasDialog, ZamanlaDialog } from './PaylasZamanla'
import { apiSend, SendError } from '../yonetim/istek'
import { TarihAraligiSecici, useUrunAraligi } from '../urunler/TarihAraligi'
import {
  DONEM_OZETI_KARDES,
  EKRAN_SATIR_EN_COK,
  TABLET_SUTUN_EN_COK,
  bosMu,
  bosSutunlar,
  dayanakCipleri,
  baskiDayanakSatiri,
  dayanakSatiri,
  dikkatMi,
  hazirOku,
  tesisGecisi,
  hucreMetni,
  icHucreEki,
  kayitHedefi,
  konularOku,
  kpiEtiketi,
  olcuEksik,
  donemGerekliNedeni,
  raporToplami,
  raporToplamiHam,
  sayiMetni,
  sonaEkle,
  tumRaporlar,
  yildizDegistir,
  yildizlar,
  type HazirSonuc,
  type HazirSutun,
  type HazirTablo,
  hazirKayitGovdesi,
} from './hazir'
import { DonemParametreleri, RaporSecenekleri, useDonemParametreleri, useRaporSecenekleri } from './DonemParametreleri'
import { CikarDialog, useKuralBildirimi, type CikarHedef, type CikarSonucu } from './RaporCikarma'
import { YoneticiOzeti } from './YoneticiOzeti'
import { DUZEY_ETIKETI, cikarmaKilidi, haricYetkiOku, hazirKapsami, type HaricDuzey, type HaricYetki } from './haric'

const sayisalMi = (c: Pick<HazirSutun, 'tur' | 'sutunTuru'>) => turDavranisi(raporSutunTuru(c)).hiza === 'end'
/** Yoğunluk seçimi kişiye: anahtar kullanıcı adıyla (aynı tarayıcıda başka kullanıcı kendi seçimini görür). */
export const YOGUNLUK_ANAHTARI = 'denk-rapor-yogunluk'
export const yogunlukAnahtari = (kullanici: string) => `${YOGUNLUK_ANAHTARI}:${kullanici}`
const HAZIR_NOTU = 'Bu soru hazır rapordur; adım adım değiştirilemez. Parametreleri yukarıdan değiştirebilirsiniz.'
/** Tur 88-P: artısı iyi yönde olan sütun (tasarruf) — baskıda olumsuz kırmızı zemin, olumlu yeşil. Yönü bilinmeyen sütun
 *  (fark, değişim) renk almaz: aynı işaret bir raporda iyi, ötekinde kötü olabilir. */
export const artiIyiSutun = (anahtar: string) => /tasarruf/.test(anahtar)
/** Tur 88-P: KPI alt satırındaki "…parametresini seçin" yönergesi ekranda kalır, baskıda gizlenir (kâğıtta seçim yok). */
export function kpiAltSatiri(metin: string | null | undefined): ReactNode {
  if (!metin) return undefined
  const m = /^(.*?)\s+—\s+([^—]*seçin[^—]*)$/.exec(metin)
  if (!m || !m[1]) return metin
  return (
    <>
      {m[1]}
      <span className="dui-noprint"> — {m[2]}</span>
    </>
  )
}

/** Eski adres: `/raporlar/<sayı>` kayıtlı rapor (kurucu, değişmedi); `/raporlar/<hazır kimlik>` rapor sayfasına yönlenir. */
export function RaporAdresi() {
  const { id = '' } = useParams()
  const { search } = useLocation()
  if (/^\d{1,12}$/.test(id)) return <RaporOlusturucuPage />
  return <Navigate replace to={{ pathname: `/raporlar/hazir/${encodeURIComponent(id)}`, search }} />
}

/** Bu sayıda ya da daha az sütunlu tablo A4 dikeye sığar (dikey içerik genişliği ≈ 180 mm) */
const BASKI_DIKEY_SUTUN = 8

function Sayilar({ h }: { h: HazirSonuc }) {
  // Tur 86-he: telefonda veri yok nedeninin uzun paragrafı KPI altında yer tutmaz; neden (i) bilgisinde aynen durur
  const telefon = useMedia(MQ_PHONE)
  return (
    <MetricStrip
      label="Raporun sayıları"
      // Tur 88-C2: tanım etiketin kendisinde (yazısız (i) yok)
      bilgiEtikette
      items={h.sayilar.map((s) => {
        // Mesaj 35 karar 4: etiket kısa ad, parantez içi ek alt satırda; eksik değerde nedeni (0 yazılmaz)
        const { etiket, ek } = kpiEtiketi(s.ad)
        return {
          key: s.anahtar,
          label: etiket,
          value: s.deger === null ? null : sayiMetni(s),
          // Tur 88: telefonda uzun neden "Bu sayfa hakkında"ya iner (kol C); masaüstünde neden + baskıda gizlenen yönerge (kol P)
          sub: s.deger === null
            ? (telefon && s.neden && s.neden.length > 40 ? (ek ?? undefined) : kpiAltSatiri(s.neden ?? ek))
            : (s.alt ?? ek ?? undefined),
          // (i): tam ad + kural + kaç kayıttan; veri yoksa nedeni
          info: `${s.ad} · ${s.kural ?? 'kural yok'} · ${s.n === null ? 'kayıt sayısı yok' : `${fmtInt(s.n)} kayıt`}${s.deger === null && s.neden ? ` · ${s.neden}` : ''}`,
        }
      })}
    />
  )
}

type Satir = { i: number; r: Record<string, unknown> }
/** Tur 63-H EK-H2: hazır rapor tablosunda satır çıkarma (sayfa durumu sayfada; tablo yalnız çizer) */
export interface HazirCikarma {
  yetki: HaricYetki
  /** null = satır tek kayda inmiyor (Tur 65-B toplu rapor): yalnız kilitli eylem + Ayarlar yolu */
  duzey: HaricDuzey | null
  secili: ReadonlyMap<number, string>
  sec: (hedef: number, ad: string, on: boolean) => void
  ac: (hedefler: CikarHedef[]) => void
}
/** ⋯ sütunu (simge düğme + hücre iç boşluğu) ve ilk hücredeki seçim kutusu (16 px + 8 px aralık) — ölçüye girer */
const CIKARMA_SUTUNU = 56
const SECIM_PAYI = 24
/** Tur 50-A: sayfanın sayfa durumu (sunucu sayfası) + tablo filtresi açılınca listenin tamamını isteme */
export interface HazirSayfalama {
  sayfa: RaporSayfasi
  setSayfa: (s: RaporSayfasi) => void
  tumunuYukle?: () => void
}

/** Tur 87: hazır rapor tablolarında para birimi sütununun anahtarları (sunucu `Sutun("para_birimi" | "pb", …)`). */
const PB_SUTUNLARI: ReadonlySet<string> = new Set(['para_birimi', 'pb'])

/**
 * Tur 88-C3 (KAPI: dönem özeti 768'de Tasarruf TL ve Harcama TL gizleniyordu): raporun ASIL sütunu ölçüyle gizlenmez —
 * raporun sıralandığı sütun + cevap cümlesinin ölçüsü (tasarruf / fark). Sunucu sütun tanımında öncelik alanı yok;
 * kural istemcide, anahtardan.
 */
const CEVAP_OLCUSU = /(^|_)(tasarruf|fark)(_|$)/
export function asilSutunMu(c: Pick<HazirSutun, 'anahtar'>, sirali: string | null | undefined): boolean {
  return c.anahtar === sirali || CEVAP_OLCUSU.test(c.anahtar)
}
/** Fiyat kıyas çifti (Bizim/Diğer, `dikkat_ust` bağı): cevabın kıyası — asıl sütunla birlikte korunur. */
const kiyasCiftiMi = (c: HazirSutun, tum: readonly HazirSutun[]) => !!c.dikkatUst || tum.some((x) => x.dikkatUst === c.anahtar)
/**
 * Tur 88-C3: az önemli sütun — kod, birim, tesis, vade, sayım (sipariş/kalem sayısı), not. Dar ekranda (tablet) ÖNCE bunlar
 * gizlenir; asıl sütun ve fiyat/tutar sayıları sonra.
 */
export function azOnemliMi(c: Pick<HazirSutun, 'anahtar' | 'tur' | 'sutunTuru'>): boolean {
  const tt = raporSutunTuru(c)
  return tt === 'kod' || tt === 'not' || c.tur === 'int' || c.tur === 'vade' || /(^|_)(kod|kodu|birim|tesis|vade)(_|$)/.test(c.anahtar)
}

/**
 * Genişlik ölçüsünde sütunun gizleme önceliği (6 adımın 3.sü; küçük önce gizlenir, `Infinity` = gizlenmez) ve alt genişliği.
 * Boş nesne = türün varsayılanı.
 */
export function sutunOnceligi(
  c: HazirSutun,
  tum: readonly HazirSutun[],
  o: { sirali: string | null | undefined; korunan: ReadonlySet<string>; tablet: boolean; notVar: boolean; uzunNot: boolean },
): { gizleme?: number; alt?: number } {
  // Tur 87: TL dışı para birimi · Tur 88-C3: raporun asıl sütunu (sıralandığı + cevabın ölçüsü) hiçbir genişlikte düşmez
  if (o.korunan.has(c.anahtar) || asilSutunMu(c, o.sirali)) return { gizleme: Infinity }
  const tur = raporSutunTuru(c)
  const kiyasCifti = kiyasCiftiMi(c, tum)
  // Tur 88-C3 (768 gerilemesi): tablette yer önce az önemli sütunlardan açılır (kod, birim, vade, sayım; sonra uzun Not) —
  // Not'un ölçüde gizlenmemesi Tasarruf/Harcama'yı düşürüyordu. Kıyas çifti tablette de cevabın parçasıdır.
  if (o.tablet) {
    if (kiyasCifti) return { gizleme: Infinity }
    if (tur === 'not') return o.uzunNot ? { alt: NOT_ALT_GENISLIK, gizleme: 2 } : { gizleme: 2 }
    // hepsi TL olan para birimi (korunmayan) ilk düşer
    if (PB_SUTUNLARI.has(c.anahtar)) return { gizleme: 0.5 }
    return azOnemliMi(c) ? { gizleme: 1 } : {}
  }
  // Tur 79-A: uzun not sarar; dar sütunda 7 satıra bölünmesin diye alt genişlik alır ve ölçüde gizlenmez. Bu yer
  // açılırken fiyat kıyas çifti (Bizim/Diğer, dikkat_ust bağı) gizlenmez: Not'un dediği çiftten okunur
  if (tur === 'not' && o.uzunNot) return { alt: NOT_ALT_GENISLIK, gizleme: Infinity }
  return kiyasCifti && o.notVar ? { gizleme: Infinity } : {}
}

/** Tablet (820): ilk sütun + asıl sütunlar + fiyat/tutar sayıları önce, en çok 9 sütun; kalanı "N sütun gizli — göster". */
export function tabletSutunlari(gorunen: HazirSutun[], sirali: string | null | undefined, korunan: ReadonlySet<string> = new Set()): { kalan: HazirSutun[]; gizli: HazirSutun[] } {
  if (gorunen.length <= TABLET_SUTUN_EN_COK) return { kalan: gorunen, gizli: [] }
  // Tur 79-A: Not sütunu raporun açıklamasıdır, tablette de görünür (sayılardan önce seçilir). Tur 87: TL dışı para
  // birimi sütunu da (korunan) — düşerse döviz fiyatı TL sanılır. Tur 88-C3: asıl sütun + kıyas çifti de; az önemli en son
  // Para birimi sütunu hepsi TL iken (korunmayan) bilgi taşımaz: ilk o düşer
  const puan = (c: HazirSutun, i: number) =>
    i === 0 || asilSutunMu(c, sirali) || kiyasCiftiMi(c, gorunen) || raporSutunTuru(c) === 'not' || korunan.has(c.anahtar)
      ? 0
      : PB_SUTUNLARI.has(c.anahtar)
      ? 4
      : azOnemliMi(c)
      ? 3
      : sayisalMi(c)
      ? 1
      : 2
  const secilen = new Set(
    gorunen
      .map((c, i) => ({ c, i, p: puan(c, i) }))
      .sort((a, b) => a.p - b.p || a.i - b.i)
      .slice(0, TABLET_SUTUN_EN_COK)
      .map((x) => x.c),
  )
  return { kalan: gorunen.filter((c) => secilen.has(c)), gizli: gorunen.filter((c) => !secilen.has(c)) }
}

/** Kart iç boşluğu + kenar (ui.css `.dui-card`: padding 16px 18px, 1 px kenar) — kart tabloya sarılınca eklenir. */
const KART_YAN_PAYI = 2 * 18 + 2
/** Tur 78-p: baskının taban görünümü: 1920 px ekranda tablo kabı (gövde 1896 px, kart payı düşülür). */
const BASKI_TABAN_KAP = 1896 - KART_YAN_PAYI
/** Tur 79-A: uzun cümle taşıyan Not sütununun ölçüde inmeyeceği genişlik (px). */
const NOT_ALT_GENISLIK = 220
/** Tur 93 (karar: "notlar sütunu çok genişletmesin, kip dursun tablo"): ekranda Not sütununun tavanı (px, hücre boşluğu
 *  dahil). Ölçülen ideal bu tavanı aşmaz; artan yer Not'u (tür tavanı 480) değil diğer sütunları büyütür. Metin kesilmez,
 *  sarar (Tur 79-A). Baskı kendi düzeninde (kâğıtta geniş Not satır sayısını azaltır). */
const NOT_TAVAN = 280

/** 6 adımın sonucunda Not tavanı aşıldıysa (5. adım büyütmesi) o sütun tavanda sabitlenip hesap yeniden yapılır: artan yer
 *  diğer sütunlara gider ya da tablo tavanda durup ortalanır. Daralma (2. adım) ilk hesapta olduğu gibi kalır. */
function notTavanli(sutunlar: readonly GenislikSutunu[], hesap: (s: readonly GenislikSutunu[]) => GenislikSonucu): GenislikSonucu {
  const ilk = hesap(sutunlar)
  const asan = new Set(sutunlar.filter((o) => turAdi(o.tur) === 'not' && (ilk.genislik[o.anahtar] ?? 0) > NOT_TAVAN).map((o) => o.anahtar))
  return asan.size ? hesap(sutunlar.map((o) => (asan.has(o.anahtar) ? { ...o, ideal: NOT_TAVAN, sabit: true } : o))) : ilk
}

/**
 * Sütunun ölçülen ideal genişliği (6 adımın 1.si, ortak `idealGenislik`): başlık + huni + ↓ ile ekrandaki değerler (ilk N
 * satır, hücre içi sayaç eki, toplam satırı) — hücre iç boşluğu dahil. Toplam/ek ölçülmezse sayı sütunu ezilirdi.
 */
function raporIdeali(c: HazirSutun, t: HazirTablo, ic: readonly HazirSutun[], ilk: boolean): number {
  // Tur 92: ek değerin ALTINDA kendi satırında — sütun ikisinin büyüğü kadar (yan yana toplamı değil)
  const degerler = t.satirlar.slice(0, EKRAN_SATIR_EN_COK).flatMap((r) => {
    const ek = ic.length ? icHucreEki(r, ic) : null
    const v = hucreMetni(r[c.anahtar], c.tur)
    return ek ? [v, ek.metin] : [v]
  })
  const top = t.toplam?.[c.anahtar]
  if (top !== undefined && top !== null) degerler.push(hucreMetni(top, c.tur))
  if (ilk) degerler.push(`Toplam · ${fmtInt(t.satirSayisi) ?? ''} satırın tümü`)
  // ↓ yalnız sıralı sütunun başlığında çizilir (KAPI 1280 ölçümü: her sütuna ok payı 8 sütun gizletiyordu)
  return idealGenislik({ baslik: raporBasligi(c).ad, tur: raporSutunTuru(c), degerler, ok: c.anahtar === t.siraliSutun })
}

/** 6. adım bildirimi: tavanda tablonun genişliği gövdeye (kart sarılır); kaldırılınca (telefon/tablet, boş) null. */
/**
 * Tur 66-A (karar: "şimdilik sadece rapordan ayırma"): satır menüsü ve seçim çubuğu yalnız "Rapordan çıkar" taşır; kalıcı
 * kural yalnız Ayarlar › Hesap kurallarında. Çıkarılamayan hazır raporda kilit nedeni yazılı kalır ama sunucunun kalıcı kural
 * yönlendirmesi ("… kalıcı kuralla çıkarın", "yalnız kalıcı kural kurulabilir") menüde gösterilmez — yerine düz neden.
 * Yetki engeli (izleyici / önizleme) kalıcı kural demediği için olduğu gibi geçer.
 */
export function menuYetkisi(y: HaricYetki): HaricYetki {
  if (y.cikarabilir || !y.neden || !/kalıcı kural/i.test(y.neden)) return y
  const neden = y.toplu ? 'Bu raporda satır çıkarılamaz — satır tek kayda inmiyor (toplam / oran satırı)' : 'Bu raporda satır çıkarılamaz — kendin-kur tanımı yok, kopya çıkarılamaz'
  return { ...y, neden }
}

/** Tur 83 (telefon ölçümü: rapor sayfasının 50 satır kartı 6.900 px): telefonda rapor sayfası KART_SAYFA satır — TEK
 *  gezgin (sunucu / istemci sayfası 20'şer, sayaç tüm satırlardan: "1–20 / 1.240"). Masaüstü boyu (50/100/500) saklı
 *  kalır; telefondan çıkınca ofset o boya hizalanır. Masaüstünde (hizalı ofset) durum olduğu gibi döner. */
const KART_SAYFA = 20
function telefonSayfasi(s: RaporSayfasi, set: (s: RaporSayfasi) => void, telefon: boolean): [RaporSayfasi, (s: RaporSayfasi) => void] {
  if (!telefon) return s.offset % s.limit === 0 ? [s, set] : [{ offset: Math.floor(s.offset / s.limit) * s.limit, limit: s.limit }, set]
  return [{ offset: Math.floor(s.offset / KART_SAYFA) * KART_SAYFA, limit: KART_SAYFA }, (x) => set({ offset: x.offset, limit: s.limit })]
}

function SarmaBildir({ px, onSarma }: { px: number | null; onSarma?: (px: number | null) => void }) {
  const ref = useRef(onSarma)
  useEffect(() => {
    ref.current = onSarma
  })
  useEffect(() => {
    ref.current?.(px)
  }, [px])
  useEffect(() => () => ref.current?.(null), [])
  return null
}

const KESIM_NOTU_EKRAN = 'kaynak ekran listeyi kısalttı; toplam satırların tümünden'

/** Tur 94-C B3: verideki son yıl + onu seçen eylem */
type DonemSecimi = { yil: number; onSec: () => void }

function Tablo({
  h,
  onTf,
  refTarih,
  grafikDugmesi,
  kap,
  onSarma,
  grafikIcerik,
  sayfalama,
  cikarma: cikarmaEkran,
  onIndirmeEki,
  kesimNotu = KESIM_NOTU_EKRAN,
  donemSec,
}: {
  h: HazirSonuc
  /** Tur 94-C B3: rapor dönem isterken boş durumdaki "yılı göster" eylemi (yalnız süzgeçli sayfada; gelen raporda yok) */
  donemSec?: DonemSecimi
  /** "İlk N / M satır" çipinin ipucu: listeyi kim kısalttı (hazır ekran: kaynak ekran; gelen: gelen kaydın kendisi) */
  kesimNotu?: string
  onTf?: (tf: string[]) => void
  /** Tur 67-A H2/H4: arama + sıralama Excel adresine (indirilen satır = ekrandaki satır, aynı sırayla) */
  onIndirmeEki?: (ek: TabloIndirmeEki) => void
  refTarih?: string
  /** Tur 63-H EK-H2: satır menüsü "Rapordan çıkar" + çoklu seçim (motor tanımlı hazır raporda; yoksa yok) */
  cikarma?: HazirCikarma
  grafikDugmesi?: ReactNode
  /** kartın iç genişliği (px) — kartın DIŞINDAN ölçülür: kart tabloya sarılınca ölçü değişmez (döngü yok) */
  kap: number | null
  /** 6. adım: tavanda tablonun toplam genişliği (kart sarılır, gövde ortalanır); değilse null */
  onSarma?: (px: number | null) => void
  /** açık grafik — kartın içinde, çatı ile tablo arasında */
  grafikIcerik?: ReactNode
  /** Tur 50-A: sayfa durumu sayfadan (sunucu sayfası); yoksa tablo kendi tutar (önizleme — tüm satırlar elde) */
  sayfalama?: HazirSayfalama
}) {
  const t = h.tablo
  // Tur 78-p: baskıda sütunlar seçiciye uyar, o anki ekran ölçüsüne değil; satır eylemi ve seçim kutusu çizilmez
  const baski = useBaskiKipi()
  const cikarma = baski ? undefined : cikarmaEkran
  const [icSayfa, setIcSayfa] = useRaporSayfasi(h.id)
  const telefon = useMedia(MQ_PHONE)
  const [sp, setSp] = telefonSayfasi(sayfalama?.sayfa ?? icSayfa, sayfalama?.setSayfa ?? setIcSayfa, telefon)
  const { open } = useDrawerStack()
  const navigate = useNavigate()
  const { search } = useLocation()
  const tablet = useMedia(MQ_NAV_BOTTOM) && !telefon
  const [bosGoster, setBosGoster] = useState(false)
  const [gizliGoster, setGizliGoster] = useState(false)
  // Mesaj 37 genişlik (6 adım): kartın iç genişliği dışarıdan ölçülür; ölçülemezse (ilk çizim) bugünkü düzen. Sabit
  // başlıklı kap kendi içinde kayar → dikey çubuk payı düşülür (taşma yok: wrap.scrollWidth ≤ clientWidth)
  // Tur 87 ("pano yalan söylemez"): tabloda TL dışı satır varken para birimi sütunu ölçüyle (ekran, baskı, tablet) düşmez —
  // düşerse "23.400" gibi döviz fiyatı TL harcamanın yanında birimsiz kalır ve TL sanılır. Kullanıcının seçiciden kaldırması ayrı.
  const pbKorunan = useMemo<ReadonlySet<string>>(() => {
    if (!t) return new Set()
    const yabanci = (v: unknown) => typeof v === 'string' && v.trim() !== '' && paraBirimiAdi(v.trim().toUpperCase()) !== 'TL'
    return new Set(t.sutunlar.filter((c) => PB_SUTUNLARI.has(c.anahtar) && t.satirlar.some((r) => yabanci(r[c.anahtar]))).map((c) => c.anahtar))
  }, [t])
  const olcu = useMemo<GenislikSutunu[]>(() => {
    if (!t) return []
    const ana0 = t.sutunlar.filter((c) => !c.icinde)
    const uzunNot = (c: HazirSutun) => t.satirlar.some((r) => hucreMetni(r[c.anahtar], c.tur).length > 40)
    const notVar = ana0.some((c) => raporSutunTuru(c) === 'not' && uzunNot(c))
    return ana0.map((c, i) => {
      const tur = raporSutunTuru(c)
      const ideal = raporIdeali(c, t, t.sutunlar.filter((x) => x.icinde === c.anahtar), i === 0)
      // Tur 93: ekranda Not'un ölçülen ideali tavanı aşmaz (uzun cümle sarar, sütunu genişletmez)
      const o = { anahtar: c.anahtar, tur, ideal: tur === 'not' && !baski ? Math.min(ideal, NOT_TAVAN) : ideal }
      // baskı geniş ekranın görünümüdür: tablet önceliği yalnız ekranda
      return { ...o, ...sutunOnceligi(c, ana0, { sirali: t.siraliSutun, korunan: pbKorunan, tablet: tablet && !baski, notVar, uzunNot: uzunNot(c) }) }
    })
  }, [t, pbKorunan, tablet, baski])
  const olcuMap = useMemo(() => new Map(olcu.map((o) => [o.anahtar, o])), [olcu])
  // EK-H2: çıkarma sütunu (⋯) sabit genişlik; seçim kutusu ilk sütuna eklenir → ölçüye ikisi de girer (yatay taşma yok)
  const secimli = !!cikarma?.yetki.cikarabilir
  const ekPay = cikarma ? CIKARMA_SUTUNU : 0
  // 6 adım YALNIZ görünen sütunlarla (seçiciden kaldırılan ve varsayılan gizli boş sütun sayılmaz); "göster" denince
  // gizleme adımı atlanır (sığmayan tablo son çare yatay kayar). Tablet kendi kuralında, telefon kart → ölçü yok.
  // Baskı: el değmemiş varsayılan görünüm geniş ekranın görünümüdür (telefondan da aynı çıkar); kullanıcı seçimi ya da
  // "göster" varsa seçilen her sütun basılır, ölçüyle düşmez.
  const genHesap = (gorunenler: readonly HazirSutun[], secimVar: boolean) =>
    baski
      ? sutunGenislikleri(
          gorunenler.map((c) => olcuMap.get(c.anahtar)).filter((o): o is GenislikSutunu => !!o),
          BASKI_TABAN_KAP - KAYDIRMA_PAYI,
          TABLO_TAVAN,
          { gizle: !gizliGoster && !secimVar },
        )
      : kap === null || telefon
      ? null
      : notTavanli(
          gorunenler
            .map((c) => olcuMap.get(c.anahtar))
            .filter((o): o is GenislikSutunu => !!o)
            .map((o, i) => (i === 0 && secimli ? { ...o, ideal: o.ideal + SECIM_PAYI } : o)),
          (s) => sutunGenislikleri(s, Math.max(0, kap - KAYDIRMA_PAYI - ekPay), TABLO_TAVAN, { gizle: !gizliGoster }),
        )
  if (!t) return null
  const donemNedeni = donemGerekliNedeni(h)
  if (donemNedeni)
    return (
      <>
        {grafikIcerik}
        <EmptyState kind="veri-yok" title="Dönem seçin" testId="donem-secin" action={donemSec ? { label: `${donemSec.yil} yılını göster`, onClick: donemSec.onSec } : undefined}>
          {donemNedeni}
        </EmptyState>
      </>
    )
  if (!t.satirlar.length)
    return (
      <>
        {grafikIcerik}
        <EmptyState kind="veri-yok" title="Tablo için veri yok">{h.kilit ?? 'Bu kapsamda listelenecek satır yok.'}</EmptyState>
      </>
    )
  // KAPI (BITTI açık soru 2): `icinde` işaretli sütun ayrı sütun değil, ev sahibi hücresinde ("5 · olası 1", yalnız 0 değilse)
  const icler = (k: string) => t.sutunlar.filter((c) => c.icinde === k)
  const ana = t.sutunlar.filter((c) => !c.icinde)
  // Mesaj 30 yayma (G2): rapor sonucu tablosunda istemci filtresi + sütun seçici (tam sonuç ekranda); Excel aynı `tf` ile
  // süzülür. Toplam satırı süzülen satırlardan (U43).
  const satirlar: Satir[] = t.satirlar.map((r, i) => ({ i, r }))
  const kolonlar: Column<Satir>[] = ana.map((c) => ({
    key: c.anahtar,
    header: c.baslik,
    tur: raporSutunTuru(c),
    cell: (x) => hucreMetni(x.r[c.anahtar], c.tur),
    sortValue: (x) => {
      const v = x.r[c.anahtar]
      return typeof v === 'number' || typeof v === 'string' ? v : null
    },
  }))
  const turler = Object.fromEntries(t.sutunlar.map((c) => [c.anahtar, filtreTuruRapor(c)] as const))
  const bos = new Set(bosSutunlar(t.sutunlar, t.satirlar))
  // Tur 50-A (Mesaj 39 karar 6): sunucu sayfası geldiyse eldeki satırlar YALNIZ o sayfa; toplam/sayaç sunucunun TÜM
  // satırlarından. Tablo filtresi açılınca liste tümüyle yeniden istenir (süzme sayfada değil tamamında) ve sayfalama
  // süzülen satırlar üzerinde istemcide sürer. Ekranda en çok bir sayfa çizilir.
  const sunucu = t.sayfa ?? null
  // Mesaj 37 çatı: not çipleri (boş sütunlar · gizli sütunlar · ilk N) — tablonun başlık satırında, ayrı araç satırı yok
  const notlar = (f: { columns: Column<Satir>[]; secimVar: boolean }) => {
    const secilen = f.columns.map((k) => ana.find((c) => c.anahtar === k.key)).filter((c): c is HazirSutun => !!c)
    const bosGizli = bosGoster ? [] : secilen.filter((c) => bos.has(c.anahtar))
    const aday = secilen.filter((c) => !bosGizli.includes(c))
    // 6 adımın 3.sü: sığmayan sütunlar öncelikle gizlenir (yalnız masaüstü) — not çipi "N sütun gizli · göster"
    // Tur 88-C2: tablette önce sütun tavanı (tabletSutunlari), sonra aynı genişlik ölçüsü — 768'de tablo yatay kırpılmaz
    const tbOn = tablet && !gizliGoster && !baski ? tabletSutunlari(aday, t.siraliSutun, pbKorunan) : null
    const kalan0 = tbOn ? tbOn.kalan : aday
    const gizli = new Set(genHesap(kalan0, f.secimVar)?.gizli ?? [])
    const tbGizli = [...(tbOn?.gizli ?? []), ...kalan0.filter((c) => gizli.has(c.anahtar))]
    return (
      <>
        {bosGizli.length > 0 && (
          <CatiNotu onClick={() => setBosGoster(true)} title={bosGizli.map((c) => c.aciklama ?? c.baslik).join(' · ')} testId="rapor-bos-sutun">
            {fmtInt(bosGizli.length)} sütun bu raporda boş · göster
          </CatiNotu>
        )}
        {bosGoster && bos.size > 0 && (
          <CatiNotu onClick={() => setBosGoster(false)}>Boşları gizle</CatiNotu>
        )}
        {tbGizli.length > 0 && (
          <CatiNotu onClick={() => setGizliGoster(true)} title={tbGizli.map((c) => c.aciklama ?? c.baslik).join(' · ')} testId="rapor-tablet-gizli">
            {fmtInt(tbGizli.length)} sütun gizli · göster
          </CatiNotu>
        )}
        {t.kesildi && (
          <CatiNotu testId="rapor-ilk-n" title={kesimNotu}>
            İlk {fmtInt(sunucu?.satir ?? t.satirlar.length)} / {fmtInt(t.satirSayisi)} satır
          </CatiNotu>
        )}
      </>
    )
  }
  return (
    <div className="dui-cati-olcu">
      <IstemciFiltreliTablo
        tablo={`rapor-${h.soru}`}
        rows={satirlar}
        columns={kolonlar}
        turler={turler}
        onTf={onTf}
        onIndirmeEki={onIndirmeEki}
        // H4: sıra değişince 1. sayfa
        onSira={() => setSp({ ...sp, offset: 0 })}
        // Tur 69-A: telefonda başlık yok (kart) → çatıda "Sırala" menüsü, aynı `siraDegis` (Excel ve 1. sayfa aynı yoldan)
        telefonSiralama
        refTarih={refTarih}
        toplamMetni={() => ''}
        grafik={grafikDugmesi}
        notlar={notlar}
        tamYuklu={!sunucu}
        tumunuYukle={sayfalama?.tumunuYukle}
        toplamSatir={sunucu?.satir ?? null}
      >
        {(bh, f) => (
          <>
            {/* Mesaj 37: grafik kartın İÇİNDE, çatı ile tablo başlığı arasında */}
            {grafikIcerik}
            {((): ReactNode => {
          const secilen = f.columns.map((k) => ana.find((c) => c.anahtar === k.key)).filter((c): c is HazirSutun => !!c)
          // karar 8: tümü 0 / boş sütun varsayılan gizli + "N sütun bu raporda boş — göster" (gizlenen "yok" sanılmasın)
          const bosGizli = bosGoster ? [] : secilen.filter((c) => bos.has(c.anahtar))
          const aday = secilen.filter((c) => !bosGizli.includes(c))
          // Tur 88-C2: tablette sütun tavanı + genişlik ölçüsü birlikte (notlar ile aynı sıra)
          const tbOn = tablet && !gizliGoster && !baski ? tabletSutunlari(aday, t.siraliSutun, pbKorunan) : null
          const kalan0 = tbOn ? tbOn.kalan : aday
          const sonuc = genHesap(kalan0, f.secimVar)
          const gizli = new Set(sonuc?.gizli ?? [])
          const gorunen = kalan0.filter((c) => !gizli.has(c.anahtar))
          const genislikler = sonuc && !baski ? gorunen.map((c) => sonuc.genislik[c.anahtar] ?? null) : undefined
          // U43: Toplam = GÖRÜNEN (süzülen) satırların TÜMÜNÜN toplamı (ekranda bir sayfa gösterilse de), yalnız sunucunun
          // `toplanir` işaretli sütunlarında (Excel'in formüllü Toplam'ı ile aynı kural). Tümün genel toplamı yalnız süzgeç yokken.
          const tumu = f.rows.map((x) => x.r)
          // sunucu sayfası + filtre yok: Toplam sunucunun TÜM satırlardan hesabı; değilse eldeki (tüm / süzülen) satırlardan
          const sunucuToplami = sunucu && !f.filtreli && t.sutunToplami ? t.sutunToplami : null
          const toplam = sunucuToplami ? raporToplamiHam(gorunen, sunucuToplami) : raporToplami(gorunen, tumu)
          const toplamN = sunucu && !f.filtreli ? sunucu.satir : f.rows.length
          const sonBas = Math.max(0, (Math.ceil(toplamN / sp.limit) - 1) * sp.limit)
          // H4: başlıkla sıralanınca (filtre gibi) liste tümüyle istenir ve sayfalama sıralanan satırlarda istemcide sürer
          const istemci = f.filtreli || !!f.sira
          const off = sunucu && !istemci ? sunucu.offset : Math.min(sp.offset, sonBas)
          const genel =
            t.toplam && !f.filtreli
              ? gorunen.filter((c) => t.toplam?.[c.anahtar] !== undefined && t.toplam?.[c.anahtar] !== null).map((c) => `${c.baslik} ${hucreMetni(t.toplam?.[c.anahtar], c.tur)}`)
              : []
          const ekranda = sunucu && !istemci ? f.rows : f.rows.slice(off, off + sp.limit)
          const kesik = toplamN - ekranda.length
          // karar 13: tek satırda Toplam satırı yok (satırla aynı); toplamın hangi satırlardan olduğu etikette yazılır
          // Tur 51-A: kaynak ucun kendi tavanı listeyi kısalttıysa (kesildi) "tümü" denmez — önce o söylenir
          const toplamEtiketi = t.kesildi ? `Toplam · ilk ${fmtInt(toplamN)}` : kesik > 0 ? `Toplam · ${fmtInt(toplamN)} satırın tümü` : 'Toplam'
          const ekToplami = (c: HazirSutun) => {
            const ek = icler(c.anahtar)
            if (!ek.length) return null
            const r = Object.fromEntries(
              ek.map((x) => [x.anahtar, sunucuToplami ? (sunucuToplami[x.anahtar]?.deger ?? 0) : tumu.reduce<number>((a, s) => a + (typeof s[x.anahtar] === 'number' ? (s[x.anahtar] as number) : 0), 0)]),
            )
            return icHucreEki(r, ek)
          }
          const sayfaCubugu =
            toplamN <= 0 ? null : telefon ? (
              // Tur 83: telefonda sabit 20'şer — "Sayfa başına" seçimi yok, 21–50 satırda da gezgin çizilir (liste sessiz kesilmez)
              <Pagination offset={off} limit={sp.limit} toplam={toplamN} onDegis={(x) => setSp(x)} sabitBoyut testId="rapor-sayfalama" sayacTestId="rapor-sayfa-sayac" />
            ) : (
              <RaporSayfalama offset={off} limit={sp.limit} toplam={toplamN} onDegis={(x) => setSp(x)} />
            )
          const foot =
            gorunen.length && toplamN > 1
              ? {
                  cells: [
                    ...gorunen.map((c, i) => {
                      if (i === 0) return toplamEtiketi
                      const v = toplam[c.anahtar] ?? ''
                      const ek = ekToplami(c)
                      return ek ? <>{v}<span className="dui-gtable__ek dui-gtable__ek--alt"><span className="dui-gtable__ayrac"> · </span>{ek.metin}</span></> : v
                    }),
                    ...(cikarma ? [''] : []),
                  ],
                  note: kesik > 0 && !baski ? `Toplam satırların tümünden (${fmtInt(toplamN)}); sayfada ${fmtInt(ekranda.length)}` : undefined,
                }
              : undefined
          // başlık kuralı (karar 10): kısa başlık asla kırılmaz/kesilmez; tam ad (ve hücre içi sayaçların adları) ipucunda
          const baslikIpucu = (c: HazirSutun) => {
            const ek = icler(c.anahtar)
            const tam = raporBasligi(c).tam
            if (!ek.length) return tam
            return `${tam ?? c.baslik} · hücrede, 0 değilse: ${ek.map((x) => x.aciklama ?? x.baslik).join(' · ')}`
          }
          const hucre = (r: Record<string, unknown>, c: HazirSutun, ilk: boolean, hedef: ReturnType<typeof kayitHedefi>): ReactNode => {
            const metin = hucreMetni(r[c.anahtar], c.tur)
            if (hedef && c.anahtar === t.kayitSutun && metin !== '—') {
              // Tur 88-C3 (768/1366: "FİLTRE KAĞIDI 604 MM (UNI 48 &" tek satırda yarım): kök neden — ilk sütunun adı kayıt
              // bağlantısıydı, 2 satır sarma kuralı (`.dui-gtable__ad`) yalnız bağlantısız ada uygulanıyordu ve hücre
              // `nowrap` taşıyordu. Uzun ad bağlantının içinde aynı sarma kabına girer (en çok 2 satır, tam ad ipucunda).
              const uzunAd = ilk && raporSutunTuru(c) === 'metin' && metin.length > 28
              return (
                <EntityLink
                  onOpen={() => ('cekmece' in hedef ? open(hedef.cekmece) : navigate(hedef.adres))}
                  title={`${metin}: ayrıntıyı aç`}
                  className={uzunAd ? 'dui-gtable__ad-baglanti' : undefined}
                >
                  {uzunAd ? <span className="dui-gtable__ad">{metin}</span> : metin}
                </EntityLink>
              )
            }
            // uzun ad: Sıkı tek satır + "…", Rahat 2 satır; tam ad ipucunda (karar 13)
            const tt = raporSutunTuru(c)
            if (ilk && tt === 'metin' && metin !== '—' && metin.length > 28) return <span className="dui-gtable__ad" title={metin}>{metin}</span>
            // Tur 79-A: Not cümlesi kesilmez, sarar (baskıda zaten sarıyordu); uzun serbest metin eski kuralda
            // Tur 93: tavana sığmayan kısa not da sarar (tavanlı sütunda "…" ile kesilmesin)
            if (tt === 'not' && (metin.length > 40 || metinGenisligi(metin) + HUCRE_PAYI > NOT_TAVAN))
              return <span className="dui-gtable__not dui-gtable__not--sar">{metin}</span>
            if (tt === 'metin' && metin.length > 40) return <span className="dui-gtable__not" title={metin}>{metin}</span>
            if (dikkatMi(r, c)) {
              const ust = t.sutunlar.find((x) => x.anahtar === c.dikkatUst)
              return (
                <span className="dui-gtable__dikkat" title={`${c.baslik}, ${ust?.baslik ?? ''} değerinden yüksek`}>
                  <TonDeger ton="uyari" kelime={`${ust?.baslik ?? 'üst değer'} değerinden yüksek`}>{metin}</TonDeger>
                </span>
              )
            }
            const ek = icHucreEki(r, icler(c.anahtar))
            if (ek) {
              return (
                <span title={ek.ipucu}>
                  {metin}
                  <span className="dui-gtable__ek dui-gtable__ek--alt"><span className="dui-gtable__ayrac"> · </span>{ek.metin}</span>
                </span>
              )
            }
            // Tur 88-P: yönü bilinen sütunda (artı iyi) işaret sınıfı — yalnız baskıda renk (olumsuz kırmızı zemin, olumlu
            // yeşil); eksi işareti metinde kalır, renk tek başına anlam taşımaz
            const v = r[c.anahtar]
            if (typeof v === 'number' && v !== 0 && artiIyiSutun(c.anahtar)) return <span className={v < 0 ? 'dui-isaret-eksi' : 'dui-isaret-arti'}>{metin}</span>
            return metin
          }
          // H4: kullanıcının sıraladığı sütun; yoksa raporun kendi sırası (sunucu, azalan)
          const siraliI = f.sira ? gorunen.findIndex((c) => c.anahtar === f.sira?.key) : t.siraliSutun ? gorunen.findIndex((c) => c.anahtar === t.siraliSutun) : -1
          // EK-H2: satırın çıkarma hedefi + sözle adı (varlık hücresi; yoksa ilk sütun) + menü (kapalı eylem gizlenmez)
          const hedefOf = (i: number) => t.haricHedefler?.[i] ?? null
          const adOf = (r: Record<string, unknown>) => {
            const k = t.kayitSutun ?? ana[0]?.anahtar ?? ''
            const c = ana.find((x) => x.anahtar === k)
            return c ? hucreMetni(r[k], c.tur) : '(adsız)'
          }
          const menu = (i: number, r: Record<string, unknown>) => {
            if (!cikarma) return null
            const hd = hedefOf(i)
            const ad = adOf(r)
            return (
              <MoreMenu
                label={`Satır eylemleri: ${ad}`}
                items={[
                  {
                    key: 'cikar',
                    label: 'Rapordan çıkar',
                    icon: 'circle-minus',
                    hint: cikarma.duzey ? `${DUZEY_ETIKETI[cikarma.duzey]} · kopyası Raporlarım’a kaydedilir` : 'satır tek kayda inmiyor',
                    kilit: cikarmaKilidi({ yetki: menuYetkisi(cikarma.yetki), kayitsiz: false, hazir: true, kurIzni: true, hedef: hd }),
                    eylem: 'rapordan-cikar',
                    onSelect: () => {
                      if (hd !== null) cikarma.ac([{ hedef: hd, ad }])
                    },
                  },
                ]}
              />
            )
          }
          const secKutusu = (i: number, r: Record<string, unknown>, ilk: ReactNode): ReactNode => {
            const hd = hedefOf(i)
            if (!cikarma || !secimli || hd === null) return ilk
            const ad = adOf(r)
            return <Checkbox label={ilk} aria-label={`Seç: ${ad}`} checked={cikarma.secili.has(hd)} onChange={(e) => cikarma.sec(hd, ad, e.currentTarget.checked)} />
          }
          if (telefon && !baski) {
            // karar 15: telefon her zaman kart düzeni — başlıkta ilk sütun, sağda sıralanan sütun, altta dolu alanlar
            const sc = siraliI >= 0 ? gorunen[siraliI] : undefined
            return (
              <>
                <ul className="dui-satirkart" aria-label="Rapor satırları" data-testid="rapor-kartlari">
                  {ekranda.map(({ i, r }) => (
                    <li key={i} className="dui-satirkart__kart">
                      <span className="dui-satirkart__ust">
                        <span className="dui-satirkart__ad">{gorunen[0] ? hucre(r, gorunen[0], false, kayitHedefi(t.kayitlar[i] ?? null, search)) : null}</span>
                        {sc && <span className="dui-satirkart__deger">{hucreMetni(r[sc.anahtar], sc.tur)}</span>}
                        {menu(i, r)}
                      </span>
                      <dl className="dui-satirkart__alanlar">
                        {gorunen
                          .slice(1)
                          .filter((c) => c !== sc && !bosMu(r[c.anahtar]))
                          .map((c) => (
                            <div key={c.anahtar}>
                              <dt>{c.baslik}</dt>
                              <dd>{hucre(r, c, false, null)}</dd>
                            </div>
                          ))}
                      </dl>
                    </li>
                  ))}
                </ul>
                {foot?.note && <p className="muted">{foot.note}</p>}
                {sayfaCubugu}
              </>
            )
          }
          return (
            <>
              <SarmaBildir px={sonuc?.tavanda ? sonuc.toplam + ekPay : null} onSarma={onSarma} />
              <GroupTable
                label="Rapor tablosu"
                head={[...gorunen.map((c) => raporBasligi(c).ad), ...(cikarma ? [''] : [])]}
                headTitle={[...gorunen.map(baslikIpucu), ...(cikarma ? [null] : [])]}
                groups={[...gorunen.map((c) => (c.grup === undefined ? null : c.grup)), ...(cikarma ? [null] : [])]}
                sorted={siraliI >= 0 ? siraliI : null}
                sortDir={f.sira?.dir ?? 'desc'}
                onSort={(i) => {
                  const c = gorunen[i]
                  if (c) f.siraDegis(c.anahtar)
                }}
                sortable={[...gorunen.map(() => true), ...(cikarma ? [false] : [])]}
                sticky
                turler={[...gorunen.map(raporSutunTuru), ...(cikarma ? (['durum'] as SutunTuru[]) : [])]}
                genislikler={genislikler && cikarma ? [...genislikler, CIKARMA_SUTUNU] : genislikler}
                ortala={!!sonuc?.tavanda}
                basEki={(i) => bh.basEki(gorunen[i]?.anahtar ?? '')}
                basSinifi={(i) => bh.basSinifi(gorunen[i]?.anahtar ?? '')}
                blocks={[
                  {
                    key: 'tum',
                    rows: ekranda.map(({ i, r }) => {
                      // Satır → çekmece: varlık adı hücresi Varlık bağlantısı (ekranlarla aynı); rapor sayfasından açılan = KÖK
                      const hedef = kayitHedefi(t.kayitlar[i] ?? null, search)
                      const cells = gorunen.map((c, j) => (j === 0 ? secKutusu(i, r, hucre(r, c, true, hedef)) : hucre(r, c, false, hedef)))
                      return { key: String(i), cells: cikarma ? [...cells, menu(i, r)] : cells }
                    }),
                  },
                ]}
                foot={foot}
              />
              {sayfaCubugu}
              {genel.length > 0 && (
                <p className={foot ? 'muted dui-noprint' : 'muted'} data-testid="rapor-genel-toplam">
                  Genel toplam (tüm kayıtlar): {genel.join(' · ')}
                </p>
              )}
              <p className="dui-printonly dui-baski-dayanak" data-testid="rapor-baski-dayanak">
                {baskiDayanakSatiri(h.dayanak, [
                  baskiSatirNotu(ekranda.length, t.kesildi ? Math.max(toplamN, t.satirSayisi) : toplamN, off),
                  f.filtreli ? 'tablo filtresi açık' : null,
                  // çatıdaki "N sütun gizli / boş · göster" düğmesi kâğıda çıkmaz: basılmayan sütun burada adıyla yazılır, sessizce düşmez
                  gizli.size ? `basılmayan sütun: ${aday.filter((c) => gizli.has(c.anahtar)).map((c) => c.baslik).join(', ')}` : null,
                  bosGizli.length ? `boş sütun: ${bosGizli.map((c) => c.baslik).join(', ')}` : null,
                ])}
              </p>
            </>
          )
            })()}
          </>
        )}
      </IstemciFiltreliTablo>
    </div>
  )
}

/** Rapor sütun türü (eski sözlük) → Mesaj 37 sütun türü. Sunucu yeni sözlükle (`metin · kod · sayi · tutar · tarih ·
 *  durum · not`) gönderirse olduğu gibi alınır. */
const RAPOR_TURU: Record<string, SutunTuru> = { int: 'sayi', num: 'sayi', pct: 'sayi', vade: 'sayi', money: 'tutar', date: 'tarih', text: 'metin' }
export function raporSutunTuru(c: Pick<HazirSutun, 'tur' | 'sutunTuru'>): SutunTuru {
  // sunucu ekran türü (`sutun_turu`) varsa o; yoksa veri biçiminden (`tur`)
  if (c.sutunTuru) return turAdi(c.sutunTuru)
  return RAPOR_TURU[c.tur] ?? turAdi(c.tur)
}
/** Tablo filtresinin türü: tutar burada TL karşılığıdır, kur yok bayrağı rapor satırında yok → sayı koşulları. */
/** Rapor sütununun filtre türü: TEK kaynak `turDavranisi(tür).filtreTuru`. Tek istisna (gerekçe): rapor tutarları sunucuda
 *  TL'ye çevrilmiş gelir ve satırda kur-yok bayrağı yoktur → `para` (kur yok kovası, TL notu) yerine düz sayı aralığı. */
const filtreTuruRapor = (c: Pick<HazirSutun, 'tur' | 'sutunTuru'>): SutunTuru => {
  const f = turDavranisi(raporSutunTuru(c)).filtreTuru
  return f === 'para' ? 'sayi' : f
}
/** Kısa başlık: sunucunun `kisa_ad`ı; yoksa (sözlükte yok = açıklaması yok) ilk iki kelime; tam ad ipucunda. */
export function raporBasligi(c: Pick<HazirSutun, 'baslik' | 'aciklama' | 'kisaAd'>): { ad: string; tam: string | null } {
  if (c.kisaAd) return { ad: c.kisaAd, tam: c.aciklama ?? (c.kisaAd !== c.baslik ? c.baslik : null) }
  if (c.aciklama) return { ad: c.baslik, tam: c.aciklama }
  const k = kisaAd(c.baslik)
  return { ad: k.ad, tam: k.kesildi ? c.baslik : null }
}

function Grafik({ h }: { h: HazirSonuc }) {
  const g = h.grafik
  if (!g || !g.seri.length) return null
  const degerler = g.seri.map((s) => s.deger).filter((v): v is number => v !== null)
  // karar 5: ölçü tamamen eksikse grafik hiç çizilmez ("veri yok" çubukları yok — tek dürüst satır üstte)
  if (!degerler.length) return null
  const max = Math.max(...degerler)
  // grafik etiketi tablo hücresiyle AYNI biçim (TL tam sayı): ortak yardımcı hucreMetni
  const yaz = (v: number) => hucreMetni(v, g.degerTuru)
  return (
    <div className="dui-printchart">
      {g.tur === 'cizgi' ? (
        <LineChart labels={g.seri.map((s) => s.etiket)} series={[{ key: 'deger', label: h.soru, tone: 0, values: g.seri.map((s) => s.deger) }]} formatValue={yaz} label={`Çizgi grafik · ${h.soru}`} endLabels={false} />
      ) : (
        <div role="list" aria-label={`Çubuk grafik · ${h.soru}`}>
          {g.seri.map((s, i) => (
            <div role="listitem" key={`${s.etiket}-${i}`}>
              <HBar label={s.etiket} value={s.deger} max={max} valueText={s.deger === null ? 'veri yok' : yaz(s.deger)} />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

/** Dayanak (karar 11): çip listesi (turuncu = toplamdan hariç / şüpheli) + "Tam metin" açılır. Tur 78-p (karar): blok
 *  baskıda yok (ikinci sayfaya sarkıyordu); yerine tablonun altında tek satır — kaç kayıttan ve kaç veri yok bilinir kalır. */
function Dayanak({ h, tabloBasar }: { h: HazirSonuc; tabloBasar: boolean }) {
  const [acik, setAcik] = useState(false)
  return (
    <>
    {/* satırları olan tabloda tek satır tablonun altında (kesilen satır bilgisi orada); tablosuz raporda burada */}
    {!tabloBasar && (
      <p className="dui-printonly dui-baski-dayanak" data-testid="rapor-baski-dayanak">
        {baskiDayanakSatiri(h.dayanak)}
      </p>
    )}
    <footer className="dui-noprint dui-dayanak" aria-label="Dayanak">
      <div className="dui-tablo-arac">
        <strong>Dayanak</strong>
        <ul className="dui-ciplistesi" aria-label="Dayanak özeti" data-testid="rapor-dayanak-cipleri">
          {dayanakCipleri(h.dayanak).map((c, i) => (
            <li key={`${c.metin}-${i}`} className={c.dikkat ? 'dui-ciplistesi__cip dui-ciplistesi__cip--dikkat' : 'dui-ciplistesi__cip'} title={c.ipucu} data-dikkat={c.dikkat || undefined}>
              {c.metin}
            </li>
          ))}
        </ul>
        <Button variant="ghost" className="dui-noprint" aria-expanded={acik} onClick={() => setAcik((x) => !x)}>
          Tam metin
        </Button>
      </div>
      <div className="dui-dayanak__tam" hidden={!acik} data-testid="rapor-dayanak-tam">
        <p className="muted" data-testid="rapor-dayanak">
          <strong>Dayanak</strong> · {dayanakSatiri(h.dayanak)}
        </p>
        {h.dayanak.kapsamNotu && <p className="muted">{h.dayanak.kapsamNotu}</p>}
        {h.parametreler && h.parametreler.length > 0 && (
          <p className="muted" data-testid="rapor-parametreler">
            <strong>Parametreler</strong> · {h.parametreler.map((p) => `${p.ad}: ${p.deger}`).join(' · ')}
          </p>
        )}
        {h.dayanak.notlar.map((n) => (
          <p className="muted" key={n}>
            {n}
          </p>
        ))}
      </div>
    </footer>
    </>
  )
}

export function HazirRaporPage({ izinler }: { izinler?: RaporIzinleri } = {}) {
  const me = useCurrentUser()
  // Mesaj 35 karar 1 + BITTI açık soru 4: yoğunluk kişiye, tüm raporlar için (kullanıcı adıyla anahtarlı yerel tercih)
  return (
    <DensityProvider storageKey={yogunlukAnahtari(me.username)}>
      <HazirRaporIcerik izinler={izinler} />
    </DensityProvider>
  )
}

function HazirRaporIcerik({ izinler: izinlerProp }: { izinler?: RaporIzinleri }) {
  // Tur 50-M: rol izinleri (rapor.paylas/zamanla/kur, Tur 50-C) — prop verilmezse /me'den; asıl kilit sunucuda
  const rolIzni = useRaporIzinleri()
  const izinler = { paylas: izinlerProp?.paylas ?? rolIzni.paylas, zamanla: izinlerProp?.zamanla ?? rolIzni.zamanla, kur: izinlerProp?.kur ?? rolIzni.kur }
  const { hazirId = '' } = useParams()
  const { search } = useLocation()
  const { firma, yil, suzgec, setYil } = useFilters()
  const telefon = useMedia(MQ_PHONE)
  const me = useCurrentUser()
  // Tur 78-p: "Sütunlar" düğmesi eylem çubuğunda, PDF'in yanında (basılacak sütunlar oradan değişir)
  const [sutunYeri, setSutunYeri] = useState<HTMLElement | null>(null)
  // Tur 40: tarih aralığı (Tur 39 U2 deseni — adreste bas/bit, yıl yerine). Yalnız aralık alan raporda seçici çizilir;
  // almayan raporda sunucu "uygulanmaz" der (Uygulanmayan süzgeç kartı) — sessizce yok sayılmaz.
  const donem = useUrunAraligi()
  // Tur 41 P: dönem özeti parametreleri (ilk N, hizmet grupları, Tur 46-C sıralama) adresten — ekran, Excel ve zamanlama aynı
  const prm = useDonemParametreleri(hazirId)
  // Tur 42 K1: teslim süresi kırılımı / parçalı alım eşikleri adresten (ekran, Excel, zamanlama ve kayıt aynı değerle)
  const sec = useRaporSecenekleri(hazirId)
  const query = { year: yil ?? undefined, company_id: firma ?? undefined, f: suzgec.f.length ? suzgec.f : undefined, ...donem.sorgu, ...prm.sorgu, ...sec.sorgu }
  // Tur 50-A: sunucudan sayfalı (50 / 100 / 500); tablo filtresi açılınca liste tümüyle istenir (süzme tamamında)
  const kimlik = `${hazirId}?${JSON.stringify(query)}`
  const [sayfaHam, setSayfaHam] = useRaporSayfasi(kimlik)
  const [sayfa, setSayfa] = telefonSayfasi(sayfaHam, setSayfaHam, telefon)
  const [tumKimlik, setTumKimlik] = useState<string | null>(null)
  const tumu = tumKimlik === kimlik
  const istek = { path: { hazir_id: hazirId }, query: tumu ? query : { ...query, offset: sayfa.offset, limit: sayfa.limit } }
  // sayfa değişirken önceki sayfa ekranda kalır (iskelet yalnız ilk açılışta / rapor ya da parametre değişince)
  const q = useQuery({
    queryKey: ['api', '/api/raporlar/hazir/{hazir_id}', istek, kimlik],
    queryFn: ({ signal }) => apiGet('/api/raporlar/hazir/{hazir_id}', istek, signal),
    placeholderData: (onceki, oncekiQ) => (oncekiQ?.queryKey[3] === kimlik ? onceki : undefined),
  })
  const veri: unknown = q.data
  const katalogQ = useApiGet('/api/raporlar/katalog')
  const h = useMemo(() => hazirOku(veri), [veri])
  // Tur 94-C B3: dönem isteyen rapor "Tüm dönemler"de boş durumda verideki son yılı önerir (yıl listesi Özet'le aynı uçtan)
  const donemGerekli = !!h && yil === null && !donem.sorgu.bas && donemGerekliNedeni(h) !== null
  const yillarQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: { company_id: firma ?? undefined } }, { enabled: donemGerekli })
  const sonYil = useMemo(() => {
    const s = yillarQ.data ? dataYears(yillarQ.data.data) : null
    return s && s.size ? Math.max(...s) : null
  }, [yillarQ.data])
  const donemSec = donemGerekli && sonYil !== null ? { yil: sonYil, onSec: () => setYil(sonYil) } : undefined
  useEffect(() => {
    if (h) hazirAralikBildir(h.id, h.aralik === true)   // F40: aralıklı raporun satırından açılan ürün çekmecesi aralığı taşır
  }, [h])
  const konular = useMemo(() => konularOku(katalogQ.data), [katalogQ.data])
  // Tur 77: "Tesise göre" (ikiz rapora gider ya da aynı sayfada motor sonucu); kapı kapalıyken alanlar yok, geçiş çizilmez
  const katalogYetki = useMemo(() => katalogOku(katalogQ.data), [katalogQ.data])
  const gecis = useMemo(() => tesisGecisi(hazirId, h, konular, katalogYetki), [hazirId, h, konular, katalogYetki])
  // Seçim adreste (`tesise_gore=1`): yenilemede ve paylaşılan bağlantıda aynı görünüm; geçişi olmayan okuyanda yok sayılır.
  // `gorunum` anahtarı kullanılmaz: o kayıtlı görünümün kimliğidir (shell/Gorunumler)
  const [adres, setAdres] = useSearchParams()
  const tesisMotor = gecis?.tur === 'motor' && adres.get('tesise_gore') === '1' ? gecis : null
  // Bu sayfadan çıkan bağlantılar seçimi taşımaz: yalnız `tesise_gore` silinir, teslim raporunun `kirilim` seçimi kalır
  const disArama = useMemo(() => {
    const q = new URLSearchParams(search)
    q.delete('tesise_gore')
    const s = q.toString()
    return s ? `?${s}` : ''
  }, [search])
  const tesisDonem = h?.aralik && donem.sorgu.bas && donem.sorgu.bit ? { donem: { bas: donem.sorgu.bas, bit: donem.sorgu.bit } } : {}
  const tesisJson = tesisMotor ? tanimJson({ ...tesisMotor.tanim, ...tesisDonem }, { firma: firma ?? null, yil: yil ?? null, f: suzgec.f }) : null
  const tesisAlanCipi = suzgec.f.filter((x) => !x.startsWith('tesis:')).length
  const tesisUyari = tesisMotor && darTaban(tesisMotor.tanim.taban) && tesisAlanCipi > 0 ? [`${fmtInt(tesisAlanCipi)} alan çipi bu görünüme uygulanmadı (sipariş alanı)`] : []
  const konuAdi = konular.find((k) => k.anahtar === h?.konu)?.ad ?? null
  const kardesId = DONEM_OZETI_KARDES[hazirId]?.id
  const kardesVar = !!kardesId && tumRaporlar(konular).some((r) => r.id === kardesId)
  const [yildiz, setYildiz] = useState(() => yildizlar().includes(hazirId))
  const [zamanla, setZamanla] = useState(false)
  const [kaydet, setKaydet] = useState(false)
  useEffect(() => {
    if (h) sonaEkle(h.id)
  }, [h])
  // Mesaj 30 yayma (Z1): ekranda süzülen rapor tablosu Excel'e aynı `tf` ile (sunucu aynı kuralla süzer)
  const [tf, setTf] = useState<string[]>([])
  // Tur 67-A H2/H4: tablo araması ve başlık sıralaması da Excel'e (indirilen satır = ekrandaki satır, aynı sırayla)
  const [indirmeEki, setIndirmeEki] = useState<TabloIndirmeEki>({})
  const excel = tesisJson
    ? buildUrl('/api/raporlar/excel', null, { tanim: tesisJson, tf: tf.length ? tf : undefined, ...indirmeEkiSorgusu(indirmeEki) })
    : buildUrl('/api/raporlar/hazir/{hazir_id}.xlsx', { hazir_id: hazirId }, { ...query, tf: tf.length ? tf : undefined, ...indirmeEkiSorgusu(indirmeEki) })
  // K1 (Tur 56 · Mesaj 39 karar 5): Excel yalnız eylem çubuğunun "⋯" menüsünde — tablo çatısına konmaz; adres ara/sıra taşır
  // Zamanla + Raporlarım'a kaydet: sayfadaki aralık (aralık alan raporda) ve raporun parametreleri
  const ek = {
    ...(h?.aralik ? donem.sorgu : {}),
    ...(prm.aktif && prm.n !== null ? { n: prm.n } : {}),
    ...(prm.aktif && prm.hizmet.length ? { hizmet: prm.hizmet } : {}),
    ...(prm.aktif ? prm.siraEk : {}),
    ...sec.ek,
  }
  // Tur 77: tesis süzgeci kimlikle saklanır; baskıda adı okuyanın listesinden (kapsam dışı tesisin adı yazılmaz)
  const tesisAdlari = useTesisListesi(null, null, tesisSuzgeciVar(suzgec.f))
  const firmalarQ = useApiGetWithBasis('/api/analytics/companies', undefined, { enabled: firma !== null })
  const firmaAdi = firma !== null ? (parseCompanies(firmalarQ.data?.data).find((c) => c.id === firma)?.label ?? `Firma #${firma}`) : null
  const kapsam = [donem.etiket && h?.aralik ? donem.etiket : yil ? String(yil) : 'tüm dönem', firmaAdi ? `firma ${firmaAdi}` : 'tüm firmalar', ...suzgecEtiketleri(suzgec.f, tesisAdlari)].join(' · ')
  const simdi = new Date().toLocaleString('tr-TR')

  const excelAcik = useExcelAcik()
  const navigate = useNavigate()
  const masaustu = telefon ? 'masaüstünde' : null
  const yukleniyor = h ? null : 'Rapor yükleniyor'
  const benzerAdres = { pathname: '/raporlar/yeni', search: `?${new URLSearchParams([...new URLSearchParams(disArama)].filter(([k]) => k !== 'hazir' && k !== 'benzer').concat([['benzer', h?.konu ?? '']])).toString()}` }
  const duzenleAdres = { pathname: '/raporlar/yeni', search: `?${new URLSearchParams([...new URLSearchParams(disArama)].filter(([k]) => k !== 'hazir').concat([['hazir', hazirId]])).toString()}` }
  // Tur 77: "Tesise göre"nin kurucudaki hâli: aynı motor tanımı, aynı kapsam (aralık yalnız rapor aralık alıyorsa)
  const varyantAdres = {
    pathname: '/raporlar/yeni',
    search: `?${new URLSearchParams([...new URLSearchParams(disArama)].filter(([k]) => k !== 'hazir' && k !== 'varyant' && (h?.aralik || (k !== 'bas' && k !== 'bit'))).concat([['hazir', hazirId], ['varyant', 'tesis']])).toString()}`,
  }
  const kilitli = h?.kilit ? `Rapor kilitli: ${h.kilit}` : null
  // ── Tur 63-H EK-H2: satır çıkarma (motor tanımlı hazır rapor). Hazır rapor HERKES için değişmez: ilk çıkarma tanımın
  // kopyasını Raporlarım'a kaydeder (rapor_adi) ve kopyaya gider. Seçim rapor/parametre değişince sıfırlanır.
  const haricYetki = useMemo(() => haricYetkiOku((veri as { haric_yetki?: unknown } | undefined)?.haric_yetki), [veri])
  const qc = useQueryClient()
  const [secim, setSecim] = useState<{ anahtar: string; m: Map<number, string> }>(() => ({ anahtar: '', m: new Map() }))
  const secili = secim.anahtar === kimlik ? secim.m : new Map<number, string>()
  const [cikar, setCikar] = useState<CikarHedef[] | null>(null)
  // EK-H4: kalıcı kural kurulunca / geri alınınca başarı bildirimi (hata da sessiz kalmaz)
  const [kuralHata, setKuralHata] = useState<string | null>(null)
  const kuralBildirimi = useKuralBildirimi(() => q.refetch(), setKuralHata)
  const cikarma: HazirCikarma | undefined =
    (haricYetki?.duzey || haricYetki?.toplu) && h?.tablo
      ? {
          yetki: haricYetki,
          duzey: haricYetki.duzey,
          secili,
          sec: (hedef, ad, on) => {
            const m = new Map(secili)
            if (on) m.set(hedef, ad)
            else m.delete(hedef)
            setSecim({ anahtar: kimlik, m })
          },
          ac: setCikar,
        }
      : undefined
  const cikarKapsami = hazirKapsami({ yil: yil ?? null, firma: firma ?? null, f: suzgec.f }, h?.aralik && donem.sorgu.bas && donem.sorgu.bit ? { bas: donem.sorgu.bas, bit: donem.sorgu.bit } : null)
  // ── Tur 67-A H3: Paylaş → kopya (Raporlarım) + paylaşım penceresi o kopya için. Ad çakışırsa (409) sıradaki ek denenir.
  const [paylasKopya, setPaylasKopya] = useState<{ mesgul: boolean; rapor: { id: number; ad: string } | null; acik: boolean; hata: string | null }>({ mesgul: false, rapor: null, acik: false, hata: null })
  async function paylasKopyasi() {
    if (!h || paylasKopya.mesgul) return
    setPaylasKopya({ mesgul: true, rapor: null, acik: false, hata: null })
    const govde = hazirKayitGovdesi(hazirId, { firma: firma ?? null, yil: yil ?? null, f: suzgec.f }, ek, null)
    try {
      for (let n = 1; n <= 20; n++) {
        const ad = `${h.soru.slice(0, 64)} (paylaşım${n > 1 ? ` ${n}` : ''})`
        try {
          const r = (await apiSend('POST', '/api/raporlar', { body: { name: ad, hazir: govde } })) as { id?: unknown } | undefined
          await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar'] })
          if (typeof r?.id !== 'number') throw new Error('Kopya kaydedildi ama kimliği okunamadı — Raporlarım’dan paylaşın')
          setPaylasKopya({ mesgul: false, rapor: { id: r.id, ad }, acik: true, hata: null })
          return
        } catch (e) {
          if (e instanceof SendError && e.status === 409) continue
          throw e
        }
      }
      throw new Error('Aynı adla çok kopya var — Raporlarım’dan birini paylaşın')
    } catch (e) {
      setPaylasKopya({ mesgul: false, rapor: null, acik: false, hata: e instanceof Error ? e.message : 'Kopya kaydedilemedi' })
    }
  }
  async function cikarildi(r: CikarSonucu) {
    const ad = cikar?.length === 1 ? (cikar[0]?.ad ?? '') : `${cikar?.length ?? 0} satır`
    setKuralHata(null)
    setCikar(null)
    setSecim({ anahtar: '', m: new Map() })
    if (r.kopya && r.raporId !== null) {
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar'] })
      navigate(`/raporlar/${r.raporId}${disArama}`)
      return
    }
    await q.refetch()   // kalıcı kural: kopya yok, hazır rapor yeniden hesaplanır
    kuralBildirimi.kuruldu(r, ad)
  }

  return (
    <PageFrame as="section" density="pano" className="page dui-listpage">
      {/* baskı üst/alt bilgisi (karar 9): her sayfada tekrar eder */}
      <div className="dui-printonly dui-print-ust" aria-hidden="true">
        {baskiOneki(me)} · {h?.soru ?? 'Rapor'}
      </div>
      <div className="dui-printonly dui-print-alt" aria-hidden="true">
        {me.username} · {simdi} · {kapsam}
      </div>
      {/* Tur 88-P: dönem özeti baskısının ilk sayfası (yalnız baskıda) */}
      {h && <YoneticiOzeti h={h} />}
      <SutunDugmesiYeriContext.Provider value={sutunYeri}>
      <RaporCercevesi
        cubuk={
          <EylemCubugu
            yol={
              <>
                <Link className="dui-noprint" to={{ pathname: '/raporlar', search: disArama }}>
                  Raporlar
                </Link>
                <span className="dui-noprint" aria-hidden="true">
                  {' › '}
                </span>
                {konuAdi && <span className="muted dui-noprint">{konuAdi} ›</span>}
              </>
            }
            baslik={h?.soru ?? 'Rapor'}
            baslikIpucu={h?.soru}
            // Mesaj 35 karar 3: "Bu soru hazır rapordur…" küçük etiket (tür rozeti); uzun metin ipucunda
            tur={h ? 'hazır rapor' : null}
            turIpucu={h && !h.motor ? HAZIR_NOTU : undefined}
            turTestId={h && !h.motor ? 'hazir-sayfa-notu' : undefined}
            ek={
              <>
                {gecis && (
                  <span className="dui-noprint" data-testid="rapor-tesis-gecis">
                    <Segmented
                      label="Rapor görünümü"
                      options={[
                        { value: 'genel', label: 'Genel' },
                        { value: 'tesis', label: 'Tesise göre' },
                      ]}
                      value={(gecis.tur === 'ikiz' ? gecis.secili : tesisMotor !== null) ? 'tesis' : 'genel'}
                      onChange={(v) => {
                        if (gecis.tur === 'ikiz') {
                          navigate({ pathname: `/raporlar/hazir/${encodeURIComponent(v === 'tesis' ? gecis.tesisId : gecis.genelId)}`, search: disArama })
                          return
                        }
                        setAdres(
                          (o) => {
                            const q = new URLSearchParams(o)
                            if (v === 'tesis') q.set('tesise_gore', '1')
                            else q.delete('tesise_gore')
                            return q
                          },
                          { replace: true },
                        )
                      }}
                    />
                  </span>
                )}
                {!telefon && <DensityToggle />}
                {!telefon && <span ref={setSutunYeri} className="dui-noprint" data-testid="rapor-sutun-yeri" />}
                {h?.aralik && !prm.aktif && <TarihAraligiSecici aralik={donem.aralik} yil={donem.yil} onChange={donem.ayarla} />}
              </>
            }
            izinler={izinler}
            eylemler={{
              excel: { onClick: () => void indir(excel), url: excel, kilit: !excelAcik ? ACTIONS.excel.kapaliNeden : yukleniyor },
              pdf: { onClick: () => window.print(), kilit: yukleniyor },
              // Tur 67-A H3: hazır rapor herkesin kütüphanesinde, değişmez — Paylaş raporun o anki halini Raporlarım'a kopya
              // kaydeder (satır çıkarmadaki kopya yolu) ve paylaşım penceresini o kopya için açar. Kopya = rapor kurmak.
              paylas: {
                onClick: () => void paylasKopyasi(),
                kilit: kilitli ?? (izinler.kur === false ? 'Paylaşım için Raporlarım’a kopya gerekir — rolünüz rapor kurmaya izin vermiyor' : null) ?? (masaustu && 'Paylaşma masaüstünde') ?? (paylasKopya.mesgul ? 'Kopya kaydediliyor' : null) ?? yukleniyor,
                ipucu: 'Raporun bu hali Raporlarım’a kopya kaydedilir, paylaşım o kopyadan',
                // Tur 77: "Tesise göre" motor tanımıdır: kaydet, paylaş ve zamanla kurucuda normal çalışır, burada kilitli durmaz
                gizli: tesisMotor !== null,
              },
              zamanla: { onClick: () => setZamanla(true), kilit: kilitli ?? (masaustu && 'Zamanlama masaüstünde') ?? yukleniyor, gizli: tesisMotor !== null },
              kaydet: { onClick: () => setKaydet(true), kilit: kilitli ?? (masaustu && 'Kaydetme masaüstünde') ?? yukleniyor, ipucu: 'Raporlarım’a kaydet', gizli: tesisMotor !== null },
              duzenle: tesisMotor
                ? { ad: 'Kendin kur’da aç', onClick: () => navigate(varyantAdres), kilit: (masaustu && 'Kurma masaüstünde') ?? yukleniyor, ipucu: 'Tesise göre tanımla kurucuda açılır; kaydet, paylaş ve zamanla orada' }
                : h?.motor
                  ? { ad: 'Düzenle', onClick: () => navigate(duzenleAdres), kilit: masaustu && 'Düzenleme masaüstünde', ipucu: 'Bu raporu kurucuda düzenle (kaydedince kopyanız olur)' }
                  : { ad: 'Benzerini kur', onClick: () => navigate(benzerAdres), kilit: (masaustu && 'Kurma masaüstünde') ?? yukleniyor, ipucu: HAZIR_NOTU },
              yildiz: { onClick: () => setYildiz(yildizDegistir(hazirId).includes(hazirId)), basili: yildiz, ipucu: yildiz ? 'Yıldızı kaldır' : 'Yıldızla' },
            }}
          />
        }
        parametreOzeti={kapsam}
        parametreler={
          prm.aktif ? (
            <DonemParametreleri hazirId={hazirId} donem={donem} kardesVar={kardesVar} secenekler={h?.siraSecenekleri ?? null} />
          ) : sec.aktif || h?.aralik ? (
            // yeniden yüklenirken şerit kaybolmaz (parametre değişince yanıt yenilenir): aralık bilgisi yanıttan, yoksa adresten
            <RaporSecenekleri hazirId={hazirId} donem={donem} aralikli={h ? h.aralik === true : donem.aralik !== null} />
          ) : undefined
        }
      >
        {!telefon && h && <ZamanlaDialog kaynak={{ hazirId }} ad={h.soru} open={zamanla} onClose={() => setZamanla(false)} ek={ek} ceyrek={h.aralik === true} izin={izinler} />}
        {!telefon && h && <HazirKaydetDialog hazirId={hazirId} ad={h.soru} open={kaydet} onClose={() => setKaydet(false)} ek={ek} ceyrek={h.aralik === true} izin={izinler} />}
        {q.isError && <ErrorState title="Rapor açılamadı" message={errorText(q.error)} onRetry={() => void q.refetch()} />}
        {!h && q.isLoading && <Skeleton label="Rapor hazırlanıyor" />}
        {paylasKopya.rapor && (
          <p className="muted" role="status" data-testid="paylas-kopya-notu" title={`“${paylasKopya.rapor.ad}” — hazır rapor değişmedi; paylaşım bu kopyadan`}>
            Paylaşım için Raporlarım’a kopyası kaydedildi
          </p>
        )}
        {paylasKopya.hata && (
          <NoticeCard kind="kismi" title="Paylaşım açılamadı">
            {paylasKopya.hata}
          </NoticeCard>
        )}
        {!telefon && paylasKopya.rapor && (
          <PaylasDialog raporId={paylasKopya.rapor.id} ad={paylasKopya.rapor.ad} open={paylasKopya.acik} onClose={() => setPaylasKopya((x) => ({ ...x, acik: false }))} izin={izinler} />
        )}
        {h && tesisMotor && tesisJson && (
          <MotorVaryantSonucu json={tesisJson} baslik={h.soru} not={tesisMotor.not} uyarilar={tesisUyari} tf={tf} onTf={setTf} onIndirmeEki={setIndirmeEki} />
        )}
        {h && !tesisMotor && (
          <HazirGovde
            h={h}
            onTf={setTf}
            onIndirmeEki={setIndirmeEki}
            refTarih={veriTarihi(veri)}
            sayfalama={{ sayfa, setSayfa, tumunuYukle: () => setTumKimlik(kimlik) }}
            cikarma={cikarma}
            donemSec={donemSec}
          />
        )}
        {!tesisMotor && cikarma && secili.size > 0 && (
          <SelectionBar
            count={secili.size}
            unit="satır"
            onClear={() => setSecim({ anahtar: '', m: new Map() })}
            actions={[
              {
                key: 'cikar',
                label: `Rapordan çıkar (${secili.size})`,
                icon: 'circle-minus',
                primary: true,
                enabled: cikarma.yetki.cikarabilir,
                reason: menuYetkisi(cikarma.yetki).neden ?? undefined,
                onClick: () => setCikar([...secili.entries()].map(([hedef, ad]) => ({ hedef, ad }))),
                testId: 'secim-cikar',
              },
            ]}
          />
        )}
        {cikar && cikarma?.duzey && h && (
          <CikarDialog
            hedefler={cikar}
            duzey={cikarma.duzey}
            yetki={cikarma.yetki}
            kaynak={{ tur: 'hazir', hazirId, kapsam: cikarKapsami }}
            sonuc={null}
            simdiki={null}
            raporAdiVarsayilan={`${h.soru} (kopyam)`.slice(0, 80)}
            onClose={() => setCikar(null)}
            onBitti={(r) => void cikarildi(r)}
          />
        )}
        {kuralHata && (
          <NoticeCard kind="kismi" title="Kural işlemi tamamlanamadı">
            {`${kuralHata} — rapor değişmedi.`}
          </NoticeCard>
        )}
        {kuralBildirimi.eleman}
      </RaporCercevesi>
      </SutunDugmesiYeriContext.Provider>
    </PageFrame>
  )
}

/** Rapor gövdesi (cevap → sayılar → tablo [+ Grafik düğmesi] → dayanak) — rapor sayfası ve "Onun gözüyle" önizlemesi
 * ortak. Mesaj 35: cevap başlık boyunda (afiş kartı yok), KPI tek şerit, grafik "Grafik" düğmesinin arkasında (trend
 * çizgisi varsayılan açık, çubuk kapalı; ölçü tamamen eksikse grafik hiç yok, yerine tek dürüst satır).
 * `refTarih` (Z5): tablonun göreli tarihi yanıtın veri tarihine göre (`reference_date`); yoksa bugün. */
export function HazirGovde({ h, onTf, refTarih, sayfalama, cikarma, onIndirmeEki, kesimNotu, donemSec }: { h: HazirSonuc; onTf?: (tf: string[]) => void; refTarih?: string; sayfalama?: HazirSayfalama; cikarma?: HazirCikarma; onIndirmeEki?: (ek: TabloIndirmeEki) => void; kesimNotu?: string; donemSec?: DonemSecimi }) {
  const eksik = olcuEksik(h)
  const grafikVar = !!h.grafik && h.grafik.seri.some((s) => s.deger !== null)
  const [grafik, setGrafik] = useState(() => h.grafik?.tur === 'cizgi')
  const grafikDugmesi = grafikVar ? (
    <Button icon="chart-column" aria-pressed={grafik} variant={grafik ? 'primary' : 'default'} onClick={() => setGrafik((x) => !x)}>
      Grafik
    </Button>
  ) : null
  const t = h.tablo
  // Mesaj 37 karar 2/6: kabın genişliği gövdenin DIŞ kabından ölçülür (kart sarılınca değişmez); tavanda kart tabloya
  // sarılır ve cevap · sayılar · tablo · dayanak aynı ortalanmış sütunda durur
  const govdeRef = useRef<HTMLDivElement>(null)
  // Tur 86-he: telefonda cevabın altındaki yöntem paragrafı "Bu sayfa hakkında"ya (dayanak kaybolmaz), cevap KPI'ların üstünde
  const telefon = useMedia(MQ_PHONE)
  const disKap = useElementWidth(govdeRef, undefined, [!!t])
  const icKap = disKap === null ? null : Math.max(0, disKap - KART_YAN_PAYI)
  const [sarma, setSarma] = useState<number | null>(null)
  const sutunGen = sarma === null ? null : sarma + KAYDIRMA_PAYI + KART_YAN_PAYI
  // Tur 88-P: grafikli ya da dar (≤ BASKI_DIKEY_SUTUN sütun) rapor A4 DİKEY basılır (print.css `@page dikey`); geniş tablo yatay kalır
  const baskiDikey = !t || t.sutunlar.length <= BASKI_DIKEY_SUTUN
  return (
    <div ref={govdeRef} className={baskiDikey ? 'dui-rapor-govde dui-baski-dikey' : 'dui-rapor-govde'}>
      <div className={sutunGen === null ? 'dui-rapor-sutun' : 'dui-rapor-sutun dui-rapor-sutun--sarili'} style={sutunGen === null ? undefined : { maxWidth: sutunGen }} data-testid="rapor-sutun">
      <div className="dui-cevap">
        <p className="dui-cevap__metin" data-testid="rapor-cevap">
          {h.cevap}
        </p>
        {h.aciklama &&
          (telefon ? (
            <Bilgi label="Yöntem" title="Yöntem" testId="rapor-yontem-bilgi">
              {h.aciklama}
            </Bilgi>
          ) : (
            // Tur 88-C (kural A5): ilk ekranda tek satır; sığmayan yöntem notunun tamamı (i) içinde
            <TekSatirMetin as="p" className="dui-cevap__aciklama" baslik="Yöntem" testId="rapor-yontem">
              {h.aciklama}
            </TekSatirMetin>
          ))}
      </div>
      {h.sayilar.length > 0 && <Sayilar h={h} />}
      {h.dayanak.uygulanmayan.length > 0 && (
        <NoticeCard kind="kismi" title="Uygulanmayan süzgeç">
          {h.dayanak.uygulanmayan.join(' · ')}
        </NoticeCard>
      )}
      {eksik && (
        <p className="dui-eksik-olcu" data-testid="rapor-eksik-olcu">
          <strong>{eksik.baslik}: veri yok</strong>
          {eksik.neden ? ` — ${eksik.neden}` : ''}
        </p>
      )}
      {grafik && grafikVar && !t && <Grafik h={h} />}
      {/* Mesaj 37: sayım, notlar, filtreler, Grafik ve Excel tablonun kendi başlık satırında (çatı) — kart başlığı yok */}
      {t && (
        <Card className="dui-cati-kart">
          <Tablo h={h} onTf={onTf} refTarih={refTarih} grafikDugmesi={grafikDugmesi} kap={icKap} onSarma={setSarma} grafikIcerik={grafik && grafikVar ? <Grafik h={h} /> : null} sayfalama={sayfalama} cikarma={cikarma} onIndirmeEki={onIndirmeEki} kesimNotu={kesimNotu} donemSec={donemSec} />
        </Card>
      )}
      {!t && grafikDugmesi && <div className="dui-tablo-arac dui-noprint">{grafikDugmesi}</div>}
      <Dayanak h={h} tabloBasar={!!t?.satirlar.length} />
      </div>
    </div>
  )
}
