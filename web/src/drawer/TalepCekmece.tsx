import { useContext, type ReactNode } from 'react'
import { FiltreliTotalList } from '../ui/TotalList'
import { useNavigate } from 'react-router'
import { useApiGet } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { MeContext } from '../auth/MeContext'
import { ekranAcik, ozelAcik } from '../auth/yetki'
import {
  Bilgi,
  Button,
  DataTable,
  EmptyState,
  EntityLink,
  MetricStrip,
  NoData,
  SectionHead,
  Skeleton,
  StatusBadge,
  fmtAmount,
  fmtDate,
  fmtInt,
  fmtOne,
  type Column,
  fmtAnlamli,
} from '../ui'
import { arr, bool, num, obj, str } from '../pages/satinalma/kapsam'
import { TesisNotu } from '../shell/SuzgecKapsami'
import type { DrawerRef } from './drawerState'

type OnOpen = (r: DrawerRef) => void

/**
 * Talep çekmecesi (Tur 36-B · Mesaj 23 + Mesaj 25 r2): Özet (süreç) · Kalemler · Teklifler · Siparişler · Onay akışı.
 * Veri tek uçtan: GET /api/talepler/{req_id} (firma + sütun kuralı gölge görünümden; görünmeyen talep 404). Durum her
 * zaman "veri yok" (M23 cevap 1); çok kalemde teklif/sipariş kalem başlığıyla gruplu, teklifi/siparişi olmayan kalem de
 * görünür (cevap 2). Talepçi adı herkese görünür; kişi çekmecesi bağlantısı yalnız `ekip.kisi` açıkken.
 */
export interface TalepKalemi {
  anahtar: string
  /** Tur 45-B: talep kalemi satır no (kaynak dosyanın) */
  satirNo: number | null
  urunId: number | null
  urunKodu: string | null
  urunAdi: string | null
  miktar: number | null
  birim: string | null
}
export interface TalepTeklifi {
  id: number
  tedarikciId: number | null
  tedarikci: string | null
  fiyat: number | null
  paraBirimi: string | null
  tarih: string | null
  secilen: boolean
  /** Tur 45-B: teklif no (RFQ) + ticari şartlar */
  teklifNo: string | null
  odemeKosulu: string | null
  teslimGunu: number | null
  sonTarih: string | null
}
export interface TalepSiparisi {
  siparisId: number
  siparisNo: string | null
  siparisKalemId: number | null
  tedarikciId: number | null
  tedarikci: string | null
  tarih: string | null
  tutarTl: number | null
  kurYok: boolean
  talepGun: number | null
  /** Tur 36-B2: gün hangi tarihten ('siparis_tarihi' | 'onay_tarihi' — dönem tarihi kuralı) */
  gunTarihi: string | null
  /** Tur 36-B2: negatif süre = tutarsız tarih (hesap dışı; ekranda "−N gün" asla) */
  tutarsiz: boolean
}
export interface TalepGrubu<T> {
  kalemAnahtar: string | null
  satirlar: T[]
}
export interface TalepVeri {
  id: number
  talepNo: string | null
  firmaId: number | null
  firma: string | null
  talepTarihi: string | null
  talepEden: string | null
  talepEdenKisiId: string | null
  talepTipi: string | null
  departman: string | null
  /** Tur 45-B: talep notu */
  notlar: string | null
  /** Tur 77: kaydın bir kısmı yetki dışında; yalnız bit, adet ve tutar yok */
  kismi: boolean
  eksikAlanlar: string[]
  /** Tur 94-E Z: sunucu talep durumu, ihtiyaç tarihi, masraf yeri gönderirse satır/kutu; göndermezse "raporunda yok" listesi */
  durumDeger: string | null
  ihtiyacTarihi: string | null
  masrafYeri: string | null
  durumNeden: string | null
  kalemler: TalepKalemi[]
  teklifGruplari: TalepGrubu<TalepTeklifi>[]
  siparisGruplari: TalepGrubu<TalepSiparisi>[]
  ozet: {
    kalem: number | null
    teklif: number | null
    siparis: number | null
    talepGun: number | null
    talepGunTarihi: string | null
    tutarsiz: number
    /** Tur 49-Z: bağlı sipariş var ama veri yetkisi dışında (yalnız VAR/YOK; sipariş ayrıntısı gelmez) */
    yetkiDisi: boolean
  }
  onayNeden: string | null
  /** Tur 94-E: sunucu onay zinciri gönderdi mi (durum `veri_yok` değil) — yoksa Onay akışı sekmesi gizli */
  onayVar: boolean
}

/** Süre gösterilebilir mi: negatif gün (eski sunucu) asla ekrana çıkmaz — tutarsız tarih sayılır. */
const gecerliGun = (v: unknown): number | null => {
  const n = num(v)
  return n !== null && n >= 0 ? n : null
}
const negatifGun = (v: unknown): boolean => {
  const n = num(v)
  return n !== null && n < 0
}

const pid = (v: unknown): number | null => {
  const n = num(v)
  return n !== null && Number.isInteger(n) && n > 0 ? n : null
}

export function parseTalep(d: unknown): TalepVeri | null {
  const root = obj(d)
  const t = obj(root?.talep)
  const id = pid(t?.id)
  if (!root || !t || id === null) return null
  const firma = obj(t.firma)
  const o = obj(root.ozet)
  return {
    id,
    talepNo: str(t.talep_no),
    firmaId: pid(firma?.id),
    firma: str(firma?.ad) ?? str(firma?.kod),
    talepTarihi: str(t.talep_tarihi),
    talepEden: str(t.talep_eden),
    talepEdenKisiId: str(t.talep_eden_kisi_id),
    talepTipi: str(t.talep_tipi),
    departman: str(t.departman),
    notlar: str(t.notlar),
    kismi: t.kismi === true,
    eksikAlanlar: Array.isArray(root.eksik_alanlar) ? root.eksik_alanlar.map(str).filter((x): x is string => x !== null) : [],
    durumDeger: str(obj(root.durum)?.deger),
    ihtiyacTarihi: str(t.ihtiyac_tarihi),
    masrafYeri: str(t.masraf_yeri),
    durumNeden: str(obj(root.durum)?.neden),
    kalemler: arr(root.kalemler).map((k) => ({
      anahtar: str(k.anahtar) ?? '',
      satirNo: num(k.satir_no),
      urunId: pid(k.urun_id),
      urunKodu: str(k.urun_kodu),
      urunAdi: str(k.urun_adi),
      miktar: num(k.miktar),
      birim: str(k.birim),
    })),
    teklifGruplari: arr(root.teklif_gruplari).map((g) => ({
      kalemAnahtar: str(g.kalem_anahtar),
      satirlar: arr(g.teklifler).flatMap((q) => {
        const qid = pid(q.id)
        return qid === null
          ? []
          : [
              {
                id: qid,
                tedarikciId: pid(q.tedarikci_id),
                tedarikci: str(q.tedarikci),
                fiyat: num(q.fiyat),
                paraBirimi: str(q.para_birimi),
                tarih: str(q.tarih),
                secilen: bool(q.secilen) ?? false,
                teklifNo: str(q.teklif_no),
                odemeKosulu: str(q.odeme_kosulu),
                teslimGunu: num(q.teslim_gunu),
                sonTarih: str(q.son_tarih),
              },
            ]
      }),
    })),
    siparisGruplari: arr(root.siparis_gruplari).map((g) => ({
      kalemAnahtar: str(g.kalem_anahtar),
      satirlar: arr(g.siparisler).flatMap((s) => {
        const sid = pid(s.siparis_id)
        return sid === null
          ? []
          : [
              {
                siparisId: sid,
                siparisNo: str(s.siparis_no),
                siparisKalemId: pid(s.siparis_kalem_id),
                tedarikciId: pid(s.tedarikci_id),
                tedarikci: str(s.tedarikci),
                tarih: str(s.tarih),
                tutarTl: num(s.tutar_tl),
                kurYok: bool(s.kur_yok) ?? false,
                talepGun: gecerliGun(s.talepten_gun),
                gunTarihi: str(s.gun_tarihi),
                tutarsiz: (bool(s.tutarsiz_tarih) ?? false) || negatifGun(s.talepten_gun),
              },
            ]
      }),
    })),
    ozet: {
      kalem: num(o?.kalem),
      teklif: num(o?.teklif),
      siparis: num(o?.siparis),
      talepGun: gecerliGun(o?.talepten_siparise_gun),
      talepGunTarihi: str(o?.talepten_siparise_tarih),
      tutarsiz: (num(o?.tutarsiz_tarih) ?? 0) + (negatifGun(o?.talepten_siparise_gun) ? 1 : 0),
      yetkiDisi: bool(o?.yetki_disi_siparis) ?? false,
    },
    onayNeden: str(obj(root.onay_akisi)?.neden),
    onayVar: ((d) => d !== null && d !== 'veri_yok')(str(obj(root.onay_akisi)?.durum)),
  }
}

export function useTalep(id: number) {
  const q = useApiGet('/api/talepler/{req_id}', { path: { req_id: id } })
  return { q, t: q.data ? parseTalep(q.data) : null }
}

/** Sekme rozetleri (sayı yoksa yazılmaz). */
export function talepSayilari(data: unknown): Partial<Record<string, number | null>> {
  const t = data === undefined ? null : parseTalep(data)
  return t
    ? {
        kalemler: t.ozet.kalem,
        teklifler: t.ozet.teklif,
        siparisler: t.ozet.siparis,
        // Tur 94-E: anahtar var = Onay akışı sekmesi görünür (rozet yok: null)
        ...(t.onayVar ? { onay: null } : {}),
      }
    : {}
}

export function talepBasligi(data: unknown): string | null {
  const t = parseTalep(data)
  return t?.talepNo ? `Talep ${t.talepNo}` : null
}

function kalemAdi(k: TalepKalemi | undefined): string {
  if (!k) return 'Kalemi eşlenmeyen'
  return k.urunAdi ?? k.urunKodu ?? 'Ürün adı yok'
}
function miktarMetni(v: number | null, birim: string | null): string | null {
  return v === null ? null : `${fmtOne(v)} ${birim ?? ''}`.trim()
}

/** Kişi çekmecesi bağlantısı: `ekip.kisi` VE `ekip` ekranı açık (Tur 36-B2 Ş3: bağlantı /ekip'e gider, ekran kapalıysa
 * 403'e düşerdi) ve sunucu kimliği verdiyse; değilse düz ad (ad herkese görünür — KARAR). */
function TalepEden({ t }: { t: TalepVeri }) {
  const me = useContext(MeContext)
  const navigate = useNavigate()
  if (!t.talepEden) return <NoData />
  const kisiAcik = me ? ozelAcik(me, 'ekip.kisi') && ekranAcik(me, 'ekip') : false
  if (!kisiAcik || !t.talepEdenKisiId) return <>{t.talepEden}</>
  return (
    <EntityLink
      onOpen={() =>
        navigate({
          pathname: '/ekip',
          search: `?rol=talepci&kisi=${encodeURIComponent(t.talepEdenKisiId as string)}`,
        })
      }
      title="Kişi çekmecesini aç"
    >
      {t.talepEden}
    </EntityLink>
  )
}

/** Başlık altı: talep eden · firma · tarih · talep tipi. */
export function TalepSub({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const { t } = useTalep(id)
  if (!t) return null
  return (
    <span>
      <TalepEden t={t} />
      {' · '}
      {t.firmaId !== null ? <EntityLink onOpen={() => onOpen({ kind: 'firma', id: t.firmaId as number })}>{t.firma ?? `Firma #${t.firmaId}`}</EntityLink> : (t.firma ?? <NoData />)}
      {t.talepTarihi && ` · ${fmtDate(t.talepTarihi)}`}
      {t.talepTipi && ` · ${t.talepTipi}`}
    </span>
  )
}

function Durum({ t, children }: { t: ReturnType<typeof useTalep>; children: (v: TalepVeri) => ReactNode }) {
  if (t.q.isPending) return <Skeleton layout="kart" label="Talep yükleniyor" />
  if (t.q.isError)
    return (
      <EmptyState kind="veri-yok" title="Talep bulunamadı ya da görme yetkiniz yok" action={<Button onClick={() => void t.q.refetch()}>Tekrar dene</Button>}>
        {errorText(t.q.error)}
      </EmptyState>
    )
  if (!t.t) return <EmptyState kind="veri-yok" title="Talep kaydı okunamadı" />
  return <>{children(t.t)}</>
}


function Ozet({ t, onOpen, dizin }: { t: TalepVeri; onOpen: OnOpen; dizin: ReactNode }) {
  const ilkSiparis = t.siparisGruplari
    .flatMap((g) => g.satirlar)
    .filter((s) => s.tarih)
    .sort((a, b) => (a.tarih as string).localeCompare(b.tarih as string))[0]
  // Tur 94-E Z: içeri aktarılmamış alan satır/kutu olmaz, alttaki listeye girer. Sunucu işareti: onay_akisi `veri_yok` ·
  // durum değeri yok · ihtiyaç tarihi / masraf yeri değeri yok (sunucu ikisini `eksik_alanlar`a koyar). Aktarılan ama bu
  // talepte boş alan (talep tipi, departman, not…) satırında "veri yok" kalır, listeye girmez.
  const yokAlanlar = [
    ...(t.durumDeger === null ? ['Durum'] : []),
    ...(t.ihtiyacTarihi === null ? ['İhtiyaç tarihi'] : []),
    ...(t.masrafYeri === null ? ['Masraf yeri'] : []),
    ...(t.onayVar ? [] : ['Onay']),
  ]
  return (
    <>
      <TesisNotu kayitKismi={t.kismi} />
      <MetricStrip
        label="Talep özeti"
        items={[
          { key: 'kalem', label: 'Kalem', value: fmtInt(t.ozet.kalem) },
          { key: 'teklif', label: 'Teklif', value: fmtInt(t.ozet.teklif) },
          { key: 'siparis', label: 'Sipariş', value: fmtInt(t.ozet.siparis) },
          {
            key: 'gun',
            label: 'Talepten siparişe',
            value: t.ozet.talepGun === null ? null : fmtInt(t.ozet.talepGun),
            unit: 'gün',
            sub: t.ozet.talepGunTarihi === 'onay_tarihi' ? 'ilk sipariş · onay tarihinden' : 'ilk sipariş',
            info: t.ozet.tutarsiz > 0 ? `Tutarsız tarih: ${fmtInt(t.ozet.tutarsiz)} sipariş kalemi (sipariş talepten önce; hesaba girmez)` : undefined,
          },
          ...(t.onayVar ? [{ key: 'onay', label: 'Onay', value: null, info: t.onayNeden ?? undefined }] : []),
          ...(t.durumDeger !== null ? [{ key: 'durum', label: 'Durum', value: t.durumDeger }] : []),
        ]}
      />
      <SectionHead title="Süreç" info={`Yalnız tarihi olan adımlar; aradaki gün takvim günüdür.${t.onayVar ? '' : ' Onay bilgisi talep raporunda yok.'}`} />
      <p className="dui-sentence__rule" data-testid="talep-surec">
        Talep <span className="dui-num">{fmtDate(t.talepTarihi) ?? 'veri yok'}</span>
        {ilkSiparis && t.ozet.talepGun !== null && (
          <>
            {' → '}
            <span className="dui-num">{fmtInt(t.ozet.talepGun)} gün</span>
            {' → Sipariş '}
            <span className="dui-num">{fmtDate(ilkSiparis.tarih)}</span>
          </>
        )}
        {!ilkSiparis && t.ozet.yetkiDisi && (
          <>
            {t.ozet.talepGun !== null && (
              <>
                {' → '}
                <span className="dui-num">{fmtInt(t.ozet.talepGun)} gün</span>
              </>
            )}
            {' → Siparişe döndü · yetki dışı sipariş'}
          </>
        )}
        {!ilkSiparis && !t.ozet.yetkiDisi && ' · henüz sipariş yok'}
      </p>
      <dl className="dui-kv" data-testid="talep-bilgileri">
        <dt>Firma</dt>
        <dd>
          {t.firmaId !== null ? (
            <EntityLink onOpen={() => onOpen({ kind: 'firma', id: t.firmaId as number })}>{t.firma ?? `Firma #${t.firmaId}`}</EntityLink>
          ) : (
            (t.firma ?? <NoData />)
          )}
        </dd>
        <dt>Talep tarihi</dt>
        <dd className="dui-num">{fmtDate(t.talepTarihi) ?? <NoData />}</dd>
        <dt>Talep sahibi</dt>
        <dd>
          <TalepEden t={t} />
        </dd>
        <dt>Talep tipi</dt>
        <dd>{t.talepTipi ?? <NoData />}</dd>
        <dt>Departman</dt>
        <dd>{t.departman ?? <NoData />}</dd>
        <dt>Not</dt>
        <dd>{t.notlar ?? <NoData />}</dd>
        {t.ihtiyacTarihi !== null && (
          <>
            <dt>İhtiyaç tarihi</dt>
            <dd className="dui-num">{fmtDate(t.ihtiyacTarihi) ?? t.ihtiyacTarihi}</dd>
          </>
        )}
        {t.masrafYeri !== null && (
          <>
            <dt>Masraf yeri</dt>
            <dd>{t.masrafYeri}</dd>
          </>
        )}
      </dl>
      {yokAlanlar.length > 0 && (
        <span className="dui-qualifier" data-testid="talep-eksik">
          {fmtInt(yokAlanlar.length)} alan talep raporunda yok <Bilgi label="Eksik alanlar">{yokAlanlar.join(', ')}</Bilgi>
        </span>
      )}
      {dizin}
    </>
  )
}

function Kalemler({ t, onOpen }: { t: TalepVeri; onOpen: OnOpen }) {
  const teklifSay = new Map(t.teklifGruplari.map((g) => [g.kalemAnahtar, g.satirlar.length]))
  const sip = new Map(t.siparisGruplari.map((g) => [g.kalemAnahtar, g.satirlar]))
  const cols: Column<TalepKalemi>[] = [
    // Tur 45-B: kaynak dosyanın kalem satır no'su (eski başlık kaydında yok → veri yok)
    { key: 'satir', header: 'Satır', compact: 'sub', tur: 'sayi', cell: (k) => (k.satirNo === null ? <NoData /> : fmtInt(k.satirNo)) },
    {
      key: 'malzeme',
      header: 'Malzeme',
      compact: 'id',
      text: (k) => kalemAdi(k),
      cell: (k) => (k.urunId !== null ? <EntityLink onOpen={() => onOpen({ kind: 'urun', id: k.urunId as number })}>{kalemAdi(k)}</EntityLink> : kalemAdi(k)),
      width: 'minmax(160px, 2fr)',
      phoneSlot: 'title',
    },
    {
      key: 'teklif',
      header: 'Teklif',
      compact: 'value',
      cell: (k) => fmtInt(teklifSay.get(k.anahtar) ?? 0), // gercek-sifir: sayaçta olmayan anahtar = 0 teklif
      tur: 'sayi',
      width: '72px',
      mono: true,
    },
    {
      key: 'miktar',
      header: 'Miktar',
      compact: 'sub',
      cell: (k) => miktarMetni(k.miktar, k.birim) ?? <NoData />,
      tur: 'sayi',
      width: '110px',
      mono: true,
    },
    {
      key: 'siparis',
      header: 'Sipariş',
      compact: 'status',
      cell: (k) => {
        const s = sip.get(k.anahtar) ?? []
        if (s.length === 0) return 'yok'
        const ilk = s[0] as TalepSiparisi
        return (
          <EntityLink onOpen={() => onOpen({ kind: 'siparis', id: ilk.siparisId })}>
            {ilk.siparisNo ?? `Sipariş #${ilk.siparisId}`}
            {s.length > 1 ? ` +${s.length - 1}` : ''}
          </EntityLink>
        )
      },
      width: '120px',
      mono: true,
    },
  ]
  return (
    <FiltreliTotalList
      title="Kalemler"
      label="Talep kalemleri"
      rows={t.kalemler}
      total={t.kalemler.length}
      columns={cols}
      rowKey={(k) => k.anahtar}
      mode="sekme"
      tabLabel="Kalemler"
      filtre={{
        sutunlar: {
          satir: { tur: 'sayi', deger: (k) => k.satirNo },
          malzeme: { tur: 'metin', deger: (k) => kalemAdi(k) },
          teklif: { tur: 'sayi', deger: (k) => teklifSay.get(k.anahtar) ?? 0 },
          miktar: { tur: 'sayi', deger: (k) => k.miktar },
          siparis: { tur: 'metin', deger: (k) => sip.get(k.anahtar)?.[0]?.siparisNo ?? null },
        },
        toplamMetni: 'tutar yok (talepte fiyat yok)',
      }}
    />
  )
}

function GrupBasligi({ k, sayi, birim }: { k: TalepKalemi | undefined; sayi: number; birim: string }) {
  return (
    <SectionHead
      title={kalemAdi(k)}
      count={sayi > 0 ? `${fmtInt(sayi)} ${birim}` : `${birim} yok`}
      info={k ? (miktarMetni(k.miktar, k.birim) ?? undefined) : 'Ürünü talep kalemleriyle eşlenemeyen kayıtlar'}
    />
  )
}

function Teklifler({ t, onOpen }: { t: TalepVeri; onOpen: OnOpen }) {
  const kalem = new Map(t.kalemler.map((k) => [k.anahtar, k]))
  if ((t.ozet.teklif ?? 0) === 0)
    return (
      <EmptyState kind="veri-yok" title="Bu talebe bağlı teklif yok">
        Teklifler dahili talep no ile eşlenir (aynı firma).
      </EmptyState>
    )
  const cols: Column<TalepTeklifi>[] = [
    {
      key: 'ted',
      header: 'Tedarikçi',
      compact: 'id',
      text: (q) => q.tedarikci ?? '',
      cell: (q) => (
        <>
          {q.tedarikciId !== null ? (
            <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: q.tedarikciId as number })}>{q.tedarikci ?? `Tedarikçi #${q.tedarikciId}`}</EntityLink>
          ) : (
            (q.tedarikci ?? <NoData />)
          )}
          {q.secilen && (
            <>
              {' '}
              <StatusBadge kind="normal" icon="check">
                seçilen
              </StatusBadge>
            </>
          )}
        </>
      ),
      width: 'minmax(160px, 2fr)',
      phoneSlot: 'title',
    },
    {
      key: 'fiyat',
      header: 'Birim fiyat',
      compact: 'value',
      cell: (q) => (q.fiyat === null ? <NoData /> : `${fmtAnlamli(q.fiyat)} ${q.paraBirimi ?? ''}`.trim()),
      tur: 'tutar',
      width: '120px',
      mono: true,
    },
    {
      key: 'tarih',
      header: 'Tarih',
      compact: 'sub',
      cell: (q) => fmtDate(q.tarih) ?? <NoData />,
      width: '96px',
      mono: true,
    },
    // Tur 45-B: teklif no + ticari şartlar (dar kipte satır ayrıntısı)
    { key: 'teklifno', header: 'Teklif no', compact: 'detail', tur: 'kod', cell: (q) => q.teklifNo ?? <NoData />, text: (q) => q.teklifNo ?? '' },
    { key: 'odeme', header: 'Ödeme', compact: 'detail', cell: (q) => q.odemeKosulu ?? <NoData />, text: (q) => q.odemeKosulu ?? '', width: '104px' },
    { key: 'teslim', header: 'Teslim gün', compact: 'detail', tur: 'sayi', cell: (q) => (q.teslimGunu === null ? <NoData /> : `${fmtInt(q.teslimGunu)} gün`) },
    { key: 'son', header: 'Son tarih', compact: 'detail', tur: 'tarih', cell: (q) => fmtDate(q.sonTarih) ?? <NoData /> },
  ]
  return (
    <div className="dui-stack" data-testid="talep-teklifler">
      <p className="dui-sentence__rule">Kalem başlığıyla gruplu · seçilen = bu talepten siparişi verilen tedarikçi · döviz teklif kendi para biriminde.</p>
      {t.teklifGruplari.map((g) => (
        <section key={g.kalemAnahtar ?? 'eslesmeyen'}>
          <GrupBasligi k={g.kalemAnahtar === null ? undefined : kalem.get(g.kalemAnahtar)} sayi={g.satirlar.length} birim="teklif" />
          {g.satirlar.length > 0 && (
            <DataTable
              rows={g.satirlar}
              columns={cols}
              rowKey={(q) => String(q.id)}
              label={`${kalemAdi(g.kalemAnahtar === null ? undefined : kalem.get(g.kalemAnahtar))} teklifleri`}
              fit
            />
          )}
        </section>
      ))}
    </div>
  )
}

function Siparisler({ t, onOpen }: { t: TalepVeri; onOpen: OnOpen }) {
  const kalem = new Map(t.kalemler.map((k) => [k.anahtar, k]))
  if ((t.ozet.siparis ?? 0) === 0 && t.ozet.yetkiDisi)
    return (
      <EmptyState kind="veri-yok" title="Siparişe döndü · yetki dışı sipariş">
        Bu talep veri yetkinizin dışındaki bir siparişe dönmüş; sipariş no, tutar ve tedarikçi gösterilmez.
      </EmptyState>
    )
  if ((t.ozet.siparis ?? 0) === 0)
    return (
      <EmptyState kind="veri-yok" title="Bu talepten sipariş yok">
        Siparişler kalemdeki talep no ile eşlenir (aynı firma).
      </EmptyState>
    )
  const cols: Column<TalepSiparisi>[] = [
    {
      key: 'no',
      header: 'Sipariş',
      compact: 'id',
      text: (s) => s.siparisNo ?? '',
      cell: (s) => <EntityLink onOpen={() => onOpen({ kind: 'siparis', id: s.siparisId })}>{s.siparisNo ?? `Sipariş #${s.siparisId}`}</EntityLink>,
      width: '120px',
      mono: true,
      phoneSlot: 'title',
    },
    {
      key: 'ted',
      header: 'Tedarikçi',
      compact: 'sub',
      cell: (s) =>
        s.tedarikciId !== null ? (
          <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: s.tedarikciId as number })}>{s.tedarikci ?? `Tedarikçi #${s.tedarikciId}`}</EntityLink>
        ) : (
          (s.tedarikci ?? <NoData />)
        ),
      width: 'minmax(140px, 2fr)',
    },
    {
      key: 'tutar',
      header: 'Tutar · TL',
      compact: 'value',
      cell: (s) => (s.tutarTl === null ? s.kurYok ? 'kur yok' : <NoData /> : (fmtAmount(s.tutarTl) ?? <NoData />)),
      tur: 'tutar',
      width: '110px',
      mono: true,
    },
    {
      key: 'gun',
      header: 'Talepten',
      compact: 'status',
      cell: (s) =>
        s.talepGun !== null ? (
          <span title={s.gunTarihi === 'onay_tarihi' ? 'Sipariş tarihi yok: onay tarihinden' : undefined}>{`${fmtInt(s.talepGun)} gün`}</span>
        ) : s.tutarsiz ? (
          <span title="Sipariş tarihi talepten önce; hesaba girmez">tutarsız tarih</span>
        ) : (
          <NoData />
        ),
      tur: 'sayi',
      width: '84px',
      mono: true,
    },
  ]
  const toplamGun = t.ozet.talepGun
  return (
    <div className="dui-stack" data-testid="talep-siparisler">
      <p className="dui-sentence__rule">
        Talepten siparişe <span className="dui-num">{toplamGun === null ? 'veri yok' : `${fmtInt(toplamGun)} gün`}</span> (ilk sipariş
        {t.ozet.talepGunTarihi === 'onay_tarihi' && toplamGun !== null ? ', sipariş tarihi yok: onay tarihinden' : ''})
        {t.ozet.tutarsiz > 0 && <> · tutarsız tarih <span className="dui-num">{fmtInt(t.ozet.tutarsiz)}</span> (hesap dışı)</>} · kalem başlığıyla gruplu.
      </p>
      {t.siparisGruplari.map((g) => (
        <section key={g.kalemAnahtar ?? 'eslesmeyen'}>
          <GrupBasligi k={g.kalemAnahtar === null ? undefined : kalem.get(g.kalemAnahtar)} sayi={g.satirlar.length} birim="sipariş" />
          {g.satirlar.length > 0 && (
            <DataTable
              rows={g.satirlar}
              columns={cols}
              rowKey={(s) => `${s.siparisId}-${s.siparisKalemId ?? ''}`}
              label={`${kalemAdi(g.kalemAnahtar === null ? undefined : kalem.get(g.kalemAnahtar))} siparişleri`}
              fit
            />
          )}
        </section>
      ))}
    </div>
  )
}

function OnayAkisi({ t }: { t: TalepVeri }) {
  return (
    <EmptyState kind="veri-yok" title="Bu talep için onay bilgisi içeri aktarılmamış">
      {t.onayNeden ?? 'Açan sütun: Onay Bilgileri.'} Sahte adım çizilmez.
    </EmptyState>
  )
}

/** Sekme içerikleri (DrawerBody tanımı bunları çağırır). */
export function TalepIcerik({ id, tab, onOpen, dizin }: { id: number; tab: string; onOpen: OnOpen; dizin?: ReactNode }) {
  const t = useTalep(id)
  return (
    <Durum t={t}>
      {(v) =>
        tab === 'kalemler' ? (
          <Kalemler t={v} onOpen={onOpen} />
        ) : tab === 'teklifler' ? (
          <Teklifler t={v} onOpen={onOpen} />
        ) : tab === 'siparisler' ? (
          <Siparisler t={v} onOpen={onOpen} />
        ) : tab === 'onay' ? (
          <OnayAkisi t={v} />
        ) : (
          <Ozet t={v} onOpen={onOpen} dizin={dizin} />
        )
      }
    </Durum>
  )
}
