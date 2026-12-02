import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { apiGet } from '../api/client'
import { useApiGet } from '../api/query'
import { errorCode, errorText } from '../components/ErrorBox'
import { parseKpis } from '../pages/ozet/veri'
import { useUcAcik } from '../auth/yetki'
import {
  BarTrend,
  Button,
  Card,
  DataTable,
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
  fmtDate,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtSayi,
  type Column,
  type SekmeDiziniOgesi,
  type StripItem,
} from '../ui'
import { cekmeceListeAdresi, filtreliListeAdresi, kapsamli, kapsamParametresi, useCekmeceKapsami, type Kapsam } from './cekmeceYoneticisi'
import { FiltreliTotalList, type TotalListFiltresi } from '../ui/TotalList'
import type { DrawerRef } from './drawerState'
import { IcgoruBolumu, IcgoruUstSinir, OzetVurgulari, TEDARIKCI_VURGU, useOzetVurgulari, type IcgoruAction } from './Icgoru'
import { firmaTesisDegeri, TedarikciFiyatEndeksi, TedarikciZenginlik, ZenginlikBlok, useSayfaliCekmeceListesi, useScorecards } from './TedarikciCekmece'
import { arr, num, obj, str } from '../pages/satinalma/kapsam'
import { tesisKirilimKolonu, tesisKirilimiVar, tesisKolonu } from '../pages/satinalma/tabloFiltreBag'
import { useTesisKapisi } from '../shell/filters'
import { bakiyeNotu, grade, parseOrderRow, parseSupplierDetail, urunMiktarMetni, urunSatiri, type CariSatiri, type CariToplam, type OrderRow, type SupplierDetail } from '../pages/satinalma/veri'

/**
 * Tur 36-C — Tedarikçi çekmecesi, Mesaj 25 r2 (m25-tedarikci-r): Özet · Ürünler · Fiyat · Karne · Siparişler · Firmalar ve
 * yıllar. Her sekme tek soru + bir görsel (K8); liste en altta, kaydırma tablonun içinde, başlıkta GERÇEK toplam (K4);
 * aynı blok iki yerde durmaz (K5): İçgörüler yalnız Karne'de, cüzdan payı yalnız Ürünler › Ne alıyoruz'da.
 */
type OnOpen = (r: DrawerRef) => void
type Dizin = (sayilar: Partial<Record<string, number | null>>) => SekmeDiziniOgesi[]

const AY = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
const SAYFA = 20
const AY_PENCERE = 24

/** Tedarikçi çekmecesinin ana sorgusu (sekme çubuğu, başlık ve gövde AYNI anahtar). */
export function useTedarikci(id: number) {
  const q = useApiGet('/api/suppliers/{supplier_id}', kapsamli({ path: { supplier_id: id } }, useCekmeceKapsami()))
  return { q, s: q.data ? parseSupplierDetail(q.data) : null }
}

/** Sekme sayıları: ürün = sunucunun GERÇEK ürün toplamı; sipariş = firma kırılımı toplamı (liste ile aynı sayım). */
export function tedarikciSayilari(s: SupplierDetail | null): Partial<Record<string, number | null>> {
  if (!s) return {}
  const siparis = s.companies.reduce<number | null>((a, c) => (c.orders === null ? a : (a ?? 0) + c.orders), null)
  return { urunler: s.topProductsTotal ?? s.topProducts.length, siparisler: siparis }
}

/** "YYYY-MM" → n ay geri. */
function ayGeri(ay: string, n: number): string {
  const t = Number(ay.slice(0, 4)) * 12 + Number(ay.slice(5, 7)) - 1 - n
  return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, '0')}`
}

/**
 * 24 aylık seri, veri tarihinde (sunucu `reference_date`) biter — bugünde değil (döküm eskidikçe pencere boşalmasın).
 * Veri dönemi (KPI basis aralığı) İÇİNDE alımı olmayan ay = gerçek 0; dönem dışı ya da dönem bilinmiyorsa = veri yok (null).
 */
export function aylikSeri24(monthly: SupplierDetail['monthly'], bitis: string | null, donem: { min: string | null; max: string | null } | null) {
  const son = (bitis ?? monthly.map((m) => m.month).sort().at(-1) ?? null)?.slice(0, 7) ?? null
  if (!son) return []
  const by = new Map(monthly.map((m) => [m.month, m.total]))
  const lo = donem?.min?.slice(0, 7) ?? null
  const hi = donem?.max?.slice(0, 7) ?? null
  return Array.from({ length: AY_PENCERE }, (_, i) => {
    const ay = ayGeri(son, AY_PENCERE - 1 - i)
    const ic = lo !== null && hi !== null && ay >= lo && ay <= hi
    return { ay, value: by.has(ay) ? (by.get(ay) ?? null) : ic ? 0 : null }
  })
}

function Yukleniyor({ q, label, children }: { q: { isPending: boolean; isError: boolean; error: unknown; refetch: () => unknown }; label: string; children: () => ReactNode }) {
  if (q.isPending) return <Skeleton layout="kart" label={`${label} yükleniyor`} />
  if (q.isError)
    return (
      <ErrorState title={`${label} alınamadı`} message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    )
  return <>{children()}</>
}

/** Karne 5 boyutu: tüm dönem karne satırı varsa oradan; yoksa tedarikçinin kendi karnesi (3 boyut). */
function useKarne(id: number) {
  const { q: scQ, map } = useScorecards()
  const own = useApiGet('/api/suppliers/{supplier_id}/scorecard', kapsamli({ path: { supplier_id: id } }, useCekmeceKapsami()))
  const sc = map?.get(id) ?? null
  const ownScores = (own.data as { scores?: Record<string, unknown> | null } | undefined)?.scores ?? null
  const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
  const dims = sc
    ? { otif: sc.otif, invoice: sc.invoice, price: sc.price, speed: sc.speed, trend: sc.trend }
    : { otif: n(ownScores?.delivery), invoice: n(ownScores?.invoice), price: n(ownScores?.price_stability), speed: null, trend: null }
  return { sc, dims, pending: scQ.isPending && own.isPending }
}

// ═══ Özet — "Ne kadar alıyoruz, eğilim ne?" · üst şerit + aylık harcama (24 ay) + Sekmelerde ═══════════════════

export function TedarikciOzet({ id, onTab, dizin }: { id: number; onTab: (t: string) => void; dizin: Dizin }) {
  const { q, s } = useTedarikci(id)
  const ck = useCekmeceKapsami()
  const kpiAcik = useUcAcik('/api/analytics/kpis')
  const kq = useApiGet('/api/analytics/kpis', kapsamParametresi(ck), { enabled: kpiAcik })
  const zq = useApiGet('/api/suppliers/{supplier_id}/zenginlik', kapsamli({ path: { supplier_id: id } }, ck))
  const { sc, dims } = useKarne(id)
  // kritik durum (Dikkat) içgörü yanıtından — Özet'in karar satırı; İçgörülerin tamamı Karne'de (K5)
  const vz = useOzetVurgulari('tedarikci', id, TEDARIKCI_VURGU)
  return (
    <Yukleniyor q={q} label="Tedarikçi">
      {() => {
        if (!s) return <EmptyState kind="veri-yok" title="Tedarikçi kaydı okunamadı" />
        const basis = kpiAcik && kq.data ? parseKpis(kq.data).basis : null
        const seri = aylikSeri24(s.monthly, s.referenceDate ?? null, basis ? { min: basis.dateMin, max: basis.dateMax } : null)
        const cuzdan = obj(obj(zq.data)?.cuzdan_payi)
        const ilkGrup = cuzdan?.durum === 'hesaplandi' ? arr(cuzdan.satirlar)[0] : undefined
        const sonSiparis = s.companies.map((c) => c.lastOrder ?? null).filter((x): x is string => !!x).sort().at(-1) ?? null
        const g = grade(sc?.total ?? null)
        const items: StripItem[] = [
          { key: 'harcama', label: 'Harcama', value: fmtAmount(s.totalSpend), unit: 'TL', spark: seri.map((m) => m.value), info: 'Kapsamdaki tüm siparişler · TL kur çevrimli; kursuz döviz kalem tutara girmez (Karne › Veri eksikleri).' },
          {
            key: 'kategori',
            label: 'Kategorideki payı',
            value: ilkGrup ? fmtPct(num(ilkGrup.pay_pct)) : null,
            sub: ilkGrup ? str(ilkGrup.grup) : undefined,
            info: 'En çok harcanan kategori kök grubunda bu tedarikçinin payı (cüzdan payı; kur yok ve kategorisiz kalem hariç). Ayrıntı: Ürünler › Ne alıyoruz.',
          },
          { key: 'karne', label: 'Karne', value: sc?.total != null ? `${g ?? ''} ${sc.total}`.trim() : null, unit: sc?.total != null ? '/ 100' : undefined, sub: sc && sc.total === null ? 'kısmi' : undefined },
          { key: 'otif', label: 'Zamanında ve tam', value: dims.otif === null ? null : fmtPct(dims.otif), info: 'Teslim durumu bilinen kalemlerde tam teslim oranı (termine bakmaz).' },
          { key: 'urun', label: 'Ürün', value: fmtInt(s.topProductsTotal ?? s.topProducts.length) },
          { key: 'son', label: 'Son sipariş', value: fmtDate(sonSiparis) },
        ]
        return (
          <>
            <MetricStrip items={items} label="Tedarikçi üst şerit" />
            {/* Tur 45-B: kimlik alanları (içe aktarılan; boşsa veri yok) */}
            <dl className="dui-kv" data-testid="tedarikci-kimlik">
              <dt>Kod</dt>
              <dd className="dui-num">{s.code ?? <NoData />}</dd>
              <dt>VKN</dt>
              <dd className="dui-num">{s.vkn ?? <NoData />}</dd>
              <dt>Ülke</dt>
              <dd>{s.country ?? <NoData />}</dd>
            </dl>
            <OzetVurgulari {...vz} />
            <section>
              <SectionHead title="Aylık harcama" count={`${AY_PENCERE} ay · TL`} info="Veri tarihinden geriye 24 ay; veri dönemi dışındaki ay taralı (veri yok), dönem içinde alım olmayan ay 0." />
              {seri.length === 0 ? (
                <NoData>aylık harcama yok</NoData>
              ) : (
                <BarTrend
                  label={`Aylık harcama · ${AY_PENCERE} ay`}
                  bars={seri.map((m) => ({ key: m.ay, label: AY[Number(m.ay.slice(5, 7)) - 1] ?? m.ay, value: m.value, title: `${m.ay}: ${m.value === null ? 'veri yok' : fmtAmount(m.value)}` }))}
                  formatValue={(v) => fmtAmount(v) ?? ''}
                  height={120}
                />
              )}
            </section>
            <SekmeDizini items={dizin(tedarikciSayilari(s))} onOpen={onTab} />
          </>
        )
      }}
    </Yukleniyor>
  )
}

// ═══ Ürünler — "Bu tedarikçiden ne alıyoruz?" · Ne alıyoruz (kategori HBar) + tek Toplamlı liste ══════════════

type UrunSatiri = SupplierDetail['topProducts'][number]
// Kimlik hücresi Varlık bağlantısı (Mesaj 25): adı tıklamak çekmeceyi açar; satırın geri kalanı K7 dar kipte ayrıntıyı açar
const urunCols = (onOpen: OnOpen): Column<UrunSatiri>[] => [
  {
    key: 'urun',
    header: 'Ürün',
    cell: (p) =>
      p.id !== null ? (
        <EntityLink onOpen={() => onOpen({ kind: 'urun', id: p.id as number })} title={p.name ?? undefined}>
          {p.name ?? `Ürün #${p.id}`}
        </EntityLink>
      ) : (
        <span className="dui-truncate" title={p.name ?? undefined}>{p.name ?? '—'}</span>
      ), text: (p) => p.name ?? '', width: 'minmax(160px, 2fr)', phoneSlot: 'title', compact: 'id' },
  { key: 'kalem', header: 'Kalem', tur: 'sayi', cell: (p) => fmtInt(p.count) ?? <NoData />, phoneSlot: 'meta', compact: 'sub' },
  // Tur 41 B: miktar + birim (farklı birim toplanmaz → boş, nedeni ipucunda)
  { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (p) => urunMiktarMetni(p) ?? <span title={p.quantityReason ?? undefined}><NoData /></span>, compact: 'sub' },
  { key: 'tutar', header: 'Harcama · TL', tur: 'tutar', cell: (p) => fmtAmount(p.total) ?? <NoData />, phoneSlot: 'value', compact: 'value' },
]

/**
 * Tur 36 SON — "Ne alıyoruz" çubuğunun bağlantısı: çubuğun tutarıyla AYNI kapsam (çekmecenin açıldığı yıl/firma).
 * Sayfanın sonradan değişen yıl/firma/alan süzgeci (`f`) TAŞINMAZ. Tur 37-C: tek yardımcı `cekmeceListeAdresi`.
 */
function kategoriSiparisAdresi(ck: Kapsam | null, tedarikciId: number, grupId: number): string {
  return cekmeceListeAdresi(ck, { tedarikci: tedarikciId }, [`kategori_agaci:${grupId}`])
}

export function TedarikciUrunlerSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const ck = useCekmeceKapsami()
  const { s } = useTedarikci(id)
  const zq = useApiGet('/api/suppliers/{supplier_id}/zenginlik', kapsamli({ path: { supplier_id: id } }, ck))
  const params = kapsamli({ path: { supplier_id: id } }, ck)
  const l = useSayfaliCekmeceListesi<UrunSatiri>(
    ['tedarikci-urunler-r2', id, ck?.yil ?? null, ck?.firma ?? null],
    async (limit, offset, signal) => {
      const o = obj(await apiGet('/api/suppliers/{supplier_id}/urunler', { ...params, query: { ...(params as { query?: object }).query, limit, offset } }, signal))
      return { rows: arr(o?.data).map(urunSatiri), total: num(o?.total) }
    },
    SAYFA,
    SAYFA,
  )
  const cuzdan = obj(obj(zq.data)?.cuzdan_payi)
  const toplam = s?.totalSpend ?? null
  return (
    <>
      <section data-testid="ne-aliyoruz">
        <SectionHead
          title="Ne alıyoruz"
          count={cuzdan?.durum === 'hesaplandi' ? `${fmtInt(arr(cuzdan.satirlar).length)} kategori` : undefined}
          info="Tedarikçiden alınanın kategori kök gruplarına dağılımı (TL kur çevrimli). Not: o grupta bu tedarikçinin payı (cüzdan payı) ve gruptaki alternatif tedarikçi sayısı. Grup adı → aynı süzgeçle sipariş listesi (alt kategoriler dahil)."
        />
        {zq.isPending ? (
          <Skeleton layout="satirlar" satir={3} label="Kategori dağılımı yükleniyor" />
        ) : zq.isError ? (
          <ErrorState title="Kategori dağılımı alınamadı" message={errorText(zq.error)} code={errorCode(zq.error)} />
        ) : (
          <ZenginlikBlok title="Kategori dağılımı" b={cuzdan}>
            {(b) => {
              const satirlar = arr(b.satirlar)
              const max = Math.max(1, ...satirlar.map((r) => num(r.harcama_try) ?? 0))
              return (
                <div className="dui-stack">
                  {satirlar.map((r, i) => {
                    const gid = num(r.grup_id)
                    const ad = str(r.grup) ?? '—'
                    const h = num(r.harcama_try)
                    return (
                      <HBar
                        key={String(gid ?? i)}
                        label={
                          gid !== null ? (
                            <EntityLink onOpen={() => navigate({ pathname: '/siparisler', search: kategoriSiparisAdresi(ck, id, gid) })} title="Bu kategorideki siparişler (alt kategoriler dahil)">
                              {ad}
                            </EntityLink>
                          ) : (
                            <span title={ad}>{ad}</span>
                          )
                        }
                        value={h}
                        max={max}
                        valueText={`${fmtAmount(h) ?? '—'}${toplam && h !== null ? ` · ${fmtPct((h / toplam) * 100)}` : ''}`}
                        note={`kategorideki payı ${fmtPct(num(r.pay_pct)) ?? 'veri yok'} · alternatif ${fmtInt(num(r.alternatif_tedarikci)) ?? '—'} tedarikçi`}
                      />
                    )
                  })}
                  {(num(b.kategorisiz_kalem) ?? 0) > 0 && <p className="dui-sentence__rule">{fmtInt(num(b.kategorisiz_kalem))} kalem kategorisiz — dağılıma girmedi.</p>}
                </div>
              )
            }}
          </ZenginlikBlok>
        )}
      </section>
      {l.q.isPending ? (
        <Skeleton layout="tablo" label="Ürünler yükleniyor" />
      ) : l.q.isError ? (
        <ErrorState title="Ürünler alınamadı" message={errorText(l.q.error)} code={errorCode(l.q.error)} onRetry={() => void l.q.refetch()} />
      ) : (
        <FiltreliTotalList
          title="Ürünler"
          label="Tedarikçinin ürünleri"
          info="Harcamaya göre sıralı; TL kur çevrimli. Satır → ürün çekmecesi."
          rows={l.rows}
          total={l.total}
          columns={urunCols(onOpen)}
          rowKey={(p) => String(p.id ?? `bos-${p.name ?? ''}`)}
          mode="sekme"
          tabLabel="Ürünler"
          onLoadMore={l.dahasi}
          loading={l.q.isFetchingNextPage}
          onOpen={(p) => {
            if (p.id !== null) onOpen({ kind: 'urun', id: p.id })
          }}
          openLabel="Ürün çekmecesini aç"
          empty={<EmptyState kind="veri-yok" title="Bu tedarikçiden ürün kaydı yok" />}
          filtre={{ sutunlar: URUN_FILTRE, tumunuYukle: l.tumu, toplamSutunu: 'tutar' }}
        />
      )}
    </>
  )
}

// ═══ Fiyat — "Fiyatları piyasaya göre nasıl?" · fiyat endeksi + fiyat davranışı ══════════════════════════════

export function TedarikciFiyatSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  return (
    <>
      <TedarikciFiyatEndeksi id={id} />
      <section>
        <SectionHead title="Fiyat davranışı" info="Tekliflerde elenme farkı, tekliften siparişe fiyat ve kardeş firmalara verilen fiyat farkı — hesap sunucuda; hesaplanamayan blok sayı çizmez." />
        <TedarikciZenginlik id={id} onOpen={onOpen} cuzdanYok />
      </section>
    </>
  )
}

// ═══ Karne — "Teslimde güvenilir mi, veri eksik mi?" · 5 boyut HBar + Veri eksikleri + İçgörüler (tek yer) ══════

export function TedarikciKarneSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const { q, s } = useTedarikci(id)
  const { sc, dims, pending } = useKarne(id)
  const [icgoru, setIcgoru] = useState(false)
  const tone = (v: number | null) => (v === null ? 'notr' : v >= 80 ? 'iyi' : v >= 60 ? 'notr' : 'uyari')
  const onAction = (a: IcgoruAction) => {
    if (a.ekran === 'teklifler') navigate({ pathname: '/teklifler' })
    else if (!(a.ekran === 'tedarikci' && a.id === id)) onOpen({ kind: a.ekran, id: a.id })
  }
  return (
    <>
      <Card title="Karne · 5 boyut" sub="kesikli çizgiler 60 ve 80 · tüm dönem" gap="tight">
        {pending ? (
          <Skeleton layout="satirlar" satir={3} label="Karne yükleniyor" />
        ) : (
          <div className="dui-stack" data-testid="karne-boyutlar">
            <HBar label="Teslimat" value={dims.otif} max={100} marks={[60, 80]} valueText={fmtInt(dims.otif)} tone={tone(dims.otif)} note={sc?.reasons.otif_pct ?? 'OTIF: teslim durumu bilinen kalemlerde tam teslim oranı'} />
            <HBar label="Faturalama" value={dims.invoice} max={100} marks={[60, 80]} valueText={fmtInt(dims.invoice)} tone={tone(dims.invoice)} note={sc?.reasons.invoice_pct} />
            <HBar label="Fiyat istikrarı" value={dims.price} max={100} marks={[60, 80]} valueText={fmtInt(dims.price)} tone={tone(dims.price)} note={sc?.reasons.price_stability ?? 'aynı ürün + para birimi + ölçü biriminde fiyat değişimi'} />
            <HBar label="Teslim hızı" value={dims.speed} max={100} marks={[60, 80]} valueText={fmtInt(dims.speed)} tone={tone(dims.speed)} note={sc?.avgLeadDays != null ? `ort. ${fmtOne(sc.avgLeadDays)} gün` : (sc?.reasons.speed_score ?? 'teslim süresi yok')} />
            <HBar label="Aktivite trendi" value={dims.trend} max={100} marks={[60, 80]} valueText={fmtInt(dims.trend)} tone={tone(dims.trend)} note={sc?.reasons.trend_score ?? 'son 6 ay OTIF, önceki döneme göre'} />
          </div>
        )}
      </Card>
      <Yukleniyor q={q} label="Veri eksikleri">
        {() => (s ? <VeriEksikleri s={s} /> : <EmptyState kind="veri-yok" title="Tedarikçi kaydı okunamadı" />)}
      </Yukleniyor>
      <section>
        <SectionHead
          title={
            <Button icon={icgoru ? 'chevron-down' : 'chevron-right'} onClick={() => setIcgoru((v) => !v)} aria-expanded={icgoru}>
              İçgörüler
            </Button>
          }
        />
        {icgoru && (
          <IcgoruUstSinir.Provider value={3}>
            <IcgoruBolumu tur="tedarikci" id={id} onAction={onAction} />
          </IcgoruUstSinir.Provider>
        )}
      </section>
    </>
  )
}

/** Veri eksikleri: hesaba GİRMEYEN kalemler sayılır (pano yalan söylemez) — sayı bilinmiyorsa "veri yok", 0 değil. */
function VeriEksikleri({ s }: { s: SupplierDetail }) {
  const teslimBos = s.companies.some((c) => c.missingDelivery != null) ? s.companies.reduce((a, c) => a + (c.missingDelivery ?? 0), 0) : null
  const tt = s.tutarsizTarih
  const tutarsiz = tt && (tt.stok !== null || tt.fatura !== null) ? (tt.stok ?? 0) + (tt.fatura ?? 0) : null
  const satirlar: { key: string; ad: string; deger: number | null; not: string }[] = [
    { key: 'kur', ad: 'Kursuz döviz kalem', deger: s.missingRateItems ?? null, not: 'kuru bulunamayan döviz kalemi TL toplamına girmez' },
    { key: 'teslim', ad: 'Teslim durumu boş', deger: teslimBos, not: 'tam teslim (OTIF) paydasına girmez' },
    { key: 'tarih', ad: 'Tutarsız tarih', deger: tutarsiz, not: 'onaydan önce stok/fatura tarihi — teslim/fatura süresine girmez (son 100 kalem)' },
  ]
  return (
    <section data-testid="veri-eksikleri">
      <SectionHead title="Veri eksikleri" info="Bu tedarikçide hesaba girmeyen kalemler. Sayılar kapsamdaki kalemlerden; bilinmiyorsa “veri yok”." />
      <dl className="dui-stack">
        {satirlar.map((r) => (
          <div key={r.key} className="dui-toolbar" title={r.not}>
            <dt>{r.ad}</dt>
            <dd className="dui-num">{r.deger === null ? <NoData /> : fmtInt(r.deger)}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

// ═══ Siparişler — "Hangi siparişler verildi?" · tam liste, tablo içinde kaydırma ═════════════════════════════

export const siparisCols = (onOpen: OnOpen, tesisAcik = false): Column<OrderRow>[] => [
  { key: 'no', header: 'Sipariş', cell: (o) => <EntityLink onOpen={() => onOpen({ kind: 'siparis', id: o.id })}>{o.orderNo}</EntityLink>, text: (o) => o.orderNo, width: '120px', mono: true, phoneSlot: 'title', compact: 'id' },
  { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (o) => fmtDate(o.date) ?? <NoData />, phoneSlot: 'meta', compact: 'sub' },
  // Tur 38: firma ADI (Kod sözlüğü; yoksa kod), kod ipucunda
  { key: 'firma', header: 'Firma', cell: (o) => (o.company ?? o.companyCode) !== null ? <span className="dui-truncate" title={o.companyCode ?? undefined}>{o.company ?? o.companyCode}</span> : <NoData />, text: (o) => o.company ?? o.companyCode ?? '', width: '120px', compact: 'sub' },
  ...(tesisAcik ? [{ ...tesisKolonu<OrderRow>((o) => o.tesis, (o) => o.kismi), compact: 'sub' as const }] : []),
  // Değer `total_excl_tax`: siparişin KENDİ para biriminde (KDV hariç), TL çevrimi değil → birim hücrede yazılır
  {
    key: 'tutar',
    header: 'Tutar',
    cell: (o) => (o.amount === null ? <NoData /> : `${fmtAmount(o.amount) ?? ''} ${o.currency ?? ''}`.trim()),
    tur: 'tutar',
    width: '132px',
    mono: true,
    phoneSlot: 'value',
    compact: 'value',
  },
]

/** Tablo filtresi (Mesaj 30 karar 11): tür + "Tümü" ile taşınırken Siparişler sayfasındaki sütun anahtarı */
const SIPARIS_FILTRE: TotalListFiltresi<OrderRow>['sutunlar'] = {
  no: { tur: 'metin', deger: (o) => o.orderNo, liste: 'order_no' },
  tarih: { tur: 'tarih', deger: (o) => o.date, liste: 'donem_tarihi' },
  firma: { tur: 'durum', deger: (o) => o.company ?? o.companyCode },
  tutar: { tur: 'sayi', deger: (o) => o.amount, liste: 'total_excl_tax' },
}

const URUN_FILTRE: TotalListFiltresi<UrunSatiri>['sutunlar'] = {
  urun: { tur: 'metin', deger: (p) => p.name },
  kalem: { tur: 'sayi', deger: (p) => p.count },
  miktar: { tur: 'sayi', deger: (p) => p.quantity },
  tutar: { tur: 'para', deger: (p) => p.total },
}

export function TedarikciSiparisSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const ck = useCekmeceKapsami()
  // göreli tarih (Son 30 gün…) sunucunun veri tarihine göre — tedarikçi ucu aynı kapsamla `basis.reference_date` verir
  const veriTarihi = useTedarikci(id).s?.referenceDate ?? undefined
  const tesisAcik = useTesisKapisi()
  const l = useSayfaliCekmeceListesi<OrderRow>(
    ['tedarikci-siparisler', id, ck?.yil ?? null, ck?.firma ?? null],
    async (limit, offset, signal) => {
      // liste ucu sayfa/sayfa boyu alır: ilk = sayfa = 20 → ofset her zaman sayfanın katı
      const query = { supplier_id: id, page: Math.floor(offset / limit) + 1, page_size: limit, ...(ck?.yil != null ? { year: ck.yil } : {}), ...(ck?.firma != null ? { company_id: ck.firma } : {}) }
      const o = obj(await apiGet('/api/orders/', { query }, signal))
      return { rows: arr(o?.data).map(parseOrderRow).filter((x): x is OrderRow => x !== null), total: num(o?.total) }
    },
    SAYFA,
    SAYFA,
  )
  if (l.q.isPending) return <Skeleton layout="tablo" label="Siparişler yükleniyor" />
  if (l.q.isError)
    return (
      <ErrorState title="Siparişler alınamadı" message={errorText(l.q.error)} code={errorCode(l.q.error)} onRetry={() => void l.q.refetch()} />
    )
  return (
    <FiltreliTotalList
      title="Siparişler"
      label="Tedarikçinin siparişleri"
      info="Sıra: tarih, yeni önce. Tutar siparişin kendi para biriminde, KDV hariç (TL çevrimi değil; para birimleri toplanmaz). Satır → sipariş çekmecesi."
      rows={l.rows}
      total={l.total}
      columns={siparisCols(onOpen, tesisAcik)}
      rowKey={(o) => String(o.id)}
      mode="sekme"
      tabLabel="Siparişler, bu tedarikçiyle"
      onLoadMore={l.dahasi}
      loading={l.q.isFetchingNextPage}
      onOpen={(o) => onOpen({ kind: 'siparis', id: o.id })}
      openLabel="Sipariş çekmecesini aç"
      onShowAll={() => navigate({ pathname: '/siparisler', search: cekmeceListeAdresi(ck, { tedarikci: id }) })}
      empty={<EmptyState kind="veri-yok" title="Sipariş kaydı yok" />}
      filtre={{
        sutunlar: SIPARIS_FILTRE,
        tumunuYukle: l.tumu,
        ref: veriTarihi,
        toplamMetni: 'toplam yok (tutar sipariş para biriminde)',
        tumuEtiketi: 'Siparişler’de',
        onTumu: (tf) => navigate({ pathname: '/siparisler', search: filtreliListeAdresi(ck, { tedarikci: id }, tf) }),
      }}
    />
  )
}

// ═══ Firmalar ve yıllar — "Kim, ne zaman alıyor?" ════════════════════════════════════════════════════════════

type FirmaSatiri = SupplierDetail['companies'][number]
export const firmaCols = (onOpen: OnOpen, tesisAcik = false): Column<FirmaSatiri>[] => [
  {
    key: 'firma',
    header: 'Firma',
    cell: (c) =>
      c.id !== null ? (
        <EntityLink onOpen={() => onOpen({ kind: 'firma', id: c.id as number })} title={c.name ?? undefined}>
          {c.name ?? `Firma #${c.id}`}
        </EntityLink>
      ) : (
        <span className="dui-truncate" title={c.name ?? undefined}>{c.name ?? '—'}</span>
      ), text: (c) => c.name ?? '', sortValue: (c) => c.name, width: 'minmax(150px, 2fr)', phoneSlot: 'title', compact: 'id' },
  ...(tesisAcik ? [{ ...tesisKirilimKolonu<FirmaSatiri, Record<string, unknown>>((c) => c.tesisKirilimi, firmaTesisDegeri), compact: 'sub' as const }] : []),
  { key: 'tutar', header: 'Harcama · TL', tur: 'tutar', cell: (c) => fmtAmount(c.total) ?? <NoData />, sortValue: (c) => c.total, phoneSlot: 'value', compact: 'value' },
  { key: 'siparis', header: 'Sipariş', tur: 'sayi', cell: (c) => fmtInt(c.orders) ?? <NoData />, sortValue: (c) => c.orders, phoneSlot: 'meta', compact: 'sub' },
  { key: 'son', header: 'Son sipariş', tur: 'tarih', cell: (c) => fmtDate(c.lastOrder) ?? <NoData />, sortValue: (c) => c.lastOrder ?? null, compact: 'status' },
]
// Tur 45-B: cari — TL karşılığı bakiye/borç/alacak (tüm cari satırlarının toplamı, sunucu) + satır başına kendi para birimi
const cariTutar = (v: number | null) => (v === null ? <NoData /> : fmtSayi(v, 2))
// Tur 77 istisna: cari dökümünde tesis yok, satır tesise bağlanamaz; sunucu `tesis_id`/`tesis` boş gönderir (suppliers.py `cari_satirlari`).
const CARI_COLS: Column<CariSatiri>[] = [
  { key: 'firma', header: 'Firma', cell: (c) => c.firmaKodu ?? <NoData />, text: (c) => c.firmaKodu ?? '', width: '64px', mono: true, phoneSlot: 'title', compact: 'id' },
  { key: 'kod', header: 'Cari kod', cell: (c) => c.cariKodu ?? <NoData />, text: (c) => c.cariKodu ?? '', width: 'minmax(80px, 1fr)', mono: true, compact: 'sub' },
  { key: 'pb', header: 'Döviz', cell: (c) => c.paraBirimi ?? <NoData />, width: '56px', mono: true, compact: 'status' },
  { key: 'borc', header: 'Borç', tur: 'sayi', cell: (c) => cariTutar(c.borc), compact: 'detail' },
  { key: 'alacak', header: 'Alacak', tur: 'sayi', cell: (c) => cariTutar(c.alacak), compact: 'detail' },
  { key: 'bakiye', header: 'Bakiye', tur: 'sayi', cell: (c) => cariTutar(c.bakiye), phoneSlot: 'value', compact: 'value' },
  { key: 'donem', header: 'Dönem', tur: 'tarih', cell: (c) => (c.donem === null ? <NoData /> : (fmtDate(c.donem) ?? c.donem)), compact: 'detail' },
]

/** TL toplamı + kısmi notu (bakiyeNotu: boş satır toplama girmez — kısmi toplam tam görünmez) */
function CariTl({ t }: { t: CariToplam | null }) {
  const not = bakiyeNotu(t)
  if (t === null || t.tl === null) return <NoData>{not ?? undefined}</NoData>
  return (
    <>
      {fmtAmount(t.tl)}
      {not && ` · ${not}`}
    </>
  )
}

function CariBolumu({ s }: { s: SupplierDetail }) {
  const rows = s.cari ?? []
  return (
    <section data-testid="tedarikci-cari">
      <SectionHead title="Cari" count={fmtInt(rows.length) ?? undefined} info="Bakiye, borç ve alacak TL karşılığıdır (tüm cari satırları; boş satır toplama girmez). Tablodaki tutarlar satırın kendi para birimindedir; para birimleri toplanmaz. Cari bakiye anlık durumdur: yıl süzgeci uygulanmaz." />
      {s.cariKapsamDisi ? (
        <EmptyState kind="veri-yok" title="Cari kayıtları görünmüyor">{s.cariKapsamDisi}</EmptyState>
      ) : (
        <>
          <dl className="dui-kv">
            <dt>Bakiye</dt>
            <dd className="dui-num"><CariTl t={s.bakiye ?? null} /></dd>
            <dt>Borç</dt>
            <dd className="dui-num"><CariTl t={s.cariTl?.borc ?? null} /></dd>
            <dt>Alacak</dt>
            <dd className="dui-num"><CariTl t={s.cariTl?.alacak ?? null} /></dd>
          </dl>
          {rows.length === 0 ? (
            <NoData>cari satırı yok</NoData>
          ) : (
            <DataTable rows={rows} columns={CARI_COLS} rowKey={(c) => `${c.firmaId ?? ''}|${c.cariKodu ?? ''}|${c.paraBirimi ?? ''}`} label="Cari satırları" fit />
          )}
        </>
      )}
    </section>
  )
}

type YilSatiri = NonNullable<SupplierDetail['spendByYear']>[number]
const YIL_COLS: Column<YilSatiri>[] = [
  { key: 'yil', header: 'Yıl', cell: (y) => y.year, width: '80px', mono: true, phoneSlot: 'title', compact: 'id' },
  { key: 'tutar', header: 'Harcama · TL', tur: 'tutar', cell: (y) => fmtAmount(y.total) ?? <NoData />, phoneSlot: 'value', compact: 'value' },
  { key: 'kur', header: 'Kursuz kalem', tur: 'sayi', cell: (y) => fmtInt(y.missingRate) ?? <NoData />, compact: 'sub' },
]

export function TedarikciFirmaYilSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const { q, s } = useTedarikci(id)
  return (
    <Yukleniyor q={q} label="Tedarikçi">
      {() => {
        if (!s) return <EmptyState kind="veri-yok" title="Tedarikçi kaydı okunamadı" />
        const yillar = s.spendByYear ?? []
        return (
          <>
            <section>
              <SectionHead title="Yıllara göre" count={fmtInt(yillar.length)} info="TL kur çevrimli; kursuz döviz kalem tutara girmez, sayısı ayrı sütunda." />
              {yillar.length === 0 ? (
                <NoData>yıl kırılımı yok</NoData>
              ) : (
                <>
                  <BarTrend label="Yıllara göre harcama" bars={yillar.map((y) => ({ key: y.year, label: y.year, value: y.total, title: `${y.year}: ${y.total === null ? 'veri yok' : fmtAmount(y.total)}` }))} formatValue={(v) => fmtAmount(v) ?? ''} height={110} />
                  <DataTable rows={yillar} columns={YIL_COLS} rowKey={(y) => y.year} label="Yıllara göre" fit />
                </>
              )}
            </section>
            <CariBolumu s={s} />
            <section>
              <SectionHead title="Firmalar" count={`${fmtInt(s.companies.length)} / ${fmtInt(s.companies.length)}`} info="Bu tedarikçiden alan firmalar (son sipariş tarihiyle). Satır → firma çekmecesi." />
              {s.companies.length === 0 ? (
                <EmptyState kind="veri-yok" title="Firma kırılımı yok" />
              ) : (
                <DataTable
                  rows={s.companies}
                  columns={firmaCols(onOpen, tesisKirilimiVar(s.companies, (c) => c.tesisKirilimi))}
                  rowKey={(c) => String(c.id ?? c.name)}
                  label="Firmalar"
                  fit
                  initialSort={{ key: 'tutar', dir: 'desc' }}
                  openLabel="Firma çekmecesini aç"
                  onOpen={(c) => {
                    if (c.id !== null) onOpen({ kind: 'firma', id: c.id })
                  }}
                />
              )}
            </section>
          </>
        )
      }}
    </Yukleniyor>
  )
}
