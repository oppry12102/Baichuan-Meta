"""信号池截面秩特征（仅点时可观测分数，不计算未来标签）。

坐标：sid -> symbol -> score，分数越大越看多。指数默认不是股票截面成员。
所有集合遍历均排序，保证重放逐字节一致。这里没有任何收益拟合或参数学习。
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import statistics
from typing import Mapping, Iterable

SCHEMA_VERSION = "pool-cross-section-v0"
DEFAULT_EXCLUDED_SYMBOLS = frozenset({"sh000300"})


class PanelError(ValueError):
    """输入面板无法按声明口径解释。"""


def _mean(xs: Iterable[float]) -> float | None:
    xs = list(xs)
    return math.fsum(xs) / len(xs) if xs else None


def average_ranks(values: Mapping[str, float]) -> dict[str, float]:
    """升序平均秩（1..n）；同分共享秩，symbol 仅用于稳定遍历。"""
    ordered = sorted(values.items(), key=lambda kv: (kv[1], kv[0]))
    out: dict[str, float] = {}
    n = len(ordered)
    i = 0
    while i < n:
        j = i + 1
        while j < n and ordered[j][1] == ordered[i][1]:
            j += 1
        rank = ((i + 1) + j) / 2.0
        for k in range(i, j):
            out[ordered[k][0]] = rank
        i = j
    return out


def percentile_ranks(values: Mapping[str, float]) -> dict[str, float]:
    """把 average_ranks 仿射到 [0,1]；同分共享平均秩，不强行拆成端点。"""
    ranks = average_ranks(values)
    n = len(ranks)
    if n < 2:
        return {s: 0.5 for s in ranks}
    return {s: (r - 1.0) / (n - 1.0) for s, r in ranks.items()}


def pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mx, my = math.fsum(xs) / len(xs), math.fsum(ys) / len(ys)
    dx, dy = [x - mx for x in xs], [y - my for y in ys]
    vx, vy = math.fsum(x * x for x in dx), math.fsum(y * y for y in dy)
    if vx <= 0.0 or vy <= 0.0:
        return None
    ans = math.fsum(x * y for x, y in zip(dx, dy)) / math.sqrt(vx * vy)
    return max(-1.0, min(1.0, ans))


def pairwise_spearman(a: Mapping[str, float], b: Mapping[str, float], min_common: int = 20) -> tuple[float | None, int]:
    """在共同 symbol 上重新排名后算 Pearson；不用全截面秩冒充成对 Spearman。"""
    common = sorted(a.keys() & b.keys())
    if len(common) < min_common:
        return None, len(common)
    ar = average_ranks({s: a[s] for s in common})
    br = average_ranks({s: b[s] for s in common})
    return pearson([ar[s] for s in common], [br[s] for s in common]), len(common)


@dataclass(frozen=True)
class RankedSignal:
    sid: str
    scores: dict[str, float]
    ranks: dict[str, float]
    top: frozenset[str]
    n_input: int
    n_used: int
    n_distinct: int
    n_nonfinite: int
    n_excluded_symbols: int


@dataclass(frozen=True)
class RankedPanel:
    asof: str
    signals: dict[str, RankedSignal]
    excluded: tuple[dict, ...]
    n_input: int


def load_run_panel(run_dir: str | Path, asof: str | None = None) -> dict[str, dict[str, float]]:
    """只读加载 state/runs/<asof>；不复制、不修改源目录。"""
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise PanelError(f"run_dir 不存在：{run_dir}")
    panel: dict[str, dict[str, float]] = {}
    for path in sorted(run_dir.glob("*.json")):
        with path.open("r", encoding="utf-8") as f:
            record = json.load(f)
        sid = path.stem
        if record.get("sid") != sid:
            raise PanelError(f"{path}: sid 与文件名不一致")
        if record.get("ok") is not True:
            raise PanelError(f"{path}: ok != true，不静默当作有效分数")
        scores = record.get("scores")
        if not isinstance(scores, dict):
            raise PanelError(f"{path}: scores 不是 object")
        panel[sid] = scores
    if not panel:
        raise PanelError(f"{run_dir}: 没有 json 信号文件")
    return panel


def build_ranked_panel(
    raw: Mapping[str, Mapping[str, float]],
    *,
    asof: str,
    top_n: Mapping[str, int] | int = 20,
    min_names: int = 20,
    exclude_symbols: frozenset[str] = DEFAULT_EXCLUDED_SYMBOLS,
) -> RankedPanel:
    """逐信号清洗并排名；被排除的信号及原因完整留在 excluded。"""
    if min_names < 2:
        raise ValueError("min_names 至少为 2")
    signals: dict[str, RankedSignal] = {}
    excluded: list[dict] = []
    for sid in sorted(raw):
        original = raw[sid]
        if not isinstance(original, Mapping):
            raise PanelError(f"{sid}: scores 不是 mapping")
        clean: dict[str, float] = {}
        n_nonfinite = n_excluded_symbols = 0
        for symbol in sorted(original):
            value = original[symbol]
            if symbol in exclude_symbols:
                n_excluded_symbols += 1
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                n_nonfinite += 1
                continue
            clean[symbol] = float(value)
        n_top = top_n.get(sid, 20) if isinstance(top_n, Mapping) else top_n
        if not isinstance(n_top, int) or isinstance(n_top, bool) or n_top < 1:
            raise PanelError(f"{sid}: top_n 非法：{n_top!r}")
        n_distinct = len(set(clean.values()))
        reason = None
        if len(clean) < min_names:
            reason = "insufficient_valid_names"
        # 整路常数仍可保留为排名无效的事实；它让与其他信号的 Spearman
        # 明确为 undefined，而不是在预处理时静默消失。谱维度另报完整子集。
        n_input = len(original)
        if reason:
            excluded.append({
                "sid": sid, "reason": reason, "n_input": n_input,
                "n_valid_stock_scores": len(clean), "n_distinct": n_distinct,
                "n_nonfinite_or_nonnumeric": n_nonfinite,
                "n_excluded_index_symbols": n_excluded_symbols,
            })
            continue
        ordered_top = sorted(clean, key=lambda s: (-clean[s], s))[:n_top]
        signals[sid] = RankedSignal(
            sid=sid, scores=clean, ranks=percentile_ranks(clean),
            top=frozenset(ordered_top), n_input=n_input, n_used=len(clean),
            n_distinct=n_distinct, n_nonfinite=n_nonfinite,
            n_excluded_symbols=n_excluded_symbols,
        )
    return RankedPanel(asof=asof, signals=signals, excluded=tuple(excluded), n_input=len(raw))


def top_n_from_registry(registry: Mapping[str, Mapping]) -> dict[str, int]:
    return {sid: int(row.get("top_n", 20)) for sid, row in registry.items()}


def jacobi_eigenvalues(matrix: list[list[float]], *, max_sweeps: int = 100, tol: float = 1e-12) -> list[float]:
    """小型实对称矩阵的 cyclic Jacobi 特征值；不依赖 NumPy。"""
    n = len(matrix)
    if n == 0 or any(len(row) != n for row in matrix):
        raise ValueError("matrix 必须是非空方阵")
    a = [list(map(float, row)) for row in matrix]
    for i in range(n):
        for j in range(n):
            if not math.isfinite(a[i][j]):
                raise ValueError("matrix 含非有限值")
            if abs(a[i][j] - a[j][i]) > 1e-9:
                raise ValueError("matrix 必须对称")
    for _ in range(max_sweeps):
        off = max((abs(a[i][j]) for i in range(n) for j in range(i + 1, n)), default=0.0)
        if off <= tol:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = a[p][q]
                if abs(apq) <= tol:
                    continue
                tau = (a[q][q] - a[p][p]) / (2.0 * apq)
                t = (1.0 if tau >= 0 else -1.0) / (abs(tau) + math.sqrt(1.0 + tau * tau))
                c = 1.0 / math.sqrt(1.0 + t * t)
                s = t * c
                app, aqq = a[p][p], a[q][q]
                a[p][p] = app - t * apq
                a[q][q] = aqq + t * apq
                a[p][q] = a[q][p] = 0.0
                for k in range(n):
                    if k == p or k == q:
                        continue
                    akp, akq = a[k][p], a[k][q]
                    a[k][p] = a[p][k] = c * akp - s * akq
                    a[k][q] = a[q][k] = s * akp + c * akq
    else:
        raise ArithmeticError("Jacobi 未在 max_sweeps 内收敛")
    return sorted((a[i][i] for i in range(n)), reverse=True)


def spectral_effective_dimension(correlation: list[list[float]]) -> dict[str, float | int]:
    """负特征值截为 0 后的参与率；同时报告负质量，不能冒充原始 PSD 相关阵。"""
    eig = jacobi_eigenvalues(correlation)
    clipped = [max(0.0, x) for x in eig]
    denom = math.fsum(x * x for x in clipped)
    trace = math.fsum(clipped)
    abs_sum = math.fsum(abs(x) for x in eig)
    negative_mass = math.fsum(-x for x in eig if x < 0.0)
    return {
        "effective_dimension_psd_clip": trace * trace / denom if denom > 0 else 0.0,
        "negative_eigen_mass_fraction": negative_mass / abs_sum if abs_sum > 0 else 0.0,
        "largest_eigenvalue": eig[0],
        "smallest_eigenvalue": eig[-1],
        "n_spectral_signals": len(eig),
    }


def _complete_correlation_subset(sids: list[str], pair_rows: list[dict], correlation: list[list[float]]) -> tuple[list[str], dict]:
    """迭代删去 undefined 对最多的信号，得到无缺失子矩阵。

    这是最小化的确定性启发式（按 undefined degree，不按收益），不会把一个
    常数中心信号连到的所有正常信号都误删。返回删除清单及子矩阵谱摘要。
    """
    active = set(sids)
    removed: list[str] = []
    while True:
        degree = {sid: 0 for sid in active}
        for row in pair_rows:
            if row["rho"] is None and row["left"] in active and row["right"] in active:
                degree[row["left"]] += 1
                degree[row["right"]] += 1
        if not degree or max(degree.values()) == 0:
            break
        worst = max(degree.values())
        victim = min(sid for sid in active if degree[sid] == worst)
        active.remove(victim)
        removed.append(victim)
    complete = [sid for sid in sids if sid in active]
    result: dict = {
        "n_signals": len(complete), "removed_signals": removed,
        "effective_dimension_psd_clip": None, "negative_eigen_mass_fraction": None,
        "largest_eigenvalue": None, "smallest_eigenvalue": None,
        "n_spectral_signals": len(complete),
    }
    if len(complete) >= 2:
        sub = [[correlation[sids.index(a)][sids.index(b)] for b in complete] for a in complete]
        result.update(spectral_effective_dimension(sub))
    return complete, result


def cross_section_features(current: RankedPanel, previous: RankedPanel | None = None, *, min_common: int = 20) -> dict:
    """D 臂可读性 + A 臂候选输入；数值均为描述，不含未来收益。

    observed = 覆盖足够的信号（含整路常数）；selectable = 非常数信号。
    常数路参与成对相关诊断但相关为 undefined；不参与选股/共识/top 换手。
    """
    observed_sids = sorted(current.signals)
    sids = [sid for sid in observed_sids if current.signals[sid].n_distinct >= 2]
    constant_sids = [sid for sid in observed_sids if sid not in sids]
    pair_rows: list[dict] = []
    correlation = [[1.0 if i == j else 0.0 for j in observed_sids] for i in observed_sids]
    insufficient_pairs = 0
    for i, left in enumerate(observed_sids):
        for j in range(i + 1, len(observed_sids)):
            right = observed_sids[j]
            rho, n_common = pairwise_spearman(
                current.signals[left].scores, current.signals[right].scores, min_common=min_common)
            pair_rows.append({"left": left, "right": right, "rho": rho, "n_common": n_common})
            if rho is None:
                insufficient_pairs += 1
                # 0 仅是这个未完成矩阵的占位；主谱结果在有任何 undefined 时置 None。
                correlation[i][j] = correlation[j][i] = 0.0
            else:
                correlation[i][j] = correlation[j][i] = rho
    rhos = [r["rho"] for r in pair_rows if r["rho"] is not None]
    mean_rho = _mean(rhos)
    spectral = spectral_effective_dimension(correlation) if len(observed_sids) >= 2 and insufficient_pairs == 0 else {
        "effective_dimension_psd_clip": None, "negative_eigen_mass_fraction": None,
        "largest_eigenvalue": None, "smallest_eigenvalue": None,
        "n_spectral_signals": len(observed_sids),
    }
    _, complete_spectral = _complete_correlation_subset(observed_sids, pair_rows, correlation)

    # 共识组合：只用非常数路，股票内至少两路信号才参与；缺失不按 0 分填充。
    by_symbol: dict[str, list[float]] = {}
    for sid in sids:
        for symbol, rank in current.signals[sid].ranks.items():
            by_symbol.setdefault(symbol, []).append(rank)
    consensus = {s: math.fsum(v) / len(v) for s, v in by_symbol.items() if len(v) >= 2}
    consensus_order = sorted(consensus, key=lambda s: (-consensus[s], s))
    consensus_top_n = min(20, len(consensus_order))
    consensus_top = frozenset(consensus_order[:consensus_top_n])
    consensus_overlaps = [
        len(current.signals[sid].top & consensus_top) / len(current.signals[sid].top)
        for sid in sids if current.signals[sid].top
    ]
    counts = {s: 0 for s in by_symbol}
    total_top_slots = 0
    for sid in sids:
        for symbol in current.signals[sid].top:
            counts[symbol] += 1
            total_top_slots += 1
    hhi = math.fsum((count / total_top_slots) ** 2 for count in counts.values()) if total_top_slots else None
    n_names = len(counts)
    hhi_normalized = None
    if hhi is not None and n_names > 1:
        hhi_normalized = (hhi - 1.0 / n_names) / (1.0 - 1.0 / n_names)
    top_jaccards = []
    for i, left in enumerate(sids):
        for right in sids[i + 1:]:
            a, b = current.signals[left].top, current.signals[right].top
            union = len(a | b)
            if union:
                top_jaccards.append(len(a & b) / union)

    turnover_rows: list[dict] = []
    if previous is not None:
        for sid in observed_sids:
            if sid not in sids:
                turnover_rows.append({"sid": sid, "turnover": None, "rank_autocorrelation": None,
                                      "reason": "constant_cross_section"})
                continue
            if sid not in previous.signals or previous.signals[sid].n_distinct < 2:
                turnover_rows.append({"sid": sid, "turnover": None, "rank_autocorrelation": None,
                                      "reason": "previous_signal_not_selectable"})
                continue
            cur, prev = current.signals[sid], previous.signals[sid]
            denominator = max(len(cur.top), len(prev.top))
            turnover = 1.0 - len(cur.top & prev.top) / denominator if denominator else None
            rho, n_common = pairwise_spearman(cur.scores, prev.scores, min_common=min_common)
            turnover_rows.append({"sid": sid, "turnover": turnover,
                                  "rank_autocorrelation": rho, "n_common": n_common})
    turnovers = [r["turnover"] for r in turnover_rows if r["turnover"] is not None]
    autocorrs = [r["rank_autocorrelation"] for r in turnover_rows if r["rank_autocorrelation"] is not None]
    result = {
        "schema_version": SCHEMA_VERSION,
        "asof": current.asof,
        "previous_asof": previous.asof if previous else None,
        "scope": "diagnostic_only_no_forward_labels",
        "min_common_names_for_pair": min_common,
        "n_input_signals": current.n_input,
        "n_observed_signals": len(observed_sids),
        "n_rankable_signals": len(sids),
        "constant_signals": constant_sids,
        "n_excluded_signals": len(current.excluded),
        "excluded_signals": list(current.excluded),
        "coverage_by_signal": {
            sid: {"n_input": current.signals[sid].n_input, "n_used_stocks": current.signals[sid].n_used,
                  "n_distinct": current.signals[sid].n_distinct,
                  "n_nonfinite_or_nonnumeric": current.signals[sid].n_nonfinite,
                  "n_excluded_index_symbols": current.signals[sid].n_excluded_symbols,
                  "top_n": len(current.signals[sid].top) if sid in sids else None} for sid in observed_sids
        },
        "n_signal_pairs": len(pair_rows),
        "n_insufficient_pairs": insufficient_pairs,
        "mean_pair_spearman": mean_rho,
        "median_pair_spearman": statistics.median(rhos) if rhos else None,
        "mean_abs_pair_spearman": _mean(abs(x) for x in rhos),
        "rank_disagreement_one_minus_mean_rho": 1.0 - mean_rho if mean_rho is not None else None,
        **spectral,
        "complete_submatrix_spectral": complete_spectral,
        "n_consensus_names": len(consensus),
        "mean_top20_overlap_with_consensus": _mean(consensus_overlaps),
        "mean_pair_top20_jaccard": _mean(top_jaccards),
        "top_selection_hhi": hhi,
        "top_selection_hhi_normalized": hhi_normalized,
        "mean_top_turnover": _mean(turnovers),
        "median_rank_autocorrelation": statistics.median(autocorrs) if autocorrs else None,
        "n_turnover_pairs": len(turnovers),
        "turnover_by_signal": turnover_rows,
        "pair_spearman": pair_rows,
    }
    return result
