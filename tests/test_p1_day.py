import sys
from pathlib import Path
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.p1_day import decide_stage, valid_forward_asofs, status_guard
import datetime
import tempfile
import json


class P1DayTests(unittest.TestCase):
    def test_stage_progression(self):
        self.assertEqual(decide_stage(0, "/x", False), "warmup")
        self.assertEqual(decide_stage(19, "/x", False), "warmup")
        self.assertEqual(decide_stage(20, "/x", True), "formal_forward")
        self.assertEqual(decide_stage(59, "/x", True), "formal_forward")
        self.assertEqual(decide_stage(60, "/x", True), "complete")
        with self.assertRaises(SystemExit):
            decide_stage(20, "/x", False)

    def test_formal_complete_does_not_require_another_decision(self):
        # 60 个有效日后仍需每日建快照/回补标签，但不得把第 61 日写成正式段。
        self.assertEqual(decide_stage(61, "/x", True), "complete")

    def test_valid_forward_counts_only_complete_rows(self):
        with tempfile.TemporaryDirectory() as d:
            rows = {
                "2027-01-04.json": {"asof": "2027-01-04", "kind": "forward",
                                    "decision": {"stage": "warmup"},
                                    "features": {"cluster_cross_mean": 0.1}},
                "2027-01-05.json": {"asof": "2027-01-05", "kind": "forward",
                                    "decision": {"stage": "warmup"},
                                    "features": {"cluster_cross_mean": None}},
                "2027-01-06.json": {"asof": "2027-01-06", "kind": "dry_run",
                                    "decision": {}, "features": {"cluster_cross_mean": 0.2}},
                "eval_h1.json": {"h": "1", "rows": []},
            }
            for fn, row in rows.items():
                with open(Path(d) / fn, "w") as f:
                    json.dump(row, f)
            self.assertEqual(valid_forward_asofs(d), ["2027-01-04"])

    def test_status_guard_time_and_settle(self):
        now = datetime.datetime(2027, 1, 4, 21, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
        with self.assertRaises(SystemExit):  # 21:00 太早
            status_guard("2027-01-04", allow_early=False, now=now)
        late = datetime.datetime(2027, 1, 4, 22, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
        # 平台 status.json 是真实文件；若其后端尚未 settle 到 2099 年必然拒绝
        with self.assertRaises(SystemExit):
            status_guard("2099-01-01", allow_early=False, now=late)


if __name__ == "__main__":
    unittest.main()
