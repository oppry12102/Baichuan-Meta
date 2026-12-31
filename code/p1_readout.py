#!/usr/bin/env python3
"""P1 段末裁决读出行组装器（元工 be32，2026-12-31T13:55Z）。

冻结正文 `prereg/20270104-p1-riskgate.md` 规定：
  * 预热 = 前 20 个有效特征日；正式 = 预热之后 40 个有效特征日；
  * 正式 40 行必须按 asof 排序，由 `code/p1_protocol.py::adjudicate_formal` 一次计算；
  * 任一正式日 k 缺失 或 h=5 标签未成熟 → PENDING_INSUFFICIENT，不裁决。

本脚本只做「组装 + 一次调用」，不含任何新阈值：
  1) 读 data/shadow/<asof>.json（只认 kind=forward、stage∈{warmup,formal_forward}）；
  2) 按 asof 排序取「有效特征日」（decision.k 非 None；NO_DECISION=缺失特征日，不算有效日，
     不顺手替换日期）；前 20 个必须是 warmup，其后 40 个必须是 formal_forward；
  3) 不足 40 个正式有效日 → 只报 PENDING，**不读任何标签**（正式段中途不读 y）；
  4) 40 个正式有效日齐了 → 读 data/mother_labels/<asof>_h5.json，未成熟则 PENDING；
     全成熟 → adjudicate_formal 一次，写 data/adjudication/p1.json（不可变+sha）。

用法：
  python3 code/p1_readout.py            # 只检查是否 pending（不读标签）
  python3 code/p1_readout.py --run      # 齐了就裁决并写盘
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code.p1_protocol import adjudicate_formal  # noqa: E402
from code.shadow_store import write_immutable_json  # noqa: E402

WARMUP_N = 20
FORMAL_N = 40
DEFAULT_PREREG = os.path.join(LAB, "prereg", "20270104-p1-riskgate.md")
DEFAULT_SUMS = os.path.join(LAB, "prereg", "SHA256SUMS")


def sha256_file(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def calibration_config_sha(calib: dict) -> str:
    """与 shadow_decision._config_sha 相同的配置内容哈希（不含 sha 字段自身）。"""
    config = {k: v for k, v in calib.items() if k != "calibration_sha256"}
    body = json.dumps(config, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode()
    return hashlib.sha256(body).hexdigest()


def frozen_prereg_sha(prereg_path: str = DEFAULT_PREREG,
                      sums_path: str = DEFAULT_SUMS) -> str:
    """返回冻结 sha；正文 sha 与 SHA256SUMS 不一致即 P0，直接抛 SystemExit。"""
    actual = sha256_file(prereg_path)
    listed = None
    with open(sums_path, encoding="utf-8") as f:
        for line in f:
            parts = line.split()
            if len(parts) == 2 and parts[1] == os.path.basename(prereg_path):
                listed = parts[0]
                break
    if listed is None:
        raise SystemExit("prereg/SHA256SUMS 里没有该冻结件条目")
    if listed != actual:
        raise SystemExit("预注册正文 sha 与 SHA256SUMS 不一致（P0 审计，不裁决）")
    return actual


def collect_forward(shadow_dir: str) -> dict:
    """按 asof 排序收集 forward 影子记录并切出预热/正式段。"""
    records = []
    for name in sorted(os.listdir(shadow_dir)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(shadow_dir, name)) as f:
            row = json.load(f)
        if row.get("kind") != "forward":
            continue
        decision = row.get("decision") or {}
        if decision.get("stage") not in ("warmup", "formal_forward"):
            continue
        records.append({
            "asof": row["asof"], "stage": decision["stage"],
            "k": decision.get("k"), "mode": decision.get("mode"),
            "c": (row.get("features") or {}).get("cluster_cross_mean"),
            "calibration_sha256": decision.get("calibration_sha256"),
            "prereg_sha256": decision.get("prereg_sha256"),
        })
    records.sort(key=lambda r: r["asof"])
    valid = [r for r in records if r["k"] is not None]
    skipped = [r["asof"] for r in records if r["k"] is None]
    warmup, rest = valid[:WARMUP_N], valid[WARMUP_N:]
    formal, review = rest[:FORMAL_N], rest[FORMAL_N:]
    return {"valid": valid, "skipped_no_decision": skipped,
            "warmup": warmup, "formal": formal, "review": review,
            "n_valid": len(valid), "n_formal": len(formal)}


def check_stage_labels(info: dict) -> list[str]:
    problems = []
    for r in info["warmup"]:
        if r["stage"] != "warmup":
            problems.append(f"{r['asof']}: 前 20 有效日应为 stage=warmup，实为 {r['stage']}")
    for r in info["formal"]:
        if r["stage"] != "formal_forward":
            problems.append(f"{r['asof']}: 正式段应为 stage=formal_forward，实为 {r['stage']}")
    return problems


def assemble_formal_rows(info: dict, prereg_sha: str, calib_path: str,
                         labels_dir: str | None = None) -> dict:
    """40 个正式有效日 + 成熟 h=5 标签 → adjudicate_formal 的 rows。

    未成熟/缺标签 → {"status": "PENDING", ...}（不输出任何中间统计量）。
    """
    labels_dir = labels_dir or os.path.join(LAB, "data", "mother_labels")
    calib = None
    if calib_path and os.path.isfile(calib_path):
        with open(calib_path) as f:
            calib = json.load(f)
    if len(info["formal"]) < FORMAL_N:
        return {"status": "PENDING", "n_formal_valid": len(info["formal"]),
                "n_required": FORMAL_N, "n_warmup_valid": len(info["warmup"]),
                "note": "正式段有效特征日未满 40；不读标签、不输出中间统计量"}
    if calib is None:
        return {"status": "AUDIT_FAILED",
                "problems": [f"正式 40 日已齐但校准文件不可读：{calib_path}；不读标签、不裁决"]}
    if not isinstance(calib, dict) or calib.get("calibration_sha256") != calibration_config_sha(calib):
        return {"status": "AUDIT_FAILED",
                "problems": ["calibration_sha256 与校准配置内容不一致；不读标签、不裁决"]}
    problems = []
    for r in info["formal"]:
        if r["prereg_sha256"] != prereg_sha:
            problems.append(f"{r['asof']}: 决策文件 prereg_sha256 与冻结正文不一致")
        if r["calibration_sha256"] != calib.get("calibration_sha256"):
            problems.append(f"{r['asof']}: 决策文件 calibration_sha256 与 calibration 不一致")
    if problems:
        return {"status": "AUDIT_FAILED", "problems": problems}

    rows, pending, label_shas = [], [], {}
    for r in info["formal"]:
        path = os.path.join(labels_dir, f"{r['asof']}_h5.json")
        if not os.path.isfile(path):
            pending.append(r["asof"])
            continue
        with open(path) as f:
            lab = json.load(f)
        if not lab.get("mature") or lab.get("label_asof") is None:
            pending.append(r["asof"])
            continue
        label_shas[r["asof"]] = sha256_file(path)
        rows.append({"asof": r["asof"], "k": r["k"],
                     "y": lab["mother_excess_growth_difference"],
                     "label_asof": lab["label_asof"]})
    if pending:
        return {"status": "PENDING", "n_formal_valid": len(info["formal"]),
                "n_labels_mature": len(rows), "pending_asofs": pending,
                "note": "h=5 标签未全成熟；不裁决、不输出中间统计量"}
    return {"status": "READY", "rows": rows, "label_shas": label_shas,
            "calibration_sha256": calib.get("calibration_sha256") if calib else None}


def run_readout(shadow_dir: str, calibration: str, out_path: str, *,
                run: bool = False, labels_dir: str | None = None,
                prereg_path: str = DEFAULT_PREREG,
                sums_path: str = DEFAULT_SUMS) -> dict:
    """可测试入口：返回 dict，不打印。出错时抛 SystemExit / 异常。"""
    prereg_sha = frozen_prereg_sha(prereg_path, sums_path)
    terminal = os.path.join(os.path.dirname(calibration), "p1-insufficient.json")
    if os.path.isfile(terminal):
        with open(terminal, encoding="utf-8") as f:
            state = json.load(f)
        if state.get("status") == "INSUFFICIENT_DEGENERATE_WARMUP":
            return {"status": "PENDING_INSUFFICIENT",
                    "reason": "INSUFFICIENT_DEGENERATE_WARMUP",
                    "terminal": terminal, "terminal_sha256": sha256_file(terminal),
                    "note": "冻结 §3：预热 20/80 分位相等，样本不足/不裁决；不读标签"}
    info = collect_forward(shadow_dir)
    problems = check_stage_labels(info)
    if problems:
        return {"status": "STAGE_MISMATCH", "problems": problems}
    if len(info["formal"]) < FORMAL_N:
        return {"status": "PENDING", "n_warmup_valid": len(info["warmup"]),
                "n_formal_valid": len(info["formal"]), "n_required": FORMAL_N,
                "skipped_no_decision": info["skipped_no_decision"]}
    result = assemble_formal_rows(info, prereg_sha, calibration, labels_dir)
    if result["status"] != "READY":
        return result
    if not run:
        return {"status": "READY_TO_ADJUDICATE", "n_rows": len(result["rows"])}
    adj = adjudicate_formal(result["rows"])
    out = {
        "schema": "p1-readout-v0",
        "adjudication": adj,
        "provenance": {
            "prereg_sha256": prereg_sha,
            "calibration_sha256": result["calibration_sha256"],
            "n_rows": len(result["rows"]),
            "asof_first": result["rows"][0]["asof"],
            "asof_last": result["rows"][-1]["asof"],
            "label_sha256": result["label_shas"],
        },
    }
    sha, created = write_immutable_json(out_path, out)
    return {"status": adj["status"], "sha256": sha, "created": created,
            "path": out_path, "adjudication": adj}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true", help="齐了才裁决并写 data/adjudication/p1.json")
    ap.add_argument("--shadow-dir", default=os.path.join(LAB, "data", "shadow"))
    ap.add_argument("--calibration", default=os.path.join(LAB, "data", "calibration", "p1.json"))
    ap.add_argument("--labels-dir", default=os.path.join(LAB, "data", "mother_labels"),
                    help="与 --shadow-dir/--calibration 配套；离线彩排必须显式给临时目录")
    ap.add_argument("--out", default=os.path.join(LAB, "data", "adjudication", "p1.json"))
    args = ap.parse_args()
    res = run_readout(args.shadow_dir, args.calibration, args.out, run=args.run,
                      labels_dir=args.labels_dir)
    print(json.dumps(res, ensure_ascii=False))
    if res.get("status") == "STAGE_MISMATCH":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
