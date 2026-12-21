import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, duplicateDocumentId } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiFetch error envelope", () => {
  it("parses the API error envelope and finds the duplicate document id", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        return new Response(
          JSON.stringify({
            error: {
              code: "DUPLICATE_DOCUMENT",
              message: "This document has already been uploaded for this member.",
              details: { document: { id: "doc-existing" } },
            },
            request_id: "req-123",
          }),
          {
            status: 409,
            headers: { "Content-Type": "application/json" },
          },
        );
      }),
    );

    const caught = await apiFetch("/api/v1/documents/upload", { method: "POST" }).catch(
      (error: unknown) => error,
    );
    expect(caught).toBeInstanceOf(ApiError);
    const apiError = caught as ApiError;
    expect(apiError.status).toBe(409);
    expect(apiError.code).toBe("DUPLICATE_DOCUMENT");
    expect(apiError.requestId).toBe("req-123");
    expect(duplicateDocumentId(apiError)).toBe("doc-existing");
  });

  it("maps a network failure to NETWORK_ERROR", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    const caught = await apiFetch("/api/v1/families").catch((error: unknown) => error);
    expect(caught).toBeInstanceOf(ApiError);
    expect((caught as ApiError).code).toBe("NETWORK_ERROR");
    expect((caught as ApiError).status).toBe(0);
  });
});
