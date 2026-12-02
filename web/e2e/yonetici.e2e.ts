import {
  expect,
  test,
  type APIRequestContext,
  type BrowserContext,
  type Page,
} from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { essiz, ortusmeler, yatayTasma, yerlesimOtursun } from "./yardimci";

/**
 * Tur 37-J (Mesaj 26): Yönetici Göstergeleri uçtan uca. Yönetici: menüde son grup "Yönetici", "g y" ekranı açar, 5 kart
 * (1–3 üst, 4–5 alt), yatay taşma yok; satırın çekmecesi sayfayla örtüşmez. İzleyici (yerleşik profil): menüde yok,
 * kısayol yok, adres → her bilinmeyen adresle AYNI "Sayfa bulunamadı"; sunucu ucu 403. Tohum UYDURMA, test içinde
 * kurulur/sökülür. YONETICI_EKRAN=<dizin> → ekran görüntüleri.
 */
const EKRAN = process.env.YONETICI_EKRAN;
// Tur 62-B (BORC B12): ad koşu kopyasına özgü — paralel/tekrar kopyalar birbirinin kullanıcı/profilini silmez.
const KULLANICI = `e2e-yg-izleyici-${essiz()}`;
const GECICI = "E2E-Gecici-Sifre-2026!yg";
const YENI = "E2E-Yeni-Sifre-2026!ygz";

async function ekran(p: Page, ad: string) {
  if (!EKRAN) return;
  mkdirSync(EKRAN, { recursive: true });
  await p.screenshot({ path: join(EKRAN, `37j-${ad}.png`), fullPage: true });
}

/** Kabuğun tam izi: belge başlığı + body'nin GÖRÜNÜR metni (innerText) + aria/title + class (görsel gizleme, ör. dui-shell--navtitle). */
async function kabukIzi(p: Page): Promise<string> {
  return p.evaluate(() => {
    const oz: string[] = [];
    document.body.querySelectorAll("*").forEach((e) => {
      for (const a of ["aria-label", "aria-current", "title", "class"]) {
        const v = e.getAttribute(a);
        if (v !== null) oz.push(`${e.tagName}[${a}=${v}]`);
      }
    });
    return [document.title, document.body.innerText, ...oz].join("\n");
  });
}

/**
 * Tur 37-O (denetim 37-J-2 ORTA): kabuktaki eşzamansız parçalar (Risk sayacı rozeti, Shell.tsx — /api/analytics/risk +
 * /uyum; süzgeç alanları/sayısı) iz alınmadan önce OTURUR: Risk ekranı açıksa iki yanıt beklenir, sonra ağ sakinliği
 * (networkidle), yerleşim, ve iz iki ardışık okumada aynı olana dek. Rozet MASKELENMEZ — sızıntı rozet üstünden de olabilir.
 */
async function kabukOturmusIz(
  p: Page,
  yol: string,
  riskAcik: boolean,
): Promise<string> {
  const uc = (yolAdi: string) =>
    p.waitForResponse((r) => new URL(r.url()).pathname === yolAdi);
  const yanitlar = riskAcik
    ? [uc("/api/analytics/risk"), uc("/api/analytics/uyum")]
    : [];
  await p.goto(yol);
  await expect(
    p.getByRole("heading", { name: "Sayfa bulunamadı" }),
  ).toBeAttached();
  await Promise.all(yanitlar);
  await p.waitForLoadState("networkidle");
  let once = "";
  for (let i = 0; i < 20; i++) {
    await yerlesimOtursun(p);
    const simdi = await kabukIzi(p);
    if (simdi === once) return simdi;
    once = simdi;
  }
  throw new Error(`kabuk izi oturmadı: ${yol}`);
}

/**
 * Tur 37-J2: yetkisiz oturumda /yonetici ile bilinmeyen adres TAZE sekmede (geri geçmişi boş) açılır; tüm iz aynı,
 * "yönetici göster" (büyük/küçük harf duyarsız) hiçbir yerde yok. Tur 37-O: alt sayfalar (pazarlık, kategori) ve
 * süzgeç ETKİNKEN (f + firma + yıl) aynı eşitlik.
 */
async function yoklukAyni(ctx: BrowserContext, ad: string) {
  const me = (await (await ctx.request.get("/api/auth/me")).json()) as {
    ekranlar?: string[];
  };
  const riskAcik = (me.ekranlar ?? []).includes("risk");
  const iz = async (yol: string) => {
    const p = await ctx.newPage();
    const r = await kabukOturmusIz(p, yol, riskAcik);
    if (yol === "/app/yonetici") await ekran(p, ad);
    await p.close();
    return r;
  };
  const SUZGEC = "?f=durum:acik&f=alan:yok_alan_37o:x&f=bozuk&yil=2025";
  for (const [gizliYol, bilinmeyenYol] of [
    ["/app/yonetici", "/app/olmayan-adres-37j"],
    [
      "/app/yonetici/pazarlik?tedarikci=1",
      "/app/olmayan-adres-37j/pazarlik?tedarikci=1",
    ],
    [
      "/app/yonetici/kategori?kategori=1",
      "/app/olmayan-adres-37j/kategori?kategori=1",
    ],
    [`/app/yonetici${SUZGEC}`, `/app/olmayan-adres-37j${SUZGEC}`],
  ] as const) {
    const bilinmeyen = await iz(bilinmeyenYol);
    const gizli = await iz(gizliYol);
    expect(gizli.toLocaleLowerCase("tr")).not.toContain("yönetici göster");
    expect(gizli).not.toMatch(/profilinize açık değil|ekran_kapali|yonetici/i);
    expect(gizli).not.toMatch(/\d+ süzgeç bu kapsamda yok, uygulanmadı/);
    expect(gizli, gizliYol).toBe(bilinmeyen);
  }
}

async function temizle(api: APIRequestContext) {
  const users = (await (await api.get("/api/auth/users")).json()) as {
    id: number;
    username: string;
  }[];
  for (const u of users.filter((x) => x.username === KULLANICI))
    await api.delete(`/api/auth/users/${u.id}`);
}

test("yönetici: menü + g y + 5 kart, yerleşim oturur, taşma yok", async ({
  page,
}) => {
  await page.goto("/app/ozet");
  const nav = page.getByRole("navigation", { name: "Ana gezinme" });
  // son grup "Yönetici" (dar çubukta grup düğmesi; açılınca tek öğe)
  const grup = nav.getByRole("button", { name: /^Yönetici/ });
  await expect(grup).toHaveCount(1);
  await grup.click();
  await expect(
    nav.getByRole("link", { name: /Yönetici Göstergeleri/ }),
  ).toHaveCount(1);
  await page.keyboard.press("Escape");
  await page.locator("body").click({ position: { x: 5, y: 300 } });
  await page.keyboard.press("g");
  await page.keyboard.press("y");
  await expect(page).toHaveURL(/\/app\/yonetici/);
  const sayfa = page.getByTestId("yonetici-sayfasi");
  await expect(sayfa).toBeVisible();
  for (const k of ["birlestirme", "kural-disi", "seri-onay"])
    await expect(
      page.getByTestId("yg-ust-sira").getByTestId(`yg-kart-${k}`),
    ).toBeVisible();
  for (const k of ["pazarlik", "kategori"])
    await expect(
      page.getByTestId("yg-alt-sira").getByTestId(`yg-kart-${k}`),
    ).toBeVisible();
  // yükleme bitsin: iskelet kalmasın
  await expect(sayfa.locator(".dui-skeleton")).toHaveCount(0, {
    timeout: 30_000,
  });
  await yerlesimOtursun(page);
  expect(await yatayTasma(page)).toBeLessThanOrEqual(0);
  // kartın üst sırada yan yana (1280+ genişlikte üç sütun)
  const kutular = await Promise.all(
    ["birlestirme", "kural-disi", "seri-onay"].map((k) =>
      page.getByTestId(`yg-kart-${k}`).boundingBox(),
    ),
  );
  expect(new Set(kutular.map((b) => Math.round(b!.y))).size).toBe(1);
  await ekran(page, "yonetici-1440");
  // Varlık bağlantısı → çekmece; çekmece sayfayla örtüşmez (37-E kuralı)
  const ent = sayfa.locator(".dui-entity").first();
  if ((await ent.count()) > 0) {
    await ent.click();
    await expect(page.locator(".dui-drawer").first()).toBeVisible();
    await yerlesimOtursun(page);
    const o = await ortusmeler(page);
    expect(o.hatalar).toEqual([]);
    await ekran(page, "yonetici-cekmece");
    await page.keyboard.press("Escape");
  }
  // pazarlık kartı sayfası açılır, seçim adreste
  const ac = page
    .getByTestId("yg-kart-pazarlik")
    .getByRole("link", { name: "Kartı aç" });
  if ((await ac.count()) > 0) {
    await ac.click();
    await expect(page).toHaveURL(/\/app\/yonetici\/pazarlik\?.*tedarikci=\d+/);
    await expect(page.getByTestId("pazarlik-karti")).toBeVisible();
    await expect(
      page.getByTestId("pazarlik-karti").locator(".dui-skeleton"),
    ).toHaveCount(0, { timeout: 30_000 });
    await yerlesimOtursun(page);
    expect(await yatayTasma(page)).toBeLessThanOrEqual(0);
    await ekran(page, "pazarlik-karti");
  }
});

/**
 * Tur 61-I: izleyici (yerleşik profil) e2e kullanıcısı. Masaüstü ve telefon eşitliği AYRI testlerdir — biri 16 soğuk sayfa
 * açılışı + iki izli bağlam kapanışıydı; süresi makine yüküyle doğrusal büyüdü (sakin ~18 sn, yüklü >60 sn), ürün işi aynı.
 */
async function izleyiciKur(api: APIRequestContext) {
  const p = (await (await api.get("/api/auth/profiller")).json()) as {
    profiller: { id: number; yerlesik: string | null; ekranlar: string[] }[];
  };
  const izleyici = p.profiller.find((x) => x.yerlesik === "izleyici")!;
  expect(izleyici.ekranlar).not.toContain("yonetici");
  const ur = await api.post("/api/auth/users", {
    data: {
      username: KULLANICI,
      password: GECICI,
      role: "viewer",
      profile_id: izleyici.id,
    },
  });
  expect(ur.status()).toBe(200);
}

test('izleyici: menüde/kısayolda yok; adres → bilinmeyen adresle aynı "Sayfa bulunamadı"; uç 403', async ({
  page,
  browser,
  baseURL,
}) => {
  const api = page.request;
  await temizle(api);
  try {
    await izleyiciKur(api);
    const ctx = await browser.newContext({
      baseURL,
      viewport: { width: 1440, height: 900 },
    });
    try {
      expect(
        (
          await ctx.request.post("/api/auth/login", {
            data: { username: KULLANICI, password: GECICI },
          })
        ).status(),
      ).toBe(200);
      expect(
        (
          await ctx.request.post("/api/auth/change-password", {
            data: { old_password: GECICI, new_password: YENI },
          })
        ).status(),
      ).toBe(200);
      const p2 = await ctx.newPage();
      await p2.goto("/app/ozet");
      const nav = p2.getByRole("navigation", { name: "Ana gezinme" });
      await expect(nav.getByRole("link", { name: "Özet" })).toBeVisible();
      // Kayıtlar grubu görünür: kademeye göre grup düğmesi (sık) ya da açık öğeleri (düz) — Tur 38 menü kararlılığı
      await expect(
        nav
          .getByRole("button", { name: "Kayıtlar" })
          .or(nav.getByRole("link", { name: "Siparişler", exact: true })), // "Açık siparişler" ayrı öğe
      ).toBeVisible();
      await expect(
        p2.getByRole("link", { name: /Yönetici Göstergeleri/ }),
      ).toHaveCount(0);
      await expect(nav.getByRole("button", { name: /^Yönetici/ })).toHaveCount(
        0,
      );
      await p2.locator("body").click({ position: { x: 5, y: 300 } });
      await p2.keyboard.press("g");
      await p2.keyboard.press("y");
      await p2.waitForTimeout(300);
      await expect(p2).toHaveURL(/\/app\/ozet/);
      // adres: bilinmeyen adresle AYNI sayfa — TÜM body (görünür metin + başlık/aria), masaüstü (Tur 37-J2)
      await p2.close();
      await yoklukAyni(ctx, "izleyici-bulunamadi");
      // Geri ipucu: gizli ekrandan çıkınca ekranın adı geçmez (bilinmeyen adresle aynı)
      const p3 = await ctx.newPage();
      await p3.goto("/app/yonetici");
      await expect(
        p3.getByRole("heading", { name: "Sayfa bulunamadı" }),
      ).toBeVisible();
      // uygulama içi geçiş: "g e" → Ekip (dar çubukta gruplar kapalı; kısayol her genişlikte aynı)
      await p3.locator("body").click({ position: { x: 5, y: 300 } });
      await p3.keyboard.press("g");
      await p3.keyboard.press("e");
      await expect(p3).toHaveURL(/\/app\/ekip/);
      await expect(p3.getByTestId("geri")).toHaveAttribute(
        "title",
        "Önceki ekrana dön (Alt ←)",
      );
      await p3.close();
      // sunucu da kapalı: 403
      expect(
        (await ctx.request.get("/api/yonetici/birlestirme")).status(),
      ).toBe(403);
    } finally {
      await ctx.close();
    }
  } finally {
    await temizle(api);
  }
});

test("izleyici telefon: adres → bilinmeyen adresle aynı \"Sayfa bulunamadı\" (üst çubuk + alt çubuk)", async ({
  page,
  browser,
  baseURL,
}) => {
  const api = page.request;
  await temizle(api);
  try {
    await izleyiciKur(api);
    // telefon (mobil ön ayar): üst çubuk sayfa adı + alt çubuğun 5. sekmesi dahil aynı
    const tel = await browser.newContext({
      baseURL,
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
    });
    try {
      expect(
        (
          await tel.request.post("/api/auth/login", {
            data: { username: KULLANICI, password: GECICI },
          })
        ).status(),
      ).toBe(200);
      expect(
        (
          await tel.request.post("/api/auth/change-password", {
            data: { old_password: GECICI, new_password: YENI },
          })
        ).status(),
      ).toBe(200);
      await yoklukAyni(tel, "izleyici-bulunamadi-telefon");
    } finally {
      await tel.close();
    }
  } finally {
    await temizle(api);
  }
});
