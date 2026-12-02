import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  ADMIN,
  COMPANIES,
  menudenAl,
  mockServer,
  renderApp,
  type Handler,
} from "./harness";
import { MeContext } from "../auth/MeContext";
import { parseMe, yerelKullaniciVerisiniSil } from "../auth/session";
import { geriGecmisiniSifirla, geriIpucu } from "../shell/geriGecmis";
import { ekranAcik } from "../auth/yetki";
import {
  gorunurEkranSayisi,
  gorunurEkranToplami,
  type Katalog,
} from "../pages/ayarlar/YetkiProfilleri";

/**
 * Tur 37-J (Mesaj 26 arayüz yarısı) — Yönetici Göstergeleri. Sözleşme docs/YETKI-API.md › Yönetici Göstergeleri.
 * Karar 2 "yokluk, gizlilik değil": yetkisizde menü öğesi, kısayol, Daha fazla satırı YOK; adres → her bilinmeyen adresle
 * aynı "Sayfa bulunamadı" (403 gövdesi gösterilmez, istek hiç atılmaz). Fixture UYDURMA (gerçek firma/kişi adı yok).
 */
afterEach(() => vi.unstubAllGlobals());

const VERI_EKRANLARI = [
  "ozet",
  "bulgular",
  "risk",
  "siparisler",
  "tedarikciler",
  "urunler",
  "teklifler",
  "analizler",
  "ekip",
  "raporlar",
];
const ACIK_KAPSAM = {
  tum_firmalar: true,
  firmalar: [],
  tum_siparis_tipleri: true,
  siparis_tipleri: [],
  ek_kurallar: [],
};

function me(o: Record<string, unknown> = {}) {
  return {
    ...ADMIN,
    firmalar: COMPANIES,
    tum_firmalar: true,
    profil: { id: 1, ad: "Yönetici", tur: "yerlesik", yonetici: true },
    ekranlar: [...VERI_EKRANLARI, "iceri_aktar", "ayarlar", "yonetici"],
    ozel_anahtarlar: ["ekip.kisi", "export.excel"],
    kapsam: ACIK_KAPSAM,
    kapsam_kisitli: false,
    kapsam_surumu: "y1",
    yonetici_adlari: ["Uydurma Yonetici"],
    onizleme: null,
    ...o,
  };
}
const IZLEYICI_ME = me({
  id: 7,
  username: "deneme",
  role: "viewer",
  profil: { id: 2, ad: "İzleyici", tur: "yerlesik", yonetici: false },
  ekranlar: VERI_EKRANLARI,
});

const BIRLESTIRME = {
  status: "hesaplandi",
  reason: null,
  pencere_gun: 7,
  ayar: "yonetici_birlestirme_pencere_gun",
  grup: 2,
  siparis: 5,
  toplam_try: 912345.5,
  rows: [
    {
      company_id: 3,
      company_name: "Üç A.Ş.",
      supplier_id: 45,
      supplier_name: "Deneme Tedarik Ltd.",
      baslangic: "2024-11-25",
      bitis: "2024-12-01",
      siparis: 3,
      toplam_try: 600000,
      kur_yok_siparis: 0,
      siparisler: [
        {
          order_id: 101,
          order_no: "PO-9001",
          tarih: "2024-11-25",
          tutar_try: 200000,
        },
        {
          order_id: 102,
          order_no: "PO-9002",
          tarih: "2024-11-26",
          tutar_try: 300000,
        },
        {
          order_id: 103,
          order_no: "PO-9003",
          tarih: "2024-11-27",
          tutar_try: 100000,
        },
      ],
    },
    {
      company_id: 5,
      company_name: "Beş Ltd.",
      supplier_id: 46,
      supplier_name: "Örnek Ambalaj",
      baslangic: "2024-10-07",
      bitis: "2024-10-13",
      siparis: 2,
      toplam_try: 312345.5,
      kur_yok_siparis: 0,
      siparisler: [
        {
          order_id: 201,
          order_no: "PO-9101",
          tarih: "2024-10-07",
          tutar_try: 112345.5,
        },
        {
          order_id: 202,
          order_no: "PO-9102",
          tarih: "2024-10-09",
          tutar_try: 200000,
        },
      ],
    },
  ],
  aylik: [
    { ay: "2024-10", grup: 1, siparis: 2, toplam_try: 312345.5 },
    { ay: "2024-11", grup: 1, siparis: 3, toplam_try: 600000 },
  ],
  basis: {
    text: "aynı firma + aynı tedarikçi + aynı 7 günlük takvim penceresi",
    kural: "aynı firma + aynı tedarikçi + aynı 7 günlük takvim penceresi",
    siparis_toplam: 40,
    gruplanamayan_siparis: 0,
    eksi_tutar_siparis: 0,
    kur_yok_siparis: 0,
  },
};
const KURAL_DISI = {
  status: "hesaplandi",
  reason: null,
  column: null,
  teklifsiz: { tutar_try: 1200000, kalem: 12 },
  onaysiz: { tutar_try: 300000, kalem: 3 },
  ikisi_yok: { tutar_try: 100000, kalem: 1 },
  toplam: { tutar_try: 1600000, kalem: 16, siparis: 2 },
  pay_pct: 12.5,
  baglanamaz: { tutar_try: 0, kalem: 0 },
  rows: [
    {
      order_id: 301,
      order_no: "PO-9201",
      tarih: "2024-05-02",
      tutar_try: 1200000,
      company_id: 3,
      company_name: "Üç A.Ş.",
      supplier_id: 45,
      supplier_name: "Deneme Tedarik Ltd.",
      tur: "teklifsiz",
      kalem: 12,
    },
    {
      order_id: 302,
      order_no: "PO-9202",
      tarih: "2024-06-02",
      tutar_try: 400000,
      company_id: 5,
      company_name: "Beş Ltd.",
      supplier_id: 46,
      supplier_name: "Örnek Ambalaj",
      tur: "karma",
      kalem: 4,
    },
  ],
  aylik: [
    { ay: "2024-05", tutar_try: 1200000, siparis: 1 },
    { ay: "2024-06", tutar_try: 400000, siparis: 1 },
  ],
  basis: {
    text: "kural dışı = teklifsiz + onaysız + ikisi de yok",
    kural: "kural dışı = teklifsiz + onaysız + ikisi de yok",
    kalem_toplam: 90,
  },
};
/** Seyrek: onay zaman damgası yok → seri onay ölçülemez ("veri yok" + açan sütun; 0 yazılmaz). */
const SERI_VERI_YOK = {
  status: "veri_yok",
  column: "Onay bilgisi (onaylayan / tarih saat)",
  dakika: 1,
  min_onay: 5,
  ayar: {
    dakika: "yonetici_seri_onay_dakika",
    min_onay: "yonetici_seri_onay_min_onay",
  },
  reason:
    "saatli onay zaman damgası yok — seri onay ölçülemez (onaylayan + tarih saat sütunu)",
  seri: null,
  onay: null,
  onaylayan: null,
  siparis: null,
  toplam_try: null,
  rows: [],
  aylik: [],
  basis: {
    text: "aynı onaylayan",
    kural: "aynı onaylayan",
    siparis_toplam: 40,
    damgali_adim: 0,
    saatsiz_adim: 0,
    damgasiz_adim: 12,
    yer_tutucu_adim: 0,
    onay_kaydi_bos_siparis: 3,
  },
};
const SECENEKLER = {
  tedarikciler: [
    { id: 45, ad: "Deneme Tedarik Ltd.", tutar_try: 5000000, kalem: 50 },
    { id: 46, ad: "Örnek Ambalaj", tutar_try: 2000000, kalem: 20 },
  ],
  kategoriler: [
    { id: 8, ad: "Ambalaj", ust_id: null },
    { id: 9, ad: "Koli", ust_id: 8 },
  ],
  basis: {},
};
const PAZARLIK = {
  tedarikci: { id: 45, ad: "Deneme Tedarik Ltd." },
  hacim: {
    toplam_try: 5000000,
    yillik: [],
    aylik: [],
    firma_kirilimi: [],
    basis: {},
  },
  fiyat_endeksi: { status: "veri_yok", reason: "yeterli fiyat yok" },
  teslim: { scores: {}, karne: null, basis: null },
  cuzdan_payi: null,
  kardes: null,
  elenme_farki: null,
  sadakat: null,
  teklifler: { sayac: {}, ozet: {}, son: [], toplam: 0, kimlik: {} },
  basis: { kaynak: "tedarikçi çekmecesi uçları" },
};
const KATEGORI = {
  status: "hesaplandi",
  reason: null,
  kategori: {
    id: 8,
    ad: "Ambalaj",
    ust_id: null,
    alt_kategori_sayisi: 1,
    agactaki_kategori: 2,
  },
  alt_kategoriler: [{ id: 9, ad: "Koli", harcama_try: 1000, kalem: 2 }],
  harcama: {
    tutar_try: 3000000,
    kalem: 30,
    kur_yok_kalem: 0,
    tutar_bos_kalem: 0,
  },
  tedarikci: {
    sayi: 2,
    tedarikcisiz_kalem: 0,
    liste: [
      {
        supplier_id: 45,
        supplier_name: "Deneme Tedarik Ltd.",
        tutar_try: 2000000,
        pay_pct: 66.7,
      },
      {
        supplier_id: 46,
        supplier_name: "Örnek Ambalaj",
        tutar_try: 1000000,
        pay_pct: 33.3,
      },
    ],
  },
  hhi: {
    deger: 5555.6,
    esik: 2500,
    yogun: true,
    ayar: "analiz_hhi_yogun_esik",
  },
  fiyat_egilimi: {
    aylar: [],
    etiketler: [],
    endeks: null,
    kural: "sepet",
    suphe_disi_kalem: 0,
    belirsiz_kalem: 0,
  },
  tasarruf: null,
  basis: {
    text: "kategori ağacı",
    kural: "kategori ağacı",
    kalem: 30,
    urun: 5,
  },
};

function sunucu(m: unknown, ek?: Handler) {
  return mockServer((url, init) => {
    const r = ek?.(url, init);
    if (r) return r;
    const p = url.pathname;
    if (p === "/api/auth/me") return { status: 200, body: m };
    if (p === "/api/analytics/companies")
      return { status: 200, body: COMPANIES };
    if (p === "/api/yonetici/birlestirme")
      return { status: 200, body: BIRLESTIRME };
    if (p === "/api/yonetici/kural-disi")
      return { status: 200, body: KURAL_DISI };
    if (p === "/api/yonetici/seri-onay")
      return { status: 200, body: SERI_VERI_YOK };
    if (p === "/api/yonetici/secenekler")
      return { status: 200, body: SECENEKLER };
    if (p === "/api/yonetici/pazarlik/45")
      return { status: 200, body: PAZARLIK };
    if (p === "/api/yonetici/kategori/8")
      return { status: 200, body: KATEGORI };
    return undefined;
  });
}

const linkAdlari = () =>
  screen
    .getAllByRole("link")
    .map((a) => a.textContent?.trim() ?? "")
    .filter(Boolean);

describe("Yokluk, gizlilik değil (karar 2)", () => {
  it('yetkisiz: menüde öğe yok, "Yönetici" grubu yok, g y gitmez', async () => {
    sunucu(IZLEYICI_ME);
    renderApp("/ozet");
    await screen.findByRole("navigation", { name: "Ana gezinme" });
    expect(linkAdlari().some((a) => a.includes("Yönetici Göstergeleri"))).toBe(
      false,
    );
    expect(
      screen.queryByText("Yönetici", {
        selector: "button, summary, span.dui-nav__group-label",
      }),
    ).toBeNull();
    fireEvent.keyDown(document.body, { key: "g" });
    fireEvent.keyDown(document.body, { key: "y" });
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByTestId("location")).toHaveTextContent(/^\/ozet/);
  });

  it('yetkisiz adres → her bilinmeyen adresle AYNI "Sayfa bulunamadı"; uca istek atılmaz', async () => {
    const { calls } = sunucu(IZLEYICI_ME);
    const a = renderApp("/yonetici");
    const baslik = await screen.findByRole("heading", {
      name: "Sayfa bulunamadı",
    });
    const bilinmeyen =
      baslik.closest("main, .dui-page, section, div")?.textContent ?? "";
    expect(screen.queryByText(/profilinize açık değil/)).toBeNull();
    a.unmount();
    sunucu(IZLEYICI_ME);
    renderApp("/olmayan-bir-adres");
    const b2 = await screen.findByRole("heading", { name: "Sayfa bulunamadı" });
    expect(b2.closest("main, .dui-page, section, div")?.textContent ?? "").toBe(
      bilinmeyen,
    );
    expect(calls.some((c) => c.path.startsWith("/api/yonetici"))).toBe(false);
  });

  it("alt sayfalar da (pazarlık, kategori) yetkisizde bulunamadı", async () => {
    const { calls } = sunucu(IZLEYICI_ME);
    renderApp("/yonetici/pazarlik?tedarikci=45");
    await screen.findByRole("heading", { name: "Sayfa bulunamadı" });
    expect(calls.some((c) => c.path.startsWith("/api/yonetici"))).toBe(false);
  });

  it("eski /me yanıtı (ekran listesi yok = gizli ekranın ucu olmayan sunucu): kimsede açık değil (fail-closed)", () => {
    expect(
      ekranAcik(
        parseMe({
          id: 2,
          username: "x",
          role: "viewer",
          must_change_password: false,
        }),
        "yonetici",
      ),
    ).toBe(false);
    expect(
      ekranAcik(
        parseMe({
          id: 1,
          username: "y",
          role: "admin",
          must_change_password: false,
        }),
        "yonetici",
      ),
    ).toBe(false);
  });

  it("önizleme: önizlenen profilde gizli ekran kapalıysa menüde yok", async () => {
    sunucu(
      me({
        profil: { id: 4, ad: "Deneme", tur: "normal", yonetici: false },
        ekranlar: VERI_EKRANLARI,
        onizleme: { profil_id: 4, profil_adi: "Deneme" },
      }),
    );
    renderApp("/ozet");
    await screen.findByRole("navigation", { name: "Ana gezinme" });
    expect(linkAdlari().some((a) => a.includes("Yönetici Göstergeleri"))).toBe(
      false,
    );
  });
});

describe("Yetkili: Yönetici Göstergeleri ekranı", () => {
  it('menüde son grup "Yönetici", tek öğe; g y ekranı açar', async () => {
    sunucu(me());
    renderApp("/ozet");
    await screen.findByRole("navigation", { name: "Ana gezinme" });
    expect(linkAdlari().some((a) => a.includes("Yönetici Göstergeleri"))).toBe(
      true,
    );
    fireEvent.keyDown(document.body, { key: "g" });
    fireEvent.keyDown(document.body, { key: "y" });
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(/^\/yonetici/),
    );
  });

  it("Tur 60-A: pano Excel eylem çubuğunda; adres süzgeci taşır, `e` indirir", async () => {
    Object.assign(URL, { createObjectURL: () => "blob:sahte", revokeObjectURL: () => undefined });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const { calls } = sunucu(me(), (url) =>
      url.pathname.startsWith("/api/export/") ? { status: 200, body: {} } : undefined,
    );
    renderApp("/yonetici?yil=2025");
    // menü açma DOM'u değiştirir: waitFor içinde çağrılmaz — önce "⋯" tetiği çizilsin
    await waitFor(() => expect(document.querySelector(".dui-vmenu__trigger")).not.toBeNull());
    const btn = menudenAl("yonetici-excel");
    expect(btn).toHaveAccessibleName("Excel indir");
    expect(btn.getAttribute("data-url")).toBe("/api/export/yonetici.xlsx?year=2025");
    fireEvent.keyDown(document.body, { key: "e" });
    await waitFor(() =>
      expect(calls.filter((c) => c.path === "/api/export/yonetici.xlsx")).toHaveLength(1),
    );
  });

  it.each([
    ["/yonetici/pazarlik?tedarikci=45&yil=2025", "pazarlik-excel", "/api/export/yonetici/pazarlik/45.xlsx"],
    ["/yonetici/kategori?kategori=8&yil=2025", "kategori-excel", "/api/export/yonetici/kategori/8.xlsx"],
  ])("Tur 60-A2: %s — Excel eylem çubuğunda (PDF yanında); adres varlık + süzgeç taşır, `e` indirir", async (yol, testId, uc) => {
    Object.assign(URL, { createObjectURL: () => "blob:sahte", revokeObjectURL: () => undefined });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const { calls } = sunucu(me(), (url) =>
      url.pathname.startsWith("/api/export/") ? { status: 200, body: {} } : undefined,
    );
    renderApp(yol);
    await screen.findByTestId(testId.startsWith("pazarlik") ? "pazarlik-icerik" : "kategori-icerik");
    await waitFor(() => expect(document.querySelector(".dui-vmenu__trigger")).not.toBeNull());
    const btn = menudenAl(testId);
    expect(btn).toHaveAccessibleName("Excel indir");
    expect(btn).not.toHaveAttribute("data-kilitli");
    expect(btn.getAttribute("data-url")).toBe(`${uc}?year=2025`);
    fireEvent.keyDown(document.body, { key: "e" });
    await waitFor(() => expect(calls.filter((c) => c.path === uc)).toHaveLength(1));
    expect(calls.find((c) => c.path === uc)?.search).toBe("?year=2025");
  });

  it.each([
    ["/yonetici/pazarlik", "pazarlik-excel", "Önce tedarikçi seçin"],
    ["/yonetici/kategori", "kategori-excel", "Önce kategori seçin"],
  ])("Tur 60-A2: %s seçimsiz — Excel kilitli + neden, indirme yok", async (yol, testId, neden) => {
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    localStorage.removeItem("denk-yonetici-son-kategori");
    const { calls } = sunucu(me(), (url) =>
      url.pathname.startsWith("/api/export/") ? { status: 200, body: {} } : undefined,
    );
    renderApp(yol);
    await waitFor(() => expect(document.querySelector(".dui-vmenu__trigger")).not.toBeNull());
    const btn = menudenAl(testId);
    expect(btn).toHaveAttribute("data-kilitli", "true");
    expect(btn.getAttribute("title")).toContain(neden);
    fireEvent.keyDown(document.body, { key: "e" });
    await new Promise((r) => setTimeout(r, 50));
    expect(calls.filter((c) => c.path.startsWith("/api/export/"))).toHaveLength(0);
  });

  // DOGRULAMA-60A2 B1: hesaplanamamış ("yetersiz") fiyat endeksi şeritte 100 GÖSTERİLMEZ — "veri yok" + neden
  const ENDEKS_YETERSIZ = { durum: "yetersiz", degerler: [100, null], hesaplanan_ay: 0, son: null };
  const ENDEKS_DOLU = { durum: "hesaplandi", degerler: [100, 112.5], hesaplanan_ay: 1, son: 112.5 };
  const endeksHucresi = async (serit: string) => {
    const g = await screen.findByRole("group", { name: serit });
    return within(g).getByText("Fiyat endeksi").closest(".dui-mstrip__cell") as HTMLElement;
  };
  it.each([
    ["yetersiz", ENDEKS_YETERSIZ],
    ["hesaplandi", ENDEKS_DOLU],
  ])("Tur 60-A4 B1: pazarlık şeridi fiyat endeksi (%s)", async (durum, seri) => {
    sunucu(me(), (url) =>
      url.pathname === "/api/yonetici/pazarlik/45"
        ? { status: 200, body: { ...PAZARLIK, fiyat_endeksi: { aylar: ["2025-03", "2025-04"],
            etiketler: ["Mar 25", "Nis 25"], tedarikci: seri, grup: ENDEKS_YETERSIZ, basis: { min_cift: 3 } } } }
        : undefined,
    );
    renderApp("/yonetici/pazarlik?tedarikci=45");
    const h = await endeksHucresi("Pazarlık özeti");
    if (durum === "yetersiz") {
      expect(h).toHaveTextContent("veri yok");
      expect(h).toHaveTextContent("hesaplanmadı: yetersiz veri");
      expect(h.textContent).not.toMatch(/100/);
    } else {
      expect(h).toHaveTextContent("112,5");
      expect(h).not.toHaveTextContent("hesaplanmadı");
    }
  });

  it.each([
    ["yetersiz", ENDEKS_YETERSIZ],
    ["hesaplandi", ENDEKS_DOLU],
  ])("Tur 60-A4 B1: kategori şeridi ve grafiği fiyat endeksi (%s)", async (durum, seri) => {
    sunucu(me(), (url) =>
      url.pathname === "/api/yonetici/kategori/8"
        ? { status: 200, body: { ...KATEGORI, fiyat_egilimi: { ...KATEGORI.fiyat_egilimi, aylar: ["2025-03", "2025-04"],
            etiketler: ["Mar 25", "Nis 25"], endeks: seri } } }
        : undefined,
    );
    renderApp("/yonetici/kategori?kategori=8");
    const h = await endeksHucresi("Kategori özeti");
    if (durum === "yetersiz") {
      expect(h).toHaveTextContent("veri yok");
      expect(h).toHaveTextContent("hesaplanmadı: yetersiz veri");
      expect(h.textContent).not.toMatch(/100/);
      expect(screen.queryByRole("img", { name: "Kategori fiyat endeksi" })).toBeNull();
    } else {
      expect(h).toHaveTextContent("112,5");
      expect(h).toHaveTextContent("ilk ay = 100");
    }
  });

  it('genel bakış: karar cümlesi + kapsam + 5 kart (1–3 üst, 4–5 alt); her kartta sayı ve liste "N / toplam"', async () => {
    sunucu(me());
    renderApp("/yonetici");
    const sayfa = await screen.findByTestId("yonetici-sayfasi");
    // Sayfa başlığı yok (Mesaj 14): h1 yalnız ekran okuyucuya
    expect(within(sayfa).getByRole("heading", { level: 1 })).toHaveClass(
      "dui-sr",
    );
    const ust = await within(sayfa).findByTestId("yg-ust-sira");
    const alt = within(sayfa).getByTestId("yg-alt-sira");
    for (const k of ["birlestirme", "kural-disi", "seri-onay"])
      expect(within(ust).getByTestId(`yg-kart-${k}`)).toBeInTheDocument();
    for (const k of ["pazarlik", "kategori"])
      expect(within(alt).getByTestId(`yg-kart-${k}`)).toBeInTheDocument();
    const b = within(sayfa).getByTestId("yg-kart-birlestirme");
    await waitFor(() =>
      expect(within(b).getByTestId("yg-sayi")).toHaveTextContent("2"),
    );
    expect(within(b).getByTestId("yg-liste-sayac")).toHaveTextContent("2 / 2");
    expect(within(b).getByText("Deneme Tedarik Ltd.")).toBeInTheDocument();
    const kd = within(sayfa).getByTestId("yg-kart-kural-disi");
    await waitFor(() =>
      expect(within(kd).getByTestId("yg-sayi")).toHaveTextContent("1,6"),
    );
    expect(within(sayfa).getByTestId("yg-karar")).toHaveTextContent(
      /kural dışı/,
    );
    expect(within(sayfa).getByTestId("yg-karar")).toHaveTextContent(
      /Tüm firmalar/,
    );
  });

  it('seyrek: seri onay "veri yok" + açan sütun; 0 yazılmaz', async () => {
    sunucu(me());
    renderApp("/yonetici");
    const s = await screen.findByTestId("yg-kart-seri-onay");
    await waitFor(() =>
      expect(within(s).getByText("veri yok")).toBeInTheDocument(),
    );
    expect(s).toHaveTextContent("Onay bilgisi (onaylayan / tarih saat)");
    expect(within(s).queryByTestId("yg-sayi")).toBeNull();
    expect(s.textContent).not.toMatch(/\b0 seri\b/);
  });

  it("satır içi ayrıntı (K7): fırsat satırı birleşebilecek siparişleri yerinde açar; ad Varlık bağlantısıyla çekmece açar", async () => {
    const user = userEvent.setup();
    sunucu(me());
    renderApp("/yonetici");
    const b = await screen.findByTestId("yg-kart-birlestirme");
    const ac = await within(b).findByRole("button", {
      name: /Deneme Tedarik Ltd\. ayrıntı/,
    });
    await user.click(ac);
    expect(within(b).getByText("PO-9002")).toBeInTheDocument();
    await user.click(
      within(b).getByRole("button", { name: "Deneme Tedarik Ltd." }),
    );
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(
        /cekmece=tedarikci%3A45|cekmece=tedarikci:45/,
      ),
    );
  });

  it("(i) = kural metni + eşik yeri (Ayarlar › Eşikler) + kayıt sayısı", async () => {
    const user = userEvent.setup();
    sunucu(me());
    renderApp("/yonetici");
    const b = await screen.findByTestId("yg-kart-birlestirme");
    await within(b).findByTestId("yg-sayi");
    await user.click(
      within(b).getByRole("button", {
        name: /Sipariş birleştirme fırsatı: açıklama/,
      }),
    );
    const panel = await screen.findByRole("dialog");
    expect(panel).toHaveTextContent("7 günlük takvim penceresi");
    expect(panel).toHaveTextContent("Ayarlar › Eşikler");
    expect(panel).toHaveTextContent("40");
  });

  // Tur 38 (sipariş kimliği): olası teklif = yalnız pencere eşleşmesi; ne teklifli ne teklifsiz → kural dışına girmez
  const kuralDisiIle = (ek: Record<string, unknown>) =>
    sunucu(me(), (url) =>
      url.pathname === "/api/yonetici/kural-disi"
        ? { status: 200, body: { ...KURAL_DISI, ...ek } }
        : undefined,
    );

  it("olası teklif varken: kart altında ayrı satır (Özet sözlüğüyle aynı ad) + tutar + kalem; toplam değişmez; (i) kuralı", async () => {
    const user = userEvent.setup();
    kuralDisiIle({
      olasi: { tutar_try: 2400000, kalem: 7 },
      basis: { ...KURAL_DISI.basis, not: "olası teklifli kalem kural dışı sayılmaz; olasi ayrı" },
    });
    renderApp("/yonetici");
    const kd = await screen.findByTestId("yg-kart-kural-disi");
    const o = await within(kd).findByTestId("yg-olasi");
    expect(o).toHaveTextContent("olası teklif (ne teklifli ne teklifsiz)");
    expect(o).toHaveTextContent(/2,4 Mn TL · 7 kalem/);
    expect(o).toHaveTextContent(/aynı ürüne teklif var ama siparişe bağlı değil; kural dışına sayılmaz/);
    expect(within(kd).getByTestId("yg-sayi")).toHaveTextContent("1,6");
    await user.click(within(o).getByRole("button", { name: /Olası teklif: kural/ }));
    const panel = await screen.findByRole("dialog");
    expect(panel).toHaveTextContent("olası teklifli kalem kural dışı sayılmaz");
  });

  it("olası teklif yokken (alan yok / 0 kalem): satır çizilmez, 0 yazılmaz", async () => {
    kuralDisiIle({ olasi: { tutar_try: 0, kalem: 0 } });
    renderApp("/yonetici");
    const kd = await screen.findByTestId("yg-kart-kural-disi");
    await within(kd).findByTestId("yg-sayi");
    expect(within(kd).queryByTestId("yg-olasi")).toBeNull();
    expect(kd.textContent).not.toMatch(/olası teklif/i);
  });

  it("olası teklif alanı hiç yoksa (eski sunucu) satır yok", async () => {
    sunucu(me());
    renderApp("/yonetici");
    const kd = await screen.findByTestId("yg-kart-kural-disi");
    await within(kd).findByTestId("yg-sayi");
    expect(within(kd).queryByTestId("yg-olasi")).toBeNull();
  });

  it('pazarlık kartı: seçim adrese yazılır; uçta olmayan alan "veri yok"', async () => {
    const user = userEvent.setup();
    sunucu(me());
    renderApp("/yonetici/pazarlik?tedarikci=45");
    const k = await screen.findByTestId("pazarlik-karti");
    await waitFor(() => expect(k).toHaveTextContent("Deneme Tedarik Ltd."));
    expect(within(k).getAllByText("veri yok").length).toBeGreaterThan(0);
    expect(
      within(k).getByRole("button", { name: /PDF/ }), // Mesaj 40 (Tur 52b): Yazdır + PDF → tek PDF eylemi
    ).toBeInTheDocument();
    await user.click(
      within(k).getByRole("combobox", { name: /Tedarikçi seç/ }),
    );
    await user.click(
      await screen.findByRole("option", { name: /Örnek Ambalaj/ }),
    );
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("tedarikci=46"),
    );
  });

  it('kategori paneli: harcama, tedarikçi sayısı, HHI; tasarruf yoksa "veri yok"', async () => {
    sunucu(me());
    renderApp("/yonetici/kategori?kategori=8");
    const k = await screen.findByTestId("kategori-paneli");
    await waitFor(() => expect(k).toHaveTextContent("Ambalaj"));
    expect(k).toHaveTextContent("5.555,6");
    expect(within(k).getAllByText("veri yok").length).toBeGreaterThan(0);
  });
});

// ── Ayarlar › Yetki profilleri › Gizli ekranlar ──────────────────────────────────────────────────────────────────
const KATALOG = {
  ekranlar: [
    ...[
      ["ozet", "Özet", "İzle"],
      ["bulgular", "Bulgular", "İzle"],
      ["risk", "Risk", "İzle"],
      ["siparisler", "Siparişler", "Kayıtlar"],
      ["tedarikciler", "Tedarikçiler", "Kayıtlar"],
      ["urunler", "Ürünler", "Kayıtlar"],
      ["teklifler", "Teklifler", "Kayıtlar"],
      ["analizler", "Analizler", "Analiz"],
      ["ekip", "Ekip", "Analiz"],
      ["raporlar", "Raporlar", "Analiz"],
      ["iceri_aktar", "İçeri aktar", "Yönetim"],
      ["ayarlar", "Ayarlar", "Yönetim"],
    ].map(([anahtar, ad, grup]) => ({
      anahtar,
      ad,
      grup,
      yalniz_yonetici: grup === "Yönetim",
    })),
    {
      anahtar: "yonetici",
      ad: "Yönetici Göstergeleri",
      grup: "Yönetim",
      yalniz_yonetici: false,
    },
  ],
  ozel_anahtarlar: [
    {
      anahtar: "ekip.kisi",
      ad: "Kişi bazlı veriyi görebilir",
      bagli_ekran: "ekip",
      grup: null,
    },
    {
      anahtar: "export.excel",
      ad: "Excel’e aktarma",
      bagli_ekran: null,
      grup: "Diğer",
    },
  ],
  ekran_toplam: 13,
  siparis_tipi_alani: "evrak_tipi",
};
function profil(o: Record<string, unknown>) {
  return {
    aciklama: null,
    tur: "normal",
    yerlesik: null,
    yonetici: false,
    duzenlenebilir: true,
    silinebilir: true,
    kullanici_sayisi: 0,
    kullanicilar: [],
    tum_firmalar: true,
    firmalar: [],
    tum_siparis_tipleri: true,
    siparis_tipleri: [],
    kurallar: [],
    ekranlar: ["ozet"],
    ozel_anahtarlar: [],
    ekran_sayisi: 1,
    ekran_toplam: 12, // Tur 37-L: sunucu gizli ekranı saymaz
    olusturma: "2026-10-01 10:00:00",
    ...o,
  };
}
const TUM = [...VERI_EKRANLARI, "iceri_aktar", "ayarlar", "yonetici"];
const PROFILLER = {
  ekran_toplam: 12,
  profiller: [
    profil({
      id: 1,
      ad: "Yönetici",
      tur: "yerlesik",
      yerlesik: "yonetici",
      yonetici: true,
      duzenlenebilir: false,
      silinebilir: false,
      kullanici_sayisi: 1,
      kullanicilar: ["admin"],
      ekranlar: TUM,
      ekran_sayisi: 12,
    }),
    profil({
      id: 2,
      ad: "İzleyici",
      tur: "yerlesik",
      yerlesik: "izleyici",
      duzenlenebilir: false,
      silinebilir: false,
      ekranlar: VERI_EKRANLARI,
      ekran_sayisi: 10,
    }),
    profil({
      id: 4,
      ad: "Deneme satınalma",
      silinebilir: false,
      kullanici_sayisi: 2,
      kullanicilar: ["deneme", "ornek"],
      ekranlar: ["ozet", "siparisler"],
      ekran_sayisi: 2,
    }),
    profil({
      id: 6,
      ad: "Göz profil",
      kullanici_sayisi: 1,
      kullanicilar: ["goz"],
      ekranlar: ["ozet", "yonetici"],
      ekran_sayisi: 1,
    }),
  ],
};
const ONIZLEME_SONUC = {
  siparis_sayisi: 1,
  tum_siparis: 1,
  firmalar: "tum",
  siparis_tipleri: "tum",
  tip_sayilari: [],
  ek_kurallar: [],
  ekran_sayisi: 0,
  ekran_toplam: 13,
  basis: {},
};

function ayarSunucu(ek?: Handler) {
  return sunucu(me(), (url, init) => {
    const r = ek?.(url, init);
    if (r) return r;
    const p = url.pathname;
    if (p === "/api/auth/profiller" && init.method === "GET")
      return { status: 200, body: PROFILLER };
    if (p === "/api/auth/ekranlar") return { status: 200, body: KATALOG };
    if (p === "/api/auth/profiller/kapsam-onizleme")
      return { status: 200, body: ONIZLEME_SONUC };
    if (p === "/api/auth/veri-yetkisi/alanlar")
      return { status: 200, body: { total: 0, fields: [] } };
    if (p === "/api/auth/users") return { status: 200, body: [] };
    return undefined;
  });
}

async function duzenleyici(
  user: ReturnType<typeof userEvent.setup>,
  ad: string,
) {
  renderApp("/ayarlar?bolum=yetki-profilleri");
  const tablo = await screen.findByRole("grid", { name: "Roller" });
  await user.click(within(tablo).getByRole("button", { name: ad }));
  return screen.findByTestId("profil-duzenleyici");
}

describe("Yetki profilleri › Gizli ekranlar", () => {
  it("liste: ekran sayısı gizli ekranı saymaz (… / 12)", async () => {
    ayarSunucu();
    renderApp("/ayarlar?bolum=yetki-profilleri");
    const tablo = await screen.findByRole("grid", {
      name: "Roller",
    });
    const satir = within(tablo)
      .getByRole("button", { name: "Yönetici" })
      .closest("[role=row]") as HTMLElement;
    expect(satir).toHaveTextContent("12 / 12");
    const goz = within(tablo)
      .getByRole("button", { name: "Göz profil" })
      .closest("[role=row]") as HTMLElement;
    expect(goz).toHaveTextContent("1 / 12");
  });

  it("Yönetici: açık + kilitli · İzleyici: kapalı + kilitli", async () => {
    const user = userEvent.setup();
    ayarSunucu();
    let d = await duzenleyici(user, "Yönetici");
    let blok = within(d).getByTestId("gizli-ekranlar");
    let anahtar = within(blok).getByRole("checkbox", {
      name: /Yönetici Göstergeleri/,
    });
    expect(anahtar).toBeChecked();
    expect(anahtar).toBeDisabled();
    expect(within(d).getByTestId("ekran-sayaci")).toHaveTextContent(
      "12 / 12 ekran",
    );
    await user.click(
      within(d).getByRole("button", { name: "Roller" }),
    );
    await user.click(
      within(
        await screen.findByRole("grid", { name: "Roller" }),
      ).getByRole("button", { name: "İzleyici" }),
    );
    d = await screen.findByTestId("profil-duzenleyici");
    blok = within(d).getByTestId("gizli-ekranlar");
    anahtar = within(blok).getByRole("checkbox", {
      name: /Yönetici Göstergeleri/,
    });
    expect(anahtar).not.toBeChecked();
    expect(anahtar).toBeDisabled();
  });

  it('başka profilde açarken bir kez onay: kimler görecek ad ad + "ekranda alıcı ve onaylayan adları var"; kayıt gövdesinde', async () => {
    const user = userEvent.setup();
    const { calls } = ayarSunucu((url, init) =>
      url.pathname === "/api/auth/profiller/4" && init.method === "PUT"
        ? { status: 200, body: { ok: true } }
        : undefined,
    );
    const d = await duzenleyici(user, "Deneme satınalma");
    // "Yönetim" grubunda gizli ekran yok; sayaç gizliyi saymaz
    expect(within(d).getByTestId("ekran-sayaci")).toHaveTextContent(
      "2 / 12 ekran",
    );
    await user.click(within(d).getByRole("button", { name: "Tümünü aç" }));
    expect(within(d).getByTestId("ekran-sayaci")).toHaveTextContent(
      "10 / 12 ekran",
    );
    const blok = within(d).getByTestId("gizli-ekranlar");
    const anahtar = within(blok).getByRole("checkbox", {
      name: /Yönetici Göstergeleri/,
    });
    expect(anahtar).not.toBeChecked();
    expect(blok).toHaveTextContent("kimse görmez");
    // vazgeç → kapalı kalır
    await user.click(anahtar);
    let dlg = await screen.findByRole("dialog");
    expect(dlg).toHaveTextContent("deneme");
    expect(dlg).toHaveTextContent("ornek");
    expect(dlg).toHaveTextContent("ekranda alıcı ve onaylayan adları var");
    await user.click(within(dlg).getByRole("button", { name: "Vazgeç" }));
    expect(anahtar).not.toBeChecked();
    // onay → açık; sayaç değişmez
    await user.click(anahtar);
    dlg = await screen.findByRole("dialog");
    await user.click(within(dlg).getByRole("button", { name: "Aç" }));
    expect(anahtar).toBeChecked();
    expect(within(d).getByTestId("ekran-sayaci")).toHaveTextContent(
      "10 / 12 ekran",
    );
    // kapatıp yeniden açmak artık sormaz (bir kez)
    await user.click(anahtar);
    await user.click(anahtar);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(anahtar).toBeChecked();
    await user.click(within(d).getByRole("button", { name: /^Kaydet/ }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) => c.method === "PUT" && c.path === "/api/auth/profiller/4",
        ),
      ).toBe(true),
    );
    const put = calls.find(
      (c) => c.method === "PUT" && c.path === "/api/auth/profiller/4",
    )!;
    expect((put.body as { ekranlar: string[] }).ekranlar).toContain("yonetici");
  });

  it("toplu düğmeler (Tümünü aç, hazır ayarlar) gizli ekranı açmaz da kapatmaz; yanında bunu söyleyen ipucu var (Tur 37-M)", async () => {
    const user = userEvent.setup();
    ayarSunucu(() => undefined);
    const d = await duzenleyici(user, "Deneme satınalma");
    const blok = within(d).getByTestId("gizli-ekranlar");
    const anahtar = within(blok).getByRole("checkbox", { name: /Yönetici Göstergeleri/ });
    // kapalıyken: hiçbir toplu düğme açmaz
    for (const ad of ["Tümünü aç", "Yalnız özet ve siparişler", "Yalnız KPI ekranları"]) {
      await user.click(within(d).getByRole("button", { name: ad }));
      expect(anahtar).not.toBeChecked();
    }
    // kendi anahtarıyla, onayla açılır
    await user.click(anahtar);
    const dlg = await screen.findByRole("dialog");
    await user.click(within(dlg).getByRole("button", { name: "Aç" }));
    expect(anahtar).toBeChecked();
    // açıkken: hiçbir toplu düğme kapatmaz
    for (const ad of ["Yalnız özet ve siparişler", "Yalnız KPI ekranları", "Tümünü aç"]) {
      await user.click(within(d).getByRole("button", { name: ad }));
      expect(anahtar).toBeChecked();
    }
    // ipucu: toplu düğmelerin yanında
    const ipucu = within(d).getByRole("button", { name: "Hazır ayarlar: gizli ekran" });
    await user.click(ipucu);
    expect(await screen.findByText(/gizli ekranı açmaz ve kapatmaz/)).toBeInTheDocument();
  });
});

describe("Kapalı kullanıcıya sızma yok", () => {
  it("MeContext ile: gizli ekran kapalıyken ekranAcik false", () => {
    const m = parseMe(IZLEYICI_ME);
    render(
      <MeContext.Provider value={m}>
        <span>{String(ekranAcik(m, "yonetici"))}</span>
      </MeContext.Provider>,
    );
    expect(screen.getByText("false")).toBeInTheDocument();
  });
});

/**
 * Tur 37-J2 (denetim 37-J KABUL-DEĞİL): "yokluk" kabuğun TAMAMINDA ölçülür — yalnız section/main değil. Yetkisiz
 * kullanıcıda /yonetici ile /olmayan-bir-adres için TÜM body (metin + başlık/aria/title öznitelikleri + belge başlığı)
 * birebir aynı; masaüstünde VE telefonda (≤767: üst çubuk sayfa adı, ≤1023: alt çubuğun 5. sekmesi). Geri ipucu
 * gizli ekranın adını söylemez. Yerel kayıtlar (denk-yonetici-son-*) kullanıcı değişince silinir.
 */
const telefonEkrani = (telefon: boolean) =>
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: telefon
      ? q === "(max-width: 767px)" ||
        q === "(max-width: 1023px)" ||
        q === "(max-width: 1279px)"
      : false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));

/** Kabuğun tam izi: konum sondası dışındaki body metni + görünürlüğü/erişilebilirliği taşıyan öznitelikler + başlık. */
function kabukIzi(): string {
  const kopya = document.body.cloneNode(true) as HTMLElement;
  kopya.querySelectorAll('[data-testid="location"]').forEach((e) => e.remove());
  const oz: string[] = [];
  kopya.querySelectorAll("*").forEach((e) => {
    for (const a of ["aria-label", "aria-current", "title", "class"]) {
      const v = e.getAttribute(a);
      if (v !== null) oz.push(`${e.tagName}[${a}=${v}]`);
    }
  });
  return [document.title, kopya.textContent ?? "", ...oz].join("\n");
}

async function izAl(yol: string, ek?: Handler): Promise<string> {
  sunucu(IZLEYICI_ME, ek);
  const r = renderApp(yol);
  await screen.findByRole("heading", { name: "Sayfa bulunamadı" });
  await new Promise((res) => setTimeout(res, 30));
  const iz = kabukIzi();
  r.unmount();
  return iz;
}

describe("Yokluk kabuğun tamamında (Tur 37-J2)", () => {
  it.each([
    ["masaüstü", false],
    ["telefon", true],
  ] as const)(
    "%s: yetkisiz /yonetici ile /olmayan-bir-adres TÜM body + başlık/aria aynı; 'yönetici göster' geçmez",
    async (_ad, telefon) => {
      telefonEkrani(telefon);
      const gizli = await izAl("/yonetici");
      const bilinmeyen = await izAl("/olmayan-bir-adres");
      expect(gizli.toLocaleLowerCase("tr")).not.toContain("yönetici göster");
      expect(gizli).toBe(bilinmeyen);
    },
  );

  it("alt sayfa (/yonetici/pazarlik) da bilinmeyen alt adresle aynı", async () => {
    telefonEkrani(true);
    const gizli = await izAl("/yonetici/pazarlik?tedarikci=45");
    const bilinmeyen = await izAl("/olmayan-bir-adres/pazarlik?tedarikci=45");
    expect(gizli).toBe(bilinmeyen);
  });

  it("alt sayfa (/yonetici/kategori) da bilinmeyen alt adresle aynı (Tur 37-O)", async () => {
    for (const telefon of [false, true]) {
      telefonEkrani(telefon);
      const gizli = await izAl("/yonetici/kategori?kategori=8");
      const bilinmeyen = await izAl("/olmayan-bir-adres/kategori?kategori=8");
      expect(gizli.toLocaleLowerCase("tr")).not.toContain("yönetici göster");
      expect(gizli).toBe(bilinmeyen);
    }
  });

  /**
   * Tur 37-O (denetim 37-J-2 DÜŞÜK): süzgeç ETKİNKEN de aynı. Shell'in `gizliKapali` kapısı kalkarsa yetkisiz /yonetici
   * veri ekranı sayılır, SuzgecKapsami sarılır ve şerit ("… süzgeç bu kapsamda yok") yalnız orada çıkar — bu test
   * onu yakalar. Süzgeç: bilinen alan (geçerli) + bilinmeyen alan (uygulanmayan) + bozuk biçim; firma + yıl da adreste.
   */
  const SUZGECLI = "f=durum:acik&f=alan:yok_alan:x&f=bozuk&firma=1&yil=2025";
  const suzgecUclari: Handler = (url) => {
    if (url.pathname === "/api/filters/fields")
      return {
        status: 200,
        body: {
          fields: [{ field: "durum", label: "Durum", group: "taninan" }],
          hidden_empty: [],
        },
      };
    if (url.pathname === "/api/filters/count")
      return { status: 200, body: { orders: 36, filters: [], without: [] } };
    return undefined;
  };
  it.each([
    ["masaüstü", false],
    ["telefon", true],
  ] as const)(
    "%s: süzgeç etkinken (f/firma/yıl) yetkisiz /yonetici, /yonetici/pazarlik, /yonetici/kategori bilinmeyen adresle aynı",
    async (_ad, telefon) => {
      telefonEkrani(telefon);
      for (const [gizliYol, bilinmeyenYol] of [
        ["/yonetici", "/olmayan-bir-adres"],
        ["/yonetici/pazarlik", "/olmayan-bir-adres/pazarlik"],
        ["/yonetici/kategori", "/olmayan-bir-adres/kategori"],
      ] as const) {
        const gizli = await izAl(`${gizliYol}?${SUZGECLI}`, suzgecUclari);
        const bilinmeyen = await izAl(
          `${bilinmeyenYol}?${SUZGECLI}`,
          suzgecUclari,
        );
        expect(gizli.toLocaleLowerCase("tr")).not.toContain("yönetici göster");
        expect(gizli).not.toMatch(/\d+ süzgeç bu kapsamda yok, uygulanmadı/);
        expect(gizli).toBe(bilinmeyen);
      }
    },
  );

  it("Geri ipucu: yetkisizde gizli ekrandan çıkınca 'Önceki ekrana dön' (bilinmeyen adresle aynı)", async () => {
    const ipucu = async (yol: string) => {
      geriGecmisiniSifirla();
      sunucu(IZLEYICI_ME);
      const r = renderApp(yol);
      await screen.findByRole("heading", { name: "Sayfa bulunamadı" });
      const nav = await screen.findByRole("navigation", {
        name: "Ana gezinme",
      });
      fireEvent.click(within(nav).getByRole("link", { name: "Özet" }));
      await waitFor(() =>
        expect(screen.getByTestId("geri")).not.toBeDisabled(),
      );
      const t = screen.getByTestId("geri").getAttribute("title") ?? "";
      r.unmount();
      return t;
    };
    const gizli = await ipucu("/yonetici");
    expect(gizli.toLocaleLowerCase("tr")).not.toContain("yönetici");
    expect(gizli).toBe(await ipucu("/olmayan-bir-adres"));
    expect(gizli).toBe("Önceki ekrana dön (Alt ←)");
  });

  it("Geri ipucu: ekran AÇIK profilde adıyla", () => {
    const yon = parseMe(me());
    expect(
      geriIpucu(
        { key: "a", pathname: "/yonetici", search: "" },
        { pathname: "/ozet", search: "" },
        yon,
      ),
    ).toBe("Yönetici Göstergeleri'ne dön");
    expect(
      geriIpucu(
        { key: "a", pathname: "/yonetici", search: "" },
        { pathname: "/ozet", search: "" },
        parseMe(IZLEYICI_ME),
      ),
    ).toBe("Önceki ekrana dön");
  });

  it("yerel kayıtlar: denk-yonetici-son-* kullanıcı değişince/çıkışta silinir (Tur 33-B)", () => {
    localStorage.setItem("denk-yonetici-son-tedarikci", "[45]");
    localStorage.setItem("denk-yonetici-son-kategori", "8");
    localStorage.setItem("denk-baska-ayar", "x");
    yerelKullaniciVerisiniSil();
    expect(localStorage.getItem("denk-yonetici-son-tedarikci")).toBeNull();
    expect(localStorage.getItem("denk-yonetici-son-kategori")).toBeNull();
    expect(localStorage.getItem("denk-baska-ayar")).toBe("x");
    localStorage.removeItem("denk-baska-ayar");
  });
});

describe("Ekran sayısı gizliyi ADIYLA düşer (Tur 37-J2 şüphe)", () => {
  const kat = (gizliDahil: boolean): Katalog => ({
    ekranlar: [...VERI_EKRANLARI, "iceri_aktar", "ayarlar", ...(gizliDahil ? ["yonetici"] : [])].map((a) => ({
      anahtar: a,
      ad: a,
      grup: "x",
      yalnizYonetici: false,
    })),
    ozel: [],
    toplam: gizliDahil ? 13 : 12,
    tipAlani: "evrak_tipi",
    // Tur 53 P2: Katalog tipine devir + sipariş kapsamı alanları eklendi (bu testte kullanılmaz)
    devir: [],
    devirKosul: null,
    siparisKapsamlari: [],
    tesisBoyutAcik: false,
  });
  it("sunucu toplamı gizliyi saysa da (13) saymasa da (12) görünür toplam 12; katalog yoksa yazılmaz", () => {
    expect(gorunurEkranToplami(kat(true))).toBe(12);
    expect(gorunurEkranToplami(kat(false))).toBe(12);
    expect(gorunurEkranToplami(null)).toBeNull();
  });
  it("profil sayısı sunucu sayısından değil adlardan", () => {
    const ekranlar = [...VERI_EKRANLARI, "iceri_aktar", "ayarlar", "yonetici"];
    expect(gorunurEkranSayisi({ ekranlar, ekranSayisi: 13 })).toBe(12);
    expect(gorunurEkranSayisi({ ekranlar, ekranSayisi: 12 })).toBe(12);
  });
});


describe("Z5 · Yönetici göreli tarih veri tarihine göre", () => {
  it("birleştirme satırının siparişleri: \"Son 30 gün\" yanıtın reference_date'ine göre (bugüne göre değil)", async () => {
    const user = userEvent.setup();
    sunucu(me(), (url) =>
      url.pathname === "/api/yonetici/birlestirme"
        ? { status: 200, body: { ...BIRLESTIRME, reference_date: "2024-12-15" } }
        : undefined,
    );
    renderApp("/yonetici");
    const b = await screen.findByTestId("yg-kart-birlestirme");
    await user.click(await within(b).findByRole("button", { name: /Deneme Tedarik Ltd\. ayrıntı/ }));
    expect(within(b).getByText("PO-9002")).toBeInTheDocument();
    fireEvent.click(within(b).getAllByRole("button", { name: "Tarih filtresi" })[0]!);
    const pen = await screen.findByRole("dialog", { name: "Tarih filtresi" });
    fireEvent.click(within(pen).getByRole("button", { name: "Son 30 gün" }));
    fireEvent.click(within(pen).getByRole("button", { name: /^Uygula/ }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Tarih filtresi" })).toBeNull());
    expect(within(b).getByText("PO-9002")).toBeInTheDocument();
  });
});
