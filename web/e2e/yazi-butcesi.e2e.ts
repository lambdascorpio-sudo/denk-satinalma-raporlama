import { expect, test, type Page } from '@playwright/test'

/**
 * Tur 22-A (mesaj18 yazı bütçesi) — gerçek tarayıcıda: ana ekranlarda görünür yardımcı satır ≤3, tablo satırında 0;
 * (i) klavyeyle açılır/kapanır. Yardımcı satır = açıklama/dayanak/not sınıflı, görünür, 12 karakterden uzun metin
 * (kısa etiketler — birim, "yok", "termin yok" — sayılmaz); (i) paneli ve çekmece hariç.
 */
const YARDIMCI = [
  '.dui-card__sub', '.dui-sentence__rule', '.dui-ptable__sub', '.dui-facet__note', '.dui-metric__sub', '.dui-kpicard__ctx',
  '.dui-kpi__sub', '.dui-kpi__reason', '.dui-kpi__prev-label', '.dui-kpi__scope', '.dui-delta__note', '.dui-cellstack__sub',
  '.dui-insight__basis', '.dui-insight__help', '.dui-insight__sub', '.dui-ledger__sub', '.dui-hbar__note', '.dui-dbars__note',
  '.dui-dbars__sub', '.dui-heat__sub', '.dui-gtable__note', '.dui-gtable__caption', '.dui-stackrows__note', '.dui-timeline__note',
  '.dui-cmp__sub', '.dui-cmp__foot', '.dui-split__sub', '.dui-split__foot', '.dui-hatchpanel__sub', '.dui-scope__note',
  '.dui-empty-result__reason', '.dui-fig__sub', '.dui-sechead__sub', '.dui-finding__sentence--none',
].join(',')

async function yardimciSay(p: Page): Promise<{ ekran: string[]; satir: string[] }> {
  return p.evaluate((sel) => {
    const gor = (e: Element) => {
      if (e.closest('.dui-bilgi__panel') || e.closest('.dui-drawer')) return false
      const r = e.getBoundingClientRect()
      const t = (e.textContent ?? '').trim()
      return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden' && t.length > 12 && !e.classList.contains('dui-sr')
    }
    const hepsi = [...document.querySelectorAll(sel)].filter(gor)
    const ad = (e: Element) => `${e.className.split(' ')[0]}: ${(e.textContent ?? '').trim().slice(0, 50)}`
    return { ekran: hepsi.filter((e) => !e.closest('[role=row]')).map(ad), satir: hepsi.filter((e) => e.closest('[role=row]')).map(ad) }
  }, YARDIMCI)
}

for (const yol of ['ozet', 'tedarikciler', 'urunler', 'siparisler', 'analizler', 'analizler/fiyat', 'risk']) {
  test(`yazı bütçesi: /${yol} ekranında yardımcı satır ≤3, tablo satırında 0`, async ({ page }) => {
    await page.goto(`/app/${yol}`)
    await page.waitForLoadState('networkidle')
    await expect(page.locator('main, #dui-main').first()).toBeVisible()
    const s = await yardimciSay(page)
    expect(s.ekran.length, s.ekran.join(' | ')).toBeLessThanOrEqual(3)
    expect(s.satir, s.satir.join(' | ')).toEqual([])
  })
}

test('(i) klavye: Tab ile odak açar, Esc kapatır (odak düğmede), Enter sabitler', async ({ page }) => {
  await page.goto('/app/tedarikciler')
  await page.waitForLoadState('networkidle')
  const btn = page.locator('.dui-kpistrip .dui-bilgi__btn').first()
  await expect(btn).toBeVisible()
  await btn.focus()
  await expect(btn).toHaveAttribute('aria-expanded', 'true')
  const panelId = await btn.getAttribute('aria-controls')
  const panel = page.locator(`[id="${panelId}"]`)
  await expect(panel).toBeVisible()
  await expect(panel).toContainText('Esc kapatır')
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  await expect(btn).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(btn).toHaveAttribute('data-hal', 'sabit')
  await page.keyboard.press('Enter')
  await expect(btn).toHaveAttribute('aria-expanded', 'false')
})
