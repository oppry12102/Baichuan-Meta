import json
from pathlib import Path
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.p1_protocol import positive_component_feature, classify_outcome, adjudicate_formal
from code.shadow_store import write_immutable_json


class P1FeatureTests(unittest.TestCase):
    def test_negative_duplicate_is_not_positive_cluster(self):
        raw = {
            "a": {f"s{i:02d}": i for i in range(30)},
            "b": {f"s{i:02d}": -i for i in range(30)},
            "c": {f"s{i:02d}": i % 11 for i in range(30)},
        }
        f = positive_component_feature(raw, asof="2027-01-04")
        self.assertEqual(f["n_components_including_singletons"], 3)
        self.assertEqual(f["component_sizes"], [1, 1, 1])
        self.assertEqual(f["n_negative_high_abs_pairs_not_merged"], 1)
        self.assertEqual(f["n_component_pairs_valid"], 3)
        self.assertIsNotNone(f["cluster_cross_mean"])

    def test_singletons_and_one_valid_pair_are_enough(self):
        raw = {
            "a": {f"s{i:02d}": i for i in range(30)},
            "b": {f"s{i:02d}": 2 * i for i in range(30)},
            "c": {f"s{i:02d}": i % 7 for i in range(30)},
        }
        f = positive_component_feature(raw, asof="2027-01-04")
        # a/b 正重复合并，c 作为单例保留；应有一个有效跨分量 pair。
        self.assertEqual(f["n_components_including_singletons"], 2)
        self.assertEqual(sorted(f["component_sizes"]), [1, 2])
        self.assertEqual(f["n_component_pairs_valid"], 1)
        self.assertIsNotNone(f["cluster_cross_mean"])

    def test_zero_cross_pairs_is_no_decision_input(self):
        raw = {"a": {f"s{i:02d}": i for i in range(30)}}
        f = positive_component_feature(raw, asof="2027-01-04")
        self.assertIsNone(f["cluster_cross_mean"])
        self.assertEqual(f["n_component_pairs_valid"], 0)

    def test_zero_variance_pair_and_signal_counts_are_distinct(self):
        raw = {
            "a": {f"s{i:02d}": i for i in range(30)},
            "b": {f"s{i:02d}": i % 13 for i in range(30)},
            "const": {f"s{i:02d}": 1 for i in range(30)},
        }
        f = positive_component_feature(raw, asof="2027-01-04")
        self.assertEqual(f["n_signal_pairs_zero_variance"], 2)
        self.assertEqual(f["n_scored_signals"], 3)


class AdjudicationTests(unittest.TestCase):
    def test_outcome_grid_is_total_and_priority_is_explicit(self):
        cases = [
            ((.2, .01, -.01, .05), "PASS_GATE_CANDIDATE_NOT_DEPLOYMENT"),
            ((.2, .01, .01, .30), "NEGATIVE_STOP"),
            ((.0, .01, -.01, .05), "INCONCLUSIVE"),
            ((.0, .30, .01, .01), "NEGATIVE_STOP"),
            ((.2, .30, .01, .01), "INCONCLUSIVE"),
            ((.07, .10, -.01, .50), "INCONCLUSIVE"),
            ((.2, .01, None, None), "INCONCLUSIVE"),
        ]
        for args, want in cases:
            self.assertEqual(classify_outcome(*args), want)

    def test_pending_does_not_return_intermediate_statistics(self):
        rows = [{"asof": f"2027-02-{i+1:02d}", "k": .5, "y": .01,
                 "label_asof": f"2027-03-{i+1:02d}"} for i in range(20)]
        out = adjudicate_formal(rows)
        self.assertEqual(out["status"], "PENDING_INSUFFICIENT")
        self.assertNotIn("M1", out)
        self.assertNotIn("M2", out)

    def test_full_formal_runs_deterministically(self):
        rows = []
        for i in range(40):
            rows.append({"asof": f"2027-{1+i//28:02d}-{1+i%28:02d}",
                         "k": i / 39, "y": (i % 9) / 100,
                         "label_asof": "2027-04-01"})
        kw = dict(null_replicates=30, bootstrap_replicates=20)
        a = adjudicate_formal(rows, **kw)
        b = adjudicate_formal(rows, **kw)
        self.assertEqual(a, b)
        self.assertIn(a["status"], {"NEGATIVE_STOP", "INCONCLUSIVE", "PASS_GATE_CANDIDATE_NOT_DEPLOYMENT"})
        self.assertIsNotNone(a["M1"]["p_upper_null"])
        self.assertEqual(a["M2"]["low_k_threshold_frozen"], .5)


class NullResolutionTests(unittest.TestCase):
    def test_exact_circular_null_can_reach_pass_where_block_aligned_cannot(self):
        from code.inference import exact_circular_shift_null, upper_tail_p, spearman
        n = 40
        k = [i / (n - 1) for i in range(n)]
        y = [v for v in k]
        r = exact_circular_shift_null(k, y, spearman)
        self.assertEqual(r["n_shift_origins"], n)
        # null 含 s=0 恒等平移（统计量=obs），再叠 +1 校正 → 可达最小 p = 2/(n+1)
        self.assertEqual(r["p_floor"], 2 / (n + 1))
        self.assertLessEqual(upper_tail_p(r), 0.05)
        rows = [{"asof": ("2027-03-%02d" % (i + 1) if i < 31 else "2027-04-%02d" % (i - 30)),
                 "k": k[i], "y": y[i], "label_asof": "2027-06-30"} for i in range(n)]
        out = adjudicate_formal(rows, null_replicates=10, bootstrap_replicates=10)
        self.assertEqual(out["M1"]["null_summary"]["n_shift_origins"], n)
        self.assertLessEqual(out["M1"]["p_upper_null"], 0.05)
        self.assertEqual(out["status"], "PASS_GATE_CANDIDATE_NOT_DEPLOYMENT")


class DegenerateFormalTests(unittest.TestCase):
    def test_constant_k_or_y_is_inconclusive_not_crash(self):
        """k 被 clip 成全 0/全 1（比如正式段 c 全在 [c_lo,c_hi] 外）→ INCONCLUSIVE，不崩。"""
        rows = [{"asof": ("2027-03-%02d" % (i + 1) if i < 31 else "2027-04-%02d" % (i - 30)),
                 "k": 1.0, "y": (i % 7) / 100.0, "label_asof": "2027-06-30"} for i in range(40)]
        out = adjudicate_formal(rows)
        self.assertEqual(out["status"], "INCONCLUSIVE")
        self.assertEqual(out["reason"], "DEGENERATE_CONSTANT_K_OR_Y")
        self.assertEqual(out["n_distinct_k"], 1)
        self.assertNotIn("M1", out)

    def test_constant_y_is_inconclusive(self):
        rows = [{"asof": ("2027-03-%02d" % (i + 1) if i < 31 else "2027-04-%02d" % (i - 30)),
                 "k": i / 39.0, "y": 0.01, "label_asof": "2027-06-30"} for i in range(40)]
        out = adjudicate_formal(rows)
        self.assertEqual(out["status"], "INCONCLUSIVE")
        self.assertEqual(out["reason"], "DEGENERATE_CONSTANT_K_OR_Y")


class ImmutableStoreTests(unittest.TestCase):
    def test_idempotent_and_tamper_refusal(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            sha, created = write_immutable_json(p, {"a": 1, "created_at_utc": "first"})
            sha2, created2 = write_immutable_json(p, {"a": 1, "created_at_utc": "second"})
            self.assertTrue(created)
            self.assertFalse(created2)
            self.assertEqual(sha, sha2)
            self.assertEqual(len((Path(d) / "SHA256SUMS").read_text().splitlines()), 1)
            p.write_text(json.dumps({"a": 2}))
            with self.assertRaises(FileExistsError):
                write_immutable_json(p, {"a": 1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
