/** İçeri Aktar: sunucunun şüpheli/belirsiz eşleme listesi (suspect_mappings) okunur; yoksa boş (uydurulmaz). */
import { describe, expect, it } from 'vitest'
import { parsePreview, parseSupheli } from '../pages/iceriAktar/veri'

describe('suspect_mappings', () => {
  it('veri türü başına liste; önerilmedi bayrağı korunur', () => {
    const s = parseSupheli({
      orders: { supplier_name: { tur: 'belirsiz_baslik', sutun: 1, baslik: 'Firma', onerildi: false, neden: 'grup şirketi olabilir' } },
      quotes: {},
    })
    expect(s).toEqual({
      orders: [{ alan: 'supplier_name', tur: 'belirsiz_baslik', sutun: 1, baslik: 'Firma', onerildi: false, neden: 'grup şirketi olabilir' }],
    })
  })
  it('önizleme yanıtında alan yoksa boş nesne', () => {
    const p = parsePreview({ headers: ['A'], preview_rows: [], suggested_mappings: {} })!
    expect(p.supheli).toEqual({})
  })
})
