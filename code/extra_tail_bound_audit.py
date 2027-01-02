#!/usr/bin/env python3
"""extra_tail_bound_audit.py —— b823 34386ca 落地的 extra 尾窗 K 值：**结构上界**复核（只读）。

背景
    §15（be32 b7ac192）发现 `extra:` 五组的扁平尾窗盖不住信号读集；5c41 的
    `code/extra_tail_margin_audit.py` 在 249 个 asof（2025-12-24…2026-12-31）上扫描，
    给出 hk per-code **k=40**、d624/ev **k=60**；b823 34386ca 已按此落地
    （d624/ann 与 ann_supp 改全可见前缀、hk per-code 尾窗 40、ev 60 保持）。
    本脚本做三件**独立复核**（读集按信号源码文本重写，不 import 上游 signal.py）：

      1) **hk per-code k=40 有可证明的余量（不是「刚好够」）**。
         e62e 每期读 `cal[idx-1]` 与 `cal[idx-1-W]`（K=10 期、W=20）两个 **A 股交易日**，
         各取「<= 该日的最后一根 H 线」（`_hff`）。最老参考日 = `cal[g-1-(K-1)-W] = cal[g-30]`；
         最老读行 = 最后一条 `date <= cal[g-30]` 的 H 线（记 hd），其余参考日都更晚 →
         **depth = n - i_oldest = #H行∈[hd, asof] = 1 + #H行∈(cal[g-30], asof]**（(hd, cal[g-30]] 内
         按定义没有 H 行；与 STALE_DAYS 陈旧判定无关——陈旧只会让这根行更早、depth 更小）。
         H 线只落在工作日（实测 28,024 行里周末行 = 0；HK-only 日 = A 休 H 开的工作日）→
         **depth <= 1 + #工作日∈(cal[g-30], asof]**，这个上界**只取决于 A 股日历**，
         与 H 股日历无关。2017-2026 全部 A 日历（2,398 个 asof）上最大 = **38**（2019-02-11）。
         → k=40 对日历里**任何** asof 都不漏，结构余量 2；数据期实测/精确上界 = 36
         （2026-10-08 / 00168，与 5c41 一致）。
         前提只有一条：**H 线不落在周末**。脚本每次都核这一条（weekend_rows>0 → 上界失效）。

      2) **d624/ev k=60**：按**尾窗口径**（`date<=asof` 的全部行，含 asof 当天行）全历史扫描
         510 文件 × 全部 asof（949,909 个 (asof,file) 对，不是抽 20 个）。
         读集 = `date ∈ (cal[g-100], asof)`：两路都要求 `j >= g-99`（j = 公告日对应交易日下标，
         非交易日公告取**下一交易日**下标）→ 交易日公告 `d >= cal[g-99]`、非交易日公告
         `d > cal[g-100]`；取并集（超集）。实测最大深度 41（尾窗口径）/ 41（读行口径），
         与 5c41 的 40 不矛盾：5c41 数的是**单个 raw 日**（age<80 @ gp=g），这里是 20 个平滑日
         的并集（超集）。

      3) **读数纪律（hk 组有封顶滑动，与 d624/ann 不同）**：hk 快照由
         `/data/share/e62e/refresh_ah_snapshot.py` 维护，**每 code KEEP=250 行**且整文件重写 →
         某个 asof 的 per-code 尾窗（40 行）只能被核到 `KEEP-k = 210` 个 H 交易日为止；
         再往后不是「没修订」，而是**证据已被挤出文件**（live n_rows < anchor n_rows 且
         live first_date > anchor first_date）。asof=2026-12-31 的可核期限约到 2027-11-08。
         这与 d624/ann（停更、无滑动）不同：hk 组**有**封顶滑动，却不在
         WINDOW_EVICTS_BENIGN 里 → 届时 drift_check 会把它记成 tail_changed。

      4) `ann_supp_state.json`（补充源覆盖推进状态）不是行列表 → 前缀恒为 sha256("[]")：
         covered_through 推进与否在 signal_inputs 里**没有点时指纹**（只报 n_file_changed）。

用法
    python3 code/extra_tail_bound_audit.py            # 人读摘要（只读，不写任何文件）
    python3 code/extra_tail_bound_audit.py --json     # 机器可读
    python3 code/extra_tail_bound_audit.py --fund     # 另加 cache/fund 可见行独立复算（约 10s）
"""
import argparse
import bisect
import datetime
import hashlib
import json
import os
import sys
from collections import Counter

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
SHARE = os.path.dirname(SRC.rstrip("/"))

K_PERIODS = 10   # e62e 分数平滑期数（signal.py: K）
W_A = 20         # e62e 溢价变化窗口（signal.py: W）
SMOOTH_K = 20    # 4741 两路分数时间平滑
W_EV = 80        # 4741 事件窗口
HK_KEEP = 250    # /data/share/e62e/refresh_ah_snapshot.py: KEEP
HK_TAIL_K = 40   # b823 34386ca 落地的 per-code 尾窗
EV_TAIL_K = 60   # b823 34386ca 保持的 d624/ev 尾窗


def load_cal(src=SRC):
    """完整 A 股交易日历（只读日期键；与 4741/e62e 源码同一份 cache/bars/sh000300.json）。"""
    with open(os.path.join(src, "cache", "bars", "sh000300.json"), encoding="utf-8") as f:
        j = json.load(f)
    bars = j.get("bars", j) if isinstance(j, dict) else j
    return sorted(str(k)[:10] for k in bars if len(str(k)) >= 10)


def weekdays_incl(d0, d1):
    """[d0, d1] 之间的自然工作日数（含两端）。"""
    n = 0
    d = d0
    while d <= d1:
        if d.weekday() < 5:
            n += 1
        d += datetime.timedelta(days=1)
    return n


def weekdays_excl(d0, d1):
    """(d0, d1] 之间的自然工作日数（不含 d0、含 d1）。"""
    return weekdays_incl(d0 + datetime.timedelta(days=1), d1)


def oldest_ref_index(g):
    """最老参考日的日历下标 = g-1-(K-1)-W；越界返回 None（信号自己会 break）。"""
    i = g - 1 - (K_PERIODS - 1) - W_A
    return i if i >= 0 else None


def hk_structural_bound(cal):
    """depth <= 1 + #工作日∈(cal[g-30], asof] —— 只取决于 A 股日历。"""
    best = (0, None, None)
    dist = Counter()
    n = 0
    for g in range(len(cal)):
        i = oldest_ref_index(g)
        if i is None:
            continue
        n += 1
        b = 1 + weekdays_excl(datetime.date.fromisoformat(cal[i]), datetime.date.fromisoformat(cal[g]))
        dist[b] += 1
        if b > best[0]:
            best = (b, cal[g], cal[i])
    return {"n_asofs": n, "max_bound": best[0], "worst_asof": best[1], "worst_oldest_ref": best[2],
            "distribution": {str(k): dist[k] for k in sorted(dist)},
            "tail_k": HK_TAIL_K, "margin": HK_TAIL_K - best[0],
            "formula": "depth = 1 + #H行∈(cal[g-30], asof] <= 1 + #工作日∈(cal[g-30], asof]",
            "note": "最老读行 = 最后一条 date<=cal[g-30] 的 H 线 → (最老读行, cal[g-30]] 内按定义无 H 行；"
                    "STALE_DAYS 陈旧判定不放大 depth（陈旧只会让最老读行更早）。"
                    "上界前提：H 线只落在工作日（由 main 的 weekend_rows 核）。"}


def hk_exact_bound(cal, hkdates, asofs):
    """用真实 H 日历的精确值：1 + #H 交易日 ∈ (cal[g-30], asof]。"""
    best = (0, None, None)
    over = 0
    for asof in asofs:
        g = bisect.bisect_right(cal, asof) - 1
        i = oldest_ref_index(g)
        if i is None or cal[g] != asof:
            continue
        b = (bisect.bisect_right(hkdates, asof)
             - bisect.bisect_right(hkdates, cal[i]) + 1)
        if b > best[0]:
            best = (b, asof, cal[i])
        if b > HK_TAIL_K:
            over += 1
    return {"n_asofs": len(asofs), "max_bound": best[0], "worst_asof": best[1],
            "worst_oldest_ref": best[2], "asofs_over_tail_k": over, "tail_k": HK_TAIL_K,
            "formula": "1 + #H交易日∈(cal[g-30], asof]"}


def hk_observed_depth(cal, hk, asofs):
    """逐 code 复算真实读集深度（与 5c41 的 36 交叉核对）。读集按 e62e 源码文本重写。"""
    worst = (0, None, None)
    tot = 0
    for asof in asofs:
        g = bisect.bisect_right(cal, asof) - 1
        if cal[g] != asof:
            continue
        for code, v in hk.items():
            ds = [str(x)[:10] for x in (v.get("dates") or [])]
            n = bisect.bisect_right(ds, asof)
            if n == 0:
                continue
            need = set()
            for back in range(K_PERIODS):
                idx = g - back
                if idx - W_A - 1 < 0:
                    continue
                for dd in (cal[idx - 1], cal[idx - 1 - W_A]):
                    i = bisect.bisect_right(ds, dd) - 1
                    if i >= 0:
                        need.add(i)
            if not need:
                continue
            tot += len(need)
            d = n - min(need)
            if d > worst[0]:
                worst = (d, asof, code)
    return {"max_depth": worst[0], "worst_asof": worst[1], "worst_code": worst[2],
            "read_rows_total": tot, "tail_k": HK_TAIL_K, "margin": HK_TAIL_K - worst[0]}


def hk_eviction_horizon(hkdates, keep=HK_KEEP, k=HK_TAIL_K, asof=None):
    """每 code 只留 keep 行 → 某 asof 的 per-code 尾窗（k 行）还能被核多少个 H 交易日。"""
    horizon = keep - k
    span = None
    if len(hkdates) >= 2:
        d0 = datetime.date.fromisoformat(hkdates[0])
        d1 = datetime.date.fromisoformat(hkdates[-1])
        span = (d1 - d0).days / float(len(hkdates) - 1)   # 每个 H 交易日的平均自然日跨度
    out = {"keep": keep, "tail_k": k, "horizon_hk_trading_days": horizon,
           "hk_days_observed": len(hkdates),
           "calendar_days_per_hk_day": round(span, 3) if span else None,
           "approx_calendar_days": int(round(horizon * span)) if span else None,
           "note": "超过 horizon 后该 asof 的尾窗行被挤出文件 → drift_check 报 tail_changed/n_rows 减少 "
                   "是「证据没了」，不是「被改写」；分清办法：live n_rows < anchor n_rows 且 "
                   "live first_date > anchor first_date（挤出）vs 行数不变而 sha 变（改写）"}
    if asof and span:
        out["asof"] = asof
        out["approx_until"] = (datetime.date.fromisoformat(asof)
                               + datetime.timedelta(days=out["approx_calendar_days"])).isoformat()
    return out


def ev_depth_scan(cal, ev_dir, tail_k=EV_TAIL_K):
    """d624/ev：全历史扫描「尾窗口径」深度。读集 = date ∈ (cal[g-100], asof)。"""
    # 读行条件（两路）：j = pos.get(d) 或 bisect_left(cal, d)（非交易日公告取下一交易日），
    # 需 j >= g-99 且可见（date < asof）。
    #   * d 是交易日：j = index(d) >= g-99 ⇔ d >= cal[g-99]；
    #   * d 是非交易日：j = 下一交易日下标 >= g-99 ⇔ d > cal[g-100]。
    # 取并集（超集）→ **d > cal[g-100] 且 d < asof**。
    lo_off = SMOOTH_K + W_EV              # 100
    best = (0, None, None)
    best_read = (0, None, None)
    over = []
    n_files = 0
    n_pairs = 0
    for fn in sorted(os.listdir(ev_dir)):
        if not fn.endswith(".json"):
            continue
        n_files += 1
        with open(os.path.join(ev_dir, fn), encoding="utf-8") as f:
            obj = json.load(f)
        rows = (obj.get("ev") if isinstance(obj, dict) else obj) or []
        ds = sorted(str(r[0])[:10] for r in rows if r and str(r[0])[:10])
        if not ds:
            continue
        for g in range(lo_off, len(cal)):
            asof = cal[g]
            n = bisect.bisect_right(ds, asof)            # 尾窗末端 = date<=asof 的全部行
            if n == 0:
                continue
            lo = bisect.bisect_right(ds, cal[g - lo_off])   # 第一条 d > cal[g-100]
            hi = bisect.bisect_left(ds, asof)               # d < asof 的条数
            n_pairs += 1
            depth = n - lo
            n_read = max(0, hi - lo)
            if depth > best[0]:
                best = (depth, asof, fn)
            if n_read > best_read[0]:
                best_read = (n_read, asof, fn)
            if depth > tail_k:
                over.append((asof, fn, depth, n_read))
    over.sort(key=lambda x: -x[2])
    return {"n_files": n_files, "n_asof_file_pairs": n_pairs, "tail_k": tail_k,
            "max_depth": best[0], "worst_asof": best[1], "worst_file": best[2],
            "max_read_rows": best_read[0], "worst_read_asof": best_read[1],
            "worst_read_file": best_read[2],
            "margin": tail_k - best[0], "n_over_tail_k": len(over),
            "over_tail_k_top": over[:10],
            "read_window": f"date ∈ (cal[g-{lo_off}], asof)（4741 两路 SMOOTH_K={SMOOTH_K} × W_EV={W_EV}："
                           f"j>=g-{lo_off - 1}；非交易日公告取下一交易日下标 → d>cal[g-{lo_off}]）",
            "note": "深度按尾窗口径（含 asof 当天行，故 >= 读行口径，至多多 1）；"
                    "ann_supp 派生的事件不在 d624/ev 里，由 ann_supp.json 的全可见前缀覆盖"}


def fund_visible_recount(fund_dir, asof):
    """cache/fund 各文件「date<=asof 的行数」独立复算（与 b823 锚点的 n_rows 对照）。"""
    out = {}
    for fn in sorted(os.listdir(fund_dir)):
        if not fn.endswith(".json"):
            continue
        with open(os.path.join(fund_dir, fn), encoding="utf-8") as f:
            obj = json.load(f)
        parts = {}
        if isinstance(obj, dict) and obj and all(isinstance(v, list) for v in obj.values()):
            parts = {str(s): v for s, v in obj.items()}
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k == "generated" or not isinstance(v, dict):
                    continue
                for s, x in v.items():
                    if isinstance(x, list):
                        parts[f"{k}.{s}"] = x
        n = 0
        for rows in parts.values():
            for r in rows:
                d = str(r[0])[:10] if isinstance(r, (list, tuple)) and r else ""
                if len(d) == 10 and d <= asof:
                    n += 1
        out[fn] = n
    return out


def ann_supp_state_audit(asof, src=SRC):
    """`ann_supp_state.json`（补充源覆盖推进状态）在锚点里的可见性（只读；借用 b823 的单一口径）。

    该文件不是行列表 → `extra_input_prefix` 的前缀恒为 sha256("[]")、n_rows=0；
    整文件 sha 每次跑都变（last_run_at）→ **covered_through 没有点时指纹**：
    补充源「没推进 / 停在旧窗口」与「正常推进」在 signal_inputs 里不可区分（只有 n_file_changed）。
    """
    if LAB not in sys.path:
        sys.path.insert(0, LAB)
    from code.snapshot_day import extra_input_prefix  # 只读；b823 的单一口径
    out = {"asof": asof, "empty_list_sha256": hashlib.sha256(b"[]").hexdigest(), "files": {}}
    for sid in ("4741__evt_first", "4741__evt_subst"):
        p = os.path.join(src, "signals", sid, "local_state", "ann_supp_state.json")
        if not os.path.isfile(p):
            out["files"][sid] = None
            continue
        pre = extra_input_prefix(p, "signals/%s/local_state" % sid, asof) or {}
        try:
            with open(p, encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError):
            st = {}
        out["files"][sid] = {
            "prefix_sha256": pre.get("sha256"), "prefix_n_rows": pre.get("n_rows"),
            "prefix_is_empty_list": pre.get("sha256") == out["empty_list_sha256"],
            "covered_through": st.get("covered_through"), "last_run_at": st.get("last_run_at"),
            "last_window": st.get("last_window"), "errors": st.get("errors"),
            "truncated": st.get("truncated"), "backfill_pending": st.get("backfill_pending")}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fund", action="store_true")
    ap.add_argument("--asof", default="2026-12-31")
    a = ap.parse_args()
    cal = load_cal()
    with open(os.path.join(SRC, "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json"),
              encoding="utf-8") as f:
        hk = json.load(f)
    hkdates = sorted({str(d)[:10] for v in hk.values() for d in (v.get("dates") or [])})
    weekend = sum(1 for d in hkdates if datetime.date.fromisoformat(d).weekday() >= 5)
    asofs = [d for d in cal if d >= hkdates[0]] if hkdates else []
    out = {"cal": {"n": len(cal), "first": cal[0], "last": cal[-1]},
           "hk": {"n_codes": len(hk), "n_hk_days": len(hkdates), "weekend_rows": weekend,
                  "bound_assumption_ok": weekend == 0,
                  "bound_assumption": "结构上界以「H 线只落在工作日」为前提；weekend_rows>0 时该前提不成立，"
                                      "上界失效（只能靠 observed 口径）",
                  "first": hkdates[0] if hkdates else None, "last": hkdates[-1] if hkdates else None,
                  "structural_bound": hk_structural_bound(cal),
                  "exact_bound_data_period": hk_exact_bound(cal, hkdates, asofs),
                  "observed": hk_observed_depth(cal, hk, asofs),
                  "eviction_horizon": hk_eviction_horizon(hkdates, asof=a.asof)},
           "d624_ev": ev_depth_scan(cal, os.path.join(SHARE, "d624", "ev")),
           "ann_supp_state": ann_supp_state_audit(a.asof)}
    if a.fund:
        out["fund_visible_rows"] = fund_visible_recount(os.path.join(SRC, "cache", "fund"), a.asof)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    sb = out["hk"]["structural_bound"]
    eb = out["hk"]["exact_bound_data_period"]
    ob = out["hk"]["observed"]
    ev = out["d624_ev"]
    print("[hk per-code k=%d] 结构上界 = 1 + 工作日(cal[g-30], asof]；全 A 日历 %d 个 asof 最大 = %d"
          "（%s，最老参考日 %s）→ 结构余量 %d"
          % (HK_TAIL_K, sb["n_asofs"], sb["max_bound"], sb["worst_asof"], sb["worst_oldest_ref"],
             sb["margin"]))
    print("  分布: %s" % sb["distribution"])
    print("  数据期精确值 = %d（%s）  观测最大深度 = %d（%s %s）→ 实测余量 %d；超过 k 的 asof 数 %d"
          % (eb["max_bound"], eb["worst_asof"], ob["max_depth"], ob["worst_asof"], ob["worst_code"],
             ob["margin"], eb["asofs_over_tail_k"]))
    print("  周末 H 行 = %d / %d 个 H 交易日（上界前提%s）"
          % (weekend, out["hk"]["n_hk_days"], "成立" if out["hk"]["bound_assumption_ok"] else "**不成立**"))
    eh = out["hk"]["eviction_horizon"]
    print("  封顶滑动：KEEP=%d → asof=%s 的尾窗只可核到约 %s（%d 个 H 交易日）"
          % (eh["keep"], a.asof, eh.get("approx_until"), eh["horizon_hk_trading_days"]))
    print("[d624/ev k=%d] %d 文件 × %d (asof,file) → 最大深度 %d（%s %s）余量 %d；超过 k 的对数 %d"
          % (ev["tail_k"], ev["n_files"], ev["n_asof_file_pairs"], ev["max_depth"],
             ev["worst_asof"], ev["worst_file"], ev["margin"], ev["n_over_tail_k"]))
    print("  读行数口径（d<asof）最大 = %d（%s %s）" % (ev["max_read_rows"], ev["worst_read_asof"],
                                              ev["worst_read_file"]))
    for sid, st in out["ann_supp_state"]["files"].items():
        if st:
            print("[ann_supp_state %s] 前缀=空表(%s) n_rows=%d → covered_through=%s 无点时指纹"
                  % (sid, st["prefix_is_empty_list"], st["prefix_n_rows"], st["covered_through"]))
    if a.fund:
        print("[cache/fund 可见行 date<=%s] %s" % (a.asof, out["fund_visible_rows"]))


if __name__ == "__main__":
    main()
