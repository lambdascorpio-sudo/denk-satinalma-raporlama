/**
 * Analizler › Nakliye ve ticari şartlar (Mesaj 29 m29-nakliye-analizi; 1280 / 820 / 390, açık + koyu, seyrek veri).
 * Soru: nakliyeye ne kadar ödüyoruz? Tedarikçi / firma / kategori, malın yüzdesi, eğilim, ayrı ödediklerimiz ve
 * ödemediklerimiz, tekliflerde yükleme tipi. KAPI kararı 1: olası bağ (yalnız nakliye siparişi ± N gün) malın yüzdesine
 * GİRMEZ — ayrı sayaç; bağla/reddet düğmesi bu turda yok. Kaynak tek uç: `/api/analytics/nakliye`.
 * m29c: malın yüzdesi TEK tanım (`malin_yuzdesi`): başlık, şerit, tablo satırları ve Toplam aynı pay/payda; Toplam =
 * satırların toplamı (sunucu). 390'da tablolar iki sütunlu dar karta döner (m29-nakliye-analizi E1/E2).
 */
import { ayarYolu } from './ayarlar/yonlendirme'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useApiGet } from '../api/query'
import { buildUrl } from '../api/client'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { errorText } from '../components/ErrorBox'
import { useDrawerStack } from '../drawer/drawerState'
import { filterSearch, useFilters } from '../shell/filters'
import { useLocation, useNavigate } from 'react-router'
import {
  BilgiNotu,
  Card,
  CellStack,
  DecisionHeader,
  EntityLink,
  HBar,
  LineChart,
  MQ_PHONE,
  MetricStrip,
  MiniTable,
  NoData,
  NoticeCard,
  PanoSatir,
  Skeleton,
  StackBar,
  StatusBadge,
  fmtAmount,
  fmtInt,
  fmtPct,
  useMedia,
  type SentencePart,
  EmptyState,
  ActionBar,
  PageFrame,
} from '../ui'
import { YUKLEME_ADI, degisimPct, parseNakliyeAnalizi, teklifOzeti, type MalinYuzdesi, type NakliyeAnalizi, type NakliyeSatir, type NakliyeTesisKovasi } from './satinalma/nakliye'
import { TesisKirilimHucresi } from './satinalma/tabloFiltreBag'

const MN = (v: number | null) => fmtAmount(v)
/** karışık sipariş sayısı; dayanak yoksa "veri yok" (0 yazılmaz) */
const karisikMetni = (n: number | null | undefined) => (n === null || n === undefined ? 'karışık sipariş: veri yok' : `${fmtInt(n)} karışık sipariş`)

export function bagMetni(r: NakliyeSatir, gun: number | null): string {
  const p: string[] = []
  if (r.kesin) p.push(r.olasi || r.baglanamayan ? `${fmtInt(r.kesin)} karışık` : 'karışık')
  if (r.olasi) p.push(r.kesin ? `${fmtInt(r.olasi)} olası` : `olası · ± ${gun ?? 'N'} gün`)
  if (r.baglanamayan) p.push(`${fmtInt(r.baglanamayan)} bağlanamadı`)
  return p.join(' · ') || '—'
}

export function nakliyeCumlesi(a: NakliyeAnalizi, yil: number | null, oncekiNakliye: number | null): SentencePart[] {
  const t = a.toplam
  if (!t || t.nakliye === null) return []
  const parts: SentencePart[] = [
    yil ? `${yil}’te nakliye kalemlerine ` : 'Nakliye kalemlerine ',
    { text: `${MN(t.nakliye)} TL`, mono: true, title: 'Nakliye', detail: a.kural ?? undefined },
    ' ödedik',
  ]
  if (t.harcamaPayi !== null) parts.push(', harcamanın ', { text: fmtPct(t.harcamaPayi) ?? '', mono: true, title: 'Harcamanın payı', detail: 'nakliye TL / (nakliye + mal) TL × 100' }, '’si')
  const d = degisimPct(t.nakliye, oncekiNakliye)
  if (d !== null && yil) parts.push(`, ${yil - 1}’ten `, { text: fmtPct(Math.abs(d)) ?? '', mono: true, title: 'Önceki yıla göre', detail: `${yil - 1}: ${MN(oncekiNakliye)} TL` }, d >= 0 ? ' fazla' : ' az')
  const m = a.malinYuzdesi
  if (m && m.oran !== null)
    parts.push(
      '; ayrı ödediğimiz ',
      { text: `${fmtInt(m.tedarikci)} tedarikçide`, mono: true, title: 'Ayrı ödediğimiz', detail: a.ayriOdenen?.kural ?? undefined },
      ' kesin bağlı nakliye, malın ',
      { text: fmtPct(m.oran) ?? '', mono: true, title: 'Malın yüzdesi', detail: oranDetay(m) },
      '’si',
    )
  parts.push('.')
  if (a.ayriOdenen && a.ayriOdenen.nakliyesiz.tedarikci > 0)
    parts.push(' Kalan ', { text: `${fmtInt(a.ayriOdenen.nakliyesiz.tedarikci)} tedarikçide`, mono: true, title: 'Ayrı kalem yok', detail: 'dahil olabilir, bilinmiyor' }, ' ayrı kalem yok: nakliye dahil olabilir, bilinmiyor.')
  return parts
}

/** Malın yüzdesi (i): kural + bu seçimin payı/paydası + paya girmeyenler. */
export function oranDetay(m: MalinYuzdesi): string {
  return `${m.kural ?? ''} · ${MN(m.nakliye) ?? '—'} / ${MN(m.mal) ?? '—'} TL · olası ${MN(m.olasi) ?? '—'} ve bağlanamayan ${MN(m.baglanamayan) ?? '—'} TL paya girmez`
}

type Satir = { key: string; cells: ReactNode[] }

/** Tedarikçi tablosu satırları. Masaüstü 5 sütun; telefon (390) iki sütunlu dar kart (tasarım E1: "ad · bağlantı" |
 * "kesin nakliye · %x · mal y"). Satırlar + Diğer = Toplam (sunucunun `malin_yuzdesi`); olası ve bağlanamayan Toplam'ın
 * ALTINDA, paya girmez; en altta tüm nakliye kalemleri (başlıktaki tutar). */
export function tedarikciSatirlari(a: NakliyeAnalizi, ted: (r: NakliyeSatir) => ReactNode, gun: number | null, telefon: boolean): Satir[] {
  const b = a.baglanti
  const m = a.malinYuzdesi
  const t = a.toplam
  const sayi = (v: number | null, bos = '—') => <span className="dui-num">{MN(v) ?? bos}</span>
  const satir = (key: string, ad: ReactNode, bag: string, mal: number | null, nak: number | null, oran: number | null, nakBos = '—', payaGirmez = false, adMetni?: string): Satir =>
    telefon
      ? {
          key,
          cells: [
            <CellStack key="a" primary={ad} secondary={bag} title={adMetni ?? (typeof ad === 'string' ? ad : undefined)} />,
            <CellStack key="n" primary={sayi(nak, nakBos)} secondary={payaGirmez ? 'paya girmez' : `${fmtPct(oran) ?? '—'} · mal ${MN(mal) ?? '—'}`} />,
          ],
        }
      : { key, cells: [ad, <span key="b">{bag}</span>, sayi(mal), sayi(nak, nakBos), <span className="dui-num" key="o">{fmtPct(oran) ?? '—'}</span>] }
  const out: Satir[] = a.tedarikci.map((r) => satir(r.key, ted(r), bagMetni(r, gun), r.mal, r.nakliyeKesin, r.oran, r.nakliyeKalem ? 'kesin yok' : '—', false, r.ad))
  const d = a.diger
  if (d && d.tedarikci > 0) out.push(satir('diger', `Diğer ${fmtInt(d.tedarikci)} tedarikçi`, 'listede yok — Raporlar’da tamamı', d.mal, d.nakliye, d.oran))
  if (m)
    out.push(
      telefon
        ? satir('toplam', <b key="t">Toplam · {fmtInt(m.tedarikci)} tedarikçi</b>, karisikMetni(b?.kesin.siparis), m.mal, m.nakliye, m.oran)
        : {
            key: 'toplam',
            cells: [<b key="t">Toplam · {fmtInt(m.tedarikci)} tedarikçi</b>, karisikMetni(b?.kesin.siparis), sayi(m.mal), sayi(m.nakliye), <b className="dui-num" key="o">{fmtPct(m.oran) ?? '—'}</b>],
          },
    )
  if (b && b.olasi.siparis) out.push(satir('olasi', 'Olası · toplama girmez', `${fmtInt(b.olasi.siparis)} yalnız nakliye siparişi · ± ${gun ?? 'N'} gün`, null, b.olasi.nakliye, null, '—', true))
  if (b && b.baglanamayan.siparis)
    out.push(satir('bag', 'Bağlanamayan · yalnız nakliye siparişleri', `${fmtInt(b.baglanamayan.siparis)} · ± ${gun ?? 'N'} gün içinde mal siparişi yok`, null, b.baglanamayan.nakliye, null, '—', true))
  if (t && (b?.olasi.siparis || b?.baglanamayan.siparis)) out.push(satir('tum', 'Tüm nakliye kalemleri', `${fmtInt(t.nakliyeli)} sipariş`, null, t.nakliye, null, '—', true))
  return out
}

/** Tesis kovası metni: nakliye kalemi yoksa "0" değil "nakliye kalemi yok"; kur yok ayrıca söylenir. */
function tesisNakliyeMetni(k: NakliyeTesisKovasi): string {
  const nakliye = k.nakliyeKalem > 0 ? `${MN(k.nakliye) ?? 'kur yok'} · ${fmtInt(k.nakliyeKalem)} kalem` : 'nakliye kalemi yok'
  return `${nakliye} · mal ${MN(k.mal) ?? 'veri yok'}`
}

function Liste({ rows, ad, bos }: { rows: NakliyeSatir[]; ad: string; bos: string }) {
  const max = Math.max(0, ...rows.map((r) => r.nakliye ?? 0))
  const toplam = rows.reduce((s, r) => s + (r.nakliye ?? 0), 0)
  if (!rows.length) return <NoData>{bos}</NoData>
  return (
    <div className="dui-stack" role="list" aria-label={ad}>
      {rows.map((r) => (
        <div role="listitem" key={r.key}>
          <HBar label={r.ad} value={r.nakliye} max={max || 1} valueText={r.nakliye === null ? 'kur yok' : `${MN(r.nakliye)} · ${fmtPct(toplam ? (r.nakliye / toplam) * 100 : null) ?? '—'}`} note={r.tesisKirilimi.length ? <TesisKirilimHucresi satirlar={r.tesisKirilimi} deger={tesisNakliyeMetni} /> : undefined} />
        </div>
      ))}
    </div>
  )
}

export function NakliyePage() {
  const { apiQuery, yil } = useFilters()
  const { search } = useLocation()
  const keep = filterSearch(new URLSearchParams(search))
  const navigate = useNavigate()
  const raporAc = () => void navigate({ pathname: '/raporlar/hazir/nakliye-tedarikci', search: keep })
  const { open } = useDrawerStack()
  const q = useApiGet('/api/analytics/nakliye', { query: apiQuery })
  const once = useApiGet('/api/analytics/nakliye', { query: { ...apiQuery, year: (yil ?? 0) - 1 } }, { enabled: yil !== null })
  const a = q.data !== undefined ? parseNakliyeAnalizi(q.data) : null
  const o = once.data !== undefined ? parseNakliyeAnalizi(once.data) : null
  const t = a?.toplam ?? null
  const b = a?.baglanti ?? null
  const gun = a?.pencereGun ?? null
  const my = a?.malinYuzdesi ?? null
  const telefon = useMedia(MQ_PHONE)
  const ted = (r: NakliyeSatir) =>
    r.id !== null ? (
      <EntityLink onOpen={() => open({ kind: 'tedarikci', id: r.id as number })}>{r.ad}</EntityLink>
    ) : (
      r.ad
    )
  const degisim = degisimPct(t?.nakliye ?? null, o?.toplam?.nakliye ?? null)
  // Tur 60-A: pano Excel'i eylem çubuğunda — her kart ayrı sayfa (/api/export/nakliye.xlsx; ekranla aynı süzgeç)
  const da = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: buildUrl('/api/export/nakliye.xlsx', null, apiQuery) })
  const excel = useExcelEylemi(da, { sayi: 'Her kart ayrı sayfa', testId: 'nakliye-excel' })

  return (
    <PageFrame
      density="pano"
      className="page dui-listpage dui-listpage--pano dui-pano"
      testId="nakliye-sayfa"
      eylemler={<ActionBar eylemler={{ excel }} ozel={[{ anahtar: 'rapor', ad: 'Raporda aç', ikon: 'file-text', onClick: raporAc, testId: 'nakliye-raporda-ac' }]} label="Nakliye eylemleri" />}
    >
      <DecisionHeader
        title="Nakliye ve ticari şartlar"
        parts={a ? nakliyeCumlesi(a, yil, o?.toplam?.nakliye ?? null) : []}
        rule="nakliye kalemi Ayarlar’daki kuralla · olası bağ toplama girmez · tutarlar KDV hariç, TL (kur çevrimli; kursuz kalem hariç ve sayılır)"
        status={
          q.isPending ? (
            <Skeleton layout="kart" adet={1} label="Nakliye yükleniyor" />
          ) : q.isError ? (
            <NoticeCard kind="hata" title="Nakliye analizi alınamadı">
              {errorText(q.error)} — ekranda eski sayı bırakılmaz.
            </NoticeCard>
          ) : a && !a.kuralTanimli ? (
            <NoticeCard kind="veri-yok" title="Nakliye kalemi tanımı yok" action={<Link className="dui-link" to={ayarYolu('kurallar', 'nakliye')}>Ayarlar › Nakliye ve ticari şartlar</Link>}>
              {a.neden}
            </NoticeCard>
          ) : a && a.veriYok ? (
            <EmptyState kind="veri-yok" title="Bu seçimde sipariş kalemi yok" />
          ) : undefined
        }
      />
      {a && a.kuralTanimli && t && (
        <>
          <MetricStrip
            label="Nakliye özeti"
            items={[
              { key: 'nakliye', label: 'Nakliye', value: MN(t.nakliye), unit: 'TL', sub: t.harcamaPayi !== null ? `harcamanın ${fmtPct(t.harcamaPayi)}’si` : undefined, info: a.kural ?? undefined },
              { key: 'oran', label: 'Malın yüzdesi', value: fmtPct(my?.oran ?? null), sub: 'kesin nakliye · ayrı ödenenlerde', info: my ? oranDetay(my) : undefined },
              { key: 'ayri', label: 'Ayrı ödediğimiz', value: a.ayriOdenen ? fmtInt(a.ayriOdenen.nakliyeli.tedarikci) : null, sub: a.ayriOdenen ? `/ ${fmtInt(a.ayriOdenen.nakliyeli.tedarikci + a.ayriOdenen.nakliyesiz.tedarikci)} tedarikçi` : undefined, info: a.ayriOdenen?.kural ?? undefined },
              { key: 'siparis', label: 'Nakliyeli sipariş', value: fmtInt(t.nakliyeli), sub: b ? `${fmtInt(b.kesin.siparis)} karışık · ${fmtInt(b.olasi.siparis)} olası · ${fmtInt(b.baglanamayan.siparis)} bağlanamadı` : `${fmtInt(t.karma)} karışık · ${fmtInt(t.yalniz)} yalnız`, info: a.baglantiKurali ?? undefined },
              { key: 'once', label: yil ? `${yil - 1}’e göre` : 'Önceki yıla göre', value: yil === null ? null : fmtPct(degisim, { signed: true }), sub: yil === null ? 'yıl seçilince' : o?.toplam?.nakliye != null ? `${MN(o.toplam.nakliye)}’den` : 'önceki yıl veri yok' },
              { key: 'olasi', label: 'Olası · bağlanamayan', value: b ? MN(b.olasi.nakliye) : null, unit: 'TL', sub: b ? `olası, toplama girmez · bağlanamayan ${MN(b.baglanamayan.nakliye) ?? '—'}` : undefined, info: `${a.baglantiKurali ?? ''} · bağlanamayan: yalnız nakliye siparişi, ± ${gun ?? 'N'} gün içinde aynı tedarikçinin mal siparişi yok` },
            ]}
          />
          <PanoSatir duzen="8-4">
            <Card title="Tedarikçi başına" sub="ayrı ödenen · TL" info={a.kural ?? undefined}>
              {a.tedarikci.length ? (
                <MiniTable
                  label="Tedarikçi başına nakliye"
                  head={telefon ? ['Tedarikçi · bağlantı', 'Nakliye · malın %’si'] : ['Tedarikçi', 'Sipariş · bağlantı', 'Mal', 'Nakliye · kesin', 'Malın %’si']}
                  turler={telefon ? ['metin', 'tutar'] : ['metin', 'metin', 'tutar', 'tutar', 'sayi']}
                  rows={tedarikciSatirlari(a, ted, gun, telefon)}
                  dar={telefon}
                />
              ) : (
                <NoData>bu seçimde nakliye kalemi yok</NoData>
              )}
            </Card>
            <Card title="Ayrı nakliye ödediklerimiz, ödemediklerimiz" sub="mal harcamasının payı" info={a.ayriOdenen?.kural ?? undefined}>
              {a.ayriOdenen ? (
                <>
                  <StackBar
                    label="Ayrı nakliye ödediklerimiz ve ödemediklerimiz"
                    formatShare={(p) => fmtPct(p) ?? ''}
                    segments={[
                      { key: 'var', label: `${fmtInt(a.ayriOdenen.nakliyeli.tedarikci)} tedarikçi · ayrı nakliye ödüyoruz`, value: a.ayriOdenen.nakliyeli.mal ?? 0, tone: 0, title: `${MN(a.ayriOdenen.nakliyeli.mal) ?? '—'} TL` },
                      { key: 'yok', label: `${fmtInt(a.ayriOdenen.nakliyesiz.tedarikci)} tedarikçi · ayrı kalem yok`, value: a.ayriOdenen.nakliyesiz.mal ?? 0, tone: 'yok', title: `${MN(a.ayriOdenen.nakliyesiz.mal) ?? '—'} TL · dahil olabilir, bilinmiyor` },
                    ]}
                  />
                  <MiniTable
                    label="Ayrı kalem yok · en büyük"
                    head={telefon ? ['Ayrı kalem yok · en büyük · Teklifte', 'Harcama'] : ['Ayrı kalem yok · en büyük', 'Harcama', 'Teklifte']}
                    turler={telefon ? ['metin', 'tutar'] : ['metin', 'tutar', 'metin']}
                    dar={telefon}
                    rows={a.nakliyesiz.slice(0, 5).map((r) => ({
                      key: r.key,
                      cells: telefon
                        ? [<CellStack key="t" primary={ted(r)} secondary={teklifOzeti(r.teklif) ? `teklifte ${teklifOzeti(r.teklif)}` : 'veri yok'} />, <span className="dui-num" key="m">{MN(r.mal) ?? '—'}</span>]
                        : [ted(r), <span className="dui-num" key="m">{MN(r.mal) ?? '—'}</span>, teklifOzeti(r.teklif) ?? <NoData key="v" />],
                    }))}
                  />
                </>
              ) : (
                <NoData />
              )}
            </Card>
          </PanoSatir>
          <PanoSatir duzen="4-4-4">
            <Card title="Aylık nakliye" sub="TL">
              {a.egilim.length >= 2 ? (
                <LineChart
                  label="Aylık nakliye"
                  labels={a.egilim.map((e) => (e.ay.length >= 7 ? `${e.ay.slice(5, 7)}.${e.ay.slice(2, 4)}` : e.ay))}
                  series={[{ key: 'nakliye', label: 'Nakliye', tone: 0, values: a.egilim.map((e) => e.nakliye) }]}
                  formatValue={(v) => MN(v) ?? ''}
                  height={150}
                />
              ) : (
                <NoData>eğilim için en az iki ay gerekir</NoData>
              )}
            </Card>
            <Card title="Firma" sub="nakliye · pay">
              <Liste rows={a.firma.filter((r) => r.nakliyeKalem > 0)} ad="Firma başına nakliye" bos="firmada nakliye kalemi yok" />
            </Card>
            <Card title="Kategori" sub="siparişin en büyük mal kategorisi · pay" info="yalnız nakliye siparişi “kategori yok” satırında">
              <Liste rows={a.kategori} ad="Kategori başına nakliye" bos="kategori yok" />
            </Card>
          </PanoSatir>
          <PanoSatir duzen="6-6">
            <Card title="Tekliflerde yükleme tipi" sub={a.teklif && a.teklif.teklif !== null ? `tüm teklifler · ${fmtInt(a.teklif.teklif)}` : undefined} info={a.teklif?.kural ?? undefined}>
              {a.teklif?.kapsamDisi ? (
                <NoticeCard kind="veri-yok" title="Teklifler veri yetkinizin dışında">
                  Sütun kuralınız teklif kayıtlarını göstermiyor; dağılım 0 değil, görünmüyor.
                </NoticeCard>
              ) : !a.teklif || a.teklif.veriYok ? (
                <NoticeCard kind="veri-yok" title="Tekliflerde Yükleme Tipi yok">
                  Teklif dökümüne “Yükleme Tipi” sütunu eklenince açılır.
                </NoticeCard>
              ) : (
                <div className="dui-stack" role="list" aria-label="Tekliflerde yükleme tipi">
                  {a.teklif.dagilim.map((d) => (
                    <div role="listitem" key={d.tip}>
                      <HBar
                        label={YUKLEME_ADI[d.tip] ?? d.etiket}
                        value={d.tip === 'bilinmiyor' ? null : d.teklif}
                        max={Math.max(1, ...a.teklif!.dagilim.map((x) => x.teklif))}
                        valueText={d.tip === 'bilinmiyor' ? `${fmtInt(d.teklif)} · bilinmiyor` : `${fmtInt(d.teklif)} · ${fmtPct(d.pay) ?? '—'}`}
                      />
                    </div>
                  ))}
                </div>
              )}
            </Card>
            <Card title="Siparişlerde yükleme tipi" sub={a.siparis && a.siparis.siparis !== null ? `sipariş · ${fmtInt(a.siparis.siparis)}` : undefined} info={a.siparis?.kural ?? undefined}>
              {!a.siparis || a.siparis.veriYok ? (
                <NoticeCard kind="veri-yok" title="Siparişlerde Yükleme Tipi yok">
                  {a.siparis?.neden ?? 'Sipariş dökümüne Yükleme Tipi sütunu eklenince açılır'}.
                </NoticeCard>
              ) : (
                <div className="dui-stack" role="list" aria-label="Siparişlerde yükleme tipi" data-testid="nakliye-siparis-yukleme">
                  {a.siparis.dagilim.map((d) => (
                    <div role="listitem" key={d.tip}>
                      <HBar
                        label={YUKLEME_ADI[d.tip] ?? d.etiket}
                        value={d.tip === 'bilinmiyor' ? null : d.siparis}
                        max={Math.max(1, ...a.siparis!.dagilim.map((x) => x.siparis))}
                        valueText={`${fmtInt(d.siparis)} sipariş · ${d.tutar === null ? 'kur yok' : `${MN(d.tutar)} TL`} · ${d.tip === 'bilinmiyor' ? 'bilinmiyor' : (fmtPct(d.pay) ?? '—')}`}
                      />
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </PanoSatir>
          {/* Tur 63-C: dayanak cümlesi görünür satırda değil (i) ipucunda — görünen yalnız kısa etiket */}
          <BilgiNotu label="Dayanak" testId="nakliye-dayanak">
            <span className="dui-num">{fmtInt(t.nakliyeli)}</span> nakliyeli sipariş · <span className="dui-num">{fmtInt(a.basis.siparis)}</span> sipariş ·{' '}
            <span className="dui-num">{fmtInt(a.basis.tedarikci)}</span> tedarikçi kaydından
            {a.basis.kurYok ? (
              <>
                {' · kur yok '}
                <span className="dui-num">{fmtInt(a.basis.kurYok)}</span> kalem
              </>
            ) : null}
            {' · '}
            <StatusBadge kind="veri-yok">veri yok: Teslim Şekli · İrsaliye No (sipariş)</StatusBadge>
            {' · '}
            <Link className="dui-link" to={ayarYolu('kurallar', 'nakliye')}>
              Kural · Ayarlar
            </Link>
          </BilgiNotu>
        </>
      )}
    </PageFrame>
  )
}
