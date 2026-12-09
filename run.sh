#!/usr/bin/env bash
#
# Run the private Meridian classroom server locally.
#
#   ./run.sh                  # use a fresh ./result, an existing venv, or bootstrap .venv
#   ./run.sh --nix            # nix run .#
#   ./run.sh --rebuild        # nix build into ./result, then run it
#   ./run.sh --docker         # docker compose up --build
#   ./run.sh --python         # force the local Python/Waitress path
#   ./run.sh --port 9000      # override the listen port
#
# The server always reads secrets from .env (or the current environment).
# For the NixOS deployment use the systemd service instead of this script.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

# ---------------------------------------------------------------------------
# Load .env without executing it as shell code.
# ---------------------------------------------------------------------------
load_env() {
    local file="$1" line key value
    while IFS= read -r line || [[ -n "$line" ]]; do
        line="${line%$'\r'}"
        [[ -z "$line" || "$line" == \#* ]] && continue
        [[ "$line" != *=* ]] && continue

        key="${line%%=*}"
        value="${line#*=}"
        key="${key//[[:space:]]/}"

        # Only accept normal environment variable names.
        [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue

        # Strip one pair of matching surrounding quotes, if present.
        if [[ "$value" == \"*\" && "$value" == *\" ]]; then
            value="${value:1:${#value}-2}"
        elif [[ "$value" == \'*\' && "$value" == *\' ]]; then
            value="${value:1:${#value}-2}"
        fi

        export "$key=$value"
    done < "$file"
}

if [[ -f "$ROOT/.env" ]]; then
    load_env "$ROOT/.env"
fi

# Defaults. Values from .env win unless explicitly overridden below.
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8080}"
THREADS="${THREADS:-4}"
MODE="auto"
NO_INSTALL=0
REBUILD=0

usage() {
    cat <<'EOF'
Usage: ./run.sh [MODE] [options]

Modes:
  (default)      Use a fresh ./result/bin/meridian, then a usable Python, else .venv
  --nix          Run through `nix run .#` (builds if needed)
  --rebuild      `nix build` into ./result, then run the fresh binary
  --docker       Run `docker compose up --build`
  --python       Force the local Python/Waitress path

Options:
  --host ADDR    Listen address (default 127.0.0.1)
  --port PORT    Listen port (default 8080)
  --threads N    Waitress worker threads (default 4)
  --no-install   Do not create/install .venv automatically
  -h, --help     Show this help text
EOF
}

while (($#)); do
    case "$1" in
        --nix)         MODE="nix"; shift ;;
        --rebuild)     MODE="nix"; REBUILD=1; shift ;;
        --docker)      MODE="docker"; shift ;;
        --python)      MODE="python"; shift ;;
        --host)        HOST="${2:?--host needs a value}"; shift 2 ;;
        --port)        PORT="${2:?--port needs a value}"; shift 2 ;;
        --threads)     THREADS="${2:?--threads needs a value}"; shift 2 ;;
        --no-install)  NO_INSTALL=1; shift ;;
        -h|--help)     usage; exit 0 ;;
        *)             echo "run.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

# ---------------------------------------------------------------------------
# Local-development defaults for the values that only Docker/compose used to set.
# ---------------------------------------------------------------------------
if [[ -z "${STUDENT_DIR:-}" || ! -d "${STUDENT_DIR:-}" ]]; then
    STUDENT_DIR="$ROOT/student"
fi
if [[ "$STUDENT_DIR" == "$ROOT/student" && -z "${VERIFIER_SUFFIX:-}" ]]; then
    VERIFIER_SUFFIX=".py"
    if [[ -f "$STUDENT_DIR/verify_stage1.pyc" ]]; then
        VERIFIER_SUFFIX=".pyc"
    fi
fi
VERIFIER_SUFFIX="${VERIFIER_SUFFIX:-.py}"

if [[ -z "${DATABASE_PATH:-}" ]]; then
    DATABASE_PATH="$ROOT/data/progress.db"
elif [[ "$DATABASE_PATH" != /* ]]; then
    DATABASE_PATH="$ROOT/$DATABASE_PATH"
fi
mkdir -p "$(dirname -- "$DATABASE_PATH")"

APP_ORIGIN="${APP_ORIGIN:-http://localhost:$PORT}"
SESSION_COOKIE_SECURE="${SESSION_COOKIE_SECURE:-0}"

export HOST PORT THREADS STUDENT_DIR VERIFIER_SUFFIX DATABASE_PATH
export APP_ORIGIN SESSION_COOKIE_SECURE

# The workstation UI is served from site/static and the stage code from
# stage_material.py. Fail early with a useful message if a checkout is partial.
for asset in site/app.py site/stage_material.py site/static/workstation.js \
             site/static/workstation.css site/static/three.module.js \
             site/static/demo.mp4; do
    if [[ ! -f "$ROOT/$asset" ]]; then
        echo "run.sh: missing required file: $asset" >&2
        exit 1
    fi
done

required=(FLASK_SECRET_KEY CLERK_ISSUER CLERK_CLIENT_ID CLERK_PUBLISHABLE_KEY CLERK_SECRET_KEY FLAG_SECRET)
missing=()
for name in "${required[@]}"; do
    [[ -n "${!name:-}" ]] || missing+=("$name")
done

if ((${#missing[@]})); then
    echo "run.sh: missing required environment variables: ${missing[*]}" >&2
    echo "Copy .env.example to .env and fill in the Clerk / secret values." >&2
    exit 1
fi

if [[ "${FLASK_SECRET_KEY}" == *HERE* || "${CLERK_CLIENT_ID}" == *HERE* || "${CLERK_SECRET_KEY}" == *HERE* ]]; then
    echo "run.sh: warning: .env still contains placeholder values; Clerk login will not work." >&2
fi

if [[ "$APP_ORIGIN" == "http://localhost:"* || "$APP_ORIGIN" == "http://127.0.0.1:"* ]]; then
    if [[ "$APP_ORIGIN" != "http://localhost:$PORT" && "$APP_ORIGIN" != "http://127.0.0.1:$PORT" ]]; then
        echo "run.sh: warning: APP_ORIGIN=$APP_ORIGIN does not match port $PORT; update .env if Clerk login fails." >&2
    fi
fi

if [[ "$MODE" == "docker" ]]; then
    exec docker compose up --build
fi

NIX=(nix --extra-experimental-features 'nix-command flakes')

if [[ "$MODE" == "nix" ]]; then
    if ((REBUILD)); then
        echo "run.sh: building ./result with Nix..."
        "${NIX[@]}" build ".#default" --out-link "$ROOT/result"
        exec "$ROOT/result/bin/meridian"
    fi
    exec "${NIX[@]}" run ".#"
fi

# A pre-built Nix result is the least-surprising default, but only when it is
# newer than the source. Otherwise a stale result would hide the latest UI.
result_is_fresh() {
    local bin="$ROOT/result/bin/meridian" newer
    [[ -x "$bin" ]] || return 1
    newer="$(find "$ROOT/site" "$ROOT/student" "$ROOT/nix" \
                  "$ROOT/flake.nix" "$ROOT/flake.lock" \
                  -type f -newer "$bin" -print -quit 2>/dev/null || true)"
    [[ -z "$newer" ]]
}

if [[ "$MODE" == "auto" && -x "$ROOT/result/bin/meridian" ]]; then
    if result_is_fresh; then
        exec "$ROOT/result/bin/meridian"
    fi
    echo "run.sh: ignoring stale ./result (source is newer); use --rebuild to refresh it." >&2
fi

python_has_app() {
    "$1" - >/dev/null 2>&1 <<'PY'
import flask, jwt, requests, cryptography, waitress
PY
}

run_with_python() {
    local py="$1"
    echo "Serving on http://$HOST:$PORT (threads=$THREADS, python=$py)"
    PYTHONPATH="$ROOT/site${PYTHONPATH:+:$PYTHONPATH}" \
        exec "$py" -m waitress \
            --host="$HOST" \
            --port="$PORT" \
            --threads="$THREADS" \
            app:app
}

# Explicit PYTHON wins; otherwise prefer an existing .venv, then system python.
PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
    if [[ -x "$ROOT/.venv/bin/python" ]]; then
        PY="$ROOT/.venv/bin/python"
    else
        PY="$(command -v python3 || true)"
    fi
fi

if [[ -n "$PY" ]] && python_has_app "$PY"; then
    run_with_python "$PY"
fi

# If PYTHON was explicitly provided, do not silently install into it.
if [[ -n "${PYTHON:-}" ]]; then
    echo "run.sh: $PYTHON is missing Flask/JWT/requests/cryptography/waitress." >&2
    echo "Install the dependencies from requirement.txt or unset PYTHON." >&2
    exit 1
fi

if ((NO_INSTALL)); then
    echo "run.sh: no usable Python found and --no-install was given." >&2
    echo "Run 'nix build' and retry, or create .venv and install requirement.txt." >&2
    exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "run.sh: python3 not found. Build with Nix instead: ./run.sh --nix" >&2
    exit 1
fi

echo "run.sh: creating .venv and installing requirement.txt (one-time setup)..."
python3 -m venv "$ROOT/.venv"
"$ROOT/.venv/bin/python" -m pip install --quiet --upgrade pip
"$ROOT/.venv/bin/python" -m pip install --quiet -r "$ROOT/requirement.txt"
run_with_python "$ROOT/.venv/bin/python"
