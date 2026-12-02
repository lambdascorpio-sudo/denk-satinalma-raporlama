/**
 * Raporlar kütüphanesi (Mesaj 39 karar 1–2; tasarım m39-kutuphane). Liste, kart değil: konu = başlık + satırlar; satırın
 * TAMAMI tek bağlantı (≥40 px), açıklama her satırda, rozetler yalnız durum (yıldız · Zamanlanmış · Paylaşıldı).
 * Yıldızlamak raporun çubuğunda — satırda ikinci tıklama hedefi yok. 1280+: 4 sütun (iç kaydırma yok), 1800+: "Sizin"
 * şeridi, 768–1279: 2 sütun + konu başına 3 satır ("N rapor daha"), telefon: akordeon. Yetki = yokluk: sunucunun
 * listesi neyse o.
 */
import { useId, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { Button, Chip, Dialog, EmptyState, dugmeSinifi, ErrorState, Icon, PageFrame, Segmented, Select, Skeleton, cipSatiriSarkar, fmtDate, fmtInt, useElementWidth, useMedia, MQ_PHONE, MQ_TABLET_DOWN, useTabloArama } from '../../ui'
import { apiSend, fmtTs, SendError } from '../yonetim/istek'
import { SABLONLAR } from './veri'
import { Zamanlananlar } from './PaylasZamanla'
import { GELEN_YOLU } from './GelenRaporlarPage'
import { useRaporIzinleri } from '../../auth/yetki'
import { CEYREK_ADI, cipSayilari, gorunurSon, gorunurYildiz, hazirKayitAdresi, hazirKayitOku, konularOku, kutuphaneAra, sonAcilanlar, sutunlaraDagit, yildizlar, type HazirRaporKaydi } from './hazir'
import { IZIN_NEDENI, gelenKutusuOku, kisaZaman, zamanRozeti, zamanlamalarOku, type RaporIzni, type Zamanlama } from './paylasim'

interface Kayit {
  id: number
  name: string
  owner: string
  mine: boolean
  lastRun: string | null
  dropped: number
  /** sahibine: paylaşımın vardığı kişi sayısı (Raporlar 3/3) */
  alici: number
  /** Tur 42 K1: hazır rapor kaydı (parametreleriyle) — açınca hazır rapor sayfası aynı parametrelerle */
  hazir: HazirRaporKaydi | null
}

function kayitlar(v: unknown): Kayit[] {
  if (!Array.isArray(v)) return []
  return v
    .filter((r): r is Record<string, unknown> => !!r && typeof r === 'object')
    .filter((r) => typeof r.id === 'number')
    .map((r) => ({
      id: r.id as number,
      name: String(r.name ?? ''),
      owner: String(r.owner ?? '—'),
      mine: r.mine === true,
      lastRun: typeof r.last_run_at === 'string' ? r.last_run_at : null,
      dropped: typeof r.dropped === 'number' ? r.dropped : 0,
      alici: typeof r.alici_sayisi === 'number' ? r.alici_sayisi : 0,
      hazir: r.taban === 'hazir' ? hazirKayitOku(r.hazir) : null,
    }))
}

/** Kütüphanenin tek satır biçimi — hazır, kayıtlı, son açılan aynı bileşen. */
interface Satir {
  anahtar: string
  to: { pathname: string; search?: string } | string
  soru: string
  aciklama: string
  kilit?: string | null
  yildiz?: boolean
  zaman?: string | null
  paylasildi?: string | null
  /** yalnız "Raporlarım › yönet": satır bağlantı değil, Sil düğmesi taşır */
  sil?: () => void
}
interface Grup {
  anahtar: string
  ad: string
  raporlar: Satir[]
}

type Gorunum = 'tum' | 'yildiz' | 'benim' | 'son'
const GORUNUMLER: { value: Gorunum; label: string }[] = [
  { value: 'tum', label: 'Tümü' },
  { value: 'yildiz', label: 'Yıldızlılar' },
  { value: 'benim', label: 'Raporlarım' },
  { value: 'son', label: 'Son açılanlar' },
]
const TABLET_SATIR = 3
const MQ_GENIS = '(min-width: 1800px)'

function SatirOgesi({ s }: { s: Satir }) {
  const id = useId()
  const icerik = (
    <>
      <span className="dui-rk-satir__ust">
        <span id={`${id}-s`} className="dui-rk-satir__soru" title={s.soru}>
          {s.soru}
        </span>
        <span className="dui-rk-satir__rozetler" data-testid="kutup-rozetler">
          {s.yildiz && (
            <span className="dui-rk-rozet" title="Yıldızlı">
              <Icon name="bookmark" size={12} />
              <span className="dui-sr">yıldızlı</span>
            </span>
          )}
          {s.zaman && (
            <span className="dui-rk-rozet" title="Zamanlanmış">
              <Icon name="clock" size={12} /> {s.zaman}
            </span>
          )}
          {s.paylasildi && (
            <span className="dui-rk-rozet" title="Paylaşıldı">
              <Icon name="user" size={12} /> {s.paylasildi}
            </span>
          )}
        </span>
      </span>
      <span id={`${id}-a`} className="dui-rk-satir__aciklama muted" title={s.kilit ? undefined : s.aciklama}>
        {s.kilit ? (
          <>
            <Icon name="lock" size={12} /> <span>{s.kilit}</span>
          </>
        ) : (
          s.aciklama
        )}
      </span>
    </>
  )
  if (s.sil)
    return (
      <li className="dui-rk-satir dui-rk-satir--yonet">
        <span className="dui-rk-satir__govde">{icerik}</span>
        <Button variant="ghost" icon="x" label={`${s.soru}: sil`} onClick={s.sil} />
      </li>
    )
  return (
    <li>
      <Link className="dui-rk-satir" to={s.to} aria-labelledby={`${id}-s`} aria-describedby={`${id}-a`} data-testid="kutup-satir">
        {icerik}
      </Link>
    </li>
  )
}

/** Konu: başlık + satırlar. `sinir` (tablet) verilirse fazlası "N rapor daha" ile açılır. */
function KonuBolumu({ g, sinir }: { g: Grup; sinir?: number }) {
  const id = useId()
  const [acik, setAcik] = useState(false)
  const gorunen = sinir !== undefined && !acik ? g.raporlar.slice(0, sinir) : g.raporlar
  const kalan = g.raporlar.length - gorunen.length
  return (
    <section className="dui-rk-konu" aria-labelledby={id}>
      <div className="dui-rk-konu__ust">
        <h2 id={id} className="dui-rk-konu__baslik">
          {g.ad}
        </h2>
        <span className="muted dui-num dui-rk-konu__sayi">{fmtInt(g.raporlar.length)}</span>
      </div>
      <ul className="dui-rk-konu__liste">
        {gorunen.map((s) => (
          <SatirOgesi key={s.anahtar} s={s} />
        ))}
      </ul>
      {kalan > 0 && (
        <Button variant="ghost" className="dui-rk-daha" onClick={() => setAcik(true)}>
          {fmtInt(kalan)} rapor daha
        </Button>
      )}
    </section>
  )
}

function Izgara({ gruplar, kip }: { gruplar: Grup[]; kip: 'masaustu' | 'tablet' | 'telefon' }) {
  if (kip === 'telefon')
    return (
      <div className="dui-rk-akordeon" data-testid="kutup-akordeon">
        {gruplar.map((g, i) => (
          <details key={g.anahtar} open={i === 0} className="dui-rk-akordeon__konu">
            <summary className="dui-rk-akordeon__baslik">
              {g.ad} <span className="muted dui-num">{fmtInt(g.raporlar.length)}</span>
            </summary>
            <ul className="dui-rk-konu__liste">
              {g.raporlar.map((s) => (
                <SatirOgesi key={s.anahtar} s={s} />
              ))}
            </ul>
          </details>
        ))}
      </div>
    )
  const n = kip === 'tablet' ? 2 : 4
  const sinir = kip === 'tablet' ? TABLET_SATIR : undefined
  const sutunlar = sutunlaraDagit(gruplar, n, sinir)
  return (
    <div className={`dui-rk-izgara dui-rk-izgara--${n}`} data-testid="kutup-izgara" data-sutun={n}>
      {sutunlar.map((sutun, i) => (
        <div key={i} className="dui-rk-izgara__sutun">
          {sutun.map((g) => (
            <KonuBolumu key={g.anahtar} g={g} sinir={sinir} />
          ))}
        </div>
      ))}
    </div>
  )
}

/** "Yeni rapor" = eski Gelişmiş: Yeni rapor (boş rapor) · Şablondan. İzin kapalıysa kilitli + neden (gizlenmez). */
function YeniRapor({ kurabilir, search }: { kurabilir: boolean; search: string }) {
  if (!kurabilir)
    return (
      <span className="dui-rk-kilitli-sar">
        <Button variant="primary" icon="lock" className="dui-rk-kilitli" disabled aria-description={IZIN_NEDENI.kur} title={IZIN_NEDENI.kur}>
          Yeni rapor
        </Button>
        <span className="muted dui-rk-neden" data-testid="yeni-rapor-neden">
          {IZIN_NEDENI.kur}
        </span>
      </span>
    )
  const ek = (k: string) => `${search ? `${search}&` : '?'}sablon=${k}`
  return (
    <>
      <Link className={dugmeSinifi('primary')} to={{ pathname: '/raporlar/yeni', search }} title="Boş rapor: kayıt türü, ölçü ve boyutla sıfırdan">
        <Icon name="plus" /> Yeni rapor
      </Link>
      <details className="dui-rk-menu">
        <summary className={dugmeSinifi('ghost')}>
          Şablondan <Icon name="chevron-down" size={14} />
        </summary>
        <div className="dui-rk-menu__panel" role="group" aria-label="Şablondan yeni rapor">
          {SABLONLAR.map((s) => (
            <Link key={s.key} className="dui-rk-menu__oge" to={{ pathname: '/raporlar/yeni', search: ek(s.key) }}>
              <strong>{s.title}</strong>
              <span className="muted">{s.sub}</span>
            </Link>
          ))}
        </div>
      </details>
    </>
  )
}

/** 1800+ "Sizin" şeridi: Son açılanlar · Yıldızlılar · Raporlarım · Gelen · Zamanlananlar (her biri ilk 3). */
function SizinSeridi({ bolumler }: { bolumler: { ad: string; satirlar: Satir[]; bos: string }[] }) {
  return (
    <section className="dui-rk-serit" aria-label="Sizin">
      {bolumler.map((b) => (
        <div key={b.ad} className="dui-rk-serit__bolum">
          <h2 className="dui-rk-konu__baslik">{b.ad}</h2>
          {b.satirlar.length ? (
            <ul className="dui-rk-konu__liste">
              {b.satirlar.slice(0, 3).map((s) => (
                <SatirOgesi key={s.anahtar} s={s} />
              ))}
            </ul>
          ) : (
            <p className="muted">{b.bos}</p>
          )}
        </div>
      ))}
    </section>
  )
}

const hazirYolu = (id: string, search: string) => ({ pathname: `/raporlar/hazir/${id}`, search })

/** Raporlar açılışı — kütüphane. `izin`: rolün rapor izinleri (KAPI bağlar; varsayılan açık). */
export function RaporlarPage({ izin: izinProp }: { izin?: RaporIzni } = {}) {
  // Tur 50-M: rol izinleri (Tur 50-C) — prop verilmezse /me'den
  const rolIzni = useRaporIzinleri()
  const izin: RaporIzni = izinProp ?? rolIzni
  const { search: hamArama } = useLocation()
  // görünüm parametresi yalnız bu sayfanın; açılan rapora/kurucuya taşınmaz (süzgeç taşınır)
  const search = useMemo(() => {
    const y = new URLSearchParams(hamArama)
    y.delete('gorunum')
    y.delete('sekme')
    return y.toString() ? `?${y.toString()}` : ''
  }, [hamArama])
  const qc = useQueryClient()
  const telefon = useMedia(MQ_PHONE)
  const tablet = useMedia(MQ_TABLET_DOWN)
  const genis = useMedia(MQ_GENIS)
  const kip = telefon ? 'telefon' : tablet ? 'tablet' : 'masaustu'
  const katalogQ = useApiGet('/api/raporlar/katalog')
  const kayitQ = useApiGet('/api/raporlar')
  const zamanQ = useApiGet('/api/raporlar/zamanlamalar')
  const sayiQ = useApiGet('/api/raporlar/gelen/sayi')
  const gelenQ = useApiGet('/api/raporlar/gelen', undefined, { enabled: genis })
  const konular = useMemo(() => konularOku(katalogQ.data), [katalogQ.data])
  const liste = useMemo(() => kayitlar(kayitQ.data), [kayitQ.data])
  const zamanlar = useMemo(() => zamanlamalarOku(zamanQ.data), [zamanQ.data])
  const [sp, setSp] = useSearchParams()
  const adresGorunumu = sp.get('gorunum') ?? (sp.get('sekme') === 'paylasilan' ? 'benim' : null)
  const gorunum: Gorunum = GORUNUMLER.some((g) => g.value === adresGorunumu) ? (adresGorunumu as Gorunum) : 'tum'
  const setGorunum = (g: Gorunum) =>
    setSp(
      (x) => {
        const y = new URLSearchParams(x)
        y.delete('sekme')
        if (g === 'tum') y.delete('gorunum')
        else y.set('gorunum', g)
        return y
      },
      { replace: true },
    )
  // Tur 64-A: arama URL'de (`ara`; paylaşılır, yenilenince kalır) — ortak tablo aramasının kancası; kutu kütüphanenin kendi
  // tasarımında kalır (tablo değil kart listesi), süzme anında (gecikmesiz) yazımdan
  const aramaDurumu = useTabloArama('ara', { gecikme: 250 })
  const aranan = aramaDurumu.taslak.trim()
  const [secili, setSecili] = useState<string[]>([])
  const [yonet, setYonet] = useState(false)
  const [zamanPencere, setZamanPencere] = useState(false)
  const [yildiz] = useState<string[]>(() => yildizlar())
  const [hata, setHata] = useState<string | null>(null)
  const [son] = useState(() => sonAcilanlar())
  const okunmamis = (sayiQ.data as { okunmamis?: unknown } | undefined)?.okunmamis
  const yeni = typeof okunmamis === 'number' ? okunmamis : 0

  // rozetler: zamanlama rapora göre (aktif olan önce), paylaşım kayıtlı raporda
  const zamanRozetleri = useMemo(() => {
    const m = new Map<string, Zamanlama>()
    for (const z of zamanlar) {
      const k = z.hazirId ? `h:${z.hazirId}` : `r:${z.raporId}`
      const var_ = m.get(k)
      if (!var_ || (!var_.aktif && z.aktif)) m.set(k, z)
    }
    return m
  }, [zamanlar])
  const rozetZamani = (k: string) => {
    const z = zamanRozetleri.get(k)
    return z ? zamanRozeti(z) : null
  }
  const sonraki = useMemo(
    () =>
      zamanlar
        .filter((z) => z.aktif && z.sonraki)
        .map((z) => z.sonraki as string)
        .sort()[0] ?? null,
    [zamanlar],
  )

  const hazirSatiri = (r: { id: string; soru: string; aciklama: string; kilit: string | null }, aciklama?: string): Satir => ({
    anahtar: r.id,
    to: hazirYolu(r.id, search),
    soru: r.soru,
    aciklama: aciklama ?? r.aciklama,
    kilit: r.kilit,
    yildiz: yildiz.includes(r.id),
    zaman: rozetZamani(`h:${r.id}`),
  })

  async function sil(r: Kayit) {
    setHata(null)
    try {
      await apiSend('DELETE', '/api/raporlar/{rapor_id}', { path: { rapor_id: r.id } })
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar'] })
    } catch (e) {
      setHata(e instanceof SendError || e instanceof Error ? e.message : 'Silinemedi')
    }
  }
  const kayitSatiri = (r: Kayit): Satir => ({
    anahtar: `k${r.id}`,
    to: r.hazir ? hazirKayitAdresi(r.hazir) : { pathname: `/raporlar/${r.id}`, search },
    soru: r.name,
    aciklama: [
      r.hazir ? (r.hazir.kayan ? `Hazır rapor · ${CEYREK_ADI[r.hazir.kayan]}` : 'Hazır rapor') : '',
      r.mine ? 'Benim' : r.owner !== '—' ? `${r.owner} paylaştı` : 'Size paylaşıldı',
      r.dropped > 0 ? `${r.dropped} süzgeç uygulanmaz` : '',
      r.lastRun ? `son ${fmtTs(r.lastRun, 'utc') ?? ''}` : '',
    ]
      .filter(Boolean)
      .join(' · '),
    zaman: rozetZamani(`r:${r.id}`),
    paylasildi: r.mine && r.alici ? `${fmtInt(r.alici)} kişi` : null,
    sil: yonet && r.mine && !telefon ? () => void sil(r) : undefined,
  })

  // arama + konu çipleri (karar 2): çip sayıları aramaya göre; çoklu seçim
  const sayilar = useMemo(() => cipSayilari(konular, aranan), [konular, aranan])
  const bulunan = useMemo(() => kutuphaneAra(konular, aranan).filter((k) => !secili.length || secili.includes(k.anahtar)), [konular, aranan, secili])
  const cipDegistir = (k: string) => setSecili((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]))

  const sonlar = useMemo(() => gorunurSon(son, konular, 20), [son, konular])
  const yildizlilar = useMemo(() => gorunurYildiz(yildiz, konular), [yildiz, konular])
  const sonSatirlari = sonlar.map(({ rapor, zaman }) => hazirSatiri(rapor, `${fmtTs(zaman, 'utc') ?? fmtDate(zaman)} · ${rapor.aciklama}`))

  let gruplar: Grup[]
  if (gorunum === 'yildiz') gruplar = yildizlilar.length ? [{ anahtar: 'yildiz', ad: 'Yıldızlılar', raporlar: yildizlilar.map((r) => hazirSatiri(r)) }] : []
  else if (gorunum === 'son') gruplar = sonSatirlari.length ? [{ anahtar: 'son', ad: 'Son açtıklarınız', raporlar: sonSatirlari }] : []
  else if (gorunum === 'benim') gruplar = liste.length ? [{ anahtar: 'benim', ad: 'Raporlarım', raporlar: liste.map(kayitSatiri) }] : []
  else gruplar = bulunan.map((k) => ({ anahtar: k.anahtar, ad: k.ad, raporlar: k.raporlar.map((r) => hazirSatiri(r)) }))

  const gelenKutu = useMemo(() => gelenKutusuOku(gelenQ.data), [gelenQ.data])
  const sizin = genis
    ? [
        { ad: 'Son açılanlar', satirlar: sonSatirlari, bos: 'Henüz açtığınız rapor yok' },
        { ad: 'Yıldızlılar', satirlar: yildizlilar.map((r) => hazirSatiri(r)), bos: 'Raporun çubuğundaki Yıldız ile ekleyin' },
        { ad: 'Raporlarım', satirlar: liste.map(kayitSatiri), bos: 'Kayıtlı rapor yok' },
        {
          ad: 'Gelen',
          satirlar: gelenKutu.kayitlar.map(
            (g): Satir => ({ anahtar: `g${g.id}`, to: { pathname: GELEN_YOLU, search: `?g=${g.id}` }, soru: g.baslik, aciklama: `${kisaZaman(g.olusma)}${g.okundu ? '' : ' · yeni'}` }),
          ),
          bos: 'Gelen rapor yok',
        },
        {
          ad: 'Zamanlananlar',
          satirlar: zamanlar.map(
            (z): Satir => ({
              anahtar: `z${z.id}`,
              to: z.hazirId ? hazirYolu(z.hazirId, search) : { pathname: `/raporlar/${z.raporId ?? ''}`, search },
              soru: z.ad,
              aciklama: z.aktif ? `sonraki ${kisaZaman(z.sonraki)}` : 'duraklatıldı',
            }),
          ),
          bos: 'Zamanlanmış rapor yok',
        },
      ]
    : []

  const yukleniyor = gorunum === 'benim' ? kayitQ.isLoading : katalogQ.isLoading
  // Tur 88-C2: konu çipleri kabın genişliğine sığmıyorsa (ikinci satıra sarkıyorsa) tek satır seçici; ölçü yoksa çip
  const konuKapRef = useRef<HTMLDivElement>(null)
  const konuKap = useElementWidth(konuKapRef, undefined, [gorunum, konular.length])
  const konuSecici = telefon || (konuKap !== null && konuKap > 0 && cipSatiriSarkar(konular.map((k) => `${k.ad} ${sayilar[k.anahtar] != null ? (fmtInt(sayilar[k.anahtar]) ?? '') : ''}`), konuKap))
  return (
    <PageFrame
      density="pano"
      className="page dui-listpage dui-listpage--pano dui-rk-kutup"
      baslik="Raporlar"
      amac="Satıra tıklayın, rapor açılır; yıldız, paylaş ve zamanla raporun çubuğundadır."
      eylemler={
        <span className="dui-toolbar dui-noprint">
          {/* Tur 83: telefonda iki düğme tek satır — kısa etiket; tam ad aria-label/title'da (sonraki gönderim pencerede) */}
          {telefon ? (
            <Link
              className={dugmeSinifi('ghost')}
              to={{ pathname: GELEN_YOLU, search }}
              data-testid="kutup-gelen"
              aria-label={`Gelen raporlar${yeni ? ` · ${fmtInt(yeni)} yeni` : ''}`}
              title={`Gelen raporlar${yeni ? ` · ${fmtInt(yeni)} yeni` : ''}`}
            >
              <Icon name="inbox" /> Gelen{yeni ? ` ${fmtInt(yeni)}` : ''}
            </Link>
          ) : (
            <Link className={dugmeSinifi('ghost')} to={{ pathname: GELEN_YOLU, search }} data-testid="kutup-gelen">
              <Icon name="inbox" /> Gelen raporlar{yeni ? ` · ${fmtInt(yeni)} yeni` : ''}
            </Link>
          )}
          <Button
            variant="ghost"
            icon="clock"
            onClick={() => setZamanPencere(true)}
            data-testid="kutup-zamanlananlar"
            title={telefon && sonraki ? `Zamanlananlar · ${fmtInt(zamanlar.length)} · sonraki ${kisaZaman(sonraki)}` : undefined}
          >
            {telefon ? (
              `Zamanlananlar ${fmtInt(zamanlar.length)}`
            ) : (
              <>
                Zamanlananlar · {fmtInt(zamanlar.length)}
                {sonraki ? ` · sonraki ${kisaZaman(sonraki)}` : ''}
              </>
            )}
          </Button>
          {!telefon && <YeniRapor kurabilir={izin.kur} search={search} />}
        </span>
      }
      suzgec={
        <>
      <div className="dui-rk-arac dui-noprint">
        <Segmented<Gorunum> label="Görünüm" value={gorunum} onChange={setGorunum} options={GORUNUMLER} />
        {gorunum === 'tum' && (
          <label className="dui-searchbox dui-rk-arama">
            <Icon name="search" size={18} />
            <input type="search" value={aramaDurumu.taslak} onChange={(e) => aramaDurumu.setTaslak(e.target.value)} placeholder={telefon ? 'Rapor ara' : 'Soru ya da açıklamada ara: “gecikme”, “tasarruf”…'} title={telefon ? 'Soru ya da açıklamada ara: “gecikme”, “tasarruf”…' : undefined} aria-label="Rapor ara" autoComplete="off" />
          </label>
        )}
        {gorunum === 'benim' && !telefon && liste.some((r) => r.mine) && (
          <Button variant="ghost" aria-pressed={yonet} onClick={() => setYonet(!yonet)}>
            {yonet ? 'Bitti' : 'Kayıtlıları yönet'}
          </Button>
        )}
      </div>
      {/* Tur 83: telefonda 13 çip 7 satıra sarıyordu — tek seçim kutusu (aynı süzgeç). Tur 88-C2 (ekran kuralı A4): masaüstü
          ve tablette de çip kümesi ikinci satıra sarkıyorsa tek satır seçiciye iner; tek satıra sığan küme çip kalır */}
      {gorunum === 'tum' && konular.length > 0 && (
        <div ref={konuKapRef} className="dui-rk-cipler dui-pageframe__tamsatir dui-noprint" role={konuSecici ? undefined : 'group'} aria-label={konuSecici ? undefined : 'Konular'}>
          {konuSecici ? (
          <Select
            aria-label="Konu"
            className="dui-rk-konu-sec"
            data-testid="konu-secimi"
            value={secili.length === 1 ? secili[0] : ''}
            onChange={(e) => setSecili(e.target.value ? [e.target.value] : [])}
            options={[
              { value: '', label: secili.length > 1 ? `${fmtInt(secili.length)} konu seçili` : 'Tüm konular' },
              ...konular.map((k) => ({ value: k.anahtar, label: `${k.ad} · ${fmtInt(sayilar[k.anahtar]) ?? 'veri yok'}` })),
            ]}
          />
          ) : (
          konular.map((k) => {
            const n = sayilar[k.anahtar] ?? 0
            return (
              <Chip
                key={k.anahtar}
                active={secili.includes(k.anahtar)}
                className={n === 0 ? 'dui-rk-cip--bos' : undefined}
                onClick={() => cipDegistir(k.anahtar)}
                testId="konu-cipi"
              >
                {k.ad} <span className="dui-num">{fmtInt(n)}</span>
              </Chip>
            )
          })
          )}
        </div>
      )}
        </>
      }
    >
      {genis && gorunum === 'tum' && !aranan && <SizinSeridi bolumler={sizin} />}
      {katalogQ.isError && <ErrorState title="Rapor listesi alınamadı" message={errorText(katalogQ.error)} onRetry={() => void katalogQ.refetch()} />}
      {gorunum === 'benim' && kayitQ.isError && <ErrorState title="Kayıtlı raporlar alınamadı" message={errorText(kayitQ.error)} onRetry={() => void kayitQ.refetch()} />}
      {hata && <ErrorState title="İşlem yapılamadı" message={hata} />}
      {yukleniyor && <Skeleton label="Raporlar yükleniyor" />}
      {!yukleniyor && gruplar.length === 0 && (
        <BosGorunum gorunum={gorunum} aranan={aranan} katalogBos={katalogQ.isSuccess && konular.length === 0} />
      )}
      {gruplar.length > 0 && <Izgara gruplar={gruplar} kip={kip} />}
      <Dialog
        open={zamanPencere}
        size="genis"
        title="Zamanlananlar"
        sub="her alıcı kendi yetkisiyle alır · zamanlamayı kuran ya da Yönetici değiştirir"
        icon="clock"
        onClose={() => setZamanPencere(false)}
        actions={<Button onClick={() => setZamanPencere(false)}>Kapat</Button>}
      >
        <Zamanlananlar masaustu={!telefon} izin={izin} />
      </Dialog>
    </PageFrame>
  )
}

function BosGorunum({ gorunum, aranan, katalogBos }: { gorunum: Gorunum; aranan: string; katalogBos: boolean }) {
  if (gorunum === 'yildiz') return <EmptyState kind="veri-yok" title="Yıldızlı rapor yok">Bir raporu açın ve çubuktaki Yıldız ile buraya ekleyin.</EmptyState>
  if (gorunum === 'son') return <EmptyState kind="veri-yok" title="Henüz açtığınız rapor yok">Açtığınız raporlar burada en yeniden eskiye sıralanır.</EmptyState>
  if (gorunum === 'benim')
    return (
      <EmptyState kind="veri-yok" title="Henüz kayıtlı rapor yok">
        “Yeni rapor” ile kurun ya da bir hazır raporu açıp çubuktaki Kaydet ile kendi kopyanızı saklayın.
      </EmptyState>
    )
  if (katalogBos) return <EmptyState kind="yetki-yok" title="Görebileceğiniz hazır rapor yok">Hazır raporlar veri yetkinize göre listelenir.</EmptyState>
  if (aranan) return <EmptyState kind="suzgecle-bos" title="Sonuç yok">Bu aramayla eşleşen rapor yok. Başka bir sözcük deneyin.</EmptyState>
  return <EmptyState kind="suzgecle-bos" title="Seçili konularda rapor yok">Konu seçimini değiştirin.</EmptyState>
}
