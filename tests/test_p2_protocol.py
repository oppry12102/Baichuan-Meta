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


if __name__ == "__main__":
    unittest.main()
