import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ResolveForm } from "../features/referrals/ReferralsPage";
import { SessionProvider } from "../state/session";
import { mockFetch, stubInfo } from "./stubs";

const referral = { seq: 1, ts_utc: "2000-01-01", event: "referral_opened", request_id: "uistubref", status: "open", history: [1], score_only_recommendation: "decline" } as any;

describe("referral resolve form", () => {
  it("requires a decision, a 20-character rationale and a pseudonymous reviewer ID, then sends them", async () => {
    const calls = mockFetch({ "/model-info": [200, stubInfo()], "/referrals/uistubref/resolve": [200, { ...referral, status: "resolved", final_decision: "approve", overridden: "true" }] });
    const done = vi.fn();
    render(<SessionProvider><ResolveForm referral={referral} onDone={done} /></SessionProvider>);
    await userEvent.click(screen.getByRole("button", { name: "Resolve" }));
    expect(screen.getByText("Choose a final decision.")).toBeInTheDocument();
    expect(screen.getByText(/at least 20 characters/)).toBeInTheDocument();
    expect(screen.getByText(/pseudonymous ID/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("approve"));
    await userEvent.type(screen.getByLabelText("Rationale"), "UI stub rationale, long enough.");
    await userEvent.type(screen.getByLabelText("Reviewer ID"), "rev_01");
    await userEvent.click(screen.getByRole("button", { name: "Resolve" }));
    expect(done).toHaveBeenCalled();
    const sent = calls.find((c) => c.url.endsWith("/resolve"))!;
    expect(JSON.parse(String(sent.init!.body))).toEqual({ final_decision: "approve", rationale: "UI stub rationale, long enough.", reviewer_id: "rev_01", correction: false });
  });
});
