import { expect, test } from "@playwright/test";
import { yatayTasma } from "./yardimci";

// Tur 39 U2 — Ürünler tarih aralığı: adresteki bas/bit gerçek sunucuya gider, düğme "Dönem" yazar; veri dışı aralık
// boş liste verir (tüm dönem gösterilmez); seçici kutusu açıkken yatay taşma yok (masaüstü ve 390).
for (const g of [
  { ad: "1440", w: 1440, h: 900, telefon: false },
  { ad: "390", w: 390, h: 844, telefon: true },
])
  test.describe(g.ad, () => {
    test.use({
      viewport: { width: g.w, height: g.h },
      isMobile: g.telefon,
      hasTouch: g.telefon,
    });
    test(`Ürünler: aralık adresten sunucuya, dışı boş, kutu taşmaz @${g.ad}`, async ({
      page,
    }) => {
      const istek = page.waitForRequest(
        (r) =>
          r.url().includes("/api/products/") &&
          r.url().includes("bas=2000-01-01"),
      );
      await page.goto("/app/urunler?bas=2000-01-01&bit=2100-12-31");
      await istek;
      await expect(page.getByTestId("urun-donem-etiket").first()).toHaveText(
        "Dönem: 01.01.2000–31.12.2100",
      );
      const yanit = page.waitForResponse(
        (r) =>
          r.url().includes("/api/products/") &&
          r.url().includes("bas=1990-01-01"),
      );
      await page.goto("/app/urunler?bas=1990-01-01&bit=1990-12-31");
      const j = (await (await yanit).json()) as {
        total: number;
        basis: { period: { bas: string; bit: string } };
      };
      expect(j.total).toBe(0);
      expect(j.basis.period).toMatchObject({
        bas: "1990-01-01",
        bit: "1990-12-31",
      });
      await page
        .getByRole("button", { name: /Tarih aralığı/ })
        .first()
        .click();
      await expect(page.getByTestId("urun-donem").first()).toBeVisible();
      await expect.poll(() => yatayTasma(page), { timeout: 5_000 }).toBe(0);
    });
  });

// Tur 40 R2 — aralık seçiliyken satıra tıklanınca açılan ürün çekmecesi AYNI bas/bit ile hesaplar: satır tutarı =
// çekmece tutarı (gerçek sunucu); çekmece "Dönem: …" yazar; fiyat kartlarının ucu da aralıkla çağrılır.
test.describe("1440 çekmece", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test("Ürünler aralığı: çekmece aynı aralıkla, satır tutarı = çekmece tutarı; fiyat ucu aralıkla", async ({
    page,
  }) => {
    const liste = page.waitForResponse(
      async (r) =>
        r.url().includes("/api/products/") &&
        r.url().includes("bas=2000-01-01") &&
        r.status() === 200 &&
        ((await r.json()) as { data?: unknown[] }).data?.length !== 0,
    );
    const fiyat = page.waitForRequest(
      (r) => r.url().includes("/api/analiz/fiyat") && r.url().includes("bas=2000-01-01"),
    );
    await page.goto("/app/urunler?bas=2000-01-01&bit=2100-12-31");
    const j = (await (await liste).json()) as {
      data: { product_id: number; name: string; total_spend: number | null }[];
    };
    await fiyat;
    const satir = j.data.find((r) => r.name && r.total_spend !== null)!;
    expect(satir).toBeTruthy();
    const detay = page.waitForResponse(
      (r) => r.url().includes(`/api/analytics/product/${satir.product_id}?`) && r.url().includes("bas=2000-01-01"),
    );
    await page.getByRole("grid").first().getByText(satir.name, { exact: true }).first().click();
    const d = (await (await detay).json()) as { spend_by_year: { total_spend: number | null }[] };
    const toplam = d.spend_by_year.reduce((a, r) => a + (r.total_spend ?? 0), 0);
    expect(toplam).toBeCloseTo(satir.total_spend!, 2);
    const dlg = page.getByRole("dialog", { name: satir.name });
    await expect(dlg.getByTestId("cekmece-kapsam")).toContainText("Dönem: 01.01.2000–31.12.2100");
    await expect(dlg.getByTestId("cekmece-kapsam-farkli")).toHaveCount(0);
  });
});
