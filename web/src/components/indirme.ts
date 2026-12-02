/**
 * Ortak indirme yardımcısı (Tur 18E2 KAPI kararı) — uygulamadaki TÜM dosya indirmeleri buradan geçer:
 * - fetch → blob → kaydet; sayfa terk edilmez, ham JSON hata sayfası ASLA açılmaz.
 * - 401 → oturum ekranı (api/client.indirDosya oturum dinleyicisini tetikler; kabuk giriş ekranına düşer).
 * - diğer hata → bildirim (IndirmeBildirimi) Türkçe düz metin.
 * - seçim dışa aktarmasında sunucu yetkisiz/bulunmayan kaydı düşürdüyse (`X-Secim-Atlanan`) bilgi bildirimi.
 * Dışa aktarma kuralı (useDisaAktar): seçim varsa `e` da düğme de SEÇİMİ indirir, yoksa ekrandaki süzgeçli liste.
 */
import { useEffect, useRef } from 'react'
import { ApiError, indirDosya } from '../api/client'
import { useDrawerStack } from '../drawer/drawerState'
import { useExcelAcik } from '../auth/yetki'
import { ACTIONS, indirmeBaslat, indirmeBitti } from '../ui'

export interface IndirmeBildirimVerisi {
  id: number
  tur: 'hata' | 'bilgi'
  baslik: string
  metin?: string
}

let simdiki: IndirmeBildirimVerisi | null = null
let sayac = 0
const aboneler = new Set<() => void>()

export function indirmeBildirimi(): IndirmeBildirimVerisi | null {
  return simdiki
}

export function indirmeBildirimineAboneOl(fn: () => void): () => void {
  aboneler.add(fn)
  return () => {
    aboneler.delete(fn)
  }
}

function yayinla(b: IndirmeBildirimVerisi | null) {
  simdiki = b
  aboneler.forEach((f) => f())
}

export function indirmeBildiriminiKapat() {
  yayinla(null)
}

export function indirmeBildir(tur: 'hata' | 'bilgi', baslik: string, metin?: string) {
  sayac += 1
  yayinla({ id: sayac, tur, baslik, metin })
}

function kaydet(blob: Blob, ad: string) {
  if (typeof URL.createObjectURL !== 'function') return
  const u = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = u
  a.download = ad
  a.rel = 'noopener'
  a.style.display = 'none'
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.setTimeout(() => URL.revokeObjectURL(u), 10_000)
}

/** Dosyayı indirir; başarıda true. Hata yolu yukarıdaki kurallarla (401 → oturum ekranı, diğer → bildirim). */
export async function indir(url: string, yedekAd = 'disa-aktarma.xlsx'): Promise<boolean> {
  // Tur 67-A: aynı adres inerken ikinci tıklama yok sayılır; düğme/menü "Hazırlanıyor…" çizer (useIndiriliyor)
  if (!indirmeBaslat(url)) return false
  try {
    const { blob, dosyaAdi, headers } = await indirDosya(url)
    kaydet(blob, dosyaAdi ?? yedekAd)
    const atlanan = Number(headers.get('x-secim-atlanan') ?? '0')
    if (Number.isFinite(atlanan) && atlanan > 0)
      indirmeBildir('bilgi', `Excel indirildi; seçili ${atlanan.toLocaleString('tr-TR')} kayıt atlandı.`, 'Atlanan kayıtlar veri yetkinizin dışında ya da artık yok. Sayısı dosyanın Dayanak sayfasında da yazar.')
    return true
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') return false
    if (e instanceof ApiError && e.status === 401) return false // oturum ekranı devralır (AuthGate)
    const metin = e instanceof ApiError ? e.message : 'Beklenmeyen bir hata oluştu.'
    indirmeBildir('hata', 'Excel indirilemedi', metin)
    return false
  } finally {
    indirmeBitti(url)
  }
}

/** Seçim Excel'i sunucu sınırı (export uçları: ≤1000 kimlik). */
export const DISA_AKTAR_SECIM_SINIRI = 1000

export interface DisaAktarSecenek {
  /** seçili kayıt sayısı (seçim deposundaki TÜM seçili — görünmeyenler dahil) */
  secimSayisi: number
  /** seçimin Excel adresi (seçim süzgeçten bağımsız: yalnız kimlikler) */
  secimUrl: string | null
  /** seçim yokken indirilecek ekrandaki süzgeçli liste; null → indirilecek liste yok */
  listeUrl: string | null
  /** `e` kısayolu (false → `e` hiçbir şey yapmaz; ör. Listeler bölümü, başka görünüm) */
  kisayol?: boolean
}

export interface DisaAktar {
  /** düğme etiketi: adı eylem sözlüğünden (`ACTIONS.excel.ad`); seçim varsa "· seçili N" */
  etiket: string
  secimli: boolean
  /** indirilecek adres (seçim varsa seçim, yoksa liste; null → indirilecek yok ya da sınır aşıldı) */
  hedef: string | null
  calistir: () => void
}

export function disaAktarEtiketi(secimSayisi: number): string {
  return secimSayisi > 0 ? `${ACTIONS.excel.ad} · seçili ${secimSayisi.toLocaleString('tr-TR')}` : ACTIONS.excel.ad
}

/** Ekran filtresiyle Excel sunucu sınırı (export `SATIR_SUZ_EN_COK`: tekrarlı `satir` / `<önek>satir` ≤5000). */
export const EKRAN_SATIR_SINIRI = 5000

/** Adresteki ekran filtresi satır anahtarlarından biri sınırı aşıyor mu (aşan istek sunucuda 400 olur). */
export function ekranSatirAsimi(url: string | null): boolean {
  if (!url) return false
  const say = new Map<string, number>()
  for (const [k] of new URL(url, 'http://yerel').searchParams) if (k === 'satir' || k.endsWith('_satir')) say.set(k, (say.get(k) ?? 0) + 1)
  return [...say.values()].some((n) => n > EKRAN_SATIR_SINIRI)
}

/** Tek dışa aktarma kuralı: seçim varsa seçim, yoksa süzgeçli liste. Sınırı aşan seçim tüm listeye DÜŞMEZ (bildirim). */
export function disaAktarCalistir(o: DisaAktarSecenek): void {
  if (o.secimSayisi > 0) {
    if (o.secimSayisi > DISA_AKTAR_SECIM_SINIRI || !o.secimUrl) {
      indirmeBildir('hata', 'Seçim indirilemedi', `Excel en çok ${DISA_AKTAR_SECIM_SINIRI.toLocaleString('tr-TR')} seçili kayıt alır; seçimi daraltın ya da seçimi temizleyip süzgeçli listeyi aktarın.`)
      return
    }
    void indir(o.secimUrl)
    return
  }
  if (ekranSatirAsimi(o.listeUrl)) {
    indirmeBildir('hata', 'Excel indirilemedi', `En çok ${EKRAN_SATIR_SINIRI.toLocaleString('tr-TR')} satır — tablo filtresini daraltın.`)
    return
  }
  if (o.listeUrl) void indir(o.listeUrl)
}

function yaziyor(t: EventTarget | null): boolean {
  const el = t as HTMLElement | null
  return !!el && (el.tagName === 'INPUT' || el.tagName === 'SELECT' || el.tagName === 'TEXTAREA' || el.isContentEditable)
}

/**
 * Sayfanın dışa aktarma bağı: düğme etiketi + çalıştır + `e` kısayolu (tek yerde; sayfa başına kopya yok).
 * `e`: değiştirici tuşsuz, yazı alanı dışında, çekmece kapalıyken; `kisayol: false` iken hiçbir şey yapmaz.
 */
export function useDisaAktar(o: DisaAktarSecenek): DisaAktar {
  const { stack } = useDrawerStack()
  const son = useRef(o)
  useEffect(() => {
    son.current = o
  })
  // Tur 32-B: profilde "Excel'e aktarma" kapalıysa `e` kısayolu da yok
  const excelAcik = useExcelAcik()
  const kisayol = o.kisayol !== false && excelAcik
  const cekmece = stack.length > 0
  useEffect(() => {
    if (!kisayol || cekmece) return
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'e' || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.repeat || yaziyor(e.target)) return
      e.preventDefault()
      disaAktarCalistir(son.current)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [kisayol, cekmece])
  const secimli = o.secimSayisi > 0
  const hedef = secimli ? (o.secimSayisi > DISA_AKTAR_SECIM_SINIRI ? null : o.secimUrl) : ekranSatirAsimi(o.listeUrl) ? null : o.listeUrl
  return { etiket: disaAktarEtiketi(o.secimSayisi), secimli, hedef, calistir: () => disaAktarCalistir(o) }
}
