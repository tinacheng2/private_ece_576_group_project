"""
You do NOT need to read this file to do the lab. The code you fix is in /student.
"""
import os
import runpy
import secrets
import hashlib
import base64
import hmac
from urllib.parse import urlencode
from flask import session
import requests
from flask import redirect, session, url_for

from flask import Flask, jsonify, request, render_template_string

from lab import *

STUDENT_DIR = os.environ.get("STUDENT_DIR", "/student")
FLAG_SECRET = os.environ.get("FLAG_SECRET", "change-me")


# most of the boilerplate is cribbed from the flask docs
app = Flask(__name__)
app.secret_key = os.environ["FLASK_SECRET_KEY"]

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
current_nonce = {}
sessions = {}

CAPTURED_QUOTE = make_quote("11112222", APPROVED_MEASUREMENT)
WORKLOADS = {
    "allowed": APPROVED_MEASUREMENT,
    "modified": MODIFIED_MEASUREMENT,
    "unapproved": UNAPPROVED_MEASUREMENT,
}

installed_tcb = PLATFORM_TCB

def flag(stage):
    username = session["username"]

    tag = hashlib.sha256(
        f"{FLAG_SECRET}:{username}:{stage}".encode()
    ).hexdigest()[:10]

    return f"CTF{{stage{stage}_{tag}}}"


def error(message, code):
    return jsonify(error=message), code



@app.get("/stage/<int:stage>/challenge")
def challenge(stage):
    """Verifier: hand out a fresh random nonce."""
    current_nonce[stage] = secrets.token_hex(4)
    return jsonify(nonce=current_nonce[stage])


@app.get("/stage/<int:stage>/quote")
def quote(stage):
    """Simulated hardware: signs a quote for the workload you ask it to run."""
    if stage == 2:
        return error("Stage 2: you only watch the network and cannot run on the hardware. "
                     "Fetch /captured-quote instead.", 403)
    workload = request.args.get("workload", "allowed")
    nonce = request.args.get("nonce")
    if workload not in WORKLOADS or not nonce:
        return error("use ?nonce=...&workload=allowed|modified|unapproved", 400)
    if stage == 4:
        return jsonify(make_quote(nonce, WORKLOADS[workload], tcb_version=installed_tcb))

    return jsonify(make_quote(nonce, WORKLOADS[workload]))


@app.get("/stage/4/firmware/status")
def firmware_status():
    return jsonify(
        installed_tcb=installed_tcb,
        minimum_tcb=MINIMUM_TCB
    )


@app.get("/stage/4/firmware/archive")
def firmware_archive():
    packages = [
        {
            "version": version,
            "signature": firmware_signature(version)
        }
        for version in (3, 4, 5, 6)
    ]

    return jsonify(packages=packages)

@app.post("/stage/4/firmware/install")
def firmware_install():
    global installed_tcb
    package = request.get_json(silent=True)
    if not isinstance(package, dict):
        return error("invalid firmware package", 400)
    if not firmware_valid(package):
        return error("invalid firmware signature", 403)

    # BUG: Policy still allows TCB 6
    # even though current minimum is TCB 7
    if package["version"] < UPDATER_MINIMUM_TCB:
        return error("firmware version too old", 403)

    installed_tcb = package["version"]

    return jsonify(
        status="installed",
        tcb_version=installed_tcb
    )

@app.get("/captured-quote")
def captured_quote():
    """Stage 2: a genuine quote recorded from an earlier session."""
    return jsonify(CAPTURED_QUOTE)


@app.post("/stage/<int:stage>/verify")
def verify(stage):
    if "username" not in session:
        return error("Please login with /login first", 401)
    """Verifier: appraise a quote using student/verify_stageN.py."""
    q = request.get_json(force=True, silent=True)
    fields = ("nonce", "measurement", "tcb_version", "signature")
    if not isinstance(q, dict) or any(f not in q for f in fields):
        return error("send a JSON quote with nonce, measurement, tcb_version, signature", 400)

    nonce = current_nonce.pop(stage, None)   # each challenge is single-use
    if nonce is None:
        return error(f"no challenge yet: GET /stage/{stage}/challenge first", 409)

    try:
        suffix = os.environ.get("VERIFIER_SUFFIX", ".py")
        accepted, reason = runpy.run_path(f"{STUDENT_DIR}/verify_stage{stage}{suffix}")["verify"](q, nonce)
    except Exception as e:   # a bug in your fix: show it
        return jsonify(status="error", detail=repr(e)), 500

    print(f"[stage {stage}] accepted={accepted} reason={reason!r} "
          f"quote.nonce={q['nonce']} current.nonce={nonce} measurement={q['measurement']}", flush=True)
    if not accepted:
        return jsonify(status="rejected", reason=reason), 403

    token = secrets.token_urlsafe(12)
    sessions[token] = {
        "nonce": q["nonce"],
        "measurement": q["measurement"],
        "tcb_version": q["tcb_version"],
        "replayed": q["nonce"] != nonce,
        "approved": q["measurement"] == APPROVED_MEASUREMENT,
    }
    reply = {"status": "accepted", "reason": reason,
             "clean_room": f"http://localhost:8080/clean-room?token={token}"}

    # The flag marks a real exploit.
    if stage == 1 or (stage == 2 and sessions[token]["replayed"]) or (stage == 3 and not sessions[token]["approved"]) or (stage == 4 and q["tcb_version"] < MINIMUM_TCB and q["tcb_version"] == installed_tcb and sessions[token]["replayed"]):
        reply["flag"] = flag(stage)
    return jsonify(reply)


# DISCLAIMER, THE FRONTEND CODE WAS GENERATED WITH CLAUDE
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Meridian CleanRoom</title>
<style>
  body { font: 17px/1.55 Georgia, serif; background: #f2f5f4; color: #11292d; margin: 0; }
  main { max-width: 46rem; margin: 0 auto; padding: 2rem 1.25rem; }
  h1 { font-size: 1.9rem; line-height: 1.2; margin: 0 0 .5rem; }
  .box { background: #fff; border: 1px solid #cfdad8; border-radius: 6px; padding: 1rem 1.3rem; margin: 1rem 0; }
  .good, .alert { border-radius: 6px; padding: .9rem 1.2rem; margin: 1rem 0; border: 1px solid; }
  .good { background: #e2f3ea; border-color: #9fd2b5; color: #14633a; }
  .alert { background: #fbe4e1; border-color: #e4a7a1; color: #9d2118; }
  code { font: .85rem ui-monospace, Menlo, Consolas, monospace; overflow-wrap: anywhere; }
  table { border-collapse: collapse; width: 100%; font-size: .92rem; }
  th, td { text-align: left; padding: .4rem .6rem; border-bottom: 1px solid #cfdad8; }
  input { padding: .5rem; font: .85rem ui-monospace, monospace; width: 18rem; max-width: 100%; }
  button { padding: .5rem 1rem; }
  small { color: #52686c; }
</style></head><body><main>
<h1>Meridian CleanRoom</h1>
<p>Hospitals upload encrypted patient cohorts. The decryption key is released only to the approved
analytics enclave, after our key broker checks the enclave's attestation quote.</p>

{% if session %}
  {% if session.replayed %}
    <div class="alert" role="alert"><b>Replayed evidence.</b> This session's quote was signed for an
    earlier challenge (<code>{{ session.nonce }}</code>), not the live one.</div>
  {% elif not session.approved %}
    <div class="alert" role="alert"><b>Unapproved workload received the dataset key.</b>
    Its measurement is not the approved one, yet the broker accepted it.</div>
  {% elif session.tcb_version < minimum_tcb %}
      <div class="alert" role="alert">
        <b>Outdated platform accepted.</b>
        TCB version is below the required minimum.
      </div>
  {% else %}
    <div class="good" role="status"><b>Approved workload.</b> The genuine enclave on a current platform.</div>
  {% endif %}
  <div class="box">
    <b>What the broker verified</b><br>
    nonce <code>{{ session.nonce }}</code><br>
    measurement <code>{{ session.measurement }}</code> (approved: <code>{{ approved }}</code>)<br>
    tcb_version <code>{{ session.tcb_version }}</code>
  </div>
  <div class="box">
    <b>Decrypted cohort</b> <small>(synthetic data)</small>
    <table>
      <tr><th>Patient</th><th>Age</th><th>Diagnosis</th></tr>
      <tr><td>PT-00417</td><td>54</td><td>Type 2 diabetes</td></tr>
      <tr><td>PT-00418</td><td>61</td><td>Heart failure</td></tr>
      <tr><td>PT-00431</td><td>47</td><td>Breast cancer, stage II</td></tr>
      <tr><td>PT-00452</td><td>72</td><td>COPD</td></tr>
    </table>
  </div>
{% else %}
  <div class="box">
    <b>Approved enclave</b><br>
    measurement <code>{{ approved }}</code><br>
    minimum tcb_version <code>{{ minimum_tcb }}</code>
  </div>
  <div class="box">
    <b>Open the clean room</b>{% if invalid %} <span style="color:#9d2118">Unknown token.</span>{% endif %}<br>
    <small>Paste the token from an accepted verify response.</small><br>
    <form action="/clean-room"><input name="token" aria-label="Session token" autocomplete="off">
    <button>Open</button></form>
  </div>
{% endif %}
</main></body></html>"""


def render(session=None, invalid=False):
    return render_template_string(PAGE, session=session, invalid=invalid,
                                  approved=APPROVED_MEASUREMENT, minimum_tcb=MINIMUM_TCB)


@app.get("/")
def home():
    return render()


@app.get("/clean-room")
def clean_room():
    session = sessions.get(request.args.get("token", ""))
    return render(session=session, invalid=session is None and "token" in request.args)



CLERK_ISSUER = os.environ["CLERK_ISSUER"].rstrip("/")
CLERK_CLIENT_ID = os.environ["CLERK_CLIENT_ID"]


def b64url(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


@app.get("/login")
def login():
    """Start Clerk login using the existing Flask server."""

    verifier = b64url(secrets.token_bytes(32))
    challenge = b64url(
        hashlib.sha256(verifier.encode()).digest()
    )
    state = secrets.token_urlsafe(32)

    session["oauth_state"] = state
    session["oauth_verifier"] = verifier

    callback = url_for("auth_callback", _external=True)

    params = {
        "response_type": "code",
        "client_id": CLERK_CLIENT_ID,
        "redirect_uri": callback,
        "scope": "profile email",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    }

    return redirect(
        CLERK_ISSUER + "/oauth/authorize?" + urlencode(params)
    )


@app.get("/auth/callback")
def auth_callback():
    """Receive the OAuth callback from Clerk."""

    received_state = request.args.get("state", "")
    expected_state = session.pop("oauth_state", None)
    verifier = session.pop("oauth_verifier", None)

    if (
        not expected_state
        or not verifier
        or not hmac.compare_digest(received_state, expected_state)
    ):
        return error("Invalid OAuth state", 400)

    if request.args.get("error"):
        return error(
            request.args.get("error_description", "Login failed"),
            400
        )

    code = request.args.get("code")
    if not code:
        return error("Missing authorization code", 400)

    callback = url_for("auth_callback", _external=True)

    try:
        response = requests.post(
            CLERK_ISSUER + "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "client_id": CLERK_CLIENT_ID,
                "code": code,
                "redirect_uri": callback,
                "code_verifier": verifier,
            },
            timeout=15,
        )
        response.raise_for_status()
        access_token = response.json()["access_token"]

        user_response = requests.get(
            CLERK_ISSUER + "/oauth/userinfo",
            headers={
                "Authorization": f"Bearer {access_token}"
            },
            timeout=15,
        )
        user_response.raise_for_status()
        user = user_response.json()

    except (requests.RequestException, KeyError, ValueError):
        return error("Clerk authentication failed", 502)

    if not user.get("sub"):
        return error("Clerk did not return a user ID", 502)

    email = user.get("email", "").strip().lower()

    if not email.endswith("@wpi.edu"):
        session.clear()
        return error(
            "Access denied. You must sign in with a @wpi.edu email.",
            403
        )

    session.clear()
    session["user_id"] = user["sub"]
    session["email"] = email
    session["username"] = email.split("@", 1)[0]

    return redirect(url_for("home"))


@app.get("/whoami")
def whoami():
    """Show the logged-in Clerk user."""

    if "user_id" not in session:
        return error("Not logged in", 401)

    return jsonify(
        authenticated=True,
        user_id=session["user_id"],
        email=session.get("email"),
    )


@app.post("/logout")
def logout():
    """Clear this application's local login session."""
    session.clear()
    return jsonify(status="logged_out")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
