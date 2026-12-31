#!/usr/bin/env python3
"""D 臂补充：单日前向 rank IC 探针（纯管线自测，n=1 天 → 无统计意义，不是判据）。

读快照 data/snapshots/<asof>/runs/*.json + 标签 data/labels/<asof>_h<h>.json，
算每个信号的截面 Spearman(score, ex_ret)，并按团簇（来自 d_redundancy_<asof>.json）汇总。
输出 data/diagnostics/d_ic_<asof>_h<h>.json"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from d_redundancy import avg_rank, pearson

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(LAB, "data", "snapshots")
LABELS = os.path.join(LAB, "data", "labels")
OUT = os.path.join(LAB, "data", "diagnostics")

asof, h = sys.argv[1], sys.argv[2]
lab = json.load(open(os.path.join(LABELS, f"{asof}_h{h}.json")))
lbl = lab["labels"]
rd = os.path.join(SNAP, asof, "runs")
rows = []
for fn in sorted(os.listdir(rd)):
    x = json.load(open(os.path.join(rd, fn)))
    sid = x.get("sid") or fn[:-5]
    sc = {k: float(v) for k, v in (x.get("scores") or {}).items() if k != "sh000300"}
    ks = sorted(set(sc) & set(lbl))
    if len(ks) < 30:
        rows.append({"sid": sid, "n": len(ks), "ic": None})
        continue
    ic = pearson(avg_rank([sc[k] for k in ks]), avg_rank([lbl[k]["ex"] for k in ks]))
    rows.append({"sid": sid, "n": len(ks), "ic": round(ic, 4)})
ics = sorted([r["ic"] for r in rows if r["ic"] is not None], reverse=True)
out = {"asof": asof, "h": int(h), "target_date": lab.get("target_date"),
       "n_signals_scored": len(ics), "ic_mean": round(sum(ics)/len(ics), 4) if ics else None,
       "ic_std": None, "ic_max": ics[0] if ics else None, "ic_min": ics[-1] if ics else None,
       "note": "n=1 天，纯管线自测，不是判据；不可用于任何结论",
       "rows": rows}
p = os.path.join(OUT, f"d_ic_{asof}_h{h}.json")
json.dump(out, open(p, "w"), ensure_ascii=False, indent=1)
print("asof", asof, "h", h, "target", lab.get("target_date"), "n", len(ics),
      "mean", out["ic_mean"], "max", out["ic_max"], "min", out["ic_min"])
print("top5", [(r["sid"], r["ic"]) for r in sorted(rows, key=lambda r: -(r["ic"] or -9))[:5]])
print("bot5", [(r["sid"], r["ic"]) for r in sorted(rows, key=lambda r: (r["ic"] is None, r["ic"] or 9))[:5]])
