# -*- coding: utf-8 -*-
"""Coach Porygon VGC — Telemetry Extraction & Logging Package."""

from .analytics import (
    CANONICAL_TELEMETRY_TAGS,
    TelemetryAnalyticsConfig,
    build_match_telemetry_analytics,
    classify_turn_telemetry_tags,
    compute_turn_luck_vs_skill,
    discover_telemetry_csv_files,
    format_gfm_telemetry_audit_table,
    summarize_telemetry_csv_corpus,
)
from .comment_prompts import (
    build_deterministic_fallback_comment,
    build_deterministic_qa_fallback,
    build_game_theory_comment_messages,
    build_training_qa_messages,
    build_turn_witness_payload,
    load_agentic_coaching_contract,
)
from .extractor import (
    TurnTelemetryRecord,
    batch_update_comments,
    extract_turn_telemetry,
    save_telemetry_to_csv,
    update_telemetry_comment,
)

__all__ = [
    "CANONICAL_TELEMETRY_TAGS",
    "TelemetryAnalyticsConfig",
    "TurnTelemetryRecord",
    "batch_update_comments",
    "build_deterministic_fallback_comment",
    "build_deterministic_qa_fallback",
    "build_game_theory_comment_messages",
    "build_match_telemetry_analytics",
    "build_training_qa_messages",
    "build_turn_witness_payload",
    "classify_turn_telemetry_tags",
    "compute_turn_luck_vs_skill",
    "discover_telemetry_csv_files",
    "extract_turn_telemetry",
    "format_gfm_telemetry_audit_table",
    "load_agentic_coaching_contract",
    "save_telemetry_to_csv",
    "summarize_telemetry_csv_corpus",
    "update_telemetry_comment",
]

