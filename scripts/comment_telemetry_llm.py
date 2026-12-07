#!/usr/bin/env python3
"""Annotate `battles_telemetry.csv` turn-by-turn using a local Ollama / OpenAI LLM endpoint."""
from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from apps.replay_coach.local_llm_commentator import (
    DEFAULT_LOCAL_LLM_MODEL,
    DEFAULT_LOCAL_LLM_URL,
    comment_telemetry_csv,
    probe_local_llm,
)
from engine.db_registry import use_regulation


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate grounded game-theoretic comments into battles_telemetry.csv via local LLM."
    )
    parser.add_argument("--csv", required=True, help="Path to battles_telemetry.csv")
    parser.add_argument("--match-id", default=None, help="Optional specific match_id to annotate")
    parser.add_argument("--endpoint", default=DEFAULT_LOCAL_LLM_URL, help="Local LLM base URL")
    parser.add_argument("--model", default=DEFAULT_LOCAL_LLM_MODEL, help="Local instruct model name")
    parser.add_argument("--lang", choices=("en", "es"), default="en", help="Comment language")
    parser.add_argument("--style", choices=("vgc", "scientific"), default="vgc", help="Coaching style register")
    parser.add_argument("--timeout", type=float, default=20.0, help="HTTP request timeout per turn (s)")
    parser.add_argument("--dry-run", action="store_true", help="Do not modify CSV on disk")
    parser.add_argument("--no-fallback", action="store_true", help="Fail instead of deterministic witness fallback")
    parser.add_argument(
        "--regulation",
        choices=("reg_md", "reg_mc"),
        default=None,
        help="Optional Champions regulation override (reg_md or reg_mc)",
    )
    args = parser.parse_args(argv)

    with contextlib.ExitStack() as stack:
        if args.regulation:
            stack.enter_context(use_regulation(args.regulation))
        status = probe_local_llm(args.endpoint)
        res = comment_telemetry_csv(
            csv_path=args.csv,
            match_id=args.match_id,
            base_url=args.endpoint,
            model=args.model,
            lang=args.lang,
            style=args.style,
            timeout_s=args.timeout,
            allow_fallback=not args.no_fallback,
            dry_run=bool(args.dry_run),
            regulation=args.regulation or "reg_md",
        )
    print(json.dumps({"llm_probe": status, **res}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
