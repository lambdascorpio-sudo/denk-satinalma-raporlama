/**
 * Ayarlar · Veri düzeltme (mesaj12 m12-duzeltme-1440 / -1280 / m12-390 düzeltme). YALNIZ YÖNETİCİ.
 * Üç sekme: Elle düzeltilecek (panodaki ↔ yeniden eşlenen dosyadaki; dosyadakini al · mevcut kalsın · elle; tek kayıt,
 * seçili kayıtlar ya da grubun tümü) · Benzer adlar (kalan adı seç, etki önizlemesi, birleştir, "Bunlar farklı", büyük
 * kümede elle ayıklama) · Kayıt (her karar: kim, ne zaman, eski → yeni; geri al; ayrı tutulan kümeleri geri aç).
 * Sunucu: /api/veri-duzeltme/* (app/services/veri_duzeltme.py). Telefonda liste → grup → kayıt ayrıntısı (PUAN karar 6).
 * Sayı ya da değer yanıtta yoksa gösterilmez; boş değer "boş" yazar (0 ya da tire değil).
 */
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { apiGet } from '../../api/client'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import {
  Button,
  Card,
  CellStack,
  Checkbox,
  DataTable,
  Dialog,
  EntityLink,
  MiniTable,
  MQ_PHONE,
  NoticeCard,
  Num,
  PhonePage,
  Segmented,
  StatusBadge,
  TabStrip,
  TextInput,
  TouchRow,
  fmtAmount,
  fmtDate,
  fmtInt,
  useMedia,
  YapisikPanel,
} from '../../ui'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { arr, bool, fmtTs, num, obj, str, useInvalidateData, useSend, type Obj } from '../yonetim/istek'
import { KisiTekrarlari, useKisiTekrarSayisi } from './bakim/KisiTekrarlari'

type Sekme = 'elle' | 'benzer' | 'kayit'
type Karar = 'al' | 'kalsin' | 'elle'
const KARAR_ETIKET: Record<Karar, string> = {
  al: 'Dosyadakini al',
  kalsin: 'Mevcut kalsın',
  elle: 'Elle',
}
const KARARLAR: Karar[] = ['al', 'kalsin', 'elle']

function Deger({ v }: { v: unknown }) {
  if (v === null || v === undefined || v === '') return <em className="dui-card__sub">boş</em>
  return <>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</>
}

export function VeriDuzeltmeBolumu() {
  const [sp, setSp] = useSearchParams()
  const raw = sp.get('sekme')
  const sekme: Sekme = raw === 'benzer' || raw === 'kayit' ? raw : 'elle'
  const ozet = obj(useApiGet('/api/veri-duzeltme/ozet').data)
  const git = (k: Sekme) => {
    const n = new URLSearchParams(sp)
    n.set('sekme', k)
    setSp(n)
  }
  return (
    <div className="dui-stack">
      <AnahtarCakismaSatiri />
      <TabStrip<Sekme>
        label="Veri düzeltme"
        active={sekme}
        onChange={git}
        items={[
          {
            key: 'elle',
            label: 'Elle düzeltilecek',
            count: fmtInt(ozet?.elle_duzeltilecek),
          },
          {
            key: 'benzer',
            label: 'Benzer adlar',
            count: num(ozet?.benzer_kume) === null ? null : `${fmtInt(ozet?.benzer_kume)} küme`,
          },
          { key: 'kayit', label: 'Kayıt', count: fmtInt(ozet?.kayit) },
        ]}
      />
      {sekme === 'elle' && <ElleBolumu />}
      {sekme === 'benzer' && <BenzerBolumu />}
      {sekme === 'kayit' && <KayitBolumu />}
    </div>
  )
}

// ═══ Elle düzeltilecek ═══════════════════════════════════════════════════════

interface Grup {
  tablo: string
  alan: string
  ad: string
  duzey: string
  runId: number | null
  acik: number
}

function parseGruplar(raw: unknown): Grup[] {
  return arr(obj(raw)?.gruplar).flatMap((r) => {
    const o = obj(r)
    const tablo = str(o?.tablo)
    const alan = str(o?.alan)
    return o && tablo && alan
      ? [
          {
            tablo,
            alan,
            ad: str(o.alan_adi) ?? alan,
            duzey: str(o.duzey) ?? tablo,
            runId: num(o.run_id),
            acik: num(o.acik) ?? 0,
          },
        ]
      : []
  })
}

function useKarar() {
  const send = useSend()
  const invalidate = useInvalidateData()
  return async (g: Grup, karar: Karar, ids: number[] | null, deger?: string) => {
    const out = obj(
      await send('POST', '/api/veri-duzeltme/elle/karar', {
        body: {
          tablo: g.tablo,
          alan: g.alan,
          karar,
          kapsam: ids ? 'secili' : 'grup',
          kayit_ids: ids ?? undefined,
          deger,
        },
      }),
    )
    void invalidate() // değer panoya yansıdı: tüm ekranlar bayat
    return out
  }
}

function ElleBolumu() {
  const phone = useMedia(MQ_PHONE)
  const q = useApiGet('/api/veri-duzeltme/elle')
  const gruplar = useMemo(() => parseGruplar(q.data), [q.data])
  const [secKey, setSecKey] = useState<string | null>(null)
  const secili = gruplar.find((g) => `${g.tablo}|${g.alan}` === secKey) ?? gruplar.find((g) => g.acik > 0) ?? null
  const toplam = num(obj(q.data)?.toplam_acik)

  if (phone) return <ElleTelefon gruplar={gruplar} query={q} />
  return (
    <QueryBlock query={q} what="Düzeltilecek kayıtlar">
      {() =>
        !toplam ? (
          <NoticeCard kind="gercek-sifir" title="Düzeltilecek kayıt yok">
            Yeniden eşlemenin silemediği değerler burada toplanır.
            {str(obj(q.data)?.son_karar) ? ` Son karar ${fmtTs(obj(q.data)?.son_karar, 'utc')}'te verildi; Kayıt sekmesinde duruyor.` : ''}
          </NoticeCard>
        ) : (
          <div className="dui-sidenav-layout dui-sidenav-layout--uc">
            <div className="dui-stack">
              <DataTable
                label="Alan grupları"
                rows={gruplar}
                rowKey={(g) => `${g.tablo}|${g.alan}`}
                onOpen={(g) => setSecKey(`${g.tablo}|${g.alan}`)}
                openLabel="Alan grubunu aç"
                seciliSatir={secili ? `${secili.tablo}|${secili.alan}` : null}
                minWidth={0}
                columns={[
                  {
                    key: 'alan',
                    header: 'Alan',
                    text: (g) => g.ad,
                    cell: (g) => <CellStack primary={<strong>{g.ad}</strong>} secondary={`${g.duzey}${g.runId !== null ? ` · #${g.runId} yeniden eşlemesinden` : ''}`} />,
                  },
                  { key: 'kayit', header: 'Kayıt', tur: 'sayi', sortValue: (g) => g.acik, cell: (g) => fmtInt(g.acik) },
                ]}
              />
              <p className="dui-card__sub">Toplam {fmtInt(toplam)} kayıt · yeniden eşlemenin “Temizlenmedi” bölümünden</p>
            </div>
            <div className="dui-sidenav-layout__main">{secili && <GrupTablosu key={`${secili.tablo}|${secili.alan}`} grup={secili} />}</div>
            <YapisikPanel className="dui-sidenav-layout__side">
              <DegisiklikKaydi tur="duzeltme" />
            </YapisikPanel>
          </div>
        )
      }
    </QueryBlock>
  )
}

interface Satir {
  id: number
  baslik: string
  alt: string | null
  tarih: string | null
  panoda: unknown
}

function parseSatirlar(raw: unknown): Satir[] {
  return arr(obj(raw)?.kayitlar).flatMap((r) => {
    const o = obj(r)
    const id = num(o?.kayit_id)
    return o && id !== null
      ? [
          {
            id,
            baslik: str(o.baslik) ?? `#${id}`,
            alt: str(o.alt),
            tarih: str(o.tarih),
            panoda: o.panoda,
          },
        ]
      : []
  })
}

function GrupTablosu({ grup }: { grup: Grup }) {
  const q = useApiGet('/api/veri-duzeltme/elle/grup', {
    query: { tablo: grup.tablo, alan: grup.alan },
  })
  const karar = useKarar()
  const d = obj(q.data)
  const ilkSayfa = useMemo(() => parseSatirlar(q.data), [q.data])
  // sunucu sayfası 200 kayıt (veri_duzeltme.SAYFA): tablo filtresi listenin TAMAMINDA — filtre açılınca önce kalan
  // sayfalar yüklenir (G3 deseni); şerit "x / gerçek toplam" yazar
  const [hepsi, setHepsi] = useState(false)
  const tumQ = useQuery({
    queryKey: ['api', '/api/veri-duzeltme/elle/grup', { tablo: grup.tablo, alan: grup.alan, tumu: true }],
    queryFn: async ({ signal }) => {
      const sayfalar: unknown[] = []
      for (let s = 0; ; s++) {
        const r = await apiGet('/api/veri-duzeltme/elle/grup', { query: { tablo: grup.tablo, alan: grup.alan, sayfa: s } }, signal)
        sayfalar.push(r)
        const o = obj(r)
        const boy = num(o?.sayfa_boyu) ?? 0
        if (!boy || (s + 1) * boy >= (num(o?.acik) ?? 0)) break
      }
      return sayfalar.flatMap(parseSatirlar)
    },
    enabled: hepsi,
  })
  const satirlar = hepsi && tumQ.data ? tumQ.data : ilkSayfa
  const [sec, setSec] = useState<Set<number>>(new Set())
  const [elle, setElle] = useState<Record<number, string>>({})
  const [secKarar, setSecKarar] = useState<Karar>('al')
  const [grupElle, setGrupElle] = useState<string | null>(null)
  const [onay, setOnay] = useState<Karar | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const acik = num(d?.acik) ?? 0

  async function uygula(k: Karar, ids: number[] | null, deger?: string) {
    setBusy(true)
    setNote(null)
    try {
      const out = await karar(grup, k, ids, deger)
      const yz = num(out?.yazilan) ?? 0
      const at = num(out?.atlanan) ?? 0
      setNote({
        ok: true,
        text: `${fmtInt(yz)} kayıt: ${KARAR_ETIKET[k]}${at ? ` · ${fmtInt(at)} kayıt artık açık değildi, atlandı` : ''}. Kayıt sekmesinden geri alınır.`,
      })
      setSec(new Set())
      await Promise.all([q.refetch(), hepsi ? tumQ.refetch() : null])
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  // tablo filtresi açıksa görünen satırlar: "tümünü seç" ve toplu karar yalnız görünenlere (gizli satıra karar yazılmaz)
  const [suzulen, setSuzulen] = useState<Set<number> | null>(null)
  const secilen = [...sec].filter((id) => suzulen === null || suzulen.has(id))
  return (
    <QueryBlock query={q} what="Kayıtlar">
      {() => (
        <Card
          title={
            <>
              {grup.ad} <span className="dui-card__sub">{fmtInt(acik)} kayıtta panodaki değer ile dosyadaki farklı</span>
            </>
          }
          right={
            <span className="dui-toolbar">
              <span className="dui-card__sub">Gruptaki tümü:</span>
              {KARARLAR.map((k) => (
                <Button key={k} disabled={busy || !acik} onClick={() => (k === 'elle' ? setGrupElle('') : setOnay(k))}>
                  {KARAR_ETIKET[k]}
                </Button>
              ))}
            </span>
          }
        >
          {grupElle !== null && (
            <div className="dui-toolbar">
              <TextInput
                aria-label="Gruptaki tüm kayıtlar için yeni değer"
                value={grupElle}
                onChange={(e) => setGrupElle(e.target.value)}
              />
              <Button variant="primary" disabled={busy || !grupElle.trim()} onClick={() => setOnay('elle')}>
                Tümüne yaz
              </Button>
              <Button variant="ghost" onClick={() => setGrupElle(null)}>
                Vazgeç
              </Button>
            </div>
          )}
          <FiltreliDataTable
            tablo={`veri_duzeltme_${grup.tablo}_${grup.alan}`}
            label={`${grup.ad} kayıtları`}
            rows={satirlar}
            toplamSatir={acik}
            tamYuklu={satirlar.length >= acik}
            tumunuYukle={() => setHepsi(true)}
            rowKey={(s) => String(s.id)}
            // Tur 61-A2/A3: seçim ve seçili satır vurgusu ortak tablonun (DataTable `selectable`); "Tümünü seç" süzülmüş satırların
            // TAMAMINI (tüm sayfalar) alır, sayfa değişince seçim korunur (ui/DataTable `tumSatirlar`)
            selectable
            selected={new Set([...sec].map(String))}
            onSelectionChange={(n) => setSec(new Set([...n].map(Number)))}
            onSuz={(rows) => setSuzulen(rows ? new Set(rows.map((s) => s.id)) : null)}
            filtrelenmez={['dosyada', 'karar']}
            sayfaBoyu={20}
            columns={[
              {
                key: 'kayit',
                header: 'Kayıt',
                text: (s) => [s.baslik, s.alt].filter(Boolean).join(' · '),
                cell: (s) => <CellStack primary={<Num>{s.baslik}</Num>} secondary={[s.alt, s.tarih ? (fmtDate(s.tarih) ?? s.tarih) : null].filter(Boolean).join(' · ') || undefined} />,
              },
              { key: 'panoda', header: 'Panoda şimdi', text: (s) => (s.panoda === null || s.panoda === undefined ? '' : typeof s.panoda === 'object' ? JSON.stringify(s.panoda) : String(s.panoda)), cell: (s) => <Deger v={s.panoda} /> },
              { key: 'dosyada', header: 'Yeni dosyada', info: 'Yeniden eşlenen dosyada', cell: () => <Deger v={null} /> },
              {
                key: 'karar',
                header: 'Karar',
                cell: (s) =>
                  elle[s.id] !== undefined ? (
                    (() => {
                      const ev = elle[s.id] ?? ''
                      return (
                        <span className="dui-toolbar">
                          <TextInput
                            aria-label={`${s.baslik} yeni değer`}
                            value={ev}
                            autoFocus
                            onChange={(e) => setElle({ ...elle, [s.id]: e.target.value })}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter' && ev.trim()) void uygula('elle', [s.id], ev)
                              if (e.key === 'Escape') setElle((r) => Object.fromEntries(Object.entries(r).filter(([k]) => Number(k) !== s.id)))
                            }}
                          />
                          <Button variant="primary" icon="check" label="Kaydet" disabled={busy || !ev.trim()} onClick={() => void uygula('elle', [s.id], ev)} />
                        </span>
                      )
                    })()
                  ) : (
                    <Segmented<Karar | ''>
                      label={`${s.baslik} kararı`}
                      value=""
                      options={KARARLAR.map((k) => ({
                        value: k,
                        label: KARAR_ETIKET[k],
                        disabled: busy,
                      }))}
                      onChange={(k) => {
                        if (k === 'elle')
                          setElle({
                            ...elle,
                            [s.id]: typeof s.panoda === 'string' ? s.panoda : '',
                          })
                        else if (k) void uygula(k, [s.id])
                      }}
                    />
                  ),
              },
            ]}
          />
          <p className="dui-card__sub">
            <Num>
              {fmtInt(satirlar.length)} / {fmtInt(acik)}
            </Num>
            {num(d?.kendiliginden) ? ` · ${fmtInt(d?.kendiliginden)} kayıtta dosyadaki ile aynı, kendiliğinden kapandı` : ''}
            {num(d?.degisti) ? ` · ${fmtInt(d?.degisti)} kayıt sonradan başka değer aldı (listeden düştü)` : ''}
            {num(d?.karar) ? ` · ${fmtInt(d?.karar)} kayıt kararlı` : ''}
          </p>
          <footer className="dui-footbar">
            <div className="dui-footbar__msgs">
              {note ? (
                <ResultNote ok={note.ok}>{note.text}</ResultNote>
              ) : (
                <span>Kaydedilen kararlar hemen panoya yansır; her karar Kayıt sekmesinde geri alınır.</span>
              )}
            </div>
            <span className="dui-toolbar">
              <Segmented<Karar>
                label="Seçili kayıtlar için karar"
                value={secKarar}
                options={KARARLAR.filter((k) => k !== 'elle').map((k) => ({
                  value: k,
                  label: KARAR_ETIKET[k],
                }))}
                onChange={setSecKarar}
              />
              <Button variant="primary" icon="check" disabled={busy || secilen.length === 0} onClick={() => void uygula(secKarar, secilen)}>
                Seçili {fmtInt(secilen.length)} kayıt: {KARAR_ETIKET[secKarar]}
              </Button>
            </span>
          </footer>
          <Dialog
            open={onay !== null}
            title={`Gruptaki ${fmtInt(acik)} kayıt: ${onay ? KARAR_ETIKET[onay] : ''}`}
            sub={
              onay === 'elle'
                ? `Yeni değer: ${grupElle ?? ''}`
                : onay === 'al'
                  ? 'Panodaki değer boşalır (dosyada bu alan yok).'
                  : 'Değer değişmez; kayıtlar listeden kalkar.'
            }
            onClose={() => setOnay(null)}
            footerNote="Tek adımda geri alınır (Kayıt sekmesi)."
            actions={
              <>
                <Button variant="ghost" onClick={() => setOnay(null)}>
                  Vazgeç
                </Button>
                <Button
                  variant="primary"
                  onClick={() => {
                    const k = onay
                    setOnay(null)
                    if (k) void uygula(k, null, k === 'elle' ? (grupElle ?? '') : undefined).then(() => setGrupElle(null))
                  }}
                >
                  Uygula
                </Button>
              </>
            }
          />
        </Card>
      )}
    </QueryBlock>
  )
}

/** Telefon: grup listesi → kayıt listesi → kayıt ayrıntısı; karardan sonra sıradaki kayıt açılır. */
function ElleTelefon({ gruplar, query }: { gruplar: Grup[]; query: ReturnType<typeof useApiGet<'/api/veri-duzeltme/elle'>> }) {
  const [grup, setGrup] = useState<Grup | null>(null)
  if (grup) return <ElleTelefonGrup grup={grup} onBack={() => setGrup(null)} />
  return (
    <QueryBlock query={query} what="Düzeltilecek kayıtlar">
      {() =>
        gruplar.length === 0 ? (
          <NoticeCard kind="gercek-sifir" title="Düzeltilecek kayıt yok" />
        ) : (
          <div className="dui-stack">
            {gruplar.map((g) => (
              <TouchRow
                key={`${g.tablo}|${g.alan}`}
                primary={g.ad}
                secondary={`${g.duzey}${g.runId !== null ? ` · #${g.runId}` : ''}`}
                value={fmtInt(g.acik) ?? ''}
                onOpen={() => setGrup(g)}
              />
            ))}
            <p className="dui-card__sub">Liste → grup → kayıt. Her kararın ardından sonraki kayda geçilir.</p>
          </div>
        )
      }
    </QueryBlock>
  )
}

function ElleTelefonGrup({ grup, onBack }: { grup: Grup; onBack: () => void }) {
  const q = useApiGet('/api/veri-duzeltme/elle/grup', {
    query: { tablo: grup.tablo, alan: grup.alan },
  })
  const satirlar = useMemo(() => parseSatirlar(q.data), [q.data])
  const acik = num(obj(q.data)?.acik) ?? 0
  const [kayit, setKayit] = useState<number | null>(null)
  const [elle, setElle] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const karar = useKarar()
  const s = satirlar.find((x) => x.id === kayit) ?? null

  async function uygula(k: Karar, ids: number[] | null, deger?: string) {
    try {
      await karar(grup, k, ids, deger)
      setElle(null)
      setNote(null)
      const kalan = satirlar.filter((x) => x.id !== kayit)
      await q.refetch()
      setKayit(ids ? (kalan[0]?.id ?? null) : null)
    } catch (e) {
      setNote(errorText(e))
    }
  }

  if (s)
    return (
      <PhonePage
        backLabel={`${grup.ad} · ${fmtInt(satirlar.indexOf(s) + 1)} / ${fmtInt(acik)}`}
        onBack={() => setKayit(null)}
        actions={
          <div className="dui-stack">
            {elle !== null ? (
              <>
                <TextInput aria-label="Yeni değer" value={elle} onChange={(e) => setElle(e.target.value)} />
                <Button variant="primary" disabled={!elle.trim()} onClick={() => void uygula('elle', [s.id], elle)}>
                  Kaydet
                </Button>
              </>
            ) : (
              <>
                <Button onClick={() => void uygula('al', [s.id])}>Dosyadakini al</Button>
                <Button variant="primary" onClick={() => void uygula('kalsin', [s.id])}>
                  Mevcut kalsın
                </Button>
                <Button onClick={() => setElle(typeof s.panoda === 'string' ? s.panoda : '')}>Elle düzenle</Button>
              </>
            )}
            <span className="dui-card__sub">
              Kalan {fmtInt(Math.max(acik - 1, 0))} · gruptaki tümüne uygulamak için geniş ekranı kullanın
            </span>
          </div>
        }
      >
        <h2>
          <Num>{s.baslik}</Num>
        </h2>
        <dl className="dui-kv">
          <dt>Panoda şimdi</dt>
          <dd>
            <strong>
              <Deger v={s.panoda} />
            </strong>
          </dd>
          <dt>Yeniden eşlenen dosyada</dt>
          <dd>
            <Deger v={null} />
          </dd>
        </dl>
        <p className="dui-card__sub">{[s.alt, s.tarih ? (fmtDate(s.tarih) ?? s.tarih) : null].filter(Boolean).join(' · ')}</p>
        {note && <NoticeCard kind="hata" title={note} />}
      </PhonePage>
    )
  return (
    <PhonePage backLabel={`${grup.ad} · ${fmtInt(acik)}`} onBack={onBack}>
      <QueryBlock query={q} what="Kayıtlar">
        {() => (
          <div className="dui-stack">
            {satirlar.map((x) => (
              <TouchRow
                key={x.id}
                primary={<Num>{x.baslik}</Num>}
                secondary={x.alt ?? undefined}
                meta={<Deger v={x.panoda} />}
                onOpen={() => setKayit(x.id)}
              />
            ))}
          </div>
        )}
      </QueryBlock>
    </PhonePage>
  )
}

// ═══ Değişiklik kaydı (yan panel + Kayıt sekmesi) ═════════════════════════════

interface Degisiklik {
  id: number
  zaman: string | null
  kim: string | null
  tur: string
  tablo: string
  kayitId: number | null
  alan: string | null
  eski: unknown
  yeni: unknown
  grup: string | null
  geriAlindi: boolean
}

function parseKayit(raw: unknown): { kayitlar: Degisiklik[]; ayri: Obj[] } {
  const o = obj(raw)
  const kayitlar = arr(o?.kayitlar).flatMap((r) => {
    const x = obj(r)
    const id = num(x?.id)
    return x && id !== null
      ? [
          {
            id,
            zaman: str(x.zaman),
            kim: str(x.kullanici),
            tur: str(x.tur) ?? '',
            tablo: str(x.tablo) ?? '',
            kayitId: num(x.kayit_id),
            alan: str(x.alan),
            eski: x.eski,
            yeni: x.yeni,
            grup: str(x.grup_id),
            geriAlindi: bool(x.geri_alindi) ?? num(x.geri_alindi) === 1,
          },
        ]
      : []
  })
  return {
    kayitlar,
    ayri: arr(o?.ayri_tutulan).flatMap((r) => (obj(r) ? [obj(r)!] : [])),
  }
}

const TUR_ETIKET: Record<string, string> = {
  duzeltme: 'Düzeltme',
  birlestirme: 'Birleştirme',
  geri_al: 'Geri alma',
}

function ozetMetni(d: Degisiklik): string {
  if (d.tur === 'birlestirme') {
    const y = obj(d.yeni)
    const n = arr(y?.birlesen).length
    return `${fmtInt(n)} kayıt → ${str(y?.kalan_ad) ?? `#${d.kayitId}`}`
  }
  if (d.alan === 'kayit') return `birleştirme kaydı #${fmtInt(obj(d.yeni)?.kayit) ?? ''} · kalan #${d.kayitId ?? ''}`
  const alan = d.alan?.startsWith('alan:') ? d.alan.slice(5) : d.alan
  return `#${d.kayitId ?? ''} · ${alan ?? ''}`
}

function useGeriAl() {
  const send = useSend()
  const invalidate = useInvalidateData()
  return async (body: { degisiklik_id?: number; grup_id?: string }) => {
    const out = await send('POST', '/api/veri-duzeltme/geri-al', { body })
    void invalidate()
    return obj(out)
  }
}

function DegisiklikKaydi({ tur }: { tur?: string }) {
  const q = useApiGet('/api/veri-duzeltme/kayit', { query: { limit: 50 } })
  const geriAl = useGeriAl()
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const liste = parseKayit(q.data).kayitlar.filter((d) => !tur || d.tur === tur || (d.tur === 'geri_al' && (tur !== 'duzeltme' || d.alan !== 'kayit')))
  // aynı grup_id'li satırlar tek karar olarak gösterilir
  const tek = liste.filter((d, i) => !d.grup || liste.findIndex((x) => x.grup === d.grup) === i).slice(0, 12)
  return (
    <Card title="Değişiklik kaydı">
      <QueryBlock query={q} what="Değişiklik kaydı">
        {() => (
          <div className="dui-stack">
            {tek.length === 0 && <p className="dui-card__sub">Henüz karar yok.</p>}
            {tek.map((d) => {
              const say = d.grup ? liste.filter((x) => x.grup === d.grup).length : 1
              return (
                <div key={d.id} className="dui-toolbar">
                  <Num>{fmtTs(d.zaman, 'utc') ?? ''}</Num>
                  <CellStack
                    primary={say > 1 ? `${TUR_ETIKET[d.tur] ?? d.tur} · ${fmtInt(say)} kayıt · grup` : ozetMetni(d)}
                    secondary={
                      <>
                        {d.tur === 'duzeltme' && say === 1 && (
                          <>
                            <Deger v={d.eski} /> → <Deger v={d.yeni} />
                            {d.kim ? ' · ' : ''}
                          </>
                        )}
                        {d.kim ?? ''}
                      </>
                    }
                  />
                  {d.tur !== 'geri_al' && !d.geriAlindi && (
                    <span className="dui-toolbar__end">
                      <Button
                        variant="ghost"
                        onClick={() =>
                          void geriAl(say > 1 && d.grup ? { grup_id: d.grup } : { degisiklik_id: d.id })
                            .then((o) =>
                              setNote({
                                ok: true,
                                text: `${fmtInt(o?.geri_alinan) ?? ''} karar geri alındı${num(o?.sonradan_degisen) ? ` · ${fmtInt(o?.sonradan_degisen)} kayıt sonradan değiştiği için dokunulmadı` : ''}`,
                              }),
                            )
                            .catch((e) => setNote({ ok: false, text: errorText(e) }))
                        }
                      >
                        Geri al
                      </Button>
                    </span>
                  )}
                </div>
              )
            })}
            {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
            <p className="dui-card__sub">Her karar kaydedilir: kim, ne zaman, eski → yeni. Geri alma da kayda girer.</p>
          </div>
        )}
      </QueryBlock>
    </Card>
  )
}

function KayitBolumu() {
  const q = useApiGet('/api/veri-duzeltme/kayit', { query: { limit: 500 } })
  const d = parseKayit(q.data)
  const send = useSend()
  const geriAl = useGeriAl()
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  return (
    <QueryBlock query={q} what="Kayıt">
      {() => (
        <div className="dui-stack">
          {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
          <FiltreliDataTable
            tablo="degisiklik_kaydi"
            label="Değişiklik kaydı"
            rows={d.kayitlar}
            rowKey={(x) => String(x.id)}
            filtrelenmez={['deger', 'eylem']}
            sayfaBoyu={20}
            columns={[
              { key: 'zaman', header: 'Zaman', sortValue: (x) => x.zaman, cell: (x) => <Num>{fmtTs(x.zaman, 'utc') ?? ''}</Num> },
              { key: 'kim', header: 'Kim', text: (x) => x.kim ?? '', cell: (x) => x.kim ?? '' },
              {
                key: 'tur',
                header: 'Tür',
                text: (x) => TUR_ETIKET[x.tur] ?? x.tur,
                cell: (x) => (
                  <>
                    {TUR_ETIKET[x.tur] ?? x.tur}
                    {x.geriAlindi && (
                      <>
                        {' '}
                        <StatusBadge kind="bos">geri alındı</StatusBadge>
                      </>
                    )}
                  </>
                ),
              },
              { key: 'kayit', header: 'Kayıt', text: (x) => ozetMetni(x), cell: (x) => ozetMetni(x) },
              {
                key: 'deger',
                header: 'Eski → yeni',
                cell: (x) =>
                  x.tur === 'geri_al' && x.alan === 'kayit' ? (
                    <span className="dui-card__sub">birleşen kayıtlar geri geldi</span>
                  ) : x.tur === 'birlestirme' ? (
                    <span className="dui-card__sub">
                      {arr(obj(x.yeni)?.birlesen)
                        .map((b) => str(obj(b)?.ad))
                        .filter(Boolean)
                        .join(', ')}
                    </span>
                  ) : (
                    <>
                      <Deger v={x.eski} /> → <Deger v={x.yeni} />
                    </>
                  ),
              },
              {
                key: 'eylem',
                header: 'Eylem',
                tur: 'durum',
                cell: (x) =>
                  x.tur !== 'geri_al' &&
                  !x.geriAlindi && (
                    <Button
                      variant="ghost"
                      onClick={() =>
                        void geriAl({ degisiklik_id: x.id })
                          .then(() => setNote({ ok: true, text: 'Geri alındı.' }))
                          .catch((e) => setNote({ ok: false, text: errorText(e) }))
                      }
                    >
                      Geri al
                    </Button>
                  ),
              },
            ]}
          />
          {d.kayitlar.length === 0 && <p className="dui-card__sub">Henüz karar yok.</p>}
          <Card title="Ayrı tutulan kümeler" sub="“Bunlar farklı” denen kümeler öneriye dönmez; buradan yeniden açılır.">
            {d.ayri.length === 0 ? (
              <p className="dui-card__sub">Yok.</p>
            ) : (
              <div className="dui-stack">
                {d.ayri.map((a) => (
                  <div key={num(a.id) ?? 0} className="dui-toolbar">
                    <CellStack
                      primary={`${str(a.varlik) === 'urun' ? 'Ürün' : 'Tedarikçi'} · ${arr(a.adlar).map(str).filter(Boolean).join(' / ')}`}
                      secondary={`${str(a.kullanici) ?? ''} · ${fmtTs(a.zaman, 'utc') ?? ''}`}
                    />
                    <span className="dui-toolbar__end">
                      <Button
                        variant="ghost"
                        onClick={() =>
                          void send('DELETE', '/api/veri-duzeltme/benzer/ayri/{ayri_id}', { path: { ayri_id: num(a.id) ?? 0 } }, [
                            '/api/veri-duzeltme/kayit',
                            '/api/veri-duzeltme/benzer',
                            '/api/veri-duzeltme/ozet',
                          ])
                            .then(() =>
                              setNote({
                                ok: true,
                                text: 'Küme yeniden öneriye açıldı.',
                              }),
                            )
                            .catch((e) => setNote({ ok: false, text: errorText(e) }))
                        }
                      >
                        Geri aç
                      </Button>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </QueryBlock>
  )
}

// ═══ Benzer adlar ═════════════════════════════════════════════════════════════

interface Varyant {
  id: number
  ad: string
  kod: string | null
  siparis: number
  harcama: number | null
  teklifGrubu: number
  benzerlik: number | null
}

interface Kume {
  imza: string
  varlik: 'tedarikci' | 'urun'
  varsayilan: number
  ad: string
  adSayisi: number
  enAz: number | null
  enCok: number | null
  engel: string | null
  ozellik: string | null
  /** Tur 15B: 'ayni_ad_farkli_kod' → ERP'nin ayrı saydığı ürünler; etiketli, varsayılan gizli */
  etiket: string | null
  gizli: boolean
  buyuk: boolean
  varyantlar: Varyant[]
}

function parseKumeler(raw: unknown): { kumeler: Kume[]; bilgi: string | null } {
  const o = obj(raw)
  const kumeler = arr(o?.kumeler).flatMap((r) => {
    const k = obj(r)
    const imza = str(k?.imza)
    const v = str(k?.varlik)
    const vs = num(k?.varsayilan_kalan)
    if (!k || !imza || (v !== 'tedarikci' && v !== 'urun') || vs === null) return []
    const varyantlar = arr(k.varyantlar).flatMap((x) => {
      const y = obj(x)
      const id = num(y?.id)
      return y && id !== null
        ? [
            {
              id,
              ad: str(y.ad) ?? `#${id}`,
              kod: str(y.kod),
              siparis: num(y.siparis) ?? 0,
              harcama: num(y.harcama_try),
              teklifGrubu: num(y.teklif_grubu) ?? 0,
              benzerlik: num(y.benzerlik),
            },
          ]
        : []
    })
    return [
      {
        imza,
        varlik: v,
        varsayilan: vs,
        ad: str(k.ad) ?? imza,
        adSayisi: num(k.ad_sayisi) ?? varyantlar.length,
        enAz: num(k.benzerlik_en_az),
        enCok: num(k.benzerlik_en_cok),
        engel: str(k.engel),
        ozellik: str(k.ozellik),
        etiket: str(k.etiket),
        gizli: bool(k.varsayilan_gizli) ?? false,
        buyuk: bool(k.buyuk) ?? false,
        varyantlar,
      } as Kume,
    ]
  })
  return { kumeler, bilgi: str(o?.bilgi) }
}

const GOSTER = 20
const KUME_SAYFA = 10 // Mesaj 38: 1366×768'de iç kaydırmasız 10 satır; "10 / N" toplamı söyler

type BenzerTur = 'tum' | 'tedarikci' | 'urun' | 'kisi'

function BenzerBolumu() {
  const t = useApiGet('/api/veri-duzeltme/benzer', {
    query: { varlik: 'tedarikci' },
  })
  const u = useApiGet('/api/veri-duzeltme/benzer', {
    query: { varlik: 'urun' },
  })
  const tk = useMemo(() => parseKumeler(t.data), [t.data])
  const uk = useMemo(() => parseKumeler(u.data), [u.data])
  const [gizliGoster, setGizliGoster] = useState(false)
  const hepsi = useMemo(() => [...tk.kumeler, ...uk.kumeler], [tk, uk])
  const gizliSayi = hepsi.filter((k) => k.gizli).length
  const tum = useMemo(() => hepsi.filter((k) => gizliGoster || !k.gizli), [hepsi, gizliGoster])
  const [secImza, setSecImza] = useState<string | null>(null)
  const [tur, setTur] = useState<BenzerTur>('tum')
  const kisiSayi = useKisiTekrarSayisi()
  const [kac, setKac] = useState(KUME_SAYFA)
  const suzulu = tum.filter((k) => tur === 'tum' || k.varlik === tur)
  const phone = useMedia(MQ_PHONE)
  const secili = tum.find((k) => k.imza === secImza) ?? (phone ? null : (tum[0] ?? null))
  const bilgi = tk.bilgi ?? uk.bilgi

  // Tür: Tedarikçi · Ürün · Kişi (Mesaj 38 — kişi tekrarları Kişi eşleme'den buraya taşındı). Sayı okunamadıysa boş, 0 değil
  const turSecimi = (
    <Segmented<BenzerTur>
      label="Küme türü"
      value={tur}
      onChange={(v) => {
        setTur(v)
        setKac(KUME_SAYFA)
      }}
      options={[
        { value: 'tum', label: `Tümü ${t.data ? (fmtInt(tum.length) ?? '') : ''}`.trim() },
        { value: 'tedarikci', label: `Tedarikçi ${t.data ? (fmtInt(tum.filter((k) => k.varlik === 'tedarikci').length) ?? '') : ''}`.trim() },
        { value: 'urun', label: `Ürün ${u.data ? (fmtInt(tum.filter((k) => k.varlik === 'urun').length) ?? '') : ''}`.trim() },
        { value: 'kisi', label: `Kişi ${kisiSayi === null ? '' : (fmtInt(kisiSayi) ?? '')}`.trim() },
      ]}
    />
  )
  const liste = (
    <div className="dui-stack">
      {gizliSayi > 0 && (
        <Checkbox
          label={`Aynı ad, farklı kod kümelerini göster (${fmtInt(gizliSayi)})`}
          hint="ERP bunları farklı ürün sayıyor; varsayılan olarak gizli"
          checked={gizliGoster}
          onChange={() => {
            setGizliGoster(!gizliGoster)
            setKac(KUME_SAYFA)
          }}
        />
      )}
      <DataTable
        label="Benzer ad kümeleri"
        rows={suzulu.slice(0, kac)}
        rowKey={(k) => k.imza}
        onOpen={(k) => setSecImza(k.imza)}
        openLabel="Kümeyi aç"
        seciliSatir={secili?.imza ?? null}
        minWidth={0}
        columns={[
          { key: 'tur', header: 'Tür', text: (k) => (k.varlik === 'urun' ? 'Ürün' : 'Tedarikçi'), cell: (k) => (k.varlik === 'urun' ? 'Ürün' : 'Tedarikçi') },
          {
            key: 'kume',
            header: 'Küme',
            text: (k) => (k.buyuk ? `${k.ad} · ${fmtInt(k.adSayisi)} ad` : k.varyantlar.slice(0, 3).map((v) => v.ad).join(' / ')),
            cell: (k) => (
              <CellStack
                primary={
                  <strong>
                    {k.buyuk
                      ? `${k.ad} · ${fmtInt(k.adSayisi)} ad`
                      : k.varyantlar
                          .slice(0, 3)
                          .map((v) => v.ad)
                          .join(' / ')}
                  </strong>
                }
                secondary={`${fmtInt(k.adSayisi)} ad${k.etiket ? ` · ${k.etiket}` : k.ozellik ? ` · ${k.ozellik}` : ''} · %${k.enAz === k.enCok ? fmtInt(k.enAz) : `${fmtInt(k.enAz)}–%${fmtInt(k.enCok)}`}${k.engel ? ' · birleştirilemez' : ''}`}
              />
            ),
          },
        ]}
      />
      {suzulu.length > kac && (
        <p className="dui-card__sub">
          {fmtInt(kac)} / {fmtInt(suzulu.length)} ·{' '}
          <EntityLink onOpen={() => setKac(kac + KUME_SAYFA)}>
            {fmtInt(Math.min(KUME_SAYFA, suzulu.length - kac))} küme daha göster
          </EntityLink>
        </p>
      )}
      <p className="dui-card__sub">
        {fmtInt(tum.length)} küme · büyük/küçük harf, boşluk ve noktalama içeri aktarmada kendiliğinden birleşir; burada yalnız gerçek yazım
        farkları.
      </p>
    </div>
  )

  if (tur === 'kisi')
    return (
      <div className="dui-stack">
        {turSecimi}
        <KisiTekrarlari />
      </div>
    )
  return (
    <div className="dui-stack">
    {turSecimi}
    <QueryBlock query={t} what="Benzer adlar">
      {() =>
        hepsi.length === 0 && !u.isLoading ? (
          <NoticeCard kind="gercek-sifir" title="Benzer ad önerisi yok">
            {bilgi}
          </NoticeCard>
        ) : phone ? (
          secili ? (
            <PhonePage backLabel={secili.ad} onBack={() => setSecImza(null)}>
              <KumeAyrinti key={secili.imza} kume={secili} bilgi={bilgi} />
            </PhonePage>
          ) : (
            liste
          )
        ) : (
          <div className="dui-sidenav-layout">
            {liste}
            <div className="dui-sidenav-layout__main">{secili && <KumeAyrinti key={secili.imza} kume={secili} bilgi={bilgi} />}</div>
          </div>
        )
      }
    </QueryBlock>
    </div>
  )
}

function KumeAyrinti({ kume, bilgi }: { kume: Kume; bilgi: string | null }) {
  const send = useSend()
  const invalidate = useInvalidateData()
  const [kalan, setKalan] = useState(kume.varsayilan)
  const [dahil, setDahil] = useState<Set<number>>(() => new Set(kume.varyantlar.map((v) => v.id)))
  const [ara, setAra] = useState('')
  const [hepsi, setHepsi] = useState(false)
  const [sonuc, setSonuc] = useState<{
    anahtar: string
    v: Obj | null
    hata: string | null
  } | null>(null)
  const [onay, setOnay] = useState(false)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const ids = useMemo(() => [...dahil].filter((i) => i !== kalan), [dahil, kalan])
  const kalanAd = kume.varyantlar.find((v) => v.id === kalan)?.ad ?? ''

  // önizleme isteği seçime bağlı: yanıt yalnız aynı seçimin anahtarıyla gösterilir (eski yanıt yeni seçime yazılmaz)
  const anahtar = `${kalan}|${ids.join(',')}`
  useEffect(() => {
    let iptal = false
    if (ids.length === 0) return
    send('POST', '/api/veri-duzeltme/benzer/onizleme', {
      body: { varlik: kume.varlik, kalan_id: kalan, ids },
    })
      .then((o) => !iptal && setSonuc({ anahtar, v: obj(o), hata: null }))
      .catch((e) => !iptal && setSonuc({ anahtar, v: null, hata: errorText(e) }))
    return () => {
      iptal = true
    }
  }, [send, kume.varlik, kalan, ids, anahtar])
  const on = sonuc?.anahtar === anahtar ? sonuc.v : null
  const onHata = sonuc?.anahtar === anahtar ? sonuc.hata : null

  const suzulu = kume.varyantlar.filter((v) => !ara || v.ad.toLocaleLowerCase('tr').includes(ara.toLocaleLowerCase('tr')))
  const gorunen = hepsi ? suzulu : suzulu.slice(0, GOSTER)
  const engel = kume.engel ?? str(on?.engel)
  const liste = obj(on?.listeler)

  async function birlestir() {
    setOnay(false)
    setBusy(true)
    setNote(null)
    try {
      const o = obj(
        await send('POST', '/api/veri-duzeltme/benzer/birlestir', { body: { varlik: kume.varlik, kalan_id: kalan, ids } }, [
          '/api/veri-duzeltme/benzer',
          '/api/veri-duzeltme/ozet',
          '/api/veri-duzeltme/kayit',
        ]),
      )
      void invalidate()
      setNote({
        ok: true,
        text: `${fmtInt(arr(o?.birlesen).length)} ad “${kalanAd}” altında birleşti. Kayıt sekmesinden tek adımda geri alınır.`,
      })
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  async function farkli() {
    setBusy(true)
    try {
      await send(
        'POST',
        '/api/veri-duzeltme/benzer/ayri',
        {
          body: { varlik: kume.varlik, ids: kume.varyantlar.map((v) => v.id) },
        },
        ['/api/veri-duzeltme/benzer', '/api/veri-duzeltme/ozet', '/api/veri-duzeltme/kayit'],
      )
      setNote({
        ok: true,
        text: 'Küme kalıcı kapatıldı. Kayıt sekmesinden geri açılır.',
      })
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  const dis = kume.varyantlar.length - dahil.size
  return (
    <div className="dui-stack">
      <Card
        title={
          <>
            {kume.ad} · {fmtInt(kume.adSayisi)} ad{' '}
            <span className="dui-card__sub">
              %{fmtInt(kume.enCok)} benzer
              {kume.etiket ? ` · ${kume.etiket}` : kume.ozellik ? ` · ${kume.ozellik}` : ''}
            </span>
          </>
        }
        right={
          kume.buyuk ? (
            <span className="dui-toolbar">
              <TextInput aria-label="Adlarda ara" placeholder="Adlarda ara" value={ara} onChange={(e) => setAra(e.target.value)} />
              <span className="dui-card__sub">
                {fmtInt(kume.adSayisi)} ad · {fmtInt(dahil.size - 1)} birleşecek · {fmtInt(dis)} dışarıda
              </span>
            </span>
          ) : undefined
        }
      >
        <DataTable
          label="Kümedeki adlar"
          rows={gorunen}
          rowKey={(v) => String(v.id)}
          seciliSatir={String(kalan)}
          columns={[
            {
              key: 'kumede',
              header: 'Kümede',
              cell: (v) => (
                <Checkbox
                  label={<span className="dui-sr">{v.ad} kümede</span>}
                  checked={dahil.has(v.id)}
                  disabled={v.id === kalan}
                  onChange={() => {
                    const n = new Set(dahil)
                    if (n.has(v.id)) n.delete(v.id)
                    else n.add(v.id)
                    setDahil(n)
                  }}
                />
              ),
            },
            {
              key: 'ad',
              header: 'Ad', info: 'Kalacak olanı seçin',
              text: (v) => v.ad,
              cell: (v) => (
                <label className="dui-check">
                  <input
                    type="radio"
                    name={`kalan-${kume.imza}`}
                    checked={v.id === kalan}
                    onChange={() => {
                      setKalan(v.id)
                      setDahil(new Set(dahil).add(v.id))
                    }}
                  />
                  <span className="dui-check__text">
                    {v.ad}
                    {v.id === kalan && <span className="dui-check__hint">kalacak</span>}
                    {!dahil.has(v.id) && <span className="dui-check__hint">kümeden çıkarıldı</span>}
                  </span>
                </label>
              ),
            },
            { key: 'kod', header: 'Kod', tur: 'kod', text: (v) => v.kod ?? '', cell: (v) => <Num>{v.kod ?? ''}</Num> },
            { key: 'siparis', header: 'Sipariş', tur: 'sayi', sortValue: (v) => v.siparis, cell: (v) => <Num>{fmtInt(v.siparis)}</Num> },
            { key: 'harcama', header: 'Harcama TL', tur: 'tutar', sortValue: (v) => v.harcama, cell: (v) => <Num>{v.harcama === null ? 'veri yok' : fmtAmount(v.harcama)}</Num> },
            { key: 'teklif', header: 'Teklif grubu', tur: 'sayi', sortValue: (v) => v.teklifGrubu, cell: (v) => <Num>{fmtInt(v.teklifGrubu)}</Num> },
            { key: 'benzerlik', header: 'Benzerlik', tur: 'sayi', sortValue: (v) => v.benzerlik, cell: (v) => <Num>%{fmtInt(v.benzerlik)}</Num> },
          ]}
        />
        {suzulu.length > gorunen.length && (
          <p className="dui-card__sub">
            {fmtInt(gorunen.length)} / {fmtInt(suzulu.length)} ·{' '}
            <EntityLink onOpen={() => setHepsi(true)}>
              {fmtInt(suzulu.length - gorunen.length)} adı daha göster
            </EntityLink>
          </p>
        )}
      </Card>

      {kume.buyuk && (
        <NoticeCard kind="kismi" title={`Büyük küme: ${fmtInt(kume.adSayisi)} ad`}>
          Nitelik farkı taşıyan adları (ör. malzeme, renk) kümeden çıkarın; yalnız işaretli adlar birleşir.
        </NoticeCard>
      )}

      {engel ? (
        <NoticeCard kind="hata" title="Birleştirilemez">
          {engel}
        </NoticeCard>
      ) : ids.length === 0 ? (
        <NoticeCard kind="bilgi" title="Birleşecek ad seçilmedi" />
      ) : onHata ? (
        <NoticeCard kind="hata" title={onHata} />
      ) : on ? (
        <Card title="Birleştirince">
          <p>
            <Num>{fmtInt(on.siparis)}</Num> sipariş, <Num>{fmtInt(on.teklif_grubu)}</Num> teklif grubu ve{' '}
            {num(on.harcama_try) !== null ? (
              <>
                <Num>{fmtAmount(on.harcama_try)}</Num> TL harcama
              </>
            ) : num(on.siparis) ? (
              'harcaması bilinmeyen (kur yok) siparişler'
            ) : (
              'harcama olmadan'
            )}{' '}
            <strong>{kalanAd}</strong> altına taşınır
            {num(on.kur_yok) ? ` (kur yok ${fmtInt(on.kur_yok)} kalem — tutara girmedi)` : ''}.
          </p>
          <p className="dui-card__sub">
            {kume.varlik === 'urun' ? `Fiyat geçmişi birleşir: ${fmtInt(on.alim_toplam)} alım. ` : ''}
            {liste && num(liste.liste)
              ? `Kayıtlı listeler: ${fmtInt(liste.liste)} listede ${fmtInt(liste.kalem)} kayıt kalana taşınır${
                  arr(liste.adlar).length
                    ? ` (${arr(liste.adlar)
                        .map((a) => `“${str(obj(a)?.ad)}”`)
                        .join(', ')})`
                    : ''
                }.`
              : 'Kayıtlı listelerde bu adlar yok.'}{' '}
            {str(on.sonraki_yukleme) ?? ''}
          </p>
          {arr(on.notlar).length > 0 && <p className="dui-card__sub">Not: {arr(on.notlar).map(str).join(' · ')}</p>}
        </Card>
      ) : (
        <p className="dui-card__sub">Etki hesaplanıyor…</p>
      )}

      <div className="dui-toolbar">
        <Button variant="primary" icon="check" disabled={busy || !!engel || ids.length === 0 || !on} onClick={() => setOnay(true)}>
          {kume.buyuk ? `${fmtInt(ids.length)} adı birleştir` : 'Birleştir'}
        </Button>
        <Button icon="x" disabled={busy} onClick={() => void farkli()}>
          {kume.buyuk ? 'Tüm kümeyi kapat: Bunlar farklı' : 'Bunlar farklı'}
        </Button>
        <span className="dui-card__sub">“Bunlar farklı” kümeyi kalıcı kapatır; Kayıt sekmesinden geri açılır.</span>
      </div>
      {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
      {bilgi && (
        <NoticeCard kind="bilgi" title="Kendiliğinden birleşen">
          {bilgi}
        </NoticeCard>
      )}
      <Dialog
        open={onay}
        title={`${fmtInt(ids.length)} ad “${kalanAd}” altında birleşsin mi?`}
        sub="Siparişler, teklifler, izleme ve kayıtlı liste kalemleri kalan kayda taşınır."
        icon="triangle-alert"
        footerNote="Kayıt sekmesinden tek adımda geri alınır."
        onClose={() => setOnay(false)}
        actions={
          <>
            <Button variant="ghost" onClick={() => setOnay(false)}>
              Vazgeç
            </Button>
            <Button variant="primary" onClick={() => void birlestir()}>
              Birleştir
            </Button>
          </>
        }
      />
    </div>
  )
}

// ═══ Anahtar çakışması (T13K; 15C) ═══════════════════════════════════════════
// Numarası temizlenince başka (daha küçük kimlikli) kayda düşen eski kayıtlar anahtarsız bırakıldı: silinmedi,
// birleştirilmedi. Salt okur: GET /api/settings/anahtar-cakisma. 0 iken satır görünmez (uyarı yoksa gürültü yok).
export function AnahtarCakismaSatiri() {
  const q = useApiGet('/api/settings/anahtar-cakisma')
  const [acik, setAcik] = useState(false)
  const o = obj(q.data)
  const toplam = num(o?.toplam)
  const uyumsuz = num(o?.uyumsuz)
  if (!o || (!toplam && !uyumsuz)) return null
  const kayitlar = arr(o.kayitlar).flatMap((x) => {
    const k = obj(x)
    return k ? [k] : []
  })
  return (
    <NoticeCard
      kind="kismi"
      title={
        toplam
          ? `Numarası çakışan ${fmtInt(toplam)} eski kayıt — anahtarsız bırakıldı`
          : `Numara anahtarı ham numarayla uyuşmayan ${fmtInt(uyumsuz)} kayıt`
      }
      action={
        <Button icon={acik ? 'chevron-up' : 'chevron-down'} onClick={() => setAcik(!acik)}>
          {acik ? 'Listeyi gizle' : 'Listeyi göster'}
        </Button>
      }
    >
      <span className="dui-card__sub">
        Numara temizlenince (boşluk, tire, baştaki sıfır) daha önce yüklenmiş başka bir kayıtla aynı çıktı. Kayıtlar silinmedi ve birleştirilmedi; numara anahtarını ilk kayıt taşır.
      </span>
      {uyumsuz ? (
        <span className="dui-card__sub" data-testid="anahtar-uyumsuz">
          {`Ayrıca ${fmtInt(uyumsuz)} kaydın numara anahtarı ham numarasıyla uyuşmuyor — uygulama yeniden açılınca düzeltilir.`}
        </span>
      ) : null}
      {acik && (
        <div data-testid="anahtar-cakisma-listesi">
          <MiniTable
            label="Anahtarsız bırakılan kayıtlar"
            head={['Tür', 'Numara', 'Firma', 'Kayıt', 'Anahtarı taşıyan kayıt']}
            turler={['metin', 'kod', 'metin', 'sayi', 'sayi']}
            rows={kayitlar.map((k) => ({
              key: `${str(k.tablo) ?? ''}-${str(k.id) ?? ''}`,
              cells: [
                str(k.tur) ?? '—',
                <Num key="n">{str(k.numara) ?? '—'}</Num>,
                [str(k.firma_kod), str(k.firma_ad)].filter(Boolean).join(' · ') || '—',
                <Num key="i">{`#${str(k.id) ?? '—'}`}</Num>,
                <Num key="s">{num(k.sahip_id) === null ? 'bulunamadı' : `#${str(k.sahip_id)}`}</Num>,
              ],
            }))}
          />
          {bool(o.kesildi) && <span className="dui-card__sub">{`İlk ${fmtInt(kayitlar.length)} kayıt gösteriliyor (toplam ${fmtInt(toplam)}).`}</span>}
        </div>
      )}
    </NoticeCard>
  )
}
