"""Synthetic data for the Meridian patient portals.

Everything in this module is fabricated for a teaching lab. Names, MRNs,
insurance member IDs, claims and prescriptions are placeholders. Do not put
real patient information in this file.
"""

# Portal metadata shown on /portal and at the top of each portal page.
PORTALS = {
    1: {
        "title": "Patient Records",
        "subtitle": "Read-only chart access",
        "description": "Your assigned patient's chart.",
    },
    2: {
        "title": "Restricted Patient Record",
        "subtitle": "Cross-patient access",
        "description": "A second patient's chart.",
    },
    3: {
        "title": "Patient Financial Services",
        "subtitle": "Billing, claims and insurance",
        "description": "Financial account data.",
    },
    4: {
        "title": "ePrescribing",
        "subtitle": "Write and review prescriptions",
        "description": "Prescription writing portal.",
    },
}

# Sticky-note hints pinned to each portal's login page. ``label`` is the note
# heading; ``text`` is the hint itself.
HINTS = {
    1: [
        {
            "label": "Fresh quote",
            "text": (
                "Ask the broker for a challenge, then ask the simulated "
                "hardware to sign that exact nonce for the approved workload. "
                "A fresh, genuine quote is all Stage 1 wants."
            ),
        },
        {
            "label": "Portal key",
            "text": (
                "The verify response contains portal_key. That is the login "
                "key for this portal; the CTF flag is inside the chart."
            ),
        },
    ],
    2: [
        {
            "label": "Freshness",
            "text": (
                "The captured quote is genuinely signed, so the signature "
                "checks out. But was it signed for the challenge the broker "
                "just issued? Look closely at the nonce."
            ),
        },
        {
            "label": "Portal key",
            "text": (
                "Replay the captured quote to /stage/2/verify. The response "
                "contains portal_key; the flag is in the patient's notes."
            ),
        },
    ],
    3: [
        {
            "label": "Fingerprint",
            "text": (
                "The measurement is a SHA-1 digest, but the broker only "
                "compares its first 6 hex characters. It trusts a whole "
                "patch family, so there are 4096 fingerprints to collide "
                "with instead of one."
            ),
        },
        {
            "label": "Portal key",
            "text": (
                "Brute-force a salt for meridian-analytics-1.4.2+debug until "
                "its fingerprint matches an approved build, quote it, then "
                "verify. The portal_key is in the response; the flag is in "
                "the account."
            ),
        },
    ],
    4: [
        {
            "label": "Downgrade",
            "text": (
                "Firmware images are signed for compatibility, not for policy. "
                "The archive is a museum, and the updater's policy is older "
                "than the broker's minimum TCB."
            ),
        },
        {
            "label": "Portal key",
            "text": (
                "Install TCB 6, take an old quote, request a new challenge, and "
                "replay. The response contains portal_key; the flag is in the "
                "prescribing record."
            ),
        },
    ],
}

PATIENTS = {
    1: {
        "id": "PT-00417",
        "name": "Jordan Avery",
        "dob": "1969-03-14",
        "sex": "Female",
        "mrn": "MRN-88214",
        "phone": "(508) 555-0142",
        "address": "18 Elm Street, Worcester, MA 01609",
        "primary_care": "Dr. Priya Raman",
        "diagnoses": [
            {
                "code": "E11.9",
                "text": "Type 2 diabetes mellitus without complications",
            },
            {"code": "I10", "text": "Essential hypertension"},
        ],
        "allergies": ["Penicillin - rash"],
        "medications": [
            {
                "name": "Metformin",
                "dose": "500 mg",
                "sig": "By mouth twice daily with meals",
            },
            {
                "name": "Lisinopril",
                "dose": "10 mg",
                "sig": "By mouth once daily",
            },
        ],
        "vitals": [
            ("Blood pressure", "128/78 mmHg"),
            ("Heart rate", "72 bpm"),
            ("Weight", "81.4 kg"),
            ("Hemoglobin A1c", "7.4%"),
        ],
        "notes": [
            "Routine diabetes follow-up. A1c down from 7.9%.",
            "Continue current regimen; recheck in three months.",
        ],
        "appointments": [
            ("2026-11-18", "Endocrinology follow-up", "Dr. Raman"),
        ],
    },
    2: {
        "id": "PT-00418",
        "name": "Morgan Blake",
        "dob": "1962-11-02",
        "sex": "Male",
        "mrn": "MRN-90117",
        "phone": "(774) 555-0198",
        "address": "42 Grove Avenue, Shrewsbury, MA 01545",
        "primary_care": "Dr. Elliot Park",
        "diagnoses": [
            {
                "code": "I50.22",
                "text": "Chronic systolic heart failure, ejection fraction 32%",
            },
            {"code": "I10", "text": "Essential hypertension"},
            {
                "code": "F32.1",
                "text": "Major depressive disorder, moderate",
            },
        ],
        "allergies": ["Sulfonamides - hives"],
        "medications": [
            {
                "name": "Sacubitril/valsartan",
                "dose": "49/51 mg",
                "sig": "By mouth twice daily",
            },
            {
                "name": "Carvedilol",
                "dose": "12.5 mg",
                "sig": "By mouth twice daily",
            },
            {
                "name": "Furosemide",
                "dose": "40 mg",
                "sig": "By mouth once daily",
            },
            {
                "name": "Spironolactone",
                "dose": "25 mg",
                "sig": "By mouth once daily",
            },
        ],
        "vitals": [
            ("Blood pressure", "104/66 mmHg"),
            ("Heart rate", "68 bpm"),
            ("Weight", "94.2 kg"),
            ("Ejection fraction", "32%"),
            ("Potassium", "4.6 mmol/L"),
        ],
        "notes": [
            "CONFIDENTIAL: HIV-1 positive, stable on antiretroviral therapy.",
            "Cardiology is titrating sacubitril/valsartan; monitor potassium.",
            "Patient declined addition of a second antidepressant.",
            "Discussed advanced care planning; patient requests time.",
        ],
        "appointments": [
            ("2026-11-30", "Cardiology", "Dr. Park"),
            ("2026-12-09", "Behavioral health", "L. Okafor, LICSW"),
        ],
    },
    3: {
        "id": "PT-00431",
        "name": "Riley Chen",
        "dob": "1977-06-23",
        "sex": "Non-binary",
        "mrn": "MRN-76610",
        "phone": "(508) 555-0171",
        "address": "9 Pine Ridge Road, Holden, MA 01520",
        "primary_care": "Dr. Priya Raman",
        "diagnoses": [
            {
                "code": "C50.911",
                "text": "Malignant neoplasm of right breast, stage II",
            },
            {"code": "Z79.899", "text": "Long term drug therapy"},
        ],
        "allergies": ["Latex - contact dermatitis"],
        "medications": [
            {
                "name": "Anastrozole",
                "dose": "1 mg",
                "sig": "By mouth once daily",
            },
        ],
        "vitals": [
            ("Blood pressure", "118/74 mmHg"),
            ("Heart rate", "76 bpm"),
            ("Weight", "63.9 kg"),
        ],
        "notes": [
            "Post-operative oncology follow-up. Wound healing well.",
            "Financial counselor referral placed for high deductible.",
        ],
        "appointments": [
            ("2026-12-15", "Oncology", "Dr. Hana Ito"),
        ],
    },
    4: {
        "id": "PT-00452",
        "name": "Sam Diaz",
        "dob": "1988-01-09",
        "sex": "Male",
        "mrn": "MRN-65543",
        "phone": "(413) 555-0120",
        "address": "77 Millbury Street, Worcester, MA 01610",
        "primary_care": "Dr. Elliot Park",
        "weight_kg": 68.0,
        "diagnoses": [
            {"code": "J45.40", "text": "Moderate persistent asthma"},
            {"code": "G43.909", "text": "Migraine, unspecified, not intractable"},
        ],
        "allergies": ["Aspirin - bronchospasm"],
        "current_medications": [
            {
                "name": "Fluticasone/salmeterol",
                "dose": "250/50 mcg",
                "sig": "Inhale twice daily",
            },
            {
                "name": "Albuterol",
                "dose": "90 mcg",
                "sig": "Inhale two puffs every four to six hours as needed",
            },
        ],
        "notes": [
            "Asthma well controlled on current inhalers.",
            "Migraines improve with sleep and hydration.",
        ],
        "appointments": [
            ("2026-12-02", "Primary care", "Dr. Park"),
        ],
    },
}

# Financial account shown in the Stage 3 portal. All values are fabricated.
FINANCIALS = {
    "patient_id": "PT-00431",
    "patient_name": "Riley Chen",
    "insurance": {
        "payer": "Meridian Health Plan",
        "plan": "Gold PPO",
        "member_id": "MHP-7731-0042",
        "group": "GRP-2219",
        "effective": "2026-01-01",
        "status": "Active",
    },
    "guarantor": {
        "name": "Riley Chen",
        "relationship": "Self",
        "address": "9 Pine Ridge Road, Holden, MA 01520",
        "phone": "(508) 555-0171",
    },
    "balance": "$842.17",
    "aging": [
        ("Current", "$0.00"),
        ("30 days", "$210.25"),
        ("60 days", "$271.92"),
        ("90+ days", "$360.00"),
    ],
    "claims": [
        {
            "dos": "2026-09-14",
            "cpt": "99214",
            "description": "Office visit, established patient",
            "billed": "$245.00",
            "allowed": "$162.00",
            "insurance_paid": "$129.60",
            "patient_resp": "$32.40",
            "status": "Paid",
        },
        {
            "dos": "2026-09-28",
            "cpt": "77067",
            "description": "Screening mammography, bilateral",
            "billed": "$310.00",
            "allowed": "$248.00",
            "insurance_paid": "$198.40",
            "patient_resp": "$49.60",
            "status": "Paid",
        },
        {
            "dos": "2026-10-11",
            "cpt": "19303",
            "description": "Mastectomy, simple, complete",
            "billed": "$9,850.00",
            "allowed": "$7,120.00",
            "insurance_paid": "$5,696.00",
            "patient_resp": "$1,424.00",
            "status": "Patient responsibility",
        },
        {
            "dos": "2026-10-24",
            "cpt": "99213",
            "description": "Post-operative follow-up visit",
            "billed": "$185.00",
            "allowed": "$122.00",
            "insurance_paid": "$97.60",
            "patient_resp": "$24.40",
            "status": "Paid",
        },
        {
            "dos": "2026-11-05",
            "cpt": "96372",
            "description": "Therapeutic injection, subcutaneous",
            "billed": "$95.00",
            "allowed": "$64.00",
            "insurance_paid": "$51.20",
            "patient_resp": "$12.80",
            "status": "Pending insurance",
        },
    ],
    "payments": [
        ("2026-10-02", "Visa ending 4242", "$49.60", "Posted"),
        ("2026-10-30", "Visa ending 4242", "$100.00", "Posted"),
        ("2026-11-12", "Bank transfer", "$250.00", "Cleared"),
    ],
    "financial_aid": {
        "application": "FA-2026-1187",
        "status": "Under review",
        "submitted": "2026-11-09",
        "requested": "75% discount",
        "documents_needed": "Most recent W-2",
    },
}
