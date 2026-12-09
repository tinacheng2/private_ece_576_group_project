# Meridian remote-attestation lab (private server)

This repository is the private/instructor side of the ECE 576 remote-attestation
exercise. It contains:

- the attestation lab and student verifiers,
- a Clerk-gated patient-portal game layered on top of the lab, and
- a Nix flake/NixOS module for hosting the whole thing over HTTPS on a small
  machine.ch

All patients, charts, balances, and prescriptions in the portals are
**fabricated**. Do not put real patient data in this system.

## Project Submission
Here is the Final Project Report: [[Link](final-submission-stuff/ECE576_Final_Report.pdf)]

Here is the Five-Minute Introduction: 
- [[Audio Version (MP3)](final-submission-stuff/crypto-final-intro.mp3)]
- [[Video Version (MP4)](final-submission-stuff/crypto-final-intro.mp4)]

The recording serves as an introduction to the game, with the
video version also providing a visual demonstration of the gameplay.

**Note:** Due to GitHub's media playback limitations, please download
the MP3 or MP4 file and open it using a local media player.

The student-facing lab guide and reference verifier implementations live in the
separate public repository: [[Link](https://github.com/connellpaxton/ece-576-remote-attestation-game)]

## What students do

1. Sign in with a `@wpi.edu` Clerk account.
2. Open a stage page (`/stage1.html` … `/stage4.html`). Each stage is a WebGL
   attendant workstation: the CRT monitor shows the briefing, the per-account
   **lab token**, and the terminal pattern; the notepad in front holds the
   stripped-down verifier logic; sticky notes pinned to the monitor hold the
   previous attendant's login details and hints.
3. Use `curl` from your own terminal against the stage API to obtain a
   `portal_key`: request a challenge, produce the required evidence, and post
   it to `POST /stage/<stage>/verify`. The response contains `portal_key` (not
   the flag). Stage 1 has a complete walkthrough; later stages give the
   endpoints and expect the student to work out the request from the code.
4. Open `/portal`, paste the key into the matching portal, and read the patient
   chart. The CTF flag is inside the chart in a flashing flag block.

The workstation is rendered with Three.js/WebGL. Click the monitor to zoom the
screen, click the notepad to read the code, click the desk drawer to read the
captured printout, and click a sticky note to enlarge it. If WebGL is
unavailable (or on a narrow screen), the page falls back to a plain terminal
layout with a DOM code viewer.

### Portal keys

| Portal | Path        | Access key                        | Patient shown |
| ------ | ----------- | --------------------------------- | ------------- |
| 1      | `/portal/1` | `portal_key` from the Stage 1 API | Jordan Avery |
| 2      | `/portal/2` | `portal_key` from the Stage 2 API | Morgan Blake |
| 3      | `/portal/3` | `portal_key` from the Stage 3 API | Riley Chen (financials) |
| 4      | `/portal/4` | `portal_key` from the Stage 4 API | Sam Diaz (ePrescribing) |

A portal only accepts a key after its stage is unlocked, so students cannot skip
the lab sequence. Portal keys are derived per student:

```text
ACCESS-<N>-uppercase(hex(hmac_sha256(FLAG_SECRET, "portal:<clerk-username>:<N>"))[:12])
```

The keys are user-bound and checked with a constant-time comparison. They are
never rendered into a locked portal page. The flag itself is derived separately:

```text
CTF{stage<N>_sha256("<FLAG_SECRET>:<clerk-username>:<N>")[:10]}
```

and is only rendered inside an unlocked portal (plus the unlocked
`GET /portal/api/<stage>` response).

### Stage 3 fingerprint

Stage 3 models a truncated measurement. The simulated hardware measures a
build with SHA-1 (the full 40-hex digest is returned in the quote), and the
broker trusts every build in the `meridian-analytics-1.4.0` through
`meridian-analytics-1.4.4095` patch line. The verifier only compares the first
six hex characters (24 bits) of the digest.

The hardware quote endpoint exposes the debug build
`meridian-analytics-1.4.2+debug` and appends a caller-supplied `salt` to the
build string before hashing it. Because 4096 approved fingerprints live in a
24-bit space, a birthday-style search over salts finds a colliding debug build
in a few thousand tries. The intended solve is to write a short program (or a
`sha1sum` loop) and quote the colliding build:

```bash
curl -sS -G -H "X-Lab-Token: $LAB" "$BASE/stage/3/quote" \
  --data-urlencode "nonce=$NONCE" \
  --data-urlencode "workload=modified" \
  --data-urlencode "salt=$SALT"
```

### Sticky-note hints

Each workstation has a **Show hints** button in the lower-left HUD. The physical
sticky notes (and the DOM fallback drawer) are hidden by default and stay hidden
until the student explicitly opens them. The same notes appear on the stage
briefing pages. In the 3D scene the notes are real paper planes on the monitor;
click one to read it.

### Portal behavior

- `GET /portal` — portal chooser with progress and availability.
- `GET /portal/<stage>` — key login (with toggleable sticky-note hints) or the
  unlocked portal.
- `POST /portal/<stage>/login` — accepts `portal_key` for every stage.
- `POST /portal/<stage>/lock` — clear this session's portal access.
- `GET /portal/api/<stage>` — read-only JSON view, only when unlocked in the
  current session; includes the flag for that stage.
- `POST /portal/4/prescribe` — write a prescription for the stage 4 patient.
  Prescriptions are stored in SQLite per Clerk user and patient.

The stage pages also expose a curl-friendly lab token (`X-Lab-Token` header or
`lab_token` query parameter), so the API can be used without browser cookies.
The token is derived from the Flask secret and the student's Clerk username.

The portal game lives in `site/portal_data.py` (fabricated data),
`site/stage_material.py` (verifier source and sticky-note text),
`site/portal-index.html`, `site/portal.html`, and the workstation shell:
`site/workstation_base.html`, `site/static/workstation.js`,
`site/static/workstation.css`, and the vendored `site/static/three.module.js`.

### Walkthrough video

`site/static/demo.mp4` is the annotated four-stage walkthrough (159 s, 1080p).
It shows the terminal and browser side by side, the notepad close-ups, the
sticky-note hints, and an observation note for each verifier flaw. The recording
ends with all four flags.

The video is gated: `GET /demo.mp4` only serves it to a signed-in student who
has completed all four stages. The final page (`/complete.html`) embeds a player
and a direct link in the **Full walkthrough** panel. Incomplete accounts receive
`404`, so the recording cannot be used to bypass the lab.

The file is about 12 MB. Keep it in `site/static/` so both the Nix package and
`run.sh` deployment include it.

## Architecture

```text
browser --HTTPS--> Caddy --HTTP--> Waitress (4 threads) --> Flask app
                                                         |-- Clerk OIDC login
                                                         |-- SQLite progress/prescriptions
                                                         `-- student verifier scripts
```

- **Flask + Waitress** — small, single-process deployment. Four threads is
  plenty for classroom concurrency.
- **Caddy** — terminates TLS and obtains/renews certificates automatically.
- **SQLite** — one database at `DATABASE_PATH` (default
  `/var/lib/meridian/progress.db` in the NixOS module). It stores per-student
  stage progress and stage-4 prescriptions.
- **In-memory state** — nonces and simulated firmware/TCB state are kept in
  process memory. A restart invalidates outstanding challenges and resets the
  simulated platform to the approved TCB. That is acceptable for this lab.
- **Per-student isolation** — nonces are keyed by `(username, stage)`, and
  firmware downgrades are tracked per user, so one student cannot help or hurt
  another on a shared hosted server.
- **Clerk** — the login gate. Only `@wpi.edu` addresses are accepted by
  `/auth/session`.

## Configuration

Environment variables:

| Variable | Purpose |
| -------- | ------- |
| `FLASK_SECRET_KEY` | Signs the Flask session cookie. Required. |
| `FLAG_SECRET` | Secret used to derive per-student CTF flags and portal keys. Required. |
| `CLERK_ISSUER` | Clerk instance issuer URL (e.g. `https://xxx.clerk.accounts.dev`). |
| `CLERK_CLIENT_ID` | Clerk application client ID. |
| `CLERK_PUBLISHABLE_KEY` | Clerk publishable key used by the login page. |
| `CLERK_SECRET_KEY` | Clerk secret key used to look up the authenticated user. |
| `APP_ORIGIN` | Browser origin of the app. Must match a Clerk allowed origin. |
| `CLERK_AUTHORIZED_PARTIES` | Optional comma-separated `azp` allowlist (e.g. app origin plus Account Portal origin). Unset accepts any `azp` from the verified Clerk issuer; `*` is an explicit version of that default. |
| `SESSION_COOKIE_SECURE` | `1` when served over HTTPS, `0` for local HTTP. |
| `DATABASE_PATH` | SQLite file path. Parent directory is created automatically. |
| `STUDENT_DIR` | Directory containing `verify_stage*.py`. |
| `VERIFIER_SUFFIX` | `.py` for source, `.pyc` for the Docker image. |
| `HOST` / `PORT` / `THREADS` | Waitress bind settings used by the Nix runner. |

Copy `.env.example` to `.env` and fill in real values. **`.env` is ignored by
git and must never be committed.** The `.env` in this working tree contains
real-looking secrets; keep it local.

Clerk configuration:

1. Add the deployment origin to the Clerk application's allowed origins, e.g.
   `https://lab.example.com`.
2. Set `APP_ORIGIN` to exactly that value (the NixOS module does this
   automatically from `services.meridian.domain`).
3. Make sure the Clerk instance matches `CLERK_ISSUER`.
4. `CLERK_AUTHORIZED_PARTIES` is optional. Leave it unset for SSO-friendly
   behavior: `/auth/session` still verifies the signature, issuer, and Clerk
   user lookup, but accepts any `azp` origin on tokens from this Clerk
   instance. For strict CSRF/origin pinning, set it to the app origin plus the
   Clerk Account Portal origin, e.g.
   `CLERK_AUTHORIZED_PARTIES=https://lab.example.com,https://accounts.example.com`.

**"Invalid authorized party" after SSO:** Clerk's `azp` claim is the origin
that minted the token, not the user's organization or email domain. SSO and
the Account Portal commonly mint on `https://accounts.<your-domain>` or omit
`azp` entirely, so the old exact-match check rejected valid logins. The app now
normalizes origins and only enforces `azp` when
`CLERK_AUTHORIZED_PARTIES` is set.

## Local development

### Quick start (`run.sh`)

```bash
cp .env.example .env
$EDITOR .env          # fill in Clerk and secrets

./run.sh              # uses a fresh ./result, .venv/Python, or bootstraps .venv
./run.sh --rebuild    # nix build into ./result, then run it
./run.sh --nix        # build/run through the flake without touching ./result
./run.sh --docker     # docker compose up --build
./run.sh --port 9000  # override the listen port
```

`run.sh` loads `.env` without executing it, fills in local-dev defaults for
`DATABASE_PATH`/`STUDENT_DIR`/`VERIFIER_SUFFIX`, verifies the workstation static
assets and `stage_material.py` are present, checks for the required secrets, and
starts Waitress. A prebuilt `./result` is ignored when any source file is newer,
so a stale Nix build cannot hide the latest workstation UI; use `--rebuild` to
refresh it. The default bind address is `127.0.0.1:8080`; `--host`, `--port`,
and `--threads` override it. Pass `--no-install` to prevent it from creating
`.venv` automatically.

### Python virtualenv

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirement.txt

export FLASK_SECRET_KEY=dev-only
export FLAG_SECRET=dev-only-flag-secret
export CLERK_ISSUER=https://YOUR_INSTANCE.clerk.accounts.dev
export CLERK_CLIENT_ID=...
export CLERK_PUBLISHABLE_KEY=pk_...
export CLERK_SECRET_KEY=sk_...
export APP_ORIGIN=http://localhost:8080
export STUDENT_DIR="$PWD/student"
export VERIFIER_SUFFIX=.py
export DATABASE_PATH="$PWD/data/progress.db"

python site/app.py
```

Then open <http://localhost:8080>. `HOST`/`PORT` can override the bind address.

### Docker Compose

```bash
cp .env.example .env
$EDITOR .env          # fill in Clerk and secrets
docker compose up --build
```

Open <http://localhost:8080> and add that origin to Clerk's allowed origins.
The compose file stores SQLite data in the `progress_data` volume.

## NixOS deployment (HTTPS with Caddy)

The flake exposes `packages.default`, `nixosModules.default`, and a dev shell.

### 1. Add the flake input

In the NixOS configuration flake:

```nix
{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    meridian.url = "github:tinacheng2/private_ece_576_group_project";
  };

  outputs = { self, nixpkgs, meridian, ... }: {
    nixosConfigurations.lab = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        meridian.nixosModules.default
        {
          services.meridian = {
            enable = true;
            domain = "lab.example.com";
            environmentFile = "/var/lib/meridian.env";
            acmeEmail = "you@example.com";
          };
        }
      ];
    };
  };
}
```

### 2. Create the secrets file

The service reads the Clerk/Flask/flag secrets from `environmentFile`. The file
is read by systemd as root, so it can be root-owned `0600`:

```bash
sudo install -m 0600 /dev/null /var/lib/meridian.env
sudo tee /var/lib/meridian.env >/dev/null <<'EOF'
FLASK_SECRET_KEY=...
FLAG_SECRET=...
CLERK_ISSUER=https://YOUR_INSTANCE.clerk.accounts.dev
CLERK_CLIENT_ID=...
CLERK_PUBLISHABLE_KEY=pk_...
CLERK_SECRET_KEY=sk_...
EOF
```

For a production host, manage this file with sops-nix, agenix, or another
secret manager instead of a plain file.

The module computes and overrides `APP_ORIGIN`, `SESSION_COOKIE_SECURE`,
`DATABASE_PATH`, `HOST`, `PORT`, and `THREADS`, so those values always match the
deployment. Do not try to set them in the secrets file.

### 3. DNS, firewall, deploy

- Point the domain's A/AAAA record at the machine.
- Make ports 80 and 443 reachable (Caddy needs them for ACME).
- Add `https://<domain>` to the Clerk allowed origins.
- Build and switch:

```bash
sudo nixos-rebuild switch --flake .#lab
```

The service runs as the `meridian` system user, stores its database in
`/var/lib/meridian/progress.db`, and restarts on failure. Caddy is configured as
a reverse proxy to `127.0.0.1:8080`.

Useful checks:

```bash
systemctl status meridian
journalctl -u meridian -f
systemctl status caddy
```

To use an external TLS terminator instead of Caddy, set
`services.meridian.enableCaddy = false`, `services.meridian.bindAddress =
"0.0.0.0"`, and set `publicOrigin`/firewall rules appropriately.

### Run the package without NixOS

```bash
nix build
FLASK_SECRET_KEY=... FLAG_SECRET=... CLERK_ISSUER=... CLERK_CLIENT_ID=... \
CLERK_PUBLISHABLE_KEY=... CLERK_SECRET_KEY=... \
APP_ORIGIN=http://localhost:8080 \
DATABASE_PATH="$PWD/data/progress.db" \
./result/bin/meridian
```

The runner defaults to `127.0.0.1:8080` and points `STUDENT_DIR` at the packaged
verifier scripts.

## Tests

The test suite uses the standard library `unittest` and a temporary SQLite
database. It contains 18 tests and covers portal access, flag/user binding,
stage gating, financial data, prescription writes and escaping, sticky-note
delivery, unknown-stage handling, the complete four-stage attestation flow, the
Stage 3 birthday search (including rejection of the actual approved build), and
the completion-gated `/demo.mp4` endpoint.

```bash
nix develop --command python -m unittest discover -s tests -v
```

or, with a virtualenv:

```bash
python -m unittest discover -s tests -v
```

Validate the flake and package:

```bash
nix flake check
nix build
```

If this machine cannot write `/nix/var/nix/builds`, point Nix at a writable
build directory:

```bash
mkdir -p /tmp/nix-builds
nix --extra-experimental-features 'nix-command flakes' \
  --option build-dir /tmp/nix-builds \
  develop --command python -m unittest discover -s tests -v
```

## Security notes and limitations

- This is a classroom exercise, not a real clinical system. All data is
  synthetic.
- Clerk is the only identity provider; there is no local password database.
- Portal unlocks are stored in the signed Flask session, not in the database.
  Logging out clears them.
- CSRF tokens protect portal login, lock, and prescription forms.
- `SESSION_COOKIE_SECURE=1` and HTTPS are required in the NixOS deployment.
- Flags are user-bound and compared in constant time.
- There is no per-IP rate limiting. Add a reverse-proxy limit if the host is
  exposed to the open internet.
- The simulated firmware/TCB state is in memory and is intentionally reset on
  restart.
