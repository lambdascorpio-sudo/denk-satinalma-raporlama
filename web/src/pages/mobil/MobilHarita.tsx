import { useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { useApiGetWithBasis } from '../../api/query'
import { buildUrl } from '../../api/client'
import { useDisaAktar } from '../../components/indirme'
import { useExcelEylemi } from '../../components/IndirmeBildirimi'
import { errorCode, errorText } from '../../components/ErrorBox'
import { useFilters } from '../../shell/filters'
import { ActionBar, EmptyState, ErrorState, PageFrame, PhonePage, Segmented, Skeleton, TouchRow, fmtOne, fmtPct } from '../../ui'
import { BUCKET, hasCategoryData, parseFlowBasis, parseFlows, type FlowRow } from '../ozet/veri'
import { FirmaYetkisiz, firmaYetkisizMi } from './FirmaYetkisi'

/** Harita telefonda küçültülmez, yeniden yazılır (mobil-harita): sıralı şerit listesi + dokunarak seviye inme. */
export type Duzey = 'fk' | 'kt' | 'ft'
const ILK = 7

export interface Serit {
  anahtar: string
  sol: string
  sag: string
  deger: number
  kategorisiz: boolean
}

const kat = (c: string) => (c === BUCKET ? 'Diğer / kategorisiz' : c)
const ted = (s: string | null) => (s === null ? 'Adı olmayan tedarikçi' : s === BUCKET ? 'Diğer tedarikçiler' : s)

/** Şerit toplama: aynı (sol, sağ) çifti tek şerit; büyükten küçüğe. Kategorisiz ayrı işaretlenir. */
export function seritler(rows: FlowRow[], duzey: Duzey, suz?: { firma?: string; kategori?: string }): Serit[] {
  const m = new Map<string, Serit>()
  for (const r of rows) {
    if (suz?.firma !== undefined && r.company !== suz.firma) continue
    if (suz?.kategori !== undefined && r.category !== suz.kategori) continue
    const sol = duzey === 'kt' ? r.category : r.company
    const sag = duzey === 'fk' ? r.category : (r.supplier ?? '∅')
    const k = `${sol}\u0001${sag}`
    const cur = m.get(k)
    if (cur) cur.deger += r.value
    else m.set(k, { anahtar: k, sol, sag, deger: r.value, kategorisiz: duzey !== 'ft' && r.category === BUCKET })
  }
  return [...m.values()].sort((a, b) => b.deger - a.deger)
}

export function MobilHarita() {
  const { apiQuery, firma } = useFilters()
  const [sp, setSp] = useSearchParams()
  const q = useApiGetWithBasis('/api/analytics/sankey', { query: apiQuery })
  // Tur 60-A: telefonda da Harcama panosu Excel'i (masaüstü ile aynı dosya, varsayılan ABC eşiği; "Eylemler" alt sayfası)
  const da = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: buildUrl('/api/export/harcama.xlsx', null, apiQuery) })
  const excel = useExcelEylemi(da, { sayi: 'Tüm tablolar tek dosyada', testId: 'mobil-harcama-excel' })
  const rowsAll = q.data ? parseFlows(q.data.data) : null
  // Kategori verisi yoksa orta sütun GİZLİ (masaüstü haritasının yedek kuralı): firma → tedarikçi
  const katVar = rowsAll ? hasCategoryData(rowsAll, q.data ? parseFlowBasis(q.data.basis) : null) : true
  const duzey: Duzey = !katVar ? 'ft' : sp.get('duzey') === 'kt' ? 'kt' : 'fk'
  // Seviye seçimi (firma/kategori ADI) ekran içi durumdur, URL'ye yazılmaz: paylaşılan bağlantı ad taşımaz (KAPI B4).
  const [secim, setSecim] = useState<string | null>(null)
  const set = (k: 'duzey' | 'secim', v: string | null) => {
    if (k === 'secim') {
      setSecim(v)
      return
    }
    setSecim(null)
    setSp((prev) => {
      const n = new URLSearchParams(prev)
      if (v === null) n.delete(k)
      else n.set(k, v)
      return n
    })
  }

  if (q.isError && firmaYetkisizMi(q.error, firma !== null)) return <FirmaYetkisiz hata={q.error} />
  const rows = rowsAll
  const toplam = rows ? rows.reduce((a, r) => a + r.value, 0) : 0
  const pay = (v: number) => (toplam > 0 ? fmtPct((v / toplam) * 100) : null)
  const mn = (v: number) => fmtOne(v / 1e6) ?? '—'

  const govde = (liste: Serit[], onTap: ((s: Serit) => void) | null, sagAdi: (s: Serit) => string, solGoster: boolean) => {
    const enBuyuk = liste[0]?.deger ?? 1
    const ilk = liste.filter((s) => !s.kategorisiz).slice(0, ILK)
    const kalan = liste.filter((s) => !s.kategorisiz && !ilk.includes(s))
    const kategorisiz = liste.filter((s) => s.kategorisiz)
    const kalanT = kalan.reduce((a, s) => a + s.deger, 0)
    const katT = kategorisiz.reduce((a, s) => a + s.deger, 0)
    const satir = (key: string, ad: ReactNode, deger: number, tap: (() => void) | null, hatch = false) => {
      const ic = (
        <span className="dui-flowlist__row">
          <span className="dui-flowlist__line">
            <span className="dui-flowlist__name">{ad}</span>
            <span className="dui-num">{mn(deger)}</span>
            <span className="dui-flowlist__pct">{pay(deger) ?? ''}</span>
          </span>
          <span
            className={`dui-flowlist__bar${hatch ? ' dui-flowlist__bar--hatch' : ''}`}
            ref={(el) => {
              // Uzunluk = harcama. CSSOM ile yazılır (CSP satır içi stil özniteliğine izin vermez).
              if (el) el.style.width = `${Math.max(2, Math.round((deger / enBuyuk) * 100))}%`
            }}
          />
        </span>
      )
      // Mesaj 40: dokunma satırı tek bileşen (TouchRow, ≥44 px); dokunulabilir satır seviye iner
      return <TouchRow key={key} primary={ic} onOpen={tap ?? undefined} />
    }
    return (
      <div className="dui-touchlist" data-testid="akis-listesi">
        {ilk.map((s) =>
          satir(
            s.anahtar,
            solGoster ? (
              <>
                {duzey === 'kt' ? kat(s.sol) : s.sol} → <strong>{sagAdi(s)}</strong>
              </>
            ) : (
              <strong>{sagAdi(s)}</strong>
            ),
            s.deger,
            onTap ? () => onTap(s) : null,
          ),
        )}
        {kalan.length > 0 && satir('kalan', <>Kalan → <strong>{kalan.length} şerit</strong></>, kalanT, null)}
        {kategorisiz.length > 0 && satir('kategorisiz', <>Tüm seçim → <strong>Diğer / kategorisiz</strong></>, katT, null, true)}
      </div>
    )
  }

  const yukle = q.isPending ? (
    <Skeleton layout="tablo" label="Akış listesi yükleniyor" />
  ) : q.isError ? (
    <ErrorState title="Akış alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
  ) : rows && rows.length === 0 ? (
    <EmptyState kind="veri-yok" title="Bu seçimde akış yok">
      Tutarlı sipariş kalemi bulunamadı.
    </EmptyState>
  ) : null

  if (secim && rows) {
    const [tur, ...rest] = secim.split(':')
    const ad = rest.join(':')
    const liste = tur === 'f' ? seritler(rows, katVar ? 'fk' : 'ft', { firma: ad }) : seritler(rows, 'kt', { kategori: ad })
    const t = liste.reduce((a, s) => a + s.deger, 0)
    return (
      <PhonePage backLabel="Paranın yolu" onBack={() => set('secim', null)} labelledBy="harita-secim">
        <span className="dui-freshness">{tur === 'f' ? (katVar ? 'Firma → kategori' : 'Firma → tedarikçi') : 'Kategori → tedarikçi'}</span>
        <h1 id="harita-secim" className="dui-phonepage__title">
          {tur === 'f' ? ad : kat(ad)}
        </h1>
        <p className="dui-phonepage__sub dui-num">
          {mn(t)} Mn · {pay(t) ?? '—'}
        </p>
        {liste.length === 0 ? (
          <EmptyState kind="veri-yok" title="Bu seçimde akış yok">
            Seçilen düğümün bu süzgeçte şeridi kalmadı.
          </EmptyState>
        ) : (
          govde(liste, tur === 'f' && katVar ? (s) => set('secim', `k:${s.sag}`) : null, (s) => (tur === 'f' && katVar ? kat(s.sag) : ted(s.sag)), false)
        )}
      </PhonePage>
    )
  }

  return (
    <PageFrame
      density="pano"
      className="page dui-listpage dui-listpage--pano"
      baslik="Paranın yolu"
      amac={`en kalın ${ILK} şerit · kalınlık yerine uzunluk`}
      eylemler={<ActionBar eylemler={{ excel }} label="Harcama eylemleri" />}
    >
      {katVar ? (
      <Segmented
        label="Seviye"
        value={duzey}
        onChange={(v) => set('duzey', v)}
        options={[
          { value: 'fk', label: 'Firma → Kategori' },
          { value: 'kt', label: 'Kategori → Tedarikçi' },
        ]}
      />
      ) : (
        <EmptyState kind="veri-yok" title="Kategori verisi yok">
          Ürün kategorisi içeri aktarılmamış; şeritler firma → tedarikçi gösterilir. Kategori eşlenince seviye seçici açılır.
        </EmptyState>
      )}
      {yukle ??
        (rows &&
          govde(
            seritler(rows, duzey),
            (s) => set('secim', duzey === 'kt' ? `k:${s.sol}` : `f:${s.sol}`),
            (s) => (duzey === 'fk' ? kat(s.sag) : ted(s.sag)),
            true,
          ))}
      <p className="dui-freshness">Satıra dokunun: bir seviye iner. Tam harita tablet ve masaüstünde.</p>
    </PageFrame>
  )
}
