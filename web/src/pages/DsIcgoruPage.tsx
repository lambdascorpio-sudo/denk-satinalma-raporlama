import { InsightBlock, NoticeCard, PageFrame, type InsightRow } from '../ui'

/**
 * Tasarım sistemi örneği: InsightBlock hâlleri (mesaj6 ds-icgoru-blogu). UYDURMA veri — gezinmede yok, yalnız
 * yönetici adresle açar. Sunucu içgörü motoru bağlanınca çekmecelerde gerçek satırlar gelir; bu sayfa bileşen provasıdır.
 */
const DORT: InsightRow[] = [
  {
    key: 'onceki-alim',
    tone: 'kotu',
    sentence: 'Önceki alıma göre %49,2 pahalı.',
    value: 0.7,
    unit: 'Mn TL fazla ödeme',
    impact_try: 700_000,
    ratio: 1.492,
    basis: 'fark × miktar × kur · önceki alım 11.02.2026 · aynı ürün kodu, aynı para birimi',
    coverage: 46,
    status: 'hesaplandi',
    action: { label: 'Kanıtı aç', href: '/siparisler' },
  },
  {
    key: 'olagan',
    tone: 'iyi',
    sentence: 'Fiyat olağan aralıkta.',
    value: 1.3,
    unit: 'medyana oran',
    impact_try: null,
    ratio: 1.3,
    basis: 'kural: 1/3×–3× medyan',
    status: 'hesaplandi',
  },
  {
    key: 'en-ucuz',
    tone: 'notr',
    sentence: 'Kazanan / en ucuz teklif',
    value: null,
    unit: null,
    impact_try: null,
    ratio: null,
    basis: 'teklif bağlantısı',
    coverage: 'kalemlerin %32’si bağlı',
    status: 'hesaplanamaz',
    reason: 'kalem hiçbir teklife bağlanmadı',
  },
  {
    key: 'firma-paylari',
    tone: 'notr',
    sentence: 'Firma payları',
    value: null,
    unit: null,
    impact_try: null,
    ratio: null,
    basis: 'dönem (7 ay)',
    status: 'hesaplandi',
    reason: 'bu dönemde firmanın kaydı yok',
  },
  {
    key: 'gecikme',
    tone: 'notr',
    sentence: 'Gecikme günü',
    value: null,
    unit: null,
    impact_try: null,
    ratio: null,
    basis: '',
    status: 'kilitli',
    column: 'Söz verilen teslim tarihi',
    action: { label: 'Veri yol haritası', href: '/analizler/veri-kapsami' },
  },
]

const YEDI: InsightRow[] = [
  ...DORT.slice(0, 2),
  { key: 'b3', tone: 'bilgi', sentence: 'Son 3 alımın ortalaması 412,50 TL.', value: 412.5, unit: 'TL / adet', impact_try: null, ratio: null, basis: 'son 3 alım · aynı para birimi', status: 'hesaplandi' },
  { key: 'b4', tone: 'dikkat', sentence: 'Teslim 18 gün gecikmeli.', value: 18, unit: 'gün', impact_try: null, ratio: null, basis: 'söz verilen → stok girişi', status: 'hesaplandi' },
  { key: 'b5', tone: 'notr', sentence: 'Aynı kod 3 firmada alınıyor.', value: 3, unit: 'firma', impact_try: null, ratio: null, basis: 'dönem (7 ay)', status: 'hesaplandi' },
  { key: 'b6', tone: 'iyi', sentence: 'Fatura tutarı siparişle tutarlı.', value: 0, unit: 'TL fark', impact_try: 0, ratio: null, basis: 'fatura − sipariş · gerçek sıfır', status: 'hesaplandi' },
  ...DORT.slice(2, 3),
  ...DORT.slice(4),
]

const fmt = (r: InsightRow) => {
  if (r.value === null) return null
  if (r.key === 'onceki-alim') return '+0,70 Mn'
  if (r.key === 'olagan') return '1,3×'
  return new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 }).format(r.value)
}

export function DsIcgoruPage() {
  return (
    <main className="dui-main" id="dui-main">
      <PageFrame density="belge" olc={false} className="page" baslik="Tasarım örneği · İçgörü bloğu">
        <NoticeCard kind="bilgi" title="Uydurma veri — gerçek kayıt değil">
          Bu sayfa yalnız bileşen hâllerini gösterir; sayılar örnektir. Gezinmede yer almaz.
        </NoticeCard>
        <div className="dui-grid-2">
          <div>
            <h2>Açık tema · 5 satır: hesaplandı · hesaplanamaz · veri yok · kilitli</h2>
            <InsightBlock rows={DORT} sub="sunucu sırası" formatValue={fmt} />
          </div>
          <div data-tema="koyu" className="dui-theme-zone">
            <h2>Koyu tema</h2>
            <InsightBlock rows={DORT} sub="sunucu sırası" formatValue={fmt} />
          </div>
          <div>
            <h2>En çok 5 görünür + Tümü (8 satır)</h2>
            <InsightBlock rows={YEDI} sub="sunucu sırası" formatValue={fmt} />
          </div>
          <div>
            <h2>Veri yok</h2>
            <InsightBlock rows={[]} />
          </div>
        </div>
      </PageFrame>
    </main>
  )
}
