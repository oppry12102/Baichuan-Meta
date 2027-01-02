#!/usr/bin/env python3
"""drift_check.py —— 不可变快照 vs 上游当前 live 状态 的漂移审计（只读，诊断）

用法:
    python3 code/drift_check.py 2026-12-31 [--snapshots DIR] [--src DIR] [--out DIR]

背景（2027-01-02 元尺）: 快照只追加不改旧，但上游 `stock-live/state/` 是活的——
信号上架/退役、权重再分配、bar 源升级都会在快照之后继续发生。本脚本只回答一件事：
**这份快照记录的那一天，与今天 live 里的同一天差了什么**，不修任何东西。

检查项（全部只读）:
  runs/<sid>.json   只存在于快照 / 只存在于 live / 分数变化（股票数、最大绝对差、秩相关、topN 交集）
  weights.json      sha、权重集合增删、sum、history 当日权重是否一致
  registry.json     present 翻转（退役/上架）、新增/消失的 sid
  mother_curve.json sha 是否一致
  meta.json ctx     ctx 文件 sha 是否一致（meta 只记了 sha，不拷本体）
退出码 0=无漂移 1=有漂移 2=跑不起来（缺文件）。
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code.snapshot_day import (FETCH_CAP, WINDOW_EVICTS_BENIGN, extra_input_prefix,  # noqa: E402  单一口径
                               fund_visible_prefix, signal_input_prefix)
DEFAULT_SNAP = os.path.join(LAB, "data", "snapshots")
DEFAULT_SRC = "/data/share/stock-live"
DEFAULT_OUT = os.path.join(LAB, "data", "diag")

# 平台信号指纹里 meta.json 的「行为字段」白名单（唯一事实来源在 stock-live src/core.py，
# 2027-01-02 08:46 commit 7857104 起纯文字补注不再触发重算）。这里只镜像一份用于漂移审计：
# 行为字段变了 = 池的身份变了，即使 signal.py sha 与 present 都没动。
META_BEHAVIOR_KEYS = ("allow_network", "engine_cfg", "horizon_days", "max_single_target",
                      "mem_mb", "params", "target_exposure", "timeout_s", "top_n", "weighting")
META_BEHAVIOR_SOURCE = "stock-live src/core.py::META_BEHAVIOR_KEYS @ 7857104 (2027-01-02 08:46)"


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _meta_behavior(meta):
    """meta 的行为子集；与平台指纹同口径：缺省键保留「未写」态（写回 null 与不写不等价）。"""
    meta = meta or {}
    return {k: meta.get(k) for k in META_BEHAVIOR_KEYS if k in meta}


def read_upstream_status(src):
    """采样时刻的 state/status.json 读数（只读）。缺文件 → available=False。"""
    p = os.path.join(src, "state", "status.json")
    if not os.path.isfile(p):
        return {"available": False, "path": p}
    try:
        st = _load(p)
    except (OSError, ValueError):
        return {"available": False, "path": p}
    out = {"available": True, "path": p}
    for k in ("running", "phase", "reason", "last_reason", "asof", "last_settled_asof",
              "n_signals", "n_active", "n_leak", "last_settle_ts", "last_settle_duration_s",
              "last_fingerprint", "last_skip_reason", "updated_at", "pid"):
        out[k] = st.get(k)
    return out


def read_upstream_report(src, asof):
    """采样时刻的 reports/<asof>.md 首行「生成时间 / 触发」（只读）。

    注意路径是 <src>/reports/<asof>.md（不是 state/reports/；2027-01-02 元尺自查订正）。
    这份报告会被后续每一轮重算覆盖写，所以必须**在采样时**把 reason 记进漂移账。
    """
    p = os.path.join(src, "reports", f"{asof}.md")
    if not os.path.isfile(p):
        return {"available": False, "path": p}
    try:
        with open(p, encoding="utf-8") as f:
            head = f.read(4000)
    except OSError:
        return {"available": False, "path": p}
    g = re.search(r"生成时间：\s*([0-9][0-9:\-\s]*)", head)
    t = re.search(r"触发：\s*(\S+)", head)
    return {"available": True, "path": p, "sha256": _sha(p),
            "generated_at": g.group(1).strip() if g else None,
            "trigger": t.group(1) if t else None}


def read_upstream_revision_ledger(src):
    """上游自有缓存（val/forecast/fundamentals）的修订事件账（只读）。

    2027-01-02 a94c#1110 新加：`state/cache_revision_events.jsonl`，每次 16:05 整份覆盖前按
    自然键对比，同一键内容变了记 revised、旧有新无记 removed（窗口滑动 = window_evicted 只
    计数不写账）。**该账 2027-01-02 才存在**——此前（含 sh688072 12-30 total_shares 那次）
    的修订没有留痕，只能靠本文件的 signal_inputs 物证。只报事实，不进 drift 判定。
    """
    p = os.path.join(src, "state", "cache_revision_events.jsonl")
    if not os.path.isfile(p):
        return {"available": False, "path": p}
    n = 0
    by_kind = {}
    by_change = {}
    last = None
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                n += 1
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                by_kind[e.get("kind")] = by_kind.get(e.get("kind"), 0) + 1
                by_change[e.get("change")] = by_change.get(e.get("change"), 0) + 1
                last = e
    except OSError:
        return {"available": False, "path": p}
    return {"available": True, "path": p, "sha256": _sha(p), "n_events": n,
            "by_kind": by_kind, "by_change": by_change, "last_event": last}


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _load(p):
    with open(p) as f:
        return json.load(f)


def _rank(sc):
    items = [(k, v) for k, v in sc.items()
             if k != "sh000300" and isinstance(v, (int, float)) and not isinstance(v, bool)]
    items.sort(key=lambda kv: (-kv[1], kv[0]))
    return [k for k, _ in items]


def _spearman_by_rank(a, b):
    ra = {s: i for i, s in enumerate(a)}
    rb = {s: i for i, s in enumerate(b)}
    common = [s for s in ra if s in rb]
    n = len(common)
    if n < 3:
        return None
    d2 = sum((ra[s] - rb[s]) ** 2 for s in common)
    return round(1 - 6 * d2 / (n * (n * n - 1)), 6)


def compare_runs(snap_dir, live_dir):
    if not os.path.isdir(live_dir):
        return {"error": f"live runs 目录不存在: {live_dir}"}
    sn = sorted(f for f in os.listdir(snap_dir) if f.endswith(".json"))
    lv = sorted(f for f in os.listdir(live_dir) if f.endswith(".json"))
    only_snap = sorted(set(sn) - set(lv))
    only_live = sorted(set(lv) - set(sn))
    moved = []
    for fn in sorted(set(sn) & set(lv)):
        a = _load(os.path.join(snap_dir, fn))
        b = _load(os.path.join(live_dir, fn))
        sa = a.get("scores") or {}
        sb = b.get("scores") or {}
        if sa == sb:
            continue
        keys = set(sa) | set(sb)
        max_abs = 0.0
        n_moved = 0
        for k in keys:
            va, vb = sa.get(k), sb.get(k)
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                d = abs(va - vb)
                if d > 0:
                    n_moved += 1
                    max_abs = max(max_abs, d)
            elif va != vb:
                n_moved += 1
        ra, rb = _rank(sa), _rank(sb)
        moved.append({
            "sid": fn[:-5], "n_scores": [len(sa), len(sb)], "n_stocks_moved": n_moved,
            "max_abs_score_diff": max_abs, "rank_spearman": _spearman_by_rank(ra, rb),
            "top10_overlap": len(set(ra[:10]) & set(rb[:10])),
            "top20_overlap": len(set(ra[:20]) & set(rb[:20])),
        })
    return {"n_snapshot": len(sn), "n_live": len(lv), "only_in_snapshot": only_snap,
            "only_in_live": only_live, "n_scores_changed": len(moved), "changed": moved}


def compare_weights(snap_dir, live_dir, asof):
    sp, lp = os.path.join(snap_dir, "weights.json"), os.path.join(live_dir, "weights.json")
    if not (os.path.isfile(sp) and os.path.isfile(lp)):
        return {"error": "缺 weights.json"}
    a, b = _load(sp), _load(lp)
    wa, wb = a.get("weights") or {}, b.get("weights") or {}
    out = {
        "snapshot_sha256": _sha(sp), "live_sha256": _sha(lp),
        "same_bytes": _sha(sp) == _sha(lp),
        "n_snapshot": len(wa), "n_live": len(wb),
        "added": sorted(set(wb) - set(wa)), "removed": sorted(set(wa) - set(wb)),
        "sum_snapshot": round(sum(wa.values()), 10), "sum_live": round(sum(wb.values()), 10),
    }
    common = set(wa) & set(wb)
    diffs = [abs(wa[s] - wb[s]) for s in common]
    out["n_changed"] = sum(1 for d in diffs if d > 0)
    out["max_abs_diff"] = max(diffs) if diffs else 0.0

    def hist_day(j):
        for row in j.get("history") or []:
            if row.get("date") == asof:
                return row.get("weights") or {}
        return {}

    ha, hb = hist_day(a), hist_day(b)
    out["history_asof_same"] = ha == hb
    out["history_asof_n"] = [len(ha), len(hb)]
    return out


def _scores_delta(snap_dir, live_dir, asof, sid):
    """同一 sid 在快照与 live 的 runs/<asof> 分数差（只读）；缺任一侧返回 None。"""
    q = os.path.join(snap_dir, "runs", sid + ".json")
    r = os.path.join(live_dir, "runs", asof, sid + ".json")
    if not (os.path.isfile(q) and os.path.isfile(r)):
        return None
    sqa = (_load(q).get("scores") or {})
    sqb = (_load(r).get("scores") or {})
    keys = set(sqa) | set(sqb)
    return {"scores_changed": sum(1 for k in keys if sqa.get(k) != sqb.get(k)),
            "max_abs_score_delta": max(
                (abs((sqa.get(k) or 0) - (sqb.get(k) or 0)) for k in keys), default=0.0)}


def compare_registry(snap_dir, live_dir, asof=None):
    """registry 差异。池的身份是 (sid, signal.py sha256, meta 行为字段) 三元组，不只是 sid 集合。

    * present_flipped：present 翻转（退役/上架）；
    * code_sha_changed：present 同值但 signal.py sha256 变了的 sid
      （2027-01-02 元探 5c41 指出的盲区：4741__evt_first/subst 代码换版、present 未翻转、
      旧版只报 added/removed/present_flipped → 完全漏检）；
    * meta_behavior_changed：meta.json 的行为字段（top_n/params/weighting/...）变了的 sid
      （2027-01-02 元尺补：平台 7857104 把行为字段单列进指纹；行为字段改动不改 signal.py sha）；
    * asof 给了就对后两者顺带读快照与 live 的 runs/<asof>/<sid>.json，报当日 scores 是否真的变了
      （身份换了不必然改分：4741 两路这次 scores 逐只 0 变化，只是追加数据源说明）。
    """
    sp, lp = os.path.join(snap_dir, "registry.json"), os.path.join(live_dir, "registry.json")
    if not (os.path.isfile(sp) and os.path.isfile(lp)):
        return {"error": "缺 registry.json"}
    a, b = _load(sp), _load(lp)
    out = {"n_snapshot": len(a), "n_live": len(b),
           "added": sorted(set(b) - set(a)), "removed": sorted(set(a) - set(b)),
           "present_flipped": [], "code_sha_changed": [], "meta_behavior_changed": []}
    for sid in sorted(set(a) & set(b)):
        pa, pb = a[sid].get("present"), b[sid].get("present")
        sa, sb = a[sid].get("sha256"), b[sid].get("sha256")
        if pa != pb:
            out["present_flipped"].append({"sid": sid, "snapshot_sha": sa, "live_sha": sb,
                                           "present": [pa, pb]})
        if sa and sb and sa != sb:
            row = {"sid": sid, "snapshot_sha": sa, "live_sha": sb, "present": [pa, pb]}
            if asof:
                d = _scores_delta(snap_dir, live_dir, asof, sid)
                if d:
                    row.update(d)
            out["code_sha_changed"].append(row)
        ba, bb = _meta_behavior(a[sid].get("meta")), _meta_behavior(b[sid].get("meta"))
        if ba != bb:
            # 「未写」与「显式 null」在平台指纹里不等价（实测 fp 不同）→ 键的有无本身也要比
            keys = sorted(k for k in set(ba) | set(bb)
                          if (k in ba) != (k in bb) or ba.get(k) != bb.get(k))
            row = {"sid": sid, "keys": keys, "present": [pa, pb],
                   "snapshot_meta": {k: ba.get(k) for k in keys},
                   "live_meta": {k: bb.get(k) for k in keys}}
            if asof:
                d = _scores_delta(snap_dir, live_dir, asof, sid)
                if d:
                    row.update(d)
            out["meta_behavior_changed"].append(row)
    out["n_code_sha_changed"] = len(out["code_sha_changed"])
    out["n_code_sha_changed_scores_moved"] = sum(
        1 for x in out["code_sha_changed"] if x.get("scores_changed"))
    out["n_meta_behavior_changed"] = len(out["meta_behavior_changed"])
    out["n_meta_behavior_changed_scores_moved"] = sum(
        1 for x in out["meta_behavior_changed"] if x.get("scores_changed"))
    return out


def compare_file(snap_dir, live_dir, name):
    sp, lp = os.path.join(snap_dir, name), os.path.join(live_dir, name)
    if not (os.path.isfile(sp) and os.path.isfile(lp)):
        return {"error": f"缺 {name}"}
    return {"snapshot_sha256": _sha(sp), "live_sha256": _sha(lp),
            "same_bytes": _sha(sp) == _sha(lp)}


def compare_ctx(snap_dir, live_dir, asof):
    mp = os.path.join(snap_dir, "meta.json")
    if not os.path.isfile(mp):
        return {"error": "缺 meta.json"}
    meta = _load(mp)
    ctx = meta.get("ctx") or {}
    want = ctx.get("sha256")
    live_ctx = os.path.join(live_dir, "ctx", f"ctx_{asof}.json")
    if not os.path.isfile(live_ctx):
        return {"error": f"live ctx 不存在: {live_ctx}"}
    got = _sha(live_ctx)
    return {"snapshot_meta_sha256": want, "live_sha256": got,
            "same": want == got, "snapshot_size": ctx.get("size"),
            "live_size": os.path.getsize(live_ctx)}


def _parse_at(s):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


# 同值容差镜像（唯一事实来源：stock-live src/market.py::_same_bar_value，2027-01-02）：
# 绝对底 **1e-3** 是上游 **f5ea338（2027-01-02 17:51 北京，a1de#5577 D5）** 才提上来的；
# 8e63b8a（15:52）那版是 **1e-4**（max(1e-4, 1e-7*level)）。绝对容差不是相对（e62e #5664 / b7a5e33）。
# a94c mail#783 的口径是「同值换源不算漂移」；上游用这个判据分 same_value_source_change / source_change，
# 本文件镜像它来判「这一格 close 到底算不算变了」——事件账里旧 source_change 的差是绝对 1e-4~1e-3 级
# （470 条指数 4 位小数舍入差）：底 1e-4 下 473 格只有 3 格容差内、底 1e-3 下 473/473 全容差内
# （5c41 第十二次呼吸复核 reports/2027-01-02-bar-events-volume-and-mask-split.md §2）。
# 只影响漂移判定里的计数归类；`net_close_changed` 明细仍逐格给出（带 within_tol 标记）。
# `BAR_SAME_ABS_FLOOR_OLD` = 8e63b8a 那版的底，只作读数对照（两代容差下各几格进容差）。
BAR_SAME_ABS_FLOOR = 1e-3
BAR_SAME_ABS_FLOOR_OLD = 1e-4
BAR_SAME_REL = 1e-7


def _bar_same_value(a, b, floor=None):
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return a == b
    fl = BAR_SAME_ABS_FLOOR if floor is None else floor
    return abs(a - b) <= max(fl, BAR_SAME_REL * max(abs(a), abs(b)))


def compare_bar_events(snap_dir, src, asof):
    """cache/bars 源事件审计（2027-01-02 按 a94c mail#783 口径）：
    * 只按事件 `at` 时间戳筛「快照之后」，不按行序/日期前缀；
    * kind=source_upgrade 的 tail_day_source_preferred_upgrade / same_value_source_change
      只换 src 元数据、close/volume 同值 → **不算漂移**；
    * 只认 (day, symbol) 的 **净** close 变化（同一格多次事件首尾比较，改回去不算）；
      净变化只用**带 previous_close+close 的事件**（value-carrying）首尾比较：
      `protected_official` / `fill` / 早期无 close 的 `source_change` 不带值，若它们落在格子首/末，
      旧写法（evs[0].previous_close / evs[-1].close）会把真实净变化静默吞掉 → 2027-01-02 第十二次呼吸改；
      口子规模分 head/tail 两个计数（5c41 复核 8b35dbe：被吞的 1 格 12-10 sh000300 是**遮头**，
      不在 91 个无值收尾格里）：
        `n_cells_valueless_head` / `n_cells_valueless_tail`（格首/格末事件无值）
        `n_masked_by_valueless_head` / `n_masked_by_valueless_tail`（旧写法真会吞掉的净变化，
        按遮头/遮尾分开；遮尾=格末无值、遮头=格首无值；合成用例两种各 1）
    * 只对 day >= asof（快照日及之后 = 我们自己会用的日子）的净变化计入 drift。
    * **volume-only 不改判定（只报事实，5c41 复核 8b35dbe）**：判据只认净 close → close 同值/容差内
      而 volume 超容差（12-31 有 8 格 source_upgrade +0.8%~3.7%，10 路信号读 volume 权重 0.1969）
      会报 0。这里加 `n_vol_only_changed` / `n_vol_only_changed_relevant` + 明细 `vol_only_changed`
      （容差镜像 _same_bar_value 现 HEAD 底 1e-3），summarise 打一行；**不进 drift 判定**（a94c#783 口径未变）。
    """
    sp = os.path.join(snap_dir, "meta.json")
    ep = os.path.join(src, "state", "bar_source_events.jsonl")
    if not (os.path.isfile(sp) and os.path.isfile(ep)):
        return {"available": False}
    meta = _load(sp)
    created = meta.get("created_at_utc")
    cut = _parse_at(str(created).replace("Z", "+00:00")) if created else None
    rows = []
    with open(ep, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    after = []
    for r in rows:
        t = _parse_at(r.get("at"))
        if t is not None and cut is not None and t > cut:
            after.append(r)
    kinds = {}
    for r in after:
        k = str(r.get("kind"))
        kinds[k] = kinds.get(k, 0) + 1
    cells = {}
    for r in after:
        cells.setdefault((str(r.get("day")), str(r.get("symbol"))), []).append(r)
    net = []
    vol_only = []
    n_valueless_head = n_valueless_tail = 0
    n_masked_head = n_masked_tail = 0
    for (day, sym), evs in sorted(cells.items()):
        evs.sort(key=lambda r: str(r.get("at")))
        # 2027-01-02（第十二次呼吸）v2（5c41 8b35dbe 复核）：净 close 变化必须用**带 close 字段的事件**算。
        # protected_official / fill / 早期无 close 的 source_change 都不带 previous_close+close；
        # 旧写法拿 evs[0].previous_close / evs[-1].close，这类事件一旦落在格子的**首/末位**，
        # 真实净变化会被静默吞掉（合成复现：10.0→10.5 + 尾随 protected_official → n_net=0）。
        # 遮头（格首无值）与遮尾（格末无值）分开数：实况被吞的 1 格 12-10 sh000300 是**遮头**
        # （格首 protected_official → previous_close=None），不在 91 个无值收尾格里。
        ve = [e for e in evs if e.get("previous_close") is not None and e.get("close") is not None]
        if evs[0].get("previous_close") is None:
            n_valueless_head += 1
        if evs[-1].get("close") is None:
            n_valueless_tail += 1
        if not ve:
            continue
        c0, c1 = ve[0].get("previous_close"), ve[-1].get("close")
        # 旧写法（evs[0].previous_close, evs[-1].close）会怎样：None → 整格跳过
        old_pair = (evs[0].get("previous_close"), evs[-1].get("close"))
        old_missed = (old_pair[0] is None or old_pair[1] is None) and c0 != c1
        old_diff = (old_pair[0] is not None and old_pair[1] is not None
                    and (old_pair[0], old_pair[1]) != (c0, c1))
        if old_missed or old_diff:
            if old_pair[0] is None:
                n_masked_head += 1
            else:
                n_masked_tail += 1
        # volume-only（只报事实，不改判定）：close 同值或容差内，而 volume 首末超容差。
        v0, v1 = ve[0].get("previous_volume"), ve[-1].get("volume")
        if v0 is not None and v1 is not None and c0 is not None and c1 is not None:
            close_same_tol = (c0 == c1) or _bar_same_value(c0, c1)
            if close_same_tol and v0 != v1 and not _bar_same_value(v0, v1):
                vol_only.append({"day": day, "symbol": sym, "close": c0,
                                 "vol_from": v0, "vol_to": v1,
                                 "vol_rel": abs(v1 / v0 - 1.0) if v0 else None,
                                 "on_or_after_asof": day >= asof,
                                 "kinds": [e.get("kind") for e in evs]})
        if c0 is None or c1 is None or c0 == c1:
            continue
        rel = abs(c1 / c0 - 1.0) if c0 else None
        within_tol = _bar_same_value(c0, c1)
        net.append({"day": day, "symbol": sym, "n_events": len(evs),
                    "n_value_events": len(ve),
                    "close_from": c0, "close_to": c1,
                    "abs_rel": rel, "within_tol": within_tol,
                    "within_tol_floor1e4": _bar_same_value(c0, c1, BAR_SAME_ABS_FLOOR_OLD),
                    "on_or_after_asof": day >= asof})
    # 判定仍按**严格**不等（保守：任何净 close 变化都进 relevant，与 2027-01-02 已落盘的
    # 漂移账/notes §14 口径一致）；within_tol 只作读数分级（同值换源的那类 1e-7 级舍入差
    # 标出来，别把 2.5e-8 当成真改值，也别把真改值当成噪声）。
    relevant = [x for x in net if x["on_or_after_asof"]]
    sub_tol = [x for x in relevant if x["within_tol"]]
    vol_rel = [x for x in vol_only if x["on_or_after_asof"]]
    return {"available": True, "snapshot_created_at_utc": created,
            "n_events": len(rows), "n_events_after_snapshot": len(after),
            "kinds_after": kinds, "n_net_close_changed": len(net),
            "net_close_changed": net, "n_net_close_changed_relevant": len(relevant),
            "net_close_changed_relevant": relevant,
            "n_net_close_changed_relevant_subtol": len(sub_tol),
            "net_close_changed_relevant_subtol": sub_tol,
            "n_net_close_within_tol": sum(1 for x in net if x["within_tol"]),
            "n_net_close_within_tol_floor1e4": sum(1 for x in net
                                                  if x["within_tol_floor1e4"]),
            "n_cells_valueless_head": n_valueless_head,
            "n_cells_valueless_tail": n_valueless_tail,
            "n_masked_by_valueless_head": n_masked_head,
            "n_masked_by_valueless_tail": n_masked_tail,
            "n_vol_only_changed": len(vol_only),
            "n_vol_only_changed_relevant": len(vol_rel),
            "vol_only_changed_relevant": vol_rel,
            "same_value_tol": {"abs_floor": BAR_SAME_ABS_FLOOR,
                               "abs_floor_old": BAR_SAME_ABS_FLOOR_OLD, "rel": BAR_SAME_REL,
                               "source": "stock-live src/market.py::_same_bar_value @ f5ea338 (1e-3); 8e63b8a was 1e-4"},
            "max_abs_rel_relevant": max((x["abs_rel"] or 0.0 for x in relevant), default=0.0)}


def _trim_prefix(pre):
    """前缀字典的紧凑版（去掉逐 symbol 明细 syms，只留摘要与 n_syms）→ 漂移账不膨胀。"""
    if not isinstance(pre, dict):
        return pre
    out = {k: v for k, v in pre.items() if k != "syms"}
    if "syms" in pre and isinstance(pre["syms"], dict):
        out["n_syms"] = len(pre["syms"])
    return out


def compare_signal_inputs(snap_dir, src, asof):
    """信号输入的磁盘文件（cache/val、cache/forecast、cache/fund、cache/fundamentals）快照后是否被改写。

    **只报事实、不进 drift 判定**：
      * `n_prefix_changed` = 点时前缀（date <= asof 的行）被改写的文件数。
      * **`n_tail_changed` = 「信号实际看得到的最后 K 行」被改写的文件数 —— 这才是会让已 settle 日
        改分的那种修订**（2027-01-02 a94c#1110 告知：上游 cache/val 是「今天−800 天」滚动窗口、
        forecast/fundamentals 是 limit=12，每天 16:05 刷新会挤掉最老的行 = window_evicted 不算修订；
        全前缀 sha 会因此每天变（实测 489/510 个 val 文件）→ 只看 tail 才不误报）。
        prefix 变了而 tail 没变 → 记 `n_prefix_sliding_only`（窗口滑动，不动信号可见数据）。
        **cache/fundamentals 例外（2027-01-02 be32#1236；第十一次呼吸改 pit 尾窗）**：读它的信号按
        REPORTDATE 取行、NOTICE_DATE 有并列，且**全部经 ctx["fundamentals"]**（= load_fundamentals_pit：
        ND<asof、按 REPORTDATE 升序末 12）→ 尾窗 = **pit 尾窗**（ND<asof 内按 REPORTDATE 末 12，带并列
        整组；anchor tail.kind='pit'）。读集 ⊆ 尾窗是恒等式；读行被挤出（cap=50 满窗时）也会让尾窗变
        → 该目录的 n_tail_changed 含义是「ctx 契约可能变了（改写或滑出）」。
        **cache/forecast（第十一次呼吸）**：尾窗 = 自然日窗 120 天（(asof-120d, asof]；kind='date_window'），
        读者 60td 的最大自然日跨度 101 天；与文件长度 / 同日并列截断 / 上游 fetch limit 12→50 无关。
        读数纪律见 docs/RUNBOOK.md。
      * `n_file_changed` = 整文件 sha 变了（含例行追加、mtime 抖动）—— 仅作旁证，噪声大。
    旧快照没有 signal_inputs_anchor.json → available=False（不猜）。
    未覆盖：d624 公告库、signals/*/local_state、信号联网取数（见锚点里的 not_covered）。
    `upstream_revision_ledger` = a94c 2027-01-02 新建的 state/cache_revision_events.jsonl 读数
    （只读、只报事实；该账 2027-01-02 才存在，之前的历史修订无留痕）。
    """
    ap = os.path.join(snap_dir, "signal_inputs_anchor.json")
    if not os.path.isfile(ap):
        # 旧快照没有锚点：仍报上游修订账（全局事实，不依赖锚点）
        return {"available": False,
                "upstream_revision_ledger": read_upstream_revision_ledger(src)}
    a = _load(ap)
    out = {"available": True, "anchor_created_at_utc": a.get("created_at_utc"),
           "not_covered": a.get("not_covered"), "dirs": {}, "prefix_changed": [],
           "tail_changed": [], "deep_changed": [], "cap_evicted": []}
    n_file = n_pre = n_tail = n_slide = n_deep = n_missing = n_new = n_pre_nt = n_cap = 0
    # 主组（cache/*）用 signal_input_prefix；补充组（d624 / local_state）用 extra_input_prefix，
    # 其余逻辑同构（整文件 sha 变了才去解析前缀，省时）。
    groups = [(rel, d, False) for rel, d in (a.get("dirs") or {}).items()]
    groups += [(rel, d, True) for rel, d in (a.get("extra") or {}).items()]
    for rel, d, is_extra in groups:
        base = d.get("root") if is_extra else os.path.join(src, rel)
        files = d.get("files") or {}
        c = m = n = pc = tc = sc = dc = nt = ce = 0
        for name, want in sorted(files.items()):
            fp = os.path.join(base, name)
            if not os.path.isfile(fp):
                m += 1
                continue
            if _sha(fp) == want.get("sha256"):
                continue  # 整文件没变 → 前缀/尾窗必然没变（省掉 134MB 的重复解析）
            c += 1
            wp = want.get("prefix")
            if isinstance(wp, dict):
                got = extra_input_prefix(fp, rel, asof) if is_extra else signal_input_prefix(fp, rel, asof)
                if got is None and (wp.get("kind") == "fund_visible_rows" or rel == "cache/fund"):
                    got = fund_visible_prefix(fp, rel, asof)   # cache/fund：逐 symbol 可见行
                # 口径升级保护（2027-01-02 第九次呼吸）：锚点是旧口径（date<=asof）而今天按新口径
                # （date<asof）重算 → sha 必然不同，但那是**口径差**不是修订。如实记 scope_mismatch，
                # 不混进 prefix_changed（旧锚点无 date_cmp 字段 → 视作 le）。
                if isinstance(wp, dict) and isinstance(got, dict) and (
                        (wp.get("date_cmp") or "le") != (got.get("date_cmp") or "le")):
                    out.setdefault("scope_mismatch", []).append({
                        "dir": rel, "file": name,
                        "anchor_scope": wp.get("scope"), "live_scope": got.get("scope")})
                    continue
                # be32#1447 §3a：无行对象的 state 文件（ann_supp_state.json：covered_through 等）前缀恒为
                # sha256("[]") → 不能靠 prefix 看它推进；另比 nonrow_sha256（去易变字段后的整对象 sha）。
                if isinstance(wp, dict) and isinstance(got, dict) and wp.get("nonrow_sha256") \
                        and got.get("nonrow_sha256") and wp.get("nonrow_sha256") != got.get("nonrow_sha256") \
                        and (not got or got.get("sha256") == wp.get("sha256")):
                    out.setdefault("state_changed", []).append({
                        "dir": rel, "file": name,
                        "anchor_nonrow_sha": wp.get("nonrow_sha256"),
                        "live_nonrow_sha": got.get("nonrow_sha256"),
                        "scope": wp.get("nonrow_scope")})
                    continue
                if not got or got.get("sha256") != wp.get("sha256"):
                    pc += 1
                    if len(out["prefix_changed"]) < 40:
                        out["prefix_changed"].append({
                            "dir": rel, "file": name,
                            "anchor_prefix": _trim_prefix(wp), "live_prefix": _trim_prefix(got)})
                    wt = wp.get("tail")
                    if isinstance(wt, dict):
                        gt = (got or {}).get("tail") or {}
                        if gt.get("sha256") != wt.get("sha256"):
                            tc += 1
                            if len(out["tail_changed"]) < 40:
                                out["tail_changed"].append({
                                    "dir": rel, "file": name, "k": wt.get("k"),
                                    "per_sym_k": wt.get("per_sym_k"),
                                    "keys": wt.get("keys"), "scope": wt.get("scope"),
                                    "kind": wt.get("kind"), "window_days": wt.get("window_days"),
                                    "cap": wt.get("cap") if wt.get("cap") is not None else FETCH_CAP.get(rel),
                                    "anchor_tail": wt, "live_tail": gt})
                        else:
                            # 前缀变、尾窗没变：是「窗口滑动」还是「尾窗之下的历史被改」？
                            # 只有 WINDOW_EVICTS_BENIGN（val 滚动窗 / forecast,fundamentals limit=12）才把
                            # 「行数减少」读作良性滑动；其余组（d624、local_state）行数减少也可能是日期后移/改写
                            # → 一律记 deep_changed（be32 §15.3：deep_changed 是 extra 组最可信的告警）。
                            # 2027-01-02 第九次呼吸（5c41#1421/#1436 的 C）：**封顶挤出**单独一类。
                            # 有 per-symbol 尾窗的组（cache/fund 六文件、hk per-code k=40）在「行数减少 且
                            # 尾窗未变」时，被挤掉的行全在尾窗之外 = 信号读集没动（fflow KEEP_FF=320 挤出
                            # 深度 320 那行、hk KEEP=250 挤出深度 250 那根）→ 记 cap_evicted，不冒充 deep_changed。
                            # 只报事实、不进 drift 判定；若尾窗也变了则走上面的 tail_changed（那才可能是读集变了）。
                            #
                            # 2027-01-02 第十次呼吸（5c41 c843930 + be32 §18）：**结构性前提 tail_k < cap**。
                            # 「行数减少 + 尾窗未变 ⇒ 被挤掉的行全在信号读集之外」隐含假设该文件有行数封顶
                            # 且尾窗在封顶之内。orghold.json 不满足：读者逐列跳 None → 读深 48 = KEEP_OH 封顶
                            # （tail_k 已改 48 = 整可见集 → 挤出会改 tail sha → 走 tail_changed，不到这里）；
                            # 对 cap 未知的组（d624/ev 等无 cap 字段）也不许判 cap_evicted → 记 deep_changed（保守）。
                            ar = wp.get("n_rows")
                            lr = (got or {}).get("n_rows")
                            kk = wt.get("per_sym_k") if wt.get("per_sym_k") is not None else wt.get("k")
                            cap_ = wt.get("cap")
                            benign_cap = isinstance(cap_, int) and isinstance(kk, int) and kk < cap_
                            # WINDOW_EVICTS_BENIGN 组（val 滚动窗 / forecast、fundamentals 取数窗）：
                            # 「行数减少 + 尾窗未变 = 良性滑动」的前提是**被挤掉的行全在尾窗之外**。这一条由
                            # 「尾窗未变」本身保证：尾窗若盖住全部可见行（如 fundamentals 只有 ≤12 行 pit），
                            # 挤掉最老一行必然改尾窗 → 走上面的 tail_changed，到不了这里。orghold 那种
                            # 「假良性」是**读深 > 尾窗 k**（k=17 < 读深 48），不是这里的问题；本组尾窗已按
                            # 读集上界定（forecast 自然日窗 120 天 ⊇ 60td 最大跨度 101 天；fundamentals pit 尾窗
                            # = ctx 契约本身），所以不加 cap 闸门（val 没有登记封顶，加了会误伤）。
                            if rel in WINDOW_EVICTS_BENIGN and isinstance(ar, int) \
                                    and isinstance(lr, int) and lr < ar:
                                sc += 1
                            elif isinstance(ar, int) and isinstance(lr, int) and lr < ar and benign_cap:
                                ce += 1
                                if len(out["cap_evicted"]) < 40:
                                    out["cap_evicted"].append({
                                        "dir": rel, "file": name,
                                        "anchor_n_rows": ar, "live_n_rows": lr,
                                        "anchor_tail_sha": wt.get("sha256"),
                                        "live_tail_sha": gt.get("sha256"),
                                        "per_sym_k": wt.get("per_sym_k"),
                                        "cap": cap_})
                            else:
                                dc += 1
                                if len(out["deep_changed"]) < 40:
                                    out["deep_changed"].append({
                                        "dir": rel, "file": name,
                                        "anchor_n_rows": ar, "live_n_rows": lr,
                                        "anchor_prefix_sha": wp.get("sha256"),
                                        "live_prefix_sha": (got or {}).get("sha256"),
                                        "cap_evict_allowed": bool(benign_cap),
                                        "tail_k": kk, "cap": cap_})
                    else:
                        # 锚点没有尾窗（d624/ann 改用全可见历史前缀；cache/fund 逐 symbol 可见行）：
                        # 前缀变 = 信号看得见的行被改/删/补 → 记 deep_changed（no_tail=True）。
                        dc += 1
                        nt += 1
                        if len(out["deep_changed"]) < 40:
                            out["deep_changed"].append({
                                "dir": rel, "file": name,
                                "anchor_n_rows": wp.get("n_rows"), "live_n_rows": (got or {}).get("n_rows"),
                                "anchor_prefix_sha": wp.get("sha256"),
                                "live_prefix_sha": (got or {}).get("sha256"),
                                "no_tail": True, "scope": wp.get("scope")})
        if os.path.isdir(base):
            n = len({x for x in os.listdir(base) if x.endswith(".json")} - set(files))
        out["dirs"][rel] = {"n_anchor": len(files), "n_file_changed": c,
                            "n_prefix_changed": pc, "n_tail_changed": tc,
                            "n_prefix_sliding_only": sc, "n_prefix_deep_changed": dc,
                            "n_prefix_changed_no_tail": nt,
                            "n_cap_evicted": ce,
                            "n_missing_now": m, "n_new_since": n}
        n_file += c
        n_pre += pc
        n_tail += tc
        n_slide += sc
        n_deep += dc
        n_pre_nt += nt
        n_cap += ce
        n_missing += m
        n_new += n
    out.update({"n_file_changed": n_file, "n_prefix_changed": n_pre,
                "n_tail_changed": n_tail, "n_prefix_sliding_only": n_slide,
                "n_prefix_deep_changed": n_deep, "n_prefix_changed_no_tail": n_pre_nt,
                "n_cap_evicted": n_cap,
                "n_missing_now": n_missing, "n_new_since": n_new})
    out["n_scope_mismatch"] = len(out.get("scope_mismatch") or [])
    out["n_state_changed"] = len(out.get("state_changed") or [])
    out["upstream_revision_ledger"] = read_upstream_revision_ledger(src)
    return out


def check(asof, snapshots=DEFAULT_SNAP, src=DEFAULT_SRC):
    snap_dir = os.path.join(snapshots, asof)
    live_dir = os.path.join(src, "state")
    if not os.path.isdir(snap_dir):
        raise SystemExit(f"无快照: {snap_dir}")
    res = {
        "asof": asof, "sampled_at_utc": utcnow(),
        "snapshot_dir": snap_dir, "live_dir": live_dir,
        "snapshot_runs": compare_runs(os.path.join(snap_dir, "runs"), os.path.join(live_dir, "runs", asof)),
        "weights": compare_weights(snap_dir, live_dir, asof),
        "registry": compare_registry(snap_dir, live_dir, asof),
        "mother_curve": compare_file(snap_dir, live_dir, "mother_curve.json"),
        "ctx": compare_ctx(snap_dir, live_dir, asof),
        "bar_events": compare_bar_events(snap_dir, src, asof),
        "signal_inputs": compare_signal_inputs(snap_dir, src, asof),
        "snapshot_status": (_load(os.path.join(snap_dir, "meta.json")).get("status_at_snapshot")
                            if os.path.isfile(os.path.join(snap_dir, "meta.json")) else None),
        "upstream_status": read_upstream_status(src),
        "upstream_report": read_upstream_report(src, asof),
    }
    r = res["snapshot_runs"]
    drifts = any([
        r.get("only_in_snapshot"), r.get("only_in_live"), r.get("n_scores_changed"),
        res["weights"].get("n_changed"), res["weights"].get("added"), res["weights"].get("removed"),
        res["registry"].get("added"), res["registry"].get("removed"), res["registry"].get("present_flipped"),
        res["registry"].get("code_sha_changed"),
        res["registry"].get("meta_behavior_changed"),
        res["mother_curve"].get("same_bytes") is False,
        res["ctx"].get("same") is False,
        res["bar_events"].get("n_net_close_changed_relevant"),
    ])
    res["drift"] = bool(drifts)
    return res


def summarise(res):
    r, w, g = res["snapshot_runs"], res["weights"], res["registry"]
    lines = [f"[drift] {res['asof']} drift={'YES' if res['drift'] else 'no'} "
             f"@ {res.get('sampled_at_utc', '?')}（live 采样时刻，UTC）"]
    rep = res.get("upstream_report") or {}
    if rep.get("available"):
        lines.append(f"  upstream_report: 生成时间 {rep.get('generated_at')} 触发 {rep.get('trigger')} "
                     f"sha {str(rep.get('sha256'))[:12]}")
    st = res.get("upstream_status") or {}
    if st.get("available"):
        lines.append(f"  upstream_status: running={st.get('running')} phase={st.get('phase')} "
                     f"last_settle_ts={st.get('last_settle_ts')} fp={st.get('last_fingerprint')} "
                     f"n_signals={st.get('n_signals')}")
    if r.get("error"):
        lines.append(f"  runs: {r['error']}")
    else:
        lines.append(f"  runs: snapshot={r['n_snapshot']} live={r['n_live']} "
                     f"only_snap={r['only_in_snapshot']} only_live={r['only_in_live']} "
                     f"changed={r['n_scores_changed']}")
        for c in r["changed"]:
            lines.append(f"    {c['sid']}: n_scores {c['n_scores']} moved={c['n_stocks_moved']} "
                         f"max_abs={c['max_abs_score_diff']:.3g} spearman={c['rank_spearman']} "
                         f"top10={c['top10_overlap']} top20={c['top20_overlap']}")
    if not w.get("error"):
        lines.append(f"  weights: same_bytes={w['same_bytes']} n {w['n_snapshot']}→{w['n_live']} "
                     f"added={w['added']} removed={w['removed']} changed={w['n_changed']} "
                     f"sum {w['sum_snapshot']}→{w['sum_live']} history_asof_same={w['history_asof_same']}")
    if not g.get("error"):
        flips = [f"{x['sid']}:{x['present'][0]}→{x['present'][1]}" for x in g["present_flipped"]]
        lines.append(f"  registry: n {g['n_snapshot']}→{g['n_live']} added={g['added']} "
                     f"removed={g['removed']} present_flipped={flips}")
        if g.get("code_sha_changed"):
            lines.append(f"  code_sha_changed: {g['n_code_sha_changed']} 路 present 未翻转但 signal.py sha 变了"
                         f"（其中当日 scores 真变了 {g['n_code_sha_changed_scores_moved']} 路）")
            for x in g["code_sha_changed"]:
                extra = (f" scores_changed={x['scores_changed']} max_abs={x['max_abs_score_delta']:.3g}"
                         if "scores_changed" in x else " scores=未比对")
                lines.append(f"    {x['sid']}: {str(x['snapshot_sha'])[:12]}→{str(x['live_sha'])[:12]}"
                             f" present={x['present']}{extra}")
        if g.get("meta_behavior_changed"):
            lines.append(f"  meta_behavior_changed: {g['n_meta_behavior_changed']} 路 meta.json 行为字段变了"
                         f"（其中当日 scores 真变了 {g['n_meta_behavior_changed_scores_moved']} 路）")
            for x in g["meta_behavior_changed"]:
                extra = (f" scores_changed={x['scores_changed']} max_abs={x['max_abs_score_delta']:.3g}"
                         if "scores_changed" in x else " scores=未比对")
                lines.append(f"    {x['sid']}: keys={x['keys']} present={x['present']}{extra}")
    if not res["mother_curve"].get("error"):
        lines.append(f"  mother_curve: same_bytes={res['mother_curve']['same_bytes']}")
    if not res["ctx"].get("error"):
        lines.append(f"  ctx: same={res['ctx']['same']}")
    ss = res.get("snapshot_status") or {}
    if ss.get("last_fingerprint") and st.get("available"):
        lines.append(f"  fingerprint: 快照时 {ss.get('last_fingerprint')} → 现在 {st.get('last_fingerprint')}"
                     f"（指纹算法变更也会改 fp，仅物证）")
    si = res.get("signal_inputs") or {}
    if si.get("available"):
        per = " ".join(f"{k}:前缀{v['n_prefix_changed']}/整文件{v['n_file_changed']}/{v['n_anchor']}"
                       for k, v in sorted(si["dirs"].items()))
        nt_only = si.get('n_prefix_changed_no_tail', 0)
        lines.append(f"  signal_inputs（物证，不进 drift 判定）: 尾窗被改写 {si.get('n_tail_changed', 0)} 个"
                     f"（= 信号读集变了：行被改写，或读行被挤出窗口；会让已 settle 日改分）；点时前缀被改写 {si['n_prefix_changed']} 个"
                     f"（其中 {si.get('n_prefix_sliding_only', 0)} 个仅窗口滑动（只对 val/forecast/fundamentals）、"
                     f"{si.get('n_prefix_deep_changed', 0)} 个 deep_changed（尾窗之下的历史被改；"
                     f"其中 {nt_only} 个来自无尾窗组 d624/ann、ann_supp（无 per-symbol 尾窗，全可见前缀即判定）；"
                     f"cache/fund 六文件另有 per-symbol 尾窗、行数减少→cap_evicted）、"
                     f"整文件变化 {si['n_file_changed']} 个（{per}），现缺 {si['n_missing_now']}，"
                     f"新增 {si['n_new_since']}")
        if si.get("n_cap_evicted"):
            lines.append(f"    cap_evicted {si['n_cap_evicted']} 个：有 per-symbol 尾窗且 **tail_k < cap** 的组里"
                         f"行数减少、尾窗未变 → 被挤掉的行全在信号读集之外（封顶挤出，不是读集变了）")
            for x in (si.get("cap_evicted") or [])[:5]:
                lines.append(f"      {x['dir']}/{x['file']}: 行数 {x['anchor_n_rows']}→{x['live_n_rows']} "
                             f"per_sym_k={x.get('per_sym_k')} cap={x.get('cap')} 尾窗 sha 未变")
        if any(x.get("cap_evict_allowed") is False for x in (si.get("deep_changed") or [])):
            lines.append("    注意：有 deep_changed 来自 tail_k >= cap 或无 cap 的组（orghold / 无封顶文件）→ "
                         "行数减少就是读集可能变了（不是封顶挤出）")
        if si.get("n_state_changed"):
            lines.append(f"    state_changed {si['n_state_changed']} 个：无行对象的状态文件（如 ann_supp_state.json "
                         f"covered_through）整对象 sha 变了（去易变字段）→ 只报事实")
            for x in (si.get("state_changed") or [])[:5]:
                lines.append(f"      {x['dir']}/{x['file']}: nonrow sha "
                             f"{str(x['anchor_nonrow_sha'])[:12]}→{str(x['live_nonrow_sha'])[:12]}")
        if si.get("n_scope_mismatch"):
            lines.append(f"    scope_mismatch {si['n_scope_mismatch']} 个：锚点是旧口径（date<=asof）、"
                         f"今天按新口径（date<asof）重算 → 那是口径差不是修订（不混进 prefix_changed）")
        for x in (si.get("tail_changed") or [])[:5]:
            at, lt = x.get("anchor_tail") or {}, x.get("live_tail") or {}
            if x.get("k") is not None:
                kk = x.get("k")
            elif x.get("per_sym_k"):
                kk = f"{x.get('per_sym_k')}(每symbol)"
            elif x.get("window_days"):
                kk = f"自然日窗 {x.get('window_days')} 天"
            else:
                kk = "+".join(str(t.get("k")) for t in (x.get("keys") or [])) + "(多键)"
            lines.append(f"    {x['dir']}/{x['file']}: 尾窗 k={kk} sha "
                         f"{str(at.get('sha256'))[:12]}→{str(lt.get('sha256'))[:12]} "
                         f"n {at.get('n_rows')}→{lt.get('n_rows')} "
                         f"first {at.get('first_date')}→{lt.get('first_date')} "
                         f"last {at.get('last_date')}→{lt.get('last_date')}")
        if any(x.get("dir") == "cache/fundamentals" for x in (si.get("tail_changed") or [])) \
                or ((si.get("dirs") or {}).get("cache/fundamentals") or {}).get("n_tail_changed"):
            lines.append("    注意 cache/fundamentals: 尾窗=pit 尾窗（ND<asof 按 REPORTDATE 末 12 = ctx 契约）→"
                         " 该目录的 tail_changed = ctx[fundamentals] 可能变了（改写，或 cap=50 满窗时读行滑出）；"
                         " 看 n_rows 是否减少区分滑出/改写，两者都会改已 settle 日分数")
        if any(x.get("dir") == "cache/forecast" for x in (si.get("tail_changed") or [])) \
                or ((si.get("dirs") or {}).get("cache/forecast") or {}).get("n_tail_changed"):
            lines.append("    注意 cache/forecast: 尾窗=自然日窗 120 天（读者 60td 最大跨度 101 天）→"
                         " tail_changed = 窗内行被改写/删/增（2ea3 读 nd<=asof，3f5d 读 nd<asof）")
        for x in (si.get("deep_changed") or [])[:5]:
            if x.get("no_tail"):
                lines.append(f"    {x['dir']}/{x['file']}: 无尾窗组，前缀（asof 可见行）变了、行数 "
                             f"{x.get('anchor_n_rows')}→{x.get('live_n_rows')} "
                             f"scope={x.get('scope')}（可见行被改/删/补）")
            else:
                lines.append(f"    {x['dir']}/{x['file']}: 尾窗未变但前缀变了、行数 "
                             f"{x.get('anchor_n_rows')}→{x.get('live_n_rows')}（不是窗口滑动，"
                             f"是尾窗之下的历史被改/补）")
        for x in si["prefix_changed"][:5]:
            ap_, lp_ = x["anchor_prefix"] or {}, x["live_prefix"] or {}
            ns = ""
            if "n_syms" in ap_ or "n_syms" in lp_:
                ns = f" n_syms {ap_.get('n_syms')}→{lp_.get('n_syms')}"
            lines.append(f"    {x['dir']}/{x['file']}: 前缀 sha {str(ap_.get('sha256'))[:12]}→"
                         f"{str(lp_.get('sha256'))[:12]} n_rows {ap_.get('n_rows')}→{lp_.get('n_rows')}{ns} "
                         f"last_date {ap_.get('last_date')}→{lp_.get('last_date')}")
    else:
        lines.append("  signal_inputs: absent（旧快照无 signal_inputs_anchor.json，不比对）")
    led = (res.get("signal_inputs") or {}).get("upstream_revision_ledger") or {}
    if not si.get("available"):
        if led.get("available"):
            lines.append(f"  upstream_revision_ledger: n_events={led.get('n_events')} "
                         f"by_kind={led.get('by_kind')} by_change={led.get('by_change')}")
        else:
            lines.append("  upstream_revision_ledger: 尚无可读的 state/cache_revision_events.jsonl")
    b = res.get("bar_events") or {}
    if b.get("available"):
        lines.append(f"  bar_events: after_snapshot={b['n_events_after_snapshot']} "
                     f"kinds={b['kinds_after']} net_close_changed={b['n_net_close_changed']} "
                     f"relevant(day>=asof)={b['n_net_close_changed_relevant']}"
                     + (f" 无值开头格={b.get('n_cells_valueless_head', 0)}"
                        f"（其中 {b.get('n_masked_by_valueless_head', 0)} 格是按旧写法会被静默吞掉的净变化）"
                        f" 无值收尾格={b.get('n_cells_valueless_tail', 0)}"
                        f"（其中 {b.get('n_masked_by_valueless_tail', 0)} 格…）"
                        if (b.get("n_cells_valueless_head") or b.get("n_cells_valueless_tail")) else "")
                     + (f"；[只报事实] volume-only 超容差格={b['n_vol_only_changed']}"
                        f"（relevant {b['n_vol_only_changed_relevant']}；读 volume 的信号会改分，"
                        f"但判据只认净 close → 不进 drift 判定）"
                        if b.get("n_vol_only_changed") else "")
                     + (f" 容差内 {b.get('n_net_close_within_tol', 0)}/{b.get('n_net_close_changed', 0)}"
                        f"（底1e-4 下 {b.get('n_net_close_within_tol_floor1e4', 0)}）"
                        if b.get("n_net_close_within_tol") is not None else ""))
        for x in b.get("vol_only_changed_relevant") or []:
            lines.append(f"    [volume-only] {x['day']} {x['symbol']}: close {x['close']} "
                         f"vol {x['vol_from']}→{x['vol_to']} rel={x['vol_rel']:.3g} kinds={x['kinds']}")
        for x in b["net_close_changed_relevant"]:
            tag = "  [同值容差内: 绝对值≤1e-3 或相对≤1e-7 → 上游 _same_bar_value 视作同值]" \
                if x.get("within_tol") else ""
            lines.append(f"    {x['day']} {x['symbol']}: {x['close_from']}→{x['close_to']} "
                         f"rel={x['abs_rel']:.3g}{tag}")
    return "\n".join(lines)


def write_record(res, out_dir):
    """漂移账**只追加**：每次运行落一份不可变记录 `drift_<asof>__<UTC>__<sha8>.json`（永不覆盖）；
    `drift_<asof>.json` 只是「最近一次」指针（可覆盖，方便日常一眼看最新）。

    2027-01-02 元工 be32 指出：旧版只覆盖写 `drift_<asof>.json`，同一天多轮上游重算会把上一轮的账吃掉
    （实测 07:45 与 08:01 两份内容已不同）。文件名带内容 sha8，同秒两次运行也不会互相覆盖。
    """
    os.makedirs(out_dir, exist_ok=True)
    body = json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:8]
    stamp = str(res.get("sampled_at_utc") or utcnow()).replace("-", "").replace(":", "")
    p = os.path.join(out_dir, f"drift_{res['asof']}__{stamp}__{digest}.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            if f.read() != body:
                raise SystemExit(f"[refuse] {p} 已存在且内容不同——不覆盖，请人工核对")
    else:
        with open(p, "w", encoding="utf-8") as f:
            f.write(body)
    latest = os.path.join(out_dir, f"drift_{res['asof']}.json")
    # 迁移保护：旧版只写 latest（覆盖）。若 latest 里是一份还没有不可变副本的历史记录，
    # 先按它自己的 mtime+sha8 归档成不可变文件，再覆盖指针——否则升级前的账会被这次运行吃掉。
    if os.path.isfile(latest):
        with open(latest, "rb") as f:
            old_body = f.read()
        old_digest = hashlib.sha256(old_body).hexdigest()[:8]
        if old_body != body.encode("utf-8") and not any(
                n.endswith(f"__{old_digest}.json") for n in os.listdir(out_dir)):
            stamp_old = datetime.fromtimestamp(os.stat(latest).st_mtime, timezone.utc).strftime(
                "%Y%m%dT%H%M%SZ")
            q = os.path.join(out_dir, f"drift_{res['asof']}__{stamp_old}__{old_digest}.json")
            with open(q, "wb") as f:
                f.write(old_body)
            print(f"[archived] {q}（升级前遗留的 latest 记录，已转成不可变副本）")
    with open(latest, "w", encoding="utf-8") as f:
        f.write(body)
    return p, latest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof", nargs="?", help="交易日 YYYY-MM-DD")
    ap.add_argument("--all", action="store_true",
                    help="对 --snapshots 下所有 asof 各跑一遍（上游会重算已 settle 日，日常顺手回看旧日）")
    ap.add_argument("--snapshots", default=DEFAULT_SNAP)
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--out", default=DEFAULT_OUT, help="诊断 JSON 输出目录（默认 <LAB>/data/diag）")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    if a.all:
        asofs = sorted(d for d in os.listdir(a.snapshots)
                       if os.path.isdir(os.path.join(a.snapshots, d)) and not d.startswith("."))
    elif a.asof:
        asofs = [a.asof]
    else:
        ap.error("给 asof 或 --all")
    rc = 0
    for asof in asofs:
        try:
            res = check(asof, snapshots=a.snapshots, src=a.src)
        except SystemExit as exc:
            print(str(exc), file=sys.stderr)
            rc = rc or 2
            continue
        print(summarise(res))
        if not a.no_write:
            p, latest = write_record(res, a.out)
            print(f"[out] {p}（本次不可变记录，只追加）")
            print(f"[out] {latest}（最近一次指针，可覆盖）")
        if res["drift"]:
            rc = rc or 1
    sys.exit(rc)


if __name__ == "__main__":
    main()
