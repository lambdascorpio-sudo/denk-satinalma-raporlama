import { expect, test } from '@playwright/test'
import { cekmece } from './yardimci'

// Tur 33-A — kapsamlı arama: Ctrl K → etiketli çoklu terim → gruplu sonuç → çekmece; analiz araması → ekran. 1440×900.
test('Ctrl K → "tedarikci: …, urun: …" → tedarikçi + ilişkili sipariş → çekmece', async ({ page }) => {
  await page.goto('/app/ozet')
  // Tur 61-H: hazır koşulu KABUK — `main` oturum doğrulanırken AuthGate'in "Oturum doğrulanıyor…" ekranıyla da eşleşiyordu;
  // soğuk açılışta Ctrl K kabuk (ve dinleyicisi) hiç yokken basılıp kayboluyordu
  await expect(page.locator('.dui-shell')).toBeVisible()
  await page.keyboard.press('Control+k')
  await expect(page).toHaveURL(/\/app\/ara/)
  const kutu = page.getByTestId('ara-kutu')
  await expect(kutu).toBeFocused()
  await kutu.fill('tedarikci: tedarikci 01, urun: URUN 01')
  await expect(page.getByTestId('ara-cipler')).toContainText('tedarikci 01')
  await expect(page.getByTestId('ara-etiket')).toContainText('Ürün')
  const ted = page.getByTestId('ara-tedarikci')
  await expect(ted).toContainText('E2E Tedarikci 01')
  await expect(page.getByTestId('ara-siparis')).toContainText('E2E-SIP-0001')
  await expect(page.getByTestId('ara-urun')).toContainText('E2E Urun 01')
  await expect(page.getByTestId('ara-ekran')).toHaveCount(0)
  await ted.locator('button.dui-touchrow').first().click()
  await expect(cekmece(page)).toHaveCount(1)
  await expect(cekmece(page)).toContainText('E2E Tedarikci 01')
})

test('analiz araması → ekrana gider; Türkçe/ASCII aynı sonuç', async ({ page }) => {
  await page.goto('/app/ara')
  const kutu = page.getByTestId('ara-kutu')
  await kutu.fill('fıyat')
  const ekran = page.getByTestId('ara-ekran')
  await expect(ekran).toContainText('Fiyat')
  await ekran.locator('button.dui-touchrow', { hasText: 'Fiyat' }).first().click()
  await expect(page).toHaveURL(/\/app\/analizler\/fiyat/)
  await page.goto('/app/ara')
  await page.getByTestId('ara-kutu').fill('TEDARİKÇİ 02')
  await expect(page.getByTestId('ara-tedarikci')).toContainText('E2E Tedarikci 02')
})
