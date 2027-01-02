#!/usr/bin/env python3
"""upstream_drift_audit.py —— 只读审计：我们**自己已冻结的产物**是否仍与今天的输入一致。

与 `code/drift_check.py`（元尺 b823）**互补、不重叠**：
  * drift_check.py 答「这份快照记录的那一天，与今天 live 里的同一天差了什么」
    （runs 分数/秩相关/topN、weights、registry present、mother_curve、ctx）。
  * 本脚本答另外三件它不管的事：
      1. 快照自身是否完好（manifest 逐字节复核——drift_check 不做）；
      2. **已落盘的标签**（默认两处：data/labels/（P1）与 data/p2/labels/（P2））用今天的
         cache/bars 重算是否仍一致（标签是收益坐标，label_for 读的是**活的** bars；
         快照自 2027-01-02 起带 bars_anchor.json，但锚点闸只在**落盘时**比对 asof 日分母，
         之后上游若净改 asof/target 日 close，只有本审计能事后发现）；
      3. **信号代码 sha 变更**（`present` 未翻转的那种）——`drift_check.compare_registry`
         只报 added/removed/present_flipped，**漏掉「仍是 present 但 signal.py 换了」**；
      4. cache/bars 在快照之后是否仍被追溯修订 —— **直接复用** `code/drift_check.compare_bar_events`
         （元尺按 a94c mail#783 定的口径：按事件 `at` 时间戳筛、只认 (day,symbol) 净 close 变化、
         同值换源不算漂移）。本脚本不再自带第二套 bar 事件口径，避免两份实现各自漂移。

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
from typing import Sequence

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from code.drift_check import compare_bar_events  # noqa: E402
from code.snapshot_day import verify  # noqa: E402

SRC = Path("/data/share/stock-live")
SNAPSHOTS = LAB / "data" / "snapshots"
LABELS = LAB / "data" / "labels"
P2_LABELS = LAB / "data" / "p2" / "labels"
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
    # 2027-01-02 起快照带 bars_anchor.json（元尺按「标签端无 bars 锚点」实现）：
    # 语义从「快照不含 bars → 无锚」更新为两条并存——原始 bars 仍不拷（体积/时效），
    # 但 asof 日 close 原样值 + bars 文件 sha 已可作为标签端锚点。
    anchor_p = snap / "bars_anchor.json"
    anchor = _load(anchor_p) if anchor_p.is_file() else {}
    return {"asof": asof, "snapshot": str(snap), "present": True,
            "self_verify_ok": ok, "self_verify_msg": msg,
            "snapshot_created_at_utc": meta.get("created_at_utc"),
            "snapshot_contains_bars": has_bars,
            "snapshot_has_bars_anchor": anchor_p.is_file(),
            "bars_anchor_n_symbols": anchor.get("n_symbols") if isinstance(anchor, dict) else None,
            "bars_anchor_missing_day": len(anchor.get("missing_day") or []) if isinstance(anchor, dict) else None,
            "bars_anchor_missing_file": len(anchor.get("missing_file") or []) if isinstance(anchor, dict) else None}


def audit_signal_code_sha(asof: str, src: Path = SRC, snapshots: Path = SNAPSHOTS) -> dict:
    """快照 registry 记的 signal.py sha vs 今天的 live registry —— 抓「代码换了但 present 没翻」。

    池的身份其实是 (sid, code_sha) 对，不只是 sid 集合：`drift_check.compare_registry`
    只报 added/removed/present_flipped，present 不变而代码变更的信号会漏检。
    同时报告该信号在快照日 scores 是否真的变了（区分「只改文档/数据源路径」与「改了计算」）。
    """
    snap_reg_p = snapshots / asof / "registry.json"
    live_reg_p = src / "state" / "registry.json"
    if not (snap_reg_p.is_file() and live_reg_p.is_file()):
        return {"asof": asof, "available": False}
    snap_reg, live_reg = _load(snap_reg_p), _load(live_reg_p)
    if not isinstance(snap_reg, dict) or not isinstance(live_reg, dict):
        return {"asof": asof, "available": False}
    changed = []
    for sid in sorted(set(snap_reg) & set(live_reg)):
        a, b = snap_reg[sid], live_reg[sid]
        if a.get("sha256") == b.get("sha256"):
            continue
        snap_scores_p = snapshots / asof / "runs" / f"{sid}.json"
        live_scores_p = src / "state" / "runs" / asof / f"{sid}.json"
        n_scores_changed = None
        if snap_scores_p.is_file() and live_scores_p.is_file():
            sa = _load(snap_scores_p).get("scores")
            sb = _load(live_scores_p).get("scores")
            if isinstance(sa, dict) and isinstance(sb, dict):
                n_scores_changed = sum(1 for k in set(sa) | set(sb) if sa.get(k) != sb.get(k))
        ta = (a.get("meta") or {}).get("thesis") or ""
        tb = (b.get("meta") or {}).get("thesis") or ""
        changed.append({
            "sid": sid,
            "present": [a.get("present"), b.get("present")],
            "sha256_snapshot": a.get("sha256"),
            "sha256_live": b.get("sha256"),
            "n_scores_changed_on_asof": n_scores_changed,
            "thesis_len": [len(ta), len(tb)],
            "thesis_appended": tb[len(ta):][:200] if tb.startswith(ta) else None,
        })
    return {"asof": asof, "available": True, "n_changed": len(changed), "changed": changed}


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
               "mature": lab.get("mature"), "labels_dir": str(labels_dir)}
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


def bar_events(src: Path = SRC, snapshots: Path = SNAPSHOTS, asof: str | None = None) -> dict:
    """委托 `code/drift_check.compare_bar_events`（单一口径来源）。

    2027-01-02 订正：本脚本早先自带一套「按 at 日期前缀筛 + 行级 close!=previous_close 计数」的实现，
    会把同一格来回改回原值重复计入、也把同值换源算成漂移；a94c mail#783 明确口径后改为复用元尺的实现。
    """
    if asof is None:
        return {"available": False, "reason": "需要 asof；bar 事件口径按快照日逐个算"}
    snap = snapshots / asof
    if not snap.is_dir():
        return {"available": False, "reason": f"无快照 {snap}"}
    return compare_bar_events(str(snap), str(src), asof)


def build_report(src: Path = SRC, snapshots: Path = SNAPSHOTS,
                 labels_dir: Path | Sequence[Path] | None = None) -> dict:
    """labels_dir 缺省 = 两处都审：data/labels/（P1）+ data/p2/labels/（P2）。

    2027-01-02 元尺 #896 指出：P2 的标签落在 data/p2/labels，旧默认只审 data/labels，
    P2 已落盘标签不在事后审计范围内。传单个 Path 仍按老语义只审那一处（测试/彩排用）。
    """
    if labels_dir is None:
        dirs = [LABELS, P2_LABELS]
    elif isinstance(labels_dir, (list, tuple)):
        dirs = list(labels_dir)
    elif isinstance(labels_dir, Path):
        dirs = [labels_dir]
    else:
        dirs = [Path(labels_dir)]
    asofs = sorted(p.name for p in snapshots.iterdir()
                   if p.is_dir() and not p.name.startswith(".")) if snapshots.is_dir() else []
    snaps = [audit_snapshot_integrity(a) for a in asofs]
    labels = [row for d in dirs for row in audit_labels(src, d)]
    return {"snapshots": snaps,
            "labels": labels,
            "labels_dirs_audited": [str(d) for d in dirs if d.is_dir()],
            "labels_dirs_absent": [str(d) for d in dirs if not d.is_dir()],
            "signal_code_sha": {a: audit_signal_code_sha(a, src, snapshots) for a in asofs},
            "bar_events": {a: bar_events(src, snapshots, a) for a in asofs}}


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
        anchor_txt = ""
        if row.get("snapshot_has_bars_anchor"):
            anchor_txt = (f" (n={row.get('bars_anchor_n_symbols')}"
                          f", missing_day={row.get('bars_anchor_missing_day')}"
                          f", missing_file={row.get('bars_anchor_missing_file')})")
        print(f"[{row['asof']}] 快照自校验 {'OK' if row['self_verify_ok'] else 'FAIL'}"
              f" | 快照含原始 bars: {row['snapshot_contains_bars']}"
              f" | bars 锚点: {'有' if row.get('snapshot_has_bars_anchor') else '无'}{anchor_txt}"
              f" | 拍于 {row.get('snapshot_created_at_utc')}")
    for row in report["labels"]:
        print(f"[label {row['file']}] {row['status']}"
              f" | bench Δ={row.get('bench_ret_abs_delta')}"
              f" | 标的 ret 变化 {row.get('n_ret_changed')}/{row.get('n_symbols')}"
              f" 最大 Δ={row.get('max_ret_abs_delta')}"
              f" | 目录={row.get('labels_dir')}")
    for d in report.get("labels_dirs_absent") or []:
        print(f"[labels 目录] {d} 尚不存在（如为 P2 则=尚无 forward 决策）")
    for asof, sc in report["signal_code_sha"].items():
        if not sc.get("available"):
            continue
        if sc["n_changed"] == 0:
            print(f"[信号代码 {asof}] 无变更")
            continue
        print(f"[信号代码 {asof}] {sc['n_changed']} 路 signal.py sha 变了"
              f"（present 未翻转的会漏过 drift_check）：")
        for x in sc["changed"]:
            print(f"    {x['sid']}: present {x['present']} sha {str(x['sha256_snapshot'])[:12]}"
                  f"→{str(x['sha256_live'])[:12]} 当日 scores 变化={x['n_scores_changed_on_asof']}")
    for asof, be in report["bar_events"].items():
        if not be.get("available"):
            print(f"[bars 事件 {asof}] 不可用：{be.get('reason')}")
            continue
        print(f"[bars 事件 {asof}] 口径=drift_check(a94c#783)；快照后 {be['n_events_after_snapshot']} 条，"
              f"净 close 变化 {be['n_net_close_changed']} 格，"
              f"其中 day>={asof} 的 {be['n_net_close_changed_relevant']} 格"
              f"（最大相对幅度 {be['max_abs_rel_relevant']}）")


if __name__ == "__main__":
    main()
