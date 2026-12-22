import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "../lib/api";
import type { TrendsResponse } from "../lib/types";
import {
  FAMILY_ID,
  MEMBER_APPA,
  makeFamily,
  makeMember,
  mockApiFetch,
  renderWithProviders,
} from "../test/testUtils";
import TrendsPage from "./TrendsPage";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, apiFetch: vi.fn() };
});

const apiFetchMock = vi.mocked(apiFetch);
const GUIDANCE = "This is guidance, not a diagnosis. Please talk to your doctor.";

function trendsResponse(trends: TrendsResponse["trends"]): TrendsResponse {
  return {
    family_id: FAMILY_ID,
    member_id: MEMBER_APPA,
    member_name: "Krishnamurthy R",
    age: 58,
    gender: "male",
    trends,
    not_enough_history: trends.every((item) => item.direction === "not_enough_history"),
    guidance_line: GUIDANCE,
    disclaimer: GUIDANCE,
    degraded_agents: [],
    errors: [],
  };
}

function mockTrends(data: TrendsResponse) {
  mockApiFetch(apiFetchMock, [
    [(url) => url.endsWith("/families"), () => [makeFamily()]],
    [(url) => url.endsWith(`/members/${MEMBER_APPA}/trends`), () => data],
    [(url) => url.endsWith(`/members/${MEMBER_APPA}`), () => makeMember()],
  ]);
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

describe("TrendsPage", () => {
  it("shows the not enough history state with fewer than 3 points", async () => {
    mockTrends(
      trendsResponse([
        {
          member_id: MEMBER_APPA,
          test_name: "HbA1c",
          test_code: "HBA1C",
          unit: "%",
          direction: "not_enough_history",
          point_count: 1,
          confirmed_count: 0,
          unconfirmed_count: 1,
          points: [
            {
              lab_result_id: "lab-1",
              document_id: "doc-1",
              measured_at: "2026-11-18",
              value: 7.8,
              unit: "%",
              flag: "high",
              confirmed_by_user: false,
            },
          ],
          first_value: 7.8,
          latest_value: 7.8,
          total_change: 0,
          rate_per_month: 0,
          latest_flag: "high",
          risk_flag: "none",
          risk_label: "No clear risk flag",
          explanation: "",
          normal_low: 4,
          normal_high: 5.6,
          borderline_low: null,
          borderline_high: 6.4,
          critical_low: null,
          critical_high: 9,
        },
      ]),
    );

    renderWithProviders(<TrendsPage />, {
      route: `/members/${MEMBER_APPA}/trends`,
      path: "/members/:memberId/trends",
    });

    expect((await screen.findAllByText("Not enough history")).length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText("At least 3 results for a test are needed to show a trend."),
    ).toBeInTheDocument();
    expect(screen.getByText(GUIDANCE)).toBeInTheDocument();
  });

  it("shows direction, risk flag, data and the guidance line for a rising trend", async () => {
    mockTrends(
      trendsResponse([
        {
          member_id: MEMBER_APPA,
          test_name: "HbA1c",
          test_code: "HBA1C",
          unit: "%",
          direction: "rising",
          point_count: 3,
          confirmed_count: 2,
          unconfirmed_count: 1,
          points: [
            {
              lab_result_id: "lab-1",
              document_id: "doc-1",
              measured_at: "2026-02-14",
              value: 5.6,
              unit: "%",
              flag: "normal",
              confirmed_by_user: true,
            },
            {
              lab_result_id: "lab-2",
              document_id: "doc-2",
              measured_at: "2026-05-16",
              value: 5.9,
              unit: "%",
              flag: "borderline",
              confirmed_by_user: true,
            },
            {
              lab_result_id: "lab-3",
              document_id: "doc-3",
              measured_at: "2026-08-17",
              value: 6.2,
              unit: "%",
              flag: "borderline",
              confirmed_by_user: false,
            },
          ],
          first_value: 5.6,
          latest_value: 6.2,
          total_change: 0.6,
          rate_per_month: 0.1,
          latest_flag: "borderline",
          risk_flag: "moving_toward_borderline_high",
          risk_label: "Moving toward borderline high",
          explanation:
            "HbA1c results are rising over time (from 5.6 to 6.2 %). This is worth discussing with your doctor.",
          normal_low: 4,
          normal_high: 5.6,
          borderline_low: null,
          borderline_high: 6.4,
          critical_low: null,
          critical_high: 9,
        },
      ]),
    );

    renderWithProviders(<TrendsPage />, {
      route: `/members/${MEMBER_APPA}/trends`,
      path: "/members/:memberId/trends",
    });

    expect(await screen.findByText("Rising")).toBeInTheDocument();
    expect(screen.getByText("Moving toward borderline high")).toBeInTheDocument();
    expect(screen.getByText(GUIDANCE)).toBeInTheDocument();
    expect(screen.getByText(/worth discussing with your doctor/i)).toBeInTheDocument();
    expect(screen.queryByText("Not enough history")).not.toBeInTheDocument();
    expect(screen.getByText("Show data table")).toBeInTheDocument();
  });

  it("shows an empty state when the member has no trends", async () => {
    mockTrends(trendsResponse([]));
    renderWithProviders(<TrendsPage />, {
      route: `/members/${MEMBER_APPA}/trends`,
      path: "/members/:memberId/trends",
    });
    expect(await screen.findByText("No lab results for this member yet.")).toBeInTheDocument();
  });

  it("shows the clinical review notice when an item is unreviewed", async () => {
    mockTrends({
      ...trendsResponse([]),
      unreviewed_items: ["HbA1c"],
      review_notice: "Some clinical guidance items have not been reviewed.",
    });
    renderWithProviders(<TrendsPage />, {
      route: `/members/${MEMBER_APPA}/trends`,
      path: "/members/:memberId/trends",
    });
    const notice = await screen.findByRole("note");
    expect(notice).toHaveTextContent(/have not been reviewed by a clinician yet/i);
    expect(notice).toHaveTextContent("(1)");
  });
});
