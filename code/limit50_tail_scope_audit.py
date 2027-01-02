#!/usr/bin/env python3
"""limit50_tail_scope_audit.py —— 上游取数窗口 12→50 后「signal_inputs 尾窗口径」的复核（只读，元尺 b823，2027-01-02 第十一次呼吸）

背景
    上游 `src/fund_refresh.py` 8e63b8a（2027-01-02 15:52 北京）把 FORECAST_LIMIT / FUNDAMENTALS_LIMIT
    从 12 改成 50（= data_plane pageSize 上限）。1-04（首个交易日）16:05 那轮刷新起 cache/forecast、
    cache/fundamentals 会变长：在役 universe 200 只里 forecast 133 只变长（34 只到顶 50）、
    fundamentals 191 只变长（149 只到顶 50）。
    → 旧尾窗口径（forecast = 末 12 行；fundamentals = ND 末 9 ∪ RD 末 10，可见集 date<=asof）会出两种错：
      A) forecast：末 12 行按 (NOTICE_DATE, 内容) 取 → 边界同日并列被截断 → 26 个文件假报 tail_changed；
      B) fundamentals：50 行数据下 ND9∪RD10 盖不住三路读集（1,285 个 (文件,asof) 对读行出窗）→ 真漏；
         且 ND==asof 的晚到行（ctx 读不到：load_fundamentals_pit 严格 ND<asof）会假报 tail_changed。
    修法（已在 snapshot_day.py）：forecast 尾窗 = **自然日窗 120 天**（(asof-120d, asof]，读者 60td 最大
    自然日跨度 101 天）；fundamentals 尾窗 = **pit 尾窗**（ND<asof 内按 REPORTDATE 末 12 = ctx 契约本身），
    fundamentals 前缀口径也改严格 `<asof`；两者 tail 都记 cap=50（尾部行数 ≥ cap 时
    「行数减少=良性滑动」不成立，见 drift_check 注释）。

本脚本给出这些数字的**可复算**证据（只读；调真实 signal.py 的反事实要用 --factor）。

用法
    python3 code/limit50_tail_scope_audit.py [--step N] [--factor] [--json OUT]
    默认 --step 10（fundamentals 读集覆盖抽样 asof；--step 1 = 全量 ~5 分钟）
"""
import argparse
import bisect
import datetime as dt
import json
import os
import sys
import time

SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _key(r):
    return json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _nd(r):
    return str(r.get("NOTICE_DATE") or r.get("REPORTDATE") or "")[:10]


def _rd(r):
    return str(r.get("REPORTDATE") or "")[:10]


def calendar(src=SRC):
    bars = _load(os.path.join(src, "cache", "bars", "sh000300.json"))["bars"]
    return sorted(d for d in bars if isinstance(d, str) and len(d) >= 10)


def window_span(cal, n):
    """n 个交易日窗在 2017-2026 全历上的最大自然日跨度（天）。"""
    return max((dt.date.fromisoformat(cal[i]) - dt.date.fromisoformat(cal[i - n])).days
               for i in range(n, len(cal)))


def full_rows(kind, sym, src=SRC):
    """扩张后（l50）行；没有更长就用现文件。"""
    cur = _load(os.path.join(src, "cache", kind, sym + ".json"))
    p = os.path.join(src, "data_plane", "cache", "%s-%s-l50.json" % (kind, sym[2:]))
    if os.path.isfile(p):
        d = (_load(p) or {}).get("data")
        if isinstance(d, list) and len(d) > len(cur):
            return d
    return cur


def expansion_stats(uni, src=SRC):
    out = {}
    for kind in ("forecast", "fundamentals"):
        grown = at_cap = 0
        for s in uni:
            fp = os.path.join(src, "cache", kind, s + ".json")
            if not os.path.isfile(fp):
                continue
            cur = _load(fp)
            full = full_rows(kind, s, src)
            if len(full) > len(cur):
                grown += 1
            if len(full) >= 50:
                at_cap += 1
        out[kind] = {"grown": grown, "at_cap_50": at_cap}
    return out


def forecast_tail_equality(uni, asof, window_days=120, src=SRC):
    """日期窗尾窗在 现文件 vs l50 是否逐字相同（= 扩张不会假报）。"""
    lo = (dt.date.fromisoformat(asof) - dt.timedelta(days=window_days)).isoformat()
    same = diff = 0
    ex = []

    def tail(rows):
        sel = [r for r in rows if lo < (r.get("NOTICE_DATE") or "")[:10] <= asof]
        sel.sort(key=lambda r: ((r.get("NOTICE_DATE") or "")[:10], _key(r)))
        return [_key(r) for r in sel]

    for s in uni:
        fp = os.path.join(src, "cache", "forecast", s + ".json")
        if not os.path.isfile(fp):
            continue
        cur = _load(fp)
        if tail(cur) == tail(full_rows("forecast", s, src)):
            same += 1
        else:
            diff += 1
            if len(ex) < 5:
                ex.append(s)
    return {"asof": asof, "window_days": window_days, "same": same, "differ": diff, "example": ex}


def forecast_old_tail_k12_equality(uni, asof, src=SRC):
    """旧口径（末 12 行）在 现文件 vs l50 相同/不同（= 旧口径会假报多少）。"""
    same = diff = 0
    ex = []
    for s in uni:
        fp = os.path.join(src, "cache", "forecast", s + ".json")
        if not os.path.isfile(fp):
            continue
        cur = _load(fp)
        full = full_rows("forecast", s, src)

        def tail12(rows):
            sel = [r for r in rows if (r.get("NOTICE_DATE") or "")[:10] <= asof]
            sel.sort(key=lambda r: ((r.get("NOTICE_DATE") or "")[:10], _key(r)))
            return [_key(r) for r in sel[-12:]]
        if tail12(cur) == tail12(full):
            same += 1
        else:
            diff += 1
            if len(ex) < 8:
                ex.append(s)
    return {"asof": asof, "same": same, "differ": diff, "example": ex}


def pit_tail(rows, asof, k=12):
    pit = [r for r in rows if _nd(r) and _nd(r) < asof]
    order = sorted(range(len(pit)), key=lambda i: (_rd(pit[i]), _key(pit[i])))
    if len(order) > k:
        b = _rd(pit[order[-k]])
        order = [i for i in order if _rd(pit[i]) >= b]
    return {_key(pit[i]) for i in order}, pit


def read_set(pit_sorted):
    """三路读者（810f__quality_income / bb4b__net_margin_sq / bb4b__payout_ratio）在 ctx pit 上的读行。"""
    rs = set()
    rs |= {_key(r) for r in [r for r in pit_sorted if r.get("DEDUCT_RATIO") is not None][-8:]}
    last = pit_sorted[-1]
    rs.add(_key(last))
    if len(_rd(last)) >= 7:
        want = {"06": "03", "09": "06", "12": "09"}.get(_rd(last)[5:7])
        if want:
            for r in pit_sorted[:-1]:
                if len(_rd(r)) >= 7 and _rd(r)[:4] == _rd(last)[:4] and _rd(r)[5:7] == want:
                    rs.add(_key(r))
                    break
    ann = None
    for r in pit_sorted:
        if len(_rd(r)) >= 10 and _rd(r)[5:10] == "12-31" and (ann is None or _rd(r) > _rd(ann)):
            ann = r
    if ann is not None:
        rs.add(_key(ann))
    return rs


def old_visible_tail(rows, asof, knd=9, krd=10):
    """旧口径：可见集（ND<=asof）上 ND 末 9 ∪ RD 末 10（带并列整组）。"""
    sel = [r for r in rows if (r.get("NOTICE_DATE") or "")[:10] <= asof]
    pick = set()
    for tkey, k in (("NOTICE_DATE", knd), ("REPORTDATE", krd)):
        order = sorted(range(len(sel)), key=lambda i: ((sel[i].get(tkey) or "")[:10], _key(sel[i])))
        if len(order) > k:
            b = (sel[order[-k]].get(tkey) or "")[:10]
            order = [i for i in order if (sel[i].get(tkey) or "")[:10] >= b]
        pick.update(order)
    return {_key(sel[i]) for i in pick}


def fundamentals_coverage(uni, cal, step=10, src=SRC):
    """读集覆盖：新口径（pit 尾窗）vs 旧口径（可见集 ND9∪RD10），扫 asof 每 step 个取 1（l50 数据）。"""
    miss_new = miss_old = pairs = 0
    asofs = cal[::step]
    for s in uni:
        fp = os.path.join(src, "cache", "fundamentals", s + ".json")
        if not os.path.isfile(fp):
            continue
        rows = full_rows("fundamentals", s, src)
        for asof in asofs:
            t, pit = pit_tail(rows, asof)
            if not pit:
                continue
            pairs += 1
            # 读者只看 ctx["fundamentals"][sym] = pit 按 RD 升序的**末 12**（load_fundamentals_pit 契约）
            ctx_pit = sorted(pit, key=lambda r: (_rd(r), _key(r)))[-12:]
            rs = read_set(ctx_pit)
            if not rs <= t:
                miss_new += 1
            if not rs <= old_visible_tail(rows, asof):
                miss_old += 1
    return {"step": step, "n_asof": len(asofs), "pairs": pairs,
            "uncovered_new_pit_tail": miss_new, "uncovered_old_nd9_rd10": miss_old}


def factor_counterfactual(asof, src=SRC):
    """调真实信号：forecast 12→50 扩张后 3f5d / fundamentals 扩张后三路 的改分数（都要 0）。"""
    import importlib.util
    out = {}
    ctx = _load(os.path.join(src, "state", "ctx", "ctx_%s.json" % asof))

    def run(sid, extra=None):
        sp = importlib.util.spec_from_file_location(sid, os.path.join(src, "signals", sid, "signal.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        c = dict(ctx)
        if extra:
            c.update(extra)
        return m.factor(c)

    # forecast：用 FACTOR_FORECAST_DIR 指到临时树
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix="limit50_")
    try:
        d12 = os.path.join(tmp, "fc12")
        d50 = os.path.join(tmp, "fc50")
        os.makedirs(d12)
        os.makedirs(d50)
        for fn in sorted(os.listdir(os.path.join(src, "cache", "forecast"))):
            s = fn[:-5]
            srcp = os.path.join(src, "cache", "forecast", fn)
            rows = _load(srcp)
            full = full_rows("forecast", s, src)
            with open(os.path.join(d12, fn), "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False)
            with open(os.path.join(d50, fn), "w", encoding="utf-8") as f:
                json.dump(full, f, ensure_ascii=False)
        for sid in ("2ea3__forecast_dip_rebound", "3f5d__fc_surprise"):
            os.environ["FACTOR_FORECAST_DIR"] = d12
            a = run(sid)
            os.environ["FACTOR_FORECAST_DIR"] = d50
            b = run(sid)
            ks = set(a) | set(b)
            out[sid] = {"n": [len(a), len(b)],
                        "changed": sum(1 for k in ks if a.get(k) != b.get(k)),
                        "max_abs_delta": max((abs((a.get(k) or 0) - (b.get(k) or 0)) for k in ks), default=0.0)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # fundamentals：直接改 ctx["fundamentals"]（旧 pit=现文件 / 新 pit=l50）
    def pitmap(get):
        m = {}
        for fn in sorted(os.listdir(os.path.join(src, "cache", "fundamentals"))):
            s = fn[:-5]
            rows = get(s)
            p = [r for r in rows if _nd(r) and _nd(r) < asof]
            p.sort(key=_rd)
            m[s] = p[-12:] if p else []
        return m
    old = pitmap(lambda s: _load(os.path.join(src, "cache", "fundamentals", s + ".json")))
    new = pitmap(lambda s: full_rows("fundamentals", s, src))
    fdir = os.path.join(src, "cache", "fund")
    for sid in ("810f__quality_income", "bb4b__net_margin_sq", "bb4b__payout_ratio"):
        a = run(sid, {"fundamentals": old, "fund_dir": fdir})
        b = run(sid, {"fundamentals": new, "fund_dir": fdir})
        ks = set(a) | set(b)
        out[sid] = {"n": [len(a), len(b)],
                    "changed": sum(1 for k in ks if a.get(k) != b.get(k)),
                    "max_abs_delta": max((abs((a.get(k) or 0) - (b.get(k) or 0)) for k in ks), default=0.0)}
    return out


def build(asof="2026-12-31", step=10, factor=False, src=SRC):
    t0 = time.time()
    cal = calendar(src)
    snap = _load(os.path.join(LAB, "data", "snapshots", asof, "meta.json"))
    uni = sorted(snap.get("universe") or [])
    out = {"asof": asof, "universe_n": len(uni), "calendar": [cal[0], cal[-1], len(cal)],
           "reader_window_max_calendar_span_days": {"2ea3_60td": window_span(cal, 60),
                                                    "3f5d_40td": window_span(cal, 40)},
           "tail_date_window_days": 120,
           "expansion": expansion_stats(uni, src),
           "forecast_tail_equality_date_window": [forecast_tail_equality(uni, a, 120, src)
                                                  for a in ("2026-12-31", "2027-01-04")],
           "forecast_old_k12_equality_at_asof": forecast_old_tail_k12_equality(uni, asof, src),
           "fundamentals_coverage": fundamentals_coverage(uni, cal, step, src)}
    # pit 尾窗在 现文件 vs l50 是否相同（两个 asof）
    eq = []
    for a in ("2026-12-31", "2027-01-04"):
        same = diff = 0
        for s in uni:
            fp = os.path.join(src, "cache", "fundamentals", s + ".json")
            if not os.path.isfile(fp):
                continue
            t1, _ = pit_tail(_load(fp), a)
            t2, _ = pit_tail(full_rows("fundamentals", s, src), a)
            if t1 == t2:
                same += 1
            else:
                diff += 1
        eq.append({"asof": a, "same": same, "differ": diff})
    out["fundamentals_pit_tail_equality"] = eq
    if factor:
        out["factor_counterfactual"] = factor_counterfactual(asof, src)
    out["elapsed_s"] = round(time.time() - t0, 1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", default="2026-12-31")
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--factor", action="store_true")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    out = build(a.asof, a.step, a.factor)
    print(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        print("[json]", a.json, file=sys.stderr)


if __name__ == "__main__":
    main()
