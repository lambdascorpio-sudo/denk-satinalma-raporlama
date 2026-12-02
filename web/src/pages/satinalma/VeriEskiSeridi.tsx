import { useState } from 'react'
import { Link } from 'react-router'
import { useApiGet } from '../../api/query'
import { useCurrentUser } from '../../auth/MeContext'
import { useFilters } from '../../shell/filters'
import { Bilgi, Button, MQ_PHONE, NoticeCard, fmtDate, fmtInt, useMedia } from '../../ui'
import { TelefonAraci, TelefonKapsam, useTelefonListede } from '../../ui/PageFrame'

/**
 * Tur 74 (karar 2026-10-22): gecikme ve termin hesapları VERİ TARİHİNE göre kalır (gelmiş ama raporda görünmeyen mal
 * gecikmiş sayılmaz). Veri tarihi bugünden Ayarlar `veri_eski_gun` günden eskiyse bu şerit söyler: arada geciken kalemler
 * sayılara girmez, yeni rapor yüklenmeli. Özet ve Açık siparişler üstünde; veri tazeyse ya da eşik 0 ise çizilmez.
 *
 * Tur 80 (pano yanıtı madde 5): firma seçili değilken genel tarih en yeni firmadan gelir, eski firmayı gizler. En eski firma genel
 * tarihten eşikten fazla gerideyse şerit onu da söyler; eşik aynı Ayarlar `veri_eski_gun`. Firma seçiliyken yanıt zaten o firmadır.
 */
type TazelikYaniti = {
  veri_tarihi?: string | null
  bugun?: string | null
  gun?: number | null
  esik_gun?: number | null
  eski?: boolean
  en_eski_firma?: { firma?: string | null; gun?: number | null } | null
}

function gerideKalanFirma(d?: TazelikYaniti): { ad: string; gun: number } | null {
  const f = d?.en_eski_firma
  const esik = d?.esik_gun
  if (!f?.firma || f.gun == null || d?.gun == null || esik == null || esik <= 0) return null
  return f.gun > esik && f.gun - d.gun > esik ? { ad: f.firma, gun: f.gun } : null
}

/**
 * karar 2026-11-12 ("bir kere uyardın, kapatayım"): şerit kapatılabilir; kapatma tarayıcıda durumun İMZASIYLA hatırlanır.
 * İmza = firma süzgeci + genel veri tarihi + en geride firma + o firmanın veri tarihi (bugün − gün; gün geçtikçe değişmez).
 * Yeni rapor tarihi ya da en geride firmayı değiştirirse imza değişir, şerit geri gelir. Depolama yoksa yalnız bu oturumda gizli.
 */
const KAPALI_ONEK = 'denk.veriEski.kapali:'
const oturumdaKapali = new Set<string>()

function gunOnce(iso: string, gun: number): string | null {
  const t = Date.parse(`${iso.slice(0, 10)}T00:00:00Z`)
  return Number.isNaN(t) ? null : new Date(t - gun * 86_400_000).toISOString().slice(0, 10)
}

function bugunIso(): string {
  const n = new Date()
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, '0')}-${String(n.getDate()).padStart(2, '0')}`
}

function kapaliMi(imza: string): boolean {
  if (oturumdaKapali.has(imza)) return true
  try {
    return window.localStorage.getItem(KAPALI_ONEK + imza) === '1'
  } catch {
    return false
  }
}

function kapat(imza: string): void {
  oturumdaKapali.add(imza)
  try {
    window.localStorage.setItem(KAPALI_ONEK + imza, '1')
  } catch {
    /* depolama yok ya da dolu: yalnız bu oturumda gizli kalır */
  }
}

export function VeriEskiSeridi() {
  const { firma } = useFilters()
  const me = useCurrentUser()
  const telefon = useMedia(MQ_PHONE)
  const listede = useTelefonListede()
  const [, yenile] = useState(0)
  const q = useApiGet('/api/analytics/veri-tazeligi', { query: { company_id: firma ?? undefined } })
  const d = q.data as TazelikYaniti | undefined
  const genelTarih = d?.eski && d.veri_tarihi && d.gun != null ? { tarih: d.veri_tarihi, gun: d.gun } : null
  const eskiFirma = firma == null ? gerideKalanFirma(d) : null
  if (!genelTarih && !eskiFirma) return null
  const firmaTarihi = eskiFirma ? gunOnce(d?.bugun || bugunIso(), eskiFirma.gun) : null
  // imza: kapsam · genel tarih ve eskiliği · eşik · en geride firma — biri değişince uyarı geri gelir
  const imza = [firma == null ? 'tum' : `firma-${firma}`, d?.veri_tarihi ?? '', genelTarih ? 'eski' : 'taze',
    d?.esik_gun ?? '', eskiFirma?.ad ?? '', firmaTarihi ?? ''].join('|')
  if (kapaliMi(imza)) return null
  const onKapat = () => {
    kapat(imza)
    yenile((n) => n + 1)
  }
  const yonetici = me.role === 'admin' || me.profil?.yonetici === true
  const firmaMetni = eskiFirma ? `En geride firma: ${eskiFirma.ad} (${fmtInt(eskiFirma.gun)} gün eski)` : ''
  // Tur 86: telefon liste ekranında uzun bildirim ⋯ içinde; eskilik etiket satırında görünür kalır
  const kisa = genelTarih ? `Veri ${fmtInt(genelTarih.gun)} gün eski` : 'Firma verisi eski'
  const kart = (
    <NoticeCard
      kind="kismi"
      title={genelTarih ? `Veri ${fmtDate(genelTarih.tarih)} tarihine kadar · ${fmtInt(genelTarih.gun)} gün eski` : firmaMetni}
      action={yonetici ? <Link className="dui-link" to="/iceri-aktar">Yeni rapor yükle</Link> : undefined}
      onKapat={onKapat}
    >
      {genelTarih && firmaMetni ? `${firmaMetni}. ` : null}
      {genelTarih
        ? 'Gecikme ve termin hesapları bu tarihe göre; o günden bu yana geciken kalemler burada görünmez.'
        : 'Bu firmanın o günden sonraki siparişleri ve gecikmeleri sayılarda yok.'}{' '}
      {yonetici ? 'Güncel rapor yükleyin.' : 'Güncel rapor için yöneticiye haber verin.'}
    </NoticeCard>
  )
  // Tur 86: Özet'te liste şeridi yok; telefonda kısa etiket görünür kalır, ayrıntı aynı "Bu sayfa hakkında" toplayıcısında.
  // Tur 89: telefonda toplanan (i) etiket satırında görünmez, kartın × düğmesine ulaşılamıyordu; × etiketin yanında (aynı onKapat).
  if (telefon && !listede) {
    return (
      <span className="dui-tel-veri-eski" data-testid="veri-eski-kisa">
        {kisa}
        <Bilgi label="Verinin eskiliği: ayrıntı" title="Veri eski" testId="veri-eski">
          {kart}
        </Bilgi>
        <Button variant="ghost" icon="x" label="Uyarıyı kapat" title="Kapat" className="dui-bilgi__btn" data-testid="veri-eski-kapat" onClick={onKapat} />
      </span>
    )
  }
  return (
    <>
    <TelefonKapsam uyari>{kisa}</TelefonKapsam>
    <TelefonAraci data-testid="veri-eski">{kart}</TelefonAraci>
    </>
  )
}
