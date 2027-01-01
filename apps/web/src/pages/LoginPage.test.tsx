import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithProviders } from "../test/testUtils";
import LoginPage from "./LoginPage";

const { apiFetchMock, signInMock } = vi.hoisted(() => ({
  apiFetchMock: vi.fn(),
  signInMock: vi.fn(),
}));

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    status: "ready",
    user: null,
    session: null,
    signIn: signInMock,
    signOut: vi.fn(),
  }),
}));

vi.mock("../lib/supabase", () => ({
  isSupabaseConfigured: true,
}));

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return { ...actual, apiFetch: apiFetchMock };
});

function mockHealth(smsRequired: boolean) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ sms_otp_required: smsRequired }),
    }),
  );
}

function mockSignupApi(smsRequired: boolean) {
  apiFetchMock.mockImplementation(async (path: string) => {
    if (path === "/api/v1/signup/otp/request") {
      return {
        signup_id: "signup-1",
        sent: true,
        expires_at: "2027-01-01T00:10:00+00:00",
        email: "user@example.com",
        phone: "+919876543210",
        sms_required: smsRequired,
        resend_after_seconds: 60,
      };
    }
    if (path === "/api/v1/signup/otp/verify") {
      return {
        created: true,
        email: "user@example.com",
        phone: "+919876543210",
        needs_sign_in: true,
      };
    }
    throw new Error(`Unexpected API call: ${path}`);
  });
}

async function fillSignupDetails(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Email"), "user@example.com");
  await user.type(screen.getByLabelText("Mobile number"), "98765 43210");
  await user.type(screen.getByLabelText("Password"), "StrongPass#2026");
  await user.click(screen.getByRole("button", { name: "Send verification code" }));
}

beforeEach(() => {
  apiFetchMock.mockReset();
  signInMock.mockReset();
  signInMock.mockResolvedValue(undefined);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("LoginPage sign-up OTP", () => {
  it("asks only for the email code when SMS OTP is off", async () => {
    mockHealth(false);
    mockSignupApi(false);
    const user = userEvent.setup();

    renderWithProviders(<LoginPage />, { route: "/login", path: "/login" });
    await user.click(screen.getByRole("button", { name: "Sign up" }));
    expect(
      await screen.findByText("We use this number for your account. No SMS code is sent."),
    ).toBeInTheDocument();

    await fillSignupDetails(user);

    const emailCode = await screen.findByLabelText("Email code");
    expect(screen.queryByLabelText("Mobile code")).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "We sent a 6-digit email code to user@example.com. Enter the code below.",
      ),
    ).toBeInTheDocument();

    await user.type(emailCode, "123456");
    await user.click(screen.getByRole("button", { name: "Verify and create account" }));

    await waitFor(() => expect(signInMock).toHaveBeenCalledWith("user@example.com", "StrongPass#2026"));
    const verifyCall = apiFetchMock.mock.calls.find(
      ([path]) => path === "/api/v1/signup/otp/verify",
    );
    expect(verifyCall?.[1]).toMatchObject({
      method: "POST",
      body: {
        signup_id: "signup-1",
        email_code: "123456",
        phone_code: "",
        password: "StrongPass#2026",
      },
    });
  });

  it("asks for both the email code and mobile code when SMS OTP is on", async () => {
    mockHealth(true);
    mockSignupApi(true);
    const user = userEvent.setup();

    renderWithProviders(<LoginPage />, { route: "/login", path: "/login" });
    await user.click(screen.getByRole("button", { name: "Sign up" }));
    expect(
      await screen.findByText("We send a 6-digit code by SMS to this number."),
    ).toBeInTheDocument();

    await fillSignupDetails(user);

    const emailCode = await screen.findByLabelText("Email code");
    const phoneCode = screen.getByLabelText("Mobile code");
    expect(
      screen.getByText(
        "We sent a 6-digit email code to user@example.com and a 6-digit SMS code to +919876543210. Enter both codes below.",
      ),
    ).toBeInTheDocument();

    await user.type(emailCode, "123456");
    await user.type(phoneCode, "654321");
    await user.click(screen.getByRole("button", { name: "Verify and create account" }));

    await waitFor(() => expect(signInMock).toHaveBeenCalledWith("user@example.com", "StrongPass#2026"));
    const verifyCall = apiFetchMock.mock.calls.find(
      ([path]) => path === "/api/v1/signup/otp/verify",
    );
    expect(verifyCall?.[1]).toMatchObject({
      method: "POST",
      body: {
        signup_id: "signup-1",
        email_code: "123456",
        phone_code: "654321",
        password: "StrongPass#2026",
      },
    });
  });
});
