/**
 * Tur 39 U2 — Ürünler tarih aralığı. Adreste `?bas=YYYY-AA-GG&bit=YYYY-AA-GG` (paylaşılabilir bağlantı); sunucu
 * `/api/products/` (+ Excel, değer listesi, satır sayacı) aynı `bas`/`bit` ile süzer. Anlam: o aralıkta (dönem tarihi =
 * sipariş tarihi, yoksa onay tarihi; uçlar dahil) sipariş verilen ürünler; satır tutarları o aralığın kalemlerinden.
 * Çakışma kuralı: aralık seçiliyken YIL SÜZGECİ UYGULANMAZ (aralık yıl yerine geçer) — ekranda "Dönem" çipi bunu yazar.
 * Geçersiz/eksik adres değeri (yalnız bas, ters sıra, bozuk tarih) yok sayılır: istek aralıksız gider, çip çizilmez
 * (ekran aralık iddia etmez).
 * Tarih girişi: ortak `TarihAlani` (GG.AA.YYYY yazım, değer ISO).
 */
import { useSearchParams } from 'react-router'
import { useFilters } from '../../shell/filters'
import { useSayfaCipi } from '../../shell/FilterBar'
import { DateRange, aralikMetni, aralikOku, type DateRangeValue } from '../../ui'

// Mesaj 40 (Tur 52 P0): seçici ve aralık yardımcıları ui/DateRange'e taşındı; buradakiler adaptör/yeniden dışa aktarım.
export type TarihAraligi = DateRangeValue
export { aralikOku, aralikMetni }

/** Adresteki aralık + "Dönem" çipi (Temizle bas/bit'i kaldırır). Yıl da seçiliyse çip "yıl yerine" der. */
export function useUrunAraligi() {
  const [sp, setSp] = useSearchParams()
  const { yil } = useFilters()
  const aralik = aralikOku(sp.get('bas'), sp.get('bit'))
  const etiket = aralik ? aralikMetni(aralik) : null
  useSayfaCipi('urun-donem', 'Dönem', etiket ? `${etiket}${yil ? ` (${yil} yılı yerine)` : ''}` : null, ['bas', 'bit'])
  function ayarla(a: TarihAraligi | null) {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (a) {
        next.set('bas', a.bas)
        next.set('bit', a.bit)
      } else {
        next.delete('bas')
        next.delete('bit')
      }
      return next
    })
  }
  /** API sorgusuna eklenecek alanlar (aralık yoksa boş). */
  const sorgu: { bas?: string; bit?: string } = aralik ? { bas: aralik.bas, bit: aralik.bit } : {}
  return { aralik, etiket, yil, ayarla, sorgu }
}

type SeciciProps = { aralik: TarihAraligi | null; yil: number | null; onChange: (a: TarihAraligi | null) => void }

/** Adaptör: ortak `DateRange` + ürün listesinin anlam notu (test kimlikleri `urun-donem*` korunur). */
export function TarihAraligiSecici({ aralik, yil, onChange }: SeciciProps) {
  return (
    <DateRange
      value={aralik}
      onChange={onChange}
      testId="urun-donem"
      aciklama={`Bu aralıkta sipariş verilen ürünler; tutar, adet, fiyat ve sapma bu aralığın kalemlerinden. Aralık seçiliyken yıl süzgeci uygulanmaz${yil ? ` (${yil} yerine aralık geçerli)` : ''}.`}
    />
  )
}
