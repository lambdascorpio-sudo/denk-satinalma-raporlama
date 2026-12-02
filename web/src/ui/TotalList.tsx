import { useEffect, useRef, useState, type ReactNode } from 'react'
import { DataTable, type Column } from './DataTable'
import { Button, EntityLink } from './Controls'
import { Icon } from './Icon'
import { SectionHead } from './SectionHead'
import { NoData } from './StatusBadge'
import { fmtInt } from './format'
import { FiltreliTablo, useIstemciTabloFiltresi, type IstemciFiltreSutunu } from './TabloFiltre'
import { formatTf, type SutunTuru } from './tabloKurali'

/** Önizleme satır sayısı (Mesaj 25: Özet ilk 5) ve sekme kipinde bir yüklemede eklenen satır. */
export const ONIZLEME_SATIR = 5
export const SAYFA_SATIR = 20

/**
 * Toplamlı liste (Mesaj 25): başlıkta GERÇEK toplam ("5 / 200"); sessiz kesme yok.
 * - `onizleme`: ilk N satır + "Tümü · <sekme>" (ilgili sekmeye geçer).
 * - `sekme`: kaydırma tablonun İÇİNDE; sona yaklaşınca 20 satır daha — eldekiler bitince `onLoadMore` (sunucudan sonraki
 *   sayfa). Sonda "N / N · listenin sonu" + "Tümünü göster ↗" (aynı süzgeçle liste sayfası).
 * `total` null = toplam bilinmiyor → "veri yok" (uydurulmaz). Tablo K7 kuralıyla (genişlik duyarlı) çizilir.
 */
export function TotalList<T>({
  title,
  info,
  label,
  rows,
  total,
  columns,
  rowKey,
  mode,
  tabLabel,
  previewCount = ONIZLEME_SATIR,
  pageSize = SAYFA_SATIR,
  onAll,
  onShowAll,
  onLoadMore,
  loading,
  onOpen,
  openLabel,
  height = 480,
  fitWidth,
  empty,
  sarmal,
  filtreAyagi,
}: {
  title: ReactNode
  info?: ReactNode
  /** tablonun erişilebilir adı */
  label: string
  /** eldeki satırlar (sunucudan sayfalı geliyorsa şimdiye kadar yüklenenler) */
  rows: readonly T[]
  /** gerçek toplam; null = bilinmiyor */
  total: number | null
  columns: Column<T>[]
  rowKey: (row: T) => string
  mode: 'onizleme' | 'sekme'
  /** listenin tam hâlinin olduğu sekmenin adı ("Tümü · <sekme>", "Tümünü göster · <sekme>") */
  tabLabel: string
  previewCount?: number
  pageSize?: number
  /** önizlemede "Tümü · <sekme>": ilgili sekmeye geç */
  onAll?: () => void
  /** sekme kipinin sonunda "Tümünü göster ↗": liste sayfası (aynı süzgeç) */
  onShowAll?: () => void
  /** eldeki satırlar bitti, toplam daha büyük: sonraki sayfayı iste */
  onLoadMore?: () => void
  loading?: boolean
  onOpen?: (row: T) => void
  openLabel?: string
  /** sekme kipinde tablonun en çok yüksekliği (px) */
  height?: number
  fitWidth?: number
  empty?: ReactNode
  /** tablo filtresi katmanı (FiltreliTotalList): tabloyu başlık ekiyle saran çizici */
  sarmal?: (tablo: (h?: { basEki: (key: string) => ReactNode; basSinifi: (key: string) => string | undefined }) => ReactNode) => ReactNode
  /** filtre etkin: ayak "N / M gösteriliyor · Daha fazla · k · Tümü · <liste>, filtreyle" */
  filtreAyagi?: { bekliyor?: boolean; onTumu?: () => void; tumuEtiketi?: string; filtreyle?: boolean }
}) {
  const [adet, setAdet] = useState(pageSize)
  const istendi = useRef(false)
  /** Tur 61-H: tabloyu taşıyan kap daha aşağı kaydırılamıyor (DataTable ölçer) → ayakta "Sonraki N yükle" */
  const [kayamaz, setKayamaz] = useState(false)
  // Sunucudan yeni satır geldi (istenmişti): görünen sayı kendiliğinden ilerler.
  useEffect(() => {
    if (istendi.current && rows.length > adet) {
      istendi.current = false
      setAdet((a) => Math.min(rows.length, a + pageSize))
    }
  }, [rows.length, adet, pageSize])

  const onizleme = mode === 'onizleme'
  const gorunen = Math.min(rows.length, onizleme ? previewCount : adet)
  const dahaVar = total === null ? false : rows.length < total
  const son = gorunen >= rows.length && !dahaVar && !loading

  function ilerle() {
    if (onizleme) return
    if (adet < rows.length) setAdet((a) => Math.min(rows.length, a + pageSize))
    else if (dahaVar && onLoadMore && !loading && !istendi.current) {
      istendi.current = true
      onLoadMore()
    }
  }

  // Tur 61-G: "kısa içerik → kendiliğinden ilerle" burada ÖLÇÜLMEZ. Eskiden tablo kökünün kendi taşması ölçülüyordu
  // (scrollHeight ≤ clientHeight); Mesaj 40 sayfa kipinde kök hiç dikey kaymadığından koşul tarayıcıda HER ZAMAN doğruydu
  // → her çizimde sonraki sayfa: "20 / 47" kendiliğinden 40 → 47. Kaydırılamayan kap kararı artık DataTable'da
  // (`onNearEnd`): tablonun sonu görünür VE kaydıran kap daha aşağı inemiyorsa.

  const sayi = (
    <>
      {fmtInt(gorunen)} / {total === null ? <NoData /> : fmtInt(total)}
    </>
  )
  const satirlar = rows.slice(0, gorunen)
  const rowH = 36
  return (
    <section className={`dui-tlist dui-tlist--${mode}`}>
      <SectionHead title={title} count={sayi} info={info} infoLabel={`${label}: açıklama`} />
      {(sarmal ?? ((t) => t()))((h) => (
        <DataTable
          rows={satirlar}
          columns={columns}
          rowKey={rowKey}
          label={label}
          onOpen={onOpen}
          openLabel={openLabel}
          fit
          fitWidth={fitWidth}
          height={onizleme ? (satirlar.length + 1) * rowH * 2 + 2 : height}
          className={onizleme ? undefined : 'dui-tlist__scroll'}
          onNearEnd={onizleme ? undefined : ilerle}
          onKayamaz={onizleme ? undefined : setKayamaz}
          empty={empty}
          headerExtra={h?.basEki}
          headerClass={h?.basSinifi}
        />
      ))}
      {filtreAyagi ? (
        <FiltreAyagi gorunen={gorunen} toplam={rows.length} adim={pageSize} {...filtreAyagi} onDaha={() => setAdet((a) => Math.min(rows.length, a + pageSize))} />
      ) : onizleme
        ? onAll &&
          rows.length > 0 && (
            <div className="dui-tlist__foot">
              <EntityLink onOpen={onAll}>{`Tümü · ${tabLabel}`}</EntityLink>
            </div>
          )
        : rows.length > 0 && (
            <div className="dui-tlist__foot" role="status">
              {loading ? (
                <span className="dui-tlist__yukleniyor">
                  <Icon name="loader-circle" size={13} />
                  <span className="dui-num">{`${fmtInt(rows.length + 1)}–${fmtInt(Math.min(rows.length + pageSize, total ?? rows.length + pageSize))} yükleniyor`}</span>
                </span>
              ) : son ? (
                <>
                  <span className="dui-num">{`${fmtInt(gorunen)} / ${total === null ? fmtInt(gorunen) : fmtInt(total)} · listenin sonu`}</span>
                  {onShowAll && (
                    <EntityLink onOpen={onShowAll}>
                      {`Tümünü göster · ${tabLabel}`} <Icon name="arrow-up-right" size={13} />
                    </EntityLink>
                  )}
                </>
              ) : kayamaz ? (
                // Tur 61-H: kaydırılamayan kapta (yükleme yalnız kullanıcı kaydırmasıyla) liste "20 / 47"de çıkışsız kalmaz
                <Button variant="ghost" onClick={ilerle}>{`Sonraki ${fmtInt(Math.min(pageSize, (total ?? rows.length) - gorunen))} yükle`}</Button>
              ) : null}
            </div>
          )}
    </section>
  )
}

function FiltreAyagi({
  gorunen,
  toplam,
  adim,
  bekliyor,
  onTumu,
  tumuEtiketi,
  filtreyle,
  onDaha,
}: {
  gorunen: number
  toplam: number
  adim: number
  bekliyor?: boolean
  onTumu?: () => void
  tumuEtiketi?: string
  filtreyle?: boolean
  onDaha: () => void
}) {
  const kalan = toplam - gorunen
  return (
    <div className="dui-tlist__foot" role="status">
      {bekliyor ? (
        <span className="dui-tlist__yukleniyor">
          <Icon name="loader-circle" size={13} />
          <span>Listenin tümü yükleniyor</span>
        </span>
      ) : (
        <>
          <span className="dui-num">{`${fmtInt(gorunen)} / ${fmtInt(toplam)} gösteriliyor`}</span>
          {kalan > 0 && (
            <Button variant="ghost" onClick={onDaha}>
              {`Daha fazla · ${fmtInt(Math.min(adim, kalan))}`}
            </Button>
          )}
        </>
      )}
      {onTumu && (
        <EntityLink onOpen={onTumu}>
          {`Tümü · ${tumuEtiketi ?? ''}${filtreyle ? ', filtreyle' : ''}`} <Icon name="arrow-up-right" size={13} />
        </EntityLink>
      )}
    </div>
  )
}

/** Sütun başına filtre tanımı: tür + değer okuyucu (yoksa sütunun `sortValue`/`text`'i) + liste sayfasındaki karşılığı. */
export interface TotalListSutunFiltresi<T> {
  tur: SutunTuru
  deger?: (row: T) => unknown
  kurYok?: (row: T) => boolean
  etiketler?: Readonly<Record<string, string>>
  /** "Tümü" ile filtre taşınırken liste sayfasındaki sütun anahtarı; yoksa bu sütunun filtresi taşınmaz */
  liste?: string
}

export interface TotalListFiltresi<T> {
  /** sütun anahtarı → filtre tanımı; tanımsız sütun sütun seçicide görünür ama filtrelenmez */
  sutunlar: Readonly<Record<string, TotalListSutunFiltresi<T>>>
  /** sayfalı liste: kalan sayfaları yükle (filtre ve değer listesi listenin TAMAMINDA çalışır) */
  tumunuYukle?: () => void
  /** göreli tarih referansı (veri tarihi) */
  ref?: string
  /** sonuç satırı toplamı: para sütununun anahtarı */
  toplamSutunu?: string
  /** tutarı olmayan tabloda toplam yerine yazılan metin */
  toplamMetni?: string
  /** "Tümü · <liste>, filtreyle": filtre liste sayfasının anahtarlarıyla (`tf`) taşınır */
  onTumu?: (tf: string[]) => void
  /** "Tümü · " sonrası yer adı (ör. "Liste sayfasında") */
  tumuEtiketi?: string
}

/**
 * Toplamlı liste + tablo filtresi (Mesaj 30 karar 11, kompakt): başlık hunisi, "Bu tablo" şeridi, sütun seçici. Filtre
 * ve değer listesi eldeki ilk 20'de DEĞİL listenin tamamında çalışır ("20 / 37 gösteriliyor · Daha fazla 17"); kural
 * istemci tarafı tek kural (`tabloKurali`, sunucu `tablo_filtre` ile aynı anlam). "Tümü" filtreyi liste sayfasına taşır.
 */
export function FiltreliTotalList<T>({ filtre, ...p }: Parameters<typeof TotalList<T>>[0] & { filtre: TotalListFiltresi<T> }) {
  const sutunlar: IstemciFiltreSutunu<T>[] = p.columns.map((c) => {
    const f = filtre.sutunlar[c.key]
    const yedek = c.sortValue ?? c.text
    return {
      anahtar: c.key,
      ad: c.header || c.key,
      tur: f?.tur ?? 'metin',
      filtrelenir: !!f && !!(f.deger ?? yedek),
      deger: (r: T) => (f?.deger ?? yedek)?.(r),
      ...(f?.kurYok ? { kurYok: f.kurYok } : {}),
      ...(f?.etiketler ? { etiketler: f.etiketler } : {}),
    }
  })
  const yukleyici = filtre.tumunuYukle ?? p.onLoadMore
  // Kalanı yükleyecek yol yoksa (sunucu ilk N'i verir) süzme gelen satırlarda — sonuç satırının kuralı bunu AÇIKÇA yazar
  const eksik = p.total !== null && p.rows.length < p.total
  const tamYuklu = !eksik || !yukleyici
  const tf = useIstemciTabloFiltresi({
    kural:
      eksik && !yukleyici
        ? `satır = tablo filtresi uygulanmış; süzme yalnız gelen ${fmtInt(p.rows.length)} satırda (listenin tamamı ${fmtInt(p.total)})`
        : undefined,
    tablo: p.label,
    rows: p.rows,
    sutunlar,
    tamYuklu,
    tumunuYukle: yukleyici,
    ref: filtre.ref,
    toplamSatir: p.total,
    toplamSutunu: filtre.toplamSutunu,
    toplamMetni: filtre.toplamMetni,
  })
  const aktif = tf.filtreler.length > 0
  const kolonlar = tf.gorunen.map((k) => p.columns.find((c) => c.key === k)).filter((c): c is NonNullable<typeof c> => !!c)
  const tasinan = tf.filtreler.flatMap((f) => {
    const hedef = filtre.sutunlar[f.anahtar]?.liste
    return hedef ? [formatTf({ ...f, anahtar: hedef })] : []
  })
  const onTumu = filtre.onTumu
  return (
    <TotalList
      {...p}
      rows={aktif ? tf.suzulmus : p.rows}
      total={aktif ? (tf.bekliyor ? null : tf.suzulmus.length) : p.total}
      columns={kolonlar}
      mode="sekme"
      onLoadMore={aktif ? undefined : p.onLoadMore}
      loading={aktif ? false : p.loading}
      sarmal={(tablo) => (
        <div className="dui-tf-kucuk">
          <FiltreliTablo {...tf.denetim}>{tablo}</FiltreliTablo>
        </div>
      )}
      filtreAyagi={
        aktif
          ? { bekliyor: tf.bekliyor, ...(onTumu ? { onTumu: () => onTumu(tasinan), tumuEtiketi: filtre.tumuEtiketi ?? p.tabLabel, filtreyle: tasinan.length > 0 } : {}) }
          : undefined
      }
    />
  )
}
