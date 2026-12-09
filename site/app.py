"""
You do NOT need to read this file to do the lab. The code you fix is in /student.
"""
import os
import runpy
import secrets
import base64
import hashlib
import hmac
import threading
import urllib.parse
import requests
from flask import redirect, session, url_for
import jwt
import sqlite3
from contextlib import closing
from jwt import PyJWKClient
from flask import (
    Flask,
    abort,
    jsonify,
    request,
    render_template,
    send_from_directory,
)
from werkzeug.middleware.proxy_fix import ProxyFix
from lab import *
from portal_data import FINANCIALS, HINTS, PATIENTS, PORTALS
from stage_material import (
    PORTAL_CODE,
    PORTAL_CODE_TITLE,
    PORTAL_STICKIES,
    STAGE_CODE,
    STAGE_CODE_TITLE,
    STAGE_STICKIES,
)

STUDENT_DIR = os.environ.get("STUDENT_DIR", "/student")
FLAG_SECRET = os.environ.get("FLAG_SECRET", "change-me")


# most of the boilerplate is cribbed from the flask docs
app = Flask(__name__, template_folder=".")
app.secret_key = os.environ["FLASK_SECRET_KEY"]

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Caddy terminates TLS in the NixOS deployment, so the browser only ever
    # talks HTTPS. Keep this off for plain-HTTP local/docker development.
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1",
)

# Caddy/some other reverse proxy forwards the original scheme and host. Without
# this, url_for() would emit http:// URLs behind the HTTPS terminator.
app.wsgi_app = ProxyFix(
    app.wsgi_app,
    x_for=1,
    x_proto=1,
    x_host=1,
    x_port=1,
)

# Keyed by (username, stage): two students working on the same stage must not
# overwrite each other's nonce.
current_nonce = {}
sessions = {}

CAPTURED_QUOTE = make_quote("11112222", APPROVED_MEASUREMENT)
WORKLOADS = {
    "allowed": APPROVED_MEASUREMENT,
    "modified": MODIFIED_MEASUREMENT,
    "unapproved": UNAPPROVED_MEASUREMENT,
}

# Firmware state is per-student: on a shared hosted server one student
# downgrading the simulated platform must not hand everyone else the Stage 4
# shortcut.
_tcb_lock = threading.Lock()
_installed_tcb = {}


def installed_tcb_for(username):
    with _tcb_lock:
        return _installed_tcb.get(username, PLATFORM_TCB)


def set_installed_tcb(username, version):
    with _tcb_lock:
        _installed_tcb[username] = version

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
        db.execute("""
            CREATE TABLE IF NOT EXISTS prescriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                patient_id TEXT NOT NULL,
                drug TEXT NOT NULL,
                dose TEXT NOT NULL,
                frequency TEXT NOT NULL,
                quantity TEXT NOT NULL,
                refills INTEGER NOT NULL DEFAULT 0,
                instructions TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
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


def portal_key(stage):
    """The login key for a patient portal, returned by the stage's API exploit.

    This is deliberately separate from the CTF flag. The flag lives inside the
    portal; the key is what the student has to obtain with curl.
    """
    username = session["username"]

    tag = hmac.new(
        FLAG_SECRET.encode(),
        f"portal:{username}:{stage}".encode(),
        hashlib.sha256,
    ).hexdigest()[:12].upper()

    return f"ACCESS-{stage}-{tag}"


def lab_token(username):
    """A per-student token so the API can be driven from curl.

    The browser session and this token identify the same student. The token is
    shown on the stage page; it is not the portal key and not the CTF flag.
    """
    signature = hmac.new(
        str(app.secret_key).encode(),
        f"lab-token:{username}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]

    return f"{username}.{signature}"


def username_from_lab_token(token):
    if not token or "." not in token:
        return None

    username, _, signature = token.rpartition(".")

    if not username or not signature:
        return None

    if len(username) > 80 or not all(
        char.isalnum() or char in "._-" for char in username
    ):
        return None

    expected = hmac.new(
        str(app.secret_key).encode(),
        f"lab-token:{username}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]

    if hmac.compare_digest(signature, expected):
        return username

    return None


def error(message, code):
    return jsonify(error=message), code



@app.get("/stage/<int:stage>/challenge")
def challenge(stage):
    """Verifier: hand out a fresh random nonce for this user and stage."""
    key = (session["username"], stage)
    current_nonce[key] = secrets.token_hex(4)
    return jsonify(nonce=current_nonce[key])


@app.get("/stage/<int:stage>/quote")
def quote(stage):
    """Simulated hardware: signs a quote for the workload you ask it to run."""
    if stage == 2:
        return error("Stage 2: you only watch the network and cannot run on the hardware. "
                     "Fetch /captured-quote instead.", 403)
    nonce = request.args.get("nonce")
    if not nonce:
        return error("use ?nonce=...", 400)

    if stage == 3:
        # Stage 3 hardware only exposes the debug build.  The optional salt is
        # appended to the build string before it is measured, which is exactly
        # the knob a collision search needs.
        workload = request.args.get("workload", "modified")
        if workload != "modified":
            return error(
                "Stage 3: only the debug build is available; "
                "use ?workload=modified&salt=...",
                400,
            )
        salt = request.args.get("salt", "")
        if len(salt) > 64:
            return error("salt is too long (max 64 characters)", 400)
        return jsonify(make_quote(nonce, s3_measurement(S3_DEBUG_BUILD + salt)))

    workload = request.args.get("workload", "allowed")
    if workload not in WORKLOADS:
        return error("use ?nonce=...&workload=allowed|modified|unapproved", 400)
    if stage == 4:
        return jsonify(make_quote(
            nonce,
            WORKLOADS[workload],
            tcb_version=installed_tcb_for(session["username"]),
        ))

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
        installed_tcb=installed_tcb_for(session["username"]),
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
    package = request.get_json(silent=True)
    if not isinstance(package, dict):
        return error("invalid firmware package", 400)
    if not firmware_valid(package):
        return error("invalid firmware signature", 403)

    # BUG: Policy still allows TCB 6
    # even though current minimum is TCB 7
    if package["version"] < UPDATER_MINIMUM_TCB:
        return error("firmware version too old", 403)

    set_installed_tcb(session["username"], package["version"])

    return jsonify(
        status="installed",
        tcb_version=package["version"]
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

    nonce = current_nonce.pop(
        (session["username"], stage), None
    )   # each challenge is single-use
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
        "approved": (
            q["measurement"] in S3_APPROVED_MEASUREMENTS
            if stage == 3
            else q["measurement"] == APPROVED_MEASUREMENT
        ),
    }
    reply = {
        "status": "accepted",
        "reason": reason
    }

    # A successful exploit marks the stage complete and hands back the portal
    # login key. The CTF flag is NOT returned here: it is inside the portal.
    user_tcb = installed_tcb_for(session["username"])

    if stage == 1 or (stage == 2 and sessions[token]["replayed"]) or (stage == 3 and not sessions[token]["approved"]) or (stage == 4 and q["tcb_version"] < MINIMUM_TCB and q["tcb_version"] == user_tcb and sessions[token]["replayed"]):
        complete_stage(session["username"], stage)
        reply["portal_key"] = portal_key(stage)
        reply["portal_url"] = url_for("portal", stage=stage)
        reply["message"] = (
            f"Exploit accepted. Use portal_key to sign in to the Stage {stage} "
            "patient portal. The CTF flag is inside the portal."
        )
    return jsonify(reply)


# ---------------------------------------------------------------------------
# Patient portals
#
# Each portal sits behind the normal Clerk login. Stage 1 is deliberately open
# (a walkthrough); stages 2-4 require the CTF flag for that stage as the access
# key. The flag is checked server-side with a constant-time comparison and is
# never rendered into the HTML.
# ---------------------------------------------------------------------------

RX_FIELDS = ("drug", "dose", "frequency", "quantity", "instructions")
RX_LIMITS = {
    "drug": 120,
    "dose": 60,
    "frequency": 60,
    "quantity": 40,
    "instructions": 400,
}


def csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(24)
        session["csrf_token"] = token
    return token


def csrf_valid():
    expected = session.get("csrf_token", "")
    supplied = request.form.get("csrf_token", "")
    if not expected:
        return False
    return hmac.compare_digest(
        supplied.encode("utf-8", "replace"),
        expected.encode("utf-8", "replace"),
    )


def portal_unlocked(stage):
    return bool(session.get("portal_unlocked", {}).get(str(stage)))


def set_portal_unlocked(stage, unlocked):
    # Reassign the dict so Flask notices the session changed.
    state = dict(session.get("portal_unlocked", {}))
    if unlocked:
        state[str(stage)] = True
    else:
        state.pop(str(stage), None)
    session["portal_unlocked"] = state


def portal_context(stage, **extra):
    context = {
        "stage": stage,
        "username": session["username"],
        "progress": get_progress(session["username"]),
        "patient": PATIENTS[stage],
        "financials": FINANCIALS,
        "hints": STAGE_STICKIES[stage],
        "portal": PORTALS[stage],
        "unlocked": portal_unlocked(stage),
        "csrf": csrf_token(),
        "flag": flag(stage),
        "code": STAGE_CODE[stage],
        "code_title": STAGE_CODE_TITLE[stage],
        "captured_quote": None,
    }
    if stage == 4 and context["unlocked"]:
        context["prescriptions"] = list_prescriptions(
            session["username"], PATIENTS[4]["id"]
        )
    context.update(extra)
    return context


def list_prescriptions(username, patient_id):
    with closing(progress_db()) as db:
        rows = db.execute("""
            SELECT id, drug, dose, frequency, quantity, refills,
                   instructions, created_at
            FROM prescriptions
            WHERE username = ? AND patient_id = ?
            ORDER BY id DESC
        """, (username, patient_id)).fetchall()

    columns = (
        "id",
        "drug",
        "dose",
        "frequency",
        "quantity",
        "refills",
        "instructions",
        "created_at",
    )
    return [dict(zip(columns, row)) for row in rows]


@app.get("/portal")
def portal_index():
    username = session["username"]
    return render_template(
        "portal-index.html",
        username=username,
        progress=get_progress(username),
        portals=PORTALS,
        unlocked={stage: portal_unlocked(stage) for stage in PORTALS},
        available={
            stage: stage_unlocked(username, stage) for stage in PORTALS
        },
        hints=PORTAL_STICKIES,
        code=PORTAL_CODE,
        code_title=PORTAL_CODE_TITLE,
    )


@app.get("/portal/<int:stage>")
def portal(stage):
    if stage not in PORTALS:
        abort(404)

    return render_template("portal.html", **portal_context(stage))


@app.post("/portal/<int:stage>/login")
def portal_login(stage):
    if stage not in PORTALS:
        abort(404)

    if not csrf_valid():
        return render_template(
            "portal.html",
            **portal_context(
                stage, error="Your session expired. Reload the page and retry."
            ),
        ), 400

    submitted = (request.form.get("key") or "").strip()
    expected = portal_key(stage)
    if not hmac.compare_digest(
        submitted.encode("utf-8", "replace"),
        expected.encode("utf-8", "replace"),
    ):
        return render_template(
            "portal.html",
            **portal_context(
                stage,
                error=(
                    f"That access key is not valid for the Stage {stage} "
                    "portal. Use the portal_key returned by the stage's "
                    "attestation API."
                ),
            ),
        ), 403

    set_portal_unlocked(stage, True)
    return redirect(url_for("portal", stage=stage))


@app.post("/portal/<int:stage>/lock")
def portal_lock(stage):
    if stage not in PORTALS:
        abort(404)

    if csrf_valid():
        set_portal_unlocked(stage, False)

    return redirect(url_for("portal", stage=stage))


@app.get("/portal/api/<int:stage>")
def portal_api(stage):
    """JSON view of the data in an unlocked portal (read-only)."""
    if stage not in PORTALS:
        return error("Invalid portal", 404)

    if not portal_unlocked(stage):
        return error("Portal locked", 403)

    payload = {
        "stage": stage,
        "flag": flag(stage),
        "patient": PATIENTS[stage],
    }

    if stage == 3:
        payload["financials"] = FINANCIALS

    if stage == 4:
        payload["prescriptions"] = list_prescriptions(
            session["username"], PATIENTS[4]["id"]
        )

    return jsonify(payload)


@app.post("/portal/4/prescribe")
def portal_prescribe():
    if not portal_unlocked(4):
        return redirect(url_for("portal", stage=4))

    if not csrf_valid():
        return render_template(
            "portal.html",
            **portal_context(
                4, error="Your session expired. Reload the page and retry."
            ),
        ), 400

    values = {
        field: (request.form.get(field) or "").strip()
        for field in RX_FIELDS
    }

    for field, limit in RX_LIMITS.items():
        if not values[field]:
            return render_template(
                "portal.html",
                **portal_context(4, error=f"Missing {field}."),
            ), 400
        if len(values[field]) > limit:
            return render_template(
                "portal.html",
                **portal_context(
                    4, error=f"{field.capitalize()} is too long."
                ),
            ), 400

    try:
        refills = int((request.form.get("refills") or "0").strip())
    except ValueError:
        refills = -1

    if refills < 0 or refills > 12:
        return render_template(
            "portal.html",
            **portal_context(4, error="Refills must be a number from 0 to 12."),
        ), 400

    with closing(progress_db()) as db, db:
        db.execute("""
            INSERT INTO prescriptions (
                username, patient_id, drug, dose, frequency,
                quantity, refills, instructions
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            session["username"],
            PATIENTS[4]["id"],
            values["drug"],
            values["dose"],
            values["frequency"],
            values["quantity"],
            refills,
            values["instructions"],
        ))

    return redirect(url_for("portal", stage=4))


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

def normalize_origin(value):
    """Return scheme://host[:port] with no path, query, or trailing slash."""
    value = (value or "").strip()
    if not value:
        return ""

    try:
        parsed = urllib.parse.urlsplit(value)
    except ValueError:
        return value.rstrip("/").lower()

    if not parsed.scheme or not parsed.hostname:
        return value.rstrip("/").lower()

    scheme = parsed.scheme.lower()
    host = parsed.hostname.lower()

    try:
        port = parsed.port
    except ValueError:
        port = None

    # Drop default ports so https://example.com and
    # https://example.com:443 compare as the same origin.
    if port and not (
        (scheme == "http" and port == 80)
        or (scheme == "https" and port == 443)
    ):
        host = f"{host}:{port}"

    return f"{scheme}://{host}"


APP_ORIGIN = normalize_origin(
    os.environ.get("APP_ORIGIN", "http://localhost:8080")
)

# Clerk's `azp` claim is the Origin of the request that minted the session
# token. With SSO / the Account Portal that is not necessarily APP_ORIGIN, so
# enforcing an exact match breaks legitimate logins. Set this to a
# comma-separated allowlist to enforce strict azp checking; leave it unset to
# trust any azp on a token whose signature and issuer have already been
# verified against this Clerk instance.
_authorized_parties = [
    normalize_origin(item)
    for item in os.environ.get(
        "CLERK_AUTHORIZED_PARTIES", ""
    ).split(",")
    if item.strip()
]

if "*" in _authorized_parties:
    CLERK_AUTHORIZED_PARTIES = None
elif _authorized_parties:
    CLERK_AUTHORIZED_PARTIES = set(_authorized_parties)
else:
    CLERK_AUTHORIZED_PARTIES = None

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
                    "sub", "iss", "sid"
                ]
            },
            leeway=5
        )

        # azp is optional (Clerk omits it for some top-level navigations) and
        # may be the Account Portal origin after SSO. Only enforce it when an
        # explicit allowlist is configured.
        azp = normalize_origin(claims.get("azp"))
        if CLERK_AUTHORIZED_PARTIES is not None:
            if not azp:
                return error(
                    "Session token is missing its authorized party", 401
                )
            if azp not in CLERK_AUTHORIZED_PARTIES:
                app.logger.warning(
                    "Clerk azp %r is not in CLERK_AUTHORIZED_PARTIES %r",
                    azp,
                    sorted(CLERK_AUTHORIZED_PARTIES),
                )
                return error("Invalid authorized party", 401)
        elif azp and azp != APP_ORIGIN:
            app.logger.info(
                "Accepting Clerk azp %r (APP_ORIGIN is %r); "
                "set CLERK_AUTHORIZED_PARTIES to enforce exact origins.",
                azp,
                APP_ORIGIN,
            )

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

    # curl-friendly authentication. The stage page shows each student a token
    # that is the equivalent of their browser session for API calls.
    lab_user = username_from_lab_token(
        request.headers.get("X-Lab-Token")
        or request.args.get("lab_token")
    )
    if lab_user:
        session["username"] = lab_user
        session.setdefault("email", f"{lab_user}@wpi.edu")
        register_user(lab_user)

    is_api = (
        request.path.startswith("/stage/")
        or request.path.startswith("/portal/api/")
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
    if stage not in (1, 2, 3, 4):
        abort(404)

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
        progress=progress,
        hints=STAGE_STICKIES[stage],
        lab_token=lab_token(username),
        drawer_quote=CAPTURED_QUOTE if stage == 2 else None,
        code=STAGE_CODE[stage],
        code_title=STAGE_CODE_TITLE[stage],
        s3_family_prefix=S3_FAMILY_PREFIX,
        s3_patch_count=S3_PATCH_COUNT,
        s3_prefix_hex=S3_PREFIX_HEX,
        s3_debug_build=S3_DEBUG_BUILD,
        s3_reference_measurement=S3_REFERENCE_MEASUREMENT,
    )


@app.get("/stage<int:stage>-complete.html")
def stage_complete(stage):
    if stage not in (1, 2, 3, 4):
        abort(404)

    username = session["username"]
    progress = get_progress(username)

    if not progress[f"stage{stage}"]:
        return redirect(
            url_for("stage_page", stage=stage)
        )

    return render_template(
        "stage-complete.html",
        username=username,
        stage=stage,
        progress=progress,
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


@app.get("/demo.mp4")
def demo_video():
    """Full walkthrough video, only after all four stages are complete."""
    username = session.get("username")
    if not username or next_stage(username) != 5:
        abort(404)

    return send_from_directory(
        app.static_folder,
        "demo.mp4",
        conditional=True,
    )


@app.post("/logout")
def logout():
    """Clear this application's local login session."""
    session.clear()
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8080")),
        threaded=True,
    )
