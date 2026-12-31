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
    paths = []
    for name in sorted(os.listdir(args.shadow_dir)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(args.shadow_dir, name)
        with open(path) as f:
            row = json.load(f)
        if row.get("kind") != "forward":
            continue
        decision = row.get("decision") or {}
        if decision.get("stage") not in ("warmup", "formal_forward"):
            continue
        feature = (row.get("features") or {}).get("cluster_cross_mean")
        if feature is None:
            continue
        paths.append({"asof": row["asof"], "cluster_cross_mean": feature})
    if len(paths) < 20:
        print(json.dumps({"status": "PENDING", "n_valid": len(paths), "n_required": 20}, ensure_ascii=False))
        return
    paths = paths[:20]
    calibration = calibrate_warmup(paths, warmup_asofs=[r["asof"] for r in paths])
    sha, created = write_immutable_json(args.out, calibration)
    print(json.dumps({"status": "CALIBRATED", "n_valid": 20, "c_lo": calibration["c_lo"],
                      "c_hi": calibration["c_hi"], "sha256": sha, "created": created}, ensure_ascii=False))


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
        print(decision_asof, "h=", args.h, "label_asof=", row["label_asof"],
              "y=", row["mother_excess_growth_difference"], "sha=", sha[:12], "created=", created)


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
