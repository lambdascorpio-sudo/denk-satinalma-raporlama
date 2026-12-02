/**
 * Tur 11 T11A: aramalı seçici (SearchSelect) · eşleme tablosunda kullanılan alanın düşmesi + "N alan kaldı" ·
 * gözden kaçan dolu sütun uyarısı · boş şablon indir bağlantısı. Veriler uydurmadır.
 */
import { describe, expect, it } from 'vitest'
import { useState } from 'react'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SearchSelect, katla, suzSecenek, type SearchOption } from '../ui'
import { happyHandler, mockServer, renderApp, type Handler, alanOdakliPano } from './harness'
import { eslemeAta, eslemeSecenekleri } from '../pages/IceriAktarPage'
import { parseDataTypes } from '../pages/iceriAktar/veri'

const OPTS: SearchOption[] = [
  { value: '', label: 'serbest alan olarak sakla' },
  { value: 'no', label: 'Sipariş No', group: 'Zorunlu (eşlenmemiş)' },
  { value: 'irs', label: 'İrsaliye No', group: 'Diğer alanlar' },
  { value: 'tip', label: 'Istek Tipi', group: 'Diğer alanlar' },
  { value: 'kur', label: 'Kur', group: 'Diğer alanlar' },
]

function Harness({ initial = '' }: { initial?: string }) {
  const [v, setV] = useState(initial)
  return (
    <>
      <SearchSelect label="Deneme alanı" value={v} onChange={setV} options={OPTS} />
      <output data-testid="deger">{v}</output>
    </>
  )
}

describe('SearchSelect', () => {
  it('Türkçe katlama: i/ı/İ/I ve aksan duyarsız', () => {
    expect(katla('İRSALİYE')).toBe('irsaliye')
    expect(katla('Istek')).toBe('istek')
    expect(katla('Sipariş')).toBe('siparis')
    expect(suzSecenek(OPTS, 'irsal').map((o) => o.value)).toEqual(['irs'])
    expect(suzSecenek(OPTS, 'ISTEK').map((o) => o.value)).toEqual(['tip'])
    expect(suzSecenek(OPTS, 'siparis no').map((o) => o.value)).toEqual(['no'])
  })

  it('açılır, aramayla süzer, grup başlığı ve "eşleşen yok" gösterir, seçili işaretli', async () => {
    const user = userEvent.setup()
    render(<Harness initial="kur" />)
    const cb = screen.getByRole('combobox', { name: 'Deneme alanı' })
    expect(cb).toHaveTextContent('Kur')
    expect(cb).toHaveAttribute('aria-expanded', 'false')
    await user.click(cb)
    expect(cb).toHaveAttribute('aria-expanded', 'true')
    const list = screen.getByRole('listbox', { name: 'Deneme alanı' })
    expect(within(list).getByRole('group', { name: 'Zorunlu (eşlenmemiş)' })).toBeInTheDocument()
    expect(within(list).getByRole('option', { name: 'Kur' })).toHaveAttribute('aria-selected', 'true')
    const ara = screen.getByRole('searchbox', { name: 'Ara' })
    expect(ara).toHaveFocus()
    await user.type(ara, 'IRSAL')
    expect(within(list).getAllByRole('option').map((o) => o.textContent)).toEqual(['İrsaliye No'])
    await user.clear(ara)
    await user.type(ara, 'zzz')
    expect(within(list).queryAllByRole('option')).toHaveLength(0)
    expect(list).toHaveTextContent('eşleşen yok')
  })

  it('klavye: ↓ ↓ Enter seçer; Esc seçmeden kapatır ve odağı tetikleyiciye verir', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    const cb = screen.getByRole('combobox', { name: 'Deneme alanı' })
    await user.click(cb)
    await user.keyboard('{ArrowDown}{ArrowDown}{Enter}')
    expect(screen.getByTestId('deger')).toHaveTextContent('irs')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(cb).toHaveFocus()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByRole('listbox')).toBeInTheDocument()
    await user.keyboard('{ArrowDown}{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(screen.getByTestId('deger')).toHaveTextContent('irs')
    expect(cb).toHaveFocus()
  })
})

const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      amount_excl_tax: { label: 'Tutar (KDV Hariç)', required: false },
      currency: { label: 'Para Birimi', required: false },
    },
  },
}
const PREVIEW = {
  headers: ['SIP_NO', 'FIRMA', 'TUTAR', 'DOVIZ', 'BOS_SUTUN', 'ACIKLAMA'],
  preview_rows: [
    ['1', 'A', '10', 'TL', '', 'acil'],
    ['2', 'B', '20', '', '', ''],
  ],
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true, zorlandi: false },
  // TUTAR önerilmiş (kullanıcı onaylayacak); DOVIZ sunucu tarafından para birimine şüpheli aday gösterilmiş, önerilmemiş
  suggested_mappings: { orders: { order_no: 0, supplier_name: 1, amount_excl_tax: null, currency: null } },
  suspect_mappings: { orders: { currency: { tur: 'tur_celiskisi', sutun: 3, baslik: 'DOVIZ', onerildi: false, neden: 'örnekler para birimi değil' } } },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'zorunlu alanlar eşlendi' },
}

function handler(): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: PREVIEW }
    }
    return happyHandler(url, init)
  }
}

async function eslemeyeGit() {
  const user = userEvent.setup()
  mockServer(handler())
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  await alanOdakliPano(user)
  await screen.findByRole('region', { name: 'Eşlemeyi çözmek için buraya bırakın' })
  return user
}

describe('İçeri Aktar eşleme (T11A)', () => {
  it('başka satırda kullanılan alan seçeneklerden düşer; sayaç eşledikçe azalır', async () => {
    const user = await eslemeyeGit()
    expect(screen.getByTestId('kalan-alan')).toHaveTextContent('2 alan kaldı')
    await user.click(screen.getByRole('combobox', { name: 'TUTAR alanı' }))
    let list = screen.getByRole('listbox', { name: 'TUTAR alanı' })
    const once = within(list).getAllByRole('option').map((o) => o.textContent)
    expect(once).toEqual(['serbest alan olarak sakla', 'Tutar (KDV Hariç)', 'Para Birimi'])
    expect(once).not.toContain('Sipariş No') // SIP_NO sütununa önerildi (T11C: öneri de alanı tutar)
    await user.click(within(list).getByRole('option', { name: 'Tutar (KDV Hariç)' }))
    expect(screen.getByTestId('kalan-alan')).toHaveTextContent('1 alan kaldı')
    await user.click(screen.getByRole('combobox', { name: 'DOVIZ alanı' }))
    list = screen.getByRole('listbox', { name: 'DOVIZ alanı' })
    expect(within(list).getAllByRole('option').map((o) => o.textContent)).toEqual(['serbest alan olarak sakla', 'Para Birimi'])
  })

  it('çözülen öneri alanı serbest bırakır: zorunlu eşlenmemişler en üstte; kendi seçimi "Seçili" grubunda (saf işlev)', async () => {
    const user = await eslemeyeGit()
    await user.click(screen.getByRole('button', { name: 'Sipariş No eşlemesini çöz' }))
    await user.click(screen.getByRole('combobox', { name: 'TUTAR alanı' }))
    const list = screen.getByRole('listbox', { name: 'TUTAR alanı' })
    const zorunlu = within(list).getByRole('group', { name: 'Zorunlu (eşlenmemiş)' })
    expect(within(zorunlu).getAllByRole('option').map((o) => o.textContent)).toEqual(['Sipariş No'])
    await user.keyboard('{Escape}')
    const t = parseDataTypes(TYPES)[0]!
    const secenek = eslemeSecenekleri(t, { 0: 'order_no', 1: 'supplier_name' }, 1)
    expect(secenek.filter((o) => o.group === 'Seçili').map((o) => o.label)).toEqual(['Tedarikçi Adı (zorunlu)'])
  })

  it('gözden kaçan sütun: dolu eşlenmemiş görünür, boş görünmez; önerilen alan tek tıkla eşlenir ve uyarıdan düşer', async () => {
    const user = await eslemeyeGit()
    const kart = screen.getByTestId('kacan-sutunlar')
    expect(kart).toHaveTextContent('önizlemedeki 2 satıra göre')
    let satirlar = within(kart).getAllByRole('listitem').map((li) => li.textContent ?? '')
    expect(satirlar.some((t) => t.startsWith('TUTAR') && t.includes('%100'))).toBe(true)
    expect(satirlar.some((t) => t.startsWith('ACIKLAMA') && t.includes('%50') && t.includes('acil'))).toBe(true)
    expect(satirlar.some((t) => t.startsWith('BOS_SUTUN'))).toBe(false)
    expect(satirlar.find((t) => t.startsWith('ACIKLAMA'))).not.toContain('olabilir')
    // sunucunun önerdiği (şüpheli olmayan) alan: SIP_NO önerisi çözülünce kartta tek tık önerisiyle döner
    await user.click(screen.getByRole('button', { name: 'Sipariş No eşlemesini çöz' }))
    satirlar = within(screen.getByTestId('kacan-sutunlar')).getAllByRole('listitem').map((li) => li.textContent ?? '')
    expect(satirlar.find((t) => t.startsWith('SIP_NO'))).toContain('şu alan olabilir: Sipariş No')
    await user.click(within(screen.getByTestId('kacan-sutunlar')).getByRole('button', { name: 'Sipariş No alanına eşle' }))
    expect(screen.getByTestId('esli-order_no')).toHaveTextContent('onaylı') // açık tıklama = onaylı eşleme
    expect(within(screen.getByTestId('kacan-sutunlar')).queryByText('SIP_NO')).not.toBeInTheDocument()
    // elle eşlenen de düşer
    await user.click(screen.getByRole('combobox', { name: 'TUTAR alanı' }))
    await user.click(screen.getByRole('option', { name: 'Tutar (KDV Hariç)' }))
    expect(within(screen.getByTestId('kacan-sutunlar')).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      expect.stringMatching(/^DOVIZ/),
      expect.stringMatching(/^ACIKLAMA/),
    ])
    // Tur 22C: kalan tek sütun yalnız "serbest alan olarak saklanır" (öneri/kontrol yok) — normal durum: kart çıkmaz,
    // bilgi "Dosya sütunları" başlığının (i)'sinde; sütun solda kendi doluluk ve örneğiyle durur
    await user.click(screen.getByRole('combobox', { name: 'DOVIZ alanı' }))
    await user.click(screen.getByRole('option', { name: 'Para Birimi' }))
    expect(screen.queryByTestId('kacan-sutunlar')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Eşlenmeyen sütunlar: ne olur' }))
    expect(screen.getByTestId('serbest-bilgi')).toHaveTextContent('Eşlenmeyen 1 dolu sütun serbest alan olarak saklanır')
  })

  it('T11B: sunucunun şüpheli saydığı aday tek tıkla sunulmaz — yalnız "kontrol edin: X olabilir (neden)"', async () => {
    await eslemeyeGit()
    const kart = screen.getByTestId('kacan-sutunlar')
    const doviz = within(kart).getAllByRole('listitem').find((li) => li.textContent?.startsWith('DOVIZ'))!
    expect(doviz).toHaveTextContent('kontrol edin: Para Birimi olabilir (sütundaki değerler bu alanın türüne uymuyor · örnekler para birimi değil)')
    expect(doviz).not.toHaveTextContent('şu alan olabilir')
    expect(within(doviz).queryByRole('button')).not.toBeInTheDocument()
    expect(within(kart).queryByRole('button', { name: 'Para Birimi alanına eşle' })).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'DOVIZ alanı' })).toHaveAttribute('data-value', '')
  })

  it('T11B: eslemeAta — bir alan tek sütuna; aynı alanı taşıyan öteki sütun serbest alana döner', () => {
    expect(eslemeAta({ 0: 'order_no', 1: 'currency', 2: 'unit' }, 3, 'currency')).toEqual({ 0: 'order_no', 2: 'unit', 3: 'currency' })
    expect(eslemeAta({ 0: 'order_no', 1: 'currency' }, 1, '')).toEqual({ 0: 'order_no' })
    expect(eslemeAta({ 0: 'order_no', 1: 'currency' }, 0, 'currency')).toEqual({ 0: 'currency' })
    const sonuc = eslemeAta({ 0: 'a', 1: 'b', 2: 'c' }, 2, 'a')
    expect(Object.values(sonuc).filter((v) => v === 'a')).toHaveLength(1)
  })

  it('boş şablon indir: seçili veri türünün şablon ucuna bağlanır', async () => {
    mockServer(handler())
    renderApp('/iceri-aktar')
    const link = await screen.findByRole('button', { name: /Boş şablon indir/ })
    expect(link).toHaveAttribute('data-url', '/api/import/template/orders')
    expect(link).not.toHaveAttribute('href') // Tur 18E2: indirme ortak yardımcıdan (fetch → blob), bağlantı değil
  })
})
