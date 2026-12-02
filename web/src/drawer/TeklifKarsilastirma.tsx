import { useState, type ReactNode } from 'react'
import { useInRouterContext } from 'react-router'
import { FiltrePenceresi } from '../ui/TabloFiltre'
import { filtreEtiketi, tfDegerListesi, tfKosullari, tfSatirUyar, type KatalogSutun, type TabloFiltresi } from '../ui/tabloKurali'
import { useApiGet } from '../api/query'
import { useDrawerStack } from './drawerState'
import { errorCode, errorText } from '../components/ErrorBox'
import { disaAktarCalistir, type DisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import {
  ActionBar,
  Bilgi,
  Button,
  Card,
  Checkbox,
  DataTable,
  Dialog,
  EmptyState,
  EntityLink,
  ErrorState,
  Icon,
  Input,
  MQ_PHONE,
  NoData,
  NoticeCard,
  PivotGrid,
  Segmented,
  Skeleton,
  TabStrip,
  fmtDate,
  fmtDec,
  fmtInt,
  fmtPct,
  useMedia,
  type Column,
  type PivotFixed,
  type PivotGroup,
  type PivotRow,
} from '../ui'
import {
  fiyatMetni,
  isaretliTl,
  kurIfadesi,
  kurNotu,
  fiyatsizNotu,
  miktarNotu,
  parseTeklifKarsilastirma,
  satirSuz,
  nakliyeBedeliMetni,
  secileneGoreMetni,
  siraliSutunlar,
  sutunEtiketleri,
  ticariCumle,
  ticariSayac,
  toplamMaliyetFarkiMetni,
  toplamMaliyetMetni,
  toplamMetni,
  yuklemeTipiAdi,
  type TeklifKarsilastirma,
  type TkFark,
  type TkHucre,
  type TkSatir,
  type TkSutun,
} from './teklifKarsilastirmaVeri'

type Sekme = 'kalemler' | 'analiz'

/** "10.01" (gün.ay) — tam tarih ipucunda. */
function kisaTarih(v: string | null): string | null {
  const s = fmtDate(v)
  return s ? s.slice(0, 5) : null
}
/** "03.2024" (ay.yıl). */
function ayYil(v: string | null): string | null {
  const s = fmtDate(v)
  return s ? s.slice(3) : null
}
const ad = (c: TkSutun) => c.tedarikci ?? '—'

/**
 * Teklif karşılaştırması pop-up'ı (Mesaj 20 m20-teklif-karsilastirma): kalem × tedarikçi; 1280 px, çekmecelerin üstünde.
 * Veri ve tüm karşılaştırma kararları sunucudan (teklifKarsilastirma.ts); burada yalnız çizim.
 */
export function TeklifKarsilastirmaPopup({
  orderId,
  onKucult,
  onKapat,
  onTedarikci,
  donus,
}: {
  orderId: number
  onKucult: () => void
  onKapat: () => void
  onTedarikci: (id: number) => void
  donus: HTMLElement | null
}) {
  const q = useApiGet('/api/orders/{order_id}/teklif-karsilastirma', { path: { order_id: orderId } })
  const d = q.data ? parseTeklifKarsilastirma(q.data) : null
  const yonlendiriciVar = useInRouterContext()
  const [sekme, setSekme] = useState<Sekme>('kalemler')
  const phone = useMedia(MQ_PHONE)
  const sub = d
    ? [`Sipariş ${d.siparisNo ?? '—'}`, `${fmtInt(d.kalemSayisi)} kalem`, `${fmtInt(d.sutunlar.length)} tedarikçi`, d.tumYerel ? null : 'TL karşılığıyla']
        .filter(Boolean)
        .join(' · ')
    : undefined
  const info =
    d && !d.tumYerel ? (
      <Bilgi label="Kur: dayanak" title="TL karşılığı">
        Döviz teklif sipariş günü kuruyla TL’ye çevrilir (aynı firmanın aynı para birimli siparişleri, en çok ±7 gün); o yoksa teklifin kendi kuruyla (şüpheli değilse). Sütundaki “kur” teklifin kendi kurudur; kıyasta kullanılan kur ipucunda.
        {d.siparisKuru !== null && ` Sipariş kuru ${fmtDec(d.siparisKuru, 2)}.`}
      </Bilgi>
    ) : undefined
  let govde: ReactNode
  if (q.isPending) govde = <Skeleton layout="kart" label="Karşılaştırma yükleniyor" />
  else if (q.isError)
    govde = (
      <div className="dui-modal__scroll">
        <ErrorState title="Karşılaştırma alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
      </div>
    )
  else if (!d)
    govde = (
      <div className="dui-modal__scroll">
        <EmptyState kind="veri-yok" title="Teklif kayıtları veri yetkinizin dışında" />
      </div>
    )
  else
    govde = (
      <>
        <div className="dui-modal__tabs">
          <TabStrip
            label="Karşılaştırma sekmeleri"
            idBase="teklif-karsilastirma"
            items={[
              { key: 'kalemler', label: 'Kalemler', count: fmtInt(d.kalemSayisi) ?? undefined },
              { key: 'analiz', label: 'Analiz' },
            ]}
            active={sekme}
            onChange={setSekme}
          />
        </div>
        {/* TabStripPanel satır içi esnek kutu (sayfa şeridi için); pop-up gövdesi sütun düzeninde kendi panelini çizer */}
        <div role="tabpanel" id="teklif-karsilastirma-panel" aria-labelledby={`teklif-karsilastirma-tab-${sekme}`} className="dui-modal__panel">
          {sekme === 'kalemler' ? yonlendiriciVar ? <KalemlerBagli d={d} orderId={orderId} phone={phone} onTedarikci={onTedarikci} onKucult={onKucult} /> : <Kalemler d={d} orderId={orderId} phone={phone} onTedarikci={onTedarikci} /> : yonlendiriciVar ? <AnalizBagli d={d} onTedarikci={onTedarikci} onKucult={onKucult} /> : <Analiz d={d} onTedarikci={onTedarikci} />}
        </div>
      </>
    )
  return (
    <Dialog
      open
      size="genis"
      title="Teklif karşılaştırması"
      sub={sub}
      info={info}
      onClose={onKapat}
      donus={donus}
      testId="teklif-karsilastirma"
      actions={<Button icon="minus" variant="ghost" label="Küçült" onClick={onKucult} data-testid="teklif-karsilastirma-kucult" />}
    >
      {govde}
    </Dialog>
  )
}

const TED_SUTUNU: KatalogSutun = { anahtar: 'tedarikci', ad: 'Tedarikçi', grup: 'diger', tur: 'metin', varsayilanGorunur: true, filtrelenir: true, siralanir: false, veriYok: false }
const tedOku = { deger: (c: TkSutun) => c.tedarikci }

/** Tedarikçi sütun filtresi (istemci kuralı, sunucu tablo_filtre ile aynı anlam): seçilen teklif her zaman görünür. */
export function tedarikciSuz(sutunlar: TkSutun[], f: TabloFiltresi | null): TkSutun[] {
  if (!f) return sutunlar
  const { kosullar } = tfKosullari({ sutunlar: [TED_SUTUNU] }, [f])
  return sutunlar.filter((c) => c.secilen || tfSatirUyar(c, kosullar, tedOku))
}

function TedarikciSuzgeci({ d, f, onF, gorunen }: { d: TeklifKarsilastirma; f: TabloFiltresi | null; onF: (f: TabloFiltresi | null) => void; gorunen: number }) {
  const [konum, setKonum] = useState<{ x: number; y: number; w: number } | null>(null)
  const gizli = d.sutunlar.length - gorunen
  return (
    <span className="dui-tf-kucuk" data-testid="tk-tedarikci-filtre">
      <button
        type="button"
        className={f ? 'dui-btn dui-btn--default dui-tf-huni--on' : 'dui-btn dui-btn--default'}
        aria-haspopup="dialog"
        aria-pressed={!!f}
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect()
          setKonum({ x: r.left, y: r.bottom + 4, w: r.width })
        }}
      >
        <Icon name="filter" size={12} />
        <span className="dui-num">{`Tedarikçi ${gorunen} / ${d.sutunlar.length}`}</span>
      </button>
      {f && (
        <span className="dui-card__sub" role="status">
          {`${filtreEtiketi(f, TED_SUTUNU)} · ${gizli} teklif filtrede gizli · seçilen her zaman görünür `}
          <button type="button" className="dui-btn dui-btn--ghost" onClick={() => onF(null)} aria-label="Tedarikçi filtresini kaldır">
            <Icon name="x" size={12} />
          </button>
        </span>
      )}
      {konum && (
        <FiltrePenceresi
          sutun={TED_SUTUNU}
          konum={konum}
          mevcut={f}
          digerTf={[]}
          degerYukle={async (_a, ara) => tfDegerListesi(TED_SUTUNU, d.sutunlar.map((c) => [c.tedarikci, false] as const), ara || undefined)}
          goreli={{}}
          onUygula={(x) => {
            onF(x)
            setKonum(null)
          }}
          onKapat={() => setKonum(null)}
        />
      )}
    </span>
  )
}

function Kalemler({ d, orderId, phone, onTedarikci, onKalem }: { d: TeklifKarsilastirma; orderId: number; phone: boolean; onTedarikci: (id: number) => void; onKalem?: (id: number) => void }) {
  const [ara, setAra] = useState('')
  const [sonAlim, setSonAlim] = useState(true)
  const [termin, setTermin] = useState(false)
  const [sira, setSira] = useState<'fiyat' | 'toplam'>('fiyat')
  const satirlar = satirSuz(d.satirlar, ara)
  const secilenVar = d.sutunlar.some((c) => c.secilen)
  // Mesaj 29 (m29-teklif-sartlar): "Sırala: Birim fiyat / Toplam maliyet" — iki sıra da SUNUCUDAN (siraliSutunlar)
  const [tedF, setTedF] = useState<TabloFiltresi | null>(null)
  // Mesaj 30 karar 11: tedarikçiler SÜTUN → filtre sütun gizler; siparişte seçilen teklif hiç gizlenmez
  const tumSutunlar = siraliSutunlar(d, sira)
  const sutunlar = tedarikciSuz(tumSutunlar, tedF)
  const cumle = ticariCumle(d)
  // Mesaj 40: Excel ve PDF eylem sözlüğünden (ad/ikon ACTIONS); rolde Excel kapalıysa kilitli + neden (gizlenmez)
  // (pop-up yönlendiricisiz da çizilir → çekmece yığını kancası yok; tek dosya, seçim yok)
  const xlsx = `/api/export/teklif-karsilastirma/${orderId}.xlsx`
  const disaAktar: DisaAktar = { etiket: 'Excel', secimli: false, hedef: xlsx, calistir: () => disaAktarCalistir({ secimSayisi: 0, secimUrl: null, listeUrl: xlsx }) }
  const excel = useExcelEylemi(disaAktar, { testId: 'tk-excel', sayi: `${fmtInt(d.kalemSayisi)} kalem · ${fmtInt(d.sutunlar.length)} tedarikçi` })
  const araclar = (
    <div className="dui-modal__tools">
      <Input icon="search" label="Kalem ara" placeholder="Kalem ara" value={ara} onChange={(e) => setAra(e.target.value)} data-testid="tk-ara" />
      <span data-testid="tk-sirala">
        <span className="dui-card__sub">Sırala</span>
        <Segmented
          label="Sırala"
          value={sira}
          onChange={setSira}
          options={[
            { value: 'fiyat', label: 'Birim fiyat' },
            { value: 'toplam', label: 'Toplam maliyet', disabled: d.ticariOzet.toplamMaliyetBilinen === 0, reason: 'Hiçbir teklifin toplam maliyeti bilinmiyor' },
          ]}
        />
      </span>
      <Checkbox className="dui-check--switch" label="Son alımı göster" checked={sonAlim} onChange={(e) => setSonAlim(e.target.checked)} />
      <span title={d.terminVar ? 'Teklif termini = teklif tarihi + teslim günü' : 'Teklif termini hesaplanamadı: teklif tarihi ya da teslim günü yok'}>
        <Checkbox className="dui-check--switch" label="Terminleri göster" checked={termin && d.terminVar} disabled={!d.terminVar} onChange={(e) => setTermin(e.target.checked)} />
      </span>
      <TedarikciSuzgeci d={d} f={tedF} onF={setTedF} gorunen={sutunlar.length} />
      <Bilgi label="Tablo işaretleri" title="İşaretler">
        Dolu nokta: {d.tumYerel ? 'en düşük birim fiyat' : 'TL karşılığı en düşük birim fiyat'}. “’den”: fiyatın verildiği en az miktar. Turuncu “+N gün”: termin istenen termini geçiyor.
        {d.kural.eslesme && ` ${d.kural.eslesme}`}
      </Bilgi>
      <span className="dui-modal__tools-end">
        <ActionBar eylemler={{ excel, pdf: { onClick: () => window.print() } }} label="Karşılaştırma eylemleri" />
      </span>
    </div>
  )
  if (d.sutunlar.length === 0)
    return (
      <div className="dui-modal__scroll">
        <EmptyState kind="veri-yok" title={d.neden ?? 'Karşılaştırılacak teklif yok'} />
      </div>
    )
  if (phone)
    return (
      <>
        {araclar}
        <div className="dui-modal__scroll">
          {cumle && <TicariCumle cumle={cumle} />}
          <TelefonKartlari d={d} sutunlar={sutunlar} satirlar={satirlar} />
        </div>
      </>
    )
  const terminAcik = termin && d.terminVar
  const fixed: PivotFixed[] = [
    { key: 'kalem', header: 'Kalem', width: sonAlim ? 200 : 300 },
    { key: 'miktar', header: 'Miktar', width: 96, tur: 'sayi' },
    ...(sonAlim ? [{ key: 'sonalim', header: 'Son alım', width: 120, tur: 'sayi' as const }] : []),
    { key: 'termin', header: 'İstenen termin', width: 80, tur: 'tarih' },
  ]
  const groups: PivotGroup[] = sutunlar.map((c) => {
    const etiketler = sutunEtiketleri(c, d)
    const kur = d.tumYerel ? null : kurIfadesi(c)
    const not = d.tumYerel ? null : kurNotu(c, d.kurSupheKat)
    const sorunlu = c.kurDurumu !== 'gecerli'
    return {
      key: c.anahtar,
      vurgu: c.secilen,
      title: `${ad(c)} · çekmeceyi aç`,
      onOpen: c.tedarikciId !== null ? () => onTedarikci(c.tedarikciId as number) : undefined,
      header: (
        <>
          <span className="dui-pivot__etiket">
            {c.secilen && <Icon name="check" size={14} />}
            {etiketler.length > 0 && <b data-testid="tk-sutun-etiket">{etiketler.join(' · ')}</b>}
          </span>
          <span className="dui-pivot__ad" data-testid="tk-sutun-ad">
            {ad(c)}
          </span>
        </>
      ),
      extra: (
        <span className="dui-pivot__cipler" data-testid="tk-sutun-kur" data-kur={c.kurDurumu}>
          <span className="dui-pivot__pb">{c.paraBirimiHam ?? c.paraBirimi}</span>
          {kur &&
            (sorunlu ? (
              <span>
                <span className="dui-pivot__nokta dui-pivot__nokta--uyari" aria-hidden="true" />
                {kur}
              </span>
            ) : (
              <span className="dui-num">{kur}</span>
            ))}
          {not && (
            <Bilgi label={`${ad(c)}: kur`} title="Kur">
              {not}
            </Bilgi>
          )}
        </span>
      ),
      sub: [
        { key: 'fiyat', header: 'Birim fiyat', width: 96 },
        { key: 'tutar', header: d.tumYerel ? 'Tutar' : 'Tutar · TL', width: 108 },
        ...(terminAcik ? [{ key: 'termin', header: 'Termin', width: 72 }] : []),
      ],
    }
  })
  const rows: PivotRow[] = satirlar.map((s) => ({
    key: String(s.kalemId),
    empty: <span className="dui-pivot__alt-satir">teklif yok</span>,
    fixed: [
      <span key="k" className="dui-pivot__deger dui-pivot__deger--sol" title={s.urunKodu ?? undefined}>
        <span>
          <span className="dui-num dui-pivot__alt-satir">{s.no}</span>{' '}
          {/* Tur 36-D: kalem adı Varlık bağlantısı → kalem çekmecesi (pop-up çipe iner) */}
          {onKalem && s.kalemId > 0 && s.kalem ? (
            <EntityLink onOpen={() => onKalem(s.kalemId)} title="Kalem çekmecesini aç">
              {s.kalem}
            </EntityLink>
          ) : (
            (s.kalem ?? <NoData />)
          )}
        </span>
      </span>,
      <span key="m" className="dui-num">
        {s.miktar === null ? <NoData /> : `${fmtInt(s.miktar)} ${s.birim ?? ''}`.trim()}
      </span>,
      ...(sonAlim ? [<SonAlim key="s" s={s} />] : []),
      <span key="t" className="dui-num" title={fmtDate(s.istenenTermin) ?? undefined}>
        {kisaTarih(s.istenenTermin) ?? <NoData />}
      </span>,
    ],
    cells: Object.fromEntries(
      sutunlar
        .filter((c) => s.hucreler[c.anahtar])
        .map((c) => {
          const h = s.hucreler[c.anahtar] as TkHucre
          return [c.anahtar, hucreler(c, h, s, d.tumYerel, terminAcik)]
        }),
    ),
  }))
  const foot: PivotRow[] = [
    {
      key: 'toplam',
      fixed: [
        <span key="t" className="dui-pivot__etiket">
          {d.tumYerel ? 'Toplam' : 'Toplam · TL karşılığı'}
          {!d.tumYerel && (
            <Bilgi label="Toplam: dayanak" title="Toplam">
              {d.kural.tl_karsiligi} Kuru olmayan ya da şüpheli teklif kendi para biriminde yazar.
            </Bilgi>
          )}
        </span>,
      ],
      cells: Object.fromEntries(
        sutunlar.map((c) => [
          c.anahtar,
          [
            <span key="t" className="dui-num" data-testid="tk-toplam" data-anahtar={c.anahtar}>
              {toplamMetni(c, d.tumYerel)}
            </span>,
          ],
        ]),
      ),
    },
    {
      key: 'verilen',
      fixed: ['Teklif verilen kalem'],
      cells: Object.fromEntries(sutunlar.map((c) => [c.anahtar, [<span key="v" className="dui-num">{`${fmtInt(c.teklifVerilenKalem)} / ${fmtInt(d.kalemSayisi)}`}</span>]])),
    },
    {
      key: 'secilen',
      fixed: [
        <span key="s" className="dui-pivot__etiket">
          Fiyat farkı · seçilene göre
          <Bilgi label="Seçilene göre: formül" title="Seçilene göre">
            {d.kural.secilene_gore}
          </Bilgi>
        </span>,
      ],
      cells: Object.fromEntries(
        sutunlar.map((c) => [
          c.anahtar,
          [
            <span key="s" className="dui-num" data-testid="tk-secilene-gore">
              {secileneGoreMetni(c, secilenVar)}
            </span>,
          ],
        ]),
      ),
    },
    {
      key: 'tmfark',
      fixed: [
        <span key="s" className="dui-pivot__etiket">
          Toplam maliyet farkı · bilinen
          <Bilgi label="Toplam maliyet farkı: kural" title="Toplam maliyet farkı">
            {d.toplamMaliyetKurali ?? 'Kural API dayanağında gelmedi.'}
          </Bilgi>
        </span>,
      ],
      cells: Object.fromEntries(
        sutunlar.map((c) => {
          const m = toplamMaliyetFarkiMetni(c, secilenVar)
          return [
            c.anahtar,
            [
              <span key="s" className="dui-num" data-testid="tk-toplam-maliyet-farki" title={[c.secileneGoreToplamMaliyetNotu, c.sartFarki].filter(Boolean).join(' · ') || undefined}>
                {m.deger ?? <span className="dui-pivot__alt-satir">{m.bos}</span>}
              </span>,
            ],
          ]
        }),
      ),
    },
    {
      key: 'termine',
      fixed: ['Termine uyan kalem'],
      cells: Object.fromEntries(sutunlar.map((c) => [c.anahtar, [c.termineUyan === null ? <NoData key="n" /> : <span key="n" className="dui-num">{`${fmtInt(c.termineUyan)} / ${fmtInt(c.terminBilinen)}`}</span>]])),
    },
  ]
  return (
    <>
      {araclar}
      <div className="dui-modal__scroll">
        {cumle && <TicariCumle cumle={cumle} />}
        <PivotGrid label="Kalem × tedarikçi" fixed={fixed} groups={groups} rows={rows} ara={ticariSatirlar(d, sutunlar)} foot={foot} testId="tk-tablo" />
      </div>
    </>
  )
}

/** Tablonun üstündeki tek cümle (m29 karar 4): vurgu, alarm değil. */
function TicariCumle({ cumle }: { cumle: { baslik: string; govde: string } }) {
  return (
    <NoticeCard kind="bilgi" title={cumle.baslik}>
      <span data-testid="tk-ticari-cumle">{cumle.govde}</span>
    </NoticeCard>
  )
}

const SART_BILGI = {
  yukleme: 'Teklif dökümünün Yükleme Tipi sütunu. Kalemlerde farklıysa sütun tek değer göstermez.',
  bedel: 'Nakliye bedeli teklif dökümünde yok. Yalnız siparişte seçilen tedarikçinin siparişindeki nakliye kaleminden ("siparişten") ya da tedarikçinin nakliye kalemine verdiği tekliften gelir; kaybeden teklifin bedeli tahmin edilmez.',
  odemeSekli: 'Teklif dökümünde yok; sipariş dökümünde var. Ayarlar › Nakliye ve ticari şartlar › BT’ye gönderilecek sütunlar.',
  teslimSekli: 'Teslim Şekli (Incoterms) hiçbir dökümde yok. Ayarlar › Nakliye ve ticari şartlar › BT’ye gönderilecek sütunlar.',
  teslimGunu: 'Teklif dökümünün Teslim Günü sütunu; “0” bilinmiyor sayılır. Yanında kaç kalemden geldiği; kalemlerde farklıysa dağılım ipucunda.',
  sonTarih: 'Teklif dökümünün Teklif Son Tarihi sütunu (geçerlilik).',
  odemeKosulu: 'Teklif dökümünün Ödeme Koşulu sütunu. Toplam maliyete girmez.',
}

/** "Ticari şartlar" bloğu (m29 karar 1): fiyatın altında, dökümdeki adlarla. Bilinmeyen gizlenmez, taralı "veri yok". */
function ticariSatirlar(d: TeklifKarsilastirma, sutunlar: TkSutun[]): PivotRow[] {
  const etiket = (ad: string, bilgi: string) => (
    <span key="e" className="dui-pivot__etiket">
      {ad}
      <Bilgi label={`${ad}: kaynak`} title={ad}>
        {bilgi}
      </Bilgi>
    </span>
  )
  const hucre = (deger: ReactNode, testId: string) => [
    <span key="d" className="dui-num" data-testid={testId}>
      {deger}
    </span>,
  ]
  const satir = (key: string, ad: string, bilgi: string, f: (c: TkSutun) => ReactNode | null, testId: string): PivotRow => ({
    key,
    fixed: [etiket(ad, bilgi)],
    tarali: true,
    empty: <NoData />,
    cells: Object.fromEntries(
      sutunlar.flatMap((c) => {
        const v = f(c)
        return v === null ? [] : [[c.anahtar, hucre(v, testId)]]
      }),
    ),
  })
  return [
    {
      key: 'ticari-bas',
      bolum: true,
      fixed: [
        <span key="b" data-testid="tk-ticari-bas">
          Ticari şartlar <span className="dui-card__sub dui-num">· {ticariSayac(d.ticariOzet)}</span>
        </span>,
      ],
      cells: {},
    },
    satir('yukleme', 'Yükleme tipi', SART_BILGI.yukleme, (c) => {
      const v = yuklemeTipiAdi(c.ticariSartlar.yuklemeTipi)
      if (v) return v
      return c.ticariSartKarisik.includes('yukleme_tipi') ? <span className="dui-pivot__alt-satir">kalemlerde farklı</span> : null
    }, 'tk-yukleme-tipi'),
    satir('bedel', 'Nakliye bedeli', SART_BILGI.bedel, (c) => {
      const m = nakliyeBedeliMetni(c)
      if (m.deger) return (<>{m.deger} <span className="dui-pivot__alt-satir">{m.alt}</span></>)
      return m.bos === 'veri yok' ? null : <span className="dui-pivot__alt-satir">{m.bos}</span>
    }, 'tk-nakliye-bedeli'),
    {
      key: 'toplam-maliyet',
      fixed: [etiket('Toplam maliyet', d.toplamMaliyetKurali ?? 'Kural API dayanağında gelmedi.')],
      tarali: true,
      empty: <NoData />,
      cells: Object.fromEntries(
        sutunlar.map((c) => {
          const m = toplamMaliyetMetni(c)
          return [
            c.anahtar,
            hucre(
              m.deger ? (
                <b title={m.not ?? undefined}>
                  {m.deger}
                  {m.ek && <span className="dui-pivot__alt-satir"> {m.ek}</span>}
                </b>
              ) : (
                // uzun neden sütunu genişletmesin: kısa söz, tam neden ipucunda
                <span className="dui-pivot__alt-satir" title={m.not ?? undefined}>
                  {c.kurDurumu !== 'gecerli' ? 'kur sorunlu' : 'bilinmiyor'}
                </span>
              ),
              'tk-toplam-maliyet',
            ),
          ]
        }),
      ),
    },
    satir('odeme-kosulu', 'Ödeme koşulu', SART_BILGI.odemeKosulu, (c) => c.ticariSartlar.odemeKosulu ?? (c.ticariSartKarisik.includes('odeme_kosulu') ? <span className="dui-pivot__alt-satir">kalemlerde farklı</span> : null), 'tk-odeme-kosulu'),
    satir('odeme-sekli', 'Ödeme şekli', SART_BILGI.odemeSekli, () => null, 'tk-odeme-sekli'),
    satir('teslim-sekli', 'Teslim şekli · Incoterms', SART_BILGI.teslimSekli, () => null, 'tk-teslim-sekli'),
    satir('teslim-gunu', 'Teslim günü', SART_BILGI.teslimGunu, teslimGunuHucre, 'tk-teslim-gunu'),
    satir('son-tarih', 'Teklif son tarihi', SART_BILGI.sonTarih, (c) => fmtDate(c.ticariSartlar.gecerlilikTarihi), 'tk-son-tarih'),
  ]
}

/** T83-C: teslim günü özeti — tek değer "90 gün · 8/8 kalem"; kalemlerde farklıysa "kalemlerde farklı" + dağılım
 *  ipucunda (ödeme koşulu deseni); hiç değer yoksa null (veri yok). Sayı sunucudan, burada yalnız metin. */
export function teslimGunuHucre(c: TkSutun, acik = false): ReactNode | null {
  const dag = c.teslimGunuDagilim
  if (dag.length === 0) return null
  const bilinen = dag.reduce((t, x) => t + x.kalem, 0)
  const kapsam = `${fmtInt(bilinen)}/${fmtInt(c.teslimGunuKalem)} kalem`
  const [ilk] = dag
  if (dag.length === 1 && ilk) return `${fmtInt(ilk.gun)} gün · ${kapsam}`
  const eksik = c.teslimGunuKalem - bilinen
  const ipucu = [...dag.map((x) => `${fmtInt(x.gun)} gün · ${fmtInt(x.kalem)} kalem`), ...(eksik > 0 ? [`veri yok · ${fmtInt(eksik)} kalem`] : [])].join(', ')
  // telefonda ipucu (hover) yok: dağılım metnin içinde
  if (acik) return `kalemlerde farklı: ${ipucu}`
  return (
    <span className="dui-pivot__alt-satir" title={ipucu}>
      kalemlerde farklı
    </span>
  )
}

function SonAlim({ s }: { s: TkSatir }) {
  const a = s.sonAlim
  if (!a || a.birimFiyat === null)
    return (
      <span className="dui-pivot__alt-satir" title="Önceki alım yok">
        ilk alım
      </span>
    )
  return (
    <span className="dui-pivot__deger" title={fmtDate(a.tarih) ?? undefined}>
      <span className="dui-num">
        {fiyatMetni(a.birimFiyat)} <span className="dui-pivot__alt-satir">{a.paraBirimi ?? ''}</span>
      </span>
      <span className="dui-num dui-pivot__alt-satir">{[a.miktar === null ? null : fmtInt(a.miktar), ayYil(a.tarih)].filter(Boolean).join(' · ')}</span>
    </span>
  )
}

function hucreler(c: TkSutun, h: TkHucre, s: TkSatir, tumYerel: boolean, terminAcik: boolean): ReactNode[] {
  const enDusuk = s.enDusuk.includes(c.anahtar)
  const mn = miktarNotu(h)
  const doviz = !tumYerel && !c.yerel
  const gec = !terminAcik && h.terminGecikmeGun !== null && h.terminGecikmeGun > 0 ? `+${fmtInt(h.terminGecikmeGun)} gün` : null
  const alt = [
    doviz && h.tlBirim !== null ? `≈ ${fiyatMetni(h.tlBirim)} TL` : null,
    doviz && c.kurDurumu !== 'gecerli' ? kurIfadesi(c) : null,
    mn,
    fiyatsizNotu(h),   // en yeni teklif 0/boş fiyatlı: gösterilen fiyat daha eski GEÇERLİ tekliften (sunucu seçer)
  ].filter(Boolean) as string[]
  const ipucu = [
    h.sonAlimaGorePct !== null ? `Son alıma göre ${fmtPct(h.sonAlimaGorePct, { signed: true })}${h.sonAlimaGoreTl ? ' (TL karşılığıyla)' : ''}` : null,
    h.adet > 1 ? `${fmtInt(h.adet)} teklif · en yeni (${fmtDate(h.tarih) ?? '—'})` : h.tarih ? `Teklif tarihi ${fmtDate(h.tarih)}` : null,
    // T83-C: hangi kalemde kaç gün — teslim günü ve ondan türeyen teklif termini (sunucu hesaplar)
    h.teslimGunu !== null && h.teslimGunu > 0 ? `Teslim ${fmtInt(h.teslimGunu)} gün${h.termin ? ` → termin ${fmtDate(h.termin)}` : ''}` : 'Teslim günü veri yok',
    // Tur 91-E: TL karşılığında kullanılan kur ve kaynağı (sunucu notu: "kıyas kuru 37,50 (sipariş günü kuru)")
    doviz ? h.kurNotu : null,
  ]
    .filter(Boolean)
    .join(' · ')
  const fiyat = (
    <span key="f" className="dui-pivot__deger" title={ipucu || undefined} data-testid="tk-fiyat" data-en-dusuk={enDusuk || undefined}>
      <span className="dui-num">
        {enDusuk && <span className="dui-pivot__nokta" role="img" aria-label="en düşük" />}
        {fiyatMetni(h.birimFiyat) ?? <NoData />} <span className="dui-pivot__alt-satir">{h.paraBirimi}</span>
      </span>
      {(alt.length > 0 || gec) && (
        <span className="dui-num dui-pivot__alt-satir">
          {alt.join(' · ')}
          {gec && (
            <>
              {alt.length > 0 && ' · '}
              <span className="dui-pivot__uyari">{gec}</span>
            </>
          )}
        </span>
      )}
    </span>
  )
  const tutar =
    c.kurDurumu !== 'gecerli' && doviz ? (
      <span key="t" className="dui-pivot__alt-satir">
        —
      </span>
    ) : (
      <span key="t" className="dui-num">
        {doviz ? (h.tlTutar === null ? <NoData /> : `≈ ${fmtInt(h.tlTutar)} TL`) : h.tutar === null ? <NoData /> : `${fmtInt(h.tutar)} TL`}
      </span>
    )
  const out = [fiyat, tutar]
  if (terminAcik)
    out.push(
      <span key="r" className="dui-num">
        {kisaTarih(h.termin) ?? <NoData />}
      </span>,
    )
  return out
}

function TelefonKartlari({ d, sutunlar, satirlar }: { d: TeklifKarsilastirma; sutunlar: TkSutun[]; satirlar: TkSatir[] }) {
  return (
    <div className="dui-stack" data-testid="tk-kartlar">
      {satirlar.map((s) => (
        <Card key={s.kalemId} title={s.kalem ?? '—'} gap="tight">
          <span className="dui-pivot__alt-satir dui-num">
            {[
              s.miktar === null ? null : `${fmtInt(s.miktar)} ${s.birim ?? ''}`.trim(),
              s.sonAlim?.birimFiyat != null ? `son alım ${fiyatMetni(s.sonAlim.birimFiyat)} ${s.sonAlim.paraBirimi ?? ''}`.trim() : null,
              s.istenenTermin ? `termin ${kisaTarih(s.istenenTermin)}` : null,
            ]
              .filter(Boolean)
              .join(' · ')}
          </span>
          <dl className="dui-kv">
            {sutunlar.map((c) => {
              const h = s.hucreler[c.anahtar]
              const enDusuk = s.enDusuk.includes(c.anahtar)
              return [
                <dt key={`${c.anahtar}-a`}>
                  {c.secilen && <Icon name="check" size={14} />} {ad(c)}
                </dt>,
                <dd key={`${c.anahtar}-d`} className="dui-num">
                  {!h ? (
                    <span className="dui-pivot__alt-satir">teklif yok</span>
                  ) : (
                    <>
                      {enDusuk && <span className="dui-pivot__nokta" role="img" aria-label="en düşük" />}
                      {fiyatMetni(h.birimFiyat)} {h.paraBirimi}
                      {!d.tumYerel && !c.yerel && (h.tlBirim !== null ? ` ≈ ${fiyatMetni(h.tlBirim)} TL` : ` · ${kurIfadesi(c)}`)}
                    </>
                  )}
                </dd>,
              ]
            })}
          </dl>
        </Card>
      ))}
      <Card title={d.tumYerel ? 'Toplamlar' : 'Toplamlar · TL karşılığı'} gap="tight">
        <dl className="dui-kv">
          {sutunlar.flatMap((c) => [
            <dt key={`${c.anahtar}-a`}>{ad(c)}</dt>,
            <dd key={`${c.anahtar}-d`} className="dui-num">
              {toplamMetni(c, d.tumYerel)}
            </dd>,
          ])}
        </dl>
      </Card>
      <span className="dui-card__sub dui-num" data-testid="tk-ticari-kartlar">{`Ticari şartlar · ${ticariSayac(d.ticariOzet)}`}</span>
      {sutunlar.map((c) => {
        const tm = toplamMaliyetMetni(c)
        const nb = nakliyeBedeliMetni(c)
        const et = sutunEtiketleri(c, d)
        const kv = (ad: string, v: ReactNode | null) => [
          <dt key={`${ad}-a`}>{ad}</dt>,
          <dd key={`${ad}-d`} className="dui-num">
            {v ?? <NoData />}
          </dd>,
        ]
        return (
          <Card key={c.anahtar} title={`${ad(c)}${et.length ? ` · ${et.join(' · ')}` : ''}`} gap="tight">
            <dl className="dui-kv">
              {kv('Yükleme tipi', yuklemeTipiAdi(c.ticariSartlar.yuklemeTipi))}
              {kv('Nakliye bedeli', nb.deger ? `${nb.deger} ${nb.alt ?? ''}`.trim() : nb.bos === 'veri yok' ? null : nb.bos)}
              {kv('Toplam maliyet', tm.deger ? `${tm.deger}${tm.ek ? ` ${tm.ek}` : ''}` : c.kurDurumu !== 'gecerli' ? 'kur sorunlu' : 'bilinmiyor')}
              {kv('Ödeme koşulu', c.ticariSartlar.odemeKosulu)}
              {kv('Ödeme şekli', null)}
              {kv('Teslim şekli', null)}
              {kv('Teslim günü', teslimGunuHucre(c, true))}
              {kv('Teklif son tarihi', fmtDate(c.ticariSartlar.gecerlilikTarihi))}
            </dl>
          </Card>
        )
      })}
    </div>
  )
}


/** Yönlendirici içinde (uygulama): kalem adı → kalem çekmecesi (pop-up çipe iner; AnalizBagli ile aynı kalıp). */
function KalemlerBagli({ d, orderId, phone, onTedarikci, onKucult }: { d: TeklifKarsilastirma; orderId: number; phone: boolean; onTedarikci: (id: number) => void; onKucult: () => void }) {
  const { open } = useDrawerStack()
  return (
    <Kalemler
      d={d}
      orderId={orderId}
      phone={phone}
      onTedarikci={onTedarikci}
      onKalem={(id) => {
        onKucult()
        open({ kind: 'kalem', id })
      }}
    />
  )
}

/** Yönlendirici içinde (uygulama): fark tablosu satırı → kalem çekmecesi (pop-up çipe iner, tedarikçi başlığıyla aynı). */
function AnalizBagli({ d, onTedarikci, onKucult }: { d: TeklifKarsilastirma; onTedarikci: (id: number) => void; onKucult: () => void }) {
  const { open } = useDrawerStack()
  return (
    <Analiz
      d={d}
      onTedarikci={onTedarikci}
      onKalem={(id) => {
        onKucult()
        open({ kind: 'kalem', id })
      }}
    />
  )
}

function Analiz({ d, onTedarikci, onKalem }: { d: TeklifKarsilastirma; onTedarikci: (id: number) => void; onKalem?: (id: number) => void }) {
  // Tur 36-D: kalem listesinde sınır yok — tamamı, toplam başlıkta (eski "ilk 6 + Tümünü göster" kalktı)
  const farklar = d.enBuyukFark
  const secilenVar = d.sutunlar.some((c) => c.secilen)
  const sutunAdi = (k: string) => {
    const c = d.sutunlar.find((x) => x.anahtar === k)
    return c ? ad(c) : '—'
  }
  const ozetCols: Column<TkSutun>[] = [
    {
      key: 'ad',
      header: 'Tedarikçi',
      cell: (c) =>
        c.tedarikciId !== null ? (
          <EntityLink onOpen={() => onTedarikci(c.tedarikciId as number)} title="Tedarikçi çekmecesini aç">{`${ad(c)}${c.secilen ? ' · seçilen' : ''}`}</EntityLink>
        ) : (
          <span className="dui-truncate" title={c.tedarikci ?? undefined}>{`${ad(c)}${c.secilen ? ' · seçilen' : ''}`}</span>
        ),
      width: 'minmax(180px, 2fr)',
      phoneSlot: 'title',
    },
    {
      key: 'pb',
      // Tur 63-E EK-2: başlık ≤ 15 — tam ad ipucunda
      header: d.tumYerel ? 'Para birimi' : 'PB · kur',
      ...(d.tumYerel ? {} : { info: 'Para birimi · kur' }),
      cell: (c) => {
        const k = d.tumYerel ? null : kurIfadesi(c)
        return [c.paraBirimiHam ?? c.paraBirimi, k?.replace(/^kur /, '')].filter(Boolean).join(' · ')
      },
      width: '140px',
      mono: true,
    },
    { key: 'toplam', header: d.tumYerel ? 'Toplam' : 'Toplam · TL', tur: 'sayi', cell: (c) => (c.kurDurumu !== 'gecerli' || c.toplamTl === null ? '—' : fmtInt(c.toplamTl)), phoneSlot: 'value' },
    {
      key: 'secilen',
      header: 'Seçilene göre',
      cell: (c) => (c.secilen || c.kurDurumu !== 'gecerli' || c.secileneGore === null ? '—' : isaretliTl(c.secileneGore).replace(/ TL$/, '')),
      tur: 'sayi',
      width: '110px',
      mono: true,
    },
    { key: 'endusuk', header: 'En düşük kalem', info: 'En düşük teklifin bu tedarikçide olduğu kalem sayısı', tur: 'sayi', cell: (c) => (c.kurDurumu !== 'gecerli' ? '—' : fmtInt(c.enDusukKalem)) },
    { key: 'termin', header: 'Termine uyan', tur: 'sayi', cell: (c) => (c.termineUyan === null ? <NoData /> : `${fmtInt(c.termineUyan)} / ${fmtInt(c.terminBilinen)}`) },
    { key: 'eksik', header: 'Eksik kalem', tur: 'sayi', cell: (c) => fmtInt(c.eksikKalem) },
  ]
  const farkCols: Column<TkFark>[] = [
    {
      key: 'kalem',
      header: 'Kalem',
      cell: (f) =>
        onKalem && f.kalemId > 0 && f.kalem ? (
          <EntityLink onOpen={() => onKalem(f.kalemId)} title={`en düşük: ${sutunAdi(f.enDusukSutun)}`}>
            {f.kalem}
          </EntityLink>
        ) : (
          <span className="dui-truncate" title={`en düşük: ${sutunAdi(f.enDusukSutun)}`}>{f.kalem ?? '—'}</span>
        ),
      width: 'minmax(180px, 2fr)',
      phoneSlot: 'title',
    },
    { key: 'ed', header: 'En düşük · TL', tur: 'tutar', cell: (f) => fiyatMetni(f.enDusukTl) },
    { key: 'sec', header: 'Seçilen · TL', tur: 'tutar', cell: (f) => fiyatMetni(f.secilenTl) },
    { key: 'fark', header: 'Fark · TL', tur: 'tutar', cell: (f) => fmtInt(f.farkTl), phoneSlot: 'value' },
  ]
  return (
    <div className="dui-modal__scroll" data-testid="tk-analiz">
      <Card
        title="Tedarikçi özeti"
        right={
          <span className="dui-qualifier">
            {fmtInt(d.kalemSayisi)} kalem{d.tumYerel ? '' : ' · TL karşılığı'}{' '}
            <Bilgi label="Tedarikçi özeti: dayanak" title="Dayanak" align="end">
              {d.kural.tl_karsiligi} {d.kural.kur}
            </Bilgi>
          </span>
        }
        gap="tight"
      >
        <DataTable rows={d.sutunlar} columns={ozetCols} rowKey={(c) => c.anahtar} label="Tedarikçi özeti" minWidth={760} />
      </Card>
      <Card
        title="Seçilenle fark · büyükten küçüğe"
        right={
          <span className="dui-qualifier">
            <span data-testid="tk-fark-sayac">{`${fmtInt(farklar.length)} / ${fmtInt(d.enBuyukFark.length)} kalem`}</span> · TL karşılığı{' '}
            <Bilgi label="Seçilenle fark: dayanak" title="Dayanak" align="end">
              Fark = (seçilen − en düşük) × miktar, TL karşılığıyla. {d.kural.en_dusuk}
            </Bilgi>
          </span>
        }
        gap="tight"
      >
        {!secilenVar ? (
          <EmptyState kind="veri-yok" title="Siparişte seçilen tedarikçinin teklifi yok" />
        ) : d.enBuyukFark.length === 0 ? (
          <EmptyState kind="veri-yok" title="Seçilen teklif her kalemde en düşük ya da karşılaştırılamıyor" />
        ) : (
          <>
            <DataTable
              rows={farklar}
              columns={farkCols}
              rowKey={(f) => String(f.kalemId)}
              label="Seçilenle fark en büyük kalemler"
              minWidth={520}
              onOpen={
                onKalem
                  ? (f) => {
                      if (f.kalemId > 0) onKalem(f.kalemId)
                    }
                  : undefined
              }
            />
          </>
        )}
      </Card>
    </div>
  )
}
