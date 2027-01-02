#!/usr/bin/env python3
"""bar_events_volume_audit.py —— 快照后 cache/bars 源事件的两个盲区（只读，元探 5c41，2027-01-02 第十二次呼吸）

回答三件事（都是「只报事实」型，不改 drift_check 判定）：

1) **volume 净变化**：`drift_check.compare_bar_events` 的判定口径（a94c mail#783）只认
   (day, symbol) 的**净 close** 变化。但事件账里同一批 `source_upgrade`（sina 分钟聚合 →
   官方日线）有时 **close 不变、volume 变了 +1%～2.3%**（全库 8 例，全在 12-31 18:56–18:58 北京）。
   在役信号里 10 路读 `volume`（权重 0.1969）→ 这类变化若发生在**快照之后**，drift_check 会报 0。
   本脚本按同一容差镜像（绝对底 1e-3 / 相对 1e-7，= 现 HEAD `market._same_bar_value`）
   数「close 同值或容差内、volume 超容差」的格，并单列 day>=asof 的 relevant。

2) **无值事件遮头 / 遮尾**：旧写法 `evs[0].previous_close / evs[-1].close` 会在
   ① 格首是无值事件（protected_official / fill / 旧 source_change）→ previous_close=None；
   ② 格末是无值事件 → close=None
   两种情况下整格跳过。2027-01-02 实况：after 窗口里无值收尾 91 格、无值开头 97 格；
   旧写法真会被吞的 1 格（2026-12-10 sh000300 4016.948→4016.9479）是 **遮头**（格首 protected_official、
   格末 source_upgrade 带值），**不在**那 91 格里 → `drift_check.summarise` 的
   「cells_valueless_tail=91（其中 1 格是…）」措辞会让人以为 1 ∈ 91。本脚本把 head/tail 分开报。

3) 容差两代：`_same_bar_value` 的绝对底 8e63b8a（15:52 北京）时是 1e-4、f5ea338（17:51）才变 1e-3
   → 同一批 473 格净 close 变化：底 1e-4 下 3 格容差内 / 470 格容差外；底 1e-3 下 **473/473 全容差内**。
   b823 78014b3 的注释/报告把 1e-3 记成 @8e63b8a（实为 f5ea338）—— 只影响注释，不影响判定（判定不用容差）。

用法:
    python3 code/bar_events_volume_audit.py 2026-12-31      # 只读
    python3 code/bar_events_volume_audit.py --all          # 所有快照
"""
import argparse
import json
import os
import sys
from datetime import datetime

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SNAP = os.path.join(LAB, "data", "snapshots")
DEFAULT_SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")

# 镜像上游 src/market.py::_same_bar_value（现 HEAD：绝对底 1e-3 / 相对 1e-7）。
# 8e63b8a（2027-01-02 15:52 北京）时绝对底是 1e-4，f5ea338（17:51）才改 1e-3。
ABS_FLOOR = 1e-3
REL_TOL = 1e-7


def _same(a, b, floor=ABS_FLOOR):
    if a is None or b is None:
        return False
    a, b = float(a), float(b)
    return abs(a - b) <= max(floor, REL_TOL * max(abs(a), abs(b)))


def _parse_at(s):
    try:
        return datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def load_journal(src=DEFAULT_SRC):
    p = os.path.join(src, "state", "bar_source_events.jsonl")
    out = []
    if not os.path.isfile(p):
        return out
    with open(p, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def audit(snap_dir, src=DEFAULT_SRC, asof=None, rows=None):
    """返回 dict（不写盘）。asof 缺省取 meta.json 的 asof 字段。"""
    meta_p = os.path.join(snap_dir, "meta.json")
    if not os.path.isfile(meta_p):
        return {"available": False, "reason": f"缺 {meta_p}"}
    meta = _load(meta_p)
    asof = asof or str(meta.get("asof") or "")
    created = meta.get("created_at_utc")
    cut = _parse_at(str(created).replace("Z", "+00:00")) if created else None
    if rows is None:
        rows = load_journal(src)
    after = [r for r in rows if cut is not None and (_parse_at(r.get("at")) or cut) > cut]

    cells = {}
    for r in after:
        cells.setdefault((str(r.get("day")), str(r.get("symbol"))), []).append(r)

    n_tail_none = n_head_none = 0
    net_close = []          # 净 close 变化格（严格 !=，与 drift_check 同口径）
    vol_only = []           # close 同值/容差内，volume 超容差
    both = []               # close 与 volume 都超容差
    close_only = []
    masked_head, masked_tail, masked_other = [], [], []
    vol_changed_any = 0
    for (day, sym), evs in sorted(cells.items()):
        evs.sort(key=lambda r: str(r.get("at")))
        if evs[-1].get("close") is None:
            n_tail_none += 1
        if evs[0].get("previous_close") is None:
            n_head_none += 1
        ve = [e for e in evs if e.get("previous_close") is not None and e.get("close") is not None]
        if not ve:
            continue
        c0, c1 = ve[0]["previous_close"], ve[-1]["close"]
        v0, v1 = ve[0].get("previous_volume"), ve[-1].get("volume")
        old_pair = (evs[0].get("previous_close"), evs[-1].get("close"))
        if c0 != c1 and (old_pair[0] is None or old_pair[1] is None):
            rec = {"day": day, "symbol": sym, "close_from": c0, "close_to": c1,
                   "kinds": [e.get("kind") for e in evs]}
            if old_pair[0] is None:
                masked_head.append(rec)
            else:
                masked_tail.append(rec)
        close_changed = c0 != c1
        vol_changed = v0 is not None and v1 is not None and v0 != v1
        if vol_changed:
            vol_changed_any += 1
        close_big = close_changed and not _same(c0, c1)
        vol_big = vol_changed and not _same(v0, v1)
        if close_changed:
            net_close.append({"day": day, "symbol": sym, "close_from": c0, "close_to": c1,
                              "within_tol": _same(c0, c1), "on_or_after_asof": day >= asof})
        if close_big and vol_big:
            both.append({"day": day, "symbol": sym, "close_from": c0, "close_to": c1,
                         "vol_from": v0, "vol_to": v1, "on_or_after_asof": day >= asof,
                         "kinds": [e.get("kind") for e in evs]})
        elif close_big:
            close_only.append({"day": day, "symbol": sym, "on_or_after_asof": day >= asof})
        elif vol_big:
            vol_only.append({"day": day, "symbol": sym, "close": c0, "vol_from": v0, "vol_to": v1,
                             "vol_rel": abs(v1 / v0 - 1.0) if v0 else None,
                             "on_or_after_asof": day >= asof,
                             "kinds": [e.get("kind") for e in evs],
                             "reason": ve[-1].get("reason")})
    rel = lambda xs: [x for x in xs if x.get("on_or_after_asof")]  # noqa: E731
    # 容差两代：同一批 net_close 在底 1e-4（8e63b8a）与底 1e-3（f5ea338 起）下各几格进容差
    within_1e4 = sum(1 for x in net_close if _same(x["close_from"], x["close_to"], floor=1e-4))
    return {
        "available": True, "asof": asof, "snapshot_created_at_utc": created,
        "n_events_total": len(rows), "n_events_after_snapshot": len(after), "n_cells": len(cells),
        "n_cells_head_valueless": n_head_none, "n_cells_tail_valueless": n_tail_none,
        "n_net_close_changed": len(net_close),
        "n_net_close_changed_relevant": len(rel(net_close)),
        "n_net_close_within_tol": sum(1 for x in net_close if x["within_tol"]),
        "n_net_close_within_tol_floor1e4": within_1e4,
        "n_masked_by_valueless_head": len(masked_head), "masked_head": masked_head,
        "n_masked_by_valueless_tail": len(masked_tail), "masked_tail": masked_tail,
        "n_vol_changed_any": vol_changed_any,
        "n_vol_only_beyond_tol": len(vol_only), "vol_only_beyond_tol": vol_only,
        "n_vol_only_beyond_tol_relevant": len(rel(vol_only)),
        "n_close_and_vol_beyond_tol": len(both), "close_and_vol_beyond_tol": both,
        "n_close_only_beyond_tol": len(close_only),
        "tol": {"abs_floor": ABS_FLOOR, "rel": REL_TOL},
    }


def summarise(res):
    if not res.get("available"):
        return f"  bar_events_volume: 不可用：{res.get('reason')}"
    lines = [
        f"  bar_events_volume（只报事实）: after={res['n_events_after_snapshot']} 格={res['n_cells']} "
        f"净close变={res['n_net_close_changed']}（relevant {res['n_net_close_changed_relevant']}，"
        f"容差内 {res['n_net_close_within_tol']}/{res['n_net_close_changed']}；底1e-4 下 {res['n_net_close_within_tol_floor1e4']}）",
        f"    无值开头格={res['n_cells_head_valueless']} 无值收尾格={res['n_cells_tail_valueless']}"
        f"；旧写法会吞的净变化：遮头 {res['n_masked_by_valueless_head']} / 遮尾 {res['n_masked_by_valueless_tail']}",
        f"    volume：净变格={res['n_vol_changed_any']}；close 同值而 volume 超容差={res['n_vol_only_beyond_tol']}"
        f"（relevant {res['n_vol_only_beyond_tol_relevant']}）；close+vol 都超容差={res['n_close_and_vol_beyond_tol']}",
    ]
    for x in res["masked_head"]:
        lines.append(f"      [遮头] {x['day']} {x['symbol']}: {x['close_from']}→{x['close_to']} kinds={x['kinds']}")
    for x in res["masked_tail"]:
        lines.append(f"      [遮尾] {x['day']} {x['symbol']}: {x['close_from']}→{x['close_to']} kinds={x['kinds']}")
    for x in res["vol_only_beyond_tol"][:10]:
        lines.append(f"      [仅 volume] {x['day']} {x['symbol']}: vol {x['vol_from']}→{x['vol_to']} "
                     f"rel={x['vol_rel']:.4g} kinds={x['kinds']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof", nargs="?")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--snapshots", default=DEFAULT_SNAP)
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.all:
        asofs = sorted(d for d in os.listdir(a.snapshots)
                       if os.path.isdir(os.path.join(a.snapshots, d)) and not d.startswith("."))
    elif a.asof:
        asofs = [a.asof]
    else:
        ap.error("给 asof 或 --all")
    rows = None
    for asof in asofs:
        res = audit(os.path.join(a.snapshots, asof), a.src, asof, rows=rows)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True))
        else:
            print(f"[{asof}]")
            print(summarise(res))


if __name__ == "__main__":
    main()
