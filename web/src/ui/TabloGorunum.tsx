/**
 * Kayıtlı tablo görünümü menüsü (Mesaj 30): görünüm = filtre + sıra + sütunlar. Ad, yıldız, tablo başına bir varsayılan.
 * Değişince adın yanında nokta: Kaydet / Yeni görünüm / Geri al. Süzgeç kaydedilmez (görünüm her dönemde çalışır).
 * Saklama çağıranda (sunucu); bu bileşen yalnız çizer. İş alanı kelimesi YOK — tablo adı çağırandan.
 */
import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { Icon } from './Icon'
import { AracSatirindaContext } from './TabloFiltre'

/**
 * Tur 39 — "Görünüm" ve "Görünümler" tek menü: sayfanın kayıtlı görünümleri (kabuk "⋯" menüsündeki ayrı öğe) araç
 * satırındaki tablo görünüm menüsünde ayrı bölüm olarak çizilir. Kabuk bölümü verir; menü üstlenince kabuk "⋯"
 * öğesini kaldırır (iki yer olmaz). Araç satırında olmayan (çekmece, küçük tablo) menü üstlenmez.
 */
export interface EkGorunumBolumu {
  baslik: string
  /** bölüm gövdesi (liste + kaydet/sil); `kapat` menüyü kapatır */
  govde: (kapat: () => void) => ReactNode
  /** kaydedilmemiş değişiklik */
  kirli: boolean
  /** menü açılınca (liste istenir) */
  ac: () => void
  /** üstlen; dönen işlev bırakır */
  sahiplen: () => () => void
}

export const EkGorunumContext = createContext<EkGorunumBolumu | null>(null)

export interface TabloGorunumu {
  id: string
  ad: string
  /** "3 filtre · 10 sütun" gibi kısa tarif */
  tarif?: string
  yildiz: boolean
  varsayilan: boolean
  /** başkasının paylaştığı (yalnız açılır, düzenlenmez) */
  paylasilan?: string | null
  /** kendi görünümünü sil (verilmezse menüde sil düğmesi yok) */
  onSil?: () => Promise<void> | void
}

export function TabloGorunumMenusu({
  tabloAdi,
  gorunumler,
  aktifId,
  degisti,
  onAc,
  onKaydet,
  onYeni,
  onGeriAl,
  hata,
}: {
  tabloAdi: string
  gorunumler: TabloGorunumu[]
  aktifId: string | null
  degisti: boolean
  onAc: (id: string | null) => void
  /** etkin görünümün üzerine yaz */
  onKaydet: () => void
  onYeni: (ad: string, s: { varsayilan: boolean; yildiz: boolean }) => Promise<void>
  onGeriAl: () => void
  hata?: string | null
}) {
  const [menu, setMenu] = useState(false)
  const menuTut = useEkrandaTut<HTMLDivElement>()
  const [kaydet, setKaydet] = useState(false)
  const [silinecek, setSilinecek] = useState<string | null>(null)
  const ref = useRef<HTMLSpanElement>(null)
  const aracta = useContext(AracSatirindaContext)
  const ekBaglam = useContext(EkGorunumContext)
  const ek = aracta ? ekBaglam : null
  const ekSahiplen = ek?.sahiplen
  useLayoutEffect(() => (ekSahiplen ? ekSahiplen() : undefined), [ekSahiplen])
  useEffect(() => {
    if (!menu) return
    const down = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setMenu(false)
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        setMenu(false)
      }
    }
    document.addEventListener('mousedown', down)
    document.addEventListener('keydown', key, true)
    return () => {
      document.removeEventListener('mousedown', down)
      document.removeEventListener('keydown', key, true)
    }
  }, [menu])
  const aktif = gorunumler.find((g) => g.id === aktifId) ?? null
  const sirali = [...gorunumler].sort((a, b) => Number(b.yildiz) - Number(a.yildiz))
  const benim = sirali.filter((g) => !g.paylasilan)
  const paylasilan = sirali.filter((g) => g.paylasilan)
  const sec = (fn: () => void) => () => {
    setMenu(false)
    fn()
  }
  const kirli = degisti || !!ek?.kirli
  return (
    <span ref={ref} className="dui-tf-indir">
      <button
        type="button"
        className="dui-btn dui-btn--default"
        aria-label="Görünüm"
        title={aktif ? `Görünüm: ${aktif.ad}` : 'Görünüm'}
        aria-haspopup="menu"
        aria-expanded={menu}
        onClick={() => {
          if (!menu) ek?.ac()
          setSilinecek(null)
          setMenu((m) => !m)
        }}
      >
        <Icon name="bookmark" />
        <span className="dui-tf-arac__ad">{aktif ? aktif.ad : 'Görünüm'}</span>
        {kirli && <span className="dui-tf-gorunum__nokta" title="kaydedilmemiş değişiklik" />}
        <Icon name="chevron-down" size={14} />
      </button>
      {menu && (
        <div ref={menuTut} role="menu" aria-label={`${tabloAdi} görünümleri`} className="dui-tf-menu dui-tf-menu--end dui-tf-menu--gorunum">
          {ek && <span className="dui-tf-grup__ad">Tablo · filtre, sıra, sütunlar</span>}
          {degisti && aktif && !aktif.paylasilan && (
            <button type="button" role="menuitem" onClick={sec(onKaydet)}>
              Kaydet · {aktif.ad}
            </button>
          )}
          {degisti && (
            <button type="button" role="menuitem" onClick={sec(onGeriAl)}>
              Geri al
            </button>
          )}
          <button type="button" role="menuitem" onClick={sec(() => onAc(null))}>
            Tüm {tabloAdi}
          </button>
          {benim.map((g) =>
            silinecek === g.id && g.onSil ? (
              <div key={g.id} className="dui-tf-menu__satir" role="group" aria-label={`${g.ad}: silinsin mi`}>
                <span className="dui-tf-menu__soru">“{g.ad}” silinsin mi?</span>
                <button type="button" role="menuitem" className="dui-tf-menu__tehlike" onClick={sec(() => void g.onSil?.())}>
                  Sil
                </button>
                <button type="button" role="menuitem" onClick={() => setSilinecek(null)}>
                  Vazgeç
                </button>
              </div>
            ) : (
              <div key={g.id} className="dui-tf-menu__satir">
                <button type="button" role="menuitem" aria-current={g.id === aktifId || undefined} onClick={sec(() => onAc(g.id))}>
                  {g.yildiz && <Icon name="bookmark" size={12} />} {g.ad}
                  {g.varsayilan && <span className="dui-tf-pencere__not"> · varsayılanım</span>}
                  {g.tarif && <span className="dui-tf-pencere__not"> · {g.tarif}</span>}
                </button>
                {g.onSil && (
                  <button type="button" role="menuitem" className="dui-tf-menu__sil" aria-label={`${g.ad}: sil`} title="Sil" onClick={() => setSilinecek(g.id)}>
                    <Icon name="x" size={12} />
                  </button>
                )}
              </div>
            ),
          )}
          {paylasilan.length > 0 && <span className="dui-tf-grup__ad">Benimle paylaşılan</span>}
          {paylasilan.map((g) => (
            <button key={g.id} type="button" role="menuitem" onClick={sec(() => onAc(g.id))}>
              {g.ad}
              <span className="dui-tf-pencere__not"> · {g.paylasilan}</span>
            </button>
          ))}
          <button type="button" role="menuitem" onClick={sec(() => setKaydet(true))}>
            Bu hali yeni görünüm olarak kaydet
          </button>
          {ek && (
            <section className="dui-tf-menu__bolum" aria-label={ek.baslik}>
              <span className="dui-tf-grup__ad">{ek.baslik}</span>
              {ek.govde(() => setMenu(false))}
            </section>
          )}
        </div>
      )}
      {kaydet && <KaydetDiyalogu tabloAdi={tabloAdi} onKapat={() => setKaydet(false)} onYeni={onYeni} hata={hata ?? null} />}
    </span>
  )
}

function KaydetDiyalogu({ tabloAdi, onKapat, onYeni, hata }: { tabloAdi: string; onKapat: () => void; onYeni: (ad: string, s: { varsayilan: boolean; yildiz: boolean }) => Promise<void>; hata: string | null }) {
  const [ad, setAd] = useState('')
  const [varsayilan, setVarsayilan] = useState(false)
  const [yildiz, setYildiz] = useState(false)
  const [bekle, setBekle] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => ref.current?.focus(), [])
  async function gonder(e: FormEvent) {
    e.preventDefault()
    if (!ad.trim() || bekle) return
    setBekle(true)
    try {
      await onYeni(ad.trim(), { varsayilan, yildiz })
      onKapat()
    } catch {
      // hata çağırandan `hata` ile gelir; diyalog açık kalır
    } finally {
      setBekle(false)
    }
  }
  return (
    <div role="dialog" aria-label="Görünüm olarak kaydet" className="dui-tf-katman dui-tf-katman--sayfa dui-tf-secici" onKeyDown={(e) => e.key === 'Escape' && onKapat()}>
      <form className="dui-tf-pencere dui-tf-pencere--bolmeli" onSubmit={gonder}>
        <div className="dui-tf-pencere__bas">
          <span className="dui-tf-pencere__ad">Görünüm olarak kaydet</span>
        </div>
        <div className="dui-tf-pencere__govde">
          <p className="dui-tf-pencere__not">{tabloAdi} tablosu · filtre, sıra ve sütunlar birlikte kaydedilir. Süzgeç kaydedilmez: görünüm açılınca o anki Süzgeç geçerli.</p>
          <label className="dui-tf-alan dui-tf-alan--dikey">
            <span>Ad</span>
            <input ref={ref} type="text" aria-label="Ad" className="dui-tf-input" maxLength={80} value={ad} onChange={(e) => setAd(e.target.value)} />
          </label>
          <label className="dui-tf-deger">
            <input type="checkbox" checked={varsayilan} onChange={() => setVarsayilan((v) => !v)} />
            <span>{tabloAdi} için varsayılanım · sayfa bu görünümle açılır</span>
          </label>
          <label className="dui-tf-deger">
            <input type="checkbox" checked={yildiz} onChange={() => setYildiz((v) => !v)} />
            <span>Yıldızla · görünüm menüsünde üstte</span>
          </label>
          <p className="dui-tf-pencere__not">Yalnız siz görürsünüz.</p>
          {hata && (
            <p className="dui-tf-pencere__not" role="alert">
              {hata}
            </p>
          )}
        </div>
        <div className="dui-tf-pencere__alt">
          <button type="button" className="dui-btn dui-btn--ghost" onClick={onKapat}>
            Vazgeç
          </button>
          {!ad.trim() && <span className="dui-btn-neden">Önce ad yazın</span>}
          <button type="submit" className="dui-btn dui-btn--primary" disabled={!ad.trim() || bekle}>
            Kaydet
          </button>
        </div>
      </form>
    </div>
  )
}
