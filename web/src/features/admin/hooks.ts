import { useQuery } from '@tanstack/react-query'
import { api, ApiError, unwrap } from '../../api/client'
import { useApiKeySetting } from '../../state/settings'

export const AUTO_REFRESH_MS = 30_000

export const isAuthError = (e: unknown) => e instanceof ApiError && (e.status === 401 || e.status === 403)

function fingerprint(s: string): string {
  if (!s) return 'none'
  let h = 5381
  for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0
  return (h >>> 0).toString(36)
}

export function useAdminStats(autoRefresh: boolean) {
  // A fingerprint of the API key (never the key itself) so saving a new one in Settings refetches.
  const [key] = useApiKeySetting()
  return useQuery({
    queryKey: ['admin', 'stats', { key: fingerprint(key) }],
    queryFn: async () => unwrap(await api.GET('/admin/stats')),
    refetchInterval: autoRefresh ? AUTO_REFRESH_MS : false,
    retry: (count, e) => !isAuthError(e) && count < 1,
    retryDelay: 1000,
  })
}
