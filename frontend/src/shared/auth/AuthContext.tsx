import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { fetchMe, loginUser, registerUser } from "../api/auth";
import { getStoredToken, setStoredToken } from "../api/client";
import type { UserRole, UserSummary } from "../types/api";

interface AuthContextValue {
  user: UserSummary | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<UserSummary>;
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    phone: string;
    role: "patient" | "driver";
  }) => Promise<UserSummary>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function roleHomePath(role: UserRole): string {
  switch (role) {
    case "hospital":
      return "/hospital";
    case "driver":
      return "/driver";
    case "patient":
      return "/patient";
    case "admin":
      return "/admin";
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserSummary | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setLoading(false);
      return;
    }
    fetchMe()
      .then((me) => setUser(me))
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const onUnauthorized = () => {
      setStoredToken(null);
      setUser(null);
    };
    window.addEventListener("csp:unauthorized", onUnauthorized);
    return () => window.removeEventListener("csp:unauthorized", onUnauthorized);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await loginUser(email, password);
    setStoredToken(res.access_token);
    const me = await fetchMe();
    setUser(me);
    return me;
  }, []);

  const register = useCallback(
    async (payload: {
      email: string;
      password: string;
      full_name: string;
      phone: string;
      role: "patient" | "driver";
    }) => {
      const res = await registerUser(payload);
      setStoredToken(res.access_token);
      const me = await fetchMe();
      setUser(me);
      return me;
    },
    [],
  );

  const logout = useCallback(() => {
    setStoredToken(null);
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
