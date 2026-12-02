/**
 * Tur 53 P1 (Mesaj 38 m38-hesap-kurallari) — Hesap kuralları listesi. Tek kaynak `GET /api/ayarlar/kurallar` (P0b):
 * kural sayısı, konular ve sıraları sunucu kaydından (tasarımın "30 kural" ve konu sayıları fikstürdür, koda girmez).
 * - Tümü: bütün kurallar konu başlıklı; tepede konu süzgeci (`?konu=`). Konu sayfası (`/ayarlar/kurallar/:konu`): yalnız o konu.
 * - `?vurgu=<kural anahtarı>` (ör. Süreç ve uyum → onay_siniri): satır 2 sn vurgulanır, sonra parametre adresten düşer.
 * - "Kural değişti" şeridi BİLGİDİR, durum değil (PLAN §4 R3): sunucuda arka plan hesabı yok; sonraki istek yeni kuralla
 *   hesaplanır. Sahte "hesaplanıyor" / ilerleme gösterilmez.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { EmptyState, MQ_PHONE, NoticeCard, Segmented, TekSatirMetin, useMedia } from '../../../ui'
import { TumunuGoster, useIlkN } from '../../satinalma/firmaGostergeleri'
import { QueryBlock } from '../../yonetim/durum'
import { fmtTs } from '../../yonetim/istek'
import { KuralSatiri } from './KuralSatiri'
import { kurallarCoz, useKurallar, type Kural, type KurallarYaniti } from './kuralVeri'

const VURGU_MS = 2000
export const TUMU = 'tumu'
/** Tur 83: telefonda konu başına ilk KURAL_ILK kural; kalan sessiz kesilmez — "Tümünü göster (n)". Vurgulanan kural
 *  gizli kısımdaysa liste tam açılır (bağlantı kuralı bulup kaydırır). */
export const KURAL_ILK = 5

function KuralTablosu({ ad, kurallar, vurgu, onYazildi }: { ad: string; kurallar: Kural[]; vurgu: string | null; onYazildi: () => void }) {
  const telefon = useMedia(MQ_PHONE)
  const vurguGizli = !!vurgu && kurallar.slice(KURAL_ILK).some((k) => k.anahtar === vurgu || !!k.firmaIstisnasi?.some((i) => i.anahtar === vurgu))
  const ilkN = useIlkN(kurallar, KURAL_ILK, telefon && !vurguGizli)
  return (
    <>
    <div role="table" aria-label={`Hesap kuralları · ${ad}`} className="dui-ayar-kural-tablo">
      <div role="row" className="dui-ayar-kural dui-ayar-kural--bas">
        <span role="columnheader">Kural</span>
        <span role="columnheader" className="dui-ayar-kural__sag">
          Değer
        </span>
        <span role="columnheader" className="dui-ayar-kural__sag">
          Varsayılan
        </span>
        <span role="columnheader">Kullanıldığı yer</span>
        <span role="columnheader">Son değişiklik</span>
        <span role="columnheader">
          <span className="dui-sr">Eylem</span>
        </span>
      </div>
      {ilkN.gorunen.map((k) => (
        <KuralSatiri key={k.anahtar} kural={k} vurgulu={vurgu === k.anahtar || !!k.firmaIstisnasi?.some((i) => i.anahtar === vurgu)} onYazildi={onYazildi} />
      ))}
    </div>
    {ilkN.fazla && (
      <TumunuGoster toplam={kurallar.length} ilk={KURAL_ILK} tum={ilkN.tum} onClick={ilkN.degistir} birim="kuralı" testId={`kural-tumu-${ad}`} />
    )}
    </>
  )
}

function KuralDegistiSeridi({ zaman }: { zaman: Date }) {
  const saat = zaman.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' })
  return (
    <div data-testid="kural-degisti-seridi" role="status">
      <NoticeCard kind="bilgi" title="Kural değişti · ekranlar yeni kuralla hesaplanır">
        Değişiklik {saat}. Analiz ekranları bir sonraki açılışta yeni kuralı kullanır; eski kurala göre hesaplanmış sayılar saklanmaz.
      </NoticeCard>
    </div>
  )
}

function Icerik({ y, konu, suzgecli, onYazildi }: { y: KurallarYaniti; konu: string; suzgecli: boolean; onYazildi: () => void }) {
  const [sp, setSp] = useSearchParams()
  const telefon = useMedia(MQ_PHONE)
  const vurgu = sp.get('vurgu')
  const vurguVar = !!vurgu && y.kurallar.some((k) => k.anahtar === vurgu || !!k.firmaIstisnasi?.some((i) => i.anahtar === vurgu))

  useEffect(() => {
    if (!vurguVar || !vurgu) return
    document.getElementById(`kural-${vurgu}`)?.scrollIntoView?.({ block: 'center' })
    const t = window.setTimeout(() => {
      setSp(
        (onceki) => {
          const n = new URLSearchParams(onceki)
          n.delete('vurgu')
          return n
        },
        { replace: true },
      )
    }, VURGU_MS)
    return () => window.clearTimeout(t)
  }, [vurguVar, vurgu, setSp])

  const konular = y.konular.length > 0 ? y.konular : [...new Set(y.kurallar.map((k) => k.konu))].map((a) => ({ anahtar: a, ad: a, kuralSayisi: null }))
  const gosterilen = konu === TUMU ? konular : konular.filter((k) => k.anahtar === konu)
  const baslangic = fmtTs(y.denetimBaslangic, 'utc', 'tarih')

  return (
    <div className="dui-ayar-kurallar">
      {suzgecli && telefon && (
        // Tur 88-A: telefonda konu süzgeci Filtre penceresinde (şeritte sayfa adı + Filtre aynı satır; ayrı seçici satırı yok)
        <Segmented
          label="Konu"
          value={konu}
          options={[{ anahtar: TUMU, ad: 'Tümü', kuralSayisi: y.toplam }, ...konular].map((k) => ({ value: k.anahtar, label: k.kuralSayisi !== null ? `${k.ad} · ${k.kuralSayisi}` : k.ad }))}
          onChange={(v) => {
            const n = new URLSearchParams(sp)
            n.delete('vurgu')
            if (v === TUMU) n.delete('konu')
            else n.set('konu', v)
            setSp(n)
          }}
        />
      )}
      {suzgecli && !telefon && (
        <nav className="dui-ayar-kural-konular" aria-label="Konu">
          {[{ anahtar: TUMU, ad: 'Tümü', kuralSayisi: y.toplam }, ...konular].map((k) => {
            const n = new URLSearchParams(sp)
            n.delete('vurgu')
            if (k.anahtar === TUMU) n.delete('konu')
            else n.set('konu', k.anahtar)
            const qs = n.toString()
            return (
              <Link
                key={k.anahtar}
                to={qs ? `?${qs}` : '?'}
                className={k.anahtar === konu ? 'dui-ayar-kural-konu dui-ayar-kural-konu--aktif' : 'dui-ayar-kural-konu'}
                aria-current={k.anahtar === konu ? 'page' : undefined}
                data-testid={`kural-konu-${k.anahtar}`}
              >
                {k.ad}
                {k.kuralSayisi !== null && <span className="dui-num"> {k.kuralSayisi}</span>}
              </Link>
            )
          })}
        </nav>
      )}
      {gosterilen.length === 0 && <EmptyState kind="veri-yok" title="Bu konuda kural yok" />}
      {gosterilen.map((k) => {
        const liste = y.kurallar.filter((x) => x.konu === k.anahtar)
        const tablo = <KuralTablosu ad={k.ad} kurallar={liste} vurgu={vurguVar ? vurgu : null} onYazildi={onYazildi} />
        return konu === TUMU ? (
          <section key={k.anahtar} className="dui-ayar-kural-bolum" aria-labelledby={`kural-konu-bas-${k.anahtar}`}>
            <h3 id={`kural-konu-bas-${k.anahtar}`} className="dui-ayar-kural-bolum__bas">
              {k.ad} <span className="dui-num dui-ayar-kural__alt">{liste.length}</span>
            </h3>
            {tablo}
          </section>
        ) : (
          <div key={k.anahtar}>{tablo}</div>
        )
      })}
      <TekSatirMetin className="dui-ayar-kural__alt" baslik="Son değişiklik" testId="kural-denetim-baslangic">
        {baslangic ? `Son değişiklik denetim kaydından; kayıt ${baslangic} tarihinde başlar, öncesi bilinmez.` : 'Denetim kaydı boş; son değişiklik bilinmez.'}
      </TekSatirMetin>
    </div>
  )
}

/**
 * Kural listesi. `konu` = 'tumu' ya da sunucu konu anahtarı. Şerit durumu dışarıdan verilebilir (Nakliye sayfası kendi
 * kural düzenleyicisinin kaydını da aynı şeride bağlar); verilmezse bileşen kendi tutar.
 */
export function KuralListesi({ konu, suzgecli = false, degisti, onDegisti }: { konu: string; suzgecli?: boolean; degisti?: Date | null; onDegisti?: (d: Date) => void }) {
  const q = useKurallar()
  const [ic, setIc] = useState<Date | null>(null)
  const zaman = degisti !== undefined ? degisti : ic
  const yazildi = () => {
    const d = new Date()
    setIc(d)
    onDegisti?.(d)
  }
  return (
    <div className="dui-stack" data-testid={`kural-listesi-${konu}`}>
      {zaman && <KuralDegistiSeridi zaman={zaman} />}
      <QueryBlock query={q} what="Hesap kuralları">
        {(data) => {
          const y = kurallarCoz(data)
          return y ? <Icerik y={y} konu={konu} suzgecli={suzgecli} onYazildi={yazildi} /> : <NoticeCard kind="hata" title="Sunucu hesap kurallarını tanınmayan biçimde gönderdi" />
        }}
      </QueryBlock>
    </div>
  )
}

/** Rota bileşeni: `/ayarlar/kurallar/tumu[?konu=]` ya da `/ayarlar/kurallar/:konu` (konu sayfaları kayıt yamasıyla gelir). */
export function KurallarBolumu() {
  const { bolum } = useParams()
  const [sp] = useSearchParams()
  const tumu = !bolum || bolum === TUMU
  const konu = useMemo(() => (tumu ? (sp.get('konu') ?? TUMU) : bolum), [tumu, sp, bolum])
  return <KuralListesi konu={konu} suzgecli={tumu} />
}
