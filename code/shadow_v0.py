#!/usr/bin/env python3
"""每日影子决策：统一 P1 特征 + 元工 decision 模块 + 不可变写盘。

用法：
  python3 code/shadow_v0.py 2027-01-04 --stage warmup
  python3 code/shadow_v0.py 2027-02-02 --stage formal_forward \
      --calibration data/calibration/p1.json --prereg-sha256 <64hex>

2026-12-30/31 的旧 dry_run 记录不重写。warmup 的 k=1 只是恒等观察臂，
不得称为已验证风险门；formal_forward 缺校准/预注册/特征即拒绝或 NO_DECISION。
"""
import argparse
import datetime
import hashlib
import json
import os
import sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code.a_features import features as compute_features
from code.shadow_decision import identity_decision, frozen_cluster_cross_decision
from code.shadow_store import write_immutable_json
from code.snapshot_day import verify

VERSION = "shadow-v0.2"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof")
    ap.add_argument("--kind", choices=["dry_run", "forward"], help="兼容旧接口；stage 优先")
    ap.add_argument("--stage", choices=["dry_run", "warmup", "formal_forward"])
    ap.add_argument("--calibration")
    ap.add_argument("--prereg-sha256")
    ap.add_argument("--snapshots", default=os.path.join(LAB, "data", "snapshots"),
                    help="快照根目录；离线彩排/替代目录必须与 p1_day --snapshots 一致")
    ap.add_argument("--out", default=os.path.join(LAB, "data", "shadow"))
    args = ap.parse_args()
    stage = args.stage or ("dry_run" if args.kind == "dry_run" else "warmup")
    if stage == "formal_forward" and (not args.calibration or not args.prereg_sha256):
        ap.error("formal_forward 必须给 --calibration 与 --prereg-sha256")

    snap = os.path.join(args.snapshots, args.asof)
    ok, msg = verify(snap)
    if not ok:
        raise SystemExit(f"快照校验失败：{msg}")
    manifest = os.path.join(snap, "manifest.sha256")
    feats = compute_features(args.asof, snap_root=args.snapshots)
    sids = sorted({sid for component in feats["p1_feature_audit"]["components"] for sid in component})
    if not sids:
        raise SystemExit("无有效信号，拒绝伪造恒等决策")
    if stage in ("dry_run", "warmup"):
        decision = identity_decision(
            sids, stage=stage, observed_feature=feats["cluster_cross_mean"])
    else:
        with open(args.calibration) as f:
            calibration = json.load(f)
        decision = frozen_cluster_cross_decision(
            sids, feats, calibration, prereg_sha256=args.prereg_sha256)
    out = {
        "asof": args.asof, "version": VERSION,
        "kind": "dry_run" if stage == "dry_run" else "forward",
        "created_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "features": feats,
        "decision": decision,
        "source": {
            "script": "code/shadow_v0.py",
            "script_sha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest(),
            "feature_module": "code/p1_protocol.py",
            "feature_module_sha256": hashlib.sha256(open(os.path.join(LAB, "code", "p1_protocol.py"), "rb").read()).hexdigest(),
            "snapshot": (f"data/snapshots/{args.asof}/"
                         if os.path.abspath(args.snapshots) == os.path.abspath(os.path.join(LAB, "data", "snapshots"))
                         else os.path.join(os.path.abspath(args.snapshots), args.asof) + "/"),
            "snapshot_manifest_sha256": hashlib.sha256(open(manifest, "rb").read()).hexdigest(),
        },
    }
    path = os.path.join(args.out, args.asof + ".json")
    sha, created = write_immutable_json(path, out)
    print(args.asof, stage, decision["mode"], "k=", decision["k"],
          "c=", feats["cluster_cross_mean"], "sha=", sha[:12],
          "created=", created, "->", path)


if __name__ == "__main__":
    main()
