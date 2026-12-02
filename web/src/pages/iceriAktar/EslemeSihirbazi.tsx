/**
 * Tur 20B — Mesaj 16 eşleme sihirbazı parçaları (m16-esleme-1440/820/390 · m16-saglama · m16-esleme-haller):
 *   DosyaIzgarasi — dosyanın sayfa görünümü (≤200 örnek satır, sabit başlık + ilk sütun, sütun vurgusu, süzgeç, örnekleme)
 *   SutunKarti    — sütun kimlik kartı (tür, doluluk, farklı, aralık, en sık 5, desen ipuçları, benzerlik)
 *   SaglamaBlogu  — çarpım · tarih · satır toplamı · kayıt kartı (Tur 22C: alt çubukta SaglamaSatiri + (i) ile açılır)
 *   YerDegistirmeOnerisi — yalnız istisnada görünen "B ↔ E değiştir" önerisi
 *   KritikOnay    — "Kritik alanları gördüm" (yalnız OTOMATİK eşlenen kritik alanlar)
 * Değerler sunucudan (dosyanın TAMAMI); sunucu vermediyse önizleme satırlarından ve bunu açıkça söyler. DB/dosya metni
 * yalnız React metin düğümü olarak girer (kaçışlı).
 */
import { useId, useState, type ReactNode } from 'react'
import type { KurSaglamasi, OrnekSatir, SihirbazVerisi, SutunKartiVerisi } from '../../api/sihirbaz'
import { Button, Card, Checkbox, Chip, HBar, Icon, LinkButton, EmptyState, MiniTable, NoticeCard, Num, SearchSelect, Segmented, SheetGrid, StatusBadge, type SheetColumn, type SheetRow, fmtAmount, fmtAnlamli, fmtDate, fmtDec, fmtInt, type SearchOption } from '../../ui'
import type { Onizleme } from './veri'
import { DESEN_METNI, ROL_ETIKET, UYARI_DESEN, izgaraSatirlari, satirNedeni, sutunHarfi, type SaglamaDurumu } from './sihirbaz'

export const fmtSayi = (v: number | null): string | null => (v === null ? null : Number.isInteger(v) ? fmtInt(v) : fmtDec(v, 2))
/** tam yüzde ("%98"); `asagi`: tam değilse aşağı yuvarlar — %99,6 "hepsi tutuyor" gibi %100 görünmez */
const yuzde = (v: number, asagi = false) => `%${fmtInt(asagi && v < 100 ? Math.floor(v) : Math.round(v))}`

/** Kart verisi yoksa önizleme satırlarından en az özet (ve kaynağını söyler). */
function onizlemeOzeti(pre: Onizleme, i: number) {
  const d = pre.rows.map((r) => String(r[i] ?? '').trim())
  const dolu = d.filter(Boolean)
  return { dolu: dolu.length, farkli: new Set(dolu).size, n: pre.rows.length }
}

/** Satırdaki tek satırlık özet (kart verisinden): "sayı · 1 – 2.400 · 312 farklı · %99 dolu". */
export function kartOzeti(k: SutunKartiVerisi | null): string | null {
  if (!k) return null
  const p: string[] = []
  if (k.min !== null && k.max !== null) p.push(`sayı · ${fmtSayi(k.min)} – ${fmtSayi(k.max)}`)
  else if (k.tarihAraligi?.min && k.tarihAraligi.max) p.push(`tarih · ${fmtDate(k.tarihAraligi.min)} – ${fmtDate(k.tarihAraligi.max)}`)
  if (k.desen.includes('sabit') && k.enSik[0]) p.push(`hepsi ${k.enSik[0].deger}`)
  if (k.farkli !== null) p.push(`${fmtInt(k.farkli)} farklı`)
  if (k.doluluk !== null) p.push(`${yuzde(k.doluluk, true)} dolu`)
  return p.join(' · ') || null
}

export function SutunKarti({
  pre,
  sih,
  i,
  alanAdi,
  benzerlik,
  testId = 'sutun-karti',
}: {
  pre: Onizleme
  sih: SihirbazVerisi | null
  i: number
  alanAdi: string | null
  benzerlik: ReactNode
  testId?: string
}) {
  const k = sih?.kartlar[i] ?? null
  const ad = pre.headers[i] ?? `${i + 1}. sütun`
  const oz = onizlemeOzeti(pre, i)
  const enSikToplam = k?.enSik.reduce((s, e) => s + e.adet, 0) ?? 0
  const enBuyuk = Math.max(1, ...(k?.enSik.map((e) => e.adet) ?? [1]))
  const tarih = k?.tarihAraligi
  return (
    <div className="dui-stack dui-ia-ara-2" data-testid={testId}>
      <span>
        <Chip label={sutunHarfi(i)} /> <strong>{ad}</strong>
        {alanAdi && <span className="dui-card__sub">{` → ${alanAdi}`}</span>}
      </span>
      <span className="dui-card__sub">
        {k ? 'dosyanın tamamından' : `önizlemedeki ${fmtInt(oz.n)} satırdan; tüm dosya için değil`}
        {pre.total !== null && k ? ` · ${fmtInt(pre.total)} satır` : ''}
      </span>
      <span>
        {k ? (
          <>
            {k.min !== null && k.max !== null && (
              <>
                sayı{k.desen.includes('tamsayi') ? ' · tam sayı' : ''} · <Num>{`${fmtSayi(k.min)} – ${fmtSayi(k.max)}`}</Num> ·{' '}
              </>
            )}
            {tarih && (
              <>
                tarih · <Num>{`${fmtDate(tarih.min) ?? 'veri yok'} – ${fmtDate(tarih.max) ?? 'veri yok'}`}</Num>
                {tarih.yerTutucu > 0 ? ` (${fmtInt(tarih.yerTutucu)} yer tutucu hariç)` : ''} ·{' '}
              </>
            )}
            <Num>{k.farkli !== null ? fmtInt(k.farkli) : 'veri yok'}</Num> farklı · <Num>{k.doluluk !== null ? yuzde(k.doluluk, true) : 'veri yok'}</Num> dolu
          </>
        ) : (
          <>
            <Num>{fmtInt(oz.farkli)}</Num> farklı · <Num>{oz.n ? yuzde((oz.dolu / oz.n) * 100, true) : 'veri yok'}</Num> dolu
          </>
        )}
      </span>
      {k && k.enSik.length > 0 && (
        <div className="dui-stack dui-ia-ara-1" aria-label="En sık değerler" role="group">
          <span className="dui-card__sub">{`En sık ${fmtInt(k.enSik.length)} değer`}</span>
          {k.enSik.map((e) => (
            <HBar key={e.deger} label={<Num>{e.deger}</Num>} value={e.adet} max={enBuyuk} valueText={<Num>{fmtInt(e.adet)}</Num>} />
          ))}
          {pre.total !== null && pre.total > enSikToplam && k.farkli !== null && k.farkli > k.enSik.length && (
            <span className="dui-card__sub">
              diğer <Num>{fmtInt(k.farkli - k.enSik.length)}</Num> değer
            </span>
          )}
        </div>
      )}
      {k && k.desen.length > 0 && (
        <ul className="dui-stack dui-ia-liste" aria-label="Desen ipuçları">
          {k.desen.flatMap((d) =>
            DESEN_METNI[d] ? (
              <li key={d} className="dui-card__sub" data-tone={UYARI_DESEN.has(d) ? 'uyari' : undefined}>
                <Icon name={UYARI_DESEN.has(d) ? 'triangle-alert' : 'info'} size={13} /> {DESEN_METNI[d]}
              </li>
            ) : [],
          )}
        </ul>
      )}
      {benzerlik && (
        <div className="dui-stack dui-ia-ara-xs">
          <span className="dui-card__sub">Bu alana ne kadar benziyor</span>
          {benzerlik}
        </div>
      )}
    </div>
  )
}

type Suz = 'tumu' | 'eslenmemis' | 'supheli'
type Kip = 'heryer' | 'ilk'

/** Dosya ızgarası: ≤200 örnek satır; başlığa tıklamak alan seçiciyi açar; vurgulu sütun eşleme satırıyla bağlı. */
export function DosyaIzgarasi({
  pre,
  sih,
  kullanim,
  alanAdi,
  supheli,
  vurgu,
  onVurgu,
  secenekler,
  onAta,
}: {
  pre: Onizleme
  sih: SihirbazVerisi | null
  kullanim: Record<number, string>
  alanAdi: (key: string) => string
  supheli: Map<number, string[]>
  vurgu: number | null
  onVurgu: (i: number | null) => void
  /** verilmezse başlık tıklaması yalnız vurgular (alan seçici yok — ör. zenginleştirme) */
  secenekler?: (i: number) => SearchOption[]
  onAta?: (i: number, f: string) => void
}) {
  const [suz, setSuz] = useState<Suz>('tumu')
  const [kip, setKip] = useState<Kip>('heryer')
  const [secik, setSecik] = useState<number | null>(null)
  const ad = (i: number) => pre.headers[i] ?? `${i + 1}. sütun`
  const hepsi = pre.headers.map((_, i) => i)
  const eslenmemis = hepsi.filter((i) => kullanim[i] === undefined)
  const sup = hepsi.filter((i) => supheli.has(i))
  const sutunlar = suz === 'eslenmemis' ? eslenmemis : suz === 'supheli' ? sup : hepsi
  const dagitikVar = (sih?.ornekSatirlar.dagitik.length ?? 0) > 0
  const satirlar: OrnekSatir[] = sih
    ? izgaraSatirlari(sih, kip)
    : pre.rows.map((r, n) => ({ sira: n + 1, degerler: r, bolge: null, uc: [], toplamSatiri: false }))
  const ilkSiralar = new Set(sih?.ornekSatirlar.ilk.map((s) => s.sira) ?? [])
  const ornekToplam = sih ? sih.ornekSatirlar.ilk.length + sih.ornekSatirlar.dagitik.length : pre.rows.length
  const dip = sih?.saglama.toplam?.dipToplamSatiri ?? null
  return (
    <div className="dui-stack dui-ia-ara-2" data-testid="dosya-izgarasi">
      <div className="dui-toolbar">
        <Segmented<Suz>
          label="Sütun süzgeci"
          value={suz}
          onChange={setSuz}
          options={[
            { value: 'tumu', label: `Tümü ${fmtInt(hepsi.length)}` },
            { value: 'eslenmemis', label: `Eşlenmemiş ${fmtInt(eslenmemis.length)}` },
            { value: 'supheli', label: `Şüpheli ${fmtInt(sup.length)}` },
          ]}
        />
        {sih && (
          <Segmented<Kip>
            label="Örnek satırlar"
            value={dagitikVar ? kip : 'ilk'}
            onChange={setKip}
            options={[
              { value: 'ilk', label: 'İlk satırlar' },
              { value: 'heryer', label: 'Dosyanın her yerinden', disabled: !dagitikVar, reason: 'Dosya kısa: ilk satırlar dosyanın tamamı' },
            ]}
          />
        )}
      </div>
      {secik !== null && onAta && secenekler && (
        <div className="dui-toolbar" data-testid="izgara-alan-secici">
          <span>
            <Num>{sutunHarfi(secik)}</Num> · <strong>{ad(secik)}</strong> — bu sütunu şu alana eşle
          </span>
          <SearchSelect
            label={`${ad(secik)} alanı`}
            value={kullanim[secik] ?? ''}
            dashed
            options={secenekler(secik)}
            searchLabel="Alan ara"
            onChange={(f) => {
              onAta(secik, f)
              setSecik(null)
            }}
          />
          <Button icon="x" variant="ghost" label="Alan seçiciyi kapat" onClick={() => setSecik(null)} />
        </div>
      )}
      {sutunlar.length === 0 ? (
        <EmptyState kind="veri-yok" title={suz === 'supheli' ? 'Şüpheli sütun yok' : 'Eşlenmemiş sütun yok'} />
      ) : satirlar.length === 0 ? (
        <EmptyState kind="veri-yok" title="Örnek satır yok: yalnız başlıklar okundu" />
      ) : (
        <SheetGrid
          label="Dosya önizleme"
          columns={sutunlar.map((i): SheetColumn => {
            const f = kullanim[i]
            return {
              kind: 'column',
              key: i,
              testId: `izgara-sutun-${i}`,
              highlight: vurgu === i,
              dim: f === undefined,
              onEnter: () => onVurgu(i),
              head: ad(i),
              headSub: (
                <>
                  <Num>{sutunHarfi(i)}</Num>
                  {f ? ` · ${alanAdi(f)}` : ' · eşlenmedi'}
                  {supheli.has(i) ? ' · şüpheli' : ''}
                </>
              ),
              headButton: {
                label: `${sutunHarfi(i)} · ${ad(i)} sütunu: alan seç`,
                onClick: () => {
                  if (onAta) setSecik(i)
                  onVurgu(i)
                },
                onFocus: () => onVurgu(i),
              },
            }
          })}
          rows={satirlar.map(
            (s): SheetRow => ({
              key: s.sira,
              num: fmtInt(s.sira),
              note: sih ? (s.toplamSatiri ? 'toplam satırı' : satirNedeni(s, ad, ilkSiralar.has(s.sira))) : undefined,
              warn: s.toplamSatiri,
              cells: s.degerler.map((d) => d ?? ''),
            }),
          )}
        />
      )}
      <span className="dui-card__sub" data-testid="izgara-not">
        <Num>{fmtInt(ornekToplam)}</Num> örnek satırdan <Num>{fmtInt(satirlar.length)}</Num>’i gösteriliyor
        {pre.total !== null && (
          <>
            {' · dosyanın tamamı: '}
            <Num>{fmtInt(pre.total)}</Num> satır
          </>
        )}
        {dip && ` · ${dip.dosyaSatiri ? `dosya satırı ${fmtInt(dip.dosyaSatiri)}` : `kayıt ${fmtInt(dip.sira)}`} “${dip.metin}”: ${dip.genel ? 'dip toplam satırı' : 'toplam satırı'}, ${dip.ayiklandi ? 'yazılmaz' : 'önizlemede görünür, yazılırken ayıklanır'}`}
      </span>
    </div>
  )
}

/** çarpım tutma oranı (yüzde) ve "iyi" eşiği (≥%90) — tek satır ve ayrıntı aynı hesabı kullanır */
function carpimOrani(sih: SihirbazVerisi): { oran: number | null; iyi: boolean } {
  const c = sih.saglama.carpim
  const oran = c?.toplam ? (100 * (c.tutan ?? 0)) / c.toplam : null
  return { oran, iyi: oran !== null && oran >= 90 }
}

export type SaglamaOzeti = { metin: string; ton: 'iyi' | 'uyari' | 'notr'; durum: 'tutuyor' | 'tutmuyor' | 'takas' | 'yapilamadi' | 'degisti' | 'tarih' | 'kur' }

/**
 * Tur 22C (Mesaj 18 §C3): sağlamanın alt çubuktaki TEK satırı. Sayı uydurulmaz — ayrıntıdaki aynı değerden özetlenir;
 * normal durumda tek kelime ("Sağlama tutuyor"), yalnız istisnada uyarı tonu.
 */
export function saglamaOzeti(sih: SihirbazVerisi, durum: SaglamaDurumu): SaglamaOzeti {
  const { carpim, yerDegistirme: yer, tarih } = sih.saglama
  if (durum === 'degisti') return { metin: 'Sağlama önerilen eşlemeye göre', ton: 'notr', durum: 'degisti' }
  if (durum === 'takas' && yer) return { metin: `Sağlama: değiştirince ${yuzde(yer.sonrakiOran)} tutuyor`, ton: 'iyi', durum: 'takas' }
  const tarihSupheli = (tarih?.supheli.length ?? 0) > 0
  // T27A: kur/para birimi uyarısı yalnız sorun varsa işaret (sakin durum sessiz)
  const kurUyari = (sih.saglama.kur?.uyarilar.length ?? 0) > 0
  const kurOzeti: SaglamaOzeti = { metin: 'Sağlama: kur kontrol bekliyor', ton: 'uyari', durum: 'kur' }
  if (!carpim || carpim.durum === 'yapilamadi')
    return tarihSupheli ? { metin: 'Sağlama: tarih kontrol bekliyor', ton: 'uyari', durum: 'tarih' } : kurUyari ? kurOzeti : { metin: 'Sağlama: çarpım yapılamadı', ton: 'notr', durum: 'yapilamadi' }
  const { oran, iyi } = carpimOrani(sih)
  if (!iyi) return { metin: `Sağlama: Miktar × Birim fiyat ${oran === null ? 'veri yok' : yuzde(oran, true)}`, ton: 'uyari', durum: 'tutmuyor' }
  if (tarihSupheli) return { metin: 'Sağlama: tarih kontrol bekliyor', ton: 'uyari', durum: 'tarih' }
  if (kurUyari) return kurOzeti
  return { metin: 'Sağlama tutuyor', ton: 'iyi', durum: 'tutuyor' }
}

/** Alt çubuktaki tek satır + (i): ayrıntı (dört kontrol, veri aynen) açılır bölgededir; düğme bölgeyi açar/kapatır. */
export function SaglamaSatiri({ sih, durum, acik, onAc, detayId }: { sih: SihirbazVerisi; durum: SaglamaDurumu; acik: boolean; onAc: () => void; detayId: string }) {
  const o = saglamaOzeti(sih, durum)
  return (
    <span className="dui-toolbar" data-testid="saglama-satiri" data-durum={o.durum} data-tone={o.ton === 'uyari' ? 'uyari' : undefined}>
      <Icon name={o.ton === 'iyi' ? 'check' : o.ton === 'uyari' ? 'triangle-alert' : 'info'} size={14} />
      <span>{o.metin}</span>
      <Button icon="info" variant="ghost" label="Eşleme sağlaması: ayrıntı" aria-expanded={acik} aria-controls={detayId} onClick={onAc} />
    </span>
  )
}

/** Yer değiştirme önerisi (istisna): yalnız sunucu önerdiyse ve eşleme önerilenle aynıysa görünür. */
export function YerDegistirmeOnerisi({ sih, durum, onDegistir }: { sih: SihirbazVerisi; durum: SaglamaDurumu; onDegistir: (a: number, b: number) => void }) {
  const [birak, setBirak] = useState(false)
  const yer = sih.saglama.yerDegistirme
  if (!yer || birak || durum === 'takas' || durum === 'degisti') return null
  return (
    <NoticeCard
      kind="kismi"
      title={`${ROL_ETIKET[yer.rol] ?? yer.rol} ile ${yer.bBaslik} yer değiştirmiş görünüyor`}
      action={
        <span className="dui-toolbar">
          <Button variant="primary" icon="arrow-up-down" onClick={() => onDegistir(yer.aSutun, yer.bSutun)}>
            {`${sutunHarfi(yer.aSutun)} ile ${sutunHarfi(yer.bSutun)}’yi değiştir`}
          </Button>
          <Button variant="ghost" onClick={() => setBirak(true)}>
            Böyle bırak
          </Button>
        </span>
      }
    >
      <span data-testid="yer-degistirme">
        {yer.metin} (<Num>{`%${fmtInt(Math.round(yer.oncekiOran))} → %${fmtInt(Math.round(yer.sonrakiOran))}`}</Num>)
      </span>
    </NoticeCard>
  )
}

/**
 * Eşleme sağlaması ayrıntısı (Mesaj 16 §3; Tur 22C'den beri tek satırın (i)'si ile açılır): çarpım · tarih · satır toplamı ·
 * kayıt kartı. Uyarılar Uygula'yı durdurmaz. Değerler 20B ile AYNI — yalnız varsayılan görünümden kalktı.
 */
export function SaglamaBlogu({ sih, durum, ad, id }: { sih: SihirbazVerisi; durum: SaglamaDurumu; ad: (i: number) => string; id?: string }) {
  const [kart, setKart] = useState(0)
  const [acik, setAcik] = useState(false)
  const { carpim, yerDegistirme: yer, tarih, toplam } = sih.saglama
  const kk = sih.kayitKarti
  const k = kk.length ? kk[kart % kk.length]! : null
  const takas = durum === 'takas'
  // önerilen eşlemeye göre hesaplandı; eşleme değiştiyse eski sayı "şu anki eşleme" gibi gösterilmez
  const bayat = durum === 'degisti'
  const { oran, iyi: carpimIyi } = carpimOrani(sih)
  const tutmayan = carpim?.ornekler.filter((o) => !o.tutuyor) ?? []
  const harf = (i: number) => `${sutunHarfi(i)} · ${ad(i)}`
  return (
    <section className="dui-stack" id={id} aria-labelledby="saglama-baslik" data-testid="esleme-saglamasi">
      <span>
        <strong id="saglama-baslik">Eşleme sağlaması</strong>{' '}
        <span className="dui-card__sub">dosyanın tamamından · önerilen eşlemeye göre · uyarılar uygulamayı durdurmaz</span>
      </span>
      {bayat && (
        <NoticeCard kind="bilgi" title="Eşleme önerilenden farklı: aşağıdaki sağlama önerilen eşlemeye göre hesaplandı.">
          <span className="dui-card__sub">Yeni eşlemenin sonucu “Önce dene” adımında, veri yazılmadan görünür.</span>
        </NoticeCard>
      )}
      <div className="dui-kucukcoklu">
        {/* çarpım */}
        {!carpim || carpim.durum === 'yapilamadi' ? (
          <Card title="Miktar × Birim fiyat ≈ Tutar" gap="tight">
            <span data-testid="carpim-durum" data-durum="yapilamadi">
              <StatusBadge kind="veri-yok">yapılamadı</StatusBadge>
            </span>
            <span className="dui-card__sub">{carpim?.neden ?? 'Sunucu çarpım sağlaması vermedi'} — hata değil; diğer kontroller sürüyor.</span>
          </Card>
        ) : takas ? (
          <Card title="Miktar × Birim fiyat ≈ Tutar" gap="tight">
            <span data-testid="carpim-durum" data-durum="takas">
              <strong>
                Değiştirince satırların <Num>{`%${fmtInt(Math.round(yer!.sonrakiOran))}`}</Num>’inde tutuyor
              </strong>
            </span>
            {yer!.tutan !== null && yer!.toplam !== null && (
              <span className="dui-card__sub">
                <Num>{`${fmtInt(yer!.tutan)} / ${fmtInt(yer!.toplam)}`}</Num> satır · {harf(yer!.aSutun)} ↔ {harf(yer!.bSutun)}
              </span>
            )}
          </Card>
        ) : (
          <Card title="Miktar × Birim fiyat ≈ Tutar" gap="tight" tone={carpimIyi ? undefined : 'uyari'}>
            <span data-testid="carpim-durum" data-durum={carpimIyi ? 'tutuyor' : 'tutmuyor'}>
              <strong>
                Satırların <Num>{oran === null ? 'veri yok' : yuzde(oran, true)}</Num>’inde tutuyor
              </strong>
            </span>
            <span className="dui-card__sub">
              <Num>{`${fmtInt(carpim.tutan)} / ${fmtInt(carpim.toplam)}`}</Num> satır · her satır kendi para biriminde · {carpim.tolerans ?? '±%1'}
              {carpim.kdvDahil ? ' · KDV dahil tutar' : ''}
              {carpim.atlanan ? ` · ${fmtInt(carpim.atlanan)} satır okunamadı, sayılmadı` : ''}
            </span>
            {!carpimIyi && <span className="dui-card__sub">Miktar ya da Birim fiyat yanlış sütunda olabilir.</span>}
            {tutmayan.length > 0 && <LinkButton onClick={() => setAcik((a) => !a)}>{acik ? 'Tutmayan satırları gizle' : `Tutmayan satırlardan ${fmtInt(tutmayan.length)} örnek`}</LinkButton>}
          </Card>
        )}
        {/* tarih */}
        <Card title="Tarihler" gap="tight" tone={tarih?.supheli.length ? 'uyari' : undefined}>
          {tarih && (tarih.min || tarih.max) ? (
            <strong data-testid="tarih-araligi">
              <Num>{`${fmtDate(tarih.min) ?? 'veri yok'} … ${fmtDate(tarih.max) ?? 'veri yok'}`}</Num> arası
            </strong>
          ) : (
            <StatusBadge kind="veri-yok">tarih sütunu yok</StatusBadge>
          )}
          {tarih?.supheli.slice(0, 3).map((t) => (
            <span key={`${t.sutun}-${t.deger}`} className="dui-card__sub" data-tone="uyari" data-testid="tarih-supheli">
              {t.baslik ?? ad(t.sutun)}: <Num>{fmtInt(t.adet)}</Num> satırda <Num>{fmtDate(t.deger) ?? t.deger}</Num>
              {t.neden === 'yer_tutucu' ? ' — boş tarih yerine konmuş olabilir; hesaba girmez' : ' — ileri tarih'}
            </span>
          ))}
        </Card>
        {/* T27A: kur ve para birimi — tek satır özet; uyarı yalnız sorun varsa */}
        {sih.saglama.kur?.durum === 'hesaplandi' && <KurKarti kur={sih.saglama.kur} />}
        {/* satır toplamı (sunucu satır sayısı verir; para toplamı uydurulmaz) */}
        <Card title="Satır toplamı" gap="tight">
          {toplam && toplam.dosya !== null ? (
            <>
              <strong data-testid="toplam-satir">
                dosyada <Num>{fmtInt(toplam.dosya)}</Num> · yazılacak <Num>{fmtInt(toplam.yazilacak)}</Num>
              </strong>
              {toplam.dipToplamSatiri && (
                <span className="dui-card__sub">
                  “{toplam.dipToplamSatiri.metin}” {toplam.dipToplamSatiri.genel ? 'dip toplam satırı' : 'toplam satırı'} —{' '}
                  {toplam.dipToplamSatiri.ayiklandi ? 'toplama ve yazmaya katılmadı' : 'yazılacaktan düşüldü; önizlemede görünür, yazılırken ayıklanır'}
                </span>
              )}
            </>
          ) : (
            <StatusBadge kind="veri-yok">veri yok</StatusBadge>
          )}
        </Card>
        {/* kayıt kartı */}
        <Card title="Kayıt kartı · yazılacağı gibi" gap="tight" tone={!carpimIyi && !takas && carpim?.durum === 'hesaplandi' ? 'uyari' : undefined}>
          {k ? (
            <>
              <p className="dui-ia-m0" data-testid="kayit-karti">
                {k.alanlar.map((a, n) => (
                  <span key={a.alan}>
                    {n > 0 && ' · '}
                    <span className="dui-card__sub">{`${a.etiket} `}</span>
                    <Num>{a.deger === null ? 'boş' : typeof a.deger === 'number' ? fmtSayi(a.deger) : (fmtDate(a.deger) ?? a.deger)}</Num>
                    {a.not && <span className="dui-card__sub">{` (${a.not})`}</span>}
                  </span>
                ))}
              </p>
              <span className="dui-toolbar">
                <span className="dui-card__sub">
                  <Num>{`${fmtInt((kart % kk.length) + 1)} / ${fmtInt(kk.length)}`}</Num> · kayıt <Num>{fmtInt(k.sira)}</Num>
                </span>
                {kk.length > 1 && (
                  <Button icon="refresh-cw" variant="ghost" onClick={() => setKart((n) => n + 1)}>
                    Başka örnek
                  </Button>
                )}
              </span>
            </>
          ) : (
            <StatusBadge kind="veri-yok">örnek kayıt yok</StatusBadge>
          )}
        </Card>
      </div>
      {acik && tutmayan.length > 0 && !takas && (
        <MiniTable
          testId="tutmayan-satirlar"
          tabloAdi="Tutmayan satırlardan örnekler"
          label="Tutmayan satırlardan örnekler"
          head={['kayıt', 'Miktar × Birim fiyat', 'beklenen', 'dosyada']}
          turler={['kod', 'sayi', 'sayi', 'sayi']}
          rows={tutmayan.map((o) => ({
            key: String(o.sira),
            cells: [
              <Num key="k">{fmtInt(o.sira)}</Num>,
              `${fmtSayi(o.miktar) ?? 'boş'} × ${fmtAnlamli(o.fiyat) ?? 'boş'}`,
              fmtSayi(o.beklenen) ?? 'veri yok',
              fmtSayi(o.tutar) ?? 'boş',
            ],
          }))}
        />
      )}
    </section>
  )
}

/**
 * "Kritik alanları gördüm": tek işaret, Uygula'nın hemen solunda (Mesaj 18 §C3). Hangi alanların otomatik eşlendiği
 * eşleme satırlarında "kritik" rozetiyle görünür; burada işaretin açıklaması olarak (ekran okuyucu + üzerine gelince) durur.
 */
export function KritikOnay({ alanlar, checked, onChange }: { alanlar: { key: string; label: string; sutun: number }[]; checked: boolean; onChange: (v: boolean) => void }) {
  const id = useId()
  if (!alanlar.length) return null
  const liste = `otomatik eşlenen ${fmtInt(alanlar.length)} alan · bir kez: ${alanlar.map((a) => `${a.label} ← ${sutunHarfi(a.sutun)}`).join(', ')}`
  return (
    <span className="dui-toolbar" data-testid="kritik-onay" role="group" aria-label="Kritik alanlar" title={liste}>
      <Checkbox label="Kritik alanları gördüm" checked={checked} onChange={(e) => onChange(e.target.checked)} aria-describedby={id} />
      <span id={id} className="dui-sr">
        {liste}
      </span>
    </span>
  )
}

/** T27A: "Kur ve para birimi" kartı — para birimi başına satır + TL karşılığı tek satırda; uyarılar yalnız varsa. */
export function KurKarti({ kur }: { kur: KurSaglamasi }) {
  const [acik, setAcik] = useState(false)
  const sorun = kur.uyarilar.length > 0
  const ozet = kur.paraBirimleri.map((p) => `${p.paraBirimi} ${fmtInt(p.satir) ?? '—'}`).join(' · ')
  const cevrilemeyen = kur.cevrilemeyen.map((c) => `${c.tutar === null ? 'tutar yok' : (fmtDec(c.tutar, 2) ?? '—')} ${c.paraBirimi}`).join(' · ')
  return (
    <Card title="Kur ve para birimi" gap="tight" tone={sorun ? 'uyari' : undefined}>
      <span data-testid="kur-ozet" data-durum={sorun ? 'uyari' : 'tutuyor'}>
        <Num>{ozet}</Num> satır · TL karşılığı <Num>{fmtAmount(kur.tlKarsiligi, 'TL') ?? 'veri yok'}</Num>
        <Button icon="info" variant="ghost" label="Kur ve para birimi: ayrıntı" aria-expanded={acik} onClick={() => setAcik((a) => !a)} />
      </span>
      {cevrilemeyen && (
        <span className="dui-card__sub" data-tone="uyari" data-testid="kur-cevrilemeyen">
          TL’ye çevrilemedi (kur yok ya da geçersiz): <Num>{cevrilemeyen}</Num> — toplama girmez
        </span>
      )}
      {kur.uyarilar.map((u) => (
        <span key={u.tur} className="dui-card__sub" data-tone="uyari" data-testid="kur-uyari">
          {u.metin}
        </span>
      ))}
      {acik &&
        kur.paraBirimleri.map((p) => (
          <span key={p.paraBirimi} className="dui-card__sub" data-testid="kur-pb">
            {p.paraBirimi}: <Num>{fmtInt(p.satir)}</Num> satır · <Num>{fmtDec(p.tutar, 2) ?? '—'}</Num> {p.paraBirimi}
            {p.paraBirimi !== 'TL' && p.kur ? (
              <>
                {' '}· kur <Num>{`${fmtDec(p.kur.min, 4) ?? '—'} / ${fmtDec(p.kur.medyan, 4) ?? '—'} / ${fmtDec(p.kur.maks, 4) ?? '—'}`}</Num> (en az / medyan / en çok)
              </>
            ) : null}
          </span>
        ))}
    </Card>
  )
}
