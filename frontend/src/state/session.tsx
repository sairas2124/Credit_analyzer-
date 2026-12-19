/** Session state: the API key (memory only, never written to browser storage) and the model info
 * shown in the header. */
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type ModelInfo } from "../api/client";

type Session = {
  apiKey: string | null;
  setApiKey: (k: string | null) => void;
  info: ModelInfo | null;
  infoError: ApiError | null;
};

const Ctx = createContext<Session>({ apiKey: null, setApiKey: () => {}, info: null, infoError: null });

export function SessionProvider({ children, initialInfo = null }: { children: ReactNode; initialInfo?: ModelInfo | null }) {
  const [apiKey, setApiKey] = useState<string | null>(null);
  const [info, setInfo] = useState<ModelInfo | null>(initialInfo);
  const [infoError, setInfoError] = useState<ApiError | null>(null);
  useEffect(() => {
    if (initialInfo) return;
    api.modelInfo().then(setInfo, (e) => setInfoError(e instanceof ApiError ? e : new ApiError(0, String(e))));
  }, [initialInfo]);
  return <Ctx.Provider value={{ apiKey, setApiKey, info, infoError }}>{children}</Ctx.Provider>;
}

export const useSession = () => useContext(Ctx);
