# Clinical Review Register

Version: Phase 7 (2026-12-22)

Status: **all items below are unreviewed** until a qualified clinician fills `reviewed_by` and `reviewed_at` in the source file and re-runs KB ingestion. While any item used on a screen is unreviewed, the API returns `review_notice` and the web app shows an amber notice.

Source files:
- Knowledge notes: `apps/api/data/kb/*.md` (front matter `reviewed_by`, `reviewed_at`)
- Interaction rules, elder cautions, allergy groups: `apps/api/data/interactions.json`
- Lab ranges: `apps/api/data/lab_ranges.json` (per test)
- Follow-up rules: `apps/api/data/follow_ups.json`
- Tamil templates: `apps/api/app/agents/care_action.py`, `apps/api/app/agents/guidance.py`, `apps/api/data/follow_ups.json` (`*_ta` fields)

## 1. Knowledge-base notes (11)

| # | File | Title | Category | Reviewer name | Review date |
|---|------|-------|----------|---------------|-------------|
| 1 | `amlodipine_grapefruit.md` | Amlodipine and grapefruit | drug_interaction | | |
| 2 | `elder_dose_cautions.md` | Medicine cautions in older adults | elder_caution | | |
| 3 | `generic_medicines_jan_aushadhi.md` | Generic medicines and Jan Aushadhi | generic_medicine | | |
| 4 | `hba1c_lab_reference.md` | HbA1c test reference note | lab_reference | | |
| 5 | `indian_food_nutrition.md` | Indian food and nutrition notes | nutrition | | |
| 6 | `levothyroxine_calcium_iron.md` | Levothyroxine with calcium and iron | drug_interaction | | |
| 7 | `metformin_alcohol.md` | Metformin and alcohol | drug_interaction | | |
| 8 | `metformin_contrast_dye.md` | Metformin and contrast dye | drug_interaction | | |
| 9 | `nsaid_bp_medicines.md` | NSAIDs with blood-pressure medicines | drug_interaction | | |
| 10 | `nsaid_ckd_elder.md` | NSAIDs in older adults with chronic kidney disease | elder_caution | | |
| 11 | `tsh_lab_reference.md` | TSH and thyroid lab reference note | lab_reference | | |

## 2. Interaction rules (10)

| # | ID | Title | Severity | Reviewer name | Review date |
|---|----|-------|----------|---------------|-------------|
| 1 | `ibuprofen_amlodipine` | Ibuprofen with amlodipine | moderate | | |
| 2 | `ibuprofen_warfarin` | Ibuprofen with warfarin | high | | |
| 3 | `ibuprofen_lisinopril` | Ibuprofen with lisinopril | high | | |
| 4 | `ibuprofen_aspirin` | Ibuprofen with aspirin | moderate | | |
| 5 | `ibuprofen_metformin` | Ibuprofen with metformin | moderate | | |
| 6 | `levothyroxine_calcium` | Levothyroxine with calcium | moderate | | |
| 7 | `levothyroxine_iron` | Levothyroxine with iron | moderate | | |
| 8 | `amlodipine_simvastatin` | Amlodipine with simvastatin | moderate | | |
| 9 | `paracetamol_warfarin` | Regular paracetamol with warfarin | moderate | | |
| 10 | `metformin_cimetidine` | Metformin with cimetidine | moderate | | |

### Elder cautions (2)

| # | ID | Title | Min age | Severity | Reviewer name | Review date |
|---|----|-------|---------|----------|---------------|-------------|
| 1 | `nsaid_ckd_elder` | NSAID caution with reduced kidney function | 60 | high | | |
| 2 | `nsaid_elder` | NSAID caution in older adults | 65 | moderate | | |

### Allergy groups (3)

| # | ID | Title | Severity | Reviewer name | Review date |
|---|----|-------|----------|---------------|-------------|
| 1 | `penicillin_allergy` | Possible penicillin allergy conflict | high | | |
| 2 | `sulfa_allergy` | Possible sulfa allergy conflict | high | | |
| 3 | `nsaid_allergy` | Possible NSAID allergy conflict | high | | |

## 3. Lab ranges (7 tests)

| # | Test | Code | Ranges | Reviewer name | Review date |
|---|------|------|--------|---------------|-------------|
| 1 | HbA1c | `HBA1C` | any 0-150y: low<4.0 normal 4.0-5.6 high>5.6 crit 3.0/9.0 | | |
| 2 | Fasting Blood Sugar | `FBS` | any 0-150y: low<70.0 normal 70.0-99.0 high>99.0 crit 54.0/250.0 | | |
| 3 | Thyroid Stimulating Hormone (TSH) | `TSH` | any 0-17y: low<0.7 normal 0.7-6.4 high>6.4 crit 0.1/20.0; any 18-59y: low<0.4 normal 0.4-4.5 high>4.5 crit 0.1/20.0; any 60-150y: low<0.4 normal 0.4-5.0 high>5.0 crit 0.1/20.0 | | |
| 4 | Serum Creatinine | `CREAT` | male 18-150y: low<0.7 normal 0.7-1.3 high>1.3 crit 0.3/2.5; female 18-150y: low<0.6 normal 0.6-1.1 high>1.1 crit 0.3/2.0; any 0-17y: low<0.3 normal 0.3-0.7 high>0.7 crit 0.2/1.2 | | |
| 5 | LDL Cholesterol | `LDL` | any 0-150y: low<0.0 normal 0.0-99.9 high>99.9 crit None/190.0 | | |
| 6 | Vitamin D (25-OH) | `VITD` | any 0-150y: low<30.0 normal 30.0-100.0 high>100.0 crit 10.0/150.0 | | |
| 7 | Hemoglobin | `HGB` | male 18-150y: low<13.0 normal 13.0-17.0 high>17.0 crit 7.0/20.0; female 18-150y: low<12.0 normal 12.0-15.5 high>15.5 crit 7.0/20.0; any 0-17y: low<11.0 normal 11.0-14.0 high>14.0 crit 5.0/18.0 | | |

## 4. Follow-up rules (9)

| # | ID | English name | Tamil name | Reviewer name | Review date |
|---|----|--------------|------------|---------------|-------------|
| 1 | `hba1c_repeat` | HbA1c (repeat) | HbA1c (மீண்டும் பரிசோதிக்க) | | |
| 2 | `fasting_sugar_repeat` | Fasting blood sugar (repeat) | வெறும் வயிற்று இரத்த சர்க்கரை (மீண்டும் பரிசோதிக்க) | | |
| 3 | `thyroid_repeat` | TSH and Free T4 (repeat) | TSH மற்றும் Free T4 (மீண்டும் பரிசோதிக்க) | | |
| 4 | `anemia_workup` | Complete blood count, iron studies and vitamin B12 | முழு இரத்த எண்ணிக்கை, இரும்பு மற்றும் வைட்டமின் B12 பரிசோதனை | | |
| 5 | `kidney_panel` | Kidney panel: serum creatinine, eGFR and urine albumin | சிறுநீரக பரிசோதனை: கிரியேட்டினின், eGFR மற்றும் சிறுநீர் ஆல்புமின் | | |
| 6 | `creatinine_followup` | Kidney function (repeat creatinine and eGFR) | சிறுநீரக செயல்பாடு (கிரியேட்டினின் மற்றும் eGFR மீண்டும் பரிசோதிக்க) | | |
| 7 | `lipid_panel` | Lipid profile (repeat) | கொழுப்பு பரிசோதனை (மீண்டும்) | | |
| 8 | `vitamin_d_repeat` | Vitamin D (25-OH) (repeat) | வைட்டமின் D (25-OH) (மீண்டும்) | | |
| 9 | `nsaid_kidney_check` | Kidney check before and during NSAID use | NSAID மருந்து உபயோகிக்கும் முன் சிறுநீரக பரிசோதனை | | |

## 5. Tamil templates and wording

Every Tamil string literal used for guidance wording. Fill reviewer name/date when reviewed; the review stamp is recorded per rule/note dataset shown above. Wording must keep the "not a diagnosis" guidance and must not diagnose, prescribe or change a dose.

| # | Location | Template / string | Reviewer name | Review date |
|---|----------|-------------------|---------------|-------------|
| 1 | `apps/api/app/agents/care_action.py:61` | சாதாரண வரம்பை விடக் குறைவு | | |
| 2 | `apps/api/app/agents/care_action.py:62` | சாதாரண வரம்பில் | | |
| 3 | `apps/api/app/agents/care_action.py:63` | சாதாரண வரம்பின் எல்லைக்கு அருகில் | | |
| 4 | `apps/api/app/agents/care_action.py:64` | சாதாரண வரம்பை விட அதிகம் | | |
| 5 | `apps/api/app/agents/care_action.py:65` | மிக ஆபத்தான அளவு, விரைவில் மருத்துவரிடம் காட்டுங்கள் | | |
| 6 | `apps/api/app/agents/care_action.py:66` | வரம்புடன் ஒப்பிட முடியவில்லை | | |
| 7 | `apps/api/app/agents/care_action.py:78` | அதிகரித்து வருகிறது | | |
| 8 | `apps/api/app/agents/care_action.py:79` | குறைந்து வருகிறது | | |
| 9 | `apps/api/app/agents/care_action.py:80` | அதே அளவில் உள்ளது | | |
| 10 | `apps/api/app/agents/care_action.py:81` | போதுமான பழைய முடிவுகள் இல்லை | | |
| 11 | `apps/api/app/agents/care_action.py:86` | நீரிழிவு (டைப் 2) | | |
| 12 | `apps/api/app/agents/care_action.py:87` | நீரிழிவு | | |
| 13 | `apps/api/app/agents/care_action.py:88` | உயர் இரத்த அழுத்தம் | | |
| 14 | `apps/api/app/agents/care_action.py:89` | தைராய்டு குறைபாடு | | |
| 15 | `apps/api/app/agents/care_action.py:90` | லேசான இரத்த சோகை | | |
| 16 | `apps/api/app/agents/care_action.py:91` | மூட்டு தேய்மானம் | | |
| 17 | `apps/api/app/agents/care_action.py:92` | சிறுநீரக செயல்பாடு குறைவு (நிலை 3) | | |
| 18 | `apps/api/app/agents/care_action.py:93` | கொழுப்பு அதிகரிப்பு | | |
| 19 | `apps/api/app/agents/care_action.py:94` | ஒவ்வாமை மூக்கு அடைப்பு | | |
| 20 | `apps/api/app/agents/care_action.py:215` | நிலை | | |
| 21 | `apps/api/app/agents/care_action.py:392` | , வயது {age}. | | |
| 22 | `apps/api/app/agents/care_action.py:394` | {name}{age_part} இந்த திட்டத்தில் உங்கள் சமீபத்திய பரிசோதனை முடிவுகள்,  | | |
| 23 | `apps/api/app/agents/care_action.py:395` | மருத்துவரிடம் கேட்க வேண்டிய கேள்விகள் மற்றும் மருந்து நினைவூட்டல்கள் உள்ளன.  | | |
| 24 | `apps/api/app/agents/care_action.py:396` | இதை மருத்துவரிடம் பேசுவதற்கு பயன்படுத்துங்கள். | | |
| 25 | `apps/api/app/agents/care_action.py:414` | இது உங்கள் மருத்துவரிடம் பேசுவதற்கு முக்கியம். | | |
| 26 | `apps/api/app/agents/care_action.py:432` | இன்னும் சமீபத்திய பரிசோதனை முடிவுகள் இல்லை. மதிப்புகளையும்  | | |
| 27 | `apps/api/app/agents/care_action.py:433` | மாற்றத்தையும் பார்க்க ஒரு அறிக்கையை பதிவேற்றுங்கள். | | |
| 28 | `apps/api/app/agents/care_action.py:447` | {trend.test_name} முடிவுகள் காலப்போக்கில் {direction_word}  | | |
| 29 | `apps/api/app/agents/care_action.py:449` | இது உங்கள் மருத்துவரிடம் பேசுவதற்கு முக்கியம். | | |
| 30 | `apps/api/app/agents/care_action.py:467` | பதிவு செய்யப்பட்ட நிலைகள்:  | | |
| 31 | `apps/api/app/agents/care_action.py:469` |  ஒவ்வாமைகள்:  | | |
| 32 | `apps/api/app/agents/care_action.py:480` | ஒவ்வாமைகள்:  | | |
| 33 | `apps/api/app/agents/care_action.py:517` | என் {snapshot.test_name} மதிப்பு {value_text}{unit}.  | | |
| 34 | `apps/api/app/agents/care_action.py:518` | இதன் அர்த்தம் என்ன, அடுத்ததாக என்ன செய்ய வேண்டும்? | | |
| 35 | `apps/api/app/agents/care_action.py:537` | என் {trend.test_name} முடிவுகள் காலப்போக்கில்  | | |
| 36 | `apps/api/app/agents/care_action.py:539` | இதற்கு மறுபரிசோதனை அல்லது மாற்றம் தேவையா? | | |
| 37 | `apps/api/app/agents/care_action.py:552` | எனக்கு {label} உள்ளது. அடுத்த வருகைக்கு இடையில் எதைக் கவனிக்க வேண்டும்? | | |
| 38 | `apps/api/app/agents/care_action.py:565` | என் தற்போதைய மருந்துகளை ({listed}) சற்று பார்க்க முடியுமா?  | | |
| 39 | `apps/api/app/agents/care_action.py:565` | ஏதேனும் மாற்றம் தேவையா? | | |
| 40 | `apps/api/app/agents/care_action.py:576` | {item.name} பரிசோதனையைச் செய்ய வேண்டுமா, எப்போது? | | |
| 41 | `apps/api/app/agents/care_action.py:584` | என் உணவு மற்றும் தினசரி நடைப்பயிற்சியில் என்ன மாற்றம் உதவும்? | | |
| 42 | `apps/api/app/agents/care_action.py:594` | அடுத்த பரிசோதனைக்கு எப்போது வர வேண்டும்? எந்த அறிகுறிகள் வந்தால் உடனே வர வேண்டும்? | | |
| 43 | `apps/api/app/agents/care_action.py:608` | என் அறிக்கையில் உள்ள எந்த மதிப்புகளை முதலில் கவனிக்க வேண்டும்? | | |
| 44 | `apps/api/app/agents/care_action.py:616` | என் மருந்துகளை உணவுடன் அல்லது வெறும் வயிற்றில் எப்படி எடுத்துக்கொள்ள வேண்டும்? | | |
| 45 | `apps/api/app/agents/care_action.py:624` | அடுத்த முறை இரத்த பரிசோதனை செய்யும் முன் என்ன தயாரிப்பு தேவை? | | |
| 46 | `apps/api/app/agents/guidance.py:13` | இது வழிகாட்டி மட்டுமே; நோய் கண்டறிதல் அல்ல. உங்கள் மருத்துவரிடம் பேசுங்கள். | | |
| 47 | `apps/api/app/agents/guidance.py:46` | நோய் உள்ளது | | |
| 48 | `apps/api/app/agents/guidance.py:47` | நோய் கண்டறியப்பட்டது | | |
| 49 | `follow_ups.json` hba1c_repeat.name_ta | HbA1c (மீண்டும் பரிசோதிக்க) | | |
| 50 | `follow_ups.json` hba1c_repeat.timing_ta | வழக்கமாக சுமார் 3 மாதங்களில் மீண்டும் பரிசோதிக்கலாம், அல்லது மருத்துவர் சொல்லும் நேரத்தில். | | |
| 51 | `follow_ups.json` hba1c_repeat.reason_ta | HbA1c கடந்த 2 முதல் 3 மாதங்களின் சராசரி இரத்த சர்க்கரையைக் காட்டுகிறது. மீண்டும் பரிசோதித்தால் மாற்றத்தை மருத்துவர் பார்க்க உதவும். | | |
| 52 | `follow_ups.json` fasting_sugar_repeat.name_ta | வெறும் வயிற்று இரத்த சர்க்கரை (மீண்டும் பரிசோதிக்க) | | |
| 53 | `follow_ups.json` fasting_sugar_repeat.timing_ta | வழக்கமாக அடுத்த HbA1c பரிசோதனையுடன் மீண்டும் பார்க்கலாம், அல்லது மருத்துவர் சொல்லும் நேரத்தில். | | |
| 54 | `follow_ups.json` fasting_sugar_repeat.reason_ta | வெறும் வயிற்று இரத்த சர்க்கரை 8 முதல் 10 மணி நேரம் சாப்பிடாமல் இருக்கும் நிலையில் உள்ள சர்க்கரை அளவைக் காட்டுகிறது. தற்போதைய சிகிச்சையை மருத்துவர் பார்க்க இது உதவும். | | |
| 55 | `follow_ups.json` thyroid_repeat.name_ta | TSH மற்றும் Free T4 (மீண்டும் பரிசோதிக்க) | | |
| 56 | `follow_ups.json` thyroid_repeat.timing_ta | வழக்கமாக 6 முதல் 8 வாரங்களில் மீண்டும் பரிசோதிக்கலாம், அல்லது மருத்துவர் சொல்லும் நேரத்தில். | | |
| 57 | `follow_ups.json` thyroid_repeat.reason_ta | தைராய்டு மருந்து TSH மற்றும் Free T4 இரத்த பரிசோதனைகளை மீண்டும் செய்த பிறகு மருத்துவரால் மட்டுமே சரிசெய்யப்படும். மீண்டும் பரிசோதிப்பது திட்டத்தை மருத்துவர் பார்க்க உதவும். | | |
| 58 | `follow_ups.json` anemia_workup.name_ta | முழு இரத்த எண்ணிக்கை, இரும்பு மற்றும் வைட்டமின் B12 பரிசோதனை | | |
| 59 | `follow_ups.json` anemia_workup.timing_ta | இதை எப்போது செய்ய வேண்டும் என்று மருத்துவரிடம் கேளுங்கள்; பெரும்பாலும் அடுத்த வருகையில் செய்யலாம். | | |
| 60 | `follow_ups.json` anemia_workup.reason_ta | ஹீமோகுளோபின் குறைவுக்கு பல காரணங்கள் இருக்கலாம். அதனால் மருத்துவர் இரத்த எண்ணிக்கை, இரும்பு மற்றும் வைட்டமின் B12 அளவைப் பார்க்க விரும்பலாம். | | |
| 61 | `follow_ups.json` kidney_panel.name_ta | சிறுநீரக பரிசோதனை: கிரியேட்டினின், eGFR மற்றும் சிறுநீர் ஆல்புமின் | | |
| 62 | `follow_ups.json` kidney_panel.timing_ta | வழக்கமாக 3 முதல் 12 மாதங்களுக்கு ஒருமுறை, அல்லது மருத்துவர் சொல்லும் நேரத்தில் பார்க்கலாம். | | |
| 63 | `follow_ups.json` kidney_panel.reason_ta | சிறுநீரக செயல்பாட்டைத் தொடர்ந்து பார்ப்பதால் மருத்துவர் மருந்துகளை பாதுகாப்பாக பராமரிக்க முடியும். | | |
| 64 | `follow_ups.json` creatinine_followup.name_ta | சிறுநீரக செயல்பாடு (கிரியேட்டினின் மற்றும் eGFR மீண்டும் பரிசோதிக்க) | | |
| 65 | `follow_ups.json` creatinine_followup.timing_ta | எப்போது மீண்டும் பரிசோதிக்க வேண்டும் என்று மருத்துவரிடம் கேளுங்கள்; பெரும்பாலும் சில வாரங்களில். | | |
| 66 | `follow_ups.json` creatinine_followup.reason_ta | கிரியேட்டினின் மற்றும் eGFR சிறுநீரகம் எவ்வளவு நன்றாக வடிகட்டுகிறது என்பதைக் காட்டுகின்றன. மீண்டும் பரிசோதித்தால் மாற்றத்தை மருத்துவர் பார்க்க முடியும். | | |
| 67 | `follow_ups.json` lipid_panel.name_ta | கொழுப்பு பரிசோதனை (மீண்டும்) | | |
| 68 | `follow_ups.json` lipid_panel.timing_ta | வழக்கமாக சுமார் 3 முதல் 6 மாதங்களில் மீண்டும் பரிசோதிக்கலாம், அல்லது மருத்துவர் சொல்லும் நேரத்தில். | | |
| 69 | `follow_ups.json` lipid_panel.reason_ta | LDL மற்றும் டிரைகிளிசரைடு அளவுகள் இதய ஆரோக்கியத்தையும் தற்போதைய மருந்துகளையும் மருத்துவர் பார்க்க உதவும். | | |
| 70 | `follow_ups.json` vitamin_d_repeat.name_ta | வைட்டமின் D (25-OH) (மீண்டும்) | | |
| 71 | `follow_ups.json` vitamin_d_repeat.timing_ta | வழக்கமாக சுமார் 3 மாதங்களில் மீண்டும் பரிசோதிக்கலாம், அல்லது மருத்துவர் சொல்லும் நேரத்தில். | | |
| 72 | `follow_ups.json` vitamin_d_repeat.reason_ta | வைட்டமின் D அளவு தற்போதைய சப்ளிமெண்ட் திட்டம் உதவுகிறதா என்பதைக் காட்டுகிறது. | | |
| 73 | `follow_ups.json` nsaid_kidney_check.name_ta | NSAID மருந்து உபயோகிக்கும் முன் சிறுநீரக பரிசோதனை | | |
| 74 | `follow_ups.json` nsaid_kidney_check.timing_ta | NSAID மருந்தைத் தொடங்கும் முன் மருத்துவரிடம் பேசுங்கள்; மருத்துவர் சொல்லும் நேரத்தில் சிறுநீரக செயல்பாட்டைப் பரிசோதிக்கவும். | | |
| 75 | `follow_ups.json` nsaid_kidney_check.reason_ta | NSAID மருந்துகள் சிறுநீரக இரத்த ஓட்டத்தைக் குறைக்கலாம். அதனால் சிறுநீரக நோய் இருந்தால் செயல்பாட்டைப் பரிசோதிக்க வேண்டும். | | |

## Sign-off

| Role | Name | Date | Signature / note |
|------|------|------|------------------|
| Clinical reviewer (doctor / pharmacist) | | | |
| Product owner | | | |

How to clear the notice:

1. Reviewer fills `reviewed_by` and `reviewed_at` (YYYY-MM-DD) on each reviewed item in the source files.
2. Update the review columns above and keep this file in the release record.
3. Run `python scripts/ingest_kb.py` from `apps/api` so `knowledge_chunks.reviewed_by/reviewed_at` are refreshed.
4. Deploy; the care plan, trends and medicine-safety responses stop returning the notice for fully reviewed data.
