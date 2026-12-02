import { useLocation, useNavigate } from 'react-router'
import { errorText } from '../components/ErrorBox'
import { buildUrl } from '../api/client'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useFilters } from '../shell/filters'
import { useCurrentUser } from '../auth/MeContext'
import { filterSearch } from '../shell/filters'
import {
  Card,
  CoverageMeter,
  DecisionHeader,
  Icon,
  LockedPanel,
  NoticeCard,
  Skeleton,
  StatusBadge,
  fmtInt,
  fmtOne,
  type SentencePart,
  PanoSatir,
  ActionBar,
  PageFrame,
  MQ_PHONE,
  useMedia,
} from '../ui'
import { blockingField, useCaps, type CapAnalysis, type CapField, type Caps } from './satinalma/kapsam'
import { TumunuGoster, useIlkN } from './satinalma/firmaGostergeleri'

/** Tur 60-E (1366'da sayfa ~2.800 px): “Alanlar ve kapsamı” ilk ALAN_ILK alanla (doluluğa göre sıralı), her durum grubu ilk
 *  GRUP_ILK analiz kartıyla açılır (telefonda GRUP_ILK_TELEFON); kalan sessiz kesilmez — “Tümünü göster (N)”. */
// Tur 70-B (karar: "kartlar yan yanaydı, bozuldu"): 10 alanla kart ~400 px, yanındaki "Sıradaki adımlar" ~200 px → denge
// kuralı satırı alt alta yığıyordu. İlk 5 alan (kalanı aynı "Tümünü göster" ile) iki kartı yan yana, boyca yakın tutar
// (6 alanla 1920’de fark 93 px — eşiğin hemen altı, kırılgan).
export const ALAN_ILK = 5
export const GRUP_ILK = 6
export const GRUP_ILK_TELEFON = 3

// ── Veri ────────────────────────────────────────────────────────────────────

export interface NextStep {
  action: string
  field: string
  unlocks: string[]
  improves: string[]
}

/**
 * "Sıradaki en verimli adım": kapalı/kısmi analizlerin darboğaz alanı aynı eylemde birleşir;
 * bir eylemin açacağı (kapalı→açık/kısmi) ve iyileştireceği (kısmi) analizler SAYILIR, tahmin edilmez.
 */
export function nextSteps(caps: Caps): NextStep[] {
  const m = new Map<string, NextStep>()
  for (const a of caps.analyses) {
    if (a.status === 'acik' || a.status === 'kapsam_disi') continue   // veri yetkisi dışı: içeri aktarmak açmaz
    const f = blockingField(a)
    const action = f?.action ?? a.action
    if (!action) continue
    const s = m.get(action) ?? { action, field: f?.label ?? '', unlocks: [], improves: [] }
    ;(a.status === 'kapali' ? s.unlocks : s.improves).push(a.title)
    m.set(action, s)
  }
  return [...m.values()].sort((x, y) => y.unlocks.length - x.unlocks.length || y.improves.length - x.improves.length)
}

export function buildKapsamSentence(caps: Caps): SentencePart[] {
  const { acik, kismi, kapali } = caps.summary
  const total = caps.analyses.length
  if (!total) return []
  const parts: SentencePart[] = ['İçeri aktardığınız veriyle ', `${fmtInt(total)} analizin `]
  parts.push({ text: `${fmtInt(acik) ?? 'veri yok'}’i tam`, mono: true, title: 'Açık', detail: 'Gereken her alan eşiğin üstünde dolu.' })
  parts.push(', ', { text: `${fmtInt(kismi) ?? 'veri yok'}’i kısmi`, mono: true, tone: (kismi ?? 0) > 0 ? 'uyari' : 'notr', title: 'Kısmi', detail: 'Gereken alanlardan biri eşiğin altında; eksik kısım hesaba girmez, yüzdesi yazılır.' })
  parts.push(' çalışıyor')
  if ((kapali ?? 0) > 0) {
    parts.push(', ', { text: `${fmtInt(kapali)}’i kapalı`, mono: true, tone: 'uyari', title: 'Kapalı', detail: 'Gereken alanlardan biri hiç dolu değil; analiz çizilmez, uydurulmaz.' })
  }
  const disi = caps.summary.kapsamDisi ?? 0
  if (disi > 0) {
    parts.push(', ', {
      text: `${fmtInt(disi)}’i veri yetkinizin dışında`,
      mono: true,
      title: 'Veri yetkinizin dışında',
      detail: 'Sütun kuralınız bu kayıtları size göstermiyor; veri içeri aktarılmış olabilir. Kapalı değildir, dosya yüklemek açmaz.',
    })
  }
  const first = nextSteps(caps)[0]
  if (first) parts.push('. Sıradaki adım: ', { text: first.field || first.action, title: 'Sıradaki adım', detail: first.action })
  parts.push('.')
  return parts
}

const pctText = (f: CapField) => (f.pct === null ? 'veri yok' : `%${fmtOne(f.pct)}`)

// ── Ekran ──────────────────────────────────────────────────────────────────

export function VeriKapsamiPage() {
  const { caps, query } = useCaps()
  const me = useCurrentUser()
  const { search } = useLocation()
  const isAdmin = me.role === 'admin'
  const steps = caps ? nextSteps(caps) : []
  const by = (s: CapAnalysis['status']) => caps?.analyses.filter((a) => a.status === s) ?? []
  const fields = caps ? [...caps.standard, ...caps.registry].sort((a, b) => (b.pct ?? -1) - (a.pct ?? -1)) : []
  const navigate = useNavigate()
  // Mesaj 40: "İçeri aktar" eylem çubuğunda (sayfanın tek birincil eylemi; yalnız yönetici)
  const iceriAktar = () => void navigate({ pathname: '/iceri-aktar', search: filterSearch(new URLSearchParams(search)) })
  // Tur 60-A: pano Excel'i (Özet · Sıradaki adımlar · Alanlar · durum bölümleri ayrı sayfa) herkese; İçeri aktar yalnız yönetici
  const { apiQuery } = useFilters()
  const da = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: buildUrl('/api/export/veri-kapsami.xlsx', null, apiQuery) })
  const excel = useExcelEylemi(da, { sayi: 'Her bölüm ayrı sayfa', testId: 'kapsam-excel' })
  const eylemler = (
    <ActionBar
      eylemler={{ excel }}
      ozel={isAdmin ? [{ anahtar: 'iceri-aktar', ad: 'İçeri aktar', ikon: 'download', onClick: iceriAktar, birincil: true, testId: 'kapsam-iceri-aktar' }] : undefined}
      label="Veri kapsamı eylemleri"
    />
  )

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" eylemler={eylemler}>
      <DecisionHeader
        title="Veri kapsamı"
        parts={caps ? buildKapsamSentence(caps) : []}
        rule="Ne kadar veri, o kadar çıktı. Kural: açık = gereken her alan eşiğin üstünde · kısmi = biri eşiğin altında · kapalı = biri hiç yok."
        status={
          query.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : query.isError ? (
            <NoticeCard kind="hata" title="Veri kapsamı alınamadı">
              {errorText(query.error)}
            </NoticeCard>
          ) : !caps ? (
            <NoticeCard kind="hata" title="Sunucu kapsam bilgisini tanınmayan biçimde gönderdi" />
          ) : undefined
        }
      />
      {caps && (
        <>
          <PanoSatir>
            <Card title={<><Icon name="route" /> Sıradaki en verimli adımlar</>} sub="kapalı ya da kısmi analizlerin darboğaz alanından">
              {steps.length === 0 && (caps.summary.kapsamDisi ?? 0) > 0 ? (
                <NoticeCard kind="veri-yok" title="İçeri aktarmayla açılacak analiz yok">
                  {fmtInt(caps.summary.kapsamDisi)} analiz veri yetkinizin dışında; dosya yüklemek onları açmaz.
                </NoticeCard>
              ) : steps.length === 0 ? (
                <NoticeCard kind="gercek-sifir" title="Bütün analizler açık" />
              ) : (
                <ol className="dui-stack">
                  {steps.slice(0, 5).map((s) => (
                    <li key={s.action}>
                      <strong>{s.action}</strong>
                      <span className="dui-card__sub">
                        {' '}
                        {s.unlocks.length > 0 && `+${fmtInt(s.unlocks.length)} analiz açılır (${s.unlocks.join(', ')})`}
                        {s.unlocks.length > 0 && s.improves.length > 0 && ' · '}
                        {s.improves.length > 0 && `kısmi → daha dolu: ${s.improves.join(', ')}`}
                      </span>
                    </li>
                  ))}
                </ol>
              )}
            </Card>
            <Card
              title="Alanlar ve kapsamı"
              sub={Object.entries(caps.bases)
                .map(([, b]) => (b.kapsamDisi ? `${b.label ?? ''}: veri yetkinizin dışında` : `${fmtInt(b.total) ?? '—'} ${b.label ?? ''}`))
                .join(' · ')}
            >
              <AlanListesi fields={fields} />
            </Card>
          </PanoSatir>
          <Section title="Açılmayı bekleyen" rows={by('kapali')} note="bir dosya veya bir sütun uzakta" />
          <Section title="Veri yetkinizin dışında" rows={by('kapsam_disi')} note="sütun kuralı bu kayıtları size göstermiyor; kapalı değil, yükleme gerekmez" />
          <Section title="Kısmi" rows={by('kismi')} note="eksik kısım hesaba girmez, yüzdesi yazılır" />
          <Section title="Açık" rows={by('acik')} note="bu veriyle tam çalışıyor" />
        </>
      )}
    </PageFrame>
  )
}

function FieldRow({ f }: { f: CapField }) {
  return (
    <>
      <dt>
        {f.label}
        {f.source && f.source !== 'standart' && (
          <>
            {' '}
            <StatusBadge kind="normal">{f.source}</StatusBadge>
          </>
        )}
      </dt>
      <dd>{f.kapsamDisi ? <StatusBadge kind="veri-yok">kapsam dışı</StatusBadge> : <CoverageMeter pct={f.pct} label={f.label} />}</dd>
    </>
  )
}

function AlanListesi({ fields }: { fields: CapField[] }) {
  const ilkN = useIlkN(fields, ALAN_ILK)
  return (
    <>
      <dl className="dui-kv" data-testid="kapsam-alanlar">
        {ilkN.gorunen.map((f) => (
          <FieldRow key={f.field} f={f} />
        ))}
      </dl>
      {ilkN.fazla && <TumunuGoster toplam={fields.length} ilk={ALAN_ILK} tum={ilkN.tum} onClick={ilkN.degistir} birim="alanı" testId="kapsam-alanlar-tumu" />}
    </>
  )
}

function Section({ title, rows, note }: { title: string; rows: CapAnalysis[]; note: string }) {
  const telefon = useMedia(MQ_PHONE)
  const ilk = telefon ? GRUP_ILK_TELEFON : GRUP_ILK
  const ilkN = useIlkN(rows, ilk)
  if (rows.length === 0) return null
  return (
    <section aria-label={title} className="dui-stack">
      <h2 className="dui-card__title">
        {title} <span className="dui-num">{fmtInt(rows.length)}</span> <span className="dui-card__sub">{note}</span>
      </h2>
      <PanoSatir duzen="4-4-4">
        {ilkN.gorunen.map((a) => (
          <AnalysisCard key={a.key} a={a} />
        ))}
      </PanoSatir>
      {ilkN.fazla && (
        <div>
          <TumunuGoster toplam={rows.length} ilk={ilk} tum={ilkN.tum} onClick={ilkN.degistir} birim="analizi" testId={`kapsam-grup-tumu-${rows[0]!.status}`} />
        </div>
      )}
    </section>
  )
}

function AnalysisCard({ a }: { a: CapAnalysis }) {
  const f = blockingField(a)
  const badge =
    a.status === 'kapali' ? (
      <StatusBadge kind="kilitli">kapalı</StatusBadge>
    ) : a.status === 'kapsam_disi' ? (
      <StatusBadge kind="veri-yok">kapsam dışı</StatusBadge>
    ) : a.status === 'kismi' ? (
      <StatusBadge kind="kismi">kısmi {f ? pctText(f) : ''}</StatusBadge>
    ) : (
      <StatusBadge kind="gercek-sifir">açık</StatusBadge>
    )
  return (
    <Card title={a.title} right={badge} gap="tight">
      <dl className="dui-kv">
        {a.requires.map((r) => (
          <FieldRow key={r.field} f={r} />
        ))}
      </dl>
      {a.status === 'kapali' && f && (
        <LockedPanel inline need={<>{f.label} sütunu</>}>
          {f.action ?? a.action}
        </LockedPanel>
      )}
      {a.status === 'kismi' && f?.action && <span className="dui-card__sub">{f.action}</span>}
      {a.status === 'kapsam_disi' && <span className="dui-card__sub">{a.kapsamDisi ?? 'veri yetkiniz bu kayıtları kapsamıyor (sütun kuralı)'} — “kayıt yok” demek değildir.</span>}
      {a.thresholdPct !== null && <span className="dui-card__sub">eşik %{fmtOne(a.thresholdPct)}</span>}
    </Card>
  )
}
