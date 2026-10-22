import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, BACKUP_TIMEOUT_MS } from '../client';
import type {
  AuditItem,
  AuditQuery,
  BackupItem,
  Ok,
  Page,
  PaymentModeAdd,
  PaymentModePatch,
  PaymentModeSetting,
  Settings,
  SettingsUpdate,
  UserCreate,
  UserOut,
  UserPatch,
} from '../types';

/** Owner only. */
export function useSettings(enabled = true) {
  return useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/settings'), enabled });
}

/** Whatever Settings changes, the order form and estimator (GET /reference) must see it next. */
function useAfterSettingsChange() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ['reference'] });
    void queryClient.invalidateQueries({ queryKey: ['settings'] });
    void queryClient.invalidateQueries({ queryKey: ['audit'] });
  };
}

/** One PUT carrying only the keys that changed; the answer is the full settings object. */
export function useUpdateSettings() {
  const queryClient = useQueryClient();
  const after = useAfterSettingsChange();
  return useMutation({
    mutationFn: (body: SettingsUpdate) => api.put<Settings>('/settings', body),
    onSuccess: (settings, body) => {
      queryClient.setQueryData(['settings'], settings);
      after();
      // the owner's order form prefill depends on the default rates and the density
      if ('density' in body || 'default_sheet_cost_per_kg' in body || 'default_scrap_per_kg' in body) {
        void queryClient.invalidateQueries({ queryKey: ['orders', 'prefill'] });
      }
    },
  });
}

export function useAddThickness() {
  const after = useAfterSettingsChange();
  return useMutation({
    mutationFn: (mm: number) => api.post<{ id: number; mm: number }>('/settings/thickness', { mm }),
    onSuccess: after,
  });
}

export function useDeleteThickness() {
  const after = useAfterSettingsChange();
  return useMutation({
    mutationFn: (id: number) => api.delete<Ok>(`/settings/thickness/${id}`),
    onSuccess: after,
  });
}

export function useAddPaymentMode() {
  const after = useAfterSettingsChange();
  return useMutation({
    mutationFn: (body: PaymentModeAdd) => api.post<PaymentModeSetting>('/settings/payment-modes', body),
    onSuccess: after,
  });
}

export function usePatchPaymentMode() {
  const after = useAfterSettingsChange();
  return useMutation({
    mutationFn: ({ id, ...body }: PaymentModePatch & { id: number }) =>
      api.patch<PaymentModeSetting>(`/settings/payment-modes/${id}`, body),
    onSuccess: after,
  });
}

export function useUsers() {
  return useQuery({ queryKey: ['users'], queryFn: () => api.get<UserOut[]>('/users') });
}

export function useCreateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UserCreate) => api.post<UserOut>('/users', body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users'] });
      void queryClient.invalidateQueries({ queryKey: ['audit'] });
    },
  });
}

export function usePatchUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: UserPatch & { id: number }) => api.patch<UserOut>(`/users/${id}`, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['users'] });
      void queryClient.invalidateQueries({ queryKey: ['audit'] });
    },
  });
}

export function useAudit(query: AuditQuery) {
  return useQuery({
    queryKey: ['audit', query],
    queryFn: () => api.get<Page<AuditItem>>('/audit', { ...query }),
    placeholderData: keepPreviousData,
  });
}

export function useBackups() {
  return useQuery({ queryKey: ['backups'], queryFn: () => api.get<BackupItem[]>('/backups') });
}

export function useCreateBackup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<BackupItem>('/backups', undefined, { timeoutMs: BACKUP_TIMEOUT_MS }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['backups'] });
      void queryClient.invalidateQueries({ queryKey: ['audit'] });
    },
  });
}

/** `POST /me/password`: 422 when the current password is wrong, 429 when throttled. */
export function useChangePassword() {
  return useMutation({
    mutationFn: (body: { current: string; new: string }) => api.post<Ok>('/me/password', body),
  });
}
