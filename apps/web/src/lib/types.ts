export type Flag =
  | "low"
  | "normal"
  | "borderline"
  | "high"
  | "critical"
  | "critical_low"
  | "critical_high"
  | "unknown";

export type Severity = "none" | "info" | "low" | "moderate" | "high" | "critical";

export type Language = "en" | "ta";

export interface FamilyOut {
  id: string;
  name: string;
  primary_language: string;
  created_by: string | null;
  role: string | null;
  delete_raw_uploads_after_ocr?: boolean;
}

export interface MemberOut {
  id: string;
  family_id: string;
  user_id: string | null;
  display_name: string;
  nickname: string | null;
  relation: string;
  date_of_birth: string | null;
  gender: string | null;
  blood_group: string | null;
  height_cm: number | null;
  weight_kg: number | null;
  conditions: string[];
  allergies: string[];
  family_history: string[];
  preferred_language: string;
  emergency_contact_name: string | null;
  emergency_contact_phone: string | null;
}

export interface DocumentOut {
  id: string;
  family_id: string;
  member_id: string;
  doc_type: string;
  title: string;
  doc_date: string | null;
  language: string;
  status: string;
  source_file_path: string | null;
  file_name: string | null;
  mime_type: string | null;
  file_size_bytes: number | null;
  ocr_text: string | null;
  ocr_confidence: number | null;
  summary_en: string | null;
  summary_ta: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface LabResultOut {
  id: string;
  family_id: string;
  member_id: string;
  document_id: string | null;
  test_name: string;
  test_code: string | null;
  value_numeric: number | null;
  value_text: string | null;
  unit: string | null;
  reference_low: number | null;
  reference_high: number | null;
  reference_text: string | null;
  flag: Flag | string;
  measured_at: string | null;
  confirmed_by_user: boolean;
}

export interface MedicationOut {
  id: string;
  family_id: string;
  member_id: string;
  document_id: string | null;
  name: string;
  dosage: string | null;
  frequency: string | null;
  route: string;
  purpose: string | null;
  prescriber: string | null;
  start_date: string | null;
  end_date: string | null;
  is_active: boolean;
  confirmed_by_user: boolean;
}

export interface ExtractionOut {
  document: DocumentOut;
  lab_results: LabResultOut[];
  medications: MedicationOut[];
  all_confirmed: boolean;
}

export interface ExtractionReviewOut extends ExtractionOut {
  updated_lab_results: number;
  updated_medications: number;
  confirmed: boolean;
}

export interface Citation {
  chunk_id: string;
  source: string;
  title: string;
  snippet: string;
}

export interface TrendPoint {
  lab_result_id: string | null;
  document_id: string | null;
  measured_at: string | null;
  value: number;
  unit: string | null;
  flag: Flag | string;
  confirmed_by_user: boolean;
}

export interface TrendItem {
  member_id: string;
  test_name: string;
  test_code: string | null;
  unit: string | null;
  direction: "rising" | "falling" | "stable" | "not_enough_history";
  point_count: number;
  confirmed_count: number;
  unconfirmed_count: number;
  points: TrendPoint[];
  first_value: number | null;
  latest_value: number | null;
  total_change: number | null;
  rate_per_month: number | null;
  latest_flag: Flag | string;
  risk_flag: string;
  risk_label: string;
  explanation: string;
  normal_low: number | null;
  normal_high: number | null;
  borderline_low: number | null;
  borderline_high: number | null;
  critical_low: number | null;
  critical_high: number | null;
}

export interface TrendsResponse {
  family_id: string;
  member_id: string;
  member_name: string;
  age: number | null;
  gender: string | null;
  trends: TrendItem[];
  not_enough_history: boolean;
  guidance_line: string;
  disclaimer: string;
  degraded_agents: string[];
  errors: string[];
  unreviewed_items?: string[];
  review_notice?: string | null;
}

export interface Finding {
  category: string;
  title: string | null;
  description: string;
  severity: Severity;
  confidence: number;
  evidence: string | null;
  citation_chunk_ids: string[];
  citations: Citation[];
  member_id: string | null;
  member_name: string | null;
  medicine_ids: string[];
  medicine_names: string[];
  question?: string | null;
  title_ta?: string | null;
  description_ta?: string | null;
  question_ta?: string | null;
}

export interface MatrixMedicine {
  medicine_id: string;
  name: string;
  dosage: string | null;
  ingredients: string[];
  severity: Severity;
  citations: Citation[];
}

export interface MatrixMember {
  member_id: string;
  member_name: string;
  nickname: string | null;
  relationship: string | null;
  age: number | null;
  conditions: string[];
  allergies: string[];
  medicines: MatrixMedicine[];
}

export interface CostSaving {
  member_id: string | null;
  member_name: string | null;
  medicine_id: string | null;
  medicine_name: string;
  dosage: string | null;
  salt: string;
  generic_name: string;
  brand_name: string | null;
  brand_price_approx_inr: number | null;
  generic_price_approx_inr: number | null;
  jan_aushadhi: boolean;
  jan_aushadhi_price_approx_inr: number | null;
  estimated_saving_approx_inr: number | null;
  pack: string | null;
  price_label: string;
}

export interface MemberSafetyResponse {
  family_id: string;
  member_id: string;
  member_name: string;
  overall_level: "safe" | "caution" | "high_risk";
  findings: Finding[];
  active_medicine_count: number;
  total_medicine_count: number;
  degraded_agents: string[];
  errors: string[];
  unreviewed_items?: string[];
  review_notice?: string | null;
  disclaimer: string;
}

export interface MedicineSafetyResponse {
  family_id: string;
  findings: Finding[];
  interaction_matrix: MatrixMember[];
  cost_savings: CostSaving[];
  total_potential_saving_approx_inr: number;
  prices_approximate: boolean;
  price_note: string;
  degraded_agents: string[];
  errors: string[];
  unreviewed_items?: string[];
  review_notice?: string | null;
  disclaimer: string;
}

export interface LabelledText {
  text: string;
  label: "citation" | "general information";
  citation_chunk_ids: string[];
  citations: Citation[];
}

export interface SuggestedTest {
  rule_id: string | null;
  name: string;
  timing: string;
  reason: string;
  label: "citation" | "general information";
  citation_chunk_ids: string[];
  citations: Citation[];
}

export interface ReminderScheduleItem {
  title: string;
  medicine_id: string | null;
  medicine_name: string;
  dosage: string | null;
  frequency: string | null;
  instructions: string;
  is_as_needed: boolean;
  times: string[];
  schedule_cron: string;
  schedule_description: string;
  reminder_id: string | null;
}

export interface CarePlanResponse {
  family_id: string;
  member_id: string;
  member_name: string;
  language: Language;
  simple_explanation: LabelledText[];
  suggested_tests: SuggestedTest[];
  doctor_questions: LabelledText[];
  medicine_reminders: ReminderScheduleItem[];
  disclaimer: string;
  no_reliable_reference_found: boolean;
  degraded_agents: string[];
  errors: string[];
  unreviewed_items?: string[];
  review_notice?: string | null;
  general_information_label: string;
}

export interface StoredReminder {
  id: string;
  family_id: string;
  member_id: string;
  title: string;
  reminder_type: string;
  schedule_cron: string;
  schedule_description: string | null;
  channel: string;
  is_active: boolean;
  opted_out?: boolean;
  last_delivered_at?: string | null;
}

export interface EmergencySummary {
  name: string;
  age: number | null;
  blood_group: string | null;
  allergies: string[];
  conditions: string[];
  active_medicines: { name: string; dosage: string | null; frequency: string | null }[];
  emergency_contact: { name: string | null; phone: string | null };
  preferred_language: string;
  generated_at: string | null;
}

export interface EmergencyCreateResponse {
  link_id: string;
  family_id: string;
  member_id: string;
  url: string;
  expires_at: string;
  ttl_hours: number;
  qr_data_url: string;
  summary: EmergencySummary;
  disclaimer: string;
}

export interface EmergencyRevokeResponse {
  revoked: boolean;
  revoked_count: number;
  link_id: string | null;
  revoked_at: string | null;
}

export interface AccountDeleteResponse {
  deleted: boolean;
  user_id: string;
  deleted_families: number;
  removed_memberships: number;
  auth_user_deleted: boolean;
}

export interface ConsentOut {
  id: string;
  user_id: string;
  notice_version: string;
  purpose: string;
  granted: boolean;
  granted_at: string | null;
  withdrawn_at: string | null;
  created_at: string | null;
}

export interface ConsentStatusOut {
  notice_version: string;
  active: boolean;
  latest: ConsentOut | null;
  history: ConsentOut[];
}

export interface ConsentWithdrawResponse {
  withdrawn: boolean;
  withdrawn_count: number;
  withdrawn_at: string | null;
}

export interface PlanOut {
  code: string;
  name: string;
  price_inr: number;
  billing_period: string;
  max_members: number;
  max_uploads_per_month: number;
  is_active: boolean;
}

export interface UsageOut {
  members: number;
  uploads_this_month: number;
  max_members: number | null;
  max_uploads_per_month: number | null;
}

export interface PilotProfileOut {
  user_id: string;
  email: string | null;
  plan_code: string;
  plan_status: string;
  onboarding_step: number;
  onboarding_complete: boolean;
  quiet_hours_start: string;
  quiet_hours_end: string;
  email_opt_in: boolean;
  whatsapp_opt_in: boolean;
  gstin: string | null;
  legal_name: string | null;
  billing_address: string | null;
  billing_state: string | null;
  billing_postal_code: string | null;
  razorpay_subscription_id: string | null;
  plan: PlanOut | null;
  usage: UsageOut | null;
  support_email: string | null;
}

export interface SubscriptionOut {
  subscription_id: string;
  plan_code: string;
  status: string;
  key_id: string | null;
  short_url: string | null;
  test_mode: boolean;
  message: string | null;
}

export interface FeedbackResponse {
  recorded: boolean;
}

export interface WhatsAppLinkOut {
  id: string;
  phone: string;
  family_id: string;
  member_id: string;
  verified: boolean;
  created_at: string | null;
}
