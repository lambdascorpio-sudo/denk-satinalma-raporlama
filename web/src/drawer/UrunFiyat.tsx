/**
 * Ürün çekmecesi · Fiyat geçmişi (mesaj9 M1 + M2) — kaynak `/api/products/{id}/fiyat-gecmisi` (app/services/analytics/
 * fiyat_gecmisi.py). HESAP SUNUCUDA: seri (firma × para birimi × ölçü birimi), 10× şüphe, aynı gün ağırlıklı nokta,
 * önceki alıma göre değişim (icgoru.onceki_alim), ton (±%2 sınır dahil nötr), aylık ortalama, en ucuz teklif. Burada
 * yalnız okunur ve çizilir; para birimleri ayrı seri/küçük çoklu, tek eksen yok. Eksik değer "veri yok", 0 değil.
 */
import { useState } from 'react'
import { useApiGet } from '../api/query'
import { useTesisKapisi } from '../shell/filters'
import { errorCode, errorText } from '../components/ErrorBox'
import {
  Card,
  DeltaBars,
  EmptyState,
  ErrorState,
  LinkButton,
  Metric,
  NoticeCard,
  SeriesLegend,
  Skeleton,
  TimeScatter,
  fmtDate,
  fmtDec,
  fmtInt,
  fmtPct,
  seriesTable,
  type DeltaBar,
  type SeriesTone,
  type TimeMarker,
  type TimeOutside,
  type TimePoint,
  type TimeStep,
  fmtAnlamli,
} from '../ui'
import { arr, bool, num, obj, str, type Obj } from '../pages/satinalma/kapsam'
import type { DrawerRef } from './drawerState'

/** Tur 35-D: tedarikçi adı → tedarikçi çekmecesi (verilmezse düz metin) */
type TedarikciAc = (r: DrawerRef) => void

type Ton = 'iyi' | 'kotu' | 'notr'
export interface Alim {
  kalemId: number
  tarih: string
  fiyat: number
  miktar: number | null
  tedarikciId: number | null
  tedarikci: string | null
  sinif: 'temiz' | 'supheli' | 'belirsiz'
  medyanaOran: number | null
}
export interface Degisim {
  tarih: string
  fiyat: number | null
  ayniGun: number
  durum: string
  neden: string | null
  pct: number | null
  ton: Ton | null
  oncekiFiyat: number | null
  oncekiTarih: string | null
}
/** karar 2026-10-04: tek ALIM (kalem) ve önceki alıma göre değişimi — sunucu `fiyat_gecmisi.alim_degisimleri`
 * (programdaki TEK tanım `icgoru.onceki_alim`: önceki EN SON alım GÜNÜ, çok alımlı günde miktar ağırlıklı ortalama, aynı
 * gün kıyaslanmaz). Özet "Son alımlar" listesi ve "Son fiyat" kutusu bunu okur; burada hesap yok. */
export interface SonAlim {
  iptal: boolean
  kalemId: number
  tarih: string
  tedarikciId: number | null
  tedarikci: string | null
  fiyat: number
  /** Tur 41 B: alımın KENDİ miktarı (yuvarlanmaz; birim = `birim`) — veri yok null */
  miktar: number | null
  /** Tur 41 B: miktar 10× işareti (sunucu MIKTAR_SUPHE_KURALI; yalnız işaret) — iptal kalemde null */
  miktarSinif: Alim['sinif'] | null
  paraBirimi: string
  birim: string | null
  sinif: Alim['sinif']
  ayniGun: number
  durum: string
  neden: string | null
  pct: number | null
  ton: Ton | null
  oncekiFiyat: number | null
  oncekiTarih: string | null
  oncekiAyniGun: number
}
/** Tur 41 B: alım sıklığı (sunucu `fiyat_gecmisi._siklik`; veri tarihine göre) */
export interface Siklik {
  alimGunu: number
  ortAralikGun: number | null
  sonAlimdanGun: number | null
  referansTarih: string | null
  neden: string | null
}
/** Teklif katmanının noktası. Tur 91-B: başka para birimli teklif TL karşılığıyla serinin para birimine çevrildiyse
 * orijinal fiyat/para birimi ve kur notu (en ucuz ve rakip ayrı); çevrim yoksa null. */
export interface TeklifNoktasi {
  kalemId: number
  tarih: string
  fiyat: number
  alimFiyati: number
  rakipFiyat: number | null
  pct: number | null
  ham: number | null
  hamPb: string | null
  kurNotu: string | null
  rakipHam: number | null
  rakipHamPb: string | null
  rakipKurNotu: string | null
}
export interface Seri {
  anahtar: string
  firma: string | null
  tesisler: { tesis: string; alim: number | null }[]
  paraBirimi: string
  birim: string | null
  alim: number
  olcekte: number
  supheli: number
  iptal: number
  belirsiz: number
  birimsizHaric: number
  ort: number | null
  enDusuk: { fiyat: number; tarih: string | null; tedarikci: string | null; tedarikciId: number | null } | null
  son: Degisim | null
  sonAlim: SonAlim | null
  sonAlimlar: SonAlim[]
  siklik: Siklik | null
  grafik: boolean
  alimlar: Alim[]
  gunler: { tarih: string; fiyat: number; ayniGun: number; kalemler: number[] }[]
  degisim: Degisim[]
  aylik: { ay: string; fiyat: number | null; alim: number }[]
  tedarikciler: { id: number | null; ad: string | null; alim: number }[]
  teklif: { durum: 'var' | 'teklif_yok' | 'dokum_yok' | 'kapsam_disi'; neden: string | null; noktalar: TeklifNoktasi[] }
}
export interface FiyatGecmisi {
  seriler: Seri[]
  notrEsik: number
  haric: { fiyatsiz: number; tarihsiz: number; birimsiz: number }
}

const ton = (v: unknown): Ton | null => (v === 'iyi' || v === 'kotu' || v === 'notr' ? v : null)
const sinif = (v: unknown): Alim['sinif'] => (v === 'supheli' || v === 'belirsiz' ? v : 'temiz')
const tdurum = (v: unknown): Seri['teklif']['durum'] => (v === 'var' || v === 'dokum_yok' || v === 'kapsam_disi' ? v : 'teklif_yok')

function degisim(o: Obj): Degisim {
  return {
    tarih: str(o.tarih) ?? '',
    fiyat: num(o.fiyat),
    ayniGun: num(o.ayni_gun) ?? 1,
    durum: str(o.durum) ?? 'hesaplanamaz',
    neden: str(o.neden),
    pct: num(o.pct),
    ton: ton(o.ton),
    oncekiFiyat: num(o.onceki_fiyat),
    oncekiTarih: str(o.onceki_tarih),
  }
}

function sonAlim(o: Obj | null | undefined): SonAlim | null {
  if (!o || num(o.fiyat) === null || !str(o.tarih)) return null
  return {
    kalemId: num(o.kalem_id) ?? 0,
    tarih: str(o.tarih) as string,
    tedarikciId: num(o.tedarikci_id) !== null && (num(o.tedarikci_id) as number) > 0 ? num(o.tedarikci_id) : null,
    tedarikci: str(o.tedarikci),
    fiyat: num(o.fiyat) as number,
    miktar: num(o.miktar),
    iptal: o.line_status === 'iptal',
    miktarSinif: o.miktar_sinif === null || o.miktar_sinif === undefined ? null : sinif(o.miktar_sinif),
    paraBirimi: str(o.para_birimi) ?? '',
    birim: str(o.birim),
    sinif: sinif(o.sinif),
    ayniGun: num(o.ayni_gun) ?? 1,
    durum: str(o.durum) ?? 'hesaplanamaz',
    neden: str(o.neden),
    pct: num(o.pct),
    ton: ton(o.ton),
    oncekiFiyat: num(o.onceki_fiyat),
    oncekiTarih: str(o.onceki_tarih),
    oncekiAyniGun: num(o.onceki_ayni_gun) ?? 0,
  }
}

function siklik(o: Obj | null | undefined): Siklik | null {
  if (!o) return null
  return {
    alimGunu: num(o.alim_gunu) ?? 0,
    ortAralikGun: num(o.ort_aralik_gun),
    sonAlimdanGun: num(o.son_alimdan_gun),
    referansTarih: str(o.referans_tarih),
    neden: str(o.neden),
  }
}

export function parseFiyatGecmisi(raw: unknown): FiyatGecmisi | null {
  const o = obj(raw)
  if (!o) return null
  const b = obj(o.basis) ?? {}
  const h = obj(b.haric) ?? {}
  const seriler: Seri[] = arr(o.seriler).flatMap((s) => {
    const oz = obj(s.ozet) ?? {}
    const pb = str(s.para_birimi)
    if (!pb) return []
    const ed = obj(oz.en_dusuk)
    const son = obj(oz.son)
    const tk = obj(s.teklif) ?? {}
    return [
      {
        anahtar: str(s.anahtar) ?? pb,
        firma: str(s.firma),
        tesisler: arr(s.tesisler).flatMap((t) => {
          const tesis = str(t.tesis)
          return tesis ? [{ tesis, alim: num(t.alim) }] : []
        }),
        paraBirimi: pb,
        birim: str(s.birim),
        alim: num(oz.alim) ?? 0,
        olcekte: num(oz.olcekte) ?? 0,
        supheli: num(oz.supheli) ?? 0,
        iptal: num(oz.iptal) ?? 0,
        belirsiz: num(oz.belirsiz) ?? 0,
        birimsizHaric: num(oz.birimsiz_haric) ?? 0,
        ort: num(oz.agirlikli_ort),
        enDusuk: ed && num(ed.fiyat) !== null ? { fiyat: num(ed.fiyat) as number, tarih: str(ed.tarih), tedarikci: str(ed.tedarikci), tedarikciId: num(ed.tedarikci_id) !== null && (num(ed.tedarikci_id) as number) > 0 ? num(ed.tedarikci_id) : null } : null,
        son: son ? degisim(son) : null,
        sonAlim: sonAlim(obj(oz.son_alim)),
        siklik: siklik(obj(oz.siklik)),
        sonAlimlar: arr(s.son_alimlar).flatMap((a) => {
          const x = sonAlim(a)
          return x ? [x] : []
        }),
        grafik: bool(s.grafik) ?? false,
        alimlar: arr(s.alimlar).flatMap((a) =>
          num(a.fiyat) === null || !str(a.tarih)
            ? []
            : [{ kalemId: num(a.kalem_id) ?? 0, tarih: str(a.tarih) as string, fiyat: num(a.fiyat) as number, miktar: num(a.miktar), tedarikciId: num(a.tedarikci_id), tedarikci: str(a.tedarikci), sinif: sinif(a.sinif), medyanaOran: num(a.medyana_oran) }],
        ),
        gunler: arr(s.gunler).flatMap((g) =>
          num(g.fiyat) === null ? [] : [{ tarih: str(g.tarih) ?? '', fiyat: num(g.fiyat) as number, ayniGun: num(g.ayni_gun) ?? 1, kalemler: Array.isArray(g.kalemler) ? g.kalemler.filter((x): x is number => typeof x === 'number') : [] }],
        ),
        degisim: arr(s.degisim).map(degisim),
        aylik: arr(s.aylik).map((a) => ({ ay: str(a.ay) ?? '', fiyat: num(a.fiyat), alim: num(a.alim) ?? 0 })),
        tedarikciler: arr(s.tedarikciler).map((t) => ({ id: num(t.id), ad: str(t.ad), alim: num(t.alim) ?? 0 })),
        teklif: {
          durum: tdurum(tk.durum),
          neden: str(tk.neden),
          noktalar: arr(tk.noktalar).flatMap((p) =>
            num(p.fiyat) === null || num(p.alim_fiyati) === null ? [] : [{ kalemId: num(p.kalem_id) ?? 0, tarih: str(p.tarih) ?? '', fiyat: num(p.fiyat) as number, alimFiyati: num(p.alim_fiyati) as number, rakipFiyat: num(p.rakip_fiyat), pct: num(p.pct), ham: num(p.ham_fiyat), hamPb: str(p.ham_pb), kurNotu: str(p.kur_notu), rakipHam: num(p.rakip_ham_fiyat), rakipHamPb: str(p.rakip_ham_pb), rakipKurNotu: str(p.rakip_kur_notu) }],
          ),
        },
      },
    ]
  })
  return { seriler, notrEsik: num(b.notr_esik_pct) ?? 2, haric: { fiyatsiz: num(h.fiyatsiz) ?? 0, tarihsiz: num(h.tarihsiz) ?? 0, birimsiz: num(h.birimsiz) ?? 0 } }
}

/** Fiyat metni: en az 2 ondalık (3,49), 4'e kadar gerekirse. */
export const fiyat = (v: number | null | undefined) => (v === null || v === undefined ? null : fmtAnlamli(v))
const gunAy = (iso: string | null) => (iso ? (fmtDate(iso) ?? '').slice(0, 5) : '')
export const birimEtiketi = (s: Pick<Seri, 'paraBirimi' | 'birim'>) => (s.birim ? `${s.paraBirimi}/${s.birim}` : s.paraBirimi)
const ayBasi = (ay: string) => `${ay}-01`
const sonrakiAy = (ay: string) => {
  const y = +ay.slice(0, 4)
  const m = +ay.slice(5, 7)
  return m === 12 ? `${y + 1}-01-01` : `${y}-${String(m + 1).padStart(2, '0')}-01`
}
const KARSILASTIRMA = 'aynı firma · aynı ürün kodu · aynı para birimi'

export function UrunFiyatGecmisi({ id, onOpen }: { id: number; onOpen?: TedarikciAc }) {
  const q = useApiGet('/api/products/{product_id}/fiyat-gecmisi', { path: { product_id: id } })
  const [secili, setSecili] = useState<string | null>(null)
  if (q.isPending) return <Skeleton layout="tablo" label="Fiyat geçmişi yükleniyor" />
  if (q.isError)
    return (
      <ErrorState title="Fiyat geçmişi alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    )
  const d = parseFiyatGecmisi(q.data)
  if (!d || d.seriler.length === 0)
    return (
      <EmptyState kind="veri-yok" title="Fiyatlı alım yok">
        Bu ürünün birim fiyatı ve onay tarihi dolu alımı yok
        {d && d.haric.fiyatsiz + d.haric.tarihsiz > 0 ? ` (fiyatsız ${fmtInt(d.haric.fiyatsiz)} · tarihsiz ${fmtInt(d.haric.tarihsiz)} kalem)` : ''}.
      </EmptyState>
    )
  const s = d.seriler.find((x) => x.anahtar === secili) ?? d.seriler[0]
  if (!s) return null
  return (
    <div className="dui-stack" data-testid="urun-fiyat-gecmisi">
      {d.seriler.length > 1 && <KucukCoklu d={d} secili={s.anahtar} onSec={setSecili} />}
      <SeriAyrinti s={s} notr={d.notrEsik} coklu={d.seriler.length > 1} onOpen={onOpen} />
    </div>
  )
}

/** Tur 77: seri tek tesise ait değil; başlıkta en çok 3 etiket, tamamı alım sayısıyla ipucunda. Kapı kapalı ya da liste boşsa çizilmez. */
function SeriTesisleri({ s }: { s: Seri }) {
  const acik = useTesisKapisi()
  if (!acik || s.tesisler.length === 0) return null
  const kalan = s.tesisler.length - 3
  return (
    <span data-testid="seri-tesisleri" title={s.tesisler.map((t) => (t.alim === null ? t.tesis : `${t.tesis}: ${fmtInt(t.alim)} alım`)).join(' · ')}>
      {` · ${s.tesisler.slice(0, 3).map((t) => t.tesis).join(' · ')}${kalan > 0 ? ` · +${fmtInt(kalan)} tesis` : ''}`}
    </span>
  )
}

function KucukCoklu({ d, secili, onSec }: { d: FiyatGecmisi; secili: string; onSec: (k: string) => void }) {
  const pbSay = new Set(d.seriler.map((s) => s.paraBirimi)).size
  const firmaSay = new Set(d.seriler.map((s) => s.firma)).size
  return (
    <Card title={<>Fiyat geçmişi</>} right={<span className="dui-card__sub">{fmtInt(d.seriler.length)} seri{pbSay > 1 ? ` · ${fmtInt(pbSay)} para birimi` : ''}{firmaSay > 1 ? ` · ${fmtInt(firmaSay)} firma` : ''} · ayrı eksen</span>}>
      <div className="dui-kucukcoklu">
        {d.seriler.map((s) => {
          const temiz = s.alimlar.filter((a) => a.sinif === 'temiz')
          return (
            <button key={s.anahtar} type="button" className="dui-kucukcoklu__item" aria-pressed={s.anahtar === secili} onClick={() => onSec(s.anahtar)}>
              <span className="dui-kucukcoklu__title">
                <strong>{birimEtiketi(s)}</strong> · {fmtInt(s.alim)} alım{s.firma ? ` · ${s.firma}` : ''}
                <SeriTesisleri s={s} />
              </span>
              {s.gunler.length >= 2 ? (
                <TimeScatter
                  points={temiz.map((a) => ({ key: String(a.kalemId), t: a.tarih, y: a.fiyat, tone: 0 as SeriesTone, title: `${fmtDate(a.tarih)} · ${fiyat(a.fiyat)} ${birimEtiketi(s)}` }))}
                  formatY={(v) => fiyat(v) ?? ''}
                  label={`${birimEtiketi(s)} fiyat noktaları`}
                  width={320}
                  height={140}
                />
              ) : s.gunler[0] ? (
                <span className="dui-card__sub">
                  tek alım: <span className="dui-num">{fiyat(s.gunler[0].fiyat)}</span> · {fmtDate(s.gunler[0].tarih)} — grafik çizilmez
                </span>
              ) : (
                <span className="dui-nodata">ölçekte alım yok</span>
              )}
            </button>
          )
        })}
      </div>
      <span className="dui-card__sub">Kura çevrilmez, tek eksene konmaz. Her serinin kendi ölçeği ve kendi değişim zinciri var. Seçili seri aşağıda ayrıntılı.</span>
    </Card>
  )
}

/** "Son alım" alt satırı: sunucu `ozet.son_alim` (önceki alım günü; çok alımlıysa günün ortalaması — açıkça yazılır). */
function sonAlimAlt(s: Seri): string {
  const o = s.sonAlim
  if (!o) return 'veri yok'
  if (o.pct !== null) return `${o.oncekiAyniGun > 1 ? `önceki gün ${fmtInt(o.oncekiAyniGun)} alım ort.` : 'önceki alım'} ${fiyat(o.oncekiFiyat)} · ${fmtPct(o.pct, { signed: true })}`
  if (o.durum === 'ilk_alim') return 'ilk alım · önceki yok'
  return o.neden ?? 'karşılaştırılmadı'
}

/** (i) notu: önceki alım gününde birden çok alım varsa kıyas o günün miktar ağırlıklı ortalamasıyladır. */
export function ayniGunNotu(o: SonAlim | null): string | null {
  if (!o || o.oncekiTarih === null || o.oncekiAyniGun < 2) return null
  return `Önceki alım günü ${fmtDate(o.oncekiTarih)}: ${fmtInt(o.oncekiAyniGun)} alım var, kıyas o günün miktar ağırlıklı ortalamasıyla (${fiyat(o.oncekiFiyat)}).`
}

/** Satır etiketi: neye kıyaslandığı — "önceki gün 09.09.2026 · 2 alım ort. 21,38" ya da "önceki alım 11.05.2026". */
export function oncekiEtiketi(o: SonAlim): string | null {
  if (o.pct === null || o.oncekiTarih === null) return null
  return o.oncekiAyniGun > 1
    ? `önceki gün ${fmtDate(o.oncekiTarih)} · ${fmtInt(o.oncekiAyniGun)} alım ort. ${fiyat(o.oncekiFiyat)}`
    : `önceki alım ${fmtDate(o.oncekiTarih)}`
}

export function SeriAyrinti({ s, notr, coklu, onOpen }: { s: Seri; notr: number; coklu: boolean; onOpen?: TedarikciAc }) {
  const be = birimEtiketi(s)
  const disari = s.alimlar.filter((a) => a.sinif !== 'temiz')
  return (
    <>
      <div className="dui-grid-4">
        <Metric label="Alım" value={fmtInt(s.alim)} sub={`${fmtInt(s.olcekte)} ölçekte${s.supheli ? ` · ${fmtInt(s.supheli)} şüpheli` : ''}${s.belirsiz ? ` · ${fmtInt(s.belirsiz)} belirsiz` : ''}${s.iptal ? ` · ${fmtInt(s.iptal)} iptal` : ''}`} />
        <Metric label="Ağırlıklı ort." value={fiyat(s.ort)} sub={`${be}${disari.length ? ' · şüpheli hariç' : ''}`} />
        <Metric label="En düşük" value={fiyat(s.enDusuk?.fiyat)} sub={
            s.enDusuk ? (
              <>
                {gunAy(s.enDusuk.tarih)} ·{' '}
                {s.enDusuk.tedarikciId !== null && onOpen ? (
                  <LinkButton onClick={() => onOpen({ kind: 'tedarikci', id: s.enDusuk?.tedarikciId as number })} title="Tedarikçi çekmecesini aç">
                    {s.enDusuk.tedarikci ?? `Tedarikçi #${s.enDusuk.tedarikciId}`}
                  </LinkButton>
                ) : (
                  (s.enDusuk.tedarikci ?? 'tedarikçi yok')
                )}
              </>
            ) : undefined
          }
        />
        <Metric label="Son alım" tone={s.sonAlim?.ton === 'kotu' ? 'kotu' : undefined} value={fiyat(s.sonAlim?.fiyat)} sub={sonAlimAlt(s)} />
      </div>
      {!s.birim && (
        <p className="dui-sentence__rule" data-testid="birim-bilinmiyor">
          Ölçü birimi dökümde boş: aynı ürün kodu aynı birim sayılır (birim varsayılmaz, yazılmaz).
        </p>
      )}
      {s.birimsizHaric > 0 && (
        <NoticeCard kind="kismi" title={`${fmtInt(s.birimsizHaric)} alımda birim boş`}>
          {s.birim} varsayılmaz; bu alımlar grafikte ve ortalamada yok.
        </NoticeCard>
      )}
      {s.grafik ? <FiyatGrafigi s={s} onOpen={onOpen} /> : <TekAlim s={s} />}
      <DegisimGrafigi s={s} notr={notr} coklu={coklu} />
    </>
  )
}

function TekAlim({ s }: { s: Seri }) {
  const g = s.gunler[0]
  const a = g ? s.alimlar.find((x) => g.kalemler.includes(x.kalemId)) : null
  return (
    <Card title={<>Fiyat geçmişi · {birimEtiketi(s)}<SeriTesisleri s={s} /></>} right={<span className="dui-card__sub">{KARSILASTIRMA}</span>}>
        <span hidden data-testid="tek-alim" />
      <p>
        {g ? (
          <>
            Bu seride tek alım günü var:{' '}
            <strong className="dui-num">
              {fiyat(g.fiyat)} {birimEtiketi(s)}
            </strong>{' '}
            · {fmtDate(g.tarih)}
            {a?.tedarikci ? ` · ${a.tedarikci}` : ''}. Grafik ve değişim için en az 2 alım gerekir.
          </>
        ) : (
          'Bu seride ölçeğe uygun alım yok; grafik çizilmez.'
        )}
      </p>
      <span className="dui-card__sub">Tek noktalı grafik çizilmez; eksen bir değerden ölçek uydurur.</span>
    </Card>
  )
}

function FiyatGrafigi({ s, onOpen }: { s: Seri; onOpen?: TedarikciAc }) {
  const be = birimEtiketi(s)
  const tedSira = s.tedarikciler.map((t) => t.id ?? -1)
  const renk = seriesTable(tedSira)
  const tone = (id: number | null): SeriesTone => renk.get(id ?? -1) ?? 'diger'
  const temiz = s.alimlar.filter((a) => a.sinif === 'temiz')
  const disari = s.alimlar.filter((a) => a.sinif !== 'temiz')
  const points: TimePoint[] = temiz.map((a) => ({
    key: String(a.kalemId),
    t: a.tarih,
    y: a.fiyat,
    tone: tone(a.tedarikciId),
    title: `${fmtDate(a.tarih)} · ${fiyat(a.fiyat)} ${be} · ${a.tedarikci ?? 'tedarikçi yok'}${a.miktar !== null ? ` · miktar ${fmtDec(a.miktar, 2)}` : ''}`,
  }))
  const steps: TimeStep[] = s.aylik.map((m) => ({
    key: m.ay,
    from: ayBasi(m.ay),
    to: sonrakiAy(m.ay),
    y: m.fiyat,
    title: m.fiyat === null ? `${m.ay}: ölçeğe uygun alım yok` : `${m.ay} miktar ağırlıklı ortalama ${fiyat(m.fiyat)} ${be} · ${fmtInt(m.alim)} alım`,
  }))
  const markers: TimeMarker[] =
    s.teklif.durum === 'var' ? s.teklif.noktalar.map((p) => ({ key: `t${p.kalemId}`, t: p.tarih, y: p.fiyat, title: `${fmtDate(p.tarih)} alımının en ucuz teklifi ${fiyat(p.fiyat)} ${be}${p.kurNotu ? ` · TL karşılığıyla çevrildi: ${p.kurNotu}` : ''}` })) : []
  const outside: TimeOutside[] = disari.map((a) => ({
    key: `o${a.kalemId}`,
    t: a.tarih,
    text: `${fiyat(a.fiyat)} · ${gunAy(a.tarih)} · ${a.sinif === 'supheli' ? '10× şüpheli' : '10× belirsiz'}`,
    title: `${fmtDate(a.tarih)} · ${fiyat(a.fiyat)} ${be} — ölçeğe girmez`,
  }))
  const bos = s.aylik.filter((m) => m.fiyat === null)
  const sonTeklif = s.teklif.noktalar[s.teklif.noktalar.length - 1]
  return (
    <Card title={<>Fiyat geçmişi · {be}<SeriTesisleri s={s} /></>} right={<span className="dui-card__sub">{KARSILASTIRMA}</span>}>
      <SeriesLegend
        label="Tedarikçiler"
        items={s.tedarikciler.slice(0, 8).map((t) => ({
          key: String(t.id ?? 'yok'),
          label: t.ad ?? 'tedarikçi yok',
          tone: tone(t.id),
          ...(t.id !== null && t.id > 0 && onOpen ? { onSelect: () => onOpen({ kind: 'tedarikci', id: t.id as number }), selectTitle: 'Tedarikçi çekmecesini aç' } : {}),
        }))}
      />
      <ul className="dui-serilegend" aria-label="Katmanlar">
        <li>
          <span className="dui-legend-line" aria-hidden="true" /> aylık ağırlıklı ortalama
        </li>
        <li data-testid="teklif-katmani">
          {s.teklif.durum === 'var' ? (
            <>
              <span className="dui-legend-diamond" aria-hidden="true" /> en ucuz teklif
            </>
          ) : (
            <>
              en ucuz teklif <span className="dui-badge dui-badge--hatch">{s.teklif.durum === 'kapsam_disi' ? 'kapsam dışı' : s.teklif.durum === 'dokum_yok' ? 'teklif dökümü yok' : 'teklif yok'}</span>
            </>
          )}
        </li>
        {disari.length > 0 && (
          <li>
            <span className="dui-legend-out" aria-hidden="true" /> şüpheli · ölçek dışı
          </li>
        )}
      </ul>
      <TimeScatter
        points={points}
        steps={steps}
        markers={markers}
        outside={outside}
        formatY={(v) => fiyat(v) ?? ''}
        label={`${be} fiyat geçmişi: ${fmtInt(temiz.length)} alım`}
        gapLabel={bos.length ? 'ölçeğe uygun alım yok' : undefined}
      />
      <span className="dui-card__sub">
        Nokta = bir alım satırı. Çizgi = ayın miktar ağırlıklı ortalaması; alım olmayan ayda çizgi kesilir, sıfıra inmez.
        {s.teklif.durum === 'kapsam_disi' && ` Teklif katmanı: ${s.teklif.neden ?? 'veri yetkiniz teklif kayıtlarını kapsamıyor'}.`}
        {s.teklif.durum === 'dokum_yok' && ' Firmanın teklif dökümü yüklenmedi: teklif katmanı çizilmez (teklifsiz sayılmaz).'}
        {s.teklif.durum === 'teklif_yok' && ' Teklif katmanı çizilmez; lejant “teklif yok” der, boş çizgi göstermez.'}
      </span>
      {sonTeklif && sonTeklif.pct !== null && (
        <span className="dui-card__sub" data-testid="teklif-cumle">
          {fmtDate(sonTeklif.tarih)} alımı{' '}
          {sonTeklif.pct > 0 ? (
            <>
              o alımın rakip en ucuz teklifinden <strong className="dui-num">{fmtPct(sonTeklif.pct, { signed: true })}</strong> yüksek ({fiyat(sonTeklif.alimFiyati)} / {fiyat(sonTeklif.rakipFiyat ?? sonTeklif.fiyat)}
              {sonTeklif.rakipHam !== null && sonTeklif.rakipHamPb && (
                <span className="dui-gtable__ek" title={sonTeklif.rakipKurNotu ?? undefined}> · teklif {fmtAnlamli(sonTeklif.rakipHam)} {sonTeklif.rakipHamPb}</span>
              )}
              ).
            </>
          ) : (
            'rakip en ucuz tekliften pahalı değil.'
          )}
        </span>
      )}
      {disari.length > 0 && (
        <NoticeCard kind="kismi" title={`${fmtInt(disari.length)} alım ölçek dışı`}>
          {disari.slice(0, 3).map((a) => (
            <span key={a.kalemId} className="dui-block">
              <strong className="dui-num">
                {gunAy(a.tarih)} · {fiyat(a.fiyat)} {be}
              </strong>{' '}
              {a.sinif === 'supheli'
                ? `diğer alımların medyanının ${a.medyanaOran !== null ? `${fmtDec(a.medyanaOran, 1)} katı` : '10 katından fazla'}.`
                : 'az örnek: hangi değerin yanlış olduğu bilinemez (10× belirsiz).'}{' '}
            </span>
          ))}
          Ortalamaya, ölçeğe ve değişim zincirine girmez. Büyük olasılıkla birim ya da kayıt hatası.
        </NoticeCard>
      )}
    </Card>
  )
}

const NOT: Record<string, string> = {
  supheli: 'şüpheli',
  farkli_para_birimi: 'farklı pb',
  farkli_birim: 'farklı birim',
}

function DegisimGrafigi({ s, notr, coklu }: { s: Seri; notr: number; coklu: boolean }) {
  const zincir = s.degisim.filter((d) => d.durum !== 'ilk_alim')
  if (s.gunler.length < 2 || zincir.length === 0)
    return (
      <Card title={<>Alımdan alıma değişim</>}>
        <span hidden data-testid="degisim-yok" />
        <p>
          Değişim için en az 2 alım gerekir. Bu seride {fmtInt(s.gunler.length)} alım günü var.
        </p>
        <span className="dui-badge dui-badge--hatch">veri yok</span>
      </Card>
    )
  const bars: DeltaBar[] = zincir.map((d) => ({
    key: d.tarih,
    label: gunAy(d.tarih),
    sub: d.ayniGun > 1 ? `aynı gün ${d.ayniGun}` : d.pct !== null && Math.abs(d.pct) > 10 ? 'ölçek kesik' : undefined,
    value: d.pct,
    tone: d.ton ?? 'notr',
    valueText: d.pct !== null ? (fmtPct(d.pct, { signed: true }) ?? undefined) : undefined,
    note: d.pct === null ? (NOT[d.durum] ?? 'yok') : undefined,
    title: d.pct !== null ? `${fmtDate(d.tarih)}: ${fiyat(d.fiyat)} · önceki ${fiyat(d.oncekiFiyat)} (${fmtDate(d.oncekiTarih)})` : (d.neden ?? undefined),
  }))
  const cokGun = s.degisim.find((d) => d.ayniGun > 1)
  const cokKalem = cokGun ? s.alimlar.filter((a) => s.gunler.find((g) => g.tarih === cokGun.tarih)?.kalemler.includes(a.kalemId)) : []
  const disari = s.alimlar.filter((a) => a.sinif !== 'temiz')
  const gizli = zincir.filter((d) => d.pct === null)
  const notrMetin = fmtDec(notr, 1)
  return (
    <Card title={<>Alımdan alıma değişim{coklu ? ` · ${birimEtiketi(s)}` : ''}</>} right={<span className="dui-card__sub">{KARSILASTIRMA}</span>}>
      <DeltaBars bars={bars} neutral={notr} neutralLabel={`±%${fmtDec(notr, 0)} nötr (sınır dahil)`} formatTick={(v) => (v > 0 ? `+${v}` : v < 0 ? `−${Math.abs(v)}` : '0')} label="Önceki alıma göre yüzde değişim" />
      <span className="dui-card__sub">
        Her çubuk bir önceki alım gününe göre. Artış kötü, düşüş iyi; ±%{fmtDec(notr, 0)} içi nötr, %{notrMetin} tam sınırda nötr sayılır.
      </span>
      {cokGun && cokKalem.length > 1 && (
        <span className="dui-card__sub" data-testid="ayni-gun-notu">
          <strong>
            {gunAy(cokGun.tarih)} aynı gün {fmtInt(cokGun.ayniGun)} alım
          </strong>
          : {cokKalem.map((a) => `${a.miktar !== null ? fmtDec(a.miktar, 2) : 'miktar yok'} × ${fiyat(a.fiyat)}`).join(' ve ')} → miktar ağırlıklı {fiyat(cokGun.fiyat)}.
        </span>
      )}
      {(disari.length > 0 || gizli.length > 0) && (
        <span className="dui-card__sub">
          {disari.length > 0 && `Şüpheli ${disari.map((a) => gunAy(a.tarih)).join(', ')} zincirde yok; sonraki alım bir önceki temiz alıma kıyaslanır.`}
          {gizli.length > 0 && ` ${fmtInt(gizli.length)} değişim gösterilmedi (önceki temiz alım yok, 10× şüphe ya da farklı para birimi/birim) — nedeni çubuğun yerinde yazılı.`}
        </span>
      )}
    </Card>
  )
}
