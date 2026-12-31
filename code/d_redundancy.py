#!/usr/bin/env python3
"""D 臂 v0：池内可读性 / 去冗余诊断（纯标准库，无 numpy）。

用法：python3 code/d_redundancy.py [asof ...]
输出：data/diagnostics/d_redundancy_<asof>.json
口径：
  - 输入 = /data/share/stock-live/state/runs/<asof>/<sid>.json（只读）
  - 样本 = scores 中出现的、非 sh000300 的股票；取当日所有信号共有股票交集
  - 相关 = 横截面 Spearman 秩相关（平均秩处理并列）
  - 有效维度 = 相关矩阵特征值的参与比 PR = (Σλ)^2 / Σλ^2，也报 λ>1 个数（Kaiser）
  - 团簇 = 相关 >= 0.8 的连通分量（并查集），报每簇大小和内部平均相关
性质：诊断用，不含前向标签，不构成正式判据。
"""
import json, sys, os, math, hashlib, datetime

ROOT = "/data/share/stock-live/state"
SNAP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "snapshots")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "diagnostics")


def avg_rank(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(a, b):
    n = len(a)
    ma = sum(a) / n
    mb = sum(b) / n
    sxx = syy = sxy = 0.0
    for x, y in zip(a, b):
        dx, dy = x - ma, y - mb
        sxx += dx * dx
        syy += dy * dy
        sxy += dx * dy
    if sxx <= 0 or syy <= 0:
        return float("nan")
    return sxy / math.sqrt(sxx * syy)


def spearman(a, b):
    return pearson(avg_rank(a), avg_rank(b))


def jacobi_eig(A, iters=200):
    """对称矩阵特征值（Jacobi），返回降序特征值列表。"""
    n = len(A)
    M = [row[:] for row in A]
    for _ in range(iters):
        # 找最大非对角元
        p = q = 0
        mx = 0.0
        for i in range(n):
            for j in range(i + 1, n):
                if abs(M[i][j]) > mx:
                    mx = abs(M[i][j]); p, q = i, j
        if mx < 1e-12:
            break
        app, aqq, apq = M[p][p], M[q][q], M[p][q]
        theta = 0.5 * math.atan2(2 * apq, aqq - app)
        c, s = math.cos(theta), math.sin(theta)
        for k in range(n):
            if k != p and k != q:
                mkp, mkq = M[k][p], M[k][q]
                M[k][p] = M[p][k] = c * mkp - s * mkq
                M[k][q] = M[q][k] = s * mkp + c * mkq
        M[p][p] = c * c * app - 2 * s * c * apq + s * s * aqq
        M[q][q] = s * s * app + 2 * s * c * apq + c * c * aqq
        M[p][q] = M[q][p] = 0.0
    return sorted((M[i][i] for i in range(n)), reverse=True)


def load_day(asof):
    # 快照优先（元尺不可变快照，manifest.sha256 为完整性依据）；无快照则回落到只读源
    d = os.path.join(SNAP, asof, "runs")
    if not os.path.isdir(d):
        d = os.path.join(ROOT, "runs", asof)
    out = {}
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        x = json.load(open(os.path.join(d, fn)))
        if not x.get("ok"):
            continue
        out[x["sid"]] = x["scores"]
    return out


def analyze(asof):
    day = load_day(asof)
    # 剔除空分数信号（记录数据质量事实）
    empty = sorted(s for s in day if not day[s])
    sids = sorted(s for s in day if day[s])
    n = len(sids)
    vecs_all = {s: {k: float(v) for k, v in day[s].items() if k != "sh000300"} for s in sids}
    C = [[0.0] * n for _ in range(n)]
    npairs = {}
    for i, a in enumerate(sids):
        C[i][i] = 1.0
        for j in range(i + 1, n):
            b = sids[j]
            keys = sorted(set(vecs_all[a]) & set(vecs_all[b]))
            npairs["%s|%s" % (a, b)] = len(keys)
            if len(keys) < 30:
                C[i][j] = C[j][i] = float("nan")
                continue
            va = [vecs_all[a][k] for k in keys]
            vb = [vecs_all[b][k] for k in keys]
            C[i][j] = C[j][i] = pearson(avg_rank(va), avg_rank(vb))
    off = [abs(C[i][j]) for i in range(n) for j in range(i + 1, n) if C[i][j] == C[i][j]]
    off.sort()
    k = len(off)
    q = lambda p: off[min(k - 1, int(p * k))]
    # 特征值：NaN 视作 0（不完整对），对角 1
    Cm = [[0.0 if v != v else v for v in row] for row in C]
    eig = jacobi_eig(Cm)
    tot = sum(eig)
    pr = tot * tot / sum(e * e for e in eig)
    def clusters(thr):
        par = list(range(n))
        def f(x):
            while par[x] != x:
                par[x] = par[par[x]]; x = par[x]
            return x
        for i in range(n):
            for j in range(i + 1, n):
                v = C[i][j]
                if v == v and abs(v) >= thr:
                    par[f(i)] = f(j)
        g = {}
        for i, s in enumerate(sids):
            g.setdefault(f(i), []).append(s)
        return sorted(g.values(), key=len, reverse=True)
    cl8 = clusters(0.8)
    cl9 = clusters(0.9)
    nn = {}
    for i, s in enumerate(sids):
        cand = [(abs(C[i][j]), sids[j]) for j in range(n) if j != i and C[i][j] == C[i][j]]
        best = max(cand) if cand else (float("nan"), "")
        nn[s] = {"nn": best[1], "abs_rho": round(best[0], 4)}
    res = {
        "asof": asof,
        "n_signals": n,
        "empty_signals": empty,
        "n_stocks_union": len(set().union(*[set(v) for v in vecs_all.values()])),
        "sids": sids,
        "pair_n_quantiles": sorted(npairs.values())[len(npairs)//10],
        "pair_n_min": min(npairs.values() or [0]),
        "abs_rho_quantiles": {"p10": round(q(0.10),4), "p25": round(q(0.25),4), "p50": round(q(0.50),4), "p75": round(q(0.75),4), "p90": round(q(0.90),4), "p95": round(q(0.95),4), "max": round(off[-1],4)},
        "abs_rho_gt": {str(t): sum(1 for v in off if v >= t) for t in (0.5, 0.7, 0.8, 0.9, 0.95, 0.99)},
        "eigenvalues_desc_top20": [round(e, 4) for e in eig[:20]],
        "participation_ratio": round(pr, 3),
        "n_eig_gt1": sum(1 for e in eig if e > 1.0),
        "n_eig_gt2": sum(1 for e in eig if e > 2.0),
        "clusters_abs0.8": [c for c in cl8],
        "clusters_abs0.9": [c for c in cl9],
        "nearest_neighbor": nn,
        "corr_matrix": [[None if v != v else round(v, 4) for v in row] for row in C],
    }
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "d_redundancy_%s.json" % asof)
    with open(p, "w") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    sha = hashlib.sha256(open(p, "rb").read()).hexdigest()
    print(asof, "n_sig", n, "empty", empty, "n_stk_union", res["n_stocks_union"],
          "PR", round(pr, 2), "eig>1", res["n_eig_gt1"], "eig>2", res["n_eig_gt2"],
          "|rho|p50", q(0.5), "p90", q(0.9), "max", off[-1],
          "cl8 sizes", [len(c) for c in cl8][:12], "sha", sha[:12])
    for t, cnt in res["abs_rho_gt"].items():
        print("  |rho|>=%s: %d pairs" % (t, cnt))
    return res


if __name__ == "__main__":
    asofs = sys.argv[1:] or ["2026-12-30", "2026-12-31"]
    for a in asofs:
        analyze(a)
