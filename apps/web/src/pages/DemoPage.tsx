import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { DEMO_FAMILY_NAME, DEMO_MEMBERS, getAge } from "../data/demoFamily";
import type { DemoMember } from "../data/demoFamily";

const SAMPLE_VALUES = [
  { member: "Appa", test: "HbA1c", value: "7.8 %", range: "4.0 – 5.6", flag: "high" },
  { member: "Amma", test: "TSH", value: "8.6 mIU/L", range: "0.4 – 4.0", flag: "high" },
  { member: "Paatti", test: "LDL cholesterol", value: "3.9 mmol/L", range: "< 3.0", flag: "high" },
];

export default function DemoPage() {
  const { t } = useTranslation();
  return (
    <main className="mx-auto min-h-screen w-full max-w-4xl px-4 py-8">
      <p className="text-xs font-semibold uppercase tracking-widest text-arogya-700">
        {t("app.name")}
      </p>
      <h1 className="mt-1 text-xl font-bold text-slate-900">{t("demo.title")}</h1>
      <p className="mt-1 text-sm text-slate-700">{t("demo.subtitle")}</p>
      <p role="note" className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        {t("demo.synthetic")}
      </p>

      <section className="mt-5 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900">{DEMO_FAMILY_NAME}</h2>
        <ul className="mt-3 grid gap-3 sm:grid-cols-2">
          {DEMO_MEMBERS.map((member: DemoMember) => (
            <li key={member.id} className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm">
              <p className="font-semibold text-slate-900">
                {member.nickname} · {member.relation}
              </p>
              <p className="text-xs text-slate-600">
                {member.fullName} · {t("demo.age")} {getAge(member.dateOfBirth)}
              </p>
              <p className="mt-1 text-xs text-slate-700">
                {t("demo.conditions")}: {member.conditions.join(", ")}
              </p>
            </li>
          ))}
        </ul>
      </section>

      <section className="mt-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900">{t("demo.sampleValues")}</h2>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="py-1 pr-3">{t("demo.member")}</th>
                <th className="py-1 pr-3">{t("demo.test")}</th>
                <th className="py-1 pr-3">{t("demo.value")}</th>
                <th className="py-1 pr-3">{t("demo.range")}</th>
                <th className="py-1">{t("demo.flag")}</th>
              </tr>
            </thead>
            <tbody>
              {SAMPLE_VALUES.map((row) => (
                <tr key={row.test} className="border-t border-slate-100">
                  <td className="py-1.5 pr-3">{row.member}</td>
                  <td className="py-1.5 pr-3 font-medium text-slate-900">{row.test}</td>
                  <td className="py-1.5 pr-3">{row.value}</td>
                  <td className="py-1.5 pr-3">{row.range}</td>
                  <td className="py-1.5">
                    <span className="rounded-full bg-orange-100 px-2 py-0.5 text-xs font-semibold text-orange-900">
                      {row.flag}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-slate-600">{t("common.guidance")}</p>
      </section>

      <div className="mt-5 flex flex-wrap gap-3 text-sm">
        <Link to="/login" className="rounded-lg bg-arogya-700 px-3 py-2 font-semibold text-white hover:bg-arogya-800">
          {t("demo.createAccount")}
        </Link>
        <Link to="/status" className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-medium text-slate-800 hover:bg-slate-50">
          {t("support.statusLink")}
        </Link>
        <Link to="/support" className="rounded-lg px-3 py-2 font-medium text-arogya-800 hover:underline">
          {t("support.contactButton")}
        </Link>
      </div>
    </main>
  );
}
