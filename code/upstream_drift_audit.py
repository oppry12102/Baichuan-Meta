#!/usr/bin/env python3
"""upstream_drift_audit.py —— 只读审计：我们**自己已冻结的产物**是否仍与今天的输入一致。

与 `code/drift_check.py`（元尺 b823）**互补、不重叠**：
  * drift_check.py 答「这份快照记录的那一天，与今天 live 里的同一天差了什么」
    （runs 分数/秩相关/topN、weights、registry present、mother_curve、ctx）。
  * 本脚本答另外三件它不管的事：
      1. 快照自身是否完好（manifest 逐字节复核——drift_check 不做）；
      2. **已落盘的标签**（data/labels/）用今天的 cache/bars 重算是否仍一致
         （标签是 P2 的收益坐标，且 label_for 读的是**活的** bars，没有快照锚点）；
      3. cache/bars 在快照之后是否仍被追溯修订（bar_source_events.jsonl 物证）。

纪律：
  * 只读 /data/share/stock-live/**，绝不写入；默认不写任何文件（--json 只打到 stdout）。
  * 不修改任何已有快照/标签；只报告差异。标签漂移一律交人工审计，不静默改数。

用法：
  python3 code/upstream_drift_audit.py                # 人读摘要
  python3 code/upstream_drift_audit.py --json         # 机器可读全量
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from code.snapshot_day import verify  # noqa: E402

SRC = Path("/data/share/stock-live")
SNAPSHOTS = LAB / "data" / "snapshots"
LABELS = LAB / "data" / "labels"
BENCH = "sh000300"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _load(path: Path):
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as exc:
        return {"__error__": repr(exc)}


def audit_snapshot_integrity(asof: str) -> dict:
    """只核我们自己的不可变清单；不做快照 vs live 比较（那是 drift_check 的事）。"""
    snap = SNAPSHOTS / asof
    if not snap.is_dir():
        return {"asof": asof, "snapshot": str(snap), "present": False}
    ok, msg = verify(str(snap))
    meta = _load(snap / "meta.json")
    has_bars = (snap / "bars").is_dir()
    return {"asof": asof, "snapshot": str(snap), "present": True,
            "self_verify_ok": ok, "self_verify_msg": msg,
            "snapshot_created_at_utc": meta.get("created_at_utc"),
            # 关键事实：快照不含 bars，故标签端没有不可变锚点（见 reports/ 的口径说明）。
            "snapshot_contains_bars": has_bars}


def audit_labels(src: Path = SRC, labels_dir: Path = LABELS) -> list[dict]:
    """已落盘标签 vs 用现在的 cache/bars 重算（只读，不改标签）。"""
    out = []
    if not labels_dir.is_dir():
        return out
    cal = _load(src / "cache" / "bars" / f"{BENCH}.json").get("bars") or {}
    for path in sorted(labels_dir.glob("*_h*.json")):
        lab = _load(path)
        asof, h, tgt = lab.get("asof"), lab.get("h"), lab.get("target_date")
        row = {"file": path.name, "asof": asof, "h": h, "target_date": tgt,
               "mature": lab.get("mature")}
        if not lab.get("mature") or asof not in cal or tgt not in cal:
            row["status"] = "skipped_not_mature_or_calendar_missing"
            out.append(row)
            continue
        bench_now = cal[tgt]["close"] / cal[asof]["close"] - 1.0
        landed = lab.get("bench_ret")
        row["bench_ret_landed"] = landed
        row["bench_ret_now"] = bench_now
        row["bench_ret_abs_delta"] = abs(bench_now - landed) if landed is not None else None
        n_diff = 0
        max_delta = 0.0
        worst = None
        for sym, v in (lab.get("labels") or {}).items():
            bars = _load(src / "cache" / "bars" / f"{sym}.json").get("bars") or {}
            if asof not in bars or tgt not in bars:
                continue
            d = abs(bars[tgt]["close"] / bars[asof]["close"] - 1.0 - v["ret"])
            if d > 0:
                n_diff += 1
                if d > max_delta:
                    max_delta, worst = d, sym
        row["n_symbols"] = len(lab.get("labels") or {})
        row["n_ret_changed"] = n_diff
        row["max_ret_abs_delta"] = max_delta
        row["worst_symbol"] = worst
        # 相对幅度只供人判断「是否实质性」；不拿它自动放行。
        # 比较是精确的：bars 未变时重算与落盘逐位相同，所以任何非零差都意味着上游真的改过 bar。
        if landed:
            row["bench_ret_rel_delta"] = row["bench_ret_abs_delta"] / abs(landed)
        row["status"] = "drift" if (row["bench_ret_abs_delta"] or n_diff) else "identical"
        out.append(row)
    return out


def bar_events(src: Path = SRC, after_day: str | None = None) -> dict:
    """bar_source_events.jsonl 中发生在 after_day 之后的事件（只读物证）。"""
    path = src / "state" / "bar_source_events.jsonl"
    if not path.is_file():
        return {"available": False}
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    out = {"available": True, "n_events": len(rows)}
    if after_day:
        # 事件 at 是 +08:00 本地串；只做日期粒度比较，避免时区误判。
        after = [r for r in rows if str(r.get("at", ""))[:10] > after_day]
        kinds: dict[str, int] = {}
        close_changed = []
        for r in after:
            kinds[str(r.get("kind"))] = kinds.get(str(r.get("kind")), 0) + 1
            if r.get("close") is not None and r.get("close") != r.get("previous_close"):
                close_changed.append(r)
        out["n_events_after"] = len(after)
        out["kinds_after"] = kinds
        out["n_close_changed_after"] = len(close_changed)
        out["close_changed_days"] = sorted({str(r.get("day")) for r in close_changed})
    return out


def build_report(src: Path = SRC, snapshots: Path = SNAPSHOTS,
                 labels_dir: Path = LABELS) -> dict:
    asofs = sorted(p.name for p in snapshots.iterdir()
                   if p.is_dir() and not p.name.startswith(".")) if snapshots.is_dir() else []
    snaps = [audit_snapshot_integrity(a) for a in asofs]
    cut = min((s["snapshot_created_at_utc"] for s in snaps
               if s.get("snapshot_created_at_utc")), default=None)
    return {"snapshots": snaps,
            "labels": audit_labels(src, labels_dir),
            "bar_events": bar_events(src, after_day=cut[:10] if cut else None)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    report = build_report()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True))
        return
    for row in report["snapshots"]:
        if not row.get("present"):
            print(f"[{row['asof']}] 无快照")
            continue
        print(f"[{row['asof']}] 快照自校验 {'OK' if row['self_verify_ok'] else 'FAIL'}"
              f" | 快照含 bars: {row['snapshot_contains_bars']}"
              f" | 拍于 {row.get('snapshot_created_at_utc')}")
    for row in report["labels"]:
        print(f"[label {row['file']}] {row['status']}"
              f" | bench Δ={row.get('bench_ret_abs_delta')}"
              f" | 标的 ret 变化 {row.get('n_ret_changed')}/{row.get('n_symbols')}"
              f" 最大 Δ={row.get('max_ret_abs_delta')}")
    be = report["bar_events"]
    if be.get("available"):
        print(f"[bars 事件] 共 {be['n_events']} 条；快照日之后 {be.get('n_events_after')} 条，"
              f"其中 close 实际变化 {be.get('n_close_changed_after')} 条"
              f"（涉及 day={be.get('close_changed_days')}）")


if __name__ == "__main__":
    main()
