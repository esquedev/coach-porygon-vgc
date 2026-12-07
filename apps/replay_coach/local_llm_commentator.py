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
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request

from engine.db_registry import get_active_regulation
from engine.telemetry import (
    batch_update_comments,
    build_deterministic_fallback_comment,
    build_deterministic_qa_fallback,
    build_game_theory_comment_messages,
    build_training_qa_messages,
    build_turn_witness_payload,
)

DEFAULT_LOCAL_LLM_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_LLM_MODEL = "qwen2.5:3b-instruct"
ENV_LLM_URL = "COACH_PORYGON_LLM_URL"
ENV_LLM_MODEL = "COACH_PORYGON_LLM_MODEL"


def resolve_local_llm_endpoint(base_url: Optional[str] = None) -> str:
    """Resolve, validate, and normalize the local LLM HTTP(S) base URL."""
    raw = str(base_url or os.environ.get(ENV_LLM_URL) or DEFAULT_LOCAL_LLM_URL).strip()
    if not raw:
        return DEFAULT_LOCAL_LLM_URL
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid LLM endpoint URL '{raw}': only http:// or https:// endpoints are allowed.")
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
    style: str = "vgc",
    timeout_s: float = 20.0,
    allow_fallback: bool = True,
    regulation: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate a concise (`<= 45 words`) 4-mode telemetry comment for one turn via local LLM or witness fallback."""
    t0 = time.perf_counter()
    endpoint = resolve_local_llm_endpoint(base_url)
    model_name = resolve_local_llm_model(model)
    eff_reg = str(regulation or get_active_regulation() or "reg_md")
    witness = (
        dict(turn_or_witness)
        if "nash_regret" in turn_or_witness and "tags" in turn_or_witness
        else build_turn_witness_payload(turn_or_witness)
    )
    messages = build_game_theory_comment_messages(
        witness, lang=lang, regulation=eff_reg, style=style
    )

    # 1. Try native Ollama /api/chat first (num_predict=110 keeps comments crisp & fast)
    try:
        resp_ollama = _http_post_json(
            f"{endpoint}/api/chat",
            {
                "model": model_name,
                "messages": messages,
                "stream": False,
                "keep_alive": "2m",
                "options": {"temperature": 0.25, "top_p": 0.9, "num_predict": 110},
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
                "max_tokens": 110,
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

    fallback_text = build_deterministic_fallback_comment(witness, lang=lang, style=style)
    return {
        "turn": int(witness.get("turn") or 1),
        "comment": fallback_text,
        "source": "deterministic_fallback",
        "model": "witness-fallback",
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


def _call_chat_completion_once(
    endpoint: str,
    model_name: str,
    messages: List[Dict[str, str]],
    timeout_s: float = 25.0,
    max_tokens: int = 380,
) -> Optional[Tuple[str, str]]:
    """Execute one chat completion turn against Ollama `/api/chat` or OpenAI `/v1/chat/completions`."""
    try:
        resp_ollama = _http_post_json(
            f"{endpoint}/api/chat",
            {
                "model": model_name,
                "messages": messages,
                "stream": False,
                "keep_alive": "2m",
                "options": {
                    "temperature": 0.25,
                    "top_p": 0.9,
                    "num_predict": max_tokens,
                    "num_ctx": 8192,
                },
            },
            timeout_s=timeout_s,
        )
        msg_obj = resp_ollama.get("message") or {}
        content = str(msg_obj.get("content") or resp_ollama.get("response") or "").strip()
        if content:
            return content, str(resp_ollama.get("model") or model_name)
    except urllib.error.HTTPError as exc_http:
        if exc_http.code not in (404, 405):
            raise
    except Exception:
        pass

    resp_oa = _http_post_json(
        f"{endpoint}/v1/chat/completions",
        {
            "model": model_name,
            "messages": messages,
            "temperature": 0.25,
            "max_tokens": max_tokens,
            "stream": False,
        },
        timeout_s=timeout_s,
    )
    choices = resp_oa.get("choices") or []
    if choices and isinstance(choices[0], dict):
        content = str(((choices[0].get("message") or {}).get("content")) or "").strip()
        if content:
            return content, str(resp_oa.get("model") or model_name)
    return None


_DUCKDB_QUERY_TAG_RE = re.compile(
    r"<duckdb_(?:query|sql)>\s*(.*?)\s*</duckdb_(?:query|sql)>",
    re.IGNORECASE | re.DOTALL,
)
_DUCKDB_UNCLOSED_TAG_RE = re.compile(
    r"<duckdb_(?:query|sql)>\s*(.*)$",
    re.IGNORECASE | re.DOTALL,
)
_CODE_FENCE_RE = re.compile(r"^```(?:sql)?\s*(.*?)\s*```$", re.IGNORECASE | re.DOTALL)


def _extract_duckdb_sql_from_reply(raw_reply: str) -> Optional[str]:
    """Extract clean SQL from `<duckdb_query>...</duckdb_query>` (tolerating markdown fences or truncation)."""
    m = _DUCKDB_QUERY_TAG_RE.search(raw_reply)
    if m:
        candidate = m.group(1).strip()
    else:
        m_unclosed = _DUCKDB_UNCLOSED_TAG_RE.search(raw_reply)
        if not m_unclosed:
            return None
        candidate = m_unclosed.group(1).strip()
    m_fence = _CODE_FENCE_RE.match(candidate)
    if m_fence:
        candidate = m_fence.group(1).strip()
    candidate = re.sub(r"^```(?:sql)?\s*", "", candidate, flags=re.IGNORECASE).strip()
    candidate = re.sub(r"\s*```$", "", candidate).strip()
    return candidate or None


def ask_coach_with_local_llm(
    question: str,
    dossier: Dict[str, Any],
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    lang: str = "en",
    style: str = "vgc",
    timeout_s: float = 25.0,
    allow_fallback: bool = True,
    regulation: Optional[str] = None,
    history: Optional[List[Dict[str, str]]] = None,
    sql_executor: Optional[Callable[[str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Answer a general VGC / DuckDB question via multi-turn Ollama (+ read-only SQL tool loop) or fallback."""
    clean_q = str(question or "").strip()
    if not clean_q:
        raise ValueError("Provide a non-empty coaching question.")

    t0 = time.perf_counter()
    endpoint = resolve_local_llm_endpoint(base_url)
    model_name = resolve_local_llm_model(model)
    eff_reg = str(regulation or get_active_regulation() or "reg_md")
    release_gpu_vram_before_llm()
    messages = build_training_qa_messages(
        question=clean_q,
        dossier=dossier,
        lang=lang,
        style=style,
        regulation=eff_reg,
        history=history,
        enable_sql_tool=sql_executor is not None,
    )
    sql_queries_run: List[Dict[str, Any]] = []

    try:
        max_hops = 2 if sql_executor is not None else 0
        out_pair = _call_chat_completion_once(endpoint, model_name, messages, timeout_s=timeout_s, max_tokens=380)
        hop = 0
        while out_pair is not None and hop < max_hops and sql_executor is not None:
            raw_reply, used_mod = out_pair
            sql_text = _extract_duckdb_sql_from_reply(raw_reply)
            if not sql_text:
                break
            sql_res = sql_executor(sql_text)
            sql_queries_run.append(
                {
                    "sql": sql_text,
                    "ok": bool(sql_res.get("ok")),
                    "target": sql_res.get("target", ""),
                    "row_count": len(sql_res.get("rows") or []),
                    "error": sql_res.get("error"),
                }
            )
            messages.append({"role": "assistant", "content": raw_reply})
            if not sql_res.get("ok") and hop + 1 < max_hops:
                obs_prompt = (
                    f"DuckDB SQL Error: {sql_res.get('error')}.\n"
                    "Fix the column or table name using the exact schema above and output ONLY a corrected "
                    "<duckdb_query>SELECT ...</duckdb_query> (no markdown fences), OR answer directly from the JSON context."
                )
            else:
                obs_prompt = (
                    f"DuckDB SQL Result ({json.dumps(sql_res, ensure_ascii=False)}).\n"
                    "Now answer the player's question directly and concisely using these exact DuckDB rows (do not emit <duckdb_query>)."
                )
            messages.append({"role": "user", "content": obs_prompt})
            out_pair = _call_chat_completion_once(endpoint, used_mod or model_name, messages, timeout_s=timeout_s, max_tokens=380)
            hop += 1

        if out_pair is not None:
            final_text, final_mod = out_pair
            cleaned_final = _DUCKDB_QUERY_TAG_RE.sub("", final_text)
            cleaned_final = _DUCKDB_UNCLOSED_TAG_RE.sub("", cleaned_final).strip() or final_text.strip()
            return {
                "ok": True,
                "question": clean_q,
                "answer": cleaned_final,
                "source": "local_llm",
                "model": final_mod,
                "sql_queries": sql_queries_run,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }
    except Exception as exc_final:
        if not allow_fallback:
            raise RuntimeError(f"Local LLM unavailable at {endpoint}: {exc_final}") from exc_final

    if not allow_fallback:
        raise RuntimeError(f"Local LLM returned an empty response at {endpoint}.")

    fallback_ans = build_deterministic_qa_fallback(
        question=clean_q,
        dossier=dossier,
        lang=lang,
        style=style,
    )
    return {
        "ok": True,
        "question": clean_q,
        "answer": fallback_ans,
        "source": "deterministic_fallback",
        "model": "witness-fallback",
        "sql_queries": sql_queries_run,
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


def comment_telemetry_csv(
    csv_path: str | Path,
    match_id: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    lang: str = "en",
    style: str = "vgc",
    timeout_s: float = 20.0,
    allow_fallback: bool = True,
    dry_run: bool = False,
    regulation: Optional[str] = None,
) -> Dict[str, Any]:
    """Annotate turns inside a `battles_telemetry.csv` file using the local LLM or witness fallback."""
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Telemetry CSV not found: {path}")

    release_gpu_vram_before_llm()
    eff_reg = str(regulation or get_active_regulation() or "reg_md")

    rows: List[Dict[str, str]] = []
    with open(path, mode="r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(dict(row))

    target_rows = [r for r in rows if (not match_id or r.get("match_id") == match_id)]
    comments_by_match_model: Dict[Tuple[str, str], Dict[int, str]] = {}
    results: List[Dict[str, Any]] = []
    source_counts = {"local_llm": 0, "deterministic_fallback": 0}
    used_model = ""

    for r in target_rows:
        m_id = str(r.get("match_id") or "")
        t_num = int(r.get("turn") or 1)
        row_reg = str(r.get("regulation") or eff_reg)
        res = comment_turn_with_local_llm(
            r,
            base_url=base_url,
            model=model,
            lang=lang,
            style=style,
            timeout_s=timeout_s,
            allow_fallback=allow_fallback,
            regulation=row_reg,
        )
        src = str(res["source"])
        source_counts[src] = source_counts.get(src, 0) + 1
        row_mod = str(res.get("model") or "")
        if row_mod and row_mod != "witness-fallback":
            used_model = row_mod
        elif not used_model and row_mod:
            used_model = row_mod
        comments_by_match_model.setdefault((m_id, row_mod), {})[t_num] = str(res["comment"])
        results.append({"match_id": m_id, **res})

    updated_rows = 0
    if not dry_run:
        for (m_id, row_mod), cmap in comments_by_match_model.items():
            updated_rows += batch_update_comments(path, m_id, cmap, llm_model=row_mod)

    return {
        "ok": True,
        "csv_path": str(path),
        "turns_processed": len(results),
        "updated_rows": updated_rows,
        "dry_run": bool(dry_run),
        "source_counts": source_counts,
        "results": results,
    }
