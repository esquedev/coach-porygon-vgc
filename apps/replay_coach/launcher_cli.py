# -*- coding: utf-8 -*-
"""Cross-platform stdlib CLI helper shared by `start_replay_coach.sh` and `start_replay_coach.bat`.

Eliminates fragile inline shell/cmd `python -c "exec(...)"` quoting bugs across
Linux, macOS, WSL2, and Windows (`cmd.exe`) while preserving zero external
dependencies at module import time (works even on bare system Python before
`.venv` dependencies are installed).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
from typing import List, Optional, Sequence, Tuple
import urllib.parse
import urllib.request
import webbrowser


_VALID_HOST_RE = re.compile(r"^[A-Za-z0-9._:\[\]-]+$")
_VALID_DEVICES = frozenset({"auto", "cuda", "cpu", "mps"})
_EMBEDDING_MODEL_HINTS = (
    "embed",
    "bge-",
    "bge:",
    "e5-",
    "minilm",
    "rerank",
)
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_DEFAULT_CUDA_TAGS = ("cu128", "cu126", "cu124", "cu121")


def validate_host(host: str) -> Tuple[bool, str]:
    """Validate `--host` to prevent option injection and malformed addresses."""
    clean = str(host or "").strip()
    if not clean or clean.startswith("-") or not _VALID_HOST_RE.match(clean):
        return False, f"Invalid --host '{host}'."
    return True, clean


def validate_port(port_raw: str) -> Tuple[bool, str]:
    """Validate `--port` as an integer within TCP range `1..65535`."""
    clean = str(port_raw or "").strip()
    if not clean.isdigit():
        return False, f"Invalid --port '{port_raw}' (expected 1-65535)."
    p = int(clean)
    if p < 1 or p > 65535:
        return False, f"Invalid --port '{port_raw}' (expected 1-65535)."
    return True, str(p)


def validate_device(device: str) -> Tuple[bool, str]:
    """Validate `--device` mode (`auto`, `cuda`, `cpu`, `mps`)."""
    clean = str(device or "").strip().lower()
    if clean not in _VALID_DEVICES:
        return False, f"Invalid --device '{device}' (expected auto | cuda | cpu | mps)."
    return True, clean


def format_studio_url(host: str, port: int) -> str:
    """Format a browser-safe HTTP URL for IPv4, IPv6, or wildcard bind hosts."""
    h = str(host or "127.0.0.1").strip()
    if h in ("0.0.0.0", ""):
        url_host = "127.0.0.1"
    elif h in ("::", "[::]"):
        url_host = "[::1]"
    elif ":" in h and not h.startswith("["):
        url_host = f"[{h}]"
    else:
        url_host = h
    return f"http://{url_host}:{int(port)}/"


def _probe_url_host(host: str) -> str:
    h = str(host or "127.0.0.1").strip()
    if h in ("0.0.0.0", ""):
        return "127.0.0.1"
    if h in ("::", "[::]"):
        return "[::1]"
    if ":" in h and not h.startswith("["):
        return f"[{h}]"
    return h


def is_studio_running(host: str, port: int, timeout: float = 0.6) -> bool:
    """Return True if a live Coach Porygon VGC Studio responds on `host:port`."""
    url_host = _probe_url_host(host)
    url = f"http://{url_host}:{int(port)}/api/state"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
        data = json.loads(raw)
        return isinstance(data, dict) and (
            "rosters" in data or "available_regulations" in data
        )
    except Exception:
        return False


def can_bind_port(host: str, port: int) -> bool:
    """Return True if `host:port` is currently free and bindable."""
    bind_host = str(host or "127.0.0.1").strip().strip("[]")
    is_v6 = ":" in bind_host
    fam = socket.AF_INET6 if is_v6 else socket.AF_INET

    # On POSIX, first test if anything is actively listening on the target port
    probe_host = "127.0.0.1" if bind_host in ("0.0.0.0", "") else ("::1" if bind_host == "::" else bind_host)
    try:
        with socket.socket(fam, socket.SOCK_STREAM) as cs:
            cs.settimeout(0.18)
            if cs.connect_ex((probe_host, int(port))) == 0:
                return False
    except OSError:
        pass

    with socket.socket(fam, socket.SOCK_STREAM) as s:
        if os.name == "nt":
            # Never set SO_REUSEADDR on Windows (allows stealing an already-bound port).
            excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if excl is not None:
                try:
                    s.setsockopt(socket.SOL_SOCKET, excl, 1)
                except OSError:
                    pass
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((bind_host, int(port)))
            return True
        except OSError:
            return False


def probe_port(
    host: str,
    port: int,
    explicit: bool = False,
    hop_span: int = 10,
) -> Tuple[str, int]:
    """Probe target port and hop window, preventing duplicate Studio DuckDB lock collisions.

    Checks for an already-running Studio on `port` AND (when `--port` was not
    explicitly overridden) across `port+1 .. min(65535, port+hop_span)` BEFORE
    allocating a new hop port so a second Studio never collides on DuckDB's
    single-writer file lock.
    """
    p = int(port)
    if is_studio_running(host, p):
        return "ALREADY_RUNNING", p

    hop_candidates = (
        list(range(max(1024, p + 1), min(65536, p + 1 + max(1, int(hop_span)))))
        if not explicit
        else []
    )
    for cand in hop_candidates:
        if is_studio_running(host, cand, timeout=0.35):
            return "ALREADY_RUNNING", cand

    if can_bind_port(host, p):
        return "FREE", p

    if not explicit:
        for cand in hop_candidates:
            if can_bind_port(host, cand):
                return "HOP", cand
    return "BUSY", p


def pick_cuda_tags(driver_version: str) -> List[str]:
    """Return driver-compatible PyTorch CUDA wheel tags ordered newest-first."""
    raw = str(driver_version or "").strip()
    m = re.search(r"(\d+)(?:\.(\d+))?", raw)
    if not m:
        return list(_DEFAULT_CUDA_TAGS)
    major = int(m.group(1))
    if major >= 570:
        return ["cu128", "cu126", "cu124", "cu121"]
    if major >= 560:
        return ["cu126", "cu124", "cu121"]
    if major >= 550:
        return ["cu124", "cu121"]
    if major >= 525:
        return ["cu121"]
    return []


def compute_requirements_sha256(req_path: Path) -> str:
    """Return hex SHA-256 of `requirements.txt`."""
    return hashlib.sha256(req_path.read_bytes()).hexdigest()


def is_loopback_url(url: str) -> bool:
    """Return True iff `url` targets a local loopback host."""
    try:
        parsed = urllib.parse.urlparse(str(url or "").strip())
        host = (parsed.hostname or "").strip().lower()
        return host in _LOOPBACK_HOSTS
    except Exception:
        return False


def _is_embedding_model(name: str) -> bool:
    low = str(name or "").strip().lower()
    return any(tok in low for tok in _EMBEDDING_MODEL_HINTS)


def _fetch_ollama_models(url: str, timeout: float = 1.2) -> Optional[List[str]]:
    endpoint = str(url or "http://127.0.0.1:11434").rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(endpoint, timeout=timeout) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8", "replace"))
        models_raw = payload.get("models") or []
        names: List[str] = []
        for item in models_raw:
            if isinstance(item, dict):
                nm = str(item.get("name") or item.get("model") or "").strip()
                if nm:
                    names.append(nm)
        return names
    except Exception:
        return None


def _match_model_name(want: str, installed: Sequence[str]) -> Optional[str]:
    w = str(want or "").strip()
    if not w:
        return None
    w_low = w.lower()
    base = w_low.split(":")[0]
    for nm in installed:
        if nm.lower() == w_low:
            return nm
    for nm in installed:
        n_low = nm.lower()
        if n_low.startswith(base + ":") and (":" not in w_low or w_low in n_low):
            return nm
    return None


def summarize_llm_status(
    url: str,
    model: str,
    explicit_model: str = "",
    timeout: float = 1.2,
) -> Tuple[bool, str]:
    """Return `(is_online, human_summary)` for the configured Ollama endpoint."""
    models = _fetch_ollama_models(url, timeout=timeout)
    if models is None:
        return False, "Offline -> Deterministic Witness Fallback"
    chat_models = [m for m in models if not _is_embedding_model(m)]
    if explicit_model:
        matched = _match_model_name(explicit_model, chat_models)
        if matched:
            return True, f"Ollama Online ({matched}) @ {url}"
        if chat_models:
            return True, f"Ollama Online ({chat_models[0]}; requested {explicit_model} missing) @ {url}"
        return True, f"Ollama Online (no chat model installed; requested {explicit_model}) @ {url}"
    matched_default = _match_model_name(model, chat_models)
    active = matched_default or (chat_models[0] if chat_models else "")
    if active:
        return True, f"Ollama Online ({active}) @ {url}"
    return True, f"Ollama Online (no chat model installed) @ {url}"


def _is_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True
    try:
        proc_ver = Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
        return "microsoft" in proc_ver
    except OSError:
        return False


def _is_headless_linux() -> bool:
    if platform.system() != "Linux" or _is_wsl():
        return False
    return not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return True
    if os.name == "nt":
        try:
            res = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            return str(pid) in (res.stdout or "")
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def open_url_in_browser(url: str) -> bool:
    """Open `url` cleanly on Windows, macOS, WSL2, or desktop Linux (no-op on headless SSH)."""
    if _is_headless_linux():
        return False
    sys_name = platform.system()
    try:
        if sys_name == "Windows":
            return bool(webbrowser.open(url))
        if sys_name == "Darwin":
            if shutil.which("open"):
                subprocess.Popen(
                    ["open", url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                )
                return True
            return bool(webbrowser.open(url))
        if _is_wsl():
            if shutil.which("wslview"):
                subprocess.Popen(
                    ["wslview", url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                )
                return True
            if shutil.which("cmd.exe"):
                subprocess.Popen(
                    ["cmd.exe", "/c", "start", "", url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                )
                return True
        if shutil.which("xdg-open"):
            subprocess.Popen(
                ["xdg-open", url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            return True
        return bool(webbrowser.open(url))
    except Exception:
        return False


def build_hw_summary(device_override: str = "auto") -> str:
    """Return a concise single-line compute backend + DuckDB summary."""
    dev = str(device_override or "auto").strip().lower()
    try:
        import duckdb
        import torch
    except Exception as exc:
        return f"Unavailable ({exc})"

    duck_ver = getattr(duckdb, "__version__", "?")
    torch_ver = getattr(torch, "__version__", "?")
    if dev == "cpu":
        return f"CPU Mode (forced --device cpu, PyTorch {torch_ver}) | DuckDB {duck_ver}"
    try:
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            vram = round(props.total_memory / (1024 ** 3), 1)
            return f"CUDA GPU: {props.name} ({vram} GB VRAM) | DuckDB {duck_ver}"
    except Exception:
        pass
    try:
        mps_mod = getattr(getattr(torch, "backends", None), "mps", None)
        if mps_mod is not None and mps_mod.is_available():
            return f"Apple MPS (PyTorch {torch_ver}) | DuckDB {duck_ver}"
    except Exception:
        pass
    return f"CPU Mode (PyTorch {torch_ver}) | DuckDB {duck_ver}"


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entry point for launcher helper subcommands."""
    parser = argparse.ArgumentParser(
        prog="apps.replay_coach.launcher_cli",
        description="Cross-platform stdlib helper for Coach Porygon VGC launchers.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate-args")
    p_val.add_argument("--host", default="127.0.0.1")
    p_val.add_argument("--port", default="8765")
    p_val.add_argument("--device", default="auto")

    p_req = sub.add_parser("req-hash")
    p_req.add_argument("--req", default="requirements.txt")
    p_req.add_argument("--stamp", default=".venv/.requirements.sha256")
    p_req.add_argument("--write", action="store_true")

    sub.add_parser("verify-imports")
    sub.add_parser("torch-cuda-ok")

    p_cu = sub.add_parser("pick-cuda-tags")
    p_cu.add_argument("--driver", default="unknown")

    p_probe = sub.add_parser("probe-port")
    p_probe.add_argument("--host", default="127.0.0.1")
    p_probe.add_argument("--port", type=int, default=8765)
    p_probe.add_argument("--explicit", type=int, default=0)

    p_url = sub.add_parser("format-url")
    p_url.add_argument("--host", default="127.0.0.1")
    p_url.add_argument("--port", type=int, default=8765)

    p_hw = sub.add_parser("hw-summary")
    p_hw.add_argument("--device", default="auto")

    p_llm = sub.add_parser("llm-probe")
    p_llm.add_argument("--url", default="http://127.0.0.1:11434")
    p_llm.add_argument("--model", default="qwen2.5:3b-instruct")
    p_llm.add_argument("--explicit-model", default="")
    p_llm.add_argument("--wait-seconds", type=float, default=0.0)
    p_llm.add_argument(
        "--action",
        choices=("is-loopback", "ping", "has-model", "summary"),
        required=True,
    )

    p_open = sub.add_parser("open-browser")
    p_open.add_argument("--url", required=True)
    p_open.add_argument("--wait-seconds", type=float, default=0.0)
    p_open.add_argument("--parent-pid", type=int, default=0)

    args = parser.parse_args(argv)

    if args.cmd == "validate-args":
        ok_p, msg_p = validate_port(args.port)
        if not ok_p:
            print(f"[ERROR] {msg_p}", file=sys.stderr)
            return 1
        ok_h, msg_h = validate_host(args.host)
        if not ok_h:
            print(f"[ERROR] {msg_h}", file=sys.stderr)
            return 1
        ok_d, msg_d = validate_device(args.device)
        if not ok_d:
            print(f"[ERROR] {msg_d}", file=sys.stderr)
            return 1
        return 0

    if args.cmd == "req-hash":
        req_file = Path(args.req)
        stamp_file = Path(args.stamp)
        if not req_file.is_file():
            return 1
        digest = compute_requirements_sha256(req_file)
        if args.write:
            stamp_file.parent.mkdir(parents=True, exist_ok=True)
            stamp_file.write_text(digest, encoding="utf-8")
            return 0
        if stamp_file.is_file() and stamp_file.read_text(encoding="utf-8").strip() == digest:
            return 0
        return 1

    if args.cmd == "verify-imports":
        try:
            for mod_name in ("duckdb", "numpy", "py_mini_racer", "scipy", "torch"):
                importlib.import_module(mod_name)
            return 0
        except Exception:
            return 1

    if args.cmd == "torch-cuda-ok":
        try:
            import torch
            return 0 if (getattr(torch.version, "cuda", None) and torch.cuda.is_available()) else 1
        except Exception:
            return 1

    if args.cmd == "pick-cuda-tags":
        tags = pick_cuda_tags(args.driver)
        print(" ".join(tags))
        return 0

    if args.cmd == "probe-port":
        kind, port_num = probe_port(args.host, args.port, explicit=bool(args.explicit))
        print(f"{kind}:{port_num}")
        return 0

    if args.cmd == "format-url":
        print(format_studio_url(args.host, args.port))
        return 0

    if args.cmd == "hw-summary":
        print(build_hw_summary(args.device))
        return 0

    if args.cmd == "llm-probe":
        if args.action == "is-loopback":
            return 0 if is_loopback_url(args.url) else 1
        if args.action == "ping":
            deadline = time.monotonic() + max(0.0, float(args.wait_seconds))
            while True:
                if _fetch_ollama_models(args.url, timeout=0.9) is not None:
                    return 0
                if time.monotonic() >= deadline:
                    return 1
                time.sleep(0.5)
        if args.action == "has-model":
            models = _fetch_ollama_models(args.url, timeout=1.5)
            if models is None:
                return 1
            chat_models = [m for m in models if not _is_embedding_model(m)]
            if args.explicit_model:
                return 0 if _match_model_name(args.explicit_model, chat_models) else 1
            return 0 if bool(chat_models) else 1
        if args.action == "summary":
            _, summary = summarize_llm_status(
                url=args.url,
                model=args.model,
                explicit_model=args.explicit_model,
            )
            print(summary)
            return 0

    if args.cmd == "open-browser":
        url = str(args.url).strip()
        if args.wait_seconds > 0:
            deadline = time.monotonic() + float(args.wait_seconds)
            state_url = url.rstrip("/") + "/api/state"
            while time.monotonic() < deadline:
                if args.parent_pid > 0 and not _pid_alive(args.parent_pid):
                    return 0
                try:
                    with urllib.request.urlopen(state_url, timeout=0.5) as resp:
                        if getattr(resp, "status", 200) == 200:
                            open_url_in_browser(url)
                            return 0
                except Exception:
                    pass
                time.sleep(0.4)
            return 0
        open_url_in_browser(url)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
