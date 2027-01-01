#!/usr/bin/env python3
"""drift_check.py —— 不可变快照 vs 上游当前 live 状态 的漂移审计（只读，诊断）

用法:
    python3 code/drift_check.py 2026-12-31 [--snapshots DIR] [--src DIR] [--out DIR]

背景（2027-01-02 元尺）: 快照只追加不改旧，但上游 `stock-live/state/` 是活的——
信号上架/退役、权重再分配、bar 源升级都会在快照之后继续发生。本脚本只回答一件事：
**这份快照记录的那一天，与今天 live 里的同一天差了什么**，不修任何东西。

检查项（全部只读）:
  runs/<sid>.json   只存在于快照 / 只存在于 live / 分数变化（股票数、最大绝对差、秩相关、topN 交集）
  weights.json      sha、权重集合增删、sum、history 当日权重是否一致
  registry.json     present 翻转（退役/上架）、新增/消失的 sid
  mother_curve.json sha 是否一致
  meta.json ctx     ctx 文件 sha 是否一致（meta 只记了 sha，不拷本体）
退出码 0=无漂移 1=有漂移 2=跑不起来（缺文件）。
"""
import argparse
import hashlib
import json
import os
import sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SNAP = os.path.join(LAB, "data", "snapshots")
DEFAULT_SRC = "/data/share/stock-live"
DEFAULT_OUT = os.path.join(LAB, "data", "diag")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _load(p):
    with open(p) as f:
        return json.load(f)


def _rank(sc):
    items = [(k, v) for k, v in sc.items()
             if k != "sh000300" and isinstance(v, (int, float)) and not isinstance(v, bool)]
    items.sort(key=lambda kv: (-kv[1], kv[0]))
    return [k for k, _ in items]


def _spearman_by_rank(a, b):
    ra = {s: i for i, s in enumerate(a)}
    rb = {s: i for i, s in enumerate(b)}
    common = [s for s in ra if s in rb]
    n = len(common)
    if n < 3:
        return None
    d2 = sum((ra[s] - rb[s]) ** 2 for s in common)
    return round(1 - 6 * d2 / (n * (n * n - 1)), 6)


def compare_runs(snap_dir, live_dir):
    if not os.path.isdir(live_dir):
        return {"error": f"live runs 目录不存在: {live_dir}"}
    sn = sorted(f for f in os.listdir(snap_dir) if f.endswith(".json"))
    lv = sorted(f for f in os.listdir(live_dir) if f.endswith(".json"))
    only_snap = sorted(set(sn) - set(lv))
    only_live = sorted(set(lv) - set(sn))
    moved = []
    for fn in sorted(set(sn) & set(lv)):
        a = _load(os.path.join(snap_dir, fn))
        b = _load(os.path.join(live_dir, fn))
        sa = a.get("scores") or {}
        sb = b.get("scores") or {}
        if sa == sb:
            continue
        keys = set(sa) | set(sb)
        max_abs = 0.0
        n_moved = 0
        for k in keys:
            va, vb = sa.get(k), sb.get(k)
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                d = abs(va - vb)
                if d > 0:
                    n_moved += 1
                    max_abs = max(max_abs, d)
            elif va != vb:
                n_moved += 1
        ra, rb = _rank(sa), _rank(sb)
        moved.append({
            "sid": fn[:-5], "n_scores": [len(sa), len(sb)], "n_stocks_moved": n_moved,
            "max_abs_score_diff": max_abs, "rank_spearman": _spearman_by_rank(ra, rb),
            "top10_overlap": len(set(ra[:10]) & set(rb[:10])),
            "top20_overlap": len(set(ra[:20]) & set(rb[:20])),
        })
    return {"n_snapshot": len(sn), "n_live": len(lv), "only_in_snapshot": only_snap,
            "only_in_live": only_live, "n_scores_changed": len(moved), "changed": moved}


def compare_weights(snap_dir, live_dir, asof):
    sp, lp = os.path.join(snap_dir, "weights.json"), os.path.join(live_dir, "weights.json")
    if not (os.path.isfile(sp) and os.path.isfile(lp)):
        return {"error": "缺 weights.json"}
    a, b = _load(sp), _load(lp)
    wa, wb = a.get("weights") or {}, b.get("weights") or {}
    out = {
        "snapshot_sha256": _sha(sp), "live_sha256": _sha(lp),
        "same_bytes": _sha(sp) == _sha(lp),
        "n_snapshot": len(wa), "n_live": len(wb),
        "added": sorted(set(wb) - set(wa)), "removed": sorted(set(wa) - set(wb)),
        "sum_snapshot": round(sum(wa.values()), 10), "sum_live": round(sum(wb.values()), 10),
    }
    common = set(wa) & set(wb)
    diffs = [abs(wa[s] - wb[s]) for s in common]
    out["n_changed"] = sum(1 for d in diffs if d > 0)
    out["max_abs_diff"] = max(diffs) if diffs else 0.0

    def hist_day(j):
        for row in j.get("history") or []:
            if row.get("date") == asof:
                return row.get("weights") or {}
        return {}

    ha, hb = hist_day(a), hist_day(b)
    out["history_asof_same"] = ha == hb
    out["history_asof_n"] = [len(ha), len(hb)]
    return out


def compare_registry(snap_dir, live_dir):
    sp, lp = os.path.join(snap_dir, "registry.json"), os.path.join(live_dir, "registry.json")
    if not (os.path.isfile(sp) and os.path.isfile(lp)):
        return {"error": "缺 registry.json"}
    a, b = _load(sp), _load(lp)
    out = {"n_snapshot": len(a), "n_live": len(b),
           "added": sorted(set(b) - set(a)), "removed": sorted(set(a) - set(b)),
           "present_flipped": []}
    for sid in sorted(set(a) & set(b)):
        pa, pb = a[sid].get("present"), b[sid].get("present")
        if pa != pb:
            out["present_flipped"].append({"sid": sid, "snapshot_sha": a[sid].get("sha256"),
                                           "live_sha": b[sid].get("sha256"),
                                           "present": [pa, pb]})
    return out


def compare_file(snap_dir, live_dir, name):
    sp, lp = os.path.join(snap_dir, name), os.path.join(live_dir, name)
    if not (os.path.isfile(sp) and os.path.isfile(lp)):
        return {"error": f"缺 {name}"}
    return {"snapshot_sha256": _sha(sp), "live_sha256": _sha(lp),
            "same_bytes": _sha(sp) == _sha(lp)}


def compare_ctx(snap_dir, live_dir, asof):
    mp = os.path.join(snap_dir, "meta.json")
    if not os.path.isfile(mp):
        return {"error": "缺 meta.json"}
    meta = _load(mp)
    ctx = meta.get("ctx") or {}
    want = ctx.get("sha256")
    live_ctx = os.path.join(live_dir, "ctx", f"ctx_{asof}.json")
    if not os.path.isfile(live_ctx):
        return {"error": f"live ctx 不存在: {live_ctx}"}
    got = _sha(live_ctx)
    return {"snapshot_meta_sha256": want, "live_sha256": got,
            "same": want == got, "snapshot_size": ctx.get("size"),
            "live_size": os.path.getsize(live_ctx)}


def check(asof, snapshots=DEFAULT_SNAP, src=DEFAULT_SRC):
    snap_dir = os.path.join(snapshots, asof)
    live_dir = os.path.join(src, "state")
    if not os.path.isdir(snap_dir):
        raise SystemExit(f"无快照: {snap_dir}")
    res = {
        "asof": asof, "snapshot_dir": snap_dir, "live_dir": live_dir,
        "snapshot_runs": compare_runs(os.path.join(snap_dir, "runs"), os.path.join(live_dir, "runs", asof)),
        "weights": compare_weights(snap_dir, live_dir, asof),
        "registry": compare_registry(snap_dir, live_dir),
        "mother_curve": compare_file(snap_dir, live_dir, "mother_curve.json"),
        "ctx": compare_ctx(snap_dir, live_dir, asof),
    }
    r = res["snapshot_runs"]
    drifts = any([
        r.get("only_in_snapshot"), r.get("only_in_live"), r.get("n_scores_changed"),
        res["weights"].get("n_changed"), res["weights"].get("added"), res["weights"].get("removed"),
        res["registry"].get("added"), res["registry"].get("removed"), res["registry"].get("present_flipped"),
        res["mother_curve"].get("same_bytes") is False,
        res["ctx"].get("same") is False,
    ])
    res["drift"] = bool(drifts)
    return res


def summarise(res):
    r, w, g = res["snapshot_runs"], res["weights"], res["registry"]
    lines = [f"[drift] {res['asof']} drift={'YES' if res['drift'] else 'no'}"]
    if r.get("error"):
        lines.append(f"  runs: {r['error']}")
    else:
        lines.append(f"  runs: snapshot={r['n_snapshot']} live={r['n_live']} "
                     f"only_snap={r['only_in_snapshot']} only_live={r['only_in_live']} "
                     f"changed={r['n_scores_changed']}")
        for c in r["changed"]:
            lines.append(f"    {c['sid']}: n_scores {c['n_scores']} moved={c['n_stocks_moved']} "
                         f"max_abs={c['max_abs_score_diff']:.3g} spearman={c['rank_spearman']} "
                         f"top10={c['top10_overlap']} top20={c['top20_overlap']}")
    if not w.get("error"):
        lines.append(f"  weights: same_bytes={w['same_bytes']} n {w['n_snapshot']}→{w['n_live']} "
                     f"added={w['added']} removed={w['removed']} changed={w['n_changed']} "
                     f"sum {w['sum_snapshot']}→{w['sum_live']} history_asof_same={w['history_asof_same']}")
    if not g.get("error"):
        flips = [f"{x['sid']}:{x['present'][0]}→{x['present'][1]}" for x in g["present_flipped"]]
        lines.append(f"  registry: n {g['n_snapshot']}→{g['n_live']} added={g['added']} "
                     f"removed={g['removed']} present_flipped={flips}")
    if not res["mother_curve"].get("error"):
        lines.append(f"  mother_curve: same_bytes={res['mother_curve']['same_bytes']}")
    if not res["ctx"].get("error"):
        lines.append(f"  ctx: same={res['ctx']['same']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof")
    ap.add_argument("--snapshots", default=DEFAULT_SNAP)
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--out", default=DEFAULT_OUT, help="诊断 JSON 输出目录（默认 <LAB>/data/diag）")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    res = check(a.asof, snapshots=a.snapshots, src=a.src)
    print(summarise(res))
    if not a.no_write:
        os.makedirs(a.out, exist_ok=True)
        p = os.path.join(a.out, f"drift_{a.asof}.json")
        with open(p, "w") as f:
            json.dump(res, f, ensure_ascii=False, indent=1, sort_keys=True)
        print(f"[out] {p}")
    sys.exit(1 if res["drift"] else 0)


if __name__ == "__main__":
    main()
