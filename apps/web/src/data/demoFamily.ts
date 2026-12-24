export interface DemoMember {
  id: string;
  nickname: string;
  fullName: string;
  relation: string;
  dateOfBirth: string;
  bloodGroup: string;
  conditions: string[];
  preferredLanguage: "en" | "ta";
}

// Mirrors the synthetic seed family in supabase/seed.sql.
export const DEMO_FAMILY_NAME = "The Krishnamurthy Family";

export const DEMO_MEMBERS: DemoMember[] = [
  {
    id: "a0000000-0000-4000-8000-000000000001",
    nickname: "Appa",
    fullName: "Krishnamurthy R",
    relation: "Father",
    dateOfBirth: "1968-03-12",
    bloodGroup: "B+",
    conditions: ["Type 2 diabetes", "Hypertension", "Dyslipidemia"],
    preferredLanguage: "ta",
  },
  {
    id: "a0000000-0000-4000-8000-000000000002",
    nickname: "Amma",
    fullName: "Lakshmi K",
    relation: "Mother",
    dateOfBirth: "1972-08-25",
    bloodGroup: "O+",
    conditions: ["Hypothyroidism", "Mild anemia"],
    preferredLanguage: "ta",
  },
  {
    id: "a0000000-0000-4000-8000-000000000003",
    nickname: "Paatti",
    fullName: "Saraswathi",
    relation: "Grandmother",
    dateOfBirth: "1950-01-05",
    bloodGroup: "A+",
    conditions: ["Osteoarthritis", "Hypertension"],
    preferredLanguage: "ta",
  },
  {
    id: "a0000000-0000-4000-8000-000000000004",
    nickname: "Arjun",
    fullName: "Arjun Krishnamurthy",
    relation: "Son",
    dateOfBirth: "2006-11-02",
    bloodGroup: "B+",
    conditions: ["Allergic rhinitis"],
    preferredLanguage: "en",
  },
];

export function getAge(dateOfBirth: string, today: Date = new Date()): number {
  const birth = new Date(`${dateOfBirth}T00:00:00`);
  let age = today.getFullYear() - birth.getFullYear();
  const monthDiff = today.getMonth() - birth.getMonth();
  if (monthDiff < 0 || (monthDiff === 0 && today.getDate() < birth.getDate())) {
    age -= 1;
  }
  return age;
}
