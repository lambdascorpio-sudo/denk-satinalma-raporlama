/**
 * Analizler › Tesis karşılaştırma (Tur 77). Kaynak tek uç: `/api/karsilastir/tesis`. Etiket, işaret ve dayanak sunucudan;
 * ekran yalnız Fark'ı hesaplar (en yüksek - en düşük; `deger` null hesaba girmez). Veri yok 0 gösterilmez.
 * Adres: `tesis` (tekrarlı, 2-6) + `yil` (yoksa Tümü). Kapı kapalıysa AnalizlerPage bu ekrana hiç gelmez.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { buildUrl } from '../api/client'
import { useApiGet } from '../api/query'
import { ErrorBox } from '../components/ErrorBox'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useDisaAktar } from '../components/indirme'
import { parsePositiveInt, parseYear, useTesisListesi } from '../shell/filters'
import { TesisBaglantisi, karisikAdresi } from '../drawer/TesisBaglantisi'
import { FirmaYetkisiz, firmaYetkisizMi, tesisReddiMi } from './mobil/FirmaYetkisi'
import { ActionBar, Button, EmptyState, Icon, MQ_NAV_BOTTOM, MQ_PHONE, NoticeCard, PageFrame, SearchSelect, Segmented, Skeleton, fmtAmount, fmtDate, fmtInt, fmtOne, fmtPct, useMedia } from '../ui'

const EN_AZ = 2
const EN_COK = 6
const AYAR_YOLU = '/ayarlar/tesisler'
export { karisikAdresi }

interface Hucre { deger: number | null; dayanak?: string | null; kalem?: number; isaret?: 'en_iyi' | 'en_kotu' | null; not?: string; kur_yok?: number; tutar_yok?: number }
interface Olcu { anahtar: string; etiket: string; birim: string; yon: 'iyi' | 'kotu' | null; isaretli: boolean; degerler: Hucre[] }
interface Sutun { tesis_id: number; tesis: string; harf: string; firma: string; kalem: number | null }
interface Yanit {
  sutunlar: Sutun[]
  satirlar: ({ grup: string } | Olcu)[]
  ozet: { tesis_sayisi: number; firma_sayisi: number; kalem: number; son_veri: string | null }
  donem: { yil: number | null; ilk: string | null; son: string | null; tarihsiz_kalem: number; kural: string }
  yillar: number[]
  atanmamis: { kalem: number; tutar_try: number | null; tum_donem_kalem: number }
  karisik: { siparis: number; sutunlar: { harf: string; siparis: number; tutar_try: number | null }[] }
  basis: Record<string, unknown>
}
interface Grup { ad: string; olculer: Olcu[] }

export function olcuMetni(v: number | null, birim: string): string {
  if (v === null) return 'veri yok'
  if (birim === 'TL') return fmtAmount(v, 'TL') ?? 'veri yok'
  if (birim === 'gün') return `${fmtOne(v)} gün`
  if (birim === '%') return fmtPct(v) ?? 'veri yok'
  return fmtInt(v) ?? 'veri yok'
}

/** En yüksek - en düşük. Dolu değer ikiden azsa ölçülemez ("—"); boş hücre hesaba girmez, adı altta söylenir. */
export function farkHesapla(o: Olcu, sutunlar: readonly Sutun[]): { metin: string; alt: string } {
  const dolu = o.degerler.flatMap((h, i) => (h.deger === null ? [] : [{ v: h.deger, harf: sutunlar[i]?.harf ?? '' }]))
  const bos = o.degerler.flatMap((h, i) => (h.deger === null ? [sutunlar[i]?.harf ?? ''] : []))
  const bosMetni = bos.length ? `${bos.join(', ')} veri yok` : ''
  const [ilk, ...kalan] = dolu
  if (!ilk || !kalan.length) return { metin: '—', alt: bosMetni }
  const yuksek = kalan.reduce((a, b) => (b.v > a.v ? b : a), ilk)
  const dusuk = kalan.reduce((a, b) => (b.v < a.v ? b : a), ilk)
  const fark = yuksek.v - dusuk.v
  const deger = o.birim === '%' ? `${fmtOne(fark)} puan` : olcuMetni(fark, o.birim)
  return { metin: deger, alt: [`${yuksek.harf} - ${dusuk.harf}`, bosMetni].filter(Boolean).join(' · ') }
}

function gruplar(satirlar: Yanit['satirlar']): Grup[] {
  const out: Grup[] = []
  for (const s of satirlar) {
    if ('grup' in s) out.push({ ad: s.grup, olculer: [] })
    else out[out.length - 1]?.olculer.push(s)
  }
  return out
}

/** K12: hesaplanan genişlik ve ızgara değişkeni satır içi stil yazılmaz; öğeye bağlanınca yazılır (CSP uyumlu, React her çizimde tazeler). */
const stilYaz = (ad: string, deger: string | number) => (el: HTMLElement | null) => {
  el?.style.setProperty(ad, String(deger))
}

function HucreIcerik({ h, olcu, tavan }: { h: Hucre; olcu: Olcu; tavan: number }) {
  const ek = [h.kur_yok ? `kur yok ${fmtInt(h.kur_yok)}` : null, h.tutar_yok ? `tutar yok ${fmtInt(h.tutar_yok)}` : null, h.not && h.not !== 'veri yok' ? h.not : null].filter(Boolean)
  // Sunucunun dayanağı yalın sayı yazar; ekranın sayı biçimiyle aynı olsun
  const dayanak = h.dayanak?.replace(/\d{4,}/g, (x) => fmtInt(Number(x)) ?? x)
  const alt = [dayanak, ...ek].filter(Boolean).join(' · ')
  if (h.deger === null) {
    return (
      <div className="dui-tk-hucre dui-tk-hucre--yok">
        <span className="dui-tk-etiket">veri yok</span>
        {alt && <span className="dui-tk-etiket dui-tk-dayanak">{alt}</span>}
      </div>
    )
  }
  const oran = olcu.birim === '%' ? h.deger : tavan > 0 ? (h.deger / tavan) * 100 : 0
  const sinif = h.isaret === 'en_iyi' ? ' dui-tk-hucre--iyi' : h.isaret === 'en_kotu' ? ' dui-tk-hucre--kotu' : ''
  return (
    <div className={`dui-tk-hucre${sinif}`}>
      <span className="dui-tk-satir">
        <span className="dui-tk-deger">{olcuMetni(h.deger, olcu.birim)}</span>
        {h.isaret === 'en_iyi' && <span className="dui-tk-isaret"><Icon name="check" size={12} /> en iyi</span>}
        {h.isaret === 'en_kotu' && <span className="dui-tk-isaret"><Icon name="triangle-alert" size={12} /> en kötü</span>}
      </span>
      <span className="dui-tk-cubuk"><span ref={stilYaz('width', `${Math.min(100, Math.max(0, oran))}%`)} /></span>
      <span className="dui-tk-dayanak">{alt}</span>
    </div>
  )
}

const tavanBul = (o: Olcu) => Math.max(0, ...o.degerler.map((h) => h.deger ?? 0))
const yonMetni = (o: Olcu) => (o.yon === 'kotu' ? 'düşük olan iyi' : o.yon === 'iyi' ? 'yüksek olan iyi' : 'yön işareti yok')

function Izgara({ v, kaldir, ekle }: { v: Yanit; kaldir: (id: number) => void; ekle: React.ReactNode }) {
  const n = v.sutunlar.length
  return (
    <section className="dui-tk-izgara" role="table" aria-label="Tesis karşılaştırma ızgarası" ref={stilYaz('--dui-tk-n', n)}>
      <div className="dui-tk-ust" role="row">
        <div className="dui-tk-sol">{ekle}</div>
        {v.sutunlar.map((s) => (
          <div key={s.tesis_id} className="dui-tk-baslik" role="columnheader">
            <span className="dui-tk-harf">{s.harf}</span>
            <span className="dui-tk-ad"><strong><TesisBaglantisi id={s.tesis_id}>{s.tesis}</TesisBaglantisi></strong><span className="dui-tk-dayanak">{olcuMetni(s.kalem, 'adet')} kalem</span></span>
            <Button icon="x" label={`${s.harf} sütununu çıkar`} disabled={n <= EN_AZ} onClick={() => kaldir(s.tesis_id)} />
          </div>
        ))}
        <div className="dui-tk-fark" role="columnheader"><strong>Fark</strong><span className="dui-tk-dayanak">En yüksek - en düşük</span></div>
      </div>
      {gruplar(v.satirlar).map((g) => (
        <div key={g.ad} className="dui-tk-grup-kutu" role="rowgroup" ref={stilYaz('--dui-tk-grup', g.olculer.length)}>
          <div className="dui-tk-grup">{g.ad}</div>
          {g.olculer.map((o) => {
            const f = farkHesapla(o, v.sutunlar)
            return (
              <div key={o.anahtar} className="dui-tk-olcu" role="row">
                <div className="dui-tk-sol" role="rowheader"><strong>{o.etiket}</strong><span className="dui-tk-dayanak">{yonMetni(o)}</span></div>
                {o.degerler.map((h, i) => (
                  <div key={v.sutunlar[i]?.tesis_id ?? i} role="cell"><HucreIcerik h={h} olcu={o} tavan={tavanBul(o)} /></div>
                ))}
                <div className="dui-tk-fark" role="cell"><strong className="dui-tk-deger">{f.metin}</strong><span className="dui-tk-dayanak">{f.alt}</span></div>
              </div>
            )
          })}
        </div>
      ))}
    </section>
  )
}

function Kartlar({ v, kaldir, ekle }: { v: Yanit; kaldir: (id: number) => void; ekle: React.ReactNode }) {
  const tum = gruplar(v.satirlar)
  const [secili, setSecili] = useState(tum[0]?.ad ?? '')
  const grup = tum.find((g) => g.ad === secili) ?? tum[0]
  return (
    <>
      <nav className="dui-tk-cipler" aria-label="Seçili tesisler">
        {v.sutunlar.map((s) => {
          const ayrac = s.tesis.indexOf(' - ')
          return (
            <div key={s.tesis_id} className="dui-tk-cip">
              <span className="dui-tk-ad"><span className="dui-tk-deger"><span className="dui-tk-vurgu">{s.harf}</span> <TesisBaglantisi id={s.tesis_id} title={s.tesis}>{ayrac > 0 ? s.tesis.slice(0, ayrac) : s.tesis}</TesisBaglantisi></span>{ayrac > 0 && <span className="dui-tk-dayanak">{s.tesis.slice(ayrac + 3)}</span>}</span>
              <Button icon="x" label={`${s.harf} sütununu çıkar`} disabled={v.sutunlar.length <= EN_AZ} onClick={() => kaldir(s.tesis_id)} />
            </div>
          )
        })}
        {v.sutunlar.length < EN_COK && ekle}
      </nav>
      <Segmented label="Ölçü grubu" value={grup?.ad ?? ''} options={tum.map((g) => ({ value: g.ad, label: g.ad }))} onChange={setSecili} />
      <div className="dui-tk-kartlar">
        {grup?.olculer.map((o) => {
          const f = farkHesapla(o, v.sutunlar)
          return (
            <section key={o.anahtar} className="dui-tk-kart">
              <header className="dui-tk-kart__bas"><span><strong>{o.etiket}</strong> <span className="dui-tk-dayanak">{yonMetni(o)}</span></span><span className="dui-tk-kart__fark"><span className="dui-tk-deger">{f.metin}</span>{f.metin !== '—' && ' fark'}<span className="dui-tk-dayanak">{f.alt}</span></span></header>
              {o.degerler.map((h, i) => (
                <div key={v.sutunlar[i]?.tesis_id ?? i} className="dui-tk-kart__satir"><span className="dui-tk-harf">{v.sutunlar[i]?.harf}</span><HucreIcerik h={h} olcu={o} tavan={tavanBul(o)} /></div>
              ))}
            </section>
          )
        })}
      </div>
    </>
  )
}

function Notlar({ v, ids, yil, firma }: { v: Yanit; ids: readonly number[]; yil: number | null; firma: number | null }) {
  const { donem: d, atanmamis: a, karisik: k } = v
  const araligi = [fmtDate(d.ilk), fmtDate(d.son)].filter(Boolean).join(' - ')
  const tutar = (t: number | null) => (t === null ? 'veri yok' : olcuMetni(t, 'TL'))
  return (
    <section className="dui-tk-notlar" aria-label="Karşılaştırma notları">
      <article className="dui-tk-not">
        <h2>Dönem kuralı</h2>
        <div className="dui-tk-not__ic">
          <div className="dui-tk-not__sayi"><span className="dui-tk-buyuk">{d.yil ?? 'Tümü'}</span><span className="dui-tk-dayanak">{araligi || 'tarih yok'}</span></div>
          <p>
            <span className="dui-tk-ana">Yıl, sipariş tarihinden (yoksa onay tarihinden) seçilir. </span>
            Tarihi boş {fmtInt(d.tarihsiz_kalem) ?? 'veri yok'} kalem hiçbir yıla girmez.
            <span className="dui-tk-ek"> Gecikme, tesisin firmasının son veri tarihine göre hesaplanır. En iyi ve en kötü yalnız yönü anlamlı ölçüde, tüm tesisler ölçülebiliyorsa verilir.</span>
          </p>
        </div>
      </article>
      <article className="dui-tk-not">
        <h2>Atanmamış kalem</h2>
        <div className="dui-tk-not__ic">
          <div className="dui-tk-not__sayi"><span className="dui-tk-buyuk dui-tk-uyari">{fmtInt(a.kalem) ?? 'veri yok'}</span><span className="dui-tk-dayanak">kalem, {tutar(a.tutar_try)}</span></div>
          <p>
            <span className="dui-tk-ana">Seçili tesislerin firmalarında tesis kodu boş. Hiçbir sütuna girmez, Fark'a da katılmaz. </span>
            Tüm dönemlerde {fmtInt(a.tum_donem_kalem) ?? 'veri yok'} kalem. <Link className="dui-link" to={AYAR_YOLU}>Ayarlar › Tesisler</Link>
          </p>
        </div>
      </article>
      <article className="dui-tk-not">
        <h2>Karışık sipariş</h2>
        <div className="dui-tk-not__ic">
          <div className="dui-tk-not__sayi"><span className="dui-tk-buyuk">{fmtInt(k.siparis) ?? 'veri yok'}</span><span className="dui-tk-dayanak">{k.sutunlar.length ? `sipariş, ${k.sutunlar.map((s) => s.harf).join(', ')} tesisinde` : 'sipariş'}</span></div>
          <p>
            <span className="dui-tk-ana">Sipariş kalem bazında bölünür; her tesis kendi kaleminin tutarını alır. </span>
            {k.sutunlar.map((s) => `${s.harf} ${tutar(s.tutar_try)}`).join(', ')}
            {k.siparis > 0 && <>{k.sutunlar.length > 0 && '. '}<Link className="dui-link" to={{ pathname: '/siparisler', search: karisikAdresi(ids, yil, firma) }}>Karışık siparişleri aç</Link></>}
          </p>
        </div>
      </article>
    </section>
  )
}

export function TesisKarsilastirPage() {
  const [sp, setSp] = useSearchParams()
  // Kabuk çubuğundaki firma: uca gitmez (uç tesis kimliğiyle çalışır), seçici ve seçim bu firmanın tesislerine iner
  const firma = parsePositiveInt(sp.get('firma'))
  const liste = useTesisListesi(firma, null, true)
  // Aynı istek, önbellekten: liste kancası hatanın türünü taşımaz; yetkisiz firma "alınamadı" diye gösterilmesin
  const listeYaniti = useApiGet('/api/analytics/tesisler', { query: { company_id: firma ?? undefined, year: undefined } })
  const [dusen, setDusen] = useState(0)
  const telefon = useMedia(MQ_PHONE)
  const tablet = useMedia(MQ_NAV_BOTTOM)
  const orta = useMedia('(max-width: 1279px)')
  const kok = useRef<HTMLDivElement>(null)
  const hamTesis = JSON.stringify(sp.getAll('tesis'))
  const ids = useMemo(() => [...new Set((JSON.parse(hamTesis) as string[]).map(parsePositiveInt).filter((x): x is number => x !== null))], [hamTesis])
  const yil = parseYear(sp.get('yil'))
  // Firma seçiliyken liste gelmeden ya da seçim firmaya inmeden uç sorulmaz: ekranda firmadan bağımsız sonuç görünmez
  const disarida = firma !== null && liste.yuklendi ? ids.filter((id) => !liste.tesisler.some((t) => t.id === id)) : []
  const firmaBekliyor = firma !== null && (!liste.yuklendi || disarida.length > 0)
  // Kapı cevabı gelmeden uç sorulmaz: kapalı kurulumda sekme adresi açılınca boşuna 400 dönmesin
  const gecerli = liste.yuklendi && liste.acik && ids.length >= EN_AZ && ids.length <= EN_COK && !firmaBekliyor
  const sorgu = { tesis: ids, yil: yil ?? undefined }
  const q = useApiGet('/api/karsilastir/tesis', { query: sorgu }, { enabled: gecerli })
  const v = q.data as unknown as Yanit | undefined
  const da = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: gecerli ? buildUrl('/api/karsilastir/tesis.xlsx', null, sorgu) : null })
  const excel = useExcelEylemi(da, { sayi: `${ids.length} tesis`, testId: 'tesis-karsilastir-excel' })

  const tesisYaz = (yeni: number[], replace = false) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev)
      n.delete('tesis')
      for (const id of yeni) n.append('tesis', String(id))
      return n
    }, { replace })

  // Firma değişince dışarıda kalan tesisler seçimden düşer, sessiz değil: kaç tesisin düştüğü ekranda yazılır
  const disaridaImza = disarida.join(',')
  // Bildirim sayısı render sırasında ayarlanır (etkide setState yok): firma değişince sıfırlanır, yeni dışarıda kalan küme yazılır
  const [iz, setIz] = useState({ firma, imza: '' })
  if (iz.firma !== firma || iz.imza !== disaridaImza) {
    setIz({ firma, imza: disaridaImza })
    if (iz.firma !== firma) setDusen(0)
    if (disaridaImza && iz.imza !== disaridaImza) setDusen(disarida.length)
  }
  useEffect(() => {
    if (!disaridaImza) return
    const cikan = disaridaImza.split(',').map(Number)
    tesisYaz(ids.filter((id) => !cikan.includes(id)), true)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- yalnız dışarıda kalan küme değişince
  }, [disaridaImza])

  // Adres boşsa en çok kalemli üç tesis; adrese yazılır, bağlantı paylaşılınca aynı seçim açılır
  const { tesisler, yuklendi } = liste
  const varsayilanGerek = yuklendi && ids.length === 0 && tesisler.length >= EN_AZ
  useEffect(() => {
    if (!varsayilanGerek) return
    const sirali = [...tesisler].sort((a, b) => (b.kalem ?? -1) - (a.kalem ?? -1))
    tesisYaz(sirali.slice(0, 3).map((t) => t.id), true)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- yalnız boş adres tek kez doldurulur
  }, [varsayilanGerek])

  // Ekrana oturma: kök, üst kabuğun altından alt gezinmenin üstüne kadar (ana alanın alt boşluğu onu taşır); iç kaydırma yok
  useEffect(() => {
    const olc = () => {
      const el = kok.current
      if (!el) return
      let alt = 0
      for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
        const c = getComputedStyle(p)
        alt += (parseFloat(c.paddingBottom) || 0) + (parseFloat(c.marginBottom) || 0)
      }
      el.style.setProperty('--dui-tk-h', `${Math.max(0, window.innerHeight - (el.getBoundingClientRect().top + window.scrollY) - alt)}px`)
    }
    olc()
    window.addEventListener('resize', olc)
    return () => window.removeEventListener('resize', olc)
  })

  const secenekler = tesisler.filter((t) => !ids.includes(t.id)).map((t) => ({ value: String(t.id), label: t.etiket }))
  const ekle = (
    <SearchSelect
      value=""
      options={secenekler}
      label={`Tesis ekle, en çok ${EN_COK}`}
      placeholder="Tesis ekle"
      trigger={<><Icon name="plus" size={14} /> {telefon ? '' : 'Tesis ekle'}</>}
      disabled={ids.length >= EN_COK || !secenekler.length}
      testId="tesis-ekle"
      onChange={(d) => { const id = parsePositiveInt(d); if (id !== null) { setDusen(0); tesisYaz([...ids, id]) } }}
    />
  )
  const kaldir = (id: number) => { setDusen(0); tesisYaz(ids.filter((x) => x !== id)) }
  const yilYaz = (d: string) => setSp((prev) => { const n = new URLSearchParams(prev); if (d === 'tum') n.delete('yil'); else n.set('yil', d); return n })
  // Adresteki yıl yanıtın yılları arasında olmasa da (veri yok) seçili görünür
  const yillar = new Set([...(v?.yillar ?? []), ...(yil !== null ? [yil] : [])])
  const yilSecenek = [...yillar].sort((a, b) => a - b).map((y) => ({ value: String(y), label: String(y) })).concat({ value: 'tum', label: 'Tümü' })
  const kartKip = telefon || (v ? (orta && v.sutunlar.length >= 5) || (tablet && v.sutunlar.length >= 4) : false)

  let govde: React.ReactNode
  if (liste.hata && firmaYetkisizMi(listeYaniti.error, firma !== null)) govde = <FirmaYetkisiz hata={listeYaniti.error} />
  else if (liste.hata) govde = <NoticeCard kind="hata" title="Tesis listesi alınamadı">Ekranda eski sayı bırakılmaz.</NoticeCard>
  else if (ids.length > EN_COK) govde = <NoticeCard kind="hata" title={`En çok ${EN_COK} tesis karşılaştırılır`} action={<Button onClick={() => tesisYaz(ids.slice(0, EN_COK))}>İlk altı tesisle aç</Button>}>Adreste {ids.length} tesis var.</NoticeCard>
  else if (!gecerli && (!yuklendi || firmaBekliyor)) govde = <Skeleton layout="kart" adet={1} label="Tesisler yükleniyor" />
  else if (!gecerli && tesisler.length < EN_AZ) {
    govde = firma !== null
      ? <NoticeCard kind="veri-yok" title="Bu firmada karşılaştırılacak en az iki tesis yok">Başka bir firma seçin ya da firma süzgecini kaldırın.</NoticeCard>
      : <NoticeCard kind="veri-yok" title="Karşılaştıracak en az iki tesis gerekir">Yetkinizdeki tesis sayısı karşılaştırma için yetmiyor.</NoticeCard>
  }
  else if (!gecerli) govde = <NoticeCard kind="veri-yok" title="En az iki tesis seçin" action={<span className="dui-tk-ekle">{ekle}</span>}>Karşılaştırma için bir tesis daha gerekir.</NoticeCard>
  else if (q.isPending) govde = <Skeleton layout="kart" adet={1} label="Karşılaştırma yükleniyor" />
  else if (q.isError && tesisReddiMi(q.error)) {
    // Süzgeç adreste durduğu için "Tekrar dene" aynı reddi döndürür: tek çıkış seçimi sıfırlamak, varsayılan yetkili tesislerden yeniden kurulur
    govde = <EmptyState kind="yetki-yok" title="Bu tesis için yetkiniz yok" testId="tesis-yetkisiz" action={{ label: 'Seçimi sıfırla', onClick: () => tesisYaz([]) }}>Adresteki seçim yetkiniz dışındaki bir tesisi gösteriyor. Veriyi kendi yetkinizle görürsünüz; yetki gerekiyorsa yöneticinize başvurun.</EmptyState>
  }
  else if (q.isError) govde = <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
  else if (v) govde = kartKip ? <Kartlar v={v} kaldir={kaldir} ekle={ekle} /> : <Izgara v={v} kaldir={kaldir} ekle={ekle} />

  return (
    <PageFrame
      density="pano"
      className="page dui-listpage dui-listpage--pano dui-pano"
      testId="tesis-karsilastir-sayfa"
      baslik="Tesis karşılaştırma"
      eylemler={<ActionBar eylemler={{ excel, pdf: { onClick: () => window.print() } }} label="Tesis karşılaştırma eylemleri" />}
    >
      <div ref={kok} className="dui-tk">
        <header className="dui-tk-bas">
          <span className="dui-tk-dayanak">{v ? <>{fmtInt(v.ozet.tesis_sayisi)} / {EN_COK} tesis · {fmtInt(v.ozet.firma_sayisi)} firma · {fmtInt(v.ozet.kalem)} kalem · son veri {fmtDate(v.ozet.son_veri) ?? 'veri yok'}</> : null}</span>
          <span className="dui-tk-bas__sag">
            <Link className="dui-link" to={AYAR_YOLU}>Tesis adları</Link>
            <Segmented label="Yıl" value={yil !== null ? String(yil) : 'tum'} options={yilSecenek} onChange={yilYaz} />
          </span>
        </header>
        {dusen > 0 && <p className="dui-tk-bilgi" role="status">Seçim güncellendi: {fmtInt(dusen)} tesis bu firmada olmadığı için çıkarıldı.</p>}
        {govde}
        {gecerli && v && !q.isError && <Notlar v={v} ids={ids} yil={yil} firma={firma} />}
      </div>
    </PageFrame>
  )
}
