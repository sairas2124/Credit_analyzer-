import { ApiError } from "../api/client";

const MESSAGES: Record<number, string> = {
  0: "The API cannot be reached.",
  400: "The request was malformed.",
  401: "An API key is required for this page, or the key is not recognised.",
  403: "Your key's role may not use this action.",
  404: "Not found.",
  409: "Conflict: this referral is already resolved. Send it as a correction to append a new row.",
  413: "Too many rows: the batch limit was exceeded.",
  422: "Some inputs failed validation. See the messages beside each field.",
  501: "Not available in this project.",
  503: "The service is unavailable: the model is not loaded, or API keys are not configured on the server.",
  500: "Internal error. The details were not shown or logged; quote the request ID when reporting it.",
};

/** One banner per failed API call; the message depends on the status code only. */
export function ErrorBanner({ error }: { error: ApiError | null }) {
  if (!error) return null;
  const base = MESSAGES[error.status] ?? `Request failed (HTTP ${error.status}).`;
  const detail = typeof error.detail === "string" && error.status !== 500 ? error.detail : null;
  return (
    <div role="alert" className={`banner banner-error status-${error.status}`} data-testid="error-banner">
      <strong>{error.status ? `Error ${error.status}` : "Connection error"}:</strong> {base}
      {detail && detail !== base && <span className="banner-detail"> {detail}</span>}
      {error.requestId && <span className="banner-detail"> Request ID: {error.requestId}</span>}
    </div>
  );
}
