#!/usr/bin/env python3
"""ann_supp_freshness.py —— 4741 补充公告源的新鲜度（只读，元工 be32，2027-01-02 §17）。

为什么需要它
    4741__evt_first / 4741__evt_subst（12-31 权重合计约 0.038）靠 signals/<sid>/local_state/ann_supp.json
    才能看到 2026-12-31 之后的公告（共享库 /data/share/d624 已停更）。维护它的是
    stock-live/research_4741_ann_supp_fetch.py（工作日 13:40 跑，watchdog 14:10/14:40 各重试一次）；
    只有「universe 内全部股票拉取成功且无截断」才把 ann_supp_state.json 的 covered_through 推到窗口末日，
    否则保持不动（下轮重拉同一窗口）。
    **signal.py 不读 state 文件**（只读 ann_supp.json）→ state 变不变都不改分；于是 b823 6726abc 的
    drift_check 新计数器 n_state_changed（去易变字段后的整对象 sha）在每个工作日都会是 2：
    last_window / added / covered_through 每轮重写。它**分不清「正常推进」与「连续三天全失败、源停更」**。
    本脚本只回答一件事：补充源现在是不是新鲜的。

判据（全部只读、可复算；不猜、不补）
    FRESH    covered_through >= asof（asof 日 22:20 核：13:40 那轮已成功跑到当天）
    STALE    covered_through <  asof 且无错误字段（fetch 没跑/全失败 → 窗口没有推进）
    ERROR    errors>0 或 truncated>0 或 backfill_pending 非空（当轮有股票没拉全）
    UNKNOWN  state 文件缺 / 无 covered_through / 结构不认得
    另报 ann_supp.json 的最大公告日、行数、股票数（旁证，**不作判据**：披露时点决定最大日可能是
    asof 或 asof−1，不能拿它推「漏了」）。

用法
    python3 code/ann_supp_freshness.py [asof] [--json]     # 默认 asof=cache/bars 日历的最后一日
"""
import argparse
import json
import os
import sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
SIDS = ("4741__evt_first", "4741__evt_subst")
ERR_FIELDS = ("errors", "truncated")          # >0 即当轮有股票没拉全
LIST_FIELDS = ("backfill_pending",)           # 非空即还有长历史回补挂着


def load_cal(src=SRC):
    """完整交易日历（只读日期键；与 4741/e62e 源码同一份 cache/bars/sh000300.json）。"""
    with open(os.path.join(src, "cache", "bars", "sh000300.json"), encoding="utf-8") as f:
        j = json.load(f)
    bars = j.get("bars", j) if isinstance(j, dict) else j
    return sorted(str(k)[:10] for k in bars if len(str(k)) >= 10)


def _read_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def classify(state, asof):
    """→ (status, reasons)。判据见模块 docstring；只看字段，不读 ann_supp.json。"""
    if not isinstance(state, dict):
        return "UNKNOWN", ["state 文件缺失或不是 JSON 对象"]
    reasons = []
    status = "FRESH"
    for k in ERR_FIELDS:
        v = state.get(k)
        if isinstance(v, (int, float)) and v > 0:
            status = "ERROR"
            reasons.append("%s=%s" % (k, v))
    for k in LIST_FIELDS:
        v = state.get(k)
        if isinstance(v, (list, tuple, dict)) and len(v) > 0:
            status = "ERROR"
            reasons.append("%s=%d 项" % (k, len(v)))
    covered = state.get("covered_through")
    if not isinstance(covered, str) or len(covered) < 10:
        return "UNKNOWN", reasons + ["无 covered_through"]
    if covered >= asof:
        reasons.append("covered_through=%s >= asof" % covered)
    else:
        if status != "ERROR":
            status = "STALE"
        reasons.append("covered_through=%s < asof=%s" % (covered, asof))
    return status, reasons


def supp_evidence(src, sid):
    """ann_supp.json 的旁证：最大公告日 / 行数 / 股票数（不作判据）。"""
    p = os.path.join(src, "signals", sid, "local_state", "ann_supp.json")
    obj = _read_json(p)
    if not isinstance(obj, dict):
        return {"available": False, "path": p}
    n_rows = 0
    mx = None
    for rows in obj.values():
        if not isinstance(rows, list):
            continue
        for r in rows:
            if isinstance(r, (list, tuple)) and r and str(r[0])[:10]:
                n_rows += 1
                d = str(r[0])[:10]
                if mx is None or d > mx:
                    mx = d
    return {"available": True, "path": p, "n_rows": n_rows, "n_syms": len(obj), "max_date": mx}


def audit(asof=None, src=SRC):
    cal = load_cal(src)
    if asof is None:
        asof = cal[-1]
    out = {"asof": asof, "src": src, "files": {}, "status": "FRESH"}
    for sid in SIDS:
        p = os.path.join(src, "signals", sid, "local_state", "ann_supp_state.json")
        st = _read_json(p)
        status, reasons = classify(st, asof)
        row = {"status": status, "reasons": reasons, "state_path": p,
               "state": st, "supp": supp_evidence(src, sid)}
        out["files"][sid] = row
    order = ("FRESH", "STALE", "ERROR", "UNKNOWN")
    out["status"] = max((r["status"] for r in out["files"].values()), key=order.index)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof", nargs="?")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    out = audit(a.asof)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    print("[ann_supp 新鲜度] asof=%s 总体=%s（只读）" % (out["asof"], out["status"]))
    for sid, r in out["files"].items():
        st = r["state"] if isinstance(r["state"], dict) else {}
        sp = r["supp"]
        print("  %s: %s" % (sid, r["status"]))
        print("     %s" % "；".join(r["reasons"]))
        print("     last_run_at=%s  last_window=%s  added=%s" % (
            st.get("last_run_at"), st.get("last_window"), st.get("added")))
        if sp.get("available"):
            print("     ann_supp.json: %d 行 / %d 只 / 最大公告日 %s（旁证，不作判据）"
                  % (sp["n_rows"], sp["n_syms"], sp["max_date"]))
        else:
            print("     ann_supp.json 不可读：%s" % sp.get("path"))
    if out["status"] != "FRESH":
        print("  → 处置：FRESH 之外都先看 stock-live/research/ann_supp_watchdog.log 与 fetch 日志；"
              "不要改判据、不要补数据（那是 4741 维护者的管线）。")


if __name__ == "__main__":
    main()
