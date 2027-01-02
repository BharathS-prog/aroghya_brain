import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "../lib/api";
import type { MedicineSafetyResponse } from "../lib/types";
import { FAMILY_ID, makeFamily, makeMember, mockApiFetch, renderWithProviders } from "../test/testUtils";
import MedicineSafetyPage from "./MedicineSafetyPage";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, apiFetch: vi.fn() };
});

const apiFetchMock = vi.mocked(apiFetch);
const GUIDANCE = "This is guidance, not a diagnosis. Please talk to your doctor.";

function safetyResponse(): MedicineSafetyResponse {
  return {
    family_id: FAMILY_ID,
    findings: [
      {
        category: "elder_caution",
        title: "NSAID with CKD in an older adult",
        description:
          "Ibuprofen can be harder on kidneys in older adults with reduced kidney function. This is worth discussing with your doctor.",
        severity: "high",
        confidence: 0.82,
        evidence: "age 76, ckd_stage_3",
        citation_chunk_ids: ["kb-nsaid-ckd"],
        citations: [
          {
            chunk_id: "kb-nsaid-ckd",
            source: "Arogya Brain note",
            title: "NSAIDs and kidney disease",
            snippet: "Avoid regular NSAID use when kidney function is reduced.",
          },
        ],
        member_id: "member-paatti",
        member_name: "Saraswathi",
        medicine_ids: ["med-ibuprofen"],
        medicine_names: ["Ibuprofen"],
      },
      {
        category: "observation",
        title: "Duplicate salt across family",
        description: "Paracetamol appears for two members. Ask the doctor before sharing strips.",
        severity: "moderate",
        confidence: 0.9,
        evidence: null,
        citation_chunk_ids: [],
        citations: [],
        member_id: null,
        member_name: null,
        medicine_ids: [],
        medicine_names: ["Dolo 650"],
      },
    ],
    interaction_matrix: [
      {
        member_id: "member-paatti",
        member_name: "Saraswathi",
        nickname: "Paatti",
        relationship: "mother",
        age: 76,
        conditions: ["osteoarthritis", "ckd_stage_3"],
        allergies: ["sulfa_drugs"],
        medicines: [
          {
            medicine_id: "med-ibuprofen",
            name: "Ibuprofen",
            dosage: "400 mg",
            ingredients: ["ibuprofen"],
            severity: "high",
            citations: [
              {
                chunk_id: "kb-nsaid-ckd",
                source: "Arogya Brain note",
                title: "NSAIDs and kidney disease",
                snippet: "Avoid regular NSAID use when kidney function is reduced.",
              },
            ],
          },
        ],
      },
    ],
    cost_savings: [
      {
        member_id: "member-appa",
        member_name: "Krishnamurthy R",
        medicine_id: "med-glycomet",
        medicine_name: "Glycomet 500",
        dosage: "500 mg",
        salt: "metformin",
        generic_name: "Metformin 500 mg",
        brand_name: "Glycomet 500",
        brand_price_approx_inr: 45,
        generic_price_approx_inr: 18,
        jan_aushadhi: true,
        jan_aushadhi_price_approx_inr: 12,
        estimated_saving_approx_inr: 33,
        pack: "10 tablets",
        price_label: "approximate",
      },
    ],
    total_potential_saving_approx_inr: 33,
    prices_approximate: true,
    price_note: "All prices are approximate and may vary by pharmacy, pack size and city.",
    degraded_agents: [],
    errors: [],
    disclaimer: GUIDANCE,
  };
}

beforeEach(() => {
  apiFetchMock.mockReset();
  mockApiFetch(apiFetchMock, [
    [(url) => url.endsWith("/families"), () => [makeFamily()]],
    [(url) => url.includes("/members"), () => [makeMember()]],
    [(url) => url.endsWith("/medicine-safety"), () => safetyResponse()],
  ]);
});

describe("MedicineSafetyPage", () => {
  it("shows severity with text, citations, general-info labels and the guidance line", async () => {
    renderWithProviders(<MedicineSafetyPage />, {
      route: "/medicine-safety",
      path: "/medicine-safety",
    });

    expect(await screen.findByText("NSAID with CKD in an older adult")).toBeInTheDocument();
    expect(screen.getAllByText("High").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(GUIDANCE).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Sources (1)").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("General information")).toBeInTheDocument();
    expect(screen.getAllByText("Sources (1)")[0].tagName).toBe("SUMMARY");
    expect(screen.getByText("Ibuprofen")).toBeInTheDocument();
  });

  it("shows the create-profile card when no family is linked", async () => {
    apiFetchMock.mockReset();
    mockApiFetch(apiFetchMock, [
      [(url) => url.endsWith("/families"), () => []],
    ]);
    renderWithProviders(<MedicineSafetyPage />, {
      route: "/medicine-safety",
      path: "/medicine-safety",
    });

    expect(
      await screen.findByRole("button", { name: "Create my profile" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/seed\.sql/i)).not.toBeInTheDocument();
  });

  it("labels every cost-saving price string as approximate", async () => {
    renderWithProviders(<MedicineSafetyPage />, {
      route: "/medicine-safety",
      path: "/medicine-safety",
    });
    expect(await screen.findByText("Glycomet 500")).toBeInTheDocument();
    expect(screen.getAllByText(/approximately|approximate/i).length).toBeGreaterThan(2);
    expect(screen.getAllByText(/\(approximate\)/).length).toBeGreaterThanOrEqual(4);
    expect(
      screen.getByText("All prices are approximate and may vary by pharmacy, pack size and city."),
    ).toBeInTheDocument();
  });
});
