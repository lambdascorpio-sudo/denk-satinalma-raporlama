import { expect, test, type Locator, type Page } from '@playwright/test'
import { cekmece } from './yardimci'

// TARAMA-18D §4 · KAPI kararı: Ürünler'deki dokunmatik seçim deseni Siparişler/Tedarikçiler'de de (390×844, dokunmatik).
async function uzunBas(p: Page, l: Locator): Promise<void> {
  const k = await l.boundingBox()
  if (!k) throw new Error('öğe görünmüyor')
  await p.mouse.move(k.x + 60, k.y + k.height / 2)
  await p.mouse.down()
  await p.waitForTimeout(800)
  await p.mouse.up()
}

for (const s of [
  { ad: 'Siparişler', yol: '/app/siparisler' },
  { ad: 'Tedarikçiler', yol: '/app/tedarikciler' },
  { ad: 'Ürünler', yol: '/app/urunler' },
]) {
  test(`${s.ad}: uzun bas seçer, dokunuş ekler, çekmece açılmaz`, async ({ page }) => {
    await page.goto(s.yol)
    const kartli = page.locator('button.dui-touchrow')
    const tablo = page.locator('[role=grid] [role=row]:not(.dui-table__row--head)')
    await expect.poll(async () => (await kartli.count()) + (await tablo.count())).toBeGreaterThanOrEqual(3)
    const kart = (await kartli.count()) > 0
    const ogeler = kart ? kartli : tablo
    const secili = () => (kart ? page.locator('button.dui-touchrow[aria-pressed=true]') : page.locator('[role=grid] [role=row][aria-selected=true]')).count()
    await uzunBas(page, ogeler.nth(0))
    await expect.poll(secili).toBe(1)
    await ogeler.nth(1).tap({ position: { x: 60, y: 10 } })
    await ogeler.nth(2).tap({ position: { x: 60, y: 10 } })
    await expect.poll(secili).toBe(3)
    await expect(cekmece(page)).toHaveCount(0)
    await expect(page.locator('[data-testid=secim-cubugu]')).toBeVisible()
  })
}
