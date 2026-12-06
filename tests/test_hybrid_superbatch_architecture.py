# -*- coding: utf-8 -*-
"""Regression lock & parity tests for the unified 9-item GPU Super-Batch + 6-CPU Async Pipeline."""
from __future__ import annotations

from pathlib import Path
import threading
import time
from typing import List, Sequence

import numpy as np
import pytest

from apps.replay_coach.ots_db import DEFAULT_OPPONENT_PASTE, DEFAULT_TRAINER_1_PASTE
from apps.replay_coach.protocol_parser import parse_showdown_replay
from apps.replay_coach.server import ReplayCoachAppState, SAMPLE_REPLAY_PATH
from engine.solver.hybrid_scheduler import (
    HybridPipelineConfig,
    HybridSuperbatchExecutor,
    get_current_superbatch_cpu_label,
    halve_superbatch_on_oom,
)
from scripts.scan_repo_hallucinations import check_hybrid_superbatch_lock


def test_hybrid_pipeline_config_and_ast_lock() -> None:
    """Verify canonical `9`-cell super-batch / `6`-CPU defaults and AST anti-regression lock."""
    cfg = HybridPipelineConfig()
    assert cfg.max_superbatch_cells == 9
    assert cfg.cpu_lp_workers == 6
    assert cfg.oom_min_cells == 1

    violations = check_hybrid_superbatch_lock()
    assert violations == []


def test_halve_superbatch_on_oom_recovers_all_items() -> None:
    """Verify simulated CUDA OOM on batch > 4 cleanly halves `9 -> 4 + 5 -> ...` down to runnable chunks."""
    seen_sizes: List[int] = []

    def _runner(chunk: Sequence[int]) -> List[int]:
        seen_sizes.append(len(chunk))
        if len(chunk) > 4:
            raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")
        return [x * 10 for x in chunk]

    splits: List[tuple[int, int]] = []
    out, oom_count = halve_superbatch_on_oom(
        list(range(9)),
        _runner,
        max_cells=9,
        on_oom_split=lambda old_s, new_s: splits.append((old_s, new_s)),
    )
    assert out == [i * 10 for i in range(9)]
    assert oom_count >= 2
    assert (9, 4) in splits
    assert any(sz <= 4 for sz in seen_sizes)


def test_superbatch_executor_proves_producer_consumer_overlap() -> None:
    """Prove Batch 2 GPU production starts before Batch 1 async CPU workers finish solving."""
    cfg = HybridPipelineConfig(max_superbatch_cells=9, cpu_lp_workers=6)
    ex = HybridSuperbatchExecutor(cfg)

    gpu_start_times: List[float] = []
    cpu_finish_times: List[float] = []
    cpu_threads: set[int] = set()
    lock = threading.Lock()

    def _gpu_batch(chunk: Sequence[int]) -> List[int]:
        gpu_start_times.append(time.perf_counter())
        time.sleep(0.015)
        return [int(x) for x in chunk]

    def _cpu_post(item: int) -> int:
        time.sleep(0.06)
        with lock:
            cpu_threads.add(threading.get_ident())
            cpu_finish_times.append(time.perf_counter())
        return item + 100

    out, stats = ex.execute(list(range(12)), _gpu_batch, _cpu_post)
    assert out == [100 + i for i in range(12)]
    assert stats.gpu_batches == 2
    assert stats.max_batch_size == 9
    assert stats.total_items == 12
    assert stats.overlapped_cpu_solves >= 1
    assert len(cpu_threads) >= 2
    assert gpu_start_times[1] < max(cpu_finish_times)


def test_seed42_superbatch_vs_sequential_turn_parity(tmp_path: Path) -> None:
    """Verify exact numerical Seed-42 parity between `analyze_match_parallel` and sequential `analyze_turn`."""
    raw_html = SAMPLE_REPLAY_PATH.read_text(encoding="utf-8")
    t1_paste = DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8")
    t2_paste = DEFAULT_OPPONENT_PASTE.read_text(encoding="utf-8")
    replay = parse_showdown_replay(
        raw_html,
        pov_trainer="treces_gc",
    )

    st = ReplayCoachAppState(preload_sample=False, db_path=tmp_path / "parity.duckdb")
    try:
        t1_sets = st.ots_db.get_parsed_sets_by_species(t1_paste)
        t2_sets = st.ots_db.get_parsed_sets_by_species(t2_paste)
        replay = parse_showdown_replay(
            raw_html,
            pov_trainer="treces_gc",
            trainer_1_ots_sets=t1_sets,
            trainer_2_ots_sets=t2_sets,
        )
        # Keep replay subset to first 3 turns for fast parity verification on active device
        replay.turns = [t for t in replay.turns if t.turn_number <= 3]

        seq_turns = {
            tn: st.gpu_engine.analyze_turn(replay, turn_number=tn, num_mc=16, force_recompute=True)
            for tn in (1, 2, 3)
        }
        par_list, sched_stats = st.gpu_engine.analyze_match_parallel(
            replay,
            start_turn=1,
            num_mc=16,
            enable_two_ply=False,
            compute_mode="auto",
        )
        assert len(par_list) == 3
        assert sched_stats.total_turns == 3

        for par_turn in par_list:
            tn = int(par_turn["turn"])
            seq_turn = seq_turns[tn]
            assert abs(float(par_turn["nash_value"]) - float(seq_turn["nash_value"])) <= 1e-4
            assert abs(float(par_turn["qre_value"]) - float(seq_turn["qre_value"])) <= 1e-4
            u_par = np.asarray(par_turn["qre_matrix"]["U"], dtype=np.float64)
            u_seq = np.asarray(seq_turn["qre_matrix"]["U"], dtype=np.float64)
            assert np.allclose(u_par, u_seq, atol=1e-4)
    finally:
        st.close()


def test_progressive_superbatch_cpu_lp_worker_labels_and_two_ply_workers(tmp_path: Path) -> None:
    """Verify `progressive_item_submit=True` emits `CPU-LP1..CPU-LP6` labels & overlaps even on <= 9 items,
    and verify `analyze_match_parallel` engages SuperBatch (`GPU-SB` + `CPU-LP*`) for 2-Ply runs too."""
    cfg = HybridPipelineConfig(max_superbatch_cells=9, cpu_lp_workers=6)
    ex = HybridSuperbatchExecutor(cfg)
    cpu_labels: set[str] = set()
    lbl_lock = threading.Lock()

    def _gpu_single(sub: Sequence[int]) -> List[int]:
        time.sleep(0.015)
        return [x + 100 for x in sub]

    def _cpu_worker(val: int) -> int:
        time.sleep(0.04)
        with lbl_lock:
            cpu_labels.add(get_current_superbatch_cpu_label("MISSING"))
        return val * 2

    out, stats = ex.execute(list(range(8)), _gpu_single, _cpu_worker, progressive_item_submit=True)
    assert out == [(i + 100) * 2 for i in range(8)]
    assert stats.gpu_batches == 1
    assert stats.overlapped_cpu_solves >= 1
    assert any(lbl.startswith("CPU-LP") for lbl in cpu_labels)
    assert len(cpu_labels) >= 2

    # When CUDA is available, verify 2-Ply uses SuperBatch (`GPU-SB` + `CPU-LP*`) instead of falling back to 2 GPU streams + 1 CPU
    raw_html = SAMPLE_REPLAY_PATH.read_text(encoding="utf-8")
    t1_paste = DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8")
    t2_paste = DEFAULT_OPPONENT_PASTE.read_text(encoding="utf-8")
    st = ReplayCoachAppState(preload_sample=False, db_path=tmp_path / "sb_2ply.duckdb")
    try:
        t1_sets = st.ots_db.get_parsed_sets_by_species(t1_paste)
        t2_sets = st.ots_db.get_parsed_sets_by_species(t2_paste)
        replay = parse_showdown_replay(
            raw_html,
            pov_trainer="treces_gc",
            trainer_1_ots_sets=t1_sets,
            trainer_2_ots_sets=t2_sets,
        )
        replay.turns = [t for t in replay.turns if t.turn_number <= 2]
        seen_workers: set[str] = set()
        seen_plans: List[dict] = []
        par_2ply, sched_stats = st.gpu_engine.analyze_match_parallel(
            replay,
            start_turn=1,
            num_mc=16,
            enable_two_ply=True,
            compute_mode="auto",
            on_scheduler_plan=lambda p: seen_plans.append(p),
            on_worker_start=lambda _tn, w, _hw: seen_workers.add(w),
        )
        assert len(par_2ply) == 2
        assert all(bool(r.get("two_ply", {}).get("enabled")) for r in par_2ply)
        if st.gpu_engine.device_type == "cuda":
            assert seen_plans and seen_plans[0]["superbatch_enabled"] is True
            assert "GPU-SB" in seen_workers
            assert any(w.startswith("CPU-LP") for w in seen_workers)
            assert sched_stats.cpu_workers == seen_plans[0]["superbatch_cpu_lp_workers"]
    finally:
        st.close()
