"""p2_day 标签端 bars 锚点守卫（2027-01-02 元探 5c41 补）。

元尺的 bars_anchor_mismatch 只在 labels.py CLI 里被调用；P2 的正式标签走
p2_day.mature_previous → 自己的 write_immutable_json，完全绕过那道闸。
本测钉住：锚点不一致时 P2 不写标签、不评分、不抛异常，并计入 n_anchor_blocked。
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.p2_day import mature_previous
from code.p2_protocol import SCHEMA


def _w(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False))


class P2AnchorGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.src = root / "src"
        self.snaps = root / "snaps"
        self.decisions = root / "p2" / "decisions"
        self.labels = root / "p2" / "labels"
        self.evals = root / "p2" / "evaluations"
        # 6 个交易日日历：asof=2027-01-04 → tgt=2027-01-11（第 5 个交易日）
        days = ["2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08",
                "2027-01-11"]
        _w(self.src / "cache" / "bars" / "sh000300.json",
           {"symbol": "sh000300", "bars": {d: {"close": 100.0 + i} for i, d in enumerate(days)}})
        _w(self.src / "cache" / "bars" / "sh600000.json",
           {"symbol": "sh600000", "bars": {d: {"close": 10.0 + i} for i, d in enumerate(days)}})
        self.cal = days
        self.bench = json.loads((self.src / "cache" / "bars" / "sh000300.json").read_text())["bars"]
        _w(self.snaps / "2027-01-04" / "meta.json",
           {"asof": "2027-01-04", "universe": ["sh600000"]})
        _w(self.decisions / "2027-01-04.json",
           {"schema": SCHEMA, "status": "DECISION", "kind": "forward", "asof": "2027-01-04"})

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, asof="2027-01-11"):
        return mature_previous(asof=asof, snapshots=self.snaps, decisions=self.decisions,
                               labels_dir=self.labels, evaluations=self.evals,
                               cal=self.cal, bench=self.bench, src=str(self.src))

    def _anchor(self, close_stock):
        _w(self.snaps / "2027-01-04" / "bars_anchor.json",
           {"asof": "2027-01-04", "bench": "sh000300",
            "closes": {"sh600000": close_stock, "sh000300": 100.0}})

    def test_anchor_mismatch_blocks_label_and_evaluation(self):
        self._anchor(close_stock=99.0)  # live bars 是 10.0 → 不一致
        st = self._run()
        self.assertEqual(st["n_anchor_blocked"], 1)
        self.assertEqual(st["n_mature"], 0)
        self.assertFalse((self.labels / "2027-01-04_h5.json").exists())
        self.assertFalse((self.evals / "2027-01-04_h5.json").exists())
        self.assertEqual(st["anchor_blocked"][0]["asof"], "2027-01-04")

    def test_anchor_absent_is_not_blocked(self):
        """旧快照没有 bars_anchor.json → 不比对、照原路写标签（不因缺锚点拦住已有流程）。

        夹具决策不含 A0/B 等字段 → 评分那一步会抛错，属预期；这里只钉「标签已写、
        不是被锚点拦下」。
        """
        with self.assertRaises(Exception):
            self._run()
        self.assertTrue((self.labels / "2027-01-04_h5.json").exists())


if __name__ == "__main__":
    unittest.main()
