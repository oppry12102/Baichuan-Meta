#!/usr/bin/env python3
"""D 臂补充：信号自身跨日截面稳定性（12-30 -> 12-31 分数秩相关）+ top20 换手。
诊断用；口径：同股票交集上 Spearman；top20 = 分数最高 20 只（不含 sh000300）。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from d_redundancy import avg_rank, pearson, load_day, OUT

a0, a1 = "2026-12-30", "2026-12-31"
d0, d1 = load_day(a0), load_day(a1)
rows = []
for sid in sorted(set(d0) & set(d1)):
    v0 = {k: float(v) for k, v in d0[sid].items() if k != "sh000300"}
    v1 = {k: float(v) for k, v in d1[sid].items() if k != "sh000300"}
    ks = sorted(set(v0) & set(v1))
    if len(ks) < 30:
        rows.append({"sid": sid, "n": len(ks), "rho": None, "top20_turnover": None})
        continue
    rho = pearson(avg_rank([v0[k] for k in ks]), avg_rank([v1[k] for k in ks]))
    t0 = set(sorted(ks, key=lambda k: -v0[k])[:20])
    t1 = set(sorted(ks, key=lambda k: -v1[k])[:20])
    tov = len(t0 & t1) / (len(t0) + len(t1) - len(t0 & t1))
    rows.append({"sid": sid, "n": len(ks), "rho": round(rho, 4), "top20_jaccard": round(tov, 4)})
rows.sort(key=lambda r: (r["rho"] is None, r["rho"]))
out = {"from": a0, "to": a1, "rows": rows}
p = os.path.join(OUT, "d_stability_%s_%s.json" % (a0, a1))
json.dump(out, open(p, "w"), ensure_ascii=False, indent=1)
rhos = [r["rho"] for r in rows if r["rho"] is not None]
print("n", len(rows), "rho median", round(sorted(rhos)[len(rhos)//2], 3),
      "min", round(min(rhos), 3), "max", round(max(rhos), 3))
for r in rows[:8] + rows[-8:]:
    print("  %-32s rho=%s jac=%s" % (r["sid"], r["rho"], r.get("top20_jaccard")))
