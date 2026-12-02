import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { AppShell, DataTable, DecisionHeader, FilterBar, KpiTile, NoticeCard, StatusBadge, ThumbBar, sortRows, type Column, type NavGroup } from '../ui'
import { clip } from '../ui/FlowMap'

describe('StatusBadge — durum dili', () => {
  it('veri yok TARALI; gerçek sıfır onay simgeli ve veri yoktan ayrı', () => {
    render(
      <>
        <StatusBadge kind="veri-yok" />
        <StatusBadge kind="gercek-sifir" />
        <StatusBadge kind="kismi" />
        <StatusBadge kind="hata" />
        <StatusBadge kind="notr">arttı</StatusBadge>
      </>,
    )
    const vy = screen.getByText('veri yok')
    expect(vy).toHaveAttribute('data-state', 'veri-yok')
    expect(vy.className).toContain('dui-badge--hatch')
    const gs = screen.getByText('doğrulanmış sıfır')
    expect(gs).toHaveAttribute('data-state', 'gercek-sifir')
    expect(gs.className).not.toContain('hatch')
    expect(screen.getByText('kısmi veri')).toHaveAttribute('data-state', 'kismi')
    expect(screen.getByText('hata')).toHaveAttribute('data-state', 'hata')
    // nötr: iyi/kötü rengi sınıfı taşımaz
    const n = screen.getByText('arttı')
    expect(n.className).not.toMatch(/iyilesiyor|kotulesiyor/)
  })

  it('yükleniyor iskeleti meşgul olarak duyurulur', () => {
    render(<StatusBadge kind="yukleniyor" />)
    expect(screen.getByRole('status')).toHaveAttribute('aria-busy', 'true')
  })

  it('hata kartı uyarı rolünde; kısmi kart değil', () => {
    render(
      <>
        <NoticeCard kind="hata" title="Alınamadı">x</NoticeCard>
        <NoticeCard kind="kismi" title="3 firmada veri yok">y</NoticeCard>
      </>,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('Alınamadı')
    expect(screen.getByText('3 firmada veri yok').closest('[data-state]')).toHaveAttribute('data-state', 'kismi')
  })
})

describe('KpiTile', () => {
  it('"Neden?" dayanağı (basis) gösterir; Esc kapatır', async () => {
    const user = userEvent.setup()
    render(
      <KpiTile
        label="Ort. süre"
        value="19,7"
        unit="gün"
        compare={{ available: false }}
        why={{
          title: 'Nasıl hesaplandı?',
          basis: {
            formula: 'ortalama(b − a)',
            included: { n: 4009, total: 5191, unit: 'kalem' },
            notes: [{ count: 1182, text: 'kalemde tarih yok, hesaba girmedi' }],
          },
        }}
      />,
    )
    await user.click(screen.getByRole('button', { name: 'Ort. süre: nasıl hesaplandı?' }))
    const dlg = screen.getByRole('dialog', { name: 'Nasıl hesaplandı?' })
    expect(dlg).toHaveTextContent('4.009 / 5.191 kalem')
    expect(dlg).toHaveTextContent('1.182')
    expect(dlg).toHaveTextContent('ortalama(b − a)')
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('değer yoksa "veri yok" (0 değil); önceki dönem yoksa bunu söyler', () => {
    render(<KpiTile label="OTIF" value={null} compare={{ available: false }} />)
    const tile = screen.getByRole('article', { name: 'OTIF' })
    expect(tile).toHaveTextContent('veri yok')
    expect(tile).toHaveTextContent('önceki dönem: veri yok')
    expect(tile).not.toHaveTextContent(/\d/)
  })
})

describe('DecisionHeader', () => {
  it('parça yoksa iddia üretmez — yalnız "veri yok"', () => {
    render(<DecisionHeader title="Deneme" parts={[]} />)
    const p = screen.getByTestId('karar-cumlesi')
    expect(p).toHaveTextContent('veri yok')
    expect(p).not.toHaveTextContent(/\d/)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('bağlantılı değer dayanağını açar', async () => {
    const user = userEvent.setup()
    render(<DecisionHeader title="Deneme" parts={['Toplam ', { text: '10', mono: true, title: 'Dayanak', detail: <span>3 kayıt</span> }, '.']} />)
    await user.click(screen.getByRole('button', { name: '10' }))
    expect(screen.getByRole('dialog', { name: 'Dayanak' })).toHaveTextContent('3 kayıt')
  })
})

type R = { id: string; ad: string; tutar: number | null }
const COLS: Column<R>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad },
  { key: 'tutar', header: 'Tutar', cell: (r) => String(r.tutar ?? '—'), sortValue: (r) => r.tutar, align: 'end' },
]
const ROWS: R[] = [
  { id: 'a', ad: 'Çelik', tutar: 5 },
  { id: 'b', ad: 'Ambalaj', tutar: null },
  { id: 'c', ad: 'Enerji', tutar: 9 },
]

describe('DataTable', () => {
  it('veri yok sıralamada her yönde EN SONA (0 sayılmaz)', () => {
    const col = COLS[1]
    expect(sortRows(ROWS, col, 'asc').map((r) => r.id)).toEqual(['a', 'c', 'b'])
    expect(sortRows(ROWS, col, 'desc').map((r) => r.id)).toEqual(['c', 'a', 'b'])
  })

  it('başlık sıralar; j/k gezer, x seçer, Enter açar', async () => {
    const user = userEvent.setup()
    const onOpen = vi.fn()
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Deneme" onOpen={onOpen} selectable />)
    await user.click(screen.getByRole('button', { name: 'Tutar' }))
    const grid = screen.getByRole('grid', { name: 'Deneme' })
    const rows = () => within(grid).getAllByRole('row').slice(1)
    expect(rows()[0]).toHaveTextContent('Enerji')
    expect(within(grid).getByRole('columnheader', { name: /Tutar/ })).toHaveAttribute('aria-sort', 'descending')
    grid.focus()
    await user.keyboard('j')
    await user.keyboard('x')
    expect(rows()[1]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Enter}')
    expect(onOpen).toHaveBeenCalledWith(ROWS[0])
    await user.keyboard('k{Enter}')
    expect(onOpen).toHaveBeenLastCalledWith(ROWS[2])
  })

  it('sanal liste: 41.000 satırda yalnız görünenler DOM’da', () => {
    const many: R[] = Array.from({ length: 41000 }, (_, i) => ({ id: String(i), ad: `S${i}`, tutar: i }))
    render(<DataTable rows={many} columns={COLS} rowKey={(r) => r.id} label="Çok" height={360} />)
    const n = within(screen.getByRole('grid', { name: 'Çok' })).getAllByRole('row').length
    expect(n).toBeLessThan(40)
    expect(screen.getByRole('grid', { name: 'Çok' })).toHaveAttribute('aria-rowcount', '41001')
  })

  it('T12B: rowHeight verilince veri satırı O yükseklikte çizilir (sanal liste hesabıyla aynı); verilmezse CSS jetonu', () => {
    const { unmount } = render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="İki satır" rowHeight={64} />)
    const veri = within(screen.getByRole('grid', { name: 'İki satır' })).getAllByRole('row').slice(1)
    expect(veri).toHaveLength(3)
    for (const r of veri) expect(r.style.height).toBe('64px')
    // başlık satırı jetonda kalır
    expect(within(screen.getByRole('grid', { name: 'İki satır' })).getAllByRole('row')[0]!.style.height).toBe('')
    unmount()
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Tek satır" />)
    for (const r of within(screen.getByRole('grid', { name: 'Tek satır' })).getAllByRole('row').slice(1)) expect(r.style.height).toBe('')
  })
})

describe('T12B düzen korumaları (jsdom yerleşim ölçmez; ölçüm Playwright raporunda)', () => {
  const oku = (ad: string) => readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), `../ui/${ad}`), 'utf8')
  const kural = (css: string, sec: string) => {
    const i = css.indexOf(`${sec} {`)
    return i < 0 ? '' : css.slice(i, css.indexOf('}', i))
  }
  it('Stepper: adım içerikten başlar, eşit pay (flex-basis 0 + min-width 0) yok — uzun ad sonraki noktaya binmez', () => {
    const k = kural(oku('forms.css'), '.dui-steps__item')
    expect(k).toMatch(/flex:\s*1 0 auto/)
    expect(k).not.toMatch(/flex:\s*1 1 0/)
    expect(k).not.toMatch(/min-width:\s*0/)
  })
  it('telefon tam ekran sayfa: üst boşluk jetonunu izler, sabit -24px yok (masaüstü .dui-subnav ile aynı hesap)', () => {
    const k = kural(oku('mobil.css'), '.dui-phonepage')
    expect(k).toContain('calc(-1 * var(--dui-main-pad-top))')
    expect(k).not.toMatch(/-24px/)
  })
})

describe('Denk UI hizalama (mesaj3 ds-bilesenler)', () => {
  it('tema anahtarı <html data-tema="koyu|acik"> yazar', async () => {
    const user = userEvent.setup()
    render(
      <AppShell brand="Denk Dashboard" product="Deneme" groups={[{ key: "a", label: "A", items: [<li key="a">A</li>] }]} user={{ name: 'k', menu: null }}>
        <p>içerik</p>
      </AppShell>,
    )
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ })) // mesaj8 K1: tema kullanıcı menüsünde
    await user.click(screen.getByRole('button', { name: 'Koyu tema' }))
    expect(document.documentElement.dataset.tema).toBe('koyu')
    await user.click(screen.getByRole('button', { name: 'Açık tema' }))
    expect(document.documentElement.dataset.tema).toBe('acik')
  })

  it('kilitli rozet ve uzun akış etiketi kısaltması (tam ad araç ipucunda)', () => {
    render(<StatusBadge kind="kilitli">kilitli · sütun yok</StatusBadge>)
    expect(screen.getByText('kilitli · sütun yok')).toHaveAttribute('data-state', 'kilitli')
    expect(clip('ARTUYD AMBALAJ DIŞ TİCARET ANONİM ŞİRKETİ', 120)).toMatch(/…$/)
    expect(clip('Kısa ad', 120)).toBe('Kısa ad')
  })
})

// ── Tur 6 kabuk: gezinme grupları · kullanıcı menüsü · alt çubuk · taşma kuralları ─────────────────────────
const GRUPLAR: NavGroup[] = [
  { key: 'a', label: 'Birinci', current: 'İki', items: [<li key="1"><a href="#1">Bir</a></li>, <li key="2"><a href="#2" aria-current="page">İki</a></li>] },
  { key: 'b', label: 'İkinci', items: [<li key="3"><a href="#3">Üç</a></li>, <li key="4"><a href="#4">Dört</a></li>] },
]
const cssOku = (ad: string) => readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), `../ui/${ad}`), 'utf8')

describe('Denk UI kabuk (Tur 6 K1–K4)', () => {
  it('grup düğmesi: etkin grup vurgulu + etikette sayfa adı; tıklayınca menü açılır, dışarı tıklama kapatır', async () => {
    const user = userEvent.setup()
    render(
      <AppShell brand="Marka" product="Ürün" groups={GRUPLAR}>
        <p>içerik</p>
      </AppShell>,
    )
    const nav = screen.getByRole('navigation', { name: 'Ana gezinme' })
    const etkin = within(nav).getByRole('button', { name: 'Birinci · İki' })
    expect(etkin.closest('li')?.className).toContain('dui-navgroup--on')
    expect(within(nav).getByRole('button', { name: 'İkinci' }).closest('li')?.className).not.toContain('dui-navgroup--on')
    expect(within(nav).queryByRole('list', { name: 'Birinci' })).toBeNull() // kapalıyken açılır menü yok
    await user.click(etkin)
    expect(etkin).toHaveAttribute('aria-expanded', 'true')
    expect(within(within(nav).getByRole('list', { name: 'Birinci' })).getAllByRole('link').map((a) => a.textContent)).toEqual(['Bir', 'İki'])
    await user.click(screen.getByText('içerik'))
    expect(within(nav).queryByRole('list', { name: 'Birinci' })).toBeNull()
  })

  it('klavye: ↓ menüyü açıp ilk öğeye odaklanır, ↓/↑ döner, Esc kapatıp düğmeye döner, ←/→ gruplar arası', async () => {
    render(
      <AppShell brand="Marka" product="Ürün" groups={GRUPLAR}>
        <p>içerik</p>
      </AppShell>,
    )
    const b1 = screen.getByRole('button', { name: 'Birinci · İki' })
    const b2 = screen.getByRole('button', { name: 'İkinci' })
    b1.focus()
    fireEvent.keyDown(b1, { key: 'ArrowRight' })
    expect(b2).toHaveFocus()
    fireEvent.keyDown(b2, { key: 'ArrowLeft' })
    expect(b1).toHaveFocus()
    fireEvent.keyDown(b1, { key: 'ArrowDown' })
    const menu = await screen.findByRole('list', { name: 'Birinci' })
    const m = within(menu)
    await waitFor(() => expect(m.getByRole('link', { name: 'Bir' })).toHaveFocus())
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(m.getByRole('link', { name: 'İki' })).toHaveFocus()
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(m.getByRole('link', { name: 'Bir' })).toHaveFocus() // döngüsel
    fireEvent.keyDown(menu, { key: 'ArrowUp' })
    expect(m.getByRole('link', { name: 'İki' })).toHaveFocus()
    fireEvent.keyDown(document.activeElement as Element, { key: 'Escape' })
    expect(screen.queryByRole('list', { name: 'Birinci' })).toBeNull()
    expect(b1).toHaveFocus()
    expect(b1).toHaveAttribute('aria-expanded', 'false')
  })

  // Tur 62-C: kademe tahmini sayfadan bağımsız — etkin sayfa bağlantısı kalın çizilir (çubuk birkaç px genişler); hangi
  // bağlantının etkin olduğu (ya da hiçbirinin olmadığı: Ayarlar, bilinmeyen adres) sınırdaki kademeyi DEĞİŞTİRMEZ.
  // Sahte yerleşim: çubuk doğal 1227 px, etkin bağlantı +5 px; pencere 1440 → sığan 1420, sayfa payı 190.
  it('üst çubuk kademesi etkin sayfa bağlantısına bağlı değil (kalın bağlantı en geniş hâliyle ölçülür)', () => {
    vi.stubGlobal('innerWidth', 1440)
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (this: HTMLElement) {
      return this.classList.contains('dui-topbar') ? 1440 : 0
    })
    vi.spyOn(Element.prototype, 'getClientRects').mockImplementation(() => [new DOMRect(0, 0, 10, 10)] as unknown as DOMRectList)
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      if (!this.classList.contains('dui-topbar')) return new DOMRect()
      const kalin = this.querySelector(".dui-navgroup__inline a[aria-current='page'], .dui-navgroup__inline a.active") ? 5 : 0
      return new DOMRect(0, 0, (this.classList.contains('dui-topbar--sik') ? 900 : 1227) + kalin, 48)
    })
    const kademe = (gruplar: NavGroup[]) => {
      const { container, unmount } = render(
        <AppShell brand="Marka" product="Ürün" groups={gruplar}>
          <p>içerik</p>
        </AppShell>,
      )
      const bar = container.querySelector('.dui-topbar')!
      const k = bar.classList.contains('dui-topbar--dar') ? 'dar' : bar.classList.contains('dui-topbar--sik') ? 'sik' : 'duz'
      // ölçüm sonrası bağlantılar eski hâline döner (etkin bağlantı React'in yazdığı gibi kalır)
      const etkin = [...container.querySelectorAll('.dui-navgroup__inline a')].map((a) => a.getAttribute('aria-current'))
      unmount()
      return { k, etkin }
    }
    const etkinSayfali = kademe(GRUPLAR)
    const etkinSayfasiz = kademe([
      { key: 'a', label: 'Birinci', items: [<li key="1"><a href="#1">Bir</a></li>, <li key="2"><a href="#2">İki</a></li>] },
      ...GRUPLAR.slice(1),
    ])
    expect(etkinSayfali.etkin).toEqual([null, 'page', null, null])
    expect(etkinSayfasiz.etkin).toEqual([null, null, null, null])
    // 1227 + 5 (en geniş kalın bağlantı) + 190 > 1420 → her iki sayfada da sık; eskiden etkinsiz sayfa düz kalıyordu
    expect(etkinSayfali.k).toBe('sik')
    expect(etkinSayfasiz.k).toBe('sik')
  })

  it('kullanıcı menüsü: çubukta yalnız simge (ad ipucunda); menüde ad + rol, tema, çağıranın içeriği; Esc kapatır', async () => {
    const user = userEvent.setup()
    render(
      <AppShell brand="Marka" product="Ürün" groups={GRUPLAR} user={{ name: 'cok.uzun.bir.kullanici.adi', detail: 'rol', menu: <button type="button">Menü eylemi</button> }}>
        <p>içerik</p>
      </AppShell>,
    )
    const dugme = screen.getByRole('button', { name: 'Kullanıcı menüsü: cok.uzun.bir.kullanici.adi' })
    expect(dugme).not.toHaveTextContent('cok.uzun') // uzun ad çubuğu itemez
    expect(dugme).toHaveAttribute('title', 'cok.uzun.bir.kullanici.adi (rol)')
    expect(screen.queryByRole('group', { name: 'Tema' })).toBeNull() // tema çubukta değil
    await user.click(dugme)
    const panel = screen.getByRole('group', { name: 'Kullanıcı' })
    expect(within(panel).getByText('rol')).toBeInTheDocument()
    expect(within(panel).getByRole('group', { name: 'Tema' })).toBeInTheDocument() // dar çubukta tema buradan
    expect(within(panel).getByRole('button', { name: 'Menü eylemi' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('group', { name: 'Kullanıcı' })).toBeNull()
    expect(dugme).toHaveFocus()
  })

  it('alt çubuk: geniş ekranda yok; ≤1023 px (tablet dikey dahil) görünür, "Daha fazla" alttan sayfa açar', () => {
    const stub = (eslesen: string[]) =>
      vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
    stub([])
    const { unmount } = render(<ThumbBar items={[<li key="a"><a href="#a">A</a></li>]} more={{ label: 'Daha fazla', content: <p>kalan</p> }} />)
    expect(screen.queryByTestId('dui-thumbbar')).toBeNull()
    unmount()
    stub(['(max-width: 1023px)'])
    render(<ThumbBar items={[<li key="a"><a href="#a">A</a></li>]} more={{ label: 'Daha fazla', content: <p>kalan</p> }} />)
    fireEvent.click(within(screen.getByTestId('dui-thumbbar')).getByRole('button', { name: 'Daha fazla' }))
    expect(within(screen.getByRole('dialog', { name: 'Daha fazla' })).getByText('kalan')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Kapat' }))
    expect(screen.queryByRole('dialog', { name: 'Daha fazla' })).toBeNull()
  })

  it('süzgeç çubuğu: giriş kaydırma kabının dışında, çipler ortada, eylemler sonda', () => {
    render(
      <FilterBar lead={<button type="button">Giriş</button>} end={<button type="button">Eylem</button>} chips={[{ key: 'c', node: <span>çip</span> }]} />,
    )
    const bar = screen.getByRole('group', { name: 'Genel filtre' })
    expect([...bar.children].map((c) => c.className)).toEqual(['dui-fbar__lead', 'dui-fbar__items', 'dui-fbar__end'])
    expect(screen.queryByRole('button', { name: /Filtre/ })).toBeNull() // eski telefon düğmesi + tam ekran kalktı
  })

  it('daralma kuralları (CSS, mesaj8 K1): ≥1440 tüm öğeler, 1280 etkin grup, daha dar grup düğmesi; eski "Menü"/"Diğer" yok', () => {
    const ui = cssOku('ui.css')
    const blok = (mq: string) => ui.split(`@media (${mq})`).slice(1).map((b) => b.slice(0, b.indexOf('\n}'))).join('\n')
    expect(ui).toMatch(/\.dui-navgroup__inline\s*\{\s*display:\s*none/) // varsayılan (dar): yalnız grup düğmesi
    expect(blok('min-width: 1440px')).toMatch(/\.dui-navgroup__inline\s*\{\s*display:\s*flex[\s\S]*\.dui-navgroup__btn\s*\{\s*display:\s*none/)
    expect(blok('min-width: 1280px) and (max-width: 1439px')).toMatch(/\.dui-navgroup--on \.dui-navgroup__inline\s*\{\s*display:\s*flex/)
    expect(ui).not.toMatch(/dui-menu-btn|dui-nav__more|dui-nav__extra|dui-fbar__toggle|dui-topbar__theme/)
    expect(blok('max-width: 767px')).toMatch(/\.dui-fbar > \.dui-fbar__items,\s*\.dui-fbar__end\s*\{\s*display:\s*none/) // telefonda yalnız Süzgeç
    // Tur 6 H6: eski "dar çubukta ilk iki çip" CSS kuralı kalktı — "+N" genişliğe göre FilterBar'da hesaplanır; çubuk tek satır
    expect(ui).not.toMatch(/\.dui-dchip:nth-child\(n \+ 3 of \.dui-dchip\)/)
    expect(ui).toMatch(/\.dui-fbar > \.dui-fbar__items\s*\{\s*flex-wrap:\s*nowrap;\s*overflow:\s*hidden/)
    expect(ui).toMatch(/\.dui-shell__head\s*\{\s*position:\s*sticky/) // kabuk yapışık
    // K3: sıklık belirteçlerden
    const tok = cssOku('tokens.css')
    expect(tok).toMatch(/--dui-shell-h:\s*48px/)
    expect(tok).toMatch(/--dui-filter-h:\s*40px/) // Mesaj 10: etkin süzgeç satırı 40
    expect(ui).toMatch(/\.dui-main\s*\{[^}]*padding:\s*var\(--dui-main-pad-top\)[^}]*gap:\s*var\(--dui-main-gap\)/)
    // alt çubuk ≤1023: içerik çubuğun altında kalmaz
    expect(cssOku('mobil.css')).toMatch(/@media \(max-width: 1023px\)\s*\{\s*body:has\(\.dui-thumbbar\) \.dui-main/)
  })
})
