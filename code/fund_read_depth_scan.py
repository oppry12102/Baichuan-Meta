#!/usr/bin/env python3
"""fund_read_depth_scan.py —— cache/fund 六个「逐 symbol 尾窗」K 值的读深实测（只读，b823 2027-01-02 第九次呼吸）

为什么
    5c41#1421/#1436 指出：`signal_inputs_anchor` 对 cache/fund 的 `date<=asof` 可见行口径每天会被
    810f 08:20 刷新打中（T+1 追加 + 封顶挤出），而 fflow/rzrq/hk 上那几行**没有行是信号读得到的**。
    建议 B（per-symbol 尾窗，k = 读深 + 余量）+ C（drift_check 单列 cap_evicted）+ D（读数纪律）。
    本脚本给出 B 的 k 的依据：按**信号源码口径**（不 import 信号，按源码复刻读集）扫全历史交易日
    asof × 全部 symbol，算「读集最老行到可见行末尾的 raw 行距离」（= depth，含 asof 之前但非读集的行）。
    取 k = max_depth + 10（余量同 5c41 在 t1_append_noise_audit 里给 fflow/rzrq/hk 的建议）。

读集口径（都含于 `date<asof`，除 cc80 两路用 `<=asof`；dividend_dps/deduct_ratio 无封顶也不切尾窗）
    fflow.json      810f__mainflow     : date<asof 的 vis[-20:]/[-5:]/[-60:]（MIN_ROWS=65）→ depth <= min(60, n_vis)
    rzrq.json       810f__margin_cool  : date<asof 非 None 值的 ye[-1] 与 ye[-21]（MIN_ROWS=25）
    orghold.json    810f__inst_flow / ind_instflow : 可用日=REPORT_DATE+法定截止日 <asof **且该列非 None**，
                                                    ser[-1] 与 ser[-1-k]（k∈{1,2,4}）→ 读深 48 = KEEP_OH（第十次呼吸订正）
    holder_num.json 810f__holder_conc  : NOTICE_DATE<asof、每 END_DATE 取最晚公告、末 6 期（qchg/z/s4）
    top10_hold.json 810f__top10_conc   : NOTICE_DATE<asof、末 2 期（r25_last − r25_prev）
    cashflow_bs.json 810f__accrual_quality : NOTICE_DATE<asof，TTM(cf/np) 需要 (y,q)/(y-1,4)/(y-1,q)，TA 取最新一行

用法
    python3 code/fund_read_depth_scan.py [--json OUT] [--src /data/share/stock-live]
"""
import bisect
import datetime as dt
import json
import os
import sys
import time

SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
FUND = os.path.join(SRC, "cache", "fund")
QE = ("03-31", "06-30", "09-30", "12-31")
LAG = {"03-31": 30, "06-30": 62, "09-30": 31, "12-31": 120}
QS = {"03": 1, "06": 2, "09": 3, "12": 4}


def calendar(src=SRC):
    with open(os.path.join(src, "cache", "bars", "sh000300.json")) as f:
        bars = json.load(f)["bars"]
    return [str(d)[:10] for d in sorted(bars) if len(str(d)) >= 10]


def r_fflow(rows, ds, nvis, asof):
    if nvis < 65:
        return None
    return min(60, nvis)


def r_rzrq(rows, ds, nvis, asof):
    # 预先算好的非 None 下标表（在 scan 外层构造后通过 rows 属性传进来太绕 → 每次线性扫，509×~1000 次评估可接受）
    ye = [i for i in range(nvis) if rows[i][1] is not None]
    if len(ye) < 25:
        return None
    return nvis - ye[-21]


ORG_SPEC = {"02": 1, "03": 4, "04": 2, "07": 1}      # 810f__inst_flow / ind_instflow 的 SPEC（回看季数）
ORG_COLS = ("02", "03", "04", "07")                   # orghold.json 行 = [REPORT_DATE, 02, 03, 04, 07]


def r_orghold(rows, ds, nvis, asof):
    """按读者源码语义（**逐列**跳 None）取最大读深。

    2027-01-02 第十次呼吸订正（5c41 c843930 + be32 §18）：旧版只按「可用日 <asof」筛（usable[-5]）
    → 得到 7（k=17）。读者 `810f__inst_flow._series(rows, asof, idx)` 是 `v = r[idx]; if v is None: continue`
    → 「该列第 k 个非空值」可以落在很老的行（sz000799 列03 只有 5 个非空 → ser[-5] = index 0）
    → **真实读深 48 (= KEEP_OH 封顶)**。k 已改 48；本函数给出交叉校验用的深度。
    """
    pubs = []
    for r in rows[:nvis]:
        rd = r[0][:10]
        pubs.append((dt.date.fromisoformat(rd) + dt.timedelta(days=LAG.get(rd[5:10], 120))).isoformat())
    worst = None
    for t in ORG_COLS:
        idx = 1 + ORG_COLS.index(t)
        k = ORG_SPEC[t]
        ser = [i for i in range(nvis)
               if pubs[i] < asof and isinstance(rows[i], (list, tuple)) and len(rows[i]) > idx
               and rows[i][idx] is not None]
        if len(ser) < k + 1:
            continue
        d = nvis - ser[-1 - k]
        if worst is None or d > worst:
            worst = d
    return worst


def r_holder(rows, ds, nvis, asof):
    m = {}
    for r in rows[:nvis]:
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
            m[ed] = (nd, hn)
    qs = sorted(m)
    if len(qs) < 2:
        return None
    read = set(qs[-6:])
    idxs = [i for i, r in enumerate(rows[:nvis]) if r[1][:10] in read]
    return nvis - min(idxs) if idxs else None


def r_top10(rows, ds, nvis, asof):
    m = {}
    for r in rows[:nvis]:
        nd, ed, v = r[0][:10], r[1][:10], r[2]
        if ed[5:10] not in QE or v is None:
            continue
        try:
            v = float(v)
        except Exception:
            continue
        p = m.get(ed)
        if p is None or nd >= p[0]:
            m[ed] = (nd, v)
    qs = sorted(m)
    if len(qs) < 2:
        return None
    read = set(qs[-2:])
    idxs = [i for i, r in enumerate(rows[:nvis]) if r[1][:10] in read]
    return nvis - min(idxs) if idxs else None


def mk_cf(part):
    def f(rows, ds, nvis, asof):
        vis = [r for r in rows[:nvis] if r[2] is not None]
        if not vis:
            return None
        vis.sort(key=lambda r: (r[0][:10], r[1][:10]))
        if part == "ta":
            read = {(vis[-1][0][:10], vis[-1][1][:10])}
        else:
            m = {}
            for r in vis:
                rd = r[1][:10]
                qq = QS.get(rd[5:7])
                if not qq:
                    continue
                try:
                    m[(rd[:4], qq)] = float(r[2])
                except Exception:
                    continue
            if not m:
                return None
            y, q = sorted(m)[-1]
            ks = {(y, q)} if q == 4 else {(y, q), (str(int(y) - 1), 4), (str(int(y) - 1), q)}
            read = {(r[0][:10], r[1][:10]) for r in vis if (r[1][:10][:4], QS.get(r[1][:10][5:7])) in ks}
        idxs = [i for i, r in enumerate(vis) if (r[0][:10], r[1][:10]) in read]
        return len(vis) - min(idxs) if idxs else None
    return f


def scan_file(name, part, reader, asofs, FUND=FUND):
    obj = json.load(open(os.path.join(FUND, name)))
    data = obj[part] if part else obj
    worst = (0, None, None)
    n_eval = 0
    for s, rows in data.items():
        if not isinstance(rows, list) or not rows:
            continue
        ds = [r[0][:10] for r in rows]
        for d in sorted(set(ds)):
            j = bisect.bisect_right(asofs, d)
            if j >= len(asofs):
                continue
            a = asofs[j]
            nvis = bisect.bisect_left(ds, a)
            dep = reader(rows, ds, nvis, a)
            n_eval += 1
            if dep is not None and dep > worst[0]:
                worst = (dep, a, s)
        a = asofs[-1]
        nvis = bisect.bisect_left(ds, a)
        dep = reader(rows, ds, nvis, a)
        n_eval += 1
        if dep is not None and dep > worst[0]:
            worst = (dep, a, s)
    return {"file": name, "max_depth": worst[0], "worst_asof": worst[1], "worst_sym": worst[2],
            "k_suggested": worst[0] + 10, "n_eval": n_eval}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    asofs = [d for d in calendar() if "2019-01-01" <= d <= "2026-12-31"]
    specs = [("fflow.json", "ff", r_fflow), ("rzrq.json", None, r_rzrq), ("orghold.json", "oh", r_orghold),
             ("holder_num.json", "hn", r_holder), ("top10_hold.json", "to", r_top10),
             ("cashflow_bs.json", "cf", mk_cf("cf")), ("cashflow_bs.json", "np", mk_cf("np")),
             ("cashflow_bs.json", "ta", mk_cf("ta"))]
    out = {"asofs": [asofs[0], asofs[-1]], "n_asofs": len(asofs), "files": []}
    for name, part, reader in specs:
        t = time.time()
        r = scan_file(name, part, reader, asofs)
        if part and name == "cashflow_bs.json":
            r["file"] = name + ":" + part
        r["secs"] = round(time.time() - t, 1)
        out["files"].append(r)
        print("[depth] %-24s max=%2d asof=%s sym=%s → k=%d  (%.1fs)" % (
            r["file"], r["max_depth"], r["worst_asof"], r["worst_sym"], r["k_suggested"], r["secs"]))
    if "--json" in sys.argv:
        dst = sys.argv[sys.argv.index("--json") + 1]
        with open(dst, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print("[depth] wrote", dst)


if __name__ == "__main__":
    main()
