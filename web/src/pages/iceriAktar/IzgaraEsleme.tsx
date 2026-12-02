/**
 * Tur 25A (Mesaj 19 · m19-izgara/-2/-genis/-durumlar/-yeniden-paket-klavye/-820-390) — eşleme doğrudan ızgarada.
 *   ZorunluSerit  — üstte sabit; zorunlu alan çipleri (sayı veri türünden), eksik çip kırmızı → aday sütuna kaydırır ve
 *                   seçicisini açar; çip sütun başlığına sürüklenebilir. Telefonda tek çip "Zorunlu n/N" + alt sayfa.
 *   IzgaraEsleme  — her sütun başlığının üstünde alan seçici (motor önerisiyle dolu) + tek satır kaynak/güven/işaret;
 *                   hücre denetimi yalnız örnek satırlarda (kural tablosu izgaraEsleme.ts); "Açık" görünüm, şerit,
 *                   sütun haritası, Eşlenmemiş süzgeci; satır numarasından "Başlık satırı yap"; yeniden eşlemede fark çipi.
 *   AlanlarListesi — alan odaklı bakış (1440 sağ ray · 820 üstte katlanır · 390 alt sayfa). Izgara ile AYNI durumu düzenler.
 * Durum tek kaynak: EslemePanosu'nun `pano`su; burada yalnız görünüm durumu tutulur. DB/dosya metni yalnız metin düğümü.
 */
import { useCallback, useMemo, useState, type ReactNode } from 'react'
import type { OrnekSatir, SihirbazVerisi } from '../../api/sihirbaz'
import {
  Bilgi,
  Button,
  ColumnMap,
  Dialog,
  DragChip,
  Icon,
  Num,
  SearchSelect,
  Segmented,
  SheetGrid,
  fmtInt,
  katla,
  type ColumnMapTone,
  type SearchOption,
  type SheetColumn,
  type SheetRow,
  type SheetStrip,
} from '../../ui'
import type { AlanTanima } from './akilli'
import {
  KAYNAK_GRUPLARI,
  KAYNAK_METNI,
  acikGorunum,
  kalanBeklenen,
  adaySutun,
  alanSayilari,
  alanSuz,
  type AlanSuzgec,
  alanTuruCoz,
  farkCipi,
  guvenKademesi,
  hucreNedeni,
  kisaAd,
  sutunIsareti,
  tarihOkunur,
  type AlanTuru,
  type PaketOrnek,
  type EslemeKaynagi,
} from './izgaraKurallari'
import { izgaraSatirlari, satirNedeni, sutunHarfi } from './sihirbaz'
import { alanKaynagi, type Alan, type Onizleme, type VeriTuru } from './veri'

/** Bu sütun sayısının üstünde varsayılan görünüm "Açık" (eşli + şüpheli); altında tümü açık. Görünüm eşiği, iş kuralı değil. */
export const GENIS_ESIK = 20

export type IzgaraPano = { onay: Record<number, string>; oneri: Record<number, string> }
type Gorunum = 'acik' | 'eslenmemis' | 'supheli' | 'tumu'
type Kip = 'heryer' | 'ilk'

const TUR_SIMGE: Record<AlanTuru, 'calendar' | 'hash' | 'type'> = { tarih: 'calendar', sayi: 'hash', metin: 'type' }

/** İçerik (JSON) aynı kaldıkça önceki başvuruyu döndürür: her çizimde yeniden üretilen küçük nesneyi useMemo bağımlılığı yapar. */
function useIcerikSabit<T>(v: T): T {
  const [s, setS] = useState(v)
  const ayni = s === v || JSON.stringify(s) === JSON.stringify(v)
  if (!ayni) setS(v)
  return ayni ? s : v
}

export interface IzgaraOrtak {
  pre: Onizleme
  type: VeriTuru
  pano: IzgaraPano
  kullanim: Record<number, string>
  ata: (col: number, f: string) => void
  coz: (col: number) => void
}

/** Zorunlu alan durumu: alan → sütun (yoksa null) ve aday sütun. */
export function zorunluDurum(o: IzgaraOrtak, tanima: Record<string, AlanTanima> | null) {
  const alanSutun = new Map(Object.entries(o.kullanim).map(([c, f]) => [f, Number(c)]))
  const sup = o.pre.supheli[o.type.key] ?? []
  return o.type.fields
    .filter((f) => f.required)
    .map((f) => {
      const c = alanSutun.get(f.key) ?? null
      return { f, c, aday: c === null ? adaySutun(f.key, o.kullanim, tanima?.[f.key] ?? null, o.pre.suggested[o.type.key], sup) : null }
    })
}

export function ZorunluSerit({
  o,
  tanima,
  telefon,
  onGit,
  alanlar,
}: {
  o: IzgaraOrtak
  tanima: Record<string, AlanTanima> | null
  telefon: boolean
  /** çip tıklandı: sütuna git (`ac`: seçicisini aç) */
  onGit: (c: number, ac: boolean) => void
  /** telefonda alt sayfanın gövdesi (alan listesi) */
  alanlar: ReactNode
}) {
  const [sayfa, setSayfa] = useState(false)
  const z = zorunluDurum(o, tanima)
  if (!z.length) return null
  const tamam = z.filter((x) => x.c !== null).length
  const ad = (i: number) => o.pre.headers[i] || `${i + 1}. sütun`
  const cipler = z.map(({ f, c, aday }) => {
    const hedef = c ?? aday
    const label =
      c !== null
        ? `${f.label} ← ${sutunHarfi(c)} · ${ad(c)}`
        : `${f.label}: eşlenmedi${aday !== null ? ` · aday ${sutunHarfi(aday)} · ${ad(aday)}` : ' · aday yok'}`
    return (
      <DragChip
        key={f.key}
        label={label}
        payload={`alan:${f.key}`}
        missing={c === null}
        testId={`zorunlu-cip-${f.key}`}
        onClick={() => {
          setSayfa(false)
          if (hedef !== null) onGit(hedef, c === null)
        }}
      >
        <span>{f.label}</span>
        {c !== null && <Num>{`← ${sutunHarfi(c)}`}</Num>}
      </DragChip>
    )
  })
  if (telefon)
    return (
      <div className="dui-reqstrip" data-testid="zorunlu-serit">
        <DragChip label={`Zorunlu ${tamam}/${z.length}`} payload="" missing={tamam < z.length} onClick={() => setSayfa(true)} testId="zorunlu-ozet">
          <span>Zorunlu</span> <Num>{`${fmtInt(tamam)}/${fmtInt(z.length)}`}</Num>
        </DragChip>
        {sayfa && (
          <Dialog
            open
            title={`Zorunlu ${fmtInt(tamam)}/${fmtInt(z.length)}`}
            onClose={() => setSayfa(false)}
            actions={
              <Button variant="primary" onClick={() => setSayfa(false)}>
                Kapat
              </Button>
            }
          >
            <div className="dui-stack">
              <div className="dui-toolbar">{cipler}</div>
              {alanlar}
            </div>
          </Dialog>
        )}
      </div>
    )
  return (
    <div className="dui-reqstrip" data-testid="zorunlu-serit" role="group" aria-label="Zorunlu alanlar">
      <span className="dui-card__sub">
        Zorunlu <Num>{`${fmtInt(tamam)}/${fmtInt(z.length)}`}</Num>
      </span>
      {cipler}
    </div>
  )
}

/** Alan odaklı bakış: gruplar, alan → sütun seçici; ızgarayla aynı durumu düzenler. */
export function AlanlarListesi({
  o,
  grup,
  grupAd,
  ipucu,
  saklar,
}: {
  o: IzgaraOrtak
  grup: (f: Alan) => string
  grupAd: Record<string, string>
  ipucu: (f: Alan) => string | null
  saklar: boolean
}) {
  const alanSutun = new Map(Object.entries(o.kullanim).map(([c, f]) => [f, Number(c)]))
  const ad = (i: number) => o.pre.headers[i] || `${i + 1}. sütun`
  const gruplar = Object.keys(grupAd).filter((g) => o.type.fields.some((f) => grup(f) === g))
  const sutunSecenek = (f: Alan): SearchOption[] => [
    { value: '', label: '— sütun yok —' },
    ...o.pre.headers.map((_, i) => {
      const baska = o.kullanim[i] && o.kullanim[i] !== f.key ? o.type.fields.find((x) => x.key === o.kullanim[i])?.label : null
      return { value: String(i), label: `${sutunHarfi(i)} · ${ad(i)}${baska ? ` (şu an ${baska})` : ''}` }
    }),
  ]
  const eslenmemis = o.pre.headers.filter((_, i) => o.kullanim[i] === undefined).length
  // Tur 25A EK: alanlar KAYNAĞINA göre üç grup; yalnız "Bu raporda beklenen" açık başlar ve "N kaldı"ya girer
  const [acik, setAcik] = useState<Record<string, boolean>>({})
  // karar 2026-10-04: panel kendi içinde kayar; üstte süzgeç (ızgara süzgecinin aynı bileşeni) + ad araması.
  // Süzülünce katlanmış gruplar da süzgece uyan alanlarını gösterir (sayı ile görünen satır aynı olsun diye).
  const [suz, setSuz] = useState<AlanSuzgec>('tumu')
  const [ara, setAra] = useState('')
  const esliMi = (k: string) => alanSutun.has(k)
  const sayi = alanSayilari(o.type.fields, esliMi)
  const gorunur = new Set(alanSuz(o.type.fields, esliMi, suz, ara, katla).map((f) => f.key))
  const suzuluyor = suz !== 'tumu' || ara.trim() !== ''
  const satir = (f: Alan, not: boolean) => {
    const c = alanSutun.get(f.key)
    const ip = ipucu(f)
    const notu = not && f.kaynakNotu ? f.kaynakNotu : null
    const govde = (
      <div key={f.key} className="dui-fieldrail__row" data-eksik={f.required && c === undefined ? 'true' : undefined} data-testid={notu ? undefined : `alan-satiri-${f.key}`}>
        <span title={ip ? `${f.label} → ${ip}` : f.label}>{f.label}</span>
        <SearchSelect
          label={`${f.label}: sütun`}
          value={c === undefined ? '' : String(c)}
          dashed={c === undefined}
          options={sutunSecenek(f)}
          searchLabel="Sütun ara"
          trigger={c === undefined ? '— yok —' : <Num>{sutunHarfi(c)}</Num>}
          title={c === undefined ? undefined : `${sutunHarfi(c)} · ${ad(c)}`}
          onChange={(v) => (v === '' ? c !== undefined && o.coz(c) : o.ata(Number(v), f.key))}
        />
      </div>
    )
    // katlanmış gruplarda sunucunun kaynak etiketi satırın altında tam genişlikte
    return notu ? (
      <div key={f.key} className="dui-stack dui-ia-ara-0" data-testid={`alan-satiri-${f.key}`}>
        {govde}
        <span className="dui-card__sub">{notu}</span>
      </div>
    ) : (
      govde
    )
  }
  return (
    <div className="dui-fieldrail" data-testid="alanlar-listesi" role="group" aria-label="Alanlar">
      <Segmented<AlanSuzgec>
        label="Alan süzgeci"
        value={suz}
        onChange={setSuz}
        options={[
          { value: 'eslenen', label: `Eşlenen ${fmtInt(sayi.eslenen)}` },
          { value: 'bosta', label: `Boşta ${fmtInt(sayi.bosta)}` },
          { value: 'zorunlu', label: `Zorunlu ${fmtInt(sayi.zorunlu)}` },
          { value: 'tumu', label: `Tümü ${fmtInt(sayi.tumu)}` },
        ]}
      />
      <label className="dui-ssel__search">
        <Icon name="search" size={14} />
        <input type="search" className="dui-textinput" aria-label="Alanlarda ara" placeholder="Alanlarda ara" value={ara} autoComplete="off" onChange={(e) => setAra(e.target.value)} />
      </label>
      <div className="dui-fieldrail__list" data-testid="alanlar-kaydir">
      {suzuluyor && gorunur.size === 0 && <span className="dui-card__sub">Bu süzgeçte alan yok.</span>}
      {KAYNAK_GRUPLARI.map(({ kaynak, ad: kAd }) => {
        const ks = o.type.fields.filter((f) => alanKaynagi(f) === kaynak && gorunur.has(f.key))
        if (!ks.length) return null
        if (kaynak === 'dosya') {
          const kalan = kalanBeklenen(o.type.fields.filter((f) => alanKaynagi(f) === kaynak), esliMi)
          return (
            <div key={kaynak} className="dui-stack dui-ia-ara-1" role="group" aria-label={kAd} data-testid="alan-grubu-dosya">
              <span className="dui-lane__group">
                {kAd}{' '}
                <span data-testid="alan-grubu-kalan">
                  <Num>{fmtInt(kalan)}</Num> kaldı
                </span>
              </span>
              {gruplar.map((g) => {
                const fs = ks.filter((f) => grup(f) === g)
                if (!fs.length) return null
                return (
                  <div key={g} className="dui-stack dui-ia-ara-1" role="group" aria-label={`${grupAd[g]} alanları`}>
                    <span className="dui-card__sub">{grupAd[g]}</span>
                    {fs.map((f) => satir(f, false))}
                  </div>
                )
              })}
            </div>
          )
        }
        const ac = acik[kaynak] === true || suzuluyor
        return (
          <div key={kaynak} className="dui-stack dui-ia-ara-1" role="group" aria-label={kAd} data-testid={`alan-grubu-${kaynak}`}>
            <Button
              variant="ghost"
              icon={ac ? 'chevron-up' : 'chevron-down'}
              aria-expanded={ac}
              disabled={suzuluyor}
              onClick={() => setAcik((a) => ({ ...a, [kaynak]: !ac }))}
            >
              {kAd} <Num>{fmtInt(ks.length)}</Num>
            </Button>
            {ac && ks.map((f) => satir(f, true))}
          </div>
        )
      })}
      </div>
      <span className="dui-card__sub" data-testid="alanlar-serbest">
        <Num>{fmtInt(eslenmemis)}</Num> sütun eşlenmedi · {saklar ? 'serbest alan olarak saklanır' : 'bu türde saklanmaz'}
      </span>
    </div>
  )
}

export function IzgaraEsleme({
  o,
  sih,
  baslangic,
  sablonAdi,
  yeniden,
  saklar,
  supheMap,
  seviye,
  vurgu,
  onVurgu,
  onKart,
  secenekler,
  acSinyal,
  gorunumAc,
  onBaslikSatiri,
  kacanAlan,
  paketSatirlari,
  yokSay = false,
  onYokSay,
  bas,
}: {
  o: IzgaraOrtak
  sih: SihirbazVerisi | null
  /** panonun ilk hâli: kaynak işareti ve yeniden eşlemede fark çipi */
  baslangic: IzgaraPano
  sablonAdi: string | null
  yeniden: boolean
  saklar: boolean
  supheMap: Map<number, string[]>
  seviye: (f: string, c: number) => AlanTanima | null
  vurgu: number | null
  onVurgu: (i: number | null) => void
  onKart: (i: number) => void
  secenekler: (i: number) => SearchOption[]
  /** sütun → açma sinyali (zorunlu çip / harita bu sütunun seçicisini açar) */
  acSinyal: Record<number, number>
  /** dışarıdan istenen sütun: görünür yapılır (şeritten çıkar) */
  gorunumAc: number | null
  onBaslikSatiri?: (satir: number) => void
  /** eşlenmemiş dolu sütun için sunucu bir alan önerir/şüpheli aday gösterir mi */
  kacanAlan: Set<number>
  /** paket: türün tüm dosyalarından örnek satırlar (dosya numaralı); verilirse ızgara ve hücre denetimi bunlardan */
  paketSatirlari?: PaketOrnek[]
  /** Tur 35C: eşlenmemiş dolu sütunların toplu kararı — true: bu yüklemede saklanmaz (sunucuya store_unmapped false) */
  yokSay?: boolean
  /** verilmezse (yeniden eşleme) toplu karar seçilemez, Sakla kalır */
  onYokSay?: (v: boolean) => void
  /** araç satırının başı (kart başlığı): ayrı başlık satırı açılmaz, ızgaraya dikey yer kalır (Tur 75) */
  bas?: ReactNode
}) {
  const { pre, type, pano, kullanim } = o
  const n = pre.headers.length
  const [gorunum, setGorunum] = useState<Gorunum>(n > GENIS_ESIK ? 'acik' : 'tumu')
  const [acilan, setAcilan] = useState<Set<number>>(new Set())
  const [kip, setKip] = useState<Kip>('heryer')
  if (gorunumAc !== null && gorunum !== 'tumu' && !acilan.has(gorunumAc) && kullanim[gorunumAc] === undefined && !supheMap.has(gorunumAc)) {
    setAcilan(new Set([...acilan, gorunumAc]))
    if (gorunum !== 'acik') setGorunum('acik')
  }
  const ad = (i: number) => pre.headers[i] || `${i + 1}. sütun`
  const alan = (k: string) => type.fields.find((f) => f.key === k)
  const alanAdi = (k: string) => alan(k)?.label ?? k
  const dosya = pre.akilli?.dosya ?? null
  const basliksiz = !!dosya?.baslikYok || pre.ilkSatirBaslik === false || (n > 0 && pre.basliksiz.every(Boolean))

  // örnek satırlar (≤200): ızgara + hücre denetimi bunlardan; tüm dosya kimlik kartı + sağlamada
  const paketli = (paketSatirlari?.length ?? 0) > 0
  const dagitikVar = !paketli && (sih?.ornekSatirlar.dagitik.length ?? 0) > 0
  // karar 2026-10-04 ("kasıyor"): üzerinde gezinmek (sütun vurgusu) tüm panoyu yeniden çizer; örnek satırlar ve hücre
  // denetimi yalnız eşleme/görünüm değişince yeniden hesaplanır (kural × örnek satır × hücreNedeni her çizimde koşuyordu).
  const satirlar: OrnekSatir[] = useMemo(
    () =>
      paketli
        ? paketSatirlari!.map((p) => ({ sira: p.sira, degerler: p.degerler, bolge: null, uc: [], toplamSatiri: false }))
        : sih
          ? izgaraSatirlari(sih, dagitikVar ? kip : 'ilk')
          : pre.rows.map((r, i) => ({ sira: i + 1, degerler: r, bolge: null, uc: [], toplamSatiri: false })),
    [paketli, paketSatirlari, sih, dagitikVar, kip, pre.rows],
  )
  const denetimSatirlari: OrnekSatir[] = useMemo(() => {
    if (!sih || paketli) return satirlar
    const g = new Map<number, OrnekSatir>()
    for (const s of [...sih.ornekSatirlar.ilk, ...sih.ornekSatirlar.dagitik]) if (!s.toplamSatiri) g.set(s.sira, s)
    return [...g.values()]
  }, [sih, satirlar, paketli])
  const ilkSiralar = new Set(sih?.ornekSatirlar.ilk.map((s) => s.sira) ?? pre.rows.map((_, i) => i + 1))

  // sütun başına kural: seçilen alanın türü (veri türü tablosu) ya da sütunun çoğunluk türü
  const kullanimSabit = useIcerikSabit(kullanim)
  const nedenOf = useMemo(() => {
    const kurallar = new Map<number, { tur: AlanTuru; kaynak: 'alan' | 'sutun'; yt: string[] }>()
    for (let c = 0; c < n; c++) {
      const f = kullanimSabit[c]
      if (!f) continue
      const t = alanTuruCoz(
        type.fields.find((x) => x.key === f),
        sih?.kartlar[c] ?? null,
      )
      if (!t) continue
      const yt = (sih?.saglama.tarih?.supheli ?? []).filter((s) => s.sutun === c && s.neden === 'yer_tutucu').map((s) => tarihOkunur(s.deger) ?? s.deger)
      kurallar.set(c, { ...t, yt })
    }
    // aynı (sütun, değer) bir kez denetlenir: ızgara hücreleri ve "N hücre" sayımı aynı önbellekten okur
    const onbellek = new Map<string, string | null>()
    const neden = (c: number, v: string): string | null => {
      const k = kurallar.get(c)
      if (!k) return null
      const anahtar = `${c}\u0000${v}`
      const o = onbellek.get(anahtar)
      if (o !== undefined) return o
      const r = hucreNedeni(k.tur, v, k.yt)
      const sonuc = r ? `${r}${k.kaynak === 'sutun' ? ' (alan türü sütunun çoğunluğundan)' : ''}` : null
      onbellek.set(anahtar, sonuc)
      return sonuc
    }
    return Object.assign(neden, { kurallar })
  }, [n, kullanimSabit, type.fields, sih])
  const hatali = useMemo(() => {
    const h = new Map<number, number>()
    for (const c of nedenOf.kurallar.keys()) {
      let say = 0
      for (const s of denetimSatirlari) if (nedenOf(c, s.degerler[c] ?? '')) say++
      if (say) h.set(c, say)
    }
    return h
  }, [nedenOf, denetimSatirlari])
  const mark = useCallback((r: SheetRow, c: number) => (r.span !== undefined || r.warn ? null : nedenOf(c, r.cells[c] ?? '')), [nedenOf])

  const baslikAnahtar = pre.headers.map((h, i) => (pre.basliksiz[i] || !h.trim() ? null : katla(h.trim())))
  const ayniBaslik = (i: number) => baslikAnahtar[i] !== null && baslikAnahtar.some((b, j) => j !== i && b === baslikAnahtar[i])
  const doluMu = (i: number) => {
    const k = sih?.kartlar[i]
    if (k?.doluluk != null) return k.doluluk > 0
    return pre.rows.some((r) => String(r[i] ?? '').trim()) || satirlar.some((s) => (s.degerler[i] ?? '').trim())
  }
  const supheli = (i: number) => supheMap.has(i) && kullanim[i] !== undefined
  const isaret = (i: number) =>
    sutunIsareti({
      esli: kullanim[i] !== undefined,
      hatali: hatali.get(i) ?? 0,
      supheli: supheli(i) || (kullanim[i] === undefined && supheMap.has(i)),
      ayniBaslik: ayniBaslik(i),
      dolu: doluMu(i),
      saklar: saklar && !pre.basliksiz[i],
      dikkat: kacanAlan.has(i),
    })
  const kaynakOf = (c: number): EslemeKaynagi | null => {
    const f = kullanim[c]
    if (!f) return null
    if (pano.oneri[c] !== undefined) return 'oneri'
    if (baslangic.onay[c] === f) return sablonAdi ? 'profil' : 'ogrenilmis'
    return 'onay'
  }
  const baslangicKul = { ...baslangic.oneri, ...baslangic.onay }

  const hepsi = pre.headers.map((_, i) => i)
  const eslenmemis = hepsi.filter((i) => kullanim[i] === undefined)
  const sup = hepsi.filter((i) => supheMap.has(i) || hatali.has(i))
  const acikMi = (i: number) => kullanim[i] !== undefined || acilan.has(i)
  const parcalar =
    gorunum === 'acik'
      ? acikGorunum(n, acikMi, (i) => supheMap.has(i) || hatali.has(i))
      : (gorunum === 'eslenmemis' ? eslenmemis : gorunum === 'supheli' ? sup : hepsi).map((i) => ({ tur: 'sutun' as const, i }))
  const gorunen = new Set(parcalar.flatMap((p) => (p.tur === 'sutun' ? [p.i] : [])))
  const acikSay = hepsi.filter((i) => acikMi(i) || supheMap.has(i) || hatali.has(i)).length
  const saklanan = eslenmemis.filter((i) => doluMu(i) && !pre.basliksiz[i]).length

  const sutunlar: (SheetColumn | SheetStrip)[] = parcalar.map((p) => {
    if (p.tur === 'serit') {
      const a = p.sutunlar[0]!
      const b = p.sutunlar[p.sutunlar.length - 1]!
      const etiket = a === b ? sutunHarfi(a) : `${sutunHarfi(a)}–${sutunHarfi(b)}`
      return {
        kind: 'strip',
        key: `s${a}`,
        label: etiket,
        count: p.sutunlar.length,
        title: `${etiket}: ${p.sutunlar.length} eşlenmemiş sütun — aç`,
        onOpen: () => setAcilan(new Set([...acilan, ...p.sutunlar])),
      }
    }
    const i = p.i
    const f = kullanim[i]
    const fa = f ? alan(f) : undefined
    const t = f ? alanTuruCoz(fa, sih?.kartlar[i] ?? null) : null
    const ks = kaynakOf(i)
    const sv = f ? seviye(f, i) : null
    const guven = ks ? guvenKademesi({ kaynak: ks, kademe: sv?.kademe ?? null, puan: sv?.puan ?? null, basliksiz }) : null
    const is = isaret(i)
    const fark = yeniden ? farkCipi(baslangicKul, kullanim, i, alanAdi) : null
    const nedenler = supheMap.get(i) ?? []
    return {
      kind: 'column',
      key: i,
      highlight: vurgu === i,
      dim: f === undefined,
      testId: `izgara-sutun-${i}`,
      onEnter: () => onVurgu(i),
      drop: {
        label: `${sutunHarfi(i)} sütununa alan bırakın`,
        accepts: (y) => y.startsWith('alan:'),
        onDrop: (y) => o.ata(i, y.slice(5)),
      },
      top: (
        <div data-testid={`sutun-ust-${i}`}>
          <SearchSelect
            label={`${sutunHarfi(i)} · ${ad(i)}: alan`}
            value={f ?? ''}
            dashed={!f}
            options={secenekler(i)}
            searchLabel="Alan ara"
            testId={`sutun-secici-${i}`}
            openSignal={acSinyal[i]}
            onAltDown={() => onKart(i)}
            title={f ? `${fa?.label ?? f} ← ${sutunHarfi(i)} · ${ad(i)}` : `${sutunHarfi(i)} · ${ad(i)}: eşleme yok`}
            trigger={
              f ? (
                <>
                  <Icon name={t ? TUR_SIMGE[t.tur] : 'columns-3'} size={13} />
                  <span>{kisaAd(fa?.label ?? f)}</span>
                </>
              ) : (
                <span className="dui-card__sub">— eşleme yok —</span>
              )
            }
            onChange={(v) => (v ? o.ata(i, v) : o.coz(i))}
          />
          <span className="dui-sheetgrid__mark" data-testid={`sutun-isaret-${i}`}>
            {ks && <span data-kaynak={ks}>{KAYNAK_METNI[ks]}</span>}
            {guven !== null && (
              <span className="dui-sheetgrid__dots" role="img" aria-label={`güven ${guven}/3`} data-guven={guven}>
                {[1, 2, 3].map((d) => (
                  <span key={d} data-on={d <= guven ? 'true' : undefined} />
                ))}
              </span>
            )}
            {is && (
              <span data-tone={is.ton === 'tehlike' ? 'tehlike' : is.ton === 'uyari' ? 'uyari' : undefined} data-isaret={is.metin}>
                {is.metin}
              </span>
            )}
            {(nedenler.length > 0 || hatali.has(i)) && (
              <Bilgi label={`${sutunHarfi(i)} · ${ad(i)}: neden`} title={`${sutunHarfi(i)} · ${ad(i)}`} testId={`sutun-neden-${i}`}>
                {[
                  ...nedenler,
                  ...(hatali.has(i) ? [`örnek ${fmtInt(denetimSatirlari.length)} satırdan ${fmtInt(hatali.get(i)!)} hücre ${t ? (t.tur === 'tarih' ? 'tarih' : t.tur === 'sayi' ? 'sayı' : 'metin') : ''} kuralına uymuyor; nedeni hücrenin ipucunda`] : []),
                ].join(' · ')}
              </Bilgi>
            )}
          </span>
          {fark && (
            <span className="dui-sheetgrid__diff" data-testid={`fark-cipi-${i}`}>
              {fark}
            </span>
          )}
        </div>
      ),
      head: ad(i),
      headSub: <Num>{sutunHarfi(i)}</Num>,
      headButton: { label: `${sutunHarfi(i)} · ${ad(i)} sütun kartı`, title: ad(i), onClick: () => onKart(i), onFocus: () => onVurgu(i) },
    }
  })

  // başlığın üstündeki satırlar (sönük) + örnek satırlar; satır numarasından "Başlık satırı yap"
  const ust: SheetRow[] =
    onBaslikSatiri && dosya && !dosya.baslikYok
      ? dosya.ustSatirlar.map((u, k) => ({ key: `u${u.satir}`, num: u.satir + 1, note: 'başlığın üstü', cells: [], span: u.metin, dim: true, rule: k === dosya.ustSatirlar.length - 1 }))
      : []
  const veri: SheetRow[] = satirlar.map((s, k) =>
    paketli
      ? { key: `p${k}`, num: fmtInt(s.sira), lead: paketSatirlari![k]!.lead, cells: s.degerler }
      : {
          key: s.sira,
          num: fmtInt(s.sira),
          note: sih ? (s.toplamSatiri ? 'toplam satırı' : satirNedeni(s, ad, ilkSiralar.has(s.sira))) : undefined,
          cells: s.degerler,
          warn: s.toplamSatiri,
        },
  )
  const dosyaSatiri = (r: SheetRow): number | string => {
    if (typeof r.key === 'string') return Number(r.key.slice(1))
    if (!dosya || dosya.baslikSatiri === null) return 'Dosyanın satır numarası bilinmiyor'
    if (!ilkSiralar.has(r.key)) return 'Yalnız dosyanın ilk satırlarından seçilebilir'
    if (dosya.ayiklanan.length) return 'Bu dosyada ayıklanan satırlar var; satır numarası kesin değil — Okuma özetinden seçin'
    return dosya.baslikSatiri + dosya.baslikSatirSayisi + (r.key - 1)
  }
  const ornekToplam = paketli ? satirlar.length : sih ? sih.ornekSatirlar.ilk.length + sih.ornekSatirlar.dagitik.length : pre.rows.length
  const paketDosya = paketli ? new Set(paketSatirlari!.map((p) => p.lead)).size : 0
  const dip = sih?.saglama.toplam?.dipToplamSatiri ?? null

  const harita = n > GENIS_ESIK
  const haritaTon = (i: number): ColumnMapTone => (hatali.has(i) ? 'danger' : supheMap.has(i) || isaret(i)?.ton === 'uyari' ? 'warning' : kullanim[i] !== undefined ? 'on' : 'off')
  function haritaGit(i: number) {
    if (!gorunen.has(i)) {
      setAcilan(new Set([...acilan, i]))
      if (gorunum !== 'acik' && gorunum !== 'tumu') setGorunum('acik')
    }
    onVurgu(i)
    requestAnimationFrame(() => document.querySelector(`[data-testid="izgara-sutun-${i}"]`)?.scrollIntoView?.({ block: 'nearest', inline: 'center' }))
  }

  return (
    <div className="dui-stack dui-ia-ara-2" data-testid="dosya-izgarasi">
      <div className="dui-toolbar">
        {bas}
        <Segmented<Gorunum>
          label="Sütun süzgeci"
          value={gorunum}
          onChange={(v) => {
            setGorunum(v)
            if (v === 'acik') setAcilan(new Set())
          }}
          options={[
            { value: 'acik', label: `Açık ${fmtInt(acikSay)}` },
            { value: 'eslenmemis', label: `Eşlenmemiş ${fmtInt(eslenmemis.length)}` },
            { value: 'supheli', label: `Şüpheli ${fmtInt(sup.length)}` },
            { value: 'tumu', label: `Tümü ${fmtInt(n)}` },
          ]}
        />
        {sih && !paketli && (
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
        {gorunum === 'eslenmemis' && eslenmemis.length > 0 && (
          <span className="dui-toolbar" data-testid="toplu-eslenmemis" role="group" aria-label="Eşlenmemiş sütunlar: toplu">
            <Button
              icon={yokSay ? undefined : 'check'}
              variant={yokSay ? 'ghost' : undefined}
              disabled={!saklar || !onYokSay}
              aria-pressed={!yokSay}
              onClick={() => onYokSay?.(false)}
            >
              {saklar ? `Sakla · ${fmtInt(saklanan)}` : 'Bu türde saklanmaz'}
            </Button>
            <Button
              icon={yokSay ? 'check' : undefined}
              variant={yokSay ? undefined : 'ghost'}
              disabled={!saklar || !onYokSay}
              aria-pressed={yokSay}
              onClick={() => onYokSay?.(true)}
            >
              Yok say
            </Button>
            <Bilgi label="Eşlenmemiş sütunlar: Sakla / Yok say" title="Eşlenmemiş sütunlar" testId="toplu-bilgi">
              {saklar
                ? onYokSay
                  ? `Eşlenmeyen dolu sütunlar varsayılan olarak serbest alan olarak saklanır (veri atılmaz). “Yok say” seçilirse bu yüklemede eşlenmeyen sütunların hiçbiri saklanmaz; eşlenen alanlar etkilenmez.`
                  : `Eşlenmeyen dolu sütunlar serbest alan olarak saklanır (veri atılmaz). Yeniden eşlemede ilk yüklemenin kararı geçerlidir.`
                : 'Bu veri türü eşlenmeyen sütunu saklamaz.'}
              {pre.basliksiz.some(Boolean) ? ' Başlıksız sütun saklanmaz.' : ''}
            </Bilgi>
          </span>
        )}
        {harita && (
          <ColumnMap
            label="Sütun haritası"
            testId="sutun-haritasi"
            onPick={haritaGit}
            items={hepsi.map((i) => ({ key: i, short: sutunHarfi(i), title: `${sutunHarfi(i)} · ${ad(i)}${kullanim[i] ? ` → ${alanAdi(kullanim[i]!)}` : ''}`, tone: haritaTon(i), visible: gorunen.has(i) }))}
          />
        )}
      </div>
      {parcalar.length === 0 ? (
        <span className="dui-card__sub">{gorunum === 'supheli' ? 'Şüpheli sütun yok.' : 'Eşlenmemiş sütun yok.'}</span>
      ) : satirlar.length === 0 && ust.length === 0 ? (
        <>
          <SheetGrid label="Dosya önizleme" columns={sutunlar} rows={[]} testId="izgara-tablo" />
          <span className="dui-card__sub">Örnek satır yok: yalnız başlıklar okundu.</span>
        </>
      ) : (
        <SheetGrid
          label="Dosya önizleme"
          columns={sutunlar}
          rows={[...ust, ...veri]}
          testId="izgara-tablo"
          mark={mark}
          rowAction={
            onBaslikSatiri
              ? {
                  label: 'Başlık satırı yap',
                  can: (r) => (typeof dosyaSatiri(r) === 'number' ? true : (dosyaSatiri(r) as string)),
                  run: (r) => {
                    const s = dosyaSatiri(r)
                    if (typeof s === 'number') onBaslikSatiri(s)
                  },
                }
              : undefined
          }
        />
      )}
      <span className="dui-card__sub" data-testid="izgara-not">
        <Num>{fmtInt(ornekToplam)}</Num> örnek satırdan <Num>{fmtInt(satirlar.length)}</Num>’i gösteriliyor
        {paketli && (
          <>
            {' · türün '}
            <Num>{fmtInt(paketDosya)}</Num> dosyasından; satır başında dosya numarası
          </>
        )}
        {pre.total !== null && (
          <>
            {' · dosyanın tamamı: '}
            <Num>{fmtInt(pre.total)}</Num> satır
          </>
        )}
        {basliksiz ? ' · başlıksız dosya: öneriler değerlerden, güven en çok 2' : ''}
        {dip && ` · ${dip.dosyaSatiri ? `dosya satırı ${fmtInt(dip.dosyaSatiri)}` : `kayıt ${fmtInt(dip.sira)}`} “${dip.metin}”: ${dip.genel ? 'dip toplam satırı' : 'toplam satırı'}, ${dip.ayiklandi ? 'yazılmaz' : 'önizlemede görünür, yazılırken ayıklanır'}`}
      </span>
    </div>
  )
}
