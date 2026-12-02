/**
 * Ayarlar · Birim eşleme (Tur 42). Veride aynı ölçü birimi farklı yazılmış olabilir (AD / ADET, MT / M): yönetici eş
 * birimi kanonik birime bağlar; miktar toplamı, ortalama birim fiyat, fiyat geçmişi serisi, tasarruf birim şartı, rapor
 * Miktar ölçüleri ve dönem özeti TEK kuraldan okur. Sistem yalnız ÖNERİR (yazım farkı / kısaltma benzerliği) — öneri
 * onaylanmadan hiçbir hesap değişmez. Koda sabit birim listesi yok: birimler veriden gelir.
 * Kod sözlüğü ekranının deseni. Sunucu: GET/POST /api/settings/birim-esleme, POST …/sil (yalnız yönetici).
 * Tur 53 P4: içerik değişmedi, Tanımlar › Birim eşleme çerçevesine girdi; bölüm adı çerçevede (AyarFrame h1), iç başlık yok.
 */
import { useMemo, useState } from 'react'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { Button, Card, EmptyState, Field, NoticeCard, Select, StatusBadge, fmtInt } from '../../ui'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { arr, num, obj, str, useSend } from '../yonetim/istek'

export interface BirimSatiri {
  birim: string
  kalem: number
  teklif: number
  /** eşliyse bağlı olduğu kanonik birim */
  kanonik: string | null
  /** bu birimin kanoniği olduğu eş birimler */
  esler: string[]
}
export interface BirimOnerisi {
  birimler: [string, string]
  kanonik: string
  neden: string
}
export interface BirimEslemeVerisi {
  birimler: BirimSatiri[]
  eslemeler: { birim: string; kanonik: string }[]
  oneriler: BirimOnerisi[]
  birimsiz: { kalem: number; teklif: number }
  kural: string | null
}

export function parseBirimEsleme(raw: unknown): BirimEslemeVerisi {
  const o = obj(raw)
  const birimler = arr(o?.birimler).flatMap((x) => {
    const y = obj(x)
    const birim = str(y?.birim)
    if (!y || !birim) return []
    return [{
      birim,
      kalem: num(y.kalem) ?? 0,
      teklif: num(y.teklif) ?? 0,
      kanonik: str(y.kanonik),
      esler: arr(y.esler).flatMap((e) => (typeof e === 'string' && e ? [e] : [])),
    }]
  })
  const eslemeler = arr(o?.eslemeler).flatMap((x) => {
    const y = obj(x)
    const birim = str(y?.birim)
    const kanonik = str(y?.kanonik)
    return birim && kanonik ? [{ birim, kanonik }] : []
  })
  const oneriler = arr(o?.oneriler).flatMap((x): BirimOnerisi[] => {
    const y = obj(x)
    const b = arr(y?.birimler).filter((e): e is string => typeof e === 'string' && e !== '')
    if (!y || b.length !== 2) return []
    const ikili: [string, string] = [b[0] as string, b[1] as string]
    const kanonik = str(y.kanonik)
    return [{ birimler: ikili, kanonik: kanonik && ikili.includes(kanonik) ? kanonik : ikili[0], neden: str(y.neden) ?? 'benzerlik' }]
  })
  const bs = obj(o?.birimsiz)
  return {
    birimler,
    eslemeler,
    oneriler,
    birimsiz: { kalem: num(bs?.kalem) ?? 0, teklif: num(bs?.teklif) ?? 0 },
    kural: str(obj(o?.basis)?.kural),
  }
}

/** "AD · 3 eş" / "ADET → AD" / "tek başına" — tablo durum metni. */
export function birimDurumu(b: BirimSatiri): string {
  if (b.kanonik) return `${b.birim} → ${b.kanonik}`
  if (b.esler.length) return `kanonik · ${fmtInt(b.esler.length)} eş (${b.esler.join(', ')})`
  return 'tek başına'
}

const REFRESH = ['/api/settings/birim-esleme' as const]

export function BirimEslemeBolumu() {
  const q = useApiGet('/api/settings/birim-esleme')
  const veri = useMemo(() => parseBirimEsleme(q.data), [q.data])
  const send = useSend()
  const [form, setForm] = useState<{ birim: string; kanonik: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)

  // kanonik adayı: kendisi başka birime eşli OLMAYAN birimler (zincir kurulmaz — sunucu da doğrular)
  const kanonikSecenekleri = (haric: string) =>
    veri.birimler.filter((b) => !b.kanonik && b.birim !== haric).map((b) => ({ value: b.birim, label: `${b.birim} · ${fmtInt(b.kalem)} kalem` }))
  const birimSecenekleri = veri.birimler.filter((b) => b.esler.length === 0).map((b) => ({ value: b.birim, label: `${b.birim} · ${fmtInt(b.kalem)} kalem` }))

  async function kaydet(birim: string, kanonik: string) {
    setBusy(true)
    setNote(null)
    try {
      await send('POST', '/api/settings/birim-esleme', { body: { birim, kanonik } }, REFRESH)
      setNote({ ok: true, text: `${birim} artık ${kanonik} sayılıyor — miktar ve birim fiyat hesapları tek birimde` })
      setForm(null)
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  async function kaldir(birim: string) {
    setBusy(true)
    setNote(null)
    try {
      await send('POST', '/api/settings/birim-esleme/sil', { body: { birim } }, REFRESH)
      setNote({ ok: true, text: `${birim} eşlemesi kaldırıldı — yeniden ayrı birim olarak hesaplanır` })
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="dui-stack">
      <div className="dui-ayar-tanim-arac">
        <span className="dui-card__sub">Aynı ölçü birimi farklı yazılmışsa (AD / ADET) hesaplarda tek birim sayılır</span>
        <Button variant="primary" icon="tag" disabled={birimSecenekleri.length < 2} onClick={() => setForm({ birim: birimSecenekleri[0]?.value ?? '', kanonik: '' })}>
          Eşleme ekle
        </Button>
      </div>
      {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
      {form && (
        <Card title="Eş birim" right={<Button variant="ghost" icon="x" label="Formu kapat" onClick={() => setForm(null)} />}>
          <div className="dui-stack">
            <Field label="Birim" hint="Verideki yazılış — kayıt değişmez, yalnız hesapta kanonik birim sayılır.">
              <Select aria-label="Birim" value={form.birim} options={birimSecenekleri} onChange={(e) => setForm({ ...form, birim: e.target.value })} />
            </Field>
            <Field label="Kanonik birim" hint="Hesaplarda ve ekranlarda görünecek birim.">
              <Select
                aria-label="Kanonik birim"
                value={form.kanonik}
                options={[{ value: '', label: 'Seçin' }, ...kanonikSecenekleri(form.birim)]}
                onChange={(e) => setForm({ ...form, kanonik: e.target.value })}
              />
            </Field>
            <span>
              <Button variant="primary" disabled={busy || !form.birim || !form.kanonik} onClick={() => void kaydet(form.birim, form.kanonik)}>
                {busy ? 'Kaydediliyor…' : 'Kaydet'}
              </Button>
            </span>
          </div>
        </Card>
      )}
      <QueryBlock query={q} what="Birim eşleme">
        {() =>
          veri.birimler.length === 0 ? (
            <EmptyState kind="veri-yok" title="Veride ölçü birimi yok">
              Sipariş kalemlerinde ve tekliflerde birim sütunu dolu satır yok. Birim sütunu içeri aktarılınca burada listelenir.
            </EmptyState>
          ) : (
            <>
              {veri.oneriler.length > 0 && (
                <Card title="Olası eş birimler" sub={`${fmtInt(veri.oneriler.length)} öneri · onaylamadan hiçbir hesap değişmez`}>
                  <FiltreliDataTable
                    tablo="birim_oneri"
                    label="Olası eş birimler"
                    rows={veri.oneriler}
                    rowKey={(r) => r.birimler.join('|')}
                    filtrelenmez={['islem']}
                    fit
                    sayfaBoyu={20}
                    columns={[
                      { key: 'birimler', header: 'Birimler', text: (r) => r.birimler.join(' / '), mono: true, cell: (r) => r.birimler.join(' / ') },
                      { key: 'neden', header: 'Neden', text: (r) => r.neden, cell: (r) => r.neden },
                      {
                        key: 'islem',
                        header: 'İşlemler',
                        cell: (r) => {
                          const [a, b] = r.kanonik === r.birimler[0] ? r.birimler : [r.birimler[1], r.birimler[0]]
                          return (
                            <>
                              <Button variant="ghost" icon="arrow-right" disabled={busy} onClick={() => void kaydet(b, a)}>
                                {`${b} → ${a}`}
                              </Button>
                              <Button variant="ghost" icon="arrow-right" disabled={busy} onClick={() => void kaydet(a, b)}>
                                {`${a} → ${b}`}
                              </Button>
                            </>
                          )
                        },
                      },
                    ]}
                  />
                </Card>
              )}
              <Card title="Verideki birimler" sub={`${fmtInt(veri.birimler.length)} birim · ${fmtInt(veri.eslemeler.length)} eşleme`}>
                <FiltreliDataTable
                  tablo="birim_esleme"
                  label="Verideki birimler"
                  rows={veri.birimler}
                  rowKey={(r) => r.birim}
                  filtrelenmez={['islem']}
                  fit
                  sayfaBoyu={20}
                  columns={[
                    { key: 'birim', header: 'Birim', text: (r) => r.birim, mono: true, cell: (r) => r.birim },
                    { key: 'kalem', header: 'Sipariş kalemi', sortValue: (r) => r.kalem, tur: 'sayi', cell: (r) => fmtInt(r.kalem) },
                    { key: 'teklif', header: 'Teklif satırı', sortValue: (r) => r.teklif, tur: 'sayi', cell: (r) => fmtInt(r.teklif) },
                    {
                      key: 'durum',
                      header: 'Durum',
                      text: (r) => birimDurumu(r),
                      cell: (r) =>
                        r.kanonik ? (
                          <StatusBadge kind="normal">{birimDurumu(r)}</StatusBadge>
                        ) : r.esler.length ? (
                          <StatusBadge kind="normal">{birimDurumu(r)}</StatusBadge>
                        ) : (
                          <StatusBadge kind="bos">tek başına</StatusBadge>
                        ),
                    },
                    {
                      key: 'islem',
                      header: 'İşlemler',
                      cell: (r) =>
                        r.kanonik ? (
                          <Button variant="ghost" disabled={busy} onClick={() => void kaldir(r.birim)}>
                            Eşlemeyi kaldır
                          </Button>
                        ) : r.esler.length === 0 ? (
                          <Button variant="ghost" icon="tag" onClick={() => setForm({ birim: r.birim, kanonik: '' })}>
                            Eşle
                          </Button>
                        ) : null,
                    },
                  ]}
                />
              </Card>
              {(veri.birimsiz.kalem > 0 || veri.birimsiz.teklif > 0) && (
                <NoticeCard kind="kismi" title="Birimi bilinmeyen satırlar">
                  {`${fmtInt(veri.birimsiz.kalem)} sipariş kalemi ve ${fmtInt(veri.birimsiz.teklif)} teklif satırında birim boş ya da birim sayılmayan bir değer (ör. sayı). Bu satırlar eşlenemez; miktar toplamında “birim bilinmiyor” der, 0 sayılmaz.`}
                </NoticeCard>
              )}
              <dl className="dui-kv">
                <dt>Kayıt değişmez</dt>
                <dd>Eşleme verideki yazılışı değiştirmez; yalnız hesapta eş birimler kanonik birim sayılır. Kaldırınca eski hâline döner.</dd>
                <dt>Öneri uygulanmaz</dt>
                <dd>Öneriler yalnız yazılış benzerliğidir (büyük/küçük harf, nokta, kısaltma). Siz onaylamadan hiçbir hesap değişmez.</dd>
                <dt>Kural</dt>
                <dd>{veri.kural ?? 'veri yok'}</dd>
              </dl>
            </>
          )
        }
      </QueryBlock>
    </div>
  )
}
