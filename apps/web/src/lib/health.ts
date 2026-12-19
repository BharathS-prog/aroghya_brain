export type ServiceState = "checking" | "online" | "offline";

export interface ServiceTarget {
  name: string;
  url: string;
  healthPath: string;
}

const DEFAULT_AI_ENGINE_URL = "http://localhost:8000";
const DEFAULT_NOTIFIER_URL = "http://localhost:4000";

export const SERVICE_TARGETS: ServiceTarget[] = [
  {
    name: "AI Engine",
    url: import.meta.env.VITE_AI_ENGINE_URL || DEFAULT_AI_ENGINE_URL,
    healthPath: "/health",
  },
  {
    name: "Notifier",
    url: import.meta.env.VITE_NOTIFIER_URL || DEFAULT_NOTIFIER_URL,
    healthPath: "/health",
  },
];

export async function checkServiceHealth(target: ServiceTarget, timeoutMs = 3000): Promise<ServiceState> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${target.url}${target.healthPath}`, {
      method: "GET",
      signal: controller.signal,
    });
    return response.ok ? "online" : "offline";
  } catch {
    return "offline";
  } finally {
    window.clearTimeout(timer);
  }
}
