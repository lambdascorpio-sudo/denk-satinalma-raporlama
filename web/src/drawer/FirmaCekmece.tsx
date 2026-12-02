import { useNavigate } from 'react-router'
import { useApiGetWithBasis } from '../api/query'
import { cekmeceListeAdresi, kapsamParametresi, useCekmeceKapsami } from './cekmeceYoneticisi'
import { errorCode, errorText } from '../components/ErrorBox'
import { Button, EmptyState, ErrorState, Metric, Skeleton, StatusBadge, fmtInt, fmtPct, isNum } from '../ui'
import type { DrawerRef } from './drawerState'
import { FirmaProfilBolumu } from './FirmaProfil'
import { FIRMA_VURGU, IcgoruBolumu, OzetVurgulari, VurguBasligi, fmtTry, useOzetVurgulari, type IcgoruAction } from './Icgoru'

type OnOpen = (r: DrawerRef) => void

/** Firma satırı: /api/analytics/companies (tüm dönem; firma yetkisi sunucuda — görünmeyen firma listede yok). */
export interface FirmaOzet {
  id: number
  name: string | null
  code: string | null
  orders: number | null
  spend: number | null
  /** grup içi harcama payı (%): yalnız harcaması bilinen firmaların toplamına göre */
  share: number | null
}

const posInt = (v: unknown): number | null => (typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v.trim() !== '' ? v : null)

export function parseFirmalar(raw: unknown): FirmaOzet[] {
  const list = Array.isArray(raw) ? raw : []
  const rows = list
    .map((x) => (x && typeof x === 'object' ? (x as Record<string, unknown>) : null))
    .filter((x): x is Record<string, unknown> => x !== null)
  const total = rows.reduce((a, r) => (isNum(r.total_spend) ? a + r.total_spend : a), 0)
  return rows
    .map((r) => {
      const id = posInt(r.id)
      if (id === null) return null
      const spend = isNum(r.total_spend) ? r.total_spend : null
      return {
        id,
        name: str(r.name),
        code: str(r.code),
        orders: isNum(r.order_count) ? r.order_count : null,
        spend,
        share: spend !== null && total > 0 ? (spend / total) * 100 : null,
      }
    })
    .filter((x): x is FirmaOzet => x !== null)
}

/** Aynı sorgu anahtarı başlıkla paylaşılır (useApiGetWithBasis → ['api+basis', yol, kapsam|null]); Tur 22-D: sayılar
 * çekmecenin kapsamından (yıl + firma). */
export function useFirma(id: number) {
  const q = useApiGetWithBasis('/api/analytics/companies', kapsamParametresi(useCekmeceKapsami()))
  const list = q.data ? parseFirmalar(q.data.data) : null
  return { q, firma: list?.find((f) => f.id === id) ?? null, loaded: list !== null }
}

/** Firmanın verisi var mı: siparişi yoksa "veri yok" (sıfır harcama DEĞİL). */
function veriVar(f: FirmaOzet): boolean {
  return (f.orders ?? 0) > 0
}

export function firmaLabel(f: FirmaOzet | null): string | null {
  return f ? (f.name ?? f.code) : null
}

/** Başlık altı: harcama · pay · sipariş ya da "bu dönemde veri yok". */
export function FirmaSub({ id }: { id: number }) {
  const { firma } = useFirma(id)
  if (!firma) return null
  // Tur 45-B: firma kodu adın yanında (başlık adı gösterir; kod ayrıca — ad yoksa başlık zaten koddur)
  const kod = firma.code && firma.name && firma.code !== firma.name ? (
    <span className="dui-num" data-testid="firma-kod">
      Kod {firma.code}
    </span>
  ) : null
  if (!veriVar(firma))
    return (
      <span className="dui-stack">
        {kod}
        <span>
          <StatusBadge kind="veri-yok">bu dönemde veri yok</StatusBadge>
        </span>
        <span>Son içe aktarmada bu firmanın sipariş satırı yok</span>
      </span>
    )
  const parts = [
    firma.spend !== null ? `${fmtTry(firma.spend)} TL` : null,
    firma.share !== null ? `grup payı ${fmtPct(firma.share)}` : null,
    firma.orders !== null ? `${fmtInt(firma.orders)} sipariş` : null,
  ].filter(Boolean)
  return (
    <span className="dui-stack">
      {kod}
      <span className="dui-num">{parts.join(' · ')}</span>
      <VurguBasligi tur="firma" id={id} tanimlar={FIRMA_VURGU} />
    </span>
  )
}

export function FirmaBody({ id, tab, onOpen }: { id: number; tab: string; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const onAction = (a: IcgoruAction) => {
    if (a.ekran === 'teklifler') navigate({ pathname: '/teklifler' })
    else onOpen({ kind: a.ekran, id: a.id })
  }
  if (tab === 'ozet') return <FirmaOzetBolumu id={id} onOpen={onOpen} />
  return <IcgoruBolumu tur="firma" id={id} onAction={onAction} />
}

function FirmaOzetBolumu({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const ck = useCekmeceKapsami()
  const { q, firma, loaded } = useFirma(id)
  // kritik durum tonları içgörü yanıtından (aynı sorgu); burada yeniden hesaplanmaz (Tur 6 K6)
  const vz = useOzetVurgulari('firma', id, FIRMA_VURGU)
  if (q.isPending) return <Skeleton layout="kart" label="Firma yükleniyor" />
  if (q.isError)
    return (
      <ErrorState title="Firma alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    )
  if (loaded && !firma)
    return (
      <EmptyState kind="veri-yok" title="Firma bulunamadı ya da görme yetkiniz yok">
        Bu firmanın verisi hesabınıza açık değil ya da kayıt artık yok.
      </EmptyState>
    )
  if (!firma) return null
  if (!veriVar(firma))
    return (
      <EmptyState kind="veri-yok" title="Firma verisi hiç gelmedi">
        Bu firma içe aktarılan dökümlerde sipariş satırı taşımıyor. Bu “sıfır harcama” değildir; %0 yazılmaz.
      </EmptyState>
    )
  return (
    <>
      <div className="dui-grid-3">
        <Metric label="Harcama" value={firma.spend === null ? null : fmtTry(firma.spend)} sub="tüm dönem · TL kur çevrimli" />
        <Metric label="Grup payı" value={fmtPct(firma.share)} sub="harcaması bilinen firmaların toplamına göre" />
        <Metric label="Sipariş" value={fmtInt(firma.orders)} />
      </div>
      <OzetVurgulari {...vz} />
      <FirmaProfilBolumu id={id} onOpen={onOpen} />
      <span>
        <Button icon="layers" onClick={() => navigate({ pathname: '/siparisler', search: cekmeceListeAdresi(ck, { firma: firma.id }) })}>
          {firma.orders !== null ? `${fmtInt(firma.orders)} siparişi aç` : 'Siparişlerini aç'}
        </Button>
      </span>
    </>
  )
}
