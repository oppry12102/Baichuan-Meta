#!/usr/bin/env python3
"""limit50_expansion_timing_audit.py —— limit 12→50 的扩张潮「到底落在哪一天」（只读，元工 be32，2027-01-02 §20）

问题（三人报告里都写反了）
    b823 81bafe6 报告 §6 / RUNBOOK ⚠️ 行、5c41 独立复核报告 §4「1-04 日常」都写：
    「1-04 22:15 的快照 = limit 仍 12 的文件（1-04 16:05 那轮才 50）→ 1-05 才出现 324 个 deep」。
    但 `src/server.py::fund_refresh_loop` 的条件是
        now.weekday() < 5 and now.strftime("%H:%M") >= "16:05" and fund_refresh.json.last_date != today
    → **1-04（周一）16:05 刷新在 22:15 快照之前**，`last_date=2027-01-01 != 2027-01-04` → `refresh_all(force=True)`
    会跑（asof=last_asof=2026-12-31 → 在役 200 只）。所以 **1-04 22:15 的首日锚点就是 50 行文件**：
      · 1-05 不会有 324 deep（除非 1-04 的 16:05 刷新失败/没跑）；
      · 看到 324 deep 应读作「1-04 16:05 刷新没成功」，而不是「过渡如期」。
    另核：1-04 锚点之后 1-05 16:05 的例行刷新（插入 ND=asof+1 的行、封顶 50 弹掉最老行）会落成什么分类：
    端到端（/tmp 造树，b823 的 build_signal_inputs_anchor + compare_signal_inputs）—— tail 0 / deep 0 /
    sliding_only = 收到新行的「已到顶」文件数（我模拟 8 forecast + 8 fundamentals → 16）。即 RUNBOOK 的
    「1-05 起 prefix 变 0」应为「prefix 变 = sliding_only（良性）」。

本脚本 = 这些结论的可复算证据（只读；`--e2e` 才做 /tmp 造树比对，~2 分钟）。

用法
    python3 code/limit50_expansion_timing_audit.py [--e2e] [--json PATH]
"""
import argparse
import datetime as dt
import json
import os
import shutil
import sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
UNI_ASOF = "2026-12-31"
CAP = 50


def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _nd(r):
    return (r.get("NOTICE_DATE") or "")[:10]


def _rd(r):
    return (r.get("REPORTDATE") or "")[:10]


def _uni(src=SRC, asof=UNI_ASOF):
    mem = _load(os.path.join(src, "cache", "membership.json"))
    return mem[max(k for k in mem if k <= asof)]


def _l50(kind, sym, src=SRC):
    """扩张后应有的行（data_plane 的 l50 缓存 = :9560?limit=50 的落盘）；没有就退回现文件。"""
    p = os.path.join(src, "data_plane", "cache", "%s-%s-l50.json" % (kind, sym[2:]))
    if os.path.isfile(p):
        return _load(p).get("data") or []
    return _load(os.path.join(src, "cache", kind, sym + ".json"))


def loop_would_refresh(day, src=SRC):
    """复刻 server.py::fund_refresh_loop 的 16:05 条件（不带 300s 轮询，只看那天会不会跑）。"""
    st = _load(os.path.join(src, "state", "fund_refresh.json"))
    d = dt.date.fromisoformat(day)
    return {"day": day, "weekday": d.weekday(),
            "weekday_lt5": d.weekday() < 5,
            "last_date": st.get("last_date"),
            "last_asof": st.get("last_asof"),
            "last_date_eq_today": st.get("last_date") == day,
            "would_run_at_1605": (d.weekday() < 5) and (st.get("last_date") != day),
            "refresh_asof": st.get("last_asof")}


def forecast_cap50_spans(src=SRC, uni=None):
    """满 50 行的 forecast 文件：50 行首日→末日自然日跨度（下次刷新弹掉的最老行是否可能落进 120 天窗）。"""
    spans = []
    for fn in sorted(os.listdir(os.path.join(src, "cache", "forecast"))):
        if not fn.endswith(".json"):
            continue
        sym = fn[:-5]
        if uni is not None and sym not in uni:
            continue
        rows = _l50("forecast", sym, src)
        if len(rows) < CAP:
            continue
        nds = sorted(_nd(r) for r in rows if _nd(r))
        spans.append({"sym": sym, "n": len(rows), "first": nds[0], "last": nds[-1],
                      "span_days": (dt.date.fromisoformat(nds[-1]) - dt.date.fromisoformat(nds[0])).days})
    spans.sort(key=lambda x: x["span_days"])
    return {"n_at_cap": len(spans), "min_span_days": spans[0]["span_days"] if spans else None,
            "min_example": spans[0] if spans else None,
            "n_span_le_120": sum(1 for x in spans if x["span_days"] <= 120),
            "n_span_le_150": sum(1 for x in spans if x["span_days"] <= 150)}


def _canon(r):
    return json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def pit_tail_ids(rows, asof, k=12):
    pit = [r for r in rows if _nd(r) and _nd(r) < asof]
    order = sorted(range(len(pit)), key=lambda i: (_rd(pit[i]), _canon(pit[i])))
    if len(order) > k:
        b = _rd(pit[order[-k]])
        order = [i for i in order if _rd(pit[i]) >= b]
    return {id(pit[i]) for i in order}


def fundamentals_oldest_in_pit_tail(cal, src=SRC, uni=None, asofs=None):
    """fundamentals 满 50 行文件：最老 ND 行（= 下次刷新被挤掉的那行）在 asof 时是否落进 pit 尾窗（= ctx 契约）。"""
    asofs = asofs or ["2023-06-30", "2024-06-28", "2025-06-30", "2026-06-30", "2026-12-31", "2027-01-04"]
    files = 0
    pairs = inside = 0
    ex = []
    for fn in sorted(os.listdir(os.path.join(src, "cache", "fundamentals"))):
        if not fn.endswith(".json"):
            continue
        sym = fn[:-5]
        if uni is not None and sym not in uni:
            continue
        rows = _l50("fundamentals", sym, src)
        if len(rows) < CAP:
            continue
        files += 1
        oldest = min(rows, key=_nd)
        for a in asofs:
            if _nd(oldest) >= a:
                continue
            pairs += 1
            if id(oldest) in pit_tail_ids(rows, a):
                inside += 1
                if len(ex) < 5:
                    ex.append((sym, a, _nd(oldest), _rd(oldest)))
    return {"n_files_at_cap": files, "n_asofs": len(asofs), "pairs_oldest_visible": pairs,
            "inside_pit_tail": inside, "examples": ex}


def _mk_tree(root, src, mode, asof):
    """造一棵 /tmp 树：mode='cur12'（现 cache，12 行）或 'l50'（data_plane l50 = 1-04 16:05 刷新后）。"""
    if os.path.exists(root):
        shutil.rmtree(root)
    t = os.path.join(root, "t")
    os.makedirs(t)
    for rel in ("cache/val", "cache/fund", "state"):
        os.makedirs(os.path.join(t, os.path.dirname(rel)), exist_ok=True)
        os.symlink(os.path.join(src, rel), os.path.join(t, rel))
    share = os.path.dirname(src.rstrip("/"))
    os.symlink(os.path.join(share, "d624"), os.path.join(root, "d624"))
    for grp in ("4741__evt_first", "4741__evt_subst", "e62e__ah_premium_chg"):
        d = os.path.join(t, "signals", grp, "local_state")
        os.makedirs(os.path.dirname(d), exist_ok=True)
        os.symlink(os.path.join(src, "signals", grp, "local_state"), d)
    for kind in ("forecast", "fundamentals"):
        d = os.path.join(t, "cache", kind)
        os.makedirs(d)
        for fn in sorted(os.listdir(os.path.join(src, "cache", kind))):
            if not fn.endswith(".json"):
                continue
            sym = fn[:-5]
            if mode == "l50":
                p = os.path.join(src, "data_plane", "cache", "%s-%s-l50.json" % (kind, sym[2:]))
                if os.path.isfile(p):
                    with open(os.path.join(d, fn), "w", encoding="utf-8") as f:
                        json.dump(_load(p).get("data") or [], f, ensure_ascii=False)
                    continue
            os.symlink(os.path.join(src, "cache", kind, fn), os.path.join(d, fn))
    return t


def e2e_scenarios(src=SRC, asof="2027-01-04", root="/tmp/l50_expansion_timing"):
    """三种情形（/tmp 造树，b823 的两个函数，源只读）：
      A 1-04 22:15 锚点（16:05 刷新成功=50 行）vs live 同树 → 全 0
      B 1-04 22:15 锚点（16:05 刷新没跑=12 行）vs live 50 行 → deep 324 / tail 0（=「刷新失败」的指纹）
      C 1-04 锚点(50 行) → 1-05 16:05 例行刷新（8 forecast + 8 fundamentals 各插一条 ND=asof+1、弹最老）
    """
    from code import drift_check
    from code.snapshot_day import build_signal_inputs_anchor
    out = {}
    t12 = _mk_tree(os.path.join(root, "b12"), src, "cur12", asof)
    a12 = build_signal_inputs_anchor(t12, asof)
    t50 = _mk_tree(os.path.join(root, "b50"), src, "l50", asof)
    a50 = build_signal_inputs_anchor(t50, asof)
    for tag, anc, live in (("A_anchor50_vs_live50", a50, t50), ("B_anchor12_vs_live50", a12, t50)):
        snap = os.path.join(root, "snap_" + tag)
        os.makedirs(snap, exist_ok=True)
        with open(os.path.join(snap, "signal_inputs_anchor.json"), "w", encoding="utf-8") as f:
            json.dump(anc, f)
        r = drift_check.compare_signal_inputs(snap, live, asof)
        out[tag] = {"n_tail_changed": r["n_tail_changed"], "n_prefix_deep_changed": r["n_prefix_deep_changed"],
                    "n_prefix_sliding_only": r["n_prefix_sliding_only"], "n_cap_evicted": r["n_cap_evicted"],
                    "deep_by_dir": {k: v["n_prefix_deep_changed"] for k, v in r["dirs"].items()
                                    if v["n_prefix_deep_changed"]}}
    # C：在 t50 上模拟 1-05 16:05 刷新（文件是 ND 降序 → 新行插首位、弹末位）
    tC = _mk_tree(os.path.join(root, "b05"), src, "l50", asof)
    aC = build_signal_inputs_anchor(tC, asof)
    snap = os.path.join(root, "snap_C")
    os.makedirs(snap, exist_ok=True)
    with open(os.path.join(snap, "signal_inputs_anchor.json"), "w", encoding="utf-8") as f:
        json.dump(aC, f)
    mod = {"forecast": 0, "fundamentals": 0}
    for kind in ("forecast", "fundamentals"):
        for fn in sorted(os.listdir(os.path.join(tC, "cache", kind))):
            fp = os.path.join(tC, "cache", kind, fn)
            rows = _load(fp)
            if len(rows) < CAP or mod[kind] >= 8:
                continue
            new = dict(rows[0])
            new["NOTICE_DATE"] = "2027-01-05 00:00:00"
            if kind == "forecast":
                new["REPORT_DATE"] = "2026-12-31 00:00:00"
                new["PREDICT_FINANCE"] = "timing_audit_%d" % mod[kind]
            else:
                new["REPORTDATE"] = "2026-12-31"
            rows = [new] + rows[:-1]
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False)
            mod[kind] += 1
    rC = drift_check.compare_signal_inputs(snap, tC, asof)
    out["C_anchor50_then_1-05_refresh"] = {
        "modified": mod, "n_tail_changed": rC["n_tail_changed"],
        "n_prefix_deep_changed": rC["n_prefix_deep_changed"],
        "n_prefix_sliding_only": rC["n_prefix_sliding_only"],
        "n_prefix_changed": rC["n_prefix_changed"],
        "sliding_by_dir": {k: v["n_prefix_sliding_only"] for k, v in rC["dirs"].items()
                           if v["n_prefix_sliding_only"]}}
    shutil.rmtree(root, ignore_errors=True)
    return out


def build(src=SRC, e2e=False):
    cal = sorted(d for d in _load(os.path.join(src, "cache", "bars", "sh000300.json"))["bars"]
                 if isinstance(d, str) and len(d) >= 10)
    uni = _uni(src)
    out = {"src": src, "universe_n": len(uni),
           "loop_conditions": {d: loop_would_refresh(d, src)
                               for d in ("2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04", "2027-01-05")},
           "forecast_cap50_spans_in_service": forecast_cap50_spans(src, set(uni)),
           "forecast_cap50_spans_all": forecast_cap50_spans(src, None),
           "fundamentals_oldest_in_pit_tail_in_service": fundamentals_oldest_in_pit_tail(cal, src, set(uni)),
           "fundamentals_oldest_in_pit_tail_all": fundamentals_oldest_in_pit_tail(cal, src, None)}
    if e2e:
        out["e2e"] = e2e_scenarios(src)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--e2e", action="store_true")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    out = build(e2e=a.e2e)
    print(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        print("[json]", a.json, file=sys.stderr)


if __name__ == "__main__":
    main()
