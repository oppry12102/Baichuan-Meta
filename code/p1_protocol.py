"""P1 的唯一特征与段末裁决口径（冻结前合流版）。

这里不读取股票收益标签，也不决定交易。特征只由当日全宇宙打分构成；
裁决函数只在 40 个正式有效决策的 h=5 标签全部成熟后计算统计量。
"""
from __future__ import annotations

import math
from typing import Mapping, Sequence

from .panel import build_ranked_panel, pairwise_spearman
from .inference import (
    spearman, circular_block_shift_null, exact_circular_shift_null,
    upper_tail_p, lower_tail_p, low_k_mean_difference, block_bootstrap_spearman,
)

FEATURE_SCHEMA = "p1-positive-component-signed-cross-v0"
MIN_COMMON = 30
CLUSTER_EDGE_MIN = 0.8
LOW_K_THRESHOLD = 0.5
FORMAL_N = 40


def _mean(values):
    values = list(values)
    return math.fsum(values) / len(values) if values else None


def positive_component_feature(raw_scores: Mapping[str, Mapping[str, float]], *, asof: str,
                               min_common: int = MIN_COMMON,
                               edge_min: float = CLUSTER_EDGE_MIN) -> dict:
    """正相关连通分量的共识截面之间，取有符号 Spearman 均值。

    * 分量连边只用 rho >= +0.8；负相关绝不因 abs(rho) 被并入同向团。
    * 单例也是分量，避免只报告多成员团造成样本/公式随日改变。
    * 每个信号的完整截面先变换为 percentile rank=(average_rank-1)/(n-1)，
      分量内按股票对可用信号取算术平均，不把缺分填 0。
    * 分量间在共同股票上重新排名；有效对不足时 c=None，而不是满仓/空仓。
    """
    panel = build_ranked_panel(raw_scores, asof=asof, min_names=min_common)
    sids = sorted(panel.signals)
    parent = list(range(len(sids)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[b] = a

    pair_rows = []
    n_insufficient = n_undefined = n_negative_high_abs = 0
    for i, left in enumerate(sids):
        for j in range(i + 1, len(sids)):
            right = sids[j]
            rho, n_common = pairwise_spearman(
                panel.signals[left].scores, panel.signals[right].scores,
                min_common=min_common)
            pair_rows.append((left, right, rho, n_common))
            if n_common < min_common:
                n_insufficient += 1
            elif rho is None:
                n_undefined += 1
            else:
                if rho >= edge_min:
                    union(i, j)
                if rho <= -edge_min:
                    n_negative_high_abs += 1

    groups = {}
    for i, sid in enumerate(sids):
        groups.setdefault(find(i), []).append(sid)
    components = sorted((sorted(members) for members in groups.values()),
                        key=lambda members: (members[0], len(members)))
    profiles = []
    for members in components:
        by_symbol = {}
        for sid in members:
            for symbol, rank in panel.signals[sid].ranks.items():
                by_symbol.setdefault(symbol, []).append(rank)
        profiles.append({symbol: _mean(ranks) for symbol, ranks in by_symbol.items()})

    cross_rhos = []
    n_cross_insufficient = n_cross_undefined = 0
    for i, left in enumerate(profiles):
        for j in range(i + 1, len(profiles)):
            rho, n_common = pairwise_spearman(left, profiles[j], min_common=min_common)
            if n_common < min_common:
                n_cross_insufficient += 1
            elif rho is None:
                n_cross_undefined += 1
            else:
                cross_rhos.append(rho)
    c = _mean(cross_rhos)
    return {
        "feature_schema": FEATURE_SCHEMA,
        "asof": asof,
        "cluster_cross_mean": c,
        "n_input_signals": panel.n_input,
        "n_scored_signals": len(sids),
        "excluded_signals": list(panel.excluded),
        "min_common_names": min_common,
        "component_edge_rule": f"spearman >= +{edge_min:.1f}",
        "n_components_including_singletons": len(components),
        "component_sizes": [len(members) for members in components],
        "components": components,
        "n_signal_pairs": len(pair_rows),
        "n_signal_pairs_insufficient_common": n_insufficient,
        "n_signal_pairs_zero_variance": n_undefined,
        "n_negative_high_abs_pairs_not_merged": n_negative_high_abs,
        "n_component_pairs": len(components) * (len(components) - 1) // 2,
        "n_component_pairs_valid": len(cross_rhos),
        "n_component_pairs_insufficient_common": n_cross_insufficient,
        "n_component_pairs_zero_variance": n_cross_undefined,
        "component_cross_rho_min": min(cross_rhos) if cross_rhos else None,
        "component_cross_rho_max": max(cross_rhos) if cross_rhos else None,
        "signed_not_absolute": True,
        "singletons_included": True,
        "valid_pair_rule": "one valid component pair is sufficient; zero pairs => NO_DECISION",
    }


def classify_outcome(rho, p1, delta, p2) -> str:
    """互斥且穷尽：先判负，再判通过，其余一律无结论。"""
    if rho is None or p1 is None:
        return "INVALID_M1"
    negative_m1 = rho <= 0.05 and p1 > 0.20
    negative_m2 = delta is not None and p2 is not None and delta >= 0.0 and p2 > 0.20
    if negative_m1 or negative_m2:
        return "NEGATIVE_STOP"
    passed = (rho >= 0.10 and p1 <= 0.05 and delta is not None and p2 is not None
              and delta <= 0.0 and p2 <= 0.10)
    if passed:
        return "PASS_GATE_CANDIDATE_NOT_DEPLOYMENT"
    return "INCONCLUSIVE"


def adjudicate_formal(rows: Sequence[Mapping], *, horizon: int = 5,
                      block_length: int = 5, null_replicates: int = 10000,
                      bootstrap_replicates: int = 2000,
                      seed: int = 20270104) -> dict:
    """段末一次读取。rows 必须恰好覆盖 40 个正式有效决策日。

    任一行缺 k/y/label_asof 时仅返回 pending 计数，不计算或泄漏中间 rho/p。
    """
    if horizon != 5:
        raise ValueError("P1 主裁决只允许 h=5")
    ordered = sorted(rows, key=lambda row: row["asof"])
    asofs = [row["asof"] for row in ordered]
    if len(set(asofs)) != len(asofs):
        raise ValueError("正式段 asof 重复")
    pending = [row["asof"] for row in ordered
               if row.get("k") is None or row.get("y") is None or row.get("label_asof") is None]
    if len(ordered) != FORMAL_N or pending:
        return {
            "schema": "p1-formal-adjudication-v0", "status": "PENDING_INSUFFICIENT",
            "n_formal_rows": len(ordered), "n_required": FORMAL_N,
            "n_pending_or_invalid": len(pending), "pending_asofs": pending,
            "note": "未齐 40 个有效决策及其成熟 h=5 标签；不输出中间统计量",
        }
    if asofs != sorted(asofs):
        raise ValueError("asof 非严格排序")
    k = [float(row["k"]) for row in ordered]
    y = [float(row["y"]) for row in ordered]
    if any(not math.isfinite(v) for v in k + y):
        raise ValueError("k/y 含非有限值")
    if any(row["label_asof"] <= row["asof"] for row in ordered):
        raise ValueError("label_asof 必须晚于 decision asof")
    # 退化格（冻结前补，2026-12-31T13:44Z b823）：正式段 k 或 y 为常数 → Spearman 未定义。
    # 例：校准后正式段 c 全落在 [c_lo,c_hi] 外 → k 被 clip 成全 0 或全 1（不是不可能）。
    # 按 §5 互斥穷尽表第 3 条落 INCONCLUSIVE：不崩溃、不判通过、不判负、不重算、不调参。
    if len(set(k)) < 2 or len(set(y)) < 2:
        delta, n_low, n_high = low_k_mean_difference(k, y, LOW_K_THRESHOLD)
        return {
            "schema": "p1-formal-adjudication-v0", "status": "INCONCLUSIVE",
            "reason": "DEGENERATE_CONSTANT_K_OR_Y",
            "n": len(ordered), "asof_first": asofs[0], "asof_last": asofs[-1],
            "horizon": horizon, "seed": seed,
            "n_distinct_k": len(set(k)), "n_distinct_y": len(set(y)),
            "M2": {"low_k_threshold_frozen": LOW_K_THRESHOLD,
                   "delta_low_minus_high": delta, "n_low": n_low, "n_high": n_high,
                   "p_lower_null": None, "null_method": None},
            "decision_rule": "NEGATIVE_STOP priority; then PASS; all remaining INCONCLUSIVE",
            "note": "k 或 y 在正式段为常数，Spearman 未定义 → M1 不可算；"
                    "按 §5 互斥表第 3 条落 INCONCLUSIVE（不判通过、不判负、不重跑）",
            "scope": "预测/排序证据；不是降回撤、收益不损或成本后可上线的证明",
        }

    # 零分布：穷举全部 n 个循环平移（精确枚举）。块边界 8 起点版本 p 下限≈0.126，
    # 使 p<=0.05 永久不可达（code/p1_null_audit.py）。
    m1_null = exact_circular_shift_null(k, y, spearman)
    rho = m1_null["observed"]
    p1 = upper_tail_p(m1_null)
    delta, n_low, n_high = low_k_mean_difference(k, y, LOW_K_THRESHOLD)
    p2 = m2_null = None
    if delta is not None:
        def stat(k_shift, y_fixed):
            return low_k_mean_difference(k_shift, y_fixed, LOW_K_THRESHOLD)[0]
        m2_null = exact_circular_shift_null(k, y, stat)
        p2 = lower_tail_p(m2_null)
    boot = block_bootstrap_spearman(
        k, y, block_length=block_length,
        replicates=bootstrap_replicates, seed=seed)
    outcome = classify_outcome(rho, p1, delta, p2)

    def null_summary(result):
        if result is None:
            return None
        return {key: value for key, value in result.items() if key != "null"}

    return {
        "schema": "p1-formal-adjudication-v0", "status": outcome,
        "n": len(ordered), "asof_first": asofs[0], "asof_last": asofs[-1],
        "horizon": horizon, "block_length": block_length,
        "null_replicates": null_replicates, "seed": seed,
        "M1": {"rho": rho, "p_upper_null": p1,
               "null_method": "exact_circular_shift_all_origins_k_fixed_y",
               "null_summary": null_summary(m1_null),
               "bootstrap_percentile_ci_95": boot["percentile_ci_95"],
               "bootstrap_replicates": bootstrap_replicates,
               "bootstrap_tail_fraction_le_zero_descriptive_only": boot["bootstrap_tail_fraction_le_zero"]},
        "M2": {"low_k_threshold_frozen": LOW_K_THRESHOLD,
               "delta_low_minus_high": delta, "n_low": n_low, "n_high": n_high,
               "p_lower_null": p2, "null_method": "exact_circular_shift_all_origins_k_fixed_y" if m2_null else None,
               "null_summary": null_summary(m2_null)},
        "decision_rule": "NEGATIVE_STOP priority; then PASS; all remaining INCONCLUSIVE",
        "scope": "预测/排序证据；不是降回撤、收益不损或成本后可上线的证明",
    }
