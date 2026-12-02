/**
 * Ayarlar › Tanımlar › Kişi eşleme (Tur 31-B · m21-kisi-eslesme; Tur 53 P4 · Mesaj 38 kararı 5).
 * Yalnız KİŞİLER: kayıtlardaki kişi adları, rolleri (kayıttan gelir, elle atanmaz) ve bağlı kullanıcı kodları.
 * Tek yer kuralı (Mesaj 38): ad birleştirme → Veri bakımı › Veri düzeltme › Benzer adlar (Tür: Kişi);
 * koda ad verme → Tanımlar › Kod sözlüğü › Kullanıcı kodu. Bu dosya ikisini de YAPMAZ, yalnız oraya bağlar
 * (detektör: test/m38-tanim.test.tsx). Ekip eşikleri Hesap kuralları › Ekip'e taşındı (geçici köprü aşağıda).
 * Sunucu: GET /api/ekip/kisi-esleme (docs/EKIP-API.md).
 */
import { Link } from 'react-router'
import { useApiGet } from '../../api/query'
import { Bilgi, EmptyState, NoData, fmtInt } from '../../ui'
import { QueryBlock } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { ROL_ADI } from '../ekip/ekipVeri'
import { ayarYolu } from './yonlendirme'
import type { GetResponse } from '../../api/client'


type Ekran = GetResponse<'/api/ekip/kisi-esleme'>
const ESLEME = '/api/ekip/kisi-esleme' as const

export function KisiEslemeBolumu() {
  const q = useApiGet(ESLEME)
  return (
    <div className="dui-stack">
      <QueryBlock query={q} what="Kişi eşleme">
        {(d) => <Kisiler d={d} />}
      </QueryBlock>
      <p className="dui-ayar-tanim-yonlendir" data-testid="kisi-tek-yer">
        Aynı kişinin farklı yazımlarını birleştirmek:{' '}
        <Link className="dui-link" to={`${ayarYolu('veri', 'duzeltme')}?sekme=benzer`}>
          Veri düzeltme › Benzer adlar
        </Link>
        {' · '}Kullanıcı koduna ad vermek:{' '}
        <Link className="dui-link" to={ayarYolu('tanim', 'sozluk')}>
          Kod sözlüğü › Kullanıcı kodu
        </Link>
      </p>
    </div>
  )
}

function Kisiler({ d }: { d: Ekran }) {
  if (d.kisiler.length === 0) return <EmptyState kind="veri-yok" title="Kişi yok" />
  const kodlari = (ad: string) =>
    Object.entries(d.kodlar)
      .filter(([, a]) => a === ad)
      .map(([k]) => k)
  return (
    <>
      <span className="dui-ayar-tanim-sayac dui-num">
        {`${fmtInt(d.kisiler.length)} kişi`}
        <Bilgi label="Kişiler: tanım" title="Kişiler">
          Rol kayıttan gelir, elle atanmaz. Rol bağlantısı kişinin o roldeki Ekip görünümünü açar.
        </Bilgi>
      </span>
      <FiltreliDataTable
        tablo="kisi_esleme"
        label="Kişiler ve roller"
        rows={d.kisiler}
        rowKey={(k) => k.kisi_id}
        fit
        sayfaBoyu={20}
        columns={[
          {
            key: 'ad',
            header: 'Görünen ad',
            text: (k) => k.ad,
            cell: (k) => k.ad,
          },
          {
            key: 'roller',
            header: 'Roller',
            text: (k) =>
              Object.keys(k.roller)
                .map((r) => ROL_ADI[r] ?? r)
                .join(', '),
            cell: (k) => (
              <span className="dui-ekip-ciplar">
                {Object.entries(k.roller).map(([r, n]) => (
                  <Link key={r} className="dui-link" to={`/ekip?rol=${encodeURIComponent(r)}&kisi=${encodeURIComponent(k.kisi_id)}`}>
                    {`${ROL_ADI[r] ?? r} · ${fmtInt(n)}`}
                  </Link>
                ))}
              </span>
            ),
          },
          {
            key: 'kod',
            header: 'Kod',
            text: (k) => kodlari(k.ad).join(', '),
            mono: true,
            cell: (k) => kodlari(k.ad).join(', ') || <NoData>—</NoData>,
          },
          {
            key: 'kayit',
            header: 'Kayıt',
            sortValue: (k) => k.kayit,
            tur: 'sayi',
            cell: (k) => fmtInt(k.kayit),
          },
        ]}
      />
    </>
  )
}
