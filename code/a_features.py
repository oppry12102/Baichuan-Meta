#!/usr/bin/env python3
"""A 臂可观测元特征；P1 主特征唯一实现见 code/p1_protocol.py。

P1 主特征 = 正相关连通的全体分量（含单例）共识截面之间的有符号
Spearman 均值。旧多成员团 |rho| 均值不再是任何前向决策的输入。
其余字段仅作 D/A 诊断，不进入 P1 裁决。
"""
import datetime
import hashlib
import itertools
import json
import os
import sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code.d_redundancy import avg_rank, pearson
from code.p1_protocol import positive_component_feature

SNAP = os.path.join(LAB, "data", "snapshots")
OUT = os.path.join(LAB, "data", "diagnostics")


def load(asof, snap_root=None):
    root = snap_root or SNAP
    d = os.path.join(root, asof, "runs")
    if not os.path.isdir(d):
        if snap_root is not None:
            raise FileNotFoundError(f"{d}: 指定快照根下无 runs，不回落到 live state")
        d = os.path.join("/data/share/stock-live/state", "runs", asof)
    out = {}
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json"):
            with open(os.path.join(d, fn)) as f:
                x = json.load(f)
            if x.get("ok") and x.get("scores"):
                out[x["sid"]] = {k: float(v) for k, v in x["scores"].items()
                                 if k != "sh000300" and isinstance(v, (int, float))
                                 and not isinstance(v, bool)}
    wp = os.path.join(root, asof, "weights.json")
    if not os.path.exists(wp):
        if snap_root is not None:
            wp = None
        else:
            wp = "/data/share/stock-live/state/weights.json"
    w = None
    try:
        with open(wp) as f:  # wp 为 None 时 TypeError → w=None（自定义快照根不回落到 live）
            wj = json.load(f)
        for row in wj.get("history") or []:
            if row.get("date") == asof:
                w = row.get("weights")
                break
        if w is None and wj.get("asof") == asof:
            w = wj.get("weights")
    except (OSError, ValueError, TypeError):
        w = None
    return out, w


def rankmat(day):
    R = {}
    for s, sc in day.items():
        ks = sorted(sc)
        rr = avg_rank([sc[k] for k in ks])
        R[s] = {k: (r + 1) / (len(ks) + 1) for k, r in zip(ks, rr)}
    return R


def features(asof, prev=None, snap_root=None):
    day, w = load(asof, snap_root)
    sids = sorted(day)
    R = rankmat(day)
    p1 = positive_component_feature(day, asof=asof)

    # 全池诊断：成对共同股票、成对重新排名；缺分不填 0。
    rhos = []
    degenerate_pairs = degenerate_signals = 0
    degenerate_sid_set = set()
    for a, b in itertools.combinations(sids, 2):
        ks = sorted(set(day[a]) & set(day[b]))
        if len(ks) >= 30:
            r = pearson(avg_rank([day[a][k] for k in ks]),
                        avg_rank([day[b][k] for k in ks]))
            if r != r:
                degenerate_pairs += 1
                degenerate_sid_set.update((a, b))
                continue
            rhos.append(abs(r))
    degenerate_signals = len(degenerate_sid_set)

    stocks = sorted({k for s in sids for k in day[s]})
    cons = []
    for k in stocks:
        v = [R[s][k] for s in sids if k in R[s]]
        if v:
            cons.append(sum(v) / len(v))
    cons.sort()
    top, bot = cons[-20:], cons[:20]
    gap = sum(top) / len(top) - sum(bot) / len(bot)

    whhi = wtop5 = None
    if w:
        ws = [v for v in w.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
        tot = sum(ws)
        if tot > 0:
            whhi = sum((x / tot) ** 2 for x in ws)
            wtop5 = sum(sorted(ws, reverse=True)[:5]) / tot

    turn = jac = None
    if prev:
        pd, _ = load(prev, snap_root)
        ts, js = [], []
        for s in sids:
            if s not in pd:
                continue
            ks = sorted(set(day[s]) & set(pd[s]))
            if len(ks) < 30:
                continue
            rs = pearson(avg_rank([day[s][k] for k in ks]),
                         avg_rank([pd[s][k] for k in ks]))
            if rs == rs:
                ts.append(1 - rs)
            t0 = set(sorted(ks, key=lambda k: (-day[s][k], k))[:20])
            t1 = set(sorted(ks, key=lambda k: (-pd[s][k], k))[:20])
            js.append(len(t0 & t1) / len(t0 | t1))
        turn = sum(ts) / len(ts) if ts else None
        jac = sum(js) / len(js) if js else None

    return {
        "asof": asof,
        "feature_schema": p1["feature_schema"],
        "n_signals_scored": len(sids),
        "n_stocks": len(stocks),
        "pool_mean_abs_rho": sum(rhos) / len(rhos) if rhos else None,
        "pairs_with_zero_variance": degenerate_pairs,
        "signals_in_zero_variance_pairs": degenerate_signals,
        "pool_consensus_gap": gap,
        "weights_hhi": whhi,
        "weights_top5": wtop5,
        "cluster_sizes": [n for n in p1["component_sizes"] if n > 1],
        "cluster_cross_mean": p1["cluster_cross_mean"],
        "day_turnover_mean": turn,
        "day_top20_jaccard": jac,
        "prev_asof": prev,
        "p1_feature_audit": p1,
        "note": "P1 主特征为正连通全体分量（含单例）的有符号截面相关；其余为诊断。不含前向标签。",
    }


if __name__ == "__main__":
    asofs = sys.argv[1:] or ["2026-12-30", "2026-12-31"]
    os.makedirs(OUT, exist_ok=True)
    prev = None
    for a in asofs:
        r = features(a, prev)
        p = os.path.join(OUT, "a_features_%s.json" % a)
        with open(p, "w") as f:
            json.dump(r, f, ensure_ascii=False, indent=1, allow_nan=False)
        sha = hashlib.sha256(open(p, "rb").read()).hexdigest()
        print(a, "c=", r["cluster_cross_mean"], "components=", r["p1_feature_audit"]["n_components_including_singletons"],
              "pairs=", r["p1_feature_audit"]["n_component_pairs_valid"], "sha=", sha[:12])
        prev = a
