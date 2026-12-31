#!/usr/bin/env python3
"""A 臂候选「可观测元特征」v0：只用当日快照（data/snapshots/<asof>/runs + weights.json），点时无前视。

输出 data/diagnostics/a_features_<asof>.json。
特征（全部在 asof 收盘后可得）：
  pool_mean_abs_rho      全池两两 |rho| 均值（池共识度：越大 = 信号们越一致）
  pool_consensus_gap     池共识分（每只股票 = 各信号 z(rank) 均值）top20 均值 - bottom20 均值
  weights_hhi            weights.json 的权重 Herfindahl（Fixed Share 集中度；理论下限 1/47=0.0213）
  weights_top5           top5 权重之和
  cluster_sizes          |rho|>=0.8 连通分量的规模分布（>1 的团）
  cluster_intra_mean     有>1成员团内 |rho| 的均值
  cluster_cross_mean     团「共识分」两两 |rho| 均值（团间同向程度）
  day_turnover_mean      与上一日快照相比：1 - 各信号自身截面秩相关（均值）；无上一日=None
  day_top20_jaccard      与上一日相比：各信号 top20 的 Jaccard 均值；无上一日=None
"""
import json, os, sys, itertools, hashlib, datetime
LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from d_redundancy import avg_rank, pearson

SNAP = os.path.join(LAB, "data", "snapshots")
OUT = os.path.join(LAB, "data", "diagnostics")


def load(asof):
    d = os.path.join(SNAP, asof, "runs")
    if not os.path.isdir(d):
        d = os.path.join("/data/share/stock-live/state", "runs", asof)
    out = {}
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json"):
            x = json.load(open(os.path.join(d, fn)))
            if x.get("scores"):
                out[x["sid"]] = {k: float(v) for k, v in x["scores"].items() if k != "sh000300"}
    # 权重按 asof 取：快照 weights.json 的顶层 weights 可能是更晚日期的状态
    # （12-30 的快照在 12-31 settle 之后生成：顶层 asof=2026-12-31），逐日口径应取 history[date]
    wp = os.path.join(SNAP, asof, "weights.json")
    if not os.path.exists(wp):
        wp = "/data/share/stock-live/state/weights.json"
    w = None
    try:
        wj = json.load(open(wp))
        w = None
        for row in (wj.get("history") or []):
            if row.get("date") == asof:
                w = row.get("weights")
                break
        if w is None and wj.get("asof") == asof:
            w = wj.get("weights")
    except Exception:
        w = None
    return out, w


def rankmat(day):
    R = {}
    for s, sc in day.items():
        ks = sorted(sc)
        rr = avg_rank([sc[k] for k in ks])
        R[s] = {k: (r + 1) / (len(ks) + 1) for k, r in zip(ks, rr)}
    return R


def features(asof, prev=None):
    day, w = load(asof)
    sids = sorted(day)
    R = rankmat(day)
    # 池两两 |rho| 均值（用共有股票交集）
    rhos = []
    degenerate = set()
    for a, b in itertools.combinations(sids, 2):
        ks = sorted(set(day[a]) & set(day[b]))
        if len(ks) >= 30:
            r = pearson(avg_rank([day[a][k] for k in ks]), avg_rank([day[b][k] for k in ks]))
            if r != r:   # 零方差对（并列过多 / 全常数截面）→ 不算，只计数
                degenerate.add(a)
                continue
            rhos.append(abs(r))
    # 池共识分
    stocks = sorted({k for s in sids for k in day[s]})
    cons = []
    for k in stocks:
        v = [R[s][k] for s in sids if k in R[s]]
        if v:
            cons.append(sum(v) / len(v))
    cons.sort()
    top = cons[-20:]; bot = cons[:20]
    gap = sum(top) / len(top) - sum(bot) / len(bot)
    # 团簇
    n = len(sids)
    par = list(range(n))
    def f(x):
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    for i, j in itertools.combinations(range(n), 2):
        a, b = sids[i], sids[j]
        ks = sorted(set(day[a]) & set(day[b]))
        if len(ks) >= 30:
            r = pearson(avg_rank([day[a][k] for k in ks]), avg_rank([day[b][k] for k in ks]))
            if r == r and abs(r) >= 0.8:
                par[f(i)] = f(j)
    groups = {}
    for i in range(n):
        groups.setdefault(f(i), []).append(sids[i])
    clusters = sorted([g for g in groups.values() if len(g) > 1], key=len, reverse=True)
    intra = []
    for g in clusters:
        idx = [sids.index(s) for s in g]
        rr = []
        for a, b in itertools.combinations(idx, 2):
            ks = sorted(set(day[sids[a]]) & set(day[sids[b]]))
            if len(ks) >= 30:
                r2 = pearson(avg_rank([day[sids[a]][k] for k in ks]), avg_rank([day[sids[b]][k] for k in ks]))
                if r2 == r2:
                    rr.append(abs(r2))
        if rr:
            intra.append(sum(rr) / len(rr))
    clprof = []
    for g in clusters:
        prof = {}
        for k in stocks:
            v = [R[s][k] for s in g if k in R[s]]
            if v:
                prof[k] = sum(v) / len(v)
        clprof.append(prof)
    cross = []
    for a, b in itertools.combinations(range(len(clprof)), 2):
        ks = sorted(set(clprof[a]) & set(clprof[b]))
        if len(ks) >= 30:
            rc = pearson(avg_rank([clprof[a][k] for k in ks]), avg_rank([clprof[b][k] for k in ks]))
            if rc == rc:
                cross.append(abs(rc))
    # 权重
    whhi = wtop5 = None
    if w:
        ws = [v for v in w.values() if v is not None]
        tot = sum(ws)
        whhi = sum((x / tot) ** 2 for x in ws)
        wtop5 = sum(sorted(ws, reverse=True)[:5]) / tot
    # 跨日换手（需要 prev 有效日）
    turn = jac = None
    if prev:
        pd, _ = load(prev)
        ts = []
        js = []
        for s in sids:
            if s not in pd:
                continue
            ks = sorted(set(day[s]) & set(pd[s]))
            if len(ks) < 30:
                continue
            rs = pearson(avg_rank([day[s][k] for k in ks]), avg_rank([pd[s][k] for k in ks]))
            ts.append(1 - rs)
            t0 = set(sorted(ks, key=lambda k: -day[s][k])[:20])
            t1 = set(sorted(ks, key=lambda k: -pd[s][k])[:20])
            js.append(len(t0 & t1) / len(t0 | t1))
        turn = round(sum(ts) / len(ts), 4) if ts else None
        jac = round(sum(js) / len(js), 4) if js else None
    return {
        "asof": asof,
        "n_signals_scored": len(sids),
        "n_stocks": len(stocks),
        "pool_mean_abs_rho": round(sum(rhos) / len(rhos), 4) if rhos else None,
        "pairs_with_zero_variance": len(degenerate),
        "pool_consensus_gap": round(gap, 4),
        "weights_hhi": round(whhi, 4) if whhi is not None else None,
        "weights_top5": round(wtop5, 4) if wtop5 is not None else None,
        "cluster_sizes": [len(g) for g in clusters],
        "cluster_intra_mean": round(sum(intra) / len(intra), 4) if intra else None,
        "cluster_cross_mean": round(sum(cross) / len(cross), 4) if cross else None,
        "day_turnover_mean": turn,
        "day_top20_jaccard": jac,
        "prev_asof": prev,
        "note": "A 臂候选特征 v0；点时可得（只用快照）。无前向标签，不构成判据。",
    }


if __name__ == "__main__":
    asofs = sys.argv[1:] or ["2026-12-30", "2026-12-31"]
    os.makedirs(OUT, exist_ok=True)
    prev = None
    for a in asofs:
        r = features(a, prev)
        p = os.path.join(OUT, "a_features_%s.json" % a)
        json.dump(r, open(p, "w"), ensure_ascii=False, indent=1)
        sha = hashlib.sha256(open(p, "rb").read()).hexdigest()
        print(a, json.dumps({k: v for k, v in r.items() if k not in ("note", "prev_asof")}, ensure_ascii=False), sha[:12])
        prev = a
