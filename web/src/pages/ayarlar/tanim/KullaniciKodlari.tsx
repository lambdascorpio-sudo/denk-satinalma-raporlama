/**
 * Tanımlar › Kod sözlüğü › "Kullanıcı kodu" alanı (Tur 53 P4 · Mesaj 38 kararı 5: koda ad vermenin TEK yeri).
 * Eskiden Kişi eşleme › Kullanıcı kodları sekmesiydi (Tur 31-B); içerik ve uç aynı:
 * GET /api/ekip/kisi-esleme (`kodlar`: kod → görünen ad) · POST /api/ekip/kisi-esleme/kod (TÜM liste yazılır).
 * Kod veridir: boş ad uydurulmaz ("ad yok · kod gösterilir"); sayı yalnız sunucu yanıtından.
 */
import { useState } from 'react'
import { useApiGet } from '../../../api/query'
import { errorText } from '../../../components/ErrorBox'
import { Button, Card, DataTable, EmptyState, TextInput, fmtInt } from '../../../ui'
import { QueryBlock, ResultNote } from '../../yonetim/durum'
import { useSend } from '../../yonetim/istek'

const ESLEME = '/api/ekip/kisi-esleme' as const
export const KULLANICI_KODU_UCU = '/api/ekip/kisi-esleme/kod' as const

/** Sözlük alan seçicisindeki ad: "Kullanıcı kodu · 3 kod"; uç yanıt vermediyse sayı yazılmaz. */
export function useKullaniciKoduEtiketi(): string {
  const q = useApiGet(ESLEME)
  const n = q.data ? Object.keys(q.data.kodlar).length : null
  return n === null ? 'Kullanıcı kodu' : `Kullanıcı kodu · ${fmtInt(n)} kod`
}

export function KullaniciKodlari() {
  const q = useApiGet(ESLEME)
  return (
    <QueryBlock query={q} what="Kullanıcı kodları">
      {(d) => <KodTablosu kodlar={d.kodlar} />}
    </QueryBlock>
  )
}

function KodTablosu({ kodlar }: { kodlar: Record<string, string> }) {
  const send = useSend()
  const [satirlar, setSatirlar] = useState<{ kod: string; ad: string }[]>(() => Object.entries(kodlar).map(([kod, ad]) => ({ kod, ad })))
  const [durum, setDurum] = useState<{ ok: boolean; text: string } | null>(null)
  const [mesgul, setMesgul] = useState(false)
  const guncelle = (i: number, alan: 'kod' | 'ad', v: string) => setSatirlar((s) => s.map((r, j) => (j === i ? { ...r, [alan]: v } : r)))
  const kaydet = async () => {
    setDurum(null)
    setMesgul(true)
    const yeni: Record<string, string> = {}
    for (const r of satirlar) if (r.kod.trim()) yeni[r.kod.trim()] = r.ad.trim()
    try {
      const out = (await send('POST', KULLANICI_KODU_UCU, { body: { kodlar: yeni } }, [ESLEME])) as { kodlar?: Record<string, string> } | undefined
      const n = out?.kodlar ? Object.keys(out.kodlar).length : null
      setDurum({
        ok: true,
        text: n === null ? 'Kodlar kaydedildi' : `${fmtInt(n)} kod kaydedildi`,
      })
    } catch (err) {
      setDurum({ ok: false, text: errorText(err) })
    } finally {
      setMesgul(false)
    }
  }
  return (
    <Card title="Kullanıcı kodu" sub="ERP kullanıcı kodu → kişinin görünen adı · Kişi eşleme ve Ekip bu adı kullanır" gap="tight">
      <div className="dui-stack">
        {durum && <ResultNote ok={durum.ok}>{durum.text}</ResultNote>}
        <DataTable
          label="Kullanıcı kodları"
          rows={satirlar.map((r, i) => ({ ...r, i }))}
          rowKey={(r) => String(r.i)}
          columns={[
            {
              key: 'kod',
              header: 'Kod',
              priority: 1,
              cell: (r) => <TextInput className="dui-num" aria-label={`Kod ${r.i + 1}`} value={r.kod} maxLength={60} onChange={(e) => guncelle(r.i, 'kod', e.target.value)} />,
            },
            {
              key: 'ad',
              header: 'Görünen ad',
              priority: 1,
              cell: (r) => (
                <TextInput aria-label={`Görünen ad ${r.i + 1}`} value={r.ad} placeholder="ad yok · kod gösterilir" maxLength={200} onChange={(e) => guncelle(r.i, 'ad', e.target.value)} />
              ),
            },
          ]}
          empty={
            <EmptyState kind="veri-yok" title="Kullanıcı kodu tanımlı değil">
              Kayıtlarda kişi yerine kod geçiyorsa “Kod ekle” ile koda görünen ad verin.
            </EmptyState>
          }
        />
        <span className="dui-toolbar">
          <Button icon="plus" onClick={() => setSatirlar((s) => [...s, { kod: '', ad: '' }])}>
            Kod ekle
          </Button>
          <Button variant="primary" disabled={mesgul} onClick={() => void kaydet()}>
            {mesgul ? 'Kaydediliyor…' : 'Kodları kaydet'}
          </Button>
        </span>
      </div>
    </Card>
  )
}
