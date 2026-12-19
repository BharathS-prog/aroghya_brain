import { useEffect, useState } from "react";

import { DEMO_FAMILY_NAME, DEMO_MEMBERS, getAge, type DemoMember } from "./data/demoFamily";
import {
  SERVICE_TARGETS,
  checkServiceHealth,
  type ServiceState,
  type ServiceTarget,
} from "./lib/health";

const STATUS_STYLES: Record<ServiceState, string> = {
  checking: "bg-slate-100 text-slate-600",
  online: "bg-arogya-100 text-arogya-800",
  offline: "bg-amber-100 text-amber-800",
};

const STATUS_LABELS: Record<ServiceState, string> = {
  checking: "Checking...",
  online: "Online",
  offline: "Offline",
};

function useServiceHealth(): Record<string, ServiceState> {
  const [states, setStates] = useState<Record<string, ServiceState>>(() => {
    const initial: Record<string, ServiceState> = {};
    for (const target of SERVICE_TARGETS) {
      initial[target.name] = "checking";
    }
    return initial;
  });

  useEffect(() => {
    let cancelled = false;

    async function refresh(target: ServiceTarget): Promise<void> {
      const state = await checkServiceHealth(target);
      if (!cancelled) {
        setStates((previous) => ({ ...previous, [target.name]: state }));
      }
    }

    function refreshAll(): void {
      for (const target of SERVICE_TARGETS) {
        void refresh(target);
      }
    }

    refreshAll();
    const timer = window.setInterval(refreshAll, 15000);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  return states;
}

function MemberCard({ member }: { member: DemoMember }) {
  return (
    <article className="flex h-full flex-col rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold text-slate-900">{member.nickname}</h3>
          <p className="text-sm text-slate-500">{member.fullName}</p>
        </div>
        <span className="rounded-full bg-arogya-50 px-3 py-1 text-xs font-medium text-arogya-800">
          {member.relation} · {getAge(member.dateOfBirth)} yrs
        </span>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-2 text-sm">
        <div>
          <dt className="text-slate-500">Blood group</dt>
          <dd className="font-medium text-slate-800">{member.bloodGroup}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Language</dt>
          <dd className="font-medium text-slate-800">
            {member.preferredLanguage === "ta" ? "Tamil / English" : "English"}
          </dd>
        </div>
      </dl>

      <div className="mt-4">
        <p className="text-xs font-medium uppercase tracking-wide text-slate-500">On file</p>
        <ul className="mt-2 flex flex-wrap gap-2">
          {member.conditions.map((condition) => (
            <li
              key={condition}
              className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700"
            >
              {condition}
            </li>
          ))}
        </ul>
      </div>
    </article>
  );
}

export default function App() {
  const health = useServiceHealth();

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-col gap-3 px-4 py-6 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-arogya-700">
              Arogya Brain
            </p>
            <h1 className="mt-1 text-2xl font-bold text-slate-900 sm:text-3xl">
              Family Health Guardian
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              உங்கள் குடும்பத்தின் AI சுகாதார காவலன் · Health Digital Twin dashboard
            </p>
          </div>
          <span className="w-fit rounded-full border border-amber-300 bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800">
            Health information only · Not a doctor
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
        <section aria-labelledby="services-heading">
          <h2 id="services-heading" className="text-sm font-semibold uppercase tracking-wide text-slate-500">
            Service status
          </h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {SERVICE_TARGETS.map((target) => {
              const state = health[target.name] ?? "checking";
              return (
                <div
                  key={target.name}
                  className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3"
                >
                  <div>
                    <p className="font-medium text-slate-900">{target.name}</p>
                    <p className="text-xs text-slate-500">{target.url}</p>
                  </div>
                  <span className={`rounded-full px-3 py-1 text-xs font-medium ${STATUS_STYLES[state]}`}>
                    {STATUS_LABELS[state]}
                  </span>
                </div>
              );
            })}
          </div>
        </section>

        <section aria-labelledby="family-heading" className="mt-10">
          <div className="flex items-baseline justify-between">
            <h2 id="family-heading" className="text-xl font-semibold text-slate-900">
              {DEMO_FAMILY_NAME}
            </h2>
            <span className="text-xs text-slate-500">Synthetic demo family · 4 members</span>
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            {DEMO_MEMBERS.map((member) => (
              <MemberCard key={member.id} member={member} />
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto max-w-5xl px-4 py-6 text-xs text-slate-500 sm:px-6">
          <p>
            Arogya Brain never diagnoses, prescribes, or changes a dose. Every insight needs
            doctor review. In an emergency in India, call 108 or 112.
          </p>
          <p className="mt-1">Phase 1 scaffold · synthetic demo data only</p>
        </div>
      </footer>
    </div>
  );
}
