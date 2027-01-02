"""limit50_expansion_timing_audit 的纯函数回归（元工 be32，2027-01-02 §20）。"""
import json
import os
import sys
import tempfile
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code import limit50_expansion_timing_audit as A  # noqa: E402


class LoopConditionTests(unittest.TestCase):
    def _src(self, last_date, last_asof="2026-12-31"):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "state"))
        with open(os.path.join(d, "state", "fund_refresh.json"), "w") as f:
            json.dump({"last_date": last_date, "last_asof": last_asof}, f)
        return d

    def test_saturday_never_runs_even_if_last_date_old(self):
        src = self._src("2027-01-01")
        r = A.loop_would_refresh("2027-01-02", src)          # 周六
        self.assertFalse(r["weekday_lt5"])
        self.assertFalse(r["would_run_at_1605"])

    def test_monday_runs_when_last_date_is_older(self):
        """1-04 是周一，last_date=2027-01-01 → 16:05 会跑 → 1-04 22:15 的快照已是 50 行。"""
        src = self._src("2027-01-01")
        r = A.loop_would_refresh("2027-01-04", src)
        self.assertEqual(r["weekday"], 0)
        self.assertTrue(r["weekday_lt5"])
        self.assertFalse(r["last_date_eq_today"])
        self.assertTrue(r["would_run_at_1605"])

    def test_same_day_twice_does_not_rerun(self):
        src = self._src("2027-01-04")
        self.assertFalse(A.loop_would_refresh("2027-01-04", src)["would_run_at_1605"])

    def test_blind_guess_wrong_would_be_saturday_only(self):
        """反例：b823/5c41 报告里的「1-04 快照是 12 行」等价于假设 1-04 16:05 不跑。"""
        src = self._src("2027-01-01")
        self.assertTrue(A.loop_would_refresh("2027-01-04", src)["would_run_at_1605"])


class SpanAndPitTests(unittest.TestCase):
    def test_forecast_cap50_spans_smallest_first(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "cache", "forecast"))
        rows = [{"NOTICE_DATE": "2026-%02d-01" % m} for m in range(1, 13)]
        with open(os.path.join(d, "cache", "forecast", "sh600000.json"), "w") as f:
            json.dump(rows, f)
        out = A.forecast_cap50_spans(d, None)
        self.assertEqual(out["n_at_cap"], 0)          # 12 行 < cap 50 → 不算到顶

    def test_pit_tail_ids_excludes_notice_eq_asof(self):
        rows = [{"NOTICE_DATE": "2026-%02d-01" % m, "REPORTDATE": "2025-%02d-28" % m} for m in range(1, 13)]
        extra = {"NOTICE_DATE": "2026-12-31", "REPORTDATE": "2026-12-31"}
        rows.append(extra)
        ids = A.pit_tail_ids(rows, "2026-12-31")
        self.assertNotIn(id(extra), ids)              # 严格 <asof（ctx 的 load_fundamentals_pit 契约）
        self.assertEqual(len(ids), 12)

    def test_fundamentals_oldest_in_pit_tail_zero_for_spread_rows(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "cache", "fundamentals"))
        rows = [{"NOTICE_DATE": "20%02d-04-30" % y, "REPORTDATE": "20%02d-03-31" % y} for y in range(1, 51)]
        with open(os.path.join(d, "cache", "fundamentals", "sh600000.json"), "w") as f:
            json.dump(rows, f)
        out = A.fundamentals_oldest_in_pit_tail([], d, None, asofs=["2024-12-31"])
        self.assertEqual(out["n_files_at_cap"], 1)
        self.assertEqual(out["inside_pit_tail"], 0)   # 最老行早在 12 行 pit 尾窗之外


if __name__ == "__main__":
    unittest.main()
