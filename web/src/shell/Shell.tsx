import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { useApiGet } from '../api/query'
import { useCurrentUser } from '../auth/MeContext'
import { logout, yerelSahipDenetle } from '../auth/session'
import { SifremiDegistir } from '../auth/SifremiDegistir'
import { Hakkinda } from '../auth/Hakkinda'
import { URUN_ALT, URUN_KISA } from '../urun'
import { SatinalmaciAdim } from '../auth/SatinalmaciAdim'
import { DrawerHost } from '../drawer/DrawerHost'
import { yonetici } from '../drawer/cekmeceYoneticisi'
import { SecimBildirimiKutusu } from '../pages/secim/SecimParcalari'
import { EylemYuvasiContext, SayfaCipContext, useKabukSuzgeci } from './FilterBar'
import { SUZGEC_KISMI, type SayfaCipi } from './SuzgecCubugu'
import { filterSearch, useFilters } from './filters'
import { GIZLI_NAV, MOBIL_BIRINCIL, NAV, NAV_GROUPS, YONETIM_NAV } from '../nav'
import { AppShell, BilgiToplayiciContext, Button, MoreMenu, SAYFA_BILGI_ADI, SayfaBilgiGirisiContext, EkGorunumContext, Icon, useBilgiToplayici, type MoreMenuItem, KabukMenusuContext, Kbd, MQ_PHONE, TelefonUstUcContext, SheetGroup, ThemeToggle, ThumbBar, fmtInt, useEylemMenusuToplayici, useMedia } from '../ui'
import { mobilEkrani } from '../pages/mobil/mobilEkran'
import { parseRiskData, riskIslemSayilari, riskSayaci } from '../pages/satinalma/veri'
import { swMesaj } from './baglanti'
import { BaglantiSeridi } from './BaglantiSeridi'
import { OrnekVeriSeridi } from './OrnekVeriSeridi'
import { KapsamOzetCipi, SuzgecKapsami } from './SuzgecKapsami'
import { BenimAnahtari } from './BenimVerilerim'
import { GeriDugmesi, useGeriGecmisi } from './geriGecmis'
import { ayarlarAcik, ekranAcik, etkinYonetici, gizliKapali, gorunurNavItem, iceriAktarAcik, yolAcik } from '../auth/yetki'
import { OnizlemeSeridi, YetkiGuncellendiSeridi } from './YetkiSeritleri'
import { GelenRaporlarBaglantisi } from '../pages/raporlar/GelenRaporlarPage'

// SUZGEC_KISMI (alan süzgecini kısmen uygulayan ekranlar; Tur 5 E2a: bugün kısmi ekran yok) SuzgecCubugu'nda —
// Tur 48-K: uyarı şeridi ve süzgeç şeridinin (i)'si aynı tablodan okur.
/** Süzgeç kapsamı (şerit, 0 kayıt) yalnız veri ekranlarında; yönetim ekranları süzgeçten bağımsızdır. */
const VERI_EKRANI = new Set([...NAV.map((n) => n.path), ...GIZLI_NAV.map((n) => n.path), 'toplanti', 'ara', 'toplu-analiz'])
const MQ_TABLET = '(min-width: 768px) and (max-width: 1279px)'
const BIRINCIL = new Set(MOBIL_BIRINCIL.map((b) => b.path))
/** Alt çubuğun beşinci sekmesinde 360 px'e tek satır sığmayan sayfa adlarının kısa hâli (Tur 88-A). */
const KISA_SEKME: Partial<Record<string, string>> = { 'Yönetici Göstergeleri': 'Yönetici' }

/** Tarih metni ("2026-09-29 10:00:00" ya da ISO) → Date; okunamazsa null. */
function tarihOku(ts: unknown): Date | null {
  if (typeof ts !== 'string') return null
  const d = new Date(ts.includes('T') ? ts : ts.replace(' ', 'T'))
  return Number.isNaN(d.getTime()) ? null : d
}

/**
 * Veri tazeliği (mesaj8 K1): son GERÇEK içe aktarmanın zamanı (`/api/import/runs`, deneme koşusu ve hiçbir satırı
 * değiştirmeyen koşu sayılmaz). Kayıt yoksa / tarih okunamazsa null → çubukta hiçbir şey yazılmaz (uydurma yok).
 * Tur 14F: "tüm veriyi sıfırla" yükleme geçmişini tutar ama veriyi siler — sıfırlamadan (`/api/settings/veri/sifirlama`)
 * önceki aktarma artık veri değildir; boş panoda "Veri N gün önce" yazılmaz.
 */
export function sonAktarma(raw: unknown, sifirlamaRaw?: unknown): Date | null {
  const list = raw && typeof raw === 'object' ? (raw as { kayitlar?: unknown }).kayitlar : null
  if (!Array.isArray(list)) return null
  const s = sifirlamaRaw && typeof sifirlamaRaw === 'object' ? (sifirlamaRaw as { sifirlama?: unknown }).sifirlama : null
  const sifirlama = s && typeof s === 'object' ? tarihOku((s as { zaman?: unknown }).zaman) : null
  for (const r of list) {
    if (!r || typeof r !== 'object') continue
    const { ts, dry_run, eklenen, guncellenen } = r as { ts?: unknown; dry_run?: unknown; eklenen?: unknown; guncellenen?: unknown }
    if (dry_run !== false || typeof ts !== 'string') continue
    if (eklenen === 0 && guncellenen === 0) continue
    const d = tarihOku(ts)
    if (d) return sifirlama && d.getTime() <= sifirlama.getTime() ? null : d
  }
  return null
}

/** Takvim günü farkı (yerel saat): 0 = bugün. Gelecek tarih 0 sayılır. */
export function gunFarki(d: Date, now: Date): number {
  const gun = (x: Date) => Date.UTC(x.getFullYear(), x.getMonth(), x.getDate()) / 86_400_000
  return Math.max(0, Math.round(gun(now) - gun(d)))
}

/** Risk sayacı (mesaj8 K1/K4): Risk ekranındaki "Tümü" ile aynı sayı (bekleyen konu). Bilinmiyorsa null — 0 yazılmaz. */
function RiskSayaci({ n }: { n: number | null }) {
  if (n === null) return null
  return (
    <span className="dui-count dui-num" data-testid="risk-sayac" title="Risk'te bekleyen konu: gecikmiş sipariş + faturası gelmemiş tedarikçi + tek kaynaklı ürün">
      {fmtInt(n)}
    </span>
  )
}

/** Uygulama kabuğu: Denk UI AppShell'i bu panonun gezinmesi, oturumu ve filtreleriyle giydirir. */
export function Shell() {
  const me = useCurrentUser()
  const qc = useQueryClient()
  const [sp] = useSearchParams()
  const { pathname, search } = useLocation()
  const keep = filterSearch(sp)
  const phone = useMedia(MQ_PHONE)
  const tablet = useMedia(MQ_TABLET)
  const navigate = useNavigate()
  const { apiQuery } = useFilters()
  // Tur 16C: uygulama içi geri (tarayıcı geçmişiyle tek) + kaydırma konumunun geri yüklenmesi
  useGeriGecmisi()
  // Tur 22-B: küçültülen çekmeceler (dock) oturum içidir — kabuk sökülünce (çıkış / oturum sonu) temizlenir.
  useEffect(() => () => yonetici.temizle(), [])
  // Tur 32-B (Mesaj 22): menü /me'nin açık ekranlarından — kapalı ekran menüde HİÇ yok (gri de değil); mobil alt çubuk,
  // "Daha fazla", yönetim bağlantıları ve "g e" kısayolu aynı listeden. Karar sunucuda; burada yalnız gösterim.
  const yon = etkinYonetici(me)
  // Gizli ekran öğeleri (GIZLI_NAV) yalnız ekran açıkken eklenir — kapalı profilde menüde/Daha fazla'da izi yok
  const nav = [...NAV, ...GIZLI_NAV].filter((n) => yolAcik(me, n.path))
  const birincil = MOBIL_BIRINCIL.filter((b) => yolAcik(me, b.path))
  // Tur 53 P2 (S1=B): İçeri aktar / Ayarlar rolde devredilmişse yönetici-dışı kullanıcıda da görünür (Ayarlar içinde yalnız izinli bölümler)
  const yonetimNav = YONETIM_NAV.filter((n) => (n.path === 'ayarlar' ? ayarlarAcik(me) : n.path === 'iceri-aktar' ? iceriAktarAcik(me) : yolAcik(me, n.path)))
  const riskAcik = ekranAcik(me, 'risk')
  const ekipAcik = ekranAcik(me, 'ekip')
  const yoneticiAcik = ekranAcik(me, 'yonetici')
  // Raporlar 3/3: "Gelen raporlar" (okunmamış sayısı) — Raporlar ekranı kapalı profilde bağlantı da istek de yok
  const raporlarAcik = ekranAcik(me, 'raporlar')
  // Risk sayacı (T10C, tek tanım `riskIslemSayilari`): Risk ekranının işlem gerektiren sekmelerinin toplamı — Risk ekranıyla
  // AYNI uçlar ve sorgu (önbellek paylaşılır); yapısal türler sayılmaz; hata/eksik → sayaç çizilmez
  // Risk ekranı kapalıysa sayaç istenmez (kapalı ekranın ucu 403 döner; sayaç da çizilmez)
  const riskQ = useApiGet('/api/analytics/risk', { query: apiQuery }, { enabled: riskAcik })
  const uyumQ = useApiGet('/api/analytics/uyum', { query: apiQuery }, { enabled: riskAcik })
  const riskVeri = riskQ.data !== undefined ? parseRiskData(riskQ.data) : null
  const riskSayi = riskAcik && riskVeri && uyumQ.data !== undefined ? riskSayaci(riskIslemSayilari(riskVeri, uyumQ.data)) : null
  // Veri tazeliği: içe aktarma kaydı yalnız yöneticiye açık uçta; izleyicide istek yapılmaz, gösterilmez
  const runsQ = useApiGet('/api/import/runs', { query: { sayfa: 1, adet: 20 } }, { enabled: yon })
  const sifirlamaQ = useApiGet('/api/settings/veri/sifirlama', undefined, { enabled: yon })
  const aktarma = yon ? sonAktarma(runsQ.data, sifirlamaQ.data) : null
  const gun = aktarma ? gunFarki(aktarma, new Date()) : null
  // Mesaj 10: süzgeç düğmesi üst çubukta, etkin süzgeç satırı yalnız gerekince, kabuk eylemleri sayfa satırının sağında
  // Tur 10 T10B2: sayfanın kart/sekme süzgeci çipleri etkin süzgeç satırında (aynı dil, rozet sayar, Temizle kaldırır)
  const [sayfaCipMap, setSayfaCipMap] = useState<Record<string, SayfaCipi>>({})
  const sayfaCipleri = useMemo(() => Object.values(sayfaCipMap), [sayfaCipMap])
  const cipYuvasi = useMemo(
    () => ({
      koy: (key: string, cip: SayfaCipi | null) =>
        setSayfaCipMap((prev) => {
          const next = { ...prev }
          if (cip) next[key] = cip
          else delete next[key]
          return next
        }),
    }),
    [],
  )
  const suzgec = useKabukSuzgeci(sayfaCipleri)
  const [yuvaSahibi, setYuvaSahibi] = useState(0)
  const sahiplen = useCallback(() => {
    setYuvaSahibi((n) => n + 1)
    return () => setYuvaSahibi((n) => n - 1)
  }, [])
  // Tur 86: telefonda sayfanın bilgi simgeleri "⋯ · Bu sayfa hakkında" alt sayfasında toplanır
  const bilgi = useBilgiToplayici()
  // Tur 89: telefonun görünür "⋯ Eylemler" sayfası (ActionBar) girişi üstlendiyse kabuk ⋯'ına ikinci kez konmaz
  const bilgiVar = phone && bilgi.n > 0 && bilgi.girisSahibi === 0
  const bilgiAc = bilgi.ac
  const bilgiOgesi = useMemo<MoreMenuItem>(() => ({ key: 'bu-sayfa-hakkinda', label: SAYFA_BILGI_ADI, icon: 'info', onSelect: bilgiAc }), [bilgiAc])
  const eylemlerUret = suzgec.eylemler
  const eylemYuvasi = useMemo(
    () => ({
      eylemler: (ek: MoreMenuItem[] = []) => eylemlerUret(bilgiVar ? [...ek, bilgiOgesi] : ek),
      sahiplen,
    }),
    [eylemlerUret, sahiplen, bilgiVar, bilgiOgesi],
  )
  // KAPI Tur 56: sayfa eylem yuvasını üstlenmediyse (panolar) üst çubuğun "⋯"ı TEK menüdür — sayfanın Excel'i onun ilk öğesi
  const kabukMenusu = useEylemMenusuToplayici()
  const ustCubukMenusu = yuvaSahibi > 0 ? null : kabukMenusu.menu
  // Tur 89: telefonda üst çubuğun kabuk eylemleri gizli (ui.css) — sayfa yuvası da eylem sayfası da yoksa giriş üst çubukta kendi ⋯'ında
  const bilgiUstte = bilgiVar && yuvaSahibi === 0
  // Tur 88-F: telefonda üst çubuğun sayfa eylem yuvası (PageFrame `telefonUstEylem`)
  const [ustUc, setUstUc] = useState<HTMLElement | null>(null)

  // Ctrl K / ⌘K → Ara (mesaj8 K1); arama kutusuna odak Ara ekranında
  // Tur 31-B (mesaj21): "g e" → Ekip (iki tuş, 1,5 sn içinde; yazı alanında ve değiştirici tuşla çalışmaz)
  // Tur 61-H: dinleyici YERLEŞİM etkisinde bağlanır — kabuk DOM'da göründüğü an kısayol çalışır (useEffect boyamadan sonraki
  // ayrı görevde bağlanıyordu; aradaki tuş kayboluyordu)
  useLayoutEffect(() => {
    let gZamani = 0
    function onKey(e: KeyboardEvent) {
      const hedef = e.target as HTMLElement | null
      const yazi = !!hedef && (hedef.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(hedef.tagName))
      if (!yazi && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const k = e.key.toLowerCase()
        if (k === 'g') {
          gZamani = Date.now()
          return
        }
        if (k === 'e' && ekipAcik && gZamani > 0 && Date.now() - gZamani < 1500) {
          gZamani = 0
          e.preventDefault()
          navigate({ pathname: '/ekip', search: keep })
          return
        }
        // Tur 37-J (Mesaj 26 karar 1–2): "g y" → Yönetici Göstergeleri; ekran kapalıysa kısayol YOK (sessizce geçer)
        if (k === 'y' && yoneticiAcik && gZamani > 0 && Date.now() - gZamani < 1500) {
          gZamani = 0
          e.preventDefault()
          navigate({ pathname: '/yonetici', search: keep })
          return
        }
        gZamani = 0
      }
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || e.key.toLowerCase() !== 'k') return
      e.preventDefault()
      navigate({ pathname: '/ara', search: keep }, { state: { odak: true } })
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [navigate, keep, ekipAcik, yoneticiAcik])

  // PWA: cihazdaki veri önbelleğinin sahibi bu kullanıcıdır; sahip değişirse servis çalışanı önceki veriyi siler.
  // Yerel kayıtlar (son aramalar) da aynı kuralla: sahip değişince önceki kullanıcınınki silinir (Tur 33-B).
  useEffect(() => {
    yerelSahipDenetle(me.id)
    swMesaj({ tur: 'denk-sahip', kullanici: { id: me.id, username: me.username, role: me.role, must_change_password: me.must_change_password } })
  }, [me.id, me.username, me.role, me.must_change_password])

  const mobil = phone ? mobilEkrani(pathname, search) : null
  // Tur 37-J2: kapalı gizli ekranın adresi kabukta BİLİNMEYEN adrestir (ad, başlık, 5. sekme, süzgeç şeridi yok)
  const ekran = gizliKapali(me, pathname) ? '' : (pathname.split('/').filter(Boolean)[0] ?? '')
  const etkin = gorunurNavItem(me, pathname)
  const rol = me.role === 'admin' ? 'yönetici' : 'izleyici'
  const to = (path: string) => ({ pathname: `/${path}`, search: keep })
  const yonetimSayfasi = yonetimNav.find((n) => n.path === ekran)
  const dahaFazlaSayfasi = etkin !== null ? (BIRINCIL.has(etkin.path) ? null : etkin.label) : (yonetimSayfasi?.label ?? null)

  const cikis = (
    <Button
      icon="log-out"
      onClick={() => {
        swMesaj({ tur: 'denk-temizle' }) // cihazdaki API kopyaları silinir (sunucuya ulaşılamasa da)
        yonetici.temizle() // Tur 22-B: dock çıkışta temizlenir
        void logout(qc)
      }}
    >
      Çıkış
    </Button>
  )
  const yonetim =
    yonetimNav.length > 0 ? (
      <span className="dui-usermenu__links" role="group" aria-label="Yönetim">
        {yonetimNav.map((n) => (
          <NavLink key={n.path} className="dui-btn dui-btn--ghost" to={to(n.path)}>
            {n.label}
          </NavLink>
        ))}
      </span>
    ) : null

  // "Daha fazla" (alt çubuk): birincil dörtte olmayan her gezinme öğesi, grup başlığıyla; sonra tema, kullanıcı, çıkış.
  const dahaFazla = (
    <>
      {NAV_GROUPS.map((g) => {
        const kalan = nav.filter((n) => n.group === g.key && !BIRINCIL.has(n.path))
        if (!kalan.length) return null
        return (
          <SheetGroup key={g.key} title={g.label}>
            {kalan.map((n) => (
              <li key={n.path}>
                <NavLink to={to(n.path)}>{n.label}</NavLink>
              </li>
            ))}
          </SheetGroup>
        )
      })}
      {yonetimNav.length > 0 && (
        <SheetGroup title="Yönetim">
          {yonetimNav.map((n) => (
            <li key={n.path}>
              <NavLink to={to(n.path)}>{n.label}</NavLink>
            </li>
          ))}
        </SheetGroup>
      )}
      <SheetGroup title="Görünüm" list={false}>
        <span>Tema</span>
        <ThemeToggle />
      </SheetGroup>
      <SheetGroup title="Hesap" list={false}>
        <span className="dui-sheet__who dui-truncate" title={`${me.username} (${rol})`}>
          <Icon name="user" size={18} />
          {me.username} <span className="shell-user__role">({rol})</span>
        </span>
        <BenimAnahtari />
        <SatinalmaciAdim />
        <SifremiDegistir />
        <Hakkinda />
        {cikis}
      </SheetGroup>
    </>
  )

  return (
    <SayfaCipContext.Provider value={cipYuvasi}>
    <EylemYuvasiContext.Provider value={eylemYuvasi}>
      <BilgiToplayiciContext.Provider value={phone ? bilgi.deger : null}>
      <SayfaBilgiGirisiContext.Provider value={phone ? bilgi.giris : null}>
    <EkGorunumContext.Provider value={suzgec.sayfaGorunumu}>
      <AppShell
        navKey={pathname}
        brand={URUN_KISA}
        product={URUN_ALT}
        titleInNav={etkin !== null}
        pageTitle={etkin?.label ?? (ekran === 'ara' ? 'Ara' : phone ? yonetimSayfasi?.label : undefined)}
        back={<GeriDugmesi />}
        search={
          <NavLink className="dui-btn dui-btn--ghost" to={to('ara')} aria-label="Ara" aria-keyshortcuts="Control+K" title="Ara (Ctrl K)">
            <Icon name="search" />
            <span className="dui-hide-narrow">Ara</span>
            <span className="dui-hide-narrow">
              <Kbd>Ctrl K</Kbd>
            </span>
          </NavLink>
        }
        banner={
          <>
            <OrnekVeriSeridi />
            <OnizlemeSeridi />
            <YetkiGuncellendiSeridi />
          </>
        }
        groups={NAV_GROUPS.filter((g) => nav.some((n) => n.group === g.key)).map((g) => ({
          key: g.key,
          label: g.label,
          current: etkin?.group === g.key ? etkin.label : null,
          // Risk sayacı grup kapalıyken (dar çubuk) grup düğmesinde, açıkken Risk öğesinin yanında
          badge: g.key === 'izle' ? <RiskSayaci n={riskSayi} /> : undefined,
          items: nav.filter((n) => n.group === g.key).map((n) => (
            <li key={n.path}>
              <NavLink to={to(n.path)}>
                {n.label}
                {n.path === 'risk' && <RiskSayaci n={riskSayi} />}
              </NavLink>
            </li>
          )),
        }))}
        status={
          aktarma !== null || tablet || raporlarAcik || phone ? (
            <>
              {raporlarAcik && <GelenRaporlarBaglantisi />}
              {/* Tur 88-F: telefonda sayfanın "⋯ Eylemler"i (isteyen çerçeve) gelen kutusunun yanına çizilir */}
              {phone && <span ref={setUstUc} className="dui-topbar__sayfa-uc" data-yuva="telefon-ust-uc" />}
              {bilgiUstte && (
                <span className="dui-topbar__sayfa-uc" data-testid="telefon-ust-bilgi">
                  <MoreMenu label="Sayfa menüsü" items={[bilgiOgesi]} />
                </span>
              )}
              {aktarma !== null && gun !== null && (
                <span className="dui-fresh" data-testid="veri-tazeligi" title={`Son içe aktarma: ${aktarma.toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' })}`}>
                  <span className="dui-fresh__long">Veri {gun === 0 ? 'bugün' : `${fmtInt(gun)} gün önce`}</span>
                  <span className="dui-fresh__short">{gun === 0 ? 'bugün' : `${fmtInt(gun)} gün`}</span>
                </span>
              )}
              {tablet && (
                <Link className="dui-btn dui-btn--ghost" to={{ pathname: '/toplanti', search: keep }}
                  aria-label="Toplantı modu" title="Toplantı modu">
                  <Icon name="eye" /> <span className="dui-topbar__status-text">Toplantı modu</span>
                </Link>
              )}
            </>
          ) : undefined
        }
        user={{
          name: me.username,
          detail: rol,
          menu: (
            <>
              <BenimAnahtari />
              {yonetim}
              <SatinalmaciAdim />
              <span className="dui-usermenu__actions">
                <SifremiDegistir />
                <Hakkinda />
                {cikis}
              </span>
            </>
          ),
        }}
        filterButton={
          <>
            {/* Tur 47-M: kısa kapsam çipi (auth/yetki KapsamCipi tüm firma/tip listesini döküyordu). Tur 77: telefonda kendi satırında */}
            {!phone && <KapsamOzetCipi />}
            {/* Tur 94-E: yönetim ekranları (Ayarlar, İçeri Aktar) süzgeçten bağımsız — düğme yalnız veri ekranında */}
            {VERI_EKRANI.has(ekran) && suzgec.dugme}
          </>
        }
        ikinciSatir={phone ? <KapsamOzetCipi /> : undefined}
        filterBar={suzgec.satir}
        actions={yuvaSahibi > 0 ? undefined : eylemYuvasi.eylemler(kabukMenusu.ogeler)}
        drawer={<DrawerHost />}
      >
        {suzgec.ekler}
        <BaglantiSeridi />
        <SecimBildirimiKutusu />
        <TelefonUstUcContext.Provider value={phone ? ustUc : null}>
        <KabukMenusuContext.Provider value={ustCubukMenusu}>
          {VERI_EKRANI.has(ekran) ? (
            <SuzgecKapsami kismi={SUZGEC_KISMI[ekran]}>
              {mobil ?? <Outlet />}
            </SuzgecKapsami>
          ) : (
            (mobil ?? <Outlet />)
          )}
        </KabukMenusuContext.Provider>
        </TelefonUstUcContext.Provider>
      </AppShell>
      <ThumbBar
        label="Hızlı gezinme"
        navKey={pathname}
        items={birincil.map((b) => (
          <li key={b.path}>
            <NavLink to={to(b.path)}>
              <Icon name={b.icon} size={20} />
              <span>{b.label}</span>
              {b.path === 'risk' && <RiskSayaci n={riskSayi} />}
            </NavLink>
          </li>
        ))}
        more={{
          // Daha fazla'daki bir sayfa açıkken beşinci sekme o sayfanın adını alır (mesaj8 K4); dokununca sayfa açılır
          label: dahaFazlaSayfasi ?? 'Daha fazla',
          // Tur 88-A: etiket tek satır, kesiksiz; 360'ta sığmayan uzun sayfa adı kısa adla (erişilebilir ad tam kalır)
          kisa: dahaFazlaSayfasi !== null ? KISA_SEKME[dahaFazlaSayfasi] : undefined,
          title: 'Daha fazla',
          active: dahaFazlaSayfasi !== null,
          content: dahaFazla,
        }}
      />
    </EkGorunumContext.Provider>
      {phone && bilgi.sayfa}
      </SayfaBilgiGirisiContext.Provider>
      </BilgiToplayiciContext.Provider>
    </EylemYuvasiContext.Provider>
    </SayfaCipContext.Provider>
  )
}
