import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { BulguKuralKapsami, KuralIsareti, KuralKapsamSatiri } from '../pages/ayarlar/haric/KuralKapsami'
import { bulguKuraliOku, kaliciKuralOku } from '../pages/ayarlar/haric/haricVeri'
import { etkisizOku, haricOku } from '../pages/raporlar/haric'
import { EtkisizBolumu, HaricNotu, useKuralBildirimi, type CikarSonucu } from '../pages/raporlar/RaporCikarma'
import { parseBulgular } from '../pages/BulgularPage'
import { parseGroup, parseSummary } from '../pages/TekliflerPage'
import { mockServer } from './harness'

/**
 * Tur 63-H EK-H4 — arka ucun yeni alanlarının arayüzü: etkisiz saklı çıkarma bölümü (rozete girmez, Geri al, gizli notta
 * yalnız sayı) · Teklifler "Kural" işareti + liste farkı · Bulgular kural kapsam satırı · kalıcı kural başarı bildirimi.
 * Sayılar uydurma.
 */
const ADMIN_ME: Me = { id: 1, username: 'admin', role: 'admin', must_change_password: false }
const ETKISIZ = 'Rapor süzgecinde olmadığı için etkisi yok'
const sat = (id: string, ne: string, etkisiz = false) => ({
  id, kaynak: 'rapor', ne, duzey: 'urun', duzey_adi: 'ürün', hedef: Number(id.replace(/\D/g, '')), neden: 'diger', neden_adi: 'Diğer',
  aciklama: 'Uydurma açıklama metni burada.', kim: 'Uydurma Kişi', ne_zaman: '2026-10-15 09:05:00', kapsam: 'Yalnız bu rapor',
  geri_alinabilir: true, etki: { kalem: etkisiz ? 0 : 4, siparis: etkisiz ? 0 : 1, tutar: etkisiz ? 0 : 1000, agirlik_kg: null },
  ...(etkisiz ? { etkisiz: true, etkisiz_metni: ETKISIZ } : {}),
})
const BLOK = {
  adet: 1, rozet: '1 satır çıkarıldı', rapor_adet: 1, kural_adet: 0, not_gizli: false, kayit: { kalem: 9, siparis: 3 },
  dayanak: { metin: '9 / 13 kalem · 3 / 4 sipariş', kalem: { once: 13, sonra: 9 }, siparis: { once: 4, sonra: 3 } },
  once: null, sonra: null, satirlar: [sat('h1', 'E-PAL palet')],
  etkisiz: [sat('h2', 'Strec film', true), sat('h3', 'Granul', true)], etkisiz_adet: 2,
}
const sar = (el: React.ReactNode) => render(<MemoryRouter><MeContext.Provider value={ADMIN_ME}>{el}</MeContext.Provider></MemoryRouter>)

describe('EK-H4 · etkisiz saklı çıkarma', () => {
  it('ayrı bölüm "Etkisi yok (N)" + satır metni; rozet yalnız etkili çıkarmayı sayar; Geri al çağrılır', () => {
    const geri = vi.fn()
    const b = haricOku(BLOK)!
    const e = etkisizOku(BLOK)!
    expect(e.adet).toBe(2)
    sar(<HaricNotu blok={b} yetki={null} acik={false} setAcik={() => {}} onGeriAl={geri} onNot={() => {}} islem={false} sonuc={null} saat={null} etkisiz={e} />)
    expect(screen.getByTestId('cikarma-isareti-dayanak').textContent).toBe('1 satır çıkarıldı')   // 3 DEĞİL
    const bolum = screen.getByTestId('haric-etkisiz')
    expect(within(bolum).getByTestId('haric-etkisiz-sayi').textContent).toBe('Etkisi yok (2)')
    expect(within(bolum).getAllByTestId('etkisiz-metni').map((x) => x.textContent)).toEqual([ETKISIZ, ETKISIZ])
    fireEvent.click(within(bolum).getByTestId('not-geri-al-h3'))
    expect(geri).toHaveBeenCalledWith(expect.objectContaining({ id: 'h3', ne: 'Granul' }))
  })

  it('gizli not (liste gelmedi): yalnız sayı, liste ve Geri al yok', () => {
    const e = etkisizOku({ adet: 1, etkisiz_adet: 2 })!
    expect(e.satirlar).toBeNull()
    sar(<EtkisizBolumu etkisiz={e} onGeriAl={() => {}} kilit={null} />)
    expect(screen.getByTestId('haric-etkisiz-sayi').textContent).toBe('Etkisi yok (2)')
    expect(screen.queryByTestId('haric-etkisiz-liste')).toBeNull()
    expect(screen.queryByText('Geri al')).toBeNull()
  })

  it('yalnız etkisiz varsa: işaret bloğu yok (haricOku null), bölüm verisi var; etkisiz yoksa null', () => {
    const yalniz = { ...BLOK, adet: 0, rozet: null, satirlar: [] }
    expect(haricOku(yalniz)).toBeNull()
    expect(etkisizOku(yalniz)?.adet).toBe(2)
    expect(etkisizOku({ ...BLOK, etkisiz: [], etkisiz_adet: 0 })).toBeNull()
  })
})

const KK = {
  kural_sayisi: 1, urun: 1, kalem: 0, cikarilan_kalem: 4, kalan_kalem: 10, metin: '1 ürün kural gereği hariç',
  kaynak_metni: '7 teklif grubundan', liste_farki: "KPI şeridi kural gereği hariç 1 teklif grubunu saymaz; liste ve Excel bu grupları gösterir, 'Kural' işaretiyle",
  kurallar: [{ id: 7, ne: 'E-PAL palet', duzey: 'urun', duzey_adi: 'ürün', neden: 'yillik_anlasma', neden_adi: 'Yıllık anlaşma', kim: 'Elif', ne_zaman: '2026-10-02 10:00:00', cikarilan_kalem: 4 }],
}

describe('EK-H4 · Teklifler kural işareti', () => {
  it('liste satırı kural_haric → "Kural" + (i) kural bilgisi; kural yoksa alan false', () => {
    const g = parseGroup({ key: 'k1', overpaid_status: 'computed', overpaid: 5, kural_haric: true, kural_id: 7 })!
    expect(g.kuralHaric).toBe(true)
    expect(g.kuralId).toBe(7)
    expect(parseGroup({ key: 'k2' })!.kuralHaric).toBe(false)
    sar(<KuralIsareti kuralId={7} kk={kaliciKuralOku({ kalici_kural: KK })} />)
    expect(screen.getByTestId('kural-isareti').textContent).toContain('Kural')
    fireEvent.click(screen.getByRole('button', { name: /Kural bilgisi/ }))
    expect(screen.getByText(/E-PAL palet · Yıllık anlaşma · Elif/)).toBeTruthy()
  })

  it('KPI kapsam satırında liste farkı metni (summary basis.kalici_kural.liste_farki)', () => {
    const s = parseSummary({ basis: { kalici_kural: KK } })!
    expect(s.kaliciKural?.listeFarki).toBe(KK.liste_farki)
    sar(<KuralKapsamSatiri kk={s.kaliciKural} testId="teklif-kural-kapsam" />)
    expect(screen.getByTestId('kural-liste-farki').textContent).toBe(KK.liste_farki)
    expect(parseSummary({ basis: {} })!.kaliciKural).toBeNull()
  })
})

describe('EK-H4 · Bulgular kural kapsamı', () => {
  const BK = { gizlenen: 1, metin: '1 bulgu kural gereği gösterilmiyor', kurallar: { 'son-alim-pahali': 4 }, kural: 'kalıcı hariç tutma kuralı…' }
  it('"N bulgu kural gereği gösterilmiyor (i)" + bulgu başına hariç kalem; alan yoksa çizilmez', () => {
    const v = parseBulgular({ items: [], basis: { kalici_kural: BK } })!
    expect(v.kaliciKural).toEqual({ gizlenen: 1, metin: BK.metin, kurallar: [{ kural: 'son-alim-pahali', kalem: 4 }], kural: BK.kural })
    const { container } = sar(<BulguKuralKapsami kk={v.kaliciKural} basliklar={{ 'son-alim-pahali': 'Son alıma göre pahalı' }} />)
    expect(container.textContent).toContain('Kural gereği: 1 bulgu · gösterilmiyor')
    fireEvent.click(screen.getByRole('button', { name: /Kural gereği gösterilmeyen bulgular/ }))
    expect(screen.getByTestId('bulgu-kural-liste').textContent).toContain('Son alıma göre pahalı · 4 kalem hesaba girmedi')
    expect(parseBulgular({ items: [], basis: {} })!.kaliciKural).toBeNull()
    expect(bulguKuraliOku({})).toBeNull()
  })
})

function BildirimDeneme({ r, yenile, hata }: { r: CikarSonucu; yenile: () => void; hata: (m: string) => void }) {
  const kb = useKuralBildirimi(yenile, hata)
  return (
    <>
      <button type="button" onClick={() => kb.kuruldu(r, 'E-PAL palet')}>kur</button>
      {kb.eleman}
    </>
  )
}

describe('EK-H4 · kalıcı kural başarı bildirimi', () => {
  it('kuruldu → "Kuralı geri al" (Ayarlar ucu, aynı kimlik) → geri alındı bildirimi → yeniden kur', async () => {
    const { calls } = mockServer((u) =>
      u.pathname === '/api/ayarlar/haric-tutma/7/geri-al' ? { status: 200, body: { kural_id: 7 } }
        : u.pathname === '/api/ayarlar/haric-tutma' ? { status: 200, body: { kural_id: [8] } } : undefined)
    const yenile = vi.fn()
    const r: CikarSonucu = { raporId: null, kopya: false, kuralIds: [7], govde: { duzey: 'urun', hedefler: [1], neden: 'diger', aciklama: 'Uydurma açıklama metni', kapsam: 'kural' } }
    render(<BildirimDeneme r={r} yenile={yenile} hata={() => {}} />)
    fireEvent.click(screen.getByText('kur'))
    expect(screen.getByTestId('kural-bildirim-kuruldu').textContent).toContain('E-PAL palet · kalıcı kural kuruldu')
    await act(async () => fireEvent.click(screen.getByRole('button', { name: /Kuralı geri al/ })))
    await waitFor(() => expect(screen.getByTestId('kural-bildirim-geri').textContent).toContain('kural geri alındı'))
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(['POST /api/ayarlar/haric-tutma/7/geri-al'])
    expect(yenile).toHaveBeenCalledTimes(1)
    await act(async () => fireEvent.click(screen.getByRole('button', { name: /Kuralı yeniden kur/ })))
    await waitFor(() => expect(screen.getByTestId('kural-bildirim-kuruldu')).toBeTruthy())
    expect(calls[1]).toMatchObject({ method: 'POST', path: '/api/ayarlar/haric-tutma', body: { duzey: 'urun', hedefler: [1], neden: 'diger' } })
  })

  it('kapsam rapor (kural değil) bildirim çizmez; hata sessiz kalmaz', async () => {
    mockServer(() => ({ status: 500, body: { detail: 'Sunucu hatası' } }))
    const hata = vi.fn()
    const r: CikarSonucu = { raporId: 3, kopya: false, kuralIds: [], govde: { duzey: 'urun', hedefler: [1], neden: 'diger', aciklama: 'x', kapsam: 'rapor' } }
    const { unmount } = render(<BildirimDeneme r={r} yenile={() => {}} hata={hata} />)
    fireEvent.click(screen.getByText('kur'))
    expect(screen.queryByTestId('kural-bildirim-kuruldu')).toBeNull()
    unmount()
    render(<BildirimDeneme r={{ ...r, kuralIds: [9], govde: { ...r.govde, kapsam: 'kural' } }} yenile={() => {}} hata={hata} />)
    fireEvent.click(screen.getByText('kur'))
    await act(async () => fireEvent.click(screen.getByRole('button', { name: /Kuralı geri al/ })))
    await waitFor(() => expect(hata).toHaveBeenCalled())
    expect(screen.queryByTestId('kural-bildirim-geri')).toBeNull()
  })
})
