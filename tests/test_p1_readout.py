"""段末读出行组装 + 第 20 有效日校准 ADDENDUM 的测试（元工 be32，2026-12-31）。"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.p1_readout import run_readout, collect_forward, frozen_prereg_sha  # noqa: E402
from code.shadow_decision import calibrate_warmup  # noqa: E402
from code import p1_daily  # noqa: E402


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _warmup_asofs(n=20):
    # 2027-01 工作日近似；测试不关心是否真实交易日
    return [f"2027-01-{i:02d}" for i in range(4, 4 + n)]


def _formal_asofs(n=40):
    return [f"2027-02-{i:02d}" for i in range(1, n + 1)]


def _write_shadow(dirpath, asof, stage, k, c, prereg_sha=None, calib_sha=None):
    decision = {"stage": stage, "mode": "identity_baseline" if stage == "warmup" else "preregistered_cluster_cross_linear_v0",
                "k": k}
    if stage == "formal_forward":
        decision["prereg_sha256"] = prereg_sha
        decision["calibration_sha256"] = calib_sha
    rec = {"asof": asof, "kind": "forward", "features": {"cluster_cross_mean": c}, "decision": decision}
    with open(os.path.join(dirpath, f"{asof}.json"), "w") as f:
        json.dump(rec, f, ensure_ascii=False)


def _make_prereg(tmp):
    p = os.path.join(tmp, "prereg.md")
    with open(p, "w") as f:
        f.write("# frozen test prereg\n")
    s = os.path.join(tmp, "SHA256SUMS")
    with open(s, "w") as f:
        f.write(f"{_sha(p)}  prereg.md\n")
    return p, s


def _make_calib(tmp, warm_asofs):
    rows = [{"asof": a, "cluster_cross_mean": i / 100.0} for i, a in enumerate(warm_asofs)]
    cal = calibrate_warmup(rows, warmup_asofs=warm_asofs)
    p = os.path.join(tmp, "p1.json")
    with open(p, "w") as f:
        json.dump(cal, f, ensure_ascii=False)
    return p, cal


class ReadoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.shadow = os.path.join(self.tmp, "shadow")
        self.labels = os.path.join(self.tmp, "mother_labels")
        self.out = os.path.join(self.tmp, "adj.json")
        os.makedirs(self.shadow); os.makedirs(self.labels)
        self.prereg, self.sums = _make_prereg(self.tmp)
        self.prereg_sha = frozen_prereg_sha(self.prereg, self.sums)
        self.warm = _warmup_asofs()
        self.calib_path, self.calib = _make_calib(self.tmp, self.warm)
        for i, a in enumerate(self.warm):
            _write_shadow(self.shadow, a, "warmup", 1.0, i / 100.0)

    def _add_formal(self, n, labels=True):
        form = _formal_asofs(n)
        for i, a in enumerate(form):
            k = ((i * 7) % 11) / 10.0
            _write_shadow(self.shadow, a, "formal_forward", k, k,
                          prereg_sha=self.prereg_sha, calib_sha=self.calib["calibration_sha256"])
            if labels:
                lab = {"asof": a, "horizon": 5, "mature": True, "label_asof": "2027-03-15",
                       "mother_excess_growth_difference": ((i * 13) % 17 - 8) / 100.0}
                with open(os.path.join(self.labels, f"{a}_h5.json"), "w") as f:
                    json.dump(lab, f)
        return form

    def test_pending_before_40_formal_and_does_not_read_labels(self):
        self._add_formal(10, labels=False)
        res = run_readout(self.shadow, self.calib_path, self.out, labels_dir=self.labels,
                          prereg_path=self.prereg, sums_path=self.sums)
        self.assertEqual(res["status"], "PENDING")
        self.assertEqual(res["n_formal_valid"], 10)

    def test_labels_missing_is_pending_not_adjudication(self):
        self._add_formal(40, labels=False)
        res = run_readout(self.shadow, self.calib_path, self.out, run=True,
                          labels_dir=self.labels, prereg_path=self.prereg, sums_path=self.sums)
        self.assertEqual(res["status"], "PENDING")
        self.assertEqual(res["n_labels_mature"], 0)
        self.assertFalse(os.path.exists(self.out))

    def test_ready_to_adjudicate_without_run_then_run_writes_immutable(self):
        self._add_formal(40, labels=True)
        res = run_readout(self.shadow, self.calib_path, self.out,
                          labels_dir=self.labels, prereg_path=self.prereg, sums_path=self.sums)
        self.assertEqual(res["status"], "READY_TO_ADJUDICATE")
        self.assertEqual(res["n_rows"], 40)
        res2 = run_readout(self.shadow, self.calib_path, self.out, run=True,
                           labels_dir=self.labels, prereg_path=self.prereg, sums_path=self.sums)
        self.assertIn(res2["status"], {"INCONCLUSIVE", "PASS_GATE_CANDIDATE_NOT_DEPLOYMENT",
                                       "NEGATIVE_STOP"})
        self.assertTrue(os.path.isfile(self.out))
        with open(self.out) as f:
            d = json.load(f)
        self.assertEqual(d["provenance"]["n_rows"], 40)
        self.assertEqual(d["provenance"]["prereg_sha256"], self.prereg_sha)
        # 幂等重跑：不重复追加 SHA256SUMS
        with open(os.path.join(self.tmp, "SHA256SUMS")) as f:
            n_before = len(f.readlines())
        res3 = run_readout(self.shadow, self.calib_path, self.out, run=True,
                           labels_dir=self.labels, prereg_path=self.prereg, sums_path=self.sums)
        self.assertFalse(res3["created"])
        with open(os.path.join(self.tmp, "SHA256SUMS")) as f:
            self.assertEqual(n_before, len(f.readlines()))

    def test_no_decision_day_is_not_a_valid_feature_day(self):
        # 在预热段插入一个 k=None 的 NO_DECISION 日 → 不算有效日，预热仍须 20 个
        _write_shadow(self.shadow, "2027-01-03", "warmup", None, None)
        info = collect_forward(self.shadow)
        self.assertEqual(len(info["warmup"]), 20)
        self.assertIn("2027-01-03", info["skipped_no_decision"])

    def test_stage_mismatch_flagged(self):
        # 一个 formal_forward 混进前 20 个有效日
        _write_shadow(self.shadow, "2027-01-02", "formal_forward", 0.5, 0.5,
                      prereg_sha=self.prereg_sha, calib_sha=self.calib["calibration_sha256"])
        res = run_readout(self.shadow, self.calib_path, self.out,
                          labels_dir=self.labels, prereg_path=self.prereg, sums_path=self.sums)
        self.assertEqual(res["status"], "STAGE_MISMATCH")

    def test_tampered_prereg_sha_refuses(self):
        p = os.path.join(self.tmp, "prereg_tampered.md")
        with open(p, "w") as f:
            f.write("tampered\n")
        with self.assertRaises(SystemExit):
            frozen_prereg_sha(p, self.sums)

    def test_wrong_calibration_sha_in_decision_is_audit_failure(self):
        form = self._add_formal(40, labels=True)
        # 改一条决策文件的 calibration sha（内容变化不被运行期写盘覆盖，仅测试读侧审计）
        path = os.path.join(self.shadow, f"{form[0]}.json")
        with open(path) as f:
            d = json.load(f)
        d["decision"]["calibration_sha256"] = "0" * 64
        with open(path, "w") as f:
            json.dump(d, f)
        res = run_readout(self.shadow, self.calib_path, self.out, run=True,
                          labels_dir=self.labels, prereg_path=self.prereg, sums_path=self.sums)
        self.assertEqual(res["status"], "AUDIT_FAILED")

    def test_cli_custom_directories_include_labels_dir(self):
        import subprocess
        self._add_formal(40, labels=False)
        # 子进程默认读仓库冻结正文；为当前临时校准生成相应的合成决策 sha。
        from code.p1_readout import frozen_prereg_sha
        real_sha = frozen_prereg_sha()
        for a in _formal_asofs(40):
            path = os.path.join(self.shadow, a + ".json")
            with open(path) as f:
                row = json.load(f)
            row["decision"]["prereg_sha256"] = real_sha
            with open(path, "w") as f:
                json.dump(row, f)
        cmd = [sys.executable, str(LAB / "code" / "p1_readout.py"),
               "--shadow-dir", self.shadow, "--calibration", self.calib_path,
               "--labels-dir", self.labels, "--out", self.out]
        proc = subprocess.run(cmd, cwd=LAB, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout)
        self.assertEqual(res["status"], "PENDING")
        self.assertEqual(res["n_labels_mature"], 0)
        self.assertFalse(os.path.exists(self.out))

    def test_missing_calibration_is_audit_failure_not_unaudited_adjudication(self):
        self._add_formal(40, labels=True)
        missing = os.path.join(self.tmp, "missing-calibration.json")
        res = run_readout(self.shadow, missing, self.out, run=True,
                          labels_dir=self.labels, prereg_path=self.prereg, sums_path=self.sums)
        self.assertEqual(res["status"], "AUDIT_FAILED")
        self.assertFalse(os.path.exists(self.out))

    def test_tampered_calibration_content_is_audit_failure(self):
        self._add_formal(40, labels=True)
        with open(self.calib_path) as f:
            calib = json.load(f)
        calib["c_lo"] = -999.0  # 保留旧 sha，必须被内容哈希审计发现
        with open(self.calib_path, "w") as f:
            json.dump(calib, f)
        res = run_readout(self.shadow, self.calib_path, self.out, run=True,
                          labels_dir=self.labels, prereg_path=self.prereg, sums_path=self.sums)
        self.assertEqual(res["status"], "AUDIT_FAILED")
        self.assertFalse(os.path.exists(self.out))


class DailyLabelCliTests(unittest.TestCase):
    def test_daily_stdout_reports_maturity_without_exposing_y(self):
        tmp = tempfile.mkdtemp()
        snapshots = os.path.join(tmp, "snapshots")
        decision = os.path.join(snapshots, "2027-01-04")
        future = os.path.join(snapshots, "2027-01-05")
        os.makedirs(decision)
        os.makedirs(future)
        out = os.path.join(tmp, "labels")
        row = {"asof": "2027-01-04", "horizon": 5, "mature": True,
               "label_asof": "2027-01-11", "mother_excess_growth_difference": 0.123456789}
        args = types.SimpleNamespace(asofs=["2027-01-04"], h=5, snapshots=snapshots, out=out)
        import contextlib
        import io
        stdout = io.StringIO()
        with mock.patch.object(p1_daily, "verify", return_value=(True, "ok")), \
             mock.patch.object(p1_daily, "mature_mother_label", return_value=row), \
             contextlib.redirect_stdout(stdout):
            p1_daily.labels(args)
        text = stdout.getvalue()
        self.assertIn("mature= True", text)
        self.assertNotIn("y=", text)
        self.assertNotIn("0.123456789", text)
        with open(os.path.join(out, "2027-01-04_h5.json")) as f:
            saved = json.load(f)
        self.assertEqual(saved["mother_excess_growth_difference"], 0.123456789)


class WarmupMissingFeatureConsistencyTests(unittest.TestCase):
    """warmup 日 c=None 时，写入器写 NO_DECISION(k=None)；p1_day 与 p1_readout 计数必须一致。"""

    def test_missing_feature_warmup_day_excluded_by_both_counters(self):
        from code.shadow_decision import identity_decision
        from code.p1_day import valid_forward_asofs
        tmp = tempfile.mkdtemp()
        shadow = os.path.join(tmp, "shadow")
        os.makedirs(shadow)
        asofs = _warmup_asofs()
        missing = asofs[5]
        for i, a in enumerate(asofs):
            c = None if a == missing else 0.05 + i * 0.01
            d = identity_decision(["s1", "s2"], stage="warmup", observed_feature=c)
            rec = {"asof": a, "kind": "forward",
                   "features": {"cluster_cross_mean": c}, "decision": d}
            with open(os.path.join(shadow, f"{a}.json"), "w") as f:
                json.dump(rec, f)
        with open(os.path.join(shadow, f"{missing}.json")) as f:
            self.assertEqual(json.load(f)["decision"]["mode"], "NO_DECISION")
        self.assertEqual(len(valid_forward_asofs(shadow)), 19)
        info = collect_forward(shadow)
        self.assertEqual(info["n_valid"], 19)
        self.assertEqual(info["skipped_no_decision"], [missing])


class CalibrateAddendumTests(unittest.TestCase):
    def test_calibrate_writes_addendum_and_ignores_no_decision_days(self):
        tmp = tempfile.mkdtemp()
        shadow = os.path.join(tmp, "shadow")
        os.makedirs(shadow)
        for i, a in enumerate(_warmup_asofs()):
            _write_shadow(shadow, a, "warmup", 1.0, (i - 10) / 100.0)
        _write_shadow(shadow, "2027-01-03", "warmup", None, None)  # NO_DECISION，不算有效日
        out = os.path.join(tmp, "calibration", "p1.json")
        args = types.SimpleNamespace(shadow_dir=shadow, out=out)
        p1_daily.calibrate(args)
        self.assertTrue(os.path.isfile(out))
        add = os.path.join(tmp, "calibration", "p1-ADDENDUM.md")
        self.assertTrue(os.path.isfile(add))
        with open(add, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("label_access=none", text)
        self.assertIn("2027-01-04", text)
        with open(out) as f:
            d = json.load(f)
        self.assertEqual(d["n_warmup"], 20)
        self.assertLess(d["c_lo"], d["c_hi"])

    def test_constant_warmup_writes_explicit_terminal_and_readout_refuses_to_continue(self):
        tmp = tempfile.mkdtemp()
        shadow = os.path.join(tmp, "shadow")
        os.makedirs(shadow)
        for a in _warmup_asofs():
            _write_shadow(shadow, a, "warmup", 1.0, 0.1)
        out = os.path.join(tmp, "calibration", "p1.json")
        with self.assertRaises(SystemExit) as ctx:
            p1_daily.calibrate(types.SimpleNamespace(shadow_dir=shadow, out=out))
        self.assertEqual(ctx.exception.code, 2)
        terminal = os.path.join(tmp, "calibration", "p1-insufficient.json")
        self.assertTrue(os.path.isfile(terminal))
        self.assertFalse(os.path.exists(out))
        prereg, sums = _make_prereg(tmp)
        res = run_readout(shadow, out, os.path.join(tmp, "adj.json"),
                          prereg_path=prereg, sums_path=sums)
        self.assertEqual(res["status"], "PENDING_INSUFFICIENT")
        self.assertEqual(res["reason"], "INSUFFICIENT_DEGENERATE_WARMUP")

    def test_calibrate_pending_when_fewer_than_20_valid(self):
        tmp = tempfile.mkdtemp()
        shadow = os.path.join(tmp, "shadow")
        os.makedirs(shadow)
        for i, a in enumerate(_warmup_asofs()[:19]):
            _write_shadow(shadow, a, "warmup", 1.0, i / 100.0)
        out = os.path.join(tmp, "calibration", "p1.json")
        p1_daily.calibrate(types.SimpleNamespace(shadow_dir=shadow, out=out))
        self.assertFalse(os.path.exists(out))
        self.assertFalse(os.path.exists(os.path.join(tmp, "calibration", "p1-ADDENDUM.md")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
