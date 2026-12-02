/**
 * Yükleme geçmişi + yeniden eşleme + uygulamadan önce fark (mesaj11b: m11b-gecmis, m11b-fark-1440/1280/ek · T11F).
 * Yalnız yönetici (sayfa RequireAdmin + sunucu require_admin).
 * - Liste: yalnız UYGULANMIŞ yüklemeler (tasarım kuralı "denenip uygulanmayan geçmişe girmez"); süzgeçler istemcide,
 *   yüklenen son kayıtlar üzerinde (GET /api/import/runs süzgeç parametresi almıyor) — kapsam açıkça yazılır.
 * - Yeniden eşle: içe aktarma sihirbazının sürükle-bırak panosu (EslemePanosu) AYNI dosyanın başlıklarıyla ve kayıtlı
 *   eşlemesiyle açılır; pano bileşeni çağırandan gelir (kopyalanmaz).
 * - Fark: POST …/yeniden-esle dry_run=true; sayılar yalnız sunucudan, eksikse "bilgi yok".
 */
import { ayarYolu } from '../ayarlar/yonlendirme'
import { useMemo, useRef, useState, type ReactNode } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router'
import { apiGet } from '../../api/client'
import { useApiGet } from '../../api/query'
import { useSayfaCekmecesi } from '../../drawer/cekmeceYoneticisi'
import { useDrawerStack } from '../../drawer/drawerState'
import {
  Button,
  Card,
  ChangeHeader,
  ChangeTable,
  ChangeTotals,
  Chip,
  HatchPanel,
  Icon,
  LinkButton,
  EmptyState,
  NoticeCard,
  Num,
  Select,
  Stepper,
  ValueShift,
  HBar,
  MetricStrip,
  NoData,
  OverflowTabs,
  SectionHead,
  SekmeDizini,
  SourceLine,
  TotalList,
  EntityLink,
  fmtDate,
  fmtInt,
  type ChangeGroup,
  type ChangeRow,
  type Column,
  type StripItem,
  TonDeger,
  MiniTable,
} from '../../ui'
import type { Pano } from '../IceriAktarPage'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { SendError, fmtTs, useInvalidateData, useSend } from '../yonetim/istek'
import { SIPARIS_ALAN_ACAR, alanEtiketi, guncelTur, kaynakEtiketi, modEtiketi, turEtiketi } from './etiketler'
import {
  degisenEsleme,
  eslenenAlan,
  hucre,
  parseAnahtar,
  parseFark,
  parseGecmis,
  parseRunDetay,
  serbestAd,
  sutunAdi,
  yenidenHesaplanacak,
  type AnahtarDegisimi,
  type Fark,
  type FarkAlan,
  type GecmisKayit,
  type RunDetay,
} from './gecmis'
import { invertMapping, parseSonuc, toMapping, type Onizleme, type Sonuc, type VeriTuru } from './veri'
import { parseKapi, type Kapi } from './akilli'
import { KapiKarti } from './AkilliParcalar'
import type { PaketOrnek } from './izgaraKurallari'

/** Sihirbazın eşleme panosu — IceriAktarPage verir (aynı bileşen, kopya değil). */
export type PanoRender = (p: { pre: Onizleme; type: VeriTuru; pano: Pano; onPano: (p: Pano) => void; sablonAdi: string | null; yeniden?: boolean; paketOrnek?: PaketOrnek[] }) => ReactNode

const ADET = 200
const TARIH: { value: string; label: string; gun: number | null }[] = [
  { value: '90', label: 'Son 90 gün', gun: 90 },
  { value: '30', label: 'Son 30 gün', gun: 30 },
  { value: '7', label: 'Son 7 gün', gun: 7 },
  { value: 'tum', label: 'Tümü', gun: null },
]

/** "12.09.2026 15:31" → kısa "12.09 15:31" (yıl ipucunda). */
const kisaTs = (ts: string | null) => {
  const t = fmtTs(ts)
  return { kisa: t ? t.replace(/\.(\d{4})/, '') : '—', tam: t ?? undefined }
}
const tsZaman = (ts: string | null) => {
  if (!ts) return null
  const d = new Date(ts.includes('T') ? ts : ts.replace(' ', 'T'))
  return Number.isNaN(d.getTime()) ? null : d.getTime()
}
const dosyaEtiketi = (k: GecmisKayit) => (k.oncekiId !== null ? (k.kaynakAd ?? '—') : kaynakEtiketi(k.kaynakTur, k.kaynakAd))

export function YuklemeGecmisi({ types, pano, onYeniYukleme }: { types: VeriTuru[]; pano: PanoRender; onYeniYukleme: () => void }) {
  const [sp, setSp] = useSearchParams()
  const acik = Number(sp.get('yukleme')) || null
  const q = useApiGet('/api/import/runs', { query: { sayfa: 1, adet: ADET } })
  const r = useMemo(() => parseGecmis(q.data), [q.data])
  const [tur, setTur] = useState('')
  const [kullanici, setKullanici] = useState('')
  const [tarih, setTarih] = useState('tum')
  const [yeniden, setYeniden] = useState<RunDetay | null>(null)
  const [not, setNot] = useState<string | null>(null)
  const invalidate = useInvalidateData()
  const [simdi] = useState(() => Date.now())

  const uygulanan = useMemo(() => r.kayitlar.filter((k) => !k.dryRun), [r])
  const deneme = r.kayitlar.length - uygulanan.length
  /** kayıt → onu yeniden eşleyen (en yeni) uygulanmış kayıt */
  const halef = useMemo(() => {
    const m = new Map<number, number>()
    for (const k of uygulanan) if (k.oncekiId !== null && !m.has(k.oncekiId)) m.set(k.oncekiId, k.id)
    return m
  }, [uygulanan])
  const gun = TARIH.find((t) => t.value === tarih)?.gun ?? null
  const gorunen = uygulanan.filter((k) => {
    if (tur && guncelTur(k.dataType) !== tur) return false
    if (kullanici && (k.kullanici ?? '') !== kullanici) return false
    if (gun !== null) {
      const z = tsZaman(k.ts)
      if (z === null || simdi - z > gun * 86400000) return false
    }
    return true
  })
  const turler = [...new Set(uygulanan.map((k) => guncelTur(k.dataType)))]
  const kullanicilar = [...new Set(uygulanan.map((k) => k.kullanici ?? ''))].filter(Boolean)
  const kesik = r.toplam !== null && r.toplam > r.kayitlar.length

  function ac(id: number | null) {
    const n = new URLSearchParams(sp)
    if (id === null) n.delete('yukleme')
    else n.set('yukleme', String(id))
    setSp(n, { replace: true })
  }

  if (yeniden) {
    return (
      <YenidenEsleme
        run={yeniden}
        types={types}
        pano={pano}
        onKapat={() => setYeniden(null)}
        onYeniYukleme={() => {
          setYeniden(null)
          onYeniYukleme()
        }}
        onUygulandi={(yeniId, yedek) => {
          setYeniden(null)
          void invalidate()
          setNot(`Yeniden eşleme uygulandı${yeniId !== null ? ` — geçmişe #${yeniId} eklendi` : ''}${yedek ? ` · yedek: ${yedek}` : ''}.`)
          ac(yeniId)
        }}
      />
    )
  }

  return (
    <section className="dui-stack" aria-label="Yükleme geçmişi">
      {not && <ResultNote ok>{not}</ResultNote>}
      <div className="dui-filterline">
        <Select
          aria-label="Tür"
          value={tur}
          onChange={(e) => setTur(e.target.value)}
          options={[{ value: '', label: 'Tür: Tümü' }, ...turler.map((t) => ({ value: t, label: turEtiketi(t, types) }))]}
        />
        <Select
          aria-label="Kullanıcı"
          value={kullanici}
          onChange={(e) => setKullanici(e.target.value)}
          options={[{ value: '', label: 'Kullanıcı: Tümü' }, ...kullanicilar.map((u) => ({ value: u, label: u }))]}
        />
        <Select aria-label="Tarih" value={tarih} onChange={(e) => setTarih(e.target.value)} options={TARIH.map((t) => ({ value: t.value, label: `Tarih: ${t.label}` }))} />
        <span className="dui-card__sub" data-testid="gecmis-sayi">
          <Num>{fmtInt(gorunen.length)}</Num> yükleme
          {kesik ? ` · son ${fmtInt(r.kayitlar.length)} kayıt içinde (toplam ${fmtInt(r.toplam)})` : ''}
          {deneme > 0 ? ` · ${fmtInt(deneme)} “önce dene” kaydı listelenmez` : ''}
        </span>
      </div>
      <QueryBlock query={q} what="Yükleme geçmişi" height={320}>
        {() =>
          uygulanan.length === 0 ? (
            <Card>
              <div className="dui-stack">
                <h2 className="dui-card__title">Henüz yükleme yok</h2>
                <p className="dui-card__sub">
                  Her uygulanan yükleme burada bir satır olur: dosya, eşleme ve eklenen / güncellenen satırlar. Son 20 yüklemenin dosyası saklanır; yanlış
                  eşlenen sütunu sonradan düzeltebilirsiniz.
                </p>
                <div>
                  <Button variant="primary" icon="plus" onClick={onYeniYukleme}>
                    İlk dosyayı yükle
                  </Button>
                </div>
              </div>
            </Card>
          ) : gorunen.length === 0 ? (
            <EmptyState kind="suzgecle-bos" title="Süzgece uyan yükleme yok">
              Tür, kullanıcı ya da tarih süzgecini genişletin.
            </EmptyState>
          ) : (
            <>
            <FiltreliDataTable
              tablo="yukleme_gecmisi"
              label="Yükleme geçmişi"
              rows={gorunen}
              rowKey={(k) => String(k.id)}
              onOpen={(k) => ac(k.id)}
              openLabel="Yükleme kaydını aç"
              fit
              sayfaBoyu={20}
              columns={[
                { key: 'no', header: '#', sortValue: (k) => k.id, cell: (k) => <Num>#{k.id}</Num> },
                {
                  key: 'tarih',
                  header: 'Tarih',
                  sortValue: (k) => k.ts,
                  cell: (k) => (
                    <span title={kisaTs(k.ts).tam}>
                      <Num>{kisaTs(k.ts).kisa}</Num>
                    </span>
                  ),
                },
                {
                  key: 'dosya',
                  header: 'Dosya',
                  text: (k) => dosyaEtiketi(k),
                  cell: (k) => {
                    const h = halef.get(k.id)
                    return (
                      <>
                        <Num>{dosyaEtiketi(k)}</Num>
                        {k.oncekiId !== null && (
                          <span className="dui-subline dui-subline--accent">
                            <Icon name="refresh-cw" size={12} /> yeniden eşleme ← #{k.oncekiId}
                          </span>
                        )}
                        {h !== undefined && (
                          <span className="dui-subline">
                            <Icon name="arrow-right" size={12} /> yeniden eşlendi → #{h}
                          </span>
                        )}
                        {k.elleDuzeltilecek ? (
                          <span className="dui-subline dui-tone-warning">
                            <Icon name="triangle-alert" size={12} /> elle düzeltilecek {fmtInt(k.elleDuzeltilecek)} kayıt
                          </span>
                        ) : null}
                      </>
                    )
                  },
                },
                {
                  key: 'tur',
                  header: 'Veri türü',
                  text: (k) => turEtiketi(k.dataType, types),
                  cell: (k) => (
                    <>
                      {turEtiketi(k.dataType, types)}
                      <span className="dui-subline">{modEtiketi(k.mode)}</span>
                    </>
                  ),
                },
                ...(
                  [
                    ['eklendi', 'Eklendi', (k: GecmisKayit) => k.eklenen, false],
                    ['guncel', 'Güncel.', (k: GecmisKayit) => k.guncellenen, false],
                    ['atlandi', 'Atlandı', (k: GecmisKayit) => k.atlanan, true],
                  ] as const
                ).map(([key, header, v, uyari]) => ({
                  key,
                  header,
                  tur: 'sayi' as const,
                  sortValue: v,
                  // Tur 55 vurgu dili: atlanan > 0 dikkat — renk + işaret (TonDeger); eşik = 0 kayıt
                  cell: (k: GecmisKayit) => (uyari && v(k) ? <TonDeger ton="uyari" kelime="atlanan kayıt var">{fmtInt(v(k))}</TonDeger> : <Num>{fmtInt(v(k)) ?? '—'}</Num>),
                })),
                {
                  key: 'saklandi',
                  header: 'Saklandı',
                  text: (k) => (k.kaynakDosya ? 'saklanıyor' : 'saklanmadı'),
                  cell: (k) =>
                    k.kaynakDosya ? (
                      <span>
                        <Icon name="check" size={13} /> saklanıyor
                      </span>
                    ) : (
                      <span className="dui-card__sub">
                        <Icon name="x" size={13} /> saklanmadı
                      </span>
                    ),
                },
              ]}
            />
            {/* Tur 60-F: eski ayraç satırı (tablo içinde colSpan) yerine tablonun altında tek not — sayfalı / sıralı listede de doğru */}
            {gorunen.some((k) => !k.kaynakDosya) && (
              <span className="dui-card__sub" data-testid="gecmis-saklama-notu">
                <Icon name="info" size={13} /> Son 20 yüklemenin kaynak dosyası saklanır; daha eskilerin dosyası yok, geçmiş satırı durur.
              </span>
            )}
            </>
          )
        }
      </QueryBlock>
      {acik !== null && (
        <YuklemeCekmecesi
          id={acik}
          types={types}
          halefi={halef.get(acik) ?? null}
          onKapat={() => ac(null)}
          onAc={ac}
          onYenidenEsle={(run) => {
            ac(null)
            setNot(null)
            setYeniden(run)
          }}
          onYeniYukleme={onYeniYukleme}
        />
      )}
    </section>
  )
}

// ── Çekmece ────────────────────────────────────────────────────────────────

function YuklemeCekmecesi({
  id,
  types,
  halefi,
  onKapat,
  onAc,
  onYenidenEsle,
  onYeniYukleme,
}: {
  id: number
  types: VeriTuru[]
  halefi: number | null
  onKapat: () => void
  onAc: (id: number) => void
  onYenidenEsle: (run: RunDetay) => void
  onYeniYukleme: () => void
}) {
  const q = useApiGet('/api/import/runs/{run_id}', { path: { run_id: id } })
  const d = useMemo(() => parseRunDetay(q.data), [q.data])
  // kalite raporu (içe aktarmanın kendi sayaçları; burada yalnız okunur): kategori → alan → sayı
  const kalite = useMemo(() => parseSonuc({ quality: (q.data as { kalite?: unknown } | undefined)?.kalite })?.quality ?? [], [q.data])
  const [sekme, setSekmeHam] = useState<YuklemeSekme>('ozet')
  const setSekme = (k: string) => setSekmeHam((YUKLEME_SEKMELERI as readonly string[]).includes(k) ? (k as YuklemeSekme) : 'ozet')
  const sekmeler = yuklemeSekmeleri(d)
  const t = fmtTs(d?.ts ?? null)
  // Tur 23-B: kendi DrawerStack'ini çizmez — çekmece yüzeyine kaydolur (yan yana, örtme yok, dock)
  useSayfaCekmecesi({
    anahtar: `yukleme-${id}`,
    etiket: `#${id}`,
    onClose: onKapat,
    title: (
      <span>
        #{id} {t && <span className="dui-card__sub">{t}</span>}
      </span>
    ),
    sub: d ? `${turEtiketi(d.dataType, types)} · ${d.kullanici ?? 'kullanıcı yok'}` : undefined,
    tabs: <OverflowTabs label="Yükleme sekmeleri" idBase={`yukleme-${id}`} active={sekme} onChange={setSekme} items={sekmeler.map((x) => ({ key: x.key, label: x.label, count: x.count, hint: x.soru }))} />,
    content: (
      <QueryBlock query={q} what="Yükleme kaydı" height={240}>
        {() =>
          d ? (
            <CekmeceIcerik d={d} sekme={sekme} sekmeler={sekmeler} onTab={setSekme} kalite={kalite} types={types} halefi={halefi} onAc={onAc} onYenidenEsle={onYenidenEsle} onYeniYukleme={onYeniYukleme} />
          ) : (
            <NoticeCard kind="hata" title="Yükleme kaydı okunamadı" />
          )
        }
      </QueryBlock>
    ),
  })
  return null
}

type YuklemeSekme = 'ozet' | 'degisenler' | 'yeni' | 'yeni-tedarikci' | 'atlanan' | 'esleme'
const YUKLEME_SEKMELERI: readonly YuklemeSekme[] = ['ozet', 'degisenler', 'yeni', 'yeni-tedarikci', 'atlanan', 'esleme']
type KaliteSatiri = Sonuc['quality'][number]
interface YuklemeSekmesi {
  key: YuklemeSekme
  label: string
  soru: string
  count?: number | null
}

/** Sekme haritası (Tur 36-D · m25-yukleme-r): sekme → soru; sayılar yükleme kaydından (yoksa rozet yok). */
export function yuklemeSekmeleri(d: RunDetay | null): YuklemeSekmesi[] {
  const esli = d ? Object.values(d.mapping ?? {}).filter((v) => v !== null).length : null
  const out: YuklemeSekmesi[] = [
    { key: 'ozet', label: 'Özet', soru: 'Neler atlandı, neden?' },
    { key: 'degisenler', label: 'Değişenler', soru: 'Veride ne değişti?' },
    // Tur 36-D2 (DENETIM Ş2): kayıt damgasından, salt-okur uç (GET /api/import/runs/{id}/yeniler)
    { key: 'yeni', label: 'Yeni', soru: 'Bu yüklemede ilk kez gelen kayıtlar hangileri?', count: d?.eklenen ?? null },
    { key: 'yeni-tedarikci', label: 'Yeni tedarikçiler', soru: 'Bu yüklemede ilk kez görülen tedarikçiler hangileri?' },
    { key: 'atlanan', label: 'Atlanan', soru: 'Hangi satırlar atlandı, hangi alanlar okunamadı?', count: d?.atlanan ?? null },
    { key: 'esleme', label: 'Eşleme', soru: 'Hangi sütun hangi alana yazıldı?', count: d && d.mapping ? esli : null },
  ]
  return out
}

/** Üst şerit: satır · yeni · güncellenen · atlanan · hata — yalnız yükleme kaydından; bilinmeyen "veri yok". */
export function yuklemeSeridi(d: RunDetay): StripItem[] {
  return [
    { key: 'satir', label: 'Satır', value: d.satir === null ? null : fmtInt(d.satir) },
    { key: 'yeni', label: 'Yeni', value: d.eklenen === null ? null : fmtInt(d.eklenen) },
    { key: 'guncel', label: 'Güncellenen', value: d.guncellenen === null ? null : fmtInt(d.guncellenen) },
    { key: 'atlanan', label: 'Atlanan', value: d.atlanan === null ? null : fmtInt(d.atlanan), mark: d.atlanan ? 'dikkat' : undefined },
    { key: 'hata', label: 'Hata', value: d.hata === null ? null : fmtInt(d.hata), mark: d.hata ? 'kotu' : undefined },
  ]
}

function CekmeceIcerik({
  d,
  sekme,
  sekmeler,
  onTab,
  kalite,
  types,
  halefi,
  onAc,
  onYenidenEsle,
  onYeniYukleme,
}: {
  d: RunDetay
  sekme: YuklemeSekme
  sekmeler: YuklemeSekmesi[]
  onTab: (k: string) => void
  kalite: KaliteSatiri[]
  types: VeriTuru[]
  halefi: number | null
  onAc: (id: number) => void
  onYenidenEsle: (run: RunDetay) => void
  onYeniYukleme: () => void
}) {
  const navigate = useNavigate()
  const sonraki = d.sonrakiId ?? halefi
  const alan = eslenenAlan(d.mapping)
  const serbest = d.basliklar && alan !== null ? Math.max(0, d.basliklar.filter((h) => /[\p{L}\p{N}]/u.test(h)).length - alan) : null
  const esli = Object.entries(d.mapping ?? {}).filter(([, v]) => v !== null) as [string, number][]
  const kaliteSatirlari = kalite.flatMap((k) => k.fields.map((f) => ({ key: `${k.cat}:${f.field}`, neden: k.label, alan: alanEtiketi(f.field, types), n: f.n, ornek: k.examples.join(' · ') })))
  const kaliteMax = Math.max(1, ...kalite.map((k) => k.fields.reduce((a, f) => a + f.n, 0)))
  if (sekme === 'degisenler')
    return (
      <div className="dui-stack" data-testid="yukleme-degisenler">
        <section className="dui-stack">
          <SectionHead title="Veride ne değişti" info="Yükleme kaydı yalnız satır sayılarını saklar; harcama farkı, yeni ürün ve fiyatı değişen ürün bu kayıtta tutulmuyor — uydurulmaz. Yeni kayıt ve yeni tedarikçi listeleri kayıt damgasından (kendi sekmelerinde)." />
          <dl className="dui-kv">
            <dt>Yeni satır</dt>
            <dd className="dui-num">{fmtInt(d.eklenen) ?? <NoData />}</dd>
            <dt>Güncellenen satır</dt>
            <dd className="dui-num">{fmtInt(d.guncellenen) ?? <NoData />}</dd>
            <dt>Harcama farkı</dt>
            <dd><NoData /></dd>
            <dt>Yeni tedarikçi</dt>
            <dd><LinkButton onClick={() => onTab('yeni-tedarikci')}>Yeni tedarikçiler sekmesinde</LinkButton></dd>
            <dt>Yeni ürün</dt>
            <dd><NoData /></dd>
            <dt>Fiyatı değişen ürün</dt>
            <dd><NoData /></dd>
          </dl>
        </section>
      </div>
    )
  if (sekme === 'yeni' || sekme === 'yeni-tedarikci') return <YeniSekmesi runId={d.id} tur={sekme === 'yeni' ? 'kayit' : 'tedarikci'} />
  if (sekme === 'atlanan') return <AtlananSekmesi d={d} satirlar={kaliteSatirlari} />
  if (sekme === 'esleme') return <EslemeSekmesi d={d} esli={esli} types={types} serbest={serbest} alan={alan} />
  return (
    <div className="dui-stack" data-testid="yukleme-ozet">
      <MetricStrip label="Yükleme şeridi" items={yuklemeSeridi(d)} />
      <section className="dui-stack">
        <SectionHead title="Atlananlar ve neden" count={d.atlanan === null ? undefined : `${fmtInt(d.atlanan)} satır`} info="Okunamayan / şüpheli alanlar içe aktarmanın kalite sayaçlarından (kategori · alan); satır atlanması ile alan boş bırakılması ayrı sayılır." />
        {kalite.length > 0 ? (
          <div className="dui-stack" role="group" aria-label="Kalite sayaçları">
            {kalite.map((k) => {
              const n = k.fields.reduce((a, f) => a + f.n, 0)
              return <HBar key={k.cat} label={k.label} value={n} max={kaliteMax} valueText={fmtInt(n)} title={k.fields.map((f) => `${alanEtiketi(f.field, types)} ${fmtInt(f.n)}`).join(' · ')} />
            })}
          </div>
        ) : (
          <span className="dui-card__sub">{d.atlanan ? 'Bu yükleme kaydında neden kırılımı yok.' : 'Kalite sayacına düşen alan yok.'}</span>
        )}
      </section>

      {d.elleDuzeltilecek ? (
        <NoticeCard kind="kismi" title={`Elle düzeltilecek ${fmtInt(d.elleDuzeltilecek)} kayıt`}>
          Yeniden eşleme bu kayıtlardaki eski değeri silmedi (ürün ya da sipariş başlığı serbest alanı).{' '}
          <LinkButton onClick={() => void navigate(ayarYolu('veri', 'duzeltme', { sekme: 'elle' }))}>Veri düzeltmede aç</LinkButton>
        </NoticeCard>
      ) : null}

      {d.oncekiId !== null && (
        <p className="dui-card__sub">
          <Icon name="refresh-cw" size={13} /> yeniden eşleme ← <LinkButton onClick={() => onAc(d.oncekiId!)}>#{d.oncekiId}</LinkButton>
        </p>
      )}

      {d.yenidenEslenebilir ? (
        <Card>
          <div className="dui-toolbar">
            <Button variant="primary" icon="refresh-cw" onClick={() => onYenidenEsle(d)}>
              Yeniden eşle
            </Button>
            <span className="dui-card__sub">aynı dosya, kayıtlı eşlemeyle açılır</span>
          </div>
          <p className="dui-card__sub">Yalnız yanlış çiftleri taşıyın. Uygulamadan önce hangi satırın değişeceği gösterilir.</p>
        </Card>
      ) : sonraki !== null ? (
        <NoticeCard
          kind="bilgi"
          title={`Yeniden eşlendi → #${sonraki}`}
          action={
            <Button icon="arrow-right" onClick={() => onAc(sonraki)}>
              #{sonraki}’i aç
            </Button>
          }
        >
          Bu satırlara en son #{sonraki} yazdı; verinin bugünkü hâli orada. Yeniden eşleme yalnız #{sonraki}’den yapılır, #{d.id} ikinci kez eşlenemez.
        </NoticeCard>
      ) : !d.dosyaVar ? (
        <HatchPanel title={<><Icon name="file-x" size={14} /> Kaynak dosya saklanmamış</>} label="Kaynak dosya saklanmamış">
          <p className="dui-card__sub">
            Son 20 yüklemenin dosyası saklanır; bu yükleme daha eski ya da dosyası saklanmadan yapılmış. Dosyayı yeniden yükleyin; kayıtlı eşleme
            uygulanır, fark yine gösterilir.
          </p>
          <div>
            <Button icon="plus" onClick={onYeniYukleme}>
              Dosyayı yeniden yükle
            </Button>
          </div>
        </HatchPanel>
      ) : (
        <NoticeCard kind="bilgi" title="Yeniden eşlenemez">
          {d.engel ?? 'Sunucu nedenini bildirmedi.'}
        </NoticeCard>
      )}

      <dl className="dui-kv">
        <dt>Dosya</dt>
        <dd>
          <Num>{dosyaEtiketi(d)}</Num>
        </dd>
        <dt>Veri türü</dt>
        <dd>{turEtiketi(d.dataType, types)}</dd>
        <dt>Kullanıcı</dt>
        <dd>{d.kullanici ?? '—'}</dd>
        <dt>Yazma biçimi</dt>
        <dd>{modEtiketi(d.mode)}</dd>
        <dt>Yedek</dt>
        <dd>
          <Num>{d.yedek ?? '—'}</Num>
        </dd>
        <dt>Eşleme</dt>
        <dd>{alan === null ? 'kayıtlı eşleme yok' : `${fmtInt(alan)} alan${serbest !== null ? ` · ${fmtInt(serbest)} serbest` : ''}`}</dd>
      </dl>

      {/* Mesaj 38 (Tur 53 P3): geri alma tek yerde, Ayarlar › Veri bakımı › Yüklemeler — yalnız son yükleme (sunucu da
          zorlar); deneme sayımı → yedek → onay orada. Daha eskisine dönüş Yedekler › Tehlikeli işlemler. */}
      <div className="dui-toolbar">
        <Button icon="undo-2" onClick={() => navigate(ayarYolu('veri', 'yuklemeler'))}>
          Yüklemeler’de geri al
        </Button>
        <span className="dui-card__sub">yalnız son yükleme geri alınır; daha eskisi için yedekten dönülür</span>
      </div>

      <SekmeDizini items={sekmeler.filter((x) => x.key !== 'ozet').map((x) => ({ key: x.key, label: x.label, desc: x.soru, count: x.count }))} onOpen={onTab} />
      <SourceLine label="Sütun eşleme" file={dosyaEtiketi(d)} date={fmtTs(d.ts)} />
    </div>
  )
}

/** Atlanan: kalite sayaçları neden · alan · sayı (tam liste; örnekler satır ayrıntısında). */
function AtlananSekmesi({ d, satirlar }: { d: RunDetay; satirlar: { key: string; neden: string; alan: string; n: number; ornek: string }[] }) {
  type S = (typeof satirlar)[number]
  const cols: Column<S>[] = [
    { key: 'neden', header: 'Neden', width: 'minmax(140px, 2fr)', compact: 'id', text: (r) => r.neden, cell: (r) => r.neden },
    { key: 'alan', header: 'Alan', width: 'minmax(120px, 1.5fr)', compact: 'sub', cell: (r) => r.alan },
    { key: 'n', header: 'Sayı', compact: 'value', tur: 'sayi', cell: (r) => fmtInt(r.n) },
    { key: 'ornek', header: 'Örnek', width: 'minmax(140px, 2fr)', compact: 'detail', cell: (r) => r.ornek || <NoData /> },
  ]
  return (
    <section className="dui-stack" data-testid="yukleme-atlanan">
      <SectionHead title="Atlanan satırlar" count={d.atlanan === null ? <NoData /> : fmtInt(d.atlanan)} info="Satır düzeyinde atlanan kayıtların listesi yükleme kaydında saklanmıyor; aşağıdaki tablo okunamayan / şüpheli alanların sayaçlarıdır." />
      {satirlar.length > 0 ? (
        <FiltreliDataTable tablo="yukleme-atlanan" rows={satirlar} columns={cols} rowKey={(r) => r.key} label="Okunamayan alanlar" fit sayfaBoyu={20} />
      ) : (
        <EmptyState kind="veri-yok" title="Kalite sayacına düşen alan yok" />
      )}
    </section>
  )
}

/** Eşleme: alan ← sütun (Denk UI tablo). */
function EslemeSekmesi({ d, esli, types, serbest, alan }: { d: RunDetay; esli: [string, number][]; types: VeriTuru[]; serbest: number | null; alan: number | null }) {
  const cols: Column<[string, number]>[] = [
    { key: 'alan', header: 'Alan', width: 'minmax(140px, 1fr)', compact: 'id', text: ([f]) => alanEtiketi(f, types), cell: ([f]) => alanEtiketi(f, types) },
    {
      key: 'sutun',
      header: 'Sütun',
      width: 'minmax(140px, 1fr)',
      compact: 'value',
      cell: ([, c]) => (
        <span>
          <Icon name="arrow-left" size={13} /> {sutunAdi(d.basliklar, c) ?? '—'}
        </span>
      ),
    },
  ]
  return (
    <section className="dui-stack" aria-label="Eşleme">
      <SectionHead title="Eşleme" count={alan === null ? 'kayıtlı eşleme yok' : `${fmtInt(alan)} alan${serbest !== null ? ` · ${fmtInt(serbest)} serbest` : ''}`} />
      {esli.length > 0 ? <FiltreliDataTable tablo="yukleme-esleme" rows={esli} columns={cols} rowKey={([f]) => f} label="Kayıtlı eşleme" fit sayfaBoyu={20} /> : <EmptyState kind="veri-yok" title="Kayıtlı eşleme yok" />}
      {!d.basliklar && esli.length > 0 && <span className="dui-card__sub">Sunucu bu kayıt için sütun adlarını vermedi; sütun sırası gösteriliyor.</span>}
    </section>
  )
}

// ── Yeniden eşleme: pano → fark → uygula ───────────────────────────────────

const ADIMLAR = ['Dosya', 'Veri türü', 'Sütunları eşle', 'Önizle ve uygula']

function onizlemeKur(run: RunDetay): Onizleme {
  const ham = run.basliklar ?? []
  return {
    headers: ham.map((h, i) => (h.trim() ? h : `${i + 1}. sütun`)),
    basliksiz: ham.map((h) => !/[\p{L}\p{N}]/u.test(h)),
    rows: [],
    total: run.satir,
    sheets: [],
    sheet: null,
    suggested: {},
    supheli: {},
    uyarilar: [],
    ilkSatirBaslik: null,
    turOnerisi: null,
  }
}

type Uygulama = { tur: 'yok' } | { tur: 'degisiklik-yok'; mesaj: string } | { tur: 'hata'; mesaj: string }

function YenidenEsleme({
  run,
  types,
  pano: panoCiz,
  onKapat,
  onYeniYukleme,
  onUygulandi,
}: {
  run: RunDetay
  types: VeriTuru[]
  pano: PanoRender
  onKapat: () => void
  onYeniYukleme: () => void
  onUygulandi: (yeniId: number | null, yedek: string | null) => void
}) {
  const send = useSend()
  const type = types.find((t) => t.key === run.dataType) ?? null
  const pre = useMemo(() => onizlemeKur(run), [run])
  const ilkPano = useMemo<Pano>(() => ({ onay: invertMapping(run.mapping ?? {}), oneri: {} }), [run])
  const [pano, setPano] = useState<Pano>(ilkPano)
  const [adim, setAdim] = useState<2 | 3>(2)
  const [busy, setBusy] = useState<'fark' | 'uygula' | null>(null)
  const [fark, setFark] = useState<Fark | null>(null)
  const [anahtar, setAnahtar] = useState<AnahtarDegisimi | null>(null)
  const [farkHata, setFarkHata] = useState<string | null>(null)
  const [uygulama, setUygulama] = useState<Uygulama>({ tur: 'yok' })
  // 14H: yeniden eşleme de güvenlik kapısından geçer — sihirbazdaki kapı kartı, gerekçe ile "Yine de uygula"
  const [kapi, setKapi] = useState<Kapi | null>(null)
  const [gerekce, setGerekce] = useState('')

  const kullanim = { ...pano.oneri, ...pano.onay }
  const mapping = toMapping(kullanim)
  const degisen = degisenEsleme(run.mapping, mapping)
  const tutulan = new Set(Object.values(kullanim))
  const eksik = (type?.fields ?? []).filter((f) => f.required && !tutulan.has(f.key))

  async function farkAl() {
    setBusy('fark')
    setFark(null)
    setAnahtar(null)
    setFarkHata(null)
    setKapi(null)
    setUygulama({ tur: 'yok' })
    try {
      const r = await send('POST', '/api/import/runs/{run_id}/yeniden-esle', { path: { run_id: run.id }, body: { mapping, dry_run: true } }, ['/api/import/runs'])
      const f = parseFark(r)
      setKapi(parseKapi((r as Record<string, unknown> | null)?.kapi))
      if (f) setFark(f)
      else setFarkHata('Sunucu fark bilgisi döndürmedi.')
    } catch (e) {
      const a = e instanceof SendError && e.status === 422 ? parseAnahtar(e.detail) : null
      if (a) setAnahtar(a)
      else setFarkHata(e instanceof Error ? e.message : 'Fark hesaplanamadı')
    } finally {
      setBusy(null)
      setAdim(3)
    }
  }

  async function uygula() {
    setBusy('uygula')
    setUygulama({ tur: 'yok' })
    try {
      const r = (await send('POST', '/api/import/runs/{run_id}/yeniden-esle', { path: { run_id: run.id }, body: { mapping, dry_run: false, ...(gerekce.trim() ? { gerekce: gerekce.trim() } : {}) } }, [
        '/api/import/runs',
        '/api/settings/backups',
      ])) as Record<string, unknown> | null
      const yeniId = typeof r?.import_run_id === 'number' ? r.import_run_id : null
      const b = r?.backup
      const yedek = b && typeof b === 'object' && 'name' in b && typeof (b as { name: unknown }).name === 'string' ? (b as { name: string }).name : null
      onUygulandi(yeniId, yedek)
    } catch (e) {
      const d = e instanceof SendError ? e.detail : null
      const msg = e instanceof Error ? e.message : 'Uygulanamadı'
      const k = d && typeof d === 'object' ? parseKapi((d as { kapi?: unknown }).kapi) : null
      if (k) setKapi(k)            // kapı uyarısı: hata değil — kart gerekçe ister, Uygula gerekçeyle açılır
      else if (d && typeof d === 'object' && (d as { degisiklik_yok?: unknown }).degisiklik_yok === true) setUygulama({ tur: 'degisiklik-yok', mesaj: msg })
      else setUygulama({ tur: 'hata', mesaj: msg })
    } finally {
      setBusy(null)
    }
  }

  function anahtariGeriAl() {
    if (!anahtar) return
    let onay = { ...pano.onay }
    for (const { alan } of anahtar.degisen) {
      onay = Object.fromEntries(Object.entries(onay).filter(([, f]) => f !== alan))
      const c = run.mapping?.[alan]
      if (c !== null && c !== undefined) onay[c] = alan
    }
    setPano({ onay, oneri: {} })
    setAnahtar(null)
    setAdim(2)
  }

  const bilgi = (
    <span className="dui-toolbar">
      <Icon name="file-spreadsheet" size={14} />
      <Num>
        {dosyaEtiketi(run)} · {fmtInt(run.satir) ?? '—'} satır · saklanan dosya #{run.id}
      </Num>
      <Chip label={turEtiketi(run.dataType, types)} />
    </span>
  )

  return (
    <section className="dui-stack" aria-label={`Yeniden eşleme #${run.id}`}>
      <header className="dui-toolbar">
        <strong>Yeniden eşleme</strong>
        <span className="dui-noshrink">
          <Stepper steps={ADIMLAR} current={adim} label="Yeniden eşleme adımları" />
        </span>
        {bilgi}
      </header>

      {!type ? (
        <NoticeCard kind="hata" title="Bu veri türü yeniden eşlenemez">
          Sunucunun veri türü listesinde “{run.dataType}” yok.
        </NoticeCard>
      ) : adim === 2 ? (
        <>
          <span className="dui-subline dui-subline--accent">
            yeniden eşleme ← #{run.id} · kayıtlı eşleme yüklendi; yalnız yanlış çiftleri taşıyın
          </span>
          {panoCiz({ pre, type, pano, onPano: setPano, sablonAdi: null, yeniden: true })}
          <footer className="dui-footbar" data-testid="yeniden-alt-bar">
            <div className="dui-footbar__msgs">
              {eksik.length > 0 ? (
                <span data-tone="engel">
                  <Icon name="lock" /> Fark kapalı: {eksik.map((f) => f.label).join(', ')} eşlenmedi
                </span>
              ) : degisen.length === 0 ? (
                <span>Eşleme kayıtlı hâliyle aynı — bir çifti taşıyın.</span>
              ) : (
                <span>
                  <Num>{fmtInt(degisen.length)}</Num> eşleme değişti: {degisen.map((a) => alanEtiketi(a, types)).join(', ')}
                </span>
              )}
            </div>
            <Button icon="chevron-left" onClick={onKapat}>
              Geçmişe dön
            </Button>
            <Button variant="primary" icon="arrow-right" disabled={busy !== null || eksik.length > 0} onClick={() => void farkAl()}>
              {busy === 'fark' ? 'Fark hesaplanıyor…' : 'Farkı gör'}
            </Button>
          </footer>
        </>
      ) : (
        <FarkGorunumu
          run={run}
          types={types}
          fark={fark}
          anahtar={anahtar}
          farkHata={farkHata}
          uygulama={uygulama}
          degisen={degisen}
          busy={busy}
          kapi={kapi}
          gerekce={gerekce}
          onGerekce={setGerekce}
          onEslemeyeDon={() => setAdim(2)}
          onUygula={() => void uygula()}
          onAnahtariGeriAl={anahtariGeriAl}
          onYeniYukleme={onYeniYukleme}
        />
      )}
    </section>
  )
}

function FarkGorunumu({
  run,
  types,
  fark,
  anahtar,
  farkHata,
  uygulama,
  degisen,
  busy,
  kapi,
  gerekce,
  onGerekce,
  onEslemeyeDon,
  onUygula,
  onAnahtariGeriAl,
  onYeniYukleme,
}: {
  run: RunDetay
  types: VeriTuru[]
  fark: Fark | null
  anahtar: AnahtarDegisimi | null
  farkHata: string | null
  uygulama: Uygulama
  degisen: string[]
  busy: 'fark' | 'uygula' | null
  kapi: Kapi | null
  gerekce: string
  onGerekce: (v: string) => void
  onEslemeyeDon: () => void
  onUygula: () => void
  onAnahtariGeriAl: () => void
  onYeniYukleme: () => void
}) {
  const degisiklikYok = fark?.degisiklikYok === true || uygulama.tur === 'degisiklik-yok'
  const kapali = anahtar
    ? `Uygula kapalı: anahtar alan değişti (${anahtar.degisen.map((d) => d.etiket).join(', ')})`
    : farkHata
      ? 'Uygula kapalı: fark hesaplanamadı'
      : degisiklikYok
        ? 'Uygula kapalı: değişiklik yok'
        : (kapi?.uyarilar.length ?? 0) > 0 && !gerekce.trim()
          ? 'Uygula kapalı: güvenlik kapısı uyarısı — eşlemeyi düzeltin ya da gerekçe yazın'
          : null

  return (
    <>
      {uygulama.tur === 'hata' && (
        <NoticeCard
          kind="hata"
          title={/yedek alınamadı/i.test(uygulama.mesaj) ? 'Yedek alınamadı; hiçbir satır değişmedi' : 'Uygulanamadı'}
          action={
            <Button variant="primary" icon="refresh-cw" disabled={busy !== null} onClick={onUygula}>
              Tekrar dene
            </Button>
          }
        >
          {uygulama.mesaj}
          <br />
          Eşleme ve fark korunuyor.
        </NoticeCard>
      )}

      {anahtar ? (
        <AnahtarKutusu anahtar={anahtar} satir={run.satir} onGeriAl={onAnahtariGeriAl} onYeniYukleme={onYeniYukleme} />
      ) : farkHata ? (
        <NoticeCard kind="hata" title="Fark hesaplanamadı">
          {farkHata}
        </NoticeCard>
      ) : fark && fark.yalnizEsleme && !degisiklikYok ? (
        <>
          <ChangeHeader
            eyebrow={`yeniden eşleme ← #${run.id}`}
            title="Veri değişmiyor; düzeltilmiş eşleme geçmişe kaydedilir."
            sub={`Eşlemede ${fmtInt(degisen.length)} değişiklik (${degisen.map((a) => alanEtiketi(a, types)).join(', ') || '—'}); satırlara yazılan değerler aynı kalır.`}
            totals={<Toplamlar fark={fark} />}
          />
          <HatchPanel title="Satır değişmez" label="Satır değişmez">
            <p className="dui-card__sub">Uygulayınca önce yedek alınır, sonra geçmişe “yeniden eşleme ← #{run.id}” satırı eşlemenin düzeltilmiş hâliyle eklenir.</p>
          </HatchPanel>
        </>
      ) : fark && degisiklikYok ? (
        <>
          <ChangeHeader
            eyebrow={`yeniden eşleme ← #${run.id}`}
            title={`Değişiklik yok. Yeni eşleme #${run.id} ile aynı değerleri yazıyor.`}
            sub="Serbest alan adları ya da şablon adı değişmiş olabilir; satırlara yazılan değer değişmez."
            totals={<Toplamlar fark={fark} />}
          />
          <HatchPanel title="Uygulanacak bir şey yok" label="Uygulanacak bir şey yok">
            <p className="dui-card__sub">
              {degisen.length > 0
                ? `Eşlemede yaptığınız ${fmtInt(degisen.length)} değişiklik (${degisen.map((a) => alanEtiketi(a, types)).join(', ')}) aynı değerleri yazıyor.`
                : 'Eşleme kayıtlı hâliyle aynı.'}{' '}
              Geçmişe yeni satır eklenmez.
              {uygulama.tur === 'degisiklik-yok' ? ` Sunucu: ${uygulama.mesaj}` : ''}
            </p>
          </HatchPanel>
        </>
      ) : fark ? (
        <FarkAyrinti run={run} types={types} fark={fark} degisen={degisen} />
      ) : null}

      {kapi && !anahtar && !degisiklikYok && <KapiKarti kapi={kapi} gerekce={gerekce} onGerekce={onGerekce} onEslemeyiAc={onEslemeyeDon} />}

      <footer className="dui-footbar" data-testid="fark-alt-bar">
        <div className="dui-footbar__msgs">
          {kapali ? (
            <span data-tone="engel">
              <Icon name="lock" /> {kapali}
            </span>
          ) : uygulama.tur === 'hata' ? (
            <span data-tone="engel">
              <Icon name="lock" /> Uygulama durdu: {/yedek alınamadı/i.test(uygulama.mesaj) ? 'yedek yok' : 'sunucu hatası'}
            </span>
          ) : fark?.yalnizEsleme ? (
            <span>
              <Icon name="database" /> Veri değişmiyor · önce yedek alınır, sonra düzeltilmiş eşleme geçmişe yeni satır olarak eklenir
            </span>
          ) : (
            <span>
              <Icon name="database" /> Önce yedek alınır · sonra geçmişe yeni satır eklenir (yeniden eşleme ← #{run.id})
            </span>
          )}
        </div>
        <Button icon="arrow-left" onClick={onEslemeyeDon}>
          Eşlemeye dön
        </Button>
        <Button variant="primary" icon="database" disabled={busy !== null || kapali !== null || !fark || uygulama.tur === 'hata'} onClick={onUygula}>
          {busy === 'uygula' ? 'Yedekleniyor ve uygulanıyor…' : 'Yedekle ve uygula'}
        </Button>
      </footer>
    </>
  )
}

function Toplamlar({ fark }: { fark: Fark }) {
  const t = fark.toplam
  return (
    <ChangeTotals
      label="Fark toplamları"
      items={[
        { label: 'Değişecek', value: t ? t.degisecek : null },
        { label: 'Boşalacak', value: t ? t.bosalacak : null, tone: 'warning' },
        { label: 'Dolacak', value: t ? t.dolacak : null, tone: 'accent' },
      ]}
    />
  )
}

function AnahtarKutusu({ anahtar, satir, onGeriAl, onYeniYukleme }: { anahtar: AnahtarDegisimi; satir: number | null; onGeriAl: () => void; onYeniYukleme: () => void }) {
  return (
    <NoticeCard kind="kismi" title="Anahtar alan değişti; yeniden eşleme bunu düzeltemez">
      <div className="dui-stack">
        {anahtar.degisen.map((d) => (
          <p key={d.alan}>
            <strong>{d.etiket}</strong> önce {d.onceSutun ? `“${d.onceSutun}”` : 'eşlenmemiş'} sütunundan, şimdi {d.sonraSutun ? `“${d.sonraSutun}”` : 'hiçbir'} sütundan
            okunuyor.
          </p>
        ))}
        <p className="dui-card__sub">
          Yeniden eşleme satırları anahtarla bulur; anahtar değişince eski satırlar bulunamaz, yeni satır eklemek çift kayıt olur
          {satir !== null ? ` (${fmtInt(satir)} satırlık dosya)` : ''}. Fark hesaplanmadı.
        </p>
        {anahtar.mesaj && <p className="dui-card__sub">Sunucu: {anahtar.mesaj}</p>}
        <p>
          Dosyayı <strong>“tümünü yaz”</strong> moduyla yeniden yükleyin: dosyadaki satırlar mevcut kayıtların yerine yazılır, önce yedek alınır.
        </p>
        <div className="dui-toolbar">
          <Button variant="primary" icon="refresh-cw" onClick={onYeniYukleme}>
            “Tümünü yaz” ile yeniden yükle
          </Button>
          <Button icon="arrow-left" onClick={onGeriAl}>
            Anahtarı geri al
          </Button>
        </div>
      </div>
    </NoticeCard>
  )
}

const alanAdi = (f: FarkAlan, types: VeriTuru[]) => {
  const s = serbestAd(f.alan)
  return s !== null ? `serbest: ${s}` : alanEtiketi(f.alan, types)
}
const bag = (s: string | null) => (s ? `← ${s}` : '← eşlenmedi')

function FarkAyrinti({ run, types, fark, degisen }: { run: RunDetay; types: VeriTuru[]; fark: Fark; degisen: string[] }) {
  const siparis = guncelTur(run.dataType) === 'orders'
  const hucreToplam = fark.toplam ? fark.toplam.degisecek + fark.toplam.bosalacak + fark.toplam.dolacak : null
  const para = fark.alanlar.filter((f) => f.para)
  const serbest = fark.alanlar.filter((f) => !f.para && serbestAd(f.alan) !== null)
  const diger = fark.alanlar.filter((f) => !f.para && serbestAd(f.alan) === null)
  const satir = run.satir
  const buyuk = satir ? para.find((f) => f.degisecek + f.bosalacak > satir / 2) : undefined
  const temiz = fark.temizlenmedi
  const temizKayit = temiz ? temiz.reduce((s, x) => s + (x.kayit ?? 0), 0) : null
  const hesap = yenidenHesaplanacak(run.dataType, [...new Set(fark.alanlar.map((f) => f.alan))])

  const satirKur = (f: FarkAlan, acik: boolean): ChangeRow => {
    const acar = siparis ? (SIPARIS_ALAN_ACAR[f.alan] ?? null) : null
    return {
      key: `${f.tablo}.${f.alan}`,
      label: alanAdi(f, types),
      sub: serbestAd(f.alan) !== null ? 'serbest alan' : (f.duzey ?? undefined),
      tag: f.para ? { icon: 'coins', text: 'para' } : undefined,
      from: bag(f.onceSutun),
      to: bag(f.sonraSutun),
      counts: [f.degisecek, f.bosalacak, f.dolacak],
      defaultOpen: acik,
      detail: (
        <div className="dui-grid-2">
          <div className="dui-stack">
            {f.bosalacak > 0 && (
              <p>
                <strong>Neden boşalıyor:</strong> {f.sonraSutun ? 'yeni sütunda bu satırlar boş.' : 'alan eşlemeden çıkarıldı; değer 0 yazılmaz, boş kalır.'}
              </p>
            )}
            <p>
              <strong>Etkiler:</strong> {acar ?? 'bilgi yok (bu alan için “ne açar” kaydı yok)'}
            </p>
            <span className="dui-card__sub">
              <Num>{fmtInt(f.degisecek + f.bosalacak + f.dolacak)}</Num> satır · <Num>{fmtInt(fark.dokunulmayanSatir) ?? '—'}</Num> satır dokunulmaz
            </span>
          </div>
          {f.ornekler.length > 0 ? (
            <ValueShift
              label={`${alanAdi(f, types)} örnekleri`}
              refHead="Kayıt"
              rows={f.ornekler.map((o, i) => {
                const a = hucre(o.once)
                const b = hucre(o.sonra)
                return { key: `${o.anahtar}-${i}`, ref: o.anahtar, before: a.metin, after: b.metin, afterEmpty: b.bos }
              })}
              foot={`${fmtInt(f.ornekler.length)} örnek (alan başına en çok 3)`}
            />
          ) : (
            <span className="dui-card__sub">Örnek satır bilgisi yok.</span>
          )}
        </div>
      ),
    }
  }
  const gruplar: ChangeGroup[] = [
    { key: 'para', title: 'Para taşıyan alanlar', note: `${fmtInt(para.length)} alan · önce gösterilir, açık`, rows: para.map((f) => satirKur(f, true)) },
    { key: 'diger', title: 'Diğer alanlar', note: `${fmtInt(diger.length)} alan`, rows: diger.map((f) => satirKur(f, false)) },
    { key: 'serbest', title: 'Serbest alanlar', note: `${fmtInt(serbest.length)} alan`, rows: serbest.map((f) => satirKur(f, false)) },
  ]

  return (
    <>
      <ChangeHeader
        eyebrow={`yeniden eşleme ← #${run.id}`}
        title={`${fmtInt(degisen.length)} eşleme değişti. ${fmtInt(fark.alanlar.length)} alanda ${fmtInt(hucreToplam) ?? '—'} hücre değişecek; para taşıyan alan: ${fmtInt(para.length)}.`}
        sub={
          <>
            Karşılaştırma: verinin bugünkü hâli ↔ aynı dosyanın yeni eşlemeyle okunması · {fmtInt(satir) ?? '—'} satır,{' '}
            {fark.dokunulmayanSatir !== null ? `${fmtInt(fark.dokunulmayanSatir)} satır dokunulmaz` : 'dokunulmayan satır bilgisi yok'}
            {temiz ? ` · ${fmtInt(temiz.length)} alan temizlenmez` : ''}
          </>
        }
        totals={<Toplamlar fark={fark} />}
      />

      {buyuk && (
        <NoticeCard kind="kismi" title="Büyük değişiklik">
          {alanAdi(buyuk, types)} satırların %{Math.round(((buyuk.degisecek + buyuk.bosalacak) / (satir || 1)) * 100)}’inde değişiyor. Uygulamadan önce örnekleri
          açın.
        </NoticeCard>
      )}

      {fark.alanlar.length > 0 ? (
        <ChangeTable
          label="Alan başına fark"
          head="Alan"
          from="Eşleme önce → sonra"
          columns={[{ label: 'Değişecek' }, { label: 'Boşalacak', tone: 'warning' }, { label: 'Dolacak', tone: 'accent' }]}
          groups={gruplar}
        />
      ) : (
        <NoticeCard kind="gercek-sifir" title="Alan değeri değişmiyor">
          Fark yalnız temizlenmeyen alanlarda ya da kayıt sayısında.
        </NoticeCard>
      )}

      {temiz === null ? (
        <HatchPanel title="Temizlenmedi" sub="bilgi yok — sunucu temizlenmeyen alanları bildirmedi" label="Temizlenmedi">
          {null}
        </HatchPanel>
      ) : temiz.length > 0 ? (
        <HatchPanel
          title="Temizlenmedi"
          sub="başka yüklemeler de yazmış olabilir; gerekirse elle düzeltin"
          end={`${fmtInt(temiz.length)} alan · ${fmtInt(temizKayit)} kayıt`}
          label="Temizlenmedi"
        >
          <MiniTable
            tabloAdi="Temizlenmeyen alanlar"
            label="Temizlenmeyen alanlar"
            sayfaBoyu={20}
            head={['Alan', 'Kaynak', 'Kayıt']}
            turler={['metin', 'metin', 'sayi']}
            rows={temiz.map((x) => ({
              key: `${x.tablo}.${x.alan}`,
              cells: [
                <span key="a">
                  <strong>{serbestAd(x.alan) ?? alanEtiketi(x.alan, types)}</strong>
                  {x.duzey && <span className="dui-subline">{x.duzey}</span>}
                </span>,
                x.kaynakSutun ? `#${run.id}’de “${x.kaynakSutun}” sütunundan yazıldı; yeni eşlemede yok` : `#${run.id}’de yazıldı; kaynak sütun bilgisi yok`,
                `${fmtInt(x.kayit) ?? '—'} kayıtta değer kalır`,
              ],
            }))}
          />
          <p className="dui-card__sub">{temiz[0]?.not ?? 'Bu alanlar birden çok yüklemenin ortak kaydıdır.'} Yukarıdaki sayılara girmez.</p>
        </HatchPanel>
      ) : null}

      <NoticeCard
        kind="bilgi"
        title={
          fark.dokunulmayanSatir === null
            ? 'Dokunulmayan satır bilgisi yok'
            : fark.dokunulmayanSatir > 0
              ? `${fmtInt(fark.dokunulmayanSatir)} satır ${fark.dokunulmayanYuklemeler?.length ? fark.dokunulmayanYuklemeler.map((i) => `#${i}`).join(', ') + ' yüklemesinde' : 'sonraki bir yüklemede'} değişmiş, onlara dokunulmaz.`
              : 'Sonraki yükleme bu satırlara yazmadı: dokunulmayan satır 0.'
        }
      >
        Daha sonraki bir yüklemenin yazdığı değeri eski dosya ezmez. Bu satırlar yukarıdaki sayılara girmez.
      </NoticeCard>

      <div className="dui-grid-3">
        <Card title="Yeniden hesaplanacak">
          <p className="dui-card__sub">{hesap === null ? 'bilgi yok — bu veri türü için alan → analiz eşlemesi yok' : hesap.length ? hesap.join(' · ') : 'Değişen alan hiçbir analize girmiyor.'}</p>
        </Card>
        <Card title="Değişmeyen">
          <p className="dui-card__sub">
            {fark.kalem
              ? fark.kalem.once === fark.kalem.sonra
                ? `Kalem sayısı aynı (${fmtInt(fark.kalem.once)}): ekleme ya da silme yok.`
                : `Kalem sayısı ${fmtInt(fark.kalem.once)} → ${fmtInt(fark.kalem.sonra)}.`
              : fark.teklif
                ? fark.teklif.once === fark.teklif.sonra
                  ? `Teklif satırı sayısı aynı (${fmtInt(fark.teklif.once)}).`
                  : `Teklif satırı ${fmtInt(fark.teklif.once)} → ${fmtInt(fark.teklif.sonra)}.`
                : 'Yeniden eşleme satır eklemez.'}
            {fark.bulunamayanSatir ? ` ${fmtInt(fark.bulunamayanSatir)} satır veride bulunamadı (silinmiş); yeniden eklenmez.` : ''}
            {fark.uyusmayanSatir ? ` ${fmtInt(fark.uyusmayanSatir)} satır dosyayla uyuşmadı; dokunulmaz.` : ''}
          </p>
        </Card>
        <Card title="Geri dönüş">
          <p className="dui-card__sub">Yedekten dönülebilir. #{run.id} satırı kalır; yeni satır “yeniden eşleme ← #{run.id}” diye eklenir.</p>
        </Card>
      </div>
    </>
  )
}

/** Tur 36-D2 (DENETIM-36D Ş2): "Yeni" ve "Yeni tedarikçiler" — yükleme damgasından, salt-okur, sayfalı (Toplamlı liste;
 *  kaydırınca 50'şer, toplam sunucudan). Tanım ve "sonraki yükleme güncelledi" kesiği sunucudan; sessiz kesme yok. */
interface YeniKayit {
  kimlik: number
  no: string | null
  tarih: string | null
  firma: string | null
  tedarikci_id: number | null
  tedarikci: string | null
}
interface YeniTedarikci {
  tedarikci_id: number
  ad: string | null
  kayit: number
}
interface YeniYanit {
  tablo: string | null
  satirlar: (YeniKayit | YeniTedarikci)[]
  toplam: number
  kesik: string | null
  neden: string | null
  tanim: string
}
const YENI_BOY = 50

function YeniSekmesi({ runId, tur }: { runId: number; tur: 'kayit' | 'tedarikci' }) {
  const { open } = useDrawerStack()
  const q = useInfiniteQuery({
    queryKey: ['yukleme-yeniler', runId, tur],
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) =>
      (await apiGet('/api/import/runs/{run_id}/yeniler', { path: { run_id: runId }, query: { tur, sayfa: pageParam, sayfa_boyu: YENI_BOY } }, signal)) as unknown as YeniYanit,
    getNextPageParam: (last, pages) => (last.satirlar.length > 0 && YENI_BOY * pages.length < last.toplam ? pages.length + 1 : undefined),
  })
  const ucusta = useRef(false)
  const ilk = q.data?.pages[0]
  const satirlar = useMemo(() => q.data?.pages.flatMap((p) => p.satirlar) ?? [], [q.data])
  const dahasi = () => {
    if (ucusta.current || !q.hasNextPage || q.isFetching) return
    ucusta.current = true
    void q.fetchNextPage({ cancelRefetch: false }).finally(() => {
      ucusta.current = false
    })
  }
  if (q.isPending) return <NoticeCard kind="bilgi" title="Yükleniyor" />
  if (q.isError || !ilk) return <NoticeCard kind="hata" title="Yeni kayıtlar okunamadı" />
  if (ilk.neden) return <NoticeCard kind="veri-yok" title="Liste yok">{ilk.neden}</NoticeCard>
  const tedarikciLink = (id: number | null, ad: string | null) =>
    id !== null ? (
      <EntityLink onOpen={() => open({ kind: 'tedarikci', id })} title="Tedarikçi çekmecesini aç">
        {ad ?? `Tedarikçi #${id}`}
      </EntityLink>
    ) : (
      (ad ?? <NoData />)
    )
  const siparis = ilk.tablo === 'purchase_orders'
  const kayitCols: Column<YeniKayit>[] = [
    {
      key: 'no',
      header: 'Numara',
      width: 'minmax(96px, 1fr)',
      mono: true,
      phoneSlot: 'title',
      compact: 'id',
      text: (r) => r.no ?? `#${r.kimlik}`,
      cell: (r) =>
        siparis ? (
          <EntityLink onOpen={() => open({ kind: 'siparis', id: r.kimlik })} title="Sipariş çekmecesini aç">
            {r.no ?? `#${r.kimlik}`}
          </EntityLink>
        ) : (
          (r.no ?? <NoData />)
        ),
      sortValue: (r) => r.no,
    },
    { key: 'firma', header: 'Firma', width: 'minmax(96px, 1fr)', compact: 'sub', cell: (r) => r.firma ?? <NoData />, text: (r) => r.firma ?? '', priority: 2 },
    { key: 'ted', header: 'Tedarikçi', width: 'minmax(140px, 2fr)', compact: 'sub', cell: (r) => tedarikciLink(r.tedarikci_id, r.tedarikci), text: (r) => r.tedarikci ?? '' },
    { key: 'tarih', header: 'Tarih', compact: 'sub', phoneSlot: 'meta', tur: 'tarih', cell: (r) => fmtDate(r.tarih) ?? <NoData />, sortValue: (r) => r.tarih },
  ]
  const tedCols: Column<YeniTedarikci>[] = [
    { key: 'ad', header: 'Tedarikçi', width: 'minmax(160px, 2fr)', phoneSlot: 'title', compact: 'id', cell: (r) => tedarikciLink(r.tedarikci_id, r.ad), text: (r) => r.ad ?? '', sortValue: (r) => r.ad },
    { key: 'kayit', header: 'Yeni kayıt', compact: 'value', phoneSlot: 'value', tur: 'sayi', cell: (r) => fmtInt(r.kayit), sortValue: (r) => r.kayit },
  ]
  return (
    <div className="dui-stack" data-testid={tur === 'kayit' ? 'yukleme-yeni' : 'yukleme-yeni-tedarikci'}>
      {ilk.kesik && (
        <NoticeCard kind="bilgi" title="Listede olmayan yeni kayıt var">
          {ilk.kesik}
        </NoticeCard>
      )}
      {tur === 'kayit' ? (
        <TotalList title="Yeni" label="Bu yüklemede ilk kez gelen kayıtlar" rows={satirlar as YeniKayit[]} total={ilk.toplam} columns={kayitCols} rowKey={(r) => String(r.kimlik)} mode="sekme" tabLabel="Yeni" pageSize={20} onLoadMore={dahasi} loading={q.isFetching} info={ilk.tanim} />
      ) : (
        <TotalList title="Yeni tedarikçiler" label="Bu yüklemede ilk kez görülen tedarikçiler" rows={satirlar as YeniTedarikci[]} total={ilk.toplam} columns={tedCols} rowKey={(r) => String(r.tedarikci_id)} mode="sekme" tabLabel="Yeni tedarikçiler" pageSize={20} onLoadMore={dahasi} loading={q.isFetching} info={ilk.tanim} />
      )}
    </div>
  )
}
