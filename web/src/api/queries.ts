/** Shared queries used by more than one feature. Feature-specific hooks live in src/features/<name>/. */
import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from './client'

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: async () => unwrap(await api.GET('/health/ready')),
    staleTime: 30_000,
    // The API can take ~30-60 s to load models after a restart.
    retry: 20,
    retryDelay: 3000,
  })
}
