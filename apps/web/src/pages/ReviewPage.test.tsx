import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch } from "../lib/api";
import type { ExtractionOut, ExtractionReviewOut } from "../lib/types";
import { FAMILY_ID, MEMBER_APPA, mockApiFetch, renderWithProviders } from "../test/testUtils";
import ReviewPage from "./ReviewPage";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, apiFetch: vi.fn() };
});

const apiFetchMock = vi.mocked(apiFetch);

function makeExtraction(overrides: Partial<ExtractionOut> = {}): ExtractionOut {
  return {
    document: {
      id: "doc-1",
      family_id: FAMILY_ID,
      member_id: MEMBER_APPA,
      doc_type: "lab_report",
      title: "Blood report",
      doc_date: "2026-11-18",
      language: "en",
      status: "needs_confirmation",
      source_file_path: `${FAMILY_ID}/${MEMBER_APPA}/doc-1.pdf`,
      file_name: "report.pdf",
      mime_type: "application/pdf",
      file_size_bytes: 1200,
      ocr_text: "HbA1c 7.8 % HIGH",
      ocr_confidence: 0.42,
      summary_en: null,
      summary_ta: null,
      created_at: null,
      updated_at: null,
    },
    lab_results: [
      {
        id: "lab-1",
        family_id: FAMILY_ID,
        member_id: MEMBER_APPA,
        document_id: "doc-1",
        test_name: "HbA1c",
        test_code: "HBA1C",
        value_numeric: 7.8,
        value_text: null,
        unit: "%",
        reference_low: 4,
        reference_high: 5.6,
        reference_text: "4.0 - 5.6",
        flag: "high",
        measured_at: "2026-11-18",
        confirmed_by_user: false,
      },
    ],
    medications: [
      {
        id: "med-1",
        family_id: FAMILY_ID,
        member_id: MEMBER_APPA,
        document_id: "doc-1",
        name: "Metformin",
        dosage: "500 mg",
        frequency: "Twice daily after food",
        route: "oral",
        purpose: "Type 2 diabetes",
        prescriber: "Dr. S. Ramesh",
        start_date: null,
        end_date: null,
        is_active: true,
        confirmed_by_user: false,
      },
    ],
    all_confirmed: false,
    ...overrides,
  };
}

function mockReviewHandlers(
  capture: { body: Record<string, unknown> | null },
  options: { failPatch?: boolean } = {},
) {
  const extraction = makeExtraction();
  mockApiFetch(apiFetchMock, [
    [
      (url) => url.endsWith("/documents/doc-1/extraction"),
      (_url, opts) => {
        const method = (opts as { method?: string } | undefined)?.method ?? "GET";
        if (method === "PATCH") {
          const body = (opts as { body?: Record<string, unknown> }).body ?? null;
          capture.body = body;
          if (options.failPatch) {
            throw new ApiError("Validation failed", { status: 422, code: "VALIDATION_ERROR" });
          }
          const payload = body as {
            confirm: boolean;
            lab_results: Array<{ id: string; value_numeric: number }>;
            medications: Array<{ id: string; dosage: string }>;
          };
          const editedValue = payload.lab_results?.[0]?.value_numeric ?? 7.8;
          const response: ExtractionReviewOut = {
            document: {
              ...extraction.document,
              status: payload.confirm ? "reviewed" : "needs_confirmation",
            },
            lab_results: [
              {
                ...extraction.lab_results[0],
                value_numeric: editedValue,
                flag: editedValue < 6.5 ? "borderline" : "high",
                confirmed_by_user: payload.confirm,
              },
            ],
            medications: [
              {
                ...extraction.medications[0],
                dosage: payload.medications?.[0]?.dosage ?? "500 mg",
                confirmed_by_user: payload.confirm,
              },
            ],
            all_confirmed: payload.confirm,
            updated_lab_results: payload.lab_results?.length ?? 0,
            updated_medications: payload.medications?.length ?? 0,
            confirmed: payload.confirm,
          };
          return response;
        }
        return extraction;
      },
    ],
    [
      (url) => url.endsWith("/documents/doc-1/signed-url"),
      () => {
        throw new ApiError("No stored file", { status: 404, code: "NOT_FOUND" });
      },
    ],
  ]);
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

describe("ReviewPage", () => {
  it("highlights low-confidence rows and confirms edited lab and medicine values", async () => {
    const user = userEvent.setup();
    const capture: { body: Record<string, unknown> | null } = { body: null };
    mockReviewHandlers(capture);

    renderWithProviders(<ReviewPage />, {
      route: "/documents/doc-1/review",
      path: "/documents/:documentId/review",
    });

    expect(await screen.findByLabelText("Test name")).toHaveValue("HbA1c");
    expect(screen.getByText(/OCR confidence is low/i)).toBeInTheDocument();
    expect(screen.getAllByText("Check this").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText("This is guidance, not a diagnosis. Please talk to your doctor."),
    ).toBeInTheDocument();

    const valueInput = screen.getByLabelText("Value");
    expect(valueInput).toHaveValue("7.8");
    await user.clear(valueInput);
    await user.type(valueInput, "6.1");

    const dosageInput = screen.getByLabelText("Dosage");
    await user.clear(dosageInput);
    await user.type(dosageInput, "1000 mg");

    await user.click(screen.getByRole("button", { name: "Confirm all values" }));

    expect(
      await screen.findByText("All extracted values for this report are confirmed."),
    ).toBeInTheDocument();

    expect(capture.body).not.toBeNull();
    const body = capture.body as {
      confirm: boolean;
      lab_results: Array<Record<string, unknown>>;
      medications: Array<Record<string, unknown>>;
    };
    expect(body.confirm).toBe(true);
    expect(body.lab_results).toHaveLength(1);
    expect(body.lab_results[0]).toMatchObject({
      id: "lab-1",
      test_name: "HbA1c",
      value_numeric: 6.1,
      unit: "%",
      measured_at: "2026-11-18",
    });
    expect(body.medications).toHaveLength(1);
    expect(body.medications[0]).toMatchObject({ id: "med-1", dosage: "1000 mg" });
    await waitFor(() =>
      expect(screen.getAllByText("Confirmed").length).toBeGreaterThanOrEqual(2),
    );
  });

  it("shows the API error message when saving fails", async () => {
    const user = userEvent.setup();
    const capture: { body: Record<string, unknown> | null } = { body: null };
    mockReviewHandlers(capture, { failPatch: true });

    renderWithProviders(<ReviewPage />, {
      route: "/documents/doc-1/review",
      path: "/documents/:documentId/review",
    });
    await screen.findByLabelText("Test name");
    const valueInput = screen.getByLabelText("Value");
    await user.clear(valueInput);
    await user.type(valueInput, "6.1");
    await user.click(screen.getByRole("button", { name: "Save edits" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/Validation failed/i);
  });

  it("shows the critical-value banner and sends correction feedback without personal data", async () => {
    const user = userEvent.setup();
    const extraction = makeExtraction();
    extraction.lab_results[0].flag = "critical";
    const feedbackBodies: Array<Record<string, unknown>> = [];
    mockApiFetch(apiFetchMock, [
      [
        (url) => url.endsWith("/documents/doc-1/extraction"),
        () => extraction,
      ],
      [
        (url) => url.endsWith("/documents/doc-1/signed-url"),
        () => {
          throw new ApiError("No stored file", { status: 404, code: "NOT_FOUND" });
        },
      ],
      [
        (url, opts) =>
          url.endsWith("/feedback/correctness") &&
          (opts as { method?: string } | undefined)?.method === "POST",
        (_url, opts) => {
          feedbackBodies.push((opts as { body: Record<string, unknown> }).body);
          return { recorded: true };
        },
      ],
    ]);

    renderWithProviders(<ReviewPage />, {
      route: "/documents/doc-1/review",
      path: "/documents/:documentId/review",
    });

    expect(await screen.findByTestId("critical-value-banner")).toHaveTextContent(
      "Please contact a doctor or emergency services.",
    );
    expect(screen.getByRole("link", { name: "Report a wrong result" })).toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: "No, fix it" })[0]);
    await user.type(screen.getByLabelText("Correct value"), "HbA1c 6.9");
    await user.click(screen.getByRole("button", { name: "Send correction" }));

    expect(await screen.findByText(/Thank you/)).toBeInTheDocument();
    expect(feedbackBodies[0]).toEqual({
      target_type: "lab_value",
      field: "value",
      is_correct: false,
      corrected_value: "HbA1c 6.9",
    });
  });

  it("offers extraction when the document has no rows yet", async () => {
    mockApiFetch(apiFetchMock, [
      [
        (url) => url.endsWith("/documents/doc-1/extraction"),
        () =>
          makeExtraction({
            lab_results: [],
            medications: [],
            document: { ...makeExtraction().document, status: "uploaded" },
          }),
      ],
      [
        (url) => url.endsWith("/documents/doc-1/signed-url"),
        () => ({ url: "https://example.test/signed", expires_in: 3600 }),
      ],
      [
        (url, opts) =>
          url.endsWith("/documents/doc-1/extract") &&
          (opts as { method?: string } | undefined)?.method === "POST",
        () => ({ document: {}, saved: {}, degraded_agents: [], errors: [] }),
      ],
    ]);

    renderWithProviders(<ReviewPage />, {
      route: "/documents/doc-1/review",
      path: "/documents/:documentId/review",
    });
    expect(await screen.findByText("No values were extracted from this report yet.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Extract values" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open original file in a new tab" })).toHaveAttribute(
      "href",
      "https://example.test/signed",
    );
  });
});
