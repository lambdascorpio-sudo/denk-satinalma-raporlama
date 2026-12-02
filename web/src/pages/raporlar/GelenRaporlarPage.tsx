/**
 * "Gelen raporlar" (Mesaj 39 karar 10; Tur 84 düzeni): liste kipinde "Gelen" ve "Gönderdikleriniz" iki eşit sütun, iç
 * kaydırmasız (listeler sayfalanır); rapor seçilince yalnız rapor, tam genişlik, "Listeye dön" ile geri. Okunmamış = nokta
 * + kalın. Rapor: kimden, "GG.AA.YYYY SS:DD verisi" (KAPI kararı: gönderim anının ANLIK GÖRÜNTÜSÜ; "Denk’te aç" güncel
 * veriyle açar), not, cevap, KPI, tablo; eylemler Denk’te aç · Excel · PDF. "Gönderdikleriniz": kime gitti, kaçı açtı, hata.
 * Her kayıt alıcının KENDİ yetkisiyle üretildi; kutu yalnız sahibine açık (sunucu: başkasına 404). E-posta YOK.
 * Okuma bölmesi 50-A'nın tek çerçevesinde (RaporCercevesi + EylemCubugu, karar 3): aynı 7 eylem, aynı sıra; gelen kayıtta
 * yalnız Excel ve PDF açık, diğerleri kilitli + neden; "Denk’te aç" çubuğun ek yuvasında (Tur 50-M).
 */
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { buildUrl } from '../../api/client'
import { useApiGet } from '../../api/query'
import { useCurrentUser } from '../../auth/MeContext'
import { baskiOneki } from '../../auth/session'
import { errorText } from '../../components/ErrorBox'
import { indir } from '../../components/indirme'
import { useExcelAcik, useRaporIzinleri } from '../../auth/yetki'
import { useTesisListesi } from '../../shell/filters'
import { ACTIONS, Button, EmptyState, dugmeSinifi, ErrorState, EylemCubugu, Icon, PageFrame, RaporCercevesi, Select, Skeleton, StatusBadge, fmtInt, useMedia, MQ_NAV_BOTTOM } from '../../ui'
import { apiSend } from '../yonetim/istek'
import { OzetGovde } from './PaylasZamanla'
import { CikarmaIsareti } from './RaporCikarma'
import { YoneticiOzeti } from './YoneticiOzeti'
import { RAPOR_ERISIM_ROZETI, gelenKapsamMetni, gelenYoneticiGorunumu, gelenKutusuOku, gelenOzetOku, gelenParametreSorgusu, gelenSatirOku, gelenTesisSuzgeciVar, gonderilenlerOku, zamanMetni, type GelenSatir, type Gonderilen } from './paylasim'

export const GELEN_YOLU = '/raporlar/gelen'
/** Ekran kuralı: liste iç kaydırmasız sığar → sayfalanır. Yan yana iki sütunda ikisi de 6 satır; dar ekranda alt alta (6 + 3). */
const LISTE_SAYFA = 6
const GONDERILEN_SAYFA_DAR = 3

const kimden = (g: GelenSatir) => (g.kurulan ? `${g.kurulan} zamanladı` : g.paylasan ? `${g.paylasan} paylaştı` : g.tur === 'bilgi' ? 'Denk bilgisi' : '—')

function Satir({ g, secili, search }: { g: GelenSatir; secili: boolean; search: string }) {
  const sp = new URLSearchParams(search)
  sp.set('g', String(g.id))
  return (
    <li data-testid="gelen-satir" aria-current={secili ? 'true' : undefined}>
      <Link className={`dui-gr-satir${g.okundu ? '' : ' dui-gr-satir--yeni'}${secili ? ' dui-gr-satir--secili' : ''}`} to={{ pathname: GELEN_YOLU, search: `?${sp.toString()}` }}>
        <span className="dui-gr-satir__ust">
          {!g.okundu && (
            <span className="dui-gr-nokta" data-testid="okunmamis-nokta">
              <span className="dui-sr">okunmamış</span>
            </span>
          )}
          <span className="dui-gr-satir__baslik" title={g.baslik}>{g.okundu ? g.baslik : <strong>{g.baslik}</strong>}</span>
          <span className="muted dui-num dui-gr-satir__zaman">{zamanMetni(g.olusma)}</span>
        </span>
        <span className="muted dui-gr-satir__alt">
          {kimden(g)}
          {g.tur === 'bilgi' && ' · bilgi'}
          {g.veriYok && g.tur !== 'bilgi' && !g.yetkiDegisti && ' · veri yok'}
          {g.yetkiDegisti && ' · yetkiniz değişti'}
          {g.cevap ? ` · ${g.cevap}` : ''}
        </span>
      </Link>
    </li>
  )
}

/** Tur 83-E: gönderim görüntüsünde "kimden": gönderen → görüntüsü açılan alıcı. */
function gonderimKimden(v: unknown): string {
  const o = (v && typeof v === 'object' ? v : {}) as { gonderen?: unknown; goruntu_alici?: unknown }
  const gonderen = typeof o.gonderen === 'string' ? o.gonderen : '—'
  return typeof o.goruntu_alici === 'string' ? `${gonderen} gönderdi · ${o.goruntu_alici} kutusundaki görüntü` : `${gonderen} gönderdi`
}

/** Gelen kayıtta kullanılmayan eylemlerin nedeni (gönderim anının görüntüsü; güncel rapor "Denk’te aç"ta). */
const GELEN_KILIDI = 'Gelen rapor gönderim anının görüntüsü — Denk’te açın'

/** Tur 83-E: `gonderim` = Yönetici'nin açtığı gönderim görüntüsü (alıcının kutusundaki kayıt): okundu işaretlenmez,
 * Excel alıcınındır (sunucu dosya vermez), "kimden" yerine gönderen → alıcı yazılır. */
function Ayrinti({ id, gonderim = false }: { id: number; gonderim?: boolean }) {
  const qc = useQueryClient()
  const me = useCurrentUser()
  const qGelen = useApiGet('/api/raporlar/gelen/{gelen_id}', { path: { gelen_id: id } }, { enabled: !gonderim })
  const qGonderim = useApiGet('/api/raporlar/gonderilenler/kayit/{gelen_id}', { path: { gelen_id: id } }, { enabled: gonderim })
  const q = gonderim ? qGonderim : qGelen
  const g = useMemo(() => gelenSatirOku(q.data), [q.data])
  const oz = useMemo(() => gelenOzetOku(q.data), [q.data])
  // Tur 89-G: dönem özeti görüntüsünde baskının ilk sayfası yönetici özeti (hazır rapor sayfasıyla aynı bileşen)
  const yonetici = useMemo(() => (oz ? gelenYoneticiGorunumu(oz) : null), [oz])
  const excelAcik = useExcelAcik()
  const rolIzni = useRaporIzinleri()
  // Tur 77: kapsamdaki tesis süzgecinin adı okuyanın kendi listesinden (kapsam dışı tesisin adı yazılmaz)
  const tesisAdlari = useTesisListesi(null, null, g !== null && gelenTesisSuzgeciVar(g))
  // açılınca okundu (POST; önizlemede sunucu salt-okunur yanıtı verir, kutu değişmez)
  useEffect(() => {
    if (!g || g.okundu || gonderim) return
    void apiSend('POST', '/api/raporlar/gelen/{gelen_id}/okundu', {
      path: { gelen_id: g.id },
    })
      .then(() => qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/gelen'] }))
      .then(() => qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/gelen/sayi'] }))
      .catch(() => undefined)
  }, [g, qc, gonderim])
  if (q.isLoading) return <Skeleton label="Rapor açılıyor" />
  if (q.isError)
    return (
      <ErrorState title="Kayıt açılamadı" message={errorText(q.error)} onRetry={() => void q.refetch()} />
    )
  if (!g) return null
  // Tur 60-B (BORC B5) · 60-B2: rapor okuyana kapalı (paylaşım kaldırıldı / hedefte değil / paylaşılmıyor / silindi) →
  // bağlantı yok (404'e düşmesin), NEDEN yazılır
  const raporKapali = g.raporErisim !== null && g.raporErisim !== 'acik'
  const ac = g.hazirId ? `/raporlar/hazir/${encodeURIComponent(g.hazirId)}${gelenParametreSorgusu(g)}` : g.raporId && !raporKapali ? `/raporlar/${g.raporId}` : null
  const dosya = buildUrl('/api/raporlar/gelen/{gelen_id}/dosya', { gelen_id: g.id }, null)
  const kapsamYazisi = gelenKapsamMetni(g, tesisAdlari)
  const not = [kapsamYazisi, g.yetkiDegisti ? '' : `sayılar sizin yetkinizle hesaplandı${oz?.dosyaNotu ? ` · ${oz.dosyaNotu}` : ''}`, raporKapali ? (g.raporErisimMesaji ?? '') : ''].filter(Boolean).join(' · ')
  return (
    <>
      <div className="dui-printonly dui-print-ust" aria-hidden="true">
        {baskiOneki(me)} · {g.baslik}
      </div>
      <div className="dui-printonly dui-print-alt" aria-hidden="true">
        {me.username} · {zamanMetni(g.olusma)} · {kapsamYazisi}
        {oz?.haric ? ` · ${oz.haric.rozet}` : ''}
      </div>
      {yonetici && !g.yetkiDegisti && <YoneticiOzeti h={yonetici} />}
      <article className="dui-gr-cerceve" aria-label={g.baslik} data-testid="okuma-cercevesi">
      <RaporCercevesi
        cubuk={
          <EylemCubugu
            excelCubukta
            adAyriSatir
            baslik={g.baslik}
            baslikIpucu={g.baslik}
            baslikId="gelen-okuma-baslik"
            tur="gelen"
            soru={
              <>
                <strong>{gonderim ? gonderimKimden(q.data) : kimden(g)}</strong> · <span className="dui-num" data-testid="gelen-veri-ani">{zamanMetni(g.olusma)} verisi</span>
                {not ? <span data-testid="gelen-not"> · {not}</span> : null}
                {/* Tur 63-H (Mesaj 41 J): iletilen çıktıda işaret hiç düşmez — rozet + Dayanak (gizli notta yalnız işaret) */}
                {oz?.haric && (
                  <>
                    {' · '}
                    <CikarmaIsareti blok={oz.haric} testId="gelen-cikarma-isareti" />
                    {oz.haric.dayanak ? <span className="dui-num"> {oz.haric.dayanak.metin}</span> : null}
                  </>
                )}
                {oz?.yeniKural ? <span data-testid="gelen-yeni-kural"> · {oz.yeniKural}</span> : null}
              </>
            }
            ek={
              ac ? (
                <Link className={dugmeSinifi()} to={ac} title="Raporu güncel veriyle açar">
                  Denk’te aç
                </Link>
              ) : raporKapali ? (
                <span className="dui-card__sub" data-testid="gelen-rapor-kapali" title={g.raporErisimMesaji ?? undefined}>
                  <StatusBadge kind="bos">{g.raporErisim && g.raporErisim !== 'acik' ? RAPOR_ERISIM_ROZETI[g.raporErisim] : ''}</StatusBadge>
                </span>
              ) : null
            }
            izinler={{ paylas: rolIzni.paylas, zamanla: rolIzni.zamanla, kur: rolIzni.kur }}
            eylemler={{
              excel: { onClick: () => void indir(dosya), url: dosya, kilit: gonderim ? 'Gönderim görüntüsü — Excel dosyası alıcının kutusunda' : !excelAcik ? ACTIONS.excel.kapaliNeden : g.yetkiDegisti ? 'Yetkiniz değişti' : !g.dosya ? (oz?.dosyaNotu ?? 'Bu kayıtta Excel dosyası yok') : null },
              pdf: { onClick: () => window.print(), kilit: null },   // Tur 89-G: hazır rapor gibi her genişlikte tek tıkla basar
              paylas: { kilit: GELEN_KILIDI },
              zamanla: { kilit: GELEN_KILIDI },
              kaydet: { kilit: GELEN_KILIDI },
              duzenle: { kilit: GELEN_KILIDI },
              yildiz: { kilit: GELEN_KILIDI },
            }}
          />
        }
      >
        {g.yetkiDegisti ? (
          <EmptyState kind="yetki-yok" title="Yetkiniz değişti">
            {g.yetkiMesaji ?? 'Bu rapor artık sizin yetkinizle görülemiyor; içerik gösterilmez.'}
          </EmptyState>
        ) : (
          <OzetGovde v={q.data} />
        )}
      </RaporCercevesi>
      </article>
    </>
  )
}

function Sayfalayici({ sayfa, toplam, adet, ad, onSayfa }: { sayfa: number; toplam: number; adet: number; ad: string; onSayfa: (s: number) => void }) {
  if (toplam <= adet) return null
  const bas = sayfa * adet
  return (
    <div className="dui-gr-sayfala" role="group" aria-label={`${ad} sayfaları`}>
      <span className="muted dui-num">
        {fmtInt(bas + 1)}–{fmtInt(Math.min(toplam, bas + adet))} / {fmtInt(toplam)}
      </span>
      <Button variant="ghost" icon="chevron-left" label={`${ad}: önceki sayfa`} disabled={sayfa === 0} onClick={() => onSayfa(sayfa - 1)} />
      <Button variant="ghost" icon="chevron-right" label={`${ad}: sonraki sayfa`} disabled={bas + adet >= toplam} onClick={() => onSayfa(sayfa + 1)} />
    </div>
  )
}

function gonderilenMetni(x: Gonderilen): string {
  return [
    `${fmtInt(x.gitti)} kişiye gitti`,
    x.gitti ? `${fmtInt(x.acilan)} açtı` : '',
    x.hata ? `${fmtInt(x.hata)} hata${x.hatali.length ? `: ${x.hatali.join(', ')}` : ''}` : '',
  ]
    .filter(Boolean)
    .join(' · ')
}

function GonderilenSatiri({ x, secili, search }: { x: Gonderilen; secili: boolean; search: string }) {
  const ic = (
    <>
      <span className="dui-gr-satir__ust">
        <span className="dui-gr-satir__baslik" title={x.baslik}>{x.baslik}</span>
        <span className="muted dui-num dui-gr-satir__zaman">{zamanMetni(x.zaman)}</span>
      </span>
      <span className={`dui-gr-satir__alt ${x.hata ? 'dui-pz-hata' : 'muted'}`}>
        {x.tur === 'paylasim' ? 'paylaşım' : `zamanlama${x.zamanlama ? ` ${x.zamanlama}` : ''}`} · {x.alicilar.join(', ') || '—'} · {gonderilenMetni(x)}
      </span>
    </>
  )
  if (x.gelenId === null)
    return (
      <li className="dui-gr-gonderilen__oge" data-testid="gonderilen">
        {ic}
      </li>
    )
  // Tur 83-E: Yönetici gönderimin görüntüsünü okuma alanında açar (?gg=); gelen seçimi düşer, liste yerinde kalır
  const sp = new URLSearchParams(search)
  sp.delete('g')
  sp.set('gg', String(x.gelenId))
  return (
    <li data-testid="gonderilen" aria-current={secili ? 'true' : undefined}>
      <Link className={`dui-gr-satir${secili ? ' dui-gr-satir--secili' : ''}`} to={{ pathname: GELEN_YOLU, search: `?${sp.toString()}` }}>
        {ic}
      </Link>
    </li>
  )
}

/** Mesaj 39 karar 10 "Gönderdikleriniz" · Tur 83-E: Yönetici kullanıcı seçer (sunucu başkasının listesini yalnız
 * Yönetici'ye verir, diğerine 403); seçilen kullanıcının paylaşım ve zamanlama gönderimleri, satır → görüntü. */
function Gonderdikleriniz({ liste, adet, kullanicilar, kullaniciId, benId, onKullanici, seciliGelen, search, yukleniyor = false }: {
  liste: Gonderilen[]
  adet: number
  yukleniyor?: boolean
  kullanicilar: { id: number; ad: string }[]
  kullaniciId: number
  benId: number
  onKullanici: (id: number) => void
  seciliGelen: number | null
  search: string
}) {
  const [sayfa, setSayfa] = useState(0)
  const gorunen = liste.slice(sayfa * adet, (sayfa + 1) * adet)
  const ben = kullaniciId === benId
  const ad = kullanicilar.find((u) => u.id === kullaniciId)?.ad ?? ''
  const baslik = ben ? 'Gönderdikleriniz' : `${ad} gönderdikleri`
  return (
    <section className="dui-gr-gonderilen" aria-label={baslik}>
      <div className="dui-gr-gonderilen__ust">
        <h2 className="dui-rk-konu__baslik">{baslik}</h2>
        {kullanicilar.length > 0 && (
          <Select
            aria-label="Gönderen kullanıcı"
            data-testid="gonderen-secici"
            value={String(kullaniciId)}
            onChange={(e) => onKullanici(Number(e.target.value))}
            options={kullanicilar.map((u) => ({ value: String(u.id), label: u.id === benId ? `${u.ad} (siz)` : u.ad }))}
          />
        )}
      </div>
      {yukleniyor ? (
        <Skeleton label="Gönderilenler yükleniyor" />
      ) : liste.length === 0 ? (
        <p className="muted">{ben ? 'Paylaştığınız ya da zamanladığınız rapor henüz gitmedi.' : 'Bu kullanıcının paylaştığı ya da zamanladığı rapor henüz gitmedi.'}</p>
      ) : (
        <ul className="dui-gr-liste" aria-label={`${baslik} listesi`}>
          {gorunen.map((x, i) => (
            <GonderilenSatiri key={`${x.tur}-${x.zaman}-${i}`} x={x} secili={x.gelenId !== null && x.gelenId === seciliGelen} search={search} />
          ))}
        </ul>
      )}
      <Sayfalayici sayfa={sayfa} toplam={liste.length} adet={adet} ad={baslik} onSayfa={setSayfa} />
    </section>
  )
}

/** Tur 84 düzen (karar: rapor 400 px listenin yanında sıkışıyordu): her genişlikte liste → rapor → "Listeye dön". Rapor
 * açıkken yalnız rapor, tam genişlik. Liste kipinde Gelen + Gönderdikleriniz iki EŞİT sütun (dar ekranda alt alta). */
export function GelenRaporlarPage() {
  const { search } = useLocation()
  const [sp, setSp] = useSearchParams()
  const me = useCurrentUser()
  const dar = useMedia(MQ_NAV_BOTTOM)
  const q = useApiGet('/api/raporlar/gelen')
  const kutu = useMemo(() => gelenKutusuOku(q.data), [q.data])
  // Tur 83-E: Yönetici (önizlemesiz — sunucu _yonetici_rolu ile aynı) kullanıcı seçer; diğerine seçici ve istek yok
  const yonetici = me.role === 'admin' && !me.onizleme
  const gk = Number(sp.get('gk') ?? '') || null
  const qg = useApiGet('/api/raporlar/gonderilenler', gk ? { query: { kullanici_id: gk } } : undefined, { enabled: yonetici })
  const gon = useMemo(() => gonderilenlerOku(qg.data), [qg.data])
  // seçici kullanıcı değişirken kaybolmasın: son gelen kullanıcı listesi tutulur; uç yoksa/hata → kendi listesi (/gelen)
  const [kullanicilar, setKullanicilar] = useState<{ id: number; ad: string }[]>([])
  if (gon.kullanicilar.length && gon.kullanicilar !== kullanicilar) setKullanicilar(gon.kullanicilar)
  const yedek = !yonetici || qg.isError
  const gonderilenler = yedek ? kutu.gonderdikleriniz : qg.isSuccess ? gon.kayitlar : []
  const kullaniciId = yedek ? me.id : (gk ?? me.id)
  const secili = Number(sp.get('g') ?? '') || null
  const seciliGonderim = yonetici ? Number(sp.get('gg') ?? '') || null : null
  const [sayfa, setSayfa] = useState(0)
  const gorunen = kutu.kayitlar.slice(sayfa * LISTE_SAYFA, (sayfa + 1) * LISTE_SAYFA)
  const geri = new URLSearchParams(search)
  geri.delete('g')
  geri.delete('gg')
  const kullaniciSec = (id: number) => {
    const n = new URLSearchParams(sp)
    if (id === me.id) n.delete('gk')
    else n.set('gk', String(id))
    n.delete('gg')
    setSp(n)
  }
  const liste = (
    <div className="dui-gr-bolme dui-noprint" data-testid="gelen-bolmeler">
      <section className="dui-gr-sol" aria-label="Gelen">
        <div className="dui-gr-gonderilen__ust">
          <h2 className="dui-rk-konu__baslik">Gelen</h2>
        </div>
        {q.isLoading && <Skeleton label="Gelen raporlar yükleniyor" />}
        {q.isError && <ErrorState title="Gelen raporlar alınamadı" message={errorText(q.error)} onRetry={() => void q.refetch()} />}
        {q.isSuccess && kutu.kayitlar.length === 0 && (
          <EmptyState kind="veri-yok" title="Gelen rapor yok">
            Size paylaşılan ve zamanlanan raporlar burada görünür.
          </EmptyState>
        )}
        {gorunen.length > 0 && (
          <ul className="dui-gr-liste" aria-label="Gelen raporlar">
            {gorunen.map((g) => (
              <Satir key={g.id} g={g} secili={g.id === secili && seciliGonderim === null} search={search} />
            ))}
          </ul>
        )}
        <Sayfalayici sayfa={sayfa} toplam={kutu.kayitlar.length} adet={LISTE_SAYFA} ad="Gelen raporlar" onSayfa={setSayfa} />
      </section>
      {q.isSuccess && (
        <div className="dui-gr-sol">
          <Gonderdikleriniz
            key={kullaniciId}
            liste={gonderilenler}
            adet={dar ? GONDERILEN_SAYFA_DAR : LISTE_SAYFA}
            kullanicilar={yedek ? [] : kullanicilar}
            yukleniyor={!yedek && qg.isLoading}
            kullaniciId={kullaniciId}
            benId={me.id}
            onKullanici={kullaniciSec}
            seciliGelen={seciliGonderim}
            search={search}
          />
        </div>
      )}
    </div>
  )
  const okunan =
    seciliGonderim !== null ? (
      <Ayrinti key={`gg${seciliGonderim}`} id={seciliGonderim} gonderim />
    ) : secili !== null ? (
      <Ayrinti key={secili} id={secili} />
    ) : null
  const baslik = `Gelen raporlar${kutu.okunmamis ? ` · ${fmtInt(kutu.okunmamis)} yeni` : ''}`
  const listeyeDon = okunan !== null && (
    <Link className={`${dugmeSinifi('ghost')} dui-noprint`} to={{ pathname: GELEN_YOLU, search: geri.toString() ? `?${geri.toString()}` : '' }}>
      <Icon name="chevron-left" /> Listeye dön
    </Link>
  )
  return (
    <PageFrame
      density="belge"
      className="dui-gr-sayfa"
      olc={false}
      yol={<Link to={{ pathname: '/raporlar', search }}>Raporlar</Link>}
      baslik={baslik}
      baslikId="sayfa-baslik"
      amac={okunan === null ? 'Size paylaşılan ve zamanlanan raporlar; gönderim anının görüntüsü; listeden seçtiğiniz rapor açılır.' : undefined}
      eylemler={listeyeDon || undefined}
      testId="gelen-sayfa"
    >
      {okunan ?? liste}
    </PageFrame>
  )
}

/** Kabuktaki bağlantı: okunmamış sayısıyla (Raporlar ekranı kapalıysa çizilmez — çağıran karar verir). */
export function GelenRaporlarBaglantisi() {
  const q = useApiGet('/api/raporlar/gelen/sayi')
  const n = (q.data as { okunmamis?: unknown } | undefined)?.okunmamis
  const sayi = typeof n === 'number' ? n : 0
  const ad = `Gelen raporlar${sayi ? ` · ${sayi} okunmamış` : ''}`
  return (
    <Link className={dugmeSinifi('ghost')} to={GELEN_YOLU} data-testid="gelen-raporlar" aria-label={ad} title={ad}>
      <Icon name="inbox" /> <span className="dui-topbar__status-text">Gelen raporlar</span>
      {sayi > 0 && <span className="dui-chip dui-num">{fmtInt(sayi)}</span>}
    </Link>
  )
}
