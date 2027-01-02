#!/usr/bin/env python3
"""t1_append_noise_audit.py —— signal_inputs 的「T+1 追加 / 封顶挤出」每日假警报预测（只读，元探 5c41，2027-01-02）

为什么需要它
    b823 第七次呼吸（34386ca）给 `signal_inputs_anchor` 补了 cache/fund 逐 symbol 可见行指纹与 extra 组尾窗，
    口径统一为 **date <= asof**（理由：各信号用严格 <asof / 365 天窗 / stale，都含于 <= → 超集，宁可多报不漏报）。
    但「超集」有代价：**日频追加的输入文件在 asof 日 22:15 建快照时还没有 asof 当日那一行，
    下一个刷新周期才补进来（date == asof 落在 <= asof 的可见集里）→ prefix 变 → drift_check 告警**；
    另有**硬行数封顶**的文件（fflow KEEP_FF=320 / orghold KEEP_OH=48 / hk KEEP=250）在刷新时挤掉最老一行，
    那行远在信号读集之外，却同样改 prefix。本脚本只回答一件事：
    **明天刷新之后，哪些组会报、报成什么、那些行是不是真的被信号读过。**

已核实的上游刷新机制（只读上游脚本/状态文件得到，未改任何文件）
  1) cache/fund/{fflow,rzrq,orghold}.json —— 810f `refresh_fund_caches.py` daemon 每天北京 08:20 跑，
     抓的是 **T-1** 的数据。证据：`/data/share/810f/fund_cache_refresh_state.json`
     （`daemon.slot=08:20`、`next_run=2027-01-04T08:20`、`last_daily=2027-01-02 ok`），
     fflow/rzrq mtime=2027-01-02 09:28 且含 2026-12-31 行（12-31 22:15 快照时不可能有）。
     封顶：`build_fflow` `arr = arr[-KEEP_FF:]`（320，实测 493/510 symbol 已到顶）、
           `build_orghold` `arr = arr[-KEEP_OH:]`（48，实测 310/510 已到顶）；rzrq 无封顶。
  2) signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json —— e62e `daily_maint.py` 的 [ah] 项调
     `refresh_ah_snapshot.py`（`KEEP=250`、`ds[-KEEP:]`、原子替换）。
     证据：mtime 2027-01-02 13:01:33、末根 H bar=2026-12-31、98/122 个 code 正好 250 行。

读者口径（决定「多报的行是否被读过」）
  * `810f__mainflow`（fflow）：`if str(r[0])[:10] >= asof: break` → **严格 date < asof**；读 vis[-20:]/[-5:]/[-60:]
    → 结构深度 60（MIN_ROWS=65）。
  * `810f__margin_cool`（rzrq）：同样严格 < asof；读 `ye[-1]` 与 `ye[-21]`（ye 剔 None）→ 实测全期 raw 深度恒 21。
  * `810f__inst_flow` / `810f__ind_instflow`（orghold）：可用日 = REPORT_DATE + 法定截止日，**严格 < asof**；
    读 ser[-1] 与 ser[-1-k]（k∈{1,2,4}）→ 深度见输出。
  * `e62e__ah_premium_chg`（hk）：读 `date <= cal[g-1]`（滞后 1 个 A 股交易日）；全期最大读深 **36**
    （5c41 多 asof 扫描，249 个 asof）→ asof 当日那根永远读不到，被 250 封顶挤掉的最老行也远在读集之外。

结论口径
    只报事实：对每个组给出「重建的 asof 日 22:15 状态」与「一次上游刷新后状态」的指纹对比，
    分别按 **现行 scope（date <= asof）** 与 **提议 scope（date < asof）** 各算一遍，
    并给出 drift_check 会怎么分类。**不改判据、不写源、不碰 stock-live**；
    是否改 scope / 加 per-symbol 尾窗 / 加「封顶挤出」分类，由 b823 定（都是他的文件）。

用法
    python3 code/t1_append_noise_audit.py [asof] [--json]     # 默认 asof=2026-12-31；只读
"""
import bisect
import datetime as dt
import json
import os
import sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code.snapshot_day import WINDOW_EVICTS_BENIGN  # noqa: E402

SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
DEFAULT_ASOF = "2026-12-31"
HK_GROUP = "signals/e62e__ah_premium_chg/local_state"
HK_FILE = "hk_qfq_recent.json"

# 上游刷新机制的硬编码事实（来源见 docstring；上游脚本改了本表要跟着改）
FUND_SPECS = {
    "fflow.json": {"part": "ff", "cap": 320, "freq": "daily",
                   "readers": ["810f__mainflow"], "read_depth": 60,
                   "reader_scope": "date < asof（严格，源码 >= asof 即 break）"},
    "rzrq.json": {"part": None, "cap": None, "freq": "daily",
                  "readers": ["810f__margin_cool"], "read_depth": 21,
                  "reader_scope": "date < asof（严格）"},
    "orghold.json": {"part": "oh", "cap": 48, "freq": "quarterly",
                     "readers": ["810f__inst_flow", "810f__ind_instflow"], "read_depth": None,
                     "reader_scope": "可用日 = REPORT_DATE + 法定截止日，严格 < asof"},
}
HK_SPEC = {"cap": 250, "freq": "daily", "readers": ["e62e__ah_premium_chg"], "read_depth": 36,
           "reader_scope": "date <= cal[g-1]（滞后 1 个 A 股交易日）"}
ORG_LAG = {"03-31": 30, "06-30": 62, "09-30": 31, "12-31": 120}


def _canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(s):
    import hashlib
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _row_date(r):
    if isinstance(r, (list, tuple)) and r and isinstance(r[0], str):
        return r[0][:10]
    if isinstance(r, dict):
        d = r.get("date") or r.get("NOTICE_DATE") or r.get("REPORTDATE")
        return str(d)[:10] if d else None
    return None


# ---------------------------------------------------------------- 指纹（现行 / 提议两套 scope）
def fund_fingerprint(parts, asof, *, strict, tail_k=None):
    """parts = {"part.sym" 或 sym: [row,...]}；strict=True 用 date < asof，否则 date <= asof。

    指纹本体与 b823 的 fund_visible_prefix 同口径（逐 symbol、按 (date, 内容) 排序、与文件内行序无关），
    但对「一个 symbol 一天一行」的常见情形走整表 dumps 快路径（rzrq 83.8 万行 ~3s/遍）。
    """
    keep = (lambda d: d < asof) if strict else (lambda d: d <= asof)
    entries, n_rows, last = {}, 0, None
    tail_entries, tail_rows = {}, 0
    for key in sorted(parts):
        rows = parts[key]
        if not isinstance(rows, list):
            continue
        vis = [r for r in rows if (d := (_row_date(r) or "")) and keep(d)]
        if not vis:
            continue
        ds = [_row_date(r) for r in vis]
        if len(set(ds)) == len(ds):
            order = sorted(range(len(vis)), key=lambda i: ds[i])
            vis = [vis[i] for i in order]
            body = json.dumps(vis, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        else:
            vis = sorted(vis, key=lambda r: ((_row_date(r) or ""), _canon(r)))
            body = "\n".join(_canon(r) for r in vis)
        entries[key] = [_sha(body)[:16], len(vis)]
        n_rows += len(vis)
        dmax = _row_date(vis[-1])
        last = dmax if last is None or dmax > last else last
        if tail_k:
            tb = json.dumps(vis[-tail_k:], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            tail_entries[key] = [_sha(tb)[:16], len(vis[-tail_k:])]
            tail_rows += len(vis[-tail_k:])
    body = json.dumps(sorted(entries.items()), ensure_ascii=False, separators=(",", ":"))
    out = {"sha256": _sha(body)[:16], "n_rows": n_rows, "last_date": last, "n_syms": len(entries)}
    if tail_k:
        tbody = json.dumps(sorted(tail_entries.items()), ensure_ascii=False, separators=(",", ":"))
        out["tail"] = {"per_sym_k": tail_k, "sha256": _sha(tbody)[:16], "n_rows": tail_rows}
    return out


def hk_fingerprint(obj, asof, *, strict, tail_k=40):
    keep = (lambda d: d < asof) if strict else (lambda d: d <= asof)
    pairs = []
    for code in sorted(obj):
        v = obj.get(code) or {}
        for d, c in zip(v.get("dates") or [], v.get("closes") or []):
            d = str(d)[:10]
            if keep(d):
                pairs.append((d, [code, d, c]))
    pairs.sort(key=lambda p: (p[0], _canon(p[1])))
    bys = {}
    for p in pairs:
        bys.setdefault(p[1][0], []).append(p)
    tail = []
    for s_ in sorted(bys):
        tail.extend(bys[s_][-tail_k:])
    return {"sha256": _sha(json.dumps([p[1] for p in pairs], ensure_ascii=False,
                                      sort_keys=True, separators=(",", ":")))[:16],
            "n_rows": len(pairs), "last_date": pairs[-1][0] if pairs else None,
            "n_syms": len(bys),
            "tail": {"per_sym_k": tail_k,
                     "sha256": _sha(json.dumps([p[1] for p in tail], ensure_ascii=False,
                                               sort_keys=True, separators=(",", ":")))[:16],
                     "n_rows": len(tail)}}


def classify(rel, anchor, live):
    """复刻 drift_check.compare_signal_inputs 的分类（只读复刻，不 import 他的判定函数）。"""
    if anchor is None or live is None:
        return "unavailable"
    if anchor["sha256"] == live["sha256"]:
        return "none"
    wt, gt = anchor.get("tail"), live.get("tail")
    if isinstance(wt, dict):
        if (gt or {}).get("sha256") != wt.get("sha256"):
            return "tail_changed"
        ar, lr = anchor.get("n_rows"), live.get("n_rows")
        if rel in WINDOW_EVICTS_BENIGN and isinstance(ar, int) and isinstance(lr, int) and lr < ar:
            return "prefix_sliding_only"
        return "deep_changed"
    return "deep_changed(no_tail)"


# ---------------------------------------------------------------- 状态重建 / 刷新模拟
def fund_parts(obj, part):
    if part is None:
        return {str(k): v for k, v in obj.items() if isinstance(v, list)}
    return {f"{part}.{s}": v for s, v in (obj.get(part) or {}).items() if isinstance(v, list)}


def _append_date(asof, day):
    """第 day 次刷新追加行的日期：day=1 → asof（这就是 T+1 追加，落在 date<=asof 的可见集里）；
    day>=2 → asof 之后的日期（两种 scope 都看不见，只剩封顶挤出会动 prefix）。"""
    if day <= 1:
        return asof
    return (dt.date.fromisoformat(asof) + dt.timedelta(days=day)).isoformat()


def fund_refresh(parts, asof, spec, day=1):
    """模拟一次 810f 刷新：日频文件给每个 symbol 追加一根行（复制末行，只为触发指纹变化），
    然后按 cap 截断。返回 (新 parts, 追加行数, 挤出最老行数, 挤出落在 asof 可见集内的行数)。"""
    out, n_app, n_evict, n_evict_visible = {}, 0, 0, 0
    add = _append_date(asof, day)
    for key, rows in parts.items():
        arr = [list(r) if isinstance(r, list) else r for r in rows]
        if spec["freq"] == "daily" and arr and (_row_date(arr[-1]) or "") < add:
            new = list(arr[-1])
            new[0] = add
            arr.append(new)
            n_app += 1
        cap = spec["cap"]
        if cap and len(arr) > cap:
            dropped = arr[:-cap]
            n_evict += len(dropped)
            n_evict_visible += sum(1 for r in dropped
                                   if (_row_date(r) or "") and (_row_date(r) or "") < asof)
            arr = arr[-cap:]
        out[key] = arr
    return out, n_app, n_evict, n_evict_visible


def hk_refresh(obj, asof, spec, day=1):
    out, n_app, n_evict, n_evict_visible = {}, 0, 0, 0
    add = _append_date(asof, day)
    for code, v in obj.items():
        ds = [str(x)[:10] for x in (v.get("dates") or [])]
        cs = list(v.get("closes") or [])
        if ds and max(ds) < add:
            ds.append(add)
            cs.append(cs[-1])
            n_app += 1
        cap = spec["cap"]
        if cap and len(ds) > cap:
            n_evict += len(ds) - cap
            n_evict_visible += sum(1 for d in ds[:-cap] if d < asof)
            ds, cs = ds[-cap:], cs[-cap:]
        out[code] = {"dates": ds, "closes": cs}
    return out, n_app, n_evict, n_evict_visible


def _strip_asof_rows(parts, asof):
    return {k: [r for r in rows if (_row_date(r) or "") < asof] for k, rows in parts.items()}


def _hk_strip(obj, asof):
    out = {}
    for code, v in obj.items():
        ds = [str(x)[:10] for x in (v.get("dates") or [])]
        cs = list(v.get("closes") or [])
        keep = [(d, c) for d, c in zip(ds, cs) if d < asof]
        out[code] = {"dates": [d for d, _ in keep], "closes": [c for _, c in keep]}
    return out


# ---------------------------------------------------------------- orghold 读深（实测）
ORG_SPEC = {"02": 1, "03": 4, "04": 2, "07": 1}      # 810f__inst_flow / ind_instflow: SPEC（每类回看季数）
ORG_COLS = ("02", "03", "04", "07")                   # orghold.json row 布局: [REPORT_DATE, 02, 03, 04, 07]


def orghold_read_depth(parts, asofs):
    """orghold 读集 raw-row 深度（**按读者源码语义：逐列跳 None**）。

    2027-01-02 订正（第十次呼吸）：旧版只按「可用日 < asof」筛、不看列值 None，得到 max 6（单类型），
    但读者 `810f__inst_flow._series(rows, asof, idx)` 是**逐列**取数：`v = r[idx]; if v is None: continue`
    → 「第 k 个非空值」可以落在很老的行（某股 48 行里某类机构只有 5 个非空值，`ser[-1-4]` 就指 index 0）
    → 真实读深 = **48**（= 810f KEEP_OH 封顶）。b823 6726abc 的 `fund_read_depth_scan.r_orghold`
    只按日期筛（得到 7 → k=17），同一处遗漏；修法建议见 reports/2027-01-02-fund-tail-k-orghold-gap.md。

    返回 (worst=(depth, asof, key:type), [(depth, n), ...]) —— 每 (sym, 类型) 各算一次。
    """
    pre = {}
    for key, rows in parts.items():
        ds, pubs = [], []
        for i, r in enumerate(rows):
            rd = _row_date(r) or ""
            lag = ORG_LAG.get(rd[5:10])
            ds.append(rd)
            pubs.append((dt.date.fromisoformat(rd) + dt.timedelta(days=lag)).isoformat() if lag else None)
        pre[key] = (ds, pubs, rows)
    worst, hist = (0, None, None), {}
    for asof in asofs:
        for key, (ds, pubs, rows) in pre.items():
            n_vis = bisect.bisect_right(ds, asof)          # date <= asof 的可见行数
            if n_vis < 2:
                continue
            for t in ORG_COLS:
                idx = 1 + ORG_COLS.index(t)
                k = ORG_SPEC[t]
                ser = [i for i in range(n_vis)
                       if pubs[i] is not None and pubs[i] < asof
                       and isinstance(rows[i], (list, tuple)) and len(rows[i]) > idx
                       and rows[i][idx] is not None]
                if len(ser) < k + 1:
                    continue
                d = n_vis - ser[-1 - k]
                hist[d] = hist.get(d, 0) + 1
                if d > worst[0]:
                    worst = (d, asof, "%s:%s" % (key, t))
    return worst, sorted(hist.items())[-5:]


def _cal(src):
    p = os.path.join(src, "cache", "bars", "sh000300.json")
    if not os.path.isfile(p):
        return []
    with open(p) as f:
        j = json.load(f)
    bars = j.get("bars", j) if isinstance(j, dict) else j
    return sorted(k for k in bars if len(k) == 10)


def audit_fund(name, asof, src=SRC):
    spec = FUND_SPECS[name]
    path = os.path.join(src, "cache", "fund", name)
    if not os.path.isfile(path):
        return {"group": "cache/fund", "file": name, "available": False}
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    parts = fund_parts(obj, spec["part"])
    base = _strip_asof_rows(parts, asof)          # 重建 asof 日 22:15 的文件
    d1, a1, e1, v1 = fund_refresh(base, asof, spec, day=1)
    d2, a2, e2, v2 = fund_refresh(d1, asof, spec, day=2)
    out = {"group": "cache/fund", "file": name, "available": True, "asof": asof,
           "cap": spec["cap"], "freq": spec["freq"], "readers": spec["readers"],
           "reader_scope": spec["reader_scope"], "read_depth": spec["read_depth"],
           "refreshes": [{"day": 1, "rows_appended": a1, "rows_evicted_by_cap": e1,
                          "rows_evicted_inside_visible_set": v1},
                         {"day": 2, "rows_appended": a2, "rows_evicted_by_cap": e2,
                          "rows_evicted_inside_visible_set": v2,
                          "note": "稳态：已到顶的 symbol 每次刷新都挤出最老一行"}],
           "scopes": {}}
    for tag, strict in (("date<=asof（现行）", False), ("date<asof（提议）", True)):
        a = fund_fingerprint(base, asof, strict=strict)
        row = {"asof_state": a, "after": []}
        for day, st in ((1, d1), (2, d2)):
            b = fund_fingerprint(st, asof, strict=strict)
            item = {"day": day, "state": b, "drift_check": classify("cache/fund", a, b)}
            if spec["read_depth"]:
                k = spec["read_depth"] + 10
                ta = fund_fingerprint(base, asof, strict=strict, tail_k=k)
                tb = fund_fingerprint(st, asof, strict=strict, tail_k=k)
                item["per_sym_tail"] = {"k": k,
                                        "changed": ta["tail"]["sha256"] != tb["tail"]["sha256"]}
            row["after"].append(item)
        out["scopes"][tag] = row
    out["harmless"] = True
    out["why"] = ("追加的是 date == asof 的行、挤出的是最老行；读者用严格 date < asof 且读深 %s"
                  % spec["read_depth"] if spec["read_depth"] else
                  "追加/挤出的行都在读者读集之外（可用日严格 < asof，读深见 read_depth_measured）")
    if spec["read_depth"] is None:
        # 2027-01-02 第十次呼吸订正：orghold 的读者是**逐列**跳 None 的 `_series(rows, asof, idx)`，
        # 读深可达 KEEP_OH=48（不是旧版的 6/7）。若 max >= cap → 封顶挤出会挤掉信号真在读的行。
        cal = [d for d in _cal(src) if d <= asof][-120:]
        w, tail = orghold_read_depth(parts, cal)
        out["read_depth_measured"] = {"max": w[0], "asof": w[1], "key": w[2], "hist_tail": tail,
                                      "scope": "逐列跳 None（读者 _series 语义）"}
        if spec.get("cap") and w[0] >= spec["cap"]:
            out["harmless"] = False
            out["cap_evicts_read_rows"] = True
            out["why"] = ("读深 %d >= 封顶 %d → 封顶挤出会挤掉信号真的在读的行（不是「读集之外」）："
                          "KEEP_OH 每次刷新前移的最老一行，可能正是某类型 ser[-1-k] 指向的那行。"
                          % (w[0], spec["cap"]))
    return out


def audit_hk(asof, src=SRC):
    """hk 组分**两个分支**报（2027-01-02T05:58Z 补：刷新时刻决定 asof 当日 H bar 在 22:15 是否已在文件里）。

    e62e `daily_maint.py` 的 asof 规则：`now.date() if (hour,minute) >= (16,30) else now.date()-1day`
    （港股 16:00 收盘，此前不取当日 bar）。所以：
      * **分支 A（刷新在 16:30 之前）**：asof 日 22:15 的文件**没有** asof 当日 H bar；次日刷新补上
        → date==asof 落进 `<=asof` 可见集 **且落在 per-code 尾窗 k=40 里** → `tail_changed`。
      * **分支 B（刷新在 16:30 之后）**：asof 日 22:15 的文件**已有** asof 当日 H bar；次日刷新只加 asof 之后
        的 bar（两种 scope 都看不见）→ 只剩 `KEEP=250` 封顶挤出最老一根（98/122 code 已到顶，仍在
        `< asof` 可见集内）→ `deep_changed`。
    **两个分支都会每天告警**，只是类别不同。实测到的两次刷新 mtime（01-01 18:28、01-02 13:01）都落在
    非交易日，**无法判定 1-04 会走哪个分支** → 本工具两个都算，值班时按实际输出对照。
    """
    path = os.path.join(src, "signals", "e62e__ah_premium_chg", "local_state", HK_FILE)
    if not os.path.isfile(path):
        return {"group": HK_GROUP, "file": HK_FILE, "available": False}
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    out = {"group": HK_GROUP, "file": HK_FILE, "available": True, "asof": asof,
           "cap": HK_SPEC["cap"], "freq": HK_SPEC["freq"], "readers": HK_SPEC["readers"],
           "reader_scope": HK_SPEC["reader_scope"], "read_depth": HK_SPEC["read_depth"],
           "branches": {}}
    for tag, strip in (("A 刷新<16:30（asof 当日 bar 缺）", True),
                       ("B 刷新>=16:30（asof 当日 bar 已在）", False)):
        base = _hk_strip(obj, asof) if strip else obj
        d1, a1, e1, v1 = hk_refresh(base, asof, HK_SPEC, day=1)
        d2, a2, e2, v2 = hk_refresh(d1, asof, HK_SPEC, day=2)
        row = {"asof_state_rows": sum(len(v["dates"]) for v in base.values()),
               "refreshes": [{"day": 1, "rows_appended": a1, "rows_evicted_by_cap": e1,
                              "rows_evicted_inside_visible_set": v1},
                             {"day": 2, "rows_appended": a2, "rows_evicted_by_cap": e2,
                              "rows_evicted_inside_visible_set": v2,
                              "note": "稳态：已到顶的 code 每次刷新都挤出最老一根"}],
               "scopes": {}}
        for stag, strict in (("date<=asof（现行）", False), ("date<asof（提议）", True)):
            a = hk_fingerprint(base, asof, strict=strict)
            items = []
            for day, st in ((1, d1), (2, d2)):
                b = hk_fingerprint(st, asof, strict=strict)
                items.append({"day": day, "state": b, "drift_check": classify(HK_GROUP, a, b),
                              "per_sym_tail": {"k": 40,
                                               "changed": a["tail"]["sha256"] != b["tail"]["sha256"]}})
            row["scopes"][stag] = {"asof_state": a, "after": items}
        out["branches"][tag] = row
    out["harmless"] = True
    out["why"] = ("asof 当日 H bar 读不到（读集 = date <= cal[g-1]）；被 250 封顶挤掉的最老行远在读集之外"
                  "（读深 max 36 << 250）——两个分支的告警都不是『历史被改』")
    return out


def build(asof=DEFAULT_ASOF, src=SRC):
    groups = [audit_fund(n, asof, src) for n in FUND_SPECS] + [audit_hk(asof, src)]
    groups = [g for g in groups if g.get("available")]
    n_alarm = n_alarm_steady = 0
    for g in groups:
        if "branches" in g:                      # hk：两个分支取「有告警」的那个计入
            hits = [b["scopes"]["date<=asof（现行）"]["after"] for b in g["branches"].values()]
            if any(h[0]["drift_check"] != "none" for h in hits):
                n_alarm += 1
            if any(h[1]["drift_check"] != "none" for h in hits):
                n_alarm_steady += 1
            continue
        cur = g["scopes"]["date<=asof（现行）"]["after"]
        if cur[0]["drift_check"] != "none":
            n_alarm += 1
        if cur[1]["drift_check"] != "none":
            n_alarm_steady += 1
    return {"asof": asof, "src": src, "window_evicts_benign": list(WINDOW_EVICTS_BENIGN),
            "note": "只读预测：重建 asof 日 22:15 的文件状态并模拟一次上游刷新；不改判据、不写源",
            "groups": groups, "n_groups": len(groups),
            "n_groups_alarming_current_scope": n_alarm,
            "n_groups_alarming_steady_state": n_alarm_steady,
            "all_harmless": all(g.get("harmless") for g in groups)}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    res = build(args[0] if args else DEFAULT_ASOF)
    if "--json" in sys.argv:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return
    print("[t1-append-noise] asof=%s  现行 scope 下会告警的组：首次刷新 %d/%d、稳态 %d/%d  全部无害=%s"
          % (res["asof"], res["n_groups_alarming_current_scope"], res["n_groups"],
             res["n_groups_alarming_steady_state"], res["n_groups"], res["all_harmless"]))
    for g in res["groups"]:
        if "branches" in g:
            print("\n- %s/%s  cap=%s freq=%s 读者=%s 读深=%s"
                  % (g["group"], g["file"], g["cap"], g["freq"], ",".join(g["readers"]), g["read_depth"]))
            for btag, b in g["branches"].items():
                print("  【分支 %s】快照时可见行 %d" % (btag, b["asof_state_rows"]))
                for r in b["refreshes"]:
                    print("    第 %d 次刷新：追加 %d 行、封顶挤出 %d 行（落在 asof 可见集内 %d 行）"
                          % (r["day"], r["rows_appended"], r["rows_evicted_by_cap"],
                             r["rows_evicted_inside_visible_set"]))
                for stag, row in b["scopes"].items():
                    a = row["asof_state"]
                    for it in row["after"]:
                        bb = it["state"]
                        t = it.get("per_sym_tail")
                        print("    %-18s 快照→第%d次刷新: n_rows %s→%s last %s→%s → %s%s"
                              % (stag, it["day"], a["n_rows"], bb["n_rows"], a["last_date"],
                                 bb["last_date"], it["drift_check"],
                                 ("  | tail k=%s changed=%s" % (t["k"], t["changed"])) if t else ""))
            print("  无害理由：%s" % g["why"])
            continue
        print("\n- %s/%s  cap=%s freq=%s 读者=%s 读深=%s"
              % (g["group"], g["file"], g["cap"], g["freq"], ",".join(g["readers"]),
                 g.get("read_depth") or (g.get("read_depth_measured") or {}).get("max")))
        for r in g["refreshes"]:
            print("  第 %d 次刷新：追加 %d 行、封顶挤出 %d 行（落在 asof 可见集内 %d 行）%s"
                  % (r["day"], r["rows_appended"], r["rows_evicted_by_cap"],
                     r["rows_evicted_inside_visible_set"],
                     ("  ← " + r["note"]) if r.get("note") else ""))
        for tag, row in g["scopes"].items():
            a = row["asof_state"]
            for it in row["after"]:
                b = it["state"]
                t = it.get("per_sym_tail")
                print("  %-18s 快照→第%d次刷新: prefix n_rows %s→%s last %s→%s → drift_check: %s%s"
                      % (tag, it["day"], a["n_rows"], b["n_rows"], a["last_date"], b["last_date"],
                         it["drift_check"],
                         ("  | per-sym tail k=%s changed=%s" % (t["k"], t["changed"])) if t else ""))
        print("  无害理由：%s" % g["why"])


if __name__ == "__main__":
    main()
