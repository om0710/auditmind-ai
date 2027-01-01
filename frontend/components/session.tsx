"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/services/api";
import type { Me } from "@/types/api";

// The user the server acts as. There is no sign-in.
type Session = { me: Me | null; loading: boolean };

const Context = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session>({ me: null, loading: true });

  useEffect(() => {
    api<Me>("/api/me")
      .then((me) => setSession({ me, loading: false }))
      .catch(() => setSession({ me: null, loading: false }));
  }, []);

  return <Context.Provider value={session}>{children}</Context.Provider>;
}

export function useSession() {
  const session = useContext(Context);
  if (!session) throw new Error("useSession needs SessionProvider");
  return session;
}
