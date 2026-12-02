/**
 * Ayarlar › Hesap kuralları › Nakliye (Tur 53 P1 · Mesaj 38): tepede bu konunun kural satırları (Hesap kuralları ile
 * aynı düzen: bağlama penceresi + nakliye kalemi kuralı), altında Mesaj 29 düzenleyicisi. BT sütun listesi EŞİK DEĞİL →
 * kural satırı değil, sayfanın sonunda bilgi bloğu (PLAN §0).
 * Mesaj 29 (m29-ayarlar): 1) nakliye kalemi kuralları — veriden öneri + CANLI ÖNİZLEME
 * (kaydetmeden önce her kuralın eşleştirdiği kalem/sipariş/TRY, "nakliye olmayabilir" işaretli örnekler), 2) bağlama
 * (± N gün; kesin / olası / bağlanamayan sayıları — olası toplama girmez, KAPI kararı 1), 3) BT'ye gönderilecek 8 sütun.
 * Kendi Aracımız için iç taşıma bedeli TANIMLANMAZ (KAPI kararı 4). Uçlar: GET /nakliye/oneri · POST /nakliye/onizle ·
 * PUT /nakliye/kural · PUT /api/settings/{key} (nakliye_pencere_gun).
 */
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { Button, KOPYALANAMADI, MiniTable, NoData, NoticeCard, Num, Select, StatusBadge, TextInput, fmtAmount, fmtInt, metniKopyala } from '../../ui'
import { QueryBlock, SecHead } from '../yonetim/durum'
import { apiSend, obj, str, useSend } from '../yonetim/istek'
import { KuralListesi } from './kurallar/KuralListesi'
import { NAKLIYE_TUR_ADI } from './kurallar/ListeKurali'
import { KURALLAR_UCU } from './kurallar/kuralVeri'

export type KuralTuru = 'kod' | 'ad' | 'malzeme_grubu'
export interface Kural {
  tur: KuralTuru
  deger: string
}

export const TUR_ADI: Record<KuralTuru, string> = NAKLIYE_TUR_ADI as Record<KuralTuru, string>
const KOSUL: Record<KuralTuru, string> = { kod: 'desene uyar (* joker)', ad: 'içerir', malzeme_grubu: 'eşittir' }

function rec(v: unknown): Record<string, unknown> | null {
  return v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
}
function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

export function kuralListesi(v: unknown): Kural[] {
  return (Array.isArray(v) ? v : [])
    .map((x) => rec(x))
    .filter((x): x is Record<string, unknown> => x !== null && (x.tur === 'kod' || x.tur === 'ad' || x.tur === 'malzeme_grubu') && typeof x.deger === 'string')
    .map((x) => ({ tur: x.tur as KuralTuru, deger: x.deger as string }))
}

const ayni = (a: Kural, b: Kural) => a.tur === b.tur && a.deger.trim().toLocaleLowerCase('tr') === b.deger.trim().toLocaleLowerCase('tr')

interface Sayim {
  kalem: number | null
  siparis: number | null
  tutar: number | null
}
function sayim(v: unknown): Sayim {
  const r = rec(v) ?? {}
  return { kalem: num(r.kalem), siparis: num(r.siparis), tutar: num(r.tutar_try) }
}

export function NakliyeAyarBolumu() {
  const q = useApiGet('/api/settings/nakliye/oneri')
  const ayarlar = useApiGet('/api/settings/')
  const send = useSend()
  const o = rec(q.data)
  const mevcut = useMemo(() => kuralListesi(o?.mevcut), [o?.mevcut])
  const [taslak, setTaslak] = useState<Kural[] | null>(null)
  const [yeniTur, setYeniTur] = useState<KuralTuru>('kod')
  const [yeniDeger, setYeniDeger] = useState('')
  const [not, setNot] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [kopyaOlmadi, setKopyaOlmadi] = useState(false)
  // "kural değişti" bilgi şeridi: kural satırlarındaki yazım VE aşağıdaki kalem kuralı kaydı aynı şeride bağlanır
  const [kuralZamani, setKuralZamani] = useState<Date | null>(null)
  const liste = taslak ?? mevcut
  const degisti = taslak !== null && JSON.stringify(taslak) !== JSON.stringify(mevcut)
  const pencere = str(obj(ayarlar.data)?.nakliye_pencere_gun ?? null)

  // canlı önizleme: kaydedilmemiş liste ile (sunucu aynı hesabı yapar; kural boşsa istek yok)
  const on = useQuery({
    queryKey: ['nakliye-onizle', liste, pencere],
    queryFn: () => apiSend('POST', '/api/settings/nakliye/onizle', { body: { kurallar: liste } }),
    enabled: liste.length > 0,
  })
  const onr = rec(on.data)
  const satirlar = Array.isArray(onr?.kurallar) ? (onr?.kurallar as unknown[]) : []
  const toplam = sayim(onr?.toplam)
  const ornek = (Array.isArray(onr?.ornek) ? onr?.ornek : []) as unknown[]
  const bag = rec(onr?.baglanti)
  // en sık 3 öneri (tasarım: tek satır öneri; tamamı veriden, sırası kalem sayısına göre)
  const oneriler = kuralListesi(o?.oneriler).filter((x) => !liste.some((y) => ayni(x, y))).slice(0, 3)
  const oneriSayim = (Array.isArray(o?.oneriler) ? o?.oneriler : []) as unknown[]

  async function kaydet() {
    setBusy(true)
    setNot(null)
    try {
      await send('PUT', '/api/settings/nakliye/kural', { body: { kurallar: liste } }, ['/api/settings/nakliye/oneri', KURALLAR_UCU as never])
      setTaslak(null)
      setKuralZamani(new Date())
      setNot({ ok: true, text: 'Kaydedildi · sipariş çekmecesi, Analizler ve Raporlar bir sonraki hesapta bu kuralla' })
    } catch (e) {
      setNot({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }
  const ekle = (k: Kural) => {
    if (!k.deger.trim() || liste.some((y) => ayni(k, y))) return
    setTaslak([...liste, { tur: k.tur, deger: k.deger.trim() }])
  }
  const bt = rec(o?.bt)
  const btSatir = (Array.isArray(bt?.sutunlar) ? bt?.sutunlar : []) as unknown[]
  const btMetni = btSatir.map((x) => `${str(rec(x)?.dokum) ?? ''} · ${str(rec(x)?.sutun) ?? ''}`).join('\n')

  return (
    <div className="dui-stack" data-testid="ayar-nakliye">
      <KuralListesi konu="nakliye" degisti={kuralZamani} onDegisti={setKuralZamani} />
      <QueryBlock query={q} what="Nakliye kuralları">
        {() => (
          <>
            <SecHead title="Nakliye kalemi kuralları · düzenle ve önizle" sub="hangi sipariş kalemi nakliye sayılır · kurallar VEYA ile birleşir; bir kalem bir kez sayılır · değişiklik bir sonraki hesapta sipariş çekmecesi, Analizler ve Raporlar'a yansır" />
            <MiniTable
              tabloAdi="Nakliye kalemi kuralları"
              label="Nakliye kalemi kuralları"
              head={['Alan', 'Koşul', 'Değer', 'Kalem', 'Sipariş', 'TL', '']}
              turler={['metin', 'metin', 'kod', 'sayi', 'sayi', 'tutar', 'durum']}
              rows={[
                ...liste.map((k, i) => {
                  const s = sayim(satirlar[i])
                  return {
                    key: `${k.tur}-${k.deger}`,
                    cells: [
                      TUR_ADI[k.tur],
                      KOSUL[k.tur],
                      <Num key="d">{k.deger}</Num>,
                      <Num key="k">{on.isPending ? '…' : fmtInt(s.kalem) ?? '—'}</Num>,
                      <Num key="s">{on.isPending ? '…' : fmtInt(s.siparis) ?? '—'}</Num>,
                      <Num key="t">{on.isPending ? '…' : fmtAmount(s.tutar) ?? '—'}</Num>,
                      <Button key="e" variant="ghost" onClick={() => setTaslak(liste.filter((_, j) => j !== i))}>
                        Kaldır
                      </Button>,
                    ],
                  }
                }),
                ...(liste.length > 0
                  ? [
                      {
                        key: 'toplam',
                        ozellik: { 'data-testid': 'nakliye-kural-toplam' },
                        cells: [
                          <b key="b">Toplam</b>,
                          'kurallar VEYA ile; bir kalem bir kez sayılır',
                          '',
                          <Num key="k">{fmtInt(toplam.kalem) ?? '—'}</Num>,
                          <Num key="s">{fmtInt(toplam.siparis) ?? '—'}</Num>,
                          <Num key="t">{fmtAmount(toplam.tutar) ?? '—'}</Num>,
                          null,
                        ],
                      },
                    ]
                  : []),
                ...oneriler.map((k) => {
                  const n = num(rec(oneriSayim.find((x) => ayni(kuralListesi([x])[0] ?? { tur: 'kod', deger: '' }, k)))?.kalem)
                  return {
                    key: `oneri-${k.tur}-${k.deger}`,
                    ozellik: { 'data-testid': 'nakliye-oneri' },
                    cells: [
                      <span key="a">
                        <StatusBadge kind="notr">Öneri</StatusBadge> {TUR_ADI[k.tur]}
                      </span>,
                      KOSUL[k.tur],
                      <Num key="d">{k.deger}</Num>,
                      <Num key="k">{fmtInt(n) ?? '—'}</Num>,
                      'veriden · eklenmedi',
                      null,
                      <Button key="e" variant="ghost" onClick={() => ekle(k)}>
                        Ekle
                      </Button>,
                    ],
                  }
                }),
              ]}
            />
            {liste.length === 0 && (
              <NoticeCard kind="veri-yok" title="Kural yok — hiçbir kalem nakliye sayılmaz">
                Ekranlar “nakliye kalemi tanımı yok” der (0 TL demez). Öneriden ekleyin ya da kural yazın.
              </NoticeCard>
            )}
            {/* Tur 83: seçim + giriş aynı satır (dui-form-row), düğmeler sağda — telefonda en çok 2 satır */}
            <div className="dui-toolbar dui-ayar-nakliye-ekle" role="group" aria-label="Kural ekle">
              <div className="dui-form-row dui-ayar-nakliye-ekle__giris">
              <Select
                aria-label="Kural alanı"
                value={yeniTur}
                onChange={(e) => setYeniTur(e.target.value as KuralTuru)}
                options={(Object.keys(TUR_ADI) as KuralTuru[]).map((t) => ({ value: t, label: TUR_ADI[t] }))}
              />
              <TextInput aria-label="Kural değeri" value={yeniDeger} placeholder={yeniTur === 'kod' ? '*-HZM-403' : 'Nakliye Giderleri'} onChange={(e) => setYeniDeger(e.target.value)} />
              </div>
              <div className="dui-toolbar dui-ayar-nakliye-ekle__eylem">
              <Button
                variant="ghost"
                disabled={!yeniDeger.trim()}
                onClick={() => {
                  ekle({ tur: yeniTur, deger: yeniDeger })
                  setYeniDeger('')
                }}
              >
                Kural ekle
              </Button>
              <Button disabled={!degisti || busy} onClick={() => void kaydet()}>
                Kaydet
              </Button>
              {degisti && <StatusBadge kind="uyari">kaydedilmedi · önizleme</StatusBadge>}
              </div>
            </div>
            {not && <span className={not.ok ? 'dui-field__ok' : 'dui-field__error'}>{not.text}</span>}
            {on.isError && <NoticeCard kind="hata" title="Önizleme alınamadı">{errorText(on.error)}</NoticeCard>}
            {ornek.length > 0 && (
              <MiniTable
                tabloAdi="Eşleşen kalemler (önizleme)"
                label="Eşleşen kalemler (önizleme)"
                testId="nakliye-ornek"
                head={['Örnek eşleşme', 'Kalem', '']}
                turler={['metin', 'sayi', 'durum']}
                sayfaBoyu={20}
                rows={ornek.map((x, i) => {
                  const r = rec(x) ?? {}
                  return {
                    key: String(i),
                    cells: [
                      <span key="o">
                        <Num>{str(r.kod) ?? '—'}</Num> · {str(r.ad) ?? '—'}
                      </span>,
                      <Num key="k">{fmtInt(num(r.kalem)) ?? '—'}</Num>,
                      r.supheli === true ? <StatusBadge key="s" kind="uyari">nakliye olmayabilir</StatusBadge> : null,
                    ],
                  }
                })}
              />
            )}

            <SecHead title="Bağlama" sub="nakliye kalemi hangi mal siparişine ait · pencere yukarıdaki kural satırından" />
            <MiniTable
              tabloAdi="Bağlama"
              label="Bağlama"
              head={['Sipariş türü', 'Bağlama', 'Sipariş · nakliye']}
              turler={['metin', 'durum', 'tutar']}
              rows={(
                [
                  ['kesin', 'Karışık sipariş · mal ve nakliye aynı siparişte', 'kesin', 'normal'],
                  ['olasi', 'Yalnız nakliye siparişi · aynı tedarikçi, ± pencere', 'olası · toplama girmez', 'uyari'],
                  ['baglanamayan', 'Hiçbiri', 'bağlanamadı', 'veri-yok'],
                ] as const
              ).map(([k, ad, etiket, ton]) => {
                const s = rec(bag?.[k])
                return {
                  key: k,
                  cells: [
                    ad,
                    <StatusBadge key="b" kind={ton}>{etiket}</StatusBadge>,
                    s ? (
                      <Num key="n">
                        {fmtInt(num(s.siparis))} sipariş · {fmtAmount(num(s.nakliye_try)) ?? '—'}
                      </Num>
                    ) : (
                      <NoData key="n" />
                    ),
                  ],
                }
              })}
            />
            <span className="dui-card__sub">
              Olası bağlantılar toplamlara girmez; Analizler’de “olası” olarak ayrı yazılır. Kendi Aracımız: bizde · bedel yok (iç taşıma bedeli tanımlanmaz).
            </span>

            <section className="dui-ayar-kural-bilgi" aria-label="BT bilgi bloğu" data-testid="nakliye-bt-bilgi">
            <SecHead
              title="BT’den istenecek sütunlar · bilgi"
              sub="kural değil: bu sütunlar dökümde gelirse “bilinmiyor” yerine kesin bilgi"
              end={
                <>
                  {kopyaOlmadi && <span className="dui-field__error">{KOPYALANAMADI}</span>}
                  <Button variant="ghost" onClick={() => void metniKopyala(btMetni).then((ok) => setKopyaOlmadi(!ok))}>
                    Listeyi kopyala
                  </Button>
                </>
              }
            />
            <MiniTable
              tabloAdi="BT'ye gönderilecek sütunlar"
              label="BT'ye gönderilecek sütunlar"
              testId="nakliye-bt"
              head={['Döküm', 'Sütun', 'Bugün', 'Gelince açılan']}
              turler={['metin', 'metin', 'durum', 'metin']}
              rows={btSatir.map((x, i) => {
                const r = rec(x) ?? {}
                const kismi = r.bugun === 'kismi'
                const tam = r.bugun === 'var'
                return {
                  key: String(i),
                  cells: [
                    str(r.dokum),
                    str(r.sutun),
                    <StatusBadge key="b" kind={tam ? 'normal' : kismi ? 'kismi' : 'veri-yok'}>
                      {tam ? `var · ${fmtInt(num(r.dolu))} / ${fmtInt(num(r.toplam))}` : kismi ? `kısmi · ${fmtInt(num(r.dolu))} / ${fmtInt(num(r.toplam))}` : 'yok'}
                    </StatusBadge>,
                    str(r.acar),
                  ],
                }
              })}
            />
            {str(bt?.zaten_var) && <span className="dui-card__sub">Zaten var: {str(bt?.zaten_var)}</span>}
            </section>
          </>
        )}
      </QueryBlock>
    </div>
  )
}
