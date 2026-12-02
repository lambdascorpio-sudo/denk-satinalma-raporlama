import { useState, type ComponentType } from 'react'
import { Navigate, NavLink, useLocation, useNavigate, useParams } from 'react-router'
import { filterSearch, useTesisListesi } from '../shell/filters'
import { AnalizPage } from './AnalizPage'
import { PerformansPage } from './PerformansPage'
import { MaliIslerPage } from './MaliIslerPage'
import { FiyatPage } from './FiyatPage'
import { PortfoyPage } from './PortfoyPage'
import { KesfetPage } from './KesfetPage'
import { VeriKapsamiPage } from './VeriKapsamiPage'
import { UyumPage } from './UyumPage'
import { GenisAnalizlerPage } from './GenisAnalizlerPage'
import { NakliyePage } from './NakliyePage'
import { TesisKarsilastirPage } from './TesisKarsilastirPage'
import { Page } from './Page'
import { MQ_PHONE, SayfaUcuContext, TelefonSecici, useMedia } from '../ui'

/**
 * Analizler merkezi (mesaj6 gezinme önerisi): analiz ekranları tek üst öğenin altında sekmedir.
 * TEK DİZİ: yeni sekme = bu listeye tek satır. Yalnız bugün VAR OLAN ekranlar; sıra tasarımınki (mesaj7 r2): Harcama'dan
 * sonra Fiyat · Nakit ve vade · Tedarikçi portföyü. sonra Performans · Süreç ve uyum · Keşfet · Veri kapsamı · Geniş analizler (uydurma sekme yok).
 * `eski` = paylaşılmış eski adres; App bu adresi sorgu dizesi korunarak yeni sekmeye yönlendirir.
 */
export interface AnalizSekme {
  path: string
  label: string
  eski?: string
  Ekran: ComponentType
}

export const ANALIZ_SEKMELERI: readonly AnalizSekme[] = [
  { path: 'harcama', label: 'Harcama', eski: 'analiz', Ekran: AnalizPage },
  { path: 'fiyat', label: 'Fiyat', Ekran: FiyatPage },
  { path: 'nakit-vade', label: 'Nakit ve vade', eski: 'mali-isler', Ekran: MaliIslerPage },
  { path: 'tedarikci-portfoyu', label: 'Tedarikçi portföyü', Ekran: PortfoyPage },
  { path: 'nakliye', label: 'Nakliye', Ekran: NakliyePage },
  { path: 'performans', label: 'Performans', eski: 'performans', Ekran: PerformansPage },
  { path: 'surec-uyum', label: 'Süreç ve uyum', Ekran: UyumPage },
  { path: 'kesfet', label: 'Keşfet', eski: 'kesfet', Ekran: KesfetPage },
  { path: 'veri-kapsami', label: 'Veri kapsamı', eski: 'veri-kapsami', Ekran: VeriKapsamiPage },
  { path: 'genis-analizler', label: 'Geniş analizler', Ekran: GenisAnalizlerPage },
]

/** Tur 77: ANALIZ_SEKMELERI değişmez; bu sekme yalnız tesis kapısı açıkken görünür, kapı kapalıysa adres Analizler girişine döner. */
export const TESIS_SEKMESI: AnalizSekme = { path: 'tesis-karsilastirma', label: 'Tesis karşılaştırma', Ekran: TesisKarsilastirPage }

export const analizYolu = (s: AnalizSekme) => `/analizler/${s.path}`

/** /analizler → ilk sekme (sorgu dizesi korunur). */
export function AnalizlerGiris() {
  const { search, hash } = useLocation()
  const ilk = ANALIZ_SEKMELERI[0]
  return ilk ? <Navigate to={{ pathname: analizYolu(ilk), search, hash }} replace /> : null
}

export function AnalizlerPage() {
  const { sekme } = useParams()
  const { search } = useLocation()
  const keep = filterSearch(new URLSearchParams(search))
  const kapi = useTesisListesi(null, null, true)
  const sekmeler = kapi.acik ? [...ANALIZ_SEKMELERI, TESIS_SEKMESI] : ANALIZ_SEKMELERI
  const aktif = [...ANALIZ_SEKMELERI, TESIS_SEKMESI].find((s) => s.path === sekme)
  // Tur 54: alt sekme satırının sağ ucu — sekmenin eylemleri (Excel) ayrı satır açmadan buraya çizilir
  const [uc, setUc] = useState<HTMLElement | null>(null)
  const telefon = useMedia(MQ_PHONE)
  const navigate = useNavigate()

  if (sekme === TESIS_SEKMESI.path && kapi.yuklendi && !kapi.acik) return <Navigate to={{ pathname: '/analizler', search: keep }} replace />

  return (
    <>
      <nav className={telefon ? 'dui-subnav dui-tel-secici-nav' : 'dui-subnav'} aria-label="Analizler">
        {telefon ? (
          <TelefonSecici
            ad="Analiz"
            secili={aktif?.label ?? 'Seçin'}
            deger={aktif?.path ?? ''}
            secenekler={sekmeler.map((s) => ({ value: s.path, label: s.label }))}
            onSec={(yol) => {
              const hedef = sekmeler.find((s) => s.path === yol)
              if (hedef) void navigate({ pathname: analizYolu(hedef), search: keep })
            }}
            testId="analiz-secici"
          />
        ) : (
          <>
            <span className="dui-subnav__title" aria-hidden="true">
              Analizler
            </span>
            <ul>
              {sekmeler.map((s) => (
                <li key={s.path}>
                  <NavLink to={{ pathname: analizYolu(s), search: keep }}>{s.label}</NavLink>
                </li>
              ))}
            </ul>
          </>
        )}
        <div ref={setUc} className="dui-subnav__uc" data-yuva="alt-sekme-ucu" />
      </nav>
      <SayfaUcuContext.Provider value={uc}>
        {aktif ? (
          <aktif.Ekran />
        ) : (
          <Page title="Sekme bulunamadı">
            <p>Analizler altında bu adla bir sekme yok.</p>
          </Page>
        )}
      </SayfaUcuContext.Provider>
    </>
  )
}
