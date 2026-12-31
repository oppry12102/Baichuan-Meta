#!/usr/bin/env python3
"""影子组合 v0（格式冻结用）：从当日快照算「可观测元特征」+ 写出 data/shadow/<asof>.json。

性质：**2026-12-30/31 这两天的输出是 dry_run（格式演练）**——当天没有可评分的影子决策，
不是前向样本。自 2027-01-04 起每个交易日 15:30 后（settle 完成）跑同一脚本，kind=forward。
用法：python3 code/shadow_v0.py <asof> [--kind dry_run|forward]
"""
import json, os, sys, hashlib, datetime

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from d_redundancy import load_day, avg_rank, pearson

SHADOW_DIR = os.path.join(LAB, "data", "shadow")
VERSION = "shadow-v0.1"


def zscores(xs):
    n = len(xs)
    m = sum(xs) / n
    sd = (sum((x - m) ** 2 for x in xs) / max(1, n - 1)) ** 0.5
    return [(x - m) / sd if sd > 0 else 0.0 for x in xs]


def main():
    asof = sys.argv[1]
    kind = "dry_run"
    if "--kind" in sys.argv:
        kind = sys.argv[sys.argv.index("--kind") + 1]
    day = load_day(asof)
    sids = sorted(s for s in day if day[s])
    stocks = sorted({k for s in sids for k in day[s] if k != "sh000300"})
    # 1) 团簇（|rho|>=0.8 连通分量），用当日快照算
    vec = {s: {k: float(v) for k, v in day[s].items() if k != "sh000300"} for s in sids}
    n = len(sids)
    cond = [avg_rank([vec[s].get(k, float("nan")) if k in vec[s] else float("nan") for k in stocks]) for s in sids]
    # 只用共有点算 rho 太慢：逐对
    import itertools
    C = {}
    for i, j in itertools.combinations(range(n), 2):
        a, b = sids[i], sids[j]
        ks = sorted(set(vec[a]) & set(vec[b]))
        if len(ks) < 30:
            continue
        C[(i, j)] = pearson(avg_rank([vec[a][k] for k in ks]), avg_rank([vec[b][k] for k in ks]))
    par = list(range(n))
    def f(x):
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    for (i, j), r in C.items():
        if abs(r) >= 0.8:
            par[f(i)] = f(j)
    groups = {}
    for i in range(n):
        groups.setdefault(f(i), []).append(sids[i])
    clusters = sorted(groups.values(), key=lambda g: -len(g))
    # 2) 元特征（点时可得）
    # 2a) 团簇内共识：团内对的 |rho| 均值（>1 成员的团）
    intra = []
    for g in clusters:
        idx = [sids.index(s) for s in g]
        rr = [abs(C[(min(a, b), max(a, b))]) for a, b in itertools.combinations(idx, 2) if (min(a, b), max(a, b)) in C]
        if rr:
            intra.append({"n": len(g), "mean_abs_rho": round(sum(rr) / len(rr), 4), "members": g})
    # 2b) 团簇间分歧：每个团做的「共识分数」= 团内成员 zrank 平均；团间两两 Spearman 的均值
    #     (低 = 团之间分歧大)
    rank_of = {}
    for s in sids:
        ks = sorted(vec[s])
        r = avg_rank([vec[s][k] for k in ks])
        rank_of[s] = {k: (rr + 1) / (len(ks) + 1) for k, rr in zip(ks, r)}
    clprof = []
    for g in clusters:
        prof = {}
        for k in stocks:
            vals = [rank_of[s][k] for s in g if k in rank_of[s]]
            if vals:
                prof[k] = sum(vals) / len(vals)
        clprof.append(prof)
    cross = []
    for a, b in itertools.combinations(range(len(clprof)), 2):
        ks = sorted(set(clprof[a]) & set(clprof[b]))
        if len(ks) >= 30:
            cross.append(abs(pearson(avg_rank([clprof[a][k] for k in ks]), avg_rank([clprof[b][k] for k in ks]))))
    # 2c) 头部集中度：全池「共识分」= 所有信号 z(rank) 的均值的高 20 只占的份额（Herfindahl of top20 weights）
    agg = {}
    for k in stocks:
        vals = [rank_of[s][k] for s in sids if k in rank_of[s]]
        agg[k] = sum(vals) / len(vals) if vals else 0.0
    top20 = sorted(agg, key=lambda k: -agg[k])[:20]
    hhi = sum((1.0 / 20) ** 2 for _ in top20)
    feats = {
        "n_signals_scored": len(sids),
        "n_stocks": len(stocks),
        "clusters": [{"members": g, "size": len(g)} for g in clusters if len(g) > 1],
        "cluster_intra_consensus": intra,
        "cluster_cross_dispersion": round(sum(cross) / len(cross), 4) if cross else None,
        "consensus_top20_hhi": round(hhi, 4),
    }
    # 3) 决策：v0 还没有被预注册的规则 → 输出恒等（k=1.0，等权 47 个信号，作为对照基线）
    decision = {
        "mode": "identity_baseline",
        "k": 1.0,
        "signal_weights": {s: round(1.0 / len(sids), 6) for s in sids},
        "rationale": "shadow v0 尚无预注册规则：输出恒等基线（k=1.0, 等权）。等 P1/P2 预注册冻结后再换 mode。",
    }
    out = {"asof": asof, "version": VERSION, "kind": kind,
           "created_at_utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
           "features": feats, "decision": decision,
           "source": {"script": "code/shadow_v0.py",
                      "script_sha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest(),
                      "data": "data/snapshots/%s/ (manifest.sha256)" % asof}}
    os.makedirs(SHADOW_DIR, exist_ok=True)
    p = os.path.join(SHADOW_DIR, asof + ".json")
    b = json.dumps(out, ensure_ascii=False, indent=1).encode()
    with open(p, "wb") as fh:
        fh.write(b)
    sha = hashlib.sha256(b).hexdigest()
    with open(os.path.join(SHADOW_DIR, "SHA256SUMS"), "a") as fh:
        fh.write("%s  %s.json\n" % (sha, asof))
    print(asof, kind, "n_sig", len(sids), "clusters", [len(g) for g in clusters if len(g) > 1],
          "intra_rho", [c["mean_abs_rho"] for c in intra], "cross", feats["cluster_cross_dispersion"],
          "sha", sha[:12], "->", p)


if __name__ == "__main__":
    main()
