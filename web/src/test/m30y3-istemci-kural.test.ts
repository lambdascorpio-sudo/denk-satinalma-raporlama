/**
 * Mesaj 30 — istemci kuralı = sunucu kuralı (eşitlik testi, istemci yarısı). TEK fikstür `tf-esitlik.json` (G3 + G2
 * kümeleri, UYDURMA veri); `beklenen` sunucu (`tablo_filtre`) çıktısıdır ve pytest
 * `tests/test_tablo_filtre_istemci_esitlik.py` sunucuyu aynı beklenene bağlar. İstemci tarafı TEK kural: `ui/tabloKurali`.
 */
import { describe, expect, it } from 'vitest'
import { parseTf, tfDegerListesi, tfKatla, tfKosullari, tfSuz, type SutunTuru, type TabloFiltresi } from '../ui/tabloKurali'
import FX from './tf-esitlik.json'

type Satir = Record<string, unknown> & { id: number | string }
interface Kume {
  ad: string
  ref: string
  sutunlar: { anahtar: string; tur: SutunTuru; kur_yok?: string }[]
  satirlar: Satir[]
  vakalar: { tf: string[]; beklenen: (number | string)[] }[]
  degerler: { sutun: string; tf: string[]; ara: string | null; beklenen: unknown }[]
  redler?: string[][]
}
const KUMELER = FX.kumeler as unknown as Kume[]

function hazirla(k: Kume) {
  const katalog = { sutunlar: k.sutunlar.map((s) => ({ anahtar: s.anahtar, tur: s.tur, ad: s.anahtar, grup: 'diger', varsayilanGorunur: true, filtrelenir: true, siralanir: false, veriYok: false })) }
  const kyAlani = Object.fromEntries(k.sutunlar.filter((s) => s.kur_yok).map((s) => [s.anahtar, s.kur_yok!]))
  const oku = {
    deger: (r: Satir, a: string) => r[a],
    kurYok: (r: Satir, a: string) => (kyAlani[a] ? Boolean(r[kyAlani[a]!]) : false),
  }
  return { katalog, oku }
}
const coz = (tf: string[]) => tf.map(parseTf).filter((f): f is TabloFiltresi => f !== null)

describe('istemci tablo filtresi kuralı — sunucuyla aynı satırlar', () => {
  it.each(KUMELER.flatMap((k) => k.vakalar.map((v) => [`${k.ad}: ${v.tf.join(' & ') || 'bos'}`, k, v] as const)))('%s', (_ad, k, v) => {
    const { katalog, oku } = hazirla(k)
    expect(coz(v.tf)).toHaveLength(v.tf.length)
    const { kosullar, gecersiz } = tfKosullari(katalog, coz(v.tf), k.ref)
    expect(gecersiz).toEqual([])
    expect(tfSuz(k.satirlar, kosullar, oku).map((r) => r.id)).toEqual(v.beklenen)
  })
  it.each(KUMELER.flatMap((k) => k.degerler.map((v) => [`${k.ad}: ${v.sutun} · ${v.ara ?? ''} · ${v.tf.join('&')}`, k, v] as const)))(
    'değer listesi %s',
    (_ad, k, v) => {
      const { katalog, oku } = hazirla(k)
      const s = k.sutunlar.find((x) => x.anahtar === v.sutun)!
      const { kosullar } = tfKosullari(katalog, coz(v.tf), k.ref)
      const rows = tfSuz(k.satirlar, kosullar, oku, s.anahtar)
      const out = tfDegerListesi(s, rows.map((r) => [r[s.anahtar], oku.kurYok(r, s.anahtar)] as const), v.ara ?? undefined)
      expect(out).toEqual(v.beklenen)
    },
  )
  it.each(KUMELER.flatMap((k) => (k.redler ?? []).map((tf) => [`${k.ad}: ${tf[0]!.slice(0, 24)}`, k, tf] as const)))(
    'sunucunun reddettiği tf istemcide de uygulanmaz %s',
    (_ad, k, tf) => {
      const { katalog } = hazirla(k)
      const { kosullar } = tfKosullari(katalog, coz(tf), k.ref)
      expect(kosullar).toEqual([])
    },
  )
  // Tur 46-D: `tarih:termin_gecmis:` vakaları çıktı (gecikmiş açık kalem yalnız sunucuda, termin sütununda) → 57 / 42
  it('fikstür kayıpsız: G3 57 + G2 42 + Z3 13 + Z4 2 vaka, 10 + 4 + 4 + 0 değer listesi, 3 + 2 red', () => {
    expect(KUMELER.map((k) => [k.ad, k.vakalar.length, k.degerler.length, (k.redler ?? []).length])).toEqual([
      ['G3', 57, 10, 0],
      ['G2', 42, 4, 0],
      ['Z3', 13, 4, 3],
      ['Z4', 2, 0, 2],
    ])
  })
  it('katlama sunucu arama.katla ile aynı', () => {
    expect(tfKatla('  ÇAMKIYA, Uyd.  Ltd ')).toBe('camkiya uyd ltd')
    expect(tfKatla('İzmir Işık Öl.Çü')).toBe('izmir isik ol cu')
    expect(tfKatla('i̇')).toBe('i')
    expect(tfKatla('İstanbul Çamkıya A.Ş.')).toBe('istanbul camkiya a s')
    expect(tfKatla('PO-0012   IĞDIR')).toBe('po 0012 igdir')
    expect(tfKatla(null)).toBe('')
  })
})
