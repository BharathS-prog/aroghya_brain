import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "../lib/api";
import type { MemberOut } from "../lib/types";
import {
  FAMILY_ID,
  MEMBER_APPA,
  makeFamily,
  makeMember,
  renderWithProviders,
} from "../test/testUtils";
import MemberPage from "./MemberPage";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, apiFetch: vi.fn() };
});

const apiFetchMock = vi.mocked(apiFetch);

function pathOf(url: string): string {
  return url.replace(/^https?:\/\/[^/]+/, "");
}

function emptyProfileMember(overrides: Partial<MemberOut> = {}): MemberOut {
  return makeMember({
    nickname: null,
    gender: null,
    blood_group: null,
    conditions: [],
    allergies: [],
    preferred_language: "en",
    emergency_contact_name: null,
    emergency_contact_phone: null,
    ...overrides,
  });
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

describe("MemberPage profile edit", () => {
  it("opens a prefilled modal, saves via PATCH and updates the page", async () => {
    let member = emptyProfileMember();
    const requests: Array<{ path: string; method: string; body?: unknown }> = [];
    apiFetchMock.mockImplementation(
      async (url: string, options?: { method?: string; body?: unknown }) => {
        const path = pathOf(url);
        const method = options?.method ?? "GET";
        requests.push({ path, method, body: options?.body });
        if (path === "/api/v1/families" && method === "GET") {
          return [makeFamily()];
        }
        if (path === `/api/v1/families/${FAMILY_ID}/members` && method === "GET") {
          return [member];
        }
        if (path === `/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}`) {
          if (method === "PATCH") {
            const patch = options?.body as Partial<MemberOut>;
            member = { ...member, ...patch };
            return member;
          }
          return member;
        }
        if (
          path ===
          `/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}/documents`
        ) {
          return [];
        }
        throw new Error(`No mock handler for ${method} ${path}`);
      },
    );

    const user = userEvent.setup();
    renderWithProviders(<MemberPage />, {
      route: `/members/${MEMBER_APPA}`,
      path: "/members/:memberId",
    });

    expect((await screen.findAllByText("Not recorded")).length).toBeGreaterThanOrEqual(1);
    await user.click(screen.getByRole("button", { name: "Edit profile" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText("Full name")).toHaveValue("Krishnamurthy R");

    await user.selectOptions(within(dialog).getByLabelText("Blood group"), "O-");
    await user.selectOptions(within(dialog).getByLabelText("Gender"), "male");
    await user.type(within(dialog).getByLabelText("Chronic conditions"), "Asthma");
    await user.click(within(dialog).getAllByRole("button", { name: "Add" })[0]);
    await user.type(within(dialog).getByLabelText("Allergies"), "Sulfa drugs");
    await user.click(within(dialog).getAllByRole("button", { name: "Add" })[1]);
    await user.type(
      within(dialog).getByLabelText("Emergency contact name"),
      "Ravi",
    );
    await user.type(
      within(dialog).getByLabelText("Emergency contact phone"),
      "9876543210",
    );
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const patch = requests.find((item) => item.method === "PATCH");
    expect(patch?.path).toBe(`/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}`);
    expect(patch?.body).toMatchObject({
      display_name: "Krishnamurthy R",
      blood_group: "O-",
      gender: "male",
      conditions: ["Asthma"],
      allergies: ["Sulfa drugs"],
      emergency_contact_name: "Ravi",
      emergency_contact_phone: "9876543210",
    });

    expect(await screen.findByText("O-")).toBeInTheDocument();
    expect(screen.queryByText("Not recorded")).not.toBeInTheDocument();
    expect(screen.getByText("Asthma")).toBeInTheDocument();
    expect(screen.getByText("Sulfa Drugs")).toBeInTheDocument();
    expect(screen.getByText("Ravi · 9876543210")).toBeInTheDocument();
  });

  it("validates a bad phone number before saving", async () => {
    const member = emptyProfileMember();
    apiFetchMock.mockImplementation(async (url: string, options?: { method?: string }) => {
      const path = pathOf(url);
      const method = options?.method ?? "GET";
      if (path === "/api/v1/families" && method === "GET") {
        return [makeFamily()];
      }
      if (path === `/api/v1/families/${FAMILY_ID}/members` && method === "GET") {
        return [member];
      }
      if (path === `/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}`) {
        return member;
      }
      if (
        path ===
        `/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}/documents`
      ) {
        return [];
      }
      throw new Error(`No mock handler for ${method} ${path}`);
    });

    const user = userEvent.setup();
    renderWithProviders(<MemberPage />, {
      route: `/members/${MEMBER_APPA}`,
      path: "/members/:memberId",
    });
    await user.click(await screen.findByRole("button", { name: "Edit profile" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(
      within(dialog).getByLabelText("Emergency contact phone"),
      "abc",
    );
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));

    expect(
      await within(dialog).findByText("Enter a valid phone number with 7 to 15 digits."),
    ).toBeInTheDocument();
    expect(
      apiFetchMock.mock.calls.some(
        ([, options]) => (options as { method?: string } | undefined)?.method === "PATCH",
      ),
    ).toBe(false);
  });
});
