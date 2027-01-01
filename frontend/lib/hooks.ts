"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, messageOf } from "./api";

/** Load JSON from the API. Pass null to wait. `reload` keeps the old data on screen meanwhile. */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({ path: null });
  const latest = useRef(0);

  const reload = useCallback(async () => {
    if (path === null) return;
    const ticket = ++latest.current;
    try {
      const data = await api<T>(path);
      if (ticket === latest.current) setState({ path, data });
    } catch (error) {
      if (ticket === latest.current)
        setState((old) => ({ path, data: old.path === path ? old.data : undefined, error: messageOf(error) }));
    }
  }, [path]);

  useEffect(() => {
    void reload();
    return () => {
      latest.current++;
    };
  }, [reload]);

  const current = state.path === path;
  return {
    data: current ? state.data : undefined,
    error: current ? state.error : undefined,
    loading: path !== null && !current,
    reload,
  };
}

/** Run an action once at a time, and keep its error for display. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const run = useCallback(async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      return true;
    } catch (problem) {
      setError(messageOf(problem));
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, clear: useCallback(() => setError(undefined), []) };
}
