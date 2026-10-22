import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Reference } from '../types';

/** Density, thickness list, payment modes, business block and whether the owner has set default rates. */
export function useReference() {
  return useQuery({
    queryKey: ['reference'],
    queryFn: () => api.get<Reference>('/reference'),
    staleTime: 60_000,
  });
}
