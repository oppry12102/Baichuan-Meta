"""drift_check.py 回归（2027-01-02 元尺）：只读、报差异、退出码语义。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.drift_check import check


def _w(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True))


class DriftCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.snaps = root / "snapshots"
        self.src = root / "src"
        self.asof = "2027-01-04"
        snaps = self.snaps / self.asof
        live = self.src / "state"
        # 快照侧
        _w(snaps / "runs" / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"s1": 1.0, "s2": 2.0, "s3": 3.0}})
        _w(snaps / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0},
                                    "history": [{"date": self.asof, "weights": {"aa__x": 1.0}}]})
        _w(snaps / "registry.json", {"aa__x": {"present": True, "sha256": "x"}})
        _w(snaps / "mother_curve.json", [{"date": self.asof, "ret": 0.0, "bench_ret": 0.0}])
        _w(snaps / "meta.json", {"asof": self.asof, "ctx": {"sha256": "deadbeef", "size": 1}})
        # live 侧：同一天先写成一样
        _w(live / "runs" / self.asof / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"s1": 1.0, "s2": 2.0, "s3": 3.0}})
        _w(live / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0},
                                   "history": [{"date": self.asof, "weights": {"aa__x": 1.0}}]})
        _w(live / "registry.json", {"aa__x": {"present": True, "sha256": "x"}})
        _w(live / "mother_curve.json", [{"date": self.asof, "ret": 0.0, "bench_ret": 0.0}])
        _w(live / "ctx" / f"ctx_{self.asof}.json", {"asof": self.asof, "universe": []})
        # ctx sha 对齐
        import hashlib
        h = hashlib.sha256((live / "ctx" / f"ctx_{self.asof}.json").read_bytes()).hexdigest()
        _w(snaps / "meta.json", {"asof": self.asof, "ctx": {"sha256": h, "size": 1}})
        self.live = live
        self.snaps_dir = snaps

    def tearDown(self):
        self.tmp.cleanup()

    def test_identical_is_no_drift(self):
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertFalse(res["drift"])

    def test_new_live_signal_is_drift(self):
        _w(self.live / "runs" / self.asof / "bb__y.json", {"sid": "bb__y", "ok": True, "scores": {"s1": 3.0}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["snapshot_runs"]["only_in_live"], ["bb__y.json"])

    def test_score_change_and_rank_metrics(self):
        # 完全反序：快照 s1<s2<s3，live s1>s2>s3 → 秩相关 -1，只有 s1/s3 变了分
        _w(self.live / "runs" / self.asof / "aa__x.json",
           {"sid": "aa__x", "ok": True, "scores": {"s1": 3.0, "s2": 2.0, "s3": 1.0}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        c = res["snapshot_runs"]["changed"][0]
        self.assertEqual(c["sid"], "aa__x")
        self.assertEqual(c["n_stocks_moved"], 2)
        self.assertEqual(c["rank_spearman"], -1.0)
        self.assertEqual(c["top10_overlap"], 3)

    def test_weight_set_change_is_drift(self):
        _w(self.live / "weights.json", {"asof": self.asof,
                                        "weights": {"bb__y": 1.0},
                                        "history": [{"date": self.asof, "weights": {"bb__y": 1.0}}]})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["weights"]["added"], ["bb__y"])
        self.assertEqual(res["weights"]["removed"], ["aa__x"])
        self.assertFalse(res["weights"]["history_asof_same"])

    def test_registry_present_flip_is_drift(self):
        _w(self.live / "registry.json", {"aa__x": {"present": False, "sha256": "y"}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["registry"]["present_flipped"][0]["present"], [True, False])

    def test_ctx_sha_change_is_drift(self):
        _w(self.live / "ctx" / f"ctx_{self.asof}.json", {"asof": self.asof, "universe": ["x"]})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertFalse(res["ctx"]["same"])

    def test_cli_exit_code_and_no_write(self):
        _w(self.live / "runs" / self.asof / "bb__y.json", {"sid": "bb__y", "ok": True, "scores": {"s1": 3.0}})
        p = subprocess.run([sys.executable, str(LAB / "code" / "drift_check.py"), self.asof,
                            "--snapshots", str(self.snaps), "--src", str(self.src), "--no-write"],
                           cwd=LAB, text=True, capture_output=True)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("drift=YES", p.stdout)


if __name__ == "__main__":
    unittest.main()
