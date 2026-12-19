import { useEffect, useState } from "react";
import { ApiError } from "../api/client";

export type Load<T> = { data: T | null; error: ApiError | null; loading: boolean };

/** Runs an async loader when its dependencies change; keeps loading and error state for the UI. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[], enabled = true): Load<T> {
  const [state, setState] = useState<Load<T>>({ data: null, error: null, loading: enabled });
  useEffect(() => {
    if (!enabled) {
      setState({ data: null, error: null, loading: false });
      return;
    }
    let live = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    fn().then(
      (data) => live && setState({ data, error: null, loading: false }),
      (e) => live && setState({ data: null, error: e instanceof ApiError ? e : new ApiError(0, String(e)), loading: false }),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled]);
  return state;
}
