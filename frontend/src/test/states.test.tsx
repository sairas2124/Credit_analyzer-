import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "../api/client";
import { ErrorBanner } from "../components/ErrorBanner";
import { AssessPage } from "../features/assess/AssessPage";
import { ResultPanel } from "../features/assess/ResultPanel";
import { Portfolio } from "../features/dashboard/Portfolio";
import { SessionProvider, useSession } from "../state/session";
import { useEffect } from "react";
import { mockFetch, stubInfo, stubPrediction } from "./stubs";

async function fillValid() {
  await userEvent.type(screen.getByLabelText(/Loan amount/), "5000");
  await userEvent.selectOptions(screen.getByLabelText(/Loan term/), "36");
  await userEvent.selectOptions(screen.getByLabelText(/Home ownership/), "RENT");
  await userEvent.type(screen.getByLabelText(/Application month/), "2017-06");
  await userEvent.click(screen.getByRole("button", { name: "Assess" }));
}

describe("loading and error states", () => {
  it("shows a skeleton while the schema loads", () => {
    mockFetch({ "/model-info": () => new Promise<never>(() => {}) });
    render(<SessionProvider><AssessPage /></SessionProvider>);
    expect(screen.getByTestId("skeleton")).toBeInTheDocument();
  });

  it.each([
    [400, "malformed"],
    [422, "failed validation"],
    [503, "model is not loaded"],
    [500, "Internal error"],
  ])("shows the %i banner", async (status, text) => {
    mockFetch({ "/model-info": [200, stubInfo()], "/predict": [status, { detail: status === 422 ? [{ loc: ["body", "loan_amnt"], msg: "stub field error" }] : "secret-detail", request_id: "rid123" }] });
    render(<SessionProvider><AssessPage /></SessionProvider>);
    await screen.findByLabelText(/Loan amount/);
    await fillValid();
    const banner = await screen.findByTestId("error-banner");
    expect(banner).toHaveTextContent(text);
    if (status === 500) {
      expect(banner).not.toHaveTextContent("secret-detail");
      expect(banner).toHaveTextContent("rid123");
    }
    if (status === 422) expect(screen.getByText("stub field error")).toBeInTheDocument();
  });

  it("reports an unreachable API", () => {
    render(<ErrorBanner error={new ApiError(0, "x")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("cannot be reached");
  });
});

describe("result panel", () => {
  it("shows the API's values as received, the referral details and the Tier B notice", () => {
    render(<ResultPanel r={stubPrediction()} />);
    expect(screen.getByTestId("pd")).toHaveAttribute("data-value", "0.5");
    expect(screen.getByTestId("pd")).toHaveTextContent("50.00%");
    expect(screen.getByTestId("score")).toHaveAttribute("data-value", "500");
    expect(screen.getByTestId("decision")).toHaveAttribute("data-value", "refer");
    expect(screen.getByTestId("referral-details")).toHaveTextContent("credit committee");
    expect(screen.getByTestId("warnings")).toHaveTextContent("Tier B unavailable");
    expect(screen.getByTestId("sicr")).toHaveTextContent("not assessed");
  });

  it("lists every warning: outside training population, stale bureau, uncalibrated stratum", () => {
    render(<ResultPanel r={stubPrediction({ decision: "approve", referral_reason: null, committee_queue: null, warnings: ["out_of_training_range: dti", "tier_b_unavailable: x"], reliability: "review", calibration_status: "uncalibrated_stratum", data_staleness_warning: "bureau report 400 days old" })} />);
    const w = screen.getByTestId("warnings");
    expect(w).toHaveTextContent("Outside the training population");
    expect(w).toHaveTextContent("Stale bureau report");
    expect(w).toHaveTextContent("Tier B unavailable");
    expect(w).toHaveTextContent("Uncalibrated stratum");
    expect(screen.queryByTestId("referral-details")).toBeNull();
  });
});

function WithKey({ children }: { children: React.ReactNode }) {
  const { setApiKey } = useSession();
  useEffect(() => setApiKey("stub-key"), [setApiKey]);
  return <>{children}</>;
}

describe("Hypothetical badge", () => {
  it("labels stress scenarios distinctly from model results", async () => {
    const csv = (h: string, ...rows: string[]) => [h, ...rows].join("\n");
    mockFetch({
      "/model-info": [200, stubInfo()],
      "/reports/extension_plan.csv": [200, csv("module,status", "portfolio_analytics,implemented: stub", "stress_scenarios,implemented (hypothetical): stub")],
      "/reports/portfolio_summary.csv": [200, csv("book,loans,exposure,expected_loss_rate,mean_pd", "stub_book,1,1,0.5,0.5")],
      "/reports/concentration.csv": [200, csv("book,dimension,segments,top_n,top_n_exposure_share,hhi_exposure,hhi_equal_split", "stub_book,stub,1,1,1,1,1")],
      "/reports/loss_distribution.csv": [200, csv("book,rho_source,rho,expected_loss_rate_analytic,loss_rate_p95,loss_rate_p99,loss_rate_p99.9,note", "stub_book,stub,0.5,0.5,0.5,0.5,0.5,stub")],
      "/reports/scenario_results.csv": [200, csv("scenario,segment_dimension,approval_rate,refer_rate,decline_rate", "stub_scenario,all,0.5,0.25,0.25")],
    });
    render(<SessionProvider><WithKey><MemoryRouter><Portfolio /></MemoryRouter></WithKey></SessionProvider>);
    const badges = await screen.findAllByTestId("hypothetical-badge");
    expect(badges.length).toBeGreaterThanOrEqual(1);
    for (const b of badges) expect(b).toHaveTextContent(/hypothetical/i);
    const title = screen.getByRole("heading", { name: /hypothetical scenarios/i });
    expect(title.querySelector("[data-testid=hypothetical-badge]")).not.toBeNull();
    expect(title.closest("figure")).toHaveClass("is-hypothetical");
  });

  it("explains why the portfolio view is unavailable when its module is not implemented", async () => {
    mockFetch({ "/model-info": [200, stubInfo()], "/reports/extension_plan.csv": [200, "module,status\nportfolio_analytics,skipped: stub reason"] });
    render(<SessionProvider><WithKey><MemoryRouter><Portfolio /></MemoryRouter></WithKey></SessionProvider>);
    await waitFor(() => expect(screen.getByTestId("empty-state")).toHaveTextContent("skipped: stub reason"));
  });
});
