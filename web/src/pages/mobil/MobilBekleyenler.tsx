import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { buildUrl } from '../../api/client'
import { useApiGet } from '../../api/query'
import { errorCode, errorText } from '../../components/ErrorBox'
import { useDisaAktar } from '../../components/indirme'
import { useExcelEylemi } from '../../components/IndirmeBildirimi'
import { useDrawerStack } from '../../drawer/drawerState'
import { filterSearch, useFilters } from '../../shell/filters'
import { ACTIONS, ActionBar, Button, EmptyState, ErrorState, Icon, ListFooter, PageFrame, PhonePage, Skeleton, TekSatirMetin, fmtAmount, fmtInt, type ActionSpec } from '../../ui'
import { parseRiskData, riskIslemSayilari, riskSayaci, type RiskData } from '../satinalma/veri'
import { anahtarCoz, bekleyenler, onayTanimi, sayfaBoyu, TUR_ADI, TUR_IKON, type Bekleyen, type BekleyenTur } from './bekleyenler'
import { BekleyenSatiri } from './MobilOzet'
import { FirmaYetkisiz, firmaYetkisizMi } from './FirmaYetkisi'
import { PAYLASIM_NOTU, baglantiyiPaylas, paylasimBaglantisi } from './paylas'

/** Bağlantıyla açılan kaydı bulmak için tek istekte istenen satır (her tür için; sunucu üst sınırı 500). */
const ARAMA_SINIRI = 500

/** Tur 83: telefonda kart listesi ilk KART_ILK kartla açılır, "Daha fazla" KART_ILK'er açar (sayaç görünür; sessiz kesme yok). */
export const KART_ILK = 20

/** Bekleyen türü → Risk Excel ucunun sekmesi (`/api/export/risk.xlsx?sekme=…`, sunucu RISK_SEKMELERI) */
export const TUR_SEKME: Record<BekleyenTur, string> = {
  gecikmis: 'gecikmis',
  kalem: 'gecikmis_kalem',
  fatura: 'faturasiz',
  onay: 'onay',
  tekkaynak: 'tek',
}

/** Liste görünümünde Excel'in kilit nedeni: türler tek listede, uç tür başına tablo verir (tek indirme tüm türleri kapsamaz). */
export const LISTE_EXCEL_KILIDI = 'Türler tek listede — kayda dokunun, o türün tablosu iner'

/**
 * Mesaj 40 (telefon): Risk Excel'i eylem çubuğunda. Tür biliniyorsa (kayıt sayfası) o türün Risk tablosu, şu anki
 * süzgeçle; liste görünümünde kilitli + neden (gizlenmez). Rolde Excel kapalıysa rol nedeni önce gelir.
 */
function useRiskExcel(tur: BekleyenTur | null): ActionSpec {
  const { apiQuery } = useFilters()
  const da = useDisaAktar({
    secimSayisi: 0,
    secimUrl: null,
    listeUrl: tur ? buildUrl('/api/export/risk.xlsx', null, { ...apiQuery, sekme: TUR_SEKME[tur] }) : null,
    kisayol: false,
  })
  const e = useExcelEylemi(da, { testId: 'mobil-risk-excel', sayi: tur ? `${TUR_ADI[tur]} tablosu, şu anki süzgeçle` : null })
  return tur || e.kilit === ACTIONS.excel.kapaliNeden ? e : { ...e, kilit: LISTE_EXCEL_KILIDI }
}

/** Telefonda Risk ekranı: "Sizi bekleyenler" tam listesi; `?risk=tur:kimlik` tam ekran risk sayfasını açar. */
export function MobilBekleyenler() {
  const { apiQuery, firma } = useFilters()
  const [sp, setSp] = useSearchParams()
  const navigate = useNavigate()
  const riskParam = sp.get('risk')
  const q = useApiGet('/api/analytics/risk', { query: apiQuery }, { enabled: riskParam === null })
  const r = q.data !== undefined ? parseRiskData(q.data) : null
  // Üst çubuk sayacıyla TEK tanım (T10C `riskIslemSayilari`): dört tür; "onay kaydı boş" satırları uyum ucundan
  const uyumQ = useApiGet('/api/analytics/uyum', { query: apiQuery }, { enabled: riskParam === null })
  const islem = r && uyumQ.data !== undefined ? riskIslemSayilari(r, uyumQ.data) : null
  const toplam = islem ? riskSayaci(islem) : null
  const excel = useRiskExcel(null)
  const [kartAdet, setKartAdet] = useState(KART_ILK)

  const ac = (anahtar: string | null) =>
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (anahtar) next.set('risk', anahtar)
      else next.delete('risk')
      return next
    })

  if (riskParam !== null) return <RiskSayfasi riskParam={riskParam} onBack={() => ac(null)} />

  if (q.isError && firmaYetkisizMi(q.error, firma !== null)) {
    return (
      <PageFrame density="liste" kabuk={false} className="page dui-listpage dui-listpage--pano" baslik="Sizi bekleyenler">
        <FirmaYetkisiz hata={q.error} />
      </PageFrame>
    )
  }

  const boy = q.data !== undefined ? sayfaBoyu(q.data) : null
  // onay türü de "her türün ilk N kaydı" kuralıyla kesilir (risk ucunun sayfa boyu); toplam = başlıktaki sayaç
  const liste = q.data !== undefined ? bekleyenler(q.data, uyumQ.data, boy) : []
  return (
    // Mesaj 40: tek çerçeve + eylem çubuğu (telefonda "Eylemler" alt sayfası); ad listenin başında görünür, h1 gizli
    <PageFrame
      density="liste"
      kabuk={false}
      className="page dui-listpage dui-listpage--pano"
      baslik="Sizi bekleyenler"
      baslikSinifi="dui-sr"
      eylemler={<ActionBar eylemler={{ excel }} label="Risk eylemleri" />}
      telefonSeritSol={
        <div className="dui-tel-serit__ozet">
          <h2>Sizi bekleyenler</h2>
          <span className="dui-num" data-testid="mobil-risk-toplam">{toplam !== null ? `${fmtInt(toplam)} konu` : ''}</span>
        </div>
      }
    >
      <div className="dui-touchlist">
        {/* Tur 63-G2: liste üstü açıklama tek satır, tamamı (i) ipucunda (telefonda 2 satıra sarılıyordu) */}
        <TekSatirMetin as="p" className="dui-touchlist__label" baslik="Türler">
          Türler tek listede; tutarlar toplanmaz (açık tutar ≠ sipariş tutarı ≠ maruz kalan harcama).
        </TekSatirMetin>
        {uyumQ.isError && (
          <p className="dui-touchlist__label" data-testid="mobil-onay-hata">
            Onay kaydı boş türü alınamadı — liste bu tür olmadan; toplam sayı gösterilmez.
          </p>
        )}
        {q.isPending || uyumQ.isPending ? (
          <Skeleton layout="tablo" label="Bekleyenler yükleniyor" />
        ) : q.isError ? (
          <ErrorState title="Bekleyenler alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
        ) : liste.length === 0 ? (
          <EmptyState kind="veri-yok" title="Sizi bekleyen konu yok">
            Gecikmiş sipariş, gecikmiş açık kalem, faturası gelmemiş (tümü) kalem, onay kaydı boş sipariş ve tek kaynaklı ürün bulunmadı.
          </EmptyState>
        ) : (
          liste.slice(0, kartAdet).map((x) => <BekleyenSatiri key={x.sira} b={x} onOpen={x.anahtar ? () => ac(x.anahtar) : undefined} />)
        )}
        {toplam !== null && toplam > liste.length && (
          <p className="dui-touchlist__label" data-testid="liste-siniri">
            {boy !== null ? `Her türün ilk ${fmtInt(boy)} kaydı listelendi` : 'Her türün ilk kayıtları listelendi'} ({fmtInt(liste.length)} / toplam{' '}
            {fmtInt(toplam)} konu). Tam liste masaüstünde Risk ekranında.
          </p>
        )}
      </div>
      {liste.length > kartAdet && (
        <ListFooter
          hints={[]}
          count={`${fmtInt(kartAdet)} / ${fmtInt(liste.length)}`}
          more={{ label: 'Daha fazla', onLoad: () => setKartAdet((n) => n + KART_ILK) }}
        />
      )}
      <Button variant="ghost" onClick={() => navigate({ pathname: '/ozet', search: filterSearch(sp) })}>
        Özete dön
      </Button>
    </PageFrame>
  )
}

function tanimi(r: RiskData | null, uyumRaw: unknown, b: Bekleyen): string | null {
  if (b.tur === 'onay') return onayTanimi(uyumRaw)
  if (!r) return null
  return b.tur === 'gecikmis' ? r.oldTanim : b.tur === 'kalem' ? r.gecikmisKalemTanim : b.tur === 'fatura' ? r.lateTanim : r.singleTanim
}

/**
 * Tam ekran risk sayfası (mobil-risk-ve-paylas 1): neden · tutar · dayanak · eylemler altta.
 * Kayıt bağlantıdaki KİMLİKLE, alıcının kendi yetkisiyle sunucudan bulunur. Bulunamazsa ya da bağlantı
 * geçersizse (adlı eski biçim dahil) genel "size kapalı" durumu — bağlantıdaki hiçbir değer ekrana yazılmaz.
 */
function RiskSayfasi({ riskParam, onBack }: { riskParam: string; onBack: () => void }) {
  const { apiQuery, firma } = useFilters()
  const [sp] = useSearchParams()
  const { open } = useDrawerStack()
  const [mesaj, setMesaj] = useState<string | null>(null)
  const secili = anahtarCoz(riskParam)
  const q = useApiGet('/api/analytics/risk', { query: { ...apiQuery, limit: ARAMA_SINIRI } }, { enabled: secili !== null })
  // onay kaydı boş kaydı uyum ucunun tam kümesinde aranır (uç sayfalı değil)
  const onayMi = secili?.tur === 'onay'
  const uyumQ = useApiGet('/api/analytics/uyum', { query: apiQuery }, { enabled: onayMi })
  const r = q.data !== undefined ? parseRiskData(q.data) : null
  const b =
    secili && q.data !== undefined && (!onayMi || uyumQ.data !== undefined)
      ? (bekleyenler(q.data, onayMi ? uyumQ.data : undefined).find((x) => x.anahtar === `${secili.tur}:${secili.kimlik}`) ?? null)
      : null
  const bekliyor = q.isPending || (onayMi && uyumQ.isPending)
  const hata = q.isError ? q.error : onayMi && uyumQ.isError ? uyumQ.error : null
  const excel = useRiskExcel(b ? b.tur : null)

  async function ilet() {
    const url = paylasimBaglantisi(window.location.origin, '/risk', `?${sp.toString()}`)
    const s = await baglantiyiPaylas(url, b ? TUR_ADI[b.tur] : 'Risk')
    setMesaj(
      s === 'kopyalandi'
        ? 'Bağlantı kopyalandı. Mesajınıza yapıştırın.'
        : s === 'paylasildi'
          ? 'Paylaşıldı.'
          : s === 'vazgecildi'
            ? null
            : `Bu cihaz paylaşımı desteklemiyor. Bağlantı: ${url}`,
    )
  }

  function kaydiAc() {
    if (!b || b.kimlik === null) return
    if (b.tur === 'kalem') open({ kind: 'kalem', id: b.kimlik })
    else if (b.tur === 'gecikmis' || b.tur === 'onay') open({ kind: 'siparis', id: b.kimlik })
    else if (b.tur === 'fatura') open({ kind: 'tedarikci', id: b.kimlik })
    else open({ kind: 'urun', id: b.kimlik })
  }

  const kapali = (
    <EmptyState kind="veri-yok" title="Bu kayıt size kapalı">
      Bağlantıdaki kayıt sizin yetkinizdeki risk listesinde yok: kapanmış, süzgeç dışında ya da görme yetkiniz olmayan bir
      firmaya ait olabilir. Bağlantı veri taşımaz.
    </EmptyState>
  )

  return (
    <PhonePage
      backLabel="Sizi bekleyenler"
      onBack={onBack}
      labelledBy="risk-baslik"
      tools={b ? <ActionBar eylemler={{ excel, paylas: { onClick: () => void ilet(), ipucu: 'Bağlantıyı paylaş' } }} label="Risk eylemleri" /> : undefined}
      actions={
        b ? (
          <>
            <Button onClick={kaydiAc}>{b.tur === 'kalem' ? 'Kalemi aç' : b.tur === 'gecikmis' || b.tur === 'onay' ? 'Siparişi aç' : b.tur === 'fatura' ? 'Tedarikçi' : 'Ürün'}</Button>
            <Button variant="primary" icon="arrow-right" onClick={() => void ilet()}>
              Sorumluya ilet
            </Button>
          </>
        ) : undefined
      }
    >
      {!secili ? (
        kapali
      ) : bekliyor ? (
        <Skeleton layout="kart" label="Risk yükleniyor" />
      ) : hata ? (
        firmaYetkisizMi(hata, firma !== null) ? (
          <FirmaYetkisiz hata={hata} />
        ) : (
          <ErrorState title="Risk alınamadı" message={errorText(hata)} code={errorCode(hata)} />
        )
      ) : !b ? (
        kapali
      ) : (
        <>
          <span className="dui-freshness">
            <Icon name={TUR_IKON[b.tur]} size={14} /> {TUR_ADI[b.tur]}
          </span>
          <h1 id="risk-baslik" className="dui-phonepage__title">
            {b.baslik}
          </h1>
          {b.alt && <p className="dui-phonepage__sub">{[b.alt, b.ek].filter(Boolean).join(' · ')}</p>}
          <div className="dui-figs">
            <div className="dui-fig">
              <span className="dui-fig__label">{b.birim === 'açık tutar' ? 'Açık tutar' : b.birim === 'sipariş tutarı' ? 'Sipariş tutarı' : 'Maruz kalan harcama'}</span>
              <span className="dui-fig__value">{fmtAmount(b.tutar) ?? 'veri yok'}</span>
              <span className="dui-fig__sub">TL · KDV hariç</span>
            </div>
          </div>
          <div>
            <h2 className="dui-phonepage__h2">Neden önemli</h2>
            <p className="dui-phonepage__p">{tanimi(r, uyumQ.data, b) ?? 'Tanım API dayanağında gelmedi.'}</p>
          </div>
          <dl className="dui-pkv" aria-label="Dayanak">
            {b.tur === 'gecikmis' && (
              <>
                <dt>Veri tarihi</dt>
                <dd className="dui-num">{r?.oldRefDate ?? 'veri yok'}</dd>
                <dt>Eşik</dt>
                <dd>{r?.oldThresholdDays != null ? `onaydan ${r.oldThresholdDays}+ gün, teslim yok` : 'veri yok'}</dd>
              </>
            )}
            <dt>Kapsam</dt>
            <dd>sizin firma yetkiniz ve süzgeciniz</dd>
          </dl>
          <p className="dui-freshness">{PAYLASIM_NOTU}</p>
        </>
      )}
      {mesaj && (
        <p role="status" className="dui-freshness">
          {mesaj}
        </p>
      )}
    </PhonePage>
  )
}
