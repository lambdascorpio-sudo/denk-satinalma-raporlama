/** Tur 50-A (Mesaj 39 karar 3, 4, 6) — tek rapor çerçevesi: eylem çubuğu (sabit ad/sıra, kilitli görünür + neden, rol
 *  izinleri, telefon menüsü), sayfalama sayaçları ve kurucu sayfa dilimi (grup başlığı yeniden yazılır). */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { excelOgesi } from './harness'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { EylemCubugu, RaporCercevesi, RaporSayfalama, ROL_KILIDI, eylemDurumlari, kilitSatiri, sayfaAraligi } from '../ui'
import { motorSayfasi } from '../pages/raporlar/RaporOlusturucuPage'
import { raporToplami, raporToplamiHam, type HazirSutun } from '../pages/raporlar/hazir'

function ekran(telefon: boolean) {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: telefon && /max-width/.test(q),
    media: q,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }))
}
beforeEach(() => ekran(false))
afterEach(() => vi.unstubAllGlobals())

// Tur 52 P0 (Mesaj 40 eylem sözlüğü): Excel · PDF │ Paylaş · Zamanla │ Düzenle · Yıldız (sayfaya özgü) │ Kaydet (en sağ)
const ADLAR = ['Excel', 'PDF', 'Paylaş', 'Zamanla', 'Düzenle', 'Yıldız', 'Kaydet']
const tumAcik = () => ({
  excel: { onClick: vi.fn() },
  pdf: { onClick: vi.fn() },
  paylas: { onClick: vi.fn() },
  zamanla: { onClick: vi.fn() },
  kaydet: { onClick: vi.fn() },
  duzenle: { onClick: vi.fn() },
  yildiz: { onClick: vi.fn() },
})

describe('eylemDurumlari (saf)', () => {
  it('ad ve sıra sabit; eksik eylem kaybolmaz, kilitli', () => {
    expect(eylemDurumlari(tumAcik()).map((e) => e.ad)).toEqual(ADLAR)
    const d = eylemDurumlari({ excel: { onClick: () => undefined } })
    expect(d.map((e) => e.ad)).toEqual(ADLAR)
    expect(d.filter((e) => e.kilit).map((e) => e.anahtar)).toEqual(['pdf', 'paylas', 'zamanla', 'duzenle', 'yildiz', 'kaydet'])
  })
  it('6. yuva yalnız "Düzenle" / "Benzerini kur"; diğer adlar değiştirilemez', () => {
    const d = eylemDurumlari({ ...tumAcik(), duzenle: { ad: 'Benzerini kur', onClick: () => undefined } })
    expect(d.map((e) => e.ad)).toEqual(['Excel', 'PDF', 'Paylaş', 'Zamanla', 'Benzerini kur', 'Yıldız', 'Kaydet'])
  })
  it('rol izinleri: paylaş / zamanla / rapor kur kapalıysa kilit nedeni rolden (sayfanın nedeninden önce)', () => {
    const d = eylemDurumlari({ ...tumAcik(), paylas: { kilit: 'Paylaşmak için önce kaydedin' } }, { paylas: false, zamanla: false, kur: false })
    const k = Object.fromEntries(d.map((e) => [e.anahtar, e.kilit]))
    expect(k).toEqual({ excel: null, pdf: null, paylas: ROL_KILIDI.paylas, zamanla: ROL_KILIDI.zamanla, kaydet: ROL_KILIDI.kur, duzenle: ROL_KILIDI.kur, yildiz: null })
    // varsayılan: açık
    expect(eylemDurumlari(tumAcik()).every((e) => e.kilit === null)).toBe(true)
  })
  it('ikinci satır: aynı nedenli kilitler tek maddede', () => {
    const neden = 'Önce kaydedin'
    const d = eylemDurumlari({ ...tumAcik(), paylas: { kilit: neden }, zamanla: { kilit: neden }, yildiz: { kilit: neden } })
    expect(kilitSatiri(d)).toEqual([{ neden, adlar: 'Paylaş, Zamanla ve Yıldız' }])
  })
})

describe('EylemCubugu', () => {
  it('masaüstü: 7 düğme sabit sırada, 3 ayraç; kilitli kesik çizgili + ipucu + ikinci satır; tıklama çalışmaz', () => {
    const e = { ...tumAcik(), zamanla: { onClick: vi.fn(), kilit: 'Zamanlamak için önce kaydedin' } }
    render(<EylemCubugu baslik="Dönem özeti" soru="Bu dönem ne aldık?" tur="kurulan" eylemler={e} />)
    const c = screen.getByTestId('rapor-eylem-cubugu')
    // Tur 56: Excel ayrı düğme değil — çubuğun "⋯" menüsünün ilk öğesi (Dışa aktar grubunun yerinde)
    expect(within(c).queryByRole('button', { name: 'Excel' })).toBeNull()
    fireEvent.click(within(c).getByRole('button', { name: 'Daha fazla eylem' }))
    const d = [...c.querySelectorAll<HTMLElement>('[data-eylem]')]
    expect(d.map((b) => b.textContent)).toEqual(['Excel indir', ...ADLAR.slice(1)])
    expect(c.querySelectorAll('.dui-eylem-cubugu__ayrac')).toHaveLength(3)
    const z = within(c).getByRole('button', { name: 'Zamanla' })
    expect(z).toHaveClass('dui-eylem--kilitli')
    expect(z).toHaveAttribute('aria-disabled', 'true')
    expect(z).toHaveAttribute('title', 'Zamanla kilitli: Zamanlamak için önce kaydedin')
    fireEvent.click(z)
    expect(e.zamanla.onClick).not.toHaveBeenCalled()
    expect(screen.getByTestId('rapor-kilit-nedenleri')).toHaveTextContent('Zamanla: Zamanlamak için önce kaydedin')
    fireEvent.click(excelOgesi(c))
    expect(e.excel.onClick).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('heading', { level: 1, name: 'Dönem özeti' })).toBeInTheDocument()
    expect(c).toHaveTextContent('Bu dönem ne aldık?')
    expect(screen.getByTestId('rapor-tur-rozeti')).toHaveTextContent('kurulan')
  })
  it('telefon: tek "Eylemler" düğmesi → alt sayfada aynı 7 eylem aynı sırada, kilitliler nedeniyle; seçince kapanır', () => {
    ekran(true)
    const e = { ...tumAcik(), paylas: { kilit: 'Paylaşmak için önce kaydedin' } }
    render(<EylemCubugu baslik="Rapor" eylemler={e} izinler={{ zamanla: false }} />)
    expect(screen.queryByRole('button', { name: 'Excel' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Eylemler' }))
    const m = screen.getByRole('dialog', { name: 'Eylemler' })
    expect([...m.querySelectorAll<HTMLElement>('[data-eylem]')].map((b) => b.dataset.eylem)).toEqual(['excel', 'pdf', 'paylas', 'zamanla', 'duzenle', 'yildiz', 'kaydet'])
    expect(within(m).getByRole('button', { name: /Paylaş/ })).toHaveTextContent('Paylaşmak için önce kaydedin')
    expect(within(m).getByRole('button', { name: /Zamanla/ })).toHaveTextContent(ROL_KILIDI.zamanla)
    fireEvent.click(within(m).getByRole('button', { name: 'PDF' }))
    expect(e.pdf.onClick).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('dialog', { name: 'Eylemler' })).toBeNull()
  })
  it('çerçeve sırası: çubuk → parametreler → gövde', () => {
    render(
      <RaporCercevesi cubuk={<EylemCubugu baslik="R" eylemler={tumAcik()} />} parametreler={<p>parametre</p>}>
        <p>gövde</p>
      </RaporCercevesi>,
    )
    const kok = screen.getByTestId('rapor-cercevesi')
    expect([...kok.children].map((x) => (x as HTMLElement).dataset.yuva ?? x.textContent)).toEqual(['cubuk', 'suzgec', 'gövde']) // Tur 52 P0: PageFrame yuvası (parametreler = genel süzgeç)
  })
})

describe('Sayfalama', () => {
  it('sayaç tüm satırlardan: "201–300 / 3.000"; son sayfa yarım; boş', () => {
    expect(sayfaAraligi(200, 100, 3000)).toBe('201–300 / 3.000')
    expect(sayfaAraligi(0, 50, 3000)).toBe('1–50 / 3.000')
    expect(sayfaAraligi(2950, 50, 2960)).toBe('2.951–2.960 / 2.960')
    expect(sayfaAraligi(0, 50, 0)).toBe('0 / 0')
  })
  it('düğmeler ve boyut: sonraki/önceki, sayfa no ile atlama, boyut değişince ilk sayfa', () => {
    const onDegis = vi.fn()
    render(<RaporSayfalama offset={200} limit={100} toplam={3000} onDegis={onDegis} />)
    expect(screen.getByTestId('rapor-sayfa-sayac')).toHaveTextContent('201–300 / 3.000 satır')
    expect(screen.getByRole('textbox', { name: 'Sayfa numarası' })).toHaveValue('3')
    expect(screen.getByRole('navigation', { name: 'Sayfalama' })).toHaveTextContent('/ 30')
    fireEvent.click(screen.getByRole('button', { name: 'Sonraki sayfa' }))
    expect(onDegis).toHaveBeenLastCalledWith({ offset: 300, limit: 100 })
    fireEvent.click(screen.getByRole('button', { name: 'Önceki sayfa' }))
    expect(onDegis).toHaveBeenLastCalledWith({ offset: 100, limit: 100 })
    fireEvent.change(screen.getByRole('combobox', { name: 'Sayfa başına satır' }), { target: { value: '500' } })
    expect(onDegis).toHaveBeenLastCalledWith({ offset: 0, limit: 500 })
    const no = screen.getByRole('textbox', { name: 'Sayfa numarası' })
    fireEvent.change(no, { target: { value: '99' } })
    fireEvent.blur(no)
    expect(onDegis).toHaveBeenLastCalledWith({ offset: 2900, limit: 100 })      // son sayfaya çekilir
  })
  it('tek sayfalık rapor: yalnız sayaç (düğme yok)', () => {
    render(<RaporSayfalama offset={0} limit={50} toplam={8} onDegis={() => undefined} />)
    expect(screen.getByTestId('rapor-sayfa-sayac')).toHaveTextContent('8 satır')
    expect(screen.queryByRole('button', { name: 'Sonraki sayfa' })).toBeNull()
  })
})

describe('kurucu sayfa dilimi (sunucu motor_sayfala ile aynı kural)', () => {
  const g = (e: string) => ({ tur: 'grup', seviye: 0, e })
  const y = (e: string) => ({ tur: 'satir', e })
  it('sayfalama taban satırlarında; sayfadaki satırın grup başlığı yeniden yazılır', () => {
    const A = g('A')
    const B = g('B')
    const l = [A, y('1'), y('2'), y('3'), B, y('4'), y('5')]
    expect(motorSayfasi(l, 2, 2).map((x) => x.e)).toEqual(['A', '3', 'B', '4'])
    expect(motorSayfasi(l, 4, 2).map((x) => x.e)).toEqual(['B', '5'])
    expect(motorSayfasi([y('1'), y('2'), y('3')], 1, 1).map((x) => x.e)).toEqual(['2'])
  })
})

describe('Toplam: sunucunun ham toplamı istemci kuralıyla aynı metni verir', () => {
  const s = (anahtar: string, tur: string, ek: Partial<HazirSutun> = {}): HazirSutun => ({ anahtar, baslik: anahtar, tur, aciklama: null, toplanir: false, toplamAyrac: null, toplamKarisik: null, grup: null, icinde: null, dikkatUst: null, ...ek }) as HazirSutun
  it('tutar, karışık birim, veri yok', () => {
    const sut = [s('ad', 'text'), s('tutar', 'money', { toplanir: true }), s('m', 'num', { toplanir: true, toplamAyrac: 'birim', toplamKarisik: 'birim karışık' }), s('ort', 'num')]
    const rows = [
      { ad: 'x', tutar: 1000.4, m: 2, birim: 'KG', ort: 3 },
      { ad: 'y', tutar: 2000, m: 3, birim: 'ADET', ort: 4 },
    ]
    const ham = { tutar: { deger: 3000.4, ayrac: null, karisik: null }, m: { deger: null, ayrac: null, karisik: 'birim karışık' } }
    expect(raporToplamiHam(sut, ham)).toEqual(raporToplami(sut, rows))
  })
})
