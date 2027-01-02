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


def compare_registry(snap_dir, live_dir, asof=None):
    """registry 差异。池的身份是 (sid, signal.py sha256) 这一对，不只是 sid 集合
    （2027-01-02 元探 5c41 指出的盲区：4741__evt_first/subst 代码换版、present 未翻转、
    旧版只报 added/removed/present_flipped → 完全漏检）。

    * present_flipped：present 翻转（退役/上架）；
    * code_sha_changed：仍是 present（或 present 同值）但 sha256 变了的 sid；
      asof 给了就顺带读快照与 live 的 runs/<asof>/<sid>.json，报当日 scores 是否真的变了
      （代码换版不必然改分：这次两路 scores 逐只 0 变化，只是追加数据源说明）。
    """
    sp, lp = os.path.join(snap_dir, "registry.json"), os.path.join(live_dir, "registry.json")
    if not (os.path.isfile(sp) and os.path.isfile(lp)):
        return {"error": "缺 registry.json"}
    a, b = _load(sp), _load(lp)
    out = {"n_snapshot": len(a), "n_live": len(b),
           "added": sorted(set(b) - set(a)), "removed": sorted(set(a) - set(b)),
           "present_flipped": [], "code_sha_changed": []}
    for sid in sorted(set(a) & set(b)):
        pa, pb = a[sid].get("present"), b[sid].get("present")
        sa, sb = a[sid].get("sha256"), b[sid].get("sha256")
        if pa != pb:
            out["present_flipped"].append({"sid": sid, "snapshot_sha": sa, "live_sha": sb,
                                           "present": [pa, pb]})
        if sa and sb and sa != sb:
            row = {"sid": sid, "snapshot_sha": sa, "live_sha": sb, "present": [pa, pb]}
            if asof:
                q = os.path.join(snap_dir, "runs", sid + ".json")
                r = os.path.join(live_dir, "runs", asof, sid + ".json")
                if os.path.isfile(q) and os.path.isfile(r):
                    sqa = (_load(q).get("scores") or {})
                    sqb = (_load(r).get("scores") or {})
                    keys = set(sqa) | set(sqb)
                    row["scores_changed"] = sum(1 for k in keys if sqa.get(k) != sqb.get(k))
                    row["max_abs_score_delta"] = max(
                        (abs((sqa.get(k) or 0) - (sqb.get(k) or 0)) for k in keys), default=0.0)
            out["code_sha_changed"].append(row)
    out["n_code_sha_changed"] = len(out["code_sha_changed"])
    out["n_code_sha_changed_scores_moved"] = sum(
        1 for x in out["code_sha_changed"] if x.get("scores_changed"))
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


def _parse_at(s):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


def compare_bar_events(snap_dir, src, asof):
    """cache/bars 源事件审计（2027-01-02 按 a94c mail#783 口径）：
    * 只按事件 `at` 时间戳筛「快照之后」，不按行序/日期前缀；
    * kind=source_upgrade 的 tail_day_source_preferred_upgrade / same_value_source_change
      只换 src 元数据、close/volume 同值 → **不算漂移**；
    * 只认 (day, symbol) 的 **净** close 变化（同一格多次事件首尾比较，改回去不算）；
    * 只对 day >= asof（快照日及之后 = 我们自己会用的日子）的净变化计入 drift。
    """
    sp = os.path.join(snap_dir, "meta.json")
    ep = os.path.join(src, "state", "bar_source_events.jsonl")
    if not (os.path.isfile(sp) and os.path.isfile(ep)):
        return {"available": False}
    meta = _load(sp)
    created = meta.get("created_at_utc")
    cut = _parse_at(str(created).replace("Z", "+00:00")) if created else None
    rows = []
    with open(ep, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    after = []
    for r in rows:
        t = _parse_at(r.get("at"))
        if t is not None and cut is not None and t > cut:
            after.append(r)
    kinds = {}
    for r in after:
        k = str(r.get("kind"))
        kinds[k] = kinds.get(k, 0) + 1
    cells = {}
    for r in after:
        cells.setdefault((str(r.get("day")), str(r.get("symbol"))), []).append(r)
    net = []
    for (day, sym), evs in sorted(cells.items()):
        evs.sort(key=lambda r: str(r.get("at")))
        c0, c1 = evs[0].get("previous_close"), evs[-1].get("close")
        if c0 is None or c1 is None or c0 == c1:
            continue
        rel = abs(c1 / c0 - 1.0) if c0 else None
        net.append({"day": day, "symbol": sym, "n_events": len(evs),
                    "close_from": c0, "close_to": c1,
                    "abs_rel": rel, "on_or_after_asof": day >= asof})
    relevant = [x for x in net if x["on_or_after_asof"]]
    return {"available": True, "snapshot_created_at_utc": created,
            "n_events": len(rows), "n_events_after_snapshot": len(after),
            "kinds_after": kinds, "n_net_close_changed": len(net),
            "net_close_changed": net, "n_net_close_changed_relevant": len(relevant),
            "net_close_changed_relevant": relevant,
            "max_abs_rel_relevant": max((x["abs_rel"] or 0.0 for x in relevant), default=0.0)}


def check(asof, snapshots=DEFAULT_SNAP, src=DEFAULT_SRC):
    snap_dir = os.path.join(snapshots, asof)
    live_dir = os.path.join(src, "state")
    if not os.path.isdir(snap_dir):
        raise SystemExit(f"无快照: {snap_dir}")
    res = {
        "asof": asof, "snapshot_dir": snap_dir, "live_dir": live_dir,
        "snapshot_runs": compare_runs(os.path.join(snap_dir, "runs"), os.path.join(live_dir, "runs", asof)),
        "weights": compare_weights(snap_dir, live_dir, asof),
        "registry": compare_registry(snap_dir, live_dir, asof),
        "mother_curve": compare_file(snap_dir, live_dir, "mother_curve.json"),
        "ctx": compare_ctx(snap_dir, live_dir, asof),
        "bar_events": compare_bar_events(snap_dir, src, asof),
    }
    r = res["snapshot_runs"]
    drifts = any([
        r.get("only_in_snapshot"), r.get("only_in_live"), r.get("n_scores_changed"),
        res["weights"].get("n_changed"), res["weights"].get("added"), res["weights"].get("removed"),
        res["registry"].get("added"), res["registry"].get("removed"), res["registry"].get("present_flipped"),
        res["registry"].get("code_sha_changed"),
        res["mother_curve"].get("same_bytes") is False,
        res["ctx"].get("same") is False,
        res["bar_events"].get("n_net_close_changed_relevant"),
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
        if g.get("code_sha_changed"):
            lines.append(f"  code_sha_changed: {g['n_code_sha_changed']} 路 present 未翻转但 signal.py sha 变了"
                         f"（其中当日 scores 真变了 {g['n_code_sha_changed_scores_moved']} 路）")
            for x in g["code_sha_changed"]:
                extra = (f" scores_changed={x['scores_changed']} max_abs={x['max_abs_score_delta']:.3g}"
                         if "scores_changed" in x else " scores=未比对")
                lines.append(f"    {x['sid']}: {str(x['snapshot_sha'])[:12]}→{str(x['live_sha'])[:12]}"
                             f" present={x['present']}{extra}")
    if not res["mother_curve"].get("error"):
        lines.append(f"  mother_curve: same_bytes={res['mother_curve']['same_bytes']}")
    if not res["ctx"].get("error"):
        lines.append(f"  ctx: same={res['ctx']['same']}")
    b = res.get("bar_events") or {}
    if b.get("available"):
        lines.append(f"  bar_events: after_snapshot={b['n_events_after_snapshot']} "
                     f"kinds={b['kinds_after']} net_close_changed={b['n_net_close_changed']} "
                     f"relevant(day>=asof)={b['n_net_close_changed_relevant']}")
        for x in b["net_close_changed_relevant"]:
            lines.append(f"    {x['day']} {x['symbol']}: {x['close_from']}→{x['close_to']} "
                         f"rel={x['abs_rel']:.3g}")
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
