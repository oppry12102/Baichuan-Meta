#!/usr/bin/env python3
"""P1 功效声明的可复现模拟（元探 5c41，2026-12-31T13:40Z）。

背景：prereg §5 的「5% 临界 rho 中位约 0.42（10–90 分位 0.28–0.60）」是在
b823 审计的**约枚举**口径下算的；be32 在 c2a4808 更正了实际实现的可达最小 p：
`exact_circular_shift_null` 的 null 列表含 s=0 恒等平移（统计量恒等于 observed），
配合 `upper_tail_p/lower_tail_p` 的 +1 校正 → p 可达最小值 2/(N+1)=0.0488，
即 `p1<=0.05` 要求 observed **严格大于其余 N−1 个平移值**。

本脚本只回答两个可复算的问题（不读任何真实标签，不是收益证据）：
  1) 实现口径下**零假设拒绝率**（名义 5%）；
  2) 实现口径下「临界 rho」的分位数与若干 true_rho 的**功效**。

生成模型（与 b823 p1_null_audit 同量级）：
  k  = AR(1) 潜在过程（φ 可调）取百分位秩 (0..1)，可选按 20/80 分位 clip 成 gating 系数；
  y  = 未来 h=5 日超额：`iid_overlap`(5 个 i.i.d. N(0,1) 之和，默认) / `iid` / `ar1`；
  零分布 = 穷举 k 的全部 N 个循环平移（s=0..N−1），固定 y，Spearman 单侧上尾；
  p_impl = (1 + #{s: rho_s >= obs})/(1+N)；p_alt = (1 + #{s>=1: rho_s >= obs})/(1+N−1)（对照，不含恒等）。
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys

LAB = __file__.rsplit("/code/", 1)[0]
if LAB not in sys.path:
    sys.path.insert(0, LAB)

from code.inference import spearman  # noqa: E402


def _ranks(v):
    n = len(v)
    order = sorted(range(n), key=lambda i: v[i])
    r = [0.0] * n
    for rank, i in enumerate(order):
        r[i] = rank / (n - 1)
    return r


def _quantile7(xs, q):
    xs = sorted(xs)
    pos = (len(xs) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def _make_pair(rng, n, h, phi_k, y_type, clipped, true_rho):
    x = [0.0]
    for _ in range(1, n):
        x.append(phi_k * x[-1] + rng.gauss(0, 1))
    k = _ranks(x)
    if clipped:
        lo, hi = _quantile7(k, 0.20), _quantile7(k, 0.80)
        k = [min(1.0, max(0.0, (v - lo) / (hi - lo))) for v in k]
    if y_type == "iid_overlap":
        e = [rng.gauss(0, 1) for _ in range(n + h)]
        y = [math.fsum(e[i + 1:i + 1 + h]) for i in range(n)]
    elif y_type == "iid":
        y = [rng.gauss(0, 1) for _ in range(n)]
    elif y_type == "ar1":
        y = [0.0]
        for _ in range(1, n):
            y.append(0.92 * y[-1] + rng.gauss(0, 1))
    else:
        raise ValueError(y_type)
    if true_rho:
        ry = _ranks(y)
        y = _ranks([true_rho * k[i] + (1 - true_rho) * ry[i] for i in range(n)])
    return k, y


def run(n=40, h=5, phi_k=0.92, y_type="iid_overlap", clipped=False,
        true_rho=0.0, replicates=2000, seed=20270104):
    rng = random.Random(seed)
    crit_impl, crit_alt, rej_impl, rej_alt = [], [], 0, 0
    for _ in range(replicates):
        k, y = _make_pair(rng, n, h, phi_k, y_type, clipped, true_rho)
        obs = spearman(k, y)
        nulls = sorted(spearman([k[(s + j) % n] for j in range(n)], y)
                       for s in range(1, n))      # 39 个非恒等平移
        crit_impl.append(nulls[-1])             # 实现：obs 须严格大于全部非恒等平移
        crit_alt.append(nulls[-2])
        if (2 + sum(v >= obs for v in nulls)) / (1 + n) <= 0.05:
            rej_impl += 1
        if (1 + sum(v >= obs for v in nulls)) / n <= 0.05:
            rej_alt += 1
    crit_impl.sort(); crit_alt.sort()
    return {"n": n, "h": h, "phi_k": phi_k, "y_type": y_type, "clipped_k": clipped,
            "true_rho": true_rho, "replicates": replicates, "seed": seed,
            "reject_p_impl_le_0.05": rej_impl / replicates,
            "reject_p_alt_le_0.05": rej_alt / replicates,
            "crit_rho_impl_p10_p50_p90": [round(_quantile7(crit_impl, p), 3)
                                          for p in (0.10, 0.50, 0.90)],
            "crit_rho_alt_p10_p50_p90": [round(_quantile7(crit_alt, p), 3)
                                         for p in (0.10, 0.50, 0.90)]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replicates", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20270104)
    args = ap.parse_args()
    out = {
        "design": "k=AR(1) phi_k 潜在过程百分位秩；y=5 日重叠 i.i.d. 正态和（默认）；"
                  "零分布=穷举 N 个循环平移 k（含 s=0 恒等）；Spearman 单侧上尾 +1",
        "note": "只是功效/校准模拟，不是收益证据；p_impl=实现口径 (1+#{null>=obs})/(1+N)，"
                "p_alt=对照 (1+#{s>=1>=obs})/N",
    }
    out["null_default"] = run(replicates=args.replicates, seed=args.seed)
    out["null_clipped"] = run(replicates=args.replicates, seed=args.seed, clipped=True)
    for y_type in ("iid", "ar1"):
        out[f"null_y_{y_type}"] = run(replicates=args.replicates // 2, seed=args.seed,
                                      y_type=y_type)
    for tr in (0.4, 0.5, 0.6):
        out[f"power_true_rho_{tr}"] = run(replicates=max(400, args.replicates // 4),
                                          seed=args.seed, true_rho=tr)
    print(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
