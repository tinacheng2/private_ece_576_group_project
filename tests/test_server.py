"""End-to-end tests for the Meridian server and patient portals.

Run with:
    python -m unittest discover -s tests -v

The tests set the required environment variables before importing ``app`` so
no Clerk network calls or real secrets are needed. Everything uses Flask's test
client and a temporary SQLite database.
"""

import hashlib
import hmac
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
STUDENT = ROOT / "student"

# Must be set before ``import app``: the module reads configuration at import
# time and builds a PyJWKClient (which does not fetch anything yet).
os.environ.update(
    {
        "FLASK_SECRET_KEY": "test-flask-secret",
        "CLERK_ISSUER": "https://example.clerk.accounts.dev",
        "CLERK_CLIENT_ID": "client_test",
        "CLERK_PUBLISHABLE_KEY": "pk_test_example",
        "CLERK_SECRET_KEY": "sk_test_example",
        "FLAG_SECRET": "test-flag-secret",
        "APP_ORIGIN": "http://localhost",
        "SESSION_COOKIE_SECURE": "0",
        "STUDENT_DIR": str(STUDENT),
        "VERIFIER_SUFFIX": ".py",
    }
)

sys.path.insert(0, str(SITE))

import app as server  # noqa: E402  (import after environment setup)


def csrf_from(body):
    matches = re.findall(r'name="csrf_token"\s+value="([^"]+)"', body)
    if not matches:
        raise AssertionError("no CSRF token in response")
    return matches[0]


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        server.DATABASE_PATH = os.path.join(self.tmp.name, "progress.db")
        server.init_progress()

        server.current_nonce.clear()
        server.sessions.clear()
        with server._tcb_lock:
            server._installed_tcb.clear()

        server.app.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)

        self.client = server.app.test_client()
        self.username = "tester"
        server.register_user(self.username)
        self.login(self.client, self.username)

    def tearDown(self):
        self.tmp.cleanup()

    # -- helpers ---------------------------------------------------------

    def login(self, client, username):
        with client.session_transaction() as sess:
            sess.clear()
            sess["username"] = username
            sess["email"] = f"{username}@wpi.edu"
            sess["user_id"] = f"user_{username}"

    def expected_flag(self, stage, username=None):
        username = username or self.username
        tag = hashlib.sha256(
            f"{server.FLAG_SECRET}:{username}:{stage}".encode()
        ).hexdigest()[:10]
        return f"CTF{{stage{stage}_{tag}}}"

    def expected_portal_key(self, stage, username=None):
        username = username or self.username
        tag = hmac.new(
            server.FLAG_SECRET.encode(),
            f"portal:{username}:{stage}".encode(),
            hashlib.sha256,
        ).hexdigest()[:12].upper()
        return f"ACCESS-{stage}-{tag}"

    def complete(self, *stages):
        for stage in stages:
            server.complete_stage(self.username, stage)

    def complete_stages(self, username, *stages):
        for stage in stages:
            server.complete_stage(username, stage)

    def portal_csrf(self, stage):
        body = self.client.get(f"/portal/{stage}").get_data(as_text=True)
        return csrf_from(body)

    def unlock_portal(self, stage):
        token = self.portal_csrf(stage)
        response = self.client.post(
            f"/portal/{stage}/login",
            data={
                "csrf_token": token,
                "key": self.expected_portal_key(stage),
            },
        )
        self.assertEqual(response.status_code, 302)
        return response

    # -- Stage 1 walkthrough portal --------------------------------------

    def test_stage1_portal_requires_api_key_and_hides_chart(self):
        response = self.client.get("/portal/1")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Portal access key", body)
        self.assertNotIn("Patient ID", body)
        self.assertNotIn("Jordan Avery", body)
        self.assertNotIn(self.expected_flag(1), body)
        # Hints must start folded up until the user explicitly asks.
        self.assertRegex(body, r'id="hint-notes"[^>]*hidden')

        token = csrf_from(body)

        bad = self.client.post(
            "/portal/1/login",
            data={"csrf_token": token, "key": "ACCESS-1-NOTAREALKEY"},
        )
        self.assertEqual(bad.status_code, 403)

        missing_csrf = self.client.post(
            "/portal/1/login",
            data={"key": self.expected_portal_key(1)},
        )
        self.assertEqual(missing_csrf.status_code, 400)

        good = self.client.post(
            "/portal/1/login",
            data={
                "csrf_token": token,
                "key": self.expected_portal_key(1),
            },
            follow_redirects=True,
        )
        self.assertEqual(good.status_code, 200)
        body = good.get_data(as_text=True)
        self.assertIn("Jordan Avery", body)
        self.assertIn("PT-00417", body)
        self.assertIn("Problem list", body)
        self.assertIn("Metformin", body)
        self.assertIn("FLAG :", body)
        self.assertIn(self.expected_flag(1), body)

        api = self.client.get("/portal/api/1")
        self.assertEqual(api.status_code, 200)
        payload = api.get_json()
        self.assertEqual(payload["patient"]["id"], "PT-00417")
        self.assertEqual(payload["flag"], self.expected_flag(1))

    def test_portal_lock_clears_session_access(self):
        self.client.post(
            "/portal/1/login",
            data={
                "csrf_token": self.portal_csrf(1),
                "key": self.expected_portal_key(1),
            },
            follow_redirects=True,
        )
        self.assertEqual(self.client.get("/portal/api/1").status_code, 200)

        token = self.portal_csrf(1)
        response = self.client.post(
            "/portal/1/lock",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Jordan Avery", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/portal/api/1").status_code, 403)

    # -- Progress gating -------------------------------------------------

    def test_portal_requires_previous_stage(self):
        response = self.client.get("/portal/2")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")

        api = self.client.get("/stage/3/challenge")
        self.assertEqual(api.status_code, 403)
        self.assertEqual(api.get_json()["error"], "Stage is locked")

        captured = self.client.get("/captured-quote")
        self.assertEqual(captured.status_code, 403)

        self.complete(1)
        self.assertEqual(self.client.get("/portal/2").status_code, 200)
        self.assertEqual(self.client.get("/portal/3").status_code, 302)

    def test_unknown_stage_is_404(self):
        response = self.client.get("/portal/5")
        self.assertEqual(response.status_code, 404)
        response = self.client.get("/stage/5/status")
        self.assertEqual(response.status_code, 404)

    # -- Stage 2-4 key gating --------------------------------------------

    def test_stage_page_ships_workstation_and_folded_hints(self):
        response = self.client.get("/stage1.html")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("workstation-data", body)
        self.assertIn("workstation.js", body)
        self.assertIn("code-fallback", body)
        self.assertIn("verify(quote, current_nonce)", body)
        self.assertRegex(body, r'id="hint-notes"[^>]*hidden')

    def test_stage2_portal_needs_exact_user_bound_key(self):
        self.complete(1)

        body = self.client.get("/portal/2").get_data(as_text=True)
        self.assertIn("Portal access key", body)
        self.assertNotIn("Morgan Blake", body)
        self.assertNotIn(self.expected_flag(2), body)
        self.assertRegex(body, r'id="hint-notes"[^>]*hidden')
        token = csrf_from(body)

        wrong = self.client.post(
            "/portal/2/login",
            data={"csrf_token": token, "key": "ACCESS-2-WRONG"},
        )
        self.assertEqual(wrong.status_code, 403)
        self.assertNotIn("Morgan Blake", wrong.get_data(as_text=True))

        other_key = self.expected_portal_key(2, username="someoneelse")
        wrong_user = self.client.post(
            "/portal/2/login",
            data={"csrf_token": token, "key": other_key},
        )
        self.assertEqual(wrong_user.status_code, 403)

        good = self.client.post(
            "/portal/2/login",
            data={
                "csrf_token": token,
                "key": self.expected_portal_key(2),
            },
            follow_redirects=True,
        )
        self.assertEqual(good.status_code, 200)
        body = good.get_data(as_text=True)
        self.assertIn("Morgan Blake", body)
        self.assertIn("CONFIDENTIAL: HIV-1 positive", body)
        self.assertIn("FLAG :", body)
        self.assertIn(self.expected_flag(2), body)

        api = self.client.get("/portal/api/2")
        self.assertEqual(api.status_code, 200)
        payload = api.get_json()
        self.assertEqual(payload["patient"]["id"], "PT-00418")
        self.assertEqual(payload["flag"], self.expected_flag(2))

    def test_stage3_portal_shows_financials(self):
        self.complete(1, 2)
        self.unlock_portal(3)

        body = self.client.get("/portal/3").get_data(as_text=True)
        self.assertIn("Riley Chen", body)
        self.assertIn("$842.17", body)
        self.assertIn("MHP-7731-0042", body)
        self.assertIn("Mastectomy, simple, complete", body)
        self.assertIn("FLAG :", body)
        self.assertIn(self.expected_flag(3), body)

        api = self.client.get("/portal/api/3")
        self.assertEqual(api.status_code, 200)
        payload = api.get_json()
        self.assertEqual(payload["financials"]["patient_id"], "PT-00431")
        self.assertEqual(payload["financials"]["balance"], "$842.17")
        self.assertEqual(payload["flag"], self.expected_flag(3))

    def test_stage4_portal_writes_and_escapes_prescriptions(self):
        self.complete(1, 2, 3)
        self.unlock_portal(4)

        body = self.client.get("/portal/4").get_data(as_text=True)
        self.assertIn("Sam Diaz", body)
        self.assertIn("Write a prescription", body)
        self.assertIn("FLAG :", body)
        self.assertIn(self.expected_flag(4), body)
        token = csrf_from(body)

        payload = {
            "csrf_token": token,
            "drug": "Montelukast",
            "dose": "10 mg",
            "frequency": "Once daily",
            "quantity": "30 tablets",
            "refills": "2",
            "instructions": "Take at bedtime. <script>alert(1)</script>",
        }

        response = self.client.post(
            "/portal/4/prescribe", data=payload, follow_redirects=True
        )
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Montelukast", body)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", body)
        self.assertNotIn("<script>alert(1)</script>", body)

        rows = server.list_prescriptions(self.username, "PT-00452")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["drug"], "Montelukast")
        self.assertEqual(rows[0]["refills"], 2)

        api = self.client.get("/portal/api/4")
        self.assertEqual(api.status_code, 200)
        self.assertEqual(len(api.get_json()["prescriptions"]), 1)
        self.assertEqual(api.get_json()["flag"], self.expected_flag(4))

        too_many = dict(payload, refills="99")
        response = self.client.post("/portal/4/prescribe", data=too_many)
        self.assertEqual(response.status_code, 400)

        missing = dict(payload)
        del missing["drug"]
        response = self.client.post("/portal/4/prescribe", data=missing)
        self.assertEqual(response.status_code, 400)

    def test_prescriptions_are_per_student(self):
        self.complete(1, 2, 3)
        self.unlock_portal(4)
        token = self.portal_csrf(4)
        self.client.post(
            "/portal/4/prescribe",
            data={
                "csrf_token": token,
                "drug": "AlphaRxOnly",
                "dose": "5 mg",
                "frequency": "Once daily",
                "quantity": "30 tablets",
                "refills": "0",
                "instructions": "Private to the first student.",
            },
        )

        other = server.app.test_client()
        self.login(other, "second")
        server.register_user("second")
        self.complete_stages("second", 1, 2, 3)

        # The second student must obtain their own CSRF token from a page.
        body = other.get("/portal/4").get_data(as_text=True)
        token2 = csrf_from(body)
        other.post(
            "/portal/4/login",
            data={
                "csrf_token": token2,
                "key": self.expected_portal_key(4, "second"),
            },
        )

        body = other.get("/portal/4").get_data(as_text=True)
        self.assertNotIn("AlphaRxOnly", body)
        self.assertIn("No prescriptions signed", body)

    # -- The original attestation challenge still works ------------------

    def test_attestation_flow_all_stages(self):
        # Stage 1: a genuine, fresh quote.
        nonce = self.client.get("/stage/1/challenge").get_json()["nonce"]
        quote = server.make_quote(nonce, server.APPROVED_MEASUREMENT)
        result = self.client.post("/stage/1/verify", json=quote).get_json()
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["portal_key"], self.expected_portal_key(1))
        self.assertNotIn("flag", result)

        # Stage 2: replay the captured quote instead of fetching a new one.
        self.client.get("/stage/2/challenge")
        self.assertEqual(self.client.get("/stage/2/quote").status_code, 403)
        result = self.client.post(
            "/stage/2/verify", json=server.CAPTURED_QUOTE
        ).get_json()
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["portal_key"], self.expected_portal_key(2))
        self.assertNotIn("flag", result)

        # Stage 3: find a salt whose truncated SHA-1 fingerprint collides
        # with one of the 4096 approved 1.4.x builds. Expected work is about
        # 2^12 candidates, so the test can brute-force it inline.
        nonce = self.client.get("/stage/3/challenge").get_json()["nonce"]
        salt = next(
            str(i)
            for i in range(1_000_000)
            if server.s3_measurement(server.S3_DEBUG_BUILD + str(i))[
                : server.S3_PREFIX_HEX
            ]
            in server.S3_APPROVED_PREFIXES
        )
        quote = self.client.get(
            "/stage/3/quote",
            query_string={
                "nonce": nonce,
                "workload": "modified",
                "salt": salt,
            },
        ).get_json()
        self.assertNotIn(quote["measurement"], server.S3_APPROVED_MEASUREMENTS)
        result = self.client.post("/stage/3/verify", json=quote).get_json()
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["portal_key"], self.expected_portal_key(3))
        self.assertNotIn("flag", result)

        # Stage 4: roll the firmware back to TCB 6, then replay a quote.
        archive = self.client.get("/stage/4/firmware/archive").get_json()
        package = next(p for p in archive["packages"] if p["version"] == 6)

        too_old = self.client.post(
            "/stage/4/firmware/install",
            json={
                "version": 5,
                "signature": server.firmware_signature(5),
            },
        )
        self.assertEqual(too_old.status_code, 403)

        installed = self.client.post(
            "/stage/4/firmware/install", json=package
        )
        self.assertEqual(installed.status_code, 200)
        self.assertEqual(installed.get_json()["tcb_version"], 6)

        old_quote = self.client.get(
            "/stage/4/quote?nonce=00000000&workload=allowed"
        ).get_json()
        self.assertEqual(old_quote["tcb_version"], 6)

        fresh_nonce = self.client.get("/stage/4/challenge").get_json()["nonce"]
        self.assertNotEqual(fresh_nonce, "00000000")

        result = self.client.post(
            "/stage/4/verify", json=old_quote
        ).get_json()
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["portal_key"], self.expected_portal_key(4))
        self.assertNotIn("flag", result)

        # The database now records all four stages.
        progress = server.get_progress(self.username)
        self.assertTrue(all(progress.values()))

    def test_stage3_rejects_the_approved_build(self):
        self.complete(1, 2)

        nonce = self.client.get("/stage/3/challenge").get_json()["nonce"]
        allowed = self.client.get(
            "/stage/3/quote",
            query_string={"nonce": nonce, "workload": "allowed"},
        )
        self.assertEqual(allowed.status_code, 400)

        approved = server.make_quote(nonce, server.S3_REFERENCE_MEASUREMENT)
        result = self.client.post("/stage/3/verify", json=approved)
        self.assertEqual(result.status_code, 403)
        self.assertIn("approved build", result.get_json()["reason"])

    def test_lab_token_authenticates_api_without_browser_session(self):
        client = server.app.test_client()
        headers = {"X-Lab-Token": server.lab_token(self.username)}

        nonce = client.get(
            "/stage/1/challenge", headers=headers
        ).get_json()["nonce"]
        quote = server.make_quote(nonce, server.APPROVED_MEASUREMENT)

        result = client.post(
            "/stage/1/verify", json=quote, headers=headers
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            result.get_json()["portal_key"],
            self.expected_portal_key(1),
        )

    def test_firmware_state_is_per_student(self):
        self.complete(1, 2, 3)
        package = {
            "version": 6,
            "signature": server.firmware_signature(6),
        }
        self.assertEqual(
            self.client.post(
                "/stage/4/firmware/install", json=package
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/stage/4/firmware/status")
            .get_json()["installed_tcb"],
            6,
        )

        other = server.app.test_client()
        self.login(other, "second")
        server.register_user("second")
        self.complete_stages("second", 1, 2, 3)

        self.assertEqual(
            other.get("/stage/4/firmware/status")
            .get_json()["installed_tcb"],
            server.PLATFORM_TCB,
        )


class OriginPolicyTests(unittest.TestCase):
    def test_normalize_origin(self):
        self.assertEqual(
            server.normalize_origin("https://Example.COM/foo?x=1"),
            "https://example.com",
        )
        self.assertEqual(
            server.normalize_origin("https://example.com:443/"),
            "https://example.com",
        )
        self.assertEqual(
            server.normalize_origin("http://localhost:8080/"),
            "http://localhost:8080",
        )
        self.assertEqual(server.normalize_origin(""), "")
        self.assertEqual(server.normalize_origin("not a url"), "not a url")

    def test_azp_check_is_not_strict_by_default(self):
        self.assertIsNone(server.CLERK_AUTHORIZED_PARTIES)


class AuthAzpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        server.DATABASE_PATH = os.path.join(self.tmp.name, "progress.db")
        server.init_progress()
        server.app.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)
        self.client = server.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def auth_claims(self, azp=None):
        claims = {
            "sub": "user_sso",
            "iss": server.CLERK_ISSUER,
            "sid": "sess_test",
            "exp": 9999999999,
            "iat": 0,
            "nbf": 0,
        }
        if azp is not None:
            claims["azp"] = azp
        return claims

    def post_session(self, claims):
        signing_key = mock.Mock()
        signing_key.key = b"unused"
        user = {
            "banned": False,
            "locked": False,
            "primary_email_address_id": "email_1",
            "email_addresses": [
                {
                    "id": "email_1",
                    "email_address": "sso@wpi.edu",
                    "verification": {"status": "verified"},
                }
            ],
        }
        clerk_response = mock.Mock()
        clerk_response.json.return_value = user
        clerk_response.raise_for_status.return_value = None

        with mock.patch.object(
            server.jwks_client,
            "get_signing_key_from_jwt",
            return_value=signing_key,
        ), mock.patch.object(
            server.jwt, "decode", return_value=claims
        ), mock.patch.object(
            server.requests, "get", return_value=clerk_response
        ):
            return self.client.post(
                "/auth/session",
                headers={"Authorization": "Bearer fake-token"},
            )

    def test_sso_account_portal_azp_is_accepted(self):
        response = self.post_session(
            self.auth_claims("https://accounts.example.dev")
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["authenticated"])

    def test_missing_azp_is_accepted(self):
        response = self.post_session(self.auth_claims())
        self.assertEqual(response.status_code, 200)

    def test_explicit_allowlist_still_rejects_other_origins(self):
        previous = server.CLERK_AUTHORIZED_PARTIES
        server.CLERK_AUTHORIZED_PARTIES = {"https://lab.example.com"}
        try:
            response = self.post_session(
                self.auth_claims("https://evil.example.dev")
            )
        finally:
            server.CLERK_AUTHORIZED_PARTIES = previous

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json()["error"], "Invalid authorized party"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
