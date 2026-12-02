/**
 * Ayarlar · Öğrenilen başlıklar (Mesaj 13 m13-ayarlar-1440 A). Görünmez öğrenme yok: onaylanan ve reddedilen her
 * başlık → alan kaydı listelenir, kim/ne zaman yazar, silinebilir (silinen başlık sonraki yüklemede yeniden sorulur).
 * Kaynak: GET /api/import/ogrenilen · DELETE /api/import/ogrenilen/{kayit_id} (yönetim denetimine yazılır).
 */
import { useMemo, useState } from 'react'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { Button, Checkbox, EmptyState, Input, Num, Segmented, StatusBadge, fmtInt, katla } from '../../ui'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { arr, fmtTs, num, obj, str, useSend } from '../yonetim/istek'
import { alanEtiketi, turEtiketi } from '../iceriAktar/etiketler'
import { parseDataTypes } from '../iceriAktar/veri'

export interface OgrenilenKayit {
  id: number
  baslik: string
  alan: string
  veriTuru: string
  olumlu: boolean
  kim: string | null
  neZaman: string | null
}

export function parseOgrenilen(raw: unknown): OgrenilenKayit[] {
  return arr(obj(raw)?.kayitlar).flatMap((x) => {
    const o = obj(x)
    const id = num(o?.id)
    if (!o || id === null) return []
    return [{ id, baslik: str(o.baslik) ?? str(o.baslik_anahtari) ?? '', alan: str(o.alan) ?? '', veriTuru: str(o.veri_turu) ?? '', olumlu: num(o.olumlu) === 1, kim: str(o.kim), neZaman: str(o.ne_zaman) }]
  })
}

type Durum = 'hepsi' | 'olumlu' | 'olumsuz'

export function OgrenilenBasliklarBolumu() {
  const q = useApiGet('/api/import/ogrenilen')
  const typesQ = useApiGet('/api/import/data-types')
  const types = useMemo(() => parseDataTypes(typesQ.data), [typesQ.data])
  const send = useSend()
  const liste = useMemo(() => parseOgrenilen(q.data), [q.data])
  const [ara, setAra] = useState('')
  const [durum, setDurum] = useState<Durum>('hepsi')
  const [secili, setSecili] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)

  const alanAdi = (k: OgrenilenKayit) => alanEtiketi(k.alan, types.filter((t) => t.key === k.veriTuru)) || k.alan
  const s = katla(ara.trim())
  const gorunen = liste.filter(
    (k) => (durum === 'hepsi' || (durum === 'olumlu') === k.olumlu) && (!s || katla(k.baslik).includes(s) || katla(alanAdi(k)).includes(s)),
  )
  const olumlu = liste.filter((k) => k.olumlu).length
  // tablo filtresi açıksa görünen kayıtlar (Yedekler deseni): gizli satır seçili kalsa da silinmez, sayılmaz
  const [suzulen, setSuzulen] = useState<Set<number> | null>(null)
  const gorunenId = new Set(gorunen.map((k) => k.id))
  const silinecek = liste.filter((k) => secili.has(k.id) && gorunenId.has(k.id) && (suzulen === null || suzulen.has(k.id))).map((k) => k.id)

  async function sil(ids: number[]) {
    setBusy(true)
    setNote(null)
    let n = 0
    try {
      for (const id of ids) {
        await send('DELETE', '/api/import/ogrenilen/{kayit_id}', { path: { kayit_id: id } }, ['/api/import/ogrenilen'])
        n++
      }
      setNote({ ok: true, text: `${fmtInt(n)} kayıt silindi; bu başlıklar sonraki yüklemede yeniden sorulur.` })
      setSecili(new Set())
    } catch (e) {
      setNote({ ok: false, text: `${fmtInt(n)} kayıt silindi, sonra hata: ${errorText(e)}` })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="dui-stack">
      <div className="dui-ayar-veri-ust">
        <span className="dui-card__sub">
          Onayladığınız ve reddettiğiniz başlıklar bu kurulumda hatırlanır. Silinen başlık bir sonraki yüklemede yeniden sorulur. Kayıtlı eşlemeler (profiller) ayrıdır.
        </span>
        <Button icon="x" disabled={busy || silinecek.length === 0} onClick={() => void sil(silinecek)}>
          {silinecek.length ? `Seçilenleri sil (${fmtInt(silinecek.length)})` : 'Seçilenleri sil'}
        </Button>
      </div>
      <div className="dui-toolbar">
        <Input icon="search" label="Başlık ya da alan ara" placeholder="Başlık ya da alan ara" value={ara} onChange={(e) => setAra(e.target.value)} />
        <Segmented<Durum>
          label="Durum"
          value={durum}
          onChange={setDurum}
          options={[
            { value: 'hepsi', label: `Tümü ${fmtInt(liste.length)}` },
            { value: 'olumlu', label: `Öğrenildi ${fmtInt(olumlu)}` },
            { value: 'olumsuz', label: `Reddedildi ${fmtInt(liste.length - olumlu)}` },
          ]}
        />
      </div>
      {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
      <QueryBlock query={q} what="Öğrenilen başlıklar">
        {() =>
          liste.length === 0 ? (
            <EmptyState kind="veri-yok" title="Henüz öğrenilen başlık yok">
              İçe aktarmada onaylanan eşlemeler ve reddedilen öneriler gerçek uygulamadan sonra burada listelenir.
            </EmptyState>
          ) : (
            <div>
              <FiltreliDataTable
                tablo="ogrenilen_basliklar"
                label="Öğrenilen başlıklar"
                sayfaBoyu={20}
                fit
                rows={gorunen}
                rowKey={(k) => String(k.id)}
                filtrelenmez={['sec', 'eylem']}
                onSuz={(rows) => setSuzulen(rows ? new Set(rows.map((k) => k.id)) : null)}
                columns={[
                  {
                    key: 'sec',
                    header: 'Seç',
                    cell: (k) => (
                      <Checkbox
                        label={<span className="dui-sr">{`${k.baslik} → ${alanAdi(k)} seç`}</span>}
                        checked={secili.has(k.id)}
                        onChange={(e) =>
                          setSecili((x) => {
                            const n = new Set(x)
                            if (e.target.checked) n.add(k.id)
                            else n.delete(k.id)
                            return n
                          })
                        }
                      />
                    ),
                  },
                  { key: 'baslik', header: 'Dosya başlığı', info: 'Dosyadaki başlık', text: (k) => k.baslik, cell: (k) => <strong>{k.baslik}</strong> },
                  { key: 'alan', header: 'Alan', text: (k) => alanAdi(k), cell: (k) => alanAdi(k) },
                  {
                    key: 'durum',
                    header: 'Durum',
                    text: (k) => (k.olumlu ? 'öğrenildi' : 'reddedildi'),
                    cell: (k) => (k.olumlu ? <StatusBadge kind="iyilesiyor">öğrenildi</StatusBadge> : <StatusBadge kind="notr">reddedildi</StatusBadge>),
                  },
                  { key: 'tur', header: 'Veri türü', text: (k) => turEtiketi(k.veriTuru, types) || k.veriTuru, cell: (k) => turEtiketi(k.veriTuru, types) || k.veriTuru },
                  { key: 'zaman', header: 'Ne zaman', sortValue: (k) => k.neZaman, cell: (k) => <Num>{fmtTs(k.neZaman, 'utc') ?? '—'}</Num> },
                  { key: 'kim', header: 'Kim', text: (k) => k.kim ?? '', cell: (k) => k.kim ?? <StatusBadge kind="veri-yok" /> },
                  {
                    key: 'eylem',
                    header: 'Eylem',
                    tur: 'durum',
                    cell: (k) => <Button icon="x" variant="ghost" label={`${k.baslik} → ${alanAdi(k)} kaydını sil`} disabled={busy} onClick={() => void sil([k.id])} />,
                  },
                ]}
              />
              <span className="dui-card__sub">
                <Num>{`${fmtInt(gorunen.length)} / ${fmtInt(liste.length)}`}</Num> başlık · Reddedilen başlık bir daha önerilmez; aynı başlık başka dosyada gelirse “tanınmadı” olur ve serbest alan olarak saklanır.
              </span>
            </div>
          )
        }
      </QueryBlock>
    </div>
  )
}
