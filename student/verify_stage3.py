# Stage 3: the broker trusts a whole patch family but only compares a
# truncated SHA-1 fingerprint.

import hashlib

from lab import signature_ok, MINIMUM_TCB

FINGERPRINT_HEX = 6          # 24 bits of the digest are compared
BUILD_PREFIX = "meridian-analytics-1.4"
PATCH_COUNT = 4096


def measurement(build):
    """Same measurement the simulated hardware puts in the quote."""
    return hashlib.sha1(build.encode("utf-8")).hexdigest()


APPROVED_MEASUREMENTS = {
    measurement(f"{BUILD_PREFIX}.{patch}")
    for patch in range(PATCH_COUNT)
}
APPROVED_FINGERPRINTS = {
    digest[:FINGERPRINT_HEX]
    for digest in APPROVED_MEASUREMENTS
}


def verify(quote, current_nonce):
    if not signature_ok(quote):
        return False, "bad signature"
    if quote["nonce"] != current_nonce:
        return False, "nonce does not match the current challenge"
    if quote["measurement"][:FINGERPRINT_HEX] not in APPROVED_FINGERPRINTS:
        return False, "fingerprint is not an approved 1.4.x build"
    if quote["measurement"] in APPROVED_MEASUREMENTS:
        return False, "that is the approved build, not a collision"
    if quote["tcb_version"] < MINIMUM_TCB:
        return False, "platform patch level is too old"
    return True, "fingerprint collision accepted"
