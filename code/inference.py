"""P1 的可复算统计原语：Spearman、块自助区间与零假设块置换。

块自助用于估计抽样分布/区间，不直接把 P_boot(rho*<=0) 称作零假设 p。
块置换使用「整块循环平移 k，y 保持不动」，破坏配对同时保留各自序列结构。
"""
from __future__ import annotations

import math
import random
from typing import Sequence

from .panel import average_ranks, pearson


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("Spearman 需要等长至少 2 个观测")
    if any(not math.isfinite(float(v)) for v in list(x) + list(y)):
        raise ValueError("Spearman 输入含非有限值")
    rx = average_ranks({str(i): float(v) for i, v in enumerate(x)})
    ry = average_ranks({str(i): float(v) for i, v in enumerate(y)})
    keys = sorted(rx, key=int)
    return pearson([rx[k] for k in keys], [ry[k] for k in keys])


def _blocks(n: int, block_length: int) -> list[list[int]]:
    if not 1 <= block_length <= n:
        raise ValueError("block_length 必须在 [1,n]")
    return [list(range(start, min(start + block_length, n))) for start in range(0, n, block_length)]


def block_bootstrap_spearman(
    x: Sequence[float], y: Sequence[float], *, block_length: int = 5,
    replicates: int = 2000, seed: int = 20270104,
) -> dict:
    """成对同步抽日期块，报告 observed 与 percentile CI；尾比例不叫零假设 p。"""
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("x/y 必须等长至少 2")
    if replicates < 1:
        raise ValueError("replicates 必须为正")
    observed = spearman(x, y)
    rng = random.Random(seed)
    blocks = _blocks(len(x), block_length)
    samples = []
    for _ in range(replicates):
        indices = [i for block in rng.choices(blocks, k=len(blocks)) for i in block][:len(x)]
        rho = spearman([x[i] for i in indices], [y[i] for i in indices])
        if rho is not None:
            samples.append(rho)
    samples.sort()
    if not samples:
        raise ValueError("所有 bootstrap 复本的 Spearman 均未定义（输入可能全常数）")
    # 固定近邻秩分位定义，避免依赖第三方 quantile 口径。
    def quantile_nearest(q: float) -> float:
        pos = q * (len(samples) - 1)
        lo, hi = math.floor(pos), math.ceil(pos)
        return samples[lo] + (samples[hi] - samples[lo]) * (pos - lo)
    return {
        "method": "paired_nonoverlapping_block_bootstrap",
        "n": len(x), "block_length": block_length, "replicates_requested": replicates,
        "replicates_valid": len(samples), "seed": seed, "observed": observed,
        "percentile_ci_95": [quantile_nearest(0.025), quantile_nearest(0.975)],
        "bootstrap_tail_fraction_le_zero": sum(r <= 0 for r in samples) / len(samples),
        "p_value": None,
        "warning": "bootstrap_tail_fraction_le_zero 是自助分布读数，不是零假设 p 值",
    }


def circular_block_shift_null(
    x: Sequence[float], y: Sequence[float], statistic, *,
    block_length: int = 5, replicates: int = 10000, seed: int = 20270104,
) -> dict:
    """整块循环平移 x 的零假设近似；固定 y，重算 statistic(x_shift,y)。

    随机起点取 block 边界，位移是 block_length 的倍数。n 不是块长整数倍时
    末块不完整，报 n_shifts 并不声称覆盖全部时间依赖。+1 校正避免 p=0。
    """
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("x/y 必须等长至少 2")
    if not 1 <= block_length <= len(x) or replicates < 1:
        raise ValueError("block_length/replicates 非法")
    observed = statistic(list(x), list(y))
    if observed is None or not math.isfinite(observed):
        raise ValueError("原始统计量未定义")
    starts = list(range(0, len(x), block_length))
    rng = random.Random(seed)
    null = []
    for _ in range(replicates):
        start = rng.choice(starts)
        indices = [(start + j) % len(x) for j in range(len(x))]
        value = statistic([x[i] for i in indices], list(y))
        if value is not None and math.isfinite(value):
            null.append(value)
    if not null:
        raise ValueError("所有零分布复本统计量均未定义")
    return {"observed": observed, "null": null, "n": len(x),
            "block_length": block_length, "n_shift_origins": len(starts),
            "replicates_valid": len(null), "seed": seed}


def upper_tail_p(null_result: dict) -> float:
    observed, null = null_result["observed"], null_result["null"]
    return (1 + sum(v >= observed for v in null)) / (1 + len(null))


def lower_tail_p(null_result: dict) -> float:
    observed, null = null_result["observed"], null_result["null"]
    return (1 + sum(v <= observed for v in null)) / (1 + len(null))


def low_k_mean_difference(k: Sequence[float], y: Sequence[float], threshold: float) -> tuple[float | None, int, int]:
    """threshold 必须来自事前 calibration；不得在此函数内看正式段中位数。"""
    if len(k) != len(y) or not k:
        raise ValueError("k/y 必须等长非空")
    if not math.isfinite(threshold):
        raise ValueError("threshold 非法")
    low = [float(v) for value, v in zip(k, y) if value <= threshold]
    high = [float(v) for value, v in zip(k, y) if value > threshold]
    if not low or not high:
        return None, len(low), len(high)
    return math.fsum(low) / len(low) - math.fsum(high) / len(high), len(low), len(high)


def exact_circular_shift_null(x: Sequence[float], y: Sequence[float], statistic) -> dict:
    """穷举全部 n 个循环平移的精确零假设枚举（确定性，无随机抽样）。

    与 circular_block_shift_null 的区别：起点取 0..n-1 全部 n 个位置，而不是只取块边界
    {0, L, 2L, ...}。后者在 n=40, L=5 时只有 8 个不同平移，p 的理论下限约 0.126，
    使 p<=0.05 的判据永远无法达成（见 code/p1_null_audit.py）。

    注意（reachable floor）：null 列表包含 s=0 的恒等平移，其统计量恒等于 observed，
    所以 #{null >= obs} 至少为 1；配合 upper_tail_p/lower_tail_p 的 +1 校正，
    p 的可达最小值 = (1+1)/(1+n) = 2/(n+1)，n=40 时 0.0488（不是 1/(n+1)）。
    这等价于一个名义 5% 下的保守检验（实际水平≈1/n=0.025）：
    p1<=0.05 仅当 observed 严格大于其余 n-1 个平移值；并列最大则 p=3/(n+1)=0.0732。
    """
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("x/y 必须等长至少 2")
    observed = statistic(list(x), list(y))
    if observed is None or not math.isfinite(observed):
        raise ValueError("原始统计量未定义")
    n = len(x)
    null = []
    for start in range(n):
        indices = [(start + j) % n for j in range(n)]
        value = statistic([x[i] for i in indices], list(y))
        if value is not None and math.isfinite(value):
            null.append(value)
    if not null:
        raise ValueError("所有零分布复本统计量均未定义")
    return {"observed": observed, "null": null, "n": n,
            "method": "exact_circular_shift_all_origins",
            "n_shift_origins": n, "distinct_null_values": len({round(v, 12) for v in null}),
            "identity_shift_included": True,
            "p_floor": 2.0 / (n + 1)}
