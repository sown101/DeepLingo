import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { AuthGateway } from "../lib/auth/authGateway";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

interface AuthContextValue {
  status: AuthStatus;
  gateway: AuthGateway;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

interface AuthProviderProps {
  gateway: AuthGateway;
  children: ReactNode;
}

export function AuthProvider({ gateway, children }: AuthProviderProps) {
  const [status, setStatus] = useState<AuthStatus>("loading");

  useEffect(() => {
    let active = true;
    gateway.currentSession().then((session) => {
      if (active) setStatus(session ? "authenticated" : "unauthenticated");
    });
    const unsubscribe = gateway.onAuthStateChange(() => {
      gateway.currentSession().then((session) => {
        if (active) setStatus(session ? "authenticated" : "unauthenticated");
      });
    });
    return () => {
      active = false;
      unsubscribe();
    };
  }, [gateway]);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      gateway,
      signOut: async () => {
        await gateway.signOut();
      },
    }),
    [status, gateway],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
