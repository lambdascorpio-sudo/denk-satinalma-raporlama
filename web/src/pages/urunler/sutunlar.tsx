/**
 * Ürünler tablosunun hücreleri (satınalma alanı). Kurallar: fiyat kendi para biriminde, para birimleri toplanmaz;
 * sapma ±eşik içi NÖTR (renksiz); risk sütununda 1 rozet + "+N" (1280 kuralı, mesaj5 r2); boş = "veri yok".
 */
import {
  CellStack,
  Chip,
  DeltaText,
  MiniTable,
  NoData,
  OverflowBadges,
  LinkButton,
  StatusBadge,
  fmtAmount,
  fmtDate,
  fmtAnlamli,
  fmtInt,
  fmtPct,
  type Column,
  fmtSayi,
} from '../../ui'
import { MIKTAR_NEDENI, KARSILASTIRILAMAZ_KISA, riskRozetleri, tekTedarikciMetni, sapmaTonu, type RiskRozet, type UrunParaBirimi, type UrunRow } from './veri'

/** Tur 90-C: birim fiyat anlamlı basamakla (0,000321 "0,00" görünmez). */
export const fmtFiyat = (v: number | null): string | null => fmtAnlamli(v)

function sapmaMetni(v: number): string {
  const ondalik = Math.abs(v) >= 100 ? 0 : 1 // %1.043 gibi büyük sapmada ondalık sütunu taşırır
  const s = Math.abs(v).toLocaleString('tr-TR', {
    minimumFractionDigits: ondalik,
    maximumFractionDigits: ondalik,
  })
  return `${v > 0 ? '+' : v < 0 ? '−' : ''}%${s}`
}

export function SapmaHucre({ deviation, state, notComparable }: { deviation: number | null; state: UrunRow['state']; notComparable: string | null }) {
  if (deviation === null)
    return (
      <span className="dui-card__sub" title={notComparable ? `karşılaştırılamadı: ${KARSILASTIRILAMAZ_KISA[notComparable] ?? notComparable}` : 'veri yok'}>
        {notComparable ? (KARSILASTIRILAMAZ_KISA[notComparable] ?? '—') : '—'}
      </span>
    )
  return <DeltaText text={sapmaMetni(deviation)} tone={sapmaTonu(state)} direction={state === 'notr' ? 'flat' : deviation > 0 ? 'up' : 'down'} />
}

/** Para birimi açılımı: her para birimi ayrı satır; TL harcaması yalnız kuru olan kalemlerden, fiyatlar toplanmaz. */
export function ParaBirimleri({ list }: { list: UrunParaBirimi[] }) {
  const kurlu = list.reduce((n, c) => n + ((c.items ?? 0) - (c.missingRate ?? 0)), 0)
  const hepsi = list.reduce((n, c) => n + (c.items ?? 0), 0)
  const kursuz = hepsi - kurlu
  return (
    <div className="dui-stack" data-testid="para-birimi-acilimi">
      <MiniTable
        head={['Para birimi', 'Kalem', 'Son fiyat', 'Sapma', 'TL harcama']}
        turler={['kod', 'sayi', 'tutar', 'sayi', 'tutar']}
        rows={list.map((c) => ({
          key: c.currency,
          cells: [
            c.currency,
            `${fmtInt(c.items) ?? '—'}${(c.missingRate ?? 0) > 0 ? ` · ${fmtInt(c.missingRate)} kur yok` : ''}`,
            c.lastPrice !== null ? `${fmtFiyat(c.lastPrice)} ${c.currency}` : <NoData />,
            <SapmaHucre key="s" deviation={c.deviation} state={c.state} notComparable={c.notComparable} />,
            c.spendTry !== null ? `${fmtAmount(c.spendTry)} TL` : <StatusBadge kind="kismi">kur yok</StatusBadge>,
          ],
        }))}
      />
      <p className="dui-card__sub">
        TL toplamı {fmtInt(hepsi)} kalemden {fmtInt(kurlu)}’inin kurla çevrilmiş toplamıdır
        {kursuz > 0 ? `; ${fmtInt(kursuz)} kalem kur yok, hariç` : ''}. Fiyatlar asla toplanmaz; ortalama para birimi başına.
      </p>
    </div>
  )
}

function Rozet({ r }: { r: RiskRozet }) {
  if (r.kind === 'firsat') return <Chip icon="tag" label={r.text} />
  return <StatusBadge kind={r.kind}>{r.text}</StatusBadge>
}

export function RiskHucre({ row }: { row: UrunRow }) {
  const all = riskRozetleri(row, (v) => fmtAmount(v) ?? String(v))
  if (all.length === 0) {
    const t = tekTedarikciMetni(row)
    return t ? (
      <span
        className="dui-card__sub"
        title="Tek kaynak değil: kural en az sipariş şartı, tek tedarikçi ve harcama ≥ eşik (Ayarlar) — rozet yok, gerekçe yazılı"
      >
        {t}
      </span>
    ) : null
  }
  return (
    <OverflowBadges
      items={all.map((r) => (
        <Rozet key={r.key} r={r} />
      ))}
      labels={all.map((r) => r.text)}
    />
  )
}

export function urunSutunlari(onParaBirimleri: (id: number) => void): Column<UrunRow>[] {
  return [
    {
      key: 'urun', tur: 'metin',
      header: 'Ürün · kod',
      cell: (r) => (
        <CellStack
          primary={r.name}
          secondary={r.code ?? 'kod yok'}
          title={[r.name, r.code, r.names.length > 1 ? `aynı kodda adlar: ${r.names.join(' · ')}` : null].filter(Boolean).join(' · ')}
          extra={r.nameCount > 1 ? <Chip icon="layers" label={`${fmtInt(r.nameCount)} ad`} /> : undefined}
        />
      ),
      sortValue: (r) => r.name,
      width: 'minmax(190px, 3fr)',
      phoneSlot: 'title',
    },
    {
      key: 'tutar',
      header: 'Harcama TL',
      cell: (r) =>
        r.spend === null ? (
          <StatusBadge kind="kismi">kur yok</StatusBadge>
        ) : (
          <span title={(r.missingRate ?? 0) > 0 ? `${fmtInt(r.missingRate)} döviz kaleminde kur yok; toplama girmedi` : 'kur çevrimli TL'}>
            {fmtAmount(r.spend)}
            {(r.missingRate ?? 0) > 0 ? '*' : ''}
          </span>
        ),
      sortValue: (r) => r.spend,
      tur: 'tutar',
      width: '88px',
      mono: true,
      phoneSlot: 'value',
    },
    {
      key: 'pay',
      header: 'Pay',
      cell: (r) => fmtPct(r.share) ?? <NoData />,
      sortValue: (r) => r.share,
      tur: 'sayi',
      width: '60px',
      mono: true,
      priority: 2,
    },
    {
      key: 'abc', tur: 'kod',
      header: 'ABC',
      cell: (r) => r.abc ?? <NoData />,
      width: '44px',
      mono: true,
    },
    {
      key: 'tedarikci',
      header: 'Ted.',
      cell: (r) => fmtInt(r.suppliers) ?? <NoData />,
      sortValue: (r) => r.suppliers,
      tur: 'sayi',
      width: '48px',
      mono: true,
      priority: 2,
    },
    {
      key: 'fiyat',
      header: 'Son birim fiyat',
      cell: (r) => (
        <CellStack
          primary={r.lastPrice === null ? <NoData /> : <span className="dui-num">{`${fmtFiyat(r.lastPrice)} ${r.currency ?? ''}`}</span>}
          extra={
            r.currencies.length > 1 ? (
              // istisna (mesaj18 kural 3): çok para birimi aynı satırda görünür kalır — ikinci satır açmaz.
              // Açılım tablonun DIŞINDA (satır yüksekliği kutuyu kırpar): tıklama satırı açmaz, açılım kartını açar
              <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()} role="presentation">
                <LinkButton onClick={() => onParaBirimleri(r.id)} title="Para birimine göre ayrı satırlar (toplanmaz)">
                  {`${r.currencies.length} para birimi`}
                </LinkButton>
              </span>
            ) : undefined
          }
        />
      ),
      tur: 'sayi',
      width: '250px',
    },
    {
      key: 'sapma',
      header: 'Sapma',
      cell: (r) => <SapmaHucre deviation={r.deviation} state={r.state} notComparable={r.notComparable} />,
      sortValue: (r) => r.deviation,
      tur: 'sayi',
      width: '88px',
      phoneSlot: 'badge',
    },
    {
      key: 'siparis',
      header: 'Sip. / kalem',
      cell: (r) => `${fmtInt(r.orders) ?? '—'} / ${fmtInt(r.items) ?? '—'}`,
      sortValue: (r) => r.orders,
      tur: 'sayi',
      width: '76px',
      mono: true,
      priority: 3,
    },
    // Tur 43 (W43): teklif alma oranı — KATALOG sütunu `teklif_alma_orani` (sunucu 0–100); yerel kopya yok. Alan yoksa "veri yok"
    {
      key: 'teklif_alma_orani',
      header: 'Teklif alma %', info: 'Teklif alma oranı (%)',
      cell: (r) =>
        r.teklifOrani === null ? (
          <NoData />
        ) : (
          <span className="dui-num" title={r.teklifKalem !== null && r.teklifSinanan !== null ? `${fmtInt(r.teklifKalem)} / ${fmtInt(r.teklifSinanan)} kalemde teklif alındı` : undefined}>
            {fmtPct(r.teklifOrani)}
          </span>
        ),
      sortValue: (r) => r.teklifOrani,
      tur: 'sayi',
      width: '84px',
      mono: true,
      priority: 3,
    },
    // Tur 41 B: miktar — farklı ölçü birimi toplanmaz (boş + neden); son alım miktarı kendi biriminde
    {
      key: 'quantity',
      header: 'Toplam miktar',
      cell: (r) =>
        r.quantity === null ? (
          <span title={r.quantityReason ? (MIKTAR_NEDENI[r.quantityReason] ?? r.quantityReason) : undefined}>
            <NoData />
          </span>
        ) : (
          <span className="dui-num">{`${fmtSayi(r.quantity) ?? ''} ${r.quantityUnit ?? ''}`.trim()}</span>
        ),
      tur: 'sayi',
      width: '100px',
      priority: 3,
    },
    {
      key: 'last_quantity',
      header: 'Son alım mkt.', info: 'Son alım miktarı',
      cell: (r) =>
        r.lastQuantity === null ? (
          <NoData />
        ) : (
          <span className="dui-num" title={r.lastQuantityClass === 'supheli' ? '10× şüpheli miktar (yalnız işaret)' : undefined}>
            {`${fmtSayi(r.lastQuantity) ?? ''} ${r.lastQuantityUnit ?? 'birim bilinmiyor'}${r.lastQuantityClass === 'supheli' ? ' *' : ''}`}
          </span>
        ),
      tur: 'sayi',
      width: '100px',
      priority: 3,
    },
    {
      key: 'son', tur: 'tarih',
      header: 'Son alım',
      cell: (r) => fmtDate(r.lastDate) ?? <NoData />,
      sortValue: (r) => r.lastDate,
      width: '88px',
      mono: true,
      priority: 3,
      phoneSlot: 'meta',
    },
    {
      key: 'risk', tur: 'metin',
      header: 'Risk',
      cell: (r) => <RiskHucre row={r} />,
      width: 'minmax(210px, 1.6fr)',
    },
  ]
}
