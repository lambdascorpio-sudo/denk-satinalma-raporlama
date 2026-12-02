/**
 * Tur 37-J (Mesaj 26 karar 10) — Kategori yöneticisi paneli. Kaynak: `GET /api/yonetici/kategori/{category_id}` (ağaç:
 * seçilen + alt kategoriler). Harcama, tedarikçi payı (HHI (i)'de), fiyat eğilimi (sepet endeksi), tasarruf (sağlanan +
 * kaçan — Tur 37-L, tasarruf bulucunun aynı hesabı), tedarikçi tablosu (tek kaynak ürün + OTIF — Tur 37-L), 24 ay aylık
 * harcama (Tur 37-L). Seçim adrese (`?kategori=`). Tek sayfa, Yazdır / PDF.
 * Uçta olmayan alanlar "veri yok": tedarikçi başına fiyat değişimi, önceki yıla fark.
 */
import { useEffect, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { useApiGet } from "../../api/query";
import { buildUrl } from "../../api/client";
import { useDisaAktar } from "../../components/indirme";
import { useExcelEylemi } from "../../components/IndirmeBildirimi";
import { FiltreliDataTable, veriTarihi } from "../satinalma/tabloFiltreBag";
import { errorText } from "../../components/ErrorBox";
import { useDrawerStack } from "../../drawer/drawerState";
import { useFilters, filterSearch } from "../../shell/filters";
import {
  BarTrend,
  Bilgi,
  BilgiNotu,
  ActionBar,
  ACTIONS,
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
  fmtInt,
  fmtOne,
  fmtPct,
  type SearchOption,
  type StripItem,
} from "../../ui";
import { arr, num, obj, str, type Obj } from "../yonetim/istek";
import { KuralBilgisi, tutarMetni, useKapsamMetni } from "./YoneticiPage";
import { endeksDurumu } from "./PazarlikKarti";
import { parseSecenekler, type Secenekler } from "./veri";

interface TedarikciPayi {
  id: number;
  ad: string | null;
  tutar: number | null;
  pay: number | null;
  tekKaynak: number | null;
  otif: number | null;
  otifKalem: number | null;
}
export interface Kategori {
  durum: string;
  neden: string | null;
  id: number;
  ad: string | null;
  altSayisi: number | null;
  harcama: number | null;
  kalem: number | null;
  kurYok: number | null;
  tedarikciSayisi: number | null;
  tedarikciler: TedarikciPayi[];
  hhi: number | null;
  hhiEsik: number | null;
  hhiYogun: boolean | null;
  egilim: {
    etiketler: string[];
    endeks: (number | null)[] | null;
    durum: string | null;
    kural: string | null;
  };
  tasarruf: {
    durum: string | null;
    tutar: number | null;
    neden: string | null;
    kural: string | null;
  };
  kacan: {
    durum: string | null;
    tutar: number | null;
    neden: string | null;
    kalem: number | null;
    urun: number | null;
    kural: string | null;
  };
  aylik24: { ay: string; tutar: number | null }[];
  aylik24Kural: string | null;
  basis: { kural: string | null; raw: Obj };
}

export function parseKategori(raw: unknown): Kategori | null {
  const o = obj(raw);
  const k = obj(o?.kategori);
  const id = num(k?.id);
  if (!o || !k || id === null) return null;
  const h = obj(o.harcama) ?? {};
  const t = obj(o.tedarikci) ?? {};
  const hhi = obj(o.hhi) ?? {};
  const eg = obj(o.fiyat_egilimi) ?? {};
  const en = eg.endeks;
  // sepet endeksi: liste ya da {degerler: [...]} — ikisi de okunur; başka biçim → null (çizilmez).
  // DOGRULAMA-60A2 B1: durum "hesaplandi" değilse (yetersiz / veri yok) seri YOK — ilk ayın 100'ü gösterilmez.
  const endeksDurum = str(obj(en)?.durum);
  const endeks = Array.isArray(en)
    ? en.map(num)
    : Array.isArray(obj(en)?.degerler) &&
        (endeksDurum === null || endeksDurum === "hesaplandi")
      ? (obj(en)!.degerler as unknown[]).map(num)
      : null;
  const ts = obj(o.tasarruf);
  const b = obj(o.basis) ?? {};
  return {
    durum: str(o.status) ?? "veri_yok",
    neden: str(o.reason),
    id,
    ad: str(k.ad),
    altSayisi: num(k.alt_kategori_sayisi),
    harcama: num(h.tutar_try),
    kalem: num(h.kalem),
    kurYok: num(h.kur_yok_kalem),
    tedarikciSayisi: num(t.sayi),
    tedarikciler: arr(t.liste).flatMap((r) => {
      const x = obj(r);
      const sid = num(x?.supplier_id);
      return x && sid !== null
        ? [
            {
              id: sid,
              ad: str(x.supplier_name),
              tutar: num(x.tutar_try),
              pay: num(x.pay_pct),
              tekKaynak: num(x.tek_kaynak_urun),
              otif: num(x.otif_pct),
              otifKalem: num(x.otif_kalem),
            },
          ]
        : [];
    }),
    hhi: num(hhi.deger),
    hhiEsik: num(hhi.esik),
    hhiYogun: typeof hhi.yogun === "boolean" ? hhi.yogun : null,
    egilim: {
      etiketler: arr(eg.etiketler).map((x) => str(x) ?? ""),
      endeks,
      durum: endeksDurum,
      kural: str(eg.kural),
    },
    tasarruf: {
      durum: str(ts?.durum),
      tutar: num(obj(ts?.try)?.tutar),
      neden: str(ts?.neden),
      kural: str(ts?.kural),
    },
    kacan: {
      durum: str(obj(o.kacan_tasarruf)?.durum),
      tutar: num(obj(o.kacan_tasarruf)?.tutar_try),
      neden: str(obj(o.kacan_tasarruf)?.neden),
      kalem: num(obj(o.kacan_tasarruf)?.kalem),
      urun: num(obj(o.kacan_tasarruf)?.urun),
      kural: str(obj(o.kacan_tasarruf)?.kural),
    },
    aylik24: arr(obj(o.aylik_24)?.aylar).flatMap((a) => {
      const x = obj(a);
      return x && str(x.ay) ? [{ ay: str(x.ay)!, tutar: num(x.tutar_try) }] : [];
    }),
    aylik24Kural: str(obj(o.aylik_24)?.kural),
    basis: { kural: str(b.kural) ?? str(b.text), raw: b },
  };
}

const SON_KATEGORI = "denk-yonetici-son-kategori";
function sonKategori(): number | null {
  try {
    const v = Number(localStorage.getItem(SON_KATEGORI));
    return Number.isInteger(v) && v > 0 ? v : null;
  } catch {
    return null;
  }
}
function sonKategoriYaz(id: number) {
  try {
    localStorage.setItem(SON_KATEGORI, String(id));
  } catch {
    /* depolama kapalı */
  }
}

/** Kategori seçici: ağaç sırası (üst › alt adıyla) + arama. */
function KategoriSecici({
  s,
  value,
  onChange,
}: {
  s: Secenekler | null;
  value: number | null;
  onChange: (id: number) => void;
}) {
  const ad = new Map((s?.kategoriler ?? []).map((k) => [k.id, k]));
  const yol = (id: number): string => {
    const parca: string[] = [];
    let k = ad.get(id);
    for (let i = 0; k && i < 8; i++) {
      parca.unshift(k.ad ?? `#${k.id}`);
      k = k.ustId !== null ? ad.get(k.ustId) : undefined;
    }
    return parca.join(" › ");
  };
  const options: SearchOption[] = (s?.kategoriler ?? []).map((k) => ({
    value: String(k.id),
    label: yol(k.id),
    group: k.ustId === null ? "Ana kategoriler" : "Alt kategoriler",
  }));
  options.sort((a, b) =>
    a.group === b.group
      ? a.label.localeCompare(b.label, "tr")
      : a.group === "Ana kategoriler"
        ? -1
        : 1,
  );
  return (
    <SearchSelect
      label="Kategori seç"
      value={value === null ? "" : String(value)}
      options={options}
      placeholder="kategori seçin"
      searchLabel="Kategori ara"
      disabled={!s}
      onChange={(v) => onChange(Number(v))}
      testId="kategori-secici"
    />
  );
}

function hhiBilgi(k: Kategori | null) {
  return (
    <KuralBilgisi
      basis={k?.basis ?? null}
      esik={`yoğunlaşma (HHI) eşiği ${fmtInt(k?.hhiEsik) ?? "—"} — Ayarlar › Eşikler`}
      kayit={`${fmtInt(k?.kalem) ?? "—"} kalem · ${fmtInt(num(k?.basis.raw.urun)) ?? "—"} ürün · kuru eksik ${fmtInt(k?.kurYok) ?? "—"} kalem`}
    />
  );
}

/** Genel bakıştaki 5. kart (alt sıra): son bakılan kategori, yoksa ilk ana kategori. */
export function KategoriOzet({
  query,
  acLink,
}: {
  query: Record<string, unknown>;
  acLink: (id: number) => ReactNode;
}) {
  const sq = useApiGet("/api/yonetici/secenekler", { query });
  const s = sq.data !== undefined ? parseSecenekler(sq.data) : null;
  const { open } = useDrawerStack();
  const son = sonKategori();
  const id =
    (son !== null && s?.kategoriler.some((k) => k.id === son) ? son : null) ??
    s?.kategoriler.find((k) => k.ustId === null)?.id ??
    null;
  const kq = useApiGet(
    "/api/yonetici/kategori/{category_id}",
    { path: { category_id: id ?? 0 }, query },
    { enabled: id !== null },
  );
  const k = kq.data !== undefined ? parseKategori(kq.data) : null;
  let govde: ReactNode;
  if (sq.isPending || (id !== null && kq.isPending))
    govde = <Skeleton layout="kart" adet={1} label="Kategori paneli yükleniyor" />;
  else if (sq.isError || kq.isError)
    govde = (
      <NoticeCard kind="hata" title="Kategori paneli alınamadı">
        {errorText(sq.error ?? kq.error)}
      </NoticeCard>
    );
  else if (id === null || !k)
    govde = (
      <NoData>
        veri yok — kategori sözlüğü yüklenmemiş (Ürün kategorisi sütunu)
      </NoData>
    );
  else {
    const ilk3 = k.tedarikciler.slice(0, 3);
    const ilk3Pay =
      ilk3.every((t) => t.pay !== null) && ilk3.length
        ? ilk3.reduce((a, t) => a + (t.pay ?? 0), 0)
        : null;
    govde = (
      <div className="dui-stack">
        <span className="dui-yg-satir__bas">
          <span className="dui-card__sub">Kategori</span>
          <span>{k.ad ?? `#${k.id}`}</span>
        </span>
        {k.durum !== "hesaplandi" ? (
          <NoData>{k.neden ? `veri yok — ${k.neden}` : "veri yok"}</NoData>
        ) : (
          <>
            <div className="dui-yg-sayi-satir">
              <span className="dui-yg-sayi-blok">
                <span className="dui-num dui-yg-sayi">
                  {tutarMetni(k.harcama) ?? <NoData />}
                </span>{" "}
                <span className="dui-card__sub">TL</span>
                <span className="dui-card__sub dui-yg-alt">{`${fmtInt(k.tedarikciSayisi) ?? "—"} tedarikçi`}</span>
              </span>
            </div>
            <div
              className="dui-yg-kirilim"
              role="group"
              aria-label="Kategori özeti"
            >
              <Metric
                label="İlk 3"
                value={ilk3Pay === null ? null : fmtPct(ilk3Pay)}
              />
              <Metric
                label="Yoğunlaşma"
                value={k.hhi === null ? null : fmtOne(k.hhi)}
              />
              <Metric label="Tasarruf" value={tutarMetni(k.tasarruf.tutar)} />
            </div>
            <ul className="dui-yg-liste__satirlar">
              {ilk3.map((t) => (
                <li key={t.id} className="dui-yg-satir">
                  <div className="dui-yg-satir__ust">
                    <span className="dui-yg-satir__bas">
                      <EntityLink
                        onOpen={() => open({ kind: "tedarikci", id: t.id })}
                      >
                        {t.ad ?? `#${t.id}`}
                      </EntityLink>
                    </span>
                    <span className="dui-yg-satir__sag dui-num">{`${t.tutar === null ? "—" : `${tutarMetni(t.tutar)} TL`} · ${fmtPct(t.pay) ?? "—"}`}</span>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
        <span className="dui-yg-liste__alt">
          <span className="dui-num dui-card__sub">{`${fmtInt(Math.min(3, k.tedarikciler.length))} / ${fmtInt(k.tedarikciSayisi ?? k.tedarikciler.length)}`}</span>
          {acLink(k.id)}
        </span>
      </div>
    );
  }
  return (
    <Card
      title="Kategori yöneticisi paneli"
      sub="5"
      gap="tight"
      info={hhiBilgi(k)}
    >
      {govde}
    </Card>
  );
}

/** /yonetici/kategori?kategori=ID */
export function KategoriPaneliPage() {
  const { apiQuery } = useFilters();
  const query = apiQuery as Record<string, unknown>;
  const [sp, setSp] = useSearchParams();
  const keep = filterSearch(sp);
  const kapsam = useKapsamMetni();
  const sq = useApiGet("/api/yonetici/secenekler", { query });
  const s = sq.data !== undefined ? parseSecenekler(sq.data) : null;
  const secili = Number(sp.get("kategori")) || null;
  const kq = useApiGet(
    "/api/yonetici/kategori/{category_id}",
    { path: { category_id: secili ?? 0 }, query },
    { enabled: secili !== null },
  );
  const k = kq.data !== undefined ? parseKategori(kq.data) : null;
  const { open } = useDrawerStack();
  // Tur 60-A2: kart Excel'i — her kart ayrı sayfa (/api/export/yonetici/kategori/{category_id}.xlsx; ekran + Excel izni sunucuda).
  // Seçili kategori yüklenmeden adres yok (PDF gibi kilitli); rol Excel'i kapalıysa o neden öncelikli.
  const da = useDisaAktar({
    secimSayisi: 0,
    secimUrl: null,
    listeUrl: k ? buildUrl("/api/export/yonetici/kategori/{category_id}.xlsx", { category_id: k.id }, apiQuery) : null,
  });
  const excelEylemi = useExcelEylemi(da, { sayi: "Her kart ayrı sayfa", testId: "kategori-excel" });
  const excel =
    k || excelEylemi.kilit === ACTIONS.excel.kapaliNeden
      ? excelEylemi
      : { ...excelEylemi, kilit: "Önce kategori seçin" };
  useEffect(() => {
    if (k) sonKategoriYaz(k.id);
  }, [k?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const sec = (id: number) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev);
      n.set("kategori", String(id));
      return n;
    });

  let govde: ReactNode;
  if (secili === null)
    govde = <NoticeCard kind="veri-yok" title="Kategori seçin" />;
  else if (kq.isPending)
    govde = <Skeleton layout="kart" adet={1} label="Kategori paneli yükleniyor" />;
  else if (kq.isError)
    govde = (
      <NoticeCard kind="hata" title="Kategori paneli alınamadı">
        {errorText(kq.error)}
      </NoticeCard>
    );
  else if (!k)
    govde = (
      <NoticeCard kind="veri-yok" title="Kategori paneli yanıtı okunamadı" />
    );
  else {
    const ilk3 = k.tedarikciler.slice(0, 3);
    const ilk3Pay =
      ilk3.length && ilk3.every((t) => t.pay !== null)
        ? ilk3.reduce((a, t) => a + (t.pay ?? 0), 0)
        : null;
    const endeksSon = k.egilim.endeks
      ? ([...k.egilim.endeks].reverse().find((x) => x !== null) ?? null)
      : null;
    const serit: StripItem[] = [
      {
        key: "harcama",
        label: "Harcama",
        value: tutarMetni(k.harcama),
        unit: "TL",
      },
      { key: "ted", label: "Tedarikçi", value: fmtInt(k.tedarikciSayisi) },
      {
        key: "ilk3",
        label: "İlk 3",
        value: ilk3Pay === null ? null : fmtPct(ilk3Pay),
      },
      {
        key: "hhi",
        label: "Yoğunlaşma",
        value: k.hhi === null ? null : fmtOne(k.hhi),
        sub:
          k.hhiYogun === null
            ? undefined
            : k.hhiYogun
              ? "eşik üstü"
              : "eşik altı",
        info: `HHI = Σ (tedarikçi payı %)² · 0–10.000 · eşik ${fmtInt(k.hhiEsik) ?? "—"} (Ayarlar › Eşikler)`,
      },
      {
        key: "endeks",
        label: "Fiyat endeksi",
        value: endeksSon === null ? null : fmtOne(endeksSon),
        sub:
          k.egilim.durum && k.egilim.durum !== "hesaplandi"
            ? endeksDurumu(k.egilim.durum)
            : "ilk ay = 100",
      },
      {
        key: "tasarruf",
        label: "Tasarruf",
        value: tutarMetni(k.tasarruf.tutar),
        unit: "TL",
      },
    ];
    govde = (
      <div className="dui-stack" data-testid="kategori-icerik">
        <p className="dui-sentence">
          {k.durum !== "hesaplandi" ? (
            <NoData>{k.neden ? `veri yok — ${k.neden}` : "veri yok"}</NoData>
          ) : (
            `${k.ad ?? "Kategori"}: ${tutarMetni(k.harcama) ?? "veri yok"} TL harcama${ilk3Pay !== null ? `; ilk 3 tedarikçi harcamanın ${fmtPct(ilk3Pay)}’i` : ""}.`
          )}
        </p>
        {/* Tur 63-C: kapsam satırı (i) ipucunda — görünen yalnız kısa etiket */}
        <BilgiNotu label="Kapsam">
          {kapsam} · {fmtInt(k.altSayisi) ?? "—"} alt kategori dahil
        </BilgiNotu>
        <MetricStrip items={serit} label="Kategori özeti" />
        <div className="dui-grid-2">
          <Card
            title="Tedarikçi payı"
            sub={ilk3Pay === null ? undefined : `ilk 3 · ${fmtPct(ilk3Pay)}`}
            gap="tight"
            info={
              <Bilgi label="Yoğunlaşma: açıklama" title="Yoğunlaşma (HHI)">
                {`HHI ${k.hhi === null ? "veri yok" : fmtOne(k.hhi)} · eşik ${fmtInt(k.hhiEsik) ?? "—"} (Ayarlar › Eşikler)`}
              </Bilgi>
            }
          >
            {k.tedarikciler.length === 0 ? (
              <NoData />
            ) : (
              k.tedarikciler
                .slice(0, 6)
                .map((t) => (
                  <HBar
                    key={t.id}
                    label={t.ad ?? `#${t.id}`}
                    value={t.pay}
                    max={100}
                    valueText={`${t.tutar === null ? "—" : `${tutarMetni(t.tutar)} TL`} · ${fmtPct(t.pay) ?? "—"}`}
                  />
                ))
            )}
          </Card>
          <Card
            title="Fiyat endeksi"
            sub="ilk ay = 100"
            gap="tight"
            info={k.egilim.kural ?? undefined}
          >
            {k.egilim.endeks &&
            k.egilim.endeks.filter((x) => x !== null).length >= 2 ? (
              <LineChart
                labels={k.egilim.etiketler}
                series={[
                  {
                    key: "k",
                    label: k.ad ?? "Kategori",
                    tone: 0,
                    values: k.egilim.endeks,
                  },
                ]}
                baseline={100}
                formatValue={(v) => fmtOne(v) ?? ""}
                label="Kategori fiyat endeksi"
                height={180}
              />
            ) : (
              <NoData />
            )}
          </Card>
          <Card
            title="Tasarruf"
            sub="teklif grupları"
            gap="tight"
            info={k.tasarruf.kural ?? undefined}
          >
            <div className="dui-yg-kirilim" role="group" aria-label="Tasarruf">
              <Metric
                label="Teklifle sağlanan"
                value={tutarMetni(k.tasarruf.tutar)}
              />
              <Metric
                label="Kaçan · en düşük seçilmedi"
                value={
                  k.kacan.durum === "hesaplandi"
                    ? tutarMetni(k.kacan.tutar)
                    : null
                }
                sub={
                  k.kacan.durum === "hesaplandi"
                    ? `${fmtInt(k.kacan.kalem) ?? "—"} kalem · ${fmtInt(k.kacan.urun) ?? "—"} ürün`
                    : (k.kacan.neden ?? undefined)
                }
              />
            </div>
            {k.tasarruf.neden && (
              <span className="dui-card__sub">{k.tasarruf.neden}</span>
            )}
            {k.kacan.kural && (
              <span className="dui-card__sub">{`Kaçan: ${k.kacan.kural}`}</span>
            )}
          </Card>
          <Card
            title="Aylık harcama"
            sub="24 ay · TL"
            gap="tight"
            info={k.aylik24Kural ?? undefined}
          >
            {k.aylik24.some((m) => m.tutar !== null) ? (
              <BarTrend
                bars={k.aylik24.map((m) => ({
                  key: m.ay,
                  label: fmtAyKisa(m.ay),
                  value: m.tutar,
                  title: `${fmtAyKisa(m.ay)} · ${tutarMetni(m.tutar) ?? "veri yok"} TL`,
                }))}
                formatValue={(v) => tutarMetni(v) ?? ""}
                label="Kategorinin aylık harcaması"
                height={160}
              />
            ) : (
              <NoData />
            )}
          </Card>
        </div>
        <Card
          title="Tedarikçiler"
          sub={`${fmtInt(k.tedarikciler.length)} / ${fmtInt(k.tedarikciSayisi ?? k.tedarikciler.length)}`}
          gap="tight"
        >
          {k.tedarikciler.length === 0 ? (
            <NoData />
          ) : (
            <FiltreliDataTable
              fit
              tablo="kategori-tedarikciler"
              label="Kategorinin tedarikçileri"
              rows={k.tedarikciler}
              refTarih={veriTarihi(kq.data)}
              rowKey={(t) => String(t.id)}
              columns={[
                {
                  key: "tedarikci",
                  header: "Tedarikçi",
                  text: (t) => t.ad ?? `#${t.id}`,
                  cell: (t) => (
                    <EntityLink
                      onOpen={() => open({ kind: "tedarikci", id: t.id })}
                    >
                      {t.ad ?? `#${t.id}`}
                    </EntityLink>
                  ),
                },
                {
                  key: "tutar",
                  header: "Harcama · TL",
                  align: "end",
                  cell: (t) => tutarMetni(t.tutar) ?? "—",
                  sortValue: (t) => t.tutar,
                },
                {
                  key: "pay",
                  header: "Pay",
                  align: "end",
                  cell: (t) => fmtPct(t.pay) ?? "—",
                  sortValue: (t) => t.pay,
                },
                {
                  key: "tek",
                  header: "Tek kaynak ürün",
                  align: "end",
                  cell: (t) => fmtInt(t.tekKaynak) ?? <NoData />,
                  sortValue: (t) => t.tekKaynak,
                },
                {
                  key: "otif",
                  header: "OTIF",
                  align: "end",
                  cell: (t) => (
                    <span
                      title={`${fmtInt(t.otifKalem) ?? "—"} kalem (teslim durumu bilinen)`}
                    >
                      {t.otif === null ? <NoData /> : fmtPct(t.otif)}
                    </span>
                  ),
                  sortValue: (t) => t.otif,
                },
              ]}
            />
          )}
        </Card>
      </div>
    );
  }

  return (
    <PageFrame
      density="belge"
      className="page dui-yg"
      testId="kategori-paneli"
      baslik="Kategori yöneticisi paneli"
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
                kilit: k ? null : "Önce kategori seçin",
                ipucu: "Baskı penceresinde “PDF olarak kaydet”",
              },
            }}
            label="Kategori yöneticisi paneli eylemleri"
          />
        </span>
      }
      suzgec={<span className="dui-noprint"><KategoriSecici s={s} value={secili} onChange={sec} /></span>}
    >
      {govde}
    </PageFrame>
  );
}
