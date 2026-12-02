import { expect, type Page } from '@playwright/test'

/**
 * Tur 63-D — YERLEŞİM ÖLÇÜMÜ (kullanıcının ekran kuralı; yerlesim-tarama.e2e.ts kullanır). Sayfa İÇİNDE çalışan tek ölçüm
 * işlevi + bekleme/kaydırma yardımcıları. Kurallar:
 *  a) yan yana kartlar: aynı satırdaki öğelerin (grid/flex satırı) içindeki ya da yanındaki boş alan
 *     — boş = (satır yüksekliği − içeriğin dibi); eşik: boş > 120 px VE boş > satırın %25'i
 *  b) yatay taşma: belge kaydırma genişliği > görünür genişlik (+ taşan öğeler)
 *  c) sayfa içinde kendi kaydırma çubuğu olan kutu (dikey her zaman; yatay yalnız tablo içermiyorsa)
 *  d) kesik sütun başlığı: başlık hücresi ya da içindeki öğe scrollWidth > clientWidth (kırpılan taşma)
 *  e) tablo/kart üstündeki açıklama metni ≥2 satıra sarılıyor
 *  f) sayfa/kart başlığı (h1–h4, karar cümlesi) >2 satır ya da > ekran yüksekliğinin %15'i
 *  g) açılır öğe (menü/takvim/pencere kutusu) ekranın solundan/sağından/altından taşıyor (yerlesim-tarama.e2e.ts açar)
 *  h) eylem çubuğunun hemen altında düz açıklama satırı (neden düğmenin ipucunda olmalı)
 *  i) form öğesi (input/select/textarea/tarih aralığı) kendi kartının sınırından taşıyor
 *  j) görünür metin kutuları birbiriyle kesişiyor (aynı kart içi ve komşu kartlar arası)
 *  k) metin kendi kartının/düğmesinin sınırından taşıyor (kırpılmadan)
 *  m) kırpık metin: satırı/metni kesilen öğe üç nokta + tam metne erişim ((i), title, aria) taşımıyor (63-K)
 *  n) yapışık boşluk (Tur 66-A): KAYDIRILMIŞ bir kapta yapışmış öğenin üst kenarı ile kabın görünür üst kenarı (ya da
 *     üstünde yapışmış öğenin alt kenarı) arasında > 2 px bant → alttaki satırlar oradan görünür. Ayrı işlev:
 *     `yapisikBoslukOlc` (çekmece/pencere/alt sayfa dahil BELGENİN tamamında; yerlesim-tarama.e2e.ts çekmecede kaydırıp çağırır)
 *  o) arama ayrı satırda (Tur 67-D, karar: "arama kısmı tek başına"): ≥768'de görünür arama kutusu (`.dui-tarama__kutu`)
 *     en yakın araç/çatı düğme satırıyla AYNI satırda değil (dikey merkezler ±4 px) ya da yakınında düğme satırı yok.
 *     Ayrı işlev: `aramaSatiriOlc` (verilen kökte — sayfa `main`, çekmece `.dui-drawer`; her kutunun kaydını da döndürür)
 *  (l) sayfa yatay kaydırma çubuğu = b)
 * Ölçüm yalnız `main` içinde; çekmece/pencere/menü/gizli (dui-sr) öğe ölçülmez (n hariç).
 */
export type Kural =
  | 'a-bos-alan'
  | 'a-yukseklik-farki'
  | 'b-yatay-tasma'
  | 'c-ic-kaydirma'
  | 'd-kesik-baslik'
  | 'e-sarili-aciklama'
  | 'f-uzun-baslik'
  | 'g-acilir-tasma'
  | 'h-cubuk-alti-aciklama'
  | 'i-form-tasma'
  | 'j-metin-cakisma'
  | 'k-kutu-tasma'
  | 'm-kirpik-metin'
  | 'n-yapisik-bosluk'
  | 'o-arama-ayri-satir'

export interface Bulgu {
  kural: Kural
  secici: string
  olcu: string
}

export const ESIK = { bosPx: 120, bosOran: 0.25, ogeEnAzGenislik: 160, ogeEnAzYukseklik: 100, ogeEnAzKisa: 24 }

/** Sayfa içinde koşar — dışarıdan değişken almaz (Playwright işlevi metin olarak taşır). */
export function sayfadaOlc(esik: typeof ESIK): Bulgu[] {
  const bulgular: Bulgu[] = []
  const kok = document.querySelector('main') ?? document.body
  const DISLA = '.dui-drawer, [role=dialog], [role=menu], [role=listbox], [aria-hidden=true], .dui-sr, [hidden]'
  const TABLO = '[role=grid], [role=table], table'
  const vw = document.documentElement.clientWidth

  const disarida = (el: Element): boolean => !!el.closest(DISLA)
  const gorunur = (el: Element): boolean => {
    const r = el.getBoundingClientRect()
    if (r.width < 2 || r.height < 2) return false
    const s = getComputedStyle(el)
    if (s.visibility === 'hidden' || s.display === 'none' || Number(s.opacity) <= 0) return false
    // Kapalı <details> içeriği (Chrome: ::details-content content-visibility:hidden) ve display:none ata altındaki öğe:
    // getBoundingClientRect gerçek kutu döndürür ama ekranda YOKTUR — ölçülmez (63-G2 yanlış alarm düzeltmesi).
    const cv = (el as Element & { checkVisibility?: (o?: object) => boolean }).checkVisibility
    return cv ? cv.call(el, { visibilityProperty: true, opacityProperty: true }) : true
  }
  const ad = (el: Element): string => {
    const tid = el.getAttribute('data-testid')
    if (tid) return `[data-testid=${tid}]`
    if (el.id && !/^(:|r\d)/.test(el.id) && !el.id.includes(':')) return `#${el.id}`
    const sinif = [...el.classList].filter((c) => !c.includes('--') || c.startsWith('dui-')).slice(0, 2)
    const lbl = el.getAttribute('aria-label')
    return `${el.tagName.toLowerCase()}${sinif.map((c) => `.${c}`).join('')}${lbl ? `[aria-label="${lbl.slice(0, 30)}"]` : ''}`
  }
  const secici = (el: Element): string => {
    const parca: string[] = []
    let e: Element | null = el
    for (let i = 0; e && e !== kok && i < 4; i++, e = e.parentElement) {
      parca.unshift(ad(e))
      if (e.getAttribute('data-testid')) break
    }
    return parca.join(' > ')
  }
  const isaretle = (el: Element, k: Kural) => el.setAttribute('data-yerlesim-bulgu', k)
  const ekle = (el: Element, kural: Kural, olcu: string) => {
    isaretle(el, kural)
    bulgular.push({ kural, secici: secici(el), olcu })
  }
  const px = (n: number) => `${Math.round(n)}px`

  /** öğenin içeriğinin (görünür metin + çizim/denetim öğeleri) en alt noktası; içerik yoksa öğenin üstü */
  const icerikAlti = (el: Element): number => {
    let alt = el.getBoundingClientRect().top
    const yuru = document.createTreeWalker(el, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        if (n.nodeType === Node.ELEMENT_NODE) {
          const e = n as Element
          if (e.matches(DISLA)) return NodeFilter.FILTER_REJECT
          const s = getComputedStyle(e)
          if (s.display === 'none' || s.visibility === 'hidden') return NodeFilter.FILTER_REJECT
        }
        return NodeFilter.FILTER_ACCEPT
      },
    })
    const aralik = document.createRange()
    for (let n: Node | null = yuru.currentNode; n; n = yuru.nextNode()) {
      if (n.nodeType === Node.TEXT_NODE) {
        if (!(n.textContent ?? '').trim()) continue
        aralik.selectNodeContents(n)
        for (const r of aralik.getClientRects()) if (r.width > 1) alt = Math.max(alt, r.bottom)
      } else {
        const e = n as Element
        if (e !== el && e.matches('svg, img, canvas, video, input, select, textarea, button, [role=img], [role=progressbar], hr')) {
          const r = e.getBoundingClientRect()
          if (r.width > 1 && r.height > 1) alt = Math.max(alt, r.bottom)
        }
      }
    }
    return alt
  }

  const hepsi = [...kok.querySelectorAll('*')].filter((e) => !disarida(e))

  // a) yan yana öğeler
  const goruldu = new Set<Element>()
  for (const kap of hepsi) {
    const s = getComputedStyle(kap)
    const satirli = s.display.endsWith('grid') || (s.display.endsWith('flex') && s.flexDirection.startsWith('row'))
    if (!satirli || kap.closest(`${TABLO}, svg, [role=tablist]`) || !gorunur(kap)) continue
    const ogeler = [...kap.children].filter(
      (c) => gorunur(c) && !disarida(c) && c.getBoundingClientRect().width >= esik.ogeEnAzGenislik && c.getBoundingClientRect().height >= esik.ogeEnAzKisa,
    )
    if (ogeler.length < 2) continue
    // satırlara böl: üst kenarı ±4 px aynı olanlar aynı satır
    const satirlar: Element[][] = []
    for (const o of [...ogeler].sort((x, y) => x.getBoundingClientRect().top - y.getBoundingClientRect().top)) {
      const son = satirlar[satirlar.length - 1]
      if (son && Math.abs(son[0].getBoundingClientRect().top - o.getBoundingClientRect().top) <= 4) son.push(o)
      else satirlar.push([o])
    }
    for (const satir of satirlar) {
      if (satir.length < 2) continue
      const ust = Math.min(...satir.map((o) => o.getBoundingClientRect().top))
      const dip = Math.max(...satir.map((o) => o.getBoundingClientRect().bottom))
      const satirH = dip - ust
      // satırın EN UZUN öğesi ≥ ogeEnAzYukseklik olmalı (araç çubuğu satırları ölçülmez); kısa öğe tek başına elenmez —
      // uzun kartın yanındaki 90 px'lik kart da boşluk bırakır (Tur 63-D: Özet "Kontrol altındaki harcama" kaçıyordu)
      if (satirH < esik.ogeEnAzYukseklik) continue
      for (const o of satir) {
        if (goruldu.has(o)) continue
        const r = o.getBoundingClientRect()
        const pb = parseFloat(getComputedStyle(o).paddingBottom) || 0
        const icAlt = icerikAlti(o)
        const kendiBos = Math.max(0, r.bottom - pb - icAlt)
        const kardesFark = Math.max(0, dip - r.bottom)
        const bos = kendiBos + kardesFark
        if (bos > esik.bosPx && bos > esik.bosOran * satirH) {
          goruldu.add(o)
          const komsu = satir.filter((x) => x !== o).map((x) => `${ad(x)} ${px(x.getBoundingClientRect().height)}`).join(', ')
          ekle(
            o,
            kendiBos >= kardesFark ? 'a-bos-alan' : 'a-yukseklik-farki',
            `boş ${px(bos)} / satır ${px(satirH)} (%${Math.round((100 * bos) / satirH)}) · öğe ${px(r.height)}, içerik ${px(icAlt - r.top)} · komşu: ${komsu}`,
          )
        }
      }
    }
  }

  // b) yatay taşma
  const tasma = document.documentElement.scrollWidth - vw
  if (tasma > 0) {
    const tasan = hepsi
      .filter((e) => gorunur(e) && e.getBoundingClientRect().right > vw + 1)
      .filter((e) => {
        for (let p = e.parentElement; p && p !== kok; p = p.parentElement) {
          const ox = getComputedStyle(p).overflowX
          if (ox !== 'visible') return false
        }
        return true
      })
      // en dıştaki taşanlar
      .filter((e, _i, dizi) => !dizi.some((d) => d !== e && d.contains(e)))
      .slice(0, 3)
    if (tasan.length === 0) bulgular.push({ kural: 'b-yatay-tasma', secici: 'html', olcu: `belge ${px(tasma)} taşıyor` })
    for (const e of tasan) ekle(e, 'b-yatay-tasma', `belge ${px(tasma)} taşıyor · öğe sağ kenarı ${px(e.getBoundingClientRect().right)} > ${px(vw)}`)
  }

  // c) iç kaydırma kutuları
  for (const e of hepsi) {
    const s = getComputedStyle(e)
    const dik = /(auto|scroll)/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 2 && e.clientHeight > 20
    const yatay = /(auto|scroll)/.test(s.overflowX) && e.scrollWidth > e.clientWidth + 2 && e.clientWidth > 20
    if (!dik && !yatay) continue
    if (!gorunur(e)) continue
    if (dik) ekle(e, 'c-ic-kaydirma', `dikey: içerik ${px(e.scrollHeight)} / kutu ${px(e.clientHeight)}`)
    else if (!e.closest(TABLO) && !e.querySelector(TABLO))
      ekle(e, 'c-ic-kaydirma', `yatay (tablo değil): içerik ${px(e.scrollWidth)} / kutu ${px(e.clientWidth)}`)
  }

  // d) kesik sütun başlıkları — başlık METNİNİN kırpılan kısmı ölçülür (metin aralığının sağ kenarı, hücre içindeki en
  // yakın kırpan kutunun içerik kenarını aşıyor mu). Kutunun scrollWidth'i değil: sağ kenardaki boyut tutamağı gibi
  // mutlak konumlu süsler scrollWidth'i şişirir ama metni kesmez.
  const aralikD = document.createRange()
  for (const h of hepsi.filter((e) => e.matches('[role=columnheader], th') && gorunur(e))) {
    let enCok = 0
    const yuru = document.createTreeWalker(h, NodeFilter.SHOW_TEXT)
    for (let n = yuru.nextNode(); n; n = yuru.nextNode()) {
      if (!(n.textContent ?? '').trim() || !n.parentElement || !gorunur(n.parentElement) || n.parentElement.closest('.dui-sr')) continue
      aralikD.selectNodeContents(n)
      const r = aralikD.getBoundingClientRect()
      let kirpan: Element | null = null
      for (let p: Element | null = n.parentElement; p; p = p.parentElement) {
        if (getComputedStyle(p).overflowX !== 'visible') { kirpan = p; break }
        if (p === h) break
      }
      if (!kirpan) continue
      const kr = kirpan.getBoundingClientRect()
      const ks = getComputedStyle(kirpan)
      const sag = kr.right - (parseFloat(ks.borderRightWidth) || 0) - (parseFloat(ks.paddingRight) || 0)
      enCok = Math.max(enCok, r.right - sag)
    }
    if (enCok > 1) ekle(h, 'd-kesik-baslik', `"${(h.textContent ?? '').trim().slice(0, 40)}" metni ${px(enCok)} kırpılıyor (alan ${px(h.getBoundingClientRect().width)})`)
  }

  // e) tablo/kart üstünde ≥2 satıra sarılan açıklama metni
  const ICERIK = `${TABLO}, svg, [class*=card], [class*=kart], .dui-panel, [data-testid]`
  const CUMLE = '[data-testid=karar-cumlesi], .dui-sentence, .dui-wiz-sentence__text'
  const altindaIcerikVar = (el: Element): boolean => {
    let e: Element | null = el
    for (let i = 0; e && e !== kok && i < 3; i++, e = e.parentElement) {
      for (let k = e.nextElementSibling; k; k = k.nextElementSibling) if (k.matches(ICERIK) || k.querySelector(ICERIK)) return true
    }
    return false
  }
  // Satır = METİN satırı: yalnız metin düğümlerinin kutuları sayılır (cümle sonundaki (i) düğmesi gibi metinsiz satır içi
  // öğe ayrı satır sayılmaz); dikey ortası mevcut bir satırın içine düşen kutu o satırdır (vertical-align farkı, 63-G2).
  // Tur 63-G3: GÖRÜNEN satır sayılır — satır kesme (line-clamp / overflow) ile öğenin kutusu dışında kalan satırlar
  // kullanıcıya görünmez; kutunun altına düşen metin kutusu sayılmaz (tam metin (i) balonunda).
  const satirSayisi = (el: Element): number => {
    const satirlar: { ust: number; alt: number }[] = []
    // kırpan kutu: metnin kendi atalarından (öğe dahil) taşmayı gizleyen EN YAKIN kutunun altı — satır kesme iç
    // kutuda olabilir (dış kutu dolgu/(i) yüzünden daha uzun)
    const kirpAlt = (n: Node): number => {
      let alt = Infinity
      for (let a = n.parentElement; a; a = a.parentElement) {
        const st = getComputedStyle(a)
        if (st.overflowY !== 'visible' || st.overflow !== 'visible') alt = Math.min(alt, a.getBoundingClientRect().bottom)
        if (a === el) break
      }
      return Math.min(alt, el.getBoundingClientRect().bottom)
    }
    const yuru = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
    for (let n = yuru.nextNode(); n; n = yuru.nextNode()) {
      if (!(n.textContent ?? '').trim() || !n.parentElement || !gorunur(n.parentElement)) continue
      const kutuAlt = kirpAlt(n)
      const aralik = document.createRange()
      aralik.selectNodeContents(n)
      for (const r of aralik.getClientRects()) {
        if (r.width < 2 || r.height < 2) continue
        if (r.top >= kutuAlt - 1) continue
        const orta = (r.top + r.bottom) / 2
        const ayni = satirlar.find((x) => Math.abs(x.ust - r.top) < 4 || (orta > x.ust && orta < x.alt))
        if (ayni) {
          ayni.ust = Math.min(ayni.ust, r.top)
          ayni.alt = Math.max(ayni.alt, r.bottom)
        } else satirlar.push({ ust: r.top, alt: r.bottom })
      }
    }
    return satirlar.length
  }
  for (const e of hepsi) {
    if (!e.matches('p, div, span') || !gorunur(e)) continue
    if (e.closest(`${TABLO}, button, a, label, [role=tab], [role=status], [role=alert], [role=tooltip]`)) continue
    // yalnız metin taşıyan blok (blok çocuğu yok); 40+ karakter
    if ([...e.children].some((c) => !/^(inline|contents)/.test(getComputedStyle(c).display))) continue
    if (getComputedStyle(e).display.startsWith('inline')) continue
    const metin = (e.textContent ?? '').trim()
    if (metin.length < 40) continue
    // kartın İÇİNDEKİ içerik metni (uyarı gövdesi, çubuk notu) değil — kartın/tablonun ÜSTÜNDEKİ açıklama: kart dışında
    // ya da kartın başlık bölgesinde. Büyük puntolu karar/başlık cümlesi (≥18 px) açıklama sayılmaz.
    const kart = e.closest('[class*=card], [class*=kart]')
    if (kart && !e.closest('[class*=head], [class*=baslik], [class*=__ust]')) continue
    if (e.closest('[class*=notice], [class*=hbar]')) continue
    if (parseFloat(getComputedStyle(e).fontSize) >= 18) continue
    // Tur 63-G2: CÜMLE (karar cümlesi, raporun büyüyen cümlesi) açıklama değil içeriktir — f kuralında (≤2 satır) ölçülür
    if (e.matches(CUMLE)) continue
    if (!altindaIcerikVar(e)) continue
    const n = satirSayisi(e)
    if (n >= 2) ekle(e, 'e-sarili-aciklama', `${n} satır · "${metin.slice(0, 60)}${metin.length > 60 ? '…' : ''}"`)
  }

  // f) uzun başlık / cümle
  const vh = window.innerHeight
  for (const e of hepsi) {
    if (!e.matches(`h1, h2, h3, h4, ${CUMLE}`) || !gorunur(e)) continue
    if (e.closest(TABLO)) continue
    const n = satirSayisi(e)
    const h = e.getBoundingClientRect().height
    if (n > 2 || h > 0.15 * vh)
      ekle(e, 'f-uzun-baslik', `${n} satır · ${px(h)} (ekranın %${Math.round((100 * h) / vh)}'i) · "${(e.textContent ?? '').trim().slice(0, 50)}…"`)
  }

  // h) eylem çubuğu altında açıklama satırı
  for (const c of hepsi.filter((e) => e.matches('[role=toolbar]') && gorunur(e))) {
    const kapR = c.getBoundingClientRect()
    const kap = c.closest('.dui-eylem-cubugu, .dui-pageframe__bas, header')
    if (!kap) continue
    for (const t of [...kap.querySelectorAll('p, span, div')]) {
      if (!gorunur(t) || t.closest('[role=toolbar], button, a, h1, h2, h3, [role=menu]')) continue
      if ([...t.children].some((x) => !/^(inline|contents)/.test(getComputedStyle(x).display) || x.matches('button, input, a'))) continue
      const metin = (t.textContent ?? '').trim()
      const r = t.getBoundingClientRect()
      const yatayOrtak = Math.min(r.right, kapR.right) - Math.max(r.left, kapR.left)
      if (metin.length >= 20 && r.top >= kapR.bottom - 2 && yatayOrtak > 20 && !t.parentElement?.closest('p'))
        ekle(t, 'h-cubuk-alti-aciklama', `"${metin.slice(0, 60)}…" eylem çubuğunun altında`)
    }
  }

  // i) form öğesi kartından taşıyor · k) metin kartından/düğmesinden taşıyor
  const KUTU = '.dui-card, [class*=__kutu], .dui-wiz__kutu, .dui-ayar-grup, button, .dui-choice, [class*=choice]'
  const kirpilmis = (e: Element, kap: Element): boolean => {
    // metni taşıyan öğenin KENDİSİ de kırpabilir (ör. üç noktalı tek satır) — kırpılan metin taşmaz, kesilir
    for (let p: Element | null = e; p && p !== kap; p = p.parentElement) if (getComputedStyle(p).overflowX !== 'visible') return true
    return getComputedStyle(kap).overflowX !== 'visible'
  }
  for (const f of hepsi.filter((e) => e.matches('input:not([type=checkbox]):not([type=radio]):not([type=hidden]), select, textarea, .dui-daterange, .dui-input') && gorunur(e))) {
    const kap = f.parentElement?.closest(KUTU)
    if (!kap || kap.matches('button') || kirpilmis(f, kap)) continue
    const fr = f.getBoundingClientRect()
    const kr = kap.getBoundingClientRect()
    const tas = Math.max(kr.left - fr.left, fr.right - kr.right)
    if (tas > 1) ekle(f, 'i-form-tasma', `form öğesi kartından ${px(tas)} taşıyor (kart ${ad(kap)})`)
  }
  const metinAraligi = document.createRange()
  const metinKutulari: { el: Element; r: DOMRect }[] = []
  for (const kap of hepsi.filter((e) => e.matches(KUTU) && gorunur(e))) {
    if (kap.closest(TABLO)) continue
    const kr = kap.getBoundingClientRect()
    const yuru = document.createTreeWalker(kap, NodeFilter.SHOW_TEXT)
    let enCok = 0
    let tasan: Element | null = null
    for (let n = yuru.nextNode(); n; n = yuru.nextNode()) {
      const el = n.parentElement
      if (!el || !(n.textContent ?? '').trim() || !gorunur(el) || el.closest(DISLA) || el.closest(KUTU) !== kap) continue
      if (kirpilmis(el, kap)) continue
      metinAraligi.selectNodeContents(n)
      for (const r of metinAraligi.getClientRects()) {
        const t = Math.max(kr.left - r.left, r.right - kr.right, r.bottom - kr.bottom, kr.top - r.top)
        if (t > enCok) {
          enCok = t
          tasan = el
        }
      }
    }
    if (enCok > 2 && tasan) ekle(tasan, 'k-kutu-tasma', `metin ${ad(kap)} sınırından ${px(enCok)} taşıyor`)
  }

  const yapiskanBellek = new Map<Element, boolean>()
  const yapiskan = (el: Element | null): boolean => {
    if (!el || el === document.body) return false
    const b = yapiskanBellek.get(el)
    if (b !== undefined) return b
    const pos = getComputedStyle(el).position
    const v = pos === 'sticky' || pos === 'fixed' || yapiskan(el.parentElement)
    yapiskanBellek.set(el, v)
    return v
  }
  // j) metin kutuları kesişiyor — her metin düğümünün satır kutuları; aynı öğenin kendi satırları karşılaştırılmaz
  const yuruJ = document.createTreeWalker(kok, NodeFilter.SHOW_TEXT)
  for (let n = yuruJ.nextNode(); n; n = yuruJ.nextNode()) {
    const el = n.parentElement
    if (!el || !(n.textContent ?? '').trim() || el.closest(`${DISLA}, ${TABLO}, svg`) || !gorunur(el)) continue
    // yapışkan/sabit kutudaki metin sona kaydırılmış sayfada akan içeriğin ÜSTÜNDE durur — tasarım gereği, çakışma sayılmaz
    if (yapiskan(el)) continue
    metinAraligi.selectNodeContents(n)
    for (const ham of metinAraligi.getClientRects()) {
      // kırpan atalar (öğenin kendisi dahil) metin kutusunu keser — görünmeyen kısım çakışma sayılmaz
      let r: DOMRect | null = DOMRect.fromRect(ham)
      for (let a: Element | null = el; a && r && a !== document.body; a = a.parentElement) {
        const s = getComputedStyle(a)
        if (s.overflowX === 'visible' && s.overflowY === 'visible') continue
        const k = a.getBoundingClientRect()
        const sol = Math.max(r.left, k.left)
        const ust = Math.max(r.top, k.top)
        const sag = Math.min(r.right, k.right)
        const alt = Math.min(r.bottom, k.bottom)
        r = sag - sol > 2 && alt - ust > 2 ? new DOMRect(sol, ust, sag - sol, alt - ust) : null
      }
      if (r && r.width > 2 && r.height > 2) metinKutulari.push({ el, r })
    }
  }
  metinKutulari.sort((a, b) => a.r.top - b.r.top)
  const cakisan = new Set<Element>()
  for (let i = 0; i < metinKutulari.length && cakisan.size < 10; i++) {
    const a = metinKutulari[i]!
    for (let j = i + 1; j < metinKutulari.length; j++) {
      const b = metinKutulari[j]!
      if (b.r.top >= a.r.bottom - 2) break
      if (a.el === b.el || a.el.contains(b.el) || b.el.contains(a.el)) continue
      const ox = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left)
      const oy = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top)
      if (ox > 2 && oy > 3 && !cakisan.has(a.el)) {
        cakisan.add(a.el)
        ekle(a.el, 'j-metin-cakisma', `"${(a.el.textContent ?? '').trim().slice(0, 30)}" ↔ "${(b.el.textContent ?? '').trim().slice(0, 30)}" ${px(ox)}×${px(oy)} kesişiyor`)
      }
    }
  }

  // m) kırpık metin (Tur 63-K, DOGRULAMA-63-SON Ş2): metni kesilen öğe (line-clamp / text-overflow / overflow:hidden ile
  // kutusunun dışında kalan metin) ancak (a) üç nokta GÖRÜNÜR (text-overflow: ellipsis, -webkit-line-clamp ya da metin
  // "…" ile biter) VE (b) tam metin ERİŞİLEBİLİR (title / aria-describedby / aria-label zincirde, ya da kırpan kutunun
  // yanında (i) — .dui-bilgi / "Bilgi" etiketli düğme) ise geçer. Sütun başlığı d kuralındadır, burada sayılmaz.
  const KIRPAR = new Set(['hidden', 'clip'])
  const IPUCU = '.dui-bilgi, .dui-bilgi__btn, [aria-label*="Bilgi"], [aria-label*="bilgi"], [aria-label*="tamamı"]'
  const kirpikGoruldu = new Set<Element>()
  const yuruM = document.createTreeWalker(kok, NodeFilter.SHOW_TEXT)
  for (let n = yuruM.nextNode(); n; n = yuruM.nextNode()) {
    const el = n.parentElement
    const metin = (n.textContent ?? '').trim()
    if (!el || !metin || el.closest(`${DISLA}, th, [role=columnheader], svg`) || !gorunur(el)) continue
    // kırpan kutu: metnin kendisi ya da en yakın 3 atasından taşmayı GİZLEYEN ilki (auto/scroll kaydırır, c kuralı)
    let kirpan: Element | null = null
    const zincir: Element[] = []
    for (let a: Element | null = el, i = 0; a && i < 4; a = a.parentElement, i++) {
      zincir.push(a)
      const s = getComputedStyle(a)
      if (KIRPAR.has(s.overflowX) || KIRPAR.has(s.overflowY)) {
        kirpan = a
        break
      }
      if (a === kok) break
    }
    if (!kirpan || kirpikGoruldu.has(kirpan)) continue
    const kr = kirpan.getBoundingClientRect()
    const ks = getComputedStyle(kirpan)
    // Tur 64-B: kırpma EKSEN başınadır — `overflow-x: auto; overflow-y: hidden` (sayfa tablosu gövdesi) yatayda KAYDIRIR,
    // sağda kalan hücre kesik değil kaydırılabilir (yanlış alarm: dui-table__govde "426"/"8"/"%17,5"/"—")
    const yatayKirpar = KIRPAR.has(ks.overflowX)
    const dikeyKirpar = KIRPAR.has(ks.overflowY)
    metinAraligi.selectNodeContents(n)
    // üç noktalı tek satırda Chrome metin kutusunu kutuya kadar verir — kesik olduğunu scrollWidth söyler (TekSatirMetin gibi)
    const kesik =
      [...metinAraligi.getClientRects()].some(
        (r) => r.width > 1 && ((yatayKirpar && (r.right > kr.right + 2 || r.left < kr.left - 2)) || (dikeyKirpar && r.bottom > kr.bottom + 2)),
      ) ||
      (yatayKirpar && ks.textOverflow === 'ellipsis' && kirpan.scrollWidth > kirpan.clientWidth + 1)
    if (!kesik) continue
    kirpikGoruldu.add(kirpan)
    const ucNokta =
      metin.endsWith('…') ||
      zincir.some((a) => {
        const s = getComputedStyle(a) as CSSStyleDeclaration & { webkitLineClamp?: string }
        return s.textOverflow === 'ellipsis' || (!!s.webkitLineClamp && s.webkitLineClamp !== 'none')
      })
    const etiketli = [...zincir, kirpan.parentElement].some(
      (a) => !!a && ['title', 'aria-describedby', 'aria-label'].some((x) => (a.getAttribute(x) ?? '').trim() !== ''),
    )
    const yanindaBilgi = [kirpan.parentElement, kirpan.parentElement?.parentElement].some((a) => !!a && a !== kok && !a.contains(kok) && !!a.querySelector(IPUCU))
    const eksik = [!ucNokta && 'üç nokta yok', !(etiketli || yanindaBilgi) && 'tam metne erişim yok ((i)/title yok)'].filter(Boolean)
    if (eksik.length) ekle(kirpan, 'm-kirpik-metin', `${eksik.join(' · ')} · "${metin.slice(0, 50)}${metin.length > 50 ? '…' : ''}"`)
  }

  return bulgular
}

/**
 * n) yapışık boşluk (Tur 66-A, kullanıcı ekranı: sipariş çekmecesi › Kalemler, arama kutusunun ÜSTÜNDE ~16 px bant). Sayfa
 * İÇİNDE koşar. Kaydırılmış (scrollTop > 0) her kapta, en yakın kaydıran atası o kap olan ve YAPIŞMIŞ (normal akış
 * konumundan aşağı itilmiş) `position: sticky` öğe için boşluk = öğenin üstü − taban; taban = kabın görünür üst kenarı
 * (border içi) ya da aynı kapta yatayda örtüşen, üstünde yapışmış öğelerin en alt kenarı. Boşluk > `esikPx` → bulgu.
 * Normal akış konumu öğe bir anlığına `position: static` yapılarak okunur (yapışık öğe kardeşlerin yerleşimini değiştirmez).
 */
export function yapisikBoslukOlc(esikPx: number): Bulgu[] {
  const bulgular: Bulgu[] = []
  const px = (n: number) => `${Math.round(n)}px`
  const ad = (el: Element): string => {
    const tid = el.getAttribute('data-testid')
    if (tid) return `[data-testid=${tid}]`
    if (el.id && !el.id.includes(':')) return `#${el.id}`
    const sinif = [...el.classList].filter((c) => !c.includes('--') || c.startsWith('dui-')).slice(0, 2)
    return `${el.tagName.toLowerCase()}${sinif.map((c) => `.${c}`).join('')}`
  }
  const kaydiranMi = (el: Element): boolean => {
    const s = getComputedStyle(el)
    return !['visible', 'clip'].includes(s.overflowY) || !['visible', 'clip'].includes(s.overflowX)
  }
  const kaydiranAta = (el: Element): Element | null => {
    for (let a = el.parentElement; a; a = a.parentElement) if (kaydiranMi(a)) return a
    return null
  }
  const kaplar = [...document.querySelectorAll('*')].filter((k) => {
    if (k.scrollTop < 1) return false
    const s = getComputedStyle(k)
    return (s.overflowY === 'auto' || s.overflowY === 'scroll') && k.scrollHeight > k.clientHeight + 1
  })
  for (const kap of kaplar) {
    const kr = kap.getBoundingClientRect()
    const kapUst = kr.top + kap.clientTop
    const yapismis: { el: Element; r: DOMRect }[] = []
    for (const el of kap.querySelectorAll('*')) {
      const s = getComputedStyle(el)
      if (s.position !== 'sticky' || s.top === 'auto' || s.display === 'none' || s.visibility === 'hidden') continue
      if (kaydiranAta(el) !== kap) continue
      const r = el.getBoundingClientRect()
      if (r.width < 2 || r.height < 2 || r.bottom <= kapUst || r.top >= kr.bottom) continue
      const h = el as HTMLElement
      const eski = h.style.getPropertyValue('position')
      const onc = h.style.getPropertyPriority('position')
      h.style.setProperty('position', 'static', 'important')
      const akis = h.getBoundingClientRect().top
      if (eski) h.style.setProperty('position', eski, onc)
      else h.style.removeProperty('position')
      if (r.top - akis > 0.5) yapismis.push({ el, r })
    }
    for (const { el, r } of yapismis) {
      let taban = kapUst
      for (const u of yapismis) {
        if (u.el === el || u.el.contains(el) || el.contains(u.el)) continue
        const yatay = Math.min(u.r.right, r.right) - Math.max(u.r.left, r.left)
        if (yatay > 1 && u.r.bottom <= r.top + esikPx && u.r.bottom > taban) taban = u.r.bottom
      }
      const bosluk = r.top - taban
      if (bosluk > esikPx) {
        el.setAttribute('data-yerlesim-bulgu', 'n-yapisik-bosluk')
        bulgular.push({
          kural: 'n-yapisik-bosluk',
          secici: `${ad(kap)} > ${ad(el)}`,
          olcu: `yapışık öğenin üstünde ${px(bosluk)} bant (taban ${taban === kapUst ? 'kabın üst kenarı' : 'üstteki yapışık öğe'}, top: ${getComputedStyle(el).top})`,
        })
      }
    }
  }
  return bulgular
}

/** Arama kutusu kaydı (envanter): nerede çizildi, en yakın düğme satırına dikey merkez farkı, aynı satırda mı. */
export interface AramaKaydi {
  kutu: string
  /** kutunun yuvası: `arama` (sayfanın araç satırı) · `cati-arama` (tablonun çatısı) · `yerinde` */
  yer: string
  /** en yakın düğmenin dikey merkez farkı (px); düğme yoksa null */
  fark: number | null
  dugme: string | null
  ayni: boolean
}

/**
 * o) arama ayrı satırda (Tur 67-D). Sayfa İÇİNDE koşar; `kokSecici` altındaki (sayfa: `main`, çekmece: `.dui-drawer`)
 * görünür her `.dui-tarama__kutu` için kapsam = kutunun kartı ya da sayfa çerçevesi (kök içinde). Kapsamdaki görünür
 * düğme satırı düğmeleri (çatı araçları, "⋯", araç çubuğu; tablo, sekme, menü, (i) ve kutunun kendi "temizle"si hariç)
 * arasında dikey merkezi kutununkine ±`esikPx` olan yoksa bulgu. Pencere genişliği < 768 (telefon, 64-A düzeni) ölçülmez — boş döner.
 */
export function aramaSatiriOlc(a: { kokSecici: string; esikPx: number }): { kutular: AramaKaydi[]; bulgular: Bulgu[] } {
  const kutular: AramaKaydi[] = []
  const bulgular: Bulgu[] = []
  if (window.innerWidth < 768) return { kutular, bulgular }
  // birden çok eşleşmede SONUNCUSU (üstteki çekmece)
  const kokler = document.querySelectorAll(a.kokSecici)
  const kok = kokler[kokler.length - 1]
  if (!kok) return { kutular, bulgular }
  const gorunur = (el: Element): boolean => {
    const r = el.getBoundingClientRect()
    if (r.width < 2 || r.height < 2) return false
    const cv = (el as Element & { checkVisibility?: (o?: object) => boolean }).checkVisibility
    return cv ? cv.call(el, { visibilityProperty: true, opacityProperty: true }) : true
  }
  const DISARI = '[role=grid], [role=table], table, [role=tablist], [role=menu], [role=listbox], .dui-sr, [hidden], [aria-hidden=true], .dui-bilgi'
  // düğme SATIRI: tablo çatısının araçları (Görünüm · Filtre ekle · Sütunlar · Excel), sayfa eylemleri ("⋯"), araç çubuğu —
  // satırdaki süzgeç segmenti ya da cümlenin (i)'si düğme satırı sayılmaz (satır sarınca yanlış "aynı satır" vermesin)
  const ARAC = '.dui-cati__sag, .dui-ritim__son, .dui-pageactions, .dui-pageframe__eylemler, [role=toolbar]'
  const ad = (el: Element): string => {
    const tid = el.getAttribute('data-testid') ?? el.querySelector('[data-testid]')?.getAttribute('data-testid')
    if (tid) return `[data-testid=${tid}]`
    const lbl = el.getAttribute('aria-label') ?? (el.textContent ?? '').trim().slice(0, 24)
    return `${el.tagName.toLowerCase()}${lbl ? `[${lbl}]` : ''}`
  }
  const merkez = (el: Element) => {
    const r = el.getBoundingClientRect()
    return (r.top + r.bottom) / 2
  }
  for (const kutu of kok.querySelectorAll('.dui-tarama__kutu')) {
    if (!gorunur(kutu) || kutu.closest('.dui-sr, [hidden], [aria-hidden=true]')) continue
    let kapsam: Element = kutu.closest('.dui-card') ?? kutu.closest('.dui-pageframe') ?? kok
    if (!kok.contains(kapsam)) kapsam = kok
    const m = merkez(kutu)
    let enYakin: { el: Element; fark: number } | null = null
    for (const b of kapsam.querySelectorAll('button, [role=button]')) {
      if (kutu.contains(b) || !b.closest(ARAC) || b.closest(DISARI) || !gorunur(b)) continue
      const fark = merkez(b) - m
      if (!enYakin || Math.abs(fark) < Math.abs(enYakin.fark)) enYakin = { el: b, fark }
    }
    const ayni = !!enYakin && Math.abs(enYakin.fark) <= a.esikPx
    const kayit: AramaKaydi = {
      kutu: ad(kutu),
      yer: kutu.parentElement?.getAttribute('data-yuva') ?? 'yerinde',
      fark: enYakin ? Math.round(enYakin.fark) : null,
      dugme: enYakin ? ad(enYakin.el) : null,
      ayni,
    }
    kutular.push(kayit)
    if (!ayni) {
      kutu.setAttribute('data-yerlesim-bulgu', 'o-arama-ayri-satir')
      bulgular.push({
        kural: 'o-arama-ayri-satir',
        secici: kayit.kutu,
        olcu: enYakin
          ? `arama kutusu tek başına satırda: en yakın düğme ${kayit.dugme} dikey merkez farkı ${kayit.fark}px (> ${a.esikPx}) · yer ${kayit.yer}`
          : `arama kutusu tek başına: kapsamda (kart/sayfa) düğme satırı yok · yer ${kayit.yer}`,
      })
    }
  }
  return { kutular, bulgular }
}

/** Yükleme iskeleti/meşgul işaretleri kalkana, ağ susana dek bekler (en çok ~8 sn; kalkmazsa son hâl ölçülür). */
export async function oturmasiniBekle(p: Page): Promise<void> {
  await p.waitForLoadState('networkidle').catch(() => undefined)
  await expect
    .poll(() => p.locator('main [class*=skeleton], main [aria-busy=true]').count(), { timeout: 8_000 })
    .toBe(0)
    .catch(() => undefined)
  await p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
}

/** Sayfanın sonuna dek kaydırır (geç yüklenen içerik için yükseklik iki kez aynı kalana dek, en çok 6 adım). */
export async function sonaKaydir(p: Page): Promise<void> {
  let onceki = -1
  for (let i = 0; i < 6; i++) {
    const h = await p.evaluate(() => {
      window.scrollTo(0, document.documentElement.scrollHeight)
      return document.documentElement.scrollHeight
    })
    if (h === onceki) break
    onceki = h
    await p.waitForTimeout(250)
    await p.waitForLoadState('networkidle').catch(() => undefined)
  }
}
