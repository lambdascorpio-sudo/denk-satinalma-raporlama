import { useSearchParams } from 'react-router'
import { ApiError } from '../../api/client'
import { useCurrentUser } from '../../auth/MeContext'
import { TESIS_ALANI, useFilters } from '../../shell/filters'
import { EmptyState, fmtInt } from '../../ui'

/** Sunucunun firma kapısı metni (app/auth.py FIRMA_YETKISIZ) — 403 + bu metin = firma yetkisi yok. */
export const FIRMA_YETKISIZ_METNI = 'Bu firmanın verisini görme yetkiniz yok'
/** Sunucunun tesis kapısı metni (app/auth.py TESIS_YETKISIZ). */
export const TESIS_YETKISIZ_METNI = 'Bu tesisin verisini görme yetkiniz yok'

export const tesisReddiMi = (err: unknown) => err instanceof ApiError && err.status === 403 && err.message === TESIS_YETKISIZ_METNI

/** Hata bir firma ya da tesis yetkisi reddi mi? (403; metin eşleşmesi ya da istekte firma süzgeci varken 403) */
export function firmaYetkisizMi(err: unknown, firmaVar: boolean): boolean {
  if (!(err instanceof ApiError) || err.status !== 403) return false
  return err.message === FIRMA_YETKISIZ_METNI || tesisReddiMi(err) || firmaVar
}

/**
 * Paylaşılan bağlantı yetkisiz bir firmayı gösteriyorsa dürüst durum: veri yok, sıfır yok, tahmin yok.
 * Tek eylem: süzgeci kaldırıp kendi yetkinizdeki firmalarla açmak. Tur 77: red tesis kapısındansa (`hata`) firma denmez.
 */
export function FirmaYetkisiz({ hata }: { hata?: unknown }) {
  const { firma, setFirma, setTesis } = useFilters()
  const [sp] = useSearchParams()
  if (tesisReddiMi(hata)) {
    // Tek eylem yalnız adreste tesis süzgeci varken: süzgeçsiz red (ör. kayıt bağlantısı) kaldırılacak bir şey bırakmaz
    const suzgecte = sp.getAll('f').some((f) => f.startsWith(`${TESIS_ALANI}:`))
    return (
      <EmptyState
        kind="yetki-yok"
        title="Bu tesis için yetkiniz yok"
        testId="tesis-yetkisiz"
        action={suzgecte ? { label: 'Tesis süzgecini kaldır', onClick: () => setTesis(null) } : undefined}
      >
        Süzgeç ya da size gelen bağlantı yetkiniz dışındaki bir tesisi gösteriyor. Bağlantı veri taşımaz; veriyi kendi yetkinizle görürsünüz. Yetki
        gerekiyorsa yöneticinize başvurun.
      </EmptyState>
    )
  }
  return (
    // Mesaj 40: yetki reddi hata değil boş durumdur — EmptyState "yetki yok" + tek düzeltme eylemi
    <EmptyState
      kind="yetki-yok"
      title="Bu firmayı görme yetkiniz yok"
      testId="firma-yetkisiz"
      action={firma !== null ? { label: 'Yetkili olduğum firmalarla aç', onClick: () => setFirma(null) } : undefined}
    >
      Size gelen bağlantı {firma !== null ? `#${firma} numaralı firmayı` : 'bir firmayı'} süzüyor. Bağlantı veri taşımaz; veriyi kendi
      yetkinizle görürsünüz. Yetki gerekiyorsa yöneticinize başvurun.
    </EmptyState>
  )
}

/** Kural varken HİÇ görünmeyebilen kayıt türleri (sunucu: auth.KAPSAM_DISI_TURLER; hangisinin kapalı olduğu /me
 * `veri_yetkisi_kapsam_disi` — Tur 49-Y2: alanı teklif/talepte olmayan kural, ör. sipariş tipi, onları kapatmaz). */
export type KapsamDisiTur = 'teklif' | 'talep' | 'cari'
const TUR_ADI: Record<KapsamDisiTur, string> = { teklif: 'teklif', talep: 'talep', cari: 'cari' }

/**
 * Sütun bazlı veri yetkisi (Tur 5 F; Tur 49-Y2): kuralı bu kayıt türünü BÜTÜNÜYLE kapatıyorsa (sunucu /me
 * `veri_yetkisi_kapsam_disi`) tür ona gösterilmez. Dönen: kural alanlarının adları (ör. ["Evrak tipi"]) ya da null.
 */
export function useKapsamDisi(tur: KapsamDisiTur): string[] | null {
  const me = useCurrentUser()
  if (!me.kapsamDisi?.includes(tur)) return null
  return (me.veriYetkisi ?? []).map((k) => k.label)
}

/** Sessiz boşluk yerine dürüst durum: "veri yetkiniz bu kayıtları kapsamıyor" — boş liste "kayıt yok" gibi görünmez. */
export function VeriYetkisiKapsamDisi({ tur, alanlar }: { tur: KapsamDisiTur; alanlar: string[] }) {
  // Tur 77 (sunucu auth.kapsam_disi): tesis kısıtında cari her zaman kapalı; kural alanı yoksa kapanmanın tek nedeni tesistir
  const tesisKisitli = useCurrentUser().kapsam?.tumTesisler === false
  if (tesisKisitli && (tur === 'cari' || alanlar.length === 0)) {
    return (
      <EmptyState kind="veri-yok" title={`Tesis yetkiniz ${TUR_ADI[tur]} kayıtlarını kapsamıyor`}>
        {tur === 'cari'
          ? 'Cari kayıtlar tesise bağlı değil; yetkiniz tesisle sınırlı olduğu için size gösterilmez.'
          : `Bu ${TUR_ADI[tur]} kayıtlarında tesis bilgisi yok; yetkiniz tesisle sınırlı olduğu için size gösterilmez.`}{' '}
        Bu “kayıt yok” demek değildir. Yetki gerekiyorsa yöneticinize başvurun.
      </EmptyState>
    )
  }
  const kural = alanlar.length ? alanlar.join(', ').toLocaleLowerCase('tr-TR') : 'sütun kuralı'
  const neden = tesisKisitli ? `tesis kısıtı ya da sütun kuralı: ${kural}` : `sütun kuralı: ${kural}`
  return (
    <EmptyState kind="veri-yok" title={`Veri yetkiniz ${TUR_ADI[tur]} kayıtlarını kapsamıyor (${neden})`}>
      {tur === 'cari'
        ? `Veri yetkiniz sipariş alanlarıyla sınırlı; ${TUR_ADI[tur]} kayıtlarında bu alan yok, bu yüzden size gösterilmez.`
        : `Veri yetkinizin kuralı ${TUR_ADI[tur]} kayıtlarının hiçbirini kapsamıyor, bu yüzden size gösterilmez.`}{' '}
      Bu “kayıt yok” demek değildir. Yetki gerekiyorsa yöneticinize başvurun.
    </EmptyState>
  )
}

/**
 * "N firmada veri yok" metni (Ş1 sınıfı, TEK kaynak — süzgeç çubuğu, Özet, cepteki özet, toplantı modu): sütun kuralı
 * altında görünmeyen sipariş "veri yok" diye iddia edilmez → "veri yetkinizde N firmanın siparişi yok (sütun kuralı)".
 * Kural yoksa metin AYNEN (icgoru `_siparis_yok` ile aynı ilke).
 */
export function useFirmaVeriYokMetni(): { kural: boolean; kisitli: boolean; neden: string; metin: (n: number | null) => string } {
  const me = useCurrentUser()
  const kural = (me.veriYetkisi ?? []).length > 0
  // Tur 77: tesis kısıtında da "veri yok" iddia edilmez; `kural` bayrağı sütun kuralına özgü kalır
  const tesis = me.kapsam?.tumTesisler === false
  const neden = kural && tesis ? 'sütun kuralı ve tesis kapsamı' : tesis ? 'tesis kapsamı' : 'sütun kuralı'
  return {
    kural,
    kisitli: kural || tesis, // "yok" iddiası bu ikisinde de kurulmaz; metinde gerekçe `neden`
    neden,
    metin: (n) => (kural || tesis ? `veri yetkinizde ${fmtInt(n)} firmanın siparişi yok (${neden})` : `${fmtInt(n)} firmada veri yok`),
  }
}

/** API yanıtındaki `kapsam_disi` ({tur, neden}) → kayıt türü; yoksa ya da tanınmıyorsa null (Tur 5 entegre). */
export function kapsamDisiTuru(v: unknown): KapsamDisiTur | null {
  const tur = v && typeof v === 'object' ? (v as { tur?: unknown }).tur : null
  return tur === 'teklif' || tur === 'talep' || tur === 'cari' ? tur : null
}

/**
 * API bir bölüm için `null + kapsam_disi` döndürdüğünde çizilen TEK kart: "yok / gerekli / yükleyin" yerine veri yetkisi
 * bildirimi. Kural alan adları /me'den; tür API'den (sunucu tek kaynak).
 */
export function ApiKapsamDisi({ tur }: { tur: KapsamDisiTur }) {
  const me = useCurrentUser()
  return <VeriYetkisiKapsamDisi tur={tur} alanlar={(me.veriYetkisi ?? []).map((k) => k.label)} />
}
