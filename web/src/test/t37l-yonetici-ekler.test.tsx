import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ADMIN, COMPANIES, mockServer, renderApp } from "./harness";

/**
 * Tur 37-L — Yönetici Göstergeleri: tasarımda olup uçta olmayan alanların bağlanması. Önceki yıla fark (kırmızı =
 * kötüleşen) · kişi bağlantısı yalnız sunucu kisi_id verdiyse · pazarlık ekleri (vade yalnız veri varsa) · kategori
 * ekleri (tek kaynak, OTIF, kaçan, 24 ay). Fixture UYDURMA (gerçek firma/kişi adı yok).
 */
afterEach(() => vi.unstubAllGlobals());

const EKRANLAR = ["ozet", "bulgular", "risk", "siparisler", "tedarikciler", "urunler", "teklifler", "analizler",
  "ekip", "raporlar", "iceri_aktar", "ayarlar", "yonetici"];
const ME = {
  ...ADMIN,
  firmalar: COMPANIES,
  tum_firmalar: true,
  profil: { id: 1, ad: "Yönetici", tur: "yerlesik", yonetici: true },
  ekranlar: EKRANLAR,
  ozel_anahtarlar: ["ekip.kisi"],
  kapsam: { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] },
  kapsam_kisitli: false,
  kapsam_surumu: "y1",
  yonetici_adlari: ["Uydurma Yonetici"],
  onizleme: null,
};

const egilim = (y: number, d: Record<string, number | null>) =>
  Array.from({ length: 12 }, (_, i) => {
    const ay = `${y}-${String(i + 1).padStart(2, "0")}`;
    return { ay, deger: ay in d ? d[ay] : null };
  });

const BIRLESTIRME = {
  status: "hesaplandi", reason: null, pencere_gun: 7, ayar: "yonetici_birlestirme_pencere_gun",
  grup: 3, siparis: 6, toplam_try: 900, aylik: [{ ay: "2025-03", grup: 3, siparis: 6, toplam_try: 900 }],
  egilim_12ay: egilim(2025, { "2025-03": 3, "2025-04": 0 }), egilim_olcut: "grup",
  onceki_yil: { year: 2024, deger: 1, siparis_toplam: 4 }, fark: { deger: 2, yon: "kotulesti" }, fark_olcut: "grup",
  rows: [{
    company_id: 3, company_name: "Üç A.Ş.", supplier_id: 45, supplier_name: "Deneme Tedarik Ltd.",
    baslangic: "2025-03-03", bitis: "2025-03-09", siparis: 2, toplam_try: 300, kur_yok_siparis: 0,
    alicilar: [{ ad: "Uydurma Alici", kisi_id: "abc123def456", kisi_rol: "satinalmaci" }],
    siparisler: [
      { order_id: 1, order_no: "PO-1", tarih: "2025-03-03", tutar_try: 100, alici: "Uydurma Alici", alici_kisi_id: "abc123def456" },
      { order_id: 2, order_no: "PO-2", tarih: "2025-03-05", tutar_try: 200, alici: "Uydurma Alici", alici_kisi_id: "abc123def456" },
    ],
  }],
  basis: { text: "kural", kural: "kural", siparis_toplam: 10 },
};
const KURAL_DISI = {
  status: "hesaplandi", reason: null, column: null,
  teklifsiz: { tutar_try: 100, kalem: 1 }, onaysiz: { tutar_try: 0, kalem: 0 }, ikisi_yok: { tutar_try: 0, kalem: 0 },
  toplam: { tutar_try: 100, kalem: 1, siparis: 1 }, pay_pct: 10, baglanamaz: { tutar_try: 0, kalem: 0 },
  aylik: [], egilim_12ay: egilim(2025, {}), onceki_yil: null, fark: null, fark_olcut: "pay_pct",
  rows: [{ order_id: 7, order_no: "PO-7", tarih: "2025-03-01", tutar_try: 100, company_id: 3, company_name: "Üç A.Ş.",
           supplier_id: 45, supplier_name: "Deneme Tedarik Ltd.", tur: "teklifsiz", kalem: 1,
           alici: "Uydurma Alici", alici_kisi_id: null }],
  basis: { text: "kural", kural: "kural" },
};
const SERI = {
  status: "hesaplandi", reason: null, column: null, dakika: 1, min_onay: 5,
  ayar: { dakika: "yonetici_seri_onay_dakika", min_onay: "yonetici_seri_onay_min_onay" },
  seri: 1, onay: 5, onaylayan: 1, siparis: 5, toplam_try: 500,
  aylik: [{ ay: "2025-03", seri: 1, onay: 5 }], egilim_12ay: egilim(2025, { "2025-03": 1 }),
  onceki_yil: { year: 2024, deger: 3, siparis_toplam: 9 }, fark: { deger: -2, yon: "iyilesti" }, fark_olcut: "seri",
  rows: [{ onaylayan: "Uydurma Onayci", onaylayan_kisi_id: null, kisi_rol: "onayci", company_id: 3,
           company_name: "Üç A.Ş.", baslangic: "2025-03-12 14:05", bitis: "2025-03-12 14:05", onay: 5,
           toplam_try: 500, kur_yok_siparis: 0, siparisler: [] }],
  basis: { text: "kural", kural: "kural", siparis_toplam: 5 },
};
const SECENEKLER = {
  tedarikciler: [{ id: 45, ad: "Deneme Tedarik Ltd.", tutar_try: 5000, kalem: 5 }],
  kategoriler: [{ id: 8, ad: "Ambalaj", ust_id: null }],
  basis: {},
};
const EKLER = {
  teslim_suresi_gun: 12.5, acik_gecikmis_siparis: 3, segment: "strategic",
  son_siparis: { order_id: 9, order_no: "PO-9", tarih: "2025-04-10" }, vade: null,
  kardes: {
    durum: "hesaplandi", neden: null, daha_ucuz_urun: 1, kural: "kardeş kuralı metni",
    rows: [{ product_id: 5, product_name: "Uydurma Koli", currency: "TRY", firma_id: 3, firma: "Üç A.Ş.",
             son_fiyat: 110, son_tarih: "2025-04-10", kardes_firma_id: 5, kardes_firma: "Beş Ltd.",
             kardes_tedarikci_id: 46, kardes_tedarikci: "Örnek Ambalaj", kardes_birim_fiyat: 80,
             kardes_tarih: "2025-02-10", fark_pct: 37.5, daha_ucuz: true }],
  },
};
const PAZARLIK = {
  tedarikci: { id: 45, ad: "Deneme Tedarik Ltd." },
  hacim: { toplam_try: 5000, yillik: [], aylik: [], firma_kirilimi: [], basis: {} },
  fiyat_endeksi: { status: "veri_yok", reason: "yok" },
  teslim: { scores: {}, karne: null, basis: null },
  cuzdan_payi: null, kardes: null, elenme_farki: null, sadakat: null,
  teklifler: { sayac: {}, ozet: {}, son: [], toplam: 0, kimlik: {} },
  ekler: EKLER,
  basis: {},
};
const KATEGORI = {
  status: "hesaplandi", reason: null,
  kategori: { id: 8, ad: "Ambalaj", ust_id: null, alt_kategori_sayisi: 0, agactaki_kategori: 1 },
  alt_kategoriler: [],
  harcama: { tutar_try: 3000, kalem: 3, kur_yok_kalem: 0, tutar_bos_kalem: 0 },
  tedarikci: {
    sayi: 1, tedarikcisiz_kalem: 0,
    liste: [{ supplier_id: 45, supplier_name: "Deneme Tedarik Ltd.", tutar_try: 3000, pay_pct: 100,
              tek_kaynak_urun: 4, otif_pct: 62.5, otif_kalem: 8 }],
  },
  hhi: { deger: 10000, esik: 2500, yogun: true, ayar: "analiz_hhi_yogun_esik" },
  fiyat_egilimi: { aylar: [], etiketler: [], endeks: null, kural: "sepet" },
  tasarruf: null,
  kacan_tasarruf: { durum: "hesaplandi", neden: null, tutar_try: 4321, kalem: 2, urun: 1, kur_yok: 0,
                    kural: "tasarruf bulucu" },
  aylik_24: { aylar: Array.from({ length: 24 }, (_, i) => ({ ay: `2024-${String((i % 12) + 1).padStart(2, "0")}`,
                                                              tutar_try: i < 20 ? null : 1000, kalem: 1 })),
              kural: "24 ay kuralı" },
  basis: { text: "kategori ağacı", kural: "kategori ağacı", kalem: 3, urun: 1 },
};

function sunucu(pazarlik: unknown = PAZARLIK) {
  return mockServer((url) => {
    const p = url.pathname;
    if (p === "/api/auth/me") return { status: 200, body: ME };
    if (p === "/api/analytics/companies") return { status: 200, body: COMPANIES };
    if (p === "/api/yonetici/birlestirme") return { status: 200, body: BIRLESTIRME };
    if (p === "/api/yonetici/kural-disi") return { status: 200, body: KURAL_DISI };
    if (p === "/api/yonetici/seri-onay") return { status: 200, body: SERI };
    if (p === "/api/yonetici/secenekler") return { status: 200, body: SECENEKLER };
    if (p === "/api/yonetici/pazarlik/45") return { status: 200, body: pazarlik };
    if (p === "/api/yonetici/kategori/8") return { status: 200, body: KATEGORI };
    return undefined;
  });
}

describe("Tur 37-L · davranış kartları", () => {
  it("önceki yıla fark: kötüleşen kırmızı, iyileşen yeşil; fark yoksa 'veri yok' ve renk yok", async () => {
    sunucu();
    renderApp("/yonetici?yil=2025");
    const b = await screen.findByTestId("yg-kart-birlestirme");
    const fb = await within(b).findByTestId("yg-fark");
    expect(fb.querySelector("[data-tone]")?.getAttribute("data-tone")).toBe("kotu");
    expect(fb).toHaveTextContent("+2 fırsat");
    expect(fb).toHaveTextContent("2024'e göre");
    const s = await screen.findByTestId("yg-kart-seri-onay");
    const fs = await within(s).findByTestId("yg-fark");
    expect(fs.querySelector("[data-tone]")?.getAttribute("data-tone")).toBe("iyi");
    const k = await screen.findByTestId("yg-kart-kural-disi");
    const fk = await within(k).findByTestId("yg-fark");
    expect(fk.querySelector("[data-tone]")).toBeNull();
    expect(fk).toHaveTextContent("2024'e fark: veri yok");
  });

  it("kişi bağlantısı: kisi_id varsa Ekip kişi çekmecesine gider; yoksa düz ad, bağlantı yok", async () => {
    const user = userEvent.setup();
    sunucu();
    renderApp("/yonetici?yil=2025");
    const s = await screen.findByTestId("yg-kart-seri-onay");
    await within(s).findByText("Uydurma Onayci");
    expect(within(s).queryByRole("button", { name: "Uydurma Onayci" })).toBeNull();
    expect(within(s).queryByRole("link", { name: "Uydurma Onayci" })).toBeNull();
    const k = await screen.findByTestId("yg-kart-kural-disi");
    const ka = await within(k).findByTestId("yg-alici");
    expect(ka).toHaveTextContent("Uydurma Alici");
    expect(within(ka).queryByRole("button")).toBeNull();
    const b = await screen.findByTestId("yg-kart-birlestirme");
    const ba = await within(b).findByTestId("yg-alici");
    await user.click(within(ba).getByText("Uydurma Alici"));
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/ekip?rol=satinalmaci&kisi=abc123def456"),
    );
  });
});

describe("Tur 37-L · pazarlık ve kategori ekleri", () => {
  it("pazarlık: teslim süresi, açık gecikmiş, son sipariş, kardeş birim fiyat + tedarikçi; vade yalnız veri varsa", async () => {
    sunucu();
    renderApp("/yonetici/pazarlik?tedarikci=45");
    const k = await screen.findByTestId("pazarlik-icerik");
    expect(k).toHaveTextContent("12,5");
    expect(k).toHaveTextContent("Açık gecikmiş");
    expect(k).toHaveTextContent("PO-9");
    expect(k).toHaveTextContent("Stratejik");
    expect(k).not.toHaveTextContent("Vade");
    const t = within(k).getByRole("grid", { name: "Kardeş firma fiyatları" });
    expect(t).toHaveTextContent("Beş Ltd.");
    expect(t).toHaveTextContent("Örnek Ambalaj");
    expect(t).toHaveTextContent("80,00 TRY");
    expect(t).toHaveTextContent("110,00 TRY");
    expect(k).toHaveTextContent("1 ürünü kardeş firmalar daha ucuza alıyor");
    // Tur 63-C: kapsam metni tedarikçi adının yanında (i) ipucunda
    fireEvent.click(within(k).getByRole("button", { name: "Kapsam: açıklama" }));
    expect(await screen.findByRole("dialog", { name: "Kapsam" })).toBeInTheDocument();
  });

  it("pazarlık: vade verisi varsa şeritte görünür", async () => {
    sunucu({ ...PAZARLIK, ekler: { ...EKLER, vade: { en_sik: "60 gün", siparis: 2, siparis_toplam: 3 } } });
    renderApp("/yonetici/pazarlik?tedarikci=45");
    const k = await screen.findByTestId("pazarlik-icerik");
    expect(k).toHaveTextContent("Vade");
    expect(k).toHaveTextContent("60 gün");
  });

  it("kategori: tek kaynak ürün + OTIF tedarikçi tablosunda, kaçan tasarruf, 24 ay aylık harcama", async () => {
    sunucu();
    renderApp("/yonetici/kategori?kategori=8");
    const k = await screen.findByTestId("kategori-icerik");
    const t = within(k).getByRole("grid", { name: "Kategorinin tedarikçileri" });
    const satir = within(t).getByText("Deneme Tedarik Ltd.").closest('[role="row"]')!;
    expect(satir).toHaveTextContent("4");
    expect(satir).toHaveTextContent("62,5");
    expect(k).toHaveTextContent("2 kalem · 1 ürün");
    expect(k).toHaveTextContent("Aylık harcama");
    expect(k).not.toHaveTextContent("bu uçta yok");
    // Tur 63-C: kapsam satırı görünür metinde değil, (i) ipucunda
    expect(k).not.toHaveTextContent("alt kategori dahil");
    fireEvent.click(within(k).getByRole("button", { name: "Kapsam: açıklama" }));
    expect(await screen.findByRole("dialog", { name: "Kapsam" })).toHaveTextContent("alt kategori dahil");
  });
});
