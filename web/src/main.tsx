import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import { App } from './App'
import { HucreSecimiKatmani } from './ui/HucreSecimi'
import { createQueryClient } from './api/query'
import './ui' // Denk UI: yazı tipleri + tokenlar + bileşen stilleri
import { applyTheme, initialTheme } from './ui'
import './styles/tokens.css'
import './styles/app.css'

const rootEl = document.getElementById('root')
if (!rootEl) throw new Error('#root bulunamadı')

applyTheme(initialTheme()) // ilk boyamada doğru tema (yanıp sönme yok)
const queryClient = createQueryClient()

// PWA (Tur 4 M3): elle yazılmış servis çalışanı (web/public/sw.js) yalnız derlemede; kapsam /app/.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`, { scope: import.meta.env.BASE_URL }).catch(() => undefined)
  })
}

createRoot(rootEl).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter basename="/app">
        <App />
        {/* U43: TÜM tablolarda hücre seçimi + kopyala + topla (belge genelinde tek katman) */}
        <HucreSecimiKatmani />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
