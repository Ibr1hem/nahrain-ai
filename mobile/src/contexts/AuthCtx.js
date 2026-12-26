// Expert authentication context.
//
// Holds the logged-in expert + bearer token for the session and mirrors the
// token into the API client (setAuthToken) so every chat capture is attributed
// to this expert. Token is in-memory only — re-login after an app restart.
// (Add expo-secure-store here later if cross-restart persistence is wanted.)
import React from 'react';
import { api, setAuthToken } from '../api/client';

const AuthContext = React.createContext(null);

export function AuthProvider({ children }) {
  const [expert, setExpert] = React.useState(null);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState(null);

  const login = React.useCallback(async (username, password) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.expertLogin({ username, password });
      setAuthToken(res.token);
      setExpert(res.expert);
      return { ok: true, expert: res.expert };
    } catch (e) {
      const msg = /HTTP 401/.test(String(e?.message))
        ? 'اسم المستخدم أو كلمة المرور غير صحيحة'
        : 'تعذّر تسجيل الدخول. تأكد من اتصال الخادم.';
      setError(msg);
      return { ok: false, error: msg };
    } finally {
      setBusy(false);
    }
  }, []);

  const logout = React.useCallback(() => {
    setAuthToken(null);
    setExpert(null);
    setError(null);
  }, []);

  const value = React.useMemo(
    () => ({ expert, isLoggedIn: !!expert, busy, error, login, logout }),
    [expert, busy, error, login, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within an AuthProvider');
  return ctx;
}
