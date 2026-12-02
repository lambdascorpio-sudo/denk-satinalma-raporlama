import { ApiError } from '../api/client'
import { FirmaYetkisiz, tesisReddiMi } from '../pages/mobil/FirmaYetkisi'
import { ErrorState, NoticeCard, aramaTerimleri } from '../ui'

export function errorText(err: unknown): string {
  if (err instanceof ApiError) return err.message
  if (err instanceof Error && err.message) return err.message
  return 'Beklenmeyen bir hata oluştu'
}

/** Hata kodu: API hatasında HTTP durum kodu; değilse yok. */
export function errorCode(err: unknown): number | null {
  return err instanceof ApiError ? err.status : null
}

/** Adaptör (Mesaj 40): ortak `ErrorState` — mesaj + kod + "Tekrar dene". */
export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  // Tur 77: tesis reddi hata değil yetki durumu; masaüstü telefonla aynı dili konuşur ("Tekrar dene" aynı reddi döndürür)
  if (tesisReddiMi(error)) return <FirmaYetkisiz hata={error} />
  return <ErrorState message={errorText(error)} code={errorCode(error)} onRetry={onRetry} />
}

// ── Tur 35-A: liste arama sınırı ──────────────────────────────────────────────────────────────────────────────────
// Sunucu kuralının (app/services/arama.py AZAMI_UZUNLUK / AZAMI_TERIM, aşan 422) arayüz eşi. Sınır SUNUCUDA değişmez;
// arayüz yalnız aşan yazımı göndermez ve 422'yi anlaşılır söyler.
export const ARAMA_EN_COK_KARAKTER = 500
export const ARAMA_EN_COK_TERIM = 20

/** Sunucuyla aynı ayrıştırma: virgül ve noktalı virgül ayırır; boş parça terim sayılmaz. */
export function aramaTerimSayisi(q: string): number {
  return aramaTerimleri(q).length
}

/** Yazım sınırı aşıyorsa tek satır uyarı (liste son geçerli aramayla kalır), aşmıyorsa null. */
export function aramaSiniriMetni(q: string): string | null {
  if (q.length > ARAMA_EN_COK_KARAKTER) return `En fazla ${ARAMA_EN_COK_KARAKTER} karakter — ${q.length} yazıldı; liste son geçerli aramayla kalır.`
  const n = aramaTerimSayisi(q)
  return n > ARAMA_EN_COK_TERIM ? `En fazla ${ARAMA_EN_COK_TERIM} terim — ${n} yazıldı; liste son geçerli aramayla kalır.` : null
}

/** Sunucunun arama sınırı 422'si mi (liste uçları, Excel, /api/ara aynı metin). */
export function aramaSiniriHatasi(err: unknown): err is ApiError {
  return err instanceof ApiError && err.status === 422 && /^(Arama en çok \d+ karakter|En çok \d+ arama terimi)/.test(err.message)
}

/** Arama kutusunun altındaki tek satır uyarı (sınır aşan yazım sunucuya gitmez). */
export function AramaUyarisi({ q }: { q: string }) {
  const m = aramaSiniriMetni(q)
  return m ? <NoticeCard kind="bilgi" title={m} /> : null
}

/** 422 arama sınırı: genel "alınamadı" hatası yerine ne yapılacağını söyler; yeniden deneme anlamsız, düğme yok. */
export function AramaSiniriNotu({ error }: { error: ApiError }) {
  return (
    <NoticeCard kind="bilgi" title="Arama sınırı aşıldı">
      {error.message} Aramayı kısaltın: en fazla {ARAMA_EN_COK_TERIM} terim, {ARAMA_EN_COK_KARAKTER} karakter.
    </NoticeCard>
  )
}
