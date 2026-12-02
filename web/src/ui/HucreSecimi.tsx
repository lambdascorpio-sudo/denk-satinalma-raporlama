/**
 * Denk UI — TÜM tablolarda hücre seçimi + kopyala + topla (U43, karar 2026-10-07: "istisnasız tüm tablolar").
 *
 * Tek ortak çözüm: uygulama kökünde bir kez bağlanan `<HucreSecimiKatmani />`, belgedeki HER tabloyu (`<table>`,
 * `role="grid"`, `role="table"`) DOM üzerinden tanır — liste ızgarası (DataTable), MiniTable, GroupTable, elle yazılmış
 * `dui-ptable`, çekmece / pencere / kart içindeki tablolar. Yeni tablo ek kod olmadan kapsanır; kaçmaması
 * `test/u43-hucre-secimi-ekran.test.tsx` detektörüyle bekçilenir. Kapatma yalnız `data-hucre-secimi="kapali"`
 * (takvim ızgarası gibi tablo olmayan tablolar; detektörün izin listesinde).
 *
 * Etkileşim (tek tık = mevcut davranış, çekmece açar):
 *  - sürükle → aralık · Shift+tık → çapadan aralık · Ctrl/Cmd+tık(+sürükle) → ek aralık
 *  - SEÇİM KUTULU tabloda (W43, DENETIM 3) satıra Shift/Ctrl/Cmd+tık = SATIR seçimi (tablonun kendi işi); hücre seçimi
 *    yalnız sürükleyerek (Shift+sürükle çapadan genişletir, Ctrl/Cmd+sürükle ek aralık)
 *  - bağlantı/düğme üzerinde Ctrl/Cmd+tık tarayıcıya kalır (yeni sekme) — hücre seçimi başlamaz
 *  - görünmeyen hücre (tablette gizlenen öncelik-3 sütunu) seçime, panoya ve toplama girmez
 *  - sütun başlığına tık (sıralama düğmesi dışında) ya da Alt+tık → sütunun tamamı (görünen/süzülen satırlar;
 *    sanal ızgarada `hucreVerisiKaydet` ile verinin tamamı)
 *  - Shift+ok → aralığı genişlet · Esc → temizle · Ctrl+C → seçim TSV olarak panoya (sayı ham, Türkçe ondalık)
 *  - seçim varken tablonun altında şerit: "Seçili N hücre · Toplam X · Ortalama Y · Sayı Z"
 *  - telefonda (MQ_PHONE) ve dokunmada kapalı (uzun bas satır seçer — çakışma yok)
 * Seçili hücre: `aria-selected="true"` + `data-hucre-secili`; renk seçili satırla aynı token (accent-tint).
 */
import { useEffect, useMemo, useState, useSyncExternalStore, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { Icon } from './Icon'
import { MQ_PHONE } from './useMedia'
import { birlesim, ozetle, ozetMetni, tsv, type Aralik, type Hucre, type HucreDegeri } from './hucreHesap'

export const TABLO_SECICI = 'table, [role="grid"], [role="table"], [role="treegrid"]'
export const HUCRE_SECICI = 'td, th, [role="gridcell"], [role="cell"], [role="columnheader"], [role="rowheader"]'
export const KAPALI_SECICI = '[data-hucre-secimi="kapali"]'
/** Bu öğelerde basış kendi işini yapar (yazma, kutu, sütun genişliği) — seçim başlamaz. */
const ETKILESIMLI = 'input, textarea, select, [contenteditable="true"], [role="checkbox"], [role="switch"], [role="separator"], label'
/** Düğme/bağlantı: düz tık kendi işini yapar; değiştirici tuşla (Shift/Ctrl/Alt) seçim kazanır. */
const DUGME = 'a[href], button, [role="button"], [role="link"], summary'
const SERIT = '.dui-hucre-seridi'

/** Sanal kaydırmalı ızgara: EKRANDA OLMAYAN satırların değeri veriden (ekrandaki hücre her zaman gördüğün metinden
 *  okunur — birimi/para birimi dahil). `hucre` → undefined: o konum hücre değil (ör. seçim kutusu sütunu). Veriden
 *  gelen değerin birimi bilinmiyorsa (metinsiz ham sayı) ayrı sınıftır: ekrandaki birimli hücreyle toplanmaz. */
export interface VeriSaglayici {
  satirSayisi: number
  hucre: (r: number, c: number) => HucreDegeri | undefined
}
const saglayicilar = new WeakMap<Element, VeriSaglayici>()
export function hucreVerisiKaydet(kok: Element, s: VeriSaglayici): () => void {
  saglayicilar.set(kok, s)
  return () => {
    if (saglayicilar.get(kok) === s) saglayicilar.delete(kok)
  }
}
/** Bileşen kancası: `ref` kökü (role=grid kabı) için veri sağlayıcıyı kaydeder; null → DOM'dan okunur. */
export function useHucreVerisi(ref: RefObject<Element | null>, s: VeriSaglayici | null) {
  useEffect(() => {
    const el = ref.current
    if (!el || !s) return
    return hucreVerisiKaydet(el, s)
  }, [ref, s])
}

// ─── DOM → koordinat ─────────────────────────────────────────────────────────────────────────────────────────────
const gorunur = (el: Element) => {
  const st = window.getComputedStyle(el)
  return st.display !== 'none' && st.visibility !== 'hidden'
}
const satirHucreleri = (row: Element) => Array.from(row.children).filter((x) => x.matches(HUCRE_SECICI))
const gridSatirlari = (kok: Element) => Array.from(kok.querySelectorAll('[role="row"]')).filter((r) => r.closest(TABLO_SECICI) === kok)
function satirNo(kok: Element, row: Element): number {
  const ri = row.getAttribute('aria-rowindex')
  return ri ? Number(ri) - 2 : gridSatirlari(kok).indexOf(row)
}
const baslikMi = (h: Element) => h.getAttribute('role') === 'columnheader' || (h.tagName === 'TH' && !!h.closest('thead'))

function konum(kok: Element, h: Element): Hucre | null {
  if (kok instanceof HTMLTableElement) {
    const tr = h.parentElement
    if (!(tr instanceof HTMLTableRowElement)) return null
    let c = 0
    for (const x of Array.from(tr.cells)) {
      if (x === h) return { r: tr.rowIndex, c }
      c += x.colSpan || 1
    }
    return null
  }
  const row = h.closest('[role="row"]')
  if (!row || row.closest(TABLO_SECICI) !== kok) return null
  const c = satirHucreleri(row).indexOf(h)
  return c < 0 ? null : { r: satirNo(kok, row), c }
}

interface Izgara {
  /** yalnız GÖRÜNEN hücreler (gizli sütun — tablet öncelik-3 — seçime/panoya/toplama girmez, W43) */
  hucreler: Map<string, Element>
  /** ekranda gizli olan sütunlar: sanal ızgarada ekranda olmayan satırların aynı sütunu da veriden okunmaz */
  gizli: Set<number>
  /** sütun seçimine giren veri satırları (başlık, alt toplam, ara toplam satırı hariç) */
  govde: number[]
  enCokSutun: number
}
function izgaraOku(kok: Element): Izgara {
  const hucreler = new Map<string, Element>()
  const govde: number[] = []
  const gizli = new Set<number>()
  let enCokSutun = 0
  const koy = (k: string, c: number, x: Element) => {
    if (gorunur(x)) hucreler.set(k, x)
    else gizli.add(c)
  }
  if (kok instanceof HTMLTableElement) {
    for (const tr of Array.from(kok.rows)) {
      if (!gorunur(tr)) continue
      let c = 0
      for (const x of Array.from(tr.cells)) {
        koy(`${tr.rowIndex}:${c}`, c, x)
        c += x.colSpan || 1
      }
      enCokSutun = Math.max(enCokSutun, c - 1)
      if (tr.parentElement?.tagName === 'TBODY' && !tr.hasAttribute('data-hucre-ozet')) govde.push(tr.rowIndex)
    }
  } else {
    for (const row of gridSatirlari(kok)) {
      if (!gorunur(row)) continue
      const hs = satirHucreleri(row)
      const r = satirNo(kok, row)
      hs.forEach((x, c) => koy(`${r}:${c}`, c, x))
      enCokSutun = Math.max(enCokSutun, hs.length - 1)
      if (!hs.some(baslikMi) && !row.hasAttribute('data-hucre-ozet')) govde.push(r)
    }
  }
  return { hucreler, gizli, govde, enCokSutun }
}

const metinOku = (el: Element) => ((el as HTMLElement).innerText ?? el.textContent ?? '').replace(/\s+/g, ' ').trim()

function degerOku(kok: Element, iz: Izgara, h: Hucre): HucreDegeri | undefined {
  if (iz.gizli.has(h.c)) return undefined
  const s = saglayicilar.get(kok)
  const el = iz.hucreler.get(`${h.r}:${h.c}`)
  if (s && h.r >= 0) {
    if (h.r >= s.satirSayisi) return undefined
    const d = s.hucre(h.r, h.c)
    if (d === undefined) return undefined
    return el ? { metin: metinOku(el) } : d
  }
  return el ? { metin: metinOku(el) } : undefined
}

// ─── Seçim durumu (tek etkin seçim, belge genelinde) ────────────────────────────────────────────────────────────
interface Durum {
  kok: Element
  araliklar: Aralik[]
}
let durum: Durum | null = null
const dinleyiciler = new Set<() => void>()
const isaretli = new Set<Element>()
let gozcu: MutationObserver | null = null
let isaretSirada = false

function icerir(d: Durum, r: number, c: number) {
  return d.araliklar.some(
    (a) => r >= Math.min(a.capa.r, a.uc.r) && r <= Math.max(a.capa.r, a.uc.r) && c >= Math.min(a.capa.c, a.uc.c) && c <= Math.max(a.capa.c, a.uc.c),
  )
}

function isaretle() {
  isaretSirada = false
  for (const el of isaretli) {
    el.removeAttribute('data-hucre-secili')
    el.removeAttribute('aria-selected')
  }
  isaretli.clear()
  const d = durum
  if (!d) return
  if (!d.kok.isConnected) {
    ayarla(null)
    return
  }
  for (const [k, el] of izgaraOku(d.kok).hucreler) {
    const [r, c] = k.split(':').map(Number) as [number, number]
    if (!icerir(d, r, c)) continue
    el.setAttribute('data-hucre-secili', '')
    el.setAttribute('aria-selected', 'true')
    isaretli.add(el)
  }
}
function isaretIste() {
  if (isaretSirada) return
  isaretSirada = true
  ;(window.requestAnimationFrame ?? ((f: FrameRequestCallback) => window.setTimeout(f, 0)))(() => isaretle())
}

function ayarla(d: Durum | null) {
  const eski = durum?.kok
  durum = d
  if (eski !== d?.kok) {
    gozcu?.disconnect()
    gozcu = null
    if (d && typeof MutationObserver !== 'undefined') {
      // sanal kaydırma / yeniden çizim hücreleri yeniden yaratır: işaret yeniden uygulanır (öznitelik izlenmez — döngü yok)
      gozcu = new MutationObserver(isaretIste)
      gozcu.observe(d.kok, { childList: true, subtree: true })
    }
  }
  isaretle()
  dinleyiciler.forEach((f) => f())
}
const abone = (f: () => void) => {
  dinleyiciler.add(f)
  return () => {
    dinleyiciler.delete(f)
  }
}
const anlik = () => durum

/** Seçimdeki hücreler ve değerleri (sıra: satır, sütun). */
function secimHucreleri(d: Durum): { hucre: Hucre; deger: HucreDegeri }[] {
  const iz = izgaraOku(d.kok)
  const out: { hucre: Hucre; deger: HucreDegeri }[] = []
  for (const h of birlesim(d.araliklar)) {
    const v = degerOku(d.kok, iz, h)
    if (v) out.push({ hucre: h, deger: v })
  }
  return out
}

/** Seçimin TSV'si (Excel'e yapıştırılır); seçim yoksa null. */
export function seciliTsv(): string | null {
  if (!durum) return null
  const l = secimHucreleri(durum)
  const m = new Map(l.map((x) => [`${x.hucre.r}:${x.hucre.c}`, x.deger]))
  return tsv(
    l.map((x) => x.hucre),
    (h) => m.get(`${h.r}:${h.c}`) ?? '',
  )
}
export function hucreSeciminiTemizle() {
  if (durum) ayarla(null)
}

function sutunAraligi(kok: Element, c: number): Aralik | null {
  const s = saglayicilar.get(kok)
  if (s) return s.satirSayisi > 0 ? { capa: { r: 0, c }, uc: { r: s.satirSayisi - 1, c } } : null
  const g = izgaraOku(kok).govde
  if (!g.length) return null
  return { capa: { r: Math.min(...g), c }, uc: { r: Math.max(...g), c } }
}

// ─── Olaylar ──────────────────────────────────────────────────────────────────────────────────────────────────────
/** Satırları seçim kutulu tablo mu? (DataTable `aria-multiselectable`; elle tabloda satırdaki kutu) */
function satirSecimli(kok: Element, h: Element): boolean {
  if (kok.getAttribute('aria-multiselectable') === 'true') return true
  const row = h.closest('tr, [role="row"]')
  return !!row?.querySelector('input[type="checkbox"], [role="checkbox"]')
}

const telefon = () => typeof window.matchMedia === 'function' && window.matchMedia(MQ_PHONE).matches
const yaziAlani = (el: Element | null) => !!el && !!el.closest('input, textarea, select, [contenteditable="true"]')

function kopyala(metin: string) {
  let yazildi = false
  const dinle = (e: ClipboardEvent) => {
    e.clipboardData?.setData('text/plain', metin)
    e.preventDefault()
    yazildi = true
  }
  document.addEventListener('copy', dinle, true)
  try {
    document.execCommand?.('copy')
  } catch {
    /* eski tarayıcı: aşağıdaki yol */
  } finally {
    document.removeEventListener('copy', dinle, true)
  }
  if (!yazildi) void navigator.clipboard?.writeText(metin).catch(() => undefined)
}

function olaylariBagla(): () => void {
  // `mod`: seçim kutulu tabloda değiştiricili basış — kıpırdamazsa tık tablonun satır seçimine kalır, sürüklenirse hücre seçer
  let bekleyen: { kok: Element; h: Hucre; mod?: 'shift' | 'ekle' } | null = null
  let sonBasilan: { kok: Element; h: Hucre } | null = null // Shift+tık çapası (seçim yokken)
  let surukle = false
  let bastir = false
  const surukleBitir = () => {
    surukle = false
    bekleyen = null
    document.documentElement.classList.remove('dui-hucre-surukle')
  }
  const hucreBul = (t: EventTarget | null) => {
    const el = t instanceof Element ? t : null
    const h = el?.closest(HUCRE_SECICI) ?? null
    const kok = h?.closest(TABLO_SECICI) ?? null
    if (!h || !kok || kok.closest(KAPALI_SECICI)) return null
    const k = konum(kok, h)
    return k ? { el, h, kok, k } : null
  }

  const basis = (e: MouseEvent) => {
    if (e.button !== 0) return
    const t = e.target instanceof Element ? e.target : null
    if (t?.closest(SERIT)) return
    const b = telefon() ? null : hucreBul(e.target)
    if (!b) {
      if (durum && !(t && durum.kok.contains(t))) ayarla(null)
      return
    }
    const { el, h, kok, k } = b
    if (el?.closest(ETKILESIMLI)) return
    const mod = e.shiftKey || e.ctrlKey || e.metaKey || e.altKey
    const dugme = !!el?.closest(DUGME)
    const ekle = e.ctrlKey || e.metaKey
    if (dugme && (!mod || ekle)) return // sıralama düğmesi, varlık bağlantısı: kendi işi; Ctrl/Cmd+tık tarayıcının (yeni sekme)
    const onceki = durum && durum.kok === kok ? durum.araliklar : []
    if (baslikMi(h) && (e.altKey || !dugme)) {
      const a = sutunAraligi(kok, k.c)
      if (a) {
        // Tur 63-A: taşınabilir başlıkta (sürükle-bırak ile sütun yeri) varsayılan engellenmez — engellenirse tarayıcı
        // sürüklemeyi hiç başlatmaz; sütun seçimi yine yapılır
        if (!h.closest('[draggable="true"]')) e.preventDefault()
        bastir = true
        ayarla({ kok, araliklar: ekle ? [...onceki, a] : [a] })
      }
      return
    }
    if ((e.shiftKey || ekle) && !e.altKey && satirSecimli(kok, h)) {
      // W43: seçim kutulu tabloda Shift/Ctrl+tık satır seçimidir — engellenmez; yalnız sürüklenirse hücre seçimi olur
      bekleyen = { kok, h: k, mod: e.shiftKey ? 'shift' : 'ekle' }
      return
    }
    const capa = onceki.length ? onceki[onceki.length - 1]!.capa : sonBasilan?.kok === kok ? sonBasilan.h : null
    if (e.shiftKey && capa) {
      e.preventDefault()
      bastir = true
      surukle = true
      bekleyen = { kok, h: capa }
      ayarla({ kok, araliklar: [...onceki.slice(0, -1), { capa, uc: k }] })
      return
    }
    if (mod) {
      e.preventDefault()
      bastir = true
      surukle = true
      bekleyen = { kok, h: k }
      ayarla({
        kok,
        araliklar: ekle ? [...onceki, { capa: k, uc: k }] : [{ capa: k, uc: k }],
      })
      return
    }
    // düz basış: önceki seçim temizlenir; hareket başka hücreye geçerse sürükleme seçimi başlar
    if (durum) ayarla(null)
    bekleyen = { kok, h: k }
    sonBasilan = bekleyen
  }

  const hareket = (e: MouseEvent) => {
    if (!bekleyen || !(e.buttons & 1)) return
    const b = hucreBul(e.target)
    if (!b || b.kok !== bekleyen.kok) return
    if (!surukle) {
      if (b.k.r === bekleyen.h.r && b.k.c === bekleyen.h.c) return
      surukle = true
      bastir = true
      document.getSelection()?.removeAllRanges()
      document.documentElement.classList.add('dui-hucre-surukle')
      const onceki = durum && durum.kok === bekleyen.kok ? durum.araliklar : []
      const son = onceki[onceki.length - 1]
      const araliklar =
        bekleyen.mod === 'shift' && son
          ? [...onceki.slice(0, -1), { capa: son.capa, uc: b.k }]
          : bekleyen.mod === 'ekle'
            ? [...onceki, { capa: bekleyen.h, uc: b.k }]
            : [{ capa: bekleyen.h, uc: b.k }]
      ayarla({ kok: bekleyen.kok, araliklar })
      return
    }
    const d = durum
    if (!d || d.kok !== b.kok || !d.araliklar.length) return
    const son = d.araliklar[d.araliklar.length - 1]!
    if (son.uc.r === b.k.r && son.uc.c === b.k.c) return
    ayarla({
      kok: d.kok,
      araliklar: [...d.araliklar.slice(0, -1), { capa: son.capa, uc: b.k }],
    })
  }

  const birak = () => {
    surukleBitir()
    if (bastir) window.setTimeout(() => (bastir = false), 0)
  }
  // seçim yapan basışın ardından gelen tık satırı açmaz (çekmece yalnız düz tıkla)
  const tik = (e: MouseEvent) => {
    if (!bastir) return
    bastir = false
    e.preventDefault()
    e.stopPropagation()
  }

  const tus = (e: KeyboardEvent) => {
    const d = durum
    if (!d) return
    if (yaziAlani(document.activeElement)) return
    if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      ayarla(null)
      return
    }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === 'c' || e.key === 'C')) {
      const yazi = document.getSelection()
      if (yazi && !yazi.isCollapsed && yazi.toString().trim()) return // kullanıcı metin seçmiş: tarayıcı kopyalasın
      const m = seciliTsv()
      if (m === null) return
      e.preventDefault()
      kopyala(m)
      return
    }
    const yon: Record<string, [number, number]> = {
      ArrowUp: [-1, 0],
      ArrowDown: [1, 0],
      ArrowLeft: [0, -1],
      ArrowRight: [0, 1],
    }
    const y = yon[e.key]
    if (!e.shiftKey || !y || !d.araliklar.length) return
    const iz = izgaraOku(d.kok)
    const s = saglayicilar.get(d.kok)
    const satirlar = [...iz.hucreler.keys()].map((k) => Number(k.split(':')[0]))
    const rMin = Math.min(...satirlar)
    const rMax = Math.max(s ? s.satirSayisi - 1 : -Infinity, ...satirlar)
    const son = d.araliklar[d.araliklar.length - 1]!
    const uc = {
      r: Math.min(rMax, Math.max(rMin, son.uc.r + y[0])),
      c: Math.min(iz.enCokSutun, Math.max(0, son.uc.c + y[1])),
    }
    e.preventDefault()
    e.stopPropagation()
    ayarla({
      kok: d.kok,
      araliklar: [...d.araliklar.slice(0, -1), { capa: son.capa, uc }],
    })
  }

  document.addEventListener('mousedown', basis, true)
  document.addEventListener('mousemove', hareket, true)
  document.addEventListener('mouseup', birak, true)
  document.addEventListener('click', tik, true)
  document.addEventListener('keydown', tus, true)
  return () => {
    document.removeEventListener('mousedown', basis, true)
    document.removeEventListener('mousemove', hareket, true)
    document.removeEventListener('mouseup', birak, true)
    document.removeEventListener('click', tik, true)
    document.removeEventListener('keydown', tus, true)
    surukleBitir()
    ayarla(null)
  }
}

// ─── Şerit ────────────────────────────────────────────────────────────────────────────────────────────────────────
function useKonumTazele(acik: boolean) {
  const [, setN] = useState(0)
  useEffect(() => {
    if (!acik) return
    let istek = 0
    const tazele = () => {
      if (istek) return
      istek = window.requestAnimationFrame(() => {
        istek = 0
        setN((n) => n + 1)
      })
    }
    window.addEventListener('scroll', tazele, true)
    window.addEventListener('resize', tazele)
    return () => {
      window.removeEventListener('scroll', tazele, true)
      window.removeEventListener('resize', tazele)
      if (istek) window.cancelAnimationFrame(istek)
    }
  }, [acik])
}

function Serit({ d }: { d: Durum }) {
  const ozet = useMemo(() => ozetle(secimHucreleri(d).map((x) => x.deger)), [d])
  const rect = d.kok.getBoundingClientRect()
  const H = 48
  const top = Math.max(8, Math.min(rect.bottom + 6, window.innerHeight - H - 8))
  const left = Math.max(8, Math.min(rect.left, window.innerWidth - 360))
  const hedef = d.kok.closest('dialog') ?? document.body
  return createPortal(
    <div
      className="dui-selbar dui-selbar--compact dui-hucre-seridi dui-noprint"
      role="status"
      aria-live="polite"
      data-testid="hucre-seridi"
      style={{ top, left }}
    >
      <span className="dui-hucre-seridi__ozet dui-num">{ozetMetni(ozet)}</span>
      <button
        type="button"
        className="dui-selbar__clear"
        onClick={() => {
          const m = seciliTsv()
          if (m !== null) kopyala(m)
        }}
      >
        Kopyala (Ctrl+C)
      </button>
      <button type="button" className="dui-selbar__clear" aria-label="Hücre seçimini temizle (Esc)" title="Temizle (Esc)" onClick={() => ayarla(null)}>
        <Icon name="x" />
      </button>
    </div>,
    hedef,
  )
}

/** Uygulama kökünde BİR KEZ bağlanır (main.tsx): belge genelinde tablo hücre seçimi + şerit. */
export function HucreSecimiKatmani() {
  useEffect(() => olaylariBagla(), [])
  const d = useSyncExternalStore(abone, anlik, anlik)
  useKonumTazele(!!d)
  return d ? <Serit d={d} /> : null
}
