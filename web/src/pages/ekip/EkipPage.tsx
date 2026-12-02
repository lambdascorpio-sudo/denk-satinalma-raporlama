/**
 * Ekip (Tur 31-B · Mesaj 21 · m21-ekip / m21-durumlar 1-2 / m21-820-390). Adres: /ekip?rol=satinalmaci|talepci|onayci&kisi=<kisi_id>
 * Analiz grubunda Analizler · Ekip · Raporlar; kısayol g e (Shell). Sayfa başlığı yok (önceki karar).
 *
 * ARAYÜZDE HESAP YOK: medyan, medyan konumu, az veri, ekip eşiği, kapsam uyarısı, portföy farkı, en uzun kademe,
 * kişi izni hep `GET /api/ekip/ozet` · `/onay-zinciri` alanlarından (docs/EKIP-API.md). Arayüz yalnız biçimler ve sıralar.
 * Sıra numarası / madalya / kırmızı-yeşil yok; renk yalnız istisnada (turuncu: kapsam < eşik, en uzun kademe, uzun bekleyen).
 */
import { ayarYolu } from '../ayarlar/yonlendirme'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { useMemo, useState } from 'react'
import { MQ_PHONE, TelefonSecici, useMedia } from '../../ui'
import { TelefonAraci } from '../../ui/PageFrame'
import { Link, useSearchParams } from 'react-router'
import { ApiError } from '../../api/client'
import { useApiGet } from '../../api/query'
import { useMe } from '../../auth/session'
import { SATINALMACI_ADI_KAPALI, useSatinalmaciAdiKapali } from '../../auth/yetki'
import { errorText } from '../../components/ErrorBox'
import { useFilters } from '../../shell/filters'
import {
  Bilgi,
  Card,
  Chip,
  EmptyState,
  EntityLink,
  ErrorState,
  Fact,
  FactStrip,
  Input,
  LineChart,
  Metric,
  NoData,
  NoticeCard,
  PageFrame,
  RefMark,
  SERIES_MAX,
  SectionHead,
  SeriesLegend,
  Skeleton,
  Tabs,
  Sparkline,
  StageChain,
  StatusBadge,
  fmtAmount,
  fmtInt,
  fmtOne,
  katla,
  minTableWidth,
  seriesByRank,
  type Column,
  type LineSeries,
} from '../../ui'
import { KisiCekmece } from './KisiCekmece'
import {
  KONUM_ETIKETI,
  ROLLER,
  ROL_ADI,
  ROL_HACIM,
  birimEki,
  kapsamMetni,
  kpiMetni,
  rolOku,
  seritMedyani,
  type EkipOzeti,
  type KisiSatiri,
  type KpiTanim,
  type OnayZinciri,
  type Rol,
} from './ekipVeri'

export function EkipPage() {
  const [sp, setSp] = useSearchParams()
  // Tur 61-H (DOGRULAMA-61B Ş2): rolde "Satınalmacı adlarını görür" kapalıysa sunucu Satınalmacı rolünün kişi uçlarını 403 +
  // neden verir (Tur 53-P6: sessiz boş liste yok). Ekip yine açılır: varsayılan Talepçi, Satınalmacı sekmesi kilitli + neden,
  // o uç ÇAĞRILMAZ. Oturum bilgisi yoksa (test) açık sayılır — sunucu karar verir.
  const adKilidi = useSatinalmaciAdiKapali()
  const varsayilan: Rol = adKilidi ? 'talepci' : 'satinalmaci'
  const rol = rolOku(sp.get('rol'), varsayilan)
  const rolParam = (r: Rol) => (r === varsayilan ? null : r)
  const kisiId = sp.get('kisi')
  const { apiQuery } = useFilters()
  const me = useMe()
  const yonetici = me.data?.role === 'admin'
  const q = useApiGet('/api/ekip/ozet', { query: { ...apiQuery, rol } }, { enabled: !(adKilidi && rol === 'satinalmaci') })
  const o = q.data
  const zincirQ = useApiGet('/api/ekip/onay-zinciri', { query: { year: apiQuery.year, company_id: apiQuery.company_id } }, { enabled: rol === 'onayci' && o?.veri_var === true })
  const [ara, setAra] = useState('')

  const setParam = (k: string, v: string | null) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev)
      if (v === null) n.delete(k)
      else n.set(k, v)
      if (k === 'rol') n.delete('kisi')
      return n
    })

  const yetkiYok = q.error instanceof ApiError && q.error.status === 403
  // eski /me (anahtar listesi yok) ya da oturum içinde değişen rol: sunucunun nedeni aynı kilide düşer
  const adKapali = rol === 'satinalmaci' && (adKilidi || (yetkiYok && q.error?.message === SATINALMACI_ADI_KAPALI))

  // Tur 86: telefonda rol seçici tek satır; kişi arama ve eşleme ⋯ içinde
  const telefon = useMedia(MQ_PHONE)
  const rolSatiri = (
    <div className="dui-ekip-rol" data-testid="rol-satiri">
      <Bilgi label="Tek bir göstergeyle değerlendirmeyin" title="Tek bir göstergeyle değerlendirmeyin">
        {o?.goodhart ?? 'Kısa süre, yüksek tasarruf ya da az gecikme tek başına iyi iş anlamına gelmez; göstergeleri birlikte okuyun.'}
      </Bilgi>
      <span className="dui-ekip-rol__bos" />
      {o?.kisi_izni && o.kisiler.length > 0 && <Input icon="search" label="Kişi ara" placeholder="Kişi ara" value={ara} onChange={(e) => setAra(e.target.value)} />}
      {yonetici && (
        <Link className="dui-link" to={ayarYolu('tanim', 'kisi')}>
          Kişi eşleme
        </Link>
      )}
    </div>
  )

  return (
    <PageFrame
      density="pano"
      telefonSerit
      telefonSeritSol={
        telefon ? (
          <div className="dui-tel-secici-nav">
            <TelefonSecici
              ad="Rol"
              secili={ROLLER.find((x) => x.value === rol)?.label ?? rol}
              deger={rol}
              secenekler={ROLLER.map((x) => ({ value: x.value, label: x.label }))}
              onSec={(v) => setParam('rol', rolParam(v as Rol))}
              testId="rol-secici"
            />
          </div>
        ) : undefined
      }
      className="page dui-stack"
      baslik="Ekip"
      amac="Satınalmacı, talepçi ve onaycıların iş yükü ve süreleri; göstergeleri birlikte okuyun."
      sekmeler={
        telefon ? undefined : (
        <Tabs
          size="md"
          label="Rol"
          idBase="ekip-rol"
          items={ROLLER.map((x) =>
            adKilidi && x.value === 'satinalmaci' ? { key: x.value, label: x.label, icon: 'lock' as const, hint: SATINALMACI_ADI_KAPALI } : { key: x.value, label: x.label },
          )}
          active={rol}
          onChange={(v) => setParam('rol', rolParam(v))}
        />
        )
      }
      suzgec={telefon ? undefined : rolSatiri}
    >
      {telefon && <TelefonAraci>{rolSatiri}</TelefonAraci>}
      {adKapali ? (
        <EmptyState
          kind="yetki-yok"
          title={SATINALMACI_ADI_KAPALI}
          testId="satinalmaci-kilidi"
          action={{ label: 'Talepçi rolüne geç', onClick: () => setParam('rol', rolParam('talepci')) }}
        >
          Satınalmacı rolünün göstergeleri kişi adıyla okunur; rolünüzde satınalmacı adları kapalı. Talepçi ve Onaycı rolleri açık.
        </EmptyState>
      ) : q.isPending ? (
        <Skeleton layout="tablo" label="Ekip yükleniyor" />
      ) : yetkiYok ? (
        <EmptyState kind="yetki-yok" title="Bu görünüm için yetkiniz yok">
          Ekip görünümü profilinize açık değil.
        </EmptyState>
      ) : q.isError || !o ? (
        <ErrorState title="Ekip alınamadı" message={errorText(q.error)} onRetry={() => void q.refetch()} />
      ) : (
        <EkipGovdesi o={o} rol={rol} ara={ara} yonetici={yonetici} zincirQ={zincirQ} onKisi={(id) => setParam('kisi', id)} onRol={(r) => setParam('rol', rolParam(r))} />
      )}

      {o && !adKapali && o.kisi_izni && kisiId && (
        <KisiCekmece
          kisiId={kisiId}
          rol={rol}
          tanimlar={o.kpi_tanimlari.filter((t) => t.durum !== 'hesaplanmiyor')}
          satir={o.kisiler.find((k) => k.kisi_id === kisiId) ?? null}
          kapsamSorgusu={apiQuery}
          onClose={() => setParam('kisi', null)}
          onRol={(r) => setParam('rol', rolParam(r))}
        />
      )}
    </PageFrame>
  )
}

function EkipGovdesi({
  o,
  rol,
  ara,
  yonetici,
  zincirQ,
  onKisi,
  onRol,
}: {
  o: EkipOzeti
  rol: Rol
  ara: string
  yonetici: boolean
  zincirQ: { data?: OnayZinciri; isPending: boolean; isError: boolean; error: unknown }
  onKisi: (id: string) => void
  onRol: (r: Rol) => void
}) {
  // Veri yetkisi talep kayıtlarını kapsamıyor (sunucu kapsam.kapsam_disi): "kayıt yok / sütun ekle" DENMEZ (Tur 5 detektör kuralı)
  if (o.kapsam.kapsam_disi) {
    return (
      <div data-testid="kapsam-disi">
        <EmptyState kind="yetki-yok" title={o.kapsam.kapsam_disi.neden} />
      </div>
    )
  }
  if (!o.veri_var) {
    return (
      <EmptyState
        kind="veri-yok"
        title={o.bos_durum?.neden ?? `${ROL_ADI[rol]} için kayıt yok`}
        action={
          yonetici ? (
            <Link className="dui-link" to="/iceri-aktar">
              İçeri aktar
            </Link>
          ) : undefined
        }
      >
        {o.bos_durum?.gerekli_alan && <Bilgi label="Gerekli alan">{`Gerekli alan: ${o.bos_durum.gerekli_alan}`}</Bilgi>}
      </EmptyState>
    )
  }
  return (
    <>
      {o.kapsam_uyari && (
        <div data-testid="kapsam-uyari" data-ton="istisna">
          <Card tone="uyari" gap="tight">
            <span>{o.kapsam_uyari}</span>
          </Card>
        </div>
      )}
      {o.olasi_tekrar > 0 && (
        <NoticeCard
          kind="bilgi"
          title={`${fmtInt(o.olasi_tekrar)} olası tekrarlı ad`}
          action={
            yonetici ? (
              <Link className="dui-link" to={ayarYolu('tanim', 'kisi')}>
                Kişi eşleme
              </Link>
            ) : undefined
          }
        >
          Sayılar birleştirmeden sonra değişebilir.
        </NoticeCard>
      )}
      {/* Tur 31-C: talepçi rolüne alan süzgeci / seçim uygulanamaz (talep dökümünde o alanlar yok) — tek satır, neden (i) */}
      {(o.suzgec_uygulanmadi?.length ?? 0) > 0 && (
        <p className="dui-ekip-kilit" data-testid="suzgec-notu">
          <StatusBadge kind="uyari">Süzgeç bu rolde uygulanmadı</StatusBadge>
          <Bilgi label="Süzgeç notu">{o.suzgec_notu ?? 'Bu rolün kayıtlarında süzgeç alanları yok; yalnız yıl ve firma uygulanır.'}</Bilgi>
        </p>
      )}
      <EkipSeridi o={o} rol={rol} />
      {rol === 'onayci' && <ZincirKarti q={zincirQ} />}
      {o.kisi_izni ? (
        <KisiTablosu o={o} rol={rol} ara={ara} onKisi={onKisi} onRol={onRol} />
      ) : (
        <p className="dui-ekip-kilit" data-testid="kilit-notu">
          <StatusBadge kind="kilitli">{o.kilit_notu ?? 'Kişi bazlı veri yetkiniz yok. Ekip toplamları gösteriliyor.'}</StatusBadge>
          <Bilgi label="Kişi bazlı veri yetkisi">Yetki profilinden verilir: Ekip › Kişi bazlı veriyi görebilir.</Bilgi>
        </p>
      )}
    </>
  )
}

function EkipSeridi({ o, rol }: { o: EkipOzeti; rol: Rol }) {
  const m = seritMedyani(o)
  const kapsam = kapsamMetni(o.kapsam)
  return (
    <TelefonAraci data-testid="ekip-serit">
      <FactStrip
        label="Ekip"
        end={
          <span className="dui-ekip-kapsam" data-testid="kapsam-orani">
            {kapsam ?? <NoData />}
            <Bilgi label="Kapsam" title="Kapsam" align="end">
              {`${o.kapsam.alan}: ${fmtInt(o.kapsam.dolu) ?? '—'} / ${fmtInt(o.kapsam.toplam) ?? '—'} ${o.kapsam.birim} dolu. Göstergeler yalnız dolu kayıtlardan; boş kayıt hiçbir kişiye yazılmaz.`}
              {/* Tur 31-C: değeri eski serbest alandan okunan sipariş (dolu satınalmacı alanı her zaman önceliklidir) */}
              {typeof o.kapsam.eski_alandan === 'number' && o.kapsam.eski_alandan > 0 && (
                <span data-testid="eski-alandan">{` ${fmtInt(o.kapsam.eski_alandan)} kayıt eski satınalmacı alanından.`}</span>
              )}
            </Bilgi>
          </span>
        }
      >
        <Fact label="Kişi">
          <span className="dui-num">{fmtInt(o.ekip.kisi_sayisi)}</span>
        </Fact>
        <Fact label={ROL_HACIM[rol]}>
          <span className="dui-num">{fmtInt(o.ekip.hacim_adet) ?? <NoData />}</span>
        </Fact>
        {rol !== 'talepci' && (
          <Fact label="Tutar">
            <span className="dui-num">{fmtAmount(o.ekip.hacim_tutar_tl, 'TL') ?? <NoData />}</span>
          </Fact>
        )}
        {m && (
          <Fact label={`${m.tanim.ad} · medyan`}>
            <span className="dui-num">
              {kpiMetni(m.deger, m.tanim.birim)}
              {birimEki(m.tanim.birim) && ` ${birimEki(m.tanim.birim)}`}
            </span>
          </Fact>
        )}
        {o.ekip.medyan_cizgisi ? (
          <span className="dui-ekip-medyan">
            <RefMark konum="esit" label={KONUM_ETIKETI} />
            ekip medyanına göre
          </span>
        ) : (
          <span className="dui-ekip-medyan">
            {`${fmtInt(o.esikler.ekip_esik)} kişiden az · medyan çizgisi yok`}
            <Bilgi label="Medyan çizgisi neden yok" title="Neden yok">
              {`${fmtInt(o.ekip.medyan_kisi)} kişiyle medyan tek tek kişilerin değeridir; karşılaştırma yanıltır. Eşik Ayarlar › Ekip eşiklerinden değişir.`}
            </Bilgi>
          </span>
        )}
      </FactStrip>
    </TelefonAraci>
  )
}

function ZincirKarti({ q }: { q: { data?: OnayZinciri; isPending: boolean; isError: boolean; error: unknown } }) {
  if (q.isPending) return <Skeleton layout="kart" label="Onay zinciri yükleniyor" />
  if (q.isError || !q.data) return <ErrorState title="Onay zinciri alınamadı" message={errorText(q.error)} />
  const z = q.data
  if (z.kademeler.length === 0) return <EmptyState kind="veri-yok" title="Onay zinciri çözümlenemedi" />
  const ub = z.uzun_bekleyen_acik
  return (
    <div data-testid="onay-zinciri">
      <Card
        title="Onay zinciri"
        info={
          <>
            {z.tanim}
            {` Çözümlenemeyen ${fmtInt(z.ayristirilamadi)} · negatif süre ${fmtInt(z.negatif_sure)} · önceki kademe onaysız ${fmtInt(z.onceki_onaysiz)} · sipariş tarihi yok ${fmtInt(z.siparis_tarihsiz)} · bekleyen kademe ${fmtInt(z.bekleyen_kademe)}.`}
          </>
        }
        right={<span className="dui-num">{z.uctan_uca_medyan_gun === null || z.uctan_uca_medyan_gun === undefined ? 'uçtan uca veri yok' : `uçtan uca medyan ${fmtOne(z.uctan_uca_medyan_gun)} gün`}</span>}
      >
        <div className="dui-stack">
          <span className="dui-ekip-ciplar">
            {z.uzunluk_dagilimi.map((d) => (
              <Chip key={d.kademe_sayisi}>{`${fmtInt(d.kademe_sayisi)} kademe · ${fmtInt(d.siparis)} sipariş`}</Chip>
            ))}
          </span>
          <StageChain
            label="Onay kademeleri"
            stages={z.kademeler.map((k) => ({
              key: String(k.kademe),
              label: `Kademe ${k.kademe}`,
              value: fmtOne(k.ortalama_gun) ?? '—',
              unit: 'gün',
              sub: `${fmtInt(k.onay)} onay · medyan ${fmtOne(k.medyan_gun) ?? '—'} gün`,
              tone: z.en_uzun_kademe === k.kademe ? 'istisna' : undefined,
              toneText: 'en uzun',
            }))}
          />
          <Metric
            label={`${fmtInt(ub.gun_esik)} günden uzun bekleyen`}
            value={ub.tutar_tl === null || ub.tutar_tl === undefined ? null : <span className="dui-num">{fmtAmount(ub.tutar_tl, 'TL')}</span>}
            sub={`${fmtInt(ub.siparis)} sipariş${ub.veri_tarihi ? ` · veri tarihi ${ub.veri_tarihi}` : ''}`}
            tone={ub.istisna ? 'dikkat' : undefined}
          />
        </div>
      </Card>
    </div>
  )
}

function KisiTablosu({ o, rol, ara, onKisi, onRol }: { o: EkipOzeti; rol: Rol; ara: string; onKisi: (id: string) => void; onRol: (r: Rol) => void }) {
  const adKapali = useSatinalmaciAdiKapali()
  const cizgi = o.ekip.medyan_cizgisi
  const rows = useMemo(() => {
    const a = katla(ara.trim())
    return a ? o.kisiler.filter((k) => katla(k.ad).includes(a)) : o.kisiler
  }, [o.kisiler, ara])
  const kpiSutunu = (t: KpiTanim, i: number): Column<KisiSatiri> => ({
    key: `kpi:${t.anahtar}`,
    header: birimEki(t.birim) ? `${t.ad} · ${birimEki(t.birim)}` : t.ad,
    info: t.durum === 'veri_yok' ? `${t.tanim} Veri yok: ${t.gerekli_alan ?? 'gerekli alan'} yüklenmedi.` : t.tanim,
    tur: 'sayi',
    mono: true,
    width: '132px',
    priority: i < 2 ? 2 : 3,
    // az veri sıralamaya girmez (en sona düşer); değer yoksa da sonda
    sortValue: (k) => (k.az_veri ? null : (k.kpi[t.anahtar] ?? null)),
    cell: (k) => {
      const v = kpiMetni(k.kpi[t.anahtar], t.birim)
      if (v === null) return <NoData />
      return (
        <span className="dui-ekip-kpi">
          {v}
          {cizgi && !k.az_veri && <RefMark konum={k.medyan_konum[t.anahtar]} label={KONUM_ETIKETI} />}
        </span>
      )
    },
  })
  const cols: Column<KisiSatiri>[] = [
    {
      key: 'kisi',
      header: 'Kişi',
      width: 'minmax(180px, 2fr)',
      phoneSlot: 'title',
      sortValue: (k) => k.ad,
      cell: (k) => (
        <span className={k.az_veri ? 'dui-ekip-ad dui-ekip-ad--az' : 'dui-ekip-ad'}>
          <span className="dui-truncate" data-testid="kisi-ad" title={k.ad}>
            {k.ad}
          </span>
          {k.portfoy_farki && (
            <span className="dui-ekip-cip">
              <Chip>Portföy farkı</Chip>
              <Bilgi label="Portföy farkı" title="Portföy farkı" telefonYazi="Portföy farkı">
                {`Ürün grubu dağılımı ekipten ${kpiMetni(k.portfoy_fark_pct, '%') ?? '—'} farklı (eşik ${kpiMetni(o.esikler.portfoy_fark_pct, '%') ?? '—'}). Göstergeler doğrudan karşılaştırılamaz; çekmecede "Benzer portföy" tabanını seçin.`}
              </Bilgi>
            </span>
          )}
          {Object.entries(k.diger_roller).map(([r, n]) =>
            n > 0 && r === 'satinalmaci' && adKapali ? (
              // Tur 61-H: satınalmacı adı kapalı rolde Satınalmacı rolüne bağlantı yok (kilit + neden)
              <StatusBadge key={r} kind="kilitli">{`${ROL_ADI[r]} · ${fmtInt(n)} · ${SATINALMACI_ADI_KAPALI}`}</StatusBadge>
            ) : n > 0 && (r === 'satinalmaci' || r === 'talepci' || r === 'onayci') ? (
              <EntityLink key={r} className="dui-ekip-rolbag" onOpen={() => onRol(r)}>
                {`${ROL_ADI[r]} · ${fmtInt(n)}`}
              </EntityLink>
            ) : null,
          )}
        </span>
      ),
    },
    {
      key: 'hacim',
      header: ROL_HACIM[rol],
      info: `${o.ekip.hacim_tanimi}. Varsayılan sıra.`,
      tur: 'sayi',
      mono: true,
      width: '120px',
      phoneSlot: 'value',
      sortValue: (k) => k.hacim_adet,
      cell: (k) => (
        <span className="dui-ekip-hacim">
          <span>{fmtInt(k.hacim_adet)}</span>
          {rol !== 'talepci' && <span className="dui-ekip-alt">{fmtAmount(k.hacim_tutar_tl, 'TL') ?? 'tutar yok'}</span>}
        </span>
      ),
    },
    ...o.kpi_tanimlari.filter((t) => t.durum !== 'hesaplanmiyor').map(kpiSutunu),
    {
      key: 'trend',
      header: '12 ay',
      width: '92px',
      priority: 3,
      cell: (k) => <Sparkline values={k.sparkline.map((p) => p.adet)} label={`${k.ad} · son 12 ay ${ROL_HACIM[rol].toLowerCase()} adedi`} />,
    },
    {
      key: 'n',
      header: 'n',
      info: `Kayıt sayısı. ${fmtInt(o.esikler.az_veri_esik)} kayıttan az ise az veri: gri yazılır, medyana, sıralamaya ve renge girmez.`,
      tur: 'sayi',
      mono: true,
      width: '96px',
      // Tur 94-E: telefonda n yalnız söyleyecek bir şey varsa (az veri ya da hacimden farklı) rozet; yoksa kart tek satır
      phoneSlot: rows.some((k) => k.az_veri || k.n !== k.hacim_adet) ? 'badge' : undefined,
      sortValue: (k) => k.n,
      cell: (k) => (
        <span className="dui-ekip-n">
          {/* Tur 94-E: n hacim adedine eşitse telefon kartında yazılmaz (aynı sayı iki kez); az veri rozeti kalır */}
          <span className={k.n === k.hacim_adet ? 'dui-ekip-n__sayi dui-ekip-n__sayi--tekrar' : 'dui-ekip-n__sayi'}>{fmtInt(k.n)}</span>
          {k.az_veri && <StatusBadge kind="veri-yok">az veri</StatusBadge>}
        </span>
      ),
    },
  ]
  if (rows.length === 0) return <EmptyState kind={ara ? 'suzgecle-bos' : 'veri-yok'} title={ara ? 'Aramaya uyan kişi yok' : 'Bu dönemde kayıt yok'} />
  return (
    <>
      <FiltreliDataTable
        tablo="ekip"
        rows={rows}
        columns={cols}
        rowKey={(k) => k.kisi_id}
        label={`Kişiler · ${ROL_ADI[rol]}`}
        onOpen={(k) => onKisi(k.kisi_id)}
        initialSort={{ key: 'hacim', dir: 'desc' }}
        rowHeight={44}
        minWidth={minTableWidth(cols)}
      />
      <AylikYuk o={o} rol={rol} rows={rows} onKisi={onKisi} />
    </>
  )
}

/**
 * Tur 94-E (ekran kuralı 3): tablonun altı boş kalmaz — kişilerin son 12 ay iş yükü (aylık adet) tek grafikte. Değerler
 * sunucunun `sparkline` noktalarıdır (arayüzde hesap yok); en çok hacimli ilk SERIES_MAX kişi çizilir, kalan sayılır.
 */
function AylikYuk({ o, rol, rows, onKisi }: { o: EkipOzeti; rol: Rol; rows: KisiSatiri[]; onKisi: (id: string) => void }) {
  const aylar = o.sparkline_aylari
  const secili = [...rows].sort((a, b) => b.hacim_adet - a.hacim_adet).slice(0, SERIES_MAX)
  const series: LineSeries[] = secili.map((k, i) => {
    const ay = new Map(k.sparkline.map((p) => [p.ay, p.adet]))
    return { key: k.kisi_id, label: k.ad, tone: seriesByRank(i), values: aylar.map((a) => ay.get(a) ?? null) }
  })
  if (aylar.length === 0 || series.every((s) => s.values.every((v) => v === null))) return null
  const birim = `${ROL_HACIM[rol].toLowerCase()} adedi`
  return (
    <section className="dui-stack" data-testid="ekip-aylik-yuk" aria-labelledby="ekip-aylik-yuk-baslik">
      <SectionHead
        id="ekip-aylik-yuk-baslik"
        title={`Son 12 ay · ${birim}`}
        count={rows.length > secili.length ? `ilk ${fmtInt(secili.length)} / ${fmtInt(rows.length)} kişi` : null}
      />
      <LineChart
        labels={aylar.map((a) => (a.length >= 7 ? `${a.slice(5, 7)}.${a.slice(2, 4)}` : a))}
        series={series}
        formatValue={(v) => fmtInt(v) ?? ''}
        label={`Son 12 ay · kişi başına ${birim}`}
        height={180}
        endLabels={false}
      />
      <SeriesLegend
        label="Kişiler"
        items={series.map((s) => ({ key: s.key, label: s.label, tone: s.tone, onSelect: () => onKisi(s.key), selectTitle: `${s.label} · kişi çekmecesi` }))}
      />
    </section>
  )
}
