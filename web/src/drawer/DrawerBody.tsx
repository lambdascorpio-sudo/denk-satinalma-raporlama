import { useApiGet } from '../api/query'
import { kapsamli, useCekmeceKapsami } from './cekmeceYoneticisi'
import type { ReactNode } from 'react'
import { OverflowTabs, type IconName, type OverflowTabItem, type SekmeDiziniOgesi } from '../ui'
import { parseOrderDetail, parseOrderProcess, parseSupplierDetail, str } from '../pages/satinalma/veri'
import type { DrawerRef } from './drawerState'
import { OrderBody } from './SiparisCekmece'
import { SupplierBody, TedarikciTeklifSatirlari, parseTeklifKalemleri } from './TedarikciCekmece'
import { ProductBody } from './UrunCekmece'
import { KalemBody } from './KalemCekmece'
import { FirmaBody, firmaLabel, parseFirmalar } from './FirmaCekmece'
import { IcgoruUstSinir } from './Icgoru'
import { KarsilastirBody } from './KarsilastirCekmece'
import { SekmeDizini } from '../ui'
import { SiparisKalemleri2, SiparisOzet2, SiparisSureci2, SiparisTeklifleri2, TedarikciGecmisi } from './SiparisCekmece'
import { AyniUrunAlimlari, KalemOzet2, KalemSonAlim, KalemTeslimatlari } from './KalemCekmece'
import { TalepIcerik, talepBasligi, talepSayilari } from './TalepCekmece'
import { TesisCekmecesi, TesisOzetSekmesi, tesisBasligi, useTesisSayilari } from './TesisCekmecesi'
import {
  TedarikciFirmaYilSekmesi,
  TedarikciFiyatSekmesi,
  TedarikciKarneSekmesi,
  TedarikciOzet,
  TedarikciSiparisSekmesi,
  TedarikciUrunlerSekmesi,
  tedarikciSayilari,
} from './TedarikciSekmeleri'
import { UrunFiyatSekmesi, UrunOzet, UrunTedarikcilerSekmesi, UrunYillarSekmesi, urunSayilari } from './UrunSekmeleri'
import { UrunSiparisleri } from './UrunCekmece'
import { FirmaEgilimSekmesi, FirmaKategorilerSekmesi, FirmaOzetR2, FirmaTedarikcilerSekmesi, firmaSayilari, useFirmaProfil } from './FirmaSekmeleri'

const TITLES: Record<DrawerRef['kind'], string> = {
  siparis: 'Sipariş',
  tedarikci: 'Tedarikçi',
  urun: 'Ürün',
  kalem: 'Kalem',
  firma: 'Firma',
  karsilastir: 'Karşılaştır',
  talep: 'Talep',
  tesis: 'Tesis',
}

/** Başlığın üstündeki tür etiketi ve simgesi (Mesaj 25 bölge 1: tür etiketi + simge · ad). */
export const TUR_ETIKET: Readonly<Record<DrawerRef['kind'], string>> = TITLES
export const TUR_SIMGE: Record<DrawerRef['kind'], IconName> = {
  siparis: 'clipboard-list',
  tedarikci: 'building',
  urun: 'tag',
  kalem: 'hash',
  firma: 'layers',
  karsilastir: 'columns-3',
  // Tur 37-C: tasarım (mesaj25) 'file-text' — ui simge setine eklendi
  talep: 'file-text',
  tesis: 'building',
}

/** Veri gelmeden (ya da gelmezse) gösterilen başlık. */
export function drawerTitle(ref: DrawerRef): string {
  if (ref.kind === 'karsilastir') return TITLES.karsilastir
  return `${TITLES[ref.kind]} #${ref.id}`
}

/** Çekmece başlığı: kaydın adı (sipariş no / tedarikçi adı / ürün adı); yoksa "Tür #id". */
export function labelFromData(ref: DrawerRef, data: unknown): string {
  if (data === undefined || ref.kind === 'karsilastir') return drawerTitle(ref)
  if (ref.kind === 'siparis') return parseOrderDetail(data)?.orderNo ?? drawerTitle(ref)
  if (ref.kind === 'tedarikci') return parseSupplierDetail(data)?.name ?? drawerTitle(ref)
  if (ref.kind === 'kalem') return kalemLabel(ref, undefined)
  if (ref.kind === 'talep') return talepBasligi(data) ?? drawerTitle(ref)
  if (ref.kind === 'tesis') return tesisBasligi(ref.id, data) ?? drawerTitle(ref)
  if (ref.kind === 'firma') {
    const list = parseFirmalar((data as { data?: unknown } | null)?.data)
    return firmaLabel(list.find((f) => f.id === ref.id) ?? null) ?? drawerTitle(ref)
  }
  const p = (data as { product?: { name?: unknown } } | null)?.product
  return str(p?.name) ?? drawerTitle(ref)
}

/** Kalem başlığı/kırıntısı: kalemin siparişindeki ürün adı (sipariş verisi `data`); yoksa "Kalem #id". */
export function kalemLabel(ref: DrawerRef, orderData: unknown): string {
  const o = orderData === undefined ? null : parseOrderDetail(orderData)
  return o?.items.find((i) => i.id === ref.id)?.product ?? drawerTitle(ref)
}

type OnOpen = (r: DrawerRef) => void

/**
 * İlk sekme Özet (Tur 22-B, mesaj18 §B: sekmeler 5→3; İçgörü Özet'in başında, ilk 3 + "Tümü (N)").
 * Eski derin bağlantılar: `aktifSekme` (İçgörü tek yerde — Tur 36-C).
 */
export const DEFAULT_TAB: Record<DrawerRef['kind'], string> = { siparis: 'ozet', tedarikci: 'ozet', urun: 'ozet', kalem: 'ozet', firma: 'ozet', karsilastir: 'ozet', talep: 'ozet', tesis: 'ozet' }

/**
 * Eski derin bağlantılar (Tur 36-C, Mesaj 25 r2): İçgörüler artık tek yerde — tedarikçide Karne, üründe Fiyat geçmişi,
 * firmada Eğilim. Tedarikçinin `firmalar` anahtarı artık "Firmalar ve yıllar" sekmesidir (eskiden Özet'e düşerdi).
 */
const ICGORU_SEKMESI: Partial<Record<DrawerRef['kind'], string>> = { tedarikci: 'karne', urun: 'fiyat', firma: 'egilim' }

export function aktifSekme(ref: DrawerRef): string {
  const t = ref.tab ?? DEFAULT_TAB[ref.kind]
  if (ref.kind === 'karsilastir') return t
  if (t === 'icgoru') return ICGORU_SEKMESI[ref.kind] ?? 'ozet'
  // Tur 36-B (Mesaj 25 r2): sipariş Karne sekmesi kalktı (süreler Süreç'te) · kalem Fiyat → Özet'in ana görseli
  if (ref.kind === 'siparis' && t === 'karne') return 'surec'
  if (ref.kind === 'kalem' && t === 'fiyat') return 'ozet'
  return t
}

/** Özet'in başındaki İçgörü: ilk 3 satır, fazlası "Tümü (N)" ile açılır. */
const OZET_ICGORU_EN_COK = 3

/**
 * Çekmece sekme tanımı (Tur 36-A, Mesaj 25 K2): sekme → soru → içerik. Çekmece başına 4–6 sekme; her sekme tek soruyu
 * cevaplar ve sayı rozeti taşır. Dalga 2 her çekmecenin yeni tanımını `CEKMECE_TANIMLARI`'na yazar; tanımı olmayan tür
 * bugünkü sekmeleriyle (uyum katmanı `eskiSekmeTanimi`) açılır.
 */
export interface SekmeBaglami {
  drawerRef: DrawerRef
  onOpen: OnOpen
  onTab: (tab: string) => void
}
export interface CekmeceSekmesi {
  key: string
  label: string
  /** sekmenin cevapladığı tek soru (sekmenin üzerine gelince; Özet'teki sekme dizini) */
  soru: string
  /** sayı rozeti; null/undefined = rozet yok (0 uydurulmaz) */
  sayi?: number | null
  icerik: (b: SekmeBaglami) => ReactNode
}
export interface CekmeceTanimi {
  sekmeler: CekmeceSekmesi[]
  varsayilan: string
}
/** sekme anahtarı → sayı (veriden; yoksa yazılmaz) */
export type SekmeSayilari = Partial<Record<string, number | null>>
export type TanimUretici = (ref: DrawerRef, sayilar: SekmeSayilari) => CekmeceTanimi

/** Sekme kurucu (Dalga 2): anahtar, ad, soru, sayı rozeti, içerik. */
const yeni = (key: string, label: string, soru: string, sayi: number | null | undefined, icerik: (b: SekmeBaglami) => ReactNode): CekmeceSekmesi => ({ key, label, soru, sayi, icerik })

/** Özet'in "Sekmelerde" dizini tanımın kendisinden (sayılar Özet'in elindeki veriden) — tek kaynak. */
const dizinOf = (uret: TanimUretici, ref: DrawerRef) => (sayilar: SekmeSayilari) => sekmeDiziniOgeleri(uret(ref, sayilar), 'ozet')

/** Tur 36-C — Tedarikçi (m25-tedarikci-r): 6 sekme, her biri tek soru. Eski Teklifler sekmesi derin bağlantıyla açılır. */
const tedarikciTanimi: TanimUretici = (_ref, s) => ({
  varsayilan: 'ozet',
  sekmeler: [
    yeni('ozet', 'Özet', 'Ne kadar alıyoruz, eğilim ne?', undefined, ({ drawerRef, onTab }) => <TedarikciOzet id={drawerRef.id} onTab={onTab} dizin={dizinOf(tedarikciTanimi, drawerRef)} />),
    yeni('urunler', 'Ürünler', 'Bu tedarikçiden ne alıyoruz?', s.urunler, ({ drawerRef, onOpen }) => <TedarikciUrunlerSekmesi id={drawerRef.id} onOpen={onOpen} />),
    yeni('fiyat', 'Fiyat', 'Fiyatları piyasaya göre nasıl?', undefined, ({ drawerRef, onOpen }) => <TedarikciFiyatSekmesi id={drawerRef.id} onOpen={onOpen} />),
    yeni('karne', 'Karne', 'Teslimde güvenilir mi, veri eksik mi?', undefined, ({ drawerRef, onOpen }) => <TedarikciKarneSekmesi id={drawerRef.id} onOpen={onOpen} />),
    yeni('siparisler', 'Siparişler', 'Hangi siparişler verildi?', s.siparisler, ({ drawerRef, onOpen }) => <TedarikciSiparisSekmesi id={drawerRef.id} onOpen={onOpen} />),
    yeni('teklifler', 'Teklifler', 'Bu tedarikçiden hangi teklifler alındı?', s.teklifler, ({ drawerRef, onOpen }) => <TedarikciTeklifSatirlari id={drawerRef.id} onOpen={onOpen} />),
    yeni('firmalar', 'Firmalar ve yıllar', 'Kim, ne zaman alıyor?', undefined, ({ drawerRef, onOpen }) => <TedarikciFirmaYilSekmesi id={drawerRef.id} onOpen={onOpen} />),
  ],
})

/** Tur 36-C — Ürün (m25-urun-r). */
const urunTanimi: TanimUretici = (_ref, s) => ({
  varsayilan: 'ozet',
  sekmeler: [
    yeni('ozet', 'Özet', 'Fiyat nasıl değişti?', undefined, ({ drawerRef, onTab, onOpen }) => <UrunOzet id={drawerRef.id} onTab={onTab} onOpen={onOpen} dizin={dizinOf(urunTanimi, drawerRef)} />),
    yeni('fiyat', 'Fiyat geçmişi', 'Her alım nerede, hangi alımda sıçradı?', s.fiyat, ({ drawerRef, onOpen }) => <UrunFiyatSekmesi id={drawerRef.id} onOpen={onOpen} />),
    // satırlar tedarikçi × para birimi (X6); sekme sayısı TEDARİKÇİ sayısıdır
    yeni('tedarikciler', 'Tedarikçiler', 'Şu an kim en ucuz?', s.tedarikciler, ({ drawerRef, onOpen }) => <UrunTedarikcilerSekmesi id={drawerRef.id} onOpen={onOpen} />),
    // uç kalem düzeyinde döner; sipariş sayısı rozeti uydurulmaz (gerçek toplam listenin başlığında)
    yeni('siparisler', 'Siparişler', 'Hangi siparişlerde alındı?', undefined, ({ drawerRef, onOpen }) => <UrunSiparisleri id={drawerRef.id} onOpen={onOpen} />),
    yeni('yillar', 'Yıllar', 'Yıldan yıla ne kadar alındı?', s.yillar, ({ drawerRef }) => <UrunYillarSekmesi id={drawerRef.id} />),
  ],
})

/** Tur 36-C — Firma (m25-firma-r). */
const firmaTanimi: TanimUretici = (_ref, s) => ({
  varsayilan: 'ozet',
  sekmeler: [
    yeni('ozet', 'Özet', 'Harcama kimde toplanıyor?', undefined, ({ drawerRef, onOpen, onTab }) => <FirmaOzetR2 id={drawerRef.id} onOpen={onOpen} onTab={onTab} dizin={dizinOf(firmaTanimi, drawerRef)} />),
    yeni('egilim', 'Eğilim', 'Harcama nasıl değişiyor?', undefined, ({ drawerRef, onOpen }) => <FirmaEgilimSekmesi id={drawerRef.id} onOpen={onOpen} />),
    yeni('tedarikciler', 'Tedarikçiler', 'Kimlerden alıyoruz?', s.tedarikciler, ({ drawerRef, onOpen }) => <FirmaTedarikcilerSekmesi id={drawerRef.id} onOpen={onOpen} />),
    yeni('kategoriler', 'Kategoriler', 'Neye harcıyoruz?', s.kategoriler, ({ drawerRef }) => <FirmaKategorilerSekmesi id={drawerRef.id} />),
  ],
})


/** Tesis: 5 sekme; sayılar veriden, bilinmeyen rozet yazılmaz. */
const tesisTanimi: TanimUretici = (_ref, s) => ({
  varsayilan: 'ozet',
  sekmeler: [
    yeni('ozet', 'Özet', 'Bu tesis ne harcıyor, kimden alıyor?', undefined, ({ drawerRef, onOpen, onTab }) => <TesisOzetSekmesi id={drawerRef.id} onOpen={onOpen} onTab={onTab} />),
    yeni('tedarikciler', 'Tedarikçiler', 'Bu tesis kimden alıyor?', s.tedarikciler, ({ drawerRef, onOpen, onTab }) => <TesisCekmecesi id={drawerRef.id} tab="tedarikciler" onOpen={onOpen} onTab={onTab} />),
    yeni('urunler', 'Ürünler', 'Bu tesis ne alıyor?', s.urunler, ({ drawerRef, onOpen, onTab }) => <TesisCekmecesi id={drawerRef.id} tab="urunler" onOpen={onOpen} onTab={onTab} />),
    yeni('siparisler', 'Siparişler', 'Bu tesisin kalemi hangi siparişlerde?', s.siparisler, ({ drawerRef, onOpen, onTab }) => <TesisCekmecesi id={drawerRef.id} tab="siparisler" onOpen={onOpen} onTab={onTab} />),
    yeni('gecikmis', 'Gecikmiş', 'Bu tesiste termini geçen ne var?', s.gecikmis, ({ drawerRef, onOpen, onTab }) => <TesisCekmecesi id={drawerRef.id} tab="gecikmis" onOpen={onOpen} onTab={onTab} />),
  ],
})

/** Dalga 2: yeni çekmece tanımları (tür → tanım). Tanımı olmayan tür uyum katmanıyla bugünkü sekmelerinde açılır. */
export const CEKMECE_TANIMLARI: Partial<Record<DrawerRef['kind'], TanimUretici>> = {
  tedarikci: tedarikciTanimi,
  urun: urunTanimi,
  firma: firmaTanimi,
  tesis: tesisTanimi,
  siparis: (_ref, sayilar) =>
    tanimKur([
      { key: 'ozet', label: 'Özet', soru: 'Sipariş nerede, gecikiyor mu?', icerik: (b, d) => <SiparisOzet2 id={b.drawerRef.id} onOpen={b.onOpen} dizin={<>{d}{icgoruAltta(b)}</>} /> },
      { key: 'kalemler', label: 'Kalemler', soru: 'Ne sipariş edildi, ne geldi, ne faturalandı?', sayi: sayilar.kalemler, icerik: (b) => <SiparisKalemleri2 id={b.drawerRef.id} onOpen={b.onOpen} /> },
      { key: 'surec', label: 'Süreç', soru: 'Süreç nerede takıldı?', icerik: (b) => <SiparisSureci2 id={b.drawerRef.id} onOpen={b.onOpen} /> },
      { key: 'teklifler', label: 'Teklifler', soru: 'En iyi teklif seçildi mi?', sayi: sayilar.teklifler, icerik: (b) => <SiparisTeklifleri2 id={b.drawerRef.id} onOpen={b.onOpen} /> },
      { key: 'gecmis', label: 'Tedarikçi geçmişi', soru: 'Bu tedarikçiden başka ne aldık?', sayi: sayilar.gecmis, icerik: (b) => <TedarikciGecmisi id={b.drawerRef.id} onOpen={b.onOpen} /> },
    ]),
  kalem: (_ref, sayilar) =>
    tanimKur([
      { key: 'ozet', label: 'Özet', soru: 'Bu fiyat pahalı mı?', icerik: (b, d) => <KalemOzet2 id={b.drawerRef.id} onOpen={b.onOpen} dizin={<>{d}{icgoruAltta(b)}</>} /> },
      { key: 'sonalim', label: 'Son alım', soru: 'Son alımlara göre ne değişti?', icerik: (b) => <KalemSonAlim id={b.drawerRef.id} onOpen={b.onOpen} /> },
      { key: 'teslimatlar', label: 'Teslimatlar', soru: 'Ne zaman, ne kadar geldi?', sayi: sayilar.teslimatlar, icerik: (b) => <KalemTeslimatlari id={b.drawerRef.id} /> },
      { key: 'alimlar', label: 'Aynı ürünün alımları', soru: 'Bu ürün başka nasıl alındı?', icerik: (b) => <AyniUrunAlimlari id={b.drawerRef.id} onOpen={b.onOpen} /> },
    ]),
  talep: (_ref, sayilar) =>
    tanimKur([
      { key: 'ozet', label: 'Özet', soru: 'Talep hangi aşamada?', icerik: (b, d) => <TalepIcerik id={b.drawerRef.id} tab="ozet" onOpen={b.onOpen} dizin={d} /> },
      { key: 'kalemler', label: 'Kalemler', soru: 'Ne istendi?', sayi: sayilar.kalemler, icerik: (b) => <TalepIcerik id={b.drawerRef.id} tab="kalemler" onOpen={b.onOpen} /> },
      { key: 'teklifler', label: 'Teklifler', soru: 'Hangi teklifler geldi?', sayi: sayilar.teklifler, icerik: (b) => <TalepIcerik id={b.drawerRef.id} tab="teklifler" onOpen={b.onOpen} /> },
      { key: 'siparisler', label: 'Siparişler', soru: 'Hangi siparişe dönüştü?', sayi: sayilar.siparisler, icerik: (b) => <TalepIcerik id={b.drawerRef.id} tab="siparisler" onOpen={b.onOpen} /> },
      // Tur 94-E: talep içe aktarmasında onay alanı yok → sekme yalnız onay verisi gelince (talepSayilari `onay` anahtarı)
      ...(sayilar.onay !== undefined
        ? [{ key: 'onay', label: 'Onay akışı', soru: 'Onay nerede bekledi?', icerik: (b: SekmeBaglami) => <TalepIcerik id={b.drawerRef.id} tab="onay" onOpen={b.onOpen} /> }]
        : []),
    ]),
}

/** İçgörüler Özet'in en altında bir kez (ilk 3 + "Tümü (N)"); eylem yönlendirmesi gövdenin kendi 'icgoru' dalında. */
function icgoruAltta({ drawerRef, onOpen, onTab }: SekmeBaglami): ReactNode {
  return (
    <IcgoruUstSinir.Provider value={OZET_ICGORU_EN_COK}>
      <DrawerBodyIc drawerRef={drawerRef} tab="icgoru" onOpen={onOpen} onTab={onTab} />
    </IcgoruUstSinir.Provider>
  )
}

/** Dalga 2 tanım kurucu: Özet içeriği ikinci argümanda "Sekmelerde" dizinini (K3) alır — tanımın kendisinden üretilir. */
type DalgaSekmesi = Omit<CekmeceSekmesi, 'icerik'> & { icerik: (b: SekmeBaglami, dizin: ReactNode) => ReactNode }
function tanimKur(sekmeler: DalgaSekmesi[]): CekmeceTanimi {
  const tanim: CekmeceTanimi = { varsayilan: 'ozet', sekmeler: [] }
  tanim.sekmeler = sekmeler.map((x) => ({
    ...x,
    icerik: (b: SekmeBaglami) => x.icerik(b, <SekmeDizini items={sekmeDiziniOgeleri(tanim, x.key)} onOpen={b.onTab} />),
  }))
  return tanim
}

/** Bugünkü (Mesaj 18) gövdeyi tek sekme içeriği olarak sarar. */
function eskiIcerik(tab: string) {
  return function EskiIcerik({ drawerRef, onOpen, onTab }: SekmeBaglami): ReactNode {
    if (tab === 'ozet' && drawerRef.kind !== 'karsilastir') {
      // İçgörü bölümü her gövdenin kendi 'icgoru' dalıdır (eylem yönlendirmesi orada); burada yalnız yerleşim.
      return (
        <>
          <IcgoruUstSinir.Provider value={OZET_ICGORU_EN_COK}>
            <DrawerBodyIc drawerRef={drawerRef} tab="icgoru" onOpen={onOpen} onTab={onTab} />
          </IcgoruUstSinir.Provider>
          <DrawerBodyIc drawerRef={drawerRef} tab="ozet" onOpen={onOpen} onTab={onTab} />
        </>
      )
    }
    return <DrawerBodyIc drawerRef={drawerRef} tab={tab} onOpen={onOpen} onTab={onTab} />
  }
}

const sekme = (key: string, label: string, soru: string, sayi?: number | null): CekmeceSekmesi => ({ key, label, soru, sayi, icerik: eskiIcerik(key) })

/**
 * Uyum katmanı: bugünkü sekmeler (Tur 22-B, mesaj18 §B) yeni yapıda — anahtarlar, adlar, sayılar ve içerik AYNI.
 * İlk sekme Özet (İçgörü Özet'in başında, ilk 3 + "Tümü (N)"). Eski derin bağlantılar `aktifSekme`'de çözülür.
 */
export function eskiSekmeTanimi(ref: DrawerRef, sayilar: SekmeSayilari): CekmeceTanimi {
  const ozet = sekme('ozet', 'Özet', 'Bu kayıt ne durumda, nereye bakmalı?')
  let sekmeler: CekmeceSekmesi[]
  switch (ref.kind) {
    case 'siparis':
      sekmeler = [
        ozet,
        sekme('surec', 'Süreç', 'Süreç nerede takıldı?'),
        sekme('karne', 'Karne', 'Tedarikçi bu siparişte nasıl?'),
        sekme('teklifler', 'Teklifler', 'Teklifler nasıl sonuçlandı?', sayilar.teklifler),
        sekme('kalemler', 'Kalemler', 'Hangi kalemler alındı?', sayilar.kalemler),
      ]
      break
    case 'tedarikci':
      sekmeler = [
        ozet,
        sekme('urunler', 'Ürünler', 'Bu tedarikçiden ne alıyoruz?', sayilar.urunler),
        sekme('teklifler', 'Teklifler', 'Tekliflerde nasıl?'), // Tur 7 t7b: teklif grupları + fiyat endeksi
      ]
      break
    case 'urun':
      sekmeler = [
        ozet,
        sekme('fiyat', 'Fiyat geçmişi', 'Fiyat nasıl değişti?'),
        // satırlar tedarikçi × para birimi (X6); sekme sayısı TEDARİKÇİ sayısıdır
        sekme('tedarikciler', 'Tedarikçiler', 'Kimden, kaça alıyoruz?', sayilar.tedarikciler),
        sekme('siparisler', 'Siparişler', 'Hangi siparişlerde geçti?'), // uç kalem düzeyinde döner; sayı sipariş sayısı olmaz
      ]
      break
    case 'kalem':
      sekmeler = [ozet, sekme('fiyat', 'Fiyat', 'Bu fiyat pahalı mı?')]
      break
    case 'firma':
    case 'talep':
    case 'tesis':
      sekmeler = [ozet]
      break
    case 'karsilastir':
      // Karşılaştır kendi sekmelerini kendi gövdesinde çözer (KarsilastirTabs); tanım yalnız iskelet içindir.
      sekmeler = [{ key: 'ozet', label: 'Özet', soru: 'İki kayıt nerede ayrışıyor?', icerik: ({ drawerRef, onOpen }) => <KarsilastirBody drawerRef={drawerRef} onOpen={onOpen} /> }]
      break
  }
  return { sekmeler, varsayilan: DEFAULT_TAB[ref.kind] }
}

/** Çekmecenin sekme tanımı: Dalga 2 tanımı varsa o, yoksa uyum katmanı. */
export function cekmeceTanimi(ref: DrawerRef, sayilar: SekmeSayilari): CekmeceTanimi {
  return (CEKMECE_TANIMLARI[ref.kind] ?? eskiSekmeTanimi)(ref, sayilar)
}

/** Tur 94-E: veriye bağlı sekme (talep Onay akışı) tanımda yokken derin bağlantıyla istenirse varsayılan sekme açılır. */
const VERIYE_BAGLI_SEKME: Partial<Record<DrawerRef['kind'], string>> = { talep: 'onay' }
function gorunenSekme(ref: DrawerRef, tanim: CekmeceTanimi): string {
  const t = aktifSekme(ref)
  return VERIYE_BAGLI_SEKME[ref.kind] === t && !tanim.sekmeler.some((x) => x.key === t) ? tanim.varsayilan : t
}

/**
 * K3 "Sekmelerde" dizininin satırları tanımdan: açık sekme hariç; içindekiler = sekmenin sorusu, sayı = rozet.
 * Kullanım (Dalga 2, Özet içeriği): `<SekmeDizini items={sekmeDiziniOgeleri(tanim, 'ozet')} onOpen={onTab} />`
 */
export function sekmeDiziniOgeleri(tanim: CekmeceTanimi, aktif: string): SekmeDiziniOgesi[] {
  return tanim.sekmeler.filter((x) => x.key !== aktif).map((x) => ({ key: x.key, label: x.label, desc: x.soru, count: x.sayi }))
}

export function DrawerBody({ drawerRef, onOpen, onTab }: { drawerRef: DrawerRef; onOpen: OnOpen; onTab: (tab: string) => void }) {
  const sayilar = useSekmeSayilari(drawerRef)
  if (drawerRef.kind === 'karsilastir') return <KarsilastirBody drawerRef={drawerRef} onOpen={onOpen} onTab={onTab} />
  const tanim = cekmeceTanimi(drawerRef, sayilar)
  const tab = gorunenSekme(drawerRef, tanim)
  const s = tanim.sekmeler.find((x) => x.key === tab)
  const b = { drawerRef, onOpen, onTab }
  // tanımda olmayan anahtar: bugünkü gövde kendi dalını çözer (davranış Tur 36 öncesiyle aynı)
  return <>{s ? s.icerik(b) : eskiIcerik(tab)(b)}</>
}

function DrawerBodyIc({ drawerRef, tab, onOpen, onTab }: { drawerRef: DrawerRef; tab: string; onOpen: OnOpen; onTab: (tab: string) => void }) {
  switch (drawerRef.kind) {
    case 'siparis':
      return <OrderBody id={drawerRef.id} tab={tab} onOpen={onOpen} onTab={onTab} />
    case 'tedarikci':
      return <SupplierBody id={drawerRef.id} tab={tab} onOpen={onOpen} />
    case 'urun':
      return <ProductBody id={drawerRef.id} tab={tab} onOpen={onOpen} />
    case 'kalem':
      return <KalemBody id={drawerRef.id} tab={tab} onOpen={onOpen} />
    case 'firma':
      return <FirmaBody id={drawerRef.id} tab={tab} onOpen={onOpen} />
    case 'karsilastir':
      return <KarsilastirBody drawerRef={drawerRef} onOpen={onOpen} />
    case 'talep':
      return <TalepIcerik id={drawerRef.id} tab={tab} onOpen={onOpen} />
    case 'tesis':
      return <TesisCekmecesi id={drawerRef.id} tab={tab} onOpen={onOpen} onTab={onTab} />
  }
}

/** Katmanın sekme çubuğu (K2/K6): tanımdan; sayılar veriden (yoksa yazılmaz); sığmayanlar "Diğer N" menüsünde. */
export function DrawerTabs({ drawerRef, onChange }: { drawerRef: DrawerRef; onChange: (tab: string) => void }) {
  const sayilar = useSekmeSayilari(drawerRef)
  const tanim = cekmeceTanimi(drawerRef, sayilar)
  const tab = gorunenSekme(drawerRef, tanim)
  const items: OverflowTabItem<string>[] = tanim.sekmeler.map((x) => ({ key: x.key, label: x.label, count: x.sayi, hint: x.soru }))
  return <OverflowTabs label="Çekmece sekmeleri" items={items} active={tab} onChange={onChange} idBase={`cekmece-${drawerRef.kind}-${drawerRef.id}`} />
}

/** Sekme rozetleri veriden (gövde ve sekme çubuğu AYNI sorgu anahtarları → tek istek); bilinmeyen sayı yazılmaz. */
export function useSekmeSayilari(drawerRef: DrawerRef): SekmeSayilari {
  const isOrder = drawerRef.kind === 'siparis'
  const isSup = drawerRef.kind === 'tedarikci'
  const isProd = drawerRef.kind === 'urun'
  const oq = useApiGet('/api/orders/{order_id}', { path: { order_id: drawerRef.id } }, { enabled: isOrder })
  const pq = useApiGet('/api/orders/{order_id}/process', { path: { order_id: drawerRef.id } }, { enabled: isOrder })
  // Tur 22-D: başlık ve gövdeyle AYNI kapsamlı anahtar (sekme sayıları çekmecenin kapsamından)
  const ck = useCekmeceKapsami()
  const sq = useApiGet('/api/suppliers/{supplier_id}', kapsamli({ path: { supplier_id: drawerRef.id } }, ck), { enabled: isSup })
  const skq = useApiGet('/api/suppliers/{supplier_id}/quotes', kapsamli({ path: { supplier_id: drawerRef.id }, query: { page_size: 1 } }, ck), { enabled: isSup })
  const uq = useApiGet('/api/analytics/product/{product_id}', kapsamli({ path: { product_id: drawerRef.id } }, ck), { enabled: isProd })
  const isTalep = drawerRef.kind === 'talep'
  const tq = useApiGet('/api/talepler/{req_id}', { path: { req_id: drawerRef.id } }, { enabled: isTalep })
  const isFirma = drawerRef.kind === 'firma'
  const fp = useFirmaProfil(drawerRef.id, isFirma)
  const isTesis = drawerRef.kind === 'tesis'
  const tesisSayilari = useTesisSayilari(drawerRef.id, isTesis)
  const sayilar: SekmeSayilari = {}
  if (isOrder) {
    const p = pq.data ? parseOrderProcess(pq.data) : null
    sayilar.teklifler = p ? p.quotes.length : undefined
    sayilar.kalemler = oq.data ? parseOrderDetail(oq.data)?.items.length : undefined
    sayilar.gecmis = p ? p.historyTotal : undefined
  } else if (isTalep) {
    Object.assign(sayilar, talepSayilari(tq.data))
  } else if (isSup) {
    Object.assign(sayilar, tedarikciSayilari(sq.data ? parseSupplierDetail(sq.data) : null))
    sayilar.teklifler = skq.data ? (parseTeklifKalemleri(skq.data)?.total ?? undefined) : undefined
  } else if (isProd) {
    Object.assign(sayilar, urunSayilari(uq.data))
  } else if (isFirma) {
    Object.assign(sayilar, firmaSayilari(fp.p))
  } else if (isTesis) {
    Object.assign(sayilar, tesisSayilari)
  }
  return sayilar
}
