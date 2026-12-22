import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { applyLanguage, currentLanguage } from "../i18n";

const NAV_ITEMS = [
  { to: "/", key: "nav.home", end: true },
  { to: "/upload", key: "nav.upload", end: false },
  { to: "/medicine-safety", key: "nav.safety", end: false },
  { to: "/plans", key: "nav.plans", end: false },
  { to: "/settings", key: "nav.settings", end: false },
];

export default function Layout() {
  const { t } = useTranslation();
  const { signOut } = useAuth();
  const navigate = useNavigate();
  const language = currentLanguage();

  const changeLanguage = (next: "en" | "ta") => {
    applyLanguage(next);
  };

  const handleSignOut = async () => {
    await signOut();
    navigate("/login", { replace: true });
  };

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `rounded-lg px-2.5 py-1.5 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 ${
      isActive
        ? "bg-arogya-100 text-arogya-900"
        : "text-slate-700 hover:bg-slate-100 hover:text-slate-900"
    }`;

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-col gap-2 px-3 py-3 sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <NavLink
              to="/"
              className="rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600"
            >
              <p className="text-xs font-semibold uppercase tracking-widest text-arogya-700">
                {t("app.name")}
              </p>
              <p className="text-base font-bold leading-tight text-slate-900 sm:text-lg">
                {t("app.tagline")}
              </p>
            </NavLink>
            <div className="flex items-center gap-2">
              <div
                role="group"
                aria-label={t("nav.language")}
                className="flex rounded-lg border border-slate-300 bg-white p-0.5"
              >
                <button
                  type="button"
                  onClick={() => changeLanguage("en")}
                  aria-pressed={language === "en"}
                  className={`rounded-md px-2 py-1 text-xs font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 ${
                    language === "en" ? "bg-arogya-700 text-white" : "text-slate-700"
                  }`}
                >
                  EN
                </button>
                <button
                  type="button"
                  onClick={() => changeLanguage("ta")}
                  aria-pressed={language === "ta"}
                  lang="ta"
                  className={`rounded-md px-2 py-1 text-xs font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-arogya-600 ${
                    language === "ta" ? "bg-arogya-700 text-white" : "text-slate-700"
                  }`}
                >
                  தமிழ்
                </button>
              </div>
              <button
                type="button"
                onClick={() => void handleSignOut()}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
              >
                {t("nav.signOut")}
              </button>
            </div>
          </div>
          <nav aria-label="Main" className="flex flex-wrap gap-1">
            {NAV_ITEMS.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end} className={linkClass}>
                {t(item.key)}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl px-3 py-5 sm:px-6">
        <Outlet />
      </main>

      <footer className="mt-6 border-t border-slate-200 bg-white">
        <div className="mx-auto max-w-5xl px-3 py-4 text-xs text-slate-600 sm:px-6">
          <p>{t("common.notAffordable")}</p>
          <p className="mt-1">{t("common.guidance")}</p>
          <p className="mt-1">{t("common.emergencyNumbers")}</p>
          <div className="mt-2 flex flex-wrap gap-3">
            <Link to="/support" className="font-medium text-arogya-800 hover:underline">
              {t("support.contactButton")}
            </Link>
            <Link to="/support?report=wrong" className="font-medium text-arogya-800 hover:underline">
              {t("support.reportButton")}
            </Link>
            <Link to="/status" className="font-medium text-arogya-800 hover:underline">
              {t("support.statusLink")}
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
