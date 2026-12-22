# Consent Notice (Standalone)

**Notice version: `2026-12-22`**  
The app shows this notice before first use and records acceptance against this
version in the `consents` table. If the notice changes, the version string in
`CONSENT_NOTICE_VERSION` and this file must be updated together; older grants
are then inactive until the user accepts the new notice.

## English

**Why we store your data.** Arogya Brain helps your family read lab reports,
track trends, check medicine safety and prepare questions for your doctor. It
is guidance only, not a diagnosis. Arogya Brain never diagnoses, prescribes or
changes a dose.

**What is stored.** Your login email and family membership; family member
profiles, uploaded reports and extracted values; medicines, reminders and
emergency summary links you create; consent records and security logs. Health
data is not kept in browser local storage. Your login token stays in this
browser session only.

**How long data is kept.** Health records stay until you delete them or your
account. A family owner can choose to delete the raw uploaded file
automatically after OCR, keeping only the extracted text and values. Deleting
your account removes database rows, stored files and embeddings.

**Your choices and rights.** You can withdraw consent at any time in Settings.
Withdrawal stops further use for this app; you can still export or delete your
data. You can ask for a copy of your data (Export) or erasure (Delete account
and data), request correction, and contact the Grievance Officer. You can
complain to the Data Protection Board of India.

**Who processes data.** Supabase hosts the database, Storage and Auth in the
configured project region. External LLM providers (Gemini/Groq) are disabled
by default; health text is not sent to them unless the deployment explicitly
enables `ALLOW_EXTERNAL_LLM` after a privacy assessment. Redis is used only
for rate-limit counters. We do not sell data or use it for advertising.

**Emergency links.** An emergency summary link is public to anyone who has
the link or QR code until it expires (default 24 hours) or the owner revokes
it. Every access is logged. Do not share it more widely than needed.

**Contact.** Data Protection / Grievance Officer: [name, email, phone,
address — fill before launch]. In a medical emergency in India call 108 or 112.

## தமிழ் (Tamil)

**உங்கள் தரவை ஏன் சேமிக்கிறோம்.** ஆரோக்யா பிரைன் உங்கள் குடும்பத்தின்
அறிக்கைகளைப் படிக்கவும், மாற்றங்களைக் கண்காணிக்கவும், மருந்து பாதுகாப்பைச்
சரிபார்க்கவும், மருத்துவரிடம் கேட்க வேண்டிய கேள்விகளைத் தயாரிக்கவும்
உதவுகிறது. இது வழிகாட்டி மட்டுமே; நோய் கண்டறிதல் அல்ல. ஆரோக்யா பிரைன்
ஒருபோதும் நோய் கண்டறியாது, மருந்து எழுதாது, அளவை மாற்றாது.

**எவை சேமிக்கப்படுகின்றன.** உங்கள் உள்நுழைவு மின்னஞ்சல் மற்றும் குடும்ப
உறுப்பினர் பங்கு; குடும்ப உறுப்பினர் சுயவிவரங்கள், பதிவேற்றிய அறிக்கைகள்
மற்றும் எடுக்கப்பட்ட மதிப்புகள்; மருந்துகள், நினைவூட்டல்கள் மற்றும் நீங்கள்
உருவாக்கும் அவசர சுருக்க இணைப்புகள்; ஒப்புதல் பதிவுகள் மற்றும் பாதுகாப்பு
பதிவுகள். சுகாதார தரவு உலாவியின் நிரந்தர சேமிப்பில் வைக்கப்படவில்லை.
உள்நுழைவு டோக்கன் இந்த உலாவி அமர்வில் மட்டுமே இருக்கும்.

**தரவு எவ்வளவு காலம் வைக்கப்படும்.** நீங்கள் அழிக்கும் வரை அல்லது கணக்கை
நீக்கும் வரை சுகாதார பதிவுகள் இருக்கும். குடும்ப உரிமையாளர், OCR முடிந்த
பிறகு பதிவேற்றிய மூல கோப்பை தானாக நீக்கத் தேர்வு செய்யலாம்; எடுக்கப்பட்ட
உரை மற்றும் மதிப்புகள் மட்டும் இருக்கும். கணக்கை நீக்கினால் வரிசைகள்,
சேமித்த கோப்புகள் மற்றும் embeddings நீக்கப்படும்.

**உங்கள் தேர்வுகளும் உரிமைகளும்.** எந்த நேரத்திலும் அமைப்புகளில்
ஒப்புதலை வாபஸ் பெறலாம். வாபஸ் பெற்றால் இந்த செயலுக்கான பயன்பாடு நிற்கும்;
தரவை ஏற்றுமதி செய்யவோ நீக்கவோ முடியும். உங்கள் தரவின் நகலை (ஏற்றுமதி)
கேட்கலாம் அல்லது அழிக்கச் சொல்லலாம் (கணக்கையும் தரவையும் நீக்கு), திருத்தம்
கேட்கலாம், மற்றும் குறைதீர் அதிகாரியைத் தொடர்பு கொள்ளலாம். இந்திய தரவு
பாதுகாப்பு வாரியத்தில் புகார் செய்யலாம்.

**யார் தரவை செயலாக்குகிறார்கள்.** Supabase தரவுத்தளம், Storage மற்றும்
Auth-ஐ அமைக்கப்பட்ட பிராந்தியத்தில் வழங்குகிறது. வெளிப்புற LLM வழங்குநர்கள்
(Gemini/Groq) இயல்பாகவே முடக்கப்பட்டுள்ளனர்; தனியுரிமை மதிப்பீட்டிற்குப்
பிறகு `ALLOW_EXTERNAL_LLM` ஐ வெளிப்படையாக இயக்கினால் ஒழிய சுகாதார உரை
அவர்களுக்கு அனுப்பப்படாது. Redis விகித வரம்பு எண்ணிக்கைகளுக்கு மட்டுமே
பயன்படும். நாங்கள் தரவை விற்கவோ விளம்பரத்திற்குப் பயன்படுத்தவோ மாட்டோம்.

**அவசர இணைப்புகள்.** அவசர சுருக்க இணைப்பு அல்லது QR குறியீடு உள்ள யாருக்கும்
அது காலாவதியாகும் வரை (இயல்பாக 24 மணி நேரம்) அல்லது உரிமையாளர் வாபஸ்
பெறும் வரை திறந்ததாக இருக்கும். ஒவ்வொரு அணுகலும் பதிவு செய்யப்படும்.
தேவையான அளவுக்கு மேல் பகிர வேண்டாம்.

**தொடர்பு.** தரவு பாதுகாப்பு / குறைதீர் அதிகாரி: [பெயர், மின்னஞ்சல், தொலைபேசி,
முகவரி — வெளியீட்டிற்கு முன் நிரப்பவும்]. அவசர மருத்துவ நிலையில் இந்தியாவில்
108 அல்லது 112 ஐ அழையுங்கள்.

## Version history

| Notice version | Date | Change |
|----------------|------|--------|
| `2026-12-22` | 2026-12-22 | First DPDP versioned notice (consent rows, withdrawal, retention choice, external LLM off by default). |
