import { render, screen } from "@testing-library/react";
import App from "../App";
import { mockFetch, stubInfo } from "./stubs";

describe("app shell", () => {
  it("shows a persistent Tier B notice, the model version and the data as-of date", async () => {
    mockFetch({ "/model-info": [200, stubInfo({ tier_b_available: false })] });
    render(<App />);
    expect(await screen.findByTestId("model-version")).toHaveTextContent("vSTUB");
    expect(screen.getByTestId("header-meta")).toHaveTextContent("Data as of 2000-01");
    expect(screen.getAllByTestId("tier-b-notice").length).toBeGreaterThan(0);
  });

  it("never stores the API key in browser storage", async () => {
    mockFetch({ "/model-info": [200, stubInfo()] });
    render(<App />);
    const input = await screen.findByLabelText("API key");
    (await import("@testing-library/user-event")).default.type(input, "abc");
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});
