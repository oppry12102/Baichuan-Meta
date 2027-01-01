#!/usr/bin/env python3
"""ic.py —— 信号截面 Rank IC 评估器（快照分数 × 前向标签）

用法:
    python3 code/ic.py --asof 2026-12-30 --h 1
    python3 code/ic.py --all --h 1
读:  data/snapshots/<asof>/runs/*.json（分数）+ data/labels/<asof>_h<h>.json（标签）
写:  data/diag/ic_<asof>_h<h>.json（+ 控制台摘要）

口径:
  * 每个信号：分数与 ex_ret 的 Spearman（只在两者都有的股票上，取成对完整观测），记 n / rho
  * 另记「信号 topN 组合」：按分数取 top_n（registry）等权 → 平均 ex_ret（朴素、无成本）
  * 这是描述性诊断（1 天截面 = 1 个样本，不能作结论）；正式判据要按预注册的窗口与门限来。
"""
import argparse, json, os, math, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = ROOT + "/data/snapshots"
LAB = ROOT + "/data/labels"
OUT = ROOT + "/data/diag"


def rank_avg(v):
    idx = sorted(range(len(v)), key=lambda i: v[i])
    out = [0.0] * len(v); k = 0
    while k < len(idx):
        j = k
        while j + 1 < len(idx) and v[idx[j + 1]] == v[idx[k]]:
            j += 1
        r = (k + j) / 2.0
        for m in range(k, j + 1):
            out[idx[m]] = r
        k = j + 1
    return out


def spearman(x, y):
    n = len(x)
    if n < 5:
        return None
    rx, ry = rank_avg(x), rank_avg(y)
    mx, my = sum(rx) / n, sum(ry) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx); syy = sum((b - my) ** 2 for b in ry)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof"); ap.add_argument("--h", type=int, default=1); ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    asofs = sorted(os.listdir(SNAP)) if a.all else [a.asof]
    os.makedirs(OUT, exist_ok=True)
    for asof in asofs:
        lp = os.path.join(LAB, f"{asof}_h{a.h}.json")
        if not os.path.isfile(lp):
            print(f"[skip] {asof} h={a.h}: 标签未成熟（无 {os.path.basename(lp)}）")
            continue
        labels = json.load(open(lp))["labels"]
        reg = json.load(open(os.path.join(SNAP, asof, "registry.json")))
        res = {}
        for fn in sorted(os.listdir(os.path.join(SNAP, asof, "runs"))):
            sid = fn[:-5]
            sc = json.load(open(os.path.join(SNAP, asof, "runs", fn))).get("scores") or {}
            syms = [s for s in labels if s in sc and sc[s] is not None]
            if len(syms) < 5:
                res[sid] = {"n": len(syms), "rho": None, "note": "覆盖不足(<5)" if len(syms) < 5 else ""}
                continue
            x = [sc[s] for s in syms]; y = [labels[s]["ex"] for s in syms]
            r = spearman(x, y)
            t = (reg.get(sid) or {}).get("top_n") or 20
            order = sorted(range(len(syms)), key=lambda i: -x[i])[:t]
            top_ex = sum(y[i] for i in order) / len(order)
            res[sid] = {"n": len(syms), "rho": None if r is None else round(r, 4),
                        "top_n": t, "top_ex_mean": round(top_ex, 5)}
        rhos = [v["rho"] for v in res.values() if v.get("rho") is not None]
        out = {"asof": asof, "h": a.h, "target_date": json.load(open(lp))["target_date"],
               "bench_ret": json.load(open(lp))["bench_ret"], "n_scored": len(rhos),
               "ic_mean": None if not rhos else round(sum(rhos) / len(rhos), 4),
               "ic_median": None if not rhos else round(sorted(rhos)[len(rhos) // 2], 4),
               "by_signal": res,
               "note": "诊断（单截面）；非正式判据"}
        p = os.path.join(OUT, f"ic_{asof}_h{a.h}.json")
        json.dump(out, open(p, "w"), ensure_ascii=False, indent=1, sort_keys=True)
        print(f"[ic] {asof} h={a.h} target={out['target_date']} n_scored={len(rhos)} mean={out['ic_mean']} median={out['ic_median']} -> {p}")


if __name__ == "__main__":
    main()
