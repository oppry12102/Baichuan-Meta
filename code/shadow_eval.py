#!/usr/bin/env python3
"""影子组合评估器 v0：标签成熟后对 data/shadow/<asof>.json 打分（只评 kind=forward）。

口径：信号权重 w_s（来自 decision.signal_weights，缺失=等权）→ 组合日收益 = Σ_s w_s · mean_{top20 of s} ex_ret
（top20 用该 asof 该信号的分数取最大 20 只、需在标签里有 ex 值）。这是「朴素组合」的诊断代理，
不是母组合真实撮合业绩（真实业绩看 state/perf.json 的 mother ex_ret）。
用法：python3 code/shadow_eval.py [--h 1] [--include-dry-run]
输出：data/shadow/eval_h<h>.json + 打印一行。
"""
import json, os, sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHADOW = os.path.join(LAB, "data", "shadow")
LABELS = os.path.join(LAB, "data", "labels")
SNAP = os.path.join(LAB, "data", "snapshots") or os.path.join(LAB, "data", "snapshots")
SRC = "/data/share/stock-live/state/runs"


def main():
    h = "1"
    if "--h" in sys.argv:
        h = sys.argv[sys.argv.index("--h") + 1]
    inc_dry = "--include-dry-run" in sys.argv
    rows = []
    for fn in sorted(os.listdir(SHADOW)) if os.path.isdir(SHADOW) else []:
        if not fn.endswith(".json"):
            continue
        sh = json.load(open(os.path.join(SHADOW, fn)))
        if sh.get("kind") != "forward" and not inc_dry:
            continue
        asof = sh["asof"]
        lp = os.path.join(LABELS, f"{asof}_h{h}.json")
        if not os.path.exists(lp):
            rows.append({"asof": asof, "h": h, "status": "pending_label"}); continue
        lab = json.load(open(lp))
        if not lab.get("mature"):
            rows.append({"asof": asof, "h": h, "status": "pending_label"}); continue
        lbl = lab["labels"]
        rd = os.path.join(SNAP, asof, "runs")
        if not os.path.isdir(rd):
            rd = os.path.join(SRC, asof)
        sw = (sh.get("decision") or {}).get("signal_weights") or {}
        per = {}
        for f2 in sorted(os.listdir(rd)):
            if not f2.endswith(".json"):
                continue
            x = json.load(open(os.path.join(rd, f2)))
            sid = x.get("sid") or f2[:-5]
            sc = {k: v for k, v in (x.get("scores") or {}).items() if k in lbl}
            if len(sc) < 20:
                continue
            top = sorted(sc, key=lambda k: -sc[k])[:20]
            per[sid] = sum(lbl[k]["ex"] for k in top) / len(top)
        if not per:
            rows.append({"asof": asof, "h": h, "status": "no_data"}); continue
        ws = {s: sw.get(s, 1.0 / len(per)) for s in per}
        tot = sum(ws.values()) or 1.0
        port_ex = sum(ws[s] * per[s] for s in per) / tot
        rows.append({"asof": asof, "h": h, "status": "scored", "kind": sh.get("kind"),
                     "n_signals": len(per), "port_ex": round(port_ex, 5),
                     "mean_signal_ex": round(sum(per.values()) / len(per), 5),
                     "bench_ret": round(lab["bench_ret"], 5), "target_date": lab.get("target_date")})
        rows[-1]["per_signal_ex"] = {k: round(v, 5) for k, v in per.items()}
    out = {"h": h, "rows": rows, "note": "shadow v0 评估（朴素 top20 组合代理；非母组合真实业绩）；dry_run 行仅含 kind 标记"}
    p = os.path.join(SHADOW, f"eval_h{h}.json")
    json.dump(out, open(p, "w"), ensure_ascii=False, indent=1)
    for r in rows:
        print(r["asof"], r["h"], r["status"], r.get("kind"), r.get("port_ex"), r.get("mean_signal_ex"))


if __name__ == "__main__":
    main()
