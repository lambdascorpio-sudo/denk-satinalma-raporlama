/**
 * Mesaj 40 (Tur 52 P0) — boş · hata durumları (kural G).
 * - TEK `EmptyState`, üç tür: veri yok · yetki yok · süzgeçle boş. Tür sunucunun sayılarından belirlenir
 *   (`bosTuru`: toplam ve süzgeçli sayı) — istemci tahmin etmez. Her tür bir düzeltme eylemi taşıyabilir.
 * - `ErrorState`: ne oldu + kod + "Tekrar dene" (Yenile düğmesi yok; veri odakta kendiliğinden yeniden çekilir).
 * Yükleniyor için `Skeleton layout` (StatusBadge) — son düzenin ölçüsünde.
 * Bileşenler alan bilmez: metinler çağırandan, varsayılanlar alan-bağımsız.
 */
import type { ReactNode } from 'react'
import { Icon, type IconName } from './Icon'
import type { TabloOzeti } from './TabloFiltre'

export type EmptyKind = 'veri-yok' | 'yetki-yok' | 'suzgecle-bos'

const BOS: Record<EmptyKind, { baslik: string; ikon: IconName }> = {
  'veri-yok': { baslik: 'Veri yok', ikon: 'circle-dashed' },
  'yetki-yok': { baslik: 'Bu alanı görme yetkiniz yok', ikon: 'lock' },
  'suzgecle-bos': { baslik: 'Süzgeçle eşleşen kayıt yok', ikon: 'filter' },
}

/**
 * Saf: boş durumun türü sunucunun sayılarından. `yetki === false` → yetki yok; toplam 0 → veri yok; süzgeçli 0 →
 * süzgeçle boş; sayı bilinmiyorsa (null) ya da kayıt varsa → null (boş değil / karar verilmez).
 */
export function bosTuru(p: { toplam: number | null | undefined; suzgecli?: number | null; yetki?: boolean }): EmptyKind | null {
  if (p.yetki === false) return 'yetki-yok'
  if (p.toplam === null || p.toplam === undefined) return null
  if (p.toplam === 0) return 'veri-yok'
  if (p.suzgecli === 0) return 'suzgecle-bos'
  return null
}

/**
 * Saf (Tur 52a-D): boş tablonun türü tablo özetinden (sunucunun `tablo_ozet`: toplam satır · süzgeçli satır). Sayılar
 * karar veremiyorsa (özet yok ya da toplam bilinmiyor) yedek: süzgeç/arama/sekme etkinse "süzgeçle boş", değilse "veri yok".
 */
export function bosTuruOzetten(oz: Pick<TabloOzeti, 'toplamSatir' | 'satir'> | null | undefined, suzgecli: boolean): 'veri-yok' | 'suzgecle-bos' {
  const t = bosTuru({ toplam: oz?.toplamSatir, suzgecli: oz?.satir })
  return t === 'veri-yok' || t === 'suzgecle-bos' ? t : suzgecli ? 'suzgecle-bos' : 'veri-yok'
}

export interface EmptyAction {
  label: string
  onClick: () => void
}

export function EmptyState({
  kind,
  title,
  children,
  action,
  testId = 'bos-durum',
}: {
  kind: EmptyKind
  /** başlık; verilmezse türün varsayılanı */
  title?: ReactNode
  /** neden / ne yapılabilir (tek cümle) */
  children?: ReactNode
  /** düzeltme eylemi (ör. "Süzgeçleri temizle") */
  action?: EmptyAction | ReactNode
  testId?: string
}) {
  const d = BOS[kind]
  const eylem =
    action && typeof action === 'object' && 'onClick' in (action as EmptyAction) ? (
      <button type="button" className="dui-btn dui-btn--default" onClick={(action as EmptyAction).onClick}>
        {(action as EmptyAction).label}
      </button>
    ) : (
      (action as ReactNode)
    )
  return (
    <section className={`dui-empty-state dui-empty-state--${kind}`} role="status" aria-live="polite" data-kind={kind} data-testid={testId}>
      <span className="dui-empty-state__ikon" aria-hidden="true">
        <Icon name={d.ikon} size={18} />
      </span>
      <h2 className="dui-empty-state__baslik">{title ?? d.baslik}</h2>
      {children && <p className="dui-empty-state__neden">{children}</p>}
      {eylem && <span className="dui-empty-state__eylem">{eylem}</span>}
    </section>
  )
}

export function ErrorState({
  message,
  code,
  onRetry,
  title,
  testId,
}: {
  message: ReactNode
  /** hata kodu (ör. HTTP durum kodu) — destek için yazılır */
  code?: string | number | null
  onRetry?: () => void
  title?: ReactNode
  testId?: string
}) {
  return (
    <div role="alert" className="dui-error-state error-box" data-testid={testId}>
      {title && <strong className="dui-error-state__baslik">{title}</strong>}
      <p>{message}</p>
      {(code !== undefined && code !== null) || onRetry ? (
        <span className="dui-error-state__alt">
          {code !== undefined && code !== null && <small className="dui-error-state__kod dui-num">Kod: {code}</small>}
          {onRetry && (
            <button type="button" className="dui-btn dui-btn--default" onClick={onRetry}>
              <Icon name="refresh-cw" />
              <span>Tekrar dene</span>
            </button>
          )}
        </span>
      ) : null}
    </div>
  )
}
