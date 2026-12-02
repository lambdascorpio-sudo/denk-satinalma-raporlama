/**
 * Ürünler · 390 telefon (mesaj5 urunler-390): arama öncelikli kart listesi; tablo yok. Excel (Mesaj 40 H, Tur 52a ölçüm):
 * öteki listeler gibi "Eylemler" alt sayfasında — liste süzgeciyle aynı, seçim varsa Tümü / Seçili sorar. Kart: ad, kod · tedarikçi sayısı · ABC, en önemli tek rozet; sağda TL harcama ve pay.
 * Karta dokununca ürün çekmecesi tam ekran sayfa olarak açılır (DrawerHost telefonda PhonePage).
 * Veri aynı uçtan (`/api/products/`), sekmeler sunucuda.
 * Tablo filtresi (Mesaj 30): masaüstüyle AYNI katalog ve adres (`tf` URL'de) → telefonda "Filtre N" şeridi; `tf` yalnız
 * liste isteğine gider (karar cümlesi ve sekme sayıları Süzgeç'le kalır), sonuç satırı sunucunun `tablo_ozet`'i.
 */
import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApiGet } from '../../api/query'
import { AramaSiniriNotu, AramaUyarisi, aramaSiniriHatasi, aramaSiniriMetni, errorCode, errorText } from '../../components/ErrorBox'
import { useDrawerStack } from '../../drawer/drawerState'
import { useExcelEylemi } from '../../components/IndirmeBildirimi'
import { useDisaAktar } from '../../components/indirme'
import { useFilters } from '../../shell/filters'
import { ActionBar, Button, Chip, DecisionHeader, EmptyState, ErrorState, LockedPanel, NoticeCard, PageFrame, Segmented, SelectionBar, Skeleton, StatusBadge, TabloArama, TekSatirMetin, TouchRow, fmtAmount, fmtInt, fmtPct, kapsamMetni, useTabloArama } from '../../ui'
import { TelefonAraci, TelefonKapsam } from '../../ui/PageFrame'
import { useSecim } from '../secim/secimDeposu'
import { secimExcelUrl, useSecimEylemleri, useSeciminKaydetEylemi } from '../secim/SecimParcalari'
import { BosDurum, URUN_VARSAYILAN, URUN_YEREL, kararCumlesi, urunExportUrl, urunSekmeleri } from '../UrunlerPage'
import { FiltreliTablo, parseTabloOzeti } from '../../ui/TabloFiltre'
import {
  GORELI_EK,
  HAZIR_SETLER,
  degerYukleyici,
  katalogVarsayilani,
  katalogaYerelSutunlar,
  satirSayaci,
  useTabloAdresi,
  useTabloKatalogu,
} from '../satinalma/tabloFiltreBag'
import { parseUrunPage, parseUrunSekme, riskRozetleri, tekTedarikciMetni } from './veri'
import { TarihAraligiSecici, useUrunAraligi } from './TarihAraligi'

/** Tur 83: telefonda 20 kart (50 kart sayfayı 5 ekran uzatıyordu); "Sonraki 20 ürün (n / toplam)" sunucudan devamını getirir. */
const ADET = 20

export function UrunlerTelefon() {
  const [sp, setSp] = useSearchParams()
  const { apiQuery } = useFilters()
  const { open } = useDrawerStack()
  // Tur 64-A: ortak tablo araması — kartların üstünde yapışkan (masaüstüyle aynı `ara` adresi, sunucuda tüm ürünler)
  const arama = useTabloArama('ara', { gecerli: (q) => !aramaSiniriMetni(q) })
  const ara = arama.deger
  const sekme = parseUrunSekme(sp.get('sekme'))
  const [adet, setAdet] = useState(ADET)
  const katalogHam = useTabloKatalogu('urunler', apiQuery)
  const katalog = useMemo(() => (katalogHam ? katalogVarsayilani(katalogaYerelSutunlar(katalogHam, URUN_YEREL), URUN_VARSAYILAN) : null), [katalogHam])
  const adres = useTabloAdresi(katalog)
  const tf = katalog && adres.tf.length ? adres.tf : undefined
  const donem = useUrunAraligi()          // Tur 39 U2: masaüstüyle aynı adres (bas/bit) ve aynı kural

  function setParam(key: string, value: string | null) {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
      return next
    })
  }

  const query = useMemo(
    () => ({
      ...apiQuery,
      ...donem.sorgu,
      search: ara || undefined,
      sekme: sekme === 'tumu' ? undefined : sekme,
      tf,
      page: 1,
      page_size: adet,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [apiQuery, donem.sorgu.bas, donem.sorgu.bit, ara, sekme, adet, tf],
  )
  const q = useApiGet('/api/products/', { query })
  const d = q.data !== undefined ? parseUrunPage(q.data) : null
  const b = d?.basis ?? null
  const gorunenler = useMemo(() => (q.data !== undefined ? parseUrunPage(q.data).rows : []).map((r) => String(r.id)), [q.data])
  const secim = useSecim('urunler', { tur: 'urun', sayfaAdi: 'Ürünler', gorunenler })
  const secilenler = (d?.rows ?? []).filter((r) => secim.secili.has(String(r.id)))
  const tl = secilenler.filter((r) => r.spend !== null)
  const kaydet = useSeciminKaydetEylemi('urun', secim.ids)
  const eylemler = [...useSecimEylemleri({ sayfa: 'urunler', tur: 'urun', ids: secim.ids, hedef: 'urun', excel: secimExcelUrl('urun', secim.ids) }), kaydet.eylem]
  // Excel: liste isteğiyle aynı süzgeç (sayfalama hariç); seçim varsa Seçili yalnız kimliklerle
  const exportUrl = urunExportUrl({ ...apiQuery, ...donem.sorgu, search: ara || undefined, sekme: sekme === 'tumu' ? undefined : sekme, tf })
  const secimUrl = secim.ids.length ? urunExportUrl({}, secim.ids.map(Number)) : null
  const disaAktar = useDisaAktar({ secimSayisi: secim.ids.length, secimUrl, listeUrl: exportUrl, kisayol: false })
  const excelEylem = useExcelEylemi(disaAktar, {
    sayi: kapsamMetni(d?.total ?? null, 'ürün', 'şu anki süzgeçle'),
    secili: secim.ids.length,
    tumu: d?.total ?? null,
    listeUrl: exportUrl,
    testId: 'urun-excel',
  })
  const degistir = (id: string) => secim.ayarla(secim.secili.has(id) ? secim.ids.filter((x) => x !== id) : [...secim.ids, id])

  // kart listesi (tablo yok): telefonda filtre şeridi bunun üstünde, kartlar `tf`'li listeden
  const liste = (
    <>
      {aramaSiniriHatasi(q.error) ? (
        <AramaSiniriNotu error={q.error} />
      ) : q.isError ? (
        <ErrorState title="Ürünler alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
      ) : q.isPending ? (
        <Skeleton layout="satirlar" satir={6} label="Ürünler yükleniyor" />
      ) : d && d.rows.length === 0 && adres.filtreler.length > 0 ? (
        <EmptyState kind="suzgecle-bos" title="Bu filtrelerle ürün yok">Tablo filtresini gevşetin.</EmptyState>
      ) : d && d.rows.length === 0 ? (
        <BosDurum
          ara={ara}
          sekme={sekme}
          b={b}
          kapsamDisi={d?.kapsamDisi}
          onClear={() => {
            arama.temizle()
          }}
          onTumu={() => setParam('sekme', null)}
        />
      ) : (
        <div className="dui-touchlist" data-testid="urun-kartlari">
          {d?.rows.map((r) => {
            const rozet = riskRozetleri(r, (v) => fmtAmount(v) ?? String(v))[0]
            return (
              <TouchRow
                key={r.id}
                primary={r.name}
                secondary={[r.code, r.suppliers !== null ? `${fmtInt(r.suppliers)} tedarikçi` : null, r.abc].filter(Boolean).join(' · ')}
                meta={
                  rozet ? (
                    rozet.kind === 'firsat' ? (
                      <Chip icon="tag" label={rozet.text} />
                    ) : (
                      <StatusBadge kind={rozet.kind}>{rozet.text}</StatusBadge>
                    )
                  ) : (
                    (tekTedarikciMetni(r) ?? undefined)
                  )
                }
                value={r.spend !== null ? fmtAmount(r.spend) : 'kur yok'}
                unit={r.share !== null ? `TL · ${fmtPct(r.share)}` : 'TL'}
                onOpen={() => open({ kind: 'urun', id: r.id })}
                selected={secim.secili.has(String(r.id))}
                selecting={secim.ids.length > 0}
                onSelect={() => degistir(String(r.id))}
              />
            )
          })}
        </div>
      )}
      {d && d.total !== null && d.rows.length < d.total && (
        <Button
          onClick={() => setAdet((n) => n + ADET)}
        >{`Sonraki ${fmtInt(Math.min(ADET, d.total - d.rows.length))} ürün (${fmtInt(d.rows.length)} / ${fmtInt(d.total)})`}</Button>
      )}
    </>
  )

  return (
    // Tur 86 (Kalemler düzeni): tek şerit (arama · Filtre · ⋯) + tek karar satırı. Ürün görünümü Filtre'de, dönem ve Excel ⋯ içinde;
    // seçili görünüm ve dönem etiket satırında görünür. Ad (h1) içerikte: karar cümlesi ya da arama sonucu sayısı.
    <PageFrame
      density="liste"
      kabuk={false}
      className="page dui-listpage dui-ritim"
      eylemler={<ActionBar eylemler={{ excel: excelEylem }} label="Ürün eylemleri" />}
    >
      <Segmented
        label="Ürün görünümü"
        value={sekme}
        onChange={(k) => setParam('sekme', k === 'tumu' ? null : k)}
        options={urunSekmeleri(d).map((t) => ({ value: t.key, label: t.label }))}
      />
      <TelefonAraci>
        <TarihAraligiSecici aralik={donem.aralik} yil={donem.yil} onChange={donem.ayarla} />
      </TelefonAraci>
      {donem.etiket && <TelefonKapsam>{donem.etiket}</TelefonKapsam>}
      {ara ? (
        <h1 id="sayfa-baslik" className="dui-touchlist__label">
          {d ? `${fmtInt(d.total) ?? '—'} ürün · görünen sütunlarda` : 'Aranıyor'}
        </h1>
      ) : (
        <DecisionHeader
          title="Ürünler"
          parts={b ? kisaCumle(kararCumlesi(b)) : []}
          status={q.isPending ? <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" /> : undefined}
        />
      )}
      <TabloArama arama={arama} etiket="Ürünlerde ara" yer="Ürün adı ya da kodu" yerKisa="Ürün adı ya da kodu" testId="urun-ara-telefon" ek={<AramaUyarisi q={arama.taslak} />}>
      {katalog ? (
        <FiltreliTablo
          katalog={katalog}
          filtreler={adres.filtreler}
          onFiltreler={adres.setFiltreler}
          sutunlar={adres.sutunlar}
          onSutunlar={adres.setSutunlar}
          degerYukle={degerYukleyici('urunler', apiQuery, donem.sorgu)}
          ozet={q.data !== undefined ? parseTabloOzeti((q.data as { tablo_ozet?: unknown } | null)?.tablo_ozet) : null}
          ozetBekliyor={q.isFetching}
          hazirSetler={HAZIR_SETLER}
          goreliEk={GORELI_EK}
          terfi={adres.terfi}
          terfiNotu={adres.terfiNotu}
          indir={adres.indir}
          birakilincaSay={satirSayaci('/api/products/', { ...query, tf: undefined })}
        >
          {() => liste}
        </FiltreliTablo>
      ) : (
        liste
      )}
      </TabloArama>
      {b && b.sayilar.categoryPct === 0 && (
        <LockedPanel need="Malzeme grubu sütunu" inline>
          {/* Tur 63-G2: tek satır, tamamı (i) ipucunda (telefonda 2 satıra sarılıyordu) */}
          <TekSatirMetin baslik="Kategori listesi">Kategoriye göre liste kapalı; yükleme masaüstünde yapılır.</TekSatirMetin>
        </LockedPanel>
      )}
      {b && b.sayilar.unitPct === 0 && (
        <NoticeCard kind="kismi" title="Birim bilinmiyor">
          Fiyatlar birim olmadan gösterilir; ürünler arası fiyat karşılaştırması yapılmaz.
        </NoticeCard>
      )}
      {b && (b.sayilar.missingRate ?? 0) > 0 && (
        <NoticeCard kind="kismi" title={`${fmtInt(b.sayilar.missingRate)} kalemde kur yok`}>
          Bu kalemler TL toplamına girmedi.
        </NoticeCard>
      )}
      {secim.ids.length > 0 ? (
        <SelectionBar
          compact
          count={secim.ids.length}
          unit="ürün"
          summary={`${tl.length ? `${fmtAmount(tl.reduce((n, r) => n + (r.spend ?? 0), 0))} TL` : 'harcama veri yok'}${secim.gizli > 0 ? ` · ${fmtInt(secim.gizli)}’i bu listede görünmüyor` : ''}`}
          actions={eylemler}
          onClear={secim.temizle}
        />
      ) : (
        <p className="dui-freshness">Kartı uzun basarak seçin; sonra dokunarak ekleyin. Karşılaştır 2–6 ürün.</p>
      )}
      {kaydet.diyalog}
    </PageFrame>
  )
}

/** Telefonda karar cümlesinin yalnız ilk cümlesi (A sınıfı + tek kaynak); fiyat ve fırsat kartlarda/ürün sayfasında. */
function kisaCumle(parts: ReturnType<typeof kararCumlesi>): ReturnType<typeof kararCumlesi> {
  const i = parts.indexOf('. ')
  return i < 0 ? parts : [...parts.slice(0, i), '.']
}
