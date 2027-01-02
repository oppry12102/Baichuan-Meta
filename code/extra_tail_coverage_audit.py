#!/usr/bin/env python3
"""extra_tail_coverage_audit.py —— 补充组（extra: d624/ann、d624/ev、signals/*/local_state）的「尾窗指纹」盖不盖得住信号真正读的行？

2027-01-02 元工 be32（§15）。只读诊断，不写上游、不改快照。
背景
    b823 在 code/snapshot_day.py 的 EXTRA_INPUT_GROUPS 给五个补充组加了「点时前缀 + 尾窗」：
        d624/ann  key=date            tail_k=200
        d624/ev   key=date@list0      tail_k=60
        signals/4741__evt_first/local_state   key=date@list0.dict  tail_k=60
        signals/4741__evt_subst/local_state   key=date@list0.dict  tail_k=60
        signals/e62e__ah_premium_chg/local_state  key=date@dates   tail_k=30
    与本仓 §14 对 cache/fundamentals 的审计同问：**按这个 key 排序取的末 K 行，是信号读集的超集吗？**
    结论（本脚本可复算）：**不是**。两类原因：
      (A) 多股票同文件：key 里没有 symbol → 扁平尾窗只是「末 K 行」= 某一天的若干只股票
          （ann_supp 168 行/76 只里 tail-60 只盖 20 只；hk 28024 行/122 只里 tail-30 = 30 只 × 1 天）。
      (B) d624/ann 的读集按「交易日窗口 + 同模板上一次披露」定义（4741__evt_first 的
          「首次披露」= 上一同模板公告距今 >250 交易日才算首发），读集不是「末 K 行」：
          510 个文件里 382 个的读集伸出 tail-200 之外（2,509 行）。
读集按信号源码文本重写，**不 import 上游 signal.py**；交易日历取 cache/bars/sh000300.json。
"""
import bisect
import datetime
import json
import os
import re
import sys
from collections import defaultdict

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
SHARE = os.path.dirname(SRC.rstrip("/"))
sys.path.insert(0, LAB)

ASOF = os.environ.get("EXTRA_AUDIT_ASOF", "2026-12-31")
W_NEW = 80        # 4741__evt_first 首发公告窗口（交易日）
THR_NEW = 250     # 4741__evt_first 「首次披露」回看阈值（交易日）
SMOOTH_K = 20     # 4741 两路分数时间平滑窗口
W_EV = 80         # 两路事件极性窗口
W_SUB = 80        # 4741__evt_subst 实质公告窗口
TAIL_K = {"d624/ann": 200, "d624/ev": 60, "ann_supp": 60, "hk": 30}

_NUM = re.compile(r"\d+")
_PAREN = re.compile(r"[（(][^）)]*[）)]")


def _norm(title):
    """4741__evt_first 的模板归一键（逐字按源码文本）。"""
    k = (title or "").strip()
    if k.startswith("关于"):
        k = k[2:]
    for suf in ("的公告", "公告"):
        if k.endswith(suf):
            k = k[:-len(suf)]
    k = _PAREN.sub("", k)
    k = _NUM.sub("#", k)
    return "".join(k.split())


def _cal():
    p = os.path.join(SRC, "cache/bars/sh000300.json")
    j = json.load(open(p))
    bars = j.get("bars", j) if isinstance(j, dict) else j
    return sorted(k for k in bars if len(k) == 10)


def audit_ann(cal, asof):
    """d624/ann：4741 两路（evt_first / evt_subst）的读集 vs tail-k=200（扁平按 date）。

    读集（4741__evt_first）：
      * 分数是过去 SMOOTH_K 个交易日 raw 的均值；每个 raw 日 gp 看窗口 j∈[gp-W_NEW, gp]
        → 并集 = j ∈ [g0-W_NEW+1, g] = [g-99, g]（g=asof 的交易日索引，g0=g-19）。
      * 每一条窗口内公告还决定「它是否首发」：要看**同模板的上一条**是否存在且 j 差 > THR_NEW。
        → 读集含每条窗口行 + 它同模板的上一条（无论多远）。
      * 4741__evt_subst 的窗口 W_SUB=80 / W_ALL=60 都含在 [g-99,g] 里 → 读集是 evt_first 的子集。
    统计口径与 snapshot_day.extra_input_prefix 一致：sel = 文件内 date <= asof 的全部行。
    """
    d = os.path.join(SHARE, "d624/ann")
    g = bisect.bisect_right(cal, asof) - 1
    out = {"asof": asof, "g_index": g, "tail_k": TAIL_K["d624/ann"], "files": 0,
           "read_rows": 0, "depth_p50": None, "depth_p90": None, "depth_max": 0,
           "files_miss_tail": 0, "rows_miss_tail": 0,
           "by_k": {}, "by_date_window_days": {}, "worst": None}
    depths = []
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        rows = json.load(open(os.path.join(d, fn)))
        recs = [((r.get("date") or "")[:10], _norm(r.get("title") or "")) for r in rows]
        recs = [x for x in recs if x[0] and x[0] <= asof]
        recs.sort(key=lambda x: x[0])
        n = len(recs)
        if not n:
            continue
        out["files"] += 1
        jdx = [bisect.bisect_left(cal, x[0]) for x in recs]
        vdx = [bisect.bisect_right(cal, x[0]) for x in recs]
        pos = defaultdict(list)
        for i, (dt, kk) in enumerate(recs):
            pos[kk].append(i)
        read = set()
        for i in range(n):
            if vdx[i] <= g and g - 99 <= jdx[i] <= g:   # epoch 可见、落在平滑窗口并集内
                read.add(i)
                lst = pos[recs[i][1]]
                p = bisect.bisect_left(lst, i)
                if p > 0:
                    read.add(lst[p - 1])                  # 同模板上一条（判『首发』用）
        if not read:
            continue
        out["read_rows"] += len(read)
        depth = n - min(read)
        depths.append(depth)
        out["depth_max"] = max(out["depth_max"], depth)
        if depth > TAIL_K["d624/ann"] and (out["worst"] is None or depth > out["worst"][0]):
            out["worst"] = [depth, fn, n]
        for K in (200, 300, 400, 500, 600):
            tail = set(range(max(0, n - K), n))
            m = sum(1 for i in read if i not in tail)
            e = out["by_k"].setdefault(str(K), {"files_miss": 0, "rows_miss": 0})
            if m:
                e["files_miss"] += 1
                e["rows_miss"] += m
                if K == 200:
                    out["files_miss_tail"] += 1
                    out["rows_miss_tail"] += m
        for D in (360, 540, 730):
            cut = (datetime.date.fromisoformat(asof) - datetime.timedelta(days=D)).isoformat()
            m = sum(1 for i in read if recs[i][0] < cut)
            e = out["by_date_window_days"].setdefault(str(D), {"files_miss": 0, "rows_miss": 0})
            if m:
                e["files_miss"] += 1
                e["rows_miss"] += m
    depths.sort()
    if depths:
        out["depth_p50"] = depths[len(depths) // 2]
        out["depth_p90"] = depths[int(0.9 * len(depths))]
    return out


def audit_ev(cal, asof):
    """d624/ev：两路 4741 事件极性项只读 age∈[0,80) 交易日的行（W_EV=80）→ 读集 = j∈[g-79,g] 且 date<asof。"""
    d = os.path.join(SHARE, "d624/ev")
    g = bisect.bisect_right(cal, asof) - 1
    K = TAIL_K["d624/ev"]
    out = {"asof": asof, "tail_k": K, "files": 0, "read_rows": 0, "max_read_rows": 0,
           "files_miss_tail": 0, "rows_miss_tail": 0}
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        j = json.load(open(os.path.join(d, fn)))
        rows = j.get("ev") if isinstance(j, dict) else j
        rows = [r for r in (rows or []) if r and str(r[0])[:10] and str(r[0])[:10] < asof]
        rows.sort(key=lambda r: str(r[0])[:10])
        n = len(rows)
        out["files"] += 1
        read = [i for i in range(n) if g - 79 <= bisect.bisect_left(cal, str(rows[i][0])[:10]) <= g]
        if not read:
            continue
        out["read_rows"] += len(read)
        out["max_read_rows"] = max(out["max_read_rows"], len(read))
        tail = set(range(max(0, n - K), n))
        m = sum(1 for i in read if i not in tail)
        if m:
            out["files_miss_tail"] += 1
            out["rows_miss_tail"] += m
    return out


def audit_ann_supp(asof):
    """signals/4741__*/local_state/ann_supp.json：{sym: [[date,title],...]}（扁平 key=date@list0.dict）。

    信号按 sym 取 `_supp_ann(sym)` = 该股全部补充公告（date<asof 才算），再看窗口与首发。
    读集：每只股票 date<asof 的全部行（因为「同模板上一条」需要在**该股自己的**全历史里找）。
    对比：扁平尾窗（snapshot 现状）vs 每股尾窗。
    """
    out = {"asof": asof, "flat_tail_k": TAIL_K["ann_supp"], "per_symbol_tail_k": {}}
    base = os.path.join(SRC, "signals/4741__evt_first/local_state/ann_supp.json")
    obj = json.load(open(base))
    flat = []
    for sym in sorted(obj):
        for r in (obj[sym] or []):
            if isinstance(r, (list, tuple)) and r:
                flat.append((str(r[0])[:10], sym, r[1] if len(r) > 1 else None))
    sel = sorted([x for x in flat if x[0] <= asof], key=lambda x: (x[0], x[1]))
    read_flat = [x for x in sel if x[0] < asof]        # date<asof 才可见（点时纪律）
    out["n_symbols_total"] = len(obj)
    out["n_rows_prefix"] = len(sel)
    out["n_rows_read"] = len(read_flat)
    out["n_symbols_read"] = len({x[1] for x in read_flat})
    tail = sel[-TAIL_K["ann_supp"]:]
    cov = {(x[0], x[1], x[2]) for x in tail}
    out["flat_tail_rows_covered"] = sum(1 for x in read_flat if x in cov)
    out["flat_tail_symbols_covered"] = len({x[1] for x in tail} & {x[1] for x in read_flat})
    for k in (5, 8, 10, 12):
        miss = sum(max(0, sum(1 for r in (obj[s] or []) if str(r[0])[:10] < asof) - k) for s in obj)
        out["per_symbol_tail_k"][str(k)] = {"rows_miss": miss}
    out["per_symbol_max_rows"] = max(
        (sum(1 for r in (obj[s] or []) if str(r[0])[:10] < asof) for s in obj), default=0)
    return out


def audit_hk(cal, asof):
    """signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json：{code:{dates:[],closes:[]}}（扁平 key=date@dates）。

    信号读法（e62e 源码）：K=10 期、每期 W=20 交易日前后的 H 收盘
      → 每期需要 _hff(cal[idx-1]) 与 _hff(cal[idx-1-W]) 两根（date <= d 的最后一根）
      → 每 code 读集 = 这 20 个日期的「<=d 最后一根」，最深到第 (K-1) 期的 cal[idx-1-W]。
    对比：扁平尾窗（现状，按日期排）vs 每 code 尾窗。
    """
    p = os.path.join(SRC, "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json")
    hk = json.load(open(p))
    g = bisect.bisect_right(cal, asof) - 1
    W, K = 20, 10
    out = {"asof": asof, "flat_tail_k": TAIL_K["hk"], "n_codes": len(hk)}
    flat = []
    need = defaultdict(set)
    for code, v in hk.items():
        ds = [str(x)[:10] for x in v.get("dates") or []]
        for i, d in enumerate(ds):
            flat.append((d, code, i))
        for back in range(K):
            idx = g - back
            if idx - W - 1 < 0:
                continue
            for dd in (cal[idx - 1], cal[idx - 1 - W]):
                i = bisect.bisect_right(ds, dd) - 1
                if i >= 0:
                    need[code].add(i)
    sel = sorted([x for x in flat if x[0] <= asof], key=lambda x: (x[0], x[1], x[2]))
    tail = {(x[1], x[2]) for x in sel[-TAIL_K["hk"]:]}
    tot = sum(len(s) for s in need.values())
    cov = sum(1 for c, s in need.items() for i in s if (c, i) in tail)
    out["needed_rows"] = tot
    out["flat_tail_rows_covered"] = cov
    out["flat_tail_dates"] = sorted({sel[-1][0]}) if sel else []
    out["flat_tail_codes"] = len({x[1] for x in sel[-TAIL_K["hk"]:]})
    out["per_code_tail_k"] = {}
    for k in (10, 20, 30):
        miss = sum(1 for c, s in need.items() for i in s if i < len(hk[c]["dates"]) - k)
        out["per_code_tail_k"][str(k)] = {"rows_miss": miss}
    out["max_needed_suffix_depth"] = max(
        (len(hk[c]["dates"]) - min(s) for c, s in need.items() if s), default=0)
    return out


def main():
    cal = _cal()
    out = {"asof": ASOF, "source": SRC,
           "d624/ann": audit_ann(cal, ASOF),
           "d624/ev": audit_ev(cal, ASOF),
           "ann_supp(4741)": audit_ann_supp(ASOF),
           "hk_qfq_recent(e62e)": audit_hk(cal, ASOF)}
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
