import { expect, test, type Page, type Route } from "@playwright/test";

const FAMILY_ID = "f0000000-0000-4000-8000-000000000001";
const MEMBER_APPA = "a0000000-0000-4000-8000-000000000001";
const MEMBER_AMMA = "a0000000-0000-4000-8000-000000000002";
const USER_ID = "d0000000-0000-4000-8000-000000000001";

const TINY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
  "base64",
);

const FAMILY = {
  id: FAMILY_ID,
  name: "The Krishnamurthy Family",
  primary_language: "ta",
  created_by: USER_ID,
  role: "owner",
};

const MEMBERS = [
  {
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
  },
  {
    id: MEMBER_AMMA,
    family_id: FAMILY_ID,
    user_id: null,
    display_name: "Lakshmi K",
    nickname: "Amma",
    relation: "mother",
    date_of_birth: "1972-08-25",
    gender: "female",
    blood_group: "O+",
    height_cm: 156,
    weight_kg: 66,
    conditions: ["hypothyroidism"],
    allergies: [],
    family_history: [],
    preferred_language: "ta",
    emergency_contact_name: "Krishnamurthy R (husband)",
    emergency_contact_phone: "+91-9000000001",
  },
];

const APPLA_TRENDS = {
  family_id: FAMILY_ID,
  member_id: MEMBER_APPA,
  member_name: "Krishnamurthy R",
  age: 58,
  gender: "male",
  trends: [
    {
      member_id: MEMBER_APPA,
      test_name: "HbA1c",
      test_code: "HBA1C",
      unit: "%",
      direction: "rising",
      point_count: 4,
      confirmed_count: 3,
      unconfirmed_count: 1,
      points: [
        {
          lab_result_id: "lab-h1",
          document_id: "doc-h1",
          measured_at: "2026-02-14",
          value: 5.9,
          unit: "%",
          flag: "borderline",
          confirmed_by_user: true,
        },
        {
          lab_result_id: "lab-h2",
          document_id: "doc-h2",
          measured_at: "2026-05-16",
          value: 6.4,
          unit: "%",
          flag: "borderline",
          confirmed_by_user: true,
        },
        {
          lab_result_id: "lab-h3",
          document_id: "doc-h3",
          measured_at: "2026-08-17",
          value: 6.9,
          unit: "%",
          flag: "high",
          confirmed_by_user: true,
        },
        {
          lab_result_id: "lab-h4",
          document_id: "doc-upload-1",
          measured_at: "2026-11-18",
          value: 6.1,
          unit: "%",
          flag: "borderline",
          confirmed_by_user: true,
        },
      ],
      first_value: 5.9,
      latest_value: 6.1,
      total_change: 0.2,
      rate_per_month: 0.03,
      latest_flag: "borderline",
      risk_flag: "already_high_and_rising",
      risk_label: "Already high and rising",
      explanation:
        "HbA1c results are rising over time. This is worth discussing with your doctor.",
      normal_low: 4,
      normal_high: 5.6,
      borderline_low: null,
      borderline_high: 6.4,
      critical_low: null,
      critical_high: 9,
    },
  ],
  not_enough_history: false,
  guidance_line: "This is guidance, not a diagnosis. Please talk to your doctor.",
  disclaimer: "This is guidance, not a diagnosis. Please talk to your doctor.",
  degraded_agents: [],
  errors: [],
};

const AMMA_TRENDS = {
  ...APPLA_TRENDS,
  member_id: MEMBER_AMMA,
  member_name: "Lakshmi K",
  trends: [],
  not_enough_history: true,
};

const GUIDANCE = "This is guidance, not a diagnosis. Please talk to your doctor.";

function documentRow(status: string) {
  return {
    id: "doc-upload-1",
    family_id: FAMILY_ID,
    member_id: MEMBER_APPA,
    doc_type: "lab_report",
    title: "report.png",
    doc_date: "2026-11-18",
    language: "en",
    status,
    source_file_path: `${FAMILY_ID}/${MEMBER_APPA}/doc-upload-1.png`,
    file_name: "report.png",
    mime_type: "image/png",
    file_size_bytes: 120,
    ocr_text: "HbA1c 7.2 % HIGH",
    ocr_confidence: 0.55,
    summary_en: null,
    summary_ta: null,
    created_at: null,
    updated_at: null,
  };
}

function extractionState(confirmed: boolean, status: string, value: number, dosage: string) {
  return {
    document: documentRow(status),
    lab_results: [
      {
        id: "lab-up-1",
        family_id: FAMILY_ID,
        member_id: MEMBER_APPA,
        document_id: "doc-upload-1",
        test_name: "HbA1c",
        test_code: "HBA1C",
        value_numeric: value,
        value_text: null,
        unit: "%",
        reference_low: 4,
        reference_high: 5.6,
        reference_text: "4.0 - 5.6",
        flag: value > 6.4 ? "high" : "borderline",
        measured_at: "2026-11-18",
        confirmed_by_user: confirmed,
      },
    ],
    medications: [
      {
        id: "med-up-1",
        family_id: FAMILY_ID,
        member_id: MEMBER_APPA,
        document_id: "doc-upload-1",
        name: "Metformin",
        dosage,
        frequency: "Twice daily after food",
        route: "oral",
        purpose: "Type 2 diabetes",
        prescriber: "Dr. S. Ramesh",
        start_date: null,
        end_date: null,
        is_active: true,
        confirmed_by_user: confirmed,
      },
    ],
    all_confirmed: confirmed,
  };
}

async function mockBackend(page: Page, captured: { patch: Record<string, unknown> | null }) {
  let confirmed = false;
  let value = 7.2;
  let dosage = "500 mg";
  let status = "uploaded";

  await page.route("**/auth/v1/token**", async (route: Route) => {
    if (route.request().method() !== "POST") {
      await route.continue();
      return;
    }
    const now = Math.floor(Date.now() / 1000);
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        access_token: "mock-access-token",
        token_type: "bearer",
        expires_in: 3600,
        expires_at: now + 3600,
        refresh_token: "mock-refresh-token",
        user: {
          id: USER_ID,
          aud: "authenticated",
          role: "authenticated",
          email: "demo@arogyabrain.local",
          email_confirmed_at: "2026-01-01T00:00:00Z",
          app_metadata: { provider: "email", providers: ["email"] },
          user_metadata: { name: "Arjun (demo)" },
          created_at: "2026-01-01T00:00:00Z",
        },
      }),
    });
  });

  await page.route("**/auth/v1/user**", async (route: Route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: USER_ID,
        aud: "authenticated",
        role: "authenticated",
        email: "demo@arogyabrain.local",
        app_metadata: { provider: "email", providers: ["email"] },
        user_metadata: {},
      }),
    });
  });

  await page.route("http://127.0.0.1:8001/api/v1/**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    const json = (statusCode: number, body: unknown) =>
      route.fulfill({
        status: statusCode,
        contentType: "application/json",
        body: JSON.stringify(body),
      });

    if (method === "GET" && path === "/api/v1/families") {
      await json(200, [FAMILY]);
      return;
    }
    if (method === "GET" && path === `/api/v1/families/${FAMILY_ID}/members`) {
      await json(200, MEMBERS);
      return;
    }
    if (method === "GET" && path === `/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}`) {
      await json(200, MEMBERS[0]);
      return;
    }
    if (method === "GET" && path === `/api/v1/families/${FAMILY_ID}/members/${MEMBER_APPA}/trends`) {
      await json(200, APPLA_TRENDS);
      return;
    }
    if (method === "GET" && path === `/api/v1/families/${FAMILY_ID}/members/${MEMBER_AMMA}/trends`) {
      await json(200, AMMA_TRENDS);
      return;
    }
    if (method === "POST" && path === "/api/v1/documents/upload") {
      status = "uploaded";
      await json(202, documentRow("processing"));
      return;
    }
    if (method === "GET" && path === "/api/v1/documents/doc-upload-1") {
      await json(200, documentRow(status));
      return;
    }
    if (method === "GET" && path === "/api/v1/documents/doc-upload-1/signed-url") {
      await json(200, {
        url: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
        expires_in: 3600,
      });
      return;
    }
    if (method === "GET" && path === "/api/v1/documents/doc-upload-1/extraction") {
      await json(200, extractionState(confirmed, confirmed ? "reviewed" : status, value, dosage));
      return;
    }
    if (method === "PATCH" && path === "/api/v1/documents/doc-upload-1/extraction") {
      const body = request.postDataJSON() as {
        confirm?: boolean;
        lab_results?: Array<{ id: string; value_numeric?: number | null }>;
        medications?: Array<{ id: string; dosage?: string | null }>;
      };
      captured.patch = body;
      if (body.lab_results && body.lab_results.length > 0) {
        const nextValue = body.lab_results[0].value_numeric;
        if (typeof nextValue === "number") {
          value = nextValue;
        }
      }
      if (body.medications && body.medications.length > 0) {
        const nextDosage = body.medications[0].dosage;
        if (typeof nextDosage === "string") {
          dosage = nextDosage;
        }
      }
      confirmed = Boolean(body.confirm);
      status = confirmed ? "reviewed" : status;
      const state = extractionState(confirmed, status, value, dosage);
      await json(200, {
        ...state,
        updated_lab_results: body.lab_results?.length ?? 0,
        updated_medications: body.medications?.length ?? 0,
        confirmed,
      });
      return;
    }
    if (method === "GET" && path === `/api/v1/families/${FAMILY_ID}/medicine-safety`) {
      await json(200, {
        family_id: FAMILY_ID,
        findings: [],
        interaction_matrix: [],
        cost_savings: [],
        total_potential_saving_approx_inr: 0,
        prices_approximate: true,
        price_note: "All prices are approximate.",
        degraded_agents: [],
        errors: [],
        disclaimer: GUIDANCE,
      });
      return;
    }
    await json(404, {
      error: { code: "NOT_FOUND", message: `No mock for ${method} ${path}`, details: null },
      request_id: "mock",
    });
  });
}

test("login, upload a sample, confirm values and view a trend on a phone-size screen", async ({
  page,
}) => {
  const captured: { patch: Record<string, unknown> | null } = { patch: null };
  await mockBackend(page, captured);

  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Sign in to Arogya Brain" })).toBeVisible();

  await page.getByLabel("Email").fill("demo@arogyabrain.local");
  await page.getByLabel("Password").fill("ChangeMe-Demo1!");
  await page.locator('button[type="submit"]').click();

  // Consent screen appears once per session.
  await expect(page).toHaveURL(/\/consent$/);
  await expect(page.getByRole("heading", { name: "Before you continue" })).toBeVisible();
  await page.getByRole("button", { name: "I understand and agree" }).click();

  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText("The Krishnamurthy Family")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Appa" })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
  ).toBe(true);

  // Upload
  await page.getByRole("link", { name: "Upload", exact: true }).click();
  await expect(page).toHaveURL(/\/upload$/);
  await page.locator('input[type="file"]').first().setInputFiles({
    name: "report.png",
    mimeType: "image/png",
    buffer: TINY_PNG,
  });
  await page.getByRole("button", { name: "Upload a report" }).click();
  await expect(page.getByRole("link", { name: "Review and confirm values" })).toBeVisible();
  await page.getByRole("link", { name: "Review and confirm values" }).click();

  // Review and confirm
  await expect(page).toHaveURL(/\/documents\/doc-upload-1\/review$/);
  await expect(
    page.getByRole("heading", { name: "Review and confirm extracted values" }),
  ).toBeVisible();
  await expect(page.getByText(/OCR confidence is low/i)).toBeVisible();
  const valueInput = page.getByLabel("Value", { exact: true });
  await expect(valueInput).toHaveValue("7.2");
  await valueInput.fill("6.1");
  const dosageInput = page.getByLabel("Dosage", { exact: true });
  await dosageInput.fill("1000 mg");
  await page.getByRole("button", { name: "Confirm all values" }).click();
  await expect(
    page.getByText("All extracted values for this report are confirmed."),
  ).toBeVisible();
  expect(captured.patch?.confirm).toBe(true);
  expect(
    (captured.patch?.lab_results as Array<Record<string, unknown>>)[0]?.value_numeric,
  ).toBe(6.1);
  expect(
    (captured.patch?.medications as Array<Record<string, unknown>>)[0]?.dosage,
  ).toBe("1000 mg");
  await page.getByRole("link", { name: "View trends" }).click();

  // Trends
  await expect(page).toHaveURL(new RegExp(`/members/${MEMBER_APPA}/trends$`));
  await expect(page.getByRole("heading", { name: /Lab trends/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "HbA1c" })).toBeVisible();
  await expect(page.getByText("▲Rising", { exact: true })).toBeVisible();
  await expect(page.getByText("Already high and rising")).toBeVisible();
  await expect(page.getByRole("main").getByText(GUIDANCE)).toBeVisible();
  await expect(page.locator(".recharts-surface")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
  ).toBe(true);
});
