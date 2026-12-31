import math
from pathlib import Path
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.shadow_decision import (
    identity_decision, quantile_type7, calibrate_warmup, frozen_cluster_cross_decision,
)


class ShadowDecisionTests(unittest.TestCase):
    def setUp(self):
        self.asofs = [f"2027-01-{i:02d}" for i in range(1, 21)]
        self.rows = [{"asof": a, "cluster_cross_mean": float(i), "label": 999} for i, a in enumerate(self.asofs)]
        self.cal = calibrate_warmup(self.rows, warmup_asofs=self.asofs)
        self.prereg_sha = "a" * 64

    def test_identity_weights_and_warmup_not_gate(self):
        d = identity_decision(["b", "a"], stage="warmup", observed_feature=0.2)
        self.assertEqual(d["k"], 1.0)
        self.assertAlmostEqual(sum(d["signal_weights"].values()), 1.0)
        self.assertEqual(d["mode"], "identity_baseline")
        self.assertEqual(d["calibration_status"], "pending_warmup_20_valid_days")

    def test_warmup_missing_feature_is_no_decision_not_full_position(self):
        # 预注册 §3 第 6 条：零个有效分量对 → c_t=None → NO_DECISION，不得自动满仓/降仓；
        # §2 表：缺失特征的快照日不算有效特征日（p1_day 与 p1_readout 计数口径必须一致）。
        d = identity_decision(["b", "a"], stage="warmup", observed_feature=None)
        self.assertEqual(d["mode"], "NO_DECISION")
        self.assertIsNone(d["k"])
        self.assertIsNone(d["signal_weights"])
        self.assertEqual(d["stage"], "warmup")
        nan = identity_decision(["b", "a"], stage="warmup", observed_feature=float("nan"))
        self.assertEqual(nan["mode"], "NO_DECISION")
        self.assertIsNone(nan["k"])

    def test_dry_run_stays_identity_even_without_feature(self):
        # dry_run 只做格式演练、不进预热校准或正式段：保持恒等输出，不被当作有效日（stage=dry_run 被过滤）
        d = identity_decision(["b", "a"], stage="dry_run", observed_feature=None)
        self.assertEqual(d["mode"], "identity_baseline")
        self.assertEqual(d["k"], 1.0)

    def test_type7_quantiles(self):
        self.assertAlmostEqual(quantile_type7(list(range(20)), 0.2), 3.8)
        self.assertAlmostEqual(quantile_type7(list(range(20)), 0.8), 15.2)
        self.assertAlmostEqual(self.cal["c_lo"], 3.8)
        self.assertAlmostEqual(self.cal["c_hi"], 15.2)

    def test_linear_gate_clips_and_hashes(self):
        low = frozen_cluster_cross_decision(["a"], {"cluster_cross_mean": 0.0}, self.cal, prereg_sha256=self.prereg_sha)
        high = frozen_cluster_cross_decision(["a"], {"cluster_cross_mean": 20.0}, self.cal, prereg_sha256=self.prereg_sha)
        mid = frozen_cluster_cross_decision(["a"], {"cluster_cross_mean": 9.5}, self.cal, prereg_sha256=self.prereg_sha)
        self.assertEqual((low["k"], high["k"]), (0.0, 1.0))
        self.assertAlmostEqual(mid["k"], 0.5)
        self.assertEqual(mid["calibration_sha256"], self.cal["calibration_sha256"])
        self.assertEqual(mid["prereg_sha256"], self.prereg_sha)

    def test_missing_feature_is_no_decision_not_zero(self):
        d = frozen_cluster_cross_decision(["a"], {}, self.cal, prereg_sha256=self.prereg_sha)
        self.assertEqual(d["mode"], "NO_DECISION")
        self.assertIsNone(d["k"])

    def test_formal_requires_prereg_and_valid_calibration(self):
        with self.assertRaises(ValueError):
            frozen_cluster_cross_decision(["a"], {"cluster_cross_mean": 1}, self.cal, prereg_sha256="")
        broken = dict(self.cal)
        broken["c_lo"] = -100
        with self.assertRaises(ValueError):
            frozen_cluster_cross_decision(["a"], {"cluster_cross_mean": 1}, broken, prereg_sha256=self.prereg_sha)

    def test_constant_warmup_feature_does_not_get_emergency_threshold(self):
        rows = [{"asof": a, "cluster_cross_mean": 0.2} for a in self.asofs]
        with self.assertRaises(ValueError):
            calibrate_warmup(rows, warmup_asofs=self.asofs)

    def test_warmup_asof_coverage_is_exact(self):
        with self.assertRaises(ValueError):
            calibrate_warmup(self.rows[:-1], warmup_asofs=self.asofs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
