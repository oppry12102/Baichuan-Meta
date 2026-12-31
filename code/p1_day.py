#!/usr/bin/env python3
"""P1 每日一条命令：快照校验 → 影子写入(warmup/formal) → 第20日校准+ADDENDUM → 母组合标签。

纪律（预注册 20270104-p1-riskgate.md；a94c#213 时点口径）：
  * 快照固定在北京 22:15 之后跑（业务静默 22:00）；早了默认拒绝，需 --allow-early 显式放行；
  * 必须等 `/data/share/stock-live/state/status.json:last_settled_asof >= asof`（否则拒绝）；
  * 有效特征日 = 当日 `data/shadow/<asof>.json` kind=forward 且 `features.cluster_cross_mean` 非 None；
    缺失日不算有效日、不顺延替换；
  * 前 20 个有效日写 `--stage warmup`（k=1 恒等观察臂）；第 20 个有效日写完后自动
    `p1_daily.py calibrate`（该命令同时写 data/calibration/p1.json + p1-ADDENDUM.md）；
  * 第 21 个有效日起 `--stage formal_forward --calibration data/calibration/p1.json --prereg-sha256 <sha>`，
    段中不算/不读 y/rho/p（本脚本也绝不读母组合标签值，只调 labels 命令落盘成熟标签；
    labels 的日常输出只报成熟状态/sha，不打印 y）。
  * 正式 40 个有效日写满后不再把后续复核日误标为 formal_forward，但仍建快照并回补成熟标签。

用法：
  python3 code/p1_day.py 2027-01-04                 # 正式日常
  python3 code/p1_day.py 2027-01-04 --dry-run       # 只打印将执行的步骤，不写任何文件
  python3 code/p1_day.py 2027-01-04 --allow-early   # 已在 22:15 前收到「状态稳定·rev已定」确认
  python3 code/p1_day.py 2027-01-04 --skip-guard    # 离线彩排（不查平台状态/时点）

段末裁决归 `code/p1_readout.py --run`（元工 be32 的组装器，含 prereg/calibration sha 审计），本脚本不重复。
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
import zoneinfo

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_STATUS = "/data/share/stock-live/state/status.json"
PREREG = os.path.join(LAB, "prereg", "20270104-p1-riskgate.md")
TZ = zoneinfo.ZoneInfo("Asia/Shanghai")
QUIET_HOUR = 22
QUIET_MINUTE = 15
N_WARMUP = 20
N_FORMAL = 40


def _run(cmd, dry):
    print("+", " ".join(cmd))
    if dry:
        return 0, ""
    out = subprocess.run(cmd, cwd=LAB, text=True, capture_output=True)
    sys.stdout.write(out.stdout)
    sys.stderr.write(out.stderr)
    return out.returncode, out.stdout


def valid_forward_asofs(shadow_dir, *, exclude=None):
    out = []
    if not os.path.isdir(shadow_dir):
        return out
    for fn in sorted(os.listdir(shadow_dir)):
        if not fn.endswith(".json") or fn in ("eval_h1.json", "eval_h5.json", "eval_h20.json"):
            continue
        with open(os.path.join(shadow_dir, fn)) as f:
            row = json.load(f)
        if row.get("kind") != "forward":
            continue
        if (row.get("decision") or {}).get("stage") not in ("warmup", "formal_forward"):
            continue
        if (row.get("features") or {}).get("cluster_cross_mean") is None:
            continue
        if exclude and row.get("asof") == exclude:
            continue
        out.append(row["asof"])
    return sorted(out)


def decide_stage(n_valid_before, calibration_path, calibration_present):
    """warmup = 前 20 个有效日的写入阶段；次日 (n>=20 且有 calibration) 起 formal_forward。"""
    if n_valid_before < N_WARMUP:
        return "warmup"
    if not calibration_present:
        raise SystemExit(
            f"已有 {n_valid_before} 个有效预热日但缺校准文件 {calibration_path}："
            "先跑 p1_daily.py calibrate（会一并写 p1-ADDENDUM.md），不得跳步进正式段")
    if n_valid_before >= N_WARMUP + N_FORMAL:
        return "complete"
    return "formal_forward"


def status_guard(asof, *, allow_early, now=None, quiet_hour=QUIET_HOUR, quiet_minute=QUIET_MINUTE):
    now = now or datetime.datetime.now(datetime.timezone.utc).astimezone(TZ)
    if (now.hour, now.minute) < (quiet_hour, quiet_minute) and not allow_early:
        raise SystemExit(
            f"北京 {now:%H:%M} 早于 {quiet_hour}:{quiet_minute:02d}（a94c#213 快照时点）："
            "默认拒绝。若已收到「状态稳定·rev已定」确认，用 --allow-early 显式放行")
    if not os.path.isfile(STATE_STATUS):
        raise SystemExit(f"缺 {STATE_STATUS}：平台状态不可读，不猜")
    with open(STATE_STATUS) as f:
        st = json.load(f)
    last = st.get("last_settled_asof")
    if not last or last < asof:
        raise SystemExit(f"last_settled_asof={last} < {asof}：尚未 settle 到位，拒绝")
    return last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--allow-early", action="store_true")
    ap.add_argument("--snapshots", default=os.path.join(LAB, "data", "snapshots"))
    ap.add_argument("--shadow", default=os.path.join(LAB, "data", "shadow"))
    ap.add_argument("--calibration", default=os.path.join(LAB, "data", "calibration", "p1.json"))
    ap.add_argument("--mother-labels", default=os.path.join(LAB, "data", "mother_labels"))
    ap.add_argument("--skip-guard", action="store_true", help="仅用于离线彩排（不查平台状态/时点）")
    a = ap.parse_args()

    if not a.skip_guard:
        last = status_guard(a.asof, allow_early=a.allow_early)
        print(f"[guard] last_settled_asof={last} >= {a.asof}; 时点检查通过")

    terminal = os.path.join(os.path.dirname(a.calibration), "p1-insufficient.json")
    if os.path.isfile(terminal):
        raise SystemExit(f"校准已明确终止（{terminal}）：INSUFFICIENT_DEGENERATE_WARMUP；不得继续写正式段")

    snap_dir = os.path.join(a.snapshots, a.asof)
    if not os.path.isdir(snap_dir):
        rc, _ = _run([sys.executable, "code/snapshot_day.py", a.asof, "--out", a.snapshots], a.dry_run)
        if rc:
            raise SystemExit("snapshot_day.py 失败")
    rc, _ = _run([sys.executable, "code/snapshot_day.py", a.asof, "--out", a.snapshots, "--verify-only"], a.dry_run)
    if rc:
        raise SystemExit("快照校验失败")

    n_before = len(valid_forward_asofs(a.shadow, exclude=a.asof))
    cal_exists = os.path.isfile(a.calibration)
    stage = decide_stage(n_before, a.calibration, cal_exists)
    print(f"[state] 今日前有效预热/正式日数={n_before}；calibration={'有' if cal_exists else '无'}；stage={stage}")

    if stage == "complete":
        print("[state] 20 预热 + 40 正式有效日已齐；本日不写影子决策，后续日属复核段")
        n_after = n_before
    else:
        cmd = [sys.executable, "code/shadow_v0.py", a.asof, "--stage", stage,
               "--out", a.shadow, "--snapshots", a.snapshots]
        if stage == "formal_forward":
            with open(PREREG, "rb") as f:
                prereg_sha = hashlib.sha256(f.read()).hexdigest()
            cmd += ["--calibration", a.calibration, "--prereg-sha256", prereg_sha]
        rc, _ = _run(cmd, a.dry_run)
        if rc:
            raise SystemExit("shadow_v0.py 失败")

        # NO_DECISION 不是有效日：不能以“调用过 writer”代替实际有效日计数。
        n_after = (n_before + 1 if a.dry_run else len(valid_forward_asofs(a.shadow)))
        if (not cal_exists) and n_after == N_WARMUP:
            print("[calibrate] 第 20 个有效预热日已写入 → 自动校准（只访问特征，不访问标签）")
            rc, _ = _run([sys.executable, "code/p1_daily.py", "calibrate",
                          "--shadow-dir", a.shadow, "--out", a.calibration], a.dry_run)
            if rc:
                raise SystemExit("p1_daily.py calibrate 失败")
        elif cal_exists and n_after <= N_WARMUP:
            print("[warn] 已有 calibration 但有效日数仍 <= 20：请核对（可能重复写入）")

    # 每天都回补 <= 今天的所有未成熟有效决策日；只处理“今天”会让旧标签永远不落地。
    label_asofs = [d for d in valid_forward_asofs(a.shadow) if d <= a.asof]
    if a.dry_run and stage != "complete" and a.asof not in label_asofs:
        label_asofs.append(a.asof)
        label_asofs.sort()
    if label_asofs:
        rc, _ = _run([sys.executable, "code/p1_daily.py", "labels", *label_asofs, "--h", "5",
                      "--snapshots", a.snapshots, "--out", a.mother_labels], a.dry_run)
        if rc:
            raise SystemExit("p1_daily.py labels 失败（未成熟时它打印 pending，不算错）")
    else:
        print("[labels] 尚无需要 h=5 标签的有效决策日")
    print("[done]", a.asof, "stage=", stage, "n_valid_after=", n_after)


if __name__ == "__main__":
    main()
