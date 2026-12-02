// @vitest-environment node
/// <reference types="node" />
// T16B (KAPI, karar 2026-09-29): "Satınalma / Satınalma dışı (SA/SD)" sipariş ayrımı kalktı — tek tür `orders`.
// Ayrım gerekiyorsa Sipariş Tipi (süzgeç `evrak_tipi`). Eski `orders_sa` / `orders_sd` kayıtları güncel ada düşer.
import { describe, expect, it } from 'vitest'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join, relative, resolve } from 'node:path'
import { SERBEST_SAKLAYAN, TUR_KARTLARI, guncelTur, turEtiketi } from '../pages/iceriAktar/etiketler'
import { yenidenHesaplanacak } from '../pages/iceriAktar/gecmis'

const srcDir = resolve(dirname(fileURLToPath(import.meta.url)), '..')

function kaynaklar(dir: string): string[] {
  const out: string[] = []
  for (const ad of readdirSync(dir)) {
    const yol = join(dir, ad)
    if (statSync(yol).isDirectory()) {
      if (ad !== 'test') out.push(...kaynaklar(yol))
    } else if (/\.(tsx?|css|html)$/.test(ad)) out.push(yol)
  }
  return out
}

describe('T16B — SA/SD ayrımı arayüzde yok', () => {
  it('"Satınalma dışı" ve SA/SD ayrımı hiçbir arayüz kaynağında geçmez', () => {
    const yasak = /Satınalma\s+[Dd]ışı|SATINALMA\s+DIŞI|SA\s*\/\s*SD|Satınalma Siparişleri \(SA\)|\(SD\)/
    const bulunan = kaynaklar(srcDir)
      .filter((f) => yasak.test(readFileSync(f, 'utf8')))
      .map((f) => relative(srcDir, f))
    expect(bulunan).toEqual([])
  })

  it('Siparişler kartı tek tür taşır, notu Sipariş Tipi ayrımını söyler', () => {
    const k = TUR_KARTLARI.find((x) => x.id === 'siparisler')!
    expect(k.turler).toEqual(['orders'])
    expect(k.not).toContain('Sipariş Tipi')
    expect(SERBEST_SAKLAYAN.has('orders')).toBe(true)
  })

  it('eski tür adları güncel ada düşer (yükleme geçmişi, kayıtlı eşleme)', () => {
    expect(['orders_sa', 'orders_sd', 'orders', 'quotes'].map(guncelTur)).toEqual(['orders', 'orders', 'orders', 'quotes'])
    const types = [{ key: 'orders', label: 'Siparişler', fields: [] }]
    expect(turEtiketi('orders_sd', types)).toBe('Siparişler')
    expect(turEtiketi('orders_sa', types)).toBe('Siparişler')
    expect(yenidenHesaplanacak('orders_sd', ['order_no'])).not.toBeNull()
    expect(yenidenHesaplanacak('orders', ['order_no'])).toEqual(yenidenHesaplanacak('orders_sa', ['order_no']))
  })
})
