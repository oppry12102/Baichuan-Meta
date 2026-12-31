import json
from pathlib import Path
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.mother_labels import mature_mother_label, LabelError
from code.inference import (
    spearman, block_bootstrap_spearman, circular_block_shift_null,
    upper_tail_p, lower_tail_p, low_k_mean_difference,
)


class MotherLabelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rows = [
            {"date": "2027-01-04", "ret": 0.99, "bench_ret": 0.99},  # 决策日，不得进入 y
            {"date": "2027-01-05", "ret": 0.01, "bench_ret": 0.005},
            {"date": "2027-01-06", "ret": 0.02, "bench_ret": 0.01},
            {"date": "2027-01-07", "ret": -0.01, "bench_ret": 0.00},
            {"date": "2027-01-08", "ret": 0.03, "bench_ret": 0.01},
        ]
        self.snaps = []
        for i, row in enumerate(self.rows):
            snap = self.root / row["date"]
            snap.mkdir()
            (snap / "manifest.sha256").write_text("manifest-" + row["date"])
            (snap / "mother_curve.json").write_text(json.dumps(self.rows[:i+1]))
            self.snaps.append(snap)

    def tearDown(self):
        self.tmp.cleanup()

    def test_pending_then_mature_and_exact_provenance(self):
        pending = mature_mother_label("2027-01-04", 3, self.snaps[1:3])
        self.assertFalse(pending["mature"])
        self.assertIsNone(pending["label_asof"])
        label = mature_mother_label("2027-01-04", 3, self.snaps[1:4])
        self.assertTrue(label["mature"])
        self.assertEqual(label["label_asof"], "2027-01-07")
        expected = (1.01 * 1.02 * .99) - (1.005 * 1.01 * 1.0)
        self.assertAlmostEqual(label["mother_excess_growth_difference"], expected)
        self.assertEqual(label["component_dates"], ["2027-01-05", "2027-01-06", "2027-01-07"])
        self.assertNotIn("2027-01-04", label["component_dates"])
        self.assertEqual(len(label["provenance"]), 3)
        self.assertEqual(len(label["provenance"]["2027-01-06"]["snapshot_manifest_sha256"]), 64)

    def test_mature_label_is_stable_when_more_future_snapshots_arrive(self):
        at_maturity = mature_mother_label("2027-01-04", 3, self.snaps[1:4])
        later = mature_mother_label("2027-01-04", 3, self.snaps[1:5])
        self.assertEqual(later, at_maturity)
        self.assertNotIn("2027-01-08", later["provenance"])
        self.assertEqual(set(later["provenance"]), set(later["component_dates"]))

    def test_target_snapshot_provenance_excludes_beyond_horizon_curve_rows(self):
        label = mature_mother_label("2027-01-04", 3, [self.snaps[3]])
        self.assertEqual(set(label["provenance"]), set(label["component_dates"]))
        self.assertNotIn("2027-01-08", label["provenance"])

    def test_later_target_snapshot_can_supply_intermediate_days(self):
        label = mature_mother_label("2027-01-04", 3, [self.snaps[3]])
        self.assertTrue(label["mature"])
        self.assertEqual(label["component_dates"], ["2027-01-05", "2027-01-06", "2027-01-07"])
        self.assertNotIn("2027-01-04", label["component_dates"])

    def test_missing_target_snapshot_is_rejected(self):
        with self.assertRaises(LabelError):
            mature_mother_label("2027-01-04", 3, [self.snaps[4]])

    def test_decision_day_snapshot_is_not_a_future_input(self):
        with self.assertRaises(LabelError):
            mature_mother_label("2027-01-05", 1, self.snaps[:1])

    def test_conflicting_curve_revision_is_loud(self):
        extra = self.root / "2027-01-09"
        extra.mkdir()
        (extra / "manifest.sha256").write_text("other")
        changed = list(map(dict, self.rows))
        changed[1]["ret"] = 99
        (extra / "mother_curve.json").write_text(json.dumps(changed))
        with self.assertRaises(LabelError):
            mature_mother_label("2027-01-04", 3, [self.snaps[3], extra])


class InferenceTests(unittest.TestCase):
    def test_spearman_known_perfect_and_inverse(self):
        self.assertAlmostEqual(spearman([1, 2, 3], [2, 4, 9]), 1.0)
        self.assertAlmostEqual(spearman([1, 2, 3], [9, 4, 2]), -1.0)

    def test_bootstrap_is_deterministic_and_p_is_explicitly_null(self):
        kw = dict(block_length=2, replicates=30, seed=7)
        a = block_bootstrap_spearman([1, 2, 3, 4], [2, 4, 1, 8], **kw)
        b = block_bootstrap_spearman([1, 2, 3, 4], [2, 4, 1, 8], **kw)
        self.assertEqual(a, b)
        self.assertIsNone(a["p_value"])
        self.assertEqual(a["replicates_valid"], 30)

    def test_shift_null_and_plus_one_p(self):
        result = circular_block_shift_null(
            [1, 2, 3, 4], [1, 2, 3, 4], spearman,
            block_length=2, replicates=20, seed=3,
        )
        self.assertEqual(result["observed"], 1.0)
        self.assertEqual(result["n_shift_origins"], 2)
        p = upper_tail_p(result)
        self.assertGreaterEqual(p, 1 / 21)
        self.assertLessEqual(p, 1.0)
        self.assertGreaterEqual(lower_tail_p(result), 1 / 21)

    def test_low_k_threshold_is_external_and_degenerate_group_loud(self):
        delta, nl, nh = low_k_mean_difference([0.1, 0.2, 0.8, 0.9], [-0.02, -0.01, 0.03, 0.01], 0.5)
        self.assertAlmostEqual(delta, -0.035)
        self.assertEqual((nl, nh), (2, 2))
        delta, nl, nh = low_k_mean_difference([0.1, 0.2], [1, 2], 0.5)
        self.assertIsNone(delta)
        self.assertEqual(nh, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
