import copy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.p2_protocol import a_decision, evaluate_oracles
from code.p2_day import decision_asofs


def scores_and_labels():
    # 40 只股票；s1/s2 排名完全相同 => 正相关团簇；s3 独立；s4 整路常数保留。
    scores = {
        "s1": {f"stock{i:02d}": float(i) for i in range(40)},
        "s2": {f"stock{i:02d}": float(i) * 2.0 for i in range(40)},
        "s3": {f"stock{i:02d}": float((i * 17) % 40) for i in range(40)},
        "s4": {f"stock{i:02d}": 1.0 for i in range(40)},
    }
    labels = {f"stock{i:02d}": {"ret": (i - 20) / 100.0, "ex": (i - 20) / 100.0}
              for i in range(40)}
    return scores, labels


class P2ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.scores, labels = scores_and_labels()
        self.label = {"asof": "2027-01-04", "h": 5, "mature": True,
                      "target_date": "2027-01-11", "labels": labels}
        self.decision = a_decision(self.scores, asof="2027-01-04")

    def test_a_is_point_in_time_and_cluster_equal(self):
        self.assertFalse(self.decision["source"]["labels_accessed"])
        self.assertEqual(self.decision["A"]["components"], [["s1", "s2"], ["s3"], ["s4"]])
        for weights in (self.decision["A0"]["signal_weights"], self.decision["A"]["signal_weights"]):
            self.assertAlmostEqual(math.fsum(weights.values()), 1.0, places=14)
        self.assertAlmostEqual(self.decision["A0"]["signal_weights"]["s1"], .25)
        self.assertAlmostEqual(self.decision["A"]["signal_weights"]["s1"], 1 / 6)
        self.assertAlmostEqual(self.decision["A"]["signal_weights"]["s3"], 1 / 3)
        self.assertEqual(len(self.decision["signal_top"]["s1"]), 20)

    def test_nested_ceilings_and_same_return_coordinate(self):
        out = evaluate_oracles(self.decision, raw_scores=self.scores, label=self.label)
        self.assertLessEqual(out["A0"]["ex_return"], out["B"]["ex_return"] + 1e-15)
        self.assertLessEqual(out["A"]["ex_return"], out["B"]["ex_return"] + 1e-15)
        self.assertLessEqual(out["B"]["ex_return"], out["C"]["ex_return"] + 1e-15)
        self.assertGreaterEqual(out["B_minus_A0"], -1e-15)
        self.assertGreaterEqual(out["B_minus_A"], -1e-15)
        self.assertGreaterEqual(out["C_minus_B"], -1e-15)
        self.assertTrue(out["oracle_hindsight"])
        # 最好单路信号不可能差于全体等权；C 至少应覆盖这一上界。
        self.assertGreaterEqual(out["C"]["ex_return"], out["A0"]["ex_return"])

    def test_evaluation_rejects_future_asof_and_label_mismatch(self):
        bad = copy.deepcopy(self.label)
        bad["mature"] = False
        with self.assertRaises(ValueError):
            evaluate_oracles(self.decision, raw_scores=self.scores, label=bad)
        bad = copy.deepcopy(self.label)
        bad["asof"] = "2027-01-05"
        with self.assertRaises(ValueError):
            evaluate_oracles(self.decision, raw_scores=self.scores, label=bad)

    def test_evaluation_rejects_changed_scores_or_frozen_top(self):
        changed = copy.deepcopy(self.scores)
        changed["s1"]["stock00"] = 1000.0
        with self.assertRaises(ValueError):
            evaluate_oracles(self.decision, raw_scores=changed, label=self.label)
        bad_decision = copy.deepcopy(self.decision)
        bad_decision["signal_top"]["s1"] = ["stock00"]
        with self.assertRaises(ValueError):
            evaluate_oracles(bad_decision, raw_scores=self.scores, label=self.label)

    def test_missing_label_is_not_zero_return(self):
        bad = copy.deepcopy(self.label)
        del bad["labels"]["stock39"]
        with self.assertRaises(ValueError):
            evaluate_oracles(self.decision, raw_scores=self.scores, label=bad)

    def test_c_includes_b_even_if_all_top_k_candidates_are_worse(self):
        # 全部股票同收益时 C=B；不允许因并列选择/浮点误差破坏嵌套。
        label = copy.deepcopy(self.label)
        for row in label["labels"].values():
            row["ex"] = row["ret"] = 0.01
        out = evaluate_oracles(self.decision, raw_scores=self.scores, label=label)
        self.assertAlmostEqual(out["C_minus_B"], 0.0, places=14)
        self.assertAlmostEqual(out["A0"]["ex_return"], 0.01, places=14)

    def test_decision_listing_excludes_diagnostics(self):
        with tempfile.TemporaryDirectory() as d:
            for kind, day in (("forward", "2027-01-04"), ("dry_run", "2026-12-31")):
                row = dict(self.decision, kind=kind, asof=day)
                Path(d, day + ".json").write_text(json.dumps(row))
            self.assertEqual(decision_asofs(Path(d)), ["2027-01-04"])

    def test_skip_guard_path_is_resolved_before_prefix_check(self):
        import subprocess
        proc = subprocess.run([sys.executable, str(LAB / "code" / "p2_day.py"), "2027-01-04",
                               "--skip-guard", "--root", "/tmp/../data/p2-escape-test",
                               "--snapshots", "/tmp/no-such-snapshots"], cwd=LAB,
                              text=True, capture_output=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--skip-guard", proc.stderr)
        self.assertNotIn("decision", proc.stdout)

    def test_forward_day_refuses_unfrozen_prereg_and_writes_nothing(self):
        """未冻结时非 diagnostic 不得写 kind=forward 正式样本（be32#498）。"""
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "p2"
            # 显式构造未冻结夹具；不能使用仓库默认 prereg（冻结落地后默认路径合法）。
            prereg = Path(tmp) / "prereg" / "synthetic-DRAFT.md"
            prereg.parent.mkdir()
            prereg.write_text("# synthetic unfrozen P2 prereg\n", encoding="utf-8")
            sums = prereg.parent / "SHA256SUMS"
            sums.write_text("", encoding="utf-8")
            proc = subprocess.run([sys.executable, str(LAB / "code" / "p2_day.py"), "2027-01-04",
                                   "--skip-guard", "--root", str(root),
                                   "--snapshots", str(Path(tmp) / "snap"),
                                   "--prereg", str(prereg), "--sums", str(sums)],
                                  cwd=LAB, text=True, capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("冻结", proc.stderr)
            self.assertNotIn("[decision]", proc.stdout)
            self.assertFalse((root / "decisions").exists())





from code.p2_inference import block_bootstrap_mean, first_readout, nonoverlapping_strata


def synthetic_evaluation_rows(n=100):
    rows = []
    for i in range(n):
        a0 = ((i * 37) % 21 - 10) / 1000.0
        a = a0 + (0.002 if i % 5 in (0, 1) else -0.001)
        b = max(a0, a)
        c = b + 0.003
        rows.append({"asof": f"2027-{1 + i // 28:02d}-{1 + i % 28:02d}", "kind": "forward",
                     "mature": True, "horizon": 5, "target_date": "synthetic",
                     "A0": {"ex_return": a0}, "A": {"ex_return": a},
                     "B": {"ex_return": b}, "C": {"ex_return": c}})
    return rows


class P2InferenceTests(unittest.TestCase):
    def test_first_readout_gate_does_not_need_values(self):
        rows = synthetic_evaluation_rows(99)
        out = first_readout(rows, run=True)
        self.assertEqual(out["status"], "PENDING")
        self.assertNotIn("arms", out)
        # 满100文件但未显式run，收益对象甚至可以是会爆炸的Mapping；闸门不得读取它。
        rows = synthetic_evaluation_rows()
        for row in rows:
            for arm in ("A0", "A", "B", "C"):
                row[arm] = ExplodingMapping()
        out = first_readout(rows, run=False)
        self.assertEqual(out["status"], "PENDING")
        self.assertNotIn("arms", out)

    def test_pending_does_not_treat_missing_return_as_zero(self):
        rows = synthetic_evaluation_rows()
        rows[-1]["A"]["ex_return"] = None
        out = first_readout(rows, run=True)
        self.assertEqual(out["status"], "PENDING")
        self.assertNotIn("arms", out)
        # 第101行asof与首行重复，重复坐标仍须拒绝。
        with self.assertRaises(ValueError):
            first_readout(rows + synthetic_evaluation_rows(1), run=True)

    def test_report_only_exactly_100_and_five_strata(self):
        out = first_readout(synthetic_evaluation_rows(), replicates=101, seed=7, run=True)
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["decision"], "REPORT_ONLY_NO_PASS_FAIL")
        self.assertNotIn("PASS", out)
        self.assertEqual(out["n"], 100)
        self.assertEqual([s["n"] for s in out["nonoverlapping_strata"]], [20] * 5)
        self.assertTrue(all(not s["independent_claim"] for s in out["nonoverlapping_strata"]))
        self.assertEqual(out["primary_interval"]["replicates"], 101)
        self.assertIsNone(out["primary_interval"]["p_value"])
        self.assertNotIn("circular_shift_sensitivity", out)
        self.assertEqual(out["paired_gaps"]["A_minus_A0"]["n"], 100)
        self.assertGreaterEqual(out["paired_gaps"]["C_minus_B"]["min"], 0)

    def test_missing_kind_is_not_defaulted_to_forward(self):
        from code.p2_inference import ordered_rows
        rows = synthetic_evaluation_rows()
        del rows[0]["kind"]
        # 缺 kind 不得默认当作 forward：函数级直接拒绝；first_readout 更早判 PENDING。
        with self.assertRaises(ValueError):
            ordered_rows(rows)
        out = first_readout(rows, run=True)
        self.assertEqual(out["status"], "PENDING")
        self.assertNotIn("arms", out)

    def test_main_window_uses_earliest_decisions_not_evaluations(self):
        from code.p2_inference import main_window
        self.assertEqual(main_window(["2027-01-03", "2027-01-02"])["fixed"], False)
        w = main_window([f"2027-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(101)])
        self.assertTrue(w["fixed"])
        self.assertEqual(w["window_asofs"][0], "2027-01-01")
        self.assertEqual(len(w["window_asofs"]), 100)
        self.assertEqual(w["n_extra_decisions"], 1)
        with self.assertRaises(ValueError):
            main_window(["2027-01-01", "2027-01-01"])

    def test_nested_audit_rejects_forged_ceiling(self):
        rows = synthetic_evaluation_rows()
        rows[0]["C"]["ex_return"] = rows[0]["B"]["ex_return"] - 0.1
        with self.assertRaises(ValueError):
            first_readout(rows, run=True)

    def test_bootstrap_is_paired_and_reproducible(self):
        values = [(-1) ** i * i / 100 for i in range(20)]
        a = block_bootstrap_mean(values, replicates=99, seed=5)
        b = block_bootstrap_mean(values, replicates=99, seed=5)
        self.assertEqual(a, b)
        self.assertIsNone(a["p_value"])
        self.assertEqual(a["block_length"], 5)
        # 常数配对差的每个复本应仍是同值；不能因分别抽样A/A0而制造伪波动。
        constant = block_bootstrap_mean([0.01] * 20, replicates=99, seed=5)
        self.assertAlmostEqual(constant["percentile_ci_95"][0], .01)
        self.assertAlmostEqual(constant["percentile_ci_95"][1], .01)

    def test_after_100_uses_earliest_window_not_latest_or_best(self):
        rows = synthetic_evaluation_rows(100)
        later = {"asof": "2099-01-01", "kind": "forward", "mature": True, "horizon": 5,
                 "A0": {"ex_return": 0.0}, "A": {"ex_return": 100.0},
                 "B": {"ex_return": 100.0}, "C": {"ex_return": 101.0}}
        out = first_readout(rows + [later], replicates=11, run=True)
        self.assertEqual(out["n"], 100)
        self.assertLess(out["asof_last"], "2099-01-01")
        self.assertLess(out["paired_gaps"]["A_minus_A0"]["max"], 1.0)


class ExplodingMapping(dict):
    def get(self, *args, **kwargs):
        raise AssertionError("PENDING gate accessed returns before --run")

class P2ReadoutCliTests(unittest.TestCase):
    """CLI 合成夹具：临时 prereg/SHA256SUMS 模拟「已冻结正文」，不碰仓库真实 prereg。"""

    def _make_cli_fixture(self, root, n=100, *, prereg_name="20270104-p2-ceiling-decomposition.md"):
        import hashlib
        root = Path(root)
        decisions = root / "decisions"
        evaluations = root / "evaluations"
        prereg_dir = root / "prereg"
        decisions.mkdir(parents=True, exist_ok=True)
        evaluations.mkdir(exist_ok=True)
        prereg_dir.mkdir(exist_ok=True)
        prereg = prereg_dir / prereg_name
        if not prereg.exists():
            prereg.write_text("# synthetic frozen P2 prereg for tests\n")
        sums = prereg_dir / "SHA256SUMS"
        body = hashlib.sha256(prereg.read_bytes()).hexdigest()
        sums.write_text(f"{body}  {prereg.name}\n")
        psha = hashlib.sha256((LAB / "code" / "p2_protocol.py").read_bytes()).hexdigest()
        for row in synthetic_evaluation_rows(n):
            asof = row["asof"]
            decision_path = decisions / f"{asof}.json"
            decision = {"asof": asof, "kind": "forward", "status": "DECISION",
                        "schema": "p2-cluster-routing-v1",
                        "source": {"prereg_sha256": body, "protocol_sha256": psha}}
            decision_path.write_text(json.dumps(decision, sort_keys=True))
            row = copy.deepcopy(row)
            row.update({"schema": "p2-cluster-routing-v1-evaluation", "asof": asof,
                        "decision_sha256": hashlib.sha256(decision_path.read_bytes()).hexdigest()})
            (evaluations / f"{asof}_h5.json").write_text(json.dumps(row, sort_keys=True))
        return evaluations, prereg, sums

    def _run(self, evaluations, prereg, sums, out, *extra):
        import subprocess
        return subprocess.run([sys.executable, str(LAB / "code" / "p2_readout.py"),
                               "--evaluations", str(evaluations), "--prereg", str(prereg),
                               "--sums", str(sums), "--out", str(out), *extra],
                              cwd=LAB, text=True, capture_output=True)

    def test_cli_pending_does_not_write_and_ready_provenance_is_not_null(self):
        with tempfile.TemporaryDirectory() as tmp:
            evaluations, prereg, sums = self._make_cli_fixture(Path(tmp) / "p2", 99)
            out = Path(tmp) / "first-readout.json"
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "PENDING")
            self.assertFalse(out.exists())

            # 增加一个决策/评分，满100后只允许冻结B/seed；输出sha不得为null且恰为文件字节sha。
            evaluations, prereg, sums = self._make_cli_fixture(Path(tmp) / "p2", 100)
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["created"], True)
            record = json.loads(out.read_text())
            self.assertEqual(record["decision"], "REPORT_ONLY_NO_PASS_FAIL")
            self.assertEqual(len(record["evaluation_sha256"]), 100)
            import hashlib
            for path in evaluations.glob("*_h5.json"):
                asof = path.name[:-8]
                self.assertEqual(record["evaluation_sha256"][asof],
                                 hashlib.sha256(path.read_bytes()).hexdigest())
            proc2 = self._run(evaluations, prereg, sums, out, "--run")
            summary2 = json.loads(proc2.stdout)
            self.assertEqual(summary2["created"], False)
            self.assertEqual(summary2["already_finalized"], True)
            first_bytes = out.read_bytes()
            proc3 = self._run(evaluations, prereg, sums, out, "--run")
            self.assertEqual(proc3.returncode, 0, proc3.stderr)
            self.assertEqual(out.read_bytes(), first_bytes)

    def test_cli_rejects_changed_decision_unfrozen_seed_and_unfrozen_prereg(self):
        with tempfile.TemporaryDirectory() as tmp:
            evaluations, prereg, sums = self._make_cli_fixture(Path(tmp) / "p2", 100)
            out = Path(tmp) / "first-readout.json"
            proc = self._run(evaluations, prereg, sums, out, "--run", "--replicates", "101")
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(out.exists())
            # 决策字节被改 → sha 不符，拒绝。
            decision = next((evaluations.parent / "decisions").glob("*.json"))
            decision.write_text(decision.read_text() + "\n")
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("sha", proc.stderr)
            self.assertFalse(out.exists())
            # 未冻结正文（未列入 SHA256SUMS / sha 不匹配）→ 不得 READY、不得写盘。
            evaluations, prereg, sums = self._make_cli_fixture(Path(tmp) / "p2b", 100)
            sums.write_text("")
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("冻结", proc.stderr)
            self.assertFalse(out.exists())
            sums.write_text("0" * 64 + f"  {prereg.name}\n")
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(out.exists())

    def test_cli_window_is_earliest_100_forward_decisions_not_available_evaluations(self):
        """be32#481/b823#501 P0：第1日决策无评分、第2..101有100个成熟评分 → 必须 PENDING。"""
        with tempfile.TemporaryDirectory() as tmp:
            evaluations, prereg, sums = self._make_cli_fixture(Path(tmp) / "p2", 101)
            out = Path(tmp) / "first-readout.json"
            first = "2027-01-01"
            (evaluations / f"{first}_h5.json").unlink()
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            status = json.loads(proc.stdout)
            self.assertEqual(status["status"], "PENDING")
            self.assertIn(first, status["missing_asofs"])
            self.assertEqual(status["n_missing_evaluations"], 1)
            self.assertFalse(out.exists())
            # 未成熟（mature=False）也不能被第101个评分补位。
            row = json.loads((evaluations / "2027-01-02_h5.json").read_text())
            row["mature"] = False
            (evaluations / "2027-01-02_h5.json").write_text(json.dumps(row, sort_keys=True))
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertEqual(json.loads(proc.stdout)["status"], "PENDING")
            self.assertFalse(out.exists())

    def test_cli_decision_provenance_and_protocol_version_must_match_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            evaluations, prereg, sums = self._make_cli_fixture(Path(tmp) / "p2", 100)
            out = Path(tmp) / "first-readout.json"
            decisions = evaluations.parent / "decisions"
            path = sorted(decisions.glob("*.json"))[0]
            orig = path.read_text()
            bad = json.loads(orig)
            bad["source"]["prereg_sha256"] = "f" * 64
            path.write_text(json.dumps(bad, sort_keys=True))
            row = json.loads((evaluations / f"{path.stem}_h5.json").read_text())
            row["decision_sha256"] = __import__("hashlib").sha256(path.read_bytes()).hexdigest()
            (evaluations / f"{path.stem}_h5.json").write_text(json.dumps(row, sort_keys=True))
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("prereg_sha256", proc.stderr)
            self.assertFalse(out.exists())
            bad["source"]["prereg_sha256"] = json.loads(orig)["source"]["prereg_sha256"]
            bad["source"]["protocol_sha256"] = "e" * 64
            path.write_text(json.dumps(bad, sort_keys=True))
            row["decision_sha256"] = __import__("hashlib").sha256(path.read_bytes()).hexdigest()
            (evaluations / f"{path.stem}_h5.json").write_text(json.dumps(row, sort_keys=True))
            proc = self._run(evaluations, prereg, sums, out, "--run")
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("protocol_sha256", proc.stderr)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
