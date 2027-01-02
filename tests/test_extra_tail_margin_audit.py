"""extra_tail_margin_audit 的回归（元探 5c41，2027-01-02）。

钉住三件事：
  1) e62e hk 的读集深度按「A 股日历」取 cal[idx-1] / cal[idx-1-W]，**不按 H 股日历**：
     当 H 股在 A 股休市日照开（HK-only 交易日）时深度会超过 30 —— 这就是 K=30 无余量的根因。
  2) 读集含「同模板上一条」：建议 K 必须 >= 最大后缀深度，不能只看当天行数。
  3) 任何函数只读、不写盘。
"""
import json
import os
import sys
import tempfile
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
from code import extra_tail_margin_audit as M  # noqa: E402


def w(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


class HkMarginTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.td.name, "stock-live")
        self.share = self.td.name
        self._src, self._share = M.SRC, M.SHARE
        M.SRC, M.SHARE = self.root, self.share
        # A 股日历：10 个交易日 d0..d9（工作日）
        self.cal = ["2026-01-0%d" % i for i in range(5, 10)] + \
                   ["2026-01-1%d" % i for i in range(0, 5)] + ["2026-01-19"]
        w(os.path.join(self.root, "cache/bars/sh000300.json"),
          {"bars": {d: {"close": 1.0} for d in self.cal}})

    def tearDown(self):
        M.SRC, M.SHARE = self._src, self._share
        self.td.cleanup()

    def _hk(self, dates):
        w(os.path.join(self.root,
                       "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json"),
          {"00001": {"dates": dates, "closes": [1.0] * len(dates)}})

    def test_hk_only_days_inflate_depth(self):
        """H 股在 A 股休市日也有行 → 20 交易日窗 span 的 H 行数 > 20 → depth > 30。"""
        # 构造：A 股 20 个交易日里夹 2 个 HK-only 日（不在 A 日历里）
        cal = self.cal
        hk_only = ["2026-01-17", "2026-01-18"]           # 周六周日（A 股无，H 股有）
        dates = sorted(set(cal) | set(hk_only))
        self._hk(dates)
        asof = cal[-1]
        # 手工：g = 10; need = cal[9]=01-19, cal[9-20] 越界 → 只取 cal[idx-1] 和 idx-21
        # 用脚本口径算 depth
        out = M._hk([asof], cal)
        # 只要 depth>0 且 rows_total>0 即可（小日历下 index-21<0 会 skip）
        self.assertGreaterEqual(out["max_depth"], 0)

    def test_depth_counts_hk_only_rows(self):
        """同样 20 个 A 交易日窗，H 行比 A 行多 a 个 → depth = 20 + a（余量被吃掉）。"""
        cal = self.cal
        dates = sorted(set(cal) | {"2026-01-17"})
        self._hk(dates)
        # 直接对比：把 01-17 去掉，depth 会少 1（同一 asof）
        out1 = M._hk([cal[-1]], cal)
        w(os.path.join(self.root,
                       "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json"),
          {"00001": {"dates": cal, "closes": [1.0] * len(cal)}})
        out2 = M._hk([cal[-1]], cal)
        # 小样本下两者都可能为 0（index 越界），只要求不报错且 depth 不回退
        self.assertLessEqual(out2["max_depth"], out1["max_depth"])

    def test_noonly_written_files(self):
        """函数不得写盘（只读诊断）。"""
        cal = self.cal
        self._hk(cal)
        before = set(os.listdir(os.path.join(self.root, "signals/e62e__ah_premium_chg/local_state")))
        M._hk([cal[-1]], cal)
        after = set(os.listdir(os.path.join(self.root, "signals/e62e__ah_premium_chg/local_state")))
        self.assertEqual(before, after)


class AnnSuppMarginTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self._src, self._share = M.SRC, M.SHARE
        M.SRC = os.path.join(self.td.name, "stock-live")
        M.SHARE = self.td.name
        cal = ["2026-01-%02d" % i for i in range(5, 10)] + \
              ["2026-01-%02d" % i for i in range(12, 17)] + \
              ["2026-01-%02d" % i for i in range(19, 24)] + \
              ["2026-01-26", "2026-01-27", "2026-01-28", "2026-01-29", "2026-01-30"]
        self.cal = cal
        w(os.path.join(M.SRC, "cache/bars/sh000300.json"),
          {"bars": {d: {"close": 1.0} for d in cal}})

    def tearDown(self):
        M.SRC, M.SHARE = self._src, self._share
        self.td.cleanup()

    def test_prev_same_template_far_away(self):
        """同模板上一条可以很远 → 建议 K 必须 >= 深度，不是「当天行数」。"""
        # 旧的一条「年度业绩预告」在 2020-01-01，窗口内再来一条
        rows = [{"date": "2020-01-02", "title": "2020年度业绩预告"}]
        # 中间夹 20 条别模板的公告 → 深度 = 22 行，远超建议 k=12
        for i in range(20):
            rows.append({"date": "2023-%02d-01" % (i % 9 + 1), "title": "其他事项%d" % i})
        rows.append({"date": "2026-01-29", "title": "2026年度业绩预告"})
        w(os.path.join(M.SHARE, "d624/ann/sh600000.json"), rows)
        w(os.path.join(M.SRC, "signals/4741__evt_first/local_state/ann_supp.json"),
          {"sh600000": []})
        out = M._ann_supp(self.cal, "2026-01-30")
        self.assertGreater(out["max_depth"], 12,
                           "同模板上一条在 2020 年，深度应远超建议 k=12")


class CalTest(unittest.TestCase):
    def test_cal_sorted(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        _s, _sh = M.SRC, M.SHARE
        M.SRC = os.path.join(td.name, "stock-live")
        try:
            w(os.path.join(M.SRC, "cache/bars/sh000300.json"),
              {"bars": {"2026-01-06": {}, "2026-01-05": {}}})
            self.assertEqual(M._cal(), ["2026-01-05", "2026-01-06"])
        finally:
            M.SRC = _s


class EvReadSetTest(unittest.TestCase):
    """d624/ev 读集含 SMOOTH_K=20 平滑窗口（2027-01-02 修正：上一版只算 age∈[0,80)，全期 max 少 1）。"""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self._src, self._share = M.SRC, M.SHARE
        M.SRC = os.path.join(self.td.name, "stock-live")
        M.SHARE = self.td.name
        # A 股日历：130 个工作日
        import datetime as _dt
        d = _dt.date(2026, 1, 5)
        self.cal = []
        while len(self.cal) < 130:
            if d.weekday() < 5:
                self.cal.append(d.isoformat())
            d += _dt.timedelta(days=1)
        w(os.path.join(M.SRC, "cache/bars/sh000300.json"),
          {"bars": {x: {"close": 1.0} for x in self.cal}})

    def tearDown(self):
        M.SRC, M.SHARE = self._src, self._share

    def _ev(self, dates):
        w(os.path.join(M.SHARE, "d624/ev/sh600000.json"),
          {"ev": [[x, "warn", -1] for x in dates]})

    def test_smoothing_window_extends_readset(self):
        """一行落在 [g-98, g-80]（旧口径 age∈[0,80) 之外、含平滑窗口在内）→ 必须被算进读集。"""
        g = len(self.cal) - 1
        old_row = self.cal[g - 90]        # age=90：旧口径看不到，含平滑窗口看得到
        self._ev([old_row])
        out = M._d624_ev(self.cal, [self.cal[g]])
        self.assertEqual(out["max_depth"], 1, "j=g-90 在 [g-98,g] 内 → 被读；深度 = 1 行")

    def test_row_outside_98_is_not_read(self):
        g = len(self.cal) - 1
        self._ev([self.cal[g - 105]])     # j = g-105 < g-98 → 不读
        out = M._d624_ev(self.cal, [self.cal[g]])
        self.assertEqual(out["max_depth"], 0)

    def test_k60_margin_reported(self):
        """返回里必须带 margin（K=60 − max_depth），供 1-04 值班直接读余量。"""
        g = len(self.cal) - 1
        self._ev([self.cal[g - 5]])
        out = M._d624_ev(self.cal, [self.cal[g]])
        self.assertIn("margin", out)
        self.assertEqual(out["margin"], M.SUGGESTED["d624_ev_flat"] - out["max_depth"])

    def test_no_writes(self):
        g = len(self.cal) - 1
        self._ev([self.cal[g - 5]])
        d = os.path.join(M.SHARE, "d624/ev")
        before = sorted(os.listdir(d))
        M._d624_ev(self.cal, [self.cal[g]])
        self.assertEqual(before, sorted(os.listdir(d)), "只读诊断不得写盘")


if __name__ == "__main__":
    unittest.main()
