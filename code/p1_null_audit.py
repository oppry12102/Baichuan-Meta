#!/usr/bin/env python3
"""P1 零分布分辨率审计（元尺 b823，2026-12-31T13:25Z）。

复现当前冻结候选 `code/p1_protocol.py::adjudicate_formal` 的零分布：
`inference.circular_block_shift_null` 的起点只取块边界 {0,L,2L,...}，
N=40,L=5 时只有 8 个不同平移 → 零分布只有 8 个不同取值 →
p 的理论下限 = (1 + B/8) / (1 + B) ≈ 0.1257（B=10000）。
P1 通过线要求 p1<=0.05 且 p2<=0.10 → 永远不可能通过。

本脚本只做审计与对照，不改 p1_protocol.py；建议改为「对全部 n 个循环平移精确枚举」
（无随机抽样、p 下限 1/(n+1)=0.0244），并给出 5% 临界 rho 的模拟量级。
"""
import random, statistics, sys

sys.path.insert(0, __file__.rsplit("/code/", 1)[0])
from code.inference import circular_block_shift_null, upper_tail_p, lower_tail_p, spearman, low_k_mean_difference


def exact_circular_null(k, y, statistic):
    n = len(k)
    obs = statistic(list(k), list(y))
    null = [statistic([k[(s + j) % n] for j in range(n)], list(y)) for s in range(n)]
    return obs, null


def audit(n=40, block_length=5, replicates=10000, seed=20270104):
    rng = random.Random(7)
    k = [i / (n - 1) for i in range(n)]
    y = [v + 0.001 * rng.gauss(0, 1) for v in k]     # 完全单调的强信号
    cur = circular_block_shift_null(k, y, spearman, block_length=block_length,
                                    replicates=replicates, seed=seed)
    p_cur = upper_tail_p(cur)
    obs, null = exact_circular_null(k, y, spearman)
    p_exact = (1 + sum(v >= obs for v in null)) / (1 + n)
    def stat(a, b):
        return low_k_mean_difference(a, b, 0.5)[0]
    cur2 = circular_block_shift_null(k, y, stat, block_length=block_length,
                                     replicates=replicates, seed=seed)
    p2_cur = lower_tail_p(cur2)
    obs2, null2 = exact_circular_null(k, y, stat)
    p2_exact = (1 + sum(v <= obs2 for v in null2)) / (1 + n)
    return {
        "n": n, "block_length": block_length, "n_shift_origins": cur["n_shift_origins"],
        "distinct_null_values_current": len({round(v, 12) for v in cur["null"]}),
        "p_current_M1": p_cur, "p_current_floor": (1 + replicates // cur["n_shift_origins"]) / (1 + replicates),
        "p_exact_all_origins_M1": p_exact, "distinct_origins_exact": n,
        "rho_observed": obs,
        "p_current_M2": p2_cur, "p_exact_all_origins_M2": p2_exact,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(audit(), ensure_ascii=False, indent=1))
