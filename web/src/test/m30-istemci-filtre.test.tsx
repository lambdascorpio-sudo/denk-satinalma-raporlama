/**
 * Mesaj 30 yayma (G2): tam verisi istemcide olan tablolar AYNI koşul kuralıyla (`ui/tabloKurali`, tek istemci kuralı)
 * süzülür. Kural eşitliği (sunucu = istemci) TEK yerde: `m30y3-istemci-kural.test.ts` + pytest
 * `tests/test_tablo_filtre_istemci_esitlik.py`, ortak fikstür `tf-esitlik.json` (G2 vakaları "G2" kümesi). Burada:
 * sütun tanımından katalog, IstemciFiltreliTablo bileşeni, ekran Excel'i satır anahtarı.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import VERI from './tf-esitlik.json'
import { excelSatirSuzgeci, satirAnahtari, tfKosullari, tfListesi, type SutunTuru } from '../ui/tabloKurali'
import { DataTable, type Column } from '../ui'
import { IstemciFiltreliTablo, kolonKatalogu } from '../pages/satinalma/tabloFiltreBag'
import { riskSatirAnahtari } from '../pages/RiskPage'

const G2 = VERI.kumeler.find((k) => k.ad === 'G2')!
const katalog = {
  sutunlar: G2.sutunlar.map((s) => ({ anahtar: s.anahtar, ad: s.anahtar, grup: 'diger', tur: s.tur as SutunTuru, varsayilanGorunur: true, filtrelenir: true, siralanir: false, veriYok: false })),
}

describe('istemci koşul kuralı: geçersiz koşul', () => {
  it('türüne uymayan koşul uygulanmaz, sessiz değil (gecersiz listesinde)', () => {
    const r = tfKosullari(katalog, tfListesi(['ad:gt:5', 'adet:gt:abc', 'yok:dolu:']), G2.ref)
    expect(r.kosullar).toEqual([])
    expect(r.gecersiz.map((f) => f.anahtar)).toEqual(['ad', 'adet', 'yok'])
  })
  it('arasında iki değer ister, sunucu gibi (adres 3 değeri zaten okumaz; elle kurulan filtre de gecersiz)', () => {
    expect(tfListesi(['adet:arasinda:1|2|3'])).toEqual([])
    const r = tfKosullari(katalog, [{ anahtar: 'adet', op: 'arasinda', degerler: ['1', '2', '3'] }], G2.ref)
    expect(r.kosullar).toEqual([])
    expect(r.gecersiz.map((f) => f.anahtar)).toEqual(['adet'])
  })
})

// ── Bileşen: sayfanın sütun tanımından katalog + filtre şeridi ─────────────────────────────────────────────

interface Kayit {
  id: string
  ad: string
  tutar: number | null
  tarih: string | null
  derece: number
}
const KAYITLAR: Kayit[] = [
  { id: 'a', ad: 'Çamkıya Ambalaj', tutar: 150_000, tarih: '2026-09-01', derece: 2 },
  { id: 'b', ad: 'Nilüfer Plastik', tutar: 5_000, tarih: '2026-08-01', derece: 1 },
  { id: 'c', ad: 'camkiya kağıt', tutar: null, tarih: null, derece: 3 },
]
const DERECE = ['', 'Düşük', 'Orta', 'Yüksek']
const KOLONLAR: Column<Kayit>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad },
  { key: 'tutar', header: 'Tutar', cell: (r) => r.tutar, sortValue: (r) => r.tutar, align: 'end', mono: true },
  { key: 'tarih', header: 'Tarih', cell: (r) => r.tarih, sortValue: (r) => r.tarih },
  { key: 'derece', header: 'Derece', cell: (r) => DERECE[r.derece], sortValue: (r) => r.derece, text: (r) => DERECE[r.derece] ?? '' },
  { key: 'eylem', header: '', cell: () => null },
]

describe('istemci katalogu (sütun tanımından)', () => {
  it('tür sütun tanımından çıkar: sayısal sağa yaslı → sayı, ISO → tarih, sıra anahtarı + metin → metin; değersiz sütun filtrelenmez', () => {
    const { katalog } = kolonKatalogu({ tablo: 't', rows: KAYITLAR, columns: KOLONLAR })
    const t = Object.fromEntries(katalog.sutunlar.map((s) => [s.anahtar, [s.tur, s.filtrelenir]]))
    expect(t).toEqual({ ad: ['metin', true], tutar: ['sayi', true], tarih: ['tarih', true], derece: ['metin', true], eylem: ['metin', false] })
  })
  it('çağıran türü ezer (para)', () => {
    const { katalog } = kolonKatalogu({ tablo: 't', rows: KAYITLAR, columns: KOLONLAR, turler: { tutar: 'para' } })
    expect(katalog.sutunlar.find((s) => s.anahtar === 'tutar')?.tur).toBe('para')
  })
})

function Sahne({ onSuz }: { onSuz?: (r: Kayit[] | null) => void }) {
  return (
    <IstemciFiltreliTablo tablo="deneme" rows={KAYITLAR} columns={KOLONLAR} onSuz={onSuz}>
      {(h, t) => <DataTable rows={t.rows} columns={t.columns} rowKey={(r) => r.id} label="Deneme" headerExtra={h.basEki} headerClass={h.basSinifi} />}
    </IstemciFiltreliTablo>
  )
}

describe('IstemciFiltreliTablo', () => {
  it('başlık hunisi → istemci değer listesi → Uygula: satırlar daralır, sonuç satırı "1 / 3", onSuz süzülmüş satırları bildirir', async () => {
    const bildirim: (string[] | null)[] = []
    render(<Sahne onSuz={(r) => bildirim.push(r ? r.map((x) => x.id) : null)} />)
    expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/3\s*\/\s*3 satır/)
    fireEvent.click(screen.getByRole('button', { name: 'Derece filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Derece filtresi' })
    fireEvent.click(await within(pen).findByRole('checkbox', { name: /Yüksek/ }))
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/1\s*\/\s*3 satır/))
    const tablo = screen.getByRole('grid', { name: 'Deneme' })
    expect(within(tablo).getByText('camkiya kağıt')).toBeTruthy()
    expect(within(tablo).queryByText('Nilüfer Plastik')).toBeNull()
    expect(bildirim.at(-1)).toEqual(['c'])
    // çip kaldırılınca tüm satırlar geri, onSuz null (tüm tablo)
    fireEvent.click(screen.getByRole('button', { name: 'Derece filtresini kaldır' }))
    await waitFor(() => expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/3\s*\/\s*3 satır/))
    expect(bildirim.at(-1)).toBeNull()
  })
})

describe('ekran Excel’i ekrandaki istemci filtresini izler', () => {
  it.each(VERI.anahtar_ornekleri as [unknown[], string][])('satirAnahtari(%j) = sunucu satir_anahtari', (parcalar, beklenen) => {
    expect(satirAnahtari(...parcalar)).toBe(beklenen)
  })
  it('Risk satır anahtarı sunucu `_RISK_ANAHTAR` alanlarıyla aynı (kimlik yoksa ad)', () => {
    expect(riskSatirAnahtari('tek', { productId: 7, product: 'Kraft' })).toBe('7')
    expect(riskSatirAnahtari('tek', { productId: null, product: 'Kraft' })).toBe('Kraft')
    expect(riskSatirAnahtari('gecikmis', { orderId: 12 })).toBe('12')
    expect(riskSatirAnahtari('yogunlasma', { company_id: 3, grup: 'Ambalaj' })).toBe('3|Ambalaj')
    expect(riskSatirAnahtari('kilit_kisi', { firma: 'A', grup: null, rol: 'talep eden' })).toBe('A||talep eden')
  })
  it('filtre yoksa Excel parametresi yok (tüm tablo); filtre varsa satir_suz=dahil + anahtarlar + okunuş', () => {
    expect(excelSatirSuzgeci(null)).toEqual({})
    expect(excelSatirSuzgeci([], ['Ad: x'])).toEqual({ satir_suz: 'dahil', satir: [], filtre: ['Ad: x'] })
  })
})
