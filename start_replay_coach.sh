#!/usr/bin/env bash
# ============================================================================
# Coach Porygon VGC v0.8.0 — Isolated .venv Linux/macOS/WSL2 Studio Launcher
# Plain-text, human-auditable. Never touches system-wide Python packages.
# If the executable bit was lost (zip extraction): bash start_replay_coach.sh
# ============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export PIP_DISABLE_PIP_VERSION_CHECK=1
PIP_OPTS=(--disable-pip-version-check --retries 5 --timeout 60)
STUDIO_VERSION="0.8.0"

die() {
    echo "[ERROR] $*" >&2
    exit 1
}

show_help() {
    cat <<'EOF'
Coach Porygon VGC v0.8.0 — Replay Coach Studio Launcher (Linux / macOS / WSL2)

Usage:
  ./start_replay_coach.sh [OPTIONS]

Options:
  --host <addr>       Bind address (default: 127.0.0.1)
  --port <1-65535>    Bind port (default: 8765; auto-hops 8766..8775 if busy)
  --device <mode>     Compute backend: auto | cuda | cpu | mps (default: auto)
  --model <name>      Preferred local Ollama model (default: qwen2.5:3b-instruct)
  --no-llm            Skip Ollama startup/probe and use deterministic Witness engine
  --no-browser        Do not open a browser window automatically
  --check             Run Python/CUDA/DuckDB/MiniRacer/Ollama preflight diagnostics and exit
  -h, --help          Show this help message and exit

Environment Variables:
  COACH_PORYGON_LLM_URL         Ollama / OpenAI-compatible endpoint (default: http://127.0.0.1:11434)
  COACH_PORYGON_LLM_MODEL       Default local LLM model name
  COACH_PORYGON_DATABASE_PATH   Override persistent DuckDB path (default: data/replay_coach_ots.duckdb)
  COACH_NO_LLM=1                Same as --no-llm
  COACH_NO_BROWSER=1            Same as --no-browser
EOF
}

# Fast-path --help before touching .venv
for arg in "$@"; do
    case "$arg" in
        -h|--help)
            show_help
            exit 0
            ;;
    esac
done

echo ""
echo "============================================================================"
echo "  Coach Porygon VGC v${STUDIO_VERSION} - Replay Coach Studio (Linux / macOS)"
echo "============================================================================"
echo ""

case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
        die "Git-Bash / MSYS detected. On Windows run start_replay_coach.bat instead."
        ;;
esac

# 0. Sanity: must run from the extracted project folder
if [ ! -f "requirements.txt" ] || [ ! -f "apps/replay_coach/server.py" ] || [ ! -f "apps/replay_coach/launcher_cli.py" ]; then
    die "requirements.txt / apps/replay_coach not found next to this script. Extract the FULL release archive first."
fi

# 1. Parse CLI arguments cleanly (strict missing-value & leading-dash guards)
STUDIO_HOST="127.0.0.1"
STUDIO_PORT="8765"
STUDIO_DEVICE="auto"
PORT_EXPLICIT=0
CHECK_ONLY=0
NO_BROWSER="0"
NO_LLM="0"
[ "${COACH_NO_BROWSER:-0}" = "1" ] && NO_BROWSER="1"
[ "${COACH_NO_LLM:-0}" = "1" ] && NO_LLM="1"
CLI_MODEL=""
SERVER_ARGS=()

while [ $# -gt 0 ]; do
    case "$1" in
        --host)
            [ $# -ge 2 ] || die "Invalid --host (missing value)."
            STUDIO_HOST="$2"
            shift 2
            ;;
        --host=*)
            STUDIO_HOST="${1#--host=}"
            shift
            ;;
        --port)
            [ $# -ge 2 ] || die "Invalid --port (missing value)."
            STUDIO_PORT="$2"
            PORT_EXPLICIT=1
            shift 2
            ;;
        --port=*)
            STUDIO_PORT="${1#--port=}"
            PORT_EXPLICIT=1
            shift
            ;;
        --device)
            [ $# -ge 2 ] || die "Invalid --device (missing value)."
            STUDIO_DEVICE="$2"
            SERVER_ARGS+=("--device" "$2")
            shift 2
            ;;
        --device=*)
            STUDIO_DEVICE="${1#--device=}"
            SERVER_ARGS+=("--device" "${STUDIO_DEVICE}")
            shift
            ;;
        --model)
            [ $# -ge 2 ] || die "Invalid --model (missing value)."
            CLI_MODEL="$2"
            shift 2
            ;;
        --model=*)
            CLI_MODEL="${1#--model=}"
            shift
            ;;
        --no-browser)
            NO_BROWSER="1"
            shift
            ;;
        --no-llm)
            NO_LLM="1"
            shift
            ;;
        --check)
            CHECK_ONLY=1
            shift
            ;;
        *)
            SERVER_ARGS+=("$1")
            shift
            ;;
    esac
done

if [ -n "$CLI_MODEL" ]; then
    export COACH_PORYGON_LLM_MODEL="$CLI_MODEL"
fi

if ! [[ "$STUDIO_PORT" =~ ^[0-9]+$ ]] || [ "$STUDIO_PORT" -lt 1 ] || [ "$STUDIO_PORT" -gt 65535 ]; then
    die "Invalid --port '${STUDIO_PORT}' (expected 1-65535)."
fi
if [ -z "$STUDIO_HOST" ] || [[ "$STUDIO_HOST" == -* ]] || ! [[ "$STUDIO_HOST" =~ ^[][A-Za-z0-9._:-]+$ ]]; then
    die "Invalid --host '${STUDIO_HOST}'."
fi
case "$STUDIO_DEVICE" in
    auto|cuda|cpu|mps) ;;
    *) die "Invalid --device '${STUDIO_DEVICE}' (expected auto | cuda | cpu | mps)." ;;
esac

# 2. Locate a 64-bit Python 3.10+ (prefers 3.12 / 3.11 which have the widest PyTorch wheel support)
PY_CMD=""
for cand in python3.12 python3.11 python3.13 python3.10 python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        if "$cand" -c "import sys; sys.exit(0 if (sys.version_info >= (3, 10) and sys.maxsize > 2**32) else 1)" >/dev/null 2>&1; then
            PY_CMD="$cand"
            break
        fi
    fi
done

if [ -z "$PY_CMD" ]; then
    echo "[ERROR] A 64-bit Python 3.10 or higher was not found on your PATH." >&2
    echo "" >&2
    echo "Please install Python 3.10+ (e.g. 'sudo apt install python3 python3-venv' on Ubuntu/Debian" >&2
    echo "or 'brew install python@3.12' on macOS), then re-run ./start_replay_coach.sh." >&2
    exit 1
fi

# 3. Create the virtual environment if missing, or recreate it if broken / 32-bit / outdated
if [ -e ".venv" ]; then
    if [ ! -x ".venv/bin/python" ] || ! .venv/bin/python -c "import sys; sys.exit(0 if (sys.version_info >= (3, 10) and sys.maxsize > 2**32) else 1)" >/dev/null 2>&1; then
        echo "[WARN] The existing .venv is broken or incompatible - recreating it..."
        rm -rf .venv
    fi
fi

if [ ! -x ".venv/bin/python" ]; then
    echo "[1/4] Creating isolated Python virtual environment (.venv) via ${PY_CMD}..."
    if ! "$PY_CMD" -m venv .venv || [ ! -x ".venv/bin/python" ]; then
        rm -rf .venv
        die "Failed to create .venv. On Debian/Ubuntu install venv support: sudo apt install python3-venv"
    fi
else
    echo "[1/4] Isolated virtual environment (.venv) found."
fi

# 4. Explicitly activate the isolated virtual environment
set +u
if [ -f ".venv/bin/activate" ]; then
    # shellcheck disable=SC1091
    source ".venv/bin/activate"
fi
set -u
VENV_PY=".venv/bin/python"
export PIP_REQUIRE_VIRTUALENV=1
echo "[2/4] Activated virtual environment: ${SCRIPT_DIR}/.venv"

# Helper invocation wrapper (stdlib-only, zero shell quoting fragility)
launcher_cli() {
    "$VENV_PY" -m apps.replay_coach.launcher_cli "$@"
}

# 5. Verify requirements.txt SHA-256 stamp (.venv/.requirements.sha256) + core imports (torch, duckdb, py_mini_racer)
NEED_INSTALL=0
if ! launcher_cli req-hash --req requirements.txt --stamp .venv/.requirements.sha256 >/dev/null 2>&1; then
    NEED_INSTALL=1
fi
if [ "$NEED_INSTALL" -eq 0 ]; then
    if ! launcher_cli verify-imports >/dev/null 2>&1; then
        # Core verification includes torch, numpy, scipy, duckdb, py_mini_racer
        NEED_INSTALL=1
    fi
fi

# Detect a WORKING NVIDIA driver on Linux (native or WSL2); macOS and --device cpu skip CUDA.
NVSMI=""
DRIVER_VER="unknown"
if [ "$(uname -s)" = "Linux" ] && [ "$STUDIO_DEVICE" != "cpu" ]; then
    for cand in "$(command -v nvidia-smi 2>/dev/null || true)" /usr/lib/wsl/lib/nvidia-smi; do
        if [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -L >/dev/null 2>&1; then
            NVSMI="$cand"
            DRIVER_VER="$("$cand" --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -n 1 | tr -d '\r' || true)"
            DRIVER_VER="${DRIVER_VER:-unknown}"
            break
        fi
    done
fi

torch_cuda_ok() {
    launcher_cli torch-cuda-ok >/dev/null 2>&1
}

TRIED_CUDA=0
install_cuda_torch() {
    TRIED_CUDA=1
    local cu_tags_str
    cu_tags_str="$(launcher_cli pick-cuda-tags --driver "$DRIVER_VER" 2>/dev/null || echo "cu128 cu126 cu124 cu121")"
    # Default fallback order: cu128 cu126 cu124 cu121
    for cu_tag in $cu_tags_str; do
        if ! torch_cuda_ok; then
            echo "      Trying official PyTorch CUDA wheel index (${cu_tag})..."
            "$VENV_PY" -m pip install "${PIP_OPTS[@]}" --upgrade --force-reinstall --no-cache-dir torch --index-url "https://download.pytorch.org/whl/${cu_tag}" || true
        fi
    done
    if ! torch_cuda_ok; then
        echo "[WARN] No compatible CUDA PyTorch wheel could be installed - keeping the CPU PyTorch build."
        if ! "$VENV_PY" -c "import torch" >/dev/null 2>&1; then
            "$VENV_PY" -m pip install "${PIP_OPTS[@]}" torch || true
        fi
    fi
    printf '%s\n' "$DRIVER_VER" > .venv/.cuda_attempt
}

if [ "$NEED_INSTALL" -eq 0 ] && [ -n "$NVSMI" ] && ! torch_cuda_ok; then
    PREV_MARK=""
    [ -f .venv/.cuda_attempt ] && PREV_MARK="$(head -n 1 .venv/.cuda_attempt | tr -d '\r' || true)"
    if [ "$PREV_MARK" != "$DRIVER_VER" ]; then
        echo "[3/4] NVIDIA GPU driver ${DRIVER_VER} detected, replacing CPU-only PyTorch in .venv with CUDA PyTorch..."
        install_cuda_torch
    else
        echo "[WARN] NVIDIA GPU found but no compatible CUDA PyTorch wheel for driver ${DRIVER_VER} - running on CPU."
    fi
fi

if [ "$NEED_INSTALL" -eq 1 ]; then
    echo "[3/4] Syncing runtime dependencies into .venv (first-time setup may take a few minutes)..."
    "$VENV_PY" -m pip install "${PIP_OPTS[@]}" --upgrade pip || echo "[WARN] pip self-upgrade failed; continuing."

    if [ -n "$NVSMI" ]; then
        echo "      NVIDIA GPU detected on Linux (driver ${DRIVER_VER}) - installing CUDA PyTorch wheel..."
        install_cuda_torch
    else
        echo "      Installing standard PyTorch wheel for $(uname -s) (CPU / Apple Silicon)..."
    fi

    "$VENV_PY" -m pip install "${PIP_OPTS[@]}" -r requirements.txt \
        || die "Dependency installation failed. Check your internet connection and retry (delete .venv if it persists)."

    if [ -n "$NVSMI" ] && [ "$TRIED_CUDA" -eq 0 ] && ! torch_cuda_ok; then
        install_cuda_torch
    fi

    launcher_cli verify-imports >/dev/null 2>&1 \
        || die "Dependencies installed but imports still fail. Delete .venv and run this script again."
    launcher_cli req-hash --req requirements.txt --stamp .venv/.requirements.sha256 --write
    echo "      Dependencies synced and verified inside .venv."
else
    echo "[3/4] All .venv dependencies verified (PyTorch, DuckDB, SciPy, NumPy, MiniRacer)."
fi

# 6. Auto-ensure Local LLM (Ollama + default model) without blocking launch or spawning on --check / remote URL
LLM_URL="${COACH_PORYGON_LLM_URL:-http://127.0.0.1:11434}"
LLM_EXPLICIT_MODEL="${COACH_PORYGON_LLM_MODEL:-}"
LLM_MODEL="${COACH_PORYGON_LLM_MODEL:-qwen2.5:3b-instruct}"
LLM_STATUS_SUMMARY="Disabled (--no-llm) -> Witness Engine"
if [ "$NO_LLM" != "1" ]; then
    LLM_UP=0
    if launcher_cli llm-probe --url "$LLM_URL" --action ping >/dev/null 2>&1; then
        LLM_UP=1
    elif [ "$CHECK_ONLY" -eq 0 ] && launcher_cli llm-probe --url "$LLM_URL" --action is-loopback >/dev/null 2>&1 && command -v ollama >/dev/null 2>&1; then
        echo "[LLM] Starting local Ollama daemon..."
        nohup ollama serve </dev/null >/dev/null 2>&1 &
        if launcher_cli llm-probe --url "$LLM_URL" --action ping --wait-seconds 8 >/dev/null 2>&1; then
            LLM_UP=1
        fi
    elif ! command -v ollama >/dev/null 2>&1 && launcher_cli llm-probe --url "$LLM_URL" --action is-loopback >/dev/null 2>&1; then
        echo "[LLM] Ollama not found (optional). Install: curl -fsSL https://ollama.com/install.sh | sh"
    fi

    if [ "$LLM_UP" = "1" ]; then
        if ! launcher_cli llm-probe --url "$LLM_URL" --model "$LLM_MODEL" --explicit-model "$LLM_EXPLICIT_MODEL" --action has-model >/dev/null 2>&1; then
            if [ "$CHECK_ONLY" -eq 0 ] && launcher_cli llm-probe --url "$LLM_URL" --action is-loopback >/dev/null 2>&1 && command -v ollama >/dev/null 2>&1; then
                echo "[LLM] Pulling ${LLM_MODEL} once for local VGC commentary..."
                ollama pull "$LLM_MODEL" || echo "[WARN] Could not pull ${LLM_MODEL}; Studio will use deterministic witness fallback."
            fi
        fi
        LLM_STATUS_SUMMARY="$(launcher_cli llm-probe --url "$LLM_URL" --model "$LLM_MODEL" --explicit-model "$LLM_EXPLICIT_MODEL" --action summary)"
    else
        LLM_STATUS_SUMMARY="Offline -> Deterministic Witness Fallback"
    fi
fi

# 7. Smart port probe (re-attaches to running Studio even on a hopped port to prevent DuckDB lock collisions)
PORT_PROBE="$(launcher_cli probe-port --host "$STUDIO_HOST" --port "$STUDIO_PORT" --explicit "$PORT_EXPLICIT")"
PROBE_KIND="${PORT_PROBE%%:*}"
PROBE_PORT="${PORT_PROBE##*:}"

if [ "$PROBE_KIND" = "ALREADY_RUNNING" ]; then
    STUDIO_PORT="$PROBE_PORT"
elif [ "$PROBE_KIND" = "HOP" ] && [ "$CHECK_ONLY" -eq 0 ]; then
    echo "[INFO] Port ${STUDIO_PORT} is occupied by another application; switching to free port ${PROBE_PORT}."
    STUDIO_PORT="$PROBE_PORT"
fi

STUDIO_URL="$(launcher_cli format-url --host "$STUDIO_HOST" --port "$STUDIO_PORT")"
HW_SUMMARY="$(launcher_cli hw-summary --device "$STUDIO_DEVICE")"

echo ""
echo "----------------------------------------------------------------------------"
echo "  Studio Version : v${STUDIO_VERSION} (Reg M-D / Reg M-C)"
echo "  Compute Engine : ${HW_SUMMARY}"
echo "  Coach LLM      : ${LLM_STATUS_SUMMARY}"
echo "  Studio URL     : ${STUDIO_URL}"
echo "----------------------------------------------------------------------------"
echo ""

if [ "$CHECK_ONLY" -eq 1 ]; then
    echo "[CHECK] Preflight diagnostics passed cleanly."
    exit 0
fi

if [ "$PROBE_KIND" = "ALREADY_RUNNING" ]; then
    echo "[INFO] Coach Porygon VGC Studio is already running at ${STUDIO_URL}"
    if [ "$NO_BROWSER" != "1" ]; then
        launcher_cli open-browser --url "$STUDIO_URL" >/dev/null 2>&1 || true
    fi
    exit 0
fi

if [ "$PROBE_KIND" = "BUSY" ]; then
    die "Port ${STUDIO_PORT} is already in use. Re-run with --port 9000 or stop the conflicting process."
fi

# 8. Schedule non-blocking browser open once server responds (parent-PID guarded, WSL2/macOS/Linux aware)
if [ "$NO_BROWSER" != "1" ]; then
    "$VENV_PY" -m apps.replay_coach.launcher_cli open-browser --url "$STUDIO_URL" --wait-seconds 30 --parent-pid "$$" </dev/null >/dev/null 2>&1 &
fi

# 9. Boot Replay Coach Studio inside the activated .venv (Bash 3.2 set -u safe empty-array expansion)
export PYTHONPATH="src:."
echo "[4/4] Starting Replay Coach Studio at ${STUDIO_URL}"
echo "      Press Ctrl+C to stop the server."
echo ""

exec "$VENV_PY" -m apps.replay_coach.server --host "$STUDIO_HOST" --port "$STUDIO_PORT" ${SERVER_ARGS[@]+"${SERVER_ARGS[@]}"}
