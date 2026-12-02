import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent, type ReactNode } from 'react'
import { Icon } from './Icon'

/**
 * Sürükle-bırak parçaları (HTML5 DnD; bağımlılık yok). İş alanı bilgisi taşımaz: taşınan şey bir METİN yüküdür
 * (`payload`), anlamını çağıran verir. Sürükleme tek yol değildir — her parça tıklama ve klavyeyle de çalışır
 * (Tab gezer, Enter seçer/bırakır, Esc vazgeçer); fare kullanamayan kullanıcı aynı işi yapabilmelidir.
 */
export const DND_MIME = 'application/x-dui-item'

/** Sürüklenen yükü okur; tarayıcı özel türü vermezse düz metne düşer. */
function yukOku(e: DragEvent): string {
  return e.dataTransfer.getData(DND_MIME) || e.dataTransfer.getData('text/plain')
}

/**
 * Sürüklenebilir öğe. `onActivate`: tıklama ya da (öğe odaktayken) Enter/Boşluk — "seç" ya da "buraya bırak" anlamını
 * çağıran verir. İçindeki düğme/giriş kutusuna yapılan tıklama öğeyi etkinleştirmez. `selected` seçili görünümü verir.
 */
export function DragItem({
  payload,
  label,
  selected,
  muted,
  className,
  onActivate,
  children,
  testId,
}: {
  payload: string
  /** erişilebilir ad (ör. "SIP_NO sütunu") */
  label: string
  selected?: boolean
  /** soluk/taralı görünüm (ör. saklanmayacak öğe) */
  muted?: boolean
  className?: string
  onActivate?: () => void
  children: ReactNode
  testId?: string
}) {
  const [drag, setDrag] = useState(false)
  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    if (e.target !== e.currentTarget) return
    if ((e.key === 'Enter' || e.key === ' ') && onActivate) {
      e.preventDefault()
      onActivate()
    }
  }
  return (
    <div
      className={['dui-dragitem', className ?? ''].join(' ').trim()}
      draggable
      tabIndex={0}
      role="group"
      aria-label={label}
      aria-roledescription="sürüklenebilir öğe"
      data-selected={selected ? 'true' : undefined}
      data-dragging={drag ? 'true' : undefined}
      data-muted={muted ? 'true' : undefined}
      data-testid={testId}
      onDragStart={(e) => {
        e.dataTransfer.setData(DND_MIME, payload)
        e.dataTransfer.setData('text/plain', payload)
        e.dataTransfer.effectAllowed = 'move'
        setDrag(true)
      }}
      onDragEnd={() => setDrag(false)}
      onClick={(e) => {
        if ((e.target as HTMLElement).closest('button, a, input, select, textarea, [role="combobox"], [role="listbox"]')) return
        onActivate?.()
      }}
      onKeyDown={onKey}
    >
      <span className="dui-dragitem__grip" aria-hidden="true">
        <Icon name="grip-vertical" size={14} />
      </span>
      <span className="dui-dragitem__body">{children}</span>
    </div>
  )
}

/**
 * Bırakma alanı: üstüne sürüklenen yükü `onDrop`a verir; `accepts` verilirse yalnız uyan yükte vurgular ve kabul eder.
 * Bırakma dışındaki yollar (tıkla-tıkla, klavye) çağıranın içerdiği düğmelerle yapılır.
 */
export function DropArea({
  onDrop,
  accepts,
  label,
  className,
  children,
  testId,
}: {
  onDrop: (payload: string) => void
  accepts?: (payload: string) => boolean
  label?: string
  className?: string
  children: ReactNode
  testId?: string
}) {
  const [over, setOver] = useState(false)
  const derinlik = useRef(0)
  const uyar = (e: DragEvent) => {
    // dragover sırasında yük okunamaz (tarayıcı güvenliği) — tür listesinden karar verilir, kesin denetim drop'ta
    if (!Array.from(e.dataTransfer.types).some((t) => t === DND_MIME || t === 'text/plain')) return false
    e.preventDefault()
    e.dataTransfer.dropEffect = 'move'
    return true
  }
  return (
    <div
      className={['dui-droparea', className ?? ''].join(' ').trim()}
      aria-label={label}
      role={label ? 'region' : undefined}
      data-over={over ? 'true' : undefined}
      data-testid={testId}
      onDragEnter={(e) => {
        if (!uyar(e)) return
        derinlik.current += 1
        setOver(true)
      }}
      onDragOver={(e) => void uyar(e)}
      onDragLeave={() => {
        derinlik.current = Math.max(0, derinlik.current - 1)
        if (derinlik.current === 0) setOver(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        e.stopPropagation()
        derinlik.current = 0
        setOver(false)
        const y = yukOku(e)
        if (y && (!accepts || accepts(y))) onDrop(y)
      }}
    >
      {children}
    </div>
  )
}

/**
 * Geri alınabilir işlem bildirimi: `seconds` saniye açık kalır; "Geri al" düğmesi ya da Ctrl+Z (odak metin kutusunda
 * değilken) `onUndo` çağırır. Süre dolunca `onDismiss`. `key` değişince süre yeniden başlar.
 */
export function UndoNotice({
  message,
  onUndo,
  onDismiss,
  seconds = 10,
  undoLabel = 'Geri al',
}: {
  message: ReactNode
  onUndo: () => void
  onDismiss: () => void
  seconds?: number
  undoLabel?: string
}) {
  const geri = useRef(onUndo)
  const kapat = useRef(onDismiss)
  useEffect(() => {
    geri.current = onUndo
    kapat.current = onDismiss
  })
  useEffect(() => {
    const t = window.setTimeout(() => kapat.current(), seconds * 1000)
    function tus(e: globalThis.KeyboardEvent) {
      if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'z' || e.shiftKey) return
      const hedef = e.target as HTMLElement | null
      if (hedef && (hedef.tagName === 'INPUT' || hedef.tagName === 'TEXTAREA' || hedef.isContentEditable)) return
      e.preventDefault()
      geri.current()
    }
    window.addEventListener('keydown', tus)
    return () => {
      window.clearTimeout(t)
      window.removeEventListener('keydown', tus)
    }
  }, [seconds])
  return (
    <div className="dui-undo" role="status">
      <span className="dui-undo__msg">{message}</span>
      <button type="button" className="dui-btn dui-btn--default" onClick={() => geri.current()}>
        <Icon name="undo-2" /> {undoLabel}
        <kbd className="dui-kbd">Ctrl Z</kbd>
      </button>
    </div>
  )
}

/** Küçük doluluk göstergesi: ince çubuk + mono yüzde. `pct` null = ölçülemedi ("—"), 0 sayılmaz. */
export function FillMeter({ pct, title }: { pct: number | null; title?: string }) {
  const v = pct === null ? 0 : Math.max(0, Math.min(100, pct))
  return (
    <span className="dui-fill" title={title}>
      <span className="dui-fill__bar" aria-hidden="true">
        <span className="dui-fill__val" style={{ width: `${v}%` }} data-low={pct !== null && v < 50 ? 'true' : undefined} />
      </span>
      <span className="dui-num dui-fill__pct">{pct === null ? '—' : `%${Math.round(v)}`}</span>
    </span>
  )
}
