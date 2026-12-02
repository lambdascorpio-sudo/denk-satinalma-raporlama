/**
 * Tur 86 ikinci paket: telefon analiz, ayar ve özet ekranları. Seçici tek satır, bilgi simgeleri "Bu sayfa hakkında"
 * alt sayfasında, kapalı düğmenin nedeni görünür, kesik metin yok, 768 ve üstü aynı.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Bilgi, BilgiToplayiciContext, useBilgiToplayici } from '../ui/Bilgi'
import { Answer, cumleMetni, telefonCumlesi } from '../ui/Answer'
import { Button } from '../ui/Controls'
import { PageFrame, TelefonSecici } from '../ui/PageFrame'

const telefonYap = (acik: boolean) => {
  window.matchMedia = ((q: string) => ({ matches: acik && q.includes('767'), media: q, onchange: null, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false })) as unknown as typeof window.matchMedia
}
afterEach(() => vi.restoreAllMocks())

function Kabuk({ children }: { children: React.ReactNode }) {
  const b = useBilgiToplayici()
  return (
    <BilgiToplayiciContext.Provider value={b.deger}>
      <button type="button" data-testid="say" onClick={b.ac}>{b.n}</button>
      {children}
      {b.sayfa}
    </BilgiToplayiciContext.Provider>
  )
}

const css = readFileSync(resolve(__dirname, '../ui/mobil.css'), 'utf8')
const blok = css.slice(css.indexOf('Tur 86: telefon analiz'))
const telefonBlok = blok.slice(blok.indexOf('@media screen and (max-width: 767px)'))

describe('Tur 86 telefon analiz', () => {
  it('seçici tek satır ve alt sayfadan seçer', () => {
    telefonYap(true)
    const onSec = vi.fn()
    render(<TelefonSecici ad="Analiz" secili="Fiyat" deger="fiyat" secenekler={[{ value: 'fiyat', label: 'Fiyat' }, { value: 'ekip', label: 'Ekip' }]} onSec={onSec} testId="s" />)
    expect(screen.getByTestId('s').textContent).toContain('Analiz: Fiyat')
    fireEvent.click(screen.getByTestId('s'))
    expect(screen.getByRole('button', { name: 'Fiyat' }).getAttribute('aria-current')).toBe('page')
    fireEvent.click(screen.getByRole('button', { name: 'Ekip' }))
    expect(onSec).toHaveBeenCalledWith('ekip')
    expect(screen.queryByTestId('s-sayfa')).toBeNull()
  })

  it('telefonda bilgi simgesi yazısız çoğalmaz, içerik alt sayfada kalır', () => {
    telefonYap(true)
    render(<Kabuk><Bilgi label="Harcama: dayanak">812 kayıttan hesaplandı</Bilgi></Kabuk>)
    expect(document.querySelector('.dui-bilgi__btn')).toBeNull()
    expect(screen.getByTestId('say').textContent).toBe('1')
    fireEvent.click(screen.getByTestId('say'))
    const sayfa = screen.getByTestId('sayfa-bilgi')
    expect(sayfa.textContent).toContain('Harcama: dayanak')
    expect(sayfa.textContent).toContain('812 kayıttan hesaplandı')
  })

  it('tablo satırındaki bilgi yerinde kalır, masaüstü değişmez', () => {
    telefonYap(true)
    const { unmount } = render(<Kabuk><div className="dui-table__row"><Bilgi label="Satır: dayanak">x</Bilgi></div></Kabuk>)
    expect(document.querySelector('.dui-bilgi__btn')).not.toBeNull()
    expect(screen.getByTestId('say').textContent).toBe('0')
    unmount()
    telefonYap(false)
    render(<Kabuk><Bilgi label="Masaüstü: dayanak">y</Bilgi></Kabuk>)
    expect(document.querySelector('.dui-bilgi__btn')).not.toBeNull()
  })

  it('kapalı düğmenin nedeni görünür, açık düğmede yok', () => {
    const { rerender } = render(<Button disabled neden="İlk sayfa">Önceki</Button>)
    expect(screen.getByText('İlk sayfa').className).toBe('dui-btn-neden')
    rerender(<Button neden="İlk sayfa">Önceki</Button>)
    expect(screen.queryByText('İlk sayfa')).toBeNull()
    expect(telefonBlok).toMatch(/\.dui-btn-neden\s*\{\s*display: inline-block/)
    expect(blok.slice(0, blok.indexOf('@media'))).toMatch(/\.dui-btn-neden[^{]*\{\s*display: none/)
  })

  it('telefonSerit: tablosuz bölümde şerit gizli, sekmeler sayfada', () => {
    telefonYap(true)
    render(<PageFrame density="pano" telefonSerit baslik="B" sekmeler={<span>Sekme</span>}><p>form</p></PageFrame>)
    expect((screen.getByTestId('telefon-serit') as HTMLElement).hidden).toBe(true)
    expect(document.querySelector('[data-yuva="sekmeler"]')?.textContent).toContain('Sekme')
    expect(document.querySelector('.dui-tel-sheet__body')?.textContent ?? '').not.toContain('Sekme')
  })

  it('gizli şerit telefonda yer kaplamaz: [hidden] kuralı şeridin display:flex kuralını ezer', () => {
    expect(telefonBlok).toMatch(/\.dui-tel-serit\[hidden\]\s*\{\s*display:\s*none;/)
    expect(css.indexOf('.dui-tel-serit[hidden]')).toBeGreaterThan(css.indexOf('.dui-tel-serit { display: flex'))
  })

  it('uzun karar cümlesi telefonda tümce sınırından bölünür; kalan yitmez', () => {
    expect(telefonCumlesi(['Harcama 21 Mn TL.'])).toBeNull()
    const uzun = ['Fiyatlar %3 arttı. ', { text: '5 kalem', title: 'Dayanak', detail: 'd' }, ' son alıma göre çok daha pahalı alındı ve fark büyüyor; ek bir cümle daha burada.']
    const b = telefonCumlesi(uzun)!
    expect(cumleMetni(b.gorunen)).toBe('Fiyatlar %3 arttı.')
    expect(`${cumleMetni(b.gorunen)} ${cumleMetni(b.kalan)}`).toBe(cumleMetni(uzun))
    // büyük harfli kısaltma tümce sonu sayılmaz; sınır bulunamazsa cümleye dokunulmaz
    expect(telefonCumlesi(['ADIM KARİYER HİZM. LTD. ŞTİ. firmasının teslim oranı beklenenin çok altında kaldı ve düşüyor'])).toBeNull()
    telefonYap(true)
    render(<Answer parts={uzun} testId="c" />)
    expect(screen.getByTestId('c').querySelector('.dui-sr')?.textContent).toContain('son alıma göre')
    expect(screen.getByRole('button', { name: 'Cümlenin tamamı' })).toBeTruthy()
  })

  it('telefonYazi: satır içi bilgi telefonda yazılı, masaüstünde simge', () => {
    telefonYap(true)
    const { unmount } = render(<Bilgi label="Fark" telefonYazi="Ayrıntı">x</Bilgi>)
    expect(screen.getByRole('button', { name: 'Fark' }).textContent).toBe('Ayrıntı')
    unmount()
    telefonYap(false)
    render(<Bilgi label="Fark" telefonYazi="Ayrıntı">x</Bilgi>)
    expect(screen.getByRole('button', { name: 'Fark' }).textContent).toBe('')
  })

  it('kesik metin, filtre başlığı, grup indirme ve 2x2 KPI telefon kuralları', () => {
    expect(telefonBlok).toMatch(/\.dui-finding__sentence, \.dui-locked__title[^{]*\{[^}]*white-space: normal/)
    expect(telefonBlok).toMatch(/\.dui-tf-pencere__ad \{ flex: 1/)
    expect(telefonBlok).toMatch(/\.dui-pop__close \{ position: static/)
    expect(telefonBlok).toMatch(/\.dui-grup-indir \{[^}]*width: 44px/)
    expect(telefonBlok).toMatch(/\.dui-kpistrip \{[^}]*repeat\(2, minmax\(0, 1fr\)\)/)
    expect(telefonBlok).toMatch(/\.dui-tel-secenek \{[^}]*white-space: nowrap/)
    expect(telefonBlok).toMatch(/\.dui-tel-goster \{[^}]*justify-content: center/)
  })

  it('Tur 86-g: liste açıklaması telefonda satırların altına iner', () => {
    expect(telefonBlok).toMatch(/\.dui-touchlist > \.dui-touchlist__label\.dui-tek-satir \{[^}]*order: 9/)
    expect(telefonBlok).toMatch(/\.dui-touchlist:has\(> \.dui-touchlist__label\.dui-tek-satir\) \{[^}]*flex-direction: column/)
  })

  it('Tur 86-g: Sözlük ve Kullanıcılar araç satırı ⋯ alt sayfasında, Tüm kurallar konu seçicisi tek satır', () => {
    const oku = (y: string) => readFileSync(resolve(__dirname, '..', y), 'utf8')
    expect(oku('pages/ayarlar/Sozluk.tsx')).toMatch(/<TelefonAraci className="dui-ayar-tanim-arac">/)
    expect(oku('pages/ayarlar/Kullanicilar.tsx')).toMatch(/<TelefonAraci className="dui-toolbar">[\s\S]{0,400}kullanici-ozet/)
    const kural = oku('pages/ayarlar/kurallar/KuralListesi.tsx')
    // Tur 88-A: telefonda konu Filtre penceresinde (Segmented; şeritte sayfa adı + Filtre aynı satır)
    expect(kural).toMatch(/suzgecli && telefon && \([\s\S]{0,240}<Segmented\s+label="Konu"/)
    expect(kural).toMatch(/suzgecli && !telefon && \([\s\S]{0,80}dui-ayar-kural-konular/)
  })
})
