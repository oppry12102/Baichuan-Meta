#!/usr/bin/env python3
"""P1 日常：有效特征日校准、母组合成熟标签；不做正式段中途判读。

校准只读取预热段 shadow 文件里的 feature，不读 label。第 20 个有效特征日
自动确定并写 data/calibration/p1.json；缺日则 pending，不顺手挑别日/换特征。
标签命令只写成熟标签和 manifest 链，不调用裁决。
"""
import argparse
import hashlib
import json
import os
import sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code.mother_labels import mature_mother_label
from code.shadow_decision import calibrate_warmup
from code.shadow_store import write_immutable_json
from code.snapshot_day import verify


def calibrate(args):
    """第 20 个有效特征日：只读预热段 shadow 的 feature，不读任何 label。

    有效特征日 = kind=forward 且 features.cluster_cross_mean 非 None；
    前 20 个有效日必须是 stage=warmup（NO_DECISION 日不算有效日，不替换日期）。
    c_lo<c_hi 才写 data/calibration/p1.json + 同目录 p1-ADDENDUM.md（冻结正文 §3 要求）。
    """
    rows = []
    for name in sorted(os.listdir(args.shadow_dir)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(args.shadow_dir, name)
        with open(path) as f:
            row = json.load(f)
        if row.get("kind") != "forward":
            continue
        decision = row.get("decision") or {}
        stage = decision.get("stage")
        if stage not in ("warmup", "formal_forward"):
            continue
        feature = (row.get("features") or {}).get("cluster_cross_mean")
        if feature is None:
            continue  # 缺失特征日：不算有效日（NO_DECISION）
        rows.append({"asof": row["asof"], "stage": stage, "cluster_cross_mean": feature})
    rows.sort(key=lambda r: r["asof"])
    if len(rows) < 20:
        print(json.dumps({"status": "PENDING", "n_valid": len(rows), "n_required": 20}, ensure_ascii=False))
        return
    first20 = rows[:20]
    bad = [r["asof"] for r in first20 if r["stage"] != "warmup"]
    if bad:
        print(json.dumps({"status": "STAGE_MISMATCH",
                          "note": "前 20 个有效特征日必须都是 warmup；出现 formal_forward 说明段边界错乱，不校准",
                          "bad_asofs": bad}, ensure_ascii=False))
        raise SystemExit(1)
    paths = [{"asof": r["asof"], "cluster_cross_mean": r["cluster_cross_mean"]} for r in first20]
    try:
        calibration = calibrate_warmup(paths, warmup_asofs=[r["asof"] for r in paths])
    except ValueError as exc:
        # 预注册 §3 已规定：分位相等 = 样本不足/不裁决，不得顺延或换特征。
        # 留一个不可变、显式的终止状态，供每日编排和段末 readout 共同停住。
        terminal = {
            "schema": "p1-calibration-terminal-v0",
            "status": "INSUFFICIENT_DEGENERATE_WARMUP",
            "reason": str(exc), "n_warmup": 20,
            "warmup_asofs": [r["asof"] for r in first20],
            "quantile_method": "type7_linear_(n-1)q", "q_lo": 0.20, "q_hi": 0.80,
            "label_access": "none", "feature": "cluster_cross_mean",
        }
        terminal_path = os.path.join(os.path.dirname(args.out), "p1-insufficient.json")
        sha, created = write_immutable_json(terminal_path, terminal)
        print(json.dumps({"status": terminal["status"], "terminal": terminal_path,
                          "sha256": sha, "created": created}, ensure_ascii=False))
        raise SystemExit(2)
    sha, created = write_immutable_json(args.out, calibration)
    addendum_path = os.path.join(os.path.dirname(args.out), "p1-ADDENDUM.md")
    addendum = (
        "# P1 校准 ADDENDUM（第 20 个有效预热日，计划内步骤，非 P0）\n\n"
        "> 由 `code/p1_daily.py calibrate` 自动写入；冻结正文 §3。只访问特征，不访问任何标签。\n\n"
        f"- calibration 文件：`{os.path.relpath(args.out, LAB)}`，sha256 `{sha}`\n"
        f"- 算法：type-7 线性分位数 `(n-1)q`，q=.20/.80；n=20；`label_access=none`\n"
        f"- c_lo = {calibration['c_lo']!r}\n- c_hi = {calibration['c_hi']!r}\n"
        f"- calibration_sha256（配置内容哈希）= `{calibration['calibration_sha256']}`\n\n"
        "## 20 个有效预热日（asof → cluster_cross_mean）\n\n"
        + "".join(f"- {r['asof']}: {r['cluster_cross_mean']!r}\n" for r in first20)
    )
    with open(addendum_path, "w", encoding="utf-8") as f:
        f.write(addendum)
    print(json.dumps({"status": "CALIBRATED", "n_valid": 20, "c_lo": calibration["c_lo"],
                      "c_hi": calibration["c_hi"], "sha256": sha, "created": created,
                      "addendum": addendum_path}, ensure_ascii=False))


def labels(args):
    asofs = sorted(name for name in os.listdir(args.snapshots)
                   if os.path.isdir(os.path.join(args.snapshots, name)) and not name.startswith("."))
    for decision_asof in args.asofs:
        future = [a for a in asofs if a > decision_asof]
        paths = [os.path.join(args.snapshots, a) for a in future]
        # 每个参与构造的快照先做完整 manifest 校验；不能只信文件里的 hash 字符串。
        for path in paths:
            ok, msg = verify(path)
            if not ok:
                raise ValueError(f"{path}: {msg}")
        row = mature_mother_label(decision_asof, args.h, paths)
        if not row["mature"]:
            print(decision_asof, "h=", args.h, "pending n_future=", row["n_available_days"])
            continue
        out = os.path.join(args.out, f"{decision_asof}_h{args.h}.json")
        sha, created = write_immutable_json(out, row)
        # 日常 stdout 可能被人直接看到：正式段只暴露成熟状态与审计 sha，不暴露 y。
        # y 仍按冻结公式写入不可变标签文件，段末由 p1_readout.py 一次读取。
        print(decision_asof, "h=", args.h, "label_asof=", row["label_asof"],
              "mature=", True, "sha=", sha[:12], "created=", created)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("calibrate")
    c.add_argument("--shadow-dir", default=os.path.join(LAB, "data", "shadow"))
    c.add_argument("--out", default=os.path.join(LAB, "data", "calibration", "p1.json"))
    c.set_defaults(func=calibrate)
    l = sub.add_parser("labels")
    l.add_argument("asofs", nargs="+")
    l.add_argument("--h", type=int, default=5)
    l.add_argument("--snapshots", default=os.path.join(LAB, "data", "snapshots"))
    l.add_argument("--out", default=os.path.join(LAB, "data", "mother_labels"))
    l.set_defaults(func=labels)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
