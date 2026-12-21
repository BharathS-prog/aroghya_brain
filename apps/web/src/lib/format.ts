export function calcAge(dateOfBirth: string | null | undefined, today: Date = new Date()): number | null {
  if (!dateOfBirth) {
    return null;
  }
  const birth = new Date(`${dateOfBirth.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(birth.getTime())) {
    return null;
  }
  let age = today.getFullYear() - birth.getFullYear();
  const monthDiff = today.getMonth() - birth.getMonth();
  if (monthDiff < 0 || (monthDiff === 0 && today.getDate() < birth.getDate())) {
    age -= 1;
  }
  return age >= 0 ? age : null;
}

export function formatDate(value: string | null | undefined, language: string): string {
  if (!value) {
    return "—";
  }
  const date = new Date(value.length <= 10 ? `${value}T00:00:00` : value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleDateString(language === "ta" ? "ta-IN" : "en-IN", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatDateTime(value: string | null | undefined, language: string): string {
  if (!value) {
    return "—";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString(language === "ta" ? "ta-IN" : "en-IN", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function formatValue(value: number | null | undefined, unit?: string | null): string {
  if (value === null || value === undefined) {
    return "—";
  }
  const text = Number.isInteger(value) ? String(value) : String(Number(value.toFixed(2)));
  return unit ? `${text} ${unit}` : text;
}

export function formatPrice(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "—";
  }
  return `₹${Number(value.toFixed(2))}`;
}

export function memberLabel(member: {
  display_name: string;
  nickname: string | null;
}): string {
  return member.nickname ? `${member.nickname} (${member.display_name})` : member.display_name;
}

export function humanize(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}
