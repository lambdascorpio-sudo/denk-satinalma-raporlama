import { expect, type Locator, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

/** Ortak seçiciler ve yardımcılar (Tur 18E5). Seçiciler ui/ bileşenlerinin rol/aria/testid'lerinden. */
export const ADMIN = { kullanici: 'admin', sifre: 'E2E-Sifre-2026' }

export const izgara = (p: Page): Locator => p.locator('[role=grid]').first()
export const satirlar = (p: Page): Locator => p.locator('[role=grid] [role=row]:not(.dui-table__row--head)')
export const kutu = (p: Page, i: number): Locator => p.locator('[role=grid] button[aria-label="Satırı seç"]').nth(i)
export const cekmece = (p: Page): Locator => p.locator('.dui-drawer')
export const secimCubugu = (p: Page): Locator => p.locator('[data-testid=secim-cubugu]')

/** Sayfayı açar, tablonun en az `enAz` satırla çizilmesini bekler. */
export async function ac(p: Page, yol: string, enAz = 1): Promise<void> {
  await p.goto(yol)
  await expect(izgara(p)).toBeVisible()
  await expect.poll(() => satirlar(p).count()).toBeGreaterThanOrEqual(enAz)
}

/** Etkin satırın sırası (`.dui-table__row--active` kimliği `…-r<N>`), yoksa null. */
export async function etkin(p: Page): Promise<number | null> {
  return p.evaluate(() => {
    const a = document.querySelector('[role=grid] .dui-table__row--active')
    const m = a?.id.match(/-r(\d+)$/)
    return m ? Number(m[1]) : null
  })
}

/** Veri satırları (başlık ve ayrıntı satırı hariç) — ortak DataTable (`[role=grid]`), Tur 52–61'de elle tabloların yerine. */
export const veriSatirlari = (g: Locator): Locator => g.locator('[role=row]:not(.dui-table__row--head):not(.dui-table__ayrinti-satir)')

/**
 * Tur 56: masaüstünde Excel (ve menüye giden diğer eylemler) sayfanın "⋯" menüsünde — çubukta ayrı düğme yok. Öğeyi
 * (`secici`, ör. `[data-testid=siparis-excel]` ya da `[data-eylem=excel]`) taşıyan "⋯" açılır, öğe döner. Menüler
 * Esc ile değil düğmenin kendisiyle kapatılır (Esc tablodaki seçimi temizlerdi). Öğe çubuğun yerleşim etkisiyle menüye
 * konduğu için bulunana dek yeniden denenir.
 */
export async function menuOgesi(p: Page, secici: string, o: { kilitli?: boolean; kapsam?: Locator } = {}): Promise<Locator> {
  // `kapsam`: menü sayfanın değil bir pencerenin (ör. çekmece dışı pop-up kendi "⋯"ını çizer) — yalnız onun "⋯"ları
  const kok = o.kapsam ?? p.locator('body')
  const oge = kok.locator(`[role=menu] :is(${secici})`).first()
  await expect(async () => {
    if (await oge.isVisible()) return
    const tetik = kok.locator('button.dui-vmenu__trigger[aria-haspopup=menu]:visible')
    const n = await tetik.count()
    for (let i = 0; i < n; i++) {
      const t = tetik.nth(i)
      if ((await t.getAttribute('aria-expanded')) !== 'true') await t.click({ timeout: 3_000 })
      await expect(t).toHaveAttribute('aria-expanded', 'true', { timeout: 3_000 })
      if (await oge.isVisible()) return
      await t.click({ timeout: 3_000 })
    }
    throw new Error(`"⋯" menülerinde ${secici} yok`)
  }).toPass({ timeout: 15_000 })
  // yüklenirken kilitli öğe seçilince bir şey yapmaz — kilit kalkana dek beklenir (kalıcı kilit kırmızı kalır);
  // `kilitli: true` → kilit BEKLENEN durumdur (ör. boş tablo, kilitli sekme), öğe kilitli olmalı
  if (o.kilitli) await expect(oge).toHaveAttribute('aria-disabled', 'true')
  else await expect(oge).not.toHaveAttribute('aria-disabled', 'true')
  return oge
}

export const seciliSayisi = (p: Page): Promise<number> => p.locator('[role=grid] [role=row][aria-selected=true]').count()

/** Odaktaki öğe tablo (grid) ya da onun içinde mi. */
export async function odakTablodaMi(p: Page): Promise<boolean> {
  return p.evaluate(() => {
    const g = document.querySelector('[role=grid]')
    return !!g && (document.activeElement === g || g.contains(document.activeElement))
  })
}

/** Satır hücresine (seçim kutusundan uzak) tıklar. */
export async function satiraTikla(p: Page, i: number, modifiers?: ('Shift' | 'Control')[]): Promise<void> {
  await satirlar(p).nth(i).click({ position: { x: 220, y: 12 }, modifiers })
}

/** Klavyeyle ilk `n` satırı seçer (tablo odak → Home x j x …). */
export async function klavyeyleSec(p: Page, n: number): Promise<void> {
  await izgara(p).focus()
  await p.keyboard.press('Home')
  for (let i = 0; i < n; i++) {
    await p.keyboard.press('x')
    if (i < n - 1) await p.keyboard.press('j')
  }
  await expect.poll(() => seciliSayisi(p)).toBe(n)
}

/** Eylemin tetiklediği indirmeyi kaydeder; veri sayfasındaki (Dayanak dışı) satır sayısını (başlık hariç) döner. */
export async function indirVeSay(p: Page, eylem: () => Promise<unknown>, ad: string): Promise<number | 'XLSX-DEGIL'> {
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 30_000 }), eylem()])
  const yol = join(process.env.E2E_GECICI ?? '.', 'indir', `${ad}-${Date.now()}-${dl.suggestedFilename()}`)
  await dl.saveAs(yol)
  const cikti = execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'xlsx_say.py'), yol]).toString().trim()
  return cikti === 'XLSX-DEGIL' ? cikti : Number(cikti)
}

/** Yatay taşma (px): belge genişliği − görünür genişlik. */
export const yatayTasma = (p: Page): Promise<number> =>
  p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)

/**
 * Tur 36 SON — ölçümden önce yerleşimin OTURMASI: çekmece / yan panel / dock kutuları ve pencere genişliği art arda iki
 * animasyon karesinde birebir aynı olana dek bekler (en çok ~2 sn). Kök neden (DENETİM-36C #10): örtüşme ölçümü tek
 * seferlikti; URL'deki yeni çekmece işlenip yerleşim (`yanYerlesim`) uygulanmadan önceki ara karede ölçülünce
 * "sayfaya 8 px kaldı" gibi yalancı kırmızı veriyordu. Eşik değişmez — yalnız ara kare ölçülmez. Oturmazsa son
 * durum ölçülür (gerçek titreşim de kırmızı kalır).
 */
export async function yerlesimOtursun(p: Page, enCokKare = 120): Promise<void> {
  await p.evaluate(async (tavan) => {
    const imza = () =>
      [
        String(window.innerWidth),
        ...Array.from(document.querySelectorAll('.dui-drawer, .dui-dock, aside, [role=dialog]')).map((e) => {
          const b = e.getBoundingClientRect()
          return `${b.left},${b.top},${b.width},${b.height}`
        }),
      ].join('|')
    const kare = () => new Promise<void>((r) => requestAnimationFrame(() => r()))
    let once = imza()
    for (let i = 0; i < tavan; i++) {
      await kare()
      const simdi = imza()
      if (simdi === once) {
        await kare()
        if (imza() === simdi) return
      }
      once = imza()
    }
  }, enCokKare)
}

/**
 * Tur 34-A örtüşme detektörü: açık tüm çekmeceler (.dui-drawer) ve sayfanın ÜSTÜNE binen yan paneller (çekmece
 * yüzeyi dışında, pencere boyu position: fixed aside / dialog) ikişer ikişer kesişmez; çekmeceler pencerenin içinde ve sayfaya
 * ≥ `sayfaEnAz` px bırakır. Sayfa akışındaki sütunlar (ör. rapor oluşturucunun yan panelleri) sayfanın parçasıdır —
 * çekmece sayfanın sağını örttüğü gibi onları da örter; detektör bunları saymaz.
 */
export async function ortusmeler(p: Page, sayfaEnAz = 480): Promise<{ adet: number; hatalar: string[] }> {
  await yerlesimOtursun(p)
  return p.evaluate((enAz) => {
    const kutu = (e: Element) => {
      const b = e.getBoundingClientRect()
      const ad = (e.querySelector('h2')?.textContent ?? e.getAttribute('aria-label') ?? e.className).trim().slice(0, 40)
      return { ad, sol: b.left, sag: b.right, ust: b.top, alt: b.bottom }
    }
    const cekmeceler = Array.from(document.querySelectorAll('.dui-drawer')).map(kutu)
    const paneller = Array.from(document.querySelectorAll('aside, [role=dialog]'))
      .filter((e) => {
        if (e.closest('.dui-drawer-root') || getComputedStyle(e).position !== 'fixed') return false
        // yan panel = pencere boyu (üstten alta); üzerine gelince açılan bilgi balonu / ortadaki pop-up yan panel değildir
        const r = e.getBoundingClientRect()
        return r.width > 0 && r.top <= 1 && r.bottom >= window.innerHeight - 1
      })
      .map(kutu)
    const hepsi = [...cekmeceler, ...paneller]
    const hatalar: string[] = []
    for (let i = 0; i < hepsi.length; i++)
      for (let j = i + 1; j < hepsi.length; j++) {
        const a = hepsi[i]!
        const b = hepsi[j]!
        if (a.sol < b.sag - 0.5 && b.sol < a.sag - 0.5 && a.ust < b.alt - 0.5 && b.ust < a.alt - 0.5) hatalar.push(`${a.ad} × ${b.ad}`)
      }
    // Tur 35-A: dock (küçültülen çipler) hiçbir açık çekmecenin İÇERİĞİNİ (başlık + kayan gövde) örtmez. Çekmece yüzeyinin
    // dock'un altında kalan boş payı sayılmaz; gövde dock yüksekliği kadar alttan pay alır.
    const dock = document.querySelector('.dui-dock')
    if (dock) {
      const d = dock.getBoundingClientRect()
      for (const dr of Array.from(document.querySelectorAll('.dui-drawer'))) {
        const ad = kutu(dr).ad
        for (const ic of Array.from(dr.querySelectorAll('.dui-drawer__head, .dui-drawer__body'))) {
          const b = ic.getBoundingClientRect()
          if (b.width > 0 && d.left < b.right - 0.5 && b.left < d.right - 0.5 && d.top < b.bottom - 0.5 && b.top < d.bottom - 0.5)
            hatalar.push(`dock × ${ad} (${ic.className.includes('body') ? 'gövde' : 'başlık'} ${Math.round(b.bottom - d.top)} px)`)
        }
      }
    }
    for (const c of cekmeceler) {
      if (c.sol < enAz - 0.5) hatalar.push(`${c.ad}: sayfaya ${Math.round(c.sol)} px kaldı`)
      if (c.sag > window.innerWidth + 0.5) hatalar.push(`${c.ad}: pencereden taşıyor`)
    }
    return { adet: cekmeceler.length, hatalar }
  }, sayfaEnAz)
}

/** Test DB'sinde tabloların en büyük rowid'i — `satirlariSil` vakanın SONRADAN eklediği satırları siler. Ürünün silme yolu
 *  olmayan kayıtlar için (yükleme geçmişi, gelen rapor, bulgu durum/geçmişi); yalnız e2e'nin geçici DB'si. */
const e2eDb = (): string => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const SATIR_PY = [
  'import json, sqlite3, sys',
  'c = sqlite3.connect(sys.argv[1]); t = json.loads(sys.argv[3])',
  'if sys.argv[2] == "taban": print(json.dumps({k: c.execute(f"SELECT COALESCE(MAX(rowid), 0) FROM {k}").fetchone()[0] for k in t}))',
  'else:',
  '    [c.execute(f"DELETE FROM {k} WHERE rowid > ?", (v,)) for k, v in t.items()]; c.commit(); print("{}")',
].join('\n')
export const satirTabani = (tablolar: string[]): Record<string, number> =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', SATIR_PY, e2eDb(), 'taban', JSON.stringify(tablolar)]).toString()) as Record<string, number>
export const satirlariSil = (taban: Record<string, number>): void => {
  execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', SATIR_PY, e2eDb(), 'sil', JSON.stringify(taban)])
}

/**
 * Tur 62-B (BORC B12): içe aktarma yazan vakanın kendi bıraktığını temizlemesi. `yuklemeTabani` vakadan ÖNCEKİ son yükleme
 * kaydını not eder; `yuklemeleriSil` vakanın yüklemelerinin damgaladığı (import_run_id) satırları ve yükleme kayıtlarını
 * test DB'sinden siler. Ürün yolları burada YETMİYOR (ölçüldü): adım adım "son yüklemeyi geri al" paketin eski kaynaklarında
 * 409 veriyor (yükleme öncesi yedek saklama kuralıyla düşmüş); yedeğe dönüş ise TÜM veri tablolarını eskiye çevirdiği için
 * --workers=2'de aynı anda koşan dosyanın tohumunu siler/geri getirir. Damgaya göre silme yalnız vakanın yazdığına dokunur.
 * Vaka var olan satırı GÜNCELLEDİYSE damga o satırı da taşır ve önceki değer yoktur → temizlik silmez, kırmızı verir.
 */
export interface YuklemeTabani {
  import_runs: number
  ogrenilen_basliklar: number
  alanlar: string[]
}
export const yuklemeTabani = (): YuklemeTabani => ({
  ...(satirTabani(['import_runs', 'ogrenilen_basliklar']) as { import_runs: number; ogrenilen_basliklar: number }),
  alanlar: (JSON.parse(
    execFileSync(process.env.E2E_PYTHON ?? 'python', [
      '-c',
      'import json, sqlite3, sys; print(json.dumps([r[0] for r in sqlite3.connect(sys.argv[1]).execute("SELECT key FROM field_registry")]))',
      e2eDb(),
    ]).toString(),
  ) as string[]),
})

// Damgalı satırlar + yükleme kayıtları + vakanın öğrettiği başlıklar (ogrenilen_basliklar) + vakanın açtığı serbest alanlar
// (field_registry: tabanda olmayan VE artık hiçbir satırın `extra`sında geçmeyen anahtar — paralel dosyanın tohum alanı
// kendi satırlarında geçtiği için silinmez).
const YUKLEME_SIL_PY = [
  'import json, sqlite3, sys',
  'c = sqlite3.connect(sys.argv[1]); b = json.loads(sys.argv[2]); t = int(b["import_runs"])',
  'g = c.execute("SELECT id, guncellenen FROM import_runs WHERE id > ? AND COALESCE(dry_run, 0) = 0 AND COALESCE(guncellenen, 0) > 0", (t,)).fetchall()',
  'if g: print(json.dumps({"guncelleyen": g})); sys.exit(0)',
  'n = {}',
  'n["order_items"] = c.execute("DELETE FROM order_items WHERE order_id IN (SELECT id FROM purchase_orders WHERE import_run_id > ?)", (t,)).rowcount',
  'n["requisition_items"] = c.execute("DELETE FROM requisition_items WHERE requisition_id IN (SELECT id FROM requisitions WHERE import_run_id > ?)", (t,)).rowcount',
  'for k in ("purchase_orders", "quotes", "requisitions", "ledger_balances"): n[k] = c.execute(f"DELETE FROM {k} WHERE import_run_id > ?", (t,)).rowcount',
  'n["import_runs"] = c.execute("DELETE FROM import_runs WHERE id > ?", (t,)).rowcount',
  'n["ogrenilen_basliklar"] = c.execute("DELETE FROM ogrenilen_basliklar WHERE id > ?", (int(b["ogrenilen_basliklar"]),)).rowcount',
  'n["field_registry"] = 0',
  'for key, ent in c.execute("SELECT key, entity FROM field_registry").fetchall():',
  '    if key in b["alanlar"] or c.execute(f"SELECT 1 FROM {ent} WHERE json_extract(extra, ?) IS NOT NULL LIMIT 1", (f\'$."{key}"\',)).fetchone(): continue',
  '    c.execute("DELETE FROM field_registry WHERE key = ? AND entity = ?", (key, ent)); n["field_registry"] += 1',
  'c.commit(); print(json.dumps({"silinen": n}))',
].join('\n')
export function yuklemeleriSil(taban: YuklemeTabani): Record<string, number> {
  const out = JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', YUKLEME_SIL_PY, e2eDb(), JSON.stringify(taban)]).toString()) as {
    guncelleyen?: unknown
    silinen?: Record<string, number>
  }
  expect(out.guncelleyen, 'vaka var olan satırı güncelledi — damgayla silinemez, temizlik yapılmadı').toBeUndefined()
  return out.silinen ?? {}
}

/** Vaka başına benzersiz ad son eki (aynı vakanın tekrarı / paralel kopyası çakışmasın): zaman + rastgele, taban 36. */
export const essiz = (): string => `${Date.now().toString(36)}${Math.floor(Math.random() * 36 ** 3).toString(36)}`
