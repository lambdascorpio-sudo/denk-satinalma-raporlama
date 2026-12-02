/**
 * Tur 37-J (Mesaj 26 karar 9) — Pazarlık hazırlık kartı. Tek sayfa, Yazdır / PDF (tarayıcı yazdırma; ui/print.css).
 * Kaynak: `GET /api/yonetici/pazarlik/{supplier_id}` (tedarikçi çekmecesi uçlarının tek yanıtı — yeniden hesaplama yok).
 * Seçici: son bakılanlar (bu tarayıcı) + harcamaya göre ilk tedarikçiler + arama; seçim adrese (`?tedarikci=`).
 * Tur 37-L ekleri (`ekler`): teslim süresi (gün), açık gecikmiş sipariş, segment, son sipariş, kardeş firmada BİRİM fiyat +
 * hangi tedarikçi; vade YALNIZ veri varsa (yoksa şeritte hiç yok). Eksik alan "veri yok" (uydurma yok).
 */
import { TesisKirilimHucresi } from "../satinalma/tabloFiltreBag";
import { useEffect, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { useApiGet } from "../../api/query";
import { buildUrl } from "../../api/client";
import { useDisaAktar } from "../../components/indirme";
import { useExcelEylemi } from "../../components/IndirmeBildirimi";
import {
  FiltreliDataTable,
  tesisKirilimiVar,
  tesisKirilimKolonu,
  veriTarihi,
} from "../satinalma/tabloFiltreBag";
import { errorText } from "../../components/ErrorBox";
import {
  parseFiyatEndeksi,
  ZenginlikBlok,
} from "../../drawer/TedarikciCekmece";
import { useDrawerStack } from "../../drawer/drawerState";
import { useFilters, filterSearch } from "../../shell/filters";
import {
  BarTrend,
  ActionBar,
  ACTIONS,
  Bilgi,
  PageFrame,
  Card,
  EntityLink,
  HBar,
  LineChart,
  Metric,
  MetricStrip,
  NoData,
  NoticeCard,
  SearchSelect,
  Skeleton,
  fmtAyKisa,
  fmtDate,
  fmtDec,
  fmtInt,
  fmtOne,
  fmtPct,
  type LineSeries,
  type SearchOption,
  type StripItem,
} from "../../ui";
import { arr, num, obj, str, type Obj } from "../yonetim/istek";
import { SEGMENT_ADI } from "../PortfoyPage";
import { KuralBilgisi, tutarMetni, useKapsamMetni } from "./YoneticiPage";
import {
  parseSecenekler,
  sonBakilanaEkle,
  sonBakilanlar,
  type Secenekler,
} from "./veri";

export interface Pazarlik {
  id: number;
  ad: string | null;
  hacimToplam: number | null;
  hacimAylik: { ay: string; deger: number | null }[];
  /** Tur 77: hacim tesis başına (toplam + firma); kapı kapalıyken boş */
  hacimTesis: Record<string, unknown>[];
  hacimFirma: { ad: string | null; tesisKirilimi: Record<string, unknown>[] }[];
  endeks: ReturnType<typeof parseFiyatEndeksi>;
  otif: number | null;
  cuzdan: Obj | null;
  ekler: PazarlikEkleri | null;
  basis: Obj;
}

/** Tur 77: firmanın bu tedarikçiden tesis başına son kalemi; para birimi satırınki. */
export interface KardesTesisKovasi {
  tesis: unknown;
  sonFiyat: number | null;
  sonTarih: string | null;
  alim: number | null;
  currency: string | null;
}

/** Kardeş firmada birim fiyat satırı (Tur 37-L, `ekler.kardes.rows`). */
export interface KardesBirim {
  productId: number | null;
  productName: string | null;
  currency: string | null;
  tesisKirilimi: KardesTesisKovasi[];
  firma: string | null;
  sonFiyat: number | null;
  sonTarih: string | null;
  kardesFirma: string | null;
  kardesTedarikciId: number | null;
  kardesTedarikci: string | null;
  kardesFiyat: number | null;
  kardesTarih: string | null;
  farkPct: number | null;
  dahaUcuz: boolean;
}
export interface PazarlikEkleri {
  teslimGun: number | null;
  gecikmis: number | null;
  segment: string | null;
  sonSiparis: {
    orderId: number;
    orderNo: string | null;
    tarih: string | null;
  } | null;
  vade: { enSik: string; siparis: number | null; toplam: number | null } | null;
  kardes: KardesBirim[];
  kardesNeden: string | null;
  kardesKural: string | null;
  dahaUcuzUrun: number | null;
}

export function parseEkler(x: unknown): PazarlikEkleri | null {
  const o = obj(x);
  if (!o) return null;
  const ss = obj(o.son_siparis);
  const ssId = num(ss?.order_id);
  const v = obj(o.vade);
  const k = obj(o.kardes) ?? {};
  return {
    teslimGun: num(o.teslim_suresi_gun),
    gecikmis: num(o.acik_gecikmis_siparis),
    segment: str(o.segment),
    sonSiparis:
      ss && ssId !== null
        ? { orderId: ssId, orderNo: str(ss.order_no), tarih: str(ss.tarih) }
        : null,
    vade:
      v && str(v.en_sik)
        ? {
            enSik: str(v.en_sik)!,
            siparis: num(v.siparis),
            toplam: num(v.siparis_toplam),
          }
        : null,
    kardes: arr(k.rows).flatMap((r) => {
      const y = obj(r);
      return y
        ? [
            {
              productId: num(y.product_id),
              productName: str(y.product_name),
              currency: str(y.currency),
              tesisKirilimi: arr(y.tesis_kirilimi).flatMap((t) => {
                const z = obj(t);
                return z
                  ? [
                      {
                        tesis: z.tesis,
                        sonFiyat: num(z.son_fiyat),
                        sonTarih: str(z.son_tarih),
                        alim: num(z.alim),
                        currency: str(y.currency),
                      },
                    ]
                  : [];
              }),
              firma: str(y.firma),
              sonFiyat: num(y.son_fiyat),
              sonTarih: str(y.son_tarih),
              kardesFirma: str(y.kardes_firma),
              kardesTedarikciId: num(y.kardes_tedarikci_id),
              kardesTedarikci: str(y.kardes_tedarikci),
              kardesFiyat: num(y.kardes_birim_fiyat),
              kardesTarih: str(y.kardes_tarih),
              farkPct: num(y.fark_pct),
              dahaUcuz: y.daha_ucuz === true,
            },
          ]
        : [];
    }),
    kardesNeden: str(k.neden),
    kardesKural: str(k.kural),
    dahaUcuzUrun: num(k.daha_ucuz_urun),
  };
}

export function parsePazarlik(raw: unknown): Pazarlik | null {
  const o = obj(raw);
  const t = obj(o?.tedarikci);
  const id = num(t?.id);
  if (!o || !t || id === null) return null;
  const h = obj(o.hacim) ?? {};
  return {
    id,
    ad: str(t.ad),
    hacimToplam: num(h.toplam_try),
    hacimTesis: Array.isArray(h.tesis_kirilimi)
      ? (h.tesis_kirilimi as Record<string, unknown>[])
      : [],
    hacimFirma: arr(h.firma_kirilimi).flatMap((m) => {
      const x = obj(m);
      return x && Array.isArray(x.tesis_kirilimi) && x.tesis_kirilimi.length
        ? [
            {
              ad: str(x.company_name),
              tesisKirilimi: x.tesis_kirilimi as Record<string, unknown>[],
            },
          ]
        : [];
    }),
    hacimAylik: arr(h.aylik).flatMap((m) => {
      const x = obj(m);
      return x && str(x.month)
        ? [{ ay: str(x.month)!, deger: num(x.total_spend) }]
        : [];
    }),
    endeks: parseFiyatEndeksi(o.fiyat_endeksi),
    otif: num(obj(obj(o.teslim)?.scores)?.delivery),
    cuzdan: obj(o.cuzdan_payi),
    ekler: parseEkler(o.ekler),
    basis: obj(o.basis) ?? {},
  };
}

/** Hesaplanmamış endeksin şerit alt satırı (değer "veri yok" olarak çizilir; 100 yazılmaz). */
export const endeksDurumu = (d: string | null) =>
  d === "yetersiz" ? "hesaplanmadı: yetersiz veri" : "hesaplanmadı";

const sonDeger = (xs: (number | null)[]) =>
  [...xs].reverse().find((x): x is number => x !== null) ?? null;

/** Cüzdan payının en büyük satırı (kategori içinde payı en yüksek grup) — ham satır, uydurma yok. */
function cuzdanEnBuyuk(
  c: Obj | null,
): { grup: string | null; pay: number | null } | null {
  if (!c || str(c.durum) !== "hesaplandi") return null;
  const rows = arr(c.satirlar)
    .map(obj)
    .filter((x): x is Obj => x !== null);
  const r = rows.sort(
    (a, b) => (num(b.harcama_try) ?? 0) - (num(a.harcama_try) ?? 0),
  )[0];
  return r ? { grup: str(r.grup), pay: num(r.pay_pct) } : null;
}

/** Kardeş firmada DAHA UCUZ satırlar (sunucu sırası: önce daha ucuz, fark büyükten küçüğe). */
const dahaUcuzlar = (e: PazarlikEkleri | null): KardesBirim[] =>
  (e?.kardes ?? []).filter((r) => r.dahaUcuz);

/** Birim fiyat: "12,40 TRY" (para birimi ürün anahtarının parçası — toplanmaz, çevrilmez). */
const birimFiyat = (v: number | null, cur: string | null) =>
  v === null ? null : `${fmtDec(v, 2) ?? "—"} ${cur ?? ""}`.trim();

/** Tedarikçi seçici (karar 9): son bakılanlar + harcamaya göre ilk + arama. */
export function TedarikciSecici({
  s,
  value,
  onChange,
}: {
  s: Secenekler | null;
  value: number | null;
  onChange: (id: number) => void;
}) {
  const son = sonBakilanlar();
  const ad = (id: number) => s?.tedarikciler.find((t) => t.id === id);
  const opt = (
    t: { id: number; ad: string | null; tutar: number | null },
    group: string,
  ): SearchOption => ({
    value: String(t.id),
    label: `${t.ad ?? `#${t.id}`} · ${tutarMetni(t.tutar) ?? "veri yok"}`,
    group,
  });
  const options: SearchOption[] = [
    ...son.flatMap((id) => (ad(id) ? [opt(ad(id)!, "Son bakılanlar")] : [])),
    ...(s?.tedarikciler ?? [])
      .filter((t) => !son.includes(t.id) || !ad(t.id))
      .map((t) => opt(t, "En çok harcama")),
  ];
  return (
    <SearchSelect
      label="Tedarikçi seç"
      value={value === null ? "" : String(value)}
      options={options}
      placeholder="tedarikçi seçin"
      searchLabel="Tedarikçi ara"
      disabled={!s}
      onChange={(v) => onChange(Number(v))}
      testId="pazarlik-secici"
    />
  );
}

function useSecenekler(query: Record<string, unknown>) {
  const q = useApiGet("/api/yonetici/secenekler", { query });
  return { q, s: q.data !== undefined ? parseSecenekler(q.data) : null };
}

/** Genel bakıştaki 4. kart (alt sıra): son bakılan, yoksa harcamaya göre ilk tedarikçi. */
export function PazarlikOzet({
  query,
  acLink,
}: {
  query: Record<string, unknown>;
  acLink: (id: number) => ReactNode;
}) {
  const { q: sq, s } = useSecenekler(query);
  const { open } = useDrawerStack();
  const id =
    sonBakilanlar().find((x) => s?.tedarikciler.some((t) => t.id === x)) ??
    s?.tedarikciler[0]?.id ??
    null;
  const pq = useApiGet(
    "/api/yonetici/pazarlik/{supplier_id}",
    { path: { supplier_id: id ?? 0 }, query },
    { enabled: id !== null },
  );
  const p = pq.data !== undefined ? parsePazarlik(pq.data) : null;
  let govde: ReactNode;
  if (sq.isPending || (id !== null && pq.isPending))
    govde = <Skeleton layout="kart" adet={1} label="Pazarlık kartı yükleniyor" />;
  else if (sq.isError || pq.isError)
    govde = (
      <NoticeCard kind="hata" title="Pazarlık kartı alınamadı">
        {errorText(sq.error ?? pq.error)}
      </NoticeCard>
    );
  else if (id === null || !p)
    govde = <NoData>veri yok — bu seçimde siparişi olan tedarikçi yok</NoData>;
  else {
    const t = p.endeks?.tedarikci;
    const son = t ? sonDeger(t.degerler) : null;
    const grup =
      p.endeks?.grup.durum === "hesaplandi"
        ? sonDeger(p.endeks.grup.degerler)
        : null;
    const cz = cuzdanEnBuyuk(p.cuzdan);
    const kd = dahaUcuzlar(p.ekler);
    govde = (
      <div className="dui-stack">
        <span className="dui-yg-satir__bas">
          <span className="dui-card__sub">Tedarikçi</span>
          <EntityLink onOpen={() => open({ kind: "tedarikci", id: p.id })}>
            {p.ad ?? `#${p.id}`}
          </EntityLink>
        </span>
        <div className="dui-yg-sayi-satir">
          <span className="dui-yg-sayi-blok">
            <span className="dui-num dui-yg-sayi">
              {son === null ? <NoData /> : fmtOne(son)}
            </span>{" "}
            <span className="dui-card__sub">fiyat endeksi</span>
            <span className="dui-card__sub dui-yg-alt">
              {grup === null
                ? "diğerleri veri yok"
                : `diğerleri ${fmtOne(grup)}`}
            </span>
          </span>
        </div>
        <div className="dui-yg-kirilim" role="group" aria-label="Pazarlık özeti">
          <Metric
            label="Harcama"
            value={
              tutarMetni(p.hacimToplam) === null
                ? null
                : `${tutarMetni(p.hacimToplam)} TL`
            }
          />
          <Metric label="Cüzdan payı" value={cz ? fmtPct(cz.pay) : null} />
          <Metric
            label="OTIF"
            value={p.otif === null ? null : fmtPct(p.otif)}
          />
        </div>
        <span className="dui-card__sub">Kardeş firmada daha ucuz</span>
        {kd.length === 0 ? (
          <NoData />
        ) : (
          <ul className="dui-yg-liste__satirlar">
            {kd.slice(0, 3).map((r, i) => (
              <li
                key={`${r.productId ?? i}-${r.currency ?? ""}-${r.firma ?? ""}`}
                className="dui-yg-satir"
              >
                <div className="dui-yg-satir__ust">
                  <span className="dui-yg-satir__bas">
                    {r.productName ?? "—"}
                    <span className="dui-card__sub">
                      {`${r.kardesFirma ?? "—"} · ${r.kardesTedarikci ?? "—"} · ${birimFiyat(r.kardesFiyat, r.currency) ?? "—"}`}
                    </span>
                  </span>
                  <span className="dui-yg-satir__sag dui-num">
                    {fmtPct(r.farkPct) ?? "—"}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
        <span className="dui-yg-liste__alt">
          <span className="dui-num dui-card__sub">{`${fmtInt(Math.min(3, kd.length))} / ${fmtInt(kd.length)}`}</span>
          {acLink(p.id)}
        </span>
      </div>
    );
  }
  return (
    <Card
      title="Pazarlık hazırlık kartı"
      sub="4"
      gap="tight"
      info={
        <KuralBilgisi
          basis={{
            kural:
              str(p?.basis.kaynak) ?? "tedarikçi çekmecesi uçları tek yanıtta",
            raw: {},
          }}
          esik="eşik yok"
          kayit={`${fmtInt(s?.tedarikciler.length) ?? "—"} tedarikçi seçilebilir (kapsamda siparişi olan)`}
        />
      }
    >
      {govde}
    </Card>
  );
}

/** /yonetici/pazarlik?tedarikci=ID — tek sayfa, yazdırılabilir. */
export function PazarlikKartiPage() {
  const { apiQuery } = useFilters();
  const query = apiQuery as Record<string, unknown>;
  const [sp, setSp] = useSearchParams();
  const keep = filterSearch(sp);
  const kapsam = useKapsamMetni();
  const { s } = useSecenekler(query);
  const secili = Number(sp.get("tedarikci")) || null;
  const pq = useApiGet(
    "/api/yonetici/pazarlik/{supplier_id}",
    { path: { supplier_id: secili ?? 0 }, query },
    { enabled: secili !== null },
  );
  const p = pq.data !== undefined ? parsePazarlik(pq.data) : null;
  const { open } = useDrawerStack();
  // Tur 60-A2: kart Excel'i — her kart ayrı sayfa (/api/export/yonetici/pazarlik/{supplier_id}.xlsx; ekran + Excel izni sunucuda).
  // Seçili tedarikçi yüklenmeden adres yok (PDF gibi kilitli); rol Excel'i kapalıysa o neden öncelikli.
  const da = useDisaAktar({
    secimSayisi: 0,
    secimUrl: null,
    listeUrl: p ? buildUrl("/api/export/yonetici/pazarlik/{supplier_id}.xlsx", { supplier_id: p.id }, apiQuery) : null,
  });
  const excelEylemi = useExcelEylemi(da, { sayi: "Her kart ayrı sayfa", testId: "pazarlik-excel" });
  const excel =
    p || excelEylemi.kilit === ACTIONS.excel.kapaliNeden
      ? excelEylemi
      : { ...excelEylemi, kilit: "Önce tedarikçi seçin" };
  useEffect(() => {
    if (p) sonBakilanaEkle(p.id);
  }, [p?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const sec = (id: number) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev);
      n.set("tedarikci", String(id));
      return n;
    });

  let govde: ReactNode;
  if (secili === null)
    govde = (
      <NoticeCard kind="veri-yok" title="Tedarikçi seçin">
        Son bakılanlar ve harcamaya göre ilk tedarikçiler seçicide.
      </NoticeCard>
    );
  else if (pq.isPending)
    govde = <Skeleton layout="kart" adet={1} label="Pazarlık kartı yükleniyor" />;
  else if (pq.isError)
    govde = (
      <NoticeCard kind="hata" title="Pazarlık kartı alınamadı">
        {errorText(pq.error)}
      </NoticeCard>
    );
  else if (!p)
    govde = (
      <NoticeCard kind="veri-yok" title="Pazarlık kartı yanıtı okunamadı" />
    );
  else {
    const t = p.endeks?.tedarikci;
    const g = p.endeks?.grup;
    // DOGRULAMA-60A2 B1: hesaplanamamış ("yetersiz") endeksin ilk ayı 100'dür — "değişim yok" diye GÖSTERİLMEZ
    const endeksSon = t && t.durum === "hesaplandi" ? sonDeger(t.degerler) : null;
    const grupSon = g && g.durum === "hesaplandi" ? sonDeger(g.degerler) : null;
    const cz = cuzdanEnBuyuk(p.cuzdan);
    const e = p.ekler;
    const kd = e?.kardes ?? [];
    const kdToplam = kd.length;
    const ucuzUrun = e?.dahaUcuzUrun ?? dahaUcuzlar(e).length;
    const ad = p.ad ?? `#${p.id}`;
    const cumle: string[] = [];
    if (t?.durum === "hesaplandi" && t.degisimPct !== null)
      cumle.push(
        `${ad} fiyatları ${fmtInt(t.hesaplananAy) ?? "—"} ayda ${fmtPct(Math.abs(t.degisimPct))} ${t.degisimPct >= 0 ? "arttı" : "düştü"}${g?.durum === "hesaplandi" && g.degisimPct !== null ? `, aynı ürünlerde diğer tedarikçilerde ${fmtPct(g.degisimPct, { signed: true })}` : ""}`,
      );
    if (ucuzUrun > 0)
      cumle.push(`${fmtInt(ucuzUrun)} ürünü kardeş firmalar daha ucuza alıyor`);
    const serit: StripItem[] = [
      {
        key: "harcama",
        label: "Harcama",
        value: tutarMetni(p.hacimToplam),
        unit: "TL",
      },
      {
        key: "cuzdan",
        label: "Cüzdan payı",
        value: cz ? fmtPct(cz.pay) : null,
        sub: cz?.grup ?? undefined,
      },
      {
        key: "endeks",
        label: "Fiyat endeksi",
        value: endeksSon === null ? null : fmtOne(endeksSon),
        sub:
          t && t.durum !== "hesaplandi"
            ? endeksDurumu(t.durum)
            : grupSon === null
              ? undefined
              : `diğerleri ${fmtOne(grupSon)}`,
      },
      {
        key: "otif",
        label: "OTIF",
        value: p.otif === null ? null : fmtPct(p.otif),
      },
      {
        key: "teslim",
        label: "Teslim süresi",
        value: e?.teslimGun == null ? null : fmtOne(e.teslimGun),
        unit: "gün",
      },
      {
        key: "gecikmis",
        label: "Açık gecikmiş",
        value: e?.gecikmis == null ? null : fmtInt(e.gecikmis),
        unit: "sipariş",
      },
      {
        key: "son",
        label: "Son sipariş",
        value: e?.sonSiparis ? (fmtDate(e.sonSiparis.tarih) ?? "—") : null,
        sub:
          [
            e?.sonSiparis?.orderNo,
            e?.segment ? (SEGMENT_ADI[e.segment] ?? e.segment) : null,
          ]
            .filter(Boolean)
            .join(" · ") || undefined,
      },
      // Vade YALNIZ veri varsa (Tur 37-L): sütun boşsa şeritte hiç yer almaz
      ...(e?.vade
        ? [
            {
              key: "vade",
              label: "Vade",
              value: e.vade.enSik,
              sub: `${fmtInt(e.vade.siparis) ?? "—"} / ${fmtInt(e.vade.toplam) ?? "—"} sipariş`,
            },
          ]
        : []),
    ] as StripItem[];
    const seriler: LineSeries[] = [];
    if (t?.durum === "hesaplandi")
      seriler.push({ key: "t", label: ad, tone: 0, values: t.degerler });
    if (g?.durum === "hesaplandi")
      seriler.push({
        key: "g",
        label: "Diğerleri",
        tone: 1,
        values: g.degerler,
      });
    govde = (
      <div className="dui-stack" data-testid="pazarlik-icerik">
        <p className="dui-sentence">
          {cumle.length ? (
            `${cumle.join("; ")}.`
          ) : (
            <NoData>veri yok — karar cümlesi kurulamadı</NoData>
          )}
        </p>
        <p className="dui-card__sub">
          <EntityLink onOpen={() => open({ kind: "tedarikci", id: p.id })}>
            {ad}
          </EntityLink>{" "}
          {/* Tur 63-C: kapsam metni (i) ipucunda */}
          <Bilgi label="Kapsam: açıklama" title="Kapsam">
            {kapsam}
          </Bilgi>
        </p>
        <MetricStrip items={serit} label="Pazarlık özeti" />
        {/* Tur 63-G2: değişken boylu kartlar döşemeye akar (yan yana boy farkı yok, boşluk sonraki kartla dolar) */}
        <div className="dui-doseme dui-doseme--2">
          <Card title="Fiyat endeksi" sub="ilk ay = 100" gap="tight">
            {seriler.length && p.endeks ? (
              <LineChart
                labels={p.endeks.etiketler}
                series={seriler}
                baseline={100}
                formatValue={(v) => fmtOne(v) ?? ""}
                label="Tedarikçi ve diğerleri fiyat endeksi"
                height={180}
              />
            ) : (
              <NoData />
            )}
          </Card>
          <Card title="Hacim" sub="24 ay · TL" gap="tight">
            {p.hacimAylik.length ? (
              <BarTrend
                bars={p.hacimAylik.map((m) => ({
                  key: m.ay,
                  label: fmtAyKisa(m.ay),
                  value: m.deger,
                  title: `${fmtAyKisa(m.ay)} · ${tutarMetni(m.deger) ?? "veri yok"} TL`,
                }))}
                formatValue={(v) => tutarMetni(v) ?? ""}
                label="Aylık harcama"
                height={160}
              />
            ) : (
              <NoData />
            )}
            {p.hacimTesis.length > 0 && (
              <div className="dui-cellstack" data-testid="pazarlik-hacim-tesis">
                {[
                  { ad: "Toplam", tesisKirilimi: p.hacimTesis },
                  ...p.hacimFirma,
                ].map((f, i) => (
                  <span key={i} className="dui-cellstack__row">
                    <span className="dui-truncate">{f.ad ?? "—"}</span>
                    <TesisKirilimHucresi
                      satirlar={f.tesisKirilimi}
                      deger={(k) =>
                        `${tutarMetni(num(k.total_spend)) ?? "veri yok"} TL · ${fmtInt(num(k.order_count)) ?? "—"} sipariş`
                      }
                    />
                  </span>
                ))}
              </div>
            )}
          </Card>
          <Card title="Teslim" gap="tight">
            <HBar
              label="OTIF"
              value={p.otif}
              max={100}
              valueText={p.otif === null ? "veri yok" : (fmtPct(p.otif) ?? "")}
            />
            <Metric
              label="Teslim süresi (gün)"
              value={e?.teslimGun == null ? null : fmtOne(e.teslimGun)}
            />
            <Metric
              label="Açık gecikmiş sipariş"
              value={e?.gecikmis == null ? null : fmtInt(e.gecikmis)}
            />
          </Card>
          <ZenginlikBlok title="Cüzdan payı" b={p.cuzdan}>
            {(b) => (
              <div className="dui-stack">
                {arr(b.satirlar).map((r, i) => {
                  const x = obj(r) ?? {};
                  return (
                    <HBar
                      key={str(x.grup) ?? i}
                      label={str(x.grup) ?? "—"}
                      value={num(x.pay_pct)}
                      max={100}
                      valueText={fmtPct(num(x.pay_pct)) ?? "—"}
                      note={`${tutarMetni(num(x.harcama_try)) ?? "—"} TL`}
                    />
                  );
                })}
              </div>
            )}
          </ZenginlikBlok>
        </div>
        <Card
          title="Kardeş firma fiyatları"
          sub={`${fmtInt(Math.min(kd.length, 10))} / ${fmtInt(kdToplam)} ürün`}
          gap="tight"
        >
          {kd.length === 0 ? (
            <NoData>
              {e?.kardesNeden ? `veri yok — ${e.kardesNeden}` : "veri yok"}
            </NoData>
          ) : (
            <FiltreliDataTable
              fit
              tablo="pazarlik-kardes"
              label="Kardeş firma fiyatları"
              refTarih={veriTarihi(pq.data)}
              rows={kd}
              sayfaBoyu={10}
              rowKey={(r) =>
                `${r.productId ?? r.productName}-${r.currency ?? ""}-${r.firma ?? ""}`
              }
              columns={[
                {
                  key: "urun",
                  header: "Ürün",
                  text: (r) => r.productName ?? "",
                  cell: (r) =>
                    r.productId !== null ? (
                      <EntityLink
                        onOpen={() => open({ kind: "urun", id: r.productId! })}
                      >
                        {r.productName ?? "—"}
                      </EntityLink>
                    ) : (
                      (r.productName ?? "—")
                    ),
                },
                {
                  key: "firma",
                  header: "Firma",
                  cell: (r) => r.firma ?? "—",
                  text: (r) => r.firma ?? "",
                },
                ...(tesisKirilimiVar(kd, (r) => r.tesisKirilimi)
                  ? [
                      tesisKirilimKolonu<KardesBirim, KardesTesisKovasi>(
                        (r) => r.tesisKirilimi,
                        (k) =>
                          `${birimFiyat(k.sonFiyat, k.currency) ?? "—"} · ${fmtDate(k.sonTarih) ?? "—"} · ${fmtInt(k.alim) ?? "—"} alım`,
                      ),
                    ]
                  : []),
                {
                  key: "son",
                  header: "Son birim fiyat",
                  align: "end",
                  cell: (r) => birimFiyat(r.sonFiyat, r.currency) ?? "—",
                  sortValue: (r) => r.sonFiyat,
                },
                {
                  key: "kardes",
                  header: "Kardeş en düşük",
                  info: "Kardeş firmada en düşük fiyat",
                  text: (r) =>
                    [r.kardesFirma, r.kardesTedarikci].filter(Boolean).join(" · "),
                  cell: (r) => (
                    <>
                      {r.kardesFirma ?? "—"}
                      {" · "}
                      {r.kardesTedarikciId !== null ? (
                        <EntityLink
                          onOpen={() =>
                            open({ kind: "tedarikci", id: r.kardesTedarikciId! })
                          }
                        >
                          {r.kardesTedarikci ?? `#${r.kardesTedarikciId}`}
                        </EntityLink>
                      ) : (
                        "—"
                      )}
                    </>
                  ),
                },
                {
                  key: "kardesFiyat",
                  header: "Birim fiyat",
                  align: "end",
                  cell: (r) => birimFiyat(r.kardesFiyat, r.currency) ?? "—",
                  sortValue: (r) => r.kardesFiyat,
                },
                {
                  key: "fark",
                  header: "Fark",
                  align: "end",
                  cell: (r) => fmtPct(r.farkPct, { signed: true }) ?? "—",
                  sortValue: (r) => r.farkPct,
                },
              ]}
            />
          )}
          {e?.kardesKural && (
            <span className="dui-card__sub">{e.kardesKural}</span>
          )}
        </Card>
      </div>
    );
  }

  return (
    <PageFrame
      density="belge"
      className="page dui-yg"
      testId="pazarlik-karti"
      baslik="Pazarlık hazırlık kartı"
      yol={
        <Link className="dui-link" to={{ pathname: "/yonetici", search: keep }}>
          Yönetici Göstergeleri
        </Link>
      }
      eylemler={
        <span className="dui-noprint">
          <ActionBar
            eylemler={{
              excel,
              pdf: {
                onClick: () => window.print(),
                kilit: p ? null : "Önce tedarikçi seçin",
                ipucu: "Baskı penceresinde “PDF olarak kaydet”",
              },
            }}
            label="Pazarlık hazırlık kartı eylemleri"
          />
        </span>
      }
      suzgec={<span className="dui-noprint"><TedarikciSecici s={s} value={secili} onChange={sec} /></span>}
    >
      {govde}
    </PageFrame>
  );
}
