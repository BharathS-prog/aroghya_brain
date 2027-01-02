import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { applyLanguage } from "../i18n";
import { apiFetch } from "../lib/api";
import type {
  MedicationOut,
  MemberSafetyResponse,
  MemberOut,
} from "../lib/types";
import {
  FAMILY_ID,
  MEMBER_APPA,
  makeFamily,
  makeMember,
  renderWithProviders,
} from "../test/testUtils";
import MedicineSafetyPage from "./MedicineSafetyPage";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, apiFetch: vi.fn() };
});

const apiFetchMock = vi.mocked(apiFetch);
const GUIDANCE = "This is guidance, not a diagnosis. Please talk to your doctor.";
const MEDS_PATH = `/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}/medications`;
const SAFETY_PATH = `/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}/medicine-safety`;

function pathOf(url: string): string {
  return url.replace(/^https?:\/\/[^/]+/, "");
}

function makeMedicine(overrides: Partial<MedicationOut> = {}): MedicationOut {
  return {
    id: "med-aspirin",
    family_id: FAMILY_ID,
    member_id: MEMBER_APPA,
    document_id: null,
    name: "Aspirin 75 mg",
    dosage: "75 mg",
    frequency: "Morning, After food",
    route: "oral",
    purpose: null,
    prescriber: null,
    start_date: null,
    end_date: null,
    is_active: true,
    confirmed_by_user: true,
    ...overrides,
  };
}

function safetyResponse(overrides: Partial<MemberSafetyResponse> = {}): MemberSafetyResponse {
  return {
    family_id: FAMILY_ID,
    member_id: MEMBER_APPA,
    member_name: "Krishnamurthy R",
    overall_level: "high_risk",
    findings: [
      {
        category: "drug_interaction",
        title: "Ibuprofen with aspirin",
        description:
          "Ibuprofen may reduce the heart-protective effect of low-dose aspirin and can add stomach irritation and bleeding risk.",
        severity: "high",
        confidence: 0.9,
        evidence: null,
        citation_chunk_ids: ["kb-aspirin"],
        citations: [
          {
            chunk_id: "kb-aspirin",
            source: "Arogya Brain note",
            title: "Aspirin and NSAIDs",
            snippet: "Ibuprofen with aspirin may raise stomach bleeding risk.",
          },
        ],
        member_id: MEMBER_APPA,
        member_name: "Krishnamurthy R",
        medicine_ids: ["med-aspirin", "med-ibuprofen"],
        medicine_names: ["Aspirin 75 mg", "Ibuprofen 400 mg"],
        question: "Should I take Aspirin 75 mg and Ibuprofen 400 mg together?",
        title_ta: "இபுப்ரோஃபென் மற்றும் ஆஸ்பிரின்",
        description_ta:
          "இபுப்ரோஃபென் ஆஸ்பிரினின் இதய பாதுகாப்பு விளைவைக் குறைக்கலாம்.",
        question_ta:
          "இந்த இரண்டு மருந்துகளையும் சேர்த்து எடுத்தால் இரத்தப்போக்கு ஆபத்து பற்றி மருத்துவரிடம் கேளுங்கள்.",
      },
    ],
    active_medicine_count: 2,
    total_medicine_count: 2,
    degraded_agents: [],
    errors: [],
    unreviewed_items: [],
    review_notice: null,
    disclaimer: GUIDANCE,
    ...overrides,
  };
}

interface MockState {
  members: MemberOut[];
  medicines: MedicationOut[];
  safety: MemberSafetyResponse;
  requests: Array<{ path: string; method: string; body?: unknown }>;
}

function installMock(state: MockState) {
  apiFetchMock.mockImplementation(
    async (url: string, options?: { method?: string; body?: unknown }) => {
      const path = pathOf(url);
      const method = options?.method ?? "GET";
      state.requests.push({ path, method, body: options?.body });
      if (path === "/api/v1/families" && method === "GET") {
        return [makeFamily()];
      }
      if (path === `/api/v1/families/${FAMILY_ID}/members` && method === "GET") {
        return state.members;
      }
      if (path === MEDS_PATH && method === "GET") {
        return state.medicines;
      }
      if (path === MEDS_PATH && method === "POST") {
        const body = options?.body as {
          name: string;
          dosage?: string | null;
          frequency?: string | null;
          is_active?: boolean;
        };
        const created = makeMedicine({
          id: "med-new",
          name: body.name,
          dosage: body.dosage ?? null,
          frequency: body.frequency ?? null,
          is_active: body.is_active ?? true,
        });
        state.medicines = [...state.medicines, created];
        return created;
      }
      if (path.startsWith(`${MEDS_PATH}/`)) {
        const id = path.slice(`${MEDS_PATH}/`.length);
        if (method === "PATCH") {
          const patch = options?.body as Partial<MedicationOut>;
          state.medicines = state.medicines.map((item) =>
            item.id === id ? { ...item, ...patch } : item,
          );
          return state.medicines.find((item) => item.id === id);
        }
        if (method === "DELETE") {
          state.medicines = state.medicines.filter((item) => item.id !== id);
          return undefined;
        }
      }
      if (path === SAFETY_PATH && method === "GET") {
        return state.safety;
      }
      if (path === SAFETY_PATH && method === "POST") {
        return state.safety;
      }
      throw new Error(`No mock handler for ${method} ${path}`);
    },
  );
}

function baseState(): MockState {
  return {
    members: [makeMember()],
    medicines: [
      makeMedicine(),
      makeMedicine({ id: "med-ibuprofen", name: "Ibuprofen 400 mg", dosage: "400 mg" }),
    ],
    safety: safetyResponse(),
    requests: [],
  };
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

describe("MedicineSafetyPage", () => {
  it("shows the color-coded safety level, finding details and doctor question", async () => {
    installMock(baseState());
    renderWithProviders(<MedicineSafetyPage />, {
      route: "/medicine-safety",
      path: "/medicine-safety",
    });

    expect(await screen.findByText("High risk")).toBeInTheDocument();
    expect(screen.getAllByText("Ibuprofen with aspirin").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(
        "Ibuprofen may reduce the heart-protective effect of low-dose aspirin and can add stomach irritation and bleeding risk.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Questions to ask your doctor")).toBeInTheDocument();
    expect(
      screen.getByText("Should I take Aspirin 75 mg and Ibuprofen 400 mg together?"),
    ).toBeInTheDocument();
    expect(screen.getAllByText(GUIDANCE).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Sources (1)").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("2 active of 2").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Aspirin 75 mg")).toBeInTheDocument();
  });

  it("shows the safety text in Tamil when the language is Tamil", async () => {
    installMock(baseState());
    applyLanguage("ta");
    renderWithProviders(<MedicineSafetyPage />, {
      route: "/medicine-safety",
      path: "/medicine-safety",
    });

    expect(
      await screen.findByText("இபுப்ரோஃபென் மற்றும் ஆஸ்பிரின்"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "இந்த இரண்டு மருந்துகளையும் சேர்த்து எடுத்தால் இரத்தப்போக்கு ஆபத்து பற்றி மருத்துவரிடம் கேளுங்கள்.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("அதிக ஆபத்து")).toBeInTheDocument();
  });

  it("adds a medicine from a quick-add chip with dose and timing", async () => {
    const state = baseState();
    installMock(state);
    const user = userEvent.setup();
    renderWithProviders(<MedicineSafetyPage />, {
      route: "/medicine-safety",
      path: "/medicine-safety",
    });

    await screen.findByText("High risk");
    await user.click(screen.getByRole("button", { name: "Metformin" }));
    expect(screen.getByLabelText("Medicine name")).toHaveValue("Metformin");
    await user.type(screen.getByLabelText("Dose"), "500 mg");
    await user.click(screen.getByRole("button", { name: "+ Morning" }));
    await user.click(screen.getByRole("button", { name: "+ After food" }));
    expect(screen.getByLabelText("Frequency and timing")).toHaveValue(
      "Morning, After food",
    );
    await user.click(screen.getByRole("button", { name: "Add medicine" }));

    await waitFor(() => {
      const post = state.requests.find(
        (item) => item.method === "POST" && item.path === MEDS_PATH,
      );
      expect(post?.body).toEqual({
        name: "Metformin",
        dosage: "500 mg",
        frequency: "Morning, After food",
        is_active: true,
      });
    });
    expect(
      await screen.findByText("Medicine added. Safety check ran again."),
    ).toBeInTheDocument();
    expect((await screen.findAllByText("Metformin")).length).toBeGreaterThanOrEqual(2);
  });

  it("edits, stops, deletes a medicine and runs the safety check again", async () => {
    const state = baseState();
    installMock(state);
    const user = userEvent.setup();
    renderWithProviders(<MedicineSafetyPage />, {
      route: "/medicine-safety",
      path: "/medicine-safety",
    });

    await screen.findByText("High risk");
    const aspirinRow = screen.getByText("Aspirin 75 mg").closest("li");
    expect(aspirinRow).not.toBeNull();
    const row = within(aspirinRow as HTMLElement);

    await user.click(row.getByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Medicine name")).toHaveValue("Aspirin 75 mg");
    await user.clear(screen.getByLabelText("Dose"));
    await user.type(screen.getByLabelText("Dose"), "150 mg");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      const patch = state.requests.find(
        (item) => item.method === "PATCH" && item.path === `${MEDS_PATH}/med-aspirin`,
      );
      expect(patch?.body).toMatchObject({ name: "Aspirin 75 mg", dosage: "150 mg" });
    });

    const updatedRow = within(
      (await screen.findByText("Aspirin 75 mg")).closest("li") as HTMLElement,
    );
    await user.click(updatedRow.getByRole("button", { name: "Stop" }));
    await waitFor(() => {
      const patch = state.requests.find(
        (item) =>
          item.method === "PATCH" &&
          item.path === `${MEDS_PATH}/med-aspirin` &&
          (item.body as { is_active?: boolean }).is_active === false,
      );
      expect(patch).toBeTruthy();
    });

    await user.click(
      within(
        (await screen.findByText("Ibuprofen 400 mg")).closest("li") as HTMLElement,
      ).getByRole("button", { name: "Delete" }),
    );
    await waitFor(() => {
      expect(
        state.requests.some(
          (item) =>
            item.method === "DELETE" && item.path === `${MEDS_PATH}/med-ibuprofen`,
        ),
      ).toBe(true);
    });

    await user.click(screen.getByRole("button", { name: "Run safety check" }));
    await waitFor(() => {
      expect(
        state.requests.some(
          (item) => item.method === "POST" && item.path === SAFETY_PATH,
        ),
      ).toBe(true);
    });
  });

  it("shows the create-profile card when no family is linked", async () => {
    apiFetchMock.mockReset();
    apiFetchMock.mockImplementation(async (url: string) => {
      const path = pathOf(url);
      if (path === "/api/v1/families") {
        return [];
      }
      throw new Error(`No mock handler for ${path}`);
    });
    renderWithProviders(<MedicineSafetyPage />, {
      route: "/medicine-safety",
      path: "/medicine-safety",
    });

    expect(
      await screen.findByRole("button", { name: "Create my profile" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/seed\.sql/i)).not.toBeInTheDocument();
  });
});
