#!/usr/bin/env python3
"""四臂天花板分解 · 打分核心（P2 DRAFT 的实现骨架）。

输入：asof + 标签文件 data/labels/<asof>_h<h>.json（成熟才可算）+ 快照 runs + a_features。
输出：data/diagnostics/ceiling_<asof>_h<h>.json

臂定义（DRAFT §1；B/C 为事后 oracle，只做回填诊断、显式标后见之明偏差、不进正式判据）：
  A  可观测规则：今日 v0 只有恒等基线（k=1.0, 等权 46 信号）；A 的正规值等 P1 预注册冻结后由规则给出。
      这里先算「等权 46 信号 top20 组合」的 ex 收益作为 **A0（无信息基线）**。
  B  oracle regime：事后知道市场方向 → 组合 ex = max(0, 等权组合 ex) 的上界（即完美择时 k∈{0,1}）。
      注意：ex 是相对 sh000300 的超额，完美择时的上界 = max(0, port_ex)（空仓=0）。
  C  oracle signal：事后按各信号 top20 实现 ex 排序，取 top-k（k∈{1,5,10}）等权的实现 ex 的上界。
  D  可读性：来自 d_redundancy_<asof>.json 的参与比 PR。

字段清楚区分：oracle 类字段带 `_oracle_hindsight: true`，永不作判据。
n=1 天时这些数没有统计意义，仅验代码能跑通。
"""
import json, os, sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(LAB, "data", "snapshots")
LABELS = os.path.join(LAB, "data", "labels")
DIAG = os.path.join(LAB, "data", "diagnostics")


def signal_top20_ex(asof, lbl, topn=20):
    rd = os.path.join(SNAP, asof, "runs")
    per = {}
    for fn in sorted(os.listdir(rd)):
        if not fn.endswith(".json"):
            continue
        x = json.load(open(os.path.join(rd, fn)))
        sc = {k: v for k, v in (x.get("scores") or {}).items() if k in lbl}
        if len(sc) < topn:
            continue
        top = sorted(sc, key=lambda k: -sc[k])[:topn]
        per[x["sid"]] = sum(lbl[k]["ex"] for k in top) / topn
    return per


def main():
    asof, h = sys.argv[1], sys.argv[2]
    lp = os.path.join(LABELS, f"{asof}_h{h}.json")
    lab = json.load(open(lp))
    assert lab.get("mature"), "label not mature: " + lp
    lbl = lab["labels"]
    per = signal_top20_ex(asof, lbl)
    vals = sorted(per.values(), reverse=True)
    n = len(vals)
    a0 = sum(vals) / n
    out = {
        "asof": asof, "h": int(h), "target_date": lab.get("target_date"),
        "n_signals": n,
        "A0_equal_weight_top20_ex": round(a0, 5),
        "B_oracle_regime_max0": round(max(0.0, a0), 5),
        "C_oracle_signal_top1_ex": round(vals[0], 5),
        "C_oracle_signal_top5_ex": round(sum(vals[:5]) / 5, 5),
        "C_oracle_signal_top10_ex": round(sum(vals[:10]) / 10, 5),
        "C_oracle_signal_top20_ex": round(sum(vals[:20]) / 20, 5),
        "oracle_hindsight": True,
        "note": "B/C 事后 oracle（回填诊断，显式后见之明偏差）；A0=无信息基线；n=1 时无统计意义",
        "per_signal_ex": {k: round(v, 5) for k, v in per.items()},
    }
    os.makedirs(DIAG, exist_ok=True)
    p = os.path.join(DIAG, f"ceiling_{asof}_h{h}.json")
    json.dump(out, open(p, "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k not in ("per_signal_ex", "note")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
