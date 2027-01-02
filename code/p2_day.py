#!/usr/bin/env python3
"""P2 每日点时路由与成熟后 oracle 评分；不修改 stock-live。

正式日常（先跑 p1_day.py 建/验快照，再跑本命令）：
  python3 code/p2_day.py 2027-01-04

本命令先写不含 labels 的 A0/A 决策，再回补 <=asof 的旧决策标签与 B/C 评分。
stdout 只报成熟度、文件数与 sha，不打印收益/排名，避免日常运行变成中间判读。
--diagnostic 仅用于 2027-01-04 前快照的格式/代码诊断，kind=dry_run，永不计入前向 N。
--skip-guard 只供临时目录彩排；正式样本不允许绕过时间/settle 守卫。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from code.labels import SRC as LABELS_SRC, bars_anchor_mismatch, label_for, load_calendar
from code.p1_day import status_guard
from code.p2_prereg import FROZEN_PREREG, SUMS, rel, verify_frozen_prereg
from code.p2_protocol import SCHEMA, a_decision, evaluate_oracles
from code.panel import load_run_panel
from code.shadow_store import write_immutable_json
from code.snapshot_day import verify

START_ASOF = "2027-01-04"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, row: dict) -> tuple[str, bool]:
    return write_immutable_json(path, row)


def decision_asofs(decision_dir: Path, *, forward_only=True) -> list[str]:
    if not decision_dir.is_dir():
        return []
    out = []
    for path in sorted(decision_dir.glob("*.json")):
        row = json.loads(path.read_text())
        if row.get("schema") != SCHEMA or row.get("status") != "DECISION":
            continue
        if forward_only and row.get("kind") != "forward":
            continue
        out.append(row["asof"])
    return sorted(set(out))


def mature_previous(*, asof: str, snapshots: Path, decisions: Path, labels_dir: Path,
                    evaluations: Path, cal, bench, src: str = LABELS_SRC) -> dict:
    n_mature = n_pending = n_anchor_blocked = 0
    anchor_blocked = []
    for decision_asof in decision_asofs(decisions):
        if decision_asof > asof:
            continue
        decision_path = decisions / f"{decision_asof}.json"
        decision = json.loads(decision_path.read_text())
        label_path = labels_dir / f"{decision_asof}_h5.json"
        evaluation_path = evaluations / f"{decision_asof}_h5.json"
        if label_path.exists():
            label = json.loads(label_path.read_text())
        else:
            # 样本域（universe）必须随 --snapshots 走；否则 /tmp 彩排会用仓库自己快照的 universe。
            label = label_for(decision_asof, 5, cal=cal, bench=bench, snap_dir=str(snapshots))
            if not label.get("mature"):
                n_pending += 1
                continue
            # 标签端 bars 锚点（元尺 bars_anchor.json）：P2 的标签走本函数自己的 _write，
            # 不经过 labels.py 的 CLI 闸；fwd_ret 分母若被上游在快照后改过，这里必须 [refuse]
            # 不写盘、不评分，交人工审计。旧快照无锚点 → None，不拦既有流程。
            bad = bars_anchor_mismatch(decision_asof, src, str(snapshots))
            if bad:
                n_anchor_blocked += 1
                anchor_blocked.append({"asof": decision_asof, "n_bad": len(bad), "first3": bad[:3]})
                print(f"[refuse] {decision_asof} h=5: asof 日 close 与快照 bars_anchor 不一致 "
                      f"{len(bad)} 格（上游在快照后改了分母？）——不写 P2 标签、不评分，须人工审计；"
                      f"首 3 格: {bad[:3]}", file=sys.stderr)
                continue
            label["p2_decision_sha256"] = _sha(decision_path)
            _write(label_path, label)
        n_mature += 1
        if evaluation_path.exists():
            # 评分不可变；重跑只验证它仍可读，不重复计算或覆盖。
            json.loads(evaluation_path.read_text())
            continue
        raw = load_run_panel(snapshots / decision_asof / "runs", asof=decision_asof)
        evaluated = evaluate_oracles(decision, raw_scores=raw, label=label)
        evaluated["decision_sha256"] = _sha(decision_path)
        evaluated["label_sha256"] = _sha(label_path)
        evaluated["snapshot_manifest_sha256"] = _sha(snapshots / decision_asof / "manifest.sha256")
        _write(evaluation_path, evaluated)
    return {"n_mature": n_mature, "n_pending": n_pending,
            "n_anchor_blocked": n_anchor_blocked, "anchor_blocked": anchor_blocked}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("asof")
    ap.add_argument("--snapshots", type=Path, default=LAB / "data" / "snapshots")
    ap.add_argument("--root", type=Path, default=LAB / "data" / "p2",
                    help="P2 运行根；其下 decisions/labels/evaluations 各自不可变")
    ap.add_argument("--diagnostic", action="store_true", help="仅 2027-01-04 前格式诊断；不计前向样本")
    ap.add_argument("--skip-guard", action="store_true", help="仅临时目录彩排；正式运行禁止")
    ap.add_argument("--dry-run", action="store_true", help="只构造当前决策并打印摘要，不写文件、不回补标签")
    ap.add_argument("--prereg", type=Path, default=FROZEN_PREREG,
                    help="P2 冻结正文；非 diagnostic 写入前须在 prereg/SHA256SUMS 核验通过")
    ap.add_argument("--sums", type=Path, default=SUMS)
    args = ap.parse_args()
    # resolve 后再判路径；/tmp/../data 不能借字符串前缀绕过正式数据守卫。
    args.root = args.root.resolve()
    args.snapshots = args.snapshots.resolve()
    if args.skip_guard and not (args.diagnostic or args.root.is_relative_to(Path("/tmp"))):
        ap.error("--skip-guard 仅允许 diagnostic 或已 resolve 的 /tmp 彩排根")
    if args.diagnostic and args.asof >= START_ASOF:
        ap.error("--diagnostic 只允许 2027-01-04 前快照")
    if not args.diagnostic and args.asof < START_ASOF:
        ap.error("2027-01-04 前数据只能 --diagnostic，不得写入前向样本")
    prereg_sha = None
    if not args.diagnostic:
        # 未冻结（正文不在 prereg/SHA256SUMS 或不匹配）不得写任何 kind=forward 正式样本，
        # 也不能把旧 DRAFT forward 与将来冻结版混在同一序列里。
        prereg_sha = verify_frozen_prereg(args.prereg, args.sums)
    else:
        # diagnostic 只做格式彩排：若正文本已冻结也可以记录其 sha，但永不写 forward。
        try:
            prereg_sha = verify_frozen_prereg(args.prereg, args.sums)
        except SystemExit:
            prereg_sha = None

    if not args.skip_guard:
        last = status_guard(args.asof, allow_early=False)
        print(f"[guard] last_settled_asof={last} >= {args.asof}; 时点检查通过")
    snap = args.snapshots / args.asof
    ok, msg = verify(str(snap))
    if not ok:
        raise SystemExit(f"快照校验失败：{msg}")
    raw = load_run_panel(snap / "runs", asof=args.asof)
    row = a_decision(raw, asof=args.asof)
    row["kind"] = "dry_run" if args.diagnostic else "forward"
    row["created_at_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    row["source"].update({
        "snapshot": f"data/snapshots/{args.asof}/",
        "snapshot_manifest_sha256": _sha(snap / "manifest.sha256"),
        "protocol": "code/p2_protocol.py",
        "protocol_sha256": _sha(LAB / "code" / "p2_protocol.py"),
        "prereg": rel(args.prereg),
        "prereg_sha256": None if args.diagnostic else prereg_sha,
        "prereg_status": ("dry_diagnostic_only" if args.diagnostic
                           else "FROZEN_prereg_verified_against_SHA256SUMS"),
    })
    if args.dry_run:
        print(json.dumps({"asof": args.asof, "kind": row["kind"], "schema": row["schema"],
                          "n_valid_signals": row["audit"]["n_valid_signals"],
                          "n_components": row["D"]["n_components_including_singletons"],
                          "labels_accessed": False, "would_write": False}, ensure_ascii=False))
        return

    decisions = args.root / "decisions"
    labels_dir = args.root / "labels"
    evaluations = args.root / "evaluations"
    sha, created = _write(decisions / f"{args.asof}.json", row)
    print(f"[decision] {args.asof} kind={row['kind']} created={created} sha={sha[:12]} "
          f"n_components={row['D']['n_components_including_singletons']} labels_accessed=False")
    cal, bench = load_calendar()
    state = mature_previous(asof=args.asof, snapshots=args.snapshots, decisions=decisions,
                            labels_dir=labels_dir, evaluations=evaluations, cal=cal, bench=bench)
    n_forward = sum(d <= args.asof for d in decision_asofs(decisions))
    print(f"[labels/evaluations] mature={state['n_mature']} pending={state['n_pending']} "
          f"anchor_blocked={state['n_anchor_blocked']} "
          f"forward_decisions={n_forward}; 不输出中间收益/排名/判读")


if __name__ == "__main__":
    main()
