/**
 * Sipariş çekmecesi › Özet › Nakliye (Mesaj 29 m29-siparis-nakliye; süreç zaman çizelgesinin altında, sekme sayısı değişmez).
 * Dört hal: kesin (aynı siparişte ayrı nakliye kalemi) · olası (yalnız nakliye siparişi ± N gün — KAPI kararı 1: toplama
 * girmez, bağla/reddet bu turda YOK) · yok ("dahil olabilir, bilinmiyor" — hiçbir zaman "dahil") · bilinen (bağlı teklifteki
 * Yükleme Tipi). Teklif "nakliye dahil" deyip ayrı nakliye ödendiyse "teklifle çelişiyor" (KAPI kararı 2).
 * Sipariş Yükleme Tipi (2026-10-04): siparişte değer varsa KESİN bilgi ("Siparişte: …"); "dahil olabilir, bilinmiyor" yalnız
 * sütun yokken. Siparişte "hariç" + nakliye kalemi yok → "nakliye ayrı ödenmeli; kalemi bulunamadı". Çelişkinin kaynağı
 * sipariş (kesin) ya da teklif; teklif ≠ sipariş → "teklifte X, siparişte Y". Etiketler TEK sözlükten (yuklemeTipiAdi).
 * Sayılar sunucudan (`/api/orders/{id}` → `nakliye`); tarayıcı hesap yapmaz.
 */
import type { DrawerRef } from './drawerState'
import { EmptyState, EntityLink, NoData, SectionHead, StatusBadge, fmtAmount, fmtInt, fmtPct } from '../ui'
import { num, str } from '../pages/satinalma/veri'
import { yuklemeTipiAdi } from './teklifKarsilastirmaVeri'

type OnOpen = (r: DrawerRef) => void

export interface NakliyeKaynak {
  orderId: number
  orderNo: string | null
  bag: string
  kalem: number
  tutar: number | null
  gunFarki: number | null
}

export interface NakliyeOzeti {
  tutar: number | null
  kalem: number
  kurYok: number
  kaynak: NakliyeKaynak[]
}

export interface SiparisNakliyeVeri {
  kuralTanimli: boolean
  neden: string | null
  durum: 'kesin' | 'olasi' | 'yok'
  kesin: NakliyeOzeti | null
  olasi: (NakliyeOzeti & { oran: number | null }) | null
  oran: number | null
  yalnizNakliye: boolean
  bagliMal: { orderId: number; orderNo: string | null; gunFarki: number | null } | null
  teklif: { yuklemeTipi: string | null; etiket: string | null; karisik: boolean; teklif: number; teklifNo: string | null } | null
  celiski: boolean
  /** çelişkinin kaynağı: sipariş (kesin) ya da bağlı teklif */
  celiskiKaynagi: 'siparis' | 'teklif' | null
  /** siparişteki Yükleme Tipi (mal kalemlerinden; karışıksa dağılım); sütun yoksa null */
  siparis: { yuklemeTipi: string; kimeAit: string | null; karisik: boolean; dagilim: { tip: string; kimeAit: string | null; kalem: number }[] } | null
  haricKalemsiz: string | null
  teklifFarki: string | null
  pencereGun: number | null
  kural: string | null
  kesinKurali: string | null
  olasiKurali: string | null
}

function rec(v: unknown): Record<string, unknown> | null {
  return v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
}

function ozet(v: unknown): NakliyeOzeti | null {
  const o = rec(v)
  if (!o || o.var !== true) return null
  const kaynak = Array.isArray(o.kaynak) ? o.kaynak : []
  return {
    tutar: num(o.tutar_try),
    kalem: num(o.kalem) ?? 0,
    kurYok: num(o.kur_yok) ?? 0,
    kaynak: kaynak.map((x) => {
      const k = rec(x) ?? {}
      return { orderId: num(k.order_id) ?? 0, orderNo: str(k.order_no), bag: str(k.bag) ?? '', kalem: num(k.kalem) ?? 0, tutar: num(k.tutar_try), gunFarki: num(k.gun_farki) }
    }),
  }
}

/** `/api/orders/{id}` yanıtının `nakliye` alanı → görünüm verisi; alan yoksa null (bölüm çizilmez). */
export function parseSiparisNakliye(raw: unknown): SiparisNakliyeVeri | null {
  const n = rec(rec(raw)?.nakliye)
  if (!n) return null
  const t = rec(n.teklif)
  const o = rec(n.olasi)
  const b = rec(n.bagli_mal_siparisi)
  const durum = n.durum === 'kesin' || n.durum === 'olasi' ? n.durum : 'yok'
  const olasi = ozet(o)
  const sp = rec(n.siparis)
  const ck = n.celiski_kaynagi
  return {
    kuralTanimli: n.kural_tanimli === true,
    neden: str(n.neden),
    durum,
    kesin: ozet(n.ayri_nakliye),
    olasi: olasi ? { ...olasi, oran: num(o?.nakliye_mal_orani_pct) } : null,
    oran: num(n.nakliye_mal_orani_pct),
    yalnizNakliye: n.siparis_yalniz_nakliye === true,
    bagliMal: b ? { orderId: num(b.order_id) ?? 0, orderNo: str(b.order_no), gunFarki: num(b.gun_farki) } : null,
    teklif: t
      ? { yuklemeTipi: str(t.yukleme_tipi), etiket: str(t.etiket), karisik: t.karisik === true, teklif: num(t.teklif) ?? 0, teklifNo: str(t.teklif_no) }
      : null,
    celiski: n.celiski === true,
    celiskiKaynagi: ck === 'siparis' || ck === 'teklif' ? ck : null,
    siparis:
      sp && str(sp.yukleme_tipi)
        ? {
            yuklemeTipi: str(sp.yukleme_tipi) ?? '',
            kimeAit: str(sp.kime_ait),
            karisik: sp.karisik === true,
            dagilim: (Array.isArray(sp.dagilim) ? sp.dagilim : []).map((x) => {
              const d = rec(x) ?? {}
              return { tip: str(d.yukleme_tipi) ?? '', kimeAit: str(d.kime_ait), kalem: num(d.kalem) ?? 0 }
            }),
          }
        : null,
    haricKalemsiz: n.haric_kalemsiz === true ? (str(n.haric_kalemsiz_notu) ?? 'nakliye ayrı ödenmeli; kalemi bulunamadı') : null,
    teklifFarki: str(rec(n.teklif_farki)?.not),
    pencereGun: num(n.pencere_gun),
    kural: str(n.kural),
    kesinKurali: str(n.kesin_kurali),
    olasiKurali: str(n.olasi_kurali),
  }
}

/** "3 gün sonra" / "2 gün önce" / "aynı gün". */
export function gunMetni(g: number | null): string | null {
  if (g === null) return null
  if (g === 0) return 'aynı gün'
  return `${fmtInt(Math.abs(g))} gün ${g > 0 ? 'sonra' : 'önce'}`
}

function celiskiRozeti(v: SiparisNakliyeVeri) {
  return v.celiskiKaynagi === 'siparis' ? 'siparişle çelişiyor' : 'teklifle çelişiyor'
}

function SiparisDegeri({ v }: { v: SiparisNakliyeVeri }) {
  const s = v.siparis
  if (!s) return <NoData>veri yok · siparişte Yükleme Tipi sütunu yok</NoData>
  if (s.karisik)
    return (
      <span data-testid="nakliye-siparis-karisik">
        {'kalemlerde farklı: '}
        {s.dagilim.map((d, i) => (
          <span key={d.tip}>
            {i > 0 && ' · '}
            {d.kimeAit ?? (d.tip === 'bilinmiyor' ? 'bilinmiyor' : d.tip)} <span className="dui-num">{fmtInt(d.kalem)}</span> kalem
          </span>
        ))}
      </span>
    )
  return (
    <>
      <span>{yuklemeTipiAdi(s.yuklemeTipi) ?? s.kimeAit}</span>
      {v.celiski && v.celiskiKaynagi === 'siparis' && (
        <>
          {' '}
          <StatusBadge kind="uyari">ayrı nakliye ödendi</StatusBadge>
        </>
      )}
    </>
  )
}

function TeklifDegeri({ v }: { v: SiparisNakliyeVeri }) {
  const t = v.teklif
  if (!t) return <NoData>veri yok · bağlı teklif yok</NoData>
  if (t.karisik) return <NoData>kalemlerde farklı ya da eksik</NoData>
  if (!t.yuklemeTipi) return <NoData>veri yok · Yükleme Tipi okunamıyor</NoData>
  return (
    <>
      <span>{yuklemeTipiAdi(t.yuklemeTipi) ?? t.etiket}</span>
      {t.teklifNo && (
        <>
          {' · '}
          <span className="dui-num">{t.teklifNo}</span>
        </>
      )}
      {v.celiski && v.celiskiKaynagi !== 'siparis' && (
        <>
          {' '}
          <StatusBadge kind="uyari">teklifle çelişiyor</StatusBadge>
        </>
      )}
      {v.teklifFarki && (
        <>
          {' · '}
          <span data-testid="nakliye-teklif-farki">{v.teklifFarki}</span>
        </>
      )}
    </>
  )
}

function Kural({ v }: { v: SiparisNakliyeVeri }) {
  return (
    <>
      <span>Nakliye kalemi: Ayarlar › Nakliye ve ticari şartlar kuralı.</span>
      {v.kesinKurali && <span>{v.kesinKurali}</span>}
      {v.olasiKurali && <span>{v.olasiKurali}</span>}
      <span>Dahil mi: siparişte Yükleme Tipi varsa o kesin bilgidir; yoksa bağlı teklifteki değer yazılır, “dahil” çıkarımı yapılmaz.</span>
      {v.kural && <span>{v.kural}</span>}
    </>
  )
}

export function SiparisNakliye({ v, onOpen, tedarikci }: { v: SiparisNakliyeVeri; onOpen: OnOpen; tedarikci: string | null }) {
  const gun = v.pencereGun === null ? 'N' : fmtInt(v.pencereGun)
  const siparis = (id: number, no: string | null) => (
    <EntityLink onOpen={() => onOpen({ kind: 'siparis', id })} title="Siparişi aç">
      <span className="dui-num">{no ?? `#${id}`}</span>
    </EntityLink>
  )
  if (!v.kuralTanimli)
    return (
      <section data-testid="siparis-nakliye" data-durum="kural-yok">
        <SectionHead title="Nakliye" />
        <EmptyState kind="veri-yok" title="Nakliye kalemi tanımı yok">
          {v.neden ?? 'Ayarlar › Nakliye ve ticari şartlar’da nakliye kalemi kuralı tanımlanınca açılır.'}
        </EmptyState>
        <dl className="dui-kv">
          <dt>Siparişte</dt>
          <dd>
            <SiparisDegeri v={v} />
          </dd>
          <dt>Teklifte</dt>
          <dd>
            <TeklifDegeri v={v} />
          </dd>
        </dl>
      </section>
    )
  const k = v.kesin
  const o = v.olasi
  const sipKesin = v.siparis && !v.siparis.karisik ? v.siparis : null
  const bilinen = !k && !o && v.teklif?.yuklemeTipi
  return (
    <section data-testid="siparis-nakliye" data-durum={v.durum} data-celiski={v.celiski ? 'evet' : 'hayir'}>
      <SectionHead title="Nakliye" info={<Kural v={v} />} infoLabel="Nakliye nasıl bulundu?" />
      <p className="dui-sentence__rule" data-testid="nakliye-cumle">
        {k ? (
          <>
            {v.yalnizNakliye ? 'Bu sipariş yalnız nakliye: ' : 'Ayrı nakliye ödendi: '}
            <span className="dui-num">{fmtAmount(k.tutar, 'TL') ?? 'kur yok'}</span>
            {v.oran !== null && (
              <>
                {' · malın '}
                <span className="dui-num">{fmtPct(v.oran)}</span>’si
              </>
            )}{' '}
            <StatusBadge kind="normal">kesin</StatusBadge>
            {v.celiski && v.celiskiKaynagi === 'siparis' && (
              <>
                {' '}
                <StatusBadge kind="uyari">{celiskiRozeti(v)}</StatusBadge>
              </>
            )}
          </>
        ) : o ? (
          <>
            {'Ayrı nakliye ödenmiş olabilir: '}
            <span className="dui-num">{fmtAmount(o.tutar, 'TL') ?? 'kur yok'}</span>
            {o.oran !== null && (
              <>
                {' · malın '}
                <span className="dui-num">{fmtPct(o.oran)}</span>’si
              </>
            )}{' '}
            <StatusBadge kind="uyari">olası</StatusBadge>
          </>
        ) : sipKesin ? (
          <>
            {'Siparişte: '}
            {yuklemeTipiAdi(sipKesin.yuklemeTipi) ?? sipKesin.kimeAit}{' '}
            <StatusBadge kind="normal">kesin</StatusBadge>
            {v.haricKalemsiz && (
              <>
                {' · '}
                <span data-testid="nakliye-haric-kalemsiz">{v.haricKalemsiz}</span>{' '}
                <StatusBadge kind="uyari">kalem yok</StatusBadge>
              </>
            )}
          </>
        ) : v.siparis ? (
          <>{'Ayrı nakliye kalemi yok · siparişte kalemlerin yükleme tipi farklı'}</>
        ) : bilinen ? (
          <>
            {yuklemeTipiAdi(v.teklif?.yuklemeTipi ?? null) ?? v.teklif?.etiket}
            {' · bağlı teklifte yazıyor '}
            <StatusBadge kind="notr">bilinen</StatusBadge>
          </>
        ) : (
          <>
            {'Ayrı nakliye kalemi yok · dahil olabilir, bilinmiyor'}
          </>
        )}
      </p>
      <dl className="dui-kv">
        {k && !v.yalnizNakliye && (
          <>
            <dt>Bağlantı</dt>
            <dd>
              aynı sipariş · <span className="dui-num">{fmtInt(k.kalem)}</span> nakliye kalemi
              {k.kurYok > 0 && (
                <>
                  {' · kur yok '}
                  <span className="dui-num">{fmtInt(k.kurYok)}</span>
                </>
              )}
            </dd>
          </>
        )}
        {v.yalnizNakliye && (
          <>
            <dt>Mal siparişi</dt>
            <dd>
              {v.bagliMal ? (
                <>
                  {'olası: '}
                  {siparis(v.bagliMal.orderId, v.bagliMal.orderNo)}
                  {' · '}
                  {gunMetni(v.bagliMal.gunFarki)}
                  {' · kural ± '}
                  <span className="dui-num">{gun}</span>
                  {' gün '}
                  <StatusBadge kind="uyari">olası</StatusBadge>
                </>
              ) : (
                <NoData>± {gun} gün içinde mal siparişi yok · bağlanamadı</NoData>
              )}
            </dd>
          </>
        )}
        {o && (
          <>
            <dt>{k ? 'Olası ek' : 'Bağlantı'}</dt>
            <dd data-testid="nakliye-olasi">
              {o.kaynak.map((x, i) => (
                <span key={x.orderId}>
                  {i > 0 && ', '}
                  {'yalnız nakliye siparişi '}
                  {siparis(x.orderId, x.orderNo)}
                  {' · aynı tedarikçi · '}
                  {gunMetni(x.gunFarki)}
                </span>
              ))}
              {' · kural ± '}
              <span className="dui-num">{gun}</span>
              {' gün'}
              {k && (
                <>
                  {' · '}
                  <span className="dui-num">{fmtAmount(o.tutar, 'TL') ?? 'kur yok'}</span>
                </>
              )}
              {' · toplamlara girmez'}
            </dd>
          </>
        )}
        {!k && !o && !v.yalnizNakliye && (
          <>
            <dt>Aranan</dt>
            <dd>
              aynı sipariş ve {tedarikci ?? 'tedarikçi'}’nin ± <span className="dui-num">{gun}</span> gün siparişleri ·{' '}
              <span className="dui-num">0</span> nakliye kalemi
            </dd>
          </>
        )}
        <dt>Siparişte</dt>
        <dd>
          <SiparisDegeri v={v} />
        </dd>
        <dt>Teklifte</dt>
        <dd>
          <TeklifDegeri v={v} />
        </dd>
        <dt>Teslim şekli</dt>
        <dd>
          <NoData />
        </dd>
      </dl>
    </section>
  )
}
