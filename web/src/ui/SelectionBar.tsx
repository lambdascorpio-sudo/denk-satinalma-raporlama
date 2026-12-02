import { useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Button, Kbd, TelefonListeContext } from './Controls'
import { Icon, type IconName } from './Icon'
import { MQ_PHONE, useMedia } from './useMedia'
import type { TabloSayfaBilgisi } from './DataTable'

/** Seçim çubuğu eylemi. Kapalıysa NEDEN çubuğun içinde yazılır (ipucunda saklanmaz). */
export interface SelectionAction {
  key: string
  label: string
  icon?: IconName
  enabled: boolean
  /** kapalıysa neden (çubukta görünür metin) */
  reason?: string
  primary?: boolean
  /** eylem; dosya indirme de buradan (ortak indirme yardımcısı — bağlantı eylemi yok, Tur 18E6) */
  onClick?: () => void
  testId?: string
}

/**
 * Seçim çubuğu (mesaj12 R1): tablonun altında, seçim varken görünür. Sayı + birim, özet satırı, not satırı
 * (ör. görünmeyen seçili sayısı), eylemler. Kapalı eylem kesik çizgili + kilitli çizilir ve nedeni çubukta yazar.
 * Bileşen toplama yapmaz (farklı birimler toplanmaz) — özet çağırandan gelir.
 * Esc seçimi temizler — TEK yer burası (sayfalar kendi Esc dinleyicisini yazmaz; Tur 18 Ş5). Açık katman
 * (çekmece/diyalog, `aria-modal`) varken Esc önce onu kapatır; olay başka yerde tüketildiyse dokunulmaz.
 * Telefonda sıkışık kip ve dokunmatik seçim ipucu kendiliğinden (Tur 18 YENİ-8, dokunmatik kart listesiyle aynı desen).
 */
export function SelectionBar({
  count,
  unit,
  pages,
  summary,
  note,
  actions = [],
  onClear,
  emptyHint,
  compact: compactProp,
}: {
  count: number
  /** sayının birimi (ör. "kayıt") */
  unit?: string
  /** sayının yanındaki kısa bağlam (ör. "2 sayfada") */
  pages?: ReactNode
  summary?: ReactNode
  /** ikinci bilgi satırı (ör. "2'si bu süzgeçte görünmüyor · seçimde kalır") */
  note?: ReactNode
  actions?: SelectionAction[]
  onClear: () => void
  /** seçim yokken gösterilecek ipucu (verilmezse çubuk hiç çizilmez) */
  emptyHint?: ReactNode
  /** dar ekran: tek satır özet + eylemler alt alta değil yan yana (alt başparmak çubuğu); verilmezse telefonda açık */
  compact?: boolean
}) {
  const phone = useMedia(MQ_PHONE)
  const compact = compactProp ?? phone
  const liste = useContext(TelefonListeContext)
  const clearRef = useRef(onClear)
  useEffect(() => {
    clearRef.current = onClear
  })
  const active = count > 0
  // Tur 76: dolu çubuk liste sayfasında dipte yapışık (ui.css) — tablonun alt payı çubuğun GERÇEK boyu + 16 px
  // (`--dui-secim-pay`, en yakın `.dui-listpage` üzerinde): çubuk sarılınca (tablet, not satırı) yatay ikiz çubuğu ve
  // klavyeyle inilen satırı örtmez. Çubuk kalkınca değişken silinir → CSS yedeği (seçim yokken 0). Sıkışık kip kendi yerinde.
  const barRef = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = barRef.current
    const sayfa = el?.closest<HTMLElement>('.dui-listpage')
    if (!active || compact || !el || !sayfa) return
    const yaz = () => sayfa.style.setProperty('--dui-secim-pay', `${Math.ceil(el.getBoundingClientRect().height) + 16}px`)
    yaz()
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(yaz)
    ro?.observe(el)
    return () => {
      ro?.disconnect()
      sayfa.style.removeProperty('--dui-secim-pay')
    }
  }, [active, compact])
  useEffect(() => {
    if (!active) return
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape' || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return
      if (document.querySelector('[aria-modal="true"]')) return // önce açık çekmece/diyalog kapanır
      e.preventDefault()
      clearRef.current()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [active])
  if (count <= 0) {
    if (!emptyHint) return null
    return (
      <div className="dui-selbar dui-selbar--empty" data-testid="secim-ipucu">
        <Icon name="square" className="dui-muted-icon" />
        <span>{phone ? 'Satırı uzun basarak seçin; sonra dokunarak ekleyin.' : emptyHint}</span>
      </div>
    )
  }
  const reasons = actions.filter((a) => !a.enabled && a.reason)
  if (phone && liste) return <TelefonSecim count={count} summary={summary} note={note} actions={actions} onClear={onClear} tumunuSec={liste.tumunuSec} />
  return (
    <div ref={barRef} className={compact ? 'dui-selbar dui-selbar--compact' : 'dui-selbar'} role="region" aria-label="Seçim" data-testid="secim-cubugu">
      {!compact && <Icon name="square-check" className="dui-selbar__mark" />}
      <div className="dui-selbar__info">
        <span className="dui-selbar__count">
          <strong className="dui-num">{count}</strong> {unit ? `${unit} ` : ''}seçili
          {pages && <span className="dui-selbar__pages"> · {pages}</span>}
        </span>
        {summary && <span className="dui-selbar__sum" data-testid="secim-ozet">{summary}</span>}
        {note && <span className="dui-selbar__note" data-testid="secim-notu">{note}</span>}
      </div>
      {!compact && (
        <button type="button" className="dui-selbar__clear" onClick={onClear}>
          Seçimi temizle <Kbd>Esc</Kbd>
        </button>
      )}
      <span className="dui-selbar__actions">
        {reasons.map((a) => (
          <span key={`neden-${a.key}`} className="dui-selbar__reason" data-testid={`secim-neden-${a.key}`}>
            <Icon name="info" />
            {a.reason}
          </span>
        ))}
        {actions.map((a) => {
          const label = compact && a.icon === 'download' ? undefined : a.label
          if (!a.enabled)
            return (
              <Button key={a.key} icon="lock" disabled className="dui-selbar__locked" data-testid={a.testId} aria-description={a.reason}>
                {a.label}
              </Button>
            )
          return (
            <Button key={a.key} icon={a.icon} variant={a.primary ? 'primary' : 'default'} onClick={a.onClick} data-testid={a.testId} label={label ? undefined : a.label}>
              {label}
            </Button>
          )
        })}
      </span>
    </div>
  )
}

/**
 * Tur 86: telefon liste ekranında seçim kipi. Baş satır "× n seçili" + "Görünenleri seç" (yalnız ekrandaki sayfa, sunucudaki tüm liste değil); alt menü ve arama satırları gizli
 * (`body.dui-secim-kipi`); altta tek satır 64 px: birincil + ikinci açık eylem + ⋯. Kalan ve kapalı eylemler ⋯ sayfasında,
 * kapalı eylemin nedeni adının altında yazılı.
 */
function TelefonSecim({ count, summary, note, actions, onClear, tumunuSec }: { count: number; summary?: ReactNode; note?: ReactNode; actions: SelectionAction[]; onClear: () => void; tumunuSec: (() => void) | null }) {
  const [acik, setAcik] = useState(false)
  useLayoutEffect(() => {
    document.body.classList.add('dui-secim-kipi')
    return () => document.body.classList.remove('dui-secim-kipi')
  }, [])
  const acikEylemler = [...actions.filter((a) => a.enabled && a.primary), ...actions.filter((a) => a.enabled && !a.primary)]
  const onde = acikEylemler.slice(0, 2)
  const kalan = actions.filter((a) => !onde.includes(a))
  return (
    <div role="region" aria-label="Seçim" data-testid="secim-cubugu" className="dui-noprint">
      <div className="dui-tel-secim-bas" data-testid="secim-bas">
        <button type="button" className="dui-tel-secim-bas__cik" aria-label="Seçimden çık" onClick={onClear}>
          <Icon name="x" size={22} />
        </button>
        <strong className="dui-tel-secim-bas__ad" aria-live="polite">
          <span className="dui-num">{count}</span> seçili
        </strong>
        {tumunuSec && (
          <button type="button" className="dui-tel-temizle" data-testid="secim-tumu" onClick={tumunuSec}>
            Görünenleri seç
          </button>
        )}
      </div>
      <div className="dui-tel-secim-cubuk" data-testid="secim-eylemler">
        {onde.map((a, i) => (
          <Button key={a.key} icon={i === 0 ? a.icon : undefined} variant={i === 0 ? 'primary' : 'default'} onClick={a.onClick} data-testid={a.testId} className={i === 0 ? 'dui-tel-secim-cubuk__ana' : undefined}>
            {a.label}
          </Button>
        ))}
        {onde.length === 0 && <span className="dui-tel-secim-cubuk__not" data-testid="secim-eylem-yok">Bu seçim için açık eylem yok</span>}
        {(kalan.length > 0 || summary || note) && (
          <button type="button" className="dui-tel-serit__daha" aria-label="Diğer eylemler" aria-expanded={acik} data-testid="secim-diger" onClick={() => setAcik((v) => !v)}>
            <Icon name="ellipsis" size={20} />
          </button>
        )}
        {acik && (
          <div className="dui-tel-pop__panel" data-testid="secim-menu">
            {summary && <div className="dui-tel-secim-menu__not" data-testid="secim-ozet">{summary}</div>}
            {note && <div className="dui-tel-secim-menu__not" data-testid="secim-notu">{note}</div>}
            {kalan.map((a) => (
              <button
                key={a.key}
                type="button"
                className="dui-tel-secim-menu__oge"
                disabled={!a.enabled}
                data-testid={a.testId}
                onClick={() => {
                  setAcik(false)
                  a.onClick?.()
                }}
              >
                <span>{a.label}</span>
                {!a.enabled && a.reason && <span className="dui-tel-secim-menu__neden" data-testid={`secim-neden-${a.key}`}>{a.reason}</span>}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

/** Klavye kısayolu ipucu satırı (tablo altı). */
export interface KeyHint {
  keys: string[]
  label: string
}

function HintList({ items }: { items: KeyHint[] }) {
  return (
    <span className="dui-keyhints__list" aria-hidden="true">
      {items.map((it) => (
        <span key={it.label} className="dui-keyhints__item">
          {it.keys.map((k) => (
            <Kbd key={k}>{k}</Kbd>
          ))}
          {it.label}
        </span>
      ))}
    </span>
  )
}

export function KeyHints({ items, end }: { items: KeyHint[]; end?: ReactNode }) {
  return (
    <div className="dui-keyhints">
      <HintList items={items} />
      {end && <span className="dui-keyhints__end dui-num">{end}</span>}
    </div>
  )
}

/** Alt çubuktaki "sonraki sayfayı yükle" eylemi — veri akışı çağıranda, bileşen yalnız tetikler. */
export interface LoadMore {
  /** düğme metni (ör. "Sonraki 500 kaydı yükle") */
  label: string
  /** yükleme sürüyor: düğme kapalı, metin "Yükleniyor…" */
  busy?: boolean
  onLoad: () => void
}

/**
 * Liste sayfası alt çubuğu: klavye ipuçları · sayaç · küçük "sonraki sayfa" düğmesi TEK satırda.
 * Liste sayfası düzeninde (`.dui-listpage`) pencerenin alt kenarına — telefonda alt gezinme çubuğunun üstüne —
 * oturur; tablo kalan yüksekliği doldurur. Baskıda akışta kalır, yapışık değildir.
 */
export function ListFooter({
  hints,
  count,
  more,
  sayfa,
}: {
  hints: KeyHint[]
  count?: ReactNode
  more?: LoadMore | null
  /** Tur 83: ana tablonun sayfa durumu (`useListeSayfasi`): sayfalıysa "sonraki sayfa" düğmesi yalnız SON sayfada
   *  (ara sayfanın sonu listenin sonu değildir); `null`/verilmezse (sayfalanmayan tablo) her zamanki gibi */
  sayfa?: TabloSayfaBilgisi | null
}) {
  const yukle = more && (!sayfa || sayfa.sonSayfa) ? more : null
  // Tur 86: telefon liste ekranında tablonun sonuç satırı (sayı · toplam) bu şeride gelir; ayrı satır açmaz
  const altYeri = useContext(TelefonListeContext)?.setAltEl
  return (
    <div className="dui-keyhints dui-listfoot" data-testid="liste-alt-cubuk">
      <HintList items={hints} />
      {altYeri && <span ref={altYeri} className="dui-listfoot__ozet" data-testid="liste-alt-ozet" />}
      {count && <span className="dui-keyhints__end dui-num">{count}</span>}
      {yukle && (
        <Button className="dui-listfoot__more" onClick={yukle.onLoad} disabled={yukle.busy}>
          {yukle.busy ? 'Yükleniyor…' : yukle.label}
        </Button>
      )}
    </div>
  )
}
