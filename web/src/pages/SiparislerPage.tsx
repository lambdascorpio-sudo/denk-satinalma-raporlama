import { TelefonAraci } from '../ui/PageFrame'
import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useInfiniteQuery } from '@tanstack/react-query'
import { apiGet, buildUrl } from '../api/client'
import { useApiGet } from '../api/query'
import { AramaSiniriNotu, AramaUyarisi, aramaSiniriHatasi, aramaSiniriMetni, errorCode, errorText } from '../components/ErrorBox'
import { useFilters, parsePositiveInt, filterSearch } from '../shell/filters'
import { useDrawerStack } from '../drawer/drawerState'
import { MeContext } from '../auth/MeContext'
import { ekranAcik } from '../auth/yetki'
import { useSayfaCipi } from '../shell/FilterBar'
import { TesisNotu } from '../shell/SuzgecKapsami'
import { secimTemizle, useSecim } from './secim/secimDeposu'
import { ListeBolumu, ListelerPaneli, useListeBolumu } from './secim/Listeler'
import { secimExcelUrl, useSecimEylemleri, useSeciminKaydetEylemi } from './secim/SecimParcalari'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useDisaAktar } from '../components/indirme'
import { KatalogKilidi } from './satinalma/kilit'
import { parseOzetEk, type OzetEk } from './satinalma/yapisal'
import {
  BulguSatiri,
  ActionBar,
  EmptyState,
  ErrorState,
  PageFrame,
  kapsamMetni,
  bosTuruOzetten,
  type ActionSpec,
  Button,
  Card,
  DataTable,
  KpiStrip,
  type KpiCardProps,
  LinkButton,
  ListFooter,
  NoData,
  NoticeCard,
  Segmented,
  SelectionBar,
  Skeleton,
  StatusBadge,
  InfoTip,
  fmtAmount,
  fmtDate,
  fmtAnlamli,
  fmtInt,
  fmtPct,
  neededDigits,
  type Column,
  type SortState,
  FiltreliTablo,
  TabloGorunumMenusu,
  minTableWidth,
  parseTabloOzeti,
  type Katalog,
  type KatalogSutun,
  type TabloOzeti,
  useSutunGenislik,
  TabloArama,
  useTabloArama,
  useListeSayfasi,
} from '../ui'
import {
  GORELI_EK,
  HAZIR_SETLER,
  degerYukleyici,
  excelSutunlari,
  katalogKolonu,
  satirSayaci,
  sunucuSiralamasi,
  useTabloAdresi,
  useTabloGorunumleri,
  useTabloKatalogu,
} from './satinalma/tabloFiltreBag'
import { SapmaHucre } from './urunler/sutunlar'
import {
  num,
  orderState,
  parseSonAlim,
  type SonAlimAlanlari,
  parseOrderPage,
  setLabel,
  str,
  sumByCurrency,
  type OrderPage,
  type OrderRow,
  type OrderState,
} from './satinalma/veri'

export const ORDER_TABS = ['tum', 'gecikmis', 'faturasiz', 'tekkaynak'] as const
export type OrderTab = (typeof ORDER_TABS)[number]
const PAGE = 500

/** Sekme → sunucu süzgeci (Tur 4 M1: app/routers/orders.py ozel_suzgecler). Tümü = süzgeçsiz. */
export const TAB_API: Record<OrderTab, { param: 'gecikmis' | 'faturasiz' | 'tek_kaynak'; key: string } | null> = {
  tum: null,
  gecikmis: { param: 'gecikmis', key: 'gecikmis' },
  faturasiz: { param: 'faturasiz', key: 'faturasiz' },
  tekkaynak: { param: 'tek_kaynak', key: 'tek_kaynak' },
}
export function tabQuery(tab: OrderTab): Record<string, boolean> {
  const t = TAB_API[tab]
  return t ? { [t.param]: true } : {}
}

/** Sıralama anahtarı → API sort_by (beyaz liste app/routers/orders.py _ORDER_SORT_COLS). */
const SORT_API: Record<string, string> = {
  siparis: 'order_no',
  tedarikci: 'supplier_name',
  tarih: 'approval_date',
  tutar: 'total_excl_tax',
}

export function parseOrderTab(v: string | null): OrderTab {
  return (ORDER_TABS as readonly string[]).includes(v ?? '') ? (v as OrderTab) : 'tum'
}

/** Adresteki sıralama: eski anahtarlar (SORT_API) ya da katalog anahtarı (`alan:` dahil); bozuksa tarih ↓. */
export function parseSiparisSort(v: string | null): { key: string; dir: 'asc' | 'desc' } {
  const m = /^((?:alan:)?[a-z0-9_]{1,64}):(asc|desc)$/.exec(v ?? '')
  return m ? { key: m[1] as string, dir: m[2] as 'asc' | 'desc' } : { key: 'tarih', dir: 'desc' }
}

export function OrderStateBadge({ state }: { state: OrderState }) {
  switch (state.kind) {
    case 'gecikmis':
      return (
        <StatusBadge kind="uyari" icon="clock">
          gecikmiş · {fmtInt(state.days)} gün
        </StatusBadge>
      )
    case 'faturasiz':
      return (
        <StatusBadge kind="uyari" icon="file-x">
          faturası gelmemiş
        </StatusBadge>
      )
    case 'teslim-bekliyor':
      return <StatusBadge kind="normal">teslim bekliyor</StatusBadge>
    case 'normal':
      return <StatusBadge kind="normal" />
    case 'veri-yok':
      return <StatusBadge kind="veri-yok">durum yok</StatusBadge>
  }
}

function supplierCell(r: OrderRow) {
  if (!r.supplier) return <NoData />
  return (
    <span className="dui-truncate" title={r.supplierVkn ? `${r.supplier} · VKN ${r.supplierVkn}` : r.supplier}>
      {r.supplier}
    </span>
  )
}

/**
 * Tur 46-D (Mesaj 34 karar 4): kalem düzeyi süzgeç varken "Eşleşen" = süzgece uyan kalem / siparişin tüm kalemi
 * (iptal dışı; sunucu `kalem_eslesen` / `kalem_toplam`) ve tutar YALNIZ eşleşen kalemlerden (`eslesen_tutar`,
 * `eslesen_tutar_try`). Kalem süzgeci yoksa sunucu alanları vermez, sütun hiç çizilmez.
 */
export const ESLESEN_BILGI = 'Süzgece uyan kalem / siparişin tüm kalemi (iptal dışı). Tutar yalnız eşleşen kalemlerin toplamı.'
const ESLESEN_TUTAR: Record<string, string> = { total_excl_tax: 'eslesen_tutar', total_try: 'eslesen_tutar_try' }

export function eslesenMetni(ham: Record<string, unknown>): string | null {
  const e = num(ham.kalem_eslesen)
  const t = num(ham.kalem_toplam)
  return e === null || t === null ? null : `${e.toLocaleString('tr-TR')} / ${t.toLocaleString('tr-TR')}`
}

const ESLESEN_KOLONU: Column<SiparisSatiri> = {
  key: 'eslesen',
  header: 'Eşleşen',
  cell: (r) => eslesenMetni(r.ham) ?? <NoData />,
  text: (r) => eslesenMetni(r.ham) ?? '',
  width: '96px',
  tur: 'sayi',
  mono: true,
  info: ESLESEN_BILGI,
}

/** Kalem süzgecinde tutar sütunu eşleşen kalemlerin tutarını gösterir; sunucu sıralaması tüm sipariş tutarıyla
 * olduğundan bu kipte sıralanmaz (gösterilen sayıyla çelişen sıra çizilmez). */
function eslesenTutarKolonu(k: Column<SiparisSatiri>, alan: string): Column<SiparisSatiri> {
  // klasik "Harcama" hücresi `amount`ı, katalog hücresi `ham[anahtar]`ı okur — ikisi de eşleşen tutarla değişir
  const sat = (r: SiparisSatiri): SiparisSatiri => ({ ...r, amount: num(r.ham[alan]), ham: { ...r.ham, [k.key]: r.ham[alan] ?? null } })
  return {
    ...k,
    cell: (r) => k.cell(sat(r)),
    ...(k.text ? { text: (r: SiparisSatiri) => k.text!(sat(r)) } : {}),
    sortValue: undefined,
    info: ESLESEN_BILGI,
  }
}

/** Eşleşen sütunu tutar sütununun önüne (tasarım: … Eşleşen kalem · Tutar); tutar yoksa sona. */
function eslesenEkle(cols: Column<SiparisSatiri>[]): Column<SiparisSatiri>[] {
  const out = cols.map((c) => (c.key === 'tutar' ? eslesenTutarKolonu(c, 'eslesen_tutar') : ESLESEN_TUTAR[c.key] ? eslesenTutarKolonu(c, ESLESEN_TUTAR[c.key]!) : c))
  const i = out.findIndex((c) => c.key === 'tutar' || ESLESEN_TUTAR[c.key] !== undefined)
  return i < 0 ? [...out, ESLESEN_KOLONU] : [...out.slice(0, i), ESLESEN_KOLONU, ...out.slice(i)]
}

/**
 * Telefon kartı: katalog sütunu yer taşımaz; DataTable `telefonSlotlari` sıradaki sütunları dizerdi ve katalogda tutar türü
 * `para` olduğundan değer yerine ilk `sayi` düşerdi: kartta "numara, tip, kalem sayısı", tedarikçi ve tutar yoktu (Tur 64-A'dan
 * beri; Tur 77 yalnız tesisi alt satıra ekledi). Her yer için görünen ilk aday alınır, kullanıcı sütunu gizlediyse sıradaki;
 * yalnız bu sayfanın iki görünümünde. TL tutarı kartta birimiyle okunur (masaüstünde birim başlıkta).
 */
const SIPARIS_KARTI = { title: ['supplier_name', 'order_no'], value: ['total_try', 'total_excl_tax', 'item_count'], meta: ['order_no', 'order_type'] } as const
const KALEM_KARTI = { title: ['supplier_name', 'product_name', 'order_no'], value: ['amount_try', 'amount_excl_tax', 'quantity'], meta: ['product_name', 'product_code', 'order_no'] } as const
const KART_TL_SUTUNU = new Set(['total_try', 'amount_try'])

export function telefonKartYerleri<T extends { ham: Record<string, unknown> }>(
  cols: Column<T>[],
  yerler: Readonly<Record<'title' | 'value' | 'meta', readonly string[]>>,
): Column<T>[] {
  const bos = new Set(cols.filter((c) => !c.phoneSlot).map((c) => c.key))
  const ata = new Map<string, 'title' | 'value' | 'meta'>()
  for (const yer of ['title', 'value', 'meta'] as const) {
    if (cols.some((c) => c.phoneSlot === yer)) continue
    const k = yerler[yer].find((a) => bos.has(a) && !ata.has(a))
    if (k) ata.set(k, yer)
  }
  return cols.map((c) => {
    const yer = ata.get(c.key)
    if (!yer) return c
    const birimli = yer === 'value' && KART_TL_SUTUNU.has(c.key)
    return {
      ...c,
      phoneSlot: yer,
      ...(birimli
        ? {
            cell: (r: T) => (
              <>
                {c.cell(r)}
                {r.ham[c.key] !== null && r.ham[c.key] !== undefined && <span className="dui-kart-birim"> TL</span>}
              </>
            ),
          }
        : {}),
    }
  })
}

function orderColumns(ref: { date: string | null; days: number | null }): Column<OrderRow>[] {
  return [
  { key: 'siparis', tur: 'kod', header: 'Sipariş', cell: (r) => r.orderNo, sortValue: (r) => r.orderNo, width: '130px', mono: true, phoneSlot: 'meta' },
  { key: 'tedarikci', tur: 'metin', header: 'Tedarikçi', cell: supplierCell, sortValue: (r) => r.supplier, width: 'minmax(180px, 2fr)', phoneSlot: 'title' },
  // Tur 38: firma ADI (Kod sözlüğü; yoksa kod), kod ipucunda
  { key: 'firma', tur: 'metin', header: 'Firma', cell: (r) => (r.company ?? r.companyCode) !== null ? <span className="dui-truncate" title={r.companyCode ?? undefined}>{r.company ?? r.companyCode}</span> : <NoData />, width: '120px', priority: 3 },
  { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (r) => fmtDate(r.date) ?? <NoData />, sortValue: (r) => r.date, priority: 2 },
  // Tur 18E3: talep tarihi / talep eden (T17J türetmesi, liste yanıtında). Sunucu bu alanlarla sıralamaz → sıralanamaz.
  // Öncelik 3: tablet ve telefonda gizli (telefon kartında yer yok; çekmece Özet'i gösterir).
  { key: 'talepTarihi', header: 'Talep tarihi', tur: 'tarih', cell: (r) => fmtDate(r.requestDate) ?? <NoData />, priority: 3 },
  {
    key: 'talepEden', tur: 'metin',
    header: 'Talep eden',
    cell: (r) => (r.requestor ? <span className="dui-truncate" title={r.requestor}>{r.requestor}</span> : <NoData />),
    width: 'minmax(110px, 1fr)',
    priority: 3,
  },
  {
    key: 'tutar',
    header: 'Harcama',
    cell: (r) =>
      r.amount === null ? (
        <NoData />
      ) : (
        <>
          {fmtInt(r.amount)} <span className="dui-qualifier">{r.currency ?? 'birim yok'}</span>
        </>
      ),
    sortValue: (r) => r.amount,
    tur: 'tutar',
    width: '150px',
    mono: true,
    phoneSlot: 'value',
  },
  {
    key: 'teslimfatura', tur: 'durum',
    header: 'Teslim · fatura',
    cell: (r) => (
      <span title="Kalem durumları: tam = hepsi OK · kısmi = bir kısmı · yok = hiçbiri">
        {setLabel(r.delivery) ?? 'veri yok'} · {setLabel(r.invoice) ?? 'veri yok'}
      </span>
    ),
    width: '120px',
    priority: 3,
  },
  {
    key: 'durum', tur: 'durum',
    header: 'Durum',
    cell: (r) => (ref.date && ref.days !== null ? <OrderStateBadge state={orderState(r, ref.date, ref.days)} /> : <StatusBadge kind="veri-yok">veri tarihi yok</StatusBadge>),
    width: '190px',
    phoneSlot: 'badge',
  },
  ]
}

/** Adreste tabloya özel durum (Mesaj 30): sipariş ↔ kalem geçişinde temizlenir. */
const TABLO_ADRESI = ['tf', 'sutunlar', 'tg'] as const
/** Katalogda olmayan, sayfanın hesapladığı sipariş sütunu: Durum (gecikmiş / faturasız … — veri tarihine göre). */
export const SIPARIS_YEREL_DURUM = 'yerel_durum'

export function katalogaSiparisYereli(k: Katalog): Katalog {
  if (k.sutunlar.some((s) => s.anahtar === SIPARIS_YEREL_DURUM)) return k
  const ek: KatalogSutun = { anahtar: SIPARIS_YEREL_DURUM, ad: 'Durum', grup: 'hesaplanan', tur: 'durum', varsayilanGorunur: true, filtrelenir: false, siralanir: false, veriYok: false }
  const gruplar = k.gruplar.some((g) => g.anahtar === 'hesaplanan') ? k.gruplar : [...k.gruplar, { anahtar: 'hesaplanan', ad: 'Hesaplanan' }]
  return { ...k, gruplar, sutunlar: [...k.sutunlar, ek] }
}

/** Sipariş satırı + ham yanıt satırı (katalog sütunları anahtarla buradan okunur). */
export type SiparisSatiri = OrderRow & { ham: Record<string, unknown> }

export function siparisSayfasi(raw: unknown): Omit<OrderPage, 'rows'> & { rows: SiparisSatiri[]; tesisKurali: string | null; tabloOzet: TabloOzeti | null; kalemSuzgeci: boolean } {
  const p = parseOrderPage(raw)
  const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  const hamlar = new Map<number, Record<string, unknown>>()
  for (const r of Array.isArray(o.data) ? o.data : []) if (r && typeof r === 'object' && typeof (r as { id?: unknown }).id === 'number') hamlar.set((r as { id: number }).id, r as Record<string, unknown>)
  const basis = o.basis && typeof o.basis === 'object' ? (o.basis as Record<string, unknown>) : {}
  return { ...p, rows: p.rows.map((r) => ({ ...r, ham: hamlar.get(r.id) ?? {} })), tesisKurali: typeof basis.tesis_suzgeci === 'string' ? basis.tesis_suzgeci : null, tabloOzet: parseTabloOzeti(o.tablo_ozet), kalemSuzgeci: o.kalem_suzgeci === true }
}

export type OrderView = 'siparis' | 'kalem'

// ── KPI şeridi (Tur 10 T10B · mesaj10 N1) — `/api/orders/?ozet=true` (liste süzgecinin tam kümesi) ─────────────

export interface SiparisOzeti {
  siparis: number | null
  kalem: number | null
  tedarikci: number | null
  tutarTry: number | null
  kurYokKalem: number | null
  teslimOk: number | null
  teslimBilinen: number | null
  teslimPct: number | null
  ilk: string | null
  son: string | null
  aylik: { ay: string; tutarTry: number | null }[]
  /** Tur 10 T10B3 (KAPI B1): kümedeki faturası gelmemiş KALEMLER (Risk "Geç faturalama" ile aynı tanım); null = alan yok */
  faturasiz: { kalem: number | null; tutarTry: number | null; kurYokKalem: number | null } | null
}
const rec = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)

export function parseSiparisOzeti(raw: unknown): SiparisOzeti | null {
  const o = rec(rec(raw)?.ozet)
  if (!o) return null
  const d = rec(o.donem)
  const f = rec(o.faturasiz)
  const aylik: SiparisOzeti['aylik'] = []
  for (const x of Array.isArray(o.aylik) ? o.aylik : []) {
    const a = rec(x)
    const ay = str(a?.ay)
    if (a && ay) aylik.push({ ay, tutarTry: num(a.tutar_try) })
  }
  return {
    siparis: num(o.siparis),
    kalem: num(o.kalem),
    tedarikci: num(o.tedarikci),
    tutarTry: num(o.tutar_try),
    kurYokKalem: num(o.kur_yok_kalem),
    teslimOk: num(o.teslim_ok_kalem),
    teslimBilinen: num(o.teslim_bilinen_kalem),
    teslimPct: num(o.teslim_pay_pct),
    ilk: str(d?.ilk),
    son: str(d?.son),
    aylik,
    faturasiz: f ? { kalem: num(f.kalem), tutarTry: num(f.tutar_try), kurYokKalem: num(f.kur_yok_kalem) } : null,
  }
}

const AYLAR = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
/** "2025-01-10" + "2025-07-02" → "Oca–Tem 2025"; farklı yıl → "Oca 2024–Tem 2025"; tarih yoksa null. */
export function donemMetni(ilk: string | null, son: string | null): string | null {
  const p = (t: string | null) => (t && /^\d{4}-\d{2}/.test(t) ? { y: t.slice(0, 4), m: AYLAR[Number(t.slice(5, 7)) - 1] ?? '' } : null)
  const a = p(ilk)
  const b = p(son)
  if (!a || !b) return null
  if (a.y !== b.y) return `${a.m} ${a.y}–${b.m} ${b.y}`
  return a.m === b.m ? `${a.m} ${a.y}` : `${a.m}–${b.m} ${a.y}`
}

/** Son n ayın eğilimi (son siparişin ayından geriye). İlk veri ayından ÖNCEKİ ay = veri yok (null, çizilmez — KAPI T10B3
 *  B2); veri aralığı içinde ay satırı yok = o ay sipariş yok (gerçek 0); tutar null = kursuz. */
export function aylikEgilim(aylik: SiparisOzeti['aylik'], n = 12): (number | null)[] {
  const aylar = aylik.map((a) => a.ay).sort()
  const ilk = aylar[0]
  const son = aylar[aylar.length - 1]
  if (!ilk || !son) return []
  const by = new Map(aylik.map((a) => [a.ay, a.tutarTry]))
  let y = Number(son.slice(0, 4))
  let m = Number(son.slice(5, 7))
  const out: (number | null)[] = []
  for (let i = 0; i < n; i++) {
    const k = `${y}-${String(m).padStart(2, '0')}`
    out.unshift(k < ilk ? null : by.has(k) ? (by.get(k) ?? null) : 0)
    m -= 1
    if (m === 0) {
      m = 12
      y -= 1
    }
  }
  return out
}

/** Ölçekli tutar → [değer, "Mn TRY"]; tutar yoksa null (0 yazılmaz). */
function tutarParca(v: number | null): { value: string; unit: string } | null {
  const s = fmtAmount(v)
  if (s === null) return null
  const [value = '', ...rest] = s.split(' ')
  return { value, unit: [...rest, 'TL'].join(' ') }
}

/** Sekme süzgecinin çip metni (Tur 10 T10B2: sekme satırı kalktı; kart ya da ⋯ menüsü süzer, çip etkin süzgeç satırında) */
const KART_SEKME: Partial<Record<OrderTab, string>> = { gecikmis: 'Gecikmiş', faturasiz: 'Faturası gelmemiş', tekkaynak: 'Tek kaynak' }

/**
 * Tur 94-C A5: "Zamanında ve tam" (OTIF) kartı — sunucunun tek tanımı (/api/analiz/ozet-ek `teslim.zamaninda` =
 * icgoru.termin_ozeti; Özet'le aynı sayı). Söz verilen teslim tarihi yoksa sunucu "kilitli" der → kilit; değerlendirilen
 * kalem yoksa veri yok (0 yazılmaz). Uç aramayı/tedarikçi daraltmasını görmez: şerit daraltılmışken sayı gösterilmez.
 */
export interface OtifDurumu {
  yukleniyor: boolean
  hata: boolean
  /** null = termin yok (kilit); undefined = yanıt henüz yok */
  zamaninda: OzetEk['zamaninda'] | undefined
  /** sayı gösterilmez: şerit uçta görülmeyen bir daraltmayla süzülmüş ya da uç bu profile kapalı (nedeni) */
  daraltma: string | null
}

export function useOtifDurumu(query: Record<string, string | number | string[] | undefined>, daraltma: string | null): OtifDurumu {
  const me = useContext(MeContext)
  // uç Özet/Analizler ekran yetkisine bağlı (yetki_profili): kapalı profilde istek atılmaz, kart nedenini söyler
  const izinli = !me || ekranAcik(me, 'ozet') || ekranAcik(me, 'analizler')
  const q = useApiGet('/api/analiz/ozet-ek', { query }, { enabled: izinli && !daraltma })
  const v = q.data !== undefined ? parseOzetEk(q.data) : undefined
  const neden = daraltma ?? (izinli ? null : 'Özet ya da Analizler yetkisi gerekir')
  return { yukleniyor: q.isPending, hata: q.isError || v === null, zamaninda: v ? v.zamaninda : undefined, daraltma: neden }
}

export function otifKarti(id: string, label: string, otif: OtifDurumu | undefined, lock: ReactNode): KpiCardProps {
  if (!otif) return { id, label, state: 'kilitli', lock }
  if (otif.daraltma) return { id, label, state: 'veri-yok', reason: otif.daraltma }
  if (otif.hata) return { id, label, state: 'veri-yok', reason: 'teslim göstergesi alınamadı' }
  if (otif.yukleniyor || otif.zamaninda === undefined) return { id, label, value: null, unit: 'kalem', loading: true }
  const z = otif.zamaninda
  if (z === null) return { id, label, state: 'kilitli', lock }
  return {
    id,
    label,
    value: fmtPct(z.pct),
    unit: 'kalem',
    context: z.pct !== null ? `${fmtInt(z.zamaninda) ?? '—'} / ${fmtInt(z.degerlendirilen) ?? '—'} kalem · termininde ve tam` : 'termine göre değerlendirilen kalem yok',
    visual: { kind: 'share', ratio: z.pct !== null ? z.pct / 100 : null, label: 'termininde ve tam teslim kalem payı' },
  }
}

export function siparisKartlari(o: {
  tum: SiparisOzeti | null
  late: SiparisOzeti | null
  inv: SiparisOzeti | null
  loading: boolean
  tab: OrderTab
  onFilter: (t: OrderTab) => void
  lock: ReactNode
  /** Tur 94-C A5: verilmezse kart kilitli (eski çağıran) */
  otif?: OtifDurumu
  /** Tur 47-F (Mesaj 36 karar 1): Gecikmiş sekmesi kalktı — kart Açık siparişler › Gecikmiş açık kuyruğuna gider.
   *  Tur 47-L: `null` = Açık siparişler bu profilde kapalı → kartta bağlantı YOK (ölü bağlantı olmasın). */
  onGecikmis?: (() => void) | null
}): KpiCardProps[] {
  const { tum, late, inv, loading, tab, onFilter } = o
  const donem = tum ? donemMetni(tum.ilk, tum.son) : null
  const kurYok = tum?.kurYokKalem ? ` · kur yok ${fmtInt(tum.kurYokKalem)} kalem` : ''
  const h = tutarParca(tum?.tutarTry ?? null)
  const fz = inv?.faturasiz ?? null
  const fat = tutarParca(fz?.tutarTry ?? null)
  const fatKurYok = fz?.kurYokKalem ? ` · kur yok ${fmtInt(fz.kurYokKalem)} kalem` : ''
  const toggle = (t: OrderTab) => () => onFilter(tab === t ? 'tum' : t)
  return [
    {
      id: 'harcama',
      label: 'Harcama',
      value: h?.value ?? null,
      unit: h?.unit ?? 'TL',
      context: h ? `${donem ?? 'dönem'} · KDV hariç${kurYok}` : 'kur çevrimli tutar yok',
      visual: tum && tum.aylik.length > 1 ? { kind: 'trend', values: aylikEgilim(tum.aylik), label: 'Son 12 ay harcama eğilimi' } : undefined,
      loading,
    },
    {
      id: 'siparis',
      label: 'Sipariş',
      value: fmtInt(tum?.siparis),
      unit: 'sipariş',
      context: tum ? `${fmtInt(tum.kalem) ?? '—'} kalem · ${fmtInt(tum.tedarikci) ?? '—'} tedarikçi` : undefined,
      loading,
    },
    {
      id: 'tam-teslim',
      label: 'Tam teslim',
      value: fmtPct(tum?.teslimPct),
      unit: 'kalem',
      context: tum?.teslimPct != null ? `${fmtInt(tum.teslimOk)} / ${fmtInt(tum.teslimBilinen)} kalem · durumu OK` : 'teslim durumu dolu kalem yok',
      visual: { kind: 'share', ratio: tum?.teslimPct != null ? tum.teslimPct / 100 : null, label: 'teslim durumu OK kalem payı' },
      loading,
    },
    {
      id: 'gecikmis',
      label: 'Gecikmiş',
      value: fmtInt(late?.siparis),
      unit: 'sipariş',
      context: late ? `${fmtInt(late.kalem)} kalem · sipariş yaşına göre` : undefined,
      critical: (late?.siparis ?? 0) > 0,
      filter: o.onGecikmis
        ? { active: false, onToggle: o.onGecikmis, hint: 'Açık siparişler › Gecikmiş açık kuyruğuna gider' }
        : o.onGecikmis === null
          ? undefined
          : { active: tab === 'gecikmis', onToggle: toggle('gecikmis'), hint: 'tabloyu gecikmiş siparişlere süzer' },
      loading,
    },
    {
      id: 'faturasiz',
      label: 'Faturası gelmemiş',
      value: fmtInt(inv?.siparis),
      unit: 'sipariş',
      context: inv
        ? `${fmtInt(fz?.kalem) ?? '—'} kalem · ${fat ? `${fat.value} ${fat.unit}` : 'tutar veri yok'}${fatKurYok}`
        : undefined,
      filter: { active: tab === 'faturasiz', onToggle: toggle('faturasiz'), hint: 'tabloyu faturası gelmemiş siparişlere süzer' },
      loading,
    },
    otifKarti('zamaninda', 'Zamanında ve tam', o.otif, o.lock),
  ]
}

export function SiparislerPage() {
  const [tabloSayfasi, setTabloSayfasi] = useListeSayfasi()
  const { apiQuery } = useFilters()
  const [sp, setSp] = useSearchParams()
  const navigate = useNavigate()
  const tab = parseOrderTab(sp.get('sekme'))
  const gorunum: OrderView = sp.get('gorunum') === 'kalem' ? 'kalem' : 'siparis'
  // Tur 64-A: ortak tablo araması (URL `ara`, sunucuda tüm kayıtlarda — görünen her sütun); sınırı aşan yazım gitmez
  const arama = useTabloArama('ara', { gecerli: (q) => !aramaSiniriMetni(q) })
  const ara = arama.deger
  const tedarikci = parsePositiveInt(sp.get('tedarikci'))
  const sort = parseSiparisSort(sp.get('siralama'))
  const { stack, open } = useDrawerStack()
  const searchRef = useRef<HTMLInputElement>(null)
  /** görünüm değişince temizlenen seçim (PUAN 3 — dönüştürme yok, söylenir) */
  const [gorunumNotu, setGorunumNotu] = useState<string | null>(null)
  const [bolum, setBolum] = useListeBolumu()

  const base = useMemo(
    () => ({
      ...apiQuery,
      search: ara || undefined,
      supplier_id: tedarikci ?? undefined,
      sort_by: sort ? SORT_API[sort.key] : undefined,
      sort_dir: sort?.dir,
    }),
    [apiQuery, ara, tedarikci, sort],
  )
  // Mesaj 30: sipariş tablosu filtresi — katalog gelirse; tf yalnız listeye + Excel'e (KPI/sayaç Süzgeç'le kalır)
  const sKatalogHam = useTabloKatalogu('siparisler', apiQuery)
  const sKatalog = useMemo(() => (sKatalogHam ? katalogaSiparisYereli(sKatalogHam) : null), [sKatalogHam])
  const sAdres = useTabloAdresi(gorunum === 'siparis' ? sKatalog : null)
  const tabloKipi = gorunum === 'siparis' && sKatalog !== null
  const listQuery = useMemo(
    () => ({
      ...base,
      ...tabQuery(tab),
      tf: tabloKipi && sAdres.tf.length ? sAdres.tf : undefined,
      siralama: tabloKipi && !SORT_API[sort.key] ? sunucuSiralamasi(sKatalogHam, sort) : undefined,
    }),
    [base, tab, tabloKipi, sAdres.tf, sKatalogHam, sort],
  )
  const sGorunum = useTabloGorunumleri({
    tablo: 'siparisler',
    katalog: gorunum === 'siparis' ? sKatalog : null,
    adres: sAdres,
    siralama: sp.get('siralama'),
    setSiralama: (v) => setParam('siralama', v),
    siralamaParam: 'siralama',
  })
  const { genislikler: sGenislik, onResize: sGenislikYaz } = useSutunGenislik('siparisler')

  function setParam(key: string, value: string | null) {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
      return next
    })
  }

  // Etkin sekme: sunucu süzgeci + sunucu sayfalaması (sıralama ve arama sunucuda). Kural istemcide TEKRARLANMAZ.
  const list = useInfiniteQuery({
    queryKey: ['orders-pages', listQuery],
    initialPageParam: 1,
    enabled: gorunum === 'siparis',
    queryFn: async ({ pageParam, signal }) => siparisSayfasi(await apiGet('/api/orders/', { query: { ...listQuery, page: pageParam, page_size: PAGE } }, signal)),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.rows.length, 0)
      return last.total !== null && loaded < last.total && last.rows.length > 0 ? pages.length + 1 : undefined
    },
  })
  // Sekme sayıları: her sekmenin sunucu toplamı (1 satırlık istek). Gecikmiş isteği veri tarihini + eşiği de verir.
  // Tur 10 T10B: sayaç istekleri KPI şeridinin özetini de getirir (`ozet=true`, aynı süzgeç — ek istek yok)
  const cnt = (q: Record<string, boolean>) => ({ query: { ...base, ...q, page: 1, page_size: 1, ozet: true } })
  const cTum = useApiGet('/api/orders/', cnt({}))
  const cLate = useApiGet('/api/orders/', cnt({ gecikmis: true }))
  const cInv = useApiGet('/api/orders/', cnt({ faturasiz: true }))
  const cSingle = useApiGet('/api/orders/', cnt({ tek_kaynak: true }))
  const otif = useOtifDurumu(apiQuery, ara || tedarikci ? 'arama ya da tedarikçi süzgecinde hesaplanmaz' : null)
  const pc = (d: unknown): OrderPage | null => (d !== undefined ? parseOrderPage(d) : null)
  const late = pc(cLate.data)
  const lateDef = late?.filters.gecikmis ?? null
  const ref = { date: lateDef?.referenceDate ?? null, days: lateDef?.thresholdDays ?? null }
  const eslesenVar = list.data?.pages[0]?.kalemSuzgeci === true
  const columns = useMemo(() => {
    const c = orderColumns(ref) as Column<SiparisSatiri>[]
    return eslesenVar ? eslesenEkle(c) : c
  }, [ref.date, ref.days, eslesenVar]) // eslint-disable-line react-hooks/exhaustive-deps

  const rows = useMemo(() => list.data?.pages.flatMap((p) => p.rows) ?? [], [list.data])
  const first = list.data?.pages[0] ?? null
  const sKolonlar = useMemo(() => {
    if (!sKatalog) return []
    const byKey = new Map(sKatalog.sutunlar.map((s) => [s.anahtar, s]))
    const durum = columns.find((c) => c.key === 'durum')!
    const k = telefonKartYerleri(
      sAdres.sutunlar
        .map((a): Column<SiparisSatiri> | null => {
          const px = sGenislik[a]
          if (a === SIPARIS_YEREL_DURUM) return { ...(durum as Column<SiparisSatiri>), key: a, ...(px ? { width: `${px}px` } : {}) }
          const s = byKey.get(a)
          return s ? katalogKolonu<SiparisSatiri>(s, px) : null
        })
        .filter((c): c is Column<SiparisSatiri> => c !== null),
      SIPARIS_KARTI,
    )
    return eslesenVar ? eslesenEkle(k) : k
  }, [sKatalog, sAdres.sutunlar, sGenislik, columns, eslesenVar])
  const total = first?.total ?? null

  const rowsById = useMemo(() => new Map(rows.map((r) => [String(r.id), r])), [rows])
  const gorunenler = useMemo(() => rows.map((r) => String(r.id)), [rows])
  const secim = useSecim('siparisler', { tur: 'siparis', sayfaAdi: 'Siparişler', gorunenler })
  const selected = secim.secili
  const selRows = [...selected].map((k) => rowsById.get(k)).filter((r): r is SiparisSatiri => r !== undefined)
  const siparisKaydet = useSeciminKaydetEylemi('siparis', secim.ids)
  const siparisEylem = [...useSecimEylemleri({ sayfa: 'siparisler', tur: 'siparis', ids: secim.ids, hedef: null, excel: secimExcelUrl('siparis', secim.ids) }), siparisKaydet.eylem]

  // Excel: ekrandaki süzgecin AYNISI (sekme dahil) — M1'den beri orders.xlsx gecikmis/faturasiz/tek_kaynak alır.
  const exportUrl = buildUrl('/api/export/orders.xlsx', null, tabloKipi ? { ...listQuery, sutunlar: excelSutunlari(sAdres.sutunlar, sKatalogHam) } : listQuery)
  // Tek kural (Tur 18E2): seçim varsa `e` da düğme de SEÇİMİ (süzgeçten bağımsız) indirir; yoksa süzgeçli liste.
  // Listeler bölümünde `e` hiçbir şey yapmaz (her listenin kendi Excel düğmesi var).
  const disaAktar = useDisaAktar({
    secimSayisi: secim.ids.length,
    secimUrl: secimExcelUrl('siparis', secim.ids),
    listeUrl: exportUrl,
    kisayol: gorunum === 'siparis' && bolum !== 'listeler',
  })
  // Mesaj 40: Excel eylem çubuğunda (tablo çatısında değil). "Tümü" = süzgeçli liste; seçim varsa Tümü / Seçili sorulur.
  // `e` kısayolu `disaAktar`ta kalır (seçim varsa seçimi indirir — Tur 18E2 tek kural). Kalem görünümü kendi Excel'ini
  // yukarı bildirir (`kalemExcel`) — sayfada tek eylem çubuğu.
  const daListe = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: exportUrl, kisayol: false })
  const siparisExcel = useExcelEylemi(daListe, {
    sayi: kapsamMetni(total, 'sipariş'),
    secili: secim.ids.length,
    tumu: total,
    onKapsam: (k) => (k === 'secili' ? disaAktar.calistir() : daListe.calistir()),
    testId: 'siparis-excel',
  })
  const [kalemExcel, setKalemExcel] = useState<ActionSpec | null>(null)

  // Klavye: / = ara · `e` = useDisaAktar · Esc = seçimi temizle SelectionBar'da (tek yer — Tur 18 Ş5).
  useEffect(() => {
    if (gorunum !== 'siparis') return
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement | null
      const typing = !!t && (t.tagName === 'INPUT' || t.tagName === 'SELECT' || t.tagName === 'TEXTAREA' || t.isContentEditable)
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return
      if (typing || stack.length > 0) return
      if (e.key === '/') {
        e.preventDefault()
        searchRef.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [gorunum, stack.length])

  const count = (d: unknown) => {
    const n = pc(d)?.total
    return n === null || n === undefined ? '' : ` ${fmtInt(n)}`
  }
  const me = useContext(MeContext)
  const ozTum = parseSiparisOzeti(cTum.data)
  const ozLate = parseSiparisOzeti(cLate.data)
  const ozInv = parseSiparisOzeti(cInv.data)
  /** Başlık ↔ kalem görünümü: seçim dönüştürülmez, temizlenir ve söylenir (PUAN 3). */
  function gorunumuDegistir(v: OrderView, yaz = true) {
    if (v === gorunum) return
    const eski = gorunum === 'kalem' ? secimTemizle('siparis-kalem') : secimTemizle('siparisler')
    setGorunumNotu(eski > 0 ? `Görünüm değişti: ${fmtInt(eski)} ${gorunum === 'kalem' ? 'kalem' : 'sipariş'} seçimi temizlendi (başlık ve kalem seçimi birbirine dönüştürülmez).` : null)
    if (yaz)
      setSp((prev) => {
        const next = new URLSearchParams(prev)
        if (v === 'kalem') next.set('gorunum', 'kalem')
        else next.delete('gorunum')
        // tablo filtresi / sütunlar / görünüm tabloya özeldir (sipariş ≠ kalem kataloğu) — öbür tabloya taşınmaz
        for (const k of TABLO_ADRESI) next.delete(k)
        return next
      })
  }
  const kartlar = siparisKartlari({
    tum: ozTum,
    late: ozLate,
    inv: ozInv,
    loading: cTum.isPending,
    tab,
    onFilter: (t) => {
      if (gorunum === 'kalem') gorunumuDegistir('siparis', false)
      setSp((prev) => {
        const next = new URLSearchParams(prev)
        if (t === 'tum') next.delete('sekme')
        else next.set('sekme', t)
        if (gorunum === 'kalem') for (const k of TABLO_ADRESI) next.delete(k)
        next.delete('gorunum')
        return next
      })
    },
    lock: <KatalogKilidi sutun="soz_teslim_tarihi" need="Söz verilen teslim tarihi" size="metric" title="Zamanında" />,
    otif,
    onGecikmis: me && !ekranAcik(me, 'acik_siparisler') ? null : () => {
      // Tur 47-K: kabuğun TÜM süzgeç durumu (firma · yıl · her `f` — dönem aralığı `alan~arasinda:…` / göreli tarih ve
      // koşullu süzgeçler dahil) sayfalar arası gezinmeyle AYNI kaynaktan (filterSearch); Siparişler'e özel tablo
      // durumu (sekme · arama · tf · sayfa) Açık siparişler'de anlamsız olduğundan düşer
      const n = new URLSearchParams(filterSearch(sp))
      n.set('kuyruk', 'gecikmis')
      navigate({ pathname: '/acik-siparisler', search: `?${n.toString()}` })
    },
  })
  const kartSuzgeci = gorunum === 'siparis' ? KART_SEKME[tab] ?? null : null
  useSayfaCipi('siparis-durum', 'Durum', kartSuzgeci, ['sekme', 'sayfa'])
  // Sekme satırı kalktı (Mesaj 10): Gecikmiş / Faturası gelmemiş kartla, Tek kaynak "⋯" menüsünden süzülür
  const sekmeOgeleri = [
    { key: 'sekme-tekkaynak', label: `Tek kaynak siparişleri${count(cSingle.data)}`, icon: 'filter' as const, onSelect: () => setParam('sekme', tab === 'tekkaynak' ? null : 'tekkaynak') },
  ]

  return (
    <PageFrame
      density="liste"
      className="page dui-listpage dui-ritim"
      baslik="Siparişler"
      amac="Satınalma siparişleri: durum, teslim ve fatura; satır siparişi açar."
      dahaFazla={gorunum === 'siparis' ? sekmeOgeleri : undefined}
      eylemler={
          <ActionBar
            eylemler={bolum === 'listeler' ? {} : gorunum === 'kalem' ? (kalemExcel ? { excel: kalemExcel } : {}) : { excel: siparisExcel }}
            label="Siparişler eylemleri"
          />
        }
      suzgec={
        <>
          <ListeBolumu bolum={bolum} onChange={setBolum} />
          <Segmented
            label="Görünüm"
            gorunumSecici
            value={gorunum}
            onChange={(v) => gorunumuDegistir(v)}
            options={[
              { value: 'siparis', label: 'Sipariş' },
              { value: 'kalem', label: 'Kalem' },
            ]}
          />
        </>
      }
    >
      <TelefonAraci className="dui-ritim__kpi">
        <KpiStrip cards={kartlar} label="Sipariş göstergeleri" />
      </TelefonAraci>
      {/* Tur 67-B (karar): özet cümlesi kalktı — gecikmiş, faturası gelmemiş ve tam teslim sayıları kartlarda; satırda
          görünüm segmenti, arama, tablo çatısı ve "⋯" */}
      {gorunum === 'siparis' && <TesisNotu kismi={rows.some((r) => r.ham.kismi === true)} kural={first?.tesisKurali} />}
      <BulguSatiri />
      {gorunumNotu && (
        <NoticeCard kind="bilgi" title="Seçim temizlendi" action={<Button icon="x" label="Bildirimi kapat" onClick={() => setGorunumNotu(null)} />}>
          <span data-testid="gorunum-secim-notu">{gorunumNotu}</span>
        </NoticeCard>
      )}
      {tedarikci !== null && (
        <NoticeCard kind="bilgi" title="Tek tedarikçiye süzülü" action={<Button onClick={() => setParam('tedarikci', null)}>Süzgeci kaldır</Button>}>
          Yalnız seçilen tedarikçinin {gorunum === 'kalem' ? 'kalemleri' : 'siparişleri'} listeleniyor.
        </NoticeCard>
      )}
      {bolum === 'listeler' ? (
        <ListelerPaneli tur={gorunum === 'kalem' ? 'kalem' : 'siparis'} />
      ) : (
      <TabloArama
        arama={arama}
        etiket="Siparişlerde ara"
        yer="Sipariş no, tedarikçi, ürün, tutar, tarih…"
        yerKisa="No, tedarikçi, ürün"
        bos={gorunum === 'siparis' && !!ara && total === 0 && !list.isFetching}
        inputRef={searchRef}
        testId="siparis-ara"
        ek={<AramaUyarisi q={arama.taslak} />}
      >
      {gorunum === 'kalem' ? (
        <KalemGorunumu base={{ ...apiQuery, search: ara || undefined, supplier_id: tedarikci ?? undefined }} onExcel={setKalemExcel} />
      ) : (
        <>
          {list.isPending ? (
            <Skeleton layout="tablo" label="Siparişler yükleniyor" />
          ) : aramaSiniriHatasi(list.error) ? (
            <AramaSiniriNotu error={list.error} />
          ) : list.isError ? (
            <ErrorState title="Siparişler alınamadı" message={`${errorText(list.error)} — eski liste gösterilmez.`} code={errorCode(list.error)} onRetry={() => void list.refetch()} />
          ) : tabloKipi && sKatalog ? (
            <FiltreliTablo
              katalog={sKatalog}
              filtreler={sAdres.filtreler}
              onFiltreler={sAdres.setFiltreler}
              sutunlar={sAdres.sutunlar}
              onSutunlar={sAdres.setSutunlar}
              degerYukle={degerYukleyici('siparisler', apiQuery)}
              ozet={first?.tabloOzet ?? null}
              ozetBekliyor={list.isFetching && !list.isFetchingNextPage}
              hazirSetler={HAZIR_SETLER}
              goreliEk={GORELI_EK}
              terfi={sAdres.terfi}
              terfiNotu={sAdres.terfiNotu}
              indir={sAdres.indir}
              birakilincaSay={satirSayaci('/api/orders/', { ...listQuery, tf: undefined })}
              gorunum={
                <TabloGorunumMenusu
                  tabloAdi="Siparişler"
                  gorunumler={sGorunum.gorunumler}
                  aktifId={sGorunum.aktifId}
                  degisti={sGorunum.degisti}
                  hata={sGorunum.hata}
                  onAc={sGorunum.onAc}
                  onKaydet={() => void sGorunum.onKaydet()}
                  onYeni={sGorunum.onYeni}
                  onGeriAl={sGorunum.onGeriAl}
                />
              }
            >
              {(h) => (
                <DataTable
                  rows={rows}
                  columns={sKolonlar}
                  rowKey={(r) => String(r.id)}
                  label="Sipariş listesi"
                  onOpen={(r) => open({ kind: 'siparis', id: r.id })}
                  selectable
                  selected={selected}
                  onSelectionChange={secim.tablodan}
                  sort={sort}
                  onSortChange={(s) => setParam('siralama', s ? `${s.key}:${s.dir}` : null)}
                  height="fill"
                  onSayfa={setTabloSayfasi}
                  minWidth={minTableWidth(sKolonlar, { selectable: true })}
                  headerExtra={h.basEki}
                  headerClass={h.basSinifi}
                  pinFirst
                  onResize={sGenislikYaz}
                  elleGenislik={sGenislik}
                  onSiraDegis={sKatalog ? sAdres.setSutunlar : undefined}
                  empty={
                    <EmptyState
                      kind={bosTuruOzetten(first?.tabloOzet ?? null, sAdres.filtreler.length > 0 || !!ara || tab !== 'tum' || tedarikci !== null)}
                      title={sAdres.filtreler.length ? 'Bu filtrelerle sipariş yok' : 'Bu süzgeçte sipariş yok'}
                      testId="siparis-bos"
                    >
                      {ara ? `“${ara}” aramasıyla eşleşen sipariş bulunamadı.` : 'Seçili firma/dönem için kayıt yok.'}
                    </EmptyState>
                  }
                />
              )}
            </FiltreliTablo>
          ) : (
            <DataTable
              rows={rows}
              columns={columns as Column<SiparisSatiri>[]}
              rowKey={(r) => String(r.id)}
              label="Sipariş listesi"
              onOpen={(r) => open({ kind: 'siparis', id: r.id })}
              selectable
              selected={selected}
              onSelectionChange={secim.tablodan}
              sort={sort}
              onSortChange={(s) => setParam('siralama', s ? `${s.key}:${s.dir}` : null)}
              height="fill"
              onSayfa={setTabloSayfasi}
              minWidth={860}
              empty={
                <EmptyState kind={bosTuruOzetten(null, !!ara || tab !== 'tum' || tedarikci !== null)} title="Bu süzgeçte sipariş yok" testId="siparis-bos">
                  {ara ? `“${ara}” aramasıyla eşleşen sipariş bulunamadı.` : 'Seçili firma/dönem için kayıt yok.'}
                </EmptyState>
              }
            />
          )}
          <SelectionBar
            count={secim.ids.length}
            unit="sipariş"
            summary={
              selRows.length > 0
                ? sumByCurrency(selRows)
                    .map((s) => `${fmtAmount(s.total) ?? '0'} ${s.currency}${s.missing ? ` (+${s.missing} tutarsız)` : ''}`)
                    .join(' · ')
                : undefined
            }
            note={secim.gizli > 0 ? `${fmtInt(secim.gizli)} seçili bu süzgeçte görünmüyor · seçimde kalır, toplama girmedi` : undefined}
            actions={siparisEylem}
            onClear={secim.temizle}
            emptyHint="Satır seçerek toplu analiz açın · karşılaştırma kalem görünümünde"
          />
          {siparisKaydet.diyalog}
        </>
      )}
      </TabloArama>
      )}
      {gorunum === 'siparis' && (
        <ListFooter sayfa={tabloSayfasi}
          hints={[
            { keys: ['j', 'k'], label: 'satır' },
            { keys: ['↵'], label: 'aç' },
            { keys: ['x'], label: 'seç' },
            { keys: ['e'], label: 'dışa aktar' },
            { keys: ['/'], label: 'ara' },
          ]}
          count={total !== null ? `${fmtInt(rows.length)} / ${fmtInt(total)} sipariş yüklendi` : `${fmtInt(rows.length)} sipariş`}
          more={list.hasNextPage ? { label: `Sonraki ${fmtInt(PAGE)} siparişi yükle`, busy: list.isFetchingNextPage, onLoad: () => void list.fetchNextPage() } : null}
        />
      )}
    </PageFrame>
  )
}

// ── Kalem görünümü (M1b `GET /api/orders/items`) ────────────────────────────

export interface ItemRow {
  id: number
  orderId: number | null
  orderNo: string | null
  date: string | null
  company: string | null
  supplierId: number | null
  supplier: string | null
  productId: number | null
  productCode: string | null
  product: string | null
  quantity: number | null
  unitPrice: number | null
  currency: string | null
  amount: number | null
  priceAvg: number | null
  priceAvgN: number | null
  deviation: number | null
  sonAlim: SonAlimAlanlari
  /** ham satır: katalog sütunları (Mesaj 30) anahtarla buradan okunur */
  ham: Record<string, unknown>
}
export interface ItemCur {
  currency: string
  items: number | null
  amount: number | null
  avgDeviation: number | null
  deviationN: number | null
}
export interface ItemPage {
  total: number | null
  rows: ItemRow[]
  /** para birimi başına TAM toplam — birbirine eklenmez */
  byCur: ItemCur[]
  deviationRule: string | null
  scopeRule: string | null
  avgRule: string | null
  deviationNull: number | null
  deviationUnderMin: number | null
  /** süzgeçteki kalemlerin son alım dağılımı (sayfadan bağımsız) */
  sonAlimSayac: { karsilastirilan: number | null; ilkAlim: number | null; karsilastirilamaz: number | null; veriYok: number | null } | null
  sonAlimKurali: string | null
  /** nötr bant (±%) — sunucu sabiti `son_alim.notr_pct`; gelmezse null (metinde sayı uydurulmaz) */
  sonAlimNotrPct: number | null
  /** Mesaj 30 sonuç satırı (filtreli / Süzgeç'teki tümü); uç vermezse null */
  tabloOzet: TabloOzeti | null
}

const posId = (v: unknown) => (typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null)

/** Nötr bant metni sunucu sabitinden (±%2 koda yazılmaz); gelmediyse bunu söyler. */
export function notrBandMetni(pct: number | null): string {
  return pct === null ? 'nötr bant sunucudan gelmedi' : `±%${pct.toLocaleString('tr-TR', { maximumFractionDigits: 2 })} nötr (sınır dahil)`
}

export function parseItemPage(d: unknown): ItemPage {
  const o = d && typeof d === 'object' ? (d as Record<string, unknown>) : {}
  const t = (o.totals && typeof o.totals === 'object' ? o.totals : {}) as Record<string, unknown>
  const b = (o.basis && typeof o.basis === 'object' ? o.basis : {}) as Record<string, unknown>
  const dn = (b.deviation_null && typeof b.deviation_null === 'object' ? b.deviation_null : {}) as Record<string, unknown>
  const list = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is Record<string, unknown> => !!x && typeof x === 'object') : [])
  return {
    total: num(o.total),
    rows: list(o.data)
      .map((r): ItemRow | null => {
        const id = posId(r.item_id)
        if (id === null) return null
        return {
          id,
          orderId: posId(r.order_id),
          orderNo: str(r.order_no),
          date: str(r.donem_tarihi) ?? str(r.approval_date),   // T24A: dönem tarihi
          company: str(r.company_name) ?? str(r.company_code),   // Tur 38: firma adı (yoksa kod)
          supplierId: posId(r.supplier_id),
          supplier: str(r.supplier_name),
          productId: posId(r.product_id),
          productCode: str(r.product_code),
          product: str(r.product_name),
          quantity: num(r.quantity),
          unitPrice: num(r.unit_price),
          currency: str(r.currency),
          amount: num(r.amount_excl_tax),
          priceAvg: num(r.price_avg),
          priceAvgN: num(r.price_avg_n),
          deviation: num(r.price_deviation_pct),
          sonAlim: parseSonAlim(r),
          ham: r,
        }
      })
      .filter((x): x is ItemRow => x !== null),
    tabloOzet: parseTabloOzeti(o.tablo_ozet),
    byCur: list(t.by_currency)
      .map((c) => ({ currency: str(c.currency) ?? 'birim yok', items: num(c.item_count), amount: num(c.amount), avgDeviation: num(c.avg_deviation_pct), deviationN: num(c.deviation_n) }))
      .sort((a, b) => (b.items ?? 0) - (a.items ?? 0)),
    deviationRule: str(b.deviation),
    scopeRule: str(b.price_avg_scope),
    avgRule: str(b.price_avg_rule),
    deviationNull: num(dn.total),
    deviationUnderMin: num(dn.under_min_items),
    ...(() => {
      const sa = (b.son_alim && typeof b.son_alim === 'object' ? b.son_alim : {}) as Record<string, unknown>
      const say = sa.sayac && typeof sa.sayac === 'object' ? (sa.sayac as Record<string, unknown>) : null
      return {
        sonAlimKurali: str(sa.kural),
        sonAlimNotrPct: num(sa.notr_pct),
        sonAlimSayac: say
          ? { karsilastirilan: num(say.karsilastirilan), ilkAlim: num(say.ilk_alim), karsilastirilamaz: num(say.karsilastirilamaz), veriYok: num(say.veri_yok) }
          : null,
      }
    })(),
  }
}

/** Seçili kalem Excel'i: sunucu sınırı (M1b export `item_ids` ≤1000). */
export const SECILI_KALEM_SINIRI = 1000

/** `item_ids` tekrarlı parametre — buildUrl dizi taşımadığı için ekte kurulur. */
export function itemsExportUrl(params: Record<string, unknown>, ids: readonly number[] = []): string {
  const url = buildUrl('/api/export/order-items.xlsx', null, params)
  if (ids.length === 0) return url
  const extra = ids.map((id) => `item_ids=${encodeURIComponent(String(id))}`).join('&')
  return url.includes('?') ? `${url}&${extra}` : `${url}?${extra}`
}

const ITEM_SORT: Record<string, string> = {
  sapma: 'sapma',
  tutar: 'tutar',
  tarih: 'tarih',
  sonalim: 'son_alim',
  degisim: 'degisim',
  // Mesaj 30 katalog kipi: sayfanın kendi hesapladığı sütunlar
  yerel_sapma: 'sapma',
  yerel_sonalim: 'son_alim',
  yerel_degisim: 'degisim',
}

/** Katalogda olmayan, bu ucun hesapladığı sütunlar (Ortalama, Son alım, Değişim, Ortalamaya göre) → "Hesaplanan" grubu. */
const YEREL: Record<string, { anahtar: string; gorunur: boolean }> = {
  ortalama: { anahtar: 'yerel_ortalama', gorunur: false },
  sonalim: { anahtar: 'yerel_sonalim', gorunur: true },
  degisim: { anahtar: 'yerel_degisim', gorunur: true },
  sapma: { anahtar: 'yerel_sapma', gorunur: true },
}

const YEREL_KOLON: Pick<Column<ItemRow>, 'key' | 'header' | 'sortValue'>[] = [
  { key: 'ortalama', header: 'Ortalama' },
  { key: 'sonalim', header: 'Son alım', sortValue: () => null },
  { key: 'degisim', header: 'Değişim', sortValue: () => null },
  { key: 'sapma', header: 'Ortalamaya göre', sortValue: () => null },
]

export function katalogaYerelEkle(k: Katalog, yerel: Pick<Column<ItemRow>, 'key' | 'header' | 'sortValue'>[] = YEREL_KOLON): Katalog {
  const var_ = new Set(k.sutunlar.map((s) => s.anahtar))
  const ek: KatalogSutun[] = yerel
    .filter((c) => YEREL[c.key] && !var_.has(YEREL[c.key]!.anahtar))
    .map((c) => ({ anahtar: YEREL[c.key]!.anahtar, ad: c.header, grup: 'hesaplanan', tur: 'sayi', varsayilanGorunur: YEREL[c.key]!.gorunur, filtrelenir: false, siralanir: !!c.sortValue, veriYok: false }))
  if (!ek.length) return k
  const gruplar = k.gruplar.some((g) => g.anahtar === 'hesaplanan') ? k.gruplar : [...k.gruplar, { anahtar: 'hesaplanan', ad: 'Hesaplanan' }]
  return { ...k, gruplar, sutunlar: [...k.sutunlar, ...ek] }
}

// ── Son alım hücreleri (Tur 6 K7) — kalem listesi ve sipariş çekmecesi Kalemler AYNI bileşeni kullanır ──────
/** Değişim yoksa hücre metni (mesaj8 r3 K7): önceki alım yok → "ilk alım"; karşılaştırılmaz + NEDENİ (başka para birimi,
 * başka ölçü birimi, 10× şüphe — ayrıntı ipucunda). Ürün/fiyat/tarih yoksa "veri yok". */
const SON_ALIM_YOK: Partial<Record<string, string>> = {
  ilk_alim: 'ilk alım',
  farkli_para_birimi: 'karşılaştırılmaz · farklı para birimi',
  farkli_birim: 'karşılaştırılmaz · farklı birim',
  supheli: 'karşılaştırılmaz · 10× şüphe',
}
const YEREL_PB = new Set(['TL', 'TRY'])

/** Son alımın birim fiyatı + tarihi tek satırda (mesaj8 r3: "27.800 24.06"; döviz ise para birimi soluk ek; tarih kalemle
 * aynı yıldaysa gün.ay, değilse tam). Tıklayınca önceki siparişin çekmecesi açılır (satırın kendi açılışını tetiklemez). */
export function SonAlimHucre({ s, rowDate, onOpenOrder }: { s: SonAlimAlanlari; rowDate: string | null; onOpenOrder: (orderId: number) => void }) {
  const l = s.last
  if (!l || l.price === null)
    return s.state === 'ilk_alim' ? (
      <span className="dui-card__sub" title={s.reason ?? undefined} data-testid="son-alim-yok">
        —
      </span>
    ) : (
      <span title={s.reason ?? 'veri yok'}>
        <NoData />
      </span>
    )
  const tam = fmtDate(l.date)
  const tarih = tam && l.date && rowDate && l.date.slice(0, 4) === rowDate.slice(0, 4) ? tam.slice(0, 5) : tam
  const pb = l.currency && !YEREL_PB.has(l.currency) ? l.currency : null
  const fiyat = (
    <>
      <span className="dui-num">{fmtAnlamli(l.price, neededDigits([l.price]))}</span>
      {pb && <span className="dui-card__sub">{` ${pb}`}</span>}
    </>
  )
  const ac = l.orderId
  return (
    <span
      className="dui-truncate"
      title={`Son alım (dönemden bağımsız): ${l.orderNo ?? 'sipariş'} · ${tam ?? 'tarih yok'}${l.sameDay && l.sameDay > 1 ? ` · o günün ${l.sameDay} alımının miktar ağırlıklı ortalaması` : ''}${s.reason ? ` — ${s.reason}` : ''}`}
    >
      {ac === null ? (
        fiyat
      ) : (
        <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()} role="presentation">
          <LinkButton onClick={() => onOpenOrder(ac)} title={`Önceki siparişi aç: ${l.orderNo ?? ''}`.trim()}>
            {fiyat}
          </LinkButton>
        </span>
      )}
      {tarih && <span className="dui-card__sub dui-num">{` ${tarih}`}</span>}
    </span>
  )
}

/** Son alıma göre %: artış kötü, düşüş iyi, ±%2 nötr (Ürünler sapma hücresi ve bandı). Değer yoksa neden — 0 değil. */
export function DegisimHucre({ s }: { s: SonAlimAlanlari }) {
  if (s.pct === null) {
    const t = s.state ? SON_ALIM_YOK[s.state] : undefined
    return t ? (
      <span className="dui-card__sub" title={s.reason ?? undefined} data-testid="degisim-yok">
        {t}
      </span>
    ) : (
      <span title={s.reason ?? 'veri yok'}>
        <NoData />
      </span>
    )
  }
  return <SapmaHucre deviation={s.pct} state={s.tone} notComparable={null} />
}
const ITEM_PAGE = 500
type MinSapma = '0' | '20' | '50'

function KalemGorunumu({ base, onExcel }: { base: Record<string, unknown>; onExcel: (e: ActionSpec | null) => void }) {
  const [tabloSayfasi, setTabloSayfasi] = useListeSayfasi()
  const { open } = useDrawerStack()
  const [cur, setCur] = useState<string | null>(null)
  const [minSapma, setMinSapma] = useState<MinSapma>('0')
  const [sort, setSort] = useState<SortState>(null)
  // Mesaj 30: sütun kataloğu gelirse tablo filtresi + sütun seçici + görünüm; gelmezse eski tablo aynen
  const katalogHam = useTabloKatalogu('kalemler', base)
  const katalog = useMemo(() => (katalogHam ? katalogaYerelEkle(katalogHam) : null), [katalogHam])
  const adres = useTabloAdresi(katalog)
  const { genislikler: genislik, onResize: genislikYaz } = useSutunGenislik('kalemler')
  const params = useMemo(
    () => ({
      ...base,
      currency: cur ?? undefined,
      min_sapma: minSapma === '0' ? undefined : Number(minSapma),
      sort_by: sort && ITEM_SORT[sort.key] ? ITEM_SORT[sort.key] : undefined,
      sort_dir: sort && ITEM_SORT[sort.key] ? sort.dir : undefined,
      // katalog sütunu: sunucu `siralama=<anahtar>:<yön>` (yalnız siralanir)
      siralama: sort && !ITEM_SORT[sort.key] ? sunucuSiralamasi(katalogHam, sort) : undefined,
      // katman çizilmiyorsa tf gönderilmez: görünmeyen filtre listeyi daraltmaz (pano yalan söylemez)
      tf: katalog && adres.tf.length ? adres.tf : undefined,
    }),
    [base, cur, minSapma, sort, katalog, katalogHam, adres.tf],
  )
  const gorunum = useTabloGorunumleri({
    tablo: 'kalemler',
    katalog,
    adres,
    siralama: sort ? `${sort.key}:${sort.dir}` : null,
    setSiralama: (v) => {
      const [k, d] = (v ?? '').split(':')
      setSort(k && (d === 'asc' || d === 'desc') ? { key: k, dir: d } : null)
    },
  })
  const q = useInfiniteQuery({
    queryKey: ['order-items', params],
    initialPageParam: 0,
    queryFn: async ({ pageParam, signal }) => parseItemPage(await apiGet('/api/orders/items', { query: { ...params, limit: ITEM_PAGE, offset: pageParam } }, signal)),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.rows.length, 0)
      return last.total !== null && loaded < last.total && last.rows.length > 0 ? loaded : undefined
    },
  })
  const rows = useMemo(() => q.data?.pages.flatMap((p) => p.rows) ?? [], [q.data])
  const first = q.data?.pages[0] ?? null
  const gorunenler = useMemo(() => rows.map((r) => String(r.id)), [rows])
  const secim = useSecim('siparis-kalem', { tur: 'kalem', sayfaAdi: 'Siparişler', gorunenler })
  const selected = secim.secili
  const selIds = secim.ids.map(Number).filter((n) => Number.isInteger(n) && n > 0)
  const over = selIds.length > SECILI_KALEM_SINIRI
  // Excel ekranla aynı sırayı (son alım dahil), tablo filtresini (tf) ve görünen sütunları taşır
  const filteredUrl = itemsExportUrl(katalog ? { ...params, sutunlar: excelSutunlari(adres.sutunlar, katalogHam) } : params)
  const selectedUrl = itemsExportUrl({ sort_by: params.sort_by, sort_dir: params.sort_dir, siralama: params.siralama }, selIds)
  const disaAktar = useDisaAktar({ secimSayisi: selIds.length, secimUrl: over ? null : selectedUrl, listeUrl: filteredUrl })
  // Mesaj 40: kalem Excel'i sayfanın eylem çubuğuna bildirilir (tek çubuk). Tıklama en son adresi çağırır (ref);
  // bildirim yalnız görünen alanlar değişince (adres · kilit · sayılar) — her çizimde yeni nesne döngü kurmaz.
  const daListe = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: filteredUrl, kisayol: false })
  const kalemToplam = first?.total ?? null
  const excel = useExcelEylemi(daListe, {
    sayi: kapsamMetni(kalemToplam, 'kalem'),
    secili: selIds.length,
    tumu: kalemToplam,
    onKapsam: (k) => (k === 'secili' ? disaAktar.calistir() : daListe.calistir()),
    testId: 'kalem-excel',
  })
  const sonExcel = useRef(excel)
  useEffect(() => {
    sonExcel.current = excel
  })
  useEffect(() => {
    onExcel({
      ...sonExcel.current,
      onClick: () => sonExcel.current.onClick?.(),
      onKapsam: (k) => sonExcel.current.onKapsam?.(k),
    })
  }, [onExcel, excel.url, excel.kilit, excel.sayi, excel.secili, excel.tumu])
  useEffect(() => () => onExcel(null), [onExcel])
  const kalemKaydet = useSeciminKaydetEylemi('kalem', secim.ids)
  const kalemEylem = [...useSecimEylemleri({ sayfa: 'siparis-kalem', tur: 'kalem', ids: secim.ids, hedef: 'kalem', excel: over ? null : selectedUrl }), kalemKaydet.eylem]
  const currencies = [...new Set([...(first?.byCur.map((c) => c.currency) ?? []), ...(cur ? [cur] : [])])]

  const cols: Column<ItemRow>[] = [
    { key: 'siparis', tur: 'kod', header: 'Sipariş', cell: (r) => r.orderNo ?? <NoData />, width: '112px', mono: true, priority: 2 },
    { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (r) => fmtDate(r.date) ?? <NoData />, sortValue: () => null, priority: 3 },
    { key: 'tedarikci', tur: 'metin', header: 'Tedarikçi', cell: (r) => <span className="dui-truncate" title={r.supplier ?? undefined}>{r.supplier ?? <NoData />}</span>, width: 'minmax(100px, 2fr)', priority: 2 },
    {
      key: 'urun', tur: 'metin',
      header: 'Ürün',
      cell: (r) => (
        <span className="dui-truncate" title={[r.product, r.productCode].filter(Boolean).join(' · ')}>
          {r.product ?? r.productCode ?? <NoData />}
        </span>
      ),
      width: 'minmax(120px, 2fr)',
      phoneSlot: 'title',
    },
    { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (r) => fmtInt(r.quantity) ?? <NoData />, priority: 3 },
    {
      key: 'fiyat',
      header: 'Birim fiyat',
      cell: (r) => (r.unitPrice === null ? <NoData /> : `${fmtAnlamli(r.unitPrice, neededDigits([r.unitPrice, r.priceAvg]))} ${r.currency ?? ''}`.trim()),
      tur: 'tutar',
      width: '108px',
      mono: true,
      phoneSlot: 'value',
    },
    {
      key: 'ortalama',
      header: 'Ortalama',
      cell: (r) => (r.priceAvg === null ? <NoData /> : <span title={`${fmtInt(r.priceAvgN) ?? '—'} kalemden`}>{fmtAnlamli(r.priceAvg, neededDigits([r.unitPrice, r.priceAvg]))}</span>),
      tur: 'sayi',
      width: '84px',
      mono: true,
      priority: 2,
    },
    {
      key: 'sonalim',
      header: 'Son alım',
      cell: (r) => <SonAlimHucre s={r.sonAlim} rowDate={r.date} onOpenOrder={(id) => open({ kind: 'siparis', id })} />,
      sortValue: () => null,
      tur: 'sayi',
      width: '112px',
      priority: 2,
    },
    {
      key: 'degisim',
      header: 'Değişim',
      cell: (r) => <DegisimHucre s={r.sonAlim} />,
      sortValue: () => null,
      tur: 'sayi',
      width: '92px',
      priority: 2,
    },
    {
      key: 'sapma',
      header: 'Ortalamaya göre',
      cell: (r) =>
        r.deviation === null ? (
          <span title="ortalama 2’den az kalemden ya da birim fiyat/ürün yok">
            <NoData />
          </span>
        ) : (
          <StatusBadge kind={Math.abs(r.deviation) >= 20 ? 'uyari' : 'normal'}>{fmtPct(r.deviation, { signed: true })}</StatusBadge>
        ),
      sortValue: () => null,
      tur: 'sayi',
      width: '124px',
      phoneSlot: 'badge',
    },
    { key: 'tutar', header: 'Tutar', tur: 'tutar', cell: (r) => (r.amount === null ? <NoData /> : `${fmtInt(r.amount)} ${r.currency ?? ''}`.trim()), sortValue: () => null, priority: 2 },
  ]

  return (
    <div className="dui-stack dui-fill">
      {first && first.byCur.length > 0 && (
        <TelefonAraci className="dui-grid-4" data-testid="kalem-pb">
          {first.byCur.map((c) => (
            <Card key={c.currency} title={c.currency} gap="tight">
              <span className="dui-metric__value dui-num">{fmtAmount(c.amount) ?? <NoData />}</span>
              <span className="dui-metric__sub">
                {fmtInt(c.items) ?? '—'} kalem · sapması hesaplanan {c.deviationN === null ? 'veri yok' : `${fmtInt(c.deviationN)} kalem`}
              </span>
            </Card>
          ))}
        </TelefonAraci>
      )}
      <TelefonAraci as="span" className="dui-eylem-grubu">
        <InfoTip label="Kalem kuralı" testId="kalem-kurali">
          {first?.deviationRule ? `Ortalamaya göre = ${first.deviationRule}.` : ''} {first?.scopeRule ? `Ortalama kapsamı: ${first.scopeRule}.` : ''} Para birimleri ayrı; toplanmaz.
        </InfoTip>
        {first?.sonAlimSayac && (
          <InfoTip label="Son alım kuralı" testId="son-alim-kurali">
            {`Son alım · dönemden bağımsız: aynı firma · aynı ürün kodu · aynı para birimi ve ölçü birimi, bu kalemden önceki gerçek son alım (yıl süzgeci sınırlamaz; aynı gün sayılmaz; o gün birden çok alım varsa miktar ağırlıklı ortalama) · değişim: artış pahalı, düşüş ucuz, ${notrBandMetni(first.sonAlimNotrPct)} · ilk alım: önceki alım yok · karşılaştırılmaz: farklı para birimi, farklı ölçü birimi ya da 10× şüphe. Süzgeçte ${fmtInt(first.sonAlimSayac.karsilastirilan) ?? '—'} kalemde karşılaştırıldı · ilk alım ${fmtInt(first.sonAlimSayac.ilkAlim) ?? '—'} · karşılaştırılmaz ${fmtInt(first.sonAlimSayac.karsilastirilamaz) ?? '—'} · veri yok ${fmtInt(first.sonAlimSayac.veriYok) ?? '—'}.`}
          </InfoTip>
        )}
        {currencies.length > 1 && (
          <Segmented
            label="Kalem para birimi"
            value={cur ?? 'tum'}
            onChange={(v) => setCur(v === 'tum' ? null : v)}
            options={[{ value: 'tum', label: 'Tümü' }, ...currencies.map((c) => ({ value: c, label: c }))]}
          />
        )}
        <Segmented
          label="En az sapma"
          value={minSapma}
          onChange={(v) => setMinSapma(v)}
          options={[
            { value: '0', label: 'Tüm kalemler' },
            { value: '20', label: '±%20+' },
            { value: '50', label: '±%50+' },
          ]}
        />
      </TelefonAraci>
      {q.isPending ? (
        <Skeleton layout="tablo" label="Kalemler yükleniyor" />
      ) : q.isError ? (
        <ErrorState title="Kalemler alınamadı" message={`${errorText(q.error)} — eski liste gösterilmez.`} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
      ) : katalog ? null : (
        <DataTable
          rows={rows}
          columns={cols}
          rowKey={(r) => String(r.id)}
          label="Sipariş kalemleri"
          onOpen={(r) => {
            if (r.orderId !== null) open({ kind: 'siparis', id: r.orderId })
          }}
          selectable
          selected={selected}
          onSelectionChange={secim.tablodan}
          sort={sort}
          onSortChange={setSort}
          height="fill"
          onSayfa={setTabloSayfasi}
          minWidth={1180}
          empty={<EmptyState kind={bosTuruOzetten(null, cur !== null || minSapma !== '0')} title="Bu süzgeçte kalem yok" testId="kalem-bos" />}
        />
      )}
      {katalog && !q.isError && (
        <FiltreliTablo
          katalog={katalog}
          filtreler={adres.filtreler}
          onFiltreler={adres.setFiltreler}
          sutunlar={adres.sutunlar}
          onSutunlar={adres.setSutunlar}
          degerYukle={degerYukleyici('kalemler', base)}
          ozet={first?.tabloOzet ?? null}
          ozetBekliyor={q.isFetching && !q.isFetchingNextPage}
          hazirSetler={HAZIR_SETLER}
          goreliEk={GORELI_EK}
          terfi={adres.terfi}
          terfiNotu={adres.terfiNotu}
          indir={adres.indir}
          birakilincaSay={satirSayaci('/api/orders/items', { ...params, tf: undefined })}
          gorunum={
            <TabloGorunumMenusu
              tabloAdi="Kalemler"
              gorunumler={gorunum.gorunumler}
              aktifId={gorunum.aktifId}
              degisti={gorunum.degisti}
              hata={gorunum.hata}
              onAc={gorunum.onAc}
              onKaydet={() => void gorunum.onKaydet()}
              onYeni={gorunum.onYeni}
              onGeriAl={gorunum.onGeriAl}
            />
          }
        >
          {(h) => {
            if (q.isPending) return <Skeleton layout="tablo" label="Kalemler yükleniyor" />
            const yerelMap = new Map(cols.filter((c) => YEREL[c.key]).map((c) => [YEREL[c.key]!.anahtar, { ...c, key: YEREL[c.key]!.anahtar }]))
            const byKey = new Map(katalog.sutunlar.map((s) => [s.anahtar, s]))
            const gorunen = telefonKartYerleri(
              adres.sutunlar
                .map((a) => {
                  const y = yerelMap.get(a)
                  if (y) return genislik[a] ? { ...y, width: `${genislik[a]}px` } : y
                  const s = byKey.get(a)
                  return s ? katalogKolonu(s, genislik[a]) : null
                })
                .filter((c): c is Column<ItemRow> => c !== null),
              KALEM_KARTI,
            )
            return (
              <DataTable
                rows={rows}
                columns={gorunen}
                rowKey={(r) => String(r.id)}
                label="Sipariş kalemleri"
                onOpen={(r) => {
                  if (r.orderId !== null) open({ kind: 'siparis', id: r.orderId })
                }}
                selectable
                selected={selected}
                onSelectionChange={secim.tablodan}
                sort={sort}
                onSortChange={setSort}
                height="fill"
                onSayfa={setTabloSayfasi}
                minWidth={minTableWidth(gorunen, { selectable: true })}
                headerExtra={h.basEki}
                headerClass={h.basSinifi}
                pinFirst
                onResize={genislikYaz}
                elleGenislik={genislik}
                onSiraDegis={adres.setSutunlar}
                empty={<EmptyState kind={bosTuruOzetten(first?.tabloOzet ?? null, adres.filtreler.length > 0 || cur !== null || minSapma !== '0')} title={adres.filtreler.length ? 'Bu filtrelerle kalem yok' : 'Bu süzgeçte kalem yok'} testId="kalem-bos" />}
              />
            )
          }}
        </FiltreliTablo>
      )}
      {over && (
        <NoticeCard kind="kismi" title={`${fmtInt(selIds.length)} kalem seçili — Excel en çok ${fmtInt(SECILI_KALEM_SINIRI)} kalem alır`}>
          Seçimi {fmtInt(SECILI_KALEM_SINIRI)} kaleme indirin ya da eylem çubuğundaki Excel › Tümü ile tüm süzgeci aktarın. Fazlası sessizce kesilmez.
        </NoticeCard>
      )}
      <SelectionBar
        count={selIds.length}
        unit="kalem"
        note={secim.gizli > 0 ? `${fmtInt(secim.gizli)} seçili bu süzgeçte görünmüyor · seçimde kalır` : undefined}
        actions={kalemEylem}
        onClear={secim.temizle}
        emptyHint={`Satır seçerek karşılaştırın ya da toplu analiz açın · en çok ${fmtInt(SECILI_KALEM_SINIRI)}`}
      />
      {kalemKaydet.diyalog}
      <ListFooter sayfa={tabloSayfasi}
        hints={[
          { keys: ['j', 'k'], label: 'satır' },
          { keys: ['↵'], label: 'siparişi aç' },
          { keys: ['x'], label: 'seç' },
        ]}
        more={q.hasNextPage ? { label: `Sonraki ${fmtInt(ITEM_PAGE)} kalemi yükle`, busy: q.isFetchingNextPage, onLoad: () => void q.fetchNextPage() } : null}
        count={
          first?.total !== null && first?.total !== undefined
            ? `${fmtInt(rows.length)} / ${fmtInt(first.total)} kalem · sapması hesaplanamayan ${fmtInt(first.deviationNull) ?? '—'}`
            : `${fmtInt(rows.length)} kalem`
        }
      />
    </div>
  )
}
