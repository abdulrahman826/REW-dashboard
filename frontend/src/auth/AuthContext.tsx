import { useQueryClient } from '@tanstack/react-query';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { ApiError, api, setUnauthorizedHandler } from '../api/client';
import type { LoginResponse, Me, Role } from '../api/types';

export interface AuthUser {
  id?: number;
  username: string;
  role: Role;
}

export interface AuthValue {
  user: AuthUser | null;
  /** true until the first GET /me has answered */
  loading: boolean;
  /** set when GET /me could not reach the server (not the same as "not logged in") */
  bootError: Error | null;
  retryBootstrap: () => void;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  expiresAt: Date | null;
  isOwner: boolean;
  /** true after a 401 cleared the session; the login page then shows the "session ended" notice */
  sessionLost: boolean;
  /** true after the person pressed Log out (the login page then does not send them back) */
  loggedOut: boolean;
}

const AuthContext = createContext<AuthValue | null>(null);

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>');
  return value;
}

interface Session {
  user: AuthUser;
  expiresAt: Date;
}

function toSession(r: LoginResponse | Me): Session {
  return {
    user: { id: 'id' in r ? r.id : undefined, username: r.username, role: r.role },
    expiresAt: new Date(r.expires_at),
  };
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [bootError, setBootError] = useState<Error | null>(null);
  const [ended, setEnded] = useState<'expired' | 'logout' | null>(null);
  const [attempt, setAttempt] = useState(0);
  const sessionRef = useRef<Session | null>(null);
  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  useEffect(() => {
    let cancelled = false;
    api
      .get<Me>('/me', undefined, { redirectOn401: false })
      .then((me) => {
        if (!cancelled) {
          setSession(toSession(me));
          setBootError(null);
        }
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setSession(null);
        setBootError(e instanceof ApiError ? null : e instanceof Error ? e : new Error('Unknown error'));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  // Any 401 from the API (except /login): the server no longer accepts the cookie.
  // A session past its own expiry time is left alone: the re-login modal keeps the page and its forms.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      const current = sessionRef.current;
      if (!current || current.expiresAt.getTime() <= Date.now()) return;
      setSession(null);
      setEnded('expired');
      queryClient.clear();
    });
    return () => setUnauthorizedHandler(null);
  }, [queryClient]);

  const login = useCallback(
    async (username: string, password: string) => {
      const next = toSession(await api.post<LoginResponse>('/login', { username, password }));
      if (sessionRef.current?.user.username === next.user.username) void queryClient.invalidateQueries();
      else queryClient.clear();
      setSession(next);
      setEnded(null);
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    try {
      await api.post('/logout', undefined, { redirectOn401: false });
    } catch {
      /* the cookie may already be dead; the local session ends either way */
    }
    setSession(null);
    setEnded('logout');
    queryClient.clear();
  }, [queryClient]);

  const value = useMemo<AuthValue>(
    () => ({
      user: session?.user ?? null,
      loading,
      bootError,
      retryBootstrap: () => {
        setLoading(true);
        setAttempt((n) => n + 1);
      },
      login,
      logout,
      expiresAt: session?.expiresAt ?? null,
      isOwner: session?.user.role === 'owner',
      sessionLost: ended === 'expired',
      loggedOut: ended === 'logout',
    }),
    [session, loading, bootError, login, logout, ended],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
