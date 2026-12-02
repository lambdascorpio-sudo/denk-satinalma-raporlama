/**
 * Tur 39 U1 madde 5 — ortak tarih alanı: GG.AA.YYYY maskeli yazım + takvim; değer ISO (YYYY-AA-GG) taşınır.
 * Tarayıcı diline bağlı yerel tarih kutusu (ay/gün/yıl) kaynakta KALMAZ.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { TarihAlani, gagToIso, isoToGag, tarihMaskesi } from '../ui/TarihAlani'

function Kap({ ilk = '' }: { ilk?: string }) {
  const [v, setV] = useState(ilk)
  return (
    <>
      <TarihAlani aria-label="Başlangıç" value={v} onChange={setV} />
      <output data-testid="deger">{v}</output>
    </>
  )
}

describe('tarih biçimi yardımcıları', () => {
  it('ISO ↔ GG.AA.YYYY', () => {
    expect(isoToGag('2026-03-05')).toBe('05.03.2026')
    expect(isoToGag('2026-03-05T10:00:00')).toBe('05.03.2026')
    expect(isoToGag('')).toBe('')
    expect(gagToIso('05.03.2026')).toBe('2026-03-05')
    expect(gagToIso('31.02.2026')).toBeNull()
    expect(gagToIso('29.02.2024')).toBe('2024-02-29')
    expect(gagToIso('05.03.26')).toBeNull()
  })
  it('maske: rakamlar GG.AA.YYYY, tek haneli gün/ay noktayla tamamlanır, ISO yapıştırma çevrilir', () => {
    expect(tarihMaskesi('0503')).toBe('05.03')
    expect(tarihMaskesi('05032026')).toBe('05.03.2026')
    expect(tarihMaskesi('050320269')).toBe('05.03.2026')
    expect(tarihMaskesi('5.3.2026')).toBe('05.03.2026')
    expect(tarihMaskesi('2026-03-05')).toBe('05.03.2026')
    expect(tarihMaskesi('ab')).toBe('')
  })
})

describe('TarihAlani', () => {
  it('yazılan GG.AA.YYYY değeri ISO olarak taşınır; eksik yazımda değer boş', () => {
    render(<Kap />)
    const g = screen.getByRole('textbox', { name: 'Başlangıç' })
    expect(g).toHaveAttribute('placeholder', 'GG.AA.YYYY')
    fireEvent.change(g, { target: { value: '0503' } })
    expect(g).toHaveValue('05.03')
    expect(screen.getByTestId('deger')).toHaveTextContent('')
    fireEvent.change(g, { target: { value: '05.03.2026' } })
    expect(screen.getByTestId('deger')).toHaveTextContent('2026-03-05')
    expect(g).not.toHaveAttribute('aria-invalid', 'true')
  })
  it('gelen ISO değer GG.AA.YYYY gösterilir; geçersiz gün işaretlenir ve taşınmaz', () => {
    render(<Kap ilk="2026-01-09" />)
    const g = screen.getByRole('textbox', { name: 'Başlangıç' })
    expect(g).toHaveValue('09.01.2026')
    fireEvent.change(g, { target: { value: '31.02.2026' } })
    expect(g).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByTestId('deger')).toHaveTextContent('')
  })
  it('takvimden gün seçilir (Pazartesi başlar, Türkçe ay adı)', () => {
    render(<Kap ilk="2026-03-05" />)
    fireEvent.click(screen.getByRole('button', { name: 'Başlangıç: takvimi aç' }))
    const takvim = screen.getByRole('dialog', { name: 'Başlangıç takvimi' })
    expect(within(takvim).getByText('Mart 2026')).toBeInTheDocument()
    expect(within(takvim).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Pt', 'Sa', 'Ça', 'Pe', 'Cu', 'Ct', 'Pz'])
    expect(within(takvim).getByRole('button', { name: '5 Mart 2026' })).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(within(takvim).getByRole('button', { name: 'Sonraki ay' }))
    fireEvent.click(within(takvim).getByRole('button', { name: '14 Nisan 2026' }))
    expect(screen.getByTestId('deger')).toHaveTextContent('2026-04-14')
    expect(screen.getByRole('textbox', { name: 'Başlangıç' })).toHaveValue('14.04.2026')
    expect(screen.queryByRole('dialog', { name: 'Başlangıç takvimi' })).toBeNull()
  })
})

describe('kaynakta yerel tarih kutusu kalmadı', () => {
  it('web/src altında type="date" kullanımı yok', () => {
    const kok = join(__dirname, '..')
    const bulunan: string[] = []
    const gez = (d: string) => {
      for (const ad of readdirSync(d)) {
        if (ad === 'node_modules' || ad === 'test') continue
        const yol = join(d, ad)
        if (statSync(yol).isDirectory()) gez(yol)
        else if (/\.tsx?$/.test(ad) && /type=(\{tarih \? )?['"]date['"]|type=\{[^}]*'date'/.test(readFileSync(yol, 'utf8'))) bulunan.push(yol)
      }
    }
    gez(kok)
    expect(bulunan).toEqual([])
  })
})

describe('Tur 39 V1 — yazım sırasında yanlış güne dönmez; geçerlilik dışarı bildirilir', () => {
  it('maske: ayırıcı yazılmadan (silme) tek hane sıfırla doldurulmaz', () => {
    expect(tarihMaskesi('1.01.2025', false)).toBe('1.01.2025')
    expect(tarihMaskesi('15.1.2025', false)).toBe('15.1.2025')
    expect(tarihMaskesi('5.3.2026')).toBe('05.03.2026')
  })
  it('"15.01.2025" içinde günün bir hanesi silinince değer boşalır (01.01.2025 gönderilmez); odak kaybında tamamlanır', () => {
    render(<Kap ilk="2025-01-15" />)
    const g = screen.getByRole('textbox', { name: 'Başlangıç' })
    fireEvent.focus(g)
    fireEvent.change(g, { target: { value: '1.01.2025' } })
    expect(g).toHaveValue('1.01.2025')
    expect(screen.getByTestId('deger')).toHaveTextContent('')
    fireEvent.change(g, { target: { value: '16.01.2025' } })
    expect(screen.getByTestId('deger')).toHaveTextContent('2025-01-16')
    fireEvent.change(g, { target: { value: '6.01.2025' } })
    expect(screen.getByTestId('deger')).toHaveTextContent('')
    fireEvent.blur(g)
    expect(g).toHaveValue('06.01.2025')
    expect(screen.getByTestId('deger')).toHaveTextContent('2025-01-06')
  })
  it('kullanıcı ayırıcı yazınca tek hane doldurulur ("5." → "05.")', () => {
    render(<Kap />)
    const g = screen.getByRole('textbox', { name: 'Başlangıç' })
    fireEvent.focus(g)
    fireEvent.change(g, { target: { value: '5.' } })
    expect(g).toHaveValue('05.')
    fireEvent.change(g, { target: { value: '05.3/' } })
    expect(g).toHaveValue('05.03.')
  })
  it('onGecerlilik: boş ya da geçerli → true; dolu ama geçersiz/yarım → false', () => {
    const bildir: boolean[] = []
    function K() {
      const [v, setV] = useState('')
      return <TarihAlani aria-label="T" value={v} onChange={setV} onGecerlilik={(b) => bildir.push(b)} />
    }
    render(<K />)
    const g = screen.getByRole('textbox', { name: 'T' })
    fireEvent.change(g, { target: { value: '31.02.2025' } })
    expect(bildir.at(-1)).toBe(false)
    fireEvent.change(g, { target: { value: '15.01.2025' } })
    expect(bildir.at(-1)).toBe(true)
    fireEvent.change(g, { target: { value: '15.01.25' } })
    expect(bildir.at(-1)).toBe(false)
    fireEvent.change(g, { target: { value: '' } })
    expect(bildir.at(-1)).toBe(true)
  })
})
