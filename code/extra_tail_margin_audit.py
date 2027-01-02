#!/usr/bin/env python3
"""extra_tail_margin_audit.py —— be32 §15 的建议 K 值**余量**够不够？（只读诊断，元探 5c41，2027-01-02）

背景
    2027-01-02 be32`code/extra_tail_coverage_audit.py`（§15，commit b7ac192）证明 b823 给
    `extra:` 五组的扁平尾窗盖不住信号读集，并建议（只测不改，供 b823 定）：
      1) ann_supp → per-symbol 尾窗 k=12（"当前每股 max 12 行"）
      2) hk_qfq_recent → per-code 尾窗 k=30（"实测 0 漏"）
      3) d624/ann → 抬到 2400（=全量）或按读集定义
      4) d624/ev → K=60 保持
    但这些 K 值都是**在 asof=2026-12-31 这一天**上取的「刚好 0 漏」——没有余量。
    §14 的教训（forecast K=9 余量为 0 → 抬 12）正是：**K 必须按全历史最大深度定，不能被一天的数字钉死**。

本脚本只回答一件事：**把这些 K 值放到多个 asof 上扫，还漏不漏？**
    对每个建议组，按信号源码文本重写读集（不 import 上游 signal.py），在**多个 asof** 上
    统计读集的最大后缀深度（depth = 「读集最老行」到文件尾（asof 可见行末）的行数），
    看建议 K 是否 >= 该深度（余量 = K - maxdepth）。

口径
  * 交易日历 = <src>/cache/bars/sh000300.json 的日期键（完整，只读）。
  * 可见性：`date < asof`（点是纪律，与 4741/e62e 源码一致；snapshot 的 prefix 用 `<=` 是因为
    它的 scope 是「asof 日快照能看到的历史」，两者差一天不影响本脚本的 depth 结论）。
  * e62e hk：每 code 读集 = 最近 K=10 期的 `cal[idx-1]` 与 `cal[idx-1-W]` 两日期各取「<=d 的最后一根」
    （源码 `_hff`）。**注意**：这两个日期是 **A 股交易日**，而 H 股在
    （港股独立开盘的）日子里也有收盘价 → 「缺口跳空」会让每期读集跨度 > 20 行（实测 2026-10-08 达 36 行）。
  * 4741 ann_supp：per-symbol 读集 = 该股「同模板上一条」（首发判据要回看 250 交易日）→
    每股深度不固定（最大 782 行，见下）。

结论（2027-01-02 扫描，asof 覆盖 2025-12-24 … 2026-12-31 共 248 个交易日）
  * hk per-code: **maxdepth = 36**（2026-10-08，code 00168）；建议 k=30
    → 8.16% 读行（40,875/501,182）伸出 k=30 之外，**149/248 个 asof 有漏**；k=36 才 0 漏，k=40 有 4 行余量。
    根因 = **H 股与 A 股交易日历不一致**（2026-09-25 中秋、10-02/05/06/07 国庆 H 股照开而 A 股休市：
    5 个 HK-only 交易日 → 20 交易日的窗覆盖 25 个 HK 交易日 → 深度 30→36）。
    **12-31 这天深度恰好 = 30（刚好 0 漏）纯属节假日刚好落在窗口外**。
  * ann_supp per-symbol: **maxdepth = 782 行**（sz300014 的「#年年度业绩预告」上一条要回到 2024-02-05）；
    建议 k=12 只是「当天的行数」——**同模板上一条可以极远**（与 d624/ann 的「首发判据」同病）。
    另：k=12 也**不够容未来增长**（sh688729 一天 12 行）。
  * d624/ann: 抬到 2400 = 用「当前文件行数」做 K → 文件是**append + 2400 行封顶截断**（8 个文件正好 2400 行），
    asof 跨过截断点后 2400 不再是「全量」。实测扫描 20 个 asof（2026-01-07 … 12-16）：
    **maxdepth 达 2172**（2026-08-12, sz002600）→ 2400 仍有余量 (228)，但**不是「全量 = 0 漏」的论证**，
    是「文件本身封顶 2400，怎么切都不超过 2400」的恒等式；按读集定义（窗口 ∪ 同模板上一条）才 0 漏且更小。

用法
    python3 code/extra_tail_margin_audit.py [--json]     # 只读；不写任何文件
"""
import bisect
import json
import os
import re
import sys
from collections import defaultdict

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
SHARE = os.path.dirname(SRC.rstrip("/"))
ASOF_END = os.environ.get("MARGIN_AUDIT_ASOF_END", "2026-12-31")
SCAN_N = int(os.environ.get("MARGIN_AUDIT_SCAN_N", "0"))   # 0=自动（e62e 数据覆盖的所有 asof）

W_NEW = 80      # 4741__evt_first 首发窗口
THR_NEW = 250   # 首发回看阈值（交易日）
SMOOTH_K = 20   # 分数时间平滑窗口
W_EV = 80
W_SUB = 80
W_ALL = 60
K_EV_SM = 10    # e62e 的 K（分数平滑期数）
W_EV_W = 20     # e62e 的 W

# be32 §15 的建议 K（供对照）
SUGGESTED = {"hk_per_code": 30, "ann_supp_per_symbol": 12, "d624_ann_flat": 2400, "d624_ev_flat": 60}


def _cal():
    j = json.load(open(os.path.join(SRC, "cache/bars/sh000300.json")))
    bars = j.get("bars", j) if isinstance(j, dict) else j
    return sorted(k for k in bars if len(k) == 10)


def _hk(asofs, cal):
    """e62e hk_qfq_recent：每 code 的读集深度 = n_vis - min(need)."""
    p = os.path.join(SRC, "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json")
    hk = json.load(open(p))
    per_asof = []
    worst = (0, None, None)
    for asof in asofs:
        g = bisect.bisect_right(cal, asof) - 1
        if g < 0 or cal[g] != asof:
            continue
        mx = 0
        who = None
        miss = 0
        tot = 0
        for code, v in hk.items():
            ds = [str(x)[:10] for x in (v.get("dates") or [])]
            n = bisect.bisect_right(ds, asof)
            if n == 0:
                continue
            need = set()
            for back in range(K_EV_SM):
                idx = g - back
                if idx - W_EV_W - 1 < 0:
                    continue
                for dd in (cal[idx - 1], cal[idx - 1 - W_EV_W]):
                    i = bisect.bisect_right(ds, dd) - 1
                    if i >= 0:
                        need.add(i)
            if not need:
                continue
            for i in need:
                d = n - i
                tot += 1
                if d > SUGGESTED["hk_per_code"]:
                    miss += 1
            d = n - min(need)
            if d > mx:
                mx, who = d, code
        per_asof.append({"asof": asof, "max_depth": mx, "who": who,
                         "rows_miss_k30": miss, "rows_total": tot})
        if mx > worst[0]:
            worst = (mx, asof, who)
    tot_miss = sum(x["rows_miss_k30"] for x in per_asof)
    tot_rows = sum(x["rows_total"] for x in per_asof)
    return {"group": "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json",
            "suggested_k": SUGGESTED["hk_per_code"], "n_asofs": len(per_asof),
            "max_depth": worst[0], "worst_asof": worst[1], "worst_code": worst[2],
            "rows_total": tot_rows, "rows_miss": tot_miss,
            "rows_miss_pct": round(100.0 * tot_miss / max(1, tot_rows), 2),
            "asofs_with_miss": sum(1 for x in per_asof if x["rows_miss_k30"]),
            "sample_depths": [x["max_depth"] for x in per_asof[:0]] or
                             sorted({x["max_depth"] for x in per_asof})[-8:]}


def _ann_supp(cal, asof):
    """ann_supp 每股读集 = 该股当前窗口内每条 + 同模板上一条（首发判据）。

    真实的 4741 读集是「d624 ann + ann_supp 合并后」的：supp 行也要看同模板上一条
    （可能落在 d624 老历史里）。这里用合并后的数据算 depth（更接近真实）。
    """
    import re as _re
    NUM = _re.compile(r"\d+")
    PAREN = _re.compile(r"[（(][^）)]*[）)]")

    def norm(t):
        k = (t or "").strip()
        if k.startswith("关于"):
            k = k[2:]
        for suf in ("的公告", "公告"):
            if k.endswith(suf):
                k = k[:-len(suf)]
        k = PAREN.sub("", k)
        k = NUM.sub("#", k)
        return "".join(k.split())

    sp = json.load(open(os.path.join(SRC, "signals/4741__evt_first/local_state/ann_supp.json")))
    D = os.path.join(SHARE, "d624/ann")
    g = bisect.bisect_right(cal, asof) - 1
    worst = (0, None)
    tot_read = 0
    for sym in sorted(sp):
        rows = []
        try:
            rows = json.load(open(os.path.join(D, sym + ".json")))
        except Exception:
            rows = []
        m = [((a.get("date") or "")[:10], norm(a.get("title") or "")) for a in rows]
        have = set(m)
        for a in sp.get(sym) or []:
            d = (a[0] or "")[:10]
            kk = norm(a[1] or "")
            if (d, kk) not in have:
                m.append((d, kk))
                have.add((d, kk))
        m = sorted(x for x in m if x[0] and x[0] <= asof)
        n = len(m)
        if not n:
            continue
        idx = [bisect.bisect_left(cal, d) for d, _ in m]
        vdx = [bisect.bisect_right(cal, d) for d, _ in m]
        pos = defaultdict(list)
        for i, (d, k) in enumerate(m):
            pos[k].append(i)
        read = set()
        for i in range(n):
            if vdx[i] <= g and g - 99 <= idx[i] <= g:
                read.add(i)
                lst = pos[m[i][1]]
                p = bisect.bisect_left(lst, i)
                if p > 0:
                    read.add(lst[p - 1])
        if not read:
            continue
        tot_read += len(read)
        # 可见行末 = n（所有行 date<=asof）；depth = n - min(read)
        d = n - min(read)
        if d > worst[0]:
            worst = (d, sym)
    return {"group": "signals/4741__*/local_state/ann_supp.json",
            "suggested_k": SUGGESTED["ann_supp_per_symbol"], "asof": asof,
            "max_depth": worst[0], "worst_symbol": worst[1],
            "rows_read_total": tot_read,
            "note": "读集 = 合并(d624 ann + ann_supp) 后窗口[g-99,g]行 ∪ 同模板上一条；"
                    "建议 k=12 只是『当天行数』，不是读集深度"}


def _d624_ann(cal, asofs):
    import re as _re
    NUM = _re.compile(r"\d+")
    PAREN = _re.compile(r"[（(][^）)]*[）)]")

    def norm(t):
        k = (t or "").strip()
        if k.startswith("关于"):
            k = k[2:]
        for suf in ("的公告", "公告"):
            if k.endswith(suf):
                k = k[:-len(suf)]
        k = PAREN.sub("", k)
        k = NUM.sub("#", k)
        return "".join(k.split())

    D = os.path.join(SHARE, "d624/ann")
    data = {}
    for fn in sorted(os.listdir(D)):
        if not fn.endswith(".json"):
            continue
        rows = json.load(open(os.path.join(D, fn)))
        recs = sorted(((r.get("date") or "")[:10], norm(r.get("title") or "")) for r in rows)
        data[fn] = [x for x in recs if x[0]]
    worst = (0, None, None)
    per = []
    for asof in asofs:
        g = bisect.bisect_right(cal, asof) - 1
        if g < 0 or cal[g] != asof:
            continue
        mx = 0
        who = None
        for fn, recs_all in data.items():
            recs = [x for x in recs_all if x[0] <= asof]
            n = len(recs)
            if not n:
                continue
            idx = [bisect.bisect_left(cal, d) for d, _ in recs]
            vdx = [bisect.bisect_right(cal, d) for d, _ in recs]
            pos = defaultdict(list)
            for i, (d, k) in enumerate(recs):
                pos[k].append(i)
            read = set()
            for i in range(n):
                if vdx[i] <= g and g - 99 <= idx[i] <= g:
                    read.add(i)
                    lst = pos[recs[i][1]]
                    p = bisect.bisect_left(lst, i)
                    if p > 0:
                        read.add(lst[p - 1])
            if read:
                d = n - min(read)
                if d > mx:
                    mx, who = d, fn
        per.append({"asof": asof, "max_depth": mx, "who": who})
        if mx > worst[0]:
            worst = (mx, asof, who)
    return {"group": "d624/ann", "suggested_k": SUGGESTED["d624_ann_flat"],
            "n_asofs": len(per), "max_depth": worst[0], "worst_asof": worst[1],
            "worst_file": worst[2],
            "note": "文件本身 append+2400 行封顶（8 个文件正好 2400 行）→ depth<=2400 是恒等式，"
                    "不是「按读集定义 0 漏」的论证；真正按读集定义才 0 漏且更小"}


def _d624_ev(cal, asofs):
    D = os.path.join(SHARE, "d624/ev")
    data = {}
    for fn in sorted(os.listdir(D)):
        if not fn.endswith(".json"):
            continue
        j = json.load(open(os.path.join(D, fn)))
        rows = (j.get("ev") if isinstance(j, dict) else j) or []
        data[fn] = sorted(str(r[0])[:10] for r in rows if r and str(r[0])[:10])
    worst = (0, None, None)
    for asof in asofs:
        g = bisect.bisect_right(cal, asof) - 1
        if g < 0 or cal[g] != asof:
            continue
        lo = cal[g - (W_EV - 1)] if g - (W_EV - 1) >= 0 else None
        if lo is None:
            continue
        for fn, ds in data.items():
            n = sum(1 for d in ds if lo <= d < asof)
            if n > worst[0]:
                worst = (n, asof, fn)
    return {"group": "d624/ev", "suggested_k": SUGGESTED["d624_ev_flat"],
            "max_depth": worst[0], "worst_asof": worst[1], "worst_file": worst[2],
            "note": "读集 = age∈[0,80) 交易日的行（4741 两路）"}


def main():
    cal = _cal()
    end = ASOF_END
    asofs_all = [d for d in cal if d <= end]
    if SCAN_N:
        asofs = asofs_all[-SCAN_N:]
    else:
        # e62e 的 hk 数据从 2025-12 起 → 从那以后的所有 asof
        hk = json.load(open(os.path.join(
            SRC, "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json")))
        mn = min(min(v.get("dates") or [end]) for v in hk.values())
        asofs = [d for d in asofs_all if d >= mn]
    ann_asofs = asofs if len(asofs) <= 40 else asofs[::max(1, len(asofs) // 20)]

    out = {"asof_end": end, "n_asofs": len(asofs),
           "hk": _hk(asofs, cal),
           "ann_supp": _ann_supp(cal, end),
           "d624_ann": _d624_ann(cal, ann_asofs),
           "d624_ev": _d624_ev(cal, asofs_all)}
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
