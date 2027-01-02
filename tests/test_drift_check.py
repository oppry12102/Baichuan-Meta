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

    def test_code_sha_change_without_present_flip_is_drift(self):
        """5c41 指出的盲区：present 未翻转、signal.py sha 变了 → 旧版完全漏检。"""
        _w(self.live / "registry.json", {"aa__x": {"present": True, "sha256": "y"}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        g = res["registry"]
        self.assertEqual(g["present_flipped"], [])
        self.assertEqual(g["n_code_sha_changed"], 1)
        self.assertEqual(g["code_sha_changed"][0]["sid"], "aa__x")
        # 当日 runs 分数逐只相同 → 报「代码换了但分数没变」
        self.assertEqual(g["code_sha_changed"][0]["scores_changed"], 0)
        self.assertEqual(g["n_code_sha_changed_scores_moved"], 0)

    def test_code_sha_change_with_moved_scores_is_flagged(self):
        _w(self.live / "registry.json", {"aa__x": {"present": True, "sha256": "y"}})
        _w(self.live / "runs" / self.asof / "aa__x.json",
           {"sid": "aa__x", "ok": True, "scores": {"s1": 1.5, "s2": 2.0, "s3": 3.0}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        g = res["registry"]
        self.assertEqual(g["n_code_sha_changed"], 1)
        self.assertEqual(g["code_sha_changed"][0]["scores_changed"], 1)
        self.assertEqual(g["n_code_sha_changed_scores_moved"], 1)

    def test_summarise_prints_code_sha_section(self):
        from code.drift_check import summarise
        _w(self.live / "registry.json", {"aa__x": {"present": True, "sha256": "y"}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        txt = summarise(res)
        self.assertIn("code_sha_changed", txt)
        self.assertIn("aa__x", txt)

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


class BarEventsTests(unittest.TestCase):
    """2027-01-02 a94c mail#783 口径：按 at 时间戳筛，同值换源不算漂移，只认净 close 变化。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.snaps = root / "snapshots"
        self.src = root / "src"
        self.asof = "2027-01-04"
        snaps = self.snaps / self.asof
        live = self.src / "state"
        _w(snaps / "runs" / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"s1": 1.0, "s2": 2.0, "s3": 3.0}})
        _w(snaps / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0}, "history": []})
        _w(snaps / "registry.json", {"aa__x": {"present": True, "sha256": "x"}})
        _w(snaps / "mother_curve.json", [{"date": self.asof, "ret": 0.0}])
        import hashlib
        live_ctx = live / "ctx" / f"ctx_{self.asof}.json"
        live_ctx.parent.mkdir(parents=True, exist_ok=True)
        live_ctx.write_text("{}")
        h = hashlib.sha256(live_ctx.read_bytes()).hexdigest()
        _w(snaps / "meta.json", {"asof": self.asof, "created_at_utc": "2027-01-04T14:20:00Z",
                                 "ctx": {"sha256": h, "size": 2}})
        _w(live / "runs" / self.asof / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"s1": 1.0, "s2": 2.0, "s3": 3.0}})
        _w(live / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0}, "history": []})
        _w(live / "registry.json", {"aa__x": {"present": True, "sha256": "x"}})
        _w(live / "mother_curve.json", [{"date": self.asof, "ret": 0.0}])
        self.events_path = live / "bar_source_events.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _events(self, rows):
        with open(self.events_path, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

    def test_same_value_source_upgrade_is_not_drift(self):
        # 快照后（+08:00 03:00 = 前一日 19:00Z）同值换源：close 一样 → 不算漂移
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_upgrade", "reason": "tail_day_source_preferred_upgrade",
                       "previous_close": 10.0, "close": 10.0}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        be = res["bar_events"]
        self.assertEqual(be["n_events_after_snapshot"], 1)
        self.assertEqual(be["n_net_close_changed_relevant"], 0)
        self.assertFalse(res["drift"])

    def test_event_before_snapshot_cut_is_ignored(self):
        # at 早于快照 created_at（按时间戳筛，不按行序）
        self._events([{"at": "2027-01-04T10:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_change", "previous_close": 10.0, "close": 11.0}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_events_after_snapshot"], 0)
        self.assertFalse(res["drift"])

    def test_net_close_change_on_asof_day_is_drift(self):
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_change", "previous_close": 10.0, "close": 10.1}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["bar_events"]["n_net_close_changed_relevant"], 1)
        self.assertAlmostEqual(res["bar_events"]["max_abs_rel_relevant"], 0.01, places=9)

    def test_round_trip_change_is_not_net_change(self):
        self._events([
            {"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "source_change", "previous_close": 10.0, "close": 10.1},
            {"at": "2027-01-05T04:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "source_change", "previous_close": 10.1, "close": 10.0},
        ])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_net_close_changed"], 0)
        self.assertFalse(res["drift"])

    def test_history_day_change_not_relevant(self):
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": "2019-01-02", "symbol": "s1",
                       "kind": "source_change", "previous_close": 10.0, "close": 10.5}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_net_close_changed"], 1)
        self.assertEqual(res["bar_events"]["n_net_close_changed_relevant"], 0)
        self.assertFalse(res["drift"])


if __name__ == "__main__":
    unittest.main()
