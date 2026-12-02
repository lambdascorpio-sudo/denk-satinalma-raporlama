import { isNum, seriesTable, type SeriesTone } from '../ui'

/** Renkli firma sayısı (tasarım tablosu: 7 + Diğer gri). */
export const FIRMA_RENKLI = 7

/**
 * Firma renk tablosu (mesaj7 renk-sistemi-r2-r2, X7 — kilitli; sıra kuralı KAPI 2026-09-26):
 * - Sıra = firmanın TÜM DÖNEM harcaması (büyükten küçüğe), seçili firma/yıl süzgecinden BAĞIMSIZ — süzgeç değişince
 *   renk kaymaz. Eşitlikte (ve harcaması bilinmeyenlerde, en sonda) firma kimliği artan.
 * - İlk 7 firma renkli (--dui-cat-1..7), kalanı "Diğer" nötr gri. 8. kategorik renk firmaya verilmez (tedarikçi/ürün sırası).
 * - Kaynak yalnız kullanıcının GÖREBİLDİĞİ veri (/api/analytics/companies cevabı): renk başka kullanıcının
 *   görebildiği firmalardan hesaplanmaz, bu yüzden yetki sızıntısı yok. Bedeli: veri yetkisi farklı iki kullanıcıda
 *   aynı firma farklı renk olabilir — KABUL (KAPI).
 * Anahtar firma ADI (akış/kırılım uçları adla döner).
 */
export function firmaRenkTablosu(raw: unknown): Map<string, SeriesTone> {
  if (!Array.isArray(raw)) return new Map()
  const rows: { id: number; name: string; spend: number | null }[] = []
  for (const r of raw) {
    if (!r || typeof r !== 'object') continue
    const { id, name, total_spend } = r as { id?: unknown; name?: unknown; total_spend?: unknown }
    if (typeof id !== 'number' || typeof name !== 'string' || !name) continue
    rows.push({ id, name, spend: isNum(total_spend) ? total_spend : null })
  }
  rows.sort((a, b) => {
    if (a.spend === null || b.spend === null) return a.spend === b.spend ? a.id - b.id : a.spend === null ? 1 : -1
    return b.spend - a.spend || a.id - b.id
  })
  return seriesTable(
    rows.map((r) => r.name),
    FIRMA_RENKLI,
  )
}
