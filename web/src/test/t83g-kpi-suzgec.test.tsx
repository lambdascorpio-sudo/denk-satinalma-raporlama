// Tur 83-G: KPI kutuları seçili süzgece uyar — önceki yıl kıyas isteği alan süzgecini (`f`) de taşır.
// Süzgeçli bu yıl süzgeçsiz geçen yılla kıyaslanırsa fark kutusu yalan söyler (kırmızı çizgi 1).
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import { oncekiYilSorgusu } from '../shell/filters'

const srcDir = resolve(dirname(fileURLToPath(import.meta.url)), '..')

describe('oncekiYilSorgusu', () => {
  it('yıl bir eksilir, firma ve alan süzgeci aynen gider', () => {
    const q = { company_id: 3, year: 2025, f: ['evrak_tipi:PO001', 'evrak_tipi:PO002'] }
    expect(oncekiYilSorgusu(q)).toEqual({ company_id: 3, year: 2024, f: ['evrak_tipi:PO001', 'evrak_tipi:PO002'] })
  })
  it('yıl yoksa yıl yok kalır (kıyas isteği kapalı), süzgeç yine taşınır', () => {
    expect(oncekiYilSorgusu({ company_id: undefined, year: undefined, f: ['evrak_tipi:PO001'] })).toEqual({
      company_id: undefined,
      year: undefined,
      f: ['evrak_tipi:PO001'],
    })
  })
})

// Detektör: önceki yıl sorgusunu elle kuran ekran `f`'i düşürür — kıyas yapan her ekran ortak yardımcıyı kullanır.
describe('önceki yıl sorgusu tek yardımcıdan', () => {
  const ekranlar = ['pages/OzetPage.tsx', 'pages/PerformansPage.tsx', 'pages/mobil/MobilOzet.tsx', 'pages/mobil/TabletToplanti.tsx']
  it.each(ekranlar)('%s prevQuery = oncekiYilSorgusu(apiQuery)', (yol) => {
    const kod = readFileSync(resolve(srcDir, yol), 'utf8')
    expect(kod).toMatch(/const prevQuery = useMemo\(\(\) => oncekiYilSorgusu\(apiQuery\), \[apiQuery\]\)/)
    expect(kod).not.toMatch(/year: yil \? yil - 1 : undefined/)
  })
})
