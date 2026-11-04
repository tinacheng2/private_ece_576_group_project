# Run:  docker compose exec site python test_fixes.py
import os
import runpy
import sys

from lab import *

NONCE, OLD_NONCE = "a91e5c0d", "11112222"

edited = make_quote(NONCE, APPROVED_MEASUREMENT, tcb_version=6)
edited["tcb_version"] = 7  # changed after the hardware signed it

CASES = [
    ("legitimate quote",                       make_quote(NONCE, APPROVED_MEASUREMENT), True),
    ("replayed quote (old nonce)",             make_quote(OLD_NONCE, APPROVED_MEASUREMENT), False),
    ("modified workload (same 8-char prefix)", make_quote(NONCE, MODIFIED_MEASUREMENT), False),
    ("unrelated workload",                     make_quote(NONCE, UNAPPROVED_MEASUREMENT), False),
    ("outdated platform (tcb_version 6)",      make_quote(NONCE, APPROVED_MEASUREMENT, 6), False),
    ("quote edited after signing",             edited, False),
]

failures = 0
for stage in (1, 2, 3, 4):
    path = os.path.join(os.environ.get("STUDENT_DIR", "/student"), f"verify_stage{stage}.py")
    verify = runpy.run_path(path)["verify"]
    print(f"stage {stage}")
    for name, quote, should_accept in CASES:
        try:
            accepted, _ = verify(dict(quote), NONCE)
        except Exception as e:
            accepted = f"crashed: {e!r}"
        ok = accepted == should_accept
        failures += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
sys.exit(1 if failures else 0)
