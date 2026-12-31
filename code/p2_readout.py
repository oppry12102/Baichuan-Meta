#!/usr/bin/env python3
"""P2 首次主读：默认只报 PENDING；--run 且最早100行全成熟才写 REPORT_ONLY。

用法：python3 code/p2_readout.py            # 状态，不读收益统计
     python3 code/p2_readout.py --run      # 首次100行齐全后写唯一主读文件
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.p2_inference import first_readout
from code.shadow_store import write_immutable_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evaluations", type=Path, default=LAB / "data" / "p2" / "evaluations")
    ap.add_argument("--out", type=Path, default=LAB / "data" / "p2" / "first-readout.json")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--replicates", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20270104)
    args = ap.parse_args()
    rows = []
    if args.evaluations.is_dir():
        for path in sorted(args.evaluations.glob("*_h5.json")):
            row = json.loads(path.read_text())
            if row.get("schema") != "p2-cluster-routing-v1-evaluation" or not row.get("decision_sha256"):
                raise SystemExit(f"评分 schema/provenance 不完整：{path}")
            # 由已验证的 forward 决策文件证明样本资格，不靠目录约定/伪造kind字段。
            decision_path = args.evaluations.parent / "decisions" / f"{row.get('asof')}.json"
            if not decision_path.is_file():
                raise SystemExit(f"评分缺对应点时决策：{decision_path}")
            decision = json.loads(decision_path.read_text())
            if decision.get("kind") != "forward":
                continue  # dry-run 即便以后被误评分，也永不进入前向N
            actual = hashlib.sha256(decision_path.read_bytes()).hexdigest()
            if actual != row["decision_sha256"]:
                raise SystemExit(f"决策 sha 与评分 provenance 不符：{decision_path}")
            row["kind"] = "forward"
            row["evaluation_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            rows.append(row)
    # 参数闸门在读取收益之前：非冻结B/seed连--run状态也不允许冒充正式主读。
    if args.run and (args.replicates != 2000 or args.seed != 20270104):
        raise SystemExit("主读 B/seed 已预设为 2000/20270104；合成测试可改函数参数，正式 CLI 不可调")
    if args.run and args.out.exists():
        # 读出头与P1相同：默认先PENDING，READY时一次性--run。重跑不再计算收益，
        # 只验证既有文件可解析，避免created_at之外的实现变化造成伪“幂等”或意外改数。
        old = json.loads(args.out.read_text())
        if old.get("schema") != "p2-first-readout-v1" or old.get("decision") != "REPORT_ONLY_NO_PASS_FAIL":
            raise SystemExit(f"既有主读文件schema/decision异常，须P0审计：{args.out}")
        print(json.dumps({"status": old.get("status"), "decision": old.get("decision"),
                          "n": old.get("n"), "asof_first": old.get("asof_first"),
                          "asof_last": old.get("asof_last"), "created": False,
                          "already_finalized": True, "out": str(args.out)}, ensure_ascii=False))
        return
    result = first_readout(rows, replicates=args.replicates, seed=args.seed, run=args.run)
    if result["status"] != "READY":
        print(json.dumps(result, ensure_ascii=False))
        return
    # 更精确地以首读窗口截止日限定provenance，多余评分只存在、绝不进入报告。
    result["evaluation_sha256"] = {r["asof"]: r["evaluation_sha256"] for r in rows
                                   if r["asof"] <= result["asof_last"]}
    result["n_input_evaluation_files"] = len(rows)
    result["selection_rule"] = "all forward evaluations sorted by asof; first 100 only"
    result["protocol_sha256"] = hashlib.sha256((LAB / "code" / "p2_protocol.py").read_bytes()).hexdigest()
    result["inference_sha256"] = hashlib.sha256((LAB / "code" / "p2_inference.py").read_bytes()).hexdigest()
    sha, created = write_immutable_json(args.out, result)
    print(json.dumps({"status": result["status"], "decision": result["decision"], "n": result["n"],
                      "asof_first": result["asof_first"], "asof_last": result["asof_last"],
                      "sha256": sha, "created": created, "out": str(args.out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
