/**
 * Tur 86-h: telefon ortak parçaları. Yer verilmemiş tablo karta düşer, tablo yana kaymaz, şeridin solu boş kalmaz,
 * alt gezinme kısa etiketle sığar, seçenek kutusuna sığar; 768 ve üstü aynı.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MiniTable } from '../ui/Cells'
import { DataTable, telefonKartSlotlari, telefonSlotlari, type Column } from '../ui/DataTable'
import { PageFrame, TelefonSecici } from '../ui/PageFrame'
import { segmentTekSatiraSigar, TelefonFiltreSayfasi } from '../ui/TabloFiltre'
import { ThumbBar } from '../ui/ThumbBar'

const genislikYap = (telefon: boolean) => {
  window.matchMedia = ((q: string) => ({ matches: telefon && q.includes('767'), media: q, onchange: null, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false })) as unknown as typeof window.matchMedia
}
afterEach(() => vi.restoreAllMocks())

type S = { kod: string; ad: string; adet: number; durum: string }
const SATIR: S[] = [{ kod: 'K1', ad: 'Uydurma ad', adet: 7, durum: 'aktif' }]
const SUTUN: Column<S>[] = [
  { key: 'kod', header: 'Kod', cell: (r) => r.kod },
  { key: 'ad', header: 'Ad', cell: (r) => r.ad },
  { key: 'adet', header: 'Adet', tur: 'sayi', cell: (r) => r.adet },
  { key: 'durum', header: 'Durum', cell: (r) => r.durum },
  { key: 'islem', header: 'İşlemler', cell: () => <button type="button">Sil</button> },
]
const css = readFileSync(resolve(__dirname, '../ui/mobil.css'), 'utf8')
const blok = css.slice(css.indexOf('Tur 86-h'))

describe('telefon kart yerleri', () => {
  it('yer verilmemiş tablo: ana ad, alt, değer, rozet, işlem', () => {
    const m = telefonKartSlotlari(SUTUN)
    expect(Object.fromEntries(m)).toEqual({ kod: 'title', ad: 'alt', adet: 'value', durum: 'badge', islem: 'eylem' })
  })
  it('sütun yeri veren tabloya dokunmaz; masaüstü sözleşmesi boş kalır', () => {
    const verilen: Column<S>[] = [{ ...SUTUN[1]!, phoneSlot: 'title' }, SUTUN[0]!]
    expect(telefonKartSlotlari(verilen).get('kod')).toBeUndefined()
    expect(telefonSlotlari(SUTUN).size).toBe(0)
  })
})

describe('DataTable telefon kartı', () => {
  const tablo = () => render(<DataTable rows={SATIR} columns={SUTUN} rowKey={(r) => r.kod} label="T" minWidth={900} />).container.querySelector('.dui-table') as HTMLElement
  it('telefonda yer verilmeden kart, en az genişlik 0', () => {
    genislikYap(true)
    const t = tablo()
    expect(t.className).toContain('dui-table--kart')
    expect(t.style.getPropertyValue('--dui-table-min')).toBe('0px')
    expect(screen.getByText('Sil').closest('.dui-table__cell--ph-eylem')).not.toBeNull()
  })
  it('768 ve üstünde tablo aynı', () => {
    genislikYap(false)
    const t = tablo()
    expect(t.className).not.toContain('dui-table--kart')
    expect(t.style.getPropertyValue('--dui-table-min')).toBe('900px')
    expect(t.querySelector('[class*="dui-table__cell--ph-"]')).toBeNull()
  })
  it('kart tabloda başlık satırı ve yatay en yok', () => {
    expect(blok).toMatch(/\.dui-table\.dui-table--kart \.dui-table__row\.dui-table__row--head \{ display: none; \}/)
  })
})

describe('MiniTable telefon kartı', () => {
  const ciz = () => render(<MiniTable head={['Tesis', 'Tutar']} rows={[{ key: 'a', cells: ['Uyd', '12'] }]} />).container
  it('telefonda kart, sütun adı hücrede', () => {
    genislikYap(true)
    const c = ciz()
    expect(c.querySelector('.dui-minitable--kart')).not.toBeNull()
    expect(c.querySelectorAll('td')[1]).toHaveAttribute('data-sutun', 'Tutar')
  })
  it('768 ve üstünde tablo aynı', () => {
    genislikYap(false)
    const c = ciz()
    expect(c.querySelector('.dui-minitable--kart')).toBeNull()
    expect(c.querySelector('td')).not.toHaveAttribute('data-sutun')
  })
})

describe('telefon şeridi', () => {
  it('sol: seçici Filtre ile aynı satırda; tablosuz bölümde seçici kalır, Filtre gizli', () => {
    genislikYap(true)
    render(<PageFrame density="pano" telefonSerit telefonSeritSol={<span>Ayar: Sözlük</span>} baslik="B"><p>form</p></PageFrame>)
    const serit = screen.getByTestId('telefon-serit')
    expect(serit).not.toHaveAttribute('hidden')
    expect(serit).toContainElement(screen.getByText('Ayar: Sözlük'))
    expect(screen.getByTestId('telefon-filtre-ac')).toHaveAttribute('hidden')
    expect(screen.getByTestId('telefon-araclar-ac')).toHaveAttribute('hidden')
  })
  it('solu olmayan tablosuz şerit gizli', () => {
    genislikYap(true)
    render(<PageFrame density="pano" telefonSerit baslik="B"><p>form</p></PageFrame>)
    expect(screen.getByTestId('telefon-serit')).toHaveAttribute('hidden')
  })
  it('sol boşsa Filtre satırı doldurur; boş arama yuvası yer tutmaz', () => {
    expect(blok).toMatch(/\.dui-tel-serit__ara:empty \{ display: none; \}/)
    expect(blok).toMatch(/:has\(> \.dui-tel-serit__ara:empty\) > \.dui-tel-serit__filtre \{ flex: 1; \}/)
  })
})

describe('alt gezinme ve seçenek', () => {
  const cubuk = (etkinAd?: string) => render(<ThumbBar label="H" navKey="/" items={[]} more={{ label: etkinAd ?? 'Daha fazla', kisa: etkinAd ? undefined : 'Daha', title: 'Daha fazla', active: !!etkinAd, content: null }} />)
  it('telefonda "Daha" görünür, erişilebilir ad tam', () => {
    genislikYap(true)
    cubuk()
    expect(screen.getByText('Daha')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Daha fazla' })).toBeInTheDocument()
  })
  it('etkin sayfa adı tam yazılır', () => {
    genislikYap(true)
    cubuk('Analizler')
    expect(screen.getByRole('button', { name: 'Analizler' })).toBeInTheDocument()
  })
  it('etiket ve filtre seçeneği kesilmez, tek satır kalır (Tur 88-A)', () => {
    expect(blok).toMatch(/\.dui-thumbbar \.dui-thumbbar__etiket \{[^}]*text-overflow: clip; white-space: nowrap/)
    expect(blok).toMatch(/\.dui-tel-secenek \{[^}]*min-height: 44px[^}]*white-space: nowrap/)
    expect(blok).not.toMatch(/overflow-x: (auto|scroll)/)
  })
})

describe('Tur 88-A: sığmayan seçenek kümesi tek satır seçici, ayar şeridinde sayfa adı', () => {
  const op = (...l: string[]) => l.map((x) => ({ value: x, label: x }))
  it('360 px ölçüsü: kısa üçlü ve "Tüm kalemler" üçlüsü satırda kalır, altılı para birimi seçiciye iner', () => {
    expect(segmentTekSatiraSigar(op('Tümü', '±%20+', '±%50+'))).toBe(true)
    expect(segmentTekSatiraSigar(op('Tüm kalemler', '±%20+', '±%50+'))).toBe(true)
    expect(segmentTekSatiraSigar(op('Tümü', 'TL', 'USD', 'EUR', 'GBP', 'AED'))).toBe(false)
    expect(segmentTekSatiraSigar(op('Tüm tedarikçiler', 'Yalnız yerli', 'Yalnız ithal'))).toBe(false)
  })
  it('seçici: tek satır "Ad: seçili", açınca liste, seçim değeri değiştirir ve listeyi kapatır', () => {
    genislikYap(true)
    const onChange = vi.fn()
    render(<TelefonFiltreSayfasi segmentler={[{ id: 'pb', label: 'Para birimi', value: 'Tümü', onChange, options: op('Tümü', 'TL', 'USD', 'EUR', 'GBP', 'AED') }]} onKapat={() => {}} />)
    const dugme = screen.getByRole('button', { name: 'Para birimi: Tümü' })
    expect(screen.queryByRole('button', { name: 'EUR' })).toBeNull()
    fireEvent.click(dugme)
    expect(dugme).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'EUR' }))
    expect(onChange).toHaveBeenCalledWith('EUR')
    expect(screen.queryByRole('button', { name: 'GBP' })).toBeNull()
  })
  it('sığan küme düğme satırı olarak kalır', () => {
    genislikYap(true)
    render(<TelefonFiltreSayfasi segmentler={[{ id: 's', label: 'Sapma', value: 'Tümü', onChange: () => {}, options: op('Tümü', '±%20+', '±%50+') }]} onKapat={() => {}} />)
    expect(screen.getByRole('button', { name: '±%20+' })).toHaveClass('dui-tel-secenek')
  })
  it('ayar seçicisi başlık: görünen yazı yalnız sayfa adı, "Ayar:" öneki ekran okuyucuda', () => {
    genislikYap(true)
    render(<TelefonSecici ad="Ayar" secili="Kod sözlüğü" deger="a" secenekler={[{ value: 'a', label: 'Kod sözlüğü' }]} onSec={() => {}} testId="ayar-secici" baslik />)
    const s = screen.getByTestId('ayar-secici')
    expect(s).toHaveClass('dui-tel-secici--baslik')
    expect(s.textContent).toBe('Ayar: Kod sözlüğü')
    expect(s.querySelector('.dui-sr')?.textContent).toBe('Ayar: ')
  })
  it('başlık seçici şeritte başlık yazısıyla, sol hizalı; segment ızgarası tek satır', () => {
    expect(css).toMatch(/\.dui-tel-serit__sol \.dui-tel-secici\.dui-tel-secici--baslik \{[^}]*justify-content: flex-start[^}]*font-weight: 600/)
    expect(css).toMatch(/Tur 88-A[\s\S]*\.dui-tel-segment__izgara \{ display: flex; gap: 8px; \}/)
  })
})
