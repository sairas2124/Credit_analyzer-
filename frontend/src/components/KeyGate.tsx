import type { ReactNode } from "react";
import { useSession } from "../state/session";
import { EmptyState } from "./States";

/** Pages that read protected routes ask for a key first; the key stays in memory only. */
export function KeyGate({ children, role = "analyst" }: { children: ReactNode; role?: string }) {
  const { apiKey } = useSession();
  if (!apiKey)
    return (
      <EmptyState title={`Enter an API key (${role} role or higher) in the header to see this page.`}>
        Keys are set on the server with API_KEYS (see .env.example). The key is kept in memory only and is cleared when you
        reload the page.
      </EmptyState>
    );
  return <>{children}</>;
}
