import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";

import { AuthProvider, hasConsent, useAuth } from "./auth/AuthContext";
import Layout from "./components/Layout";
import { LoadingState } from "./components/ui";
import CarePlanPage from "./pages/CarePlanPage";
import ConsentPage from "./pages/ConsentPage";
import EmergencyPage from "./pages/EmergencyPage";
import HomePage from "./pages/HomePage";
import LoginPage from "./pages/LoginPage";
import MedicineSafetyPage from "./pages/MedicineSafetyPage";
import MemberPage from "./pages/MemberPage";
import ReviewPage from "./pages/ReviewPage";
import SettingsPage from "./pages/SettingsPage";
import TrendsPage from "./pages/TrendsPage";
import UploadPage from "./pages/UploadPage";

function ProtectedShell() {
  const { status, user } = useAuth();
  const location = useLocation();
  if (status === "loading") {
    return (
      <div className="mx-auto max-w-5xl px-4 py-8">
        <LoadingState />
      </div>
    );
  }
  if (status !== "ready" || !user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  if (!hasConsent(user.id)) {
    return <Navigate to="/consent" replace />;
  }
  return <Layout />;
}

export default function App() {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: 1,
            refetchOnWindowFocus: false,
            staleTime: 10_000,
          },
        },
      }),
  );

  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/consent" element={<ConsentPage />} />
            <Route element={<ProtectedShell />}>
              <Route path="/" element={<HomePage />} />
              <Route path="/upload" element={<UploadPage />} />
              <Route path="/members/:memberId" element={<MemberPage />} />
              <Route path="/members/:memberId/trends" element={<TrendsPage />} />
              <Route path="/members/:memberId/care-plan" element={<CarePlanPage />} />
              <Route path="/members/:memberId/emergency" element={<EmergencyPage />} />
              <Route path="/documents/:documentId/review" element={<ReviewPage />} />
              <Route path="/medicine-safety" element={<MedicineSafetyPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export function PageOutlet() {
  return <Outlet />;
}
