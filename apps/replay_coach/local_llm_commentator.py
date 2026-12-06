# -*- coding: utf-8 -*-
"""Zero-Dependency Stdlib Local LLM Client (Ollama / OpenAI-Compatible) for Turn Telemetry.

Runs strictly in `apps/replay_coach/` with Python stdlib `urllib.request` so the
domain core (`src/engine/`) remains 100% network-free and free of heavy LLM SDKs.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Sequence
import urllib.error
import urllib.request

from engine.telemetry import (
    batch_update_comments,
    build_deterministic_fallback_comment,
    build_game_theory_comment_messages,
    build_turn_witness_payload,
)

DEFAULT_LOCAL_LLM_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_LLM_MODEL = "qwen2.5:3b-instruct"
ENV_LLM_URL = "COACH_PORYGON_LLM_URL"
ENV_LLM_MODEL = "COACH_PORYGON_LLM_MODEL"


def resolve_local_llm_endpoint(base_url: Optional[str] = None) -> str:
    """Resolve and normalize the local LLM base URL (defaulting to `127.0.0.1:11434`)."""
    raw = str(base_url or os.environ.get(ENV_LLM_URL) or DEFAULT_LOCAL_LLM_URL).strip()
    return raw.rstrip("/")


def resolve_local_llm_model(model: Optional[str] = None) -> str:
    """Resolve the default local instruct model identifier."""
    raw = str(model or os.environ.get(ENV_LLM_MODEL) or DEFAULT_LOCAL_LLM_MODEL).strip()
    return raw or DEFAULT_LOCAL_LLM_MODEL


def release_gpu_vram_before_llm() -> None:
    """Release cached PyTorch CUDA VRAM blocks cleanly before a local LLM runs inference."""
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.synchronize()
            torch.cuda.empty_cache()
    except Exception:
        pass


def _http_get_json(url: str, timeout_s: float = 1.5) -> Any:
    req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=max(0.2, float(timeout_s))) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def _http_post_json(url: str, payload: Dict[str, Any], timeout_s: float = 20.0) -> Any:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=max(0.5, float(timeout_s))) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def probe_local_llm(base_url: Optional[str] = None, timeout_s: float = 1.5) -> Dict[str, Any]:
    """Check whether Ollama (`/api/tags`) or an OpenAI-compatible (`/v1/models`) server is reachable."""
    endpoint = resolve_local_llm_endpoint(base_url)
    default_model = resolve_local_llm_model()
    try:
        tags_data = _http_get_json(f"{endpoint}/api/tags", timeout_s=timeout_s)
        models = [
            str(m.get("name") or m.get("model") or "")
            for m in (tags_data.get("models") or [])
            if isinstance(m, dict) and (m.get("name") or m.get("model"))
        ]
        return {
            "available": True,
            "backend": "ollama",
            "endpoint": endpoint,
            "default_model": default_model,
            "models": models,
            "error": None,
        }
    except Exception as exc_ollama:
        try:
            oa_data = _http_get_json(f"{endpoint}/v1/models", timeout_s=timeout_s)
            models = [
                str(m.get("id") or "")
                for m in (oa_data.get("data") or [])
                if isinstance(m, dict) and m.get("id")
            ]
            return {
                "available": True,
                "backend": "openai_compat",
                "endpoint": endpoint,
                "default_model": default_model,
                "models": models,
                "error": None,
            }
        except Exception as exc_oa:
            return {
                "available": False,
                "backend": "offline",
                "endpoint": endpoint,
                "default_model": default_model,
                "models": [],
                "error": f"{exc_ollama} | {exc_oa}",
            }


def comment_turn_with_local_llm(
    turn_or_witness: Dict[str, Any],
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    lang: str = "en",
    timeout_s: float = 20.0,
    allow_fallback: bool = True,
    regulation: str = "reg_md",
) -> Dict[str, Any]:
    """Generate a game-theoretic telemetry comment for one turn via local LLM or deterministic fallback."""
    t0 = time.perf_counter()
    endpoint = resolve_local_llm_endpoint(base_url)
    model_name = resolve_local_llm_model(model)
    witness = (
        dict(turn_or_witness)
        if "nash_regret" in turn_or_witness and "tags" in turn_or_witness
        else build_turn_witness_payload(turn_or_witness)
    )
    messages = build_game_theory_comment_messages(witness, lang=lang, regulation=regulation)

    # 1. Try native Ollama /api/chat first (with 2m keep_alive so CUDA VRAM frees quickly)
    try:
        resp_ollama = _http_post_json(
            f"{endpoint}/api/chat",
            {
                "model": model_name,
                "messages": messages,
                "stream": False,
                "keep_alive": "2m",
                "options": {"temperature": 0.25, "top_p": 0.9},
            },
            timeout_s=timeout_s,
        )
        msg_obj = resp_ollama.get("message") or {}
        content = str(msg_obj.get("content") or resp_ollama.get("response") or "").strip()
        if content:
            return {
                "turn": int(witness.get("turn") or 1),
                "comment": content,
                "source": "local_llm",
                "model": str(resp_ollama.get("model") or model_name),
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }
    except urllib.error.HTTPError as exc_http:
        if exc_http.code not in (404, 405):
            if not allow_fallback:
                raise
    except Exception:
        pass

    # 2. Try OpenAI-compatible /v1/chat/completions (llama.cpp server, LM Studio, vLLM)
    try:
        resp_oa = _http_post_json(
            f"{endpoint}/v1/chat/completions",
            {
                "model": model_name,
                "messages": messages,
                "temperature": 0.25,
                "stream": False,
            },
            timeout_s=timeout_s,
        )
        choices = resp_oa.get("choices") or []
        if choices and isinstance(choices[0], dict):
            content = str(((choices[0].get("message") or {}).get("content")) or "").strip()
            if content:
                return {
                    "turn": int(witness.get("turn") or 1),
                    "comment": content,
                    "source": "local_llm",
                    "model": str(resp_oa.get("model") or model_name),
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                }
    except Exception as exc_final:
        if not allow_fallback:
            raise RuntimeError(f"Local LLM unavailable at {endpoint}: {exc_final}") from exc_final

    if not allow_fallback:
        raise RuntimeError(f"Local LLM returned an empty response at {endpoint}.")

    fallback_text = build_deterministic_fallback_comment(witness, lang=lang)
    return {
        "turn": int(witness.get("turn") or 1),
        "comment": fallback_text,
        "source": "deterministic_fallback",
        "model": "witness-fallback",
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


def comment_telemetry_csv(
    csv_path: str | Path,
    match_id: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    lang: str = "en",
    timeout_s: float = 20.0,
    allow_fallback: bool = True,
    dry_run: bool = False,
    regulation: str = "reg_md",
) -> Dict[str, Any]:
    """Annotate turns inside a `battles_telemetry.csv` file using the local LLM or witness fallback."""
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Telemetry CSV not found: {path}")

    release_gpu_vram_before_llm()

    rows: List[Dict[str, str]] = []
    with open(path, mode="r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(dict(row))

    target_rows = [r for r in rows if (not match_id or r.get("match_id") == match_id)]
    comments_by_match: Dict[str, Dict[int, str]] = {}
    results: List[Dict[str, Any]] = []
    source_counts = {"local_llm": 0, "deterministic_fallback": 0}
    used_model = ""

    for r in target_rows:
        m_id = str(r.get("match_id") or "")
        t_num = int(r.get("turn") or 1)
        row_reg = str(r.get("regulation") or regulation or "reg_md")
        res = comment_turn_with_local_llm(
            r,
            base_url=base_url,
            model=model,
            lang=lang,
            timeout_s=timeout_s,
            allow_fallback=allow_fallback,
            regulation=row_reg,
        )
        src = str(res["source"])
        source_counts[src] = source_counts.get(src, 0) + 1
        if res.get("model"):
            used_model = str(res["model"])
        comments_by_match.setdefault(m_id, {})[t_num] = str(res["comment"])
        results.append({"match_id": m_id, **res})

    updated_rows = 0
    if not dry_run:
        for m_id, cmap in comments_by_match.items():
            updated_rows += batch_update_comments(path, m_id, cmap, llm_model=used_model)

    return {
        "ok": True,
        "csv_path": str(path),
        "turns_processed": len(results),
        "updated_rows": updated_rows,
        "dry_run": bool(dry_run),
        "source_counts": source_counts,
        "results": results,
    }
