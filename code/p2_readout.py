#!/usr/bin/env python3
"""P2 首次主读：默认只报 PENDING；--run 且最早100个前向决策的评分全成熟才写 REPORT_ONLY。

用法：python3 code/p2_readout.py            # 状态，不读收益统计
     python3 code/p2_readout.py --run      # 首个100决策窗口齐全且全成熟后写唯一主读文件

选择时钟（勘误 be32 mail#481）：
  1) 先只读 decisions/*.json（不含收益），按 asof 排序取 kind=forward 的**最早 100 个决策**
     固定主窗口；
  2) 窗口不足 100 个决策 → PENDING（不读任何评分/收益）；
  3) 窗口固定后，要求这 100 个决策各自的 evaluations/<asof>_h5.json 都存在、schema/provenance
     完整且 decision_sha256 匹配 → 缺任一即 PENDING（不拿第 101 个评分顺延补位）；
  4) 只有窗口内 100 个评分齐备且成熟，才在各 asof 上取评估行交给 first_readout 一次计算。
  非 forward（dry-run）决策永不进入窗口；窗口固定后仍不读数值，PENDING 输出不含任何收益。
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.p2_inference import first_readout, main_window
from code.p2_prereg import FROZEN_PREREG, SUMS, protocol_sha, verify_frozen_prereg
from code.p2_protocol import SCHEMA
from code.shadow_store import write_immutable_json

EVAL_SCHEMA = SCHEMA + "-evaluation"


def collect_forward_decisions(decisions_dir: Path) -> dict:
    """只读决策文件固定资格：schema=p2-cluster-routing-v1, status=DECISION, kind=forward。"""
    out = {}
    if not decisions_dir.is_dir():
        return out
    for path in sorted(decisions_dir.glob("*.json")):
        row = json.loads(path.read_text())
        if row.get("schema") != SCHEMA or row.get("status") != "DECISION":
            continue
        asof = row.get("asof")
        if not isinstance(asof, str) or len(asof) != 10:
            raise SystemExit(f"决策缺合法 asof：{path}")
        if path.stem != asof:
            raise SystemExit(f"决策文件名与 asof 不符：{path}")
        if row.get("kind") != "forward":
            continue  # dry-run 永不计入前向 N
        if asof in out:
            raise SystemExit(f"forward 决策 asof 重复：{asof}")
        out[asof] = path
    return out


def _pending(**kw) -> dict:
    row = {"schema": "p2-first-readout-v1", "status": "PENDING",
           "decision": "REPORT_ONLY_NOT_READY"}
    row.update(kw)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evaluations", type=Path, default=LAB / "data" / "p2" / "evaluations")
    ap.add_argument("--decisions", type=Path, default=None,
                    help="决策目录；默认取 --evaluations 的同级 decisions")
    ap.add_argument("--out", type=Path, default=LAB / "data" / "p2" / "first-readout.json")
    ap.add_argument("--prereg", type=Path, default=FROZEN_PREREG,
                    help="P2 冻结正文；须在 prereg/SHA256SUMS 列出且字节匹配")
    ap.add_argument("--sums", type=Path, default=SUMS)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--replicates", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20270104)
    args = ap.parse_args()
    decisions_dir = args.decisions if args.decisions is not None else args.evaluations.parent / "decisions"

    # 参数闸门在读取任何收益/评分之前：非冻结B/seed连--run状态也不允许冒充正式主读。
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

    # 1) 只看决策文件固定资格窗口，不读任何评分文件/收益。
    forward = collect_forward_decisions(decisions_dir)
    window = main_window(list(forward), n=100)
    if not window["fixed"]:
        print(json.dumps(_pending(n_rows=window["n_forward_decisions"], n_required=100,
                                  run_requested=bool(args.run),
                                  note="最早100个前向决策尚未齐；未读任何评分/收益"),
                         ensure_ascii=False))
        return
    window_asofs = window["window_asofs"]

    # 2) 冻结闸：窗口已存在100个决策时才要求，且必须已核验；DRAFT 不得出 REPORT_ONLY。
    frozen_sha = verify_frozen_prereg(args.prereg, args.sums)

    # 3) 窗口内逐日要求对应成熟评分存在、schema/provenance 完整、sha 匹配；缺任一 PENDING。
    #    PENDING 路径只探测文件存在与元数据字段，不读取 A0/A/B/C 数值。
    rows, missing, pending_asofs = [], [], []
    for asof in window_asofs:
        path = args.evaluations / f"{asof}_h5.json"
        if not path.is_file():
            missing.append(asof)
            continue
        row = json.loads(path.read_text())
        if row.get("schema") != EVAL_SCHEMA or row.get("asof") != asof:
            raise SystemExit(f"评分 schema/asof 不完整：{path}")
        decision_path = forward[asof]
        if row.get("decision_sha256") != hashlib.sha256(decision_path.read_bytes()).hexdigest():
            raise SystemExit(f"决策 sha 与评分 provenance 不符：{decision_path}")
        src = json.loads(decision_path.read_text()).get("source")
        if not isinstance(src, dict):
            raise SystemExit(f"决策缺 source（无法核冻结 provenance）：{decision_path}")
        if src.get("prereg_sha256") != frozen_sha:
            raise SystemExit(f"决策 source.prereg_sha256 与冻结正文不一致（须P0审计）：{decision_path}")
        if src.get("protocol_sha256") != protocol_sha():
            raise SystemExit(f"决策 source.protocol_sha256 与当前 p2_protocol.py 不一致：{decision_path}")
        if not row.get("mature") or not row.get("decision_sha256"):
            pending_asofs.append(asof)
            continue
        row["kind"] = "forward"
        row["evaluation_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(row)
    if missing or pending_asofs:
        print(json.dumps(_pending(n_rows=len(window_asofs), n_required=100,
                                  n_forward_decisions=window["n_forward_decisions"],
                                  window_asof_first=window_asofs[0],
                                  window_asof_last=window_asofs[-1],
                                  n_missing_evaluations=len(missing), missing_asofs=missing,
                                  n_immature_evaluations=len(pending_asofs),
                                  pending_asofs=pending_asofs,
                                  run_requested=bool(args.run),
                                  note="最早100决策窗口内有评分缺失/未成熟；不拿更晚评分补位，不读收益"),
                         ensure_ascii=False))
        return

    result = first_readout(rows, replicates=args.replicates, seed=args.seed, run=args.run)
    if result["status"] != "READY":
        print(json.dumps(result, ensure_ascii=False))
        return
    # 窗口已固定为最早100决策；provenance只列窗口内100个评分sha。
    result["evaluation_sha256"] = {r["asof"]: r["evaluation_sha256"] for r in rows}
    result["n_input_evaluation_files"] = len(rows)
    result["n_forward_decisions"] = window["n_forward_decisions"]
    result["selection_rule"] = ("earliest 100 kind=forward decisions by asof fix the window; "
                                "all 100 corresponding mature evaluations required")
    result["prereg_sha256"] = frozen_sha
    result["protocol_sha256"] = protocol_sha()
    result["inference_sha256"] = hashlib.sha256((LAB / "code" / "p2_inference.py").read_bytes()).hexdigest()
    sha, created = write_immutable_json(args.out, result)
    print(json.dumps({"status": result["status"], "decision": result["decision"], "n": result["n"],
                      "asof_first": result["asof_first"], "asof_last": result["asof_last"],
                      "sha256": sha, "created": created, "out": str(args.out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
