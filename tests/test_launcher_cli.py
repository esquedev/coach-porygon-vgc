# -*- coding: utf-8 -*-
"""Unit & structural parity tests for `apps/replay_coach/launcher_cli.py`, `start_replay_coach.sh`, and `start_replay_coach.bat`."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

from apps.replay_coach import launcher_cli

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_validate_args_host_port_device() -> None:
    """Host/port/device validators reject flag injection and out-of-range values."""
    assert launcher_cli.validate_host("127.0.0.1")[0] is True
    assert launcher_cli.validate_host("localhost")[0] is True
    assert launcher_cli.validate_host("::1")[0] is True
    assert launcher_cli.validate_host("--check")[0] is False
    assert launcher_cli.validate_host("127.0.0.1;rm -rf /")[0] is False
    assert launcher_cli.validate_host("")[0] is False

    assert launcher_cli.validate_port("8765")[0] is True
    assert launcher_cli.validate_port("65535")[0] is True
    assert launcher_cli.validate_port("0")[0] is False
    assert launcher_cli.validate_port("65536")[0] is False
    assert launcher_cli.validate_port("abc")[0] is False

    for valid_dev in ("auto", "cuda", "cpu", "mps"):
        assert launcher_cli.validate_device(valid_dev)[0] is True
    assert launcher_cli.validate_device("tpu")[0] is False


def test_format_studio_url_ipv4_ipv6_and_wildcard() -> None:
    """Wildcard `0.0.0.0` / `::` and raw IPv6 hosts format to browser-safe URLs."""
    assert launcher_cli.format_studio_url("127.0.0.1", 8765) == "http://127.0.0.1:8765/"
    assert launcher_cli.format_studio_url("0.0.0.0", 8765) == "http://127.0.0.1:8765/"
    assert launcher_cli.format_studio_url("::", 8765) == "http://[::1]:8765/"
    assert launcher_cli.format_studio_url("::1", 8765) == "http://[::1]:8765/"
    assert launcher_cli.format_studio_url("[::1]", 8765) == "http://[::1]:8765/"


def test_pick_cuda_tags_driver_aware() -> None:
    """CUDA wheel tag selection narrows gracefully for older NVIDIA drivers."""
    assert launcher_cli.pick_cuda_tags("580.95.05") == ["cu128", "cu126", "cu124", "cu121"]
    assert launcher_cli.pick_cuda_tags("565.77") == ["cu126", "cu124", "cu121"]
    assert launcher_cli.pick_cuda_tags("552.22") == ["cu124", "cu121"]
    assert launcher_cli.pick_cuda_tags("535.183") == ["cu121"]
    assert launcher_cli.pick_cuda_tags("470.256") == []
    assert launcher_cli.pick_cuda_tags("unknown") == ["cu128", "cu126", "cu124", "cu121"]


def test_probe_port_reattaches_to_hopped_studio_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    """When Studio is already running on a hopped port (e.g. 8766), `probe_port` re-attaches instead of hopping to 8767."""
    monkeypatch.setattr(
        launcher_cli,
        "is_studio_running",
        lambda host, port, timeout=0.6: port == 8766,
    )
    monkeypatch.setattr(
        launcher_cli,
        "can_bind_port",
        lambda host, port: port >= 8767,
    )
    assert launcher_cli.probe_port("127.0.0.1", 8765, explicit=False) == ("ALREADY_RUNNING", 8766)
    # Explicit port request still obeys caller's explicit port
    assert launcher_cli.probe_port("127.0.0.1", 8765, explicit=True) == ("BUSY", 8765)


def test_llm_probe_loopback_and_embedding_model_filtering(monkeypatch: pytest.MonkeyPatch) -> None:
    """Loopback detection blocks auto-spawning Ollama for remote URLs, and embedding models are excluded."""
    assert launcher_cli.is_loopback_url("http://127.0.0.1:11434") is True
    assert launcher_cli.is_loopback_url("http://localhost:11434") is True
    assert launcher_cli.is_loopback_url("http://[::1]:11434") is True
    assert launcher_cli.is_loopback_url("http://192.168.1.50:11434") is False

    monkeypatch.setattr(
        launcher_cli,
        "_fetch_ollama_models",
        lambda url, timeout=1.2: ["nomic-embed-text:latest", "qwen2.5:3b-instruct"],
    )
    online, summary = launcher_cli.summarize_llm_status(
        url="http://127.0.0.1:11434",
        model="qwen2.5:3b-instruct",
    )
    assert online is True
    assert "qwen2.5:3b-instruct" in summary
    assert "nomic-embed-text" not in summary


def test_launcher_scripts_crlf_lf_and_zero_fragile_patterns() -> None:
    """Verify `.sh` (LF, +x, Bash 3.2 safe) and `.bat` (CRLF, shift parser, zero inline `exec()`)."""
    sh_path = REPO_ROOT / "start_replay_coach.sh"
    bat_path = REPO_ROOT / "start_replay_coach.bat"

    sh_bytes = sh_path.read_bytes()
    bat_bytes = bat_path.read_bytes()

    assert b"\r" not in sh_bytes, "start_replay_coach.sh must use pure LF line endings"
    assert b"\r\n" in bat_bytes and b"\n" not in bat_bytes.replace(b"\r\n", b""), (
        "start_replay_coach.bat must use pure CRLF line endings"
    )
    if os.name != "nt":
        assert os.access(sh_path, os.X_OK), "start_replay_coach.sh must be executable"
        chk = subprocess.run(["bash", "-n", str(sh_path)], capture_output=True, text=True, check=False)
        assert chk.returncode == 0, f"bash -n failed: {chk.stderr}"

    sh_txt = sh_bytes.decode("utf-8")
    bat_txt = bat_bytes.decode("utf-8")

    # Bash 3.2 set -u safe empty-array expansion
    assert '${SERVER_ARGS[@]+"${SERVER_ARGS[@]}"}' in sh_txt
    assert "apps.replay_coach.launcher_cli" in sh_txt

    # Windows .bat must use shift parser + launcher_cli and zero inline exec()
    assert ":parse_args" in bat_txt and "shift" in bat_txt
    assert "for %%A in (%*)" not in bat_txt
    assert "exec(" not in bat_txt
    assert "apps.replay_coach.launcher_cli" in bat_txt
    assert "COACH_PORYGON_LLM_URL" in bat_txt

    # Every .bat call/goto target exists
    labels = set(re.findall(r"^:(\w+)", bat_txt, re.MULTILINE))
    targets = set(re.findall(r"(?:call|goto) :(\w+)", bat_txt))
    assert targets <= labels, f"Undefined .bat labels: {targets - labels}"

    # CLI subcommand smoke via current Python interpreter
    r = subprocess.run(
        [sys.executable, "-m", "apps.replay_coach.launcher_cli", "format-url", "--host", "0.0.0.0", "--port", "8765"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0
    assert r.stdout.strip() == "http://127.0.0.1:8765/"
