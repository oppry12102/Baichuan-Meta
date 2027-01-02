#!/usr/bin/env python3
"""tail_coverage_audit.py —— 「尾窗指纹」到底盖不盖得住信号真正读的行？（只读诊断，2027-01-02 元工 be32）

背景
    b823 在 `code/snapshot_day.py` 给 signal_inputs_anchor 加了「尾窗指纹」TAIL_K：
      cache/val 132 行 / cache/forecast 9 行 / cache/fundamentals 9 行（按 date|NOTICE_DATE 排序取最后 K 行）。
    目的：把「例行窗口滑动」和「信号看得到的行被改写」分开（全前缀 sha 会因滑动天天变）。
    **本脚本只回答一件事**：对每个 (文件, asof) ，信号按各自源码规则会读到的行，是否都在那个 K 行尾窗里？
    只读、只报事实；不读写上游任何文件；不 import 上游信号模块（按源码文本重写规则）。

要点（结论见 reports/notes-yuangong.md §14）
    * cache/fundamentals 的 NOTICE_DATE **不唯一**（实测同日最多 6 行）；而且读它的信号按 **REPORTDATE** 排序取：
        - 810f__quality_income : NOTICE_DATE<asof，按 REPORTDATE 升序取最后 k=8 个有 DEDUCT_RATIO 的行
        - bb4b__net_margin_sq  : 按 REPORTDATE 取最新一行 + 同年度上一季度
        - bb4b__payout_ratio   : 按 REPORTDATE 取最新一条 REPORTDATE 月末为 12 的年报行
      于是「按 NOTICE_DATE 排序的最后 9 行」不是读集的超集（晚披露的旧报告期会掉出尾窗）。
    * 统计口径：asof 取交易日历（sh000600…用两条长 val 文件的 date 并集），行集取 NOTICE_DATE <= asof。
"""
import bisect
import json
import os
import sys
from collections import Counter

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
sys.path.insert(0, LAB)

K = {"cache/fundamentals": 9, "cache/forecast": 9, "cache/val": 132}


def _nd(r):
    return str(r.get("NOTICE_DATE") or r.get("REPORTDATE") or "")[:10]


def _rd(r):
    return str(r.get("REPORTDATE") or "")[:10]


def _cal():
    ds = set()
    for nm in ("sh600004.json", "sh600000.json"):
        p = os.path.join(SRC, "cache/val", nm)
        j = json.load(open(p))
        rows = j.get("rows") if isinstance(j, dict) else j
        ds |= {r["date"][:10] for r in rows if r.get("date")}
    return sorted(ds)


def fund_read_sets(sel, asof):
    """按源码文本复刻三个读 fundamentals 的信号会读到的行（只取行对象，不打分）。"""
    pit = sorted([r for r in sel if _nd(r) < asof], key=_rd)
    out = {}
    vals = [r for r in pit if r.get("DEDUCT_RATIO") is not None]
    out["810f__quality_income"] = vals[-8:]
    nm, po = [], []
    if pit:
        last = pit[-1]
        nm.append(last)
        y, m = _rd(last)[:4], _rd(last)[5:7]
        want = {"06": "03", "09": "06", "12": "09"}.get(m)
        if want:
            for r in reversed(pit[:-1]):
                if _rd(r)[:4] == y and _rd(r)[5:7] == want:
                    nm.append(r)
                    break
        anns = [r for r in pit if _rd(r)[5:10] == "12-31"]
        if anns:
            po.append(max(anns, key=_rd))
    out["bb4b__net_margin_sq"] = nm
    out["bb4b__payout_ratio"] = po
    return out


def tail_nd(sel, k):
    return sorted(sel, key=_nd)[-k:]


def tail_union(sel, k=9, k_rd=10):
    """修法（本脚本验证过）：ND 尾窗(带同日并列整组) ∪ RD 尾窗(带同日并列整组)。"""
    s_nd = sorted(sel, key=_nd)
    s_rd = sorted(sel, key=_rd)
    out, ids = [], set()

    def add(rows):
        for r in rows:
            if id(r) not in ids:
                ids.add(id(r))
                out.append(r)

    if len(s_nd) > k:
        b = _nd(s_nd[-k])
        add([r for r in s_nd if _nd(r) >= b])
    else:
        add(s_nd)
    if len(s_rd) > k_rd:
        b = _rd(s_rd[-k_rd])
        add([r for r in s_rd if _rd(r) >= b])
    else:
        add(s_rd)
    return out


def audit_fundamentals():
    d = os.path.join(SRC, "cache/fundamentals")
    cal = _cal()
    pairs = 0
    miss_cur = Counter()      # 当前 TAIL_K=9（按 NOTICE_DATE）
    miss_union = Counter()
    miss_pairs_cur = 0
    miss_at = {}
    for nm in sorted(os.listdir(d)):
        if not nm.endswith(".json"):
            continue
        rows = json.load(open(os.path.join(d, nm)))
        if not isinstance(rows, list):
            continue
        rows = [r for r in rows if _nd(r)]
        knd = sorted(rows, key=_nd)
        nds = [_nd(r) for r in knd]
        for a in cal:
            k = bisect.bisect_right(nds, a)
            if k == 0:
                continue
            sel = knd[:k]
            read = fund_read_sets(sel, a)
            if not any(read.values()):
                continue
            pairs += 1
            t = tail_nd(sel, K["cache/fundamentals"])
            ids = {id(r) for r in t}
            u = tail_union(sel)
            uids = {id(r) for r in u}
            bad = False
            for sig, rs in read.items():
                m = sum(1 for r in rs if id(r) not in ids)
                if m:
                    miss_cur[sig] += m
                    bad = True
                    miss_at.setdefault(sig, (nm, a, m))
                mu = sum(1 for r in rs if id(r) not in uids)
                if mu:
                    miss_union[sig] += mu
            if bad:
                miss_pairs_cur += 1
    return {"pairs": pairs, "miss_pairs_tail9": miss_pairs_cur,
            "miss_rows_tail9": dict(miss_cur), "miss_rows_union": dict(miss_union),
            "examples": {k: list(v) for k, v in miss_at.items()}}


def audit_forecast():
    """forecast：3f5d WINDOW=40 交易日（全类型）；2ea3 WINDOW=60 交易日但只 NEG 四类。"""
    d = os.path.join(SRC, "cache/forecast")
    cal = _cal()
    NEG = {"首亏", "增亏", "续亏", "预减"}
    nd = lambda r: (r.get("NOTICE_DATE") or "")[:10]
    span_all60, span_neg60, span_all40 = Counter(), Counter(), Counter()
    worst = (0, None)
    for nm in sorted(os.listdir(d)):
        if not nm.endswith(".json"):
            continue
        rows = json.load(open(os.path.join(d, nm)))
        if not isinstance(rows, list) or not rows:
            continue
        rows = sorted(rows, key=nd)
        keys = [nd(r) for r in rows]
        for i, a in enumerate(cal):
            if i < 61:
                continue
            k = bisect.bisect_right(keys, a)
            if k == 0:
                continue
            for W, cnt, neg in ((60, span_all60, False), (60, span_neg60, True), (40, span_all40, False)):
                lo = cal[i - W]
                w = [r for r in rows[:k] if nd(r) > lo and nd(r) < a and (not neg or r.get("PREDICT_TYPE") in NEG)]
                if not w:
                    continue
                mn = min(nd(r) for r in w)
                s = sum(1 for x in keys[:k] if x >= mn)
                cnt[s] += 1
                if not neg and W == 60 and s > worst[0]:
                    worst = (s, (nm, a))
    return {"span_all60": dict(sorted(span_all60.items())),
            "span_neg60": dict(sorted(span_neg60.items())),
            "span_all40": dict(sorted(span_all40.items())),
            "worst_all60": worst}


def main():
    out = {"tail_k": K, "source": SRC}
    out["fundamentals"] = audit_fundamentals()
    out["forecast"] = audit_forecast()
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
