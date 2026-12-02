import { expect, test, type Locator, type Page } from '@playwright/test'

/**
 * Tur 63-A: ortak tabloda sütun genişliği tutamağı + başlıktan sürükle-taşı — bir LİSTE (Siparişler) ve bir ANALİZ tablosu
 * (Bulgular, FiltreliDataTable) aynı davranır: başlığı sürükleyince sütun yeri değişir (ilk sütun sabit), tutamakla
 * genişlik değişir; sayfa yeniden açılınca ikisi de kalır (liste sırası adreste, genişlik ve analiz sırası kişisel tercih).
 * Ortak e2e tohumu; hiçbir veri yazılmaz.
 */

const basliklar = (g: Locator): Locator => g.locator('.dui-table__row--head [role=columnheader][data-sutun]')
const sira = (g: Locator): Promise<string[]> => basliklar(g).evaluateAll((els) => els.map((e) => e.getAttribute('data-sutun') ?? ''))
const genislik = (g: Locator, key: string): Promise<number> =>
  g.locator(`.dui-table__row--head [role=columnheader][data-sutun="${key}"]`).evaluate((e) => e.getBoundingClientRect().width)

async function surukleVeGenislet(page: Page, g: Locator): Promise<{ yeni: string[]; key: string; w: number }> {
  const once = await sira(g)
  expect(once.length, 'en az 3 sütun').toBeGreaterThanOrEqual(3)
  // ilk sütun sabit: sürüklenemez
  await expect(basliklar(g).first()).not.toHaveAttribute('draggable', 'true')
  const kaynak = basliklar(g).nth(2)
  const hedef = basliklar(g).nth(1)
  const hb = (await hedef.boundingBox())!
  await kaynak.dragTo(hedef, { sourcePosition: { x: 6, y: 6 }, targetPosition: { x: 4, y: hb.height / 2 } })
  const beklenen = [once[0]!, once[2]!, once[1]!, ...once.slice(3)]
  await expect.poll(() => sira(g)).toEqual(beklenen)
  // liste sırası adrese yazılır → liste yeniden istenebilir; ölçüm yerleşim oturunca
  await page.waitForLoadState('networkidle')

  // genişlik tutamağı: 2. sütunun (artık once[2]) sağ kenarı +80 px
  const key = beklenen[1]!
  const w0 = await genislik(g, key)
  const tut = g.locator(`.dui-table__row--head [role=columnheader][data-sutun="${key}"] > .dui-table__resize`)
  const tb = (await tut.boundingBox())!
  // tutamak ORTASINDAN tutulur (kullanıcının çizgiyi tuttuğu yer; eski düzende hücre kenarına denk geliyordu ve tutmuyordu)
  const x0 = tb.x + tb.width / 2
  await page.mouse.move(x0, tb.y + tb.height / 2)
  await page.mouse.down()
  await page.mouse.move(x0 + 40, tb.y + tb.height / 2, { steps: 4 })
  await page.mouse.move(x0 + 80, tb.y + tb.height / 2, { steps: 4 })
  await page.mouse.up()
  await expect.poll(() => genislik(g, key)).toBeGreaterThan(w0 + 40)
  // tutamak sürüklemesi sütun sırasını değiştirmedi
  expect(await sira(g)).toEqual(beklenen)
  return { yeni: beklenen, key, w: await genislik(g, key) }
}

test('Liste (Siparişler): başlıktan sürükle → sıra adreste; tutamak genişliği yeniden açılınca kalır', async ({ page }) => {
  await page.goto('/app/siparisler')
  const g = page.getByRole('grid', { name: 'Sipariş listesi' })
  await expect(g).toBeVisible({ timeout: 20_000 })
  await expect.poll(() => basliklar(g).count()).toBeGreaterThanOrEqual(3)
  const { yeni, key, w } = await surukleVeGenislet(page, g)
  await expect.poll(() => new URL(page.url()).searchParams.get('sutunlar')).not.toBeNull()
  await page.reload()
  await expect(g).toBeVisible({ timeout: 20_000 })
  await expect.poll(() => sira(g)).toEqual(yeni)
  await expect.poll(async () => Math.abs((await genislik(g, key)) - w)).toBeLessThanOrEqual(2)
})

test('Analiz (Bulgular): tutamak var; sürükle → sıra; başka sayfaya gidip dönünce sıra ve genişlik kalır', async ({ page }) => {
  await page.goto('/app/bulgular')
  const g = page.getByRole('grid', { name: 'Bulgular', exact: true })
  await expect(g).toBeVisible({ timeout: 20_000 })
  await expect.poll(() => basliklar(g).count()).toBeGreaterThanOrEqual(3)
  await expect(g.locator('.dui-table__row--head .dui-table__resize').first()).toBeVisible()
  const { yeni, key, w } = await surukleVeGenislet(page, g)
  await page.goto('/app/siparisler')
  await expect(page.getByRole('grid', { name: 'Sipariş listesi' })).toBeVisible({ timeout: 20_000 })
  await page.goto('/app/bulgular')
  await expect(g).toBeVisible({ timeout: 20_000 })
  await expect.poll(() => sira(g)).toEqual(yeni)
  await expect.poll(async () => Math.abs((await genislik(g, key)) - w)).toBeLessThanOrEqual(2)
})

/** Tutamağın GERÇEKTEN tıklanabilen genişliği (px): kutusu boyunca yarım piksel adımla `elementFromPoint` tutamağı mı. */
async function tutulanGenislik(t: Locator): Promise<number> {
  return t.evaluate((el) => {
    const r = el.getBoundingClientRect()
    const y = r.top + r.height / 2
    let n = 0
    for (let x = r.left - 8; x <= r.right + 8; x += 0.5) if (document.elementFromPoint(x, y) === el) n++
    return n / 2
  })
}

test('Genişlik tutamağı: her başlıkta (sabit ilk, ara, son) tıklanabilir alan ≥ 8 px', async ({ page }) => {
  for (const [yol, ad] of [['/app/siparisler', 'Sipariş listesi'], ['/app/bulgular', 'Bulgular']] as const) {
    await page.goto(yol)
    const g = page.getByRole('grid', { name: ad, exact: true })
    await expect(g).toBeVisible({ timeout: 20_000 })
    const tut = g.locator('.dui-table__row--head .dui-table__resize')
    const n = await tut.count()
    expect(n).toBeGreaterThanOrEqual(3)
    for (const i of [0, 1, n - 1]) {
      await tut.nth(i).scrollIntoViewIfNeeded()
      expect(await tutulanGenislik(tut.nth(i)), `${ad} tutamak ${i}`).toBeGreaterThanOrEqual(8)
    }
  }
})
