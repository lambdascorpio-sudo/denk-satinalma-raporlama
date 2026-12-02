import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, mockServer, renderApp } from './harness'
import { parseDrawerRef } from '../drawer/drawerState'
import { parseYear } from '../shell/filters'

const loc = () => screen.getByTestId('location').textContent ?? ''

describe('global filtre (URL)', () => {
  it('firma seçimi URL’e yazılır ve API’ye company_id olarak gider', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(happyHandler)
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    // Tur 6 K2: Firma ve Yıl ayrı seçim kutusu değil — tek "Süzgeç" panelinin ilk iki bölümü
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    const panel = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    await user.click(await within(panel).findByRole('button', { name: /Tüm firmalar\s*2 firma/ }))
    await user.click(within(await screen.findByRole('dialog', { name: 'Firma' })).getByRole('radio', { name: /Üç A\.Ş\./ }))
    await waitFor(() => expect(loc()).toContain('firma=3'))
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/analytics/kpis' && c.search.includes('company_id=3'))).toBe(true),
    )
    // listeden gelindi → seçimden sonra listeye dönülür; Yıl bölümü
    const panel2 = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    await user.click(within(panel2).getByRole('button', { name: /Tüm yıllar/ }))
    await user.click(within(await screen.findByRole('dialog', { name: 'Yıl' })).getByRole('radio', { name: String(new Date().getFullYear()) }))
    await waitFor(() => expect(loc()).toContain(`yil=${new Date().getFullYear()}`))
    expect(loc()).toContain('firma=3')
  })

  it('derin bağlantı: ?firma=5&yil=2026 ilk istekte uygulanır', async () => {
    const { calls } = mockServer(happyHandler)
    renderApp('/ozet?firma=5&yil=2026')
    await screen.findByTestId('kpi-list')
    const kpiCall = calls.find((c) => c.path === '/api/analytics/kpis')
    expect(kpiCall?.search).toContain('company_id=5')
    expect(kpiCall?.search).toContain('year=2026')
    // Tur 6 K2: etkin firma ve yıl çubukta çip (seçim kutusu yok)
    expect(await screen.findByRole('button', { name: 'Firma: BS — Beş Ltd.' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Yıl: 2026' })).toBeInTheDocument()
  })

  it('geçersiz filtre API’ye gitmez', async () => {
    const { calls } = mockServer(happyHandler)
    renderApp('/ozet?firma=abc&yil=19999')
    await screen.findByTestId('kpi-list')
    const kpiCall = calls.find((c) => c.path === '/api/analytics/kpis')
    expect(kpiCall?.search).toBe('')
    expect(parseYear('1999')).toBeNull()
  })

  it('menü bağlantıları filtreyi korur, çekmeceyi taşımaz', async () => {
    mockServer(happyHandler)
    renderApp('/ozet?firma=3&yil=2026&cekmece=siparis:123')
    // Tur 6 K1: geniş çubukta grubun öğeleri açık (dar çubukta aynı öğeler grup menüsünde)
    const link = await screen.findByRole('link', { name: 'Siparişler' })
    expect(link.getAttribute('href')).toBe('/siparisler?firma=3&yil=2026')
  })
})

describe('süzgeç çipleri (Tur 6 K2)', () => {
  it('süzgeçsiz: seçim kutusu yok, çip yok, süzgeç satırı ve kapsam metni YOK (Mesaj 10)', async () => {
    mockServer(happyHandler)
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    expect(screen.queryByRole('combobox', { name: 'Firma' })).toBeNull()
    expect(screen.queryByRole('combobox', { name: 'Yıl' })).toBeNull()
    // Mesaj 10 (PUAN karar 4): "tüm firmalar · tüm yıllar" yazılmaz; süzgeç yokken satır hiç açılmaz
    await waitFor(() => expect(screen.getByTestId('karsilastir')).toBeInTheDocument())
    expect(screen.queryByTestId('suzgec-kapsam-metni')).toBeNull()
    expect(screen.queryByRole('group', { name: 'Genel filtre' })).toBeNull()
    expect(document.querySelector('.dui-filterbar')).toBeNull()
    expect(screen.queryByText(/tüm yıllar/i)).toBeNull()
    expect(screen.queryByRole('button', { name: /^Firma:/ })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Temizle' })).toBeNull()
    // süzgeç düğmesi üst çubukta (aramanın yanında); karşılaştır kaybolmaz — sayfa eylem yuvası yoksa üst çubukta
    expect(document.querySelector('.dui-topbar__filter')).toContainElement(screen.getByRole('button', { name: /^Süzgeç/ }))
    expect(document.querySelector('.dui-topbar__actions')).toContainElement(screen.getByTestId('karsilastir'))
  })

  it('etkin çipler: firma · yıl · alan; çip tıklanınca ilgili bölüm açılır, × kaldırır, Temizle hepsini', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(happyHandler)
    renderApp('/ozet?firma=3&yil=2026&f=evrak_tipi:PO002')
    await screen.findByTestId('kpi-list')
    const firmaCip = await screen.findByRole('button', { name: 'Firma: UC — Üç A.Ş.' })
    expect(screen.getByRole('button', { name: 'Yıl: 2026' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'evrak_tipi süzgecini kaldır' })).toBeInTheDocument() // alan listesi yok → ham ad
    expect(screen.queryByTestId('suzgec-kapsam-metni')).toBeNull()
    // mesaj8 K2: Süzgeç sayısı (firma + yıl + alan). Tur 6 H6: "+N" sabit "ilk iki çip" değil, genişliğe göre
    // hesaplanır (jsdom'da genişlik yok → hepsi görünür; ölçülü hâl t6-suzgec-tek-satir.test.tsx'te)
    expect(screen.getByRole('button', { name: 'Süzgeç · 3 etkin' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /süzgeç daha/ })).toBeNull()
    // çip → Firma bölümü; seçim anında uygulanır ve panel kapanır
    await user.click(firmaCip)
    const dlg = await screen.findByRole('dialog', { name: 'Firma' })
    expect(within(dlg).getByRole('radio', { name: /Üç A\.Ş\./ })).toBeChecked()
    await user.click(within(dlg).getByRole('radio', { name: /Beş Ltd\./ }))
    await waitFor(() => expect(loc()).toContain('firma=5'))
    expect(screen.queryByRole('dialog', { name: 'Firma' })).toBeNull()
    await waitFor(() => expect(calls.some((c) => c.path === '/api/analytics/kpis' && c.search.includes('company_id=5'))).toBe(true))
    // × yalnız o boyutu kaldırır
    await user.click(screen.getByRole('button', { name: 'Yıl süzgecini kaldır' }))
    await waitFor(() => expect(loc()).not.toContain('yil='))
    expect(loc()).toContain('firma=5')
    expect(loc()).toContain('f=evrak_tipi')
    // Temizle: firma + yıl + alan süzgeçleri
    await user.click(screen.getByRole('button', { name: 'Temizle' }))
    await waitFor(() => expect(loc()).toBe('/ozet'))
  })

  it('tek firmaya yetkili izleyici: firma çipi KİLİTLİ (kaldırılamaz), panelde firma bölümü yok', async () => {
    const user = userEvent.setup()
    mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: { ...ADMIN, id: 2, username: 'izleyici', role: 'viewer' } }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: [{ id: 3, name: 'Üç A.Ş.', code: 'UC' }] }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    const kilit = await screen.findByTestId('firma-kilit')
    expect(kilit).toHaveTextContent('Firma: UC — Üç A.Ş. · yetki')
    expect(within(kilit).queryByRole('button')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Firma süzgecini kaldır' })).toBeNull()
    // kilitli yetki çipi süzgeç sayılmaz ama satırı açık tutar (pano yalan söylemez); kapsam metni yazılmaz
    expect(screen.queryByTestId('suzgec-kapsam-metni')).toBeNull()
    expect(screen.getByRole('group', { name: 'Genel filtre' })).toContainElement(kilit)
    expect(screen.getByRole('button', { name: 'Süzgeç' })).toBeInTheDocument() // kilitli firma sayıya girmez
    await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
    const panel = await screen.findByRole('dialog', { name: /Süzgeç ekle/ })
    expect(within(panel).queryByRole('button', { name: /Tüm firmalar/ })).toBeNull()
    expect(within(panel).getByText(/yetkiniz tek firmayı kapsıyor/)).toBeInTheDocument()
    expect(within(panel).getByRole('button', { name: /Tüm yıllar/ })).toBeInTheDocument()
  })
})

describe('çekmece', () => {
  it('URL’den açılır, Esc ile kapanır ve URL temizlenir', async () => {
    const user = userEvent.setup()
    mockServer(happyHandler)
    renderApp('/ozet?firma=3&cekmece=siparis:123')
    const dlg = await screen.findByRole('dialog', { name: 'Sipariş #123' })
    expect(dlg).toBeInTheDocument()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(loc()).not.toContain('cekmece')
    expect(loc()).toContain('firma=3')
  })

  it('yığınlanır (sipariş → tedarikçi); Esc yalnız üstteki katmanı kapatır', async () => {
    const user = userEvent.setup()
    mockServer(happyHandler)
    renderApp('/ozet?cekmece=siparis:123')
    const order = await screen.findByRole('dialog', { name: 'Sipariş #123' })
    const links = await within(order).findAllByRole('button', { name: 'Tedarikçi <b>X</b>' })
    await user.click(links[0] as HTMLElement)
    // başlık kaydın adıdır; DB metni kaçışlı basılır: etiket metin olarak görünür, <b> öğesi oluşmaz
    const sup = await screen.findByRole('dialog', { name: 'Tedarikçi <b>X</b>' })
    expect(loc()).toContain('cekmece=siparis%3A123&cekmece=tedarikci%3A45')
    // Tur 36 SON: sipariş tarafıyla AYNI güç — Denk UI parçalarının <b>'si sınıf taşır (üst şerit değeri, dizin adı);
    // sınıfsız <b> ya da metni 'X' olan <b> = DB metninden oluşmuş öğe → ikisi de yok
    expect(Array.from(sup.querySelectorAll('b')).filter((b) => b.textContent === 'X' || !b.className).map((b) => `${b.className}:${b.textContent ?? ''}`)).toEqual([])
    // T36B: Denk UI parçaları (üst şerit, Sekmelerde dizini) kendi <b> öğesini taşır; DB metninden <b> öğesi OLUŞMAZ
    expect(Array.from(order.querySelectorAll('b')).filter((b) => b.textContent === 'X' || !b.className).map((b) => `${b.className}:${b.textContent ?? ''}`)).toEqual([])

    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Tedarikçi <b>X</b>' })).not.toBeInTheDocument())
    expect(screen.getByRole('dialog', { name: 'Sipariş #123' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('bozuk çekmece değeri yok sayılır', () => {
    expect(parseDrawerRef('siparis:12')).toEqual({ kind: 'siparis', id: 12 })
    expect(parseDrawerRef('siparis:0')).toBeNull()
    expect(parseDrawerRef('admin:1')).toBeNull()
    expect(parseDrawerRef('siparis:1;drop')).toBeNull()
  })
})
