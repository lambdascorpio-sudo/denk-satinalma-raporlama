/**
 * Ayarlar · Kategoriler (mesaj3 kategoriler-1440): karar cümlesi + ağaç (kaynak, harcama, ürün, pay) + yeniden adlandırma
 * + kuralları "önce dene" / uygula. Kaynak: GET /api/categories/ · POST /suggest (kuru) · POST /apply · PUT /{id}.
 * Pano hiçbir kategoriye ad uydurmaz: kod kategorisinin adı kodun kendisidir ("ad verilmedi").
 * Tur 53 P4 (Mesaj 38 m38-kategoriler-1366): İKİ BÖLME — solda ağaç, sağda kategorisiz ürünler (GET
 * /api/categories/kategorisiz, sunucu sayfalı, toplam uçtan; tanim/KategorisizUrunler.tsx). Seçilen ürünler mevcut
 * `KategoriAta` penceresiyle atanır. Bölüm adı çerçevede (AyarFrame h1): eski DecisionHeader h1'i kalktı, karar cümlesi kalır.
 * 1024 altı: iki bölme tek sütun; "Ağaç · Kategorisiz" seçici hangisinin görüneceğini seçer (CSS dui-ayar-tanim-*).
 * Tur 18E4: kategori oluştur (POST /) · sil (DELETE /{id}, onay penceresinde ürün/alt kategori sayısı) · seçimden
 * elle atama penceresi `KategoriAta` (PUT /products — Ürünler seçim çubuğu ve ürün çekmecesi kullanır). Adlar
 * kullanıcıdan/veriden gelir; koda sabit kategori adı yok.
 */
import { useMemo, useRef, useState, type ReactNode } from 'react'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import {
  useDengesizSatir,
  Button,
  Card,
  Chip,
  CoverageMeter,
  Dialog,
  DialogPoint,
  EmptyState,
  Field,
  Icon,
  NoticeCard,
  Num,
  Segmented,
  Select,
  SentenceView,
  Skeleton,
  StatusBadge,
  TextInput,
  fmtAmount,
  fmtInt,
  fmtPct,
  type SelectOption,
  type SentencePart,
  MiniTable,
  MQ_PHONE,
  TekSatirMetin,
  useMedia,
} from '../../ui'
import { ResultNote } from '../yonetim/durum'
import { arr, num, obj, str, useInvalidateData, useSend, type Obj } from '../yonetim/istek'
import { KategorisizUrunler } from './tanim/KategorisizUrunler'

export interface KatDugum {
  id: number
  name: string
  kind: string
  nameSource: string
  products: number | null
  spend: number | null
  pct: number | null
  children: KatDugum[]
  /** yalnız bu kategoriye doğrudan bağlı ürün (alt kategoriler hariç) — silme onayındaki sayı */
  direct?: number | null
}
export interface KatAgaci {
  tree: KatDugum[]
  uncProducts: number | null
  uncSpend: number | null
  uncPct: number | null
  totalSpend: number | null
  products: number | null
  manual: number | null
  pending: number | null
  warning: string | null
  basis: Obj | null
}

function parseNode(x: unknown, depth = 0): KatDugum[] {
  const o = obj(x)
  const id = num(o?.id)
  if (!o || id === null || depth > 8) return []
  return [
    {
      id,
      name: str(o.name) ?? `#${id}`,
      kind: str(o.kind) ?? 'dis',
      nameSource: str(o.name_source) ?? 'dis',
      products: num(o.total_products),
      spend: num(o.total_spend),
      pct: num(o.total_spend_pct),
      children: arr(o.children).flatMap((c) => parseNode(c, depth + 1)),
      direct: num(o.products),
    },
  ]
}

export function parseTree(raw: unknown): KatAgaci | null {
  const o = obj(raw)
  if (!o || !Array.isArray(o.tree)) return null
  const u = obj(o.uncategorized)
  return {
    tree: arr(o.tree).flatMap((n) => parseNode(n)),
    uncProducts: num(u?.products),
    uncSpend: num(u?.spend),
    uncPct: num(u?.spend_pct),
    totalSpend: num(o.total_spend),
    products: num(o.products),
    manual: num(o.manual_assignments),
    pending: num(o.pending_changes),
    warning: str(o.keywords_warning),
    basis: obj(o.basis),
  }
}

const count = (ns: KatDugum[]): number => ns.reduce((s, n) => s + 1 + count(n.children), 0)

/** Ağaç sayfa boyu: üst düzey kategori sayısı (açık alt kategoriler üstlerinin sayfasında kalır) */
export const AGAC_BOYUT = 25

/** Üst düzey sayfalama: geçerli sayfa (silmeden sonra son sayfa küçülürse kenetlenir) + "94 üst kategori · 1–25" sayacı */
export function agacSayfasi(ustSayisi: number, istenen: number, boyut = AGAC_BOYUT): { sayfa: number; son: number; bas: number; bit: number; sayac: string } {
  const son = Math.max(1, Math.ceil(ustSayisi / boyut))
  const sayfa = Math.min(Math.max(1, istenen), son)
  const bas = ustSayisi === 0 ? 0 : (sayfa - 1) * boyut + 1
  const bit = Math.min(ustSayisi, sayfa * boyut)
  return { sayfa, son, bas, bit, sayac: `${fmtInt(ustSayisi)} üst kategori · ${fmtInt(bas)}–${fmtInt(bit)}` }
}

/** Ağaç → seçenek listesi (girinti ile hiyerarşi). Adlar sunucudan; koda sabit ad yok. */
export function kategoriSecenekleri(t: KatAgaci | null): SelectOption[] {
  const out: SelectOption[] = []
  ;(function walk(ns: KatDugum[], d: number) {
    for (const n of ns) {
      out.push({ value: String(n.id), label: `${'  '.repeat(d)}${n.name}` })
      walk(n.children, d + 1)
    }
  })(t?.tree ?? [], 0)
  return out
}

/** Silme onayının metinleri (sayılar ağaçtan; kural kaynaklı kategori yeniden oluşabilir). */
export function silmeOnayMetni(n: KatDugum, ustAd: string | null): { urun: string; alt: string | null; kural: string | null } {
  const d = n.direct ?? null
  return {
    urun:
      d === null
        ? 'Doğrudan ürün sayısı alınamadı; bu kategorideki ürünler kategorisiz’e düşer.'
        : d > 0
          ? `${fmtInt(d)} ürün kategorisiz’e düşer (elle atanmışların kilidi de kalkar).`
          : 'Bu kategoride doğrudan ürün yok.',
    alt:
      n.children.length > 0
        ? `${fmtInt(n.children.length)} alt kategori ${ustAd ? `“${ustAd}” altına` : 'üst düzeye'} taşınır; onların ürünleri yerinde kalır.`
        : null,
    kural: n.kind !== 'dis' ? 'Bu kategori kurallardan geldi: “Kuralları uygula” yeniden çalışırsa veriden yeniden oluşabilir.' : null,
  }
}

const KAYNAK: Record<string, { label: string; icon: 'database' | 'layers' | 'tag' | 'link' }> = {
  veri: { label: 'veri sütunu', icon: 'database' },
  'kod-oneki': { label: 'kod hiyerarşisi', icon: 'layers' },
  'anahtar-kelime': { label: 'anahtar kelime', icon: 'tag' },
  dis: { label: 'dışarıdan', icon: 'link' },
}

export function buildKategoriSentence(t: KatAgaci): SentencePart[] {
  const n = count(t.tree)
  const unnamed = (function f(ns: KatDugum[]): number {
    return ns.reduce((s, x) => s + (x.nameSource === 'kod' ? 1 : 0) + f(x.children), 0)
  })(t.tree)
  const covered = t.uncPct === null ? null : 100 - t.uncPct
  const parts: SentencePart[] = []
  if (n === 0) {
    parts.push('Henüz kategori yok')
    if (t.uncProducts !== null)
      parts.push(
        '; ',
        {
          text: `${fmtInt(t.uncProducts)} ürün`,
          mono: true,
          tone: 'uyari',
          title: 'Kategorisiz',
          detail: `Harcaması ${fmtAmount(t.uncSpend) ?? 'veri yok'}.`,
        },
        ' kategorisiz',
      )
    if (t.pending)
      parts.push(
        '. Kurallar uygulanırsa ',
        {
          text: `${fmtInt(t.pending)} ürün`,
          mono: true,
          title: 'Bekleyen değişiklik',
          detail: 'Sunucunun kural planına göre kategori alacak ürün sayısı; ayrıntı için “Önce dene”.',
        },
        ' kategori alır',
      )
    parts.push('.')
    return parts
  }
  if (covered === null) parts.push('Harcama toplamı yok; kapsam ölçülemedi')
  else
    parts.push(
      'Harcamanın ',
      {
        text: fmtPct(covered) ?? '',
        mono: true,
        title: 'Kategorili harcama',
        detail: 'Kategorisi olan ürünlerin harcaması / toplam (bilinmeyen ürünlü kalemler kategorisiz sayılır).',
      },
      `’i ${fmtInt(n)} kategoride`,
    )
  if (unnamed > 0)
    parts.push(
      '; ',
      {
        text: `${fmtInt(unnamed)}’inin henüz adı yok`,
        tone: 'uyari',
        title: 'Ad verilmedi',
        detail: 'Kod hiyerarşisinden gelen kategori adı kodun kendisidir; pano ad uydurmaz.',
      },
      ', kodla görünüyor',
    )
  if (t.uncProducts !== null)
    parts.push(
      '. ',
      {
        text: `${fmtInt(t.uncProducts)} ürün`,
        mono: true,
        tone: t.uncProducts > 0 ? 'uyari' : 'notr',
        title: 'Kategorisiz',
        detail: `Harcaması ${fmtAmount(t.uncSpend) ?? 'veri yok'}.`,
      },
      ' kategorisiz',
    )
  parts.push('.')
  return parts
}

export function KategorilerBolumu() {
  const q = useApiGet('/api/categories/')
  // Tur 83: telefonda karar çubuğu tek satır — "Yeni kategori" ikon düğme (ad aria-label'da), alt satıra yetim düşmez
  const telefon = useMedia(MQ_PHONE)
  const t = useMemo(() => parseTree(q.data), [q.data])
  const send = useSend()
  const invalidate = useInvalidateData()
  const [open, setOpen] = useState<Set<number>>(() => new Set())
  const [edit, setEdit] = useState<{ id: number; name: string } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const [deneme, setDeneme] = useState<Obj | null>(null)
  const [uygulaOnay, setUygulaOnay] = useState(false)
  const [silinecek, setSilinecek] = useState<{ n: KatDugum; ustAd: string | null } | null>(null)
  const [yeni, setYeni] = useState<{ ad: string; ust: string } | null>(null)
  const [ataIds, setAtaIds] = useState<number[] | null>(null)
  const [bolme, setBolme] = useState<'agac' | 'kategorisiz'>('agac')
  // Tur 63-D: ağaç ile kategorisiz liste yan yana doğal boyda dengesizse bölmeler alt alta (kısa bölme uzatılmaz)
  const bolmeRef = useRef<HTMLDivElement>(null)
  const bolmeYigin = useDengesizSatir(bolmeRef)
  const [agacSayfaNo, setAgacSayfaNo] = useState(1)
  const ustAdi = useMemo(() => {
    const m = new Map<number, string | null>()
    ;(function walk(ns: KatDugum[], ust: string | null) {
      for (const n of ns) {
        m.set(n.id, ust)
        walk(n.children, n.name)
      }
    })(t?.tree ?? [], null)
    return m
  }, [t])

  async function run(what: string, fn: () => Promise<void>) {
    setBusy(what)
    setNote(null)
    try {
      await fn()
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(null)
    }
  }

  const ust = t?.tree ?? []
  const ag = agacSayfasi(ust.length, agacSayfaNo)
  const rows: { n: KatDugum; depth: number }[] = []
  ;(function walk(ns: KatDugum[], depth: number) {
    for (const n of ns) {
      rows.push({ n, depth })
      if (open.has(n.id)) walk(n.children, depth + 1)
    }
  })(ust.slice((ag.sayfa - 1) * AGAC_BOYUT, ag.sayfa * AGAC_BOYUT), 0)

  return (
    <div className="dui-stack">
      <div className="dui-ayar-tanim-karar" data-testid="kategori-karar">
        {q.isPending ? (
          <Skeleton layout="cumle" label="Kategoriler yükleniyor" />
        ) : q.isError ? (
          <NoticeCard kind="hata" title="Kategoriler alınamadı" action={<Button onClick={() => void q.refetch()}>Tekrar dene</Button>}>
            {errorText(q.error)}
          </NoticeCard>
        ) : !t ? (
          <NoticeCard kind="hata" title="Sunucu kategori ağacını tanınmayan biçimde gönderdi" />
        ) : (
          <>
            <div data-testid="karar-cumlesi">
              <SentenceView parts={buildKategoriSentence(t)} />
            </div>
            <TekSatirMetin className="dui-card__sub" baslik="Kural önceliği">
              Kural önceliği: elle atama → veri sütunu (malzeme grubu) → ürün kodu hiyerarşisi → anahtar kelime (tanımlıysa). Ad bir kez verilir; kod yanında kalır.
            </TekSatirMetin>
          </>
        )}
        <div className="dui-toolbar">
          <Button
            icon="eye"
            disabled={busy !== null}
            onClick={() =>
              void run('dene', async () => {
                setDeneme(obj(await send('POST', '/api/categories/suggest')))
              })
            }
          >
            Önce dene
          </Button>
          <Button variant="primary" disabled={busy !== null || !t} onClick={() => setUygulaOnay(true)}>
            Kuralları uygula
          </Button>
          <Button icon="plus" label={telefon ? 'Yeni kategori' : undefined} disabled={busy !== null || !t} onClick={() => setYeni({ ad: '', ust: '' })} data-testid="kategori-yeni">
            {telefon ? undefined : 'Yeni kategori'}
          </Button>
        </div>
      </div>
      {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
      {t?.warning && <NoticeCard kind="kismi" title={t.warning} />}
      {deneme && <DenemeOzeti d={deneme} onClose={() => setDeneme(null)} />}
      {t && (
        <div ref={bolmeRef} className={bolmeYigin ? 'dui-ayar-tanim-bolme dui-yigin' : 'dui-ayar-tanim-bolme'} data-bolme={bolme}>
          <span className="dui-ayar-tanim-bolme__sec">
            <Segmented
              label="Kategoriler bölmesi"
              value={bolme}
              options={[
                { value: 'agac', label: 'Ağaç' },
                { value: 'kategorisiz', label: 'Kategorisiz' },
              ]}
              onChange={setBolme}
            />
          </span>
          <section className="dui-ayar-tanim-bolme__pane dui-ayar-tanim-bolme__pane--agac" aria-labelledby="kategori-agac-baslik">
          <h2 className="dui-ayar-tanim-bolme__baslik" id="kategori-agac-baslik">
            Ağaç
          </h2>
          {t.tree.length === 0 ? (
            <EmptyState kind="veri-yok" title="Henüz kategori yok">
              Ürün grubu sütunu yükleyin ya da “Kuralları uygula” ile ürün kodu hiyerarşisinden kurun.
            </EmptyState>
          ) : (
            <>
            <div className="dui-ayar-kategori-agaci">
              <MiniTable
                tabloAdi="Kategori ağacı"
                label="Kategori ağacı"
                head={['Kategori', 'Kaynak', 'Harcama', 'Ürün', 'Pay']}
                turler={['metin', 'metin', 'tutar', 'sayi', 'metin']}
                rows={[
                  ...rows.map(({ n, depth }) => ({
                    key: String(n.id),
                    cells: [
                      // girinti derinlikten (ad hücresinin kendi kabında); tek satır + üç nokta app.css .dui-ayar-kategori-agaci
                      <Girinti key="ad" derinlik={depth}>
                      <span className="dui-ayar-kategori-agaci__ad">
                        <span className="dui-toolbar">
                          {n.children.length > 0 ? (
                            <Button
                              variant="ghost"
                              icon={open.has(n.id) ? 'chevron-down' : 'chevron-right'}
                              label={open.has(n.id) ? `${n.name} alt kategorilerini gizle` : `${n.name} alt kategorilerini göster`}
                              aria-expanded={open.has(n.id)}
                              onClick={() => {
                                const s = new Set(open)
                                if (s.has(n.id)) s.delete(n.id)
                                else s.add(n.id)
                                setOpen(s)
                              }}
                            />
                          ) : null}
                          {edit?.id === n.id ? (
                            <form
                              className="dui-toolbar"
                              onSubmit={(e) => {
                                e.preventDefault()
                                void run('ad', async () => {
                                  await send(
                                    'PUT',
                                    '/api/categories/{category_id}',
                                    {
                                      path: { category_id: n.id },
                                      body: { name: edit.name },
                                    },
                                    ['/api/categories/'],
                                  )
                                  void invalidate()
                                  setEdit(null)
                                  setNote({
                                    ok: true,
                                    text: 'Kategori adı kaydedildi',
                                  })
                                })
                              }}
                            >
                              <TextInput
                                aria-label={`${n.name} yeni adı`}
                                value={edit.name}
                                maxLength={120}
                                onChange={(e) => setEdit({ id: n.id, name: e.target.value })}
                                autoFocus
                              />
                              <Button type="submit" icon="enter" label="Adı kaydet" disabled={!edit.name.trim() || busy !== null} />
                              <Button variant="ghost" icon="x" label="Vazgeç" onClick={() => setEdit(null)} />
                            </form>
                          ) : (
                            <>
                              <span className="dui-ayar-kategori-agaci__metin" title={n.nameSource === 'kod' ? `${n.name} · ad verilmedi` : n.name}>
                                {n.nameSource === 'kod' ? (
                                  <>
                                    <Num>{n.name}</Num> <span className="dui-card__sub">ad verilmedi</span>
                                  </>
                                ) : (
                                  <strong>{n.name}</strong>
                                )}
                              </span>
                              <Button
                                variant="ghost"
                                icon="tag"
                                label={`${n.name} adını değiştir`}
                                onClick={() =>
                                  setEdit({
                                    id: n.id,
                                    name: n.nameSource === 'kod' ? '' : n.name,
                                  })
                                }
                              />
                              <Button
                                variant="ghost"
                                icon="x"
                                label={`${n.name} kategorisini sil`}
                                disabled={busy !== null}
                                onClick={() => setSilinecek({ n, ustAd: ustAdi.get(n.id) ?? null })}
                              />
                            </>
                          )}
                        </span>
                      </span>
                      </Girinti>,
                      n.nameSource === 'elle' ? (
                        <Chip key="k" icon="tag" label="elle" />
                      ) : (
                        <Chip key="k" icon={(KAYNAK[n.kind] ?? KAYNAK.dis!).icon} label={(KAYNAK[n.kind] ?? KAYNAK.dis!).label} />
                      ),
                      <Num key="h">{fmtAmount(n.spend) ?? '—'}</Num>,
                      <Num key="u">{fmtInt(n.products) ?? '—'}</Num>,
                      <CoverageMeter key="p" pct={n.pct} fullAt={101} label={`${n.name} harcama payı`} />,
                    ],
                  })),
                  {
                    key: 'kategorisiz',
                    uyari: true,
                    cells: [
                      <span key="ad" className="dui-toolbar">
                        <Icon name="circle-dashed" /> Kategorisiz
                      </span>,
                      <span key="k" className="dui-card__sub">kural tutmadı</span>,
                      <Num key="h">{fmtAmount(t.uncSpend) ?? '—'}</Num>,
                      <Num key="u">{fmtInt(t.uncProducts) ?? '—'}</Num>,
                      <CoverageMeter key="p" pct={t.uncPct} fullAt={101} label="Kategorisiz harcama payı" />,
                    ],
                  },
                ]}
              />
            </div>
            <nav className="dui-ayar-tanim-arac" aria-label="Kategori ağacı sayfaları">
              <span className="dui-num" data-testid="kategori-agac-aralik">
                {ag.sayac}
              </span>
              {ag.son > 1 && (
                <>
                  <Button variant="ghost" icon="chevron-left" disabled={ag.sayfa <= 1} onClick={() => setAgacSayfaNo(ag.sayfa - 1)}>
                    Önceki
                  </Button>
                  <Button variant="ghost" icon="chevron-right" disabled={ag.sayfa >= ag.son} onClick={() => setAgacSayfaNo(ag.sayfa + 1)}>
                    Sonraki
                  </Button>
                </>
              )}
            </nav>
            </>
          )}
          <dl className="dui-kv">
            <dt>Elle atanmış ürün</dt>
            <dd className="dui-num">{fmtInt(t.manual) ?? '—'}</dd>
            <dt>Uygulama bekleyen değişiklik</dt>
            <dd className="dui-num">{t.pending ? <StatusBadge kind="uyari">{fmtInt(t.pending)}</StatusBadge> : (fmtInt(t.pending) ?? '—')}</dd>
            <dt>Toplam ürün</dt>
            <dd className="dui-num">{fmtInt(t.products) ?? '—'}</dd>
            <dt>Tutarı eksik kalem</dt>
            <dd className="dui-num">{fmtInt(num(t.basis?.missing_amount_items)) ?? '—'}</dd>
          </dl>
          </section>
          <KategorisizUrunler onAta={setAtaIds} />
        </div>
      )}
      <KategoriAta open={ataIds !== null} ids={ataIds ?? []} onClose={() => setAtaIds(null)} />
      <Dialog
        open={uygulaOnay}
        icon="layers"
        title="Kategori kuralları uygulansın mı?"
        sub={t?.pending !== null && t?.pending !== undefined ? `${fmtInt(t.pending)} ürün değişecek` : undefined}
        onClose={() => setUygulaOnay(false)}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button data-autofocus onClick={() => setUygulaOnay(false)}>
              Vazgeç
            </Button>
            <Button
              variant="primary"
              disabled={busy !== null}
              onClick={() => {
                setUygulaOnay(false)
                void run('uygula', async () => {
                  const out = obj(await send('POST', '/api/categories/apply', {}, ['/api/categories/']))
                  void invalidate()
                  setNote({
                    ok: true,
                    text: `Uygulandı: ${fmtInt(num(out?.products_changed)) ?? '—'} ürün değişti, ${fmtInt(num(out?.categories_created)) ?? '—'} kategori oluştu`,
                  })
                })
              }}
            >
              Uygula
            </Button>
          </>
        }
      >
        <DialogPoint icon="check" tone="iyi">
          Elle atanmış ve dışarıdan atanmış ürünlere dokunulmaz.
        </DialogPoint>
        <DialogPoint icon="info">Değişecek ürünleri önce görmek için “Önce dene”yi kullanın.</DialogPoint>
      </Dialog>
      <Dialog
        open={silinecek !== null}
        icon="triangle-alert"
        title="Kategori silinsin mi?"
        sub={silinecek?.n.name}
        onClose={() => setSilinecek(null)}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button data-autofocus onClick={() => setSilinecek(null)}>
              Vazgeç
            </Button>
            <Button
              disabled={busy !== null}
              data-testid="kategori-sil-onay"
              onClick={() => {
                const hedef = silinecek?.n
                setSilinecek(null)
                if (!hedef) return
                void run('sil', async () => {
                  const out = obj(await send('DELETE', '/api/categories/{category_id}', { path: { category_id: hedef.id } }, ['/api/categories/']))
                  void invalidate()
                  setNote({ ok: true, text: `“${hedef.name}” silindi: ${fmtInt(num(out?.kategorisiz_kalan_urun)) ?? '—'} ürün kategorisiz’e düştü` })
                })
              }}
            >
              Kategoriyi sil
            </Button>
          </>
        }
      >
        {silinecek && <SilmeNoktalari m={silmeOnayMetni(silinecek.n, silinecek.ustAd)} />}
      </Dialog>
      <Dialog
        open={yeni !== null}
        icon="plus"
        title="Yeni kategori"
        onClose={() => setYeni(null)}
        actions={
          <>
            <Button onClick={() => setYeni(null)}>Vazgeç</Button>
            <Button
              variant="primary"
              disabled={busy !== null || !yeni?.ad.trim()}
              data-testid="kategori-olustur"
              onClick={() => {
                const y = yeni
                if (!y) return
                void run('yeni', async () => {
                  await send('POST', '/api/categories/', { body: { name: y.ad.trim(), parent_id: y.ust ? Number(y.ust) : null } }, ['/api/categories/'])
                  setYeni(null)
                  setNote({ ok: true, text: `“${y.ad.trim()}” kategorisi oluşturuldu` })
                })
              }}
            >
              Oluştur
            </Button>
          </>
        }
      >
        {yeni && (
          <>
            <Field label="Kategori adı">
              <TextInput value={yeni.ad} maxLength={120} data-autofocus data-testid="kategori-adi" onChange={(e) => setYeni({ ...yeni, ad: e.currentTarget.value })} />
            </Field>
            <Field label="Üst kategori">
              <Select
                aria-label="Üst kategori"
                value={yeni.ust}
                options={[{ value: '', label: 'Üst düzey (üst kategori yok)' }, ...kategoriSecenekleri(t)]}
                onChange={(e) => setYeni({ ...yeni, ust: e.currentTarget.value })}
              />
            </Field>
            <DialogPoint icon="info">Elle oluşturulan kategoriye kurallar dokunmaz; ürünleri Ürünler’de seçip “Kategori ata” ile ekleyin.</DialogPoint>
            {note && !note.ok && <ResultNote ok={false}>{note.text}</ResultNote>}
          </>
        )}
      </Dialog>
    </div>
  )
}

function SilmeNoktalari({ m }: { m: ReturnType<typeof silmeOnayMetni> }) {
  return (
    <>
      <DialogPoint icon="triangle-alert" tone="uyari">
        {m.urun}
      </DialogPoint>
      {m.alt && <DialogPoint icon="layers">{m.alt}</DialogPoint>}
      {m.kural && <DialogPoint icon="info">{m.kural}</DialogPoint>}
      <DialogPoint icon="circle-x" tone="uyari">
        <strong>Bu işlem geri alınamaz;</strong> geri dönüş yalnız alınan yedekten olur.
      </DialogPoint>
    </>
  )
}

/**
 * Seçilen ürün(ler)e elle kategori atama penceresi (Tur 18E4) — Ürünler seçim çubuğu ve ürün çekmecesi kullanır.
 * Yalnız yönetici çağırır (sunucu da require_admin). Elle atama kural uygulamasının dışında kalır.
 */
export function KategoriAta({ open, ids, onClose }: { open: boolean; ids: readonly (string | number)[]; onClose: () => void }) {
  const q = useApiGet('/api/categories/', undefined, { enabled: open })
  const t = useMemo(() => parseTree(q.data), [q.data])
  const send = useSend()
  const invalidate = useInvalidateData()
  const [hedef, setHedef] = useState('')
  const [busy, setBusy] = useState(false)
  const [hata, setHata] = useState<string | null>(null)
  const [sonuc, setSonuc] = useState<string | null>(null)
  const kapat = () => {
    setHedef('')
    setHata(null)
    setSonuc(null)
    onClose()
  }
  const n = ids.length
  async function ata() {
    setBusy(true)
    setHata(null)
    try {
      const cid = hedef === 'yok' ? null : Number(hedef)
      const out = obj(await send('PUT', '/api/categories/products', { body: { product_ids: ids.map(Number), category_id: cid } }, ['/api/categories/']))
      void invalidate()
      const bulunamayan = num(out?.bulunamayan) ?? 0
      setSonuc(`${fmtInt(num(out?.atanan)) ?? '—'} ürün ${cid === null ? 'kategorisiz olarak kilitlendi' : 'atandı'}${bulunamayan > 0 ? `; ${fmtInt(bulunamayan)} ürün bulunamadı` : ''}.`)
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog
      open={open}
      icon="tag"
      title="Kategori ata"
      sub={`${fmtInt(n)} ürün`}
      onClose={kapat}
      actions={
        sonuc ? (
          <Button variant="primary" onClick={kapat}>
            Tamam
          </Button>
        ) : (
          <>
            <Button onClick={kapat}>Vazgeç</Button>
            <Button variant="primary" disabled={busy || !hedef || n === 0} onClick={() => void ata()} data-testid="kategori-ata-onay">
              {busy ? 'Atanıyor…' : 'Ata'}
            </Button>
          </>
        )
      }
    >
      {sonuc ? (
        <DialogPoint icon="check" tone="iyi">
          {sonuc}
        </DialogPoint>
      ) : q.isPending ? (
        <Skeleton layout="satirlar" satir={3} label="Kategoriler yükleniyor" />
      ) : q.isError || !t ? (
        <NoticeCard kind="hata" title="Kategoriler alınamadı">
          {q.isError ? errorText(q.error) : 'Sunucu kategori ağacını tanınmayan biçimde gönderdi'}
        </NoticeCard>
      ) : (
        <>
          <Field label="Kategori">
            <Select
              aria-label="Atanacak kategori"
              value={hedef}
              data-testid="kategori-ata-secim"
              options={[{ value: '', label: 'Kategori seçin', disabled: true }, ...kategoriSecenekleri(t), { value: 'yok', label: 'Kategorisiz (elle kilitli)' }]}
              onChange={(e) => setHedef(e.currentTarget.value)}
            />
          </Field>
          {t.tree.length === 0 && <span className="dui-card__sub">Henüz kategori yok; Ayarlar › Kategoriler’den oluşturun.</span>}
          <DialogPoint icon="info">
            {fmtInt(n)} ürün seçilen kategoriye elle atanır; “Kuralları uygula” bu ürünlere dokunmaz.
          </DialogPoint>
          <DialogPoint icon="triangle-alert" tone="uyari">
            Önceki kategori saklanmaz; geri dönmek için ürünleri yeniden atamak gerekir.
          </DialogPoint>
          {hata && (
            <NoticeCard kind="hata" title="Atanamadı">
              {hata}
            </NoticeCard>
          )}
        </>
      )}
    </Dialog>
  )
}

function DenemeOzeti({ d, onClose }: { d: Obj; onClose: () => void }) {
  const cov = obj(d.coverage)
  const unc = obj(d.uncategorized)
  const cc = obj(d.category_count)
  return (
    <Card
      title={
        <>
          <Icon name="eye" /> Önce dene · hiçbir şey değişmedi
        </>
      }
      right={<Button variant="ghost" icon="x" label="Deneme sonucunu kapat" onClick={onClose} />}
      gap="tight"
    >
      <dl className="dui-kv">
        <dt>Değişecek ürün</dt>
        <dd className="dui-num">{fmtInt(num(d.would_change)) ?? '—'}</dd>
        <dt>Kategoriye girecek harcama</dt>
        <dd className="dui-num">{fmtPct(num(cov?.spend_pct)) ?? 'veri yok'}</dd>
        <dt>Kategorisiz kalacak ürün</dt>
        <dd className="dui-num">{fmtInt(num(unc?.products)) ?? '—'}</dd>
        <dt>Kategori (üst / alt)</dt>
        <dd className="dui-num">
          {fmtInt(num(cc?.top_level)) ?? '—'} / {fmtInt(num(cc?.sub)) ?? '—'}
        </dd>
      </dl>
      {arr(d.categories).length === 0 && <span className="dui-card__sub">Kurallar hiçbir kategori önermedi.</span>}
    </Card>
  )
}

/** Ağaç girintisi (Tur 61-A, K12): derinlik başına bir iç içe kap — satır içi stil yok; girinti adımı app.css'te */
function Girinti({ derinlik, children }: { derinlik: number; children: ReactNode }) {
  return derinlik > 0 ? (
    <span className="dui-ayar-kategori-agaci__girinti">
      <Girinti derinlik={derinlik - 1}>{children}</Girinti>
    </span>
  ) : (
    <>{children}</>
  )
}
