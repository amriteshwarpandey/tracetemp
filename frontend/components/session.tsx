"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";

export type User = { id: string; email: string; name: string; role: string };
type Session = {
  user: User | null | undefined; // undefined while it is being checked
  signIn: (path: "login" | "register", body: Record<string, string>) => Promise<void>;
  signOut: () => Promise<void>;
};

const Context = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>();

  useEffect(() => {
    api<User>("/auth/me")
      .then(setUser)
      .catch(() => setUser(null));
  }, []);

  const signIn = useCallback(async (path: "login" | "register", body: Record<string, string>) => {
    const session = await api<{ user: User }>(`/auth/${path}`, { json: body });
    setUser(session.user);
  }, []);
  const signOut = useCallback(async () => {
    await api("/auth/logout", { method: "POST" });
    setUser(null);
  }, []);

  const value = useMemo(() => ({ user, signIn, signOut }), [user, signIn, signOut]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useSession(): Session {
  const session = useContext(Context);
  if (!session) throw new Error("useSession needs a SessionProvider");
  return session;
}

/** Show children only to signed-in people, and send everyone else to the login page. */
export function RequireUser({ children }: { children: React.ReactNode }) {
  const { user } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  useEffect(() => {
    if (user === null) router.replace(`/login?next=${encodeURIComponent(pathname + window.location.search)}`);
  }, [user, router, pathname]);
  return user ? <>{children}</> : null;
}
