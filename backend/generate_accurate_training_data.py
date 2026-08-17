"""
generate_accurate_training_data.py
------------------------------------
Generates HIGH-QUALITY instruction-tuning data from Indian legal documents.

Instead of generic "explain this provision" pairs, this creates:
  1. Specific citizen-facing Q&A pairs per legal topic type
     (rights, duties, penalties, procedures, eligibility, timeframes)
  2. Multilingual instruction variants (Tamil/Hindi/Malayalam questions)
  3. Factual accuracy pairs for key legal facts (gratuity, maternity, etc.)
  4. Negative / "I don't know" pairs to prevent hallucination

Output: backend/training_data_v2.jsonl  (replaces training_data.jsonl)
"""

import os, json, re, sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
DATA_DIR    = os.path.join(SCRIPT_DIR, "data")
OUTPUT_PATH = os.path.join(SCRIPT_DIR, "training_data.jsonl")

CHUNK_SIZE    = 1000
CHUNK_OVERLAP = 150

# ─────────────────────────────────────────────────────────────────────────────
# SECTION A: Factual hardcoded Q&A pairs (highest accuracy, highest priority)
# These cover the most frequently asked Indian legal questions.
# ─────────────────────────────────────────────────────────────────────────────
FACTUAL_QA = [
    # ── Gratuity ──────────────────────────────────────────────────────────────
    {
        "instruction": "How is gratuity calculated in India?",
        "input": "",
        "output": (
            "Gratuity is calculated using this formula:\n"
            "Gratuity = (Last drawn salary × 15 / 26) × Number of completed years of service\n\n"
            "Key points:\n"
            "• You must have worked continuously for at least 5 years to be eligible\n"
            "• 'Last drawn salary' means Basic Pay + Dearness Allowance\n"
            "• 15 days' salary is paid for each year of service\n"
            "• 26 is used because there are 26 working days in a month\n"
            "• Maximum gratuity payable is ₹20 lakh\n"
            "• Gratuity is fully exempt from income tax up to ₹20 lakh for government employees, "
            "and up to ₹20 lakh for private sector employees covered under the Payment of Gratuity Act"
        ),
    },
    {
        "instruction": "What is the minimum service period to get gratuity?",
        "input": "",
        "output": (
            "You must complete at least 5 years of continuous service with the same employer to be eligible for gratuity.\n\n"
            "Exceptions:\n"
            "• If you die or become disabled due to an accident or disease, gratuity is payable even before 5 years\n"
            "• In such cases, the nominee or legal heir receives the gratuity\n\n"
            "The Payment of Gratuity Act, 1972 governs this for establishments with 10 or more employees."
        ),
    },
    # ── Maternity Benefit ─────────────────────────────────────────────────────
    {
        "instruction": "How many days of maternity leave is a woman entitled to in India?",
        "input": "",
        "output": (
            "Under the Maternity Benefit Act, 1961 (amended 2017):\n\n"
            "• 26 weeks (182 days) paid maternity leave for women with fewer than 2 surviving children\n"
            "• 12 weeks (84 days) paid leave for women who already have 2 or more children\n"
            "• 12 weeks for adoptive mothers (child below 3 months) and commissioning mothers\n\n"
            "Eligibility: You must have worked in the establishment for at least 80 days in the 12 months before your expected delivery date.\n\n"
            "It applies to all establishments with 10 or more employees."
        ),
    },
    {
        "instruction": "Can an employer dismiss a pregnant woman from her job?",
        "input": "",
        "output": (
            "No. Under the Maternity Benefit Act, 1961:\n\n"
            "• An employer CANNOT discharge or dismiss a woman during her maternity leave period\n"
            "• An employer CANNOT give her notice of dismissal that expires during her maternity leave\n"
            "• Dismissing a woman because of her pregnancy is illegal\n\n"
            "Penalty for the employer: Imprisonment up to 1 year, or fine up to ₹5,000, or both.\n\n"
            "If dismissed unfairly, the woman can approach the Labour Commissioner or file a complaint with the court."
        ),
    },
    # ── Minimum Wages ─────────────────────────────────────────────────────────
    {
        "instruction": "What are minimum wages in India?",
        "input": "",
        "output": (
            "Minimum wages in India are fixed by Central or State Governments under the Code on Wages, 2019:\n\n"
            "• The Central Government sets the Floor Wage (minimum floor below which no state can go)\n"
            "• Each State/UT sets its own minimum wages for different categories of employment\n"
            "• Minimum wages vary by skill level: Unskilled, Semi-skilled, Skilled, Highly Skilled\n"
            "• They are revised periodically (usually every 5 years, with variable DA allowance)\n\n"
            "Penalty for employers who pay below minimum wages:\n"
            "• Fine up to ₹50,000 for first offence\n"
            "• Fine up to ₹1 lakh and/or imprisonment up to 3 months for repeat offences"
        ),
    },
    # ── POSH / Sexual Harassment ───────────────────────────────────────────────
    {
        "instruction": "What should I do if I face sexual harassment at my workplace?",
        "input": "",
        "output": (
            "Under the Sexual Harassment of Women at Workplace Act, 2013 (POSH Act):\n\n"
            "Steps to take:\n"
            "1. File a written complaint with your company's Internal Complaints Committee (ICC) within 3 months of the incident\n"
            "2. If your employer has fewer than 10 employees, or you are a domestic worker, approach the Local Complaints Committee (LCC) at your District\n"
            "3. The ICC/LCC must complete the inquiry within 60 days\n\n"
            "Your rights:\n"
            "• You can request a transfer or leave during the inquiry\n"
            "• Your identity is kept confidential throughout the process\n"
            "• Retaliation against you for filing a complaint is prohibited\n\n"
            "Every employer with 10+ employees MUST have an ICC. If they don't, they can be fined up to ₹50,000."
        ),
    },
    {
        "instruction": "What is the Internal Complaints Committee (ICC)?",
        "input": "",
        "output": (
            "The Internal Complaints Committee (ICC) is a mandatory body that every employer with 10 or more employees must set up under the POSH Act, 2013.\n\n"
            "Composition of ICC:\n"
            "• A senior female employee as Presiding Officer\n"
            "• At least 2 other employees (preferably committed to women's causes)\n"
            "• 1 external member from an NGO or association committed to women's rights\n"
            "• At least half the members must be women\n\n"
            "Responsibilities:\n"
            "• Receive and inquire into sexual harassment complaints\n"
            "• Complete inquiry within 60 days\n"
            "• Submit report to employer within 10 days after inquiry\n"
            "• Maintain confidentiality throughout"
        ),
    },
    # ── Child Labour ───────────────────────────────────────────────────────────
    {
        "instruction": "What is the legal age for employment of children in India?",
        "input": "",
        "output": (
            "Under the Child Labour (Prohibition and Regulation) Amendment Act, 2016:\n\n"
            "• Children below 14 years: Completely prohibited from employment in any occupation or process\n"
            "• Children aged 14–18 (adolescents): Prohibited from working in hazardous occupations and processes\n"
            "• Exception: Children below 14 can work in family businesses (non-hazardous), entertainment industry with safeguards, or as artists\n\n"
            "Penalties for employers:\n"
            "• First offence: Imprisonment of 6 months to 2 years, and/or fine of ₹20,000 to ₹50,000\n"
            "• Repeat offence: Imprisonment of 1 to 3 years\n\n"
            "All districts have a District Magistrate who can inspect workplaces for child labour violations."
        ),
    },
    # ── IBC / Insolvency ─────────────────────────────────────────────────────
    {
        "instruction": "What is the Corporate Insolvency Resolution Process (CIRP) in India?",
        "input": "",
        "output": (
            "The Corporate Insolvency Resolution Process (CIRP) is the process under the Insolvency and Bankruptcy Code, 2016 (IBC) to resolve insolvency of a company:\n\n"
            "Who can initiate CIRP:\n"
            "• A Financial Creditor (e.g., bank) with a default of ₹1 crore or more\n"
            "• An Operational Creditor (e.g., supplier) after a 10-day demand notice\n"
            "• The Corporate Debtor (company) itself\n\n"
            "Timeline:\n"
            "• CIRP must be completed within 180 days (extendable by 90 days, maximum 330 days)\n"
            "• A Resolution Professional (RP) is appointed to manage the company\n"
            "• A Committee of Creditors (CoC) takes decisions by 66% vote\n\n"
            "Outcomes: Approval of a Resolution Plan, or Liquidation if no plan is approved"
        ),
    },
    # ── Bonus ─────────────────────────────────────────────────────────────────
    {
        "instruction": "Am I entitled to a bonus from my employer?",
        "input": "",
        "output": (
            "Yes, under the Code on Wages, 2019 (which subsumes the Payment of Bonus Act):\n\n"
            "Eligibility:\n"
            "• Employees drawing salary up to ₹21,000 per month are eligible\n"
            "• You must have worked for at least 30 working days in the accounting year\n\n"
            "Bonus amount:\n"
            "• Minimum bonus: 8.33% of annual salary (or ₹100, whichever is higher)\n"
            "• Maximum bonus: 20% of annual salary\n\n"
            "Payment timeline:\n"
            "• Bonus must be paid within 8 months from the close of the accounting year\n"
            "• It must be directly credited to the employee's bank account\n\n"
            "Applies to establishments with 20 or more employees."
        ),
    },
    # ── Contract Labour ────────────────────────────────────────────────────────
    {
        "instruction": "What are the rights of contract workers in India?",
        "input": "",
        "output": (
            "Under the Contract Labour (Regulation and Abolition) Act, 1970, contract workers have these rights:\n\n"
            "• Right to equal pay: Same wages as regular employees doing similar work\n"
            "• Canteen and rest room facilities if 100+ contract workers are employed\n"
            "• First aid facilities must be provided\n"
            "• Contractor must pay wages on time (by 7th or 10th of following month)\n"
            "• If contractor fails to pay, the principal employer is liable to pay\n"
            "• Provident Fund and ESI contributions must be made\n\n"
            "Registration:\n"
            "• Every contractor employing 20+ workers must obtain a licence\n"
            "• Principal employers with 20+ contract workers must register with the licensing authority"
        ),
    },
    # ── Industrial Disputes ────────────────────────────────────────────────────
    {
        "instruction": "What compensation am I entitled to if I am retrenched from my job?",
        "input": "",
        "output": (
            "Under the Industrial Disputes Act, 1947:\n\n"
            "Retrenchment compensation:\n"
            "• 15 days' average pay for every completed year of continuous service\n"
            "• Minimum 1 month's notice or pay in lieu of notice\n\n"
            "Eligibility: You must have worked continuously for at least 1 year\n\n"
            "Procedure (for establishments with 100+ workers):\n"
            "• Employer must give 3 months' notice or pay in lieu\n"
            "• Prior Government permission is required\n"
            "• Last in, first out (LIFO) rule applies — the last hired should be retrenched first\n\n"
            "If retrenched illegally, you can approach the Labour Court for reinstatement with back wages."
        ),
    },
    # ── Payment of Wages ──────────────────────────────────────────────────────
    {
        "instruction": "What deductions can my employer legally make from my salary?",
        "input": "",
        "output": (
            "Under the Code on Wages, 2019, an employer can only make these authorized deductions from your salary:\n\n"
            "Permitted deductions:\n"
            "• Fines (must be intimated in advance, cannot exceed 3% of wages in a month)\n"
            "• Absence from duty\n"
            "• Damage or loss of goods caused by the employee (after due inquiry)\n"
            "• Housing accommodation provided by employer\n"
            "• Recovery of advance given to employee\n"
            "• Provident Fund contributions\n"
            "• ESI (Employee State Insurance) contributions\n"
            "• Income Tax deducted at source (TDS)\n\n"
            "Total deductions cannot exceed 50% of your wages in any wage period.\n\n"
            "Illegal deductions: An employer cannot deduct wages as punishment or for joining a trade union."
        ),
    },
    # ── Apprentices ────────────────────────────────────────────────────────────
    {
        "instruction": "What are the rights of an apprentice in India?",
        "input": "",
        "output": (
            "Under the Apprentices Act, 1961, apprentices have these rights:\n\n"
            "• Stipend: Every apprentice must be paid a stipend (minimum rates notified by Government)\n"
            "• Working hours: Maximum 8 hours per day, 48 hours per week\n"
            "• No overtime unless paid at double the ordinary rate (only after 18 years of age)\n"
            "• Practical training as per the approved syllabus\n"
            "• Theoretical/classroom instruction included in training period\n"
            "• Annual leave: 1 day for every 11 days of practical training\n"
            "• Casual and medical leave as prescribed\n\n"
            "Employer obligations:\n"
            "• Provide adequate tools, equipment, and facilities for training\n"
            "• Ensure safe working conditions\n"
            "• Issue a certificate of completion at the end of the apprenticeship"
        ),
    },
    # ── Migrant Workers ───────────────────────────────────────────────────────
    {
        "instruction": "What are the rights of inter-state migrant workers in India?",
        "input": "",
        "output": (
            "Under the Inter-State Migrant Workmen Act, 1979, migrant workers have these rights:\n\n"
            "• Equal wages: Same wages as local workers for the same work\n"
            "• Displacement allowance: A one-time payment equal to 50% of monthly wages when first recruited\n"
            "• Journey allowance: Employer must pay for travel to and from home state (once a year)\n"
            "• Suitable accommodation, food, and drinking water at worksite\n"
            "• Medical facilities\n"
            "• Protection under Workmen's Compensation Act for injuries\n\n"
            "Contractor obligations:\n"
            "• Must obtain a licence to recruit migrant workers\n"
            "• Must maintain a register of all migrant workers employed\n"
            "• Must give 14 days' notice of dismissal\n\n"
            "Applies to establishments employing 5 or more inter-state migrant workers."
        ),
    },
    # ── Consumer Rights ───────────────────────────────────────────────────────
    {
        "instruction": "What are my rights as a consumer in India?",
        "input": "",
        "output": (
            "Under the Consumer Protection Act, 2019, you have 6 fundamental consumer rights:\n\n"
            "1. Right to Safety — protection from hazardous goods and services\n"
            "2. Right to Information — honest information about quality, quantity, price\n"
            "3. Right to Choose — access to variety of goods at competitive prices\n"
            "4. Right to be Heard — your complaint must be heard and addressed\n"
            "5. Right to Redressal — right to seek compensation for unfair trade practices\n"
            "6. Right to Consumer Education — right to know about consumer rights\n\n"
            "Where to file a complaint:\n"
            "• District Consumer Commission: Claims up to ₹50 lakh\n"
            "• State Consumer Commission: Claims from ₹50 lakh to ₹2 crore\n"
            "• National Consumer Commission: Claims above ₹2 crore\n"
            "• Online: consumerhelpline.gov.in or National Consumer Helpline 1915"
        ),
    },
    # ── LLP ──────────────────────────────────────────────────────────────────
    {
        "instruction": "What is a Limited Liability Partnership (LLP) in India?",
        "input": "",
        "output": (
            "An LLP (Limited Liability Partnership) under the LLP Act, 2008 is a hybrid business structure:\n\n"
            "Key features:\n"
            "• Partners have limited liability — they are not personally liable for the LLP's debts\n"
            "• It is a separate legal entity (like a company)\n"
            "• Minimum 2 partners required; no maximum limit\n"
            "• At least 2 Designated Partners must be individuals; one must be an Indian resident\n"
            "• Registered with the Ministry of Corporate Affairs (MCA)\n\n"
            "Advantages over traditional partnership:\n"
            "• Partners' personal assets are protected\n"
            "• Easier to admit/remove partners\n"
            "• Less compliance than a private limited company\n\n"
            "LLP must file annual returns and financial statements with the Registrar of Companies."
        ),
    },
    # ── Tamil Nadu Labour Welfare Fund ────────────────────────────────────────
    {
        "instruction": "What is the Tamil Nadu Labour Welfare Fund?",
        "input": "",
        "output": (
            "The Tamil Nadu Labour Welfare Fund Act, 1972 establishes a welfare fund for workers in Tamil Nadu:\n\n"
            "• Contributions are made by both employers and employees\n"
            "• The fund provides welfare amenities like housing, education, medical assistance, and recreation\n"
            "• Managed by the Tamil Nadu Labour Welfare Board\n\n"
            "Contribution rates (latest notified rates):\n"
            "• Employee contribution: ₹20 per year\n"
            "• Employer contribution: ₹40 per year (double the employee contribution)\n\n"
            "Benefits available to registered workers:\n"
            "• Scholarships for workers' children\n"
            "• Financial assistance for marriage/funeral\n"
            "• Medical assistance\n"
            "• Housing loans at subsidized rates"
        ),
    },
    # ── Fundamental Rights (Constitution) ─────────────────────────────────────
    {
        "instruction": "What are the fundamental rights of Indian citizens?",
        "input": "",
        "output": (
            "The Constitution of India guarantees 6 Fundamental Rights to all citizens:\n\n"
            "1. Right to Equality (Articles 14–18)\n"
            "   • Equality before law\n"
            "   • No discrimination on grounds of religion, race, caste, sex, or birth place\n"
            "   • Equal opportunity in public employment\n"
            "   • Abolition of untouchability\n\n"
            "2. Right to Freedom (Articles 19–22)\n"
            "   • Freedom of speech and expression\n"
            "   • Freedom of assembly, movement, residence, and profession\n"
            "   • Protection against arbitrary arrest\n\n"
            "3. Right against Exploitation (Articles 23–24)\n"
            "   • Prohibition of human trafficking and forced labour\n"
            "   • Prohibition of child labour in factories/hazardous work\n\n"
            "4. Right to Freedom of Religion (Articles 25–28)\n\n"
            "5. Cultural and Educational Rights (Articles 29–30)\n\n"
            "6. Right to Constitutional Remedies (Article 32)\n"
            "   • Right to move the Supreme Court to enforce Fundamental Rights"
        ),
    },
    # ── Tamil language Q&A ────────────────────────────────────────────────────
    {
        "instruction": "குழந்தை தொழிலாளர் சட்டம் என்ன சொல்கிறது?",
        "input": "",
        "output": (
            "குழந்தை தொழிலாளர் (தடை மற்றும் ஒழுங்குமுறை) திருத்தச் சட்டம், 2016 கூறுவது:\n\n"
            "• 14 வயதுக்கு கீழ் உள்ள குழந்தைகளை எந்த வேலையிலும் நியமிக்கக்கூடாது\n"
            "• 14-18 வயது இளைஞர்களை ஆபத்தான தொழில்களில் நியமிக்கக்கூடாது\n"
            "• மீறும் முதலாளிக்கு 6 மாதம் முதல் 2 ஆண்டுகள் வரை சிறை தண்டனை விதிக்கலாம்\n"
            "• ₹20,000 முதல் ₹50,000 வரை அபராதம் விதிக்கலாம்\n\n"
            "விதிவிலக்குகள்:\n"
            "• குடும்ப தொழில்களில் (ஆபத்தற்றவை) குழந்தைகள் உதவலாம்\n"
            "• திரைப்படம்/கலை துறையில் சட்டப்படியான பாதுகாப்புடன் வேலை செய்யலாம்"
        ),
    },
    {
        "instruction": "தாய்மை சலுகை என்றால் என்ன? எத்தனை நாட்கள் விடுப்பு கிடைக்கும்?",
        "input": "",
        "output": (
            "தாய்மை சலுகைச் சட்டம், 1961 (2017ல் திருத்தப்பட்டது) படி:\n\n"
            "• 2 குழந்தைகளுக்கும் குறைவாக உள்ள பெண்களுக்கு: 26 வாரங்கள் (182 நாட்கள்) ஊதிய விடுப்பு\n"
            "• 2 அல்லது அதிக குழந்தைகள் உள்ள பெண்களுக்கு: 12 வாரங்கள் (84 நாட்கள்) விடுப்பு\n"
            "• தத்தெடுக்கும் தாய்மார்களுக்கும் 12 வாரங்கள் விடுப்பு\n\n"
            "தகுதி:\n"
            "• பிரசவத்திற்கு 12 மாதங்கள் முன்பு குறைந்தது 80 நாட்கள் வேலை செய்திருக்க வேண்டும்\n"
            "• 10 அல்லது அதிக பணியாளர்கள் உள்ள நிறுவனங்களுக்கு பொருந்தும்\n\n"
            "முதலாளி கர்ப்பிணி பெண்ணை பணியிலிருந்து நீக்கினால் சட்டப்படி தண்டிக்கப்படுவார்."
        ),
    },
    {
        "instruction": "இந்தியாவில் தொழிலாளர் குறைந்தபட்ச ஊதியம் என்ன?",
        "input": "",
        "output": (
            "குறைந்தபட்ச ஊதியம் கோட் ஆன் வேஜஸ், 2019 மூலம் நிர்ணயிக்கப்படுகிறது:\n\n"
            "• மத்திய அரசு தேசிய மாடல் ஊதியம் (Floor Wage) நிர்ணயிக்கிறது\n"
            "• மாநில அரசுகள் அந்தந்த மாநிலத்திற்கான குறைந்தபட்ச ஊதியம் நிர்ணயிக்கின்றன\n"
            "• திறன் அடிப்படையில் வகைப்படுத்தல்: திறமையற்ற, அரை-திறமை, திறமை, மிக-திறமை\n"
            "• ஒவ்வொரு 5 ஆண்டுக்கும் ஒரு முறை திருத்தம் செய்யப்படும்\n\n"
            "குறைந்தபட்ச ஊதியத்தை விட குறைவாக கொடுக்கும் முதலாளிக்கு:\n"
            "• முதல் குற்றம்: ₹50,000 வரை அபராதம்\n"
            "• மீண்டும் குற்றம் செய்தால்: ₹1 லட்சம் மற்றும்/அல்லது 3 மாத சிறை"
        ),
    },
    {
        "instruction": "பணிநீக்கம் செய்யப்பட்டால் என்ன நஷ்டஈடு கிடைக்கும்?",
        "input": "",
        "output": (
            "தொழிலாளர் சர்ச்சைகள் சட்டம், 1947 படி:\n\n"
            "பணிநீக்க நஷ்டஈடு:\n"
            "• ஒவ்வொரு முழு வருட சேவைக்கும் 15 நாள் சராசரி சம்பளம்\n"
            "• குறைந்தது 1 மாத முன்னறிவிப்பு அல்லது அதற்கான ஊதியம்\n\n"
            "தகுதி: குறைந்தது 1 ஆண்டு தொடர்ந்து வேலை செய்திருக்க வேண்டும்\n\n"
            "100+ பணியாளர்கள் உள்ள நிறுவனங்களில்:\n"
            "• 3 மாத முன்னறிவிப்பு அல்லது ஊதியம் தேவை\n"
            "• அரசு அனுமதி பெற வேண்டும்\n"
            "• கடைசியில் சேர்ந்தவர் முதலில் நீக்கப்பட வேண்டும் (LIFO விதி)\n\n"
            "சட்டவிரோதமாக நீக்கினால் தொழிலாளர் நீதிமன்றத்தில் மனு செய்யலாம்."
        ),
    },
    # ── Hindi Q&A ─────────────────────────────────────────────────────────────
    {
        "instruction": "भारत में न्यूनतम मजदूरी क्या है?",
        "input": "",
        "output": (
            "कोड ऑन वेजेज 2019 के तहत:\n\n"
            "• केंद्र सरकार एक राष्ट्रीय न्यूनतम मजदूरी (Floor Wage) तय करती है\n"
            "• राज्य सरकारें अपने-अपने राज्य के लिए न्यूनतम मजदूरी तय करती हैं\n"
            "• कौशल के आधार पर वर्गीकरण: अकुशल, अर्ध-कुशल, कुशल, अत्यधिक कुशल\n"
            "• हर 5 साल में संशोधन किया जाता है\n\n"
            "न्यूनतम मजदूरी से कम देने पर दंड:\n"
            "• पहली बार: ₹50,000 तक जुर्माना\n"
            "• दोबारा उल्लंघन: ₹1 लाख जुर्माना और/या 3 महीने की जेल"
        ),
    },
    {
        "instruction": "मातृत्व अवकाश कितने दिनों का होता है?",
        "input": "",
        "output": (
            "मातृत्व लाभ अधिनियम, 1961 (2017 में संशोधित) के अनुसार:\n\n"
            "• 2 से कम जीवित बच्चों वाली महिला: 26 सप्ताह (182 दिन) का भुगतान सहित अवकाश\n"
            "• 2 या अधिक बच्चों वाली महिला: 12 सप्ताह (84 दिन) का अवकाश\n"
            "• गोद लेने वाली माताओं के लिए भी 12 सप्ताह का अवकाश\n\n"
            "पात्रता:\n"
            "• प्रसव से 12 महीने पहले कम से कम 80 दिन काम किया हो\n"
            "• 10 या अधिक कर्मचारियों वाले प्रतिष्ठान पर लागू होता है\n\n"
            "नियोक्ता गर्भवती महिला को नौकरी से नहीं निकाल सकता।"
        ),
    },
    # ── Malayalam Q&A ─────────────────────────────────────────────────────────
    {
        "instruction": "ഗ്രാറ്റുവിറ്റി എങ്ങനെ കണക്കാക്കും?",
        "input": "",
        "output": (
            "ഗ്രാറ്റുവിറ്റി ആക്ട്, 1972 പ്രകാരം:\n\n"
            "ഫോർമുല: ഗ്രാറ്റുവിറ്റി = (അവസാന ശമ്പളം × 15 / 26) × സേവന വർഷങ്ങൾ\n\n"
            "• ചുരുങ്ങിയത് 5 വർഷം തുടർ സേവനം ആവശ്യം\n"
            "• 'അവസാന ശമ്പളം' = അടിസ്ഥാന ശമ്പളം + DA\n"
            "• ഓരോ വർഷ സേവനത്തിനും 15 ദിവസത്തെ ശമ്പളം\n"
            "• 26 — ഒരു മാസത്തിലെ ജോലി ദിവസങ്ങൾ\n"
            "• പരമാവധി ₹20 ലക്ഷം ഗ്രാറ്റുവിറ്റി ലഭിക്കും\n\n"
            "മരണം അല്ലെങ്കിൽ അംഗഭംഗം സംഭവിച്ചാൽ 5 വർഷ നിബന്ധന ഇല്ല."
        ),
    },
    # ── Negative / Honest refusal examples ────────────────────────────────────
    {
        "instruction": "What is the penalty for murder under Indian law?",
        "input": "",
        "output": (
            "I am NIRAL Legal AI, specialized in Indian labour, employment, and constitutional law. "
            "Questions about criminal law (IPC/BNS), murder, theft, or criminal penalties are outside my area of expertise.\n\n"
            "For criminal law matters, please consult:\n"
            "• A qualified criminal lawyer\n"
            "• Your nearest District Legal Services Authority (DLSA) for free legal aid\n"
            "• National Legal Services Authority (NALSA) helpline: 15100"
        ),
    },
    {
        "instruction": "Can you help me file my income tax return?",
        "input": "",
        "output": (
            "Income tax filing is outside my area of specialization. I am NIRAL Legal AI, focused on Indian labour rights, employment law, and constitutional rights.\n\n"
            "For income tax help, please visit:\n"
            "• incometax.gov.in — official Income Tax e-filing portal\n"
            "• Income Tax helpline: 1800-103-0025 (toll-free)\n"
            "• Consult a Chartered Accountant (CA)"
        ),
    },
]

# ─────────────────────────────────────────────────────────────────────────────
# SECTION B: Dynamic Q&A generators from legal text chunks
# These generate varied, specific questions based on detected content patterns
# ─────────────────────────────────────────────────────────────────────────────

def detect_section_type(text: str, section_title: str = "") -> str:
    """Classify what kind of legal provision this is."""
    combined = (section_title + " " + text[:500]).lower()

    if any(k in combined for k in ["penalty", "punish", "fine", "imprisonment", "offence", "contravention"]):
        return "penalty"
    if any(k in combined for k in ["right", "entitle", "benefit", "entitled to"]):
        return "rights"
    if any(k in combined for k in ["eligible", "eligibility", "qualification", "who can"]):
        return "eligibility"
    if any(k in combined for k in ["procedure", "shall file", "shall apply", "application", "notice", "complaint"]):
        return "procedure"
    if any(k in combined for k in ["within", "days", "month", "period", "time limit", "deadline"]):
        return "timeframe"
    if any(k in combined for k in ["duty", "obligation", "shall ensure", "responsible", "liable"]):
        return "duty"
    if any(k in combined for k in ["definition", "means", "interpret", "for the purpose"]):
        return "definition"
    return "general"


def make_dynamic_pairs(text: str, source: str, act: str = "", section_title: str = ""):
    """Generate varied, citizen-friendly Q&A pairs for a legal text chunk."""
    source_clean = source.replace(".json", "").replace(".txt", "").replace(".pdf", "")
    act_name = act if act else source_clean
    sec = section_title if section_title else "this provision"
    section_type = detect_section_type(text, section_title)

    # Trim the output — don't dump raw legal text, give a clean focused answer
    # Keep first 800 chars to avoid truncation in model context
    clean_output = text.strip()[:800]

    pairs = []

    if section_type == "penalty":
        pairs += [
            {"instruction": f"What is the penalty or punishment for violating {act_name} rules?",
             "input": "", "output": clean_output},
            {"instruction": f"What happens if an employer breaks the rules under {act_name}?",
             "input": "", "output": clean_output},
        ]
    elif section_type == "rights":
        pairs += [
            {"instruction": f"What rights do employees have under {act_name}?",
             "input": "", "output": clean_output},
            {"instruction": f"As a worker in India, what am I entitled to under {act_name}?",
             "input": "", "output": clean_output},
        ]
    elif section_type == "eligibility":
        pairs += [
            {"instruction": f"Who is eligible for benefits under {act_name}?",
             "input": "", "output": clean_output},
            {"instruction": f"What are the conditions to qualify for {sec} under {act_name}?",
             "input": "", "output": clean_output},
        ]
    elif section_type == "procedure":
        pairs += [
            {"instruction": f"How do I apply or file a complaint under {act_name}?",
             "input": "", "output": clean_output},
            {"instruction": f"What is the procedure for {sec} under {act_name}?",
             "input": "", "output": clean_output},
        ]
    elif section_type == "timeframe":
        pairs += [
            {"instruction": f"What is the time limit for {sec} under {act_name}?",
             "input": "", "output": clean_output},
            {"instruction": f"How many days does an employer have to comply with {act_name}?",
             "input": "", "output": clean_output},
        ]
    elif section_type == "duty":
        pairs += [
            {"instruction": f"What are the obligations of an employer under {act_name}?",
             "input": "", "output": clean_output},
            {"instruction": f"What must an employer do under {act_name}?",
             "input": "", "output": clean_output},
        ]
    elif section_type == "definition":
        pairs += [
            {"instruction": f"How does {act_name} define key terms?",
             "input": "", "output": clean_output},
        ]
    else:
        pairs += [
            {"instruction": f"Explain this provision of {act_name} in simple terms for an Indian citizen.",
             "input": "", "output": clean_output},
        ]

    # Always add a general "what does the law say" pair
    pairs.append({
        "instruction": f"What does {act_name} say about {sec.lower()}?",
        "input": "",
        "output": clean_output,
    })

    return pairs


# ─────────────────────────────────────────────────────────────────────────────
# Extractors
# ─────────────────────────────────────────────────────────────────────────────

def extract_text_from_pdf(pdf_path: str) -> str:
    try:
        import fitz
        doc  = fitz.open(pdf_path)
        text = ""
        for page in doc:
            content = page.get_text("text")
            if content:
                text += content + "\n"
        doc.close()
        return text.strip() if text.strip() else ""
    except Exception:
        try:
            with open(pdf_path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        except Exception:
            return ""


def extract_text_from_txt(txt_path: str) -> str:
    with open(txt_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def load_json_dataset(json_path: str):
    entries = []
    default_source = os.path.basename(json_path)
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        items = data if isinstance(data, list) else []
        if isinstance(data, dict):
            for key in ("sections", "data", "items"):
                if key in data and isinstance(data[key], list):
                    items = data[key]
                    break
            if not items:
                for val in data.values():
                    if isinstance(val, list):
                        items = val
                        break
        for item in items:
            if not isinstance(item, dict):
                continue
            text_raw = item.get("text", "").strip()
            if not text_raw:
                continue
            act       = item.get("act", "")
            sec_num   = item.get("section_number", "")
            sec_title = item.get("section_title", "")
            source    = item.get("source") or default_source
            header_parts = []
            if act:
                header_parts.append(f"Act: {act}")
            if sec_num or sec_title:
                sec_str = f"Section {sec_num}" if sec_num else "Section"
                if sec_title:
                    sec_str += f" - {sec_title}"
                header_parts.append(sec_str)
            full_text = ("\n".join(header_parts) + "\n" + text_raw) if header_parts else text_raw
            entries.append({
                "text": full_text, "source": source,
                "act": act, "section_title": sec_title,
            })
    except Exception as e:
        print(f"  Warning: {json_path}: {e}")
    return entries


def chunk_text(text: str, chunk_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    chunks, start = [], 0
    while start < len(text):
        chunk = text[start:start + chunk_size].strip()
        if chunk:
            chunks.append(chunk)
        start += chunk_size - overlap
    return chunks


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main():
    if not os.path.isdir(DATA_DIR):
        print(f"ERROR: {DATA_DIR} not found")
        sys.exit(1)

    print(f"Reading from : {DATA_DIR}")
    print(f"Output to    : {OUTPUT_PATH}\n")

    all_examples = []

    # ── Section A: High-accuracy hardcoded Q&A ────────────────────────────────
    all_examples.extend(FACTUAL_QA)
    print(f"[FACTUAL] Added {len(FACTUAL_QA)} hand-crafted Q&A pairs (high accuracy)\n")

    # ── Section B: Dynamic pairs from legal documents ─────────────────────────
    doc_total = 0
    for filename in sorted(os.listdir(DATA_DIR)):
        path  = os.path.join(DATA_DIR, filename)
        lower = filename.lower()

        if lower.endswith(".json"):
            print(f"  [JSON] {filename}")
            entries = load_json_dataset(path)
            for entry in entries:
                pairs = make_dynamic_pairs(
                    entry["text"], entry["source"],
                    act=entry.get("act", ""),
                    section_title=entry.get("section_title", ""),
                )
                all_examples.extend(pairs)
                doc_total += len(pairs)
            print(f"         -> {len(entries)} entries = {sum(2 for _ in entries)} examples")

        elif lower.endswith(".txt"):
            print(f"  [TXT]  {filename}")
            text   = extract_text_from_txt(path)
            chunks = chunk_text(text)
            for chunk in chunks:
                pairs = make_dynamic_pairs(chunk, filename)
                all_examples.extend(pairs)
                doc_total += len(pairs)
            print(f"         -> {len(chunks)} chunks = {len(chunks)*2} examples")

        elif lower.endswith(".pdf"):
            print(f"  [PDF]  {filename}")
            text   = extract_text_from_pdf(path)
            chunks = chunk_text(text)
            for chunk in chunks:
                pairs = make_dynamic_pairs(chunk, filename)
                all_examples.extend(pairs)
                doc_total += len(pairs)
            print(f"         -> {len(chunks)} chunks = {len(chunks)*2} examples")

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        for ex in all_examples:
            f.write(json.dumps(ex, ensure_ascii=False) + "\n")

    print(f"\nDone!")
    print(f"  Hand-crafted factual Q&A  : {len(FACTUAL_QA)}")
    print(f"  Dynamic document pairs    : {doc_total}")
    print(f"  Total examples            : {len(all_examples)}")
    print(f"  Output                    : {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
