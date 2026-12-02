import { useState } from 'react'
import { useNavigate } from 'react-router'
import { apiGet } from '../api/client'
import { useApiGet } from '../api/query'
import { errorCode, errorText } from '../components/ErrorBox'
import {
  Button,
  EmptyState,
  EntityLink,
  ErrorState,
  HBar,
  MetricStrip,
  NoData,
  SectionHead,
  SekmeDizini,
  Skeleton,
  fmtAmount,
  fmtDec,
  fmtInt,
  fmtPct,
  type Column,
  type SekmeDiziniOgesi,
  type StripItem,
} from '../ui'
import { cekmeceListeAdresi, filtreliListeAdresi, useCekmeceKapsami } from './cekmeceYoneticisi'
import { FiltreliTotalList, type TotalListFiltresi } from '../ui/TotalList'
import { FiltreliDataTable } from '../pages/satinalma/tabloFiltreBag'
import type { DrawerRef } from './drawerState'
import { useFirma } from './FirmaCekmece'
import { Egilim, FirmaKilidi, parseFirmaProfil, type FirmaProfil, type KategoriSatiri } from './FirmaProfil'
import { FIRMA_VURGU, IcgoruBolumu, IcgoruUstSinir, OzetVurgulari, fmtTry, useOzetVurgulari, type IcgoruAction } from './Icgoru'
import { useSayfaliCekmeceListesi } from './TedarikciCekmece'
import { arr, num, obj, str } from '../pages/satinalma/kapsam'

/**
 * Tur 36-C — Firma çekmecesi, Mesaj 25 r2 (m25-firma-r): Özet (yoğunlaşma: ilk 5 HBar + HHI (i)) · Eğilim (aylık harcama)
 * · Tedarikçiler (TAM liste, sayfalı — ilk 3 değil) · Kategoriler (karışım + liste; satır → kategori AĞACI süzgeçli
 * sipariş listesi). Profil tüm dönem (sunucu firma süzgeci); tedarikçi listesi çekmecenin yıl kapsamıyla.
 */
type OnOpen = (r: DrawerRef) => void
type Dizin = (sayilar: Partial<Record<string, number | null>>) => SekmeDiziniOgesi[]
interface TedSatiri {
  id: number
  ad: string
  harcama: number | null
  pay: number | null
}

const SAYFA = 20
const ILK = 5

export function useFirmaProfil(id: number, enabled = true) {
  const q = useApiGet('/api/icgoru/firma/{company_id}/profil', { path: { company_id: id } }, { enabled })
  return { q, p: q.data ? parseFirmaProfil(q.data) : null }
}

export function firmaSayilari(p: FirmaProfil | null): Partial<Record<string, number | null>> {
  if (!p) return {}
  return { tedarikciler: p.yogunlasma?.tedarikci ?? null, kategoriler: p.kategoriler ? p.kategoriler.satirlar.length : null }
}

/** Firmanın tedarikçileri: liste ucu firma süzgeciyle (pay = firmanın kur çevrimli harcamasına göre), harcamaya göre azalan. */
function useFirmaTedarikcileri(id: number) {
  const ck = useCekmeceKapsami()
  return useSayfaliCekmeceListesi<TedSatiri>(
    ['firma-tedarikciler', id, ck?.yil ?? null],
    async (limit, offset, signal) => {
      const query = { company_id: id, page: Math.floor(offset / limit) + 1, page_size: limit, sort_by: 'total_spend', sort_dir: 'desc', ...(ck?.yil != null ? { year: ck.yil } : {}) }
      const o = obj(await apiGet('/api/suppliers/', { query }, signal))
      const rows = arr(o?.data).flatMap((r) => {
        const sid = num(r.id)
        return sid !== null && sid > 0 ? [{ id: sid, ad: str(r.name) ?? `Tedarikçi #${sid}`, harcama: num(r.total_spend), pay: num(r.share) }] : []
      })
      return { rows, total: num(o?.total) }
    },
    SAYFA,
    SAYFA,
  )
}

/** Profil hesaplanamadı (sunucu `durum: veri_yok` + neden; Ş1 metni sunucudan) — "0" yazılmaz. */
function ProfilVeriYok({ p }: { p: FirmaProfil }) {
  return (
    <EmptyState kind="veri-yok" title="Kategori, yoğunlaşma ve eğilim hesaplanamaz">
      {p.neden}
    </EmptyState>
  )
}

const hhiNotu = (p: FirmaProfil['yogunlasma']) =>
  p ? `HHI = tedarikçi paylarının karelerinin toplamı (0–10.000). Eşik ${fmtInt(p.esik) ?? '—'} (Ayarlar). ${p.kural ?? ''}`.trim() : 'HHI hesaplanamadı'

// ═══ Özet — "Harcama kimde toplanıyor?" ═══════════════════════════════════════════════════════════════════════

export function FirmaOzetR2({ id, onOpen, onTab, dizin }: { id: number; onOpen: OnOpen; onTab: (t: string) => void; dizin: Dizin }) {
  const navigate = useNavigate()
  const ck = useCekmeceKapsami()
  const { q, firma, loaded } = useFirma(id)
  const { q: pq, p } = useFirmaProfil(id)
  const l = useFirmaTedarikcileri(id)
  const vz = useOzetVurgulari('firma', id, FIRMA_VURGU)
  if (q.isPending) return <Skeleton layout="kart" label="Firma yükleniyor" />
  if (q.isError)
    return (
      <ErrorState title="Firma alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    )
  if (loaded && !firma)
    return (
      <EmptyState kind="veri-yok" title="Firma bulunamadı ya da görme yetkiniz yok">
        Bu firmanın verisi hesabınıza açık değil ya da kayıt artık yok.
      </EmptyState>
    )
  if (!firma) return null
  if ((firma.orders ?? 0) <= 0)
    return (
      <EmptyState kind="veri-yok" title="Firma verisi hiç gelmedi">
        Bu firma içe aktarılan dökümlerde sipariş satırı taşımıyor. Bu “sıfır harcama” değildir; %0 yazılmaz.
      </EmptyState>
    )
  const y = p?.yogunlasma ?? null
  const ilk = l.rows.slice(0, ILK)
  const ilkPay = ilk.every((t) => t.pay !== null) ? ilk.reduce((a, t) => a + (t.pay ?? 0), 0) : null
  const kalan = l.total === null ? null : Math.max(0, l.total - ilk.length)
  const maxPay = Math.max(1, ...ilk.map((t) => t.pay ?? 0))
  const items: StripItem[] = [
    { key: 'harcama', label: 'Harcama', value: firma.spend === null ? null : fmtTry(firma.spend), unit: 'TL', spark: p?.egilim?.aylar.map((m) => m.harcama), info: 'Tüm dönem · TL kur çevrimli.' },
    { key: 'tedarikci', label: 'Tedarikçi', value: fmtInt(y?.tedarikci ?? null) },
    { key: 'ilk3', label: 'İlk 3 payı', value: fmtPct(y?.ilk3Pay ?? null) },
    { key: 'hhi', label: 'Yoğunlaşma', value: y?.hhi == null ? null : fmtInt(y.hhi), sub: y?.yogun == null ? undefined : y.yogun ? 'HHI · yoğun' : 'HHI · eşik altı', mark: y?.yogun ? 'dikkat' : undefined, info: hhiNotu(y) },
    { key: 'siparis', label: 'Sipariş', value: fmtInt(firma.orders) },
    { key: 'kategori', label: 'Kategori', value: p?.kategoriler ? fmtInt(p.kategoriler.satirlar.length) : null, info: 'Açan sütun: ürün kategorisi (kök grup).' },
  ]
  return (
    <>
      <MetricStrip items={items} label="Firma üst şerit" />
      <OzetVurgulari {...vz} />
      <section data-testid="yogunlasma">
        <SectionHead title="Yoğunlaşma" count={`ilk ${ILK} tedarikçi`} info={hhiNotu(y)} infoLabel="HHI: açıklama" />
        {l.q.isPending ? (
          <Skeleton layout="satirlar" satir={3} label="Yoğunlaşma yükleniyor" />
        ) : l.q.isError ? (
          <ErrorState title="Tedarikçiler alınamadı" message={errorText(l.q.error)} code={errorCode(l.q.error)} />
        ) : ilk.length === 0 ? (
          <NoData>tedarikçi yok</NoData>
        ) : (
          <div className="dui-stack">
            {ilk.map((t) => (
              <HBar
                key={t.id}
                label={
                  <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: t.id })} title="Tedarikçi çekmecesini aç">
                    {t.ad}
                  </EntityLink>
                }
                value={t.pay}
                max={maxPay}
                valueText={fmtPct(t.pay) ?? 'veri yok'}
              />
            ))}
            {kalan !== null && kalan > 0 && (
              <HBar label={`${fmtInt(kalan)} tedarikçi daha`} value={ilkPay === null ? null : Math.max(0, 100 - ilkPay)} max={100} valueText={ilkPay === null ? 'veri yok' : fmtPct(Math.max(0, 100 - ilkPay))} tone="notr" />
            )}
          </div>
        )}
        {pq.isError && <ErrorState title="Firma profili alınamadı" message={errorText(pq.error)} code={errorCode(pq.error)} />}
        {p?.durum === 'veri_yok' && <ProfilVeriYok p={p} />}
      </section>
      <SekmeDizini items={dizin(firmaSayilari(p))} onOpen={onTab} />
      <span>
        <Button icon="layers" onClick={() => navigate({ pathname: '/siparisler', search: cekmeceListeAdresi(ck, { firma: firma.id }) })}>
          {firma.orders !== null ? `${fmtInt(firma.orders)} siparişi aç` : 'Siparişlerini aç'}
        </Button>
      </span>
    </>
  )
}

// ═══ Eğilim — "Harcama nasıl değişiyor?" (+ İçgörüler, tek yer) ═════════════════════════════════════════════════

export function FirmaEgilimSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const { q, p } = useFirmaProfil(id)
  const [acik, setAcik] = useState(false)
  const onAction = (a: IcgoruAction) => {
    if (a.ekran === 'teklifler') navigate({ pathname: '/teklifler' })
    else onOpen({ kind: a.ekran, id: a.id })
  }
  const e = p?.egilim ?? null
  return (
    <>
      <section>
        <SectionHead title="Aylık harcama" count={e?.donem ?? undefined} info="TL kur çevrimli; kursuz döviz kalem tutara girmez. Alımı olmayan ay veri yok (taralı)." />
        {q.isPending ? (
          <Skeleton layout="satirlar" satir={3} label="Eğilim yükleniyor" />
        ) : q.isError ? (
          <ErrorState title="Eğilim alınamadı" message={errorText(q.error)} code={errorCode(q.error)} />
        ) : p?.durum === 'veri_yok' ? (
          <ProfilVeriYok p={p} />
        ) : !e || e.aylar.length === 0 ? (
          <NoData>aylık harcama yok</NoData>
        ) : (
          <Egilim e={e} />
        )}
      </section>
      <section>
        <SectionHead
          title={
            <Button icon={acik ? 'chevron-down' : 'chevron-right'} onClick={() => setAcik((v) => !v)} aria-expanded={acik}>
              İçgörüler
            </Button>
          }
        />
        {acik && (
          <IcgoruUstSinir.Provider value={3}>
            <IcgoruBolumu tur="firma" id={id} onAction={onAction} />
          </IcgoruUstSinir.Provider>
        )}
      </section>
    </>
  )
}

// ═══ Tedarikçiler — "Kimlerden alıyoruz?" · TAM liste ══════════════════════════════════════════════════════════

export function FirmaTedarikcilerSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const ck = useCekmeceKapsami()
  const l = useFirmaTedarikcileri(id)
  if (l.q.isPending) return <Skeleton layout="tablo" label="Tedarikçiler yükleniyor" />
  if (l.q.isError)
    return (
      <ErrorState title="Tedarikçiler alınamadı" message={errorText(l.q.error)} code={errorCode(l.q.error)} onRetry={() => void l.q.refetch()} />
    )
  const sira = new Map(l.rows.map((t, i) => [t.id, i + 1]))
  const cols: Column<TedSatiri>[] = [
    { key: 'sira', header: '#', cell: (t) => fmtInt(sira.get(t.id) ?? null), width: '48px', mono: true, compact: 'sub' },
    { key: 'ad', header: 'Tedarikçi', cell: (t) => <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: t.id })} title={t.ad}>{t.ad}</EntityLink>, text: (t) => t.ad, width: 'minmax(160px, 2fr)', phoneSlot: 'title', compact: 'id' },
    { key: 'pay', header: 'Pay', tur: 'sayi', cell: (t) => fmtPct(t.pay) ?? <NoData />, compact: 'sub' },
    { key: 'harcama', header: 'Harcama · TL', tur: 'tutar', cell: (t) => fmtAmount(t.harcama) ?? <NoData />, phoneSlot: 'value', compact: 'value' },
  ]
  return (
    <FiltreliTotalList
      title="Tedarikçiler"
      label="Firmanın tedarikçileri"
      info="Harcamaya göre azalan; pay firmanın kur çevrimli harcamasına göre. Satır → tedarikçi çekmecesi."
      rows={l.rows}
      total={l.total}
      columns={cols}
      rowKey={(t) => String(t.id)}
      mode="sekme"
      tabLabel="Tedarikçiler, bu firmayla"
      onLoadMore={l.dahasi}
      loading={l.q.isFetchingNextPage}
      onOpen={(t) => onOpen({ kind: 'tedarikci', id: t.id })}
      openLabel="Tedarikçi çekmecesini aç"
      onShowAll={() => navigate({ pathname: '/tedarikciler', search: cekmeceListeAdresi(ck, { firma: id }) })}
      empty={<EmptyState kind="veri-yok" title="Tedarikçi kaydı yok" />}
      filtre={{
        sutunlar: { ...TED_FILTRE, sira: { tur: 'sayi', deger: (t) => sira.get(t.id) ?? null } },
        tumunuYukle: l.tumu,
        toplamSutunu: 'harcama',
        tumuEtiketi: 'Tedarikçiler’de',
        onTumu: (tf) => navigate({ pathname: '/tedarikciler', search: filtreliListeAdresi(ck, { firma: id }, tf) }),
      }}
    />
  )
}

/** Tablo filtresi (Mesaj 30 karar 11): tür + "Tümü" ile taşınırken Tedarikçiler sayfasındaki sütun anahtarı */
const TED_FILTRE: TotalListFiltresi<TedSatiri>['sutunlar'] = {
  ad: { tur: 'metin', deger: (t) => t.ad, liste: 'name' },
  pay: { tur: 'sayi', deger: (t) => t.pay },
  harcama: { tur: 'para', deger: (t) => t.harcama, liste: 'total_spend' },
}

// ═══ Kategoriler — "Neye harcıyoruz?" ═════════════════════════════════════════════════════════════════════════

/**
 * Kategori satırı → aynı süzgeçle sipariş listesi: firma + kategori AĞACI (kök grup ve tüm alt kategorileri).
 * Tur 37-C: tek yardımcıdan (`cekmeceListeAdresi`). Kategori karışımı FİRMA PROFİLİNDEN gelir ve profil TÜM DÖNEM
 * hesaplanır (kapsam çipi "Tüm dönem: profil" — cekmeceYoneticisi TUM_DONEM.firma.yil) → bağlantı, çubukla aynı kapsam
 * olsun diye çekmecenin yılını TAŞIMAZ (yoksa liste 2023, çubuk tüm dönem = pano yalan söyler). Sayfanın `f`'si hiç taşınmaz.
 */
export function kategoriListeAdresi(firmaId: number, kategoriId: number): string {
  return cekmeceListeAdresi(null, { firma: firmaId }, [`kategori_agaci:${kategoriId}`])
}

export function FirmaKategorilerSekmesi({ id }: { id: number }) {
  const navigate = useNavigate()
  const { q, p } = useFirmaProfil(id)
  if (q.isPending) return <Skeleton layout="tablo" label="Kategoriler yükleniyor" />
  if (q.isError)
    return (
      <ErrorState title="Kategoriler alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    )
  if (p?.durum === 'veri_yok') return <ProfilVeriYok p={p} />
  const k = p?.kategoriler ?? null
  if (!k)
    return (
      <EmptyState kind="veri-yok" title="Kategori karışımı hesaplanamadı">
        Açan sütun: ürün kategorisi. {p?.neden ?? ''}
      </EmptyState>
    )
  const ilk = k.satirlar.slice(0, ILK)
  const kalan = k.satirlar.slice(ILK)
  const kalanPay = kalan.length && kalan.every((r) => r.pay !== null) ? kalan.reduce((a, r) => a + (r.pay ?? 0), 0) : null
  const ac = (r: KategoriSatiri) => {
    if (r.id !== null) navigate({ pathname: '/siparisler', search: kategoriListeAdresi(id, r.id) })
  }
  const cols: Column<KategoriSatiri>[] = [
    {
      key: 'kod',
      header: 'Kategori',
      cell: (r) =>
        r.id !== null ? (
          <EntityLink onOpen={() => ac(r)} title="Bu kategorideki siparişler (alt kategoriler dahil)">
            {r.kod}
          </EntityLink>
        ) : (
          <span className="dui-truncate" title={r.kod}>{r.kod}</span>
        ), text: (r) => r.kod, width: 'minmax(140px, 2fr)', phoneSlot: 'title', compact: 'id' },
    { key: 'harcama', header: 'Harcama · TL', tur: 'tutar', cell: (r) => fmtAmount(r.harcama) ?? <NoData />, phoneSlot: 'value', compact: 'value' },
    { key: 'tedarikci', header: 'Tedarikçi', tur: 'sayi', cell: (r) => fmtInt(r.tedarikci) ?? <NoData />, compact: 'sub' },
    { key: 'hhi', header: 'HHI', tur: 'sayi', cell: (r) => (r.hhi === null ? <NoData /> : `${fmtDec(r.hhi, 0)}${r.yogun ? ' · yoğun' : ''}`), compact: 'status' },
  ]
  return (
    <>
      <section>
        <SectionHead title="Kategori karışımı" count={fmtInt(k.satirlar.length)} info="Kategori kök grubuna göre harcama payı (TL kur çevrimli). Kategorisiz ve kursuz kalem ayrı sayılır." />
        <div className="dui-stack">
          {ilk.map((r, i) => (
            <HBar
              key={r.id ?? i}
              label={
                r.id !== null ? (
                  <EntityLink onOpen={() => ac(r)} title="Bu kategorideki siparişler (alt kategoriler dahil)">
                    {r.kod}
                  </EntityLink>
                ) : (
                  <span>{r.kod}</span>
                )
              }
              value={r.pay}
              max={100}
              valueText={`${fmtPct(r.pay) ?? 'veri yok'} · ${fmtAmount(r.harcama) ?? '—'}`}
            />
          ))}
          {kalan.length > 0 && <HBar label={`${fmtInt(kalan.length)} kategori daha`} value={kalanPay} max={100} valueText={fmtPct(kalanPay) ?? 'veri yok'} tone="notr" />}
          {k.kategorisizKalem > 0 && <p className="dui-sentence__rule">{`${fmtInt(k.kategorisizKalem)} kalem kategorisiz${k.kategorisiz !== null ? ` · ${fmtTry(k.kategorisiz)} TL` : ''} — karışıma girmedi.`}</p>}
          {(k.tedarikcisiz !== null || k.kurYok > 0) && (
            <p className="dui-sentence__rule">
              {[k.tedarikcisiz !== null ? `tedarikçisi boş ${fmtTry(k.tedarikcisiz)} TL kategori çubuklarına girmedi` : null, k.kurYok ? `kur yok ${fmtInt(k.kurYok)} kalem hariç` : null].filter(Boolean).join(' · ')}.
            </p>
          )}
        </div>
        <FirmaKilidi need={k.adKilidi?.sutun ?? 'Kategori adları'}>{`Kategoriler yalnız kodla gösterilir${k.adKilidi?.ozet ? ` · açar: ${k.adKilidi.ozet}` : ''}`}</FirmaKilidi>
      </section>
      <section>
        <SectionHead title="Kategoriler" count={`${fmtInt(k.satirlar.length)} / ${fmtInt(k.satirlar.length)}`} info="Satır → bu firma ve kategori (alt kategoriler dahil) süzgeçli sipariş listesi." />
        <FiltreliDataTable
          tablo="firma-kategoriler"
          turler={{ kod: 'metin', harcama: 'para', tedarikci: 'sayi', hhi: 'sayi' }}
          degerler={{ kod: (r) => r.kod, harcama: (r) => r.harcama, tedarikci: (r) => r.tedarikci, hhi: (r) => r.hhi }}
          toplamMetni={(rs) => {
            const t = rs.filter((r) => r.harcama !== null)
            return t.length ? `${fmtAmount(t.reduce((n, r) => n + (r.harcama ?? 0), 0))} TL` : null
          }}
          rows={k.satirlar}
          columns={cols}
          rowKey={(r) => String(r.id ?? r.kod)}
          label="Kategoriler"
          fit
          openLabel="Sipariş listesini aç"
          onOpen={ac}
        />
      </section>
    </>
  )
}
