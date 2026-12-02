import { QueryClient, useQuery } from '@tanstack/react-query'
import { ApiError, apiGet, apiGetWithBasis, type GetParams, type GetPath } from './client'

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        // Mesaj 40 (Tur 52 P0): Yenile düğmesi yerine odakta kendiliğinden yeniden çekme (bayatsa: staleTime 30 sn)
        refetchOnWindowFocus: true,
        // 4xx tekrar denenmez (yetki/doğrulama hatası tekrarla düzelmez); ağ/5xx en çok 1 kez.
        retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 1,
      },
    },
  })
}

/** Tipli GET sorgusu — yol ve parametreler OpenAPI şemasından denetlenir. */
export function useApiGet<P extends GetPath>(path: P, params?: GetParams<P>, opts?: { enabled?: boolean }) {
  return useQuery({
    queryKey: ['api', path, params ?? null],
    queryFn: ({ signal }) => apiGet(path, params, signal),
    enabled: opts?.enabled ?? true,
  })
}

/** Tipli GET + `X-Basis` dayanağı (liste dönen analitik uçlar). */
export function useApiGetWithBasis<P extends GetPath>(path: P, params?: GetParams<P>, opts?: { enabled?: boolean }) {
  return useQuery({
    queryKey: ['api+basis', path, params ?? null],
    queryFn: ({ signal }) => apiGetWithBasis(path, params, signal),
    enabled: opts?.enabled ?? true,
  })
}
