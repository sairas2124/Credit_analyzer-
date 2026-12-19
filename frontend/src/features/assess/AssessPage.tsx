import { useState } from "react";
import { api, ApiError, type Applicant, type FieldSpec, type Prediction } from "../../api/client";
import { ErrorBanner } from "../../components/ErrorBanner";
import { EmptyState, Skeleton } from "../../components/States";
import { useSession } from "../../state/session";
import { ApplicantForm } from "./ApplicantForm";
import { ResultPanel } from "./ResultPanel";

export function AssessPage() {
  const { info, infoError } = useSession();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Prediction | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const submit = async (a: Applicant) => {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.predict(a));
    } catch (e) {
      setResult(null);
      setError(e instanceof ApiError ? e : new ApiError(0, String(e)));
    } finally {
      setBusy(false);
    }
  };

  if (infoError) return <ErrorBanner error={infoError} />;
  if (!info) return <Skeleton lines={6} label="Loading the applicant schema" />;
  return (
    <div className="assess">
      <section className="assess-form">
        <h2>Applicant assessment</h2>
        <p className="muted">
          Inputs known at application time only. Fields and limits come from the model's training schema (/model-info). No
          protected attribute or location is asked for.
        </p>
        <ApplicantForm schema={info.feature_schema as Record<string, FieldSpec>} busy={busy} serverErrors={error?.status === 422 ? error.fieldErrors : []} onSubmit={submit} />
      </section>
      <section className="assess-result" aria-live="polite">
        <ErrorBanner error={error} />
        {busy ? <Skeleton lines={8} label="Scoring" /> : result ? <ResultPanel r={result} /> : !error && <EmptyState title="No assessment yet.">Fill in the form, or load an applicant from JSON, then select Assess.</EmptyState>}
      </section>
    </div>
  );
}
