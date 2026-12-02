import { expect, test } from '@playwright/test'
import { aramaSatiriOlc, ESIK, sayfadaOlc, yapisikBoslukOlc } from './yerlesim-olcum'

/**
 * Tur 63-G2 — yerleşim ölçümünün KENDİ testi (sunucu sayfası gerekmez, setContent). Üç ölçüm hatası düzeltildi:
 *  1) görünmeyen öğe (kapalı <details> içeriği) ölçülmez — ama aynı taşma açık kutuda HÂLÂ yakalanır;
 *  2) cümle sonundaki (i) düğmesi satır sayımında ayrı satır sayılmaz — ama gerçekten 3+ satıra sarılan başlık HÂLÂ yakalanır;
 *  3) cümle (karar cümlesi, raporun büyüyen cümlesi) e'de "açıklama" sayılmaz, f'de ölçülür (3+ satır HÂLÂ bulgu) —
 *     gerçek iki satırlık açıklama e'de HÂLÂ yakalanır.
 * Tur 63-K (m): metni kesilen öğe üç nokta + tam metne erişim ((i) / title / aria) yoksa bulgu.
 */
const SAYFA = `<!doctype html><html><head><style>
  body { margin: 0; font: 16px/1.4 sans-serif }
  .dui-card { width: 220px; border: 1px solid #888; margin: 8px; overflow: visible }
  .tek { white-space: nowrap }
  .bilgi { display: inline-block; width: 18px; height: 18px; padding: 0; border: 0; vertical-align: middle; background: #ccc }
  h2 { font-size: 22px; line-height: 42px; margin: 8px }
</style></head><body><main>
  <section class="dui-card" id="kart-acik"><span class="tek" id="tasan-acik">Bu metin kartın sağ kenarından dışarı taşan uzun bir satır</span></section>
  <details class="dui-wiz__kutu" style="width:220px;margin:8px"><summary>Kapalı konu</summary>
    <ul><li><a href="#"><span class="tek" id="tasan-kapali">Bu metin de kutunun sağ kenarından dışarı taşan uzun bir satır</span></a></li></ul></details>
  <div style="position:relative;width:300px;margin:8px">
    <details><summary id="ozet-kapali">Gizli konu başlığı burada</summary>
      <p id="ust-kapali" style="position:absolute;top:0;left:0;margin:0">Kapalı içerik özetin üstüne biner</p></details>
  </div>
  <div style="position:relative;width:300px;margin:8px">
    <p id="alt-acik" style="margin:0">Görünür konu başlığı burada</p>
    <p id="ust-acik" style="position:absolute;top:0;left:0;margin:0">Açık içerik metnin üstüne biner</p>
  </div>
  <h2 id="iki-satir" style="width:430px">Tekrar eden ürünlerde fiyatlar dönem içinde yüzde on iki arttı<button class="bilgi" aria-label="Bilgi"></button></h2>
  <h2 id="uc-satir" style="width:200px">Tekrar eden ürünlerde fiyatlar dönem içinde yüzde on iki arttı</h2>
  <div style="width:260px;margin:8px">
    <p id="aciklama-iki" style="margin:0">Bu açıklama tablonun üstünde durur ve dar ekranda iki satıra sarılır.</p>
    <div class="dui-card" style="width:240px">tablo</div>
  </div>
  <div style="width:260px;margin:8px">
    <p id="cumle-iki" class="dui-wiz-sentence__text" style="margin:0">Ürünlere göre · harcama, sipariş sayısı · tüm yıllar</p>
    <div class="dui-card" style="width:240px">seçenekler</div>
  </div>
  <div style="width:160px;margin:8px">
    <p id="cumle-uc" class="dui-wiz-sentence__text" style="margin:0">Ürünlere göre · harcama, sipariş sayısı ve on beş sayı daha · tüm yıllar</p>
    <div class="dui-card" style="width:140px">seçenekler</div>
  </div>
  <div style="width:160px;margin:8px">
    <p id="cumle-kesik" class="dui-wiz-sentence__text" style="margin:0;padding:6px 0 18px">
      <span id="cumle-kesik-metin" style="display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden">Ürünlere göre · harcama, sipariş sayısı ve on beş sayı daha · tüm yıllar</span><button class="bilgi" aria-label="Bilgi"></button></p>
    <div class="dui-card" style="width:140px">seçenekler</div>
  </div>
  <div style="width:160px;margin:8px">
    <p class="dui-wiz-sentence__text" style="margin:0;padding:6px 0 18px">
      <span id="kesik-ipucusuz" style="display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden">Ürünlere göre · harcama, sipariş sayısı ve on beş sayı daha · tüm yıllar</span></p>
  </div>
  <div style="width:200px;margin:8px">
    <p id="yariya-kesik" style="margin:0;height:22px;overflow:hidden">Bu açıklama kutunun yüksekliğiyle yarıya kesilir, üç nokta ve ipucu yoktur.</p>
  </div>
  <div style="width:140px;margin:8px"><span id="tek-ucnokta-title" title="Anadolu Palet ve Ambalaj Sanayi" style="display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">Anadolu Palet ve Ambalaj Sanayi</span></div>
  <div style="width:140px;margin:8px"><span id="tek-ucnokta-ipucusuz" style="display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">Anadolu Palet ve Ambalaj Sanayi</span></div>
  <div style="width:140px;margin:8px"><span id="tek-ucnoktasiz" title="Anadolu Palet ve Ambalaj Sanayi" style="display:block;white-space:nowrap;overflow:hidden">Anadolu Palet ve Ambalaj Sanayi</span></div>
  <div id="kaydiran-govde" style="width:140px;margin:8px;overflow-x:auto;overflow-y:hidden"><span id="kaydirilan-hucre" style="white-space:nowrap">Anadolu Palet ve Ambalaj Sanayi</span></div>
  <div id="yatay-gizli" style="width:140px;margin:8px;overflow-x:hidden;overflow-y:auto"><span style="white-space:nowrap">Anadolu Palet ve Ambalaj Sanayi</span></div>
</main></body></html>`

test('yerleşim ölçümü: görünmeyen öğe ölçülmez, (i) düğmesi satır sayılmaz, cümle açıklama değildir; gerçek taşma yakalanır', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 900 })
  await page.setContent(SAYFA)
  const bulgular = await page.evaluate(sayfadaOlc, ESIK)
  const isaretli = await page.$$eval('[data-yerlesim-bulgu]', (l) => l.map((e) => `${e.id || e.tagName}:${e.getAttribute('data-yerlesim-bulgu')}`))
  // önkoşul: (i) düğmesi metin satırından dikeyde ±4 px DIŞINDA (eski sayım onu ayrı satır sayıyordu)
  const fark = await page.evaluate(() => {
    const h = document.getElementById('iki-satir')!
    const r = document.createRange()
    r.selectNodeContents(h.firstChild!)
    const tops = [...r.getClientRects()].map((x) => x.top)
    return h.querySelector('button')!.getBoundingClientRect().top - Math.max(...tops)
  })
  expect(Math.abs(fark), 'fikstür (i) düğmesini metinden kaydırmalı').toBeGreaterThan(4)
  // gerçek bulgular hâlâ yakalanıyor
  expect(isaretli).toContain('tasan-acik:k-kutu-tasma')
  expect(isaretli).toContain('uc-satir:f-uzun-baslik')
  expect(isaretli.some((s) => /^(ust|alt)-acik:j-metin-cakisma$/.test(s))).toBe(true)
  // yanlış alarmlar yok
  expect(isaretli).not.toContain('tasan-kapali:k-kutu-tasma')
  expect(isaretli.some((s) => /^(ust-kapali|ozet-kapali):/.test(s))).toBe(false)
  expect(isaretli).not.toContain('iki-satir:f-uzun-baslik')
  // e: gerçek iki satırlık açıklama hâlâ yakalanır; cümle e sayılmaz, f'de ölçülür (2 satır geçer, 3+ satır bulgu)
  expect(isaretli).toContain('aciklama-iki:e-sarili-aciklama')
  expect(isaretli.some((s) => s.startsWith('cumle-iki:'))).toBe(false)
  expect(isaretli).toContain('cumle-uc:f-uzun-baslik')
  // 63-G3: aynı cümle 2 satırda kesilince (line-clamp) GÖRÜNEN 2 satır sayılır — gizli satırlar bulgu değil
  expect(isaretli.some((s) => s.startsWith('cumle-kesik:'))).toBe(false)
  // 63-K m: kırpık metin ancak üç nokta + tam metne erişimle geçer — karar cümlesi ((i) var) ve title'lı tek satır geçer;
  // ipucusuz satır kesme, yarıya kesilmiş açıklama, title'sız üç nokta ve üç noktasız kesme bulgudur
  const m = (id: string) => bulgular.filter((x) => x.kural === 'm-kirpik-metin' && x.secici.includes(`#${id}`))
  expect(m('cumle-kesik-metin')).toEqual([])
  expect(m('tek-ucnokta-title')).toEqual([])
  expect(isaretli).toContain('kesik-ipucusuz:m-kirpik-metin')
  expect(isaretli).toContain('yariya-kesik:m-kirpik-metin')
  expect(isaretli).toContain('tek-ucnokta-ipucusuz:m-kirpik-metin')
  expect(isaretli).toContain('tek-ucnoktasiz:m-kirpik-metin')
  expect(bulgular.filter((b) => b.kural === 'm-kirpik-metin').map((b) => b.olcu).join(' | ')).toContain('üç nokta yok')
  // 64-B: kırpma eksen başına — yatayda KAYAN gövde (overflow-x:auto, overflow-y:hidden) kesik değil; yatayda gizleyen kesiktir
  expect(m('kaydiran-govde')).toEqual([])
  expect(isaretli).toContain('yatay-gizli:m-kirpik-metin')
  expect(bulgular.length).toBeGreaterThanOrEqual(3)
})

/**
 * Tur 66-A (n) — yapışık boşluk. Fikstür ürünün kalıbını taklit eder: kaydıran kap (çekmece gövdesi gibi) üstte 16 px iç
 * boşluk taşır; içinde yapışık arama kutusu + altında yapışık tablo başlığı. DÜZELTİLMİŞ kap: yapışma tabanı kabın iç
 * boşluğunun eksisi (`--taban: calc(-1 * var(--kap-ust))`) → bulgu yok. ESKİ kalıp (taban 0) → 16 px bant = bulgu.
 * KASTEN KIRMIZI: düzeltilmiş kapta taban 0'a geri alınınca kural kırmızı olur (kural gerçekten bu hatayı yakalıyor).
 */
const YAPISIK = `<!doctype html><html><head><style>
  body { margin: 0; font: 14px/1.4 sans-serif }
  .kap { --kap-ust: 16px; --taban: calc(-1 * var(--kap-ust)); height: 300px; width: 420px; margin: 8px; overflow: auto;
         padding: var(--kap-ust) 20px 20px; border: 1px solid #888; display: inline-block; vertical-align: top }
  .kap--eski { --taban: 0px }
  .kutu { position: sticky; top: var(--taban); height: 40px; background: #eef; z-index: 2 }
  .bas { position: sticky; top: calc(var(--taban) + 40px); height: 32px; background: #ddd; z-index: 1 }
  .satir { height: 32px; border-bottom: 1px solid #ccc }
  .alt { position: sticky; bottom: 0; height: 20px; background: #fdd }
</style></head><body>
  <div class="kap" id="duzgun"><div class="kutu" id="kutu-duzgun">ara</div><div><div class="bas" id="bas-duzgun">başlık</div>${'<div class="satir">satır</div>'.repeat(30)}</div><div class="alt">alt çubuk (bottom yapışık, ölçülmez)</div></div>
  <div class="kap kap--eski" id="eski"><div class="kutu" id="kutu-eski">ara</div><div><div class="bas" id="bas-eski">başlık</div>${'<div class="satir">satır</div>'.repeat(30)}</div></div>
  <div class="kap" id="kaymamis"><div class="kutu kutu--k">ara</div>${'<div class="satir">satır</div>'.repeat(30)}</div>
</body></html>`

test('yerleşim ölçümü n: yapışık öğenin üstünde bant — eski kalıp bulgu, düzeltilmiş kalıp temiz, geri alınınca kırmızı', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 900 })
  await page.setContent(YAPISIK)
  await page.evaluate(() => ['duzgun', 'eski'].forEach((id) => (document.getElementById(id)!.scrollTop = 300)))
  const ilk = await page.evaluate(yapisikBoslukOlc, 2)
  const bul = (b: typeof ilk, id: string) => b.filter((x) => x.kural === 'n-yapisik-bosluk' && x.secici.includes(`#${id}`))
  // eski kalıp: arama kutusu kabın görünür üstünden 16 px aşağıda → bulgu; başlık kutunun altına bitişik → bulgu değil
  expect(bul(ilk, 'kutu-eski')).toHaveLength(1)
  expect(bul(ilk, 'kutu-eski')[0]!.olcu).toContain('16px')
  expect(bul(ilk, 'bas-eski')).toEqual([])
  // düzeltilmiş kalıp: kutu kabın üstüne, başlık kutunun altına bitişik; kaydırılmamış kap ölçülmez
  expect(bul(ilk, 'kutu-duzgun')).toEqual([])
  expect(bul(ilk, 'bas-duzgun')).toEqual([])
  expect(ilk.filter((x) => x.secici.includes('#kaymamis'))).toEqual([])
  const olc = await page.evaluate(() => {
    const k = document.getElementById('duzgun')!.getBoundingClientRect()
    return document.getElementById('kutu-duzgun')!.getBoundingClientRect().top - (k.top + 1)
  })
  expect(Math.abs(olc)).toBeLessThanOrEqual(0.5)
  // KASTEN KIRMIZI: düzeltme geri alınır (taban 0) → kural aynı kapta kırmızı
  await page.evaluate(() => document.getElementById('duzgun')!.style.setProperty('--taban', '0px'))
  const geri = await page.evaluate(yapisikBoslukOlc, 2)
  expect(bul(geri, 'kutu-duzgun')).toHaveLength(1)
})

/**
 * Tur 67-D (o) — arama kutusu ayrı satırda. Fikstür ürünün üç kalıbını taklit eder: (1) sayfanın araç satırı (segment ·
 * ARAMA · Filtre ekle · Sütunlar · ⋯), (2) kart içi tablonun çatısı (sayım · [ARAMA Filtre ekle Sütunlar]), (3) ESKİ kalıp:
 * kutu tablonun üstünde kendi satırında, düğmeler bir alt satırda; (4) kartta düğme satırı hiç yok. (1)(2) temiz, (3)(4)
 * bulgu; telefonda (<768) ölçülmez. KASTEN KIRMIZI: (2)'de kutu çatıdan çıkarılıp tablonun üstüne konunca kural kırmızı.
 */
const ARAMA = `<!doctype html><html><head><style>
  body { margin: 0; font: 14px/1.4 sans-serif }
  .dui-card { width: 900px; margin: 8px; border: 1px solid #888; padding: 8px }
  .satir, .dui-cati, .dui-cati__sag { display: flex; align-items: center; gap: 8px }
  .dui-cati__sag { margin-left: auto; flex: 1 1 auto }
  .dui-cati__ara, .ara { flex: 1 1 12rem; display: flex; align-items: center }
  .dui-tarama__kutu { display: flex; align-items: center; padding-block: 4px }
  .dui-tarama__kutu input { width: 100%; max-width: 420px; height: 32px }
  button { height: 32px }
  .govde { height: 120px; background: #eee }
</style></head><body><main>
  <section class="dui-card" id="k-satir"><div class="satir"><button>Gelmesi gereken</button>
    <div class="ara" data-yuva="arama"><div class="dui-tarama__kutu" role="search"><input data-testid="ara-satir" aria-label="ara"></div></div>
    <span class="dui-cati__sag"><button>Filtre ekle</button><button>Sütunlar</button></span><span class="dui-ritim__son"><button aria-label="Diğer">⋯</button></span></div><div class="govde" role="grid"><button>hücre</button></div></section>
  <section class="dui-card" id="k-cati"><div class="dui-tarama"><div class="dui-cati"><span class="dui-cati__sol">12 / 40 satır</span>
    <span class="dui-cati__sag" role="group"><span class="dui-cati__ara" data-yuva="cati-arama"><div class="dui-tarama__kutu" id="kutu-cati" role="search"><input data-testid="ara-cati" aria-label="ara"></div></span>
    <button>Filtre ekle</button><button>Sütunlar</button></span></div><div class="govde" role="grid"></div></div></section>
  <section class="dui-card" id="k-eski"><div class="dui-tarama"><div class="dui-tarama__kutu" role="search"><input data-testid="ara-eski" aria-label="ara"><button aria-label="Aramayı temizle">x</button></div>
    <div class="dui-cati"><span class="dui-cati__sol">12 / 40 satır</span><span class="dui-cati__sag"><button>Filtre ekle</button><button>Sütunlar</button></span></div><div class="govde" role="grid"></div></div></section>
  <section class="dui-card" id="k-yalniz"><div class="satir"><div class="dui-tarama__kutu" role="search"><input data-testid="ara-yalniz" aria-label="ara"></div><button>Gelmesi gereken</button><button class="dui-bilgi" aria-label="Bilgi">i</button></div><div class="govde" role="grid"><button>hücre</button></div></section>
</main></body></html>`

test('yerleşim ölçümü o: arama araç/çatı satırında temiz, tek başına satırda bulgu, telefonda ölçülmez, geri alınınca kırmızı', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 900 })
  await page.setContent(ARAMA)
  const ilk = await page.evaluate(aramaSatiriOlc, { kokSecici: 'main', esikPx: 4 })
  const kayit = (id: string) => ilk.kutular.find((k) => k.kutu === `[data-testid=${id}]`)
  const bul = (b: typeof ilk.bulgular, id: string) => b.filter((x) => x.kural === 'o-arama-ayri-satir' && x.secici === `[data-testid=${id}]`)
  expect(ilk.kutular).toHaveLength(4)
  // (1) araç satırı ve (2) çatı: kutu düğmelerle aynı satırda
  expect(kayit('ara-satir')).toMatchObject({ yer: 'arama', ayni: true })
  expect(kayit('ara-cati')).toMatchObject({ yer: 'cati-arama', ayni: true })
  expect(bul(ilk.bulgular, 'ara-satir')).toEqual([])
  expect(bul(ilk.bulgular, 'ara-cati')).toEqual([])
  // (3) eski kalıp: kutunun kendi "temizle"si sayılmaz — en yakın düğme alt satırda → bulgu; (4) düğme satırı yok → bulgu
  // (yanındaki segment, (i) ve tablo içindeki düğme düğme satırı sayılmaz)
  expect(kayit('ara-eski')).toMatchObject({ yer: 'yerinde', ayni: false })
  expect(Math.abs(kayit('ara-eski')!.fark ?? 0)).toBeGreaterThan(4)
  expect(bul(ilk.bulgular, 'ara-eski')).toHaveLength(1)
  expect(bul(ilk.bulgular, 'ara-yalniz')).toHaveLength(1)
  expect(bul(ilk.bulgular, 'ara-yalniz')[0]!.olcu).toContain('düğme satırı yok')
  // KASTEN KIRMIZI: (2)'de kutu çatıdan çıkarılıp tablonun üstüne konur (Tur 67-D öncesi düzen) → aynı kutu kırmızı
  await page.evaluate(() => {
    const k = document.getElementById('kutu-cati')!
    const t = k.closest('.dui-tarama')!
    t.insertBefore(k, t.firstChild)
  })
  const geri = await page.evaluate(aramaSatiriOlc, { kokSecici: 'main', esikPx: 4 })
  expect(bul(geri.bulgular, 'ara-cati')).toHaveLength(1)
  // telefon (<768): 64-A düzeni — kural ölçmez
  await page.setViewportSize({ width: 412, height: 900 })
  const tel = await page.evaluate(aramaSatiriOlc, { kokSecici: 'main', esikPx: 4 })
  expect(tel).toEqual({ kutular: [], bulgular: [] })
})
