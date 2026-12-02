import { useQueryClient } from '@tanstack/react-query'
import { ConnectionStrip } from '../ui'
import { baglantiSifirla, useBaglanti, zamanYaz } from './baglanti'

/**
 * Çevrimdışı / şirket ağı yok şeridi (kırmızı çizgi 1: eski veri eski olduğunu söyler). Kabukta ve
 * toplantı modunda aynı bileşen. Çevrimdışı erişimin geçerli olduğu son an da yazılır.
 */
export function BaglantiSeridi() {
  const b = useBaglanti()
  const qc = useQueryClient()
  if (b.durum === 'cevrimici') return null
  return (
    <ConnectionStrip
      kind={b.durum}
      title={b.durum === 'cevrimdisi' ? 'Çevrimdışı · şirket ağına bağlı değilsiniz' : 'Şirket ağına bağlı değilsiniz'}
      detail={
        <>
          {b.sonVeri !== null ? `son veri ${zamanYaz(b.sonVeri)}` : 'son veri zamanı bilinmiyor'} · cihazdaki son kopya, güncellenmedi
          {b.gecerliSon !== null && ` · çevrimdışı erişimin bitişi ${zamanYaz(b.gecerliSon)}`}
        </>
      }
      action={
        <button
          type="button"
          onClick={() => {
            baglantiSifirla()
            void qc.invalidateQueries()
          }}
        >
          Tekrar dene
        </button>
      }
    />
  )
}
