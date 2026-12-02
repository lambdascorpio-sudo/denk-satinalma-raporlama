/**
 * Tur 63-I (Mesaj 41 G + H) — kalıcı hariç tutma kuralı arayüzü: Ayarlar › Hesap kuralları › Hariç tutma listesi
 * (etkin + geri alındı soluk tarihçe), boş durum + Ekle, yalnız yönetici (kayıt defteri), Geri al onayının erişimi
 * (/etki → "N rapor ve M analiz yeniden hesaplanır"), Fiyat analizi kapsam satırı + "N kalemden", hedefi bulunamayan
 * kural uyarısı, ürün çekmecesi notu. Sahte sunucu; tüm ad/sayılar UYDURMA.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { ayarAra, grubunBolumleri } from '../pages/ayarlar/kayit'
import { KuralKapsamSatiri, UrunKuralNotu } from '../pages/ayarlar/haric/KuralKapsami'
import { haricListesiOku, kaliciKuralOku, urunKuralNotuOku } from '../pages/ayarlar/haric/haricVeri'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })

const OZET = (o: Record<string, unknown>) => ({
  duzey: 'urun', duzey_adi: 'ürün', neden: 'yillik_anlasma', neden_adi: 'Yıllık anlaşma', kod: null, firma_id: null,
  kapsam: 'Kalıcı kural', etki_alani: 'fiyat_tasarruf', ...o,
})

const LISTE = {
  kurallar: [
    { ...OZET({ id: 11, ne: 'Uydurma palet A', aciklama: 'Yıllık sabit fiyat anlaşması var, kıyas yanıltır.', kim: 'Uyd Yönetici', ne_zaman: '2026-10-02 09:14:00' }),
      durum: 'etkin', geri_alan: null, geri_alma: null, etki: { kalem: 64, siparis: 22, tutar: 2140000 }, hedef_durumu: 'eslesiyor' },
    { ...OZET({ id: 12, ne: 'Uydurma tank B', neden: 'depozitolu_iade', neden_adi: 'Depozitolu iade', aciklama: 'Depozito geri geliyor; brüt tutar yanıltıcı.', kim: 'Uyd Yönetici', ne_zaman: '2026-10-03 10:00:00' }),
      durum: 'etkin', geri_alan: null, geri_alma: null, etki: { kalem: 0, siparis: 0, tutar: null }, hedef_durumu: 'kayit_yok' },
    { ...OZET({ id: 9, ne: 'Uydurma kargo C', neden: 'ek_maliyet', neden_adi: 'Ek maliyet (nakliye/gümrük)', aciklama: 'Numune gönderimi; ürün fiyatı değil.', kim: 'Uyd Yönetici', ne_zaman: '2026-09-20 08:00:00' }),
      durum: 'geri_alindi', geri_alan: 'Uyd Müdür', geri_alma: '2026-10-05 16:30:00', etki: { kalem: 3, siparis: 3, tutar: 2400 }, hedef_durumu: 'eslesiyor' },
  ],
  etkin: 2,
  geri_alinan: 1,
  nedenler: { yillik_anlasma: 'Yıllık anlaşma', depozitolu_iade: 'Depozitolu iade', ek_maliyet: 'Ek maliyet (nakliye/gümrük)', diger: 'Diğer' },
}

const ETKI = { rapor: 8, analiz: 2, analizler: ['Fiyat analizi', 'Tasarruf fırsatı'], cozulemeyen_rapor: 0, etki: { kalem: 64, siparis: 22, tutar: 2140000 }, metin: '8 rapor ve 2 analiz yeniden hesaplanır' }

const KAPSAM = {
  kural_sayisi: 2, urun: 2, kalem: 0, cikarilan_kalem: 82, kalan_kalem: 330,
  metin: '2 ürün kural gereği hariç', kaynak_metni: '330 kalemden',
  kurallar: [
    OZET({ id: 11, ne: 'Uydurma palet A', kim: 'Uyd Yönetici', ne_zaman: '2026-10-02 09:14:00', cikarilan_kalem: 64, aciklama: 'x'.repeat(12) }),
    OZET({ id: 13, ne: 'Uydurma palet D', kim: 'Uyd Yönetici', ne_zaman: '2026-10-02 09:20:00', cikarilan_kalem: 18, aciklama: 'y'.repeat(12) }),
  ],
  kural: 'çıkarılan satırlar hesaba girmeden önce süzülür',
  uyari: null,
}

const ADMIN_ME: Me = { id: 1, username: 'admin', role: 'admin', must_change_password: false }
const IZLEYICI_ME: Me = { id: 2, username: 'izleyici', role: 'viewer', must_change_password: false }

function kapsamCiz(me: Me, kk: unknown) {
  return render(
    <MemoryRouter>
      <MeContext.Provider value={me}>
        <KuralKapsamSatiri kk={kaliciKuralOku({ kalici_kural: kk })} />
      </MeContext.Provider>
    </MemoryRouter>,
  )
}

describe('Tur 63-I · veri okuma', () => {
  it('liste: etkin önce, geri alınan tarihçe alanlarıyla; eksik sayı null (0 uydurulmaz)', () => {
    const d = haricListesiOku({ kurallar: [{ ...LISTE.kurallar[0], etki: {} }] })
    expect(d.kurallar[0]!.etki.kalem).toBeNull()
    const t = haricListesiOku(LISTE)
    expect(t.etkin).toBe(2)
    expect(t.kurallar[2]).toMatchObject({ durum: 'geri_alindi', geriAlan: 'Uyd Müdür' })
  })
  it('kural yoksa kapsam bloğu ve çekmece notu null', () => {
    expect(kaliciKuralOku({})).toBeNull()
    expect(urunKuralNotuOku({ kalici_kural: null })).toBeNull()
  })
})

describe('Tur 63-I · Ayarlar › Hariç tutma', () => {
  const sunucu = (liste: unknown, extra?: Handler) =>
    mockServer((url, init) => {
      if (url.pathname === '/api/ayarlar/haric-tutma' && init.method === 'GET') return ok(liste)
      if (url.pathname === '/api/ayarlar/haric-tutma/11/etki') return ok(ETKI)
      if (url.pathname === '/api/ayarlar/haric-tutma/11/geri-al' && init.method === 'POST') return ok({ kural_id: 11, durum: 'geri_alindi', ...ETKI })
      return extra?.(url, init) ?? happyHandler(url, init)
    })

  it('liste sütunları, etkin rozet, geri alınan soluk satır kim/ne zaman ile, Geri al yalnız etkinde', async () => {
    sunucu(LISTE)
    renderApp('/ayarlar/kurallar/haric')
    const tablo = await screen.findByRole('grid', { name: 'Hariç tutma kuralları' })
    for (const b of ['Ne', 'Düzey', 'Neden', 'Açıklama', 'Kim · tarih', 'Etki', 'Durum', 'Eylem']) expect(within(tablo).getAllByText(b).length).toBeGreaterThan(0)
    expect(screen.getByTestId('haric-ozet').textContent).toBe('2 etkin · 1 geri alındı')
    expect(screen.getByTestId('haric-geri-alindi').textContent).toBe('geri alındı')
    expect(screen.getByTestId('haric-geri-alindi').getAttribute('title')).toBe('geri alındı · Uyd Müdür · 05.10.2026')
    // soluk: geri alınan satırın hücreleri ikincil metin tonunda
    expect(within(tablo).getByText('Uydurma kargo C').closest('.dui-card__sub')).not.toBeNull()
    expect(within(tablo).getByText('Uydurma palet A').closest('.dui-card__sub')).toBeNull()
    expect(within(tablo).getByText('Uyd Yönetici · 02.10.2026')).toBeTruthy()
    expect(screen.getAllByTestId('haric-geri-al')).toHaveLength(2)
    expect(within(tablo).getByText('64 kalem · 2,1 Mn TL')).toBeTruthy()
    // hedefi bulunamayan etkin kural sessiz kalmaz
    expect(within(tablo).getByText('kaydı bulunamadı')).toBeTruthy()
  })

  it('Geri al onayı erişimi sayar (/etki) ve onaydan sonra POST geri-al', async () => {
    const { calls } = sunucu(LISTE)
    renderApp('/ayarlar/kurallar/haric')
    await screen.findByRole('grid', { name: 'Hariç tutma kuralları' })
    fireEvent.click(screen.getAllByTestId('haric-geri-al')[0]!)
    const dlg = await screen.findByTestId('haric-geri-al-onay')
    await waitFor(() => expect(within(dlg).getByTestId('haric-erisim').textContent).toBe('8 rapor ve 2 analiz yeniden hesaplanır'))
    expect(dlg.textContent).toContain('+64 kalem · +2,1 Mn TL')
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
    fireEvent.click(within(dlg).getByTestId('haric-geri-al-evet'))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/ayarlar/haric-tutma/11/geri-al')).toBe(true))
    expect(await screen.findByTestId('haric-bilgi')).toBeTruthy()
  })

  it('boş durum: başlık + düzeltme eylemi Ekle dialoğu açar (kapsam sabit Kalıcı kural)', async () => {
    sunucu({ kurallar: [], etkin: 0, geri_alinan: 0, bos: 'Hariç tutma kuralı yok' })
    renderApp('/ayarlar/kurallar/haric')
    const bos = await screen.findByTestId('haric-bos')
    expect(bos.textContent).toContain('Hariç tutma kuralı yok')
    fireEvent.click(within(bos).getByRole('button', { name: 'Ekle' }))
    const dlg = await screen.findByTestId('haric-ekle')
    expect(dlg.textContent).toContain('Kapsam: Kalıcı kural')
    expect(within(dlg).getByTestId('haric-ekle-onay')).toHaveProperty('disabled', true)
    // EK-H3: telefonda alt sayfa (RaporCikarma deseni: başlık + eylemler sabit, gövde kayar) — tek bölmeli, iki bölme değil
    expect(dlg.classList.contains('dui-dialog--alt')).toBe(true)
    expect(dlg.classList.contains('dui-dialog--iki')).toBe(false)
    expect(dlg.parentElement?.classList.contains('dui-dialog-backdrop--alt')).toBe(true)
  })

  it('EK-H2 firma: ürün kuralında birden çok firma görülüyorsa seçilir (boş = Tüm firmalar, açık yazılı); kalemde seçim yok', async () => {
    const { calls } = sunucu({ kurallar: [], etkin: 0, geri_alinan: 0, bos: 'Hariç tutma kuralı yok' }, (url, init) => {
      if (url.pathname === '/api/ara') return ok({ gruplar: [{ tur: 'urun', sonuclar: [{ kimlik: 41, baslik: 'Uydurma palet', alt: 'Kod UP' }] }] })
      if (url.pathname === '/api/orders/items') return ok({ data: [{ item_id: 9, order_no: 'SP-9', product_name: 'Uydurma kalem', supplier_name: 'Uyd T', amount_try: 10 }] })
      if (url.pathname === '/api/ayarlar/haric-tutma' && init.method === 'POST') return ok({ kural_id: [77] })
      return undefined
    })
    renderApp('/ayarlar/kurallar/haric')
    fireEvent.click(within(await screen.findByTestId('haric-bos')).getByRole('button', { name: 'Ekle' }))
    const dlg = await screen.findByTestId('haric-ekle')
    fireEvent.change(within(dlg).getByTestId('haric-ekle-ara'), { target: { value: 'uyd' } })
    const sec = within(dlg).getByTestId('haric-ekle-secim')
    await waitFor(() => expect(sec).not.toBeDisabled())
    const sec2 = async (ad: RegExp) => {
      fireEvent.click(sec)
      fireEvent.click(await screen.findByRole('option', { name: ad }))
    }
    await sec2(/^SP-9 · Uydurma kalem/)
    expect(within(dlg).queryByTestId('haric-ekle-firma')).toBeNull()
    expect(dlg.textContent).toContain('kalemin kendi firmasında')
    await sec2(/^Uydurma palet/)
    const firma = await within(dlg).findByTestId('haric-ekle-firma')
    expect(firma).toHaveValue('')
    expect(within(dlg).getByRole('option', { name: 'Tüm firmalar' })).toBeTruthy()
    expect(dlg.textContent).toContain('boş = tüm firmalar')
    fireEvent.change(firma, { target: { value: '5' } })
    fireEvent.click(within(dlg).getByRole('radio', { name: /Yıllık anlaşma/ }))
    fireEvent.change(within(dlg).getByTestId('haric-ekle-aciklama'), { target: { value: 'Uydurma: yıllık anlaşmalı palet.' } })
    fireEvent.click(within(dlg).getByTestId('haric-ekle-onay'))
    await waitFor(() => {
      const c = calls.find((x) => x.method === 'POST' && x.path === '/api/ayarlar/haric-tutma')
      expect(c?.body).toEqual({ duzey: 'urun', hedefler: [41], neden: 'yillik_anlasma', aciklama: 'Uydurma: yıllık anlaşmalı palet.', firma_id: 5 })
    })
  })

  it('yetki: yönetici olmayana menüde ve aramada görünmez; yöneticide görünür', () => {
    const devir = { yonetici: false, iceriAktar: true, tanimlar: true }
    expect(grubunBolumleri('kurallar', devir).map((b) => b.anahtar)).not.toContain('haric')
    expect(ayarAra('hariç', devir)).toHaveLength(0)
    expect(grubunBolumleri('kurallar').map((b) => b.anahtar)).toContain('haric')
    expect(ayarAra('kalıcı kural')[0]?.bolum.anahtar).toBe('haric')
  })
})

describe('Tur 63-I · kural etkili olduğu yerde', () => {
  it('kapsam satırı: "Kural gereği hariç: 2 ürün" + kaynak "330 kalemden" + açılır liste; yöneticiye Ayarlar bağlantısı', async () => {
    kapsamCiz(ADMIN_ME, KAPSAM)
    const s = screen.getByTestId('kural-kapsam')
    expect(s.textContent).toContain('Kural gereği hariç: 2 ürün')
    expect(screen.getByTestId('kural-kapsam-kaynak').textContent).toBe('fiyat ve tasarruf hesaplarında · 330 kalemden')
    fireEvent.click(screen.getByRole('button', { name: 'Kural gereği hariç tutulanlar' }))
    const l = await screen.findByTestId('kural-kapsam-liste')
    expect(l.textContent).toContain('Uydurma palet D')
    expect(l.textContent).toContain('02.10.2026')
    expect(screen.getByTestId('kural-kapsam-ayar').getAttribute('href')).toBe('/ayarlar/kurallar/haric')
  })

  it('izleyici: satır ve liste görünür, Ayarlar bağlantısı yok', () => {
    kapsamCiz(IZLEYICI_ME, KAPSAM)
    expect(screen.getByTestId('kural-kapsam')).toBeTruthy()
    expect(screen.queryByTestId('kural-kapsam-ayar')).toBeNull()
  })

  it('hedefi bulunamayan kural: etkisi olmasa da uyarı çizilir; kural hiç yoksa satır yok', () => {
    const { unmount } = kapsamCiz(ADMIN_ME, { ...KAPSAM, metin: null, kurallar: [], uyari: { adet: 1, metin: '1 kural kaydı bulunamadı', kurallar: [] } })
    expect(screen.getByTestId('kural-kapsam').textContent).toContain('1 kural kaydı bulunamadı')
    unmount()
    kapsamCiz(ADMIN_ME, undefined)
    expect(screen.queryByTestId('kural-kapsam')).toBeNull()
  })

  it('Fiyat analizi ekranı basis.kalici_kural ile kapsam satırını çizer', async () => {
    mockServer((url, init) => (url.pathname === '/api/analiz/fiyat' ? ok({ basis: { donem: { aylar: 9 }, kalici_kural: KAPSAM } }) : happyHandler(url, init)))
    renderApp('/analizler/fiyat')
    const s = await screen.findByTestId('fiyat-kural-kapsam')
    expect(s.textContent).toContain('2 ürün')
    expect(s.textContent).toContain('330 kalemden')
  })

  it('ürün çekmecesi notu: başlık + kim · tarih · neden + açıklama', () => {
    const not = urunKuralNotuOku({
      kalici_kural: { urun: [OZET({ id: 11, ne: 'Uydurma palet A', kim: 'Uyd Yönetici', ne_zaman: '2026-10-02 09:14:00', aciklama: 'Yıllık sabit fiyat anlaşması var.' })], kalem: [], metin: 'Fiyat ve tasarruf hesaplarından kural gereği hariç' },
    })
    render(
      <MemoryRouter>
        <UrunKuralNotu not={not} />
      </MemoryRouter>,
    )
    const n = screen.getByTestId('urun-kural-notu')
    expect(n.textContent).toContain('Fiyat ve tasarruf hesaplarından kural gereği hariç')
    expect(n.textContent).toContain('Uyd Yönetici · 02.10.2026 · Yıllık anlaşma')
    expect(n.textContent).toContain('Yıllık sabit fiyat anlaşması var.')
  })
})
