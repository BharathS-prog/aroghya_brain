-- ============================================================================
-- Arogya Brain - seed.sql
-- Synthetic Tamil Nadu demo family of 4: Appa, Amma, Paatti and Arjun.
-- Every value below is synthetic. No real person is described.
--
-- Run order: 001_init.sql first, then this file (Supabase SQL editor or psql).
-- Re-running is safe: every insert uses ON CONFLICT DO NOTHING.
--
-- Demo login (only created when the Supabase auth schema is present):
--   email    : demo@arogyabrain.local
--   password : ChangeMe-Demo1!   <-- synthetic demo credential, change or delete
--                                     it before any real deployment.
-- The demo user is linked to Arjun, so signing in shows the whole family.
-- ============================================================================

begin;

-- ----------------------------------------------------------------------------
-- Family
-- ----------------------------------------------------------------------------
insert into public.families (id, name, primary_language)
values ('f0000000-0000-4000-8000-000000000001', 'The Krishnamurthy Family', 'ta')
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Family members (Health Digital Twins)
-- ----------------------------------------------------------------------------
insert into public.family_members
  (id, family_id, display_name, nickname, relation, date_of_birth, gender,
   blood_group, height_cm, weight_kg, conditions, allergies, family_history,
   preferred_language)
values
  ('a0000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'Krishnamurthy R', 'Appa', 'father', '1968-03-12', 'male',
   'B+', 168.0, 78.5,
   array['type_2_diabetes', 'hypertension', 'dyslipidemia'],
   array['penicillin'],
   array['father_stroke', 'mother_type_2_diabetes'],
   'ta'),
  ('a0000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'Lakshmi K', 'Amma', 'mother', '1972-08-25', 'female',
   'O+', 156.0, 66.0,
   array['hypothyroidism', 'mild_anemia'],
   array[]::text[],
   array['mother_hypothyroidism'],
   'ta'),
  ('a0000000-0000-4000-8000-000000000003', 'f0000000-0000-4000-8000-000000000001',
   'Saraswathi', 'Paatti', 'grandmother', '1950-01-05', 'female',
   'A+', 150.0, 58.0,
   array['osteoarthritis', 'hypertension', 'ckd_stage_3'],
   array['sulfa_drugs'],
   array['father_hypertension'],
   'ta'),
  ('a0000000-0000-4000-8000-000000000004', 'f0000000-0000-4000-8000-000000000001',
   'Arjun Krishnamurthy', 'Arjun', 'son', '2006-11-02', 'male',
   'B+', 174.0, 64.0,
   array['allergic_rhinitis'],
   array[]::text[],
   array[]::text[],
   'en')
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Emergency contacts (Phase 5). Synthetic phone numbers for the demo only.
-- Skipped on older schemas where migration 006 has not run yet.
-- ----------------------------------------------------------------------------
do $$
begin
  if exists (
    select 1 from information_schema.columns
    where table_schema = 'public'
      and table_name = 'family_members'
      and column_name = 'emergency_contact_name'
  ) then
    update public.family_members
       set emergency_contact_name = 'Lakshmi K (wife)',
           emergency_contact_phone = '+91-9000000002'
     where id = 'a0000000-0000-4000-8000-000000000001'
       and emergency_contact_name is null;
    update public.family_members
       set emergency_contact_name = 'Krishnamurthy R (husband)',
           emergency_contact_phone = '+91-9000000001'
     where id = 'a0000000-0000-4000-8000-000000000002'
       and emergency_contact_name is null;
    update public.family_members
       set emergency_contact_name = 'Arjun Krishnamurthy (grandson)',
           emergency_contact_phone = '+91-9000000004'
     where id = 'a0000000-0000-4000-8000-000000000003'
       and emergency_contact_name is null;
    update public.family_members
       set emergency_contact_name = 'Krishnamurthy R (father)',
           emergency_contact_phone = '+91-9000000001'
     where id = 'a0000000-0000-4000-8000-000000000004'
       and emergency_contact_name is null;
  end if;
end $$;

-- ----------------------------------------------------------------------------
-- Demo auth user (Supabase only). Skipped when auth schema or pgcrypto is
-- absent, for example on a plain PostgreSQL syntax-check database.
-- ----------------------------------------------------------------------------
do $$
declare
  v_user uuid := 'd0000000-0000-4000-8000-000000000001';
  v_email text := 'demo@arogyabrain.local';
begin
  if to_regclass('auth.users') is not null
     and to_regclass('auth.identities') is not null
     and to_regprocedure('extensions.crypt(text, text)') is not null then

    insert into auth.users
      (id, instance_id, aud, role, email, encrypted_password,
       email_confirmed_at, created_at, updated_at,
       raw_app_meta_data, raw_user_meta_data)
    values
      (v_user, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated',
       v_email, extensions.crypt('ChangeMe-Demo1!', extensions.gen_salt('bf')),
       now(), now(), now(),
       '{"provider":"email","providers":["email"]}'::jsonb,
       '{"name":"Arjun (demo)"}'::jsonb)
    on conflict (id) do nothing;

    insert into auth.identities
      (id, user_id, identity_data, provider, provider_id,
       last_sign_in_at, created_at, updated_at)
    select gen_random_uuid(), v_user,
           jsonb_build_object('sub', v_user::text, 'email', v_email, 'email_verified', true),
           'email', v_user::text, now(), now(), now()
    where not exists (
      select 1 from auth.identities
      where provider = 'email' and provider_id = v_user::text
    );

    update public.family_members
       set user_id = v_user
     where id = 'a0000000-0000-4000-8000-000000000004'
       and user_id is null
       and not exists (select 1 from public.family_members where user_id = v_user);

    update public.families
       set created_by = v_user
     where id = 'f0000000-0000-4000-8000-000000000001'
       and created_by is null;

    if to_regclass('public.family_users') is not null then
      insert into public.family_users (family_id, user_id, role)
      values ('f0000000-0000-4000-8000-000000000001', v_user, 'owner')
      on conflict (family_id, user_id) do update set role = 'owner';
    end if;
  end if;
end $$;

-- ----------------------------------------------------------------------------
-- Documents (linked to samples/ files)
-- ----------------------------------------------------------------------------
insert into public.documents
  (id, family_id, member_id, doc_type, title, doc_date, language, status,
   source_file_path, raw_text, summary_en, summary_ta)
values
  ('d1000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'lab_report',
   'Master Health Checkup - Blood Report (Sri Balaji Diagnostics)', '2026-11-18', 'en', 'extracted',
   'samples/appa_blood_report.txt',
   'HbA1c 7.8 % HIGH; Fasting Blood Sugar 142 mg/dL HIGH; Total Cholesterol 212 mg/dL HIGH; LDL 138 mg/dL HIGH; HDL 38 mg/dL LOW; Triglycerides 168 mg/dL HIGH; Serum Creatinine 1.1 mg/dL Normal; eGFR 78 LOW; Hemoglobin 13.4 g/dL Normal.',
   'Blood report for Appa: high HbA1c and fasting sugar, high LDL and triglycerides, low HDL, mildly reduced eGFR.',
   'அப்பாவின் இரத்த பரிசோதனை: HbA1c 7.8% அதிகம், LDL அதிகம், eGFR சற்று குறைவு. மருத்துவரிடம் காட்ட வேண்டும்.'),
  ('d1000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'lab_report',
   'Thyroid Profile with Anti-TPO (Chennai Metro Labs)', '2026-11-20', 'en', 'extracted',
   'samples/amma_thyroid_report.txt',
   'TSH 8.6 mIU/L HIGH; Free T4 0.72 ng/dL LOW; Free T3 2.1 pg/mL LOW; Anti-TPO 145 IU/mL HIGH; Hemoglobin 11.2 g/dL LOW.',
   'Thyroid report for Amma: high TSH, low Free T4, high Anti-TPO and low hemoglobin.',
   'அம்மாவின் தைராய்டு பரிசோதனை: TSH அதிகம், Free T4 குறைவு, ஹீமோகுளோபின் குறைவு. மருத்துவரிடம் காட்ட வேண்டும்.'),
  ('d1000000-0000-4000-8000-000000000003', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'prescription',
   'Geriatric Prescription - Knee Pain and BP (Dr. Meenakshi Sundaram)', '2026-11-22', 'ta', 'extracted',
   'samples/paatti_prescription.txt',
   'Amlodipine 5 mg morning once daily; Paracetamol 650 mg only for severe knee pain, max 3 per day; Calcium Carbonate 500 mg + Vitamin D3 once daily after lunch. Home BP check daily. Follow-up 20-Dec-2026.',
   'Prescription for Paatti: Amlodipine for BP, Paracetamol as needed for knee pain, Calcium with Vitamin D3. Daily home BP check.',
   'பாட்டியின் மருந்துச்சீட்டு: இரத்த அழுத்தத்திற்கு Amlodipine, முழங்கால் வலிக்கு Paracetamol, கால்சியம். தினமும் வீட்டில் BP பார்க்க வேண்டும்.')
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Lab results (extracted values)
-- ----------------------------------------------------------------------------
insert into public.lab_results
  (id, family_id, member_id, document_id, test_name, test_code,
   value_numeric, unit, reference_low, reference_high, reference_text, flag, measured_at)
values
  -- Appa - blood report 18-Nov-2026
  ('1b000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'Hemoglobin', 'HGB', 13.4, 'g/dL', 13.0, 17.0, '13.0 - 17.0', 'normal', '2026-11-18'),
  ('1b000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'Fasting Blood Sugar', 'FBS', 142, 'mg/dL', 70, 100, '70 - 100', 'high', '2026-11-18'),
  ('1b000000-0000-4000-8000-000000000003', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'HbA1c', 'HBA1C', 7.8, '%', 4.0, 5.6, '4.0 - 5.6', 'high', '2026-11-18'),
  ('1b000000-0000-4000-8000-000000000004', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'Total Cholesterol', 'TC', 212, 'mg/dL', null, 200, '< 200', 'high', '2026-11-18'),
  ('1b000000-0000-4000-8000-000000000005', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'LDL Cholesterol', 'LDL', 138, 'mg/dL', null, 100, '< 100', 'high', '2026-11-18'),
  ('1b000000-0000-4000-8000-000000000006', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'HDL Cholesterol', 'HDL', 38, 'mg/dL', 40, 60, '40 - 60', 'low', '2026-11-18'),
  ('1b000000-0000-4000-8000-000000000007', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'Triglycerides', 'TG', 168, 'mg/dL', null, 150, '< 150', 'high', '2026-11-18'),
  ('1b000000-0000-4000-8000-000000000008', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'Serum Creatinine', 'CREAT', 1.1, 'mg/dL', 0.7, 1.3, '0.7 - 1.3', 'normal', '2026-11-18'),
  ('1b000000-0000-4000-8000-000000000009', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000001',
   'eGFR (CKD-EPI)', 'EGFR', 78, 'mL/min/1.73m2', 90, null, '> 90', 'low', '2026-11-18'),
  -- Amma - thyroid report 20-Nov-2026
  ('1b000000-0000-4000-8000-000000000010', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'd1000000-0000-4000-8000-000000000002',
   'Thyroid Stimulating Hormone (TSH)', 'TSH', 8.6, 'mIU/L', 0.4, 4.5, '0.4 - 4.5', 'high', '2026-11-20'),
  ('1b000000-0000-4000-8000-000000000011', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'd1000000-0000-4000-8000-000000000002',
   'Free T4 (FT4)', 'FT4', 0.72, 'ng/dL', 0.8, 1.8, '0.8 - 1.8', 'low', '2026-11-20'),
  ('1b000000-0000-4000-8000-000000000012', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'd1000000-0000-4000-8000-000000000002',
   'Anti-TPO Antibodies', 'ANTITPO', 145, 'IU/mL', null, 34, '< 34', 'high', '2026-11-20'),
  ('1b000000-0000-4000-8000-000000000013', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'd1000000-0000-4000-8000-000000000002',
   'Hemoglobin', 'HGB', 11.2, 'g/dL', 12.0, 15.5, '12.0 - 15.5', 'low', '2026-11-20')
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- HbA1c history for Appa (Phase 5 trend demo, synthetic). Three older
-- confirmed values plus the 18-Nov-2026 value above (unconfirmed) give a
-- rising HbA1c trend with 4 points.
-- ----------------------------------------------------------------------------
insert into public.documents
  (id, family_id, member_id, doc_type, title, doc_date, language, status,
   source_file_path, raw_text, summary_en, summary_ta)
values
  ('d1000000-0000-4000-8000-000000000011', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'lab_report',
   'HbA1c Review - February 2026 (synthetic history)', '2026-02-14', 'en', 'extracted',
   null, 'HbA1c 5.9 %', 'Historical synthetic HbA1c result for the trend demo.',
   null),
  ('d1000000-0000-4000-8000-000000000012', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'lab_report',
   'HbA1c Review - May 2026 (synthetic history)', '2026-05-16', 'en', 'extracted',
   null, 'HbA1c 6.4 %', 'Historical synthetic HbA1c result for the trend demo.',
   null),
  ('d1000000-0000-4000-8000-000000000013', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'lab_report',
   'HbA1c Review - August 2026 (synthetic history)', '2026-08-17', 'en', 'extracted',
   null, 'HbA1c 6.9 %', 'Historical synthetic HbA1c result for the trend demo.',
   null)
on conflict (id) do nothing;

insert into public.lab_results
  (id, family_id, member_id, document_id, test_name, test_code,
   value_numeric, unit, reference_low, reference_high, reference_text, flag,
   measured_at, confirmed_by_user)
values
  ('1b000000-0000-4000-8000-000000000014', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000011',
   'HbA1c', 'HBA1C', 5.9, '%', 4.0, 5.6, '4.0 - 5.6', 'borderline', '2026-02-14', true),
  ('1b000000-0000-4000-8000-000000000015', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000012',
   'HbA1c', 'HBA1C', 6.4, '%', 4.0, 5.6, '4.0 - 5.6', 'borderline', '2026-05-16', true),
  ('1b000000-0000-4000-8000-000000000016', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'd1000000-0000-4000-8000-000000000013',
   'HbA1c', 'HBA1C', 6.9, '%', 4.0, 5.6, '4.0 - 5.6', 'high', '2026-08-17', true)
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Vitals (synthetic home readings and wearable values)
-- ----------------------------------------------------------------------------
insert into public.vitals
  (id, family_id, member_id, metric, value, unit, source, external_id, recorded_at)
values
  ('c1000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'systolic_bp', 138, 'mmHg', 'manual', null, '2026-11-18 08:10:00+05:30'),
  ('c1000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'diastolic_bp', 86, 'mmHg', 'manual', null, '2026-11-18 08:10:00+05:30'),
  ('c1000000-0000-4000-8000-000000000003', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'weight_kg', 78.5, 'kg', 'manual', null, '2026-11-18 08:15:00+05:30'),
  ('c1000000-0000-4000-8000-000000000004', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'steps', 4200, 'steps', 'wearable', 'demo-appa-20261118', '2026-11-18 22:00:00+05:30'),
  ('c1000000-0000-4000-8000-000000000005', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'heart_rate', 72, 'bpm', 'manual', null, '2026-11-20 07:30:00+05:30'),
  ('c1000000-0000-4000-8000-000000000006', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'weight_kg', 66.0, 'kg', 'manual', null, '2026-11-20 07:35:00+05:30'),
  ('c1000000-0000-4000-8000-000000000007', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'sleep_hours', 6.5, 'hours', 'wearable', 'demo-amma-20261119', '2026-11-20 07:00:00+05:30'),
  ('c1000000-0000-4000-8000-000000000008', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'systolic_bp', 152, 'mmHg', 'manual', null, '2026-11-22 07:45:00+05:30'),
  ('c1000000-0000-4000-8000-000000000009', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'diastolic_bp', 92, 'mmHg', 'manual', null, '2026-11-22 07:45:00+05:30'),
  ('c1000000-0000-4000-8000-000000000010', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'heart_rate', 78, 'bpm', 'manual', null, '2026-11-22 07:46:00+05:30'),
  ('c1000000-0000-4000-8000-000000000011', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'steps', 1800, 'steps', 'wearable', 'demo-paatti-20261122', '2026-11-22 21:00:00+05:30'),
  ('c1000000-0000-4000-8000-000000000012', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000004', 'steps', 9200, 'steps', 'wearable', 'demo-arjun-20261122', '2026-11-22 21:30:00+05:30'),
  ('c1000000-0000-4000-8000-000000000013', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000004', 'sleep_hours', 7.2, 'hours', 'wearable', 'demo-arjun-sleep-20261122', '2026-11-23 07:00:00+05:30')
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Medications
-- ----------------------------------------------------------------------------
insert into public.medications
  (id, family_id, member_id, document_id, name, dosage, frequency, route, purpose,
   prescriber, start_date, is_active)
values
  ('ed000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', null, 'Metformin', '500 mg', 'Twice daily after food', 'oral',
   'Type 2 diabetes', 'Dr. S. Ramesh', '2024-02-10', true),
  ('ed000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', null, 'Atorvastatin', '10 mg', 'Once daily at night', 'oral',
   'High cholesterol', 'Dr. S. Ramesh', '2025-06-01', true),
  ('ed000000-0000-4000-8000-000000000003', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', null, 'Levothyroxine', '50 mcg', 'Once daily on empty stomach', 'oral',
   'Hypothyroidism', 'Dr. A. Priya', '2023-09-15', true),
  ('ed000000-0000-4000-8000-000000000004', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'd1000000-0000-4000-8000-000000000003', 'Amlodipine', '5 mg',
   'Once daily in the morning after breakfast', 'oral', 'High blood pressure',
   'Dr. Meenakshi Sundaram', '2026-11-22', true),
  ('ed000000-0000-4000-8000-000000000005', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'd1000000-0000-4000-8000-000000000003', 'Paracetamol', '650 mg',
   'Only for severe knee pain, max 3 per day after food', 'oral', 'Knee pain (osteoarthritis)',
   'Dr. Meenakshi Sundaram', '2026-11-22', true),
  ('ed000000-0000-4000-8000-000000000006', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'd1000000-0000-4000-8000-000000000003', 'Calcium Carbonate + Vitamin D3',
   '500 mg + 250 IU', 'Once daily after lunch', 'oral', 'Bone health',
   'Dr. Meenakshi Sundaram', '2026-11-22', true),
  ('ed000000-0000-4000-8000-000000000007', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', null, 'Ibuprofen', '400 mg',
   'Only when knee pain is severe, after food', 'oral', 'Knee pain (osteoarthritis)',
   'Dr. Meenakshi Sundaram', '2026-11-22', true)
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Reminders
-- ----------------------------------------------------------------------------
insert into public.reminders
  (id, family_id, member_id, title, reminder_type, schedule_cron,
   schedule_description, channel, next_run_at, is_active)
values
  ('ee000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'Appa: Metformin 500 mg after breakfast', 'medication',
   '0 9 * * *', 'Every day at 9:00 AM', 'telegram', '2026-12-20 09:00:00+05:30', true),
  ('ee000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'Amma: Levothyroxine 50 mcg on empty stomach', 'medication',
   '0 7 * * *', 'Every day at 7:00 AM', 'telegram', '2026-12-20 07:00:00+05:30', true),
  ('ee000000-0000-4000-8000-000000000003', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'Paatti: Morning BP check and Amlodipine 5 mg', 'medication',
   '0 8 * * *', 'Every day at 8:00 AM', 'both', '2026-12-20 08:00:00+05:30', true),
  ('ee000000-0000-4000-8000-000000000004', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'Amma: Repeat thyroid test after doctor review', 'lab_test',
   '0 10 1 * *', '10:00 AM on the 1st of every month', 'telegram', '2027-01-01 10:00:00+05:30', true)
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Notifications
-- ----------------------------------------------------------------------------
insert into public.notifications
  (id, family_id, member_id, reminder_id, channel, title, body, status, scheduled_for, sent_at)
values
  ('df000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'ee000000-0000-4000-8000-000000000001',
   'telegram', 'Appa: Metformin reminder',
   'Good morning. Time for Metformin 500 mg after breakfast. (Synthetic demo reminder.)',
   'sent', '2026-12-19 09:00:00+05:30', '2026-12-19 09:00:05+05:30'),
  ('df000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'ee000000-0000-4000-8000-000000000002',
   'telegram', 'Amma: Levothyroxine reminder',
   'Good morning. Take Levothyroxine 50 mcg on an empty stomach. (Synthetic demo reminder.)',
   'pending', '2026-12-20 07:00:00+05:30', null)
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Chat messages (Tanglish sample conversation)
-- ----------------------------------------------------------------------------
insert into public.chat_messages
  (id, family_id, member_id, role, content, language, run_id, confidence_score, doctor_review_required)
values
  ('ca000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'user',
   'Appa blood report la HbA1c 7.8 nu irukku. Idhu enna artham? Enna panradhu?',
   'tanglish', 'run-demo-appa-blood-001', null, true),
  ('ca000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'assistant',
   'HbA1c 7.8% means Appa''s average blood sugar over the last 2-3 months is above the normal range. This is a trend to discuss with his doctor, not a new diagnosis. Please do not change any medicine dose on your own. Book a doctor review with this report and his current medicine list. If he has heavy thirst, frequent urination, blurred vision, or chest pain, seek care quickly.',
   'en', 'run-demo-appa-blood-001', 78, true)
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Agent run (one completed Phase 0/1 style run for the Appa blood report)
-- ----------------------------------------------------------------------------
insert into public.agent_runs
  (id, run_id, family_id, member_id, trigger_type, raw_input, state,
   causal_analysis, final_plan, confidence_score, doctor_review_required,
   degraded_agents, errors, status)
values
  ('a1000000-0000-4000-8000-000000000001', 'run-demo-appa-blood-001',
   'f0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001',
   'document_upload',
   $json${"document_id":"d1000000-0000-4000-8000-000000000001","source_file":"samples/appa_blood_report.txt"}$json$::jsonb,
   $json${
     "run_id": "run-demo-appa-blood-001",
     "family_id": "f0000000-0000-4000-8000-000000000001",
     "member_id": "a0000000-0000-4000-8000-000000000001",
     "trigger_type": "document_upload",
     "extracted_document": {"doc_type": "lab_report", "title": "Master Health Checkup - Blood Report"},
     "specialist_outputs": {"lab_analyst": {"high": ["HbA1c", "Fasting Blood Sugar", "LDL Cholesterol", "Triglycerides"], "low": ["HDL Cholesterol", "eGFR"]}},
     "confidence_score": 78,
     "doctor_review_required": true,
     "degraded_agents": [],
     "errors": []
   }$json$::jsonb,
   $json${
     "summary": "Long-term sugar control (HbA1c 7.8%) and cholesterol values are above target range. eGFR is mildly below normal. These are associations, not a diagnosis.",
     "contributing_factors": ["existing type 2 diabetes", "existing dyslipidemia", "reported diet and activity from the twin"],
     "confidence_score": 78
   }$json$::jsonb,
   $json${
     "title": "Appa blood report review",
     "summary": "HbA1c 7.8% is above the reference range. LDL 138 mg/dL and triglycerides 168 mg/dL are high. eGFR is mildly low at 78.",
     "next_steps": ["Book a doctor review with this report and the current medicine list", "Continue home BP and sugar log", "Do not change any medicine dose without the doctor"],
     "questions_for_doctor": ["Does Metformin need review?", "Should statin dose change?", "When to repeat kidney panel?"],
     "doctor_review_required": true,
     "confidence_score": 78,
     "disclaimer": "Arogya Brain is not a doctor. This is health information only, not a diagnosis or prescription."
   }$json$::jsonb,
   78, true, array[]::text[], array[]::text[], 'completed')
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------
-- Memory entries (embeddings are filled at runtime by the ai-engine with
-- sentence-transformers all-MiniLM-L6-v2; the seed leaves them null on purpose)
-- ----------------------------------------------------------------------------
insert into public.memory_embeddings
  (id, family_id, member_id, source_type, source_id, content, embedding, metadata)
values
  ('e1000000-0000-4000-8000-000000000001', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000001', 'document', 'd1000000-0000-4000-8000-000000000001',
   'Appa blood report (18-Nov-2026): HbA1c 7.8% high, FBS 142 mg/dL high, LDL 138 mg/dL high, HDL 38 mg/dL low, eGFR 78 low.',
   null, '{"doc_type":"lab_report","synthetic":true}'::jsonb),
  ('e1000000-0000-4000-8000-000000000002', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000002', 'document', 'd1000000-0000-4000-8000-000000000002',
   'Amma thyroid report (20-Nov-2026): TSH 8.6 mIU/L high, Free T4 0.72 ng/dL low, Anti-TPO 145 IU/mL high, Hemoglobin 11.2 g/dL low.',
   null, '{"doc_type":"lab_report","synthetic":true}'::jsonb),
  ('e1000000-0000-4000-8000-000000000003', 'f0000000-0000-4000-8000-000000000001',
   'a0000000-0000-4000-8000-000000000003', 'medication', 'd1000000-0000-4000-8000-000000000003',
   'Paatti prescription (22-Nov-2026): Amlodipine 5 mg morning, Paracetamol 650 mg only for severe knee pain, Calcium + Vitamin D3 after lunch. Home BP check daily.',
   null, '{"doc_type":"prescription","synthetic":true}'::jsonb)
on conflict (id) do nothing;

commit;
