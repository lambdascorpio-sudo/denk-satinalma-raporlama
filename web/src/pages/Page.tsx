import type { ReactNode } from 'react'
import { SayfaEylemleri } from '../shell/FilterBar'
import { TelefonAraci } from '../ui/PageFrame'
import { AracYuvasiContext, BulguSatiri, PageFrame, TabStrip, useAracYuvasi, type MoreMenuItem, type TabStripItem } from '../ui'

/** Basit sayfa: başlık etkin sayfanın adı gezinmede görünüyorsa görsel olarak tekrar edilmez (Mesaj 10; h1 erişilebilir). */
export function Page({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <PageFrame className="page" baslik={title} baslikSinifi="dui-pagehead__title">
      {note && <p className="muted">{note}</p>}
      {children}
    </PageFrame>
  )
}

/** Mesaj 10 liste sayfası ritminin sabit yükseklikleri (px) — tokens.css'teki jetonlarla aynı. */
export const RITIM = { ustCubuk: 48, suzgecSatiri: 40, ustBosluk: 8, kpiSeridi: 96, sayfaSatiri: 36, tabloBasligi: 36, satir: 36, altCubuk: 36 } as const

/**
 * Liste sayfası dikey hesabı (Mesaj 10): 48 + (40) + 8 + [96] + [36] + tablo + 36. Tablo kalan yüksekliği alır.
 * `pencere`: görünür alan yüksekliği (px). Dönen: tablonun üst kenarı, yüksekliği (başlık dahil), ilk veri satırının
 * üst kenarı ve tam görünen satır sayısı. Ör. 1440×900, süzgeçsiz, şerit + satır → ilk satır 224 px.
 */
export function listeRitmi({ pencere, suzgecSatiri, kpi, sayfaSatiri = true }: { pencere: number; suzgecSatiri: boolean; kpi: boolean; sayfaSatiri?: boolean }) {
  const tabloUst =
    RITIM.ustCubuk + (suzgecSatiri ? RITIM.suzgecSatiri : 0) + RITIM.ustBosluk + (kpi ? RITIM.kpiSeridi : 0) + (sayfaSatiri ? RITIM.sayfaSatiri : 0)
  const tabloYuksekligi = Math.max(0, pencere - tabloUst - RITIM.altCubuk)
  return {
    tabloUst,
    tabloYuksekligi,
    ilkSatirY: tabloUst + RITIM.tabloBasligi,
    gorunenSatir: Math.max(0, Math.floor((tabloYuksekligi - RITIM.tabloBasligi) / RITIM.satir)),
  }
}

/**
 * Mesaj 40 (Tur 52 P0): `PageFrame` liste/pano yoğunluğunun adaptörü — DOM ve davranış aynı; P1 sayfaları doğrudan
 * PageFrame'e (yol · başlık + amaç · ActionBar · Tabs · süzgeç) taşır.
 * Liste sayfası yuvaları (Mesaj 10): sayfa başlık satırı YOK (ad üst çubukta, h1 erişilebilir kalır).
 * Sıra: [kpi: 96 px KPI şeridi] → [satir: 36 px bulgu ya da sekme satırı · sağında `eylemler` + kabuk eylemleri + tek "⋯"]
 * → children (tablo, `height="fill"` ile kalan yükseklik) → altCubuk (ListFooter: sayı · sonrakini yükle; sabit).
 * `dahaFazla`: sayfaya özgü "⋯" öğeleri (kabuğun Görünümler / Bağlantıyı kopyala öğeleriyle tek menüde).
 * `pano`: çok bölümlü sayfa — pencereye sabitlenmez, normal kayar (`.dui-listpage--pano`).
 * `sekmeler` (Mesaj 10 N3, T10C): sekmeli sayfa — sekme satırı EN ÜSTTE ve eylemler onun sağında; ardından [kpi] ve
 * [satir] (bulgu satırı, sağında eylem yok) → liste → alt çubuk. Her sekme kendi sayısını kendi biriminde taşır.
 */
export interface SayfaSekmeleri<K extends string = string> {
  items: TabStripItem<K>[]
  active: K
  onChange: (k: K) => void
  label: string
  idBase?: string
}

export function ListeSayfasi<K extends string = string>({
  baslik,
  kpi,
  satir,
  eylemler,
  dahaFazla,
  altCubuk,
  pano,
  sekmeler,
  children,
}: {
  baslik: string
  sekmeler?: SayfaSekmeleri<K>
  kpi?: ReactNode
  satir?: ReactNode
  eylemler?: ReactNode
  dahaFazla?: MoreMenuItem[]
  altCubuk?: ReactNode
  pano?: boolean
  children: ReactNode
}) {
  // Mesaj 37: araç satırında yuva öğesi yok (tablolar kendi çatısını çizer); bağlam yalnız "sayfanın ilk tablosu" bilgisini
  // taşır — o tablonun görünüm menüsü sayfa görünümlerini toplar (pano: yok)
  const yuva = useAracYuvasi()
  return (
    <AracYuvasiContext.Provider value={pano ? null : yuva.deger}>
      <PageFrame
        density={pano ? 'pano' : 'liste'}
        kabuk={false}
        className={pano ? 'page dui-listpage dui-listpage--pano dui-ritim' : 'page dui-listpage dui-ritim'}
        baslik={baslik}
        baslikSinifi="dui-pagehead__title"
      >
        {sekmeler && (
          <TabStrip
            {...sekmeler}
            end={
              <SayfaEylemleri dahaFazla={dahaFazla}>
                {eylemler}
              </SayfaEylemleri>
            }
          />
        )}
        {kpi && <TelefonAraci className="dui-ritim__kpi">{kpi}</TelefonAraci>}
        {sekmeler ? (
          satir && (
            <BulguSatiri>{satir}</BulguSatiri>
          )
        ) : (
          <BulguSatiri
            son={
              <SayfaEylemleri dahaFazla={dahaFazla}>
                {eylemler}
              </SayfaEylemleri>
            }
          >
            {satir}
          </BulguSatiri>
        )}
        {children}
        {altCubuk}
      </PageFrame>
    </AracYuvasiContext.Provider>
  )
}
