/**
 * Ekip (Tur 31-B · Mesaj 21) — sunucu sözleşmesi docs/EKIP-API.md. Bu dosya YALNIZ biçimler: medyan, az veri, ekip
 * eşiği, kapsam uyarısı, portföy farkı, en uzun kademe hep sunucudan gelir; arayüz yeniden hesaplamaz
 * (t31b-ekip.test.tsx "hesap yok" detektörü). Değer yoksa null döner → çağıran "veri yok" yazar, 0 DEĞİL.
 */
import type { GetResponse } from '../../api/client'
import { fmtAmount, fmtInt, fmtOne, fmtPct, isNum, type SegmentOption } from '../../ui'

export type EkipOzeti = GetResponse<'/api/ekip/ozet'>
export type KisiSatiri = EkipOzeti['kisiler'][number]
export type KpiTanim = EkipOzeti['kpi_tanimlari'][number]
export type KisiDetayi = GetResponse<'/api/ekip/kisi/{kisi_id}'>
export type OnayZinciri = GetResponse<'/api/ekip/onay-zinciri'>
export type Konum = 'ust' | 'alt' | 'esit' | null | undefined

export type Rol = 'satinalmaci' | 'talepci' | 'onayci'
export const ROLLER: SegmentOption<Rol>[] = [
  { value: 'satinalmaci', label: 'Satınalmacı' },
  { value: 'talepci', label: 'Talepçi' },
  { value: 'onayci', label: 'Onaycı' },
]
export const ROL_ADI: Record<string, string> = { satinalmaci: 'Satınalmacı', talepci: 'Talepçi', onayci: 'Onaycı' }
/** Rolün hacim birimi (sütun başlığı): sunucunun `kapsam.birim`i yoksa bu. */
export const ROL_HACIM: Record<Rol, string> = { satinalmaci: 'Sipariş', talepci: 'Talep', onayci: 'Onay' }

/** Adresin `rol`ü; yoksa `varsayilan` (Tur 61-H: satınalmacı adı kapalı rolde Talepçi). */
export function rolOku(v: string | null, varsayilan: Rol = 'satinalmaci'): Rol {
  return v === 'satinalmaci' || v === 'talepci' || v === 'onayci' ? v : varsayilan
}

/** Göstergenin değeri birimiyle: % → "%61,5" · TL → "2,8 Mn TRY" · gün → "6,5" · adet → tam sayı ya da bir ondalık. */
export function kpiMetni(v: unknown, birim: string | null | undefined): string | null {
  if (!isNum(v)) return null
  if (birim === '%') return fmtPct(v)
  if (birim === 'TL') return fmtAmount(v, 'TL')
  if (birim === 'gün') return fmtOne(v)
  return Number.isInteger(v) ? fmtInt(v) : fmtOne(v)
}

/** Birim son eki (sütun başlığı / çekmece satırı): yüzde ve TL değerin içinde yazılır. */
export function birimEki(birim: string | null | undefined): string | null {
  return birim === 'gün' ? 'gün' : null
}

export const KONUM_ETIKETI = 'Nokta: kişi · çizgi: ekip medyanı'

/** Kişinin başka rollerdeki kayıt sayısı (sunucu `diger_roller` / `roller`) → "Talepçi olarak 4 kayıtta". */
export function digerRolMetni(roller: Record<string, number> | null | undefined, haric?: string): string[] {
  if (!roller) return []
  return Object.entries(roller)
    .filter(([r, n]) => r !== haric && isNum(n) && n > 0)
    .map(([r, n]) => `${ROL_ADI[r] ?? r} olarak ${fmtInt(n) ?? '—'} kayıtta`)
}

/** Kapsam şeridinin sağındaki dolu oranı: "Satınalmacı dolu · %99,6 tutar" (tutar oranı yoksa kayıt oranı). */
export function kapsamMetni(k: EkipOzeti['kapsam']): string | null {
  if (isNum(k.tutar_oran_pct)) return `${k.alan} dolu · ${fmtPct(k.tutar_oran_pct)} tutar`
  if (isNum(k.oran_pct)) return `${k.alan} dolu · ${fmtPct(k.oran_pct)} ${k.birim}`
  return null
}

/** Ekip şeridi: rolün başlık ölçüsü (ilk hesaplanan göstergenin ekip medyanı) — yoksa null. */
export function seritMedyani(o: EkipOzeti): { tanim: KpiTanim; deger: number } | null {
  if (!o.ekip.medyan_cizgisi) return null
  for (const t of o.kpi_tanimlari) {
    const d = o.ekip.medyanlar[t.anahtar]
    if (t.durum === 'hesaplandi' && isNum(d)) return { tanim: t, deger: d }
  }
  return null
}
