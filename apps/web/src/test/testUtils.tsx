import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, type RenderOptions } from "@testing-library/react";
import type { ReactElement, ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

import type { FamilyOut, MemberOut } from "../lib/types";

export const FAMILY_ID = "f0000000-0000-4000-8000-000000000001";
export const MEMBER_APPA = "a0000000-0000-4000-8000-000000000001";

export function makeFamily(overrides: Partial<FamilyOut> = {}): FamilyOut {
  return {
    id: FAMILY_ID,
    name: "The Krishnamurthy Family",
    primary_language: "ta",
    created_by: "d0000000-0000-4000-8000-000000000001",
    role: "owner",
    ...overrides,
  };
}

export function makeMember(overrides: Partial<MemberOut> = {}): MemberOut {
  return {
    id: MEMBER_APPA,
    family_id: FAMILY_ID,
    user_id: null,
    display_name: "Krishnamurthy R",
    nickname: "Appa",
    relation: "father",
    date_of_birth: "1968-03-12",
    gender: "male",
    blood_group: "B+",
    height_cm: 168,
    weight_kg: 78.5,
    conditions: ["type_2_diabetes", "hypertension"],
    allergies: ["penicillin"],
    family_history: [],
    preferred_language: "ta",
    emergency_contact_name: "Lakshmi K (wife)",
    emergency_contact_phone: "+91-9000000002",
    ...overrides,
  };
}

export function renderWithProviders(
  element: ReactElement,
  options: { route?: string; path?: string } = {},
) {
  const route = options.route ?? "/";
  const path = options.path ?? "*";
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[route]}>
          <Routes>
            <Route path={path} element={children} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );
  }
  return { queryClient, ...render(element, { wrapper: Wrapper } as RenderOptions) };
}

export function mockApiFetch(
  apiFetch: ReturnType<typeof vi.fn>,
  handlers: Array<[(url: string, options?: unknown) => boolean, (url: string, options?: unknown) => unknown]>,
) {
  apiFetch.mockImplementation(async (url: string, options?: unknown) => {
    for (const [matches, handler] of handlers) {
      if (matches(url, options)) {
        return handler(url, options);
      }
    }
    throw new Error(`No mock handler for ${url}`);
  });
}
