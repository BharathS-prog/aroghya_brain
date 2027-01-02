import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, uploadDocumentWithProgress } from "../lib/api";
import type { DocumentOut } from "../lib/types";
import { FAMILY_ID, MEMBER_APPA, makeFamily, makeMember, mockApiFetch, renderWithProviders } from "../test/testUtils";
import UploadPage from "./UploadPage";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    apiFetch: vi.fn(),
    uploadDocumentWithProgress: vi.fn(),
  };
});

const apiFetchMock = vi.mocked(apiFetch);
const uploadMock = vi.mocked(uploadDocumentWithProgress);

function makeDocument(overrides: Partial<DocumentOut> = {}): DocumentOut {
  return {
    id: "doc-upload-1",
    family_id: FAMILY_ID,
    member_id: MEMBER_APPA,
    doc_type: "lab_report",
    title: "report.png",
    doc_date: null,
    language: "en",
    status: "processing",
    source_file_path: `${FAMILY_ID}/${MEMBER_APPA}/doc-upload-1.png`,
    file_name: "report.png",
    mime_type: "image/png",
    file_size_bytes: 120,
    ocr_text: null,
    ocr_confidence: null,
    summary_en: null,
    summary_ta: null,
    created_at: null,
    updated_at: null,
    ...overrides,
  };
}

function seedFamilyMocks() {
  mockApiFetch(apiFetchMock, [
    [(url) => url.endsWith("/families"), () => [makeFamily()]],
    [(url) => url.includes("/members"), () => [makeMember()]],
  ]);
}

function pickFile() {
  const file = new File(["fake-image"], "report.png", { type: "image/png" });
  return userEvent.upload(screen.getByLabelText("Choose file"), file);
}

beforeEach(() => {
  apiFetchMock.mockReset();
  uploadMock.mockReset();
  seedFamilyMocks();
});

describe("UploadPage", () => {
  it("rejects an unsupported file type before upload", async () => {
    const user = userEvent.setup({ applyAccept: false });
    renderWithProviders(<UploadPage />, { route: "/upload", path: "/upload" });
    await screen.findByRole("option", { name: /Appa/ });
    const file = new File(["hello"], "notes.txt", { type: "text/plain" });
    await user.upload(screen.getByLabelText("Choose file"), file);
    expect(
      await screen.findByText(/This file type is not supported/i),
    ).toBeInTheDocument();
    expect(uploadMock).not.toHaveBeenCalled();
  });

  it("shows the onboarding card when the family has no members", async () => {
    mockApiFetch(apiFetchMock, [
      [(url) => url.endsWith("/families"), () => [makeFamily()]],
      [(url) => url.includes("/members"), () => []],
    ]);
    renderWithProviders(<UploadPage />, { route: "/upload", path: "/upload" });

    expect(
      await screen.findByRole("button", { name: "+ Add family member" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/seed\.sql/i)).not.toBeInTheDocument();
  });

  it("shows the existing report link when the API returns DUPLICATE_DOCUMENT", async () => {
    const user = userEvent.setup();
    uploadMock.mockRejectedValue(
      new ApiError("This document has already been uploaded for this member.", {
        status: 409,
        code: "DUPLICATE_DOCUMENT",
        details: { document: { id: "doc-existing" } },
        requestId: "req-dup",
      }),
    );
    renderWithProviders(<UploadPage />, { route: "/upload", path: "/upload" });
    await screen.findByRole("option", { name: /Appa/ });
    await pickFile();
    await user.click(screen.getByRole("button", { name: "Upload a report" }));

    expect(await screen.findByText("This report is already uploaded")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Open existing report" });
    expect(link).toHaveAttribute("href", "/documents/doc-existing/review");
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("shows processing, then uploaded and a review link", async () => {
    const user = userEvent.setup();
    let polls = 0;
    mockApiFetch(apiFetchMock, [
      [(url) => url.endsWith("/families"), () => [makeFamily()]],
      [(url) => url.includes("/members"), () => [makeMember()]],
      [
        (url, options) => {
          const method = (options as { method?: string } | undefined)?.method ?? "GET";
          return url.endsWith("/documents/doc-upload-1") && method === "GET";
        },
        () => {
          polls += 1;
          return makeDocument({ status: polls === 0 ? "processing" : "uploaded" });
        },
      ],
    ]);
    uploadMock.mockImplementation(async (_path, _formData, onProgress) => {
      onProgress(100);
      return { data: makeDocument({ status: "processing" }), status: 202 };
    });

    renderWithProviders(<UploadPage />, { route: "/upload", path: "/upload" });
    await screen.findByRole("option", { name: /Appa/ });
    await pickFile();
    await user.click(screen.getByRole("button", { name: "Upload a report" }));

    const reviewLink = await screen.findByRole("link", {
      name: "Review and confirm values",
    });
    expect(reviewLink).toHaveAttribute("href", "/documents/doc-upload-1/review");
    expect(uploadMock).toHaveBeenCalledTimes(1);
    const formData = uploadMock.mock.calls[0][1] as FormData;
    expect(formData.get("family_id")).toBe(FAMILY_ID);
    expect(formData.get("member_id")).toBe(MEMBER_APPA);
    expect(formData.get("doc_type")).toBe("lab_report");
    await waitFor(() => expect(polls).toBeGreaterThanOrEqual(1));
  });

  it("shows failed status with a path to review and extract again", async () => {
    const user = userEvent.setup();
    mockApiFetch(apiFetchMock, [
      [(url) => url.endsWith("/families"), () => [makeFamily()]],
      [(url) => url.includes("/members"), () => [makeMember()]],
      [
        (url, options) =>
          url.endsWith("/documents/doc-upload-1") &&
          ((options as { method?: string } | undefined)?.method ?? "GET") === "GET",
        () => makeDocument({ status: "failed" }),
      ],
    ]);
    uploadMock.mockResolvedValue({ data: makeDocument(), status: 202 });

    renderWithProviders(<UploadPage />, { route: "/upload", path: "/upload" });
    await screen.findByRole("option", { name: /Appa/ });
    await pickFile();
    await user.click(screen.getByRole("button", { name: "Upload a report" }));

    expect(
      await screen.findByText(/The document could not be read/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Review and confirm values" }),
    ).toHaveAttribute("href", "/documents/doc-upload-1/review");
  });
});
