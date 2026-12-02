/**
 * Metni panoya yazar; başarıyı döndürür. Şifresiz (http) bağlantıda `navigator.clipboard` yoktur → gizli metin alanı +
 * execCommand('copy'). İkisi de olmazsa false: çağıran kısa uyarı gösterir (sessizce hiçbir şey yapmaz).
 */
export const KOPYALANAMADI = 'Kopyalanamadı; elle kopyalayın.'

export async function metniKopyala(metin: string): Promise<boolean> {
  if (typeof navigator !== 'undefined' && typeof navigator.clipboard?.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(metin)
      return true
    } catch {
      /* izin yok → geri dönüş yolu */
    }
  }
  if (typeof document === 'undefined') return false
  const odak = document.activeElement instanceof HTMLElement ? document.activeElement : null
  // kullanıcının sayfadaki seçimi kopyalamadan sonra geri konur
  const secim = typeof window !== 'undefined' && typeof window.getSelection === 'function' ? window.getSelection() : null
  const araliklar: Range[] = []
  if (secim) for (let i = 0; i < secim.rangeCount; i++) araliklar.push(secim.getRangeAt(i).cloneRange())
  const alan = document.createElement('textarea')
  alan.value = metin
  alan.setAttribute('readonly', '')
  alan.style.position = 'fixed'
  alan.style.opacity = '0'
  document.body.appendChild(alan)
  try {
    alan.select()
    alan.setSelectionRange(0, metin.length) // iOS Safari: salt-okur alanda select() tek başına seçmeyebilir
    return typeof document.execCommand === 'function' && document.execCommand('copy')
  } catch {
    return false
  } finally {
    alan.remove()
    odak?.focus()
    if (secim && araliklar.length > 0) {
      secim.removeAllRanges()
      for (const a of araliklar) secim.addRange(a)
    }
  }
}
