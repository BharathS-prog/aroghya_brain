import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "../lib/api";
import type { FamilyOut, MemberOut } from "../lib/types";
import { FAMILY_ID, makeFamily, makeMember, renderWithProviders } from "../test/testUtils";
import HomePage from "./HomePage";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, apiFetch: vi.fn() };
});

const apiFetchMock = vi.mocked(apiFetch);

function pathOf(url: string): string {
  return url.replace(/^https?:\/\/[^/]+/, "");
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

describe("HomePage onboarding", () => {
  it("creates a family and self member from the no-family card", async () => {
    let families: FamilyOut[] = [];
    let members: MemberOut[] = [];
    apiFetchMock.mockImplementation(async (url: string, options?: { method?: string; body?: unknown }) => {
      const path = pathOf(url);
      const method = options?.method ?? "GET";
      if (path === "/api/v1/families" && method === "GET") {
        return families;
      }
      if (path === "/api/v1/families" && method === "POST") {
        families = [makeFamily({ id: "family-new", name: "My Health", primary_language: "en" })];
        return families[0];
      }
      if (path === "/api/v1/families/family-new/members" && method === "GET") {
        return members;
      }
      if (path === "/api/v1/families/family-new/members" && method === "POST") {
        members = [makeMember({ id: "member-self", family_id: "family-new", display_name: "Me", relation: "self" })];
        return members[0];
      }
      throw new Error(`No mock handler for ${method} ${path}`);
    });

    const user = userEvent.setup();
    renderWithProviders(<HomePage />, { route: "/", path: "/" });

    const button = await screen.findByRole("button", { name: "Create my profile" });
    await user.click(button);

    expect(await screen.findByText("Me")).toBeInTheDocument();
    expect(apiFetchMock).toHaveBeenCalledWith(
      "/api/v1/families",
      expect.objectContaining({
        method: "POST",
        body: expect.objectContaining({ name: "My Health" }),
      }),
    );
    expect(apiFetchMock).toHaveBeenCalledWith(
      "/api/v1/families/family-new/members",
      expect.objectContaining({
        method: "POST",
        body: { display_name: "Me", relation: "self" },
      }),
    );
  });

  it("adds a self member when a family has no members", async () => {
    let members: MemberOut[] = [];
    apiFetchMock.mockImplementation(async (url: string, options?: { method?: string; body?: unknown }) => {
      const path = pathOf(url);
      const method = options?.method ?? "GET";
      if (path === "/api/v1/families" && method === "GET") {
        return [makeFamily()];
      }
      if (path === `/api/v1/families/${FAMILY_ID}/members` && method === "GET") {
        return members;
      }
      if (path === `/api/v1/families/${FAMILY_ID}/members` && method === "POST") {
        members = [makeMember({ display_name: "Me", relation: "self" })];
        return members[0];
      }
      throw new Error(`No mock handler for ${method} ${path}`);
    });

    const user = userEvent.setup();
    renderWithProviders(<HomePage />, { route: "/", path: "/" });

    const button = await screen.findByRole("button", { name: "+ Add family member" });
    await user.click(button);

    expect(await screen.findByText("Me")).toBeInTheDocument();
    expect(apiFetchMock).toHaveBeenCalledWith(
      `/api/v1/families/${FAMILY_ID}/members`,
      expect.objectContaining({
        method: "POST",
        body: { display_name: "Me", relation: "self" },
      }),
    );
    await waitFor(() => expect(screen.queryByRole("button", { name: "+ Add family member" })).not.toBeInTheDocument());
  });

  it("edits a member profile from the home card and shows updated details", async () => {
    let member = makeMember({ blood_group: null, allergies: [] });
    apiFetchMock.mockImplementation(
      async (url: string, options?: { method?: string; body?: unknown }) => {
        const path = pathOf(url);
        const method = options?.method ?? "GET";
        if (path === "/api/v1/families" && method === "GET") {
          return [makeFamily()];
        }
        if (path === `/api/v1/families/${FAMILY_ID}/members` && method === "GET") {
          return [member];
        }
        if (path === `/api/v1/families/${FAMILY_ID}/members/${member.id}` && method === "PATCH") {
          member = { ...member, ...(options?.body as Partial<MemberOut>) };
          return member;
        }
        if (path.includes("/trends")) {
          return {
            family_id: FAMILY_ID,
            member_id: member.id,
            member_name: member.display_name,
            age: null,
            gender: null,
            trends: [],
            not_enough_history: true,
            guidance_line: "",
            disclaimer: "",
            degraded_agents: [],
            errors: [],
          };
        }
        throw new Error(`No mock handler for ${method} ${path}`);
      },
    );

    const user = userEvent.setup();
    renderWithProviders(<HomePage />, { route: "/", path: "/" });

    await user.click(await screen.findByRole("button", { name: "Edit profile" }));
    const dialog = await screen.findByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText("Blood group"), "AB+");
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText(/AB\+/)).toBeInTheDocument();
  });

  it("does not show the old seed.sql developer hint", async () => {
    apiFetchMock.mockImplementation(async (url: string) => {
      const path = pathOf(url);
      if (path === "/api/v1/families") {
        return [];
      }
      throw new Error(`No mock handler for ${path}`);
    });

    renderWithProviders(<HomePage />, { route: "/", path: "/" });

    expect(await screen.findByRole("button", { name: "Create my profile" })).toBeInTheDocument();
    expect(screen.queryByText(/seed\.sql/i)).not.toBeInTheDocument();
  });
});
