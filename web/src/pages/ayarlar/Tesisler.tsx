/**
 * Tur 78 — Ayarlar › Tanımlar › Tesisler. Tesis kodu değişmez, yalnız adlandırılır. Ad önceliği sunucuda: panel adı >
 * dökümdeki ad > kod; ekrandaki etiket ve kaynak rozeti uçtan gelir (`etiket`, `ad_kaynak`), burada türetilmez.
 * Liste sessiz kesilmez: `toplam` bitene dek tüm sayfalar okunur; süzme ve sayfalama istemcide. Sayfa boyu ekran
 * yüksekliğinden gelir: boş alan satırı uzatarak değil daha çok satır göstererek dolar, iç kayan kutu yok.
 */
import { Fragment, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { apiGet } from '../../api/client'
import { errorText } from '../../components/ErrorBox'
import { TESIS_ALANI } from '../../shell/filters'
import { TesisBaglantisi } from '../../drawer/TesisBaglantisi'
import { formatF } from '../../shell/suzgec'
import {
  Button,
  Chip,
  Card,
  EmptyState,
  Input,
  MQ_PHONE,
  MQ_TABLET_DOWN,
  MetricStrip,
  MiniTable,
  NoData,
  Select,
  StatusBadge,
  TabloSayfaGezgini,
  TextInput,
  fmtDate,
  fmtInt,
  katla,
  useMedia,
  useTabloSayfasi,
} from '../../ui'
import { ResultNote } from '../yonetim/durum'
import { arr, num, obj, str, useInvalidateData, useSend } from '../yonetim/istek'

/** Sunucunun azami sayfa boyu ve panel adı sınırı (`settings_.py`). */
const SAYFA_BOYUTU = 500
export const PANEL_ADI_EN_COK = 120

export type AdKaynak = 'panel' | 'dokum' | 'kod'

export interface TesisSatiri {
  tesis_id: number
  company_id: number
  company_code: string
  company_name: string
  tesis_kodu: string
  aciklama: string | null
  ad_panel: string | null
  etiket: string
  /** null = uç söylemedi; 0 yazılmaz */
  kalem: number | null
  son_veri: string | null
  ad_kaynak: AdKaynak
}

export interface TesisOzeti {
  firma: number | null
  adsiz: number | null
  kalem_atanmis: number | null
  kalem_atanmamis: number | null
  boyut_acik: boolean
}

export interface TesisListesi {
  toplam: number | null
  ozet: TesisOzeti | null
  tesisler: TesisSatiri[]
}

function parseSatir(x: unknown): TesisSatiri[] {
  const o = obj(x)
  const tesis_id = num(o?.tesis_id)
  const company_id = num(o?.company_id)
  if (!o || tesis_id === null || company_id === null) return []
  const kod = str(o.tesis_kodu) ?? ''
  const kaynak = str(o.ad_kaynak)
  return [
    {
      tesis_id,
      company_id,
      company_code: str(o.company_code) ?? '',
      company_name: str(o.company_name) ?? '',
      tesis_kodu: kod,
      aciklama: str(o.aciklama),
      ad_panel: str(o.ad_panel),
      etiket: str(o.etiket) ?? kod,
      kalem: num(o.kalem),
      son_veri: str(o.son_veri),
      ad_kaynak: kaynak === 'panel' || kaynak === 'dokum' ? kaynak : 'kod',
    },
  ]
}

function parseOzet(x: unknown): TesisOzeti | null {
  const o = obj(x)
  if (!o) return null
  return {
    firma: num(o.firma),
    adsiz: num(o.adsiz),
    kalem_atanmis: num(o.kalem_atanmis),
    kalem_atanmamis: num(o.kalem_atanmamis),
    boyut_acik: o.boyut_acik === true,
  }
}

/** Tüm sayfalar: `toplam`a ulaşılana ya da boş sayfa gelene dek. */
async function tumTesisler(signal?: AbortSignal): Promise<TesisListesi> {
  const tesisler: TesisSatiri[] = []
  let okunan = 0
  let toplam: number | null = null
  let ozet: TesisOzeti | null = null
  for (let sayfa = 1; ; sayfa += 1) {
    const yanit = obj(await apiGet('/api/settings/tesisler', { query: { sayfa, boyut: SAYFA_BOYUTU } }, signal))
    const ham = arr(yanit?.tesisler)
    if (sayfa === 1) {
      toplam = num(yanit?.toplam)
      ozet = parseOzet(yanit?.ozet)
    }
    okunan += ham.length
    tesisler.push(...ham.flatMap(parseSatir))
    if (ham.length === 0 || toplam === null || okunan >= toplam) break
  }
  return { toplam, ozet, tesisler }
}

export function tesisAramaMetni(t: TesisSatiri): string {
  return katla([t.tesis_kodu, t.aciklama, t.ad_panel, t.etiket, t.company_code, t.company_name].filter(Boolean).join(' '))
}

/** Yardım metni rozetin ipucu ve ekran okuyucu adı: alan altına ikinci satır olarak yazılınca satır 80 px'e çıkıyor, ekrana daha az tesis sığıyordu. */
const KAYNAK_ROZET: Record<AdKaynak, { metin: string; yardim: string }> = {
  panel: { metin: 'panel', yardim: 'Panel adı kullanılıyor' },
  dokum: { metin: 'döküm', yardim: 'Dökümdeki ad kullanılıyor' },
  kod: { metin: 'kod', yardim: 'Ad yok, kod gösteriliyor' },
}

function KaynakRozeti({ kaynak }: { kaynak: AdKaynak }) {
  const r = KAYNAK_ROZET[kaynak]
  return (
    <span title={r.yardim} data-testid="tesis-ad-kaynak" data-kaynak={kaynak}>
      <StatusBadge kind={kaynak === 'kod' ? 'uyari' : 'normal'} icon={kaynak === 'kod' ? 'triangle-alert' : kaynak === 'panel' ? 'tag' : 'file-spreadsheet'}>
        <span className="dui-sr">{r.yardim}: </span>
        {r.metin}
      </StatusBadge>
    </span>
  )
}

/** Alandan çıkınca kaydeder; Enter = çıkış, Esc = vazgeç. Boş bırakılırsa panel adı temizlenir (dökümdeki ada döner). */
function PanelAdiAlani({
  tesis,
  busy,
  onKaydet,
}: {
  tesis: TesisSatiri
  busy: boolean
  onKaydet: (t: TesisSatiri, ad: string) => void
}) {
  const sunucu = tesis.ad_panel ?? ''
  const [deger, setDeger] = useState(sunucu)
  const [gelen, setGelen] = useState(sunucu)
  const vazgecildi = useRef(false)
  if (gelen !== sunucu) {
    setGelen(sunucu)
    setDeger(sunucu)
  }
  return (
    <>
      <TextInput
        value={deger}
        maxLength={PANEL_ADI_EN_COK}
        placeholder="Panel adı yaz"
        aria-label={`Panel adı, ${tesis.company_code} / ${tesis.tesis_kodu}`}
        autoComplete="off"
        aria-busy={busy}
        onChange={(e) => setDeger(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            e.currentTarget.blur()
          } else if (e.key === 'Escape') {
            vazgecildi.current = true
            setDeger(sunucu)
            e.currentTarget.blur()
          }
        }}
        onBlur={() => {
          if (vazgecildi.current) {
            vazgecildi.current = false
            return
          }
          const yeni = deger.trim()
          if (yeni === sunucu.trim()) {
            setDeger(sunucu)
            return
          }
          onKaydet(tesis, yeni)
        }}
      />
      {busy && (
        <span className="dui-sr" role="status">
          Kaydediliyor
        </span>
      )}
    </>
  )
}

export function useEkranYuksekligi(): number {
  return useSyncExternalStore(
    (haber) => {
      window.addEventListener('resize', haber)
      return () => window.removeEventListener('resize', haber)
    },
    () => window.innerHeight,
  )
}

/** Ölçüm 2026-11-04: liste dışındaki yükseklik ve bir öğenin yüksekliği (px). */
const TABLO_UST = 415
const SATIR_Y = 53
const KART_UST = 570
const KART_Y = 149

/** Geniş ekranda satır, dar ekranda kart sayısı ekran yüksekliğinden; telefonda tasarımdaki 5 kart. */
export function tesisSayfaBoyu(yukseklik: number, telefon: boolean, dar: boolean, ikiSutun: boolean): number {
  if (telefon) return 5
  if (dar) {
    const satir = Math.max(2, Math.floor((yukseklik - KART_UST) / KART_Y))
    return ikiSutun ? satir * 2 : satir
  }
  return Math.min(25, Math.max(5, Math.floor((yukseklik - TABLO_UST) / SATIR_Y)))
}

/** Tablo hücresi satır kırmaz: uzun ad (en çok 120 karakter) tabloyu yana taşırmasın diye `dui-hucre-alt` ile sarar ve
 *  boşluksuz metinde her 12 karakterde kırılabilir nokta verir; metin aynı kalır. Kısa ad normal hücre metnidir. */
function Kirilir({ metin, hucrede = false }: { metin: string; hucrede?: boolean }) {
  const parcalar = metin.match(/.{1,12}/gu) ?? []
  return (
    <span className={hucrede && metin.length > 32 ? 'dui-hucre-alt' : undefined} title={metin.length > 32 ? metin : undefined}>
      {parcalar.map((p, i) => (
        <Fragment key={i}>
          {i > 0 && <wbr />}
          {p}
        </Fragment>
      ))}
    </span>
  )
}

function hucreNoData(v: string | null) {
  return v ? <Kirilir metin={v} hucrede /> : <NoData />
}

export function TesislerBolumu() {
  const send = useSend()
  const tazele = useInvalidateData()
  const q = useQuery({
    queryKey: ['api', '/api/settings/tesisler', 'tum-sayfalar'],
    queryFn: ({ signal }) => tumTesisler(signal),
  })
  const [ara, setAra] = useState('')
  const [firma, setFirma] = useState('')
  const [adsizlar, setAdsizlar] = useState(false)
  const [kayitta, setKayitta] = useState<number | null>(null)
  const [hata, setHata] = useState<string | null>(null)

  const telefon = useMedia(MQ_PHONE)
  const dar = useMedia(MQ_TABLET_DOWN)
  const ikiSutun = useMedia('(min-width: 1024px)')
  const yukseklik = useEkranYuksekligi()

  const liste = useMemo(() => q.data?.tesisler ?? [], [q.data])
  const firmalar = useMemo(() => {
    const m = new Map<number, string>()
    for (const t of liste) if (!m.has(t.company_id)) m.set(t.company_id, `${t.company_code} - ${t.company_name}`)
    return [...m].map(([id, ad]) => ({ value: String(id), label: ad }))
  }, [liste])
  const anahtar = katla(ara.trim())
  const suzulen = useMemo(
    () =>
      liste.filter(
        (t) =>
          (!firma || String(t.company_id) === firma) &&
          (!adsizlar || t.ad_kaynak === 'kod') &&
          (!anahtar || tesisAramaMetni(t).includes(anahtar)),
      ),
    [liste, firma, adsizlar, anahtar],
  )
  const sayfa = useTabloSayfasi(suzulen, tesisSayfaBoyu(yukseklik, telefon, dar, ikiSutun), `${anahtar}|${firma}|${adsizlar}`)

  async function kaydet(t: TesisSatiri, ad: string) {
    setKayitta(t.tesis_id)
    setHata(null)
    try {
      await send(
        'PUT',
        '/api/settings/tesisler/{tesis_id}',
        { path: { tesis_id: t.tesis_id }, body: { ad_panel: ad || null } },
        ['/api/settings/tesisler'],
      )
      void tazele()
    } catch (e) {
      setHata(`${t.company_code} / ${t.tesis_kodu} kaydedilemedi: ${errorText(e)}`)
    } finally {
      setKayitta(null)
    }
  }

  if (q.isLoading) return <StatusBadge kind="yukleniyor">Tesisler yükleniyor</StatusBadge>
  if (q.isError) return <ResultNote ok={false}>{errorText(q.error)}</ResultNote>
  if (liste.length === 0) {
    return <EmptyState kind="veri-yok" title="Henüz tesis yok, tesis kolonlu Excel yüklenince burada listelenir" testId="tesis-bos" />
  }

  const oz = q.data?.ozet ?? null
  const atanmamisAdres = `/siparisler?f=${encodeURIComponent(formatF({ alan: TESIS_ALANI, degerler: [], bos: true }))}`
  const adsizVar = (oz?.adsiz ?? 0) > 0
  // Telefonda üç dar sütun: "Atanmamış kalem" etikette kesilirdi, "kalem" alt satıra iner
  const atanmamisAdi = telefon ? 'Atanmamış' : 'Atanmamış kalem'

  return (
    <div className="dui-stack" data-testid="ayar-tesisler">
      <MetricStrip
        label="Tesis özeti"
        width={telefon ? 900 : undefined}
        items={[
          {
            key: 'tesis',
            label: 'Tesis',
            value: q.data?.toplam == null ? null : fmtInt(q.data.toplam),
            sub:
              telefon || oz?.firma == null || oz.kalem_atanmis == null
                ? undefined
                : `${fmtInt(oz.firma)} firmada, ${fmtInt(oz.kalem_atanmis)} kalemden`,
          },
          {
            key: 'adsiz',
            label: 'Adsız',
            value: oz?.adsiz == null ? null : fmtInt(oz.adsiz),
            mark: adsizVar ? 'dikkat' : undefined,
            sub:
              adsizVar || adsizlar ? (
                <Chip active={adsizlar} onClick={() => setAdsizlar((a) => !a)}>
                  {adsizlar ? 'Tümünü göster' : 'Yalnız adsızlar'}
                </Chip>
              ) : telefon ? undefined : (
                'Ekranda kod görünmüyor'
              ),
          },
          {
            key: 'atanmamis',
            label: oz?.boyut_acik ? (
              <Link className="dui-link" to={atanmamisAdres}>
                {atanmamisAdi}
              </Link>
            ) : (
              atanmamisAdi
            ),
            value: oz?.kalem_atanmamis == null ? null : fmtInt(oz.kalem_atanmamis),
            sub: telefon ? 'kalem' : 'Tesis kodu boş, hiçbir tesise girmez',
          },
        ]}
      />
      <div className="dui-card__sub">Ad önceliği: panel adı, dökümdeki ad, tesis kodu. Panel adı alandan çıkınca kaydedilir.</div>
      <div className="dui-toolbar">
        <Input
          icon="search"
          label="Tesis ara"
          type="search"
          value={ara}
          onChange={(e) => setAra(e.target.value)}
          placeholder={telefon ? 'Tesis ara' : 'Kod ya da ad ara'}
          size={telefon ? 10 : undefined}
          autoComplete="off"
          data-testid="tesis-ara"
        />
        <Select
          aria-label="Firma"
          value={firma}
          onChange={(e) => setFirma(e.target.value)}
          options={[{ value: '', label: `Tüm firmalar (${fmtInt(firmalar.length)})` }, ...firmalar]}
        />
        {!telefon && <span className="dui-card__sub">Sıralama: firma, tesis kodu</span>}
      </div>
      {hata && <ResultNote ok={false}>{hata}</ResultNote>}
      {suzulen.length === 0 ? (
        <EmptyState
          kind="suzgecle-bos"
          title="Bu süzgeçle tesis yok"
          action={
            <Button
              variant="ghost"
              onClick={() => {
                setAra('')
                setFirma('')
                setAdsizlar(false)
              }}
            >
              Süzgeçleri temizle
            </Button>
          }
        />
      ) : dar ? (
        <div className="dui-pano">
        <div className={ikiSutun ? 'dui-grid-2' : 'dui-stack'} role="list" aria-label="Tesis listesi" data-testid="tesis-kartlari">
          {sayfa.gorunen.map((t) => (
            <div role="listitem" key={t.tesis_id} data-testid={`tesis-kart-${t.tesis_id}`}>
              <Card gap="tight">
                <div className="dui-toolbar">
                  <h2 className="dui-card__title">
                    {oz?.boyut_acik ? <TesisBaglantisi id={t.tesis_id}><Kirilir metin={t.etiket} /></TesisBaglantisi> : <Kirilir metin={t.etiket} />}
                  </h2>
                  <KaynakRozeti kaynak={t.ad_kaynak} />
                  <Button
                    variant="ghost"
                    icon="x"
                    label={`${t.company_code} / ${t.tesis_kodu} adını temizle`}
                    disabled={!t.ad_panel || kayitta === t.tesis_id}
                    onClick={() => void kaydet(t, '')}
                  />
                </div>
                <div className="dui-card__sub">
                  {t.company_name} · <span className="dui-num">{t.kalem === null ? 'veri yok' : fmtInt(t.kalem)}</span> kalem · son veri{' '}
                  <span className="dui-num">{fmtDate(t.son_veri) ?? 'veri yok'}</span>
                </div>
                <PanelAdiAlani tesis={t} busy={kayitta === t.tesis_id} onKaydet={(x, ad) => void kaydet(x, ad)} />
              </Card>
            </div>
          ))}
        </div>
        </div>
      ) : (
        <MiniTable
          tabloAdi="Tesis listesi"
          head={['Firma', 'Tesis kodu', 'Dökümdeki ad', 'Panel adı', 'Ekranda görünen', 'Kalem', 'Son veri', 'Eylem']}
          turler={['metin', 'kod', 'metin', 'metin', 'metin', 'sayi', 'tarih', 'durum']}
          rows={sayfa.gorunen.map((t) => ({
            key: String(t.tesis_id),
            cells: [
              <Kirilir key="f" hucrede metin={t.company_name && t.company_name !== t.company_code ? `${t.company_code} - ${t.company_name}` : t.company_code} />,
              <span className="dui-num" key="k">
                {t.tesis_kodu}
              </span>,
              hucreNoData(t.aciklama),
              <PanelAdiAlani key="p" tesis={t} busy={kayitta === t.tesis_id} onKaydet={(x, ad) => void kaydet(x, ad)} />,
              <span className="dui-toolbar" key="e">
                {oz?.boyut_acik ? <TesisBaglantisi id={t.tesis_id}><Kirilir hucrede metin={t.etiket} /></TesisBaglantisi> : <Kirilir hucrede metin={t.etiket} />}
                <KaynakRozeti kaynak={t.ad_kaynak} />
              </span>,
              t.kalem === null ? <NoData key="n" /> : fmtInt(t.kalem),
              hucreNoData(fmtDate(t.son_veri)),
              <Button
                key="t"
                variant="ghost"
                icon="x"
                aria-label={`${t.company_code} / ${t.tesis_kodu} adını temizle`}
                disabled={!t.ad_panel || kayitta === t.tesis_id}
                onClick={() => void kaydet(t, '')}
              >
                Adı temizle
              </Button>,
            ],
          }))}
        />
      )}
      {suzulen.length > 0 && <TabloSayfaGezgini s={sayfa} ad="Tesis listesi" />}
    </div>
  )
}
