import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { appendFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { aramaSatiriOlc, ESIK, oturmasiniBekle, sayfadaOlc, sonaKaydir, yapisikBoslukOlc, type AramaKaydi, type Bulgu, type Kural } from './yerlesim-olcum'

/**
 * Tur 63-D — YERLEŞİM TARAMASI (bloke edici detektör). Menüdeki tüm sayfalar + sayfa içi sekmeler (role=tab) beş
 * genişlikte açılır, sona kaydırılır, `sayfadaOlc` kuralları (a–e, yerlesim-olcum.ts) ölçülür. Ölçüm vakaları bulguyu
 * KAYDEDER (yükleme hatası dışında kırmızı vermez); son vaka "kapı" bütün bulguları rapora yazar ve İZİNLİ listede
 * olmayan HER bulguda kırmızıdır. Eksik ölçüm de kırmızıdır (sessiz geçiş yok).
 * Çıktı: YERLESIM_CIKTI (varsayılan: depo üstündeki iç kayıt, yoksa geçici dizin; tur başına YERLESIM_CIKTI ile) → YERLESIM-TARAMA.md + yerlesim/*.png
 */
const BURASI = dirname(fileURLToPath(import.meta.url))
const VARSAYILAN = resolve(BURASI, '..', '..', '..', '..', 'arastirma', 'denk-yerlesim')
const CIKTI = process.env.YERLESIM_CIKTI ?? (existsSync(dirname(VARSAYILAN)) ? VARSAYILAN : join(tmpdir(), 'denk-yerlesim'))
const GORUNTU = join(CIKTI, 'yerlesim')
const KAYIT = join(process.env.E2E_GECICI ?? tmpdir(), 'yerlesim-bulgular.jsonl')

const GENISLIKLER = [
  { w: 412, h: 915, dokunmatik: true },
  { w: 768, h: 1024, dokunmatik: true },
  { w: 1366, h: 768, dokunmatik: false },
  { w: 1536, h: 864, dokunmatik: false },
  { w: 1920, h: 1080, dokunmatik: false },
]

const ANALIZ = ['harcama', 'fiyat', 'nakit-vade', 'tedarikci-portfoyu', 'nakliye', 'performans', 'surec-uyum', 'kesfet', 'veri-kapsami', 'genis-analizler']
const AYARLAR: [string, string][] = [
  ['veri', 'duzeltme'], ['veri', 'basliklar'], ['veri', 'yuklemeler'], ['veri', 'yedekler'],
  ['tanim', 'sozluk'], ['tanim', 'birim'], ['tanim', 'kisi'], ['tanim', 'kategori'],
  ['erisim', 'kullanicilar'], ['erisim', 'roller'],
  ['kurallar', 'tumu'], ['kurallar', 'teslim'], ['kurallar', 'fiyat'], ['kurallar', 'haric'], ['kurallar', 'teklif'], ['kurallar', 'risk'], ['kurallar', 'ekip'], ['kurallar', 'nakliye'],
  ['sistem', 'yayin'], ['sistem', 'denetim'], ['sistem', 'yol'],
]
export const SAYFALAR: string[] = [
  'ozet', 'acik-siparisler', 'bulgular', 'risk',
  'talepler', 'siparisler', 'tedarikciler', 'urunler', 'teklifler',
  ...ANALIZ.map((a) => `analizler/${a}`), 'toplu-analiz',
  'ekip', 'raporlar', 'raporlar/yeni', 'raporlar/yeni?gorunum=gelismis', 'raporlar/gelen', 'raporlar/gozuyle',
  'yonetici', 'yonetici/pazarlik?tedarikci=1', 'yonetici/kategori?kategori=1',
  'ayarlar', ...AYARLAR.map(([g, b]) => `ayarlar/${g}/${b}`), 'iceri-aktar',
]

/**
 * İZİNLİ bulgular — gerekçesiz satır yazılmaz. `sayfa`/`secici` düzenli ifade; eşleşen bulgu kapıyı kırmızıya çevirmez
 * ama raporda "izinli" diye görünür.
 */
const IZINLI: { kural: Kural; sayfa?: RegExp; secici: RegExp; gerekce: string }[] = [
  // KAPI ONAYLI (Tur 63-D): Ayarlar sol menüsü gezinme sütunudur, kart değil — bölüm içeriği menüden kısa ya
  // da uzun olabilir; aradaki boy farkı "yan yana kart dengesizliği" değildir.
  { kural: 'a-yukseklik-farki', sayfa: /^ayarlar\//, secici: /dui-ayar-menu|\[data-testid=ayar-bolum-/, gerekce: 'Ayarlar kenar menüsü ↔ bölüm (gezinme sütunu, kart değil)' },
  // KAPI onayına (Tur 63-D): Gelişmiş görünümün yan panelleri YAPIŞKAN araç sütunudur (seçenek listesi); ana alanın boyu
  // rapor satır sayısına bağlı (tohumda 1 satır). Seçilemeyen sayılar açılır özete alındı; kalan fark veri boyundan.
  { kural: 'a-yukseklik-farki', sayfa: /^raporlar\/yeni\?gorunum=gelismis/, secici: /dui-sidenav-layout__(main|side)/, gerekce: 'Gelişmiş görünüm yapışkan araç paneli ↔ veri boyuna bağlı ana alan (KAPI onayına)' },
]

/** Çakışma dosyaları (Tur 63 başka ajanlarda) — bu sayfalardaki/bileşenlerdeki bulgu KAPI'ya ayrılır. */
const KAPIYA_SAYFA = /^(siparisler|talepler|urunler|tedarikciler|teklifler|acik-siparisler|bulgular|analizler\/nakliye|yonetici|risk)\b/
// g (açılır kutu konumu: DateRange/Popover) ortak tablo ajanında (Tur 63 KAPI notu)
const KAPIYA_SECICI = /dui-table|tablo-filtre|role=grid|columnheader|^açılır:/

interface Kayit {
  sayfa: string
  durum: string
  w: number
  bulgular: Bulgu[]
  goruntu?: string
  not?: string
  /** Tur 67-D: arama kutusu envanteri (o kuralı; ≥768) */
  arama?: AramaKaydi[]
}

const slug = (s: string) => s.replace(/[?=&/]+/g, '_').replace(/[^\w.-]/g, '').replace(/_+$/, '')

/**
 * g) açılır öğeler: `main` içindeki (tablo/çekmece dışı) en çok 3 açılır tetikleyici (aria-expanded=false / aria-haspopup —
 * tarih aralığı, "⋯" menüsü, seçim kutusu) sırayla açılır; açılan kutunun (aria-controls ya da görünür menü/pencere)
 * ekranın solundan, sağından ya da altından taşması ölçülür; kutu Esc ya da tetikleyiciyle kapatılır.
 */
async function acilirlariOlc(p: Page): Promise<Bulgu[]> {
  const out: Bulgu[] = []
  const tetik = p.locator('main button[aria-expanded="false"]:visible, main button[aria-haspopup]:not([aria-expanded="true"]):visible')
  // tutamaklar baştan alınır: açıp kapama listeyi değiştirse de aynı düğmeye bakılır (nth() yeniden aramaz, asılı kalmaz)
  const baslangicAdresi = p.url()
  const tutamaklar = (await tetik.elementHandles()).slice(0, 15)
  let acilan = 0
  for (const t of tutamaklar) {
    if (acilan >= 3) break
    if (!(await t.evaluate((e) => e.isConnected).catch(() => false))) continue
    const uygun = await t
      .evaluate((b) => !b.closest('[role=grid], [role=table], table, .dui-drawer, [role=dialog], [role=tablist]') && !(b as HTMLButtonElement).disabled && b.getAttribute('aria-disabled') !== 'true')
      .catch(() => false)
    if (!uygun) continue
    await t.scrollIntoViewIfNeeded({ timeout: 2_000 }).catch(() => undefined)
    if (!(await t.click({ timeout: 2_000 }).then(() => true, () => false))) continue
    await p.waitForTimeout(200)
    const sonuc = await t
      .evaluate((b) => {
        const kimlik = b.getAttribute('aria-controls')
        const adaylar = [
          ...(kimlik ? [document.getElementById(kimlik)] : []),
          ...document.querySelectorAll('[role=menu], [role=listbox], .dui-pop__panel, .dui-vmenu__panel, [role=dialog]:not(.dui-drawer)'),
        ].filter((e): e is HTMLElement => !!e && e.getBoundingClientRect().width > 2 && e.getBoundingClientRect().height > 2)
        const panel = adaylar[0]
        if (!panel) return null
        const r = panel.getBoundingClientRect()
        const vw = document.documentElement.clientWidth
        const vh = window.innerHeight
        const ad = (b.getAttribute('aria-label') ?? b.textContent ?? '').trim().replace(/\s+/g, ' ').slice(0, 40)
        return { ad, sol: -r.left, sag: r.right - vw, alt: r.bottom - vh, w: r.width, h: r.height }
      })
      .catch(() => null)
    if (sonuc) {
      acilan++
      const tas = Math.max(sonuc.sol, sonuc.sag, sonuc.alt)
      if (tas > 1)
        out.push({
          kural: 'g-acilir-tasma',
          secici: `açılır: "${sonuc.ad}"`,
          olcu: `kutu ${Math.round(sonuc.w)}×${Math.round(sonuc.h)} · taşma sol ${Math.round(Math.max(0, sonuc.sol))} / sağ ${Math.round(Math.max(0, sonuc.sag))} / alt ${Math.round(Math.max(0, sonuc.alt))} px`,
        })
    }
    await p.keyboard.press('Escape').catch(() => undefined)
    // Tur 63-G3: Esc odağı tetikleyiciye/cümleye döndürür; odakla açılan öğe (satır kesmeli cümle) açık hâliyle ölçülmesin
    await p.evaluate(() => (document.activeElement as HTMLElement | null)?.blur?.()).catch(() => undefined)
    if ((await t.getAttribute('aria-expanded').catch(() => null)) === 'true') await t.click({ timeout: 2_000 }).catch(() => undefined)
    // tetikleyici sayfadan çıkardıysa (gezinme) geri dönülmez — ölçüm bu sayfada kalır
    if (p.url() !== baslangicAdresi) await p.goBack().catch(() => undefined)
  }
  await p.evaluate(() => window.scrollTo(0, 0))
  return out
}

async function olcVeKaydet(p: Page, sayfa: string, durum: string, w: number, acilir = false): Promise<void> {
  await oturmasiniBekle(p)
  const acilirBulgu = acilir ? await acilirlariOlc(p) : []
  await p.evaluate(() => document.querySelectorAll('[data-yerlesim-bulgu]').forEach((e) => e.removeAttribute('data-yerlesim-bulgu')))
  // o) arama satırı sayfanın başında ölçülür (kaydırılmamış: kutu ve düğmeler ilk konumunda)
  await p.evaluate(() => window.scrollTo(0, 0))
  const arama = await p.evaluate(aramaSatiriOlc, { kokSecici: 'main', esikPx: 4 })
  await sonaKaydir(p)
  const bulgular = [...(await p.evaluate(sayfadaOlc, ESIK)), ...acilirBulgu, ...arama.bulgular]
  const k: Kayit = { sayfa, durum, w, bulgular, ...(arama.kutular.length ? { arama: arama.kutular } : {}) }
  if (bulgular.length) {
    mkdirSync(GORUNTU, { recursive: true })
    const ad = `${slug(durum)}@${w}.png`
    // CSP satır içi stile izin vermez → CSSOM ile işaretlenir
    await p.evaluate(() =>
      document.querySelectorAll<HTMLElement>('[data-yerlesim-bulgu]').forEach((e) => {
        e.style.setProperty('outline', '3px solid #e00', 'important')
        e.style.setProperty('outline-offset', '-2px', 'important')
      }),
    )
    await p.evaluate(() => window.scrollTo(0, 0))
    await p.screenshot({ path: join(GORUNTU, ad), fullPage: true })
    k.goruntu = `yerlesim/${ad}`
  }
  appendFileSync(KAYIT, `${JSON.stringify(k)}\n`)
}


test('yerleşim taraması · başlangıç (kayıt sıfırlanır)', () => {
  rmSync(KAYIT, { force: true })
  writeFileSync(KAYIT, '')
})

for (const g of GENISLIKLER) {
  test.describe(`yerleşim @${g.w}`, () => {
    test.use({ viewport: { width: g.w, height: g.h }, hasTouch: g.dokunmatik, isMobile: g.w < 600 })
    for (const sayfa of SAYFALAR) {
      test(`${sayfa} @${g.w}`, async ({ page }) => {
        test.setTimeout(180_000)
        await page.goto(`/app/${sayfa}`)
        await expect(page.locator('main').first()).toBeVisible()
        await olcVeKaydet(page, sayfa, sayfa, g.w, true)
        // sayfa içi sekmeler (çekmece/pencere dışı); dar ekranda "diğer" menüsüne giden sekmeler görünen sekmelerle ölçülür
        const sekmeler = page.locator('main [role=tablist] [role=tab]:visible')
        const n = await sekmeler.count()
        const adlar: string[] = []
        for (let i = 0; i < n; i++) adlar.push(((await sekmeler.nth(i).textContent()) ?? `sekme${i}`).trim().replace(/\s+/g, ' ').slice(0, 30))
        for (let i = 0; i < n; i++) {
          const s = page.locator('main [role=tablist] [role=tab]:visible').nth(i)
          if (!(await s.isVisible()) || (await s.getAttribute('aria-disabled')) === 'true') continue
          if ((await s.getAttribute('aria-selected')) === 'true' && i === 0) continue
          await page.evaluate(() => window.scrollTo(0, 0))
          await s.click({ timeout: 5_000 }).catch(() => undefined)
          await olcVeKaydet(page, sayfa, `${sayfa} › ${adlar[i]}`, g.w)
        }
      })
    }
  })
}

/**
 * Senaryo (kullanıcı ekranı 2026-10-18): Raporlar › Yeni rapor › Sihirbaz adım 4 "Ne görmek istiyorsun?", firma süzgeci açık,
 * bütün sayı seçenekleri işaretli (alt çubuktaki seçim listesi uzar) — ölçü kartları ve alt çubuk ölçülür.
 */
const SENARYOLAR = ['raporlar/yeni › adım 4 (firma, tüm ölçüler)', 'raporlar/<kayıtlı> › satır çıkarılmış (not açık)']
for (const g of GENISLIKLER) {
  test.describe(`yerleşim senaryo @${g.w}`, () => {
    test.use({ viewport: { width: g.w, height: g.h }, hasTouch: g.dokunmatik, isMobile: g.w < 600 })
    test(`${SENARYOLAR[0]} @${g.w}`, async ({ page }) => {
      test.setTimeout(120_000)
      await page.goto('/app/raporlar/yeni?firma=1')
      const sihirbaz = page.getByTestId('rapor-sihirbazi')
      await page.getByTestId('sihirbaz-kendim').click()
      const tur = page.getByTestId('sihirbaz-tur-urun')
      await ((await tur.count()) ? tur : page.getByTestId('sihirbaz-tur-tedarikci')).click()
      await sihirbaz.getByRole('button', { name: 'İleri' }).click()
      // Tur 63-G: telefonda dönem adımı atlanır (varsayılan "tüm dönem" özette, adım 4'e doğrudan geçer — 63-D @412 zaman
      // aşımının nedeni: senaryo olmayan "Tüm dönem" radyosunu 2 dk bekliyordu). Dönem adımı varsa seçilir, yoksa geçilir.
      const donem = page.getByRole('radio', { name: 'Tüm dönem' })
      const adim4 = sihirbaz.getByRole('heading', { name: /Ne görmek istiyorsun\?/ })
      await expect(donem.or(adim4).first()).toBeVisible()
      if (await donem.isVisible()) {
        await donem.click()
        await sihirbaz.getByRole('button', { name: 'İleri' }).click()
      }
      await expect(sihirbaz).toContainText('Ne görmek istiyorsun?')
      const kutular = sihirbaz.locator('[data-testid^="sihirbaz-sayi-"][role=checkbox]:not([disabled])')
      const n = await kutular.count()
      for (let i = 0; i < n; i++) {
        const k = kutular.nth(i)
        if ((await k.getAttribute('aria-checked')) !== 'true') await k.click({ timeout: 2_000 }).catch(() => undefined)
      }
      await olcVeKaydet(page, SENARYOLAR[0]!, SENARYOLAR[0]!, g.w)
    })
  })
}

/**
 * Tur 63-H senaryo: çıkarmalı kayıtlı rapor (Mesaj 41) — kendi firmasında tohum (t63h_tohum.py, Tur 62-D), API ile rapor +
 * bir çıkarma; Dayanak notu açık, "Çıkarılanları göster" açık (taralı satırlar). Tohum ve rapor vaka sonunda silinir.
 */
const T63H_TOHUM = join(BURASI, 't63h_tohum.py')
const t63hDb = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const t63hTohum = (kip: 'ekle' | 'sil') =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [T63H_TOHUM, t63hDb(), kip]).toString()) as { firma: number; urunler: Record<string, number> }
for (const g of GENISLIKLER) {
  test.describe(`yerleşim senaryo çıkarmalı @${g.w}`, () => {
    test.use({ viewport: { width: g.w, height: g.h }, hasTouch: g.dokunmatik, isMobile: g.w < 600 })
    test(`${SENARYOLAR[1]} @${g.w}`, async ({ page }) => {
      test.setTimeout(120_000)
      const t = t63hTohum('ekle')
      try {
        const tanim = { taban: 'urun', gruplar: [], olculer: ['harcama', 'kalem_sayisi'], siralama: { alan: 'olcu:harcama', yon: 'azalan' }, suzgec: { firma: t.firma, yil: null, f: [] } }
        const r = await page.request.post('/api/raporlar', { data: { name: 'E2E Hariç yerleşim', tanim, shared: false } })
        expect(r.status(), await r.text()).toBe(200)
        const id = ((await r.json()) as { id: number }).id
        const h = await page.request.post(`/api/raporlar/${id}/haric`, {
          data: { duzey: 'urun', hedefler: [t.urunler['E2E-HRC-01']], neden: 'depozitolu_iade', aciklama: 'E2E yerleşim: depozitolu palet, alış değil.', kapsam: 'rapor' },
        })
        expect(h.status(), await h.text()).toBe(200)
        // kayıtlı raporun açılış adresi (sihirbaz son adımı); Gelişmiş görünüm panelleri ayrı sayfada taranır
        await page.goto(`/app/raporlar/${id}?firma=${t.firma}`)
        await expect(page.getByTestId('cikarma-isareti-dayanak')).toBeVisible()
        await page.getByTestId('not-goster').click()
        const goster = page.getByTestId('cikarilanlari-goster')
        if (await goster.isVisible()) await goster.check()
        await olcVeKaydet(page, SENARYOLAR[1]!, SENARYOLAR[1]!, g.w)
      } finally {
        t63hTohum('sil')
      }
    })
  })
}

/**
 * Tur 66-A senaryo (n kuralı, kullanıcı ekranı: sipariş çekmecesi › Kalemler, arama kutusunun üstünde bant): her liste
 * sayfasının ilk kaydının çekmecesi açılır; çekmecenin HER sekmesinde kaydıran kap (çekmece gövdesi / alt sayfa /
 * pencere) yarıya ve sona kaydırılıp `yapisikBoslukOlc` ölçülür. Adres 1366'da ilk satırdan okunur (telefonda liste
 * kart düzenindedir), her genişlikte aynı adresle açılır. KASTEN KIRMIZI: her sekmede düzeltme geri alınır (kapta
 * `--dui-tablo-ust: 0px`) ve yeniden ölçülür — sipariş çekmecesinde tablo aramalı sekme kaydığı hâlde bu ölçüm en az bir
 * bulgu vermezse vaka KIRMIZI
 * (kural gerçek ekranda hatayı yakalamıyor demektir).
 */
// Talep çekmecesi yok: ortak e2e tohumunda talep kaydı yok (Talepler "Bu süzgeçte talep yok") — sessiz atlama olmasın diye
// listeye alınmadı; çekmece türlerinin hepsi aynı kaydıran kabı (`.dui-drawer__body`) kullanır.
const CEKMECELER: [string, string][] = [['siparisler', 'siparis'], ['tedarikciler', 'tedarikci'], ['urunler', 'urun']]
const cekmeceDurumu = (liste: string) => `çekmece › ${liste}`
const CEKMECE_ADRES = join(process.env.E2E_GECICI ?? tmpdir(), 'yerlesim-cekmece-adres.json')
const KAP = '.dui-drawer__body, .dui-sheet__body, .dui-modal__scroll'
test('yerleşim taraması · çekmece adresleri', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  const adres: Record<string, string> = {}
  for (const [liste, tur] of CEKMECELER) {
    await page.goto(`/app/${liste}`)
    const satir = page.locator('main [role=grid] [role=row]:not(.dui-table__row--head)').first()
    await expect(satir).toBeVisible()
    await satir.click({ position: { x: 220, y: 12 } })
    await expect.poll(() => new URL(page.url()).searchParams.getAll('cekmece').find((c) => c.startsWith(`${tur}:`)) ?? '').not.toBe('')
    adres[liste] = new URL(page.url()).searchParams.getAll('cekmece').find((c) => c.startsWith(`${tur}:`))!.split(':').slice(0, 2).join(':')
  }
  writeFileSync(CEKMECE_ADRES, JSON.stringify(adres))
})
for (const g of GENISLIKLER) {
  test.describe(`yerleşim çekmece @${g.w}`, () => {
    test.use({ viewport: { width: g.w, height: g.h }, hasTouch: g.dokunmatik, isMobile: g.w < 600 })
    for (const [liste] of CEKMECELER) {
      test(`${cekmeceDurumu(liste)} @${g.w}`, async ({ page }) => {
        test.setTimeout(120_000)
        const adres = (JSON.parse(readFileSync(CEKMECE_ADRES, 'utf8')) as Record<string, string>)[liste]!
        await page.goto(`/app/${liste}?cekmece=${encodeURIComponent(adres)}`)
        const kok = page.locator('.dui-drawer').last()
        await expect(kok).toBeVisible()
        await oturmasiniBekle(page)
        const sekmeler = kok.locator('[role=tablist] [role=tab]')
        const n = Math.max(await sekmeler.count(), 1)
        const bulgular: Bulgu[] = []
        const aramaKayitlari: AramaKaydi[] = []
        const notlar: string[] = []
        let geriAlinca = 0
        let kaydi = false
        for (let i = 0; i < n; i++) {
          const s = sekmeler.nth(i)
          let ad = 'tek görünüm'
          if (await s.count()) {
            ad = ((await s.textContent()) ?? `sekme${i}`).trim().replace(/\s+/g, ' ').slice(0, 30)
            if (!(await s.isVisible()) || (await s.getAttribute('aria-disabled')) === 'true') continue
            await s.click({ timeout: 5_000 }).catch(() => undefined)
            await oturmasiniBekle(page)
          }
          // Tur 67-D o) çekmecedeki arama kutusu da çatısıyla aynı satırda (sekme kaymadan önce ölçülür)
          const ar = await page.evaluate(aramaSatiriOlc, { kokSecici: '.dui-drawer', esikPx: 4 })
          for (const b of ar.bulgular) if (!bulgular.some((x) => x.secici === b.secici && x.kural === b.kural)) bulgular.push({ ...b, olcu: `${ad} · ${b.olcu}` })
          for (const x of ar.kutular) aramaKayitlari.push({ ...x, kutu: `${ad} · ${x.kutu}` })
          const kap = kok.locator(KAP).first()
          const tasma = await kap.evaluate((k) => k.scrollHeight - k.clientHeight).catch(() => 0)
          if (tasma < 2) {
            notlar.push(`${ad}: kaymıyor`)
            continue
          }
          if (await kap.locator('.dui-tarama__kutu').count()) kaydi = true
          for (const oran of [0.5, 1]) {
            await kap.evaluate((k, o) => (k.scrollTop = Math.round((k.scrollHeight - k.clientHeight) * o)), oran)
            await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
            for (const b of await page.evaluate(yapisikBoslukOlc, 2))
              if (!bulgular.some((x) => x.secici === b.secici)) bulgular.push({ ...b, olcu: `${ad} · kaydırma %${oran * 100} · ${b.olcu}` })
            // arama kutusu ↔ kabın üstü ve tablo başlığı ↔ kutunun altı (px) — RAPOR-66A önce/sonra ölçüsü
            const aralik = () =>
              kap.evaluate((k) => {
                const ust = k.getBoundingClientRect().top + k.clientTop
                const kutu = k.querySelector('.dui-tarama__kutu')?.getBoundingClientRect()
                const bas = k.querySelector('.dui-tarama .dui-table__bas, .dui-tarama .dui-table__row--head')?.getBoundingClientRect()
                return kutu ? `kutu−kap ${Math.round(kutu.top - ust)}px, başlık−kutu ${bas ? Math.round(bas.top - kutu.bottom) : '?'}px` : ''
              })
            const sonra = await aralik()
            // KASTEN KIRMIZI: düzeltme geri alınır, aynı konumda ölçülür, geri konur
            await kap.evaluate((k) => (k as HTMLElement).style.setProperty('--dui-tablo-ust', '0px'))
            await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
            const geri = await page.evaluate(yapisikBoslukOlc, 2)
            geriAlinca += geri.length
            const once = await aralik()
            if (sonra && oran === 1) {
              notlar.push(`${ad}: sonra ${sonra} · düzeltme geri alınınca ${once}`)
              if (liste === 'siparisler') {
                mkdirSync(GORUNTU, { recursive: true })
                await kok.screenshot({ path: join(GORUNTU, `cekmece_siparis_${slug(ad)}_once@${g.w}.png`) })
              }
            }
            await kap.evaluate((k) => (k as HTMLElement).style.removeProperty('--dui-tablo-ust'))
            if (sonra && oran === 1 && liste === 'siparisler') {
              await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
              await kok.screenshot({ path: join(GORUNTU, `cekmece_siparis_${slug(ad)}_sonra@${g.w}.png`) })
            }
            await page.evaluate(() => document.querySelectorAll('[data-yerlesim-bulgu]').forEach((e) => e.removeAttribute('data-yerlesim-bulgu')))
          }
          await kap.evaluate((k) => (k.scrollTop = 0))
        }
        notlar.push(`düzeltme geri alınınca bulgu: ${geriAlinca}`)
        const k: Kayit = { sayfa: cekmeceDurumu(liste), durum: cekmeceDurumu(liste), w: g.w, bulgular, not: notlar.join(' · '), ...(aramaKayitlari.length ? { arama: aramaKayitlari } : {}) }
        if (bulgular.length) {
          mkdirSync(GORUNTU, { recursive: true })
          const ad = `${slug(`cekmece_${liste}`)}@${g.w}.png`
          await page.screenshot({ path: join(GORUNTU, ad) })
          k.goruntu = `yerlesim/${ad}`
        }
        appendFileSync(KAYIT, `${JSON.stringify(k)}
`)
        if (liste === 'siparisler' && kaydi) {
          expect(geriAlinca, 'kasten kırmızı: düzeltme geri alınınca n kuralı sipariş çekmecesinde bulgu vermeli').toBeGreaterThan(0)
        }
      })
    }
  })
}

test('yerleşim taraması · KAPI (rapor + bloke)', () => {
  const kayitlar: Kayit[] = readFileSync(KAYIT, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as Kayit)
  const izin = (k: Kayit, b: Bulgu) => IZINLI.find((z) => z.kural === b.kural && z.secici.test(b.secici) && (!z.sayfa || z.sayfa.test(k.sayfa)))
  const kapiya = (k: Kayit, b: Bulgu) => KAPIYA_SAYFA.test(k.sayfa) || KAPIYA_SECICI.test(b.secici)
  const satirlar: { k: Kayit; b: Bulgu; izinli?: string; kapi: boolean }[] = []
  for (const k of kayitlar) for (const b of k.bulgular) satirlar.push({ k, b, izinli: izin(k, b)?.gerekce, kapi: kapiya(k, b) })
  const acik = satirlar.filter((s) => !s.izinli)

  const olculenSayfa = new Set(kayitlar.map((k) => `${k.sayfa}@${k.w}`))
  const eksik = GENISLIKLER.flatMap((g) => [...SAYFALAR, ...SENARYOLAR, ...CEKMECELER.map(([l]) => cekmeceDurumu(l))].map((s) => `${s}@${g.w}`)).filter((x) => !olculenSayfa.has(x))

  const kurallar: Kural[] = ['a-bos-alan', 'a-yukseklik-farki', 'b-yatay-tasma', 'c-ic-kaydirma', 'd-kesik-baslik', 'e-sarili-aciklama', 'f-uzun-baslik', 'g-acilir-tasma', 'h-cubuk-alti-aciklama', 'i-form-tasma', 'j-metin-cakisma', 'k-kutu-tasma', 'n-yapisik-bosluk', 'o-arama-ayri-satir']
  const md: string[] = []
  md.push('# Yerleşim taraması (Tur 63-D)', '')
  md.push(`Ölçülen durum: **${kayitlar.length}** (sayfa+sekme × genişlik) · bulgu: **${satirlar.length}** · izinli: ${satirlar.length - acik.length} · açık: **${acik.length}** · eksik ölçüm: ${eksik.length}`, '')
  md.push(`Eşik (a): boş > ${ESIK.bosPx} px VE boş > satırın %${ESIK.bosOran * 100}'i; yan yana öğe ≥${ESIK.ogeEnAzGenislik} px geniş, satırın en uzunu ≥${ESIK.ogeEnAzYukseklik} px.`, '')
  md.push('## Kural × genişlik (açık bulgu sayısı)', '', `| kural | ${GENISLIKLER.map((g) => g.w).join(' | ')} | toplam |`, `|---|${GENISLIKLER.map(() => '---:').join('|')}|---:|`)
  for (const kr of kurallar) {
    const say = GENISLIKLER.map((g) => acik.filter((s) => s.b.kural === kr && s.k.w === g.w).length)
    md.push(`| ${kr} | ${say.join(' | ')} | ${say.reduce((a, b) => a + b, 0)} |`)
  }
  md.push('', '## Durum × kural (açık)', '', '| durum | kurallar (genişlik) | sahip |', '|---|---|---|')
  const durumlar = [...new Set(acik.map((s) => s.k.durum))]
  for (const d of durumlar) {
    const ds = acik.filter((s) => s.k.durum === d)
    const ozet = kurallar
      .map((kr) => [kr, [...new Set(ds.filter((s) => s.b.kural === kr).map((s) => s.k.w))]] as const)
      .filter(([, ws]) => ws.length)
      .map(([kr, ws]) => `${kr} (${ws.join(',')})`)
      .join(' · ')
    md.push(`| ${d} | ${ozet} | ${ds.every((s) => s.kapi) ? "KAPI'ya" : ds.some((s) => s.kapi) ? "karışık" : 'düzeltilebilir'} |`)
  }
  if (eksik.length) md.push('', '## Eksik ölçüm (KIRMIZI)', '', ...eksik.map((e) => `- ${e}`))
  const cekmeceNot = kayitlar.filter((k) => k.not)
  if (cekmeceNot.length) md.push('', '## Çekmece ölçüm notları (n kuralı)', '', ...cekmeceNot.map((k) => `- ${k.durum} @${k.w}: ${k.not}`))
  // Tur 67-D: arama kutusu envanteri (o kuralı) — her kutu, yuvası ve en yakın düğmeye dikey merkez farkı
  const aramali = kayitlar.filter((k) => k.arama?.length)
  if (aramali.length) {
    md.push('', '## Arama kutusu envanteri (o kuralı, ≥768)', '', '| durum | genişlik | kutu | yer | en yakın düğme | fark px | aynı satır |', '|---|---:|---|---|---|---:|---|')
    for (const k of aramali)
      for (const x of k.arama!) md.push(`| ${k.durum} | ${k.w} | \`${x.kutu}\` | ${x.yer} | ${(x.dugme ?? '—').replace(/\|/g, '\\|')} | ${x.fark ?? '—'} | ${x.ayni ? 'evet' : '**HAYIR**'} |`)
  }
  md.push('', '## Ayrıntı', '', '| durum | genişlik | kural | seçici | ölçü | sahip | görüntü |', '|---|---:|---|---|---|---|---|')
  for (const s of satirlar)
    md.push(
      `| ${s.k.durum} | ${s.k.w} | ${s.b.kural} | \`${s.b.secici.replace(/\|/g, '\\|')}\` | ${s.b.olcu.replace(/\|/g, '\\|')} | ${s.izinli ? `izinli: ${s.izinli}` : s.kapi ? "KAPI'ya" : 'düzeltilebilir'} | ${s.k.goruntu ?? ''} |`,
    )
  mkdirSync(CIKTI, { recursive: true })
  writeFileSync(join(CIKTI, 'YERLESIM-TARAMA.md'), `${md.join('\n')}\n`)

  expect(eksik, 'ölçülemeyen sayfa/genişlik').toEqual([])
  expect(acik.map((s) => `${s.k.durum} @${s.k.w} · ${s.b.kural} · ${s.b.secici}`), 'açık yerleşim bulgusu').toEqual([])
})
