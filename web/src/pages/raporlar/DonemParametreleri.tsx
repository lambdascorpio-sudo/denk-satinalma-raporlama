/**
 * Tur 41 P — "Dönem satınalma özeti" parametre şeridi (kullanıcının raporu: Q3 · PO001 · ilk 8 · hizmet grupları).
 * Durum YALNIZ adreste (paylaşılabilir bağlantı): dönem `bas`/`bit` (Tur 39 U2 deseni), evrak tipi `f=evrak_tipi:…`
 * (kabuğun süzgeciyle AYNI parametre — çubuktaki çip de aynı seçimi gösterir), ilk N `n` (8 = varsayılan, adrese
 * yazılmaz), hizmet sayılacak ürün grupları `hizmet` (tekrarlanabilir kimlik). Seçenekler VERİDEN: evrak tipleri
 * `/api/filters/values`, ürün grupları kategori ağacı — sabit liste yok. Kişi raporu dönem + evrak tipini paylaşır.
 */
import { useMemo, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'
import { useApiGet } from '../../api/query'
import { useFilters } from '../../shell/filters'
import { parseValues } from '../../shell/SuzgecCubugu'
import { writeSuzgecler } from '../../shell/suzgec'
import { Button, Checkbox, Field, Popover, dugmeSinifi, Select, TextInput, WizardSecim, fmtInt } from '../../ui'
import { TarihAraligiSecici, type TarihAraligi } from '../urunler/TarihAraligi'
import {
  DONEM_OZETI_KARDES,
  ILK_N_EN_COK,
  ILK_N_RAPORU,
  ILK_N_VARSAYILAN,
  KIRILIMLAR,
  PARCALI_EN_AZ,
  PARCALI_GUN,
  PARCALI_RAPORU,
  SIRALAR,
  SIRA_VARSAYILAN,
  TESLIM_RAPORU,
  kisaMetinOku,
  siraOku,
  type SiraSecenekleri,
  buCeyrek,
  ceyrekAraligi,
  gecenCeyrek,
  hizmetOku,
  ilkNOku,
  kirilimOku,
  tamOku,
  urunGrubuAra,
  urunGruplariDuz,
} from './hazir'

const EVRAK = 'evrak_tipi'
const CEYREKLER = [1, 2, 3, 4] as const

/** Adresteki n/hizmet → API sorgusu (yalnız dönem özeti raporlarında; geçersiz n sunucuya gitmez). */
export function useDonemParametreleri(hazirId: string) {
  const [sp] = useSearchParams()
  const aktif = hazirId in DONEM_OZETI_KARDES
  const n = aktif ? ilkNOku(sp.get('n')) : null
  const hizmetKey = aktif ? sp.getAll('hizmet').join(',') : ''
  const hizmet = useMemo(() => hizmetOku(hizmetKey ? hizmetKey.split(',') : []), [hizmetKey])
  // Tur 46-C ek iş: İlk N sıralama ölçütü (yalnız ürün özeti); harcama = varsayılan, adrese yazılmaz. Birim yalnız miktar /
  // fiyatta, para birimi yalnız fiyatta gider (yoksa sunucu kapsamda en sık olanı seçer ve yanıtta söyler)
  const urun = hazirId === ILK_N_RAPORU
  const sira = urun ? siraOku(sp.get('sira')) : null
  const birim = sira === 'miktar' || sira === 'fiyat' ? kisaMetinOku(sp.get('birim'), 20) : null
  const paraBirimi = sira === 'fiyat' ? kisaMetinOku(sp.get('para_birimi'), 10) : null
  const sorgu: { n?: string; hizmet?: string[]; sira?: string; birim?: string; para_birimi?: string } = {}
  if (n !== null) sorgu.n = String(n)
  if (hizmet.length) sorgu.hizmet = hizmet.map(String)
  if (sira && sira !== SIRA_VARSAYILAN) sorgu.sira = sira
  if (sorgu.sira && birim) sorgu.birim = birim
  if (sorgu.sira && paraBirimi) sorgu.para_birimi = paraBirimi
  const siraEk: { sira?: string; birim?: string; para_birimi?: string } = {}
  if (sorgu.sira) siraEk.sira = sorgu.sira
  if (sorgu.birim) siraEk.birim = sorgu.birim
  if (sorgu.para_birimi) siraEk.para_birimi = sorgu.para_birimi
  return { aktif, n, hizmet, sorgu, siraEk }
}

/** Tur 42 K1: teslim-sozu kırılımı (`kirilim`) ve parçalı alım eşikleri (`gun`, `en_az`) adresten — varsayılan adrese
 * yazılmaz; geçersiz değer sunucuya gitmez (sunucu varsayılanıyla çalışır, Dayanak'ta yazılır). */
export function useRaporSecenekleri(hazirId: string) {
  const [sp] = useSearchParams()
  const kirilim = hazirId === TESLIM_RAPORU ? kirilimOku(sp.get('kirilim')) : null
  const parcali = hazirId === PARCALI_RAPORU
  const gun = parcali ? tamOku(sp.get('gun'), PARCALI_GUN) : null
  const enAz = parcali ? tamOku(sp.get('en_az'), PARCALI_EN_AZ) : null
  const sorgu: { kirilim?: string; gun?: string; en_az?: string } = {}
  if (kirilim) sorgu.kirilim = kirilim
  if (gun !== null) sorgu.gun = String(gun)
  if (enAz !== null) sorgu.en_az = String(enAz)
  const ek: { kirilim?: string; gun?: number; en_az?: number } = {}
  if (kirilim) ek.kirilim = kirilim
  if (gun !== null) ek.gun = gun
  if (enAz !== null) ek.en_az = enAz
  return { aktif: hazirId === TESLIM_RAPORU || parcali, sorgu, ek }
}

/** Aralık alan hazır raporun şeridi (dönem özeti dışı): tarih aralığı + Bu çeyrek / Geçen çeyrek + raporun parametreleri. */
export function RaporSecenekleri({ hazirId, donem, aralikli }: { hazirId: string; donem: Props['donem']; aralikli: boolean }) {
  const [sp, setSp] = useSearchParams()
  const bugun = new Date()
  const esit = (a: TarihAraligi) => donem.aralik?.bas === a.bas && donem.aralik?.bit === a.bit
  const hizli = [
    { ad: 'Bu çeyrek', a: buCeyrek(bugun) },
    { ad: 'Geçen çeyrek', a: gecenCeyrek(bugun) },
  ]
  const yaz = (ad: string, v: string | null) =>
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (v === null) next.delete(ad)
      else next.set(ad, v)
      return next
    })
  return (
    <div className="dui-toolbar dui-noprint" role="group" aria-label="Rapor parametreleri" data-testid="rapor-secenekleri">
      {aralikli && (
        <span className="dui-toolbar" role="group" aria-label="Hızlı dönem">
          {hizli.map((x) => (
            <Button key={x.ad} variant={esit(x.a) ? 'primary' : 'ghost'} aria-pressed={esit(x.a)} onClick={() => donem.ayarla(x.a)}>
              {x.ad}
            </Button>
          ))}
        </span>
      )}
      {/* Tur 77: "Tesise göre" görünümünde bu seçim sonucu değiştirmez; görünürse okuyan seçtiği kırılımın geldiğini sanırdı */}
      {hazirId === TESLIM_RAPORU && sp.get('tesise_gore') !== '1' && (
        <Select
          aria-label="Kırılım"
          value={kirilimOku(sp.get('kirilim')) ?? 'tedarikci'}
          onChange={(e) => yaz('kirilim', e.target.value === 'tedarikci' ? null : e.target.value)}
          options={KIRILIMLAR.map((k) => ({ value: k.value, label: `Kırılım: ${k.label}` }))}
        />
      )}
      {hazirId === PARCALI_RAPORU && (
        <>
          <SayiAlani key={`g${sp.get('gun')}`} ad="Pencere (gün)" sinir={PARCALI_GUN} deger={tamOku(sp.get('gun'), PARCALI_GUN) ?? PARCALI_GUN.varsayilan}
            onChange={(v) => yaz('gun', v === PARCALI_GUN.varsayilan ? null : String(v))} />
          <SayiAlani key={`e${sp.get('en_az')}`} ad="En az sipariş" sinir={PARCALI_EN_AZ} deger={tamOku(sp.get('en_az'), PARCALI_EN_AZ) ?? PARCALI_EN_AZ.varsayilan}
            onChange={(v) => yaz('en_az', v === PARCALI_EN_AZ.varsayilan ? null : String(v))} />
        </>
      )}
    </div>
  )
}

function SayiAlani({ ad, sinir, deger, onChange }: { ad: string; sinir: { min: number; max: number }; deger: number; onChange: (n: number) => void }) {
  const [taslak, setTaslak] = useState(String(deger))
  const gecerli = tamOku(taslak, sinir)
  const uygula = () => {
    if (gecerli !== null && gecerli !== deger) onChange(gecerli)
  }
  return (
    <Field label={ad} error={gecerli === null ? `${sinir.min}–${sinir.max} arası` : undefined}>
      <TextInput
        type="number"
        inputMode="numeric"
        min={sinir.min}
        max={sinir.max}
        aria-label={ad}
        value={taslak}
        onChange={(e) => setTaslak(e.target.value)}
        onBlur={uygula}
        onKeyDown={(e) => {
          if (e.key === 'Enter') uygula()
        }}
      />
    </Field>
  )
}

type Props = {
  hazirId: string
  donem: { aralik: TarihAraligi | null; yil: number | null; ayarla: (a: TarihAraligi | null) => void }
  /** kardeş rapor kullanıcının kataloğunda mı (kişi raporu `ekip.kisi` izni ister — yoksa bağlantı yok) */
  kardesVar: boolean
  /** Tur 46-C ek iş: sunucunun verdiği sıralama seçenekleri (kapsamdaki birim / para birimleri); yanıt gelmeden null */
  secenekler?: SiraSecenekleri | null
}

export function DonemParametreleri({ hazirId, donem, kardesVar, secenekler = null }: Props) {
  const { search } = useLocation()
  const kardes = DONEM_OZETI_KARDES[hazirId]
  const urunRaporu = hazirId === ILK_N_RAPORU
  const yilQ = donem.yil ?? (donem.aralik ? Number(donem.aralik.bas.slice(0, 4)) : new Date().getFullYear())
  const esit = (a: TarihAraligi) => donem.aralik?.bas === a.bas && donem.aralik?.bit === a.bit
  const bugun = new Date()
  const hizli: { ad: string; etiket: string; a: TarihAraligi }[] = [
    { ad: 'Bu çeyrek', etiket: 'Bu çeyrek', a: buCeyrek(bugun) },
    { ad: 'Geçen çeyrek', etiket: 'Geçen çeyrek', a: gecenCeyrek(bugun) },
    ...CEYREKLER.map((q) => ({ ad: `Q${q}`, etiket: `${yilQ} Q${q}`, a: ceyrekAraligi(yilQ, q) })),
  ]
  return (
    <div className="dui-toolbar dui-noprint" role="group" aria-label="Rapor parametreleri" data-testid="donem-parametreleri">
      <TarihAraligiSecici aralik={donem.aralik} yil={donem.yil} onChange={donem.ayarla} />
      {/* Tur 88-C (karar: "liste yapamadın mı?"): altı çeyrek düğmesi şeridi 412'de 3, 1366'da 2 satıra sarkıtıyordu →
          tek satır seçici "Çeyrek: Bu çeyrek ▾" (telefonda alt sayfa, geniş ekranda açılır liste) */}
      <WizardSecim
        ad="Çeyrek"
        secici
        bos="seçilmedi"
        testId="donem-hizli"
        secenekler={hizli.map((x) => ({ value: x.ad, label: x.etiket }))}
        deger={hizli.find((x) => esit(x.a))?.ad ?? ''}
        onSec={(v) => {
          const x = hizli.find((y) => y.ad === v)
          if (x) donem.ayarla(x.a)
        }}
      />
      <EvrakTipi />
      {urunRaporu && <IlkN />}
      {urunRaporu && <Siralama secenekler={secenekler} />}
      {urunRaporu && <HizmetGruplari />}
      {kardes && kardesVar && (
        <Link className={dugmeSinifi('ghost')} to={{ pathname: `/raporlar/hazir/${kardes.id}`, search }} data-testid="donem-kardes">
          {kardes.ad}
        </Link>
      )}
    </div>
  )
}

/** Evrak tipi: kabuğun alan süzgeci (`f=evrak_tipi:…`) — seçenekler bu firma/yıl kapsamındaki veriden, sipariş sayısıyla. */
function EvrakTipi() {
  const [, setSp] = useSearchParams()
  const { firma, yil, suzgec } = useFilters()
  const mevcut = suzgec.secimler.find((s) => s.alan === EVRAK && !s.op)   // 46-B: yalnız klasik seçim (koşullu çip ayrı)
  const secili = mevcut?.degerler ?? []
  const q = useApiGet('/api/filters/values', { query: { company_id: firma ?? undefined, year: yil ?? undefined, field: EVRAK, f: suzgec.f.length ? suzgec.f : undefined } })
  const liste = useMemo(() => parseValues(q.data), [q.data])
  const [taslak, setTaslak] = useState<string[] | null>(null)
  const gorunen = taslak ?? secili
  function uygula(degerler: string[]) {
    setSp((prev) => {
      const digerleri = suzgec.secimler.filter((s) => s.alan !== EVRAK || !!s.op)
      const next = writeSuzgecler(prev, [...digerleri, ...(degerler.length || mevcut?.bos ? [{ alan: EVRAK, degerler, bos: mevcut?.bos ?? false }] : [])])
      for (const b of suzgec.bozuk) if (!next.getAll('f').includes(b)) next.append('f', b)   // 45-C: koşullu zaten korunur
      return next
    })
    setTaslak(null)
  }
  const etiket = secili.length ? secili.join(', ') : 'tümü'
  return (
    <Popover
      trigger={<span data-testid="donem-evrak-etiket">Evrak tipi: {etiket}</span>}
      triggerLabel={`Evrak tipi: ${etiket}`}
      triggerClassName={dugmeSinifi()}
      title="Evrak tipi"
    >
      <div className="dui-stack" data-testid="donem-evrak">
        {q.isLoading && <p className="muted">Evrak tipleri yükleniyor</p>}
        {liste && !liste.values.length && <p className="muted">Bu kapsamda evrak tipi verisi yok</p>}
        {liste?.values.map((v) => (
          <Checkbox
            key={v.key}
            label={v.label}
            hint={`${v.code ? `${v.code} · ` : ''}${fmtInt(v.count) ?? '—'} sipariş`}
            checked={gorunen.includes(v.key)}
            onChange={(e) => setTaslak(e.target.checked ? [...gorunen, v.key].sort() : gorunen.filter((x) => x !== v.key))}
          />
        ))}
        <span className="dui-toolbar">
          <Button variant="primary" disabled={taslak === null} onClick={() => taslak && uygula(taslak)} data-testid="donem-evrak-uygula">
            Uygula
          </Button>
          {secili.length > 0 && (
            <Button variant="ghost" onClick={() => uygula([])}>
              Tümü
            </Button>
          )}
        </span>
      </div>
    </Popover>
  )
}

/** Tur 46-C ek iş (karar 2026-10-09): İlk N'in sıralama ölçütü. Miktar seçilince birim, fiyat seçilince birim + para
 * birimi seçimi açılır; seçenekler sunucunun kapsamdaki veriden verdiği liste (ürün sayısıyla), uydurma liste yok.
 * Ölçüt değişince birim / para birimi sıfırlanır (sunucu kapsamda en sık olanı seçer). */
function Siralama({ secenekler }: { secenekler: SiraSecenekleri | null }) {
  const [sp, setSp] = useSearchParams()
  const sira = siraOku(sp.get('sira')) ?? SIRA_VARSAYILAN
  const yaz = (degis: Record<string, string | null>) =>
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      for (const [k, v] of Object.entries(degis)) {
        if (v === null) next.delete(k)
        else next.set(k, v)
      }
      return next
    })
  const ayni = secenekler?.sira === sira
  const birim = kisaMetinOku(sp.get('birim'), 20) ?? (ayni ? secenekler?.birim : null) ?? ''
  const pb = kisaMetinOku(sp.get('para_birimi'), 10) ?? (ayni ? secenekler?.paraBirimi : null) ?? ''
  const liste = (xs: { deger: string; urun: number }[] | undefined, secili: string, ad: string) => {
    const l = (xs ?? []).map((x) => ({ value: x.deger, label: `${ad}: ${x.deger} · ${fmtInt(x.urun) ?? x.urun} ürün` }))
    return secili && !l.some((x) => x.value === secili) ? [{ value: secili, label: `${ad}: ${secili}` }, ...l] : l
  }
  return (
    <>
      {/* Etiket kutunun İÇİNDE ("Sıralama: …"): üstte etiket satırı çubuğun hizasını bozuyordu (karar 2026-10-09) */}
      <Select
        aria-label="Sıralama"
        value={sira}
        onChange={(e) => yaz({ sira: e.target.value === SIRA_VARSAYILAN ? null : e.target.value, birim: null, para_birimi: null })}
        options={SIRALAR.map((x) => ({ value: x.value, label: `Sıralama: ${x.label}` }))}
      />
      {(sira === 'miktar' || sira === 'fiyat') && (
        <Select aria-label="Birim" value={birim} onChange={(e) => yaz({ birim: e.target.value || null, para_birimi: null })} options={liste(ayni ? secenekler?.birimler : [], birim, 'Birim')} />
      )}
      {sira === 'fiyat' && (
        <Select aria-label="Para birimi" value={pb} onChange={(e) => yaz({ para_birimi: e.target.value || null })} options={liste(ayni ? secenekler?.paraBirimleri : [], pb, 'Para birimi')} />
      )}
    </>
  )
}

/** İlk N ürün (1–ILK_N_EN_COK tamsayı; 8 varsayılan ve adrese yazılmaz). Tur 87 (karar: "N sayıyı elle yazalım"): sayı
 *  kutusu, etiket satır içinde ("İlk [10] ürün") — kutu `.dui-input` (düğmelerle aynı yükseklik), üstte etiket satırı yok
 *  (karar 2026-10-09: hizayı bozuyordu). Her tuşta adres değişmez: Enter ya da odak kaybında uygulanır; geçersiz değerde
 *  eski değer kalır ve kutu altında neden yazar. Adres değişince kutu adresteki değerle yeniden kurulur (key). */
function IlkN() {
  const [sp, setSp] = useSearchParams()
  const n = ilkNOku(sp.get('n')) ?? ILK_N_VARSAYILAN
  const yaz = (v: number) =>
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (v === ILK_N_VARSAYILAN) next.delete('n')
      else next.set('n', String(v))
      return next
    })
  return <IlkNKutusu key={n} n={n} onChange={yaz} />
}

function IlkNKutusu({ n, onChange }: { n: number; onChange: (v: number) => void }) {
  const [taslak, setTaslak] = useState(String(n))
  const [neden, setNeden] = useState<string | null>(null)
  const uygula = () => {
    const v = ilkNOku(taslak)
    if (v === null) {
      setNeden(`1–${ILK_N_EN_COK} arası tamsayı yazın; ${n} kaldı`)
      setTaslak(String(n))
      return
    }
    if (v !== n) onChange(v)
  }
  return (
    <div className="dui-field">
      <label className="dui-toolbar">
        <span>İlk</span>
        <input
          className="dui-input dui-sayfalama__no"
          inputMode="numeric"
          aria-label="İlk N ürün"
          aria-invalid={neden !== null}
          value={taslak}
          onChange={(e) => {
            setTaslak(e.currentTarget.value.replace(/\D/g, '').slice(0, 3))
            setNeden(null)
          }}
          onBlur={uygula}
          onKeyDown={(e) => {
            if (e.key === 'Enter') uygula()
          }}
        />
        <span>ürün</span>
      </label>
      {neden && (
        <span className="dui-field__error" role="alert" data-testid="ilk-n-neden">
          {neden}
        </span>
      )}
    </div>
  )
}

/** Hizmet sayılacak ürün grupları: kategori ağacından çoklu seçim (alt grupları sunucuda dahil), aramalı. */
function HizmetGruplari() {
  const [sp, setSp] = useSearchParams()
  const secili = hizmetOku(sp.getAll('hizmet'))
  const q = useApiGet('/api/categories/')
  const gruplar = useMemo(() => urunGruplariDuz(q.data), [q.data])
  const [ara, setAra] = useState('')
  const [taslak, setTaslak] = useState<number[] | null>(null)
  const gorunen = taslak ?? secili
  const ad = new Map(gruplar.map((g) => [g.id, g.ad]))
  const etiket = secili.length ? (secili.length <= 2 ? secili.map((i) => ad.get(i) ?? `#${i}`).join(', ') : `${secili.length} grup`) : 'seçilmedi'
  function uygula(ids: number[]) {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      next.delete('hizmet')
      for (const i of [...ids].sort((a, b) => a - b)) next.append('hizmet', String(i))
      return next
    })
    setTaslak(null)
  }
  return (
    <Popover
      trigger={<span data-testid="donem-hizmet-etiket">Hizmet grupları: {etiket}</span>}
      triggerLabel={`Hizmet sayılacak ürün grupları: ${etiket}`}
      triggerClassName={dugmeSinifi()}
      title="Hizmet sayılacak ürün grupları"
    >
      <div className="dui-stack" data-testid="donem-hizmet">
        <p className="muted">Seçilen grup ve alt grupları hizmet, diğerleri malzeme sayılır; grubu boş kalem ayrı satırdır.</p>
        <TextInput type="search" aria-label="Ürün grubu ara" placeholder="Ürün grubu ara" value={ara} onChange={(e) => setAra(e.target.value)} />
        {q.isLoading && <p className="muted">Ürün grupları yükleniyor</p>}
        {q.data !== undefined && !gruplar.length && <p className="muted">Ürün grubu yok — önce Ayarlar › Kategoriler</p>}
        <div className="dui-stack" role="group" aria-label="Ürün grupları">
          {urunGrubuAra(gruplar, ara, gorunen).map((g) => (
            <Checkbox
              key={g.id}
              label={g.ad}
              hint={g.yol || undefined}
              checked={gorunen.includes(g.id)}
              onChange={(e) => setTaslak(e.target.checked ? [...gorunen, g.id] : gorunen.filter((x) => x !== g.id))}
            />
          ))}
        </div>
        <span className="dui-toolbar">
          <Button variant="primary" disabled={taslak === null} onClick={() => taslak && uygula(taslak)} data-testid="donem-hizmet-uygula">
            Uygula
          </Button>
          {secili.length > 0 && (
            <Button variant="ghost" onClick={() => uygula([])}>
              Seçimi kaldır
            </Button>
          )}
        </span>
      </div>
    </Popover>
  )
}
