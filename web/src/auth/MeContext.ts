import { createContext, useContext } from 'react'
import type { Me } from './session'

export const MeContext = createContext<Me | null>(null)

/** Yalnız AuthGate'in içinde çağrılır — orada kullanıcı doğrulanmış ve şifre kapısını geçmiştir. */
export function useCurrentUser(): Me {
  const me = useContext(MeContext)
  if (!me) throw new Error('useCurrentUser AuthGate dışında çağrıldı')
  return me
}
