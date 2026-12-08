"""
You do NOT need to read this file to do the lab. The code you fix is in /student.
"""
import os
import runpy
import secrets
import base64
import requests
from flask import redirect, session, url_for
import jwt
import sqlite3
from contextlib import closing
from jwt import PyJWKClient
from flask import Flask, jsonify, request, render_template_string, render_template
from lab import *

STUDENT_DIR = os.environ.get("STUDENT_DIR", "/student")
FLAG_SECRET = os.environ.get("FLAG_SECRET", "change-me")


# most of the boilerplate is cribbed from the flask docs
app = Flask(__name__, template_folder=".")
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

DATABASE_PATH = os.environ.get(
    "DATABASE_PATH", "data/progress.db"
)


def progress_db():
    os.makedirs(
        os.path.dirname(os.path.abspath(DATABASE_PATH)),
        exist_ok=True
    )
    return sqlite3.connect(DATABASE_PATH, timeout=15)


def init_progress():
    with closing(progress_db()) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS user_progress (
                username TEXT PRIMARY KEY NOT NULL,
                stage1 INTEGER NOT NULL DEFAULT 0,
                stage2 INTEGER NOT NULL DEFAULT 0,
                stage3 INTEGER NOT NULL DEFAULT 0,
                stage4 INTEGER NOT NULL DEFAULT 0
            )
        """)


def register_user(username):
    with closing(progress_db()) as db, db:
        db.execute("""
            INSERT OR IGNORE INTO user_progress (username)
            VALUES (?)
        """, (username,))


def complete_stage(username, stage):
    if stage not in (1, 2, 3, 4):
        raise ValueError("Invalid stage")

    column = f"stage{stage}"

    with closing(progress_db()) as db, db:
        db.execute(f"""
            INSERT INTO user_progress (username, {column})
            VALUES (?, 1)
            ON CONFLICT(username)
            DO UPDATE SET {column} = 1
        """, (username,))


init_progress()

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

@app.get("/stage/<int:stage>/status")
def stage_status(stage):
    if stage not in (1, 2, 3, 4):
        return jsonify(error="Invalid stage"), 404

    progress = get_progress(session["username"])

    return jsonify(
        complete=progress[f"stage{stage}"]
    )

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
    reply = {
        "status": "accepted",
        "reason": reason
    }

    # The flag marks a real exploit.
    if stage == 1 or (stage == 2 and sessions[token]["replayed"]) or (stage == 3 and not sessions[token]["approved"]) or (stage == 4 and q["tcb_version"] < MINIMUM_TCB and q["tcb_version"] == installed_tcb and sessions[token]["replayed"]):
        complete_stage(session["username"], stage)
        reply["flag"] = flag(stage)
        reply["redirect"] = url_for(
            "stage_complete", stage=stage
        )
    return jsonify(reply)



@app.get("/")
def home():
    stage = next_stage(session["username"])

    if stage == 5:
        return redirect(url_for("all_complete"))

    return redirect(
        url_for("stage_page", stage=stage)
    )



CLERK_ISSUER = os.environ["CLERK_ISSUER"].rstrip("/")
CLERK_CLIENT_ID = os.environ["CLERK_CLIENT_ID"]


def b64url(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()

CLERK_SECRET_KEY = os.environ["CLERK_SECRET_KEY"]

APP_ORIGIN = os.environ.get(
    "APP_ORIGIN", "http://localhost:8080"
)

jwks_client = PyJWKClient(
    CLERK_ISSUER + "/.well-known/jwks.json"
)


@app.get("/login")
def login_page():
    if "username" in session:
        return redirect(url_for("home"))
    return render_template(
        "login.html",
        clerk_issuer=CLERK_ISSUER,
        clerk_publishable_key=os.environ[
            "CLERK_PUBLISHABLE_KEY"
        ]
    )


@app.post("/auth/session")
def auth_session():
    authorization = request.headers.get(
        "Authorization", ""
    )

    if not authorization.startswith("Bearer "):
        return error("Missing session token", 401)

    token = authorization[7:]

    try:
        signing_key = jwks_client.get_signing_key_from_jwt(
            token
        )

        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=CLERK_ISSUER,
            options={
                "verify_aud": False,
                "require": [
                    "exp", "iat", "nbf",
                    "sub", "iss", "sid", "azp"
                ]
            },
            leeway=5
        )

        if claims["azp"] != APP_ORIGIN:
            return error("Invalid authorized party", 401)

        if claims.get("sts") == "pending":
            return error("Incomplete session", 401)

        user_id = claims["sub"]

        response = requests.get(
            f"https://api.clerk.com/v1/users/{user_id}",
            headers={
                "Authorization": f"Bearer {CLERK_SECRET_KEY}"
            },
            timeout=15
        )

        response.raise_for_status()
        user = response.json()

    except jwt.PyJWTError:
        return error("Invalid Clerk session", 401)

    except (requests.RequestException, ValueError):
        return error("Clerk authentication failed", 502)

    if user.get("banned") or user.get("locked"):
        return error("Account disabled", 403)

    primary_id = user.get("primary_email_address_id")
    email = ""

    for address in user.get("email_addresses", []):
        if address.get("id") == primary_id:
            verification = address.get("verification") or {}

            if verification.get("status") == "verified":
                email = address.get(
                    "email_address", ""
                ).strip().lower()

            break

    if not email.endswith("@wpi.edu"):
        session.clear()
        return error(
            "Access denied. You must sign in with a @wpi.edu email.",
            403
        )

    session.clear()
    session["user_id"] = user_id
    session["email"] = email
    session["username"] = email.split("@", 1)[0]
    register_user(session["username"])
    return jsonify(authenticated=True)

def get_progress(username):
    with closing(progress_db()) as db:
        row = db.execute("""
            SELECT stage1, stage2, stage3, stage4
            FROM user_progress
            WHERE username = ?
        """, (username,)).fetchone()

    return {
        f"stage{i}": bool(value)
        for i, value in enumerate(
            row or (0, 0, 0, 0), 1
        )
    }

def next_stage(username):
    progress = get_progress(username)

    for stage in range(1, 5):
        if not progress[f"stage{stage}"]:
            return stage

    return 5

def stage_unlocked(username, stage):
    progress = get_progress(username)

    return all(
        progress[f"stage{i}"]
        for i in range(1, stage)
    )


@app.before_request
def auth_middleware():
    public_endpoints = {
        "login_page",
        "auth_session",
        "static"
    }

    if request.endpoint in public_endpoints:
        return None

    is_api = (
        request.path.startswith("/stage/")
        or request.path in (
            "/captured-quote",
            "/logout"
        )
    )

    if "username" not in session:
        if is_api:
            return jsonify(error="Login required"), 401

        return redirect(url_for("login_page"))

    username = session["username"]

    stage = (request.view_args or {}).get("stage")

    if request.path == "/captured-quote":
        stage = 2

    if request.path.startswith("/stage/4/firmware/"):
        stage = 4

    if stage is not None:
        if stage not in (1, 2, 3, 4):
            return jsonify(error="Invalid stage"), 404

        if not stage_unlocked(username, stage):
            if is_api:
                return jsonify(
                    error="Stage is locked",
                    required_stage=next_stage(username)
                ), 403

            return redirect(url_for("home"))

@app.get("/stage<int:stage>.html")
def stage_page(stage):
    username = session["username"]
    progress = get_progress(username)

    if progress[f"stage{stage}"]:
        return redirect(
            url_for("stage_complete", stage=stage)
        )

    return render_template(
        f"stage{stage}.html",
        username=username,
        stage=stage,
        progress=progress
    )


@app.get("/stage<int:stage>-complete.html")
def stage_complete(stage):
    username = session["username"]
    progress = get_progress(username)

    if not progress[f"stage{stage}"]:
        return redirect(
            url_for("stage_page", stage=stage)
        )

    return render_template(
        f"stage{stage}-complete.html",
        username=username,
        stage=stage,
        progress=progress
    )


@app.get("/complete.html")
def all_complete():
    username = session["username"]

    if next_stage(username) != 5:
        return redirect(url_for("home"))

    return render_template(
        "complete.html",
        username=username
    )

@app.post("/logout")
def logout():
    """Clear this application's local login session."""
    session.clear()
    return jsonify(ok=True)

    stages = row or (0, 0, 0, 0)

    return jsonify(
        username=username,
        stage1=bool(stages[0]),
        stage2=bool(stages[1]),
        stage3=bool(stages[2]),
        stage4=bool(stages[3]),
        complete=all(stages)
    )

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
