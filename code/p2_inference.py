"""P2 首读统计原语：配对日差、重叠 horizon 的分层与块自助。

这里只处理已经成熟的评分，不构造决策、不选规则。默认 REPORT_ONLY：
bootstrap 区间不是零假设 p，也不用于 PASS/FAIL；均值差不输出无信息的循环平移 p。
"""
from __future__ import annotations

import math
import random
from statistics import median
from typing import Mapping, Sequence


N_FIRST = 100
HORIZON = 5
BLOCK_LENGTH = 5
BOOTSTRAP_REPLICATES = 2000
SEED = 20270104


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} 非有限数")
    return float(value)


def main_window(forward_asofs: Sequence[str], *, n: int = N_FIRST) -> dict:
    """从最早 n 个有效前向决策固定主窗口；资格只看决策文件，不看评分/收益。

    主窗口必须由「最早 n 个 kind=forward 决策」确定，而不是由「已有评分文件」确定：
    若第 1 个决策的 h=5 标签尚未成熟而第 2..n+1 个已有评分，也必须是 PENDING，
    不得顺延窗口读完 100 个评分。窗口固定前不得读取任何收益字段。
    """
    asofs = list(forward_asofs)
    if any(not isinstance(a, str) or len(a) != 10 for a in asofs):
        raise ValueError("P2 决策 asof 必须为 YYYY-MM-DD")
    if len(set(asofs)) != len(asofs):
        raise ValueError("P2 决策 asof 必须唯一")
    ordered = sorted(asofs)
    if len(ordered) < n:
        return {"n_forward_decisions": len(ordered), "fixed": False, "window_asofs": None}
    return {"n_forward_decisions": len(ordered), "fixed": True,
            "window_asofs": ordered[:n], "n_extra_decisions": len(ordered) - n}


def ordered_rows(rows: Sequence[Mapping], *, min_n: int = N_FIRST) -> list[Mapping]:
    """主读只取严格排序、asof 唯一、四条收益齐全的成熟 forward 行。"""
    if len(rows) < min_n:
        raise ValueError(f"有效评分不足：{len(rows)} < {min_n}")
    ordered = sorted(rows, key=lambda row: row["asof"])
    asofs = [row["asof"] for row in ordered]
    if len(set(asofs)) != len(asofs) or asofs != sorted(asofs):
        raise ValueError("P2 评分 asof 必须唯一且可严格排序")
    for row in ordered:
        if row.get("kind") != "forward" or not row.get("mature"):
            raise ValueError("dry_run/未成熟评分不得进入 P2 主读")
        if row.get("horizon") != HORIZON:
            raise ValueError("P2 主读只接受 h=5")
        for arm in ("A0", "A", "B", "C"):
            value = row.get(arm, {}).get("ex_return")
            _finite(value, f"{row['asof']}:{arm}")
        a0, a, b, c = (float(row[arm]["ex_return"]) for arm in ("A0", "A", "B", "C"))
        if not (a0 <= b + 1e-15 and a <= b + 1e-15 and b <= c + 1e-15):
            raise ValueError(f"{row['asof']}: A0/A/B/C 嵌套审计失败")
    return ordered


def describe(values: Sequence[float]) -> dict:
    if not values:
        raise ValueError("描述统计输入为空")
    xs = [_finite(v, "statistic") for v in values]
    n = len(xs)
    mean = math.fsum(xs) / n
    variance = math.fsum((x - mean) ** 2 for x in xs) / (n - 1) if n > 1 else None
    return {"n": n, "mean": mean, "median": median(xs),
            "sample_sd": math.sqrt(variance) if variance is not None else None,
            "fraction_positive": sum(x > 0 for x in xs) / n,
            "min": min(xs), "max": max(xs)}


def nonoverlapping_strata(ordered: Sequence[Mapping], *, horizon: int = HORIZON) -> list[dict]:
    """按有效决策序号取 h 条不重叠子序列；不是额外样本，也不挑最好起点。"""
    if horizon != HORIZON:
        raise ValueError("P2 分层 horizon 固定为 5")
    out = []
    for offset in range(horizon):
        subset = list(ordered[offset::horizon])
        differences = [float(r["A"]["ex_return"]) - float(r["A0"]["ex_return"]) for r in subset]
        out.append({"offset": offset, "selection": "0-based decision index == offset (mod 5)",
                    "asof_first": subset[0]["asof"] if subset else None,
                    "asof_last": subset[-1]["asof"] if subset else None,
                    "A_minus_A0": describe(differences) if differences else None,
                    "n": len(subset), "independent_claim": False})
    return out


def block_bootstrap_mean(values: Sequence[float], *, block_length: int = BLOCK_LENGTH,
                         replicates: int = BOOTSTRAP_REPLICATES, seed: int = SEED) -> dict:
    """对单一配对差序列做非重叠块有放回抽样，报均值 percentile 区间。

    不再分别 bootstrap A 与 A0，避免破坏逐日配对。区间是依赖结构的近似描述；
    不把自助尾比例解释为零假设概率，也不作二元判据。
    """
    xs = [_finite(v, "paired difference") for v in values]
    n = len(xs)
    if n < 2 or not 1 <= block_length <= n or replicates < 1:
        raise ValueError("块 bootstrap 需 n>=2、1<=L<=n、replicates>=1")
    blocks = [list(range(start, min(start + block_length, n))) for start in range(0, n, block_length)]
    rng = random.Random(seed)
    means = []
    for _ in range(replicates):
        indices = [i for block in rng.choices(blocks, k=len(blocks)) for i in block][:n]
        means.append(math.fsum(xs[i] for i in indices) / n)
    means.sort()

    def quantile(q):
        pos = q * (len(means) - 1)
        lo, hi = math.floor(pos), math.ceil(pos)
        return means[lo] + (means[hi] - means[lo]) * (pos - lo)

    observed = math.fsum(xs) / n
    return {"method": "paired_nonoverlapping_block_bootstrap_mean",
            "n": n, "block_length": block_length, "replicates": replicates, "seed": seed,
            "observed_mean": observed, "percentile_ci_95": [quantile(.025), quantile(.975)],
            "bootstrap_tail_fraction_le_zero": sum(x <= 0 for x in means) / len(means),
            "p_value": None, "decision_use": "descriptive_interval_only",
            "warning": "tail fraction 是自助分布读数，不是零假设 p；h=5 重叠下区间仍属近似"}



def first_readout(rows: Sequence[Mapping], *, replicates: int = BOOTSTRAP_REPLICATES,
                  seed: int = SEED, run: bool = False) -> dict:
    """100 行以下/未 run 永不读收益；齐全后输出 REPORT_ONLY，不返回 PASS/FAIL。

    输入应为调用方按 `main_window`（最早100个 forward 决策）固定并取齐的100行评分；
    本函数再核对行数/成熟度/嵌套，不自行从更晚评分里补位，不滚动续读、不挑选窗口。
    """
    if len(rows) < N_FIRST:
        return {"schema": "p2-first-readout-v1", "status": "PENDING",
                "decision": "REPORT_ONLY_NOT_READY", "n_rows": len(rows), "n_required": N_FIRST,
                "run_requested": bool(run), "note": "不足100行；不访问任何收益值"}
    if not run:
        return {"schema": "p2-first-readout-v1", "status": "PENDING",
                "decision": "REPORT_ONLY_NOT_READY", "n_rows": len(rows), "n_required": N_FIRST,
                "run_requested": False, "note": "未显式--run；不访问任何收益值"}
    # 满100后若日常先积累了更多成熟文件，主样本仍由asof确定性固定为最早100个。
    # 先对全部输入做asof存在/唯一审计：不能用切片把重复坐标或缺失asof藏到100名之外。
    all_asofs = [row.get("asof") for row in rows]
    if any(not isinstance(asof, str) or len(asof) != 10 for asof in all_asofs) or len(set(all_asofs)) != len(all_asofs):
        raise ValueError("P2 主读全部评分的 asof 必须存在、YYYY-MM-DD、唯一")
    candidates = sorted(rows, key=lambda r: r["asof"])[:N_FIRST]
    # 缺收益的行不能被当作0；即便足100个文件，也保持PENDING，不算中间统计量。
    # 此步只探测字段是否存在/None，仍不读取其数值；成熟文件的正常路径随后统一校验。
    pending = [row.get("asof") for row in candidates
               if row.get("kind") != "forward" or not row.get("mature")
               or any(row.get(arm, {}).get("ex_return") is None for arm in ("A0", "A", "B", "C"))]
    if pending:
        return {"schema": "p2-first-readout-v1", "status": "PENDING",
                "decision": "REPORT_ONLY_NOT_READY", "n_rows": len(rows), "n_required": N_FIRST,
                "n_pending_or_invalid": len(pending), "pending_asofs": pending,
                "run_requested": True, "note": "100文件中仍有未成熟/无效评分；不计算中间收益统计"}
    rows100 = ordered_rows(candidates)
    differences = [float(r["A"]["ex_return"]) - float(r["A0"]["ex_return"]) for r in rows100]
    arm_stats = {arm: describe([float(r[arm]["ex_return"]) for r in rows100])
                 for arm in ("A0", "A", "B", "C")}
    gaps = {name: describe([float(r[left]["ex_return"]) - float(r[right]["ex_return"]) for r in rows100])
            for name, left, right in (("A_minus_A0", "A", "A0"), ("B_minus_A0", "B", "A0"),
                                      ("B_minus_A", "B", "A"), ("C_minus_B", "C", "B"))}
    return {
        "schema": "p2-first-readout-v1", "status": "READY", "decision": "REPORT_ONLY_NO_PASS_FAIL",
        "n": N_FIRST, "asof_first": rows100[0]["asof"], "asof_last": rows100[-1]["asof"],
        "horizon": HORIZON, "seed": seed,
        "arms": arm_stats, "paired_gaps": gaps,
        "nonoverlapping_strata": nonoverlapping_strata(rows100),
        "primary_interval": block_bootstrap_mean(differences, replicates=replicates, seed=seed),
        "oracle_warning": "B/C 为事后上界，含选择偏差；不是可交易收益或学习必要性的显著性证据",
        "scope": "描述 A 相对 A0 的前向配对差与 oracle 余量；不上线、不判负、不据此调参",
    }
