import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApplicantForm } from "../features/assess/ApplicantForm";
import { apiErrorsToFields, toPayload, validateField } from "../features/assess/validation";
import { STUB_SCHEMA } from "./stubs";

const schema = STUB_SCHEMA as any;

describe("field validation mirrors the API rules", () => {
  it("checks required, limits, categories and month format", () => {
    expect(validateField(schema.loan_amnt, "")).toBe("Required.");
    expect(validateField(schema.loan_amnt, "0")).toMatch(/greater than 0/);
    expect(validateField(schema.loan_amnt, "abc")).toBe("Enter a number.");
    expect(validateField(schema.dti, "101")).toMatch(/at most 100/);
    expect(validateField(schema.dti, "")).toBeNull();
    expect(validateField(schema.home_ownership, "CASTLE")).toMatch(/Choose one of/);
    expect(validateField(schema.term, "48")).toMatch(/Choose one of/);
    expect(validateField(schema.application_month, "2017-13")).toMatch(/YYYY-MM/);
    expect(validateField(schema.application_month, "2017-06")).toBeNull();
    expect(validateField({ type: "date" } as any, "2017-02-30")).toBe("Not a real date.");
  });

  it("maps API 422 errors onto fields and builds typed payloads", () => {
    expect(apiErrorsToFields(schema, [{ loc: ["body", "dti"], msg: "too high" }, { loc: ["body"], msg: "bad" }])).toEqual({ dti: "too high", _form: "bad" });
    expect(toPayload(schema, { loan_amnt: "5000", term: "36", home_ownership: "RENT", application_month: "2017-06", dti: "" })).toEqual({
      loan_amnt: 5000, term: 36, home_ownership: "RENT", application_month: "2017-06", dti: null,
    });
  });
});

describe("ApplicantForm", () => {
  it("shows field messages and does not submit while inputs are invalid", async () => {
    const onSubmit = vi.fn();
    render(<ApplicantForm schema={schema} busy={false} onSubmit={onSubmit} />);
    await userEvent.click(screen.getByRole("button", { name: "Assess" }));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getAllByText("Required.")).toHaveLength(4);
    expect(screen.getByTestId("form-error-count")).toHaveTextContent("4 fields need attention");
    await userEvent.type(screen.getByLabelText(/Loan amount/), "50000");
    expect(screen.getByText(/Outside the training range/)).toBeInTheDocument();
  });

  it("submits a valid applicant and shows server-side errors beside the field", async () => {
    const onSubmit = vi.fn();
    const { rerender } = render(<ApplicantForm schema={schema} busy={false} onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText(/Loan amount/), "5000");
    await userEvent.selectOptions(screen.getByLabelText(/Loan term/), "36");
    await userEvent.selectOptions(screen.getByLabelText(/Home ownership/), "RENT");
    await userEvent.type(screen.getByLabelText(/Application month/), "2017-06");
    await userEvent.click(screen.getByRole("button", { name: "Assess" }));
    expect(onSubmit).toHaveBeenCalledWith({ loan_amnt: 5000, term: 36, home_ownership: "RENT", application_month: "2017-06", dti: null });
    rerender(<ApplicantForm schema={schema} busy={false} onSubmit={onSubmit} serverErrors={[{ loc: ["body", "loan_amnt"], msg: "server says no" }]} />);
    expect(screen.getByText("server says no")).toBeInTheDocument();
  });
});
