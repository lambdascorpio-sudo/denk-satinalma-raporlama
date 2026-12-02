/**
 * Geniş analizler (mesaj7 genis-analizler-1440-r2) — tam potansiyel: her kart bir eksik sütunu ve açacağı analizleri
 * gösterir. Kaynak: `/api/capabilities/katalog` (TEK katalog dosyası, gerçek kapsam). Örnek grafikler UYDURMA gösterimdir,
 * "örnek" damgasıyla çizilir ve gerçek sanılmaz (KAPI kararı E2b-5).
 */
import { useState } from 'react'
import { Link, useLocation } from 'react-router'
import { useApiGet } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { useFilters, filterSearch } from '../shell/filters'
import {
  Card,
  DecisionHeader,
  HBar,
  MiniTable,
  NoticeCard,
  PageFrame,
  Popover,
  Segmented,
  Skeleton,
  StatusBadge,
  fmtDec,
  fmtInt,
  fmtPct,
  type SentencePart,
  PanoSatir,
  MQ_PHONE,
  useMedia,
} from '../ui'
import { TumunuGoster, useIlkN } from './satinalma/firmaGostergeleri'
import { ZORLUK_METNI, parseKatalog, siralaEksik, type Katalog, type KatalogOrnek, type KatalogSutun, type Siralama } from './satinalma/katalog'

export function buildGenisSentence(k: Katalog): SentencePart[] {
  const { eksikSutun, acilacak, toplam, acik, kapsamDisi, hesapYok } = k.ozet
  // Kapsam dışı analiz sütun eklemekle açılmaz: "eklenirse açılır" sayısına girmez (sunucu), ayrı söylenir (Tur 5 entegre O3)
  const disi: SentencePart[] = kapsamDisi > 0
    ? [' ', { text: `${fmtInt(kapsamDisi)} analiz`, mono: true, title: 'Veri yetkinizin dışında', detail: 'Sütun kuralınız bu analizlerin dayandığı kayıtları size göstermiyor; yetki gerekiyorsa yöneticinize başvurun.' }, ' veri yetkinizin dışında.']
    : []
  // T12D: hesabı bu sürümde yazılmamış analiz de sütun eklemekle açılmaz — "eklenirse açılır"a girmez (sunucu), ayrı söylenir
  const hesapsiz: SentencePart[] = hesapYok > 0
    ? [' ', { text: `${fmtInt(hesapYok)} analiz`, mono: true, title: 'Sütun var, analiz yok', detail: 'Bu analizlerin hesabı bu sürümde yazılmadı; sütun eklemek onları açmaz.' }, ' bu sürümde hesaplanmıyor.']
    : []
  if (eksikSutun === 0)
    return kapsamDisi > 0 || hesapYok > 0
      ? [`Katalogdaki ${fmtInt(toplam)} analizden ${fmtInt(acik)} tanesi açık;`, ...hesapsiz, ...disi]
      : [`Katalogdaki ${fmtInt(toplam)} analizin tamamı açık.`]
  const parts: SentencePart[] = [
    { text: `${fmtInt(eksikSutun)} sütun`, mono: true, title: 'Eksik sütun', detail: 'Kapsamı yok ya da eşiğin altında olan katalog sütunları (Veri yol haritası).' },
    ' eklenirse ',
    { text: `${fmtInt(acilacak)} yeni analiz`, mono: true, title: 'Açılacak analiz', detail: `Katalogda ${fmtInt(toplam)} analiz var; bugün ${fmtInt(acik)} tanesi açık.` },
    ' açılır.',
  ]
  const ilk = k.eksik.slice(0, 2)
  if (ilk.length) {
    parts.push(' En hızlı kazanç: ')
    ilk.forEach((c, i) => {
      if (i) parts.push(' ve ')
      parts.push({ text: c.label, title: c.label, detail: `${fmtInt(c.analiz)} analiz · ${fmtInt(c.ekran)} ekran: ${c.ekranlar.join(', ')}.` })
    })
    parts.push('.')
  }
  return [...parts, ...hesapsiz, ...disi]
}

function ErpAdlari({ c, not }: { c: KatalogSutun; not: string | null }) {
  const satir = [
    { key: 'logo', cells: ['Logo', c.erp.logo ?? '—'] },
    { key: 'mikro', cells: ['Mikro', c.erp.mikro ?? '—'] },
    { key: 'canias', cells: ['Canias', c.erp.canias ?? '—'] },
  ]
  return (
    <Popover trigger="örnek alan adları" triggerClassName="dui-link" title={`${c.label} · örnek alan adları`}>
      <MiniTable head={['ERP', 'alan (örnek)']} rows={satir} />
      <span className="dui-card__sub">{not ?? 'Alan adları örnektir; ERP yöneticinizle teyit edin.'}</span>
    </Popover>
  )
}

/** Tur 70-B (karar: "kartlar yan yanaydı, bozuldu"): 19 analizli kart 4-4-4 satırında komşularının ~2 katı boydaydı →
 *  denge kuralı (useDengesizSatir) 14 kartı alt alta yığıyordu. Uzun liste ilk KISA_LISTE_ILK öğeyle yazılır; kalan sessiz
 *  kesilmez — "+N daha" açılır pencerede TAMAMI (kart uzamaz, satır yan yana kalır). */
export const KISA_LISTE_ILK = 4
function KisaListe({ ogeler, ayrac, baslik }: { ogeler: string[]; ayrac: string; baslik: string }) {
  if (ogeler.length <= KISA_LISTE_ILK) return <>{ogeler.join(ayrac)}</>
  return (
    <>
      {ogeler.slice(0, KISA_LISTE_ILK).join(ayrac)}
      {ayrac.trimEnd()}{' '}
      <Popover inline trigger={`+${fmtInt(ogeler.length - KISA_LISTE_ILK)} daha`} triggerClassName="dui-link" triggerLabel={`${baslik}: tümü (${fmtInt(ogeler.length)})`} title={baslik}>
        <span>{ogeler.join(ayrac)}</span>
      </Popover>
    </>
  )
}

function SutunKarti({ c, not, search }: { c: KatalogSutun; not: string | null; search: string }) {
  if (c.durum === 'kapsam_disi')
    return (
      <Card title={c.label} right={<StatusBadge kind="veri-yok">kapsam dışı</StatusBadge>}>
        {c.ozet && <span>{c.ozet}</span>}
        <span className="dui-card__sub">
          {c.kapsamNeden ?? 'veri yetkiniz bu kayıtları kapsamıyor (sütun kuralı)'} — sütun eksik değil; yetki gerekiyorsa yöneticinize başvurun.
        </span>
      </Card>
    )
  return (
    <Card
      title={c.label}
      sub={c.durum === 'kismi' ? `kısmi · kapsam ${fmtPct(c.pct) ?? '—'}` : undefined}
      right={c.oncelikli ? <StatusBadge kind="uyari" icon="tag">öncelik {c.oncelik}</StatusBadge> : <StatusBadge kind={c.durum === 'kismi' ? 'kismi' : 'kilitli'} />}
    >
      <span>{c.ozet ?? <KisaListe ogeler={c.analizler} ayrac=" · " baslik={`${c.label} · açtığı analizler`} />}</span>
      <span className="dui-card__sub">
        açar: <strong className="dui-num">{fmtInt(c.analiz)}</strong> analiz · <strong className="dui-num">{fmtInt(c.ekran)}</strong> ekran ·{' '}
        <KisaListe ogeler={c.ekranlar} ayrac=", " baslik={`${c.label} · etkilediği ekranlar`} />
        {c.zorluk !== null && ` · ${ZORLUK_METNI[c.zorluk] ?? ''}`}
      </span>
      <span className="dui-card__sub">
        <Link className="dui-link" to={{ pathname: '/analizler/veri-kapsami', search }}>
          Nasıl eklenir
        </Link>
        {' · '}
        <ErpAdlari c={c} not={not} />
      </span>
    </Card>
  )
}

function OrnekKart({ o }: { o: KatalogOrnek }) {
  const max = Math.max(1, ...o.satirlar.map((s) => s.tutarMn ?? 0), ...o.kovalar.map((k) => k.deger))
  return (
    <Card title={o.baslik} sub={o.alt ?? undefined} right={<StatusBadge kind="bos" icon="info">örnek · gerçek veri değil</StatusBadge>}>
      <div className="dui-stack" aria-label={`${o.baslik} (örnek gösterim)`}>
        {o.tur === 'cubuk'
          ? o.satirlar.map((s) => (
              <HBar key={s.etiket} label={s.etiket} value={s.tutarMn} max={max} tone="kotu" valueText={`${fmtPct(s.yuzde, { signed: true }) ?? '—'} · ${fmtDec(s.tutarMn, 2) ?? '—'}`} />
            ))
          : o.kovalar.map((k) => <HBar key={k.etiket} label={k.etiket} value={k.deger} max={max} tone={k.ton} valueText={fmtInt(k.deger)} />)}
      </div>
      {o.not && <span className="dui-card__sub">{o.not}</span>}
    </Card>
  )
}

const SIRALAMA: { value: Siralama; label: string }[] = [
  { value: 'deger', label: 'Değere göre' },
  { value: 'ekran', label: 'Ekrana göre' },
  { value: 'zorluk', label: 'Zorluğa göre' },
]

/** Tur 83: telefonda 14 sütun kartı tek sütunda 3.000 px — ilk GENIS_ILK_TELEFON kart + "Tümünü göster (n)" (sessiz kesme yok).
 *  İki sütun denenmedi: kartlar metin ağırlıklı, 160 px sütunda boyları ikiye katlanır (kazanç yok) ve PanoSatir denge
 *  kancası dengesiz satırı zaten tek sütuna yığar. */
export const GENIS_ILK_TELEFON = 4

export function GenisAnalizlerPage() {
  const { apiQuery } = useFilters()
  const { search } = useLocation()
  const keep = filterSearch(new URLSearchParams(search))
  const [sira, setSira] = useState<Siralama>('deger')
  const q = useApiGet('/api/capabilities/katalog', { query: apiQuery })
  const k = q.data !== undefined ? parseKatalog(q.data) : null
  const telefon = useMedia(MQ_PHONE)
  const eksikN = useIlkN(k ? siralaEksik(k.eksik, sira) : [], GENIS_ILK_TELEFON, telefon)
  const kapsamN = useIlkN(k?.kapsamDisi ?? [], GENIS_ILK_TELEFON, telefon)

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" etiketId="sayfa-baslik">
      <DecisionHeader
        title="Geniş analizler"
        parts={k ? buildGenisSentence(k) : []}
        rule="tam potansiyel · her kart bir sütun bekliyor · ERP alan adları örnektir"
        status={
          q.isPending ? (
            <Skeleton layout="cumle" label="Katalog yükleniyor" />
          ) : q.isError ? (
            <NoticeCard kind="hata" title="Analiz kataloğu alınamadı">
              {errorText(q.error)}
            </NoticeCard>
          ) : undefined
        }
      />
      {k && (
        <>
          <Segmented label="Sıralama" options={SIRALAMA} value={sira} onChange={setSira} />
          {k.eksik.length === 0 && k.kapsamDisi.length === 0 ? (
            <NoticeCard kind="gercek-sifir" title="Eksik sütun yok">
              Katalogdaki {fmtInt(k.ozet.toplam)} analizin hepsi açık.
            </NoticeCard>
          ) : k.eksik.length > 0 ? (
            <>
              <PanoSatir duzen="4-4-4" testId="genis-kartlar">
                {eksikN.gorunen.map((c) => (
                  <SutunKarti key={c.key} c={c} not={k.erpNotu} search={keep} />
                ))}
              </PanoSatir>
              {eksikN.fazla && (
                <div>
                  <TumunuGoster toplam={k.eksik.length} ilk={GENIS_ILK_TELEFON} tum={eksikN.tum} onClick={eksikN.degistir} birim="sütunu" testId="genis-tumu" />
                </div>
              )}
            </>
          ) : null}
          {k.kapsamDisi.length > 0 && (
            <>
              <PanoSatir duzen="4-4-4" testId="genis-kapsam-disi" label="Veri yetkinizin dışındaki sütunlar">
                {kapsamN.gorunen.map((c) => (
                  <SutunKarti key={c.key} c={c} not={k.erpNotu} search={keep} />
                ))}
              </PanoSatir>
              {kapsamN.fazla && (
                <div>
                  <TumunuGoster toplam={k.kapsamDisi.length} ilk={GENIS_ILK_TELEFON} tum={kapsamN.tum} onClick={kapsamN.degistir} birim="sütunu" testId="genis-kapsam-tumu" />
                </div>
              )}
            </>
          )}
          {k.ornekler.length > 0 && (
            <PanoSatir duzen="6-6">
              {k.ornekler.map((o) => (
                <OrnekKart key={o.key} o={o} />
              ))}
            </PanoSatir>
          )}
          <span className="dui-card__sub">
            Olgunluk: {fmtInt(k.ozet.acik)} / {fmtInt(k.ozet.toplam)} analiz açık ({fmtPct(k.ozet.olgunluk) ?? '—'})
            {k.ozet.kismi > 0 && ` · ${fmtInt(k.ozet.kismi)} kısmi`} · payda katalogdaki gerçek analiz sayısı.
          </span>
        </>
      )}
    </PageFrame>
  )
}
