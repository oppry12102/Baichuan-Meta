#!/usr/bin/env python3
"""fund_tail_k_exact_audit.py —— cache/fund 六个 per-symbol 尾窗 K 值的**按读者语义精确**读深复核（只读，元探 5c41，2027-01-02）

为什么
    b823 6726abc（第九次呼吸）给 `cache/fund` 六个文件加了 per-symbol 尾窗，k = 「读深实测 + 10」：
    fflow 70 / rzrq 31 / orghold 17 / holder_num 17 / top10_hold 13 / cashflow_bs 20，
    依据是他新写的 `code/fund_read_depth_scan.py`（全历史 1941 个 asof）。
    本脚本**独立**按 6 路读者 signal.py 的源码语义重算读深，并与他的 k 值对照，回答两件事：
      1) 他的 k 有没有**余量**（前两次 K 值都栽在「刚好 0 漏」：forecast k=9、hk k=30）；
      2) `cap_evicted`（行数减少 + 尾窗未变 ⇒ 断言「被挤掉的行全在信号读集之外」）对这六文件是否成立。

发现（2027-01-02）
    `orghold.json` 的读者 `810f__inst_flow` / `810f__ind_instflow` 的 `_series(rows, asof, idx)` **逐列**处理：
        v = r[idx];  if v is None: continue      ← 每类机构（列 1..4）各自跳过 None
    所以「第 k 个非空值」可以落在**很老的行**：某股 48 行里 社保(列 2) 只有 5 个非空值
    （2014-12-31 那一行之后到 2023 年才又有），`ser[-1-4]` 就指向 **index 0**。
    → 真实读深 = **48**（= KEEP_OH 封顶），不是 7。k=17 盖不住；且封顶挤出会**挤掉信号真的在读的行**。
    b823 的 `r_orghold` 只按「可用日 <asof」筛，**没有逐列跳过 None** → 得到 7。

口径（与读者源码逐行对齐；不 import 上游 signal.py，按源码文本重写）
    fflow      : date<asof 的 vis[-20:]/[-5:]/[-60:]（MIN_ROWS=65）→ depth = min(60, nvis)
    rzrq       : date<asof **非 None** 的 ye[-1], ye[-21]（MIN_ROWS=25）→ depth = nvis - ye[-21]
    orghold    : 可用日(REPORT_DATE+法定截止日)<asof **且该列非 None** 的 ser[-1], ser[-1-k]（SPEC 02:1,03:4,04:2,07:1）
    holder_num : NOTICE_DATE<asof、END_DATE 季末、hn>0；每 END_DATE 取最晚公告；读末 6 期（qchg/z/s4）
    top10_hold : NOTICE_DATE<asof、END_DATE 季末；每 END_DATE 取最晚公告；读末 2 期
    cashflow_bs: NOTICE_DATE<asof 非 None；cf/np 取 TTM 需要的 (y,q)/(y-1,4)/(y-1,q) 三键的**最后一行**；ta 取最新一行

用法
    python3 code/fund_tail_k_exact_audit.py              # 人读摘要（只读，默认扫全部 A 股交易日 asof）
    python3 code/fund_tail_k_exact_audit.py --json OUT   # 机器可读
    python3 code/fund_tail_k_exact_audit.py --step 5     # 抽样 asof（更快；默认 1 = 全量）
"""
import argparse
import bisect
import collections
import datetime as dt
import json
import os
import sys
import time

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
FUND = os.path.join(SRC, "cache", "fund")
QE = ("03-31", "06-30", "09-30", "12-31")
LAG = {"03-31": 30, "06-30": 62, "09-30": 31, "12-31": 120}
QS = {"03": 1, "06": 2, "09": 3, "12": 4}
ORG_SPEC = {"02": 1, "03": 4, "04": 2, "07": 1}
ORG_COLS = ("02", "03", "04", "07")

# b823 6726abc 落地的 K（fund_read_depth_scan.py + snapshot_day.FUND_FILE_SPEC）与封顶
B823_K = {"fflow.json": 70, "rzrq.json": 31, "orghold.json": 17,
          "holder_num.json": 17, "top10_hold.json": 13, "cashflow_bs.json": 20}
B823_MAX_DEPTH = {"fflow.json": 60, "rzrq.json": 21, "orghold.json": 7,
                  "holder_num.json": 7, "top10_hold.json": 3, "cashflow_bs.json": 10}
CAP = {"fflow.json": 320, "orghold.json": 48}          # 810f refresh_fund_caches.py KEEP_FF / KEEP_OH
KEEP_SRC = {"fflow.json": "KEEP_FF=320", "orghold.json": "KEEP_OH=48"}


def calendar(src=SRC):
    with open(os.path.join(src, "cache", "bars", "sh000300.json"), encoding="utf-8") as f:
        bars = json.load(f)["bars"]
    return [str(d)[:10] for d in sorted(bars) if len(str(d)) >= 10]


def _d(rd):
    return dt.date.fromisoformat(rd)


def _pub(rd):
    try:
        return (_d(rd) + dt.timedelta(days=LAG.get(rd[5:10], 120))).isoformat()
    except Exception:
        return None


def _canon(r):
    return json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# ------------------------------------------------------------------ 各文件：逐 (sym, asof) 的读深
def depth_fflow(rows, asof, nvis):
    if nvis < 65:
        return None
    return min(60, nvis)


def depth_rzrq(rows, asof, nvis):
    ye = [i for i in range(nvis) if rows[i][1] is not None]
    if len(ye) < 25:
        return None
    return nvis - ye[-21]


def depth_orghold_type(rows, asof, nvis, idx, k):
    """**逐列**跳 None（= 读者 `_series` 的 `if v is None: continue`）。"""
    ser = []
    for i in range(nvis):
        r = rows[i]
        if r[idx] is None:
            continue
        p = _pub(r[0][:10])
        if p is None or p >= asof:
            continue
        ser.append(i)
    if len(ser) < k + 1:
        return None
    return nvis - ser[-1 - k]


def depth_holder(rows, asof, nvis):
    m = {}
    for i in range(nvis):
        r = rows[i]
        nd, ed, hn = r[0][:10], r[1][:10], r[2]
        if ed[5:10] not in QE or hn is None:
            continue
        try:
            hn = float(hn)
        except Exception:
            continue
        if hn <= 0:
            continue
        p = m.get(ed)
        if p is None or nd >= p[0]:
            m[ed] = (nd, i)
    qs = sorted(m)
    if len(qs) < 2:
        return None
    return nvis - min(m[e][1] for e in qs[-6:])     # 读末 6 期（保守取最老那行）


def depth_top10(rows, asof, nvis):
    m = {}
    for i in range(nvis):
        r = rows[i]
        nd, ed, v = r[0][:10], r[1][:10], r[2]
        if ed[5:10] not in QE or v is None:
            continue
        p = m.get(ed)
        if p is None or nd >= p[0]:
            m[ed] = (nd, i)
    qs = sorted(m)
    if len(qs) < 2:
        return None
    return nvis - min(m[e][1] for e in qs[-2:])


def depth_cashflow(rows, asof, nvis, part):
    """读者按 (NOTICE_DATE, REPORTDATE) 排序后取 TTM 三键的**最后一行** / TA 的**最新一行**。

    snapshot 可见行按 (date, 内容) 排序（见 snapshot_day.fund_visible_prefix）→ 深度按该序计。
    """
    snap = [r for r in rows if str(r[0])[:10] < asof]
    if not snap:
        return None
    snap.sort(key=lambda r: (str(r[0])[:10], _canon(r)))
    vis = [r for r in snap if r[2] is not None]
    if not vis:
        return None
    vis.sort(key=lambda r: (str(r[0])[:10], str(r[1])[:10]))
    if part == "ta":
        read = [(str(vis[-1][0])[:10], _canon(vis[-1]))]
    else:
        mm = {}
        for r in vis:
            rd = str(r[1])[:10]
            q = QS.get(rd[5:7])
            if not q:
                continue
            try:
                mm[(rd[:4], q)] = float(r[2])
            except Exception:
                continue
        if not mm:
            return None
        y, q = sorted(mm)[-1]
        ks = {(y, q)} if q == 4 else {(y, q), (str(int(y) - 1), 4), (str(int(y) - 1), q)}
        last = {}
        for r in vis:
            key = (str(r[1])[:10][:4], QS.get(str(r[1])[:10][5:7]))
            if key in ks:
                last[key] = r
        read = [(str(r[0])[:10], _canon(r)) for r in last.values()]
    if not read:
        return None
    oldest = min(read)
    pos = 0
    for r in snap:
        if (str(r[0])[:10], _canon(r)) < oldest:
            pos += 1
        else:
            break
    return len(snap) - pos


# ------------------------------------------------------------------ 扫描
def _sym_asofs(ds, asofs):
    """只扫「该 sym 有新行的那天后一个交易日」+ 最后一个 asof（读集只在两者之间变化）。"""
    cand = set()
    for d in sorted(set(ds)):
        j = bisect.bisect_right(asofs, d)
        if j < len(asofs):
            cand.add(asofs[j])
    if asofs:
        cand.add(asofs[-1])
    return sorted(cand)


def scan(step=1, src=SRC, verbose=True):
    fund = os.path.join(src, "cache", "fund")
    asofs = calendar(src)
    if step > 1:
        asofs = asofs[::step] + [asofs[-1]]
    out = {"src": src, "n_asofs": len(asofs), "asof_range": [asofs[0], asofs[-1]],
           "b823_k": B823_K, "b823_max_depth": B823_MAX_DEPTH, "cap": CAP, "files": {}}

    # ---- fflow
    t0 = time.time()
    ff = json.load(open(os.path.join(fund, "fflow.json"), encoding="utf-8"))["ff"]
    worst, hist, n_ev = (0, None, None), collections.Counter(), 0
    for s, rows in ff.items():
        ds = [r[0][:10] for r in rows]
        for a in _sym_asofs(ds, asofs):
            nvis = bisect.bisect_left(ds, a)
            d = depth_fflow(rows, a, nvis)
            if d is None:
                continue
            n_ev += 1
            hist[d] += 1
            if d > worst[0]:
                worst = (d, a, s)
    out["files"]["fflow.json"] = _rec("fflow.json", worst, hist, n_ev, time.time() - t0)

    # ---- rzrq
    t0 = time.time()
    rz = json.load(open(os.path.join(fund, "rzrq.json"), encoding="utf-8"))
    worst, hist, n_ev = (0, None, None), collections.Counter(), 0
    for s, rows in rz.items():
        ds = [r[0][:10] for r in rows]
        for a in _sym_asofs(ds, asofs):
            nvis = bisect.bisect_left(ds, a)
            d = depth_rzrq(rows, a, nvis)
            if d is None:
                continue
            n_ev += 1
            hist[d] += 1
            if d > worst[0]:
                worst = (d, a, s)
    out["files"]["rzrq.json"] = _rec("rzrq.json", worst, hist, n_ev, time.time() - t0)

    # ---- orghold（逐列跳 None）
    t0 = time.time()
    oh = json.load(open(os.path.join(fund, "orghold.json"), encoding="utf-8"))["oh"]
    worst, hist, n_ev = (0, None, None), collections.Counter(), 0
    by_type = {}
    over_k_syms, over_k_asofs = set(), set()
    k_oh = B823_K["orghold.json"]
    for s, rows in oh.items():
        if not rows:
            continue
        ds = [r[0][:10] for r in rows]
        for a in _sym_asofs(ds, asofs):
            nvis = bisect.bisect_left(ds, a)
            for t in ORG_COLS:
                idx = 1 + ORG_COLS.index(t)
                d = depth_orghold_type(rows, a, nvis, idx, ORG_SPEC[t])
                if d is None:
                    continue
                n_ev += 1
                hist[d] += 1
                bt = by_type.setdefault(t, {"max": 0, "worst_asof": None, "worst_sym": None})
                if d > bt["max"]:
                    bt.update({"max": d, "worst_asof": a, "worst_sym": s})
                if d > k_oh:
                    over_k_syms.add(s)
                    over_k_asofs.add(a)
                if d > worst[0]:
                    worst = (d, a, s + ":" + t)
    r = _rec("orghold.json", worst, hist, n_ev, time.time() - t0)
    r["by_type"] = by_type
    r["n_syms_over_k"] = len(over_k_syms)
    r["n_asofs_over_k"] = len(over_k_asofs)
    r["over_k"] = worst[0] > k_oh
    r["cap_risk"] = {
        "keep": CAP["orghold.json"], "max_depth": worst[0],
        "evicts_read_row": worst[0] >= CAP["orghold.json"],
        "note": ("读深 %d >= KEEP_OH=%d → 封顶挤出会挤掉信号真的在读的行（cap_evicted 断言不成立）"
                 % (worst[0], CAP["orghold.json"])) if worst[0] >= CAP["orghold.json"] else "封顶挤出不触及读集",
    }
    out["files"]["orghold.json"] = r

    # ---- holder_num
    t0 = time.time()
    hn = json.load(open(os.path.join(fund, "holder_num.json"), encoding="utf-8"))["hn"]
    worst, hist, n_ev = (0, None, None), collections.Counter(), 0
    for s, rows in hn.items():
        if not rows:
            continue
        ds = [r[0][:10] for r in rows]
        for a in _sym_asofs(ds, asofs):
            nvis = bisect.bisect_left(ds, a)
            d = depth_holder(rows, a, nvis)
            if d is None:
                continue
            n_ev += 1
            hist[d] += 1
            if d > worst[0]:
                worst = (d, a, s)
    out["files"]["holder_num.json"] = _rec("holder_num.json", worst, hist, n_ev, time.time() - t0)

    # ---- top10_hold
    t0 = time.time()
    to = json.load(open(os.path.join(fund, "top10_hold.json"), encoding="utf-8"))["to"]
    worst, hist, n_ev = (0, None, None), collections.Counter(), 0
    for s, rows in to.items():
        if not rows:
            continue
        ds = [r[0][:10] for r in rows]
        for a in _sym_asofs(ds, asofs):
            nvis = bisect.bisect_left(ds, a)
            d = depth_top10(rows, a, nvis)
            if d is None:
                continue
            n_ev += 1
            hist[d] += 1
            if d > worst[0]:
                worst = (d, a, s)
    out["files"]["top10_hold.json"] = _rec("top10_hold.json", worst, hist, n_ev, time.time() - t0)

    # ---- cashflow_bs（cf/np/ta 三部分取最大）
    t0 = time.time()
    cb = json.load(open(os.path.join(fund, "cashflow_bs.json"), encoding="utf-8"))
    worst, hist, n_ev = (0, None, None), collections.Counter(), 0
    by_part = {}
    for part in ("cf", "np", "ta"):
        bp = (0, None, None)
        for s, rows in cb[part].items():
            if not rows:
                continue
            ds = [r[0][:10] for r in rows]
            for a in _sym_asofs(ds, asofs):
                nvis = bisect.bisect_left(ds, a)
                d = depth_cashflow(rows, a, nvis, part)
                if d is None:
                    continue
                n_ev += 1
                hist[d] += 1
                if d > bp[0]:
                    bp = (d, a, s)
                if d > worst[0]:
                    worst = (d, a, s + ":" + part)
        by_part[part] = {"max_depth": bp[0], "worst_asof": bp[1], "worst_sym": bp[2]}
    r = _rec("cashflow_bs.json", worst, hist, n_ev, time.time() - t0)
    r["by_part"] = by_part
    out["files"]["cashflow_bs.json"] = r
    out["all_within_k"] = all(not f.get("over_k") for f in out["files"].values())
    return out


def _rec(name, worst, hist, n_ev, secs):
    k = B823_K[name]
    return {"file": name, "max_depth": worst[0], "worst_asof": worst[1], "worst_sym": worst[2],
            "b823_k": k, "b823_max_depth": B823_MAX_DEPTH[name],
            "margin": k - worst[0], "over_k": worst[0] > k,
            "depth_hist_tail": {str(x): hist[x] for x in sorted(hist)[-8:]},
            "n_eval": n_ev, "secs": round(secs, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--step", type=int, default=1, help="asof 抽样步长（1=全量）")
    ap.add_argument("--src", default=SRC)
    a = ap.parse_args()
    res = scan(step=a.step, src=a.src)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    print("[tail-k] cache/fund per-symbol 尾窗 K 按读者语义精确复核（asof %s..%s, n=%d, step=%d）"
          % (res["asof_range"][0], res["asof_range"][1], res["n_asofs"], a.step))
    for name in ("fflow.json", "rzrq.json", "orghold.json", "holder_num.json", "top10_hold.json", "cashflow_bs.json"):
        r = res["files"][name]
        flag = "  ⚠️ 超 K" if r.get("over_k") else ""
        print("  %-17s max_depth=%2d (b823 实测 %2d)  k=%2d  余量=%2d  asof=%s sym=%s%s"
              % (name, r["max_depth"], r["b823_max_depth"], r["b823_k"], r["margin"],
                 r["worst_asof"], r["worst_sym"], flag))
        if r.get("by_type"):
            print("       by_type:", {t: v["max"] for t, v in r["by_type"].items()},
                  " | 超 K 的 (sym,type) 组合涉及 syms=%d asofs=%d"
                  % (r["n_syms_over_k"], r["n_asofs_over_k"]))
            print("       cap_risk:", r["cap_risk"]["note"])
    print("  all_within_k =", res["all_within_k"])


if __name__ == "__main__":
    main()
