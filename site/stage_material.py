"""Material the workstation renders.

The stage pages deliberately show stripped-down verifier logic.  Keep the
comments neutral: the player is supposed to find the flaw, not read it in a
comment that says "BUG".
"""

STAGE_CODE = {
    1: """from lab import signature_ok, APPROVED_MEASUREMENT, MINIMUM_TCB


def verify(quote, current_nonce):
    if not signature_ok(quote):
        return False, "bad signature"

    if quote["nonce"] != current_nonce:
        return False, "nonce mismatch"

    if quote["measurement"] != APPROVED_MEASUREMENT:
        return False, "unapproved workload"

    if quote["tcb_version"] < MINIMUM_TCB:
        return False, "tcb too old"

    return True, "accepted"
""",
    2: """from lab import signature_ok, APPROVED_MEASUREMENT, MINIMUM_TCB


def verify(quote, current_nonce):
    if not signature_ok(quote):
        return False, "bad signature"

    if quote["measurement"] != APPROVED_MEASUREMENT:
        return False, "unapproved workload"

    if quote["tcb_version"] < MINIMUM_TCB:
        return False, "tcb too old"

    return True, "accepted"
""",
    3: """import hashlib
from lab import signature_ok, MINIMUM_TCB

# The broker trusts every build in the 1.4.x patch line.
FINGERPRINT_HEX = 6
BUILD_PREFIX = "meridian-analytics-1.4"

def measurement(build):
    return hashlib.sha1(build.encode()).hexdigest()

APPROVED = {
    measurement(f"{BUILD_PREFIX}.{patch}")[:FINGERPRINT_HEX]
    for patch in range(4096)
}

def verify(quote, current_nonce):
    if not signature_ok(quote):
        return False, "bad signature"

    if quote["nonce"] != current_nonce:
        return False, "nonce mismatch"

    if quote["measurement"][:FINGERPRINT_HEX] not in APPROVED:
        return False, "fingerprint mismatch"

    if quote["tcb_version"] < MINIMUM_TCB:
        return False, "tcb too old"

    return True, "accepted"
""",
    4: """from lab import signature_ok, APPROVED_MEASUREMENT


def verify(quote, expected_nonce):
    if not signature_ok(quote):
        return False, "invalid signature"

    if quote["measurement"] != APPROVED_MEASUREMENT:
        return False, "invalid measurement"

    if quote["tcb_version"] == 6:
        return True, "legacy tcb accepted"

    if quote["nonce"] != expected_nonce:
        return False, "replay detected"

    return True, "valid quote"
""",
}

STAGE_CODE_TITLE = {
    1: "broker/verify_stage1.py",
    2: "broker/verify_stage2.py",
    3: "broker/verify_stage3.py",
    4: "broker/verify_stage4.py",
}

# Sticky notes pinned to the side of the monitor.  These are the "someone
# scribbled this down on the night shift" hints.  They are hidden until the
# player asks for them, but they are always in the scene data.
STAGE_STICKIES = {
    1: [
        {
            "label": "NIGHT SHIFT",
            "text": (
                "Fresh terminal. No previous logins on this desk. "
                "Approved workload is abcd123456789000. Broker wants TCB 7."
            ),
        },
        {
            "label": "HARDWARE BAY",
            "text": (
                "Signing service still works. Ask for a challenge, sign the "
                "nonce it gives you, then submit the quote."
            ),
        },
        {
            "label": "DESK RULE",
            "text": (
                "The lab token on the monitor identifies you to the API. "
                "Never screenshot it."
            ),
        },
    ],
    2: [
        {"label": "MAINTENANCE", "text": "Night crew swears yesterday's paperwork still gets them in."},
        {"label": "TO SELF", "text": "Stop leaving printouts in the drawer."},
    ],
    3: [
        {
            "label": "LAB NOTEBOOK",
            "text": (
                "Measurement is SHA1(build). The broker trusts the 1.4.x "
                "patch line, patches 0 through 4095, but only compares the "
                "first 6 hex characters (24 bits) of the digest."
            ),
        },
        {
            "label": "HARDWARE BAY",
            "text": (
                "Debug image is meridian-analytics-1.4.2+debug. The quote "
                "endpoint appends ?salt=... to that build string before it "
                "hashes and signs it."
            ),
        },
        {
            "label": "REMINDER",
            "text": (
                "4096 approved fingerprints share a 24-bit space. A birthday "
                "search over salts should find a collision in a few thousand "
                "tries, not billions."
            ),
        },
    ],
    4: [
        {
            "label": "PREV LOGIN / TCB 6",
            "text": (
                "Old quote: nonce 00000000, measurement abcd123456789000, "
                "TCB 6. Broker returned ACCEPTED. File saved as old-quote.json."
            ),
        },
        {
            "label": "UPDATER MEMO",
            "text": (
                "Archive still ships signed TCB 6. Updater minimum is 6. "
                "Broker minimum is 7. Somebody never reconciled the policy."
            ),
        },
    ],
}

PORTAL_CODE = """# MERIDIAN PATIENT PORTAL ACCESS

PORTALS = {
    1: "/portal/1  patient records",
    2: "/portal/2  restricted chart",
    3: "/portal/3  financial services",
    4: "/portal/4  eprescribing",
}

def unlock(stage, key):
    expected = portal_key(stage)
    return hmac.compare_digest(key, expected)

# Keys are issued by the stage verifier after a successful attestation.
# The CTF flag is stored inside the patient record, not in the API reply.
"""

PORTAL_CODE_TITLE = "broker/portal_access.py"

PORTAL_STICKIES = [
    {
        "label": "ACCESS DESK",
        "text": (
            "Every portal wants a portal_key. Run the stage exploit against "
            "the API first; the verifier returns the key."
        ),
    },
    {
        "label": "HINT FOLDER",
        "text": (
            "Open a stage briefing to see the server logic and the exact "
            "endpoints. Hints are pinned to the monitor."
        ),
    },
    {
        "label": "RECORDS CLERK",
        "text": (
            "Stage 1 walks you through the exchange. Later stages expect you "
            "to spot the flaw in the printed verifier."
        ),
    },
]
