/**
 * Ayarlar · Veri yol haritası (mesaj7 veri-yol-haritasi-r2) — hangi sütun ne açar · YALNIZ YÖNETİCİ (Ayarlar RequireAdmin).
 * Kaynak `/api/capabilities/katalog`: olgunluk = açık analiz / katalogdaki GERÇEK analiz sayısı (tasarımdaki 65 örnekti).
 * ERP alan adları örnektir ("örnek, teyit edin"); pano sütunu adından değil içeriğinden de tanır.
 */
import { Link } from 'react-router'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { CoverageMeter, Icon, NoticeCard, Skeleton, StatusBadge, fmtInt, fmtPct, minTableWidth, type Column } from '../../ui'
import { SecHead } from '../yonetim/durum'
import { parseKatalog, type KatalogSutun } from '../satinalma/katalog'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'

const ADIM_ROZET = { tamam: 'normal', siradaki: 'uyari', bekliyor: 'bos' } as const
const ADIM_METNI = { tamam: 'tamam', siradaki: 'sıradaki', bekliyor: 'bekliyor' } as const

export function VeriYolHaritasiBolumu() {
  const q = useApiGet('/api/capabilities/katalog')
  const k = q.data !== undefined ? parseKatalog(q.data) : null
  const sonraki = k?.eksik[0] ?? null

  const cols: Column<KatalogSutun>[] = [
    {
      key: 'sutun',
      header: 'Eksik sütun',
      cell: (c) => (
        <span className="dui-legend-item">
          <Icon name="lock" size={14} />
          <span className="dui-truncate" title={c.label}>
            {c.label}
          </span>
        </span>
      ),
      width: 'minmax(220px, 3fr)',
      phoneSlot: 'title',
    },
    { key: 'analiz', header: 'Analiz', tur: 'sayi', cell: (c) => fmtInt(c.analiz), phoneSlot: 'value' },
    { key: 'ekran', header: 'Ekran', tur: 'sayi', cell: (c) => fmtInt(c.ekran) },
    { key: 'logo', header: 'Logo (örnek)', cell: (c) => <span className="dui-truncate" title={c.erp.logo ?? undefined}>{c.erp.logo ?? '—'}</span>, width: 'minmax(110px, 1fr)', mono: true, priority: 2 },
    { key: 'mikro', header: 'Mikro (örnek)', cell: (c) => <span className="dui-truncate" title={c.erp.mikro ?? undefined}>{c.erp.mikro ?? '—'}</span>, width: 'minmax(110px, 1fr)', mono: true, priority: 2 },
    { key: 'canias', header: 'Canias (örnek)', cell: (c) => <span className="dui-truncate" title={c.erp.canias ?? undefined}>{c.erp.canias ?? '—'}</span>, width: 'minmax(110px, 1fr)', mono: true, priority: 3 },
    {
      key: 'durum',
      header: 'Durum',
      cell: (c) => (c.oncelikli ? <StatusBadge kind="uyari">öncelikli</StatusBadge> : c.durum === 'kismi' ? <StatusBadge kind="kismi">kısmi · {fmtPct(c.pct) ?? '—'}</StatusBadge> : <span className="dui-hucre-alt">sırada</span>),
      width: '120px',
      phoneSlot: 'meta',
    },
  ]

  return (
    <div className="dui-stack">
      <SecHead title="Veri yol haritası" sub="hangi sütun ne açar · yalnız yönetici" />
      {q.isPending ? (
        <Skeleton layout="tablo" satir={4} label="Katalog yükleniyor" />
      ) : q.isError ? (
        <NoticeCard kind="hata" title="Analiz kataloğu alınamadı">
          {errorText(q.error)}
        </NoticeCard>
      ) : k ? (
        <>
          <div className="dui-card">
            <CoverageMeter pct={k.ozet.olgunluk} label="Olgunluk" fullAt={100} />
            <strong className="dui-num" data-testid="olgunluk">
              {fmtInt(k.ozet.acik)} / {fmtInt(k.ozet.toplam)} analiz açık
            </strong>
            {k.ozet.kismi > 0 && <span className="dui-card__sub">{fmtInt(k.ozet.kismi)} analiz kısmi veriyle (açık sayılmadı)</span>}
            {/* T12D: hesabı yazılmamış analiz "sütun eklenirse açılır" sayısına girmez (sunucu `hesap_yok`), ayrı söylenir */}
            {k.ozet.hesapYok > 0 && <span className="dui-card__sub">{fmtInt(k.ozet.hesapYok)} analizin hesabı bu sürümde yok (sütun var, analiz yok) — sütun eklemek açmaz</span>}
            {sonraki ? (
              <span className="dui-card__sub">
                Sıradaki adım: <strong>{sonraki.label}</strong> · {fmtInt(sonraki.analiz)} analiz, {fmtInt(sonraki.ekran)} ekran. ERP dökümüne sütun eklemek yeterli;
                sonraki içeri aktarmada tanınır.
              </span>
            ) : (
              <span className="dui-card__sub">Katalogdaki bütün sütunlar yüklü.</span>
            )}
            <span className="dui-card__sub">
              <Link className="dui-link" to="/iceri-aktar">
                Sütun ekleme rehberi
              </Link>
              {' · '}
              <Link className="dui-link" to="/analizler/veri-kapsami">
                Veri kapsamı ekranı
              </Link>
            </span>
          </div>
          <div className="dui-grid-3" role="list" aria-label="Adımlar">
            {k.adimlar.map((a) => (
              <div key={a.key} role="listitem" className="dui-card" data-state={a.durum}>
                <strong>
                  {a.no}. {a.baslik}
                </strong>
                <span className="dui-card__sub">{a.ozet}</span>
                {/* Tur 63-G: eksik sayısı rozetin dışında — rozet tek kelime kalır, dar kartta taşmaz */}
                <StatusBadge kind={ADIM_ROZET[a.durum]}>{ADIM_METNI[a.durum]}</StatusBadge>
                {a.eksik > 0 && <span className="dui-card__sub">{fmtInt(a.eksik)} eksik sütun</span>}
              </div>
            ))}
          </div>
          <FiltreliDataTable tablo="eksik_sutunlar" rows={k.eksik} columns={cols} rowKey={(c) => c.key} label="Eksik sütunlar" sayfaBoyu={20} minWidth={minTableWidth(cols)} empty={<NoticeCard kind="gercek-sifir" title="Eksik sütun yok" />} />
          <NoticeCard kind="bilgi" title="Alan adları örnektir">
            {k.erpNotu ?? 'ERP sürümüne ve özelleştirmeye göre değişir; ERP yöneticinizle teyit edin'}. Pano sütunu adından değil içeriğinden de tanır; tanımazsa İçeri aktar › Sütun eşleme’de elle eşlenir.
          </NoticeCard>
        </>
      ) : null}
    </div>
  )
}
