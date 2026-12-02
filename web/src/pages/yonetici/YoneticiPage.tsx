/**
 * Tur 37-J (Mesaj 26) — Yönetici Göstergeleri · genel bakış. GİZLİ ekran (`yonetici`): rota yalnız ekran açıkken kurulur
 * (App.tsx `GizliEkran`); kapalıyken her bilinmeyen adresle aynı "Sayfa bulunamadı" — burada yetki kararı VERİLMEZ.
 * Düzen (karar 5): karar cümlesi + kapsam + "N kişi görür" → davranış göstergeleri 1–3 üst sıra → araçlar 4–5 alt sıra.
 * Her kart: sayı · eğilim (aylık Sparkline) · arkasındaki liste ("5 / N", "Tümü"). (i) = kural + eşiğin yeri + kayıt sayısı.
 * Eksik alan "veri yok" + açan sütun; 0 yazılmaz (karar 6). Satır → yerinde ayrıntı (K7); adlar Varlık bağlantısı (karar 7).
 * Renk (karar 8): yalnız önceki yıla fark yargı taşır (Tur 37-L: kırmızı = kötüleşen fark, yeşil = iyileşen); fark yoksa
 * (yıl seçili değil / önceki yıl verisi yok) "veri yok" yazılır, renk çizilmez; kırılım nötr.
 * Kişi adları (onaylayan, alıcı) yalnız sunucu kişi kimliği verdiyse (ekip.kisi izni) Ekip kişi çekmecesini açar.
 */
import { TesisKirilimHucresi } from "../satinalma/tabloFiltreBag";
import { useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useApiGet } from "../../api/query";
import { buildUrl } from "../../api/client";
import { useDisaAktar } from "../../components/indirme";
import { useExcelEylemi } from "../../components/IndirmeBildirimi";
import { FiltreliDataTable, veriTarihi } from "../satinalma/tabloFiltreBag";
import { useCurrentUser } from "../../auth/MeContext";
import { etkinYonetici } from "../../auth/yetki";
import { errorText } from "../../components/ErrorBox";
import { useDrawerStack } from "../../drawer/drawerState";
import { useFilters, filterSearch } from "../../shell/filters";
import {
  Bilgi,
  BilgiNotu,
  Card,
  DecisionHeader,
  DeltaText,
  EntityLink,
  FactStrip,
  Icon,
  Metric,
  NoData,
  NoticeCard,
  PanoSatir,
  Skeleton,
  Sparkline,
  fmtDate,
  fmtInt,
  fmtPct,
  fmtScaled,
  type SentencePart,
  Button,
  PageFrame,
  ActionBar,
  TabloSayfaGezgini,
  useTabloSayfasi,
} from "../../ui";
import { parseProfiller } from "../ayarlar/YetkiProfilleri";
import { parseFirms } from "../ayarlar/Kullanicilar";
import { PazarlikOzet } from "./PazarlikKarti";
import { KategoriOzet } from "./KategoriPaneli";
import { PARCA_ADI } from "../satinalma/yapisal";
import { num } from "../yonetim/istek";
import {
  dakikaFarki,
  haftaNo,
  parseBirlestirme,
  parseKuralDisi,
  parseSeriOnay,
  type Basis,
  type Birlestirme,
  type Fark,
  type FirsatSatiri,
  type KisiBag,
  type KuralDisi,
  type KuralDisiTur,
  type SeriOnay,
  type SeriSatiri,
  type SiparisSatiri,
} from "./veri";

export const ONIZLEME = 5;
const ESIK_YERI = "Ayarlar › Eşikler";

/** "1,6 Mn" — ölçekli tutar; null → null (çağıran "veri yok" yazar). */
export function tutarMetni(v: number | null): string | null {
  const s = fmtScaled(v);
  return s ? `${s.value}${s.scale ? ` ${s.scale}` : ""}` : null;
}

/** Kartın kapsam metni: "Tüm firmalar · 2024". */
export function useKapsamMetni(): string {
  const { firma, yil } = useFilters();
  const fq = useApiGet("/api/analytics/companies", undefined, {
    enabled: firma !== null,
  });
  const f =
    firma !== null ? parseFirms(fq.data).find((x) => x.id === firma) : null;
  const firmaMetni =
    firma === null
      ? "Tüm firmalar"
      : f
        ? [f.code, f.name].filter(Boolean).join(" · ")
        : `Firma #${firma}`;
  return `${firmaMetni} · ${yil ?? "tüm yıllar"}`;
}

/** (i) içeriği (karar 6): tam kural + eşiğin yeri + kayıt sayısı. */
export function KuralBilgisi({
  basis,
  esik,
  kayit,
}: {
  basis: Basis | null;
  esik: ReactNode;
  kayit: ReactNode;
}) {
  return (
    <span className="dui-stack">
      <span>{basis?.kural ?? "Kural metni yanıtta yok."}</span>
      <span>
        <strong>Eşik:</strong> {esik}
      </span>
      <span>
        <strong>Kayıt:</strong> {kayit}
      </span>
    </span>
  );
}

/** Veri yok / kilitli (karar 6): "veri yok" + açan sütun + neden. Sayı ve 0 YAZILMAZ. */
function VeriYok({
  sutun,
  neden,
}: {
  sutun: string | null;
  neden: string | null;
}) {
  return (
    <div
      className="dui-stack dui-yg-veriyok"
      data-testid="yg-veri-yok"
    >
      <NoData />
      {sutun && (
        <span className="dui-card__sub">
          Açmak için yüklenecek sütun: <strong>{sutun}</strong>
        </span>
      )}
      {neden && <span className="dui-card__sub">{neden}</span>}
    </div>
  );
}

/** Önceki yıla fark (Tur 37-L): kırmızı = kötüleşen (artış), yeşil = iyileşen; fark yoksa "veri yok", renk yok. */
export function FarkSatiri({
  fark,
  metin,
}: {
  fark: Fark | null;
  metin: (v: number) => string;
}) {
  const { yil } = useFilters();
  if (!fark || fark.deger === null)
    return (
      <span className="dui-card__sub" data-testid="yg-fark">
        {yil === null
          ? "Önceki yıla fark: yıl seçilince"
          : `${yil - 1}'e fark: veri yok`}
      </span>
    );
  const d = fark.deger;
  return (
    <span data-testid="yg-fark">
      <DeltaText
        text={`${d > 0 ? "+" : d < 0 ? "−" : ""}${metin(Math.abs(d))}`}
        tone={fark.yon === "kotulesti" ? "kotu" : fark.yon === "iyilesti" ? "iyi" : "notr"}
        direction={d > 0 ? "up" : d < 0 ? "down" : "flat"}
        note={`${fark.oncekiYil}'e göre${fark.onceki !== null ? ` (${fark.oncekiYil}: ${metin(fark.onceki)})` : ""}`}
      />
    </span>
  );
}

/** Kişi adı: sunucu kişi kimliği verdiyse Ekip kişi çekmecesi bağlantısı, yoksa düz ad (bağlantı verilmez). */
export function KisiAdi({ k, bos }: { k: KisiBag | null; bos?: string }) {
  const navigate = useNavigate();
  if (!k) return <span className="dui-card__sub">{bos ?? "—"}</span>;
  if (!k.kisiId || !k.rol) return <span data-testid="yg-kisi-ad">{k.ad}</span>;
  const yol = `/ekip?rol=${encodeURIComponent(k.rol)}&kisi=${encodeURIComponent(k.kisiId)}`;
  return <EntityLink onOpen={() => void navigate(yol)}>{k.ad}</EntityLink>;
}

/** 12 ay eğilim (Tur 37-L) varsa o, yoksa dönemin aylık serisi. */
const egilimDegerleri = (v: {
  egilim12: { deger: number | null }[];
  aylik: { deger: number | null }[];
}) => (v.egilim12.length ? v.egilim12 : v.aylik).map((a) => a.deger);

/** Kartın sayısı + birimi + alt satırı + önceki yıla fark + eğilim. */
function KartSayisi({
  sayi,
  birim,
  alt,
  fark,
  egilim,
  egilimAdi,
}: {
  sayi: string;
  birim: string;
  alt: ReactNode;
  fark?: ReactNode;
  egilim: (number | null)[];
  egilimAdi: string;
}) {
  return (
    <div className="dui-yg-sayi-satir">
      <span className="dui-yg-sayi-blok">
        <span className="dui-num dui-yg-sayi" data-testid="yg-sayi">
          {sayi}
        </span>{" "}
        <span className="dui-card__sub">{birim}</span>
        <span className="dui-card__sub dui-yg-alt">{alt}</span>
        {fark}
      </span>
      <span className="dui-yg-egilim" title={egilimAdi}>
        <Sparkline values={egilim} width={96} height={28} label={egilimAdi} />
      </span>
    </div>
  );
}

/**
 * Arkasındaki liste: 5'erli SAYFA (Tur 61-A3, denetim Ş2): kart hep en çok 5 satır — "Tümü" kartı sınırsız uzatıp aynı
 * satırdaki kartlarla asimetri yapıyordu; artık ortak sayfa gezgini ("6–10 / 23 · Önceki · 2 / 5 · Sonraki"), sessiz kesme
 * yok. Sayaçta GERÇEK toplam ("5 / 23").
 */
function KartListesi<T>({
  rows,
  total,
  sekme,
  satir,
}: {
  rows: readonly T[];
  total: number | null;
  sekme: string;
  satir: (r: T) => ReactNode;
}) {
  const sy = useTabloSayfasi(rows, ONIZLEME);
  return (
    <div className="dui-yg-liste">
      <ul className="dui-yg-liste__satirlar">
        {sy.gorunen.map(satir)}
      </ul>
      <div className="dui-yg-liste__alt">
        <span className="dui-num dui-card__sub" data-testid="yg-liste-sayac">
          {`${fmtInt(sy.gorunen.length)} / ${total === null ? "—" : fmtInt(total)}`}
        </span>
        <TabloSayfaGezgini s={sy} ad={sekme} />
      </div>
    </div>
  );
}

/** Satır içi ayrıntı (K7): satırın kendisi ayrıntıyı yerinde açar; adlar Varlık bağlantısı olarak kendi çekmecesini açar. */
function AcilirSatir({
  ad,
  bas,
  sag,
  children,
}: {
  ad: string;
  bas: ReactNode;
  sag: ReactNode;
  children: ReactNode;
}) {
  const [acik, setAcik] = useState(false);
  return (
    <li className={acik ? "dui-yg-satir dui-yg-satir--acik" : "dui-yg-satir"}>
      <div className="dui-yg-satir__ust">
        <Button
          variant="ghost"
          className="dui-yg-satir__ac"
          icon={acik ? "chevron-down" : "chevron-right"}
          label={`${ad} ayrıntı`}
          aria-expanded={acik}
          onClick={() => setAcik((x) => !x)}
        />
        <span className="dui-yg-satir__bas">{bas}</span>
        <span className="dui-yg-satir__sag">{sag}</span>
      </div>
      {acik && <div className="dui-yg-satir__ayrinti">{children}</div>}
    </li>
  );
}

function SiparisAyrintisi({
  rows,
  zaman,
  notu,
  refTarih,
}: {
  rows: SiparisSatiri[];
  zaman?: boolean;
  notu?: ReactNode;
  /** Z5: göreli tarih (Son 30 gün…) yanıtın veri tarihine göre (`reference_date`); yoksa bugün */
  refTarih?: string;
}) {
  const { open } = useDrawerStack();
  return (
    <>
      <FiltreliDataTable
        fit
        tablo={zaman ? "yonetici-siparisler-zaman" : "yonetici-siparisler"}
        label="Siparişler"
        rows={rows}
        refTarih={refTarih}
        rowKey={(s) => String(s.orderId)}
        turler={{ tutar: "para", zaman: zaman ? "metin" : "tarih" }}
        degerler={{
          zaman: (s) => (zaman ? s.zaman : s.tarih),
          tutar: (s) => s.tutar,
        }}
        kurYok={{ tutar: (s) => s.tutar === null }}
        columns={[
          {
            key: "siparis",
            header: "Sipariş",
            text: (s) => s.orderNo ?? `#${s.orderId}`,
            cell: (s) => (
              <EntityLink onOpen={() => open({ kind: "siparis", id: s.orderId })}>
                {s.orderNo ?? `#${s.orderId}`}
              </EntityLink>
            ),
          },
          {
            key: "zaman",
            header: zaman ? "Zaman" : "Tarih",
            mono: true,
            cell: (s) => (zaman ? (s.zaman ?? "—") : (fmtDate(s.tarih) ?? "—")),
          },
          {
            key: "tutar",
            header: "Tutar",
            align: "end",
            cell: (s) =>
              s.tutar === null ? <NoData>kur yok</NoData> : fmtInt(s.tutar),
          },
        ]}
      />
      {/* Tur 63-C: açıklama görünür satırda değil (i) ipucunda */}
      {notu && <BilgiNotu label="Kapsam">{notu}</BilgiNotu>}
    </>
  );
}

function Durum<T>({
  q,
  parse,
  ad,
  children,
}: {
  q: { isPending: boolean; isError: boolean; error: unknown; data: unknown };
  parse: (x: unknown) => T | null;
  ad: string;
  children: (v: T) => ReactNode;
}) {
  if (q.isPending) return <Skeleton layout="kart" adet={1} label={`${ad} yükleniyor`} />;
  if (q.isError)
    return (
      <NoticeCard kind="hata" title={`${ad} alınamadı`}>
        {errorText(q.error)}
      </NoticeCard>
    );
  const v = parse(q.data);
  if (!v)
    return <NoticeCard kind="veri-yok" title={`${ad} yanıtı okunamadı`} />;
  return <>{children(v)}</>;
}

function GostergeKarti({
  no,
  title,
  testId,
  info,
  children,
}: {
  no: number;
  title: string;
  testId: string;
  info: ReactNode;
  children: ReactNode;
}) {
  return (
    <div data-testid={testId} className="dui-yg-kart">
      <Card title={title} sub={`${no}`} info={info} gap="tight">
        {children}
      </Card>
    </div>
  );
}

// ── 1. Sipariş birleştirme fırsatı ───────────────────────────────────────────────────────────────────────────────
function birlestirmeBilgi(b: Birlestirme | null) {
  const r = b?.basis.raw ?? {};
  return (
    <KuralBilgisi
      basis={b?.basis ?? null}
      esik={`pencere ${fmtInt(b?.pencereGun) ?? "—"} gün — ${ESIK_YERI} (Birleştirme penceresi)`}
      kayit={`${fmtInt(r.siparis_toplam) ?? "—"} sipariş incelendi · gruplanamayan ${fmtInt(r.gruplanamayan_siparis) ?? "—"} · iade (eksi tutar) ${fmtInt(r.eksi_tutar_siparis) ?? "—"} · kuru eksik ${fmtInt(r.kur_yok_siparis) ?? "—"}`}
    />
  );
}

function FirsatSatir({
  g,
  pencere,
  refTarih,
}: {
  g: FirsatSatiri;
  pencere: number | null;
  refTarih?: string;
}) {
  const { open } = useDrawerStack();
  const ad = g.supplierName ?? `Tedarikçi #${g.supplierId ?? "—"}`;
  const hafta = pencere === 7 ? haftaNo(g.baslangic) : null;
  return (
    <AcilirSatir
      ad={ad}
      bas={
        <>
          {g.supplierId !== null ? (
            <EntityLink
              onOpen={() => open({ kind: "tedarikci", id: g.supplierId! })}
            >
              {ad}
            </EntityLink>
          ) : (
            <span>{ad}</span>
          )}
          <span className="dui-card__sub dui-num">
            {[
              hafta !== null ? `${hafta}. hafta` : fmtDate(g.baslangic),
              g.companyName,
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
          <span className="dui-card__sub" data-testid="yg-alici">
            Alıcı:{" "}
            {g.alicilar.length === 0 ? (
              "veri yok"
            ) : (
              g.alicilar.map((a, i) => (
                <span key={`${a.ad}-${i}`}>
                  {i > 0 && ", "}
                  <KisiAdi k={a} />
                </span>
              ))
            )}
          </span>
        </>
      }
      sag={
        <>
          {/* Tur 88-F: sayım kendi etiketiyle, tutar birimiyle — yan yana iki çıplak sayı tek sayı gibi okunuyordu */}
          <span className="dui-num dui-card__sub">{`${fmtInt(g.siparis) ?? "—"} sipariş`}</span>
          <span className="dui-num" title={g.toplam === null ? undefined : `${fmtInt(g.toplam)} TL`}>
            {g.toplam === null ? <NoData>kur yok</NoData> : `${tutarMetni(g.toplam)} TL`}
          </span>
        </>
      }
    >
      <SiparisAyrintisi
        rows={g.siparisler}
        refTarih={refTarih}
        notu={`${fmtDate(g.baslangic) ?? "—"}–${fmtDate(g.bitis) ?? "—"} · ${g.companyName ?? "firma —"} · ${fmtInt(g.siparis) ?? "—"} sipariş tek siparişte birleşebilirdi`}
      />
    </AcilirSatir>
  );
}

function BirlestirmeKarti({ query }: { query: Record<string, unknown> }) {
  const q = useApiGet("/api/yonetici/birlestirme", { query });
  const b = q.data !== undefined ? parseBirlestirme(q.data) : null;
  return (
    <GostergeKarti
      no={1}
      title="Sipariş birleştirme fırsatı"
      testId="yg-kart-birlestirme"
      info={birlestirmeBilgi(b)}
    >
      <Durum q={q} parse={parseBirlestirme} ad="Birleştirme fırsatı">
        {(v) =>
          v.durum !== "hesaplandi" || v.grup === null ? (
            <VeriYok sutun={null} neden={v.neden} />
          ) : (
            <>
              <KartSayisi
                sayi={fmtInt(v.grup) ?? "—"}
                birim="fırsat"
                alt={
                  v.grup === 0
                    ? `${fmtInt(num(v.basis.raw.siparis_toplam)) ?? "—"} sipariş incelendi`
                    : `${fmtInt(v.siparis) ?? "—"} sipariş · ${tutarMetni(v.toplam) ?? "veri yok"} TL`
                }
                fark={<FarkSatiri fark={v.fark} metin={(x) => `${fmtInt(x) ?? "—"} fırsat`} />}
                egilim={egilimDegerleri(v)}
                egilimAdi="12 ay fırsat sayısı (siparişsiz ay boş)"
              />
              {v.rows.length === 0 ? (
                <BilgiNotu label="Fırsat yok">
                  Bu dönemde aynı pencerede ayrı sipariş yok.
                </BilgiNotu>
              ) : (
                <KartListesi
                  rows={v.rows}
                  total={v.grup}
                  sekme="Fırsatlar"
                  satir={(g) => (
                    <FirsatSatir key={g.key} g={g} pencere={v.pencereGun} refTarih={veriTarihi(q.data)} />
                  )}
                />
              )}
            </>
          )
        }
      </Durum>
    </GostergeKarti>
  );
}

// ── 2. Kural dışı harcama ────────────────────────────────────────────────────────────────────────────────────────
const EKSIK_ADI: Record<KuralDisiTur, string> = {
  teklifsiz: "Teklif",
  onaysiz: "Onay",
  ikisi_yok: "İkisi",
  karma: "Karma",
};

function kuralDisiBilgi(k: KuralDisi | null) {
  const r = k?.basis.raw ?? {};
  return (
    <KuralBilgisi
      basis={k?.basis ?? null}
      esik="sabit eşik yok — tanım Özet ‘kontrol altındaki harcama’ ile aynı parçalar"
      kayit={`${fmtInt(r.kalem_toplam) ?? "—"} kalem · ${fmtInt(r.siparis_toplam) ?? "—"} sipariş · onay kaydı olan ${fmtInt(r.onay_kaydi_olan_siparis) ?? "—"} sipariş · kuru eksik ${fmtInt(r.kur_yok_kalem) ?? "—"} kalem`}
    />
  );
}

/** Olası teklif (yalnız pencere eşleşmesi; siparişe bağlı değil): kural dışına sayılmaz, ayrı satır. Yoksa / 0 kalemse çizilmez. */
function OlasiTeklifSatiri({ k }: { k: KuralDisi }) {
  const o = k.olasi;
  if (!o || !o.kalem) return null;
  const not = typeof k.basis.raw.not === "string" ? k.basis.raw.not : null;
  return (
    <div data-testid="yg-olasi">
      <FactStrip
        label={PARCA_ADI.olasi ?? "olasi"}
        end={
          <Bilgi label="Olası teklif: kural" title="Olası teklif">
            <span className="dui-stack">
              <span>{not ?? "Kural metni yanıtta yok."}</span>
              {k.basis.kural && <span>{k.basis.kural}</span>}
            </span>
          </Bilgi>
        }
      >
        <span className="dui-num">
          {tutarMetni(o.tutar) ?? "—"} TL · {fmtInt(o.kalem)} kalem
        </span>
      </FactStrip>
      <span className="dui-card__sub">
        Teklif penceresinde aynı ürüne teklif var ama siparişe bağlı değil; kural dışına sayılmaz
      </span>
    </div>
  );
}

function KuralDisiKarti({ query }: { query: Record<string, unknown> }) {
  const q = useApiGet("/api/yonetici/kural-disi", { query });
  const k = q.data !== undefined ? parseKuralDisi(q.data) : null;
  const { open } = useDrawerStack();
  return (
    <GostergeKarti
      no={2}
      title="Kural dışı harcama"
      testId="yg-kart-kural-disi"
      info={kuralDisiBilgi(k)}
    >
      <Durum q={q} parse={parseKuralDisi} ad="Kural dışı harcama">
        {(v) => {
          if (v.durum !== "hesaplandi" || !v.toplam || v.toplam.tutar === null)
            return <VeriYok sutun={v.sutun} neden={v.neden} />;
          const s = fmtScaled(v.toplam.tutar);
          return (
            <>
              <KartSayisi
                sayi={s?.value ?? "—"}
                birim={`${s?.scale ? `${s.scale} ` : ""}TL`}
                alt={`${fmtInt(v.toplam.siparis) ?? "—"} sipariş${v.payPct !== null ? ` · harcamanın ${fmtPct(v.payPct)}` : ""}`}
                fark={
                  <FarkSatiri
                    fark={v.fark}
                    metin={(x) => `${fmtPct(x) ?? "—"} pay`}
                  />
                }
                egilim={egilimDegerleri(v)}
                egilimAdi="12 ay kural dışı harcama (siparişsiz ay boş)"
              />
              {/* Kırılım nötr tonlarda (karar 8) */}
              <div
                className="dui-yg-kirilim"
                role="group"
                aria-label="Kural dışı kırılımı"
              >
                <Metric
                  label="Teklifsiz"
                  value={tutarMetni(v.teklifsiz?.tutar ?? null)}
                />
                <Metric
                  label="Onaysız"
                  value={tutarMetni(v.onaysiz?.tutar ?? null)}
                />
                <Metric
                  label="İkisi de yok"
                  value={tutarMetni(v.ikisiYok?.tutar ?? null)}
                />
              </div>
              <OlasiTeklifSatiri k={v} />
              <KartListesi
                rows={v.rows}
                total={v.toplam.siparis}
                sekme="Siparişler"
                satir={(r) => (
                  <li key={r.orderId} className="dui-yg-satir">
                    <div className="dui-yg-satir__ust">
                      <span className="dui-yg-satir__bas">
                        <EntityLink
                          onOpen={() =>
                            open({ kind: "siparis", id: r.orderId })
                          }
                        >
                          {r.orderNo ?? `#${r.orderId}`}
                        </EntityLink>
                        {r.supplierId !== null ? (
                          <EntityLink
                            onOpen={() =>
                              open({ kind: "tedarikci", id: r.supplierId! })
                            }
                          >
                            {r.supplierName ?? `#${r.supplierId}`}
                          </EntityLink>
                        ) : (
                          <span className="dui-card__sub">
                            {r.supplierName ?? "—"}
                          </span>
                        )}
                        <span className="dui-card__sub" data-testid="yg-alici">
                          Alıcı: <KisiAdi k={r.alici} bos="veri yok" />
                        </span>
                        {r.tesisKirilimi.length > 0 && (
                          <TesisKirilimHucresi
                            satirlar={r.tesisKirilimi}
                            deger={(k) =>
                              `${fmtInt(k.tutar_try as number | null) ?? "veri yok"} TL · ${fmtInt(k.kalem as number | null) ?? "—"} kalem`
                            }
                          />
                        )}
                      </span>
                      <span className="dui-yg-satir__sag">
                        <span className="dui-num" title={r.tutar === null ? undefined : `${fmtInt(r.tutar)} TL`}>
                          {r.tutar === null ? "—" : `${tutarMetni(r.tutar)} TL`}
                        </span>
                        <span className="dui-chip">
                          {r.tur ? EKSIK_ADI[r.tur] : "—"}
                        </span>
                      </span>
                    </div>
                  </li>
                )}
              />
            </>
          );
        }}
      </Durum>
    </GostergeKarti>
  );
}

// ── 3. Seri onay ─────────────────────────────────────────────────────────────────────────────────────────────────
function seriBilgi(s: SeriOnay | null) {
  const r = s?.basis.raw ?? {};
  return (
    <KuralBilgisi
      basis={s?.basis ?? null}
      esik={`${fmtInt(s?.dakika) ?? "—"} dakika içinde en az ${fmtInt(s?.minOnay) ?? "—"} onay — ${ESIK_YERI} (Seri onay süresi ve adedi)`}
      kayit={`${fmtInt(r.siparis_toplam) ?? "—"} sipariş · saatli onay adımı ${fmtInt(r.damgali_adim) ?? "—"} · yalnız tarihli ${fmtInt(r.saatsiz_adim) ?? "—"} · damgasız ${fmtInt(r.damgasiz_adim) ?? "—"} · yer tutucu ${fmtInt(r.yer_tutucu_adim) ?? "—"} · onay kaydı boş ${fmtInt(r.onay_kaydi_bos_siparis) ?? "—"} sipariş`}
    />
  );
}

function SeriSatir({ r, refTarih }: { r: SeriSatiri; refTarih?: string }) {
  const dk = dakikaFarki(r.baslangic, r.bitis);
  const ad = r.onaylayan ?? "onaylayan —";
  return (
    <AcilirSatir
      ad={`${ad} ${r.baslangic ?? ""}`.trim()}
      bas={
        <>
          <KisiAdi k={r.onaylayanKisi} bos={ad} />
          <span className="dui-card__sub dui-num">
            {[r.baslangic, r.toplam === null ? null : `${tutarMetni(r.toplam)} TL`, r.companyName]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </>
      }
      sag={
        <>
          <span className="dui-num">{`${fmtInt(r.onay) ?? "—"} onay`}</span>
          <span className="dui-num dui-card__sub">
            {dk === null ? "—" : dk === 0 ? "aynı dakika" : `${fmtInt(dk)} dk`}
          </span>
        </>
      }
    >
      <SiparisAyrintisi
        rows={r.siparisler}
        refTarih={refTarih}
        zaman
        notu={`${r.baslangic ?? "—"} – ${r.bitis ?? "—"} · ${fmtInt(r.onay) ?? "—"} sipariş onayı`}
      />
    </AcilirSatir>
  );
}

function SeriOnayKarti({ query }: { query: Record<string, unknown> }) {
  const q = useApiGet("/api/yonetici/seri-onay", { query });
  const s = q.data !== undefined ? parseSeriOnay(q.data) : null;
  return (
    <GostergeKarti
      no={3}
      title="Seri onay"
      testId="yg-kart-seri-onay"
      info={seriBilgi(s)}
    >
      <Durum q={q} parse={parseSeriOnay} ad="Seri onay">
        {(v) =>
          v.durum !== "hesaplandi" || v.seri === null ? (
            <VeriYok sutun={v.sutun} neden={v.neden} />
          ) : (
            <>
              <KartSayisi
                sayi={fmtInt(v.seri) ?? "—"}
                birim="seri"
                alt={`${fmtInt(v.onay) ?? "—"} onay · ${fmtInt(v.onaylayan) ?? "—"} onaylayan`}
                fark={<FarkSatiri fark={v.fark} metin={(x) => `${fmtInt(x) ?? "—"} seri`} />}
                egilim={egilimDegerleri(v)}
                egilimAdi="12 ay seri sayısı (siparişsiz ay boş)"
              />
              {v.rows.length === 0 ? (
                <p className="dui-card__sub">Bu dönemde eşiği aşan seri yok.</p>
              ) : (
                <KartListesi
                  rows={v.rows}
                  total={v.seri}
                  sekme="Seriler"
                  satir={(r) => <SeriSatir key={r.key} r={r} refTarih={veriTarihi(q.data)} />}
                />
              )}
            </>
          )
        }
      </Durum>
    </GostergeKarti>
  );
}

// ── Üst: karar cümlesi + kapsam + "N kişi görür" ─────────────────────────────────────────────────────────────────
function GorenlerCipi() {
  const me = useCurrentUser();
  // Profil listesi yalnız Yönetici'ye açık uç; önizlemede ve diğer profillerde istek atılmaz, çip çizilmez
  const yon = etkinYonetici(me) && !me.onizleme;
  const q = useApiGet("/api/auth/profiller", undefined, { enabled: yon });
  if (!yon || q.data === undefined) return null;
  const adlar = [
    ...new Set(
      parseProfiller(q.data)
        .filter((p) => p.yonetici || p.ekranlar.includes("yonetici"))
        .flatMap((p) => p.kullanicilar),
    ),
  ].sort((a, b) => a.localeCompare(b, "tr"));
  return (
    <span className="dui-chip" data-testid="yg-gorenler">
      <Icon name="eye" size={14} />
      <span>{`${fmtInt(adlar.length)} kişi görür`}</span>
      <Bilgi label="Kimler görür" title="Bu ekranı görenler">
        <span className="dui-stack">
          <span>{adlar.length ? adlar.join(", ") : "kimse"}</span>
          <span>
            Yetki profilinde “Gizli ekranlar” açık olanlar ve Yönetici.
            Değiştirmek: Ayarlar › Yetki profilleri.
          </span>
        </span>
      </Bilgi>
    </span>
  );
}

function KararCumlesi({
  b,
  k,
  s,
  donem,
}: {
  b: Birlestirme | null;
  k: KuralDisi | null;
  s: SeriOnay | null;
  donem: string;
}) {
  const parts: SentencePart[] = [];
  const kdTamam = k?.durum === "hesaplandi" && k.toplam?.tutar != null;
  if (kdTamam) {
    parts.push(`${donem} `, {
      text: `${tutarMetni(k!.toplam!.tutar)} TL`,
      mono: true,
      title: "Kural dışı harcama",
      detail: `Teklifsiz ${tutarMetni(k!.teklifsiz?.tutar ?? null) ?? "veri yok"} · onaysız ${tutarMetni(k!.onaysiz?.tutar ?? null) ?? "veri yok"} · ikisi de yok ${tutarMetni(k!.ikisiYok?.tutar ?? null) ?? "veri yok"}`,
    });
    parts.push(
      ` kural dışı harcandı${k!.payPct !== null ? ` (harcamanın ${fmtPct(k!.payPct)})` : ""}`,
    );
  } else if (k && k.durum !== "hesaplandi") {
    parts.push("Kural dışı harcama hesaplanamıyor");
  }
  if (b?.durum === "hesaplandi" && b.grup !== null && b.grup > 0) {
    parts.push(parts.length ? "; " : `${donem} `);
    parts.push({
      text: fmtInt(b.grup) ?? "—",
      mono: true,
      title: "Birleştirme fırsatı",
      detail: `${fmtInt(b.siparis) ?? "—"} sipariş · ${tutarMetni(b.toplam) ?? "veri yok"} TL`,
    });
    parts.push(
      ` kez aynı tedarikçiye aynı ${b.pencereGun === 7 ? "hafta" : `${fmtInt(b.pencereGun) ?? "—"} gün`} ayrı siparişler verildi`,
    );
  }
  if (s && s.durum !== "hesaplandi")
    parts.push(
      `${parts.length ? ". " : ""}Onay zaman damgası gelmediği için seri onay hesaplanamıyor`,
    );
  if (parts.length) parts.push(".");
  return <DecisionHeader title="Yönetici Göstergeleri" parts={parts} />;
}

export function YoneticiPage() {
  const { apiQuery, yil } = useFilters();
  const [sp] = useSearchParams();
  const keep = filterSearch(sp);
  const query = apiQuery as Record<string, unknown>;
  const kapsam = useKapsamMetni();
  // Karar cümlesi kartlarla AYNI sorgular (önbellek paylaşılır; ek istek yok)
  const bq = useApiGet("/api/yonetici/birlestirme", { query });
  const kq = useApiGet("/api/yonetici/kural-disi", { query });
  const sq = useApiGet("/api/yonetici/seri-onay", { query });
  const donem = yil ? `${yil} yılında` : "Bu seçimde"; // Tur 37-J2: sayıya ek getirilmez ("2026’te" yanlıştı)
  // Tur 60-A: pano Excel'i — davranış kartları ayrı sayfa (/api/export/yonetici.xlsx; ekran + Excel izni sunucuda)
  const da = useDisaAktar({
    secimSayisi: 0,
    secimUrl: null,
    listeUrl: buildUrl("/api/export/yonetici.xlsx", null, apiQuery),
  });
  const excel = useExcelEylemi(da, {
    sayi: "Her kart ayrı sayfa",
    testId: "yonetici-excel",
  });
  return (
    <PageFrame
      density="pano"
      className="page dui-yg"
      testId="yonetici-sayfasi"
      eylemler={<ActionBar eylemler={{ excel }} label="Yönetici eylemleri" />}
    >
      <div data-testid="yg-karar" className="dui-yg-karar">
        <KararCumlesi
          b={bq.data !== undefined ? parseBirlestirme(bq.data) : null}
          k={kq.data !== undefined ? parseKuralDisi(kq.data) : null}
          s={sq.data !== undefined ? parseSeriOnay(sq.data) : null}
          donem={donem}
        />
        <p className="dui-yg-kapsam">
          <span className="dui-card__sub dui-num" data-testid="yg-kapsam">
            {kapsam}
          </span>
          <GorenlerCipi />
        </p>
      </div>
      <div data-testid="yg-ust-sira">
        <PanoSatir duzen="4-4-4" label="Davranış göstergeleri">
          <BirlestirmeKarti query={query} />
          <KuralDisiKarti query={query} />
          <SeriOnayKarti query={query} />
        </PanoSatir>
      </div>
      <div data-testid="yg-alt-sira">
        <PanoSatir duzen="6-6" label="Araçlar">
          <div data-testid="yg-kart-pazarlik" className="dui-yg-kart">
            <PazarlikOzet
              query={query}
              acLink={(id) => (
                <Link
                  className="dui-link"
                  to={{
                    pathname: "/yonetici/pazarlik",
                    search: ekle(keep, "tedarikci", id),
                  }}
                >
                  Kartı aç
                </Link>
              )}
            />
          </div>
          <div data-testid="yg-kart-kategori" className="dui-yg-kart">
            <KategoriOzet
              query={query}
              acLink={(id) => (
                <Link
                  className="dui-link"
                  to={{
                    pathname: "/yonetici/kategori",
                    search: ekle(keep, "kategori", id),
                  }}
                >
                  Paneli aç
                </Link>
              )}
            />
          </div>
        </PanoSatir>
      </div>
    </PageFrame>
  );
}

/** Süzgeç korunarak adrese seçim ekler: "?yil=2024" + tedarikci=45 → "?yil=2024&tedarikci=45". */
export function ekle(search: string, anahtar: string, id: number): string {
  const p = new URLSearchParams(search);
  p.set(anahtar, String(id));
  return `?${p.toString()}`;
}
