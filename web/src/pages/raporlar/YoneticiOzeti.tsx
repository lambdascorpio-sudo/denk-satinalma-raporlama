/**
 * Tur 88-P (tasarım Yonetici.dc.html): dönem özeti baskısının İLK sayfası — yönetici özeti. Yalnız baskıda görünür
 * (`dui-printonly`), ekranda yok. Sayı uydurmaz: cevap cümlesi ve kutular raporun kendi sayılarından, Öne çıkanlar /
 * Dikkat isteyenler tablo satırlarından (en yüksek tasarruf · olumsuz tasarruf ve kıyası olmayan büyük harcama; en çok
 * 6'şar), dayanak şeridi raporun dayanağından. Eksik değer "veri yok" der, 0 yazmaz.
 */
import { useContext, type ReactNode } from 'react'
import { MeContext } from '../../auth/MeContext'
import { baskiOneki } from '../../auth/session'
import { Icon, NoData, fmtInt } from '../../ui'
import { kpiEtiketi, sayiMetni, type HazirSonuc } from './hazir'

/** Yönetici özeti sayfası olan raporlar */
export const YONETICI_OZETI_RAPORLARI: ReadonlySet<string> = new Set(['donem-ozeti'])
export const OZET_SATIR_EN_COK = 6

export interface OzetSatiri {
  ad: string
  /** sağdaki tutar metni (TL) */
  deger: string
  alt: string
  ton: 'iyi' | 'kotu' | 'notr'
}

const sayi = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const yuzde = (x: number) => `%${x.toLocaleString('tr-TR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`
const tl = (v: number) => `${fmtInt(Math.round(v)) ?? '—'} TL`

/** Bizim fiyatın diğer tekliflerin ortalamasına göre farkı (aynı satırın iki fiyatı, para biriminden bağımsız oran) */
function fiyatFarki(r: Record<string, unknown>): number | null {
  const bizim = sayi(r.kiyas_fiyat)
  const diger = sayi(r.diger_fiyat)
  return bizim !== null && diger !== null && bizim > 0 && diger > 0 ? ((diger - bizim) / diger) * 100 : null
}

/** Tur 88-E: fark yüzdesi yalnız tasarrufla AYNI yöndeyse ve yazılınca sıfır okunmuyorsa (≥ %0,1) yazılır; tasarruf
 *  kalem bazında kurla, fiyatlar miktar ağırlıklı hesaplanır — ters işaretli yüzde ("%-3,0 ucuz") yalan olurdu. */
function yonluFark(r: Record<string, unknown>, yon: 1 | -1): number | null {
  const f = fiyatFarki(r)
  return f !== null && f * yon >= 0.05 ? f * yon : null
}

/** Tablo satırlarından Öne çıkanlar (tasarrufu en yüksek) ve Dikkat isteyenler (olumsuz tasarruf, sonra kıyası olmayan
 *  en büyük harcama); her liste en çok 6. */
export function ozetSatirlari(h: HazirSonuc): { one: OzetSatiri[]; dikkat: OzetSatiri[] } {
  const satirlar = h.tablo?.satirlar ?? []
  const ad = (r: Record<string, unknown>) => String(r.urun ?? r.kod ?? '—')
  const tasarruflu = satirlar.filter((r) => sayi(r.tasarruf) !== null)
  const one = tasarruflu
    .filter((r) => (sayi(r.tasarruf) ?? 0) > 0)
    .sort((a, b) => (sayi(b.tasarruf) ?? 0) - (sayi(a.tasarruf) ?? 0))
    .slice(0, OZET_SATIR_EN_COK)
    .map((r): OzetSatiri => {
      const f = yonluFark(r, 1)
      return { ad: ad(r), deger: tl(sayi(r.tasarruf) ?? 0), alt: f === null ? 'diğer tekliflerin ortalamasına göre' : `diğer tekliflerin ortalamasından ${yuzde(f)} ucuz`, ton: 'iyi' }
    })
  const eksi = tasarruflu
    .filter((r) => (sayi(r.tasarruf) ?? 0) < 0)
    .sort((a, b) => (sayi(a.tasarruf) ?? 0) - (sayi(b.tasarruf) ?? 0))
    .map((r): OzetSatiri => {
      const f = yonluFark(r, -1)
      return { ad: ad(r), deger: tl(sayi(r.tasarruf) ?? 0), alt: f === null ? 'diğer tekliflerin ortalamasından pahalı' : `diğer tekliflerin ortalamasından ${yuzde(f)} pahalı`, ton: 'kotu' }
    })
  // Tur 88-E: "kıyaslanabilir teklif yok" yalnız kıyaslanan kalemi OLMAYAN üründe (teklifli = 0). Diğer teklifi olup
  // tasarrufu boş kalan (kur yok vb.) ürün kıyassız sayılmaz.
  const kiyassiz = satirlar
    .filter((r) => sayi(r.teklifli) === 0 && sayi(r.harcama) !== null)
    .sort((a, b) => (sayi(b.harcama) ?? 0) - (sayi(a.harcama) ?? 0))
    .map((r): OzetSatiri => ({ ad: ad(r), deger: tl(sayi(r.harcama) ?? 0), alt: 'kıyaslanabilir teklif yok · tutar harcamadır', ton: 'notr' }))
  return { one, dikkat: [...eksi, ...kiyassiz].slice(0, OZET_SATIR_EN_COK) }
}

interface Kutu {
  etiket: string
  deger: string | null
  alt: ReactNode
}

/** Tur 88-E: listelenen ürün sayısı listenin TÜMÜ (sayfalı yanıtta sayfa değil `sayfa.satir`). */
export function listelenenUrun(h: HazirSonuc): number | null {
  const t = h.tablo
  if (!t) return null
  return t.sayfa ? t.sayfa.satir : t.satirlar.length
}

/** Tur 88-E: Harcama kutusu sunucunun liste toplamından (`tablo.toplam.harcama`, sayfadan bağımsız); harcaması
 *  bilinmeyen ürün sayısı `tablo.toplam.harcama_bos`. Sunucu toplamı yoksa yalnız tüm liste eldeyse (sayfasız) satırlardan
 *  toplanır; sayfalı yanıtta sayfadan toplanmaz → veri yok (bos null). */
export function harcamaToplami(h: HazirSonuc): { toplam: number | null; bos: number | null } {
  const t = h.tablo
  if (!t) return { toplam: null, bos: null }
  if (t.toplam && 'harcama' in t.toplam) return { toplam: sayi(t.toplam.harcama), bos: sayi(t.toplam.harcama_bos) }
  if (t.sayfa) return { toplam: null, bos: null }
  const harcamalar = t.satirlar.map((r) => sayi(r.harcama))
  const bilinen = harcamalar.filter((v): v is number => v !== null)
  return { toplam: bilinen.length ? bilinen.reduce((a, v) => a + v, 0) : null, bos: harcamalar.length - bilinen.length }
}

function kutular(h: HazirSonuc): Kutu[] {
  const out: Kutu[] = []
  const sayiKutusu = (anahtar: string) => {
    const s = h.sayilar.find((x) => x.anahtar === anahtar)
    if (!s) return
    const { etiket, ek } = kpiEtiketi(s.ad)
    out.push({ etiket, deger: s.deger === null ? null : sayiMetni(s), alt: s.deger === null ? (s.neden ?? ek) : (s.alt ?? ek) })
  }
  sayiKutusu('tasarruf_oran')
  sayiKutusu('teklifli')
  const { toplam, bos } = harcamaToplami(h)
  const liste = listelenenUrun(h)
  out.push({
    etiket: 'Harcama',
    deger: toplam === null ? null : tl(toplam),
    alt: liste === null ? undefined : `listelenen ${fmtInt(liste)} ürün${bos ? ` · harcaması bilinmeyen ${fmtInt(bos)} ürün toplama girmedi` : ''}`,
  })
  sayiKutusu('grupsuz')
  return out.slice(0, 4)
}

/** Kutu değeri: sondaki birim sözcüğü (TL, kalem…) sayıdan küçük basılır; uzun tutar kutuya tek satırda sığar */
function Deger({ metin }: { metin: string }) {
  const m = /^(.*\S)\s+(\p{L}+)$/u.exec(metin)
  return (
    <b className="dui-num dui-ozet-sayfa__deger">
      {m ? m[1] : metin}
      {m && <span className="dui-ozet-sayfa__birim"> {m[2]}</span>}
    </b>
  )
}

function Liste({ baslik, ikon, ton, satirlar, bos }: { baslik: string; ikon: 'circle-check' | 'triangle-alert'; ton: 'iyi' | 'dikkat'; satirlar: OzetSatiri[]; bos: string }) {
  return (
    <section className={`dui-ozet-sayfa__liste dui-ozet-sayfa__liste--${ton}`} aria-label={baslik}>
      <h3 className="dui-ozet-sayfa__liste-baslik">
        <Icon name={ikon} size={14} />
        {baslik}
      </h3>
      {satirlar.length ? (
        <ul>
          {satirlar.map((s, i) => (
            <li key={`${s.ad}-${i}`} className="dui-ozet-sayfa__satir">
              <span className="dui-ozet-sayfa__ad">{s.ad}</span>
              <b className={`dui-num dui-ozet-sayfa__tutar${s.ton === 'iyi' ? ' dui-isaret-arti' : s.ton === 'kotu' ? ' dui-isaret-eksi' : ''}`}>{s.deger}</b>
              <span className="dui-ozet-sayfa__alt">{s.alt}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="dui-ozet-sayfa__alt">{bos}</p>
      )}
    </section>
  )
}

export function YoneticiOzeti({ h }: { h: HazirSonuc }) {
  // MeContext doğrudan: oturum dışı (test) çizimde null → baskiOneki "Denk" der; useCurrentUser burada fırlatırdı.
  const me = useContext(MeContext)
  if (!YONETICI_OZETI_RAPORLARI.has(h.id) || h.kilit || !h.tablo?.satirlar.length) return null
  const { one, dikkat } = ozetSatirlari(h)
  const d = h.dayanak
  const serit: { ad: string; deger: number | null }[] = [
    { ad: 'Kayıt', deger: d.kayit },
    { ad: 'Ürün (kapsam)', deger: h.tablo.satirSayisi },
    { ad: 'Listelenen ürün', deger: listelenenUrun(h) },
    { ad: 'Veri yok', deger: d.veriYok.length },
    { ad: 'Kur yok', deger: d.kurYok },
  ]
  return (
    <div className="dui-printonly dui-ozet-sayfa" data-testid="yonetici-ozeti">
      <header className="dui-ozet-sayfa__bas">
        <h2 className="dui-ozet-sayfa__baslik">Satınalma yönetici özeti</h2>
        <span className="dui-ozet-sayfa__marka">{baskiOneki(me)}</span>
      </header>
      <p className="dui-ozet-sayfa__cevap">{h.cevap}</p>
      <div className="dui-ozet-sayfa__kutular">
        {kutular(h).map((k) => (
          <div key={k.etiket} className="dui-ozet-sayfa__kutu">
            <span className="dui-ozet-sayfa__etiket">{k.etiket}</span>
            {k.deger === null ? <NoData /> : <Deger metin={k.deger} />}
            {k.alt && <span className="dui-ozet-sayfa__alt">{k.alt}</span>}
          </div>
        ))}
      </div>
      <div className="dui-ozet-sayfa__iki">
        <Liste baslik="Öne çıkanlar" ikon="circle-check" ton="iyi" satirlar={one} bos="Diğer tekliflerin ortalamasından ucuz alınan ürün yok" />
        <Liste baslik="Dikkat isteyenler" ikon="triangle-alert" ton="dikkat" satirlar={dikkat} bos="Olumsuz tasarruf ya da kıyassız ürün yok" />
      </div>
      <dl className="dui-ozet-sayfa__serit">
        {serit.map((s) => (
          <div key={s.ad}>
            <dt>{s.ad}</dt>
            <dd className="dui-num">{s.deger === null ? 'veri yok' : fmtInt(s.deger)}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}
