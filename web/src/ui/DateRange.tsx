/**
 * Mesaj 40 (Tur 52 P0) — TEK tarih aralığı seçici (kural D: 3 tarih varyantı → DateRange). Tetik düğmesi aralığı
 * yazar; açılan kutuda iki `TarihAlani` (GG.AA.YYYY yazım, değer ISO), ters sıra hatası, Uygula / Aralığı kaldır.
 * Değer yalnız Uygula ile değişir (taslak kutuda). Anlam metni (`aciklama`) çağırandan gelir — bileşen alan bilmez.
 * Tur 61-C (K15: çıplak `TarihAlani` yok — tarih girişi tek bileşen):
 * - `kip="tek"`: tek tarih (önce / sonra / eşit gibi tek değerli koşullar); açılır kipte değer `{ bas, bit }` iki ucu aynı gün.
 * - `satirIci`: açılır kutu AÇMAZ — alanlar çağıranın satırında çizilir (süzgeç / filtre penceresi gibi zaten bir katmanın
 *   içindeki koşul satırları). Taslak çağıranda: her uç ISO ya da '' (eksik/geçersiz) olarak hemen bildirilir, geçerlilik
 *   `on…Gecerlilik` ile ayrılır. Kök öğe yok (parça) — çağıranın satır düzeni aynen kalır.
 */
import { useState, type ReactNode } from 'react'
import { Button } from './Controls'
import { Field } from './Form'
import { Icon } from './Icon'
import { Popover } from './Popover'
import { TarihAlani } from './TarihAlani'
import { fmtDate } from './format'

export interface DateRangeValue {
  /** ISO (YYYY-AA-GG) */
  bas: string
  bit: string
}

const ISO = /^\d{4}-\d{2}-\d{2}$/

export function isoGecerli(v: string | null | undefined): v is string {
  if (!v || !ISO.test(v)) return false
  const d = new Date(`${v}T00:00:00Z`)
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === v
}

/** İki uç da geçerli ISO tarih ve bas ≤ bit → aralık; değilse null. */
export function aralikOku(bas: string | null | undefined, bit: string | null | undefined): DateRangeValue | null {
  return isoGecerli(bas) && isoGecerli(bit) && bas <= bit ? { bas, bit } : null
}

/** "01.01.2025–31.03.2025" (GG.AA.YYYY). */
export function aralikMetni(a: DateRangeValue): string {
  return `${fmtDate(a.bas)}–${fmtDate(a.bit)}`
}

export interface DateRangeAcilirProps {
  satirIci?: false
  /** 'aralik' (varsayılan) · 'tek': tek tarih (değerin iki ucu aynı gün) */
  kip?: 'aralik' | 'tek'
  value: DateRangeValue | null
  onChange: (a: DateRangeValue | null) => void
  /** tetikte aralık seçiliyken önek ("Dönem") */
  onek?: string
  /** boşken tetik metni */
  bosEtiket?: string
  /** kutudaki anlam notu (çağıranın alan metni) */
  aciklama?: ReactNode
  /** test kimliği tabanı: `<taban>` (kutu), `-etiket`, `-uygula`, `-temizle` */
  testId?: string
}

/** Satır içi kip: alanlar çağıranın satırında, taslak çağıranda (açılır kutu ve Uygula yok). */
export interface DateRangeSatirIciProps {
  satirIci: true
  /** 'aralik' (varsayılan: iki alan + ayıraç) · 'tek': yalnız `bas` alanı */
  kip?: 'aralik' | 'tek'
  /** başlangıç (tek kipte tek değer): ISO ya da '' */
  bas: string
  onBas: (iso: string) => void
  /** bitiş (aralık kipi): ISO ya da '' */
  bit?: string
  onBit?: (iso: string) => void
  /** alan dolu ama geçersiz/yarım → false (`TarihAlani.onGecerlilik`) */
  onBasGecerlilik?: (gecerli: boolean) => void
  onBitGecerlilik?: (gecerli: boolean) => void
  /** erişilebilir adlar (varsayılan: aralıkta "Başlangıç" / "Bitiş", tek kipte "Tarih") */
  etiketler?: { bas?: string; bit?: string }
  /** ilk alanın kimliği (çağıranın `<label htmlFor>` bağı için) */
  id?: string
  /** alan sınıfı (verilmezse ortak metin kutusu) */
  girdiSinifi?: string
  /** iki alan arasındaki ayıraç (varsayılan "–") */
  ayirac?: ReactNode
}

export type DateRangeProps = DateRangeAcilirProps | DateRangeSatirIciProps

/** Adresteki/dıştaki aralık değişince taslak yeniden kurulur (anahtarla — efektte setState yok). */
export function DateRange(p: DateRangeProps) {
  if (p.satirIci) return <SatirIci {...p} />
  return <Secici key={p.value ? `${p.value.bas}/${p.value.bit}` : 'yok'} {...p} />
}

function SatirIci({ kip = 'aralik', bas, onBas, bit = '', onBit, onBasGecerlilik, onBitGecerlilik, etiketler, id, girdiSinifi, ayirac = '–' }: DateRangeSatirIciProps) {
  const tek = kip === 'tek'
  return (
    <>
      <TarihAlani id={id} aria-label={etiketler?.bas ?? (tek ? 'Tarih' : 'Başlangıç')} className={girdiSinifi} value={bas} onChange={onBas} onGecerlilik={onBasGecerlilik} />
      {!tek && (
        <>
          <span aria-hidden="true">{ayirac}</span>
          <TarihAlani aria-label={etiketler?.bit ?? 'Bitiş'} className={girdiSinifi} value={bit} onChange={(v) => onBit?.(v)} onGecerlilik={onBitGecerlilik} />
        </>
      )}
    </>
  )
}

function Secici({ kip = 'aralik', value, onChange, onek = 'Dönem', bosEtiket = 'Tarih aralığı', aciklama, testId = 'tarih-araligi' }: DateRangeAcilirProps) {
  const tek = kip === 'tek'
  const [bas, setBas] = useState(value?.bas ?? '')
  const [bitAlani, setBit] = useState(value?.bit ?? '')
  const bit = tek ? bas : bitAlani
  const taslak = aralikOku(bas, bit)
  const ters = isoGecerli(bas) && isoGecerli(bit) && bas > bit
  const metin = (a: DateRangeValue) => (tek ? (fmtDate(a.bas) ?? a.bas) : aralikMetni(a))
  const ad = tek ? 'Tarih' : 'Tarih aralığı'
  return (
    <Popover
      trigger={
        <>
          <Icon name="calendar" />
          <span data-testid={`${testId}-etiket`}>{value ? (onek ? `${onek}: ${metin(value)}` : metin(value)) : bosEtiket}</span>
        </>
      }
      triggerLabel={value ? `${ad}: ${metin(value)}` : `${ad} seç`}
      triggerClassName="dui-btn dui-btn--default dui-daterange__tetik"
      title={ad}
    >
      <div className="dui-stack" data-testid={testId}>
        {tek ? (
          <Field label="Tarih">
            <TarihAlani aria-label="Tarih" value={bas} onChange={setBas} />
          </Field>
        ) : (
          <>
            <Field label="Başlangıç">
              <TarihAlani aria-label="Başlangıç tarihi" value={bas} onChange={setBas} />
            </Field>
            <Field label="Bitiş" error={ters ? 'Bitiş başlangıçtan önce olamaz' : undefined}>
              <TarihAlani aria-label="Bitiş tarihi" value={bitAlani} onChange={setBit} />
            </Field>
          </>
        )}
        {aciklama && <p className="muted">{aciklama}</p>}
        <span className="dui-toolbar">
          <Button variant="primary" disabled={!taslak} onClick={() => taslak && onChange(taslak)} data-testid={`${testId}-uygula`}>
            Uygula
          </Button>
          {value && (
            <Button variant="ghost" onClick={() => onChange(null)} data-testid={`${testId}-temizle`}>
              {tek ? 'Tarihi kaldır' : 'Aralığı kaldır'}
            </Button>
          )}
        </span>
      </div>
    </Popover>
  )
}
