/**
 * Tur 7 · mesaj9 M9 (Risk yapısal türleri) + M10 (Özet ek). Hesap sunucuda (/api/analiz/risk-turleri, /api/analiz/ozet-ek);
 * burada yalnız çizim. Kurallar: türler ve para birimleri TOPLANMAZ; eksik veri "veri yok" (0 değil); kilitli analizler
 * KatalogKilidi ile (gereken sütun + ERP örnek adları + Veri yol haritası). Üst çubuk Risk sayacı bu türleri SAYMAZ
 * (KAPI kararı mesaj9 PUAN 2 + mesaj10 PUAN 1) — sayaç tanımı `veri.ts` `riskIslemSayilari`.
 */
import { tesisKirilimKolonu, tesisKirilimOku } from './tabloFiltreBag'
import { useApiGet } from '../../api/query'
import { Card, Chip, FactStrip, NoData, fmtAmount, fmtInt, fmtPct, fmtScaled, type Column } from '../../ui'
import { arr, num, obj, str } from './kapsam'
import { KatalogKilidi } from './kilit'

type Q = Record<string, string | number | string[] | undefined>

export interface Kilit {
  key: string
  baslik: string
  gereken: string
  sutun: string | null
  neden: string
}
const parseKilit = (k: Record<string, unknown>): Kilit => ({
  key: str(k.key) ?? '',
  baslik: str(k.baslik) ?? '',
  gereken: str(k.gereken) ?? '',
  sutun: str(k.sutun),
  neden: str(k.neden) ?? '',
})

// ── M9 Risk ─────────────────────────────────────────────────────────────────────────────────────────

export interface Tur {
  key: string
  baslik: string
  sayi: number | null
  birim: string
  alt: string
}
export interface RiskTurleri {
  turler: Tur[]
  yogun: { company_id: number | null; firma: string | null; grup: string | null; hhi: number | null; baskin: string | null; pay: number | null; ted: number | null; harcama: number | null; tesisKirilimi: Record<string, unknown>[] }[]
  /** `currency` ekranda ('—' = boş); `kaynakPb` sunucunun ham değeri (Excel satır anahtarı sunucuyla aynı olsun) */
  doviz: { tesisKirilimi: Record<string, unknown>[]; currency: string; kaynakPb: string | null; tutar: number | null; tutarTry: number | null; kurYok: number; siparis: number | null }[]
  kisi: { tesisKirilimi: Record<string, unknown>[]; firma: string | null; grup: string | null; rol: string; pay: number | null; siparis: number | null; kisi: string | null }[]
  oynak: { productId: number | null; urun: string | null; ted: string | null; cv: number | null; alim: number | null }[]
  kurallar: Record<string, string>
  kilitli: Kilit[]
}

const TUR_ADI: Record<string, string> = {
  yogunlasma: 'Yoğunlaşma',
  dovizli_taahhut: 'Dövizli açık taahhüt',
  kilit_kisi: 'Kilit kişi',
  oynak_tek_kaynak: 'Oynak tek kaynak',
}

export function parseRiskTurleri(raw: unknown): RiskTurleri | null {
  const o = obj(raw)
  const t = obj(o?.turler)
  if (!o || !t) return null
  const tur = (k: string) => obj(t[k]) ?? {}
  const y = tur('yogunlasma')
  const d = tur('dovizli_taahhut')
  const k = tur('kilit_kisi')
  const v = tur('oynak_tek_kaynak')
  const pb = arr(d.para_birimleri).map((p) => `${fmtScaled(num(p.tutar))?.value ?? '—'} ${fmtScaled(num(p.tutar))?.scale ?? ''} ${str(p.currency) ?? ''}`.replace(/\s+/g, ' ').trim())
  const alt: Record<string, string> = {
    yogunlasma: `HHI > ${fmtInt(num(y.esik)) ?? '—'}`,
    dovizli_taahhut: pb.length ? pb.join(' · ') : 'dövizli açık sipariş yok',
    kilit_kisi: `tek kişi > %${fmtInt(num(k.esik_pct)) ?? '—'}`,
    oynak_tek_kaynak: `fiyat oynaklığı > %${fmtInt(num(v.esik_pct)) ?? '—'}`,
  }
  return {
    turler: Object.keys(TUR_ADI).map((key) => {
      const x = tur(key)
      return { key, baslik: TUR_ADI[key] as string, sayi: x.veri_yok === true ? null : num(x.sayi), birim: str(x.birim) ?? '', alt: alt[key] ?? '' }
    }),
    yogun: arr(y.satirlar).map((r) => ({
      company_id: num(r.company_id),
      firma: str(r.company_name),
      grup: str(r.grup),
      hhi: num(r.hhi),
      tesisKirilimi: tesisKirilimOku(r.tesis_kirilimi),
      baskin: str(r.baskin_tedarikci),
      pay: num(r.en_buyuk_pay_pct),
      ted: num(r.tedarikci),
      harcama: num(r.harcama_try),
    })),
    doviz: arr(d.para_birimleri).map((p) => ({ tesisKirilimi: dovizTesisi(d.tesis_kirilimi, p.currency), currency: str(p.currency) ?? '—', kaynakPb: typeof p.currency === 'string' ? p.currency : null, tutar: num(p.tutar), tutarTry: num(p.tutar_try), kurYok: num(p.kur_yok) ?? 0, siparis: num(p.siparis) })),
    kisi: arr(k.satirlar).map((r) => ({ firma: str(r.company_name), grup: str(r.grup), rol: str(r.rol) === 'onaylayan' ? 'onaylayan' : 'talep eden', pay: num(r.pay_pct), siparis: num(r.siparis), kisi: str(r.kisi), tesisKirilimi: tesisKirilimOku(r.tesis_kirilimi) })),
    oynak: arr(v.satirlar).map((r) => ({ productId: num(r.product_id), urun: str(r.product_name), ted: str(r.supplier_name), cv: num(r.cv_pct), alim: num(r.alim) })),
    kurallar: Object.fromEntries(Object.keys(TUR_ADI).map((key) => [key, str(tur(key).kural) ?? ''])),
    kilitli: arr(o.kilitli).map(parseKilit),
  }
}

/** Türün sayısı: bilinmiyorsa "veri yok" (0 yazılmaz). Türler toplanmaz — toplam üreten fonksiyon YOK. */
export function turSayisi(t: Tur): string | null {
  return t.sayi === null ? null : `${fmtInt(t.sayi)} ${t.birim}`
}

const mono = (v: string | null) => v ?? <NoData />

/** Tur 77: dövizli taahhüt kırılımı para birimi başına gelir (`tutarlar`); satır o para biriminin tesislerini gösterir. Tutar toplanmaz. */
function dovizTesisi(kirilim: unknown, pb: unknown): Record<string, unknown>[] {
  const ad = str(pb)
  if (ad === null) return []
  return tesisKirilimOku(kirilim).flatMap((k) => {
    const t = obj(k.tutarlar)?.[ad]
    return t === undefined || t === null ? [] : [{ ...k, tutar: t, pb: ad }]
  })
}

export type YapisalSatir = {
  yogun: RiskTurleri['yogun'][number]
  doviz: RiskTurleri['doviz'][number]
  kisi: RiskTurleri['kisi'][number]
  oynak: RiskTurleri['oynak'][number]
}

/**
 * Yapısal türlerin liste sütunları (T10C: her tür Risk ekranında kendi sekmesi).
 * Sütunlar M9 çiziminden; sayılar toplanmaz, para birimleri ayrı; çekmeceyi çağıran açar.
 */
export function yapisalSutunlar(tesisAcik = false) {
  type Y = YapisalSatir['yogun']
  type D = YapisalSatir['doviz']
  type K = YapisalSatir['kisi']
  type O = YapisalSatir['oynak']
  const yogun: Column<Y>[] = [
    { key: 'kat', header: 'Kategori', cell: (x) => <span className="dui-truncate">{x.grup ?? '—'}</span>, width: 'minmax(140px,1.4fr)', phoneSlot: 'title' },
    { key: 'firma', header: 'Firma', cell: (x) => <span className="dui-truncate">{x.firma ?? '—'}</span>, width: 'minmax(140px,1.4fr)', priority: 2 },
    ...(tesisAcik
      ? [tesisKirilimKolonu<Y, Record<string, unknown>>((x) => x.tesisKirilimi, (k) => `HHI ${fmtInt(num(k.hhi)) ?? '—'} · ${fmtAmount(num(k.harcama_try), 'TL') ?? '—'}`)]
      : []),
    { key: 'hhi', header: 'HHI', tur: 'sayi', cell: (x) => mono(fmtInt(x.hhi)), sortValue: (x) => x.hhi, phoneSlot: 'value' },
    { key: 'baskin', header: 'Baskın ted.', info: 'Baskın tedarikçi', cell: (x) => <span className="dui-truncate">{x.baskin ?? '—'}</span>, width: 'minmax(160px,1.6fr)', priority: 2 },
    { key: 'pay', header: 'Payı', tur: 'sayi', cell: (x) => mono(fmtPct(x.pay)) },
    { key: 'ted', header: 'Tedarikçi', tur: 'sayi', cell: (x) => mono(fmtInt(x.ted)), priority: 3 },
    { key: 'harcama', header: 'Harcama', tur: 'tutar', cell: (x) => mono(fmtAmount(x.harcama, 'TL')), sortValue: (x) => x.harcama, phoneSlot: 'meta' },
  ]
  const doviz: Column<D>[] = [
    { key: 'pb', header: 'Para birimi', cell: (x) => x.currency, width: '110px', phoneSlot: 'title' },
    { key: 'tutar', header: 'Tutar', info: 'Kendi para biriminde (kur çevrilmez)', tur: 'tutar', cell: (x) => mono(fmtAmount(x.tutar, x.currency)), width: 'minmax(160px,1fr)', phoneSlot: 'value' },
    { key: 'try', header: 'TL karşılığı', tur: 'tutar', cell: (x) => mono(fmtAmount(x.tutarTry, 'TL')) },
    { key: 'kur', header: 'Kur yok', tur: 'sayi', cell: (x) => fmtInt(x.kurYok), priority: 2 },
    ...(tesisAcik ? [tesisKirilimKolonu<D, Record<string, unknown>>((x) => x.tesisKirilimi, (k) => `${fmtAmount(num(k.tutar), str(k.pb) ?? '') ?? 'veri yok'} · ${fmtInt(num(k.siparis)) ?? '—'} sipariş`)] : []),
    { key: 'sip', header: 'Sipariş', tur: 'sayi', cell: (x) => mono(fmtInt(x.siparis)), phoneSlot: 'meta' },
  ]
  const kisi: Column<K>[] = [
    { key: 'grup', header: 'Firma · kat.', info: 'Firma · kategori', cell: (x) => <span className="dui-truncate">{`${x.firma ?? '—'} · ${x.grup ?? '—'}`}</span>, width: 'minmax(220px,2fr)', phoneSlot: 'title' },
    { key: 'rol', header: 'Rol', cell: (x) => x.rol, width: '110px' },
    { key: 'pay', header: 'Pay', tur: 'sayi', cell: (x) => mono(fmtPct(x.pay)), sortValue: (x) => x.pay, phoneSlot: 'value' },
    { key: 'sip', header: 'Sipariş', tur: 'sayi', cell: (x) => mono(fmtInt(x.siparis)), phoneSlot: 'meta' },
    { key: 'kisi', header: 'Kişi', cell: (x) => x.kisi ?? <NoData>yalnız yönetici</NoData>, width: 'minmax(120px,1fr)', priority: 2 },
    ...(tesisAcik ? [tesisKirilimKolonu<K, Record<string, unknown>>((x) => x.tesisKirilimi, (k) => `${fmtPct(num(k.pay_pct)) ?? 'veri yok'} · ${fmtInt(num(k.siparis)) ?? '—'} sipariş`)] : []),
  ]
  const oynak: Column<O>[] = [
    { key: 'urun', header: 'Ürün', cell: (x) => <span className="dui-truncate">{x.urun ?? '—'}</span>, width: 'minmax(200px,2fr)', phoneSlot: 'title' },
    { key: 'ted', header: 'Tek tedarikçi', cell: (x) => <span className="dui-truncate">{x.ted ?? '—'}</span>, width: 'minmax(160px,1.5fr)', priority: 2 },
    { key: 'cv', header: 'Oynaklık', tur: 'sayi', cell: (x) => mono(fmtPct(x.cv)), sortValue: (x) => x.cv, phoneSlot: 'value' },
    { key: 'alim', header: 'Alım', tur: 'sayi', cell: (x) => mono(fmtInt(x.alim)), phoneSlot: 'meta' },
  ]
  return { yogun, doviz, kisi, oynak }
}

// ── M10 Özet ────────────────────────────────────────────────────────────────────────────────────────

export interface OzetEk {
  tam: { pct: number | null; tam: number | null; bilinen: number | null }
  // T13D: söz verilen teslim tarihi yüklüyse "zamanında" yarısı hesaplanır; yoksa null (kilit kartı gösterilir)
  zamaninda: { pct: number | null; zamaninda: number | null; degerlendirilen: number | null } | null
  acik: { toplam: number | null; kurYok: number; kovalar: { kova: string; tutar: number | null }[] }
  dovizli: { currency: string; tutar: number | null }[]
  kontrol: { durum: string; neden: string | null; pct: number | null; parcalar: { ad: string; tutar: number | null }[]; kurYok: number; tutarYok: number }
  tasarruf: { durum: string; neden: string | null; tl: number | null; kalem: number | null; doviz: { currency: string; tutar: number | null }[] }
  enflasyon: { degisim: number | null; endeks: number | null; urun: number | null }
  doviz: { pay: number | null; kurYok: number }
  kurSapmasi: number | null
  kilitli: Kilit[]
  kurallar: Record<string, string>
}

/** Kontrol parçalarının adı — Özet ve Yönetici › Kural dışı aynı sözlüğü kullanır */
export const PARCA_ADI: Record<string, string> = {
  teklifli_onayli: 'teklifli ∩ onaylı',
  yalniz_onayli: 'yalnız onaylı',
  yalniz_teklifli: 'yalnız teklifli',
  ikisi_yok: 'ikisi de yok',
  baglanamaz: 'teklif bağı sınanamadı',
  olasi: 'olası teklif (ne teklifli ne teklifsiz)',
}

export function parseOzetEk(raw: unknown): OzetEk | null {
  const o = obj(raw)
  if (!o || !obj(o.acik_taahhut)) return null
  const t = obj(obj(o.teslim)?.tam_teslim) ?? {}
  const z = obj(obj(o.teslim)?.zamaninda)
  const a = obj(o.acik_taahhut) ?? {}
  const k = obj(o.kontrol) ?? {}
  const s = obj(o.tasarruf) ?? {}
  const e = obj(o.enflasyon) ?? {}
  const d = obj(o.doviz) ?? {}
  const parca = obj(k.parcalar)
  return {
    tam: { pct: num(t.pct), tam: num(t.tam_kalem), bilinen: num(t.bilinen_kalem) },
    zamaninda: z ? { pct: num(z.pct), zamaninda: num(z.zamaninda_kalem), degerlendirilen: num(z.degerlendirilen_kalem) } : null,
    // "tarih yok" kovası da çizilir: kovaların toplamı başlık tutarını tutar (T8B B4)
    acik: {
      toplam: num(a.toplam_try),
      kurYok: num(a.kur_yok) ?? 0,
      kovalar: [...arr(a.kovalar), ...(obj(a.tarih_yok) ? [obj(a.tarih_yok)!] : [])].map((x) => ({ kova: str(x.kova) ?? '', tutar: num(x.tutar_try) })),
    },
    dovizli: arr(obj(o.dovizli_taahhut)?.para_birimleri).map((p) => ({ currency: str(p.currency) ?? '—', tutar: num(p.tutar) })),
    kontrol: {
      durum: str(k.durum) ?? 'veri_yok',
      neden: str(k.neden),
      pct: num(k.pct),
      parcalar: parca ? Object.keys(PARCA_ADI).map((ad) => ({ ad, tutar: num(obj(parca[ad])?.tutar_try) })) : [],
      kurYok: num(k.kur_yok) ?? 0,
      tutarYok: num(k.tutar_yok) ?? 0,
    },
    tasarruf: {
      durum: str(s.durum) ?? 'veri_yok',
      neden: str(s.neden),
      tl: num(obj(s.try)?.tutar),
      kalem: num(obj(s.try)?.kalem),
      doviz: arr(s.doviz).map((x) => ({ currency: str(x.currency) ?? '—', tutar: num(x.tutar) })),
    },
    enflasyon: { degisim: num(e.degisim_pct), endeks: num(e.endeks_son), urun: num(e.urun) },
    doviz: { pay: num(d.doviz_pay_pct), kurYok: num(d.kur_yok) ?? 0 },
    kurSapmasi: num(obj(o.kur_sapmasi)?.sayi),
    kilitli: arr(o.kilitli).map(parseKilit),
    kurallar: { acik: str(a.kural) ?? '', kontrol: str(k.kural) ?? '', tasarruf: str(s.kural) ?? '', enflasyon: str(e.kural) ?? '' },
  }
}

const olcekli = (v: number | null, birim: string) => {
  const s = fmtScaled(v)
  return s ? `${s.value}${s.scale ? ` ${s.scale}` : ''} ${birim}` : null
}

export function OzetEkBolumu({ query }: { query: Q }) {
  const q = useApiGet('/api/analiz/ozet-ek', { query })
  const v = q.data ? parseOzetEk(q.data) : null
  if (q.isError) return <NoData>özet ek göstergeleri alınamadı</NoData>
  if (!v) return null
  const kilit = (key: string) => v.kilitli.find((k) => k.key === key)
  const zamaninda = kilit('zamaninda')
  return (
    <div className="dui-grid-2 dui-doseme dui-doseme--2" data-testid="ozet-ek">
      <Card title="Kontrol altındaki harcama" right={<Chip label="teklif ∩ onay" />} gap="tight">
        {v.kontrol.durum === 'hesaplandi' ? (
          <>
            <span className="dui-metric__value" data-testid="ozet-kontrol">{fmtPct(v.kontrol.pct) ?? <NoData />}</span>
            {v.kontrol.parcalar.map((p) => (
              <FactStrip key={p.ad} label={PARCA_ADI[p.ad] ?? p.ad}>
                <span className="dui-num">{olcekli(p.tutar, 'TL') ?? <NoData />}</span>
              </FactStrip>
            ))}
            {v.kontrol.kurYok || v.kontrol.tutarYok ? (
              <span className="dui-card__sub" data-testid="ozet-kontrol-eksik">
                {[v.kontrol.kurYok ? `kur yok ${fmtInt(v.kontrol.kurYok)} kalem` : '', v.kontrol.tutarYok ? `tutar boş ${fmtInt(v.kontrol.tutarYok)} kalem` : '']
                  .filter(Boolean)
                  .join(' · ')}{' '}
                — paya girmedi
              </span>
            ) : null}
          </>
        ) : (
          // Tur 63-G: kart "veri yok" der, neden ALTINDA sarılan satırda (tek satırlık NoData karttan taşıyordu @768–1366)
          <>
            <NoData />
            {v.kontrol.neden && <span className="dui-card__sub">{v.kontrol.neden}</span>}
          </>
        )}
      </Card>
      <Card
        title="Teslim"
        right={<Chip label="kalem bazlı" />}
        gap="tight"
        info={v.zamaninda ? 'Tam ve zamanında ayrı ölçülür; tek sayıya birleştirilmez.' : 'OTIF bugün yarım: yalnız “tam” ölçülür. İkisi tek sayıya birleştirilmez.'}
      >
        <FactStrip label="Tam teslim">
          <span className="dui-num" data-testid="ozet-tam-teslim">{fmtPct(v.tam.pct) ?? <NoData>veri yok</NoData>}</span>{' '}
          <span className="dui-card__sub">{v.tam.tam !== null ? `${fmtInt(v.tam.tam)} / ${fmtInt(v.tam.bilinen)} kalem` : ''}</span>
        </FactStrip>
        {v.zamaninda && (
          <FactStrip label="Zamanında ve tam">
            <span className="dui-num" data-testid="ozet-zamaninda">{fmtPct(v.zamaninda.pct) ?? <NoData>veri yok</NoData>}</span>{' '}
            <span className="dui-card__sub">
              {v.zamaninda.degerlendirilen ? `${fmtInt(v.zamaninda.zamaninda)} / ${fmtInt(v.zamaninda.degerlendirilen)} kalem` : 'termini değerlendirilebilir kalem yok'}
            </span>
          </FactStrip>
        )}
        {zamaninda && (
          <KatalogKilidi sutun={zamaninda.sutun} size="metric" title={zamaninda.baslik} need={`${zamaninda.gereken} sütunu`}>
            {zamaninda.neden}
          </KatalogKilidi>
        )}
      </Card>
      <Card
        title="Açık taahhüt"
        right={<Chip label="TL · yaşa göre" />}
        gap="tight"
        info={v.dovizli.length ? `Dövizli ayrı: ${v.dovizli.map((d) => fmtAmount(d.tutar, d.currency) ?? '—').join(' · ')}` : 'Dövizli açık taahhüt yok'}
      >
        <span className="dui-metric__value" data-testid="ozet-acik-taahhut">{olcekli(v.acik.toplam, 'TL') ?? <NoData>veri yok</NoData>}</span>
        {v.acik.kovalar.map((k) => (
          <FactStrip key={k.kova} label={k.kova === 'tarih yok' ? 'tarih yok' : `${k.kova} gün`}>
            <span className="dui-num">{olcekli(k.tutar, 'TL') ?? <NoData />}</span>
          </FactStrip>
        ))}
        {/* istisna (mesaj18 kural 3): kur yok kalem varsa görünür; döviz notu (i) içinde */}
        {v.acik.kurYok ? <span className="dui-card__sub">{`kur yok ${fmtInt(v.acik.kurYok)} kalem`}</span> : null}
      </Card>
      <Card title="Ortalama teklife göre fark" right={<Chip label="teklif − sipariş" />} info="Ortalama teklif − sipariş fiyatı (rakip teklifli, siparişe bağlanan kalem)." gap="tight">
        {v.tasarruf.durum === 'hesaplandi' ? (
          <>
            <span className="dui-metric__value" data-testid="ozet-tasarruf">{olcekli(v.tasarruf.tl, 'TL') ?? <NoData>TL kalem yok</NoData>}</span>
            <span className="dui-card__sub">
              {v.tasarruf.kalem !== null ? `${fmtInt(v.tasarruf.kalem)} kalem, rakip teklifli` : ''}
              {v.tasarruf.doviz.length ? ` · dövizli ayrı: ${v.tasarruf.doviz.map((d) => fmtAmount(d.tutar, d.currency) ?? '—').join(' · ')}` : ''}
            </span>
          </>
        ) : (
          // Tur 63-G: kart "veri yok" der, neden ALTINDA sarılan satırda (tek satırlık NoData karttan taşıyordu @768–1366)
          <>
            <NoData />
            {v.tasarruf.neden && <span className="dui-card__sub">{v.tasarruf.neden}</span>}
          </>
        )}
      </Card>
      <Card
        title="Fiyat enflasyonu"
        right={<Chip label="aynı ürünler · TL zinciri" />}
        gap="tight"
        info={v.enflasyon.endeks !== null ? `sepet zincir endeksi ${fmtInt(v.enflasyon.endeks)} · ${fmtInt(v.enflasyon.urun)} ürün` : 'endeks kurulamadı'}
      >
        <span className="dui-metric__value" data-testid="ozet-enflasyon">{fmtPct(v.enflasyon.degisim, { signed: true }) ?? <NoData>veri yok</NoData>}</span>
      </Card>
      <Card
        title="Döviz maruziyeti"
        right={<Chip label="sipariş günü kuruyla" />}
        gap="tight"
        info={
          <>
            harcama dövizli{v.doviz.kurYok ? ` · kur yok ${fmtInt(v.doviz.kurYok)} kalem` : ''}
            {v.kurSapmasi !== null ? ` · kur sapması ${fmtInt(v.kurSapmasi)} kayıt (Bulgular)` : ' · kur sapması veri yok'}
          </>
        }
      >
        <span className="dui-metric__value" data-testid="ozet-doviz">{fmtPct(v.doviz.pay) ?? <NoData>veri yok</NoData>}</span>
      </Card>
      {v.kilitli
        .filter((k) => k.key !== 'zamaninda')
        .map((k) => (
          <KatalogKilidi key={k.key} sutun={k.sutun} title={k.baslik} need={`${k.gereken} sütunu`}>
            {k.neden}
          </KatalogKilidi>
        ))}
    </div>
  )
}
