import { useCallback, useContext, useEffect, useLayoutEffect, useState, useSyncExternalStore, type ReactNode } from 'react'
import { ACTIONS, Button, CatiAraciContext, HAZIRLANIYOR, Icon, Kbd, NoticeCard, useIndiriliyor, type ActionSpec } from '../ui'
import { useExcelAcik } from '../auth/yetki'
import { DISA_AKTAR_SECIM_SINIRI, EKRAN_SATIR_SINIRI, disaAktarCalistir, ekranSatirAsimi, indir, indirmeBildirimi, indirmeBildiriminiKapat, indirmeBildirimineAboneOl, type DisaAktar } from './indirme'

/** İndirme bildirimi (tek kopya, App kökünde): hata ya da "N kayıt atlandı" bilgisi; kendiliğinden kapanır. */
export function IndirmeBildirimi() {
  const b = useSyncExternalStore(indirmeBildirimineAboneOl, indirmeBildirimi, indirmeBildirimi)
  useEffect(() => {
    if (!b) return
    const t = window.setTimeout(indirmeBildiriminiKapat, b.tur === 'hata' ? 12_000 : 8_000)
    return () => window.clearTimeout(t)
  }, [b])
  if (!b) return null
  return (
    <div className="dui-toast" data-testid="indirme-bildirimi" key={b.id}>
      <NoticeCard kind={b.tur} title={b.baslik} action={<Button icon="x" label="Bildirimi kapat" onClick={indirmeBildiriminiKapat} />}>
        {b.metin}
      </NoticeCard>
    </div>
  )
}

/** Sayfa başlığındaki dışa aktarma düğmesi (etiket + `e` ipucu useDisaAktar'dan). */
// Tur 48-D: `disabled` — tablo çatısı satır yokken / hepsi filtrelenince Excel'i pasifler (cloneElement ile verir)
export function DisaAktarDugmesi({ da, testId, kisayolIpucu = true, disabled, ipucu, catiBildir }: { da: DisaAktar; testId?: string; kisayolIpucu?: boolean; disabled?: boolean; /** Tur 48-H: düğme ipucu (örn. tek dosyada birden çok tablo) */ ipucu?: string; /** Tur 48-H: çatıya takılınca +1, sökülünce −1 (useCatiExcel) */ catiBildir?: (n: 1 | -1) => void }) {
  // Mesaj 40 (Tur 52 P0, KAPI): profilde "Excel'e aktarma" kapalıysa düğme GİZLENMEZ — kesik çizgi + kilit + neden
  // (sunucu yine 403; tıklama hiçbir şey yapmaz). Eskiden (Tur 32-B) düğme hiç çizilmiyordu.
  const excelAcik = useExcelAcik()
  // Tur 48-E: tablo çatısında çatının diğer düğmeleriyle aynı stil (ghost); sayfa başlığında default
  const catida = useContext(CatiAraciContext)
  const iniyor = useIndiriliyor(da.hedef)
  // Tur 48-H: boyamadan önce bildir → başlıktaki yedek düğme bir kare bile çift görünmez
  useLayoutEffect(() => {
    if (!catida || !catiBildir) return
    catiBildir(1)
    return () => catiBildir(-1)
  }, [catida, catiBildir])
  if (!excelAcik) return <KilitliExcel catida={catida} testId={testId} etiket={da.etiket} />
  return (
    <button type="button" className={catida ? 'dui-btn dui-btn--ghost' : 'dui-btn dui-btn--default'} onClick={iniyor ? undefined : da.calistir} disabled={disabled} aria-busy={iniyor ? 'true' : undefined} aria-disabled={iniyor ? 'true' : undefined} title={iniyor ? `Excel ${HAZIRLANIYOR}` : ipucu} data-testid={testId} data-url={da.hedef ?? undefined} aria-label={iniyor ? `${da.etiket} · ${HAZIRLANIYOR}` : da.etiket}>
      {iniyor ? <Icon name="loader-circle" className="dui-spin" /> : <Icon name="download" />}
      <span className="dui-hide-narrow">{iniyor ? HAZIRLANIYOR : da.etiket}</span>
      {kisayolIpucu && <Kbd>e</Kbd>}
    </button>
  )
}

/**
 * Tur 48-H (KAPI karar 4 + yedek kuralı): Excel tablonun çatısında; ana tablo çizilmediyse (kilitli, boş kart, yükleniyor,
 * hata) sayfa başlığında YEDEK olarak görünür — Excel hiçbir durumda kaybolmaz. `cati` ana tablonun `excel=`'ine,
 * `baslik` sayfa başlığına konur; ikisi aynı anda görünmez (aynı testId, aynı adres).
 */
export function useCatiExcel(p: {
  da: DisaAktar
  testId: string
  /** dosya sayfanın tüm tablolarını verir → ipucu */
  tumTablolar?: boolean
  /** Mesaj 40: 'cubuk' → çatı ve başlık düğmesi YOK; Excel `eylem` ile ActionBar'a gider (varsayılan 'cati' = bugünkü) */
  konum?: 'cati' | 'cubuk'
  /** 'cubuk': ipucundaki sayı metni */
  sayi?: string | null
}): { cati: ReactNode; baslik: ReactNode; eylem: ActionSpec } {
  const [takili, setTakili] = useState(0)
  const bildir = useCallback((n: 1 | -1) => setTakili((x) => x + n), [])
  const ipucu = p.tumTablolar ? 'Tüm tablolar tek dosyada' : undefined
  const eylem = useExcelEylemi(p.da, { sayi: p.sayi ?? ipucu ?? null, testId: p.testId })
  if (p.konum === 'cubuk') return { cati: null, baslik: null, eylem }
  return {
    cati: <DisaAktarDugmesi da={p.da} testId={p.testId} ipucu={ipucu} catiBildir={bildir} />,
    baslik: takili > 0 ? null : <DisaAktarDugmesi da={p.da} testId={p.testId} ipucu={ipucu} />,
    eylem,
  }
}

/** Tek dosyalık indirme bağlantısı yerine düğme (şablon, rapor, bulgular): aynı hata yolu. */
export function IndirDugmesi({ url, children, testId, className, excel = false, disabled, etiket, grupIkonu = false }: { url: string; children: ReactNode; testId?: string; className?: string; /** Tur 86: ikon düğmede erişilebilir ad */ etiket?: string; /** Tur 86: grup satırında telefonda yalnız ikon (`dui-grup-indir`) */ grupIkonu?: boolean; /** Excel dosyası: profilde Excel indirme kapalıysa düğme yok (Tur 32-B) */ excel?: boolean; /** Mesaj 37: tablo çatısı satır yokken pasifleştirir */ disabled?: boolean }) {
  const excelAcik = useExcelAcik()
  const catida = useContext(CatiAraciContext)       // Tur 48-E: çatıda varsayılan stil ghost
  // Mesaj 40: kapalı Excel gizlenmez (kilitli + neden)
  if (excel && !excelAcik) return <KilitliExcel catida={catida} testId={testId} etiket={typeof children === 'string' ? children : ACTIONS.excel.ad} />
  return (
    <button type="button" className={`${className ?? (catida ? 'dui-btn dui-btn--ghost' : 'dui-btn dui-btn--default')}${grupIkonu ? ' dui-grup-indir' : ''}`} onClick={() => void indir(url)} data-testid={testId} data-url={url} disabled={disabled} aria-label={etiket}>
      {children}
    </button>
  )
}

/** Rolde kapalı Excel: yerinde, kesik çizgi + kilit + neden (Mesaj 40 kural B — gizlenmez). */
function KilitliExcel({ catida, testId, etiket }: { catida: boolean; testId?: string; etiket: string }) {
  const neden = ACTIONS.excel.kapaliNeden
  return (
    <button
      type="button"
      className={`dui-btn ${catida ? 'dui-btn--ghost' : 'dui-btn--default'} dui-eylem dui-eylem--kilitli`}
      aria-disabled="true"
      aria-label={`${etiket} kilitli: ${neden}`}
      title={`${ACTIONS.excel.ad} kilitli: ${neden}`}
      data-testid={testId}
      data-kilitli="true"
      onClick={(e) => e.preventDefault()}
    >
      <Icon name={ACTIONS.excel.ikon} />
      <span className="dui-hide-narrow">{ACTIONS.excel.ad}</span>
      <Icon name="lock" />
    </button>
  )
}

/**
 * Mesaj 40 (Tur 52 P0, KAPI kararı "Excel tablo çatısından eylem çubuğuna"): dışa aktarmayı eylem sözlüğü girdisine
 * çevirir — sayfa bunu `ActionBar eylemler={{ excel }}`a verir. Ad hep "Excel" (kayıttan); sayı ipucunda; seçim varsa
 * ActionBar "Tümü / Seçili" sorar (`onKapsam` verilmezse `da.calistir` — seçim varken seçimi indirir). Rolde kapalıysa
 * kilit nedeni kayıttan. Sayfa sayfa taşıma P1'in işi; bugünkü çatı düğmesi (`useCatiExcel`) aynen çalışır.
 */
/** Tur 52a denetim: adres yoksa kilidin GERÇEK nedeni — aşan seçimde "Tümü" seçeneği açık kalır (Seçili bildirim verir). */
function excelKilidi(da: DisaAktar, listeUrl: string | null | undefined): string | null {
  if (da.hedef) return null
  if (da.secimli) return listeUrl ? null : `Excel en çok ${DISA_AKTAR_SECIM_SINIRI.toLocaleString('tr-TR')} seçili kayıt alır — seçimi daraltın`
  if (listeUrl && ekranSatirAsimi(listeUrl)) return `Excel en çok ${EKRAN_SATIR_SINIRI.toLocaleString('tr-TR')} satır alır — tablo filtresini daraltın`
  return 'İndirilecek satır yok'
}

export function useExcelEylemi(
  da: DisaAktar,
  p: {
    sayi?: string | null
    secili?: number
    tumu?: number | null
    onKapsam?: (k: 'tumu' | 'secili') => void
    /** Tur 52a-D: seçim varken "Tümü" seçeneğinin indireceği süzgeçli liste adresi — verilirse `onKapsam` gerekmez
     *  (Tümü → bu liste, Seçili → `da.calistir`; sınır denetimi `disaAktarCalistir`'da) */
    listeUrl?: string | null
    testId?: string
  } = {},
): ActionSpec {
  const excelAcik = useExcelAcik()
  const listeUrl = p.listeUrl
  const onKapsam =
    p.onKapsam ??
    (listeUrl !== undefined
      ? (k: 'tumu' | 'secili') => (k === 'secili' ? da.calistir() : disaAktarCalistir({ secimSayisi: 0, secimUrl: null, listeUrl: listeUrl ?? null }))
      : undefined)
  return {
    onClick: da.calistir,
    url: da.hedef,
    kilit: excelAcik ? excelKilidi(da, listeUrl) : ACTIONS.excel.kapaliNeden,
    sayi: p.sayi ?? null,
    secili: p.secili,
    tumu: p.tumu,
    onKapsam,
    testId: p.testId,
  }
}
