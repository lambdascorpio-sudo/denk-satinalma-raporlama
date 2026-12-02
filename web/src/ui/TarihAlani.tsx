/**
 * Tarih alanı (Tur 39): tarayıcı diline bağlı yerel tarih kutusunun (ay/gün/yıl) yerine her yerde aynı biçim —
 * GG.AA.YYYY maskeli yazım + takvim. Değer ISO (YYYY-AA-GG) olarak taşınır; eksik ya da geçersiz yazımda değer boş ('')
 * ve kutu geçersiz işaretlenir (yarım tarih sessizce başka bir güne dönmez). Etiket metni çağırandan gelir.
 */
import { useEffect, useRef, useState, type InputHTMLAttributes, type Ref } from 'react'
import { Icon } from './Icon'

const AY_ADI = ['Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık']
const GUN_KISA = ['Pt', 'Sa', 'Ça', 'Pe', 'Cu', 'Ct', 'Pz']
const iki = (n: number) => String(n).padStart(2, '0')

/** "2026-03-05" (ya da ISO zaman) → "05.03.2026"; değilse ''. */
export function isoToGag(iso: string | null | undefined): string {
  const m = typeof iso === 'string' ? /^(\d{4})-(\d{2})-(\d{2})/.exec(iso) : null
  return m ? `${m[3]}.${m[2]}.${m[1]}` : ''
}

/** "05.03.2026" → "2026-03-05"; eksik ya da takvimde olmayan gün (31.02) → null. */
export function gagToIso(t: string): string | null {
  const m = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(t.trim())
  if (!m) return null
  const g = Number(m[1])
  const a = Number(m[2])
  const y = Number(m[3])
  if (y < 1900 || y > 2999 || a < 1 || a > 12 || g < 1) return null
  if (g > new Date(Date.UTC(y, a, 0)).getUTCDate()) return null
  return `${m[3]}-${m[2]}-${m[1]}`
}

/**
 * Yazımı GG.AA.YYYY maskesine sokar: yalnız rakam; yapıştırılan ISO çevrilir; "/" ve "-" nokta sayılır.
 * `doldur` (kullanıcı ayırıcı yazdı ya da odak kaybı): tek haneli gün/ay sıfırla tamamlanır ("5.3.2026" → "05.03.2026").
 * `doldur` yoksa (ör. silme) tek haneli gün/ay olduğu gibi kalır: "15.01.2025"ten bir hane silinince "1.01.2025" —
 * geçersiz kalır, başka bir güne (01.01.2025) dönmez; tam 8 rakam olmadan geçerli değer çıkmaz.
 */
export function tarihMaskesi(raw: string, doldur = true): string {
  if (/^\s*\d{4}-\d{2}-\d{2}/.test(raw)) return isoToGag(raw.trim())
  const temiz = raw.replace(/[/-]/g, '.').replace(/[^\d.]/g, '')
  const parcalar = temiz.split('.').map((p, i, t) => (doldur && i < 2 && i < t.length - 1 && p.length === 1 ? `0${p}` : p))
  // ayırıcıyla kapanmış tek haneli gün/ay: yapı korunur (rakamlar kaymaz, imleç yerinde kalır)
  if (parcalar.some((p, i) => i < 2 && i < parcalar.length - 1 && p.length === 1)) {
    const yapi = [(parcalar[0] ?? '').slice(0, 2)]
    if (parcalar.length > 1) yapi.push((parcalar[1] ?? '').slice(0, 2))
    if (parcalar.length > 2) yapi.push(parcalar.slice(2).join('').slice(0, 4))
    return yapi.join('.')
  }
  const rakam = parcalar.join('').slice(0, 8)
  const ayiricla = temiz.endsWith('.') && (rakam.length === 2 || rakam.length === 4) ? '.' : ''
  if (rakam.length <= 2) return rakam + ayiricla
  if (rakam.length <= 4) return `${rakam.slice(0, 2)}.${rakam.slice(2)}${ayiricla}`
  return `${rakam.slice(0, 2)}.${rakam.slice(2, 4)}.${rakam.slice(4)}`
}

const ayiriciSayisi = (t: string) => (t.match(/[./-]/g) ?? []).length
/** Kutu boş ya da tam geçerli GG.AA.YYYY mi (dolu ama geçersiz/yarım → false). */
const metinGecerli = (t: string) => t === '' || gagToIso(t) !== null

type Ozellik = Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange' | 'type' | 'defaultValue'>

export function TarihAlani({
  value,
  onChange,
  className = 'dui-textinput',
  inputRef,
  onGecerlilik,
  disabled,
  placeholder = 'GG.AA.YYYY',
  ...rest
}: Ozellik & {
  /** ISO (YYYY-AA-GG) ya da '' */
  value: string
  /** ISO (YYYY-AA-GG) ya da '' (boş / eksik / geçersiz) */
  onChange: (iso: string) => void
  inputRef?: Ref<HTMLInputElement>
  /**
   * Kutu boş ya da geçerli → true; dolu ama geçersiz/yarım → false. `onChange` her iki durumda '' verdiği için
   * yıkıcı/sayım akışları "boş" ile "geçersiz"i bununla ayırır. Yazımda `onChange`'ten ÖNCE, dışarıdan değer
   * değişince sonradan; yalnız değiştiğinde çağrılır.
   */
  onGecerlilik?: (gecerli: boolean) => void
}) {
  const [metin, setMetin] = useState(() => isoToGag(value))
  const [gorulen, setGorulen] = useState(value)
  // dışarıdan gelen değer değişti (ör. "Temizle", görünüm açıldı) → kutu o değeri gösterir; yazım sürerken dokunulmaz
  if (gorulen !== value) {
    setGorulen(value)
    if ((gagToIso(metin) ?? '') !== value) setMetin(isoToGag(value))
  }
  const [takvim, setTakvim] = useState(false)
  const [odak, setOdak] = useState(false)
  const kok = useRef<HTMLSpanElement>(null)
  const etiket = typeof rest['aria-label'] === 'string' ? rest['aria-label'] : 'Tarih'

  const bildirilen = useRef<boolean | null>(null)
  const bildir = (g: boolean) => {
    if (bildirilen.current === g) return
    bildirilen.current = g
    onGecerlilik?.(g)
  }
  const gecerliMi = metinGecerli(metin)
  useEffect(() => {
    bildir(gecerliMi)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gecerliMi])

  function yaz(t: string) {
    bildir(metinGecerli(t))
    setMetin(t)
    const iso = gagToIso(t) ?? ''
    if (iso !== value) {
      setGorulen(iso)
      onChange(iso)
    }
  }

  const gecersiz = metin !== '' && gagToIso(metin) === null && (metin.length === 10 || !odak)

  useEffect(() => {
    if (!takvim) return
    const down = (e: MouseEvent) => {
      if (kok.current && !kok.current.contains(e.target as Node)) setTakvim(false)
    }
    document.addEventListener('mousedown', down)
    return () => document.removeEventListener('mousedown', down)
  }, [takvim])

  return (
    <span ref={kok} className="dui-tarih">
      <input
        {...rest}
        ref={inputRef}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        maxLength={10}
        placeholder={placeholder}
        className={`${className} dui-tarih__girdi`}
        disabled={disabled}
        value={metin}
        aria-invalid={gecersiz || rest['aria-invalid'] === true || rest['aria-invalid'] === 'true' || undefined}
        onFocus={(e) => {
          setOdak(true)
          rest.onFocus?.(e)
        }}
        onBlur={(e) => {
          setOdak(false)
          const tam = tarihMaskesi(metin, true)
          if (tam !== metin) yaz(tam)
          rest.onBlur?.(e)
        }}
        onChange={(e) => {
          // sıfır doldurma yalnız kullanıcı ayırıcı yazınca (ayırıcı sayısı arttı); silmede yapı olduğu gibi kalır
          const ham = e.target.value
          yaz(tarihMaskesi(ham, ayiriciSayisi(ham) > ayiriciSayisi(metin)))
        }}
      />
      <button
        type="button"
        className="dui-tarih__dugme"
        aria-label={`${etiket}: takvimi aç`}
        aria-haspopup="dialog"
        aria-expanded={takvim}
        disabled={disabled}
        onClick={() => setTakvim((t) => !t)}
      >
        <Icon name="calendar" size={14} />
      </button>
      {takvim && (
        <Takvim
          etiket={`${etiket} takvimi`}
          secili={gagToIso(metin) ?? (value || null)}
          onSec={(iso) => {
            yaz(isoToGag(iso))
            setTakvim(false)
          }}
          onKapat={() => setTakvim(false)}
        />
      )}
    </span>
  )
}

function bugunIso(): string {
  const d = new Date()
  return `${d.getFullYear()}-${iki(d.getMonth() + 1)}-${iki(d.getDate())}`
}

function Takvim({ etiket, secili, onSec, onKapat }: { etiket: string; secili: string | null; onSec: (iso: string) => void; onKapat: () => void }) {
  const bugun = bugunIso()
  const bas = secili ?? bugun
  const [ay, setAy] = useState({ y: Number(bas.slice(0, 4)), a: Number(bas.slice(5, 7)) })
  const ilkGun = (new Date(Date.UTC(ay.y, ay.a - 1, 1)).getUTCDay() + 6) % 7 // Pazartesi = 0
  const gunSayisi = new Date(Date.UTC(ay.y, ay.a, 0)).getUTCDate()
  const hucreler: (number | null)[] = [...Array<null>(ilkGun).fill(null), ...Array.from({ length: gunSayisi }, (_, i) => i + 1)]
  while (hucreler.length % 7) hucreler.push(null)
  const haftalar = Array.from({ length: hucreler.length / 7 }, (_, i) => hucreler.slice(i * 7, i * 7 + 7))
  const kaydir = (n: number) =>
    setAy((p) => {
      const t = p.y * 12 + (p.a - 1) + n
      return { y: Math.floor(t / 12), a: (t % 12) + 1 }
    })
  return (
    <div
      role="dialog"
      aria-label={etiket}
      className="dui-tarih__takvim"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation()
          onKapat()
        }
      }}
    >
      <div className="dui-tarih__bas">
        <button type="button" className="dui-tarih__ok" aria-label="Önceki ay" onClick={() => kaydir(-1)}>
          <Icon name="chevron-left" size={14} />
        </button>
        <span className="dui-tarih__ay" aria-live="polite">{`${AY_ADI[ay.a - 1]} ${ay.y}`}</span>
        <button type="button" className="dui-tarih__ok" aria-label="Sonraki ay" onClick={() => kaydir(1)}>
          <Icon name="chevron-right" size={14} />
        </button>
      </div>
      <table className="dui-tarih__izgara" data-hucre-secimi="kapali" /* U43: takvim günleri düğmedir, veri tablosu değil */>
        <thead>
          <tr>
            {GUN_KISA.map((g) => (
              <th key={g} scope="col">
                {g}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {haftalar.map((h, i) => (
            <tr key={i}>
              {h.map((g, j) => {
                if (g === null) return <td key={j} />
                const iso = `${ay.y}-${iki(ay.a)}-${iki(g)}`
                const cls = ['dui-tarih__gun', iso === bugun ? 'dui-tarih__gun--bugun' : ''].join(' ').trim()
                return (
                  <td key={j}>
                    <button type="button" className={cls} aria-label={`${g} ${AY_ADI[ay.a - 1]} ${ay.y}`} aria-pressed={iso === secili} onClick={() => onSec(iso)}>
                      {g}
                    </button>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="dui-tarih__alt">
        <button type="button" className="dui-tarih__bugun" onClick={() => onSec(bugun)}>
          Bugün
        </button>
      </div>
    </div>
  )
}
