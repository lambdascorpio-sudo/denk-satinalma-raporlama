/**
 * Tur 63-E — kısa başlık kalıcı detektörü (karar 2026-10-18: "kısa başlık, üzerine gelince info… BUNU HER TABLODA").
 * 1) Kaynaktaki HER sabit tablo başlığı (`header: '…'`) ≤ KISA_EN_COK karakter — uzun ad `info`ya (ipucu) gider.
 * 2) Sözlük: kısaltma yalnız eşik aşılınca, parantez açıklamaya.
 * 3) Rapor tablosu: başlık = sunucunun `kisa`'sı (eski yanıtta türetilir, yine ≤ eşik); boş hücre YALNIZ "veri yok",
 *    neden hücrenin ipucunda + makine kodu `data-neden`de; baskıda kısaltma listesi.
 */
import { describe, expect, it } from 'vitest'
import { render } from '@testing-library/react'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join, relative, resolve } from 'node:path'
import { KISA_EN_COK, VERI_YOK, baslikBol, baslikIpucu, kisaBaslik, kisalt } from '../lib/kisaltmalar'
import { parseKatalog } from '../ui/tabloKurali'
import { katalogKolonu } from '../pages/satinalma/tabloFiltreBag'
import { olcuOzeti } from '../pages/raporlar/RaporSihirbazi'
import { sonucOku } from '../pages/raporlar/veri'
import { baskiAciklamalari, kayitSutunuVar, olcuHucre, tabloBasliklari } from '../pages/raporlar/RaporOlusturucuPage'

const src = resolve(dirname(fileURLToPath(import.meta.url)), '..')

function dosyalar(d: string): string[] {
  return readdirSync(d).flatMap((x) => {
    const p = join(d, x)
    if (statSync(p).isDirectory()) return x === 'test' || x === 'node_modules' ? [] : dosyalar(p)
    return /\.(ts|tsx)$/.test(x) ? [p] : []
  })
}

describe('T63-E sabit başlık detektörü', () => {
  it(`kaynaktaki her sabit tablo başlığı ≤ ${KISA_EN_COK} karakter (uzun ad info'ya)`, () => {
    const ihlal: string[] = []
    for (const f of dosyalar(src)) {
      const metin = readFileSync(f, 'utf8')
      for (const m of metin.matchAll(/header: '([^']+)'/g)) {
        if (m[1]!.length > KISA_EN_COK) ihlal.push(`${relative(src, f)}: ${m[1]}`)
      }
    }
    expect(ihlal).toEqual([])
  })
})

describe('T63-E sözlük', () => {
  it('kısaltma yalnız eşik aşılınca; parantez açıklamaya', () => {
    expect(kisalt('Teklif sayısı')).toBe('Teklif sayısı')
    expect(kisalt('Teklif veren tedarikçi sayısı')).toBe('Tklf veren ted.')
    expect(baslikBol('Ay (teklif tarihi)')).toEqual({ kisa: 'Ay', ad: 'Ay', aciklama: 'teklif tarihi' })
    expect(baslikIpucu({ kisa: 'Ay', ad: 'Ay', aciklama: null })).toBeNull()
    expect(baslikIpucu({ kisa: 'Ort. fiyat', ad: 'Ortalama birim fiyat', aciklama: 'kur çevrilmez' })).toBe('Ortalama birim fiyat — kur çevrilmez')
  })
})

const yanit = (yeni: boolean) => ({
  taban: { key: 'kalem', title: 'Kalem' },
  kayit_birimi: 'kalem',
  sutunlar: [{ key: 'tutar', title: 'Tutar (kendi para biriminde)', tur: 'money', ...(yeni ? { kisa: 'Tutar', ad: 'Tutar', aciklama: 'kendi para biriminde' } : {}) }],
  gruplar: [],
  olculer: [
    {
      key: 'ortalama_tasarruf',
      title: 'Ortalamaya göre tasarruf (TRY, kur çevrimli; eksi = pahalı; düşük güvenli hariç)',
      bicim: 'para',
      additive: true,
      ...(yeni ? { kisa: 'Ort. tasarruf', ad: 'Ortalamaya göre tasarruf', aciklama: 'TRY, kur çevrimli' } : {}),
    },
    {
      key: 'ort_birim_fiyat',
      title: 'Ortalama birim fiyat (miktar ağırlıklı; tek birim ve para biriminde)',
      bicim: 'birim_fiyat',
      additive: false,
      ...(yeni ? { kisa: 'Ort. fiyat', ad: 'Ortalama birim fiyat', aciklama: 'miktar ağırlıklı' } : {}),
    },
  ],
  satirlar: [
    {
      tur: 'satir',
      seviye: 0,
      etiket: 'x',
      anahtar: 1,
      hucreler: { tutar: 5 },
      degerler: { ortalama_tasarruf: 3, ort_birim_fiyat: null },
      n: {},
      kalem: 1,
      olcu_birimleri: { ort_birim_fiyat: { birim: null, para_birimi: null, neden: 'para_birimi_karisik' } },
    },
  ],
  toplam: { degerler: { ortalama_tasarruf: 3, ort_birim_fiyat: null }, n: {}, kalem: 1, satir: 1, olcu_birimleri: {} },
  dayanak: {},
})

describe('Tur 77: talep tabanı kayıt sütunu', () => {
  const talep = (olcu: string) =>
    sonucOku({
      ...yanit(true),
      kayit_birimi: 'talep',
      olculer: [{ key: olcu, title: olcu === 'talep_kalem_sayisi' ? 'Talep kalemi' : 'Talep sayısı', bicim: 'sayi' }],
    })!

  it('talep_kalem_sayisi seçiliyse başlık bir kez; başka ölçüde kayıt sütunu durur', () => {
    const say = (olcu: string) => tabloBasliklari(talep(olcu), 'Talep kalemi').filter((b) => b.kisa === 'Talep kalemi').length
    expect(say('talep_kalem_sayisi')).toBe(1)
    expect(say('talep_sayisi')).toBe(1)
    expect(kayitSutunuVar(talep('talep_kalem_sayisi'))).toBe(false)
    expect(kayitSutunuVar(talep('talep_sayisi'))).toBe(true)
  })

  it('öteki tabanlarda kayıt sütunu kalkmaz', () => {
    expect(kayitSutunuVar(sonucOku(yanit(true))!)).toBe(true)
  })
})

describe('T63-E rapor tablosu', () => {
  for (const yeni of [true, false]) {
    it(`başlıklar kısa (${yeni ? 'yeni' : 'eski'} sunucu yanıtı) — tam ad ipucunda`, () => {
      const s = sonucOku(yanit(yeni))!
      const b = tabloBasliklari(s, 'Kalem')
      for (const x of b) expect(x.kisa.length).toBeLessThanOrEqual(KISA_EN_COK)
      expect(b.map((x) => x.kisa).join('|')).not.toMatch(/\(/)
      if (yeni) expect(b.map((x) => x.kisa).slice(0, 2)).toEqual(['Tutar', 'Ort. tasarruf'])
      const notlar = baskiAciklamalari(s, b)
      const kf = b[2]!.kisa      // eski yanıtta türetilen kısa ("Ort. birim"), yenide sunucunun ("Ort. fiyat") — ikisi de ≤ eşik
      expect(notlar.some((n) => n.startsWith(`${kf}: Ortalama birim fiyat`))).toBe(true)
      expect(notlar.some((n) => n.startsWith(`veri yok (${kf}): birden çok para birimi`))).toBe(true)
    })
  }

  it('boş hücre yalnız "veri yok"; neden ipucunda, kod data-neden', () => {
    const s = sonucOku(yanit(true))!
    const r = s.satirlar[0]!
    const { container } = render(<>{olcuHucre(r.degerler.ort_birim_fiyat, 'birim_fiyat', r.birimler.ort_birim_fiyat)}</>)
    const span = container.querySelector('[data-neden]')!
    expect(span.textContent).toBe(VERI_YOK)
    expect(span.getAttribute('data-neden')).toBe('para_birimi_karisik')
    expect(span.getAttribute('title')).toBe('birden çok para birimi — fiyat ortalanmaz (kur çevrilmez)')
    expect(olcuHucre(null, 'para', null)).toBe(VERI_YOK)
  })
})

// ── EK-2: liste kataloğu (sunucu TF.Sutun) başlığı, sihirbaz özeti, kaynakta kalan uzun başlık ─────────────────────

describe('T63-E EK-2 liste kataloğu başlığı', () => {
  // Sunucu kataloğunun TÜM uzun adları (app/services/kisaltmalar.py KATALOG_KISA anahtarları) — pytest sözlüğü sunucuda
  // zorlar; burada GENEL kural: katalogdan gelen HER sütunun tablo başlığı ≤ eşik, yeni (kisa'lı) ve eski (kisa'sız) yanıtta.
  const py = readFileSync(resolve(src, '..', '..', 'app', 'services', 'kisaltmalar.py'), 'utf8')
  const blok = /KATALOG_KISA: Dict\[str, str\] = \{([\s\S]*?)\n\}/.exec(py)![1]!
  const sozluk = [...blok.matchAll(/^\s*"([^"]+)": "([^"]+)",$/gm)].map((m) => [m[1]!, m[2]!] as const)

  it('sözlük okunur ve her kısa ≤ eşik', () => {
    expect(sozluk.length).toBeGreaterThan(20)
    for (const [ad, k] of sozluk) {
      expect(ad.length).toBeGreaterThan(KISA_EN_COK)
      expect(k.length).toBeLessThanOrEqual(KISA_EN_COK)
    }
  })

  for (const yeni of [true, false]) {
    it(`katalogdaki her başlık ≤ ${KISA_EN_COK}, tam ad ipucunda (${yeni ? 'yeni' : 'eski'} yanıt)`, () => {
      const raw = {
        tablo: 'kalemler',
        gruplar: [{ anahtar: 'diger', ad: 'Diğer' }],
        sutunlar: [
          ...sozluk.map(([ad, k], i) => ({ anahtar: `s${i}`, ad, ...(yeni ? { kisa: k } : {}), grup: 'diger', tur: 'metin' })),
          { anahtar: 'alan:x', ad: 'Teslimat sorumlusu adı soyadı (depo)', grup: 'diger', tur: 'metin', kaynak_baslik: 'x' },
          { anahtar: 'kisa_ad', ad: 'Gecikme (gün)', grup: 'diger', tur: 'sayi' },
        ],
      }
      const k = parseKatalog(raw)!
      const ihlal: string[] = []
      for (const s of k.sutunlar) {
        const c = katalogKolonu(s)
        if (c.header.length > KISA_EN_COK) ihlal.push(`${s.ad} → ${c.header}`)
        if (c.header !== s.ad) expect(String(c.info)).toContain(s.ad)
      }
      expect(ihlal).toEqual([])
      if (yeni) expect(katalogKolonu(k.sutunlar[0]!).header).toBe(sozluk[0]![1])
      expect(katalogKolonu(k.sutunlar.at(-1)!).header).toBe('Gecikme (gün)')
    })
  }

  it('sayfa adı üzerine yazınca (≤ eşik) sunucu kısası onu ezmez', () => {
    expect(kisaBaslik('Ürün', 'Malzeme')).toBe('Ürün')
    expect(kisaBaslik('Malzeme / hizmet adı', 'Malzeme')).toBe('Malzeme')
  })

  it('Tur 94-E: ad eşiğe sığsa da sunucunun daha kısa kısası önce ("Para birimi" → "PB", "Sipariş tipi" → "Tip")', () => {
    expect(kisaBaslik('Para birimi', 'PB')).toBe('PB')
    expect(kisaBaslik('Sipariş tipi', 'Tip')).toBe('Tip')
    expect(kisaBaslik('Para birimi', null)).toBe('Para birimi')
  })
})

describe('T63-E EK-2 sihirbaz özeti', () => {
  it('boş ölçü yalnız "veri yok"; neden ipucunda, kod data-neden', () => {
    const { container } = render(<>{olcuOzeti(null, 'birim_fiyat', { birim: null, pb: null, neden: 'birden çok para birimi', kod: 'para_birimi_karisik' })}</>)
    const span = container.querySelector('[data-neden]')!
    expect(span.textContent).toBe(VERI_YOK)
    expect(span.getAttribute('title')).toBe('birden çok para birimi')
    expect(container.textContent).not.toContain('·')
    expect(olcuOzeti(null, 'para', null)).toBe(VERI_YOK)
  })
})

describe('T63-E EK-2 kaynakta kalan uzun başlık (genel tarama)', () => {
  it(`her sabit başlık (tek/çift tırnak, koşullu dal dahil) ≤ ${KISA_EN_COK}`, () => {
    const ihlal: string[] = []
    for (const f of dosyalar(src)) {
      const metin = readFileSync(f, 'utf8')
      // header: "…" · header: '…' · header: x ? '…' : '…' · header: a ?? '…' (satır sonuna kadar olan sabit metinler)
      for (const m of metin.matchAll(/header:\s*([^\n,{}]*)/g)) {
        for (const l of m[1]!.matchAll(/(['"])([^'"`$]+)\1/g)) if (l[2]!.length > KISA_EN_COK) ihlal.push(`${relative(src, f)}: ${l[2]}`)
      }
    }
    expect(ihlal).toEqual([])
  })
})
