"""bar_events_volume_audit 回归（元探 5c41，2027-01-02 第十二次呼吸）。

钉住：
  1) 遮头 / 遮尾分开数：格首无值事件 → 旧写法 previous_close=None 整格跳过（遮头）；
     格末无值事件 → close=None（遮尾）。只有「净 close 真变了」的格才计入 masked。
  2) volume 盲区：close 同值（容差内）而 volume 超容差 → volume-only 计数；
     relevant = day>=asof；同值但都在容差内 → 不计。
  3) 容差两代：同一批净 close 变化在底 1e-4 与 1e-3 下进容差数不同。
  4) 只读：不写 src。
"""
import json
import os
import sys
import tempfile
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
from code import bar_events_volume_audit as A  # noqa: E402


def w(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def wl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


class BarEventsVolumeTests(unittest.TestCase):
    ASOF = "2027-01-04"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.src = os.path.join(root, "src")
        self.snap = os.path.join(root, "snapshots", self.ASOF)
        w(os.path.join(self.snap, "meta.json"),
          {"asof": self.ASOF, "created_at_utc": "2027-01-04T14:20:00Z"})
        self.rows = []

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, rows):
        wl(os.path.join(self.src, "state", "bar_source_events.jsonl"), rows)
        return A.audit(self.snap, self.src, self.ASOF)

    def test_head_masked_vs_tail_masked(self):
        r = self._run([
            # 格首 protected_official（无值）→ 遮头；净 close 变了
            {"at": "2027-01-05T08:00:00+08:00", "day": self.ASOF, "symbol": "sh600000",
             "kind": "protected_official"},
            {"at": "2027-01-05T09:00:00+08:00", "day": self.ASOF, "symbol": "sh600000",
             "kind": "source_upgrade", "previous_close": 10.0, "close": 10.5,
             "previous_volume": 100.0, "volume": 100.0},
            # 格末 protected_official（无值）→ 遮尾；净 close 也变了
            {"at": "2027-01-05T08:00:00+08:00", "day": self.ASOF, "symbol": "sh600001",
             "kind": "source_change", "previous_close": 20.0, "close": 20.5,
             "previous_volume": 100.0, "volume": 100.0},
            {"at": "2027-01-05T09:00:00+08:00", "day": self.ASOF, "symbol": "sh600001",
             "kind": "protected_official"},
            # 只有无值事件 → 不算 masked
            {"at": "2027-01-05T09:00:00+08:00", "day": self.ASOF, "symbol": "sh600002",
             "kind": "fill"},
        ])
        self.assertEqual(r["n_masked_by_valueless_head"], 1)
        self.assertEqual(r["n_masked_by_valueless_tail"], 1)
        self.assertEqual(r["n_cells_head_valueless"], 2)   # sh600000 + sh600002(fill)
        self.assertEqual(r["n_cells_tail_valueless"], 2)   # sh600001 + sh600002
        self.assertEqual(r["n_net_close_changed"], 2)

    def test_volume_only_change_is_counted_when_close_same(self):
        r = self._run([
            {"at": "2027-01-05T09:00:00+08:00", "day": self.ASOF, "symbol": "sh600000",
             "kind": "source_upgrade", "previous_close": 44.85, "close": 44.85,
             "previous_volume": 85220768.0, "volume": 86703382.0},
        ])
        self.assertEqual(r["n_net_close_changed"], 0)
        self.assertEqual(r["n_vol_only_beyond_tol"], 1)
        self.assertEqual(r["n_vol_only_beyond_tol_relevant"], 1)
        self.assertEqual(r["n_vol_changed_any"], 1)

    def test_volume_change_within_tol_not_counted(self):
        r = self._run([
            {"at": "2027-01-05T09:00:00+08:00", "day": self.ASOF, "symbol": "sh600000",
             "kind": "source_upgrade", "previous_close": 10.0, "close": 10.0,
             "previous_volume": 27365759.0, "volume": 27365759.000000004},
        ])
        self.assertEqual(r["n_vol_only_beyond_tol"], 0)
        self.assertEqual(r["n_vol_changed_any"], 1)   # 严格 != 仍算「变过」

    def test_relevant_only_on_or_after_asof(self):
        r = self._run([
            {"at": "2027-01-05T09:00:00+08:00", "day": "2020-01-02", "symbol": "sh600000",
             "kind": "source_upgrade", "previous_close": 10.0, "close": 10.0,
             "previous_volume": 1000000.0, "volume": 1020000.0},
        ])
        self.assertEqual(r["n_vol_only_beyond_tol"], 1)
        self.assertEqual(r["n_vol_only_beyond_tol_relevant"], 0)

    def test_tolerance_two_generations(self):
        # 3 点 sh000300 净变化：0.0001 级 2 格 + 0.0005 级 1 格
        rows = [
            {"at": "2027-01-05T09:00:00+08:00", "day": "2026-12-10", "symbol": "sh000300",
             "kind": "source_upgrade", "previous_close": 4016.948, "close": 4016.9479},
            {"at": "2027-01-05T09:00:00+08:00", "day": "2023-12-29", "symbol": "sh000300",
             "kind": "source_upgrade", "previous_close": 3431.11, "close": 3431.1099},
            {"at": "2027-01-05T09:00:00+08:00", "day": "2018-12-27", "symbol": "sh000300",
             "kind": "source_upgrade", "previous_close": 2990.5057, "close": 2990.506},
        ]
        r = self._run(rows)
        self.assertEqual(r["n_net_close_changed"], 3)
        self.assertEqual(r["n_net_close_within_tol"], 3)          # 底 1e-3：全容差内
        self.assertEqual(r["n_net_close_within_tol_floor1e4"], 2)  # 底 1e-4：2 格
        self.assertEqual(r["n_close_only_beyond_tol"], 0)         # 底 1e-3 下都不过界

    def test_before_snapshot_ignored(self):
        r = self._run([
            {"at": "2027-01-04T08:00:00+08:00", "day": self.ASOF, "symbol": "sh600000",
             "kind": "source_upgrade", "previous_close": 10.0, "close": 10.5},
        ])
        self.assertEqual(r["n_events_after_snapshot"], 0)
        self.assertEqual(r["n_net_close_changed"], 0)

    def test_missing_snapshot(self):
        r = A.audit(os.path.join(self.tmp.name, "nope"), self.src, self.ASOF)
        self.assertFalse(r["available"])


if __name__ == "__main__":
    unittest.main()
