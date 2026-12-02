import { describe, expect, it } from 'vitest'
import { render } from '@testing-library/react'
import { MeContext } from '../auth/MeContext'
import { parseMe } from '../auth/session'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import type { DisaAktar } from '../components/indirme'
import { ActionBar } from '../ui'
import { ADMIN, COMPANIES, menudenAl } from './harness'

/**
 * Tur 52a taze-göz denetimi bulguları:
 * - liste sayfalarının Excel'i (useExcelEylemi → ActionBar) profilde kapalıysa kilitli + neden (önceden testsizdi);
 * - adres yokken kilidin nedeni GERÇEK neden olur ("İndirilecek satır yok" her şeyi örtmez), aşan seçimde Tümü açık kalır.
 * Fixture UYDURMA.
 */
const me = (ozel: string[]) =>
  parseMe({
    ...ADMIN,
    role: 'viewer',
    firmalar: COMPANIES,
    tum_firmalar: true,
    profil: { id: 4, ad: 'Deneme', tur: 'normal', yonetici: false },
    ekranlar: ['siparisler'],
    ozel_anahtarlar: ozel,
    kapsam: { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] },
    kapsam_kisitli: false,
    kapsam_surumu: 'd1',
    yonetici_adlari: [],
    onizleme: null,
  })

function Cubuk({ da, listeUrl }: { da: DisaAktar; listeUrl?: string | null }) {
  const excel = useExcelEylemi(da, { listeUrl, testId: 'x-excel' })
  return <ActionBar eylemler={{ excel }} label="Deneme eylemleri" />
}
const da = (o: Partial<DisaAktar>): DisaAktar => ({ etiket: 'Excel', secimli: false, hedef: '/api/export/x.xlsx', calistir: () => {}, ...o })
const ciz = (ozel: string[], d: DisaAktar, listeUrl?: string | null) =>
  render(
    <MeContext.Provider value={me(ozel)}>
      <Cubuk da={d} listeUrl={listeUrl} />
    </MeContext.Provider>,
  )

describe('Tur 52a denetim · liste Excel kilidi', () => {
  it('profilde Excel kapalı → ActionBar Excel kilitli + rol nedeni (gizlenmez)', () => {
    ciz([], da({}))
    const b = menudenAl('x-excel')
    expect(b).toHaveAttribute('data-kilitli', 'true')
    expect(b.getAttribute('title')).toMatch(/Rolünüzde Excel’e aktarma kapalı/)
  })
  it('profilde açık → kilitsiz', () => {
    ciz(['export.excel'], da({}))
    expect(menudenAl('x-excel')).not.toHaveAttribute('data-kilitli')
  })
  it('seçim 1000’i aşar ama süzgeçli liste var → kilitsiz (Tümü seçilebilir)', () => {
    ciz(['export.excel'], da({ secimli: true, hedef: null }), '/api/export/x.xlsx?a=1')
    expect(menudenAl('x-excel')).not.toHaveAttribute('data-kilitli')
  })
  it('seçim aşar, liste adresi yok → neden seçim sınırı', () => {
    ciz(['export.excel'], da({ secimli: true, hedef: null }), null)
    expect(menudenAl('x-excel').getAttribute('title')).toMatch(/en çok 1\.000 seçili kayıt/)
  })
  it('tablo filtresi 5.000 satırı aşar → neden satır sınırı, "İndirilecek satır yok" değil', () => {
    const cok = '/api/export/x.xlsx?' + Array.from({ length: 5001 }, (_, i) => `satir=${i}`).join('&')
    ciz(['export.excel'], da({ hedef: null }), cok)
    const t = menudenAl('x-excel').getAttribute('title') ?? ''
    expect(t).toMatch(/en çok 5\.000 satır/)
    expect(t).not.toMatch(/İndirilecek satır yok/)
  })
})
