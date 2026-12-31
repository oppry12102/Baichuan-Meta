import math
from pathlib import Path
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))

from code.panel import (
    PanelError, average_ranks, percentile_ranks, pairwise_spearman,
    build_ranked_panel, cross_section_features, jacobi_eigenvalues,
    spectral_effective_dimension,
)
from code.risk_gate import GateConfig, GateState, decide
from code.closed_form import fit_ridge, predict_ridge, walk_forward_ridge, solve_linear_system


class RankTests(unittest.TestCase):
    def test_average_ties_and_extremes(self):
        self.assertEqual(average_ranks({"a": 2, "b": 1, "c": 2}), {"a": 2.5, "b": 1.0, "c": 2.5})
        p = percentile_ranks({"a": 2, "b": 1, "c": 2})
        self.assertEqual(p, {"a": 0.75, "b": 0.0, "c": 0.75})

    def test_pairwise_spearman_reranks_on_intersection(self):
        # b 的最高分在 a 之外；成对排名必须丢掉它后重新排名。
        a = {"x": 1, "y": 2, "z": 3}
        b = {"x": 30, "y": 10, "z": 20, "outside": 100}
        rho, n = pairwise_spearman(a, b, min_common=3)
        self.assertEqual(n, 3)
        self.assertAlmostEqual(rho, -0.5)

    def test_constant_and_empty_are_excluded_not_imputed(self):
        raw = {"empty": {}, "constant": {"a": 1, "b": 1},
               "ok": {"a": 1, "b": 2, "sh000300": 99}}
        p = build_ranked_panel(raw, asof="2027-01-04", min_names=2)
        self.assertEqual(list(p.signals), ["constant", "ok"])
        self.assertEqual({r["reason"] for r in p.excluded}, {"insufficient_valid_names"})
        self.assertEqual(p.signals["constant"].n_distinct, 1)
        self.assertNotIn("sh000300", p.signals["ok"].scores)

    def test_nonfinite_is_excluded_per_name(self):
        raw = {"s": {"a": 1, "b": 2, "c": float("nan"), "d": True}}
        p = build_ranked_panel(raw, asof="2027-01-04", min_names=2)
        self.assertEqual(p.signals["s"].n_used, 2)
        self.assertEqual(p.signals["s"].n_nonfinite, 2)

    def test_top_turnover_uses_set_symmetric_difference(self):
        def panel(scores):
            return build_ranked_panel({"s": scores}, asof="2027-01-04", top_n=2, min_names=2)
        old = panel({"a": 3, "b": 2, "c": 1, "d": 0})
        new = panel({"a": 0, "b": 1, "c": 2, "d": 3})
        f = cross_section_features(new, old, min_common=2)
        self.assertEqual(f["mean_top_turnover"], 1.0)

    def test_two_independent_signals_have_effective_dimension_two(self):
        raw = {"a": {"x": 1, "y": 2, "z": 3}, "b": {"x": 2, "y": 1, "z": 2}}
        # 用直接矩阵检验特征值工具，避免样本 n=3 的相关离散性干扰。
        s = spectral_effective_dimension([[1, 0], [0, 1]])
        self.assertAlmostEqual(s["effective_dimension_psd_clip"], 2.0)
        self.assertAlmostEqual(s["negative_eigen_mass_fraction"], 0.0)

    def test_duplicate_signals_have_effective_dimension_one(self):
        s = spectral_effective_dimension([[1, 1], [1, 1]])
        self.assertAlmostEqual(s["effective_dimension_psd_clip"], 1.0)
        self.assertAlmostEqual(s["largest_eigenvalue"], 2.0)

    def test_constant_pair_has_undefined_correlation_but_complete_subset_is_reported(self):
        # 20 个名字中 fc 全常数；其与 a 的相关未定义，a/b 两路仍给出完整子矩阵。
        raw = {
            "a": {f"n{i:02d}": i for i in range(20)},
            "b": {f"n{i:02d}": (i * i) % 17 for i in range(20)},
            "fc": {f"n{i:02d}": 1 for i in range(20)},
        }
        p = build_ranked_panel(raw, asof="2027-01-04", min_names=20)
        f = cross_section_features(p, min_common=20)
        self.assertIsNone(f["effective_dimension_psd_clip"])
        self.assertEqual(f["complete_submatrix_spectral"]["n_signals"], 2)
        self.assertEqual(f["complete_submatrix_spectral"]["removed_signals"], ["fc"])
        self.assertIsNotNone(f["complete_submatrix_spectral"]["effective_dimension_psd_clip"])

    def test_jacobi_matches_analytic_three_by_three(self):
        eig = jacobi_eigenvalues([[2, 0, 0], [0, 3, 1], [0, 1, 3]])
        for got, want in zip(eig, [4.0, 2.0, 2.0]):
            self.assertAlmostEqual(got, want, places=9)

    def test_missing_pair_does_not_get_fake_zero_spectrum(self):
        raw = {sid: {f"n{i}": (i + j) for i in range(20)} for j, sid in enumerate(["a", "b"])}
        p = build_ranked_panel(raw, asof="2027-01-04", min_names=20)
        f = cross_section_features(p, min_common=21)
        self.assertEqual(f["n_insufficient_pairs"], 1)
        self.assertIsNone(f["effective_dimension_psd_clip"])


class RiskGateTests(unittest.TestCase):
    def test_hysteresis_full_cycle_and_recovery_interrupt(self):
        cfg = GateConfig()
        s = GateState()
        # 一天高风险只预确认，第二天才降仓。
        s, d1 = decide(s, "2027-01-04", 0.8, cfg)
        self.assertEqual((s.regime, s.exposure), ("NORMAL", 1.0))
        s, d2 = decide(s, "2027-01-05", 0.8, cfg)
        self.assertEqual((s.regime, s.exposure), ("DEFENSIVE", 0.5))
        # 低风险 1/2 天不释放，第三天进入恢复仓位。
        for day in ["2027-01-06", "2027-01-07"]:
            s, _ = decide(s, day, 0.2, cfg)
            self.assertEqual(s.regime, "DEFENSIVE")
        s, _ = decide(s, "2027-01-08", 0.2, cfg)
        self.assertEqual((s.regime, s.exposure, s.recovery_age), ("RECOVERY", 0.75, 0))
        # 恢复中的高风险仍须连续确认，不能一次跳变。
        s, _ = decide(s, "2027-01-11", 0.8, cfg)
        self.assertEqual(s.regime, "RECOVERY")
        s, _ = decide(s, "2027-01-12", 0.8, cfg)
        self.assertEqual((s.regime, s.exposure), ("DEFENSIVE", 0.5))
        # 再释放，经过 5 个恢复交易日回正常。
        for day in ["2027-01-13", "2027-01-14", "2027-01-15"]:
            s, _ = decide(s, day, 0.2, cfg)
        self.assertEqual(s.regime, "RECOVERY")
        for day in ["2027-01-18", "2027-01-19", "2027-01-20", "2027-01-21"]:
            s, _ = decide(s, day, 0.5, cfg)
            self.assertEqual(s.regime, "RECOVERY")
        s, _ = decide(s, "2027-01-22", 0.5, cfg)
        self.assertEqual((s.regime, s.exposure), ("NORMAL", 1.0))

    def test_invalid_input_does_not_mutate_state(self):
        s = GateState(last_asof="2027-01-04", n_valid_decisions=3)
        new, d = decide(s, "2027-01-05", None)
        self.assertIs(new, s)
        self.assertEqual(d["action"], "HOLD_NO_DECISION")
        self.assertEqual(s.n_valid_decisions, 3)
        self.assertEqual(d["config"]["enter_defensive"], 0.65)
        self.assertEqual(len(d["config_sha256"]), 64)

    def test_duplicate_date_cannot_double_count_streak(self):
        s, _ = decide(GateState(), "2027-01-04", 0.9)
        with self.assertRaises(ValueError):
            decide(s, "2027-01-04", 0.9)

    def test_invalid_config_rejected(self):
        with self.assertRaises(ValueError):
            GateConfig(enter_defensive=0.3, exit_defensive=0.3)


class ClosedFormTests(unittest.TestCase):
    def test_ridge_zero_penalty_recovers_simple_line(self):
        model = fit_ridge([[0.0], [1.0]], [1.0, 3.0], alpha=0.0)
        self.assertAlmostEqual(predict_ridge(model, [2.0]), 5.0, places=8)
        self.assertAlmostEqual(model["intercept"], 1.0, places=8)

    def test_constant_training_feature_does_not_singularity(self):
        model = fit_ridge([[1, 0], [1, 1], [1, 2]], [2, 3, 4], alpha=1.0)
        self.assertTrue(math.isfinite(predict_ridge(model, [1, 3])))

    def test_singular_system_is_loud(self):
        with self.assertRaises(ArithmeticError):
            solve_linear_system([[1, 2], [2, 4]], [1, 2])

    def test_walk_forward_uses_only_strictly_mature_past_labels(self):
        rows = [
            {"asof": "2027-01-04", "features": [0.0], "label": 1.0, "label_asof": "2027-01-04"},
            {"asof": "2027-01-05", "features": [1.0], "label": 3.0, "label_asof": "2027-01-05"},
            {"asof": "2027-01-06", "features": [2.0], "label": 999.0, "label_asof": "2027-01-06"},
        ]
        out = walk_forward_ridge(rows, alpha=0.0, min_train=2)
        self.assertEqual([r["action"] for r in out], ["NO_DECISION", "NO_DECISION", "PREDICT"])
        self.assertEqual(out[2]["n_train"], 2)
        self.assertAlmostEqual(out[2]["prediction"], 5.0, places=8)

    def test_same_day_label_is_not_eligible(self):
        rows = [
            {"asof": "2027-01-04", "features": [0.0], "label": 1.0, "label_asof": "2027-01-05"},
            {"asof": "2027-01-05", "features": [1.0], "label": 3.0, "label_asof": "2027-01-05"},
            {"asof": "2027-01-06", "features": [2.0], "label": 5.0, "label_asof": "2027-01-06"},
        ]
        out = walk_forward_ridge(rows, alpha=0.0, min_train=1)
        self.assertEqual(out[1]["action"], "NO_DECISION")


if __name__ == "__main__":
    unittest.main(verbosity=2)
