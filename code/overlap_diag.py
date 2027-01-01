#!/usr/bin/env python3
"""overlap_diag.py —— 池内信号冗余/有效维度诊断（只读快照 data/snapshots/<asof>/runs）

用法: python3 code/overlap_diag.py 2026-12-31 [2026-12-30 ...]
输出: reports/overlap_diag_<asof>.md + data/diag/overlap_<asof>.json

做了什么:
 1. 每个信号在 universe(200) 上的截面秩（平均秩，缺失记 NaN）；两两 Spearman（成对完整观测）
 2. 完全重复对 (|rho|>=0.999) / 近重复对 (|rho|>=0.9) / 同型对 (0.75~0.9) 逐对打印（不混排行列）
 3. topN 重合率（每信号按分数取 top_n，来自 registry；对每对打印 |rho| 与 topN 重合率）
 4. 有效维度：相关矩阵特征值（成对补全后取平均相关矩阵），主成分解释方差、参与率 (sum λ)^2/sum λ^2
 5. 相对独立信号 (max |rho| < 0.5)
纪律: 只读；交叉核对听澜 e62e 的地图（reference/tingshan-pool-overlap-map-20261231.md）。
"""
import json, os, sys, math
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = ROOT + "/data/snapshots"
DIAG = ROOT + "/data/diag"


def rank_avg(vals):
    """vals: list of (sym, score); NaN for missing -> None in output"""
    idx = sorted([(i, v) for i, v in enumerate(vals) if v is not None and not (isinstance(v, float) and math.isnan(v))],
                 key=lambda t: t[1])
    out = [None] * len(vals)
    k = 0
    while k < len(idx):
        j = k
        while j + 1 < len(idx) and idx[j + 1][1] == idx[k][1]:
            j += 1
        r = (k + j) / 2.0 + 1.0
        for m in range(k, j + 1):
            out[idx[m][0]] = r
        k = j + 1
    return out


def spearman(x, y):
    xs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    n = len(xs)
    if n < 30:
        return None, n
    ax = [a for a, _ in xs]; by = [b for _, b in xs]
    rx = rank_avg(ax); ry = rank_avg(by)
    mx = sum(rx) / n; my = sum(ry) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx); syy = sum((b - my) ** 2 for b in ry)
    if sxx <= 0 or syy <= 0:
        return None, n
    return sxy / math.sqrt(sxx * syy), n


def main():
    asofs = sys.argv[1:] or ["2026-12-31"]
    os.makedirs(DIAG, exist_ok=True)
    for asof in asofs:
        d = os.path.join(SNAP, asof)
        meta = json.load(open(d + "/meta.json"))
        uni = meta["universe"]
        reg = json.load(open(d + "/registry.json"))
        sigs = sorted(os.listdir(d + "/runs"))
        S = {}
        topn = {}
        for fn in sigs:
            sid = fn[:-5]
            sc = json.load(open(d + "/runs/" + fn)).get("scores") or {}
            S[sid] = [sc.get(s) for s in uni]
            t = (reg.get(sid) or {}).get("top_n") or 20
            topn[sid] = t
        ids = sorted(S)
        # ranking per signal（用于 topN 重合）
        tops = {}
        ranks = {}
        for sid in ids:
            v = S[sid]
            ok = [(i, x) for i, x in enumerate(v) if x is not None]
            ok.sort(key=lambda t: -t[1])
            tops[sid] = set(i for i, _ in ok[:topn[sid]])
            ranks[sid] = rank_avg(v)
        # pairwise
        rho = {}
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = ids[i], ids[j]
                r, n = spearman(ranks[a], ranks[b])
                if r is None:
                    continue
                ov = len(tops[a] & tops[b]) / max(1, min(len(tops[a]), len(tops[b])))
                rho[(a, b)] = (r, ov, n)
        pairs = sorted([(abs(r), r, ov, n, a, b) for (a, b), (r, ov, n) in rho.items()], reverse=True)
        exact = [(a, b, r, ov) for _, r, ov, n, a, b in pairs if abs(r) >= 0.999]
        near = [(a, b, r, ov) for _, r, ov, n, a, b in pairs if 0.9 <= abs(r) < 0.999]
        same = [(a, b, r, ov) for _, r, ov, n, a, b in pairs if 0.75 <= abs(r) < 0.9]
        maxrho = {}
        for sid in ids:
            best = (0.0, None)
            for (a, b), (r, ov, n) in rho.items():
                if a == sid or b == sid:
                    o = b if a == sid else a
                    if abs(r) > abs(best[0]):
                        best = (r, o)
            maxrho[sid] = best
        indep = sorted([s for s in ids if abs(maxrho[s][0]) < 0.5],
                       key=lambda s: abs(maxrho[s][0]))
        # effective dimension: correlation matrix via pairwise (fill missing with 0 diagonal=1)
        n = len(ids)
        M = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
        for (a, b), (r, ov, nn) in rho.items():
            i = ids.index(a); j = ids.index(b)
            M[i][j] = M[j][i] = r
        # eigen via numpy if available else power-iteration-free jacobi
        try:
            import numpy as np
            w = np.linalg.eigvalsh(np.array(M))[::-1]
            w = [float(x) for x in w]
        except Exception:
            w = jacobi_eig(M)
            w = sorted(w, reverse=True)
        tot = sum(w)
        part = (tot ** 2) / sum(x * x for x in w if abs(x) > 1e-12)
        var_exp = [x / tot for x in w]
        cum = 0.0; n80 = None
        for k, v in enumerate(var_exp):
            cum += v
            if n80 is None and cum >= 0.80:
                n80 = k + 1
        out = {
            "asof": asof, "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "n_signals": n, "n_universe": len(uni),
            "exact_dupes": [{"a": a, "b": b, "rho": round(r, 4), "top_overlap": round(ov, 3)} for a, b, r, ov in exact],
            "near_dupes_0.9": [{"a": a, "b": b, "rho": round(r, 4), "top_overlap": round(ov, 3)} for a, b, r, ov in near],
            "same_family_0.75_0.9": [{"a": a, "b": b, "rho": round(r, 4), "top_overlap": round(ov, 3)} for a, b, r, ov in same],
            "n_pairs": len(rho),
            "n_pairs_abs_rho_ge_0.9": sum(1 for x in pairs if x[0] >= 0.9),
            "n_pairs_abs_rho_ge_0.75": sum(1 for x in pairs if x[0] >= 0.75),
            "eigenvalues": [round(x, 4) for x in w],
            "participation_ratio_effective_dim": round(part, 2),
            "var_explained": [round(x, 4) for x in var_exp[:15]],
            "n_components_80pct": n80,
            "independent_max_abs_rho_lt_0.5": [{"sid": s, "max_abs_rho": round(abs(maxrho[s][0]), 3),
                                                 "with": maxrho[s][1]} for s in indep],
            "max_rho_per_signal": {s: {"rho": round(maxrho[s][0], 3), "with": maxrho[s][1]} for s in ids},
            "topn_overlap_pairs": [{"a": a, "b": b, "abs_rho": round(abs(r), 3), "top_overlap": round(ov, 3)}
                                    for _, r, ov, n2, a, b in pairs[:40]],
        }
        jp = os.path.join(DIAG, f"overlap_{asof}.json")
        json.dump(out, open(jp, "w"), ensure_ascii=False, indent=1, sort_keys=True)
        # report md
        md = []
        md.append(f"# 池内冗余 / 有效维度诊断 · {asof}\n")
        md.append(f"> 生成 {out['generated_at_utc']}｜代码 `code/overlap_diag.py`｜数据 `data/diag/overlap_{asof}.json`｜快照 `data/snapshots/{asof}/`（只读诊断，非预注册判据）\n")
        md.append(f"- 信号 {n} 个 × universe {len(uni)} 只，成对 Spearman（成对完整观测，平均秩）\n")
        md.append(f"- **有效维度（参与率）≈ {part:.1f}**；80% 方差需 {n80} 个主成分（共 {n}）；前 15 个特征值占比：{[round(x,3) for x in var_exp[:10]]}\n")
        md.append(f"- |rho|≥0.9 的对：{out['n_pairs_abs_rho_ge_0.9']} / {len(rho)}；≥0.75 的对：{out['n_pairs_abs_rho_ge_0.75']}\n")
        md.append("\n## 完全重复 (|rho|≥0.999)\n")
        for x in out["exact_dupes"]:
            md.append(f"- {x['a']} ≡ {x['b']}  rho={x['rho']:+.4f} topN重合={x['top_overlap']:.0%}")
        md.append("\n## 近重复 (|rho| 0.90–0.999)\n")
        for x in out["near_dupes_0.9"]:
            md.append(f"- {x['a']} / {x['b']}  rho={x['rho']:+.4f} topN重合={x['top_overlap']:.0%}")
        md.append("\n## 同型 (|rho| 0.75–0.90)\n")
        for x in out["same_family_0.75_0.9"]:
            md.append(f"- {x['a']} / {x['b']}  rho={x['rho']:+.4f} topN重合={x['top_overlap']:.0%}")
        md.append("\n## 相对独立 (max|rho|<0.5)\n")
        for x in out["independent_max_abs_rho_lt_0.5"]:
            md.append(f"- {x['sid']}  max|rho|={x['max_abs_rho']:.3f} (with {x['with']})")
        md.append("\n## 每信号最大相关对象（逐对明细见 json）\n")
        for s in ids:
            m = out["max_rho_per_signal"][s]
            md.append(f"- {s}: {m['rho']:+.3f} with {m['with']}")
        rp = os.path.join(ROOT, "reports", f"overlap_diag_{asof}.md")
        open(rp, "w").write("\n".join(md) + "\n")
        print(f"[diag] {asof}: eff_dim={part:.1f} n80={n80} exact={len(exact)} near={len(near)} same={len(same)} indep={len(indep)} -> {rp}")


def jacobi_eig(A):
    import copy
    n = len(A); a = copy.deepcopy(A)
    for _ in range(100):
        # find max off diag
        p, q, mx = 0, 1, 0.0
        for i in range(n):
            for j in range(i + 1, n):
                if abs(a[i][j]) > mx:
                    mx = abs(a[i][j]); p, q = i, j
        if mx < 1e-12:
            break
        app, aqq, apq = a[p][p], a[q][q], a[p][q]
        theta = 0.5 * math.atan2(2 * apq, aqq - app)
        c, s = math.cos(theta), math.sin(theta)
        for i in range(n):
            if i in (p, q):
                continue
            aip, aiq = a[i][p], a[i][q]
            a[i][p] = a[p][i] = c * aip - s * aiq
            a[i][q] = a[q][i] = s * aip + c * aiq
        a[p][p] = c * c * app - 2 * s * c * apq + s * s * aqq
        a[q][q] = s * s * app + 2 * s * c * apq + c * c * aqq
        a[p][q] = a[q][p] = 0.0
    return [a[i][i] for i in range(n)]


if __name__ == "__main__":
    main()
