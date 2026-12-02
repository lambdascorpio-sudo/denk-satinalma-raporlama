import { TopluAnalizPage } from './pages/TopluAnalizPage'
import { Navigate, Route, Routes, useLocation } from 'react-router'
import { AuthGate } from './auth/AuthGate'
import { IndirmeBildirimi } from './components/IndirmeBildirimi'
import { RequireAdmin } from './auth/RequireAdmin'
import { Shell } from './shell/Shell'
import { OzetPage } from './pages/OzetPage'
import { BulgularPage } from './pages/BulgularPage'
import { SiparislerPage } from './pages/SiparislerPage'
import { AcikSiparislerPage } from './pages/AcikSiparislerPage'
import { TaleplerPage } from './pages/TaleplerPage'
import { TedarikcilerPage } from './pages/TedarikcilerPage'
import { RiskPage } from './pages/RiskPage'
import { UrunlerPage } from './pages/UrunlerPage'
import { TekliflerPage } from './pages/TekliflerPage'
import { ANALIZ_SEKMELERI, AnalizlerGiris, AnalizlerPage, analizYolu } from './pages/AnalizlerPage'
import { AyarlarPage, IceriAktarPage } from './pages/yonetimSayfalari'
import { Page } from './pages/Page'
import { MobilAra } from './pages/mobil/MobilAra'
import { TabletToplanti } from './pages/mobil/TabletToplanti'
import { DsIcgoruPage } from './pages/DsIcgoruPage'
import { RaporlarPage } from './pages/raporlar/RaporlarPage'
import { RaporOlusturucuPage } from './pages/raporlar/RaporOlusturucuPage'
import { HazirRaporPage, RaporAdresi } from './pages/raporlar/HazirRaporPage'
import { GelenRaporlarPage } from './pages/raporlar/GelenRaporlarPage'
import { OnunGozuylePage } from './pages/raporlar/PaylasZamanla'
import { EkipPage } from './pages/ekip/EkipPage'
import { EkranKapisi, SiparisKapsamiYok, acilisYolu, adBagliDegil, ekranAcik } from './auth/yetki'
import { YoneticiPage } from './pages/yonetici/YoneticiPage'
import { PazarlikKartiPage } from './pages/yonetici/PazarlikKarti'
import { KategoriPaneliPage } from './pages/yonetici/KategoriPaneli'
import { useCurrentUser } from './auth/MeContext'
import type { ReactNode } from 'react'

/** Açılış: Özet; profilde Özet kapalıysa ilk açık ekran (m22-etki D: yalnız Ekip açık → Ekip). */
function ToOzet() {
  const { search } = useLocation()
  const me = useCurrentUser()
  return <Navigate to={{ pathname: `/${acilisYolu(me) ?? 'ozet'}`, search }} replace />
}

/** Tur 32-B: ekran kapısı kısaltması (profilde kapalı ekran → "Bu ekran profilinize açık değil"). */
const K = (ekran: string, el: ReactNode) => <EkranKapisi ekran={ekran}>{el}</EkranKapisi>

/**
 * Tur 37-J (Mesaj 26 karar 2): GİZLİ ekran kapısı — "yokluk, gizlilik değil". Kapalı profilde her bilinmeyen adresle
 * AYNI "Sayfa bulunamadı" (EkranKapisi'nin "profilinize açık değil" cümlesi ekranın varlığını söylerdi); sayfa hiç
 * kurulmaz, uca istek atılmaz (403 gövdesi görünmez). Karar sunucuda; burada yalnız /me'nin ekran listesi okunur.
 */
function GizliEkran({ ekran, children }: { ekran: string; children: ReactNode }) {
  const me = useCurrentUser()
  return ekranAcik(me, ekran) ? <>{children}</> : <NotFound />
}

/** Tur 53 P2: ortak yol (Ara) da "yalnız kendi + ad bağlı değil" durumunda veri aramaz; açık durum ekranı. */
function AdKapisi({ children }: { children: ReactNode }) {
  const me = useCurrentUser()
  return adBagliDegil(me) ? <SiparisKapsamiYok /> : <>{children}</>
}

/** Eski adres → yeni adres: sorgu dizesi ve çapa korunur (paylaşılmış bağlantılar kırılmaz). */
function Yonlendir({ to }: { to: string }) {
  const { search, hash } = useLocation()
  return <Navigate to={{ pathname: to, search, hash }} replace />
}

/**
 * Tur 47-F (Mesaj 36 karar 1): Siparişler › Gecikmiş sekmesi kalktı — eski `?sekme=gecikmis` bağlantısı Açık siparişler ›
 * Gecikmiş açık kuyruğuna gider (paylaşılmış bağlantı kırılmaz; süzgeç parametreleri korunur).
 */
function SiparislerGiris() {
  const { search } = useLocation()
  const me = useCurrentUser()
  const sp = new URLSearchParams(search)
  // Tur 47-L: Açık siparişler bu profilde kapalıysa yönlendirme yok (ölü bağlantı olmasın) — Siparişler açılır
  if (sp.get('sekme') !== 'gecikmis' || !ekranAcik(me, 'acik_siparisler')) return <SiparislerPage />
  sp.delete('sekme')
  sp.set('kuyruk', 'gecikmis')
  return <Navigate to={{ pathname: '/acik-siparisler', search: `?${sp.toString()}` }} replace />
}

function NotFound() {
  return (
    <Page title="Sayfa bulunamadı">
      <p>Bu adreste bir sayfa yok.</p>
    </Page>
  )
}

/** Router dışarıdan verilir (main.tsx: BrowserRouter basename=/app · testler: MemoryRouter). */
export function App() {
  return (
    <AuthGate>
      <IndirmeBildirimi />
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<ToOzet />} />
          <Route path="ozet" element={K('ozet', <OzetPage />)} />
          <Route path="bulgular" element={K('bulgular', <BulgularPage />)} />
          {/* Tur 47-O: Talepler listesi — kendi ekran kapısı (sunucu ESLEME: GET /api/talepler/ → talepler) */}
          <Route path="talepler" element={K('talepler', <TaleplerPage />)} />
          <Route path="siparisler" element={K('siparisler', <SiparislerGiris />)} />
          {/* Tur 47-F (Mesaj 36 · Seçenek A): İzle › Açık siparişler — dört kuyruk */}
          <Route path="acik-siparisler" element={K('acik_siparisler', <AcikSiparislerPage />)} />
          <Route path="tedarikciler" element={K('tedarikciler', <TedarikcilerPage />)} />
          <Route path="teklifler" element={K('teklifler', <TekliflerPage />)} />
          <Route path="urunler" element={K('urunler', <UrunlerPage />)} />
          <Route path="toplu-analiz" element={K('analizler', <TopluAnalizPage />)} />
          <Route path="analizler" element={K('analizler', <AnalizlerGiris />)} />
          <Route path="analizler/:sekme" element={K('analizler', <AnalizlerPage />)} />
          {ANALIZ_SEKMELERI.filter((s) => s.eski).map((s) => (
            <Route key={s.path} path={s.eski} element={<Yonlendir to={analizYolu(s)} />} />
          ))}
          <Route path="ekip" element={K('ekip', <EkipPage />)} />
          <Route path="raporlar" element={K('raporlar', <RaporlarPage />)} />
          <Route path="raporlar/yeni" element={K('raporlar', <RaporOlusturucuPage />)} />
          <Route path="raporlar/hazir/:hazirId" element={K('raporlar', <HazirRaporPage />)} />
          <Route path="raporlar/gelen" element={K('raporlar', <GelenRaporlarPage />)} />
          <Route path="raporlar/gozuyle" element={K('raporlar', <OnunGozuylePage />)} />
          <Route path="raporlar/:id" element={K('raporlar', <RaporAdresi />)} />
          <Route path="risk" element={K('risk', <RiskPage />)} />
          <Route path="ara" element={<AdKapisi><MobilAra /></AdKapisi>} />
          <Route path="yonetici" element={<GizliEkran ekran="yonetici"><YoneticiPage /></GizliEkran>} />
          <Route path="yonetici/pazarlik" element={<GizliEkran ekran="yonetici"><PazarlikKartiPage /></GizliEkran>} />
          <Route path="yonetici/kategori" element={<GizliEkran ekran="yonetici"><KategoriPaneliPage /></GizliEkran>} />
          <Route
            path="iceri-aktar"
            element={
              <RequireAdmin ekran="iceri_aktar" devir="iceri_aktar">
                <IceriAktarPage />
              </RequireAdmin>
            }
          />
          {/* Mesaj 38 (Tur 53 P0a): ana sayfa · grup (telefon listesi) · bölüm; eski ?bolum= AyarlarPage içinde yönlenir */}
          {['ayarlar', 'ayarlar/:grup', 'ayarlar/:grup/:bolum'].map((p) => (
            <Route
              key={p}
              path={p}
              element={
                <RequireAdmin ekran="ayarlar" devir="ayarlar">
                  <AyarlarPage />
                </RequireAdmin>
              }
            />
          ))}
          <Route path="*" element={<NotFound />} />
        </Route>
        {/* Tablet toplantı modu: kabuksuz sunum görünümü (salt okunur) */}
        <Route path="toplanti" element={K('ozet', <TabletToplanti />)} />
        {/* Tasarım sistemi örneği (uydurma veri, gezinmede yok): InsightBlock hâlleri */}
        <Route
          path="ds/icgoru"
          element={
            <RequireAdmin>
              <DsIcgoruPage />
            </RequireAdmin>
          }
        />
      </Routes>
    </AuthGate>
  )
}
