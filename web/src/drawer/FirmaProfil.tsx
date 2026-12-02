/**
 * Firma çekmecesi · Özet zenginliği (Tur 7 M8, tasarım m9-siparis-kalem-firma): kategori dağılımı, tedarikçi
 * yoğunlaşması (HHI), dönem eğilimi. Hesap SUNUCUDA (`/api/icgoru/firma/{id}/profil`, icgoru.firma_profili — kategori
 * satırları ve grup HHI'leri Tedarikçi portföyünün `_hhi`'sinden, firma HHI'si aynı formülden). Tarayıcıda toplam/pay
 * hesabı YOK. Kur yok hariç + sayılır; kategorisiz ayrı çubuk (dağıtılmaz); boş ay "veri yok"; önceki yıl yoksa fark yok.
 */
import { useApiGet } from "../api/query";
import { errorCode, errorText } from "../components/ErrorBox";
import { useFirmaVeriYokMetni } from "../pages/mobil/FirmaYetkisi";
import {
  BarTrend,
  Card,
  HBar,
  LinkButton,
  LockedPanel,
  EmptyState,
  ErrorState,
  Skeleton,
  fmtDec,
  fmtInt,
  fmtPct,
  isNum,
  type Bar,
} from "../ui";
import type { DrawerRef } from "./drawerState";
import { fmtTry } from "./Icgoru";

type OnOpen = (r: DrawerRef) => void;

export interface KategoriSatiri {
  id: number | null;
  kod: string;
  harcama: number | null;
  pay: number | null;
  hhi: number | null;
  tedarikci: number | null;
  yogun: boolean;
}

export interface FirmaProfil {
  durum: "hesaplandi" | "veri_yok";
  neden: string | null;
  harcama: {
    try: number | null;
    kalem: number;
    kurYok: number;
    tutarBos: number;
    tedarikci: number;
  } | null;
  yogunlasma: {
    hhi: number | null;
    esik: number | null;
    yogun: boolean | null;
    tedarikci: number;
    ilk3: { id: number | null; ad: string | null; pay: number | null }[];
    ilk3Pay: number | null;
    tedarikcisizKalem: number;
    kurYok: number;
    kural: string | null;
  } | null;
  kategoriler: {
    satirlar: KategoriSatiri[];
    kategorisiz: number | null;
    kategorisizPay: number | null;
    kategorisizKalem: number;
    tedarikcisiz: number | null;
    kurYok: number;
    adKilidi: { sutun: string | null; ozet: string | null } | null;
  } | null;
  egilim: {
    aylar: {
      ay: string;
      harcama: number | null;
      kalem: number;
      kurYok: number;
    }[];
    oncekiYil: boolean;
    donem: string | null;
  } | null;
}

const o = (v: unknown): Record<string, unknown> | null =>
  v && typeof v === "object" && !Array.isArray(v)
    ? (v as Record<string, unknown>)
    : null;
const a = (v: unknown): Record<string, unknown>[] =>
  Array.isArray(v)
    ? v.map(o).filter((x): x is Record<string, unknown> => x !== null)
    : [];
const s = (v: unknown): string | null =>
  typeof v === "string" && v.trim() !== "" ? v : null;
const n = (v: unknown): number | null => (isNum(v) ? v : null);
const i0 = (v: unknown): number => (isNum(v) ? v : 0);

export function parseFirmaProfil(raw: unknown): FirmaProfil | null {
  const r = o(raw);
  if (!r) return null;
  const h = o(r.harcama);
  const y = o(r.yogunlasma);
  const k = o(r.kategoriler);
  const e = o(r.egilim);
  const kilit = o(k?.ad_kilidi);
  return {
    durum: r.durum === "hesaplandi" ? "hesaplandi" : "veri_yok",
    neden: s(r.neden),
    harcama: h
      ? {
          try: n(h.try),
          kalem: i0(h.kalem),
          kurYok: i0(h.kur_yok),
          tutarBos: i0(h.tutar_bos),
          tedarikci: i0(h.tedarikci),
        }
      : null,
    yogunlasma: y
      ? {
          hhi: n(y.hhi),
          esik: n(y.esik),
          yogun: typeof y.yogun === "boolean" ? y.yogun : null,
          tedarikci: i0(y.tedarikci),
          ilk3: a(y.ilk3).map((t) => ({
            id: n(t.supplier_id),
            ad: s(t.supplier),
            pay: n(t.pay_pct),
          })),
          ilk3Pay: n(y.ilk3_pay_pct),
          tedarikcisizKalem: i0(y.tedarikcisiz_kalem),
          kurYok: i0(y.kur_yok),
          kural: s(y.kural),
        }
      : null,
    kategoriler: k
      ? {
          satirlar: a(k.satirlar).map((x) => ({
            id: n(x.grup_id),
            kod: s(x.kod) ?? "—",
            harcama: n(x.harcama_try),
            pay: n(x.pay_pct),
            hhi: n(x.hhi),
            tedarikci: n(x.tedarikci),
            yogun: x.yogun === true,
          })),
          kategorisiz: n(k.kategorisiz_try),
          kategorisizPay: n(k.kategorisiz_pay_pct),
          kategorisizKalem: i0(k.kategorisiz_kalem),
          tedarikcisiz: n(k.tedarikcisiz_try),
          kurYok: i0(k.kur_yok),
          adKilidi: kilit
            ? { sutun: s(kilit.sutun), ozet: s(kilit.ozet) }
            : null,
        }
      : null,
    egilim: e
      ? {
          aylar: a(e.aylar).map((m) => ({
            ay: s(m.ay) ?? "",
            harcama: n(m.harcama_try),
            kalem: i0(m.kalem),
            kurYok: i0(m.kur_yok),
          })),
          oncekiYil: e.onceki_yil_verisi === true,
          donem: s(e.donem),
        }
      : null,
  };
}

const AY = [
  "Oca",
  "Şub",
  "Mar",
  "Nis",
  "May",
  "Haz",
  "Tem",
  "Ağu",
  "Eyl",
  "Eki",
  "Kas",
  "Ara",
];

/** Kilitli öğe — TEK çağrı yeri (M12 kilit bileşeni gelince yalnız bu fonksiyon değişir). */
export function FirmaKilidi({
  need,
  children,
}: {
  need: string;
  children?: string;
}) {
  return (
    <LockedPanel need={need} inline>
      {children}
    </LockedPanel>
  );
}

export function FirmaProfilBolumu({
  id,
  onOpen,
}: {
  id: number;
  onOpen: OnOpen;
}) {
  const q = useApiGet("/api/icgoru/firma/{company_id}/profil", {
    path: { company_id: id },
  });
  if (q.isPending)
    return <Skeleton layout="kart" label="Firma profili yükleniyor" />;
  if (q.isError)
    return (
      <ErrorState title="Firma profili alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    );
  const p = parseFirmaProfil(q.data);
  if (!p) return <EmptyState kind="veri-yok" title="Firma profili okunamadı" />;
  if (p.durum === "veri_yok")
    return (
      <EmptyState kind="veri-yok" title="Kategori, yoğunlaşma ve eğilim hesaplanamaz">
        {p.neden}
      </EmptyState>
    );
  return (
    <>
      {p.kategoriler && <Kategoriler k={p.kategoriler} />}
      {p.yogunlasma && <Yogunlasma y={p.yogunlasma} onOpen={onOpen} />}
      {p.egilim && <Egilim e={p.egilim} />}
    </>
  );
}

function Kategoriler({ k }: { k: NonNullable<FirmaProfil["kategoriler"]> }) {
  const max = Math.max(
    0,
    ...k.satirlar.map((r) => r.harcama ?? 0),
    k.kategorisiz ?? 0,
  );
  const notlar = [
    k.kategorisizKalem
      ? `kategorisiz ${fmtInt(k.kategorisizKalem)} kalem ayrı çubukta (dağıtılmadı)`
      : null,
    k.tedarikcisiz !== null
      ? `tedarikçisi boş ${fmtTry(k.tedarikcisiz)} TL kategori çubuklarına girmedi`
      : null,
    k.kurYok ? `kur yok ${fmtInt(k.kurYok)} kalem hariç` : null,
  ].filter(Boolean);
  return (
    <Card
      title="Kategori dağılımı"
      right={<span className="dui-qualifier">TL · kur çevrimli</span>}
      gap="tight"
    >
      {k.satirlar.length === 0 && k.kategorisiz === null ? (
        <EmptyState kind="veri-yok" title="Kategori dağılımı hesaplanamaz">
          Kalemlerin kategorisi ya da kur çevrimli tutarı yok.
        </EmptyState>
      ) : (
        <div className="dui-stack" data-testid="kategori-dagilimi">
          {k.satirlar.map((r) => (
            <HBar
              key={r.id ?? r.kod}
              label={r.kod}
              value={r.harcama}
              max={max}
              valueText={r.harcama === null ? null : fmtTry(r.harcama)}
              note={`${fmtPct(r.pay) ?? "—"} · HHI ${fmtInt(r.hhi) ?? "—"} · ${fmtInt(r.tedarikci) ?? "—"} tedarikçi`}
            />
          ))}
          {k.kategorisiz !== null && (
            <HBar
              label="Kategorisiz"
              value={k.kategorisiz}
              max={max}
              valueText={fmtTry(k.kategorisiz)}
              note={`${fmtPct(k.kategorisizPay) ?? "—"} · ${fmtInt(k.kategorisizKalem)} kalem`}
              tone="uyari"
            />
          )}
        </div>
      )}
      {notlar.length > 0 && (
        <p className="dui-sentence__rule">{notlar.join(" · ")}.</p>
      )}
      <FirmaKilidi need={k.adKilidi?.sutun ?? "Kategori adları"}>
        {`Kategoriler yalnız kodla gösterilir${k.adKilidi?.ozet ? ` · açar: ${k.adKilidi.ozet}` : ""}`}
      </FirmaKilidi>
    </Card>
  );
}

function Yogunlasma({
  y,
  onOpen,
}: {
  y: NonNullable<FirmaProfil["yogunlasma"]>;
  onOpen: OnOpen;
}) {
  return (
    <Card
      title="Tedarikçi yoğunlaşması"
      right={<span className="dui-qualifier">HHI · pay² toplamı</span>}
      gap="tight"
    >
      <HBar
        label="HHI"
        value={y.hhi}
        max={10000}
        marks={y.esik !== null ? [y.esik] : undefined}
        valueText={y.hhi === null ? null : fmtInt(y.hhi)}
        tone={y.yogun ? "uyari" : "notr"}
        note={`0–10.000 · eşik ${fmtInt(y.esik) ?? "—"} (Ayarlar)${y.yogun ? " · yoğun" : y.yogun === false ? " · eşik altı" : ""} · ${fmtInt(y.tedarikci)} tedarikçi`}
      />
      {y.ilk3.length > 0 && (
        <p className="dui-sentence__rule" data-testid="ilk3">
          <span>
            İlk {fmtInt(y.ilk3.length)} tedarikçi harcamanın {fmtPct(y.ilk3Pay)}
            ’i:{" "}
            {y.ilk3.map((t, i) => (
              <span key={t.id ?? i}>
                {i > 0 && " · "}
                {t.id !== null ? (
                  <LinkButton
                    onClick={() =>
                      onOpen({ kind: "tedarikci", id: t.id as number })
                    }
                  >
                    {t.ad ?? "—"}
                  </LinkButton>
                ) : (
                  (t.ad ?? "—")
                )}{" "}
                <span className="dui-num">{fmtPct(t.pay)}</span>
              </span>
            ))}
            .
          </span>
        </p>
      )}
      <p className="dui-sentence__rule">
        {y.kural}
        {y.tedarikcisizKalem
          ? ` · tedarikçisi boş ${fmtInt(y.tedarikcisizKalem)} kalem hariç`
          : ""}
        {y.kurYok ? ` · kur yok ${fmtInt(y.kurYok)} kalem hariç` : ""}
      </p>
    </Card>
  );
}

/** Tur 36-C: Firma › Eğilim sekmesi de bunu kullanır (Ş1 metni tek yerde). */
export function Egilim({ e }: { e: NonNullable<FirmaProfil["egilim"]> }) {
  // Ş1: kural altında görünmeyen kalem/önceki yıl "yok" diye iddia edilmez → veri yetkisine bağlanır (T8C)
  const { kisitli, neden: kisitNedeni } = useFirmaVeriYokMetni();
  const max = Math.max(0, ...e.aylar.map((m) => m.harcama ?? 0));
  const mn = max >= 1e6;
  const bars: Bar[] = e.aylar.map((m) => {
    const ay = AY[Number(m.ay.slice(5, 7)) - 1] ?? m.ay;
    return {
      key: m.ay,
      label: ay,
      value: m.harcama,
      title:
        m.harcama === null
          ? `${ay} ${m.ay.slice(0, 4)}: veri yok${m.kalem ? ` (${fmtInt(m.kalem)} kalem, kur yok)` : kisitli ? ` · veri yetkinizde kalem yok (${kisitNedeni})` : " (kalem yok)"}`
          : `${ay} ${m.ay.slice(0, 4)}: ${fmtTry(m.harcama)} TL · ${fmtInt(m.kalem)} kalem${m.kurYok ? ` · kur yok ${fmtInt(m.kurYok)}` : ""}`,
    };
  });
  const kurYok = e.aylar.reduce((t, m) => t + m.kurYok, 0);
  return (
    <Card
      title="Dönem eğilimi"
      right={
        <span className="dui-qualifier">aylık · {mn ? "Mn" : "bin"} TL</span>
      }
      gap="tight"
    >
      <BarTrend
        bars={bars}
        label="Aylık harcama"
        height={120}
        formatValue={(v) => fmtDec(mn ? v / 1e6 : v / 1e3, 1) ?? ""}
        footer={
          <span data-testid="egilim-notu">
            {e.donem ?? ""}
            {kurYok ? ` · kur yok ${fmtInt(kurYok)} kalem hariç` : ""}
            {e.oncekiYil
              ? ""
              : kisitli
                ? ` · veri yetkinizde önceki yıl verisi yok (${kisitNedeni}): yıl karşılaştırması çizilmez.`
                : " · Önceki yıl verisi yok: yıl karşılaştırması çizilmez."}
          </span>
        }
      />
    </Card>
  );
}
