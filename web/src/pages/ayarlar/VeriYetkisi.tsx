/**
 * Veri yetkisi kural parçaları — Ayarlar › Yetki profilleri profil düzenleyicisinin kural satırı (KuralSatiri) ve
 * `/api/auth/veri-yetkisi/alanlar` ayrıştırıcısı. Kural: alan ∈ {değer…}; kurallar VE ile birleşir; kısıtlı alanda değeri
 * BOŞ kayıt görünmez. Tur 35-A: eski tek-kullanıcı "Veri yetkisi" bölümü (VeriYetkisiBolumu, önizleme, eski
 * kullanıcı başına kural kaydı ucu) ölü koddu — silindi; kapsam artık yalnız profilde düzenlenir.
 */
import { useState } from 'react'
import { Button, Checkbox, TextInput, fmtInt } from '../../ui'
import { arr, num, obj, str } from '../yonetim/istek'
import { kodMetni } from './sozlukAdi'

export interface Kural {
  field: string
  values: string[]
}
export interface KuralAlani {
  field: string
  label: string
  /** boş kayıt sayısı; sunucu vermediyse null ("veri yok", 0 değil) */
  empty: number | null
  /** Tur 49-Y2: kural hangi ekranları etkiler (sunucu filters.kural_etki_metni — tek kaynak) */
  etki: string | null
  values: { value: string; label: string; count: number }[]
}

export function parseAlanlar(raw: unknown): { fields: KuralAlani[]; total: number | null } {
  const o = obj(raw)
  const fields = arr(o?.fields).flatMap((f) => {
    const x = obj(f)
    const field = str(x?.field)
    if (!x || !field) return []
    const values = arr(x.values).flatMap((v) => {
      const y = obj(v)
      const value = str(y?.value)
      return y && value !== null ? [{ value, label: str(y.label) ?? value, count: num(y.count) ?? 0 }] : []
    })
    return [{ field, label: str(x.label) ?? field, empty: num(x.empty), etki: str(x.etki), values }]
  })
  return { fields, total: num(o?.total_orders) }
}

const GORUNUR_DEGER = 40

export function KuralSatiri({
  kural,
  alan,
  onChange,
  onRemove,
}: {
  kural: Kural
  alan: KuralAlani | undefined
  onChange: (values: string[]) => void
  onRemove: () => void
}) {
  const [ara, setAra] = useState('')
  const secili = new Set(kural.values)
  const q = ara.trim().toLocaleLowerCase('tr-TR')
  const liste = (alan?.values ?? []).filter((v) => secili.has(v.value) || !q || v.value.toLocaleLowerCase('tr-TR').includes(q) || v.label.toLocaleLowerCase('tr-TR').includes(q))
  const sirali = [...liste.filter((v) => secili.has(v.value)), ...liste.filter((v) => !secili.has(v.value))]
  return (
    <fieldset className="dui-stack">
      <legend>
        <strong>{alan?.label ?? kural.field}</strong> ∈{' '}
        <Button variant="ghost" icon="x" label={`${alan?.label ?? kural.field} kuralını kaldır`} onClick={onRemove} />
      </legend>
      {alan?.etki && <span className="dui-card__sub" data-testid="kural-etki">{alan.etki}</span>}
      {(alan?.values.length ?? 0) > 8 && <TextInput aria-label="Değer ara" placeholder="Değer ara" value={ara} onChange={(e) => setAra(e.target.value)} />}
      {sirali.slice(0, GORUNUR_DEGER).map((v) => (
        <Checkbox
          key={v.value}
          label={kodMetni(v.label, v.value)}
          hint={`${fmtInt(v.count)} sipariş`}
          checked={secili.has(v.value)}
          onChange={(e) => onChange(e.target.checked ? [...kural.values, v.value] : kural.values.filter((x) => x !== v.value))}
        />
      ))}
      {sirali.length > GORUNUR_DEGER && <span className="dui-card__sub">{fmtInt(sirali.length - GORUNUR_DEGER)} değer daha — aramayla daraltın.</span>}
      <span className="dui-card__sub">
        {alan?.label ?? kural.field} boş olan kayıtlar bu kullanıcıya hiçbir zaman görünmez (bugün {alan?.empty == null ? 'veri yok' : `${fmtInt(alan.empty)} kayıt`}).
      </span>
    </fieldset>
  )
}
