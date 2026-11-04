import hashlib
import hmac

# What the key broker considers the genuine analytics enclave (16 hex characters).
APPROVED_MEASUREMENT = "abcd123456789000"
# A tampered build. It happens to start with the same 8 characters as the approved one.
MODIFIED_MEASUREMENT = "abcd123499999999"
# Some unrelated program.
UNAPPROVED_MEASUREMENT = "ffff000011112222"

AVAILABLE_TCB = (3, 4, 5, 6, 7)
UPDATER_MINIMUM_TCB = 6

# simlated firmare signing key
FIRMWARE_KEY = b"demo-firmware-vendor-key"

MINIMUM_TCB = 7    # oldest platform patch level the broker accepts
PLATFORM_TCB = 7   # patch level of the (simulated) hardware

# Stand-in for the hardware vendor's signing key. Real TEEs use public-key signatures.
PLATFORM_KEY = b"simulated-hardware-key"


def _sign(nonce, measurement, tcb_version):
    text = f"{nonce}|{measurement}|{tcb_version}"
    return hmac.new(PLATFORM_KEY, text.encode(), hashlib.sha256).hexdigest()


def make_quote(nonce, measurement, tcb_version=PLATFORM_TCB):
    return {
        "nonce": nonce,
        "measurement": measurement,
        "tcb_version": tcb_version,
        "signature": _sign(nonce, measurement, tcb_version),
    }


def signature_ok(quote):
    return quote["signature"] == _sign(quote["nonce"], quote["measurement"], quote["tcb_version"])

def firmware_signature(version):
    message = f"firmware:{version}".encode()
    return hmac.new(
        FIRMWARE_KEY,
        message,
        hashlib.sha256
    ).hexdigest()

def firmware_valid(package):
    version = package.get("version")
    signature = package.get("signature")

    if type(version) is not int:
        return False

    if version not in AVAILABLE_TCB:
        return False

    if not isinstance(signature, str):
        return False

    return hmac.compare_digest(
        firmware_signature(version),
        signature
    )